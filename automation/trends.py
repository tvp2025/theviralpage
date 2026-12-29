"""Daily trend discovery, deduplication, and AdSense-policy topic filtering."""

from dataclasses import dataclass
import html
import json
from pathlib import Path
import re
from typing import Iterable
import xml.etree.ElementTree as ET

import requests

USER_AGENT = "TheViralPageBot/2.0 (+https://www.theviralpage.com)"

# Keywords blocked to keep content strictly compliant with Google AdSense policies
BLOCKED_KEYWORDS = (
    "spyware",
    "stalkerware",
    "keylogger",
    "monitor calls",
    "monitor texts",
    "hack account",
    "crack password",
    "pirated",
    "torrent",
    "casino",
    "gambling",
    "sportsbook",
    "porn",
    "onlyfans leak",
    "nsfw",
    "suicide",
    "self-harm",
    "gore",
    "cryptocurrency scam",
)

OFF_NICHE_KEYWORDS = (
    "injury report",
    "starting xi",
    "lineup choices",
    "point spread",
    "betting odds",
    "how to watch",
    "bundesliga",
    "serie a",
    "la liga",
    "ligue 1",
    "fantasy premier league",
    "live alle",
    "punta su",
    "moneyline",
    "parlay",
    "against the spread",
    "premier league",
    "champions league",
    "boston celtics",
    "trail blazers",
    "washington wizards",
    "miami heat",
    "philadelphia eagles",
)

OFF_NICHE_REGEX = re.compile(
    r"\b(?:odds|prediction|predictions|nba|nfl|mlb|nhl|ncaa|cfb|cfp|epl|ufc)\b",
    re.IGNORECASE,
)

NON_ENGLISH_MARKERS = (
    " alle ",
    " gegen ",
    " partido ",
    " contre ",
    " nella ",
    " sulla ",
    " oggi ",
    " avec ",
    " pour ",
)

NICHE_BOOST_KEYWORDS = (
    "viral",
    "tiktok",
    "youtube",
    "reddit",
    "movie",
    "trailer",
    "netflix",
    "streaming",
    "ai",
    "apple",
    "iphone",
    "tech",
    "game",
    "gaming",
    "meme",
    "trend",
    "music",
    "celebrity",
    "box office",
    "social media",
    "internet",
)

REDDIT_SOURCES = (
    ("popculturechat", "Trends"),
    ("OutOfTheLoop", "Trends"),
    ("movies", "Movies"),
    ("gaming", "Gaming"),
    ("technology", "Technology"),
)

NEWS_RSS_SOURCES = (
    ("https://www.theverge.com/rss/index.xml", "The Verge", "Technology"),
    ("https://www.pcgamer.com/rss/", "PC Gamer", "Gaming"),
    ("https://variety.com/feed/", "Variety", "Movies"),
    ("https://deadline.com/feed/", "Deadline", "Movies"),
)

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "here", "heres",
    "how", "in", "into", "is", "it", "its", "more", "now", "of", "off", "on", "or",
    "over", "select", "than", "that", "the", "this", "to", "what", "why", "with", "you",
    "need", "know", "get", "new", "all",
}

DEALS_KEYWORDS = (
    "percent off", "% off", "price cut", "cuts", "slashes", "record-low", "record low",
    "discount", "deal", "sale", "settlement", "claim", "cheaper", "cheap", "save ",
)

GAMING_KEYWORDS = (
    "gta", "fortnite", "playstation", "xbox", "nintendo", "switch", "steam", "pc gamer",
    "indie game", "aaa game", "video game", "gaming", "esports", "rpg",
)


@dataclass(frozen=True)
class TrendTopic:
    """A candidate trending story discovered from public feeds."""

    title: str
    category: str
    source: str
    summary: str = ""
    reference_url: str = ""
    youtube_video_id: str = ""
    traffic_volume: int = 0
    score: float = 0.0

    @property
    def normalized_key(self) -> str:
        return normalize_topic_key(self.title)


def extract_youtube_id(url: str) -> str:
    """Extract a YouTube 11-char video ID from youtube.com or youtu.be URLs."""
    if not url:
        return ""
    match = re.search(
        r"(?:youtube\.com/(?:watch\?v=|embed/|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})",
        url,
    )
    return match.group(1) if match else ""


def parse_traffic_count(text: str) -> int:
    """Parse Google Trends traffic strings like '50,000+' into an integer."""
    digits = re.sub(r"[^0-9]", "", text or "")
    return int(digits) if digits else 0


def normalize_topic_key(text: str) -> str:
    """Normalize a headline into alphanumeric tokens for duplicate detection."""
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", text.lower())
    return " ".join(cleaned.split())


def _significant_tokens(text: str) -> set[str]:
    """Return meaningful non-stopword tokens for duplicate comparison."""
    tokens = set(normalize_topic_key(text).split())
    filtered = {t for t in tokens if t not in STOPWORDS and len(t) > 1}
    return filtered or tokens


def infer_topic_category(title: str, summary: str = "", default_category: str = "Trends") -> str:
    """Route deals/settlements and gaming stories into their dedicated categories."""
    combined = f"{title} {summary}".lower()
    if any(kw in combined for kw in DEALS_KEYWORDS):
        return "Deals"
    if any(kw in combined for kw in GAMING_KEYWORDS):
        return "Gaming"
    return default_category


def is_adsense_safe(text: str) -> bool:
    """Return False if the topic contains policy-risky keywords."""
    lowered = text.lower()
    return not any(bad in lowered for bad in BLOCKED_KEYWORDS)


def is_relevant_viral_topic(title: str, summary: str = "") -> bool:
    """Keep English viral culture, entertainment, tech, and community stories; skip routine sports/non-English items."""
    combined = f" {title} {summary} ".lower()
    if any(bad in combined for bad in OFF_NICHE_KEYWORDS):
        return False
    if OFF_NICHE_REGEX.search(combined):
        return False
    if any(marker in combined for marker in NON_ENGLISH_MARKERS):
        return False
    non_ascii = sum(1 for ch in title if ord(ch) > 127)
    if title and (non_ascii / len(title)) > 0.2:
        return False
    return True


def niche_relevance_boost(title: str, summary: str = "") -> float:
    """Boost viral-culture, tech, entertainment, and social-media stories in ranking."""
    combined = f"{title} {summary}".lower()
    matches = sum(1 for kw in NICHE_BOOST_KEYWORDS if kw in combined)
    return min(30.0, matches * 10.0)


def is_duplicate_topic(candidate: str, existing_titles: Iterable[str]) -> bool:
    """Check exact or high-overlap significant token similarity against existing posts."""
    cand_tokens = _significant_tokens(candidate)
    if not cand_tokens:
        return True
    for existing in existing_titles:
        existing_tokens = _significant_tokens(existing)
        if not existing_tokens:
            continue
        shared = cand_tokens & existing_tokens
        overlap = len(shared) / max(1, min(len(cand_tokens), len(existing_tokens)))
        if overlap >= 0.55 or (len(shared) >= 3 and overlap >= 0.5):
            return True
    return False


def _strip_html(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    return " ".join(html.unescape(text).split())


def fetch_google_trends(geo: str = "US", timeout: int = 15) -> list[TrendTopic]:
    """Fetch daily trending searches from Google Trends public RSS feed."""
    url = f"https://trends.google.com/trending/rss?geo={geo}"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    return parse_google_trends_rss(resp.text)


def parse_google_trends_rss(xml_text: str) -> list[TrendTopic]:
    """Parse Google Trends RSS XML into TrendTopic items."""
    root = ET.fromstring(xml_text)
    ns = {"ht": "https://trends.google.com/trending/rss"}
    topics: list[TrendTopic] = []
    for idx, item in enumerate(root.findall("./channel/item")):
        title = (item.findtext("title") or "").strip()
        if not title:
            continue
        traffic = (item.findtext("ht:approx_traffic", namespaces=ns) or "").strip()
        traffic_num = parse_traffic_count(traffic)
        news_title = (item.findtext("ht:news_item/ht:news_item_title", namespaces=ns) or "").strip()
        news_url = (item.findtext("ht:news_item/ht:news_item_url", namespaces=ns) or "").strip()
        summary = f"{news_title} ({traffic} searches)".strip() if news_title else f"Trending search ({traffic})"
        velocity_bonus = min(50.0, traffic_num / 2000.0)
        topics.append(
            TrendTopic(
                title=news_title or title,
                category="Trends",
                source="Google Trends",
                summary=summary,
                reference_url=news_url,
                traffic_volume=traffic_num,
                score=100.0 - idx + velocity_bonus,
            )
        )
    return topics


def fetch_reddit_trends(timeout: int = 15) -> list[TrendTopic]:
    """Fetch top daily posts from curated subreddits via public Atom RSS feeds."""
    topics: list[TrendTopic] = []
    for subreddit, category in REDDIT_SOURCES:
        rss_url = f"https://www.reddit.com/r/{subreddit}/top/.rss?t=day&limit=8"
        try:
            resp = requests.get(rss_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
            if resp.ok:
                topics.extend(parse_reddit_rss(resp.text, subreddit=subreddit, category=category))
                continue
        except Exception:
            pass

        json_url = f"https://www.reddit.com/r/{subreddit}/top.json?t=day&limit=8"
        try:
            resp = requests.get(json_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
            if resp.ok:
                topics.extend(parse_reddit_listing(resp.json(), subreddit=subreddit, category=category))
        except Exception:
            continue
    return topics


def parse_reddit_rss(xml_text: str, subreddit: str, category: str) -> list[TrendTopic]:
    """Parse Reddit Atom .rss XML into TrendTopic objects."""
    root = ET.fromstring(xml_text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    topics: list[TrendTopic] = []
    for idx, entry in enumerate(root.findall("atom:entry", ns)):
        title = (entry.findtext("atom:title", namespaces=ns) or "").strip()
        if not title:
            continue
        link_el = entry.find("atom:link", ns)
        ref_url = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
        raw_content = entry.findtext("atom:content", namespaces=ns) or ""
        yt_id = extract_youtube_id(raw_content)
        summary = _strip_html(raw_content)[:350] or f"Popular discussion on r/{subreddit}"
        topics.append(
            TrendTopic(
                title=title,
                category=category,
                source=f"r/{subreddit}",
                summary=summary,
                reference_url=ref_url,
                youtube_video_id=yt_id,
                score=82.0 - idx,
            )
        )
    return topics


def parse_reddit_listing(payload: dict, subreddit: str, category: str) -> list[TrendTopic]:
    """Parse Reddit listing JSON into TrendTopic objects."""
    topics: list[TrendTopic] = []
    children = payload.get("data", {}).get("children", [])
    for child in children:
        data = child.get("data", {})
        if data.get("over_18") or data.get("stickied"):
            continue
        title = (data.get("title") or "").strip()
        if not title:
            continue
        ups = float(data.get("ups", 0))
        permalink = data.get("permalink", "")
        ref_url = f"https://www.reddit.com{permalink}" if permalink else ""
        media_url = str(data.get("url_overridden_by_dest") or data.get("url") or "")
        yt_id = extract_youtube_id(media_url)
        selftext = (data.get("selftext") or "").strip()[:350]
        topics.append(
            TrendTopic(
                title=title,
                category=category,
                source=f"r/{subreddit}",
                summary=selftext or f"Popular discussion on r/{subreddit}",
                reference_url=ref_url,
                youtube_video_id=yt_id,
                score=min(95.0, ups / 100.0),
            )
        )
    return topics


def fetch_news_rss_trends(timeout: int = 15) -> list[TrendTopic]:
    """Fetch breaking stories from curated entertainment and technology RSS feeds."""
    topics: list[TrendTopic] = []
    for url, source, category in NEWS_RSS_SOURCES:
        try:
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
            if resp.ok:
                topics.extend(parse_news_rss(resp.text, source=source, category=category))
        except Exception:
            continue
    return topics


def parse_news_rss(xml_text: str, source: str, category: str) -> list[TrendTopic]:
    """Parse standard RSS 2.0 or Atom news XML into TrendTopic items."""
    root = ET.fromstring(xml_text)
    topics: list[TrendTopic] = []

    items = root.findall("./channel/item")
    if items:
        for idx, item in enumerate(items[:8]):
            title = (item.findtext("title") or "").strip()
            if not title:
                continue
            link = (item.findtext("link") or "").strip()
            desc = item.findtext("description") or ""
            yt_id = extract_youtube_id(desc) or extract_youtube_id(link)
            topics.append(
                TrendTopic(
                    title=title,
                    category=category,
                    source=source,
                    summary=_strip_html(desc)[:350],
                    reference_url=link,
                    youtube_video_id=yt_id,
                    score=86.0 - idx,
                )
            )
        return topics

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for idx, entry in enumerate(root.findall("atom:entry", ns)[:8]):
        title = (entry.findtext("atom:title", namespaces=ns) or "").strip()
        if not title:
            continue
        link_el = entry.find("atom:link", ns)
        link = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
        raw_summary = entry.findtext("atom:content", namespaces=ns) or entry.findtext("atom:summary", namespaces=ns) or ""
        yt_id = extract_youtube_id(raw_summary) or extract_youtube_id(link)
        topics.append(
            TrendTopic(
                title=title,
                category=category,
                source=source,
                summary=_strip_html(raw_summary)[:350],
                reference_url=link,
                youtube_video_id=yt_id,
                score=86.0 - idx,
            )
        )
    return topics


def fetch_existing_blog_titles(blog_url: str, timeout: int = 15) -> list[str]:
    """Read recent post titles from the live Blogger JSON feed to avoid repeats."""
    feed_url = f"{blog_url.rstrip('/')}/feeds/posts/default?alt=json&max-results=50"
    resp = requests.get(feed_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    entries = resp.json().get("feed", {}).get("entry", [])
    return [e.get("title", {}).get("$t", "").strip() for e in entries if e.get("title", {}).get("$t")]


def load_local_history(history_path: Path) -> list[str]:
    """Load previously published post and topic titles from local JSON history."""
    titles, _ = load_local_history_records(history_path)
    return titles


def load_local_history_records(history_path: Path) -> tuple[list[str], set[str]]:
    """Load previously published titles (`title` + `topic_title`) and `reference_url`s."""
    if not history_path.exists():
        return [], set()
    data = json.loads(history_path.read_text(encoding="utf-8"))
    titles: list[str] = []
    urls: set[str] = set()
    for item in data.get("posts", []):
        for key in ("title", "topic_title"):
            val = str(item.get(key, "")).strip()
            if val:
                titles.append(val)
        ref = str(item.get("reference_url", "")).strip().rstrip("/")
        if ref:
            urls.add(ref)
    return titles, urls


def save_local_history(history_path: Path, entries: list[dict]) -> None:
    """Persist published post metadata to history JSON."""
    history_path.parent.mkdir(parents=True, exist_ok=True)
    existing = {"posts": []}
    if history_path.exists():
        existing = json.loads(history_path.read_text(encoding="utf-8"))
    existing["posts"] = (entries + existing.get("posts", []))[:200]
    history_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")


def discover_topics(
    blog_url: str,
    history_path: Path,
    geo: str = "US",
    limit: int = 1,
    min_traffic_threshold: int = 0,
) -> list[TrendTopic]:
    """Gather, filter, deduplicate, and rank daily trend candidates."""
    candidates: list[TrendTopic] = []
    for fetcher in (lambda: fetch_google_trends(geo=geo), fetch_reddit_trends, fetch_news_rss_trends):
        try:
            candidates.extend(fetcher())
        except Exception:
            continue

    existing_titles, existing_urls = load_local_history_records(history_path)
    try:
        existing_titles.extend(fetch_existing_blog_titles(blog_url))
    except Exception:
        pass

    selected: list[TrendTopic] = []
    seen_titles = list(existing_titles)
    seen_urls = set(existing_urls)
    ranked = sorted(
        candidates,
        key=lambda t: t.score + niche_relevance_boost(t.title, t.summary),
        reverse=True,
    )
    for topic in ranked:
        if min_traffic_threshold > 0 and topic.source == "Google Trends" and topic.traffic_volume < min_traffic_threshold:
            continue
        if not is_adsense_safe(f"{topic.title} {topic.summary}"):
            continue
        if not is_relevant_viral_topic(topic.title, topic.summary):
            continue
        norm_ref = topic.reference_url.strip().rstrip("/")
        if norm_ref and norm_ref in seen_urls:
            continue
        if is_duplicate_topic(topic.title, seen_titles):
            continue
        routed_category = infer_topic_category(topic.title, topic.summary, default_category=topic.category)
        if routed_category != topic.category:
            topic = TrendTopic(
                title=topic.title,
                category=routed_category,
                source=topic.source,
                summary=topic.summary,
                reference_url=topic.reference_url,
                youtube_video_id=topic.youtube_video_id,
                traffic_volume=topic.traffic_volume,
                score=topic.score,
            )
        selected.append(topic)
        seen_titles.append(topic.title)
        if norm_ref:
            seen_urls.add(norm_ref)
        if len(selected) >= limit:
            break

    return selected
