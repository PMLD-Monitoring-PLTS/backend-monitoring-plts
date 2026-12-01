"""Posisi matahari (persamaan NOAA yang disederhanakan) dan radiasi langit cerah, cukup untuk simulasi."""
import math
from datetime import datetime, timezone

RAD = math.pi / 180


def sun_elevation(when: datetime, lat: float, lon: float) -> float:
    """Sudut elevasi matahari dalam derajat (negatif = di bawah cakrawala)."""
    t = when.astimezone(timezone.utc)
    day = t.timetuple().tm_yday
    hour = t.hour + t.minute / 60 + t.second / 3600
    gamma = 2 * math.pi / 365 * (day - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
                       - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma))
    decl = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma) - 0.006758 * math.cos(2 * gamma)
            + 0.000907 * math.sin(2 * gamma) - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    true_solar_minutes = hour * 60 + eqtime + 4 * lon
    hour_angle = (true_solar_minutes / 4 - 180) * RAD
    cos_zenith = math.sin(lat * RAD) * math.sin(decl) + math.cos(lat * RAD) * math.cos(decl) * math.cos(hour_angle)
    return 90 - math.degrees(math.acos(max(-1.0, min(1.0, cos_zenith))))


def clear_sky_irradiance(elevation_deg: float) -> float:
    """
    Radiasi global (W/m²) saat langit cerah dari elevasi matahari.
    shortcut: model empiris Haurwitz-like tanpa kemiringan panel; dipakai hanya saat data cuaca tidak tersedia.
    """
    if elevation_deg <= 0:
        return 0.0
    s = math.sin(elevation_deg * RAD)
    return 1098 * s * math.exp(-0.057 / s)
