"""Mobile-friendly max 10-page printable HTML dossier, Gmail anti-clipping HTML/text builder, and JSON export."""

from __future__ import annotations

import html
import math
import re
from typing import Any

from .collector import Article


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _article_word_count(a: Article) -> int:
    blob = " ".join(
        [
            a.title,
            a.background_context,
            " ".join(a.summary_bullets),
            " ".join(a.key_figures),
        ]
    )
    return len(blob.split())


def estimate_reading_and_pages(
    curated: dict[str, list[Article]],
    wpm: int = 190,
    words_per_page: int = 380,
    max_pages: int = 12,
) -> tuple[int, int, int]:
    words = 180
    for items in curated.values():
        for a in items:
            words += _article_word_count(a)
    reading_mins = max(3, min(50, int(math.ceil(words / max(wpm, 120)))))
    est_pages = max(1, min(max_pages, int(math.ceil(words / max(words_per_page, 250)))))
    return words, reading_mins, est_pages


def extract_what_to_watch(curated: dict[str, list[Article]]) -> list[dict[str, str]]:
    watch_items: list[dict[str, str]] = []
    watch_pattern = re.compile(
        r"(deadline|consultation|public hearing|meeting|tender|auction|tariff order|draft|schedule|"
        r"effective from|next week|upcoming|comments invited|commission|amendment|bid)",
        re.IGNORECASE,
    )
    for cat in ("power_energy", "business_economy", "international_relations"):
        for art in curated.get(cat, []):
            combined = f"{art.title} {art.raw_snippet}"
            if art.is_regulatory_order or watch_pattern.search(combined):
                watch_items.append(
                    {
                        "title": art.title,
                        "source": art.source_name,
                        "category": cat,
                        "reason": (
                            "Regulatory / policy item noted in D or D-1 news."
                            if art.is_regulatory_order
                            else "Upcoming tender, deadline, meeting, or milestone noted in reporting."
                        ),
                        "url": art.url,
                    }
                )
    return watch_items[:10]


def pick_executive_brief(curated: dict[str, list[Article]], max_items: int = 8) -> list[Article]:
    pool: list[Article] = []
    pool.extend(curated.get("power_energy", [])[:6])
    pool.extend(curated.get("business_economy", [])[:2])
    pool.extend(curated.get("international_relations", [])[:2])
    seen_ids: set[str] = set()
    unique: list[Article] = []
    for art in sorted(pool, key=lambda a: (a.priority_score, a.is_regulatory_order), reverse=True):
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
    rt_cfg = settings.get("reading_time", {})
    wpm = int(rt_cfg.get("words_per_minute", 190))
    words_per_page = int(rt_cfg.get("words_per_page", 380))
    target_pages = int(rt_cfg.get("target_pages", 10))
    max_pages = int(rt_cfg.get("max_printable_pages", 12))
    total_words, reading_minutes, est_pages = estimate_reading_and_pages(
        curated,
        wpm=wpm,
        words_per_page=words_per_page,
        max_pages=max_pages,
    )
    exec_brief = pick_executive_brief(curated, max_items=8)
    pe_items = curated.get("power_energy", [])
    regulatory_orders = [a for a in pe_items if a.is_regulatory_order]
    watch_list = extract_what_to_watch(curated)

    ok_sources = sum(1 for s in source_statuses if s.get("status") == "ok")
    total_sources = len(source_statuses)

    return {
        "date": date_str,
        "generated_at_ist": generated_at_ist,
        "window_policy": "D / D-1 only (IST)",
        "total_words": total_words,
        "reading_time_minutes": reading_minutes,
        "estimated_pages": est_pages,
        "target_pages": target_pages,
        "max_printable_pages": max_pages,
        "counts": {
            "total_curated": sum(len(v) for v in curated.values()),
            "power_energy": len(pe_items),
            "regulatory_orders": len(regulatory_orders),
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


def _render_article_card_html(art: dict[str, Any], is_email: bool = False, compact: bool = False) -> str:
    bullets = art.get("summary_bullets", [])
    if compact:
        bullets = bullets[:3]
    bullets_html = "".join(
        f"<li style='margin:0 0 6px 0;line-height:1.55;'>{_esc(b)}</li>"
        for b in bullets
    )
    bg_ctx = art.get("background_context", "")
    bg_html = (
        f"<p style='margin:6px 0 9px 0;font-size:13.5px;line-height:1.55;color:#1e293b;'>"
        f"<strong>Context:</strong> {_esc(bg_ctx)}</p>"
        if bg_ctx and not compact
        else ""
    )
    figures = art.get("key_figures", [])
    figs_html = ""
    if figures:
        chips = "".join(
            f"<span style='display:inline-block;background:#f0fdf4;color:#166534;border:1px solid #bbf7d0;"
            f"border-radius:4px;padding:1px 6px;font-size:11px;font-weight:700;margin:0 5px 4px 0;'>{_esc(f)}</span>"
            for f in figures[:6]
        )
        figs_html = f"<div style='margin:4px 0 8px 0;font-size:11.5px;color:#166534;'><strong>Key Figures:</strong> {chips}</div>"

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
        "border-radius:4px;padding:2px 7px;font-size:11px;font-weight:700;margin-right:6px;'>POLICY / ORDER</span>"
        if art.get("is_regulatory_order")
        else ""
    )

    padding = "14px 16px" if is_email else "18px 20px"
    return f"""
<article class="story-card" style="background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;padding:{padding};margin:0 0 14px 0;page-break-inside:avoid;break-inside:avoid;">
  <div style="margin-bottom:6px;">
    {reg_badge}
    <span style="display:inline-block;background:{badge_bg};color:{badge_fg};border-radius:4px;padding:2px 7px;font-size:11px;font-weight:600;margin-right:6px;">{_esc(art.get('fact_status', 'Reported development'))}</span>
    <span style="font-size:12px;color:#64748b;">{_esc(art.get('source_name'))} · {_esc(art.get('reliability'))} · {_esc(art.get('published_at'))}</span>
  </div>
  <h3 style="margin:4px 0 8px 0;font-size:16.5px;line-height:1.35;color:#0f172a;">
    <a href="{_esc(art.get('url'))}" target="_blank" rel="noopener noreferrer" style="color:#0f172a;text-decoration:none;">{_esc(art.get('title'))}</a>
  </h3>
  {bg_html}
  {figs_html}
  <ul style="margin:0 0 9px 0;padding-left:18px;font-size:14px;color:#1e293b;">{bullets_html}</ul>
  <div style="margin-top:8px;">{tags_html}</div>
  <div style="margin-top:8px;font-size:12.5px;">
    <a href="{_esc(art.get('url'))}" target="_blank" rel="noopener noreferrer" style="color:#1d4ed8;font-weight:600;text-decoration:none;">Read original source →</a>
  </div>
</article>"""


def _assemble_report_html(
    report: dict[str, Any],
    dashboard_url: str,
    is_email: bool,
    compact_cards: bool,
) -> str:
    counts = report["counts"]
    ai_meta = report["ai_meta"]
    exec_items = report.get("executive_brief", [])
    reg_items = report.get("regulatory_orders", [])
    sections = report.get("sections", {})
    watch_items = report.get("what_to_watch", [])
    pe_items = sections.get("power_energy") or sections.get("power_sector", [])
    biz_items = sections.get("business_economy", [])
    ir_items = sections.get("international_relations", [])

    exec_html = "".join(
        f"<li style='margin:0 0 8px 0;line-height:1.5;'>"
        f"<a href='{_esc(a['url'])}' target='_blank' rel='noopener noreferrer' style='color:#0f172a;font-weight:600;text-decoration:none;'>{_esc(a['title'])}</a> "
        f"<span style='color:#64748b;font-size:12px;'>({_esc(a['source_name'])} · {_esc(a.get('published_at', ''))})</span></li>"
        for a in exec_items
    )

    reg_section_html = ""
    if reg_items:
        cards = "".join(_render_article_card_html(a, is_email=is_email, compact=compact_cards) for a in reg_items)
        reg_section_html = f"""
<section id="regulatory" style="margin:24px 0;">
  <h2 style="font-size:18px;color:#991b1b;border-bottom:2px solid #fecaca;padding-bottom:6px;margin:0 0 12px 0;">Key Policy &amp; Regulatory News ({len(reg_items)})</h2>
  {cards}
</section>"""

    def render_section(sec_id: str, title: str, subtitle: str, color: str, items: list[dict[str, Any]]) -> str:
        if not items:
            body = "<p style='color:#64748b;font-size:14px;'>No high-relevance items published on D or D-1 (IST).</p>"
        else:
            body = "".join(_render_article_card_html(a, is_email=is_email, compact=compact_cards) for a in items)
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
    ) or "<li style='color:#64748b;'>No explicit upcoming milestones detected in D / D-1 feeds.</li>"

    full_report_url = f"{dashboard_url.rstrip('/')}/reports/{report['date']}.html" if dashboard_url else ""
    archive_link_html = (
        f"<div style='margin-top:10px;'>"
        f"<a href='{_esc(dashboard_url)}' target='_blank' rel='noopener noreferrer' "
        "style='display:inline-block;background:#ffffff;color:#0f172a;padding:7px 14px;border-radius:6px;"
        "font-size:12.5px;font-weight:600;text-decoration:none;margin-right:8px;'>Open Dashboard &amp; Archive →</a>"
        f"<a href='{_esc(full_report_url)}' target='_blank' rel='noopener noreferrer' "
        "style='display:inline-block;background:#0284c7;color:#ffffff;padding:7px 14px;border-radius:6px;"
        "font-size:12.5px;font-weight:600;text-decoration:none;'>Printable Edition (≤10 Pages) →</a>"
        f"</div>"
        if dashboard_url
        else ""
    )

    clip_note = (
        f"<div style='background:#eff6ff;border:1px solid #bfdbfe;border-radius:8px;padding:10px 12px;margin-bottom:14px;font-size:12.5px;color:#1e3a8a;'>"
        f"Condensed email view to stay under Gmail's 102 KB clipping limit. "
        f"<a href='{_esc(full_report_url or dashboard_url)}' style='color:#1d4ed8;font-weight:700;'>Open full detailed edition →</a></div>"
        if (is_email and compact_cards and dashboard_url)
        else ""
    )

    ai_badge_text = (
        f"Summarized via Free-Tier {ai_meta.get('model')} ({ai_meta.get('daily_requests_total')}/{ai_meta.get('daily_requests_limit')} daily reqs · ₹0)"
        if ai_meta.get("mode") == "gemini_free_tier"
        else "Open-Source Extractive Mode (₹0 · Free RSS & GDELT feeds)"
    )

    print_css = "" if is_email else """
  <style>
    @media print {
      body { background: #ffffff !important; font-size: 10.5pt; }
      .page-shell { max-width: 100% !important; padding: 0 !important; }
      header { background: #0f172a !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
      .story-card { break-inside: avoid; page-break-inside: avoid; border: 1px solid #cbd5e1 !important; }
      @page { size: A4; margin: 12mm; }
    }
  </style>"""

    max_width = "720px" if is_email else "940px"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Daily Power &amp; Energy Briefing — {_esc(report['date'])} (D / D-1 Only)</title>{print_css}
</head>
<body style="margin:0;padding:0;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0f172a;">
  <div class="page-shell" style="max-width:{max_width};margin:0 auto;padding:16px 14px 36px 14px;">
    <header style="background:#0f172a;color:#f8fafc;border-radius:12px;padding:22px 22px 18px 22px;margin-bottom:18px;">
      <div style="font-size:11px;letter-spacing:1.2px;text-transform:uppercase;color:#38bdf8;font-weight:700;">Daily Power &amp; Energy Intelligence Briefing · D / D-1 Only</div>
      <h1 style="margin:6px 0 6px 0;font-size:24px;line-height:1.25;">{_esc(report['date'])} · Morning Edition (08:30 IST)</h1>
      <div style="font-size:13px;color:#cbd5e1;line-height:1.5;">
        <strong>{counts['total_curated']} top stories</strong> · ~{report['reading_time_minutes']} min · ~{report.get('estimated_pages', 1)}/{report.get('max_printable_pages', 10)} printable pages
        &nbsp;|&nbsp; Sources Healthy: <strong>{counts['sources_ok']}/{counts['sources_total']}</strong>
        &nbsp;|&nbsp; Duplicates Filtered: <strong>{counts['duplicates_removed']}</strong>
      </div>
      <div style="margin-top:4px;font-size:12px;color:#cbd5e1;">
        Mix: Power &amp; Energy (70%) <strong>{counts['power_energy']}</strong> · Business (18%) <strong>{counts['business_economy']}</strong> · IR (12%) <strong>{counts['international_relations']}</strong>
      </div>
      <div style="margin-top:6px;font-size:12px;color:#93c5fd;">{_esc(ai_badge_text)}</div>
      {archive_link_html}
    </header>
    {clip_note}

    <section id="executive-brief" style="background:#ffffff;border:1px solid #cbd5e1;border-left:5px solid #0284c7;border-radius:10px;padding:16px 18px;margin-bottom:20px;">
      <h2 style="font-size:18px;color:#0f172a;margin:0 0 4px 0;">A. Top Headlines (D / D-1)</h2>
      <p style="margin:0 0 10px 0;font-size:12.5px;color:#64748b;">{len(exec_items)} highest-priority developments published today or yesterday (IST).</p>
      <ol style="margin:0;padding-left:20px;font-size:14px;">{exec_html}</ol>
    </section>

    {render_section("power-energy", "B. Power & Energy Sector (70% Priority)", "Grid, electricity markets, BESS, hydro, thermal, solar, wind, green hydrogen, nuclear, oil, gas & coal", "#0f766e", pe_items)}
    {reg_section_html}
    {render_section("business-economy", "C. Business & Economy (18% Priority)", "Indian & global economy, RBI, infrastructure, manufacturing & PSU developments", "#1d4ed8", biz_items)}
    {render_section("international-relations", "D. International Relations (12% Priority)", "Geopolitics, trade, energy corridors & international developments", "#6d28d9", ir_items)}

    <section id="what-to-watch" style="background:#fffbeb;border:1px solid #fde68a;border-radius:10px;padding:16px 18px;margin-top:24px;page-break-inside:avoid;">
      <h2 style="font-size:18px;color:#92400e;margin:0 0 4px 0;">E. Upcoming Milestones &amp; Deadlines</h2>
      <p style="margin:0 0 10px 0;font-size:12.5px;color:#92400e;">Tenders, meetings, consultations &amp; policy dates noted in D / D-1 news.</p>
      <ul style="margin:0;padding-left:18px;font-size:13.5px;">{watch_html}</ul>
    </section>

    <footer style="margin-top:26px;padding-top:14px;border-top:1px solid #cbd5e1;font-size:12px;color:#64748b;line-height:1.5;">
      Generated at {_esc(report['generated_at_ist'])} · Free open-source news feeds (₹0/month, no subscriptions) ·
      {_esc(ai_meta.get('notice', ''))}
      <br />All links point directly to original publishers; strictly D / D-1 (IST) news only.
    </footer>
  </div>
</body>
</html>"""


def render_html_report(
    report: dict[str, Any],
    dashboard_url: str = "",
    is_email: bool = False,
    max_email_bytes: int = 92000,
) -> str:
    full_html = _assemble_report_html(report, dashboard_url=dashboard_url, is_email=is_email, compact_cards=False)
    if is_email and len(full_html.encode("utf-8")) > max_email_bytes:
        return _assemble_report_html(report, dashboard_url=dashboard_url, is_email=True, compact_cards=True)
    return full_html


def render_plain_text_email(report: dict[str, Any], dashboard_url: str = "") -> str:
    counts = report["counts"]
    lines = [
        f"DAILY POWER & ENERGY BRIEFING — {report['date']} (D / D-1 Only · 08:30 IST)",
        f"Reading time: ~{report['reading_time_minutes']} min (~{report.get('estimated_pages', 1)}/{report.get('max_printable_pages', 10)} pages) | Stories: {counts['total_curated']} | Sources OK: {counts['sources_ok']}/{counts['sources_total']}",
        "",
        "A. TOP HEADLINES",
    ]
    for i, a in enumerate(report.get("executive_brief", []), 1):
        lines.append(f"{i}. {a['title']} ({a['source_name']})")
        lines.append(f"   {a.get('url')}")
    for key, label in [
        ("power_energy", "B. POWER & ENERGY SECTOR (70%)"),
        ("business_economy", "C. BUSINESS & ECONOMY (18%)"),
        ("international_relations", "D. INTERNATIONAL RELATIONS (12%)"),
    ]:
        lines.extend(["", label])
        for a in report.get("sections", {}).get(key, []):
            lines.append(f"- {a['title']} [{a['source_name']}]")
            lines.append(f"  {a.get('url')}")
    if dashboard_url:
        lines.extend(["", f"Full Dashboard & Printable Report: {dashboard_url.rstrip('/')}/reports/{report['date']}.html"])
    return "\n".join(lines)
