import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.core.security import hash_password
from app.models.users import User
from app.schemas.auth import CreateUserRequest, UpdateUserRequest, UserItem, UserResponse, UsersResponse

router = APIRouter(prefix="/api/v1/users", tags=["Users"])


def _item(u: User) -> UserItem:
    return UserItem(id=u.id, email=u.email, role=u.role, is_active=u.is_active, pending=u.pending)


@router.get("", response_model=UsersResponse, summary="Daftar pengguna (admin)")
def list_users(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return UsersResponse(data=[_item(u) for u in db.query(User).order_by(User.id).all()])


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED, summary="Tambah pengguna (admin)")
def create_user(body: CreateUserRequest, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    existing = db.query(User).filter(func.lower(User.email) == body.email.lower()).first()
    if existing and existing.pending:
        # Admin menambahkan email yang sudah meminta akses: anggap disetujui
        existing.pending, existing.is_active, existing.role = False, True, body.role
        db.commit()
        return UserResponse(data=_item(existing))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email sudah terdaftar.")
    user = User(email=body.email, password=hash_password(body.password or secrets.token_urlsafe(32)), role=body.role, is_active=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserResponse(data=_item(user))


@router.patch("/{user_id}", response_model=UserResponse, summary="Ubah role / status aktif (admin)")
def update_user(
    user_id: int,
    body: UpdateUserRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pengguna tidak ditemukan.")
    removes_admin = user.role == "admin" and (body.role == "viewer" or body.is_active is False)
    if removes_admin:
        # Jangan sampai tidak ada admin aktif yang tersisa.
        active_admins = db.query(User).filter(User.role == "admin", User.is_active.is_(True)).count()
        if active_admins <= 1:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Minimal harus ada satu admin aktif.")
    if user.id == admin.id and body.is_active is False:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tidak bisa menonaktifkan akun sendiri.")
    if body.role is not None:
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
        if body.is_active:
            user.pending = False  # mengaktifkan permintaan akses = menyetujuinya
    db.commit()
    return UserResponse(data=_item(user))


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Tolak permintaan akses (admin)")
def reject_request(user_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Hanya untuk permintaan yang belum disetujui; pengguna aktif cukup dinonaktifkan supaya jejaknya (ack alert) tetap ada."""
    user = db.get(User, user_id)
    if user is None or not user.pending:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Permintaan akses tidak ditemukan.")
    db.delete(user)
    db.commit()
