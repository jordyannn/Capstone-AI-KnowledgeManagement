"""Layanan retrieval internal (dijalankan dari image worker, karena butuh model embedding).

Backend memanggil POST /search dan POST /purge; layanan ini tidak dibuka ke host maupun ke Nginx.
    uvicorn app.rag_service:app --host 0.0.0.0 --port 8001

Indeks kata kunci (BM25) dibangun dari isi ChromaDB dan diperbarui sendiri: tiap REFRESH_SECONDS layanan
memeriksa jumlah dokumen ter-index dan waktu index terakhir di Postgres; bila berubah (dokumen baru,
di-index ulang, atau dihapus), indeks dibangun ulang di latar belakang (+-1 detik untuk 1.700 potongan)
lalu ditukar. Selama itu pencarian tetap memakai indeks lama. Dokumen yang dihapus lewat /purge langsung
disaring dari hasil, tanpa menunggu pembangunan ulang.
"""

import logging
import re
import threading
import uuid
from dataclasses import asdict

from fastapi import FastAPI
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core.config import get_settings
from app.ingest.embedding import SentenceTransformerEmbedder
from app.ingest.vectorstore import get_collection
from app.retrieval.hybrid import BM25Index, attach_neighbours, fuse, is_toc
from app.retrieval.search import search

log = logging.getLogger("rag")

app = FastAPI(title="KMS retrieval service")
_state: dict = {}
_rebuild_lock = threading.Lock()
# Dokumen yang vektornya sudah dihapus (/purge). UUID tidak pernah dipakai ulang, jadi cukup disimpan.
_removed: set[str] = set()
REFRESH_SECONDS = 10.0


def _ready():
    if "embedder" not in _state:
        settings = get_settings()
        embedder = SentenceTransformerEmbedder(settings.embedding_model, settings.embedding_batch_size)
        embedder.load()
        _state["embedder"] = embedder
        _state["collection"] = get_collection(settings)
    return _state["embedder"], _state["collection"]


def _signature() -> tuple | None:
    """(jumlah dokumen ter-index, waktu index terakhir). None bila Postgres tidak terjangkau."""
    from app.core.db import SessionLocal
    from app.models import Document
    from app.models.document import STATUS_INDEXED

    try:
        with SessionLocal() as db:
            row = db.execute(
                select(func.count(Document.id), func.max(Document.indexed_at)).where(Document.status == STATUS_INDEXED)
            ).one()
        return tuple(row)
    except Exception as exc:  # noqa: BLE001 - pencarian tetap jalan dengan indeks yang ada
        log.warning("tanda versi indeks tidak terbaca: %s", exc)
        return None


def _rebuild() -> BM25Index:
    with _rebuild_lock:
        # Tanda dibaca SEBELUM membaca Chroma: perubahan selama pembangunan memicu pembangunan berikutnya.
        signature = _signature()
        index = BM25Index.from_collection(_ready()[1])
        _state["bm25"], _state["signature"] = index, signature
        return index


def _bm25(refresh: bool = False) -> BM25Index:
    if refresh or "bm25" not in _state:
        return _rebuild()
    return _state["bm25"]


def refresh_if_changed() -> bool:
    """Bangun ulang BM25 bila isi basis pengetahuan berubah. True bila dibangun ulang."""
    signature = _signature()
    if signature is None or signature == _state.get("signature") or _rebuild_lock.locked():
        return False
    _rebuild()
    log.info("indeks kata kunci diperbarui (%s dokumen ter-index)", signature[0])
    return True


def _refresh_loop(stop: threading.Event) -> None:
    while not stop.wait(REFRESH_SECONDS):
        try:
            refresh_if_changed()
        except Exception as exc:  # noqa: BLE001 - dicoba lagi pada putaran berikutnya
            log.warning("pembaruan indeks kata kunci gagal: %s", exc)


@app.on_event("startup")
def _warm_up() -> None:
    _ready()
    _bm25()
    stop = threading.Event()
    _state["stop"] = stop
    threading.Thread(target=_refresh_loop, args=(stop,), daemon=True, name="bm25-refresh").start()


@app.on_event("shutdown")
def _stop_refresh() -> None:
    if "stop" in _state:
        _state["stop"].set()


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=5, ge=1, le=20)
    role: str | None = None


@app.get("/health")
def health() -> dict:
    _ready()
    return {"status": "ok"}


@app.post("/reload")
def reload_index() -> dict:
    return {"chunks": len(_bm25(refresh=True).docs)}


class EmbedRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=32)


@app.post("/embed")
def embed(body: EmbedRequest) -> dict:
    """Vektor kueri (e5, ternormalisasi) untuk metrik answer relevancy di evaluasi RAGAS (backend/eval/run_ragas.py).
    Memakai model yang sudah dimuat layanan ini, jadi evaluasi tidak perlu memuat salinan model kedua."""
    embedder = _ready()[0]
    return {"vectors": [embedder.embed_query(t[:4000]) for t in body.texts]}


class PurgeRequest(BaseModel):
    document_id: uuid.UUID


@app.post("/purge")
def purge(body: PurgeRequest) -> dict:
    """Hapus semua vektor satu dokumen (dipanggil backend sebelum dokumen dihapus, F-04)."""
    document_id = str(body.document_id)
    _ready()[1].delete(where={"document_id": document_id})
    _removed.add(document_id)
    return {"document_id": document_id}


# Istilah sehari-hari mahasiswa yang berbeda dengan istilah resmi di dokumen. Contoh (23 Nov):
# "Kapan batas KRS?" dieskalasi karena dokumen Tel-U memakai "PRS"/"rencana studi" (18 potongan),
# sedangkan "KRS" hanya muncul di 3 potongan.
SYNONYMS = {
    "krs": "rencana studi PRS registrasi mata kuliah",
    "khs": "kartu hasil studi nilai",
    "her registrasi": "registrasi ulang pembayaran BPP",
    "ukt": "BPP biaya penyelenggaraan pendidikan",
    "sidang ta": "sidang tugas akhir",
    "skripsi": "tugas akhir",
    "matkul": "mata kuliah kurikulum",
    "kp": "kerja praktek KPPM pengabdian masyarakat",
    "magang": "kerja praktek KPPM MBKM",
    "dospem": "dosen pembimbing",
    "doswal": "dosen wali",
    "toefl": "EPrT skor bahasa Inggris",
    "flexible week": "FS Flexible Study Week kalender akademik",
}


def expand_query(query: str) -> str:
    low = query.lower()
    extra = [v for k, v in SYNONYMS.items() if re.search(rf"\b{re.escape(k)}\b", low)]
    return f"{query} ({' '.join(extra)})" if extra else query


@app.post("/search")
def do_search(body: SearchRequest) -> dict:
    """Hasil: {"hits": [...], "corrections": {salah ketik: koreksi}}. Salah ketik satu huruf dikoreksi dulu
    (kata koreksi ditambahkan ke kueri, lihat Speller), baru istilah sehari-hari diperluas (SYNONYMS).
    Potongan tetangga dari peringkat k+1..2k disambung ke hit-nya (attach_neighbours); jumlah hit tetap k."""
    embedder, collection = _ready()
    pool = max(body.k * 4, 20)
    bm25 = _bm25()
    query, corrections = bm25.speller.fix(body.query)
    query = expand_query(query)
    vector_hits = [
        h for h in search(query, embedder, collection, k=pool, role=body.role)
        if h.document_id not in bm25.excluded_documents and h.document_id not in _removed and not is_toc(h.text)
    ]
    # Catatan: BM25 belum memfilter peran. Aman selama semua dokumen "publik" (scope mahasiswa; halaman admin
    # tidak menyediakan pembatasan peran).
    keyword_hits = [h for h in bm25.search(query, k=pool) if h.document_id not in _removed]
    ranked = fuse(vector_hits, keyword_hits, k=body.k * 2)
    hits = attach_neighbours(ranked[: body.k], ranked[body.k :])
    return {"hits": [asdict(h) for h in hits], "corrections": corrections}
