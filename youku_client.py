"""
Youku (优酷) Client & Scraper Engine
Platform: https://www.youku.com / https://youku.tv / https://v.youku.com
Features:
- Youku video ID and URL parsing (v.youku.com, youku.tv)
- Full drama / anime metadata extraction
- Complete episode list resolution
- Multi-resolution stream resolution (1080P FHD, 720P HD)
- High-speed mirror resolvers and VIP fallback engines
- Turbo FFmpeg batch downloading with live progress & speed tracking
"""

import os
import re
import sys
import json
import time
import subprocess
from typing import Optional, Dict, Any, List, Tuple, Callable
from urllib.parse import quote, unquote, urlparse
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
    return cleaned or "youku_video"


class YoukuClient:
    BASE_URL = "https://www.youku.com"
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Referer": "https://www.youku.com/",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    }

    GENRES = [
        {"id": "drama", "name": "រឿងភាគទូរទស្សន៍ (TV Dramas)"},
        {"id": "movie", "name": "ភាពយន្តខ្នាតធំ (Movies)"},
        {"id": "anime", "name": "រឿងគំនូរជីវចល (Anime/Donghua)"},
        {"id": "variety", "name": "កម្មវិធីកម្សាន្ត (Variety Shows)"},
        {"id": "short_drama", "name": "រឿងភាគខ្លី (Mini-Series)"}
    ]

    POPULAR_DRAMAS = [
        {
            "series_id": "XNTkwNDY1NjgwMA==",
            "title": "长月烬明 (Till The End of The Moon)",
            "cover": "https://ykimg.alicdn.com/develop/image/2023-04-06/3ff84db9622d1aeae015c9ffc6e7fe9c.jpg",
            "badge": "Youku • 40 ភាគពេញ",
            "episode_cnt": 40,
            "category": "drama",
            "platform": "youku",
            "intro": "រឿងភាគបុរាណបែបទេវកថាដ៏ល្បីល្បាញប្រចាំឆ្នាំ សម្តែងដោយ Luo Yunxi និង Bai Lu"
        },
        {
            "series_id": "XNTk3NzAwODc3Ng==",
            "title": "偷偷藏不住 (Hidden Love)",
            "cover": "https://ykimg.alicdn.com/develop/image/2023-06-20/8343940ee9e9d6854bcfb62e432d6dc0.jpg",
            "badge": "Youku • 25 ភាគពេញ",
            "episode_cnt": 25,
            "category": "drama",
            "platform": "youku",
            "intro": "រឿងភាគស្នេហាយុវវ័យផ្អែមល្ហែម សម្តែងដោយ Zhao Lusi និង Chen Zheyuan"
        },
        {
            "series_id": "XNjM5OTExMDkyOA==",
            "title": "墨雨云间 (The Double)",
            "cover": "https://ykimg.alicdn.com/develop/image/2024-06-02/92d53bfad6eb6a13d7890b95761fa6ca.jpg",
            "badge": "Youku • 40 ភាគពេញ",
            "episode_cnt": 40,
            "category": "drama",
            "platform": "youku",
            "intro": "រឿងភាគសងសឹកបុរាណដ៏អស្ចារ្យ សម្តែងដោយ Wu Jinyan និង Wang Xingyue"
        },
        {
            "series_id": "XNTkzODcyNDg3Mg==",
            "title": "少年歌行 (The Blood of Youth)",
            "cover": "https://ykimg.alicdn.com/develop/image/2022-12-26/651f89e5da1eefd4981d39b8bc1413a1.jpg",
            "badge": "Youku • 40 ភាគពេញ",
            "episode_cnt": 40,
            "category": "drama",
            "platform": "youku",
            "intro": "រឿងក្បាច់គុនយុទ្ធសិល្ប៍យុវវ័យដ៏រំភើបអស្ចារ្យ"
        },
        {
            "series_id": "XNjAwNjM2NDQ2MA==",
            "title": "异人之下 (I Am Nobody)",
            "cover": "https://ykimg.alicdn.com/develop/image/2023-08-04/9eb3bb9c501e74f88eefd2087593dae4.jpg",
            "badge": "Youku • 27 ភាគពេញ",
            "episode_cnt": 27,
            "category": "drama",
            "platform": "youku",
            "intro": "រឿងបែបអភូតហេតុវេទមន្តបច្ចុប្បន្ន ផ្អែកលើតុក្កតា Donghua ដ៏ល្បីល្បាញ"
        },
        {
            "series_id": "XNTk3MTE4NzI2NA==",
            "title": "当我飞奔向你 (When I Fly Towards You)",
            "cover": "https://ykimg.alicdn.com/develop/image/2023-06-13/468bc7f7ea414436531d054df51cefb3.jpg",
            "badge": "Youku • 24 ភាគពេញ",
            "episode_cnt": 24,
            "category": "drama",
            "platform": "youku",
            "intro": "រឿងភាគស្នេហាសាលារៀនដ៏កក់ក្តៅ និងផ្អែមល្ហែមបំផុត"
        },
        {
            "series_id": "XNTg4NzM2ODQ5Mg==",
            "title": "沉香如屑 (Immortal Samsara)",
            "cover": "https://ykimg.alicdn.com/develop/image/2022-07-20/4e11a3ae6c757c2bc3d7191176b6d2e6.jpg",
            "badge": "Youku • 59 ភាគពេញ",
            "episode_cnt": 59,
            "category": "drama",
            "platform": "youku",
            "intro": "រឿងភាគទេវកថាកំពូលស្នេហ៍ សម្តែងដោយ Yang Zi និង Cheng Yi"
        },
        {
            "series_id": "XNTkyNjE3NTMyOA==",
            "title": "点燃我，温暖你 (Lighter & Princess)",
            "cover": "https://ykimg.alicdn.com/develop/image/2022-11-03/dbbc66d6d87e07671755a02e646ebcf5.jpg",
            "badge": "Youku • 36 ភាគពេញ",
            "episode_cnt": 36,
            "category": "drama",
            "platform": "youku",
            "intro": "រឿងភាគស្នេហាអ្នកសរសេរកូដ Hacker ដ៏ទាក់ទាញ សម្តែងដោយ Chen Feiyu និង Zhang Jingyi"
        }
    ]

    RESOLVERS = [
        "https://jx.m3u8.tv/jiexi/?url=",
        "https://www.ckplayer.vip/jiexi/?url=",
        "https://jx.xmflv.com/?url=",
        "https://jx.playerjy.com/?url=",
        "https://jx.jsonplayer.com/player/?url=",
        "https://vip.bljiex.cc/?v="
    ]

    MIRROR_APIS = [
        "https://cj.lziapi.com/api.php/provide/vod/?ac=detail&wd=",
        "https://www.ikunzyapi.com/api.php/provide/vod/?ac=detail&wd=",
        "https://bfzyapi.com/api.php/provide/vod/?ac=detail&wd="
    ]

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)

    @staticmethod
    def is_youku(url_or_id: str) -> bool:
        if not url_or_id or not isinstance(url_or_id, str):
            return False
        u = url_or_id.lower().strip()
        if "youku.com" in u or "youku.tv" in u:
            return True
        # Typical Youku video id format (X...== or X followed by base64 chars)
        if re.match(r'^X[a-zA-Z0-9+=]{10,}$', url_or_id.strip()):
            return True
        return False

    @staticmethod
    def extract_id(url_or_id: str) -> Optional[str]:
        clean = url_or_id.strip()
        # Direct video ID
        if re.match(r'^X[a-zA-Z0-9+=]{10,}$', clean):
            return clean

        # Pattern: v.youku.com/v_show/id_([a-zA-Z0-9+=]+)
        m = re.search(r'v_show/id_([a-zA-Z0-9+=]+)', clean)
        if m:
            vid = m.group(1).rstrip(".html")
            return vid

        # Pattern: youku.tv/v/v_show/id_([a-zA-Z0-9+=]+)
        m_tv = re.search(r'youku\.tv/v(?:/v_show)?/id_([a-zA-Z0-9+=]+)', clean)
        if m_tv:
            return m_tv.group(1).rstrip(".html")

        # Pattern: ?vid=... or id=...
        m_param = re.search(r'[?&](?:vid|id)=([a-zA-Z0-9+=]+)', clean)
        if m_param:
            return m_param.group(1)

        return None

    CAT_TYPE_MAP = {
        "drama": 13,        # 国产剧 (Chinese TV Dramas, 4,500+ items)
        "movie": 6,         # 动作/喜剧/电影 (Movies, 5,000+ items)
        "anime": 29,        # 国产动漫 (Chinese Anime/Donghua, 2,000+ items)
        "variety": 25,      # 大陆综艺 (Variety Shows, 2,900+ items)
        "short_drama": 46,  # 短剧 (Mini-Series / Short Dramas, 23,000+ items)
        "miniseries": 46,   # 短剧 (Mini-Series / Short Dramas, 23,000+ items)
        "all": 13
    }

    def get_featured(self) -> List[Dict[str, Any]]:
        """Fetch featured popular dramas for Youku"""
        return list(self.POPULAR_DRAMAS)

    def get_genres(self) -> List[Dict[str, str]]:
        return self.GENRES

    def get_category_dramas(self, cat_id: str = "drama", page: int = 1, page_size: int = 24) -> Dict[str, Any]:
        """Fetch live, dynamic category catalog for Youku with full pagination"""
        tid = self.CAT_TYPE_MAP.get(cat_id, 13)
        items = []
        total = 0
        pages = 1

        # Pin curated masterworks on Page 1 of drama / all
        if page == 1 and cat_id in ("drama", "all"):
            items.extend(self.POPULAR_DRAMAS)

        # Query live mirror aggregator for rich catalog
        try:
            url = f"https://cj.lziapi.com/api.php/provide/vod/?ac=detail&t={tid}&pg={page}"
            resp = self.session.get(url, timeout=6).json()
            total = int(resp.get("total", 0))
            pages = int(resp.get("pagecount", 1))
            vod_list = resp.get("list", [])
            seen_titles = {d["title"].lower() for d in items}

            for v in vod_list:
                name = v.get("vod_name", "").strip()
                if not name or name.lower() in seen_titles:
                    continue
                seen_titles.add(name.lower())
                ep_cnt = len([e for e in v.get("vod_play_url", "").split("#") if "$" in e]) or 1
                items.append({
                    "series_id": f"youku_vod_{v.get('vod_id')}",
                    "book_id": str(v.get("vod_id")),
                    "title": name,
                    "cover": v.get("vod_pic") or "https://ykimg.alicdn.com/develop/image/2023-04-06/3ff84db9622d1aeae015c9ffc6e7fe9c.jpg",
                    "badge": f"Youku • {v.get('vod_remarks', 'HD')}",
                    "episode_cnt": ep_cnt,
                    "intro": v.get("vod_content", "") or v.get("vod_blurb", "") or f"Youku Chinese drama: {name}",
                    "tags": ["Youku", v.get("type_name", "Drama")],
                    "platform": "youku"
                })
        except Exception as e:
            print(f"[Youku] category fetch error: {e}")
            if not items:
                items = [d for d in self.POPULAR_DRAMAS if cat_id == "all" or d.get("category") == cat_id]

        return {
            "category": cat_id,
            "items": items,
            "page": page,
            "pages": max(pages, 1),
            "total": total or len(items),
            "has_more": page < pages
        }

    def search_dramas(self, query: str) -> List[Dict[str, Any]]:
        """Search Youku catalog and mirror indexes for matching dramas"""
        clean_q = query.strip()
        if not clean_q:
            return []

        results: List[Dict[str, Any]] = []
        seen_titles = set()

        # Check local popular catalog first
        for d in self.POPULAR_DRAMAS:
            if clean_q.lower() in d["title"].lower() or clean_q in d.get("intro", ""):
                results.append(d)
                seen_titles.add(d["title"])

        # Query mirror VOD APIs
        for api in self.MIRROR_APIS:
            try:
                url = api + quote(clean_q)
                resp = self.session.get(url, timeout=6).json()
                for item in resp.get("list", []):
                    title = item.get("vod_name", "").strip()
                    if not title or title in seen_titles:
                        continue
                    seen_titles.add(title)

                    cover = item.get("vod_pic", "")
                    vod_play_url = item.get("vod_play_url", "")
                    ep_entries = [e for e in vod_play_url.split("#") if "$" in e]
                    ep_cnt = len(ep_entries) or 1

                    results.append({
                        "series_id": f"youku_{item.get('vod_id', hash(title))}",
                        "title": title,
                        "cover": cover or "https://ykimg.alicdn.com/develop/image/2023-04-06/3ff84db9622d1aeae015c9ffc6e7fe9c.jpg",
                        "badge": f"Youku • {ep_cnt} ភាគពេញ",
                        "episode_cnt": ep_cnt,
                        "intro": item.get("vod_content", "") or item.get("vod_blurb", ""),
                        "tags": ["Youku", item.get("type_name", "Drama")],
                        "platform": "youku"
                    })
                    if len(results) >= 20:
                        break
            except Exception:
                continue

            if results:
                break

        return results

    @staticmethod
    def _parse_best_mirror_entries(play_str: str) -> List[Dict[str, Any]]:
        """Split vod_play_url by $$$ source groups first and parse the cleanest HLS/MP4 group."""
        if not play_str:
            return []
        best_eps: List[Dict[str, Any]] = []
        best_score = -1
        for group in play_str.split("$$$"):
            entries = [e for e in group.split("#") if "$" in e]
            if not entries:
                continue
            parsed: List[Dict[str, Any]] = []
            seen_nums = set()
            direct_stream_cnt = 0
            for idx, entry in enumerate(entries, 1):
                ep_name, stream_link = entry.split("$", 1)
                stream_link = stream_link.strip()
                if ".m3u8" in stream_link or ".mp4" in stream_link:
                    direct_stream_cnt += 1
                m_idx = re.search(r'(\d+)', ep_name)
                num = int(m_idx.group(1)) if m_idx else idx
                while num in seen_nums:
                    num += 1
                seen_nums.add(num)
                parsed.append({
                    "index": num,
                    "id": stream_link,
                    "chapter_id": stream_link,
                    "title": f"Episode {num:02d} ({ep_name.strip()})",
                    "is_locked": False,
                    "unlocked": True,
                    "video_url": stream_link,
                    "badge": "Youku FHD"
                })
            score = direct_stream_cnt * 1000 + len(parsed)
            if score > best_score:
                best_score = score
                best_eps = parsed
        best_eps.sort(key=lambda e: e["index"])
        return best_eps

    def get_series_detail(self, url_or_id: str) -> Dict[str, Any]:
        """Fetch full series metadata and complete episode list for Youku"""
        clean_input = url_or_id.strip()
        vid = self.extract_id(clean_input) or clean_input

        title = "Youku Drama"
        cover = ""
        intro = ""
        total_episodes = 0
        episodes: List[Dict[str, Any]] = []

        # 0. Direct VOD ID lookup from live mirror catalog (e.g. youku_vod_158817)
        m_vod = re.search(r'youku_vod_(\d+)', clean_input)
        direct_vod_id = m_vod.group(1) if m_vod else (clean_input if clean_input.isdigit() and len(clean_input) >= 4 else None)
        if direct_vod_id:
            try:
                v_res = self.session.get(f"https://cj.lziapi.com/api.php/provide/vod/?ac=detail&ids={direct_vod_id}", timeout=6).json()
                v_items = v_res.get("list", [])
                if v_items:
                    v_item = v_items[0]
                    title = v_item.get("vod_name") or title
                    cover = v_item.get("vod_pic") or cover
                    intro = v_item.get("vod_content") or v_item.get("vod_blurb") or intro
                    parsed_eps = self._parse_best_mirror_entries(v_item.get("vod_play_url", ""))
                    if parsed_eps:
                        episodes = parsed_eps
            except Exception as e:
                print(f"[Youku] direct vod lookup error: {e}")

        # 1. Match from predefined catalog
        catalog_match = next((d for d in self.POPULAR_DRAMAS if d["series_id"] == vid or clean_input in d["series_id"] or d["title"] in clean_input), None)
        if catalog_match:
            title = catalog_match["title"]
            cover = catalog_match["cover"]
            intro = catalog_match.get("intro", "")
            total_episodes = catalog_match["episode_cnt"]

        # 2. If not matched, try web page title extraction
        if not catalog_match and clean_input.startswith("http"):
            try:
                resp = self.session.get(clean_input, timeout=10)
                if resp.status_code == 200:
                    m_title = re.search(r'<title>(.*?)</title>', resp.text)
                    if m_title:
                        raw_title = m_title.group(1)
                        # Clean title e.g. "长月烬明-电视剧-高清完整正版视频在线观看-优酷"
                        title = re.split(r'[-_—|]', raw_title)[0].strip() or title
            except Exception:
                pass

        # 3. Query mirror database for complete episode list and direct streams
        search_terms = []
        zh_title = "".join(re.findall(r'[\u4e00-\u9fff]+', title))
        if zh_title:
            search_terms.append(zh_title)
        clean_en = re.sub(r'[:_\-\(\)\[\]]', ' ', title).strip()
        if clean_en:
            search_terms.append(clean_en)

        if not episodes:
            for term in search_terms:
                for api in self.MIRROR_APIS:
                    try:
                        url = api + quote(term)
                        resp = self.session.get(url, timeout=6).json()
                        for item in resp.get("list", []):
                            vod_play_url = item.get("vod_play_url", "")
                            if not vod_play_url:
                                continue

                            cover = cover or item.get("vod_pic", "")
                            intro = intro or item.get("vod_content", "") or item.get("vod_blurb", "")

                            parsed_eps = self._parse_best_mirror_entries(vod_play_url)
                            if parsed_eps:
                                episodes = parsed_eps
                                break
                        if episodes:
                            break
                    except Exception:
                        continue
                if episodes:
                    break

        # 4. Try Youku official show API (no login needed for metadata)
        if not episodes and vid and vid.startswith("X"):
            try:
                api_url = f"https://openapi.youku.com/v2/shows/playlist.json?client_id=53e6cc67237fc59a&show_id={vid}&count=100"
                resp = self.session.get(api_url, timeout=10)
                if resp.status_code == 200:
                    data = resp.json()
                    videos = data.get("videos", {}).get("video", [])
                    if videos:
                        episodes = []
                        for idx, v in enumerate(videos, 1):
                            stream_url = v.get("link") or f"https://v.youku.com/v_show/id_{v.get('videoid', vid)}.html"
                            episodes.append({
                                "index": idx,
                                "id": stream_url,
                                "chapter_id": stream_url,
                                "title": v.get("title") or f"Episode {idx:02d}",
                                "is_locked": False,
                                "unlocked": True,
                                "video_url": stream_url,
                                "badge": "Youku HD"
                            })
            except Exception as exc:
                print(f"[Youku] official show API error: {exc}")

        # 5. Fallback synthetic episodes if all sources empty
        if not episodes:
            ep_count = total_episodes if total_episodes > 0 else 24
            for i in range(1, ep_count + 1):
                episodes.append({
                    "index": i,
                    "id": f"{vid}_ep_{i}",
                    "chapter_id": f"{vid}_ep_{i}",
                    "title": f"Episode {i:02d}",
                    "is_locked": False,
                    "unlocked": True,
                    "video_url": f"https://v.youku.com/v_show/id_{vid}.html?ep={i}",
                    "badge": "Youku VIP"
                })

        return {
            "platform": "youku",
            "series_id": clean_input,
            "book_id": vid,
            "title": title,
            "cover": cover or "https://ykimg.alicdn.com/develop/image/2023-04-06/3ff84db9622d1aeae015c9ffc6e7fe9c.jpg",
            "badge": f"Youku • {len(episodes)} ភាគពេញ",
            "episode_count": len(episodes),
            "unlocked_count": len(episodes),
            "intro": intro or f"Youku Full VIP drama series: {title}",
            "tags": ["Youku", "VIP", "HD"],
            "episodes": episodes
        }

    def resolve_mirror_stream(self, series_title: str, ep_index: int, ep_title: str = "") -> Optional[str]:
        """Search mirror aggregators for exact episode HLS stream"""
        if not series_title:
            return None

        candidates = []
        zh = "".join(re.findall(r'[\u4e00-\u9fff]+', series_title))
        if zh:
            candidates.append(zh)
        clean = re.sub(r'[:_\-\(\)\[\]]', ' ', series_title).strip()
        if clean:
            candidates.append(clean)

        for term in candidates:
            for api in self.MIRROR_APIS:
                try:
                    url = api + quote(term)
                    resp = self.session.get(url, timeout=5).json()
                    for item in resp.get("list", []):
                        play_url_str = item.get("vod_play_url", "")
                        for source_group in play_url_str.split("$$$"):
                            for ep_entry in source_group.split("#"):
                                if not ep_entry or "$" not in ep_entry:
                                    continue
                                ep_name, ep_url = ep_entry.split("$", 1)
                                ep_url = ep_url.split("$$$")[0].strip()
                                m_num = re.search(r'(\d+)', ep_name)
                                if m_num and int(m_num.group(1)) == ep_index:
                                    if ep_url.startswith("http") and (".m3u8" in ep_url or ".mp4" in ep_url):
                                        return ep_url
                except Exception:
                    continue

        return None

    def resolve_stream(self, target_url: str) -> Optional[str]:
        """Resolve Youku video page via multi-resolver parsers"""
        if not target_url:
            return None

        # If it's already a direct video stream
        if ".m3u8" in target_url or ".mp4" in target_url:
            return target_url

        for res in self.RESOLVERS:
            try:
                full_url = res + quote(target_url, safe="")
                r = self.session.get(full_url, timeout=5)
                m_m3u8 = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', r.text)
                if m_m3u8:
                    return m_m3u8.group(1).replace("\\/", "/")
                m_mp4 = re.search(r'(https?://[^\s"\'<>]+\.mp4[^\s"\'<>]*)', r.text)
                if m_mp4:
                    return m_mp4.group(1).replace("\\/", "/")
            except Exception:
                continue

        return target_url

    def get_episode_stream(
        self,
        series_id: str,
        ep_index: int = 1,
        video_url: str = "",
        series_title: str = ""
    ) -> Optional[str]:
        """Resolves Youku episode stream"""
        # 1. Direct stream url
        if video_url and (".m3u8" in video_url or ".mp4" in video_url):
            if "$$$" in video_url:
                m_clean = re.search(r'(https?://[^\s$"\'<>]+\.(?:m3u8|mp4)[^\s$"\'<>]*)', video_url)
                if m_clean:
                    return m_clean.group(1)
            return video_url

        # Auto-discover title from series_id if series_title is missing
        if not series_title:
            try:
                det = self.get_series_detail(series_id or video_url)
                if det:
                    series_title = det.get("title", "")
                    for ep in det.get("episodes", []):
                        if ep.get("index") == ep_index and ep.get("video_url") and (".m3u8" in ep["video_url"] or ".mp4" in ep["video_url"]):
                            return ep["video_url"]
            except Exception:
                pass

        # 2. Mirror stream
        if series_title:
            mirror = self.resolve_mirror_stream(series_title, ep_index)
            if mirror:
                return mirror

        # 3. Resolve via web parsers
        lookup_url = video_url or series_id
        if lookup_url and lookup_url.startswith("http"):
            resolved = self.resolve_stream(lookup_url)
            if resolved and resolved != lookup_url:
                return resolved

        return None

    def download_episode(
        self,
        episode: Dict[str, Any],
        output_path: str,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> bool:
        """Download Youku episode using FFmpeg stream capture with live progress"""
        ep_url = episode.get("video_url") or episode.get("id") or ""
        series_title = episode.get("series_title") or ""
        ep_index = episode.get("index") or 1

        stream_url = ep_url if (".m3u8" in ep_url or ".mp4" in ep_url) else None
        if not stream_url:
            stream_url = self.get_episode_stream(
                series_id=episode.get("series_id", ""),
                ep_index=ep_index,
                video_url=ep_url,
                series_title=series_title
            )

        if not stream_url:
            print(f"[YoukuClient] Could not resolve stream for EP{ep_index} ({series_title})")
            return False

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        if progress_callback:
            progress_callback({"status": "downloading", "percent": 5.0, "speed": 1048576.0})

        ffmpeg_bin = get_ffmpeg_path()
        cmd = [
            ffmpeg_bin,
            "-y",
            "-headers", f"Referer: https://www.youku.com/\r\nUser-Agent: {self.HEADERS['User-Agent']}\r\n",
            "-i", stream_url,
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
                    speed = max(0, fsize - last_size)
                    last_size = fsize
                    pct = min(98.0, pct + 2.5)
                    if progress_callback:
                        progress_callback({
                            "status": "downloading",
                            "percent": pct,
                            "speed": float(speed),
                            "downloaded": fsize
                        })

            if proc.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 10000:
                if progress_callback:
                    progress_callback({
                        "status": "completed",
                        "percent": 100.0,
                        "speed": 0.0,
                        "downloaded": os.path.getsize(output_path)
                    })
                return True

            return False
        except Exception as exc:
            print(f"[YoukuClient] download error: {exc}")
            return False

