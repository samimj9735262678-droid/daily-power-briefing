"""Deep analysis engine for user-marked IMPORTANT articles.

Works strictly at ₹0:
- Uses Gemini Free Tier (same allowlist + circuit breaker as summarizer) when GEMINI_API_KEY is set.
- Falls back cleanly to a rich deterministic analysis (key figures, stakeholders, timeline across
  historical reports, verification checklist, and open questions) when no API key is configured.
- Persists completed analyses in docs/analyses/ so they display inside the portal's ★ Deep Analyses tab.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import requests

from .storage import load_json, now_ist, save_json, today_ist_str
from .summarizer import _NO_TEMP_MODELS, _extract_key_figures

ROOT = Path(__file__).resolve().parent.parent

KNOWN_ENTITIES = [
    "CERC", "CEA", "MoP", "Ministry of Power", "MNRE", "GRID-INDIA", "NLDC", "ERLDC",
    "RLDC", "SLDC", "NTPC", "POWERGRID", "PGCIL", "NHPC", "NLC", "GAIL", "ONGC",
    "Coal India", "IEX", "PXIL", "HPX", "BESS", "FDRE", "ALMM", "GNA", "TGNA", "NOAR",
    "DSM", "SCED", "SCUC", "DAM", "RTM", "HVDC", "DISCOM", "RBI", "SEBI", "IEA", "IRENA",
    "OPEC", "LNG", "CBAM", "EU", "China", "US", "India", "Pakistan", "Germany", "Ukraine", "Russia",
]


def _make_analysis_id(url: str, title: str) -> str:
    return hashlib.sha256(f"{url}|{title}".encode("utf-8")).hexdigest()[:14]


def _find_related_archive_stories(root: Path, title: str, snippet: str, exclude_url: str, limit: int = 6) -> list[dict[str, str]]:
    reports_dir = root / "docs" / "reports"
    if not reports_dir.exists():
        return []
    blob = f"{title} {snippet}".lower()
    title_tokens = {t for t in re.findall(r"[a-z0-9]{4,}", title.lower()) if t not in {"with", "from", "that", "this", "over", "into", "amid", "says", "india", "power", "energy"}}
    entities = [e for e in KNOWN_ENTITIES if re.search(rf"\b{re.escape(e.lower())}\b", blob)]

    matches: list[tuple[int, dict[str, str]]] = []
    seen_urls: set[str] = {exclude_url.strip()}
    for rpath in sorted(reports_dir.glob("20??-??-??.json"), reverse=True)[:30]:
        report = load_json(rpath, {})
        date = report.get("date", rpath.stem)
        for items in (report.get("sections") or {}).values():
            for art in items:
                u = (art.get("url") or "").strip()
                if not u or u in seen_urls:
                    continue
                other_blob = f"{art.get('title', '')} {art.get('raw_snippet', '')}".lower()
                ent_hits = sum(1 for e in entities if re.search(rf"\b{re.escape(e.lower())}\b", other_blob))
                tok_hits = sum(1 for t in title_tokens if t in other_blob)
                score = ent_hits * 2 + tok_hits
                if score >= 3:
                    seen_urls.add(u)
                    matches.append(
                        (
                            score,
                            {
                                "date": date,
                                "title": art.get("title", ""),
                                "source": art.get("source_name", ""),
                                "url": u,
                                "match_score": str(score),
                            },
                        )
                    )
    matches.sort(key=lambda x: (x[0], x[1]["date"]), reverse=True)
    return [m[1] for m in matches[:limit]]


def _deterministic_deep_analysis(
    title: str,
    source: str,
    snippet: str,
    published_at: str,
    related: list[dict[str, str]],
) -> dict[str, Any]:
    combined = f"{title}. {snippet}".strip()
    figures = _extract_key_figures(combined)
    entities = [e for e in KNOWN_ENTITIES if re.search(rf"\b{re.escape(e.lower())}\b", combined.lower())]

    low = combined.lower()
    if any(k in low for k in ("tender", "bid", "auction", "rfp", "awarded", "winner", "tariff")):
        story_type = "Tender / Auction / Market Transaction"
        checklist = [
            "Confirm winning/quoted tariff, capacity (MW/MWh), and contract duration in the tender document.",
            "Check commissioning timeline, liquidated damages, and viability gap funding (VGF) conditions.",
            "Verify technical specs (grid-forming inverter, round-trip efficiency, peak-hour delivery).",
        ]
    elif any(k in low for k in ("regulation", "order", "draft", "approved", "amendment", "policy", "guideline", "deviation")):
        story_type = "Policy / Regulatory Development"
        checklist = [
            "Review the official notification for effective date and applicability across states/developers.",
            "Check whether transitional exemptions or grandfathering clauses apply to existing projects.",
            "Note any stakeholder comment window, hearing date, or compliance deadline.",
        ]
    elif any(k in low for k in ("oil", "lng", "gas", "strait of hormuz", "sanction", "opec", "war", "strike", "bridge")):
        story_type = "Energy Security / Geopolitical Event"
        checklist = [
            "Track Brent crude, Asian spot LNG, and freight/insurance shifts over the next 3–7 days.",
            "Monitor Indian import exposure (PSU refiners, city gas, and gas-based generation).",
            "Watch official government advisories and alternative shipping/supply routing.",
        ]
    else:
        story_type = "Sector / Market Development"
        checklist = [
            "Cross-check headline figures against primary company filings or official releases.",
            "Identify affected states, utilities, manufacturers, or transmission corridors.",
            "Track follow-up announcements over the next 7–14 days for confirmed milestones.",
        ]

    trend_note = (
        f"Found {len(related)} related stor{'y' if len(related) == 1 else 'ies'} in recent archived briefings — indicating an active, developing topic."
        if related
        else "No closely matching stories found in the recent local archive yet (likely a new or emerging development)."
    )

    return {
        "analysis_mode": "deterministic_zero_cost",
        "story_type": story_type,
        "executive_summary": snippet if snippet else f"Marked important from {source} ({published_at}): {title}.",
        "key_entities": entities[:10],
        "key_figures": figures,
        "detailed_findings": [
            f"Classification: {story_type}.",
            f"Primary source: {source or 'Unknown'} (published {published_at or 'date not supplied'}).",
            trend_note,
            *(
                [f"Quantities / financial metrics identified: {', '.join(figures)}."]
                if figures
                else ["No explicit numeric metrics appeared in the feed snippet — check original link for exact figures."]
            ),
        ],
        "verification_checklist": checklist,
        "open_questions": [
            "What are the confirmed implementation timelines and effective dates?",
            "Which Indian utilities, states, developers, or supply chains are most directly exposed?",
            "Are there linked follow-up orders, tenders, or market reactions expected in the coming week?",
        ],
        "related_archive": related,
    }


def _try_gemini_deep_analysis(
    title: str,
    source: str,
    snippet: str,
    published_at: str,
    related: list[dict[str, str]],
    settings: dict[str, Any],
) -> dict[str, Any] | None:
    gemini_cfg = settings.get("gemini", {})
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key or not gemini_cfg.get("enabled", True):
        return None
    allowed = list(gemini_cfg.get("allowed_free_models", ["gemini-3.5-flash-lite"]))
    model = (os.getenv("GEMINI_MODEL") or gemini_cfg.get("default_model") or allowed[0]).strip()
    if model not in allowed:
        return None

    base_url = gemini_cfg.get("base_url", "https://generativelanguage.googleapis.com/v1beta/models").rstrip("/")
    endpoint = f"{base_url}/{model}:generateContent"
    prompt = (
        "You are a senior power & energy research analyst conducting a focused DEEP ANALYSIS "
        "of a single news item the user explicitly marked as IMPORTANT.\n"
        "Rely strictly on the provided facts — never fabricate numbers, order IDs, quotes, or URLs. "
        "Do NOT include a 'Why it matters' heading.\n"
        "Return STRICTLY a JSON object with keys:\n"
        "- story_type (short label)\n"
        "- executive_summary (3-5 clear factual sentences)\n"
        "- key_entities (list of up to 10 orgs/regions/mechanisms)\n"
        "- key_figures (list of up to 8 concrete figures/dates from the input)\n"
        "- detailed_findings (list of 5-8 thorough analytical bullet points)\n"
        "- verification_checklist (list of 3-5 concrete things to verify in primary docs)\n"
        "- open_questions (list of 3-4 strategic follow-up questions)\n\n"
        f"Article:\nTitle: {title}\nSource: {source}\nPublished: {published_at}\n"
        f"Excerpt: {snippet[:3200]}\nRelated Archive Headlines: {json.dumps(related[:5], ensure_ascii=False)}"
    )
    gen_cfg: dict[str, Any] = {"maxOutputTokens": 4096, "responseMimeType": "application/json"}
    if model not in _NO_TEMP_MODELS:
        gen_cfg["temperature"] = 0.2

    try:
        resp = requests.post(
            endpoint,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": gen_cfg},
            timeout=60,
        )
        if resp.status_code != 200:
            return None
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
        parsed = json.loads(text)
        if isinstance(parsed, dict) and parsed.get("detailed_findings"):
            parsed["analysis_mode"] = f"gemini_free_tier:{model}"
            parsed["related_archive"] = related
            return parsed
    except Exception:
        return None
    return None


def analyze_important_article(
    root: Path,
    title: str,
    url: str,
    source: str = "",
    snippet: str = "",
    published_at: str = "",
) -> dict[str, Any]:
    settings = load_json(root / "config" / "settings.json", {})
    aid = _make_analysis_id(url, title)
    ts_ist = now_ist().strftime("%Y-%m-%d %H:%M IST")

    related = _find_related_archive_stories(root, title, snippet, exclude_url=url, limit=6)
    analysis = _try_gemini_deep_analysis(title, source, snippet, published_at, related, settings)
    if analysis is None:
        analysis = _deterministic_deep_analysis(title, source, snippet, published_at, related)

    record = {
        "id": aid,
        "title": title,
        "url": url,
        "source": source,
        "published_at": published_at or today_ist_str(),
        "analyzed_at_ist": ts_ist,
        **analysis,
    }

    analyses_dir = root / "docs" / "analyses"
    analyses_dir.mkdir(parents=True, exist_ok=True)
    save_json(analyses_dir / f"{aid}.json", record)

    index_path = analyses_dir / "index.json"
    existing = load_json(index_path, {"analyses": []}).get("analyses", [])
    summary_entry = {
        "id": aid,
        "title": title,
        "source": source,
        "url": url,
        "story_type": record.get("story_type", "Analysis"),
        "analysis_mode": record.get("analysis_mode", "deterministic_zero_cost"),
        "analyzed_at_ist": ts_ist,
        "path": f"analyses/{aid}.json",
    }
    updated = [e for e in existing if e.get("id") != aid]
    updated.insert(0, summary_entry)
    save_json(index_path, {"analyses": updated[:100], "updated_at": now_ist().isoformat()})
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="Deep-analyze an article marked IMPORTANT in the portal.")
    parser.add_argument("--title", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--source", default="")
    parser.add_argument("--snippet", default="")
    parser.add_argument("--published-at", default="")
    args = parser.parse_args()

    rec = analyze_important_article(
        root=ROOT,
        title=args.title.strip(),
        url=args.url.strip(),
        source=args.source.strip(),
        snippet=args.snippet.strip(),
        published_at=args.published_at.strip(),
    )
    print(f"[OK] Saved deep analysis {rec['id']} ({rec['analysis_mode']}) -> docs/analyses/{rec['id']}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
