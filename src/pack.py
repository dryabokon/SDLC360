"""The scanner as one file, `sdlc.pyz`, served by the app: a person's coding agent downloads it and assesses the repository
on its own machine for that agent's own loop (`sdlc.pyz scan . --ref working-copy`, `handoff`); nothing is sent back.

A zip of `sdlc.py`, `src/` and `assessment/` that Python runs as it is. The code reads its own files from disk
(`assessment/...`), so the first start unpacks the zip into a folder named by its hash, and every later start of the
same version runs from there. `VERSION.json` inside says which commit of SDLC 360 it is: runs made with it are compared
like runs made by the app (`same_scanner`).
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = "VERSION.json"
STAMP = (2020, 1, 1, 0, 0, 0)  # fixed times: the same files give the same bytes, the same hash, one unpacked folder

MAIN = '''"""SDLC 360 scanner in one file. First start: unpacks itself into a folder named by its hash; then runs from there."""
import hashlib, os, runpy, sys, tempfile, zipfile
me = os.path.dirname(os.path.abspath(__file__))
with open(me, "rb") as f:
    digest = hashlib.sha256(f.read()).hexdigest()[:16]
home = os.path.join(tempfile.gettempdir(), "sdlc360", digest)
if not os.path.isfile(os.path.join(home, "sdlc.py")):
    part = home + ".%d" % os.getpid()
    zipfile.ZipFile(me).extractall(part)
    try:
        os.replace(part, home)
    except OSError:  # another start unpacked it first
        pass
sys.path.insert(0, home)
sys.argv[0] = os.path.join(home, "sdlc.py")
runpy.run_path(sys.argv[0], run_name="__main__")
'''


def _files() -> list[Path]:
    out = [ROOT / "sdlc.py"]
    out += [p for p in (ROOT / "src").rglob("*") if p.suffix in {".py", ".html"}]
    out += [p for p in (ROOT / "assessment").rglob("*") if p.is_file()]
    return sorted(p for p in out if "__pycache__" not in p.parts)


def build(version: dict) -> bytes:
    """The zip, in memory. `version`: what runner.self_version() says about this checkout."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:

        def put(name: str, data: bytes) -> None:
            info = zipfile.ZipInfo(name, STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)

        put("__main__.py", MAIN.encode("utf-8"))
        put(VERSION_FILE, json.dumps(version, sort_keys=True).encode("utf-8"))
        for p in _files():
            put(p.relative_to(ROOT).as_posix(), p.read_bytes())
    return buf.getvalue()


_CACHE: dict[str, tuple[bytes, str]] = {}


def pyz(version: dict) -> tuple[bytes, str]:
    """The zip and its sha256, built once per version of the checkout (a dirty one: once per start of the app)."""
    key = json.dumps(version, sort_keys=True)
    if key not in _CACHE:
        data = build(version)
        _CACHE.clear()
        _CACHE[key] = (data, hashlib.sha256(data).hexdigest())
    return _CACHE[key]


def packed_version() -> dict | None:
    """The VERSION.json this copy was unpacked with, or None when it runs from a checkout."""
    f = ROOT / VERSION_FILE
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
    except (OSError, ValueError):
        return None
