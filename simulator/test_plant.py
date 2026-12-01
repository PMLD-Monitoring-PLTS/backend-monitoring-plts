"""Self-check model simulator: python -m unittest test_plant (tanpa dependensi)."""
import unittest
from datetime import datetime, timedelta, timezone

import config
from plant import LVD_SOC, Plant
from solar import clear_sky_irradiance, sun_elevation

WIB = timezone(timedelta(hours=7))


def run_day(plant: Plant, cloud: float = 0.0):
    day = datetime(2026, 12, 1, tzinfo=WIB)
    out = []
    for m in range(0, 24 * 60, 5):
        t = day + timedelta(minutes=m)
        gti = clear_sky_irradiance(sun_elevation(t, config.SITE_LAT, config.SITE_LON)) * (1 - cloud)
        out.append((t, plant.step(t, gti, 5 / 60)))
    return out


class PlantTest(unittest.TestCase):
    def test_sun_position_yogyakarta(self):
        noon = sun_elevation(datetime(2026, 12, 1, 11, 30, tzinfo=WIB), config.SITE_LAT, config.SITE_LON)
        midnight = sun_elevation(datetime(2026, 12, 1, 0, 0, tzinfo=WIB), config.SITE_LAT, config.SITE_LON)
        self.assertGreater(noon, 75)
        self.assertLess(midnight, -50)

    def test_sunny_day_is_physical(self):
        rows = run_day(Plant(start_soc=0.5, noise=False))
        by_hour = {t.hour: r for t, r in rows if t.minute == 0}
        self.assertEqual(by_hour[0].panel_w, 0.0)  # tidak ada daya panel di malam hari
        self.assertEqual(by_hour[22].panel_w, 0.0)
        self.assertGreater(by_hour[11].panel_w, 10)  # siang cerah mendekati 20 Wp × PR
        self.assertLessEqual(max(r.panel_w for _, r in rows), config.PANEL_WP)
        self.assertGreater(by_hour[11].batt_ma, 0)  # siang mengisi
        self.assertLess(by_hour[21].batt_ma, 0)  # malam mengosongkan
        for _, r in rows:
            self.assertTrue(11.0 <= r.batt_v <= 14.5, r.batt_v)
            self.assertAlmostEqual(r.load_v, 5.05, delta=0.01)

    def test_energy_balance(self):
        plant = Plant(start_soc=0.5, noise=False)
        rows = run_day(plant, cloud=0.5)
        panel_wh = sum(r.panel_w for _, r in rows) * 5 / 60
        load_wh = sum(r.load_w for _, r in rows) * 5 / 60
        self.assertTrue(20 < panel_wh < 90, panel_wh)
        self.assertTrue(60 < load_wh < 72, load_wh)  # profil: 0,6×24 + lampu 3×11,5 + HP 5×2 + kipas 1,5×5 ≈ 66 Wh

    def test_low_voltage_disconnect_turns_load_off(self):
        plant = Plant(start_soc=LVD_SOC + 0.001, noise=False)
        r = plant.step(datetime(2026, 12, 1, 22, tzinfo=WIB), 0, 1.0)
        r = plant.step(datetime(2026, 12, 1, 23, tzinfo=WIB), 0, 1.0)
        self.assertEqual(r.load_w, 0.0)

    def test_full_battery_curtails_panel(self):
        plant = Plant(start_soc=1.0, noise=False)
        r = plant.step(datetime(2026, 12, 1, 11, tzinfo=WIB), 900, 5 / 60)
        self.assertAlmostEqual(r.batt_ma, 0, delta=5)
        self.assertLess(r.panel_w, 5)  # hanya menutup beban


if __name__ == "__main__":
    unittest.main()
