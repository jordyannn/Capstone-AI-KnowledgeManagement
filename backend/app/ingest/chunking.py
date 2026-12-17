"""Memotong teks halaman menjadi chunk untuk embedding.

Halaman lebih dulu dibagi per bagian: bagian baru dimulai di baris judul (BAB, "III.1.2 Judul",
"2.3 Judul", "Pasal 56"). Bagian-bagian pendek yang berurutan digabung selama totalnya tidak melebihi
TARGET_CHARS; bagian yang lebih panjang dari MAX_CHARS dipotong lagi seperti biasa (dengan overlap).

Alasannya (15 Des): di Panduan TA hal. 16, judul "III.1.2 Syarat Mengikuti Sidang Tugas Akhir" beserta
daftar syaratnya berada satu chunk dengan sisa tabel publikasi dari bagian sebelumnya. Vektornya jadi
tercampur dan chunk itu baru muncul di peringkat 7-8 untuk "syarat sidang TA", padahal model hanya
membaca 4 teratas.

Invarian yang dijamin (dan diuji): untuk setiap chunk, text == page_text[char_start:char_end].
"""

import re
from dataclasses import dataclass

TARGET_CHARS = 1000  # batas bawah ideal; potongan dicari di antara TARGET dan MAX
MAX_CHARS = 1500
OVERLAP_CHARS = 200
MIN_SECTION_CHARS = 300  # bagian lebih pendek (nomor halaman, judul tanpa isi) selalu digabung

# Urutan preferensi tempat memotong: paragraf > baris > akhir kalimat > spasi.
_BOUNDARIES = ("\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ")

# Baris judul bagian. Huruf kapital setelah nomor dipakai supaya angka desimal ("3.00 ...") dan butir
# daftar tidak dianggap judul; "Pasal 35 Ayat 1 menyebutkan ..." adalah kalimat, bukan judul.
_HEADING = re.compile(
    r"^[ \t]*(?:"
    r"BAB[ \t]+[IVX\d]+\b"
    r"|[IVX]+\.\d+(?:\.\d+)*\.?[ \t]+\S"
    r"|\d{1,2}\.(?!0\d)\d{1,2}(?:\.\d{1,2})*\.?[ \t]+[A-Z]"
    r"|Pasal[ \t]+\d+(?![ \t]+Ayat)[ \t]*(?:$|[A-Z][^\n.]{0,80}$)"
    r")",
    re.MULTILINE,
)
_NUMBER_ONLY = re.compile(r"(?:BAB[ \t]+[IVX\d]+|Pasal[ \t]+\d+)\.?")


def heading_lines(text: str) -> list[str]:
    """Semua baris judul bagian di teks, di mana pun letaknya (dipakai untuk saran topik, app/suggest.py).
    Judul yang nomornya berdiri sendiri ("Pasal 56", judulnya di baris berikut) digabung dengan baris itu."""
    out = []
    for m in _HEADING.finditer(text):
        lines = [line.strip() for line in text[m.start():].split("\n", 4)]
        heading = lines[0]
        if _NUMBER_ONLY.fullmatch(heading):
            heading = f"{heading} {next((line for line in lines[1:4] if line), '')}".strip()
        out.append(heading)
    return out


@dataclass(frozen=True)
class TextChunk:
    index: int
    text: str
    char_start: int
    char_end: int

    @property
    def token_estimate(self) -> int:
        # Perkiraan kasar ~4 karakter per token; hanya untuk statistik, bukan batas keras.
        return max(1, -(-len(self.text) // 4))


def _find_end(text: str, start: int, stop: int, target: int, max_chars: int) -> int:
    """Cari titik akhir chunk di (start+target, start+max_chars], di batas alami terbaik."""
    hard_end = min(start + max_chars, stop)
    if hard_end >= stop:
        return stop
    window_lo = start + target
    for sep in _BOUNDARIES:
        pos = text.rfind(sep, window_lo, hard_end)
        if pos != -1:
            return pos + len(sep)
    return hard_end  # tidak ada batas alami: potong keras


def _skip_whitespace(text: str, pos: int, stop: int) -> int:
    while pos < stop and text[pos].isspace():
        pos += 1
    return pos


def _word_start(text: str, pos: int, limit: int) -> int:
    """Geser pos maju ke awal kata berikutnya supaya chunk tidak dimulai di tengah kata."""
    if pos <= 0 or pos >= len(text) or text[pos - 1].isspace():
        return pos
    scan = pos
    while scan < limit and not text[scan].isspace():
        scan += 1
    return _skip_whitespace(text, scan, limit) if scan < limit else pos


def _short(text: str, span: tuple[int, int]) -> bool:
    return len(text[span[0]:span[1]].strip()) < MIN_SECTION_CHARS


def sections(text: str, target: int = TARGET_CHARS, max_chars: int = MAX_CHARS) -> list[tuple[int, int]]:
    """Rentang [awal, akhir) tiap bagian halaman, setelah penggabungan:
    - bagian berurutan digabung selama totalnya <= target;
    - bagian sangat pendek (mis. nomor halaman sebelum judul) digabung ke bagian sesudahnya;
    - judul di akhir halaman yang isinya berlanjut ke halaman berikut digabung ke bagian sebelumnya.
    """
    starts = sorted({0} | {m.start() for m in _HEADING.finditer(text)})
    merged: list[tuple[int, int]] = []
    for start, end in zip(starts, starts[1:] + [len(text)]):
        if merged and (end - merged[-1][0] <= target or _short(text, merged[-1])):
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    if len(merged) > 1 and _short(text, merged[-1]) and merged[-1][1] - merged[-2][0] <= max_chars:
        merged[-2:] = [(merged[-2][0], merged[-1][1])]
    return merged


def _split(text: str, begin: int, stop: int, target: int, max_chars: int, overlap: int) -> list[tuple[int, int]]:
    pieces: list[tuple[int, int]] = []
    start = _skip_whitespace(text, begin, stop)
    while start < stop:
        end = _find_end(text, start, stop, target, max_chars)
        piece_end = end
        while piece_end > start and text[piece_end - 1].isspace():
            piece_end -= 1
        if piece_end > start:
            pieces.append((start, piece_end))
        if end >= stop:
            break
        # Mundur sebesar overlap, tetapi selalu maju dibanding chunk sebelumnya.
        next_start = _word_start(text, max(end - overlap, start + 1), end)
        start = _skip_whitespace(text, max(next_start, start + 1), stop)
    return pieces


def chunk_text(
    text: str,
    target: int = TARGET_CHARS,
    max_chars: int = MAX_CHARS,
    overlap: int = OVERLAP_CHARS,
) -> list[TextChunk]:
    if not (0 <= overlap < target <= max_chars):
        raise ValueError("Harus 0 <= overlap < target <= max_chars.")
    spans = [p for begin, stop in sections(text, target, max_chars) for p in _split(text, begin, stop, target, max_chars, overlap)]
    return [TextChunk(i, text[s:e], s, e) for i, (s, e) in enumerate(spans)]
