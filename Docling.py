import argparse
from pathlib import Path

from docling.document_converter import DocumentConverter


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert a PDF to Markdown with Docling.")
    parser.add_argument("--pdf", default="input.pdf", help="Input PDF path.")
    parser.add_argument("--output", default=None, help="Output Markdown path. Default: <pdf_stem>.md")
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    output_path = Path(args.output) if args.output else pdf_path.with_suffix(".md")

    converter = DocumentConverter()
    result = converter.convert(str(pdf_path))
    markdown = result.document.export_to_markdown()

    output_path.write_text(markdown, encoding="utf-8")
    print(f"Wrote {output_path}")
    print(markdown[:3000])


if __name__ == "__main__":
    main()
