import re
import json
import time
import hashlib
import requests
from typing import Optional, List, Dict, Any
from urllib.parse import urlencode
from .base import BaseBypass, BypassResult, decode_url, extract_ep_id, is_locked, detect_quality, extract_auth


class ApiBypass(BaseBypass):
    name = "API"

    PCW_API   = "https://pcw-api.iq.com/api/episodeDetail"
    CACHE_API = "https://cache.video.iqiyi.com/dash"
    VIP_CODES = {"A00111", "A00109", "A00110", "A00113"}

    QUALITY_MAP = [
        ("1080p", 17),
        ("720p",   4),
        ("480p",   2),
        ("270p",   1),
    ]

    def __init__(self, status_callback=None, session: requests.Session = None):
        super().__init__(status_callback)
        self._session  = session or requests.Session()
        self._build_id = ""

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        result = self._try_tmts_api(ep_id, html)
        if result:
            return result

        result = self._try_nextjs_api(ep_id, html)
        if result:
            return result

        result = self._try_pcw_api(ep_id, html)
        if result:
            return result

        result = self._try_cache_api(ep_id, html)
        if result:
            return result

        return None

    def _try_tmts_api(self, ep_id: str, html: str) -> Optional[BypassResult]:
        tvid = self._get_tvid(html) or ep_id
        vid = self._get_vid(html) or ep_id
        if "|" in str(ep_id):
            parts = str(ep_id).split("|", 1)
            tvid = parts[0]
            vid = parts[1]
        if not tvid or not vid or not str(tvid).isdigit():
            return None
        tm = int(time.time() * 1000)
        key = "d5fb4bd9d50c4be6948c97edd7254b0e"
        sc = hashlib.md5((str(tm) + key + str(tvid)).encode("utf-8")).hexdigest()
        params = {
            "tvid": str(tvid),
            "vid": str(vid),
            "src": "76f90cbd92f94a2e925d83e8ccd22cb7",
            "sc": sc,
            "t": tm,
        }
        url = f"http://cache.m.iqiyi.com/jp/tmts/{tvid}/{vid}/"
        try:
            r = self._session.get(url, params=params, timeout=12)
            if r.status_code == 200:
                text = r.text
                if text.startswith("var tvInfoJs="):
                    text = text[len("var tvInfoJs="):]
                data = json.loads(text)
                if data.get("code") == "A00000" and "data" in data:
                    vidl = data["data"].get("vidl", [])
                    for item in vidl:
                        if item.get("m3utx"):
                            m_url = item["m3utx"]
                            self._log_status("[API/TMTS] m3utx resolved")
                            return BypassResult(
                                stream_url = m_url,
                                auth_params = extract_auth(m_url),
                                ep_id = str(ep_id),
                                quality = "720p",
                                source = "API/TMTS",
                                is_hls = True
                            )
        except Exception as e:
            self._log_debug(f"tmts error: {e}")
        return None


    def _try_nextjs_api(self, ep_id: str, html: str) -> Optional[BypassResult]:
        build_id  = self._get_build_id(html)
        page_path = self._get_page_path(html, ep_id)
        if not build_id or not page_path:
            self._log_debug("Missing buildId or pagePath for Next.js API")
            return None

        api_url = f"https://www.iq.com/_next/data/{build_id}/{page_path}.json"
        self._log_debug(f"Next.js API: {api_url[:100]}")

        try:
            r = self._session.get(api_url, timeout=15)
            if r.status_code != 200:
                self._log_debug(f"Next.js API returned {r.status_code}")
                return None
            data = r.json()
            raw  = json.dumps(data)

            for field in ["m3u8Url", "contentUrl", "playUrl", "videoUrl", "mp4"]:
                for raw_url in re.findall(rf'"{field}"\s*:\s*"([^"]+)"', raw):
                    url = decode_url(raw_url)
                    if is_locked(url):
                        continue
                    self._log_status(f"🔑 [API/NextJS] {field} resolved")
                    return BypassResult(
                        stream_url  = url,
                        auth_params = extract_auth(url),
                        ep_id       = ep_id,
                        quality     = detect_quality(url),
                        source      = "API/NextJS",
                        is_hls      = ".m3u8" in url,
                    )
        except Exception as e:
            self._log_debug(f"Next.js API error: {e}")

        return None

    def _try_pcw_api(self, ep_id: str, html: str) -> Optional[BypassResult]:
        if not ep_id:
            return None

        album_id = self._get_album_id(html)
        if not album_id:
            self._log_debug("No albumId for pcw-api")
            return None

        params = {
            "episodeId": ep_id,
            "albumId":   album_id,
            "site":      "iq.com",
            "ipAddress": "",
        }

        try:
            r = self._session.get(
                self.PCW_API,
                params=params,
                timeout=15
            )
            if r.status_code != 200:
                return None

            data = r.json()
            raw  = json.dumps(data)

            for field in ["m3u8Url", "contentUrl", "videoUrl", "playUrl"]:
                for raw_url in re.findall(rf'"{field}"\s*:\s*"([^"]+)"', raw):
                    url = decode_url(raw_url)
                    if is_locked(url):
                        continue
                    self._log_status(f"🔑 [API/PCW] {field} resolved")
                    return BypassResult(
                        stream_url  = url,
                        auth_params = extract_auth(url),
                        ep_id       = ep_id,
                        quality     = detect_quality(url),
                        source      = "API/PCW",
                        is_hls      = ".m3u8" in url,
                    )
        except Exception as e:
            self._log_debug(f"pcw-api error: {e}")

        return None

    def _try_cache_api(self, ep_id: str, html: str) -> Optional[BypassResult]:
        tvid = self._get_tvid(html)
        vid  = self._get_vid(html)
        if not tvid or not vid:
            self._log_debug("Missing tvid/vid for cache API")
            return None

        for q_label, q_code in self.QUALITY_MAP:
            try:
                data = self._call_cache_api(tvid, vid, q_code)
                code = str(
                    data.get("code", "")
                    or data.get("data", {}).get("code", "")
                )
                if code in self.VIP_CODES:
                    self._log_debug(f"VIP blocked quality={q_label}")
                    continue

                url = self._extract_cache_url(data)
                if not url:
                    continue

                self._log_status(f"🔑 [API/Cache] quality={q_label} resolved")
                return BypassResult(
                    stream_url  = url,
                    auth_params = extract_auth(url),
                    ep_id       = ep_id,
                    quality     = q_label,
                    source      = "API/Cache",
                    is_hls      = ".m3u8" in url,
                )
            except Exception as e:
                self._log_debug(f"cache API error quality={q_label}: {e}")

        return None

    def _call_cache_api(self, tvid: str, vid: str, quality: int) -> Dict:
        tm  = str(int(time.time()))
        enc = hashlib.md5(f"range=0-|{vid}|{tm}".encode()).hexdigest()
        params = {
            "tvid": tvid, "vid": vid,
            "vinfo": 1, "tm": tm, "enc": enc,
            "qd_v": 2, "qdv": quality,
            "src": "01010031010000000000",
            "agent_type": 0, "type": "mp4", "dtype": 1,
        }
        r = self._session.get(
            self.CACHE_API + "?" + urlencode(params),
            timeout=15
        )
        r.raise_for_status()
        return r.json()

    def _extract_cache_url(self, data: Dict) -> Optional[str]:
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

    def _get_build_id(self, html: str) -> str:
        if self._build_id:
            return self._build_id
        for pat in [
            r'"buildId"\s*:\s*"([^"]+)"',
            r'/_next/static/([^/]+)/_buildManifest',
        ]:
            m = re.search(pat, html)
            if m:
                self._build_id = m.group(1)
                return self._build_id
        return ""

    def _get_page_path(self, html: str, ep_id: str) -> str:
        for pat in [
            r'<link[^>]+rel="canonical"[^>]+href="https?://[^/]+/([^"?#]+)"',
            r'<meta[^>]+property="og:url"[^>]+content="https?://[^/]+/([^"?#]+)"',
        ]:
            m = re.search(pat, html, re.IGNORECASE)
            if m:
                path = m.group(1).strip("/")
                if "play" in path or "ep" in path:
                    return path
        return ""

    def _get_album_id(self, html: str) -> str:
        for pat in [
            r'"albumId"\s*:\s*"?(\d+)"?',
            r'"album_id"\s*:\s*"?(\d+)"?',
            r'albumId=(\d+)',
        ]:
            m = re.search(pat, html)
            if m:
                return m.group(1)
        return ""

    def _get_tvid(self, html: str) -> str:
        for pat in [
            r'"tvId"\s*:\s*"?(\d+)"?',
            r'"tvid"\s*:\s*"?(\d+)"?',
            r'[?&]tvid=(\d+)',
        ]:
            m = re.search(pat, html)
            if m:
                return m.group(1)
        return ""

    def _get_vid(self, html: str) -> str:
        for pat in [
            r'"vid"\s*:\s*"([a-zA-Z0-9]{8,})"',
            r'[?&]vid=([a-zA-Z0-9]+)',
            r'/v_([a-zA-Z0-9]+)\.html',
        ]:
            m = re.search(pat, html)
            if m:
                return m.group(1)
        return ""
