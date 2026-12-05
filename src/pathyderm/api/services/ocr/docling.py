import logging

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import (
    AcceleratorDevice,
    AcceleratorOptions,
    EasyOcrOptions,
    PdfPipelineOptions,
    RapidOcrOptions,
)
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc.labels import DocItemLabel

logger = logging.getLogger("PathRAG")


def get_docling_converter(ocr_engine: str = "rapid"):
    """
    Configures and returns a DocumentConverter instance with:
    - dlparse_v4 backend for PDFs
    - Selected OCR engine (RapidOCR or EasyOCR)
    """
    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = True

    if ocr_engine == "easy":
        # EasyOCR configuration
        pipeline_options.ocr_options = EasyOcrOptions(lang=["pt", "en"])
    else:
        # RapidOCR configuration (Default)
        pipeline_options.ocr_options = RapidOcrOptions(lang=["pt"], force_full_page_ocr=False)

    pipeline_options.do_table_structure = True
    pipeline_options.table_structure_options.do_cell_matching = True

    # Force CPU usage
    pipeline_options.accelerator_options = AcceleratorOptions(
        num_threads=4, device=AcceleratorDevice.CPU
    )

    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)}
    )


def patch_tables(doc):
    """
    Patches TableItem instances in the document to export as HTML instead of Markdown.
    This improves table rendering in the final output.
    """
    try:
        from docling_core.types.doc.document import TableItem, TextItem

        items_to_replace = []
        for item, _level in doc.iterate_items():
            if isinstance(item, TableItem):
                # Convert table to HTML
                html_content = item.export_to_html(doc=doc)
                # Create a TextItem with the HTML content to replace the table
                new_item = TextItem(
                    self_ref=item.self_ref, text=html_content, label="text", orig="N/A"
                )
                items_to_replace.append((item, new_item))

        # Apply replacements
        for old_item, new_item in items_to_replace:
            doc.replace_item(old_item=old_item, new_item=new_item)

    except Exception as e:
        logger.error(f"Failed to patch tables: {e}")
    return doc


def promote_headers_footers(doc):
    """
    Promotes PAGE_HEADER and PAGE_FOOTER items from 'furniture' layer to 'body' layer.
    This ensures they are included in the markdown export when exclusion is disabled.
    """
    try:
        count_modified = 0
        # Iterate directly over doc.texts as iterate_items() might skip furniture
        for item in doc.texts:
            if (
                item.label in [DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER]
                and hasattr(item, "content_layer")
                and item.content_layer == "furniture"
            ):
                item.content_layer = "body"
                count_modified += 1

        if count_modified > 0:
            logger.info(f"Promoted {count_modified} header/footer items to body layer.")

    except Exception as e:
        logger.error(f"Failed to promote headers/footers: {e}")
    return doc
