"""Unified 70/18/12 categorization, strict relevance gates, regulatory detection, and ERLDC/GRID-INDIA tagging."""

from __future__ import annotations

import re
from typing import Any

from .collector import Article

# Excludes non-energy false positives like "soya oil", "edible oil", "palm oil", entertainment, etc.
ENERGY_EXCLUSION_PATTERNS = [
    r"\b(soya|soybean|palm|edible|cooking|mustard|sunflower|coconut|olive|hair|essential|vegetable)\s+oil\b",
    r"\b(premiere|box office|dalai lama|movie|film|netflix|celebrity|cricket|ipl|football|bollywood|hollywood)\b",
    r"\b(bsf|crpf|battalion|terrorism|murder|robbery|rape|accident\s+kills)\b",
]

# Non-power generic phrases that should not slip into Power & Energy via default_category prior
POWER_NEGATIVE_PATTERNS = [
    r"\b(power\s+of\s+attorney|political\s+power|military\s+power|soft\s+power|superpower|star\s+power|staying\s+power)\b",
    r"\b(affordability\s+crises|premiere|box office|dalai lama|bsf\s+battalion)\b",
]

CATEGORY_KEYWORDS: dict[str, list[tuple[str, float]]] = {
    "power_energy": [
        # Grid operations & regulatory (highest signal)
        ("nldc", 6.5), ("erldc", 7.5), ("rldc", 6.5), ("sldc", 6.0), ("grid-india", 6.5),
        ("posoco", 5.5), ("cerc", 6.5), ("cea", 5.0), ("central electricity", 6.0),
        ("state electricity regulatory", 5.5), ("serc", 4.5), ("aptel", 5.5),
        ("ministry of power", 5.5), ("electricity grid", 5.5), ("grid code", 6.0), ("iegc", 6.5),
        ("gna", 5.5), ("tgna", 5.5), ("noar", 5.5), ("dsm", 5.5), ("deviation settlement", 6.5),
        ("sced", 6.5), ("scuc", 6.5), ("rtm", 5.0), ("day-ahead market", 5.5),
        ("day ahead market", 5.5), ("real-time market", 5.0), ("ancillary service", 6.0),
        ("iex", 5.0), ("pxil", 5.0), ("hpx", 4.5), ("power exchange", 5.5),
        ("open access", 5.0), ("bess", 5.5), ("battery energy storage", 5.5),
        ("battery storage", 5.0), ("pumped hydro", 5.0), ("pumped storage", 5.0),
        ("transmission", 4.0), ("substation", 4.0), ("hvdc", 5.0), ("ists", 4.5),
        ("grid security", 6.0), ("grid frequency", 5.0), ("spinning reserve", 5.5),
        ("renewable integration", 5.0), ("curtailment", 4.5), ("forecasting", 3.0),
        ("scheduling", 3.5), ("cross-border electricity", 6.0), ("nepal power", 4.5),
        ("bhutan hydro", 4.5), ("bangladesh power", 4.5), ("thermal power", 4.0),
        ("thermal plant", 4.0), ("coal-fired", 4.0), ("hydropower", 4.0), ("hydro power", 4.0),
        ("ntpc", 3.8), ("powergrid", 4.5), ("pgcil", 4.5), ("nhpc", 3.8), ("dvc", 4.0),
        ("discom", 4.5), ("discoms", 4.5), ("tariff order", 5.0), ("power tariff", 4.5),
        ("electricity tariff", 4.5), ("electricity act", 5.5), ("peak demand", 4.5),
        ("peak power", 4.5), ("power demand", 4.0), ("electricity demand", 4.0),
        ("electricity supply", 4.0), ("smart meter", 3.5), ("eesl", 3.5), ("pfc", 3.0),
        ("blackout", 4.5), ("outage", 3.8), ("grid", 2.5), ("electricity", 3.2),
        ("power sector", 4.5), ("power plant", 4.0), ("power market", 5.0),
        ("power purchase", 4.5), ("ppa", 4.0), ("capacity addition", 3.8),
        ("installed capacity", 3.5), ("gw", 2.0), ("mw", 1.8), ("kwh", 2.2), ("mwh", 2.2), ("gwh", 2.5),
        # Broader energy sector (merged into 70% Power & Energy)
        ("renewable energy", 4.8), ("renewable", 4.0), ("solar", 4.0), ("wind power", 4.5),
        ("wind energy", 4.5), ("offshore wind", 4.5), ("green hydrogen", 5.0),
        ("electrolyser", 4.5), ("electrolyzer", 4.5), ("nuclear power", 4.8), ("nuclear energy", 4.8),
        ("nuclear", 4.0), ("smr", 4.2), ("crude oil", 4.5), ("brent crude", 4.5),
        ("oil price", 4.0), ("oil prices", 4.0), ("oil and gas", 4.5), ("oil & gas", 4.5),
        ("deepwater", 3.5), ("natural gas", 4.0), ("lng", 4.2), ("gas pipeline", 4.0),
        ("oil pipeline", 4.0), ("coal", 3.5), ("coal india", 4.2), ("mnre", 4.8),
        ("ongc", 3.8), ("gail", 3.5), ("bpcl", 3.2), ("hpcl", 3.2), ("iocl", 3.2),
        ("energy security", 4.8), ("energy transition", 4.5), ("opec", 4.0),
        ("iea", 4.0), ("irena", 4.0), ("decarbonisation", 3.8), ("decarbonization", 3.8),
        ("net zero", 3.5), ("carbon market", 4.2), ("carbon credit", 4.0),
        ("cbam", 4.0), ("energy storage", 4.2), ("biofuel", 3.2), ("ethanol", 2.8),
        ("solar module", 4.0), ("polysilicon", 3.8), ("almm", 4.5),
    ],
    "business_economy": [
        ("rbi", 3.8), ("gdp", 3.8), ("inflation", 3.2), ("sensex", 2.5), ("nifty", 2.5),
        ("rupee", 2.5), ("budget", 3.0), ("capex", 3.5), ("infrastructure", 3.2),
        ("manufacturing", 3.2), ("psu", 3.8), ("investment", 2.4), ("earnings", 2.0),
        ("ipo", 2.5), ("corporate", 2.0), ("economy", 2.6), ("fiscal", 2.6), ("fdi", 3.0),
        ("bond", 2.2), ("stock", 1.8), ("sebi", 2.5), ("trade deficit", 3.0),
        ("interest rate", 3.0), ("repo rate", 3.5), ("industrial production", 3.5), ("iip", 3.0),
    ],
    "international_relations": [
        ("india-us", 4.8), ("india-china", 4.8), ("india-eu", 4.8), ("india-canada", 4.2),
        ("india-russia", 4.5), ("india-japan", 4.2), ("geopolit", 4.2),
        ("foreign policy", 4.2), ("foreign minister", 3.5), ("bilateral", 3.5), ("summit", 3.0),
        ("sanction", 3.8), ("trade pact", 3.5), ("cepa", 3.5), ("fta", 3.2),
        ("brics", 4.0), ("quad", 3.8), ("g20", 3.2), ("middle east", 3.2),
        ("strait of hormuz", 4.5), ("red sea", 4.0), ("ukraine", 3.2), ("russia", 2.8),
        ("china", 2.4), ("united states", 2.0), ("european union", 2.8),
        ("neighbourhood", 3.5), ("bangladesh", 2.5), ("nepal", 2.5), ("bhutan", 2.5),
        ("sri lanka", 2.5), ("opec+", 4.0), ("diplomacy", 3.5),
    ],
}

REGULATORY_PATTERNS = [
    r"\bcerc\b", r"\bcea\b", r"\baptel\b", r"\bserc\b", r"\bministry of power\b", r"\bmnre\b",
    r"\bnotification\b", r"\bregulation\b", r"\bconsultation\b", r"\bdraft\b",
    r"\border\b", r"\bamendment\b", r"\bgazette\b", r"\bguideline\b", r"\bpetition\b",
    r"\bpublic hearing\b", r"\btariff order\b", r"\bsop\b", r"\bmanual\b", r"\bcircular\b",
]

REGULATORY_BODY_TOKENS = (
    "cerc", "cea", "ministry of power", "grid-india", "iegc", "mnre", "aptel", "serc", "nldc", "erldc",
)

MECHANISM_KEYWORDS = [
    "CERC", "CEA", "GRID-INDIA", "NLDC", "ERLDC", "RLDC", "SLDC", "MoP", "MNRE",
    "GNA", "TGNA", "NOAR", "DSM", "SCED", "SCUC", "DAM", "RTM", "IEX", "PXIL",
    "HPX", "BESS", "HVDC", "Open Access", "Ancillary Services", "IEGC", "Cross-Border Trade",
    "Green Hydrogen", "Energy Storage", "DISCOM", "ALMM", "CBAM", "LNG", "APTEL", "IEA", "IRENA",
]


def _keyword_matches(text: str, kw: str) -> bool:
    if len(kw) <= 4 and kw.isalpha():
        return bool(re.search(rf"\b{re.escape(kw)}\b", text))
    return kw in text


def _has_exclusion(text: str, patterns: list[str]) -> bool:
    return any(re.search(pat, text) for pat in patterns)


def classify_and_score(articles: list[Article], settings: dict[str, Any]) -> list[Article]:
    """Assign unified category (power_energy / business_economy / international_relations) and score."""
    weights_cfg = settings.get("category_weights", {})
    kept: list[Article] = []

    for art in articles:
        # Drop short/generic/menu titles (e.g. "CEA APPLICATION")
        if len(art.title.strip().split()) < 4:
            continue

        title_low = art.title.lower()
        combined = f"{art.title} {art.raw_snippet}".lower()

        if _has_exclusion(combined, ENERGY_EXCLUSION_PATTERNS):
            continue

        # Weight headline matches higher than body snippet matches so a passing mention
        # of "crude oil" in a rupee/Sensex story doesn't misclassify it as Power & Energy.
        raw_scores: dict[str, float] = {k: 0.0 for k in CATEGORY_KEYWORDS}
        title_scores: dict[str, float] = {k: 0.0 for k in CATEGORY_KEYWORDS}
        for cat, kw_list in CATEGORY_KEYWORDS.items():
            for kw, weight in kw_list:
                if _keyword_matches(title_low, kw):
                    title_scores[cat] += weight * 1.4
                    raw_scores[cat] += weight * 1.4
                elif _keyword_matches(combined, kw):
                    raw_scores[cat] += weight * 0.85

        if _has_exclusion(combined, POWER_NEGATIVE_PATTERNS):
            raw_scores["power_energy"] = 0.0
            title_scores["power_energy"] = 0.0

        # FX/stock headline guard: keep Sensex/Nifty/Rupee/Gold/IPO in business_economy
        # unless the headline itself mentions electricity/grid/power-sector assets.
        if re.search(r"\b(rupee|sensex|nifty|stock markets?|gold|ipo|bond yield)\b", title_low) and not re.search(
            r"\b(electricity|power grid|power plant|power sector|bess|solar|wind|ntpc|powergrid|discom|transmission|hydropower|nuclear|green hydrogen)\b",
            title_low,
        ):
            raw_scores["power_energy"] = min(raw_scores["power_energy"], 1.5)
            title_scores["power_energy"] = 0.0

        default_cat = art.default_category
        if default_cat in ("power_sector", "energy_sector"):
            default_cat = "power_energy"

        prior_scores = dict(raw_scores)
        if default_cat == "power_energy":
            if raw_scores["power_energy"] > 0:
                prior_scores["power_energy"] += 2.0
        elif default_cat in prior_scores:
            prior_scores[default_cat] += 1.6

        best_cat = max(prior_scores.items(), key=lambda kv: kv[1])[0]
        best_raw = raw_scores[best_cat]

        # Mandatory relevance gates — prioritize genuine relevance & depth
        if best_cat == "power_energy" and best_raw < 3.0:
            alt_cat = max(("business_economy", "international_relations"), key=lambda c: raw_scores[c])
            if raw_scores[alt_cat] >= 2.8:
                best_cat = alt_cat
                best_raw = raw_scores[alt_cat]
            else:
                continue
        elif best_raw < 2.6:
            continue

        art.category = best_cat

        reg_hits = sum(1 for pat in REGULATORY_PATTERNS if re.search(pat, combined))
        has_reg_body = any(_keyword_matches(combined, k) for k in REGULATORY_BODY_TOKENS)
        art.is_regulatory_order = best_cat == "power_energy" and reg_hits >= 2 and has_reg_body

        found_mechs: list[str] = []
        for mech in MECHANISM_KEYWORDS:
            if _keyword_matches(combined, mech.lower()):
                found_mechs.append(mech)
        art.relevant_mechanisms = found_mechs[:6]
        art.tags = list(found_mechs[:4])

        cat_weight_bonus = float(weights_cfg.get(best_cat, {}).get("weight_percent", 12)) / 25.0
        reg_bonus = 5.0 if art.is_regulatory_order else 0.0
        snippet_bonus = 1.8 if len(art.raw_snippet) >= 160 else 0.0
        erldc_bonus = 4.0 if any(
            _keyword_matches(combined, k)
            for k in ("erldc", "nldc", "grid-india", "dsm", "sced", "scuc", "gna", "tgna", "noar", "iegc", "cerc", "cea", "bess", "rtm", "dam", "hvdc", "discom", "ntpc", "powergrid", "fdre")
        ) else 0.0
        art.priority_score = round(
            best_raw + (art.reliability_score * 1.4) + cat_weight_bonus + reg_bonus + erldc_bonus + snippet_bonus,
            2,
        )
        kept.append(art)

    return kept


def _estimate_card_words(art: Article) -> int:
    # Conservative estimate matching rendered HTML card (title + context + bullets + metadata)
    snippet_words = len((art.raw_snippet or "").split())
    return max(90, min(280, snippet_words + 65))


def select_curated_briefing(
    articles: list[Article],
    settings: dict[str, Any],
) -> dict[str, list[Article]]:
    """Select high-priority D/D-1 stories targeting 10 full pages (11–12 allowed for major news)."""
    weights_cfg = settings.get("category_weights", {})
    rt_cfg = settings.get("reading_time", {})
    target_pages = int(rt_cfg.get("target_pages", 10))
    max_pages = int(rt_cfg.get("max_printable_pages", 12))
    words_per_page = int(rt_cfg.get("words_per_page", 380))
    target_words = target_pages * words_per_page
    max_words = max_pages * words_per_page

    ordered_cats = ("power_energy", "business_economy", "international_relations")
    buckets: dict[str, list[Article]] = {c: [] for c in ordered_cats}
    for art in articles:
        cat = "power_energy" if art.category in ("power_sector", "energy_sector") else art.category
        buckets.setdefault(cat, []).append(art)

    for cat in buckets:
        buckets[cat].sort(key=lambda a: (a.priority_score, a.is_regulatory_order, a.published_ts), reverse=True)

    # First pass: take configured balanced baseline (min_items up to max_items while respecting 70/18/12)
    curated: dict[str, list[Article]] = {c: [] for c in ordered_cats}
    used_words = 200
    pe_min = int(weights_cfg.get("power_energy", {}).get("min_items", 14))
    pe_max = int(weights_cfg.get("power_energy", {}).get("max_items", 26))
    biz_min = int(weights_cfg.get("business_economy", {}).get("min_items", 4))
    biz_max = int(weights_cfg.get("business_economy", {}).get("max_items", 7))
    ir_min = int(weights_cfg.get("international_relations", {}).get("min_items", 3))
    ir_max = int(weights_cfg.get("international_relations", {}).get("max_items", 5))

    for cat, cap in (("power_energy", pe_min), ("business_economy", biz_min), ("international_relations", ir_min)):
        for art in buckets.get(cat, [])[:cap]:
            w = _estimate_card_words(art)
            if used_words + w > max_words and len(curated[cat]) >= 2:
                break
            curated[cat].append(art)
            used_words += w

    # Second pass: keep adding high-value D/D-1 stories until ~10 full pages (stopping before 12 pages)
    max_map = {"power_energy": pe_max, "business_economy": biz_max, "international_relations": ir_max}
    # Weighted round-robin order mirroring 70 / 18 / 12
    cycle = ("power_energy", "power_energy", "power_energy", "business_economy", "power_energy", "international_relations")
    progressed = True
    while used_words < target_words and progressed:
        progressed = False
        for cat in cycle:
            if used_words >= target_words:
                break
            idx = len(curated[cat])
            pool = buckets.get(cat, [])
            if idx >= len(pool) or idx >= max_map[cat]:
                continue
            cand = pool[idx]
            w = _estimate_card_words(cand)
            if used_words + w > max_words:
                continue
            curated[cat].append(cand)
            used_words += w
            progressed = True

    return curated
