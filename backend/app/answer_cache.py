"""Cache jawaban (16 Des 2026): pertanyaan yang sama dengan bahan yang sama dijawab dari cache, tanpa memanggil model.

Kenapa: banyak mahasiswa mengirim teks yang persis sama (tombol saran, contoh pertanyaan, autocomplete), sedangkan
kuota harian model cloud terbatas (Gemini free tier 500 permintaan per model) dan model lokal lambat.

Kunci cache = pertanyaan yang sudah dinormalkan (huruf kecil, tanpa tanda baca) + model yang diminta + prompt
sistem + ISI potongan dokumen yang terambil. Karena isi potongan ikut di kunci, dokumen yang diperbarui, dihapus,
atau ditambah (sehingga hasil pencarian berubah) otomatis tidak memakai jawaban lama. Hak akses per peran juga
ikut terjaga: peran yang melihat potongan berbeda mendapat kunci berbeda.

Yang TIDAK disimpan: jawaban eskalasi (mahasiswa yang mencoba lagi mendapat percobaan baru), pertanyaan berdata
pribadi atau berkata sensitif, dan jawaban yang dinilai "tidak membantu" (dibuang dari cache, lihat forget()).
Cache hanya di memori proses backend: hilang saat backend dimulai ulang.
"""

import hashlib
import re
import threading
import time
from collections import OrderedDict

from app.core.config import get_settings

# Naikkan bila cara membuat jawaban berubah tanpa mengubah prompt (mis. pasca-pemrosesan sitasi/daftar).
VERSION = "1"

_store: "OrderedDict[str, tuple[float, dict]]" = OrderedDict()
_by_message: "OrderedDict[str, str]" = OrderedDict()  # id pesan jawaban -> kunci, untuk umpan balik
_lock = threading.Lock()
_stats = {"hits": 0, "misses": 0}


def normalize(question: str) -> str:
    return " ".join(re.findall(r"\w+", question.lower()))


def make_key(question: str, provider_key: tuple[str, str], prompt: str, hits: list[dict]) -> str:
    h = hashlib.sha256()
    for part in (VERSION, prompt, *provider_key, normalize(question)):
        h.update(part.encode("utf-8"))
        h.update(b"\x00")
    for hit in hits:
        h.update(f"{hit.get('document_id')}|{hit.get('page_number')}|{hit.get('title')}|{hit.get('text')}".encode("utf-8"))
        h.update(b"\x01")
    return h.hexdigest()


def get(key: str) -> dict | None:
    s = get_settings()
    with _lock:
        item = _store.get(key)
        if item is None or item[0] < time.time() - s.chat_cache_ttl_hours * 3600:
            _store.pop(key, None)
            _stats["misses"] += 1
            return None
        _store.move_to_end(key)
        _stats["hits"] += 1
        return dict(item[1])


def put(key: str, value: dict) -> None:
    s = get_settings()
    with _lock:
        _store[key] = (time.time(), dict(value))
        _store.move_to_end(key)
        while len(_store) > s.chat_cache_max_entries:
            _store.popitem(last=False)


def remember_message(message_id: str, key: str) -> None:
    with _lock:
        _by_message[message_id] = key
        while len(_by_message) > 5000:
            _by_message.popitem(last=False)


def forget(message_id: str) -> bool:
    """Buang jawaban yang dinilai tidak membantu, supaya penanya berikutnya mendapat jawaban baru."""
    with _lock:
        key = _by_message.get(message_id)
        return key is not None and _store.pop(key, None) is not None


def clear() -> int:
    with _lock:
        n = len(_store)
        _store.clear()
        _by_message.clear()
        _stats.update(hits=0, misses=0)
        return n


def stats() -> dict:
    with _lock:
        return {"entries": len(_store), **_stats}
