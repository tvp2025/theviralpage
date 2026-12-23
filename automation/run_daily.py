"""Daily CLI entrypoint: discover trends -> generate cover & article -> publish to Blogger."""

import argparse
from dataclasses import replace
from datetime import datetime, timezone
import html
import json
from pathlib import Path
import sys

from automation.config import Config
from automation.cover_image import generate_cover_png, resolve_cover_image, slugify
from automation.generator import GeneratedArticle, generate_article
from automation.publisher import publish_article
from automation.trends import discover_topics, save_local_history


def prepare_daily_posts(config: Config) -> list[dict]:
    """Discover topics, generate cover images and articles, and return staged dicts."""
    default_og = config.repo_root / "assets" / "default-og.png"
    if not default_og.exists():
        generate_cover_png("Trending Stories, Culture & Entertainment", "Trends", default_og)

    topics = discover_topics(
        blog_url=config.blog_url,
        history_path=config.history_file,
        geo=config.trends_geo,
        limit=config.posts_per_day,
        min_traffic_threshold=config.min_traffic_threshold,
    )
    if not topics:
        print("No new policy-safe trending topics found today.")
        return []

    staged: list[dict] = []
    for topic in topics:
        slug = slugify(topic.title)
        article = generate_article(topic=topic, config=config, cover_image_url="")
        cover_path = config.covers_dir / f"{slug}.png"
        cover_url, wrote_local = resolve_cover_image(
            title=article.title,
            category=article.category,
            output_path=cover_path,
            pexels_api_key=config.pexels_api_key,
            youtube_video_id=topic.youtube_video_id,
            gemini_api_key=config.gemini_api_key,
            image_keywords=article.image_keywords,
        )
        if not cover_url and wrote_local and config.github_raw_base:
            cover_url = f"{config.github_raw_base}/assets/covers/{slug}.png"

        body_html = article.html_body
        if cover_url:
            hero_figure = (
                f'<figure class="post-hero-image">'
                f'<img src="{html.escape(cover_url)}" alt="{html.escape(article.title)}" loading="eager"/>'
                f"</figure>\n"
            )
            body_html = hero_figure + body_html

        staged.append(
            {
                "topic_title": topic.title,
                "reference_url": topic.reference_url,
                "source": topic.source,
                "article": {
                    "title": article.title,
                    "meta_description": article.meta_description,
                    "category": article.category,
                    "labels": article.labels,
                    "html_body": body_html,
                    "cover_image_url": cover_url,
                },
            }
        )
    return staged


def publish_staged_posts(staged: list[dict], config: Config) -> int:
    """Publish staged article dicts and record history."""
    if not staged:
        return 0

    published_entries: list[dict] = []
    for item in staged:
        art_data = item["article"]
        article = GeneratedArticle(**art_data)
        result = publish_article(article, config)
        print(f"[{result.mode}] Published: {result.title} -> {result.url}")

        published_entries.append(
            {
                "title": article.title,
                "topic_title": item["topic_title"],
                "reference_url": item.get("reference_url", ""),
                "category": article.category,
                "source": item["source"],
                "mode": result.mode,
                "url": result.url,
                "published_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    if config.publish_mode != "dry_run":
        save_local_history(config.history_file, published_entries)

    return len(published_entries)


def run_daily(config: Config) -> int:
    """Execute a full single-step daily publishing cycle."""
    staged = prepare_daily_posts(config)
    return publish_staged_posts(staged, config)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run The Viral Page daily content publisher.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Force dry-run mode (generates local HTML previews without publishing live).",
    )
    parser.add_argument("--posts", type=int, default=0, help="Override POSTS_PER_DAY.")
    parser.add_argument(
        "--stage-only",
        type=Path,
        default=None,
        help="Generate covers and articles and write staged JSON to this path without publishing.",
    )
    parser.add_argument(
        "--publish-staged",
        type=Path,
        default=None,
        help="Publish articles previously saved by --stage-only.",
    )
    args = parser.parse_args(argv)

    config = Config.from_env()
    if args.dry_run:
        config = replace(config, publish_mode="dry_run")
    if args.posts > 0:
        config = replace(config, posts_per_day=args.posts)

    if args.stage_only is not None:
        staged = prepare_daily_posts(config)
        args.stage_only.parent.mkdir(parents=True, exist_ok=True)
        args.stage_only.write_text(json.dumps(staged, indent=2), encoding="utf-8")
        print(f"Staged {len(staged)} post(s) to {args.stage_only}.")
        return 0

    if args.publish_staged is not None:
        staged = json.loads(args.publish_staged.read_text(encoding="utf-8"))
        count = publish_staged_posts(staged, config)
        print(f"Published {count} staged post(s).")
        return 0

    count = run_daily(config)
    print(f"Completed daily run: {count} post(s) processed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
