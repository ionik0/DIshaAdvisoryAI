"""Reads the visible text of a founder's file: PDF (pypdf), DOCX (python-docx), TXT, CSV, and
JPG or PNG pictures. Scanned PDF pages and pictures are read by OCR (English letters only).

Files are untrusted. The type is checked from the first bytes, not only the name; PDFs over the
page limit, locked PDFs, DOCX files that unpack too large (ZIP bombs) and pictures with too many
pixels (image bombs) are refused; hidden DOCX text is skipped; web links are replaced, so nothing
in a stored passage points anywhere. Table rows (CSV and DOCX) come out as "cell | cell", one
row per line, so the personal-detail remover can hide whole name or phone columns.
"""

from __future__ import annotations

import csv
import io
import re
import threading
import zipfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

import docx
import pypdfium2 as pdfium
from docx.document import Document
from PIL import Image, ImageOps
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.ports import DocumentError, DocumentReader

MAX_PAGES = 25  # PDF pages (decided 2026-12-19)
MAX_CHARS = 75_000  # about 25 pages of text, for files that have no pages (DOCX, TXT, CSV)
MAX_DOCX_UNPACKED = 50_000_000  # a 10 MB DOCX never unpacks to more than this honestly
MAX_DOCX_PARTS = 2_000
MAX_PIXELS = 40_000_000  # far above any honest 10 MB photo or scan; more is an image bomb
OCR_LONG_SIDE = 2_000  # pixels: enough for printed text, keeps each page about 1-3 seconds
SCANNED_PAGE_CHARS = 20  # a PDF page with less real text than this is read by OCR
_MAGIC = {"pdf": b"%PDF-", "docx": b"PK\x03\x04",  # the first bytes of each file type
          "png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff"}
_PIL_FORMAT = {"png": "PNG", "jpg": "JPEG"}
# pdfium is not safe to use from two threads at once, and OCR is CPU-heavy: one page at a time.
_OCR_LOCK = threading.Lock()

_LINK = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_CONTROL = re.compile(  # control characters, and invisible ones used to hide text
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_SPACES = re.compile(r"[ \t]+")
_BLANK_LINES = re.compile(r"\n{3,}")


UNCLEAR = ("I can't read {what} because the text is blurry or the letters are irregular. "
           "Please upload it again with clear text.")
NO_TEXT_PICTURE = ("Pictures without text can't be read. "
                   "Please upload a picture that contains text.")


@dataclass(frozen=True)
class OcrReading:
    """What OCR made of one picture: the text, or why there is none it can trust."""

    status: Literal["ok", "unclear", "no_text"]
    text: str = ""


class PageOcr(ABC):
    """Reads the text in one picture (a scanned page or a photo)."""

    @abstractmethod
    def read(self, image: Image.Image) -> OcrReading:
        """Blocking (CPU work). Lines are separated by newlines."""


class FileReader(DocumentReader):
    def __init__(self, ocr: PageOcr | None = None) -> None:
        self._ocr = ocr  # None: scanned pages and pictures can't be read

    def read(self, kind: str, data: bytes) -> str:
        if kind == "pdf":
            text = self._pdf(data)
        elif kind == "docx":
            text = _docx(data)
        elif kind == "txt":
            text = _plain(data)
        elif kind == "csv":
            text = _csv(data)
        elif kind in _PIL_FORMAT:
            text = self._picture(kind, data)
        else:
            raise DocumentError("Only PDF, DOCX, TXT, CSV, JPG and PNG files can be read.")
        text = clean(text)
        if len(text) > MAX_CHARS:
            raise DocumentError("The file has too much text (about 25 pages at most).")
        if not text:
            raise DocumentError("No text was found in the file. Pages that are pictures without "
                                "text can't be read.")
        return text

    def _pdf(self, data: bytes) -> str:
        _check_type("pdf", data)
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise DocumentError("The PDF is password-protected. Upload an unlocked copy.")
            if len(reader.pages) > MAX_PAGES:
                raise DocumentError(f"The PDF has more than {MAX_PAGES} pages.")
            pages = [page.extract_text() or "" for page in reader.pages]
        except DocumentError:
            raise
        except (PdfReadError, ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
            raise DocumentError("The PDF could not be read. It may be damaged.") from exc
        scanned = [i for i, page in enumerate(pages) if len(page.strip()) < SCANNED_PAGE_CHARS]
        if scanned and self._ocr is not None:
            self._read_scanned_pages(data, scanned, pages)
        return "\n\n".join(pages)

    def _read_scanned_pages(self, data: bytes, scanned: list[int], pages: list[str]) -> None:
        """Each page with no real text is drawn as a picture and read by OCR, one at a time,
        so at most one page picture is in memory."""
        try:
            with _OCR_LOCK:
                document = pdfium.PdfDocument(data)
                try:
                    for index in scanned:
                        width, height = document[index].get_size()
                        if min(width, height) <= 0:
                            continue
                        scale = min(OCR_LONG_SIDE / max(width, height), 200 / 72)  # max 200 dpi
                        image = document[index].render(scale=scale).to_pil()
                        reading = self._ocr.read(image)
                        if reading.status == "unclear":
                            what = f"page {index + 1} of this file"
                            raise DocumentError(UNCLEAR.format(what=what))
                        pages[index] = reading.text  # a picture page with no text adds nothing
                finally:
                    document.close()
        except DocumentError:  # a ValueError too: must pass through, not become "damaged"
            raise
        except (pdfium.PdfiumError, IndexError, ValueError, OSError) as exc:
            raise DocumentError("The PDF could not be read. It may be damaged.") from exc

    def _picture(self, kind: str, data: bytes) -> str:
        _check_type(kind, data)
        if self._ocr is None:
            raise DocumentError("Text in pictures can't be read right now.")
        try:
            # Only the decoder for the stated type is allowed (no format guessing).
            with Image.open(io.BytesIO(data), formats=[_PIL_FORMAT[kind]]) as picture:
                if picture.width * picture.height > MAX_PIXELS:  # checked before decoding
                    raise DocumentError("The picture is too large.")
                image = ImageOps.exif_transpose(picture)  # phone photos store their rotation
                image = image.convert("RGB")
            image.thumbnail((OCR_LONG_SIDE, OCR_LONG_SIDE))
            with _OCR_LOCK:
                reading = self._ocr.read(image)
        except DocumentError:
            raise
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            raise DocumentError("The picture could not be read. It may be damaged.") from exc
        if reading.status == "unclear":
            raise DocumentError(UNCLEAR.format(what="this picture"))
        if reading.status == "no_text":
            raise DocumentError(NO_TEXT_PICTURE)
        return reading.text


def clean(text: str) -> str:
    """Links replaced, invisible and control characters removed, spacing tidied."""
    text = _LINK.sub("[link removed]", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = _CONTROL.sub("", text)
    text = "\n".join(_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", text).strip()


def _check_type(kind: str, data: bytes) -> None:
    if not data.startswith(_MAGIC[kind]):
        raise DocumentError(f"This is not a {kind.upper()} file.")


def _row(cells: list[str]) -> str:
    """One table row as "cell | cell". A "|" inside a cell becomes "/" so columns stay clear."""
    return " | ".join(" ".join(cell.replace("|", "/").split()) for cell in cells)


def _docx(data: bytes) -> str:
    _check_type("docx", data)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            parts = archive.infolist()
            if (len(parts) > MAX_DOCX_PARTS
                    or sum(part.file_size for part in parts) > MAX_DOCX_UNPACKED):
                raise DocumentError("The DOCX file is too large once unpacked.")
        document = docx.Document(io.BytesIO(data))
        return _docx_text(document)
    except DocumentError:
        raise
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as exc:
        raise DocumentError("The DOCX file could not be read. It may be damaged.") from exc


def _docx_text(document: Document) -> str:
    """Paragraphs, then each table (a blank line before it, header row first); runs marked
    hidden are left out."""
    lines = ["".join(run.text for run in paragraph.runs if not run.font.hidden)
             for paragraph in document.paragraphs]
    for table in document.tables:
        lines.append("")
        lines += [_row([cell.text for cell in row.cells]) for row in table.rows]
    return "\n".join(lines)


def _plain(data: bytes) -> str:
    if b"\x00" in data:
        raise DocumentError("This is not a text file.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentError("The text file must be saved as UTF-8.") from exc


def _csv(data: bytes) -> str:
    """Rows as "cell | cell". The separator (comma, semicolon, tab or bar) is guessed from the
    start of the file; if that fails, a comma is assumed."""
    text = _plain(data)
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(text[:4096], ",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        return "\n".join(_row(cells) for cells in csv.reader(io.StringIO(text), dialect))
    except csv.Error as exc:  # for example a cell over 128 KB
        raise DocumentError("The CSV file could not be read. It may be damaged.") from exc
