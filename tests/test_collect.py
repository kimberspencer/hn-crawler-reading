from hnreading import collect


def test_term_filter_and_stats(corpus):
    titles = {s.title for s in corpus.stories.values()}
    assert "Clawdbot is now Moltbot" not in titles
    assert "Who blocks OpenAI?" not in titles
    st = corpus.term_stats
    assert st["claudebot"].rejected == 1
    assert st["claudebot"].near_miss["clawdbot"] == 1
    assert st["gptbot"].url_only == 1
    assert st["gptbot"].kept == 1 and st["claudebot"].kept == 1
    # one story matched two terms; it is stored once with both
    s = next(s for s in corpus.stories.values() if s.title.startswith("Blocking GPTBot"))
    assert s.terms == {"gptbot", "claudebot"}


def test_cap_and_dead_filter(corpus):
    s = next(s for s in corpus.stories.values() if s.title.startswith("Blocking GPTBot"))
    assert s.total_comments == 81          # 80 + 1 nested reply, deleted one dropped
    assert s.kept_comments == 50
    per_thread = {}
    for c in corpus.comments:
        per_thread[c.sid] = per_thread.get(c.sid, 0) + 1
    assert max(per_thread.values()) <= 50


def test_cap_is_deterministic():
    items = list(range(200))
    a = collect.cap_comments(123, items, 50)
    b = collect.cap_comments(123, items, 50)
    c = collect.cap_comments(124, items, 50)
    assert a == b and a != c and len(a) == 50
    assert collect.cap_comments(1, [1, 2, 3], 50) == [1, 2, 3]


def test_window_splits_at_cap():
    calls = []

    class C:
        def get(self, path, params):
            lo, hi = [int(x) for x in __import__("re").findall(r"\d+", params["numericFilters"])]
            calls.append((lo, hi))
            n = 1500 if hi - lo > 50_000 else 10
            return {"nbHits": n, "hits": [{"objectID": f"{lo}-{i}"} for i in range(min(n, 1000))]}

    hits = collect.search_window(C(), "x", 0, 100_000)
    assert len(calls) == 3
    assert len(hits) == 20


def test_no_author_or_url_kept(corpus):
    for s in corpus.stories.values():
        assert not hasattr(s, "author") and not hasattr(s, "url")
    for c in corpus.comments:
        assert set(vars(c)) == {"sid", "text", "created"}
