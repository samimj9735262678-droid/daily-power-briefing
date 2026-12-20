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
    "after", "amid", "says", "report", "news", "india", "indian",
}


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
    cleaned = re.sub(r"[^a-z0-9\s]", " ", title.lower())
    tokens = [t for t in cleaned.split() if t and t not in STOPWORDS]
    return " ".join(tokens)


def title_similarity(a: str, b: str) -> float:
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    sa, sb = set(na.split()), set(nb.split())
    jaccard = len(sa & sb) / max(len(sa | sb), 1)
    seq = SequenceMatcher(None, na, nb).ratio()
    return max(jaccard, seq)


def deduplicate_articles(
    articles: list[Article],
    seen_store: dict[str, dict[str, Any]],
    similarity_threshold: float = 0.78,
    ignore_seen: bool = False,
) -> tuple[list[Article], int]:
    """Remove previously seen URLs and intra-run syndicated duplicates.

    Higher reliability score wins when two sources carry the same story.
    Returns (unique_articles, duplicates_removed_count).
    """
    # Prefer higher reliability and richer snippets first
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
