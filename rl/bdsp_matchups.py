"""BDSP trainer matchups as the run builds them, without playing the battles.

Walks the gauntlet with the real env (scripts/nuzlocke_env.py: encounters, the level cap, best4
moves, TMs and items in hand) and the planner's fast chooser (the six highest levels), but every
battle is a win with no deaths, so each seed reaches the Champion. One line per trainer:
{"seed", "i", "trainer", "breakpoint", "player", "enemy"} (packed teams, Showdown's
gen8customgamenogimmicks). The engine checks (bdsp_engine_diff.py, bdsp_ai_diff.py,
bdsp_fights.py) read this file.

    uv run python rl/bdsp_matchups.py --seeds 300-303 --out logs/bdsp_matchups.jsonl   # ~10 s
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import gauntlet  # noqa: E402

if "--game" in sys.argv:  # the game folder under data/ (before the env reads it at import)
    gauntlet.GAME = sys.argv[sys.argv.index("--game") + 1]
    if gauntlet.GAME not in gauntlet.STONE_GATE:  # a new game: evolution stones at the second gym, as BDSP
        gyms = [e["location"] for e in gauntlet.load_game()["order"] if e["breakpoint"] == "gym_leader"]
        gauntlet.STONE_GATE[gauntlet.GAME] = gyms[1]

import plan_gauntlet as pg  # noqa: E402
from nuzlocke_env import ORDER, NuzlockeEnv  # noqa: E402


def matchups(seed: int, slice_len: int = 405):
    env = NuzlockeEnv(seed=seed, slice_len=slice_len)
    rows = []

    def won(self):  # instead of a battle: record the matchup, win with nobody dead
        player, enemy, entry = self._packed_matchup(self.party)
        rows.append({"seed": seed, "i": self.trainer_idx, "trainer": entry["trainer_name"],
                     "breakpoint": entry["breakpoint"], "player": player, "enemy": enemy})
        return True, [True] * len(self.party), [{}] * len(self.party)

    env._run_battle = won.__get__(env)
    env.reset(seed=seed)
    pg.play(env, lam=0.0, verbose=False, fast=True, seed=seed)
    env.runner.bridge.close()
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="300-303", help="a range a-b or a comma list")
    ap.add_argument("--slice", type=int, default=len(ORDER))
    ap.add_argument("--out", default="logs/bdsp_matchups.jsonl")
    ap.add_argument("--game", default="bdsp", help="data/<game> (read at import, see the top of the file)")
    args = ap.parse_args()
    a, _, b = args.seeds.partition("-")
    seeds = range(int(a), int(b) + 1) if b else [int(s) for s in args.seeds.split(",")]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w") as f:
        for s in seeds:
            rows = matchups(s, args.slice)
            f.write("".join(json.dumps(r) + "\n" for r in rows))
            print(f"seed {s}: {len(rows)} matchups", flush=True)


if __name__ == "__main__":
    main()
