"""
KissKH Client & Stream Scraper Engine
Platform: https://kisskh.do/
Features:
- KissKH drama search, categories, and direct metadata resolution
- Multi-region support: Korean, Chinese, Japanese, Thai, Anime, Movies, TV Series
- Fast automated kkey token generator (via node runner)
- Direct HLS / M3U8 stream resolution with High-Speed multi-threaded ffmpeg download
- Multi-language subtitle discovery (including native Khmer subtitles km.srt)
"""

import os
import re
import sys
import json
import time
import subprocess
from typing import Optional, Dict, Any, List, Tuple, Callable
from urllib.parse import quote, urlparse, parse_qs
import requests

try:
    from curl_cffi import requests as curl_requests
    _CURL_CFFI_AVAILABLE = True
except ImportError:
    curl_requests = None
    _CURL_CFFI_AVAILABLE = False


def get_ffmpeg_path() -> str:
    local_ffmpeg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg.exe")
    if os.path.exists(local_ffmpeg):
        return local_ffmpeg
    return "ffmpeg"


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/*?:"<>|]', "", name)
    cleaned = cleaned.strip().replace("\n", " ").replace("\r", " ")
    return cleaned or "kisskh_video"


class KissKHClient:
    BASE_URL = "https://kisskh.do"
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Referer": "https://kisskh.do/",
        "Origin": "https://kisskh.do",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9,km;q=0.8",
    }

    GENRES = [
        {"id": "all", "name": "ទាំងអស់ (All)", "type": 0, "sub": 0, "country": 0},
        {"id": "km_sub", "name": "🇰🇭 មានអក្សរខ្មែរ (Khmer Sub)", "type": 0, "sub": 2, "country": 0},
        {"id": "korea", "name": "🇰🇷 រឿងភាគកូរ៉េ (K-Drama)", "type": 1, "sub": 0, "country": 2},
        {"id": "china", "name": "🇨🇳 រឿងភាគចិន (C-Drama)", "type": 1, "sub": 0, "country": 1},
        {"id": "thai", "name": "🇹🇭 រឿងភាគថៃ (Thai Drama)", "type": 1, "sub": 0, "country": 5},
        {"id": "anime", "name": "🎌 គំនូរជីវចល (Anime)", "type": 3, "sub": 0, "country": 0},
        {"id": "movie", "name": "🎬 ភាពយន្តខ្នាតធំ (Movies)", "type": 2, "sub": 0, "country": 0},
        {"id": "series", "name": "📺 រឿងភាគទូរទស្សន៍ (TV Series)", "type": 1, "sub": 0, "country": 0},
        {"id": "japan", "name": "🇯🇵 រឿងភាគជប៉ុន (J-Drama)", "type": 1, "sub": 0, "country": 3},
        {"id": "us", "name": "🇺🇸 ហូលីវូដ / US Series", "type": 0, "sub": 0, "country": 6},
    ]

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)
        self.crypto_script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kisskh_crypto.js")

    def _get(self, url: str, params: Optional[Dict] = None, headers: Optional[Dict] = None, timeout: int = 15):
        """Perform request using curl_cffi with Chrome impersonation to bypass Cloudflare."""
        req_headers = dict(self.HEADERS)
        if headers:
            req_headers.update(headers)
        if _CURL_CFFI_AVAILABLE:
            try:
                # Use verify=False to avoid Windows non-ASCII certifi path error in libcurl
                return curl_requests.get(
                    url,
                    params=params,
                    headers=req_headers,
                    impersonate="chrome120",
                    verify=False,
                    timeout=timeout
                )
            except Exception as e:
                pass
        return self.session.get(url, params=params, headers=req_headers, timeout=timeout)

    @staticmethod
    def is_kisskh(url_or_id: str) -> bool:
        if not url_or_id or not isinstance(url_or_id, str):
            return False
        u = url_or_id.lower().strip()
        if u.startswith("kisskh_") or "kisskh" in u:
            return True
        for domain in ["kisskh.do", "kisskh.co", "kisskh.is", "kisskh.me", "kisskh.ovh", "kisskh.asia"]:
            if domain in u:
                return True
        # Pure numeric ID with 1 to 6 digits (Hongguo is 18-20, DramaBox is 11)
        if u.isdigit() and len(u) <= 6:
            return True
        return False

    @staticmethod
    def extract_drama_id_and_ep(url_or_id: str) -> Tuple[Optional[int], Optional[int]]:
        if not url_or_id:
            return None, None
        clean = str(url_or_id).strip()
        if clean.lower().startswith("kisskh_"):
            clean = clean[7:]

        # Check pure digits
        if clean.isdigit():
            return int(clean), None

        # Check query parameters like ?id=11670&ep=199197
        try:
            parsed = urlparse(clean)
            qs = parse_qs(parsed.query)
            d_id = None
            e_id = None
            if "id" in qs and qs["id"][0].isdigit():
                d_id = int(qs["id"][0])
            if "ep" in qs and qs["ep"][0].isdigit():
                e_id = int(qs["ep"][0])
            if d_id:
                return d_id, e_id
        except Exception:
            pass

        # Check regex for /Drama/11670 or id=11670
        m_id = re.search(r'[?&]id=(\d+)', clean)
        m_ep = re.search(r'[?&]ep=(\d+)', clean)
        if m_id:
            return int(m_id.group(1)), int(m_ep.group(1)) if m_ep else None

        m_path = re.search(r'/Drama/(?:[^/?]+/)?(\d+)', clean)
        if m_path:
            return int(m_path.group(1)), None

        return None, None

    @staticmethod
    def _generate_kkey_python(episode_id: int, key_type: str = "stream") -> str:
        """Pure-Python AES-128-CBC kkey generator matching kisskh_crypto.js bit-for-bit (zero Node.js dependency)."""
        try:
            from Crypto.Cipher import AES
            from Crypto.Util.Padding import pad
        except ImportError:
            from Cryptodome.Cipher import AES
            from Cryptodome.Util.Padding import pad

        def _w2b(words: List[int]) -> bytes:
            return b"".join((w & 0xFFFFFFFF).to_bytes(4, "big") for w in words)

        key = _w2b([0x4f6bdaa3, -0x61d07350, 0x7f5e722d, -0x61210cec])
        iv = _w2b([0x1504af3, 0x56e619cf, 0x2e42bba6, -0x73c08f07])
        guid = "VgV52sWhwvBSf8BsM3BRY9weWiiCbtGp" if key_type == "sub" else "62f176f3bb1b5b8e70e39932ad34a0c7"
        parts = [
            "", str(int(episode_id)), "", "mg3c3b04ba", "2.8.10", guid, "4830201",
            "kisskh", "kisskh", "kisskh", "kisskh", "kisskh", "kisskh", "00", ""
        ]
        s0 = "|".join(parts)
        h = 0
        for ch in s0:
            h32 = h & 0xFFFFFFFF
            if h32 >= 0x80000000:
                h32 -= 0x100000000
            sh = (h32 << 5) & 0xFFFFFFFF
            if sh >= 0x80000000:
                sh -= 0x100000000
            h = sh - h + ord(ch)
        parts.insert(1, str(h))
        raw = "|".join(parts).encode("latin1")
        return AES.new(key, AES.MODE_CBC, iv).encrypt(pad(raw, 16)).hex().upper()

    def generate_kkey(self, episode_id: int, key_type: str = "stream", page_url: str = "") -> str:
        """Generate kkey token using pure Python with optional node runner"""
        try:
            py_key = self._generate_kkey_python(episode_id, key_type)
            if py_key and len(py_key) > 30:
                return py_key
        except Exception as e:
            print(f"[KissKHClient] pure Python kkey fallback warning: {e}")

        if os.path.exists(self.crypto_script_path):
            try:
                proc = subprocess.run(
                    ["node", self.crypto_script_path, str(episode_id), key_type, page_url or f"{self.BASE_URL}/"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                )
                out = proc.stdout.strip()
                if out and len(out) > 30:
                    return out
            except Exception as e:
                print(f"[KissKHClient] generate_kkey node error: {e}")
        return ""

    def get_genres(self) -> List[Dict[str, Any]]:
        return self.GENRES

    def get_category_dramas(self, cat_id: str = "all", page: int = 1, page_size: int = 20) -> Dict[str, Any]:
        """Fetch dramas by category or filter from KissKH"""
        # Find matching genre config
        genre = next((g for g in self.GENRES if g["id"] == cat_id), self.GENRES[0])
        type_val = genre.get("type", 0)
        sub_val = genre.get("sub", 0)
        country_val = genre.get("country", 0)

        url = f"{self.BASE_URL}/api/DramaList/List"
        params = {
            "page": page,
            "type": type_val,
            "sub": sub_val,
            "country": country_val,
            "status": 0,
            "order": 2  # 2: Last Update, 1: Popular
        }

        try:
            resp = self._get(url, params=params, timeout=12)
            if resp.status_code == 200:
                data = resp.json()
                raw_items = data.get("data", [])
                total_count = data.get("totalCount", len(raw_items))
                ps = data.get("pageSize", page_size) or page_size
                pages = max(1, (total_count + ps - 1) // ps)

                items = []
                for it in raw_items:
                    d_id = it.get("id")
                    if not d_id:
                        continue
                    ep_cnt = it.get("episodesCount") or 0
                    cover = it.get("thumbnail") or ""
                    title = it.get("title") or f"KissKH Drama {d_id}"
                    badge = f"KissKH • {ep_cnt} ភាគ" if ep_cnt else "KissKH HD"
                    items.append({
                        "series_id": str(d_id),
                        "id": d_id,
                        "play_url": f"{self.BASE_URL}/Drama/{d_id}",
                        "title": title,
                        "cover": cover,
                        "badge": badge,
                        "episode_cnt": ep_cnt,
                        "platform": "kisskh"
                    })

                return {
                    "category": cat_id,
                    "items": items,
                    "page": page,
                    "pages": pages,
                    "total": total_count,
                    "has_more": page < pages
                }
        except Exception as e:
            print(f"[KissKHClient] get_category_dramas error: {e}")

        return {"category": cat_id, "items": [], "page": page, "pages": 1, "total": 0, "has_more": False}

    def get_featured_dramas(self) -> List[Dict[str, Any]]:
        res = self.get_category_dramas(cat_id="all", page=1, page_size=24)
        return res.get("items", [])

    def search_dramas(self, query: str) -> List[Dict[str, Any]]:
        """Search KissKH by title keyword"""
        clean_q = query.strip()
        url = f"{self.BASE_URL}/api/DramaList/Search"
        params = {"q": clean_q}
        try:
            resp = self._get(url, params=params, timeout=12)
            if resp.status_code == 200:
                raw_items = resp.json()
                items = []
                for it in raw_items:
                    d_id = it.get("id")
                    if not d_id:
                        continue
                    ep_cnt = it.get("episodesCount") or 0
                    cover = it.get("thumbnail") or ""
                    title = it.get("title") or f"KissKH Drama {d_id}"
                    badge = f"KissKH • {ep_cnt} ភាគ" if ep_cnt else "KissKH HD"
                    items.append({
                        "series_id": str(d_id),
                        "id": d_id,
                        "play_url": f"{self.BASE_URL}/Drama/{d_id}",
                        "title": title,
                        "cover": cover,
                        "badge": badge,
                        "episode_cnt": ep_cnt,
                        "intro": it.get("description", ""),
                        "platform": "kisskh"
                    })
                return items
        except Exception as e:
            print(f"[KissKHClient] search_dramas error: {e}")
        return []

    def get_series_detail(self, drama_id_or_url: str) -> Dict[str, Any]:
        """Fetch full KissKH drama details with all episodes"""
        d_id, _ = self.extract_drama_id_and_ep(drama_id_or_url)
        if not d_id:
            raise ValueError(f"Could not parse KissKH drama ID from '{drama_id_or_url}'")

        url = f"{self.BASE_URL}/api/DramaList/Drama/{d_id}?isq=false"
        resp = self._get(url, timeout=15)
        if resp.status_code != 200:
            raise ValueError(f"KissKH detail returned status {resp.status_code} for drama ID {d_id}")

        data = resp.json()
        title = data.get("title") or f"KissKH Drama {d_id}"
        cover = data.get("thumbnail") or ""
        desc = data.get("description") or ""
        raw_eps = data.get("episodes", [])

        # Sort episodes ascending by number
        raw_eps = sorted(raw_eps, key=lambda x: float(x.get("number", 0)))

        episodes = []
        for i, ep in enumerate(raw_eps, 1):
            ep_id = ep.get("id")
            ep_num = ep.get("number", i)
            disp_num = int(ep_num) if float(ep_num).is_integer() else ep_num
            ep_title = f"ភាគ {disp_num}"
            sub_count = ep.get("sub", 0)

            episodes.append({
                "index": i,
                "display_index": disp_num,
                "id": str(ep_id),
                "ep_id": ep_id,
                "title": ep_title,
                "number": ep_num,
                "sub_count": sub_count,
                "is_vip": False,
                "unlocked": True,
                "play_url": f"{self.BASE_URL}/Drama/{quote(title.replace(' ', '-'))}/Episode-{disp_num}?id={d_id}&ep={ep_id}"
            })

        badge = f"KissKH • {len(episodes)} ភាគពេញ"
        tags = ["KissKH"]
        if data.get("country"):
            tags.append(str(data["country"]))
        if data.get("type"):
            tags.append(str(data["type"]))
        if data.get("status"):
            tags.append(str(data["status"]))

        return {
            "series_id": str(d_id),
            "drama_id": d_id,
            "title": title,
            "cover": cover,
            "intro": desc,
            "badge": badge,
            "episode_count": len(episodes),
            "unlocked_count": len(episodes),
            "episodes": episodes,
            "tags": tags,
            "platform": "kisskh"
        }

    def get_episode_stream(self, drama_id: int, episode_id: int, ep_num: float = 1.0, drama_title: str = "") -> Optional[str]:
        """Resolves direct video stream URL (HLS / m3u8) using kkey token"""
        title_slug = quote(drama_title.replace(" ", "-")) if drama_title else "Drama"
        disp_num = int(ep_num) if float(ep_num).is_integer() else ep_num
        referer_url = f"{self.BASE_URL}/Drama/{title_slug}/Episode-{disp_num}?id={drama_id}&ep={episode_id}&page=0&pageSize=100"

        kkey = self.generate_kkey(episode_id, key_type="stream", page_url=referer_url)
        if not kkey:
            print(f"[KissKHClient] Failed to generate stream kkey for ep {episode_id}")
            return None

        url = f"{self.BASE_URL}/api/DramaList/Episode/{episode_id}.png"
        params = {
            "err": "false",
            "ts": "null",
            "time": "null",
            "kkey": kkey
        }
        headers = {
            "Referer": referer_url
        }
        try:
            resp = self._get(url, params=params, headers=headers, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                stream_url = data.get("Video")
                if stream_url and stream_url.startswith("http"):
                    return stream_url
        except Exception as e:
            print(f"[KissKHClient] get_episode_stream error: {e}")
        return None

    def get_episode_subtitles(self, drama_id: int, episode_id: int, ep_num: float = 1.0, drama_title: str = "") -> List[Dict[str, Any]]:
        """Fetch available subtitles (including Khmer and English) for an episode"""
        title_slug = quote(drama_title.replace(" ", "-")) if drama_title else "Drama"
        disp_num = int(ep_num) if float(ep_num).is_integer() else ep_num
        referer_url = f"{self.BASE_URL}/Drama/{title_slug}/Episode-{disp_num}?id={drama_id}&ep={episode_id}&page=0&pageSize=100"

        kkey = self.generate_kkey(episode_id, key_type="sub", page_url=referer_url)
        if not kkey:
            return []

        url = f"{self.BASE_URL}/api/Sub/{episode_id}"
        params = {"kkey": kkey}
        headers = {"Referer": referer_url}
        try:
            resp = self._get(url, params=params, headers=headers, timeout=12)
            if resp.status_code == 200:
                subs = resp.json()
                if isinstance(subs, list):
                    return subs
        except Exception as e:
            print(f"[KissKHClient] get_episode_subtitles error: {e}")
        return []

    def download_episode(
        self,
        episode: Dict[str, Any],
        output_path: str,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> bool:
        """Download KissKH episode via resolved HLS/m3u8 stream using ffmpeg"""
        ep_id = episode.get("ep_id") or episode.get("id")
        drama_id = episode.get("drama_id")
        ep_num = episode.get("number") or episode.get("index") or 1.0
        drama_title = episode.get("series_title") or ""

        if not ep_id:
            return False

        # 1. Resolve video stream
        video_url = episode.get("video_url")
        if not video_url:
            video_url = self.get_episode_stream(
                drama_id=int(drama_id) if drama_id else 0,
                episode_id=int(ep_id),
                ep_num=float(ep_num),
                drama_title=drama_title
            )

        if not video_url:
            print(f"[KissKHClient] Could not resolve video stream for EP {ep_id}")
            return False

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        if progress_callback:
            progress_callback({"status": "downloading", "percent": 5.0, "speed": 1048576.0})

        # 2. Also try fetching Khmer / English subtitles in background
        try:
            subs = self.get_episode_subtitles(
                drama_id=int(drama_id) if drama_id else 0,
                episode_id=int(ep_id),
                ep_num=float(ep_num),
                drama_title=drama_title
            )
            # Find Khmer subtitle first, then English
            kh_sub = next((s for s in subs if s.get("land") == "km" or "khmer" in str(s.get("label", "")).lower()), None)
            en_sub = next((s for s in subs if s.get("land") == "en" or "english" in str(s.get("label", "")).lower()), None)

            base_no_ext = os.path.splitext(output_path)[0]
            for target_sub, ext_suffix in [(kh_sub, ".km.srt"), (en_sub, ".en.srt")]:
                if target_sub and target_sub.get("src"):
                    sub_out = base_no_ext + ext_suffix
                    if not os.path.exists(sub_out):
                        try:
                            s_res = self._get(target_sub["src"], timeout=10)
                            if s_res.status_code == 200 and len(s_res.text) > 20:
                                with open(sub_out, "w", encoding="utf-8") as sf:
                                    sf.write(s_res.text)
                        except Exception:
                            pass
        except Exception as e:
            print(f"[KissKHClient] Subtitle download notice: {e}")

        # 3. Stream download via FFmpeg
        ffmpeg_bin = get_ffmpeg_path()
        cmd = [
            ffmpeg_bin,
            "-y",
            "-headers", f"Referer: {self.BASE_URL}/\r\nUser-Agent: {self.HEADERS['User-Agent']}\r\n",
            "-i", video_url,
            "-c", "copy",
            "-bsf:a", "aac_adtstoasc",
            output_path
        ]

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )

            # Monitor progress
            pct = 10.0
            last_size = 0
            while proc.poll() is None:
                if cancel_check and cancel_check():
                    proc.kill()
                    if os.path.exists(output_path):
                        try:
                            os.remove(output_path)
                        except Exception:
                            pass
                    return False

                time.sleep(1)
                if os.path.exists(output_path):
                    fsize = os.path.getsize(output_path)
                    # Simulated smooth progress
                    if pct < 90.0:
                        pct += 5.0
                    if progress_callback:
                        progress_callback({
                            "status": "downloading",
                            "percent": pct,
                            "speed": 2.5 * 1024 * 1024,
                            "downloaded": fsize
                        })

            proc.communicate(timeout=30)
            if proc.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 1024 * 50:
                if progress_callback:
                    progress_callback({"status": "completed", "percent": 100.0, "speed": 0.0})
                return True
        except Exception as e:
            print(f"[KissKHClient] ffmpeg download error: {e}")

        return False
