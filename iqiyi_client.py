import os
import re
import sys
import time
import json
import hashlib
import subprocess
from pathlib import Path
from urllib.parse import urlencode, quote, urljoin
from typing import Optional, Dict, Any, List, Tuple, Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests

try:
    import browser_cookie3
    _BROWSER_COOKIE3_AVAILABLE = True
except ImportError:
    browser_cookie3 = None
    _BROWSER_COOKIE3_AVAILABLE = False

try:
    import rookiepy
    _ROOKIEPY_AVAILABLE = True
except ImportError:
    rookiepy = None
    _ROOKIEPY_AVAILABLE = False

try:
    from iq_bypass import IQComBypassManager
except ImportError:
    IQComBypassManager = None

try:
    from iqiyi_vip_resolver import IQIYIVipResolver
except ImportError:
    IQIYIVipResolver = None


def get_ffmpeg_path() -> str:
    local_ffmpeg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg.exe")
    if os.path.exists(local_ffmpeg):
        return local_ffmpeg
    return "ffmpeg"


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/*?:"<>|]', "", name)
    cleaned = cleaned.strip().replace("\n", " ").replace("\r", " ")
    return cleaned or "iqiyi_video"


def is_valid_stream(url: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    u = url.lower().strip()
    if any(ext in u for ext in [".jpg", ".jpeg", ".png", ".webp", ".gif", ".css", ".js"]):
        return False
    if "/play/" in u or "/album/" in u or u.endswith(".html") or "/v_" in u:
        return False
    return ".m3u8" in u or ".mp4" in u or "tmts" in u or "dash" in u or "m3utx" in u


class IQIYIClient:
    BASE_HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Referer": "https://www.iqiyi.com/",
        "Origin": "https://www.iqiyi.com",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }

    MOBILE_HEADERS = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1",
        "Referer": "https://m.iqiyi.com/",
    }

    QUALITY_MAP = {
        "270p": 1,
        "480p": 2,
        "720p": 4,
        "1080p": 17,
        "4k": 21,
    }

    VIP_ERROR_CODES = {"A00111", "A00109", "A00110", "A00004", "Q00301"}

    PARSE_APIS = [
        "https://jx.202617.xyz/tv.php?url=",
        "https://bfq.txnp.cn/player?url=",
        "https://free.maccms.xyz/?url=",
        "https://jx.hls.one/?url=",
        "https://jx.m3u8.tv/jiexi/?url=",
        "https://www.8090g.cn/jiexi/?url=",
        "https://jx.2s0.cn/player/?url=",
        "https://jx.jsonplayer.com/player/?url=",
        "https://svip.bljiex.cc/?v=",
        "https://z1.im1907.top/?jx=",
        "https://jx.qqwtt.com/?url=",
        "https://www.ckplayer.vip/jiexi/?url=",
        "https://www.pangujiexi.com/jiexi/?url=",
        "https://dmjx.m3u8.tv/?url=",
        "https://www.playm3u8.cn/jiexi.php?url=",
        "https://www.yemu.xyz/?url=",
        "https://api.qianqi.net/vip/?url=",
        "https://yparse.ik9.cc/index.php?url=",
        "https://jx.yangtu.top/?url=",
        "https://jx.we-vip.com/?url=",
        "https://vip.mpos.ren/v/?url=",
        "https://www.ckmov.com/?url=",
        "https://jx.playerjy.com/?url=",
        "https://jx.xmflv.com/?url=",
        "https://jx.yparse.com/index.php?url=",
        "https://jx.iztyy.com/Bei/?url=",
        "https://www.8090.la/8090/?url=",
        "https://bd.jx.cn/?url=",
        "https://jx.973973.xyz/?url=",
    ]

    STREAM_PATTERNS = [
        r'(https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*)',
        r'(https?://[^\s"\'<>\\]+/index\.m3u8[^\s"\'<>\\]*)',
        r'["\'](https?://[^"\']+\.m3u8[^"\']*)["\']',
        r'["\'](https?://[^"\']+\.mp4[^"\']*)["\']',
        r'src\s*=\s*["\'](https?://[^"\']+\.(?:m3u8|mp4)[^"\']*)["\']',
        r'url\s*[:=]\s*["\'](https?://[^"\']+)["\']',
        r'playurl\s*[:=]\s*["\'](https?://[^"\']+)["\']',
        r'video\s*[:=]\s*["\'](https?://[^"\']+)["\']',
        r'"(https?://cache[^"]+\.m3u8[^"]*)"',
        r'"(https?://[^"]*iqiyi[^"]*\.m3u8[^"]*)"',
    ]

    @staticmethod
    def _find_default_cookies_file() -> Optional[str]:
        """Check config.json, ./iqiyi_cookies.txt, ./cookies.txt for existing cookies."""
        base_dir = os.path.dirname(os.path.abspath(__file__))
        cfg_path = os.path.join(base_dir, "config.json")
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                    c_file = cfg.get("iqiyi_cookies_file") or cfg.get("cookies_file")
                    if c_file and os.path.exists(c_file) and os.path.getsize(c_file) > 10:
                        return c_file
            except Exception:
                pass

        candidates = [
            os.path.join(base_dir, "iqiyi_cookies.txt"),
            os.path.join(base_dir, "cookies.txt"),
            os.path.join(base_dir, "downloads", "iqiyi_cookies.txt"),
        ]
        for c in candidates:
            if os.path.exists(c) and os.path.getsize(c) > 10:
                return c
        return None

    def __init__(self, cookies: Optional[Dict[str, str]] = None, cookies_file: Optional[str] = None,
                 auto_browser_cookies: bool = True):
        self.session = requests.Session()
        self.session.headers.update(self.BASE_HEADERS)

        # 1) Direct cookies dict
        if cookies:
            self.session.cookies.update(cookies)
        # 2) Explicit cookies file
        elif cookies_file and os.path.exists(cookies_file):
            self._load_cookies_file(cookies_file)
        else:
            # 3) Check default file (iqiyi_cookies.txt / cookies.txt / config.json)
            default_file = self._find_default_cookies_file()
            if default_file:
                loaded = self._load_cookies_file(default_file)
                print(f"[iQIYI] Loaded {loaded} cookies from file: {os.path.basename(default_file)}")
            elif auto_browser_cookies:
                # 4) Try browser auto-extraction (rookiepy, then browser_cookie3)
                loaded = self._load_browser_cookies()
                if loaded:
                    print(f"[iQIYI] Auto-loaded cookies from browser ({loaded})")

        self.bypass = IQComBypassManager(cookies=cookies, cookies_file=cookies_file) if IQComBypassManager else None
        self.vip_resolver = IQIYIVipResolver(session=self.session, status_callback=print) if IQIYIVipResolver else None
        self._sync_cookies_to_bypass()

    def _sync_cookies_to_bypass(self):
        """Copy all session cookies into the bypass module's internal session."""
        if self.bypass and hasattr(self.bypass, '_session'):
            for cookie in self.session.cookies:
                self.bypass._session.cookies.set(
                    cookie.name, cookie.value,
                    domain=cookie.domain, path=cookie.path
                )

    def _load_browser_cookies(self) -> Optional[str]:
        """
        Auto-extract iQIYI cookies from the user's browser using rookiepy or browser_cookie3.
        Tries Chrome → Edge → Firefox → Brave in order.
        Returns the browser name that succeeded, or None.
        """
        # Attempt 1: rookiepy (works if run as Admin on Chromium 130+, or on non-appbound profiles)
        if _ROOKIEPY_AVAILABLE:
            for b_name in ["chrome", "edge", "firefox", "brave", "opera", "chromium"]:
                fn = getattr(rookiepy, b_name, None)
                if not fn:
                    continue
                try:
                    cks = fn(["iqiyi.com", "iq.com"])
                    if cks:
                        for c in cks:
                            name = c.get("name")
                            val = c.get("value")
                            dom = c.get("domain") or ".iqiyi.com"
                            pth = c.get("path") or "/"
                            if name and val:
                                self.session.cookies.set(name, val, domain=dom, path=pth)
                        self._sync_cookies_to_bypass()
                        self._save_cookies_file()
                        return f"{b_name.capitalize()} (rookiepy)"
                except Exception:
                    pass

        # Attempt 2: browser_cookie3
        if _BROWSER_COOKIE3_AVAILABLE:
            iqiyi_domains = [".iqiyi.com", ".iq.com"]
            browsers = [
                ("Chrome",  getattr(browser_cookie3, "chrome",  None)),
                ("Edge",    getattr(browser_cookie3, "edge",    None)),
                ("Firefox", getattr(browser_cookie3, "firefox", None)),
                ("Chromium",getattr(browser_cookie3, "chromium",None)),
                ("Brave",   getattr(browser_cookie3, "brave",   None)),
            ]
            for browser_name, browser_fn in browsers:
                if not browser_fn:
                    continue
                for domain in iqiyi_domains:
                    try:
                        jar = browser_fn(domain_name=domain)
                        count = sum(1 for _ in jar)
                        if count > 0:
                            self.session.cookies.update(jar)
                            self._sync_cookies_to_bypass()
                            self._save_cookies_file()
                            return f"{browser_name} (browser_cookie3)"
                    except Exception:
                        continue

        return None

    def load_cookie_string(self, cookie_str: str) -> int:
        """
        Parses raw cookie string from DevTools (Cookie header: 'a=1; b=2')
        or Netscape cookies format (tab-separated) and loads them into session.
        Returns the number of cookies successfully loaded.
        """
        if not cookie_str or not cookie_str.strip():
            return 0

        cookie_str = cookie_str.strip()
        count = 0

        # Check if Netscape format (lines with tabs)
        if "\t" in cookie_str and ("#" in cookie_str or "iqiyi" in cookie_str or "iq.com" in cookie_str):
            for line in cookie_str.splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) >= 7:
                    domain = parts[0]
                    name = parts[5]
                    val = parts[6]
                    path = parts[2] if len(parts) > 2 else "/"
                    self.session.cookies.set(name, val, domain=domain, path=path)
                    count += 1
        else:
            # HTTP Cookie header format: "key=val; key2=val2"
            pairs = re.split(r';\s*', cookie_str)
            for pair in pairs:
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    k = k.strip()
                    v = v.strip()
                    if k:
                        self.session.cookies.set(k, v, domain=".iqiyi.com")
                        count += 1

        if count > 0:
            self._sync_cookies_to_bypass()
            self._save_cookies_file()
            print(f"[iQIYI] Successfully loaded & persisted {count} cookies")
        return count

    def _save_cookies_file(self, target_path: Optional[str] = None) -> str:
        """Persists current session cookies in Netscape format to iqiyi_cookies.txt."""
        base_dir = os.path.dirname(os.path.abspath(__file__))
        out_path = target_path or os.path.join(base_dir, "iqiyi_cookies.txt")
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                f.write("# Netscape HTTP Cookie File\n")
                f.write("# Auto-generated by iQIYI Downloader\n\n")
                for c in self.session.cookies:
                    domain = c.domain or ".iqiyi.com"
                    flag = "TRUE" if domain.startswith(".") else "FALSE"
                    path = c.path or "/"
                    secure = "TRUE" if c.secure else "FALSE"
                    expires = str(c.expires or int(time.time() + 86400 * 60))
                    f.write(f"{domain}\t{flag}\t{path}\t{secure}\t{expires}\t{c.name}\t{c.value}\n")
            return out_path
        except Exception as e:
            print(f"[iQIYI] Could not save cookies file: {e}")
            return ""

    def get_cookie_status(self) -> Dict[str, Any]:
        """Inspects cookie count and whether VIP/login auth tokens are present."""
        count = len(self.session.cookies)
        names = [c.name for c in self.session.cookies]
        has_auth = any(k in names for k in ["P00001", "P00003", "P00007", "QC005"])
        file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "iqiyi_cookies.txt")
        return {
            "has_cookies": count > 0,
            "count": count,
            "has_vip_auth": has_auth,
            "cookie_names": names[:12],
            "file_exists": os.path.exists(file_path),
            "file_path": file_path if os.path.exists(file_path) else None,
        }

    def refresh_browser_cookies(self) -> Optional[str]:
        """Manually refresh cookies from browser (call this if login status changes)."""
        self.session.cookies.clear()
        if self.bypass and hasattr(self.bypass, '_session'):
            self.bypass._session.cookies.clear()

        # Check default file first
        default_file = self._find_default_cookies_file()
        if default_file:
            loaded = self._load_cookies_file(default_file)
            if loaded > 0:
                self._sync_cookies_to_bypass()
                return f"File ({os.path.basename(default_file)})"

        result = self._load_browser_cookies()
        if result:
            self._sync_cookies_to_bypass()
            print(f"[iQIYI] Refreshed cookies from {result}")
        else:
            print("[iQIYI] No iQIYI cookies found in browser or file")
        return result

    @staticmethod
    def is_iqiyi(url_or_id: str) -> bool:
        if not url_or_id:
            return False
        clean = url_or_id.strip().lower()
        return "iqiyi.com" in clean or "iq.com" in clean

    def _load_cookies_file(self, path: str) -> int:
        if not os.path.exists(path):
            return 0
        loaded = 0
        try:
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#"):
                        continue
                    parts = stripped.split("\t")
                    if len(parts) >= 7:
                        self.session.cookies.set(parts[5], parts[6], domain=parts[0], path=parts[2])
                        loaded += 1
        except Exception as e:
            print(f"[iQIYI] Error loading cookies file {path}: {e}")
        return loaded

    def get_video_ids(self, page_url: str) -> Tuple[str, str]:
        clean_url = page_url.strip()
        if "tvid=" in clean_url and "vid=" in clean_url:
            m_t = re.search(r'tvid=([0-9]+)', clean_url)
            m_v = re.search(r'vid=([a-zA-Z0-9]+)', clean_url)
            if m_t and m_v:
                return m_t.group(1), m_v.group(1)

        mobile_url = clean_url.replace("www.iqiyi.com", "m.iqiyi.com")
        try:
            res = self.session.get(mobile_url, headers=self.MOBILE_HEADERS, timeout=12)
            html = res.text
            t_m = re.search(r'tvid["\'\s:=]+(\d+)', html, re.I) or re.search(r'"tvid"\s*:\s*"?(\d+)"?', html, re.I)
            v_m = re.search(r'vid["\'\s:=]+"([a-fA-F0-9]+)"', html, re.I) or re.search(r'"vid"\s*:\s*"([a-zA-Z0-9]+)"', html, re.I)
            if t_m and v_m:
                return t_m.group(1), v_m.group(1)
        except Exception:
            pass

        try:
            res = self.session.get(clean_url, timeout=12)
            html = res.text
            tvid_match = re.search(r'"tvId"\s*:\s*"?(\d+)"?', html) or re.search(r'data-player-tvid="(\d+)"', html) or re.search(r':tvid="(\d+)"', html)
            vid_match = re.search(r'"vid"\s*:\s*"([a-zA-Z0-9]+)"', html) or re.search(r'data-player-videoid="([a-zA-Z0-9]+)"', html) or re.search(r':vid="([a-zA-Z0-9]+)"', html)
            if tvid_match and vid_match:
                return tvid_match.group(1), vid_match.group(1)
        except Exception:
            pass

        return "", ""


    def extract_album_id(self, page_url: str) -> Optional[str]:
        clean_url = page_url.strip()
        if clean_url.isdigit():
            return clean_url

        if "iq.com" in clean_url:
            m_iq = re.search(r'/(?:album|play)/[a-zA-Z0-9_-]+-([a-zA-Z0-9]+)', clean_url) or re.search(r'/play/([a-zA-Z0-9]+)', clean_url) or re.search(r'/album/([a-zA-Z0-9]+)', clean_url)
            if m_iq:
                return m_iq.group(1)

        match_aid_url = re.search(r'/a_([a-zA-Z0-9]+)\.html', clean_url)
        if match_aid_url and match_aid_url.group(1).isdigit():
            return match_aid_url.group(1)

        match_num = re.search(r'(?:aid|albumid|album_id)[=:]\s*"?(\d+)"?', clean_url, re.I)
        if match_num and int(match_num.group(1)) > 0:
            return match_num.group(1)

        try:
            tvid, vid = self.get_video_ids(clean_url)
            if tvid:
                base_res = self.session.get(f"https://pcw-api.iqiyi.com/video/video/baseinfo/{tvid}", timeout=10)
                if base_res.status_code == 200:
                    b_aid = base_res.json().get("data", {}).get("albumId")
                    if b_aid:
                        return str(b_aid)
        except Exception:
            pass

        try:
            res = self.session.get(clean_url, timeout=12)
            if res.status_code == 200:
                html = res.text
                for pattern in (r'"albumId"\s*:\s*"?([1-9]\d{5,})"?', r':aid="([1-9]\d{5,})"', r'data-player-albumid="([1-9]\d{5,})"', r'\baid\s*:\s*"?([1-9]\d{5,})"?'):
                    m = re.search(pattern, html)
                    if m:
                        return m.group(1)
        except Exception:
            pass

        return None

    def get_genres(self) -> List[Dict[str, Any]]:
        return [
            {"id": "2", "name": "រឿងភាគទូរទស្សន៍ (TV Series)"},
            {"id": "31", "name": "រឿងភាគខ្លី (Short Dramas)"},
            {"id": "4", "name": "រឿងគំនូរជីវចល (Anime)"},
            {"id": "1", "name": "ភាពយន្តខ្នាតធំ (Movies)"},
            {"id": "6", "name": "កម្មវិធីកម្សាន្ត (Variety Shows)"}
        ]

    def get_category_dramas(self, channel_id: str = "2", page: int = 1, page_size: int = 24) -> Dict[str, Any]:
        clean_cid = str(channel_id).strip() or "2"
        api_url = f"https://pcw-api.iqiyi.com/search/recommend/list?channel_id={clean_cid}&data_type=1&mode=11&page_id={page}&ret_num={page_size}"
        try:
            res = self.session.get(api_url, timeout=15)
            if res.status_code == 200:
                data = res.json().get("data", {})
                raw_list = data.get("list", [])
                items = []
                for item in raw_list:
                    aid = str(item.get("albumId") or "")
                    if not aid:
                        continue
                    item_title = item.get("title") or item.get("name") or f"iQIYI Drama {aid}"
                    item_cover = item.get("imageUrl") or ""
                    if item_cover.startswith("http://"):
                        item_cover = "https://" + item_cover[7:]
                    vc = item.get("videoCount") or item.get("latestOrder") or 0
                    badge = f"iQIYI • {vc} ភាគពេញ" if vc else "iQIYI"
                    play_url = item.get("playUrl") or f"https://www.iqiyi.com/a_{aid}.html"
                    cats = item.get("categories") or []
                    tags = [c if isinstance(c, str) else c.get("name") for c in cats if (isinstance(c, str) or (isinstance(c, dict) and c.get("name")))]
                    if not tags:
                        tags = ["iQIYI"]
                    items.append({
                        "series_id": aid,
                        "album_id": aid,
                        "play_url": play_url,
                        "title": item_title,
                        "cover": item_cover,
                        "badge": badge,
                        "episode_cnt": vc or 1,
                        "intro": item.get("description") or "",
                        "tags": tags,
                        "platform": "iqiyi"
                    })
                try:
                    total = int(data.get("result_num", 0))
                except (ValueError, TypeError):
                    total = len(items)
                if total <= 0:
                    total = len(items)
                has_next = bool(data.get("has_next", 0))
                pages = max(1, (total + page_size - 1) // page_size) if total > 0 else (page + 1 if has_next else page)
                return {
                    "category": clean_cid,
                    "items": items,
                    "page": page,
                    "pages": pages,
                    "total": total,
                    "has_more": has_next
                }
        except Exception:
            pass

        return {
            "category": clean_cid,
            "items": [],
            "page": page,
            "pages": 1,
            "total": 0,
            "has_more": False
        }

    def search_dramas(self, keyword: str, page: int = 1, page_size: int = 20) -> List[Dict[str, Any]]:
        clean_kw = keyword.strip()
        if not clean_kw:
            return []
        encoded = quote(clean_kw)
        api_url = f"https://search.video.iqiyi.com/o?if=pc&key={encoded}&page={page}&pageSize={page_size}"
        try:
            res = self.session.get(api_url, timeout=15)
            if res.status_code != 200:
                return []
            data = res.json()
            docinfos = data.get("docinfos", [])
            results = []
            for doc in docinfos:
                album_info = doc.get("albumDocInfo")
                if not album_info:
                    continue
                aid = str(album_info.get("albumId") or "")
                if not aid:
                    continue
                title = album_info.get("albumTitle") or album_info.get("name") or clean_kw
                cover = album_info.get("albumVImage") or album_info.get("albumImg") or album_info.get("albumHImage") or ""
                if cover.startswith("http://"):
                    cover = "https://" + cover[7:]
                total_num = album_info.get("itemTotalNumber") or 0
                badge = f"iQIYI • {total_num} ភាគពេញ" if total_num else "iQIYI"
                link = album_info.get("albumLink") or f"https://www.iqiyi.com/a_{aid}.html"
                raw_tags = album_info.get("tag") or ""
                tags = [t.strip() for t in raw_tags.split(";") if t.strip()] if raw_tags else ["iQIYI"]
                results.append({
                    "series_id": aid,
                    "album_id": aid,
                    "play_url": link,
                    "title": title,
                    "cover": cover,
                    "badge": badge,
                    "episode_cnt": total_num or 1,
                    "intro": album_info.get("description") or "",
                    "tags": tags,
                    "platform": "iqiyi"
                })
            return results
        except Exception:
            return []

    def get_series_detail(self, url_or_aid: str) -> Dict[str, Any]:
        clean_input = url_or_aid.strip()
        aid = clean_input if clean_input.isdigit() else self.extract_album_id(clean_input)
        if not aid:
            raise ValueError(f"Could not resolve albumId for: {clean_input}")

        title = f"iQIYI Drama {aid}"
        cover = ""
        intro = ""

        try:
            alb_res = self.session.get(f"https://pcw-api.iqiyi.com/album/album/baseinfo/{aid}", timeout=10)
            if alb_res.status_code == 200:
                alb_data = alb_res.json().get("data", {})
                title = alb_data.get("name") or alb_data.get("albumName") or alb_data.get("title") or title
                cover = alb_data.get("imageUrl") or alb_data.get("albumVImage") or alb_data.get("albumImg") or cover
                intro = alb_data.get("description") or intro
        except Exception:
            pass

        if cover.startswith("http://"):
            cover = "https://" + cover[7:]

        episodes = []
        seen_ep_keys = set()
        page = 1
        page_size = 100

        while page <= 50:
            api_url = f"https://pcw-api.iqiyi.com/albums/album/avlistinfo?aid={aid}&page={page}&size={page_size}"
            try:
                res = None
                for _attempt in range(2):
                    try:
                        res = self.session.get(api_url, timeout=15)
                        break
                    except Exception:
                        if _attempt == 1:
                            raise
                if not res or res.status_code != 200:
                    break
                data = res.json()
                data_obj = data.get("data", {})
                eps = data_obj.get("epsodelist") or data_obj.get("epsiodes") or data_obj.get("episodes") or []
                if not eps:
                    break

                added = 0
                for ep in eps:
                    idx = ep.get("order") or (len(episodes) + 1)
                    ep_name = ep.get("name") or ep.get("subtitle") or f"Episode {idx}"
                    play_url = ep.get("playUrl") or ep.get("pageUrl") or ""
                    tvid = str(ep.get("tvId") or ep.get("tvid") or "")
                    vid = str(ep.get("vid") or "")
                    dedup_key = tvid or play_url or str(idx)
                    if dedup_key in seen_ep_keys:
                        continue
                    seen_ep_keys.add(dedup_key)
                    added += 1

                    ep_cover = ep.get("imageUrl") or cover
                    if ep_cover.startswith("http://"):
                        ep_cover = "https://" + ep_cover[7:]

                    episodes.append({
                        "index": idx,
                        "title": ep_name,
                        "play_url": play_url,
                        "page_url": play_url,
                        "tvid": tvid,
                        "vid": vid,
                        "cover": ep_cover,
                        "is_vip": bool(ep.get("payMark") or ep.get("isVip")),
                    })

                total = int(data_obj.get("total") or 0)
                if added == 0 or (total > 0 and len(episodes) >= total):
                    break
                page += 1
            except Exception:
                break

        if not episodes and self.bypass:
            try:
                bypass_target = clean_input if clean_input.startswith("http") else f"https://www.iqiyi.com/a_{aid}.html"
                bypass_eps = self.bypass.get_episode_list(bypass_target)
                if bypass_eps:
                    for idx, ep in enumerate(bypass_eps, 1):
                        ep_play = ep.get("url") or ""
                        ep_id = ep.get("ep_id") or str(idx)
                        episodes.append({
                            "index": idx,
                            "title": ep.get("title") or f"Episode {idx}",
                            "play_url": ep_play,
                            "page_url": ep_play,
                            "tvid": ep_id,
                            "vid": ep_id,
                            "cover": cover,
                            "is_vip": bool(ep.get("locked")),
                        })
            except Exception:
                pass

        if not episodes and not clean_input.isdigit():
            try:
                tvid, vid = self.get_video_ids(clean_input)
                episodes.append({
                    "index": 1,
                    "title": title or "Episode 1",
                    "play_url": clean_input,
                    "page_url": clean_input,
                    "tvid": tvid,
                    "vid": vid,
                    "cover": cover,
                    "is_vip": False
                })
            except Exception:
                pass

        return {
            "platform": "iqiyi",
            "series_id": aid,
            "album_id": aid,
            "title": title,
            "cover": cover,
            "intro": intro,
            "badge": f"iQIYI • {len(episodes)} ភាគពេញ",
            "episode_count": len(episodes),
            "episodes": episodes
        }

    def get_stream_tmts(self, tvid: str, vid: str, quality: str = "720p") -> Optional[str]:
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
            res = self.session.get(url, params=params, headers=self.MOBILE_HEADERS, timeout=12)
            if res.status_code == 200:
                text = res.text
                if text.startswith("var tvInfoJs="):
                    text = text[len("var tvInfoJs="):]
                data = json.loads(text)
                if data.get("code") == "A00000" and "data" in data:
                    vidl = data["data"].get("vidl", [])
                    pref_vd = self.QUALITY_MAP.get(quality.lower(), 4)
                    for item in vidl:
                        if item.get("vd") == pref_vd and item.get("m3utx"):
                            return item["m3utx"]
                    for fallback_vd in [17, 4, 2, 96, 1, 21, 75]:
                        for item in vidl:
                            if item.get("vd") == fallback_vd and item.get("m3utx"):
                                return item["m3utx"]
                    for item in vidl:
                        if item.get("m3utx"):
                            return item["m3utx"]
        except Exception:
            pass
        return None

    def get_stream_data(self, tvid: str, vid: str, quality: int = 4) -> Dict[str, Any]:
        tm = str(int(time.time() * 1000))
        enc = hashlib.md5(f"range=0-|{vid}|{tm}".encode()).hexdigest()

        params = {
            "tvid": tvid,
            "vid": vid,
            "vinfo": 1,
            "tm": tm,
            "enc": enc,
            "qd_v": 2,
            "qdv": quality,
            "qdau": "",
            "src": "01010031010000000000",
            "uid": "",
            "agent_type": 0,
            "agenttype": 0,
            "type": "mp4",
            "dtype": 1,
        }

        api_url = "https://cache.video.iqiyi.com/dash?" + urlencode(params)
        res = self.session.get(api_url, timeout=15)
        res.raise_for_status()
        return res.json()

    def extract_stream_url(self, data: Dict[str, Any]) -> Optional[str]:
        vd = data.get("data", {}).get("vd", {})

        dash = vd.get("dash", {})
        if dash:
            video_list = dash.get("video", [])
            if video_list:
                first_video = video_list[0]
                url = first_video.get("baseUrl") or first_video.get("base_url")
                if url:
                    return url

        for prog in vd.get("progL", []):
            url = prog.get("m3u8") or prog.get("m3u8_url")
            if url:
                return url

        return None

    def _is_vip_blocked(self, data: Dict[str, Any]) -> bool:
        code = data.get("code") or data.get("data", {}).get("code", "")
        return str(code) in self.VIP_ERROR_CODES

    def extract_stream_from_html(self, html: str, base_url: str = "") -> Optional[str]:
        for pattern in self.STREAM_PATTERNS:
            for match in re.finditer(pattern, html, re.IGNORECASE):
                extracted = match.group(1).replace(r"\/", "/").replace(r"\u002F", "/")
                lower_extracted = extracted.lower()
                if any(ext in lower_extracted for ext in (".m3u8", ".mp4", "m3u8", "mp4")):
                    if extracted.startswith("//"):
                        extracted = "https:" + extracted
                    elif not extracted.startswith("http"):
                        extracted = urljoin(base_url, extracted)
                    return extracted

        data_match = re.search(r'\{.{20,8000}\}', html)
        if data_match:
            try:
                parsed_json = json.loads(data_match.group(0))
                for key in ("url", "play", "m3u8", "src", "video", "playUrl", "realurl"):
                    val = parsed_json.get(key)
                    if isinstance(val, str) and "http" in val:
                        return val
            except Exception:
                pass

        return None

    def resolve_via_parsers(self, page_url: str) -> Optional[str]:
        def try_parser(api: str) -> Optional[str]:
            target_url = api + quote(page_url, safe="")
            try:
                res = self.session.get(target_url, timeout=4.0, allow_redirects=True)
                if res.status_code in (200, 302):
                    extracted = self.extract_stream_from_html(res.text, res.url)
                    if extracted and is_valid_stream(extracted):
                        return extracted
                    if "#EXTM3U" in res.text[:200]:
                        return target_url if "m3u8" in target_url else res.url
                    iframe_matches = re.findall(r'<iframe[^>]+src=["\']([^"\']+)["\']', res.text, re.I)
                    for ifr in iframe_matches:
                        if ifr.startswith("javascript:") or ifr.startswith("about:"):
                            continue
                        ifr_url = urljoin(res.url, ifr)
                        try:
                            sub_res = self.session.get(ifr_url, headers={"Referer": res.url}, timeout=3.5)
                            if sub_res.status_code == 200:
                                sub_extracted = self.extract_stream_from_html(sub_res.text, sub_res.url)
                                if sub_extracted and is_valid_stream(sub_extracted):
                                    return sub_extracted
                        except Exception:
                            pass
            except Exception:
                pass
            return None

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(try_parser, api) for api in self.PARSE_APIS]
            for future in as_completed(futures):
                try:
                    res = future.result()
                    if res:
                        for f in futures:
                            f.cancel()
                        return res
                except Exception:
                    pass

        return None

    def get_stream_url(self, page_url_or_id: str, quality: str = "720p", vid: Optional[str] = None) -> Optional[str]:
        tvid = None
        video_id = vid

        if page_url_or_id.isdigit() and video_id:
            tvid = page_url_or_id
        elif "tvid=" in page_url_or_id and "vid=" in page_url_or_id:
            m_t = re.search(r'tvid=([0-9]+)', page_url_or_id)
            m_v = re.search(r'vid=([a-zA-Z0-9]+)', page_url_or_id)
            if m_t and m_v:
                tvid = m_t.group(1)
                video_id = m_v.group(1)
        else:
            try:
                tvid, video_id = self.get_video_ids(page_url_or_id)
            except Exception:
                pass

        if "iq.com" in page_url_or_id and self.bypass and page_url_or_id.startswith("http"):
            b_url = self.bypass.get_stream_url(page_url_or_id)
            if b_url and is_valid_stream(b_url):
                return b_url

        if tvid and video_id:
            direct_m3u8 = self.get_stream_tmts(tvid, video_id, quality)
            if direct_m3u8:
                return direct_m3u8

            qualities = self._build_quality_fallback(quality)
            for _, q_code in qualities:
                try:
                    data = self.get_stream_data(tvid, video_id, q_code)
                    if not self._is_vip_blocked(data):
                        stream_url = self.extract_stream_url(data)
                        if stream_url and is_valid_stream(stream_url):
                            return stream_url
                except Exception:
                    continue

        if self.bypass and page_url_or_id.startswith("http"):
            b_url = self.bypass.get_stream_url(page_url_or_id)
            if b_url and is_valid_stream(b_url):
                return b_url

        # VIP episodes without cookies/VIP account: public parser/jiexi resolver
        if self.vip_resolver and page_url_or_id.startswith("http"):
            vip_url = self.vip_resolver.resolve(page_url_or_id)
            if vip_url and is_valid_stream(vip_url):
                return vip_url

        if page_url_or_id.startswith("http"):
            parsed = self.resolve_via_parsers(page_url_or_id)
            if parsed and is_valid_stream(parsed):
                return parsed

        return None

    def download_stream(
        self,
        stream_url: str,
        dest_path: str,
        progress_callback: Optional[Callable[[int, int, float], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> bool:
        if cancel_check and cancel_check():
            return False

        dest_dir = os.path.dirname(os.path.abspath(dest_path))
        os.makedirs(dest_dir, exist_ok=True)
        ffmpeg_bin = get_ffmpeg_path()

        if ".mp4" in stream_url.lower() and not (".m3u8" in stream_url.lower()):
            try:
                res = self.session.get(stream_url, stream=True, timeout=25)
                res.raise_for_status()
                total_bytes = int(res.headers.get("content-length", 0))
                downloaded = 0
                start_time = time.time()
                last_notify = 0.0

                with open(dest_path, "wb") as f:
                    for chunk in res.iter_content(chunk_size=1024 * 64):
                        if cancel_check and cancel_check():
                            f.close()
                            if os.path.exists(dest_path):
                                os.remove(dest_path)
                            return False
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            now = time.time()
                            if now - last_notify >= 0.4:
                                elapsed = max(0.001, now - start_time)
                                speed = downloaded / elapsed
                                if progress_callback:
                                    progress_callback(downloaded, total_bytes, speed)
                                last_notify = now

                if progress_callback and total_bytes > 0:
                    progress_callback(downloaded, total_bytes, 0.0)
                return os.path.exists(dest_path) and os.path.getsize(dest_path) > 1024 * 10
            except Exception:
                pass

        temp_dest = dest_path + ".part.mp4"
        if "iqiyi.com" in stream_url.lower() or "iqiyipic" in stream_url.lower() or "71.am" in stream_url.lower():
            headers_str = "User-Agent: Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15\r\nReferer: https://m.iqiyi.com/\r\n"
        else:
            headers_str = "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36\r\n"

        cmd = [
            ffmpeg_bin, "-y",
            "-headers", headers_str,
            "-i", stream_url,
            "-c", "copy",
            "-bsf:a", "aac_adtstoasc",
            temp_dest
        ]

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )

        start_time = time.time()
        last_check = start_time
        prev_size = 0

        while process.poll() is None:
            if cancel_check and cancel_check():
                process.terminate()
                try:
                    process.wait(timeout=2)
                except Exception:
                    process.kill()
                if os.path.exists(temp_dest):
                    os.remove(temp_dest)
                return False
            time.sleep(0.5)
            now = time.time()
            if os.path.exists(temp_dest) and progress_callback and (now - last_check >= 0.5):
                cur_size = os.path.getsize(temp_dest)
                speed = max(0.0, (cur_size - prev_size) / max(0.001, now - last_check))
                prev_size = cur_size
                last_check = now
                progress_callback(cur_size, max(cur_size, 15 * 1024 * 1024), speed)

        if process.returncode == 0 and os.path.exists(temp_dest) and os.path.getsize(temp_dest) > 1024 * 10:
            if os.path.exists(dest_path):
                os.remove(dest_path)
            os.rename(temp_dest, dest_path)
            if progress_callback:
                final_size = os.path.getsize(dest_path)
                progress_callback(final_size, final_size, 0.0)
            return True

        if os.path.exists(temp_dest):
            try:
                os.remove(temp_dest)
            except Exception:
                pass

        return False

    def download(
        self,
        page_url: str,
        output_path: str = "output.mp4",
        quality: str = "720p",
        progress_callback: Optional[Callable[[int, int, float], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
        tvid: Optional[str] = None,
        vid: Optional[str] = None
    ) -> bool:
        stream_url = None
        if tvid and vid:
            stream_url = self.get_stream_tmts(tvid, vid, quality)
        if not stream_url:
            stream_url = self.get_stream_url(page_url, quality, vid=vid)
        if not stream_url and self.bypass and page_url.startswith("http"):
            stream_url = self.bypass.get_stream_url(page_url)
        if not stream_url and self.vip_resolver and page_url.startswith("http"):
            stream_url = self.vip_resolver.resolve(page_url)
        if not stream_url and page_url.startswith("http"):
            stream_url = self.resolve_via_parsers(page_url)
        if not stream_url:
            return False
        return self.download_stream(stream_url, output_path, progress_callback, cancel_check)

    def download_vip_episode(
        self,
        page_url: str,
        output_path: str = "output.mp4",
        progress_callback: Optional[Callable[[int, int, float], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> bool:
        """Download an iQIYI VIP episode without cookies or VIP account."""
        if not self.vip_resolver:
            return False
        stream_url = self.vip_resolver.resolve(page_url)
        if not stream_url:
            return False
        return self.download_stream(stream_url, output_path, progress_callback, cancel_check)


    def download_series(
        self,
        url_or_aid: str,
        output_dir: Optional[str] = None,
        quality: str = "720p",
        episode_indices: Optional[List[int]] = None,
        max_workers: int = 3,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> Dict[str, Any]:
        detail = self.get_series_detail(url_or_aid)
        title = detail.get("title") or "iQIYI Drama"
        safe_title = sanitize_filename(title)
        target_dir = output_dir or os.path.join(os.getcwd(), "downloads", safe_title)
        os.makedirs(target_dir, exist_ok=True)

        episodes = detail.get("episodes", [])
        selected = [ep for ep in episodes if episode_indices is None or ep.get("index") in episode_indices]

        completed = 0
        failed = 0

        def download_single(ep: Dict[str, Any]) -> bool:
            nonlocal completed, failed
            if cancel_check and cancel_check():
                return False
            idx = ep.get("index", 1)
            dest_file = os.path.join(target_dir, f"{safe_title}_EP{idx:02d}.mp4")
            if os.path.exists(dest_file) and os.path.getsize(dest_file) > 1024 * 50:
                completed += 1
                if progress_callback:
                    progress_callback(completed, len(selected), f"EP{idx:02d} already downloaded")
                return True

            play_url = ep.get("play_url")
            tvid = ep.get("tvid")
            vid = ep.get("vid")
            if not play_url and not (tvid and vid):
                failed += 1
                return False

            ok = self.download(play_url or "", dest_file, quality=quality, cancel_check=cancel_check, tvid=tvid, vid=vid)
            if ok:
                completed += 1
                if progress_callback:
                    progress_callback(completed, len(selected), f"EP{idx:02d} downloaded")
            else:
                failed += 1
                if progress_callback:
                    progress_callback(completed, len(selected), f"EP{idx:02d} failed")
            return ok

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            list(executor.map(download_single, selected))

        return {
            "title": title,
            "total_episodes": len(selected),
            "completed": completed,
            "failed": failed,
            "output_dir": target_dir
        }

    def _build_quality_fallback(self, preferred: str) -> List[Tuple[str, int]]:
        order = ["4k", "1080p", "720p", "480p", "270p"]
        try:
            idx = order.index(preferred.lower())
        except ValueError:
            idx = 2
        return [(q, self.QUALITY_MAP[q]) for q in order[idx:]]


c_iqiyi_client = IQIYIClient


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python iqiyi_client.py <iQIYI_URL_or_AlbumID> [output_file_or_dir] [--all]")
        sys.exit(1)

    target = sys.argv[1]
    is_batch = "--all" in sys.argv or "-a" in sys.argv
    client = IQIYIClient()

    if is_batch or "/a_" in target:
        print(f"[*] Fetching series details: {target}")
        res = client.download_series(
            target,
            progress_callback=lambda c, t, msg: print(f"[{c}/{t}] {msg}")
        )
        print(f"[+] Completed: {res['completed']}/{res['total_episodes']} to {res['output_dir']}")
    else:
        out_name = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("-") else "output.mp4"
        print(f"[*] Downloading single episode: {target} -> {out_name}")
        success = client.download(target, out_name)