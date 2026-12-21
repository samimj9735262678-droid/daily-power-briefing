# Free Open-Source Setup & Mobile Guide

This system runs **automatically every day at 08:30 AM IST** (`02:50 UTC` trigger) and **on request from your mobile phone** for **₹0/month** — using only free, non-subscription RSS feeds and the keyless **GDELT Project DOC 2.0 API** (no CERC/CEA scraping, no paywall bypassing).

## 1. Strict D / D-1 News Rule & 10-Page Cap
- **Only D (today) or D-1 (yesterday) in IST** is included; older or undated articles are dropped automatically.
- **Max 10 printable A4 pages** prioritizing the **top ~15 most important developments** (`10` Power & Energy 70% · `3` Business 18% · `2` International Relations 12%) with complete factual context, key figures, and bullet points.
- `"Why it matters"` and `"ERLDC / GRID-INDIA implications"` are completely removed.

## 2. Run on Request from Your Mobile
1. Open **https://samimj9735262678-droid.github.io/daily-power-briefing/** on your phone and add it to your Home Screen (`⋮ → Add to Home screen` on Android, `Share → Add to Home Screen` on iPhone).
2. Tap **▶ Run Now (Mobile)** → **Run workflow** (`Branch: main`) to trigger a fresh run anytime.
3. Or use the free **GitHub Mobile** app → **Actions** → **Daily Power & Energy Intelligence Briefing** → **Run workflow**.
4. *(Optional 1-tap shortcut)* Send a `POST` to `https://api.github.com/repos/samimj9735262678-droid/daily-power-briefing/actions/workflows/daily-briefing.yml/dispatches` with a repo-scoped fine-grained PAT (`actions: write`) and JSON body `{"ref":"main","inputs":{"skip_email":"true"}}`.

## 3. Optional Free-Tier Gemini API Key (Strict ₹0 Policy)
- You do **not** need an API key — extractive mode runs free forever.
- If you want Gemini-written summaries, add `GEMINI_API_KEY` from an **unbilled** [Google AI Studio](https://aistudio.google.com/) project (default model: `gemini-3.5-flash-lite`; deprecated `gemini-2.5-flash` is blocked). Never link Google Cloud Billing.
