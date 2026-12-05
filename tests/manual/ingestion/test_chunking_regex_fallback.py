import re


# Mock functions to simulate operate.py dependencies
def encode_string_by_tiktoken(content, model_name="gpt-4o"):
    return [1] * len(content)  # Mock: 1 token per char


def decode_tokens_by_tiktoken(tokens, model_name="gpt-4o"):
    return "x" * len(tokens)  # Mock


# The function to test (copied and adapted from operate.py with new regex)
def chunking_test(content):
    # Check for Page markers (case insensitive, flexible whitespace)
    page_pattern = re.compile(r"(?i)#\s*Page\s*(\d+)")

    print(f"Testing content: '{content}'")

    if not page_pattern.search(content):
        print("No markers found.")
        return

    parts = page_pattern.split(content)
    print(f"Split parts: {parts}")

    clean_content = ""
    page_map = []

    if parts[0].strip():
        start_idx = len(clean_content)
        clean_content += parts[0]
        end_idx = len(clean_content)
        page_map.append((start_idx, end_idx, 1))

    i = 1
    while i < len(parts):
        page_num = int(parts[i])
        page_text = parts[i + 1]

        start_idx = len(clean_content)
        clean_content += page_text
        end_idx = len(clean_content)
        page_map.append((start_idx, end_idx, page_num))

        i += 2

    print(f"Clean content: '{clean_content}'")
    print(f"Page map: {page_map}")

    # Verify no markers in clean_content
    if page_pattern.search(clean_content):
        print("FAIL: Markers still present in clean_content")
    else:
        print("SUCCESS: Clean content has no markers")


# Test cases
content1 = "Intro text\n\n# Page 1\n\nPage 1 content.\n\n# Page 2\n\nPage 2 content."
content2 = "Intro\n# PAGE 1\nContent 1\n# page 2\nContent 2"
content3 = "Start\n#  Page  10 \nContent 10"

print("--- Test 1 ---")
chunking_test(content1)
print("\n--- Test 2 ---")
chunking_test(content2)
print("\n--- Test 3 ---")
chunking_test(content3)
