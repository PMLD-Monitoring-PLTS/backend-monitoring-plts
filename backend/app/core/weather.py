"""
Cuaca lokasi PLTS dari Open-Meteo, di-cache 10 menit. Dipakai dashboard untuk visual langit dan
perkiraan daya panel; simulator memakai sumber dan rumus yang sama (simulator/plant.py).
"""
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime

from app.core import demo
from app.core.timezone import WIB

SITE_LAT = float(os.getenv("SITE_LAT", "-7.80"))
SITE_LON = float(os.getenv("SITE_LON", "110.36"))
PANEL_WP = float(os.getenv("PANEL_WP", "20"))
PANEL_TILT = float(os.getenv("PANEL_TILT", "12"))
PANEL_AZIMUTH = float(os.getenv("PANEL_AZIMUTH", "180"))
PANEL_PR = float(os.getenv("PANEL_PR", "0.75"))

API = "https://api.open-meteo.com/v1/forecast"
CACHE_SECONDS = 600

_lock = threading.Lock()
_cache: dict | None = None
_cached_at = 0.0


def condition(code: int) -> str:
    """Kode cuaca WMO → kategori sederhana untuk visual."""
    if code >= 95:
        return "storm"
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    if code in (51, 53, 55, 56, 57):
        return "drizzle"
    if code in (45, 48):
        return "fog"
    if code == 3:
        return "overcast"
    if code in (1, 2):
        return "partly_cloudy"
    return "clear"


def expected_power_w(gti: float) -> float:
    return round(PANEL_WP * gti / 1000 * PANEL_PR, 2)


def _fetch() -> dict:
    params = {
        "latitude": SITE_LAT,
        "longitude": SITE_LON,
        "tilt": PANEL_TILT,
        "azimuth": PANEL_AZIMUTH,
        "timezone": "Asia/Jakarta",
        "current": "temperature_2m,is_day,precipitation,cloud_cover,weather_code,global_tilted_irradiance",
        "hourly": "global_tilted_irradiance,cloud_cover,weather_code,precipitation_probability",
        "daily": "sunrise,sunset",
        "forecast_days": 1,
    }
    with urllib.request.urlopen(f"{API}?{urllib.parse.urlencode(params)}", timeout=10) as res:
        return json.loads(res.read().decode("utf-8"))


def _wib(local: str) -> str:
    # Open-Meteo memberi waktu lokal tanpa offset karena timezone=Asia/Jakarta
    return f"{local}:00+07:00" if len(local) == 16 else local


def _shape(raw: dict) -> dict:
    cur = raw["current"]
    hourly = raw["hourly"]
    forecast = []
    for t, gti, cloud, code, pop in zip(
        hourly["time"],
        hourly["global_tilted_irradiance"],
        hourly["cloud_cover"],
        hourly["weather_code"],
        hourly["precipitation_probability"],
    ):
        gti = float(gti or 0.0)
        forecast.append(
            {
                "time": _wib(t),
                "gti": gti,
                "cloud_cover": cloud,
                "condition": condition(int(code or 0)),
                "precipitation_probability": pop,
                "expected_power_w": expected_power_w(gti),
            }
        )
    is_day = bool(cur["is_day"])
    return {
        "current": {
            "time": _wib(cur["time"]),
            "is_day": is_day,
            "temperature": cur["temperature_2m"],
            "cloud_cover": cur["cloud_cover"],
            "precipitation": cur["precipitation"],
            "weather_code": cur["weather_code"],
            "condition": condition(int(cur["weather_code"] or 0)),
            "gti": float(cur["global_tilted_irradiance"] or 0.0),
            "expected_power_w": expected_power_w(float(cur["global_tilted_irradiance"] or 0.0)),
        },
        "sunrise": _wib(raw["daily"]["sunrise"][0]),
        "sunset": _wib(raw["daily"]["sunset"][0]),
        "forecast_today": forecast,
        # Nilai per jam adalah rata-rata satu jam, jadi energi = Σ daya × 1 jam
        "expected_wh_today": round(sum(f["expected_power_w"] for f in forecast), 1),
        "panel": {"wp": PANEL_WP, "tilt": PANEL_TILT, "azimuth": PANEL_AZIMUTH, "performance_ratio": PANEL_PR},
        "site": {"latitude": SITE_LAT, "longitude": SITE_LON},
    }


def get_weather(fetch=None) -> tuple[dict | None, bool]:
    """(data, stale). stale=True bila pengambilan terbaru gagal dan yang dikirim adalah cache lama."""
    data, stale = _get_real(fetch)
    return _apply_demo(data), stale


def _apply_demo(data: dict | None) -> dict | None:
    """Cuaca paksaan dari mode demo menimpa kondisi saat ini; prakiraan per jam tetap data asli."""
    preset = demo.snapshot()["weather"]
    if data is None or preset is None:
        return data
    p = demo.WEATHER_PRESETS[preset]
    gti = demo.forced_gti(preset, datetime.now(WIB), SITE_LAT, SITE_LON)
    current = {
        **data["current"],
        **{k: p[k] for k in ("condition", "weather_code", "cloud_cover", "precipitation")},
        "gti": gti,
        "expected_power_w": expected_power_w(gti),
    }
    return {**data, "current": current}


def _get_real(fetch=None) -> tuple[dict | None, bool]:
    global _cache, _cached_at
    with _lock:
        if _cache and time.time() - _cached_at < CACHE_SECONDS:
            return _cache, False
        try:
            _cache = _shape((fetch or _fetch)())
            _cached_at = time.time()
            return _cache, False
        except Exception as e:
            print(f"[Weather] Gagal mengambil cuaca: {e}")
            return _cache, True


def reset_cache() -> None:
    global _cache, _cached_at
    with _lock:
        _cache, _cached_at = None, 0.0
