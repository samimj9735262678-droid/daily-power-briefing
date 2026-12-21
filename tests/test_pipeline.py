"""Unit and end-to-end smoke tests for the Daily Power & Energy Briefing pipeline."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.analyzer import analyze_important_article
from src.classifier import classify_and_score, select_curated_briefing
from src.collector import (
    Article,
    is_within_d_or_d_minus_1,
    parse_gdelt_json,
    parse_gdelt_seendate,
)
from src.deduper import deduplicate_articles, normalize_url
from src.main import ROOT, run_pipeline
from src.renderer import render_html_report
from src.storage import IST, StateStore, load_json
from src.summarizer import extractive_summarize_article, summarize_articles
from src.whatsapp import build_wa_me_link, build_whatsapp_message, normalize_indian_phone


class TestDailyPowerBriefing(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = load_json(ROOT / "config" / "settings.json", {})

    def _make_article(
        self,
        idx: int,
        title: str,
        url: str,
        snippet: str = "",
        default_cat: str = "power_energy",
        score: int = 4,
        source_type: str = "open_rss",
    ) -> Article:
        now = datetime.now(IST)
        return Article(
            article_id=f"a-{idx}",
            title=title,
            url=url,
            source_id=f"src-{idx}",
            source_name=f"Source {idx}",
            source_type=source_type,
            reliability="Tier 1",
            reliability_score=score,
            published_at=now.strftime("%Y-%m-%d %H:%M IST"),
            published_ts=now.timestamp(),
            raw_snippet=snippet,
            default_category=default_cat,
        )

    def test_strict_d_and_d_minus_1_date_filter(self) -> None:
        ref = datetime(2026, 12, 21, 8, 30, tzinfo=IST)
        self.assertTrue(is_within_d_or_d_minus_1(datetime(2026, 12, 21, 0, 10, tzinfo=IST), ref))
        self.assertTrue(is_within_d_or_d_minus_1(datetime(2026, 12, 20, 23, 55, tzinfo=IST), ref))
        self.assertFalse(is_within_d_or_d_minus_1(datetime(2026, 12, 19, 23, 59, tzinfo=IST), ref))
        self.assertFalse(is_within_d_or_d_minus_1(None, ref))

    def test_gdelt_open_api_parser(self) -> None:
        payload = json.dumps(
            {
                "articles": [
                    {
                        "url": "https://example.com/india-bess",
                        "title": "India expands standalone BESS auction capacity to 4 GWh",
                        "seendate": "20261221T031500Z",
                        "domain": "example.com",
                    }
                ]
            }
        ).encode("utf-8")
        entries = parse_gdelt_json(payload)
        self.assertEqual(len(entries), 1)
        dt = parse_gdelt_seendate(entries[0]["published"])
        self.assertIsNotNone(dt)
        self.assertEqual(dt.date(), datetime(2026, 12, 21, tzinfo=IST).date())

    def test_url_normalization_and_alias_deduplication(self) -> None:
        u1 = "https://www.example.com/news/bess-order/?utm_source=rss&id=42"
        u2 = "http://example.com/news/bess-order?id=42&utm_campaign=daily"
        self.assertEqual(normalize_url(u1), normalize_url(u2))

        a1 = self._make_article(1, "SWREL secures solar and BESS orders worth over INR 2,520 crore", "https://example.com/1", score=5)
        a2 = self._make_article(2, "Sterling and Wilson wins Rs 2,520 crore solar and BESS orders", "https://example.com/2", score=4)
        unique, removed = deduplicate_articles([a1, a2], seen_store={})
        self.assertEqual(len(unique), 1)
        self.assertEqual(removed, 1)

        m1 = self._make_article(3, "Madhya Pradesh Approves Bidding Deviations for 200 MW of FDRE", "https://example.com/m1", score=5)
        m2 = self._make_article(4, "Madhya Pradesh Approves FDRE Bidding Changes for Solar-Storage Projects", "https://example.com/m2", score=4)
        unique_m, rem_m = deduplicate_articles([m1, m2], seen_store={})
        self.assertEqual(len(unique_m), 1)
        self.assertEqual(rem_m, 1)

    def test_relevance_gates_and_sensex_crude_guard(self) -> None:
        items = [
            self._make_article(1, "Apples, soya oil and animal feed: India offers tariff cuts on US farm products", "https://example.com/soya", default_cat="power_energy"),
            self._make_article(2, "CEA APPLICATION", "https://example.com/short", default_cat="power_energy"),
            self._make_article(
                3,
                "Sensex falls 377 points, Nifty declines 166 points amid crude oil prices",
                "https://example.com/sensex",
                snippet="Benchmark indices fell sharply amid rising crude oil prices and foreign outflows.",
                default_cat="business_economy",
            ),
        ]
        classified = classify_and_score(items, self.settings)
        self.assertEqual(len(classified), 1)
        self.assertEqual(classified[0].category, "business_economy")

    def test_10_to_12_page_dynamic_packing(self) -> None:
        rich_snippet = " ".join(["India expanded renewable solar, wind, and battery storage capacity across states with ₹5,000 crore investment."] * 8)
        articles: list[Article] = []
        for i in range(24):
            articles.append(self._make_article(i, f"India commissions {i + 1}00 MW solar and BESS grid project", f"https://example.com/pe-{i}", snippet=rich_snippet, default_cat="power_energy"))
        for i in range(7):
            articles.append(self._make_article(200 + i, f"RBI GDP capex manufacturing PSU update {i}", f"https://example.com/b-{i}", snippet=rich_snippet, default_cat="business_economy"))
        for i in range(5):
            articles.append(self._make_article(300 + i, f"India-EU geopolitics bilateral summit {i}", f"https://example.com/i-{i}", snippet=rich_snippet, default_cat="international_relations"))

        classified = classify_and_score(articles, self.settings)
        curated = select_curated_briefing(classified, self.settings)
        total = sum(len(v) for v in curated.values())
        self.assertGreater(total, 15)  # Expands cleanly toward 10–12 pages rather than shrinking to 5–6
        self.assertGreater(len(curated["power_energy"]), len(curated["business_economy"]))
        self.assertGreaterEqual(len(curated["business_economy"]), len(curated["international_relations"]))

    def test_deep_analyzer_saves_report_and_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            shutil.copytree(ROOT / "config", tmp_root / "config")
            rec = analyze_important_article(
                root=tmp_root,
                title="Delhi Regulator Approves Seasonal Procurement of Solar Power with BESS",
                url="https://example.com/delhi-bess",
                source="Mercom India",
                snippet="The regulator approved 500 MW solar power paired with 1,000 MWh BESS to meet peak demand at ₹4.20/kWh.",
                published_at="2026-12-21 10:00 IST",
            )
            self.assertIn("500 MW", rec["key_figures"])
            self.assertIn("BESS", rec["key_entities"])
            self.assertTrue((tmp_root / "docs" / "analyses" / "index.json").exists())
            self.assertTrue((tmp_root / "docs" / "analyses" / f"{rec['id']}.json").exists())

    def test_whatsapp_formatter_and_wa_me_link(self) -> None:
        # Uses synthetic test digits only
        self.assertEqual(normalize_indian_phone("9999900000"), "919999900000")
        self.assertEqual(normalize_indian_phone("+91 99999-00000"), "919999900000")
        report = {
            "date": "2026-12-21",
            "estimated_pages": 10,
            "max_printable_pages": 12,
            "counts": {"total_curated": 24, "power_energy": 17, "business_economy": 4, "international_relations": 3},
            "executive_brief": [{"title": "India sets 60% HVDC target", "key_figures": ["60%"], "url": "https://example.com/hvdc"}],
        }
        msg = build_whatsapp_message(report, dashboard_url="https://example.github.io/daily-power-briefing/")
        self.assertIn("India sets 60% HVDC target", msg)
        link = build_wa_me_link(msg, "9999900000")
        self.assertTrue(link.startswith("https://wa.me/919999900000?text="))

    def test_no_why_it_matters_and_end_to_end_sample(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            shutil.copytree(ROOT / "config", tmp_root / "config")
            result = run_pipeline(root=tmp_root, dry_run=True, skip_email=True, sample_mode=True)
            report = result["report"]
            self.assertLessEqual(report["estimated_pages"], 12)
            self.assertTrue((tmp_root / "docs" / "reports" / "whatsapp-latest.txt").exists())
            html_out = Path(result["report_html_path"]).read_text(encoding="utf-8")
            self.assertNotIn("Why it matters", html_out)
            self.assertIn("D / D-1 Only", html_out)


if __name__ == "__main__":
    unittest.main()
