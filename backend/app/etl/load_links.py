"""Muat daftar awal tautan layanan (F-08) dari app/etl/tautan_layanan.json.

    docker compose exec backend python -m app.etl.load_links

Hanya MENAMBAH tautan yang URL-nya belum ada; tautan yang sudah ada (termasuk yang sudah diubah atau dinonaktifkan
admin) tidak disentuh. Setelah itu tautan dikelola dari halaman admin "Tautan Layanan".
Tiap entri: judul, url, deskripsi, kata_kunci (dipisah koma), sumber (asal informasinya, untuk penelusuran).
"""

import json
import sys
from pathlib import Path

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.etl.web import normalize_url
from app.models import ServiceLink

DEFAULT_PATH = Path(__file__).with_name("tautan_layanan.json")


class Entry(BaseModel):
    judul: str = Field(min_length=2, max_length=200)
    url: str = Field(pattern=r"^https?://", max_length=2048)
    deskripsi: str = Field(default="", max_length=500)
    kata_kunci: str = Field(default="", max_length=1000)
    sumber: str = ""


def load_links(db: Session, entries: list[Entry]) -> tuple[int, int]:
    """(ditambahkan, dilewati karena URL sudah ada)."""
    existing = {normalize_url(u) for u in db.scalars(select(ServiceLink.url))}
    added = 0
    for e in entries:
        if normalize_url(e.url) in existing:
            continue
        db.add(ServiceLink(title=e.judul, url=e.url, description=e.deskripsi, keywords=e.kata_kunci, active=True))
        existing.add(normalize_url(e.url))
        added += 1
    db.commit()
    return added, len(entries) - added


def main(argv: list[str] | None = None) -> int:
    path = Path(argv[0]) if argv else DEFAULT_PATH
    entries = [Entry.model_validate(row) for row in json.loads(path.read_text(encoding="utf-8"))]
    with SessionLocal() as db:
        added, skipped = load_links(db, entries)
    print(f"tautan ditambahkan: {added}, dilewati (URL sudah ada): {skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
