"""Pemantauan sederhana untuk admin/staf (UC-07, SCRUM-80).

GET /api/admin/stats?days=30
GET /api/admin/stats/llm   : rantai model AI (utama, cadangan, lokal), yang sedang diistirahatkan, dan cache jawaban
Angka dihitung dari percakapan MAHASISWA saja. Percakapan akun admin/staf (mis. skrip evaluasi yang
login sebagai admin) tidak dihitung, supaya angka mencerminkan pemakaian sebenarnya.
"""

import statistics
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import answer_cache, llm, routing
from app.api.support import require_staff
from app.core.db import get_db
from app.models import Conversation, Message, Role, SupportMessage, SupportRequest, User
from app.models.chat import SENDER_ASSISTANT, SENDER_STUDENT
from app.models.support import SENDER_STAFF, STAFF_ROLES, STATUS_ACTIVE, STATUS_CLOSED, STATUS_WAITING
from app.topics import LABELS, classify_thread

router = APIRouter(prefix="/admin/stats", tags=["stats"])


class DayCount(BaseModel):
    date: date
    questions: int
    escalated: int


class TopicCount(BaseModel):
    code: str
    label: str
    questions: int
    escalated: int


class Stats(BaseModel):
    days: int
    questions: int
    students: int
    answered: int
    escalated: int
    escalated_pct: float
    feedback_up: int
    feedback_down: int
    support_waiting: int
    support_active: int
    support_closed: int
    support_livechat: int
    support_ticket: int
    first_reply_median_minutes: float | None
    by_category: dict[str, int]
    # Topik pertanyaan ke asisten (aturan kata kunci, lihat app/topics.py), terbanyak dulu.
    by_topic: list[TopicCount]
    per_day: list[DayCount]
    # F-07: hasil akhir tiap jawaban asisten. "layanan" = dijawab dengan tautan, "eskalasi" = ditawari eskalasi
    # (diminta mahasiswa atau dokumen tidak cukup relevan), "pengetahuan" = dijawab dari dokumen.
    by_route: dict[str, int] = {}


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _by_topic(msgs) -> list[TopicCount]:
    """msgs urut waktu. Eskalasi dihitung pada topik pertanyaan yang tidak terjawab itu."""
    threads: dict = {}
    for m in msgs:
        threads.setdefault(m.conversation_id, []).append(m)
    counts: dict[str, list[int]] = {}
    for thread in threads.values():
        topics = iter(classify_thread([m.content for m in thread if m.sender == SENDER_STUDENT]))
        current = None
        for m in thread:
            if m.sender == SENDER_STUDENT:
                current = next(topics)
                counts.setdefault(current, [0, 0])[0] += 1
            elif m.escalated and current:
                counts[current][1] += 1
    rows = [TopicCount(code=c, label=LABELS[c], questions=q, escalated=e) for c, (q, e) in counts.items()]
    return sorted(rows, key=lambda r: (-r.questions, r.label))


@router.get("", response_model=Stats)
def stats(
    days: int = Query(30, ge=1, le=365),
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> Stats:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    student_ids = select(User.id).join(Role).where(Role.code.not_in(STAFF_ROLES))

    msgs = db.execute(
        select(Message.sender, Message.escalated, Message.feedback, Message.created_at, Message.content,
               Message.conversation_id, Message.route, Conversation.user_id)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Conversation.user_id.in_(student_ids), Message.created_at >= since)
        .order_by(Message.created_at)
    ).all()
    questions = [m for m in msgs if m.sender == SENDER_STUDENT]
    answers = [m for m in msgs if m.sender == SENDER_ASSISTANT]
    escalated = sum(1 for m in answers if m.escalated)
    by_route = dict.fromkeys(routing.ROUTES, 0)
    for m in answers:
        outcome = routing.ROUTE_SERVICE if m.route == routing.ROUTE_SERVICE else (
            routing.ROUTE_ESCALATE if m.escalated else routing.ROUTE_KNOWLEDGE)
        by_route[outcome] += 1

    per_day: dict[date, list[int]] = {}
    for m in msgs:
        d = _aware(m.created_at).date()
        row = per_day.setdefault(d, [0, 0])
        if m.sender == SENDER_STUDENT:
            row[0] += 1
        elif m.escalated:
            row[1] += 1

    reqs = list(db.scalars(select(SupportRequest).where(SupportRequest.created_at >= since)))
    waits = []
    for r in reqs:
        first_staff = next((sm for sm in r.messages if sm.sender_role == SENDER_STAFF), None)
        if first_staff:
            waits.append((_aware(first_staff.created_at) - _aware(r.created_at)).total_seconds() / 60)
    by_category: dict[str, int] = {}
    for r in reqs:
        by_category[r.category] = by_category.get(r.category, 0) + 1

    return Stats(
        days=days,
        questions=len(questions),
        students=len({m.user_id for m in questions}),
        answered=len(answers) - escalated,
        escalated=escalated,
        escalated_pct=round(100 * escalated / len(answers), 1) if answers else 0.0,
        feedback_up=sum(1 for m in answers if m.feedback == "membantu"),
        feedback_down=sum(1 for m in answers if m.feedback == "tidak"),
        support_waiting=sum(1 for r in reqs if r.status == STATUS_WAITING),
        support_active=sum(1 for r in reqs if r.status == STATUS_ACTIVE),
        support_closed=sum(1 for r in reqs if r.status == STATUS_CLOSED),
        support_livechat=sum(1 for r in reqs if r.kind == "livechat"),
        support_ticket=sum(1 for r in reqs if r.kind == "tiket"),
        first_reply_median_minutes=round(statistics.median(waits), 1) if waits else None,
        by_category=by_category,
        by_topic=_by_topic(msgs),
        per_day=[DayCount(date=d, questions=v[0], escalated=v[1]) for d, v in sorted(per_day.items())],
        by_route=by_route,
    )


class ProviderState(BaseModel):
    label: str
    model: str
    role: str  # "utama" | "cadangan" | "lokal"
    resting_reason: str | None = None  # mis. "batas kuota harian"
    seconds_left: int | None = None


class LLMStatus(BaseModel):
    chain: list[ProviderState]
    cache_entries: int
    cache_hits: int
    cache_misses: int


@router.get("/llm", response_model=LLMStatus)
def llm_status(staff: User = Depends(require_staff)) -> LLMStatus:
    """Kenapa jawaban sedang lambat? Model yang kena batas kuota diistirahatkan dan pertanyaan dijawab model
    berikutnya di rantai (lihat app/llm.py). Status ini hanya di memori backend sejak backend terakhir dimulai."""
    resting = {(r["code"], r["model"]): r for r in llm.resting_status()}
    out = []
    for i, p in enumerate(llm.chain(llm.default())):
        r = resting.get(p.key)
        role = "lokal" if p.code == llm.LOCAL else "utama" if i == 0 else "cadangan"
        out.append(ProviderState(label=p.label, model=p.model, role=role,
                                 resting_reason=r["reason"] if r else None, seconds_left=r["seconds_left"] if r else None))
    c = answer_cache.stats()
    return LLMStatus(chain=out, cache_entries=c["entries"], cache_hits=c["hits"], cache_misses=c["misses"])