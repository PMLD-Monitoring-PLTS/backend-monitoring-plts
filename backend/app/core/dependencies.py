from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.jwt import decode_access_token
from app.models.revoked_tokens import RevokedToken
from app.models.users import User

bearer_scheme = HTTPBearer()


def get_token_payload(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> dict:
    """Payload JWT yang valid, belum kedaluwarsa, dan belum dicabut."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token tidak valid atau sudah expired.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(credentials.credentials)
    except JWTError:
        raise credentials_exception
    if payload.get("sub") is None:
        raise credentials_exception
    jti = payload.get("jti")
    # Token lama tanpa jti tidak bisa dicabut, jadi ditolak.
    if jti is None or db.get(RevokedToken, jti) is not None:
        raise credentials_exception
    return payload


def get_current_user(
    payload: dict = Depends(get_token_payload),
    db: Session = Depends(get_db),
) -> User:
    """
    Dependency untuk endpoint yang hanya boleh diakses pengguna yang sudah login.

    Cara pakai di endpoint:
        current_user: User = Depends(get_current_user)
    """
    user = db.query(User).filter(User.id == int(payload["sub"])).first()
    changed = user.password_changed_at if user is not None else None
    stale = changed is not None and payload.get("iat", 0) < int(changed.timestamp())
    if user is None or not user.is_active or stale:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token tidak valid atau sudah expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Hanya admin yang boleh mengubah ambang batas dan mengelola user."""
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hanya admin yang boleh melakukan ini.")
    return user


def revoke_token(db: Session, payload: dict) -> None:
    """Simpan jti ke daftar cabut sampai exp; baris kedaluwarsa dibersihkan sekalian."""
    now = datetime.now(timezone.utc)
    db.query(RevokedToken).filter(RevokedToken.expires_at < now).delete()
    if db.get(RevokedToken, payload["jti"]) is None:
        db.add(RevokedToken(jti=payload["jti"], expires_at=datetime.fromtimestamp(payload["exp"], timezone.utc)))
    db.commit()
