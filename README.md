# Daily Power & Energy Intelligence Briefing System

A zero-cost, cloud-hosted daily news intelligence platform engineered for **Indian power-sector & grid-operations professionals (ERLDC / GRID-INDIA focus)**, delivering a curated HTML briefing every day at **08:30 AM IST (`03:00 UTC`)** — even when your laptop is switched off.

## Key Features

- **Weighted Coverage (50 / 25 / 15 / 10):**
  - **Power Sector (50%)**: NLDC, RLDCs, SLDCs, ERLDC, GRID-INDIA, CERC, CEA, MoP, GNA/TGNA, NOAR, DSM, SCED, SCUC, DAM/RTM, ancillary services, IEX/PXIL/HPX, BESS, hydro, thermal, transmission & cross-border electricity trade.
  - **Energy Sector (25%)**: Solar, wind, green hydrogen, nuclear, oil, gas, coal, IEA, IRENA, energy security & transition.
  - **Business & Economy (15%)**: Indian & global macroeconomy, infrastructure, manufacturing, PSU developments & investments.
  - **International Relations (10%)**: Geopolitics, India-US, India-China, India-EU, neighbourhood & energy security diplomacy.
- **Dedicated Regulatory Section:** Automatically surfaces CERC / CEA / MoP orders, notifications, regulations & consultations.
- **Strict ₹0/Month API Spend Cap:**
  - Explicit free-tier model allowlist (`gemini-2.5-flash`, `gemini-2.5-flash-lite`) — never calls a paid model.
  - Batched requests + daily safety cap (`max_requests_per_day: 20`) + automatic circuit breaker on `429`/`403`/`404`.
  - Deterministic **extractive NLP fallback** so reports and emails always succeed even when Gemini free quota is exhausted or unset.
- **Responsive Web Dashboard + Historical Archive:** Hosted free on **GitHub Pages** with live search, category filters, source reliability badges, reading-time estimate, and run-health status.
- **Gmail Automation (OAuth 2.0, `gmail.send` scope only):** Mobile-friendly HTML email with duplicate-send protection and retry backoff.

## Quick Start

1. Read [SETUP.md](SETUP.md) for zero-cost cloud deployment, Google AI Studio free-tier verification, Gmail OAuth setup, and GitHub Secrets configuration.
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
