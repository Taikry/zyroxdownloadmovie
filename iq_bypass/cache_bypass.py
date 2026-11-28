from typing import Optional
from .base import BaseBypass, BypassResult


class CacheBypass(BaseBypass):
    name = "Cache"

    def __init__(self, status_callback=None):
        super().__init__(status_callback)
        self._result: Optional[BypassResult] = None

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        if self._result and self._result.auth_params:
            self._log_status("🔄 [Cache] Reusing auth from previous episode")
            return BypassResult(
                stream_url  = "",
                auth_params = self._result.auth_params,
                ep_id       = ep_id,
                quality     = self._result.quality,
                source      = "Cache",
            )
        return None

    def update(self, result: BypassResult):
        if result and result.auth_params:
            self._result = result

    def clear(self):
        self._result = None

    @property
    def has_cache(self) -> bool:
        return self._result is not None
