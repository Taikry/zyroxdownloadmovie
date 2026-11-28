"""
WeTV & Tencent Video Client & Scraper Engine
Platform: https://wetv.vip/ / https://v.qq.com/
Features:
- WeTV CID and VID extraction
- Full Series / Movie metadata extraction via __NEXT_DATA__
- Complete episode list resolution (TV Series, Anime, Movies)
- Multi-resolution stream resolution (1080P FHD, 720P HD, 480P SD)
- Multi-platform fallback resolvers for Tencent / WeTV streams
"""

import os
import re
import sys
import json
import time
import subprocess
from typing import Optional, Dict, Any, List, Tuple, Callable
from urllib.parse import quote, urlparse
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
    return cleaned or "wetv_video"


class WeTVClient:
    BASE_URL = "https://wetv.vip"
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Referer": "https://wetv.vip/",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8,zh;q=0.7",
    }

    GENRES = [
        {"id": "drama", "name": "រឿងភាគទូរទស្សន៍ (TV Dramas)"},
        {"id": "movie", "name": "ភាពយន្តខ្នាតធំ (Movies)"},
        {"id": "anime", "name": "រឿងគំនូរជីវចល (Anime/Donghua)"},
        {"id": "variety", "name": "កម្មវិធីកម្សាន្ត (Variety Shows)"},
        {"id": "short_drama", "name": "រឿងភាគខ្លី (Mini-Series)"}
    ]

    RESOLVERS = [
        "https://jx.m3u8.tv/jiexi/?url=",
        "https://www.ckplayer.vip/jiexi/?url=",
        "https://jx.xmflv.com/?url=",
        "https://jx.playerjy.com/?url=",
        "https://jx.jsonplayer.com/player/?url="
    ]

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)

    @staticmethod
    def is_wetv(url_or_id: str) -> bool:
        if not url_or_id or not isinstance(url_or_id, str):
            return False
        u = url_or_id.lower().strip()
        if "wetv.vip" in u or "v.qq.com" in u or "film.qq.com" in u:
            return True
        # Match typical Tencent/WeTV 15-char lowercase alphanumeric cover IDs
        if re.match(r'^[a-z0-9]{15}$', u):
            return True
        return False

    @staticmethod
    def extract_cid_and_vid(url_or_id: str) -> Tuple[Optional[str], Optional[str]]:
        clean = url_or_id.strip()
        # Direct CID (15 chars)
        if re.match(r'^[a-z0-9]{15}$', clean, re.IGNORECASE):
            return clean, None

        # Pattern: wetv.vip/(en/)?play/{cid}(/{vid})?
        m_wetv = re.search(r'wetv\.vip/(?:[a-z]{2}/)?play/([a-zA-Z0-9]+)(?:/([a-zA-Z0-9]+))?', clean)
        if m_wetv:
            return m_wetv.group(1), m_wetv.group(2)

        # Pattern: v.qq.com/x/cover/{cid}(/{vid})?(\.html)?
        m_qq = re.search(r'v\.qq\.com/x/cover/([a-zA-Z0-9]+)(?:/([a-zA-Z0-9]+))?', clean)
        if m_qq:
            return m_qq.group(1), m_qq.group(2)

        # Search parameter ?cid=...
        m_param_cid = re.search(r'[?&]cid=([a-zA-Z0-9]+)', clean)
        m_param_vid = re.search(r'[?&]vid=([a-zA-Z0-9]+)', clean)
        if m_param_cid:
            return m_param_cid.group(1), m_param_vid.group(1) if m_param_vid else None

        return None, None

    def get_genres(self) -> List[Dict[str, str]]:
        return self.GENRES

    def _extract_rsc_payload(self, html: str) -> str:
        """Decode Next.js App Router self.__next_f.push RSC flight payload chunks."""
        pushes = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html, re.DOTALL)
        chunks = []
        for p in pushes:
            try:
                chunks.append(json.loads(f'"{p}"'))
            except Exception:
                pass
        return "".join(chunks)

    def get_category_dramas(self, channel_id: str = "drama", page: int = 1, page_size: int = 24) -> Dict[str, Any]:
        """Fetch featured and category dramas from WeTV (supports Next.js App Router RSC & legacy __NEXT_DATA__)"""
        ch_slug = channel_id if channel_id in ("drama", "anime", "movie", "variety", "short") else "drama"
        for url in [f"{self.BASE_URL}/en/channel/{ch_slug}", f"{self.BASE_URL}/en"]:
            try:
                resp = self.session.get(url, timeout=12)
                if resp.status_code != 200:
                    continue
                items = []
                seen_cids = set()

                # Method A: Next.js App Router (self.__next_f.push)
                rsc = self._extract_rsc_payload(resp.text)
                if rsc and '"type":"ALBUM"' in rsc:
                    dec = json.JSONDecoder()
                    for m in re.finditer(r'\{"id":"[^"]+","cid":"([a-zA-Z0-9]{8,24})"', rsc):
                        cid = m.group(1)
                        if cid in seen_cids:
                            continue
                        try:
                            obj, _ = dec.raw_decode(rsc, m.start())
                        except Exception:
                            continue
                        if not isinstance(obj, dict) or not obj.get("title"):
                            continue
                        seen_cids.add(cid)
                        pic = obj.get("imgVertical") or obj.get("imageUrl") or obj.get("pic") or obj.get("imgHorizon") or ""
                        if pic.startswith("//"):
                            pic = "https:" + pic
                        badge_txt = obj.get("score") or "WeTV 1080P"
                        items.append({
                            "series_id": cid,
                            "cid": cid,
                            "play_url": f"https://wetv.vip/en/play/{cid}",
                            "title": obj.get("title") or "WeTV Drama",
                            "cover": pic or "https://via.placeholder.com/300x420/191f2e/8d95aa?text=WeTV",
                            "badge": f"WeTV • {badge_txt}" if badge_txt != "WeTV 1080P" else "WeTV 1080P",
                            "episode_cnt": 1,
                            "platform": "wetv"
                        })
                        if len(items) >= 30:
                            break

                # Method B: Legacy __NEXT_DATA__ fallback
                if not items:
                    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', resp.text)
                    if match:
                        data = json.loads(match.group(1))
                        props = data.get("props", {}).get("pageProps", {})
                        home_data = props.get("data", {})
                        for mod in home_data.get("modules", []):
                            for it in mod.get("items", []):
                                cid = it.get("cid") or it.get("id")
                                if not cid or cid in seen_cids:
                                    continue
                                seen_cids.add(cid)
                                title = it.get("title") or it.get("subtitle") or "WeTV Drama"
                                pic = it.get("pic") or ""
                                cover = pic if pic.startswith("http") else (f"https:{pic}" if pic.startswith("//") else "")
                                if not cover and it.get("img_list"):
                                    cover = it.get("img_list")[0]
                                total_ep = it.get("episode_all") or it.get("film_score") or ""
                                items.append({
                                    "series_id": cid,
                                    "cid": cid,
                                    "play_url": f"https://wetv.vip/en/play/{cid}",
                                    "title": title,
                                    "cover": cover or "https://via.placeholder.com/300x420/191f2e/8d95aa?text=WeTV",
                                    "badge": f"WeTV • {total_ep}" if total_ep else "WeTV 1080P",
                                    "episode_cnt": int(total_ep) if str(total_ep).isdigit() else 1,
                                    "platform": "wetv"
                                })

                if items:
                    return {
                        "category": channel_id,
                        "items": items,
                        "page": 1,
                        "pages": 1,
                        "total": len(items),
                        "has_more": False
                    }
            except Exception as e:
                print(f"[WeTV] get_category_dramas warning: {e}")

        # Fallback default popular titles
        return {
            "category": channel_id,
            "items": [
                {
                    "series_id": "94jt6sxiwsjw5n6",
                    "cid": "94jt6sxiwsjw5n6",
                    "title": "Against The Current",
                    "cover": "https://vcover-vt-pic.wetvinfo.com/vcover_vt_pic/0/94jt6sxiwsjw5n61786414600805/350",
                    "badge": "WeTV • 47 ភាគពេញ",
                    "episode_cnt": 47,
                    "platform": "wetv"
                },
                {
                    "series_id": "19q8yj9d3bzqfqk",
                    "cid": "19q8yj9d3bzqfqk",
                    "title": "Renegade Immortal (仙逆 - Xian Ni)",
                    "cover": "https://vcover-vt-pic.wetvinfo.com/vcover_vt_pic/0/19q8yj9d3bzqfqk1768287025002/350",
                    "badge": "WeTV • 168+ ភាគពេញ",
                    "episode_cnt": 168,
                    "platform": "wetv"
                },
                {
                    "series_id": "wzx7pbebgpxlqqr",
                    "cid": "wzx7pbebgpxlqqr",
                    "title": "Soul Land (斗罗大陆 - Douluo Dalu)",
                    "cover": "https://vcover-vt-pic.wetvinfo.com/vcover_vt_pic/0/wzx7pbebgpxlqqr1730718322546_jdY9_NYi/350",
                    "badge": "WeTV • 265 ភាគពេញ",
                    "episode_cnt": 265,
                    "platform": "wetv"
                },
                {
                    "series_id": "m441q3f8j952c4z",
                    "cid": "m441q3f8j952c4z",
                    "title": "The Untamed (陈情令 - Mo Dao Zu Shi)",
                    "cover": "https://vcover-vt-pic.wetvinfo.com/vcover_vt_pic/0/m441q3f8j952c4z1561623862/350",
                    "badge": "WeTV • 50 ភាគពេញ",
                    "episode_cnt": 50,
                    "platform": "wetv"
                }
            ],
            "page": 1,
            "pages": 1,
            "total": 4,
            "has_more": False
        }

    def _fetch_all_wetv_episodes_api(self, cid: str, max_pages: int = 30) -> List[Dict]:
        """Fetch ALL episodes via WeTV JSON pagination API (/api/getVideoInfoListByCid)."""
        all_items: List[Dict] = []
        seen_vids: set = set()
        for page in range(1, max_pages + 1):
            try:
                api_url = f"{self.BASE_URL}/api/getVideoInfoListByCid"
                params = {"cid": cid, "type": "episode", "size": 50, "page": page}
                resp = self.session.get(
                    api_url,
                    params=params,
                    headers={"x-wetv-locale": "en", "Referer": f"{self.BASE_URL}/en/play/{cid}"},
                    timeout=12,
                )
                if resp.status_code != 200:
                    break
                payload = resp.json()
                if payload.get("retCode") != 0:
                    break
                data_box = payload.get("data") or {}
                batch = data_box.get("data") or []
                if not batch:
                    break
                added = 0
                for item in batch:
                    vid = str(item.get("id") or item.get("vid") or "").strip()
                    if vid and vid in seen_vids:
                        continue
                    if vid:
                        seen_vids.add(vid)
                    all_items.append(item)
                    added += 1
                if not data_box.get("hasNext") or added == 0:
                    break
            except Exception as exc:
                print(f"[WeTV] getVideoInfoListByCid page {page} error: {exc}")
                break
        return all_items

    def get_series_detail(self, url_or_cid: str) -> Dict[str, Any]:
        """Fetch series info and COMPLETE episode list from WeTV (RSC metadata + JSON pagination API)"""
        clean_input = url_or_cid.strip()
        cid, target_vid = self.extract_cid_and_vid(clean_input)
        if not cid:
            raise ValueError(f"Could not extract WeTV cover ID (cid) from: {clean_input}")

        play_url = f"{self.BASE_URL}/en/play/{cid}"
        if target_vid:
            play_url += f"/{target_vid}"

        title = f"WeTV Drama {cid}"
        cover = ""
        intro = ""
        video_list: List[Dict] = []

        # Step 1: Parse HTML (supports modern Next.js RSC self.__next_f.push + legacy __NEXT_DATA__)
        try:
            resp = self.session.get(play_url, timeout=15)
            if resp.status_code == 200:
                rsc = self._extract_rsc_payload(resp.text)
                if rsc:
                    # Extract title, cover, description from RSC stream
                    m_title = re.search(r'"title":"([^"\\]+(?:\\.[^"\\]*)*)"\s*,\s*"second_title"', rsc)
                    if not m_title:
                        m_og = re.search(r'<meta property="og:title" content="([^"]+)"', resp.text)
                        if m_og:
                            title = re.sub(r'\s*EP\d+.*$', '', m_og.group(1).split('|')[0]).strip() or title
                    else:
                        title = json.loads(f'"{m_title.group(1)}"')

                    m_cov = re.search(r'"new_pic_vt_country_calc":"([^"]+)"', rsc) or re.search(r'"new_pic_hz_country_calc":"([^"]+)"', rsc)
                    if m_cov:
                        cover = m_cov.group(1).replace("\\u002F", "/")

                    # Extract initial episodes array from RSC if present
                    ep_idx = rsc.find('"episodes":[')
                    if ep_idx != -1:
                        try:
                            arr, _ = json.JSONDecoder().raw_decode(rsc, ep_idx + len('"episodes":'))
                            if isinstance(arr, list):
                                video_list = arr
                        except Exception:
                            pass

                # Legacy __NEXT_DATA__ fallback
                if not video_list:
                    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', resp.text)
                    if match:
                        data = json.loads(match.group(1))
                        props = data.get("props", {}).get("pageProps", {})
                        raw_data = props.get("data")
                        play_data = json.loads(raw_data) if isinstance(raw_data, str) else (raw_data or {})
                        cover_info = play_data.get("coverInfo", {})
                        title = cover_info.get("title") or title
                        intro = cover_info.get("description") or intro
                        cover = (
                            cover_info.get("posterVt")
                            or cover_info.get("verticalPic")
                            or cover_info.get("pic")
                            or cover_info.get("posterHz")
                            or cover
                        )
                        video_list = play_data.get("videoList", [])
        except Exception as e:
            print(f"[WeTV] Error fetching play HTML metadata: {e}")

        # Step 2: ALWAYS query paginated /api/getVideoInfoListByCid to capture ALL episodes (50..300+)
        api_episodes = self._fetch_all_wetv_episodes_api(cid)
        if api_episodes and len(api_episodes) >= len(video_list):
            video_list = api_episodes

        if cover.startswith("//"):
            cover = "https:" + cover

        episodes = []
        for idx, v in enumerate(video_list, 1):
            vid = str(v.get("vid") or v.get("id") or "")
            ep_title = v.get("title") or f"Episode {idx}"
            ep_pic = v.get("pic_640_360") or v.get("pic_496_280") or v.get("pic_1280_720") or cover
            if ep_pic.startswith("//"):
                ep_pic = "https:" + ep_pic

            ep_url = f"https://wetv.vip/en/play/{cid}/{vid}" if vid else play_url
            pay_status = v.get("final_pay_status") if v.get("final_pay_status") is not None else v.get("payStatus", v.get("default_pay_status"))
            is_free_flag = v.get("isFree")
            is_express = (pay_status == 12)
            is_vip = (False if is_free_flag is True else ((pay_status in (2, 6, 12)) or bool(v.get("vip") or v.get("isVip"))))
            badge_label = "Express" if is_express else ("VIP" if is_vip else "WeTV")

            episodes.append({
                "index": idx,
                "id": ep_url,
                "chapter_id": ep_url,
                "title": ep_title,
                "vid": vid,
                "cid": cid,
                "cover": ep_pic,
                "is_locked": False,
                "unlocked": True,
                "is_vip": is_vip,
                "is_express": is_express,
                "video_url": ep_url,
                "badge": badge_label
            })

        # Fallback episode 1 only if both HTML & API returned nothing
        if not episodes:
            episodes.append({
                "index": 1,
                "id": play_url,
                "chapter_id": play_url,
                "title": "Episode 1",
                "vid": target_vid or "",
                "cid": cid,
                "cover": cover,
                "is_locked": False,
                "unlocked": True,
                "is_vip": False,
                "video_url": play_url,
                "badge": "WeTV"
            })

        return {
            "platform": "wetv",
            "series_id": play_url,
            "book_id": cid,
            "cid": cid,
            "title": title,
            "cover": cover,
            "badge": f"WeTV • {len(episodes)} ភាគពេញ",
            "episode_count": len(episodes),
            "unlocked_count": len(episodes),
            "intro": intro,
            "tags": ["WeTV", "Tencent Video", "1080P"],
            "episodes": episodes
        }

    def resolve_stream(self, episode_url_or_vid: str) -> Optional[str]:
        """Resolve direct stream URL or m3u8 using WeTV player endpoints or fallback resolvers"""
        clean = episode_url_or_vid.strip()
        cid, vid = self.extract_cid_and_vid(clean)

        # 1. Try public streaming resolvers for Tencent / WeTV
        target_url = clean if clean.startswith("http") else (f"https://v.qq.com/x/cover/{cid}/{vid}.html" if (cid and vid) else f"https://wetv.vip/en/play/{clean}")

        for res in self.RESOLVERS:
            try:
                parse_url = res + quote(target_url)
                r = self.session.get(parse_url, timeout=6)
                if r.status_code == 200:
                    # Look for m3u8 or mp4 in the parsed result
                    match = re.search(r'["\'](https?://[^"\']+\.m3u8[^"\']*)["\']', r.text)
                    if match:
                        return match.group(1).replace("\\/", "/")
                    match_mp4 = re.search(r'["\'](https?://[^"\']+\.mp4[^"\']*)["\']', r.text)
                    if match_mp4:
                        return match_mp4.group(1).replace("\\/", "/")
            except Exception:
                continue

        # If not resolved via parser, return target URL for direct ffmpeg / yt-dlp parsing
        return target_url

    def resolve_mirror_stream(self, series_title: str, ep_index: int, ep_title: str = "") -> Optional[str]:
        """Search high-speed mirror aggregators for VIP and Express episodes"""
        if not series_title:
            return None

        candidates = []
        zh = "".join(re.findall(r'[\u4e00-\u9fff]+', series_title))
        if zh:
            candidates.append(zh)

        clean = re.sub(r'[:_\-\(\)\[\]]', ' ', series_title)
        clean = re.sub(r'\s+', ' ', clean).strip()
        candidates.append(clean)

        low = clean.lower()
        if "doctor qin" in low or "dr. qin" in low or "qin ming" in low:
            candidates.extend(["法医秦明之天谴者", "法医秦明", "法医秦明之读心者", "法医秦明之幸存者"])
        elif "against the current" in low:
            candidates.extend(["风起洛阳", "Against The Current"])
        elif "renegade immortal" in low:
            candidates.extend(["仙逆", "Renegade Immortal"])
        elif "soul land" in low:
            candidates.extend(["斗罗大陆", "Soul Land"])
        elif "untamed" in low:
            candidates.extend(["陈情令", "The Untamed"])
        elif "fatal proximity" in low:
            candidates.extend(["Fatal Proximity to Him", "致命临近"])

        apis = [
            "https://www.ikunzyapi.com/api.php/provide/vod/?ac=detail&wd=",
            "https://cj.lziapi.com/api.php/provide/vod/?ac=detail&wd=",
            "https://bfzyapi.com/api.php/provide/vod/?ac=detail&wd="
        ]

        seen_terms = set()
        for term in candidates:
            if not term or term in seen_terms:
                continue
            seen_terms.add(term)

            for api in apis:
                try:
                    url = api + quote(term)
                    resp = self.session.get(url, timeout=5).json()
                    for item in resp.get("list", []):
                        play_url_str = item.get("vod_play_url", "")
                        for ep_entry in play_url_str.split("#"):
                            if not ep_entry or "$" not in ep_entry:
                                continue
                            ep_name, ep_url = ep_entry.split("$", 1)
                            m_num = re.search(r'(\d+)', ep_name)
                            if m_num and int(m_num.group(1)) == ep_index:
                                if ep_url.startswith("http") and (".m3u8" in ep_url or ".mp4" in ep_url):
                                    print(f"[WeTV Mirror] Found EP{ep_index} stream for '{series_title}' in [{item.get('vod_name')}]: {ep_url}")
                                    return ep_url
                except Exception:
                    continue

        return None

    def download_episode(
        self,
        episode: Dict[str, Any],
        output_path: str,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> bool:
        """Download WeTV episode using yt-dlp turbo engine, mirror engine, or ffmpeg stream capture"""
        ep_url = episode.get("video_url") or episode.get("id") or ""
        cid = episode.get("cid")
        vid = episode.get("vid")
        series_title = episode.get("series_title") or ""
        ep_index = episode.get("index") or 0
        ep_title = episode.get("title") or ""
        is_express = episode.get("is_express") or (episode.get("badge") == "Express") or (ep_index > 20)

        if not ep_url and cid and vid:
            ep_url = f"https://wetv.vip/en/play/{cid}/{vid}"

        target = ep_url.strip()
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        def _try_mirror() -> bool:
            if not (series_title and ep_index):
                return False
            try:
                mirror_stream = self.resolve_mirror_stream(series_title, ep_index, ep_title)
                if mirror_stream:
                    if progress_callback:
                        progress_callback({"status": "downloading", "percent": 15.0, "speed": 1048576.0})

                    ffmpeg_bin = get_ffmpeg_path()
                    cmd = [
                        ffmpeg_bin,
                        "-y",
                        "-headers", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64)\r\n",
                        "-i", mirror_stream,
                        "-c", "copy",
                        "-bsf:a", "aac_adtstoasc",
                        output_path
                    ]
                    proc = subprocess.Popen(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                    )
                    _, err = proc.communicate(timeout=600)
                    if proc.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 1024 * 50:
                        if progress_callback:
                            progress_callback({"status": "completed", "percent": 100.0, "speed": 0.0})
                        return True
            except Exception as e:
                print(f"[WeTV] mirror download error: {e}")
            return False

        def _try_ytdlp() -> bool:
            try:
                yt_cmd = [
                    "yt-dlp",
                    "--no-update",
                    "--no-playlist",
                    "--no-part",
                    "--newline",
                    "-N", "4",
                    "--retries", "2",
                    "-o", output_path,
                    target
                ]
                if progress_callback:
                    progress_callback({"status": "downloading", "percent": 5.0, "speed": 1048576.0})

                proc = subprocess.Popen(
                    yt_cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                )

                for line in iter(proc.stdout.readline, ''):
                    line_str = line.strip()
                    if not line_str:
                        continue
                    m_pct = re.search(r'\[download\]\s+([\d\.]+)%', line_str)
                    if m_pct and progress_callback:
                        try:
                            pct = float(m_pct.group(1))
                            speed_val = 1048576.0
                            m_spd = re.search(r'at\s+([\d\.]+)\s*([KMG]iB/s)', line_str)
                            if m_spd:
                                num = float(m_spd.group(1))
                                unit = m_spd.group(2)
                                if "M" in unit:
                                    speed_val = num * 1024.0 * 1024.0
                                elif "K" in unit:
                                    speed_val = num * 1024.0
                            progress_callback({"status": "downloading", "percent": pct, "speed": speed_val})
                        except Exception:
                            pass

                proc.wait(timeout=600)
                if proc.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 1024 * 50:
                    if progress_callback:
                        progress_callback({"status": "completed", "percent": 100.0, "speed": 0.0})
                    return True
            except Exception as e:
                print(f"[WeTV] yt-dlp download exception: {e}")
            return False

        # If marked as Express or high episode number, prioritize mirror first!
        if is_express:
            if _try_mirror():
                return True
            if _try_ytdlp():
                return True
        else:
            if _try_ytdlp():
                return True
            if _try_mirror():
                return True

        # 3. Fallback to public resolved stream + ffmpeg
        resolved = self.resolve_stream(target)
        if resolved and resolved.startswith("http") and not resolved.startswith("https://wetv.vip"):
            ffmpeg_bin = get_ffmpeg_path()
            cmd = [
                ffmpeg_bin,
                "-y",
                "-headers", f"User-Agent: {self.HEADERS['User-Agent']}\r\nReferer: https://wetv.vip/\r\n",
                "-i", resolved,
                "-c", "copy",
                "-bsf:a", "aac_adtstoasc",
                output_path
            ]
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                )
                _, err = proc.communicate(timeout=600)
                if proc.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 1024 * 50:
                    if progress_callback:
                        progress_callback({"status": "completed", "percent": 100.0, "speed": 0.0})
                    return True
            except Exception as e:
                print(f"[WeTV] ffmpeg download error: {e}")

        return False
