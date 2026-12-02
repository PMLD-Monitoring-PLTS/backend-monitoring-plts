from app.core import weather

RAW = {
    "current": {
        "time": "2026-12-01T11:00",
        "temperature_2m": 31.0,
        "is_day": 1,
        "precipitation": 0.0,
        "cloud_cover": 25,
        "weather_code": 2,
        "global_tilted_irradiance": 800.0,
    },
    "hourly": {
        "time": ["2026-12-01T10:00", "2026-12-01T11:00", "2026-12-01T12:00"],
        "global_tilted_irradiance": [600.0, 800.0, None],
        "cloud_cover": [20, 25, 90],
        "weather_code": [1, 2, 95],
        "precipitation_probability": [5, 10, 80],
    },
    "daily": {"sunrise": ["2026-12-01T05:11"], "sunset": ["2026-12-01T17:43"]},
}


def test_weather_shape_and_expected_energy():
    weather.reset_cache()
    data, stale = weather.get_weather(fetch=lambda: RAW)
    assert stale is False
    # 20 Wp × 800/1000 × 0,75 = 12 W
    assert data["current"]["expected_power_w"] == 12.0
    assert data["current"]["condition"] == "partly_cloudy"
    assert [h["condition"] for h in data["forecast_today"]] == ["partly_cloudy", "partly_cloudy", "storm"]
    assert data["expected_wh_today"] == 21.0  # 9 + 12 + 0
    assert data["sunrise"] == "2026-12-01T05:11:00+07:00"


def test_weather_falls_back_to_stale_cache():
    weather.reset_cache()
    weather.get_weather(fetch=lambda: RAW)
    weather._cached_at = 0  # paksa kedaluwarsa

    def boom():
        raise OSError("offline")

    data, stale = weather.get_weather(fetch=boom)
    assert stale is True and data is not None


def test_weather_endpoint(client, auth_headers, monkeypatch):
    weather.reset_cache()
    monkeypatch.setattr(weather, "_fetch", lambda: RAW)
    r = client.get("/api/v1/weather", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["expected_wh_today"] == 21.0
    assert client.get("/api/v1/weather").status_code == 401
