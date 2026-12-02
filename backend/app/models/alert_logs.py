from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Column,
    DateTime,
    Float,
    Identity,
    String,
    func,
)

from app.core.database import Base


class AlertLog(Base):
    __tablename__ = "alert_logs"

    id = Column(BigInteger, Identity(), primary_key=True)

    timestamp = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    level = Column(String(50), nullable=False)
    metric = Column(String(100), nullable=False)
    value = Column(Float, nullable=False)
    threshold_value = Column(Float, nullable=False)
    message = Column(String(255), nullable=False)

    # Satu baris = satu episode: dibuka saat batas terlampaui, ditutup (resolved_at) saat pulih.
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_by = Column(BigInteger, ForeignKey("users.id"), nullable=True)
    # Ack dari Telegram tidak punya akun dashboard: simpan nama Telegram penekan tombol
    acknowledged_name = Column(String(100), nullable=True)
    acknowledged_via = Column(String(20), nullable=True)  # "web" | "telegram"
