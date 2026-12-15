"""Lengkapi daftar (syarat, ketentuan, alur, ...) yang dikutip model hanya sebagian.

Contoh nyata (15 Des): "Apa syarat mengambil KPPM?" Buku Pedoman KPPM hal. 19 memuat 4 butir ketentuan,
tetapi model lokal hanya menulis butir 1 karena menganggap butir lain (durasi, waktu pelaksanaan) bukan
"syarat". Aturan di prompt tidak mengubahnya, jadi daftarnya dilengkapi di sini dengan menyalin teks asli
dokumen, bukan teks buatan model.

Hanya dijalankan bila ketiganya terpenuhi, supaya jawaban yang sengaja memilih sebagian butir (mis.
"mata kuliah 2 SKS di semester 3") tidak ikut diubah:
1. pertanyaan meminta daftar jenis tertentu (syarat, ketentuan, alur, langkah, dokumen, ...),
2. kata itu juga ada di kalimat pengantar daftar di dokumen,
3. butir-butir di jawaban memang diambil dari daftar itu, tetapi ada butir yang terlewat.

Penanda butir yang dikenali: "1." "1)" "(1)" dan "a." "a)" "(a)". Sub-butir dengan penanda lain (mis.
"1)" di dalam butir "a.") ikut menjadi bagian butir induknya.
"""

import re
from dataclasses import dataclass

# Kata yang menandakan pertanyaan meminta isi sebuah daftar. Dicocokkan sebagai potongan kata, jadi
# "syarat" juga cocok dengan "persyaratan" dan "prasyarat".
LIST_NOUNS = ("syarat", "ketentuan", "alur", "langkah", "tahap", "prosedur", "dokumen", "berkas", "kewajiban", "tujuan")

_MARK = re.compile(r"^\s*(?:\((\d{1,2}|[a-z])\)|(\d{1,2}|[a-z])([.)]))\s+(.*)$")
_STOP = re.compile(r"^\s*$|^\s*[IVX]+\.\d|^\s*BAB\s|^\s*Pasal\s+\d|^\s*Sumber:", re.IGNORECASE)
_CITE = re.compile(r"\s*\[\d+\]")


@dataclass
class _Mark:
    style: tuple[str, str]  # (bentuk penanda, "angka"/"huruf")
    index: int  # 1 untuk "1"/"a", 2 untuk "2"/"b", ...
    label: str
    text: str


def _mark(line: str) -> _Mark | None:
    m = _MARK.match(line)
    if not m:
        return None
    token = m.group(1) or m.group(2)
    form = "()" if m.group(1) else m.group(3)
    if token.isdigit():
        return _Mark((form, "angka"), int(token), token, m.group(4))
    return _Mark((form, "huruf"), ord(token) - ord("a") + 1, token, m.group(4))


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2 and not w.isdigit()}


def source_lists(text: str) -> list[tuple[str, list[tuple[str, str]], bool]]:
    """Daftar di teks dokumen: (kalimat pengantar, [(label, isi butir), ...], utuh).

    Daftar yang sampai di ujung potongan dokumen dianggap utuh bila butir terakhirnya diakhiri titik atau
    titik koma. Kalau tidak, butir terakhir dibuang (bisa jadi terpotong) dan daftar ditandai tidak utuh.
    Sejak dokumen dipotong per judul bagian (15 Des), daftar memang sering berada di ujung potongan.

    Paragraf biasa sesudah daftar tidak ikut masuk ke butir terakhir: butir terakhir dipotong di baris
    pertama yang diawali huruf kapital sesudah kalimat yang ditutup titik. Hanya butir terakhir, karena
    butir di tengah daftar memang bisa terdiri dari beberapa kalimat; dan tidak untuk ayat "(1)", "(2)",
    karena satu ayat sering berisi beberapa kalimat.
    """
    lines = text.splitlines()
    found = []
    i = 0
    while i < len(lines):
        start = _mark(lines[i])
        if not (start and start.index == 1):
            i += 1
            continue
        intro = " ".join(lines[max(0, i - 2):i])
        items: list[list[str]] = []
        paragraph_at: int | None = None  # posisi kemungkinan paragraf baru di butir terakhir
        nested: tuple[str, str] | None = None
        ended = False
        while i < len(lines):
            m = _mark(lines[i])
            if m and m.style == start.style:
                if m.index != len(items) + 1:
                    ended = True
                    break
                items.append([m.label, m.text.strip()])
                nested = paragraph_at = None
            elif _STOP.match(lines[i]):
                ended = True
                break
            elif m and (m.style == nested or (nested is None and m.index == 1)):
                nested = m.style  # sub-butir: bagian dari butir induk
                items[-1][1] += f" {m.label}{')' if m.style[0] == ')' else '.'} {m.text.strip()}"
            elif m:  # penanda lain yang bukan sub-butir, mis. ayat "(2)" berikutnya
                ended = True
                break
            else:
                if paragraph_at is None and items[-1][1].rstrip().endswith(".") and lines[i].lstrip()[:1].isupper():
                    paragraph_at = len(items[-1][1])
                items[-1][1] += " " + lines[i].strip()
            i += 1
        if paragraph_at is not None and start.style != ("()", "angka"):
            items[-1][1] = items[-1][1][:paragraph_at]
            ended = True
        complete = ended or bool(items and re.search(r"[.;]\s*$", items[-1][1]))
        if not complete:
            items = items[:-1]
        if len(items) >= 2:
            found.append((intro, [(label, re.sub(r"\s+", " ", t).strip()) for label, t in items], complete))
    return found


def _answer_list(answer: str) -> tuple[int, int, list[str]] | None:
    """Baris pertama dan terakhir daftar di jawaban, beserta isi tiap butir."""
    lines = answer.splitlines()
    marks = [(k, _mark(line)) for k, line in enumerate(lines)]
    marks = [(k, m) for k, m in marks if m]
    if not marks:
        return None
    return marks[0][0], marks[-1][0], [_CITE.sub("", m.text) for _, m in marks]


def complete_lists(question: str, answer: str, hits: list[dict]) -> str:
    nouns = [n for n in LIST_NOUNS if n in question.lower()]
    found = _answer_list(answer)
    if not nouns or not found:
        return answer
    first, last, items = found
    answer_words = set().union(*(_words(t) for t in items))
    for number, hit in enumerate(hits, start=1):
        for intro, src, complete in source_lists(hit["text"]):
            # Daftar yang mungkin terpotong tidak dipakai: menggantinya bisa menghilangkan butir terakhir.
            if not complete or not any(n in intro.lower() for n in nouns):
                continue
            src_words = set().union(*(_words(t) for _, t in src))
            # Tiap butir jawaban harus berasal dari daftar ini.
            if not all(_words(t) and len(_words(t) & src_words) >= 0.7 * len(_words(t)) for t in items):
                continue
            missing = [t for _, t in src if len(_words(t) & answer_words) < 0.6 * len(_words(t))]
            if not missing:
                return answer
            lines = answer.splitlines()
            full = [f"{label}. {t.rstrip('.;')} [{number}]." for label, t in src]
            return "\n".join(lines[:first] + full + lines[last + 1:])
    return answer
