"""Corpus analysis. Deterministic, no LLM reads any post.

Produces plain Python structures (counts, terms, weights, story titles) that
build.py serialises through a field whitelist.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

from .clean import analysis_text, tokenize
from .collect import Corpus
from .terms import GROUPS, QUERY_STOPWORDS, TERMS, TERMS_BY_KEY

N_TOPICS = 10
TOP_TOPIC_TERMS = 15
TOP_DISTINCT = 25
HANDLE_SCRUB_MAX_DF = 50   # handles that are rarer than this as tokens are scrubbed
VADER_POS, VADER_NEG = 0.05, -0.05
# Distinctive terms compare these two groups only. Pay per crawl is left out
# on purpose: its sample (single-digit stories) is too small for the method.
DISTINCTIVE_GROUPS = ("llms_txt", "ai_crawlers")
DISTINCTIVE_EXCLUDED = {"pay_per_crawl": "sample too small"}
# A term is listed for a group only if it occurs in at least this many
# different threads within that group, so one thread cannot top a column.
DISTINCTIVE_MIN_THREADS = 3

TONE_NOTE = ("VADER scores the tone of the wording, not the writer's stance. "
             "A sarcastic or technical comment can score positive while opposing "
             "the thing it discusses, and a supportive one can score negative.")


@dataclass
class Doc:
    kind: str            # "story" | "comment"
    sid: int
    groups: frozenset
    terms: frozenset
    quarter: str
    text: str            # cleaned, lowercased, for tokenizing
    tone_text: str       # cleaned, case kept, for VADER


def quarter_of(ts: int) -> str:
    d = datetime.fromtimestamp(ts, tz=timezone.utc)
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


def quarter_range(start: int, end: int) -> list[str]:
    s = datetime.fromtimestamp(start, tz=timezone.utc)
    e = datetime.fromtimestamp(end, tz=timezone.utc)
    out, y, q = [], s.year, (s.month - 1) // 3 + 1
    while (y, q) <= (e.year, (e.month - 1) // 3 + 1):
        out.append(f"{y}-Q{q}")
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    return out


def load_stopwords() -> set[str]:
    path = Path(__file__).with_name("stopwords.txt")
    words = {w.strip().lower() for w in path.read_text().splitlines()
             if w.strip() and not w.startswith("#")}
    return words | set(ENGLISH_STOP_WORDS) | QUERY_STOPWORDS


def build_docs(corpus: Corpus) -> list[Doc]:
    docs = []
    for s in corpus.stories.values():
        groups = frozenset(TERMS_BY_KEY[t].group for t in s.terms)
        raw = f"{s.title}\n{s.text}".strip()
        docs.append(Doc("story", s.sid, groups, frozenset(s.terms), quarter_of(s.created),
                        analysis_text(raw), _tone_text(raw)))
    for c in corpus.comments:
        s = corpus.stories[c.sid]
        groups = frozenset(TERMS_BY_KEY[t].group for t in s.terms)
        docs.append(Doc("comment", c.sid, groups, frozenset(s.terms), quarter_of(c.created),
                        analysis_text(c.text), _tone_text(c.text)))
    return docs


_QUOTE_LINE = re.compile(r"(^|\n)\s*>[^\n]*")
_URL = re.compile(r"(https?://|www\.)\S+", re.I)


def _tone_text(t: str) -> str:
    return _URL.sub(" ", _QUOTE_LINE.sub("\n", t)).strip()


class Vocab:
    """Tokenizer with stopwords and username scrubbing."""

    def __init__(self, docs: list[Doc], handles: set[str]):
        self.stop = load_stopwords()
        df = Counter()
        for d in docs:
            df.update(set(tokenize(d.text)))
        scrub = set()
        for h in handles:
            h = h.lower()
            # A handle that is also an everyday word ("data", "rust") is common
            # as a token and kept; rare handle-shaped tokens are dropped.
            if df.get(h, 0) < HANDLE_SCRUB_MAX_DF or not h.isalpha():
                scrub.add(h)
        self.scrub = scrub
        self.scrubbed_occurrences = sum(df[h] for h in scrub if h in df)

    def unigrams(self, text: str) -> list[str]:
        return [t for t in tokenize(text) if t not in self.stop and t not in self.scrub]

    def uni_bi(self, text: str) -> list[str]:
        u = self.unigrams(text)
        return u + [f"{a} {b}" for a, b in zip(u, u[1:]) if a != b]


# ---------------------------------------------------------------- tone

def tone(docs: list[Doc], quarters: list[str]) -> dict:
    sia = SentimentIntensityAnalyzer()
    by_group = {g: Counter() for g in GROUPS}
    sums = {g: 0.0 for g in GROUPS}
    by_gq = {g: {q: Counter() for q in quarters} for g in GROUPS}
    for d in docs:
        c = sia.polarity_scores(d.tone_text)["compound"] if d.tone_text else 0.0
        label = "positive" if c >= VADER_POS else "negative" if c <= VADER_NEG else "neutral"
        for g in d.groups:
            by_group[g][label] += 1
            sums[g] += c
            if d.quarter in by_gq[g]:
                by_gq[g][d.quarter][label] += 1
    out = {"note": TONE_NOTE, "thresholds": [VADER_NEG, VADER_POS], "groups": {}}
    for g in GROUPS:
        n = sum(by_group[g].values())
        out["groups"][g] = {
            "n": n,
            "negative": by_group[g]["negative"],
            "neutral": by_group[g]["neutral"],
            "positive": by_group[g]["positive"],
            "mean_compound": round(sums[g] / n, 4) if n else None,
            "by_quarter": [
                {"quarter": q, **{k: by_gq[g][q][k] for k in ("negative", "neutral", "positive")}}
                for q in quarters
            ],
        }
    return out


# ---------------------------------------------------------------- topics

def topics(docs: list[Doc], vocab: Vocab, stories: dict) -> dict:
    texts = [d.text for d in docs]
    n_docs = len(docs)
    min_df = 5 if n_docs >= 200 else 1
    vec = TfidfVectorizer(analyzer=vocab.uni_bi, min_df=min_df, max_df=0.5,
                          sublinear_tf=True)
    X = vec.fit_transform(texts)
    k = min(N_TOPICS, max(1, X.shape[1] - 1), max(1, n_docs - 1))
    nmf = NMF(n_components=k, init="nndsvd", random_state=0, max_iter=800)
    W = nmf.fit_transform(X)
    H = nmf.components_
    feats = np.array(vec.get_feature_names_out())

    row = W.sum(axis=1, keepdims=True)
    Wn = np.divide(W, row, out=np.zeros_like(W), where=row > 0)
    dominant = np.where(row[:, 0] > 0, W.argmax(axis=1), -1)

    group_idx = {g: [i for i, d in enumerate(docs) if g in d.groups] for g in GROUPS}
    story_rows = [i for i, d in enumerate(docs) if d.kind == "story"]

    out = []
    for t in range(k):
        order = H[t].argsort()[::-1][:TOP_TOPIC_TERMS]
        top_w = H[t][order]
        scale = top_w[0] if len(top_w) and top_w[0] > 0 else 1.0
        share = {}
        for g, idx in group_idx.items():
            share[g] = round(float(Wn[idx, t].mean()), 4) if idx else None
        # Story titles that load most on this topic (titles are publishable).
        srows = sorted(story_rows, key=lambda i: -Wn[i, t])[:5]
        titles = [stories[docs[i].sid].title for i in srows if Wn[i, t] > 0.3]
        out.append({
            "id": t + 1,
            "terms": [{"term": str(feats[j]), "weight": round(float(w / scale), 4)}
                      for j, w in zip(order, top_w) if w > 0],
            "dominant_docs": int((dominant == t).sum()),
            "group_share": share,
            "example_titles": titles,
        })
    out.sort(key=lambda x: -x["dominant_docs"])
    for i, tpc in enumerate(out, 1):
        tpc["id"] = i
    return {
        "k": k,
        "vocabulary_size": int(X.shape[1]),
        "docs": n_docs,
        "params": {"min_df": min_df, "max_df": 0.5, "ngrams": "1-2", "tfidf": "sublinear",
                   "init": "nndsvd", "random_state": 0},
        "topics": out,
        "no_topic_docs": int((dominant == -1).sum()),
    }


# ---------------------------------------------------------------- timeline

def timeline(docs: list[Doc], corpus: Corpus, quarters: list[str]) -> dict:
    g_story = {g: Counter() for g in GROUPS}
    g_comment = {g: Counter() for g in GROUPS}
    t_story = {t.key: Counter() for t in TERMS}
    for d in docs:
        for g in d.groups:
            (g_story if d.kind == "story" else g_comment)[g][d.quarter] += 1
        if d.kind == "story":
            for t in d.terms:
                t_story[t][d.quarter] += 1
    partial = quarter_of(corpus.end)
    return {
        "quarters": quarters,
        "partial_quarter": partial,
        "groups": {g: {"stories": [g_story[g][q] for q in quarters],
                       "comments": [g_comment[g][q] for q in quarters]} for g in GROUPS},
        "terms": {t: [t_story[t][q] for q in quarters] for t in t_story},
    }


# ---------------------------------------------------------------- distinctive

def distinctive(docs: list[Doc], vocab: Vocab, min_count: int = 5,
                min_threads: int = DISTINCTIVE_MIN_THREADS) -> dict:
    """Log-odds ratio with an informative Dirichlet prior (Monroe, Colaresi &
    Quinn 2008), llms.txt vs. the AI crawlers group. Only documents in one of
    those two groups take part, and they also form the prior. A document in
    both groups counts on the "this group" side of each comparison. A term is
    listed for a group only if it occurs in `min_threads` different threads
    of that group; z-scores and the prior are unaffected by this filter."""
    excluded = [{"group": g, "reason": why,
                 "stories": sum(d.kind == "story" and g in d.groups for d in docs),
                 "comments": sum(d.kind == "comment" and g in d.groups for d in docs)}
                for g, why in DISTINCTIVE_EXCLUDED.items()]
    docs = [d for d in docs if d.groups & set(DISTINCTIVE_GROUPS)]
    counts = {g: Counter() for g in DISTINCTIVE_GROUPS}
    total = Counter()
    doc_counts = []
    for d in docs:
        c = Counter(vocab.unigrams(d.text))
        doc_counts.append(c)
        total.update(c)
    threads = {g: defaultdict(set) for g in DISTINCTIVE_GROUPS}   # word -> thread ids
    for d, c in zip(docs, doc_counts):
        for g in d.groups & set(DISTINCTIVE_GROUPS):
            counts[g].update(c)
            for w in c:
                threads[g][w].add(d.sid)
    vocab_words = [w for w, n in total.items() if n >= min_count]
    a0 = sum(total[w] for w in vocab_words)
    out = {}
    for g in DISTINCTIVE_GROUPS:
        rest = Counter()   # documents in the other group and not in this one
        for d, c in zip(docs, doc_counts):
            if g not in d.groups:
                rest.update(c)
        ni = sum(counts[g][w] for w in vocab_words)
        nj = sum(rest[w] for w in vocab_words)
        rows = []
        for w in vocab_words:
            if len(threads[g][w]) < min_threads:
                continue
            a = total[w]
            yi, yj = counts[g][w], rest[w]
            if ni == 0 or nj == 0:
                continue
            li = math.log((yi + a) / (ni + a0 - yi - a))
            lj = math.log((yj + a) / (nj + a0 - yj - a))
            z = (li - lj) / math.sqrt(1 / (yi + a) + 1 / (yj + a))
            rows.append((z, w, yi, yj))
        rows.sort(reverse=True)
        out[g] = {
            "tokens": ni,
            "terms": [{"term": w, "z": round(z, 3), "count": yi,
                       "per_10k": round(1e4 * yi / ni, 2) if ni else 0,
                       "rest_per_10k": round(1e4 * yj / nj, 2) if nj else 0}
                      for z, w, yi, yj in rows[:TOP_DISTINCT] if yi > 0],
        }
    return {"method": "log-odds ratio, informative Dirichlet prior; llms.txt vs. AI crawlers group",
            "min_count": min_count, "min_threads": min_threads, "groups": out, "excluded": excluded}


# ---------------------------------------------------------------- coverage

def coverage(docs: list[Doc], corpus: Corpus) -> dict:
    n_docs = len(docs)
    stories = corpus.stories
    per_term = []
    for t in TERMS:
        st = corpus.term_stats[t.key]
        sids = [s.sid for s in stories.values() if t.key in s.terms]
        n_comments = sum(stories[s].kept_comments for s in sids)
        per_term.append({
            "term": t.key, "label": t.label, "group": t.group,
            "algolia_hits": st.algolia_hits, "kept_stories": st.kept,
            "url_only_excluded": st.url_only, "rejected": st.rejected,
            "rejected_breakdown": dict(st.near_miss.most_common()),
            "comments": n_comments,
            "share_of_corpus": round((len(sids) + n_comments) / n_docs, 4) if n_docs else 0,
        })
    per_group = []
    for g, label in GROUPS.items():
        gd = [d for d in docs if g in d.groups]
        per_group.append({
            "group": g, "label": label,
            "stories": sum(d.kind == "story" for d in gd),
            "comments": sum(d.kind == "comment" for d in gd),
            "share_of_corpus": round(len(gd) / n_docs, 4) if n_docs else 0,
        })
    overlap = Counter()
    for s in stories.values():
        gs = tuple(sorted({TERMS_BY_KEY[t].group for t in s.terms}))
        overlap[gs] += 1
    threads = []
    ranked = sorted(stories.values(), key=lambda s: (-(s.kept_comments + 1), -s.created))
    for i, s in enumerate(ranked, 1):
        threads.append({
            "label": f"T{i}",
            "title": s.title,
            "quarter": quarter_of(s.created),
            "groups": sorted({TERMS_BY_KEY[t].group for t in s.terms}),
            "terms": sorted(s.terms),
            "comments_total": s.total_comments,
            "comments_kept": s.kept_comments,
            "share_of_corpus": round((s.kept_comments + 1) / n_docs, 5) if n_docs else 0,
        })
    top10 = sum(t["share_of_corpus"] for t in threads[:10])
    return {
        "documents": n_docs,
        "stories": len(stories),
        "comments": len(corpus.comments),
        "comment_cap": corpus.comment_cap,
        "threads_capped": sum(s.total_comments > corpus.comment_cap for s in stories.values()),
        "comments_dropped_by_cap": sum(max(0, s.total_comments - s.kept_comments) for s in stories.values()),
        "top10_thread_share": round(top10, 4),
        "terms": per_term,
        "groups": per_group,
        "overlap": [{"groups": list(k), "stories": v} for k, v in sorted(overlap.items(), key=lambda x: -x[1])],
        "threads": threads,
    }


def analyze(corpus: Corpus) -> dict:
    docs = build_docs(corpus)
    vocab = Vocab(docs, corpus.handles)
    quarters = quarter_range(corpus.start, corpus.end)
    return {
        "docs": docs,   # in-memory only; build.py does not serialise this
        "vocab": vocab,
        "timeline": timeline(docs, corpus, quarters),
        "tone": tone(docs, quarters),
        "topics": topics(docs, vocab, corpus.stories),
        "distinctive": distinctive(docs, vocab),
        "coverage": coverage(docs, corpus),
    }
