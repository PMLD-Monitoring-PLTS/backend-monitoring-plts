from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.timezone import WIB, to_wib
from app.models.telemetry import Telemetry
from app.models.users import User
from app.schemas.system import SystemStatusData, SystemStatusResponse

router = APIRouter(
    prefix="/api/v1/system",
    tags=["System"],
)

# Batas toleransi keterlambatan pengiriman data sebelum device dianggap offline
DEVICE_ONLINE_TIMEOUT = timedelta(minutes=3)


def is_device_online(last_seen: datetime | None, now: datetime | None = None) -> bool:
    """Mengembalikan True jika `last_seen` masih dalam rentang `DEVICE_ONLINE_TIMEOUT`."""
    if last_seen is None:
        return False
    current_time = now if now is not None else datetime.now(WIB)
    return (current_time - to_wib(last_seen)) <= DEVICE_ONLINE_TIMEOUT


@router.get(
    "/status",
    response_model=SystemStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Health-check Sistem & Device",
)
def get_system_status(
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Mengecek status koneksi device ESP8266/simulator dan versi API."""
    latest_timestamp = (
        db.query(Telemetry.timestamp)
        .order_by(Telemetry.timestamp.desc())
        .limit(1)
        .scalar()
    )

    last_seen_wib = to_wib(latest_timestamp) if latest_timestamp is not None else None
    now = datetime.now(WIB)

    return SystemStatusResponse(
        status="success",
        data=SystemStatusData(
            device_online=is_device_online(last_seen_wib, now),
            ingest_last_seen=last_seen_wib,
            api_version=request.app.version,
            server_now=now,
        ),
    )
