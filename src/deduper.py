"""URL normalization, near-duplicate title suppression, and persistent seen-ID tracking."""

from __future__ import annotations

import hashlib
import re
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .collector import Article

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "oc",
    "ref",
    "source",
}

STOPWORDS = {
    "the", "a", "an", "in", "on", "at", "of", "to", "for", "with", "and", "or",
    "is", "are", "was", "were", "by", "from", "as", "its", "it", "over", "into",
    "after", "amid", "says", "said", "report", "news", "india", "indian", "new",
    "fresh", "latest", "hits", "hit", "launches", "launch", "attack", "strike",
}

# Light verb/synonym canonicalization for duplicate wire-service headlines
CANON_TOKENS = {
    "attacks": "strike",
    "attack": "strike",
    "strikes": "strike",
    "strike": "strike",
    "hits": "strike",
    "hit": "strike",
    "launches": "strike",
    "unveils": "announce",
    "announces": "announce",
    "issues": "issue",
    "releases": "issue",
    "approves": "approve",
    "clears": "approve",
    "raises": "increase",
    "hikes": "increase",
    "boosts": "increase",
    "cuts": "reduce",
    "slashes": "reduce",
    "extends": "extend",
    "secures": "win",
    "wins": "win",
    "bags": "win",
    "inr": "rs",
    "rupees": "rs",
    "pgcil": "powergrid",
    "cil": "coalindia",
    "deviations": "revision",
    "deviation": "revision",
    "changes": "revision",
    "change": "revision",
    "amendments": "revision",
    "amendment": "revision",
}

PHRASE_ALIASES = [
    (re.compile(r"\bsterling\s+and\s+wilson(?:\s+renewable(?:\s+energy)?)?\b"), "swrel"),
    (re.compile(r"\bpower\s+grid\s+corporation(?:\s+of\s+india)?\b"), "powergrid"),
    (re.compile(r"\bcoal\s+india(?:\s+limited)?\b"), "coalindia"),
    (re.compile(r"\bbattery\s+energy\s+storage(?:\s+systems?)?\b"), "bess"),
]


def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    scheme = "https" if parsed.scheme in ("http", "https") else parsed.scheme
    netloc = parsed.netloc.lower().removeprefix("www.")
    path = re.sub(r"/+$", "", parsed.path)
    query_items = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_PARAMS
    ]
    query_items.sort()
    query = urlencode(query_items)
    return urlunparse((scheme, netloc, path, "", query, ""))


def url_hash(url: str) -> str:
    return hashlib.sha256(normalize_url(url).encode("utf-8")).hexdigest()[:20]


def normalize_title(title: str) -> str:
    low = title.lower()
    for pat, repl in PHRASE_ALIASES:
        low = pat.sub(repl, low)
    cleaned = re.sub(r"[^a-z0-9\s]", " ", low)
    tokens = []
    for t in cleaned.split():
        if not t:
            continue
        t = CANON_TOKENS.get(t, t)
        if t not in STOPWORDS:
            tokens.append(t)
    return " ".join(tokens)


def title_similarity(a: str, b: str) -> float:
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    sa, sb = set(na.split()), set(nb.split())
    overlap = len(sa & sb)
    jaccard = overlap / max(len(sa | sb), 1)
    # Containment score catches paraphrased wire headlines with same core entities
    containment = (overlap / min(len(sa), len(sb))) if min(len(sa), len(sb)) >= 3 else 0.0
    seq = SequenceMatcher(None, na, nb).ratio()
    return max(jaccard, seq, containment * 0.92)


def deduplicate_articles(
    articles: list[Article],
    seen_store: dict[str, dict[str, Any]],
    similarity_threshold: float = 0.68,
    ignore_seen: bool = False,
) -> tuple[list[Article], int]:
    """Remove previously seen URLs and intra-run syndicated duplicates.

    Higher reliability score and richer snippets win when two sources carry the same story.
    Returns (unique_articles, duplicates_removed_count).
    """
    sorted_articles = sorted(
        articles,
        key=lambda a: (a.reliability_score, len(a.raw_snippet), a.published_ts),
        reverse=True,
    )

    kept: list[Article] = []
    seen_urls_this_run: set[str] = set()
    duplicates_removed = 0

    for art in sorted_articles:
        h = url_hash(art.url)
        art.article_id = h

        if not ignore_seen and h in seen_store:
            duplicates_removed += 1
            continue
        if h in seen_urls_this_run:
            duplicates_removed += 1
            continue

        is_dup = False
        for existing in kept:
            if title_similarity(art.title, existing.title) >= similarity_threshold:
                is_dup = True
                break

        if is_dup:
            duplicates_removed += 1
            continue

        seen_urls_this_run.add(h)
        kept.append(art)

    return kept, duplicates_removed


def record_seen_articles(
    seen_store: dict[str, dict[str, Any]],
    articles: list[Article],
    date_str: str,
) -> dict[str, dict[str, Any]]:
    updated = dict(seen_store)
    for art in articles:
        h = url_hash(art.url)
        if h not in updated:
            updated[h] = {
                "title": art.title[:160],
                "url": normalize_url(art.url),
                "source_id": art.source_id,
                "first_seen": date_str,
            }
    return updated
