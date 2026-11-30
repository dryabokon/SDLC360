"""Render the single-file HTML: static mode (report embedded) or app mode (data fetched from the local server)."""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

from . import hosting

TEMPLATE = Path(__file__).with_name("template.html")


def _template() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def _embed(obj) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")


def render_html(report: dict) -> str:
    return _template().replace("__TITLE__", escape(f"SDLC 360° · {report['repo']['source']}")).replace("/*__REPORT__*/null", _embed(report))


def render_guide(base: str) -> str:
    """How to use SDLC360, one plain page for a person and a coding agent: no script, so a browser and curl read the
    same text. `base` is this server as the client reached it, for the examples."""
    return Path(__file__).with_name("guide.html").read_text(encoding="utf-8").replace("__BASE__", escape(base))


def render_app() -> str:
    page = _template().replace("__TITLE__", "SDLC 360°").replace('/*__MODE__*/"static"', '"app"')
    if not hosting.cloud():
        return page
    return page.replace("/*__HOSTED__*/false", "true").replace("/*__GIT_HOSTS__*/[]", json.dumps(list(hosting.git_hosts())))
