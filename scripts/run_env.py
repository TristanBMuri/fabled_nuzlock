"""The run-level environment, the same for every game: a Nuzlocke run as reset / step over its fights.

    run = RunEnv(game, "rr")        # game: rr_run.RRGame(...) or nuzlocke_env.BdspGame(env)
    run.reset(seed)                 # the starter; the first encounters arrive
    while not run.done:
        if run.offer:               # an encounter with a choice (BDSP: one pick per method)
            run.step(k)             # 0 = skip, k = catch alternative k
        else:
            run.step(team)          # a team from run.box for run.fight (None: the game's own chooser);
                                    # the fainted die, a loss ends the run, the next encounters arrive
    run.row()                       # seed, starter, cleared, of, deaths, cleared_no_death, last, fights

What a game object provides: start(seed) -> starter, offer() -> the pending alternatives or None,
catch(k), box() -> the living box, fight() -> (index, name) of the next fight or None at the end,
play(team) -> the rows of the fights it played (a row without "won" is a fight skipped for lack of
data), cleared() -> the run's progress, of = the number of fights. Everything else in this file
is the bookkeeping both games share: the fight log, the dead, the first death, the result row.
"""

import time


class RunEnv:
    def __init__(self, game, name: str):
        self.game, self.name = game, name

    def reset(self, seed: int | None = None) -> None:
        """A new run from `seed`; None continues the game's current run (a restored League opener,
        scripts/league_test.py)."""
        self.seed, self.log, self.dead, self.no_death, self.t0 = seed, [], [], None, time.time()
        self.starter = self.game.start(seed) if seed is not None else None
        self.done = self.game.fight() is None

    @property
    def offer(self):
        return self.game.offer()

    @property
    def pending(self) -> str:
        """The decision the next step() answers: "catch" (an offer), "loadout" (the six are fixed, the
        action is their items; only a game that splits the fight, rr_run.RRGame(agent=...)), else "team"."""
        return "catch" if self.game.offer() else "loadout" if getattr(self.game, "team", None) else "team"

    @property
    def box(self) -> list:
        return self.game.box()

    @property
    def fight(self) -> tuple | None:
        return self.game.fight()

    def step(self, action=None) -> list[dict]:
        """Answer the pending offer (action = 0 or the alternative), or play the next fight with
        `action` as the team. Returns the fight rows logged (none for an offer)."""
        if self.game.offer():
            self.game.catch(action)
            return []
        before = self.game.cleared()
        rows = self.game.play(action)
        for r in rows:
            if "won" in r:
                r["s"] = round(time.time() - self.t0)
                self.dead += r["died"]
                if r["died"] and self.no_death is None:
                    self.no_death = before  # cleared before the first fight that cost a mon
            self.log.append(r)
        self.done = self.game.fight() is None
        return rows

    def row(self) -> dict:
        cleared = self.game.cleared()
        return {"game": self.name, "seed": self.seed, "starter": self.starter, "cleared": cleared, "of": self.game.of,
                "cleared_no_death": cleared if self.no_death is None else self.no_death,
                "last": self.log[-1] if self.log else None, "deaths": self.dead,
                "minutes": round((time.time() - self.t0) / 60, 1), "fights": self.log}
