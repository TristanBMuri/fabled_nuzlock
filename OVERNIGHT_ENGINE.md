# Overnight 2026-12-03 → 04: BDSP and Luminescent on poke-engine

The agent's report (and its memory if restarted). Branches: project `t3/bdsp-rust-engine-port`
(this checkout), engine `t3/bdsp-rust-engine-port` in `poke-engine/` (a worktree of the fork,
based on `nuzlock` fcf6b95). Nothing merged, nothing pushed.

## Setup (decisions)

- The T3 harness had already made `poke-engine/` a worktree of the fork on branch
  `t3/bdsp-rust-engine-port`, but at upstream `main` (f7b147f), not `nuzlock`. It held no work, so
  I reset that branch to `nuzlock` (fcf6b95) and used it as the engine branch instead of a sibling
  `~/CodingProjects/pe-*` directory. The cancelled earlier attempt's branch
  (`t3/bdsp-engine-port-overnight`, worktree t3-121984fc) is untouched and unused.
- `pokemon-showdown/` and `pokemon-showdown-rr/` here are T3-made worktrees of the clones without a
  build; `dist/` in each is a symlink to the main checkout's built `dist/` (read-only use).
- BDSP plays on vanilla Showdown as `gen8customgamenogimmicks` (scripts/runner.py), so the Gen 8
  build's mechanics are already the reference; what BDSP needs is the content (items) and the AI.
  New cargo feature `bdsp` = `gen8` + `src/genx/bdsp.rs`, built as a third Python package
  `poke_engine_bdsp` (`poke-engine/poke-engine-py-bdsp`, same bindings source, like the RR one).
  New enum names (items, volatiles) are shared by every build, as the RR port did; their effects are
  `#[cfg(feature = "bdsp")]`. None of the new item names occurs in gen8 random battles (checked in
  Showdown's data/random-battles/gen8), so the Gen 8 numbers cannot move.

## Step 1: baseline (done)

| check | result |
|---|---|
| `uv run pytest -q` | 61 passed |
| `cargo test --release --features gen8` | 939 passed, 0 failed |
| `cargo test --release --features rr` | 53 failures, all known: 38 test_battle_mechanics + 9 lib (mechanics RR changes on purpose, rl/README.md) and **3 test_rr_conformance failures that are already on `nuzlock`** (dryskin sun / heavy rain, permanent grassy terrain, sandstorm + Sand Veil; pre-existing, not mine). The list is kept and diffed after every change: identical so far. |
| `rl/engine_diff.py --positions 1000` (Gen 8 vs Showdown gen8randombattle, seed 0) | 0 not convertible, 2 engine errors (Struggle), 998 compared, **24 disagree (2.4%) → 974/1000 = 97.4% agree** |
| `rl/engine_diff.py --rr --positions 400 --samples 100` | 0 not convertible, 400 compared, **17 disagree (4.25%) → 95.75% agree** (README's 97% was an older data state) |

Reproduce: `uv run python rl/engine_diff.py --positions 1000` and `uv run python rl/engine_diff.py
--rr --positions 400 --samples 100` (~5 + ~4 min, one process each). Logs: `logs/engine_diff_base*`.

## Step 2: BDSP mechanics on the engine (done)

**What BDSP needed.** The positions: `rl/bdsp_matchups.py` walks the gauntlet with the real env
(encounters, level cap, best4 moves, TMs and items in hand, the planner's fast chooser) but every
battle is stubbed as a won fight, so each seed reaches the Champion: 395 matchups per seed (the rival
skips), seeds 300-303 for development, 310-313 held out. `rl/bdsp_engine_diff.py` = engine_diff's
`compare` on random-move positions of those matchups (2 per sampled matchup, 200 Showdown replays
each, 6 workers, ~20 s for 1000 positions). An inventory of every species / move / ability / item
in data/bdsp (all trainers, all learnsets and TMs, every player item) against the build found only
items missing: Quick Claw, Rose Incense, Metronome, Rock Incense (the player's), Big Root, Zoom Lens,
Mental Herb, Lagging Tail, Persim Berry (trainers'). Species formes (Rotom, Shellos, Wormadam) and
all moves and abilities were already known.

**Fixed** (all `#[cfg(feature = "bdsp")]`, `poke-engine/src/genx/bdsp.rs` + 5 hooks in
generate_instructions.rs, 13 tests in `tests/test_bdsp.rs`): the nine items; then the clusters of
the first diff: **Simple** (Gen 5+ doubling; the engine only had Gen 4's; Bibarel is in most boxes:
~20 of 54 disagreements), Stockpile's +1 Def / SpD, a Ghost's Curse (half HP, the foe loses 1/4 a
turn; the engine had no Ghost Curse at all), **Rivalry** (no genders in the engine: here every mon is
packed male, so Showdown's gender is a function of the species; a table of the 74 female-only and
259 genderless species from Showdown's gen8 dex). Converter (`rl/convert.py`, +14 lines):
`use_bdsp()`, the Metronome count as volatiles `metronome0-5`, and switches by slot (two Magikarp,
two Machoke: `switch:<slot>`, the parser the RR port added). `ai_util/sim_bridge.js`: 2 lines, the
dump's `volatileData` carries the Metronome item's `numConsecutive`.

| 1000 BDSP trainer positions, 200 replays each | not convertible | disagree (of compared) | **fully agree** |
|---|---|---|---|
| Gen 8 build (before), seeds 300-303 | 67% (items) | 4.6% | 31.3% |
| bdsp build, seeds 300-303 (development) | 0.5% | 1.0% | **98.5%** |
| bdsp build, seeds 310-313, sampling seed 1 (held out) | 0.4% | 1.5% | **98.0%** |

Reproduce: `uv run python rl/bdsp_matchups.py --seeds 300-303` (2 s), then
`uv run python rl/bdsp_engine_diff.py --positions 1000` (`--build gen8` for the before row;
`--matchups logs/bdsp_matchups_heldout.jsonl --seed 1` after `--seeds 310-313 --out
logs/bdsp_matchups_heldout.jsonl` for the held-out row). Logs: `results/bdsp_engine_diff_*.log`.

**Left** (single cases in 2000 positions): Copycat (the engine does not copy, 6), Power Swap (3),
a sound move through Substitute (Growl vs a Sub: the engine's Substitute blocks every stat drop, 3),
Sweet Scent's evasion -2 (the engine's StatBoosts has no evasion, 2), Kinesis, Lock-On / Mind Reader
and Mean Look's `trapper` volatiles (not convertible, 9), Uproar (engine error, 1). Approximations by
design: Stockpile has no layers (a 4th Stockpile still boosts; Spit Up power unchanged), the
Metronome count ignores whether the last move failed, Quick Claw does not combine with Quick Draw.
The engine's volatile bitset is a u128: 122 of 128 bits are now used.

## Step 3: the Gen 4 trainer AI in Rust (done)

`poke-engine/src/genx/bdsp_ai.rs` (~1100 lines, `#[cfg(feature = "bdsp")]`): `ai_util/bdsp_ai.py`
line for line (the switch check, Basic / EvalAttack / Expert over every usable move, the post-KO
switch-in), deciding on the numbers the Python AI sees, not on the engine's mechanics: poke-env's
move data and the Gen 4 effect classes come from a generated table (`rl/bdsp_ai_data.py` ->
`src/genx/bdsp_ai_data.rs`, 796 moves), and calc_bot's damage formula is ported term for term at
the max roll, in f64 and in the Python's operation order (it multiplies and divides by a multi-hit
move's expected hits, and that float rounding decides ties between Fury Swipes and a single hit:
found by the diff). Every random roll of the Python AI (`_odds`, `randrange`, the tie-break) is a
weighted coin; `bdsp_ai_choice_weighted` enumerates all of them depth first and returns each choice
with its exact probability (sampling 2048 times past 2048 branches; never reached in the diffs).
18 us a decision at bosses. Bindings: `bdsp_ai_choice_weighted`, `bdsp_ai_debug` (per-move script
deltas with every roll forced one way), `mcts_vs_ai` / `monte_carlo_tree_search_vs_ai` (MCTS with
side two drawn from the AI, as RR's).

**Measured** (`rl/bdsp_ai_diff.py`): BDSP fights on Showdown, p2 = the Python AI; at every p2
decision with more than one option, the Python AI's rolls are enumerated too (its `random` and
`_odds` patched with the same depth-first walk), so both distributions are exact; agreement =
the most probable choices overlap, tv = total variation between the two distributions.

| positions (`results/bdsp_ai_diff.log`) | decisions | top choice agrees | mean TV | exactly equal |
|---|---|---|---|---|
| off-policy (p1 = calc bot), all trainers | 634 | 100.0% | 0.000 | all |
| on-policy (p1 = engine MCTS vs the Rust AI), all trainers | 606 | 100.0% | 0.000 | all |
| off-policy, bosses only | 693 | 100.0% | 0.003 | all but 1-2 |
| on-policy, bosses only (3 seeds) | 758 / 820 / 709 | 99.9-100% | 0.001-0.002 | all but 1-3 |
| off-policy, the planner's partial information (the Python AI sees only revealed mons) | 642 | 98.4% | 0.015 | |
| bosses, partial information | 764 | 98.7% | 0.010 | |

RR's port reached 97% / 96% (a looser measure: the Python pick in the Rust top set). Here the two AIs
are the same AI on full information. **Disagreement classes left:** (1) confusion on its last turn:
the converter drops it (Showdown ends it before the move) but the Python AI still sees the foe as
confused (Confuse Ray -5); all residual cases in the full-information runs. (2) After a faint,
poke-env's mirror keeps the fainted mon's stat stages, Showdown and so the converted state have
cleared them, so the post-KO damage ranking can pick another mon (3 of 777 in one run). (3) Under
the planner's default partial information the Python AI counts only the player's revealed mons
(hazards scored -10 while the player's bench is unseen) and only revealed moves; the engine state
is full information, so the Rust AI plays the full-docs regime. (4) No PP left: the Python AI
Struggles, the engine has no Struggle (the Rust AI then returns every option). Converter fixes found
here: Belch is disabled until Showdown offers it (the engine had no berry rule), and the Ghost Curse
has its own volatile `ghostcurse` (the vanilla CURSE mark stays, so the vanilla tests pass).

Reproduce: `uv run python rl/bdsp_ai_diff.py --battles 200 --workers 6` (seconds; `--p1 engine`
on-policy, `--bosses`, `--partial-info`; `--rescore <log>` re-runs a Rust build on saved states).

## Step 4: BDSP fights on the engine end to end (done)

`poke-engine/src/genx/bdsp_play.rs` + binding `bdsp_play(state, iterations, seed, max_turns=100)`:
a whole fight on the engine (side one = MCTS against the Gen 4 AI model, `iterations` a decision;
side two = the Rust Gen 4 AI with its rolls drawn; every turn's outcome drawn from the engine's
table; the last-used-move tracking on, as MCTS has it; 100 full turns = a loss, as the runner).
`rl/bdsp_fights.py` plays the same fights both ways, N battles each: Showdown path = what
plan_gauntlet.py plays (scripts/runner.py SimBattleRunner, calc bot + rollout search 9,8 on
every fight, the Python Gen 4 AI, the planner's partial information); engine path = `bdsp_play`
from the fight's turn-1 Showdown dump. Fights: seed 300's run from rl/bdsp_matchups.py (the fast
chooser's box at the level cap), every boss and every 20th route trainer.

| seed 300, 31 fights x 8 battles a path (`results/bdsp_fights_s300.log`) | Showdown | engine |
|---|---|---|
| mean P(win) a fight | 0.988 | 0.988 (mean abs. diff 0.016) |
| mean deaths a fight | 0.238 | 0.246 (mean abs. diff 0.097) |
| clean wins (no death) | 0.887 | 0.855 |
| same majority outcome (win / loss) | | **31 / 31** |
| compute, summed over workers | 1338 s | **31 s: 43x faster** |

The fights that are not sure wins agree within the noise of 8 battles: Candice deaths 0.62 / 0.88,
Volkner 0.25 / 0.12, Bertha 0.50 / 1.25, Lucian 1.12 / 0.88, Cynthia wins 0.62 / 0.88 and deaths
4.12 / 3.88. Flint: the engine lost 2 of 8 with no death: the 100-turn cap (a long stall; the
Showdown path's searched Flint fight took 393 s for 8 battles). Seed 301, bosses only: see below
(added when the run finished). Not measured: whether the two paths agree on a run (whole
gauntlet) rather than fight by fight; the engine path's MCTS is not the Showdown path's searcher
(different players), so agreement here is of outcomes, not of decisions.

Reproduce: `uv run python rl/bdsp_fights.py --seed 300 --battles 8 --every 20 --workers 6` (~8 min
wall with another job on the machine).

## Step 5: Luminescent Platinum as data (converter done; engine gaps listed, the cheap ones done)

**Converter.** `scripts/build_luminescent.py` (new file) builds `data/luminescent/` in the shape
of `data/bdsp/` from TeamLumi/luminescent-team pinned at `0f60f128e28c8c365bdec025cbe18d8d39d9ba06`
(2026-10-28), `__gamedata/gamedata2.0`. Data and source are **not committed** (AGPL-3.0):
`.gitignore` keeps only `data/luminescent/README.md` (how to fetch, the choices). Local checkout:
`~/CodingProjects/lumi-data/luminescent-team` (sparse: gamedata2.0 + gamedataVanilla). Output:
629 species (forms named by Showdown's formeOrder), 629 learnsets, 260 evolution lines, 567
moves, 744 trainers, **531 in the story order** (8 gyms in Platinum order, 4 E4, Champion; League
locked as data/bdsp), 183 encounter areas, 44 TMs, 14 held items. The env walks it:
`rl/bdsp_matchups.py --game luminescent` (518 matchups a seed).

Decisions taken for the owner: story order = the trainer mapper's zone order (it is in story
order: Roark, Mars, Gardenia, Jupiter, Fantina, Maylene, ...); singles only; Luminescent's four
random teams per gym leader / E4 / Champion / late rival: **Team 1 is the one fought**, all four
in trainers.json; level-100 rematches and the post-game cut; the rival (Barry or Cedric in the
mapper) renamed `Pokémon Trainer Cedric` so scripts/nuzlocke_env.py's rival rule works unchanged;
wild areas without trainers open at the first trainer whose top level reaches the area's lowest
wild level (rough: a few post-game areas open at the start: Resort Area, Lake Verity (After));
TMs / held items only from the ground items of zones with trainers (no shops, gifts, hidden items;
175 ground items in zones without trainers not placed).

**What Luminescent changes that the engine does not handle** (`rl/lumi_gaps.py`):

| | count | status |
|---|---|---|
| species / moves / abilities unknown to the engine | **0 / 0 / 0** | nothing to do |
| items unknown to the engine | 2 (Safety Goggles, Terrain Extender; 1 trainer mon each) | open |
| moves whose numbers differ from Showdown gen 8 | **18** of 564 used: power 18, accuracy 4, type 2 (Cut Grass, Rock Climb Rock), PP 10 | **done** for the engine: `POKE_ENGINE_MOVE_PATCH` |
| species whose base stats / types / abilities differ from Showdown gen 8 | **472 of 629** (abilities 370, stats 188, types 52; 27 forms not in gen 8) | **done** for the engine via `rl/game_state.py`: the state carries stats, types and abilities |
| ability / item *effects* changed in Luminescent's code | not visible in the tables | unknown |

- **Move numbers**: a runtime data switch in the bdsp build: `POKE_ENGINE_MOVE_PATCH=<file>`
  (lines `MOVEID power accuracy TYPE category`) patches the move table when it is built;
  `rl/lumi_gaps.py --patch data/luminescent/engine_moves.txt` writes the 18 (gitignored). No
  Luminescent data in either repository. Test: `tests/test_bdsp_patch.rs`. PP is not patched
  (the state carries it). Not done: the Rust AI's move table (bdsp_ai_data.rs) is poke-env's
  vanilla view, so the AI still scores those 18 moves at their vanilla numbers.
- **The starting state without Showdown**: `rl/game_state.py` builds the engine State from two
  packed teams and a game folder (base stats, IVs, EVs, nature, level; base PP; the slot-0
  ability when none is given). Checked against Showdown's own turn-1 state on BDSP: **every stat,
  type, ability, item, move and PP equal on 37,920 mons of 3,160 matchups**. For Luminescent this
  is the only way in: Showdown's gen 8 data would play vanilla stats, types and moves.
- `rl/engine_fights.py --game luminescent`: Luminescent fights entirely on the engine (state
  from the folder, move patch on, `bdsp_play`). There is **no reference simulator** for
  Luminescent (the Showdown clones are read-only and have no Luminescent mod), so these fights
  are unverified: the engine's Gen 8 ability effects stand in for Luminescent's, and the AI
  scores with vanilla move numbers.

## Cost so far

Steps 1-2: ~35 min wall time (22:20-22:55). Step 3: ~1 h 10 min (to ~00:05). Rust builds are incremental, ~7 s.
