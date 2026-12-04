"""The first run-level value model (NOTEBOOK 2026-12-04, model design): hand-made summaries of the state
after the team is picked -> remaining fights cleared, and the fight about to be played (won; per team
member: dies). --hidden 0 is the linear model, --hidden 2 the small network with one shared body.

    uv run python rl/run_value.py --data logs/rr_round0.jsonl.gz                 # linear, prints its weights
    uv run python rl/run_value.py --data logs/rr_round0.jsonl.gz --hidden 2

Split by seed (--held: the last share of the seeds). The prediction gate, on the held-out seeds:
remaining fights against the mean for that fight number; won and died against the matchup-table rule
(the rate among training fights with as many enemy mons without a safe answer in the six: 0, 1, 2, 3+).
Targets: what the run went on to do (lambda 1, no discount; round zero has no model to bootstrap from).
"""

import argparse
import gzip
import json
import math
from collections import defaultdict

import torch

TEAM = ["foes without a safe answer in the six", "foes without a race winner in the six", "mean best margin of the six",
        "worst best margin of the six", "foes with exactly one safe answer in the six", "foes without a safe answer in the box",
        "enemy mons", "next fight is a boss", "fights to the boss", "foes without a safe answer in the box, later fights",
        "boss: foes without a safe answer in the box", "boss: foes without a race winner in the box",
        "boss: foes with exactly one safe answer in the box", "box mons that are an only safe answer ahead",
        "of those, in the six", "box size", "fights cleared so far", "level cap", "open dens"]
MON = ["safe answers (share of foes)", "races won (share of foes)", "mean margin", "worst margin", "leads", "an only safe answer ahead"]
base = lambda k: k.split(">")[0].split("~")[0]


def cover(vs: dict, keys, j: int, tier: int) -> set:
    """The caught mons among `keys` whose cell against enemy mon j has the tier (0 safe, 1 race)."""
    return {base(k) for k in keys if k in vs and vs[k][j] and vs[k][j][tier]}


def features(r: dict) -> tuple[list, list]:
    """(team-level summaries, one row per team member)."""
    a0, team = r["ahead"][0], r["team"]
    vs, n = a0["vs"], a0["foes"]
    best = [max((vs[k][j][2] for k in team if k in vs and vs[k][j]), default=-9.0) for j in range(n)]
    boss = r["ahead"][-1] if r["ahead"][-1]["boss"] else None
    box_safe = lambda a, j: cover(a["vs"], a["vs"], j, 0)
    only = set().union(*[box_safe(a, j) for a in r["ahead"] for j in range(a["foes"]) if len(box_safe(a, j)) == 1])
    t = [sum(not cover(vs, team, j, 0) for j in range(n)), sum(not cover(vs, team, j, 1) for j in range(n)), sum(best) / n, min(best),
         sum(len(cover(vs, team, j, 0)) == 1 for j in range(n)), sum(not box_safe(a0, j) for j in range(n)), n, float(a0["boss"]),
         len(r["ahead"]), sum(not box_safe(a, j) for a in r["ahead"][1:] for j in range(a["foes"])),
         sum(not box_safe(boss, j) for j in range(boss["foes"])) if boss else 0,
         sum(not cover(boss["vs"], boss["vs"], j, 1) for j in range(boss["foes"])) if boss else 0,
         sum(len(box_safe(boss, j)) == 1 for j in range(boss["foes"])) if boss else 0,
         len(only), sum(base(k) in only for k in team), len(r["box"]), r["n"], a0["cap"], r["dens"]]
    mons = []
    for i, k in enumerate(team):
        c = [x for x in vs.get(k, []) if x]
        mons.append([sum(x[0] for x in c) / n, sum(x[1] for x in c) / n, sum(x[2] for x in c) / max(len(c), 1),
                     min((x[2] for x in c), default=-9.0), float(i == 0), float(base(k) in only)])
    return t, mons


class Net(torch.nn.Module):
    def __init__(self, hidden: int, width: int = 32):
        super().__init__()
        layers, d = [], len(TEAM)
        for _ in range(hidden):
            layers += [torch.nn.Linear(d, width), torch.nn.ReLU()]
            d = width
        self.body = torch.nn.Sequential(*layers)  # hidden 0: the identity, so every output is linear in the summaries
        self.value, self.won, self.died = torch.nn.Linear(d, 1), torch.nn.Linear(d, 1), torch.nn.Linear(d + len(MON), 1)

    def forward(self, t, m):  # t: fights x TEAM, m: fights x 6 x MON
        h = self.body(t)
        return self.value(h).squeeze(-1), self.won(h).squeeze(-1), self.died(torch.cat([h[:, None].expand(-1, 6, -1), m], -1)).squeeze(-1)


def tensors(rows, mu=None, sd=None):
    F = [features(r) for r in rows]
    t = torch.tensor([f[0] for f in F], dtype=torch.float32)
    m = torch.zeros(len(rows), 6, len(MON))
    mask, died = torch.zeros(len(rows), 6), torch.zeros(len(rows), 6)
    for i, (r, f) in enumerate(zip(rows, F)):
        m[i, :len(f[1])] = torch.tensor(f[1])
        mask[i, :len(f[1])] = 1
        died[i, :len(f[1])] = torch.tensor([float(d) for d in r["died"]])
    mu, sd = (t.mean(0), t.std(0).clamp_min(1e-6)) if mu is None else (mu, sd)
    return (t - mu) / sd, m, mask, died, torch.tensor([r["left"] / 10 for r in rows]), torch.tensor([float(r["won"]) for r in rows]), mu, sd


def loss(net, t, m, mask, died, left, won):
    v, w, d = net(t, m)
    bce = torch.nn.functional.binary_cross_entropy_with_logits
    return torch.nn.functional.huber_loss(v, left) + bce(w, won) + (bce(d, died, reduction="none") * mask).sum() / mask.sum()


def logloss(p, y) -> float:
    return -sum(math.log(min(max(q, 1e-6), 1 - 1e-6) if t else 1 - min(max(q, 1e-6), 1 - 1e-6)) for q, t in zip(p, y)) / len(y)


def check(net, mu, sd, path: str) -> None:
    """The ranking gate on a branched check set (scripts/rr_data.py --check): per state several sixes with
    their real outcomes `outs` = [[won, deaths in the fight, fights cleared from here]] per battle seed."""
    import statistics as st
    rows = [json.loads(x) for x in gzip.open(path, "rt")]
    T = tensors([{**r, "died": [False] * len(r["team"]), "left": 0, "won": True} for r in rows], mu, sd)
    with torch.no_grad():
        v, w, d = net(T[0], T[1])
    deaths = (torch.sigmoid(d) * T[2]).sum(1).tolist()
    states = defaultdict(list)
    for r, a, b, c in zip(rows, (v * 10).tolist(), torch.sigmoid(w).tolist(), deaths):
        o = r["outs"]
        states[r["seed"]].append({"script": not r["deviated"], "value": a, "win": b, "deaths": -c, "left": st.mean(x[2] for x in o),
                                  "died": st.mean(x[1] for x in o), "won": st.mean(x[0] for x in o), "sd": st.pstdev(x[2] for x in o)})
    S = list(states.values())
    se = lambda x: st.stdev(x) / len(x) ** 0.5
    print(f"\ncheck set {path}: {len(S)} states, {len(rows)} sixes, {len(rows[0]['outs'])} battle seeds each")
    print(f"  fights cleared, same state and six, SD across battle seeds {st.mean(x['sd'] for s in S for x in s):.2f}; "
          f"SD between the sixes of a state {st.mean(st.pstdev(x['left'] for x in s) for s in S):.2f}; "
          f"states where the sixes differ at all {sum(len({round(x['left'], 3) for x in s}) > 1 for s in S)}")
    script = lambda s: next(x for x in s if x["script"])
    for key, name in (("value", "most remaining fights"), ("deaths", "fewest deaths"), ("win", "highest win chance")):
        top = [max(s, key=lambda x: x[key]) for s in S]
        dl, dd = [t["left"] - script(s)["left"] for t, s in zip(top, S)], [t["died"] - script(s)["died"] for t, s in zip(top, S)]
        print(f"  first-ranked by {name}: the script's six in {sum(t['script'] for t in top)}/{len(S)}; against the script's six "
              f"{st.mean(dl):+.2f} ± {se(dl):.2f} fights, {st.mean(dd):+.2f} ± {se(dd):.2f} deaths in the fight")
    rnd = [st.mean(x["left"] for x in s if not x["script"]) - script(s)["left"] for s in S if len(s) > 1]
    best = [max(x["left"] for x in s) - script(s)["left"] for s in S]
    print(f"  random variations against the script's six {st.mean(rnd):+.2f} ± {se(rnd):.2f} fights; the best six in hindsight {st.mean(best):+.2f}")

    def corr(a, b):
        ma, mb = st.mean(a), st.mean(b)
        den = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
        return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / den if den else None
    for key, real, name in (("value", "left", "remaining fights"), ("deaths", "died", "deaths (sign flipped)"), ("win", "won", "won")):
        cs = [c for s in S if (c := corr([x[key] for x in s], [(-1 if real == "died" else 1) * x[real] for x in s])) is not None]
        print(f"  within a state, predicted ~ real {name}: correlation {st.mean(cs):+.2f} over {len(cs)} states with any difference")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="logs/rr_round0.jsonl.gz")
    ap.add_argument("--hidden", type=int, default=0)
    ap.add_argument("--held", type=float, default=0.2, help="share of the seeds held out")
    ap.add_argument("--epochs", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--check", help="a branched check set: the ranking gate, with the model fitted on all of --data")
    args = ap.parse_args()
    torch.manual_seed(args.seed)
    rows = [json.loads(x) for x in gzip.open(args.data, "rt")]
    seeds = sorted({r["seed"] for r in rows})
    cut = seeds[int(len(seeds) * (1 - args.held))]
    val_cut = seeds[int(len(seeds) * (1 - args.held) * 0.85)]  # the network's early stopping: the last training seeds
    tr, va, te = ([r for r in rows if lo <= r["seed"] < hi] for lo, hi in ((0, val_cut), (val_cut, cut), (cut, 10 ** 9)))
    fit = rows if args.check else tr if args.hidden else tr + va
    X = tensors(fit)
    mu, sd = X[6], X[7]
    net = Net(args.hidden)
    opt = torch.optim.Adam(net.parameters(), lr=0.01, weight_decay=1e-4)
    best, state, since = 1e9, None, 0
    for epoch in range(args.epochs):
        opt.zero_grad()
        l = loss(net, *X[:6])
        l.backward()
        opt.step()
        if args.hidden and epoch % 10 == 0:
            with torch.no_grad():
                lv = loss(net, *tensors(va, mu, sd)[:6]).item()
            if lv < best - 1e-4:
                best, state, since = lv, {k: v.clone() for k, v in net.state_dict().items()}, 0
            elif (since := since + 1) >= 20:
                break
    if state:
        net.load_state_dict(state)
    if args.check:
        return check(net, mu, sd, args.check)
    T = tensors(te, mu, sd)
    with torch.no_grad():
        v, w, d = net(T[0], T[1])
    # the baselines of the prediction gate, fitted on the same training fights
    by_n, glob = defaultdict(list), sum(r["left"] for r in fit) / len(fit)
    for r in fit:
        by_n[r["n"]].append(r["left"])
    bucket = lambda r: min(int(features(r)[0][0]), 3)
    rule_w, rule_d = defaultdict(list), defaultdict(list)
    for r in fit:
        rule_w[bucket(r)].append(r["won"])
        rule_d[bucket(r)] += r["died"]
    mean = lambda x: sum(x) / len(x)
    rate = lambda x: (sum(x) + 1) / (len(x) + 2)  # a bucket's rate, never exactly 0 or 1
    mae = lambda p: mean([abs(a - r["left"]) for a, r in zip(p, te)])
    print(f"{len(rows)} fights, {len(seeds)} seeds; fitted on {len(fit)} fights, held out {len(te)} fights of {len({r['seed'] for r in te})} seeds; "
          f"hidden layers {args.hidden}, stopped at epoch {epoch}")
    print(f"remaining fights, mean abs error:  model {mae((v * 10).tolist()):.2f}   mean for that fight number {mae([mean(by_n[r['n']]) if by_n[r['n']] else glob for r in te]):.2f}   one mean {mae([glob] * len(te)):.2f}")
    won = [r["won"] for r in te]
    print(f"won, log loss:                     model {logloss(torch.sigmoid(w).tolist(), won):.3f}   table rule {logloss([rate(rule_w[bucket(r)]) for r in te], won):.3f}   one rate {logloss([mean([r['won'] for r in fit])] * len(te), won):.3f}")
    dy = [x for r in te for x in r["died"]]
    dp = [p for r, row in zip(te, torch.sigmoid(d).tolist()) for p in row[:len(r["died"])]]
    print(f"died (per team member), log loss:  model {logloss(dp, dy):.3f}   table rule {logloss([rate(rule_d[bucket(r)]) for r in te for _ in r['died']], dy):.3f}   one rate {logloss([mean([x for r in fit for x in r['died']])] * len(dy), dy):.3f}")
    if not args.hidden:
        print("\nlinear weights per standard deviation of the summary (remaining fights | won, log odds):")
        for name, a, b in sorted(zip(TEAM, (net.value.weight[0] * 10).tolist(), net.won.weight[0].tolist()), key=lambda x: -abs(x[1])):
            print(f"  {a:+6.2f} | {b:+5.2f}  {name}")
        print("died, log odds per unit of the member's own summary:")
        for name, a in zip(MON, net.died.weight[0, len(TEAM):].tolist()):
            print(f"  {a:+6.2f}  {name}")


if __name__ == "__main__":
    main()
