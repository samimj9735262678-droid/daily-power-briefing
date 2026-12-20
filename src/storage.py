"""Atomic JSON state storage for seen articles, runs, quota usage, and archive."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    return datetime.now(IST)


def today_ist_str() -> str:
    return now_ist().strftime("%Y-%m-%d")


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp_path, path)


class StateStore:
    def __init__(self, root: Path, max_seen_articles: int = 5000, max_archive_days: int = 180):
        self.root = root
        self.data_dir = root / "data"
        self.docs_dir = root / "docs"
        self.reports_dir = self.docs_dir / "reports"
        self.seen_path = self.data_dir / "seen_articles.json"
        self.runs_path = self.data_dir / "runs.json"
        self.quota_path = self.data_dir / "quota_usage.json"
        self.summary_cache_path = self.data_dir / "summary_cache.json"
        self.archive_index_path = self.reports_dir / "index.json"
        self.max_seen_articles = max_seen_articles
        self.max_archive_days = max_archive_days

    def load_seen(self) -> dict[str, dict[str, Any]]:
        payload = load_json(self.seen_path, {"seen": {}})
        return dict(payload.get("seen", {}))

    def save_seen(self, seen: dict[str, dict[str, Any]]) -> None:
        if len(seen) > self.max_seen_articles:
            ordered = sorted(
                seen.items(),
                key=lambda kv: kv[1].get("first_seen", ""),
                reverse=True,
            )[: self.max_seen_articles]
            seen = dict(ordered)
        save_json(self.seen_path, {"seen": seen})

    def load_runs(self) -> dict[str, Any]:
        return load_json(
            self.runs_path,
            {"last_successful_run": None, "email_sent_dates": [], "runs": []},
        )

    def record_run(self, run_record: dict[str, Any], max_history: int = 90) -> None:
        runs_data = self.load_runs()
        if run_record.get("status") == "success":
            runs_data["last_successful_run"] = run_record["timestamp_ist"]
        runs_list = list(runs_data.get("runs", []))
        runs_list.insert(0, run_record)
        runs_data["runs"] = runs_list[:max_history]
        save_json(self.runs_path, runs_data)

    def was_email_sent_today(self, date_str: str) -> bool:
        runs_data = self.load_runs()
        return date_str in runs_data.get("email_sent_dates", [])

    def mark_email_sent(self, date_str: str) -> None:
        runs_data = self.load_runs()
        sent = list(runs_data.get("email_sent_dates", []))
        if date_str not in sent:
            sent.insert(0, date_str)
        runs_data["email_sent_dates"] = sent[: self.max_archive_days]
        save_json(self.runs_path, runs_data)

    def load_quota(self) -> dict[str, Any]:
        return load_json(self.quota_path, {"daily_usage": {}})

    def get_today_quota(self, date_str: str) -> dict[str, int]:
        quota = self.load_quota()
        entry = quota.get("daily_usage", {}).get(date_str, {})
        return {
            "requests": int(entry.get("requests", 0)),
            "estimated_input_tokens": int(entry.get("estimated_input_tokens", 0)),
            "estimated_output_tokens": int(entry.get("estimated_output_tokens", 0)),
            "errors": int(entry.get("errors", 0)),
        }

    def add_quota_usage(
        self,
        date_str: str,
        requests_delta: int = 0,
        input_tokens_delta: int = 0,
        output_tokens_delta: int = 0,
        errors_delta: int = 0,
    ) -> None:
        quota = self.load_quota()
        daily = dict(quota.get("daily_usage", {}))
        current = daily.get(
            date_str,
            {
                "requests": 0,
                "estimated_input_tokens": 0,
                "estimated_output_tokens": 0,
                "errors": 0,
            },
        )
        current["requests"] = int(current.get("requests", 0)) + requests_delta
        current["estimated_input_tokens"] = (
            int(current.get("estimated_input_tokens", 0)) + input_tokens_delta
        )
        current["estimated_output_tokens"] = (
            int(current.get("estimated_output_tokens", 0)) + output_tokens_delta
        )
        current["errors"] = int(current.get("errors", 0)) + errors_delta
        daily[date_str] = current

        # Retain only recent 60 days of quota logs
        sorted_keys = sorted(daily.keys(), reverse=True)[:60]
        quota["daily_usage"] = {k: daily[k] for k in sorted_keys}
        save_json(self.quota_path, quota)

    def load_archive_index(self) -> list[dict[str, Any]]:
        data = load_json(self.archive_index_path, {"reports": []})
        return list(data.get("reports", []))

    def update_archive_index(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        reports = [r for r in self.load_archive_index() if r.get("date") != entry["date"]]
        reports.insert(0, entry)
        reports.sort(key=lambda r: r.get("date", ""), reverse=True)
        reports = reports[: self.max_archive_days]
        save_json(self.archive_index_path, {"reports": reports, "updated_at": now_ist().isoformat()})
        return reports

    def load_summary_cache(self) -> dict[str, dict[str, Any]]:
        payload = load_json(self.summary_cache_path, {"cache": {}})
        return dict(payload.get("cache", {}))

    def save_summary_cache(self, cache: dict[str, dict[str, Any]], max_entries: int = 1500) -> None:
        if len(cache) > max_entries:
            ordered = sorted(
                cache.items(),
                key=lambda kv: kv[1].get("cached_date", ""),
                reverse=True,
            )[:max_entries]
            cache = dict(ordered)
        save_json(self.summary_cache_path, {"cache": cache})
