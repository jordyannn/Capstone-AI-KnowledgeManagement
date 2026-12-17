"""Pemantauan percakapan (F-13): admin melihat riwayat percakapan mahasiswa dengan agen AI untuk keperluan evaluasi.

GET /api/admin/conversations         daftar percakapan mahasiswa (cari isi pesan; saring periode, jalur, eskalasi,
                                     penilaian, dan satu mahasiswa)
GET /api/admin/conversations/{id}    isi satu percakapan, hanya baca

Privasi (UU No. 27/2022 tentang Pelindungan Data Pribadi; lihat juga F-14):
- identitas mahasiswa diganti nama samaran yang stabil, mis. "Mahasiswa #3F9A1C". Pola per orang tetap terlihat
  (mis. satu mahasiswa yang berulang kali tidak terjawab), tetapi siapa orangnya tidak. Evaluasi jawaban tidak
  membutuhkan identitas; bila perlu menindaklanjuti, mahasiswa bisa dihubungi lewat bantuan staf (F-10);
- isi pesan sudah tersamarkan sejak disimpan (NIM, telepon, surel);
- setiap kali admin membuka satu percakapan, aksesnya dicatat di log audit (percakapan_lihat).

Hanya percakapan milik pengguna non-staf yang ditampilkan, sama seperti dasbor: percakapan uji staf tidak ikut
dievaluasi.
"""

import hashlib
import hmac
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.api.chat import StoredMessage
from app.api.support import require_staff
from app.core import audit
from app.core.config import get_settings
from app.core.db import get_db
from app.models import Conversation, Message, Role, User
from app.models.audit import CONVERSATION_VIEW
from app.models.chat import SENDER_ASSISTANT, SENDER_STUDENT
from app.models.support import STAFF_ROLES

router = APIRouter(prefix="/admin/conversations", tags=["pemantauan"])

ROUTES = ("pengetahuan", "layanan", "eskalasi")
_KEY = re.compile(r"^[0-9A-F]{6}$")


def student_key(user_id: int) -> str:
    """Kode samaran 6 karakter heksadesimal. HMAC dengan secret aplikasi: tidak bisa ditebak dari id pengguna."""
    digest = hmac.new(get_settings().secret_key.encode(), f"pemantauan:{user_id}".encode(), hashlib.sha256)
    return digest.hexdigest()[:6].upper()


def pseudonym(user_id: int) -> str:
    return f"Mahasiswa #{student_key(user_id)}"


class MonitorItem(BaseModel):
    id: uuid.UUID
    title: str
    student: str
    student_key: str
    created_at: datetime
    updated_at: datetime
    questions: int
    escalated: int
    helpful: int
    unhelpful: int
    routes: dict[str, int]


class MonitorList(BaseModel):
    items: list[MonitorItem]
    total: int


class MonitorDetail(BaseModel):
    id: uuid.UUID
    title: str
    student: str
    student_key: str
    created_at: datetime
    updated_at: datetime
    messages: list[StoredMessage]


def _students():
    return select(User.id).join(Role, User.role_id == Role.id).where(Role.code.not_in(STAFF_ROLES))


def _has_message(*conditions):
    return exists().where(Message.conversation_id == Conversation.id, *conditions)


@router.get("", response_model=MonitorList)
def list_conversations(
    q: str | None = Query(None, max_length=100),
    days: int | None = Query(None, ge=1, le=365),
    route: Literal["pengetahuan", "layanan", "eskalasi"] | None = None,
    escalated: bool | None = None,
    feedback: Literal["membantu", "tidak"] | None = None,
    student: str | None = Query(None, max_length=6),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> MonitorList:
    query = select(Conversation).where(Conversation.user_id.in_(_students()))
    if q and q.strip():
        pattern = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip().lower()) + "%"
        query = query.where(
            or_(func.lower(Conversation.title).like(pattern, escape="\\"),
                _has_message(func.lower(Message.content).like(pattern, escape="\\")))
        )
    if days is not None:
        query = query.where(Conversation.updated_at >= datetime.now(timezone.utc) - timedelta(days=days))
    if route is not None:
        query = query.where(_has_message(Message.route == route))
    if escalated is not None:
        flagged = _has_message(Message.sender == SENDER_ASSISTANT, Message.escalated.is_(True))
        query = query.where(flagged if escalated else ~flagged)
    if feedback is not None:
        query = query.where(_has_message(Message.feedback == feedback))
    if student is not None:
        key = student.strip().upper()
        if not _KEY.match(key):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Kode mahasiswa tidak valid.")
        # Samaran tidak disimpan: cocokkan dengan menghitung ulang untuk tiap mahasiswa (jumlahnya kecil).
        ids = [uid for uid in db.scalars(_students()) if student_key(uid) == key]
        query = query.where(Conversation.user_id.in_(ids or [-1]))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(db.scalars(query.order_by(Conversation.updated_at.desc()).limit(limit).offset(offset)))

    stats: dict[uuid.UUID, dict] = {
        c.id: {"questions": 0, "escalated": 0, "helpful": 0, "unhelpful": 0, "routes": {}} for c in rows
    }
    if rows:
        tally = db.execute(
            select(Message.conversation_id, Message.sender, Message.escalated, Message.feedback, Message.route, func.count())
            .where(Message.conversation_id.in_(list(stats)))
            .group_by(Message.conversation_id, Message.sender, Message.escalated, Message.feedback, Message.route)
        )
        for conv_id, sender, was_escalated, fb, rt, n in tally:
            s = stats[conv_id]
            if sender == SENDER_STUDENT:
                s["questions"] += n
                continue
            s["escalated"] += n if was_escalated else 0
            s["helpful"] += n if fb == "membantu" else 0
            s["unhelpful"] += n if fb == "tidak" else 0
            if rt:
                s["routes"][rt] = s["routes"].get(rt, 0) + n

    items = [
        MonitorItem(
            id=c.id,
            title=c.title,
            student=pseudonym(c.user_id),
            student_key=student_key(c.user_id),
            created_at=c.created_at,
            updated_at=c.updated_at,
            **stats[c.id],
        )
        for c in rows
    ]
    return MonitorList(items=items, total=total)


@router.get("/{conversation_id}", response_model=MonitorDetail)
def get_conversation(
    conversation_id: uuid.UUID, admin: User = Depends(require_staff), db: Session = Depends(get_db)
) -> MonitorDetail:
    conv = db.scalar(
        select(Conversation).where(and_(Conversation.id == conversation_id, Conversation.user_id.in_(_students())))
    )
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Percakapan tidak ditemukan.")
    audit.record(
        db, CONVERSATION_VIEW, admin, target_type="conversation", target_id=conv.id, detail={"mahasiswa": pseudonym(conv.user_id)}
    )
    db.commit()
    return MonitorDetail(
        id=conv.id,
        title=conv.title,
        student=pseudonym(conv.user_id),
        student_key=student_key(conv.user_id),
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[StoredMessage.model_validate(m, from_attributes=True) for m in conv.messages],
    )
