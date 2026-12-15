"""Muat informasi yang dikurasi tim (app/etl/kurasi.json) ke basis pengetahuan.

    docker compose exec worker python -m app.etl.load_kurasi
    (tunggu worker selesai meng-index, lalu) docker compose restart rag

Untuk info pendek yang tidak ada di PDF (mis. pengumuman Instagram prodi) dan untuk tabel PDF yang rusak
saat diekstrak (daftar mata kuliah, kalender). Berbeda dari load_corpus, isi basis data DISAMAKAN dengan
file: entri yang diubah diganti, sedangkan yang dihapus atau lewat `berlaku_sampai` dibuang dari
pencarian. Jadi info lama tidak terus dijawab seolah masih berlaku, asalkan perintah ini dijalankan ulang.

Tiap entri: judul, kategori, sumber (asal dan halaman/tanggal), url, tanggal, berlaku_sampai, konten.
Jaga konten tetap di bawah 1.500 karakter supaya tersimpan sebagai satu potongan utuh.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.ingest.chunking import MAX_CHARS
from app.models import Document, DocumentPage
from app.models.document import ROLE_PUBLIC, STATUS_PENDING

SOURCE_TYPE = "kurasi"
DEFAULT_PATH = Path(__file__).with_name("kurasi.json")


class Entry(BaseModel):
    judul: str = Field(min_length=1, max_length=500)
    kategori: str = Field(min_length=1, max_length=64)
    sumber: str = Field(min_length=1)
    url: str = Field(default="", max_length=2048)  # kosong untuk info dari PDF; asalnya ditulis di `sumber`
    tanggal: date | None = None
    berlaku_sampai: date | None = None
    konten: str = Field(min_length=1)

    @property
    def text(self) -> str:
        return f"{self.konten}\nSumber: {self.sumber}."

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(f"{self.judul}\n{self.url}\n{self.text}".encode()).hexdigest()


@dataclass
class SyncReport:
    added: int = 0
    unchanged: int = 0
    removed: int = 0
    expired: int = 0


def read_entries(path: Path = DEFAULT_PATH) -> list[Entry]:
    entries = [Entry.model_validate(row) for row in json.loads(path.read_text(encoding="utf-8"))]
    for e in entries:
        if len(e.text) > MAX_CHARS:
            raise ValueError(f"'{e.judul}' terlalu panjang ({len(e.text)} > {MAX_CHARS} karakter), pecah menjadi dua entri.")
    return entries


def sync(db: Session, collection, entries: list[Entry], today: date) -> SyncReport:
    report = SyncReport()
    active = {}
    for e in entries:
        if e.berlaku_sampai and e.berlaku_sampai < today:
            report.expired += 1
        else:
            active[e.content_hash] = e

    existing = {d.content_hash: d for d in db.scalars(select(Document).where(Document.source_type == SOURCE_TYPE))}
    for content_hash, document in existing.items():
        if content_hash in active:
            report.unchanged += 1
            continue
        collection.delete(where={"document_id": str(document.id)})
        db.delete(document)
        report.removed += 1
    for content_hash, e in active.items():
        if content_hash in existing:
            continue
        document = Document(
            title=e.judul, source_type=SOURCE_TYPE, source_url=e.url or None, domain=urlparse(e.url).netloc or None, category=e.kategori,
            tier="inti", published_at=e.tanggal, content_hash=content_hash, allowed_roles=[ROLE_PUBLIC], status=STATUS_PENDING,
        )
        document.pages.append(DocumentPage(page_number=1, text=e.text))
        db.add(document)
        report.added += 1
    db.commit()
    return report


def main() -> int:
    from app.ingest.vectorstore import get_collection

    with SessionLocal() as db:
        r = sync(db, get_collection(), read_entries(), date.today())
    print(f"baru: {r.added}, tetap: {r.unchanged}, dibuang: {r.removed}, kedaluwarsa: {r.expired}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
