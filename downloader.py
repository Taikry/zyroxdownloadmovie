"""
Hongguo Duanju Downloader Core Engine
Platform: https://hongguoduanju.com/
Includes VIP episode resolution via Android API signature & CENC decryption.
"""

import os
import re
import json
import time
import urllib.parse
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Tuple, Callable, Any
import requests

import hongguo_resolver
from dramabox_client import DramaboxClient
from iqiyi_client import IQIYIClient
try:
    from wetv_client import WeTVClient
except ImportError:
    WeTVClient = None

try:
    from kisskh_client import KissKHClient
except ImportError:
    KissKHClient = None

try:
    from youku_client import YoukuClient
except ImportError:
    YoukuClient = None

try:
    from bilibili_client import BilibiliClient
except ImportError:
    BilibiliClient = None


try:
    import sys
    _bp_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bypass_src")
    if _bp_path not in sys.path:
        sys.path.insert(0, _bp_path)
    from core.bypass.reelshort import ReelShortBypassManager
    from core.bypass.shorttv import ShortTVBypassManager
except Exception as _e_multi:
    ReelShortBypassManager = None
    ShortTVBypassManager = None

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36',
    'Referer': 'https://hongguoduanju.com/',
    'Origin': 'https://hongguoduanju.com',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}


def get_ffmpeg_path() -> str:
    """Find ffmpeg binary in local directory, system PATH, or imageio-ffmpeg."""
    import shutil
    local_ffmpeg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg.exe")
    if os.path.exists(local_ffmpeg):
        return local_ffmpeg
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def sanitize_filename(name: str) -> str:
    """Remove illegal characters for Windows filesystem."""
    clean = re.sub(r'[\\/*?:"<>|]', "", name)
    clean = clean.strip().replace("\n", " ").replace("\r", " ")
    return clean or "drama_video"


def extract_series_id(input_str: str) -> Optional[str]:
    """
    Extracts series_id from URL or raw ID string.
    Supports formats:
    - https://hongguoduanju.com/player/7679411071647484953
    - https://hongguoduanju.com/player/7679411071647484953/7679445840456338494
    - https://hongguoduanju.com/detail?series_id=7679411071647484953
    - 7679411071647484953
    """
    if not input_str:
        return None
    input_str = input_str.strip()
    match = re.search(r'series_id=(\d+)', input_str)
    if match:
        return match.group(1)

    match = re.search(r'/player/(\d+)', input_str)
    if match:
        return match.group(1)

    match = re.search(r'/detail/(\d+)', input_str)
    if match:
        return match.group(1)

    match = re.search(r'^(\d{15,22})$', input_str)
    if match:
        return match.group(1)

    return None


class HongguoClient:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    def _extract_router_data(self, html: str) -> Optional[Dict]:
        match = re.search(r'_ROUTER_DATA\s*=\s*(\{.*?\});\s*(?:function|</script>)', html)
        if match:
            try:
                return json.loads(match.group(1))
            except Exception:
                pass
        return None

    def get_homepage_sections(self) -> List[Dict]:
        """
        Fetches the home sections as shown in the Hongguo UI:
        热播短剧 (all), 热播真人剧 (human), 热播漫剧 (comic), 热播AI剧 (ai)
        """
        url = "https://hongguoduanju.com/"
        try:
            res = self.session.get(url, timeout=15)
            if res.status_code != 200:
                return []
            data = self._extract_router_data(res.text)
            if not data:
                return []

            loader = data.get("loaderData", {})
            page_data = loader.get("page", {})
            raw_sections = page_data.get("homeSections", [])
            
            TAB_NAME_MAP = {
                "热播短剧": "រឿងភាគល្បីពេញនិយម",
                "热播真人剧": "រឿងភាគមនុស្សពិតល្បីៗ",
                "热播漫剧": "រឿងគំនូរជីវចលល្បីៗ",
                "热播AI剧": "រឿងភាគ AI ល្បីៗ"
            }
            sections = []
            for sec in raw_sections:
                raw_tn = sec.get("tab_name") or ""
                tab_name = TAB_NAME_MAP.get(raw_tn, raw_tn or "រឿងភាគខ្លី")
                tab_type = sec.get("tab_type") or "all"
                raw_videos = sec.get("video_list", [])

                videos = []
                for v in raw_videos:
                    sid = str(v.get("series_id") or "")
                    if not sid:
                        continue

                    # Extract tags
                    tags = []
                    raw_tags = v.get("tags") or v.get("category_list") or []
                    for t in raw_tags:
                        if isinstance(t, dict) and t.get("name"):
                            tags.append(t["name"].strip())
                        elif isinstance(t, str) and t.strip():
                            tags.append(t.strip())

                    ep_cnt = v.get("episode_cnt") or 0
                    badge = f"{ep_cnt} ភាគពេញ" if ep_cnt else "គ្រប់ភាគ"

                    videos.append({
                        "series_id": sid,
                        "title": v.get("series_title") or f"Drama {sid}",
                        "cover": v.get("series_cover") or "",
                        "badge": badge,
                        "episode_cnt": ep_cnt,
                        "intro": v.get("series_intro") or "",
                        "tags": tags[:4]
                    })

                sections.append({
                    "tab_name": tab_name,
                    "tab_type": tab_type,
                    "videos": videos
                })

            return sections
        except Exception as e:
            print(f"[HongguoClient] get_homepage_sections error: {e}")
            return []

    def get_category_dramas(self, category_type: str = "real-drama", page: int = 1) -> Dict[str, Any]:
        """
        Fetch dramas by category: real-drama, comic-drama, ai-drama, comic, etc.
        Returns dict with items, page, pages, total, has_more.
        """
        url = f"https://hongguoduanju.com/category/{category_type}"
        if page > 1:
            url += f"?page={page}"

        try:
            res = self.session.get(url, timeout=15)
            if res.status_code != 200:
                return {"items": [], "page": page, "pages": 1, "total": 0, "has_more": False}

            data = self._extract_router_data(res.text)
            if not data:
                return {"items": [], "page": page, "pages": 1, "total": 0, "has_more": False}

            loader = data.get("loaderData", {})
            cat_page = loader.get("category_$", {})
            rec_list = cat_page.get("recommendList", [])
            pag = cat_page.get("pagination", {})
            total = pag.get("total") or len(rec_list)
            total_pages = pag.get("totalPages") or 1
            has_more = page < total_pages

            items = []
            for item in rec_list:
                sid = str(item.get("series_id") or "")
                if not sid:
                    continue

                tags = []
                raw_tags = item.get("tags") or item.get("category_list") or []
                for t in raw_tags:
                    if isinstance(t, dict) and t.get("name"):
                        tags.append(t["name"].strip())
                    elif isinstance(t, str) and t.strip():
                        tags.append(t.strip())

                ep_cnt = item.get('episode_cnt') or 0
                badge = f"{ep_cnt} ភាគពេញ" if ep_cnt else "គ្រប់ភាគ"

                items.append({
                    "series_id": sid,
                    "title": item.get("series_name") or item.get("series_title") or f"Drama {sid}",
                    "cover": item.get("series_cover") or "",
                    "badge": badge,
                    "episode_cnt": ep_cnt,
                    "intro": item.get("series_intro") or "",
                    "tags": tags[:4]
                })

            return {
                "items": items,
                "page": page,
                "pages": total_pages,
                "total": total,
                "has_more": has_more
            }
        except Exception as e:
            print(f"[HongguoClient] get_category_dramas error: {e}")
            return {"items": [], "page": page, "pages": 1, "total": 0, "has_more": False}

    def search_dramas(self, keyword: str) -> List[Dict]:
        """Search dramas by keyword on hongguoduanju.com."""
        encoded_kw = urllib.parse.quote(keyword)
        url = f"https://hongguoduanju.com/search/{encoded_kw}"
        try:
            res = self.session.get(url, timeout=15)
            data = self._extract_router_data(res.text) if res.status_code == 200 else None
            if data:
                loader = data.get("loaderData", {})
                page_data = loader.get("search_(keyword)/page") or loader.get("search_page") or {}
                raw_list = page_data.get("searchList", [])
                results = []
                for item in raw_list:
                    vd = item.get("video_data", {})
                    sid = vd.get("series_id") or item.get("series_id")
                    if not sid:
                        continue
                    name = item.get("name") or vd.get("series_title") or "Unknown"
                    ep_cnt = vd.get("episode_cnt") or 0
                    cover = vd.get("series_cover") or ""
                    intro = vd.get("series_intro") or ""
                    tags = vd.get("category_list") or vd.get("genre") or []
                    tag_names = [t.get("name") if isinstance(t, dict) else str(t) for t in tags]

                    badge = f"{ep_cnt} ភាគពេញ" if ep_cnt else "គ្រប់ភាគ"

                    results.append({
                        "series_id": str(sid),
                        "title": name,
                        "cover": cover,
                        "badge": badge,
                        "episode_cnt": ep_cnt,
                        "intro": intro,
                        "tags": tag_names[:4]
                    })
                if results:
                    return results
        except Exception as e:
            print("[HongguoClient] Error parsing search results:", e)

        # Fallback: search live homepage & category feeds (web /search SSR is gated by bdms JS)
        kw_lower = keyword.strip().lower()
        if not kw_lower:
            return []
        fallback_hits = []
        seen_sids = set()
        try:
            for sec in self.get_homepage_sections():
                for v in sec.get("videos", []):
                    sid = str(v.get("series_id") or "")
                    title_l = (v.get("title") or "").lower()
                    intro_l = (v.get("intro") or "").lower()
                    if sid and sid not in seen_sids and (kw_lower in title_l or kw_lower in intro_l):
                        seen_sids.add(sid)
                        fallback_hits.append(v)
            for cat in ("real-drama", "comic-drama", "ai-drama", "comic"):
                cat_res = self.get_category_dramas(cat, page=1)
                for v in cat_res.get("items", []):
                    sid = str(v.get("series_id") or "")
                    title_l = (v.get("title") or "").lower()
                    intro_l = (v.get("intro") or "").lower()
                    if sid and sid not in seen_sids and (kw_lower in title_l or kw_lower in intro_l):
                        seen_sids.add(sid)
                        fallback_hits.append(v)
                if len(fallback_hits) >= 12:
                    break
        except Exception as exc:
            print(f"[HongguoClient] Search fallback error: {exc}")
        return fallback_hits

    def get_series_detail(self, series_id: str) -> Optional[Dict]:
        """Fetch full series metadata, episode count, and list of episode vids."""
        url = f"https://hongguoduanju.com/player/{series_id}"
        try:
            res = self.session.get(url, timeout=15)
            if res.status_code != 200:
                return None

            data = self._extract_router_data(res.text)
            if not data:
                return None

            loader = data.get("loaderData", {})
            page_data = None
            for k, v in loader.items():
                if v and isinstance(v, dict) and "seriesDetail" in v:
                    page_data = v
                    break

            if not page_data:
                return None

            sd = page_data["seriesDetail"]
            series_name = sd.get("series_name") or f"Series_{series_id}"
            web_vids = list(sd.get("vid_list", []))
            vids = list(web_vids)
            total_cnt = int(sd.get("episode_cnt") or len(vids))
            cover = sd.get("series_cover") or ""
            intro = sd.get("series_intro") or ""
            accessible_cnt = int(sd.get("accessible_episode_cnt", 3))

            # ALWAYS fetch full episode list via Android API (web page episode_cnt is capped at
            # preview count and vid_list is truncated to 3-5 preview v1_... hashes).
            android_vids: List[str] = []
            try:
                fetched_eps = hongguo_resolver.fetch_full_episode_list(series_id)
                if fetched_eps:
                    android_vids = [ep["vid"] for ep in fetched_eps]
                    if len(android_vids) > len(web_vids):
                        # Preserve working web v1_ hashes for free preview eps, append Android vids for rest
                        vids = [
                            str(web_vids[i]) if i < len(web_vids) and web_vids[i] else str(android_vids[i])
                            for i in range(len(android_vids))
                        ]
                        accessible_cnt = min(accessible_cnt, max(len(web_vids), 3), 3)
                    else:
                        vids = android_vids
                    total_cnt = max(total_cnt, len(vids))
                    print(f"[HongguoClient] Full episode list: {len(vids)} eps (web reported {sd.get('episode_cnt', '?')})")
            except Exception as exc:
                print(f"[HongguoClient] Full episode catalog fallback warning: {exc}")

            tags = []
            for t in (sd.get("tags") or sd.get("category_list") or []):
                if isinstance(t, dict) and t.get("name"):
                    tags.append(t["name"].strip())
                elif isinstance(t, str) and t.strip():
                    tags.append(t.strip())

            episodes = []
            for i, vid in enumerate(vids):
                is_free = (i < accessible_cnt)
                episodes.append({
                    "index": i + 1,
                    "vid": str(vid),
                    "android_vid": str(android_vids[i]) if i < len(android_vids) else str(vid),
                    "series_id": str(series_id),
                    "title": f"Episode {i + 1:02d}",
                    "is_accessible": True,  # All episodes downloadable via VIP resolver
                    "is_free": is_free,
                    "is_vip": not is_free,
                })

            return {
                "series_id": str(series_id),
                "title": series_name,
                "cover": cover,
                "intro": intro,
                "tags": tags[:6],
                "episode_count": len(episodes),
                "accessible_count": accessible_cnt,
                "episodes": episodes
            }
        except Exception as e:
            print(f"[HongguoClient] Error parsing series {series_id}:", e)
            return None

    def get_episode_video_url(self, series_id: str, vid: str) -> Optional[Dict]:
        """
        Fetches the direct video stream URL and CENC decryption key (if VIP).
        """
        # Step 1: Probe Hongguo public video CDN direct stream (reliable for accessible episodes)
        public_url = f"https://hongguoduanju.com/video/public/{vid}/360p.mp4"
        try:
            r_head = self.session.head(public_url, timeout=5, allow_redirects=True)
            if r_head.status_code == 200 and int(r_head.headers.get("content-length", 0)) > 10000:
                return {
                    "main_url": public_url,
                    "decryption_key": None,
                    "is_vip": False,
                    "duration": 0,
                    "width": 360,
                    "height": 640,
                }
        except Exception:
            pass

        # Step 2: Try Web Player page (for video_player_info or publicVideoSeo metadata)
        url = f"https://hongguoduanju.com/player/{series_id}/{vid}"
        try:
            res = self.session.get(url, timeout=10)
            if res.status_code == 200:
                data = self._extract_router_data(res.text)
                if data:
                    loader = data.get("loaderData", {})
                    for k, v in loader.items():
                        if v and isinstance(v, dict):
                            if "video_player_info" in v:
                                v_info = v["video_player_info"]
                                if v_info and v_info.get("main_url"):
                                    return {
                                        "main_url": v_info.get("main_url"),
                                        "decryption_key": None,
                                        "is_vip": False,
                                        "duration": v_info.get("duration", 0),
                                        "width": v_info.get("width"),
                                        "height": v_info.get("height"),
                                    }
                            seo = v.get("publicVideoSeo")
                            if seo and seo.get("available") and str(seo.get("itemId")) == str(vid):
                                return {
                                    "main_url": public_url,
                                    "decryption_key": None,
                                    "is_vip": False,
                                    "duration": seo.get("durationSeconds", 0),
                                    "width": seo.get("width", 360),
                                    "height": seo.get("height", 640),
                                }
        except Exception:
            pass

        # Step 3: Fallback to Android App API emulation for VIP episodes
        try:
            real_url, key_hex = hongguo_resolver.resolve_vip_direct_url(vid, max_retries=3)
            if real_url:
                return {
                    "main_url": real_url,
                    "decryption_key": key_hex,
                    "is_vip": True,
                }
        except Exception as exc:
            print(f"[HongguoClient] Failed to resolve VIP vid={vid}: {exc}")

        return None

    def download_file(
        self,
        url: str,
        dest_path: str,
        decryption_key: Optional[str] = None,
        progress_callback: Optional[Callable[[int, int, float], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> bool:
        """
        Downloads MP4 stream and decrypts CENC AES-CTR if decryption_key is supplied.
        """
        headers = dict(HEADERS)
        if "qznovelvod.com" in url or "snssdk.com" in url or "fqnovel" in url:
            headers['User-Agent'] = 'com.phoenix.read/71332'
            headers['Referer'] = 'https://novel.snssdk.com/'
        else:
            headers['Referer'] = 'https://hongguoduanju.com/'

        is_encrypted = bool(decryption_key)
        temp_dest = dest_path + (".enc.tmp" if is_encrypted else ".tmp")

        try:
            with self.session.get(url, headers=headers, stream=True, timeout=25) as r:
                if r.status_code != 200:
                    return False

                total_size = int(r.headers.get('content-length', 0))
                downloaded = 0
                chunk_size = 256 * 1024  # 256KB chunks
                start_time = time.time()
                last_time = start_time
                last_downloaded = 0

                parent_dir = os.path.dirname(dest_path)
                if parent_dir:
                    os.makedirs(parent_dir, exist_ok=True)

                with open(temp_dest, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=chunk_size):
                        if cancel_check and cancel_check():
                            f.close()
                            if os.path.exists(temp_dest):
                                os.remove(temp_dest)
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

            if is_encrypted:
                ffmpeg_bin = get_ffmpeg_path()
                cmd = [
                    ffmpeg_bin, "-y",
                    "-decryption_key", decryption_key,
                    "-i", temp_dest,
                    "-c", "copy",
                    "-movflags", "+faststart",
                    dest_path
                ]
                proc = subprocess.run(cmd, capture_output=True)
                if proc.returncode == 0 and os.path.exists(dest_path) and os.path.getsize(dest_path) > 1000:
                    if os.path.exists(temp_dest):
                        try:
                            os.remove(temp_dest)
                        except OSError:
                            pass
                    return True

                # Fallback to pure Python CENC decryption
                try:
                    with open(temp_dest, "rb") as ef:
                        enc_bytes = ef.read()
                    dec_bytes = hongguo_resolver.decrypt_mp4_cenc(enc_bytes, bytes.fromhex(decryption_key))
                    with open(dest_path, "wb") as df:
                        df.write(dec_bytes)
                    if os.path.exists(temp_dest):
                        try:
                            os.remove(temp_dest)
                        except OSError:
                            pass
                    return True
                except Exception as dec_err:
                    print(f"Decryption fallback failed: {dec_err}")
                    if os.path.exists(temp_dest):
                        try:
                            os.remove(temp_dest)
                        except OSError:
                            pass
                    return False
            else:
                if os.path.exists(dest_path):
                    os.remove(dest_path)
                os.rename(temp_dest, dest_path)
                return True

        except Exception as e:
            print("Download exception:", e)
            if os.path.exists(temp_dest):
                try:
                    os.remove(temp_dest)
                except OSError:
                    pass
            return False


@dataclass
class EpisodeDownloadTask:
    task_id: str
    series_id: str
    series_title: str
    episode_index: int
    episode_title: str
    vid: str
    dest_path: str
    status: str = "queued"  # queued, resolving, downloading, decrypting, completed, error, cancelled
    progress: float = 0.0   # 0.0 - 100.0
    downloaded_bytes: int = 0
    total_bytes: int = 0
    speed: float = 0.0      # bytes / sec
    is_vip: bool = False
    is_express: bool = False
    platform: str = "hongguo"
    video_url: str = ""
    error_msg: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)


CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")


def load_config() -> Dict[str, Any]:
    """Load persistent settings from config.json."""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print("[load_config] Error reading config.json:", e)
    return {}


def save_config(cfg: Dict[str, Any]):
    """Save persistent settings to config.json."""
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("[save_config] Error writing config.json:", e)


def pick_windows_folder_dialog(initial_dir: str = "") -> Optional[str]:
    """
    Opens a native Windows Folder Picker dialog (Tkinter with PowerShell fallback).
    Returns the selected folder path or None if cancelled.
    """
    # Attempt 1: Tkinter native dialog
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        start_dir = initial_dir if (initial_dir and os.path.exists(initial_dir)) else os.getcwd()
        selected = filedialog.askdirectory(
            initialdir=start_dir,
            title="ជ្រើសរើសថតរក្សាទុកវីដេអូ (Select Download Folder)"
        )
        root.destroy()
        if selected and os.path.exists(selected):
            return os.path.abspath(selected)
    except Exception as e:
        print("[pick_windows_folder_dialog] Tkinter error:", e)

    # Attempt 2: PowerShell FolderBrowserDialog fallback
    try:
        ps_script = '''
Add-Type -AssemblyName System.Windows.Forms
$fbd = New-Object System.Windows.Forms.FolderBrowserDialog
$fbd.Description = "ជ្រើសរើសថតរក្សាទុកវីដេអូ (Select Download Folder)"
$fbd.ShowNewFolderButton = $true
if ($fbd.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
    Write-Output $fbd.SelectedPath
}
'''
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True
        )
        out = res.stdout.strip()
        if out and os.path.exists(out):
            return os.path.abspath(out)
    except Exception as exc:
        print("[pick_windows_folder_dialog] PowerShell error:", exc)

    return None


class DownloadManager:
    def __init__(self, default_download_dir: Optional[str] = None, max_workers: int = 4):
        cfg = load_config()
        saved_dir = cfg.get("download_dir")
        if saved_dir and os.path.exists(saved_dir):
            default_download_dir = os.path.abspath(saved_dir)
        elif not default_download_dir:
            default_download_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")

        self.download_dir = os.path.abspath(default_download_dir)
        os.makedirs(self.download_dir, exist_ok=True)

        self.max_workers = cfg.get("max_workers", max_workers)
        self.client = HongguoClient()
        self.dramabox_client = DramaboxClient()
        self.iqiyi_client = IQIYIClient(auto_browser_cookies=False) if IQIYIClient else None
        self.iq_bypass = getattr(self.iqiyi_client, "bypass", None)
        self.wetv_client = WeTVClient() if WeTVClient else None
        self.kisskh_client = KissKHClient() if KissKHClient else None
        self.youku_client = YoukuClient() if YoukuClient else None
        self.bilibili_client = BilibiliClient() if BilibiliClient else None
        self.rs_bypass = ReelShortBypassManager() if ReelShortBypassManager else None
        self.st_bypass = ShortTVBypassManager() if ShortTVBypassManager else None
        self.tasks: Dict[str, EpisodeDownloadTask] = {}
        self.queue: List[str] = []
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=self.max_workers)
        self._is_paused = False
        self._cancelled_tasks = set()
        self.listeners: List[Callable[[Dict], None]] = []

    def set_download_dir(self, new_dir: str):
        abs_path = os.path.abspath(new_dir.strip())
        os.makedirs(abs_path, exist_ok=True)
        self.download_dir = abs_path
        cfg = load_config()
        cfg["download_dir"] = abs_path
        save_config(cfg)
        self._notify()

    def set_max_workers(self, workers: int):
        self.max_workers = max(1, min(16, workers))
        # Update thread pool
        old_executor = self._executor
        self._executor = ThreadPoolExecutor(max_workers=self.max_workers)

    def register_listener(self, callback: Callable[[Dict], None]):
        self.listeners.append(callback)

    def unregister_listener(self, callback: Callable[[Dict], None]):
        if callback in self.listeners:
            self.listeners.remove(callback)

    def _notify(self):
        status = self.get_status()
        for l in list(self.listeners):
            try:
                l(status)
            except Exception:
                pass

    def add_batch(
        self,
        series_id: str,
        episode_indices: Optional[List[int]] = None,
        platform: Optional[str] = None
    ) -> List[str]:
        """
        Adds all episodes or selected episode indices of a series to the download queue.
        Supports both Hongguo Duanju and DramaBox.
        """
        is_db = (platform == "dramabox") or DramaboxClient.is_dramabox(series_id)

        is_iq = (platform == "iqiyi") or IQIYIClient.is_iqiyi(series_id)
        if is_iq:
            detail = self.iqiyi_client.get_series_detail(series_id)
            if not detail or not detail.get("episodes"):
                raise ValueError(f"Could not load iQIYI episodes for: {series_id}")

            series_title = detail["title"]
            safe_series_folder = sanitize_filename(series_title)
            series_dir = os.path.join(self.download_dir, safe_series_folder)
            os.makedirs(series_dir, exist_ok=True)

            added_task_ids = []
            for ep in detail["episodes"]:
                idx = ep["index"]
                if episode_indices is not None and idx not in episode_indices:
                    continue

                task_id = f"iq_{detail['album_id']}_{idx}"
                ep_title = ep.get("title") or f"Episode {idx:02d}"
                dest_file = os.path.join(series_dir, f"{safe_series_folder}_EP{idx:02d}.mp4")

                tvid_val = ep.get("tvid", "")
                vid_val = ep.get("vid", "")
                pair_val = f"{tvid_val}|{vid_val}" if (tvid_val and vid_val) else ""

                if os.path.exists(dest_file) and os.path.getsize(dest_file) > 1024 * 50:
                    task = EpisodeDownloadTask(
                        task_id=task_id,
                        series_id=series_id,
                        series_title=series_title,
                        episode_index=idx,
                        episode_title=ep_title,
                        vid=ep.get("play_url", ""),
                        dest_path=dest_file,
                        status="completed",
                        progress=100.0,
                        downloaded_bytes=os.path.getsize(dest_file),
                        total_bytes=os.path.getsize(dest_file),
                        is_vip=bool(ep.get("is_vip", False)),
                        platform="iqiyi",
                        video_url=pair_val
                    )
                    with self._lock:
                        self.tasks[task_id] = task
                    continue

                task = EpisodeDownloadTask(
                    task_id=task_id,
                    series_id=series_id,
                    series_title=series_title,
                    episode_index=idx,
                    episode_title=ep_title,
                    vid=ep.get("play_url", ""),
                    dest_path=dest_file,
                    status="queued",
                    is_vip=bool(ep.get("is_vip", False)),
                    platform="iqiyi",
                    video_url=pair_val
                )
                with self._lock:
                    self.tasks[task_id] = task

                    self.queue.append(task_id)
                    added_task_ids.append(task_id)

                self._executor.submit(self._worker_download_task, task_id)

            self._notify()
            return added_task_ids

        # ─── REELSHORT BATCH ADD ───
        is_rs = (platform == "reelshort") or ("reelshort.com" in series_id.lower())
        if is_rs:
            if not self.rs_bypass:
                raise ValueError("ReelShort bypass engine is not available")
            title, eps, cover = self.rs_bypass.scraper.get_drama_info(series_id)
            if not eps:
                raise ValueError(f"Could not load ReelShort episodes for URL: {series_id}")

            series_title = title or "ReelShort Drama"
            safe_series_folder = sanitize_filename(series_title)
            series_dir = os.path.join(self.download_dir, safe_series_folder)
            os.makedirs(series_dir, exist_ok=True)

            added_task_ids = []
            for i, ep in enumerate(eps, 1):
                idx = ep.get("episode", i)
                if episode_indices is not None and idx not in episode_indices:
                    continue

                task_id = f"rs_{abs(hash(series_id)) % 1000000}_{idx}"
                ep_title = ep.get("title") or f"Episode {idx:02d}"
                dest_file = os.path.join(series_dir, f"{safe_series_folder}_EP{idx:02d}.mp4")

                if os.path.exists(dest_file) and os.path.getsize(dest_file) > 1024 * 50:
                    task = EpisodeDownloadTask(
                        task_id=task_id,
                        series_id=series_id,
                        series_title=series_title,
                        episode_index=idx,
                        episode_title=ep_title,
                        vid=ep.get("url", ""),
                        dest_path=dest_file,
                        status="completed",
                        progress=100.0,
                        downloaded_bytes=os.path.getsize(dest_file),
                        total_bytes=os.path.getsize(dest_file),
                        platform="reelshort"
                    )
                    with self._lock:
                        self.tasks[task_id] = task
                    continue

                task = EpisodeDownloadTask(
                    task_id=task_id,
                    series_id=series_id,
                    series_title=series_title,
                    episode_index=idx,
                    episode_title=ep_title,
                    vid=ep.get("url", ""),
                    dest_path=dest_file,
                    status="queued",
                    platform="reelshort"
                )
                with self._lock:
                    self.tasks[task_id] = task
                    self.queue.append(task_id)
                    added_task_ids.append(task_id)

                self._executor.submit(self._worker_download_task, task_id)

            self._notify()
            return added_task_ids

        # ─── SHORTTV BATCH ADD ───
        is_st = (platform == "shorttv") or any(d in series_id.lower() for d in ["shorttv.net", "shortmax.com"])
        if is_st:
            if not self.st_bypass:
                raise ValueError("ShortTV bypass engine is not available")
            title, eps, cover = self.st_bypass.get_drama_info(series_id)
            if not eps:
                raise ValueError(f"Could not load ShortTV episodes for URL: {series_id}")

            series_title = title or "ShortTV Drama"
            safe_series_folder = sanitize_filename(series_title)
            series_dir = os.path.join(self.download_dir, safe_series_folder)
            os.makedirs(series_dir, exist_ok=True)

            added_task_ids = []
            for i, ep in enumerate(eps, 1):
                idx = ep.get("episode", i)
                if episode_indices is not None and idx not in episode_indices:
                    continue

                task_id = f"st_{abs(hash(series_id)) % 1000000}_{idx}"
                ep_title = ep.get("title") or f"Episode {idx:02d}"
                dest_file = os.path.join(series_dir, f"{safe_series_folder}_EP{idx:02d}.mp4")

                if os.path.exists(dest_file) and os.path.getsize(dest_file) > 1024 * 50:
                    task = EpisodeDownloadTask(
                        task_id=task_id,
                        series_id=series_id,
                        series_title=series_title,
                        episode_index=idx,
                        episode_title=ep_title,
                        vid=ep.get("url", ""),
                        dest_path=dest_file,
                        status="completed",
                        progress=100.0,
                        downloaded_bytes=os.path.getsize(dest_file),
                        total_bytes=os.path.getsize(dest_file),
                        platform="shorttv"
                    )
                    with self._lock:
                        self.tasks[task_id] = task
                    continue

                task = EpisodeDownloadTask(
                    task_id=task_id,
                    series_id=series_id,
                    series_title=series_title,
                    episode_index=idx,
                    episode_title=ep_title,
                    vid=ep.get("url", ""),
                    dest_path=dest_file,
                    status="queued",
                    platform="shorttv"
                )
                with self._lock:
                    self.tasks[task_id] = task
                    self.queue.append(task_id)
                    added_task_ids.append(task_id)

                self._executor.submit(self._worker_download_task, task_id)

            self._notify()
            return added_task_ids

        # ─── WETV / TENCENT VIDEO BATCH ADD ───
        is_wetv = (platform == "wetv") or (WeTVClient.is_wetv(series_id) if WeTVClient else False)
        if is_wetv:
            if not self.wetv_client:
                raise ValueError("WeTV client is not available")
            detail = self.wetv_client.get_series_detail(series_id)
            if not detail or not detail.get("episodes"):
                raise ValueError(f"Could not load WeTV details for ID: {series_id}")

            series_title = detail.get("title") or "WeTV Drama"
            safe_series_folder = sanitize_filename(series_title)
            series_dir = os.path.join(self.download_dir, safe_series_folder)
            os.makedirs(series_dir, exist_ok=True)

            added_task_ids = []
            all_eps = detail.get("episodes", [])

            for ep in all_eps:
                idx = ep["index"]
                if episode_indices is not None and idx not in episode_indices:
                    continue

                clean_cid = detail.get("cid") or "wetv"
                task_id = f"wetv_{clean_cid}_{idx}"
                ep_title = ep.get("title") or f"Episode {idx:02d}"
                dest_file = os.path.join(series_dir, f"{safe_series_folder}_EP{idx:02d}.mp4")

                is_ep_express = ep.get("is_express", False) or (idx > 20)
                if os.path.exists(dest_file) and os.path.getsize(dest_file) > 1024 * 50:
                    task = EpisodeDownloadTask(
                        task_id=task_id,
                        series_id=series_id,
                        series_title=series_title,
                        episode_index=idx,
                        episode_title=ep_title,
                        vid=ep.get("id") or ep.get("video_url") or "",
                        dest_path=dest_file,
                        status="completed",
                        progress=100.0,
                        downloaded_bytes=os.path.getsize(dest_file),
                        total_bytes=os.path.getsize(dest_file),
                        is_vip=ep.get("is_vip", False),
                        is_express=is_ep_express,
                        platform="wetv",
                        video_url=ep.get("video_url") or ""
                    )
                    with self._lock:
                        self.tasks[task_id] = task
                    continue

                task = EpisodeDownloadTask(
                    task_id=task_id,
                    series_id=series_id,
                    series_title=series_title,
                    episode_index=idx,
                    episode_title=ep_title,
                    vid=ep.get("id") or ep.get("video_url") or "",
                    dest_path=dest_file,
                    status="queued",
                    is_vip=ep.get("is_vip", False),
                    is_express=is_ep_express,
                    platform="wetv",
                    video_url=ep.get("video_url") or ""
                )

                with self._lock:
                    self.tasks[task_id] = task
                    self.queue.append(task_id)
                    added_task_ids.append(task_id)

                self._executor.submit(self._worker_download_task, task_id)

            self._notify()
            return added_task_ids

        # ─── KISSKH BATCH ADD ───
        is_kisskh = (platform == "kisskh") or (KissKHClient.is_kisskh(series_id) if KissKHClient else False)
        if is_kisskh:
            if not self.kisskh_client:
                raise ValueError("KissKH client is not available")
            detail = self.kisskh_client.get_series_detail(series_id)
            if not detail or not detail.get("episodes"):
                raise ValueError(f"Could not load KissKH details for: {series_id}")

            series_title = detail.get("title") or "KissKH Drama"
            safe_series_folder = sanitize_filename(series_title)
            series_dir = os.path.join(self.download_dir, safe_series_folder)
            os.makedirs(series_dir, exist_ok=True)

            added_task_ids = []
            all_eps = detail.get("episodes", [])

            for ep in all_eps:
                idx = ep["index"]
                if episode_indices is not None and idx not in episode_indices:
                    continue

                clean_sid = detail.get("series_id") or "kisskh"
                task_id = f"kisskh_{clean_sid}_{idx}"
                ep_title = ep.get("title") or f"Episode {idx:02d}"
                dest_file = os.path.join(series_dir, f"{safe_series_folder}_EP{idx:02d}.mp4")

                ep_identifier = str(ep.get("ep_id") or ep.get("id"))
                if os.path.exists(dest_file) and os.path.getsize(dest_file) > 1024 * 50:
                    task = EpisodeDownloadTask(
                        task_id=task_id,
                        series_id=series_id,
                        series_title=series_title,
                        episode_index=idx,
                        episode_title=ep_title,
                        vid=ep_identifier,
                        dest_path=dest_file,
                        status="completed",
                        progress=100.0,
                        downloaded_bytes=os.path.getsize(dest_file),
                        total_bytes=os.path.getsize(dest_file),
                        platform="kisskh"
                    )
                    with self._lock:
                        self.tasks[task_id] = task
                    added_task_ids.append(task_id)
                    continue

                task = EpisodeDownloadTask(
                    task_id=task_id,
                    series_id=series_id,
                    series_title=series_title,
                    episode_index=idx,
                    episode_title=ep_title,
                    vid=ep_identifier,
                    dest_path=dest_file,
                    status="queued",
                    platform="kisskh"
                )

                with self._lock:
                    self.tasks[task_id] = task
                    self.queue.append(task_id)
                    added_task_ids.append(task_id)

                self._executor.submit(self._worker_download_task, task_id)

        # ─── YOUKU BATCH ADD ───
        is_youku = (platform == "youku") or (YoukuClient.is_youku(series_id) if YoukuClient else False)
        if is_youku:
            if not self.youku_client:
                raise ValueError("Youku client is not available")
            detail = self.youku_client.get_series_detail(series_id)
            if not detail or not detail.get("episodes"):
                raise ValueError(f"Could not load Youku details for: {series_id}")

            series_title = detail.get("title") or "Youku Drama"
            safe_series_folder = sanitize_filename(series_title)
            series_dir = os.path.join(self.download_dir, safe_series_folder)
            os.makedirs(series_dir, exist_ok=True)

            added_task_ids = []
            all_eps = detail.get("episodes", [])

            for ep in all_eps:
                idx = ep["index"]
                if episode_indices is not None and idx not in episode_indices:
                    continue

                clean_sid = detail.get("book_id") or "youku"
                task_id = f"youku_{clean_sid}_{idx}"
                ep_title = ep.get("title") or f"Episode {idx:02d}"
                dest_file = os.path.join(series_dir, f"{safe_series_folder}_EP{idx:02d}.mp4")

                ep_identifier = str(ep.get("id") or ep.get("video_url") or idx)
                video_url = ep.get("video_url") or ""

                if os.path.exists(dest_file) and os.path.getsize(dest_file) > 1024 * 50:
                    task = EpisodeDownloadTask(
                        task_id=task_id,
                        series_id=series_id,
                        series_title=series_title,
                        episode_index=idx,
                        episode_title=ep_title,
                        vid=ep_identifier,
                        dest_path=dest_file,
                        status="completed",
                        progress=100.0,
                        downloaded_bytes=os.path.getsize(dest_file),
                        total_bytes=os.path.getsize(dest_file),
                        platform="youku",
                        video_url=video_url
                    )
                    with self._lock:
                        self.tasks[task_id] = task
                    added_task_ids.append(task_id)
                    continue

                task = EpisodeDownloadTask(
                    task_id=task_id,
                    series_id=series_id,
                    series_title=series_title,
                    episode_index=idx,
                    episode_title=ep_title,
                    vid=ep_identifier,
                    dest_path=dest_file,
                    status="queued",
                    platform="youku",
                    video_url=video_url
                )

                with self._lock:
                    self.tasks[task_id] = task
                    self.queue.append(task_id)
                    added_task_ids.append(task_id)

                self._executor.submit(self._worker_download_task, task_id)

            self._notify()
            return added_task_ids

        # ─── BILIBILI BATCH ADD ───
        is_bili = (platform == "bilibili") or (BilibiliClient.is_bilibili(series_id) if BilibiliClient else False)
        if is_bili:
            if not self.bilibili_client:
                raise ValueError("Bilibili client is not available")
            detail = self.bilibili_client.get_series_detail(series_id)
            if not detail or not detail.get("episodes"):
                raise ValueError(f"Could not load Bilibili details for: {series_id}")

            series_title = detail.get("title") or "Bilibili Anime"
            safe_series_folder = sanitize_filename(series_title)
            series_dir = os.path.join(self.download_dir, safe_series_folder)
            os.makedirs(series_dir, exist_ok=True)

            added_task_ids = []
            all_eps = detail.get("episodes", [])

            for ep in all_eps:
                idx = ep["index"]
                if episode_indices is not None and idx not in episode_indices:
                    continue

                clean_sid = detail.get("book_id") or "bilibili"
                task_id = f"bili_{clean_sid}_{idx}"
                ep_title = ep.get("title") or f"Episode {idx:02d}"
                dest_file = os.path.join(series_dir, f"{safe_series_folder}_EP{idx:02d}.mp4")

                ep_identifier = str(ep.get("id") or idx)
                video_url = ep.get("video_url") or ""

                if os.path.exists(dest_file) and os.path.getsize(dest_file) > 1024 * 50:
                    task = EpisodeDownloadTask(
                        task_id=task_id,
                        series_id=series_id,
                        series_title=series_title,
                        episode_index=idx,
                        episode_title=ep_title,
                        vid=ep_identifier,
                        dest_path=dest_file,
                        status="completed",
                        progress=100.0,
                        downloaded_bytes=os.path.getsize(dest_file),
                        total_bytes=os.path.getsize(dest_file),
                        platform="bilibili",
                        video_url=video_url
                    )
                    with self._lock:
                        self.tasks[task_id] = task
                    added_task_ids.append(task_id)
                    continue

                task = EpisodeDownloadTask(
                    task_id=task_id,
                    series_id=series_id,
                    series_title=series_title,
                    episode_index=idx,
                    episode_title=ep_title,
                    vid=ep_identifier,
                    dest_path=dest_file,
                    status="queued",
                    platform="bilibili",
                    video_url=video_url
                )

                with self._lock:
                    self.tasks[task_id] = task
                    self.queue.append(task_id)
                    added_task_ids.append(task_id)

                self._executor.submit(self._worker_download_task, task_id)

            self._notify()
            return added_task_ids

        if is_db:
            clean_id = DramaboxClient.extract_book_id(series_id) or series_id
            detail = self.dramabox_client.get_drama_detail(clean_id)
            if not detail or not detail.get("episodes"):
                raise ValueError(f"Could not load DramaBox details for ID: {series_id}")

            series_title = detail["title"]
            safe_series_folder = sanitize_filename(series_title)
            series_dir = os.path.join(self.download_dir, safe_series_folder)
            os.makedirs(series_dir, exist_ok=True)

            added_task_ids = []
            all_eps = detail["episodes"]

            for ep in all_eps:
                idx = ep["index"]
                if episode_indices is not None and idx not in episode_indices:
                    continue

                task_id = f"db_{clean_id}_{idx}"
                disp_num = ep.get("display_index", idx + 1)
                ep_title = ep.get("name") or f"Episode {disp_num:02d}"
                dest_file = os.path.join(series_dir, f"{safe_series_folder}_EP{disp_num:02d}.mp4")

                # Check if file already exists and is non-empty
                if os.path.exists(dest_file) and os.path.getsize(dest_file) > 1024 * 50:
                    task = EpisodeDownloadTask(
                        task_id=task_id,
                        series_id=clean_id,
                        series_title=series_title,
                        episode_index=idx,
                        episode_title=ep_title,
                        vid=ep.get("chapter_id", str(idx)),
                        dest_path=dest_file,
                        status="completed",
                        progress=100.0,
                        downloaded_bytes=os.path.getsize(dest_file),
                        total_bytes=os.path.getsize(dest_file),
                        is_vip=not ep.get("unlocked", False),
                        platform="dramabox",
                        video_url=ep.get("video_url") or ""
                    )
                    with self._lock:
                        self.tasks[task_id] = task
                    continue

                task = EpisodeDownloadTask(
                    task_id=task_id,
                    series_id=clean_id,
                    series_title=series_title,
                    episode_index=idx,
                    episode_title=ep_title,
                    vid=ep.get("chapter_id", str(idx)),
                    dest_path=dest_file,
                    status="queued",
                    is_vip=not ep.get("unlocked", False),
                    platform="dramabox",
                    video_url=ep.get("video_url") or ""
                )

                with self._lock:
                    self.tasks[task_id] = task
                    self.queue.append(task_id)
                    added_task_ids.append(task_id)

                self._executor.submit(self._worker_download_task, task_id)

            self._notify()
            return added_task_ids

        # Otherwise Hongguo Duanju
        detail = self.client.get_series_detail(series_id)
        if not detail or not detail.get("episodes"):
            if self.kisskh_client and KissKHClient and KissKHClient.is_kisskh(series_id):
                return self.add_batch(series_id=series_id, episode_indices=episode_indices, platform="kisskh")
            raise ValueError(f"Could not load details for drama ID: {series_id}")

        series_title = detail["title"]
        safe_series_folder = sanitize_filename(series_title)
        series_dir = os.path.join(self.download_dir, safe_series_folder)
        os.makedirs(series_dir, exist_ok=True)

        added_task_ids = []
        all_eps = detail["episodes"]

        for ep in all_eps:
            idx = ep["index"]
            if episode_indices is not None and idx not in episode_indices:
                continue

            task_id = f"{series_id}_{idx}"
            vid = ep["vid"]
            ep_title = ep.get("title") or f"Episode {idx:02d}"
            dest_file = os.path.join(series_dir, f"{safe_series_folder}_EP{idx:02d}.mp4")

            # Check if file already exists and is non-empty
            if os.path.exists(dest_file) and os.path.getsize(dest_file) > 1024 * 50:
                task = EpisodeDownloadTask(
                    task_id=task_id,
                    series_id=series_id,
                    series_title=series_title,
                    episode_index=idx,
                    episode_title=ep_title,
                    vid=vid,
                    dest_path=dest_file,
                    status="completed",
                    progress=100.0,
                    downloaded_bytes=os.path.getsize(dest_file),
                    total_bytes=os.path.getsize(dest_file),
                    is_vip=ep.get("is_vip", False),
                    platform="hongguo"
                )
                with self._lock:
                    self.tasks[task_id] = task
                continue

            task = EpisodeDownloadTask(
                task_id=task_id,
                series_id=series_id,
                series_title=series_title,
                episode_index=idx,
                episode_title=ep_title,
                vid=vid,
                dest_path=dest_file,
                status="queued",
                is_vip=ep.get("is_vip", False),
                platform="hongguo"
            )

            with self._lock:
                self.tasks[task_id] = task
                self.queue.append(task_id)
                added_task_ids.append(task_id)

            self._executor.submit(self._worker_download_task, task_id)

        self._notify()
        return added_task_ids

    def _worker_download_task(self, task_id: str):
        with self._lock:
            task = self.tasks.get(task_id)
            if not task:
                return

        while self._is_paused:
            time.sleep(0.5)
            if task_id in self._cancelled_tasks:
                task.status = "cancelled"
                self._notify()
                return

        if task_id in self._cancelled_tasks:
            task.status = "cancelled"
            self._notify()
            return

        def prog_cb(downloaded, total, speed):
            task.downloaded_bytes = downloaded
            task.total_bytes = total
            task.speed = speed
            if total > 0:
                task.progress = round((downloaded / total) * 100, 1)
            self._notify()

        def cancel_chk():
            return (task_id in self._cancelled_tasks)

        if task.platform == "iqiyi":
            task.status = "downloading"
            self._notify()

            tvid_param = None
            vid_param = None
            if task.video_url and "|" in task.video_url:
                parts = task.video_url.split("|", 1)
                tvid_param = parts[0]
                vid_param = parts[1]

            ok = self.iqiyi_client.download(
                page_url=task.vid or task.series_id,
                output_path=task.dest_path,
                progress_callback=prog_cb,
                cancel_check=cancel_chk,
                tvid=tvid_param,
                vid=vid_param
            )

            if task_id in self._cancelled_tasks:
                task.status = "cancelled"
            elif ok:
                task.status = "completed"
                task.progress = 100.0
                task.speed = 0.0
                if os.path.exists(task.dest_path):
                    task.downloaded_bytes = os.path.getsize(task.dest_path)
                    task.total_bytes = task.downloaded_bytes
            else:
                task.status = "error"
                if not task.error_msg:
                    if task.is_vip:
                        task.error_msg = "ភាគនេះជា VIP (ត្រូវការ cookies.txt ឬ VIP account ដើម្បីទាញយក)"
                    else:
                        task.error_msg = "មិនអាចទាញយក stream ពី iQIYI បានទេ"

            self._notify()
            return

        # ─── WETV DOWNLOAD BRANCH ───
        if task.platform == "wetv":
            task.status = "downloading"
            self._notify()

            def wetv_prog(info):
                if "percent" in info:
                    try:
                        task.progress = float(info["percent"])
                    except (ValueError, TypeError):
                        pass
                if "speed" in info:
                    spd = info["speed"]
                    if isinstance(spd, (int, float)):
                        task.speed = float(spd)
                    else:
                        task.speed = 1024.0 * 1024.0
                self._notify()

            if self.wetv_client:
                ok = self.wetv_client.download_episode(
                    episode={
                        "id": task.vid,
                        "video_url": task.video_url or task.vid,
                        "title": task.episode_title,
                        "series_title": task.series_title,
                        "index": task.episode_index,
                        "vid": task.vid,
                        "is_express": getattr(task, "is_express", False) or (task.episode_index > 20)
                    },
                    output_path=task.dest_path,
                    progress_callback=wetv_prog
                )
            else:
                ok = False

            if task_id in self._cancelled_tasks:
                task.status = "cancelled"
            elif ok:
                task.status = "completed"
                task.progress = 100.0
                task.speed = 0.0
                if os.path.exists(task.dest_path):
                    task.downloaded_bytes = os.path.getsize(task.dest_path)
                    task.total_bytes = task.downloaded_bytes
            else:
                task.status = "error"
                if not task.error_msg:
                    task.error_msg = "មិនអាចទាញយក stream ពី WeTV បានទេ"

            self._notify()
            return

        # ─── KISSKH DOWNLOAD BRANCH ───
        if task.platform == "kisskh":
            task.status = "downloading"
            self._notify()

            def kisskh_prog(info):
                if "percent" in info:
                    try:
                        task.progress = float(info["percent"])
                    except (ValueError, TypeError):
                        pass
                if "speed" in info:
                    try:
                        task.speed = float(info["speed"])
                    except (ValueError, TypeError):
                        pass
                if "downloaded" in info:
                    try:
                        task.downloaded_bytes = int(info["downloaded"])
                    except (ValueError, TypeError):
                        pass
                self._notify()

            cancel_chk = lambda: (self._is_paused or (task_id in self._cancelled_tasks))

            if self.kisskh_client:
                d_id, _ = KissKHClient.extract_drama_id_and_ep(task.series_id)
                ok = self.kisskh_client.download_episode(
                    episode={
                        "ep_id": task.vid,
                        "id": task.vid,
                        "drama_id": d_id,
                        "index": task.episode_index,
                        "number": task.episode_index,
                        "series_title": task.series_title
                    },
                    output_path=task.dest_path,
                    progress_callback=kisskh_prog,
                    cancel_check=cancel_chk
                )
            else:
                ok = False

            if task_id in self._cancelled_tasks:
                task.status = "cancelled"
            elif ok:
                task.status = "completed"
                task.progress = 100.0
                task.speed = 0.0
                if os.path.exists(task.dest_path):
                    task.downloaded_bytes = os.path.getsize(task.dest_path)
                    task.total_bytes = task.downloaded_bytes
            else:
                task.status = "error"
                if not task.error_msg:
                    task.error_msg = "មិនអាចទាញយក stream ពី KissKH បានទេ"

            self._notify()
            return

        # ─── YOUKU DOWNLOAD BRANCH ───
        if task.platform == "youku":
            task.status = "downloading"
            self._notify()

            def youku_prog(info):
                if "percent" in info:
                    try:
                        task.progress = float(info["percent"])
                    except (ValueError, TypeError):
                        pass
                if "speed" in info:
                    try:
                        task.speed = float(info["speed"])
                    except (ValueError, TypeError):
                        pass
                if "downloaded" in info:
                    try:
                        task.downloaded_bytes = int(info["downloaded"])
                    except (ValueError, TypeError):
                        pass
                self._notify()

            cancel_chk = lambda: (self._is_paused or (task_id in self._cancelled_tasks))

            if self.youku_client:
                ok = self.youku_client.download_episode(
                    episode={
                        "id": task.vid,
                        "video_url": task.video_url or task.vid,
                        "title": task.episode_title,
                        "series_title": task.series_title,
                        "index": task.episode_index,
                        "series_id": task.series_id
                    },
                    output_path=task.dest_path,
                    progress_callback=youku_prog,
                    cancel_check=cancel_chk
                )
            else:
                ok = False

            if task_id in self._cancelled_tasks:
                task.status = "cancelled"
            elif ok:
                task.status = "completed"
                task.progress = 100.0
                task.speed = 0.0
                if os.path.exists(task.dest_path):
                    task.downloaded_bytes = os.path.getsize(task.dest_path)
                    task.total_bytes = task.downloaded_bytes
            else:
                task.status = "error"
                if not task.error_msg:
                    task.error_msg = "មិនអាចទាញយក stream ពី Youku បានទេ"

            self._notify()
            return

        # ─── BILIBILI DOWNLOAD BRANCH ───
        if task.platform == "bilibili":
            task.status = "downloading"
            self._notify()

            def bili_prog(info):
                if "percent" in info:
                    try:
                        task.progress = float(info["percent"])
                    except (ValueError, TypeError):
                        pass
                if "speed" in info:
                    try:
                        task.speed = float(info["speed"])
                    except (ValueError, TypeError):
                        pass
                if "downloaded" in info:
                    try:
                        task.downloaded_bytes = int(info["downloaded"])
                    except (ValueError, TypeError):
                        pass
                if "total" in info:
                    try:
                        task.total_bytes = int(info["total"])
                    except (ValueError, TypeError):
                        pass
                self._notify()

            cancel_chk = lambda: (self._is_paused or (task_id in self._cancelled_tasks))

            if self.bilibili_client:
                ok = self.bilibili_client.download_episode(
                    episode={
                        "id": task.vid,
                        "video_url": task.video_url or task.vid,
                        "title": task.episode_title,
                        "series_title": task.series_title,
                        "index": task.episode_index,
                        "series_id": task.series_id
                    },
                    output_path=task.dest_path,
                    progress_callback=bili_prog,
                    cancel_check=cancel_chk
                )
            else:
                ok = False

            if task_id in self._cancelled_tasks:
                task.status = "cancelled"
            elif ok:
                task.status = "completed"
                task.progress = 100.0
                task.speed = 0.0
                if os.path.exists(task.dest_path):
                    task.downloaded_bytes = os.path.getsize(task.dest_path)
                    task.total_bytes = task.downloaded_bytes
            else:
                task.status = "error"
                if not task.error_msg:
                    task.error_msg = "មិនអាចទាញយក stream ពី Bilibili បានទេ"

            self._notify()
            return

        # ─── DRAMABOX DOWNLOAD BRANCH ───
        if task.platform == "dramabox":
            if not task.video_url:
                # If video_url wasn't cached, try resolving directly from DramaBox SAPI
                try:
                    task.video_url = self.dramabox_client.get_chapter_video_url(task.series_id, task.episode_index)
                    if not task.video_url:
                        detail = self.dramabox_client.get_drama_detail(task.series_id)
                        found_ep = next((e for e in detail.get("episodes", []) if e.get("index") == task.episode_index), None)
                        if found_ep and found_ep.get("video_url"):
                            task.video_url = found_ep["video_url"]
                except Exception:
                    pass

            if not task.video_url:
                task.status = "error"
                task.error_msg = "ភាគនេះជាប់សោរលើ DramaBox (Locked episode)"
                self._notify()
                return

            task.status = "downloading"
            self._notify()

            ok = self.dramabox_client.download_chapter(
                url=task.video_url,
                dest_path=task.dest_path,
                progress_callback=prog_cb,
                cancel_check=cancel_chk
            )

            if task_id in self._cancelled_tasks:
                task.status = "cancelled"
            elif ok:
                task.status = "completed"
                task.progress = 100.0
                task.speed = 0.0
                if os.path.exists(task.dest_path):
                    task.downloaded_bytes = os.path.getsize(task.dest_path)
                    task.total_bytes = task.downloaded_bytes
            else:
                task.status = "error"
                if not task.error_msg:
                    task.error_msg = "DramaBox download failed"

            self._notify()
            return

        # ─── REELSHORT DOWNLOAD BRANCH ───
        if task.platform == "reelshort":
            if not task.video_url and self.rs_bypass:
                try:
                    task.video_url = self.rs_bypass.bypass(task.vid)
                except Exception as e:
                    print(f"[ReelShort] bypass error: {e}")

            if not task.video_url:
                task.status = "error"
                task.error_msg = "ReelShort bypass could not resolve video URL"
                self._notify()
                return

            task.status = "downloading"
            self._notify()

            ok = self.dramabox_client.download_chapter(
                url=task.video_url,
                dest_path=task.dest_path,
                progress_callback=prog_cb,
                cancel_check=cancel_chk
            )

            if task_id in self._cancelled_tasks:
                task.status = "cancelled"
            elif ok:
                task.status = "completed"
                task.progress = 100.0
                task.speed = 0.0
                if os.path.exists(task.dest_path):
                    task.downloaded_bytes = os.path.getsize(task.dest_path)
                    task.total_bytes = task.downloaded_bytes
            else:
                task.status = "error"
                if not task.error_msg:
                    task.error_msg = "ReelShort download failed"

            self._notify()
            return

        # ─── SHORTTV DOWNLOAD BRANCH ───
        if task.platform == "shorttv":
            if not task.video_url and self.st_bypass:
                try:
                    task.video_url = self.st_bypass.bypass(task.vid)
                except Exception as e:
                    print(f"[ShortTV] bypass error: {e}")

            if not task.video_url:
                task.status = "error"
                task.error_msg = "ShortTV bypass could not resolve video URL"
                self._notify()
                return

            task.status = "downloading"
            self._notify()

            ok = self.dramabox_client.download_chapter(
                url=task.video_url,
                dest_path=task.dest_path,
                progress_callback=prog_cb,
                cancel_check=cancel_chk
            )

            if task_id in self._cancelled_tasks:
                task.status = "cancelled"
            elif ok:
                task.status = "completed"
                task.progress = 100.0
                task.speed = 0.0
                if os.path.exists(task.dest_path):
                    task.downloaded_bytes = os.path.getsize(task.dest_path)
                    task.total_bytes = task.downloaded_bytes
            else:
                task.status = "error"
                if not task.error_msg:
                    task.error_msg = "ShortTV download failed"

            self._notify()
            return

        # ─── HONGGUO DUANJU DOWNLOAD BRANCH ───
        task.status = "resolving"
        self._notify()

        stream_info = self.client.get_episode_video_url(task.series_id, task.vid)
        if not stream_info or not stream_info.get("main_url"):
            task.status = "error"
            task.error_msg = "Could not resolve video stream"
            self._notify()
            return

        main_url = stream_info["main_url"]
        decryption_key = stream_info.get("decryption_key")
        task.is_vip = bool(stream_info.get("is_vip"))
        task.status = "downloading"
        self._notify()

        ok = self.client.download_file(
            url=main_url,
            dest_path=task.dest_path,
            decryption_key=decryption_key,
            progress_callback=prog_cb,
            cancel_check=cancel_chk
        )

        if task_id in self._cancelled_tasks:
            task.status = "cancelled"
        elif ok:
            task.status = "completed"
            task.progress = 100.0
            task.speed = 0.0
            if os.path.exists(task.dest_path):
                task.downloaded_bytes = os.path.getsize(task.dest_path)
                task.total_bytes = task.downloaded_bytes
        else:
            task.status = "error"
            if not task.error_msg:
                task.error_msg = "Download/decryption failed"

        self._notify()


    def pause_all(self):
        self._is_paused = True
        self._notify()

    def resume_all(self):
        self._is_paused = False
        self._notify()

    def cancel_task(self, task_id: str):
        self._cancelled_tasks.add(task_id)
        with self._lock:
            if task_id in self.tasks:
                self.tasks[task_id].status = "cancelled"
        self._notify()

    def cancel_all(self):
        with self._lock:
            for tid in self.tasks:
                self._cancelled_tasks.add(tid)
                if self.tasks[tid].status in ("queued", "resolving", "downloading"):
                    self.tasks[tid].status = "cancelled"
        self._notify()

    def clear_completed(self):
        with self._lock:
            to_del = [tid for tid, t in self.tasks.items() if t.status in ("completed", "cancelled", "error")]
            for tid in to_del:
                del self.tasks[tid]
        self._notify()

    def retry_task(self, task_id: str) -> bool:
        """Retry a failed or cancelled download task."""
        with self._lock:
            task = self.tasks.get(task_id)
            if not task or task.status not in ("error", "cancelled"):
                return False
            task.status = "queued"
            task.error_msg = ""
            task.progress = 0.0
            task.downloaded_bytes = 0
            task.speed = 0.0
            if task_id in self._cancelled_tasks:
                self._cancelled_tasks.remove(task_id)
            if task_id not in self.queue:
                self.queue.append(task_id)
        self._notify()
        self._executor.submit(self._worker_download_task, task_id)
        return True

    def retry_all_failed(self, series_id: Optional[str] = None) -> List[str]:
        """Retry all failed or cancelled tasks in the queue."""
        retried = []
        with self._lock:
            for task_id, task in list(self.tasks.items()):
                if task.status in ("error", "cancelled"):
                    if series_id and task.series_id != str(series_id):
                        continue
                    task.status = "queued"
                    task.error_msg = ""
                    task.progress = 0.0
                    task.downloaded_bytes = 0
                    task.speed = 0.0
                    if task_id in self._cancelled_tasks:
                        self._cancelled_tasks.remove(task_id)
                    if task_id not in self.queue:
                        self.queue.append(task_id)
                    retried.append(task_id)
        if retried:
            self._notify()
            for tid in retried:
                self._executor.submit(self._worker_download_task, tid)
        return retried

    def get_status(self) -> Dict:
        with self._lock:
            all_tasks = list(self.tasks.values())

        total = len(all_tasks)
        completed = sum(1 for t in all_tasks if t.status == "completed")
        downloading = sum(1 for t in all_tasks if t.status == "downloading")
        resolving = sum(1 for t in all_tasks if t.status == "resolving")
        queued = sum(1 for t in all_tasks if t.status == "queued")
        errors = sum(1 for t in all_tasks if t.status == "error")
        total_speed = 0.0
        for t in all_tasks:
            if t.status == "downloading":
                try:
                    total_speed += float(t.speed)
                except (ValueError, TypeError):
                    pass

        overall_progress = round((completed / total * 100), 1) if total > 0 else 0.0

        return {
            "is_paused": self._is_paused,
            "download_dir": self.download_dir,
            "total_tasks": total,
            "completed": completed,
            "active": downloading + resolving,
            "queued": queued,
            "errors": errors,
            "total_speed": round(total_speed, 1),
            "overall_progress": overall_progress,
            "tasks": [t.to_dict() for t in sorted(all_tasks, key=lambda x: (x.series_title, x.episode_index))]
        }
