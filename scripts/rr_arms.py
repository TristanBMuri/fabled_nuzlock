"""Non-learned arms for the comparison (project_overview.md, P2), as team rules on top of the `cover` chooser.

keep (the hand-written look-ahead, NOTEBOOK 2026-12-04): before a fight that is not the boss, the box mons
that are the only safe answer to one of the next boss's mons stay out of the six, unless the six picked
without them leaves more enemy mons of this fight without a safe answer than the usual six does.

    uv run python scripts/rr_arms.py --arm keep --runs 36 --seed 1 --workers 10 --out results/rr_runs_keep
"""

import argparse
import json
import multiprocessing as mp
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import rr_run as rr  # noqa: E402
import rr_state  # noqa: E402
import rr_team_probe as tp  # noqa: E402
from run_env import RunEnv  # noqa: E402

safe_by = lambda a, keys, j: {tp.base_species(k) for k in keys if k in a["mons"] and a["mons"][k]["vs"][j] and a["mons"][k]["vs"][j][0]}


def keep(game) -> tuple[tuple | None, list]:
    """(the six, or None for the usual one; the mons kept out)."""
    ahead = rr_state.state(game)["ahead"]
    if len(ahead) < 2 or not rr_state.BOSS(ahead[-1]["t"]):
        return None, []
    a0, boss, box, t = ahead[0], ahead[-1], game.box(), game.fights[game.i]
    only = set()
    for j in range(len(boss["foes"])):
        if len(s := safe_by(boss, boss["mons"], j)) == 1:
            only |= s
    rest = [s for s in box if s not in only]
    if not only or not rest:
        return None, []
    usual = rr.fight(game.seed, "cover", t, box, None, play=False).get("keys")
    spare = rr.fight(game.seed, "cover", t, rest, None, play=False).get("keys")
    if not usual or not spare:
        return None, []
    bare = lambda six: sum(not safe_by(a0, six, j) for j in range(len(a0["foes"])))
    return (tuple(spare), sorted(only)) if bare(spare) <= bare(usual) else (None, [])


def run(seed: int, arm: str, out: str | None) -> dict:
    env = RunEnv(rr.RRGame("cover"), f"rr-{arm}")
    env.reset(seed)
    kept = 0
    while not env.done:
        team, only = keep(env.game)
        kept += team is not None
        env.step(team)
    res = {**env.row(), "kept": kept}
    if out:
        with open(f"{out}.jsonl", "a") as f:
            f.write(json.dumps(res) + "\n")
    print(f"seed {seed}: cleared {res['cleared']}, deaths {len(res['deaths'])}, fights with mons kept out {kept}", flush=True)
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arm", choices=("keep",), default="keep")
    ap.add_argument("--runs", type=int, default=36)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--out")
    args = ap.parse_args()
    with ProcessPoolExecutor(min(args.workers, args.runs), mp_context=mp.get_context("spawn")) as pool:
        list(pool.map(run, range(args.seed, args.seed + args.runs), [args.arm] * args.runs, [args.out] * args.runs))


if __name__ == "__main__":
    main()
