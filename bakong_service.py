"""
Bakong Open API (KHQR) + Subscription Plans & License Store Service.

Supports:
1. Generating genuine EMVCo KHQR payloads and 32-char MD5 hashes via `bakong-khqr`.
2. Generating crisp local SVG QR data URIs via `qrcode` (no external QR image dependency).
3. Real-time transaction verification against NBC Bakong Open API (`/v1/check_transaction_by_md5`)
   or a configured Bakong relay URL (`BAKONG_BASE_URL`).
4. Retaining ABA PayWay as a selectable fallback/alternative payment provider.
5. Thread-safe SQLite persistence for subscription orders and issued VIP license keys.
6. Telegram admin alerts on confirmed payment.
"""

import os
import sys
import io
import re
import json
import time
import base64
import hmac
import hashlib
import secrets
import sqlite3
import threading
import logging
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Any, List, Optional


def _load_local_env() -> None:
    env_path = Path(__file__).resolve().parent / ".env"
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


_load_local_env()

import requests
import qrcode
import qrcode.image.svg

try:
    from bakong_khqr import KHQR
    _BAKONG_SDK_AVAILABLE = True
except Exception:
    KHQR = None
    _BAKONG_SDK_AVAILABLE = False

from license_service import generate_key, license_service, is_valid_hwid
from update_service import load_config, save_config

logger = logging.getLogger(__name__)


def get_runtime_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


DEFAULT_PLANS: List[Dict[str, Any]] = [
    {
        "days": 30,
        "code": "monthly",
        "name": "VIP 30 ថ្ងៃ (1 ខែ)",
        "name_en": "VIP 30 Days",
        "badge": "ពេញនិយម",
        "badge_type": "popular",
        "price_usd": 5.00,
        "period_label": "/ ខែ",
        "features": [
            "ដោះសោរគ្រប់ Platform ទាំងអស់ (Hongguo, DramaBox, iQIYI, WeTV, KissKH, Youku, Bilibili)",
            "ទាញយក Full VIP គ្មានដែនកំណត់",
            "ល្បឿនលឿន Max Turbo 8 Threads"
        ],
    },
    {
        "days": 365,
        "code": "yearly",
        "name": "VIP ១ ឆ្នាំ (365 ថ្ងៃ)",
        "name_en": "VIP 1 Year",
        "badge": "ចំណេញ 50%",
        "badge_type": "best-value",
        "price_usd": 30.00,
        "period_label": "/ ឆ្នាំ",
        "features": [
            "រួមបញ្ចូលគ្រប់មុខងារ VIP ទាំងអស់",
            "Khmer AI Subtitle & AI Dubbing",
            "ទទួល Update ឥតគិតថ្លៃ ១ ឆ្នាំពេញ"
        ],
    },
    {
        "days": 0,
        "code": "lifetime",
        "name": "VIP អចិន្ត្រៃយ៍ (Lifetime)",
        "name_en": "VIP Lifetime",
        "badge": "មួយជីវិត",
        "badge_type": "lifetime",
        "price_usd": 50.00,
        "period_label": "/ រហូត",
        "features": [
            "ប្រើរហូត មិនបាច់បង់ប្រចាំខែ",
            "អាទិភាព Support ខ្ពស់បំផុត ២៤/៧",
            "ទទួលបាន Feature ថ្មីៗមុនគេរហូត"
        ],
    },
]


def render_qr_svg_data_uri(qr_data: str) -> str:
    """Render a crisp inline SVG data URI for a QR payload without needing Pillow."""
    factory = qrcode.image.svg.SvgPathImage
    img = qrcode.make(qr_data, image_factory=factory, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def _env_or_cfg(env_key: str, cfg: Dict[str, Any], cfg_key: str, default: str = "") -> str:
    val = os.getenv(env_key)
    if val is not None and str(val).strip() != "":
        return str(val).strip()
    raw = cfg.get(cfg_key, default)
    return str(raw).strip() if raw is not None else default


class BakongSubscriptionService:
    """Manages subscription plans, Bakong Open API KHQR payments, ABA PayWay fallback, and license issuance."""

    def __init__(self):
        self._lock = threading.Lock()
        db_env = os.getenv("PORTAL_DB_PATH", "").strip()
        self.db_path = Path(db_env) if db_env else (get_runtime_base_dir() / "payments.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS subscription_orders (
                        tran_id TEXT PRIMARY KEY,
                        md5 TEXT,
                        provider TEXT NOT NULL,
                        hwid TEXT NOT NULL,
                        plan_days INTEGER NOT NULL,
                        plan_name TEXT NOT NULL,
                        amount REAL NOT NULL,
                        currency TEXT NOT NULL,
                        qr_string TEXT NOT NULL,
                        deeplink TEXT DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'PENDING',
                        paid INTEGER NOT NULL DEFAULT 0,
                        license_key TEXT DEFAULT '',
                        expires_at TEXT DEFAULT '',
                        expiry_preview TEXT DEFAULT '',
                        bakong_tx_hash TEXT DEFAULT '',
                        from_account_id TEXT DEFAULT '',
                        auto_activate INTEGER NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL,
                        completed_at TEXT DEFAULT '',
                        last_error TEXT DEFAULT '',
                        user_id TEXT DEFAULT '',
                        user_email TEXT DEFAULT ''
                    )
                    """
                )
                # Safe migration for existing DBs
                existing_cols = {
                    row[1] for row in conn.execute("PRAGMA table_info(subscription_orders)").fetchall()
                }
                if "user_id" not in existing_cols:
                    conn.execute("ALTER TABLE subscription_orders ADD COLUMN user_id TEXT DEFAULT ''")
                if "user_email" not in existing_cols:
                    conn.execute("ALTER TABLE subscription_orders ADD COLUMN user_email TEXT DEFAULT ''")

                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        user_id TEXT PRIMARY KEY,
                        google_sub TEXT UNIQUE,
                        telegram_id TEXT UNIQUE,
                        username TEXT DEFAULT '',
                        auth_provider TEXT NOT NULL DEFAULT 'google',
                        email TEXT NOT NULL DEFAULT '',
                        password_hash TEXT DEFAULT '',
                        name TEXT DEFAULT '',
                        picture TEXT DEFAULT '',
                        role TEXT NOT NULL DEFAULT 'user',
                        login_count INTEGER NOT NULL DEFAULT 1,
                        created_at REAL NOT NULL,
                        last_login_at REAL NOT NULL
                    )
                    """
                )
                user_cols = {
                    row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()
                }
                if "telegram_id" not in user_cols:
                    conn.execute("ALTER TABLE users ADD COLUMN telegram_id TEXT")
                if "username" not in user_cols:
                    conn.execute("ALTER TABLE users ADD COLUMN username TEXT DEFAULT ''")
                if "auth_provider" not in user_cols:
                    conn.execute("ALTER TABLE users ADD COLUMN auth_provider TEXT NOT NULL DEFAULT 'google'")
                if "password_hash" not in user_cols:
                    conn.execute("ALTER TABLE users ADD COLUMN password_hash TEXT DEFAULT ''")
                conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_telegram_id ON users(telegram_id)")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS visitor_sessions (
                        session_id TEXT PRIMARY KEY,
                        user_id TEXT DEFAULT '',
                        last_seen REAL NOT NULL,
                        first_seen REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS site_counters (
                        key TEXT PRIMARY KEY,
                        value INTEGER NOT NULL DEFAULT 0
                    )
                    """
                )
                conn.execute("INSERT OR IGNORE INTO site_counters (key, value) VALUES ('total_visits', 0)")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS trial_claims (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        hwid TEXT NOT NULL UNIQUE,
                        user_id TEXT DEFAULT '',
                        user_email TEXT DEFAULT '',
                        client_ip TEXT DEFAULT '',
                        license_key TEXT NOT NULL,
                        expires_at TEXT NOT NULL,
                        created_at REAL NOT NULL
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_trial_user ON trial_claims(user_id)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_md5 ON subscription_orders(md5)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_hwid ON subscription_orders(hwid)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_user ON subscription_orders(user_id)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_visitors_seen ON visitor_sessions(last_seen)")
                conn.commit()

    def _load_settings(self) -> Dict[str, Any]:
        cfg = load_config()
        # Bakong Open API settings (env vars take precedence for Render cloud hosting)
        bakong_token = _env_or_cfg("BAKONG_API_TOKEN", cfg, "bakong_token", "") or _env_or_cfg("BAKONG_TOKEN", cfg, "bakong_token", "")
        bakong_account_id = _env_or_cfg("BAKONG_ACCOUNT_ID", cfg, "bakong_account_id", "")
        bakong_merchant_name = _env_or_cfg("BAKONG_MERCHANT_NAME", cfg, "bakong_merchant_name", "ZYROX AI")
        bakong_merchant_city = _env_or_cfg("BAKONG_MERCHANT_CITY", cfg, "bakong_merchant_city", "Phnom Penh")
        bakong_phone = _env_or_cfg("BAKONG_PHONE_NUMBER", cfg, "bakong_phone_number", "85512345678")
        bakong_store_label = _env_or_cfg("BAKONG_STORE_LABEL", cfg, "bakong_store_label", bakong_merchant_name)
        bakong_currency = (
            _env_or_cfg("BAKONG_CURRENCY", cfg, "bakong_currency", "")
            or _env_or_cfg("PAYMENT_DEFAULT_CURRENCY", cfg, "bakong_currency", "USD")
        ).upper()
        if bakong_currency not in ("USD", "KHR"):
            bakong_currency = "USD"
        try:
            khr_rate = float(_env_or_cfg("BAKONG_KHR_RATE", cfg, "bakong_khr_rate", "4000") or "4000")
        except ValueError:
            khr_rate = 4000.0
        raw_bakong_url = (
            _env_or_cfg("BAKONG_API_URL", cfg, "bakong_base_url", "")
            or _env_or_cfg("BAKONG_BASE_URL", cfg, "bakong_base_url", "")
        ).rstrip("/")
        # Only use custom relay mode when pointing to a non-NBC domain; official NBC uses KHQR default (/v1)
        if raw_bakong_url in ("", "https://api-bakong.nbc.gov.kh", "https://api-bakong.nbc.gov.kh/v1"):
            bakong_base_url = ""
        else:
            bakong_base_url = raw_bakong_url
        default_provider = _env_or_cfg("PAYMENT_PROVIDER", cfg, "payment_provider", "bakong").lower()

        # ABA PayWay fallback settings
        aba_merchant_id = _env_or_cfg("ABA_PAYWAY_MERCHANT_ID", cfg, "aba_payway_merchant_id", "")
        aba_api_key = _env_or_cfg("ABA_PAYWAY_API_KEY", cfg, "aba_payway_api_key", "")
        sandbox_env = os.getenv("ABA_PAYWAY_SANDBOX")
        if sandbox_env is not None:
            aba_sandbox = sandbox_env.strip().lower() in ("1", "true", "yes")
        else:
            aba_sandbox = bool(cfg.get("aba_payway_sandbox", False))
        aba_api_url = cfg.get(
            "aba_payway_api_url",
            "https://checkout-sandbox.payway.com.kh/api/payment-gateway/v1/payments/"
            if aba_sandbox
            else "https://checkout.payway.com.kh/api/payment-gateway/v1/payments/",
        )

        # Pricing (USD base)
        raw_pricing = cfg.get("aba_payway_pricing", {}) if isinstance(cfg.get("aba_payway_pricing"), dict) else {}
        pricing = {
            "30": float(os.getenv("PLAN_PRICE_30", raw_pricing.get("30", 5.00))),
            "365": float(os.getenv("PLAN_PRICE_365", raw_pricing.get("365", 30.00))),
            "0": float(os.getenv("PLAN_PRICE_0", raw_pricing.get("0", 50.00))),
        }

        sim_env = os.getenv("ENABLE_SANDBOX_SIMULATE")
        if sim_env is not None:
            enable_simulate = sim_env.strip().lower() in ("1", "true", "yes")
        else:
            # Allow simulate locally in desktop/sandbox mode, disable by default in Render portal mode
            portal_mode = os.getenv("PORTAL_MODE", "").strip().lower() in ("1", "true", "yes")
            enable_simulate = not portal_mode

        return {
            "bakong_token": bakong_token,
            "bakong_account_id": bakong_account_id,
            "bakong_merchant_name": bakong_merchant_name[:25] or "TAIKRY MOVIES",
            "bakong_merchant_city": bakong_merchant_city[:15] or "Phnom Penh",
            "bakong_phone_number": bakong_phone,
            "bakong_store_label": bakong_store_label[:25] or "Taikry VIP",
            "bakong_currency": bakong_currency,
            "bakong_khr_rate": khr_rate,
            "bakong_base_url": bakong_base_url,
            "default_provider": default_provider,
            "aba_merchant_id": aba_merchant_id,
            "aba_api_key": aba_api_key,
            "aba_sandbox": aba_sandbox,
            "aba_api_url": aba_api_url,
            "pricing": pricing,
            "enable_simulate": enable_simulate,
        }

    def get_plans(self) -> List[Dict[str, Any]]:
        s = self._load_settings()
        pricing = s["pricing"]
        currency = s["bakong_currency"]
        khr_rate = s["bakong_khr_rate"]
        plans = []
        for p in DEFAULT_PLANS:
            usd_val = float(pricing.get(str(p["days"]), p["price_usd"]))
            display_amount = round(usd_val * khr_rate) if currency == "KHR" else round(usd_val, 2)
            plans.append({
                **p,
                "price_usd": round(usd_val, 2),
                "amount": display_amount,
                "currency": currency,
            })
        return plans

    def get_public_config(self) -> Dict[str, Any]:
        s = self._load_settings()
        bakong_ready = bool(_BAKONG_SDK_AVAILABLE and s["bakong_account_id"] and s["bakong_token"])
        aba_ready = bool(s["aba_merchant_id"] and s["aba_api_key"])
        tok = s["bakong_token"]
        ak = s["aba_api_key"]
        return {
            "bakong": {
                "enabled": bakong_ready,
                "has_account": bool(s["bakong_account_id"]),
                "has_token": bool(tok),
                "account_id": s["bakong_account_id"],
                "merchant_name": s["bakong_merchant_name"],
                "merchant_city": s["bakong_merchant_city"],
                "currency": s["bakong_currency"],
                "khr_rate": s["bakong_khr_rate"],
                "base_url": s["bakong_base_url"] or "https://api-bakong.nbc.gov.kh/v1",
                "token_masked": f"{tok[:6]}...{tok[-4:]}" if len(tok) > 12 else ("Set" if tok else ""),
            },
            "aba_payway": {
                "enabled": aba_ready,
                "has_credentials": aba_ready,
                "merchant_id": s["aba_merchant_id"],
                "is_sandbox": s["aba_sandbox"],
                "api_key_masked": f"{ak[:4]}...{ak[-4:]}" if len(ak) > 8 else ("Set" if ak else ""),
            },
            "primary_provider": "bakong" if (bakong_ready or s["bakong_account_id"]) else ("aba_payway" if aba_ready else "bakong"),
            "pricing": s["pricing"],
            "plans": self.get_plans(),
            "enable_simulate": s["enable_simulate"],
        }

    def save_settings(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Persist Bakong Open API, ABA PayWay, and pricing settings to config.json."""
        cfg = load_config()
        updates: Dict[str, Any] = {}

        if "bakong_account_id" in payload:
            updates["bakong_account_id"] = str(payload["bakong_account_id"]).strip()
        if "bakong_token" in payload:
            tok = str(payload["bakong_token"]).strip()
            if tok and tok != "KEEP":
                updates["bakong_token"] = tok
        if "bakong_merchant_name" in payload:
            updates["bakong_merchant_name"] = str(payload["bakong_merchant_name"]).strip() or "TAIKRY MOVIES"
        if "bakong_merchant_city" in payload:
            updates["bakong_merchant_city"] = str(payload["bakong_merchant_city"]).strip() or "Phnom Penh"
        if "bakong_phone_number" in payload:
            updates["bakong_phone_number"] = str(payload["bakong_phone_number"]).strip()
        if "bakong_currency" in payload:
            cur = str(payload["bakong_currency"]).strip().upper()
            if cur in ("USD", "KHR"):
                updates["bakong_currency"] = cur
        if "bakong_base_url" in payload:
            updates["bakong_base_url"] = str(payload["bakong_base_url"]).strip()

        if "merchant_id" in payload:
            updates["aba_payway_merchant_id"] = str(payload["merchant_id"]).strip()
        if "api_key" in payload:
            ak = str(payload["api_key"]).strip()
            if ak and ak != "KEEP":
                updates["aba_payway_api_key"] = ak
        if "is_sandbox" in payload:
            updates["aba_payway_sandbox"] = bool(payload["is_sandbox"])
        if isinstance(payload.get("pricing"), dict):
            updates["aba_payway_pricing"] = {
                "30": float(payload["pricing"].get("30", cfg.get("aba_payway_pricing", {}).get("30", 5.0))),
                "365": float(payload["pricing"].get("365", cfg.get("aba_payway_pricing", {}).get("365", 30.0))),
                "0": float(payload["pricing"].get("0", cfg.get("aba_payway_pricing", {}).get("0", 50.0))),
            }

        save_config(updates)
        return self.get_public_config()

    def _make_khqr_client(self, s: Dict[str, Any]) -> Any:
        if not _BAKONG_SDK_AVAILABLE or KHQR is None:
            raise RuntimeError("bakong-khqr SDK is not installed")
        kwargs: Dict[str, Any] = {}
        if s["bakong_token"]:
            kwargs["token"] = s["bakong_token"]
        if s["bakong_base_url"]:
            kwargs["base_url"] = s["bakong_base_url"]
        return KHQR(**kwargs)

    def create_payment(
        self,
        hwid: str,
        plan_days: int,
        provider: Optional[str] = None,
        auto_activate: bool = False,
        require_valid_hwid: bool = False,
        user_id: str = "",
        user_email: str = "",
    ) -> Dict[str, Any]:
        """
        Creates a real-time Bakong KHQR (or ABA PayWay fallback) payment session for a VIP plan.
        """
        s = self._load_settings()
        clean_hwid = (hwid or "").strip().upper()
        if not clean_hwid:
            clean_hwid = license_service.hwid

        if require_valid_hwid and not is_valid_hwid(clean_hwid):
            raise ValueError("ទម្រង់ HWID មិនត្រឹមត្រូវទេ (ត្រូវតែជា TK-XXXX-XXXX-XXXX)")

        plan = next((p for p in self.get_plans() if int(p["days"]) == int(plan_days)), None)
        if not plan:
            raise ValueError(f"Unsupported subscription plan: {plan_days} days")

        plan_name = plan["name"]
        if plan_days == 0:
            expiry_preview = "អចិន្ត្រៃយ៍ (Lifetime Permanent)"
        else:
            expiry_preview = (datetime.now() + timedelta(days=int(plan_days))).strftime("%Y-%m-%d")

        # Resolve provider
        req_provider = (provider or "").strip().lower()
        if req_provider not in ("bakong", "aba_payway"):
            if s["bakong_account_id"] and _BAKONG_SDK_AVAILABLE:
                req_provider = "bakong"
            elif s["aba_merchant_id"] and s["aba_api_key"]:
                req_provider = "aba_payway"
            else:
                req_provider = "bakong"

        req_time = datetime.now().strftime("%Y%m%d%H%M%S")
        ts_suffix = f"{int(time.time() * 100) % 1000000:06d}"
        tran_id = f"TK{req_time[2:8]}{ts_suffix}"

        currency = s["bakong_currency"] if req_provider == "bakong" else "USD"
        amount = float(plan["amount"] if currency == plan["currency"] else plan["price_usd"])
        amount_formatted = f"{int(round(amount))}" if currency == "KHR" else f"{amount:.2f}"

        qr_string = ""
        qr_image_url = ""
        md5_hash = ""
        deeplink = ""
        mode_label = "LIVE"
        is_demo = False

        if req_provider == "bakong":
            if _BAKONG_SDK_AVAILABLE and s["bakong_account_id"]:
                khqr = self._make_khqr_client(s)
                qr_res = khqr.create_qr(
                    amount=float(amount_formatted),
                    account_id=s["bakong_account_id"],
                    merchant_name=s["bakong_merchant_name"],
                    merchant_city=s["bakong_merchant_city"],
                    currency=currency,
                    store_label=s["bakong_store_label"],
                    phone_number=s["bakong_phone_number"] or None,
                    bill_number=tran_id,
                    terminal_label="WEB",
                    static=False,
                )
                qr_string = str(qr_res)
                md5_hash = getattr(qr_res, "md5", None) or khqr.generate_md5(qr_string)
                mode_label = "LIVE" if s["bakong_token"] else "QR_ONLY_NO_TOKEN"
                is_demo = not bool(s["bakong_token"])

                # Optional Bakong deeplink (non-fatal if token not configured or network slow)
                if s["bakong_token"] and os.getenv("BAKONG_ENABLE_DEEPLINK", "").lower() in ("1", "true"):
                    try:
                        dl = khqr.generate_deeplink(
                            qr_string,
                            appName="Taikry Movies VIP",
                            appDeepLinkCallback=os.getenv("PORTAL_PUBLIC_URL", "https://bakong.nbc.gov.kh"),
                        )
                        if dl:
                            deeplink = dl
                    except Exception as exc:
                        logger.debug(f"[Bakong] Deeplink generation skipped: {exc}")
            else:
                # Demo fallback KHQR when merchant Bakong ID is not configured yet
                qr_string = (
                    f"00020101021229380016bakong_demo_mode0114{tran_id}"
                    f"5204599953038405404{amount_formatted}5802KH5913TAIKRY MOVIES"
                    f"6010PHNOM PENH62240108{tran_id}0708TAIKRYAI6304DEMO"
                )
                md5_hash = hashlib.md5(qr_string.encode("utf-8")).hexdigest()
                mode_label = "DEMO"
                is_demo = True
        else:
            # ABA PayWay provider
            currency = "USD"
            amount = float(plan["price_usd"])
            amount_formatted = f"{amount:.2f}"
            is_demo = not bool(s["aba_merchant_id"] and s["aba_api_key"])
            mode_label = "SANDBOX" if s["aba_sandbox"] else ("LIVE" if not is_demo else "DEMO")
            if s["aba_merchant_id"] and s["aba_api_key"]:
                try:
                    items_obj = [{
                        "name": f"Taikry Downloader {plan_name}",
                        "quantity": "1",
                        "price": amount_formatted,
                    }]
                    items_b64 = base64.b64encode(json.dumps(items_obj).encode("utf-8")).decode("utf-8")
                    hash_source = (
                        f"{req_time}{s['aba_merchant_id']}{tran_id}{amount_formatted}"
                        f"{items_b64}0.00VIPUserTKadmin@taikry.com012345678purchaserequest_qr"
                        f"http://127.0.0.1:8899/http://127.0.0.1:8899/http://127.0.0.1:8899/"
                    )
                    sig = hmac.new(
                        s["aba_api_key"].encode("utf-8"),
                        hash_source.encode("utf-8"),
                        hashlib.sha512,
                    ).digest()
                    hash_val = base64.b64encode(sig).decode("utf-8")
                    payload = {
                        "req_time": req_time,
                        "merchant_id": s["aba_merchant_id"],
                        "tran_id": tran_id,
                        "amount": amount_formatted,
                        "items": items_b64,
                        "shipping": "0.00",
                        "firstname": "VIP",
                        "lastname": "User",
                        "email": "admin@taikry.com",
                        "phone": "012345678",
                        "type": "purchase",
                        "payment_option": "request_qr",
                        "return_url": "http://127.0.0.1:8899/",
                        "cancel_url": "http://127.0.0.1:8899/",
                        "continue_success_url": "http://127.0.0.1:8899/",
                        "hash": hash_val,
                    }
                    resp = requests.post(f"{s['aba_api_url']}purchase", data=payload, timeout=12)
                    if resp.status_code == 200:
                        r_json = resp.json()
                        qr_string = r_json.get("qrString") or r_json.get("qr_string", "")
                        qr_image_url = r_json.get("qrImage") or r_json.get("qr_image", "")
                except Exception as exc:
                    logger.warning(f"[PayWay] Purchase API exception: {exc}")

            if not qr_string:
                qr_string = (
                    f"00020101021229380016abaa_payway_api0114{tran_id}"
                    f"5204599953038405404{amount_formatted}5802KH5915TAIKRY MOVIES"
                    f"6010PHNOM PENH62240108{tran_id}0708TAIKRYAI6304ABCD"
                )
            md5_hash = hashlib.md5(qr_string.encode("utf-8")).hexdigest()

        if not qr_image_url:
            qr_image_url = render_qr_svg_data_uri(qr_string)

        now_ts = time.time()
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO subscription_orders (
                        tran_id, md5, provider, hwid, plan_days, plan_name, amount, currency,
                        qr_string, deeplink, status, paid, expiry_preview, auto_activate, created_at,
                        user_id, user_email
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', 0, ?, ?, ?, ?, ?)
                    """,
                    (
                        tran_id,
                        md5_hash,
                        req_provider,
                        clean_hwid,
                        int(plan_days),
                        plan_name,
                        float(amount_formatted),
                        currency,
                        qr_string,
                        deeplink,
                        expiry_preview,
                        1 if auto_activate else 0,
                        now_ts,
                        (user_id or "").strip(),
                        (user_email or "").strip().lower(),
                    ),
                )
                conn.commit()

        return {
            "success": True,
            "provider": req_provider,
            "mode": mode_label,
            "is_demo": is_demo,
            "is_sandbox": s["aba_sandbox"] if req_provider == "aba_payway" else is_demo,
            "tran_id": tran_id,
            "md5": md5_hash,
            "amount": amount_formatted,
            "currency": currency,
            "plan_days": int(plan_days),
            "plan_name": plan_name,
            "expiry_preview": expiry_preview,
            "hwid": clean_hwid,
            "qr_string": qr_string,
            "qr_image_url": qr_image_url,
            "deeplink": deeplink,
            "timeout_seconds": 900,
        }

    def _get_order(self, tran_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM subscription_orders WHERE tran_id = ?", (tran_id,)).fetchone()
            return dict(row) if row else None

    def check_status(self, tran_id: str) -> Dict[str, Any]:
        """Checks real-time payment status via Bakong Open API (`check_transaction_by_md5`) or ABA PayWay."""
        rec = self._get_order(tran_id)
        if not rec:
            return {
                "success": False,
                "paid": False,
                "status": "NOT_FOUND",
                "message": "រកមិនឃើញប្រតិបត្តិការនេះទេ (Transaction not found)",
            }

        if rec.get("paid"):
            return {
                "success": True,
                "paid": True,
                "status": "COMPLETED",
                "provider": rec.get("provider"),
                "key": rec.get("license_key"),
                "expires_at": rec.get("expires_at"),
                "plan_name": rec.get("plan_name"),
                "amount": rec.get("amount"),
                "currency": rec.get("currency"),
                "hwid": rec.get("hwid"),
                "tran_id": tran_id,
                "md5": rec.get("md5"),
            }

        elapsed = time.time() - float(rec.get("created_at", time.time()))
        if elapsed > 900:
            with self._lock:
                with self._connect() as conn:
                    conn.execute(
                        "UPDATE subscription_orders SET status = 'EXPIRED' WHERE tran_id = ? AND paid = 0",
                        (tran_id,),
                    )
                    conn.commit()
            return {
                "success": True,
                "paid": False,
                "status": "EXPIRED",
                "message": "ការទូទាត់ផុតកំណត់ពេល (Payment Expired)",
            }

        s = self._load_settings()
        provider = rec.get("provider", "bakong")
        is_paid = False
        tx_hash = ""
        from_acc = ""
        api_warning = ""

        if provider == "bakong":
            if s["bakong_token"] and _BAKONG_SDK_AVAILABLE and rec.get("md5"):
                try:
                    khqr = self._make_khqr_client(s)
                    tx_data = khqr.get_payment(rec["md5"])
                    if isinstance(tx_data, dict):
                        paid_amt = tx_data.get("amount")
                        paid_cur = str(tx_data.get("currency", rec["currency"])).upper()
                        expected_amt = float(rec["amount"])
                        amt_ok = paid_amt is None or float(paid_amt) + 0.01 >= expected_amt
                        cur_ok = paid_cur == str(rec["currency"]).upper()
                        if amt_ok and cur_ok:
                            is_paid = True
                            tx_hash = str(tx_data.get("hash", ""))
                            from_acc = str(tx_data.get("fromAccountId", ""))
                        else:
                            api_warning = f"Amount/Currency mismatch: got {paid_amt} {paid_cur}"
                except ValueError as exc:
                    api_warning = str(exc)
                    logger.warning(f"[Bakong] check_transaction_by_md5 error for {tran_id}: {exc}")
                except Exception as exc:
                    api_warning = str(exc)
                    logger.warning(f"[Bakong] Unexpected error checking {tran_id}: {exc}")
        elif provider == "aba_payway":
            if s["aba_merchant_id"] and s["aba_api_key"]:
                try:
                    req_time = datetime.now().strftime("%Y%m%d%H%M%S")
                    hash_source = f"{req_time}{s['aba_merchant_id']}{tran_id}"
                    sig = hmac.new(
                        s["aba_api_key"].encode("utf-8"),
                        hash_source.encode("utf-8"),
                        hashlib.sha512,
                    ).digest()
                    payload = {
                        "req_time": req_time,
                        "merchant_id": s["aba_merchant_id"],
                        "tran_id": tran_id,
                        "hash": base64.b64encode(sig).decode("utf-8"),
                    }
                    resp = requests.post(f"{s['aba_api_url']}check-transaction", data=payload, timeout=10)
                    if resp.status_code == 200:
                        data = resp.json()
                        if data.get("status") == 0 or str(data.get("status")) == "0":
                            is_paid = True
                except Exception as exc:
                    api_warning = str(exc)
                    logger.warning(f"[PayWay] check-transaction error: {exc}")

        if api_warning:
            with self._lock:
                with self._connect() as conn:
                    conn.execute(
                        "UPDATE subscription_orders SET last_error = ? WHERE tran_id = ?",
                        (api_warning[:500], tran_id),
                    )
                    conn.commit()

        if is_paid:
            return self._finalize_paid_order(tran_id, tx_hash=tx_hash, from_account_id=from_acc)

        wait_msg = (
            "កំពុងរង់ចាំការស្កេន Bakong KHQR (ABA, ACLEDA, Wing, Bakong)..."
            if provider == "bakong"
            else "កំពុងរង់ចាំការស្កេនពី ABA Mobile App..."
        )
        return {
            "success": True,
            "paid": False,
            "status": "PENDING",
            "provider": provider,
            "message": wait_msg,
            "api_warning": api_warning or None,
        }

    def simulate_paid(self, tran_id: str) -> Dict[str, Any]:
        """Simulates payment approval when sandbox/demo simulation is enabled."""
        s = self._load_settings()
        if not s["enable_simulate"]:
            return {
                "success": False,
                "paid": False,
                "message": "Simulation mode is disabled on this server.",
            }
        rec = self._get_order(tran_id)
        if not rec:
            return {"success": False, "paid": False, "message": "Transaction not found"}
        return self._finalize_paid_order(tran_id, tx_hash="SIMULATED", from_account_id="sandbox@demo")

    def _finalize_paid_order(
        self,
        tran_id: str,
        tx_hash: str = "",
        from_account_id: str = "",
    ) -> Dict[str, Any]:
        """Atomically issues the VIP license key once, optionally activates locally, and notifies Admin."""
        should_notify = False
        with self._lock:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM subscription_orders WHERE tran_id = ?", (tran_id,)).fetchone()
                if not row:
                    return {"success": False, "paid": False, "message": "Transaction not found"}
                rec = dict(row)
                if rec.get("paid"):
                    return {
                        "success": True,
                        "paid": True,
                        "status": "COMPLETED",
                        "provider": rec.get("provider"),
                        "key": rec.get("license_key"),
                        "expires_at": rec.get("expires_at"),
                        "plan_name": rec.get("plan_name"),
                        "amount": rec.get("amount"),
                        "currency": rec.get("currency"),
                        "hwid": rec.get("hwid"),
                        "tran_id": tran_id,
                    }

                hwid = rec["hwid"]
                days = int(rec["plan_days"])
                key = generate_key(hwid=hwid, days=days, tier="VIP")
                expires_at = (
                    "អចិន្ត្រៃយ៍ (Lifetime)"
                    if days == 0
                    else (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")
                )
                completed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                conn.execute(
                    """
                    UPDATE subscription_orders
                    SET paid = 1, status = 'COMPLETED', license_key = ?, expires_at = ?,
                        completed_at = ?, bakong_tx_hash = ?, from_account_id = ?, last_error = ''
                    WHERE tran_id = ?
                    """,
                    (key, expires_at, completed_at, tx_hash, from_account_id, tran_id),
                )
                conn.commit()
                should_notify = True

        # Auto-activate locally only when running inside the customer's desktop app for its own HWID
        auto_activated = False
        if rec.get("auto_activate") and hwid == license_service.hwid:
            try:
                act_res = license_service.activate_key(key)
                auto_activated = bool(act_res.get("success"))
            except Exception as exc:
                logger.warning(f"[Bakong] Local license activation failed: {exc}")

        if should_notify:
            self._send_telegram_sale_alert(rec, key, expires_at, tx_hash, from_account_id, auto_activated)

        return {
            "success": True,
            "paid": True,
            "status": "COMPLETED",
            "provider": rec.get("provider"),
            "key": key,
            "expires_at": expires_at,
            "plan_name": rec.get("plan_name"),
            "amount": rec.get("amount"),
            "currency": rec.get("currency"),
            "hwid": hwid,
            "tran_id": tran_id,
            "auto_activated": auto_activated,
        }

    def _send_telegram_sale_alert(
        self,
        rec: Dict[str, Any],
        key: str,
        expires_at: str,
        tx_hash: str,
        from_account_id: str,
        auto_activated: bool,
    ) -> None:
        try:
            cfg = load_config()
            token = _env_or_cfg("TELEGRAM_BOT_TOKEN", cfg, "telegram_bot_token", "")
            raw_ids = os.getenv("TELEGRAM_ADMIN_IDS", "")
            if raw_ids.strip():
                admin_ids = [int(x.strip()) for x in raw_ids.split(",") if x.strip().lstrip("-").isdigit()]
            else:
                admin_ids = [int(x) for x in cfg.get("telegram_admin_ids", [])]

            if not token or not admin_ids:
                return

            provider_label = "BAKONG KHQR" if rec.get("provider") == "bakong" else "ABA PAYWAY"
            amt = float(rec.get("amount", 0))
            cur = rec.get("currency", "USD")
            amt_str = f"{int(round(amt)):,} KHR" if cur == "KHR" else f"${amt:.2f} USD"
            extra = f"\n🏦 **From:** `{from_account_id}`" if from_account_id else ""
            tx_line = f"\n🔗 **Tx Hash:** `{tx_hash[:18]}...`" if tx_hash else ""
            status_note = (
                "✅ *ប្រព័ន្ធបានដោះសោរ Full VIP លើកុំព្យូទ័រភ្ញៀវដោយស្វ័យប្រវត្តិ!*"
                if auto_activated
                else "✅ *Key ត្រូវបានបង្កើត និងបង្ហាញជូនភ្ញៀវរួចរាល់!*"
            )
            alert_msg = (
                f"💰 **[{provider_label}] បានទទួលការទូទាត់ជោគជ័យ!**\n\n"
                f"👤 **Customer HWID:** `{rec.get('hwid')}`\n"
                f"💵 **ទឹកប្រាក់:** `{amt_str}`\n"
                f"🧾 **Tran ID:** `{rec.get('tran_id')}`{extra}{tx_line}\n"
                f"⏳ **កញ្ចប់:** {rec.get('plan_name')}\n"
                f"📅 **ផុតកំណត់:** `{expires_at}`\n"
                f"────────────────────\n"
                f"🔑 **Key ដែលបានបង្កើត:**\n`{key}`\n"
                f"────────────────────\n"
                f"{status_note}"
            )
            for adm_id in admin_ids:
                requests.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    json={"chat_id": adm_id, "text": alert_msg, "parse_mode": "Markdown"},
                    timeout=8,
                )
        except Exception as exc:
            logger.error(f"[Bakong] Telegram alert failed: {exc}")

    def list_orders(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT tran_id, md5, provider, hwid, plan_days, plan_name, amount, currency,
                       status, paid, license_key, expires_at, from_account_id, user_email,
                       created_at, completed_at, last_error
                FROM subscription_orders
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_user_orders(self, user_id: str, email: str = "", limit: int = 50) -> List[Dict[str, Any]]:
        clean_uid = (user_id or "").strip()
        clean_email = (email or "").strip().lower()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT tran_id, provider, hwid, plan_days, plan_name, amount, currency,
                       status, paid, license_key, expires_at, created_at, completed_at
                FROM subscription_orders
                WHERE (user_id != '' AND user_id = ?) OR (user_email != '' AND user_email = ?)
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (clean_uid, clean_email, int(limit)),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_google_user(
        self,
        google_sub: str,
        email: str,
        name: str = "",
        picture: str = "",
    ) -> Dict[str, Any]:
        """Insert or update a Google-authenticated user and return their profile."""
        clean_sub = google_sub.strip()
        clean_email = email.strip().lower()
        user_id = f"g_{clean_sub}"
        admin_emails = {
            e.strip().lower()
            for e in os.getenv("ADMIN_EMAILS", "").split(",")
            if e.strip()
        }
        role = "admin" if clean_email in admin_emails else "user"
        now_ts = time.time()

        with self._lock:
            with self._connect() as conn:
                existing = conn.execute(
                    "SELECT user_id, role, created_at, login_count FROM users WHERE user_id = ? OR google_sub = ?",
                    (user_id, clean_sub),
                ).fetchone()
                if existing:
                    # Preserve manually promoted admin or re-promote if in ADMIN_EMAILS
                    final_role = "admin" if (role == "admin" or existing["role"] == "admin") else "user"
                    conn.execute(
                        """
                        UPDATE users
                        SET email = ?, name = ?, picture = ?, role = ?,
                            login_count = login_count + 1, last_login_at = ?
                        WHERE user_id = ?
                        """,
                        (clean_email, name.strip(), picture.strip(), final_role, now_ts, existing["user_id"]),
                    )
                    uid = existing["user_id"]
                else:
                    conn.execute(
                        """
                        INSERT INTO users (user_id, google_sub, email, name, picture, role, login_count, created_at, last_login_at)
                        VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                        """,
                        (user_id, clean_sub, clean_email, name.strip(), picture.strip(), role, now_ts, now_ts),
                    )
                    uid = user_id
                conn.commit()
                row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
                return dict(row)

    def upsert_telegram_user(
        self,
        telegram_id: str,
        username: str = "",
        first_name: str = "",
        last_name: str = "",
        photo_url: str = "",
    ) -> Dict[str, Any]:
        """Insert or update a Telegram-authenticated user and return their profile."""
        clean_tg_id = str(telegram_id).strip()
        clean_username = (username or "").strip().lstrip("@")
        full_name = " ".join(p for p in [first_name.strip(), last_name.strip()] if p).strip() or (
            f"@{clean_username}" if clean_username else f"TG-{clean_tg_id}"
        )
        user_id = f"tg_{clean_tg_id}"
        cfg = load_config()
        raw_adm = os.getenv("TELEGRAM_ADMIN_IDS", "")
        if raw_adm.strip():
            adm_ids = {x.strip() for x in raw_adm.split(",") if x.strip()}
        else:
            adm_ids = {str(x).strip() for x in cfg.get("telegram_admin_ids", [])}
        role = "admin" if clean_tg_id in adm_ids else "user"
        now_ts = time.time()

        with self._lock:
            with self._connect() as conn:
                existing = conn.execute(
                    "SELECT user_id, role FROM users WHERE user_id = ? OR telegram_id = ?",
                    (user_id, clean_tg_id),
                ).fetchone()
                if existing:
                    final_role = "admin" if (role == "admin" or existing["role"] == "admin") else "user"
                    conn.execute(
                        """
                        UPDATE users
                        SET username = ?, name = ?, picture = ?, role = ?, auth_provider = 'telegram',
                            login_count = login_count + 1, last_login_at = ?
                        WHERE user_id = ?
                        """,
                        (clean_username, full_name, photo_url.strip(), final_role, now_ts, existing["user_id"]),
                    )
                    uid = existing["user_id"]
                else:
                    conn.execute(
                        """
                        INSERT INTO users (
                            user_id, telegram_id, username, auth_provider, email, name, picture,
                            role, login_count, created_at, last_login_at
                        )
                        VALUES (?, ?, ?, 'telegram', '', ?, ?, ?, 1, ?, ?)
                        """,
                        (user_id, clean_tg_id, clean_username, full_name, photo_url.strip(), role, now_ts, now_ts),
                    )
                    uid = user_id
                conn.commit()
                row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
                return dict(row)

    @staticmethod
    def _hash_password(password: str) -> str:
        salt = secrets.token_bytes(16)
        dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return f"scrypt$16384$8$1${salt.hex()}${dk.hex()}"

    @staticmethod
    def _verify_password(password: str, stored: str) -> bool:
        try:
            parts = (stored or "").split("$")
            if len(parts) != 6 or parts[0] != "scrypt":
                return False
            _, n_s, r_s, p_s, salt_hex, dk_hex = parts
            salt = bytes.fromhex(salt_hex)
            expected = bytes.fromhex(dk_hex)
            dk = hashlib.scrypt(
                password.encode("utf-8"),
                salt=salt,
                n=int(n_s),
                r=int(r_s),
                p=int(p_s),
                dklen=len(expected),
            )
            return hmac.compare_digest(dk, expected)
        except Exception:
            return False

    def register_email_user(self, email: str, password: str, name: str = "") -> Dict[str, Any]:
        """Register a new website user with email & scrypt-hashed password."""
        clean_email = (email or "").strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", clean_email):
            raise ValueError("ទម្រង់ Email មិនត្រឹមត្រូវទេ (Invalid email address)")
        if not password or len(password) < 6:
            raise ValueError("ពាក្យសម្ងាត់ត្រូវតែមានយ៉ាងតិច ៦ តួអក្សរ (Password min 6 characters)")

        clean_name = (name or "").strip()[:80] or clean_email.split("@")[0]
        admin_emails = {
            e.strip().lower()
            for e in os.getenv("ADMIN_EMAILS", "").split(",")
            if e.strip()
        }
        role = "admin" if clean_email in admin_emails else "user"
        now_ts = time.time()
        pw_hash = self._hash_password(password)
        user_id = f"em_{secrets.token_hex(12)}"

        with self._lock:
            with self._connect() as conn:
                exists = conn.execute(
                    "SELECT user_id FROM users WHERE LOWER(email) = ? AND auth_provider = 'email'",
                    (clean_email,),
                ).fetchone()
                if exists:
                    raise ValueError("Email នេះបានចុះឈ្មោះរួចហើយ (Email already registered)")
                conn.execute(
                    """
                    INSERT INTO users (
                        user_id, auth_provider, email, password_hash, name, picture,
                        role, login_count, created_at, last_login_at
                    )
                    VALUES (?, 'email', ?, ?, ?, '', ?, 1, ?, ?)
                    """,
                    (user_id, clean_email, pw_hash, clean_name, role, now_ts, now_ts),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
                return dict(row)

    def authenticate_email_user(self, email: str, password: str) -> Optional[Dict[str, Any]]:
        """Verify email & password and update login metadata."""
        clean_email = (email or "").strip().lower()
        if not clean_email or not password:
            return None
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT * FROM users WHERE LOWER(email) = ? AND auth_provider = 'email'",
                    (clean_email,),
                ).fetchone()
                if not row:
                    return None
                rec = dict(row)
                if not self._verify_password(password, rec.get("password_hash", "")):
                    return None
                now_ts = time.time()
                conn.execute(
                    "UPDATE users SET login_count = login_count + 1, last_login_at = ? WHERE user_id = ?",
                    (now_ts, rec["user_id"]),
                )
                conn.commit()
                updated = conn.execute("SELECT * FROM users WHERE user_id = ?", (rec["user_id"],)).fetchone()
                return dict(updated)

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        if not user_id:
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id.strip(),)).fetchone()
            return dict(row) if row else None

    def list_users(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT user_id, auth_provider, email, telegram_id, username, name, picture,
                       role, login_count, created_at, last_login_at
                FROM users
                ORDER BY last_login_at DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]

    def record_visit(self, session_id: str, user_id: str = "", count_pageview: bool = False) -> Dict[str, Any]:
        """Update sliding-window active online user count and optional page-view counter."""
        clean_sid = (session_id or "").strip()[:80]
        now_ts = time.time()
        stale_cutoff = now_ts - 86400  # prune 24h old visitor sessions
        with self._lock:
            with self._connect() as conn:
                if clean_sid:
                    conn.execute(
                        """
                        INSERT INTO visitor_sessions (session_id, user_id, last_seen, first_seen)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(session_id) DO UPDATE SET
                            last_seen = excluded.last_seen,
                            user_id = CASE WHEN excluded.user_id != '' THEN excluded.user_id ELSE visitor_sessions.user_id END
                        """,
                        (clean_sid, (user_id or "").strip(), now_ts, now_ts),
                    )
                if count_pageview:
                    conn.execute(
                        "UPDATE site_counters SET value = value + 1 WHERE key = 'total_visits'"
                    )
                conn.execute("DELETE FROM visitor_sessions WHERE last_seen < ?", (stale_cutoff,))
                conn.commit()
        return self.get_system_stats()

    def get_system_stats(self) -> Dict[str, Any]:
        """Return real-time online users, registered users, visits, and license sales counters."""
        now_ts = time.time()
        online_cutoff = now_ts - 300  # Active in last 5 minutes
        with self._connect() as conn:
            online_users = conn.execute(
                "SELECT COUNT(*) FROM visitor_sessions WHERE last_seen >= ?",
                (online_cutoff,),
            ).fetchone()[0]
            total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            visits_row = conn.execute(
                "SELECT value FROM site_counters WHERE key = 'total_visits'"
            ).fetchone()
            total_visits = int(visits_row[0]) if visits_row else 0
            orders_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_orders,
                    SUM(CASE WHEN paid = 1 THEN 1 ELSE 0 END) AS paid_orders,
                    COALESCE(SUM(CASE WHEN paid = 1 AND currency = 'USD' THEN amount ELSE 0 END), 0) AS revenue_usd,
                    COALESCE(SUM(CASE WHEN paid = 1 AND currency = 'KHR' THEN amount ELSE 0 END), 0) AS revenue_khr
                FROM subscription_orders
                """
            ).fetchone()
            trial_claims = conn.execute("SELECT COUNT(*) FROM trial_claims").fetchone()[0]
            return {
                "online_users": int(online_users),
                "total_users": int(total_users),
                "total_visits": total_visits,
                "total_orders": int(orders_row["total_orders"] or 0),
                "paid_orders": int(orders_row["paid_orders"] or 0),
                "trial_claims": int(trial_claims),
                "revenue_usd": round(float(orders_row["revenue_usd"] or 0.0), 2),
                "revenue_khr": int(round(float(orders_row["revenue_khr"] or 0))),
            }

    def check_trial_eligibility(self, hwid: str) -> Dict[str, Any]:
        clean_hwid = (hwid or "").strip().upper()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT hwid, expires_at, created_at FROM trial_claims WHERE hwid = ?",
                (clean_hwid,),
            ).fetchone()
            if row:
                return {
                    "eligible": False,
                    "hwid": clean_hwid,
                    "expires_at": row["expires_at"],
                    "message": "កុំព្យូទ័រនេះបានប្រើ Free Trial 3 ថ្ងៃរួចហើយ",
                }
            return {"eligible": True, "hwid": clean_hwid, "days": 3}

    def claim_free_trial(
        self,
        hwid: str,
        user_id: str = "",
        user_email: str = "",
        client_ip: str = "",
    ) -> Dict[str, Any]:
        """Issue a one-time free 3-day TRIAL license key per HWID (and per user account)."""
        clean_hwid = (hwid or "").strip().upper()
        if not is_valid_hwid(clean_hwid):
            raise ValueError("ទម្រង់ HWID មិនត្រឹមត្រូវទេ (ត្រូវតែជា TK-XXXX-XXXX-XXXX)")

        clean_uid = (user_id or "").strip()
        clean_email = (user_email or "").strip().lower()
        now_ts = time.time()

        with self._lock:
            with self._connect() as conn:
                by_hwid = conn.execute(
                    "SELECT license_key, expires_at FROM trial_claims WHERE hwid = ?",
                    (clean_hwid,),
                ).fetchone()
                if by_hwid:
                    raise ValueError(
                        "កុំព្យូទ័រនេះ (HWID) បានទទួល Free Trial 3 ថ្ងៃរួចហើយ! សូមជ្រើសរើសកញ្ចប់ VIP ដើម្បីបន្តប្រើប្រាស់។"
                    )
                if clean_uid:
                    by_user = conn.execute(
                        "SELECT hwid FROM trial_claims WHERE user_id = ?",
                        (clean_uid,),
                    ).fetchone()
                    if by_user:
                        raise ValueError(
                            "គណនីរបស់អ្នកបានទទួល Free Trial 3 ថ្ងៃរួចហើយ!"
                        )

                key = generate_key(hwid=clean_hwid, days=3, tier="TRIAL")
                expires_at = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
                conn.execute(
                    """
                    INSERT INTO trial_claims (hwid, user_id, user_email, client_ip, license_key, expires_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (clean_hwid, clean_uid, clean_email, (client_ip or "")[:64], key, expires_at, now_ts),
                )
                conn.commit()

        # Optional Telegram admin notification
        try:
            cfg = load_config()
            token = _env_or_cfg("TELEGRAM_BOT_TOKEN", cfg, "telegram_bot_token", "")
            raw_ids = os.getenv("TELEGRAM_ADMIN_IDS", "")
            admin_ids = (
                [int(x.strip()) for x in raw_ids.split(",") if x.strip().lstrip("-").isdigit()]
                if raw_ids.strip()
                else [int(x) for x in cfg.get("telegram_admin_ids", [])]
            )
            if token and admin_ids:
                msg = (
                    f"🎁 **[FREE TRIAL 3 DAYS] មានភ្ញៀវទទួល Key សាកល្បង!**\n\n"
                    f"💻 **HWID:** `{clean_hwid}`\n"
                    f"📅 **ផុតកំណត់:** `{expires_at}`\n"
                    f"🔑 **Key:** `{key}`"
                )
                for adm_id in admin_ids:
                    requests.post(
                        f"https://api.telegram.org/bot{token}/sendMessage",
                        json={"chat_id": adm_id, "text": msg, "parse_mode": "Markdown"},
                        timeout=6,
                    )
        except Exception:
            pass

        return {
            "success": True,
            "is_trial": True,
            "tier": "TRIAL",
            "days": 3,
            "hwid": clean_hwid,
            "key": key,
            "expires_at": expires_at,
            "plan_name": "Free Trial 3 ថ្ងៃ ($0.00)",
        }


bakong_service = BakongSubscriptionService()
