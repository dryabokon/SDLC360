"""Command line interface: `python sdlc.py scan|render|list|calibrate|attach-sessions|handoff|serve`."""

from __future__ import annotations

import argparse
import logging
import sys
import webbrowser
from pathlib import Path

from . import __version__
from .runner import DEFAULT_CACHE, DEFAULT_RUNS, list_projects, rerender, run_scan


def cmd_scan(a: argparse.Namespace) -> int:
    run_dir = run_scan(
        a.target,
        ref=a.ref,
        name=a.name,
        only=a.only.split(",") if a.only else None,
        history_points=0 if a.no_history else a.history,
        history_months=a.months,
        refresh=a.refresh,
        checklist=a.checklist,
        forge=a.forge,
        runs_dir=Path(a.runs_dir),
        cache_dir=Path(a.cache_dir),
    )
    print(str(run_dir))
    if a.send:  # to the app: the manifest and report.json, verdicts, paths and numbers; no text of the repository
        from .upload import send

        try:
            got = send(run_dir, a.send)
        except RuntimeError as e:
            print(str(e), file=sys.stderr)
            return 1
        print(f"sent: run {got['run']} at {got['url']}")
    if a.open:
        webbrowser.open((run_dir / "report.html").resolve().as_uri())
    return 0


def cmd_render(a: argparse.Namespace) -> int:
    html = rerender(Path(a.run_dir), Path(a.review) if a.review else None, a.checklist)
    print(str(html))
    if a.open:
        webbrowser.open(html.resolve().as_uri())
    return 0


def cmd_list(a: argparse.Namespace) -> int:
    projects = list_projects(Path(a.runs_dir))
    for p in projects:
        print(p["source"])
        for r in p["runs"]:
            print(f"   {r['id']:55s} {r['score']!s:>6} {r['grade']:>3}  {'reviewed' if r['reviewed'] else 'auto'}")
    if not projects:
        print("no runs yet")
    return 0


def cmd_calibrate(a: argparse.Namespace) -> int:
    from .calibration import reference_set, result, run_calibration

    repos = reference_set()

    def say(i: int, status: str, msg: str) -> None:
        if status != "running":
            print(f"{status:7s} {repos[i]['target']}  {msg}", file=sys.stderr)

    path = run_calibration(repos, latest=a.latest, runs_dir=Path(a.runs_dir), cache_dir=Path(a.cache_dir), progress=say)
    s = result(path.stem, Path(a.runs_dir)) or {}
    t, prev = s.get("totals", {}), s.get("previous")
    print(str(path))
    print(f"{t.get('ok')} of {t.get('repos')} repositories assessed, {t.get('verdicts')} verdicts on {t.get('checks')} checks")
    if prev:
        print(f"since {prev['id']}: {len(prev['changes'])} verdicts changed ({prev['by_scanner']} on the same commit)")
    return 0


def cmd_attach(a: argparse.Namespace) -> int:
    """Keep the numbers of a local folder's Claude Code sessions in a run of the same repository (assessed by URL)."""
    import json

    from . import agent_usage
    from .hosting import is_remote, target_of
    from .repo import resolve_target

    run = Path(a.run_dir)
    source = json.loads((run / "report.json").read_text(encoding="utf-8"))["repo"]["source"]
    if not is_remote(source):
        print(f"{run.name} is a local folder's run: its sessions are read in place.", file=sys.stderr)
        return 2
    logs = agent_usage.log_dir(str(Path(a.folder).resolve()))
    if logs is None:
        print(f"No Claude Code sessions for {Path(a.folder).resolve()}", file=sys.stderr)
        return 1
    repo, _ = resolve_target(target_of(source), Path(a.cache_dir))
    data = agent_usage.attach(run, [agent_usage.parse_session(f) for f in logs.glob("*.jsonl")], repo, a.origin)
    print(f"{len(data['sessions'])} sessions, {len(data['commits'])} commits -> {run / agent_usage.SESSIONS_FILE}")
    return 0


def cmd_handoff(a: argparse.Namespace) -> int:
    """Print the prompt for a coding agent to fix one finding of a run, or the first --top ones."""
    from .handoff import findings, handoff, skill_verdicts, verify, verify_text

    def find(r: str) -> Path:
        return Path(r) if Path(r).is_dir() else Path(a.runs_dir) / r

    run = find(a.run)
    for r in (run, find(a.verify)) if a.verify else (run,):
        if not (r / "report.json").is_file():
            print(f"no run {r.name}", file=sys.stderr)
            return 2
    if a.verify:
        v = verify(run, find(a.verify))
        print(verify_text(v))
        return 1 if v["regressed"] or not v["same_source"] else 0
    if a.list:
        import json

        report = json.loads((run / "report.json").read_text(encoding="utf-8"))
        for f in findings(report, skill_verdicts(run, report)):
            print(f"{f['id']:32s} {f['status']:8s} {f['title']}")
        return 0
    try:
        print(handoff(run, a.check, a.top))
    except KeyError:
        print(f"{a.check} is not an open finding of {run.name} (see --list)", file=sys.stderr)
        return 2
    return 0


def cmd_serve(a: argparse.Namespace) -> int:
    from .serve import serve

    serve(a.port, Path(a.runs_dir), Path(a.cache_dir), a.open)
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="sdlc.py", description="360° SDLC maturity assessment of a repository.")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--runs-dir", default=str(DEFAULT_RUNS))
    common.add_argument("--cache-dir", default=str(DEFAULT_CACHE))

    s = sub.add_parser("scan", parents=[common], help="scan a local git folder, GitHub URL or owner/repo")
    s.add_argument("target")
    s.add_argument(
        "--ref",
        help="branch / tag / sha to assess (default: the remote's default branch, as a local folder last fetched it); "
        "working-copy: a local folder as it is now, uncommitted changes included",
    )
    s.add_argument("--forge", choices=["github", "gitlab", "azure"], help="where the project lives, for the steps (default: from its remote)")
    s.add_argument("--name", help="run name suffix (default: repo name)")
    s.add_argument("--only", help="comma-separated dimension ids")
    s.add_argument("--history", type=int, default=0, help="past commits to re-score; stored in the run for a future trend view (default 0)")
    s.add_argument("--months", type=int, default=12, help="history window in months (default 12)")
    s.add_argument("--no-history", action="store_true", help="skip historical re-scoring")
    s.add_argument("--checklist", help="a capabilities markdown file to use instead of the standard list")
    s.add_argument("--refresh", action="store_true", help="git fetch a cached clone before scanning")
    s.add_argument("--open", action="store_true", help="open the HTML report when done")
    s.add_argument("--send", metavar="APP", help="send the run (report and manifest, no code) to the SDLC 360 app at this address")
    s.set_defaults(func=cmd_scan)

    r = sub.add_parser("render", help="re-render a run (merging review.json if present)")
    r.add_argument("run_dir")
    r.add_argument("--review", help="path to review JSON (default: <run_dir>/review.json)")
    r.add_argument("--checklist", help="re-apply a capabilities markdown file")
    r.add_argument("--open", action="store_true")
    r.set_defaults(func=cmd_render)

    ls = sub.add_parser("list", parents=[common], help="list scanned projects and their runs")
    ls.set_defaults(func=cmd_list)

    cb = sub.add_parser("calibrate", parents=[common], help="assess the reference set with the Standard criteria and record every verdict")
    cb.add_argument("--latest", action="store_true", help="assess the latest commits and pin the set there (default: the pinned commits)")
    cb.set_defaults(func=cmd_calibrate)

    at = sub.add_parser("attach-sessions", parents=[common], help="keep the numbers of a folder's Claude Code sessions in a run (no text)")
    at.add_argument("run_dir", help="a run of the repository, assessed by its URL")
    at.add_argument("--folder", required=True, help="the local working copy the sessions were made in")
    at.add_argument("--origin", default="seed", choices=["seed", "upload"], help="seed: a demo, not replaced from the app")
    at.set_defaults(func=cmd_attach)

    ho = sub.add_parser("handoff", parents=[common], help="the prompt for a coding agent to fix a finding of a run")
    ho.add_argument("run", help="a run folder, or its id under --runs-dir")
    ho.add_argument("--check", help="one finding: a check id (hyg.lint) or skill:<name>; default: the first --top ones")
    ho.add_argument("--top", type=int, default=5, help="how many findings, in the order to fix them (default 5)")
    ho.add_argument("--list", action="store_true", help="list the open findings in that order instead")
    ho.add_argument("--verify", metavar="AFTER", help="a later run of the same repository: what closed, what regressed (exit 1 on a regression)")
    ho.set_defaults(func=cmd_handoff)

    sv = sub.add_parser("serve", parents=[common], help="local web app: choose projects, scan, browse")
    sv.add_argument("--port", type=int, default=8360)
    sv.add_argument("--open", action="store_true", help="open the browser")
    sv.set_defaults(func=cmd_serve)

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    return a.func(a)
