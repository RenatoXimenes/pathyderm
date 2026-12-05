import asyncio
import base64
import contextlib
import io
import json
import logging
import re

import aiohttp
from pdf2image import convert_from_path
from tenacity import retry, stop_after_attempt, wait_random_exponential

from pathyderm.db.orm import ImageCache, SessionLocal

from .utils import compute_dhash

logger = logging.getLogger("PathRAG")

MAX_CONCURRENT_PAGES = 10
GLM_OCR_SEMAPHORE = asyncio.Semaphore(MAX_CONCURRENT_PAGES)

GLM_OCR_API_URL = "https://api.z.ai/api/paas/v4/layout_parsing"


# LaTeX inline math patterns commonly returned by GLM-OCR
_LATEX_SUPERSCRIPT_MAP = {
    "a": "ª",
    "o": "º",
    "0": "⁰",
    "1": "¹",
    "2": "²",
    "3": "³",
    "4": "⁴",
    "5": "⁵",
    "6": "⁶",
    "7": "⁷",
    "8": "⁸",
    "9": "⁹",
    "+": "⁺",
    "-": "⁻",
    "n": "ⁿ",
}
_LATEX_SUBSCRIPT_MAP = {
    "0": "₀",
    "1": "₁",
    "2": "₂",
    "3": "₃",
    "4": "₄",
    "5": "₅",
    "6": "₆",
    "7": "₇",
    "8": "₈",
    "9": "₉",
}


def _clean_latex(text: str) -> str:
    """
    Convert LaTeX inline math from GLM-OCR to clean Unicode text.

    Real examples from GLM-OCR:
      '$ 22^{\\mathrm{a}} $ Vara' → '22ª Vara'
      'AO JUÍZO DA $ 22^{\\mathrm{a}} $ VARA' → 'AO JUÍZO DA 22ª VARA'
      '$ ^{o} $' → 'º'
      '$\\frac{1}{2}$' → '1/2'
      '$ \\S 2^{\\circ} $' → '§ 2º'
    """
    if "$" not in text:
        return text

    # Step 1: Resolve \mathrm{X}, \text{X}, \textbf{X}, \textit{X} → X (inside $ blocks)
    text = re.sub(r"\\(?:mathrm|text|textbf|textit|textrm|mathbf)\{([^}]*)\}", r"\1", text)

    # Step 2: Resolve \S → §, \% → %, \& → &, \# → #
    text = text.replace("\\S", "§")
    text = text.replace("\\%", "%")
    text = text.replace("\\&", "&")
    text = text.replace("\\#", "#")
    text = text.replace("\\circ", "°")
    text = text.replace("\\degree", "°")
    text = text.replace("\\textdegree", "°")

    # Step 3: Handle $ CONTENT^{sup} $ — number/text with superscript inside $ $
    # e.g. $ 22^{a} $ → 22ª
    def _replace_with_super(m):
        base = m.group(1).strip()
        sup = m.group(2).strip()
        sup_unicode = ""
        for ch in sup:
            sup_unicode += _LATEX_SUPERSCRIPT_MAP.get(ch, ch)
        return f"{base}{sup_unicode}"

    # Pattern: $ base^{sup} $ (base can be numbers, text, or empty)
    text = re.sub(r"\$\s*([^$^]*?)\^[\s]*\{([^}]+)\}\s*\$", _replace_with_super, text)

    # Step 4: Handle $ CONTENT_{sub} $ — subscript
    def _replace_with_sub(m):
        base = m.group(1).strip()
        sub = m.group(2).strip()
        sub_unicode = ""
        for ch in sub:
            sub_unicode += _LATEX_SUBSCRIPT_MAP.get(ch, ch)
        return f"{base}{sub_unicode}"

    text = re.sub(r"\$\s*([^$_]*?)_[\s]*\{([^}]+)\}\s*\$", _replace_with_sub, text)

    # Step 5: $\frac{A}{B}$ → A/B
    text = re.sub(r"\$\s*\\frac\{([^}]+)\}\{([^}]+)\}\s*\$", r"\1/\2", text)

    # Step 6: Strip remaining simple $ ... $ that contain only plain text
    text = re.sub(r"\$\s*([^$\\]{1,50}?)\s*\$", r"\1", text)

    # Step 7: Clean up extra spaces
    text = re.sub(r"  +", " ", text)

    return text


def _layout_element_to_markdown(element: dict) -> str:
    """
    Convert a single Z.AI layout element to markdown.

    The Z.AI API already embeds markdown in the `content` field (e.g. ## for titles).
    We use `native_label` for semantic context and only add formatting when the
    content doesn't already have it.

    Known native_labels:
      paragraph_title, text, table, figure, header_image, vertical_text,
      vision_footnote, seal, formula_number, reference_content, abandon
    """
    native_label = (element.get("native_label") or "").lower()
    content = element.get("content", "") or ""

    # Skip elements with no text content
    if not content.strip():
        # For images/seals without content, skip entirely
        if native_label in ("header_image", "image", "seal", "figure", "abandon"):
            return ""
        return ""

    text = _clean_latex(content.strip())

    # The API already adds ## for paragraph_title — just pass through
    if native_label == "paragraph_title":
        # Content already has ## prefix from the API
        return f"{text}\n"
    elif native_label == "table":
        return f"\n{text}\n"
    elif native_label in ("formula", "formula_number"):
        if not text.startswith("$$"):
            return f"$$ {text} $$\n"
        return f"{text}\n"
    elif native_label in ("vision_footnote", "reference_content"):
        return f"> {text}\n"
    elif native_label == "vertical_text":
        return f"{text}\n"
    else:
        # text, or any other label — pass content through as-is
        return f"{text}\n"


def parse_glm_ocr_response(response_data: dict) -> str:
    """
    Parses the response from Z.AI GLM-OCR layout_parsing API.

    Actual response structure:
    {
      "created": 1774753293,
      "data_info": {"num_pages": 1, "pages": [...]},
      "id": "...",
      "layout_details": [
        [  // page 1 elements
          {"bbox_2d": [...], "content": "## HEADING", "index": 0,
           "label": "text", "native_label": "paragraph_title", ...},
          {"bbox_2d": [...], "content": "Some text", "index": 1,
           "label": "text", "native_label": "text", ...},
          ...
        ]
      ]
    }

    Since we send one image per API call, layout_details has one page: layout_details[0].
    """
    if not response_data:
        return ""

    try:
        # Primary path: layout_details field
        layout_details = response_data.get("layout_details")
        if layout_details and isinstance(layout_details, list):
            all_pages_md = []
            for page_elements in layout_details:
                if isinstance(page_elements, list):
                    page_md = _convert_layout_list(page_elements)
                    if page_md:
                        all_pages_md.append(page_md)
            if all_pages_md:
                return "\n".join(all_pages_md)

        # Fallback 1: OpenAI chat-completions wrapper (some API versions)
        choices = response_data.get("choices")
        if choices and isinstance(choices, list) and len(choices) > 0:
            message = choices[0].get("message", {})
            raw_content = message.get("content", "")
            if isinstance(raw_content, str):
                # May be JSON string of layout elements
                try:
                    parsed = json.loads(raw_content)
                    if isinstance(parsed, list):
                        return _convert_layout_list(parsed)
                except (json.JSONDecodeError, ValueError):
                    pass
                return raw_content

        # Fallback 2: Direct content field
        content = response_data.get("content")
        if content is not None:
            if isinstance(content, str):
                try:
                    parsed = json.loads(content)
                    if isinstance(parsed, list):
                        return _convert_layout_list(parsed)
                except (json.JSONDecodeError, ValueError):
                    pass
                return content
            if isinstance(content, list):
                return _convert_layout_list(content)
            return str(content)

        # Fallback 3: response itself is a list
        if isinstance(response_data, list):
            return _convert_layout_list(response_data)

        logger.warning(f"GLM-OCR: Unrecognized response keys: {list(response_data.keys())}")
        return str(response_data)
    except Exception as e:
        logger.error(f"GLM-OCR response parse error: {e}")
        return ""


def _convert_layout_list(elements: list) -> str:
    """Convert a list of Z.AI layout elements to markdown."""
    # Sort by index if available
    with contextlib.suppress(Exception):
        elements = sorted(elements, key=lambda x: x.get("index", 0) if isinstance(x, dict) else 0)

    parts = []
    for item in elements:
        if isinstance(item, dict):
            md = _layout_element_to_markdown(item)
            if md:
                parts.append(md)
        elif isinstance(item, str):
            parts.append(item)
    return "\n".join(parts)


@retry(wait=wait_random_exponential(min=1, max=60), stop=stop_after_attempt(3))
async def call_glm_ocr_api(
    session: aiohttp.ClientSession,
    api_key: str,
    img_b64: str,
    page_number: int = 1,
) -> str:
    """Calls the Z.AI GLM-OCR layout parsing API for a single image."""
    async with GLM_OCR_SEMAPHORE:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": "glm-ocr",
            "file": f"data:image/jpeg;base64,{img_b64}",
        }

        async with session.post(
            GLM_OCR_API_URL, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=120)
        ) as resp:
            if resp.status != 200:
                error_text = await resp.text()
                raise RuntimeError(f"GLM-OCR API error (status {resp.status}): {error_text}")
            data = await resp.json()
            # Debug: log response keys on first page
            if page_number == 1:
                logger.info(
                    f"GLM-OCR API response keys: {list(data.keys()) if isinstance(data, dict) else type(data).__name__}"
                )
                if isinstance(data, dict) and "choices" in data:
                    msg = data["choices"][0].get("message", {})
                    raw = msg.get("content", "")
                    logger.info(
                        f"GLM-OCR content type: {type(raw).__name__}, preview: {str(raw)[:300]}"
                    )
            result = parse_glm_ocr_response(data)
            logger.info(f"GLM-OCR page {page_number}: extracted {len(result)} chars")
            return result


async def process_full_document_with_glmocr(
    file_path: str, api_key: str
) -> tuple[str, list[tuple[int, int, int]], int, int]:
    """
    Process the entire PDF by converting each page to an image and sending to GLM-OCR.
    Returns (markdown_content, page_map, api_image_count, cached_image_count).
    """
    db_session = SessionLocal()

    try:
        images = convert_from_path(file_path, dpi=150, fmt="jpeg")
    except Exception as e:
        logger.error(f"Failed to convert PDF to images: {e}")
        db_session.close()
        return "", [], 0, 0

    logger.info(f"Converted PDF to {len(images)} images for GLM-OCR processing.")

    tasks = []

    for i, image in enumerate(images):
        img_hash = compute_dhash(image)

        cached_entry = (
            db_session.query(ImageCache).filter(ImageCache.image_hash == img_hash).first()
        )

        if cached_entry:
            logger.info(f"♻️ Cache Hit for page {i + 1}! Reusing text...")
            tasks.append({"page_no": i + 1, "text": cached_entry.text_content, "is_cached": True})
            continue

        buffered = io.BytesIO()
        image.save(buffered, format="JPEG", quality=80)
        img_str = base64.b64encode(buffered.getvalue()).decode("utf-8")

        tasks.append(
            {"page_no": i + 1, "img_b64": img_str, "img_hash": img_hash, "is_cached": False}
        )

    cached_results = [t for t in tasks if t.get("is_cached")]
    api_tasks = [t for t in tasks if not t.get("is_cached")]

    final_results = {}

    for res in cached_results:
        final_results[res["page_no"]] = res["text"]

    if api_tasks:
        logger.info(f"Sending {len(api_tasks)} pages to GLM-OCR (Z.AI)...")

        async with aiohttp.ClientSession() as session:
            sem_tasks = []
            for task_info in api_tasks:

                async def process_page(info=task_info):
                    try:
                        text = await call_glm_ocr_api(
                            session, api_key, info["img_b64"], info["page_no"]
                        )
                        return info["page_no"], text, info["img_hash"]
                    except Exception as e:
                        logger.error(f"GLM-OCR failed for page {info['page_no']}: {e}")
                        return info["page_no"], "", None

                sem_tasks.append(process_page())

            api_results = await asyncio.gather(*sem_tasks)

        for page_num, text, img_hash_val in api_results:
            final_results[page_num] = text
            if text and img_hash_val:
                try:
                    new_cache = ImageCache(image_hash=img_hash_val, text_content=text)
                    db_session.add(new_cache)
                    db_session.commit()
                except Exception as e:
                    logger.error(f"Failed to save page to cache: {e}")
                    db_session.rollback()

    db_session.close()

    full_text = ""
    page_map = []

    for i in range(len(images)):
        page_num = i + 1
        page_text = final_results.get(page_num, "")
        start_idx = len(full_text)
        chunk = f"\n\n<!-- Page {page_num} -->\n{page_text}"
        full_text += chunk
        end_idx = len(full_text)
        page_map.append((start_idx, end_idx, page_num))

    return (
        full_text,
        page_map,
        len(api_tasks),
        len(cached_results),
    )
