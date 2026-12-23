from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, set_auth_cookie
from app.core import audit
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import DUMMY_HASH, hash_password, verify_password
from app.models import User
from app.models.audit import LOGIN, LOGIN_FAILED, PASSWORD_CHANGE
from app.models.support import STAFF_ROLES
from app.schemas.auth import LoginRequest, PasswordChange, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=UserOut)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> User:
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))

    # Selalu verifikasi hash agar waktu respons tidak membocorkan apakah email terdaftar.
    # User SSO tidak punya password_hash: tetap verifikasi hash tiruan (waktu sama), lalu tolak
    # secara eksplisit. Penolakan tidak boleh bergantung pada hasil verifikasi, karena hash tiruan
    # cocok dengan sandi "dummy-password".
    has_password = user is not None and user.password_hash is not None
    password_ok = verify_password(payload.password, user.password_hash if has_password else DUMMY_HASH)
    if user is None or not has_password or not password_ok or not user.is_active:
        # F-15: upaya login gagal dicatat (email yang dicoba, tanpa sandi) untuk mendeteksi tebak-sandi.
        audit.record(db, LOGIN_FAILED, actor_email=email[:255], detail={"metode": "sandi"})
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email atau kata sandi salah.")

    user.last_login_at = datetime.now(timezone.utc)
    if user.role.code in STAFF_ROLES:  # login mahasiswa tidak dicatat (bukan aktivitas admin)
        audit.record(db, LOGIN, user, detail={"metode": "sandi"})
    db.commit()
    set_auth_cookie(response, user.id)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(key=settings.cookie_name, path="/")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.post("/tour", status_code=status.HTTP_204_NO_CONTENT)
def complete_tour(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    """Tandai tur navigator sudah selesai atau dilewati untuk akun ini."""
    user.tour_completed_at = datetime.now(timezone.utc)
    db.commit()


@router.delete("/tour", status_code=status.HTTP_204_NO_CONTENT)
def reset_tour(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    """Reset status tur navigator agar dapat diputar ulang lintas perangkat."""
    user.tour_completed_at = None
    db.commit()


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: PasswordChange, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    """Ganti sandi sendiri, mis. setelah menerima sandi awal dari admin (F-03). Hanya untuk akun bersandi lokal."""
    if user.password_hash is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Akun ini masuk lewat SSO Microsoft, jadi tidak memakai sandi lokal.")
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Sandi saat ini salah.")
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Sandi baru harus berbeda dari sandi saat ini.")
    user.password_hash = hash_password(body.new_password)
    # Dicatat untuk semua peran: penggantian sandi relevan untuk menelusuri pengambilalihan akun.
    audit.record(db, PASSWORD_CHANGE, user, target_type="user", target_id=user.id)
    db.commit()
