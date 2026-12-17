"""Editorial cover image resolver: Pexels, YouTube thumbnails, Openverse CC0, and abstract fallback."""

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
    "Reddit": ((28, 25, 23), (249, 115, 22), (234, 179, 8)),
}

USER_AGENT = "TheViralPageBot/2.0 (+https://www.theviralpage.com)"


def slugify(text: str, max_len: int = 60) -> str:
    """Create a filesystem-safe URL slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:max_len].strip("-") or "viral-story"


def _fit_and_save_png(image_bytes: bytes, output_path: Path, size: tuple[int, int] = (1200, 630)) -> Path:
    """Decode raw image bytes, center-crop to 1200x630, and save as PNG."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(BytesIO(image_bytes)) as img:
        fitted = ImageOps.fit(img.convert("RGB"), size, method=Image.Resampling.LANCZOS)
        fitted.save(output_path, format="PNG", optimize=True)
    return output_path


def fetch_pexels_image(query: str, api_key: str, timeout: int = 12) -> Optional[str]:
    """Optionally fetch a landscape photo URL from Pexels."""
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

    # Layered geometric editorial accents (no headline text)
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
) -> tuple[str, bool]:
    """
    Resolve a visual cover image without repeating headline text.

    Returns `(external_url_if_any, local_file_written)`.
    """
    if pexels_api_key:
        try:
            pexels_url = fetch_pexels_image(title, pexels_api_key)
            if pexels_url:
                return pexels_url, False
        except Exception:
            pass

    if youtube_video_id:
        try:
            if fetch_youtube_thumbnail(youtube_video_id, output_path):
                return "", True
        except Exception:
            pass

    try:
        if fetch_openverse_cover(f"{title} {category}", output_path):
            return "", True
    except Exception:
        pass

    generate_cover_png(title, category, output_path)
    return "", True
