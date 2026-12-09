"""Collect -> analyse -> write aggregates. Raw text stays in memory.

    python -m hnreading.pipeline --out site/data
    python -m hnreading.check site/data/aggregates.json   # structure check only
"""
from __future__ import annotations

import argparse
import logging
from datetime import datetime, timezone
from pathlib import Path

from . import analyze, build, collect


def _date(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", type=_date, default=collect.DEFAULT_START, help="YYYY-MM-DD (default 2023-01-01)")
    ap.add_argument("--until", type=_date, default=None, help="YYYY-MM-DD (default now)")
    ap.add_argument("--cap", type=int, default=collect.COMMENT_CAP, help="max comments per thread")
    ap.add_argument("--pause", type=float, default=1.0, help="seconds between API requests")
    ap.add_argument("--out", type=Path, required=True, help="directory for aggregates.json")
    a = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    corpus = collect.collect(a.since, a.until, a.cap, collect.Client(pause=a.pause))
    if not corpus.stories:
        raise SystemExit("no matching stories found; nothing to publish")
    res = analyze.analyze(corpus)
    out = build.assemble(corpus, res)
    build.check_privacy(out, corpus, res["vocab"].scrub)
    path = build.write(out, a.out)
    cov = out["coverage"]
    logging.info("wrote %s: %d stories, %d comments, %d topics",
                 path, cov["stories"], cov["comments"], out["topics"]["k"])


if __name__ == "__main__":
    main()
