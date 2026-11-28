"""
License Service for Taikry-Movies VIP-AI Downloader.
Provides Hardware ID (HWID) generation, cryptographic license key verification,
and status management for VIP users.
"""

import os
import sys
import json
import time
import hmac
import hashlib
import subprocess
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, Any, Optional, Tuple

import re

# Admin secret salt used to sign and verify licenses.
# In a compiled Nuitka binary, this string is embedded in compiled C machine code.
SECRET_SALT = os.getenv("LICENSE_SECRET_SALT", "TAIKRY_MOVIES_VIP_SECRET_SALT_2026_@#!")
HWID_PATTERN = re.compile(r"^TK-[A-F0-9]{4}-[A-F0-9]{4}-[A-F0-9]{4}$")


def is_valid_hwid(hwid: str) -> bool:
    """Validate Hardware ID format: TK-XXXX-XXXX-XXXX."""
    return bool(HWID_PATTERN.match((hwid or "").strip().upper()))

def get_runtime_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent

def get_machine_guid() -> str:
    """Retrieve unique Windows MachineGuid or BIOS UUID."""
    if sys.platform == "win32":
        # 1. Registry MachineGuid (stable across OS reboots)
        try:
            out = subprocess.check_output(
                r'reg query "HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Cryptography" /v MachineGuid',
                shell=True, stderr=subprocess.DEVNULL
            ).decode(errors="ignore")
            for line in out.splitlines():
                if "MachineGuid" in line:
                    guid = line.split()[-1].strip()
                    if guid:
                        return guid
        except Exception:
            pass

        # 2. PowerShell ComputerSystemProduct UUID
        try:
            cmd = 'powershell -NoProfile -Command "(Get-CimInstance Win32_ComputerSystemProduct).UUID"'
            guid = subprocess.check_output(cmd, shell=True, stderr=subprocess.DEVNULL).decode(errors="ignore").strip()
            if guid and len(guid) > 10:
                return guid
        except Exception:
            pass

    # 3. Fallback MAC Address Node
    import uuid
    return str(uuid.getnode())

def get_hwid() -> str:
    """Returns formatted Hardware ID string: TK-XXXX-XXXX-XXXX"""
    raw = get_machine_guid()
    h = hashlib.sha256((raw + "TAIKRY_HWID_V1").encode("utf-8")).hexdigest().upper()
    return f"TK-{h[:4]}-{h[4:8]}-{h[8:12]}"

def sign_license(hwid: str, tier: str, expiry_date: str) -> str:
    """
    Generate signature for a given HWID, tier, and expiry date.
    expiry_date format: YYYYMMDD or 'LIFETIME'
    """
    message = f"{hwid.upper().strip()}:{tier.upper().strip()}:{expiry_date.upper().strip()}"
    sig = hmac.new(SECRET_SALT.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest().upper()
    return sig[:12]

def generate_key(hwid: str, days: int = 30, tier: str = "VIP") -> str:
    """Admin function: Generate an activation key for a customer's HWID."""
    tier = tier.upper()
    if days <= 0 or days >= 3650:
        expiry = "LIFETIME"
    else:
        exp_dt = datetime.now() + timedelta(days=days)
        expiry = exp_dt.strftime("%Y%m%d")

    sig = sign_license(hwid, tier, expiry)
    return f"TK-{tier}-{expiry}-{sig}"

class LicenseService:
    def __init__(self):
        self.hwid = get_hwid()
        self.license_file = get_runtime_base_dir() / "license.json"
        portal_mode = os.getenv("PORTAL_MODE", "").strip().lower() in ("1", "true", "yes")
        if not portal_mode:
            self._ensure_init()

    def _ensure_init(self) -> None:
        """Initialize trial if no license exists."""
        if not self.license_file.exists():
            # Grant a 3-day trial for fresh installs
            trial_expiry = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
            data = {
                "hwid": self.hwid,
                "tier": "TRIAL",
                "key": "",
                "is_trial": True,
                "expires_at": trial_expiry,
                "created_at": datetime.now().strftime("%Y-%m-%d")
            }
            try:
                self.license_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
            except Exception:
                pass

    def get_status(self) -> Dict[str, Any]:
        """Check current license status."""
        self.hwid = get_hwid()
        if not self.license_file.exists():
            self._ensure_init()

        try:
            data = json.loads(self.license_file.read_text(encoding="utf-8"))
        except Exception:
            data = {}

        key = data.get("key", "").strip()
        tier = data.get("tier", "FREE")
        is_trial = data.get("is_trial", False)
        expires_at = data.get("expires_at", "")

        # Verify key if present
        if key:
            valid, v_tier, v_expiry = self.verify_key(key)
            if valid:
                days_left = self._calculate_days_left(v_expiry)
                is_expired = days_left < 0 if days_left is not None else False
                return {
                    "licensed": not is_expired,
                    "is_vip": not is_expired,
                    "tier": v_tier,
                    "hwid": self.hwid,
                    "expires_at": v_expiry,
                    "days_remaining": days_left if days_left is not None else "អចិន្ត្រៃយ៍ (Lifetime)",
                    "status_text": "សកម្ម (Active VIP)" if not is_expired else "ផុតកំណត់ (Expired)",
                    "is_trial": False,
                    "key_masked": f"{key[:6]}...{key[-4:]}" if len(key) > 10 else key
                }
            else:
                return {
                    "licensed": False,
                    "is_vip": False,
                    "tier": "INVALID",
                    "hwid": self.hwid,
                    "status_text": "Key មិនត្រឹមត្រូវ (Invalid Key)",
                    "is_trial": False
                }

        # Check trial
        if is_trial and expires_at:
            days_left = self._calculate_days_left(expires_at)
            is_expired = days_left < 0 if days_left is not None else False
            return {
                "licensed": not is_expired,
                "is_vip": not is_expired,
                "tier": "TRIAL",
                "hwid": self.hwid,
                "expires_at": expires_at,
                "days_remaining": max(0, days_left) if days_left is not None else 0,
                "status_text": f"សាកល្បងឥតគិតថ្លៃ (Free Trial - នៅសល់ {max(0, days_left)} ថ្ងៃ)" if not is_expired else "Trial ផុតកំណត់ (Trial Expired)",
                "is_trial": True
            }

        return {
            "licensed": False,
            "is_vip": False,
            "tier": "FREE",
            "hwid": self.hwid,
            "status_text": "គ្មានអាជ្ញាប័ណ្ណ (Not Licensed)",
            "is_trial": False
        }

    def verify_key(self, key: str) -> Tuple[bool, str, str]:
        """
        Verify key format: TK-<TIER>-<EXPIRY>-<SIG>
        Returns (is_valid, tier, formatted_expiry)
        """
        key = key.strip().upper()
        parts = key.split("-")
        if len(parts) != 4 or parts[0] != "TK":
            return False, "", ""

        _, tier, expiry, sig = parts
        expected_sig = sign_license(self.hwid, tier, expiry)

        if not hmac.compare_digest(sig, expected_sig):
            return False, "", ""

        # Format expiry
        if expiry == "LIFETIME" or expiry == "PERMANENT":
            return True, tier, "LIFETIME"

        try:
            exp_date = datetime.strptime(expiry, "%Y%m%d").strftime("%Y-%m-%d")
            return True, tier, exp_date
        except Exception:
            return False, "", ""

    def activate_key(self, key: str) -> Dict[str, Any]:
        """Activate a customer key and save to license.json."""
        valid, tier, expiry = self.verify_key(key)
        if not valid:
            return {
                "success": False,
                "message": "Key មិនត្រឹមត្រូវ ឬមិនត្រូវជាមួយកុំព្យូទ័រនេះទេ (HWID Mismatch or Invalid Key)"
            }

        days_left = self._calculate_days_left(expiry)
        if days_left is not None and days_left < 0:
            return {
                "success": False,
                "message": "Key នេះបានផុតកំណត់ហើយ (Key Expired)"
            }

        data = {
            "hwid": self.hwid,
            "key": key.strip().upper(),
            "tier": tier,
            "is_trial": False,
            "expires_at": expiry,
            "activated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        try:
            self.license_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception as exc:
            return {"success": False, "message": f"Failed to save license: {exc}"}

        return {
            "success": True,
            "tier": tier,
            "expires_at": expiry,
            "days_remaining": days_left if days_left is not None else "Lifetime",
            "message": "បានដោះសោជោគជ័យ! (License Activated Successfully!)"
        }

    def _calculate_days_left(self, expiry_str: str) -> Optional[int]:
        if expiry_str in ("LIFETIME", "PERMANENT", ""):
            return None
        try:
            exp_dt = datetime.strptime(expiry_str, "%Y-%m-%d")
            diff = (exp_dt - datetime.now()).days + 1
            return diff
        except Exception:
            return 0

license_service = LicenseService()
