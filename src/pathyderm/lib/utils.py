import asyncio
import csv
import html
import io
import json
import logging
import os
import re
import unicodedata
from dataclasses import dataclass
from functools import wraps
from hashlib import md5, sha256
from typing import Any


def remove_accents(input_str: str) -> str:
    nfkd_form = unicodedata.normalize("NFKD", input_str)
    return "".join([c for c in nfkd_form if not unicodedata.combining(c)])


import numpy as np
import tiktoken

from .prompts import get_prompt


class UnlimitedSemaphore:
    async def __aenter__(self):
        pass

    async def __aexit__(self, exc_type, exc, tb):
        pass


ENCODER = None

logger = logging.getLogger("PathRAG")


def set_logger(log_file: str):
    logger.setLevel(logging.DEBUG)
    # Do not propagate to root logger so do not pollute stderr when root
    # has been silenced by other tools (e.g. test_qa_accuracy.py makes
    # basicConfig(level=ERROR)).With propagate=False, PathRAG logs go
    # ONLY for the file_handler below — exactly what we want for
    # auditoria de benchmarks.
    logger.propagate = False

    file_handler = logging.FileHandler(log_file)
    file_handler.setLevel(logging.DEBUG)

    formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    file_handler.setFormatter(formatter)

    if not logger.handlers:
        logger.addHandler(file_handler)


@dataclass
class EmbeddingFunc:
    embedding_dim: int
    max_token_size: int
    func: callable
    model_name: str = "unknown"
    concurrent_limit: int = 16

    def __post_init__(self):
        if self.concurrent_limit != 0:
            self._semaphore = asyncio.Semaphore(self.concurrent_limit)
        else:
            self._semaphore = UnlimitedSemaphore()

    async def __call__(self, *args, **kwargs) -> np.ndarray:
        async with self._semaphore:
            return await self.func(*args, **kwargs)


def locate_json_string_body_from_string(content: str) -> str | None:
    try:
        maybe_json_str = re.search(r"{.*}", content, re.DOTALL)
        if maybe_json_str is not None:
            maybe_json_str = maybe_json_str.group(0)
            maybe_json_str = maybe_json_str.replace("\\n", "")
            maybe_json_str = maybe_json_str.replace("\n", "")
            maybe_json_str = maybe_json_str.replace("'", '"')

            return maybe_json_str
    except Exception:
        pass

        return None


def convert_response_to_json(response: str) -> dict:
    json_str = locate_json_string_body_from_string(response)
    assert json_str is not None, f"Unable to parse JSON from response: {response}"
    try:
        data = json.loads(json_str)
        return data
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse JSON: {json_str}")
        raise e from None


def compute_args_hash(*args):
    return md5(str(args).encode()).hexdigest()


def compute_mdhash_id(content, prefix: str = ""):
    return prefix + md5(content.encode()).hexdigest()


def normalize_for_hash(text: str) -> str:
    """
    Aggressive normalization for deterministic hashing (Deduplication).
    Rules:
    1. Strip ordinal/degree symbols (°0 a) before Unicode normalization
    2. Lowercase
    3. NFKC Normalization
    4. Replace sequence of whitespace with single space
    5. Trim
    6. Preserve numbers and punctuation
    """
    if not text:
        return ""

    # 1. Strip ordinal/degree symbols that NFKC treats inconsistently
    text = (
        text.replace("\u2070", "").replace("\u00ba", "").replace("\u00b0", "").replace("\u00aa", "")
    )

    # 2. Lowercase
    text = text.lower()

    # 3. NFKC Normalization
    text = unicodedata.normalize("NFKC", text)

    # 4. Replace sequence of whitespace with single space
    text = re.sub(r"\s+", " ", text)

    # 5. Trim
    return text.strip()


def normalize_for_embedding(text: str) -> str:
    """
    Light normalization for embeddings.
    Rules:
    1. Remove invisible chars / control chars
    2. Normalize excessive spaces to single space
    3. Preserve case, punctuation, numbers, structure
    """
    if not text:
        return ""

    # 1. Remove invisible characters and control characters (except newlines/tabs which might be structural)
    # Removing zero-width spaces, etc.
    text = re.sub(r"[\u200b\u200c\u200d\uFEFF]", "", text)

    # Remove other control characters but keep newlines
    # This regex matches control chars except \n, \r, \t
    text = re.sub(r"[^\x20-\x7E\n\r\t\u00A0-\uD7FF\uF900-\uFDCF\uFDF0-\uFFEF]", "", text)

    # 2. Normalize spaces (but preserve newlines if they are single?)
    # The user prompt said: "Replace any sequence of spaces, tabs or line breaks for a single space" -> FOR HASH
    # For EMBEDDING: "Remove excessive spaces", "Preserve paragraphs and phrases"

    # Let's just collapse multiple spaces/tabs into one, but respect newlines?
    # Or just standard " " collapse?
    # "valor    total" -> "valor total"
    text = re.sub(r"[ \t]+", " ", text)

    return text.strip()


def compute_content_hash(content: str, prefix: str = "") -> str:
    """
    Computes a SHA-256 hash of the normalized content.
    """
    normalized = normalize_for_hash(content)
    return prefix + sha256(normalized.encode()).hexdigest()


class DynamicGlobalLimiter:
    def __init__(self):
        self.active_tasks = 0
        self.condition = None

    async def acquire(self, max_size: int):
        if self.condition is None:
            self.condition = asyncio.Condition()
        async with self.condition:
            await self.condition.wait_for(lambda: self.active_tasks < max_size)
            self.active_tasks += 1

    async def release(self):
        if self.condition is None:
            return
        async with self.condition:
            self.active_tasks -= 1
            self.condition.notify_all()


_global_limiters = {}


def limit_async_func_call(max_size: int, waitting_time: float = 0.0001, limiter_name: str = None):
    """
    Decorator to limit the number of concurrent executions of an async function.
    If limiter_name is provided, it uses a global dynamic limiter shared across all instances
    and respects dynamic updates to max_size.
    """

    def final_decro(func):
        if limiter_name:
            if limiter_name not in _global_limiters:
                _global_limiters[limiter_name] = DynamicGlobalLimiter()
            limiter = _global_limiters[limiter_name]

            @wraps(func)
            async def wait_func(*args, **kwargs):
                await limiter.acquire(max_size)
                try:
                    return await func(*args, **kwargs)
                finally:
                    await limiter.release()

            return wait_func
        else:
            # Fallback to standard semaphore for non-global usage
            semaphore = asyncio.Semaphore(max_size)

            @wraps(func)
            async def wait_func(*args, **kwargs):
                async with semaphore:
                    return await func(*args, **kwargs)

            return wait_func

    return final_decro


def wrap_embedding_func_with_attrs(**kwargs):
    def final_decro(func) -> EmbeddingFunc:
        new_func = EmbeddingFunc(**kwargs, func=func)
        return new_func

    return final_decro


def load_json(file_name):
    if not os.path.exists(file_name):
        return None
    with open(file_name, encoding="utf-8") as f:
        return json.load(f)


def write_json(json_obj, file_name):
    with open(file_name, "w", encoding="utf-8") as f:
        json.dump(json_obj, f, indent=2, ensure_ascii=False)


def encode_string_by_tiktoken(content: str, model_name: str = "gpt-4o-mini"):
    global ENCODER
    if ENCODER is None:
        ENCODER = tiktoken.encoding_for_model(model_name)
    tokens = ENCODER.encode(content)
    return tokens


def decode_tokens_by_tiktoken(tokens: list[int], model_name: str = "gpt-4o-mini"):
    global ENCODER
    if ENCODER is None:
        ENCODER = tiktoken.encoding_for_model(model_name)
    content = ENCODER.decode(tokens)
    return content


def pack_user_ass_to_openai_messages(*args: str):
    roles = ["user", "assistant"]
    return [{"role": roles[i % 2], "content": content} for i, content in enumerate(args)]


def split_string_by_multi_markers(content: str, markers: list[str]) -> list[str]:
    if not markers:
        return [content]
    results = re.split("|".join(re.escape(marker) for marker in markers), content)
    return [r.strip() for r in results if r.strip()]


def clean_str(input: Any) -> str:
    if not isinstance(input, str):
        return input

    result = html.unescape(input.strip().strip('"'))

    return re.sub(r"[\x00-\x1f\x7f-\x9f]", "", result)


def is_float_regex(value):
    return bool(re.match(r"^[-+]?[0-9]*\.?[0-9]+$", value))


def truncate_list_by_token_size(list_data: list, key: callable, max_token_size: int):
    if max_token_size <= 0:
        return []
    tokens = 0
    for i, data in enumerate(list_data):
        tokens += len(encode_string_by_tiktoken(key(data)))
        if tokens > max_token_size:
            return list_data[:i]
    return list_data


def list_of_list_to_csv(data: list[list[str]]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerows(data)
    return output.getvalue()


def csv_string_to_list(csv_string: str) -> list[list[str]]:
    output = io.StringIO(csv_string)
    reader = csv.reader(output)
    return [row for row in reader]


def save_data_to_file(data, file_name):
    with open(file_name, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)


async def get_best_cached_response(
    hashing_kv,
    current_embedding,
    similarity_threshold=0.95,
    mode="default",
    use_llm_check=False,
    llm_func=None,
    original_prompt=None,
) -> str | None:
    mode_cache = await hashing_kv.get_by_id(mode)
    if not mode_cache:
        return None

    best_similarity = -1
    best_response = None
    best_prompt = None
    best_cache_id = None

    for cache_id, cache_data in mode_cache.items():
        if cache_data["embedding"] is None:
            continue

        cached_quantized = np.frombuffer(
            bytes.fromhex(cache_data["embedding"]), dtype=np.uint8
        ).reshape(cache_data["embedding_shape"])
        cached_embedding = dequantize_embedding(
            cached_quantized,
            cache_data["embedding_min"],
            cache_data["embedding_max"],
        )

        similarity = cosine_similarity(current_embedding, cached_embedding)
        if similarity > best_similarity:
            best_similarity = similarity
            best_response = cache_data["return"]
            best_prompt = cache_data["original_prompt"]
            best_cache_id = cache_id

    if best_similarity > similarity_threshold:
        if use_llm_check and llm_func and original_prompt and best_prompt:
            _gc = getattr(hashing_kv, "global_config", None) or {}
            compare_prompt = get_prompt("similarity_check", _gc).format(
                original_prompt=original_prompt, cached_prompt=best_prompt
            )

            try:
                llm_result = await llm_func(compare_prompt)
                llm_result = llm_result.strip()
                llm_similarity = float(llm_result)

                best_similarity = llm_similarity
                if best_similarity < similarity_threshold:
                    log_data = {
                        "event": "llm_check_cache_rejected",
                        "original_question": original_prompt[:100] + "..."
                        if len(original_prompt) > 100
                        else original_prompt,
                        "cached_question": best_prompt[:100] + "..."
                        if len(best_prompt) > 100
                        else best_prompt,
                        "similarity_score": round(best_similarity, 4),
                        "threshold": similarity_threshold,
                    }
                    logger.info(json.dumps(log_data, ensure_ascii=False))
                    return None
            except Exception as e:
                logger.warning(f"LLM similarity check failed: {e}")
                return None

        prompt_display = best_prompt[:50] + "..." if len(best_prompt) > 50 else best_prompt
        log_data = {
            "event": "cache_hit",
            "mode": mode,
            "similarity": round(best_similarity, 4),
            "cache_id": best_cache_id,
            "original_prompt": prompt_display,
        }
        logger.info(json.dumps(log_data, ensure_ascii=False))
        return best_response
    return None


def cosine_similarity(v1, v2):
    dot_product = np.dot(v1, v2)
    norm1 = np.linalg.norm(v1)
    norm2 = np.linalg.norm(v2)
    return dot_product / (norm1 * norm2)


def quantize_embedding_uniform(embedding: np.ndarray, bits=8) -> tuple:
    """Legacy uniform quantization — kept for backward compatibility."""
    min_val = embedding.min()
    max_val = embedding.max()
    scale = (2**bits - 1) / (max_val - min_val)
    quantized = np.round((embedding - min_val) * scale).astype(np.uint8)
    return quantized, min_val, max_val


def dequantize_embedding_uniform(
    quantized: np.ndarray, min_val: float, max_val: float, bits=8
) -> np.ndarray:
    """Legacy uniform dequantization — kept for backward compatibility."""
    scale = (max_val - min_val) / (2**bits - 1)
    return (quantized * scale + min_val).astype(np.float32)


def _precompute_lloyd_max_codebook(num_levels=256, x_range=4.5, resolution=10000):
    """Pre-compute Lloyd-Max optimal codebook for standard Gaussian N(0,1).

    Lloyd-Max minimizes MSE for a known distribution by iteratively finding
    optimal boundaries and centroids. For embeddings (quasi-Gaussian),
    this achieves ~4x less MSE than uniform quantization (TurboQuant paper).
    """
    from scipy.stats import norm

    x = np.linspace(-x_range, x_range, resolution)
    pdf = norm.pdf(x)

    # Initialize with uniform boundaries
    boundaries = np.linspace(-x_range, x_range, num_levels + 1)
    centroids = np.zeros(num_levels)

    for _ in range(50):  # Lloyd-Max converges fast for Gaussian
        # Update centroids: conditional expectation within each bin
        for i in range(num_levels):
            mask = (x >= boundaries[i]) & (x < boundaries[i + 1])
            if mask.any():
                weighted = x[mask] * pdf[mask]
                total_weight = pdf[mask].sum()
                centroids[i] = (
                    weighted.sum() / total_weight
                    if total_weight > 0
                    else (boundaries[i] + boundaries[i + 1]) / 2
                )
            else:
                centroids[i] = (boundaries[i] + boundaries[i + 1]) / 2

        # Update boundaries: midpoints between adjacent centroids
        for i in range(1, num_levels):
            boundaries[i] = (centroids[i - 1] + centroids[i]) / 2

    return {"boundaries": boundaries[1:-1], "centroids": centroids}


# Pre-compute at import time — ready for future lower-bit quantization (2-4 bits)
# where Lloyd-Max truly shines. At 8-bit (256 levels), uniform and Lloyd-Max
# produce nearly identical MSE.
try:
    _LLOYD_MAX_8BIT = _precompute_lloyd_max_codebook(num_levels=256)
except (ImportError, Exception):
    _LLOYD_MAX_8BIT = None


def quantize_embedding(embedding: np.ndarray, bits=8) -> tuple:
    """Quantize embedding to uint8 indices for cache storage.
    Uses uniform quantization (min-max) which is optimal at 8-bit precision.
    Lloyd-Max codebook is pre-computed and available for future sub-byte quantization."""
    min_val = embedding.min()
    max_val = embedding.max()
    scale = (2**bits - 1) / (max_val - min_val + 1e-10)
    quantized = np.round((embedding - min_val) * scale).astype(np.uint8)
    return quantized, min_val, max_val


def dequantize_embedding(
    quantized: np.ndarray, min_val: float, max_val: float, bits=8
) -> np.ndarray:
    """Dequantize uint8 indices back to float32 embedding."""
    scale = (max_val - min_val) / (2**bits - 1)
    return (quantized * scale + min_val).astype(np.float32)


async def handle_cache(hashing_kv, args_hash, prompt, mode="default"):
    if hashing_kv is None:
        return None, None, None, None

    if mode == "naive":
        mode_cache = await hashing_kv.get_by_id(mode) or {}
        if args_hash in mode_cache:
            return mode_cache[args_hash]["return"], None, None, None
        return None, None, None, None

    embedding_cache_config = hashing_kv.global_config.get(
        "embedding_cache_config",
        {"enabled": False, "similarity_threshold": 0.95, "use_llm_check": False},
    )
    is_embedding_cache_enabled = embedding_cache_config["enabled"]
    use_llm_check = embedding_cache_config.get("use_llm_check", False)

    quantized = min_val = max_val = None
    if is_embedding_cache_enabled:
        embedding_model_func = hashing_kv.global_config["embedding_func"]["func"]
        llm_model_func = hashing_kv.global_config.get("llm_model_func")

        current_embedding = await embedding_model_func([prompt])
        quantized, min_val, max_val = quantize_embedding(current_embedding[0])
        best_cached_response = await get_best_cached_response(
            hashing_kv,
            current_embedding[0],
            similarity_threshold=embedding_cache_config["similarity_threshold"],
            mode=mode,
            use_llm_check=use_llm_check,
            llm_func=llm_model_func if use_llm_check else None,
            original_prompt=prompt if use_llm_check else None,
        )
        if best_cached_response is not None:
            return best_cached_response, None, None, None
    else:
        mode_cache = await hashing_kv.get_by_id(mode) or {}
        if args_hash in mode_cache:
            return mode_cache[args_hash]["return"], None, None, None

    return None, quantized, min_val, max_val


@dataclass
class CacheData:
    args_hash: str
    content: str
    prompt: str
    quantized: np.ndarray | None = None
    min_val: float | None = None
    max_val: float | None = None
    mode: str = "default"


async def save_to_cache(hashing_kv, cache_data: CacheData):
    if hashing_kv is None or hasattr(cache_data.content, "__aiter__"):
        return

    mode_cache = await hashing_kv.get_by_id(cache_data.mode) or {}

    mode_cache[cache_data.args_hash] = {
        "return": cache_data.content,
        "embedding": cache_data.quantized.tobytes().hex()
        if cache_data.quantized is not None
        else None,
        "embedding_shape": cache_data.quantized.shape if cache_data.quantized is not None else None,
        "embedding_min": cache_data.min_val,
        "embedding_max": cache_data.max_val,
        "original_prompt": cache_data.prompt,
    }

    await hashing_kv.upsert({cache_data.mode: mode_cache})


def inject_line_numbers(content: str, start_line: int, filename: str = "Desconhecido") -> str:
    """Extracted not to repeat in routes.py and context_builder.py."""
    if start_line is None:
        return content
    try:
        import re as _re

        # Expand compressed HTML tables so that each line (<tr>)
        # receive a real line break and gain own numbering
        content = _re.sub(r"\n*(<tr[^>]*>)\n*", r"\n\1", content, flags=_re.IGNORECASE)
        content = _re.sub(r"\n*(</table>)\n*", r"\n\1\n", content, flags=_re.IGNORECASE)

        # Chunks have a `<!-- Page N -->` marker reinjected at the beginning
        # (ingestion/chunking.py) which does not correspond to a line in
        # Canon extracted_text. Without this, all subsequent lines
        # are displaced +1 relative to the UI frame.
        _leading_marker = _re.match(r"\s*(<!-- Page \d+ -->)\s*\n", content)
        leading_marker_text = ""
        if _leading_marker:
            leading_marker_text = _leading_marker.group(1) + "\n"
            content = content[_leading_marker.end() :]

        current_line_num = int(start_line)
        content_lines = content.split("\n")
        numbered_content = []
        in_context_block = False

        # First pass: count non-empty lines in leading overlap to offset backward
        pre_ctx_lines_count = 0
        hit_main = False
        for line in content_lines:
            if _re.search(r"<!-- Context from Page \d+ -->", line):
                in_context_block = True
                continue
            if "<!-- End Context -->" in line:
                in_context_block = False
                continue
            if not in_context_block:
                hit_main = True
                break
            if in_context_block and line.strip():
                pre_ctx_lines_count += 1

        # Start overlap numbering before the main chunk's start_line
        pre_line_num = max(1, current_line_num - pre_ctx_lines_count)
        in_context_block = False
        is_pre_context = True  # True until we hit main content

        for line in content_lines:
            ctx_page_match = _re.search(r"<!-- Context from Page (\d+) -->", line)
            if ctx_page_match:
                in_context_block = True
                # Maintain "<!-- Context from Page" prefix to ensure compatibility with UI parsers
                numbered_content.append(
                    f"<!-- Context from Page {ctx_page_match.group(1)} | Documento Oculto: {filename or 'Desconhecido'} -->"
                )
                continue
            if "<!-- End Context -->" in line:
                in_context_block = False
                continue

            if in_context_block:
                if line.strip():
                    if is_pre_context:
                        numbered_content.append(f"[ln:{pre_line_num}] {line}")
                        pre_line_num += 1
                    else:
                        # Post-context (after main content): continue from current_line_num
                        numbered_content.append(f"[ln:{current_line_num}] {line}")
                        current_line_num += 1
                else:
                    numbered_content.append(line)
            else:
                is_pre_context = False
                numbered_content.append(f"[ln:{current_line_num}] {line}")
                current_line_num += 1
        result = "\n".join(numbered_content)
        if leading_marker_text:
            result = leading_marker_text + result
        return result
    except (ValueError, TypeError):
        return content
