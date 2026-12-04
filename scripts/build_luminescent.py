"""Luminescent Platinum (a BDSP ROM hack) as a game folder: data/luminescent/ in the shape of data/bdsp/.

Source: github.com/TeamLumi/luminescent-team (AGPL-3.0; data/luminescent/README.md says how to
fetch it), its machine-readable tables in __gamedata/gamedata<version>/: the trainer mapper
(Mapper_Trainer_Output.json: every trainer with its team, zone and route, in story order),
PersonalTable (species), WazaOboeTable (level-up moves), WazaTable (moves), EvolveTable,
ItemTable (TMs), FieldEncountTable_d (Diamond's wild encounters), field_items.json (items on the
ground) and the english_* name tables. Neither the source nor the output is committed (licence):
data/luminescent/ is gitignored.

    uv run python -I scripts/build_luminescent.py --src ~/CodingProjects/lumi-data/luminescent-team

Choices (the same rules as data/bdsp where one exists):
- order: the mapper's zone order is the story order; single battles only (doubles, multi
  battles out); a trainer with "Team 1..4" (Luminescent picks one at random) keeps Team 1 in
  the order, the others stay in trainers.json; the level-100 rematch sets and everything after
  the Champion are post-game and left out. The rival (named Barry or Cedric there) is
  "Pokémon Trainer Cedric", the name scripts/nuzlocke_env.py fights only the counter-starter of.
- breakpoints: Gym Leader = gym_leader, the League's Elite Four = elite_four (locked after the
  first, as data/bdsp), Champion = champion; mandatory: those, the rival and Team Galactic.
- species: the game's species and forms as Showdown names (a form = the species' forme in
  Showdown's formeOrder at the game's form index).
- encounters: walk (grass / cave: the 12 slots, day / night / swarm / Poké Radar left out as in
  data/bdsp), surf, old and good rod; an area opens at the first trainer of its zone in the order,
  a zone without trainers at the first trainer whose top level reaches the area's lowest wild
  level. Starters: the Sinnoh three.
- tms / items: from the items on the ground, at the first trainer of their zone (zones without
  trainers: not placed; shops, gifts and hidden items left out). Held items get the effect fields
  of data/bdsp/items.json when it has the item, else they are left out (listed in the summary).
"""

import argparse
import csv
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "luminescent"
PIN = "0f60f128e28c8c365bdec025cbe18d8d39d9ba06"
WALK_RATES = [20, 20, 10, 10, 10, 10, 5, 5, 4, 4, 1, 1]
WATER_RATES = [60, 30, 5, 4, 1]
# BDSP evolution methods (PKHeX's EvolutionType) -> data/bdsp's types
EVO = {1: "levelFriendship", 2: "levelFriendship", 3: "levelFriendship", 4: "level", 5: "trade", 6: "trade",
       7: "trade", 8: "useItem", 17: "useItem", 18: "useItem", 19: "levelHold", 20: "levelHold", 21: "levelMove"}
EVO_LEVEL = {9, 10, 11, 12, 13, 14, 15, 23, 24, 32, 33, 36, 37, 38}  # level-up variants (stats, gender, time)


def to_id(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("é", "e"))


def names(gd: Path, f: str) -> list[str]:
    d = json.load(open(gd / f))
    return [x["wordDataArray"][0]["str"] if x["wordDataArray"] else "" for x in d["labelDataArray"]]


def showdown_formes(showdown: Path) -> dict:
    """{dex number: [Showdown species names in formeOrder]} (base species first)."""
    js = r"""const {Dex} = require(process.argv[1] + '/dist/sim'); const out = {};
    for (const s of Dex.species.all()) if (s.num > 0 && s.name === s.baseSpecies)
      out[s.num] = (s.formeOrder && s.formeOrder.length) ? s.formeOrder : [s.name];
    process.stdout.write(JSON.stringify(out));"""
    return {int(k): v for k, v in json.loads(subprocess.run(["node", "-e", js, str(showdown)], capture_output=True,
                                                                  text=True, check=True).stdout).items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="a checkout of TeamLumi/luminescent-team at the pinned commit")
    ap.add_argument("--version", default="2.0", help="gamedata folder: 2.0, 3.0 or Vanilla")
    ap.add_argument("--showdown", default=str(ROOT / "pokemon-showdown"))
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    gd = Path(args.src).expanduser() / "__gamedata" / f"gamedata{args.version}"
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    j = lambda f: json.load(open(gd / f))  # noqa: E731
    mons, moves_n, items_n = names(gd, "english_ss_monsname.json"), names(gd, "english_ss_wazaname.json"), \
        names(gd, "english_ss_itemname.json")
    abil_n, type_n = names(gd, "english_ss_tokusei.json"), names(gd, "english_ss_typename.json")
    formes = showdown_formes(Path(args.showdown))

    # ---- species: personal id -> Showdown name (forms: the k-th entry of a species = forme k)
    personal = j("PersonalTable.json")["Personal"]
    seen, pname = Counter(), {}
    for p in personal:
        if not p["valid_flag"] or not p["monsno"]:
            continue
        k = seen[p["monsno"]]
        seen[p["monsno"]] += 1
        order = formes.get(p["monsno"], [mons[p["monsno"]]])
        if k < len(order):
            pname[p["id"]] = order[k]
    by_mon = defaultdict(list)
    for p in personal:
        if p["valid_flag"] and p["monsno"]:
            by_mon[p["monsno"]].append(p["id"])
    form_of = {(m, k): pid for m, ids in by_mon.items() for k, pid in enumerate(ids)}

    species = {}
    for p in personal:
        if p["id"] not in pname:
            continue
        ab = {"0": abil_n[p["tokusei1"]]}
        if p["tokusei2"] != p["tokusei1"]:
            ab["1"] = abil_n[p["tokusei2"]]
        if p["tokusei3"] not in (0, p["tokusei1"]):
            ab["H"] = abil_n[p["tokusei3"]]
        types = [type_n[p["type1"]]] + ([type_n[p["type2"]]] if p["type2"] != p["type1"] else [])
        species[to_id(pname[p["id"]])] = {"name": pname[p["id"]], "types": types, "abilities": ab, "baseStats": {
            "hp": p["basic_hp"], "atk": p["basic_atk"], "def": p["basic_def"], "spa": p["basic_spatk"],
            "spd": p["basic_spdef"], "spe": p["basic_agi"]}}

    # ---- moves, learnsets, evolutions
    waza = {w["wazaNo"]: w for w in j("WazaTable.json")["Waza"]}
    cat = {0: "Status", 1: "Physical", 2: "Special"}
    tm_move = {m["machineNo"]: m["wazaNo"] for m in j("ItemTable.json")["WazaMachine"] if m["wazaNo"]}
    tm_item = {m["itemNo"]: m for m in j("ItemTable.json")["WazaMachine"] if m["wazaNo"]}
    used_moves, learnsets, evolutions = set(), {}, {}
    oboe = {w["id"]: w["ar"] for w in j("WazaOboeTable.json")["WazaOboe"]}
    evolve = {e["id"]: e["ar"] for e in j("EvolveTable.json")["Evolve"]}
    for p in personal:
        if p["id"] not in pname:
            continue
        sid = to_id(pname[p["id"]])
        ar = oboe.get(p["id"], [])
        lvl = sorted(([to_id(moves_n[ar[i + 1]]), ar[i]] for i in range(0, len(ar) - 1, 2) if ar[i + 1]),
                     key=lambda x: x[1])
        bits = [p["machine1"], p["machine2"], p["machine3"], p["machine4"]]
        tm = sorted({to_id(moves_n[tm_move[n]]) for n in tm_move if n > 0 and (n - 1) // 32 < 4
                     and bits[(n - 1) // 32] >> ((n - 1) % 32) & 1})
        learnsets[sid] = {"levelup": lvl, "tm": tm}
        used_moves.update(m for m, _ in lvl)
        used_moves.update(tm)
        ev, ar = [], evolve.get(p["id"], [])
        for i in range(0, len(ar) - 4, 5):
            method, param, to, form, level = ar[i:i + 5]
            target = pname.get(form_of.get((to, form), -1))
            if not method or target is None:
                continue
            kind = EVO.get(method, "level" if method in EVO_LEVEL else "levelExtra")
            ev.append({"to": to_id(target), "type": kind, "level": level or None,
                       "item": items_n[param] if kind in ("useItem", "levelHold") or method == 6 else None,
                       "move": to_id(moves_n[param]) if kind == "levelMove" else None})
        if ev:
            evolutions[sid] = ev

    # ---- trainers and the story order
    mapper = j("Mapper_Trainer_Output.json")
    zone_rank = {int(z): i for i, z in enumerate(mapper)}
    trainers, entries, champion_seen = [], [], False
    nat_n = names(gd, "english_ss_seikaku.json")
    stat_keys = [("hp", "hp"), ("atk", "atk"), ("def", "def"), ("spa", "spatk"), ("spd", "spdef"), ("spe", "speed")]
    for z, group in mapper.items():
        for t in group:
            if t["trainerType"] != "Single Battle":
                continue
            party = []
            for k, m in enumerate(t["team"]):
                sp = pname.get(m["id"])
                if sp is None:
                    break
                mv = [to_id(moves_n[x]) for x in m["moves"] if x]
                used_moves.update(mv)
                party.append({"slot": k + 1, "species": sp, "level": m["level"], "ability": m["ability"],
                              "item": m["item"], "moves": [moves_n[x] for x in m["moves"] if x],
                              "nature": m["nature"] if m["nature"] in nat_n else None,
                              "evs": {a: m["ev" + b] for a, b in stat_keys}, "ivs": {a: m["iv" + b] for a, b in stat_keys}})
            else:
                rival = re.match(r"Pokémon Trainer (Barry|Cedric) (Piplup|Turtwig|Chimchar)", t["name"])
                trainers.append({"trainer_id": t["trainer_id"], "trainer_label": t["name"], "route": t["route"],
                                 "zone": int(z), "party": party, "party_size": len(party)})
                team = re.search(r" Team (\d)$", t["name"])
                top = max(p["level"] for p in party)
                if champion_seen or top >= 100 or (team and team.group(1) != "1"):
                    continue
                name = "Pokémon Trainer Cedric" if rival else re.sub(r" Team \d$", "", t["name"])
                league = t["route"] == "Pokemon League"
                bp = ("gym_leader" if name.startswith("Gym Leader") else "champion" if name.startswith("Champion")
                      else "elite_four" if league and name.startswith("Elite Four") else "none")
                entries.append({"order_index": len(entries), "trainer_id": t["trainer_id"], "trainer_name": name,
                                "max_level": top, "avg_level": round(sum(p["level"] for p in party) / len(party), 2),
                                "team_size": len(party), "breakpoint": bp, "location": t["route"], "zone": int(z),
                                "mandatory": bp != "none" or bool(rival) or "Galactic" in name or "Commander" in name})
                champion_seen |= bp == "champion"
    # The mapper lists a zone once, but some of its trainers are met on a later visit (Galactic HQ, Mt.
    # Coronet's summit) or after the Champion (Steven, the Master Trainers). Left in place they lift the
    # level cap (88 before the first gym). A trainer above the next boss's top level waits for the first
    # boss it does not out-level (the League counts as one boss at the Champion's level); above that: left out.
    top = next(e["max_level"] for e in entries if e["breakpoint"] == "champion")
    gates = [(i, top if e["breakpoint"] == "elite_four" else e["max_level"]) for i, e in enumerate(entries)
             if e["breakpoint"] == "gym_leader" or e["trainer_name"].startswith("Elite Four Aaron")]
    gate = lambda i, lv: next((g for g, cap in gates if g >= i and cap >= lv), None)  # noqa: E731
    league = gates[-1][0]
    placed = [(league if i > league else gate(i, e["max_level"]), i, e) for i, e in enumerate(entries)]
    placed = [(g, i > league, i == g, g != gate(i, 0), i, e) for g, i, e in placed if g is not None]
    entries = [x[-1] for x in sorted(placed, key=lambda x: x[:-1])]
    for i, e in enumerate(entries):
        e["order_index"] = i
    e4 = [e for e in entries if e["breakpoint"] in ("elite_four", "champion")]
    for e in e4[1:]:
        e["locked"] = True

    # ---- wild encounters
    zone_name = {}
    with open(gd / "areas.csv") as f:
        for row in csv.DictReader(f):
            if not row["ZoneID"].strip().isdigit():
                continue
            zone_name[int(row["ZoneID"])] = row["Actual"] or row["Zone Name"]
    first_at = {}
    for e in entries:
        first_at.setdefault(e["zone"], e["order_index"])
    routes = []
    for zt in j("FieldEncountTable_d.json")["table"]:
        enc = []
        for method, key, rates in (("walk", "ground_mons", WALK_RATES), ("surf", "water_mons", WATER_RATES),
                                   ("old", "boro_mons", WATER_RATES), ("good", "ii_mons", WATER_RATES)):
            acc = {}
            for slot, rate in zip(zt.get(key, []), rates):
                pid = form_of.get((slot["monsNo"] & 0xFFFF, slot["monsNo"] >> 16))
                if not slot["monsNo"] or pid not in pname:
                    continue
                sid = to_id(pname[pid])
                lo, hi, w = acc.get(sid, (99, 0, 0))
                acc[sid] = (min(lo, slot["minlv"]), max(hi, slot["maxlv"]), w + rate)
            total = sum(w for _, _, w in acc.values())
            enc += [{"species": s, "level": [lo, hi], "weight": round(w / total, 4), "method": method}
                    for s, (lo, hi, w) in acc.items()]
        if not enc:
            continue
        z = zt["zoneID"]
        low = min(e["level"][0] for e in enc)
        before = first_at.get(z, next((e["order_index"] for e in entries if e["max_level"] >= low), len(entries)))
        routes.append({"name": zone_name.get(z, f"zone {z}"), "zone": z, "before_trainer": before,
                       "opens_at": "first trainer of the zone" if z in first_at else "level", "encounters": enc})
    routes.sort(key=lambda r: r["before_trainer"])

    # ---- TMs and held items on the ground
    bdsp_items = json.load(open(ROOT / "data" / "bdsp" / "items.json"))
    tms, held, unplaced, no_effect = {}, {}, 0, Counter()
    for z, its in j("field_items.json").items():
        if int(z) not in first_at:
            unplaced += len(its)
            continue
        at = first_at[int(z)]
        for it in its:
            if "itemId" not in it:  # a scripted pickup (Mewtwo Armor)
                continue
            if it["itemId"] in tm_item:
                m = tm_item[it["itemId"]]
                mid = to_id(moves_n[m["wazaNo"]])
                if mid not in tms or tms[mid]["before_trainer"] > at:
                    tms[mid] = {"tm": m["machineNo"], "name": moves_n[m["wazaNo"]], "before_trainer": at,
                                "from": zone_name.get(int(z), z)}
                continue
            iid = to_id(items_n[it["itemId"]])
            if iid in bdsp_items:
                e = held.setdefault(iid, {**{k: v for k, v in bdsp_items[iid].items()
                                             if k not in ("before_trainer", "from", "copies")},
                                          "before_trainer": at, "from": zone_name.get(int(z), z), "copies": 0})
                e["copies"] += 1
                e["before_trainer"] = min(e["before_trainer"], at)

    meta = {"source": f"TeamLumi/luminescent-team@{PIN} __gamedata/gamedata{args.version} (AGPL-3.0)",
            "built_by": "scripts/build_luminescent.py"}
    write = lambda f, d: (out / f).write_text(json.dumps(d, indent=1, ensure_ascii=False))  # noqa: E731
    write("trainers.json", {"meta": meta | {"trainer_count": len(trainers)}, "trainers": trainers})
    write("order.json", {"metadata": meta | {"trainer_count": len(entries)}, "entries": entries})
    write("encounters.json", {"_comment": "Luminescent " + args.version + " wild encounters (Diamond table), "
                              "see scripts/build_luminescent.py", "starter": ["chimchar", "piplup", "turtwig"],
                              "routes": routes})
    gyms = [e["location"] for e in entries if e["breakpoint"] == "gym_leader"]
    bdsp_about = json.load(open(ROOT / "data" / "bdsp" / "game.json"))
    write("game.json", {**{k: bdsp_about[k] for k in ("format", "showdown", "enemy_ai", "rival")},  # battles as BDSP
                        "name": "Luminescent Platinum " + args.version, "engine": "poke_engine_bdsp",
                        "stone_gate": gyms[1], "evo_gates": {}, "item_gates": {}})  # stones at the second gym, as BDSP
    write("species.json", species)
    write("learnsets.json", learnsets)
    write("evolutions.json", evolutions)
    write("moves.json", {to_id(moves_n[n]): {"type": type_n[w["type"]], "power": w["power"], "category": cat[w["damageType"]],
                                             "accuracy": min(w["hitPer"], 100) if w["hitPer"] <= 100 else True,
                                             "pp": w["basePP"]}
                         for n, w in waza.items() if w["isValid"] and to_id(moves_n[n]) in used_moves})
    write("tms.json", tms)
    write("items.json", held)
    print(f"{len(species)} species, {len(learnsets)} learnsets, {len(evolutions)} evolution lines, "
          f"{len(used_moves)} moves; {len(trainers)} trainers, {len(entries)} in the order "
          f"({Counter(e['breakpoint'] for e in entries)}); {len(routes)} encounter areas; {len(tms)} TMs, "
          f"{len(held)} held items placed, {unplaced} ground items in zones without trainers -> {out}")


if __name__ == "__main__":
    main()
