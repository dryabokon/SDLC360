"""Hand a finding to a coding agent: one prompt per open check or skill verdict of a run, built from the run alone.

The prompt carries Expected, Found and What to do as the report states them, so the agent working in the assessed
repository needs neither the report nor SDLC360. It first checks the finding against the code (the scanner reads
files, not intent, and can be wrong), then makes one small change, one commit, on a branch. The agent only reads
SDLC360: the person re-assesses and `verify` compares the runs. That comparison, not the agent's word, says whether a
finding is closed. Which findings come first is decided here; the app only shows the text.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import agent_usage, hosting
from .runner import run_branch

OPEN = ("fail", "partial")
SKILL_FIRST = ("broken", "behind")  # a skill that sends the agent to files that are gone is worse than no skill: first
SKILL_LATER = ("idle",)
SKILL_PREFIX = "skill:"
SKILL_DONE = "current"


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


def same_repo(source: str, given: str) -> bool:
    """Whether an agent's folder or URL names this run's source: `D:\\x\\DTC`, `d:/x/DTC/`, `/d/x/DTC` (Git Bash) and
    `https://github.com/o/r.git` all match their plain form."""

    def norm(s: str) -> str:
        s = s.strip().replace("\\", "/").rstrip("/").lower()
        s = s.removeprefix("https://").removeprefix("http://").removesuffix(".git")
        if len(s) > 2 and s[0] == "/" and s[2:3] == "/" and s[1].isalpha():  # /d/x -> d:/x
            s = f"{s[1]}:{s[2:]}"
        return s

    return norm(source) == norm(given)


def open_findings(run_dir: Path) -> dict:
    """A run's open findings in the order to fix them, with what was assessed: the agent compares the commit with its
    own HEAD before trusting a finding."""
    report = _load(run_dir)
    repo, head = report["repo"], report["repo"].get("head") or {}
    ref = repo.get("ref") or {}
    return {
        "run": run_dir.name,
        "source": repo["source"],
        "assessed_at": report.get("generated_at"),
        "commit": head.get("sha"),
        "branch": run_branch(report),
        "on_disk": ref.get("kind") == "working-copy",  # the folder as it was, uncommitted changes included
        "uncommitted": ref.get("uncommitted"),
        "findings": findings(report, skill_verdicts(run_dir, report)),
    }


def _head(report: dict) -> str:
    repo = report["repo"]
    h = repo.get("head") or {}
    at = f" at commit {h['sha'][:8]}" if h.get("sha") else ""
    return f"SDLC360 assessed this repository ({repo['source']}{at}, {str(report.get('generated_at', ''))[:10]})."


STEPS = """Steps:
1. Check the finding against the code first. SDLC360 reads files, not intent, and can be wrong. If the finding does
   not hold, stop and say why, quoting the files; change nothing.
2. If it needs a decision by people (who approves changes, team process, policy, architecture), say so and change
   nothing.
3. Otherwise make the smallest change that meets Expected, on a branch, not on the main branch. A file that only
   matches what SDLC360 looks for (empty, a template, a stub) does not meet it: the change must do what Expected says.
   Follow this repository's AGENTS.md / CLAUDE.md for commits, permissions and tests. One finding is one commit, and
   the project's tests stay green.
4. Report what changed and the commit. Do not run SDLC360 yourself: the person re-assesses the repository and
   compares the runs. That decides whether {fid} is closed, not you."""


def check_prompt(report: dict, cid: str) -> str:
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
    parts.append(STEPS.format(fid=cid))
    return "\n\n".join(parts)


def skill_prompt(report: dict, s: dict) -> str:
    why = "\n".join(f"- {w}" for w in s.get("why") or [])
    notes = "\n".join(f"- {n}" for n in s.get("notes") or [])
    parts = [
        _head(report),
        f"Fix exactly one finding: the skill {s['name']} ({s['path']}) is judged {s['title'].lower()} ({s.get('basis', 'code and git')}).",
        "Expected: every file the skill names exists, its steps match the code, and the agent uses it without failures.",
        f"Found:\n{why}" + (f"\nNotes:\n{notes}" if notes else ""),
        f"What to do: {s['do']}",
    ]
    parts.append(STEPS.format(fid=SKILL_PREFIX + s["name"]))
    return "\n\n".join(parts)


def prompt(report: dict, fid: str, verdicts: dict | None = None) -> str:
    """The prompt for one finding: a check id (`hyg.lint`) or `skill:<name>`. KeyError when the run has no such finding."""
    if fid.startswith(SKILL_PREFIX):
        name = fid[len(SKILL_PREFIX) :]
        s = next((x for x in (verdicts or {}).get("skills") or [] if x["name"] == name), None)
        if s is None:
            raise KeyError(fid)
        return skill_prompt(report, s)
    checks = _checks(report)
    if fid not in checks or checks[fid][1].get("status") not in OPEN:
        raise KeyError(fid)
    return check_prompt(report, fid)


def handoff(run_dir: Path, fid: str | None = None, top: int = 5) -> str:
    """The prompt for one finding, or for the first `top` findings, separated by a line of dashes."""
    report = _load(run_dir)
    verdicts = skill_verdicts(run_dir, report)
    ids = [fid] if fid else [f["id"] for f in findings(report, verdicts)[:top]]
    return "\n\n-----\n\n".join(prompt(report, i, verdicts) for i in ids)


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


def _scanner(run_dir: Path) -> str | None:
    """The SDLC360 commit a run was made with (its manifest), to tell a verdict moved by the scanner from one moved by a fix."""
    f = run_dir / "manifest.json"
    return (json.loads(f.read_text(encoding="utf-8")).get("tool") or {}).get("git_sha") if f.is_file() else None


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
