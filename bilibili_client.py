"""
Bilibili (哔哩哔哩 / Bstation) Client & Scraper Engine
Platform: https://www.bilibili.com / https://www.bilibili.tv
Features:
- Bilibili BVID, AVID, Bangumi Season ID (ss), Episode ID (ep) parsing
- Automatic WBI signing algorithm (nav img_key & sub_key mixin hashing)
- Full anime, donghua, and video metadata extraction
- Multi-part and multi-episode resolution
- Direct high-speed MP4 streams & VIP mirror HLS fallback resolution
- Turbo batch downloading with live progress and speed tracking
"""

import os
import re
import sys
import json
import time
import math
import hashlib
import urllib.parse
import subprocess
from typing import Optional, Dict, Any, List, Tuple, Callable
from urllib.parse import quote, unquote, urlparse
import requests


def get_ffmpeg_path() -> str:
    local_ffmpeg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg.exe")
    if os.path.exists(local_ffmpeg):
        return local_ffmpeg
    return "ffmpeg"


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/*?:"<>|]', "", name)
    cleaned = cleaned.strip().replace("\n", " ").replace("\r", " ")
    return cleaned or "bilibili_video"


MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
    33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
    61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11,
    36, 20, 34, 44, 52
]


def get_mixin_key(orig: str) -> str:
    return ''.join([orig[i] for i in MIXIN_KEY_ENC_TAB if i < len(orig)])[:32]


class BilibiliClient:
    BASE_URL = "https://www.bilibili.com"
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Referer": "https://www.bilibili.com/",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    }

    GENRES = [
        {"id": "anime", "name": "រឿងគំនូរជីវចលជប៉ុន (Japanese Anime)"},
        {"id": "donghua", "name": "រឿងគំនូរជីវចលចិន (Chinese Donghua)"},
        {"id": "movie", "name": "ភាពយន្ត Anime (Anime Movies)"},
        {"id": "drama", "name": "រឿងភាគទូរទស្សន៍ (TV Dramas)"},
        {"id": "doc", "name": "ភាពយន្តឯកសារ (Documentaries)"}
    ]

    POPULAR_ANIME = [
        {
            "series_id": "bili_ss28002",
            "season_id": "28002",
            "title": "鬼灭之刃 (Demon Slayer: Kimetsu no Yaiba)",
            "cover": "https://i0.hdslb.com/bfs/bangumi/image/d367468adbb486eec08ba99496f8a424260f8df9.png",
            "badge": "Bilibili • 26 ភាគពេញ",
            "episode_cnt": 26,
            "category": "anime",
            "platform": "bilibili",
            "intro": "កំពូលគំនូរជីវចលជប៉ុនដ៏ល្បីល្បាញលំដាប់ពិភពលោក Demon Slayer"
        },
        {
            "series_id": "bili_ss34213",
            "season_id": "34213",
            "title": "咒术回战 (Jujutsu Kaisen)",
            "cover": "https://i0.hdslb.com/bfs/bangumi/image/b801a6b0c268fc3e1074a3f44391ea2e9fcecf7f.png",
            "badge": "Bilibili • 24 ភាគពេញ",
            "episode_cnt": 24,
            "category": "anime",
            "platform": "bilibili",
            "intro": "សិស្សសាលា Yuji Itadori ចូលរួមពិភពមន្តអាគមបណ្តេញវិញ្ញាណអាក្រក់ Jujutsu"
        },
        {
            "series_id": "bili_ss40011",
            "season_id": "40011",
            "title": "间谍过家家 (SPY x FAMILY)",
            "cover": "https://i0.hdslb.com/bfs/bangumi/image/14846465d3ec62b6045958742ca7b526d11b223d.png",
            "badge": "Bilibili • 25 ភាគពេញ",
            "episode_cnt": 25,
            "category": "anime",
            "platform": "bilibili",
            "intro": "គ្រួសារចារកម្មដ៏កំប្លុកកំប្លែង និងគួរឱ្យស្រឡាញ់បំផុត"
        },
        {
            "series_id": "bili_ss33378",
            "season_id": "33378",
            "title": "一念永恒 (A Will Eternal)",
            "cover": "https://i0.hdslb.com/bfs/bangumi/image/e7732d8479e95febe53daea1a30a2eb7da1960d7.png",
            "badge": "Bilibili • 100+ ភាគ",
            "episode_cnt": 108,
            "category": "donghua",
            "platform": "bilibili",
            "intro": "រឿងគំនូរជីវចលចិនបែបកំប្លុកកំប្លែង និងហាត់ក្បាច់គុនអមតៈ Bai Xiaochun"
        },
        {
            "series_id": "bili_ss38234",
            "season_id": "38234",
            "title": "时光代理人 (Link Click)",
            "cover": "https://i0.hdslb.com/bfs/bangumi/image/eb2d8157778b871239c4bf0662d5ee5e08cba9bc.png",
            "badge": "Bilibili • 24 ភាគពេញ",
            "episode_cnt": 24,
            "category": "donghua",
            "platform": "bilibili",
            "intro": "រឿងធ្វើដំណើរឆ្លងកាត់ពេលវេលាតាមរយៈរូបថតដ៏រំភើបអស្ចារ្យ"
        },
        {
            "series_id": "bili_ss46294",
            "season_id": "46294",
            "title": "葬送的芙莉莲 (Frieren: Beyond Journey's End)",
            "cover": "https://i0.hdslb.com/bfs/bangumi/image/3b12365cf79a49f8eb73fe342614b8a2e584f2c5.png",
            "badge": "Bilibili • 28 ភាគពេញ",
            "episode_cnt": 28,
            "category": "anime",
            "platform": "bilibili",
            "intro": "រឿងដំណើរផ្សងព្រេងរបស់ទេពអប្សរ Mage Frieren ក្រោយកម្ចាត់ស្តេចបិសាច"
        },
        {
            "series_id": "bili_ss12548",
            "season_id": "12548",
            "title": "让子弹飞 (Let the Bullets Fly)",
            "cover": "https://i0.hdslb.com/bfs/bangumi/image/917a2ae4e12e8c2537f94bb4037593c2005a7604.png",
            "badge": "Bilibili • ភាពយន្តពេញ",
            "episode_cnt": 1,
            "category": "drama",
            "platform": "bilibili",
            "intro": "កំពូលភាពយន្តចិនបែបកំប្លែង និងប្រយុទ្ធដ៏ល្បីល្បាញបំផុត"
        }
    ]

    RESOLVERS = [
        "https://jx.m3u8.tv/jiexi/?url=",
        "https://www.ckplayer.vip/jiexi/?url=",
        "https://jx.xmflv.com/?url=",
        "https://jx.playerjy.com/?url=",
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
        self._wbi_img_key: str = ""
        self._wbi_sub_key: str = ""
        self._last_wbi_refresh: float = 0.0

    def _ensure_wbi_keys(self):
        """Fetch and cache WBI signing keys from Bilibili nav API"""
        now = time.time()
        if self._wbi_img_key and self._wbi_sub_key and (now - self._last_wbi_refresh < 3600):
            return

        try:
            # First ensure cookies
            self.session.get("https://www.bilibili.com/", timeout=8)
            nav = self.session.get("https://api.bilibili.com/x/web-interface/nav", timeout=8).json()
            wbi_img = nav.get("data", {}).get("wbi_img", {})
            img_url = wbi_img.get("img_url", "")
            sub_url = wbi_img.get("sub_url", "")
            if img_url and sub_url:
                self._wbi_img_key = img_url.rsplit("/", 1)[-1].split(".")[0]
                self._wbi_sub_key = sub_url.rsplit("/", 1)[-1].split(".")[0]
                self._last_wbi_refresh = now
        except Exception as e:
            # Fallback static keys if offline or network glitch
            if not self._wbi_img_key:
                self._wbi_img_key = "7cd084941338484aae1ad9425b84077c"
                self._wbi_sub_key = "4932caff0ff746eab6f01bf08b70ac45"

    def enc_wbi(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Sign request query parameters with Bilibili WBI mixin key"""
        self._ensure_wbi_keys()
        mixin_key = get_mixin_key(self._wbi_img_key + self._wbi_sub_key)
        params_copy = dict(params)
        params_copy["wts"] = round(time.time())
        params_sorted = dict(sorted(params_copy.items()))
        clean_params = {
            k: "".join(filter(lambda c: c not in "!'()*", str(v)))
            for k, v in params_sorted.items()
        }
        query = urllib.parse.urlencode(clean_params)
        w_rid = hashlib.md5((query + mixin_key).encode()).hexdigest()
        clean_params["w_rid"] = w_rid
        return clean_params

    @staticmethod
    def is_bilibili(url_or_id: str) -> bool:
        if not url_or_id or not isinstance(url_or_id, str):
            return False
        u = url_or_id.strip().lower()
        if "bilibili.com" in u or "bilibili.tv" in u or "bili.im" in u:
            return True
        # BVID pattern
        if re.match(r'^BV[0-9a-zA-Z]{10}$', url_or_id.strip()):
            return True
        # AVID pattern
        if re.match(r'^av\d+$', u):
            return True
        # Bangumi ss or ep pattern
        if re.match(r'^(?:ss|ep)\d+$', u):
            return True
        return False

    @staticmethod
    def extract_id(url_or_id: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Extract identifier type and value.
        Returns: (type, id_value) where type is 'bvid', 'season', 'ep', or 'avid'
        """
        clean = url_or_id.strip()

        # Direct BVID
        if re.match(r'^BV[0-9a-zA-Z]{10}$', clean):
            return "bvid", clean

        # Direct Season ID (ss123 or bili_ss123)
        m_ss_direct = re.search(r'(?:bili_)?ss(\d+)', clean, re.I)
        if m_ss_direct:
            return "season", m_ss_direct.group(1)

        # Direct Episode ID
        if re.match(r'^ep(\d+)$', clean, re.I):
            return "ep", re.match(r'^ep(\d+)$', clean, re.I).group(1)

        # Pure numeric season ID
        if re.match(r'^(?:bili_)?(\d+)$', clean):
            return "season", re.match(r'^(?:bili_)?(\d+)$', clean).group(1)

        # Bangumi URL: /bangumi/play/ss{season_id} or ep{ep_id}
        m_ss = re.search(r'/bangumi/play/ss(\d+)', clean)
        if m_ss:
            return "season", m_ss.group(1)

        m_ep = re.search(r'/bangumi/play/ep(\d+)', clean)
        if m_ep:
            return "ep", m_ep.group(1)

        # Video URL: /video/(BV[0-9a-zA-Z]{10})
        m_bv = re.search(r'/(BV[0-9a-zA-Z]{10})', clean)
        if m_bv:
            return "bvid", m_bv.group(1)

        # Video URL: /video/av(\d+)
        m_av = re.search(r'/video/av(\d+)', clean, re.I)
        if m_av:
            return "avid", m_av.group(1)

        # Bilibili TV: /play/(\d+)(?:/(\d+))?
        m_tv = re.search(r'bilibili\.tv/(?:[a-z]{2}/)?(?:play|media)/(\d+)(?:/(\d+))?', clean)
        if m_tv:
            sid = m_tv.group(1)
            epid = m_tv.group(2)
            if epid:
                return "bilitv_ep", epid
            return "bilitv_season", sid

        # Bilibili TV Video: /video/(\d+)
        m_tv_vid = re.search(r'bilibili\.tv/(?:[a-z]{2}/)?video/(\d+)', clean)
        if m_tv_vid:
            return "bilitv_vid", m_tv_vid.group(1)

        # Search parameter ?bvid=...
        m_p = re.search(r'[?&]bvid=([a-zA-Z0-9]+)', clean)
        if m_p:
            return "bvid", m_p.group(1)

        # Search parameter ?season_id=...
        m_ps = re.search(r'[?&]season_id=(\d+)', clean)
        if m_ps:
            return "season", m_ps.group(1)

        return None, None

    def get_genres(self) -> List[Dict[str, str]]:
        return self.GENRES

    def get_global_timeline(self) -> List[Dict[str, Any]]:
        """Fetch current broadcasting/featured anime timeline from Bilibili Global (Bstation / bilibili.tv)"""
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.bilibili.tv/en"
        }
        results = []
        try:
            r = self.session.get("https://api.bilibili.tv/intl/gateway/web/v2/ogv/timeline", headers=headers, timeout=8)
            if r.status_code == 200:
                data = r.json().get("data", {})
                seen_sids = set()
                for item in data.get("items", []):
                    for c in item.get("cards") or []:
                        sid = c.get("season_id")
                        t = c.get("title")
                        if sid and t and sid not in seen_sids:
                            seen_sids.add(sid)
                            results.append({
                                "series_id": f"https://www.bilibili.tv/en/play/{sid}",
                                "season_id": str(sid),
                                "book_id": str(sid),
                                "title": t,
                                "cover": c.get("cover") or "",
                                "badge": "Bstation • Full HD",
                                "episode_cnt": 0,
                                "intro": c.get("sub_title") or f"Bstation Anime: {t}",
                                "tags": ["Bilibili", "Bstation", "Anime"],
                                "platform": "bilibili"
                            })
        except Exception as e:
            print(f"[Bilibili] timeline error: {e}")

        return results

    RANKING_TYPES = {
        "anime": 1,      # 番剧 (Japanese Anime, 99 titles)
        "donghua": 4,    # 国创 (Chinese Anime / Donghua, 46 titles)
        "movie": 2,      # 电影 (Anime Movies, 48 titles)
        "drama": 5,      # 电视剧 (TV Dramas, 50 titles)
        "doc": 3,        # 纪录片 (Documentaries, 50 titles)
    }

    _ranking_cache: Dict[int, Tuple[float, List[Dict[str, Any]]]] = {}

    def get_bilibili_ranking(self, season_type: int) -> List[Dict[str, Any]]:
        """Fetch official Bilibili Bangumi ranking (99 top titles per type)"""
        now = time.time()
        if season_type in self._ranking_cache:
            ts, items = self._ranking_cache[season_type]
            if now - ts < 1800:
                return items

        results = []
        try:
            r = self.session.get(f"https://api.bilibili.com/pgc/web/rank/list?season_type={season_type}&day=3", timeout=6).json()
            items = r.get("result", {}).get("list", [])
            for rk, a in enumerate(items, 1):
                sid = a.get("season_id")
                t = a.get("title")
                if not sid or not t:
                    continue
                cov = a.get("cover") or ""
                desc = a.get("desc") or a.get("badge") or ""
                pts = a.get("pts")
                badge_txt = f"Bilibili • #{rk} Top" if rk <= 10 else f"Bilibili • {pts} វាយតម្លៃ" if pts else "Bilibili Full HD"
                results.append({
                    "series_id": f"https://www.bilibili.com/bangumi/play/ss{sid}",
                    "season_id": str(sid),
                    "book_id": str(sid),
                    "title": t,
                    "cover": cov,
                    "badge": badge_txt,
                    "episode_cnt": 0,
                    "intro": desc or f"Bilibili Top #{rk}: {t}",
                    "tags": ["Bilibili", "Anime"],
                    "platform": "bilibili"
                })
            self._ranking_cache[season_type] = (now, results)
        except Exception as e:
            print(f"[Bilibili] ranking fetch error: {e}")

        return results

    def get_category_dramas(self, cat_id: str = "anime", page: int = 1, page_size: int = 24) -> Dict[str, Any]:
        """Fetch live, dynamic category catalog for Bilibili with full pagination (5,000+ titles)"""
        st = self.RANKING_TYPES.get(cat_id, 1)
        items = []
        total = 0
        pages = 1

        # Pin curated masterworks on Page 1 if anime
        if page == 1 and cat_id in ("anime", "all"):
            items.extend(self.POPULAR_ANIME)

        try:
            url = f"https://api.bilibili.com/pgc/season/index/result?order=3&page={page}&season_type={st}&pagesize={page_size}&type=1"
            resp = self.session.get(url, timeout=6).json()
            data = resp.get("data", {})
            total = int(data.get("total", 0))
            blist = data.get("list", [])
            pages = max(1, math.ceil(total / page_size)) if total else 1
            seen_sids = {str(d.get("season_id") or d.get("book_id")) for d in items}

            for a in blist:
                sid = str(a.get("season_id") or "")
                t = a.get("title")
                if not sid or not t or sid in seen_sids:
                    continue
                seen_sids.add(sid)
                score = a.get("score")
                idx_show = a.get("index_show", "")
                m_ep_num = re.search(r'(\d+)', idx_show or "")
                parsed_ep_cnt = int(m_ep_num.group(1)) if m_ep_num else 0
                badge_txt = f"Bilibili • {score}★ {idx_show}".strip() if score else f"Bilibili • {idx_show}" if idx_show else "Bilibili Full HD"
                cov = a.get("cover") or ""
                if cov.startswith("http:"):
                    cov = "https:" + cov[5:]

                items.append({
                    "series_id": f"https://www.bilibili.com/bangumi/play/ss{sid}",
                    "season_id": sid,
                    "book_id": sid,
                    "title": t,
                    "cover": cov,
                    "badge": badge_txt,
                    "episode_cnt": parsed_ep_cnt,
                    "intro": a.get("subTitle") or a.get("order") or f"Bilibili Anime: {t}",
                    "tags": ["Bilibili", "Anime"],
                    "platform": "bilibili"
                })
        except Exception as e:
            print(f"[Bilibili] index fetch error: {e}")
            if not items:
                items = list(self.POPULAR_ANIME)
                total = len(items)

        return {
            "category": cat_id,
            "items": items,
            "page": page,
            "pages": pages,
            "total": total or len(items),
            "has_more": page < pages
        }


    def search_dramas(self, query: str) -> List[Dict[str, Any]]:
        """Search Bilibili anime and video catalog using WBI signing & mirror database"""
        clean_q = query.strip()
        if not clean_q:
            return []

        results: List[Dict[str, Any]] = []
        seen_titles = set()

        # Check local popular anime first
        for d in self.POPULAR_ANIME:
            if clean_q.lower() in d["title"].lower() or clean_q in d.get("intro", ""):
                results.append(d)
                seen_titles.add(d["title"])

        # 1. Query Bilibili PGC Bangumi search via WBI
        try:
            params = self.enc_wbi({"search_type": "media_bangumi", "keyword": clean_q})
            r = self.session.get("https://api.bilibili.com/x/web-interface/wbi/search/type", params=params, timeout=8)
            if r.status_code == 200:
                data = r.json()
                if data.get("code") == 0:
                    for it in data.get("data", {}).get("result", []):
                        raw_title = it.get("title", "")
                        clean_t = re.sub(r'<[^>]+>', '', raw_title).strip()
                        if not clean_t or clean_t in seen_titles:
                            continue
                        seen_titles.add(clean_t)

                        sid = it.get("season_id")
                        cover = it.get("cover", "")
                        ep_size = it.get("ep_size") or 12
                        desc = it.get("desc", "") or it.get("pub_real_time", "")

                        results.append({
                            "series_id": f"bili_ss{sid}",
                            "season_id": str(sid),
                            "title": clean_t,
                            "cover": cover or "https://i0.hdslb.com/bfs/bangumi/image/d367468adbb486eec08ba99496f8a424260f8df9.png",
                            "badge": f"Bilibili • {ep_size} ភាគ",
                            "episode_cnt": ep_size,
                            "intro": desc,
                            "tags": ["Bilibili", "Anime"],
                            "platform": "bilibili"
                        })
        except Exception:
            pass

        # 2. Query mirror VOD APIs for high quality anime & donghua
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
                        "series_id": f"bilibili_{item.get('vod_id', hash(title))}",
                        "title": title,
                        "cover": cover,
                        "badge": f"Bilibili • {ep_cnt} ភាគពេញ",
                        "episode_cnt": ep_cnt,
                        "intro": item.get("vod_content", "") or item.get("vod_blurb", ""),
                        "tags": ["Bilibili", item.get("type_name", "Anime")],
                        "platform": "bilibili"
                    })
                    if len(results) >= 20:
                        break
            except Exception:
                continue

            if results:
                break

        return results

    def get_series_detail(self, url_or_id: str) -> Dict[str, Any]:
        """Fetch full series metadata and complete episode list for Bilibili video or bangumi"""
        clean_input = url_or_id.strip()
        id_type, id_val = self.extract_id(clean_input)

        title = "Bilibili Video"
        cover = ""
        intro = ""
        episodes: List[Dict[str, Any]] = []

        # 0. Bilibili.tv (Bstation Global)
        if "bilibili.tv" in clean_input or id_type in ("bilitv_season", "bilitv_ep", "bilitv_vid"):
            try:
                target_sid = id_val or "2410921"
                play_url = clean_input if clean_input.startswith("http") else f"https://www.bilibili.tv/en/play/{target_sid}"
                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    "Accept-Language": "en-US,en;q=0.9",
                    "Referer": "https://www.bilibili.tv/en"
                }
                r = self.session.get(play_url, headers=headers, timeout=10)
                if r.status_code == 200:
                    og_title = re.search(r'<meta property="og:title" content="([^"]+)"', r.text)
                    if og_title:
                        title = og_title.group(1).replace(" HD | bilibili", "").replace(" | bilibili", "").strip()
                    og_img = re.search(r'<meta property="og:image" content="([^"]+)"', r.text)
                    if og_img:
                        cover = og_img.group(1).strip()
                    og_desc = re.search(r'<meta property="og:description" content="([^"]+)"', r.text)
                    if og_desc:
                        intro = og_desc.group(1).strip()

                    ep_ids = re.findall(r'/play/\d+/(\d+)', r.text)
                    seen_eps = []
                    for epid in ep_ids:
                        if epid not in seen_eps:
                            seen_eps.append(epid)

                    sid_match = re.search(r'/play/(\d+)', play_url)
                    sid = sid_match.group(1) if sid_match else target_sid

                    for idx, epid in enumerate(seen_eps, 1):
                        episodes.append({
                            "index": idx,
                            "id": f"bilitv_{sid}_{epid}",
                            "chapter_id": str(epid),
                            "title": f"Episode {idx:02d}",
                            "is_locked": False,
                            "unlocked": True,
                            "ep_id": str(epid),
                            "video_url": f"https://www.bilibili.tv/en/play/{sid}/{epid}",
                            "badge": "Bstation HD"
                        })
            except Exception as e:
                print(f"[Bilibili] bilibili.tv detail fetch error: {e}")

        # 1. Bangumi Season or Episode
        elif id_type in ("season", "ep") or "bangumi" in clean_input.lower():
            param_key = "season_id" if id_type == "season" else "ep_id"
            target_val = id_val or "28002"
            try:
                r = self.session.get(f"https://api.bilibili.com/pgc/view/web/season?{param_key}={target_val}", timeout=10)
                if r.status_code == 200:
                    res = r.json().get("result", {})
                    title = res.get("title") or title
                    cover = res.get("cover") or cover
                    intro = res.get("evaluate") or intro
                    ep_list = res.get("episodes", [])
                    if not ep_list:
                        for sec in res.get("section", []):
                            ep_list.extend(sec.get("episodes", []))
                    for idx, ep in enumerate(ep_list, 1):
                        ep_title = ep.get("title") or str(idx)
                        long_title = ep.get("long_title", "")
                        display_title = f"Episode {idx:02d}" + (f" - {long_title}" if long_title else f" ({ep_title})")
                        episodes.append({
                            "index": idx,
                            "id": str(ep.get("id") or idx),
                            "chapter_id": str(ep.get("id") or idx),
                            "title": display_title,
                            "is_locked": False,
                            "unlocked": True,
                            "bvid": ep.get("bvid", ""),
                            "cid": str(ep.get("cid", "")),
                            "ep_id": str(ep.get("id", "")),
                            "video_url": ep.get("share_url", ""),
                            "badge": "Bilibili HD"
                        })
            except Exception as e:
                print(f"[Bilibili] Bangumi fetch error: {e}")

        # 2. Regular BVID / AVID
        elif id_type == "bvid" or clean_input.startswith("BV"):
            bvid = id_val or clean_input
            try:
                params = self.enc_wbi({"bvid": bvid})
                r = self.session.get("https://api.bilibili.com/x/web-interface/wbi/view", params=params, timeout=10)
                if r.status_code == 200 and r.json().get("code") == 0:
                    data = r.json().get("data", {})
                    title = data.get("title") or title
                    cover = data.get("pic") or cover
                    intro = data.get("desc") or intro
                    pages = data.get("pages", [])
                    for idx, p in enumerate(pages, 1):
                        part_name = p.get("part") or f"Part {idx}"
                        episodes.append({
                            "index": idx,
                            "id": f"{bvid}_p{idx}",
                            "chapter_id": f"{bvid}_p{idx}",
                            "title": f"Part {idx:02d}: {part_name}",
                            "is_locked": False,
                            "unlocked": True,
                            "bvid": bvid,
                            "cid": str(p.get("cid", "")),
                            "video_url": f"https://www.bilibili.com/video/{bvid}?p={idx}",
                            "badge": "Bilibili FHD"
                        })
            except Exception as e:
                print(f"[Bilibili] BVID fetch error: {e}")

        # 3. Match from local popular catalog if still missing
        if not episodes:
            cat_match = next((d for d in self.POPULAR_ANIME if d.get("season_id") == id_val or d["title"] in clean_input), None)
            if cat_match:
                title = cat_match["title"]
                cover = cat_match["cover"]
                intro = cat_match.get("intro", "")

        # 4. Search mirror database for complete episode streams if needed
        if not episodes or len(episodes) <= 1:
            search_terms = []
            zh = "".join(re.findall(r'[\u4e00-\u9fff]+', title))
            if zh:
                search_terms.append(zh)
            clean_t = re.sub(r'[:_\-\(\)\[\]]', ' ', title).strip()
            if clean_t:
                search_terms.append(clean_t)

            for term in search_terms:
                for api in self.MIRROR_APIS:
                    try:
                        url = api + quote(term)
                        resp = self.session.get(url, timeout=6).json()
                        for item in resp.get("list", []):
                            vod_play_url = item.get("vod_play_url", "")
                            if not vod_play_url:
                                continue
                            best_mirror_eps = []
                            best_score = -1
                            for group in vod_play_url.split("$$$"):
                                ep_entries = [e for e in group.split("#") if "$" in e]
                                if not ep_entries:
                                    continue
                                grp_eps = []
                                seen_nums = set()
                                direct_cnt = 0
                                for idx, entry in enumerate(ep_entries, 1):
                                    ep_name, stream_link = entry.split("$", 1)
                                    stream_link = stream_link.strip()
                                    if ".m3u8" in stream_link or ".mp4" in stream_link:
                                        direct_cnt += 1
                                    m_idx = re.search(r'(\d+)', ep_name)
                                    num = int(m_idx.group(1)) if m_idx else idx
                                    while num in seen_nums:
                                        num += 1
                                    seen_nums.add(num)
                                    grp_eps.append({
                                        "index": num,
                                        "id": stream_link,
                                        "chapter_id": stream_link,
                                        "title": f"Episode {num:02d} ({ep_name.strip()})",
                                        "is_locked": False,
                                        "unlocked": True,
                                        "video_url": stream_link,
                                        "badge": "Bilibili 1080P"
                                    })
                                sc = direct_cnt * 1000 + len(grp_eps)
                                if sc > best_score:
                                    best_score = sc
                                    best_mirror_eps = grp_eps
                            if best_mirror_eps:
                                best_mirror_eps.sort(key=lambda e: e["index"])
                                cover = cover or item.get("vod_pic", "")
                                intro = intro or item.get("vod_content", "")
                                episodes = best_mirror_eps
                                break
                        if episodes:
                            break
                    except Exception:
                        continue
                if episodes:
                    break

        if not episodes:
            episodes.append({
                "index": 1,
                "id": clean_input,
                "chapter_id": clean_input,
                "title": "Episode 01",
                "is_locked": False,
                "unlocked": True,
                "video_url": clean_input,
                "badge": "Bilibili"
            })

        return {
            "platform": "bilibili",
            "series_id": clean_input,
            "book_id": id_val or clean_input,
            "title": title,
            "cover": cover or "https://i0.hdslb.com/bfs/bangumi/image/d367468adbb486eec08ba99496f8a424260f8df9.png",
            "badge": f"Bilibili • {len(episodes)} ភាគ",
            "episode_count": len(episodes),
            "unlocked_count": len(episodes),
            "intro": intro or f"Bilibili Full HD anime/video: {title}",
            "tags": ["Bilibili", "Anime", "Donghua"],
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
        if "," in series_title:
            candidates.append(series_title.split(",")[0].strip())
        if ":" in series_title:
            candidates.append(series_title.split(":")[0].strip())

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

    def get_episode_stream(
        self,
        bvid: str = "",
        cid: str = "",
        ep_id: str = "",
        ep_index: int = 1,
        video_url: str = "",
        series_title: str = ""
    ) -> Optional[str]:
        """Resolves Bilibili episode stream into direct MP4 or high-speed HLS"""
        # 1. If video_url is already a resolved stream
        if video_url and (".m3u8" in video_url or ".mp4" in video_url):
            if "$$$" in video_url:
                m_clean = re.search(r'(https?://[^\s$"\'<>]+\.(?:m3u8|mp4)[^\s$"\'<>]*)', video_url)
                if m_clean:
                    return m_clean.group(1)
            return video_url

        # Auto-discover metadata and episode info if series_title is missing
        if not series_title and (bvid or ep_id or video_url):
            try:
                lookup = video_url or (f"https://www.bilibili.com/video/{bvid}" if bvid else ep_id)
                det = self.get_drama_detail(lookup)
                if det:
                    series_title = det.get("title", "")
                    for ep in det.get("episodes", []):
                        if ep.get("index") == ep_index:
                            if ep.get("video_url") and (".m3u8" in ep["video_url"] or ".mp4" in ep["video_url"]):
                                return ep["video_url"]
                            if ep.get("bvid") and ep.get("cid"):
                                bvid = ep["bvid"]
                                cid = ep["cid"]
                            break
            except Exception:
                pass

        # 2. Try official Bilibili WBI playurl API
        if bvid and cid:
            try:
                play_params = self.enc_wbi({"bvid": bvid, "cid": str(cid), "qn": "64", "fnval": "0"})
                pr = self.session.get("https://api.bilibili.com/x/player/wbi/playurl", params=play_params, timeout=8).json()
                durls = pr.get("data", {}).get("durl", [])
                if durls and durls[0].get("url"):
                    return durls[0]["url"]
            except Exception:
                pass

        # 3. Search mirror stream for VIP / region restricted Bangumi
        if series_title:
            mirror = self.resolve_mirror_stream(series_title, ep_index)
            if mirror:
                return mirror

        # 4. Fallback resolvers
        target = video_url or (f"https://www.bilibili.com/video/{bvid}" if bvid else "")
        if target:
            for res in self.RESOLVERS:
                try:
                    full_url = res + quote(target, safe="")
                    r = self.session.get(full_url, timeout=5)
                    m = re.search(r'(https?://[^\s"\'<>]+\.(?:m3u8|mp4)[^\s"\'<>]*)', r.text)
                    if m:
                        return m.group(1).replace("\\/", "/")
                except Exception:
                    continue

        return None

    def download_episode(
        self,
        episode: Dict[str, Any],
        output_path: str,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> bool:
        """Download Bilibili episode using direct HTTP chunked stream or FFmpeg"""
        bvid = episode.get("bvid", "")
        cid = episode.get("cid", "")
        ep_id = episode.get("ep_id", "")
        series_title = episode.get("series_title", "")
        ep_index = episode.get("index") or 1
        video_url = episode.get("video_url") or episode.get("id") or ""

        stream_url = self.get_episode_stream(
            bvid=bvid,
            cid=cid,
            ep_id=ep_id,
            ep_index=ep_index,
            video_url=video_url,
            series_title=series_title
        )

        if not stream_url:
            print(f"[BilibiliClient] Could not resolve stream for EP{ep_index} ({series_title})")
            return False

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        # A. If it's a direct MP4 stream from Bilibili (e.g. upos CDN)
        if ".mp4" in stream_url:
            headers = dict(self.HEADERS)
            headers["Referer"] = "https://www.bilibili.com/"
            temp_path = output_path + ".tmp"
            try:
                with self.session.get(stream_url, headers=headers, stream=True, timeout=25) as r:
                    if r.status_code == 200:
                        total_size = int(r.headers.get("content-length", 0))
                        downloaded = 0
                        chunk_size = 512 * 1024
                        start_time = time.time()
                        last_time = start_time
                        last_downloaded = 0

                        with open(temp_path, "wb") as f:
                            for chunk in r.iter_content(chunk_size=chunk_size):
                                if cancel_check and cancel_check():
                                    f.close()
                                    if os.path.exists(temp_path):
                                        os.remove(temp_path)
                                    return False

                                if chunk:
                                    f.write(chunk)
                                    downloaded += len(chunk)
                                    now = time.time()
                                    elapsed = now - last_time
                                    if elapsed >= 0.3 or downloaded == total_size:
                                        speed = (downloaded - last_downloaded) / max(elapsed, 0.001)
                                        pct = (downloaded / total_size * 100.0) if total_size > 0 else 50.0
                                        if progress_callback:
                                            progress_callback({
                                                "status": "downloading",
                                                "percent": min(99.0, pct),
                                                "speed": float(speed),
                                                "downloaded": downloaded,
                                                "total": total_size
                                            })
                                        last_time = now
                                        last_downloaded = downloaded

                        if os.path.exists(output_path):
                            os.remove(output_path)
                        os.rename(temp_path, output_path)

                        if progress_callback:
                            progress_callback({
                                "status": "completed",
                                "percent": 100.0,
                                "speed": 0.0,
                                "downloaded": downloaded,
                                "total": total_size
                            })
                        return True
            except Exception as e:
                print(f"[BilibiliClient] Direct MP4 stream download error: {e}")
                if os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except Exception:
                        pass

        # B. Fallback to FFmpeg (for .m3u8 HLS streams or if direct MP4 failed)
        if progress_callback:
            progress_callback({"status": "downloading", "percent": 5.0, "speed": 1048576.0})

        ffmpeg_bin = get_ffmpeg_path()
        cmd = [
            ffmpeg_bin,
            "-y",
            "-headers", f"Referer: https://www.bilibili.com/\r\nUser-Agent: {self.HEADERS['User-Agent']}\r\n",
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
            print(f"[BilibiliClient] download error: {exc}")
            return False
