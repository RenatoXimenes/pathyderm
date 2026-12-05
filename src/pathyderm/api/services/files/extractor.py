import logging
import os
import tempfile

import docx2txt
import fitz  # PyMuPDF
import openpyxl
import pdfplumber

# Additional libraries for file processing
import PyPDF2
from bs4 import BeautifulSoup
from docling_core.types.doc.labels import DocItemLabel
from ebooklib import epub
from fastapi import UploadFile
from odf import teletype
from odf.opendocument import load as load_odf
from pdf2image import pdfinfo_from_path
from pptx import Presentation
from striprtf.striprtf import rtf_to_text

from ..ocr.docling import get_docling_converter, patch_tables, promote_headers_footers
from ..ocr.glmocr import process_full_document_with_glmocr
from ..ocr.olmocr import process_full_document_with_olmocr, process_visual_regions
from ..ocr.utils import is_mojibake

logger = logging.getLogger("PathRAG")


def export_doc_with_page_markers(doc, num_pages: int, exclude_headers_footers: bool) -> str:
    """Exports a Docling document to Markdown, preserving page boundaries with markers."""
    full_text = ""
    allowed_labels = None
    if exclude_headers_footers:
        allowed_labels = {
            label
            for label in DocItemLabel
            if label not in [DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER]
        }
    else:
        doc = promote_headers_footers(doc)

    for page_num in range(1, num_pages + 1):
        if allowed_labels:
            page_text = doc.export_to_markdown(
                labels=allowed_labels, escape_html=False, page_no=page_num
            )
        else:
            page_text = doc.export_to_markdown(escape_html=False, page_no=page_num)

        if page_text.strip():
            full_text += f"\n\n<!-- Page {page_num} -->\n{page_text}"

    return full_text


def extract_with_pdfplumber(file_path: str) -> tuple[str, int]:
    """
    Extracts text from a PDF using pdfplumber.
    Used as a fallback when Docling/RapidOCR fails or produces Mojibake.
    Returns (text, page_count).
    """
    logger.info(f"Fallback: Extracting text with pdfplumber from {file_path}")
    full_text = ""
    page_count = 0
    try:
        with pdfplumber.open(file_path) as pdf:
            page_count = len(pdf.pages)
            for i, page in enumerate(pdf.pages):
                text = page.extract_text()
                if text:
                    full_text += f"\n\n<!-- Page {i + 1} -->\n{text}"
    except Exception as e:
        logger.error(f"pdfplumber extraction failed: {e}")
        return "", 0

    return full_text, page_count


def extract_with_pymupdf(file_path: str) -> tuple[str, int]:
    """
    Extracts text from a PDF using PyMuPDF (fitz).
    Fastest method for native text PDFs.
    Returns (text, page_count).
    """
    logger.info(f"Extracting text with PyMuPDF from {file_path}")
    full_text = ""
    page_count = 0
    try:
        doc = fitz.open(file_path)
        page_count = len(doc)
        for i, page in enumerate(doc):
            text = page.get_text()
            if text and text.strip():
                full_text += f"\n\n<!-- Page {i + 1} -->\n{text}"
        doc.close()
    except Exception as e:
        logger.error(f"PyMuPDF extraction failed: {e}")
        return "", 0

    return full_text, page_count


async def extract_text_from_file(
    file: UploadFile,
    extraction_engine: str = "docling",
    deepinfra_api_key: str | None = None,
    zai_api_key: str | None = None,
    olmocr_safety_enabled: bool = True,
    olmocr_max_pages: int = 10,
    exclude_headers_footers: bool = False,
    allow_pymupdf_fallback: bool = False,
) -> tuple[str, list[tuple[int, int, int]] | None, str, int, int, int]:
    """
    Extract text from an uploaded file.
    Uses Docling (Rapid/Easy) or OlmOCR for supported rich document formats.
    Returns (content, page_map, extraction_method, api_image_count, cached_image_count, page_count).
    """
    filename = file.filename
    extension = os.path.splitext(filename)[1].lower()

    # Define plain text file extensions that don't need complex parsing
    plain_text_ext = [
        ".txt",
        ".md",
        ".tex",
        ".csv",
        ".json",
        ".xml",
        ".yaml",
        ".yml",
        ".log",
        ".conf",
        ".ini",
        ".properties",
        ".sql",
        ".bat",
        ".sh",
        ".c",
        ".cpp",
        ".py",
        ".java",
        ".js",
        ".ts",
        ".swift",
        ".go",
        ".rb",
        ".php",
        ".css",
        ".scss",
        ".less",
    ]

    # Handle plain text files directly for speed/simplicity
    if extension in plain_text_ext:
        try:
            await file.seek(0)
            content_bytes = await file.read()
            content = content_bytes.decode("utf-8", errors="ignore").replace("\x00", "")
            return content, None, "text", 0, 0, 1
        except Exception as e:
            logger.error(f"Error reading plain text file: {e}")
            pass

    # Create a temporary file to process
    # Need to read content first since UploadFile handles async reads
    await file.seek(0)

    with tempfile.NamedTemporaryFile(delete=False, suffix=extension) as tmp:
        # FastAPI UploadFile.read() is async
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        # Supported extensions for Docling
        docling_supported = [".pdf", ".docx", ".pptx", ".html", ".xml"]

        # Pre-check for OlmOCR safety limit to allow correct fallback
        if (
            extension == ".pdf"
            and extraction_engine in ["olmocr", "olmocr_only"]
            and olmocr_safety_enabled
        ):
            try:
                info = pdfinfo_from_path(tmp_path)
                page_count = info["Pages"]
                if page_count > olmocr_max_pages:
                    logger.warning(
                        f"⚠️ Safety Limit Exceeded: Document has {page_count} pages (Limit: {olmocr_max_pages}). Falling back to Docling (RapidOCR)."
                    )
                    extraction_engine = "docling_rapid"
            except Exception as e:
                logger.error(f"Failed to check page count: {e}")

        if extension in docling_supported:
            logger.info(f"Processing {filename} with Docling (Engine: {extraction_engine})...")

            # 1. OlmOCR (Advanced Hybrid)
            if extraction_engine == "olmocr" and deepinfra_api_key and extension == ".pdf":
                logger.info(f"Using Advanced Hybrid OCR (Docling + OlmOCR) for {filename}")

                # Use RapidOCR for structural parse (fast)
                converter = get_docling_converter(ocr_engine="rapid")
                result = converter.convert(tmp_path)
                doc = result.document

                # Visual Region Extraction & Injection
                doc, api_count, cache_count = await process_visual_regions(
                    doc, tmp_path, deepinfra_api_key
                )

                doc = patch_tables(doc)

                # Export to markdown with optional header/footer exclusion
                num_pages = len(result.pages)
                text = export_doc_with_page_markers(doc, num_pages, exclude_headers_footers)

                # Check for Mojibake
                if is_mojibake(text):
                    fallback_text, fallback_pages = extract_with_pdfplumber(tmp_path)
                    if fallback_text:
                        return (
                            fallback_text.replace("\x00", ""),
                            None,
                            "pdfplumber_fallback",
                            0,
                            0,
                            fallback_pages,
                        )

                return (
                    text.replace("\x00", ""),
                    None,
                    "hybrid",
                    api_count,
                    cache_count,
                    num_pages,
                )

            # 2. Pure OlmOCR (Full Page VLM)
            elif extraction_engine == "olmocr_only" and deepinfra_api_key and extension == ".pdf":
                use_olmocr = True
                if olmocr_safety_enabled:
                    try:
                        info = pdfinfo_from_path(tmp_path)
                        page_count = info["Pages"]
                        if page_count > olmocr_max_pages:
                            logger.warning(
                                f"⚠️ Safety Limit Exceeded: Document has {page_count} pages (Limit: {olmocr_max_pages}). Falling back to Docling (RapidOCR)."
                            )
                            use_olmocr = False
                    except Exception as e:
                        logger.error(f"Failed to check page count: {e}")

                if use_olmocr:
                    logger.info(f"Using Pure OlmOCR (Full Page VLM) for {filename}")
                    (
                        text,
                        page_map,
                        api_count,
                        cache_count,
                    ) = await process_full_document_with_olmocr(tmp_path, deepinfra_api_key)
                    num_pages = api_count + cache_count
                    return (
                        text.replace("\x00", ""),
                        page_map,
                        "olmocr_only",
                        api_count,
                        cache_count,
                        num_pages,
                    )

            # 3. Docling + EasyOCR
            elif extraction_engine == "docling_easy":
                logger.info(f"Using Docling + EasyOCR for {filename}")
                converter = get_docling_converter(ocr_engine="easy")
                result = converter.convert(tmp_path)
                doc = patch_tables(result.document)

                num_pages = len(result.pages)
                text = export_doc_with_page_markers(doc, num_pages, exclude_headers_footers)

                # Check for Mojibake
                if is_mojibake(text):
                    fallback_text, fallback_pages = extract_with_pdfplumber(tmp_path)
                    if fallback_text:
                        return (
                            fallback_text.replace("\x00", ""),
                            None,
                            "pdfplumber_fallback",
                            0,
                            0,
                            fallback_pages,
                        )

                return text.replace("\x00", ""), None, "docling_easy", 0, 0, num_pages

            # 4. GLM-OCR / Z.AI (Full Page Layout Parsing)
            elif extraction_engine == "glm_ocr" and zai_api_key and extension == ".pdf":
                logger.info(f"Using GLM-OCR (Z.AI Layout Parsing) for {filename}")
                (
                    text,
                    page_map,
                    api_count,
                    cache_count,
                ) = await process_full_document_with_glmocr(tmp_path, zai_api_key)
                num_pages = api_count + cache_count
                return (
                    text.replace("\x00", ""),
                    page_map,
                    "glm_ocr",
                    api_count,
                    cache_count,
                    num_pages,
                )

            # 5. Pure PyMuPDF (Fastest, Native Text)
            elif extraction_engine == "pymupdf" and extension == ".pdf":
                logger.info(f"Using Pure PyMuPDF for {filename}")
                text, num_pages = extract_with_pymupdf(tmp_path)
                return text.replace("\x00", ""), None, "pymupdf", 0, 0, num_pages

            # 5. Docling + RapidOCR (Default)
            else:
                # Use PyMuPDF FIRST for all native PDFs to guarantee exact page numbers
                # Skip this fallback if the user explicitly requested 'docling_rapid' or unchecked 'allow_pymupdf_fallback'
                if (
                    extension == ".pdf"
                    and extraction_engine != "docling_rapid"
                    and allow_pymupdf_fallback
                ):
                    try:
                        pymupdf_text, pymupdf_pages = extract_with_pymupdf(tmp_path)
                        # We use PyMuPDF directly if it succeeds and extracts ANY text,
                        # because it guarantees 100% correct page mapping versus Docling.
                        # We use a higher threshold (min 200 chars) to prevent garbage OCR layers from tricking it.
                        min_chars = max(200, pymupdf_pages * 25)
                        if len(pymupdf_text.strip()) > min_chars:
                            logger.info(
                                f"Using PyMuPDF for {filename} (Native PDF detected, preferring for accurate page numbers)"
                            )
                            return (
                                pymupdf_text.replace("\x00", ""),
                                None,
                                "pymupdf",
                                0,
                                0,
                                pymupdf_pages,
                            )
                    except Exception as e:
                        logger.warning(f"PyMuPDF pre-check failed: {e}. Falling back to Docling.")

                logger.info(f"Using Docling + RapidOCR for {filename}")
                converter = get_docling_converter(ocr_engine="rapid")
                result = converter.convert(tmp_path)
                doc = patch_tables(result.document)

                num_pages = len(result.pages)
                text = export_doc_with_page_markers(doc, num_pages, exclude_headers_footers)

                if is_mojibake(text):
                    fallback_text, fallback_pages = extract_with_pdfplumber(tmp_path)
                    if fallback_text:
                        return (
                            fallback_text.replace("\x00", ""),
                            None,
                            "pdfplumber_fallback",
                            0,
                            0,
                            fallback_pages,
                        )

                return text.replace("\x00", ""), None, "docling_rapid", 0, 0, num_pages

        # Fallback for other formats (using specialized libraries)
        if extension == ".pdf":
            reader = PyPDF2.PdfReader(tmp_path)
            text = ""
            for i, page in enumerate(reader.pages):
                page_text = page.extract_text()
                if page_text and page_text.strip():
                    text += f"\n\n<!-- Page {i + 1} -->\n{page_text}"
            return text.replace("\x00", ""), None, "pypdf2", 0, 0, len(reader.pages)

        elif extension == ".docx":
            text = docx2txt.process(tmp_path)
            return text.replace("\x00", ""), None, "docx2txt", 0, 0, 0

        elif extension == ".pptx":
            prs = Presentation(tmp_path)
            text = ""
            for i, slide in enumerate(prs.slides):
                slide_text = ""
                for shape in slide.shapes:
                    if hasattr(shape, "text"):
                        slide_text += shape.text + "\n"
                if slide_text.strip():
                    text += f"\n\n<!-- Page {i + 1} -->\n{slide_text}"
            return text.replace("\x00", ""), None, "python-pptx", 0, 0, len(prs.slides)

        elif extension == ".xlsx":
            wb = openpyxl.load_workbook(tmp_path)
            text = ""
            for i, sheet in enumerate(wb.sheetnames):
                ws = wb[sheet]
                sheet_text = ""
                for row in ws.iter_rows(values_only=True):
                    sheet_text += " ".join([str(cell) for cell in row if cell is not None]) + "\n"
                if sheet_text.strip():
                    text += f"\n\n<!-- Page {i + 1} -->\n{sheet_text}"
            return text.replace("\x00", ""), None, "openpyxl", 0, 0, len(wb.sheetnames)

        elif extension == ".rtf":
            with open(tmp_path) as f:
                rtf_content = f.read()
                text = rtf_to_text(rtf_content)
            return text.replace("\x00", ""), None, "striprtf", 0, 0, 0

        elif extension == ".odt":
            textdoc = load_odf(tmp_path)
            allparas = textdoc.getElementsByType(teletype.P)
            text = ""
            for p in allparas:
                text += teletype.extractText(p) + "\n"
            return text.replace("\x00", ""), None, "odfpy", 0, 0, 0

        elif extension == ".epub":
            book = epub.read_epub(tmp_path)
            text = ""
            for item in book.get_items():
                if item.get_type() == epub.ITEM_DOCUMENT:
                    soup = BeautifulSoup(item.get_content(), "html.parser")
                    text += soup.get_text() + "\n"
            return text.replace("\x00", ""), None, "ebooklib", 0, 0, 0

        else:
            # Generic fallback if nothing matches
            return f"Unsupported file format: {extension}", None, "error", 0, 0, 0

    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
