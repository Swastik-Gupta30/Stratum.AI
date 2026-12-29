import os
import re
from pathlib import Path

import pytest

from caace import pdf
from caace.pdf import Page, PdfError, split_into_passages
from tests.pdfs import make_pdf

LETTER = (Path(__file__).parent / "files" / "letter.pdf").read_bytes()
TEXT = "This page has plenty of ordinary text on it, as any filing does.\n" * 3


def test_accepts_a_normal_pdf():
    assert len(pdf.check_upload(LETTER)) == 3
    assert len(pdf.check_upload(make_pdf(TEXT, "", TEXT))) == 3  # a blank page is fine


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "empty"),
        (b"PK\x03\x04 a Word document", "isn't a PDF"),
        (b"%PDF-1.7 and then nothing", "damaged"),
        (make_pdf(*[TEXT] * (pdf.MAX_PAGES + 1)), "201 pages. The limit is 200"),
        (make_pdf("", "", TEXT), "scanned"),
        (make_pdf("RECEIVED 12 MAR", "RECEIVED 12 MAR"), "scanned"),
    ],
)
def test_explains_why_a_file_is_refused(content, message):
    with pytest.raises(PdfError, match=message):
        pdf.check_upload(content)


def test_page_image():
    image = pdf.page_image(LETTER, 2)
    assert image[:4] == b"RIFF" and image[8:12] == b"WEBP"


async def test_reads_tables_row_by_row_with_the_position_of_every_word():
    pages = await pdf.read_pages(LETTER)
    assert [page.number for page in pages] == [1, 2, 3]
    assert "4. | Buyback Window Opening Date | March 15, 2027 | Monday\n" in pages[1].text
    assert "every 33 Equity Shares held on the Record Date\nGeneral category" in pages[0].text
    for page in pages:
        covered = " ".join(page.text[start:end] for start, end, *_ in page.words)
        assert covered.split() == [word for word in page.text.split() if word != "|"]
        assert all(0 <= edge <= 1 for word in page.words for edge in word[2:])


async def test_a_pdf_that_crashes_the_reader_is_reported(monkeypatch):
    monkeypatch.setattr(pdf, "extract", os._exit)
    with pytest.raises(PdfError, match="crash"):
        await pdf.read_pages(3)


async def test_a_pdf_that_takes_too_long_is_stopped(monkeypatch):
    monkeypatch.setattr(pdf, "READING_TIMEOUT_SECONDS", 0.05)
    with pytest.raises(PdfError, match="too long"):
        await pdf.read_pages(LETTER)


def test_passages_keep_to_the_limit_and_repeat_table_headers():
    rows = "\n".join(
        f"{n}. | Activity number {n} of the schedule | March {n}, 2027" for n in range(60)
    )
    text = f"1. SCHEDULE OF ACTIVITIES\nSr. No. | Activity | Date\n{rows}\n" + "word " * 700
    passages = split_into_passages([Page(1, text, []), Page(2, "On the next page", [])])
    assert len(passages) > 5
    assert all(len(passage.text) <= pdf.PASSAGE_LIMIT for passage in passages)
    tables = [passage.text for passage in passages if "| Activity number" in passage.text]
    assert len(tables) > 1
    assert all(
        t.startswith("1. SCHEDULE OF ACTIVITIES\nSr. No. | Activity | Date\n") for t in tables
    )
    everything = "\n".join(passage.text for passage in passages)
    assert set(re.findall(r"number (\d+)", everything)) == {str(n) for n in range(60)}
    assert everything.count("word") >= 700
    assert passages[-1] == pdf.Passage(2, "1. SCHEDULE OF ACTIVITIES\nOn the next page")
