# Daily Power & Energy Briefing (Free Open-Source · D / D-1 Only)

A zero-cost, cloud-hosted daily news briefing using **only free, open-access, non-subscription RSS feeds & the keyless GDELT Project DOC 2.0 API** — **zero scraping of CERC/CEA or paywalled sites**. Delivers **max 10 printable pages** (~15 highest-impact stories, complete factual info, no filler) every day at **08:30 AM IST** (`cron: '50 2 * * *'` UTC) **plus on-request mobile triggering**.

- **Live Dashboard:** https://samimj9735262678-droid.github.io/daily-power-briefing/
- **On-Request Mobile Trigger:** Tap **▶ Run Now (Mobile)** on the dashboard (or GitHub Mobile app → Actions → Run workflow).

## Key Rules & Design
- **Strict D / D-1 Only (IST):** Only news published today (`D`) or yesterday (`D-1`) in IST is kept. Older or undated items are strictly dropped.
- **Quality Over Quantity (≤ 10 printable A4 pages):**
  - **Power & Energy Sector (70%, up to 10 top stories)**
  - **Business & Economy (18%, up to 3 top stories)**
  - **International Relations (12%, up to 2 top stories)**
- **Clean Factual Format:** Context, Key Figures (`MW/GW/GWh/₹/crore/%/dates`), detailed factual bullets, tags, and original publisher link. No `"Why it matters"` or `"ERLDC / GRID-INDIA implications"` sections.
- **Free Open-Source Sources Only (No Subscriptions):**
  - **Open API:** GDELT Project DOC 2.0 (`timespan=1d`, keyless, open-source).
  - **India Free RSS:** ET Energyworld (Power, Renewable, Oil & Gas, Coal), Mercom India, PV Magazine India, The Hindu (National, Business, International), Mint Economy, NDTV Top Stories.
  - **International Free RSS (No Paywall):** The Guardian (Energy, Business, World), BBC News World, Al Jazeera English, Deutsche Welle (DW) World, NPR News, OilPrice.com, CNBC Energy.
- **Strict ₹0 Spend Cap:** Optional Gemini Free Tier (`gemini-3.5-flash-lite` default, `gemini-helium`, `gemini-4-hydrogen`, `gemini-3.8-flash`) with summary caching & circuit breaker; works 100% free in extractive mode without any API key.
