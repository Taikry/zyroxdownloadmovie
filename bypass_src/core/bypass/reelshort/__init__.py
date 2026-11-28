"""
ReelShort Bypass Sub-package
==============================
Contains bypass strategies specific to ReelShort platform.
"""

import re
import json
import logging
import requests
from typing import Optional, List, Dict, Tuple

from .api_bypass import ReelShortAPIBypass, ReelShortVIPBypass, extract_ids_from_url, extract_book_id, extract_base_url
from .scraper import ReelShortScraper, ReelShortBatchScraper

_log = logging.getLogger("dramabox.bypass")

class ReelShortBypassManager:
    """
    Main orchestrator combining API, HTML, and VIP bypass strategies.
    """

    def __init__(self, session=None, status_callback=None, progress_callback=None, cancelled_fn=None):
        self._report = status_callback if status_callback else (lambda msg: None)
        self._progress = progress_callback if progress_callback else (lambda cur, total: None)
        self._is_cancelled = cancelled_fn if cancelled_fn else (lambda: False)

        self.session = session if session else requests.Session()
        
        self.api_bypass = ReelShortAPIBypass(session=self.session, status_callback=self._report)
        self.vip_bypass = ReelShortVIPBypass(session=self.session, status_callback=self._report)
        self.scraper = ReelShortScraper(
            session=self.session,
            api_bypass=self.api_bypass,
            status_callback=self._report,
            progress_callback=self._progress,
            cancelled_fn=self._is_cancelled
        )

    def bypass(self, episode_url: str, html: str = None) -> Optional[str]:
        """Get video URL for an episode. Tries API → VIP."""
        self._report("🎬 ReelShort bypass starting…")
        
        video_url = self.api_bypass.bypass(episode_url, html)
        if video_url:
            return video_url
            
        video_url = self.vip_bypass.bypass(episode_url, html)
        if video_url:
            return video_url
            
        self._report("❌ All bypass strategies failed")
        return None

    def build_bypass_url(self, ep_id: str, html: str) -> Optional[str]:
        """Build bypass URL from episode ID and HTML.
        Compatible interface with DramaBoxBypassManager.
        """
        # Search for canonical or og:url
        m = re.search(r'<(?:link[^>]+rel="canonical"[^>]+href|meta[^>]+property="og:url"[^>]+content)="([^"]+)"', html)
        if m:
            return self.bypass(m.group(1), html)
            
        return self.api_bypass.bypass_from_html(html, "")

    def get_drama_info(self, url: str) -> Tuple[str, List[Dict], str]:
        """Get episode list from any ReelShort URL (episode or series)."""
        html = self.scraper.fetch_page(url)
        if not html:
            return "Unknown", [], ""
            
        return self.scraper.extract_drama_info(html, url)

    def get_video_url(self, episode_url: str) -> Optional[str]:
        """Alias for bypass()."""
        return self.bypass(episode_url)

    def is_locked(self, html: str) -> bool:
        """Detect if episode requires VIP from HTML indicators."""
        locked_patterns = [
            '"is_vip"\\s*:\\s*1',
            '"isVip"\\s*:\\s*true',
            '"is_paid"\\s*:\\s*1',
            '"isPaid"\\s*:\\s*true',
            'class="[^"]*locked[^"]*"',
            '"video_url"\\s*:\\s*""'
        ]
        for pat in locked_patterns:
            if re.search(pat, html, re.IGNORECASE):
                return True
        return False

    def extract_ids(self, episode_url: str) -> Tuple[Optional[str], Optional[str]]:
        """Extract (book_id, chapter_id) from episode URL."""
        return extract_ids_from_url(episode_url)


class ReelShortBypass:
    """Simplest interface — one class does everything."""

    def __init__(self, session=None):
        self.session = session if session else requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9"
        })

    def _get_base(self, url: str) -> str:
        return extract_base_url(url)

    def get_drama_info(self, url: str) -> Tuple[str, List[Dict], str]:
        """Get drama title + episode list + cover URL from any ReelShort URL."""
        base_url = self._get_base(url)
        book_id = extract_book_id(url)
        cover_url = ""
        
        if not book_id:
            try:
                resp = self.session.get(url, timeout=15)
                resp.raise_for_status()
                m = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', resp.text, re.DOTALL)
                if m:
                    data_obj = json.loads(m.group(1))
                    props = data_obj.get("props", {}).get("pageProps", {})
                    data = props.get("data", {})
                    book_id = props.get("book_id", "") or data.get("book_id", "") or data.get("bookId", "")
                    cover_url = data.get("book_pic", "") or data.get("cover", "")
            except Exception:
                pass
                
        if not book_id:
            return "Unknown", [], ""
            
        title = "Unknown"
        episodes = []
        try:
            resp = self.session.get(
                f"{base_url}/api/video/book/getBookInfo",
                params={"book_id": book_id},
                timeout=15,
                headers={
                    "Accept": "application/json",
                    "Referer": base_url + "/"
                }
            )
            if resp.status_code == 200:
                j = resp.json()
                if j.get("code") == 0 and j.get("data"):
                    api_data = j["data"]
                    title = api_data.get("book_title", "") or "Unknown"
                    if not cover_url:
                        cover_url = api_data.get("book_pic", "") or api_data.get("cover", "")
                    online_base = api_data.get("online_base", [])
                    if not online_base:
                        return title, episodes, cover_url
                        
                    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
                    online_base = sorted(online_base, key=lambda c: c.get("serial_number", 0))
                    
                    for ch in online_base:
                        serial = ch.get("serial_number", 0)
                        ch_id = ch.get("chapter_id", "")
                        is_preview = ch.get("is_preview", 0)
                        
                        if not ch_id:
                            continue
                        if is_preview and serial == 0:
                            continue
                            
                        ep_url = f"{base_url}/episodes/episode-{serial}-{slug}-{book_id}-{ch_id}"
                        episodes.append({
                            'num': serial,
                            'url': ep_url,
                            'title': f"{title}_EP{serial:03d}",
                            'locked': False,
                            'chapter_id': ch_id,
                            'book_id': book_id
                        })
        except Exception as e:
            _log.debug(f"get_drama_info error: {e}")
            
        return title, episodes, cover_url

    def get_video_url(self, episode_url: str) -> Optional[str]:
        """Get M3U8 video URL for an episode. Tries: API → HTML → VIP."""
        book_id, chapter_id = extract_ids_from_url(episode_url)
        if not book_id or not chapter_id:
            return None
            
        base_url = self._get_base(episode_url)
        
        video_url = self._api_call(book_id, chapter_id, base_url)
        if video_url:
            return video_url
            
        video_url = self._html_bypass(episode_url)
        if video_url:
            return video_url
            
        video_url = self._vip_bypass(book_id, chapter_id, base_url)
        if video_url:
            return video_url
            
        return None

    def _api_call(self, book_id: str, chapter_id: str, base_url: str) -> Optional[str]:
        try:
            resp = self.session.get(
                f"{base_url}/api/video/book/getChapterInfo",
                params={"book_id": book_id, "chapter_id": chapter_id},
                timeout=15,
                headers={
                    "Accept": "application/json",
                    "Referer": base_url + "/"
                }
            )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("code") == 0:
                    return data.get("data", {}).get("video_url")
        except Exception:
            pass
        return None

    def _html_bypass(self, episode_url: str) -> Optional[str]:
        try:
            resp = self.session.get(episode_url, timeout=15)
            if resp.status_code != 200:
                return None
                
            nd = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', resp.text, re.DOTALL)
            if nd:
                data = json.loads(nd.group(1))
                video_url = data.get("props", {}).get("pageProps", {}).get("data", {}).get("video_url", "")
                if video_url:
                    return video_url
                    
            m3u8 = re.search(r'https?://[^\s"\']+\.m3u8[^\s"\']*', resp.text)
            if m3u8:
                return m3u8.group(0)
        except Exception:
            pass
        return None

    def _vip_bypass(self, book_id: str, chapter_id: str, base_url: str) -> Optional[str]:
        endpoints = [
            '/api/v1/video/chapter',
            '/api/v1/book/chapter',
            '/api/video/unlock'
        ]
        for ep in endpoints:
            try:
                resp = self.session.get(
                    base_url + ep,
                    params={"book_id": book_id, "chapter_id": chapter_id},
                    timeout=10,
                    headers={
                        "Accept": "application/json",
                        "Referer": base_url + "/"
                    }
                )
                if resp.status_code == 200:
                    data = resp.json()
                    video_url = data.get("data", {}).get("video_url", "") or data.get("data", {}).get("videoUrl", "")
                    if video_url:
                        return video_url
            except Exception:
                pass
        return None

    def get_all_video_urls(self, url: str) -> List[Dict]:
        """Get video URLs for all episodes in a drama."""
        title, episodes = self.get_drama_info(url)
        for ep in episodes:
            video_url = self.get_video_url(ep["url"])
            ep["video_url"] = video_url
            ep["locked"] = video_url is None
        return episodes

__all__ = ['ReelShortBypassManager', 'ReelShortBypass', 'ReelShortAPIBypass', 'ReelShortVIPBypass', 'ReelShortScraper', 'ReelShortBatchScraper', 'extract_ids_from_url', 'extract_book_id', 'extract_base_url']
