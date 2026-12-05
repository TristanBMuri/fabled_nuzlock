"""Simulated hardcore Nuzlocke runs through Radical Red's trainer order: how far does the battler get?

One run (one process): a random starter; the box grows as locations open (one encounter per location,
drawn when it is first reached, dupes skipped; story gifts as offered). Before each mandatory fight of
data/rr/order.json the probe's chooser picks six from the living box (all of them under six), at the
level cap with the items in hand, and plays ONE searched battle (the box-probe settings). Every mon that
faints dies; a loss ends the run. Healed between fights.

Raid Dens give one more catch each (--dens; the raid itself is not played, legendaries allowed).
Not modelled: doubles fights (played as singles), optional fights, Celadon eggs, in-game trades,
shops, evolution timing (the probe's cap rule), the player's own catch / route choices (random).
The run is scripts/run_env.RunEnv over RRGame (below); --out rows are run_env's result row.

    uv run python scripts/rr_run.py --runs 4 --workers 4 --seed 1 --out results/rr_runs_s1
"""

import argparse
import copy
import json
import multiprocessing as mp
import os
from concurrent.futures import ProcessPoolExecutor
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import rr_probe as rp  # noqa: E402
import rr_team_probe as tp  # noqa: E402
from poke_env.data import to_id_str  # noqa: E402
from run_env import RunEnv  # noqa: E402

ORDER = json.load(open(rp.RR / "order.json"))["entries"]


CANDS = 24  # --chooser searched: candidate sixes screened per fight (4 battles each on seeds the fight does not use)


def probe_args(seed: int, chooser: str) -> argparse.Namespace:
    """The box probe's settings (results/rr_d19_all): greedy chooser, best4 sets, engine search 20000.
    RR_RULES=normal in the environment (so workers inherit it): the player plays normal rules (every move
    and ability, Shedinja) against the same hardcore trainers; not normal mode's own trainers and caps."""
    return argparse.Namespace(
        bosses="", n_solo=3, n_team=4, n_search=6, n_duel=4, search="9,8", seed=seed, workers=1, legal=os.environ.get("RR_RULES") != "normal", normal=False,
        arena=True, blind_field=False, repair=False, boxes=0, chooser=chooser, cands=CANDS, n_screen=4, matchup=True,
        death_weight=6.0, no_items=False, items=True, engine=20000, engine_p=0.8, enemy="python", states=False,
        engine_opp="ai", sets="best4", alt=0, out=None)


def fight(seed: int, chooser: str, t: int, box: list[str], team: tuple | None = None, items: dict | None = None,
          play: bool = True, salt: int = 0) -> dict:
    """One mandatory fight with the living box: `team` (keys of the box) or the chooser's six, one
    searched battle. items: {team key: held item id or None} instead of the automatic assignment
    (checked against the copies in hand). play=False: only the six and their automatic items ({"t", "keys",
    "items"}), nothing is played. salt (0-9): another battle seed for the same fight, all else equal."""
    try:
        ctx = tp.setup(probe_args(seed, chooser), f"#{t}", announce=False)
    except KeyError as e:  # no team data for this fight: skip it
        return {"t": t, "name": ORDER[t]["name"], "skipped": str(e)}
    alive = [sp for sp in box if tp.mon_of(ctx, sp) is not None]
    team = tp.choose(ctx, alive) if team is None else team
    party = tp.team_mons(ctx, team)
    if not play:
        ctx.bridge.close()
        return {"t": t, "keys": list(team), "items": [m.item for m in party]}
    for m, s in zip(party, team):
        if items and s in items:
            m.item = items[s]
    hand = tp.load_game()["items"]
    for k in {m.item for m in party if m.item}:
        if k not in hand or hand[k]["before_trainer"] > ctx.progress or sum(m.item == k for m in party) > tp.copies(hand[k], ctx.progress):
            raise ValueError(f"item {k} is not in hand that often before fight #{t}")
    from ai_util.matchup import edge, race, safe  # what the matchup table says about this six (to validate it)
    rows, foes = tp.matchup_rows(ctx, team), [to_id_str(x.split("|")[0]) for x in ctx.enemy_packed.split("]")]
    cells = lambda e: [rows[c][e] for c in rows if e in rows[c]]
    table = {"foes": len(foes), "safe": sum(any(safe(x) for x in cells(e)) for e in foes),
             "race": sum(any(race(x) for x in cells(e)) for e in foes),
             "edge": round(sum(max((edge(x) for x in cells(e)), default=-9.0) for e in foes), 2)}
    r = tp.one_battle(ctx.bridge, ctx.calc, ctx.enemy, party, ctx.enemy_packed, salt, search=ctx.searcher,
                      arena=ctx.arena, seeds=ctx.seeds, boss=f"#{t}")
    won, fainted = r[0], set(r[7])
    died = [s for s, m in zip(team, party) if to_id_str(m.species) in fainted]
    row = {"t": t, "name": ORDER[t]["name"], "cap": ctx.cap, "box": len(alive), "team": [m.species for m in party],
           "won": won, "died": [tp.mon_of(ctx, s).species for s in died], "turn_cap": r[6],
           "died_keys": [tp.base_species(s) for s in died], "table": table}  # a branched key ("eevee>vaporeon") is its caught mon
    ctx.bridge.close()
    return row


def _child(conn, *a) -> None:
    conn.send(fight(*a))


def fight_with(weights: str, *a) -> dict:
    """fight() in a fresh process under other evaluation weights (the engine reads them once per process)."""
    old = os.environ.get("POKE_ENGINE_EVAL_WEIGHTS")
    os.environ["POKE_ENGINE_EVAL_WEIGHTS"] = weights
    ctx = mp.get_context("spawn")
    here, there = ctx.Pipe()
    p = ctx.Process(target=_child, args=(there, *a))
    p.start()
    os.environ.pop("POKE_ENGINE_EVAL_WEIGHTS") if old is None else os.environ.__setitem__("POKE_ENGINE_EVAL_WEIGHTS", old)
    row = here.recv()
    p.join()
    return row


class RRGame:
    """Radical Red's run for run_env.RunEnv (the model in the module docstring): the box holds
    species keys, every encounter is caught (no offers), a team of None is the chooser's six."""

    def __init__(self, chooser: str, max_fights: int = 0, boss_weights: str | None = None, dens: str = "now", agent=()):
        """agent: the step kinds the caller decides ("catch", "loadout"; NOTEBOOK 2026-12-04: one decision a
        step, the rest stays scripted): "catch" turns every open Raid Den into an offer (catch(1) / catch(0)),
        "loadout" splits a fight into play(team) -> the six in `self.team`, then play(items)."""
        self.chooser, self.boss_weights, self.den_rule, self.agent = chooser, boss_weights, dens, set(agent)
        by, self.known = self.by, _ = rp.pools()
        self.fights = [t for t in range(len(ORDER)) if f"#{t}" in by and not ORDER[t]["optional"]][:max_fights or None]
        self.of = len(self.fights)

    def start(self, seed: int) -> str:
        self.seed = seed
        self.starter = random.Random(f"run-{seed}").choice(rp.STARTERS)
        self.box_, self.seen_where, self.caught = [self.starter], {"starter"}, {self.starter}
        self.i, self.won, self.lost, self.team, self.passed, self.salt = 0, 0, False, None, set(), 0
        self.arrive()
        return self.starter

    def arrive(self) -> None:
        """The encounters in hand by the next fight: each location's and story gift's first draw,
        dupes skipped."""
        if self.fight() is None:
            return
        t = self.fights[self.i]
        for sp, where in rp.sample_box(random.Random(f"run-{self.seed}-{t}"), t, self.known, starter=self.starter, dens="off"):
            key = where.split(" / ")[0]  # the location (a wild encounter) or the gift
            if key in self.seen_where:
                continue
            self.seen_where.add(key)
            if sp not in self.caught or sp == "eevee":  # dupes clause (the 2nd Eevee gift is allowed)
                self.caught.add(sp)
                self.box_.append(sp)
        while "catch" not in self.agent and self.den_rule == "now" and self.open_den():
            self.catch(1)  # the scripted default: every den at the first chance (the same draw an agent's catch gets)

    def clone(self, salt: int = 0) -> "RRGame":
        """The run as it stands, to branch from (its own box and bookkeeping; the cached fight tables are
        shared, a candidate's row is the same in every branch). salt: the battle seeds of the fights it plays."""
        c = copy.copy(self)
        c.box_, c.seen_where, c.caught, c.passed, c.salt = list(self.box_), set(self.seen_where), set(self.caught), set(self.passed), salt
        return c

    def open_den(self) -> tuple | None:
        """The next open Raid Den not answered before this fight: (den, {stars: [species]})."""
        t = self.fights[self.i]
        return next(((name, tl[0][1]) for name, tl in self.dens().items()
                     if tl[0][0] == t and tl[0][1] and name not in self.passed), None)

    def offer(self) -> tuple | None:
        return self.open_den() if "catch" in self.agent and self.fight() is not None and not self.team else None

    def catch(self, k: int) -> None:
        """k = 1: the den's catch (a random star level it shows, a random species of it not caught yet;
        the den is used up either way), k = 0: not before this fight."""
        name, pools = self.open_den()
        if not k:
            self.passed.add(name)
            return
        rng = random.Random(f"run-{self.seed}-den-{name}-{self.fights[self.i]}")
        species = [s for s in pools[rng.choice(sorted(pools))] if s in self.known and s not in self.caught]
        self.seen_where.add(f"den {name}")
        if species:
            sp = rng.choice(species)
            self.caught.add(sp)
            self.box_.append(sp)

    def box(self) -> list[str]:
        return self.box_

    def fight(self) -> tuple | None:
        if self.lost or self.i >= len(self.fights):
            return None
        return self.fights[self.i], ORDER[self.fights[self.i]]["name"]

    def future(self, key: str) -> list[tuple]:
        """A box mon's timeline (NOTEBOOK 2026-12-04: forms only): (fight, form, mega stone in hand) at
        the next fight and at every later fight where one of the two changes, as build_mon would build it."""
        out = []
        for t in self.fights[self.i:]:
            _, cap, _, progress = self.by[f"#{t}"]
            form = tp.evolve(key, cap, None, caught_level=5, trainer_idx=progress)
            now = (form, tp.mega_stone(form, progress))
            if not out or out[-1][1:] != now:
                out.append((t, *now))
        return out

    def dens(self) -> dict[str, list[tuple]]:
        """The open Raid Dens (NOTEBOOK 2026-12-04, interface decision 2): {den: [(fight, {stars:
        [species]})]}, the pools it can give at the next fight it is open and at every later fight
        where they change (a badge opens or closes a star level; {} = nothing to catch). Caught dens are gone."""
        out: dict[str, list[tuple]] = {}
        for t in self.fights[self.i:]:
            now: dict[str, dict] = {}
            for name, stars, species in rp.den_pools(t):
                if f"den {name}" not in self.seen_where:
                    now.setdefault(name, {})[stars] = species
            for name in now.keys() | out.keys():  # {} = no star level it has is showing any more
                if name not in out or out[name][-1][1] != now.get(name, {}):
                    out.setdefault(name, []).append((t, now.get(name, {})))
        return out

    def cleared(self) -> int:
        return self.won

    def play(self, action=None) -> list[dict]:
        """The next fight with data (a fight without is logged as skipped), then the next encounters.
        action: the team (None = the chooser's six). With "loadout" in `agent` that call only fixes the
        six (`self.team`, no rows), and the next call's action is the items ({key: item}, None = automatic)."""
        rows, team, items = [], action, None
        if "loadout" in self.agent and self.team is None:
            six = fight(self.seed, self.chooser, self.fights[self.i], self.box_, action, play=False)
            if "keys" in six:
                self.team, self.auto_items = tuple(six["keys"]), six["items"]
                return rows
            self.i += 1  # no team data for this fight: skipped, the next one starts with its own team step
            self.arrive()
            return [six]
        elif self.team:
            team, items, self.team = self.team, action, None
        while self.fight() is not None:
            t = self.fights[self.i]
            self.i += 1
            self.passed.clear()
            boss = self.boss_weights and ORDER[t]["effect"]  # a fight with a field effect = a gym leader or story boss
            chooser = getattr(self, "boss_chooser", None) if ORDER[t]["effect"] or ORDER[t]["name"] in rp.LEADERS else None
            args = (self.seed, chooser or self.chooser, t, self.box_, team, items, True, self.salt)
            try:
                row = fight_with(self.boss_weights, *args) if boss else fight(*args)
            except ValueError:  # items not in hand: nothing happened, the loadout step is asked again
                self.i, self.team = self.i - 1, team
                raise
            rows.append(row)
            if "skipped" in row:
                self.arrive()
                continue
            for k in row.pop("died_keys"):
                if k in self.box_:
                    self.box_.remove(k)
            self.won += row["won"]
            self.lost = not row["won"]
            self.arrive()
            break
        return rows


def run(seed: int, chooser: str, out: str | None, max_fights: int = 0, boss_weights: str | None = None, dens: str = "now") -> dict:
    env = RunEnv(RRGame(chooser, max_fights, boss_weights, dens), "rr")
    env.reset(seed)
    while not env.done:
        for row in env.step():
            if "won" in row:
                t = row["t"]
                print(f"run {seed}: #{t:<3} {ORDER[t]['name']:<20} cap {row['cap']:>2} box {row['box']:>2} "
                      f"{'WON ' if row['won'] else 'LOST'} died {row['died'] or '-'}  ({row['s']}s)", flush=True)
    res = env.row()
    if out:
        with open(f"{out}.jsonl", "a") as f:
            f.write(json.dumps(res) + "\n")
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1, help="runs use seeds seed .. seed + runs - 1")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--chooser", choices=("greedy", "safe", "cover"), default="greedy", help="safe (D20): greedy on survivors after a win")
    ap.add_argument("--out", help="append one JSON line per run to <out>.jsonl")
    ap.add_argument("--max-fights", type=int, default=0, help="stop each run after this many fights (smoke test)")
    ap.add_argument("--boss-weights", help="evaluation weights file for fights with a field effect (gym leaders, story bosses); "
                    "the other fights use POKE_ENGINE_EVAL_WEIGHTS or the default")
    ap.add_argument("--dens", choices=("now", "off"), default="now", help="Raid Den catches: at the first chance, or none (the runs "
                    "before 2026-12-04; `top`, waiting for the highest star level, was measured at d1844e2)")
    args = ap.parse_args()
    jobs = [(s, args.chooser, args.out, args.max_fights, args.boss_weights, args.dens) for s in range(args.seed, args.seed + args.runs)]
    with ProcessPoolExecutor(min(args.workers, args.runs), mp_context=mp.get_context("spawn")) as pool:  # non-daemonic: a worker may spawn
        res = list(pool.map(run, *zip(*jobs)))
    print(f"\n{len(res)} runs, {res[0]['of']} mandatory fights each")
    for r in sorted(res, key=lambda r: -r["cleared"]):
        last = r["last"] or {}
        print(f"  seed {r['seed']:>3} starter {r['starter']:<12} cleared {r['cleared']:>3}/{r['of']}  "
              f"{'lost to' if last and not last.get('won') else 'ended at'} #{last.get('t')} {last.get('name')}  "
              f"deaths {len(r['deaths'])}  {r['minutes']} min")


if __name__ == "__main__":
    main()
