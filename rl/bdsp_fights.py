"""BDSP trainer fights on the Rust engine against the same fights on Showdown, fight by fight.

Showdown path = what plan_gauntlet.py plays: scripts/runner.py's SimBattleRunner, the calc bot with
rollout search (--search k,r, every fight searched as with --search-all) against the Python Gen 4
AI (ai_util/bdsp_ai.py). Engine path = the whole fight on poke-engine's BDSP build
(poke_engine_bdsp.bdsp_play): MCTS against the Rust Gen 4 AI model, --iterations a decision, the
enemy = the Rust Gen 4 AI, every turn's outcome drawn from the engine. Only the starting position
comes from Showdown (a dump at turn 1, so both paths start from the same stats and sets).

Fights: one seed's run from rl/bdsp_matchups.py, every boss (gym, rival, Galactic, League) and
every --every-th route trainer. Per fight --battles battles on each path: P(win), mean deaths, time.

    uv run python rl/bdsp_fights.py --seed 300 --battles 8 --workers 6     # ~5 min
"""

import argparse
import json
import multiprocessing as mp
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

FORMAT = "gen8customgamenogimmicks"


def fight(job) -> dict:
    row, n, iterations, search, seed = job
    import runner
    from ai_util.sim import SimBattle
    from rl import convert
    convert.use_bdsp()
    runner.ENEMY = "bdsp"
    r = runner.SimBattleRunner(policy="calc", search=search)
    rng = random.Random(seed)
    out = {"i": row["i"], "trainer": row["trainer"], "breakpoint": row["breakpoint"],
           "size": [row["player"].count("]") + 1, row["enemy"].count("]") + 1],
           "showdown": [], "engine": [], "issues": []}
    t0 = time.time()
    for _ in range(n):
        res = r.run(row["player"], row["enemy"], boss=True)
        if res is not None:
            out["showdown"].append([res[0], sum(not a for a in res[1])])
    out["showdown_s"] = time.time() - t0
    t0 = time.time()
    for _ in range(n):
        sb = SimBattle(r.bridge, FORMAT, row["player"], row["enemy"], seed=[rng.randrange(1 << 16) for _ in range(4)])
        state, issues = convert.to_engine(r.bridge.call(op="dump", id=sb.id))
        sb.close()
        out["issues"] += issues
        won, fainted, turns, timed_out = convert.pe.bdsp_play(state, iterations, rng.randrange(1 << 62))
        out["engine"].append([won, sum(fainted[:out["size"][0]])])  # the engine pads a side to six fainted slots
        out["engine_timeouts"] = out.get("engine_timeouts", 0) + timed_out
    out["engine_s"] = time.time() - t0
    r.bridge.close()
    return out


def summary(f: dict, path: str) -> tuple[float, float]:
    rs = f[path]
    return (sum(w for w, _ in rs) / len(rs), sum(d for _, d in rs) / len(rs)) if rs else (float("nan"),) * 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--matchups", default="logs/bdsp_matchups.jsonl")
    ap.add_argument("--seed", type=int, default=300, help="which run's matchups")
    ap.add_argument("--every", type=int, default=20, help="every n-th route trainer (bosses: all)")
    ap.add_argument("--battles", type=int, default=8)
    ap.add_argument("--iterations", type=int, default=10000)
    ap.add_argument("--search", default="9,8", help="the Showdown path's search width k,r")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default="logs/bdsp_fights.jsonl")
    args = ap.parse_args()
    rows = [json.loads(x) for x in open(args.matchups)]
    rows = [r for r in rows if r["seed"] == args.seed and (r["breakpoint"] != "none" or r["i"] % args.every == 0)]
    search = tuple(int(x) for x in args.search.split(","))
    jobs = [(r, args.battles, args.iterations, search, 1000 * args.seed + r["i"]) for r in rows]
    t0 = time.time()
    with mp.get_context("spawn").Pool(args.workers) as pool:
        res = pool.map(fight, jobs, chunksize=1)
    wall = time.time() - t0
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("".join(json.dumps(r) + "\n" for r in res))

    print(f"{len(res)} fights (seed {args.seed}), {args.battles} battles each a path; Showdown: calc bot + search "
          f"{args.search} vs the Python Gen 4 AI; engine: MCTS {args.iterations} vs the Rust Gen 4 AI\n")
    print(f"  {'#':>3s} {'trainer':28s} {'bp':10s} {'win sd':>7s} {'win en':>7s} {'dth sd':>7s} {'dth en':>7s} {'s sd':>6s} {'s en':>6s}")
    for f in res:
        (ws, ds), (we, de) = summary(f, "showdown"), summary(f, "engine")
        print(f"  {f['i']:3d} {f['trainer'][:28]:28s} {f['breakpoint'][:10]:10s} {ws:7.2f} {we:7.2f} {ds:7.2f} {de:7.2f} "
              f"{f['showdown_s']:6.1f} {f['engine_s']:6.1f}" + (f"  engine turn-cap losses {f['engine_timeouts']}"
                                                                 if f.get("engine_timeouts") else "") + (f"  issues {sorted(set(f['issues']))}" if f["issues"] else ""))
    ok = [f for f in res if f["showdown"] and f["engine"]]
    sw = [summary(f, "showdown") for f in ok]
    en = [summary(f, "engine") for f in ok]
    n = len(ok)
    same_win = sum((a[0] >= 0.5) == (b[0] >= 0.5) for a, b in zip(sw, en)) / n
    clean = lambda f, p: sum(w and d == 0 for w, d in f[p]) / len(f[p])  # noqa: E731
    print(f"\n  fights compared: {n}")
    print(f"  mean P(win):     Showdown {sum(a[0] for a in sw) / n:.3f}   engine {sum(b[0] for b in en) / n:.3f}   "
          f"mean |diff| {sum(abs(a[0] - b[0]) for a, b in zip(sw, en)) / n:.3f}")
    print(f"  mean deaths:     Showdown {sum(a[1] for a in sw) / n:.3f}   engine {sum(b[1] for b in en) / n:.3f}   "
          f"mean |diff| {sum(abs(a[1] - b[1]) for a, b in zip(sw, en)) / n:.3f}")
    print(f"  clean wins:      Showdown {sum(clean(f, 'showdown') for f in ok) / n:.3f}   engine {sum(clean(f, 'engine') for f in ok) / n:.3f}")
    print(f"  same majority outcome (win / loss): {same_win:.1%}")
    ts, te = sum(f["showdown_s"] for f in res), sum(f["engine_s"] for f in res)
    print(f"  time (summed over workers): Showdown {ts:.0f} s, engine {te:.0f} s, speed-up {ts / max(te, 1e-9):.1f}x; wall {wall:.0f} s")


if __name__ == "__main__":
    main()
