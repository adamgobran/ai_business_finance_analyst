# Deploying on Streamlit Community Cloud (free)

Entry point: `app/main.py`. Dependencies: `requirements.txt` (pinned). No editable install is
needed: the app adds `src/` to its import path itself.

## Before you start
- The code is pushed to GitHub: `adamgobran/ai_business_finance_analyst` (public repository).
- A free Gemini key from https://aistudio.google.com/apikey (optional: without it the demo runs
  with preset questions only).

## Steps
1. Go to https://share.streamlit.io and click **Continue with GitHub**. Authorize Streamlit.
2. Click **Create app** (top right), then **Deploy a public app from GitHub**.
3. Fill in the form:
   - **Repository:** `adamgobran/ai_business_finance_analyst`
   - **Branch:** `main`
   - **Main file path:** `app/main.py`
   - **App URL:** choose a name (this becomes your demo link).
4. Click **Advanced settings** and:
   - **Python version:** choose **3.12** exactly (tested on 3.12 and 3.13; do not pick a newer or prerelease version). It cannot be changed after deployment, so set it now.
   - **Secrets:** paste exactly this, with your own key (the key stays only in Streamlit):
     ```toml
     GEMINI_API_KEY = "paste-your-key-here"
     DEMO_PUBLIC = "1"
     QUESTIONS_PER_SESSION = "10"
     DAILY_QUESTION_LIMIT = "100"
     SEC_USER_AGENT = "Your project name your-email@example.com"
     LIVE_COMPANIES_PER_SESSION = "3"
     ```
     Leave out `GEMINI_API_KEY` to run in demo mode (no AI calls, no cost).
     `SEC_USER_AGENT` is the identification the SEC asks of every automated client (project name
     plus a contact email you are happy to share with the SEC). It is a secret: never commit it.
     Without it, "Company research" works only with the 5 saved snapshots (no live EDGAR).
     `LIVE_COMPANIES_PER_SESSION` caps how many distinct companies one visitor can fetch live;
     further companies fall back to snapshots (default 3).
5. Click **Save**, then **Deploy**. The first start takes a few minutes while packages install.
6. Open the app and check: a yellow "Public demo" notice at the top, sample data labelled
   "synthetic", and the upload limit "5 MB, 50,000 rows" in the sidebar.

## Changing a setting later
App list at https://share.streamlit.io, click the three dots next to the app, **Settings**,
**Secrets**, edit, **Save**. The app restarts.

## What `DEMO_PUBLIC` does
Upload limit 5 MB and 50,000 rows, a notice that uploads are processed on a shared server, and
the local `.env` file is never read (settings come from environment or Streamlit secrets only).

## Company research mode on the public demo
Live EDGAR requests are cached on disk (24 hours) and rate-limited to 4 per second in total, far
below the SEC limit of 10 per second. If EDGAR cannot be reached or a visitor reaches
`LIVE_COMPANIES_PER_SESSION`, the app shows a saved snapshot and says so. AI questions in this mode
share `QUESTIONS_PER_SESSION` and `DAILY_QUESTION_LIMIT` with the rest of the app.

## Cost and limits
Running cost is zero on the free tiers. AI use is capped by `QUESTIONS_PER_SESSION` and
`DAILY_QUESTION_LIMIT`; the daily counter lives in memory and resets when the app restarts or
sleeps. Google's own free-tier rate limit also applies; when it is hit the app falls back to
preset questions. Free apps sleep after inactivity and wake on the next visit.
