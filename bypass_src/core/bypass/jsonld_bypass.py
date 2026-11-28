import json
import re
from typing import Optional
from .base import BaseBypass, BypassResult, decode_url, extract_auth, extract_book_path, extract_chapter_suffix, extract_host

class JsonLdBypass(BaseBypass):
    """Extract auth + bookPath from JSON-LD contentUrl."""
    name = 'JSON-LD'

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        try:
            ld_match = re.search(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.DOTALL)
            if not ld_match:
                self._log_debug('No JSON-LD block found')
                return None
            schema = json.loads(ld_match.group(1))
            content_url = decode_url(schema.get('contentUrl', ''))
            if not content_url:
                self._log_debug('contentUrl is empty')
                return None
            auth_params = extract_auth(content_url)
            book_path = extract_book_path(content_url)
            chapter_suffix = extract_chapter_suffix(content_url)
            host = extract_host(content_url)
            if auth_params and book_path:
                self._log_status('🔑 [JSON-LD] Auth + bookPath extracted successfully')
                return BypassResult(auth_params, book_path, self.name, chapter_suffix, host)
            else:
                self._log_debug(f'Partial: auth={"YES" if auth_params else "NO"}, bookPath={"YES" if book_path else "NO"}')
                if auth_params or book_path:
                    return BypassResult(auth_params, book_path or '', self.name, chapter_suffix, host)
        except Exception as e:
            self._log_debug(f'JSON-LD scan error: {e}')
        return None

    def detect_locked(self, html: str) -> bool:
        """Check if this episode is locked (15-second preview)."""
        try:
            ld_match = re.search(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.DOTALL)
            if not ld_match:
                return False
            schema = json.loads(ld_match.group(1))
            duration = schema.get('duration', '')
            content_url = schema.get('contentUrl', '')
            if duration and duration.upper() == 'PT15S':
                return True
            if content_url and '15s' in content_url.lower():
                return True
        except Exception:
            pass
        return False

    def get_free_url(self, html: str, ep_id: str) -> Optional[str]:
        """If the episode is NOT locked, return the direct m3u8/mp4 URL."""
        try:
            ld_match = re.search(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.DOTALL)
            if not ld_match:
                return None
            schema = json.loads(ld_match.group(1))
            content_url = schema.get('contentUrl', '')
            if not content_url:
                return None
            if self.detect_locked(html):
                return None
            return decode_url(content_url)
        except Exception:
            return None
