"""Tests for the Blogger XML theme, trend discovery, sanitizer, cover generator, and dry-run pipeline."""

import base64
from io import BytesIO
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import xml.etree.ElementTree as ET

from PIL import Image
import requests

from automation.config import Config
from automation.cover_image import _is_photo_candidate_url, generate_cover_png, generate_gemini_cover
from automation.generator import (
    SYSTEM_PROMPT,
    _call_gemini,
    build_hero_figure_html,
    generate_article,
    sanitize_html_body,
)
from automation.run_daily import run_daily
from automation.trends import (
    TrendTopic,
    discover_topics,
    extract_youtube_id,
    infer_topic_category,
    is_adsense_safe,
    is_duplicate_topic,
    is_relevant_viral_topic,
    parse_google_trends_rss,
    parse_news_rss,
    parse_reddit_listing,
    parse_reddit_rss,
    parse_traffic_count,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestThemeAndPipeline(unittest.TestCase):
    def test_blogger_theme_is_valid_xml_and_responsive(self) -> None:
        theme_path = REPO_ROOT / "theme" / "theviralpage-theme.xml"
        raw = theme_path.read_text(encoding="utf-8")
        xml_body = re.sub(r"<\?xml[^>]*\?>\s*", "", raw)
        xml_body = re.sub(r"<!DOCTYPE[^>]*>\s*", "", xml_body)
        root = ET.fromstring(xml_body)

        self.assertTrue(root.tag.endswith("html"))
        self.assertIn("width=device-width, initial-scale=1", raw)
        self.assertIn("max-image-preview:large", raw)
        self.assertIn("tvpRelatedGrid", raw)
        self.assertIn("datePublished", raw)
        self.assertIn("dateModified", raw)
        self.assertIn('"@type": "NewsArticle"', raw)
        self.assertIn('"@type": "BreadcrumbList"', raw)
        self.assertIn("name='description'", raw)
        self.assertIn("noindex, follow, max-image-preview:large", raw)
        self.assertIn("| The Viral Page</title>", raw)
        self.assertIn("mainEntityOfPage", raw)
        self.assertIn("/search/label/Gaming", raw)
        self.assertIn("/search/label/Deals", raw)
        self.assertNotIn("/search/label/Reddit", raw)
        self.assertIn("https://www.googletagmanager.com/gtag/js?id=G-C8785H3DX6", raw)
        self.assertIn("https://www.tiktok.com/embed.js", raw)
        self.assertIn("<b:widget id='Blog1'", raw)
        self.assertIsNone(re.search(r"<script\b[^>]*/>", raw))

    def test_google_trends_rss_and_safety_filters(self) -> None:
        sample_rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0" xmlns:ht="https://trends.google.com/trending/rss">
          <channel>
            <item>
              <title>Lola Young Messy Tour</title>
              <ht:approx_traffic>50,000+</ht:approx_traffic>
              <ht:news_item>
                <ht:news_item_title>Lola Young announces new dates</ht:news_item_title>
                <ht:news_item_url>https://example.com/lola</ht:news_item_url>
              </ht:news_item>
            </item>
          </channel>
        </rss>"""
        topics = parse_google_trends_rss(sample_rss)
        self.assertEqual(len(topics), 1)
        self.assertEqual(topics[0].title, "Lola Young announces new dates")
        self.assertEqual(topics[0].traffic_volume, 50000)
        self.assertEqual(parse_traffic_count("100,000+"), 100000)
        self.assertIn("50,000+", topics[0].summary)

        reddit_atom = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>Out of the Loop on Viral Audio</title>
            <link href="https://www.reddit.com/r/OutOfTheLoop/comments/abc/viral_audio/"/>
            <content type="html">&lt;p&gt;Check this clip https://www.youtube.com/watch?v=irVNGjRFZGk&lt;/p&gt;</content>
          </entry>
        </feed>"""
        rss_topics = parse_reddit_rss(reddit_atom, subreddit="OutOfTheLoop", category="Trends")
        self.assertEqual(len(rss_topics), 1)
        self.assertEqual(rss_topics[0].youtube_video_id, "irVNGjRFZGk")

        news_rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><item>
          <title>New Sci-Fi Release Date Set</title>
          <link>https://variety.com/example</link>
          <description>&lt;p&gt;Trailer drops today.&lt;/p&gt;</description>
        </item></channel></rss>"""
        news_topics = parse_news_rss(news_rss, source="Variety", category="Movies")
        self.assertEqual(len(news_topics), 1)
        self.assertEqual(news_topics[0].category, "Movies")

        self.assertTrue(is_adsense_safe("Mission Impossible Final Reckoning Box Office"))
        self.assertFalse(is_adsense_safe("How to install spyware to monitor calls and texts"))
        self.assertTrue(is_relevant_viral_topic("Avengers: Doomsday Official Trailer Breaks Records"))
        self.assertTrue(is_relevant_viral_topic("Apple's Refreshed AirPods Max Hit a Record-Low Price"))
        self.assertFalse(is_relevant_viral_topic("Portland Trail Blazers vs. Washington Wizards Prediction, Odds & Picks"))
        self.assertFalse(is_relevant_viral_topic("Boston Celtics vs. Miami Heat NBA Showcase"))
        self.assertFalse(is_relevant_viral_topic("Live alle 15: Sassuolo-Parma, D'Aversa punta su Berardi"))
        self.assertFalse(is_relevant_viral_topic("Watch Bundesliga: Bayern Munich v Werder Bremen"))
        self.assertTrue(is_duplicate_topic("Lola Young Messy TikTok Trend", ["Lola Young: Messy TikTok Trend"]))
        self.assertTrue(
            is_duplicate_topic(
                "Amazon is now knocking more than 80 percent off select streaming services",
                ["Amazon Cuts Streaming Prices by Over 80%: How to Get AMC+, Starz, and More for Cheap"],
            )
        )
        self.assertEqual(infer_topic_category("Amazon Cuts Streaming Prices by Over 80%", "", "Technology"), "Deals")
        self.assertEqual(infer_topic_category("Of course AI can’t make GTA VI", "", "Technology"), "Gaming")
        self.assertNotIn("New Sci-Fi Movie Trailer", ["Lola Young Messy TikTok Trend"])
        self.assertFalse(is_duplicate_topic("New Sci-Fi Movie Trailer", ["Lola Young Messy TikTok Trend"]))

        with tempfile.TemporaryDirectory() as tmp:
            hist = Path(tmp) / "history.json"
            hist.write_text(
                '{"posts": [{"title": "Amazon Cuts Streaming Prices", "topic_title": "Amazon 80 off", "reference_url": "https://www.theverge.com/deal-1"}]}',
                encoding="utf-8",
            )
            cands = [
                TrendTopic(title="Totally Different Rewritten Headline", category="Deals", source="The Verge", reference_url="https://www.theverge.com/deal-1", score=95.0),
                TrendTopic(title="Fresh Gaming Release Trailer", category="Gaming", source="PC Gamer", reference_url="https://www.pcgamer.com/new-1", score=80.0),
            ]
            with patch("automation.trends.fetch_google_trends", return_value=cands), \
                 patch("automation.trends.fetch_reddit_trends", return_value=[]), \
                 patch("automation.trends.fetch_news_rss_trends", return_value=[]), \
                 patch("automation.trends.fetch_existing_blog_titles", return_value=[]):
                picked = discover_topics("https://www.theviralpage.com", hist, limit=5)
            self.assertEqual(len(picked), 1)
            self.assertEqual(picked[0].title, "Fresh Gaming Release Trailer")

    def test_reddit_listing_skips_nsfw_and_stickied(self) -> None:
        payload = {
            "data": {
                "children": [
                    {"data": {"title": "Pinned Rules", "stickied": True, "over_18": False, "ups": 500}},
                    {"data": {"title": "NSFW Leak", "stickied": False, "over_18": True, "ups": 500}},
                    {"data": {"title": "Viral Red Carpet Look", "stickied": False, "over_18": False, "ups": 1200, "permalink": "/r/pop/1"}},
                ]
            }
        }
        topics = parse_reddit_listing(payload, subreddit="popculturechat", category="Trends")
        self.assertEqual(len(topics), 1)
        self.assertEqual(topics[0].title, "Viral Red Carpet Look")
        self.assertEqual(extract_youtube_id("https://www.youtube.com/watch?v=irVNGjRFZGk"), "irVNGjRFZGk")
        self.assertEqual(extract_youtube_id("https://youtu.be/Wb8Tq_HD4E8?si=abc"), "Wb8Tq_HD4E8")

    def test_sanitize_html_removes_ai_artifacts_and_scripts(self) -> None:
        dirty = (
            "```html\n<h1>Headline</h1>"
            "<p>See trend Top Down Trading+1I Am More Scarsdale+1 on "
            '<a href="https://example.com/?utm_source=chatgpt.com">link</a>.</p>'
            "<script>alert(1)</script>\n```"
        )
        cleaned = sanitize_html_body(dirty)
        self.assertNotIn("```", cleaned)
        self.assertNotIn("<script", cleaned)
        self.assertNotIn("<h1>", cleaned)
        self.assertIn("<h2>Headline</h2>", cleaned)
        self.assertNotIn("?utm_source=chatgpt.com", cleaned)
        self.assertNotIn("+1", cleaned)
        self.assertIn("850-1,200 word", SYSTEM_PROMPT)
        self.assertIn("UNIQUE, story-specific", SYSTEM_PROMPT)
        self.assertIn("135-155 characters", SYSTEM_PROMPT)

        hero = build_hero_figure_html("https://example.com/a.png", "Why 'Avengers' & \"Doomsday\" Soar")
        self.assertIn('width="1200" height="630"', hero)
        self.assertIn('fetchpriority="high"', hero)
        self.assertIn("&#x27;Avengers&#x27;", hero)
        self.assertIn("&quot;Doomsday&quot;", hero)

        art = generate_article(
            TrendTopic(title="Test Film Debut", category="Movies", source="Variety", summary="Big debut."),
            Config(),
            related_posts=[
                {"title": "Past Tech Hit", "url": "https://www.theviralpage.com/2026/12/past-tech.html", "category": "Technology"},
                {"title": "Past Movie Hit", "url": "https://www.theviralpage.com/2026/12/past-movie.html", "category": "Movies"},
            ],
        )
        self.assertTrue(10 <= len(art.meta_description) <= 158)
        self.assertIn("https://www.theviralpage.com/2026/12/past-movie.html", art.html_body)

    def test_call_gemini_falls_back_on_404_via_list_models(self) -> None:
        r_404 = MagicMock(status_code=404)
        r_list = MagicMock(status_code=200)
        r_list.json.return_value = {
            "models": [
                {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
            ]
        }
        r_ok = MagicMock(status_code=200)
        r_ok.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "{\"title\":\"OK\"}"}]}}]
        }

        cfg = Config(gemini_api_key="test-key", gemini_model="gemini-old-404")
        with patch("automation.generator.requests.post", side_effect=[r_404, r_404, r_404, r_404, r_ok]) as mock_post, \
             patch("automation.generator.requests.get", return_value=r_list) as mock_get:
            out = _call_gemini("hello", cfg)
            self.assertEqual(out, '{"title":"OK"}')
            mock_get.assert_called_once()
            self.assertIn("gemini-3.8-flash:generateContent", mock_post.call_args.args[0])

    def test_call_gemini_falls_back_on_read_timeout(self) -> None:
        r_ok = MagicMock(status_code=200)
        r_ok.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "{\"title\":\"FastFallback\"}"}]}}]
        }
        cfg = Config(gemini_api_key="test-key", gemini_model="gemini-3.8-flash")
        with patch(
            "automation.generator.requests.post",
            side_effect=[requests.exceptions.ReadTimeout("timed out"), r_ok],
        ) as mock_post:
            out = _call_gemini("hello", cfg)
            self.assertEqual(out, '{"title":"FastFallback"}')
            self.assertIn("gemini-3.6-flash:generateContent", mock_post.call_args.args[0])

    def test_call_gemini_falls_back_and_retries_on_503(self) -> None:
        r_503 = MagicMock(status_code=503)
        r_ok = MagicMock(status_code=200)
        r_ok.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "{\"title\":\"Recovered503\"}"}]}}]
        }
        cfg = Config(gemini_api_key="test-key", gemini_model="gemini-3.8-flash")
        with patch("automation.generator.requests.post", side_effect=[r_503, r_ok]) as mock_post:
            out = _call_gemini("hello", cfg)
            self.assertEqual(out, '{"title":"Recovered503"}')
            self.assertIn("gemini-3.6-flash:generateContent", mock_post.call_args.args[0])

        r_503_all = MagicMock(status_code=503)
        r_list = MagicMock(status_code=200)
        r_list.json.return_value = {
            "models": [{"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]}]
        }
        with patch("automation.generator.time.sleep") as mock_sleep, \
             patch("automation.generator.requests.get", return_value=r_list), \
             patch("automation.generator.requests.post", side_effect=[r_503_all, r_503_all, r_503_all, r_503_all, r_ok]):
            out = _call_gemini("hello", cfg)
            self.assertEqual(out, '{"title":"Recovered503"}')
            mock_sleep.assert_called_once_with(5)

    def test_generate_cover_png_creates_1200x630_image(self) -> None:
        self.assertFalse(_is_photo_candidate_url("https://upload.wikimedia.org/Tennessee_Volunteers_logo.png"))
        self.assertFalse(_is_photo_candidate_url("https://upload.wikimedia.org/49ers_uniform.png"))
        self.assertTrue(_is_photo_candidate_url("https://upload.wikimedia.org/stadium_crowd.jpg"))
        with tempfile.TemporaryDirectory() as tmp:
            out_png = Path(tmp) / "cover.png"
            generate_cover_png("Inside 2026's Biggest Viral Sound", "Trends", out_png)
            self.assertTrue(out_png.exists())
            with Image.open(out_png) as img:
                self.assertEqual(img.size, (1200, 630))

    def test_generate_gemini_cover_saves_1200x630_png(self) -> None:
        buf = BytesIO()
        Image.new("RGB", (640, 360), color=(30, 60, 120)).save(buf, format="PNG")
        b64_png = base64.b64encode(buf.getvalue()).decode("ascii")

        r_models = MagicMock(status_code=200, ok=True)
        r_models.json.return_value = {
            "models": [{"name": "models/gemini-3.1-flash-image", "supportedGenerationMethods": ["generateContent"]}]
        }
        r_img = MagicMock(status_code=200, ok=True)
        r_img.json.return_value = {
            "candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": b64_png}}]}}]
        }

        with tempfile.TemporaryDirectory() as tmp:
            out_png = Path(tmp) / "gemini_cover.png"
            with patch("automation.cover_image.requests.get", return_value=r_models), \
                 patch("automation.cover_image.requests.post", return_value=r_img):
                res = generate_gemini_cover("Orbital AI Clusters", "Technology", "test-key", out_png)
            self.assertEqual(res, out_png)
            with Image.open(out_png) as img:
                self.assertEqual(img.size, (1200, 630))

    def test_dry_run_pipeline_end_to_end(self) -> None:
        sample_topics = [
            TrendTopic(
                title="Indie Film Sweeps Streaming Charts",
                category="Movies",
                source="r/movies",
                summary="Audiences are praising the surprise streaming breakout.",
                reference_url="https://example.com/movie",
                youtube_video_id="irVNGjRFZGk",
                score=90.0,
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = Config(
                publish_mode="dry_run",
                posts_per_day=1,
                repo_root=tmp_path,
                github_raw_base="https://raw.githubusercontent.com/demo/theviralpage/main",
            )
            with patch("automation.run_daily.discover_topics", return_value=sample_topics), \
                 patch("automation.cover_image.fetch_youtube_thumbnail", return_value=None), \
                 patch("automation.cover_image.fetch_wikipedia_cover", return_value=None), \
                 patch("automation.cover_image.fetch_wikimedia_cover", return_value=None), \
                 patch("automation.cover_image.fetch_openverse_cover", return_value=None):
                count = run_daily(cfg)

            self.assertEqual(count, 1)
            self.assertTrue((tmp_path / "assets" / "default-og.png").exists())
            self.assertTrue((tmp_path / "assets" / "covers" / "indie-film-sweeps-streaming-charts.png").exists())
            preview_file = tmp_path / "data" / "previews" / "indie-film-sweeps-streaming-charts.html"
            self.assertTrue(preview_file.exists())
            html_text = preview_file.read_text(encoding="utf-8")
            self.assertIn("Indie Film Sweeps Streaming Charts", html_text)
            self.assertIn("Background Behind Indie Film Sweeps Streaming Charts", html_text)
            self.assertIn("https://www.youtube.com/embed/irVNGjRFZGk", html_text)


if __name__ == "__main__":
    unittest.main()
