"""RSS/Atom news collector with retries, rolling lookback, and robots/paywall hygiene."""

from __future__ import annotations

import calendar
import html
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

try:
    import feedparser  # type: ignore
except ImportError:  # pragma: no cover - optional fallback for minimal environments
    feedparser = None

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass
class Article:
    article_id: str
    title: str
    url: str
    source_id: str
    source_name: str
    source_type: str
    reliability: str
    reliability_score: int
    published_at: str  # ISO 8601 IST
    published_ts: float
    raw_snippet: str
    default_category: str
    category: str = ""
    is_regulatory_order: bool = False
    priority_score: float = 0.0
    tags: list[str] = field(default_factory=list)
    # Populated by summarizer:
    summary_bullets: list[str] = field(default_factory=list)
    why_it_matters: str = ""
    erldc_implications: str = ""
    fact_status: str = "Reported claim"
    relevant_mechanisms: list[str] = field(default_factory=list)
    summarized_by: str = "extractive"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def clean_html_text(raw: str) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    soup = BeautifulSoup(unescaped, "html.parser")
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_entry_timestamp(entry: Any) -> datetime | None:
    for attr in ("published_parsed", "updated_parsed"):
        parsed = entry.get(attr)
        if parsed:
            try:
                ts = calendar.timegm(parsed)
                return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(IST)
            except (OverflowError, TypeError, ValueError):
                continue
    for attr in ("published", "updated"):
        raw = entry.get(attr)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(IST)
            except (TypeError, ValueError):
                continue
    return None


def _is_valid_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except ValueError:
        return False


def _fetch_feed_with_retry(
    url: str,
    headers: dict[str, str],
    timeout: int,
    max_retries: int,
    backoff: int,
) -> tuple[bytes | None, str | None]:
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
            if resp.status_code == 200:
                return resp.content, None
            last_error = f"HTTP {resp.status_code}"
            if resp.status_code in (401, 403, 404, 410):
                # Do not retry hard client/access blocks — respect site terms & paywalls.
                break
        except requests.RequestException as exc:
            last_error = str(exc)[:180]
        if attempt < max_retries:
            time.sleep(backoff * attempt)
    return None, last_error


def _parse_feed_fallback(content: bytes) -> list[dict[str, Any]]:
    """Minimal stdlib RSS/Atom parser used only if feedparser is unavailable."""
    entries: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return entries

    # RSS 2.0 <item>
    for item in root.findall(".//item"):
        entries.append(
            {
                "title": (item.findtext("title") or "").strip(),
                "link": (item.findtext("link") or "").strip(),
                "summary": (item.findtext("description") or "").strip(),
                "published": (item.findtext("pubDate") or "").strip(),
            }
        )
    if entries:
        return entries

    # Atom <entry>
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for entry in root.findall(".//a:entry", ns) or root.findall(".//entry"):
        link_el = entry.find("a:link", ns)
        if link_el is None:
            link_el = entry.find("link")
        href = link_el.attrib.get("href", "") if link_el is not None else ""
        entries.append(
            {
                "title": (entry.findtext("a:title", default="", namespaces=ns) or entry.findtext("title") or "").strip(),
                "link": href.strip(),
                "summary": (
                    entry.findtext("a:summary", default="", namespaces=ns)
                    or entry.findtext("a:content", default="", namespaces=ns)
                    or entry.findtext("summary")
                    or ""
                ).strip(),
                "published": (
                    entry.findtext("a:updated", default="", namespaces=ns)
                    or entry.findtext("a:published", default="", namespaces=ns)
                    or ""
                ).strip(),
            }
        )
    return entries


def collect_from_sources(
    sources: list[dict[str, Any]],
    settings: dict[str, Any],
    reference_time: datetime | None = None,
) -> tuple[list[Article], list[dict[str, Any]]]:
    """Fetch RSS/Atom feeds within a rolling lookback window.

    Returns (articles, source_statuses).
    """
    ref = (reference_time or datetime.now(IST)).astimezone(IST)
    lookback_hours = int(settings.get("lookback_hours", 24)) + int(
        settings.get("grace_overlap_hours", 4)
    )
    cutoff = ref - timedelta(hours=lookback_hours)

    timeout = int(settings.get("request_timeout_seconds", 15))
    max_retries = int(settings.get("max_retries", 3))
    backoff = int(settings.get("retry_backoff_seconds", 2))
    headers = {
        "User-Agent": settings.get(
            "user_agent", "DailyPowerEnergyBriefing/1.0 (+rss-reader)"
        ),
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    }

    collected: list[Article] = []
    source_statuses: list[dict[str, Any]] = []

    for src in sources:
        if not src.get("enabled", True):
            continue
        sid = src["id"]
        sname = src["name"]
        url = src["url"]

        status: dict[str, Any] = {
            "source_id": sid,
            "source_name": sname,
            "reliability": src.get("reliability", "Tier 2"),
            "status": "ok",
            "fetched_entries": 0,
            "kept_entries": 0,
            "error": None,
        }

        content, err = _fetch_feed_with_retry(url, headers, timeout, max_retries, backoff)
        if err or content is None:
            status["status"] = "failed"
            status["error"] = err or "Empty response"
            source_statuses.append(status)
            continue

        if feedparser is not None:
            parsed = feedparser.parse(content)
            entries = getattr(parsed, "entries", []) or []
            status["fetched_entries"] = len(entries)
            if not entries and getattr(parsed, "bozo", False):
                status["status"] = "degraded"
                status["error"] = "Malformed or empty feed"
        else:
            entries = _parse_feed_fallback(content)
            status["fetched_entries"] = len(entries)
            if not entries:
                status["status"] = "degraded"
                status["error"] = "Empty feed (stdlib parser)"

        kept = 0
        for entry in entries[:40]:
            title = clean_html_text(entry.get("title", ""))
            link = (entry.get("link") or "").strip()
            if not title or not _is_valid_http_url(link):
                continue

            pub_dt = parse_entry_timestamp(entry)
            if pub_dt is not None and pub_dt < cutoff:
                continue
            if pub_dt is None:
                # Use reference time if feed omits publication date
                pub_dt = ref

            raw_desc = (
                entry.get("summary")
                or entry.get("description")
                or ""
            )
            snippet = clean_html_text(raw_desc)
            # Clean trailing Google News boilerplate source suffix
            title = re.sub(r"\s+-\s+[A-Za-z0-9 .&'()-]{2,40}$", "", title).strip() if "news.google.com" in url else title
            if len(snippet) > 900:
                snippet = snippet[:897].rsplit(" ", 1)[0] + "..."

            article_id = f"{sid}:{hash(link) & 0xFFFFFFFF:08x}"
            collected.append(
                Article(
                    article_id=article_id,
                    title=title,
                    url=link,
                    source_id=sid,
                    source_name=sname,
                    source_type=src.get("type", "media"),
                    reliability=src.get("reliability", "Tier 2"),
                    reliability_score=int(src.get("reliability_score", 3)),
                    published_at=pub_dt.strftime("%Y-%m-%d %H:%M IST"),
                    published_ts=pub_dt.timestamp(),
                    raw_snippet=snippet,
                    default_category=src.get("default_category", "energy_sector"),
                )
            )
            kept += 1

        status["kept_entries"] = kept
        source_statuses.append(status)

    return collected, source_statuses
