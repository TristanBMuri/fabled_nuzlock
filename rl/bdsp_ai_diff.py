"""The Gen 4 trainer AI in Rust (poke_engine_bdsp.bdsp_ai_choice_weighted) against the Python one
(ai_util/bdsp_ai.py) on the same BDSP positions, as rl/rr_ai_diff.py does for Radical Red.

Battles: BDSP trainer matchups from rl/bdsp_matchups.py, played on Showdown (SimBattle,
gen8customgamenogimmicks), p2 = the Python AI. p1 (--p1): `calc` = the planner's calc bot
(off-policy), `engine` = poke-engine MCTS against the Rust AI model (on-policy: the positions the
engine search reaches). At every p2 decision with more than one legal option both AIs give
their exact choice distributions.

Both AIs' random rolls are enumerated, so both distributions are exact:
  agree   the two AIs' most probable choices overlap
  p_py    how often independent draws of the two AIs pick the same option
  tv      total variation between the two distributions (0 = the same AI)

    uv run python rl/bdsp_ai_diff.py --battles 120 --workers 6                # off-policy
    uv run python rl/bdsp_ai_diff.py --battles 60 --p1 engine --workers 6     # on-policy
"""

import argparse
import json
import multiprocessing as mp
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FORMAT = "gen8customgamenogimmicks"


def _canon_py(dump: dict, order) -> str:
    from poke_env.battle.move import Move
    from poke_env.battle.pokemon import Pokemon
    from poke_env.data import to_id_str
    from rl import convert
    obj = getattr(order, "order", None)
    if isinstance(obj, Move):
        mid = "hiddenpower" if obj.id.startswith("hiddenpower") else obj.id
        return "none" if obj.id == "recharge" else convert._move_id(mid, dump["p2"]["pokemon"][0])
    if isinstance(obj, Pokemon):
        return f"switch {to_id_str(obj.species)}"
    return "default"


def _canon_rust(opt: str, dump: dict) -> str:
    """The binding names a switch by species; switch:<slot> (two of one species) by slot."""
    if opt.startswith("switch:"):
        return "switch " + dump["p2"]["pokemon"][int(opt.split(":")[1])]["species"]
    return opt


def _kind(c: str) -> str:
    return "switch" if c.startswith("switch") else "move"


class _Enum:
    """The Python AI's random rolls enumerated depth first: every sequence of outcomes once,
    each with its probability (the same walk as the Rust AI's Coins)."""

    def __init__(self):
        self.script, self.w, self.pos = [], [], 0

    def pick(self, weights: list) -> int:
        if self.pos == len(self.script):
            self.script.append(next(i for i, x in enumerate(weights) if x > 0))
            self.w.append(weights)
        self.pos += 1
        return self.script[self.pos - 1]

    def prob(self) -> float:
        p = 1.0
        for i, w in zip(self.script[:self.pos], self.w):
            p *= w[i]
        return p

    def next(self) -> bool:
        del self.script[self.pos:], self.w[self.pos:]
        self.pos = 0
        while self.script:
            i, w = self.script[-1] + 1, self.w[-1]
            while i < len(w) and w[i] == 0:
                i += 1
            if i < len(w):
                self.script[-1] = i
                return True
            self.script.pop(), self.w.pop()
        return False


class _Rand:
    """bdsp_ai's `random`, its draws taken from an _Enum."""

    def __init__(self, e):
        self.e = e

    def randrange(self, n):
        return self.e.pick([1 / n] * n)

    def choice(self, seq):
        return seq[self.e.pick([1 / len(seq)] * len(seq))]


def py_distribution(dump: dict, ai, mirror, cap: int = 20000) -> dict | None:
    """The Python AI's exact choice distribution (None past `cap` branches)."""
    from ai_util import bdsp_ai
    e, out, n = _Enum(), {}, 0
    odds, rnd = bdsp_ai._odds, bdsp_ai.random
    bdsp_ai._odds = lambda k: e.pick([(256 - k) / 256, k / 256]) == 0
    bdsp_ai.random = _Rand(e)
    try:
        while True:
            c = _canon_py(dump, ai.choose_move(mirror))
            out[c] = out.get(c, 0.0) + e.prob()
            n += 1
            if not e.next():
                return out
            if n >= cap:
                return None
    finally:
        bdsp_ai._odds, bdsp_ai.random = odds, rnd


def compare(dump: dict, ai, mirror, k: int) -> dict | None:
    from rl import convert
    state, issues = convert.to_engine(dump)
    if issues:
        return None
    py = py_distribution(dump, ai, mirror)
    if py is None:
        return None
    rust: dict[str, float] = {}
    for c, w in convert.pe.bdsp_ai_choice_weighted(state, "side_two"):
        c = _canon_rust(c, dump)
        rust[c] = rust.get(c, 0.0) + w
    top, py_top = max(rust.values()), max(py.values())
    first = max(py, key=py.get)
    debug = {}
    me, foe = mirror.active_pokemon, mirror.opponent_active_pokemon
    if me is not None and foe is not None and mirror.available_moves and not dump["p2"]["forced"]:
        debug = _debug(ai, mirror, me, foe, state)
    a1, a2 = dump["p1"]["pokemon"][0], dump["p2"]["pokemon"][0]
    tops = lambda d, t: {c for c, w in d.items() if w >= t - 1e-6}  # noqa: E731
    rec = {"turn": dump["turn"], "forced": bool(dump["p2"]["forced"]), "p1": a1["species"], "p2": a2["species"],
           "py": {c: round(w, 4) for c, w in py.items()}, "rust": {c: round(w, 4) for c, w in rust.items()},
           "agree": bool(tops(py, py_top) & tops(rust, top)),
           "p_py": round(sum(w * rust.get(c, 0.0) for c, w in py.items()), 4),
           "tv": round(0.5 * sum(abs(py.get(c, 0.0) - rust.get(c, 0.0)) for c in set(py) | set(rust)), 4),
           "kind": _kind(first), "state": state.to_string(), "debug": debug}
    if not rec["agree"]:
        best = max(rust, key=rust.get)
        rec["pattern"] = ("forced_switch" if rec["forced"] else
                          f"py_{_kind(first)}_vs_rust_{_kind(best)}" if _kind(first) != _kind(best) else
                          "switch_target" if _kind(first) == "switch" else f"move:{first}_vs_{best}")
    return rec


def _debug(ai, battle, me, foe, state) -> dict:
    """Per move, the Python and Rust (Basic, EvalAttack, Expert) deltas with every roll forced
    one way, then the other: {move: [py_true, rust_true, py_false, rust_false]} where they differ."""
    from ai_util import bdsp_ai
    from ai_util.calc_bot import stat
    from poke_env.battle import Field
    from rl import convert
    out, odds = {}, bdsp_ai._odds
    try:
        for coin in (True, False):
            bdsp_ai._odds = lambda n, c=coin: True if n == 0 else c
            tr = Field.TRICK_ROOM in battle.fields
            a, b = stat(me, "spe", True, battle), stat(foe, "spe", False, battle)
            ai._slower = a > b if tr else a < b
            py = {m.id: [ai._basic(battle, me, foe, m), ai._eval_attack(battle, me, foe, m), ai._expert(battle, me, foe, m)]
                  for m in battle.available_moves}
            rust = {c: list(d) for c, d in convert.pe.bdsp_ai_debug(state, "side_two", coin)}
            for mid, d in py.items():
                key = convert._move_id("hiddenpower" if mid.startswith("hiddenpower") else mid, {"hpType": ""})
                if rust.get(mid) != d:
                    out.setdefault(mid, {})[str(coin)] = [d, rust.get(mid)]
    finally:
        bdsp_ai._odds = odds
    return out


def _work(job):
    rows, k, p1_mode, full_info, iterations, seed = job
    from ai_util.bdsp_ai import BDSPAI
    from ai_util.calc_bot import calc_brain
    from ai_util.sim import SimBattle, SimBridge, order_to_choice
    from rl import convert
    convert.use_bdsp()
    rng = random.Random(seed)
    bridge, ai, calc, out = SimBridge(), BDSPAI(battle_format=FORMAT, start_listening=False, log_level=50), calc_brain(), []
    for row in rows:
        sb = SimBattle(bridge, FORMAT, row["player"], row["enemy"], full_info=full_info,
                       seed=[rng.randrange(1 << 16) for _ in range(4)])
        while not sb.ended and sb.turn <= 100:
            dump = bridge.call(op="dump", id=sb.id)
            picks = {}
            if sb.pending["p1"]:
                if p1_mode == "engine" and not convert.to_engine(dump)[1] and not dump["p1"]["forced"]:
                    state = convert.to_engine(dump)[0]
                    res = convert.pe.monte_carlo_tree_search_vs_ai(state, 60_000, iterations,
                                                                   seed=rng.randrange(1 << 30)).side_one
                    best = max(res, key=lambda o: o.visits).move_choice
                    picks["p1"] = _engine_to_showdown(dump, best) or sb.choice("p1", calc)
                else:
                    picks["p1"] = sb.choice("p1", calc)
            if sb.pending["p2"]:
                mirror = sb.mirrors["p2"]
                order = ai.choose_move(mirror)
                if len(dump["p2"]["choices"]) > 1 and not mirror.wait:
                    rec = compare(dump, ai, mirror, k)
                    if rec is not None:
                        out.append(rec | {"trainer": row["trainer"], "i": row["i"], "seed": row["seed"]})
                picks["p2"] = order_to_choice(order)
            if not picks:
                break
            sb.step(picks)
        sb.close()
    bridge.close()
    return out


def _engine_to_showdown(dump: dict, name: str) -> str | None:
    """An engine option name (move id, switch species or switch:<slot>) as a dump choice message."""
    from rl import convert
    name = name.removeprefix("switch ")
    for msg, cid in dump["p1"]["choices"]:
        if convert.engine_choice(dump, "p1", [msg, cid], True) == name or \
                convert.engine_choice(dump, "p1", [msg, cid]) == name:
            return msg
    return None


def report(recs: list) -> None:
    n = len(recs)
    if not n:
        print("no positions")
        return
    def line(name, rs):
        if rs:
            print(f"  {name:16s} n={len(rs):4d}  agree {sum(r['agree'] for r in rs) / len(rs):6.1%}  "
                  f"p_py {sum(r['p_py'] for r in rs) / len(rs):.3f}  tv {sum(r['tv'] for r in rs) / len(rs):.3f}")
    line("all", recs)
    line("moves", [r for r in recs if r["kind"] == "move" and not r["forced"]])
    line("vol. switches", [r for r in recs if r["kind"] == "switch" and not r["forced"]])
    line("forced switches", [r for r in recs if r["forced"]])
    print("  disagreement classes:")
    for p, c in Counter(r["pattern"] for r in recs if not r["agree"]).most_common(15):
        print(f"    {c:4d}  {p}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--matchups", default="logs/bdsp_matchups.jsonl")
    ap.add_argument("--battles", type=int, default=120)
    ap.add_argument("--k", type=int, default=32, help="Python AI picks per position")
    ap.add_argument("--p1", choices=["calc", "engine"], default="calc")
    ap.add_argument("--iterations", type=int, default=2000, help="--p1 engine: MCTS iterations a decision")
    ap.add_argument("--partial-info", action="store_true", help="the planner's default regime (AI sees what is revealed)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--bosses", action="store_true", help="only gym leaders, rivals, the League (breakpoints)")
    ap.add_argument("--out", default="logs/bdsp_ai_diff.jsonl")
    ap.add_argument("--rescore", help="re-run the current Rust build on a saved file's states")
    args = ap.parse_args()
    if args.rescore:
        from rl import convert
        convert.use_bdsp()
        recs = [json.loads(x) for x in open(args.rescore)]
        for r in recs:
            st = convert.pe.State.from_string(r["state"])
            rust = {}
            for c, w in convert.pe.bdsp_ai_choice_weighted(st, "side_two"):
                rust[c] = rust.get(c, 0.0) + w
            first = max(r["py"], key=r["py"].get)
            r["agree"] = rust.get(first, 0) >= max(rust.values()) - 1e-6
        report(recs)
        return
    rows = [json.loads(x) for x in open(args.matchups)]
    rows = [r for r in rows if r["breakpoint"] != "none"] if args.bosses else rows
    rng = random.Random(args.seed)
    picked = rng.sample(rows, min(args.battles, len(rows)))
    jobs = [(picked[w::args.workers], args.k, args.p1, not args.partial_info, args.iterations, args.seed * 100 + w)
            for w in range(args.workers)]
    with mp.get_context("spawn").Pool(args.workers) as pool:
        recs = [r for part in pool.map(_work, jobs) for r in part]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("".join(json.dumps(r) + "\n" for r in recs))
    print(f"{len(recs)} p2 decisions, {args.battles} battles, p1 = {args.p1}, "
          f"{'partial' if args.partial_info else 'full'} info")
    report(recs)


if __name__ == "__main__":
    main()
