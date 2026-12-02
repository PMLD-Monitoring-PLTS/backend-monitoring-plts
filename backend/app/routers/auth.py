import threading
import time
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, get_token_payload, revoke_token
from app.core.jwt import create_access_token
from app.core.security import DUMMY_HASH, hash_password, verify_password
from app.models.users import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    MeData,
    MeResponse,
)

class LoginLimiter:
    """
    Maksimal MAX_FAILS login gagal per email dalam WINDOW detik, lalu 429 sampai jendela lewat.
    Per email, bukan per IP: di balik nginx semua request datang dari IP container yang sama.
    shortcut: disimpan di memori proses (uvicorn 1 worker), reset saat restart; pindah ke DB/Redis bila worker > 1.
    """

    MAX_FAILS = 5
    WINDOW = 15 * 60

    def __init__(self):
        self._fails: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        self._fails[key] = [t for t in self._fails[key] if now - t < self.WINDOW]
        return self._fails[key]

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key, time.monotonic())) >= self.MAX_FAILS

    def fail(self, key: str) -> None:
        with self._lock:
            self._recent(key, time.monotonic()).append(time.monotonic())

    def reset(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)


login_limiter = LoginLimiter()

router = APIRouter(
    prefix="/api/v1/auth",
    tags=["Auth"],
)


@router.post(
    "/login",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Login",
)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """
    Login menggunakan email dan password.
    Mengembalikan JWT access token yang dipakai untuk mengakses endpoint terproteksi.
    """
    email = payload.email.lower()
    if login_limiter.blocked(email):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Terlalu banyak percobaan. Coba lagi dalam 15 menit.")

    # 1. Cari user berdasarkan email
    user = db.query(User).filter(func.lower(User.email) == email).first()

    # 2. Validasi — pesan dan waktu respons sama untuk email terdaftar maupun tidak
    ok = verify_password(payload.password, user.password if user else DUMMY_HASH)
    if not user or not ok:
        login_limiter.fail(email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email atau password salah.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akun tidak aktif.",
        )

    login_limiter.reset(email)
    # 3. Buat dan kembalikan token
    token = create_access_token(user_id=user.id, email=user.email, role=user.role)
    return LoginResponse(
        status="success",
        access_token=token,
        token_type="bearer",
        role=user.role,
    )


@router.post(
    "/logout",
    response_model=LogoutResponse,
    status_code=status.HTTP_200_OK,
    summary="Logout",
)
def logout(payload: dict = Depends(get_token_payload), db: Session = Depends(get_db)):
    """Mencabut token yang sedang dipakai; token itu ditolak walaupun belum kedaluwarsa."""
    revoke_token(db, payload)
    return LogoutResponse(
        status="success",
        message="Logout berhasil.",
    )


@router.get("/me", response_model=MeResponse, summary="Profil pengguna yang sedang login")
def me(user: User = Depends(get_current_user)):
    return MeResponse(data=MeData(id=user.id, email=user.email, role=user.role))


@router.post("/change-password", response_model=LogoutResponse, summary="Ganti password sendiri")
def change_password(
    body: ChangePasswordRequest,
    payload: dict = Depends(get_token_payload),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Setelah berhasil, semua token pengguna ini (di perangkat mana pun) tidak berlaku lagi."""
    if not verify_password(body.current_password, user.password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password saat ini salah.")
    user.password = hash_password(body.new_password)
    user.password_changed_at = datetime.now(timezone.utc)
    db.commit()
    revoke_token(db, payload)
    return LogoutResponse(message="Password diganti. Silakan login ulang.")
