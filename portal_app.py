"""
Taikry-Movies VIP License Store & Real-Time Bakong Open API Portal (Render Entrypoint).

Features:
- Real-time Bakong Open API KHQR (check_transaction_by_md5 + SSE streaming)
- ABA PayWay fallback
- Google OAuth 2.0 Sign-In + Signed HttpOnly Sessions + Customer License History
- Persistent System User / Visitor / Sales Counter (SQLite)
- Admin Dashboard APIs (via ADMIN_SECRET or ADMIN_EMAILS Google login)

Run locally:
  uvicorn portal_app:app --host 127.0.0.1 --port 8000

Run on Render:
  uvicorn portal_app:app --host 0.0.0.0 --port $PORT
"""

import os
from pathlib import Path


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except Exception:
        pass


_load_dotenv(Path(__file__).resolve().parent / ".env")
os.environ.setdefault("PORTAL_MODE", "true")

import hmac
import json
import time
import base64
import hashlib
import secrets
import asyncio
import urllib.parse
from typing import Dict, Any, Optional

import requests
from fastapi import FastAPI, APIRouter, HTTPException, Header, Query, Body, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from bakong_service import bakong_service
from license_service import generate_key, is_valid_hwid, sign_license

BASE_DIR = Path(__file__).resolve().parent
PORTAL_STATIC_DIR = BASE_DIR / "portal_static"
PORTAL_STATIC_DIR.mkdir(parents=True, exist_ok=True)

SESSION_COOKIE_NAME = "tk_session"
OAUTH_STATE_COOKIE = "tk_oauth_state"
VISITOR_COOKIE_NAME = "tk_visitor"
SESSION_TTL_SECONDS = 30 * 86400

app = FastAPI(
    title="Taikry-Movies VIP License & Bakong KHQR Portal",
    version="2.0.0",
)

portal_router = APIRouter()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_session_secret() -> bytes:
    raw = (
        os.getenv("SESSION_SECRET", "").strip()
        or os.getenv("ADMIN_SECRET", "").strip()
        or os.getenv("LICENSE_SECRET_SALT", "TAIKRY_MOVIES_VIP_SECRET_SALT_2026_@#!")
    )
    return hashlib.sha256(f"TK_PORTAL_SESSION::{raw}".encode("utf-8")).digest()


def _sign_token(payload: Dict[str, Any]) -> str:
    raw_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw_json).decode("ascii").rstrip("=")
    sig = hmac.new(_get_session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _verify_token(token: str) -> Optional[Dict[str, Any]]:
    if not token or "." not in token:
        return None
    try:
        b64, sig = token.rsplit(".", 1)
        expected = hmac.new(_get_session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        pad = "=" * ((4 - len(b64) % 4) % 4)
        payload = json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
        if float(payload.get("exp", 0)) < time.time():
            return None
        return payload
    except Exception:
        return None


def _is_https_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return proto == "https" or request.url.scheme == "https"


def _get_google_redirect_uri(request: Request) -> str:
    custom = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
    if custom:
        return custom
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip() or request.url.scheme
    host = request.headers.get("x-forwarded-host", "").split(",")[0].strip() or request.headers.get("host", "")
    return f"{proto}://{host}/auth/google/callback"


def _get_current_user(request: Request) -> Optional[Dict[str, Any]]:
    cookie_val = request.cookies.get(SESSION_COOKIE_NAME, "")
    payload = _verify_token(cookie_val)
    if not payload:
        return None
    uid = payload.get("uid", "")
    user = bakong_service.get_user_by_id(uid)
    if not user:
        return None
    return user


def _require_admin(
    request: Request,
    x_admin_secret: Optional[str],
    authorization: Optional[str],
) -> None:
    user = _get_current_user(request)
    if user and user.get("role") == "admin":
        return

    expected = os.getenv("ADMIN_SECRET", "").strip()
    if not expected:
        raise HTTPException(
            status_code=403,
            detail="Admin access requires ADMIN_SECRET or an ADMIN_EMAILS Google login.",
        )
    provided = (x_admin_secret or "").strip()
    if not provided and authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid admin credentials")


def _set_user_session_cookie(response: Response, user: Dict[str, Any], request: Request) -> None:
    token = _sign_token({
        "uid": user["user_id"],
        "email": user["email"],
        "role": user.get("role", "user"),
        "exp": time.time() + SESSION_TTL_SECONDS,
    })
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )


@portal_router.get("/health")
async def health_check():
    return {"status": "ok", "service": "taikry-license-portal"}


# ─── System Counter & Live Online Users ──────────────────────────────────────

@portal_router.get("/api/stats")
async def get_system_stats():
    """Returns live online users, registered users, total visits, and VIP keys sold."""
    return bakong_service.get_system_stats()


@portal_router.post("/api/stats/ping")
async def ping_system_stats(
    request: Request,
    response: Response,
    payload: Dict[str, Any] = Body(default={}),
):
    """Heartbeat updating active online user counter and total page visits."""
    visitor_id = request.cookies.get(VISITOR_COOKIE_NAME, "").strip()
    is_new_cookie = False
    if not visitor_id:
        visitor_id = f"v_{secrets.token_hex(12)}"
        is_new_cookie = True

    user = _get_current_user(request)
    count_pageview = bool(payload.get("pageview", False))
    stats = bakong_service.record_visit(
        session_id=visitor_id,
        user_id=user["user_id"] if user else "",
        count_pageview=count_pageview,
    )
    if is_new_cookie:
        response.set_cookie(
            key=VISITOR_COOKIE_NAME,
            value=visitor_id,
            max_age=365 * 86400,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            path="/",
        )
    return stats


# ─── Google OAuth 2.0 Authentication ─────────────────────────────────────────

@portal_router.get("/api/auth/me")
async def auth_me(request: Request):
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_bot = os.getenv("TELEGRAM_BOT_USERNAME", "tkmovieai_bot").strip().lstrip("@")
    user = _get_current_user(request)
    return {
        "authenticated": bool(user),
        "google_login_enabled": bool(client_id and client_secret),
        "google_client_id": client_id if client_id else "",
        "telegram_login_enabled": bool(tg_token and tg_bot),
        "telegram_bot_username": tg_bot if (tg_token and tg_bot) else "",
        "user": {
            "user_id": user["user_id"],
            "auth_provider": user.get("auth_provider", "google"),
            "email": user.get("email", ""),
            "username": user.get("username", ""),
            "name": user.get("name", ""),
            "picture": user.get("picture", ""),
            "role": user.get("role", "user"),
            "login_count": user.get("login_count", 1),
        } if user else None,
    }


@portal_router.post("/api/auth/logout")
async def auth_logout(response: Response):
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"success": True}


@portal_router.post("/api/auth/register")
async def auth_register(request: Request, payload: Dict[str, Any] = Body(...)):
    """Real-time website Sign Up (Email + Password) with instant session cookie & live stats."""
    email = str(payload.get("email", "")).strip()
    password = str(payload.get("password", ""))
    name = str(payload.get("name", "")).strip()
    try:
        user = bakong_service.register_email_user(email=email, password=password, name=name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    stats = bakong_service.get_system_stats()
    out = JSONResponse({
        "success": True,
        "user": {
            "user_id": user["user_id"],
            "auth_provider": "email",
            "email": user["email"],
            "name": user.get("name", ""),
            "picture": "",
            "role": user.get("role", "user"),
        },
        "stats": stats,
    })
    _set_user_session_cookie(out, user, request)
    return out


@portal_router.post("/api/auth/login")
async def auth_login(request: Request, payload: Dict[str, Any] = Body(...)):
    """Website Sign In (Email + Password) with signed HttpOnly session cookie."""
    email = str(payload.get("email", "")).strip()
    password = str(payload.get("password", ""))
    user = bakong_service.authenticate_email_user(email=email, password=password)
    if not user:
        raise HTTPException(status_code=401, detail="Email ឬ ពាក្យសម្ងាត់មិនត្រឹមត្រូវទេ (Invalid email or password)")

    stats = bakong_service.get_system_stats()
    out = JSONResponse({
        "success": True,
        "user": {
            "user_id": user["user_id"],
            "auth_provider": "email",
            "email": user["email"],
            "name": user.get("name", ""),
            "picture": user.get("picture", ""),
            "role": user.get("role", "user"),
        },
        "stats": stats,
    })
    _set_user_session_cookie(out, user, request)
    return out


@portal_router.get("/api/stats/stream")
async def stream_system_stats(request: Request):
    """Real-time SSE stream pushing live online users, registered users, and sales counters."""
    async def event_generator():
        last_payload = ""
        while True:
            if await request.is_disconnected():
                break
            stats = bakong_service.get_system_stats()
            encoded = json.dumps(stats, separators=(",", ":"))
            if encoded != last_payload:
                last_payload = encoded
                yield f"event: stats\ndata: {encoded}\n\n"
            await asyncio.sleep(5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@portal_router.get("/auth/google/login")
async def google_oauth_login(request: Request):
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=503,
            detail="Google Sign-In is not configured yet (set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET).",
        )

    redirect_uri = _get_google_redirect_uri(request)
    state_nonce = secrets.token_urlsafe(24)
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode("ascii")).digest())
        .decode("ascii")
        .rstrip("=")
    )
    signed_state = _sign_token({"nonce": state_nonce, "cv": code_verifier, "exp": time.time() + 600})

    params = urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state_nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "online",
        "prompt": "select_account",
    })
    resp = RedirectResponse(url=f"https://accounts.google.com/o/oauth2/v2/auth?{params}", status_code=302)
    resp.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=signed_state,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    return resp


@portal_router.get("/auth/google/callback")
async def google_oauth_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
):
    if error:
        return RedirectResponse(url=f"/?auth_error={urllib.parse.quote(error)}", status_code=302)

    state_cookie = request.cookies.get(OAUTH_STATE_COOKIE, "")
    state_payload = _verify_token(state_cookie)
    if not state_payload or not state or not hmac.compare_digest(state_payload.get("nonce", ""), state):
        return RedirectResponse(url="/?auth_error=invalid_oauth_state", status_code=302)

    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    if not code or not client_id or not client_secret:
        return RedirectResponse(url="/?auth_error=missing_code_or_config", status_code=302)

    redirect_uri = _get_google_redirect_uri(request)
    code_verifier = str(state_payload.get("cv", "")).strip()
    try:
        token_payload = {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
        if code_verifier:
            token_payload["code_verifier"] = code_verifier
        token_resp = requests.post(
            "https://oauth2.googleapis.com/token",
            data=token_payload,
            timeout=12,
        )
        if token_resp.status_code != 200:
            return RedirectResponse(url="/?auth_error=token_exchange_failed", status_code=302)
        access_token = token_resp.json().get("access_token", "")
        if not access_token:
            return RedirectResponse(url="/?auth_error=empty_access_token", status_code=302)

        info_resp = requests.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=12,
        )
        if info_resp.status_code != 200:
            return RedirectResponse(url="/?auth_error=userinfo_failed", status_code=302)
        profile = info_resp.json()
        sub = str(profile.get("sub", "")).strip()
        email = str(profile.get("email", "")).strip()
        if not sub or not email:
            return RedirectResponse(url="/?auth_error=incomplete_google_profile", status_code=302)

        user = bakong_service.upsert_google_user(
            google_sub=sub,
            email=email,
            name=str(profile.get("name", "")),
            picture=str(profile.get("picture", "")),
        )
        resp = RedirectResponse(url="/", status_code=302)
        resp.delete_cookie(key=OAUTH_STATE_COOKIE, path="/")
        _set_user_session_cookie(resp, user, request)
        return resp
    except Exception:
        return RedirectResponse(url="/?auth_error=oauth_exception", status_code=302)


@portal_router.post("/auth/google/token")
async def google_id_token_login(request: Request, payload: Dict[str, Any] = Body(...)):
    """Verify Google Identity Services ID token and create signed HttpOnly session cookie."""
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    credential = str(payload.get("credential", "")).strip()
    if not client_id:
        raise HTTPException(status_code=503, detail="GOOGLE_CLIENT_ID is not configured")
    if not credential:
        raise HTTPException(status_code=400, detail="credential is required")

    resp = requests.get(
        "https://oauth2.googleapis.com/tokeninfo",
        params={"id_token": credential},
        timeout=10,
    )
    if resp.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid Google ID token")
    info = resp.json()
    if info.get("aud") != client_id:
        raise HTTPException(status_code=401, detail="Token audience mismatch")
    if str(info.get("email_verified", "")).lower() != "true":
        raise HTTPException(status_code=401, detail="Google email is not verified")

    user = bakong_service.upsert_google_user(
        google_sub=str(info.get("sub", "")),
        email=str(info.get("email", "")),
        name=str(info.get("name", "")),
        picture=str(info.get("picture", "")),
    )
    out = JSONResponse({
        "success": True,
        "user": {
            "user_id": user["user_id"],
            "email": user["email"],
            "name": user.get("name", ""),
            "picture": user.get("picture", ""),
            "role": user.get("role", "user"),
        },
    })
    _set_user_session_cookie(out, user, request)
    return out


# ─── Telegram Login Widget Authentication ─────────────────────────────────────

def _verify_telegram_auth(data: Dict[str, Any]) -> Dict[str, Any]:
    """Verify official Telegram Login Widget HMAC-SHA256 payload and freshness."""
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not bot_token:
        raise HTTPException(status_code=503, detail="TELEGRAM_BOT_TOKEN is not configured")

    provided_hash = str(data.get("hash", "")).strip().lower()
    if not provided_hash or not data.get("id") or not data.get("auth_date"):
        raise HTTPException(status_code=400, detail="Missing Telegram auth fields (id, auth_date, hash)")

    try:
        auth_ts = int(data["auth_date"])
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid auth_date")

    if abs(time.time() - auth_ts) > 86400:
        raise HTTPException(status_code=401, detail="Telegram login payload expired")

    check_pairs = []
    for k in sorted(data.keys()):
        if k == "hash":
            continue
        v = data[k]
        if v is not None and str(v) != "":
            check_pairs.append(f"{k}={v}")
    data_check_string = "\n".join(check_pairs)

    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_hash, provided_hash):
        raise HTTPException(status_code=401, detail="Invalid Telegram auth signature")

    return bakong_service.upsert_telegram_user(
        telegram_id=str(data["id"]),
        username=str(data.get("username", "")),
        first_name=str(data.get("first_name", "")),
        last_name=str(data.get("last_name", "")),
        photo_url=str(data.get("photo_url", "")),
    )


@portal_router.post("/auth/telegram/token")
async def telegram_token_login(request: Request, payload: Dict[str, Any] = Body(...)):
    """Verify Telegram Login Widget JSON payload and issue signed HttpOnly session cookie."""
    user = _verify_telegram_auth(payload)
    out = JSONResponse({
        "success": True,
        "user": {
            "user_id": user["user_id"],
            "auth_provider": "telegram",
            "username": user.get("username", ""),
            "name": user.get("name", ""),
            "picture": user.get("picture", ""),
            "role": user.get("role", "user"),
        },
    })
    _set_user_session_cookie(out, user, request)
    return out


@portal_router.get("/auth/telegram/callback")
async def telegram_redirect_callback(request: Request):
    """Handle Telegram Login Widget redirect callback (data-auth-url)."""
    params = dict(request.query_params)
    user = _verify_telegram_auth(params)
    resp = RedirectResponse(url="/", status_code=302)
    _set_user_session_cookie(resp, user, request)
    return resp


# ─── Plans, Bakong KHQR Checkout & Customer Orders ───────────────────────────

@portal_router.get("/api/trial/check")
async def check_free_trial(hwid: str = Query(..., min_length=4)):
    """Check whether a given HWID is eligible for a free 3-day trial."""
    clean_hwid = hwid.strip().upper()
    if not is_valid_hwid(clean_hwid):
        raise HTTPException(status_code=400, detail="ទម្រង់ HWID មិនត្រឹមត្រូវទេ (TK-XXXX-XXXX-XXXX)")
    return bakong_service.check_trial_eligibility(clean_hwid)


@portal_router.post("/api/trial/claim")
async def claim_free_trial(request: Request, payload: Dict[str, Any] = Body(...)):
    """Claim a one-time free 3-day TRIAL license key for a valid HWID."""
    hwid = str(payload.get("hwid", "")).strip().upper()
    if not is_valid_hwid(hwid):
        raise HTTPException(
            status_code=400,
            detail="ទម្រង់ HWID មិនត្រឹមត្រូវទេ! សូមបញ្ចូលទម្រង់ TK-XXXX-XXXX-XXXX",
        )
    user = _get_current_user(request)
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    client_ip = fwd or (request.client.host if request.client else "")
    try:
        return bakong_service.claim_free_trial(
            hwid=hwid,
            user_id=user["user_id"] if user else "",
            user_email=user.get("email", "") if user else "",
            client_ip=client_ip,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@portal_router.get("/api/plans")
async def get_plans():
    """Public plans, pricing, and enabled KHQR payment providers (no secrets)."""
    cfg = bakong_service.get_public_config()
    return {
        "plans": cfg["plans"],
        "primary_provider": cfg["primary_provider"],
        "providers": {
            "bakong": {
                "enabled": cfg["bakong"]["enabled"],
                "has_account": cfg["bakong"]["has_account"],
                "currency": cfg["bakong"]["currency"],
                "merchant_name": cfg["bakong"]["merchant_name"],
            },
            "aba_payway": {
                "enabled": cfg["aba_payway"]["enabled"],
                "is_sandbox": cfg["aba_payway"]["is_sandbox"],
            },
        },
        "enable_simulate": cfg["enable_simulate"],
    }


@portal_router.post("/api/payments/create")
async def create_subscription_payment(request: Request, payload: Dict[str, Any] = Body(...)):
    """Create a real-time Bakong KHQR (or ABA PayWay) order for a customer's HWID."""
    hwid = str(payload.get("hwid", "")).strip().upper()
    if not is_valid_hwid(hwid):
        raise HTTPException(
            status_code=400,
            detail="ទម្រង់ HWID មិនត្រឹមត្រូវទេ! សូមបញ្ចូលទម្រង់ TK-XXXX-XXXX-XXXX",
        )
    try:
        plan_days = int(payload.get("plan_days", 30))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid plan_days")

    provider = payload.get("provider")
    user = _get_current_user(request)
    loop = asyncio.get_running_loop()
    try:
        return await loop.run_in_executor(
            None,
            lambda: bakong_service.create_payment(
                hwid=hwid,
                plan_days=plan_days,
                provider=provider,
                auto_activate=False,
                require_valid_hwid=True,
                user_id=user["user_id"] if user else "",
                user_email=user["email"] if user else "",
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Payment creation failed: {exc}")


@portal_router.get("/api/payments/status")
async def get_payment_status(tran_id: str = Query(..., min_length=4)):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: bakong_service.check_status(tran_id.strip()))


@portal_router.get("/api/payments/stream/{tran_id}")
async def stream_payment_status(tran_id: str, request: Request):
    """Real-time Server-Sent Events stream polling Bakong Open API for instant checkout updates."""
    clean_id = tran_id.strip()

    async def event_generator():
        loop = asyncio.get_running_loop()
        while True:
            if await request.is_disconnected():
                break
            try:
                res = await loop.run_in_executor(None, lambda: bakong_service.check_status(clean_id))
            except Exception as exc:
                res = {"success": False, "paid": False, "status": "ERROR", "message": str(exc)}

            yield f"event: status\ndata: {json.dumps(res, ensure_ascii=False)}\n\n"

            if res.get("paid") or res.get("status") in ("EXPIRED", "NOT_FOUND"):
                break

            await asyncio.sleep(2.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@portal_router.get("/api/my/orders")
async def get_my_orders(request: Request):
    """Return VIP orders & license keys belonging to the currently logged-in Google user."""
    user = _get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in with Google first")
    orders = bakong_service.list_user_orders(user["user_id"], user["email"])
    return {"orders": orders}


@portal_router.post("/api/license/verify")
async def verify_license_key(payload: Dict[str, Any] = Body(...)):
    """Verify whether a license key is valid and not expired for a specific HWID."""
    from datetime import datetime
    hwid = str(payload.get("hwid", "")).strip().upper()
    key = str(payload.get("key", "")).strip().upper()
    if not is_valid_hwid(hwid):
        raise HTTPException(status_code=400, detail="Invalid HWID format (TK-XXXX-XXXX-XXXX)")
    parts = key.split("-")
    if len(parts) != 4 or parts[0] != "TK":
        return {"valid": False, "success": False, "message": "Invalid key format"}
    _, tier, expiry, sig = parts
    expected_sig = sign_license(hwid, tier, expiry)
    if not hmac.compare_digest(sig, expected_sig):
        return {"valid": False, "success": False, "message": "Key signature mismatch for this HWID"}

    if expiry in ("LIFETIME", "PERMANENT"):
        return {
            "valid": True,
            "success": True,
            "active": True,
            "hwid": hwid,
            "tier": tier,
            "expires_at": "LIFETIME",
            "days_remaining": "Lifetime",
            "message": "License Key ត្រឹមត្រូវ និងសកម្ម (Active Lifetime)",
        }

    try:
        exp_dt = datetime.strptime(expiry, "%Y%m%d")
        days_left = (exp_dt - datetime.now()).days + 1
        exp_fmt = exp_dt.strftime("%Y-%m-%d")
    except Exception:
        return {"valid": False, "success": False, "message": "Invalid expiry date in key"}

    if days_left < 0:
        return {
            "valid": False,
            "success": False,
            "active": False,
            "hwid": hwid,
            "tier": tier,
            "expires_at": exp_fmt,
            "days_remaining": 0,
            "message": f"License Key បានផុតកំណត់នៅថ្ងៃ {exp_fmt} (Expired)",
        }

    return {
        "valid": True,
        "success": True,
        "active": True,
        "hwid": hwid,
        "tier": tier,
        "expires_at": exp_fmt,
        "days_remaining": days_left,
        "message": f"License Key ត្រឹមត្រូវ និងសកម្ម (នៅសល់ {days_left} ថ្ងៃ)",
    }


@app.post("/api/license/activate")
async def activate_license_portal(payload: Dict[str, Any] = Body(...)):
    """Portal alias for /api/license/verify."""
    return await verify_license_key(payload)


# ─── Admin Endpoints (ADMIN_SECRET or Admin Google Account) ──────────────────

@portal_router.get("/api/admin/overview")
async def admin_overview(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    x_admin_secret: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
):
    _require_admin(request, x_admin_secret, authorization)
    return {
        "stats": bakong_service.get_system_stats(),
        "orders": bakong_service.list_orders(limit=limit),
        "users": bakong_service.list_users(limit=limit),
    }


@portal_router.get("/api/admin/orders")
async def admin_list_orders(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    x_admin_secret: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
):
    _require_admin(request, x_admin_secret, authorization)
    return {"orders": bakong_service.list_orders(limit=limit)}


@portal_router.get("/api/admin/users")
async def admin_list_users(
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    x_admin_secret: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
):
    _require_admin(request, x_admin_secret, authorization)
    return {"users": bakong_service.list_users(limit=limit)}


@portal_router.post("/api/admin/generate-key")
async def admin_generate_key(
    request: Request,
    payload: Dict[str, Any] = Body(...),
    x_admin_secret: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
):
    _require_admin(request, x_admin_secret, authorization)
    hwid = str(payload.get("hwid", "")).strip().upper()
    if not is_valid_hwid(hwid):
        raise HTTPException(status_code=400, detail="Invalid HWID format")
    days = int(payload.get("days", 30))
    tier = str(payload.get("tier", "VIP")).strip().upper() or "VIP"
    key = generate_key(hwid=hwid, days=days, tier=tier)
    return {"success": True, "hwid": hwid, "days": days, "tier": tier, "key": key}


@portal_router.post("/api/admin/simulate")
async def admin_simulate_paid(
    request: Request,
    payload: Dict[str, Any] = Body(...),
    x_admin_secret: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
):
    _require_admin(request, x_admin_secret, authorization)
    tran_id = str(payload.get("tran_id", "")).strip()
    if not tran_id:
        raise HTTPException(status_code=400, detail="tran_id is required")
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: bakong_service.simulate_paid(tran_id))


app.include_router(portal_router)
app.mount("/portal-static", StaticFiles(directory=str(PORTAL_STATIC_DIR)), name="portal_static")


@app.get("/")
async def serve_portal_home():
    index_path = PORTAL_STATIC_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"message": "Taikry-Movies VIP License Portal API is running."}


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
