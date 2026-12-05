import sys

import fitz


def test_pdf(filepath):
    print(f"Testing {filepath}")
    try:
        doc = fitz.open(filepath)
        print(f"Number of pages: {len(doc)}")
        for i in range(min(2, len(doc))):
            page = doc[i]
            text = page.get_text()
            print(f"Page {i + 1} text length: {len(text.strip())}")
            print(f"Page {i + 1} snippet: {text.strip()[:100]!r}")
    except Exception as e:
        print(f"Error: {e}")


if len(sys.argv) > 1:
    for arg in sys.argv[1:]:
        test_pdf(arg)
else:
    import glob

    pdfs = glob.glob("examples/*Notice*.pdf")
    for pdf in pdfs:
        test_pdf(pdf)
