from datetime import datetime, timedelta

from app.core.timezone import WIB
from app.routers.system import is_device_online


def test_system_status_unauthorized(client):
    """Test GET /system/status ditolak tanpa token JWT."""
    resp = client.get("/api/v1/system/status")
    assert resp.status_code in (401, 403)


def test_system_status_online_after_ingest(client, auth_headers, device_headers):
    """Test GET /system/status mengembalikan device_online=True setelah ingest terbaru."""
    now = datetime.now(WIB)
    fresh_payload = {
        "device_id": "ESP8266_PLTS_SYSTEM_TEST",
        "timestamp": now.strftime("%Y-%m-%dT%H:%M:%S+07:00"),
        "metrics": {
            "panel": {"voltage": 13.6, "current": 1000.0, "power": 13.6},
            "beban": {"voltage": 5.1, "current": 300.0, "power": 1.53},
            "baterai": {"voltage": 13.2, "current": -500.0, "power": -6.6},
        },
    }
    ingest_resp = client.post(
        "/api/v1/telemetry/ingest",
        headers=device_headers,
        json=fresh_payload,
    )
    assert ingest_resp.status_code == 200

    resp = client.get("/api/v1/system/status", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    data = body["data"]
    assert data["device_online"] is True
    assert data["ingest_last_seen"] is not None
    assert data["api_version"] == "1.3.0"
    assert data["server_now"] is not None


def test_is_device_online_helper():
    """Test logika helper is_device_online untuk kondisi None, baru, dan kadaluwarsa."""
    now = datetime(2026, 12, 1, 10, 0, 0, tzinfo=WIB)
    assert is_device_online(None, now=now) is False
    assert is_device_online(now - timedelta(minutes=2), now=now) is True
    assert is_device_online(now - timedelta(minutes=5), now=now) is False
