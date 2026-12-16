"""Publish generated articles to Blogger via Data API v3, Mail-to-Blogger, or Dry Run."""

from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
import smtplib

import requests

from automation.config import Config
from automation.cover_image import slugify
from automation.generator import GeneratedArticle


@dataclass(frozen=True)
class PublishResult:
    """Result returned by a Blogger publishing backend."""

    mode: str
    title: str
    url: str = ""
    post_id: str = ""
    draft: bool = False


def get_blogger_access_token(config: Config, timeout: int = 20) -> str:
    """Exchange a Google OAuth2 refresh token for a fresh Blogger access token."""
    if not (config.blogger_client_id and config.blogger_client_secret and config.blogger_refresh_token):
        raise ValueError(
            "Missing Blogger OAuth credentials (BLOGGER_CLIENT_ID, BLOGGER_CLIENT_SECRET, BLOGGER_REFRESH_TOKEN)."
        )
    resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": config.blogger_client_id,
            "client_secret": config.blogger_client_secret,
            "refresh_token": config.blogger_refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def publish_via_blogger_api(
    article: GeneratedArticle,
    config: Config,
    timeout: int = 30,
) -> PublishResult:
    """Create a post on Blogger using Blogger Data API v3."""
    if not config.blogger_blog_id:
        raise ValueError("Missing BLOGGER_BLOG_ID for blogger_api publish mode.")

    access_token = get_blogger_access_token(config, timeout=timeout)
    endpoint = f"https://www.googleapis.com/blogger/v3/blogs/{config.blogger_blog_id}/posts/"
    params = {"isDraft": "true"} if config.publish_as_draft else {}
    payload = {
        "kind": "blogger#post",
        "title": article.title,
        "content": article.html_body,
        "labels": article.labels,
    }
    resp = requests.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        params=params,
        json=payload,
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    return PublishResult(
        mode="blogger_api",
        title=data.get("title", article.title),
        url=data.get("url", ""),
        post_id=str(data.get("id", "")),
        draft=config.publish_as_draft,
    )


def publish_via_mail(article: GeneratedArticle, config: Config) -> PublishResult:
    """Publish a post using Blogger's built-in Mail-to-Blogger secret email."""
    if not (config.smtp_user and config.smtp_password and config.blogger_mail_address):
        raise ValueError("Missing SMTP_USER, SMTP_PASSWORD, or BLOGGER_MAIL_ADDRESS for mail publish mode.")

    msg = EmailMessage()
    msg["Subject"] = article.title
    msg["From"] = config.smtp_user
    msg["To"] = config.blogger_mail_address
    msg.set_content("View this HTML story on The Viral Page.")
    msg.add_alternative(article.html_body, subtype="html")

    with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=30) as server:
        server.starttls()
        server.login(config.smtp_user, config.smtp_password)
        server.send_message(msg)

    return PublishResult(
        mode="mail",
        title=article.title,
        url=config.blog_url,
        draft=False,
    )


def publish_dry_run(article: GeneratedArticle, output_dir: Path) -> PublishResult:
    """Save generated HTML preview locally without touching live Blogger."""
    output_dir.mkdir(parents=True, exist_ok=True)
    slug = slugify(article.title)
    out_file = output_dir / f"{slug}.html"
    preview = (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{article.title}</title></head>"
        f"<body><h1>{article.title}</h1><p><em>Labels: {', '.join(article.labels)}</em></p>"
        f"{article.html_body}</body></html>"
    )
    out_file.write_text(preview, encoding="utf-8")
    return PublishResult(mode="dry_run", title=article.title, url=str(out_file), draft=True)


def publish_article(article: GeneratedArticle, config: Config) -> PublishResult:
    """Dispatch publishing based on config.publish_mode."""
    if config.publish_mode == "blogger_api":
        return publish_via_blogger_api(article, config)
    if config.publish_mode == "mail":
        return publish_via_mail(article, config)
    return publish_dry_run(article, config.repo_root / "data" / "previews")
