"""Text cleaning. Pure string functions: no text is evaluated or rendered."""
from __future__ import annotations

import html
import re

_CODE = re.compile(r"<pre>.*?</pre>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_URL = re.compile(r"(https?://|www\.)\S+", re.I)
_MENTION = re.compile(r"@\w+")
_WS = re.compile(r"\s+")
# "user agent" (HTTP header / crawler identity) is kept apart from "agent"
# as in AI agents by merging its spellings into one token.
_USER_AGENT = re.compile(r"\buser[\s_-]?agents?\b")
_QUOTE_LINE = re.compile(r"(^|\n)\s*>[^\n]*")
_TOKEN = re.compile(r"[a-z][a-z0-9'_.-]*[a-z0-9]|[a-z]")


def plain_text(raw: str) -> str:
    """HN HTML -> plain text. Code blocks are dropped; paragraphs become newlines."""
    if not raw:
        return ""
    t = _CODE.sub(" ", raw)
    t = re.sub(r"<p>", "\n", t, flags=re.I)
    t = _TAG.sub(" ", t)
    t = html.unescape(t)
    return t.strip()


def analysis_text(text: str) -> str:
    """Text prepared for tokenizing: quoted lines (another commenter's words),
    URLs and @mentions removed, lowercased, and "user agent" / "user-agent" /
    "useragent" merged into the single token user_agent."""
    t = _QUOTE_LINE.sub("\n", text)
    t = _URL.sub(" ", t)
    t = _MENTION.sub(" ", t)
    t = _WS.sub(" ", t).strip().lower()
    return _USER_AGENT.sub("user_agent", t)


def tokenize(text: str) -> list[str]:
    toks = []
    for tok in _TOKEN.findall(text):
        tok = tok.strip("'.-_")
        if tok.endswith("'s"):
            tok = tok[:-2]
        if len(tok) >= 2 and not tok.replace(".", "").isdigit():
            toks.append(tok)
    return toks
