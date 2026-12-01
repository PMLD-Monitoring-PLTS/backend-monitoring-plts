"""
Beban 5 V stokastik "bottom-up": tiap alat punya peluang menyala dan durasi acak per hari
(gaya model RAMP/Lombardi 2019), tapi tetap mengikuti siklus harian.
Jadwal satu hari ditentukan oleh tanggal, jadi backfill dan simulator live menghasilkan pola yang sama.
"""
import math
import random
from dataclasses import dataclass
from datetime import datetime

import config
from solar import sun_elevation

LAMP_W = 3.0  # LED 5 V
PHONE_CC_W = 5.0  # 5 V × 1 A saat arus konstan
FAN_W = 1.5
ESP_W = 0.6


@dataclass(frozen=True)
class DayPlan:
    lamp_on_elev: float  # lampu (photocell) menyala saat elevasi matahari di bawah nilai ini
    phone: tuple[float, float, float] | None  # (mulai jam, durasi arus konstan menit, durasi taper menit)
    noon_topup: tuple[float, float] | None  # isi daya singkat siang: (mulai jam, durasi menit)
    fan: list[tuple[float, float]]  # jeda kipas menyala (jam mulai, jam selesai)


def plan_for(day: str) -> DayPlan:
    rng = random.Random(f"solarpulse-{day}")
    phone = None
    if rng.random() < 0.85:
        start = min(22.0, max(17.5, rng.gauss(19.25, 0.5)))
        phone = (start, rng.uniform(45, 80), rng.uniform(30, 50))
    noon = (rng.uniform(12.0, 13.5), rng.uniform(20, 40)) if rng.random() < 0.3 else None
    fan: list[tuple[float, float]] = []
    if rng.random() < 0.7:
        t = rng.uniform(10.0, 11.5)
        end = rng.uniform(14.0, 15.5)
        while t < end:
            on = rng.uniform(0.3, 1.0)
            fan.append((t, min(end, t + on)))
            t += on + rng.uniform(0.1, 0.5)
    return DayPlan(lamp_on_elev=rng.uniform(-4.0, 1.0), phone=phone, noon_topup=noon, fan=fan)


class Load:
    def __init__(self, scale: float = 1.0, extra_w: float = 0.0, rng: random.Random | None = None):
        self.scale = scale
        self.extra_w = extra_w
        self.rng = rng or random.Random()
        self._plans: dict[str, DayPlan] = {}

    def _plan(self, when: datetime) -> DayPlan:
        key = when.date().isoformat()
        if key not in self._plans:
            self._plans = {key: plan_for(key)}
        return self._plans[key]

    def watts(self, when: datetime) -> float:
        """Daya beban (W) pada satu saat. Lampu, HP, kipas mengikuti jadwal hari itu; ESP sesekali kirim WiFi."""
        plan = self._plan(when)
        h = when.hour + when.minute / 60 + when.second / 3600
        p = ESP_W + (0.25 if self.rng.random() < 0.15 else 0.0)

        if sun_elevation(when, config.SITE_LAT, config.SITE_LON) < plan.lamp_on_elev:
            p += LAMP_W

        if plan.phone:
            start, cc_min, taper_min = plan.phone
            m = (h - start) * 60
            if 0 <= m < cc_min:
                p += PHONE_CC_W
            elif cc_min <= m < cc_min + taper_min:
                # Tahap tegangan konstan: arus turun eksponensial sampai hampir nol
                p += PHONE_CC_W * math.exp(-3 * (m - cc_min) / taper_min)

        if plan.noon_topup:
            start, dur = plan.noon_topup
            if 0 <= (h - start) * 60 < dur:
                p += PHONE_CC_W * 0.8

        if any(a <= h < b for a, b in plan.fan):
            p += FAN_W * (1 + self.rng.gauss(0, 0.03))

        return p * self.scale + self.extra_w
