"""Main orchestrator for the Daily Power & Energy Intelligence Briefing System."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .classifier import classify_and_score, select_curated_briefing
from .collector import Article, collect_from_sources
from .deduper import deduplicate_articles, record_seen_articles
from .mailer import send_daily_email
from .renderer import build_report_json, render_html_report, render_plain_text_email
from .storage import IST, StateStore, load_json, now_ist, save_json, today_ist_str
from .summarizer import summarize_articles

ROOT = Path(__file__).resolve().parent.parent


def _load_sample_articles(ref_dt: datetime) -> tuple[list[Article], list[dict[str, Any]]]:
    """Deterministic representative sample for offline verification / CI smoke tests."""
    ts = ref_dt.timestamp()
    pub = ref_dt.strftime("%Y-%m-%d %H:%M IST")
    articles = [
        Article(
            article_id="sample-1",
            title="India sets phased 60% local content target for HVDC transmission substations",
            url="https://energy.economictimes.indiatimes.com/sample-hvdc-local-content-2026",
            source_id="et_energyworld_power",
            source_name="ET Energyworld – Power",
            source_type="open_rss",
            reliability="Tier 1 (Indian Specialist, Free)",
            reliability_score=5,
            published_at=pub,
            published_ts=ts - 3600,
            raw_snippet=(
                "The Power Ministry introduced a phased roadmap raising domestic manufacturing requirements for HVDC converter valves, "
                "transformers, and control systems to 60% by FY29. Transmission developers including POWERGRID and private bidders "
                "must comply across upcoming inter-state corridors exceeding ₹40,000 crore."
            ),
            default_category="power_energy",
        ),
        Article(
            article_id="sample-2",
            title="GAIL awards 600 MW solar plus 550 MWh battery energy storage auction",
            url="https://www.mercomindia.com/sample-gail-solar-bess-2026",
            source_id="mercom_india",
            source_name="Mercom India",
            source_type="open_rss",
            reliability="Tier 1 (Indian Specialist, Free)",
            reliability_score=5,
            published_at=pub,
            published_ts=ts - 7200,
            raw_snippet=(
                "GAIL announced winning bids for 600 MW of solar PV paired with 550 MWh standalone battery energy storage systems (BESS) "
                "for round-the-clock industrial power supply. Projects must achieve commissioning within 24 months with 85% round-trip efficiency."
            ),
            default_category="power_energy",
        ),
        Article(
            article_id="sample-3",
            title="India adds 4.2 GWh standalone BESS tenders with grid-forming inverter specs",
            url="https://www.pv-magazine-india.com/sample-bess-tenders-2026",
            source_id="pv_magazine_india",
            source_name="PV Magazine India",
            source_type="open_rss",
            reliability="Tier 1 (Indian Specialist, Free)",
            reliability_score=5,
            published_at=pub,
            published_ts=ts - 10800,
            raw_snippet=(
                "New battery energy storage system tenders backed by ₹3,760 crore viability gap funding specify two-hour peak shifting "
                "and frequency support to ease evening congestion across western and southern corridors."
            ),
            default_category="power_energy",
        ),
        Article(
            article_id="sample-4",
            title="IEX Real-Time Market (RTM) volume climbs 19% YoY amid winter demand recovery",
            url="https://energy.economictimes.indiatimes.com/sample-iex-rtm-2026",
            source_id="et_energyworld_power",
            source_name="ET Energyworld – Power",
            source_type="open_rss",
            reliability="Tier 1 (Indian Specialist, Free)",
            reliability_score=5,
            published_at=pub,
            published_ts=ts - 14400,
            raw_snippet=(
                "Increased participation through NOAR and TGNA open-access windows pushed RTM clearing volumes higher by 19% year-on-year, "
                "while Day-Ahead Market (DAM) prices softened during solar midday hours near ₹2.80 per unit."
            ),
            default_category="power_energy",
        ),
        Article(
            article_id="sample-5",
            title="Global offshore wind and grid storage investments reach record high in 2026",
            url="https://www.theguardian.com/environment/sample-wind-storage-2026",
            source_id="guardian_energy",
            source_name="The Guardian – Energy",
            source_type="open_rss",
            reliability="Tier 1 (International, No Paywall)",
            reliability_score=5,
            published_at=pub,
            published_ts=ts - 18000,
            raw_snippet=(
                "Grid-scale battery deployment and offshore wind additions hit new global records in 2026, helping utilities stabilize "
                "renewable-heavy grids while lowering wholesale peak power prices across Europe and Asia."
            ),
            default_category="power_energy",
        ),
        Article(
            article_id="sample-6",
            title="PSU power capex drives India's Q3 infrastructure investment momentum",
            url="https://www.thehindu.com/business/sample-psu-capex-2026",
            source_id="the_hindu_business",
            source_name="The Hindu – Business",
            source_type="open_rss",
            reliability="Tier 1 (National Daily, Free RSS)",
            reliability_score=5,
            published_at=pub,
            published_ts=ts - 21600,
            raw_snippet=(
                "Capital expenditure by state-owned utilities rose 14% in Q3 to ₹68,000 crore, "
                "supporting domestic transformer and switchgear manufacturing demand and India's FY27 GDP growth outlook."
            ),
            default_category="business_economy",
        ),
        Article(
            article_id="sample-7",
            title="India-EU trade dialogue advances energy security and LNG shipping resilience",
            url="https://www.thehindu.com/news/international/sample-india-eu-energy-2026",
            source_id="the_hindu_international",
            source_name="The Hindu – International",
            source_type="open_rss",
            reliability="Tier 1 (National Daily, Free RSS)",
            reliability_score=5,
            published_at=pub,
            published_ts=ts - 25200,
            raw_snippet=(
                "Senior officials discussed renewable technology cooperation, CBAM implications for Indian steel and aluminium exporters, "
                "and energy security coordination amid volatile global LNG shipping routes through the Red Sea and Strait of Hormuz."
            ),
            default_category="international_relations",
        ),
    ]
    statuses = [
        {"source_id": "et_energyworld_power", "source_name": "ET Energyworld – Power", "reliability": "Tier 1 (Indian Specialist, Free)", "status": "ok", "fetched_entries": 2, "kept_entries": 2, "dropped_old": 0, "error": None},
        {"source_id": "mercom_india", "source_name": "Mercom India", "reliability": "Tier 1 (Indian Specialist, Free)", "status": "ok", "fetched_entries": 1, "kept_entries": 1, "dropped_old": 0, "error": None},
        {"source_id": "pv_magazine_india", "source_name": "PV Magazine India", "reliability": "Tier 1 (Indian Specialist, Free)", "status": "ok", "fetched_entries": 1, "kept_entries": 1, "dropped_old": 0, "error": None},
        {"source_id": "guardian_energy", "source_name": "The Guardian – Energy", "reliability": "Tier 1 (International, No Paywall)", "status": "ok", "fetched_entries": 1, "kept_entries": 1, "dropped_old": 0, "error": None},
        {"source_id": "the_hindu_business", "source_name": "The Hindu – Business", "reliability": "Tier 1 (National Daily, Free RSS)", "status": "ok", "fetched_entries": 1, "kept_entries": 1, "dropped_old": 0, "error": None},
        {"source_id": "the_hindu_international", "source_name": "The Hindu – International", "reliability": "Tier 1 (National Daily, Free RSS)", "status": "ok", "fetched_entries": 1, "kept_entries": 1, "dropped_old": 0, "error": None},
    ]
    return articles, statuses


def run_pipeline(
    root: Path = ROOT,
    dry_run: bool = False,
    skip_email: bool = False,
    force_email: bool = False,
    sample_mode: bool = False,
) -> dict[str, Any]:
    settings = load_json(root / "config" / "settings.json", {})
    sources_cfg = load_json(root / "config" / "sources.json", {"sources": []})
    sources = sources_cfg.get("sources", [])

    store = StateStore(
        root=root,
        max_seen_articles=int(settings.get("max_seen_articles", 5000)),
        max_archive_days=int(settings.get("max_archive_days", 180)),
    )

    ref_dt = now_ist()
    date_str = ref_dt.strftime("%Y-%m-%d")
    generated_at = ref_dt.strftime("%Y-%m-%d %H:%M IST")
    dashboard_url = (os.getenv("DASHBOARD_URL") or "").strip()

    if sample_mode:
        raw_articles, source_statuses = _load_sample_articles(ref_dt)
    else:
        raw_articles, source_statuses = collect_from_sources(sources, settings, reference_time=ref_dt)

    seen_store = store.load_seen()
    unique_articles, dups_removed = deduplicate_articles(
        raw_articles,
        seen_store,
        ignore_seen=sample_mode,
    )

    classified = classify_and_score(unique_articles, settings)
    curated = select_curated_briefing(classified, settings)

    # Summarize (Gemini Free Tier when available & safe, else zero-cost extractive summaries)
    ai_meta = summarize_articles(curated, settings, store)

    # Build report JSON & HTML (max 10 printable pages + Gmail anti-clipping email HTML)
    report = build_report_json(
        date_str=date_str,
        generated_at_ist=generated_at,
        curated=curated,
        source_statuses=source_statuses,
        ai_meta=ai_meta,
        duplicates_removed=dups_removed,
        total_fetched=len(raw_articles),
        settings=settings,
    )

    max_email_bytes = int(settings.get("email", {}).get("max_html_bytes", 92000))
    html_report = render_html_report(report, dashboard_url=dashboard_url, is_email=False)
    email_html = render_html_report(report, dashboard_url=dashboard_url, is_email=True, max_email_bytes=max_email_bytes)
    email_text = render_plain_text_email(report, dashboard_url=dashboard_url)

    # Save report artifacts
    store.reports_dir.mkdir(parents=True, exist_ok=True)
    report_json_path = store.reports_dir / f"{date_str}.json"
    report_html_path = store.reports_dir / f"{date_str}.html"
    latest_json_path = store.reports_dir / "latest.json"
    latest_html_path = store.reports_dir / "latest.html"

    save_json(report_json_path, report)
    save_json(latest_json_path, report)
    report_html_path.write_text(html_report, encoding="utf-8")
    latest_html_path.write_text(html_report, encoding="utf-8")

    # Auto-generate permission-based WhatsApp self-message text (phone number never stored in public repo)
    wa_cfg = settings.get("whatsapp", {})
    if wa_cfg.get("enabled", True):
        from .whatsapp import build_whatsapp_message

        wa_text = build_whatsapp_message(
            report,
            dashboard_url=dashboard_url,
            max_headlines=int(wa_cfg.get("max_headlines", 8)),
            max_chars=int(wa_cfg.get("max_chars", 3200)),
        )
        (store.reports_dir / f"whatsapp-{date_str}.txt").write_text(wa_text, encoding="utf-8")
        (store.reports_dir / "whatsapp-latest.txt").write_text(wa_text, encoding="utf-8")

    # Update archive manifest
    archive_entry = {
        "date": date_str,
        "generated_at_ist": generated_at,
        "reading_time_minutes": report["reading_time_minutes"],
        "estimated_pages": report.get("estimated_pages", 1),
        "total_curated": report["counts"]["total_curated"],
        "power_energy": report["counts"]["power_energy"],
        "regulatory_orders": report["counts"]["regulatory_orders"],
        "sources_ok": report["counts"]["sources_ok"],
        "sources_total": report["counts"]["sources_total"],
        "ai_mode": ai_meta["mode"],
        "json_path": f"reports/{date_str}.json",
        "html_path": f"reports/{date_str}.html",
    }
    store.update_archive_index(archive_entry)

    # Update seen articles (only on real non-sample runs)
    if not sample_mode and not dry_run:
        updated_seen = record_seen_articles(seen_store, unique_articles, date_str)
        store.save_seen(updated_seen)

    # Email delivery (strictly after successful report generation)
    email_result: dict[str, Any] = {"sent": False, "skipped": True, "reason": "Skipped by flag."}
    email_enabled = bool(settings.get("email", {}).get("enabled", True))
    if not dry_run and not skip_email and email_enabled:
        if store.was_email_sent_today(date_str) and not force_email:
            email_result = {
                "sent": False,
                "skipped": True,
                "reason": f"Duplicate guard: email already sent for {date_str}.",
            }
        else:
            subject_prefix = settings.get("email", {}).get("subject_prefix", "Daily Power & Energy Briefing")
            subject = (
                f"{subject_prefix} — {date_str} "
                f"({report['counts']['power_energy']} Power & Energy, {report['counts']['regulatory_orders']} Reg Orders)"
            )
            email_result = send_daily_email(
                subject=subject,
                html_body=email_html,
                text_body=email_text,
            )
            if email_result.get("sent"):
                store.mark_email_sent(date_str)

    # Record run status
    run_record = {
        "date": date_str,
        "timestamp_ist": generated_at,
        "status": "success",
        "sample_mode": sample_mode,
        "dry_run": dry_run,
        "total_fetched": len(raw_articles),
        "total_curated": report["counts"]["total_curated"],
        "duplicates_removed": dups_removed,
        "sources_ok": report["counts"]["sources_ok"],
        "sources_total": report["counts"]["sources_total"],
        "ai_mode": ai_meta["mode"],
        "ai_requests_this_run": ai_meta["requests_made_this_run"],
        "ai_notice": ai_meta["notice"],
        "email_sent": bool(email_result.get("sent")),
        "email_note": email_result.get("reason") or email_result.get("message_id"),
    }
    store.record_run(run_record)

    # Export dashboard status snapshot
    save_json(
        store.docs_dir / "status.json",
        {
            "last_successful_run": generated_at,
            "ai_meta": ai_meta,
            "email_result": email_result,
            "source_statuses": source_statuses,
            "counts": report["counts"],
        },
    )

    return {
        "report": report,
        "run_record": run_record,
        "email_result": email_result,
        "report_html_path": str(report_html_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily Power & Energy Intelligence Briefing System")
    parser.add_argument("--dry-run", action="store_true", help="Do not persist seen IDs or send email.")
    parser.add_argument("--skip-email", action="store_true", help="Generate report without sending email.")
    parser.add_argument("--force-email", action="store_true", help="Override duplicate email guard for today.")
    parser.add_argument("--sample-mode", action="store_true", help="Use built-in sample articles (offline smoke test).")
    args = parser.parse_args()

    result = run_pipeline(
        dry_run=args.dry_run,
        skip_email=args.skip_email,
        force_email=args.force_email,
        sample_mode=args.sample_mode,
    )
    rr = result["run_record"]
    print(
        f"[OK] Generated briefing for {rr['date']} | "
        f"Fetched={rr['total_fetched']} Curated={rr['total_curated']} Dups={rr['duplicates_removed']} | "
        f"Sources={rr['sources_ok']}/{rr['sources_total']} | "
        f"AI={rr['ai_mode']} | EmailSent={rr['email_sent']} ({rr['email_note']})"
    )
    print(f"[FILE] {result['report_html_path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
