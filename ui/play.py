"""Play a Radical Red run yourself, on the run interface the agent gets (NOTEBOOK 2026-12-04).

    uv run python ui/play.py            # http://localhost:8767 (ports 8000-8007 are the old project's)

One run at a time, in memory. Every step is one decision (rr_run.RRGame(agent=("catch", "loadout"))):
take or pass a Raid Den, pick the six, give them items; "script" answers a step the way the scripted
run would, so answering everything with it replays the baseline run of that seed
(results/rr_runs_base.jsonl, shown next to yours). Battle seeds are per fight, so the same six in the
same fight get the same battle. A finished run is appended to results/human_runs.jsonl.
GET /view -> the state (scripts/rr_state.py) and what is pending; POST /new {seed}; POST /step {action};
POST /predict {team} -> the linear value model's win chance, death chance per member and remaining fights
for that six (fitted on logs/rr_round0.jsonl.gz at the first call, about 10 s). GET /runs and
/run?file=&seed= serve the stored runs of results/ for the read-only viewer at the bottom of the page.
"""

import http.server
import json
import sys
import urllib.parse
from pathlib import Path

UI = Path(__file__).resolve().parent
ROOT = UI.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import rr_data  # noqa: E402
import rr_run as rr  # noqa: E402
import rr_state  # noqa: E402
from run_env import RunEnv  # noqa: E402

RUN: dict = {}
MODEL: dict = {}  # the linear value model, fitted on round zero at the first /predict (rl/run_value.py)


def predict(team: list) -> dict:
    """The model's view of a six before the next fight: win chance, death chance per member, fights the run still clears."""
    import torch
    sys.path.insert(0, str(ROOT / "rl"))
    import run_value as rv
    if not MODEL:
        import gzip
        rows = [json.loads(x) for x in gzip.open(ROOT / "logs" / "rr_round0.jsonl.gz", "rt")]
        torch.manual_seed(0)
        X, net = rv.tensors(rows), rv.Net(0)
        opt = torch.optim.Adam(net.parameters(), lr=0.01, weight_decay=1e-4)
        for _ in range(3000):
            opt.zero_grad()
            rv.loss(net, *X[:6]).backward()
            opt.step()
        MODEL.update(net=net, mu=X[6], sd=X[7])
    rec = rr_data.record(RUN["env"].game, tuple(team), tuple(team), RUN["state"])
    T = rv.tensors([{**rec, "died": [False] * len(team), "left": 0, "won": True}], MODEL["mu"], MODEL["sd"])
    with torch.no_grad():
        v, w, d = MODEL["net"](T[0], T[1])
    return {"left": round(v.item() * 10, 1), "win": round(torch.sigmoid(w).item(), 2), "die": [round(x, 2) for x in torch.sigmoid(d)[0, :len(team)].tolist()]}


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
    out["state"] = RUN["state"] = rr_state.state(g)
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
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if self.path.startswith("/view"):
            self.reply(json.dumps(view()).encode())
        elif self.path.startswith("/runs"):  # the stored run files and their seeds
            files = {p.name: [json.loads(x)["seed"] for x in p.read_text().splitlines()] for p in sorted((ROOT / "results").glob("*runs*.jsonl"))}
            self.reply(json.dumps(files).encode())
        elif self.path.startswith("/run?"):  # one stored run (a file of results/, by seed)
            path = ROOT / "results" / Path(q["file"][0]).name
            rows = [json.loads(x) for x in path.read_text().splitlines()]
            self.reply(json.dumps(next((r for r in rows if str(r["seed"]) == q["seed"][0]), {})).encode())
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
            elif self.path == "/predict":
                return self.reply(json.dumps(predict(body["team"])).encode())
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
