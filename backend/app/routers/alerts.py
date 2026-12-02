from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.core.thresholds import get_thresholds_map
from app.core.timezone import to_wib
from app.models.alert_deliveries import AlertDeliveries
from app.models.alert_logs import AlertLog
from app.models.threshold_audit import ThresholdAudit
from app.models.thresholds import Thresholds
from app.models.users import User
from app.schemas.alerts import (
    AlertItem,
    AlertResponse,
    AlertsLogData,
    AlertsLogResponse,
    BateraiThresholdConfig,
    BebanThresholdConfig,
    ThresholdAuditItem,
    ThresholdAuditResponse,
    ThresholdLevel,
    ThresholdsConfig,
    ThresholdsResponse,
)

router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["Alerting & Thresholds"],
)

# (kunci threshold, arah) — "low": critical < warning, "high": critical > warning
THRESHOLD_KEYS = [
    ("baterai.voltage_low", "low"),
    ("baterai.discharge_current", "low"),
    ("baterai.voltage_high", "high"),
    ("beban.current_high", "high"),
]


def _config_version(db: Session) -> str:
    """Versi = waktu perubahan terakhir; dipakai untuk mendeteksi update bersamaan (409)."""
    latest = db.query(func.max(Thresholds.updated_at)).scalar()
    return latest.isoformat() if latest else "0"


def _mapping_to_config(mapping: dict[tuple[str, str], float], version: str) -> ThresholdsConfig:
    """Mengubah mapping (metric, level) -> value menjadi objek JSON terstruktur."""

    def level(key: str) -> ThresholdLevel:
        return ThresholdLevel(warning=mapping[(key, "warning")], critical=mapping[(key, "critical")])

    return ThresholdsConfig(
        baterai=BateraiThresholdConfig(
            voltage_low=level("baterai.voltage_low"),
            discharge_current=level("baterai.discharge_current"),
            voltage_high=level("baterai.voltage_high"),
        ),
        beban=BebanThresholdConfig(current_high=level("beban.current_high")),
        version=version,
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
    return ThresholdsResponse(status="success", data=_mapping_to_config(get_thresholds_map(db), _config_version(db)))


@router.put(
    "/config",
    response_model=ThresholdsResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Ambang Batas Alert (admin)",
)
def update_alerts_config(
    payload: ThresholdsConfig,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """
    Mengubah batas peringatan alert. `baterai.voltage_high` dan `beban` boleh dihilangkan (nilai lama dipakai).
    Kirim `version` dari GET supaya perubahan orang lain tidak tertimpa diam-diam.
    """
    if payload.version is not None and payload.version != _config_version(db):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ambang batas sudah diubah orang lain. Muat ulang lalu coba lagi.",
        )

    current = get_thresholds_map(db)
    given = {
        "baterai.voltage_low": payload.baterai.voltage_low,
        "baterai.discharge_current": payload.baterai.discharge_current,
        "baterai.voltage_high": payload.baterai.voltage_high,
        "beban.current_high": payload.beban.current_high if payload.beban else None,
    }

    # Validasi logika: kondisi critical harus lebih buruk dari warning sesuai arahnya
    for key, direction in THRESHOLD_KEYS:
        lvl = given[key]
        if lvl is None:
            continue
        if direction == "low" and lvl.critical >= lvl.warning:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Untuk {key.split('.')[1]}, nilai critical harus lebih kecil dari warning.",
            )
        if direction == "high" and lvl.critical <= lvl.warning:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Untuk {key.split('.')[1]}, nilai critical harus lebih besar dari warning.",
            )

    low_v, high_v = given["baterai.voltage_low"], given["baterai.voltage_high"]
    high_warning = high_v.warning if high_v else current[("baterai.voltage_high", "warning")]
    if low_v.warning >= high_warning:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Batas tegangan rendah harus di bawah batas tegangan tinggi.",
        )

    now = datetime.now(timezone.utc)
    for key, _direction in THRESHOLD_KEYS:
        lvl = given[key]
        if lvl is None:
            continue
        for level_name, value in (("warning", lvl.warning), ("critical", lvl.critical)):
            old = current.get((key, level_name))
            row = db.query(Thresholds).filter(Thresholds.metric == key, Thresholds.level == level_name).first()
            if row and row.threshold_value == value:
                continue
            if row:
                row.threshold_value = value
                row.updated_at = now
            else:
                db.add(Thresholds(metric=key, level=level_name, threshold_value=value, updated_at=now))
            db.add(ThresholdAudit(user_id=admin.id, metric=key, level=level_name, old_value=old, new_value=value))

    db.commit()
    return ThresholdsResponse(status="success", data=_mapping_to_config(get_thresholds_map(db), _config_version(db)))


@router.get("/config/audit", response_model=ThresholdAuditResponse, summary="Riwayat perubahan ambang batas")
def get_config_audit(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    rows = (
        db.query(ThresholdAudit, User.email)
        .outerjoin(User, User.id == ThresholdAudit.user_id)
        .order_by(ThresholdAudit.changed_at.desc(), ThresholdAudit.id.desc())
        .limit(limit)
        .all()
    )
    return ThresholdAuditResponse(
        data=[
            ThresholdAuditItem(
                changed_at=to_wib(a.changed_at),
                user_email=email,
                metric=a.metric,
                level=a.level,
                old_value=a.old_value,
                new_value=a.new_value,
            )
            for a, email in rows
        ]
    )


def _parse_alert_id(value: str) -> int:
    raw = value.removeprefix("alrt_")
    if not raw.isdigit():
        raise HTTPException(status_code=422, detail="Format id alert harus alrt_<angka>.")
    return int(raw)


def _alert_items(db: Session, rows: list[AlertLog]) -> list[AlertItem]:
    ids = [row.id for row in rows]
    delivered_ids: set[int] = set()
    ack_emails: dict[int, str] = {}
    if ids:
        # Ambil daftar alert_log_id yang sudah terkirim ke Telegram dalam satu query
        delivered_ids = {
            r[0]
            for r in db.query(AlertDeliveries.alert_log_id)
            .filter(AlertDeliveries.alert_log_id.in_(ids), AlertDeliveries.delivered_at.isnot(None))
            .distinct()
            .all()
        }
        user_ids = {row.acknowledged_by for row in rows if row.acknowledged_by}
        if user_ids:
            ack_emails = dict(db.query(User.id, User.email).filter(User.id.in_(user_ids)).all())

    return [
        AlertItem(
            id=f"alrt_{row.id:04d}",
            timestamp=to_wib(row.timestamp),
            level=row.level,
            metric=row.metric,
            value=row.value,
            threshold=row.threshold_value,
            message=row.message,
            state="resolved" if row.resolved_at else "active",
            last_seen_at=to_wib(row.last_seen_at),
            resolved_at=to_wib(row.resolved_at),
            acknowledged_at=to_wib(row.acknowledged_at),
            acknowledged_by=row.acknowledged_name or ack_emails.get(row.acknowledged_by),
            acknowledged_via=row.acknowledged_via or ("web" if row.acknowledged_by else None),
            delivered_to_telegram=row.id in delivered_ids,
        )
        for row in rows
    ]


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
    state: str | None = Query(
        default=None,
        pattern="^(active|resolved)$",
        description="Filter episode: active (belum pulih) atau resolved.",
    ),
    cursor: str | None = Query(
        default=None,
        description="Nilai `next_cursor` dari halaman sebelumnya.",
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
    """Mengambil log episode peringatan (terbaru dulu) untuk Web Dashboard dan bot."""
    resolved_from = to_wib(from_) if isinstance(from_, datetime) else None
    resolved_to = to_wib(to) if isinstance(to, datetime) else None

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
    if level is not None:
        query = query.filter(AlertLog.level == level)
    if state == "active":
        query = query.filter(AlertLog.resolved_at.is_(None))
    elif state == "resolved":
        query = query.filter(AlertLog.resolved_at.isnot(None))
    if cursor:
        # Cursor = id terakhir yang tampil; id naik seiring waktu, jadi id lebih kecil = lebih lama.
        query = query.filter(AlertLog.id < _parse_alert_id(cursor))

    rows = query.order_by(AlertLog.id.desc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = f"alrt_{rows[-1].id:04d}" if has_more and rows else None

    return AlertsLogResponse(status="success", data=AlertsLogData(alerts=_alert_items(db, rows), next_cursor=next_cursor))


@router.post("/log/{alert_id}/ack", response_model=AlertResponse, summary="Tandai alert sudah dilihat")
def acknowledge_alert(
    alert_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = db.get(AlertLog, _parse_alert_id(alert_id))
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert tidak ditemukan.")
    if row.acknowledged_at is None:
        row.acknowledged_at = datetime.now(timezone.utc)
        row.acknowledged_by = user.id
        row.acknowledged_via = "web"
        db.commit()
    return AlertResponse(data=_alert_items(db, [row])[0])
