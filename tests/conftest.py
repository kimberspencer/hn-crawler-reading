"""Synthetic fixtures: an offline fake of the Algolia API. No network."""
import random
import re

import pytest

from hnreading import collect

WORDS = ("server bandwidth traffic block cloudflare training data scraping license "
         "publishers content markdown documentation agents tokens search index "
         "nginx firewall rate limit user agent spoof verify reverse dns logs "
         "money payment micropayments stripe usdc publishers revenue model").split()

HANDLES = ["zqxuser42", "alicehn", "data"]  # "data" is also an everyday word


def make_comment(cid, rng, author, created, extra=""):
    text = " ".join(rng.choice(WORDS) for _ in range(30)) + extra
    return {"id": cid, "type": "comment", "author": author, "text": f"<p>{text}</p>",
            "created_at_i": created, "children": []}


class FakeClient:
    """Answers search_by_date and items/<id> like Algolia does."""

    def __init__(self):
        self.requests = 0
        rng = random.Random(1)
        base = 1704067200  # 2024-01-01
        self.stories = []
        specs = [
            ("Blocking GPTBot and ClaudeBot with nginx", "", "gptbot", 80),
            ("Is llms.txt worth it?", "", "llms_txt", 12),
            ("Cloudflare launches pay per crawl", "", "pay_per_crawl", 30),
            ("Show HN: robots.txt generator for AI opt-out", "", "robots_txt_ai", 5),
            ("Clawdbot is now Moltbot", "", None, 3),          # typo hit
            ("Who blocks OpenAI?", "", None, 4),                # url-only hit
            ("How AI crawlers broke my wiki", "I run a wiki.", "ai_crawlers", 60),
        ]
        cid = 10_000
        for i, (title, text, _, n) in enumerate(specs):
            sid = 100 + i
            created = base + i * 86400 * 40
            kids = []
            for j in range(n):
                cid += 1
                extra = " thanks alicehn and zqxuser42" if j == 0 else ""
                kids.append(make_comment(cid, rng, HANDLES[j % 3], created + j * 60, extra))
            # one deleted and one nested reply
            kids.append({"id": cid + 500, "type": "comment", "author": None, "text": None,
                         "created_at_i": created, "children": []})
            if kids:
                kids[0]["children"].append(make_comment(cid + 900, rng, "alicehn", created + 5))
            cid += 1000
            url = "https://example.com/gptbot-blocks" if title == "Who blocks OpenAI?" else "https://example.com/a"
            self.stories.append({
                "objectID": str(sid), "title": title, "story_text": text, "url": url,
                "author": "storyauthor", "points": 10, "created_at_i": created,
                "_children": kids,
            })

    def get(self, path, params=None):
        self.requests += 1
        if path == "search_by_date":
            q = params["query"].replace('"', "").lower()
            lo, hi = [int(n) for n in re.findall(r"\d+", params["numericFilters"])]
            first = q.split()[0]
            loose = {"claudebot": ["claudebot", "clawdbot", "moltbot"], "gptbot": ["gptbot", "openai"]}
            keys = loose.get(first, [first])
            hits = [{k: v for k, v in s.items() if k != "_children"} for s in self.stories
                    if lo <= s["created_at_i"] < hi
                    and any(k in (s["title"] + s["story_text"] + s["url"]).lower() for k in keys)]
            return {"nbHits": len(hits), "hits": hits}
        if path.startswith("items/"):
            sid = int(path.split("/")[1])
            s = next(s for s in self.stories if int(s["objectID"]) == sid)
            return {"id": sid, "type": "story", "author": s["author"], "title": s["title"],
                    "children": s["_children"]}
        raise KeyError(path)


@pytest.fixture
def fake_client():
    return FakeClient()


@pytest.fixture
def corpus(fake_client):
    from datetime import datetime, timezone
    return collect.collect(datetime(2023, 1, 1, tzinfo=timezone.utc),
                           datetime(2026, 1, 1, tzinfo=timezone.utc), cap=50, client=fake_client)
