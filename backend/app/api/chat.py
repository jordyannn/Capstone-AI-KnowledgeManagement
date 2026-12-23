"""Chat dengan agen AI: retrieval -> Ollama -> jawaban + sitasi dokumen/halaman.

Dua endpoint dengan alur yang sama:
- POST /api/chat         : jawaban utuh (dipakai skrip evaluasi dan uji).
- POST /api/chat/stream  : Server-Sent Events. Teks dikirim per potongan selagi model menulis,
                           lalu satu event "done" berisi ChatResponse lengkap (sumber, eskalasi).

Setiap tanya-jawab disimpan sebagai riwayat (F-11): kirim `conversation_id` untuk melanjutkan
percakapan, atau kosongkan untuk memulai percakapan baru. Riwayat dibaca lewat
GET /api/chat/conversations dan GET /api/chat/conversations/{id}.

Pertanyaan lanjutan dalam percakapan yang sama ditulis ulang dulu menjadi pertanyaan lengkap, dan pencarian
diulang sekali dengan istilah lain sebelum dieskalasi (lihat app/contextualize.py). Keputusan eskalasi: setelah
pencarian ulang pun tidak ada potongan yang cukup mirip, atau model menyatakan konteks tidak memuat jawabannya.

Saran pertanyaan (lihat app/suggest.py): POST /api/chat/suggest untuk autocomplete selagi mengetik, dan
ChatResponse.suggestions ("Mungkin maksud Anda" saat eskalasi, "Pertanyaan terkait" untuk kata kunci).

Sebelum mencari dokumen, pertanyaan diarahkan dulu (F-07, app/routing.py): permintaan bicara dengan staf langsung
ditawari eskalasi, pertanyaan tentang tautan/formulir yang ada di direktori (F-08) dijawab dengan kartu tautan,
sisanya dijawab dari basis pengetahuan dengan tautan terkait di bawahnya.
"""

import json
import logging
import re
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import answer_cache, llm, routing, suggest, web_search
from app.api.citations import fix_citations
from app.api.lists import complete_lists
from app.api.deps import get_current_user
from app.api.links import LinkCard, active_links
from app.contextualize import Turn, alternative_queries, needs_context, standalone
from app.core.config import get_settings
from app.core.pii import mask as mask_pii
from app.core.db import get_db
from app.models import Conversation, Message, User
from app.models.chat import SENDER_ASSISTANT, SENDER_STUDENT

router = APIRouter(prefix="/chat", tags=["chat"])
log = logging.getLogger("chat")

NOT_FOUND = "TIDAK_DITEMUKAN"

# Aturan 4 (di luar topik) sengaja sebelum aturan 5 (kata kunci dirangkum): pada uji 15 Des, "siapa presiden
# indonesia" tanpa tanda tanya dianggap kata kunci dan dirangkum dari artikel berita yang menyinggung Presiden
# Soekarno, padahal di luar urusan kampus. Contoh di aturan sengaja tidak ada di set uji (backend/eval/).
SYSTEM_PROMPT = f"""Kamu adalah asisten layanan informasi akademik SIAI untuk mahasiswa Program Studi S1 Sistem Informasi Telkom University Jakarta.
Aturan:
1. Pahami maksud dan konteks pertanyaan secara alami, termasuk bahasa santai, singkat, atau tidak baku. Gabungkan informasi dari beberapa potongan KONTEKS yang relevan agar jawaban utuh dan mudah dipahami.
2. Jawab berdasarkan KONTEKS yang diberikan. Jangan mengarang aturan kampus, angka, tanggal, atau syarat yang tidak ada di konteks.
3. WAJIB: setiap kalimat yang memuat fakta dari konteks diakhiri nomor sumber dalam kurung siku, misalnya [1] atau [2][3], sesuai nomor potongan konteks.
4. Pertahankan angka, tanggal, dan syarat persis seperti di konteks, termasuk pengecualiannya. Jika konteks menjawab dengan daftar bernomor (syarat, ketentuan, langkah, dokumen), tulis ulang daftar itu dengan nomor dan jumlah butir yang sama seperti di konteks: jangan melewatkan, memecah, atau menggabungkan butir.
5. Jika PERTANYAAN hanya berupa kata kunci atau nama topik (misalnya "SKPI", "remedial", atau judul bagian dokumen), rangkum isi konteks yang membahas topik tersebut dengan jelas.
6. Jika aturan di konteks berbeda per jenjang (diploma, sarjana, magister, doktor, ekstensi, PJJ), jawab untuk mahasiswa sarjana (S1) reguler kecuali pertanyaan menyebut jenjang lain, dan sebutkan jenjangnya. Jangan menggabungkan aturan dari jenjang yang berbeda.
7. Jika konteks benar-benar tidak membahas topik yang ditanyakan (baik pertanyaan kampus yang belum ada di dokumen maupun pertanyaan umum di luar dokumen kampus), jawab tepat satu kata: {NOT_FOUND}
8. Jawab dalam Bahasa Indonesia yang jelas, ramah, natural, dan ringkas, dengan kalimat lengkap."""

WEB_SYSTEM_PROMPT = """Kamu adalah asisten AI SIAI untuk mahasiswa Telkom University Jakarta.
Informasi berikut tidak ditemukan di dokumen internal kampus, sehingga kamu membantu menjawab menggunakan hasil pencarian web (bila tersedia) dan pengetahuan umum yang akurat.
Aturan:
1. Jawab dalam Bahasa Indonesia yang jelas, ramah, natural, dan mudah dipahami.
2. Bila hasil pencarian web diberikan, gunakan informasi tersebut sebagai rujukan utama dan cantumkan nomor sumber seperti [1] atau [2] sesuai daftar hasil web.
3. Bila hasil pencarian web kosong, jawab menggunakan pengetahuan umummu secara jujur dan akurat (jangan mengarang URL atau mengklaim sebagai aturan resmi Telkom University Jakarta).
4. Di akhir jawaban, tambahkan satu kalimat singkat yang menyatakan bahwa informasi ini berasal dari sumber web/pengetahuan umum (bukan dokumen internal kampus)."""

# Aturan 9 hanya untuk model cloud. Uji 16 Des: "Kapan batas pembayaran BPP semester genap?" dijawab Gemini dengan
# tanggal AWAL pembayaran tanpa keterangan bahwa batas akhirnya tidak ada di Kalender Pendidikan; dengan aturan ini
# jawabannya tepat, sedangkan pertanyaan yang batasnya tercantum (perwalian, cuti) tetap dijawab biasa dan yang
# tidak terjawab tetap dieskalasi. Pada qwen2.5:7b aturan yang sama justru merusak jawaban yang tadinya benar
# ("batas akhir perwalian" dijawab tidak tercantum), jadi model lokal memakai prompt tanpa aturan 9.
DEADLINE_RULE = (
    "9. Jika yang ditanyakan batas akhir atau tenggat suatu kegiatan, tetapi konteks hanya memuat tanggal awal "
    "kegiatan itu, sebutkan tanggal tersebut sebagai tanggal awal, lalu katakan bahwa batas akhirnya tidak tercantum "
    "di dokumen. Jika konteks sama sekali tidak memuat tanggal kegiatan itu, ikuti aturan 6."
)


def system_prompt(provider: llm.Provider) -> str:
    return SYSTEM_PROMPT if provider.code == llm.LOCAL else f"{SYSTEM_PROMPT}\n{DEADLINE_RULE}"

# "Belum ditemukan", bukan "tidak ada": jawaban bisa saja ada tetapi tidak terambil karena istilahnya berbeda
# (uji 15 Des: "SAGE" saja dieskalasi padahal dokumen Lab SAGE ada). Ajakan menulis ulang melengkapi saran
# "Mungkin maksud Anda" yang tampil di bawah jawaban.
NO_CONTEXT_ANSWER = (
    "Maaf, informasi tersebut belum ditemukan di dokumen yang tersedia. Coba tulis ulang dengan kalimat yang lebih "
    "lengkap atau istilah lain, atau hubungi staf program studi."
)
NOT_FOUND_ANSWER = (
    "Maaf, jawaban untuk pertanyaan ini belum ditemukan di dokumen yang tersedia. Coba tulis ulang dengan kalimat "
    "yang lebih lengkap atau istilah lain, atau hubungi staf program studi."
)


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    conversation_id: uuid.UUID | None = None  # kosong = percakapan baru
    # Kode model yang dipilih pengguna (lihat GET /api/chat/models). Kosong = model bawaan (LLM_DEFAULT).
    model: str | None = Field(default=None, max_length=32)
    # true = jangan ambil jawaban dari cache (jawaban baru tetap disimpan). Dipakai skrip evaluasi supaya
    # waktu dan mutu jawaban yang diukur adalah hasil model, bukan cache.
    fresh: bool = False


class Source(BaseModel):
    number: int
    title: str
    page: int
    url: str
    score: float
    snippet: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    escalate: bool
    reason: str | None = None
    conversation_id: uuid.UUID | None = None
    message_id: uuid.UUID | None = None
    # Jenis data pribadi yang disamarkan dari pertanyaan (F-14), mis. ["NOMOR_IDENTITAS"]. Ditampilkan
    # sebagai pemberitahuan di UI.
    masked: list[str] = []
    # Model yang benar-benar menjawab, mis. "Lokal (qwen2.5:7b)" atau "Groq (llama-3.3-70b-versatile)".
    # llm_note terisi bila berbeda dari pilihan pengguna (mis. pertanyaan sensitif dipaksa ke lokal).
    llm_used: str | None = None
    llm_note: str | None = None
    # Terisi bila pertanyaan lanjutan ditulis ulang memakai percakapan sebelumnya. Ditampilkan di UI supaya
    # mahasiswa bisa melihat kalau sistem salah menangkap maksudnya.
    interpreted_as: str | None = None
    # "Mungkin maksud Anda" bila dieskalasi, atau "Pertanyaan terkait" bila pertanyaannya hanya kata kunci
    # (lihat app/suggest.py). Tidak disimpan di riwayat.
    suggestions: list[suggest.Suggestion] = []
    # Salah ketik yang dikoreksi saat mencari, mis. {"yudisum": "yudisium"} (lihat Speller di app/retrieval/hybrid.py).
    spelling: dict[str, str] = {}
    # True bila jawaban diambil dari cache (pertanyaan dan potongan dokumen yang sama, lihat app/answer_cache.py).
    cached: bool = False
    # F-07: "pengetahuan" (RAG), "layanan" (dijawab dengan tautan), atau "eskalasi" (minta dihubungkan ke staf).
    route: str = routing.ROUTE_KNOWLEDGE
    # F-08: tautan layanan resmi yang cocok dengan pertanyaan.
    links: list[LinkCard] = []


class ModelOption(BaseModel):
    code: str
    label: str
    model: str
    local: bool
    default: bool = False


class ConversationSummary(BaseModel):
    id: uuid.UUID
    title: str
    updated_at: datetime


class StoredMessage(BaseModel):
    id: uuid.UUID
    sender: str
    content: str
    sources: list[Source]
    escalated: bool
    reason: str | None
    feedback: str | None
    llm_used: str | None = None
    route: str | None = None
    links: list[LinkCard] = []
    created_at: datetime

    @field_validator("links", mode="before")
    @classmethod
    def _no_links(cls, value):
        return value or []  # pesan sebelum F-08 tersimpan dengan links NULL


class ConversationDetail(ConversationSummary):
    messages: list[StoredMessage]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _own_conversation(db: Session, user: User, conversation_id: uuid.UUID) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    # 404 juga untuk percakapan milik orang lain: tidak membocorkan bahwa id itu ada (NFR isolasi data).
    if conv is None or conv.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Percakapan tidak ditemukan.")
    return conv


def _open_conversation(db: Session, user: User, body: ChatRequest, question: str) -> Conversation:
    """Ambil percakapan lama atau buat yang baru, lalu simpan pertanyaan mahasiswa."""
    if body.conversation_id is not None:
        conv = _own_conversation(db, user, body.conversation_id)
    else:
        conv = Conversation(user_id=user.id, title=question[:80])
        db.add(conv)
    conv.updated_at = _now()
    db.add(Message(conversation=conv, sender=SENDER_STUDENT, content=question, sources=[]))
    db.commit()
    return conv


def _save_answer(db: Session, conv: Conversation, resp: ChatResponse) -> ChatResponse:
    msg = Message(
        conversation=conv,
        sender=SENDER_ASSISTANT,
        content=resp.answer,
        sources=[s.model_dump() for s in resp.sources],
        escalated=resp.escalate,
        reason=resp.reason,
        llm_used=resp.llm_used,
        route=resp.route,
        links=[link.model_dump() for link in resp.links],
    )
    db.add(msg)
    conv.updated_at = _now()
    db.commit()
    return resp.model_copy(update={"conversation_id": conv.id, "message_id": msg.id})


def _context(hits: list[dict]) -> str:
    blocks = []
    for i, h in enumerate(hits, start=1):
        blocks.append(f"[{i}] {h['title']} (halaman {h['page_number']})\n{h['text']}")
    return "\n\n".join(blocks)


def _search(question: str) -> tuple[list[dict], dict[str, str]]:
    """(potongan dokumen, {salah ketik: koreksi}) dari layanan rag (lihat app/rag_service.py)."""
    settings = get_settings()
    try:
        r = httpx.post(f"{settings.rag_url}/search", json={"query": question, "k": settings.chat_top_k}, timeout=60)
        r.raise_for_status()
        data = r.json()
        return data["hits"], data.get("corrections") or {}
    except (httpx.HTTPError, KeyError) as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Layanan pencarian belum siap.") from exc


def _retrieve(question: str) -> list[dict]:
    return _search(question)[0]


def _no_context(hits: list[dict]) -> ChatResponse | None:
    # Hasil hybrid: potongan dari BM25 saja bisa ber-skor cosine 0, jadi ambang dipakai pada skor
    # tertinggi, bukan per potongan.
    if not hits or max(h["score"] for h in hits) < get_settings().chat_min_score:
        return ChatResponse(answer=NO_CONTEXT_ANSWER, sources=[], escalate=True, reason="tidak ada dokumen yang cukup relevan")
    return None


def _messages(question: str, hits: list[dict]) -> Callable[[llm.Provider], list[dict]]:
    """Pesan untuk model. Prompt sistem dipilih per penyedia yang dicoba di rantai cadangan (lihat system_prompt)."""
    user = {"role": "user", "content": f"KONTEKS:\n{_context(hits)}\n\nPERTANYAAN: {question}"}
    return lambda p: [{"role": "system", "content": system_prompt(p)}, user]


def _provider_fields(provider: llm.Provider, note: str | None) -> dict:
    return {"llm_used": llm.label(provider), "llm_note": note}


_LATEX = {"le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠", "times": "×", "approx": "≈", "pm": "±", "%": "%"}
_INLINE_MATH = re.compile(r"\$([^$\n]{1,40})\$")


def _plain_math(m: re.Match) -> str:
    """"$\\le 3,00$" -> "≤ 3,00". Hanya rumus sederhana (simbol, angka); teks lain di antara dua tanda $
    (mis. "$5 dan $10") dibiarkan apa adanya."""
    inner = re.sub(r"\\(leq?|geq?|neq?|times|approx|pm|%)(?![A-Za-z])", lambda c: _LATEX[c.group(1)], m.group(1))
    return m.group(0) if re.search(r"[A-Za-z\\{}^_]", inner) else inner.strip()


def _normalize(answer: str) -> str:
    """Seragamkan keluaran antar model. gpt-oss (Groq) menulis sitasi sebagai 【4】 atau 【4†sumber】 dan
    memakai **tebal** Markdown, sedangkan UI menampilkan teks polos dan pemeriksa sitasi mencari [4]."""
    answer = re.sub(r"\s*【(\d+)(?:†[^】]*)?】", r" [\1]", answer)
    # Gemini menulis simbol perbandingan sebagai LaTeX ("$\\le$ 3,50", "$\\le 3,00$"; eval RAGAS 16 Des).
    answer = _INLINE_MATH.sub(_plain_math, answer)
    return answer.replace("**", "")


_ROMAN = re.compile(r"^[ivxlcdm]{2,}$", re.IGNORECASE)
# Nomor telepon/WhatsApp, mis. "+62 822-5856-9083" atau "(021) 2900 1234".
_PHONE = re.compile(r"^\+?\(?\d[\d\s\-().]{6,}\d$")


def _unreadable(answer: str) -> bool:
    """Jawaban rusak tanpa satu kata pun, mis. "7 - 7 III 5 - [1]" (model lokal, uji 16 Des 2026, soal tak-01).
    Jawaban pendek yang wajar tetap lolos: "60 poin [1].", "Ya [1].", "60 [1].", "B [1].", singkatan tanpa huruf
    vokal ("4 SKS [1]", "145 SKS [2]") dan nomor telepon ("+62 822-5856-9083 [2]"). Versi awal mewajibkan kata
    bervokal sehingga jawaban seperti itu ikut dieskalasi (eval lokal 16 Des: 4 soal gagal karenanya)."""
    text = re.sub(r"\[\d+\]", " ", answer).strip(" .,;:")
    # Kata/singkatan nyata = rangkaian huruf yang bukan angka Romawi (huruf tunggal seperti "B" atau "D" tetap kata).
    if any(not _ROMAN.match(w) for w in re.findall(r"[A-Za-z]+", text)):
        return False
    if _PHONE.match(text):
        return False
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9.,]*", text)) != 1


def _finalize(question: str, answer: str, hits: list[dict]) -> ChatResponse:
    answer = _normalize(answer).strip()
    if NOT_FOUND in answer.upper():
        return ChatResponse(answer=NOT_FOUND_ANSWER, sources=[], escalate=True, reason="model menyatakan konteks tidak memuat jawaban")
    if _unreadable(answer):
        # Diperlakukan seperti "tidak ditemukan": pencarian ulang memberi model kesempatan kedua, lalu eskalasi.
        return ChatResponse(answer=NOT_FOUND_ANSWER, sources=[], escalate=True, reason="jawaban model tidak terbaca")
    # Daftar syarat/ketentuan/alur yang dikutip sebagian dilengkapi dari teks dokumen (lihat app/api/lists.py).
    answer = complete_lists(question, answer, hits)

    # Sitasi diperiksa per kalimat: angka di kalimat harus ada di potongan yang dikutip, kalau tidak
    # dipindah ke potongan yang memuatnya. Nomor di luar jumlah potongan dibuang, dan potongan dari
    # dokumen + halaman yang sama digabung (lihat app/api/citations.py).
    answer, cited_list = fix_citations(answer, hits)
    cited = set(cited_list)
    if not cited:
        # Model kecil kadang lupa menulis nomor sumber. Agar jawaban tetap bisa diverifikasi,
        # tampilkan 3 potongan konteks teratas sebagai sumber.
        cited = set(range(1, min(3, len(hits)) + 1))
    sources = [
        Source(
            number=i,
            title=h["title"],
            page=h["page_number"],
            url=h["source_url"],
            score=round(h["score"], 3),
            snippet=h["text"][:280],
        )
        for i, h in enumerate(hits, start=1)
        if i in cited
    ]
    return ChatResponse(answer=answer, sources=sources, escalate=False)


@dataclass
class _Turn:
    """Satu pertanyaan yang siap dijawab, dipakai endpoint biasa maupun streaming."""

    conv: Conversation
    asked: str  # kata-kata mahasiswa sendiri (sudah disamarkan)
    question: str  # sudah berdiri sendiri; inilah yang dicari dan dijawab
    masked: list[str]
    provider: llm.Provider
    note: str | None
    interpreted_as: str | None
    spelling: dict[str, str] = field(default_factory=dict)

    def complete(self, resp: ChatResponse) -> ChatResponse:
        return resp.model_copy(update={"masked": self.masked, "interpreted_as": self.interpreted_as, "spelling": self.spelling})


def _history(conv: Conversation) -> list[Turn]:
    """Beberapa tanya-jawab terakhir. Teksnya sudah tersamar karena disimpan setelah PII masking."""
    turns: list[Turn] = []
    for m in conv.messages:
        if m.sender == SENDER_STUDENT:
            turns.append(Turn(m.content, ""))
        elif turns and not m.escalated:
            turns[-1] = Turn(turns[-1].question, m.content)
    return turns[-get_settings().chat_memory_turns:] if get_settings().chat_memory_turns > 0 else []


def _begin(db: Session, user: User, body: ChatRequest) -> _Turn:
    # Data pribadi (NIM, telepon, surel, ...) disamarkan sebelum disimpan, dicari, dan dikirim ke model (F-14).
    question, masked = mask_pii(body.question.strip())
    turns = _history(_own_conversation(db, user, body.conversation_id)) if body.conversation_id else []
    # Pertanyaan yang memuat data pribadi/sensitif selalu ke model lokal (lihat app/llm.py). Untuk pertanyaan
    # lanjutan, giliran sebelumnya ikut dikirim saat penulisan ulang, jadi ikut diperiksa.
    uses_history = bool(turns) and needs_context(question)
    checked = " ".join([body.question] + ([t.question for t in turns] if uses_history else []))
    provider, note = llm.choose(body.model, checked, masked or (["RIWAYAT"] if uses_history and _has_masked(turns) else []))
    conv = _open_conversation(db, user, body, question)
    full = standalone(question, turns, provider) if uses_history else question
    return _Turn(conv, question, full, masked, provider, note, full if full != question else None)


def _has_masked(turns: list[Turn]) -> bool:
    return any(re.search(r"\[(?:NOMOR_IDENTITAS|TELEPON|SUREL)\]", t.question) for t in turns)


def _search_again(question: str, seen: list[dict], provider: llm.Provider) -> list[dict]:
    """Pencarian kedua dengan istilah lain, setelah pencarian pertama tidak menghasilkan jawaban.

    Hasil tiap kueri diambil bergiliran supaya satu kueri tidak memenuhi seluruh konteks. Potongan yang
    sudah dibaca model tidak dikirim lagi. [] berarti tidak ada bahan baru: langsung eskalasi.
    """
    settings = get_settings()
    if not settings.chat_retry_search:
        return []
    queries = alternative_queries(question, provider)
    if not queries:
        return []
    results = [_retrieve(q) for q in queries]
    if max((h["score"] for r in results for h in r), default=0) < settings.chat_min_score:
        return []
    key = lambda h: (h["document_id"], h["page_number"], h["chunk_index"])  # noqa: E731
    taken = {key(h) for h in seen}
    out: list[dict] = []
    for rank in range(max(len(r) for r in results)):
        for r in results:
            if rank < len(r) and key(r[rank]) not in taken:
                taken.add(key(r[rank]))
                out.append(r[rank])
    log.info("pencarian ulang: %s kueri, %s potongan baru", len(queries), len(out))
    return out[: settings.chat_top_k]


def _generate(question: str, hits: list[dict], provider: llm.Provider, note: str | None) -> ChatResponse:
    # Model cloud gagal atau kena batas kuota (free tier Gemini: 500 permintaan/hari per model; Groq: 8.000
    # token/menit): dicoba model cadangan lalu model lokal, supaya layanan tetap tersedia (lihat llm.chain()).
    try:
        answer, used, why = llm.generate_any(provider, _messages(question, hits))
    except llm.LLMError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Model bahasa tidak dapat dihubungi.") from exc
    if used.key != provider.key:
        log.warning("model %s gagal (%s), dijawab %s", llm.label(provider), why, llm.label(used))
        note = llm.fallback_note(provider, used, why)
    return _finalize(question, answer, hits).model_copy(update=_provider_fields(used, note))


def answer_from(question: str, hits: list[dict], provider: llm.Provider, note: str | None = None) -> tuple[ChatResponse, list[dict]]:
    """Inti RAG tanpa cache dan penyimpanan: jawab dari `hits`; bila model menyatakan konteks tidak memuat jawaban,
    cari sekali lagi dengan istilah lain lalu jawab dari potongan baru.

    Mengembalikan (jawaban, potongan yang menjadi konteks jawaban akhir). Dipakai endpoint chat dan evaluasi RAGAS
    (backend/eval/run_ragas.py), supaya yang dievaluasi persis alur yang dialami mahasiswa.
    """
    resp = _no_context(hits) or _generate(question, hits, provider, note)
    if resp.escalate and (more := _search_again(question, hits, provider)):
        return _generate(question, more, provider, note), more
    return resp, hits


def _role(user: User) -> str | None:
    return user.role.code if user.role else None


def _with_suggestions(db: Session, role: str | None, turn: _Turn, hits: list[dict], resp: ChatResponse) -> ChatResponse:
    """Tambahkan saran (app/suggest.py): "Mungkin maksud Anda" bila dieskalasi, "Pertanyaan terkait" bila
    mahasiswa hanya menulis kata kunci. Saran dibuat dari kata-kata mahasiswa sendiri; tafsiran pertanyaan
    lanjutan hanya pelengkap, karena tafsiran itu bisa keliru mencampur topik lama. Gagal membuat saran tidak
    boleh menggagalkan jawaban."""
    try:
        if resp.escalate:
            found = suggest.did_you_mean(db, turn.asked, role, {str(h.get("document_id", "")) for h in hits},
                                         interpreted=turn.interpreted_as)
        elif suggest.is_keyword_query(turn.asked):
            found = suggest.related(db, turn.asked, role, {s.title for s in resp.sources})
        else:
            return resp
    except Exception:  # noqa: BLE001
        log.exception("saran gagal dibuat")
        return resp
    return resp.model_copy(update={"suggestions": found})


def _cache_key(turn: _Turn, hits: list[dict]) -> str | None:
    """Kunci cache jawaban, atau None bila pertanyaan ini tidak boleh/perlu di-cache: cache dimatikan, ada data
    pribadi atau kata sensitif, atau tidak ada potongan yang cukup relevan (eskalasi langsung, tanpa model)."""
    if (not get_settings().chat_cache_enabled or turn.masked or llm.is_sensitive(turn.question, [])
            or _no_context(hits) is not None):
        return None
    return answer_cache.make_key(turn.question, turn.provider.key, system_prompt(turn.provider), hits)


def _cached(key: str | None) -> ChatResponse | None:
    data = answer_cache.get(key) if key else None
    return ChatResponse(**data, cached=True) if data else None


def _cache_answer(key: str | None, resp: ChatResponse) -> None:
    # Eskalasi tidak di-cache: mahasiswa yang mencoba lagi mendapat percobaan baru.
    if key and not resp.escalate and not resp.cached:
        answer_cache.put(key, {"answer": resp.answer, "sources": [s.model_dump() for s in resp.sources],
                               "escalate": False, "reason": resp.reason, "llm_used": resp.llm_used})


def _save_and_remember(db: Session, turn: _Turn, key: str | None, resp: ChatResponse) -> ChatResponse:
    saved = _save_answer(db, turn.conv, turn.complete(resp))
    if key and not saved.escalate:
        answer_cache.remember_message(str(saved.message_id), key)
    return saved


def _route(db: Session, turn: _Turn) -> tuple[ChatResponse | None, list[LinkCard]]:
    """(jawaban langsung tanpa RAG, tautan terkait). Jawaban langsung terisi untuk jalur "eskalasi" dan "layanan"."""
    decision = routing.classify(turn.asked, turn.question, active_links(db))
    cards = [LinkCard.model_validate(link) for link in decision.links]
    if decision.route == routing.ROUTE_ESCALATE:
        return ChatResponse(answer=routing.STAFF_ANSWER, sources=[], escalate=True, reason=decision.reason,
                            route=decision.route), []
    if decision.route == routing.ROUTE_SERVICE:
        return ChatResponse(answer=routing.service_answer(decision.links), sources=[], escalate=False,
                            reason=decision.reason, route=decision.route, links=cards), cards
    return None, cards


def _web_messages(question: str, hits: list[web_search.WebHit]) -> list[dict]:
    if hits:
        ctx = "\n\n".join(f"[{i}] {h.title}\nURL: {h.url}\n{h.snippet}" for i, h in enumerate(hits, start=1))
        user_text = f"HASIL PENCARIAN WEB:\n{ctx}\n\nPERTANYAAN: {question}"
    else:
        user_text = f"PERTANYAAN: {question}"
    return [{"role": "system", "content": WEB_SYSTEM_PROMPT}, {"role": "user", "content": user_text}]


def _web_sources(hits: list[web_search.WebHit]) -> list[Source]:
    return [
        Source(number=i, title=h.title, page=0, url=h.url, score=1.0, snippet=h.snippet[:280])
        for i, h in enumerate(hits, start=1)
    ]


def _can_use_web(turn: _Turn) -> bool:
    return get_settings().web_search_enabled and not llm.is_sensitive(turn.question, turn.masked)


def _web_fallback(question: str, provider: llm.Provider, note: str | None) -> ChatResponse | None:
    hits = web_search.search(question, limit=4)
    try:
        answer, used, why = llm.generate_any(provider, _web_messages(question, hits))
    except llm.LLMError:
        return None
    answer = _normalize(answer).strip()
    if not answer or NOT_FOUND in answer.upper():
        return None
    if used.key != provider.key:
        note = llm.fallback_note(provider, used, why)
    reason = "web_search" if hits else "general_knowledge"
    return ChatResponse(answer=answer, sources=_web_sources(hits), escalate=False, reason=reason).model_copy(
        update=_provider_fields(used, note)
    )


def _stream_web_fallback(question: str, provider: llm.Provider, note: str | None) -> Iterator[str | ChatResponse]:
    hits = web_search.search(question, limit=4)
    try:
        used, why, pieces = llm.open_stream(provider, _web_messages(question, hits))
    except llm.LLMError:
        return
    if used.key != provider.key:
        note = llm.fallback_note(provider, used, why)
    answer = ""
    try:
        for piece in pieces:
            answer += piece
            yield _sse("token", {"text": piece})
    except llm.LLMError:
        return
    answer = _normalize(answer).strip()
    if not answer:
        return
    reason = "web_search" if hits else "general_knowledge"
    yield ChatResponse(answer=answer, sources=_web_sources(hits), escalate=False, reason=reason).model_copy(
        update=_provider_fields(used, note)
    )


@router.post("", response_model=ChatResponse)
def chat(body: ChatRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ChatResponse:
    turn = _begin(db, user, body)
    direct, related = _route(db, turn)
    if direct is not None:
        return _save_and_remember(db, turn, None, direct)
    hits, turn.spelling = _search(turn.question)
    key = _cache_key(turn, hits)
    seen = hits
    resp = None if body.fresh else _cached(key)
    if resp is None:
        resp, context = answer_from(turn.question, hits, turn.provider, turn.note)
        if context is not hits:
            seen = hits + context
        if resp.escalate and _can_use_web(turn):
            web_resp = _web_fallback(turn.question, turn.provider, turn.note)
            if web_resp is not None:
                resp = web_resp
        _cache_answer(key, resp)
    resp = _with_suggestions(db, _role(user), turn, seen, resp)
    return _save_and_remember(db, turn, key, resp.model_copy(update={"links": related}))


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


# Potongan awal ditahan sampai jelas bukan "TIDAK_DITEMUKAN", supaya kata itu tidak sempat tampil.
_HOLD = len(NOT_FOUND) + 2


def _stream_answer(question: str, hits: list[dict], provider: llm.Provider, note: str | None = None) -> Iterator[str | ChatResponse]:
    """Menghasilkan event SSE "token"/"error" (str), lalu ChatResponse final sebagai item terakhir.

    Bila model cloud gagal sebelum mengirim teks apa pun (mis. batas kuota), dialihkan ke model cadangan lalu
    model lokal (lihat llm.open_stream()).
    """
    used, why, pieces = llm.open_stream(provider, _messages(question, hits))
    if used.key != provider.key:
        log.warning("model %s gagal (%s), dijawab %s", llm.label(provider), why, llm.label(used))
        note = llm.fallback_note(provider, used, why)
    yield from _relay(question, hits, used, note, pieces)


def _relay(question: str, hits: list[dict], provider: llm.Provider, note: str | None, pieces: Iterator[str]) -> Iterator[str | ChatResponse]:
    answer = ""
    released = False
    try:
        for piece in pieces:
            answer += piece
            if not released:
                head = answer.lstrip()
                if len(head) >= _HOLD and not head.upper().startswith("TIDAK"):
                    released = True
                    yield _sse("token", {"text": answer})
            else:
                yield _sse("token", {"text": piece})
    except llm.LLMError:
        yield _sse("error", {"detail": "Model bahasa tidak dapat dihubungi."})
        return
    if not released and not answer.strip().upper().startswith("TIDAK"):
        yield _sse("token", {"text": answer})  # jawaban sangat pendek
    yield _finalize(question, answer, hits).model_copy(update=_provider_fields(provider, note))


@router.post("/stream")
def chat_stream(body: ChatRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> StreamingResponse:
    turn = _begin(db, user, body)
    role = _role(user)
    direct, related = _route(db, turn)
    if direct is not None:
        saved = _save_and_remember(db, turn, None, direct)

        def direct_events() -> Iterator[str]:
            yield _sse("token", {"text": saved.answer})
            yield _sse("done", saved.model_dump(mode="json"))

        return StreamingResponse(direct_events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    hits, turn.spelling = _search(turn.question)  # galat retrieval tetap jadi HTTP 503 biasa, sebelum stream dimulai
    key = _cache_key(turn, hits)

    def first_pass() -> Iterator[str | ChatResponse]:
        if not body.fresh and (cached := _cached(key)) is not None:
            yield _sse("token", {"text": cached.answer})
            yield cached
            return
        if (early := _no_context(hits)) is not None:
            yield early
        else:
            yield from _stream_answer(turn.question, hits, turn.provider, turn.note)

    # Session `db` tetap dipakai di generator setelah dependency selesai: Session SQLAlchemy yang
    # sudah di-close dibuka ulang otomatis saat dipakai lagi.
    def events() -> Iterator[str]:
        resp: ChatResponse | None = None
        for item in first_pass():
            if isinstance(item, ChatResponse):
                resp = item
            else:
                yield item
        if resp is None:  # event "error" sudah dikirim
            return
        seen = hits
        if resp.escalate and get_settings().chat_retry_search:
            # "TIDAK_DITEMUKAN" ditahan di _relay, jadi belum ada teks yang tampil dan aman mencoba lagi.
            yield _sse("status", {"text": "Belum ketemu. Mencari lagi dengan istilah lain..."})
            try:
                more = _search_again(turn.question, hits, turn.provider)
            except HTTPException:
                more = []
            if more:
                second: ChatResponse | None = None
                for item in _stream_answer(turn.question, more, turn.provider, turn.note):
                    if isinstance(item, ChatResponse):
                        second = item
                    else:
                        yield item
                if second is None:
                    return
                resp = second
                seen = hits + more
        if resp.escalate and _can_use_web(turn):
            yield _sse("status", {"text": "Tidak ditemukan di dokumen kampus. Mencari di web..."})
            web_resp: ChatResponse | None = None
            for item in _stream_web_fallback(turn.question, turn.provider, turn.note):
                if isinstance(item, ChatResponse):
                    web_resp = item
                else:
                    yield item
            if web_resp is not None:
                resp = web_resp
        _cache_answer(key, resp)
        resp = _with_suggestions(db, role, turn, seen, resp).model_copy(update={"links": related})
        yield _sse("done", _save_and_remember(db, turn, key, resp).model_dump(mode="json"))

    # X-Accel-Buffering: Nginx meneruskan tiap event langsung, tidak ditahan di buffer.
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class SuggestRequest(BaseModel):
    q: str = Field(min_length=1, max_length=300)
    limit: int = Field(default=6, ge=1, le=10)


@router.post("/suggest", response_model=list[suggest.Suggestion])
def suggest_questions(
    body: SuggestRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[suggest.Suggestion]:
    """Saran selagi mengetik (app/suggest.py). POST, bukan GET, supaya teks yang sedang diketik tidak tercatat
    di log akses Nginx, sama alasannya dengan /chat#tanya= di beranda. Teks ini tidak disimpan."""
    return suggest.autocomplete(db, body.q, _role(user), limit=body.limit)


class FeedbackRequest(BaseModel):
    # F-12: "membantu" (👍), "tidak" (👎), atau null untuk membatalkan penilaian.
    value: Literal["membantu", "tidak"] | None


@router.post("/messages/{message_id}/feedback", status_code=status.HTTP_204_NO_CONTENT)
def set_feedback(
    message_id: uuid.UUID, body: FeedbackRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> None:
    """Umpan balik mahasiswa atas satu jawaban asisten (F-12), dihitung di dasbor admin. Jawaban yang dinilai
    "tidak membantu" dibuang dari cache supaya penanya berikutnya mendapat jawaban baru."""
    msg = db.get(Message, message_id)
    # 404 juga untuk pesan milik orang lain (NFR isolasi data), dan untuk pesan mahasiswa sendiri.
    if msg is None or msg.sender != SENDER_ASSISTANT or msg.conversation.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pesan tidak ditemukan.")
    msg.feedback = body.value
    db.commit()
    if body.value == "tidak":
        answer_cache.forget(str(message_id))


@router.get("/models", response_model=list[ModelOption])
def list_models(user: User = Depends(get_current_user)) -> list[ModelOption]:
    """Model yang bisa dipilih. Lokal selalu pertama; komersial hanya bila diaktifkan dan punya API key."""
    default = llm.default().code
    return [ModelOption(code=p.code, label=p.label, model=p.model, local=p.code == llm.LOCAL, default=p.code == default)
            for p in llm.available()]


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[Conversation]:
    rows = db.scalars(
        select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc()).limit(50)
    )
    return list(rows)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Conversation:
    return _own_conversation(db, user, conversation_id)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> None:
    db.delete(_own_conversation(db, user, conversation_id))
    db.commit()


def warm_up_model() -> None:
    """Muat model ke GPU saat backend start, supaya pertanyaan pertama tidak menunggu ±2 menit."""
    settings = get_settings()
    try:
        httpx.post(
            f"{settings.ollama_url}/api/generate",
            json={"model": settings.ollama_model, "keep_alive": settings.ollama_keep_alive},
            timeout=settings.ollama_timeout_seconds,
        )
    except httpx.HTTPError:
        pass  # Ollama belum menyala: tidak fatal, model dimuat saat pertanyaan pertama
