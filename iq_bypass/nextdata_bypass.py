import re
import json
from typing import Optional, Dict, List
from .base import BaseBypass, BypassResult, decode_url, extract_ep_id, is_locked, detect_quality, extract_auth


class NextDataBypass(BaseBypass):
    name = "__NEXT_DATA__"

    _STREAM_FIELDS = [
        "m3u8Url", "contentUrl", "playUrl",
        "videoUrl", "hlsUrl", "dashUrl", "mp4",
    ]

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        nd = self._parse(html)
        if not nd:
            self._log_debug("No __NEXT_DATA__ found")
            return None

        raw = json.dumps(nd)

        for field in self._STREAM_FIELDS:
            for raw_url in re.findall(rf'"{field}"\s*:\s*"([^"]+)"', raw):
                url = decode_url(raw_url)
                if ep_id and ep_id not in url:
                    continue
                if is_locked(url):
                    continue
                self._log_status(f"🔑 [NEXT_DATA] ep-specific match via {field}")
                return BypassResult(
                    stream_url  = url,
                    auth_params = extract_auth(url),
                    ep_id       = ep_id,
                    quality     = detect_quality(url),
                    source      = self.name,
                    is_hls      = ".m3u8" in url or field in ("m3u8Url", "hlsUrl"),
                )

        for field in self._STREAM_FIELDS:
            for raw_url in re.findall(rf'"{field}"\s*:\s*"([^"]+)"', raw):
                url = decode_url(raw_url)
                if is_locked(url):
                    continue
                self._log_status(f"🔑 [NEXT_DATA] fallback match via {field}")
                return BypassResult(
                    stream_url  = url,
                    auth_params = extract_auth(url),
                    ep_id       = ep_id or extract_ep_id(url),
                    quality     = detect_quality(url),
                    source      = self.name,
                    is_hls      = ".m3u8" in url or field in ("m3u8Url", "hlsUrl"),
                )

        self._log_debug("No usable stream URL in __NEXT_DATA__")
        return None

    def harvest_stream_cache(self, html: str) -> Dict[str, str]:
        cache: Dict[str, str] = {}
        nd = self._parse(html)
        if not nd:
            return cache

        raw = json.dumps(nd)
        for field in self._STREAM_FIELDS:
            for raw_url in re.findall(rf'"{field}"\s*:\s*"([^"]+)"', raw):
                url = decode_url(raw_url)
                if is_locked(url):
                    continue
                m = re.search(r'/([a-z0-9]{6,})(?:[/_.]|$)', url)
                if m:
                    cache[m.group(1)] = url

        return cache

    def get_episode_list(self, html: str) -> List[Dict]:
        nd = self._parse(html)
        if not nd:
            return []
        props = nd.get("props", {}).get("pageProps", {})
        return (
            props.get("episodeList")
            or props.get("chapterList")
            or props.get("videoList")
            or props.get("episodes")
            or []
        )

    def find_matching_url(self, html: str, ep_id: str) -> Optional[str]:
        nd = self._parse(html)
        if not nd:
            return None
        raw = json.dumps(nd)
        for field in self._STREAM_FIELDS:
            for raw_url in re.findall(rf'"{field}"\s*:\s*"([^"]+)"', raw):
                url = decode_url(raw_url)
                if ep_id in url and not is_locked(url):
                    return url
        return None

    def _parse(self, html: str) -> Optional[Dict]:
        m = re.search(
            r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>',
            html, re.DOTALL
        )
        if not m:
            return None
        try:
            return json.loads(m.group(1))
        except Exception as e:
            self._log_debug(f"JSON parse error: {e}")
            return None
