"""Unit and end-to-end smoke tests for the Daily Power & Energy Briefing pipeline."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.classifier import classify_and_score, select_curated_briefing
from src.collector import (
    Article,
    parse_cea_updates_html,
    parse_cerc_drafts_html,
    parse_cerc_orders_html,
)
from src.deduper import deduplicate_articles, normalize_url, title_similarity
from src.main import ROOT, run_pipeline
from src.storage import IST, StateStore, load_json
from src.summarizer import summarize_articles


class TestDailyPowerBriefing(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = load_json(ROOT / "config" / "settings.json", {})

    def _make_article(
        self,
        idx: int,
        title: str,
        url: str,
        snippet: str = "",
        default_cat: str = "power_sector",
        score: int = 4,
        source_type: str = "media",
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

    def test_url_normalization_and_deduplication(self) -> None:
        u1 = "https://www.example.com/news/cerc-order/?utm_source=rss&id=42"
        u2 = "http://example.com/news/cerc-order?id=42&utm_campaign=daily"
        self.assertEqual(normalize_url(u1), normalize_url(u2))

        a1 = self._make_article(1, "CERC issues revised DSM regulation order", u1, score=5)
        a2 = self._make_article(2, "CERC issues revised DSM regulation order", u2, score=3)
        a3 = self._make_article(
            3,
            "CERC issues revised DSM regulation order for India",
            "https://other.com/dsm-order",
            score=2,
        )
        self.assertGreaterEqual(title_similarity(a1.title, a3.title), 0.68)

        unique, removed = deduplicate_articles([a1, a2, a3], seen_store={})
        self.assertEqual(len(unique), 1)
        self.assertEqual(removed, 2)
        self.assertEqual(unique[0].reliability_score, 5)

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

    def test_relevance_gates_block_false_positives(self) -> None:
        noise = [
            self._make_article(
                1,
                "Apples, soya oil and animal feed: India offers tariff cuts on US farm products",
                "https://example.com/soya",
                default_cat="energy_sector",
            ),
            self._make_article(
                2,
                "‘Dune’ China Premiere Scrapped Amid Reported Dalai Lama Row",
                "https://example.com/dune",
                default_cat="power_sector",
            ),
            self._make_article(
                3,
                "BSF battalions moved to Pakistan border from Odisha",
                "https://example.com/bsf",
                default_cat="power_sector",
            ),
            self._make_article(
                4,
                "There are two affordability crises",
                "https://example.com/afford",
                default_cat="power_sector",
            ),
        ]
        classified = classify_and_score(noise, self.settings)
        self.assertEqual(len(classified), 0)

    def test_classification_and_regulatory_detection(self) -> None:
        art = self._make_article(
            1,
            "CERC issues draft amendment regulation on DSM and SCED scheduling",
            "https://cercind.gov.in/order-1",
            snippet="The Central Electricity Regulatory Commission invites stakeholder comments on the draft consultation order affecting NLDC and ERLDC.",
            default_cat="business_economy",
        )
        classified = classify_and_score([art], self.settings)
        self.assertEqual(len(classified), 1)
        self.assertEqual(classified[0].category, "power_sector")
        self.assertTrue(classified[0].is_regulatory_order)
        self.assertIn("CERC", classified[0].relevant_mechanisms)
        self.assertIn("ERLDC", classified[0].relevant_mechanisms)

    def test_dynamic_weight_allocation_keeps_power_dominant(self) -> None:
        articles: list[Article] = []
        for i in range(10):
            articles.append(
                self._make_article(
                    i,
                    f"GRID-INDIA SCED order update {i} for DSM scheduling",
                    f"https://example.com/p-{i}",
                    default_cat="power_sector",
                )
            )
        for i in range(12):
            articles.append(
                self._make_article(
                    100 + i,
                    f"Solar and green hydrogen tender {i}",
                    f"https://example.com/e-{i}",
                    default_cat="energy_sector",
                )
            )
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
        self.assertEqual(len(curated["power_sector"]), 10)
        self.assertLessEqual(len(curated["energy_sector"]), 5)
        self.assertLessEqual(len(curated["business_economy"]), 3)
        self.assertLessEqual(len(curated["international_relations"]), 2)

    def test_official_html_parsers(self) -> None:
        ref = datetime(2026, 12, 20, 8, 30, tzinfo=IST)
        orders_html = (
            b"<table><tr><td>123/MP/2026</td>"
            b"<td><a href='2026/orders/123.pdf'>Truing up of transmission tariff for Eastern Region</a></td>"
            b"<td>18.12.2026</td></tr></table>"
        )
        orders = parse_cerc_orders_html(orders_html, "https://cercind.gov.in/recent_orders.html", ref)
        self.assertEqual(len(orders), 1)
        self.assertIn("https://cercind.gov.in/2026/orders/123.pdf", orders[0]["link"])

        drafts_html = (
            b"<div><a href='Regulations/draft-iegc.pdf'>Draft CERC Indian Electricity Grid Code Second Amendment Regulations 2026</a> 16 Dec 2026</div>"
        )
        drafts = parse_cerc_drafts_html(drafts_html, "https://cercind.gov.in/Draft_reg.html", ref)
        self.assertEqual(len(drafts), 1)

        cea_html = (
            b"<ul><li>19 December 2026 <a href='/sop.pdf'>SOP for Repowering of Wind Power Projects under CEA Connectivity Regulations</a></li>"
            b"<li>18 December 2026 Vacancy for Stenographer Grade-I on deputation basis</li></ul>"
        )
        updates = parse_cea_updates_html(cea_html, "https://www.cea.nic.in/?lang=en", ref)
        self.assertEqual(len(updates), 1)
        self.assertIn("Repowering", updates[0]["title"])

    def test_gemini_circuit_breaker_blocks_deprecated_and_paid_models(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = StateStore(Path(tmp))
            curated = {
                "power_sector": [
                    self._make_article(1, "GRID-INDIA updates GNA procedure", "https://grid-india.in/gna", snippet="Operational update.")
                ]
            }
            for bad_model in ("gemini-pro-paid", "gemini-2.5-flash"):
                with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-test-key", "GEMINI_MODEL": bad_model}, clear=False):
                    meta = summarize_articles(curated, self.settings, store)
                self.assertEqual(meta["mode"], "extractive_fallback")
                self.assertTrue(meta["circuit_breaker_triggered"])
                self.assertEqual(meta["requests_made_this_run"], 0)
                self.assertIn("allowlist", meta["notice"])

    def test_gemini_circuit_breaker_stops_on_429_and_caches_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = StateStore(Path(tmp))
            curated = {
                "power_sector": [
                    self._make_article(i, f"Story {i} on DSM", f"https://example.com/{i}", snippet="Details about DSM.")
                    for i in range(1, 8)
                ]
            }
            mock_429 = MagicMock()
            mock_429.status_code = 429
            with patch("src.summarizer.requests.post", return_value=mock_429) as mock_post:
                with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "GEMINI_MODEL": "gemini-3.5-flash-lite"}, clear=False):
                    meta = summarize_articles(curated, self.settings, store)
                self.assertEqual(mock_post.call_count, 1)
            self.assertEqual(meta["mode"], "extractive_fallback")
            self.assertTrue(meta["circuit_breaker_triggered"])
            self.assertEqual(meta["articles_extractive"], 7)

            # Caching check: successful summary is reused with zero extra API calls
            single = {"power_sector": [curated["power_sector"][0]]}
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
                                                "summary_bullets": ["Cached bullet 1"],
                                                "why_it_matters": "Important DSM update.",
                                                "erldc_implications": "Monitor scheduling.",
                                                "fact_status": "Reported development",
                                                "relevant_mechanisms": ["DSM"],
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
            self.assertEqual(meta2["requests_made_this_run"], 0)

    def test_end_to_end_sample_run_and_duplicate_email_guard(self) -> None:
        import shutil

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            shutil.copytree(ROOT / "config", tmp_root / "config")
            result = run_pipeline(root=tmp_root, dry_run=True, skip_email=True, sample_mode=True)
            report = result["report"]
            self.assertGreaterEqual(report["counts"]["total_curated"], 7)
            self.assertGreaterEqual(report["counts"]["power_sector"], 3)
            self.assertGreaterEqual(report["counts"]["regulatory_orders"], 1)
            self.assertTrue(Path(result["report_html_path"]).exists())
            self.assertTrue((tmp_root / "docs" / "reports" / "latest.json").exists())
            self.assertTrue((tmp_root / "docs" / "reports" / "index.json").exists())

            store = StateStore(tmp_root)
            self.assertFalse(store.was_email_sent_today("2026-12-20"))
            store.mark_email_sent("2026-12-20")
            self.assertTrue(store.was_email_sent_today("2026-12-20"))


if __name__ == "__main__":
    unittest.main()
