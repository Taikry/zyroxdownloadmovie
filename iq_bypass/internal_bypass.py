# language: Python 3, target: iQIYI internal guest bypass (no cookies, no VIP account)
# Direct API calls to iqiyi mobile/cache endpoints with rotating guest auth.

import re
import json
import time
import hashlib
import random
import string
from typing import Optional, Dict, Any, List, Tuple
from urllib.parse import urlencode, quote
import requests

from .base import BaseBypass, BypassResult, decode_url, extract_auth, detect_quality, is_locked


class InternalBypass(BaseBypass):
    """
    Self-contained iQIYI bypass.
    Hits public/mobile endpoints directly instead of relying on external parser sites.
    """
    name = "Internal"

    MOBILE_HEADERS = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Mobile Safari/537.36",
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://m.iqiyi.com/",
        "Origin": "https://m.iqiyi.com",
    }

    TV_HEADERS = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 10; SmartTV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://www.iqiyi.com/",
    }

    VIP_CODES = {"A00111", "A00109", "A00110", "A00113", "A00004", "Q00301"}

    QUALITY_ORDER = [
        ("1080p", 17),
        ("720p", 4),
        ("480p", 2),
        ("270p", 1),
    ]

    def __init__(self, status_callback=None, session: Optional[requests.Session] = None):
        super().__init__(status_callback)
        self._session = session or requests.Session()
        self._tmts_key = "d5fb4bd9d50c4be6948c97edd7254b0e"
        self._guest_id: Optional[str] = None

    # ─────────────────────────────────────────────────────────────────────
    # Public entry
    # ─────────────────────────────────────────────────────────────────────
    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        tvid = self._extract_tvid(html, ep_id)
        vid = self._extract_vid(html, ep_id)
        if not tvid or not vid:
            self._log_debug("No tvid/vid for internal bypass")
            return None

        # 1) Mobile TMTS API (guest auth)
        result = self._try_tmts(tvid, vid)
        if result:
            return result

        # 2) Cache dash API with guest auth
        result = self._try_cache_dash(tvid, vid)
        if result:
            return result

        # 3) PCW episode detail API (sometimes exposes m3u8Url)
        result = self._try_pcw_episode(tvid, html)
        if result:
            return result

        return None

    # ─────────────────────────────────────────────────────────────────────
    # 1) Mobile TMTS
    # ─────────────────────────────────────────────────────────────────────
    def _try_tmts(self, tvid: str, vid: str) -> Optional[BypassResult]:
        tm = int(time.time() * 1000)
        sc = hashlib.md5(f"{tm}{self._tmts_key}{tvid}".encode("utf-8")).hexdigest()
        params = {
            "tvid": tvid,
            "vid": vid,
            "src": "76f90cbd92f94a2e925d83e8ccd22cb7",
            "sc": sc,
            "t": tm,
            "uid": self._guest_uid(),
            "vref": "https://m.iqiyi.com/",
        }
        url = f"http://cache.m.iqiyi.com/jp/tmts/{tvid}/{vid}/"
        try:
            r = self._session.get(url, params=params, headers=self.MOBILE_HEADERS, timeout=12)
            if r.status_code != 200:
                return None
            text = r.text
            if text.startswith("var tvInfoJs="):
                text = text[len("var tvInfoJs="):]
            data = json.loads(text)
            code = data.get("code", "")
            if str(code) in self.VIP_CODES:
                self._log_debug(f"TMTS VIP blocked: {code}")
                return None
            if code != "A00000":
                return None

            vidl = data.get("data", {}).get("vidl", [])
            for label, vd in self.QUALITY_ORDER:
                for item in vidl:
                    if item.get("vd") == vd:
                        m3u = item.get("m3utx") or item.get("m3u8")
                        if m3u and not is_locked(m3u):
                            self._log_status(f"🔑 [Internal/TMTS] {label}")
                            return BypassResult(
                                stream_url=decode_url(m3u),
                                auth_params=extract_auth(m3u),
                                ep_id=tvid,
                                quality=label,
                                source="Internal/TMTS",
                                is_hls=True,
                            )
            # fallback any usable stream
            for item in vidl:
                m3u = item.get("m3utx") or item.get("m3u8")
                if m3u and not is_locked(m3u):
                    return BypassResult(
                        stream_url=decode_url(m3u),
                        auth_params=extract_auth(m3u),
                        ep_id=tvid,
                        quality="unknown",
                        source="Internal/TMTS",
                        is_hls=True,
                    )
        except Exception as e:
            self._log_debug(f"TMTS error: {e}")
        return None

    # ─────────────────────────────────────────────────────────────────────
    # 2) Cache dash (mp4/dash segments)
    # ─────────────────────────────────────────────────────────────────────
    def _try_cache_dash(self, tvid: str, vid: str) -> Optional[BypassResult]:
        for label, qdv in self.QUALITY_ORDER:
            try:
                data = self._call_cache_dash(tvid, vid, qdv)
                code = str(data.get("code", "") or data.get("data", {}).get("code", ""))
                if code in self.VIP_CODES:
                    self._log_debug(f"Cache dash VIP blocked quality={label}")
                    continue
                url = self._extract_cache_url(data)
                if url and not is_locked(url):
                    self._log_status(f"🔑 [Internal/Cache] {label}")
                    return BypassResult(
                        stream_url=decode_url(url),
                        auth_params=extract_auth(url),
                        ep_id=tvid,
                        quality=label,
                        source="Internal/Cache",
                        is_hls=".m3u8" in url,
                    )
            except Exception as e:
                self._log_debug(f"Cache dash error quality={label}: {e}")
        return None

    def _call_cache_dash(self, tvid: str, vid: str, quality: int) -> Dict[str, Any]:
        tm = str(int(time.time()))
        enc = hashlib.md5(f"range=0-|{vid}|{tm}".encode("utf-8")).hexdigest()
        params = {
            "tvid": tvid,
            "vid": vid,
            "vinfo": 1,
            "tm": tm,
            "enc": enc,
            "qd_v": 2,
            "qdv": quality,
            "src": "01010031010000000000",
            "agent_type": 1,
            "agenttype": 1,
            "type": "mp4",
            "dtype": 1,
            "uid": self._guest_uid(),
        }
        url = "https://cache.video.iqiyi.com/dash?" + urlencode(params)
        r = self._session.get(url, headers=self.TV_HEADERS, timeout=15)
        r.raise_for_status()
        return r.json()

    def _extract_cache_url(self, data: Dict[str, Any]) -> Optional[str]:
        try:
            vd = data.get("data", {}).get("vd", {})
            for v in vd.get("dash", {}).get("video", []):
                url = v.get("baseUrl") or v.get("base_url")
                if url:
                    return url
            for prog in vd.get("progL", []):
                url = prog.get("m3u8") or prog.get("m3u8_url")
                if url:
                    return url
        except Exception:
            pass
        return None

    # ─────────────────────────────────────────────────────────────────────
    # 3) PCW episode detail (sometimes leaks m3u8Url)
    # ─────────────────────────────────────────────────────────────────────
    def _try_pcw_episode(self, tvid: str, html: str) -> Optional[BypassResult]:
        album_id = self._extract_album_id(html)
        if not album_id:
            return None
        params = {
            "episodeId": tvid,
            "albumId": album_id,
            "site": "iq.com",
        }
        try:
            r = self._session.get(
                "https://pcw-api.iq.com/api/episodeDetail",
                params=params,
                headers=self.TV_HEADERS,
                timeout=12,
            )
            if r.status_code != 200:
                return None
            raw = r.text
            for field in ("m3u8Url", "contentUrl", "videoUrl", "playUrl"):
                for m in re.findall(rf'"{field}"\s*:\s*"([^"]+)"', raw):
                    url = decode_url(m)
                    if url and not is_locked(url):
                        self._log_status(f"🔑 [Internal/PCW] {field}")
                        return BypassResult(
                            stream_url=url,
                            auth_params=extract_auth(url),
                            ep_id=tvid,
                            quality=detect_quality(url),
                            source="Internal/PCW",
                            is_hls=".m3u8" in url,
                        )
        except Exception as e:
            self._log_debug(f"PCW error: {e}")
        return None

    # ─────────────────────────────────────────────────────────────────────
    # Helpers
    # ─────────────────────────────────────────────────────────────────────
    def _guest_uid(self) -> str:
        """Generate a stable-but-anonymous guest UID per session."""
        if self._guest_id is None:
            self._guest_id = "".join(random.choices(string.ascii_lowercase + string.digits, k=16))
        return self._guest_id

    def _extract_tvid(self, html: str, ep_id: str) -> str:
        if ep_id and ep_id.isdigit():
            return ep_id
        for pat in [
            r'"tvId"\s*:\s*"?(\d+)"?',
            r'"tvid"\s*:\s*"?(\d+)"?',
            r'[?&]tvid=(\d+)',
            r'data-player-tvid="(\d+)"',
        ]:
            m = re.search(pat, html, re.I)
            if m:
                return m.group(1)
        return ""

    def _extract_vid(self, html: str, ep_id: str) -> str:
        for pat in [
            r'"vid"\s*:\s*"([a-fA-F0-9]{8,})"',
            r'"videoId"\s*:\s*"([a-fA-F0-9]{8,})"',
            r'[?&]vid=([a-fA-F0-9]+)',
            r'data-player-videoid="([a-fA-F0-9]+)"',
            r'/v_([a-fA-F0-9]+)\.html',
        ]:
            m = re.search(pat, html, re.I)
            if m:
                return m.group(1)
        return ""

    def _extract_album_id(self, html: str) -> str:
        for pat in [
            r'"albumId"\s*:\s*"?(\d+)"?',
            r'"album_id"\s*:\s*"?(\d+)"?',
            r'albumId=(\d+)',
            r'data-player-albumid="(\d+)"',
        ]:
            m = re.search(pat, html, re.I)
            if m:
                return m.group(1)
        return ""
