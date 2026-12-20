# Daily Power & Energy Intelligence Briefing System

A zero-cost, cloud-hosted daily news intelligence platform engineered for **Indian power-sector & grid-operations professionals (ERLDC / GRID-INDIA focus)**, delivering a comprehensive **~8–10 printable page dossier** every day at **08:30 AM IST** (triggered at `02:50 UTC` / `08:20 IST` to absorb queue jitter) — **plus on-demand triggering from your mobile phone**.

- **Live Dashboard:** https://samimj9735262678-droid.github.io/daily-power-briefing/
- **One-Tap Mobile Trigger:** Open the dashboard and tap **▶ Run Now (Mobile)** (or see [SETUP.md](SETUP.md) for iOS Shortcuts / Android HTTP Shortcuts).

## Key Features

- **Unified 70 / 18 / 12 Coverage Split (~30 descriptive stories, max ~10 printable A4 pages):**
  - **Power & Energy Sector (70%)**: NLDC, RLDCs, SLDCs, ERLDC, GRID-INDIA, CERC, CEA, MoP, MNRE, GNA/TGNA, NOAR, DSM, SCED, SCUC, DAM/RTM, ancillary services, IEX/PXIL/HPX, BESS, hydro, thermal, transmission, cross-border trade, solar, wind, green hydrogen, nuclear, oil, gas, coal, IEA & IRENA.
  - **Business & Economy (18%)**: Indian & global macroeconomy, RBI, infrastructure, manufacturing, PSU capex & investments.
  - **International Relations (12%)**: Geopolitics, India-US / India-China / India-EU, neighbourhood & energy security diplomacy.
- **Descriptive Briefs (Works With OR Without Gemini API):**
  - Fetches factual lead paragraphs & meta descriptions from public, `robots.txt`-permitted, non-paywalled articles (never bypassing paywalls/subscriptions).
  - **With Gemini Free Tier (`gemini-3.5-flash-lite` default):** Writes rich context, 5–7 descriptive bullets, key figures, why-it-matters, and ERLDC/GRID-INDIA implications.
  - **Without API / Quota Exhausted (`₹0` fallback):** Enhanced extractive summarizer pulls real sentences, auto-extracts numbers (`MW/GW/GWh/₹/crore/%/dates`), context, and mechanism-specific operational takeaways.
- **Dedicated Regulatory Section & Resilient Sources:** Public CERC/CEA HTML monitors + ET Energyworld power/renewable/oil/coal feeds + respectful Google News `site:` fallbacks for sources returning HTTP 403.
- **Gmail Automation (OAuth 2.0, `gmail.send` scope only):** Mobile-friendly HTML email with automatic **92 KB anti-clipping protection** linking straight to the full 10-page printable edition, duplicate guard, and retry backoff.
- **Strict ₹0/Month API Spend Cap:** Verified December 2026 free-tier allowlist (`gemini-3.5-flash-lite`, `gemini-helium`, `gemini-4-hydrogen`, `gemini-3.8-flash`), summary caching (`data/summary_cache.json`), daily cap (`max_requests_per_day: 20`), and circuit breaker on HTTP `400`/`402`/`403`/`404`/`429`.

## Quick Start

1. Follow [SETUP.md](SETUP.md) for mobile shortcut setup, Gmail OAuth 2.0 secrets, and optional Google AI Studio free-tier API key setup.
2. Run locally (offline smoke test):
   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   python -m src.main --dry-run --skip-email --sample-mode
   ```
3. Run tests:
   ```bash
   python -m unittest discover -s tests -v
   ```
