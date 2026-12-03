"""engine_diff.py on BDSP trainer fights: the same turn on Showdown (gen8customgamenogimmicks,
what plan_gauntlet.py plays) and on poke-engine's Gen 8 build.

Matchups from rl/bdsp_matchups.py (the run's own boxes against every trainer in order); per
sampled matchup `--per` random-move positions, each compared as engine_diff.compare does
(the engine's outcome table vs --samples Showdown replays).

    uv run python rl/bdsp_matchups.py --seeds 300-303
    uv run python rl/bdsp_engine_diff.py --positions 1000 --workers 6   # ~1 min
    uv run python rl/bdsp_engine_diff.py --positions 1000 --build gen8  # before the port
"""

import argparse
import json
import multiprocessing as mp
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

FORMAT = "gen8customgamenogimmicks"


def _work(job):
    rows, per, samples, seed, build = job
    from ai_util.sim import SimBridge
    from rl import convert
    from rl.engine_diff import compare, positions
    if build == "bdsp":
        convert.use_bdsp()
    bridge, rng, out = SimBridge(), random.Random(seed), []
    for row in rows:
        for bid, d, c1, c2 in positions(bridge, FORMAT, per, rng, (row["player"], row["enemy"])):
            rec = compare(bridge, bid, d, c1, c2, samples)
            rec.pop("_eng", None), rec.pop("_sd", None)
            out.append(rec | {"trainer_i": row["i"], "trainer": row["trainer"], "seed": row["seed"]})
    bridge.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--matchups", default="logs/bdsp_matchups.jsonl")
    ap.add_argument("--positions", type=int, default=1000)
    ap.add_argument("--per", type=int, default=2, help="positions per sampled matchup")
    ap.add_argument("--samples", type=int, default=200)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default="logs/bdsp_engine_diff.jsonl")
    ap.add_argument("--show", type=int, default=5)
    ap.add_argument("--build", choices=["bdsp", "gen8"], default="bdsp", help="the engine build (gen8: before the port)")
    args = ap.parse_args()
    from rl.engine_diff import report
    rows = [json.loads(x) for x in open(args.matchups)]
    rng = random.Random(args.seed)
    picked = rng.sample(rows, min(len(rows), -(-args.positions // args.per)))
    chunks = [picked[w::args.workers] for w in range(args.workers)]
    with mp.get_context("spawn").Pool(args.workers) as pool:
        recs = [r for part in pool.map(_work, [(c, args.per, args.samples, args.seed * 100 + w, args.build)
                                               for w, c in enumerate(chunks)]) for r in part]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("".join(json.dumps(r) + "\n" for r in recs))
    report(recs, args.samples, f"{FORMAT} BDSP trainers, {args.build} build", args.show)


if __name__ == "__main__":
    main()
