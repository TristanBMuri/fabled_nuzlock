# Overnight clean-up 2026-12-03 → 04: one run env, a game = a data folder

Branch `t3/overnight-game-loader-cleanup`, worktree
`/var/home/tristan/.t3/worktrees/nuzlock_rl/t3-3a9c8028-f651e0dc51afb28f`. Unattended; every decision
taken for the owner is marked **Decision**.

## Setup (how the gates were run)

- The worktree lacks the gitignored folders. `pokemon-showdown/` and `pokemon-showdown-rr/` are symlinks to the
  main checkout's built copies (read-only use; the unbuilt T3 worktrees that were there are parked in the
  scratchpad). The Python is the main checkout's venv used directly
  (`/home/tristan/CodingProjects/nuzlock_rl/.venv/bin/python`), never `uv run` / `uv sync`, so nothing in the main
  checkout is rebuilt or written. Its `poke_engine` / `poke_engine_rr` wheels are non-editable installs.
- The symlinks show as untracked in `git status` (the `.gitignore` patterns end in `/`, which a symlink does not
  match); they are never committed.

## Step 1: the run loop each game implements today

**BDSP** (`plan_gauntlet.py` drives `nuzlocke_env.NuzlockeEnv`; `runner.py` plays):
1. Fight order `data/bdsp/order.json`: all 405 entries in order up to `--slice`; of the rival's three records
   only the one whose starter counters ours is fought (`_skip_other_rivals`).
2. Encounters: `encounters.json` routes open at `before_trainer`; each opened area is one *offer* with one
   pick per method (walk / surf / rods / gift), rolled from one `Random(seed)`; the dupes clause rerolls among
   evolution *families* never owned; the planner picks the method by final base-stat total and catches while
   the box has room (cap 50 = unbounded).
3. Mons are persistent `Mon` objects: level, ability slot rolled at catch and kept through evolution,
   caught level (friendship evolutions). Before each fight the level rule sets every mon to the next breakpoint's
   max level, evolves it behind progression gates (stones from Eterna Gym, Leafeon / Glaceon / Magnezone places,
   Razor Claw / Fang at Victory Road), best4 moves over the TMs in hand, flat 85 EVs, neutral nature; items are
   handed out per fielded party.
4. Team choice: matchup cover six + every single swap, each scored by 8 simulated battles
   (P(win) − λ·mean P(death) + 0.2·HP).
5. Battle: Showdown `gen8customgamenogimmicks` through the in-process bridge; calc bot + Showdown rollout search;
   enemy SimpleHeuristics or `BDSPAI` (`--enemy bdsp`); partial information by default.
6. Deaths permanent, a loss or a wipe ends the run; the League is a locked block (party fixed, full heal).
7. Row per episode: `cleared, deaths, cleared_no_death, slice_clear`.

**Radical Red** (`rr_run.py`; the fight is built by `rr_team_probe.setup` / `choose` / `one_battle`):
1. Fight order `data/rr/order.json`: 115 entries, only the 93 non-optional ones with team data are fought.
2. Encounters: before each fight `rr_probe.sample_box` draws a whole box for every location open by then
   (`reach`; rods / Surf behind `gates`; species at or under the cap, by rarity, 4 rerolls against species already
   in that draw) from `Random(f"run-{seed}-{t}")`; the run keeps the first draw per location and story gift, dupes
   by *species* against everything caught (a 2nd Eevee allowed). Everything is caught; there is no choice and
   no box cap.
3. Mons are *stateless* species keys, rebuilt for every fight at the cap: evolved (stones from Celadon; branched
   lines expanded into `base>target` candidates the chooser picks from), ability rolled at catch until capsules,
   then chosen per boss; mint nature per boss; best4 under the hardcore legality; no EVs; items and mega stones
   in hand; typed Hidden Power from #44.
4. Team choice: `--chooser greedy / safe / cover / searched` (calc-bot progress or matchup cover), lead first.
5. Battle: the RR Showdown fork `gen9rrcustomgamenogimmicks`, full information, the arena (permanent weather /
   terrain), the poke-engine `rr` build's search (20k iterations) with the Showdown search as fallback, enemy =
   `RadicalRedAI`; ONE battle per fight on fixed seeds.
6. Deaths permanent, a loss ends the run, healed between fights, no locked League, doubles played as singles.
7. Row per run: `seed, starter, cleared, of, last, deaths, minutes, fights[...]`.

**Where they differ in substance:** the encounter model (an offer with a method choice vs everything caught;
a route queue vs a per-fight resample; dupes by family vs by species), the mon model (persistent and levelled vs
rebuilt at the cap every fight, with per-boss abilities and natures), the level rule's source (next breakpoint's
max level vs the order's cap), the battle (engine, information regime, arena, number of battles), the team
chooser, the locked League and the rival variants. These are rules and modelling choices of each game (or of
how far each port got), not wiring.

**Where they differ only in wiring:** the run loop itself is the same in both (for each fight: new encounters
arrive, choose a team from the living box, play, the fainted die, a loss ends the run); how the enemy team is
found (BDSP `trainers.json` vs RR `rr_probe.boss_team` resolving the ROM dump against the sheet at run time,
while RR's `trainers.json` / `encounters.json` are empty stubs); the `gauntlet.GAME` global switched by importing
`rr_probe`, with `if GAME == "bdsp"` in the evolution gates; the battle format, simulator folder and enemy AI
hard-coded per script (`runner.BATTLE_FORMAT` / `ENEMY == "bdsp"`, `rr_probe.FMT` / `FORK`); the result rows.

## Gates

Commands (main checkout's venv; `$OUT` in the session scratchpad):

```bash
uv run pytest -q
uv run python -u scripts/rr_run.py --runs 36 --seed 1 --workers 6 --chooser cover  --out $OUT/rr_cover_X    # vs results/rr_runs_s0_cover.jsonl
uv run python -u scripts/rr_run.py --runs 36 --seed 1 --workers 6 --chooser greedy --out $OUT/rr_greedy_X   # vs results/rr_runs_s0_greedy.jsonl
uv run python -u scripts/plan_gauntlet.py --episodes 6 --seed 300 --slice 405 --policy calc --search 9,8 \
    --search-all --deep 9,16 --enemy bdsp --workers 6 --out $OUT/bdsp405_X.jsonl
```

**BDSP gate choice (decision).** The suggested `--slice 59` run was measured first: 6/6 episodes clear all 59
trainers with 0 deaths, so it cannot see a change. The gate became the full game (`--slice 405`, 6 episodes on 6
workers, ~30 min a run), where Cynthia costs deaths; measured twice before any change for its noise.

| gate | before | after (code at 5d8c555 / 249ba98) |
|---|---|---|
| pytest | 61 passed | 61 passed (after every commit) |
| RR cover, fights cleared per seed vs `results/rr_runs_s0_cover.jsonl` | 36/36 seeds match (mean 14.67, 485 deaths) | 36/36 match, and all 36 fight logs identical (teams, deaths, order) |
| RR greedy vs `results/rr_runs_s0_greedy.jsonl` | 36/36 match (mean 11.92, 418 deaths; run on a HEAD export) | 36/36 match, all 36 fight logs identical |
| BDSP slice 59, 6 eps | 59.00 cleared, 0 deaths, 6/6 clear | (not rerun: saturated) |
| BDSP slice 405, 6 eps, run 1 | 404.83 cleared, 403.83 without a death, 4.17 deaths/run, 5/6 clear | 404.67 cleared, 402.50 without a death, 4.00 deaths/run, 4/6 clear |
| BDSP slice 405, 6 eps, run 2 (HEAD export) | 404.33, 403.33, 5.00 deaths/run, 3/6 clear | |
| `league_test.py`, opener seed300, 1 replay (smoke) | crashed at start (argparse), also at HEAD | block cleared, 4 deaths (baseline's 4 replays of it: 1–6) |

The RR runs are fully reproducible (the stored S0 files match to the fight), so the RR gate is exact. BDSP's
noise sits in the League: in both before-runs every episode reaches the Elite Four without a death
(no-death ≥ 402); deaths are at Cynthia (24 / 22), Flint, Lucian. **BDSP after: within that noise.** Cleared,
deaths and clears sit between the two before-runs. "Without a death" is lower by one episode: seed 301 lost
Crobat at #397 (the last rival fight), which no before-episode did. Not a change: the parties a run fields are
random (the risk queries play random battles), and the after-run agrees with each before-run on the fielded six
as often as the two before-runs agree with each other (73.4% / 72.4% of fights vs 72.6%); at #397 for seed 301
all three runs fielded a different six (Clefable / Honchkrow / Abomasnow in the fifth slot). The exact BDSP check
is the faked-battle trace above, which is identical.

Besides the three gates, every step was checked for **exact** equivalence offline, which the battle gates
cannot give for BDSP (its battles are reseeded fresh each invocation):
- RR data: every value the old code derived from the raw files, recomputed by the new code from the new files and
  compared with `==`: all 115 teams (`boss_team(t)`), all 102 by-name lookups, the 213 `pools()` rows, 4,485
  `sample_box` draws (39 seeds × 115 fights, with the `where` strings), 2,278 `where()` answers, the ability gates;
  `rr_data_diff.py --upto 114` output byte-identical to HEAD's.
- RR run loop: `rr_run.run` over 40 seeds with `fight()` replaced by a fake decided by md5(seed, fight, box)
  (wins, deaths and the skipped #40 GHOST included): old and new rows and printed lines identical.
- BDSP run loop: `plan_gauntlet.episode` with `SimBattleRunner.run / estimate / estimate_block` replaced by fakes
  decided by md5(matchup), verbose: identical traces, old vs new, for 10 episodes `--fast`, 10 episodes with the
  real cover chooser + swap scoring, and 6 episodes with an easy fake that reaches the locked League.
  Scripts: `scratchpad/bdsp_trace.py`, `scratchpad/rr_trace.py` (described here; not committed).

## Steps

### Step 2: a game = `data/<game>/` + `game.json`, one loader (commit f938984)

- `data/bdsp/game.json`, `data/rr/game.json` (new, ~10 lines each): battle format, simulator folder, engine
  build, enemy AI class, evolution gates (stone / per-species / per-item), RR's rules file; BDSP also the rival rule
  (commit 08ab14a). `gauntlet.load_game()` returns it as `"about"`.
- Gone: `if GAME == "bdsp"` in `_evo_due` and the `STONE_GATE` / `EVO_GATES` / `ITEM_GATES` tables (now data);
  `runner.enemy_brain`'s `ENEMY == "bdsp"` import and the six copies of
  `RadicalRedAI(battle_format=rp.FMT, start_listening=False, log_level=50)` (now `gauntlet.enemy_ai()`, which builds
  the class named in game.json); `runner.BATTLE_FORMAT`, `rr_probe.FMT` / `FORK` read game.json; the Cedric /
  Sinnoh-starter literals in `NuzlockeEnv._skip_other_rivals` (game.json `rival`).
- RR's stub `trainers.json` / `encounters.json` now hold the data, in the BDSP shapes:
  `trainers.json` = one record per fight (`trainer_id` = order index, `trainer_label`, `cap`, `dump_id`, `party` with
  species / level / ability / item / moves / nature / gender / evs / ivs, every name a Showdown id and every
  relative level resolved); `encounters.json` = `starter` + `routes` (`name`, `before_trainer`, `encounters` with
  species / level range / weight / method). Written by `build_rr.fights()` / `build_rr.encounters()` from the same
  raw files (the dump-matching code moved from `rr_probe.boss_team` to `build_rr.dump_trainer`). `boss_team`,
  `pools`, `sample_box`, `where` read them (a shared `rr_probe.open_locations(t)`). The method gates (rods, Surf)
  and gifts stay in RR's `order.json`; the raw `tracker_*.json` / `trainers_hardcore.json` stay as sources for
  `build_rr.py` and the analysis scripts (`rr_route`, `rr_dupe_scan`, `rr_data_diff`, the raid dens).
- **Decision: the process-level `gauntlet.GAME` stays** (one variable, read only by `load_game()`; `rr_probe` still
  sets it on import). Removing it means passing the game through ~25 pure functions in `gauntlet.py` (movesets,
  items, evolution, abilities) and their callers across ~4,400 lines of RR scripts; one process plays one game
  anyway (importing `rr_probe` already rewrites poke-env's global dex for the mod), and the tests' dance of setting
  it back to `"bdsp"` is unchanged. What the reviewers objected to, game-name *branches*, is gone from shared code:
  the remaining `"rr"` / `"bdsp"` literals are in each game's own modules (`rr_*.py`, `build_*.py`) and in
  `runner.ENEMY`'s flag value.

### Step 3: one run-level env (commit 5fa32bf)

`scripts/run_env.py` (69 lines): `RunEnv(game, name)` with `reset(seed)`, `step(action)`, `offer`, `box`, `fight`,
`done`, `row()`. An action is either the answer to a pending offer (BDSP: catch alternative k or 0) or the team
for the next fight (None = the game's own chooser). The env owns what both games had written twice: the fight
log, the dead, the first death, the done test and the result row. A game object supplies `start / offer / catch /
box / fight / play / cleared / of`:
- `nuzlocke_env.BdspGame` (35 lines) wraps `NuzlockeEnv`; `plan_gauntlet.play` drives it (`plan_gauntlet.resume(env)`
  for a restored League opener, used by `league_test.py` and `selector_probe.py`).
- `rr_run.RRGame` (65 lines) holds the box, the arrivals and the dupes rule, and calls the unchanged `fight()` /
  `fight_with()`; `rr_run.run` drives it.
- Shared result row, both `--out` files: `game, seed, starter, cleared, of, cleared_no_death, last, deaths
  (species list), minutes, fights[{t, name, team, won, died, s, ...}]`; BDSP adds `slice_clear`, RR's fight rows
  keep `cap, box, turn_cap`. **Changed output:** BDSP's `--out` rows had `deaths` as a count and no per-fight
  log; they now carry the shared row (no reader of the old shape exists: `league_test` uses `play()`'s return
  value, which keeps its keys, and `ui/` reads the events file, unchanged). RR rows gain `game` and
  `cleared_no_death` (new for RR: fights won before the first fight that cost a mon).
- `cleared` stays each game's own number: BDSP = the trainer index reached (skipped rival variants count, as in
  every BDSP table); RR = fights won.

**What blocks the rest (one env with no game object).** The two games differ in substance, not wiring (step 1):
BDSP's mons are persistent objects levelled and evolved by the env, offers carry a method choice, battles go
through `runner.py` on the gen-8 sim with risk queries for the chooser, the League is a locked block; RR rebuilds
every mon at the cap per fight with per-boss abilities, natures and sets, and fights through `rr_team_probe`'s
context (arena, engine search, paired seeds). Making one implementation do both means rewriting one game's model
in the other's terms, which changes its numbers; not a night's safe refactor. **(c), the game as an argument:** not
done. `plan_gauntlet.py` and `rr_run.py` stay game-specific because their choosers are (the BDSP risk-scored swaps
need `NuzlockeEnv`; the RR choosers need the RR fight context), and `nuzlocke_env.py` loads its tables at import, so
a `--game` flag needs those module constants made lazy first. A BDSP-shaped game (Luminescent Platinum) could
already run through `NuzlockeEnv` / `plan_gauntlet` by setting `gauntlet.GAME` before the import; a flag is the
first thing to add when that game exists.

### Step 4: dead code (commit 28c07c5)

Scan: every top-level function, class and constant in `scripts/`, `ai_util/`, `rl/` (lesson / cockpit excluded)
looked up as an AST name or attribute in every `.py` file and as text in every `.py / .js / .md / .html / .sh`
file; then `ruff --select F` for unused imports, locals and redefinitions. Deleted:
- `scripts/build_order.py`: the first `def entries(text)`, an unfinished copy (no `return`) that the second
  `def entries` replaces at import (ruff F811); `STORY_CLASSES` (no reference anywhere).
- `scripts/rr_probe.py`: `boss_evs()` (no caller anywhere: the hardcore sets have no EVs, see data/rr/README) and
  `PLUS` (used only by `boss_evs`); the unused name `MOD_ADDED` (the `inject_mod_data()` call stays).
- `scripts/gauntlet.py`: `_STAT_NAMES` (no reference).
- `scripts/rr_deaths.py`: the unused local `boss_types` and its `md` lookup.
- Unused imports: `rr_route.py` (`math`, `gauntlet`, `Mon`, `evo_line`), `rr_run.py` (`time`, after step 3).
No whole file qualified: every script under `scripts/` and `rl/` is imported somewhere or run by a command in
NOTEBOOK.md (the rule's "no command in the docs" keeps e.g. `rr_builder_probe.py`, `rr_status.py`,
`rr_mirror.py`, `rr_hazard_probe.py`, `rr_dupe_scan.py`).

### Found on the way: `league_test.py` and `selector_probe.py` did not start (commit 5d8c555)

Both crashed in argparse before any work (`--out` defined twice) since `plan_gauntlet.parser()` gained `--out`
on 2026-10-12 (c564f1a), also at HEAD. `league_test.py` is a CLAUDE.md command. The parser now uses
`conflict_handler="resolve"`, so each script's own `--out` wins.

### Step 5: docs

CLAUDE.md and README.md: no command there was made wrong by these changes (the commands keep their flags; the
`--out` rows changed shape, which neither file describes), so both are untouched. (CLAUDE.md's "46 tests" was
already stale before tonight: 61.) Docstrings updated where they described the old wiring (`build_rr.py`,
`rr_run.py`, `gauntlet.load_game`, `runner.ENEMY`).

## Reverted

Nothing: no step failed a gate.

## What is left, and what blocks it

1. **One implementation for both games' runs** (beyond the shared `RunEnv`). Blocked by substance, not wiring:
   the mon model (persistent vs rebuilt per fight), the encounter model (offers vs auto-catch, family vs species
   dupes), the battle stack (gen-8 `runner.py` + risk queries vs `rr_team_probe` context + engine search). Any
   merge changes one game's numbers; it should be a decision ("which model is the benchmark's?"), not a refactor.
2. **`--game` on the run scripts.** `nuzlocke_env.py` builds `TRAINERS / ORDER / EVOS / RIVAL` at import, and
   `plan_gauntlet.py` imports them; spawned workers re-import with the default game. Cheapest honest path when a
   BDSP-shaped third game exists: make those four lazy (a function returning them, ~15 lines touched) and add
   `--game` that sets `gauntlet.GAME` in `main` and in each worker before the env is built.
3. **`gauntlet.GAME`** stays (decision above). Removing it = passing the game through `gauntlet.py`'s ~25 functions.
4. **RR facts still in RR code** (fine for RR, a cost for a second CFRU-family game): `rr_probe.DUMP_ID` (the
   twelve bosses' dump ids), `HP_NPC = 44` (the Saffron Hidden Power NPC), `ability_gates()` (Brock / raid dens /
   Saffron by name), the tracker-format readers (`block_of`, `tracker_id`), the hardcore rules (`hardcore()`).
   Each is a fact about the game and could move to `game.json` / the build step the day a second CFRU game
   comes; not done tonight because one game uses them.
5. Not touched (out of scope or forbidden): `rl/lesson*.py`, `rl/cockpit.*`, `ui/`, `results/`, the Rust engine,
   HANDOFF / NOTEBOOK / project_overview.

## A third game: how long now (estimate)

- **BDSP-shaped** (Luminescent Platinum: same region and engine family): a data folder built like `data/bdsp/`
  (the `build_order / build_tms / build_items / build_dex` scrapers are BDSP-specific: the bulk of the work,
  1–2 days), a `game.json` (minutes), the enemy AI if it differs from `bdsp_ai.py` (a port, 1–3 days), the engine
  build (the engine agent's work). Then `NuzlockeEnv` / `plan_gauntlet` / `RunEnv` run it unchanged once item 2
  above is done (~1 hour). Before tonight it also needed the `GAME == "bdsp"` gate branch, the rival literals and
  the enemy-AI import edited.
- **CFRU-shaped** (another FireRed hack): the `rr_*` pipeline is reusable but still names RR facts (item 4);
  expect 3–5 days, most of it data (sheets / dump → `trainers.json`, `encounters.json`, `order.json` with caps,
  reach, gates, gifts) and the AI port.
- **A new engine family** (Gen 5, Emerald expansion): a new game object for `RunEnv` (~70 lines, like `RRGame`)
  plus its whole fight pipeline; weeks, dominated by the simulator / AI, not by this layer.

## Line counts

| | before (916ec0e) | after |
|---|---|---|
| `scripts/*.py` | 7,495 | 7,651 (+156) |
| `ai_util/*.py` | 2,329 | 2,329 |

The expected direction was fewer lines; it went up by 156. Where: `run_env.py` +69, `RRGame` + `BdspGame` ≈ +100
(the run loops they replace were ≈ 75 lines), `build_rr.py` +77 (the trainers / encounters writers; the matcher
moved there from `rr_probe.py`, −60), dead code −35. Plus two `game.json` files (~10 lines each) and the filled
`data/rr/trainers.json` / `encounters.json` (data, written by `build_rr.py`).
