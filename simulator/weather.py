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
    """GTI (W/m²) dan tutupan awan (%) saat ini; di-cache 10 menit seperti resolusi data 15 menit."""

    def __init__(self):
        self._cached: tuple[float, float, float] | None = None  # (waktu ambil, gti, awan)
        self._cloud = 0.3  # random walk untuk fallback

    def now(self, now: datetime) -> tuple[float, float, str]:
        if self._cached and time.time() - self._cached[0] < CACHE_SECONDS:
            return self._cached[1], self._cached[2], "open-meteo"
        try:
            cur = _get(_url({"current": "global_tilted_irradiance,cloud_cover"}))["current"]
            gti, cloud = float(cur["global_tilted_irradiance"] or 0.0), float(cur["cloud_cover"] or 0.0)
            self._cached = (time.time(), gti, cloud)
            return gti, cloud, "open-meteo"
        except Exception:
            return self._fallback(now), self._cloud * 100, "clear-sky"

    def _fallback(self, now: datetime) -> float:
        self._cloud = min(0.95, max(0.0, self._cloud + random.uniform(-0.08, 0.08)))
        clear = clear_sky_irradiance(sun_elevation(now, config.SITE_LAT, config.SITE_LON))
        return clear * (1 - 0.75 * self._cloud)


class HistoricalWeather:
    """GTI dan awan per jam untuk beberapa hari terakhir (backfill), diinterpolasi linear."""

    def __init__(self, days: int):
        data = _get(_url({"hourly": "global_tilted_irradiance,cloud_cover", "past_days": days, "forecast_days": 1}))
        hourly = data["hourly"]
        self.points = [
            (datetime.fromisoformat(t).replace(tzinfo=timezone.utc), float(g or 0.0), float(c or 0.0))
            for t, g, c in zip(hourly["time"], hourly["global_tilted_irradiance"], hourly["cloud_cover"])
        ]

    def at(self, when: datetime) -> tuple[float, float]:
        # Open-Meteo memberi rata-rata jam sebelumnya pada label jam; geser setengah jam ke tengah interval.
        target = when + timedelta(minutes=30)
        for (t0, g0, c0), (t1, g1, c1) in zip(self.points, self.points[1:]):
            if t0 <= target <= t1:
                f = (target - t0) / (t1 - t0)
                return g0 + (g1 - g0) * f, c0 + (c1 - c0) * f
        return 0.0, 0.0
