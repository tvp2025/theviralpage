"""Editorial cover image resolver: YouTube thumbnails, Gemini Image API, Wikimedia Commons, Openverse, and abstract fallback."""

import base64
from io import BytesIO
from pathlib import Path
import re
from typing import Optional

from PIL import Image, ImageDraw, ImageOps
import requests

CATEGORY_PALETTES = {
    "Trends": ((15, 23, 42), (239, 68, 68), (249, 115, 22)),
    "Movies": ((30, 27, 75), (217, 70, 239), (99, 102, 241)),
    "Technology": ((15, 23, 42), (37, 99, 235), (6, 182, 212)),
    "Gaming": ((17, 24, 39), (16, 185, 129), (139, 92, 246)),
    "Deals": ((15, 23, 42), (245, 158, 11), (239, 68, 68)),
    "Reddit": ((28, 25, 23), (249, 115, 22), (234, 179, 8)),
}

CATEGORY_FALLBACK_QUERIES = {
    "Trends": ("social media smartphone", "concert crowd"),
    "Movies": ("movie theater", "film production"),
    "Technology": ("smartphone technology", "computer circuit"),
    "Gaming": ("video game controller", "gaming setup"),
    "Deals": ("laptop shopping desk", "smartphone laptop"),
    "Reddit": ("laptop keyboard coffee", "community discussion"),
}

NON_PHOTO_URL_TOKENS = (
    "logo",
    "wordmark",
    "icon",
    "crest",
    "seal",
    "coat_of_arms",
    "flag",
    "uniform",
    "jersey_template",
    "diagram",
    "map",
    ".svg",
)

USER_AGENT = "TheViralPageBot/2.0 (+https://www.theviralpage.com)"


def _is_photo_candidate_url(url: str) -> bool:
    """Reject logos, icons, flags, uniforms, diagrams, and vector SVGs."""
    lowered = (url or "").lower()
    return bool(lowered) and not any(tok in lowered for tok in NON_PHOTO_URL_TOKENS)


def slugify(text: str, max_len: int = 60) -> str:
    """Create a filesystem-safe URL slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:max_len].strip("-") or "viral-story"


def _fit_and_save_png(
    image_bytes: bytes,
    output_path: Path,
    size: tuple[int, int] = (1200, 630),
    centering: tuple[float, float] = (0.5, 0.25),
) -> Path:
    """Decode raw image bytes, crop to 1200x630 (upper-biased for portraits), and save as PNG."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(BytesIO(image_bytes)) as img:
        fitted = ImageOps.fit(img.convert("RGB"), size, method=Image.Resampling.LANCZOS, centering=centering)
        fitted.save(output_path, format="PNG", optimize=True)
    return output_path


def _discover_gemini_image_models(api_key: str, timeout: int = 15) -> list[str]:
    """Discover active Gemini image-generation models supporting generateContent."""
    resp = requests.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": api_key},
        timeout=timeout,
    )
    resp.raise_for_status()
    found: list[str] = []
    for item in resp.json().get("models", []):
        name = str(item.get("name", "")).removeprefix("models/")
        methods = item.get("supportedGenerationMethods", [])
        if "generateContent" in methods and "image" in name.lower() and "gemini" in name.lower():
            found.append(name)
    return sorted(found, reverse=True)


def generate_gemini_cover(
    title: str,
    category: str,
    api_key: str,
    output_path: Path,
    timeout: int = 60,
) -> Optional[Path]:
    """Generate a bespoke 16:9 zero-text editorial cover using Gemini Image Generation."""
    if not api_key:
        return None

    prompt = (
        f"Create a clean 16:9 widescreen editorial magazine photograph or cinematic illustration "
        f"representing the {category} story: {title}. "
        "CRITICAL: Do NOT include any text, words, letters, titles, logos, or watermarks anywhere in the image."
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["TEXT", "IMAGE"],
            "imageConfig": {"aspectRatio": "16:9", "imageSize": "1K"},
        },
    }
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    candidates = ["gemini-3.1-flash-image", "gemini-3-pro-image", "gemini-2.5-flash-image"]
    try:
        for m in _discover_gemini_image_models(api_key):
            if m not in candidates:
                candidates.insert(0, m)
    except Exception:
        pass

    for model_name in candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        except Exception:
            continue
        if resp.status_code == 404:
            continue
        if not resp.ok:
            continue
        for cand in resp.json().get("candidates", []):
            for part in cand.get("content", {}).get("parts", []):
                inline = part.get("inlineData") or part.get("inline_data") or {}
                b64 = inline.get("data")
                if b64:
                    return _fit_and_save_png(base64.b64decode(b64), output_path)
    return None


def fetch_pexels_image(query: str, api_key: str, timeout: int = 12) -> Optional[str]:
    """Optionally fetch a landscape photo URL from Pexels if an existing key is configured."""
    if not api_key:
        return None
    resp = requests.get(
        "https://api.pexels.com/v1/search",
        headers={"Authorization": api_key},
        params={"query": query, "per_page": 3, "orientation": "landscape"},
        timeout=timeout,
    )
    resp.raise_for_status()
    photos = resp.json().get("photos", [])
    if not photos:
        return None
    return photos[0].get("src", {}).get("large")


def fetch_wikipedia_cover(query: str, output_path: Path, timeout: int = 12) -> Optional[Path]:
    """Fetch a high-res lead photograph via Wikipedia's PageImages API (free, no API key)."""
    clean_query = " ".join(re.findall(r"[A-Za-z0-9'-]+", query)[:5])
    if not clean_query:
        return None
    resp = requests.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrsearch": clean_query,
            "gsrlimit": 4,
            "prop": "pageimages",
            "pithumbsize": 1200,
            "format": "json",
        },
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    for page in (resp.json().get("query") or {}).get("pages", {}).values():
        thumb = page.get("thumbnail") or {}
        img_url = thumb.get("source")
        width = thumb.get("width") or 0
        height = thumb.get("height") or 0
        if not _is_photo_candidate_url(img_url) or width < 500 or (height and (width / height) < 0.85):
            continue
        img_resp = requests.get(img_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        if img_resp.ok and len(img_resp.content) > 5000:
            try:
                return _fit_and_save_png(img_resp.content, output_path)
            except Exception:
                continue
    return None


def fetch_wikimedia_cover(query: str, output_path: Path, timeout: int = 12) -> Optional[Path]:
    """Fetch a landscape photograph from Wikimedia Commons (free, no API key required)."""
    words = re.findall(r"[A-Za-z0-9]+", query)
    clean_query = " ".join(words[:4])
    if not clean_query:
        return None
    resp = requests.get(
        "https://commons.wikimedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrsearch": clean_query,
            "gsrnamespace": 6,
            "gsrlimit": 6,
            "prop": "imageinfo",
            "iiprop": "url|mime|size",
            "iiurlwidth": 1200,
            "format": "json",
        },
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    pages = (resp.json().get("query") or {}).get("pages", {}).values()
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        mime = str(info.get("mime", ""))
        width = info.get("width") or 0
        height = info.get("height") or 0
        if mime not in ("image/jpeg", "image/png", "image/webp"):
            continue
        if width < 600 or (height and (width / height) < 0.85):
            continue
        img_url = info.get("thumburl") or info.get("url")
        if not _is_photo_candidate_url(img_url):
            continue
        img_resp = requests.get(img_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        if img_resp.ok and len(img_resp.content) > 5000:
            try:
                return _fit_and_save_png(img_resp.content, output_path)
            except Exception:
                continue
    return None


def fetch_openverse_cover(query: str, output_path: Path, timeout: int = 12) -> Optional[Path]:
    """Fetch a CC0 / public-domain landscape photo from Openverse and save as 1200x630 PNG."""
    clean_query = " ".join(re.findall(r"[A-Za-z0-9]+", query)[:5])
    if not clean_query:
        return None
    resp = requests.get(
        "https://api.openverse.org/v1/images/",
        params={"q": clean_query, "license_type": "commercial", "page_size": 5},
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    for item in resp.json().get("results", []):
        img_url = item.get("url")
        width = item.get("width") or 0
        height = item.get("height") or 0
        if not img_url or (width and height and width < height):
            continue
        img_resp = requests.get(img_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        if img_resp.ok and len(img_resp.content) > 5000:
            try:
                return _fit_and_save_png(img_resp.content, output_path)
            except Exception:
                continue
    return None


def fetch_youtube_thumbnail(video_id: str, output_path: Path, timeout: int = 12) -> Optional[Path]:
    """Download a high-res YouTube thumbnail for stories with an embedded video."""
    if not video_id:
        return None
    for variant in ("maxresdefault", "sddefault", "hqdefault"):
        url = f"https://i.ytimg.com/vi/{video_id}/{variant}.jpg"
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        if resp.ok and len(resp.content) > 5000:
            try:
                return _fit_and_save_png(resp.content, output_path)
            except Exception:
                continue
    return None


def generate_cover_png(title: str, category: str, output_path: Path) -> Path:
    """Generate a clean 1200x630 abstract geometric editorial cover (without repeated text)."""
    del title  # Avoid duplicating article headline text inside the cover graphic.
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 1200, 630
    base_rgb, accent_a, accent_b = CATEGORY_PALETTES.get(category, CATEGORY_PALETTES["Trends"])

    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)

    for y in range(height):
        ratio = y / max(1, height - 1)
        r = int(base_rgb[0] * (1 - ratio) + accent_a[0] * ratio * 0.45)
        g = int(base_rgb[1] * (1 - ratio) + accent_a[1] * ratio * 0.45)
        b = int(base_rgb[2] * (1 - ratio) + accent_a[2] * ratio * 0.45)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    draw.ellipse([(680, -140), (1320, 500)], outline=accent_a, width=4)
    draw.ellipse([(760, -60), (1240, 420)], outline=accent_b, width=3)
    draw.rounded_rectangle([(90, 120), (470, 510)], radius=32, outline=accent_b, width=3)
    draw.rounded_rectangle([(150, 180), (530, 570)], radius=32, fill=accent_a)
    draw.ellipse([(270, 290), (410, 430)], fill=accent_b)

    image.save(output_path, format="PNG", optimize=True)
    return output_path


def resolve_cover_image(
    title: str,
    category: str,
    output_path: Path,
    pexels_api_key: str = "",
    youtube_video_id: str = "",
    gemini_api_key: str = "",
    image_keywords: Optional[list[str]] = None,
) -> tuple[str, bool]:
    """
    Resolve a visual cover image without requiring Pexels or repeating headline text.

    Order: YouTube thumbnail -> Gemini Image API -> Wikipedia/Wikimedia keywords -> Openverse -> category photo -> geometric fallback.
    Returns `(external_url_if_any, local_file_written)`.
    """
    if youtube_video_id:
        try:
            if fetch_youtube_thumbnail(youtube_video_id, output_path):
                return "", True
        except Exception:
            pass

    if gemini_api_key:
        try:
            if generate_gemini_cover(title, category, gemini_api_key, output_path):
                return "", True
        except Exception:
            pass

    if pexels_api_key:
        try:
            pexels_url = fetch_pexels_image(title, pexels_api_key)
            if pexels_url:
                return pexels_url, False
        except Exception:
            pass

    search_queries = [q for q in (image_keywords or []) if q] + [title]
    for q in search_queries:
        for fetcher in (
            lambda q=q: fetch_wikipedia_cover(q, output_path),
            lambda q=q: fetch_wikimedia_cover(q, output_path),
        ):
            try:
                if fetcher():
                    return "", True
            except Exception:
                continue

    try:
        if fetch_openverse_cover(f"{title} {category}", output_path):
            return "", True
    except Exception:
        pass

    for fallback_q in CATEGORY_FALLBACK_QUERIES.get(category, CATEGORY_FALLBACK_QUERIES["Trends"]):
        try:
            if fetch_wikimedia_cover(fallback_q, output_path):
                return "", True
        except Exception:
            continue

    generate_cover_png(title, category, output_path)
    return "", True
