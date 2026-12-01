from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.thresholds import Thresholds
from app.models.users import User
from app.schemas.alerts import (
    BateraiThresholdConfig,
    ThresholdLevel,
    ThresholdsConfig,
    ThresholdsResponse,
)

router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["Alerting & Thresholds"],
)


def _rows_to_config(rows: list[Thresholds]) -> ThresholdsConfig:
    """Helper untuk mengubah baris tabel thresholds menjadi objek JSON terstruktur."""
    mapping = {(row.metric, row.level): row.threshold_value for row in rows}
    return ThresholdsConfig(
        baterai=BateraiThresholdConfig(
            voltage_low=ThresholdLevel(
                warning=mapping.get(("baterai.voltage_low", "warning"), 12.0),
                critical=mapping.get(("baterai.voltage_low", "critical"), 11.5),
            ),
            discharge_current=ThresholdLevel(
                warning=mapping.get(("baterai.discharge_current", "warning"), -1500.0),
                critical=mapping.get(("baterai.discharge_current", "critical"), -3000.0),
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
    rows = db.query(Thresholds).all()
    return ThresholdsResponse(status="success", data=_rows_to_config(rows))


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
    rows = db.query(Thresholds).all()
    return ThresholdsResponse(status="success", data=_rows_to_config(rows))
