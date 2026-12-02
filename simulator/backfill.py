"""
Isi riwayat N hari terakhir dengan data simulasi berbasis cuaca historis Yogyakarta, supaya grafik
harian/mingguan langsung terisi untuk demo. Jalankan sekali:

    docker compose run --rm simulator python backfill.py 7

Titik yang sudah ada di database (timestamp sama) dilewati oleh backend dan dihitung sebagai gagal.
"""
import sys
from datetime import datetime, timedelta

from generate import WIB, payload, save_soc
from main import API_URL, DEVICE_API_KEY, send_telemetry_http
from flicker import CloudFlicker
from plant import Plant
from weather import HistoricalWeather

STEP = timedelta(minutes=5)


def main(days: int) -> None:
    weather = HistoricalWeather(days)
    now = datetime.now(WIB).replace(second=0, microsecond=0)
    start = (now - timedelta(days=days)).replace(hour=0, minute=0)
    plant = Plant(start_soc=0.6)
    flicker = CloudFlicker()
    ok = failed = 0
    when = start
    while when < now - STEP:
        gti, cloud = weather.at(when)
        reading = plant.step(when, gti * flicker.factor(cloud, STEP.total_seconds() / 60), STEP.total_seconds() / 3600)
        code, body = send_telemetry_http(API_URL, DEVICE_API_KEY, payload(when, reading))
        if code == 200:
            ok += 1
        else:
            failed += 1
            if code is None:
                sys.exit(f"Backend tidak terjangkau: {body}")
        when += STEP
        if (ok + failed) % 288 == 0:
            print(f"  {when.date()} selesai ({ok} terkirim, {failed} gagal)")
    save_soc(plant.soc)
    print(f"Backfill {days} hari selesai: {ok} terkirim, {failed} gagal, SoC akhir {plant.soc:.0%}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 7)
