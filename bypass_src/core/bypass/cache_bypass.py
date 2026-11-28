import logging
from typing import Optional
from .base import BaseBypass, BypassResult

_log = logging.getLogger('dramabox.bypass')

class CacheBypass(BaseBypass):
    """Reuse cached auth + bookPath from previous episodes."""
    name = 'Cache'

    def __init__(self, status_callback=None):
        super().__init__(status_callback)
        self._cached_auth = ''
        self._cached_book_path = ''
        self._cached_host = ''

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        if self._cached_auth and self._cached_book_path:
            self._log_status('🔄 [Cache] Using cached auth/bookPath from previous episode')
            return BypassResult(self._cached_auth, self._cached_book_path, self.name, host=self._cached_host)
        self._log_debug('No cached data available')
        return None

    def update(self, auth_params: str, book_path: str, host: str = ''):
        if auth_params:
            self._cached_auth = auth_params
        if book_path:
            self._cached_book_path = book_path
        if host:
            self._cached_host = host

    def clear(self):
        self._cached_auth = ''
        self._cached_book_path = ''
        self._cached_host = ''

    @property
    def has_auth(self) -> bool:
        return bool(self._cached_auth)

    @property
    def has_book_path(self) -> bool:
        return bool(self._cached_book_path)
