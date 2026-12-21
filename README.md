# Daily Power & Energy Briefing (Free Open-Source · D / D-1 Only)

A zero-cost, cloud-hosted daily news briefing using **only free, open-access, non-subscription RSS feeds & the keyless GDELT Project DOC 2.0 API** — **zero scraping of CERC/CEA or paywalled sites**. Targets **10 full printable pages** (extending to **11–12 pages** for major news days; never artificially shrunk to 5–6 pages!), delivered every day at **08:30 AM IST** (`cron: '50 2 * * *'` UTC) **plus on-request mobile triggering**.

- **Live Dashboard:** https://samimj9735262678-droid.github.io/daily-power-briefing/

## Key Features
- **Strict D / D-1 Only (IST):** Only news published today (`D`) or yesterday (`D-1`) in IST is kept.
- **Target 10 Pages (Max 12 Printable Pages):** Dynamic 70/18/12 packing (`Power & Energy` up to 26, `Business` up to 7, `IR` up to 5) fills cleanly to ~10 pages (up to 12 on major news days).
- **★ Mark Important & Deep Analysis:** Tap **☆ Mark Important & Analyze** on any card for an instant structured breakdown (key figures, entities, verification checklist, related stories today), or trigger the cloud workflow (`.github/workflows/analyze-important.yml`) to save full cross-archive / optional Gemini Free-Tier deep analyses permanently in the **★ Marked Important & Analyses** tab.
- **💬 Permission-Based WhatsApp Self-Message:** Generates a crisp daily briefing draft (`docs/reports/whatsapp-latest.txt`). Enter your own WhatsApp number privately inside the dashboard (stored **only in your device's browser `localStorage`**, never committed to the public GitHub repo) and tap **Open in WhatsApp →** — WhatsApp opens pre-filled so you explicitly review and tap **Send**.
- **Clean Factual Format:** Context, Key Figures, detailed factual bullets, tags, and original publisher links. No `"Why it matters"` or `"ERLDC / GRID-INDIA implications"`.
- **Strict ₹0 Spend Cap:** Works 100% free without any API key; optional Gemini Free Tier (`gemini-3.5-flash-lite` default) protected by strict allowlist, caching, and circuit breaker.
