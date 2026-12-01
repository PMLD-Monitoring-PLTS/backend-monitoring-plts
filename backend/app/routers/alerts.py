from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.thresholds import get_thresholds_map
from app.core.timezone import to_wib
from app.models.alert_deliveries import AlertDeliveries
from app.models.alert_logs import AlertLog
from app.models.thresholds import Thresholds
from app.models.users import User
from app.schemas.alerts import (
    AlertItem,
    AlertsLogData,
    AlertsLogResponse,
    BateraiThresholdConfig,
    ThresholdLevel,
    ThresholdsConfig,
    ThresholdsResponse,
)

router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["Alerting & Thresholds"],
)


def _mapping_to_config(mapping: dict[tuple[str, str], float]) -> ThresholdsConfig:
    """Mengubah mapping (metric, level) -> value menjadi objek JSON terstruktur."""
    return ThresholdsConfig(
        baterai=BateraiThresholdConfig(
            voltage_low=ThresholdLevel(
                warning=mapping[("baterai.voltage_low", "warning")],
                critical=mapping[("baterai.voltage_low", "critical")],
            ),
            discharge_current=ThresholdLevel(
                warning=mapping[("baterai.discharge_current", "warning")],
                critical=mapping[("baterai.discharge_current", "critical")],
            ),
        )
    )


@router.get(
    "/config",
    response_model=ThresholdsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Setting Ambang Batas Alert",
)
def get_alerts_config(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Melihat batas aman (warning & critical) parameter PLTS saat ini."""
    mapping = get_thresholds_map(db)
    return ThresholdsResponse(status="success", data=_mapping_to_config(mapping))


@router.put(
    "/config",
    response_model=ThresholdsResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Ambang Batas Alert",
)
def update_alerts_config(
    payload: ThresholdsConfig,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Mengubah batas peringatan alert (warning & critical) di database."""
    v = payload.baterai.voltage_low
    c = payload.baterai.discharge_current

    # Validasi logika: kondisi critical harus lebih rendah dari warning
    if v.critical >= v.warning:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Untuk voltage_low, nilai critical harus lebih kecil dari warning.",
        )
    if c.critical >= c.warning:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Untuk discharge_current, nilai critical harus lebih kecil dari warning.",
        )

    updates = [
        ("baterai.voltage_low", "warning", v.warning),
        ("baterai.voltage_low", "critical", v.critical),
        ("baterai.discharge_current", "warning", c.warning),
        ("baterai.discharge_current", "critical", c.critical),
    ]

    for metric, level, value in updates:
        row = (
            db.query(Thresholds)
            .filter(Thresholds.metric == metric, Thresholds.level == level)
            .first()
        )
        if row:
            row.threshold_value = value
        else:
            db.add(Thresholds(metric=metric, level=level, threshold_value=value))

    db.commit()
    mapping = get_thresholds_map(db)
    return ThresholdsResponse(status="success", data=_mapping_to_config(mapping))


@router.get(
    "/log",
    response_model=AlertsLogResponse,
    status_code=status.HTTP_200_OK,
    summary="Riwayat Alert yang Pernah Dicatat",
)
def get_alerts_log(
    from_: datetime | None = Query(
        default=None,
        alias="from",
        description="Batas awal rentang waktu (ISO 8601).",
    ),
    to: datetime | None = Query(
        default=None,
        description="Batas akhir rentang waktu (ISO 8601).",
    ),
    level: str | None = Query(
        default=None,
        pattern="^(warning|critical)$",
        description="Filter tingkat alert: warning atau critical.",
    ),
    limit: int = Query(
        default=50,
        ge=1,
        le=200,
        description="Batas maksimum jumlah alert yang dikembalikan.",
    ),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Mengambil log historis peringatan (warning/critical) untuk Web Dashboard."""
    resolved_from = to_wib(from_) if isinstance(from_, datetime) else None
    resolved_to = to_wib(to) if isinstance(to, datetime) else None
    resolved_level = level if isinstance(level, str) else None
    resolved_limit = limit if isinstance(limit, int) else 50

    if resolved_from and resolved_to and resolved_from >= resolved_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parameter `from` harus lebih awal dari `to`.",
        )

    query = db.query(AlertLog)
    if resolved_from is not None:
        query = query.filter(AlertLog.timestamp >= resolved_from)
    if resolved_to is not None:
        query = query.filter(AlertLog.timestamp <= resolved_to)
    if resolved_level is not None:
        query = query.filter(AlertLog.level == resolved_level)

    rows = (
        query.order_by(AlertLog.timestamp.desc(), AlertLog.id.desc())
        .limit(resolved_limit)
        .all()
    )

    # Ambil daftar alert_log_id yang sudah terkirim ke Telegram dalam satu query
    alert_ids = [row.id for row in rows]
    delivered_ids: set[int] = set()
    if alert_ids:
        delivered_rows = (
            db.query(AlertDeliveries.alert_log_id)
            .filter(
                AlertDeliveries.alert_log_id.in_(alert_ids),
                AlertDeliveries.delivered_at.isnot(None),
            )
            .distinct()
            .all()
        )
        delivered_ids = {r[0] for r in delivered_rows}

    alerts = [
        AlertItem(
            id=f"alrt_{row.id:04d}",
            timestamp=to_wib(row.timestamp),
            level=row.level,
            metric=row.metric,
            value=row.value,
            threshold=row.threshold_value,
            message=row.message,
            delivered_to_telegram=row.id in delivered_ids,
        )
        for row in rows
    ]

    return AlertsLogResponse(status="success", data=AlertsLogData(alerts=alerts))
