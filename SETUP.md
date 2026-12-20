# Zero-Cost Cloud Deployment, Mobile Trigger & Gmail Setup Guide

Follow these steps once (~10–15 minutes) to run your **~10-page daily briefing** completely unattended at **08:30 AM IST every day** (plus on-demand from your phone) for **₹0/month**.

## 0. Verified Free-Tier Architecture & Limits (December 2026)

| Component | Free Tier Allowance | Credit Card Required? | Monthly Cost |
| :--- | :--- | :--- | :--- |
| **GitHub Actions (Public repo)** | Unlimited standard 2-core Linux runner minutes | No | **₹0** |
| **GitHub Pages (Public repo)** | Static dashboard & archive (1 GB site, 100 GB/mo bandwidth) | No | **₹0** |
| **Google AI Studio Gemini API (Free Tier)** | `gemini-3.5-flash-lite` (default), `gemini-helium`, `gemini-4-hydrogen`, `gemini-3.8-flash` | No | **₹0** |
| **Gmail API (OAuth 2.0, personal `@gmail.com`)** | 500 recipients/day (1 email/day used) | No | **₹0** |

> **Important Notes:**
> - **Coverage mix:** **70% Power & Energy Sector** (merged — grid ops, CERC/CEA/MoP/MNRE, GNA/DSM/SCED/SCUC/DAM/RTM, BESS, hydro, thermal, solar, wind, hydrogen, nuclear, oil, gas, coal), **18% Business & Economy**, **12% International Relations**. Up to **~10 printable A4 pages** (30 rich stories).
> - **If Gemini API stops working:** The pipeline automatically enriches public, `robots.txt`-permitted, non-paywalled articles with real lead paragraphs & metadata, then runs the **enhanced extractive summarizer** (extracting 4–6 real factual sentences, key figures like MW/GW/₹/%, context, and sector-specific why-it-matters takeaways) at **₹0**.
> - **Deprecated Gemini 2.5:** `gemini-2.5-flash` & `gemini-2.5-pro` were deprecated Dec 1, 2026. Keep `GEMINI_MODEL` on `gemini-3.5-flash-lite` (or leave unset to use default).

## 1. Automatic Schedule + Triggering from Your Mobile Phone

- **Automatic daily run:** `cron: '50 2 * * *'` (triggers at **08:20 AM IST** to absorb GitHub Actions top-of-hour queue jitter for **08:30 AM IST** delivery).
- **Option A — Dashboard "▶ Run Now (Mobile)" Button (Easiest, 2 taps):**
  1. Open https://samimj9735262678-droid.github.io/daily-power-briefing/ on your phone and tap **▶ Run Now (Mobile)**.
  2. Sign in to GitHub (or open in the free **GitHub Mobile** app → Actions → *Daily Power & Energy Intelligence Briefing* → **Run workflow**).
  3. Set `force_email = true` if an email already went out today and you want another one immediately.
- **Option B — One-Tap Home Screen Shortcut (iOS Shortcuts / Android HTTP Shortcuts):**
  1. Create a **Fine-grained Personal Access Token** at GitHub → Settings → Developer settings → Fine-grained tokens:
     - Repository access: **Only `daily-power-briefing`**
     - Permissions: **Actions → Read and write**
  2. Configure a POST request:
     - URL: `https://api.github.com/repos/samimj9735262678-droid/daily-power-briefing/actions/workflows/daily-briefing.yml/dispatches`
     - Headers:
       - `Authorization: Bearer YOUR_FINE_GRAINED_TOKEN`
       - `Accept: application/vnd.github+json`
       - `Content-Type: application/json`
     - Body: `{"ref":"main","inputs":{"force_email":"true"}}`
  3. Pin the shortcut to your phone's home screen for a true **1-tap briefing trigger**.

## 2. Configure Gmail OAuth 2.0 (Secure, Free, Zero Hardcoded Passwords)

Because Gmail OAuth requires approving access from your own Google Account, complete this 5-minute setup once on your computer (never paste secrets in chat):

1. Go to [Google Cloud Console](https://console.cloud.google.com/) (**do NOT enable Billing**).
2. Create a project (e.g. `power-briefing-mailer`) and enable **Gmail API**.
3. Open **Google Auth platform / OAuth consent screen**:
   - Choose **External**, enter app name & your Gmail.
   - Add least-privilege scope: `https://www.googleapis.com/auth/gmail.send` (send-only).
   - **Critical:** Switch Publishing Status from **Testing** to **In Production** *before* running step 5 so your refresh token does **not** expire after 7 days.
4. Open **Credentials → Create Credentials → OAuth client ID → Desktop app** and download `client_secret.json` outside this repo.
5. Run locally:
   ```bash
   python scripts/setup_gmail_oauth.py /path/to/client_secret.json
   ```
6. Add the printed secrets to **GitHub → Settings → Secrets and variables → Actions** (or using GitHub CLI):
   ```bash
   gh secret set GMAIL_CLIENT_ID -R samimj9735262678-droid/daily-power-briefing
   gh secret set GMAIL_CLIENT_SECRET -R samimj9735262678-droid/daily-power-briefing
   gh secret set GMAIL_REFRESH_TOKEN -R samimj9735262678-droid/daily-power-briefing
   gh secret set GMAIL_RECIPIENT_EMAIL -R samimj9735262678-droid/daily-power-briefing
   ```
   *(Optional)* Also add `GEMINI_API_KEY` from an unbilled [Google AI Studio](https://aistudio.google.com/) project for even richer AI narrative summaries.

> **Gmail anti-clipping protection:** Gmail clips emails larger than **102 KB**. When a detailed 10-page dossier exceeds ~92 KB, the mailer automatically sends a crisp condensed mobile edition with a direct button to open the full 10-page printable HTML report.
