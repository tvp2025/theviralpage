"""Featured cover image generator and optional Pexels photo fetcher."""

from pathlib import Path
import re
import textwrap
from typing import Optional

from PIL import Image, ImageDraw, ImageFont
import requests

CATEGORY_PALETTES = {
    "Trends": ((15, 23, 42), (239, 68, 68)),
    "Movies": ((30, 27, 75), (217, 70, 239)),
    "Technology": ((15, 23, 42), (37, 99, 235)),
    "Reddit": ((28, 25, 23), (249, 115, 22)),
}


def slugify(text: str, max_len: int = 60) -> str:
    """Create a filesystem-safe URL slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:max_len].strip("-") or "viral-story"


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


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def generate_cover_png(title: str, category: str, output_path: Path) -> Path:
    """Render a crisp 1200x630 editorial social/thumbnail card as a PNG."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 1200, 630
    start_rgb, end_rgb = CATEGORY_PALETTES.get(category, CATEGORY_PALETTES["Trends"])

    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)

    # Vertical gradient backdrop
    for y in range(height):
        ratio = y / max(1, height - 1)
        r = int(start_rgb[0] * (1 - ratio) + end_rgb[0] * ratio * 0.45)
        g = int(start_rgb[1] * (1 - ratio) + end_rgb[1] * ratio * 0.45)
        b = int(start_rgb[2] * (1 - ratio) + end_rgb[2] * ratio * 0.45)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Subtle accent bar on left
    draw.rectangle([(64, 72), (76, 558)], fill=end_rgb)

    badge_font = _load_font(24, bold=True)
    title_font = _load_font(54, bold=True)
    brand_font = _load_font(26, bold=True)

    # Category pill
    badge_text = category.upper()
    draw.rounded_rectangle([(104, 80), (104 + len(badge_text) * 18 + 36, 128)], radius=24, fill=end_rgb)
    draw.text((122, 90), badge_text, font=badge_font, fill=(255, 255, 255))

    # Wrapped headline
    wrapped = textwrap.wrap(title, width=28)[:4]
    y_cursor = 170
    for line in wrapped:
        draw.text((104, y_cursor), line, font=title_font, fill=(255, 255, 255))
        y_cursor += 72

    # Footer brand mark
    draw.text((104, 520), "THE VIRAL PAGE  •  TRENDING BRIEFING", font=brand_font, fill=(226, 232, 240))

    image.save(output_path, format="PNG", optimize=True)
    return output_path
