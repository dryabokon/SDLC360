"""Hand a finding to a coding agent: one prompt per open check or skill verdict of a run, built from the run alone.

The prompt carries Expected, Found and What to do as the report states them, so the agent working in the assessed
repository needs neither the report nor SDLC360. It first checks the finding against the code (the scanner reads
files, not intent, and can be wrong), then makes one small change, one commit, and re-checks it: a new scan, compared
with this run by `verify`. That comparison, not the agent's word, says whether a finding is closed. Which findings come
first is decided here; the app only shows the text.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import agent_usage, hosting

OPEN = ("fail", "partial")
SKILL_FIRST = ("broken", "behind")  # a skill that sends the agent to files that are gone is worse than no skill: first
SKILL_LATER = ("idle",)
SKILL_PREFIX = "skill:"
SKILL_DONE = "current"
SDLC = Path(__file__).resolve().parent.parent / "sdlc.py"
WORKING_COPY = "working-copy"  # repo.WORKING_COPY; repo is not imported here, it pulls in the scanner


def skill_verdicts(run_dir: Path, report: dict) -> dict | None:
    """The skill verdicts as the app shows them: refined by the sessions kept in the run or, for a local folder, by its
    Claude Code sessions (never on the hosted app: those would be the server's own)."""
    kept = agent_usage.stored(run_dir)
    if kept and kept.get("skill_verdicts"):
        return kept["skill_verdicts"]
    source = report["repo"]["source"]
    if not hosting.cloud() and not hosting.is_remote(source):
        tab = agent_usage.report(source, skill_facts=report.get("skill_facts"))
        if tab.get("available") and tab.get("skill_verdicts"):
            return tab["skill_verdicts"]
    return report.get("skill_verdicts")


def _checks(report: dict) -> dict[str, tuple[dict, dict]]:
    return {c["id"]: (d, c) for d in report["dimensions"] for c in d["checks"]}


def findings(report: dict, verdicts: dict | None = None) -> list[dict]:
    """Every finding worth a prompt, in the order to fix them: broken or behind skills, the ranked actions of the report,
    then idle skills. Each is {id, kind, title, status}."""
    skills = (verdicts or {}).get("skills") or []
    first = [s for s in skills if s["verdict"] in SKILL_FIRST]
    later = [s for s in skills if s["verdict"] in SKILL_LATER]
    as_item = lambda s: {"id": SKILL_PREFIX + s["name"], "kind": "skill", "title": f"{s['title']}: {s['name']}", "status": s["verdict"]}  # noqa: E731
    ranked = [{"id": a["check_id"], "kind": "check", "title": a["check"], "status": a["status"]} for a in report.get("top_actions", [])]
    return [as_item(s) for s in first] + ranked + [as_item(s) for s in later]


def _head(report: dict) -> str:
    repo = report["repo"]
    h = repo.get("head") or {}
    at = f" at commit {h['sha'][:8]}" if h.get("sha") else ""
    return f"SDLC360 assessed this repository ({repo['source']}{at}, {str(report.get('generated_at', ''))[:10]})."


def _sdlc() -> str:
    """How the agent calls SDLC360 from the assessed repository: by its full path here, by name on the hosted app."""
    if hosting.cloud():
        return "python sdlc.py"
    p = SDLC.as_posix()
    return f'python "{p}"' if " " in p else f"python {p}"


def _rescan(report: dict) -> str:
    """The scan that sees the agent's change: a local folder as it is now, a remote repository at the pushed branch.
    A plain scan of a local folder reads its main branch, where the change is not yet. A Windows path is quoted: an
    agent's bash would eat its backslashes."""
    src = report["repo"]["source"]
    ref = "<your branch, pushed>" if hosting.is_remote(src) else WORKING_COPY
    shown = f'"{src}"' if any(c in src for c in " \\") else src
    return f"{_sdlc()} scan {shown} --ref {ref} --no-history"


def _verify(run: str) -> str:
    return f"{_sdlc()} handoff {run} --verify"


STEPS = """Steps:
1. Check the finding against the code first. SDLC360 reads files, not intent, and can be wrong. If the finding does
   not hold, stop and say why, quoting the files; change nothing.
2. Make the smallest change that meets Expected. A file that only matches what SDLC360 looks for (empty, a template,
   a stub) does not meet it: the change must do what Expected says. Follow this repository's AGENTS.md / CLAUDE.md for
   commits, permissions and tests. One finding is one commit.
3. Run the project's tests; they must stay green.
4. Re-check: `{rescan}` prints the new run folder; then `{verify} <that folder>` must list {fid} under Closed
   ({done}) and nothing under Regressed. Report what changed, the commit and that output. The re-check decides
   whether the finding is closed, not you."""


def check_prompt(report: dict, cid: str, run: str = "<run>") -> str:
    d, c = _checks(report)[cid]
    m = c.get("method") or {}
    found = "\n".join(f"- {e}" for e in c.get("evidence") or []) or "- nothing found"
    todo = "\n".join(f"  - {t}" for t in c.get("todo") or [])
    unseen = " ".join(x for x in (m.get("limits"), m.get("known_gap")) if x)
    parts = [
        _head(report),
        f"Fix exactly one finding: {cid} ({d['name']}), now {'not met' if c['status'] == 'fail' else 'partially met'}"
        + (", critical" if c.get("priority") == "critical" else "")
        + ".",
        f"Expected: {c['title']}" + (f"\nAccepted when: {m['accepted']}" if m.get("accepted") else ""),
        f"Found:\n{found}",
        f"What to do: {c.get('recommendation') or ''}" + (f"\n{todo}" if todo else ""),
    ]
    if m.get("looks_at"):
        parts.append(f"How SDLC360 checks it: {m['looks_at']}" + (f"\nWhat it cannot see: {unseen}" if unseen else ""))
    parts.append(STEPS.format(rescan=_rescan(report), verify=_verify(run), fid=cid, done="pass"))
    return "\n\n".join(parts)


def skill_prompt(report: dict, s: dict, run: str = "<run>") -> str:
    why = "\n".join(f"- {w}" for w in s.get("why") or [])
    notes = "\n".join(f"- {n}" for n in s.get("notes") or [])
    parts = [
        _head(report),
        f"Fix exactly one finding: the skill {s['name']} ({s['path']}) is judged {s['title'].lower()} ({s.get('basis', 'code and git')}).",
        "Expected: every file the skill names exists, its steps match the code, and the agent uses it without failures.",
        f"Found:\n{why}" + (f"\nNotes:\n{notes}" if notes else ""),
        f"What to do: {s['do']}",
    ]
    parts.append(STEPS.format(rescan=_rescan(report), verify=_verify(run), fid=SKILL_PREFIX + s["name"], done=SKILL_DONE))
    return "\n\n".join(parts)


def prompt(report: dict, fid: str, verdicts: dict | None = None, run: str = "<run>") -> str:
    """The prompt for one finding: a check id (`hyg.lint`) or `skill:<name>`. KeyError when the run has no such finding."""
    if fid.startswith(SKILL_PREFIX):
        name = fid[len(SKILL_PREFIX) :]
        s = next((x for x in (verdicts or {}).get("skills") or [] if x["name"] == name), None)
        if s is None:
            raise KeyError(fid)
        return skill_prompt(report, s, run)
    checks = _checks(report)
    if fid not in checks or checks[fid][1].get("status") not in OPEN:
        raise KeyError(fid)
    return check_prompt(report, fid, run)


def handoff(run_dir: Path, fid: str | None = None, top: int = 5) -> str:
    """The prompt for one finding, or for the first `top` findings, separated by a line of dashes."""
    report = _load(run_dir)
    verdicts = skill_verdicts(run_dir, report)
    ids = [fid] if fid else [f["id"] for f in findings(report, verdicts)[:top]]
    return "\n\n-----\n\n".join(prompt(report, i, verdicts, run_dir.name) for i in ids)


def _load(run_dir: Path) -> dict:
    return json.loads((run_dir / "report.json").read_text(encoding="utf-8"))


GROUPS = (
    ("regressed", "Regressed"),
    ("closed", "Closed"),
    ("improved", "Improved"),
    ("changed", "Changed, a person looks"),
    ("still_open", "Still open"),
)


SCANNER_CHANGED = "WARNING: SDLC360 itself changed between the two runs; a verdict may have moved because of the scanner, not the change."


def _group(before: str, after: str, open_: tuple, done: str, worse: tuple) -> str | None:
    if before in open_:
        if after == done:
            return "closed"
        if (before, after) == ("fail", "partial"):
            return "improved"
        return "still_open" if after in open_ else "changed"
    return "regressed" if before == done and after in worse else None


def verify(before: Path, after: Path) -> dict:
    """Finding by finding, what changed between a run and a later scan of the same repository: the verdict of record on
    an agent's change. closed: open, now met. improved: not met, now partially met. still_open. changed: open, now
    neither met nor open (no longer applies, awaiting review), a person looks. regressed: met, now open. A closed check
    carries what SDLC360 cannot see, for the person who checks that the change is more than a file that matches."""
    b, a = _load(before), _load(after)
    out: dict = {"before": before.name, "after": after.name, "source": b["repo"]["source"]}
    out["same_source"] = b["repo"]["source"] == a["repo"]["source"]
    sb, sa = _scanner(before), _scanner(after)
    out["same_scanner"] = not (sb and sa and sb != sa)  # unknown counts as the same: old runs have no manifest sha
    out.update({k: [] for k, _ in GROUPS})
    now = _checks(a)
    for cid, (_, c) in _checks(b).items():
        if cid not in now:
            continue
        t = now[cid][1]
        key = _group(c["status"], t["status"], OPEN, "pass", OPEN)
        if key is None:
            continue
        item = {"id": cid, "title": c["title"], "before": c["status"], "after": t["status"]}
        m = t.get("method") or {}
        unseen = " ".join(x for x in (m.get("limits"), m.get("known_gap")) if x)
        if key == "closed" and unseen:
            item["cannot_see"] = unseen
        out[key].append(item)
    vb = {x["name"]: x for x in (skill_verdicts(before, b) or {}).get("skills") or []}
    va = {x["name"]: x for x in (skill_verdicts(after, a) or {}).get("skills") or []}
    for name, x in vb.items():
        if name in va:
            key = _group(x["verdict"], va[name]["verdict"], SKILL_FIRST + SKILL_LATER, SKILL_DONE, SKILL_FIRST)
            if key:
                out[key].append({"id": SKILL_PREFIX + name, "title": f"skill {name}", "before": x["verdict"], "after": va[name]["verdict"]})
    return out


def later_runs(run_dir: Path) -> list[Path]:
    """The agent's re-checks of this run, oldest first: later runs of the same repository at its working copy, or at a
    named branch or commit other than this run's commit. A re-assessment of the main branch, or a calibration pinned at
    the same commit, is not a re-check: what it closed was not the agent's work. A run id starts with its time and ends
    with the repository's name, so only those siblings are opened."""
    _, _, name = run_dir.name.partition("_")
    base = _load(run_dir)["repo"]
    sha = (base.get("head") or {}).get("sha")
    out = []
    for d in sorted(run_dir.parent.glob(f"*_{name}")):
        if d.name <= run_dir.name or not (d / "report.json").is_file():
            continue
        repo = _load(d)["repo"]
        kind = (repo.get("ref") or {}).get("kind")
        moved = kind == "given" and (repo.get("head") or {}).get("sha") != sha
        if repo["source"] == base["source"] and (kind == WORKING_COPY or moved):
            out.append(d)
    return out


def _scanner(run_dir: Path) -> str | None:
    """The SDLC360 commit a run was made with (its manifest), to tell a verdict moved by the scanner from one moved by a fix."""
    f = run_dir / "manifest.json"
    return (json.loads(f.read_text(encoding="utf-8")).get("tool") or {}).get("git_sha") if f.is_file() else None


def brief(run_dir: Path) -> dict:
    """The page a person and their coding agent start from: the run, the rules, the findings in order, the commands
    that re-check a fix and the progress so far (this run against the newest later one)."""
    report = _load(run_dir)
    verdicts = skill_verdicts(run_dir, report)
    aspect = {c["id"]: d["id"] for d in report["dimensions"] for c in d["checks"]}
    items = [dict(f, aspect=aspect.get(f["id"])) for f in findings(report, verdicts)]
    later = later_runs(run_dir)
    repo, head = report["repo"], report["repo"].get("head") or {}
    return {
        "run": run_dir.name,
        "source": repo["source"],
        "commit": (head.get("sha") or "")[:8],
        "branch": (repo.get("ref") or {}).get("name") or head.get("branch") or "",
        "date": str(report.get("generated_at", ""))[:10],
        "findings": items,
        "rescan": _rescan(report),
        "verify": _verify(run_dir.name),
        "rechecks": len(later),
        "progress": dict(verify(run_dir, later[-1]), at=str(_load(later[-1]).get("generated_at", ""))[:16]) if later else None,
    }


RULES = """- Work on a new branch of this repository, never on its main branch.
- Take the findings in the order below, one at a time.
- First check the finding against the code. SDLC360 reads files, not intent, and can be wrong. If the finding does not
  hold, say why, quoting the files, and change nothing.
- If it needs a decision by people (who approves changes, team process, policy, architecture), say so and change nothing.
- Otherwise make the smallest real change. A file that only matches what SDLC360 looks for (empty, a template, a stub)
  does not count. One finding, one commit. The project's tests stay green. Follow its AGENTS.md / CLAUDE.md.
- Never edit SDLC360 or its runs. Stop and ask the person when unsure."""


def brief_text(b: dict, base: str) -> str:
    """The brief as an agent reads it: plain markdown, every command spelled out."""
    url = f"{base}/agent/{b['run']}"
    rows = "\n".join(f"| {i} | `{f['id']}` | {f['status']} | {f['title']} |" for i, f in enumerate(b["findings"], 1))
    at = f" at commit {b['commit']}" if b["commit"] else ""
    p = b["progress"]
    done = (
        f"Last re-check {p['after']}: {len(p['closed'])} closed, {len(p['regressed'])} regressed, {len(p['still_open'])} still open."
        if p
        else "No re-check yet."
    )
    return f"""# SDLC360: improve this repository, one finding at a time

You are a coding agent working in {b["source"]}. SDLC360 assessed it{at} on {b["date"]} (run {b["run"]}). The person
who sent you here asked you to follow this page. If a tool gave you a summary of it, read it in full: `curl -s {url}`

## Rules

{RULES}

## For each finding

1. Read its prompt: `curl -s {url}/<id>` (Expected, Found, What to do, what SDLC360 cannot see).
2. Check it against the code; fix it, or say why not, as the rules above say.
3. Re-check: `{b["rescan"]}` prints the new run folder.
4. Verify: `{b["verify"]} <that folder>`. The finding is closed only when it is listed under Closed and nothing is
   under Regressed. The re-check decides, not you.
5. Tell the person in one line: closed (the commit), rejected as false (why) or left to people (why). Then the next one.

The person follows the progress at {url} in a browser. {done}

## Findings, in order

| # | Id | Status | Expected |
|---|---|---|---|
{rows}
"""


def verify_text(v: dict) -> str:
    """`verify` as the agent reports it: regressions first, then what closed."""
    lines = [f"{v['source']}: {v['before']} -> {v['after']}"]
    if not v["same_source"]:
        lines.append("WARNING: the two runs are of different sources; compare two runs of one repository.")
    if not v["same_scanner"]:
        lines.append(SCANNER_CHANGED)
    for key, name in GROUPS:
        lines.append(f"{name}: {len(v[key])}")
        for i in v[key]:
            lines.append(f"  {i['id']:32s} {i['before']} -> {i['after']}  {i['title']}")
            if i.get("cannot_see"):
                lines.append(f"      check by hand, SDLC360 cannot see: {i['cannot_see']}")
    return "\n".join(lines)
