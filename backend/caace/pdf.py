"""Reading PDFs: checks on upload, text with the position of every word, and page images."""

import asyncio
import io
import multiprocessing
import re
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from threading import Lock
from typing import Any

import pdfplumber
import pypdfium2  # type: ignore[import-untyped]

MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 200
# A page of a scanned filing has no text, or only a stamp added on top.
MIN_LETTERS_PER_PAGE = 100
READING_TIMEOUT_SECONDS = 180
IMAGE_WIDTH = 1400

_pdfium = Lock()  # the library behind pypdfium2 isn't thread-safe


class PdfError(Exception):
    """This PDF can't be used. The message is for the user."""


Box = tuple[float, float, float, float]  # left, top, right, bottom, as fractions of the page
Word = tuple[int, int, float, float, float, float]  # start and end in the page's text, then a box


@dataclass(frozen=True)
class Page:
    number: int
    text: str
    words: list[Word]


def check_upload(content: bytes) -> list[str]:
    """Return the text of every page, or raise PdfError if this isn't a PDF CAACE can read."""
    if not content:
        raise PdfError("This file is empty.")
    if b"%PDF-" not in content[:1024]:
        raise PdfError("This isn't a PDF file.")
    with _pdfium:
        try:
            document = pypdfium2.PdfDocument(content)
        except pypdfium2.PdfiumError as error:
            if "password" in str(error).lower():
                raise PdfError("This PDF is locked with a password.") from error
            raise PdfError("This PDF is damaged and can't be opened.") from error
        try:
            pages = len(document)
            if pages == 0:
                raise PdfError("This PDF has no pages.")
            if pages > MAX_PAGES:
                raise PdfError(f"This PDF has {pages} pages. The limit is {MAX_PAGES}.")
            texts = [page.get_textpage().get_text_bounded() for page in document]
        except pypdfium2.PdfiumError as error:
            raise PdfError("This PDF is damaged and can't be opened.") from error
        finally:
            document.close()
    if sum(_letters(text) >= MIN_LETTERS_PER_PAGE for text in texts) * 2 < pages:
        raise PdfError(
            "This looks like a scanned document: most pages have no text. "
            "Scanned documents aren't supported yet."
        )
    return texts


def _letters(text: str) -> int:
    return sum(character.isalnum() for character in text)


def page_image(content: bytes, number: int) -> bytes:
    """Page `number`, counted from 1, as a WebP image."""
    with _pdfium:
        document = pypdfium2.PdfDocument(content)
        try:
            page = document[number - 1]
            width, height = page.get_size()
            scale = min(IMAGE_WIDTH / width, 3 * IMAGE_WIDTH / height)
            picture = page.render(scale=scale).to_pil()
        finally:
            document.close()
    file = io.BytesIO()
    picture.save(file, "WEBP", quality=80)
    return file.getvalue()


async def read_pages(content: bytes) -> list[Page]:
    """Read every page in a separate process, so a PDF that hangs or crashes can be stopped."""
    context = multiprocessing.get_context("spawn")
    pool = ProcessPoolExecutor(1, mp_context=context)
    try:
        async with asyncio.timeout(READING_TIMEOUT_SECONDS):
            return await asyncio.get_running_loop().run_in_executor(pool, extract, content)
    except TimeoutError as error:
        raise PdfError("Reading this PDF took too long, so it was stopped.") from error
    except BrokenProcessPool as error:
        raise PdfError("This PDF made the reader crash.") from error
    finally:
        for process in list((pool._processes or {}).values()):
            process.kill()
        pool.shutdown(wait=False, cancel_futures=True)


def extract(content: bytes) -> list[Page]:
    with pdfplumber.open(io.BytesIO(content)) as document:
        return [_read(page, number) for number, page in enumerate(document.pages, 1)]


def _read(page: Any, number: int) -> Page:
    """Lay the words out as text: one line per line, and "cell | cell" per table row.

    Reading tables cell by cell matters. In many filings the text of a row isn't on one line,
    and reading straight across would pair a date with the wrong event.
    """
    words = page.extract_words(use_text_flow=False, keep_blank_chars=False)
    blocks: list[tuple[float, list[list[dict[str, Any]]]]] = []  # top, then cells of words

    for table in page.find_tables():
        for row in table.rows:
            cells = []
            for box in filter(None, row.cells):
                inside = [word for word in words if _is_inside(word, box)]
                words = [word for word in words if not _is_inside(word, box)]
                if inside:
                    cells.append(inside)
            if len(cells) == 1:  # a frame around ordinary text, not a table
                words += cells[0]
            elif cells:
                blocks.append((row.bbox[1], cells))
    blocks += [(line[0]["top"], [line]) for line in _lines(words)]
    blocks.sort(key=lambda block: block[0])

    left, top, right, bottom = page.cropbox
    width, height = right - left, bottom - top
    text = ""
    positions: list[Word] = []
    for _, cells in blocks:
        for index, cell in enumerate(cells):
            text += " | " if index else ""
            for position, word in enumerate(cell):
                text += " " if position else ""
                start = len(text)
                # Broken fonts can give characters that Postgres can't store.
                text += word["text"].replace("\x00", "").encode("utf-8", "ignore").decode()
                box = (
                    (word["x0"] - left) / width,
                    (word["top"] - top) / height,
                    (word["x1"] - left) / width,
                    (word["bottom"] - top) / height,
                )
                a, b, c, d = (round(min(max(value, 0), 1), 4) for value in box)
                positions.append((start, len(text), a, b, c, d))
        text += "\n"
    return Page(number, text, positions)


def _is_inside(word: dict[str, Any], box: tuple[float, float, float, float]) -> bool:
    x = (word["x0"] + word["x1"]) / 2
    y = (word["top"] + word["bottom"]) / 2
    return bool(box[0] <= x <= box[2] and box[1] <= y <= box[3])


def _lines(words: Iterable[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    lines: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda word: (word["top"], word["x0"])):
        if lines and abs(word["top"] - lines[-1][0]["top"]) <= 3:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda word: word["x0"]) for line in lines]


_HEADING = re.compile(r"\d{1,2}\s?\.?\s+[A-Z][A-Z0-9 ,&/()'’-]{5,90}")
PASSAGE_LIMIT = 1200
PIECE_LIMIT = 300


@dataclass(frozen=True)
class Passage:
    page: int
    text: str


def split_into_passages(pages: list[Page]) -> list[Passage]:
    """Cut pages into passages of at most PASSAGE_LIMIT characters, for search and for the AI.

    A passage never crosses a page. It starts with the heading of its section, and the parts of a
    split table each repeat its first row.
    """
    passages = []
    heading = ""
    for page in pages:
        lines: list[str] = []
        table_header = ""
        for line in (part for full in page.text.splitlines() for part in _fit(full)):
            in_table = " | " in line
            if _HEADING.fullmatch(line.strip()):
                if lines:
                    passages.append(Passage(page.number, "\n".join(lines)))
                heading, lines = line.strip(), []
            elif lines and sum(map(len, lines)) + len(lines) + len(line) > PASSAGE_LIMIT:
                passages.append(Passage(page.number, "\n".join(lines)))
                # Repeat the table's header, or the last line of running text for context.
                repeated = table_header if in_table and table_header else lines[-1]
                lines = [part for part in (heading, repeated) if part]
                while sum(map(len, lines)) + len(lines) + len(line) > PASSAGE_LIMIT:
                    lines.pop(0)
            elif not lines and heading:
                lines = [heading]
            table_header = (table_header or line) if in_table else ""
            lines.append(line)
        if lines:
            passages.append(Passage(page.number, "\n".join(lines)))
    return passages


def split_into_pieces(text: str) -> list[str]:
    """Cut a passage into small pieces, such as a few rows of a table. A small piece is about one
    thing, so its meaning fits a question better than the meaning of the whole passage.
    """
    pieces: list[str] = []
    for line in (part for full in text.splitlines() for part in _fit(full, PIECE_LIMIT)):
        if pieces and len(pieces[-1]) + len(line) < PIECE_LIMIT:
            pieces[-1] += "\n" + line
        else:
            pieces.append(line)
    return pieces


def _fit(line: str, limit: int = PASSAGE_LIMIT) -> list[str]:
    """Cut a line that is longer than the limit, between words where possible."""
    parts = []
    while len(line) > limit:
        cut = line.rfind(" ", 1, limit + 1)
        cut = cut if cut > 0 else limit
        parts.append(line[:cut])
        line = line[cut:].lstrip()
    return [*parts, line] if line.strip() else parts
