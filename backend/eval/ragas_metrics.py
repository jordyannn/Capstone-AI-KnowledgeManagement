"""Metrik RAGAS (Es dkk., 2024; definisi pustaka ragas) dengan prompt penilai berbahasa Indonesia.

Diimplementasikan ulang, bukan memakai pustaka ragas, karena: (1) pustaka itu menarik LangChain dan
dependensi besar ke image backend; (2) prompt penilai bisa ditulis dalam bahasa korpus; (3) penilai dan
embedding memakai penyedia LLM dan model e5 yang sudah ada di sistem. Rumus skor mengikuti definisi aslinya:

- Faithfulness = jumlah pernyataan jawaban yang didukung konteks / jumlah pernyataan.
  Langkah 1: jawaban dipecah menjadi pernyataan atomik. Langkah 2: tiap pernyataan dinilai 1/0 terhadap konteks.
- Answer relevancy = rata-rata cosine(embedding pertanyaan asli, embedding pertanyaan buatan penilai dari
  jawaban), dikali 0 bila jawaban mengelak (noncommittal).
- Context precision (dengan rujukan) = sum_k(precision@k * v_k) / sum_k(v_k), v_k = 1 bila potongan ke-k
  berguna untuk sampai pada jawaban rujukan. Mengukur apakah potongan yang berguna berada di peringkat atas.

Perbedaan dari pustaka ragas, demi hemat kuota penilai: n pertanyaan answer relevancy dibuat dalam satu
panggilan (ragas: n panggilan), dan semua potongan context precision dinilai dalam satu panggilan
(ragas: satu panggilan per potongan). Rumus skornya sama.
"""

from __future__ import annotations

import json
import math
import re

SYSTEM = (
    "Anda penilai untuk evaluasi sistem tanya-jawab dokumen akademik. Nilai dengan teliti dan konsisten. "
    "Balas hanya dengan satu objek JSON yang valid, tanpa teks lain dan tanpa blok kode."
)

N_QUESTIONS = 3


def strip_citations(answer: str) -> str:
    """Nomor sitasi [1], [2] bukan klaim; dibuang sebelum jawaban dipecah menjadi pernyataan."""
    return re.sub(r"\s*\[\d+\]", "", answer).strip()


def format_contexts(contexts: list[dict]) -> str:
    """Format yang sama dengan konteks yang dibaca model penjawab (app/api/chat.py:_context)."""
    return "\n\n".join(f"[{i}] {c['title']} (halaman {c['page_number']})\n{c['text']}" for i, c in enumerate(contexts, start=1))


def statements_prompt(question: str, answer: str) -> list[dict]:
    user = (
        "Pecah JAWABAN berikut menjadi pernyataan-pernyataan tunggal (klaim atomik). Tiap pernyataan harus bisa "
        "dipahami tanpa kalimat lain: ganti kata ganti dengan rujukannya dan sebutkan subjeknya. Satu kalimat "
        "boleh menjadi beberapa pernyataan; butir daftar masing-masing menjadi pernyataan. Syarat atau "
        "pengandaian tetap di dalam pernyataannya (mis. \"Mahasiswa dengan IPS di atas 3,00 boleh mengambil "
        "24 SKS\"); jangan jadikan syarat itu pernyataan sendiri, karena jawaban tidak mengklaim syaratnya "
        "terpenuhi. Lewati kalimat yang sama sekali tidak memuat informasi (mis. salam).\n\n"
        f"PERTANYAAN: {question}\n\nJAWABAN:\n{strip_citations(answer)}\n\n"
        'Format: {"pernyataan": ["...", "..."]}'
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def faithfulness_prompt(statements: list[str], contexts: list[dict]) -> list[dict]:
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(statements, start=1))
    user = (
        "Nilai apakah setiap PERNYATAAN dapat disimpulkan langsung dari KONTEKS. verdict 1 bila pernyataan "
        "didukung konteks (tersurat, atau dapat disimpulkan langsung tanpa pengetahuan lain); verdict 0 bila "
        "tidak disebut, bertentangan, atau memerlukan pengetahuan di luar konteks. Jangan memakai pengetahuan "
        "umum Anda.\n\n"
        f"KONTEKS:\n{format_contexts(contexts)}\n\nPERNYATAAN:\n{numbered}\n\n"
        'Format: {"penilaian": [{"no": 1, "alasan": "singkat", "verdict": 1}]} dengan satu entri untuk setiap '
        "pernyataan, berurutan."
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def relevancy_prompt(answer: str, n: int = N_QUESTIONS) -> list[dict]:
    user = (
        f"Tulis {n} pertanyaan berbeda yang jawabannya adalah JAWABAN di bawah ini, dalam bahasa Indonesia, "
        "seperti yang mungkin ditanyakan mahasiswa. Tentukan juga noncommittal: 1 bila jawaban mengelak, samar, "
        "atau menyatakan tidak tahu/tidak menemukan informasinya; 0 bila jawaban memberi informasi yang jelas.\n\n"
        f"JAWABAN:\n{strip_citations(answer)}\n\n"
        'Format: {"pertanyaan": ["...", "...", "..."], "noncommittal": 0}'
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def precision_prompt(question: str, reference: str, contexts: list[dict]) -> list[dict]:
    user = (
        "Diberikan PERTANYAAN dan JAWABAN RUJUKAN (jawaban yang benar), nilai setiap potongan KONTEKS: apakah "
        "potongan itu berguna untuk sampai pada jawaban rujukan? verdict 1 bila potongan memuat sebagian atau "
        "seluruh informasi jawaban rujukan; verdict 0 bila tidak.\n\n"
        f"PERTANYAAN: {question}\n\nJAWABAN RUJUKAN: {reference}\n\nKONTEKS:\n{format_contexts(contexts)}\n\n"
        'Format: {"penilaian": [{"no": 1, "alasan": "singkat", "verdict": 1}]} dengan satu entri untuk setiap '
        "potongan, berurutan."
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def parse_json(text: str) -> dict:
    """Objek JSON pertama di keluaran penilai; toleran terhadap blok kode ``` dan teks pengantar."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError(f"keluaran penilai bukan JSON: {text[:200]!r}") from None
        value = json.loads(text[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("keluaran penilai bukan objek JSON")
    return value


def verdicts(data: dict, expected: int) -> list[int] | None:
    """Daftar verdict 0/1 sepanjang `expected`, diurutkan menurut "no". None bila jumlahnya tidak cocok,
    supaya pemanggil bisa meminta ulang alih-alih diam-diam menganggap pernyataan yang hilang."""
    items = data.get("penilaian")
    if not isinstance(items, list):
        return None
    by_no: dict[int, int] = {}
    for pos, it in enumerate(items, start=1):
        if not isinstance(it, dict):
            return None
        try:
            no = int(it.get("no", pos))
            v = int(str(it.get("verdict", "")).strip())
        except ValueError:
            return None
        if v not in (0, 1):
            return None
        by_no[no] = v
    if sorted(by_no) != list(range(1, expected + 1)):
        return None
    return [by_no[i] for i in range(1, expected + 1)]


def faithfulness(vs: list[int]) -> float | None:
    return sum(vs) / len(vs) if vs else None


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def answer_relevancy(question_vec: list[float], generated_vecs: list[list[float]], noncommittal: bool) -> float | None:
    if not generated_vecs:
        return None
    mean = sum(cosine(question_vec, v) for v in generated_vecs) / len(generated_vecs)
    return 0.0 if noncommittal else mean


def context_precision(vs: list[int]) -> float:
    """Average precision atas peringkat potongan: 1,0 bila semua potongan berguna ada di atas yang tidak berguna."""
    relevant = sum(vs)
    if not relevant:
        return 0.0
    total, hits = 0.0, 0
    for k, v in enumerate(vs, start=1):
        hits += v
        total += (hits / k) * v
    return total / relevant


def mean(values: list[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 3) if vals else None
