"""Tes untuk perbaikan: history terpotong, pencabutan token, role, episode alert, offline, ack, cursor, 409, audit, rekap harian, endpoint bot."""
import os
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app.core.database import SessionLocal, engine
from app.core.thresholds import check_device_offline

WIB = timezone(timedelta(hours=7))
SERVICE = {"X-Service-Key": os.getenv("SERVICE_API_KEY", "")}


def reading(ts: datetime, batt_v=12.8, batt_i=-500.0, load_i=300.0, panel_w=10.0):
    return {
        "device_id": "ESP8266_PLTS_01",
        "timestamp": ts.isoformat(),
        "metrics": {
            "panel": {"voltage": 14.0, "current": panel_w / 14 * 1000, "power": panel_w},
            "beban": {"voltage": 5.0, "current": load_i, "power": 5.0 * load_i / 1000},
            "baterai": {"voltage": batt_v, "current": batt_i, "power": batt_v * batt_i / 1000},
        },
    }


@pytest.fixture
def clean_db():
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM alert_deliveries; DELETE FROM alert_logs; DELETE FROM telemetry; DELETE FROM telegram_users;"))
    yield


def ingest(client, device_headers, ts, **kw):
    r = client.post("/api/v1/telemetry/ingest", headers=device_headers, json=reading(ts, **kw))
    assert r.status_code == 200, r.text


def alerts(client, auth_headers, **params):
    r = client.get("/api/v1/alerts/log", headers=auth_headers, params=params)
    assert r.status_code == 200, r.text
    return r.json()["data"]


# ---------- history ----------

def test_history_returns_newest_points_when_truncated(client, auth_headers, device_headers, clean_db):
    base = datetime.now(WIB).replace(microsecond=0) - timedelta(minutes=30)
    for i in range(10):
        ingest(client, device_headers, base + timedelta(minutes=i), panel_w=float(i))
    r = client.get(
        "/api/v1/telemetry/history",
        headers=auth_headers,
        params={"interval": "raw", "limit": 3, "from": (base - timedelta(minutes=1)).isoformat()},
    )
    data = r.json()["data"]
    assert data["truncated"] is True
    assert [p["panel"]["power"] for p in data["points"]] == [7.0, 8.0, 9.0]


# ---------- auth ----------

def test_logout_revokes_token(client, superadmin_credentials):
    token = client.post("/api/v1/auth/login", json=superadmin_credentials).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=h).status_code == 200
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401


def test_roles_and_user_management(client, auth_headers):
    email = f"viewer{datetime.now().timestamp():.0f}@plts.com"
    r = client.post("/api/v1/users", headers=auth_headers, json={"email": email, "password": "rahasia123", "role": "viewer"})
    assert r.status_code == 201
    assert client.post("/api/v1/users", headers=auth_headers, json={"email": email, "password": "rahasia123"}).status_code == 409

    login = client.post("/api/v1/auth/login", json={"email": email, "password": "rahasia123"}).json()
    assert login["role"] == "viewer"
    vh = {"Authorization": f"Bearer {login['access_token']}"}
    assert client.get("/api/v1/alerts/config", headers=vh).status_code == 200
    cfg = client.get("/api/v1/alerts/config", headers=vh).json()["data"]
    assert client.put("/api/v1/alerts/config", headers=vh, json=cfg).status_code == 403
    assert client.get("/api/v1/users", headers=vh).status_code == 403

    # Admin terakhir tidak bisa diturunkan
    me = client.get("/api/v1/auth/me", headers=auth_headers).json()["data"]
    assert client.patch(f"/api/v1/users/{me['id']}", headers=auth_headers, json={"role": "viewer"}).status_code == 400


def test_change_password_revokes_and_requires_current(client):
    email = f"pw{datetime.now().timestamp():.0f}@plts.com"
    admin = client.post(
        "/api/v1/auth/login",
        json={"email": os.getenv("SUPERADMIN_EMAIL"), "password": os.getenv("SUPERADMIN_PASSWORD")},
    ).json()["access_token"]
    client.post("/api/v1/users", headers={"Authorization": f"Bearer {admin}"}, json={"email": email, "password": "lamaLama1"})
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "lamaLama1"}).json()["access_token"]
    other = client.post("/api/v1/auth/login", json={"email": email, "password": "lamaLama1"}).json()["access_token"]
    time.sleep(1.1)  # iat berresolusi detik
    h = {"Authorization": f"Bearer {token}"}
    bad = client.post("/api/v1/auth/change-password", headers=h, json={"current_password": "salah", "new_password": "baruBaru1"})
    assert bad.status_code == 400
    ok = client.post("/api/v1/auth/change-password", headers=h, json={"current_password": "lamaLama1", "new_password": "baruBaru1"})
    assert ok.status_code == 200
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    # Sesi lain (perangkat lain) ikut tidak berlaku
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": email, "password": "baruBaru1"}).status_code == 200


def test_login_is_throttled_per_email_and_hides_account_existence(client):
    for email in ("tidak-ada@plts.com", os.getenv("SUPERADMIN_EMAIL")):
        codes = [client.post("/api/v1/auth/login", json={"email": email, "password": "salah-total"}).status_code for _ in range(6)]
        assert codes == [401] * 5 + [429], (email, codes)
    # Password sangat panjang ditolak rapi (bukan 500) untuk email terdaftar maupun tidak
    long_pw = "a" * 100
    assert client.post("/api/v1/auth/login", json={"email": "lain@plts.com", "password": long_pw}).status_code == 401


def test_export_range_is_capped(client, auth_headers):
    r = client.get("/api/v1/telemetry/export/csv", headers=auth_headers, params={"from": "2020-01-01T00:00:00+07:00", "to": "2026-01-01T00:00:00+07:00"})
    assert r.status_code == 400
    ok = client.get("/api/v1/telemetry/export/csv", headers=auth_headers, params={"from": "2025-12-01T00:00:00+07:00", "to": "2026-01-01T00:00:00+07:00"})
    assert ok.status_code == 200 and ok.text.startswith("timestamp,device_id")


# ---------- episode alert ----------

def test_repeated_breach_is_one_episode_and_recovers_with_hysteresis(client, auth_headers, device_headers, clean_db):
    t0 = datetime.now(WIB).replace(microsecond=0) - timedelta(minutes=20)
    for i in range(5):
        ingest(client, device_headers, t0 + timedelta(minutes=i), batt_v=11.9)  # warning (<= 12,0)
    data = alerts(client, auth_headers)["alerts"]
    assert len(data) == 1 and data[0]["state"] == "active" and data[0]["level"] == "warning"

    ingest(client, device_headers, t0 + timedelta(minutes=5), batt_v=12.05)  # di atas batas tapi masih dalam histeresis 0,1 V
    assert alerts(client, auth_headers)["alerts"][0]["state"] == "active"

    ingest(client, device_headers, t0 + timedelta(minutes=6), batt_v=12.3)  # pulih
    data = alerts(client, auth_headers)["alerts"]
    assert len(data) == 1 and data[0]["state"] == "resolved"


def test_escalation_opens_critical_episode(client, auth_headers, device_headers, clean_db):
    t0 = datetime.now(WIB).replace(microsecond=0) - timedelta(minutes=10)
    ingest(client, device_headers, t0, batt_v=11.9)
    ingest(client, device_headers, t0 + timedelta(minutes=1), batt_v=11.4)
    data = alerts(client, auth_headers)["alerts"]
    assert [(a["level"], a["state"]) for a in data] == [("critical", "active"), ("warning", "resolved")]


def test_high_voltage_and_load_current_rules(client, auth_headers, device_headers, clean_db):
    ingest(client, device_headers, datetime.now(WIB) - timedelta(minutes=1), batt_v=15.2, load_i=2500.0)
    latest = client.get("/api/v1/telemetry/latest", headers=auth_headers).json()["data"]
    assert latest["system_status"] == "critical"
    assert {(c["metric"], c["level"]) for c in latest["causes"]} == {("baterai.voltage_high", "critical"), ("beban.current", "warning")}


def test_device_offline_episode_opens_and_closes(client, auth_headers, device_headers, clean_db):
    ingest(client, device_headers, datetime.now(WIB) - timedelta(minutes=10))
    db = SessionLocal()
    try:
        assert check_device_offline(db, datetime.now(timezone.utc)) is not None
        assert check_device_offline(db, datetime.now(timezone.utc)) is None  # tidak dobel
    finally:
        db.close()
    assert alerts(client, auth_headers, state="active")["alerts"][0]["metric"] == "device.offline"
    ingest(client, device_headers, datetime.now(WIB))
    assert alerts(client, auth_headers, state="active")["alerts"] == []


def test_ack_and_cursor_pagination(client, auth_headers, device_headers, clean_db):
    t0 = datetime.now(WIB).replace(microsecond=0) - timedelta(minutes=30)
    # Buka-tutup 3 episode
    for i in range(3):
        ingest(client, device_headers, t0 + timedelta(minutes=2 * i), batt_v=11.9)
        ingest(client, device_headers, t0 + timedelta(minutes=2 * i + 1), batt_v=12.5)
    first = alerts(client, auth_headers, limit=2)
    assert len(first["alerts"]) == 2 and first["next_cursor"]
    second = alerts(client, auth_headers, limit=2, cursor=first["next_cursor"])
    assert len(second["alerts"]) == 1 and second["next_cursor"] is None
    ids = [a["id"] for a in first["alerts"] + second["alerts"]]
    assert len(set(ids)) == 3

    r = client.post(f"/api/v1/alerts/log/{ids[0]}/ack", headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["data"]["acknowledged_by"] == os.getenv("SUPERADMIN_EMAIL")
    assert client.post("/api/v1/alerts/log/alrt_999999/ack", headers=auth_headers).status_code == 404


# ---------- config ----------

def test_config_version_conflict_and_audit(client, auth_headers):
    cfg = client.get("/api/v1/alerts/config", headers=auth_headers).json()["data"]
    changed = {**cfg, "baterai": {**cfg["baterai"], "voltage_low": {"warning": 12.1, "critical": 11.6}}}
    r = client.put("/api/v1/alerts/config", headers=auth_headers, json=changed)
    assert r.status_code == 200
    # Versi lama sekarang usang
    assert client.put("/api/v1/alerts/config", headers=auth_headers, json=changed).status_code == 409

    audit = client.get("/api/v1/alerts/config/audit", headers=auth_headers).json()["data"]
    assert {(a["metric"], a["level"], a["new_value"]) for a in audit[:2]} == {
        ("baterai.voltage_low", "warning", 12.1),
        ("baterai.voltage_low", "critical", 11.6),
    }
    # Kembalikan default
    fresh = client.get("/api/v1/alerts/config", headers=auth_headers).json()["data"]
    fresh["baterai"]["voltage_low"] = {"warning": 12.0, "critical": 11.5}
    assert client.put("/api/v1/alerts/config", headers=auth_headers, json=fresh).status_code == 200


def test_config_rejects_wrong_direction_for_high_thresholds(client, auth_headers):
    cfg = client.get("/api/v1/alerts/config", headers=auth_headers).json()["data"]
    cfg["baterai"]["voltage_high"] = {"warning": 15.0, "critical": 14.6}
    assert client.put("/api/v1/alerts/config", headers=auth_headers, json=cfg).status_code == 400


# ---------- rekap harian ----------

def test_daily_summary_energy(client, auth_headers, device_headers, clean_db):
    start = datetime.now(WIB).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    # 12 pembacaan tiap 5 menit, panel 10 W = 12 bucket × 10 W × 5/60 jam = 10 Wh
    for i in range(12):
        ingest(client, device_headers, start + timedelta(hours=8, minutes=5 * i), panel_w=10.0)
    r = client.get("/api/v1/telemetry/daily", headers=auth_headers)
    day = next(d for d in r.json()["data"] if d["date"] == start.date().isoformat())
    assert day["panel_wh"] == pytest.approx(10.0)
    assert day["panel_pmax"] == 10.0
    assert day["coverage"] == pytest.approx(12 / 288 * 100, abs=0.1)


# ---------- endpoint bot ----------

def test_internal_endpoints_require_service_key(client):
    assert client.get("/api/v1/internal/telegram/subscribers").status_code == 422
    assert client.get("/api/v1/internal/telegram/subscribers", headers={"X-Service-Key": "salah"}).status_code == 401


def test_bot_subscribe_and_delivery_flow(client, auth_headers, device_headers, clean_db):
    assert client.put("/api/v1/internal/telegram/subscribers/4242", headers=SERVICE, json={"username": "tes"}).status_code == 200
    assert [s["chat_id"] for s in client.get("/api/v1/internal/telegram/subscribers", headers=SERVICE).json()["data"]] == [4242]

    ingest(client, device_headers, datetime.now(WIB) - timedelta(minutes=1), batt_v=11.4)
    pending = client.get("/api/v1/internal/alerts/undelivered", headers=SERVICE).json()["data"]
    assert len(pending) == 1
    r = client.post(
        "/api/v1/internal/alerts/deliveries",
        headers=SERVICE,
        json={"alert_id": pending[0]["id"], "chat_id": 4242, "status": "delivered"},
    )
    assert r.status_code == 201
    assert client.get("/api/v1/internal/alerts/undelivered", headers=SERVICE).json()["data"] == []
    assert alerts(client, auth_headers)["alerts"][0]["delivered_to_telegram"] is True

    assert client.delete("/api/v1/internal/telegram/subscribers/4242", headers=SERVICE).status_code == 200
    assert client.get("/api/v1/internal/telegram/subscribers", headers=SERVICE).json()["data"] == []



def test_telegram_ack_records_tapper_name(client, auth_headers, device_headers, clean_db):
    ingest(client, device_headers, datetime.now(WIB), batt_v=11.3)
    alert_id = alerts(client, auth_headers)["alerts"][0]["id"]
    r = client.post(f"/api/v1/internal/alerts/{alert_id}/ack", headers=SERVICE, json={"name": "Ghanz"})
    assert r.status_code == 200, r.text
    item = alerts(client, auth_headers)["alerts"][0]
    assert item["acknowledged_by"] == "Ghanz" and item["acknowledged_via"] == "telegram"
    # Ack kedua (orang lain) tidak menimpa yang pertama
    client.post(f"/api/v1/internal/alerts/{alert_id}/ack", headers=SERVICE, json={"name": "Nayla"})
    assert alerts(client, auth_headers)["alerts"][0]["acknowledged_by"] == "Ghanz"
    assert client.post(f"/api/v1/internal/alerts/{alert_id}/ack", json={"name": "x"}).status_code in (401, 403, 422)
