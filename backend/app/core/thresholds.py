from datetime import datetime

from sqlalchemy.orm import Session

from app.models.alert_logs import AlertLog
from app.models.thresholds import Thresholds

# Nilai default threshold sesuai API Contract
DEFAULT_THRESHOLDS: dict[tuple[str, str], float] = {
    ("baterai.voltage_low", "warning"): 12.0,
    ("baterai.voltage_low", "critical"): 11.5,
    ("baterai.discharge_current", "warning"): -1500.0,
    ("baterai.discharge_current", "critical"): -3000.0,
}


def get_thresholds_map(db: Session) -> dict[tuple[str, str], float]:
    """
    Membaca seluruh threshold dari database dengan fallback ke nilai default
    jika baris tertentu belum tersedia.
    """
    thresholds = dict(DEFAULT_THRESHOLDS)
    for row in db.query(Thresholds).all():
        thresholds[(row.metric, row.level)] = row.threshold_value
    return thresholds


def evaluate_system_status(
    voltage_baterai: float | None,
    current_baterai: float | None,
    thresholds: dict[tuple[str, str], float] | None = None,
) -> str:
    """
    Evaluasi status sistem berdasarkan ambang batas baterai di database:
    - critical : tegangan <= critical atau arus discharge <= critical
    - warning  : tegangan <= warning atau arus discharge <= warning
    - normal   : selain kondisi di atas
    """
    t = thresholds if thresholds is not None else DEFAULT_THRESHOLDS

    crit_v = t[("baterai.voltage_low", "critical")]
    crit_c = t[("baterai.discharge_current", "critical")]
    warn_v = t[("baterai.voltage_low", "warning")]
    warn_c = t[("baterai.discharge_current", "warning")]

    if (voltage_baterai is not None and voltage_baterai <= crit_v) or (
        current_baterai is not None and current_baterai <= crit_c
    ):
        return "critical"

    if (voltage_baterai is not None and voltage_baterai <= warn_v) or (
        current_baterai is not None and current_baterai <= warn_c
    ):
        return "warning"

    return "normal"


def build_breach_alerts(
    db: Session,
    timestamp: datetime,
    voltage_baterai: float | None,
    current_baterai: float | None,
) -> list[AlertLog]:
    """
    Mengecek pembacaan baterai terhadap threshold DB dan mengembalikan
    daftar AlertLog baru jika ada ambang batas yang terlampaui.
    """
    t = get_thresholds_map(db)
    alerts: list[AlertLog] = []

    checks = [
        (
            voltage_baterai,
            "baterai.voltage",
            t[("baterai.voltage_low", "warning")],
            t[("baterai.voltage_low", "critical")],
            "V",
            "Tegangan baterai",
        ),
        (
            current_baterai,
            "baterai.discharge_current",
            t[("baterai.discharge_current", "warning")],
            t[("baterai.discharge_current", "critical")],
            "mA",
            "Arus discharge baterai",
        ),
    ]

    for value, metric, warn_val, crit_val, unit, label in checks:
        if value is None:
            continue
        if value <= crit_val:
            alerts.append(
                AlertLog(
                    timestamp=timestamp,
                    level="critical",
                    metric=metric,
                    value=value,
                    threshold_value=crit_val,
                    message=f"{label} kritis ({value} {unit} <= {crit_val} {unit})",
                )
            )
        elif value <= warn_val:
            alerts.append(
                AlertLog(
                    timestamp=timestamp,
                    level="warning",
                    metric=metric,
                    value=value,
                    threshold_value=warn_val,
                    message=f"{label} di bawah ambang aman ({value} {unit} <= {warn_val} {unit})",
                )
            )

    return alerts
