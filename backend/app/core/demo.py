"""
Mode demo untuk pameran: admin bisa memaksa cuaca dan memicu gangguan dari dashboard.
Simulator membaca state ini (GET /api/v1/demo/device) dan mengubah pembacaannya, jadi alert tetap
lewat jalur asli: telemetry → evaluasi batas → alert_logs → bot Telegram.

shortcut: state di memori proses (uvicorn 1 worker) dan hilang saat backend restart; pindah ke tabel bila worker > 1.
"""
import math
import threading
from datetime import datetime, timedelta, timezone

from app.core.timezone import WIB

# Paksaan cuaca → kondisi yang ditampilkan dan faktor radiasi terhadap langit cerah
WEATHER_PRESETS = {
    "clear": {"condition": "clear", "weather_code": 0, "cloud_cover": 5.0, "precipitation": 0.0, "factor": 0.95},
    "cloudy": {"condition": "overcast", "weather_code": 3, "cloud_cover": 90.0, "precipitation": 0.0, "factor": 0.3},
    "rain": {"condition": "rain", "weather_code": 63, "cloud_cover": 100.0, "precipitation": 1.2, "factor": 0.12},
}
FAULTS = ("battery_low", "overload")

_lock = threading.Lock()
_state: dict = {"weather": None, "fault": None, "fault_until": None, "version": 0}


def snapshot(now: datetime | None = None) -> dict:
    now = now or datetime.now(WIB)
    with _lock:
        s = dict(_state)
    if s["fault_until"] and s["fault_until"] <= now:
        s["fault"], s["fault_until"] = None, None
    return s


def set_weather(preset: str | None) -> dict:
    with _lock:
        _state["weather"] = preset
        _state["version"] += 1
    return snapshot()


def set_fault(kind: str | None, minutes: int = 0) -> dict:
    with _lock:
        _state["fault"] = kind
        _state["fault_until"] = datetime.now(WIB) + timedelta(minutes=minutes) if kind else None
        _state["version"] += 1
    return snapshot()


def reset() -> None:
    with _lock:
        _state.update(weather=None, fault=None, fault_until=None, version=_state["version"] + 1)


def _sun_elevation(when: datetime, lat: float, lon: float) -> float:
    # Sama dengan simulator/solar.py (persamaan NOAA disederhanakan)
    t = when.astimezone(timezone.utc)
    day = t.timetuple().tm_yday
    hour = t.hour + t.minute / 60 + t.second / 3600
    g = 2 * math.pi / 365 * (day - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    ha = math.radians((hour * 60 + eqtime + 4 * lon) / 4 - 180)
    cz = math.sin(math.radians(lat)) * math.sin(decl) + math.cos(math.radians(lat)) * math.cos(decl) * math.cos(ha)
    return 90 - math.degrees(math.acos(max(-1.0, min(1.0, cz))))


def forced_gti(preset: str, when: datetime, lat: float, lon: float) -> float:
    """Radiasi (W/m²) untuk cuaca paksaan: langit cerah × faktor preset. Rumus sama dengan simulator."""
    el = _sun_elevation(when, lat, lon)
    if el <= 0:
        return 0.0
    s = math.sin(math.radians(el))
    return round(1098 * s * math.exp(-0.057 / s) * WEATHER_PRESETS[preset]["factor"], 1)
