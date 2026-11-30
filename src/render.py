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


GUIDE_CSS = """
body.guide{display:block;height:auto}
.guide-main{padding:12px 16px 24px;display:flex;flex-direction:column;gap:12px}
.guide-main p{margin:6px 0}.guide-main h1{margin-bottom:4px}.guide-main h3{margin-bottom:6px}
.guide-cols{display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media (max-width:1000px){.guide-cols{grid-template-columns:1fr}}
.guide-steps{margin:4px 0;padding-left:20px}.guide-steps li{margin:6px 0}
.guide-main .prompt-text{max-height:none;margin:6px 0}
.guide-main .cktab tbody tr{cursor:default}.guide-main .cktab tbody tr:hover td{background:none}
.guide-main .cktab td:nth-child(2) code{word-break:break-all}
"""


def render_guide(base: str) -> str:
    """How to use SDLC360, one page for a person and a coding agent. Its body (guide.html) sits under the app's own
    head, so it has the app's styles and theme; it has no script of its own, so a browser and curl read the same text.
    `base` is this server as the client reached it, for the examples."""
    head = _template().split("</style>", 1)[0].replace("__TITLE__", "Guide · SDLC 360°")
    body = Path(__file__).with_name("guide.html").read_text(encoding="utf-8").replace("__BASE__", escape(base))
    return f'{head}{GUIDE_CSS}</style>\n</head>\n<body class="guide">\n{body}</body>\n</html>\n'


def render_app() -> str:
    page = _template().replace("__TITLE__", "SDLC 360°").replace('/*__MODE__*/"static"', '"app"')
    if not hosting.cloud():
        return page
    return page.replace("/*__HOSTED__*/false", "true").replace("/*__GIT_HOSTS__*/[]", json.dumps(list(hosting.git_hosts())))
