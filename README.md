# HN crawler-files reading tool

A tool for exploring how Hacker News talks about AI crawlers and the files
websites use to manage them. It collects matching stories and a capped sample
of their comments, computes aggregate statistics, and publishes a plain D3
dashboard. It does not draw conclusions, and no language model reads the posts.

## Term groups

Each group is kept separate. A story that matches several groups counts in each one.

| Group | Algolia queries (quoted) | Exact-match rule applied afterwards |
|---|---|---|
| llms.txt | `"llms.txt"` | `llms.txt`, any case (`llms-full.txt` alone doesn't count) |
| AI crawlers / robots.txt / bots | `"AI crawlers"`, `"robots.txt" AI`, `"GPTBot"`, `"ClaudeBot"` | `AI crawler(s)`; `robots.txt` **and** the whole word `AI` (case-sensitive); `GPTBot`; `ClaudeBot` (spelled exactly, so Clawdbot and Moltbot are rejected) |
| Pay per crawl | `"pay per crawl"` | `pay per crawl` or `pay-per-crawl` |

Algolia search is typo-tolerant. Every hit is re-checked against the story's
title and text, and hits that fail are counted as "rejected" in the coverage
panel. Hits where the term appears only in the story's link are excluded and
counted as "URL only".

## What gets collected

- Stories from 2023-01-01 to the time of the run that pass the exact-match filter.
- Each story's comment tree, fetched from `/api/v1/items/<id>`. Deleted and dead
  comments are dropped. Threads with more than 50 comments are sampled down to
  50 at random, seeded by thread, so runs are reproducible.
- At least 1 second between requests, with backoff on errors.

## Privacy

- Usernames, URLs, points and IDs are dropped at ingest. Author handles are
  briefly held in memory, only to scrub them out of the analysis vocabulary.
- Raw text is never stored. Collection and analysis run in one GitHub Actions
  job, and only `aggregates.json` leaves it.
- `aggregates.json` contains counts, terms, weights and story titles. Every run
  passes `hnreading/build.py`'s privacy check before anything is uploaded.
  The check rejects forbidden keys, URL-like strings, scrubbed handles in
  published terms, and any 8-word run of comment text.
- The dashboard has no links to HN, no export and no download button. The JSON
  file the page loads is public, but it holds only the aggregates above.
- Post text is data. It is tokenised and counted, never executed and never
  given to an LLM, and nothing in it is followed as an instruction.

## Analysis

- **Tone:** vaderSentiment compound score per document. *Tone is not stance.*
- **Topics:** one TF-IDF + NMF model (k = 10) over all documents, with an
  aggressive stopword list (`hnreading/stopwords.txt` plus scikit-learn's
  English list plus the search terms). "user agent", "user-agent" and
  "useragent" are merged into one token, `user_agent`, before topics and
  distinctive terms, so they stay apart from "agent". The dashboard shows raw top terms
  first. Hand-written labels can be added to `site/labels.json`, for example
  `{"topics": {"1": "server load"}}`, and appear after the terms.
- **Timeline:** stories and comments per quarter, per group and per term.
- **Distinctive terms:** log-odds ratio with an informative Dirichlet prior
  (Monroe et al. 2008), llms.txt vs. the AI crawlers group. A term is listed
  only if it appears in at least 3 different threads within that group. Pay per
  crawl is excluded because its sample is too small; the dashboard states its
  counts.
- **Coverage:** counts per term and per group, group overlap, and each thread's
  share of the corpus.

## Running it

GitHub: **Actions → Collect and deploy → Run workflow**, then pick a mode:

- `full` (about 10–20 min): collects, analyses, runs the privacy check, saves
  `aggregates.json` as a 90-day workflow artifact, and deploys to Pages.
- `site-only` (about 1 min): no collection. It downloads the `aggregates`
  artifact from the most recent full run and redeploys the dashboard with the
  current `site/` files. Use this to iterate on the design. When the artifact
  expires after 90 days, run `full` again.

Locally:

```bash
pip install -r requirements.txt
python -m pytest -q
python -m hnreading.pipeline --out site/data            # full collection
python -m hnreading.pipeline --since 2025-10-01 --out site/data   # shorter window
python -m http.server -d site 8000                     # then open localhost:8000
```

`site/data/` is gitignored, so generated data is never committed.

## Layout

```
hnreading/terms.py      term groups and exact-match rules
hnreading/collect.py    Algolia client, comment cap
hnreading/clean.py      HTML/URL/mention stripping, tokenizer
hnreading/analyze.py    tone, topics, timeline, distinctive terms, coverage
hnreading/build.py      whitelisted output and privacy checks
hnreading/pipeline.py   CLI entry point
site/                   static D3 dashboard (D3 v7 vendored)
tests/                  offline tests with a fake Algolia client
```
