"""Unit and end-to-end smoke tests for the Daily Power & Energy Briefing pipeline."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.classifier import classify_and_score, select_curated_briefing
from src.collector import (
    Article,
    is_within_d_or_d_minus_1,
    parse_gdelt_json,
    parse_gdelt_seendate,
)
from src.deduper import deduplicate_articles, normalize_url, title_similarity
from src.main import ROOT, run_pipeline
from src.renderer import render_html_report
from src.storage import IST, StateStore, load_json
from src.summarizer import extractive_summarize_article, summarize_articles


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
        today_art = datetime(2026, 12, 21, 0, 10, tzinfo=IST)
        yesterday_art = datetime(2026, 12, 20, 23, 55, tzinfo=IST)
        two_days_old = datetime(2026, 12, 19, 23, 59, tzinfo=IST)
        future_bad = datetime(2026, 12, 22, 1, 0, tzinfo=IST)

        self.assertTrue(is_within_d_or_d_minus_1(today_art, ref))
        self.assertTrue(is_within_d_or_d_minus_1(yesterday_art, ref))
        self.assertFalse(is_within_d_or_d_minus_1(two_days_old, ref))
        self.assertFalse(is_within_d_or_d_minus_1(future_bad, ref))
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

        a1 = self._make_article(
            1,
            "SWREL secures solar and BESS orders worth over INR 2,520 crore",
            "https://example.com/1",
            score=5,
        )
        a2 = self._make_article(
            2,
            "Sterling and Wilson wins Rs 2,520 crore solar and BESS orders",
            "https://example.com/2",
            score=4,
        )
        unique, removed = deduplicate_articles([a1, a2], seen_store={})
        self.assertEqual(len(unique), 1)
        self.assertEqual(removed, 1)

    def test_paraphrased_wire_duplicate_merged(self) -> None:
        a1 = self._make_article(
            1,
            "Ukraine hits Crimea bridge to Russia with fresh strike",
            "https://example.com/1",
            score=5,
        )
        a2 = self._make_article(
            2,
            "Ukraine launches fresh attack on Crimea bridge: Russia",
            "https://example.com/2",
            score=4,
        )
        unique, removed = deduplicate_articles([a1, a2], seen_store={})
        self.assertEqual(len(unique), 1)
        self.assertEqual(removed, 1)

    def test_relevance_gates_and_fx_guard(self) -> None:
        items = [
            self._make_article(
                1,
                "Apples, soya oil and animal feed: India offers tariff cuts on US farm products",
                "https://example.com/soya",
                default_cat="power_energy",
            ),
            self._make_article(
                2,
                "CEA APPLICATION",
                "https://example.com/short",
                default_cat="power_energy",
            ),
            self._make_article(
                3,
                "Rupee rises 14 paise to 92.24 against U.S. dollar",
                "https://example.com/rupee",
                snippet="The rupee gained slightly amid easing crude oil prices and RBI liquidity operations.",
                default_cat="business_economy",
            ),
        ]
        classified = classify_and_score(items, self.settings)
        # Soya oil & short menu title dropped; Rupee stays in business_economy, NOT power_energy
        self.assertEqual(len(classified), 1)
        self.assertEqual(classified[0].category, "business_economy")

    def test_quality_first_70_18_12_caps_max_15_items(self) -> None:
        articles: list[Article] = []
        for i in range(18):
            articles.append(
                self._make_article(
                    i,
                    f"India commissions {i + 1}00 MW solar and BESS grid project",
                    f"https://example.com/pe-{i}",
                    default_cat="power_energy",
                )
            )
        for i in range(8):
            articles.append(
                self._make_article(
                    200 + i,
                    f"RBI GDP capex manufacturing PSU update {i}",
                    f"https://example.com/b-{i}",
                    default_cat="business_economy",
                )
            )
            articles.append(
                self._make_article(
                    300 + i,
                    f"India-EU geopolitics bilateral summit {i}",
                    f"https://example.com/i-{i}",
                    default_cat="international_relations",
                )
            )
        classified = classify_and_score(articles, self.settings)
        curated = select_curated_briefing(classified, self.settings)
        self.assertEqual(len(curated["power_energy"]), 10)
        self.assertLessEqual(len(curated["business_economy"]), 3)
        self.assertLessEqual(len(curated["international_relations"]), 2)
        self.assertLessEqual(sum(len(v) for v in curated.values()), 15)

    def test_no_why_it_matters_in_rendered_output(self) -> None:
        art = self._make_article(
            1,
            "GAIL announces winner of 600 MW solar plus 550 MWh BESS auction",
            "https://example.com/bess",
            snippet="GAIL awarded 600 MW solar PV with 550 MWh BESS under ₹3,760 crore project scope targeting 85% efficiency.",
        )
        art.category = "power_energy"
        extractive_summarize_article(art)
        self.assertFalse(hasattr(art, "why_it_matters"))
        self.assertTrue(any("600 MW" in f for f in art.key_figures))

    def test_gemini_circuit_breaker_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = StateStore(Path(tmp))
            curated = {
                "power_energy": [
                    self._make_article(i, f"Story {i} on BESS grid", f"https://example.com/{i}", snippet="Details about BESS.")
                    for i in range(1, 5)
                ]
            }
            for bad_model in ("gemini-pro-paid", "gemini-2.5-flash"):
                with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-test-key", "GEMINI_MODEL": bad_model}, clear=False):
                    meta = summarize_articles(curated, self.settings, store)
                self.assertEqual(meta["mode"], "extractive_fallback")
                self.assertTrue(meta["circuit_breaker_triggered"])
                self.assertEqual(meta["requests_made_this_run"], 0)

            mock_429 = MagicMock()
            mock_429.status_code = 429
            with patch("src.summarizer.requests.post", return_value=mock_429) as mock_post:
                with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "GEMINI_MODEL": "gemini-3.5-flash-lite"}, clear=False):
                    meta = summarize_articles(curated, self.settings, store)
                self.assertEqual(mock_post.call_count, 1)
            self.assertTrue(meta["circuit_breaker_triggered"])

            single = {"power_energy": [curated["power_energy"][0]]}
            mock_ok = MagicMock()
            mock_ok.status_code = 200
            mock_ok.json.return_value = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        [
                                            {
                                                "index": 0,
                                                "background_context": "BESS auction summary context.",
                                                "summary_bullets": ["Bullet 1", "Bullet 2"],
                                                "key_figures": ["500 MWh"],
                                                "fact_status": "Reported development",
                                                "relevant_mechanisms": ["BESS"],
                                            }
                                        ]
                                    )
                                }
                            ]
                        }
                    }
                ]
            }
            with patch("src.summarizer.requests.post", return_value=mock_ok) as mock_post:
                with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "GEMINI_MODEL": "gemini-3.5-flash-lite"}, clear=False):
                    meta1 = summarize_articles(single, self.settings, store)
                    meta2 = summarize_articles(single, self.settings, store)
                self.assertEqual(mock_post.call_count, 1)
            self.assertEqual(meta1["articles_ai_summarized"], 1)
            self.assertEqual(meta2["articles_cached"], 1)

    def test_end_to_end_sample_run_no_wim_and_page_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            shutil.copytree(ROOT / "config", tmp_root / "config")
            result = run_pipeline(root=tmp_root, dry_run=True, skip_email=True, sample_mode=True)
            report = result["report"]
            self.assertLessEqual(report["estimated_pages"], 10)
            html_out = Path(result["report_html_path"]).read_text(encoding="utf-8")
            self.assertNotIn("Why it matters", html_out)
            self.assertNotIn("ERLDC / GRID-INDIA", html_out)
            self.assertIn("D / D-1 Only", html_out)

            condensed = render_html_report(
                report,
                dashboard_url="https://example.github.io/daily-power-briefing/",
                is_email=True,
                max_email_bytes=1500,
            )
            self.assertIn("102 KB clipping limit", condensed)


if __name__ == "__main__":
    unittest.main()
