"""Crop-guide PDF ingestion: PDF -> clean page text -> overlapping chunks -> embeddings -> `chunks`.

Chunks stay inside one page so every source can be cited with its page number.
A page longer than the chunk size is split into overlapping windows; very short
pages (a heading or a figure caption) are merged into the following page's first chunk
only if they would otherwise be dropped.
"""
import logging
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Chunk, Document
from app.services.embeddings import embed_passages

log = logging.getLogger(__name__)
logging.getLogger("pypdf").setLevel(logging.ERROR)

MIN_CHUNK_WORDS = 25
EMBED_BATCH = 64

_BULLETS = re.compile(r"[•●▪■‣⁃➢]")
_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
_SPACES = re.compile(r"[ \t ]+")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd]")  # NUL breaks Postgres text
_PAGE_NUM = re.compile(r"^\s*(page\s*)?\d{1,4}\s*$", re.IGNORECASE)


@dataclass
class PageText:
    page: int  # 1-based, as printed in the PDF viewer
    text: str


def _norm_line(line: str) -> str:
    return _SPACES.sub(" ", line).strip()


def extract_pages(path: str | Path) -> list[PageText]:
    """Extract text per page and remove running headers/footers and page numbers."""
    reader = PdfReader(str(path))
    raw_pages = []
    for p in reader.pages:
        try:
            raw_pages.append(p.extract_text() or "")
        except Exception:  # noqa: BLE001 - a broken page shouldn't fail the whole guide
            raw_pages.append("")

    # Lines that repeat on many pages are running headers/footers ("IPM PACKAGE FOR RICE").
    line_counts: Counter[str] = Counter()
    for text in raw_pages:
        text = _CONTROL.sub(" ", text)
        line_counts.update({_norm_line(line).lower() for line in text.splitlines() if _norm_line(line)})
    repeat_limit = max(3, int(len(raw_pages) * 0.3))
    boilerplate = {line for line, n in line_counts.items() if n >= repeat_limit and len(line) < 120}

    pages = []
    for i, text in enumerate(raw_pages, start=1):
        text = _CONTROL.sub(" ", text)
        text = _BULLETS.sub(" ", text)
        text = _HYPHEN_BREAK.sub(r"\1\2", text)
        lines = []
        for line in text.splitlines():
            line = _norm_line(line)
            if not line or _PAGE_NUM.match(line) or line.lower() in boilerplate:
                continue
            lines.append(line)
        clean = " ".join(lines)
        if clean:
            pages.append(PageText(page=i, text=clean))
    return pages


def chunk_pages(pages: list[PageText], size: int | None = None, overlap: int | None = None) -> list[PageText]:
    size = size or settings.chunk_words
    overlap = min(overlap if overlap is not None else settings.chunk_overlap_words, size // 2)
    chunks: list[PageText] = []
    carry = ""  # text of a too-short page, prepended to the next page
    for p in pages:
        words = (carry + " " + p.text).split() if carry else p.text.split()
        carry = ""
        if len(words) < MIN_CHUNK_WORDS:
            carry = " ".join(words)
            continue
        step = size - overlap
        start = 0
        while start < len(words):
            piece = words[start:start + size]
            chunks.append(PageText(page=p.page, text=" ".join(piece)))
            if start + size >= len(words):
                break
            start += step
    if carry and chunks:
        chunks[-1] = PageText(chunks[-1].page, chunks[-1].text + " " + carry)
    elif carry:
        chunks.append(PageText(pages[-1].page, carry))
    return chunks


def ingest(db: Session, doc: Document) -> int:
    """(Re)build all chunks for one document. Returns the chunk count. Caller commits."""
    pages = extract_pages(doc.file_path)
    if not pages:
        raise ValueError("No text found in the PDF (is it a scanned image? OCR it first)")
    chunks = chunk_pages(pages)

    db.execute(delete(Chunk).where(Chunk.document_id == doc.id))
    for start in range(0, len(chunks), EMBED_BATCH):
        batch = chunks[start:start + EMBED_BATCH]
        # The guide title helps search ("rice" questions find the rice guide).
        vectors = embed_passages([f"{doc.title}. {c.text}" for c in batch])
        db.add_all(
            Chunk(document_id=doc.id, page=c.page, content=c.text, embedding=v)
            for c, v in zip(batch, vectors)
        )
        db.flush()
    doc.page_count = max(p.page for p in pages)
    doc.chunk_count = len(chunks)
    log.info("document %s: %d pages -> %d chunks", doc.id, doc.page_count, len(chunks))
    return len(chunks)
