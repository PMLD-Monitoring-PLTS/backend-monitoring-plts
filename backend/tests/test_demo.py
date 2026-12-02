from datetime import datetime, timedelta, timezone

from app.core import demo, weather

WIB = timezone(timedelta(hours=7))


def test_demo_admin_controls_and_device_view(client, auth_headers, device_headers):
    demo.reset()
    try:
        assert client.get("/api/v1/demo").status_code in (401, 403)
        assert client.get("/api/v1/demo/device", headers={"X-Device-API-Key": "salah"}).status_code == 401

        r = client.put("/api/v1/demo/weather", headers=auth_headers, json={"weather": "rain"})
        assert r.status_code == 200 and r.json()["data"]["weather"] == "rain"
        r = client.post("/api/v1/demo/fault", headers=auth_headers, json={"fault": "battery_low", "minutes": 2})
        assert r.json()["data"]["fault"] == "battery_low"

        dev = client.get("/api/v1/demo/device", headers=device_headers).json()
        assert dev["fault"] == "battery_low" and dev["cloud_cover"] == 100.0 and dev["gti"] is not None

        assert client.delete("/api/v1/demo/fault", headers=auth_headers).json()["data"]["fault"] is None
        assert client.post("/api/v1/demo/fault", headers=auth_headers, json={"fault": "battery_low", "minutes": 99}).status_code == 422
    finally:
        demo.reset()


def test_fault_expires():
    demo.reset()
    demo.set_fault("overload", 1)
    assert demo.snapshot()["fault"] == "overload"
    assert demo.snapshot(datetime.now(WIB) + timedelta(minutes=2))["fault"] is None
    demo.reset()


def test_forced_weather_overrides_current_only():
    real = {"current": {"condition": "clear", "weather_code": 0, "cloud_cover": 0, "precipitation": 0, "gti": 800, "expected_power_w": 12}, "forecast_today": [1]}
    demo.reset()
    assert weather._apply_demo(real) is real
    demo.set_weather("rain")
    out = weather._apply_demo(real)
    assert out["current"]["condition"] == "rain" and out["current"]["cloud_cover"] == 100.0
    assert out["forecast_today"] == [1] and real["current"]["condition"] == "clear"
    demo.reset()
