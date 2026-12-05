"""Load every PDF in a folder as a crop guide and index it now (no worker needed).

Run from backend/:  python -m scripts.load_guides data/guides
Titles come from data/guides/titles.json ({"file.pdf": "Title"}) or the file name.
A PDF whose title is already loaded and ready is skipped unless --force is given.
"""
import argparse
import json
import logging
import shutil
import sys
import time
import uuid
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.db import Base, SessionLocal, engine
from app.models import Document
from app.services import answer_cache
from app.services.ingest import ingest


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--force", action="store_true", help="re-index guides that are already loaded")
    args = ap.parse_args()

    if settings.is_postgres:
        from app.migrate import migrate

        migrate()
    else:
        Base.metadata.create_all(engine)

    titles_file = args.folder / "titles.json"
    titles = json.loads(titles_file.read_text()) if titles_file.exists() else {}
    out_dir = Path(settings.upload_dir) / "docs"
    out_dir.mkdir(parents=True, exist_ok=True)

    pdfs = sorted(args.folder.glob("*.pdf"))
    if not pdfs:
        print(f"no PDFs in {args.folder}")
        return 1
    failures = 0
    for pdf in pdfs:
        title = titles.get(pdf.name) or pdf.stem.replace("_", " ")
        with SessionLocal() as db:
            doc = db.execute(select(Document).where(Document.title == title)).scalar_one_or_none()
            if doc and doc.status == "ready" and not args.force:
                print(f"skip  {title} (already loaded, {doc.chunk_count} chunks)")
                continue
            if not doc:
                dest = out_dir / f"{uuid.uuid4()}.pdf"
                shutil.copyfile(pdf, dest)
                doc = Document(title=title, file_path=str(dest))
                db.add(doc)
                db.flush()
            started = time.perf_counter()
            try:
                n = ingest(db, doc)
                doc.status, doc.error = "ready", None
                db.commit()
                print(f"ok    {title}: {doc.page_count} pages, {n} chunks, {time.perf_counter() - started:.0f}s")
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                failures += 1
                print(f"FAIL  {title}: {exc}")
    with SessionLocal() as db:
        answer_cache.clear(db)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
