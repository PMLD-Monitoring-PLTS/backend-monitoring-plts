from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy.orm import Session

from app.models.alert_logs import AlertLog
from app.models.telemetry import Telemetry
from app.models.thresholds import Thresholds

# Nilai default threshold. "low" = semakin rendah semakin buruk, "high" = semakin tinggi semakin buruk.
DEFAULT_THRESHOLDS: dict[tuple[str, str], float] = {
    ("baterai.voltage_low", "warning"): 12.0,
    ("baterai.voltage_low", "critical"): 11.5,
    ("baterai.discharge_current", "warning"): -1500.0,
    ("baterai.discharge_current", "critical"): -3000.0,
    # Batas atas pengisian 12 V: LiFePO4 maks 14,6 V; lead-acid mulai gassing di atas ~14,8 V
    ("baterai.voltage_high", "warning"): 14.6,
    ("baterai.voltage_high", "critical"): 15.0,
    # Beban di rail 5 V; port USB umumnya dibatasi 2–3 A
    ("beban.current_high", "warning"): 2000.0,
    ("beban.current_high", "critical"): 3000.0,
}

Direction = Literal["low", "high"]
Level = Literal["warning", "critical"]

# Pita pemulihan: episode baru ditutup setelah nilai kembali melewati batas sejauh ini,
# supaya nilai yang berayun di sekitar batas tidak membuka-tutup alert tiap menit.
HYSTERESIS = {"V": 0.1, "mA": 100.0}

DEVICE_OFFLINE_METRIC = "device.offline"
DEVICE_OFFLINE_AFTER = timedelta(minutes=3)


@dataclass(frozen=True)
class Rule:
    metric: str  # nama metrik di alert_logs
    threshold_key: str  # kunci di tabel thresholds
    source: str  # kunci nilai pembacaan
    direction: Direction
    unit: str
    label: str


RULES = [
    Rule("baterai.voltage", "baterai.voltage_low", "baterai.voltage", "low", "V", "Tegangan baterai rendah"),
    Rule("baterai.voltage_high", "baterai.voltage_high", "baterai.voltage", "high", "V", "Tegangan baterai terlalu tinggi"),
    Rule("baterai.discharge_current", "baterai.discharge_current", "baterai.current", "low", "mA", "Arus discharge baterai"),
    Rule("beban.current", "beban.current_high", "beban.current", "high", "mA", "Arus beban"),
]


@dataclass(frozen=True)
class Cause:
    metric: str
    level: Level
    value: float
    threshold: float


def get_thresholds_map(db: Session) -> dict[tuple[str, str], float]:
    """Threshold dari database dengan fallback ke nilai default bila baris belum ada."""
    thresholds = dict(DEFAULT_THRESHOLDS)
    for row in db.query(Thresholds).all():
        thresholds[(row.metric, row.level)] = row.threshold_value
    return thresholds


def _breaches(value: float, limit: float, direction: Direction) -> bool:
    return value <= limit if direction == "low" else value >= limit


def classify(value: float, rule: Rule, t: dict[tuple[str, str], float]) -> tuple[Level, float] | None:
    crit = t[(rule.threshold_key, "critical")]
    warn = t[(rule.threshold_key, "warning")]
    if _breaches(value, crit, rule.direction):
        return "critical", crit
    if _breaches(value, warn, rule.direction):
        return "warning", warn
    return None


def evaluate_causes(readings: dict[str, float | None], t: dict[tuple[str, str], float]) -> list[Cause]:
    causes = []
    for rule in RULES:
        value = readings.get(rule.source)
        if value is None:
            continue
        hit = classify(value, rule, t)
        if hit:
            causes.append(Cause(rule.metric, hit[0], value, hit[1]))
    return causes


def evaluate_system_status(
    voltage_baterai: float | None,
    current_baterai: float | None,
    thresholds: dict[tuple[str, str], float] | None = None,
    current_beban: float | None = None,
) -> str:
    """critical bila ada metrik melewati batas kritis, warning bila melewati batas peringatan."""
    t = thresholds if thresholds is not None else DEFAULT_THRESHOLDS
    causes = evaluate_causes(
        {"baterai.voltage": voltage_baterai, "baterai.current": current_baterai, "beban.current": current_beban}, t
    )
    if any(c.level == "critical" for c in causes):
        return "critical"
    if causes:
        return "warning"
    return "normal"


def readings_from_record(record: Telemetry) -> dict[str, float | None]:
    return {
        "baterai.voltage": record.load_voltage_baterai,
        "baterai.current": record.current_baterai,
        "beban.current": record.current_beban,
    }


def _message(rule: Rule, level: Level, value: float, limit: float) -> str:
    sign = "<=" if rule.direction == "low" else ">="
    kind = "kritis" if level == "critical" else "melewati batas peringatan"
    return f"{rule.label} {kind} ({value} {rule.unit} {sign} {limit} {rule.unit})"


def open_alerts(db: Session) -> dict[str, AlertLog]:
    rows = db.query(AlertLog).filter(AlertLog.resolved_at.is_(None)).all()
    return {row.metric: row for row in rows}


def process_alerts(db: Session, timestamp: datetime, readings: dict[str, float | None]) -> list[AlertLog]:
    """
    Memperbarui episode alert untuk satu pembacaan dan mengembalikan alert BARU saja.
    - Kondisi sama dengan episode terbuka: hanya last_seen_at yang diperbarui.
    - Naik dari warning ke critical: episode warning ditutup, episode critical dibuka.
    - Pulih: episode ditutup setelah nilai keluar dari pita histeresis.
    Data yang masuk berarti perangkat online, jadi episode device.offline ikut ditutup.
    """
    t = get_thresholds_map(db)
    current = open_alerts(db)
    created: list[AlertLog] = []

    offline = current.get(DEVICE_OFFLINE_METRIC)
    if offline:
        offline.resolved_at = timestamp

    for rule in RULES:
        value = readings.get(rule.source)
        if value is None:
            continue
        hit = classify(value, rule, t)
        episode = current.get(rule.metric)

        if episode:
            pad = HYSTERESIS[rule.unit]
            band = episode.threshold_value + pad if rule.direction == "low" else episode.threshold_value - pad
            still_inside = _breaches(value, band, rule.direction)
            escalates = hit is not None and hit[0] == "critical" and episode.level == "warning"
            if still_inside and not escalates:
                episode.last_seen_at = timestamp
                continue
            episode.resolved_at = timestamp

        if hit:
            level, limit = hit
            alert = AlertLog(
                timestamp=timestamp,
                last_seen_at=timestamp,
                level=level,
                metric=rule.metric,
                value=value,
                threshold_value=limit,
                message=_message(rule, level, value, limit),
            )
            db.add(alert)
            created.append(alert)
    return created


def check_device_offline(db: Session, now: datetime) -> AlertLog | None:
    """Membuka episode device.offline bila tidak ada data lebih dari DEVICE_OFFLINE_AFTER."""
    last = db.query(Telemetry.timestamp).order_by(Telemetry.timestamp.desc()).limit(1).scalar()
    if last is None or now - last <= DEVICE_OFFLINE_AFTER:
        return None
    if DEVICE_OFFLINE_METRIC in open_alerts(db):
        return None
    minutes = round((now - last).total_seconds() / 60, 1)
    alert = AlertLog(
        timestamp=now,
        last_seen_at=now,
        level="critical",
        metric=DEVICE_OFFLINE_METRIC,
        value=minutes,
        threshold_value=DEVICE_OFFLINE_AFTER.total_seconds() / 60,
        message=f"Perangkat tidak mengirim data selama {minutes} menit",
    )
    db.add(alert)
    db.commit()
    return alert
