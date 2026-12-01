from sqlalchemy import Column, DateTime, String

from app.core.database import Base


class RevokedToken(Base):
    """Token JWT yang dicabut (logout / ganti password) sampai waktu exp-nya lewat."""

    __tablename__ = "revoked_tokens"

    jti = Column(String(64), primary_key=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
