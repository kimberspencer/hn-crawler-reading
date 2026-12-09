"""Serialise analysis results to the one file the dashboard reads.

Only fields named here are written. Then the result is checked: no
usernames, URLs, IDs, post bodies or comment text may appear in it.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .collect import Corpus
from .terms import GROUP_SHORT, GROUPS, TERMS

FORBIDDEN_KEYS = {"author", "url", "id", "objectID", "story_id", "parent_id", "points",
                  "text", "story_text", "comment_text", "user", "username", "handle"}
FORBIDDEN_SUBSTR = re.compile(r"https?://|www\.|ycombinator|item\?id=", re.I)
_URL = re.compile(r"(https?://|www\.)\S+", re.I)
NGRAM = 8


class PrivacyError(AssertionError):
    pass


def _title(t: str) -> str:
    return re.sub(r"\s+", " ", _URL.sub("", t)).strip()


def assemble(corpus: Corpus, res: dict) -> dict:
    cov = res["coverage"]
    tp = res["topics"]
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "range": {
            "start": datetime.fromtimestamp(corpus.start, tz=timezone.utc).strftime("%Y-%m-%d"),
            "end": datetime.fromtimestamp(corpus.end, tz=timezone.utc).strftime("%Y-%m-%d"),
        },
        "groups": [{"key": g, "label": l, "short": GROUP_SHORT[g]} for g, l in GROUPS.items()],
        "terms": [{"key": t.key, "label": t.label, "group": t.group, "query": t.query} for t in TERMS],
        "privacy": {
            "handle_tokens_scrubbed": res["vocab"].scrubbed_occurrences,
        },
        "timeline": {
            "quarters": res["timeline"]["quarters"],
            "partial_quarter": res["timeline"]["partial_quarter"],
            "groups": res["timeline"]["groups"],
            "terms": res["timeline"]["terms"],
        },
        "tone": {
            "note": res["tone"]["note"],
            "thresholds": res["tone"]["thresholds"],
            "groups": {g: {k: v[k] for k in ("n", "negative", "neutral", "positive",
                                              "mean_compound", "by_quarter")}
                       for g, v in res["tone"]["groups"].items()},
        },
        "topics": {
            "k": tp["k"], "docs": tp["docs"], "vocabulary_size": tp["vocabulary_size"],
            "no_topic_docs": tp["no_topic_docs"], "params": tp["params"],
            "topics": [{
                "topic": t["id"],
                "terms": [{"term": x["term"], "weight": x["weight"]} for x in t["terms"]],
                "dominant_docs": t["dominant_docs"],
                "group_share": t["group_share"],
                "example_titles": [_title(x) for x in t["example_titles"]],
            } for t in tp["topics"]],
        },
        "distinctive": {
            "method": res["distinctive"]["method"],
            "min_count": res["distinctive"]["min_count"],
            "min_threads": res["distinctive"]["min_threads"],
            "groups": {g: {"tokens": v["tokens"],
                           "terms": [{k: x[k] for k in ("term", "z", "count", "per_10k", "rest_per_10k")}
                                     for x in v["terms"]]}
                       for g, v in res["distinctive"]["groups"].items()},
            "excluded": [{k: x[k] for k in ("group", "stories", "comments", "reason")}
                         for x in res["distinctive"]["excluded"]],
        },
        "coverage": {
            **{k: cov[k] for k in ("documents", "stories", "comments", "comment_cap",
                                   "threads_capped", "comments_dropped_by_cap",
                                   "top10_thread_share", "groups", "overlap")},
            "terms": [{k: x[k] for k in ("term", "label", "group", "algolia_hits", "kept_stories",
                                          "url_only_excluded", "rejected", "rejected_breakdown",
                                          "comments", "share_of_corpus")} for x in cov["terms"]],
            "threads": [{"label": x["label"], "title": _title(x["title"]), "quarter": x["quarter"],
                         "groups": x["groups"], "terms": x["terms"],
                         "comments_total": x["comments_total"], "comments_kept": x["comments_kept"],
                         "share_of_corpus": x["share_of_corpus"]} for x in cov["threads"]],
        },
    }


def _walk(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield ("key", k, path)
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v, f"{path}[]")
    elif isinstance(obj, str):
        yield ("str", obj, path)


def _ngrams(text: str, n: int = NGRAM) -> set[tuple]:
    w = re.findall(r"\w+", text.lower())
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def check_structure(out: dict) -> None:
    """Checks that need only the output file (also run by CI on downloaded artifacts)."""
    for kind, val, path in _walk(out):
        if kind == "key" and val in FORBIDDEN_KEYS:
            raise PrivacyError(f"forbidden key {val!r} at {path}")
        if kind == "str" and FORBIDDEN_SUBSTR.search(val):
            raise PrivacyError(f"URL-like string at {path}")


def check_privacy(out: dict, corpus: Corpus, scrub: set[str]) -> None:
    """Full check against the in-memory corpus."""
    check_structure(out)
    published_terms = set()
    for t in out["topics"]["topics"]:
        published_terms.update(x["term"] for x in t["terms"])
    for g in out["distinctive"]["groups"].values():
        published_terms.update(x["term"] for x in g["terms"])
    for term in published_terms:
        for part in term.split():
            if part in scrub:
                raise PrivacyError("a scrubbed username reached the published terms")
    comment_grams = set()
    for c in corpus.comments:
        comment_grams |= _ngrams(c.text)
    title_paths = (".example_titles", ".title")
    for kind, val, path in _walk(out):
        if kind == "str" and not path.endswith(title_paths) and _ngrams(val) & comment_grams:
            raise PrivacyError(f"comment text found at {path}")


def write(out: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / "aggregates.json"
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    return p
