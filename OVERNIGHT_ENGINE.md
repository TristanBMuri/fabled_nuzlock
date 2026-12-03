# Overnight 2026-12-03 → 04: BDSP and Luminescent on poke-engine

The agent's report (and its memory if restarted). Branches: project `t3/bdsp-rust-engine-port`
(this checkout), engine `t3/bdsp-rust-engine-port` in `poke-engine/` (a worktree of the fork,
based on `nuzlock` fcf6b95). Nothing merged, nothing pushed.

## Summary (final, 2026-12-03 23:50)

| step | result (all measured tonight; commands in each section) |
|---|---|
| 1 baseline | pytest 61/61; engine gen8 939/939; rr: the known 50 failures (incl. 3 test_rr_conformance already failing on `nuzlock`); engine_diff Gen 8 974/1000, RR 383/400 |
| 2 BDSP mechanics | feature `bdsp`, package `poke_engine_bdsp`; BDSP trainer positions agreeing with Showdown **31.3% -> 98.5%** (held-out boxes **98.1%**) |
| 3 Gen 4 AI in Rust | the Rust AI's exact choice distribution **equals the Python AI's on 2777 of 2780 decisions** (full information, off- and on-policy, routes and bosses); 98.4-98.7% top-choice agreement under the planner's partial information; 18 us a decision |
| 4 fights end to end | seed 300, 31 fights x 8: Showdown path vs engine path **same majority outcome 31/31, mean abs. dP(win) 0.012, 48x less compute**; same player on both simulators (hybrid): within noise on the 6 hardest fights x 64 after two engine-path fixes (PP, damage rolls) |
| 5 Luminescent | `scripts/build_luminescent.py` (data gitignored, AGPL), 531 trainers in story order; engine gaps: 0 unknown species / moves / abilities, 2 items (done), 18 changed moves (done: `POKE_ENGINE_MOVE_PATCH`), 472 changed species (done via `rl/game_state.py`, equal to Showdown's state on all 37,920 BDSP mons tested); fights run engine-only, **unverified** (no reference sim) |
| 6 patch | `rl/poke-engine.patch` = `git diff f7b147f` of the engine branch; applies cleanly to f7b147f and reproduces `src/` exactly |
| after | gen8 and rr builds unchanged: engine outcome tables identical on all 1000 Gen 8 and 400 RR engine_diff positions (975/1000 and 380/400 agree: Showdown sampling noise, 3 borderline flags flip each way); rr test failures identical; gen8 939/939; bdsp 955/955 |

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

Final build (after steps 3-5 also changed the converter: Belch, Ghost Curse; and the engine:
Safety Goggles, Terrain Extender), re-measured at the end: development 985/1000 = **98.5%**, held
out 981/1000 = **98.1%**, Gen 8 build 313/1000 (`results/bdsp_engine_diff_*.log`).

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
4.12 / 3.88. Seed 301, bosses only (`results/bdsp_fights_s301_bosses.log`): Cynthia 0.50 / 1.00
and **Flint 1.00 / 0.12 (7 of 8 engine fights lost at the 100-turn cap)**. Both gaps were
followed up:

**Separating the player from the simulator.** The two paths have different players (the calc
bot's rollout search on partial information vs MCTS against an exact AI model). A third path,
`--paths hybrid`: the fight on Showdown against the Python AI, the player = the same engine MCTS
deciding on the converted state each turn. Hybrid vs engine = the same player on two simulators.
- **Flint was an engine bug, now fixed**: Luxray with Choice Specs locked into Rest, an endless
  loop: poke-engine deducts PP only below 10 (a search shortcut), so a 10-PP move never ran out.
  `bdsp_play` now deducts every use in the played fight (changing generate_instructions instead
  broke 640 vanilla tests, which expect exact instruction lists: reverted). Seed 301 Flint after:
  16 / 16 wins, 0 turn-cap losses.
- **Cynthia was mostly the player**: the hybrid (same MCTS player on Showdown) wins as often as
  the engine path.
- **A residual bias, found and fixed**: on the six hardest fights x 64 battles, the engine path
  gave the player ~0.15-0.25 fewer deaths a fight than the hybrid. Half of it is the information
  regime (the Python AI on Showdown plays with partial information by default, the Rust AI with
  full; `--full-info`), the rest was `bdsp_play` drawing outcomes with mean damage
  (`branch_on_damage=false`): a KO on high rolls never happens. With damage rolls sampled:

| six hardest fights x 64 battles, P(win) / deaths a fight | hybrid, partial info | hybrid, full info | engine, mean damage | **engine, rolls sampled** |
|---|---|---|---|---|
| seed 300 (Candice, Volkner, Bertha, Flint, Lucian, Cynthia) | 0.945 / 0.98 | 0.969 / 0.91 | 0.979 / 0.83 | **0.948 / 1.02** |
| seed 301 | 0.990 / 0.64 | 0.997 / 0.53 | 0.997 / 0.41 | **0.992 / 0.56** |

**Final run, final engine, all three paths** (`results/bdsp_fights_final_s300.log`, seed 300, 31
fights x 8): P(win) Showdown 0.976 / hybrid 0.992 / engine 0.988; deaths a fight 0.302 / 0.169 /
0.250; Showdown vs engine same majority outcome **31/31**, mean abs. dP(win) 0.012, deaths 0.125,
**48x less compute** (1203 s vs 25 s summed); hybrid vs engine 31/31, 0.004, 0.097.

With 64 battles the standard error of deaths a fight is ~0.1: the final engine path is within
noise of the same player on Showdown with full information (`results/bdsp_fights_hard64_*.log`).
All 31-fight runs, hybrid vs engine (16 battles a fight, before the rolls fix): same majority
outcome 62 / 62 after the PP fix, mean |dP(win)| 0.000 / 0.012.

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
| items unknown to the engine | 2 (Safety Goggles, Terrain Extender; 1 trainer mon each) | **done** (bdsp.rs, 2 tests) |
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
  are unverified: the engine's Gen 8 ability effects stand in for Luminescent's. Seed 300's
  walk (the env's capped box, fast chooser), 37 fights x 8 battles in **9 s wall**: every fight
  won, 0.15 deaths a fight (E4 Aaron 1.25, Lucian 1.38, Cynthia 1.00; `results/lumi_engine_fights_s300.log`).
  Luminescent is meant to be hard; the capped box vs Team 1 sets wins anyway: worth a look by the
  owner before trusting the folder (level rule, IVs / EVs of Luminescent trainers, Team 1 choice).
- Changed in the env for nothing: two BDSP-specific constants in scripts/ would need one line each
  for a new game, which I did not edit (the other agent's refactor): `gauntlet.STONE_GATE`
  (`rl/bdsp_matchups.py --game` sets it at run time) and the rival name `Pokémon Trainer Cedric`
  (the converter uses that name). The planner's Showdown battles (runner.py,
  gen8customgamenogimmicks) would play Luminescent with vanilla data: use the engine path.

## Step 6: the fork's backup patch (done)

`rl/poke-engine.patch` = `git diff f7b147f HEAD` inside `poke-engine/` (the engine branch: `nuzlock`
plus the 8 BDSP commits), 51 files, 852 kB. Checked: `git apply` on an export of f7b147f succeeds
and the resulting `src/` equals the branch's. The old patch was exactly `git diff f7b147f nuzlock`.

## Unfinished or doubtful

- BDSP conformance left: Copycat, Power Swap, a sound move through Substitute, Sweet Scent's
  evasion, Lock-On / Mind Reader and Mean Look (`trapper`) volatiles, Uproar, Struggle (the engine
  refuses it; the Rust AI then returns every option): ~1.5% of positions together.
- The AI: three positions in 2780 (confusion on its last turn, dropped by the converter); the
  partial-information regime of the planner is not modelled (the engine state is full information).
- `bdsp_play` is a full-information player against an exact AI model: it is not the planner's
  battler. Plugging the engine into plan_gauntlet.py was out of scope (not rewritten, as asked).
- The volatile bitset (u128) has 5 free bits left (123 used).
- Luminescent: no reference simulator, ability / item effect changes in Luminescent's code not
  known, encounter gates of trainer-less zones rough, shops / gifts / hidden items not placed,
  random team variants reduced to Team 1. The 3.0 and Vanilla folders of the same commit are
  untested with the converter.
- Re-run at the end on the final build: the AI diff, off-policy 630 decisions (TV 0.001: the
  last-turn-confusion class) and on-policy bosses 792 decisions (TV 0.000), top choice 100% both.

## Cost (for the paper's "cost of adding a game")

- Wall time: 22:20 -> 23:50 = **~1.5 h** for everything above, one agent, with another agent's
  7-worker job on the machine. By step: setup + baseline ~10 min; BDSP mechanics ~15 min; the AI
  port and its exact diff ~25 min; fights end to end incl. two engine-path bugs ~30 min;
  Luminescent converter, gap list, state builder, items ~20 min; final checks ~10 min.
- Compute: every measurement ran in seconds to ~8 min (6 workers); the slow part is always the
  Showdown reference (1203 s of 1228 s in the final 3-path run).
- Tokens: not metered by me; a rough guess from the session length is 3-5 M input tokens
  (mostly re-read context) and ~0.15 M output tokens.
- Size: engine +4.4k lines (21 files: bdsp.rs ~400, bdsp_ai.rs ~1150, bdsp_ai_data.rs ~830
  generated, bdsp_play.rs ~120, tests ~250, small hooks); project: 9 new Python files
  (~1300 lines: rl/bdsp_matchups.py, bdsp_engine_diff.py, bdsp_ai_data.py, bdsp_ai_diff.py,
  bdsp_fights.py, game_state.py, engine_fights.py, lumi_gaps.py, scripts/build_luminescent.py)
  and +~25 lines in existing files (rl/convert.py, rl/engine_diff.py, ai_util/sim_bridge.js: 2
  lines, pyproject.toml, .gitignore, rl/README.md).
- What made it cheap: BDSP's reference battles were already Gen 8 Showdown, so the engine needed
  content (items), not mechanics; the Python AI was readable line for line; exact enumeration of
  both AIs' rolls turned "agreement" into an equality test that found the one float-order bug.
  A game with its own mechanics (RR) or no reference sim (Luminescent) costs more.
