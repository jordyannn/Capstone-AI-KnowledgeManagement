"""Klasifikasi niat dan routing pertanyaan (F-07).

Setiap pertanyaan masuk ke salah satu dari tiga jalur:

- "eskalasi"    : mahasiswa meminta dihubungkan dengan staf/manusia. Langsung ditawari eskalasi (F-10), tanpa
                  pencarian dokumen.
- "layanan"     : mahasiswa menanyakan tautan, formulir, aplikasi, atau tempat mengakses suatu layanan, DAN ada
                  tautan resmi yang cocok di direktori (F-08). Dijawab dengan kartu tautan, tanpa model bahasa.
- "pengetahuan" : selain itu. Dijawab dari basis pengetahuan (RAG). Tautan yang cocok ikut ditampilkan di bawah
                  jawaban; bila dokumen tidak cukup relevan, jawaban tetap ditawari eskalasi (F-09).

Klasifikasinya berbasis aturan dan kata kunci yang dikelola admin, bukan model bahasa: keputusannya bisa
dijelaskan, cepat, tidak memakai kuota, dan bisa diuji (tests/test_routing.py, eval/run_routing.py).
"""

import re
from dataclasses import dataclass, field
from typing import Protocol

from app.retrieval.hybrid import _STOP, stem

ROUTE_KNOWLEDGE = "pengetahuan"
ROUTE_SERVICE = "layanan"
ROUTE_ESCALATE = "eskalasi"
ROUTES = (ROUTE_KNOWLEDGE, ROUTE_SERVICE, ROUTE_ESCALATE)

MAX_LINKS = 3

# Siapa yang dimaksud "staf" dalam permintaan eskalasi. "dosen" sengaja tidak termasuk: pertanyaan tentang
# menghubungi dosen wali/pembimbing dijawab dari dokumen.
_HUMAN = r"(?:staf|staff|admin|administrator|petugas|operator|manusia|orang|cs|customer service|tata usaha|pihak prodi)(?:nya)?"
_ESCALATION = re.compile(
    # "bicara/chat/hubungkan ... staf": kata kerja komunikasi diikuti sasarannya dalam jarak dekat. Bentuk
    # "menghubungi" sengaja tidak masuk: "bagaimana cara menghubungi staf prodi?" menanyakan kontak, bukan meminta.
    rf"\b(?:bicara|berbicara|ngobrol|mengobrol|ngomong|chat|chatting|hubungkan|sambungkan|dihubungkan|disambungkan"
    rf"|terhubung|hubungi|kontak)\b[^?.!]{{0,25}}?\b{_HUMAN}\b"
    # "mau/minta/butuh ... ke/sama/dengan/bantuan staf"
    rf"|\b(?:mau|ingin|pengen|perlu|minta|butuh|tolong)\b[^?.!]{{0,15}}?\b(?:ke|sama|dengan|bantuan)\s+{_HUMAN}\b"
    r"|\blive\s?chat\b"
)
# Pesan pendek yang hanya menyebut staf, mis. "admin", "hubungi cs", "mau ke admin".
_ONLY_HUMAN = re.compile(rf"^\s*(?:(?:hubungi|panggil|minta|mau ke|ke)\s+)?{_HUMAN}\s*[.!?]*\s*$")

# Tanda pertanyaan tentang tempat mengakses layanan.
_SERVICE_CUE = re.compile(
    # Boleh berakhiran -nya: "linknya", "formulirnya", "aplikasinya".
    r"\b(?:link|tautan|url|situs|website|web|laman|portal|aplikasi|apk|app|form|formulir|gform|google form"
    r"|akses|mengakses|login|log in)(?:nya)?\b"
    r"|\b(?:di ?mana|ke ?mana)\b[^?.!]*\b(?:daftar|mendaftar|isi|mengisi|ajukan|mengajukan|unggah|mengunggah"
    r"|upload|submit|lapor|melapor|bayar|membayar|download|unduh|mengunduh|cek|mengecek)\b"
)

# Kata umum layanan tidak ikut dicocokkan: "link" atau "formulir" ada di hampir semua pertanyaan layanan,
# jadi tidak membedakan tautan yang satu dari yang lain.
_GENERIC = {
    stem(w)
    for w in "link tautan url situs website web laman portal aplikasi apk app form formulir gform google "
    "layanan halaman online resmi akses mengakses login".split()
}


class LinkLike(Protocol):
    title: str
    keywords: str


@dataclass
class Decision:
    route: str
    links: list = field(default_factory=list)  # tautan cocok, paling spesifik dulu (maks. MAX_LINKS)
    reason: str = ""


_WORD = re.compile(r"[a-z0-9]+")


def _terms(text: str) -> set[str]:
    # Seperti tokenize() BM25 (kata umum dibuang, imbuhan dipotong), tetapi angka satu digit tetap dihitung:
    # kata kunci "ta 1" tidak boleh cocok dengan semua pertanyaan yang menyebut "TA".
    return {stem(w) for w in _WORD.findall(text.lower()) if w not in _STOP and (len(w) > 1 or w.isdigit())} - _GENERIC


def wants_staff(text: str) -> bool:
    low = text.lower()
    return bool(_ESCALATION.search(low) or _ONLY_HUMAN.match(low))


def asks_for_service(text: str) -> bool:
    return bool(_SERVICE_CUE.search(text.lower()))


def match_links(question: str, links: list[LinkLike], limit: int = MAX_LINKS) -> list:
    """Tautan yang semua kata dari salah satu kata kuncinya (atau judulnya) ada di pertanyaan.

    Diurutkan dari kata kunci terpanjang yang cocok (paling spesifik), lalu jumlah kata kunci yang cocok.
    """
    asked = _terms(question)
    scored = []
    for link in links:
        best, hits = 0, 0
        for phrase in [link.title, *link.keywords.split(",")]:
            words = _terms(phrase)
            if words and words <= asked:
                best, hits = max(best, len(words)), hits + 1
        if best:
            scored.append((best, hits, link))
    scored.sort(key=lambda s: (-s[0], -s[1], s[2].title))
    return [link for _, _, link in scored[:limit]]


def classify(asked: str, question: str, links: list[LinkLike]) -> Decision:
    """asked: kata-kata mahasiswa sendiri; question: pertanyaan yang sudah berdiri sendiri (untuk pertanyaan
    lanjutan, sudah dilengkapi dari percakapan sebelumnya)."""
    if wants_staff(asked):
        return Decision(ROUTE_ESCALATE, reason="mahasiswa meminta dihubungkan dengan staf")
    matched = match_links(question, links)
    if matched and (asks_for_service(asked) or asks_for_service(question)):
        return Decision(ROUTE_SERVICE, matched, reason="menanyakan tautan layanan")
    return Decision(ROUTE_KNOWLEDGE, matched)


def service_answer(links: list[LinkLike]) -> str:
    titles = [link.title for link in links]
    names = titles[0] if len(titles) == 1 else ", ".join(titles[:-1]) + " atau " + titles[-1]
    return f"Silakan gunakan tautan resmi berikut: {names}."


STAFF_ANSWER = (
    "Baik, Anda bisa langsung terhubung dengan staf program studi. Tekan tombol Hubungi Admin di bawah: staf akan "
    "membalas lewat livechat bila sedang online, atau lewat tiket bila tidak."
)
