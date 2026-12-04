"""What the run-level agent sees before a decision in a Radical Red run (NOTEBOOK 2026-12-04, the
run interface): complete information, no model code.

    state(game) -> {
      "fight":  (index, name) of the next fight,
      "box":    {key: [(fight, form, mega stone)]}      each living mon's timeline (RRGame.future),
      "ahead":  [fight tables up to and including the next boss]: the enemy mons, the arena, the cap and,
                per team candidate (a box key, its branches and stone choices), the mon as built for that
                fight (raw facts) and its matchup cell against every enemy mon (safe answer, wins the
                race, margin; ai_util.matchup),
      "items":  {"hand": {item: copies}, "arrive": [(fight, item, copies)]},
      "dens":   {den: [(fight, {stars: [species]})]}    the open Raid Dens (RRGame.dens),
    }

    uv run python scripts/rr_state.py --seed 1 --fights 8     # play 8 fights scripted, print the state
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import rr_run as rr  # noqa: E402
import rr_team_probe as tp  # noqa: E402
from ai_util.matchup import edge, race, safe  # noqa: E402
from poke_env.data import to_id_str  # noqa: E402

BOSS = lambda t: bool(rr.ORDER[t]["effect"]) or rr.ORDER[t]["name"] in rr.rp.LEADERS  # a gym leader or story boss


def facts(m, known: dict, moves: dict, mega: tuple | None = None) -> dict:
    """A built mon as raw facts; `mega`: the form its stone gives (species name, ability)."""
    sp = known[to_id_str(m.species)]
    out = {"species": to_id_str(m.species), "level": m.level, "types": sp["types"], "base": sp["baseStats"], "ability": m.ability,
           "item": m.item, "nature": m.nature, "moves": [{"id": x, **moves.get(x, {})} for x in m.moves]}
    if mega and (f := known.get(to_id_str(mega[0]))):
        out["mega"] = {"species": to_id_str(mega[0]), "types": f["types"], "base": f["baseStats"], "ability": mega[1]}
    return out


def table(game, t: int) -> dict:
    """Fight t against the living box. Cached on the game: a candidate's row does not depend on the
    rest of the box, so only mons caught since the last call are built (one bridge start, 0.5 s)."""
    cache, box = game.__dict__.setdefault("tables", {}), game.box()
    c = cache.setdefault(t, {"src": set(), "mons": {}})
    if new := [s for s in box if s not in c["src"]]:
        ctx = tp.setup(rr.probe_args(game.seed, game.chooser), f"#{t}", announce=False)
        keys = tp.expand_box(ctx, [s for s in new if tp.mon_of(ctx, s) is not None])
        rows, moves = tp.matchup_rows(ctx, keys), tp.load_game()["moves"]
        if "foes" not in c:
            c["foes"] = []
            for x in ctx.enemy_packed.split("]"):
                f = x.split("|")
                sp = ctx.known.get(to_id_str(f[1] or f[0]), {})
                c["foes"].append({"species": to_id_str(f[1] or f[0]), "level": int(f[10] or 100), "types": sp.get("types"),
                                  "base": sp.get("baseStats"), "ability": f[3], "item": f[2], "nature": f[5],
                                  "moves": [{"id": mv, **moves.get(mv, {})} for mv in f[4].split(",")]})
            c.update(t=t, name=rr.ORDER[t]["name"], cap=ctx.cap, arena=ctx.arena)
        for k in keys:
            c["mons"][k] = {"mon": facts(tp.mon_of(ctx, k), ctx.known, moves, tp.MEGA_FORM.get(tp.stone(ctx, k) or "")),
                            "vs": [[safe(x), race(x), round(edge(x), 2)] if (x := rows.get(k, {}).get(f["species"])) else None for f in c["foes"]]}
        ctx.bridge.close()
        c["src"] |= set(new)
    return {**{k: v for k, v in c.items() if k != "src"}, "mons": {k: v for k, v in c["mons"].items() if tp.base_species(k) in box}}


def items(game) -> dict:
    """The held items in hand before the next fight and what arrives before each later one."""
    all_items, last, arrive = tp.load_game()["items"], {}, []
    for n, t in enumerate(game.fights[game.i:]):
        hand = {k: tp.copies(v, t) for k, v in all_items.items() if v["before_trainer"] <= t}
        if n:
            arrive += [(t, k, c) for k, c in hand.items() if last.get(k) != c]
        else:
            first = hand
        last = hand
    return {"hand": first, "arrive": arrive}


def state(game) -> dict:
    ahead = []
    for t in game.fights[game.i:]:
        try:
            ahead.append(table(game, t))
        except KeyError:  # a fight without team data: the run skips it
            continue
        if BOSS(t):
            break
    return {"fight": game.fight(), "box": {k: game.future(k) for k in game.box()}, "ahead": ahead, "items": items(game), "dens": game.dens()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--fights", type=int, default=8, help="fights played by the scripts before the state is printed")
    ap.add_argument("--json", action="store_true", help="the whole state as JSON")
    args = ap.parse_args()
    game = rr.RRGame("cover", agent=("catch",))
    game.start(args.seed)
    for _ in range(args.fights):
        while game.offer():
            game.catch(1)
        game.play()
    s = state(game)
    if args.json:
        print(json.dumps(s))
        return
    print(f"next fight: #{s['fight'][0]} {s['fight'][1]}\n\nbox ({len(s['box'])}):")
    for k, tl in s["box"].items():
        print(f"  {k:<14}", "  ".join(f"#{t} {form}" + (f" +{st}" if st else "") for t, form, st in tl))
    print(f"\nahead ({len(s['ahead'])} fights, to the next boss):")
    for a in s["ahead"]:
        print(f"  #{a['t']} {a['name']}, cap {a['cap']}, arena {a['arena'] or '-'}: " + ", ".join(f"{f['species']} {f['level']}" for f in a["foes"]))
    a = s["ahead"][0]
    print(f"\nmatchup cells against #{a['t']} (S = safe answer, r = wins the race, . = neither):")
    print(f"  {'':<16}" + " ".join(f"{f['species'][:9]:>9}" for f in a["foes"]))
    for k, v in a["mons"].items():
        print(f"  {k:<16}" + " ".join(f"{'S' if c and c[0] else 'r' if c and c[1] else '.'} {c[2] if c else 0:>+5.1f}  " for c in v["vs"]))
    k, v = next(iter(a["mons"].items()))
    print(f"\none mon as raw facts ({k}): {json.dumps(v['mon'])}")
    print(f"\nitems in hand: {s['items']['hand']}\nnext arrivals: {s['items']['arrive'][:6]}")
    print("\nopen dens:")
    for name, tl in s["dens"].items():
        print(f"  {name:<30}", "  ".join(f"#{t} " + ("closed" if not p else "/".join(f"{st}*: {','.join(sp)}" for st, sp in p.items())) for t, p in tl))


if __name__ == "__main__":
    main()
