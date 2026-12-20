"""Gemini Free-Tier-Only summarizer with rich descriptive writing, summary caching, quota guard, and strong extractive fallback.

Strict Zero-Cost API Policy:
- Only calls models explicitly listed in settings['gemini']['allowed_free_models'].
- Never activates billing or falls back to a paid model.
- Caches AI summaries per (url_hash, model) to eliminate redundant API requests.
- Stops Gemini calls immediately on HTTP 400/402/403/404/429 or daily request limit breach.
- Gracefully falls back to enhanced descriptive extractive summarization so briefing delivery never breaks.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

import requests

from .collector import Article
from .storage import StateStore, today_ist_str

SIGNAL_TERMS = {
    "cerc", "cea", "nldc", "erldc", "rldc", "sldc", "grid-india", "mop", "mnre",
    "gna", "tgna", "noar", "dsm", "sced", "scuc", "dam", "rtm", "iex", "pxil",
    "bess", "hydro", "thermal", "transmission", "hvdc", "mw", "gw", "gwh", "tariff",
    "order", "regulation", "consultation", "deadline", "security", "frequency",
    "renewable", "solar", "wind", "hydrogen", "nuclear", "lng", "coal", "oil",
    "rbi", "gdp", "capex", "india", "china", "eu", "us", "opec", "discom", "crore",
}

_NO_TEMP_MODELS = {"gemini-helium"}

_FIGURE_REGEX = re.compile(
    r"(?:₹|rs\.?|usd|\$)\s?\d[\d,.]*(?:\s?(?:crore|cr|lakh|billion|bn|million|mn|trillion|kwh|mwh))?"
    r"|\b\d[\d,.]*\s?(?:gw|mw|gwh|mwh|kwh|bu|mu|ckm|mva|kv|hz|%|percent|per cent|mtpa|mmscmd|barrels?|bpd)\b"
    r"|\b(?:fy\s?\d{2,4}|20\d{2}[-–]\d{2,4})\b",
    re.IGNORECASE,
)


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _split_sentences(text: str) -> list[str]:
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9₹\"'“])", text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 30]


def _extract_key_figures(text: str) -> list[str]:
    seen: set[str] = set()
    found: list[str] = []
    for m in _FIGURE_REGEX.finditer(text):
        val = re.sub(r"\s+", " ", m.group(0)).strip(" ,.;:")
        key = val.lower()
        if key not in seen and len(val) >= 2:
            seen.add(key)
            found.append(val)
        if len(found) >= 6:
            break
    return found


def extractive_summarize_article(art: Article) -> None:
    """Enhanced zero-cost descriptive summarizer preserving factual sentences, figures, and context."""
    combined = f"{art.title}. {art.raw_snippet}".strip()
    art.key_figures = _extract_key_figures(combined)

    sentences = _split_sentences(art.raw_snippet)
    if sentences:
        # Preserve lead sentence for narrative clarity, then pick highest-signal distinct sentences
        selected: list[str] = []
        seen_sig: set[str] = set()

        lead = sentences[0]
        selected.append(lead)
        seen_sig.add(lead.lower()[:60])

        scored = []
        for idx, s in enumerate(sentences[1:], start=1):
            low = s.lower()
            hits = sum(1 for term in SIGNAL_TERMS if term in low)
            num_bonus = 2 if re.search(r"\d", s) else 0
            # Slight preference for earlier paragraphs for coherence
            recency_bonus = max(0.0, 1.5 - idx * 0.15)
            scored.append((hits + num_bonus + recency_bonus, idx, s))

        scored.sort(key=lambda x: x[0], reverse=True)
        for _, idx, s in sorted(scored[:5], key=lambda x: x[1]):
            sig = s.lower()[:60]
            if sig not in seen_sig:
                seen_sig.add(sig)
                selected.append(s)

        art.summary_bullets = selected[:6]
        # Build a readable background paragraph from remaining context sentences
        if len(sentences) >= 2:
            art.background_context = (
                f"Published by {art.source_name} ({art.reliability}) on {art.published_at}. "
                + " ".join(selected[:3])
            )
            if len(art.background_context) > 650:
                art.background_context = art.background_context[:647].rsplit(" ", 1)[0] + "..."
        else:
            art.background_context = (
                f"Published by {art.source_name} ({art.reliability}) on {art.published_at}. "
                f"Only a brief public excerpt was available from the feed; refer to the original source for full tables and annexures."
            )
    else:
        art.summary_bullets = [
            f"Headline report ({art.source_name}): {art.title}.",
            "This publisher's RSS feed only provides a headline without a public excerpt, and paywalls/robots.txt restrictions are respected.",
            "Click 'Read original source' below for full data, quotes, and official document details.",
        ]
        art.background_context = (
            f"Indexed from {art.source_name} ({art.reliability}) on {art.published_at}. "
            "No public body excerpt could be retrieved automatically (common for Google News redirect links or subscription-gated sites)."
        )

    mechs = ", ".join(art.relevant_mechanisms[:5])
    figs = ", ".join(art.key_figures[:4])
    low_title = combined.lower()

    if art.source_type == "official":
        art.fact_status = "Confirmed official fact"
    elif any(k in art.title.lower() for k in ("opinion", "explained", "analysis", "editorial", "column", "view:")):
        art.fact_status = "Analysis / opinion"
    elif art.reliability_score >= 4:
        art.fact_status = "Reported development"
    else:
        art.fact_status = "Reported claim"

    if art.category in ("power_energy", "power_sector", "energy_sector"):
        if art.is_regulatory_order:
            art.why_it_matters = (
                f"Direct regulatory or policy action involving {mechs or 'Indian power-sector governance'}"
                f"{f' (key figures noted: {figs})' if figs else ''}. "
                "Regulatory orders, draft amendments, and guidelines directly alter compliance obligations, tariff recovery, or market rules — review the primary notification for exact effective dates and stakeholder comment deadlines."
            )
            art.erldc_implications = (
                "Assess procedural impacts on scheduling, dispatch optimization, GNA/TGNA/NOAR open-access processing, "
                "deviation settlement (DSM) accounting, ancillary service deployment, and regional grid security coordination across ERLDC/GRID-INDIA interfaces."
            )
        elif any(k in low_title for k in ("bess", "battery", "storage", "pumped hydro", "ramp")):
            art.why_it_matters = (
                f"Storage and grid flexibility address India's widening midday solar surplus and sharp evening peak ramp"
                f"{f' ({mechs})' if mechs else ''}{f' — figures cited: {figs}' if figs else ''}. "
                "Timely commissioning lowers curtailment risk and eases reliance on costly peak gas/thermal imports."
            )
            art.erldc_implications = (
                "Track commissioning timelines, round-trip efficiency, duration specs, and grid-forming mandates affecting peak adequacy, "
                "SRAS/TRAS ancillary reserves, and inter-regional transmission congestion management."
            )
        elif any(k in low_title for k in ("iex", "pxil", "hpx", "rtm", "dam", "exchange", "open access", "noar", "tgna")):
            art.why_it_matters = (
                f"Power-exchange and open-access signals reveal short-term demand-supply tightness and bidding behaviour"
                f"{f' ({mechs})' if mechs else ''}{f' — figures cited: {figs}' if figs else ''}. "
                "Changes in clearing volume or price bands influence DISCOM procurement strategies and generator scheduling."
            )
            art.erldc_implications = (
                "Monitor Real-Time Market (RTM) and Day-Ahead Market (DAM) clearing prices, ATC/TTC corridor margins, "
                "and open-access scheduling volumes coordinated through NOAR."
            )
        elif any(k in low_title for k in ("coal", "lng", "oil", "gas", "nuclear", "hydrogen", "solar", "wind")):
            art.why_it_matters = (
                f"Fuel availability, clean-energy capacity additions, and transition economics directly shape India's generation mix and marginal cost of power"
                f"{f' ({mechs})' if mechs else ''}{f' — figures cited: {figs}' if figs else ''}."
            )
            art.erldc_implications = (
                "Evaluate medium-term effects on thermal/gas fuel cost, variable renewable generation forecasting error, "
                "reserve adequacy, and seasonal energy-balance planning."
            )
        else:
            art.why_it_matters = (
                f"Power & energy development affecting grid reliability, capacity expansion, or market economics"
                f"{f' ({mechs})' if mechs else ''}{f' — figures cited: {figs}' if figs else ''}. "
                "Verify exact contract terms, MW/GW figures, and timelines in the linked primary source."
            )
            art.erldc_implications = (
                "Monitor for operational spillovers impacting demand-supply balance, transmission corridor loading, "
                "outage coordination, or renewable integration margins."
            )
    elif art.category == "business_economy":
        art.why_it_matters = (
            f"Macroeconomic, industrial, or PSU capital-allocation signal{f' ({figs})' if figs else ''} "
            "relevant to India's electricity demand trajectory, industrial load growth, and utility financing costs."
        )
        art.erldc_implications = "Indirect operational relevance: track for impacts on industrial peak load growth, PSU capex, and DISCOM liquidity."
    else:
        art.why_it_matters = (
            f"Geopolitical or international trade development{f' ({mechs or figs})' if (mechs or figs) else ''} "
            "with potential knock-on effects on India's energy security, LNG/coal shipping, or cross-border power partnerships."
        )
        art.erldc_implications = "Watch for energy-import cost volatility, supply-chain disruptions (solar/BESS minerals), or cross-border electricity trade developments."

    art.summarized_by = "extractive"


def _extract_json_array(text: str) -> list[dict[str, Any]] | None:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict) and isinstance(parsed.get("articles"), list):
            return parsed["articles"]
    except json.JSONDecodeError:
        match = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError:
                return None
    return None


def _build_batch_prompt(batch: list[Article]) -> str:
    items_payload = []
    for idx, art in enumerate(batch):
        items_payload.append(
            {
                "index": idx,
                "headline": art.title,
                "source": art.source_name,
                "published_at": art.published_at,
                "category": art.category,
                "excerpt": art.raw_snippet[:2000],
                "detected_mechanisms": art.relevant_mechanisms,
            }
        )
    return (
        "You are a senior Indian power-sector and energy intelligence analyst writing a comprehensive, "
        "easy-to-understand morning dossier (~8–10 printable pages total) for a grid operations engineer at ERLDC / GRID-INDIA.\n"
        "Strict rules:\n"
        "1. Rely ONLY on the provided headline and excerpt. Never fabricate numbers, dates, order numbers, quotes, or URLs. If an excerpt is sparse, clearly state what is reported and what needs verification in the original source.\n"
        "2. Write clearly and descriptively in plain professional English so a busy reader fully understands WHAT happened, WHO is involved, KEY NUMBERS/DATES, and WHY it matters without having to click every link.\n"
        "3. Distinguish confirmed official facts, reported claims, and editorial opinions.\n"
        "4. Return STRICTLY a JSON array (no markdown outside JSON) with one object per input item using these keys:\n"
        "   - index (int)\n"
        "   - background_context (2-4 informative sentences setting context: who/what/where/when and background)\n"
        "   - summary_bullets (list of 5-7 descriptive factual bullets; each bullet 18-35 words where source allows)\n"
        "   - key_figures (list of up to 6 concrete numbers/MW/GW/INR/%/dates mentioned in the excerpt, or empty list)\n"
        "   - why_it_matters (2-3 clear sentences explaining strategic, financial, or policy significance)\n"
        "   - erldc_implications (2-3 sentences specifically addressing Indian grid ops, ERLDC/GRID-INDIA/NLDC/SLDC, scheduling, DSM/SCED/SCUC/GNA/RTM/DAM/BESS, or 'No direct operational impact; monitor macro/geopolitical context.')\n"
        "   - fact_status (one of: 'Confirmed official fact', 'Reported development', 'Reported claim', 'Analysis / opinion')\n"
        "   - relevant_mechanisms (list of up to 6 short tags like CERC, GNA, DSM, SCED, DAM, RTM, BESS, etc.)\n\n"
        f"Articles JSON:\n{json.dumps(items_payload, ensure_ascii=False)}"
    )


def _apply_summary_payload(art: Article, item: dict[str, Any], model_label: str) -> None:
    bullets = item.get("summary_bullets")
    if isinstance(bullets, list) and bullets:
        art.summary_bullets = [str(b).strip() for b in bullets[:7] if str(b).strip()]
    if item.get("background_context"):
        art.background_context = str(item["background_context"]).strip()
    if isinstance(item.get("key_figures"), list):
        art.key_figures = [str(f).strip() for f in item["key_figures"][:6] if str(f).strip()]
    if item.get("why_it_matters"):
        art.why_it_matters = str(item["why_it_matters"]).strip()
    if item.get("erldc_implications"):
        art.erldc_implications = str(item["erldc_implications"]).strip()
    if item.get("fact_status"):
        art.fact_status = str(item["fact_status"]).strip()
    if isinstance(item.get("relevant_mechanisms"), list):
        art.relevant_mechanisms = [str(m).strip() for m in item["relevant_mechanisms"][:6] if str(m).strip()]
    art.summarized_by = model_label


def summarize_articles(
    curated: dict[str, list[Article]],
    settings: dict[str, Any],
    store: StateStore,
) -> dict[str, Any]:
    """Summarize curated articles using Gemini Free Tier when safely available, else enhanced extractive fallback."""
    gemini_cfg = settings.get("gemini", {})
    allowed_models = list(
        gemini_cfg.get(
            "allowed_free_models",
            ["gemini-3.5-flash-lite", "gemini-helium", "gemini-4-hydrogen", "gemini-3.8-flash"],
        )
    )
    requested_model = (os.getenv("GEMINI_MODEL") or gemini_cfg.get("default_model") or allowed_models[0]).strip()
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    max_rpd = int(gemini_cfg.get("max_requests_per_day", 20))
    batch_size = max(1, int(gemini_cfg.get("max_batch_size", 3)))
    min_sleep = float(gemini_cfg.get("min_seconds_between_requests", 5))
    base_url = gemini_cfg.get("base_url", "https://generativelanguage.googleapis.com/v1beta/models").rstrip("/")

    today = today_ist_str()
    quota_now = store.get_today_quota(today)
    all_articles: list[Article] = [a for items in curated.values() for a in items]

    for art in all_articles:
        extractive_summarize_article(art)

    report_meta: dict[str, Any] = {
        "mode": "extractive_fallback",
        "model": None,
        "requests_made_this_run": 0,
        "daily_requests_total": quota_now["requests"],
        "daily_requests_limit": max_rpd,
        "articles_ai_summarized": 0,
        "articles_cached": 0,
        "articles_extractive": len(all_articles),
        "circuit_breaker_triggered": False,
        "notice": "",
    }

    if not gemini_cfg.get("enabled", True):
        report_meta["notice"] = "Gemini disabled in config; used enhanced zero-cost extractive summaries."
        return report_meta

    if not api_key:
        report_meta["notice"] = "No GEMINI_API_KEY configured; used enhanced zero-cost extractive summaries."
        return report_meta

    if requested_model not in allowed_models:
        report_meta["notice"] = (
            f"Model '{requested_model}' is NOT in the verified free-tier allowlist {allowed_models} "
            "(note: gemini-2.5-flash/pro were deprecated Dec 1, 2026). "
            "Blocked automatically to protect ₹0 spend cap; used enhanced extractive summaries."
        )
        report_meta["circuit_breaker_triggered"] = True
        return report_meta

    # Prioritize Power & Energy first (70% bucket)
    ordered_articles = (
        curated.get("power_energy", [])
        + curated.get("power_sector", [])
        + curated.get("energy_sector", [])
        + curated.get("business_economy", [])
        + curated.get("international_relations", [])
    )

    summary_cache = store.load_summary_cache()
    cached_hits = 0
    to_summarize: list[Article] = []
    for art in ordered_articles:
        cache_key = f"v2:{requested_model}:{art.article_id}"
        cached = summary_cache.get(cache_key)
        if isinstance(cached, dict) and cached.get("summary_bullets"):
            _apply_summary_payload(art, cached, f"gemini:{requested_model} (cached)")
            cached_hits += 1
        else:
            to_summarize.append(art)

    if not to_summarize:
        report_meta["mode"] = "gemini_free_tier" if cached_hits > 0 else "extractive_fallback"
        report_meta["model"] = requested_model if cached_hits > 0 else None
        report_meta["articles_ai_summarized"] = cached_hits
        report_meta["articles_cached"] = cached_hits
        report_meta["articles_extractive"] = max(0, len(all_articles) - cached_hits)
        report_meta["notice"] = f"All {cached_hits} articles served from summary cache (0 new API calls; ₹0)."
        return report_meta

    if quota_now["requests"] >= max_rpd:
        report_meta["articles_ai_summarized"] = cached_hits
        report_meta["articles_cached"] = cached_hits
        report_meta["articles_extractive"] = max(0, len(all_articles) - cached_hits)
        report_meta["notice"] = (
            f"Daily free-tier safety cap reached ({quota_now['requests']}/{max_rpd} requests). "
            "Stopped Gemini calls automatically; used enhanced extractive summaries for remaining items."
        )
        report_meta["circuit_breaker_triggered"] = True
        return report_meta

    batches = [to_summarize[i : i + batch_size] for i in range(0, len(to_summarize), batch_size)]
    endpoint = f"{base_url}/{requested_model}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}

    ai_new_count = 0
    reqs_this_run = 0
    last_req_ts = 0.0
    stopped_reason = None
    cache_dirty = False

    for batch in batches:
        current_quota = store.get_today_quota(today)
        if current_quota["requests"] >= max_rpd:
            stopped_reason = f"Reached daily request safety cap ({max_rpd})."
            report_meta["circuit_breaker_triggered"] = True
            break

        wait = min_sleep - (time.time() - last_req_ts)
        if last_req_ts > 0 and wait > 0:
            time.sleep(wait)

        prompt = _build_batch_prompt(batch)
        gen_cfg: dict[str, Any] = {
            "maxOutputTokens": int(gemini_cfg.get("max_output_tokens", 8192)),
            "responseMimeType": "application/json",
        }
        if requested_model not in _NO_TEMP_MODELS:
            gen_cfg["temperature"] = float(gemini_cfg.get("temperature", 0.2))

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
        }

        last_req_ts = time.time()
        try:
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=75)
        except requests.RequestException as exc:
            store.add_quota_usage(today, requests_delta=1, errors_delta=1)
            reqs_this_run += 1
            stopped_reason = f"Network error calling Gemini API ({str(exc)[:100]}); switched to enhanced extractive fallback."
            report_meta["circuit_breaker_triggered"] = True
            break

        reqs_this_run += 1
        in_tok = _estimate_tokens(prompt)

        if resp.status_code in (400, 402, 403, 404, 429):
            store.add_quota_usage(today, requests_delta=1, input_tokens_delta=in_tok, errors_delta=1)
            stopped_reason = (
                f"Gemini returned HTTP {resp.status_code} (quota exhausted, key/billing restriction, or model unavailable). "
                "Circuit breaker triggered — never falling back to a paid model. Using enhanced extractive summaries for remaining items."
            )
            report_meta["circuit_breaker_triggered"] = True
            break

        if resp.status_code != 200:
            store.add_quota_usage(today, requests_delta=1, input_tokens_delta=in_tok, errors_delta=1)
            stopped_reason = f"Gemini returned HTTP {resp.status_code}; remaining items kept extractive."
            break

        try:
            body = resp.json()
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            out_tok = _estimate_tokens(text)
        except (KeyError, IndexError, ValueError, TypeError):
            store.add_quota_usage(today, requests_delta=1, input_tokens_delta=in_tok, errors_delta=1)
            continue

        store.add_quota_usage(today, requests_delta=1, input_tokens_delta=in_tok, output_tokens_delta=out_tok)
        parsed = _extract_json_array(text)
        if not parsed:
            continue

        for item in parsed:
            if not isinstance(item, dict):
                continue
            idx = item.get("index")
            if not isinstance(idx, int) or idx < 0 or idx >= len(batch):
                continue
            art = batch[idx]
            _apply_summary_payload(art, item, f"gemini:{requested_model}")
            summary_cache[f"v2:{requested_model}:{art.article_id}"] = {
                "background_context": art.background_context,
                "summary_bullets": art.summary_bullets,
                "key_figures": art.key_figures,
                "why_it_matters": art.why_it_matters,
                "erldc_implications": art.erldc_implications,
                "fact_status": art.fact_status,
                "relevant_mechanisms": art.relevant_mechanisms,
                "cached_date": today,
            }
            cache_dirty = True
            ai_new_count += 1

    if cache_dirty:
        store.save_summary_cache(summary_cache)

    total_ai = cached_hits + ai_new_count
    final_quota = store.get_today_quota(today)
    report_meta["model"] = requested_model if total_ai > 0 else None
    report_meta["mode"] = "gemini_free_tier" if total_ai > 0 else "extractive_fallback"
    report_meta["requests_made_this_run"] = reqs_this_run
    report_meta["daily_requests_total"] = final_quota["requests"]
    report_meta["articles_ai_summarized"] = total_ai
    report_meta["articles_cached"] = cached_hits
    report_meta["articles_extractive"] = max(0, len(all_articles) - total_ai)
    report_meta["notice"] = stopped_reason or (
        f"Summarized {total_ai}/{len(all_articles)} articles using free-tier {requested_model} "
        f"({cached_hits} cached, {final_quota['requests']}/{max_rpd} daily requests used; ₹0 cost)."
    )
    return report_meta
