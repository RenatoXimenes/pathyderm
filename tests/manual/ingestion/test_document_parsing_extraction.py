import re

mock_doc = {
    "body": {
        "content": [
            {
                "startIndex": 1,
                "endIndex": 18,
                "paragraph": {
                    "elements": [
                        {"startIndex": 1, "endIndex": 5, "textRun": {"content": "Olá "}},
                        {"startIndex": 5, "endIndex": 7, "textRun": {"content": "[["}},
                        {"startIndex": 7, "endIndex": 11, "textRun": {"content": "IF:v"}},
                        {"startIndex": 11, "endIndex": 18, "textRun": {"content": "ar_1]]\n"}},
                    ]
                },
            },
            {
                "startIndex": 18,
                "endIndex": 35,
                "table": {
                    "tableRows": [
                        {
                            "tableCells": [
                                {
                                    "content": [
                                        {
                                            "startIndex": 20,
                                            "endIndex": 34,
                                            "paragraph": {
                                                "elements": [
                                                    {
                                                        "startIndex": 20,
                                                        "endIndex": 34,
                                                        "textRun": {"content": "[[/IF:var_1]]\n"},
                                                    }
                                                ]
                                            },
                                        }
                                    ]
                                }
                            ]
                        }
                    ]
                },
            },
        ]
    }
}


def extract_text_and_indices(element, text_pieces):
    if "paragraph" in element:
        for p_elem in element["paragraph"].get("elements", []):
            if "textRun" in p_elem:
                text_pieces.append((p_elem["textRun"]["content"], p_elem.get("startIndex")))
    elif "table" in element:
        for row in element["table"].get("tableRows", []):
            for cell in row.get("tableCells", []):
                for cell_elem in cell.get("content", []):
                    extract_text_and_indices(cell_elem, text_pieces)
    # Could also have 'tableOfContents', 'sectionBreak' but they rarely contain variable text


text_pieces = []
for elem in mock_doc.get("body", {}).get("content", []):
    extract_text_and_indices(elem, text_pieces)

full_text = ""
index_map = []
for content, start_idx in text_pieces:
    if start_idx is None:
        continue
    for i, char in enumerate(content):
        full_text += char
        index_map.append(start_idx + i)

print("Full text repr:", repr(full_text))

for match in re.finditer(r"\[\[IF:([A-Za-z0-9_-]+)\]\]", full_text):
    var_name = match.group(1)
    doc_start_idx = index_map[match.start()]
    doc_end_idx = index_map[match.end() - 1] + 1
    print(f"Found START IF for {var_name} at index {doc_start_idx} to {doc_end_idx}")

for match in re.finditer(r"\[\[\/IF:([A-Za-z0-9_-]+)\]\]", full_text):
    var_name = match.group(1)
    doc_start_idx = index_map[match.start()]
    doc_end_idx = index_map[match.end() - 1] + 1
    print(f"Found END IF for {var_name} at index {doc_start_idx} to {doc_end_idx}")
