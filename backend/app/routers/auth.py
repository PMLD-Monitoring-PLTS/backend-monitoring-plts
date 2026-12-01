from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, get_token_payload, revoke_token
from app.core.jwt import create_access_token
from app.core.security import hash_password, verify_password
from app.models.users import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    MeData,
    MeResponse,
)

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
    # 1. Cari user berdasarkan email
    user = db.query(User).filter(User.email == payload.email).first()

    # 2. Validasi — gunakan pesan error yang sama untuk mencegah user enumeration
    if not user or not verify_password(payload.password, user.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email atau password salah.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akun tidak aktif.",
        )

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
    """Setelah berhasil, token saat ini dicabut sehingga pengguna perlu login ulang."""
    if not verify_password(body.current_password, user.password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password saat ini salah.")
    user.password = hash_password(body.new_password)
    db.commit()
    revoke_token(db, payload)
    return LogoutResponse(message="Password diganti. Silakan login ulang.")
