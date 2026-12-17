"""Manajemen pengguna (F-03): admin melihat daftar pengguna, mengubah peran, dan menonaktifkan akun.

GET    /api/admin/users                  daftar pengguna (cari nama/email, saring peran dan status)
POST   /api/admin/users                  siapkan akun: login SSO Microsoft, atau akun lokal dengan sandi awal
PATCH  /api/admin/users/{id}             ubah peran dan/atau status aktif
POST   /api/admin/users/{id}/password    buat sandi baru untuk akun lokal

Menyiapkan akun dan membuat sandi baru melengkapi tiga kemampuan F-03. Halaman login sudah mengarahkan pengguna
yang lupa sandi atau belum punya akun ke admin prodi, dan login SSO sudah menautkan akun yang disiapkan admin.

Peran yang bisa diberikan hanya dua, sesuai F-02: mahasiswa dan admin/staf. Peran lama dari rancangan awal
(kaprodi, dosen, staf) tetap terbaca, tetapi tidak ditawarkan lagi.

Sandi dibuat sistem (acak, 16 karakter tanpa huruf/angka yang mirip), dikembalikan SEKALI di respons supaya admin
bisa meneruskannya ke pengguna, dan hanya disimpan sebagai hash bcrypt. Log audit tidak pernah memuat sandi.

Pengaman:
- admin tidak bisa menurunkan peran atau menonaktifkan akunnya sendiri. Karena pelakunya selalu admin aktif,
  aturan ini sekaligus menjamin selalu ada minimal satu admin aktif;
- akun nonaktif ditolak pada request berikutnya (get_current_user), dan juga saat login dengan sandi maupun SSO;
- admin/staf yang diturunkan atau dinonaktifkan langsung dianggap offline di livechat.
"""

import re
import secrets
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.support import require_staff
from app.core import audit
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import hash_password
from app.core.sso import email_domain_allowed
from app.models import Role, User
from app.models.audit import PASSWORD_RESET, ROLE_CHANGE, USER_ACTIVATE, USER_ADD, USER_DEACTIVATE
from app.models.support import STAFF_ROLES, StaffPresence
from app.models.user import AUTH_LOCAL

router = APIRouter(prefix="/admin/users", tags=["pengguna"])

ROLE_STUDENT = "mahasiswa"
ROLE_ADMIN = "admin"
# Peran yang bisa dipilih admin (kode -> label). Admin dan staf punya akses yang sama (STAFF_ROLES).
ASSIGNABLE = {ROLE_STUDENT: "Mahasiswa", ROLE_ADMIN: "Admin/Staf"}
METHOD_SSO = "sso"
METHOD_PASSWORD = "sandi"

# Tanpa 0/O dan 1/l/I supaya sandi mudah dibacakan atau diketik ulang.
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def new_password() -> str:
    """16 karakter acak (sekitar 93 bit), dikelompokkan per 4: "Ab3d-Ef5h-...". Tanda hubung ikut jadi bagian sandi."""
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(16))
    return "-".join(raw[i : i + 4] for i in range(0, 16, 4))


# ---------- skema ----------


class UserRow(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    role_name: str
    is_staff: bool
    is_active: bool
    # "sso": masuk lewat Microsoft; "sandi": sandi lokal; "keduanya": akun lokal yang juga sudah tertaut SSO.
    login: Literal["sso", "sandi", "keduanya"]
    # Untuk akun SSO: sudah pernah masuk (identitas Microsoft tertaut) atau masih menunggu login pertama.
    sso_linked: bool
    created_at: datetime
    last_login_at: datetime | None


class UserList(BaseModel):
    items: list[UserRow]
    total: int
    counts: dict[str, int]
    roles: dict[str, str]


class UserCreate(BaseModel):
    email: str = Field(min_length=6, max_length=255)
    full_name: str = Field(min_length=2, max_length=255)
    role: Literal["mahasiswa", "admin"] = ROLE_STUDENT
    method: Literal["sso", "sandi"] = METHOD_PASSWORD

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL.fullmatch(v):
            raise ValueError("Format email tidak valid.")
        return v

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Minimal 2 karakter.")
        return v


class UserCreated(BaseModel):
    user: UserRow
    # Hanya untuk akun dengan sandi lokal, dan hanya di respons ini.
    password: str | None = None


class UserUpdate(BaseModel):
    role: Literal["mahasiswa", "admin"] | None = None
    is_active: bool | None = None


class PasswordOut(BaseModel):
    password: str


# ---------- bantuan ----------


def _role_label(user: User) -> str:
    code = user.role.code
    if code in STAFF_ROLES:
        return ASSIGNABLE[ROLE_ADMIN]
    return ASSIGNABLE.get(code, user.role.name)


def _row(user: User) -> UserRow:
    has_password = user.password_hash is not None
    login = "keduanya" if has_password and user.external_id else "sandi" if has_password else "sso"
    return UserRow(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.code,
        role_name=_role_label(user),
        is_staff=user.role.code in STAFF_ROLES,
        is_active=user.is_active,
        login=login,
        sso_linked=user.external_id is not None,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


def _get(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pengguna tidak ditemukan.")
    return user


def _role(db: Session, code: str) -> Role:
    role = db.scalar(select(Role).where(Role.code == code))
    if role is None:  # tabel roles diisi app.seed saat container start
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, f"Peran '{code}' belum ada di basis data.")
    return role


def _set_offline(db: Session, user_id: int) -> None:
    presence = db.get(StaffPresence, user_id)
    if presence is not None:
        presence.online = False


# ---------- endpoint ----------


@router.get("", response_model=UserList)
def list_users(
    q: str | None = Query(None, max_length=100),
    role: Literal["staf", "mahasiswa"] | None = None,
    status_: Literal["aktif", "nonaktif"] | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> UserList:
    query = select(User).join(Role, User.role_id == Role.id)
    if q and q.strip():
        pattern = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip().lower()) + "%"
        query = query.where(
            or_(func.lower(User.email).like(pattern, escape="\\"), func.lower(User.full_name).like(pattern, escape="\\"))
        )
    if role == "staf":
        query = query.where(Role.code.in_(STAFF_ROLES))
    elif role == "mahasiswa":
        query = query.where(Role.code.not_in(STAFF_ROLES))
    if status_ is not None:
        query = query.where(User.is_active.is_(status_ == "aktif"))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(func.lower(User.full_name), User.id).limit(limit).offset(offset)).unique().all()

    everyone = db.scalar(select(func.count(User.id))) or 0
    active = db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0
    staff = db.scalar(select(func.count(User.id)).join(Role, User.role_id == Role.id).where(Role.code.in_(STAFF_ROLES))) or 0
    counts = {"semua": everyone, "aktif": active, "nonaktif": everyone - active, "staf": staff, "mahasiswa": everyone - staff}
    return UserList(items=[_row(u) for u in rows], total=total, counts=counts, roles=ASSIGNABLE)


@router.post("", response_model=UserCreated, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, admin: User = Depends(require_staff), db: Session = Depends(get_db)) -> UserCreated:
    if db.scalar(select(User.id).where(func.lower(User.email) == body.email)) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Email ini sudah terdaftar. Cari di daftar pengguna untuk mengubah peran atau statusnya.",
        )
    domains = get_settings().sso_domains
    if body.method == METHOD_SSO and not email_domain_allowed(body.email, domains):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Login SSO hanya untuk akun Microsoft Telkom University (@{', @'.join(sorted(domains))}). "
            "Untuk email lain, pilih sandi lokal.",
        )

    password = new_password() if body.method == METHOD_PASSWORD else None
    user = User(
        email=body.email,
        full_name=body.full_name,
        password_hash=hash_password(password) if password else None,
        role=_role(db, body.role),
        auth_provider=AUTH_LOCAL,  # dibuat admin; tertaut ke Microsoft saat login SSO pertama
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email ini sudah terdaftar.") from None
    audit.record(
        db,
        USER_ADD,
        admin,
        target_type="user",
        target_id=user.id,
        detail={"email": user.email, "peran": ASSIGNABLE[body.role], "login": "SSO Microsoft" if password is None else "sandi lokal"},
    )
    db.commit()
    db.refresh(user)
    return UserCreated(user=_row(user), password=password)


@router.patch("/{user_id}", response_model=UserRow)
def update_user(user_id: int, body: UserUpdate, admin: User = Depends(require_staff), db: Session = Depends(get_db)) -> UserRow:
    user = _get(db, user_id)
    demote = body.role is not None and body.role not in STAFF_ROLES
    if user.id == admin.id and (demote or body.is_active is False):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Anda tidak dapat menurunkan peran atau menonaktifkan akun sendiri. Minta admin lain melakukannya.",
        )

    if body.role is not None and user.role.code != body.role:
        was_staff = user.role.code in STAFF_ROLES
        before = _role_label(user)
        user.role = _role(db, body.role)
        audit.record(
            db,
            ROLE_CHANGE,
            admin,
            target_type="user",
            target_id=user.id,
            detail={"email": user.email, "dari": before, "ke": ASSIGNABLE[body.role]},
        )
        if was_staff and demote:
            _set_offline(db, user.id)

    if body.is_active is not None and user.is_active != body.is_active:
        user.is_active = body.is_active
        audit.record(
            db,
            USER_ACTIVATE if body.is_active else USER_DEACTIVATE,
            admin,
            target_type="user",
            target_id=user.id,
            detail={"email": user.email},
        )
        if not body.is_active:
            _set_offline(db, user.id)

    db.commit()
    db.refresh(user)
    return _row(user)


@router.post("/{user_id}/password", response_model=PasswordOut)
def reset_password(user_id: int, admin: User = Depends(require_staff), db: Session = Depends(get_db)) -> PasswordOut:
    user = _get(db, user_id)
    if user.password_hash is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Akun ini masuk lewat SSO Microsoft, jadi tidak memakai sandi lokal. Sandinya dikelola Microsoft.",
        )
    password = new_password()
    user.password_hash = hash_password(password)
    audit.record(db, PASSWORD_RESET, admin, target_type="user", target_id=user.id, detail={"email": user.email})
    db.commit()
    return PasswordOut(password=password)
