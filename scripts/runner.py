"""The env's battles, in-process through ai_util.sim (no Showdown server).

SimBattleRunner: player brain = SimpleHeuristics (default) or the calc bot
(policy='calc'); search=(k, rollouts) plays boss fights with top-k rollout
search (the compute dial); estimate() / estimate_block() are the
death-probability queries the planner ranks parties by; run() plays one fight
and returns the per-mon state after it.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_util.evaluate import Searcher, evaluate, heuristic_brain  # noqa: E402
from ai_util.sim import SimBattle, SimBridge  # noqa: E402

from gauntlet import enemy_ai, load_game  # noqa: E402

BATTLE_FORMAT = load_game()["about"]["format"]
TRACES: Path | None = None  # dir: the champion fights' protocol logs as trace_*.json (ui/ Traces → watch)
ENEMY = "heuristic"  # the enemy AI: poke-env's SimpleHeuristics, or "bdsp" = the game's trainer AI (game.json: ai_util/bdsp_ai.py)


def enemy_brain():
    if ENEMY == "heuristic":
        return heuristic_brain()
    from ai_util.sim import player_brain
    return player_brain(enemy_ai())


class SimBattleRunner:
    """Same contract as BattleRunner, but battles run in-process through
    ai_util.sim (no Showdown server, ~100 battles/s). Player brain is
    SimpleHeuristics (default) or the calc bot (`policy='calc'`), optionally
    with top-k rollout search `search=(k, rollouts)` for boss fights."""

    def __init__(self, policy: str | None = None, search: tuple[int, int] | None = None,
                 max_turns: int = 100, full_info: bool = False):
        self.max_turns, self.full_info = max_turns, full_info  # full_info: the player knows the enemy's sets
        self.bridge = SimBridge()
        self.enemy = enemy_brain()
        self.search = search  # default (k, rollouts) for boss fights; the compute dial
        self.calc = policy == "calc"
        self._searchers: dict[tuple[int, int], object] = {}  # one Searcher per width
        if self.calc:  # the scripted damage-calc bot; search=(k, r) = all legal actions (up to k) as candidates
            from ai_util.calc_bot import calc_brain
            self.player = calc_brain()
        else:
            self.player = heuristic_brain()

    def searcher(self, width: tuple[int, int] | None):
        """Search brain at `width` = (k, rollouts); None or the heuristic player = no search."""
        if width is None or not self.calc:
            return self.player
        if width not in self._searchers:
            self._searchers[width] = Searcher(self.enemy, k=width[0], rollouts=width[1],
                                              max_turns=self.max_turns,
                                              rollout=self.player if self.calc else None)
        return self._searchers[width]

    def estimate(self, player_packed: str, enemy_packed: str, n: int = 8, carry: list | None = None):
        """Death-probability query: (P(win), [P(death_i)] in packed order, mean
        HP fraction left) under the fast player brain, n fresh-seed battles.
        None on failure."""
        try:
            r = evaluate(self.bridge, player_packed, enemy_packed, self.player, self.enemy,
                         n=n, max_turns=self.max_turns, carry=carry, full_info=self.full_info)
        except Exception as e:
            import traceback
            print(f"SimBattleRunner.estimate failed: {type(e).__name__}: {e}\n"
                  + "".join(traceback.format_exc().splitlines(True)[-4:]))
            return None
        return r["p_win"], r["p_death"], r["hp"]

    def estimate_block(self, player_packed: str, enemies_packed: list[str], n: int = 8):
        """estimate() over the League block: the same party through every fight,
        fully healed between fights (HP, status, PP), the dead stay dead.
        (P(all won), [P(death_i)], progress) — progress = fights won plus the
        lost fight's KOs, over the block (1.0 = cleared): the HP slot. When
        every party wipes (the fast brain at Cynthia) deaths are all 1 and
        how far a party gets is the only ordering left."""
        wins, deaths, progress = 0, None, 0.0
        try:
            for _ in range(n):
                carry, won, st, fights = None, True, None, 0.0
                for enemy in enemies_packed:
                    sb = SimBattle(self.bridge, BATTLE_FORMAT, player_packed, enemy, carry=carry,
                                   full_info=self.full_info)
                    sb.play({"p1": self.player, "p2": self.enemy}, self.max_turns)
                    st = sb.state()
                    sb.close()
                    # between fights: full heal (HP, status, PP), the dead stay dead
                    carry = [{"hp": 0 if m["fainted"] else None} for m in st["p1"]]
                    if st["winner"] != "p1":
                        won = False
                        fights += sum(m["fainted"] for m in st["p2"]) / len(st["p2"])
                        break
                    fights += 1
                wins += won
                dead = [m["fainted"] for m in st["p1"]]
                deaths = [d + float(x) for d, x in zip(deaths, dead)] if deaths else [float(x) for x in dead]
                progress += fights / len(enemies_packed)
        except Exception as e:
            print(f"SimBattleRunner.estimate_block failed: {type(e).__name__}: {e}")
            return None
        return wins / n, [d / n for d in deaths], progress / n

    def run(self, player_packed: str, enemy_packed: str, timeout: float = 0.0,
            boss: bool = False, search: tuple[int, int] | None = None, carry: list | None = None,
            record: dict | None = None):
        """One battle. Returns (won, alive_mask, state) aligned to player_packed
        order — state = per-mon {hp, status, pp} after the fight, what the next
        fight could start from (unused since the League heals fully) — or None on failure (bridge rebuilt).
        boss=True searches at the default width; search=(k, r) sets the width
        for this fight (deeper at hard ones); carry = state to start from;
        record = {"path", "boss", "battle", "flags"}: write the fight as a trace file."""
        if not player_packed or not enemy_packed:
            print("SimBattleRunner: empty packed team")
            return None
        brain = self.searcher(search or (self.search if boss else None))
        try:
            sb = SimBattle(self.bridge, BATTLE_FORMAT, player_packed, enemy_packed, carry=carry,
                           full_info=self.full_info)
            sb.play({"p1": brain, "p2": self.enemy}, self.max_turns)
            st = sb.state()
            won, dead = st["winner"] == "p1", [m["fainted"] for m in st["p1"]]
            state = [{"hp": m["hp"], "status": m.get("status", ""), "pp": m.get("pp")} for m in st["p1"]]
            if record:
                write_trace(record, sb, st, player_packed, enemy_packed)
            sb.close()
        except Exception as e:
            import traceback
            print(f"SimBattleRunner: rebuild after {type(e).__name__}: {e}\n"
                  + "".join(traceback.format_exc().splitlines(True)[-4:]))
            try:
                self.bridge.close()
            except Exception:
                pass
            self.bridge = SimBridge()
            return None
        return won, [not d for d in dead], state


class EngineBattleRunner:
    """SimBattleRunner's contract with every battle on poke-engine's BDSP build (rl/README.md), no
    Showdown battle: the player = MCTS against the Gen 4 AI model with the enemy's sets known (the
    full-docs regime), the enemy = the Rust Gen 4 AI, the starting state from the game folder
    (rl/game_state.py). iterations = MCTS iterations a decision in (a played fight, a risk battle).
    The search widths, carry and traces of the Showdown runner do not apply."""

    def __init__(self, iterations: tuple[int, int] = (10000, 1000), max_turns: int = 100):
        import os
        import random
        import gauntlet
        patch = gauntlet.DATA / gauntlet.GAME / "engine_moves.txt"
        if patch.exists():  # a game's changed moves, before the engine loads
            os.environ["POKE_ENGINE_MOVE_PATCH"] = str(patch)
        from rl import convert, game_state
        convert.use_bdsp()
        self.play_fight, self.state, self.game = convert.pe.bdsp_play, game_state.state, gauntlet.GAME
        self.iterations, self.max_turns, self.rng = iterations, max_turns, random.Random()
        self.bridge = SimBridge()  # the chooser's matchup table only (plan_gauntlet.cover_base)

    def _play(self, player_packed: str, enemy_packed: str, iterations: int):
        """(won, dead per player mon, HP fraction left per player mon, per enemy mon)."""
        n, m = player_packed.count("]") + 1, enemy_packed.count("]") + 1
        won, dead, _, _, hp, foe = self.play_fight(self.state(player_packed, enemy_packed, self.game), iterations,
                                                   self.rng.randrange(1 << 62), self.max_turns)
        return won, dead[:n], hp[:n], foe[:m]

    def estimate(self, player_packed: str, enemy_packed: str, n: int = 8, carry: list | None = None):
        rs = [self._play(player_packed, enemy_packed, self.iterations[1]) for _ in range(n)]
        return (sum(r[0] for r in rs) / n, [sum(d) / n for d in zip(*(r[1] for r in rs))],
                sum(sum(r[2]) / len(r[2]) for r in rs) / n)

    def estimate_block(self, player_packed: str, enemies_packed: list[str], n: int = 8):
        """As SimBattleRunner.estimate_block: the party through the block, healed between fights, the
        dead stay dead; (P(all won), [P(death_i)], progress)."""
        mons = player_packed.split("]")
        wins, deaths, progress = 0, [0.0] * len(mons), 0.0
        for _ in range(n):
            alive, fights = list(range(len(mons))), 0.0
            for enemy in enemies_packed:
                won, dead, _, foe = self._play("]".join(mons[i] for i in alive), enemy, self.iterations[1])
                alive = [i for i, d in zip(alive, dead) if not d]
                if not won:
                    fights += sum(h <= 0 for h in foe) / len(foe)
                    break
                fights += 1
            wins += fights == len(enemies_packed)
            for i in set(range(len(mons))) - set(alive):
                deaths[i] += 1
            progress += fights / len(enemies_packed)
        return wins / n, [d / n for d in deaths], progress / n

    def run(self, player_packed: str, enemy_packed: str, timeout: float = 0.0, boss: bool = False,
            search=None, carry: list | None = None, record: dict | None = None):
        won, dead, _, _ = self._play(player_packed, enemy_packed, self.iterations[0])
        return won, [not d for d in dead], [{} for _ in dead]


def sets(packed: str) -> list[dict]:
    return [{"species": f[1] or f[0], "item": f[2], "ability": f[3], "moves": f[4].split(","), "nature": f[5],
             "level": int(f[10] or 0)} for f in (x.split("|") for x in packed.split("]"))]


def write_trace(record: dict, sb, st: dict, player_packed: str, enemy_packed: str) -> None:
    """One fight in rr_trace.py's trace format, without the per-turn breakdown: the sets, the
    result and p1's protocol log (what Showdown's replay viewer plays)."""
    Path(record["path"]).write_text(json.dumps({
        "boss": record["boss"], "battle": record["battle"], "flags": record.get("flags", {}), "source": record.get("source"),
        "ours": sets(player_packed), "theirs": sets(enemy_packed), "turns": [],
        "log": [x for x in sb.history["p1"] if not x.startswith(("|request|", "|error|"))],
        "result": {"won": st["winner"] == "p1", "turns": st["turn"],
                   "ours_left": [m["species"] for m in st["p1"] if not m["fainted"]],
                   "theirs_left": [m["species"] for m in st["p2"] if not m["fainted"]]}}))



