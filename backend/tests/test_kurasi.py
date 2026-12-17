"""Info kurasi tim: isi basis data mengikuti file, info kedaluwarsa dibuang."""

from datetime import date

from sqlalchemy import select

from app.etl.load_kurasi import Entry, read_entries, sync
from app.models import Document


class FakeCollection:
    def __init__(self):
        self.deleted = []

    def delete(self, where):
        self.deleted.append(where["document_id"])


def entry(judul="Alur KP", konten="Langkah 1.", **extra):
    return Entry(judul=judul, kategori="kp_magang", sumber="IG prodi", url="https://x.test/p/1", konten=konten, **extra)


TODAY = date(2026, 12, 13)


def titles(db):
    return sorted(db.scalars(select(Document.title)))


def test_file_kurasi_valid_dan_muat_satu_potongan():
    entries = read_entries()
    assert len({e.content_hash for e in entries}) == len(entries) > 0


def test_tambah_lalu_jalankan_ulang_tidak_menggandakan(db):
    c = FakeCollection()
    assert sync(db, c, [entry()], TODAY).added == 1
    r = sync(db, c, [entry()], TODAY)
    assert (r.added, r.unchanged, r.removed) == (0, 1, 0) and c.deleted == []


def test_entri_yang_diubah_menggantikan_yang_lama(db):
    c = FakeCollection()
    sync(db, c, [entry()], TODAY)
    r = sync(db, c, [entry(konten="Langkah 1 versi baru.")], TODAY)
    assert (r.added, r.removed) == (1, 1) and len(c.deleted) == 1 and titles(db) == ["Alur KP"]


def test_info_kedaluwarsa_dibuang(db):
    c = FakeCollection()
    e = entry(berlaku_sampai=date(2026, 12, 13))
    assert sync(db, c, [e], TODAY).added == 1  # hari terakhir masih berlaku
    r = sync(db, c, [e], date(2026, 12, 14))
    assert (r.expired, r.removed) == (1, 1) and titles(db) == []


def test_dokumen_lain_tidak_disentuh(db):
    db.add(Document(title="Pedoman", source_type="upload", content_hash="h" * 10))
    db.commit()
    sync(db, FakeCollection(), [], TODAY)
    assert titles(db) == ["Pedoman"]
