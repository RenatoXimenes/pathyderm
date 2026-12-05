import re
from difflib import SequenceMatcher

LINE_MARKER_REGEX = re.compile(r"\[ln:(\d+)\]")


def normalize_and_map(text: str):
    nc_chars = []
    index_map = []
    text = text.lower()

    in_marker = False
    in_whitespace = False
    i = 0
    while i < len(text):
        if text[i : i + 4] == "[ln:":
            # Skip until closing bracket
            idx_close = text.find("]", i)
            if idx_close != -1:
                i = idx_close + 1
                continue

        c = text[i]
        if c.isspace():
            if not in_whitespace:
                nc_chars.append(" ")
                index_map.append(i)
                in_whitespace = True
        else:
            in_whitespace = False
            if c == "<":
                idx_close = text.find(">", i)
                if idx_close != -1:
                    i = idx_close + 1
                    continue
            nc_chars.append(c)
            index_map.append(i)
        i += 1
    return "".join(nc_chars), index_map


def find_specific_lines(context: str, doc_content: str):
    if not context or not doc_content:
        return None, None

    nc, _ = normalize_and_map(context)
    dc, index_map = normalize_and_map(doc_content)

    seq = SequenceMatcher(None, dc, nc)
    match = seq.find_longest_match(0, len(dc), 0, len(nc))
    print(f"Match: {match}, Text: '{dc[match.a : match.a + match.size]}'")

    if match.size < 10:
        return None, None

    start_norm = match.a
    end_norm = match.a + match.size - 1

    if start_norm >= len(index_map):
        return None, None

    start_orig = index_map[start_norm]
    end_orig = index_map[end_norm] if end_norm < len(index_map) else index_map[-1]

    content_before = doc_content[:start_orig]
    markers_before = LINE_MARKER_REGEX.findall(content_before)
    min_line = int(markers_before[-1]) if markers_before else None

    content_during = doc_content[: end_orig + 1]
    markers_during = LINE_MARKER_REGEX.findall(content_during)
    max_line = int(markers_during[-1]) if markers_during else min_line

    return min_line, max_line


content = "Header info \n[ln:15] The plaintiff worked at the hospital \n[ln:16] since 2010. She was a nurse. \n[ln:17] She was fired in 2020."
ctx = "The plaintiff worked at the hospital since 2010. She was a nurse."
print("Result:", find_specific_lines(ctx, content))
