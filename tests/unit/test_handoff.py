"""A finding handed to a coding agent: the prompt is built from the run alone, broken skills come first."""

import http.client
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from src import cli, handoff, serve
from src.runner import run_scan
from tests.conftest import _git

SKILL = "---\nname: deploy\ndescription: Deploy the app. Use when asked to deploy.\n---\nRun `app/deploy.py`.\n"


@pytest.fixture
def run(make_repo, tmp_path, monkeypatch):
    """A run of a small repository whose skill names a file git deleted: a broken skill and open checks."""
    monkeypatch.setattr(handoff.agent_usage, "LOGS_ROOT", tmp_path / "no-logs")  # no Claude Code sessions here
    root = make_repo({"app/__init__.py": "", "app/deploy.py": "", "tests/test_app.py": "", ".claude/skills/deploy/SKILL.md": SKILL}, name="proj")
    _git(root, "rm", "-q", "app/deploy.py")
    _git(root, "commit", "-q", "-m", "drop deploy")
    return run_scan(str(root), history_points=0, runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")


def _report(run_dir):
    return json.loads((run_dir / "report.json").read_text(encoding="utf-8"))


def test_broken_skills_come_first_then_the_ranked_actions(run):
    rep = _report(run)
    ids = [f["id"] for f in handoff.findings(rep, handoff.skill_verdicts(run, rep))]
    assert ids[0] == "skill:deploy"
    assert ids[1:4] == [a["check_id"] for a in rep["top_actions"][:3]]


def test_a_check_prompt_carries_expected_found_and_what_to_do(run):
    rep = _report(run)
    c = next(c for d in rep["dimensions"] for c in d["checks"] if c["id"] == "hyg.lint")
    p = handoff.prompt(rep, "hyg.lint")
    assert f"Expected: {c['title']}" in p and c["recommendation"] in p and f"- {c['evidence'][0]}" in p
    assert "Check the finding against the code first" in p and "must list hyg.lint under Closed" in p
    assert handoff._rescan(rep) in p and handoff._rescan(rep).endswith("--ref working-copy --no-history")  # main would not see the change
    assert f"handoff {run.name} --verify" in handoff.handoff(run, "hyg.lint")


def test_a_skill_prompt_names_what_is_gone(run):
    rep = _report(run)
    p = handoff.prompt(rep, "skill:deploy", handoff.skill_verdicts(run, rep))
    assert "app/deploy.py" in p and "is judged broken" in p and "must list skill:deploy under Closed" in p


def test_a_remote_repository_is_rechecked_at_the_pushed_branch():
    rep = {"repo": {"source": "github.com/o/r"}}
    assert handoff._rescan(rep).endswith("scan github.com/o/r --ref <your branch, pushed> --no-history")


def test_a_windows_path_is_quoted_for_the_agents_shell():
    assert 'scan "D:\\src\\DTC" --ref working-copy' in handoff._rescan({"repo": {"source": "D:\\src\\DTC"}})


def test_the_brief_has_the_findings_in_order_and_the_progress_of_later_runs(run, tmp_path):
    b = handoff.brief(run)
    assert [f["id"] for f in b["findings"]][:1] == ["skill:deploy"] and b["progress"] is None and b["rechecks"] == 0
    assert next(f for f in b["findings"] if f["id"] == "hyg.lint")["aspect"]
    text = handoff.brief_text(b, "http://127.0.0.1:8360")
    assert f"curl -s http://127.0.0.1:8360/agent/{run.name}/<id>" in text and "never on its main branch" in text
    assert "| 1 | `skill:deploy` |" in text and b["verify"] in text and "No re-check yet." in text
    source = _report(run)["repo"]["source"]
    (handoff.Path(source) / "app" / "deploy.py").write_text("", encoding="utf-8")
    after = run_scan(source, ref="working-copy", history_points=0, runs_dir=run.parent, cache_dir=tmp_path / "cache")
    b = handoff.brief(run)
    assert b["rechecks"] == 1 and b["progress"]["after"] == after.name and "skill:deploy" in [i["id"] for i in b["progress"]["closed"]]
    assert handoff.later_runs(after) == []
    plain = run_scan(source, history_points=0, runs_dir=run.parent, cache_dir=tmp_path / "cache")  # a re-assessment of main
    assert plain.name > after.name and handoff.later_runs(run) == [after]  # not the agent's work: not progress
    sha = _report(run)["repo"]["head"]["sha"]
    pinned = run_scan(source, ref=sha, history_points=0, runs_dir=run.parent, cache_dir=tmp_path / "cache")  # a calibration pin
    assert pinned.name > plain.name and handoff.later_runs(run) == [after]  # the same commit: nothing the agent did


def test_verify_warns_when_the_scanner_changed_between_the_runs(run, tmp_path):
    after = _copy_with(run, tmp_path, "after", {})
    for d, sha in ((run, "a" * 40), (after, "b" * 40)):
        (d / "manifest.json").write_text(json.dumps({"tool": {"git_sha": sha}}), encoding="utf-8")
    v = handoff.verify(run, after)
    assert not v["same_scanner"] and handoff.SCANNER_CHANGED in handoff.verify_text(v)
    (after / "manifest.json").unlink()  # an old run without a manifest: no warning on a guess
    assert handoff.verify(run, after)["same_scanner"]


def _copy_with(run, tmp_path, name, statuses):
    """A copy of the run whose checks have the given statuses: a later scan, without depending on the heuristics."""
    rep = _report(run)
    for d in rep["dimensions"]:
        for c in d["checks"]:
            c["status"] = statuses.get(c["id"], c["status"])
    out = tmp_path / "runs" / name
    out.mkdir(parents=True)
    (out / "report.json").write_text(json.dumps(rep), encoding="utf-8")
    return out


def test_verify_sorts_every_finding_and_puts_regressions_first(run, tmp_path):
    rep = _report(run)
    status = {c["id"]: c["status"] for d in rep["dimensions"] for c in d["checks"]}
    fails = [cid for cid, s in status.items() if s == "fail"]
    met = next(cid for cid, s in status.items() if s == "pass")
    after = _copy_with(run, tmp_path, "after", {fails[0]: "pass", fails[1]: "partial", fails[2]: "na", met: "fail"})
    v = handoff.verify(run, after)
    ids = {k: [i["id"] for i in v[k]] for k in ("closed", "improved", "changed", "regressed", "still_open")}
    assert ids["closed"] == [fails[0]] and ids["improved"] == [fails[1]] and ids["changed"] == [fails[2]] and ids["regressed"] == [met]
    assert fails[3] in ids["still_open"] and v["same_source"]
    text = handoff.verify_text(v)
    assert text.index("Regressed: 1") < text.index("Closed: 1")


def test_two_scans_in_one_second_get_two_runs(run, tmp_path, monkeypatch):
    """A quick re-check must not overwrite the run it is compared with: the next free second names it."""
    import datetime as dt

    from src import runner

    first = dt.datetime.strptime(run.name.split("_")[0], "%Y%m%d-%H%M%S").replace(tzinfo=dt.UTC)
    monkeypatch.setattr(runner, "datetime", type("Frozen", (dt.datetime,), {"now": classmethod(lambda cls, tz=None: first)}))
    again = run_scan(_report(run)["repo"]["source"], history_points=0, runs_dir=run.parent, cache_dir=tmp_path / "cache")
    assert again != run and again.name > run.name and (run / "report.json").is_file()


def test_verify_closes_a_skill_when_the_working_copy_has_its_file_back(run, tmp_path):
    """The re-check the prompt names really sees the agent's change: a local folder scanned as it is now."""
    source = _report(run)["repo"]["source"]
    (handoff.Path(source) / "app" / "deploy.py").write_text("", encoding="utf-8")
    after = run_scan(source, ref="working-copy", history_points=0, runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")
    v = handoff.verify(run, after)
    assert "skill:deploy" in [i["id"] for i in v["closed"]], handoff.verify_text(v)


def test_a_met_or_unknown_finding_has_no_prompt(run):
    rep = _report(run)
    met = next(c["id"] for d in rep["dimensions"] for c in d["checks"] if c["status"] == "pass")
    for fid in (met, "no.such_check", "skill:nope"):
        with pytest.raises(KeyError):
            handoff.prompt(rep, fid, handoff.skill_verdicts(run, rep))


def test_cli(run, capsys):
    assert cli.main(["handoff", str(run), "--list"]) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith("skill:deploy")
    assert cli.main(["handoff", str(run), "--top", "2"]) == 0
    assert capsys.readouterr().out.count("Fix exactly one finding") == 2
    assert cli.main(["handoff", str(run), "--check", "no.such_check"]) == 2
    assert cli.main(["handoff", str(run), "--verify", str(run)]) == 0
    assert "Regressed: 0" in capsys.readouterr().out
    assert cli.main(["handoff", str(run), "--verify", "no-such-run"]) == 2


def test_endpoint(run, tmp_path):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(run.parent, tmp_path / "cache"))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/api/handoff"

    def call(q):
        try:
            with urllib.request.urlopen(base + q, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        code, d = call(f"?run={run.name}&id=hyg.lint")
        assert code == 200 and "Fix exactly one finding: hyg.lint" in d["prompt"]
        assert call(f"?run={run.name}&id=no.such_check")[0] == 404
        assert call("?run=../etc&id=hyg.lint")[0] == 404
        base = base.rsplit("/", 1)[0]
        code, d = call(f"/findings?run={run.name}")
        assert code == 200 and d["findings"][0]["id"] == "skill:deploy"
        code, d = call(f"/verify?before={run.name}&after={run.name}")
        assert code == 200 and d["regressed"] == [] and d["closed"] == []
        assert call(f"/verify?before={run.name}&after=nope")[0] == 404
        code, d = call(f"/brief?run={run.name}")
        assert code == 200 and d["findings"][0]["id"] == "skill:deploy"
        port = httpd.server_address[1]

        def get(path, accept="*/*"):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
            c.request("GET", path, headers={"Accept": accept})
            r = c.getresponse()
            return r.status, r.getheader("Location"), r.read().decode("utf-8")

        code, _, text = get(f"/agent/{run.name}")  # curl or an agent's fetch: the brief as text
        assert code == 200 and text.startswith("# SDLC360") and f"http://127.0.0.1:{port}/agent/{run.name}/<id>" in text
        assert get(f"/agent/{run.name}", "text/html,*/*")[:2] == (302, f"/?run={run.name}#assessment/fix")  # a browser: the app
        assert get(f"/agent/{run.name}?as=text", "text/html")[0] == 200
        code, _, text = get(f"/agent/{run.name}/hyg.lint")
        assert code == 200 and "Fix exactly one finding: hyg.lint" in text
        assert get(f"/agent/{run.name}/no.such")[0] == 404 and get("/agent/nope")[0] == 404
    finally:
        httpd.shutdown()
