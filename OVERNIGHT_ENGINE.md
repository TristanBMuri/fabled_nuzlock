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

## Cost so far

Steps 1-2: ~35 min wall time (22:20-22:55). Rust builds are incremental, ~7 s.
