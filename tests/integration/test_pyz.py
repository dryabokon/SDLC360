"""The scanner as one file: the app serves sdlc.pyz, an agent runs it on its own machine; the run stays there.

The app takes no run from outside (no /api/upload): it shows only what it assessed itself.
"""

import json
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from src import pack
from src.runner import self_version, target_of_run
from src.serve import make_handler

pytestmark = pytest.mark.integration


@pytest.fixture
def app(tmp_path):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(tmp_path / "runs", tmp_path / "cache"))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_the_same_checkout_gives_the_same_bytes():
    v = {"version": "t", "git_sha": "abc", "dirty": False}
    assert pack.build(v) == pack.build(v)  # one hash, one unpacked folder per version


def test_scan_on_the_machine_keeps_the_run_there(app, make_repo, tmp_path):
    root = make_repo({"README.md": "# Demo\n", "app.py": "print(1)\n"}, name="demo")
    with urllib.request.urlopen(app + "/sdlc.pyz", timeout=60) as r:
        data, sha = r.read(), r.headers["X-SHA256"]
    assert urllib.request.urlopen(app + "/sdlc.pyz.sha256").read().decode().split()[0] == sha
    pyz = tmp_path / "agent" / "sdlc.pyz"
    pyz.parent.mkdir()
    pyz.write_bytes(data)
    runs = tmp_path / "agent-runs"
    out = subprocess.run(
        [sys.executable, "-I", str(pyz), "scan", ".", "--ref", "working-copy", "--no-history", "--runs-dir", str(runs)],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=root,
    )
    assert out.returncode == 0, out.stderr[-2000:]
    run = Path(out.stdout.strip().splitlines()[-1])
    assert (run / "report.json").is_file() and run.parent == runs
    assert list(pyz.parent.iterdir()) == [pyz]  # nothing written next to it: the unpacked copy lives in the temp folder
    assert json.loads((run / "manifest.json").read_text(encoding="utf-8"))["tool"] == self_version()  # same_scanner holds
    assert json.loads(urllib.request.urlopen(app + "/api/projects").read()) == []  # the app got nothing


def test_an_old_run_sent_from_dot_is_listed_by_its_folder():
    assert target_of_run({"target": "."}, r"D:\src\demo") == r"D:\src\demo"
    assert target_of_run({"target": "owner/repo"}, "github.com/owner/repo") == "owner/repo"


def test_the_app_takes_no_run_from_outside(app):
    req = urllib.request.Request(app + "/api/upload", data=b'{"manifest": {}, "report": {"repo": {}}}', method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 404
