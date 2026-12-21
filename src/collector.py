"""Free, open-source RSS/Atom & GDELT API collector with strict D / D-1 (IST) date gating.

- Zero scraping of CERC/CEA or individual publisher webpages.
- Zero paywall bypassing — uses only open RSS/Atom feeds and keyless GDELT DOC 2.0 API.
- Strictly accepts ONLY articles published on today (D) or yesterday (D-1) in IST.
"""

from __future__ import annotations

import calendar
import hashlib
import html
import json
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
    published_at: str  # YYYY-MM-DD HH:MM IST
    published_ts: float
    raw_snippet: str
    default_category: str
    category: str = ""
    is_regulatory_order: bool = False
    priority_score: float = 0.0
    tags: list[str] = field(default_factory=list)
    # Populated by summarizer:
    summary_bullets: list[str] = field(default_factory=list)
    background_context: str = ""
    key_figures: list[str] = field(default_factory=list)
    fact_status: str = "Reported development"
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


def _stable_article_id(source_id: str, url: str) -> str:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    return f"{source_id}:{digest}"


def parse_gdelt_seendate(raw: str) -> datetime | None:
    """Parse GDELT seendate like '20261221T083000Z' into IST datetime."""
    if not raw:
        return None
    s = raw.strip()
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%d%H%M%S"):
        try:
            dt = datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
            return dt.astimezone(IST)
        except ValueError:
            continue
    return None


def parse_entry_timestamp(entry: Any) -> datetime | None:
    for attr in ("published_parsed", "updated_parsed"):
        parsed = entry.get(attr)
        if parsed:
            try:
                ts = calendar.timegm(parsed)
                return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(IST)
            except (OverflowError, TypeError, ValueError):
                continue
    for attr in ("published", "updated", "dc_date", "date"):
        raw = entry.get(attr)
        if not raw:
            continue
        raw_s = str(raw).strip()
        try:
            dt = parsedate_to_datetime(raw_s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(IST)
        except (TypeError, ValueError):
            pass
        # ISO-8601 fallback (used by RDF/DW feeds like 2026-12-21T08:15:00Z)
        try:
            iso = raw_s.replace("Z", "+00:00")
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(IST)
        except ValueError:
            pass
        gdelt_dt = parse_gdelt_seendate(raw_s)
        if gdelt_dt is not None:
            return gdelt_dt
    return None


def is_within_d_or_d_minus_1(pub_dt: datetime | None, ref_dt: datetime) -> bool:
    """Strictly allow ONLY articles published on today (D) or yesterday (D-1) in IST."""
    if pub_dt is None:
        return False
    ref_date = ref_dt.astimezone(IST).date()
    pub_date = pub_dt.astimezone(IST).date()
    return (ref_date - timedelta(days=1)) <= pub_date <= ref_date


def _is_valid_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except ValueError:
        return False


def _fetch_with_retry(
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
            if resp.status_code in (401, 403, 404, 410, 429):
                # Do not hammer rate-limited or restricted endpoints.
                break
        except requests.RequestException as exc:
            last_error = str(exc)[:160]
        if attempt < max_retries:
            time.sleep(backoff * attempt)
    return None, last_error


def _parse_feed_fallback(content: bytes) -> list[dict[str, Any]]:
    """Minimal stdlib RSS 2.0 / RSS 1.0 (RDF) / Atom parser used if feedparser is absent."""
    entries: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return entries

    # RSS 2.0 <item>
    for item in root.findall(".//item"):
        source_el = item.find("source")
        entries.append(
            {
                "title": (item.findtext("title") or "").strip(),
                "link": (item.findtext("link") or "").strip(),
                "summary": (item.findtext("description") or "").strip(),
                "published": (item.findtext("pubDate") or "").strip(),
                "source": {"title": (source_el.text or "").strip()} if source_el is not None else {},
            }
        )
    if entries:
        return entries

    # RSS 1.0 / RDF (e.g. DW World)
    rdf_ns = {
        "r": "http://purl.org/rss/1.0/",
        "dc": "http://purl.org/dc/elements/1.1/",
    }
    for item in root.findall(".//r:item", rdf_ns):
        entries.append(
            {
                "title": (item.findtext("r:title", default="", namespaces=rdf_ns) or "").strip(),
                "link": (item.findtext("r:link", default="", namespaces=rdf_ns) or "").strip(),
                "summary": (item.findtext("r:description", default="", namespaces=rdf_ns) or "").strip(),
                "published": (item.findtext("dc:date", default="", namespaces=rdf_ns) or "").strip(),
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


def parse_gdelt_json(content: bytes) -> list[dict[str, Any]]:
    """Parse keyless GDELT Project DOC 2.0 JSON ArtList response."""
    try:
        data = json.loads(content.decode("utf-8", errors="replace"))
    except (ValueError, UnicodeDecodeError):
        return []
    articles = data.get("articles") or []
    entries: list[dict[str, Any]] = []
    for item in articles:
        if not isinstance(item, dict):
            continue
        title = (item.get("title") or "").strip()
        url = (item.get("url") or "").strip()
        domain = (item.get("domain") or "").strip()
        seendate = (item.get("seendate") or "").strip()
        if not title or not url:
            continue
        entries.append(
            {
                "title": title,
                "link": url,
                "summary": "",
                "published": seendate,
                "source": {"title": domain} if domain else {},
            }
        )
    return entries


def _extract_entries_from_xml(content: bytes) -> tuple[list[dict[str, Any]], bool]:
    if feedparser is not None:
        parsed = feedparser.parse(content)
        entries = list(getattr(parsed, "entries", []) or [])
        malformed = not entries and bool(getattr(parsed, "bozo", False))
        return entries, malformed
    entries = _parse_feed_fallback(content)
    return entries, not entries


def _clean_source_and_title(title: str, entry: Any, fallback_source_name: str, is_aggregator: bool) -> tuple[str, str]:
    publisher = ""
    src_meta = entry.get("source")
    if isinstance(src_meta, dict):
        publisher = (src_meta.get("title") or "").strip()
    elif hasattr(src_meta, "get"):
        publisher = (src_meta.get("title") or "").strip()

    cleaned_title = re.sub(r"\s+-\s+[A-Za-z0-9 .&'()/:_-]{2,55}$", "", title).strip() if is_aggregator else title
    if not cleaned_title:
        cleaned_title = title

    if is_aggregator and publisher and publisher.lower() not in fallback_source_name.lower():
        return cleaned_title, f"{publisher} (via {fallback_source_name.split('(')[0].strip()})"
    return cleaned_title, fallback_source_name


def _is_meaningful_snippet(title: str, snippet: str) -> bool:
    if not snippet:
        return False
    nt = re.sub(r"[^a-z0-9]", "", title.lower())
    ns = re.sub(r"[^a-z0-9]", "", snippet.lower())
    if not ns or ns == nt:
        return False
    if nt and ns.startswith(nt[: min(len(nt), 45)]) and len(ns) < len(nt) + 40:
        return False
    return True


def collect_from_sources(
    sources: list[dict[str, Any]],
    settings: dict[str, Any],
    reference_time: datetime | None = None,
) -> tuple[list[Article], list[dict[str, Any]]]:
    """Fetch free, open-access RSS/Atom feeds and GDELT API strictly for D / D-1 (IST)."""
    ref = (reference_time or datetime.now(IST)).astimezone(IST)
    timeout = int(settings.get("request_timeout_seconds", 15))
    max_retries = int(settings.get("max_retries", 2))
    backoff = int(settings.get("retry_backoff_seconds", 2))
    headers = {
        "User-Agent": settings.get("user_agent", "DailyPowerEnergyBriefing/2.0 (+open-rss)"),
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, application/json;q=0.9, */*;q=0.8",
    }

    collected: list[Article] = []
    source_statuses: list[dict[str, Any]] = []

    for src in sources:
        if not src.get("enabled", True):
            continue
        sid = src["id"]
        sname = src["name"]
        url = src["url"]
        src_type = src.get("type", "open_rss")

        status: dict[str, Any] = {
            "source_id": sid,
            "source_name": sname,
            "reliability": src.get("reliability", "Tier 2"),
            "status": "ok",
            "fetched_entries": 0,
            "kept_entries": 0,
            "dropped_old": 0,
            "error": None,
        }

        content, err = _fetch_with_retry(url, headers, timeout, max_retries, backoff)
        if err or content is None:
            status["status"] = "failed"
            status["error"] = err or "Empty response"
            source_statuses.append(status)
            continue

        if src_type == "open_api_gdelt":
            entries = parse_gdelt_json(content)
            malformed = False
        else:
            entries, malformed = _extract_entries_from_xml(content)

        if malformed or not entries:
            status["status"] = "degraded" if not malformed else "failed"
            status["error"] = "Malformed feed" if malformed else "No entries returned"
            source_statuses.append(status)
            continue

        status["fetched_entries"] = len(entries)
        is_aggregator = src_type in ("open_aggregator", "open_api_gdelt") or "news.google.com" in url

        # Strict D or D-1 (IST) filter — drop undated or older articles!
        parsed_rows: list[tuple[datetime, Any]] = []
        dropped_old = 0
        for entry in entries:
            pub_dt = parse_entry_timestamp(entry)
            if not is_within_d_or_d_minus_1(pub_dt, ref):
                dropped_old += 1
                continue
            assert pub_dt is not None
            parsed_rows.append((pub_dt, entry))

        status["dropped_old"] = dropped_old
        parsed_rows.sort(key=lambda pair: pair[0], reverse=True)
        max_per_source = 25 if is_aggregator else 35

        kept = 0
        for pub_dt, entry in parsed_rows[:max_per_source]:
            title = clean_html_text(entry.get("title", ""))
            link = (entry.get("link") or "").strip()
            if not title or not _is_valid_http_url(link):
                continue

            title, display_source = _clean_source_and_title(title, entry, sname, is_aggregator)

            content_val = ""
            raw_content = entry.get("content")
            if isinstance(raw_content, list) and raw_content:
                first_c = raw_content[0]
                if isinstance(first_c, dict):
                    content_val = first_c.get("value") or ""
                elif hasattr(first_c, "get"):
                    content_val = first_c.get("value") or ""
            elif isinstance(raw_content, str):
                content_val = raw_content

            raw_summary = entry.get("summary") or entry.get("description") or ""
            clean_c = clean_html_text(content_val)
            clean_s = clean_html_text(raw_summary)
            # Prefer whichever official RSS field gives fuller context (still zero webpage scraping)
            snippet = clean_c if len(clean_c) > len(clean_s) else clean_s
            if not _is_meaningful_snippet(title, snippet):
                snippet = ""
            if len(snippet) > 3200:
                snippet = snippet[:3197].rsplit(" ", 1)[0] + "..."

            article_id = _stable_article_id(sid, link)
            collected.append(
                Article(
                    article_id=article_id,
                    title=title,
                    url=link,
                    source_id=sid,
                    source_name=display_source,
                    source_type=src_type,
                    reliability=src.get("reliability", "Tier 2"),
                    reliability_score=int(src.get("reliability_score", 3)),
                    published_at=pub_dt.strftime("%Y-%m-%d %H:%M IST"),
                    published_ts=pub_dt.timestamp(),
                    raw_snippet=snippet,
                    default_category=src.get("default_category", "power_energy"),
                )
            )
            kept += 1

        status["kept_entries"] = kept
        source_statuses.append(status)

    return collected, source_statuses
