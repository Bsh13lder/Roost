"""One text extractor for every file kind (files to bots, task 2)."""

from __future__ import annotations

import io
import time

import pytest
from docx import Document
from openpyxl import Workbook
from pypdf import PdfWriter
from reportlab.pdfgen import canvas

from roost.files import text as files_text
from roost.files.text import FileText, FileUnreadable, file_text


def _pdf(pages: int) -> bytes:
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf)
    for n in range(1, pages + 1):
        pdf.drawString(72, 720, f"Words on page {n}")
        pdf.showPage()
    pdf.save()
    return buf.getvalue()


def _locked_pdf() -> bytes:
    writer = PdfWriter(clone_from=io.BytesIO(_pdf(1)))
    writer.encrypt("secret")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


async def test_pdf_reads_by_pages_and_says_more():
    first = await file_text(_pdf(25), "pdf")
    assert isinstance(first, FileText)
    assert first.more is True and first.pages == 25 and first.page == 1
    assert "--- page 1 ---" in first.text and "Words on page 20" in first.text
    assert "Words on page 21" not in first.text
    rest = await file_text(_pdf(25), "pdf", page=21)
    assert rest.more is False and "--- page 25 ---" in rest.text and rest.page == 21


async def test_a_locked_pdf_is_locked():
    with pytest.raises(FileUnreadable) as err:
        await file_text(_locked_pdf(), "pdf")
    assert err.value.reason == "locked"


async def test_a_pdf_with_no_text_is_a_scan():
    with pytest.raises(FileUnreadable) as err:
        await file_text(_blank_pdf(), "pdf")
    assert err.value.reason == "scan"


async def test_a_damaged_pdf_is_broken():
    with pytest.raises(FileUnreadable) as err:
        await file_text(b"%PDF-1.4 nonsense", "pdf")
    assert err.value.reason == "broken"


async def test_docx_paragraphs_in_order():
    doc = Document()
    doc.add_paragraph("First line")
    doc.add_paragraph("Second line")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "cellA"
    table.rows[0].cells[1].text = "cellB"
    buf = io.BytesIO()
    doc.save(buf)
    out = await file_text(buf.getvalue(), "docx")
    assert out.text.index("First line") < out.text.index("Second line") < out.text.index("cellA")
    assert "cellB" in out.text and out.pages is None


async def test_xlsx_sheets_and_rows():
    book = Workbook()
    book.active.title = "Sales"
    book.active.append(["name", "amount"])
    book.active.append(["tea", 3])
    book.create_sheet("Other").append(["x"])
    buf = io.BytesIO()
    book.save(buf)
    out = await file_text(buf.getvalue(), "xlsx")
    assert "## Sales\nname\tamount\ntea\t3" in out.text and "## Other\nx" in out.text


async def test_text_kinds_decode_with_replacement():
    out = await file_text(b"caf\xc3\xa9 \xff ok", "text")
    assert out.text.startswith("café") and out.more is False


async def test_text_is_cut_and_says_more(monkeypatch):
    monkeypatch.setattr(files_text, "FILE_TEXT_MAX_CHARS", 10)
    out = await file_text(b"x" * 50, "markdown")
    assert len(out.text) == 10 and out.more is True


async def test_find_returns_lines_with_context():
    body = "\n".join(f"line {n}" for n in range(1, 21)).encode()
    out = await file_text(body, "text", find="line 10")
    assert out.text.splitlines()[0] == "line 8"
    assert "line 12" in out.text and "line 13" not in out.text and "line 7" not in out.text


async def test_find_stops_at_fifty_hits():
    out = await file_text(b"\n".join([b"hit"] * 80), "csv", find="hit")
    assert out.more is True and out.text.count("hit") <= 50 + 50 * 4


async def test_find_with_no_match_says_so():
    out = await file_text(b"hello", "text", find="zzz")
    assert out.text == "" and out.more is False


async def test_a_slow_parse_gives_up(monkeypatch):
    monkeypatch.setattr(files_text, "FILE_PARSE_TIMEOUT_S", 0.1)
    monkeypatch.setattr(files_text, "_parse", lambda *a, **k: time.sleep(1))
    with pytest.raises(FileUnreadable) as err:
        await file_text(b"hi", "text")
    assert err.value.reason == "too_slow"


async def test_an_image_is_not_text():
    with pytest.raises(ValueError):
        await file_text(b"\x89PNG", "image")


async def test_a_worker_stops_itself_at_the_deadline(monkeypatch):
    import asyncio

    calls: list[int] = []

    def slow_page(page) -> str:
        calls.append(1)
        time.sleep(0.1)
        return "words"

    monkeypatch.setattr(files_text, "FILE_PARSE_TIMEOUT_S", 0.25)
    monkeypatch.setattr(files_text, "_page_text", slow_page)
    with pytest.raises(FileUnreadable) as err:
        await file_text(_pdf(20), "pdf")
    assert err.value.reason == "too_slow"
    await asyncio.sleep(0.5)
    settled = len(calls)
    await asyncio.sleep(0.3)
    assert len(calls) == settled and settled < 20


async def test_find_stops_reading_pages_after_fifty_hits(monkeypatch):
    calls: list[int] = []

    def page_text(page) -> str:
        calls.append(1)
        return "\n".join(["hit"] * 30)

    monkeypatch.setattr(files_text, "_page_text", page_text)
    out = await file_text(_pdf(25), "pdf", find="hit")
    assert len(calls) == 2 and out.more is True


async def test_a_big_xlsx_stops_at_the_cap(monkeypatch):
    seen: list[int] = []
    real = files_text._sheet_rows

    def counting(sheet):
        for row in real(sheet):
            seen.append(1)
            yield row

    monkeypatch.setattr(files_text, "FILE_TEXT_MAX_CHARS", 200)
    monkeypatch.setattr(files_text, "_sheet_rows", counting)
    book = Workbook()
    for n in range(5000):
        book.active.append([f"row {n}", "padding padding"])
    buf = io.BytesIO()
    book.save(buf)
    out = await file_text(buf.getvalue(), "xlsx")
    assert out.more is True and len(out.text) <= 200 and len(seen) < 100


async def test_a_big_docx_stops_at_the_cap(monkeypatch):
    monkeypatch.setattr(files_text, "FILE_TEXT_MAX_CHARS", 100)
    doc = Document()
    for n in range(2000):
        doc.add_paragraph(f"paragraph number {n}")
    buf = io.BytesIO()
    doc.save(buf)
    out = await file_text(buf.getvalue(), "docx")
    assert out.more is True and len(out.text) <= 100
