"""
Radiasi matahari pada bidang panel dari Open-Meteo (gratis, tanpa API key).
Bila internet tidak tersedia, dipakai model langit cerah dengan awan acak supaya simulator tetap jalan.
"""
import json
import random
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import config
from solar import clear_sky_irradiance, sun_elevation

API = "https://api.open-meteo.com/v1/forecast"
CACHE_SECONDS = 600


def _url(params: dict) -> str:
    base = {
        "latitude": config.SITE_LAT,
        "longitude": config.SITE_LON,
        "tilt": config.PANEL_TILT,
        "azimuth": config.PANEL_AZIMUTH,
        "timezone": "UTC",
    }
    return f"{API}?{urllib.parse.urlencode({**base, **params})}"


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as res:
        return json.loads(res.read().decode("utf-8"))


class LiveWeather:
    """Nilai radiasi miring (GTI, W/m²) untuk saat ini; di-cache 10 menit seperti resolusi data 15 menit."""

    def __init__(self):
        self._cached: tuple[float, float] | None = None  # (waktu ambil, gti)
        self._cloud = 0.3  # random walk untuk fallback

    def gti(self, now: datetime) -> tuple[float, str]:
        if self._cached and time.time() - self._cached[0] < CACHE_SECONDS:
            return self._cached[1], "open-meteo"
        try:
            data = _get(_url({"current": "global_tilted_irradiance"}))
            value = float(data["current"]["global_tilted_irradiance"] or 0.0)
            self._cached = (time.time(), value)
            return value, "open-meteo"
        except Exception:
            return self._fallback(now), "clear-sky"

    def _fallback(self, now: datetime) -> float:
        self._cloud = min(0.95, max(0.0, self._cloud + random.uniform(-0.08, 0.08)))
        clear = clear_sky_irradiance(sun_elevation(now, config.SITE_LAT, config.SITE_LON))
        return clear * (1 - 0.75 * self._cloud)


class HistoricalWeather:
    """GTI per jam untuk beberapa hari terakhir (backfill), diinterpolasi linear per menit."""

    def __init__(self, days: int):
        data = _get(_url({"hourly": "global_tilted_irradiance", "past_days": days, "forecast_days": 1}))
        hourly = data["hourly"]
        self.points = [
            (datetime.fromisoformat(t).replace(tzinfo=timezone.utc), float(v or 0.0))
            for t, v in zip(hourly["time"], hourly["global_tilted_irradiance"])
        ]

    def gti(self, when: datetime) -> float:
        # Open-Meteo memberi rata-rata jam sebelumnya pada label jam; geser setengah jam ke tengah interval.
        target = when + timedelta(minutes=30)
        for (t0, v0), (t1, v1) in zip(self.points, self.points[1:]):
            if t0 <= target <= t1:
                f = (target - t0) / (t1 - t0)
                return v0 + (v1 - v0) * f
        return 0.0
