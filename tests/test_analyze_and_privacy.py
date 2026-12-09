import json

import pytest

from hnreading import analyze, build
from hnreading.clean import analysis_text, plain_text, tokenize


@pytest.fixture
def result(corpus):
    res = analyze.analyze(corpus)
    out = build.assemble(corpus, res)
    return corpus, res, out


def test_quarters():
    assert analyze.quarter_of(1704067200) == "2024-Q1"
    assert analyze.quarter_range(1704067200, 1719792000) == ["2024-Q1", "2024-Q2", "2024-Q3"]


def test_cleaning():
    t = plain_text("<p>Hi &amp; bye<pre><code>rm -rf</code></pre> see https://x.y/z")
    assert "rm -rf" not in t and "&" in t
    a = analysis_text("> quoted other person\nmy words @someone https://a.b")
    assert "quoted" not in a and "someone" not in a and "https" not in a
    assert tokenize("it's robots.txt, 2024 a") == ["it", "robots.txt"]


def test_user_agent_single_token():
    for raw in ["User-Agent: GPTBot", "spoofed user agents", "the useragent string",
                "User Agent", "user_agent header"]:
        toks = tokenize(analysis_text(raw))
        assert "user_agent" in toks, raw
        assert "agent" not in toks and "agents" not in toks and "user" not in toks, raw
    toks = tokenize(analysis_text("An AI agent read my user-agent docs"))
    assert toks.count("agent") == 1 and toks.count("user_agent") == 1
    # not merged across unrelated words
    assert "user_agent" not in tokenize(analysis_text("superuser agentic"))


def _doc(sid, groups, text, kind="comment"):
    return analyze.Doc(kind, sid, frozenset(groups), frozenset(), "2025-Q1", text, text)


def test_distinctive_min_threads():
    docs = []
    # llms.txt: one thread repeats "zebrafish"; "markdown" is spread over 3 threads
    docs += [_doc(1, {"llms_txt"}, "zebrafish zebrafish zebrafish server") for _ in range(10)]
    docs += [_doc(sid, {"llms_txt"}, "markdown markdown server") for sid in (2, 3, 4)]
    # AI crawlers group: threads 5-8
    docs += [_doc(sid, {"ai_crawlers"}, "bots bots server firewall") for sid in (5, 6, 7, 8)]
    res = analyze.distinctive(docs, analyze.Vocab(docs, set()))
    llms = [t["term"] for t in res["groups"]["llms_txt"]["terms"]]
    assert "markdown" in llms
    assert "zebrafish" not in llms
    assert "bots" in [t["term"] for t in res["groups"]["ai_crawlers"]["terms"]]
    assert res["min_threads"] == 3
    # with the threshold off, the one-thread word would top the column
    loose = analyze.distinctive(docs, analyze.Vocab(docs, set()), min_threads=1)
    assert loose["groups"]["llms_txt"]["terms"][0]["term"] == "zebrafish"


def test_listed_terms_meet_thread_threshold(result):
    _, res, out = result
    D = out["distinctive"]
    assert D["min_threads"] == 3
    vocab = res["vocab"]
    for g, col in D["groups"].items():
        for t in col["terms"]:
            sids = {d.sid for d in res["docs"]
                    if g in d.groups and t["term"] in vocab.unigrams(d.text)}
            assert len(sids) >= 3, (g, t["term"])


def test_outputs_shapes(result):
    corpus, res, out = result
    assert out["topics"]["k"] >= 1
    assert all(t["terms"] for t in out["topics"]["topics"])
    tl = out["timeline"]
    assert len(tl["groups"]["llms_txt"]["stories"]) == len(tl["quarters"])
    assert sum(tl["groups"]["ai_crawlers"]["stories"]) == 3
    cov = out["coverage"]
    assert cov["stories"] == len(corpus.stories)
    assert abs(sum(t["share_of_corpus"] for t in cov["threads"]) - 1) < 0.01
    assert out["tone"]["note"].startswith("VADER")


def test_distinctive_sign(result):
    _, _, out = result
    D = out["distinctive"]
    assert set(D["groups"]) == {"llms_txt", "ai_crawlers"}
    # the search terms themselves are never reported
    for g in D["groups"].values():
        terms = {t["term"] for t in g["terms"]}
        assert not {"gptbot", "claudebot", "crawlers", "llms.txt", "robots.txt"} & terms
    # pay per crawl is excluded, with counts matching the coverage panel
    cov = {g["group"]: g for g in out["coverage"]["groups"]}["pay_per_crawl"]
    assert D["excluded"] == [{"group": "pay_per_crawl", "stories": cov["stories"],
                              "comments": cov["comments"], "reason": "sample too small"}]
    assert cov["stories"] > 0


def test_search_terms_not_in_topics(result):
    _, _, out = result
    words = {w for t in out["topics"]["topics"] for x in t["terms"] for w in x["term"].split()}
    assert not {"gptbot", "claudebot", "crawl", "ai", "llms.txt"} & words


def test_privacy(result):
    corpus, res, out = result
    build.check_privacy(out, corpus, res["vocab"].scrub)
    blob = json.dumps(out).lower()
    for h in ["zqxuser42", "alicehn", "storyauthor"]:
        assert h not in blob
    assert "example.com" not in blob
    assert '"author"' not in blob and '"url"' not in blob


def test_rare_handles_scrubbed_common_word_kept(result):
    _, res, _ = result
    assert "zqxuser42" in res["vocab"].scrub and "alicehn" in res["vocab"].scrub
    # "data" is used as a word in many comments, so it stays in the vocabulary
    assert "data" not in res["vocab"].scrub


def test_privacy_check_catches_leaks(result):
    corpus, res, out = result
    bad = json.loads(json.dumps(out))
    bad["coverage"]["threads"][0]["url"] = "x"
    with pytest.raises(build.PrivacyError):
        build.check_structure(bad)
    bad = json.loads(json.dumps(out))
    bad["topics"]["topics"][0]["terms"].append({"term": "zqxuser42", "weight": 0.1})
    with pytest.raises(build.PrivacyError):
        build.check_privacy(bad, corpus, res["vocab"].scrub)
    bad = json.loads(json.dumps(out))
    bad["tone"]["note"] = corpus.comments[0].text
    with pytest.raises(build.PrivacyError):
        build.check_privacy(bad, corpus, res["vocab"].scrub)
    bad = json.loads(json.dumps(out))
    bad["coverage"]["threads"][0]["title"] = "see https://news.ycombinator.com/item?id=1"
    with pytest.raises(build.PrivacyError):
        build.check_structure(bad)


def test_written_file_passes_structure_check(result, tmp_path):
    _, _, out = result
    p = build.write(out, tmp_path)
    build.check_structure(json.loads(p.read_text()))
