from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc.document import PictureItem, TextItem
from docling_core.types.doc.labels import DocItemLabel


def test_replace(file_path):
    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = True
    pipeline_options.ocr_options = RapidOcrOptions(force_full_page_ocr=False)
    pipeline_options.do_table_structure = True

    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)}
    )

    print(f"Converting {file_path}...")
    result = converter.convert(file_path)
    doc = result.document

    print("\n--- Before Replacement ---")
    items_to_replace = []
    for item, _level in doc.iterate_items():
        if isinstance(item, PictureItem):
            print(f"Found PictureItem: {item.label}")
            items_to_replace.append(item)

    for item in items_to_replace:
        # Try to replace
        new_item = TextItem(
            text="REPLACED_TEXT",
            label=DocItemLabel.TEXT,
            prov=item.prov,
            self_ref=item.self_ref,
            orig="REPLACED_TEXT",
        )

        try:
            print("Attempting replacement...")
            doc.replace_item(old_item=item, new_item=new_item)
            print("Replacement call successful.")
        except Exception as e:
            print(f"Replacement failed: {e}")

    print("\n--- After Replacement ---")
    # Check if it's gone
    found_replaced = False
    for item, _level in doc.iterate_items():
        if isinstance(item, TextItem) and item.text == "REPLACED_TEXT":
            print("Found REPLACED_TEXT!")
            found_replaced = True
        elif isinstance(item, PictureItem):
            print("Found PictureItem (should be gone if replaced)")

    if found_replaced:
        print("SUCCESS: Item replaced.")
    else:
        print("FAILURE: Item not replaced.")


if __name__ == "__main__":
    test_replace("teste_tabela.pdf")
