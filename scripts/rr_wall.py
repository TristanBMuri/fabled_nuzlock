"""Team choice at a wall (NOTEBOOK 2026-12-04, N3): scripted runs up to a boss, then `cover`'s six and
the `searched` chooser's other candidate sixes from the same box, each on several battle seeds, the
fight only. Does any six in the box beat the boss clearly more often than `cover`'s?

    uv run python scripts/rr_wall.py --seeds 3100-3129 --fight 18 --workers 10 --out logs/rr_wall18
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
import rr_team_probe as tp  # noqa: E402


def wall(seed: int, t: int, sixes: int, salts: int) -> dict | None:
    game = rr.RRGame("cover")
    game.start(seed)
    while game.fight() is not None and game.fights[game.i] < t:
        game.play()
    if game.fight() is None or game.fights[game.i] != t:
        return None  # the run ended before the wall
    box = list(game.box())
    ctx = tp.setup(rr.probe_args(seed, "cover"), f"#{t}", announce=False)
    alive = [s for s in box if tp.mon_of(ctx, s) is not None]
    cover = tuple(tp.choose(ctx, alive))
    cands = [cover] + [c for c in tp.searched_cands(ctx, tp.expand_box(ctx, alive), sixes) if tuple(c) != cover][:sixes - 1]
    ctx.bridge.close()
    rows = []
    for six in cands:
        outs = [rr.fight(seed, "cover", t, box, tuple(six), salt=s) for s in range(1, salts + 1)]
        rows.append({"six": list(six), "won": sum(o["won"] for o in outs), "deaths": sum(len(o["died"]) for o in outs) / salts,
                     "table": outs[0]["table"]})
    return {"seed": seed, "t": t, "box": box, "salts": salts, "sixes": rows}


def worth(seed: int, t: int, sixes: int, salts: int) -> dict | None:
    """A mon's worth, measured (project_overview.md: V with it - V without it): the scripted run from the
    state before fight t with the whole box, and with each box mon taken out in turn, on the same battle
    seeds, played to the end. Per variant [[won fight t, deaths in it, fights cleared from here]] per seed."""
    import rr_state
    game = rr.RRGame("cover")
    game.start(seed)
    while game.fight() is not None and game.fights[game.i] < t:
        game.play()
    if game.fight() is None or game.fights[game.i] != t:
        return None
    a = rr_state.table(game, t)
    mons = {k: {"species": v["mon"]["species"], "bst": sum(v["mon"]["base"].values()), "safe": sum(bool(c and c[0]) for c in v["vs"]),
                "race": sum(bool(c and c[1]) for c in v["vs"])} for k, v in a["mons"].items()}

    def play(out: str | None) -> list:
        outs = []
        for salt in range(1, salts + 1):
            g = game.clone(salt)
            if out:
                g.box_.remove(out)
            row = next((x for x in g.play() if "won" in x), None)
            while g.fight() is not None:
                g.play()
            outs.append([bool(row and row["won"]), len(row["died"]) if row else 0, g.cleared() - game.cleared()])
        return outs
    return {"seed": seed, "t": t, "box": list(game.box()), "mons": mons, "all": play(None), "without": {m: play(m) for m in game.box()}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", default="3100-3129")
    ap.add_argument("--fight", type=int, default=18)
    ap.add_argument("--sixes", type=int, default=12)
    ap.add_argument("--salts", type=int, default=8)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--out", default="logs/rr_wall18")
    ap.add_argument("--worth", action="store_true", help="each box mon's measured worth instead (the run without it)")
    args = ap.parse_args()
    a, b = (int(x) for x in args.seeds.split("-"))
    n = b - a + 1
    with ProcessPoolExecutor(args.workers, mp_context=mp.get_context("spawn")) as pool, open(f"{args.out}.jsonl", "a") as f:
        for r in pool.map(worth if args.worth else wall, range(a, b + 1), [args.fight] * n, [args.sixes] * n, [args.salts] * n):
            if r:
                f.write(json.dumps(r) + "\n")
                f.flush()
            if r and args.worth:
                print(f"seed {r['seed']}: box {len(r['box'])}, whole box clears {sum(x[2] for x in r['all']) / len(r['all']):.1f}", flush=True)
            elif r:
                best = max(r["sixes"], key=lambda x: (x["won"], -x["deaths"]))
                print(f"seed {r['seed']}: box {len(r['box'])}, cover {r['sixes'][0]['won']}/{r['salts']} ({r['sixes'][0]['deaths']:.1f} deaths), "
                      f"best of {len(r['sixes'])} {best['won']}/{r['salts']} ({best['deaths']:.1f})", flush=True)


if __name__ == "__main__":
    main()
