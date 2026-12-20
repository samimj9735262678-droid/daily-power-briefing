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
from src.collector import Article
from src.deduper import deduplicate_articles, normalize_url, title_similarity
from src.main import ROOT, run_pipeline
from src.storage import IST, StateStore, load_json
from src.summarizer import summarize_articles


class TestDailyPowerBriefing(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = load_json(ROOT / "config" / "settings.json", {})

    def _make_article(self, idx: int, title: str, url: str, snippet: str = "", default_cat: str = "power_sector", score: int = 4) -> Article:
        now = datetime.now(IST)
        return Article(
            article_id=f"a-{idx}",
            title=title,
            url=url,
            source_id=f"src-{idx}",
            source_name=f"Source {idx}",
            source_type="media",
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
        self.assertGreaterEqual(title_similarity(a1.title, a3.title), 0.78)

        unique, removed = deduplicate_articles([a1, a2, a3], seen_store={})
        self.assertEqual(len(unique), 1)
        self.assertEqual(removed, 2)
        self.assertEqual(unique[0].reliability_score, 5)

    def test_classification_and_regulatory_detection(self) -> None:
        art = self._make_article(
            1,
            "CERC issues draft amendment regulation on DSM and SCED scheduling",
            "https://cercind.gov.in/order-1",
            snippet="The Central Electricity Regulatory Commission invites stakeholder comments on the draft consultation order affecting NLDC and ERLDC.",
            default_cat="business_economy",
        )
        classified = classify_and_score([art], self.settings)
        self.assertEqual(classified[0].category, "power_sector")
        self.assertTrue(classified[0].is_regulatory_order)
        self.assertIn("CERC", classified[0].relevant_mechanisms)
        self.assertIn("ERLDC", classified[0].relevant_mechanisms)

    def test_gemini_circuit_breaker_blocks_non_allowlisted_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = StateStore(Path(tmp))
            curated = {
                "power_sector": [
                    self._make_article(1, "GRID-INDIA updates GNA procedure", "https://grid-india.in/gna", snippet="Operational update.")
                ]
            }
            with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-test-key", "GEMINI_MODEL": "gemini-pro-paid"}, clear=False):
                meta = summarize_articles(curated, self.settings, store)
            self.assertEqual(meta["mode"], "extractive_fallback")
            self.assertTrue(meta["circuit_breaker_triggered"])
            self.assertEqual(meta["requests_made_this_run"], 0)
            self.assertIn("allowlist", meta["notice"])

    def test_gemini_circuit_breaker_stops_on_429_quota(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = StateStore(Path(tmp))
            curated = {
                "power_sector": [
                    self._make_article(i, f"Story {i} on DSM", f"https://example.com/{i}", snippet="Details about DSM.")
                    for i in range(1, 8)
                ]
            }
            mock_resp = MagicMock()
            mock_resp.status_code = 429
            with patch("src.summarizer.requests.post", return_value=mock_resp) as mock_post:
                with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "GEMINI_MODEL": "gemini-2.5-flash"}, clear=False):
                    meta = summarize_articles(curated, self.settings, store)
                self.assertEqual(mock_post.call_count, 1)  # Stopped immediately on first 429!
            self.assertEqual(meta["mode"], "extractive_fallback")
            self.assertTrue(meta["circuit_breaker_triggered"])
            self.assertEqual(meta["articles_extractive"], 7)

    def test_end_to_end_sample_run_and_duplicate_email_guard(self) -> None:
        result = run_pipeline(root=ROOT, dry_run=True, skip_email=True, sample_mode=True)
        report = result["report"]
        self.assertGreaterEqual(report["counts"]["total_curated"], 7)
        self.assertGreaterEqual(report["counts"]["power_sector"], 3)
        self.assertGreaterEqual(report["counts"]["regulatory_orders"], 1)
        self.assertTrue(Path(result["report_html_path"]).exists())
        self.assertTrue((ROOT / "docs" / "reports" / "latest.json").exists())
        self.assertTrue((ROOT / "docs" / "reports" / "index.json").exists())

        with tempfile.TemporaryDirectory() as tmp:
            store = StateStore(Path(tmp))
            self.assertFalse(store.was_email_sent_today("2026-12-20"))
            store.mark_email_sent("2026-12-20")
            self.assertTrue(store.was_email_sent_today("2026-12-20"))


if __name__ == "__main__":
    unittest.main()
