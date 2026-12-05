"""Non-learned arms for the comparison (project_overview.md, P2), as team rules on top of the `cover` chooser.

keep (the hand-written look-ahead, NOTEBOOK 2026-12-04): before a fight that is not the boss, the box mons
that are the only safe answer to one of the next boss's mons stay out of the six, unless the six picked
without them leaves more enemy mons of this fight without a safe answer than the usual six does.
routed (an upper bound, not a legal run): every location gives its best species against the next boss.
method (legal): in every location the player looks where the expected catch is best against the next boss
(grass by day or night, a rod); the species is drawn by rarity among those not caught yet.
searched / method-searched: at gym leaders and story bosses the six comes from the `searched` chooser
(candidate sixes played out on other battle seeds), elsewhere from `cover`.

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
from ai_util.matchup import edge as rr_arms_edge, race as rr_arms_race, safe as rr_arms_safe  # noqa: E402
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


class Routed(rr.RRGame):
    """routed: an upper bound for encounter routing (TODO G0), not a legal run. Each location gives the
    species of its tables (methods in hand, at or under the cap, not caught yet) with the most safe
    answers to the next boss, by the matchup table at that boss, instead of its random draw."""

    by_method = False  # arm `method`: only the method of a location is chosen

    def best(self, t: int) -> dict:
        """{species: (safe answers, races won, summed margin)} against the next boss from fight t on."""
        cache = self.__dict__.setdefault("scores", {})
        for boss in [x for x in self.fights[self.i:] if rr_state.BOSS(x)] + [self.fights[-1]]:
            try:  # the next boss with team data (the Ghost at #40 has none)
                ctx = cache.get(boss) or tp.setup(rr.probe_args(self.seed, "cover"), f"#{boss}", announce=False)
                break
            except KeyError:
                continue
        if boss not in cache:
            keys = tp.expand_box(ctx, [s for s in ctx.pool if tp.mon_of(ctx, s) is not None and s != "nincada"])
            rows, cache[boss] = tp.matchup_rows(ctx, keys), {}
            for k in keys:
                c = list(rows.get(k, {}).values())
                score = (sum(rr_arms_safe(x) for x in c), sum(rr_arms_race(x) for x in c), sum(rr_arms_edge(x) for x in c))
                cache[boss][tp.base_species(k)] = max(cache[boss].get(tp.base_species(k), (-1, 0, 0)), score)
            ctx.bridge.close()
        return cache[boss]

    def arrive(self) -> None:
        if self.fight() is None:
            return
        import random
        t = self.fights[self.i]
        cap, score = self.by[f"#{t}"][1], self.best(t)
        methods = dict(rr.rp.open_locations(t))
        tables = {name: [x for tb in m.values() for x in tb] for name, m in methods.items()}
        for sp, where in rr.rp.sample_box(random.Random(f"run-{self.seed}-{t}"), t, self.known, starter=self.starter, dens="off"):
            key = where.split(" / ")[0]
            if key in self.seen_where:
                continue
            self.seen_where.add(key)
            ok = lambda x: x["level"][0] <= cap and x["species"] in score and x["species"] not in self.caught
            options = [x["species"] for x in tables.get(key, []) if ok(x)]
            if options and self.by_method:  # legal: choose where to look, the draw stays random among the mons not caught yet
                value = lambda tb: sum(x["weight"] * (score[x["species"]][0] + 0.1 * score[x["species"]][1]) for x in tb) / sum(x["weight"] for x in tb)
                tb = max((tb for tb in ([x for x in m if ok(x)] for m in methods.get(key, {}).values()) if tb), key=value)
                sp = random.Random(f"run-{self.seed}-{t}-{key}").choices([x["species"] for x in tb], [x["weight"] for x in tb])[0]
            elif options:
                sp = max(options, key=lambda x: score[x])
            if sp not in self.caught or sp == "eevee":
                self.caught.add(sp)
                self.box_.append(sp)
        while self.den_rule == "now" and self.open_den():
            self.catch(1)


def run(seed: int, arm: str, out: str | None) -> dict:
    env = RunEnv(Routed("cover") if arm in ("routed", "method", "method-searched") else rr.RRGame("cover"), f"rr-{arm}")
    env.game.by_method = arm.startswith("method")
    if arm.endswith("searched"):  # gym leaders and story bosses: the `searched` chooser (12 candidate sixes, 4 screen battles each)
        rr.CANDS, env.game.boss_chooser = 12, "searched"
    env.reset(seed)
    kept = 0
    while not env.done:
        team, only = keep(env.game) if arm == "keep" else (None, [])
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
    ap.add_argument("--arm", choices=("keep", "routed", "method", "method-searched", "searched"), default="keep")
    ap.add_argument("--runs", type=int, default=36)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--out")
    args = ap.parse_args()
    with ProcessPoolExecutor(min(args.workers, args.runs), mp_context=mp.get_context("spawn")) as pool:
        list(pool.map(run, range(args.seed, args.seed + args.runs), [args.arm] * args.runs, [args.out] * args.runs))


if __name__ == "__main__":
    main()
