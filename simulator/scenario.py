"""
Skenario simulasi. NORMAL mengikuti fisika sistem; skenario lain menggeser satu faktor
supaya alert bisa diuji tanpa menunggu kejadian nyata.
"""

SCENARIOS = {
    # Kondisi biasa
    "NORMAL": {"start_soc": 0.7, "load_scale": 1.0, "panel_scale": 1.0},
    # Aki hampir habis: tegangan turun di bawah batas peringatan/kritis
    "LOW_BATTERY": {"start_soc": 0.08, "load_scale": 1.5, "panel_scale": 0.3},
    # Beban besar: arus beban dan arus discharge aki melewati batas
    "HIGH_LOAD": {"start_soc": 0.7, "load_scale": 1.0, "panel_scale": 1.0, "extra_load_w": 18.0},
    # Panel kotor / tertutup bayangan: hanya 20 % daya
    "LOW_PANEL_OUTPUT": {"start_soc": 0.6, "load_scale": 1.0, "panel_scale": 0.2},
}


def get_scenario(name):
    if name not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {name}")

    return SCENARIOS[name]
