"""Direktori tautan layanan (F-08).

GET    /api/links                daftar tautan aktif, untuk semua pengguna yang login
GET    /api/admin/links          semua tautan (termasuk nonaktif), admin/staf
POST   /api/admin/links          tambah
PATCH  /api/admin/links/{id}     ubah (termasuk mengaktifkan/menonaktifkan)
DELETE /api/admin/links/{id}     hapus
POST   /api/admin/links/preview  coba satu pertanyaan: jalur (F-07) dan tautan yang cocok, untuk menyetel kata kunci

Tautan aktif ditampilkan agen AI saat kata kuncinya cocok dengan pertanyaan (app/routing.py).
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import routing
from app.api.deps import get_current_user
from app.api.support import require_staff
from app.core import audit
from app.core.db import get_db
from app.models import ServiceLink, User
from app.models.audit import LINK_ADD, LINK_DELETE, LINK_UPDATE

router = APIRouter(prefix="/links", tags=["links"])
admin_router = APIRouter(prefix="/admin/links", tags=["links-admin"])


def _http_url(value: str | None) -> str | None:
    # Hanya http(s): nilai seperti "javascript:..." akan menjadi href yang bisa dijalankan di browser.
    if value is not None and not value.lower().startswith(("http://", "https://")):
        raise ValueError("harus diawali http:// atau https://")
    return value


def _clean_keywords(value: str | None) -> str | None:
    if value is None:
        return None
    return ", ".join(k.strip() for k in value.replace("\n", ",").split(",") if k.strip())


class LinkCard(BaseModel):
    """Tautan yang ditampilkan di chat (salinan saat jawaban dibuat)."""

    model_config = ConfigDict(from_attributes=True)

    title: str
    url: str
    description: str = ""


class LinkOut(LinkCard):
    id: int
    keywords: str
    active: bool
    updated_at: datetime


class LinkIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=2, max_length=200)
    url: str = Field(min_length=10, max_length=2048)
    description: str = Field(default="", max_length=500)
    keywords: str = Field(default="", max_length=1000)
    active: bool = True

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        return _http_url(value)

    @field_validator("keywords")
    @classmethod
    def _check_keywords(cls, value: str | None) -> str | None:
        return _clean_keywords(value)


class LinkUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=2, max_length=200)
    url: str | None = Field(default=None, min_length=10, max_length=2048)
    description: str | None = Field(default=None, max_length=500)
    keywords: str | None = Field(default=None, max_length=1000)
    active: bool | None = None

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        return _http_url(value)

    @field_validator("keywords")
    @classmethod
    def _check_keywords(cls, value: str | None) -> str | None:
        return _clean_keywords(value)


class PreviewIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


class PreviewOut(BaseModel):
    route: str
    links: list[LinkCard]


def active_links(db: Session) -> list[ServiceLink]:
    return list(db.scalars(select(ServiceLink).where(ServiceLink.active).order_by(func.lower(ServiceLink.title))))


def _get(db: Session, link_id: int) -> ServiceLink:
    link = db.get(ServiceLink, link_id)
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tautan tidak ditemukan.")
    return link


@router.get("", response_model=list[LinkCard])
def list_active(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[ServiceLink]:
    return active_links(db)


@admin_router.get("", response_model=list[LinkOut])
def list_all(staff: User = Depends(require_staff), db: Session = Depends(get_db)) -> list[ServiceLink]:
    return list(db.scalars(select(ServiceLink).order_by(ServiceLink.active.desc(), func.lower(ServiceLink.title))))


@admin_router.post("", response_model=LinkOut, status_code=status.HTTP_201_CREATED)
def create_link(body: LinkIn, staff: User = Depends(require_staff), db: Session = Depends(get_db)) -> ServiceLink:
    link = ServiceLink(**body.model_dump())
    db.add(link)
    db.flush()
    audit.record(db, LINK_ADD, staff, target_type="service_link", target_id=link.id,
                 detail={"judul": link.title, "url": link.url[:300]})
    db.commit()
    return link


@admin_router.patch("/{link_id}", response_model=LinkOut)
def update_link(link_id: int, body: LinkUpdate, staff: User = Depends(require_staff), db: Session = Depends(get_db)) -> ServiceLink:
    link = _get(db, link_id)
    changed = []
    for name, value in body.model_dump(exclude_unset=True).items():
        if value is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Isian tidak boleh kosong.")
        if getattr(link, name) != value:
            setattr(link, name, value)
            changed.append(name)
    if changed:
        labels = {"title": "judul", "url": "url", "description": "deskripsi", "keywords": "kata kunci", "active": "status aktif"}
        audit.record(db, LINK_UPDATE, staff, target_type="service_link", target_id=link.id,
                     detail={"judul": link.title, "diubah": ", ".join(labels[c] for c in changed)})
        db.commit()
    return link


@admin_router.delete("/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_link(link_id: int, staff: User = Depends(require_staff), db: Session = Depends(get_db)) -> None:
    link = _get(db, link_id)
    audit.record(db, LINK_DELETE, staff, target_type="service_link", target_id=link.id, detail={"judul": link.title})
    db.delete(link)
    db.commit()


@admin_router.post("/preview", response_model=PreviewOut)
def preview(body: PreviewIn, staff: User = Depends(require_staff), db: Session = Depends(get_db)) -> PreviewOut:
    """Tanpa riwayat percakapan: pertanyaan dianggap berdiri sendiri."""
    decision = routing.classify(body.question, body.question, active_links(db))
    return PreviewOut(route=decision.route, links=[LinkCard.model_validate(link) for link in decision.links])
