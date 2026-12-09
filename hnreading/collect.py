"""Collect matching stories and their comments from the Algolia HN Search API.

Everything returned by the API is treated as data. Text is kept in memory
only, is never executed or interpreted, and is handed to tokenizers alone.

Usernames, URLs, points and parent links are dropped at ingest. Author
handles are gathered into a set for one purpose: scrubbing them out of the
analysis vocabulary so they cannot surface as "terms". That set is never
written anywhere.
"""
from __future__ import annotations

import logging
import random
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

import requests

from .clean import plain_text
from .terms import TERMS, Term, near_miss_label

log = logging.getLogger(__name__)

API = "https://hn.algolia.com/api/v1"
MAX_HITS = 1000           # Algolia's hard cap per query
DEFAULT_START = datetime(2023, 1, 1, tzinfo=timezone.utc)
COMMENT_CAP = 50


@dataclass
class Story:
    sid: int
    title: str
    text: str
    created: int
    terms: set[str] = field(default_factory=set)
    total_comments: int = 0
    kept_comments: int = 0


@dataclass
class Comment:
    sid: int
    text: str
    created: int


@dataclass
class TermStats:
    algolia_hits: int = 0
    kept: int = 0
    url_only: int = 0
    rejected: int = 0
    near_miss: Counter = field(default_factory=Counter)


@dataclass
class Corpus:
    start: int
    end: int
    stories: dict[int, Story]
    comments: list[Comment]
    term_stats: dict[str, TermStats]
    handles: set[str]            # in-memory only, used to scrub vocabulary
    comment_cap: int


class Client:
    def __init__(self, pause: float = 1.0, session: requests.Session | None = None):
        self.pause = pause
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = "hn-reading-research/1.0 (aggregate text analysis)"
        self._last = 0.0
        self.requests = 0

    def get(self, path: str, params: dict | None = None) -> dict:
        for attempt in range(6):
            wait = self.pause - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.requests += 1
            try:
                r = self.session.get(f"{API}/{path}", params=params, timeout=60)
            except requests.RequestException as e:
                log.warning("request error %s (attempt %d)", e, attempt + 1)
            else:
                if r.status_code == 200:
                    return r.json()
                if r.status_code == 404:
                    return {}
                log.warning("HTTP %s on %s (attempt %d)", r.status_code, path, attempt + 1)
            time.sleep(min(60, 2 ** (attempt + 1)))
        raise RuntimeError(f"giving up on {path}")


def search_window(client: Client, query: str, start: int, end: int) -> list[dict]:
    """All story hits for `query` in [start, end). Splits the window when
    Algolia's 1000-hit cap would truncate results."""
    params = {
        "query": query,
        "tags": "story",
        "hitsPerPage": MAX_HITS,
        "numericFilters": f"created_at_i>={start},created_at_i<{end}",
    }
    data = client.get("search_by_date", params)
    n = data.get("nbHits", 0)
    if n >= MAX_HITS and end - start > 3600:
        mid = (start + end) // 2
        return search_window(client, query, start, mid) + search_window(client, query, mid, end)
    return data.get("hits", [])


def classify(term: Term, title: str, text: str, url: str) -> str:
    """'match' if the exact term is in title or text; 'url_only' if it is only
    in the link; otherwise 'rejected'."""
    body = f"{title}\n{text}"
    if term.matches(body):
        return "match"
    if term.matches(f"{body}\n{url}"):
        return "url_only"
    return "rejected"


def flatten_comments(node: dict) -> list[dict]:
    out = []
    stack = list(node.get("children") or [])
    while stack:
        c = stack.pop()
        stack.extend(c.get("children") or [])
        if c.get("type") == "comment" and c.get("text") and c.get("author"):
            out.append(c)
    return out


def cap_comments(sid: int, comments: list, cap: int) -> list:
    if len(comments) <= cap:
        return list(comments)
    return random.Random(sid).sample(comments, cap)


def collect(start: datetime = DEFAULT_START, end: datetime | None = None,
            cap: int = COMMENT_CAP, client: Client | None = None) -> Corpus:
    client = client or Client()
    end = end or datetime.now(timezone.utc)
    s, e = int(start.timestamp()), int(end.timestamp())

    stories: dict[int, Story] = {}
    stats = {t.key: TermStats() for t in TERMS}

    for term in TERMS:
        hits = search_window(client, term.query, s, e)
        st = stats[term.key]
        seen = set()
        for h in hits:
            sid = int(h["objectID"])
            if sid in seen:
                continue
            seen.add(sid)
            st.algolia_hits += 1
            title = plain_text(h.get("title") or "")
            text = plain_text(h.get("story_text") or "")
            verdict = classify(term, title, text, h.get("url") or "")
            if verdict == "match":
                st.kept += 1
                story = stories.get(sid)
                if story is None:
                    story = stories[sid] = Story(sid, title, text, int(h["created_at_i"]))
                story.terms.add(term.key)
            elif verdict == "url_only":
                st.url_only += 1
            else:
                st.rejected += 1
                st.near_miss[near_miss_label(f"{title} {text}") or "no exact match"] += 1
        log.info("%s: %d hits, %d kept, %d url-only, %d rejected",
                 term.key, st.algolia_hits, st.kept, st.url_only, st.rejected)

    comments: list[Comment] = []
    handles: set[str] = set()
    for i, (sid, story) in enumerate(sorted(stories.items())):
        item = client.get(f"items/{sid}")
        if item.get("author"):
            handles.add(item["author"])
        flat = flatten_comments(item)
        for c in flat:
            handles.add(c["author"])
        kept = cap_comments(sid, sorted(flat, key=lambda c: c["id"]), cap)
        story.total_comments = len(flat)
        story.kept_comments = len(kept)
        for c in kept:
            comments.append(Comment(sid, plain_text(c["text"]), int(c["created_at_i"])))
        if (i + 1) % 50 == 0:
            log.info("fetched %d/%d threads", i + 1, len(stories))

    log.info("%d stories, %d comments, %d requests", len(stories), len(comments), client.requests)
    return Corpus(s, e, stories, comments, stats, handles, cap)
