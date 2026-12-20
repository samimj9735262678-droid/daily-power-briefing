"""Weighted categorization, regulatory order detection, and ERLDC/GRID-INDIA tagging."""

from __future__ import annotations

import re
from typing import Any

from .collector import Article

CATEGORY_KEYWORDS: dict[str, list[tuple[str, float]]] = {
    "power_sector": [
        ("nldc", 6.0), ("erldc", 7.0), ("rldc", 6.0), ("sldc", 5.5), ("grid-india", 6.0),
        ("posoco", 5.0), ("cerc", 6.0), ("cea", 4.5), ("central electricity", 5.5),
        ("ministry of power", 5.0), ("mop", 2.5), ("gna", 5.5), ("tgna", 5.5),
        ("noar", 5.0), ("dsm", 5.5), ("deviation settlement", 6.0), ("sced", 6.0),
        ("scuc", 6.0), ("dam", 2.0), ("rtm", 5.0), ("day-ahead", 4.0), ("real-time market", 4.5),
        ("ancillary service", 5.5), ("iex", 4.5), ("pxil", 4.5), ("hpx", 4.0),
        ("power exchange", 5.0), ("open access", 4.5), ("bess", 5.0),
        ("battery storage", 4.5), ("pumped hydro", 4.5), ("transmission", 3.5),
        ("substation", 3.5), ("hvdc", 4.5), ("grid security", 5.5), ("frequency", 3.0),
        ("spinning reserve", 5.0), ("renewable integration", 4.5), ("curtailment", 4.5),
        ("forecasting", 3.0), ("scheduling", 3.0), ("cross-border electricity", 5.5),
        ("nepal power", 4.0), ("bhutan hydro", 4.0), ("bangladesh power", 4.0),
        ("thermal power", 3.5), ("ntpc", 3.0), ("powergrid", 4.0), ("pgcil", 4.0),
        ("discom", 4.0), ("tariff order", 4.5), ("electricity act", 5.0),
        ("peak demand", 4.0), ("gw", 2.0), ("mw", 1.8), ("electricity", 2.5), ("power sector", 4.0),
    ],
    "energy_sector": [
        ("renewable", 3.5), ("solar", 3.5), ("wind power", 3.5), ("green hydrogen", 4.5),
        ("nuclear", 4.0), ("smr", 4.0), ("oil", 2.8), ("crude", 3.0), ("natural gas", 3.5),
        ("lng", 3.5), ("coal", 3.0), ("mnre", 4.0), ("energy security", 4.5),
        ("energy transition", 4.0), ("opec", 3.5), ("iea", 3.5), ("irena", 3.5),
        ("decarbonisation", 3.5), ("decarbonization", 3.5), ("net zero", 3.0),
        ("carbon market", 4.0), ("cct", 2.5), ("biofuel", 3.0), ("ethanol", 2.5),
    ],
    "business_economy": [
        ("rbi", 3.5), ("gdp", 3.5), ("inflation", 3.0), ("sensex", 2.5), ("nifty", 2.5),
        ("rupee", 2.5), ("budget", 3.0), ("capex", 3.0), ("infrastructure", 3.0),
        ("manufacturing", 3.0), ("psu", 3.5), ("investment", 2.2), ("earnings", 2.0),
        ("corporate", 2.0), ("economy", 2.5), ("fiscal", 2.5), ("fdi", 2.8),
        ("bond", 2.2), ("stock", 1.8), ("sebi", 2.5), ("trade deficit", 2.8),
    ],
    "international_relations": [
        ("india-us", 4.5), ("india-china", 4.5), ("india-eu", 4.5), ("geopolit", 4.0),
        ("foreign policy", 4.0), ("bilateral", 3.5), ("summit", 3.0), ("sanction", 3.5),
        ("tariff", 2.8), ("brics", 3.5), ("quad", 3.5), ("g20", 3.0),
        ("middle east", 3.0), ("red sea", 3.5), ("ukraine", 3.0), ("russia", 2.8),
        ("china", 2.2), ("united states", 2.0), ("european union", 2.5), ("neighbourhood", 3.5),
        ("bangladesh", 2.5), ("nepal", 2.5), ("bhutan", 2.5), ("sri lanka", 2.5),
    ],
}

REGULATORY_PATTERNS = [
    r"\bcerc\b", r"\bcea\b", r"\bministry of power\b", r"\bnotification\b",
    r"\bregulation\b", r"\bconsultation\b", r"\bdraft\b", r"\border\b",
    r"\bamendment\b", r"\bgazette\b", r"\bguideline\b", r"\bpetition\b",
    r"\bpublic hearing\b", r"\btariff order\b", r"\bcommittee\b",
]

MECHANISM_KEYWORDS = [
    "CERC", "CEA", "GRID-INDIA", "NLDC", "ERLDC", "RLDC", "SLDC", "MoP", "MNRE",
    "GNA", "TGNA", "NOAR", "DSM", "SCED", "SCUC", "DAM", "RTM", "IEX", "PXIL",
    "HPX", "BESS", "HVDC", "Open Access", "Ancillary Services", "IEGC", "Cross-Border Trade",
    "Green Hydrogen", "Energy Storage", "DISCOM",
]


def _keyword_matches(text: str, kw: str) -> bool:
    if len(kw) <= 4 and kw.isalpha():
        return bool(re.search(rf"\b{re.escape(kw)}\b", text))
    return kw in text


def classify_and_score(articles: list[Article], settings: dict[str, Any]) -> list[Article]:
    """Assign category, regulatory-order flag, mechanisms, and priority score."""
    weights_cfg = settings.get("category_weights", {})

    for art in articles:
        combined = f"{art.title} {art.raw_snippet}".lower()
        scores: dict[str, float] = {k: 0.0 for k in CATEGORY_KEYWORDS}

        for cat, kw_list in CATEGORY_KEYWORDS.items():
            for kw, weight in kw_list:
                if _keyword_matches(combined, kw):
                    scores[cat] += weight

        # Slight prior for the source's primary domain
        if art.default_category in scores:
            scores[art.default_category] += 2.2

        best_cat = max(scores.items(), key=lambda kv: kv[1])[0]
        if scores[best_cat] <= 0.5:
            best_cat = art.default_category
        art.category = best_cat

        # Regulatory order / consultation detection
        reg_hits = sum(1 for pat in REGULATORY_PATTERNS if re.search(pat, combined))
        art.is_regulatory_order = (
            best_cat == "power_sector"
            and reg_hits >= 2
            and any(k in combined for k in ("cerc", "cea", "ministry of power", "mop", "mnre", "grid-india", "iegc"))
        )

        # Tag mechanisms / institutions mentioned
        found_mechs: list[str] = []
        for mech in MECHANISM_KEYWORDS:
            if _keyword_matches(combined, mech.lower()):
                found_mechs.append(mech)
        art.relevant_mechanisms = found_mechs[:6]
        art.tags = list(found_mechs[:4])

        # Compute overall priority score incorporating reliability, domain fit, regulatory urgency
        cat_weight_bonus = float(weights_cfg.get(best_cat, {}).get("weight_percent", 10)) / 25.0
        reg_bonus = 6.0 if art.is_regulatory_order else 0.0
        erldc_bonus = 3.5 if any(k in combined for k in ("erldc", "eastern region", "nldc", "grid-india", "dsm", "sced", "scuc", "gna")) else 0.0
        art.priority_score = round(
            scores[best_cat] + (art.reliability_score * 1.4) + cat_weight_bonus + reg_bonus + erldc_bonus,
            2,
        )

    return articles


def select_curated_briefing(
    articles: list[Article],
    settings: dict[str, Any],
) -> dict[str, list[Article]]:
    """Select top relevant items per category respecting 50/25/15/10 weight allocation."""
    weights_cfg = settings.get("category_weights", {})
    buckets: dict[str, list[Article]] = {
        "power_sector": [],
        "energy_sector": [],
        "business_economy": [],
        "international_relations": [],
    }
    for art in articles:
        buckets.setdefault(art.category, []).append(art)

    curated: dict[str, list[Article]] = {}
    for cat, items in buckets.items():
        items.sort(key=lambda a: (a.is_regulatory_order, a.priority_score, a.published_ts), reverse=True)
        max_items = int(weights_cfg.get(cat, {}).get("max_items", 6))
        curated[cat] = items[:max_items]

    return curated
