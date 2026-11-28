import re
from typing import Optional, List
from .base import BaseBypass, BypassResult, decode_url, extract_ep_id, is_locked, detect_quality, extract_auth, is_valid_stream


class ScriptBypass(BaseBypass):
    name = "Script"

    _PATTERNS = [
        r'(?:https?:)?//[^\s"\'<>]+\.m3u8[^\s"\'<>]*',
        r'(?:https?:)?//[^\s"\'<>]+\.mp4[^\s"\'<>]*',
        r'(?:https?:)?//[^\s"\'<>]*(?:cache\.m\.iqiyi\.com/jp/tmts|cache\.video\.iqiyi\.com/dash)[^\s"\'<>]*',
    ]

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        urls = self._scan(html)
        if not urls:
            self._log_debug("No video URLs in script tags")
            return None

        for url in urls:
            if not is_valid_stream(url) or is_locked(url):
                continue
            if ep_id and ep_id in url:
                self._log_status(f"[Script] ep-specific URL ({len(urls)} scanned)")
                return BypassResult(
                    stream_url  = url,
                    auth_params = extract_auth(url),
                    ep_id       = ep_id,
                    quality     = detect_quality(url),
                    source      = self.name,
                    is_hls      = ".m3u8" in url,
                )

        for url in urls:
            if not is_valid_stream(url) or is_locked(url):
                continue
            self._log_status(f"[Script] fallback URL ({len(urls)} scanned)")
            return BypassResult(
                stream_url  = url,
                auth_params = extract_auth(url),
                ep_id       = ep_id or extract_ep_id(url),
                quality     = detect_quality(url),
                source      = self.name,
                is_hls      = ".m3u8" in url,
            )

        return None

    def find_all_video_urls(self, html: str) -> List[str]:
        return self._scan(html)

    def _scan(self, html: str) -> List[str]:
        seen:    set       = set()
        results: List[str] = []
        for block in re.findall(r'<script[^>]*>(.*?)</script>', html, re.DOTALL):
            if len(block) < 20:
                continue
            for pat in self._PATTERNS:
                for raw in re.findall(pat, block):
                    url = decode_url(raw).rstrip(";,)}]\"'")
                    if url and len(url) > 20 and is_valid_stream(url) and url not in seen:
                        seen.add(url)
                        results.append(url)
        return results

