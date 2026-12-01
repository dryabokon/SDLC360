"""A run holds verdicts, paths and numbers, never text of the assessed repository: no line of a file, no commit message.

The run is what goes to the cloud, so this is the promise "your code stays on your machine". Every file and every
commit message of the fixture carries a marker word; none may show up in the run folder.
"""

import subprocess
from pathlib import Path

import pytest

from src.runner import run_scan
from tests.conftest import GIT

pytestmark = pytest.mark.integration

MARK = "zqxmarker"  # a word no rule, template or reference ever prints

FILES = {
    "README.md": f"# Demo {MARK}\n\n## Setup\n`pip install -e .` {MARK}\n\n## Testing\n`pytest` {MARK}\n",
    "AGENTS.md": f"# Agents {MARK}\n\n## Commands\n- test: `pytest -k {MARK}`\n- lint: `ruff check . # {MARK}`\n",
    "CLAUDE.md": f"@AGENTS.md\n{MARK}\n",
    ".claude/skills/release/SKILL.md": f"---\nname: release\ndescription: ship it {MARK}\n---\nRun `scripts/release.sh` {MARK}\n",
    "scripts/release.sh": f"#!/bin/sh\necho {MARK}\n",
    "docs/architecture.md": f"# Architecture {MARK}\n\n```mermaid\ngraph LR; a{MARK}-->b\n```\n",
    ".github/workflows/ci.yml": "name: ci\non: [push]\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n"
    f"      - run: pytest --cov -k {MARK}\n      - run: ruff check . # {MARK}\n",
    "pyproject.toml": f"# {MARK}\n[tool.ruff]\nline-length = 100\n",
    "app/core.py": f'"""Core {MARK}."""\n\nTOKEN = "{MARK}"\n\n\ndef add(a, b):\n    # {MARK}\n    return a + b\n',
    "tests/test_core.py": f"from app.core import add\n\n\ndef test_{MARK}():\n    assert add(1, 2) == 3\n",
    ".env.example": f"API_TOKEN={MARK}\n",
}


def _git(root: Path, *args: str) -> None:
    subprocess.run([*GIT, *args], cwd=root, check=True, capture_output=True)


def test_run_has_no_text_of_the_repository(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    for rel, text in FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", f"first {MARK}")
    (root / "scripts/release.sh").unlink()  # the skill now names a file that is gone: its verdict quotes that commit
    _git(root, "commit", "-q", "-am", f"fix: drop the release script {MARK}")
    (root / "app/core.py").write_text(f"# {MARK} uncommitted\n", encoding="utf-8")

    run = run_scan(str(root), ref="working-copy", history_points=0, runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")

    leaks = {}
    for f in sorted(run.rglob("*")):
        if f.is_file():
            text = f.read_text(encoding="utf-8", errors="ignore")
            if MARK in text.lower():
                i = text.lower().index(MARK)
                leaks[f.name] = text[max(0, i - 80) : i + 40]
    assert not leaks, leaks
