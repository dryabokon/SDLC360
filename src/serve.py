"""Local web app: pick a project (GitHub URL or local git folder), scan it, browse runs. Stdlib only, binds to localhost."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import string
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import agent_usage, calibration, handoff, hosting, profiles
from .acceptance import criteria, method_for, reference_cards
from .dimensions import DIMENSIONS
from .hosting import is_remote
from .render import render_app
from .repo import branches, check_target, default_ref, resolve_target, run_git
from .runner import DEFAULT_CACHE, DEFAULT_RUNS, PROJECT_ROOT, RUN_ID_RE, list_projects, run_scan
from .scanner import finalize

log = logging.getLogger("sdlc360")
TELEMETRY = PROJECT_ROOT / ".cache" / "telemetry"  # OTLP/JSON from Claude Code (OTEL_EXPORTER_OTLP_ENDPOINT=this server)
JOBS: dict[str, dict] = {}
SCAN_LOCK = threading.Lock()  # one scan at a time: shared clone cache + CPU bound


def _start_job(target: str, history: int, runs_dir: Path, cache_dir: Path, profile: str | None = None, ref: str | None = None) -> str:
    jid = uuid.uuid4().hex[:12]
    job: dict = {"id": jid, "target": target, "history": history, "profile": profile, "status": "queued", "messages": []}
    job.update(run_id=None, error=None)
    JOBS[jid] = job

    def work() -> None:
        with SCAN_LOCK:
            job["status"] = "running"
            try:
                rd = run_scan(
                    target,
                    ref=ref,
                    history_points=history,
                    refresh=True,
                    profile=profile,
                    runs_dir=runs_dir,
                    cache_dir=cache_dir,
                    progress=lambda m: job["messages"].append(m),
                )
                job["run_id"], job["status"] = rd.name, "done"
            except Exception as e:
                log.exception("scan failed")
                job["error"], job["status"] = str(e), "error"

    threading.Thread(target=work, daemon=True).start()
    return jid


def _start_calibration(runs_dir: Path, cache_dir: Path, latest: bool = False) -> str:
    """One job for the whole reference set; the app shows the state of each repository."""
    repos = calibration.reference_set()
    jid = uuid.uuid4().hex[:12]
    job: dict = {"id": jid, "kind": "calibration", "status": "queued", "messages": [], "run_id": None, "error": None}
    job["repos"] = [{"target": r["target"], "status": "queued", "message": ""} for r in repos]
    JOBS[jid] = job

    def step(i: int, status: str, msg: str) -> None:
        job["repos"][i].update(status=status, message=msg)

    def work() -> None:
        with SCAN_LOCK:
            job["status"] = "running"
            try:
                path = calibration.run_calibration(repos, latest=latest, runs_dir=runs_dir, cache_dir=cache_dir, progress=step)
                job["run_id"], job["status"] = path.stem, "done"
            except Exception as e:
                log.exception("calibration failed")
                job["error"], job["status"] = str(e), "error"

    threading.Thread(target=work, daemon=True).start()
    return jid


def _busy() -> bool:
    return any(j["status"] in ("queued", "running") for j in JOBS.values())


HIDDEN_DIRS = {"node_modules", "__pycache__", ".venv", "venv", "$recycle.bin", "system volume information", ".git"}


def browse(path: str | None, runs_dir: Path) -> dict:
    """Read-only folder listing for the local-folder picker: names only, git repos flagged."""

    def entry(p: Path) -> dict:
        return {"name": p.name or str(p), "path": str(p), "git": (p / ".git").exists()}

    if not path:
        roots = [entry(Path.home())]
        if os.name == "nt":
            roots += [{"name": f"{d}:", "path": f"{d}:\\", "git": False} for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
        else:
            roots.append({"name": "/", "path": "/", "git": False})
        recent = []
        for proj in list_projects(runs_dir):
            src = Path(proj["source"])
            if not is_remote(proj["source"]) and src.parent.is_dir() and str(src.parent) not in recent:
                recent.append(str(src.parent))
        return {"path": None, "parent": None, "git": False, "dirs": roots, "recent": [entry(Path(r)) for r in recent[:6]]}
    p = Path(path).expanduser()
    if not p.is_dir():
        raise ValueError(f"Not a folder: {path}")
    p = p.resolve()
    dirs = []
    try:
        for child in sorted(p.iterdir(), key=lambda c: c.name.lower()):
            try:
                if child.is_dir() and not child.name.startswith(".") and child.name.lower() not in HIDDEN_DIRS:
                    dirs.append(entry(child))
            except OSError:
                continue
            if len(dirs) >= 500:
                break
    except PermissionError as e:
        raise ValueError(f"No permission to read {p}") from e
    parent = str(p.parent) if p.parent != p else ""
    return {"path": str(p), "parent": parent, "git": (p / ".git").exists(), "dirs": dirs}


def catalog() -> dict:
    """The Criteria page: the one checklist, its criticality and its thresholds."""
    params = profiles.defaults()
    out = profiles.catalog_for_ui()
    out["names"] = {d.id: d.name for d in DIMENSIONS}
    out["descriptions"] = {d.id: d.description for d in DIMENSIONS}
    out["accepted"] = {cid: c.get("accepted", "") for cid, c in criteria().items()}  # with {key} placeholders: the app puts inputs there
    out["methods"] = {c["id"]: method_for(c["id"], params.get(c["id"])) for its in out["aspects"].values() for c in its}
    out["references"] = reference_cards({b["source"] for m in out["methods"].values() for b in m["basis"]})
    return out


LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}


def local_request(host: str | None, origin: str | None) -> bool:
    """Guard against DNS rebinding (foreign Host) and cross-site requests (foreign Origin) to this local-only server."""
    hostname = (host or "").rsplit(":", 1)[0].lower() if not (host or "").startswith("[") else (host or "").split("]")[0] + "]"
    if hostname not in LOCAL_HOSTS:
        return False
    if origin:
        o = urlparse(origin)
        return (o.hostname or "") in {"127.0.0.1", "localhost", "::1"}
    return True


# Hosted (hosting.cloud()): what reads or stops this machine is not served.
LOCAL_ONLY = {"/api/fs", "/api/branches", "/api/shutdown", "/v1/metrics", "/v1/logs", "/v1/traces"}
MAX_BODY = 64 << 20  # the numbers of a few thousand sessions fit in a few MB
IAP_USER = "X-Goog-Authenticated-User-Email"  # set by Identity-Aware Proxy on every request it lets through


def hosted_request(host: str | None, origin: str | None, user: str | None) -> bool:
    """Behind IAP: a signed-in user, and no cross-site requests (a foreign Origin) on top of IAP's own cookie check."""
    if not user:
        return False
    return not origin or (urlparse(origin).netloc or "").lower() == (host or "").lower()


def make_handler(runs_dir: Path, cache_dir: Path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # route to logging, quieter
            log.debug("%s - %s", self.address_string(), fmt % args)

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _drain(self) -> None:
            """Read a refused request's body (up to 1 MB): closing with unread data resets the connection on some systems."""
            with contextlib.suppress(ValueError, OSError):
                self.rfile.read(min(int(self.headers.get("Content-Length", 0) or 0), 1 << 20))

        def _guard(self) -> bool:
            if hosting.cloud():
                if urlparse(self.path).path.rstrip("/") in LOCAL_ONLY:
                    self._drain()
                    self._json({"error": "not found"}, 404)
                    return False
                if hosted_request(self.headers.get("Host"), self.headers.get("Origin"), self.headers.get(IAP_USER)):
                    return True
                self._drain()
                self._json({"error": "forbidden: sign in through the Identity-Aware Proxy"}, 403)
                return False
            if local_request(self.headers.get("Host"), self.headers.get("Origin")):
                return True
            self._json({"error": "forbidden: local requests only"}, 403)
            return False

        def do_GET(self) -> None:
            if not self._guard():
                return
            path = urlparse(self.path).path.rstrip("/") or "/"
            if path == "/":
                return self._send(200, render_app().encode("utf-8"), "text/html; charset=utf-8")
            if path.startswith("/agent/"):  # where a person and their coding agent start: the app for one, text for the other
                return self._agent_page(path.split("/")[2:])
            if path == "/api/projects":
                return self._json(list_projects(runs_dir))
            if path == "/api/branches":  # what a local folder can be assessed at (read only, nothing fetched)
                q = parse_qs(urlparse(self.path).query).get("path", [""])[0]
                try:
                    if check_target(q)["kind"] != "local":
                        raise ValueError("not a local folder")
                    top = Path(run_git(Path(q), "rev-parse", "--show-toplevel").strip())
                    name, why = default_ref(top)
                    return self._json({"default": name, "why": why, "branches": branches(top)})
                except (ValueError, OSError, RuntimeError) as e:
                    return self._json({"error": str(e)}, 400)
            if path == "/api/fs":
                q = parse_qs(urlparse(self.path).query).get("path", [""])[0]
                try:
                    return self._json(browse(q or None, runs_dir))
                except ValueError as e:
                    return self._json({"error": str(e)}, 400)
            if path == "/api/criteria":  # the one checklist the Criteria page shows (read-only)
                return self._json(profiles.load("standard"))
            if path == "/api/calibration":
                return self._json(
                    {
                        "set": calibration.reference_set(),
                        "kinds": calibration.KINDS,
                        "snapshots": calibration.list_snapshots(runs_dir),
                        "result": calibration.result(None, runs_dir),
                        "job": next(
                            (j["id"] for j in JOBS.values() if j.get("kind") == "calibration" and j["status"] in ("queued", "running")), None
                        ),
                    }
                )
            if path == "/api/handoff":  # the prompt for a coding agent to fix one finding of a run
                hq = parse_qs(urlparse(self.path).query)
                run, fid = hq.get("run", [""])[0], hq.get("id", [""])[0]
                if not RUN_ID_RE.match(run) or not (runs_dir / run / "report.json").is_file():
                    return self._json({"error": "run not found"}, 404)
                try:
                    return self._json({"prompt": handoff.handoff(runs_dir / run, fid or None)})
                except KeyError:
                    return self._json({"error": f"{fid} is not an open finding of this run"}, 404)
            if path == "/api/brief":  # the Fix with an agent view: findings in order, the commands, the progress
                run = parse_qs(urlparse(self.path).query).get("run", [""])[0]
                if not RUN_ID_RE.match(run) or not (runs_dir / run / "report.json").is_file():
                    return self._json({"error": "run not found"}, 404)
                return self._json(handoff.brief(runs_dir / run))
            if path in ("/api/findings", "/api/verify"):  # for a coding agent: the open findings in order; before vs after
                hq = parse_qs(urlparse(self.path).query)
                names = [hq.get(k, [""])[0] for k in (("run",) if path == "/api/findings" else ("before", "after"))]
                if not all(RUN_ID_RE.match(n) and (runs_dir / n / "report.json").is_file() for n in names):
                    return self._json({"error": "run not found"}, 404)
                if path == "/api/verify":
                    return self._json(handoff.verify(runs_dir / names[0], runs_dir / names[1]))
                rep = json.loads((runs_dir / names[0] / "report.json").read_text(encoding="utf-8"))
                return self._json({"run": names[0], "findings": handoff.findings(rep, handoff.skill_verdicts(runs_dir / names[0], rep))})
            if path == "/api/agent":  # how a coding agent was used on the open project
                run = parse_qs(urlparse(self.path).query).get("run", [""])[0]
                f = runs_dir / run / "report.json"
                if not RUN_ID_RE.match(run) or not f.is_file():
                    return self._json({"error": "run not found"}, 404)
                kept = agent_usage.stored(runs_dir / run)  # sessions sent by a browser or attached by the maintainers
                if kept:
                    return self._json(kept)
                rep = json.loads(f.read_text(encoding="utf-8"))
                source = rep["repo"]["source"]
                if hosting.cloud() and not is_remote(source):  # never the logs of the server itself
                    return self._json({"available": False, "reason": "Not available for this project."})
                return self._json(agent_usage.report(source, skill_facts=rep.get("skill_facts")))
            parts = path.split("/")
            if len(parts) == 4 and parts[1:3] == ["api", "calibration"]:
                try:
                    return self._json(calibration.result(parts[3], runs_dir))
                except ValueError as e:
                    return self._json({"error": str(e)}, 404)
            if len(parts) == 4 and parts[1:3] == ["api", "runs"] and RUN_ID_RE.match(parts[3]):
                f = runs_dir / parts[3] / "report.json"
                if f.exists():  # re-judged in memory: the current acceptance texts, the file stays as it is
                    report = json.loads(f.read_text(encoding="utf-8"))
                    rv = f.with_name("review.json")
                    return self._json(finalize(report, json.loads(rv.read_text(encoding="utf-8")) if rv.exists() else None))
                return self._json({"error": "run not found"}, 404)
            if len(parts) == 4 and parts[1:3] == ["api", "jobs"] and parts[3] in JOBS:
                return self._json(JOBS[parts[3]])
            self._json({"error": "not found"}, 404)

        def _agent_page(self, parts: list[str]) -> None:
            """/agent/<run>: a browser opens the run's Fix with an agent view; anything else (curl, an agent's fetch) gets
            the brief as text. /agent/<run>/<finding>: that finding's prompt as text."""
            run = parts[0] if parts else ""
            if not RUN_ID_RE.match(run) or not (runs_dir / run / "report.json").is_file() or len(parts) > 2:
                return self._send(404, b"No such run. Open SDLC360 in a browser to see the runs.\n", "text/plain; charset=utf-8")
            if len(parts) == 2:
                try:
                    return self._send(200, handoff.handoff(runs_dir / run, parts[1]).encode("utf-8"), "text/plain; charset=utf-8")
                except KeyError:
                    return self._send(404, f"{parts[1]} is not an open finding of {run}.\n".encode(), "text/plain; charset=utf-8")
            as_text = parse_qs(urlparse(self.path).query).get("as", [""])[0] == "text"  # the app's "What the agent reads"
            if "text/html" in self.headers.get("Accept", "") and not as_text:
                self.send_response(302)
                self.send_header("Location", f"/?run={run}#assessment/fix")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            proto = self.headers.get("X-Forwarded-Proto") or "http"
            text = handoff.brief_text(handoff.brief(runs_dir / run), f"{proto}://{self.headers.get('Host', '127.0.0.1:8360')}")
            return self._send(200, text.encode("utf-8"), "text/markdown; charset=utf-8")

        def _attach_sessions(self, run: Path, sessions: object) -> None:
            """The numbers of the Claude Code sessions a browser read from its own disk, kept with the run (no text)."""
            f = run / "report.json"
            if not f.is_file():
                return self._json({"error": "run not found"}, 404)
            source = json.loads(f.read_text(encoding="utf-8"))["repo"]["source"]
            if not is_remote(source):
                return self._json({"error": "Sessions are added to a repository assessed by its URL."}, 400)
            prev = run / agent_usage.SESSIONS_FILE
            if prev.is_file() and json.loads(prev.read_text(encoding="utf-8")).get("origin") == "seed":
                return self._json({"error": "This demo shows the sessions of its authors. Assess the repository again to add yours."}, 409)
            clean = agent_usage.clean_sessions(sessions)  # ValueError: 400 by the caller
            if not any(s["api_calls"] for s in clean):
                return self._json({"error": "No Claude Code sessions in that folder: pick the folder of your project under .claude/projects."}, 400)
            if not SCAN_LOCK.acquire(blocking=False):
                return self._json({"error": "A scan is running - try again in a minute."}, 409)
            try:
                repo, _ = resolve_target(hosting.target_of(source), cache_dir)
                agent_usage.attach(run, clean, repo, "upload")
            except RuntimeError as e:
                log.exception("attach sessions")
                return self._json({"error": f"Could not read the repository history: {str(e)[:200]}"}, 502)
            finally:
                SCAN_LOCK.release()
            return self._json(agent_usage.stored(run))

        def do_POST(self) -> None:
            if not self._guard():
                return
            if urlparse(self.path).path == "/api/shutdown":  # used by stop.sh
                self._json({"status": "stopping"})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            path = urlparse(self.path).path
            if path in ("/v1/metrics", "/v1/logs", "/v1/traces"):  # Claude Code telemetry, kept as it comes
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
                TELEMETRY.mkdir(parents=True, exist_ok=True)
                with (TELEMETRY / f"{path.rsplit('/', 1)[1]}.jsonl").open("ab") as fh:
                    fh.write(raw.replace(b"\n", b" ") + b"\n")
                return self._json({})
            try:
                size = int(self.headers.get("Content-Length", 0) or 0)
                if size > MAX_BODY:
                    return self._json({"error": "request too large"}, 413)
                body = json.loads(self.rfile.read(size) or b"{}")
            except ValueError:
                return self._json({"error": "bad request"}, 400)
            if not isinstance(body, dict):
                return self._json({"error": "bad request"}, 400)
            parts = path.split("/")
            try:
                if path == "/api/calibration/repos":
                    kind = str(body.get("kind") or "application")
                    return self._json(calibration.add_custom(str(body.get("target", "")), kind, str(body.get("why", ""))))
                if path == "/api/calibration/repos/remove":
                    calibration.remove_custom(str(body.get("target", "")))
                    return self._json({"removed": body.get("target")})
                if path == "/api/calibration/run":
                    if _busy():
                        return self._json({"error": "Another scan is still running - wait for it to finish."}, 409)
                    return self._json({"job": _start_calibration(runs_dir, cache_dir, bool(body.get("latest")))}, 202)
                if path == "/api/catalog":
                    return self._json(catalog())
                if len(parts) == 5 and parts[1:3] == ["api", "runs"] and parts[4] == "agent" and RUN_ID_RE.match(parts[3]):
                    return self._attach_sessions(runs_dir / parts[3], body.get("sessions"))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            if path != "/api/scan":
                return self._json({"error": "not found"}, 404)
            try:
                target = str(body.get("target", "")).strip()
                history = max(0, min(24, int(body.get("history", 8))))
                profile = None
                ref = str(body["ref"]).strip() if body.get("ref") else None
                if ref and not re.match(r"^[\w./@{}^~-]+$", ref):
                    raise ValueError("bad branch name")
            except (ValueError, TypeError) as e:
                return self._json({"error": str(e) or "bad request"}, 400)
            try:
                info = check_target(target)
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            if _busy():
                return self._json({"error": "Another scan is still running - wait for it to finish."}, 409)
            self._json({"job": _start_job(target, history, runs_dir, cache_dir, profile, ref), "kind": info["kind"], "display": info["display"]}, 202)

    return Handler


def serve(port: int = 8360, runs_dir: Path = DEFAULT_RUNS, cache_dir: Path = DEFAULT_CACHE, open_browser: bool = False) -> None:
    runs_dir.mkdir(parents=True, exist_ok=True)
    host = "127.0.0.1"
    if hosting.cloud():  # Cloud Run: all interfaces, on the port it gives; IAP in front does the sign-in
        host, port = "0.0.0.0", int(os.environ.get("PORT", port))
    httpd = ThreadingHTTPServer((host, port), make_handler(runs_dir, cache_dir))
    url = f"http://{host}:{port}/"
    log.info("SDLC 360 at %s  (runs: %s)", url, runs_dir)
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
