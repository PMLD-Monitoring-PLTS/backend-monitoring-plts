import os

# Lokasi dan desain panel. Data asli tidak tersedia, jadi ini ASUMSI desain yang dicantumkan di laporan:
# panel 20 Wp menghadap utara (lokasi di selatan khatulistiwa), kemiringan 12° supaya hujan membersihkan debu.
SITE_LAT = float(os.getenv("SITE_LAT", "-7.80"))
SITE_LON = float(os.getenv("SITE_LON", "110.36"))
PANEL_WP = float(os.getenv("PANEL_WP", "20"))
PANEL_TILT = float(os.getenv("PANEL_TILT", "12"))
PANEL_AZIMUTH = float(os.getenv("PANEL_AZIMUTH", "180"))  # konvensi Open-Meteo: 0 selatan, ±180 utara
# Rugi suhu, debu, kabel, dan controller PWM digabung jadi satu faktor
PANEL_PR = float(os.getenv("PANEL_PR", "0.75"))

# Aki VRLA 12 V 7,2 Ah (umum di proyek kecil) = ±86 Wh
BATTERY_WH = float(os.getenv("BATTERY_WH", "86"))
