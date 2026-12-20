"""Gemini Free-Tier-Only summarizer with summary caching, hard quota guard, circuit breaker, and extractive fallback.

Strict Zero-Cost API Policy:
- Only calls models explicitly listed in settings['gemini']['allowed_free_models'].
- Never activates billing or falls back to a paid model.
- Caches AI summaries per (url_hash, model) to eliminate redundant API requests.
- Stops Gemini calls immediately on HTTP 400/402/403/404/429 or daily request limit breach.
- Gracefully falls back to deterministic extractive summarization so briefing delivery never breaks.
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
    "bess", "hydro", "thermal", "transmission", "hvdc", "mw", "gw", "tariff",
    "order", "regulation", "consultation", "deadline", "security", "frequency",
    "renewable", "solar", "wind", "hydrogen", "nuclear", "lng", "coal", "oil",
    "rbi", "gdp", "capex", "india", "china", "eu", "us", "opec", "discom",
}

# Models where custom temperature sampling parameter is ignored or discouraged
_NO_TEMP_MODELS = {"gemini-helium"}


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _split_sentences(text: str) -> list[str]:
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 25]


def extractive_summarize_article(art: Article) -> None:
    """Zero-cost, deterministic fallback summarizer preserving factual source phrasing."""
    sentences = _split_sentences(art.raw_snippet)
    if sentences:
        scored = []
        for s in sentences:
            low = s.lower()
            hits = sum(1 for term in SIGNAL_TERMS if term in low)
            scored.append((hits, len(s), s))
        scored.sort(key=lambda x: (x[0], -abs(x[1] - 135)), reverse=True)
        bullets = [x[2] for x in scored[:4]]
    else:
        bullets = [
            f"Headline report ({art.source_name}): {art.title}.",
            "Full article text is not reproduced here to respect publisher terms; open the original source link for figures and dates.",
        ]

    if len(bullets) == 1 and art.raw_snippet and bullets[0] != art.raw_snippet:
        bullets.append(art.raw_snippet[:280])

    art.summary_bullets = bullets[:4]

    mechs = ", ".join(art.relevant_mechanisms[:4])
    low_title = art.title.lower()
    if art.source_type == "official":
        art.fact_status = "Confirmed official fact"
    elif any(k in low_title for k in ("opinion", "explained", "analysis", "editorial", "column", "view:")):
        art.fact_status = "Analysis / opinion"
    elif art.reliability_score >= 4:
        art.fact_status = "Reported development"
    else:
        art.fact_status = "Reported claim"

    if art.category == "power_sector":
        if art.is_regulatory_order:
            art.why_it_matters = (
                f"Official regulatory or policy action touching {mechs or 'Indian power-sector frameworks'}. "
                "Review the primary notification for effective dates, compliance criteria, and comment deadlines."
            )
            art.erldc_implications = (
                "Assess impacts on scheduling, dispatch procedures, open-access/NOAR approvals, "
                "DSM accounting, and regional grid security coordination across ERLDC/GRID-INDIA interfaces."
            )
        elif any(k in low_title for k in ("bess", "storage", "pumped hydro", "ramp")):
            art.why_it_matters = (
                f"Storage and flexibility directly address midday solar surplus and evening peak ramping"
                f"{f' ({mechs})' if mechs else ''}."
            )
            art.erldc_implications = (
                "Track commissioning timelines and round-trip/grid-forming specs affecting peak adequacy, "
                "ancillary reserves, and congestion management."
            )
        elif any(k in low_title for k in ("iex", "pxil", "hpx", "rtm", "dam", "tariff", "exchange")):
            art.why_it_matters = (
                f"Market clearing and tariff signals reflect supply-demand tightness and generator bidding behaviour"
                f"{f' ({mechs})' if mechs else ''}."
            )
            art.erldc_implications = (
                "Monitor DAM/RTM clearing prices, corridor congestion, and TGNA/open-access scheduling trends."
            )
        else:
            art.why_it_matters = (
                f"Relevant to Indian electricity grid operations and market planning"
                f"{f' ({mechs})' if mechs else ''}. Verify quantitative details in the original report."
            )
            art.erldc_implications = (
                "Monitor for operational spillovers affecting demand-supply balance, transmission loading, "
                "or renewable integration margins."
            )
    elif art.category == "energy_sector":
        art.why_it_matters = (
            f"Affects India's fuel availability, generation mix, or energy transition costs"
            f"{f' ({mechs})' if mechs else ''}."
        )
        art.erldc_implications = "Indirect medium-term impact on thermal/gas fuel cost, RE capacity additions, and storage deployment."
    elif art.category == "business_economy":
        art.why_it_matters = (
            "Macroeconomic, industrial, or corporate capital-allocation signal relevant to electricity "
            "demand growth and utility balance sheets."
        )
        art.erldc_implications = "Track for implications on industrial load growth, PSU capex, and DISCOM liquidity."
    else:
        art.why_it_matters = (
            "Geopolitical or trade development with potential ramifications for India's energy security, "
            "commodity shipping, or cross-border power partnerships."
        )
        art.erldc_implications = "Watch for LNG/coal import cost, supply-chain, or cross-border electricity cooperation impacts."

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
                "snippet": art.raw_snippet[:800],
                "detected_mechanisms": art.relevant_mechanisms,
            }
        )
    return (
        "You are a senior Indian power-sector and energy intelligence analyst preparing a morning briefing "
        "for a grid operations engineer at ERLDC / GRID-INDIA.\n"
        "Strict rules:\n"
        "1. Rely ONLY on the provided headline and snippet. Never fabricate numbers, dates, orders, or URLs.\n"
        "2. Distinguish confirmed facts, reported claims, and editorial opinions.\n"
        "3. Use clear, concise, professional English.\n"
        "4. Return STRICTLY a JSON array (no markdown outside JSON) with one object per input item using these keys:\n"
        "   - index (int)\n"
        "   - summary_bullets (list of 3-4 short factual bullets)\n"
        "   - why_it_matters (1-2 sentences)\n"
        "   - erldc_implications (1-2 sentences specifically addressing Indian grid ops/ERLDC/GRID-INDIA/markets when relevant, else 'No direct operational impact; monitor context.')\n"
        "   - fact_status (one of: 'Confirmed official fact', 'Reported development', 'Reported claim', 'Analysis / opinion')\n"
        "   - relevant_mechanisms (list of up to 5 short tags like CERC, GNA, DSM, SCED, DAM, RTM, BESS, etc.)\n\n"
        f"Articles JSON:\n{json.dumps(items_payload, ensure_ascii=False)}"
    )


def _apply_summary_payload(art: Article, item: dict[str, Any], model_label: str) -> None:
    bullets = item.get("summary_bullets")
    if isinstance(bullets, list) and bullets:
        art.summary_bullets = [str(b).strip() for b in bullets[:5] if str(b).strip()]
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
    """Summarize curated articles using Gemini Free Tier when safely available, else extractive fallback."""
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
    batch_size = max(1, int(gemini_cfg.get("max_batch_size", 5)))
    min_sleep = float(gemini_cfg.get("min_seconds_between_requests", 6))
    base_url = gemini_cfg.get("base_url", "https://generativelanguage.googleapis.com/v1beta/models").rstrip("/")

    today = today_ist_str()
    quota_now = store.get_today_quota(today)
    all_articles: list[Article] = [a for items in curated.values() for a in items]

    # Always initialize with extractive summaries so every article has safe, valid output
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
        report_meta["notice"] = "Gemini disabled in config; used zero-cost extractive summaries."
        return report_meta

    if not api_key:
        report_meta["notice"] = "No GEMINI_API_KEY configured; used zero-cost extractive summaries."
        return report_meta

    if requested_model not in allowed_models:
        report_meta["notice"] = (
            f"Model '{requested_model}' is NOT in the verified free-tier allowlist {allowed_models} "
            "(note: gemini-2.5-flash/pro were deprecated Dec 1, 2026). "
            "Blocked automatically to protect ₹0 spend cap; used extractive summaries."
        )
        report_meta["circuit_breaker_triggered"] = True
        return report_meta

    # Prioritize Power Sector first so limited free quota always covers highest priority items
    ordered_articles = (
        curated.get("power_sector", [])
        + curated.get("energy_sector", [])
        + curated.get("business_economy", [])
        + curated.get("international_relations", [])
    )

    summary_cache = store.load_summary_cache()
    cached_hits = 0
    to_summarize: list[Article] = []
    for art in ordered_articles:
        cache_key = f"{requested_model}:{art.article_id}"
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
            "Stopped Gemini calls automatically; used extractive summaries for remaining items."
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
            "maxOutputTokens": int(gemini_cfg.get("max_output_tokens", 4096)),
            "responseMimeType": "application/json",
        }
        if requested_model not in _NO_TEMP_MODELS:
            gen_cfg["temperature"] = float(gemini_cfg.get("temperature", 0.15))

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
        }

        last_req_ts = time.time()
        try:
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=55)
        except requests.RequestException as exc:
            store.add_quota_usage(today, requests_delta=1, errors_delta=1)
            reqs_this_run += 1
            stopped_reason = f"Network error calling Gemini API ({str(exc)[:100]}); switched to extractive fallback."
            report_meta["circuit_breaker_triggered"] = True
            break

        reqs_this_run += 1
        in_tok = _estimate_tokens(prompt)

        if resp.status_code in (400, 402, 403, 404, 429):
            store.add_quota_usage(today, requests_delta=1, input_tokens_delta=in_tok, errors_delta=1)
            stopped_reason = (
                f"Gemini returned HTTP {resp.status_code} (quota exhausted, key/billing restriction, or model unavailable). "
                "Circuit breaker triggered — never falling back to a paid model. Using extractive summaries for remaining items."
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
            summary_cache[f"{requested_model}:{art.article_id}"] = {
                "summary_bullets": art.summary_bullets,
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
