"""Play a Radical Red run yourself, on the run interface the agent gets (NOTEBOOK 2026-12-04).

    uv run python ui/play.py            # http://localhost:8767 (ports 8000-8007 are the old project's)

One run at a time, in memory. Every step is one decision (rr_run.RRGame(agent=("catch", "loadout"))):
take or pass a Raid Den, pick the six, give them items; "script" answers a step the way the scripted
run would, so answering everything with it replays the baseline run of that seed
(results/rr_runs_base.jsonl, shown next to yours). Battle seeds are per fight, so the same six in the
same fight get the same battle. A finished run is appended to results/human_runs.jsonl.
GET /view -> the state (scripts/rr_state.py) and what is pending; POST /new {seed}; POST /step {action}.
"""

import http.server
import json
import sys
from pathlib import Path

UI = Path(__file__).resolve().parent
ROOT = UI.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import rr_run as rr  # noqa: E402
import rr_state  # noqa: E402
from run_env import RunEnv  # noqa: E402

RUN: dict = {}


def script_run(seed: int) -> dict | None:
    path = ROOT / "results" / "rr_runs_base.jsonl"
    rows = [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []
    return next((r for r in rows if r["seed"] == seed), None)


def view() -> dict:
    env = RUN.get("env")
    if env is None:
        return {"none": True}
    g = env.game
    out = {"seed": env.seed, "starter": env.starter, "done": env.done, "cleared": g.cleared(), "of": g.of, "dead": env.dead,
           "log": env.log, "script": RUN["script"], "pending": None if env.done else env.pending}
    if env.done:
        return out
    out["state"] = rr_state.state(g)
    RUN["cands"] = out["state"]["ahead"][0]["mons"] if out["state"]["ahead"] else {}
    if out["pending"] == "catch":
        out["offer"] = g.offer()
    elif out["pending"] == "loadout":
        out["team"], out["auto_items"] = g.team, g.auto_items
    else:  # the six the script would play (not shown until asked for on the page)
        out["script_team"] = rr.fight(env.seed, g.chooser, g.fights[g.i], g.box(), None, play=False).get("keys")
    return out


def step(action) -> None:
    env = RUN["env"]
    if env.pending == "team" and action is not None:  # a legal six: candidates of this fight, one per caught mon, one stone
        base, box = [k.split(">")[0].split("~")[0] for k in action], env.box
        if not 1 <= len(action) <= 6 or any(k not in RUN["cands"] for k in action) or any(base.count(b) > box.count(b) for b in base) \
                or sum("mega" in RUN["cands"][k]["mon"] for k in action) > 1:
            raise ValueError("not a legal team: up to six candidates, one per caught mon, one mega stone")
        action = tuple(action)
    env.step(action)
    if env.done:
        with open(ROOT / "results" / "human_runs.jsonl", "a") as f:
            f.write(json.dumps(env.row()) + "\n")


class Handler(http.server.BaseHTTPRequestHandler):
    def reply(self, body: bytes, kind: str = "application/json", code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.startswith("/view"):
            self.reply(json.dumps(view()).encode())
        else:
            self.reply((UI / "play.html").read_bytes(), "text/html; charset=utf-8")

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        try:
            if self.path == "/new":
                seed = int(body["seed"])
                env = RunEnv(rr.RRGame("cover", agent=("catch", "loadout")), "rr-human")
                env.reset(seed)
                RUN.update(env=env, script=script_run(seed))
            elif self.path == "/step":
                step(body.get("action"))
            self.reply(json.dumps(view()).encode())
        except (ValueError, KeyError, TypeError) as e:  # an illegal team or item: the step did not happen
            self.reply(json.dumps({"error": f"{type(e).__name__}: {e}"}).encode(), code=400)

    def log_message(self, *a) -> None:
        pass


if __name__ == "__main__":
    print("http://localhost:8767")
    http.server.HTTPServer(("127.0.0.1", 8767), Handler).serve_forever()
