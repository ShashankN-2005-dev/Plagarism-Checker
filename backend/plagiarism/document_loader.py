"""Extract plain text from many document types.

Supported: .docx .pdf .txt .md .rtf .html/.htm .odt .pptx
(Legacy .doc and scanned/image-only PDFs are not supported; see README.)
"""
import io
import os
import re
import zipfile
from html.parser import HTMLParser
from typing import BinaryIO, Union

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

# File types the app accepts. The file extension decides which reader function is used.
SUPPORTED_EXTENSIONS = ("docx", "pdf", "txt", "md", "rtf", "html", "htm", "odt", "pptx")
# Safety limit so a malicious .odt file cannot use up all memory (zip-bomb protection).
_MAX_XML_BYTES = 50 * 1024 * 1024


# One error type for every 'could not read this file' problem, so the app can show a
# friendly message instead of crashing.
class DocumentLoadError(Exception):
    """Raised when a file cannot be read or contains no extractable text."""


# ----------------------------------------------------------------- helpers
# Turn whatever we receive (a path, an uploaded file, a file object) into raw bytes.
def _read_bytes(source: Union[str, BinaryIO]) -> bytes:
    if isinstance(source, (str, os.PathLike)):
        with open(source, "rb") as fh:
            return fh.read()
    if hasattr(source, "getvalue"):
        return source.getvalue()
    if hasattr(source, "seek"):
        source.seek(0)
    return source.read()


# PDFs and text files often break lines in the middle of a sentence.
# This joins those lines back into proper paragraphs before sentence splitting.
def _reflow(text: str) -> str:
    """Join hard-wrapped lines into paragraphs (blank line = paragraph break)."""
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)          # de-hyphenate line breaks
    paragraphs = re.split(r"\n\s*\n", text)
    return "\n".join(re.sub(r"\s*\n\s*", " ", p).strip() for p in paragraphs if p.strip())


# ----------------------------------------------------------------- loaders
# Word (.docx): read paragraphs and table cells in the order they appear in the document.
def _load_docx(data: bytes) -> str:
    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentLoadError(
            "Could not open the file as a .docx document. "
            "Make sure it is a real Word (.docx) file, not .doc or a renamed file.") from exc
    lines = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = Paragraph(child, doc).text.strip()
            if text:
                lines.append(text)
        elif tag == "tbl":
            for row in Table(child, doc).rows:
                previous = None
                for cell in row.cells:
                    text = cell.text.strip()
                    if text and text != previous:      # merged cells repeat their text
                        lines.append(text)
                    previous = text
    return "\n".join(lines)


# PDF: pypdf reads the text layer. Scanned PDFs have no text layer, so they return nothing.
def _load_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentLoadError("This PDF is password-protected. Remove the password and try again.")
        pages = [(page.extract_text() or "") for page in reader.pages]
    except DocumentLoadError:
        raise
    except Exception as exc:
        raise DocumentLoadError("Could not read this PDF. The file may be corrupted.") from exc
    return _reflow("\n\n".join(pages))


# Plain text / Markdown: try several encodings because Windows files are not always UTF-8.
def _load_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
    else:  # pragma: no cover - latin-1 never fails
        text = data.decode("utf-8", errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _reflow(text) if "\n\n" in text else text


# Small HTML-to-text converter built on Python's standard library. Ignores <script> and <style>.
class _HTMLText(HTMLParser):
    _BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
              "section", "article", "blockquote", "table", "ul", "ol"}
    _SKIP = {"script", "style", "head", "noscript"}

    def __init__(self):
        super().__init__()
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skip += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


# HTML / HTM: strip the tags and keep the visible text, one line per block element.
def _load_html(data: bytes) -> str:
    parser = _HTMLText()
    parser.feed(_load_text_raw(data))
    return "\n".join(re.sub(r"[ \t]+", " ", ln).strip()
                     for ln in "".join(parser.parts).split("\n") if ln.strip())


def _load_text_raw(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("utf-8", errors="replace")


# Rich Text Format: the striprtf library removes the formatting codes.
def _load_rtf(data: bytes) -> str:
    try:
        from striprtf.striprtf import rtf_to_text
        return rtf_to_text(_load_text_raw(data))
    except Exception as exc:
        raise DocumentLoadError("Could not read this RTF file.") from exc


# OpenDocument text (LibreOffice/OpenOffice): the text lives in content.xml inside a zip file.
def _load_odt(data: bytes) -> str:
    try:
        from defusedxml import ElementTree as ET
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            info = zf.getinfo("content.xml")
            if info.file_size > _MAX_XML_BYTES:
                raise DocumentLoadError("This ODT file is too large to read safely.")
            root = ET.fromstring(zf.read("content.xml"))
    except DocumentLoadError:
        raise
    except Exception as exc:
        raise DocumentLoadError("Could not read this file as an OpenDocument (.odt) text file.") from exc
    lines = []
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] in ("p", "h"):
            text = "".join(el.itertext()).strip()
            if text:
                lines.append(text)
    return "\n".join(lines)


# PowerPoint: collect text from every shape and table on every slide.
def _load_pptx(data: bytes) -> str:
    try:
        from pptx import Presentation
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise DocumentLoadError("Could not read this file as a PowerPoint (.pptx) presentation.") from exc
    lines = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    text = "".join(run.text for run in para.runs).strip()
                    if text:
                        lines.append(text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        if cell.text.strip():
                            lines.append(cell.text.strip())
    return "\n".join(lines)


# Lookup table: extension -> reader function. To support a new format, write a reader
# and add one line here (and add the extension to SUPPORTED_EXTENSIONS).
_LOADERS = {"docx": _load_docx, "pdf": _load_pdf, "txt": _load_text, "md": _load_text,
            "rtf": _load_rtf, "html": _load_html, "htm": _load_html,
            "odt": _load_odt, "pptx": _load_pptx}


# ----------------------------------------------------------------- public API
# Main entry point used by the app. Returns the document's text or raises DocumentLoadError.
def load_document(source: Union[str, BinaryIO], filename: str = "") -> str:
    """Return the text of a supported document. `filename` decides the format
    (defaults to the path when `source` is a path)."""
    name = filename or (source if isinstance(source, str) else getattr(source, "name", ""))
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    # Old .doc is a binary format we cannot read reliably, so ask the user to convert it.
    if ext == "doc":
        raise DocumentLoadError("Legacy .doc files are not supported. "
                                "Open it in Word and use Save As > .docx, then upload again.")
    if ext not in _LOADERS:
        raise DocumentLoadError(f"Unsupported file type '.{ext}'. Supported types: "
                                + ", ".join("." + e for e in SUPPORTED_EXTENSIONS) + ".")
    # Run the reader that matches the file type.
    text = _LOADERS[ext](_read_bytes(source))
    # Nothing was extracted (for example a scanned PDF). Fail with a clear message
    # instead of comparing empty text.
    if not text.strip():
        hint = (" It may be a scanned or image-only PDF; this tool cannot read images (no OCR)."
                if ext == "pdf" else "")
        raise DocumentLoadError(f"No readable text was found in '{name or 'the file'}'.{hint}")
    return text


# Kept so older code and tests that call load_docx_text() still work.
def load_docx_text(source: Union[str, BinaryIO]) -> str:
    """Backward-compatible helper: read a .docx file."""
    return _load_docx(_read_bytes(source))
