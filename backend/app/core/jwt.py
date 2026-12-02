import os
import uuid
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "480"))

if not JWT_SECRET_KEY:
    raise RuntimeError("JWT_SECRET_KEY belum dikonfigurasi di .env")


def create_access_token(user_id: int, email: str, role: str = "viewer") -> str:
    """Membuat JWT access token berisi user_id, email, role, dan jti (untuk pencabutan saat logout)."""
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "iat": int(now.timestamp()),
        "sub": str(user_id),
        "email": email,
        "role": role,
        "jti": uuid.uuid4().hex,
        "exp": expire,
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """
    Mendecode dan memverifikasi JWT token.
    Melempar JWTError jika token tidak valid atau sudah expired.
    """
    return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
