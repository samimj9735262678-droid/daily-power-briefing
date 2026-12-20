# Zero-Cost Cloud Deployment & Setup Guide

Follow these steps once (~15 minutes) to run the system completely unattended at **08:30 AM IST every day** for **₹0/month**.

## 0. Credit Card & Billing Verification Checklist

| Component | Free Tier Allowance | Credit Card Required? | Monthly Cost |
| :--- | :--- | :--- | :--- |
| **GitHub Actions (Public repo)** | Unlimited standard Linux runner minutes | No | **₹0** |
| **GitHub Actions (Private repo)** | 2,000 Linux min/month (~60 min used) | No | **₹0** |
| **GitHub Pages (Public repo)** | 1 GB site, 100 GB/month bandwidth | No | **₹0** |
| **Cloudflare Pages (alt. for private repo)** | Unlimited static bandwidth, 500 builds/mo | No | **₹0** |
| **Google AI Studio Gemini API (Free Tier)** | Select Flash / Flash-Lite models, project-scoped RPM/RPD | No | **₹0** |
| **Gmail API (OAuth 2.0, personal `@gmail.com`)** | 500 emails/day (we send 1/day) | No | **₹0** |

> **Important note on Jio Google AI Pro:** Consumer carrier-bundled offers (such as Jio's Google AI Pro bundle) grant consumer Gemini app/storage perks and **do not reliably provide paid API credits in Google AI Studio**. Keep your AI Studio project strictly on the **Free Tier** with **no Google Cloud Billing linked**.

## 1. Create the GitHub Repository

1. Create a new **public** repository on GitHub (e.g., `daily-power-briefing`) so both GitHub Actions and GitHub Pages are 100% free with zero credit card.
   *(Never commit `.env`, `client_secret.json`, or API keys — `.gitignore` already blocks them.)*
2. Push this project folder to the `main` branch:
   ```bash
   git init
   git add .
   git commit -m "feat: initial Daily Power & Energy Intelligence Briefing System"
   git branch -M main
   git remote add origin https://github.com/YOUR_USERNAME/daily-power-briefing.git
   git push -u origin main
   ```
3. In GitHub: **Settings → Pages → Build and deployment → Source: GitHub Actions**.

## 2. Verify Google AI Studio Free Tier (Strict ₹0 Policy)

1. Go to [Google AI Studio](https://aistudio.google.com/) and create an API key in a **new project with NO billing linked**.
2. Open [AI Studio Rate Limits](https://aistudio.google.com/rate-limit) and confirm:
   - Tier shows **Free Tier** (do **not** click "Set up billing" or add prepaid credits).
   - Confirm `gemini-2.5-flash` or `gemini-2.5-flash-lite` is available on your project's Free Tier.
3. Optional: update `config/settings.json` → `gemini.allowed_free_models` if your project lists a different free-tier Flash model name.
4. Even if you leave `GEMINI_API_KEY` blank or hit a quota limit (`429`), the pipeline automatically stops Gemini calls and delivers the briefing using its built-in **extractive summarizer** at ₹0.

## 3. Configure Gmail OAuth 2.0 (Free, No Password Hardcoded)

1. Go to [Google Cloud Console](https://console.cloud.google.com/) (do **not** enable Billing).
2. Create a project (e.g., `power-briefing-mailer`) and enable the **Gmail API**.
3. Go to **Google Auth platform / OAuth consent screen**:
   - Choose **External**, fill App Name & your email.
   - Add scope: `https://www.googleapis.com/auth/gmail.send` (least privilege — send-only).
   - **Critical:** Click **Publish App** to switch status from **Testing** to **In Production** *before* generating the refresh token. In Testing mode, Google expires refresh tokens after **7 days**. (Full Google verification is not required for your own personal account.)
4. Go to **Credentials → Create Credentials → OAuth client ID → Desktop app**. Download the JSON file to a safe folder outside the repo.
5. Run the local helper once:
   ```bash
   python scripts/setup_gmail_oauth.py /path/to/client_secret.json
   ```
   Complete the browser prompt and note the printed `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, and `GMAIL_REFRESH_TOKEN`.

## 4. Add GitHub Actions Secrets

Go to **Repository → Settings → Secrets and variables → Actions → New repository secret** and add:

| Secret Name | Value |
| :--- | :--- |
| `GEMINI_API_KEY` | Your Free-Tier Google AI Studio API key (optional) |
| `GEMINI_MODEL` | `gemini-2.5-flash` (or `gemini-2.5-flash-lite`) |
| `DASHBOARD_URL` | `https://YOUR_USERNAME.github.io/daily-power-briefing/` |
| `GMAIL_CLIENT_ID` | From step 3 |
| `GMAIL_CLIENT_SECRET` | From step 3 |
| `GMAIL_REFRESH_TOKEN` | From step 3 |
| `GMAIL_RECIPIENT_EMAIL` | Your Gmail address |

## 5. Test the Cloud Execution

1. Open **Actions → Daily Power & Energy Intelligence Briefing → Run workflow**.
2. First test with `sample_mode = true`, `skip_email = false` to verify Pages deployment & Gmail delivery.
3. Then run with defaults (`false` / `false` / `false`) to verify live RSS collection, deduplication, and briefing delivery.
4. From then on, the workflow runs automatically every day at **08:30 AM IST (`0 3 * * *` UTC)** even when your laptop is off.
   *(Tip: GitHub Actions occasionally experiences minor queuing at exact top-of-hour `:00` UTC; if you prefer delivery slightly before 08:30 IST, change `cron: '0 3 * * *'` to `cron: '50 2 * * *'`.)*
