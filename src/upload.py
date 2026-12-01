"""A run made on a person's machine (`sdlc.pyz scan . --send <app>`) goes to the app: the manifest and report.json only.

Both are verdicts, paths and numbers, never text of the repository (`tests/integration/test_no_repo_text.py`).
The app keeps them as a run folder of its own and renders report.html itself.
"""

from __future__ import annotations

import json
import re
import shutil
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from .runner import RUN_ID_RE, slug, write_outputs
from .scanner import finalize

RUN_NAME = re.compile(r"^\d{8}-\d{6}_[\w.-]{1,60}$")


def send(run_dir: Path, base: str, timeout: float = 120) -> dict:
    """POST the run to the app at `base`; its answer: {run, url}. RuntimeError with the app's words when it refuses."""
    body = {name: json.loads((run_dir / f"{name}.json").read_text(encoding="utf-8")) for name in ("manifest", "report")}
    req = urllib.request.Request(
        base.rstrip("/") + "/api/upload",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - the person names the app
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            said = json.loads(e.read()).get("error")
        except ValueError:
            said = None
        raise RuntimeError(f"{base} refused the run ({e.code}): {said or e.reason}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"{base} cannot be reached: {e.reason}") from None


def _check(manifest: object, report: object) -> tuple[dict, dict]:
    if not isinstance(manifest, dict) or not isinstance(report, dict):
        raise ValueError("send the manifest and the report of one run")
    repo = report.get("repo")
    if not isinstance(repo, dict) or not isinstance(repo.get("source"), str) or not repo["source"]:
        raise ValueError("the report names no repository")
    if not isinstance(report.get("dimensions"), list) or not isinstance(report.get("overall"), dict):
        raise ValueError("not a report of SDLC 360")
    if manifest.get("status") != "ok":
        raise ValueError("a failed scan is not kept")
    return manifest, report


def receive(runs_dir: Path, manifest: object, report: object) -> Path:
    """Keep an uploaded run as a run folder; ValueError when it is not one."""
    man, rep = _check(manifest, report)
    name = str(man.get("run_id") or "")
    if not RUN_NAME.match(name):
        name = f"{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}_{slug(rep['repo']['source'])}"
    runs_dir.mkdir(parents=True, exist_ok=True)
    run_dir, n = runs_dir / name, 1
    while True:  # two people may send runs of the same name: the second one gets -2
        try:
            run_dir.mkdir()
            break
        except FileExistsError:
            n += 1
            run_dir = runs_dir / f"{name}-{n}"
    assert RUN_ID_RE.match(run_dir.name)
    try:
        man = man | {"run_id": run_dir.name, "uploaded_at": datetime.now(UTC).isoformat(timespec="seconds")}
        man["outputs"] = ["manifest.json", "report.json", "report.html"]
        (run_dir / "manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
        write_outputs(run_dir, finalize(rep))
    except Exception as e:  # a report the app cannot judge: no half-written folder
        shutil.rmtree(run_dir, ignore_errors=True)
        raise ValueError(f"the report cannot be read: {type(e).__name__}") from None
    return run_dir
