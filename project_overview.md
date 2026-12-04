# Nuzlocke Gauntlet RL

**Goal: a general Nuzlocke solver.** Given a gauntlet it has never seen
(ordered trainers, route encounter tables, permadeath, one catch per route),
clear it with as few deaths as possible. Battles run on a local Pokémon
Showdown + poke-env; no ROM, no emulator. One fixed mechanic set
(`gen8customgamenogimmicks`); ROM-hack mechanics are a later mod problem.

Reframed 2026-09-15 after the battler experiments (NOTEBOOK.md). What
changed: the battler is no longer "a policy that beats Showdown heuristics".
It is a learned prior plus search over the real engine, with a risk objective.
The run layer queries it for death probabilities instead of handing it a
party. Generality is a first-class constraint, not a stretch goal.

Side goal (unchanged): better Pokémon decision logic than Showdown's built-in
heuristics, both as opponent AI and as a teacher.

**2026-10-10:** nothing learned is on the path. The battler is the scripted
damage-calc bot with rollout search over the engine; the run layer is the
scripted planner. Every learned component was measured and retired (PPO from
scratch, BC prior, RL finetune, expert iteration, value leaf, learned run
layer). This is a simulation-based planner; learning returns only when a
measured gap demands it. The layer descriptions below are kept as the design
history; the roadmap items reflect the decision.

---

## Paper roadmap (2026-12-03, third pass after the council review; the current plan, everything below is the design history)

**Aim.** Turn the project into a paper, for fun, venue open; it stays the place where the user learns RL.
One paper is the target. A second one (blind play, more games) is the wish list at the end of this section.

**What a Nuzlocke is, in the user's words (2026-12-03).** A long-horizon plan that overcomes or subverts
attrition by creative thinking: finding value in pieces that are worth less on paper but come together into
a complete picture that solves an obstacle conventional play does not solve trivially.

**Working question** (the user's choice, 2026-12-03, after a third council round found the earlier version too
long). In a permadeath run, can an agent learn which team members the fights ahead still need, and get
further by planning around them?
1. Does that need differ from strength on paper, for example weak mons that matter only together?
2. Does it help more when the battler knows it too, not only the team chooser?
3. Does it hold on gauntlets the agent was not trained on?

**In RL terms.** A run-level value function V(box, fights ahead) = the expected number of fights the run
still clears. A mon's worth = V with it − V without it (its marginal value; the "shadow price" of losing
it). V is learned from the agent's own runs and refitted as the agent improves (approximate policy
iteration). Because V takes the whole box, the worth of one mon depends on the others: two mons that are
each weak alone can each be worth a lot together.

**The comparison (P4).** Ways to value a mon × places to use the value.

| Valuation | What it is | Learned |
|---|---|---|
| none | every battle is played for its own win chance | no |
| best fixed price | one number for any death (D21), the best of a sweep | no |
| strength on paper | a price from level and base stats, the same in every box | no |
| hand-written look-ahead | "is this mon the only answer to a boss ahead?" from the damage calc | no |
| plan-based chooser (the user's idea, 2026-12-03) | built backwards from a win condition, see below | no at first |
| learned value | V(box, fights ahead) | yes |
| oracle | hindsight: the mons the run later needed are protected | no (upper bound) |

**Plan-based chooser (the user's idea).** Build the team backwards from the goal, one slot at a time:
(1) find a win condition, one of our mons that can knock out most of the enemy team under a condition (a
boost, a blocker removed); (2) list what stops it (what outspeeds, walls or kills it); (3) fill each
further slot with the mon that removes one obstacle; (4) among the plans that work, take the one that risks
the fewest and least-needed mons. Hand-written first (damage calc + a few simulated turns); a learned
version (a model that proposes the win condition and the fill order, one slot conditioned on the ones
before = an autoregressive policy) only if the hand-written one shows the idea works. The team comes with
its plan (who sweeps, what goes first, who may die), which is the richer chooser → battler signal the
price per mon lacks. **As a coach:** over the fights ahead it names the win condition per boss, which mons
are kept to support it and until when ("Stantler is needed through the third gym, then replaceable by
another mon's evolution"). A mon's need has an end date; V(box, fights ahead) expresses the same thing as
the fights ahead shrink and the box grows. Needs evolution timing, which `rr_run.py` does not model yet.

Used in: team choice only / team choice and battle search. ("Battle search only" is dropped: D21 was
roughly that and moved fights cleared by +0.4 ± 0.9.)
Beside the scoreboard, one analysis for the user's view: the cases where the learned worth and the
on-paper ranking disagree most, and whether those mons are the ones that later solve a boss.
Reference arm for the learned value: the `searched` chooser (it already asks the battler by simulating each
candidate team), ahead of greedy and `cover`. One evaluation slice on starved boxes (few mons available),
where weak-on-paper mons have to carry weight. V is shown fitted twice: before and after the battle search
gets the worth, because the battler changes when it does.
Stated limit of paper 1: the only signal from chooser to battler says who to keep alive, not how an
unusual combination wins (a role such as "sets up, may then die"). If the battler cannot find that line,
V only learns that the team fails. "How far with how few resources" is what we measure, not the question.

**Rules that change with a paper.**
- One question. Work that does not serve it is a side track and says so.
- A frozen benchmark version (rules, data, engine commit, seed lists, reproducible seeds). A change makes
  a new version; tables name their version.
- Exploration on development seeds; test seeds are read once per phase, with the metric stated before.
- Deaths are reported next to fights cleared, never folded into one score. The search budget per
  decision is part of the rules (the agent may fork the simulator).
- The simulator is the benchmark, not the ROM: we report agreement with the reference sim, we do not
  claim the cartridge. One simulator in the loop. The benchmark ships loaders, not the games' data.
- Minimal code is the rule for the Python / RL side, the part the user works with. The Rust engine fork
  may grow; the user does not review it, agents do, against `engine_diff.py`.
- Generalisation is tested on rerolled gauntlets (changed sets, shuffled order), not on new games.
  State 2026-12-04: the first model is split by seed with a branched check set from held-out seeds;
  Radical Red has one trainer order, so that only tests new boxes against the same trainers. The
  rerolled gauntlets are still to build and are needed before a generality claim.

| Phase | What | Done when |
|---|---|---|
| **S0** Ceiling test (the first formal step) | How much room is there at all? On Radical Red: `rr_run.py --chooser cover` on the 36 seeds (never run); a hindsight oracle that protects the mons the run later needed (needed = measurably improves the odds to win a fight compared to the box without it; the user's definition); a clean fixed-price sweep (0, 0.5, 1, 2) | A table: none / best fixed price / oracle. If the oracle is about as good as the fixed price, the question is reconsidered before anything is built |
| **P0** Related work | Time-boxed, papers read in full: Slay the Spire 2 RL (arXiv 2611.31076, 2611.12088; does it already value single units?), constrained MDPs and shadow prices, approximate dynamic programming, roguelike benchmarks (NetHack), Metamon / PokéChamp | A notebook entry: what is left for us |
| **P1** Benchmark v0 | Singles, full docs, Radical Red + BDSP. Frozen rules, dev / test seeds, rerolled gauntlets as the held-out set, a survival-curve metric with intervals, baselines greedy / `cover` / `searched` | One command reproduces the baseline table; a git tag |
| **P2** Non-learned arms | Strength on paper, the hand-written look-ahead, and the plan-based chooser (hand-written; designed with the user) | All in the baseline table; for the plan-based chooser also the coach readout for one run |
| **P3** Run-level value | V(box, fights ahead), designed with the user one choice at a time (inputs, network, labels, loss, split, gates), then the refit loop | The gates set in the design |
| **P4** The comparison | The table above on test seeds and on rerolled gauntlets | A measured difference, either sign |
| **P5** Stretch: a third game | Luminescent Platinum (`TeamLumi/luminescent-team`) as the test of the abstraction: it lands with zero changes to `rl/`. Time-boxed | A baseline row + the port's cost |
| **P6** Write-up | Draft, venue | A draft the user would show someone |

Order: S0 first. P0 beside it (reading, no compute). P1 → P2 → P3 → P4. One heavy job at a time.

**State 2026-12-04.** S0: `cover` on the 36 seeds and the price sweep are done, the hindsight oracle is
not. P0: not started. P1: the run interface exists on Radical Red (steps catch / team / loadout, the
state, reward +1 per fight won, no discount), nothing is frozen yet. P3: the design is agreed (seven
decisions, `NOTEBOOK.md` 2026-12-04), no model code. Baseline: `results/rr_runs_base`, 14.75 fights.

### Feature roadmap (2026-12-04)

By area, in the order to build within each. Tags: **paper** = needed for paper 1, **nice** = helps but
the paper stands without it, **wish** = not in paper 1.

| Area | Feature | Tag | Done when |
|---|---|---|---|
| Agent | Round-zero data: scripted runs with random team changes | paper | A few hundred seeds on disk, every step with its state |
| Agent | Save / restore of a run | paper | A restored run replays identically |
| Agent | Branched check set from held-out seeds (several sixes per state, each played several times) | paper | The noise of "remaining fights" from one state is measured |
| Agent | Summary model: linear, then 2 hidden layers; outputs remaining fights + the next fight (won, who dies) | paper | Prediction gate: beats the matchup-table rule and the mean per fight number |
| Agent | Ranking and play gates (100 held-out seeds) | paper | The model's six beats `cover`'s on the check set, then in play |
| Agent | Iteration: the model picks, its runs retrain it; lambda 1 / 0.8 / 0 compared | paper | Two rounds without a gain, or the round cap |
| Agent | Set model (one vector per mon, no species identity) | paper | Compared with the summary model on the same check set |
| Agent | Loadout, then catches, as learned decisions | nice | Each beats its scripted default, paired |
| Agent | Non-learned arms: strength on paper, the look-ahead rule, the plan-based chooser | paper | Rows in the comparison table |
| Agent | Hindsight oracle | paper | The upper-bound row of S0 |
| Benchmark | Frozen version: rules, data, engine commit, dev / test seeds, one command for the baseline table | paper | A git tag |
| Benchmark | Rerolled gauntlets (changed sets, shuffled order) | paper | A held-out row in every table |
| Benchmark | The interface on BDSP | nice | `state()` and the three steps on `BdspGame` |
| Benchmark | Luminescent, with one of four boss teams drawn | wish | A baseline row |
| Fidelity | Evolution timing as a choice (the plan-based chooser's coach needs it) | nice | A mon may stay unevolved |
| Fidelity | Delayed wild encounters, encounter routing (TODO G0), Repel manipulation (G1) | nice | Routed boxes next to drawn ones |
| Fidelity | Raid fights played, not free catches | nice | Needs the raid bosses' levels and sets |
| Fidelity | Engine gaps: Rivalry (gender), Illusion through the converter, Castform | nice | `engine_diff --rr` cases gone |
| Fidelity | Trades, Celadon eggs, shops and money | wish | |
| Fidelity | Doubles fights played as doubles | wish | |
| Insight | Model predictions and per-step credit in play mode | paper | Shown next to each decision |
| Insight | Read-only viewer for stored runs | nice | A results file opens in the page |
| Insight | Human baseline from `results/human_runs.jsonl` | nice | The user's runs on the dev seeds in the table |
| Reading | P0 related work, papers read in full | paper | The notebook entry "what is left for us" |

**Decided 2026-12-04** (the interface and the model design; `NOTEBOOK.md`): deaths count only through the
state (reward +1 per fight won); V takes the summaries first, then per-mon sets, and is fitted to
lambda-blended remaining fights with the next fight's outcome as a second output.
**Open decisions (the user's, each when its phase starts):** the wording above (now); D24 (the team judge
with win, per-mon death and KO heads, planned 2026-11-27): it waits for S0, then it either continues as
planned or its set network becomes the body of V (after S0); the metric and how deaths count (P1); what
V takes as input and what it is fitted to, and whether the battle search scores an outcome by V of the
whole surviving box or by a price per mon (per-mon prices fail when two mons answer the same boss: each
looks cheap alone, both may be sacrificed; Neon, round 3) (P3).

**Wish list, not in paper 1** (the user's, kept; a game is added only at the measured cost of the last port).
Doubles as a second format. A blind track (an enemy team is unknown until met, what a failed attempt saw is
kept, the score is attempts to the first clear): a different question (exploration), likely the second
paper. More games by region and engine family:

| Region | Engine family | Vanilla (easy end) | Hacks |
|---|---|---|---|
| Kanto | CFRU (have) | FireRed | **Radical Red** (have; the user's estimate: middle of the hacks) |
| Sinnoh | BDSP, Gen 8 (have) | **BDSP** (have) | Luminescent Platinum |
| Sinnoh | Gen 4 | Platinum | Renegade Platinum, Platinum Kaizo |
| Hoenn | Emerald: Gen 3 for Kaizo, expansion for Run & Bun | Emerald | Emerald Kaizo, Run & Bun (the hard end) |
| Unova | Gen 5 | Black 2 / White 2 (enemy AI source: `fuddlesworth/pokebw2`) | Blaze Black 2 / Volt White 2 Redux |

---

## 1. What a Nuzlocke is, as a problem

Normal Pokémon is resource-free: losses cost nothing. A Nuzlocke is a game of
**irreversible loss under uncertainty**, and that reshapes every layer.

Human view:
- Turn: not "best move" but "best move whose worst case I survive".
- Battle: who leads, who takes the hit, sacrifice ordering.
- Run: roster as a portfolio; box mons never risked, the ace protected for
  the Elite Four; encounters taken to hedge against death.
- Meta: knowing the game. Veterans win on prior knowledge, not reflexes.

ML view, same facts renamed:
- **Two timescales.** Hundreds of battles × tens of turns. A death at
  trainer 12 loses the run at trainer 40.
- **A run-level objective, not a per-battle one.** Maximise P(clear) of the
  run. That *is* an expected return (reward 1 for a clear, no discount); what
  fails is the myopic agent that maximises each battle's win chance: it takes
  95% lines a hundred times and always dies. (Corrected 2026-12-03, council
  review: the old wording set P(clear) against expected return.)
- **Partial observability that is stable.** Enemy sets/AI are hidden per
  battle but fixed per gauntlet. That is exploitable memory, not noise.
- **Combinatorial state.** Species × sets × levels × roster. A policy that
  beat a pool of 4 teams scored 0/20 on unseen teams.
- **Sparse terminal signal.** "Cleared" is one bit at the end. Shaping
  produced degenerate optima twice (solo-starter, catch-and-bench, HP-farm).

---

## 2. Two information regimes

**Full docs (primary target).** Enemy sets, levels, items, and the AI's
scoring rules are known. The battle is a known model with stochastic
transitions (rolls, crits, misses, secondaries). A human "line" is a policy
tree found by hand search: trunk plus a few contingencies, the rest accepted
as risk. This regime is well-posed, cleanly evaluable, and what the hardest
hacks are designed for.

**Blind (extension).** Same planner, but a *belief* over enemy sets instead
of full info. Memory persists across attempts of the same gauntlet (attempt 4
knows the ace attempt 3 died to) and resets between gauntlets. The new
question is value of information: risk a mon now to scout a set for next
attempt?

The battler is not made redundant by lines:
1. Lines branch; something must execute the off-script tail, which is
   exactly where runs die.
2. Building a line is search, and search needs a prior (which 2–3 actions
   to expand) and a value (is this position winning). The prior makes
   search affordable; search makes the policy exceed its teacher.
3. Nobody builds lines for route trainers. One battler with a compute dial:
   shallow for routes, deep for bosses.

---

## 3. Knowledge split (the general-solver constraint)

Weights memorise anything stable across episodes. A fixed gauntlet is
entirely stable, so training repeatedly on one gauntlet bakes its docs into
the parameters even when no docs are given. The current meta-policy does
this with BDSP.

| Kind | Examples | Lives in |
|---|---|---|
| Game knowledge | type chart, damage, "L30 Gyarados probably has Waterfall" | weights (fine, desired) |
| Gauntlet knowledge | this trainer's sets, this route's table, gym 3 is Trick Room | explicit belief/memory, **never weights** |

Gradient descent does not respect this line on its own. Enforce it with:
- **Distribution training.** Every episode a different gauntlet, so
  memorising sets has no value and the weights learn the method.
- **Held-out real gauntlets.** Never trained on; the only place "general"
  is measured.
- **Memorisation probe.** Reroll sets + shuffle order on a training
  gauntlet, keep levels/species pools. If performance drops to the
  unseen level, the weights were carrying gauntlet facts. Build early.

Search-based battler helps: if the planner works from an explicit belief,
weights only carry the prior and search heuristics, not the answers.

---

## 4. Architecture: four layers

Only layers 2 and 3 were designed to get learning; as of 2026-10-10 neither does (see the header).

1. **Engine as model (not learned).** Showdown computes exact damage, speed,
   rolls. A battle is deterministic given seed + choice sequence, so a
   candidate line is evaluated by replaying under N seeds and counting
   deaths. Showdown's Node sim can also serialise/restore mid-battle state
   for search from a position. Feed the agent calcs (expected damage, KO
   prob, survival prob) as features rather than making it learn them.

2. **Battler = prior + search (learned prior, search on top).**
   - Prior: the BC policy (`models/bc_v5_256.pt` on randombattle,
     `models/game_policy_best.pt` on gauntlet matchups). It matches its
     teacher; RL finetune neither collapsed nor exceeded it (F1/F2).
   - Search: expand top-k actions per turn from the prior against the
     known/believed enemy AI, evaluate by seed replay. Depth = compute dial.
   - Objective: win while minimising importance-weighted deaths.
   - Output: `P(win)`, `P(death_i)` per party mon, and the line itself.
   - Beyond-teacher signal comes from search (expert iteration) if the
     prior needs improving; not from more PPO knobs.

3. **Run layer (learned, small).** Long horizon, tiny action space. For a
   boss, party and line are co-designed, so it does not hand the battler a
   party. It proposes candidate parties, gets back win/death probabilities,
   and chooses. Also: encounters, importance weights (which mon is
   sacrificable), later move events. Keep it small so it has little
   capacity to memorise.

4. **Route lookahead (not learned).** "Does a safe line exist for the next
   boss with my roster?" is answered by simulation, not a value net. Cheap
   given 24 Showdown servers.

**Interface between 2 and 3:**

```
evaluate(party, enemy, enemy_ai, importance) -> P(win), P(death) per mon, line
```

---

## 5. Benchmarks

Primary: **trainers cleared without a death** and **P(clear)** on the
gauntlet distribution, reported separately on train and held-out gauntlets.

Secondary: battler `P(win)` vs the enemy AI on harvested gauntlet matchups
(holdout pairs). Current: BC prototype 70.0% vs SimpleHeuristics baseline
68.5% (structural 68/32 first-side advantage).

Retired as a milestone: SimpleHeuristics on gen9randombattle. It is a
Showdown ladder benchmark, not this game. Keep as a regression check only.

---

## 6. Gauntlet distribution

For a general solver the distribution is the product, not a convenience.
Hack gauntlets are designed with intent (weather cores, Trick Room, bosses
built against the route pool), so pure random generation loses what makes
them hard. Build from real seeds:

- Sources: BDSP (have: 706 trainers, ordered, encounter tables), other
  mainline trainer lists (extractable per generation), hacks with published
  docs (Radical Red, Elite Redux, Emerald Kaizo, Unbound, Inclement Emerald).
- Slice into **boss segments** (boss + preceding routes). This is what
  `SLICE_LEN=50` already does with BDSP.
- Augment from real teams: swap species within level/role, reroll sets from
  learnsets, perturb levels, shuffle segment order.
- Hold out whole games/hacks. Ten sources × 8 gyms × a few dozen
  perturbations ≈ thousands of segments, the scale where meta-RL
  generalises.
- Boundary: one mechanic set. Hacks that change stats/abilities need
  Showdown mods; later.

---

## 7. Movesets, levels, encounters (unchanged, staged)

- **Stage 0 (current):** fixed movesets from learnsets at level, player level
  = highest enemy level seen, never decreases.
- **Stage 1:** a few predefined builds per species; env or agent picks.
- **Stage 2:** discrete `MoveEvent`s tied to gauntlet milestones;
  `MOVE_SELECTION` phase, action = skip / replace slot 1–4.
- Not modelled: TM inventory, shops, money, XP curves.

Env phases: `PRE_BATTLE` (party selection → battle → permadeath),
`ENCOUNTER` (skip / catch), `MOVE_SELECTION` (later), `DONE`.
Roster ≤ 12, party ≤ 6. See `scripts/nuzlocke_env.py`.

---

## Roadmap

Keep as simple as possible. Add complexity only on concrete failure.

### 0. Done (details in NOTEBOOK.md)
- [x] Showdown + poke-env, smoke test, single-file PPO, TensorBoard
- [x] BDSP gauntlet env with real trainer order + encounters; meta-policy
      trains (~2.1 trainers cleared, forced-full-party mask fixed alignment)
- [x] Throughput: one process + one Showdown port per env, 24 envs ~130 st/s
- [x] Battler from scratch: exhausted (PPO ceiling ~14% vs heuristics @ 6M)
- [x] BC from SimpleHeuristics: 40% vs teacher (randombattle), 70% on
      gauntlet matchups; RL finetune preserves but does not exceed init
- [x] Harvest: 483k real gauntlet matchups in
      `data/teams/gauntlet_harvest/battles.jsonl`
- [x] Radical Red / CFRU trainer AI port (`ai_util/heuristics_player/`)

### 1. Battler as prior + search
- [x] Line evaluator: `ai_util/evaluate.py::evaluate` → P(win), P(death_i),
      risk via the in-process sim (`ai_util/sim_bridge.js` + `ai_util/sim.py`,
      fork + reseed). Validated vs a live server on identical pairs
      (69.5% vs 69.0%) after two fixes: server-side EV fill, duplicate-
      species team collapse. ~0.01 s/battle.
- [x] Top-k rollout search over the BC prior vs SimpleHeuristics:
      `ai_util/evaluate.py::Searcher` (k, rollouts = the compute dial).
- [x] Risk objective: importance-weighted death penalty in `Searcher.value`.
- [x] Benchmark on holdout[:100]×3: search 70.3% / 0.33 deaths per mon vs
      prior 68.3% / 0.40. Consistent direction across all runs, win gain
      within noise, death reduction clear. Go (modest).
- [x] Run-layer integration (step 2), expert iteration v1 (null, 2i),
      common random numbers (2l), learned value leaf (null twice, 2l).
- [ ] **1a. The teacher ceiling — decide.** The prior is a clone of
      SimpleHeuristics; search recovers the teacher and adds a few points,
      but nothing learned has exceeded the teacher (RL finetune, expert
      iteration, value head all null). Two paths, pick one by measurement:
      (i) one more beyond-teacher attempt with a *new* idea — 2-ply search
      over the enemy AI's actual reply (it is deterministic given the state)
      as the label source, or search labels only on decisions where search
      and prior disagree, trained at higher weight; (ii) accept the ceiling:
      the battler is "teacher + search + targeted data", and all further
      effort goes to the run layer and data. Decision criterion: if (i)
      does not beat the search line on the Edwin/rival probes and the 186
      table within one round, take (ii) and delete the EI/value-head code.
      **Measured 2026-09-18 (NOTEBOOK.md):** depth-2 search null at 6x
      compute; a scripted damage-calc bot (real damage formula, KO check,
      switch out of a lethal hit) beats the teacher and every search line
      on the rival probe (0.08 vs 0.20 deaths/mon) with no search. The
      ceiling was the teacher's rules. Decision: clone the calc bot as the
      next prior (encoder needs level + real stats), after the data fixes
      (route order done, EVs/IVs next); then (ii) for everything else.
- [x] **1b. Search width per trainer** (2026-09-16). `NuzlockeEnv(deep=(k, r))`
      / `plan_gauntlet --deep 4,16` plays breakpoints and every fight the
      fielded party's risk query flags (a loss, a death, or HP < `DEEP_HP` at
      n=8) at the deep width; routes stay at `--search`. The trigger is the
      sim, not a trainer list, so it carries no gauntlet facts. Rival probe:
      prior = teacher (0.37 vs 0.29 deaths/mon), search k3 r8 0.20, k4 r16
      0.16. 186 table, 20 eps: **178.6 cleared / 62.4 no-death / 13.4 deaths /
      40% clears** (10 eps without deep: 168.2 / 44.8 / 16.2 / 10%), 25 deep
      fights per run, +70% time. Edwin #139 is now a third of all deaths.

### 2. Run layer on the planner (plan written 2026-09-15)

Principle: build the *scripted* planner first and measure it. It is the
baseline any learned run policy must beat, it exercises the battler
interface end to end, and it needs no training run to produce a number.

- [x] **2a. Sim-backed BattleRunner.** `SimBattleRunner` in `gauntlet.py`,
      same contract; `--backend sim` default. Server path kept for now.
- [x] **2b. Death-probability query.** `SimBattleRunner.estimate` +
      `NuzlockeEnv.risk()`; 7 risk floats in the PRE_BATTLE obs.
- [x] **2c. Scripted planner** `scripts/plan_gauntlet.py`. Baseline table in
      README. **Result: the level rule, not the policy, set the old ceiling**
      (match rule: 2 trainers; cap rule: heuristic clears 95% of the slice).
- [x] **2d. Compute dial** (search on breakpoint trainers). No effect yet:
      deaths happen on routes, and the prior is OOD under the cap rule.
- [x] **2f. Progression model.** `level_rule="cap"` (player level = next
      boss's max level) is the default: hardcore-nuzlocke semantics, derived
      from the data, bosses at parity. `level_margin` kept as a knob.
- [x] **2g. OOD loop** done server-free in ~15 min: cap harvest (24k) →
      104k BC pairs → `models/game_policy_cap_best.pt`. Prior went from
      37/45% to 47.5/52% (heuristic 50.5/75%). Remaining gap is on routes
      (Hiker Daniel), not the boss. Slice extended to 51 to include Roark.
- [x] **2h. Risk-based party selection**: 2.20 vs 6.78 deaths/run, 98% vs
      85% slice clears, same battler and seeds (Finding 4 in README).
- [x] **2i. Expert iteration v1 — null.** 14k search labels + 104k teacher
      labels → no change in the gauntlet. Not pursued further for now.
- [x] **2i'. Search everywhere instead.** Cap prior + search on all 51
      trainers: 95% clears / 4.1 deaths vs 52% / 8.6 without search and
      75% / 7.0 for the heuristic. `--search-all` in plan_gauntlet,
      `search_all=True` in NuzlockeEnv. ~50 s/episode.
- [x] **2j. Planner cost**: planner runs with `risk_features=False`
      (it queries candidates directly); the obs re-queries were +50%.
- [x] **2k. Combined default measured** (20 eps): 100% clears, 2.65
      deaths/run, 0 lost battles. This is the baseline table step 2e's
      learned run layer must beat. Deaths now come from Roark (20) and
      Hiker Daniel (11) only.
- [x] **2l. Value estimate.** Common random numbers across candidates:
      67.2% vs 63.7% win, 0.35 vs 0.37 deaths/mon on the match-rule holdout
      (prior 59.2%); free, default now. Learned value head as rollout leaf:
      null twice (teacher-outcome data 22.7%, on-policy search-leaf data
      41.2% — both below the prior alone). Rollouts over the engine remain
      the value estimate. Gauntlet default with CRN: 100% / 2.40 deaths /
      36.25 no-death (was 2.65 / 33.8). Details in NOTEBOOK.md 2l.
- [x] **2m. Evolution.** Level-up evolutions from Showdown species data
      (`data/evolutions.json`, applied in `_apply_level_rule`); move table
      to L50. `--slice 186` reaches Gardenia. OOD loop rerun there
      (`game_policy_cap186.pt`). Table: 162.9 cleared / 63.5 no-death /
      12.0 deaths / 0% clears (heuristic fast 116.7 / 34.6 / 11.0). Runs end
      by roster wipe in the Eterna stretch (#139, #158–166, L19–21 vs our
      L22 route catches). Two packing defects fixed on the way (species
      display names, formes).
- [x] **2n. Roster + targeted data on the 186 slice.** Graveyard (dead mons
      free slots), encounters v2 (22 areas by level band): no gain by
      themselves (160.2 / 18.8 deaths). HP-margin party score: null.
      Targeted teacher data on the 9 deadliest teams (44k pairs) →
      `game_policy_cap186v3.pt`: **168.2 cleared / 16.2 deaths / 10% clears**;
      Edwin probe 71% → 92% with search. Next levers in HANDOFF next-steps 2.
- [x] **2e. Learned run layer vs scripted — closed 2026-10-10 without a
      run.** Under the cap rule every mon sits at the same level, encounters
      are always caught, and the decisions left are the encounter method and
      six of the box; the scripted planner *is* the run layer. The meta-policy
      trainer and the env's obs / reward are deleted. Was: retrain
      `train_nuzlocke.py` on the sim backend with the 2b features; success =
      beats the 2c table on trainers cleared without a death.
- [x] **2o. Candidate parties** (closed 2026-10-10: `beam|all` deleted). The risk query sees 0 deaths in 8 battles
      for almost every candidate, but the estimate is not the limit: adaptive
      n (`--refine 32`) and one extra swap round (`--climb`) are null on the
      20-episode table (noise floor: 2 cleared / 1.9 deaths / 15 points of
      clear rate between identical runs). What is the limit at a wall is the
      candidate *set*: at Edwin #139 an exhaustive search over every 6-of-
      roster party cuts real deaths from 2.0 to 0.76 per fight (probe,
      2026-09-16, NOTEBOOK.md), with parties three changes from the base.
      `plan_gauntlet.py --parties beam|all` widens the set only when the best
      swap is still flagged hard (beam ~10 s, all ~2 min at 12 mons). Both
      are **null on the 20-episode table** (beam 178.15 / 13.75 / 35%, all
      178.95 / 13.05 / 30%, baseline 178.6 / 13.4 / 40%): a better party at
      Edwin saves mons that die one wall later, because the box holds no
      answer to the next wall. Deaths are conserved across walls until the
      box does — which is the env's box cap and encounter data (2¾), not
      the candidate search. Default stays `swap`; delete `beam|all` in the
      deletion pass unless the lifted box changes the picture. At Fisher Juan
      #169 (Gyarados) the roster is thin and every search agrees: that wall
      is the battler's (see 1a). Under the cap rule every roster mon sits at
      the same level, so "top-6-by-level" is catch order; the candidate
      search does the choosing. Lead order (packed order = party order) is a
      free variable the planner never sets; probe pending.
- [x] **2p. Roster cap and obs layout** (moot 2026-10-10: the obs is gone; the box is `Rules.box`). MAX_ROSTER=12 exists only because
      the meta-policy obs is fixed-size; the graveyard hides it now but a
      real box is unbounded. When 2e rebuilds the obs, make the roster a
      set (per-mon features + attention or a pooled summary) and drop the
      12-slot action indexing.
- [x] **2q. Owed measurements** (2026-09-16). 51-slice default with evolution
      and encounters v2, 20 eps: 51.0 / 36.75 / 3.75 deaths / 100% (was 2.40;
      Roark 33 deaths in 20 runs, two fewer pre-Roark catches). 186 table at
      20 eps: `results/plan_cap186v3_deep20.log` (NOTEBOOK.md).

Not in step 2: move events, builds, new gauntlets. Metric stays
"trainers cleared without a death"; report on the training slice only
until step 3 adds held-out gauntlets.

### 2½. Deletion pass (do before step 3; CLAUDE.md says prefer deleting code)
- [x] (2026-10-10) Off-path code, about a third of the Python: `ai_util/battler_env.py`,
      `ai_util/self_play.py`, `ai_util/train_battler.py`, `ai_util/battler_eval.py`,
      `scripts/train.py`, `scripts/battle_env.py` (keep `SPECIES` if the
      vocab still needs it), `scripts/ppo.py` if 2e does not reuse it, the
      server-backed `BattleRunner` and `collect_worker` (server) paths,
      `collect_game.py baseline`, `diff_sets.py`. Each was a stage that is
      done; the notebook keeps the results.
- [x] Null-result paths, per 1a (2026-09-23): `Searcher.horizon`/`depth`/
      `leaf_record`, `prior_value`, `collect_game collect_search` (expert
      iteration) and `order_bylevel.json` are gone (−150 lines). Left with
      the BC pipeline: `pretrain_bc --value-only/--value-coef`, the `value`
      column, `temp/diag_value.py`.
- [x] Housekeeping (2026-10-10): `NOTEBOOK.md` with headings per entry,
      `results/` for the logs the notebook cites, `temp/` / `checkpoints/` /
      `runs/` / `test.py` gone, harvests untracked. (`load_game` is cached;
      the "re-read per call" note was stale.) `no_AI_code_here`: HUMAN_TODO 6.

### 2¾. Environment upgrade (plan written 2026-09-16; do before step 3)

The env is the one piece every approach reuses, so it gets the next effort.
Target shape: **one game folder + one rules object + one state machine**,
readable by someone who knows Pokémon, and no bigger than today's
`gauntlet.py` + `nuzlocke_env.py` (~750 lines). Budget: net ≤ +200 lines,
paid for by the deletion pass (2½) first. Not in scope: XP curves and
money (the cap rule stays), shops, TMs/tutors, held items, in-battle AI.

- [x] **E1. Game folder** (2026-09-16; `learnsets.json` holds full
      level-up lists, the last-four rule is derived at load and was checked
      equal to the old table on all 3300 cells; acceptance table
      `results/plan_cap186v3_deep20_e3e.log` = base2 inside noise). `data/bdsp/` holds everything the env knows
      about the game: `trainers.json` (route order, parties with levels,
      moves, abilities, items), `encounters.json` (areas in route order:
      gate, species/level/weight table), `learnsets.json` (all level-up
      moves per species, not the last four), `evolutions.json` (species →
      [to, method, arg] for level / item / friendship / trade),
      `species.json` (types, ability slots, base stats; from the Showdown
      dex by one build script). `gauntlet.load_game("bdsp")` returns them
      and nothing else in code names BDSP. Acceptance: the 20-episode table
      reproduces, and a second folder loads with zero code changes (3a's
      real-source import lands here).
- [x] **E2. Rules object** (2026-09-16: `nuzlocke_env.Rules`, frozen
      dataclass, `NuzlockeEnv(rules=)`, `plan_gauntlet.rules(args)`, printed
      in every table header; replaced the loose level/box/dupes/moveset
      parameters and the `MOVESET_RULE` global in the env path). Was: a ~25-line dataclass a nuzlocker recognises:
      `level_rule` (cap | match), `level_margin`, `box` (None = unbounded),
      `dupes_clause`, `first_encounter_only`, `moveset` (last4 | best4),
      `wipe_ends_run`. Printed in every table header so each notebook entry
      states its rules. Falls out of E1–E4; do not write it first.
- [ ] **E3. Known defects, each a few lines and a test** (a, b, d done
      2026-09-16, `tests/test_nuzlocke_env.py`): (a) [x] hand-made ability
      table deleted — "first ability slot" is the rule, and the validator
      already applies it (41/41 equal); (b) [x] every area whose gate has
      arrived queues an offer (`env.pending`), answered one at a time,
      instead of the later overwriting the earlier; offers with no box room
      land in `env.dropped` and `--verbose` prints them; (c) [x] the box is
      unbounded by default (`--roster 30` ≥ starter + 21 areas; table
      2026-09-16: 180.15 / 58.0 / 16.35 / 45%, inside noise on cleared and
      clear rate; deaths per run is not comparable across box sizes because
      half the runs now wipe all 22 mons instead of 12);
      (d) [x] dupes clause on by default (`--no-dupes` to compare): an
      area's table is rerolled among families never owned, alive or dead.
      (e) [x] **ability slots** (raised and done 2026-09-16): a wild catch
      rolls slot 0 or 1 (Shinx: Rivalry / Intimidate; Geodude: Rock Head /
      Sturdy; Machop: Guts / No Guard), starters get slot 0, and evolution
      keeps the *slot*, not the name (Starly Keen Eye → Staravia
      Intimidate). `gauntlet.roll_ability` / `evolved_ability` over
      `data/species.json` (`gauntlet.py --build-species`: name, types,
      ability slots, base stats for 275 species — E1's species file, built
      early). Changes the catch distribution; not in the base2 table, so
      measured 2026-09-16 with E1: 184.0 / 49.0 / 15.5 / 60% = base2 inside
      noise (neutral).
      Dupes-clause table (12-box): 176.25 / 61.5 / 14.0 / 25%, edge of noise
      in the wrong direction; kept as the standard rule. **New baseline
      with both defaults (base2): 183.15 / 60.95 / 16.25 / 60%** — cleared
      +4.5 and clear rate +20 points over the 12-box config, outside the
      noise floor; `results/plan_cap186v3_deep20_base2.log`.
- [x] **E4. Movesets: `best4`** (2026-09-16). Rule + OOD loop (harvest
      → 153k pairs → `game_policy_best4.pt`) → **185.95 cleared / 101.8
      no-death / 6.30 deaths / 95% clears** vs base2 183.15 / 60.95 / 16.25
      / 60%: the largest gain in the project, all of it from the env. Self-KO
      moves excluded after a first table handed Geodude Selfdestruct. best4
      is the default rule. Was: the largest expected gain at parity. Pool =
      every level-up move at or below the mon's level; keep the strongest
      STAB move, the strongest move of another type, the next strongest
      move, and one status move from a short list (recovery, sleep,
      paralysis, stat drops). Deterministic, ~30 lines, needs move type /
      power / category from the dex (`moves.json`, same build script).
      Meditite@22 then attacks. A moveset change is a progression change:
      regenerate the harvest and retrain the prior (~15 min + collect),
      then the table.
- [x] **E5. Readable state** (2026-09-16): `env.tracker()` (party, box,
      graveyard with level, ability, moves, dropped offers) printed at the
      end of every `--verbose` episode, which also traces offers / catches /
      drops and the party per trainer. The scratch replay script is gone.
- [x] **E6. Variable-roster obs/action (2p).** Moot: 2e is closed and the obs is deleted (2026-10-10).
- [x] **E7. TM movesets (decided 2026-09-19; (a)–(c) built 2026-09-23:
      `scripts/build_tms.py` → `data/bdsp/tms.json`, 92 TMs gated on the
      route order from fixed sources only; default on, `--no-tms`; best4 v2
      scores power x accuracy x STAB x category fit with a no-slot list,
      since raw power over the TM pool picked Hyper Beam for everyone).
      Table: 404.6 / 358.6 / 5.2 / 70% clears vs 404.2 / 337.4 / 6.2 / 20%
      without — the first lever that moves Cynthia (2 losses in 10, was 8).
      (d) measured 2026-09-26, negative: `plan_gauntlet.py --moves sim`
      re-picks each party mon's set at hard fights by the risk query, one
      slot swap at a time — 20% clears with the League opener, 40% without
      it (TM line 70%; Cynthia 8 / 6 losses vs 2). The fast brain values
      moves for its own play, not for search over it (NOTEBOOK.md);
      off by default. (e) is moot until the scoring brain changes.** `best4` over
      level-up moves is the stopgap. **Decision: TMs are reusable** (as in
      every game after BDSP; BDSP's single-use TMs would make this a budget
      problem for no research value). Plan: (a) TM / HM list with the
      location where the game hands each out (Bulbapedia, same scrape as the
      trainer and catch tables) → a gate per TM on the route order, like the
      rods and Surf; (b) the move pool for a mon = level-up moves ∪ TMs
      obtained so far that the species can learn (Showdown's learnsets carry
      TM compatibility); (c) the rule stays `best4` over the widened pool
      first — one table tells how much Ice Beam / Earthquake / Toxic buy at
      Cynthia (the probe: calc bot 2.7% from full HP at parity with level-up
      moves) — then (d) choose the four by the sim (risk query against the
      next fights / the League block), then (e) a `MOVE_SELECTION` decision
      for the run layer. Tutors and egg moves stay out. Every version is a
      progression change (harvest → table; the calc bot needs no retraining).
- [x] **E8. Party building for the League from the whole box (2026-09-19;
      built 2026-09-23: `--league K`, every 6-subset of a K-mon shortlist on
      the block, top 8 re-scored at n=32; `estimate_block` scores progress
      through the block since every party wipes under the fast brain; table
      in NOTEBOOK.md 2026-09-23: **null**, 404.0 / 325.6 / 6.4 / 10% vs
      swap 403.8 / 368.0 / 5.9 / 20%; default off). Three env defects found on the way
      (dupes clause one step deep, offers rolled before the previous answer,
      League party rebuilt by value equality → 7-mon parties → crashes),
      fixed with tests: every League table before 2026-09-23 is on a box
      full of Crobats.
      The block estimate exists (`estimate_block`, one party through all
      five fights); the candidate set is still top-6-by-level + single swaps
      and carries filler (Unown, Girafarig, Bibarel among the top deaths at
      Cynthia). Score a wider set at the block opener — beam or all
      6-subsets of a shortlist by type coverage against her six — with more
      samples than n=8. Half a day, no new data. Do before E7 so E7's table
      is not confounded by selection.
- [x] **E9. Held items (2026-09-26; `scripts/build_items.py` → `data/bdsp/items.json`,
      40 items from Serebii's BDSP list, fixed pre-League sources only, no
      consumables; `gauntlet.assign_items` greedy by a multiplier model at every
      fielding; `Rules.items`, `--no-items`). Table 404.8 / 402.8 / 4.3 / 80%
      vs 404.6 / 358.6 / 5.2 / 70%: one pre-League death in ten runs, the E4
      halved, Cynthia flat (NOTEBOOK.md). Default on; the benchmark now.**
      Was: Leftovers, Choice items, Focus Sash: data (where obtainable) + an
      assignment rule. Smaller lever pre-League. In-battle items stay out
      (hardcore rule).

Order: E3 (an afternoon, one table) → E1 (a day, behaviour-preserving) →
E4 (one OOD loop + table) → E5 alongside → E2 last. The `--roster 30`
table (2026-09-16, pending) is E3c's measurement.

### 3. Distribution and generality
- [ ] **3z. Identity in the battler obs (revisit when gauntlets are generated,
      2026-09-18).** The encoder has types, base stats and move terms only —
      exactly the teacher's inputs, so species / move / ability identity buys
      nothing while the prior is a clone. Once gauntlets are sampled from a
      distribution (3b+) and the label side uses hidden info (calc bot with
      a threat model, or anything beyond the teacher), add learned
      embeddings (8–16 dims per species and move slot), not one-hots: 275
      species x 12 slots one-hot memorizes the harvest at this data scale.
- [ ] **3a. Real BDSP data first.** **Route order done 2026-09-18:**
      `scripts/build_order.py` builds `order.json` (405 trainers in story
      order from Bulbapedia's BDSP tables, `location` + `mandatory`) and the
      encounter gates; the level-sorted file is `order_bylevel.json` until
      the harvest is regenerated. **Same day:** trainer EVs/IVs/natures in
      the packed teams, encounter tables for the whole game (Bulbapedia
      Generation VIII catch tables, walking only), evolution methods with
      progression gates (friendship = catch level + 10, stones after Eterna,
      trade never); water / fishing / surf / gift encounters as per-method
      alternatives; the rival fought once per battle. **Still missing, with
      a verdict each (2026-09-18):** (a) *League healing* — E4 + Champion
      are five fights on one heal; model as a "no heal between" flag on the
      order entries (do, cheap, changes the League table); (b) *BDSP mod* —
      battles run on gen 8 mechanics with gen 4 learnsets; Showdown ships
      `gen8bdsp` (learnsets, moves, items, dex): switch the format and the
      learnset source (do, one harvest); (c) *trade evolutions* — never;
      revisit as a rules flag if a table shows the box starved of Gengar /
      Alakazam / Machamp lines; (d) *TMs / tutors* — E7; (e) *player IVs /
      natures / EVs* — flat 31 / neutral / 85, calibrate with the level
      rule; (f) *held items, in-battle items* — none for the player, keep;
      (g) *double battles as two singles* — keep until the sim supports
      doubles; (h) *opponent AI* — SimpleHeuristics; the calc bot as enemy
      AI for gym leaders / E4 is a one-line tier (do after the calc-bot
      teacher); (i) *route-trainer mandatory flags* — unknown from the
      tables, keep all fought; (j) *version exclusives* — BD column;
      (k) *Eevee branch and encounter method* — planner rules now (final
      BST), run-layer decisions later; (l) *friendship = catch + 10* —
      uncalibrated; (m) *money, Poké Balls, egg moves* — out of scope.
      Was:
      `bdsp_gauntlet_order.json` is sorted by trainer level, not by route,
      so "before trainer N" gates are level-band approximations; the
      encounter tables are recollection, version exclusives omitted;
      friendship/item/trade evolutions are not modelled (Budew, Buneary,
      Chingling, Roselia never evolve); formes only partly resolved. Find a
      real source (route order, encounter tables with rates and levels,
      evolution methods) and load it — a scripted import, not hand edits.
      Known forme gap past the 186 slice: the trainer file's 'heatrotom' /
      'mowrotom' / 'washrotom' are Showdown's 'rotomheat' etc.;
      `species_name` does not resolve them (`--build-species` reports 3
      unknown). Fix when the slice reaches them.
      Added 2026-09-16 from a roster dump at the Gyarados wall (README →
      Status): **(i) abilities:** the hand-made `abilities` table in
      `encounters.json` equals the dex's first ability slot for all 41
      species, and the validator fills evolved forms with their first slot
      too, so the rule is "first ability slot" everywhere — delete the
      table (E3a). **(ii) Movesets are the last four level-up moves
      at the cap level, nothing else** — Meditite@22 has no attack (Detect,
      Hidden Power, Mind Reader, Feint), Cherubi/Budew one weak Grass move;
      this is stage 0 of section 7 and is now a visible part of why fights
      at parity cost mons. Decide stage 1 (a few builds per species) before
      spending more on the battler. **(iii) The 12-slot box drops
      encounters silently** once full (seed 300 was 12/12 at Edwin); and
      when two routes unlock at one trainer the later offer overwrites the
      earlier (never fires on the current order file). Both go away with 2p.
- [ ] Second source game or hack; segment slicing; augmentation from seeds.
- [ ] Held-out eval; memorisation probe. Report train vs held-out always.

### 4. Blind regime
- [ ] Belief over enemy sets (prior from species × level, collapses on
      reveal); cross-attempt memory, reset per gauntlet.
- [ ] Value-of-information behaviour: does it scout?
- [ ] Idea (only if we go ML again; added 2026-11-04): learn to *predict the
      unknowns from opponent play* — held item, ability, unrevealed moves,
      and what the enemy does next (switch vs stay, which move) — from the
      observed behaviour so far (switch timing, move choice, lead, what it
      does into our type). Fits as a learned likelihood on top of the
      explicit belief above, trained on enemy-AI logs; trainer-specific
      facts still go in explicit memory, not weights. Calibrate against the
      explicit belief first (see "Explicit before learned").

### 5. Later
- [ ] Move events / builds (stage 1–2 above; see 2¾ → E7, reusable TMs)
- [ ] Showdown mods approximating specific hacks
- [ ] Opponent AI tiers by trainer class (random < gym < E4/champion)

---

## Hard-won lessons (attempts 1–3, do not relearn)

- **Scope bloat kills.** Attempts 1–2 died of validation suites, curricula,
  Ray + MLflow. This repo: ~3.9k lines after the 2026-10-10 clean-up (7.2k before).
- **Entropy management is the #1 from-scratch issue.** ent_coef 0.05 pinned
  entropy at 1.2; 0.01 let it sharpen. Neither reached the teacher.
- **Reward horizon.** gamma 0.95 × 40-turn episodes made the +30 win worth
  ~3.9 at turn 1 while HP shaping paid ±1/turn → agent farmed shaping.
- **"Obs deficit" was undertraining.** Three named-feature hypotheses
  falsified; 8→48 BC epochs took val CE 1.21→0.59. Converge before
  blaming the observation.
- **Imitation ceiling is real.** More data (91k→274k) and more capacity
  (256→512) did not move val CE. Beyond-teacher needs search/self-play.
- **Explicit before learned.** The threat/counter piece was meant to be a
  model and became a readable hits-to-KO matrix (`ai_util/matchup.py`); it
  beat Misty 30/30 and its errors were found by reading cells. A learned
  version is allowed only once the explicit one is calibrated (duel data,
  TODO.md B1) so "better" can be told from "different" (NOTEBOOK 2026-10-11
  "Full circle").
- **RL finetune from BC oscillates around init.** Fresh value head knocks
  the policy off its init before the critic catches up.
- **Check metric polarity.** `_win_rate` returned losses; "MaxBP beats
  heuristics 88%" was inverted. SimpleHeuristics beats MaxBP 88–12.
- **Env facts.** 68/32 first-side advantage on gauntlet matchups; some
  low-level pairs cannot damage each other (need a turn cap); Team Preview
  hangs persistent-player challenges; therian formes mangle through
  poke-env team parsing.
- **Throughput.** Python-CPU-bound opponents need one process per env.
  Sync-per-step threads cap ~40 st/s.
- PPO values that worked: grad_clip 5.0, vf_clip 5.0, watch
  `TransformerEncoderLayer` float masks for NaN.
