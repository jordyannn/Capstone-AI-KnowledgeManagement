"""Hybrid retrieval: vektor (e5) + BM25 kata kunci, digabung berselang-seling (lihat `fuse`).

Alasan: pada korpus berbahasa Indonesia, skor e5-small terkompresi (0,82–0,88) dan kalah untuk
pertanyaan yang bergantung pada istilah spesifik ("TAK", "sempro", "BPP"). Eksperimen Retrieval
(19 Okt 2026) menunjukkan hybrid BM25 + judul menaikkan top-1 15 -> 18 dari 20 pertanyaan.
BM25 ditulis tanpa dependensi tambahan supaya image worker tidak perlu dibangun ulang.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, replace

from app.retrieval.search import Hit

_TOKEN = re.compile(r"[a-z0-9]+")
# Kata fungsi bahasa Indonesia yang tidak membantu pencarian.
_STOP = set(
    "yang dan di ke dari untuk pada dengan atau ini itu adalah dalam akan apa bagaimana berapa kapan siapa "
    "saya kami anda tidak bisa dapat harus ada oleh sebagai juga serta para tersebut agar bila jika".split()
)


# Kategori yang di luar cakupan layanan mahasiswa aktif (ADR-003): info penerimaan mahasiswa baru.
EXCLUDED_CATEGORIES = {"pmb"}


_SUFFIXES = ("nya", "kan", "lah", "kah", "an")
_PREFIXES = ("meng", "meny", "mem", "men", "me", "peng", "peny", "pem", "pen", "per", "pe", "ber", "ter", "di", "ke")


def stem(token: str) -> str:
    """Stemmer ringan bahasa Indonesia, hanya untuk BM25 (query dan dokumen memakai aturan yang sama).

    Cukup agar "mendaftar"/"pendaftaran" -> "daftar", "prasyarat"/"persyaratan" -> "syarat",
    "pembayaran" -> "bayar". Tidak harus benar secara linguistik, yang penting konsisten."""
    t = token
    if t.isdigit() or len(t) < 5:
        return t
    for suf in _SUFFIXES:
        if t.endswith(suf) and len(t) - len(suf) >= 4:
            t = t[: -len(suf)]
            break
    if t.startswith("pra") and len(t) - 3 >= 5:
        return t[3:]
    for pre in _PREFIXES:
        if t.startswith(pre) and len(t) - len(pre) >= 3:
            return t[len(pre):]
    return t


def tokenize(text: str) -> list[str]:
    return [stem(t) for t in _TOKEN.findall(text.lower()) if t not in _STOP and len(t) > 1]


_DOTS = re.compile(r"\.{5,}")
# Judul bagian di awal potongan (boleh didahului nomor halaman), mis. "III.1.2 Syarat Mengikuti Sidang Tugas Akhir".
_LEADING_HEADING = re.compile(
    r"^\s*(?:\d{1,3}\s*\n)?\s*((?:BAB\s+[IVX\d]+|[IVX]+\.\d+(?:\.\d+)*\.?|\d{1,2}\.\d{1,2}(?:\.\d{1,2})*\.?|Pasal\s+\d+)[^\n]{0,90})"
)
HEADING_WEIGHT = 2  # kata judul bagian dihitung tambahan 2x di BM25


def leading_heading(text: str) -> str:
    m = _LEADING_HEADING.match(text)
    return m.group(1) if m else ""


def is_toc(text: str) -> bool:
    """Potongan daftar isi ("Pasal 12 ....... 11") cocok dengan banyak kata kunci tapi tidak berisi jawaban."""
    return len(_DOTS.findall(text)) >= 3


_WORD = re.compile(r"[a-z]+")


def _deletes1(word: str) -> set[str]:
    return {word[:i] + word[i + 1:] for i in range(len(word))}


_KEY_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")


def _keyboard_neighbours() -> dict[str, frozenset[str]]:
    """Tombol yang bersebelahan di keyboard QWERTY (perkiraan: kiri/kanan, dan tiga tombol terdekat di baris atas/bawah)."""
    near: dict[str, set[str]] = {}
    for r, row in enumerate(_KEY_ROWS):
        for i, key in enumerate(row):
            around = near.setdefault(key, set())
            around.update(row[j] for j in (i - 1, i + 1) if 0 <= j < len(row))
            for other in (r - 1, r + 1):
                if 0 <= other < len(_KEY_ROWS):
                    around.update(_KEY_ROWS[other][j] for j in (i - 1, i, i + 1) if 0 <= j < len(_KEY_ROWS[other]))
    return {k: frozenset(v) for k, v in near.items()}


_NEAR_KEYS = _keyboard_neighbours()


def plausible_typo(typed: str, word: str) -> bool:
    """Satu huruf diganti hanya dianggap salah ketik bila tombolnya bersebelahan ("sudang" -> "sidang"), bukan kata
    lain yang kebetulan mirip ("resep" bukan salah ketik "reset", "rendang" bukan "rentang"). Huruf kurang, lebih,
    atau tertukar selalu dianggap salah ketik."""
    if len(typed) != len(word):
        return True
    diff = [i for i in range(len(typed)) if typed[i] != word[i]]
    return len(diff) != 1 or word[diff[0]] in _NEAR_KEYS.get(typed[diff[0]], frozenset())


def within_one_edit(a: str, b: str) -> bool:
    """Jarak Damerau-Levenshtein <= 1: satu huruf disisipkan, dihapus, diganti, atau dua huruf bersebelahan tertukar."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(short) and short[i] == long_[i]:
        i += 1
    return short[i:] == long_[i + 1:]


# Kata tidak baku yang sering ditulis mahasiswa. Bukan salah ketik, jadi tidak "dikoreksi" (mis. "gimana" -> "dimana").
_INFORMAL = frozenset(
    "gimana gmana gimane kenapa knapa ngapain nggak ngga enggak engga gitu gituu begitu kayak kayaknya banget "
    "bener beneran emang emangnya sampe pengen pingin udah udahan belom belum gapapa makasih terimakasih tolong "
    "dimana kemana darimana kapankah berapakah bagaimanakah apakah".split()
)


class Speller:
    """Koreksi salah ketik satu huruf (16 Des 2026), mis. "yudisum" -> "yudisium", "persyratan" -> "persyaratan".

    Mahasiswa sering salah ketik, dan BM25 tidak menemukan kata yang tidak persis sama. Hanya kata yang TIDAK ada
    di korpus (minimal 5 huruf) yang dikoreksi, ke kata korpus terdekat (Damerau-Levenshtein 1) yang paling sering
    muncul. Kata hasil koreksi DITAMBAHKAN ke kueri, bukan mengganti: koreksi yang keliru hanya menambah satu kata.
    Indeks memakai varian "hapus satu huruf" (gaya SymSpell) supaya pencarian kandidat cepat."""

    MIN_QUERY_LEN = 5

    def __init__(self, counts: Counter, known_stems: set[str] | None = None):
        self.counts = counts
        # Bentuk dasar yang ada di korpus: "bayar" tidak muncul persis, tetapi "pembayaran" ada, jadi bukan salah ketik.
        self.known_stems = known_stems or set()
        self.index: dict[str, list[str]] = {}
        for word, n in counts.items():
            if len(word) < self.MIN_QUERY_LEN - 1 or n < 2:
                continue
            for variant in _deletes1(word) | {word}:
                self.index.setdefault(variant, []).append(word)

    def correct(self, word: str) -> str | None:
        if (len(word) < self.MIN_QUERY_LEN or word in self.counts or word in _STOP or word in _INFORMAL
                or stem(word) in self.known_stems):
            return None
        candidates: set[str] = set()
        for variant in _deletes1(word) | {word}:
            candidates.update(self.index.get(variant, ()))
        found = [c for c in candidates if within_one_edit(word, c) and plausible_typo(word, c)]
        return max(found, key=lambda c: (self.counts[c], c)) if found else None

    def fix(self, query: str) -> tuple[str, dict[str, str]]:
        """(kueri + kata hasil koreksi dalam kurung, {salah ketik: koreksi})."""
        corrections = {w: c for w in dict.fromkeys(_WORD.findall(query.lower())) if (c := self.correct(w))}
        if not corrections:
            return query, {}
        return f"{query} ({' '.join(dict.fromkeys(corrections.values()))})", corrections


@dataclass
class _Doc:
    hit: Hit
    tf: Counter
    length: int


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs: list[_Doc] = []
        self.df: Counter = Counter()
        self.avgdl = 0.0
        self.excluded_documents: set[str] = set()  # dipakai juga untuk menyaring hasil vektor
        self.speller = Speller(Counter())

    @classmethod
    def from_collection(cls, collection) -> "BM25Index":
        index = cls()
        words: Counter = Counter()
        data = collection.get(include=["documents", "metadatas"])
        for text, meta in zip(data["documents"], data["metadatas"]):
            if meta.get("category") in EXCLUDED_CATEGORIES:
                index.excluded_documents.add(meta.get("document_id", ""))
                continue
            if is_toc(text):
                continue
            hit = Hit(
                score=0.0,
                title=meta.get("title", ""),
                source_url=meta.get("source_url", ""),
                page_number=meta.get("page_number", 0),
                chunk_index=meta.get("chunk_index", 0),
                document_id=meta.get("document_id", ""),
                allowed_roles=meta.get("allowed_roles", ""),
                text=text,
            )
            # Judul dokumen ikut diindeks, sama seperti teks embedding. Judul bagian di awal potongan diberi
            # bobot tambahan: setelah potongan dibagi per bagian (app/ingest/chunking.py), kata di judul itu
            # paling tepat menggambarkan isi potongan. Diuji 15 Des pada 42 soal: tidak ada yang turun,
            # "syarat sidang TA" peringkat 5 -> 4 dan Wisuda 3 -> 2 (MRR 0,787 -> 0,792).
            tokens = tokenize(f"{hit.title} {text}") + tokenize(leading_heading(text)) * HEADING_WEIGHT
            tf = Counter(tokens)
            index.docs.append(_Doc(hit, tf, len(tokens)))
            index.df.update(tf.keys())
            words.update(_WORD.findall(f"{hit.title} {text}".lower()))
        index.avgdl = sum(d.length for d in index.docs) / max(len(index.docs), 1)
        index.speller = Speller(words, set(index.df))
        return index

    def search(self, query: str, k: int) -> list[Hit]:
        terms = tokenize(query)
        n = len(self.docs)
        scored = []
        for d in self.docs:
            s = 0.0
            for t in terms:
                f = d.tf.get(t)
                if not f:
                    continue
                idf = math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                s += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * d.length / self.avgdl))
            if s > 0:
                scored.append((s, d.hit))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [h for _, h in scored[:k]]


def _key(h: Hit) -> tuple:
    return (h.document_id, h.page_number, h.chunk_index)



def fuse(vector_hits: list[Hit], bm25_hits: list[Hit], k: int) -> list[Hit]:
    """Gabungan berselang-seling (vektor, BM25, vektor, ...) tanpa duplikat.

    RRF murni diuji dulu, tetapi selalu memenangkan potongan yang muncul di kedua daftar meski
    tidak relevan, sehingga potongan BM25 peringkat 1 yang tepat (mis. nota dinas TAK) terdorong
    keluar. Berselang-seling menjamin kedua sumber mendapat tempat di konteks LLM.
    Skor yang dikembalikan tetap skor cosine (0 bila hanya dari BM25)."""
    out: list[Hit] = []
    seen: set[tuple] = set()
    for pair in zip(vector_hits + [None] * len(bm25_hits), bm25_hits + [None] * len(vector_hits)):
        for h in pair:
            if h is None or _key(h) in seen:
                continue
            seen.add(_key(h))
            out.append(h)
            if len(out) == k:
                return out
    return out


def _join(a: str, b: str) -> str:
    """Sambung dua potongan berurutan tanpa mengulang bagian yang tumpang tindih (overlap chunking 200 karakter)."""
    for n in range(min(len(a), len(b), 400), 20, -1):
        if a.endswith(b[:n]):
            return a + b[n:]
    return f"{a}\n{b}"


def attach_neighbours(top: list[Hit], rest: list[Hit]) -> list[Hit]:
    """Potongan tetangga (chunk_index +-1, dokumen dan halaman sama) yang nyaris lolos, yaitu ada di `rest`
    (peringkat berikutnya hasil fuse), disambung ke hit-nya. Jawaban yang terbelah di batas potongan (mis. definisi
    SSO di potongan 0, tautan panduannya di potongan 1) jadi utuh tanpa mengambil slot sumber lain.

    Simulasi 16 Des 2026 pada 56 soal eval (tanpa LLM, fakta kunci ada di konteks atau tidak): 52 -> 55 soal,
    termasuk kal-05 dan ta-01 yang gagal di eval, dengan konteks +10%. Menaikkan top-k 4 -> 5: 53 soal, konteks +27%."""
    used: set[int] = set()
    out: list[Hit] = []
    for h in top:
        text = h.text
        for i, c in enumerate(rest):
            if i in used or (c.document_id, c.page_number) != (h.document_id, h.page_number):
                continue
            if c.chunk_index == h.chunk_index + 1:
                text = _join(text, c.text)
            elif c.chunk_index == h.chunk_index - 1:
                text = _join(c.text, text)
            else:
                continue
            used.add(i)
        out.append(replace(h, text=text) if text != h.text else h)
    return out
