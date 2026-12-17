"""Memori percakapan dan pencarian ulang (hasil rapat 27 Nov 2026, butir 3).

Dua kemampuan, masing-masing satu panggilan model yang singkat:

1. standalone(): pertanyaan lanjutan ("kalau untuk D3?") ditulis ulang menjadi pertanyaan yang berdiri
   sendiri ("Berapa poin TAK minimal untuk lulus program D3?") memakai beberapa giliran terakhir. Yang
   dipakai untuk mencari DAN menjawab adalah pertanyaan hasil tulis ulang itu. Riwayat sengaja tidak
   ikut dikirim saat menjawab: jawaban lama bukan sumber, jadi jawaban baru tetap hanya bersandar pada
   potongan dokumen yang bisa disitasi.
   Pertanyaan yang sudah lengkap tidak ditulis ulang (needs_context), supaya topik lama tidak terbawa
   dan tidak ada tambahan waktu.

2. alternative_queries(): dipanggil HANYA bila pencarian pertama gagal (tidak ada dokumen yang mirip, atau
   model menyatakan konteks tidak memuat jawaban). Model mengusulkan istilah resmi yang mungkin dipakai
   dokumen, lalu pencarian diulang satu kali sebelum dieskalasi ke staf. Pertanyaan yang langsung
   terjawab tidak bertambah lambat.

Keluaran model di sini hanya dipakai sebagai kata pencarian, tidak pernah ditampilkan sebagai jawaban.
"""

import re
from dataclasses import dataclass

from app import llm
from app.core.config import get_settings

NOT_ACADEMIC = "DI_LUAR_TOPIK"


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str  # kosong bila dieskalasi


# Awalan dan kata rujukan yang menandai pertanyaan bergantung pada giliran sebelumnya.
_OPENERS = re.compile(
    r"^\s*(kalau|kalo|klo|terus|trus|lalu|dan|berarti|jadi|oh|oke|ok|tapi|bagaimana dengan|gimana dengan|"
    r"gimana kalau|bagaimana kalau|selain itu|maksudnya)\b",
    re.IGNORECASE,
)
_REFERENCES = re.compile(
    r"\b(itu|tersebut|tadi|di atas|yang mana|keduanya|begitu|"
    r"(?:syarat|cara|batas|berapa|kapan|biaya|sks|poin|durasi|lama|jadwal|dokumen|prosedur|alur|contoh|minimal|maksimal)nya)\b",
    re.IGNORECASE,
)
_SHORT_WORDS = 4


def needs_context(question: str) -> bool:
    """Apakah pertanyaan kemungkinan bergantung pada giliran sebelumnya? Salah tebak ke arah "ya" hanya
    menambah satu panggilan singkat, karena model diminta menyalin pertanyaan yang sudah lengkap."""
    words = re.findall(r"\w+", question)
    return len(words) <= _SHORT_WORDS or bool(_OPENERS.search(question)) or bool(_REFERENCES.search(question))


_MARKERS = re.compile(r"\s*\[\d+\]")
_NUMBER = re.compile(r"\d+")


def _history_text(turns: list[Turn]) -> str:
    lines = []
    for t in turns:
        lines.append(f"Mahasiswa: {t.question}")
        if t.answer:
            lines.append(f"Asisten: {_MARKERS.sub('', t.answer)[:300]}")
    return "\n".join(lines)


# Contoh kedua (ganti topik) ditambahkan setelah uji 15 Des 2026: kata kunci pendek tentang topik lain ("peminatan
# SAGE" sesudah bertanya soal yudisium) ikut dianggap lanjutan dan dicampur dengan topik lama, sehingga gagal
# ditemukan. Contoh dan istilah di prompt sengaja tidak ada di set uji (eval_followup.jsonl, tests/) supaya hasil
# uji tidak terbantu contoh yang sama.
_REWRITE_PROMPT = """Tugasmu menulis ulang PERTANYAAN LANJUTAN mahasiswa menjadi satu pertanyaan lengkap yang bisa dipahami tanpa membaca percakapan.
Aturan:
- Jika pertanyaan hanya bisa dipahami lewat percakapan (misalnya "kalau untuk S2?", "biayanya berapa?", "wajib datang langsung?"), lengkapi dengan topik dari PERCAKAPAN. Utamakan giliran terakhir.
- Jika pertanyaan menyebut topik lain yang belum dibahas, termasuk bila hanya berupa kata kunci atau nama (istilah, lab, layanan, mata kuliah, dokumen), itu pergantian topik: salin apa adanya tanpa topik lama.
- Jika pertanyaan sudah lengkap, salin apa adanya.
- Jangan menjawab. Jangan menambah angka, tanggal, atau syarat yang tidak ada di pertanyaan.
- Pertahankan singkatan dan istilah persis seperti ditulis mahasiswa (misalnya S2, SKPI, TOEFL); jangan menggantinya dengan kepanjangan atau istilah lain.
- Balas hanya dengan satu pertanyaan dalam satu baris, tanpa tanda kutip.

Contoh 1:
PERCAKAPAN:
Mahasiswa: Berapa lama masa berlaku kartu perpustakaan mahasiswa?
Asisten: Kartu perpustakaan berlaku satu tahun.
PERTANYAAN LANJUTAN: kalau untuk dosen?
Jawaban: Berapa lama masa berlaku kartu perpustakaan dosen?

Contoh 2:
PERCAKAPAN:
Mahasiswa: Berapa lama masa berlaku kartu perpustakaan mahasiswa?
Asisten: Kartu perpustakaan berlaku satu tahun.
PERTANYAAN LANJUTAN: beasiswa prestasi
Jawaban: beasiswa prestasi"""


def _first_line(text: str) -> str:
    for line in text.strip().splitlines():
        line = re.sub(r"^(jawaban|pertanyaan)\s*:\s*", "", line.strip(), flags=re.IGNORECASE).strip(" \"'“”")
        if line:
            return line
    return ""


def standalone(question: str, turns: list[Turn], provider: llm.Provider) -> str:
    """Pertanyaan yang berdiri sendiri. Kembali ke pertanyaan asli bila tidak perlu atau model gagal."""
    if not turns or not needs_context(question):
        return question
    history = _history_text(turns)
    try:
        out = _first_line(
            llm.generate_any(
                provider,
                [
                    {"role": "system", "content": _REWRITE_PROMPT},
                    {"role": "user", "content": f"PERCAKAPAN:\n{history}\nPERTANYAAN LANJUTAN: {question}\nJawaban:"},
                ],
                read_timeout=get_settings().llm_first_token_seconds,
            )[0]
        )
    except llm.LLMError:
        out = ""
    # Tolak keluaran yang bukan tulis ulang: kosong, terlalu panjang, atau menyelipkan angka baru (tanda
    # model menjawab). Penggantinya: pertanyaan sebelumnya + lanjutan, yang cukup untuk pencarian.
    known = set(_NUMBER.findall(question)) | {n for t in turns for n in _NUMBER.findall(t.question)}
    if not out or len(out) > 300 or not set(_NUMBER.findall(out)) <= known:
        return f"{turns[-1].question} {question}"
    # Uji 16 Des 2026 (model lokal): "bikinnya di mana?" ditulis ulang menjadi JAWABAN ("Surat Keputusan ... dibuat
    # di kantor Dekan."), dan "pendaftarannya kapan?" disalin apa adanya sehingga yang dicari pendaftaran beasiswa.
    if ("?" in question and "?" not in out) or (_same(out, question) and _bare_reference(question)):
        return f"{turns[-1].question} {question}"
    return out


# Kata tanya dan kata isi-kosong; sisanya kata yang menyebut topik.
_FILLER = frozenset(
    "apa apakah bagaimana gimana gmn berapa kapan siapa mana dimana di ke dari kenapa mengapa yang itu ini tersebut "
    "tadi terus trus lalu kalau kalo klo dong sih ya juga aja saja bisa boleh harus perlu".split()
)


def _same(a: str, b: str) -> bool:
    return re.findall(r"\w+", a.lower()) == re.findall(r"\w+", b.lower())


def _bare_reference(question: str) -> bool:
    """Pertanyaan yang topiknya hanya rujukan "-nya" ("pendaftarannya kapan?", "bikinnya di mana?"): tanpa
    percakapan sebelumnya tidak jelas apa yang ditanyakan, jadi tidak boleh disalin apa adanya."""
    content = [w for w in re.findall(r"[a-z]+", question.lower()) if w not in _FILLER]
    return bool(content) and all(w.endswith("nya") and len(w) > 5 for w in content)


_QUERIES_PROMPT = f"""Pencarian di dokumen resmi kampus (pedoman akademik, kalender pendidikan, kurikulum, panduan tugas akhir, kerja praktik, kegiatan kemahasiswaan, layanan prodi) gagal untuk pertanyaan mahasiswa berikut.
Tulis 3 kueri pencarian lain yang mencari informasi yang SAMA dengan istilah resmi atau kepanjangan singkatan yang mungkin dipakai dokumen.
Aturan:
- Satu kueri per baris, maksimal 10 kata, tanpa nomor dan tanpa penjelasan.
- Jangan menjawab pertanyaannya.
- Jika pertanyaan tidak berkaitan dengan urusan kuliah atau administrasi kampus, balas hanya: {NOT_ACADEMIC}"""


def alternative_queries(question: str, provider: llm.Provider) -> list[str]:
    """Maksimal 3 kueri alternatif, atau [] bila di luar topik / model gagal."""
    try:
        out = llm.generate_any(
            provider,
            [{"role": "system", "content": _QUERIES_PROMPT}, {"role": "user", "content": question}],
            read_timeout=get_settings().llm_first_token_seconds,
        )[0]
    except llm.LLMError:
        return []
    if NOT_ACADEMIC in out.upper():
        return []
    queries: list[str] = []
    for line in out.splitlines():
        q = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip(" \"'“”")
        if 3 <= len(q) <= 150 and q.lower() != question.lower() and q not in queries:
            queries.append(q)
    return queries[:3]
