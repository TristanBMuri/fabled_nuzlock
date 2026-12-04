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
    row, n, iterations, search, seed, paths, full_info = job
    import runner
    from ai_util.sim import SimBattle
    from rl import convert
    convert.use_bdsp()
    runner.ENEMY = "bdsp"
    r = runner.SimBattleRunner(policy="calc", search=search, full_info=full_info)
    rng = random.Random(seed)
    out = {"i": row["i"], "trainer": row["trainer"], "breakpoint": row["breakpoint"],
           "size": [row["player"].count("]") + 1, row["enemy"].count("]") + 1], "issues": []}
    for path in paths:
        out[path], t0 = [], time.time()
        for _ in range(n):
            if path == "showdown":
                res = r.run(row["player"], row["enemy"], boss=True)
                if res is not None:
                    out[path].append([res[0], sum(not a for a in res[1])])
            elif path == "hybrid":  # Showdown's battle and Python AI, the engine's MCTS as the player
                sb = SimBattle(r.bridge, FORMAT, row["player"], row["enemy"], seed=[rng.randrange(1 << 16) for _ in range(4)],
                               full_info=full_info)
                sb.play({"p1": engine_brain(iterations, rng, r.player), "p2": r.enemy}, 100)
                st = sb.state()
                sb.close()
                out[path].append([st["winner"] == "p1", sum(m["fainted"] for m in st["p1"])])
                out["hybrid_timeouts"] = out.get("hybrid_timeouts", 0) + sb.timed_out
            else:
                sb = SimBattle(r.bridge, FORMAT, row["player"], row["enemy"], seed=[rng.randrange(1 << 16) for _ in range(4)])
                state, issues = convert.to_engine(r.bridge.call(op="dump", id=sb.id))
                sb.close()
                out["issues"] += issues
                won, fainted, turns, timed_out, *_ = convert.pe.bdsp_play(state, iterations, rng.randrange(1 << 62))
                out[path].append([won, sum(fainted[:out["size"][0]])])  # the engine pads a side to six fainted slots
                out["engine_timeouts"] = out.get("engine_timeouts", 0) + timed_out
        out[path + "_s"] = time.time() - t0
    r.bridge.close()
    return out


def engine_brain(iterations: int, rng, fallback):
    """p1 on Showdown, deciding by poke-engine MCTS against the Rust Gen 4 AI model on the
    converted state (the calc bot where the state does not convert)."""
    from rl import convert
    from rl.bdsp_ai_diff import _engine_to_showdown

    def brain(sb, side):
        d = sb.bridge.call(op="dump", id=sb.id)
        state, issues = convert.to_engine(d)
        if issues or len(d[side]["choices"]) <= 1:
            return fallback(sb, side)
        res = convert.pe.monte_carlo_tree_search_vs_ai(state, 60_000, iterations, seed=rng.randrange(1 << 30)).side_one
        return _engine_to_showdown(d, max(res, key=lambda o: o.visits).move_choice) or fallback(sb, side)
    return brain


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
    ap.add_argument("--full-info", action="store_true",
                    help="Showdown / hybrid: the Python AI (and the battler) see the other side's sets from turn one "
                         "(the engine path always does); default: the planner's partial information")
    ap.add_argument("--only", help="comma list of order indices (instead of bosses + every n-th)")
    ap.add_argument("--paths", default="showdown,engine",
                    help="showdown, hybrid (Showdown battle, the engine's MCTS as the player), engine")
    args = ap.parse_args()
    rows = [json.loads(x) for x in open(args.matchups)]
    only = {int(x) for x in args.only.split(",")} if args.only else None
    rows = [r for r in rows if r["seed"] == args.seed and
            (r["i"] in only if only else (r["breakpoint"] != "none" or r["i"] % args.every == 0))]
    search = tuple(int(x) for x in args.search.split(","))
    paths = args.paths.split(",")
    jobs = [(r, args.battles, args.iterations, search, 1000 * args.seed + r["i"], paths, args.full_info) for r in rows]
    t0 = time.time()
    with mp.get_context("spawn").Pool(args.workers) as pool:
        res = pool.map(fight, jobs, chunksize=1)
    wall = time.time() - t0
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("".join(json.dumps(r) + "\n" for r in res))

    print(f"{len(res)} fights (seed {args.seed}), {args.battles} battles each a path. showdown: calc bot + search "
          f"{args.search} vs the Python Gen 4 AI; hybrid: Showdown + Python AI, MCTS {args.iterations} as the player; "
          f"engine: MCTS {args.iterations} vs the Rust Gen 4 AI, all on poke-engine\n")
    print(f"  {'#':>3s} {'trainer':26s} {'bp':10s} " + " ".join(f"{'win ' + p[:2]:>6s} {'dth ' + p[:2]:>6s}" for p in paths)
          + " " + " ".join(f"{'s ' + p[:2]:>6s}" for p in paths))
    for f in res:
        cols = " ".join(f"{summary(f, p)[0]:6.2f} {summary(f, p)[1]:6.2f}" for p in paths)
        secs = " ".join(f"{f[p + '_s']:6.1f}" for p in paths)
        note = "".join(f"  {k.split('_')[0]} turn-cap losses {f[k]}" for k in ("engine_timeouts", "hybrid_timeouts") if f.get(k))
        print(f"  {f['i']:3d} {f['trainer'][:26]:26s} {f['breakpoint'][:10]:10s} {cols} {secs}{note}"
              + (f"  issues {sorted(set(f['issues']))}" if f["issues"] else ""))
    clean = lambda f, p: sum(w and d == 0 for w, d in f[p]) / len(f[p])  # noqa: E731
    print()
    for p in paths:
        ok = [f for f in res if f[p]]
        print(f"  {p:9s} P(win) {sum(summary(f, p)[0] for f in ok) / len(ok):.3f}  deaths {sum(summary(f, p)[1] for f in ok) / len(ok):.3f}"
              f"  clean wins {sum(clean(f, p) for f in ok) / len(ok):.3f}  time {sum(f[p + '_s'] for f in res):.0f} s")
    for a, b in [(a, b) for k, a in enumerate(paths) for b in paths[k + 1:]]:
        ok = [f for f in res if f[a] and f[b]]
        sa, sb = [summary(f, a) for f in ok], [summary(f, b) for f in ok]
        n = len(ok)
        print(f"  {a} vs {b}: mean |dP(win)| {sum(abs(x[0] - y[0]) for x, y in zip(sa, sb)) / n:.3f}, "
              f"mean |d deaths| {sum(abs(x[1] - y[1]) for x, y in zip(sa, sb)) / n:.3f}, same majority outcome "
              f"{sum((x[0] >= 0.5) == (y[0] >= 0.5) for x, y in zip(sa, sb))}/{n}, "
              f"speed-up {sum(f[a + '_s'] for f in res) / max(sum(f[b + '_s'] for f in res), 1e-9):.1f}x")
    print(f"  wall {wall:.0f} s")


if __name__ == "__main__":
    main()
