# Google AdSense Approval & Monetization Checklist for theviralpage.com

Before submitting `https://www.theviralpage.com` to Google AdSense, complete these steps:

## 1. Clean Up Existing Policy Risks & Artifacts
- [ ] **Delete or unpublish the `iKeyMonitor` post** ("How to Install iKeyMonitor to Monitor Calls and Texts on Android Phones"). Phone-monitoring/spyware tutorials and PayProGlobal spyware affiliate links commonly trigger AdSense policy rejections.
- [ ] **Clean up the *"Boom Boom Fashion"* post**: Remove raw ChatGPT citation strings (`Top Down Trading+1...`, `TikTok+1YouTube+1`) and `?utm_source=chatgpt.com` query parameters.
- [ ] **Fix the typo in *"The Top 5 Online Influencers"*** (`Instragram` -> `Instagram`, and link Cristiano Ronaldo to `instagram.com` consistently).
- [ ] **Remove AdMaven tags if applying purely to AdSense first**, or ensure ad density remains clean and non-intrusive (no pop-unders/redirects, which violate AdSense).

## 2. Publish Required Trust Pages (Files in `pages/`)
Create 4 Blogger Pages with these exact URL slugs (matching the new theme footer/nav):
- [ ] `/p/about.html` — paste `pages/about.html`
- [ ] `/p/contact.html` — paste `pages/contact.html`
- [ ] `/p/privacy-policy.html` — replace your current draft (which has `[2025-05-10]`) with `pages/privacy-policy.html`
- [ ] `/p/disclaimer.html` — paste `pages/disclaimer.html`

## 3. Enable Blogger Settings for SEO & Monetization
- [ ] **HTTPS Redirect**: Blogger Settings -> HTTPS -> Turn ON *HTTPS Redirect* (`theviralpage.com` -> `https://www.theviralpage.com`).
- [ ] **Comments**: Blogger Settings -> Comments -> Set *Comment Location* to **Embedded** (so post CTAs actually have a comment box).
- [ ] **Search Preferences / `ads.txt`**: Blogger Settings -> Monetization -> Enable *Custom ads.txt* and paste the line Google AdSense gives you (`google.com, pub-XXXXXXXXXXXXXXXX, DIRECT, f08c47fec0942fa0`).
- [ ] **Update `YOUR_GITHUB_USERNAME`** in `theme/theviralpage-theme.xml` line 18–19 so the fallback OpenGraph image URL points to your GitHub repo's `assets/default-og.png`.

## 4. Build Consistent Fresh Content Before Applying
- [ ] Let the daily GitHub Actions workflow run for **2–3 weeks** (around 20–30 clean, original, formatted articles with images) before submitting your AdSense review request.
- [ ] Once approved, paste your AdSense script in `<head>` of the theme (replacing `ca-pub-XXXXXXXXXXXXXXXX`) and add your ad unit `<ins class="adsbygoogle">` snippets into **Layout -> Top Leaderboard Ad**, **Sidebar Ad**, and the **Below Post Ad Slot**.
