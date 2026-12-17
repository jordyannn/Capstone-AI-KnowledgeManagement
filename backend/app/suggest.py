"""Saran pertanyaan: autocomplete saat mengetik dan "Mungkin maksud Anda" setelah jawaban gagal (usulan uji 15 Des).

Masalahnya: mahasiswa sering mengetik kata kunci ("SAGE", "mata kuliah") atau istilah yang berbeda dengan dokumen
("peminatan SAGE"), lalu dieskalasi padahal jawabannya ada. Saran membantu di dua titik:
1. Saat mengetik (POST /api/chat/suggest): pertanyaan dan topik yang cocok dengan kata yang sedang diketik, supaya
   mahasiswa memakai kalimat yang dikenali sistem sebelum mengirim.
2. Setelah jawaban (ChatResponse.suggestions): bila dieskalasi, "Mungkin maksud Anda"; bila pertanyaannya hanya kata
   kunci, "Pertanyaan terkait" untuk mempersempit (mis. "mata kuliah" -> mata kuliah semester 1, 2, ...).

Sumber saran, sengaja tanpa model bahasa: dipanggil di tiap ketikan jadi harus cepat (uji 15 Des: ±2 ms), hasilnya
bisa diuji, dan tidak bisa mengarang pertanyaan yang jawabannya tidak ada.
- Pertanyaan contoh (app/saran_pertanyaan.txt): hanya pertanyaan yang sudah diuji terjawab
  (backend/eval/run_saran.py).
- Topik dari basis pengetahuan: judul dokumen dan judul bagian ("Pasal 56 Cuti Akademik", "III.1.2 Syarat ...")
  dokumen yang sudah terindeks, hanya kategori layanan mahasiswa (tanpa berita dan PMB), dan hanya dokumen yang
  boleh dibaca peran pengguna. Topik dikirim sebagai kalimat ("Jelaskan tentang Cuti Akademik menurut Pedoman ...")
  supaya mahasiswa sekaligus melihat contoh kalimat yang dikenali.
Pertanyaan pengguna lain sengaja TIDAK dipakai sebagai saran: bisa memuat data pribadi dan belum tentu terjawab.

Pencocokan per kata: sama persis, kata dasar (stemmer yang sama dengan BM25), awalan untuk kata yang sedang
diketik, singkatan umum (ta, kp, matkul, ...), atau salah ketik 1-2 huruf (jarak edit, termasuk huruf tertukar).
Kata umum yang ada di banyak judul (nama kampus, kota, prodi, tahun) tidak cukup untuk memunculkan saran, dan
setidaknya satu kata penting harus ada di label saran itu sendiri (bukan hanya di judul dokumennya). Tanpa dua
aturan ini, "cuaca jakarta" disarankan "Buku Kurikulum ... Kampus Jakarta" dan "kp" disarankan bab "Penutup"
Buku Pedoman KPPM.
"""

import math
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest.chunking import heading_lines
from app.models import Chunk, Document
from app.models.document import STATUS_INDEXED
from app.retrieval.access import can_access
from app.retrieval.hybrid import is_toc, stem

# Di samping modul ini, bukan di app/data/: aturan "data/" di .gitignore (untuk folder korpus) ikut menutup folder itu.
QUESTIONS_FILE = Path(__file__).parent / "saran_pertanyaan.txt"
# Kategori dokumen yang judulnya layak jadi saran. Berita dan PMB tidak: judulnya bukan topik layanan mahasiswa.
TOPIC_CATEGORIES = (
    "akademik", "tugas_akhir", "kp_magang", "kemahasiswaan", "layanan_prodi", "layanan_kampus", "keuangan", "profil_prodi",
)
SOURCE_CURATED = "kurasi"  # dokumen yang ditulis tim prodi untuk menjawab pertanyaan mahasiswa (app/etl/load_kurasi.py)
CACHE_SECONDS = 300  # dokumen baru/terhapus ikut berubah di saran paling lambat 5 menit kemudian

KIND_QUESTION = "pertanyaan"
KIND_TOPIC = "topik"


class Suggestion(BaseModel):
    text: str  # kalimat yang dikirim sebagai pertanyaan bila saran dipilih
    label: str  # yang ditampilkan di daftar saran
    kind: str  # "pertanyaan" (contoh yang sudah diuji) | "topik" (judul dokumen/bagian)
    source: str | None = None  # asal judul bagian, mis. "Pedoman Akademik Universitas Telkom 2026, hal. 51"


_WORD = re.compile(r"[a-z0-9]+")
# Kata tanya dan kata fungsi: tidak menentukan topik, jadi diabaikan.
_STOP = frozenset(
    "apa apakah bagaimana gimana gmn berapa kapan siapa mana dimana kenapa mengapa yang yg dan atau di ke dari "
    "untuk pada dengan dalam itu ini saja aja sih dong deh ya adalah ada bisa boleh saya aku kami tentang soal "
    "mau ingin tolong jelaskan sebutkan info kalau kalo klo terus trus lalu nya kah menurut".split()
)
_QUESTION_WORDS = frozenset(
    "apa apakah bagaimana gimana gmn berapa kapan siapa mana dimana kenapa mengapa bisakah bolehkah adakah "
    "jelaskan sebutkan tolong".split()
)
# Kata yang ada di banyak judul. Ikut menambah nilai bila cocok, tetapi sendirian tidak memunculkan saran.
_GENERIC = frozenset(
    "telkom tel universitas university kampus jakarta bandung surabaya purwokerto indonesia indonesian s1 s2 s3 d3 "
    "sistem informasi prodi program studi fakultas fri mahasiswa buku pedoman panduan 2022 2023 2024 2025 2026 "
    "2027".split()
)
# Singkatan sehari-hari -> kata di dokumen. Satu kata kueri dianggap cocok bila SEMUA kata salah satu frasa ada.
_SYNONYMS: dict[str, tuple[str, ...]] = {
    "ta": ("tugas akhir",),
    "skripsi": ("tugas akhir",),
    "kp": ("kerja praktek", "kppm"),
    "magang": ("kerja praktek", "kppm", "mbkm"),
    "matkul": ("mata kuliah",),
    "mk": ("mata kuliah",),
    "krs": ("rencana studi", "prs"),
    "lab": ("laboratorium",),
    "sempro": ("seminar proposal",),
    "dospem": ("dosen pembimbing",),
    "doswal": ("dosen wali",),
    "toefl": ("eprt", "bahasa asing"),
    "eprt": ("bahasa asing",),
    "ukt": ("bpp",),
    "wa": ("whatsapp",),
    "her": ("registrasi",),
    "heregistrasi": ("registrasi",),
    "ipk": ("indeks prestasi",),
    "ips": ("indeks prestasi",),
    "uts": ("ujian tengah semester",),
    "uas": ("ujian akhir semester",),
    "dosbing": ("dosen pembimbing",),
    "absen": ("kehadiran",),
    "presensi": ("kehadiran",),
}
# Jenjang lain. Chatbot menjawab untuk S1 kecuali jenjang lain disebut (SYSTEM_PROMPT di app/api/chat.py), jadi
# saran tentang jenjang lain diturunkan kecuali pengguna menyebutnya.
_OTHER_LEVELS = frozenset("s2 s3 d3 magister doktor diploma pascasarjana".split())
_PLACEHOLDER = re.compile(r"\[[A-Z_]+\]")  # data pribadi yang sudah disamarkan, mis. [SUREL] (app/core/pii.py)
# Penomoran di depan judul bagian, dibuang dari label: "III.1.2 ", "Pasal 56 ", "2.3 ", "BAB IV ".
_NUMBERING = re.compile(
    r"^\s*(?:BAB\s+[IVX\d]+|[IVX]+\.\d+(?:\.\d+)*\.?|\d{1,2}\.\d{1,2}(?:\.\d{1,2})*\.?|Pasal\s+\d+)\s*[.:\-–]?\s*",
    re.IGNORECASE,
)
# Judul bagian yang hanya penanda struktur buku atau terlalu umum untuk ditanyakan tanpa konteks
# (daftar dari uji 15 Des terhadap basis pengetahuan).
_STRUCTURAL = frozenset({
    "pendahuluan", "penutup", "kata pengantar", "daftar isi", "daftar tabel", "daftar gambar", "daftar lampiran",
    "lampiran", "daftar pustaka", "referensi", "acuan", "acuan lainnya", "ringkasan", "abstrak", "kesimpulan",
    "saran", "kesimpulan dan saran", "analisis", "data", "literatur", "mampu", "pengertian", "peralihan",
})
_ACRONYMS = frozenset(
    "ai bpp d3 delta fri ipk ips it kp kppm krs ksm lms mbkm pjj prs s1 s2 s3 sage si sk sks ta tak ti toefl toss uas "
    "ukt uts".split()
)
_SMALL_WORDS = frozenset("dan di ke dari untuk yang atau pada dengan dalam oleh serta bagi".split())

W_EXACT, W_STEM, W_SYNONYM, W_PREFIX, W_FUZZY = 1.0, 0.9, 0.9, 0.8, 0.6
CONTEXT_FACTOR = 0.5  # kata yang cocok hanya di judul dokumen (untuk judul bagian) bernilai separuh
BOOST_QUESTION, BOOST_CURATED, BOOST_TITLE, BOOST_HEADING = 0.2, 0.2, 0.1, 0.0
PENALTY_OTHER_LEVEL = 0.15


def words(text: str) -> list[str]:
    """Kata isi, huruf kecil, tanpa kata tanya/fungsi dan tanpa placeholder data pribadi. Angka tetap ("semester 3")."""
    out = []
    for w in _WORD.findall(_PLACEHOLDER.sub(" ", text).lower()):
        if w not in _STOP and (len(w) >= 2 or w.isdigit()) and w not in out:
            out.append(w)
    return out


def is_keyword_query(question: str) -> bool:
    """Hanya kata kunci/topik, bukan kalimat tanya: "SAGE", "mata kuliah", "cuti akademik"."""
    tokens = _WORD.findall(_PLACEHOLDER.sub(" ", question).lower())
    return 0 < len(tokens) <= 4 and "?" not in question and not (set(tokens) & _QUESTION_WORDS)


def _title_case(label: str) -> str:
    """ "TATA TERTIB UJIAN TENGAH SEMESTER" -> "Tata Tertib Ujian Tengah Semester"; singkatan tetap kapital."""
    def fix(m: re.Match) -> str:
        w = m.group()
        if w.lower() in _ACRONYMS or re.fullmatch(r"[IVX]+", w):
            return w
        if m.start() > 0 and w.lower() in _SMALL_WORDS:
            return w.lower()
        return w.capitalize()

    return re.sub(r"[A-Za-z0-9]+", fix, label)


def clean_heading(heading: str) -> str:
    """ "III.1.2 Syarat Mengikuti Sidang Tugas Akhir" -> "Syarat Mengikuti Sidang Tugas Akhir". Kosong bila tidak layak
    jadi topik: hanya nomor, penanda struktur buku ("Pendahuluan"), baris daftar isi, atau kalimat isi."""
    raw = re.sub(r"\s+", " ", _NUMBERING.sub("", heading)).strip()
    label = raw.strip(" .:-–")
    if label.isupper():
        label = _title_case(label)
    if (
        not 4 <= len(label) <= 90
        or sum(c.isalpha() for c in label) < 4
        or "...." in label
        or "…" in label
        or not (label[0].isupper() or label[0].isdigit())
        or len(label.split()) > 12
        or (raw.endswith(".") and len(label.split()) > 6)  # kalimat, bukan judul
        or label.lower() in _STRUCTURAL
    ):
        return ""
    return label


def _edit_distance_within(a: str, b: str, limit: int) -> bool:
    """Jarak edit (sisip, hapus, ganti, tukar dua huruf bersebelahan) <= limit, berhenti lebih awal bila lewat."""
    if abs(len(a) - len(b)) > limit:
        return False
    before: list[int] = []
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            v = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                v = min(v, before[j - 2] + 1)
            cur[j] = v
        if min(cur) > limit:
            return False
        before, prev = prev, cur
    return prev[-1] <= limit


def _typo_limit(word: str) -> int:
    return 0 if len(word) < 4 else 1 if len(word) <= 7 else 2


@dataclass(frozen=True)
class _Item:
    suggestion: Suggestion
    words: frozenset[str]  # kata label
    stems: frozenset[str]
    context: frozenset[str]  # kata judul dokumen (untuk judul bagian): menambah nilai, tidak cukup sendirian
    context_stems: frozenset[str]
    core: int  # jumlah kata label yang bukan kata umum
    boost: float
    roles: tuple[str, ...] = ()  # allowed_roles dokumen; kosong = pertanyaan contoh (boleh untuk semua)
    document_id: str | None = None
    title: str | None = None


def _item(suggestion: Suggestion, boost: float, context: str = "", roles=(), document_id=None, title=None) -> _Item:
    label_words = words(suggestion.label)
    context_words = frozenset(words(context)) - set(label_words)
    return _Item(
        suggestion,
        frozenset(label_words),
        frozenset(stem(w) for w in label_words),
        context_words,
        frozenset(stem(w) for w in context_words),
        max(sum(1 for w in label_words if w not in _GENERIC), 1),
        boost,
        tuple(roles),
        document_id,
        title,
    )


@dataclass
class _Index:
    items: list[_Item]
    vocabulary: frozenset[str]
    built: float


def load_questions(path: Path = QUESTIONS_FILE) -> list[str]:
    if not path.exists():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def build_index(db: Session, questions: list[str] | None = None) -> _Index:
    questions = load_questions() if questions is None else questions
    items = [_item(Suggestion(text=q, label=q, kind=KIND_QUESTION), BOOST_QUESTION) for q in questions]
    seen = {q.lower() for q in questions}
    docs = db.execute(
        select(Document.id, Document.title, Document.source_type, Document.allowed_roles)
        .where(Document.status == STATUS_INDEXED, Document.category.in_(TOPIC_CATEGORIES))
        .order_by(Document.title)
    ).all()
    for doc_id, title, source_type, roles in docs:
        if title.lower() in seen:
            continue
        seen.add(title.lower())
        text = title if title.rstrip().endswith("?") else f"Jelaskan tentang {title}"
        items.append(_item(
            Suggestion(text=text, label=title, kind=KIND_TOPIC),
            BOOST_CURATED if source_type == SOURCE_CURATED else BOOST_TITLE,
            roles=roles or (), document_id=str(doc_id), title=title,
        ))
    chunks = db.execute(
        select(Chunk.document_id, Chunk.page_number, Chunk.text, Document.title, Document.allowed_roles)
        .join(Document, Chunk.document_id == Document.id)
        .where(Document.status == STATUS_INDEXED, Document.category.in_(TOPIC_CATEGORIES))
        .order_by(Document.title, Chunk.page_number, Chunk.chunk_index)
    ).all()
    for doc_id, page, text, title, roles in chunks:
        if is_toc(text):  # daftar isi: judulnya ada, isinya di halaman lain
            continue
        for heading in heading_lines(text):
            label = clean_heading(heading)
            key = f"{label} — {title}".lower()
            if not label or label.lower() in seen or key in seen:
                continue
            seen.add(key)
            suggestion = Suggestion(
                text=f"Jelaskan tentang {label} menurut {title}", label=label, kind=KIND_TOPIC,
                source=f"{title}, hal. {page}",
            )
            items.append(_item(suggestion, BOOST_HEADING, context=title, roles=roles or (), document_id=str(doc_id),
                               title=title))
    vocabulary = frozenset(w for it in items for w in it.words | it.context)
    return _Index(items, vocabulary, time.monotonic())


_lock = threading.Lock()
_cache: _Index | None = None


def get_index(db: Session) -> _Index:
    """Indeks saran, dibangun ulang tiap CACHE_SECONDS. Selama dibangun ulang, permintaan lain memakai indeks lama."""
    global _cache
    cache = _cache
    if cache is not None and time.monotonic() - cache.built < CACHE_SECONDS:
        return cache
    if not _lock.acquire(blocking=cache is None):
        return cache  # permintaan lain sedang membangun ulang
    try:
        if _cache is None or time.monotonic() - _cache.built >= CACHE_SECONDS:
            _cache = build_index(db)
        return _cache
    finally:
        _lock.release()


def invalidate() -> None:
    global _cache
    _cache = None


def _typo_matches(word: str, vocabulary: frozenset[str], partial: bool) -> frozenset[str]:
    """Kata di kosakata yang mirip `word` (salah ketik). Untuk kata yang sedang diketik, awalannya juga dicek."""
    limit = _typo_limit(word)
    if not limit:
        return frozenset()
    out = set()
    for v in vocabulary:
        if _edit_distance_within(word, v, limit):
            out.add(v)
        # Awalan kata yang sedang diketik ("yudisum" -> "yudisium..."). Huruf pertama dianggap benar: salah ketik
        # di huruf pertama jarang, dan syarat ini memangkas sebagian besar perbandingan.
        elif partial and len(v) > len(word) and v[0] == word[0] and any(
            _edit_distance_within(word, v[:n], 1) for n in (len(word) - 1, len(word), len(word) + 1)
        ):
            out.add(v)
    return frozenset(out)


@dataclass(frozen=True)
class _QueryWord:
    word: str
    stem: str
    partial: bool  # kata terakhir yang belum selesai diketik
    typos: frozenset[str]

    @property
    def generic(self) -> bool:
        return self.word in _GENERIC

    def match(self, words: frozenset[str], stems: frozenset[str]) -> tuple[float, int]:
        """(bobot, jumlah kata label yang tercakup). Sinonim "ta" mencakup dua kata: "tugas akhir"."""
        if not words:
            return 0.0, 0
        if self.word in words:
            return W_EXACT, 1
        if self.stem in stems:
            return W_STEM, 1
        for phrase in _SYNONYMS.get(self.word, ()):
            parts = phrase.split()
            if all(p in words for p in parts):
                return W_SYNONYM, len(parts)
        if self.partial and len(self.word) >= 2 and any(w.startswith(self.word) for w in words):
            return W_PREFIX, 1
        if self.typos & words:
            return W_FUZZY, 1
        return 0.0, 0


def _query(text: str, vocabulary: frozenset[str], typing: bool) -> list[_QueryWord]:
    tokens = words(text)
    partial_last = typing and bool(tokens) and not re.search(r"[\s?.!,]$", text)
    out = []
    for i, w in enumerate(tokens):
        partial = partial_last and i == len(tokens) - 1
        if partial and len(w) < 2:
            continue  # satu huruf yang baru diketik belum bisa dicocokkan
        known = w in vocabulary or (partial and any(v.startswith(w) for v in vocabulary))
        out.append(_QueryWord(w, stem(w), partial, frozenset() if known else _typo_matches(w, vocabulary, partial)))
    return out


def _rank(
    index: _Index,
    text: str,
    role: str | None,
    *,
    typing: bool,
    require_all: bool,
    limit: int,
    boost_documents: frozenset[str] = frozenset(),
    exclude_titles: frozenset[str] = frozenset(),
) -> list[Suggestion]:
    query = _query(text, index.vocabulary, typing)
    if not query:
        return []
    # Kata yang menentukan: kata umum ("jakarta", "sistem informasi") hanya dihitung bila tidak ada kata lain.
    counted = [q for q in query if not q.generic] or query
    needed = len(counted) if require_all else max(1, math.ceil(len(counted) / 2))
    asks_other_level = any(q.word in _OTHER_LEVELS for q in query)
    typed = text.strip().lower()
    scored = []
    for item in index.items:
        if item.roles and not can_access(role, list(item.roles)):
            continue
        if item.title in exclude_titles or item.suggestion.text.lower() == typed:
            continue
        in_label = {q.word: q.match(item.words, item.stems) for q in query}
        if not any(in_label[q.word][0] for q in counted):
            continue  # setidaknya satu kata penting harus ada di label saran itu sendiri
        weights = {
            q.word: in_label[q.word][0] or CONTEXT_FACTOR * q.match(item.context, item.context_stems)[0] for q in query
        }
        if sum(1 for q in counted if weights[q.word]) < needed:
            continue
        covered = sum(in_label[q.word][1] for q in counted)
        score = sum(weights.values()) / len(query) + 0.3 * min(covered / item.core, 1.0) + item.boost
        if item.document_id in boost_documents:
            score += 0.3  # dokumen ini juga ditemukan pencarian untuk pertanyaan yang sama
        if not asks_other_level and item.words & _OTHER_LEVELS:
            score -= PENALTY_OTHER_LEVEL
        scored.append((-score, len(item.suggestion.label), item.suggestion))
    scored.sort(key=lambda s: (s[0], s[1]))
    ranked = [s for _, _, s in scored]
    # Campuran: pertanyaan contoh lebih dulu, tetapi selalu sisakan tempat untuk topik bila ada.
    questions = [s for s in ranked if s.kind == KIND_QUESTION]
    topics = [s for s in ranked if s.kind == KIND_TOPIC]
    take_q = min(len(questions), math.ceil(limit * 2 / 3) if topics else limit)
    picked = questions[:take_q] + topics[: limit - take_q]
    picked += questions[take_q : take_q + limit - len(picked)]
    return picked[:limit]


def autocomplete(db: Session, text: str, role: str | None, limit: int = 6) -> list[Suggestion]:
    """Saran selagi mengetik: semua kata penting harus cocok; kata terakhir boleh baru awalannya."""
    return _rank(get_index(db), text, role, typing=True, require_all=True, limit=limit)


def did_you_mean(
    db: Session, question: str, role: str | None, found_documents: set[str], limit: int = 4,
    interpreted: str | None = None,
) -> list[Suggestion]:
    """Setelah eskalasi: saran yang memuat setidaknya separuh kata penting pertanyaan. Dokumen yang ikut ditemukan
    pencarian diberi nilai lebih. Pertanyaan di luar topik ("resep rendang") tidak cocok dengan apa pun.

    interpreted: tafsiran pertanyaan lanjutan (app/contextualize.py), mis. "kalau D3?" -> "Berapa poin TAK minimal
    untuk program D3?". Saran dari kata-kata mahasiswa sendiri didahulukan, karena tafsiran bisa keliru mencampur
    topik lama ("peminatan SAGE" sesudah bertanya soal yudisium). Tafsiran didahulukan hanya bila kata-kata itu
    tidak menyebut topik apa pun ("kalau D3?")."""
    index = get_index(db)

    def rank(text: str) -> list[Suggestion]:
        return _rank(index, text, role, typing=False, require_all=False, limit=limit,
                     boost_documents=frozenset(found_documents))

    found = rank(question)
    if interpreted and interpreted != question:
        others = rank(interpreted)
        if not _names_topic(question):
            found, others = others, found
        taken = {s.text for s in found}
        found += [s for s in others if s.text not in taken]
    return found[:limit]


def _names_topic(text: str) -> bool:
    """Ada kata isi selain kata umum dan angka: "peminatan SAGE" ya, "kalau D3?" dan "untuk 2026?" tidak."""
    return any(w not in _GENERIC and not w.isdigit() for w in words(text))


def related(db: Session, question: str, role: str | None, answered_titles: set[str], limit: int = 4) -> list[Suggestion]:
    """Setelah pertanyaan kata kunci terjawab ("mata kuliah"): pertanyaan dan topik lain untuk mempersempit, tanpa
    dokumen yang baru saja dipakai menjawab."""
    return _rank(get_index(db), question, role, typing=False, require_all=False, limit=limit,
                 exclude_titles=frozenset(answered_titles))
