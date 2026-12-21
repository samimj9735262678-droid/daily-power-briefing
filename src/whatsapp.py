"""Permission-based WhatsApp self-message formatter & official wa.me link generator.

Privacy & safety:
- Never hardcodes or commits a personal phone number into a public repository.
- Never auto-sends without explicit user permission (no unofficial bots or ToS-violating automation).
- Generates a crisp, ready-to-send self-message saved to docs/reports/whatsapp-latest.txt
  and constructs an official https://wa.me/<number>?text=... link ONLY when WHATSAPP_PHONE
  is provided via private environment secret or entered locally in browser localStorage.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote


def normalize_indian_phone(raw: str) -> str:
    digits = re.sub(r"\D+", "", raw or "")
    if len(digits) == 10:
        return f"91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return digits
    if len(digits) >= 11:
        return digits
    return ""


def build_whatsapp_message(
    report: dict[str, Any],
    dashboard_url: str = "",
    max_headlines: int = 8,
    max_chars: int = 3200,
) -> str:
    counts = report.get("counts", {})
    lines = [
        f"*Daily Power & Energy Briefing — {report.get('date', '')}*",
        f"D / D-1 Only | {counts.get('total_curated', 0)} stories (~{report.get('estimated_pages', 1)}/{report.get('max_printable_pages', 12)} pages)",
        f"Mix: Power & Energy {counts.get('power_energy', 0)} | Business {counts.get('business_economy', 0)} | IR {counts.get('international_relations', 0)}",
        "",
        "*Top Headlines:*",
    ]
    exec_items = report.get("executive_brief", [])[:max_headlines]
    for idx, art in enumerate(exec_items, 1):
        figs = art.get("key_figures") or []
        fig_str = f" [{', '.join(figs[:2])}]" if figs else ""
        lines.append(f"{idx}. {art.get('title', '')}{fig_str}")
        if art.get("url"):
            lines.append(f"   {art['url']}")

    if dashboard_url:
        full_url = f"{dashboard_url.rstrip('/')}/reports/{report.get('date', '')}.html"
        lines.extend(["", f"*Full Printable Report:* {full_url}"])

    text = "\n".join(lines).strip()
    if len(text) > max_chars:
        text = text[: max_chars - 3].rsplit("\n", 1)[0] + "..."
    return text


def build_wa_me_link(message: str, phone_digits: str) -> str:
    norm = normalize_indian_phone(phone_digits)
    if not norm:
        return ""
    return f"https://wa.me/{norm}?text={quote(message, safe='')}"
