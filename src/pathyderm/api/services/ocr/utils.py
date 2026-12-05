import logging

from PIL import Image

logger = logging.getLogger("PathRAG")


def compute_dhash(image, hash_size=8):
    """
    Compute Difference Hash (dHash) for an image.
    Robust to scaling, aspect ratio, and minor color differences.
    """
    # 1. Convert to grayscale
    image = image.convert("L")

    # 2. Resize to (hash_size + 1, hash_size)
    # We need one extra column to compute difference
    image = image.resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)

    pixels = list(image.getdata())

    # 3. Compute differences
    diff = []
    for row in range(hash_size):
        for col in range(hash_size):
            pixel_left = pixels[row * (hash_size + 1) + col]
            pixel_right = pixels[row * (hash_size + 1) + col + 1]
            diff.append(pixel_left > pixel_right)

    # 4. Convert binary to hex string
    decimal_value = 0
    hex_string = []
    for index, value in enumerate(diff):
        if value:
            decimal_value += 2 ** (index % 8)
        if (index % 8) == 7:
            hex_string.append(hex(decimal_value)[2:].rjust(2, "0"))
            decimal_value = 0

    return "".join(hex_string)


def is_mojibake(text: str) -> bool:
    """
    Detects if the text contains a significant amount of CJK characters,
    which indicates Mojibake (encoding issues) in non-Asian documents.
    """
    if not text:
        return False

    import re

    # Regex for CJK Unified Ideographs
    cjk_pattern = re.compile(r"[\u4e00-\u9fff]")

    # Count CJK characters
    cjk_chars = cjk_pattern.findall(text)
    cjk_count = len(cjk_chars)
    total_len = len(text)

    if total_len == 0:
        return False

    ratio = cjk_count / total_len

    # Thresholds:
    # If we have more than 20 CJK chars and they make up > 5% of the text, it's likely Mojibake.
    if cjk_count > 20 and ratio > 0.05:
        logger.warning(f"Mojibake detected! CJK Count: {cjk_count}, Ratio: {ratio:.4f}")
        return True

    return False
