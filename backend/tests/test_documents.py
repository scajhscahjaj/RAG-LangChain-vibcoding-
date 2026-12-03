from __future__ import annotations

import pytest
from docx import Document as DocxDocument
from openpyxl import Workbook

from app.services.documents import (
    DocumentParseError,
    parse_document,
    split_document,
    tokenize_for_search,
)


def test_markdown_document_is_split_and_searchable(tmp_path):
    path = tmp_path / "product.md"
    path.write_text(
        "# 星环 X3\n\n典型续航为 10 天，防水等级为 5 ATM。\n\n"
        "售后保修期限为 12 个月。",
        encoding="utf-8",
    )

    chunks = split_document(path)

    assert chunks
    assert chunks[0].chunk_index == 0
    assert all(chunk.content_hash for chunk in chunks)
    assert "续航" in tokenize_for_search("典型续航为 10 天")


def test_empty_text_document_returns_no_segments(tmp_path):
    path = tmp_path / "empty.txt"
    path.write_text("  \n\n", encoding="utf-8")

    assert parse_document(path) == []
    assert split_document(path) == []


def test_csv_rows_keep_source_row_metadata(tmp_path):
    path = tmp_path / "products.csv"
    path.write_text(
        "型号,续航,价格\nSoundPro S1,38 小时,699 元\n",
        encoding="utf-8",
    )

    segments = parse_document(path)

    assert len(segments) == 1
    assert segments[0].row_number == 2
    assert segments[0].sheet_name == "CSV"
    assert "型号: SoundPro S1" in segments[0].text
    assert "续航: 38 小时" in segments[0].text


def test_xlsx_rows_keep_sheet_and_row_metadata(tmp_path):
    path = tmp_path / "products.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "商品参数"
    sheet.append(["型号", "续航"])
    sheet.append(["X3 Pro", "14 天"])
    workbook.save(path)

    segments = parse_document(path)

    assert len(segments) == 1
    assert segments[0].sheet_name == "商品参数"
    assert segments[0].row_number == 2
    assert "型号: X3 Pro" in segments[0].text


def test_docx_paragraphs_are_parsed(tmp_path):
    path = tmp_path / "manual.docx"
    document = DocxDocument()
    document.add_paragraph("星环 X3 使用 1.43 英寸 AMOLED 屏幕。")
    document.add_paragraph("包装包含磁吸充电线。")
    document.save(path)

    segments = parse_document(path)

    assert len(segments) == 1
    assert "AMOLED" in segments[0].text
    assert "磁吸充电线" in segments[0].text


def test_unsupported_extension_is_rejected(tmp_path):
    path = tmp_path / "malware.exe"
    path.write_bytes(b"not a document")

    with pytest.raises(DocumentParseError, match="不支持的文件格式"):
        parse_document(path)


def test_search_tokenization_removes_punctuation_and_normalizes_case():
    tokens = tokenize_for_search("X3 Pro：续航 10 天，支持 GPS！").split()

    assert "x3" in tokens
    assert "pro" in tokens
    assert "续航" in tokens
    assert "gps" in tokens
    assert all("：" not in token and "！" not in token for token in tokens)
