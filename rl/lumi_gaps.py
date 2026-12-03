"""What Luminescent changes that poke-engine's BDSP build (and Showdown's gen 8 data it is checked
against) does not handle yet, with counts. Reads data/luminescent/ (scripts/build_luminescent.py)
and the raw WazaTable / PersonalTable of the same checkout.

    uv run python rl/lumi_gaps.py --src ~/CodingProjects/lumi-data/luminescent-team [--json logs/lumi_gaps.json]

1. names the engine does not know (species, moves, abilities, items): in trainer teams, and in
   what the player can field (learnsets, wild species), with how many trainer mons use each;
2. moves whose data differ from Showdown gen 8 (power, accuracy, type, category, PP, priority):
   the engine and the reference sim both have the vanilla numbers;
3. species whose base stats, types or abilities differ from Showdown gen 8 (the engine reads
   stats and types from the state, so only the reference sim and ability effects are affected).
Ability and item *effects* changed in code are not visible in these tables (not listed).
"""

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rl import convert  # noqa: E402

TYPES = ["Normal", "Fighting", "Flying", "Poison", "Ground", "Rock", "Bug", "Ghost", "Steel", "Fire", "Water", "Grass",
         "Electric", "Psychic", "Ice", "Dragon", "Dark", "Fairy"]


def to_id(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("é", "e"))


def showdown(kind: str) -> dict:
    js = r"""const {Dex} = require(process.argv[1] + '/dist/sim'); const d = Dex.mod('gen8'); const o = {};
    if (process.argv[2] === 'moves') for (const m of d.moves.all()) o[m.id] = {num: m.num, power: m.basePower,
      acc: m.accuracy === true ? 101 : m.accuracy, type: m.type, cat: m.category, pp: m.pp, prio: m.priority};
    else for (const s of d.species.all()) o[s.id] = {types: s.types, stats: s.baseStats, abilities: s.abilities};
    process.stdout.write(JSON.stringify(o));"""
    return json.loads(subprocess.run(["node", "-e", js, str(ROOT / "pokemon-showdown"), kind], capture_output=True,
                                     text=True, check=True).stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--version", default="2.0")
    ap.add_argument("--json")
    ap.add_argument("--patch", help="write the changed moves for the engine (POKE_ENGINE_MOVE_PATCH), "
                                    "e.g. data/luminescent/engine_moves.txt")
    args = ap.parse_args()
    convert.use_bdsp()
    d = ROOT / "data" / "luminescent"
    gd = Path(args.src).expanduser() / "__gamedata" / f"gamedata{args.version}"
    trainers = json.load(open(d / "trainers.json"))["trainers"]
    order_ids = {e["trainer_id"] for e in json.load(open(d / "order.json"))["entries"]}
    learn, species = json.load(open(d / "learnsets.json")), json.load(open(d / "species.json"))
    enc = json.load(open(d / "encounters.json"))["routes"]
    out = {}

    # 1. unknown names
    def safe_known(kind, n):
        try:
            return convert.known(kind, n)
        except BaseException:  # noqa: BLE001 -- a Rust panic: not usable either
            return False
    use = {k: Counter() for k in ("species", "move", "ability", "item")}
    for t in trainers:
        if t["trainer_id"] not in order_ids:
            continue
        for p in t["party"]:
            use["species"][to_id(p["species"])] += 1
            use["ability"][to_id(p["ability"])] += 1
            if p["item"]:
                use["item"][to_id(p["item"])] += 1
            for m in p["moves"]:
                use["move"][to_id(m)] += 1
    player = {"species": {to_id(e["species"]) for r in enc for e in r["encounters"]},
              "move": {m for s in learn.values() for m in [x for x, _ in s["levelup"]] + s["tm"]},
              "ability": {to_id(a) for s in species.values() for a in s["abilities"].values()}}
    for kind, c in use.items():
        miss = {n: k for n, k in c.items() if n and not safe_known(kind, n)}
        pmiss = sorted(n for n in player.get(kind, ()) if n and not safe_known(kind, n) and n not in miss)
        out[f"unknown_{kind}"] = {"in_trainer_teams": dict(sorted(miss.items(), key=lambda x: -x[1])),
                                  "player_only": pmiss}

    # 2. moves whose numbers differ from Showdown gen 8
    sd = showdown("moves")
    by_num = {v["num"]: k for k, v in sd.items()}
    waza = json.load(open(gd / "WazaTable.json"))["Waza"]
    used = set(use["move"]) | player["move"]
    changed = {}
    for w in waza:
        mid = by_num.get(w["wazaNo"])
        if not w["isValid"] or mid is None or mid not in used:
            continue
        s = sd[mid]
        lumi = {"power": w["power"], "acc": 101 if w["hitPer"] > 100 else w["hitPer"], "type": TYPES[w["type"]],
                "cat": {0: "Status", 1: "Physical", 2: "Special"}[w["damageType"]], "pp": w["basePP"], "prio": w["priority"]}
        diff = {k: [s[k], v] for k, v in lumi.items() if s[k] != v and not (k == "power" and s[k] in (0, 1) and v in (0, 1))}
        if s["power"] in (0, 1) and s["cat"] != "Status":  # a power callback (Return, Magnitude): the table's number is not used
            diff.pop("power", None)
        if mid == "hiddenpower":  # typed by the IVs, as in Showdown
            diff.pop("type", None)
        if diff:
            changed[mid] = diff | {"_lumi": lumi}
    out["moves_changed"] = changed

    # 3. species changes
    ssp = showdown("species")
    sp_changed = {}
    for sid, s in species.items():
        v = ssp.get(sid)
        if v is None:
            sp_changed[sid] = "not in Showdown gen 8"
            continue
        diff = {}
        if v["types"] != s["types"]:
            diff["types"] = [v["types"], s["types"]]
        if v["stats"] != s["baseStats"]:
            diff["stats"] = [v["stats"], s["baseStats"]]
        if sorted(to_id(a) for a in v["abilities"].values()) != sorted(to_id(a) for a in s["abilities"].values()):
            diff["abilities"] = [v["abilities"], s["abilities"]]
        if diff:
            sp_changed[sid] = diff
    out["species_changed"] = sp_changed

    for kind in use:
        u = out[f"unknown_{kind}"]
        print(f"unknown {kind:8s}: {len(u['in_trainer_teams'])} in trainer teams "
              f"({sum(u['in_trainer_teams'].values())} trainer mons), {len(u['player_only'])} only on the player's side")
        for n, k in list(u["in_trainer_teams"].items())[:12]:
            print(f"      {k:4d}  {n}")
        if u["player_only"]:
            print(f"      player only: {', '.join(u['player_only'][:20])}{' ...' if len(u['player_only']) > 20 else ''}")
    fields = Counter(f for v in changed.values() for f in v if f != "_lumi")
    print(f"moves changed vs Showdown gen 8: {len(changed)} of {len(used)} used ({dict(fields)})")
    for m, v in changed.items():
        print(f"      {m:16s} {({k: x for k, x in v.items() if k != '_lumi'})}")
    kinds = Counter(k for v in sp_changed.values() if isinstance(v, dict) for k in v)
    print(f"species changed vs Showdown gen 8: {len(sp_changed)} of {len(species)} ({dict(kinds)}; "
          f"{sum(isinstance(v, str) for v in sp_changed.values())} not in gen 8)")
    if args.patch:
        rows = [f"{m.upper()} {v['_lumi']['power']} {min(v['_lumi']['acc'], 100) if v['_lumi']['acc'] <= 100 else 101} "
                f"{v['_lumi']['type'].upper()} {v['_lumi']['cat']}" for m, v in changed.items()
                if set(v) - {"_lumi", "pp", "prio"}]
        Path(args.patch).write_text("# Luminescent's changed moves (rl/lumi_gaps.py): id power accuracy type category\n"
                                    + "\n".join(rows) + "\n")
        print(f"{len(rows)} moves -> {args.patch} (PP and priority are not patched: PP comes from the state)")
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
