"""Term groups and exact-match rules.

Algolia's HN search is typo-tolerant, so every hit it returns is checked
against the regexes below before it is kept. Hits that fail are counted as
rejected near-matches and never enter the corpus.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Term:
    key: str                     # stable id used in output
    label: str                   # display label
    group: str                   # group key
    query: str                   # string sent to Algolia
    patterns: tuple[re.Pattern, ...] = field(default_factory=tuple)  # all must match

    def matches(self, text: str) -> bool:
        return bool(text) and all(p.search(text) for p in self.patterns)


I = re.IGNORECASE

GROUPS = {
    "llms_txt": "llms.txt",
    "ai_crawlers": "AI crawlers / robots.txt / bots",
    "pay_per_crawl": "Pay per crawl",
}

# Shorter names for tight spots in the dashboard (chart end labels, small rows).
GROUP_SHORT = {
    "llms_txt": "llms.txt",
    "ai_crawlers": "AI crawlers & bots",
    "pay_per_crawl": "Pay per crawl",
}

TERMS: list[Term] = [
    Term("llms_txt", "llms.txt", "llms_txt", '"llms.txt"',
         (re.compile(r"(?<![\w-])llms\.txt\b", I),)),
    Term("ai_crawlers", '"AI crawlers"', "ai_crawlers", '"AI crawlers"',
         (re.compile(r"\bAI crawlers?\b", I),)),
    # robots.txt (any case) AND the whole word "AI" (case-sensitive, so
    # "said", "Mail", "ai" inside words never count).
    Term("robots_txt_ai", '"robots.txt" + AI', "ai_crawlers", '"robots.txt" AI',
         (re.compile(r"\brobots\.txt\b", I), re.compile(r"(?<![A-Za-z0-9])AI(?![A-Za-z0-9])"))),
    Term("gptbot", "GPTBot", "ai_crawlers", '"GPTBot"',
         (re.compile(r"\bGPTBot\b", I),)),
    Term("claudebot", "ClaudeBot", "ai_crawlers", '"ClaudeBot"',
         (re.compile(r"\bClaudeBot\b", I),)),
    Term("pay_per_crawl", '"pay per crawl"', "pay_per_crawl", '"pay per crawl"',
         (re.compile(r"\bpay[- ]per[- ]crawl\b", I),)),
]

TERMS_BY_KEY = {t.key: t for t in TERMS}

# Known typo-tolerance neighbours worth naming in the coverage panel.
NEAR_MISS_NAMES = re.compile(r"\b(clawdbot|clawdebot|moltbot|claudebox|claude\s?bot)\b", I)


def near_miss_label(text: str) -> str | None:
    m = NEAR_MISS_NAMES.search(text or "")
    if not m:
        return None
    word = re.sub(r"\s+", "", m.group(1).lower())
    if word == "claudebot":
        return None  # a real match would not be a near-miss
    return word


# Words from the search terms themselves. They are removed from topic and
# distinctive-term vocabularies so the query does not dominate the output.
QUERY_STOPWORDS = {
    "llms", "llm", "txt", "llms_txt", "robots", "robot", "gptbot", "claudebot",
    "crawl", "crawls", "crawler", "crawlers", "crawling", "crawled",
    "pay", "per", "ai", "llms.txt", "robots.txt", "llms-full.txt", "pay-per-crawl",
    "ai-crawlers", "ai-crawler", "gpt-bot",
}
