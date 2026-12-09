from hnreading.collect import classify
from hnreading.terms import TERMS_BY_KEY as T, near_miss_label


def m(key, text):
    return T[key].matches(text)


def test_claudebot_exact_only():
    assert m("claudebot", "Blocking ClaudeBot in nginx")
    assert m("claudebot", "claudebot ignores robots")
    for typo in ["Clawdbot is out", "Moltbot rename", "Claudebox sandbox", "Claude bot", "ClaudeBots"]:
        assert not m("claudebot", typo), typo


def test_near_miss_labels():
    assert near_miss_label("Clawdbot is now Moltbot") == "clawdbot"
    assert near_miss_label("Moltbot") == "moltbot"
    assert near_miss_label("ClaudeBot") is None
    assert near_miss_label("nothing here") is None


def test_robots_ai_requires_both_and_case_sensitive_ai():
    assert m("robots_txt_ai", "Use robots.txt to block AI training")
    assert m("robots_txt_ai", "ROBOTS.TXT and AI")
    assert m("robots_txt_ai", "robots.txt for (AI) bots")
    assert not m("robots_txt_ai", "robots.txt, said the admin")
    assert not m("robots_txt_ai", "robots.txt via Mail")
    assert not m("robots_txt_ai", "robots.txt and ai lowercase")
    assert not m("robots_txt_ai", "AI training opt-out")
    assert not m("robots_txt_ai", "robots txt AI")


def test_llms_txt():
    assert m("llms_txt", "Does anyone read /llms.txt?")
    assert m("llms_txt", "LLMS.TXT proposal")
    assert not m("llms_txt", "we ship llms-full.txt only")
    assert not m("llms_txt", "llms txt")


def test_ai_crawlers_and_pay_per_crawl():
    assert m("ai_crawlers", "How AI crawlers hit my site")
    assert m("ai_crawlers", "an AI crawler")
    assert not m("ai_crawlers", "AI-crawlers")
    assert m("pay_per_crawl", "Cloudflare pay per crawl")
    assert m("pay_per_crawl", "Pay-per-Crawl library")
    assert not m("pay_per_crawl", "pay for crawl")


def test_gptbot():
    assert m("gptbot", "GPTBot user agent")
    assert not m("gptbot", "GPT bot")


def test_classify_url_only_excluded():
    t = T["gptbot"]
    assert classify(t, "Who blocks OpenAI?", "", "https://x.com/gptbot-study") == "url_only"
    assert classify(t, "GPTBot study", "", "") == "match"
    assert classify(t, "Something else", "", "") == "rejected"
