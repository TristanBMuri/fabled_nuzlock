"""Round-zero data for the run-level value model (NOTEBOOK 2026-12-04, model design decision 1):
scripted Radical Red runs where, with probability --p, the fight's six is the `cover` chooser's six
with one to three members swapped for other candidates (a legal team: one per caught mon, one mega
stone). One gzip JSON line per fight played:

    {seed, t, n (fights cleared before it), box, script (the chooser's six), team (the six played),
     deviated, dens (open dens), ahead: [{t, boss, cap, foes, vs: {candidate: [[safe, race, margin] per
     enemy mon]}, mega: [candidates holding a stone]}] up to the next boss, won, died (per team member),
     left (fights the run cleared from here on, this one included)}

    uv run python scripts/rr_data.py --seeds 1000-1299 --workers 10 --out logs/rr_round0
"""

import argparse
import gzip
import json
import multiprocessing as mp
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import rr_run as rr  # noqa: E402
import rr_state  # noqa: E402
import rr_team_probe as tp  # noqa: E402


def legal(team, mega: list, box: list) -> bool:
    base = [tp.base_species(k) for k in team]
    return all(base.count(b) <= box.count(b) for b in base) and sum(k in mega for k in team) <= 1


def deviate(rng: random.Random, six: tuple, cands: list, mega: list, box: list) -> tuple:
    """The six with one to three members swapped for other candidates, still legal (the same six if
    the box offers nothing else)."""
    team = list(six)
    for _ in range(rng.randint(1, 3)):
        i = rng.randrange(len(team))
        swaps = [c for c in cands if c not in team and legal(team[:i] + [c] + team[i + 1:], mega, box)]
        if swaps:
            team[i] = rng.choice(swaps)
    return tuple(team)


def run(seed: int, p: float) -> list[dict]:
    game, rng, recs = rr.RRGame("cover"), random.Random(f"deviate-{seed}"), []
    game.start(seed)
    while game.fight() is not None:
        t, box = game.fights[game.i], list(game.box())
        six = rr.fight(seed, "cover", t, box, None, play=False)
        if "keys" not in six:  # no team data: the run skips this fight
            game.play()
            continue
        s = rr_state.state(game)
        script, a0 = tuple(six["keys"]), s["ahead"][0]["mons"]
        team = deviate(rng, script, list(a0), [k for k, v in a0.items() if "mega" in v["mon"]], box) if rng.random() < p else script
        rec = record(game, team, script, s)
        row = next(r for r in game.play(team) if "won" in r)
        recs.append({**rec, "won": row["won"], "died": [sp in row["died"] for sp in row["team"]]})
    for r in recs:
        r["left"] = game.cleared() - r["n"]
    return recs


def record(game, team: tuple, script: tuple, s: dict) -> dict:
    t = game.fights[game.i]
    return {"seed": game.seed, "t": t, "n": game.cleared(), "box": list(game.box()), "script": script, "team": team, "deviated": team != script,
            "dens": sum(bool(tl[0][1]) and tl[0][0] == t for tl in s["dens"].values()),
            "ahead": [{"t": a["t"], "boss": rr_state.BOSS(a["t"]), "cap": a["cap"], "foes": len(a["foes"]), "vs": {k: v["vs"] for k, v in a["mons"].items()},
                       "mega": [k for k, v in a["mons"].items() if "mega" in v["mon"]]} for a in s["ahead"]]}


def check(seed: int, teams: int, repeats: int, cont: int = 4) -> list[dict]:
    """The branched check set (model design decision 1): one state of a scripted run, at a random fight
    it reached; the script's six and teams - 1 deviations, each played `repeats` times on other battle
    seeds (salt 1..) and continued scripted to the end. One record per team: rr_data's fields, with
    `outs` = [[won, deaths in the fight, fights cleared from here on]] per repeat. The fights cleared after
    this one are the mean of `cont` scripted continuations of the box the fight left, played once per box."""
    game, rng = rr.RRGame("cover"), random.Random(f"check-{seed}")
    game.start(seed)
    trail = []
    while game.fight() is not None:  # the scripted run, a copy before every fight with team data
        six = rr.fight(seed, "cover", game.fights[game.i], game.box(), None, play=False)
        if "keys" in six:
            trail.append((game.clone(), tuple(six["keys"])))
        game.play()
    if not trail:
        return []
    at, script = rng.choice(trail)
    s = rr_state.state(at)
    cands, mega = list(s["ahead"][0]["mons"]), [k for k, v in s["ahead"][0]["mons"].items() if "mega" in v["mon"]]
    sixes = [script]
    for _ in range(50):
        if len(sixes) < teams and (d := deviate(rng, script, cands, mega, at.box())) not in sixes:
            sixes.append(d)
    recs, rest = [], {}  # rest: the run after this fight, by who died in it (the user, 2026-12-04: a fight
    for team in sixes:   # that leaves the same box is not played out again; a deathless win is one such box for every six)
        r = record(at, team, script, s)
        r["outs"] = []
        for salt in range(1, repeats + 1):
            g = at.clone(salt)
            row = next(x for x in g.play(team) if "won" in x)
            dead = frozenset(g.caught and set(at.box()) - set(g.box()))
            if row["won"] and dead not in rest:
                ends = []
                for cs in range(1, cont + 1):
                    c = g.clone(cs)
                    while c.fight() is not None:
                        c.play()
                    ends.append(c.cleared() - g.cleared())
                rest[dead] = sum(ends) / cont
            r["outs"].append([row["won"], len(row["died"]), row["won"] * (1 + rest[dead]) if row["won"] else 0])
        recs.append(r)
    return recs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", default="1000-1299", help="first-last")
    ap.add_argument("--p", type=float, default=0.3, help="probability that a fight's six is a deviation")
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--out", default="logs/rr_round0", help="writes <out>.jsonl.gz")
    ap.add_argument("--check", type=int, default=0, help="the branched check set instead: this many sixes per state (one state per seed)")
    ap.add_argument("--repeats", type=int, default=4, help="--check: battle seeds per six")
    ap.add_argument("--cont", type=int, default=4, help="--check: scripted continuations per box the fight leaves")
    args = ap.parse_args()
    a, b = (int(x) for x in args.seeds.split("-"))
    n, done = b - a + 1, 0
    with ProcessPoolExecutor(args.workers, mp_context=mp.get_context("spawn")) as pool, gzip.open(f"{args.out}.jsonl.gz", "at") as f:
        jobs = pool.map(check, range(a, b + 1), [args.check] * n, [args.repeats] * n, [args.cont] * n) if args.check else pool.map(run, range(a, b + 1), [args.p] * n)
        for recs in jobs:
            f.writelines(json.dumps(r) + "\n" for r in recs)
            done += 1
            print(f"{done} of {n} seeds, last: seed {recs[0]['seed'] if recs else '?'}, {len(recs)} records", flush=True)


if __name__ == "__main__":
    main()
