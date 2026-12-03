from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass
from pathlib import Path

import jieba
from docx import Document as DocxDocument
from langchain_text_splitters import RecursiveCharacterTextSplitter
from openpyxl import load_workbook
from pypdf import PdfReader


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".csv", ".xlsx"}


class DocumentParseError(RuntimeError):
    pass


@dataclass(slots=True)
class ParsedSegment:
    text: str
    page_number: int | None = None
    sheet_name: str = ""
    row_number: int | None = None


@dataclass(slots=True)
class ParsedChunk:
    text: str
    page_number: int | None
    sheet_name: str
    row_number: int | None
    chunk_index: int
    search_text: str
    content_hash: str


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentParseError("文本编码无法识别，请转换为 UTF-8")


def parse_document(path: Path) -> list[ParsedSegment]:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise DocumentParseError(f"不支持的文件格式：{suffix}")
    try:
        if suffix in {".txt", ".md"}:
            text = _read_text(path).strip()
            return [ParsedSegment(text)] if text else []
        if suffix == ".pdf":
            reader = PdfReader(str(path))
            segments = []
            for index, page in enumerate(reader.pages, start=1):
                text = (page.extract_text() or "").strip()
                if text:
                    segments.append(ParsedSegment(text, page_number=index))
            if not segments:
                raise DocumentParseError(
                    "PDF 中没有可提取文本；如为扫描件，请先使用 OCR 转换"
                )
            return segments
        if suffix == ".docx":
            document = DocxDocument(str(path))
            text = "\n".join(
                paragraph.text.strip()
                for paragraph in document.paragraphs
                if paragraph.text.strip()
            )
            return [ParsedSegment(text)] if text else []
        if suffix == ".csv":
            text = _read_text(path)
            sample = text[:4096]
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            reader = csv.reader(io.StringIO(text), dialect)
            rows = list(reader)
            if not rows:
                return []
            headers = [item.strip() for item in rows[0]]
            segments = []
            for row_index, row in enumerate(rows[1:], start=2):
                values = [f"{headers[i] if i < len(headers) else f'列{i + 1}'}: {value}" for i, value in enumerate(row) if value.strip()]
                if values:
                    segments.append(
                        ParsedSegment(
                            " | ".join(values),
                            sheet_name="CSV",
                            row_number=row_index,
                        )
                    )
            return segments
        if suffix == ".xlsx":
            workbook = load_workbook(str(path), read_only=True, data_only=True)
            segments = []
            for sheet in workbook.worksheets:
                rows = sheet.iter_rows(values_only=True)
                try:
                    headers_raw = next(rows)
                except StopIteration:
                    continue
                headers = [str(value or f"列{index + 1}").strip() for index, value in enumerate(headers_raw)]
                for row_index, row in enumerate(rows, start=2):
                    values = [
                        f"{headers[index] if index < len(headers) else f'列{index + 1}'}: {value}"
                        for index, value in enumerate(row)
                        if value is not None and str(value).strip()
                    ]
                    if values:
                        segments.append(
                            ParsedSegment(
                                " | ".join(values),
                                sheet_name=sheet.title,
                                row_number=row_index,
                            )
                        )
            workbook.close()
            return segments
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(f"文件解析失败：{exc}") from exc
    return []


def tokenize_for_search(text: str) -> str:
    parts: list[str] = []
    for token in jieba.cut_for_search(text):
        normalized = re.sub(r"[^\w\u4e00-\u9fff]+", "", token.lower())
        if normalized:
            parts.append(normalized)
    return " ".join(parts)


def split_document(path: Path) -> list[ParsedChunk]:
    segments = parse_document(path)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=800,
        chunk_overlap=120,
        separators=["\n\n", "\n", "。", "；", "，", " ", ""],
    )
    chunks: list[ParsedChunk] = []
    for segment in segments:
        texts = splitter.split_text(segment.text)
        for text in texts:
            clean = text.strip()
            if not clean:
                continue
            chunks.append(
                ParsedChunk(
                    text=clean,
                    page_number=segment.page_number,
                    sheet_name=segment.sheet_name,
                    row_number=segment.row_number,
                    chunk_index=len(chunks),
                    search_text=tokenize_for_search(clean),
                    content_hash=hashlib.sha256(clean.encode("utf-8")).hexdigest(),
                )
            )
    return chunks
