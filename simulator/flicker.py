"""
Kedipan radiasi per menit karena awan lewat. Data cuaca per jam/15 menit terlalu halus;
indeks langit cerah dibuat naik-turun dengan proses AR(1) yang variansnya terbesar saat
langit berawan sebagian (gaya Bright dkk. 2015), dan kecil saat cerah atau mendung total.
"""
import math
import random

PHI_PER_MIN = 0.85


class CloudFlicker:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.x = 0.0

    def factor(self, cloud_cover: float, dt_minutes: float) -> float:
        c = min(1.0, max(0.0, cloud_cover / 100))
        sigma = 0.03 + 0.35 * 4 * c * (1 - c)
        phi = PHI_PER_MIN ** max(1.0, dt_minutes)
        self.x = phi * self.x + math.sqrt(1 - phi * phi) * self.rng.gauss(0, sigma)
        # Awan bisa menutup hampir semua cahaya, dan tepi awan bisa sedikit menambah (cloud enhancement)
        return min(1.3, max(0.15, 1 + self.x))
