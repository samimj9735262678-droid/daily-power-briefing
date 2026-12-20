# Zero-Cost Cloud Deployment & Setup Guide

Follow these steps once (~15 minutes) to run the system completely unattended at **08:30 AM IST every day** for **₹0/month**.

## 0. Verified Architecture, Free-Tier Limits & Billing Checklist (December 2026)

| Component | Free Tier Allowance | Credit Card Required? | Monthly Cost |
| :--- | :--- | :--- | :--- |
| **GitHub Actions (Public repo)** | Unlimited standard 2-core Linux runner minutes | No | **₹0** |
| **GitHub Actions (Private repo)** | $12/mo free compute (~2,000 Linux min/mo; ~60 min used) | No | **₹0** |
| **GitHub Pages (Public repo)** | Static dashboard & archive (1 GB site, 100 GB/mo bandwidth) | No | **₹0** |
| **Cloudflare Pages (alt. for private repo)** | Unlimited static bandwidth, 500 builds/mo | No | **₹0** |
| **Google AI Studio Gemini API (Free Tier)** | `gemini-3.5-flash-lite` (default), `gemini-helium`, `gemini-4-hydrogen`, `gemini-3.8-flash` (project-scoped RPM/RPD) | No | **₹0** |
| **Gmail API (OAuth 2.0, personal `@gmail.com`)** | 500 recipients/day (this app sends 1 email/day) | No | **₹0** |

> **Critical December 2026 Gemini API Model Notice:**
> - `gemini-2.5-flash` and `gemini-2.5-pro` were **deprecated on December 1, 2026** and closed to new projects (requests route automatically to newer models). This repo blocks them in the free-tier allowlist and defaults to **`gemini-3.5-flash-lite`**.
> - **Jio Google AI Pro Bundle:** Promotional / partner-bundled consumer plans grant Gemini app & storage perks and **do not guarantee free developer API credits in Google AI Studio**. Keep your AI Studio project strictly on the **Free Tier** with **NO Google Cloud Billing linked**.
> - **Data note:** Free-tier Gemini API requests may be used by Google to improve products — acceptable for public news headlines/snippets. Never send private/confidential grid logs.

## 1. Repository & GitHub Pages (Already Active)

- Repository: `samimj9735262678-droid/daily-power-briefing` (**Public**)
- Dashboard URL: `https://samimj9735262678-droid.github.io/daily-power-briefing/`
- Workflow schedule: `cron: '50 2 * * *'` (triggers at 08:20 AM IST to absorb GitHub Actions top-of-hour queue jitter for **08:30 AM IST** delivery).
- Pages source: **Settings → Pages → Build and deployment → Source: GitHub Actions**.

## 2. Configure Google AI Studio Free Tier (Optional — Strict ₹0 Policy)

1. Open [Google AI Studio](https://aistudio.google.com/) and create an API key in a **new project with NO billing linked**.
2. Check [AI Studio Rate Limits](https://aistudio.google.com/docs/rate-limits) and confirm your project shows **Free Tier** (do **not** click "Set up billing" or add prepaid credits).
3. Confirm **`gemini-3.5-flash-lite`** (recommended default) or `gemini-helium` / `gemini-4-hydrogen` / `gemini-3.8-flash` is available on your project's Free Tier.
4. Even if you leave `GEMINI_API_KEY` empty or exhaust quota (`HTTP 429`), the circuit breaker stops Gemini calls immediately and delivers the full briefing using zero-cost **extractive summaries**.

## 3. Configure Gmail OAuth 2.0 (Free, No Password Hardcoded)

1. Go to [Google Cloud Console](https://console.cloud.google.com/) (**do NOT enable Billing**).
2. Create a project (e.g. `power-briefing-mailer`) and enable the **Gmail API**.
3. Open **Google Auth platform / OAuth consent screen**:
   - Choose **External**, fill App Name & your Gmail.
   - Add least-privilege scope: `https://www.googleapis.com/auth/gmail.send` (send-only).
   - **Critical:** Switch Publishing Status from **Testing** to **In Production** *before* creating the refresh token so it does **not** expire after 7 days.
4. Open **Credentials → Create Credentials → OAuth client ID → Desktop app** and download the JSON file outside the repo.
5. Run locally once:
   ```bash
   python scripts/setup_gmail_oauth.py /path/to/client_secret.json
   ```
   Copy the printed `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, and `GMAIL_REFRESH_TOKEN`.

## 4. Add GitHub Actions Secrets

Go to **Repository → Settings → Secrets and variables → Actions → New repository secret**:

| Secret Name | Value | Required? |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | Your Free-Tier Google AI Studio API key | Optional (extractive fallback works without it) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` (default) | Optional |
| `DASHBOARD_URL` | Auto-derived as `https://OWNER.github.io/REPO/` if unset | Optional |
| `GMAIL_CLIENT_ID` | From step 3 | Required for Gmail delivery |
| `GMAIL_CLIENT_SECRET` | From step 3 | Required for Gmail delivery |
| `GMAIL_REFRESH_TOKEN` | From step 3 | Required for Gmail delivery |
| `GMAIL_RECIPIENT_EMAIL` | Your Gmail address | Required for Gmail delivery |

## 5. Verify Cloud Execution

1. Merge the PR into `main` (GitHub Actions `schedule` crons run only from the default branch).
2. Open **Actions → Daily Power & Energy Intelligence Briefing → Run workflow**.
3. Run once with `dry_run=false`, `skip_email=false`, `sample_mode=false`.
4. Confirm:
   - All unit tests pass.
   - Sources show healthy counts (including `fallback` indicator for feeds blocked from cloud IPs).
   - Dashboard updates at `https://samimj9735262678-droid.github.io/daily-power-briefing/`.
   - Briefing email arrives in your Gmail (and re-running the same day skips sending a duplicate).
