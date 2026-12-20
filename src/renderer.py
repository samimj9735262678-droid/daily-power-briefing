"""Mobile-friendly HTML report (Sections A–F), Gmail HTML/text builder, and JSON report export."""

from __future__ import annotations

import html
import math
import re
from typing import Any

from .collector import Article


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def estimate_reading_minutes(curated: dict[str, list[Article]], wpm: int = 200) -> int:
    words = 180  # Executive brief + headings overhead
    for items in curated.values():
        for a in items:
            blob = " ".join(
                [a.title, " ".join(a.summary_bullets), a.why_it_matters, a.erldc_implications]
            )
            words += len(blob.split())
    return max(3, min(60, int(math.ceil(words / max(wpm, 120)))))


def extract_what_to_watch(curated: dict[str, list[Article]]) -> list[dict[str, str]]:
    watch_items: list[dict[str, str]] = []
    watch_pattern = re.compile(
        r"(deadline|consultation|public hearing|meeting|tender|auction|tariff order|draft|schedule|"
        r"effective from|next week|upcoming|comments invited|commission|amendment)",
        re.IGNORECASE,
    )
    for cat in ("power_sector", "energy_sector", "business_economy", "international_relations"):
        for art in curated.get(cat, []):
            combined = f"{art.title} {art.raw_snippet} {art.why_it_matters}"
            if art.is_regulatory_order or watch_pattern.search(combined):
                watch_items.append(
                    {
                        "title": art.title,
                        "source": art.source_name,
                        "category": cat,
                        "reason": (
                            "Regulatory order / consultation to monitor for compliance deadlines & grid impact."
                            if art.is_regulatory_order
                            else "Upcoming milestone, consultation, or market-moving trigger noted in reporting."
                        ),
                        "url": art.url,
                    }
                )
    return watch_items[:8]


def pick_executive_brief(curated: dict[str, list[Article]], max_items: int = 7) -> list[Article]:
    pool: list[Article] = []
    # Guarantee strong power-sector representation in Executive Brief
    pool.extend(curated.get("power_sector", [])[:4])
    pool.extend(curated.get("energy_sector", [])[:2])
    pool.extend(curated.get("business_economy", [])[:1])
    pool.extend(curated.get("international_relations", [])[:1])
    # Deduplicate by article_id while keeping top priority
    seen_ids: set[str] = set()
    unique: list[Article] = []
    for art in sorted(pool, key=lambda a: (a.is_regulatory_order, a.priority_score), reverse=True):
        if art.article_id not in seen_ids:
            seen_ids.add(art.article_id)
            unique.append(art)
    return unique[:max_items]


def build_report_json(
    date_str: str,
    generated_at_ist: str,
    curated: dict[str, list[Article]],
    source_statuses: list[dict[str, Any]],
    ai_meta: dict[str, Any],
    duplicates_removed: int,
    total_fetched: int,
    settings: dict[str, Any],
) -> dict[str, Any]:
    wpm = int(settings.get("reading_time", {}).get("words_per_minute", 200))
    reading_minutes = estimate_reading_minutes(curated, wpm=wpm)
    exec_brief = pick_executive_brief(curated, max_items=7)
    regulatory_orders = [a for a in curated.get("power_sector", []) if a.is_regulatory_order]
    watch_list = extract_what_to_watch(curated)

    ok_sources = sum(1 for s in source_statuses if s.get("status") == "ok")
    total_sources = len(source_statuses)

    return {
        "date": date_str,
        "generated_at_ist": generated_at_ist,
        "reading_time_minutes": reading_minutes,
        "counts": {
            "total_curated": sum(len(v) for v in curated.values()),
            "power_sector": len(curated.get("power_sector", [])),
            "regulatory_orders": len(regulatory_orders),
            "energy_sector": len(curated.get("energy_sector", [])),
            "business_economy": len(curated.get("business_economy", [])),
            "international_relations": len(curated.get("international_relations", [])),
            "total_fetched": total_fetched,
            "duplicates_removed": duplicates_removed,
            "sources_ok": ok_sources,
            "sources_total": total_sources,
        },
        "ai_meta": ai_meta,
        "executive_brief": [a.to_dict() for a in exec_brief],
        "regulatory_orders": [a.to_dict() for a in regulatory_orders],
        "sections": {k: [a.to_dict() for a in v] for k, v in curated.items()},
        "what_to_watch": watch_list,
        "source_statuses": source_statuses,
    }


def _render_article_card_html(art: dict[str, Any], is_email: bool = False) -> str:
    bullets_html = "".join(
        f"<li style='margin:0 0 6px 0;line-height:1.5;'>{_esc(b)}</li>"
        for b in art.get("summary_bullets", [])
    )
    mechs = art.get("relevant_mechanisms", [])
    tags_html = "".join(
        f"<span style='display:inline-block;background:#eef2ff;color:#1e40af;border:1px solid #c7d2fe;"
        f"border-radius:4px;padding:2px 7px;font-size:11px;font-weight:600;margin:0 5px 4px 0;'>{_esc(m)}</span>"
        for m in mechs
    )
    badge_bg = "#ecfdf5" if "Confirmed" in art.get("fact_status", "") else "#f1f5f9"
    badge_fg = "#065f46" if "Confirmed" in art.get("fact_status", "") else "#334155"
    reg_badge = (
        "<span style='display:inline-block;background:#fef2f2;color:#991b1b;border:1px solid #fecaca;"
        "border-radius:4px;padding:2px 7px;font-size:11px;font-weight:700;margin-right:6px;'>REGULATORY ORDER</span>"
        if art.get("is_regulatory_order")
        else ""
    )
    erldc_block = ""
    if art.get("erldc_implications"):
        erldc_block = (
            "<div style='background:#f8fafc;border-left:3px solid #0f766e;padding:8px 10px;margin:8px 0;font-size:13px;color:#0f172a;'>"
            "<strong>ERLDC / GRID-INDIA Implications:</strong> "
            f"{_esc(art['erldc_implications'])}</div>"
        )

    border_style = "1px solid #e2e8f0"
    padding = "14px 16px" if is_email else "16px 18px"
    return f"""
<article style="background:#ffffff;border:{border_style};border-radius:10px;padding:{padding};margin:0 0 14px 0;">
  <div style="margin-bottom:6px;">
    {reg_badge}
    <span style="display:inline-block;background:{badge_bg};color:{badge_fg};border-radius:4px;padding:2px 7px;font-size:11px;font-weight:600;margin-right:6px;">{_esc(art.get('fact_status', 'Reported development'))}</span>
    <span style="font-size:12px;color:#64748b;">{_esc(art.get('source_name'))} · {_esc(art.get('reliability'))} · {_esc(art.get('published_at'))}</span>
  </div>
  <h3 style="margin:4px 0 8px 0;font-size:16px;line-height:1.35;color:#0f172a;">
    <a href="{_esc(art.get('url'))}" target="_blank" rel="noopener noreferrer" style="color:#0f172a;text-decoration:none;">{_esc(art.get('title'))}</a>
  </h3>
  <ul style="margin:0 0 8px 0;padding-left:18px;font-size:14px;color:#1e293b;">{bullets_html}</ul>
  <p style="margin:6px 0;font-size:13.5px;line-height:1.5;color:#334155;"><strong>Why it matters:</strong> {_esc(art.get('why_it_matters'))}</p>
  {erldc_block}
  <div style="margin-top:8px;">{tags_html}</div>
  <div style="margin-top:8px;font-size:12.5px;">
    <a href="{_esc(art.get('url'))}" target="_blank" rel="noopener noreferrer" style="color:#1d4ed8;font-weight:600;text-decoration:none;">Read original source →</a>
  </div>
</article>"""


def render_html_report(report: dict[str, Any], dashboard_url: str = "", is_email: bool = False) -> str:
    counts = report["counts"]
    ai_meta = report["ai_meta"]
    exec_items = report.get("executive_brief", [])
    reg_items = report.get("regulatory_orders", [])
    sections = report.get("sections", {})
    watch_items = report.get("what_to_watch", [])

    exec_html = "".join(
        f"<li style='margin:0 0 8px 0;line-height:1.5;'>"
        f"<a href='{_esc(a['url'])}' target='_blank' rel='noopener noreferrer' style='color:#0f172a;font-weight:600;text-decoration:none;'>{_esc(a['title'])}</a> "
        f"<span style='color:#64748b;font-size:12px;'>({_esc(a['source_name'])})</span>"
        f"<div style='font-size:13px;color:#334155;margin-top:2px;'>{_esc(a.get('why_it_matters', ''))}</div></li>"
        for a in exec_items
    )

    reg_section_html = ""
    if reg_items:
        cards = "".join(_render_article_card_html(a, is_email=is_email) for a in reg_items)
        reg_section_html = f"""
<section id="regulatory" style="margin:24px 0;">
  <h2 style="font-size:18px;color:#991b1b;border-bottom:2px solid #fecaca;padding-bottom:6px;margin:0 0 12px 0;">CERC / CEA / MoP Orders, Regulations &amp; Consultations ({len(reg_items)})</h2>
  {cards}
</section>"""

    def render_section(sec_id: str, title: str, subtitle: str, color: str, items: list[dict[str, Any]]) -> str:
        if not items:
            body = "<p style='color:#64748b;font-size:14px;'>No new high-relevance items in this rolling 24-hour window.</p>"
        else:
            body = "".join(_render_article_card_html(a, is_email=is_email) for a in items)
        return f"""
<section id="{sec_id}" style="margin:26px 0;">
  <h2 style="font-size:19px;color:{color};border-bottom:2px solid #e2e8f0;padding-bottom:6px;margin:0 0 4px 0;">{_esc(title)}</h2>
  <p style="margin:0 0 12px 0;font-size:12.5px;color:#64748b;">{_esc(subtitle)}</p>
  {body}
</section>"""

    watch_html = "".join(
        f"<li style='margin:0 0 8px 0;line-height:1.45;'>"
        f"<a href='{_esc(w['url'])}' target='_blank' rel='noopener noreferrer' style='color:#0f172a;font-weight:600;text-decoration:none;'>{_esc(w['title'])}</a> "
        f"<span style='color:#64748b;font-size:12px;'>— {_esc(w['source'])}</span>"
        f"<div style='font-size:12.5px;color:#475569;'>{_esc(w['reason'])}</div></li>"
        for w in watch_items
    ) or "<li style='color:#64748b;'>No explicit upcoming regulatory dates detected in today's feeds.</li>"

    archive_link_html = (
        f"<a href='{_esc(dashboard_url)}' target='_blank' rel='noopener noreferrer' "
        "style='display:inline-block;background:#ffffff;color:#0f172a;padding:7px 14px;border-radius:6px;"
        "font-size:12.5px;font-weight:600;text-decoration:none;margin-top:10px;'>Open Full Dashboard &amp; Archive →</a>"
        if dashboard_url
        else ""
    )

    ai_badge_text = (
        f"Summarized via Free-Tier {ai_meta.get('model')} ({ai_meta.get('daily_requests_total')}/{ai_meta.get('daily_requests_limit')} daily reqs · ₹0)"
        if ai_meta.get("mode") == "gemini_free_tier"
        else "Extractive Summary Mode (₹0 · Free API quota protected)"
    )

    max_width = "720px" if is_email else "920px"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Daily Power &amp; Energy Intelligence Briefing — {_esc(report['date'])}</title>
</head>
<body style="margin:0;padding:0;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0f172a;">
  <div style="max-width:{max_width};margin:0 auto;padding:16px 14px 36px 14px;">
    <header style="background:#0f172a;color:#f8fafc;border-radius:12px;padding:22px 22px 18px 22px;margin-bottom:18px;">
      <div style="font-size:11px;letter-spacing:1.2px;text-transform:uppercase;color:#38bdf8;font-weight:700;">Daily Power &amp; Energy Intelligence Briefing</div>
      <h1 style="margin:6px 0 6px 0;font-size:24px;line-height:1.25;">{_esc(report['date'])} · Morning Edition (08:30 IST)</h1>
      <div style="font-size:13px;color:#cbd5e1;line-height:1.5;">
        Est. Reading Time: <strong>{counts['total_curated']} stories · ~{report['reading_time_minutes']} min</strong>
        &nbsp;|&nbsp; Sources Healthy: <strong>{counts['sources_ok']}/{counts['sources_total']}</strong>
        &nbsp;|&nbsp; Duplicates Filtered: <strong>{counts['duplicates_removed']}</strong>
      </div>
      <div style="margin-top:4px;font-size:12px;color:#cbd5e1;">
        Mix: Power <strong>{counts['power_sector']}</strong> ({counts['regulatory_orders']} Reg Orders) · Energy <strong>{counts['energy_sector']}</strong> · Business <strong>{counts['business_economy']}</strong> · IR <strong>{counts['international_relations']}</strong>
      </div>
      <div style="margin-top:6px;font-size:12px;color:#93c5fd;">{_esc(ai_badge_text)}</div>
      {archive_link_html}
    </header>

    <section id="executive-brief" style="background:#ffffff;border:1px solid #cbd5e1;border-left:5px solid #0284c7;border-radius:10px;padding:16px 18px;margin-bottom:20px;">
      <h2 style="font-size:18px;color:#0f172a;margin:0 0 4px 0;">A. Executive Brief (3–5 min)</h2>
      <p style="margin:0 0 10px 0;font-size:12.5px;color:#64748b;">Top {len(exec_items)} developments requiring immediate attention today.</p>
      <ol style="margin:0;padding-left:20px;font-size:14px;">{exec_html}</ol>
    </section>

    {render_section("power-sector", "B. Power Sector (50% Priority)", "Target 15–25 min · Grid ops (NLDC/RLDC/SLDC), CERC/CEA/MoP, GNA/TGNA/NOAR/DSM/SCED/SCUC, DAM/RTM, BESS, hydro & transmission", "#0f766e", sections.get("power_sector", []))}
    {reg_section_html}
    {render_section("energy-sector", "C. Energy Sector (25% Priority)", "Target 5–10 min · Renewables, solar, wind, green hydrogen, nuclear, oil, gas, coal & energy security", "#b45309", sections.get("energy_sector", []))}
    {render_section("business-economy", "D. Business & Economy (15% Priority)", "Target 5–8 min · Macroeconomy, infrastructure, manufacturing, PSU developments & investments", "#1d4ed8", sections.get("business_economy", []))}
    {render_section("international-relations", "E. International Relations (10% Priority)", "Target 5–8 min · Geopolitics, India-US / India-China / India-EU, neighbourhood & energy diplomacy", "#6d28d9", sections.get("international_relations", []))}

    <section id="what-to-watch" style="background:#fffbeb;border:1px solid #fde68a;border-radius:10px;padding:16px 18px;margin-top:24px;">
      <h2 style="font-size:18px;color:#92400e;margin:0 0 4px 0;">F. What to Watch</h2>
      <p style="margin:0 0 10px 0;font-size:12.5px;color:#92400e;">Upcoming regulatory deadlines, consultations, meetings &amp; market triggers.</p>
      <ul style="margin:0;padding-left:18px;font-size:13.5px;">{watch_html}</ul>
    </section>

    <footer style="margin-top:26px;padding-top:14px;border-top:1px solid #cbd5e1;font-size:12px;color:#64748b;line-height:1.5;">
      Generated at {_esc(report['generated_at_ist'])} · Zero-cost cloud automation (₹0/month API spend cap) ·
      {_esc(ai_meta.get('notice', ''))}
      <br />All links point directly to original publishers; paywalls and robots.txt are respected.
    </footer>
  </div>
</body>
</html>"""


def render_plain_text_email(report: dict[str, Any], dashboard_url: str = "") -> str:
    lines = [
        f"DAILY POWER & ENERGY INTELLIGENCE BRIEFING — {report['date']} (08:30 IST)",
        f"Reading time: ~{report['reading_time_minutes']} min | Stories: {report['counts']['total_curated']} | Sources OK: {report['counts']['sources_ok']}/{report['counts']['sources_total']}",
        "",
        "A. EXECUTIVE BRIEF",
    ]
    for i, a in enumerate(report.get("executive_brief", []), 1):
        lines.append(f"{i}. {a['title']} ({a['source_name']})")
        lines.append(f"   {a.get('url')}")
    for key, label in [
        ("power_sector", "B. POWER SECTOR (50%)"),
        ("energy_sector", "C. ENERGY SECTOR (25%)"),
        ("business_economy", "D. BUSINESS & ECONOMY (15%)"),
        ("international_relations", "E. INTERNATIONAL RELATIONS (10%)"),
    ]:
        lines.extend(["", label])
        for a in report.get("sections", {}).get(key, []):
            lines.append(f"- {a['title']} [{a['source_name']}]")
            lines.append(f"  {a.get('url')}")
    if dashboard_url:
        lines.extend(["", f"Full Dashboard & Archive: {dashboard_url}"])
    return "\n".join(lines)
