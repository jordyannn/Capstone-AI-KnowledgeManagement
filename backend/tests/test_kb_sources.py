"""Sumber basis pengetahuan (F-04): ekstraksi file, pengambilan halaman web, dan pembaruan indeks di layanan rag."""

import uuid

import httpx
import pytest

import app.rag_service as rag
from app.etl import web
from app.etl.extract import ExtractError, clean_text, numbered_pages, plain_text
from app.retrieval.search import Hit

DOMAINS = ["telkomuniversity.ac.id"]
HTML = """<!doctype html><html><head><title>Jadwal Sidang Tugas Akhir</title>
<meta property="article:published_time" content="2026-11-20T08:00:00+07:00"></head>
<body><nav><a href="/">Beranda</a> <a href="/profil">Profil</a></nav>
<main><article><h1>Jadwal Sidang Tugas Akhir</h1>
<p>Pendaftaran sidang tugas akhir semester genap dibuka mulai 1 Desember sampai 15 Desember 2026 melalui iGracias.</p>
<p>Mahasiswa wajib melampirkan draf buku tugas akhir yang sudah disetujui kedua dosen pembimbing.</p>
<p>[vc_row]Sidang dilaksanakan pada minggu ketiga Januari 2027 di Kampus Jakarta.[/vc_row]</p>
</article></main><footer>Hak cipta</footer></body></html>"""


# --- ekstraksi ---


def test_plain_text_dan_pembersihan():
    assert plain_text("﻿# Judul\r\n\r\n\r\n\r\nIsi\t\tdokumen".encode("utf-8")) == "# Judul\n\nIsi dokumen"
    with pytest.raises(ExtractError):
        plain_text("caf\xe9".encode("latin-1"))
    assert clean_text("a\x00b") == "a b"
    assert numbered_pages(["", "x" * 40, "pendek"]) == [(2, "x" * 40)]


# --- check_url ---


@pytest.mark.parametrize(
    "url,ok",
    [
        ("https://jakarta.telkomuniversity.ac.id/sidang/", True),
        ("http://telkomuniversity.ac.id/", True),
        ("https://JAKARTA.telkomuniversity.ac.id./x", True),
        ("https://jakarta.telkomuniversity.ac.id:443/x", True),
        ("ftp://telkomuniversity.ac.id/x", False),
        ("https://telkomuniversity.ac.id.evil.com/", False),
        ("https://eviltelkomuniversity.ac.id/", False),
        ("https://user:pw@jakarta.telkomuniversity.ac.id/", False),
        ("https://jakarta.telkomuniversity.ac.id:8443/", False),
        ("http://127.0.0.1/", False),
        ("http://localhost:8000/api", False),
        ("javascript:alert(1)", False),
    ],
)
def test_check_url(url, ok):
    if ok:
        assert web.check_url(url, DOMAINS) == url
    else:
        with pytest.raises(web.FetchError):
            web.check_url(url, DOMAINS)


def test_normalize_url():
    assert web.normalize_url("http://Jakarta.TelkomUniversity.ac.id/a/b/#x") == "https://jakarta.telkomuniversity.ac.id/a/b"
    assert web.normalize_url("https://x.ac.id") == "https://x.ac.id/"
    assert web.normalize_url("https://x.ac.id/a?p=1") != web.normalize_url("https://x.ac.id/a?p=2")


# --- fetch_page ---


def site(robots=(200, "User-agent: *\nDisallow: /privat\n"), routes=None):
    routes = routes or {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(robots[0], text=robots[1])
        if request.url.path in routes:
            return routes[request.url.path](request)
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=HTML)

    return httpx.MockTransport(handler)


def fetch(url, transport):
    return web.fetch_page(url, DOMAINS, transport=transport)


def test_fetch_page_mengikuti_redirect_dan_membersihkan_teks():
    transport = site(routes={"/lama": lambda r: httpx.Response(301, headers={"location": "/jadwal-sidang/"})})
    page = fetch("https://jakarta.telkomuniversity.ac.id/lama", transport)
    assert page.url == "https://jakarta.telkomuniversity.ac.id/jadwal-sidang/"
    assert page.title == "Jadwal Sidang Tugas Akhir" and str(page.published_at) == "2026-11-20"
    assert "1 Desember sampai 15 Desember 2026" in page.text
    assert "[vc_row]" not in page.text and "Beranda" not in page.text


def test_fetch_page_menolak_redirect_ke_luar_domain():
    transport = site(routes={"/keluar": lambda r: httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})})
    with pytest.raises(web.FetchError, match="domain resmi"):
        fetch("https://jakarta.telkomuniversity.ac.id/keluar", transport)


@pytest.mark.parametrize(
    "robots,path,message",
    [
        ((200, "User-agent: *\nDisallow: /privat\n"), "/privat/data", "robots.txt"),
        ((200, "User-agent: ClaudeBot\nDisallow: /\n"), "/jadwal", "robots.txt"),
        ((503, "sibuk"), "/jadwal", "robots.txt situs tidak dapat dibaca"),
    ],
)
def test_fetch_page_mematuhi_robots(robots, path, message):
    with pytest.raises(web.FetchError, match=message):
        fetch(f"https://jakarta.telkomuniversity.ac.id{path}", site(robots=robots))


def test_fetch_page_robots_tidak_ada_berarti_boleh():
    assert fetch("https://jakarta.telkomuniversity.ac.id/jadwal", site(robots=(404, "")))


@pytest.mark.parametrize(
    "response,message",
    [
        (lambda r: httpx.Response(404, text="tidak ada"), "HTTP 404"),
        (lambda r: httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.4"), "bukan halaman web"),
        (lambda r: httpx.Response(200, headers={"content-type": "text/html"}, text="<html><body><p>Pendek.</p></body></html>"),
         "terlalu pendek"),
    ],
)
def test_fetch_page_gagal(response, message):
    with pytest.raises(web.FetchError, match=message):
        fetch("https://jakarta.telkomuniversity.ac.id/x", site(routes={"/x": response}))


def test_fetch_page_batas_ukuran(monkeypatch):
    monkeypatch.setattr(web, "MAX_BYTES", 100)
    with pytest.raises(web.FetchError, match="terlalu besar"):
        fetch("https://jakarta.telkomuniversity.ac.id/jadwal", site(robots=(404, "")))


def test_fetch_page_galat_jaringan():
    def boom(request):
        raise httpx.ConnectError("tidak terhubung")

    with pytest.raises(web.FetchError, match="tidak dapat dihubungi"):
        fetch("https://jakarta.telkomuniversity.ac.id/x", httpx.MockTransport(boom))


# --- layanan rag: purge dan pembaruan BM25 ---


class FakeCollection:
    def __init__(self):
        self.deleted: list[dict] = []

    def delete(self, where):
        self.deleted.append(where)


def hit(doc_id: str, text="isi potongan") -> Hit:
    return Hit(score=0.9, title="T", source_url="", page_number=1, chunk_index=0, document_id=doc_id,
               allowed_roles="publik", text=text)


@pytest.fixture
def rag_state(monkeypatch):
    collection = FakeCollection()
    monkeypatch.setattr(rag, "_state", {"embedder": object(), "collection": collection})
    monkeypatch.setattr(rag, "_removed", set())
    return collection


def test_purge_menghapus_vektor_dan_menyaring_hasil(rag_state, monkeypatch):
    gone, kept = str(uuid.uuid4()), str(uuid.uuid4())
    assert rag.purge(rag.PurgeRequest(document_id=gone)) == {"document_id": gone}
    assert rag_state.deleted == [{"document_id": gone}]

    class FakeBM25:
        excluded_documents: set = set()

        class speller:
            @staticmethod
            def fix(q):
                return q, {}

        @staticmethod
        def search(query, k):
            return [hit(gone, "dari bm25 lama"), hit(kept, "kata kunci")]

    rag._state["bm25"] = FakeBM25()
    monkeypatch.setattr(rag, "search", lambda *a, **k: [hit(gone, "vektor lama"), hit(kept, "vektor")])
    hits = rag.do_search(rag.SearchRequest(query="sidang", k=2))["hits"]
    assert hits and {h["document_id"] for h in hits} == {kept}


def test_bm25_dibangun_ulang_hanya_bila_isi_berubah(rag_state, monkeypatch):
    signatures = iter([(10, "t1"), (10, "t1"), (10, "t1"), (11, "t2"), (11, "t2")])
    monkeypatch.setattr(rag, "_signature", lambda: next(signatures))
    builds: list[object] = []
    monkeypatch.setattr(rag.BM25Index, "from_collection", classmethod(lambda cls, c: builds.append(c) or object()))

    rag._bm25()  # pembangunan pertama membaca tanda (10, t1)
    assert len(builds) == 1
    assert rag.refresh_if_changed() is False  # (10, t1): sama
    assert rag.refresh_if_changed() is False
    assert rag.refresh_if_changed() is True  # (11, t2): dokumen baru di-index -> bangun ulang
    assert len(builds) == 2 and rag._state["signature"] == (11, "t2")


def test_bm25_tidak_dibangun_ulang_bila_postgres_tidak_terjangkau(rag_state, monkeypatch):
    rag._state["bm25"], rag._state["signature"] = object(), (5, "t")
    monkeypatch.setattr(rag, "_signature", lambda: None)
    monkeypatch.setattr(rag.BM25Index, "from_collection", classmethod(lambda cls, c: pytest.fail("tidak boleh dibangun")))
    assert rag.refresh_if_changed() is False
