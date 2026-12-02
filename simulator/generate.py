import json
import os
import random
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from flicker import CloudFlicker
from plant import Plant, Reading
from scenario import get_scenario
from weather import LiveWeather

DEVICE_ID = "ESP8266_PLTS_01"

# Zona waktu Indonesia Barat (WIB / UTC+7)
WIB = timezone(timedelta(hours=7))

# Kondisi aki disimpan supaya simulator yang restart (atau setelah backfill) melanjutkan, bukan mulai dari awal.
STATE_PATH = os.path.join(os.path.dirname(os.getenv("CSV_PATH", "data/plts_telemetry.csv")), "simulator_state.json")


def load_soc(default: float) -> float:
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return float(json.load(f)["soc"])
    except (OSError, ValueError, KeyError):
        return default


def save_soc(soc: float) -> None:
    try:
        os.makedirs(os.path.dirname(STATE_PATH) or ".", exist_ok=True)
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump({"soc": soc}, f)
    except OSError:
        pass


def apply_fault(r: Reading, fault: str | None) -> Reading:
    """Gangguan dari mode demo menimpa pembacaan sensor saja; kondisi aki di model tidak ikut berubah."""
    if fault == "battery_low":
        # Di bawah batas kritis default 11,5 V, aki sedang dikosongkan
        v, ma = round(11.32 + random.uniform(-0.04, 0.04), 2), round(-650 + random.uniform(-40, 40), 2)
        return replace(r, batt_v=v, batt_ma=ma, batt_w=round(v * ma / 1000, 2))
    if fault == "overload":
        # Arus beban 5 V di atas batas kritis default 3000 mA
        ma = round(3350 + random.uniform(-60, 60), 2)
        return replace(r, load_ma=ma, load_w=round(r.load_v * ma / 1000, 2) if r.load_v else 0.0)
    return r


def payload(when: datetime, r: Reading) -> dict:
    """Payload sesuai IngestRequest di API contract. Timestamp ISO 8601 WIB, contoh 2026-11-05T18:05:00+07:00."""
    return {
        "device_id": DEVICE_ID,
        "timestamp": when.astimezone(WIB).strftime("%Y-%m-%dT%H:%M:%S+07:00"),
        "metrics": {
            "panel": {"voltage": r.panel_v, "current": r.panel_ma, "power": r.panel_w},
            "beban": {"voltage": r.load_v, "current": r.load_ma, "power": r.load_w},
            "baterai": {"voltage": r.batt_v, "current": r.batt_ma, "power": r.batt_w},
        },
    }


_plant: Plant | None = None
_weather = LiveWeather()
_flicker = CloudFlicker()
_last: datetime | None = None
weather_source = "-"


def generate_telemetry(scenario, demo: dict | None = None):
    global _plant, _last, weather_source
    config = get_scenario(scenario)
    if _plant is None:
        # Skenario uji (bukan NORMAL) selalu mulai dari kondisinya sendiri.
        start = load_soc(config["start_soc"]) if scenario == "NORMAL" else config["start_soc"]
        _plant = Plant(
            start_soc=start,
            load_scale=config["load_scale"],
            panel_scale=config["panel_scale"],
            extra_load_w=config.get("extra_load_w", 0.0),
        )

    now = datetime.now(WIB)
    dt_hours = min((now - _last).total_seconds(), 600) / 3600 if _last else 1 / 60
    _last = now

    demo = demo or {}
    gti, cloud, weather_source = _weather.now(now)
    if demo.get("gti") is not None:
        gti, cloud, weather_source = demo["gti"], demo["cloud_cover"], "demo"
    reading = _plant.step(now, gti * _flicker.factor(cloud, dt_hours * 60), dt_hours)
    reading = apply_fault(reading, demo.get("fault"))
    if scenario == "NORMAL":
        save_soc(_plant.soc)
    return payload(now, reading)
