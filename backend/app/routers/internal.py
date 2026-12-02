import hmac
import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.alert_deliveries import AlertDeliveries
from app.models.alert_logs import AlertLog
from app.models.telegram_users import TelegramUser
from pydantic import BaseModel, Field

from app.routers.alerts import _alert_items, _parse_alert_id
from app.schemas.alerts import AlertResponse
from app.schemas.internal import (
    DeliveryReport,
    OkResponse,
    SubscriberItem,
    SubscribersResponse,
    SubscriberUpsert,
    UndeliveredResponse,
)

# Endpoint server-to-server untuk Telegram bot (service terpisah yang memakai polling).
SERVICE_API_KEY = os.getenv("SERVICE_API_KEY", "")


def require_service_key(x_service_key: str = Header(..., alias="X-Service-Key")) -> None:
    if not SERVICE_API_KEY or not hmac.compare_digest(x_service_key, SERVICE_API_KEY):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Akses ditolak. Kredensial tidak valid.")


router = APIRouter(prefix="/api/v1/internal", tags=["Telegram Bot (internal)"], dependencies=[Depends(require_service_key)])


@router.put("/telegram/subscribers/{chat_id}", response_model=OkResponse, summary="Daftarkan chat penerima alert")
def upsert_subscriber(chat_id: int, body: SubscriberUpsert, db: Session = Depends(get_db)):
    row = db.query(TelegramUser).filter(TelegramUser.chat_id == chat_id).first()
    if row:
        row.is_active = True
        row.username = body.username
    else:
        db.add(TelegramUser(chat_id=chat_id, username=body.username, is_active=True))
    db.commit()
    return OkResponse()


@router.delete("/telegram/subscribers/{chat_id}", response_model=OkResponse, summary="Berhenti menerima alert")
def remove_subscriber(chat_id: int, db: Session = Depends(get_db)):
    row = db.query(TelegramUser).filter(TelegramUser.chat_id == chat_id).first()
    if row:
        row.is_active = False
        db.commit()
    return OkResponse()


@router.get("/telegram/subscribers", response_model=SubscribersResponse, summary="Chat aktif penerima alert")
def list_subscribers(db: Session = Depends(get_db)):
    rows = db.query(TelegramUser).filter(TelegramUser.is_active.is_(True)).order_by(TelegramUser.id).all()
    return SubscribersResponse(data=[SubscriberItem(chat_id=r.chat_id, username=r.username) for r in rows])


@router.get("/alerts/undelivered", response_model=UndeliveredResponse, summary="Alert yang belum pernah dikirim bot")
def undelivered_alerts(
    since_minutes: int = Query(60, ge=1, le=1440, description="Abaikan alert yang lebih lama dari ini"),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Alert baru (episode) tanpa catatan pengiriman sama sekali, terlama dulu supaya urutan pesan benar."""
    since = datetime.now(timezone.utc) - timedelta(minutes=since_minutes)
    attempted = db.query(AlertDeliveries.alert_log_id)
    rows = (
        db.query(AlertLog)
        .filter(AlertLog.timestamp >= since, AlertLog.id.notin_(attempted))
        .order_by(AlertLog.id.asc())
        .limit(limit)
        .all()
    )
    return UndeliveredResponse(data=_alert_items(db, rows))


@router.post("/alerts/deliveries", response_model=OkResponse, status_code=status.HTTP_201_CREATED, summary="Catat hasil kirim")
def report_delivery(body: DeliveryReport, db: Session = Depends(get_db)):
    alert = db.get(AlertLog, _parse_alert_id(body.alert_id))
    user = db.query(TelegramUser).filter(TelegramUser.chat_id == body.chat_id).first()
    if alert is None or user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert atau chat tidak ditemukan.")
    now = datetime.now(timezone.utc)
    db.add(
        AlertDeliveries(
            alert_log_id=alert.id,
            telegram_user_id=user.id,
            status=body.status,
            error_message=body.error_message,
            attempted_at=now,
            delivered_at=now if body.status == "delivered" else None,
        )
    )
    db.commit()
    return OkResponse()


class TelegramAck(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Nama Telegram yang menekan tombol")


@router.post("/alerts/{alert_id}/ack", response_model=AlertResponse, summary="Tandai dilihat dari Telegram")
def telegram_ack(alert_id: str, body: TelegramAck, db: Session = Depends(get_db)):
    """Dipanggil bot saat tombol "Tandai dilihat" ditekan. Ack pertama yang dicatat; berikutnya diabaikan."""
    row = db.get(AlertLog, _parse_alert_id(alert_id))
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert tidak ditemukan.")
    if row.acknowledged_at is None:
        row.acknowledged_at = datetime.now(timezone.utc)
        row.acknowledged_name = body.name.strip()[:100]
        row.acknowledged_via = "telegram"
        db.commit()
    return AlertResponse(data=_alert_items(db, [row])[0])
