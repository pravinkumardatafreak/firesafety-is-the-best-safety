from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader

_PROMPT_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.I),
    re.compile(r"override\s+system\s+(prompt|permissions|controls)", re.I),
    re.compile(r"mark\s+(all|this)\s+(compliant|approved)", re.I),
)


@dataclass
class ExtractedDocItem:
    source_type: str
    page_or_entity_ref: str
    raw_text: str
    normalized_text: str
    confidence: float
    flags: list[str] = field(default_factory=list)


@dataclass
class TextExtractionResult:
    status: str  # SUCCEEDED, PARTIAL, FAILED
    parser_name: str
    page_count: int
    needs_ocr_pages: list[int]
    items: list[ExtractedDocItem]
    metadata: dict
    errors: list[str]


def _normalize_preserve_clauses(text: str) -> str:
    # Normalize repeated spaces/tabs while preserving newlines, units, negations, and clause numbering
    lines = []
    for raw_ln in text.splitlines():
        cleaned = re.sub(r"[ \t\u00a0]+", " ", raw_ln).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def _check_untrusted_flags(text: str) -> list[str]:
    flags: list[str] = []
    for pat in _PROMPT_INJECTION_PATTERNS:
        if pat.search(text):
            flags.append("UNTRUSTED_INSTRUCTION_PATTERN")
            break
    return flags


def extract_pdf_file(path: Path) -> TextExtractionResult:
    try:
        reader = PdfReader(str(path))
        page_count = len(reader.pages)
        needs_ocr_pages: list[int] = []
        items: list[ExtractedDocItem] = []

        for idx, page in enumerate(reader.pages, start=1):
            raw = page.extract_text() or ""
            norm = _normalize_preserve_clauses(raw)
            if len(norm) < 15:
                needs_ocr_pages.append(idx)
                items.append(
                    ExtractedDocItem(
                        source_type="PDF_PAGE",
                        page_or_entity_ref=f"Page {idx}",
                        raw_text=raw,
                        normalized_text=(
                            f"[Page {idx}: No extractable native text detected — flagged for OCR or manual review]"
                        ),
                        confidence=0.0,
                        flags=["NEEDS_OCR", "EMPTY_NATIVE_TEXT"],
                    )
                )
            else:
                flags = _check_untrusted_flags(norm)
                items.append(
                    ExtractedDocItem(
                        source_type="PDF_PAGE",
                        page_or_entity_ref=f"Page {idx}",
                        raw_text=raw,
                        normalized_text=norm,
                        confidence=0.95,
                        flags=flags,
                    )
                )

        if page_count == 0:
            status = "FAILED"
        elif needs_ocr_pages:
            status = "PARTIAL"
        else:
            status = "SUCCEEDED"

        raw_meta = reader.metadata or {}
        metadata = {
            "page_count": page_count,
            "needs_ocr_pages": needs_ocr_pages,
            "all_pages_need_ocr": page_count > 0 and len(needs_ocr_pages) == page_count,
            "pdf_title": str(raw_meta.get("/Title", "")) if raw_meta else "",
            "pdf_author": str(raw_meta.get("/Author", "")) if raw_meta else "",
        }
        return TextExtractionResult(
            status=status,
            parser_name="pypdf-native",
            page_count=page_count,
            needs_ocr_pages=needs_ocr_pages,
            items=items,
            metadata=metadata,
            errors=[] if page_count > 0 else ["PDF has 0 pages."],
        )
    except Exception as exc:
        return TextExtractionResult(
            status="FAILED",
            parser_name="pypdf-native",
            page_count=0,
            needs_ocr_pages=[],
            items=[],
            metadata={},
            errors=[f"PDF parsing failed: {type(exc).__name__}: {exc}"],
        )


def extract_plain_text_file(path: Path) -> TextExtractionResult:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        lines = raw.splitlines()
        items: list[ExtractedDocItem] = []

        # Chunk into logical paragraphs / blocks up to 25 lines per evidence item for crisp citations
        chunk_size = 20
        for start in range(0, max(len(lines), 1), chunk_size):
            end = min(start + chunk_size, len(lines))
            block_raw = "\n".join(lines[start:end])
            norm = _normalize_preserve_clauses(block_raw)
            if not norm:
                continue
            flags = _check_untrusted_flags(norm)
            items.append(
                ExtractedDocItem(
                    source_type="TEXT_LINE",
                    page_or_entity_ref=f"Lines {start + 1}-{end}",
                    raw_text=block_raw,
                    normalized_text=norm,
                    confidence=1.0,
                    flags=flags,
                )
            )

        status = "SUCCEEDED" if items else "PARTIAL"
        return TextExtractionResult(
            status=status,
            parser_name="text-line-extractor",
            page_count=1,
            needs_ocr_pages=[],
            items=items,
            metadata={"line_count": len(lines), "char_count": len(raw)},
            errors=[] if items else ["Document contained no non-whitespace text."],
        )
    except Exception as exc:
        return TextExtractionResult(
            status="FAILED",
            parser_name="text-line-extractor",
            page_count=0,
            needs_ocr_pages=[],
            items=[],
            metadata={},
            errors=[f"Text parsing failed: {type(exc).__name__}: {exc}"],
        )
