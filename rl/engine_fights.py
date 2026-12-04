"""A game's trainer fights entirely on poke-engine's BDSP build, no Showdown at all: the starting
state from the game folder (rl/game_state.py), the fight from poke_engine_bdsp.bdsp_play (MCTS
against the Gen 4 AI model vs the Gen 4 AI). For BDSP this is the engine path of rl/bdsp_fights.py
without its Showdown dump; for Luminescent, whose changed species and moves Showdown's gen 8
data cannot play, it is the only simulator (its changed moves: POKE_ENGINE_MOVE_PATCH, set here
from data/<game>/engine_moves.txt when the file exists).

    uv run python rl/bdsp_matchups.py --game luminescent --seeds 300 --out logs/lumi_matchups.jsonl
    uv run python rl/engine_fights.py --game luminescent --matchups logs/lumi_matchups.jsonl --seed 300
"""

import argparse
import json
import multiprocessing as mp
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def fight(job) -> dict:
    row, n, iterations, game, seed = job
    patch = ROOT / "data" / game / "engine_moves.txt"
    if patch.exists():
        os.environ["POKE_ENGINE_MOVE_PATCH"] = str(patch)  # before the engine builds its move table
    from rl import convert, game_state
    convert.use_bdsp()
    rng, res, t0 = random.Random(seed), [], time.time()
    size = row["player"].count("]") + 1
    for _ in range(n):
        st = game_state.state(row["player"], row["enemy"], game)
        won, fainted, turns, timed_out, *_ = convert.pe.bdsp_play(st, iterations, rng.randrange(1 << 62))
        res.append([won, sum(fainted[:size]), turns, timed_out])
    return {"i": row["i"], "trainer": row["trainer"], "breakpoint": row["breakpoint"], "battles": res,
            "seconds": time.time() - t0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", default="luminescent")
    ap.add_argument("--matchups", default="logs/lumi_matchups.jsonl")
    ap.add_argument("--seed", type=int, default=300)
    ap.add_argument("--every", type=int, default=20, help="every n-th route trainer (bosses: all)")
    ap.add_argument("--battles", type=int, default=8)
    ap.add_argument("--iterations", type=int, default=10000)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default="logs/engine_fights.jsonl")
    args = ap.parse_args()
    rows = [json.loads(x) for x in open(args.matchups)]
    rows = [r for r in rows if r["seed"] == args.seed and (r["breakpoint"] != "none" or r["i"] % args.every == 0)]
    t0 = time.time()
    with mp.get_context("spawn").Pool(args.workers) as pool:
        res = pool.map(fight, [(r, args.battles, args.iterations, args.game, 1000 * args.seed + r["i"]) for r in rows],
                       chunksize=1)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("".join(json.dumps(r) + "\n" for r in res))
    print(f"{args.game}: {len(res)} fights (seed {args.seed}), {args.battles} battles each, engine only "
          f"(MCTS {args.iterations} vs the Gen 4 AI)")
    print(f"  {'#':>3s} {'trainer':28s} {'bp':10s} {'win':>5s} {'deaths':>6s} {'turns':>5s} {'s':>5s}")
    for f in res:
        b = f["battles"]
        print(f"  {f['i']:3d} {f['trainer'][:28]:28s} {f['breakpoint'][:10]:10s} {sum(x[0] for x in b) / len(b):5.2f} "
              f"{sum(x[1] for x in b) / len(b):6.2f} {sum(x[2] for x in b) / len(b):5.1f} {f['seconds']:5.1f}"
              + (f"  turn-cap losses {sum(x[3] for x in b)}" if any(x[3] for x in b) else ""))
    allb = [x for f in res for x in f["battles"]]
    print(f"  all: win {sum(x[0] for x in allb) / len(allb):.3f}, deaths a fight {sum(x[1] for x in allb) / len(allb):.3f}; "
          f"{sum(f['seconds'] for f in res):.0f} s summed, {time.time() - t0:.0f} s wall")


if __name__ == "__main__":
    main()
