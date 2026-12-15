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
"""

import json
import logging
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import llm, suggest
from app.api.citations import fix_citations
from app.api.lists import complete_lists
from app.api.deps import get_current_user
from app.contextualize import Turn, alternative_queries, needs_context, standalone
from app.core.config import get_settings
from app.core.pii import mask as mask_pii
from app.core.db import get_db
from app.models import Conversation, Message, User
from app.models.chat import SENDER_ASSISTANT, SENDER_STUDENT

router = APIRouter(prefix="/chat", tags=["chat"])
log = logging.getLogger("chat")

NOT_FOUND = "TIDAK_DITEMUKAN"

SYSTEM_PROMPT = f"""Kamu adalah asisten layanan informasi administratif untuk mahasiswa Program Studi S1 Sistem Informasi Telkom University Jakarta.
Aturan:
1. Jawab HANYA berdasarkan KONTEKS yang diberikan. Jangan memakai pengetahuan lain dan jangan mengarang.
2. WAJIB: setiap kalimat yang memuat fakta diakhiri nomor sumber dalam kurung siku, misalnya [1] atau [2][3], sesuai nomor potongan konteks.
3. Pertahankan angka, tanggal, dan syarat persis seperti di konteks, termasuk pengecualiannya. Jika konteks menjawab dengan daftar bernomor (syarat, ketentuan, langkah, dokumen), tulis ulang daftar itu dengan nomor dan jumlah butir yang sama seperti di konteks: jangan melewatkan, memecah, atau menggabungkan butir.
4. Jika PERTANYAAN hanya berupa kata kunci atau nama topik, bukan kalimat tanya (misalnya "SAGE", "cuti akademik", atau judul bagian dokumen), anggap mahasiswa meminta penjelasan tentang topik itu: rangkum isi konteks yang membahas topik tersebut.
5. Jika konteks tidak memuat jawaban atau tidak membahas topik yang ditanyakan, atau pertanyaan di luar urusan administratif akademik, jawab tepat satu kata: {NOT_FOUND}
6. Jika aturan di konteks berbeda per jenjang (diploma, sarjana, magister, doktor, ekstensi, PJJ), jawab untuk mahasiswa sarjana (S1) reguler kecuali pertanyaan menyebut jenjang lain, dan sebutkan jenjangnya. Jangan menggabungkan aturan dari jenjang yang berbeda.
7. Jawab dalam Bahasa Indonesia yang jelas dan ringkas, dengan kalimat lengkap. Jangan hanya menjawab "ada", "ya", atau angka: sebutkan isinya, termasuk alamat tautan bila ditanya."""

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
    created_at: datetime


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


def _retrieve(question: str) -> list[dict]:
    settings = get_settings()
    try:
        r = httpx.post(f"{settings.rag_url}/search", json={"query": question, "k": settings.chat_top_k}, timeout=60)
        r.raise_for_status()
        return r.json()["hits"]
    except (httpx.HTTPError, KeyError) as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Layanan pencarian belum siap.") from exc


def _no_context(hits: list[dict]) -> ChatResponse | None:
    # Hasil hybrid: potongan dari BM25 saja bisa ber-skor cosine 0, jadi ambang dipakai pada skor
    # tertinggi, bukan per potongan.
    if not hits or max(h["score"] for h in hits) < get_settings().chat_min_score:
        return ChatResponse(answer=NO_CONTEXT_ANSWER, sources=[], escalate=True, reason="tidak ada dokumen yang cukup relevan")
    return None


def _messages(question: str, hits: list[dict]) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"KONTEKS:\n{_context(hits)}\n\nPERTANYAAN: {question}"},
    ]


def _provider_fields(provider: llm.Provider, note: str | None) -> dict:
    return {"llm_used": llm.label(provider), "llm_note": note}


_LATEX = {r"\le": "≤", r"\leq": "≤", r"\ge": "≥", r"\geq": "≥"}


def _normalize(answer: str) -> str:
    """Seragamkan keluaran antar model. gpt-oss (Groq) menulis sitasi sebagai 【4】 atau 【4†sumber】 dan
    memakai **tebal** Markdown, sedangkan UI menampilkan teks polos dan pemeriksa sitasi mencari [4]."""
    answer = re.sub(r"\s*【(\d+)(?:†[^】]*)?】", r" [\1]", answer)
    # Gemini menulis simbol perbandingan sebagai LaTeX ("$\\le$ 3,50").
    answer = re.sub(r"\$\s*(\\leq?|\\geq?|[<>])\s*\$", lambda m: _LATEX.get(m.group(1), m.group(1)), answer)
    return answer.replace("**", "")


def _finalize(question: str, answer: str, hits: list[dict]) -> ChatResponse:
    answer = _normalize(answer).strip()
    if NOT_FOUND in answer.upper():
        return ChatResponse(answer=NOT_FOUND_ANSWER, sources=[], escalate=True, reason="model menyatakan konteks tidak memuat jawaban")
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
    question: str  # sudah berdiri sendiri; inilah yang dicari dan dijawab
    masked: list[str]
    provider: llm.Provider
    note: str | None
    interpreted_as: str | None

    def complete(self, resp: ChatResponse) -> ChatResponse:
        return resp.model_copy(update={"masked": self.masked, "interpreted_as": self.interpreted_as})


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
    return _Turn(conv, full, masked, provider, note, full if full != question else None)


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
    try:
        answer = llm.generate(provider, _messages(question, hits))
    except llm.LLMError as exc:
        if provider.code == llm.LOCAL:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Model bahasa tidak dapat dihubungi.") from exc
        # Model cloud gagal atau kena batas kuota (free tier Groq: 8.000 token/menit, ±2–3 pertanyaan):
        # jawaban tetap diberikan oleh model lokal, supaya layanan tetap tersedia.
        log.warning("model %s gagal (%s), dialihkan ke lokal", provider.code, exc)
        provider, note = llm.local(), f"{provider.label} sedang tidak tersedia ({exc.reason}), dijawab model lokal"
        try:
            answer = llm.generate(provider, _messages(question, hits))
        except llm.LLMError as exc2:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Model bahasa tidak dapat dihubungi.") from exc2
    return _finalize(question, answer, hits).model_copy(update=_provider_fields(provider, note))


def _role(user: User) -> str | None:
    return user.role.code if user.role else None


def _with_suggestions(db: Session, role: str | None, question: str, hits: list[dict], resp: ChatResponse) -> ChatResponse:
    """Tambahkan saran (app/suggest.py): "Mungkin maksud Anda" bila dieskalasi, "Pertanyaan terkait" bila
    pertanyaannya hanya kata kunci. Gagal membuat saran tidak boleh menggagalkan jawaban."""
    try:
        if resp.escalate:
            found = suggest.did_you_mean(db, question, role, {str(h.get("document_id", "")) for h in hits})
        elif suggest.is_keyword_query(question):
            found = suggest.related(db, question, role, {s.title for s in resp.sources})
        else:
            return resp
    except Exception:  # noqa: BLE001
        log.exception("saran gagal dibuat")
        return resp
    return resp.model_copy(update={"suggestions": found})


@router.post("", response_model=ChatResponse)
def chat(body: ChatRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ChatResponse:
    turn = _begin(db, user, body)
    hits = _retrieve(turn.question)
    resp = _no_context(hits) or _generate(turn.question, hits, turn.provider, turn.note)
    seen = hits
    if resp.escalate and (more := _search_again(turn.question, hits, turn.provider)):
        resp = _generate(turn.question, more, turn.provider, turn.note)
        seen = hits + more
    resp = _with_suggestions(db, _role(user), turn.question, seen, resp)
    return _save_answer(db, turn.conv, turn.complete(resp))

def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


# Potongan awal ditahan sampai jelas bukan "TIDAK_DITEMUKAN", supaya kata itu tidak sempat tampil.
_HOLD = len(NOT_FOUND) + 2


def _stream_answer(question: str, hits: list[dict], provider: llm.Provider, note: str | None = None) -> Iterator[str | ChatResponse]:
    """Menghasilkan event SSE "token"/"error" (str), lalu ChatResponse final sebagai item terakhir.

    Bila model cloud gagal sebelum mengirim teks apa pun (mis. batas kuota), dialihkan ke model lokal.
    """
    if provider.code != llm.LOCAL:
        pieces = llm.stream(provider, _messages(question, hits))
        try:
            first = next(pieces, "")
        except llm.LLMError as exc:
            log.warning("model %s gagal (%s), dialihkan ke lokal", provider.code, exc)
            note = f"{provider.label} sedang tidak tersedia ({exc.reason}), dijawab model lokal"
            provider = llm.local()
        else:
            yield from _relay(question, hits, provider, note, _chain(first, pieces))
            return
    yield from _relay(question, hits, provider, note, llm.stream(provider, _messages(question, hits)))


def _chain(first: str, rest: Iterator[str]) -> Iterator[str]:
    if first:
        yield first
    yield from rest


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
    hits = _retrieve(turn.question)  # galat retrieval tetap jadi HTTP 503 biasa, sebelum stream dimulai

    def first_pass() -> Iterator[str | ChatResponse]:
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
        resp = _with_suggestions(db, role, turn.question, seen, resp)
        yield _sse("done", _save_answer(db, turn.conv, turn.complete(resp)).model_dump(mode="json"))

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
