"""
Model sederhana PLTS off-grid: panel → charge controller PWM → aki 12 V → konverter 5 V → beban.
Setiap langkah menghitung energi masuk/keluar aki dari daya panel dan beban, lalu menurunkan
tegangan dan arus yang akan "dibaca" sensor INA219.
"""
import random
from dataclasses import dataclass
from datetime import datetime

import config

CONVERTER_EFF = 0.88  # buck 12 V → 5 V
CHARGE_EFF = 0.9  # efisiensi coulomb aki lead-acid
LVD_SOC = 0.05  # low-voltage disconnect: beban diputus agar aki tidak rusak
R_INTERNAL = 0.08  # ohm, aki VRLA kecil
V_ABSORB = 14.4
V_FLOAT = 13.6


def load_profile_w(when: datetime) -> float:
    """Beban 5 V: ESP8266 + sensor selalu menyala, lampu malam, isi daya HP sore, kipas kecil siang hari."""
    h = when.hour + when.minute / 60
    base = 0.6  # ESP8266 + sensor
    lamp = 3.0 if h >= 18 or h < 5.5 else 0.0
    phone = 5.0 if 19 <= h < 21 else 0.0
    fan = 1.5 if 10 <= h < 15 else 0.0
    return base + lamp + phone + fan


def ocv(soc: float) -> float:
    """Tegangan rangkaian terbuka aki lead-acid 12 V: 11,8 V (kosong) sampai 12,8 V (penuh)."""
    return 11.8 + 1.0 * soc


@dataclass
class Reading:
    panel_v: float
    panel_ma: float
    panel_w: float
    load_v: float
    load_ma: float
    load_w: float
    batt_v: float
    batt_ma: float
    batt_w: float


class Plant:
    def __init__(self, start_soc=0.7, load_scale=1.0, panel_scale=1.0, extra_load_w=0.0, noise=True):
        self.soc = start_soc
        self.load_scale = load_scale
        self.panel_scale = panel_scale
        self.extra_load_w = extra_load_w
        self.noise = noise

    def _n(self, value: float, rel: float) -> float:
        return value * (1 + random.gauss(0, rel)) if self.noise else value

    def step(self, when: datetime, gti: float, dt_hours: float) -> Reading:
        pv_available = config.PANEL_WP * gti / 1000 * config.PANEL_PR * self.panel_scale
        load_on = self.soc > LVD_SOC
        load_w = (load_profile_w(when) * self.load_scale + self.extra_load_w) if load_on else 0.0
        load_from_batt = load_w / CONVERTER_EFF

        # Aki penuh: controller memotong arus panel, panel hanya menutup kebutuhan beban.
        full = self.soc >= 0.99
        pv_used = min(pv_available, load_from_batt) if full else pv_available
        net_w = pv_used - load_from_batt  # + mengisi, − mengosongkan

        stored = net_w * (CHARGE_EFF if net_w > 0 else 1.0) * dt_hours
        self.soc = min(1.0, max(0.0, self.soc + stored / config.BATTERY_WH))

        # Tegangan terminal: OCV ± drop resistansi dalam; saat mengisi dibatasi tegangan absorb/float.
        current_a = net_w / ocv(self.soc)
        batt_v = ocv(self.soc) + current_a * R_INTERNAL
        if net_w > 0:
            batt_v = min(V_ABSORB, batt_v + 0.6 + 1.4 * max(0.0, self.soc - 0.8) / 0.2)
        if full:
            batt_v = V_FLOAT
        batt_v = self._n(batt_v, 0.002)
        batt_ma = net_w / batt_v * 1000

        # PWM: saat panel mengalirkan arus, tegangannya ditarik ke tegangan aki; tanpa arus mendekati Voc.
        if pv_used > 0.05:
            panel_v = batt_v + 0.3
        elif gti > 5:
            panel_v = 20.5  # Voc panel 12 V nominal saat arusnya dipotong (aki penuh)
        else:
            panel_v = max(0.0, gti / 5 * 18)  # fajar/senja: tegangan naik sebelum ada arus berarti
        panel_v = self._n(panel_v, 0.003)
        panel_ma = pv_used / panel_v * 1000 if panel_v > 1 else 0.0

        load_v = self._n(5.05, 0.004) if load_on else 0.0
        load_ma = load_w / load_v * 1000 if load_on else 0.0

        def r(x):
            return round(x, 2)

        panel_ma = self._n(panel_ma, 0.01)
        load_ma = self._n(load_ma, 0.01)
        return Reading(
            panel_v=r(panel_v),
            panel_ma=r(panel_ma),
            panel_w=r(panel_v * panel_ma / 1000),
            load_v=r(load_v),
            load_ma=r(load_ma),
            load_w=r(load_v * load_ma / 1000),
            batt_v=r(batt_v),
            batt_ma=r(batt_ma),
            batt_w=r(batt_v * batt_ma / 1000),
        )
