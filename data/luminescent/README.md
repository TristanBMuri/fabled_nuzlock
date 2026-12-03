# Luminescent Platinum 2.0 (a BDSP ROM hack) as a game folder

The files here (`trainers.json`, `order.json`, `encounters.json`, `species.json`,
`learnsets.json`, `evolutions.json`, `moves.json`, `tms.json`, `items.json`: the shape of
`data/bdsp/`, plus `engine_moves.txt` for the engine) are **built locally and never committed**:
they come from TeamLumi's tables, which are AGPL-3.0. Only this README and the converter are in git.

## Fetch and build

```bash
mkdir -p ~/CodingProjects/lumi-data && cd ~/CodingProjects/lumi-data
git clone --filter=blob:none --sparse https://github.com/TeamLumi/luminescent-team.git
cd luminescent-team
git checkout 0f60f128e28c8c365bdec025cbe18d8d39d9ba06      # the pinned commit (2026-10-28)
git sparse-checkout set __gamedata/gamedata2.0 __gamedata/gamedataVanilla   # ~100 MB
cd <this checkout>
uv run python -I scripts/build_luminescent.py --src ~/CodingProjects/lumi-data/luminescent-team
uv run python rl/lumi_gaps.py --src ~/CodingProjects/lumi-data/luminescent-team   # what the engine lacks
```

(`git` runs on the host here: `distrobox-host-exec git ...`.) `--version 3.0` or `Vanilla` builds
the other two gamedata folders of the same commit (not checked).

## What is in it, and the choices (scripts/build_luminescent.py has the details)

- Story order = the trainer mapper's zone order; singles only; Luminescent gives gym leaders, the
  League and the late rival four random teams ("Team 1-4"): the order fights Team 1, all teams
  are in `trainers.json`. Level-100 rematches and the post-game are left out. The rival is named
  `Pokémon Trainer Cedric`, as in data/bdsp, so the env fights only the counter-starter's team.
- Wild encounters from the Diamond table: walk, surf, old and good rod; an area opens at the
  first trainer of its zone, a zone without trainers at the first trainer whose top level reaches
  the area's lowest wild level (rough: some post-game areas open early).
- TMs and held items: only those lying on the ground in zones with trainers (no shops, gifts or
  hidden items yet); held items take their effect numbers from data/bdsp/items.json.

## Playing it

The env reads a game folder by name (`scripts/gauntlet.py` `GAME`); `rl/bdsp_matchups.py --game
luminescent` walks it. Two things are still keyed to BDSP in scripts/: the evolution stone gate
(`gauntlet.STONE_GATE`, set by the walker to the second gym) and the battle format: Showdown's
gen 8 data is vanilla, so Luminescent's changed moves, stats, types and abilities are not in the
Showdown battles. On the engine (`poke_engine_bdsp`), `POKE_ENGINE_MOVE_PATCH=data/luminescent/engine_moves.txt`
loads the changed moves (OVERNIGHT_ENGINE.md, step 5).
