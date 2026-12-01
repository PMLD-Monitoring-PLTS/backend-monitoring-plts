import json
import os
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


def generate_telemetry(scenario):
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

    gti, cloud, weather_source = _weather.now(now)
    reading = _plant.step(now, gti * _flicker.factor(cloud, dt_hours * 60), dt_hours)
    if scenario == "NORMAL":
        save_soc(_plant.soc)
    return payload(now, reading)
