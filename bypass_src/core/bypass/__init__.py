import re
import logging
from typing import Optional
from .base import BypassResult, decode_url, extract_chapter_suffix
from .api_bypass import ApiBypass
from .jsonld_bypass import JsonLdBypass
from .mp4_bypass import Mp4Bypass
from .nextdata_bypass import NextDataBypass
from .script_bypass import ScriptBypass
from .cache_bypass import CacheBypass
from .probe_bypass import ProbeBypass

_log = logging.getLogger('dramabox.bypass')
HLS_HOST = 'https://hwzthls.dramaboxdb.com'

class DramaBoxBypassManager:
    """
    Orchestrates DramaBox bypass strategies and builds segment download URLs.
    """

    def __init__(self, status_callback=None, hls_host=None):
        self._report = status_callback if status_callback else (lambda msg: None)
        self._hls_host = hls_host if hls_host else HLS_HOST
        
        self.api = ApiBypass(self._report)
        self.jsonld = JsonLdBypass(self._report)
        self.mp4 = Mp4Bypass(self._report)
        self.nextdata = NextDataBypass(self._report)
        self.script = ScriptBypass(self._report)
        self.cache = CacheBypass(self._report)
        self.probe = ProbeBypass(self._report)
        
        self._strategies = [self.api, self.jsonld, self.mp4, self.nextdata, self.script, self.cache]

    def build_bypass_url(self, ep_id: str, html: str) -> Optional[str]:
        if not ep_id:
            return None
            
        auth_params = ''
        book_path = ''
        chapter_suffix = '2'
        host = ''
        sources = []
        
        for strategy in self._strategies:
            try:
                result = strategy.attempt(ep_id, html)
                if result is None:
                    continue
                if not auth_params and result.auth_params:
                    auth_params = result.auth_params
                    sources.append(f'{strategy.name}(auth)')
                if not book_path and result.book_path:
                    book_path = result.book_path
                    chapter_suffix = result.chapter_suffix
                    sources.append(f'{strategy.name}(path)')
                if not host and getattr(result, 'host', ''):
                    host = result.host
            except Exception as e:
                _log.debug(f'[Manager] strategy {strategy.name} failed: {e}')
                
        if auth_params and book_path:
            self.cache.update(auth_params, book_path, host)
            cdn_hash = ep_id[-2:][::-1]
            use_host = host if host else self._hls_host
            seg_base = f'{use_host}/{cdn_hash}/{book_path}/{ep_id}_{chapter_suffix}/m3u8'
            seg_url = f'segments://{seg_base}|{ep_id}|{auth_params}'
            source_str = ' + '.join(sources)
            _log.debug(f'[Manager] bypass OK  ep_id={ep_id}  sources={source_str}  url={seg_url[:100]}')
            return seg_url
            
        self._report(f"⚠ Bypass failed: auth={'YES' if auth_params else 'NO'}, bookPath={'YES' if book_path else 'NO'}")
        _log.debug(f'[Manager] bypass FAILED  ep_id={ep_id}  auth={bool(auth_params)}  bookPath={bool(book_path)}')
        return None

    def is_locked(self, html: str) -> bool:
        """Check if the episode is locked (15-second preview)."""
        return self.jsonld.detect_locked(html)

    def get_free_url(self, html: str, ep_id: str) -> Optional[str]:
        """Get direct video URL for a free (unlocked) episode."""
        try:
            url = self.jsonld.get_free_url(html, ep_id)
            if url:
                self._report('Video URL found via JSON-LD')
                return url
        except Exception as e:
            _log.debug(f'[Manager] JSON-LD free_url error: {e}')
            
        try:
            url = self.mp4.get_direct_mp4(html, ep_id)
            if url:
                self._report('Video URL found via MP4 (direct download)')
                return url
        except Exception as e:
            _log.debug(f'[Manager] MP4 free_url error: {e}')
            
        try:
            url = self.api.get_fresh_video_url(ep_id, html)
            if url:
                self._report('Video URL found via API (fresh token)')
                return url
        except Exception as e:
            _log.debug(f'[Manager] API free_url error: {e}')
            
        try:
            url = self.script.find_ep_specific_url(html, ep_id)
            if url:
                self._report('Video URL found via Script scan')
                return url
        except Exception as e:
            _log.debug(f'[Manager] Script free_url error: {e}')
            
        return None

    def find_matching_url(self, html: str, ep_id: str) -> Optional[str]:
        """Find a direct m3u8/mp4 URL matching the chapterId."""
        url = self.nextdata.find_matching_url(html, ep_id)
        if url:
            self._report('Video URL found via __NEXT_DATA__ (chapterId match)')
        return url

    def harvest_m3u8_cache(self, html: str):
        """Harvest all m3u8 URLs from the page into a chapterId→URL map."""
        return self.nextdata.harvest_m3u8_cache(html)

    def update_cache(self, auth_params: str, book_path: str, host: str = ''):
        """Manually update the bypass cache."""
        self.cache.update(auth_params, book_path, host)
