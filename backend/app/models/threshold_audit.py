from sqlalchemy import BigInteger, Column, DateTime, Float, ForeignKey, Identity, String, func

from app.core.database import Base


class ThresholdAudit(Base):
    """Jejak perubahan ambang batas: siapa, kapan, nilai lama dan baru."""

    __tablename__ = "threshold_audit"

    id = Column(BigInteger, Identity(), primary_key=True)
    changed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=True)
    metric = Column(String(100), nullable=False)
    level = Column(String(50), nullable=False)
    old_value = Column(Float, nullable=True)
    new_value = Column(Float, nullable=False)
