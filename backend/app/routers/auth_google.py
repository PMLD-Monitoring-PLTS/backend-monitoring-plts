"""
Login dengan Google (OAuth 2.0 authorization code, server-side).

Alur: /auth/google → halaman Google → /auth/google/callback → backend membuat JWT yang sama seperti
login password → redirect ke /login#token=... (fragment tidak pernah dikirim ke server/log).
Email yang belum terdaftar dicatat sebagai permintaan akses (pending) dan baru bisa masuk setelah admin menyetujui.
"""
import json
import logging
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from jose import JWTError, jwt
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.jwt import create_access_token
from app.core.security import hash_password
from app.models.users import User

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])
log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
STATE_COOKIE = "g_oauth_state"
COOKIE_PATH = "/api/v1/auth/google"


def _config():
    """Dibaca saat request supaya bisa diubah lewat env tanpa restart di tes."""
    cid = os.getenv("GOOGLE_CLIENT_ID", "")
    secret = os.getenv("GOOGLE_CLIENT_SECRET", "")
    base = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
    if not (cid and secret and base):
        return None
    return cid, secret, base, f"{base}{COOKIE_PATH}/callback"


def _fail(reason: str) -> RedirectResponse:
    resp = RedirectResponse(f"/login?google_error={reason}", status_code=302)
    resp.delete_cookie(STATE_COOKIE, path=COOKIE_PATH)
    return resp


def exchange_code(code: str, cid: str, secret: str, redirect_uri: str) -> dict:
    """Tukar authorization code dengan token di endpoint Google (dipisah supaya bisa di-mock di tes)."""
    body = urllib.parse.urlencode(
        {"code": code, "client_id": cid, "client_secret": secret, "redirect_uri": redirect_uri, "grant_type": "authorization_code"}
    ).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


@router.get("/providers", summary="Metode login yang tersedia")
def providers():
    return {"google": _config() is not None}


@router.get("/google", summary="Mulai login Google")
def google_start():
    cfg = _config()
    if not cfg:
        raise HTTPException(status_code=404, detail="Login Google belum dikonfigurasi.")
    cid, _, base, redirect_uri = cfg
    state = secrets.token_urlsafe(32)
    query = urllib.parse.urlencode(
        {
            "client_id": cid,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email",
            "state": state,
            "prompt": "select_account",
        }
    )
    resp = RedirectResponse(f"{AUTH_URL}?{query}", status_code=302)
    # State di cookie HttpOnly mencegah CSRF login; Lax tetap terkirim saat Google redirect balik (GET top-level)
    resp.set_cookie(STATE_COOKIE, state, max_age=600, httponly=True, secure=base.startswith("https://"), samesite="lax", path=COOKIE_PATH)
    return resp


@router.get("/google/callback", summary="Callback dari Google", include_in_schema=False)
def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
):
    cfg = _config()
    if not cfg:
        return _fail("disabled")
    cid, secret, _, redirect_uri = cfg
    if error:
        return _fail("cancelled")
    expected = request.cookies.get(STATE_COOKIE)
    if not code or not state or not expected or not secrets.compare_digest(state, expected):
        return _fail("state")

    try:
        tokens = exchange_code(code, cid, secret, redirect_uri)
        # OIDC Core 3.1.3.7: ID token diterima langsung dari token endpoint Google lewat TLS,
        # jadi validasi TLS menggantikan cek tanda tangan; klaim tetap diperiksa.
        claims = jwt.get_unverified_claims(tokens["id_token"])
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, JWTError) as e:
        log.warning("Login Google gagal saat tukar token: %s", e)
        return _fail("google")

    if (
        claims.get("iss") not in ISSUERS
        or claims.get("aud") != cid
        or int(claims.get("exp", 0)) < time.time()
        or claims.get("email_verified") is not True
        or not claims.get("email")
    ):
        return _fail("google")

    email = str(claims["email"]).lower()
    user = db.query(User).filter(func.lower(User.email) == email).first()
    if not user:
        # Email baru menjadi permintaan akses; admin menyetujui di halaman Pengguna
        db.add(User(email=email, password=hash_password(secrets.token_urlsafe(32)), role="viewer", is_active=False, pending=True))
        db.commit()
        return _fail("pending")
    if user.pending:
        return _fail("pending")
    if not user.is_active:
        return _fail("inactive")

    token = create_access_token(user_id=user.id, email=user.email, role=user.role)
    resp = RedirectResponse(f"/login#token={token}", status_code=302)
    resp.delete_cookie(STATE_COOKIE, path=COOKIE_PATH)
    return resp
