"""
DramaBox Client & Scraper Engine (Upgraded SAPI 1080p Bypass Engine)
Platform: https://www.dramaboxdb.com / https://sapi.dramaboxdb.com/
Features:
- Akamai Bot Manager Bypass using Safari TLS Impersonation (curl_cffi)
- RSA-SHA256 Mobile App API Signing
- Automatic SAPI Token Generation & Caching
- Direct 1080p Full HD Signed CDN Stream Extraction
- Support for DramaBox VIP / User Account Token to unlock 100% of all episodes
"""

import os
import re
import json
import time
import uuid
import secrets
import base64
import subprocess
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, List, Callable

import requests
from Crypto.PublicKey import RSA
from Crypto.Signature import pkcs1_15
from Crypto.Hash import SHA256
from curl_cffi import requests as curl_requests

def get_ffmpeg_path() -> str:
    local_ff = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg.exe")
    if os.path.exists(local_ff):
        return local_ff
    return "ffmpeg"

# Integration with bypass_src
try:
    import sys
    _bp_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bypass_src")
    if _bp_path not in sys.path:
        sys.path.insert(0, _bp_path)
    from core.bypass import DramaBoxBypassManager
except Exception as _e_bp:
    DramaBoxBypassManager = None


class DramaboxClient:
    BASE_URL = "https://www.dramaboxdb.com"
    SAPI_BASE_URL = "https://sapi.dramaboxdb.com"
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.dramaboxdb.com/",
    }

    def __init__(self, token_override: Optional[str] = None):
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)
        self.sapi_session = curl_requests.Session(impersonate="safari17_0")
        self.custom_token = token_override
        self._cached_token_data = None
        self._token_expiry = 0
        self._priv_key = None
        self._init_crypto_key()
        self.bypass_mgr = DramaBoxBypassManager() if DramaBoxBypassManager else None

    def _init_crypto_key(self):
        """Loads RSA private key for SAPI request signing."""
        pem_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dramabox_pkcs8.pem")
        if os.path.exists(pem_path):
            try:
                with open(pem_path, "rb") as f:
                    self._priv_key = RSA.import_key(f.read())
                    return
            except Exception as e:
                print(f"[DramaboxClient] Warning loading pem file: {e}")

        # Fallback to key file in current directory
        if os.path.exists("dramabox_pkcs8.pem"):
            try:
                with open("dramabox_pkcs8.pem", "rb") as f:
                    self._priv_key = RSA.import_key(f.read())
            except Exception:
                pass

    def _sapi_post(self, url: str, data: str, headers: dict, timeout: int = 12) -> dict:
        """POST via curl_cffi with pure-Python requests fallback (handles Windows non-ASCII CA path error 77)."""
        try:
            r = self.sapi_session.post(url, data=data, headers=headers, timeout=timeout)
            return r.json()
        except Exception:
            r = self.session.post(url, data=data, headers=headers, timeout=timeout)
            return r.json()

    def _sign_payload(self, data_str: str) -> str:
        """Signs request data with RSA-SHA256 for sapi.dramaboxdb.com."""
        if not self._priv_key:
            return ""
        h = SHA256.new(data_str.encode("utf-8"))
        sig = pkcs1_15.new(self._priv_key).sign(h)
        return base64.b64encode(sig).decode("ascii")

    def _get_local_time(self) -> str:
        tz = timezone(timedelta(hours=7))
        now = datetime.now(tz)
        return now.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + " +0700"

    def get_token(self, custom_token: Optional[str] = None, language: str = "in") -> Dict[str, Any]:
        """
        Retrieves or bootstraps a DramaBox app session token.
        Supports custom user VIP tokens from config.json or runtime parameter.
        """
        now = time.time()
        token_to_use = custom_token or self.custom_token

        if not token_to_use:
            cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
            if os.path.exists(cfg_path):
                try:
                    with open(cfg_path, "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                        token_to_use = cfg.get("dramabox_token")
                except Exception:
                    pass

        if token_to_use:
            return {
                "token": token_to_use.strip(),
                "device_id": str(uuid.uuid4()),
                "android_id": f"00000000{secrets.token_hex(8)}00000000",
                "instance_id": secrets.token_hex(16),
                "afid": f"{int(now*1000)}-{secrets.randbelow(int(1e16))}",
                "ins": str(int(now * 1000))
            }

        if self._cached_token_data and now < self._token_expiry - 300:
            return self._cached_token_data

        timestamp = int(now * 1000)
        device_id = str(uuid.uuid4())
        android_id = f"00000000{secrets.token_hex(8)}00000000"
        instance_id = secrets.token_hex(16)
        afid = f"{timestamp}-{secrets.randbelow(int(1e16))}"
        ins = str(int(now * 1000))

        payload = {"distinctId": None}
        body = json.dumps(payload, separators=(',', ':'))
        sign_payload = f"timestamp={timestamp}{body}{device_id}{android_id}"
        sn = self._sign_payload(sign_payload)

        headers = {
            "accept-encoding": "gzip",
            "active-time": str(secrets.randbelow(60000)),
            "afid": afid,
            "android-id": android_id,
            "apn": "0",
            "brand": "Xiaomi",
            "build": "Build/QQ3A.200805.001",
            "cid": "DAUAG1064236",
            "content-type": "application/json; charset=UTF-8",
            "country-code": "ID",
            "current-language": language,
            "device-id": device_id,
            "device-score": "55",
            "ins": ins,
            "instanceid": instance_id,
            "is_emulator": "0",
            "is_root": "1",
            "is_vpn": "1",
            "language": language,
            "lat": "0",
            "local-time": self._get_local_time(),
            "locale": "in_ID",
            "mbid": "60000000000",
            "mcc": "510",
            "mchid": "DAUAG1050238",
            "md": "V2309A",
            "mf": "VIVO",
            "nchid": "DRA1000000",
            "ov": "9",
            "over-flow": "new-fly",
            "p": "51",
            "package-name": "com.storymatrix.drama",
            "pline": "ANDROID",
            "srn": "900x1600",
            "store-source": "store_google",
            "time-zone": "+0800",
            "tn": "",
            "tz": "-480",
            "user-agent": "okhttp/4.10.0",
            "userid": "359146421",
            "version": "490",
            "vn": "4.9.0",
            "sn": sn
        }

        url = f"{self.SAPI_BASE_URL}/drama-box/ap001/bootstrap?timestamp={timestamp}"
        data = self._sapi_post(url, data=body, headers=headers, timeout=12)
        token = data.get("data", {}).get("user", {}).get("token")
        if not token:
            raise RuntimeError("DramaBox bootstrap failed to return user token")

        self._cached_token_data = {
            "token": token,
            "device_id": device_id,
            "android_id": android_id,
            "instance_id": instance_id,
            "afid": afid,
            "ins": ins
        }
        self._token_expiry = now + 86400
        return self._cached_token_data

    @staticmethod
    def is_dramabox(input_str: str) -> bool:
        if not input_str:
            return False
        s = str(input_str).strip().lower()
        if "dramabox" in s or "dramaboxdb" in s:
            return True
        if re.fullmatch(r"4[0-9]{10}", s):
            return True
        return False

    @staticmethod
    def extract_book_id(url_or_str: str) -> Optional[str]:
        if not url_or_str:
            return None
        text = str(url_or_str).strip()
        if re.fullmatch(r"\d{8,14}", text):
            return text

        m = re.search(r"/(?:movie|ep|book|video)/(\d+)", text)
        if m:
            return m.group(1)

        m = re.search(r"[?&](?:bookId|book_id|id)=(\d+)", text)
        if m:
            return m.group(1)

        return None

    def _extract_next_data(self, html: str) -> Optional[Dict[str, Any]]:
        m = re.search(r"<script[^>]*id=\"__NEXT_DATA__\"[^>]*>(.*?)</script>", html)
        if not m:
            m = re.search(r"__NEXT_DATA__\s*=\s*(.*?)</script>", html)
        if not m:
            return None
        try:
            return json.loads(m.group(1))
        except Exception:
            return None

    def _fetch_sapi_batch(self, token_info: dict, book_id: str, index: int, language: str = "in") -> dict:
        """Calls SAPI batch/load endpoint with mobile device fingerprint & RSA signature."""
        timestamp = int(time.time() * 1000)
        payload = {
            "boundaryIndex": 0,
            "comingPlaySectionId": -1,
            "index": index,
            "currencyPlaySourceName": "首页发现_Untukmu_推荐列表",
            "rid": "",
            "enterReaderChapterIndex": 0,
            "loadDirection": 1,
            "startUpKey": "10942710-5e9e-48f2-8927-7c387e6f5fac",
            "bookId": str(book_id),
            "currencyPlaySource": "discover_175_rec",
            "needEndRecommend": 0,
            "preLoad": False,
            "pullCid": ""
        }
        body = json.dumps(payload, separators=(',', ':'))
        tn_value = f"Bearer {token_info['token']}"
        sign_payload = f"timestamp={timestamp}{body}{token_info['device_id']}{token_info['android_id']}{tn_value}"
        sn = self._sign_payload(sign_payload)

        headers = {
            "accept-encoding": "gzip",
            "active-time": str(secrets.randbelow(60000)),
            "afid": token_info["afid"],
            "android-id": token_info["android_id"],
            "apn": "0",
            "brand": "Xiaomi",
            "build": "Build/QQ3A.200805.001",
            "cid": "DAUAG1064236",
            "content-type": "application/json; charset=UTF-8",
            "country-code": "ID",
            "current-language": language,
            "device-id": token_info["device_id"],
            "device-score": "55",
            "ins": token_info["ins"],
            "instanceid": token_info["instance_id"],
            "is_emulator": "0",
            "is_root": "1",
            "is_vpn": "1",
            "language": language,
            "lat": "0",
            "local-time": self._get_local_time(),
            "locale": "in_ID",
            "mbid": "60000000000",
            "mcc": "510",
            "mchid": "DAUAG1050238",
            "md": "V2309A",
            "mf": "VIVO",
            "nchid": "DRA1000000",
            "ov": "9",
            "over-flow": "new-fly",
            "p": "51",
            "package-name": "com.storymatrix.drama",
            "pline": "ANDROID",
            "srn": "900x1600",
            "store-source": "store_google",
            "time-zone": "+0800",
            "tn": tn_value,
            "tz": "-480",
            "user-agent": "okhttp/4.10.0",
            "userid": "359146421",
            "version": "490",
            "vn": "4.9.0",
            "sn": sn
        }
        url = f"{self.SAPI_BASE_URL}/drama-box/chapterv2/batch/load?timestamp={timestamp}"
        return self._sapi_post(url, data=body, headers=headers, timeout=12)

    def _fetch_sapi_detail(self, token_info: dict, book_id: str, language: str = "in") -> dict:
        """Calls SAPI chapterv2/detail endpoint for complete catalog of all chapter IDs."""
        timestamp = int(time.time() * 1000)
        payload = {"bookId": str(book_id)}
        body = json.dumps(payload, separators=(',', ':'))
        tn_value = f"Bearer {token_info['token']}"
        sign_payload = f"timestamp={timestamp}{body}{token_info['device_id']}{token_info['android_id']}{tn_value}"
        sn = self._sign_payload(sign_payload)

        headers = {
            "accept-encoding": "gzip",
            "active-time": str(secrets.randbelow(60000)),
            "afid": token_info["afid"],
            "android-id": token_info["android_id"],
            "apn": "0",
            "brand": "Xiaomi",
            "build": "Build/QQ3A.200805.001",
            "cid": "DAUAG1064236",
            "content-type": "application/json; charset=UTF-8",
            "country-code": "ID",
            "current-language": language,
            "device-id": token_info["device_id"],
            "device-score": "55",
            "ins": token_info["ins"],
            "instanceid": token_info["instance_id"],
            "is_emulator": "0",
            "is_root": "1",
            "is_vpn": "1",
            "language": language,
            "lat": "0",
            "local-time": self._get_local_time(),
            "locale": "in_ID",
            "mbid": "60000000000",
            "mcc": "510",
            "mchid": "DAUAG1050238",
            "md": "V2309A",
            "mf": "VIVO",
            "nchid": "DRA1000000",
            "ov": "9",
            "over-flow": "new-fly",
            "p": "51",
            "package-name": "com.storymatrix.drama",
            "pline": "ANDROID",
            "srn": "900x1600",
            "store-source": "store_google",
            "time-zone": "+0800",
            "tn": tn_value,
            "tz": "-480",
            "user-agent": "okhttp/4.10.0",
            "userid": "359146421",
            "version": "490",
            "vn": "4.9.0",
            "sn": sn
        }
        url = f"{self.SAPI_BASE_URL}/drama-box/chapterv2/detail?timestamp={timestamp}"
        return self._sapi_post(url, data=body, headers=headers, timeout=12)

    def get_drama_detail(self, book_id: str, custom_token: Optional[str] = None) -> Dict[str, Any]:
        """
        Fetches full metadata and all chapter entries for a DramaBox series.
        Combines Web SSR metadata with SAPI 1080p direct stream resolution.
        """
        # Step 1: Scrape Web SSR for title, cover, synopsis, tags
        book_info = {}
        ssr_chapters = []
        web_html = ""
        try:
            url = f"{self.BASE_URL}/movie/{book_id}"
            r = self.session.get(url, timeout=12)
            if r.status_code == 200:
                web_html = r.text
                data = self._extract_next_data(web_html)
                if data:
                    page_props = data.get("props", {}).get("pageProps", {})
                    book_info = page_props.get("bookInfo", {})
                    ssr_chapters = page_props.get("chapterList", [])
        except Exception as e:
            print(f"[DramaboxClient] Web SSR warning: {e}")

        # Step 2: Query SAPI for high-definition 1080p streams & complete episode list
        sapi_stream_map = {}
        total_ep_count = len(ssr_chapters)
        catalog_list = []

        try:
            token_info = self.get_token(custom_token=custom_token)

            # Query complete catalog (all 40, 80, 100 chapters)
            detail_res = self._fetch_sapi_detail(token_info, book_id)
            if detail_res.get("data") and detail_res["data"].get("list"):
                catalog_list = detail_res["data"]["list"]
                total_ep_count = max(total_ep_count, len(catalog_list))
            if detail_res.get("data", {}).get("chapterCount"):
                total_ep_count = max(total_ep_count, int(detail_res["data"]["chapterCount"]))

            # Query batch load — iterate every 4 chapters across full range (not sparse steps)
            # Step by 4 since DramaBox returns 4 chapters per batch call.
            # Do NOT break early on paywall guard; use total_ep_count as the ceiling.
            seen_cids: set = set()
            idx = 1
            consecutive_empty = 0
            while idx <= total_ep_count + 4:
                try:
                    b_data = self._fetch_sapi_batch(token_info, book_id, index=idx)
                    items = b_data.get("data", {}).get("chapterList", [])
                    if b_data.get("data", {}).get("chapterCount"):
                        total_ep_count = max(total_ep_count, int(b_data["data"]["chapterCount"]))
                    if not items:
                        consecutive_empty += 1
                        if consecutive_empty >= 3:
                            break
                        idx += 4
                        continue
                    consecutive_empty = 0

                    for item in items:
                        cid = str(item.get("chapterId", ""))
                        c_idx = item.get("chapterIndex")
                        if cid in seen_cids:
                            continue
                        if cid:
                            seen_cids.add(cid)
                        cdn_list = item.get("cdnList", [])
                        best_url = ""
                        if cdn_list:
                            cdn = next((c for c in cdn_list if c.get("isDefault") == 1), cdn_list[0])
                            vpaths = cdn.get("videoPathList", [])
                            if vpaths:
                                pref = (
                                    next((v for v in vpaths if v.get("quality") == 1080), None) or
                                    next((v for v in vpaths if v.get("isDefault") == 1), None) or
                                    next((v for v in vpaths if v.get("quality") == 720), None) or
                                    vpaths[0]
                                )
                                best_url = pref.get("videoPath", "")

                        if best_url:
                            if cid:
                                sapi_stream_map[cid] = best_url
                            if c_idx is not None:
                                sapi_stream_map[f"idx_{c_idx}"] = best_url

                    idx += 4
                except Exception as ex_b:
                    print(f"[DramaboxClient] Batch load at idx {idx} warning: {ex_b}")
                    idx += 4

        except Exception as e_sapi:
            print(f"[DramaboxClient] SAPI resolution warning: {e_sapi}")

        # Step 3: Build unified episode list
        chapters = []
        unlocked_count = 0

        # Build list based on SAPI catalog if available, or SSR chapters
        num_episodes = max(total_ep_count, len(ssr_chapters), len(catalog_list))

        for idx in range(num_episodes):
            ssr_item = ssr_chapters[idx] if idx < len(ssr_chapters) else {}
            cat_item = catalog_list[idx] if idx < len(catalog_list) else {}

            ch_id = str(cat_item.get("chapterId") or ssr_item.get("id") or (idx + 1))
            display_num = idx + 1

            # Resolve video URL: check SAPI 1080p stream first, then SSR mp4/m3u8, then bypass_mgr
            resolved_url = (
                sapi_stream_map.get(ch_id) or
                sapi_stream_map.get(f"idx_{idx}") or
                ssr_item.get("mp4") or
                ssr_item.get("m3u8Url")
            )

            if not resolved_url and self.bypass_mgr and web_html:
                try:
                    resolved_url = (
                        self.bypass_mgr.get_free_url(web_html, ch_id) or
                        self.bypass_mgr.find_matching_url(web_html, ch_id)
                    )
                except Exception:
                    pass

            is_unlocked = bool(resolved_url)
            if is_unlocked:
                unlocked_count += 1

            dur = ssr_item.get("duration") or 90000
            dur_sec = dur // 1000 if dur > 1000 else dur
            dur_str = f"{dur_sec // 60}:{dur_sec % 60:02d}" if dur_sec > 0 else "01:30"

            chapters.append({
                "chapter_id": ch_id,
                "index": idx,
                "display_index": display_num,
                "name": f"ភាគ {display_num} (Episode {display_num})",
                "duration": dur,
                "duration_str": dur_str,
                "unlocked": is_unlocked,
                "video_url": resolved_url,
                "cover": ssr_item.get("cover") or book_info.get("coverWap") or ""
            })

        tags = []
        if isinstance(book_info.get("tagV3"), dict):
            tags = list(book_info["tagV3"].values())
        elif isinstance(book_info.get("tags"), list):
            tags = book_info["tags"]
        elif isinstance(book_info.get("typeTwoList"), list):
            tags = [t.get("name") for t in book_info["typeTwoList"] if t.get("name")]

        cover = (
            book_info.get("coverWap") or
            book_info.get("cover") or
            book_info.get("coverCutWap") or
            (chapters[0].get("cover") if chapters else "")
        )

        title = book_info.get("bookName") or f"DramaBox #{book_id}"

        return {
            "platform": "dramabox",
            "series_id": str(book_id),
            "book_id": str(book_id),
            "title": title,
            "cover": cover,
            "badge": f"DramaBox • {len(chapters)} ភាគពេញ",
            "intro": (book_info.get("introduction") or "").strip(),
            "tags": tags[:6],
            "author": book_info.get("author", ""),
            "rating": str(book_info.get("commentScore") or book_info.get("ratings") or "8.8"),
            "episode_count": len(chapters),
            "unlocked_count": unlocked_count,
            "episodes": chapters
        }

    def get_chapter_video_url(self, book_id: str, chapter_index: int, custom_token: Optional[str] = None) -> Optional[str]:
        """
        Dynamically fetches direct 1080p stream URL for a specific chapter index.
        First tries Mobile SAPI API. If unavailable, falls back to Web SSR and bypass_src extractors.
        """
        try:
            token_info = self.get_token(custom_token=custom_token)
            req_index = max(1, chapter_index)
            b_data = self._fetch_sapi_batch(token_info, str(book_id), index=req_index)
            items = b_data.get("data", {}).get("chapterList", [])
            for item in items:
                if item.get("chapterIndex") == chapter_index:
                    cdn_list = item.get("cdnList", [])
                    if cdn_list:
                        cdn = next((c for c in cdn_list if c.get("isDefault") == 1), cdn_list[0])
                        vpaths = cdn.get("videoPathList", [])
                        if vpaths:
                            pref = (
                                next((v for v in vpaths if v.get("quality") == 1080), None) or
                                next((v for v in vpaths if v.get("isDefault") == 1), None) or
                                next((v for v in vpaths if v.get("quality") == 720), None) or
                                vpaths[0]
                            )
                            v_url = pref.get("videoPath")
                            if v_url:
                                return v_url
        except Exception as e:
            print(f"[DramaboxClient] SAPI get_chapter_video_url error: {e}")

        # Fallback to bypass_src manager (Web SSR, Script scan, JSON-LD, MP4, Segments)
        if self.bypass_mgr:
            try:
                ep_id = ""
                detail = self.get_drama_detail(str(book_id))
                if detail and "episodes" in detail:
                    target_ep = next(
                        (e for e in detail["episodes"] if e.get("display_index") == chapter_index or e.get("index") == chapter_index),
                        None,
                    )
                    if target_ep:
                        ep_id = str(target_ep.get("id") or target_ep.get("chapter_id") or "")
                        if target_ep.get("video_url") and not target_ep.get("is_locked"):
                            return target_ep["video_url"]

                page_url = f"{self.BASE_URL}/drama/{book_id}"
                r = self.session.get(page_url, timeout=15)
                if r.status_code == 200:
                    html = r.text
                    if ep_id:
                        # 1. Matching URL from __NEXT_DATA__
                        m_url = self.bypass_mgr.find_matching_url(html, ep_id)
                        if m_url:
                            return m_url
                        # 2. Free URL from JSON-LD / MP4 / Script scan
                        f_url = self.bypass_mgr.get_free_url(html, ep_id)
                        if f_url:
                            return f_url
                        # 3. Segments protocol bypass URL
                        seg_url = self.bypass_mgr.build_bypass_url(ep_id, html)
                        if seg_url:
                            return seg_url
            except Exception as e:
                print(f"[DramaboxClient] bypass fallback error: {e}")

        return None

    def search_dramas(self, query: str) -> List[Dict[str, Any]]:
        clean_q = query.strip()
        extracted_id = self.extract_book_id(clean_q)
        if extracted_id:
            try:
                detail = self.get_drama_detail(extracted_id)
                return [{
                    "platform": "dramabox",
                    "series_id": detail["series_id"],
                    "book_id": detail["book_id"],
                    "title": detail["title"],
                    "cover": detail["cover"],
                    "badge": f"DramaBox • {detail['episode_count']} ភាគពេញ",
                    "episode_cnt": detail["episode_count"],
                    "unlocked_count": detail["unlocked_count"],
                    "intro": detail["intro"],
                    "tags": detail["tags"]
                }]
            except Exception as e:
                print(f"[DramaboxClient] Direct ID lookup error: {e}")

        # Search via web search page
        url = f"{self.BASE_URL}/search?searchValue={requests.utils.quote(clean_q)}"
        try:
            r = self.session.get(url, timeout=15)
            if r.status_code != 200:
                return []
            data = self._extract_next_data(r.text)
            if not data:
                return []

            page_props = data.get("props", {}).get("pageProps", {})
            book_list = page_props.get("bookList", [])

            results = []
            for b in book_list:
                b_id = str(b.get("bookId", ""))
                if not b_id:
                    continue
                cover = b.get("coverWap") or b.get("cover") or b.get("coverCutWap") or ""
                tags = []
                if isinstance(b.get("tagV3"), dict):
                    tags = list(b["tagV3"].values())
                elif isinstance(b.get("typeTwoList"), list):
                    tags = [t.get("name") for t in b["typeTwoList"] if t.get("name")]

                total_eps = b.get("totalChapterNum") or b.get("chapterCount") or 0
                free_eps = b.get("freeChapterNum", 0)

                results.append({
                    "platform": "dramabox",
                    "series_id": b_id,
                    "book_id": b_id,
                    "title": b.get("bookName") or f"Drama #{b_id}",
                    "cover": cover,
                    "badge": f"DramaBox • {total_eps} ភាគពេញ",
                    "episode_cnt": total_eps,
                    "unlocked_count": free_eps,
                    "intro": (b.get("introduction") or "").strip(),
                    "tags": tags[:4]
                })
            return results
        except Exception as exc:
            print(f"[DramaboxClient] Search error: {exc}")
            return []

    def get_genres(self) -> List[Dict[str, str]]:
        url = f"{self.BASE_URL}/genres/204"
        try:
            r = self.session.get(url, timeout=15)
            if r.status_code != 200:
                return []
            data = self._extract_next_data(r.text)
            if not data:
                return []
            KM_GENRES = {
                "all": "ទាំងអស់",
                "All": "ទាំងអស់",
                "Hot": "ពេញនិយម",
                "Trending": "កំពុងពេញនិយម",
                "Werewolves": "មនុស្សចចក",
                "Werewolf": "មនុស្សចចក",
                "Avenge": "វាយបកសងសឹក",
                "Revenge": "សងសឹក",
                "Divine Tycoon": "មហាសេដ្ឋីកំពូល",
                "Sudden Wealth": "មានស្តុកស្តម្ភភ្លាមៗ",
                "Wealthy": "អភិជនមានបាន",
                "Love Triangle": "ស្នេហាត្រីកោណ",
                "Paranormal": "វិញ្ញាណអរូបី",
                "Cinderella": "ស៊ីនដឺរេឡា",
                "Underdog Rise": "ងើបឈរពីភាពកំសត់",
                "Son-in-Law": "កូនប្រសារត្រកូលធំ",
                "Secret Identity": "លាក់អត្តសញ្ញាណ",
                "Concealed Identity": "លាក់អត្តសញ្ញាណ",
                "Disguise": "ក្លែងបន្លំខ្លួន",
                "Second-chance Love": "ស្នេហ៍ឱកាសទីពីរ",
                "Comedy": "កំប្លុកកំប្លែង",
                "Humor": "សើចសប្បាយ",
                "Marriage": "អាពាហ៍ពិពាហ៍",
                "Contract Marriage": "អាពាហ៍ពិពាហ៍កិច្ចសន្យា",
                "Marriage Before Love": "រៀបការមុនស្រឡាញ់ក្រោយ",
                "Love After Marriage": "ស្នេហ៍ក្រោយរៀបការ",
                "Contract Lover": "គូស្នេហ៍កិច្ចសន្យា",
                "Mafia": "ម៉ាហ្វីយ៉ា",
                "Forbidden Love": "ស្នេហាហាមឃាត់",
                "Uplifting Series": "ជីវិតតស៊ូ",
                "Strong Female Lead": "តួស្រីឆ្នើម",
                "Romance": "មនោសញ្ចេតនា",
                "Sweet Romance": "ស្នេហាផ្អែមល្ហែម",
                "Sweet Love": "ស្នេហាផ្អែមល្ហែម",
                "Bitter Love": "ស្នេហាជូរចត់",
                "Turbulent Love": "ស្នេហារលកខ្យល់",
                "Toxic Love": "ស្នេហាឈឺចាប់",
                "Toxic Relationship": "ទំនាក់ទំនងឈឺចាប់",
                "CEO": "នាយកប្រតិបត្តិ CEO",
                "Fantasy": "ស្រមើស្រមៃអស្ចារ្យ",
                "Soulmate": "គូព្រេងវាសនា",
                "Destiny": "វាសនា",
                "Counterattack": "វាយបកយកជ័យ",
                "Comeback": "វិលមកសងសឹក",
                "Suspense": "រឿងអាថ៌កំបាំង",
                "Mystery": "អាថ៌កំបាំង",
                "Betrayal": "ការក្បត់",
                "Urban": "ទីក្រុងសម័យថ្មី",
                "Super Power": "ថាមពលអស្ចារ្យ",
                "Enemies to Lovers": "ពីសត្រូវក្លាយជាគូស្នេហ៍",
                "Billionaire": "មហាសេដ្ឋី",
                "Hatred": "គំនុំគុំកួន",
                "Alternative History": "ប្រវត្តិសាស្ត្រឆ្លាស់",
                "Badboy": "កំលោះខូច",
                "Rebirth": "ចាប់ជាតិថ្មី",
                "Small Potato": "មនុស្សសាមញ្ញ",
                "Misunderstanding": "ការយល់ច្រឡំ",
                "Family": "គ្រួសារ",
                "Time Travel": "ឆ្លងភពឆ្លងសម័យ",
                "Historical": "បុរាណ",
                "Supernatural": "អរូបីអព្ភូតហេតុ",
                "Twisted": "ស្មុគស្មាញ"
            }
            types = data.get("props", {}).get("pageProps", {}).get("types", [])
            out = []
            for t in types:
                t_id = str(t.get("id"))
                t_name = str(t.get("name") or "")
                if t_id and t_name:
                    if t_id == "0":
                        t_id = "204"
                    km_name = KM_GENRES.get(t_name, t_name)
                    out.append({"id": t_id, "name": km_name})
            return out
        except Exception as e:
            print(f"[DramaboxClient] get_genres error: {e}")
            return []

    def get_genre_dramas(self, type_two_id: str = "204", page: int = 1) -> Dict[str, Any]:
        """
        Fetches dramas for a specific genre and page number (1, 2, 3, etc.).
        Returns dictionary with items, current page, total pages, and has_more flag.
        """
        clean_genre = "204" if str(type_two_id) in ("0", "204") else str(type_two_id)
        if page <= 1:
            url = f"{self.BASE_URL}/genres/{clean_genre}"
        else:
            url = f"{self.BASE_URL}/genres/{clean_genre}/{page}"

        try:
            r = self.session.get(url, timeout=15)
            if r.status_code != 200:
                return {"items": [], "page": page, "pages": 1, "genre_id": clean_genre, "has_more": False}
            data = self._extract_next_data(r.text)
            if not data:
                return {"items": [], "page": page, "pages": 1, "genre_id": clean_genre, "has_more": False}

            page_props = data.get("props", {}).get("pageProps", {})
            book_list = page_props.get("bookList", [])
            total_pages = int(page_props.get("pages") or 1)

            results = []
            for b in book_list:
                b_id = str(b.get("bookId", ""))
                if not b_id:
                    continue
                cover = b.get("cover") or b.get("coverWap") or ""
                tags = [t.get("name") for t in b.get("typeTwoList", []) if t.get("name")]
                total_eps = b.get("chapterCount", 0)
                results.append({
                    "platform": "dramabox",
                    "series_id": b_id,
                    "book_id": b_id,
                    "title": b.get("bookName") or f"Drama #{b_id}",
                    "cover": cover,
                    "badge": f"DramaBox • {total_eps} ភាគពេញ",
                    "episode_cnt": total_eps,
                    "intro": (b.get("introduction") or "").strip(),
                    "tags": tags[:4]
                })

            return {
                "items": results,
                "page": page,
                "pages": total_pages,
                "genre_id": clean_genre,
                "has_more": page < total_pages
            }
        except Exception as e:
            print(f"[DramaboxClient] get_genre_dramas error: {e}")
            return {"items": [], "page": page, "pages": 1, "genre_id": clean_genre, "has_more": False}

    def get_featured_dramas(self) -> List[Dict[str, Any]]:
        res = self.get_genre_dramas("204", 1)
        return res.get("items", [])

    def _download_segments(
        self,
        seg_url: str,
        dest_path: str,
        progress_callback: Optional[Callable[[int, int, float], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> bool:
        """Download bypass segments:// protocol and mux into MP4 using ffmpeg."""
        try:
            _, payload = seg_url.split("://", 1)
            parts = payload.split("|", 2)
            if len(parts) != 3:
                return False
            base_path, chapter_id, auth_params = parts
            cdn_headers = {
                "Referer": "https://www.dramaboxdb.com/",
                "User-Agent": self.HEADERS["User-Agent"]
            }

            # Probe resolution suffix (.720p or .480p or empty)
            res_suffix = ".720p"
            for sfx in [".720p", ".480p", ""]:
                test_url = f"{base_path}/{chapter_id}{sfx}-00001.ts?{auth_params}"
                if not test_url.startswith("http"):
                    test_url = f"https://{test_url}"
                try:
                    probe = self.session.head(test_url, headers=cdn_headers, timeout=8)
                    if probe.status_code == 200:
                        res_suffix = sfx
                        break
                except Exception:
                    continue

            # Probe segment count
            seg_count = 0
            for i in range(1, 250):
                if cancel_check and cancel_check():
                    return False
                seg_name = f"{chapter_id}{res_suffix}-{i:05d}.ts"
                url = f"{base_path}/{seg_name}?{auth_params}"
                if not url.startswith("http"):
                    url = f"https://{url}"
                try:
                    p = self.session.head(url, headers=cdn_headers, timeout=8)
                    if p.status_code == 200:
                        seg_count = i
                    elif p.status_code in (401, 403) and i == 1:
                        if self.bypass_mgr and self.bypass_mgr.cache._cached_auth:
                            auth_params = self.bypass_mgr.cache._cached_auth
                            retry_url = f"{base_path}/{seg_name}?{auth_params}"
                            p2 = self.session.head(retry_url, headers=cdn_headers, timeout=8)
                            if p2.status_code == 200:
                                seg_count = i
                    else:
                        break
                except Exception:
                    break

            if seg_count == 0:
                seg_count = 50

            temp_ts = dest_path + ".temp.ts"
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)
            total_written = 0
            start_time = time.time()

            with open(temp_ts, "wb") as f:
                for i in range(1, seg_count + 1):
                    if cancel_check and cancel_check():
                        if os.path.exists(temp_ts):
                            os.remove(temp_ts)
                        return False
                    seg_name = f"{chapter_id}{res_suffix}-{i:05d}.ts"
                    url = f"{base_path}/{seg_name}?{auth_params}"
                    if not url.startswith("http"):
                        url = f"https://{url}"
                    seg_data = None
                    for _ in range(3):
                        if cancel_check and cancel_check():
                            break
                        try:
                            r = self.session.get(url, headers=cdn_headers, timeout=25)
                            if r.status_code == 200 and len(r.content) > 0:
                                seg_data = r.content
                                break
                            elif r.status_code == 404:
                                break
                        except Exception:
                            time.sleep(1)

                    if seg_data is None:
                        if i == 1:
                            return False
                        break

                    f.write(seg_data)
                    total_written += len(seg_data)
                    elapsed = max(time.time() - start_time, 0.001)
                    speed = total_written / elapsed
                    if progress_callback:
                        progress_callback(i * 1024 * 1024, seg_count * 1024 * 1024, speed)

            if total_written > 0:
                ff = get_ffmpeg_path()
                try:
                    subprocess.run(
                        [ff, "-y", "-i", temp_ts, "-c", "copy", dest_path],
                        check=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                    if os.path.exists(temp_ts):
                        os.remove(temp_ts)
                    return True
                except Exception:
                    if os.path.exists(dest_path):
                        os.remove(dest_path)
                    os.rename(temp_ts, dest_path)
                    return True

            if os.path.exists(temp_ts):
                os.remove(temp_ts)
            return False
        except Exception as e:
            print(f"[DramaboxClient] _download_segments error: {e}")
            return False

    def _download_m3u8(
        self,
        m3u8_url: str,
        dest_path: str,
        progress_callback: Optional[Callable[[int, int, float], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> bool:
        """Download M3U8 stream using ffmpeg with progress."""
        ff = get_ffmpeg_path()
        temp_dest = dest_path + ".m3u8.mp4"
        try:
            cmd = [
                ff, "-y",
                "-headers", f"User-Agent: {self.HEADERS['User-Agent']}\r\nReferer: https://www.dramaboxdb.com/\r\n",
                "-i", m3u8_url,
                "-c", "copy",
                "-bsf:a", "aac_adtstoasc",
                temp_dest
            ]
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            while proc.poll() is None:
                if cancel_check and cancel_check():
                    proc.kill()
                    if os.path.exists(temp_dest):
                        os.remove(temp_dest)
                    return False
                time.sleep(0.5)
                if progress_callback and os.path.exists(temp_dest):
                    sz = os.path.getsize(temp_dest)
                    progress_callback(sz, max(sz, 15 * 1024 * 1024), 500000.0)

            if proc.returncode == 0 and os.path.exists(temp_dest) and os.path.getsize(temp_dest) > 1000:
                if os.path.exists(dest_path):
                    os.remove(dest_path)
                os.rename(temp_dest, dest_path)
                if progress_callback:
                    final_sz = os.path.getsize(dest_path)
                    progress_callback(final_sz, final_sz, 0.0)
                return True
        except Exception as e:
            print(f"[DramaboxClient] _download_m3u8 error: {e}")
            if os.path.exists(temp_dest):
                try:
                    os.remove(temp_dest)
                except OSError:
                    pass
        return False

    def download_chapter(
        self,
        url: str,
        dest_path: str,
        progress_callback: Optional[Callable[[int, int, float], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> bool:
        if url.startswith("segments://"):
            return self._download_segments(url, dest_path, progress_callback, cancel_check)
        if ".m3u8" in url.lower():
            return self._download_m3u8(url, dest_path, progress_callback, cancel_check)
        temp_dest = dest_path + ".part"
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)

        try:
            req_headers = dict(self.HEADERS)
            start_byte = 0
            if os.path.exists(temp_dest):
                start_byte = os.path.getsize(temp_dest)
                req_headers["Range"] = f"bytes={start_byte}-"

            with self.session.get(url, headers=req_headers, stream=True, timeout=30) as r:
                if r.status_code not in (200, 206):
                    if r.status_code == 416:
                        start_byte = 0
                        req_headers.pop("Range", None)
                        r = self.session.get(url, headers=req_headers, stream=True, timeout=30)
                    else:
                        raise RuntimeError(f"CDN download HTTP {r.status_code}")

                total_size = start_byte
                content_len = r.headers.get("content-length")
                if content_len:
                    total_size += int(content_len)

                downloaded = start_byte
                last_time = time.time()
                last_downloaded = downloaded

                mode = "ab" if start_byte > 0 else "wb"
                with open(temp_dest, mode) as f:
                    for chunk in r.iter_content(chunk_size=1024 * 64):
                        if cancel_check and cancel_check():
                            return False
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            now = time.time()
                            elapsed = now - last_time
                            if elapsed >= 0.25 or downloaded == total_size:
                                speed = (downloaded - last_downloaded) / max(elapsed, 0.001)
                                if progress_callback:
                                    progress_callback(downloaded, total_size, speed)
                                last_time = now
                                last_downloaded = downloaded

            if os.path.exists(dest_path):
                os.remove(dest_path)
            os.rename(temp_dest, dest_path)
            return True

        except Exception as e:
            print(f"[DramaboxClient] download_chapter error: {e}")
            if os.path.exists(temp_dest):
                try:
                    os.remove(temp_dest)
                except OSError:
                    pass
            return False
