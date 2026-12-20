"""RSS/Atom and public official-portal collector with retries, fallbacks, and paywall hygiene."""

from __future__ import annotations

import calendar
import hashlib
import html
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

try:
    import feedparser  # type: ignore
except ImportError:  # pragma: no cover - optional fallback for minimal environments
    feedparser = None

IST = timezone(timedelta(hours=5, minutes=30))

_DATE_PATTERNS = [
    (re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b"), "dmy"),
    (re.compile(r"\b(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(\d{4})\b", re.IGNORECASE), "dMy"),
]

_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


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


def _stable_article_id(source_id: str, url: str) -> str:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    return f"{source_id}:{digest}"


def _parse_indian_date_from_text(text: str) -> datetime | None:
    if not text:
        return None
    for pat, fmt in _DATE_PATTERNS:
        m = pat.search(text)
        if not m:
            continue
        try:
            if fmt == "dmy":
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            else:
                d = int(m.group(1))
                mo = _MONTH_MAP[m.group(2)[:3].lower()]
                y = int(m.group(3))
            if 2020 <= y <= 2035 and 1 <= mo <= 12 and 1 <= d <= 31:
                return datetime(y, mo, d, 9, 0, tzinfo=IST)
        except (ValueError, KeyError):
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
    for attr in ("published", "updated"):
        raw = entry.get(attr)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(IST)
            except (TypeError, ValueError):
                fallback = _parse_indian_date_from_text(str(raw))
                if fallback is not None:
                    return fallback
    return None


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
            if resp.status_code in (401, 403, 404, 410):
                # Do not retry hard client/access blocks — respect site terms & robots.txt.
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


def parse_cerc_orders_html(content: bytes, base_url: str, ref_dt: datetime) -> list[dict[str, Any]]:
    """Extract recent public orders from CERC's recent_orders.html table."""
    soup = BeautifulSoup(content, "html.parser")
    entries: list[dict[str, Any]] = []
    for row in soup.find_all("tr"):
        cols = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
        if len(cols) < 2:
            continue
        link_el = row.find("a", href=True)
        if not link_el:
            continue
        href = urljoin(base_url, link_el["href"].strip())
        if not _is_valid_http_url(href):
            continue
        row_text = " | ".join(c for c in cols if c)
        pub_dt = _parse_indian_date_from_text(row_text)
        title = max((c for c in cols if len(c) >= 18), key=len, default=link_el.get_text(" ", strip=True))
        title = re.sub(r"\s+", " ", title).strip()
        if len(title) < 12 or title.lower() in {"subject", "petition no.", "order date"}:
            continue
        if not title.upper().startswith("CERC"):
            title = f"CERC Order: {title}"
        entries.append(
            {
                "title": title[:220],
                "link": href,
                "summary": f"Official CERC order listing — {row_text[:450]}",
                "published": pub_dt.isoformat() if pub_dt else ref_dt.isoformat(),
                "_dt_override": pub_dt,
            }
        )
    return entries[:30]


def parse_cerc_drafts_html(content: bytes, base_url: str, ref_dt: datetime) -> list[dict[str, Any]]:
    """Extract draft regulations and consultations from CERC's Draft_reg.html."""
    soup = BeautifulSoup(content, "html.parser")
    entries: list[dict[str, Any]] = []
    seen_hrefs: set[str] = set()
    for a in soup.find_all("a", href=True):
        label = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
        if len(label) < 20:
            continue
        href = urljoin(base_url, a["href"].strip())
        if href in seen_hrefs or not _is_valid_http_url(href):
            continue
        low = label.lower()
        if not any(k in low for k in ("draft", "regulation", "amendment", "consultation", "discussion paper", "explanatory", "guideline", "order")):
            continue
        parent_text = a.parent.get_text(" ", strip=True) if a.parent else label
        pub_dt = _parse_indian_date_from_text(parent_text) or _parse_indian_date_from_text(label)
        seen_hrefs.add(href)
        title = label if label.upper().startswith("CERC") or label.lower().startswith("draft") else f"CERC Draft: {label}"
        entries.append(
            {
                "title": title[:220],
                "link": href,
                "summary": f"Official CERC consultation/draft document — {parent_text[:450]}",
                "published": pub_dt.isoformat() if pub_dt else ref_dt.isoformat(),
                "_dt_override": pub_dt,
            }
        )
    return entries[:25]


def parse_cea_updates_html(content: bytes, base_url: str, ref_dt: datetime) -> list[dict[str, Any]]:
    """Extract latest public updates/guidelines from CEA's homepage or what's-new page."""
    soup = BeautifulSoup(content, "html.parser")
    entries: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    for el in soup.find_all(["li", "tr", "p"]):
        text = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
        if len(text) < 25 or len(text) > 400:
            continue
        pub_dt = _parse_indian_date_from_text(text)
        if not pub_dt:
            continue
        link_el = el.find("a", href=True)
        href = urljoin(base_url, link_el["href"].strip()) if link_el else base_url
        if not _is_valid_http_url(href):
            href = base_url
        low = text.lower()
        # Filter out internal HR/vacancy/magazine noise
        if any(skip in low for skip in ("stenographer", "private secretary", "immovable property", "intranet", "magazine", "deputation basis", "retired officers")):
            continue
        key = low[:80]
        if key in seen_titles:
            continue
        seen_titles.add(key)
        title = text if "cea" in low else f"CEA Update: {text}"
        entries.append(
            {
                "title": title[:220],
                "link": href,
                "summary": f"Official Central Electricity Authority update — {text[:450]}",
                "published": pub_dt.isoformat(),
                "_dt_override": pub_dt,
            }
        )
    return entries[:25]


_HTML_PARSERS = {
    "cerc_orders": parse_cerc_orders_html,
    "cerc_drafts": parse_cerc_drafts_html,
    "cea_updates": parse_cea_updates_html,
}


def _extract_entries_from_xml(content: bytes) -> tuple[list[dict[str, Any]], bool]:
    if feedparser is not None:
        parsed = feedparser.parse(content)
        entries = list(getattr(parsed, "entries", []) or [])
        malformed = not entries and bool(getattr(parsed, "bozo", False))
        return entries, malformed
    entries = _parse_feed_fallback(content)
    return entries, not entries


def _clean_google_news_title_and_source(title: str, entry: Any, fallback_source_name: str) -> tuple[str, str]:
    publisher = ""
    src_meta = entry.get("source")
    if isinstance(src_meta, dict):
        publisher = (src_meta.get("title") or "").strip()
    elif hasattr(src_meta, "get"):
        publisher = (src_meta.get("title") or "").strip()

    cleaned_title = re.sub(r"\s+-\s+[A-Za-z0-9 .&'()/:_-]{2,55}$", "", title).strip()
    if not cleaned_title:
        cleaned_title = title

    if publisher and publisher.lower() not in fallback_source_name.lower():
        return cleaned_title, f"{publisher} (via {fallback_source_name.split('(')[0].strip()})"
    return cleaned_title, fallback_source_name


def _is_meaningful_snippet(title: str, snippet: str) -> bool:
    if not snippet:
        return False
    nt = re.sub(r"[^a-z0-9]", "", title.lower())
    ns = re.sub(r"[^a-z0-9]", "", snippet.lower())
    if not ns or ns == nt:
        return False
    # Google News often sets snippet to "<title> <publisher>"
    if nt and ns.startswith(nt[: min(len(nt), 45)]) and len(ns) < len(nt) + 40:
        return False
    return True


def collect_from_sources(
    sources: list[dict[str, Any]],
    settings: dict[str, Any],
    reference_time: datetime | None = None,
) -> tuple[list[Article], list[dict[str, Any]]]:
    """Fetch RSS/Atom feeds and public official pages within a rolling lookback window."""
    ref = (reference_time or datetime.now(IST)).astimezone(IST)
    default_lookback_hours = int(settings.get("lookback_hours", 24)) + int(
        settings.get("grace_overlap_hours", 4)
    )

    timeout = int(settings.get("request_timeout_seconds", 15))
    max_retries = int(settings.get("max_retries", 3))
    backoff = int(settings.get("retry_backoff_seconds", 2))
    headers = {
        "User-Agent": settings.get(
            "user_agent", "DailyPowerEnergyBriefing/1.0 (+rss-reader)"
        ),
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
    }

    collected: list[Article] = []
    source_statuses: list[dict[str, Any]] = []

    for src in sources:
        if not src.get("enabled", True):
            continue
        sid = src["id"]
        sname = src["name"]
        primary_url = src["url"]
        fallback_url = src.get("fallback_url")
        parser_name = src.get("parser")
        src_type = src.get("type", "media")

        if src.get("lookback_days_override"):
            cutoff = ref - timedelta(days=int(src["lookback_days_override"]))
        else:
            cutoff = ref - timedelta(hours=default_lookback_hours)

        status: dict[str, Any] = {
            "source_id": sid,
            "source_name": sname,
            "reliability": src.get("reliability", "Tier 2"),
            "status": "ok",
            "fetched_entries": 0,
            "kept_entries": 0,
            "used_fallback": False,
            "error": None,
        }

        used_url = primary_url
        entries: list[dict[str, Any]] = []
        primary_err: str | None = None

        content, primary_err = _fetch_with_retry(primary_url, headers, timeout, max_retries, backoff)
        if content is not None and not primary_err:
            if src_type == "official_html" and parser_name in _HTML_PARSERS:
                entries = _HTML_PARSERS[parser_name](content, primary_url, ref)
                if not entries:
                    primary_err = "Official page parsed 0 items"
            else:
                entries, malformed = _extract_entries_from_xml(content)
                if malformed:
                    primary_err = "Malformed or empty feed"

        # Graceful zero-bypass fallback to public Google News index when a source returns 403/empty
        if (primary_err or not entries) and fallback_url:
            fb_content, fb_err = _fetch_with_retry(fallback_url, headers, timeout, 2, backoff)
            if fb_content is not None and not fb_err:
                fb_entries, fb_malformed = _extract_entries_from_xml(fb_content)
                if fb_entries and not fb_malformed:
                    entries = fb_entries
                    used_url = fallback_url
                    status["used_fallback"] = True
                    status["status"] = "ok"
                    status["error"] = f"Fallback used ({primary_err})"
                else:
                    status["status"] = "degraded"
                    status["error"] = f"Primary: {primary_err}; Fallback: empty"
            else:
                status["status"] = "failed"
                status["error"] = f"Primary: {primary_err}; Fallback: {fb_err}"
                source_statuses.append(status)
                continue
        elif primary_err and not entries:
            status["status"] = "failed"
            status["error"] = primary_err
            source_statuses.append(status)
            continue

        status["fetched_entries"] = len(entries)
        is_google_news = "news.google.com" in used_url

        # Parse timestamps before slicing so fresh entries are never dropped
        parsed_rows: list[tuple[datetime, Any]] = []
        for entry in entries:
            dt_override = entry.get("_dt_override") if isinstance(entry, dict) else None
            pub_dt = dt_override or parse_entry_timestamp(entry)
            if pub_dt is None:
                pub_dt = ref
            if pub_dt < cutoff:
                continue
            parsed_rows.append((pub_dt, entry))

        # Sort newest first and cap per-source contribution to avoid flooding
        parsed_rows.sort(key=lambda pair: pair[0], reverse=True)
        max_per_source = 35 if is_google_news else 45

        kept = 0
        for pub_dt, entry in parsed_rows[:max_per_source]:
            title = clean_html_text(entry.get("title", ""))
            link = (entry.get("link") or "").strip()
            if not title or not _is_valid_http_url(link):
                continue

            display_source = sname
            if is_google_news:
                title, display_source = _clean_google_news_title_and_source(title, entry, sname)

            raw_desc = entry.get("summary") or entry.get("description") or ""
            snippet = clean_html_text(raw_desc)
            if not _is_meaningful_snippet(title, snippet):
                snippet = ""
            if len(snippet) > 2400:
                snippet = snippet[:2397].rsplit(" ", 1)[0] + "..."

            effective_type = "official" if src_type in ("official", "official_html") and not status["used_fallback"] else src_type
            article_id = _stable_article_id(sid, link)
            collected.append(
                Article(
                    article_id=article_id,
                    title=title,
                    url=link,
                    source_id=sid,
                    source_name=display_source,
                    source_type=effective_type,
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


_BOILERPLATE_SKIP = (
    "subscribe", "sign in", "log in", "already a subscriber", "cookie", "copyright",
    "all rights reserved", "follow us on", "download our app", "read more:", "also read",
    "click here", "advertisement", "newsletter", "terms of use", "privacy policy",
)


def extract_public_excerpt_from_html(content: bytes, max_chars: int = 2400) -> str:
    """Extract factual lead paragraphs & meta description from a public HTML page."""
    soup = BeautifulSoup(content, "html.parser")
    parts: list[str] = []

    for meta_attr, meta_val in (("property", "og:description"), ("name", "description")):
        tag = soup.find("meta", attrs={meta_attr: meta_val})
        if tag and tag.get("content"):
            desc = re.sub(r"\s+", " ", html.unescape(str(tag["content"]))).strip()
            if len(desc) >= 60 and not any(b in desc.lower() for b in _BOILERPLATE_SKIP):
                parts.append(desc)
                break

    # Remove nav/footer/script/style noise when possible
    container = soup.find("article") or soup.find("main") or soup
    seen_low: set[str] = {p.lower()[:80] for p in parts}
    total_len = sum(len(p) for p in parts)

    for p in container.find_all("p"):
        txt = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
        if len(txt) < 55:
            continue
        low = txt.lower()
        if any(b in low for b in _BOILERPLATE_SKIP):
            continue
        sig = low[:80]
        if sig in seen_low:
            continue
        seen_low.add(sig)
        parts.append(txt)
        total_len += len(txt)
        if total_len >= max_chars or len(parts) >= 8:
            break

    joined = " ".join(parts).strip()
    if len(joined) > max_chars:
        joined = joined[: max_chars - 3].rsplit(" ", 1)[0] + "..."
    return joined


def _can_fetch_robots(url: str, user_agent: str, cache: dict[str, RobotFileParser | None], timeout: int) -> bool:
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if origin not in cache:
        robots_url = f"{origin}/robots.txt"
        rp = RobotFileParser()
        try:
            resp = requests.get(robots_url, headers={"User-Agent": user_agent}, timeout=min(timeout, 5))
            if resp.status_code == 200:
                rp.parse(resp.text.splitlines())
                cache[origin] = rp
            elif resp.status_code in (401, 403):
                cache[origin] = None  # Treat blocked robots.txt conservatively as disallowed
            else:
                rp.parse([])
                cache[origin] = rp
        except requests.RequestException:
            rp.parse([])
            cache[origin] = rp
    rp_entry = cache[origin]
    if rp_entry is None:
        return False
    return rp_entry.can_fetch(user_agent, url)


def enrich_articles_with_public_excerpts(
    curated: dict[str, list[Article]],
    settings: dict[str, Any],
) -> int:
    """Enrich curated articles with factual excerpts from public, non-paywalled pages.

    Respects robots.txt, skips known paywall domains and Google News redirect wrappers,
    and never bypasses logins/subscriptions/CAPTCHAs. Returns number of enriched articles.
    """
    cfg = settings.get("excerpt_fetching", {})
    if not cfg.get("enabled", True):
        return 0

    max_fetch = int(cfg.get("max_articles_to_fetch", 32))
    timeout = int(cfg.get("timeout_seconds", 8))
    max_chars = int(cfg.get("max_chars", 2400))
    respect_robots = bool(cfg.get("respect_robots_txt", True))
    skip_domains = {d.lower().removeprefix("www.") for d in cfg.get("skip_paywall_domains", [])}
    skip_domains.update({"news.google.com", "consent.google.com"})

    ua = settings.get("user_agent", "DailyPowerEnergyBriefing/1.0 (+personal-briefing)")
    headers = {"User-Agent": ua, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}
    robots_cache: dict[str, RobotFileParser | None] = {}

    enriched = 0
    attempted = 0
    for items in curated.values():
        for art in items:
            if attempted >= max_fetch:
                return enriched
            # Only fetch when current RSS snippet is short/sparse
            if len(art.raw_snippet) >= 700:
                continue
            parsed = urlparse(art.url)
            domain = parsed.netloc.lower().removeprefix("www.")
            if any(domain == sd or domain.endswith("." + sd) for sd in skip_domains):
                continue
            if art.url.lower().endswith(".pdf"):
                continue
            if respect_robots and not _can_fetch_robots(art.url, ua, robots_cache, timeout):
                continue

            attempted += 1
            try:
                resp = requests.get(art.url, headers=headers, timeout=timeout, allow_redirects=True)
                if resp.status_code != 200:
                    continue
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "text/html" not in ctype:
                    continue
                excerpt = extract_public_excerpt_from_html(resp.content, max_chars=max_chars)
                if len(excerpt) > len(art.raw_snippet) + 80:
                    art.raw_snippet = excerpt
                    enriched += 1
            except requests.RequestException:
                continue
    return enriched
