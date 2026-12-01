"""Render the single-file HTML: static mode (report embedded) or app mode (data fetched from the local server)."""

from __future__ import annotations

import json
import re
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


def _guide(base: str) -> str:
    """The Guide's sections (guide.html) with this server's address in the examples."""
    return Path(__file__).with_name("guide.html").read_text(encoding="utf-8").replace("__BASE__", escape(base))


def render_guide(base: str) -> str:
    """The Guide for a coding agent's curl: the text of its tabs, the same a person reads in the app, and nothing else:
    no styles, no script, no diagram (a section marked data-agent="no"), so the text starts at the top. A browser is
    sent to the app instead (serve.py). `base` is this server as the client reached it."""
    body = re.sub(r'<section[^>]*data-agent="no".*?</section>\s*', "", _guide(base), flags=re.S)
    body = re.sub(r"\A\s*<!--.*?-->\s*", "", body, flags=re.S)
    head = '<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>Guide · SDLC 360°</title></head>\n<body>\n'
    app = f"{escape(base)}/#guide"
    return f'{head}<p>SDLC 360° guide. A person sees it in the app at <a href="{app}">{app}</a>.</p>\n{body}</body>\n</html>\n'


BRAND = Path(__file__).with_name("brand.html")  # never in the repository: a deployment puts it there (SDLC360_BRAND)


def brand() -> str:
    """The deployer's mark at the left of the header (its own styles included), or nothing."""
    return BRAND.read_text(encoding="utf-8") if BRAND.is_file() else ""


def render_app(base: str = "") -> str:
    """The app. `base` is this server as the browser reached it, for the examples on its Guide page."""
    page = _template().replace("__TITLE__", "SDLC 360°").replace('/*__MODE__*/"static"', '"app"').replace("<!--__GUIDE__-->", _guide(base))
    page = page.replace("<!--__BRAND__-->", brand())
    if not hosting.cloud():
        return page
    return page.replace("/*__HOSTED__*/false", "true").replace("/*__GIT_HOSTS__*/[]", json.dumps(list(hosting.git_hosts())))
