# The Viral Page — Blogger Redesign & Daily Auto-Publisher

Complete upgrade package for **[https://www.theviralpage.com](https://www.theviralpage.com)**:
1. **Responsive, AdSense-ready Blogger XML Theme** (`theme/theviralpage-theme.xml`)
2. **AdSense-compliant Trust & Legal Pages** (`pages/`)
3. **Daily Automated Content Pipeline** (`automation/` + `.github/workflows/daily-publish.yml`)

---

## Folder Structure
- `theme/theviralpage-theme.xml` — Responsive 2-column magazine card grid, SVG header brand, excerpts on homepage, fixed mobile viewport, TikTok & YouTube embed support, native Blogger comments, structured JSON-LD, and pre-styled AdSense slots.
- `pages/` — Copy-paste HTML for `About`, `Contact`, `Privacy Policy`, and `Affiliate & Editorial Disclosure`.
- `automation/` — Python trend fetcher (Google Trends + Reddit), Pillow 1200x630 cover generator, Gemini/OpenAI policy-safe article writer, and Blogger API v3 / Mail-to-Blogger publisher.
- `scripts/get_blogger_token.py` — One-time helper to get a Google OAuth2 refresh token for Blogger API.
- `adsense-checklist.md` — Exact cleanup and monetization approval checklist for `theviralpage.com`.

---

## Step 1: Upload the New Blogger Theme
1. Open [Blogger](https://www.blogger.com) -> **Theme** -> click the dropdown arrow next to **Customize** -> **Backup** (save your old theme first).
2. Open `theme/theviralpage-theme.xml` and replace `YOUR_GITHUB_USERNAME` with your GitHub username (so `assets/default-og.png` resolves).
3. In Blogger -> **Theme** -> **Restore** -> **Upload** `theme/theviralpage-theme.xml`.
4. Go to **Pages** in Blogger and create/update `About`, `Contact`, `Privacy Policy`, and `Disclaimer` from `pages/*.html`.

---

## Step 2: Set Up Daily Auto-Publishing on GitHub Actions
1. Push this folder to a GitHub repository (e.g., `theviralpage`).
2. Add **Repository Secrets** (`Settings -> Secrets and variables -> Actions -> Secrets`):
   - **LLM Key** (pick one):
     - `GEMINI_API_KEY` (recommended — get a free/paid key from Google AI Studio)
     - *or* `OPENAI_API_KEY` (and set repository Variable `LLM_PROVIDER=openai`)
   - **Publishing Credentials** (Option A — Recommended: **Blogger API v3**):
     - `BLOGGER_BLOG_ID` (the numeric ID in your Blogger dashboard URL `blogger.com/blog/posts/<BLOG_ID>`)
     - `BLOGGER_CLIENT_ID` & `BLOGGER_CLIENT_SECRET` (Google Cloud Console OAuth 2.0 Desktop/Web credentials with Blogger API v3 enabled)
     - `BLOGGER_REFRESH_TOKEN` (run `python scripts/get_blogger_token.py` once locally to generate it)
   - **Alternative Option B (Mail-to-Blogger — no OAuth needed)**:
     - Set Repository Variable `PUBLISH_MODE=mail`
     - Add Secrets `SMTP_USER`, `SMTP_PASSWORD` (Gmail App Password), and `BLOGGER_MAIL_ADDRESS` (from Blogger `Settings -> Email -> Posting using email`).
3. Go to **Actions -> Daily Viral Page Publisher -> Run workflow** (test with `dry_run: true` first, then run live!).

---

## Step 3: Run & Test Locally
```bash
pip install -r requirements.txt
pytest
python -m automation.run_daily --dry-run --posts 1
```
Dry-run previews are saved under `data/previews/` and cover images under `assets/covers/`.
