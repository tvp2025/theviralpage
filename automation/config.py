"""Configuration loader for The Viral Page daily automation."""

from dataclasses import dataclass, field
import os
from pathlib import Path


@dataclass(frozen=True)
class Config:
    """Runtime settings parsed from environment variables."""

    blog_url: str = "https://www.theviralpage.com"
    posts_per_day: int = 1
    trends_geo: str = "US"
    min_traffic_threshold: int = 0
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    pexels_api_key: str = ""
    publish_mode: str = "dry_run"  # blogger_api | mail | dry_run
    publish_as_draft: bool = False

    # Blogger Data API v3 credentials
    blogger_blog_id: str = ""
    blogger_client_id: str = ""
    blogger_client_secret: str = ""
    blogger_refresh_token: str = ""

    # Mail-to-Blogger SMTP credentials
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    blogger_mail_address: str = ""

    # Repo / asset paths
    repo_root: Path = field(default_factory=lambda: Path(__file__).resolve().parent.parent)
    github_raw_base: str = ""

    @property
    def history_file(self) -> Path:
        return self.repo_root / "data" / "published_history.json"

    @property
    def covers_dir(self) -> Path:
        return self.repo_root / "assets" / "covers"

    @classmethod
    def from_env(cls) -> "Config":
        """Build Config from environment variables with safe defaults."""
        repo_slug = os.getenv("GITHUB_REPOSITORY", "").strip()
        raw_base = os.getenv("GITHUB_RAW_BASE", "").strip()
        if not raw_base and repo_slug:
            branch = os.getenv("GITHUB_REF_NAME", "main").strip() or "main"
            raw_base = f"https://raw.githubusercontent.com/{repo_slug}/{branch}"

        return cls(
            blog_url=os.getenv("BLOG_URL", "https://www.theviralpage.com").rstrip("/"),
            posts_per_day=max(1, min(5, int(os.getenv("POSTS_PER_DAY", "1")))),
            trends_geo=os.getenv("TRENDS_GEO", "US").strip() or "US",
            min_traffic_threshold=max(0, int(os.getenv("MIN_TRAFFIC_THRESHOLD", "0") or "0")),
            llm_provider=os.getenv("LLM_PROVIDER", "gemini").strip().lower(),
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash",
            openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
            pexels_api_key=os.getenv("PEXELS_API_KEY", "").strip(),
            publish_mode=os.getenv("PUBLISH_MODE", "dry_run").strip().lower(),
            publish_as_draft=os.getenv("PUBLISH_AS_DRAFT", "false").strip().lower() == "true",
            blogger_blog_id=os.getenv("BLOGGER_BLOG_ID", "").strip(),
            blogger_client_id=os.getenv("BLOGGER_CLIENT_ID", "").strip(),
            blogger_client_secret=os.getenv("BLOGGER_CLIENT_SECRET", "").strip(),
            blogger_refresh_token=os.getenv("BLOGGER_REFRESH_TOKEN", "").strip(),
            smtp_host=os.getenv("SMTP_HOST", "smtp.gmail.com").strip(),
            smtp_port=int(os.getenv("SMTP_PORT", "587")),
            smtp_user=os.getenv("SMTP_USER", "").strip(),
            smtp_password=os.getenv("SMTP_PASSWORD", "").strip(),
            blogger_mail_address=os.getenv("BLOGGER_MAIL_ADDRESS", "").strip(),
            github_raw_base=raw_base.rstrip("/"),
        )
