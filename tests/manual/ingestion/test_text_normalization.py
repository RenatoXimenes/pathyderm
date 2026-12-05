import re


def normalize_for_embedding(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"[\u200b\u200c\u200d\uFEFF]", "", text)
    text = re.sub(r"[^\x20-\x7E\n\r\t\u00A0-\uD7FF\uF900-\uFDCF\uFDF0-\uFFEF]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


CONTENT = """# Page 1

PROCURAÇÃO

OUTORGANTE: SDB COMÉRCIO DE ALIMENTOS LTDA...
"""


def test_normalization_and_regex():
    print(f"Original content:\n{CONTENT!r}")
    normalized = normalize_for_embedding(CONTENT)
    print(f"\nNormalized content:\n{normalized!r}")

    page_pattern = re.compile(r"(?i)#\s*Page\s*(\d+)")

    if page_pattern.search(normalized):
        print("\nSUCCESS: Marker found in normalized content.")
        parts = page_pattern.split(normalized)
        print(f"Split parts: {parts}")
    else:
        print("\nFAIL: Marker NOT found in normalized content.")


if __name__ == "__main__":
    test_normalization_and_regex()
