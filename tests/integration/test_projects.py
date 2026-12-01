"""The project list: a project can be deleted, runs sent from someone's machine are not shown, and the branches of a
repository by URL come with the date of their last commit, newest first."""

import json
import os
import subprocess

import pytest

from src.repo import _dated_branches
from src.runner import list_projects, remove_project

pytestmark = pytest.mark.integration


def _run(runs, name, source, **manifest):
    d = runs / name
    d.mkdir(parents=True)
    rep = {"repo": {"source": source}, "generated_at": name[:15], "overall": {"score": 50, "grade": None}}
    (d / "report.json").write_text(json.dumps(rep), encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps({"status": "ok", **manifest}), encoding="utf-8")


def test_delete_a_project_and_hide_sent_runs(tmp_path):
    runs = tmp_path / "runs"
    _run(runs, "20261201-100000_a", "github.com/o/a")
    _run(runs, "20261201-110000_a", "github.com/o/a")
    _run(runs, "20261201-120000_b", "github.com/o/b")
    _run(runs, "20261201-130000_dtc", r"D:\source\DTC", uploaded_at="2026-12-01T13:00:00+00:00")  # sent by an old sdlc.pyz
    assert [p["source"] for p in list_projects(runs)] == ["github.com/o/b", "github.com/o/a"]

    assert sorted(remove_project("github.com/o/a", runs)) == ["20261201-100000_a", "20261201-110000_a"]
    assert [p["source"] for p in list_projects(runs)] == ["github.com/o/b"]
    with pytest.raises(ValueError):
        remove_project("github.com/o/a", runs)


def _commit(root, branch, when):
    env = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    subprocess.run(["git", "checkout", "-q", "-B", branch], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", branch], cwd=root, check=True, env=env)


def test_branches_by_url_are_dated_newest_first(make_repo, tmp_path):
    origin = make_repo({"README.md": "# r\n"}, name="origin")
    _commit(origin, "main", "2026-01-10T10:00:00+00:00")
    _commit(origin, "develop", "2026-11-30T10:00:00+00:00")
    _commit(origin, "feature/old", "2025-05-01T10:00:00+00:00")
    subprocess.run(["git", "checkout", "-q", "main"], cwd=origin, check=True)
    dest = tmp_path / "cache" / "branches" / "origin.git"

    d = _dated_branches(origin.as_uri(), {}, dest, 200)
    assert [b["name"] for b in d["branches"]][:3] == ["origin/develop", "origin/main", "origin/feature/old"]
    assert d["branches"][0]["date"].startswith("2026-11-30")
    assert d["default"] == "origin/main" and d["main"] == "origin/develop"  # a scan without a ref takes develop
    assert not (dest / "README.md").exists()  # commits only, no files

    _commit(origin, "hotfix", "2026-12-01T09:00:00+00:00")  # the next call brings new branches
    assert _dated_branches(origin.as_uri(), {}, dest, 200)["branches"][0]["name"] == "origin/hotfix"
