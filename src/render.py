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


def _guide(base: str) -> str:
    """The Guide's sections (guide.html) with this server's address in the examples."""
    return Path(__file__).with_name("guide.html").read_text(encoding="utf-8").replace("__BASE__", escape(base))


GUIDE_HEADER = """<header class="brand">
  <a class="logo" href="/#guide"><b>SDLC 360°:</b><span class="what">AI-readiness of a project repo</span></a>
  <span class="spacer"></span><a class="bbtn" href="/#guide" style="text-decoration:none">Open in the app</a>
</header>
"""


def render_guide(base: str) -> str:
    """The Guide for a coding agent's curl: the app's head (styles, theme), every section in a row, no script, so it
    reads the same text a person sees on the Guide page of the app. `base` is this server as the client reached it."""
    head = _template().split("</head>", 1)[0].replace("__TITLE__", "Guide · SDLC 360°")
    return f'{head}</head>\n<body class="guide">\n{GUIDE_HEADER}<main class="guide-main">\n{_guide(base)}</main>\n</body>\n</html>\n'


def render_app(base: str = "") -> str:
    """The app. `base` is this server as the browser reached it, for the examples on its Guide page."""
    page = _template().replace("__TITLE__", "SDLC 360°").replace('/*__MODE__*/"static"', '"app"').replace("<!--__GUIDE__-->", _guide(base))
    if not hosting.cloud():
        return page
    return page.replace("/*__HOSTED__*/false", "true").replace("/*__GIT_HOSTS__*/[]", json.dumps(list(hosting.git_hosts())))
