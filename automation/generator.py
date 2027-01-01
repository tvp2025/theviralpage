"""Policy-safe viral article generator and HTML sanitizer."""

from dataclasses import dataclass
import html
import json
import re
import time
from typing import Optional

import requests

from automation.config import Config
from automation.trends import TrendTopic

SYSTEM_PROMPT = """You are the senior digital culture editor for The Viral Page (theviralpage.com).
Write an in-depth, original, AdSense-policy-compliant editorial feature explaining a current trending topic with real analytical value.

Rules:
1. Return ONLY valid JSON with keys: "title", "meta_description", "category", "labels", "image_keywords", "html_body".
2. "title" should be 50-65 characters with the primary search keyword near the front; never use double quotes (use single quotes if needed).
3. "meta_description" must be 135-155 characters, summarizing the core answer/angle with the primary keyword for high search click-through rate.
4. "category" must be one of: "Trends", "Movies", "Technology", "Gaming", "Deals".
5. "labels" must be an array of 1-2 specific topic labels matching the story (e.g. ["Gaming", "Trends"] or ["Deals", "Technology"]). Do NOT include generic labels like "Article".
6. "image_keywords" must be an array of 2 short 2-3 word photo search phrases (e.g. ["Leanne Morgan", "college football stadium"]) suitable for Wikimedia/Wikipedia photography.
7. "html_body" must be clean semantic HTML using ONLY: <p>, <h2>, <h3>, <ul>, <ol>, <li>, <strong>, <em>, <blockquote>, <a>.
8. Structure "html_body" as a comprehensive 850-1,200 word deep dive with 4-5 UNIQUE, story-specific <h2> headings (NEVER reuse generic boilerplate headings like "Why It's Going Viral", "Key Context & Takeaways", or "What People Are Saying"):
   - Strong opening narrative hooking the reader with concrete facts, dates, or numbers
   - Specific background & timeline explaining how the story developed
   - Cultural, industry, or consumer impact analysis with concrete examples or comparisons (including a <ul> or <ol> breakdown)
   - A search-intent FAQ <h2> section with 2-3 <h3> questions directly answering what readers search on Google (e.g., where to watch/buy, release timing, pricing, or key facts)
   - Thoughtful closing paragraph inviting reader perspectives in the comments
9. Include 1-2 natural contextual links in the prose: use relevant provided theviralpage.com article URLs when they fit naturally, plus a topic hub link (e.g. <a href="https://www.theviralpage.com/search/label/Trends">latest viral trends</a>, <a href="https://www.theviralpage.com/search/label/Movies">movie and entertainment updates</a>, <a href="https://www.theviralpage.com/search/label/Technology">trending tech stories</a>, <a href="https://www.theviralpage.com/search/label/Gaming">gaming news</a>, or <a href="https://www.theviralpage.com/search/label/Deals">top tech deals and alerts</a>).
10. Keep tone authoritative, lively, and advertiser-safe. NEVER include raw citation artifacts, "+1" source tokens, "?utm_source=chatgpt.com", markdown backticks, or <h1> tags.
"""

# Patterns stripped if an LLM ever leaks citation artifacts or unsafe tags
ARTIFACT_PATTERNS = (
    re.compile(r"\?utm_source=chatgpt\.com", re.IGNORECASE),
    re.compile(r"\b[A-Za-z0-9 ]+\+\d+(?:[A-Za-z0-9 ]+\+\d+)*"),
    re.compile(r"```(?:html|json)?", re.IGNORECASE),
    re.compile(r"```"),
)


@dataclass(frozen=True)
class GeneratedArticle:
    """Structured article ready for publishing to Blogger."""

    title: str
    meta_description: str
    category: str
    labels: list[str]
    html_body: str
    cover_image_url: str = ""
    image_keywords: list[str] = ()  # type: ignore[assignment]


def build_hero_figure_html(cover_image_url: str, title: str) -> str:
    """Build an escaped, Core-Web-Vitals-friendly hero image figure block."""
    escaped_url = html.escape(cover_image_url, quote=True)
    escaped_alt = html.escape(title, quote=True)
    return (
        f'<figure class="post-hero-image">'
        f'<img src="{escaped_url}" alt="{escaped_alt}" width="1200" height="630" '
        f'loading="eager" fetchpriority="high"/>'
        f"</figure>\n"
    )


def _derive_meta_description(raw_desc: str, body_html: str, fallback_title: str) -> str:
    """Return a clean 140-158 char search description from LLM output or body text."""
    candidate = re.sub(r"\s+", " ", raw_desc).strip()
    if not candidate:
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body_html)).strip()
        candidate = html.unescape(plain) or fallback_title
    if len(candidate) <= 158:
        return candidate
    clipped = candidate[:155].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{clipped}..."


def pick_related_posts(
    category: str,
    title: str,
    related_posts: Optional[list[dict]],
    max_items: int = 2,
) -> list[dict]:
    """Select up to `max_items` related blog posts prioritizing matching category."""
    if not related_posts:
        return []
    norm_title = title.strip().lower()
    norm_cat = category.strip().lower()
    candidates = [
        item
        for item in related_posts
        if item.get("url")
        and item.get("title")
        and item["title"].strip().lower() != norm_title
    ]
    candidates.sort(
        key=lambda item: 1 if str(item.get("category", "")).strip().lower() == norm_cat else 0,
        reverse=True,
    )
    return candidates[:max_items]


def inject_related_links(body_html: str, related_items: list[dict]) -> str:
    """Ensure the article links to existing site posts for stronger internal SEO."""
    if not related_items:
        return body_html
    if re.search(r"https?://(?:www\.)?theviralpage\.com/\d{4}/", body_html, re.IGNORECASE):
        return body_html
    anchors = [
        f'<a href="{html.escape(item["url"], quote=True)}">{html.escape(item["title"])}</a>'
        for item in related_items
    ]
    block = f'<p><strong>Related on The Viral Page:</strong> {" &bull; ".join(anchors)}</p>'
    faq_match = re.search(r"<h2>[^<]*(?:FAQ|Frequently Asked)[^<]*</h2>", body_html, re.IGNORECASE)
    if faq_match:
        idx = faq_match.start()
        return body_html[:idx] + block + "\n" + body_html[idx:]
    return body_html + "\n" + block


def sanitize_html_body(raw_html: str) -> str:
    """Remove scripts, h1s, markdown fences, and accidental AI citation artifacts."""
    cleaned = raw_html.strip()
    for pattern in ARTIFACT_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    cleaned = re.sub(r"<script\b[^>]*>.*?</script>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<style\b[^>]*>.*?</style>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<(/?)h1\b", r"<\1h2", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _extract_json_object(raw_text: str) -> dict:
    """Extract a JSON payload even if wrapped in prose or fences."""
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("LLM response did not contain a JSON object.")
    return json.loads(cleaned[start : end + 1])


def _discover_gemini_model(api_key: str, timeout: int = 15) -> str:
    """Query Gemini ListModels to find an active flash model supporting generateContent."""
    resp = requests.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"X-goog-api-key": api_key},
        timeout=timeout,
    )
    resp.raise_for_status()
    candidates: list[str] = []
    for item in resp.json().get("models", []):
        name = str(item.get("name", "")).removeprefix("models/")
        methods = item.get("supportedGenerationMethods", [])
        if "generateContent" not in methods or "gemini" not in name.lower():
            continue
        if any(skip in name.lower() for skip in ("tts", "image", "audio", "embedding", "robotics", "computer")):
            continue
        candidates.append(name)

    flash_models = sorted([m for m in candidates if "flash" in m.lower()], reverse=True)
    if flash_models:
        return flash_models[0]
    if candidates:
        return sorted(candidates, reverse=True)[0]
    raise ValueError("No active Gemini generateContent model found for this API key.")


RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def _post_gemini_generate(
    model_name: str,
    headers: dict,
    payload: dict,
    timeout: int,
) -> tuple[Optional[str], Optional[requests.Response], Optional[Exception]]:
    """Attempt one Gemini generateContent call, returning `(text, response, exception)`."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
        return None, None, exc

    if resp.status_code == 404 or resp.status_code in RETRYABLE_STATUS_CODES:
        return None, resp, None
    resp.raise_for_status()
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"], resp, None


def _call_gemini(prompt: str, config: Config, timeout: int = 120) -> str:
    headers = {
        "Content-Type": "application/json",
        "X-goog-api-key": config.gemini_api_key,
    }
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.7,
            "responseMimeType": "application/json",
        },
    }

    models_to_try = [config.gemini_model]
    for fallback in ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"):
        if fallback not in models_to_try:
            models_to_try.append(fallback)

    last_resp: Optional[requests.Response] = None
    last_exc: Optional[Exception] = None
    saw_transient = False

    for attempt in range(2):
        for model_name in models_to_try:
            text, resp, exc = _post_gemini_generate(model_name, headers, payload, timeout)
            if text is not None:
                return text
            if exc is not None:
                last_exc = exc
                saw_transient = True
            elif resp is not None:
                last_resp = resp
                if resp.status_code in RETRYABLE_STATUS_CODES:
                    saw_transient = True

        # Try dynamic model discovery on first pass if defaults returned 404 or timed out
        if attempt == 0:
            try:
                discovered = _discover_gemini_model(config.gemini_api_key, timeout=20)
                if discovered:
                    text, resp, exc = _post_gemini_generate(discovered, headers, payload, timeout)
                    if text is not None:
                        return text
                    if exc is not None:
                        last_exc = exc
                        saw_transient = True
                    elif resp is not None:
                        last_resp = resp
                        if resp.status_code in RETRYABLE_STATUS_CODES:
                            saw_transient = True
            except Exception:
                pass

        if not saw_transient:
            break
        if attempt == 0:
            time.sleep(5)

    if last_resp is not None:
        last_resp.raise_for_status()
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("Gemini generation failed without a response.")


def _call_openai(prompt: str, config: Config, timeout: int = 45) -> str:
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {config.openai_api_key}"},
        json={
            "model": config.openai_model,
            "temperature": 0.7,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def build_template_fallback(topic: TrendTopic) -> dict:
    """Deterministic fallback article when no LLM key is configured (useful for dry-runs)."""
    safe_title = html.escape(topic.title)
    safe_summary = html.escape(topic.summary or "Readers across social platforms are discussing this story today.")
    safe_source = html.escape(topic.source)
    ref_link = (
        f'<p>Source context: <a href="{html.escape(topic.reference_url)}" rel="noopener noreferrer" target="_blank">{safe_source}</a></p>'
        if topic.reference_url
        else ""
    )
    body = (
        f"<p><strong>{safe_title}</strong> has sparked widespread conversation today across entertainment and tech communities.</p>"
        f"<h2>Background Behind {safe_title}</h2>"
        f"<p>{safe_summary}</p>"
        f"<h2>Key Details &amp; Broader Context</h2>"
        f"<ul>"
        f"<li><strong>Category:</strong> {html.escape(topic.category)}</li>"
        f"<li><strong>Primary Source:</strong> {safe_source}</li>"
        f"<li><strong>Reader Impact:</strong> Context on what this development means for everyday fans and digital culture.</li>"
        f"</ul>"
        f"{ref_link}"
        f"<h2>Frequently Asked Questions</h2>"
        f"<h3>What makes {safe_title} stand out right now?</h3>"
        f"<p>Audience interest surged rapidly following new coverage from {safe_source}, driving wider discussion across search and social platforms.</p>"
        f"<p>What is your take on this story? Share your thoughts in the comments below.</p>"
    )
    return {
        "title": topic.title,
        "meta_description": f"Why {topic.title} is trending today and what you need to know.",
        "category": topic.category,
        "labels": [topic.category],
        "image_keywords": [topic.title, topic.category],
        "html_body": body,
    }


def generate_article(
    topic: TrendTopic,
    config: Config,
    cover_image_url: str = "",
    related_posts: Optional[list[dict]] = None,
) -> GeneratedArticle:
    """Generate and sanitize a full HTML article for the given TrendTopic."""
    candidate_links = pick_related_posts(topic.category, topic.title, related_posts, max_items=4)
    related_prompt_lines = "\n".join(
        f'- [{item.get("category", "Trends")}] {item["title"]}: {item["url"]}'
        for item in candidate_links
    )
    related_section = (
        f"\nRelevant existing articles on theviralpage.com you can link naturally in prose:\n{related_prompt_lines}\n"
        if related_prompt_lines
        else ""
    )
    user_prompt = (
        f"Trending Topic: {topic.title}\n"
        f"Suggested Category: {topic.category}\n"
        f"Source: {topic.source}\n"
        f"Context Snippet: {topic.summary}\n"
        f"Reference URL: {topic.reference_url}\n"
        f"{related_section}"
        "Write an original, engaging explainer article following all system rules."
    )

    raw_data: Optional[dict] = None
    if config.llm_provider == "gemini" and config.gemini_api_key:
        raw_data = _extract_json_object(_call_gemini(user_prompt, config))
    elif config.llm_provider == "openai" and config.openai_api_key:
        raw_data = _extract_json_object(_call_openai(user_prompt, config))
    elif config.gemini_api_key:
        raw_data = _extract_json_object(_call_gemini(user_prompt, config))
    elif config.openai_api_key:
        raw_data = _extract_json_object(_call_openai(user_prompt, config))
    else:
        raw_data = build_template_fallback(topic)

    title = str(raw_data.get("title") or topic.title).strip()
    category = str(raw_data.get("category") or topic.category).strip()
    labels = [
        str(lbl).strip()
        for lbl in raw_data.get("labels", [category])
        if str(lbl).strip() and str(lbl).strip().lower() != "article"
    ]
    if category not in labels:
        labels.insert(0, category)

    body_html = sanitize_html_body(str(raw_data.get("html_body") or ""))
    picked_related = pick_related_posts(category, title, related_posts, max_items=2)
    body_html = inject_related_links(body_html, picked_related)
    if topic.youtube_video_id:
        yt_id = html.escape(topic.youtube_video_id, quote=True)
        safe_title = html.escape(title, quote=True)
        video_block = (
            f'\n<div class="video-embed-wrap">'
            f'<iframe allowfullscreen="allowfullscreen" loading="lazy" '
            f'src="https://www.youtube.com/embed/{yt_id}" title="{safe_title}"></iframe>'
            f"</div>\n"
        )
        # Insert video embed right after the first <h2> section or at the end
        first_h2_close = body_html.find("</h2>")
        if first_h2_close != -1:
            next_p_end = body_html.find("</p>", first_h2_close)
            insert_at = next_p_end + 4 if next_p_end != -1 else first_h2_close + 5
            body_html = body_html[:insert_at] + video_block + body_html[insert_at:]
        else:
            body_html = body_html + video_block

    if cover_image_url:
        body_html = build_hero_figure_html(cover_image_url, title) + body_html

    raw_keywords = raw_data.get("image_keywords") or []
    image_keywords = [str(k).strip() for k in raw_keywords if str(k).strip()][:4]
    meta_desc = _derive_meta_description(str(raw_data.get("meta_description") or ""), body_html, title)

    return GeneratedArticle(
        title=title,
        meta_description=meta_desc,
        category=category,
        labels=labels[:5],
        html_body=body_html,
        cover_image_url=cover_image_url,
        image_keywords=image_keywords,
    )
