import re
import json
import logging
from typing import Optional, Tuple
from .base import BaseBypass, BypassResult, decode_url, extract_auth, extract_book_path, extract_chapter_suffix, extract_host

_log = logging.getLogger('dramabox.bypass')

class Mp4Bypass(BaseBypass):
    """Extract auth + bookPath from mp4 URLs in chapterList."""
    name = 'MP4'

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        try:
            nd_match = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
            if not nd_match:
                self._log_debug('No __NEXT_DATA__ block found')
                return None
            nd_text = nd_match.group(1)
            all_mp4 = re.findall(r'"mp4"\s*:\s*"([^"]+)"', nd_text)
            if not all_mp4:
                self._log_debug('No mp4 entries found in chapterList')
                return None
            
            auth_params = ''
            book_path = ''
            chapter_suffix = '2'
            host = ''
            for raw in all_mp4:
                decoded = decode_url(raw)
                if '15s' in decoded.lower():
                    continue
                if not auth_params:
                    auth_params = extract_auth(decoded)
                if not book_path:
                    book_path = extract_book_path(decoded)
                    if book_path:
                        chapter_suffix = extract_chapter_suffix(decoded)
                if not host:
                    host = extract_host(decoded)
            
            if auth_params and book_path:
                self._log_status(f"🔑 [MP4] auth={'YES' if auth_params else 'NO'}, bookPath={'YES' if book_path else 'NO'}")
                return BypassResult(auth_params, book_path, self.name, chapter_suffix, host)
        except Exception as e:
            self._log_debug(f'Error: {e}')
        return None

    def get_direct_mp4(self, html: str, ep_id: str) -> Optional[str]:
        try:
            nd_match = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
            if not nd_match:
                return None
            data = json.loads(nd_match.group(1))
            chapter_list = data.get('props', {}).get('pageProps', {}).get('chapterList', [])
            for ch in chapter_list:
                if str(ch.get('id', '')) == str(ep_id):
                    mp4_url = ch.get('mp4', '')
                    if mp4_url and '15s' not in mp4_url.lower():
                        return decode_url(mp4_url)
        except Exception as e:
            self._log_debug(f'get_direct_mp4 error: {e}')
        return None

    def get_free_mp4_auth(self, html: str) -> Tuple[str, str]:
        try:
            nd_match = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
            if not nd_match:
                return ('', '')
            data = json.loads(nd_match.group(1))
            chapter_list = data.get('props', {}).get('pageProps', {}).get('chapterList', [])
            for ch in chapter_list:
                if ch.get('unlock', False) or not ch.get('is_lock', True):
                    mp4_url = ch.get('mp4', '')
                    if mp4_url and '15s' not in mp4_url.lower():
                        decoded = decode_url(mp4_url)
                        auth = extract_auth(decoded)
                        bp = extract_book_path(decoded)
                        if auth and bp:
                            return (auth, bp)
        except Exception:
            pass
        return ('', '')
