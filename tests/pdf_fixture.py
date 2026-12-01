"""Build small, real PDFs for the import tests.

The tests must not depend on a sample file on one machine, so the PDFs are
assembled here with pypdf itself: a page, a Helvetica font and one text line per
row. `make_blank_pdf` is the "scanner wrote an image, no text" case.
"""

from __future__ import annotations

import io

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def text_pdf(lines: list[str], *, width: float = 612, height: float = 792) -> bytes:
    """A one-page PDF whose text is selectable, one line per entry in `lines`."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=width, height=height)

    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )

    ops = ["BT", "/F1 10 Tf", "14 TL", "1 0 0 1 40 750 Tm"]
    for index, line in enumerate(lines):
        if index:
            ops.append("0 -14 Td")
        ops.append(f"({_escape(line)}) Tj")
    ops.append("ET")

    stream = DecodedStreamObject()
    stream.set_data("\n".join(ops).encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)

    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def blank_pdf() -> bytes:
    """A one-page PDF with no text, like a scan or a screenshot."""
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
