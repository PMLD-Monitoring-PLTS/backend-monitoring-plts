"""Login Google: konfigurasi, state anti-CSRF, validasi klaim, dan hanya email terdaftar."""
import time
from urllib.parse import parse_qs, urlparse

import pytest
from jose import jwt

from app.routers import auth_google

CID = "test-client.apps.googleusercontent.com"


@pytest.fixture
def google_env(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CID)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-secret")
    # http: TestClient tidak mengirim cookie Secure; flag Secure untuk https dites terpisah
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://solarpulse.test")


def id_token(**over):
    claims = {"iss": "https://accounts.google.com", "aud": CID, "exp": int(time.time()) + 300, "email": "admin@plts.com", "email_verified": True}
    claims.update(over)
    return jwt.encode(claims, "irrelevant", algorithm="HS256")


def start(client):
    r = client.get("/api/v1/auth/google", follow_redirects=False)
    assert r.status_code == 302
    return parse_qs(urlparse(r.headers["location"]).query)["state"][0]


def callback(client, monkeypatch, token, state=None):
    monkeypatch.setattr(auth_google, "exchange_code", lambda *a: {"id_token": token})
    s = start(client)
    return client.get("/api/v1/auth/google/callback", params={"code": "c", "state": state or s}, follow_redirects=False)


def test_disabled_without_config(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    assert client.get("/api/v1/auth/providers").json() == {"google": False}
    assert client.get("/api/v1/auth/google", follow_redirects=False).status_code == 404


def test_start_redirects_to_google_with_state_cookie(client, google_env):
    assert client.get("/api/v1/auth/providers").json() == {"google": True}
    r = client.get("/api/v1/auth/google", follow_redirects=False)
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert r.headers["location"].startswith(auth_google.AUTH_URL)
    assert q["redirect_uri"] == ["http://solarpulse.test/api/v1/auth/google/callback"]
    assert q["state"][0] in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]


def test_state_cookie_secure_on_https(client, google_env, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://solarpulse.test")
    assert "Secure" in client.get("/api/v1/auth/google", follow_redirects=False).headers["set-cookie"]


def test_registered_email_gets_session_token(client, google_env, monkeypatch):
    r = callback(client, monkeypatch, id_token(email="ADMIN@plts.com"))
    assert r.headers["location"].startswith("/login#token=")
    token = r.headers["location"].split("token=")[1]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["data"]["email"] == "admin@plts.com"


@pytest.mark.parametrize(
    "token,reason",
    [
        (id_token(email_verified=False), "google"),
        (id_token(aud="aplikasi-lain"), "google"),
        (id_token(exp=int(time.time()) - 10), "google"),
    ],
)
def test_rejected_logins(client, google_env, monkeypatch, token, reason):
    r = callback(client, monkeypatch, token)
    assert r.headers["location"] == f"/login?google_error={reason}"


def test_state_mismatch_is_rejected(client, google_env, monkeypatch):
    r = callback(client, monkeypatch, id_token(), state="palsu")
    assert r.headers["location"] == "/login?google_error=state"


def test_admin_can_add_google_only_user(client, auth_headers, google_env, monkeypatch):
    from app.core.database import engine
    from sqlalchemy import text

    with engine.begin() as c:
        c.execute(text("DELETE FROM users WHERE email = 'teman@gmail.com'"))
    r = client.post("/api/v1/users", headers=auth_headers, json={"email": "teman@gmail.com", "role": "viewer"})
    assert r.status_code == 201, r.text
    assert callback(client, monkeypatch, id_token(email="teman@gmail.com")).headers["location"].startswith("/login#token=")


def _drop(email):
    from sqlalchemy import text

    from app.core.database import engine

    with engine.begin() as c:
        c.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})


def test_unknown_email_becomes_pending_request_until_approved(client, auth_headers, google_env, monkeypatch):
    _drop("dosen@gmail.com")
    token = id_token(email="Dosen@gmail.com")
    assert callback(client, monkeypatch, token).headers["location"] == "/login?google_error=pending"
    assert callback(client, monkeypatch, token).headers["location"] == "/login?google_error=pending"  # tidak dobel

    users = client.get("/api/v1/users", headers=auth_headers).json()["data"]
    req = [u for u in users if u["email"] == "dosen@gmail.com"]
    assert len(req) == 1 and req[0]["pending"] and not req[0]["is_active"]

    r = client.patch(f"/api/v1/users/{req[0]['id']}", headers=auth_headers, json={"is_active": True, "role": "viewer"})
    assert r.json()["data"]["pending"] is False
    assert callback(client, monkeypatch, token).headers["location"].startswith("/login#token=")


def test_reject_deletes_only_pending_requests(client, auth_headers, google_env, monkeypatch):
    _drop("asing@gmail.com")
    callback(client, monkeypatch, id_token(email="asing@gmail.com"))
    users = client.get("/api/v1/users", headers=auth_headers).json()["data"]
    pending_id = next(u["id"] for u in users if u["email"] == "asing@gmail.com")
    admin_id = next(u["id"] for u in users if u["email"] == "admin@plts.com")
    assert client.delete(f"/api/v1/users/{admin_id}", headers=auth_headers).status_code == 404
    assert client.delete(f"/api/v1/users/{pending_id}", headers=auth_headers).status_code == 204
