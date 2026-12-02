from datetime import datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7))

DEFAULT_CONFIG_PAYLOAD = {
    "baterai": {
        "voltage_low": {"warning": 12.0, "critical": 11.5},
        "discharge_current": {"warning": -1500.0, "critical": -3000.0},
    }
}


def test_alerts_config_unauthorized(client):
    """Test GET & PUT /alerts/config ditolak tanpa token JWT."""
    assert client.get("/api/v1/alerts/config").status_code in (401, 403)
    assert client.put("/api/v1/alerts/config", json=DEFAULT_CONFIG_PAYLOAD).status_code in (401, 403)


def test_get_alerts_config_success(client, auth_headers):
    """Test GET /alerts/config mengembalikan konfigurasi threshold."""
    resp = client.get("/api/v1/alerts/config", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    baterai = data["data"]["baterai"]
    assert "voltage_low" in baterai
    assert "discharge_current" in baterai


def test_update_alerts_config_success(client, auth_headers):
    """Test PUT /alerts/config menyimpan perubahan threshold lalu dikembalikan ke default."""
    updated_payload = {
        "baterai": {
            "voltage_low": {"warning": 12.2, "critical": 11.6},
            "discharge_current": {"warning": -1600.0, "critical": -3200.0},
        }
    }
    resp = client.put("/api/v1/alerts/config", headers=auth_headers, json=updated_payload)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["baterai"]["voltage_low"] == updated_payload["baterai"]["voltage_low"]
    assert data["baterai"]["discharge_current"] == updated_payload["baterai"]["discharge_current"]

    # Kembalikan ke default agar test lain tetap konsisten
    reset_resp = client.put("/api/v1/alerts/config", headers=auth_headers, json=DEFAULT_CONFIG_PAYLOAD)
    assert reset_resp.status_code == 200


def test_update_alerts_config_invalid_range(client, auth_headers):
    """Test PUT /alerts/config ditolak (400) jika critical >= warning."""
    invalid_payload = {
        "baterai": {
            "voltage_low": {"warning": 11.5, "critical": 12.0},
            "discharge_current": {"warning": -1500.0, "critical": -3000.0},
        }
    }
    resp = client.put("/api/v1/alerts/config", headers=auth_headers, json=invalid_payload)
    assert resp.status_code == 400


def test_alerts_log_unauthorized(client):
    """Test GET /alerts/log ditolak tanpa token JWT."""
    resp = client.get("/api/v1/alerts/log")
    assert resp.status_code in (401, 403)


def test_alerts_log_records_breach_on_ingest(client, auth_headers, device_headers):
    """Test ingest data kritis otomatis mencatat alert ke /alerts/log."""
    critical_payload = {
        "device_id": "ESP8266_PLTS_TEST_ALERT",
        "timestamp": datetime.now(WIB).strftime("%Y-%m-%dT%H:%M:%S+07:00"),
        "metrics": {
            "panel": {"voltage": 12.0, "current": 500.0, "power": 6.0},
            "beban": {"voltage": 11.2, "current": 2000.0, "power": 22.4},
            "baterai": {"voltage": 11.2, "current": -3500.0, "power": -39.2},
        },
    }
    ingest_resp = client.post(
        "/api/v1/telemetry/ingest",
        headers=device_headers,
        json=critical_payload,
    )
    assert ingest_resp.status_code == 200

    log_resp = client.get("/api/v1/alerts/log?level=critical&limit=10", headers=auth_headers)
    assert log_resp.status_code == 200
    body = log_resp.json()
    assert body["status"] == "success"
    alerts = body["data"]["alerts"]
    assert len(alerts) >= 2

    metrics_logged = {a["metric"] for a in alerts}
    assert "baterai.voltage" in metrics_logged
    assert "baterai.discharge_current" in metrics_logged
    assert all(a["id"].startswith("alrt_") for a in alerts)
    assert all(isinstance(a["delivered_to_telegram"], bool) for a in alerts)
