"""A battle's starting poke-engine State straight from two packed teams and a game folder, no
Showdown: stats from data/<game>/species.json (base stats, types, here Luminescent's own), the
level, IVs, EVs and nature; moves at their base PP (no PP Ups, as sim_bridge.js plays BDSP).
For a game the reference sim cannot play (Luminescent's changed species and moves), this is how
a fight reaches the engine. Checked against Showdown's own starting state on BDSP
(`--check`: every stat, type, ability, item and move of the converted dump).

    uv run python rl/game_state.py --check --matchups logs/bdsp_matchups.jsonl
"""

import argparse
import json
import re
import sys
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from poke_env.data import GenData  # noqa: E402

from rl import convert  # noqa: E402

STATS = ("hp", "atk", "def", "spa", "spd", "spe")
UP_DOWN = {"lonely": ("atk", "def"), "brave": ("atk", "spe"), "adamant": ("atk", "spa"), "naughty": ("atk", "spd"),
           "bold": ("def", "atk"), "relaxed": ("def", "spe"), "impish": ("def", "spa"), "lax": ("def", "spd"),
           "timid": ("spe", "atk"), "hasty": ("spe", "def"), "jolly": ("spe", "spa"), "naive": ("spe", "spd"),
           "modest": ("spa", "atk"), "mild": ("spa", "def"), "quiet": ("spa", "spe"), "rash": ("spa", "spd"),
           "calm": ("spd", "atk"), "gentle": ("spd", "def"), "sassy": ("spd", "spe"), "careful": ("spd", "spa")}


def to_id(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


@cache
def game(name: str) -> tuple[dict, dict]:
    d = ROOT / "data" / name
    return json.load(open(d / "species.json")), json.load(open(d / "moves.json"))


def stat_values(base: dict, level: int, ivs: list, evs: list, nature: str) -> list[int]:
    up, down = UP_DOWN.get(to_id(nature), (None, None))
    out = []
    for k, b, iv, ev in zip(STATS, (base[s] for s in STATS), ivs, evs):
        core = (2 * b + iv + ev // 4) * level // 100
        if k == "hp":
            out.append(1 if b == 1 else core + level + 10)  # Shedinja
        else:
            out.append(int((core + 5) * (1.1 if k == up else 0.9 if k == down else 1.0)))
    return out


def mon(packed: str, game_name: str):
    """One packed mon (nick|species|item|ability|moves|nature|evs|gender|ivs|shiny|level|happiness)."""
    pe, f = convert.pe, packed.split("|")
    species, moves_data = game(game_name)
    sid = to_id(f[1] or f[0])
    sp = species[sid]
    level = int(f[10] or 100)
    num = lambda s, d: [int(x or d) for x in s.split(",")] if s else [d] * 6  # noqa: E731
    hp, atk, de, spa, spd, spe = stat_values(sp["baseStats"], level, num(f[8], 31), num(f[6], 0), f[5])
    types = [t.lower() for t in sp["types"]] + ["typeless"]
    dex = GenData.from_gen(8)
    moves = []
    for m in f[4].split(","):
        pp = moves_data.get(m, {}).get("pp") or dex.moves.get(m, {}).get("pp", 10)
        moves.append(pe.Move(id=m, pp=pp))
    weight = dex.pokedex.get(sid, {}).get("weightkg", 1.0)
    ability = f[3] or to_id(sp["abilities"]["0"])  # Showdown fills a missing ability with slot 0
    return pe.Pokemon(id=sid, level=level, types=tuple(types[:2]), base_types=tuple(types[:2]), hp=hp, maxhp=hp,
                      ability=ability, base_ability=ability, item=f[2] or "none", attack=atk,
                      defense=de, special_attack=spa, special_defense=spd, speed=spe, weight_kg=weight,
                      nature=to_id(f[5]) or "serious", moves=moves)


def side(packed: str, game_name: str):
    pe = convert.pe
    mons = [mon(x, game_name) for x in packed.split("]")]
    return pe.Side(pokemon=mons + [pe.Pokemon.create_fainted() for _ in range(6 - len(mons))],
                   last_used_move="switch:0")


def state(p1: str, p2: str, game_name: str):
    """Both sides' leads in, turn 1, no field (the engine build in use: convert.pe)."""
    return convert.pe.State(side_one=side(p1, game_name), side_two=side(p2, game_name))


def check(matchups: str, n: int) -> None:
    """Built state vs the converted Showdown dump at turn 1, field by field, on BDSP matchups."""
    from ai_util.sim import SimBattle, SimBridge
    convert.use_bdsp()
    bridge, bad, total = SimBridge(), {}, 0
    rows = [json.loads(x) for x in open(matchups)][:n]
    for row in rows:
        sb = SimBattle(bridge, "gen8customgamenogimmicks", row["player"], row["enemy"])
        ref, _ = convert.to_engine(bridge.call(op="dump", id=sb.id))
        sb.close()
        mine = state(row["player"], row["enemy"], "bdsp")
        for s in ("side_one", "side_two"):
            for a, b in zip(getattr(ref, s).pokemon, getattr(mine, s).pokemon):
                if a.hp <= 0 and a.maxhp <= 1:
                    continue
                total += 1
                for k in ("id", "level", "maxhp", "attack", "defense", "special_attack", "special_defense", "speed",
                          "types", "ability", "item"):
                    if getattr(a, k) != getattr(b, k):
                        bad.setdefault(k, []).append((a.id, getattr(a, k), getattr(b, k)))
                if [(m.id, m.pp) for m in a.moves] != [(m.id, m.pp) for m in b.moves]:
                    bad.setdefault("moves", []).append((a.id, [(m.id, m.pp) for m in a.moves], [(m.id, m.pp) for m in b.moves]))
    bridge.close()
    print(f"{total} mons in {len(rows)} matchups; fields that differ from Showdown's: "
          + (", ".join(f"{k} {len(v)}" for k, v in bad.items()) or "none"))
    for k, v in bad.items():
        print(f"  {k}: {v[:3]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--matchups", default="logs/bdsp_matchups.jsonl")
    ap.add_argument("-n", type=int, default=400)
    a = ap.parse_args()
    if a.check:
        check(a.matchups, a.n)
