"""
ABA PayWay & Bakong KHQR Payment Integration Service (Desktop & Legacy Bridge).
Preserves backward compatibility for server.py & telegram_bot_service.py while
delegating real-time Bakong Open API + ABA PayWay processing to bakong_service.
"""

from typing import Dict, Any, Optional
from bakong_service import bakong_service
from license_service import license_service


class PayWayService:
    def get_public_config(self) -> Dict[str, Any]:
        """Returns safe combined config for desktop UI and Telegram bot."""
        cfg = bakong_service.get_public_config()
        aba = cfg.get("aba_payway", {})
        bakong = cfg.get("bakong", {})
        return {
            # Legacy PayWay keys expected by desktop UI & telegram_bot_service
            "has_credentials": bool(aba.get("has_credentials") or bakong.get("enabled")),
            "merchant_id": aba.get("merchant_id", ""),
            "is_sandbox": aba.get("is_sandbox", True),
            "pricing": cfg.get("pricing", {}),
            "api_key_masked": aba.get("api_key_masked", ""),
            # Extended Bakong Open API fields
            "bakong": bakong,
            "aba_payway": aba,
            "primary_provider": cfg.get("primary_provider", "bakong"),
            "plans": cfg.get("plans", []),
            "enable_simulate": cfg.get("enable_simulate", True),
        }

    def save_settings(
        self,
        merchant_id: str = "",
        api_key: str = "",
        is_sandbox: bool = True,
        pricing: Optional[Dict] = None,
        **extra: Any,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "merchant_id": merchant_id,
            "api_key": api_key,
            "is_sandbox": is_sandbox,
        }
        if pricing is not None:
            payload["pricing"] = pricing
        payload.update(extra)
        bakong_service.save_settings(payload)
        return self.get_public_config()

    def create_payment(
        self,
        hwid: str,
        plan_days: int,
        provider: Optional[str] = None,
    ) -> Dict[str, Any]:
        target_hwid = (hwid or "").strip().upper() or license_service.hwid
        return bakong_service.create_payment(
            hwid=target_hwid,
            plan_days=plan_days,
            provider=provider,
            auto_activate=True,
            require_valid_hwid=False,
        )

    def check_status(self, tran_id: str) -> Dict[str, Any]:
        return bakong_service.check_status(tran_id)

    def simulate_paid(self, tran_id: str) -> Dict[str, Any]:
        return bakong_service.simulate_paid(tran_id)


payway_service = PayWayService()
