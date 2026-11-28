"""
ReelShort Scraper — Episode list extraction and URL parsing
============================================================
Scrapes ReelShort pages for episode lists via getBookInfo API.
"""

import re
import json
import logging
import requests
from typing import Optional, List, Dict, Tuple
from urllib.parse import urlparse
from .api_bypass import extract_base_url, extract_book_id

_log = logging.getLogger("dramabox.bypass")

class ReelShortScraper:
    """Scrapes ReelShort pages for episode lists via getBookInfo API."""
    name = "ReelShort-Scraper"

    def __init__(self, session=None, api_bypass=None, status_callback=None, progress_callback=None, cancelled_fn=None):
        self._report = status_callback if status_callback else (lambda msg: None)
        self._progress = progress_callback if progress_callback else (lambda cur, total: None)
        self._is_cancelled = cancelled_fn if cancelled_fn else (lambda: False)
        
        self.session = session if session else requests.Session()
        self.api_bypass = api_bypass
        
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9"
        })

    def fetch_book_info(self, book_id: str, base_url: str) -> Optional[Dict]:
        """Fetch complete book info (including online_base episode list).

        API: /api/video/book/getBookInfo?book_id=...
        Returns the full data dict or None.
        """
        api_url = f"{base_url}/api/video/book/getBookInfo"
        try:
            resp = self.session.get(
                api_url,
                params={"book_id": book_id},
                timeout=15,
                headers={
                    "Referer": f"{base_url}/",
                    "Accept": "application/json"
                }
            )
            if resp.status_code == 200:
                j = resp.json()
                if j.get("code") == 0 and j.get("data"):
                    _log.debug(f"getBookInfo OK: {len(j['data'].get('online_base', []))} eps")
                    return j["data"]
                else:
                    _log.debug(f"getBookInfo: code={j.get('code')}, msg={j.get('msg')}")
        except Exception as e:
            _log.debug(f"getBookInfo error: {e}")
        return None

    def extract_drama_info(self, html: str, url: str) -> Tuple[str, List[Dict], str]:
        """Extract drama title + episode list + cover URL.

        Tries:
          1. getBookInfo API (preferred — always has online_base)
          2. __NEXT_DATA__ on the page (fallback)

        Accepts any ReelShort URL (episode or series page).
        Returns: (title, [{num, url, title, locked, chapter_id, book_id}, ...], cover_url)
        """
        base_url = extract_base_url(url)
        title = "Unknown"
        episodes = []
        book_id = ""
        book_title = ""
        cover_url = ""
        online_base = []

        try:
            nd_match = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
            if nd_match:
                data_obj = json.loads(nd_match.group(1))
                props = data_obj.get("props", {}).get("pageProps", {})
                data = props.get("data", {})
                book_id = props.get("book_id", "") or data.get("book_id", "") or data.get("bookId", "")
                book_title = data.get("book_title", "") or data.get("title", "") or data.get("bookName", "")
                cover_url = data.get("book_pic", "") or data.get("cover", "") or data.get("coverUrl", "")
                online_base = data.get("online_base", [])

            if not book_id:
                book_id = extract_book_id(url) or ""

            if book_title:
                title = book_title

            if book_id and not online_base:
                api_data = self.fetch_book_info(book_id, base_url)
                if api_data:
                    online_base = api_data.get("online_base", [])
                    if not cover_url:
                        cover_url = api_data.get("book_pic", "") or api_data.get("cover", "")
                    if not book_title:
                        book_title = api_data.get("book_title", "")
                        if book_title:
                            title = book_title

            if not online_base and nd_match:
                # Fallback to chapterList
                data_obj = json.loads(nd_match.group(1))
                props = data_obj.get("props", {}).get("pageProps", {})
                data = props.get("data", {})
                online_base = data.get("chapterList", [])

            if not online_base:
                _log.debug("No online_base from API or page")
                return title, episodes, cover_url

            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            online_base = sorted(online_base, key=lambda c: c.get("serial_number", c.get("serialNumber", 0)))

            for ch in online_base:
                serial = ch.get("serial_number", ch.get("serialNumber", 0))
                ch_id = ch.get("chapter_id", ch.get("chapterId", ""))
                is_preview = ch.get("is_preview", ch.get("isPreview", 0))
                is_vip = ch.get("is_vip", ch.get("isVip", 0))
                is_paid = ch.get("is_paid", ch.get("isPaid", 0))

                if not ch_id:
                    continue
                if is_preview and serial == 0:
                    continue

                ep_url = f"{base_url}/episodes/episode-{serial}-{slug}-{book_id}-{ch_id}"
                
                is_locked = bool(is_vip or is_paid)

                episodes.append({
                    'num': serial,
                    'url': ep_url,
                    'title': f"{title}_EP{serial:03d}",
                    'locked': is_locked,
                    'chapter_id': ch_id,
                    'book_id': book_id
                })

            self._report(f"📋 Found {len(episodes)} episodes")
        except json.JSONDecodeError as e:
            _log.debug(f"JSON parse error: {e}")
        except Exception as e:
            _log.debug(f"extract_drama_info error: {e}")

        return title, episodes, cover_url

    def fetch_page(self, url: str) -> Optional[str]:
        """Fetch a page and return HTML."""
        try:
            resp = self.session.get(url, timeout=15)
            if resp.status_code == 200:
                return resp.text
        except Exception as e:
            _log.debug(f"Fetch error: {e}")
        return None

    def get_video_url(self, episode: Dict) -> Optional[str]:
        """Get video URL for a single episode dict."""
        if self.api_bypass:
            return self.api_bypass.bypass(episode["url"])
            
        book_id = episode.get("book_id", "")
        chapter_id = episode.get("chapter_id", "")
        base_url = extract_base_url(episode["url"])
        
        if book_id and chapter_id:
            try:
                resp = self.session.get(
                    f"{base_url}/api/video/book/getChapterInfo",
                    params={"book_id": book_id, "chapter_id": chapter_id},
                    timeout=15,
                    headers={
                        "Referer": f"{base_url}/",
                        "Accept": "application/json"
                    }
                )
                if resp.status_code == 200:
                    data = resp.json()
                    if data.get("code") == 0 and data.get("data"):
                        return data["data"].get("video_url")
            except Exception as e:
                _log.debug(f"Direct API error: {e}")
        return None

    def scrape_all_episodes(self, drama_url: str) -> List[Dict]:
        """Scrape all episodes and get their video URLs."""
        self._report("📥 Fetching drama…")
        html = self.fetch_page(drama_url)
        if not html:
            return []
            
        title, episodes = self.extract_drama_info(html, drama_url)
        if not episodes:
            return []
            
        self._report(f"🎬 Processing {len(episodes)} episodes…")
        for i, ep in enumerate(episodes):
            if self._is_cancelled():
                break
                
            self._progress(i + 1, len(episodes))
            video_url = self.get_video_url(ep)
            ep["video_url"] = video_url
            ep["status"] = "ok" if video_url else "locked"
            
        return episodes

    def is_movie_page(self, url: str) -> bool:
        """Check if URL is a ReelShort /movie/ drama page."""
        return ("/movie/" in url) or ("/drama/" in url)

    def is_episode_page(self, url: str) -> bool:
        """Check if URL is a ReelShort /episodes/ page."""
        return "/episodes/" in url


class ReelShortBatchScraper(ReelShortScraper):
    """Scraper with caching and range support for batch operations."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._cache = {}

    def get_video_url_cached(self, episode: Dict) -> Optional[str]:
        """Get video URL with caching by chapter_id."""
        ch_id = episode.get("chapter_id", "")
        if ch_id in self._cache:
            return self._cache[ch_id]
            
        video_url = self.get_video_url(episode)
        if video_url:
            self._cache[ch_id] = video_url
        return video_url

    def scrape_range(self, drama_url: str, start: int, end: int = None) -> List[Dict]:
        """Scrape episodes in a specific range."""
        html = self.fetch_page(drama_url)
        if not html:
            return []
            
        title, all_eps = self.extract_drama_info(html, drama_url)
        if not all_eps:
            return []
            
        if end is None:
            end = max(ep["num"] for ep in all_eps)
            
        episodes = [ep for ep in all_eps if start <= ep["num"] <= end]
        
        self._report(f"🎬 Processing EP{start}-{end}…")
        for i, ep in enumerate(episodes):
            if self._is_cancelled():
                break
                
            self._progress(i + 1, len(episodes))
            video_url = self.get_video_url_cached(ep)
            ep["video_url"] = video_url
            ep["status"] = "ok" if video_url else "locked"
            
        return episodes

    def clear_cache(self):
        self._cache.clear()
