"""Pengelolaan basis pengetahuan oleh admin/staf (F-04)."""

import hashlib
import uuid
from datetime import date

import pytest

from app.api import documents as documents_module
from app.core.config import get_settings
from app.etl.web import FetchError, WebPage
from app.models import AuditLog, Document, DocumentPage
from app.models.document import STATUS_FAILED, STATUS_INDEXED, STATUS_PENDING
from tests.conftest import PASSWORD

BASE = "/api/admin/documents"
MD = "# Syarat Sidang\n\nMahasiswa wajib lulus 144 SKS dan memiliki skor EPrT minimal 450 sebelum mendaftar sidang.".encode()


def make_pdf(pages: list[str]) -> bytes:
    """PDF kecil yang valid. Tiap string jadi satu halaman; string kosong = halaman tanpa teks (mis. sampul)."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * i} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>".encode()
        )
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode() if text else b""
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def login(client, make_user, email="admin@example.test", role="admin"):
    make_user(email=email, role=role)
    client.cookies.clear()
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def upload(client, name="syarat.md", data=MD, mime="text/markdown", **form):
    fields = {"category": "akademik", **form}
    return client.post(f"{BASE}/upload", files={"file": (name, data, mime)}, data=fields)


def add_doc(db, title="Halaman Prodi", source_type="seed", url="https://jakarta.telkomuniversity.ac.id/prodi/",
            text="Isi halaman prodi yang cukup panjang untuk diuji di sini.", status=STATUS_INDEXED, category="profil_prodi"):
    doc = Document(title=title, source_type=source_type, source_url=url, category=category, tier="inti",
                   content_hash=hashlib.sha256(text.encode()).hexdigest(), status=status, chunk_count=3)
    doc.pages.append(DocumentPage(page_number=1, text=text))
    db.add(doc)
    db.commit()
    return doc


def actions(db) -> list[str]:
    db.expire_all()
    return [a.action for a in db.query(AuditLog).order_by(AuditLog.id)]


@pytest.fixture
def rag_calls(monkeypatch):
    calls: list[tuple[str, dict]] = []

    class Ok:
        def raise_for_status(self):
            return None

    def fake_post(url, json, timeout):
        calls.append((url, json))
        return Ok()

    monkeypatch.setattr(documents_module.httpx, "post", fake_post)
    return calls


# --- akses ---


def test_hanya_admin_staf(client, make_user):
    assert client.get(BASE).status_code == 401
    login(client, make_user, "mhs@example.test", "mahasiswa")
    assert client.get(BASE).status_code == 403
    assert upload(client).status_code == 403
    login(client, make_user, "staf@example.test", "staf")
    assert client.get(BASE).status_code == 200


# --- unggah ---


def test_unggah_markdown(client, make_user, db):
    login(client, make_user)
    r = upload(client, title="Syarat Sidang TA", tier="inti", published_at="2026-12-01",
               source_url="https://jakarta.telkomuniversity.ac.id/sidang/")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == STATUS_PENDING and body["source_type"] == "upload" and body["page_count"] == 1
    assert body["domain"] == "jakarta.telkomuniversity.ac.id" and body["published_at"] == "2026-12-01"
    assert body["allowed_roles"] == ["publik"]
    doc = db.get(Document, uuid.UUID(body["id"]))
    assert doc.pages[0].text.startswith("# Syarat Sidang")
    assert doc.content_hash == hashlib.sha256(MD).hexdigest()
    assert actions(db) == ["login", "dokumen_tambah"]


def test_unggah_pdf_nomor_halaman_asli(client, make_user, db):
    login(client, make_user)
    pdf = make_pdf(["", "Kalender akademik: perkuliahan semester genap dimulai 2 Februari 2027."])
    r = upload(client, name="Kalender_Akademik-2027.pdf", data=pdf, mime="application/pdf")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["title"] == "Kalender Akademik 2027"  # dari nama file bila judul kosong
    doc = db.get(Document, uuid.UUID(body["id"]))
    assert [p.page_number for p in doc.pages] == [2]  # sampul kosong dilewati, nomor halaman tetap asli
    assert "2 Februari 2027" in doc.pages[0].text


@pytest.mark.parametrize(
    "name,data,code,message",
    [
        ("laporan.docx", b"PK\x03\x04 bukan teks", 415, "Format tidak didukung"),
        ("palsu.pdf", b"ini bukan pdf sama sekali, hanya teks biasa yang diberi nama .pdf", 422, "bukan PDF"),
        ("scan.pdf", make_pdf(["", ""]), 422, "Tidak ada teks"),
        ("pendek.md", b"# Judul", 422, "terlalu pendek"),
        ("latin1.txt", "Mahasiswa wajib membayar BPP sebelum tanggal registrasi ditutup. \xe9".encode("latin-1"), 422, "UTF-8"),
        ("kosong.md", b"", 422, "File kosong"),
    ],
)
def test_unggah_ditolak(client, make_user, name, data, code, message):
    login(client, make_user)
    r = upload(client, name=name, data=data)
    assert r.status_code == code
    assert message in r.json()["detail"]


def test_unggah_metadata_tidak_valid(client, make_user):
    login(client, make_user)
    r = upload(client, category="Akademik!", source_url="javascript:alert(1)")
    assert r.status_code == 422
    assert r.json()["detail"] == "Kategori, URL sumber tidak valid."


def test_unggah_duplikat_dan_batas_ukuran(client, make_user, monkeypatch):
    login(client, make_user)
    assert upload(client, title="Pertama").status_code == 201
    r = upload(client, name="salinan.md")
    assert r.status_code == 409 and '"Pertama"' in r.json()["detail"]

    monkeypatch.setattr(get_settings(), "kb_upload_max_mb", 1)
    big = ("Baris dokumen yang panjang sekali. " * 40_000).encode()
    r = upload(client, name="besar.md", data=big)
    assert r.status_code == 413 and "1 MB" in r.json()["detail"]


# --- impor URL ---


def page(url="https://jakarta.telkomuniversity.ac.id/jadwal-sidang/", text="Pendaftaran sidang dibuka 1-15 Desember. " * 8):
    return WebPage(url=url, title="Jadwal Sidang", text=text, published_at=date(2026, 11, 20))


def test_impor_url(client, make_user, db, monkeypatch):
    login(client, make_user)
    asked: list[str] = []
    monkeypatch.setattr(documents_module, "fetch_page", lambda url, domains: asked.append(url) or page())
    r = client.post(f"{BASE}/url", json={"url": "https://jakarta.telkomuniversity.ac.id/jadwal-sidang", "category": "akademik"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["source_type"] == "web" and body["title"] == "Jadwal Sidang" and body["published_at"] == "2026-11-20"
    assert body["source_url"] == "https://jakarta.telkomuniversity.ac.id/jadwal-sidang/"
    assert actions(db)[-1] == "dokumen_tambah"

    # Alamat yang sama (http/https dan garis miring akhir diabaikan) ditolak sebelum mengambil halaman.
    r = client.post(f"{BASE}/url", json={"url": "http://jakarta.telkomuniversity.ac.id/jadwal-sidang/#info", "category": "akademik"})
    assert r.status_code == 409 and "Jadwal Sidang" in r.json()["detail"]
    assert len(asked) == 1


def test_impor_url_ditolak(client, make_user, monkeypatch):
    login(client, make_user)
    r = client.post(f"{BASE}/url", json={"url": "http://169.254.169.254/latest/meta-data", "category": "akademik"})
    assert r.status_code == 422 and "domain resmi" in r.json()["detail"]

    def blocked(url, domains):
        raise FetchError("Situs ini melarang pengambilan otomatis untuk halaman tersebut (robots.txt).")

    monkeypatch.setattr(documents_module, "fetch_page", blocked)
    r = client.post(f"{BASE}/url", json={"url": "https://jakarta.telkomuniversity.ac.id/x", "category": "akademik"})
    assert r.status_code == 422 and "robots.txt" in r.json()["detail"]


# --- daftar & detail ---


def test_daftar_saring_dan_ringkasan(client, make_user, db):
    login(client, make_user)
    add_doc(db, title="Kalender Akademik", url="https://a.telkomuniversity.ac.id/k", text="kalender " * 10, category="akademik")
    add_doc(db, title="Berita Wisuda", url="https://a.telkomuniversity.ac.id/w", text="wisuda " * 10, category="berita",
            status=STATUS_FAILED)
    add_doc(db, title="Profil 100%_beda", url="https://a.telkomuniversity.ac.id/p", text="profil " * 10, status=STATUS_PENDING)

    body = client.get(BASE).json()
    assert body["total"] == 3 and body["status_counts"] == {"pending": 1, "indexed": 1, "failed": 1}
    assert body["categories"] == ["akademik", "berita", "profil_prodi"] and body["source_types"] == ["seed"]
    assert all(item["page_count"] == 1 for item in body["items"])

    assert [i["title"] for i in client.get(BASE, params={"q": "wisuda"}).json()["items"]] == ["Berita Wisuda"]
    assert [i["title"] for i in client.get(BASE, params={"q": "100%_"}).json()["items"]] == ["Profil 100%_beda"]
    assert client.get(BASE, params={"q": "%"}).json()["total"] == 1  # % dicari harfiah, bukan wildcard
    assert client.get(BASE, params={"status": "failed"}).json()["total"] == 1
    assert client.get(BASE, params={"category": "akademik"}).json()["items"][0]["title"] == "Kalender Akademik"
    paged = client.get(BASE, params={"limit": 2, "offset": 2}).json()
    assert paged["total"] == 3 and len(paged["items"]) == 1


def test_detail_berisi_cuplikan_halaman(client, make_user, db):
    login(client, make_user)
    doc = add_doc(db, text="x" * 500)
    body = client.get(f"{BASE}/{doc.id}").json()
    assert body["page_count"] == 1 and body["pages"][0]["chars"] == 500 and len(body["pages"][0]["preview"]) == 300
    assert client.get(f"{BASE}/{uuid.uuid4()}").status_code == 404


# --- ubah, ganti isi, index ulang ---


def test_ubah_metadata(client, make_user, db):
    login(client, make_user)
    doc = add_doc(db)
    r = client.patch(f"{BASE}/{doc.id}", json={"title": "Profil Prodi S1 SI", "category": "profil_prodi", "published_at": None})
    assert r.status_code == 200
    assert r.json()["title"] == "Profil Prodi S1 SI" and r.json()["status"] == STATUS_PENDING
    log = db.query(AuditLog).filter_by(action="dokumen_ubah").one()
    assert log.detail["diubah"] == "judul"  # kategori dan tanggal tidak berubah

    # Tanpa perubahan: status dan log tidak disentuh.
    db.get(Document, doc.id).status = STATUS_INDEXED
    db.commit()
    assert client.patch(f"{BASE}/{doc.id}", json={"title": "Profil Prodi S1 SI"}).json()["status"] == STATUS_INDEXED
    assert actions(db).count("dokumen_ubah") == 1

    assert client.patch(f"{BASE}/{doc.id}", json={"title": None}).status_code == 422
    r = client.patch(f"{BASE}/{doc.id}", json={"source_url": "https://smb.telkomuniversity.ac.id/baru"})
    assert r.json()["domain"] == "smb.telkomuniversity.ac.id"


def test_ganti_file(client, make_user, db):
    login(client, make_user)
    doc_id = upload(client, title="Pedoman").json()["id"]
    db.get(Document, uuid.UUID(doc_id)).status = STATUS_INDEXED
    db.commit()

    new = "# Syarat Sidang (revisi)\n\nSkor EPrT minimal kini 450 dan wajib ada bukti bebas pustaka.".encode()
    r = client.put(f"{BASE}/{doc_id}/file", files={"file": ("syarat-v2.md", new, "text/markdown")})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == STATUS_PENDING and r.json()["title"] == "Pedoman"
    db.expire_all()
    doc = db.get(Document, uuid.UUID(doc_id))
    assert doc.pages[0].text.startswith("# Syarat Sidang (revisi)") and doc.content_hash == hashlib.sha256(new).hexdigest()

    same = client.put(f"{BASE}/{doc_id}/file", files={"file": ("lagi.md", new, "text/markdown")})
    assert same.status_code == 409 and "sama persis" in same.json()["detail"]


def test_ganti_file_hanya_untuk_unggahan(client, make_user, db):
    login(client, make_user)
    web = add_doc(db, source_type="seed")
    r = client.put(f"{BASE}/{web.id}/file", files={"file": ("a.md", MD, "text/markdown")})
    assert r.status_code == 409 and "Ambil ulang" in r.json()["detail"]
    kurasi = add_doc(db, source_type="kurasi", url=None, text="info kurasi " * 10)
    assert client.put(f"{BASE}/{kurasi.id}/file", files={"file": ("a.md", MD, "text/markdown")}).status_code == 409


def test_index_ulang(client, make_user, db):
    login(client, make_user)
    doc = add_doc(db, status=STATUS_FAILED)
    db.get(Document, doc.id).error_message = "RuntimeError: chroma down"
    db.commit()
    body = client.post(f"{BASE}/{doc.id}/reindex").json()
    assert body["status"] == STATUS_PENDING and body["error_message"] is None
    client.post(f"{BASE}/{doc.id}/reindex")  # sudah antre: tidak dicatat dua kali
    assert actions(db).count("dokumen_index_ulang") == 1


# --- ambil ulang dari URL ---


def test_ambil_ulang_halaman_web(client, make_user, db, monkeypatch):
    login(client, make_user)
    doc = add_doc(db, text="Isi lama halaman prodi yang sudah tidak berlaku lagi.")
    monkeypatch.setattr(documents_module, "fetch_page", lambda url, domains: page(url=url, text="Isi baru halaman prodi. " * 10))
    r = client.post(f"{BASE}/{doc.id}/refresh")
    assert r.status_code == 200, r.text
    assert r.json()["changed"] is True
    assert r.json()["document"]["source_type"] == "web" and r.json()["document"]["status"] == STATUS_PENDING
    db.expire_all()
    assert db.get(Document, doc.id).pages[0].text.startswith("Isi baru")
    assert db.get(Document, doc.id).published_at == date(2026, 11, 20)

    again = client.post(f"{BASE}/{doc.id}/refresh").json()
    assert again["changed"] is False
    assert actions(db).count("dokumen_ubah") == 1


def test_ambil_ulang_hanya_halaman_web(client, make_user, db):
    login(client, make_user)
    upload_id = upload(client).json()["id"]
    assert client.post(f"{BASE}/{upload_id}/refresh").status_code == 409


# --- hapus ---


def test_hapus_dokumen(client, make_user, db, rag_calls):
    login(client, make_user)
    doc = add_doc(db)
    assert client.delete(f"{BASE}/{doc.id}").status_code == 204
    assert rag_calls == [(f"{get_settings().rag_url}/purge", {"document_id": str(doc.id)})]
    db.expire_all()
    assert db.get(Document, doc.id) is None
    assert db.query(DocumentPage).filter_by(document_id=doc.id).count() == 0
    log = db.query(AuditLog).filter_by(action="dokumen_hapus").one()
    assert log.detail["judul"] == "Halaman Prodi" and log.target_id == str(doc.id)


def test_hapus_gagal_bila_rag_mati(client, make_user, db, monkeypatch):
    login(client, make_user)
    doc = add_doc(db)

    def down(url, json, timeout):
        raise documents_module.httpx.ConnectError("rag mati")

    monkeypatch.setattr(documents_module.httpx, "post", down)
    r = client.delete(f"{BASE}/{doc.id}")
    assert r.status_code == 503 and "belum dihapus" in r.json()["detail"]
    db.expire_all()
    assert db.get(Document, doc.id) is not None
    assert "dokumen_hapus" not in actions(db)



def test_audit_tambah_dan_hapus_memakai_istilah_sumber_yang_sama(client, make_user, db, rag_calls):
    """Log audit memakai "unggah" untuk tambah maupun hapus, bukan kode internal "upload"."""
    login(client, make_user)
    r = upload(client)
    assert r.status_code == 201, r.text
    assert client.delete(f"{BASE}/{r.json()['id']}").status_code == 204
    sources = {e.action: e.detail.get("sumber") for e in db.query(AuditLog).all() if e.action.startswith("dokumen_")}
    assert sources == {"dokumen_tambah": "unggah", "dokumen_hapus": "unggah"}
