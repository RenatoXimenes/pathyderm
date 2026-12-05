import asyncio
import base64
import io
import json
import logging

from docling_core.types.doc.document import (
    DoclingDocument,
    PictureItem,
    TableItem,
    TextItem,
)
from docling_core.types.doc.labels import DocItemLabel
from openai import AsyncOpenAI
from pdf2image import convert_from_path
from tenacity import retry, stop_after_attempt, wait_random_exponential

from pathyderm.db.orm import ImageCache, SessionLocal

from .utils import compute_dhash

logger = logging.getLogger("PathRAG")

MAX_CONCURRENT_PAGES = 30
VLM_SEMAPHORE = asyncio.Semaphore(MAX_CONCURRENT_PAGES)


def parse_olmocr_response(content: str) -> str:
    """
    Parses the response from OlmOCR.
    Handles cases where the model returns JSON as instructed.
    """
    if not content:
        return ""

    content = content.strip()

    # Try to parse as JSON
    try:
        # Sometimes models wrap JSON in markdown blocks
        json_str = content
        if "```json" in content:
            json_str = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            json_str = content.split("```")[1].split("```")[0].strip()

        data = json.loads(json_str)
        if isinstance(data, dict) and "markdown" in data:
            return data["markdown"]
    except Exception:
        # If not JSON or parsing fails, return raw content
        pass

    return content


@retry(wait=wait_random_exponential(min=1, max=60), stop=stop_after_attempt(3))
async def call_vlm_api(client, img_str, page_number=1):
    """Encapsulates the call to API with competition limit and restraints."""
    async with VLM_SEMAPHORE:
        import json

        prompt_json = json.dumps({"render_type": "markdown", "page_number": page_number})
        instruction = "Extract all text from this image and format it strictly as Markdown. Preserve bold text (**text**), headers (# Title), tables, and structural formatting. Output only valid Markdown.\n\n"
        prompt = instruction + prompt_json

        response = await client.chat.completions.create(
            model="allenai/olmOCR-2-7B-1025",
            max_tokens=4092,
            temperature=0,  # Force deterministic OCR output
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{img_str}"},
                        },
                    ],
                }
            ],
        )
        return parse_olmocr_response(response.choices[0].message.content)


async def process_visual_regions(
    doc: DoclingDocument, file_path: str, api_key: str
) -> tuple[DoclingDocument, int, int]:
    """
    Identifies visual regions (Figures, Tables), crops them, sends to OlmOCR,
    and injects the results back into the Docling document.
    Returns (updated_doc, processed_count, cached_count).
    """
    # Create a new DB session for caching since we are in an async function and might not have access to the request db
    db_session = SessionLocal()

    client = AsyncOpenAI(api_key=api_key, base_url="https://api.deepinfra.com/v1/openai")

    # Identify visual tasks
    visual_items = []
    pages_needed = set()

    for item, level in doc.iterate_items():
        if isinstance(item, (PictureItem, TableItem)):
            # Check if it has provenance (bbox)
            if item.prov and len(item.prov) > 0:
                prov = item.prov[0]
                pages_needed.add(prov.page_no)
                visual_items.append(item)

    if not visual_items:
        logger.info("No visual regions found to process with OlmOCR.")
        db_session.close()
        return doc, 0, 0

    logger.info(
        f"Found {len(visual_items)} visual regions to process with OlmOCR across {len(pages_needed)} pages."
    )

    # Load page images
    page_images = {}
    sorted_pages = sorted(list(pages_needed))

    for page_no in sorted_pages:
        try:
            images = convert_from_path(
                file_path,
                first_page=page_no,
                last_page=page_no,
                dpi=150,  # Optimized DPI for cost/performance
                fmt="jpeg",
            )
            if images:
                page_images[page_no] = images[0]
        except Exception as e:
            logger.error(f"Failed to load page {page_no} for cropping: {e}")

    # Process items
    ocr_tasks = []

    for i, item in enumerate(visual_items):
        prov = item.prov[0]
        page_no = prov.page_no

        if page_no not in page_images:
            logger.warning(f"Debug: Page {page_no} not found in page_images. Skipping item {i}.")
            continue

        pil_image = page_images[page_no]

        # Crop logic
        page_dim = doc.pages.get(page_no).size
        pdf_width = page_dim.width
        pdf_height = page_dim.height

        # BBox: [l, b, r, t] (bottom-left origin)
        bbox = prov.bbox
        l, b, r, t = bbox.l, bbox.b, bbox.r, bbox.t

        # Scale to image dimensions (300 DPI vs 72 DPI)
        scale_x = pil_image.width / pdf_width
        scale_y = pil_image.height / pdf_height

        # Left is same
        crop_left = l * scale_x
        # Right is same
        crop_right = r * scale_x
        # Top in PIL is (height - Top in PDF)
        crop_top = (pdf_height - t) * scale_y
        # Bottom in PIL is (height - Bottom in PDF)
        crop_bottom = (pdf_height - b) * scale_y

        # Ensure coordinates are valid
        crop_box = (
            max(0, crop_left),
            max(0, crop_top),
            min(pil_image.width, crop_right),
            min(pil_image.height, crop_bottom),
        )

        try:
            cropped_img = pil_image.crop(crop_box)

            # --- 1. Size Filter (Heuristic) ---
            if cropped_img.width < 150 or cropped_img.height < 150:
                continue

            # Prepare for API
            buffered = io.BytesIO()
            cropped_img.save(buffered, format="JPEG", quality=80)
            img_bytes = buffered.getvalue()
            img_str = base64.b64encode(img_bytes).decode("utf-8")

            # --- 2. Global Deduplication (Hashing) ---
            img_hash = compute_dhash(cropped_img)

            # Check cache
            cached_entry = (
                db_session.query(ImageCache).filter(ImageCache.image_hash == img_hash).first()
            )

            if cached_entry:
                ocr_tasks.append(
                    {
                        "item": item,
                        "cached_text": cached_entry.text_content,
                        "is_cached": True,
                    }
                )
                continue

            prompt_json = json.dumps({"render_type": "markdown", "page_number": page_no})
            instruction = "Extract all text from this image and format it strictly as Markdown. Preserve bold text (**text**), headers (# Title), tables, and structural formatting. Output only valid Markdown.\n\n"
            prompt = instruction + prompt_json

            async def process_item(target_item, image_b64, item_prompt, image_hash_val):
                try:
                    async with VLM_SEMAPHORE:
                        response = await client.chat.completions.create(
                            model="allenai/olmOCR-2-7B-1025",
                            max_tokens=4096,
                            temperature=0,  # Deterministic OCR
                            messages=[
                                {
                                    "role": "user",
                                    "content": [
                                        {"type": "text", "text": item_prompt},
                                        {
                                            "type": "image_url",
                                            "image_url": {
                                                "url": f"data:image/jpeg;base64,{image_b64}"
                                            },
                                        },
                                    ],
                                }
                            ],
                        )
                        result_text = parse_olmocr_response(response.choices[0].message.content)
                        return target_item, result_text, image_hash_val
                except Exception as e:
                    logger.error(f"OlmOCR failed for item: {e}")
                    return target_item, None, None

            # Add to tasks (only if not cached)
            ocr_tasks.append(process_item(item, img_str, prompt, img_hash))

        except Exception as e:
            logger.error(f"Failed to crop/process item: {e}")

    # Execute tasks
    cached_results = [t for t in ocr_tasks if isinstance(t, dict) and t.get("is_cached")]
    async_tasks = [t for t in ocr_tasks if not (isinstance(t, dict) and t.get("is_cached"))]

    if async_tasks:
        logger.info(f"Sending {len(async_tasks)} unique images to OlmOCR...")
        results = await asyncio.gather(*async_tasks)
    else:
        results = []

    success_count = 0

    # Handle cached results
    for res in cached_results:
        target_item = res["item"]
        text = res["cached_text"]
        new_item = TextItem(
            text=text,
            label=DocItemLabel.TEXT,
            prov=target_item.prov,
            self_ref=target_item.self_ref,
            orig=str(text),
        )
        new_item.orig = text

        try:
            doc.replace_item(old_item=target_item, new_item=new_item)
            success_count += 1
        except Exception as e:
            logger.error(f"Failed to replace cached item: {e}")

    # Handle new results
    for target_item, text, img_hash_val in results:
        if text is not None:
            if text.strip():
                try:
                    new_cache = ImageCache(image_hash=img_hash_val, text_content=text)
                    db_session.add(new_cache)
                    db_session.commit()
                except Exception as e:
                    logger.error(f"Failed to save to cache: {e}")
                    db_session.rollback()

            new_item = TextItem(
                text=text,
                label=DocItemLabel.TEXT,
                prov=target_item.prov,
                self_ref=target_item.self_ref,
                orig=text,
            )
            try:
                doc.replace_item(old_item=target_item, new_item=new_item)
                success_count += 1
            except Exception as e:
                logger.error(f"Failed to replace new item: {e}")

    db_session.close()
    return doc, len(async_tasks), len(cached_results)


async def process_full_document_with_olmocr(
    file_path: str, api_key: str
) -> tuple[str, list[tuple[int, int, int]], int, int]:
    """
    Process the entire document by converting each page to an image and sending it to OlmOCR.
    Returns (markdown_content, page_map, api_image_count, cached_image_count).
    """
    db_session = SessionLocal()

    client = AsyncOpenAI(api_key=api_key, base_url="https://api.deepinfra.com/v1/openai")

    try:
        images = convert_from_path(file_path, dpi=150, fmt="jpeg")
    except Exception as e:
        logger.error(f"Failed to convert PDF to images: {e}")
        db_session.close()
        return "", [], 0, 0

    logger.info(f"Converted PDF to {len(images)} images for full-page OlmOCR processing.")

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

        async def process_page(page_num, image_b64, image_hash_val):
            try:
                async with VLM_SEMAPHORE:
                    import json

                    prompt_json = json.dumps({"render_type": "markdown", "page_number": page_num})
                    instruction = "Extract all text from this image and format it strictly as Markdown. Preserve bold text (**text**), headers (# Title), tables, and structural formatting. Output only valid Markdown.\n\n"
                    prompt = instruction + prompt_json

                    response = await client.chat.completions.create(
                        model="allenai/olmOCR-2-7B-1025",
                        max_tokens=4096,
                        temperature=0,
                        messages=[
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": prompt},
                                    {
                                        "type": "image_url",
                                        "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                                    },
                                ],
                            }
                        ],
                    )
                    result_text = parse_olmocr_response(response.choices[0].message.content)
                    return page_num, result_text, image_hash_val
            except Exception as e:
                logger.error(f"OlmOCR failed for page {page_num}: {e}")
                return page_num, "", None

        tasks.append(process_page(i + 1, img_str, img_hash))

    cached_results = [t for t in tasks if isinstance(t, dict) and t.get("is_cached")]
    async_tasks = [t for t in tasks if not (isinstance(t, dict) and t.get("is_cached"))]

    if async_tasks:
        logger.info(f"Sending {len(async_tasks)} pages to OlmOCR...")
        api_results = await asyncio.gather(*async_tasks)
    else:
        api_results = []

    final_results = {}

    for res in cached_results:
        final_results[res["page_no"]] = res["text"]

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
        len(async_tasks),
        len(cached_results),
    )
