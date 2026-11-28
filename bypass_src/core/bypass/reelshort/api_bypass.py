"""
ReelShort API Bypass Strategy
==============================
Fetches episode video URLs via the ReelShort public/VIP API.
"""

import re
import json
import logging
import requests
from typing import Optional, Tuple
from urllib.parse import urlparse

_log = logging.getLogger("dramabox.bypass")

def decode_url(url: str) -> str:
    """Decode unicode escapes like \\u0026 → & in JSON-embedded URLs."""
    try:
        return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), url)
    except Exception:
        return url

def extract_base_url(url: str) -> str:
    """Extract scheme + host from any URL."""
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"

def extract_ids_from_url(episode_url: str) -> Tuple[Optional[str], Optional[str]]:
    """Extract book_id (24-hex) and chapter_id from a ReelShort episode URL.
    
    URL format: /episodes/episode-{serial}-{slug}-{24hexBookId}-{chapterId}
    Returns: (book_id, chapter_id) or (None, None)
    """
    m = re.search(r"/episodes/[^/]*?-([a-f0-9]{24})-([a-zA-Z0-9]+)(?:[/?#]|$)", episode_url)
    if m:
        return m.group(1), m.group(2)
        
    book_match = re.search(r"[/-]([a-f0-9]{24})(?:[/-]|$)", episode_url)
    chapter_match = re.search(r"-(\d{9,})(?:[/?#]|$)", episode_url)
    
    book_id = book_match.group(1) if book_match else None
    chapter_id = chapter_match.group(1) if chapter_match else None
    
    return book_id, chapter_id

def extract_book_id(url: str) -> Optional[str]:
    """Extract 24-hex book_id from any ReelShort URL."""
    m = re.search(r"[/-]([a-f0-9]{24})(?:[/-]|$)", url)
    return m.group(1) if m else None


class ReelShortAPIBypass:
    """Fetches video URLs via ReelShort's public API.

    Primary strategy: /api/video/book/getChapterInfo
    Returns a signed M3U8 URL directly (no DRM decryption needed).
    """
    name = "ReelShort-API"

    def __init__(self, session=None, status_callback=None):
        self._report = status_callback if status_callback else (lambda msg: None)
        self.session = session if session else requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9"
        })

    def _log(self, msg: str):
        self._report(msg)
        _log.debug(f"[{self.name}] {msg}")

    def bypass_via_api(self, book_id: str, chapter_id: str, base_url: str) -> Optional[str]:
        """Call getChapterInfo API → signed M3U8 URL."""
        api_url = f"{base_url}/api/video/book/getChapterInfo"
        params = {"book_id": book_id, "chapter_id": chapter_id}
        self._log("🎬 Calling getChapterInfo API…")
        
        try:
            resp = self.session.get(
                api_url,
                params=params,
                timeout=15,
                headers={
                    "Referer": f"{base_url}/",
                    "Origin": base_url
                }
            )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("code") == 0 and data.get("data"):
                    video_url = data["data"].get("video_url", "")
                    if video_url:
                        self._log("✅ [API] Video URL found")
                        return video_url
                    else:
                        _log.debug("API: empty video_url — episode may be locked")
                else:
                    _log.debug(f"API error: code={data.get('code')}, msg={data.get('msg')}")
            else:
                _log.debug(f"API HTTP {resp.status_code}")
        except requests.RequestException as e:
            _log.debug(f"API request error: {e}")
        except json.JSONDecodeError as e:
            _log.debug(f"API JSON error: {e}")
            
        return None

    def bypass_from_html(self, html: str, episode_url: str) -> Optional[str]:
        """Extract video URL from page HTML."""
        self._log("🔍 Scanning HTML for video URLs…")
        
        try:
            nd = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
            if nd:
                raw_json = json.dumps(json.loads(nd.group(1)))
                patterns = [
                    '"video_url"\\s*:\\s*"([^"]+)"',
                    '"videoUrl"\\s*:\\s*"([^"]+)"',
                    '"m3u8Url"\\s*:\\s*"([^"]+)"',
                    '"contentUrl"\\s*:\\s*"([^"]+)"',
                    '"playUrl"\\s*:\\s*"([^"]+)"'
                ]
                for pattern in patterns:
                    for m in re.finditer(pattern, raw_json):
                        url = decode_url(m.group(1))
                        if (".m3u8" in url or ".mp4" in url) and "15s" not in url.lower():
                            self._log("✅ [__NEXT_DATA__] Video URL found")
                            return url
        except Exception as e:
            _log.debug(f"__NEXT_DATA__ error: {e}")
            
        try:
            patterns = [
                '["\\\']([^"\\\'\\s]*\\.m3u8[^"\\\'\\s]*)["\\\']',
                '["\\\']([^"\\\'\\s]*\\.mp4[^"\\\'\\s]*)["\\\']',
                '"video_url"\\s*:\\s*"([^"]+)"',
                'src=["\\\']([^"\\\']+\\.m3u8[^"\\\']*)["\\\']'
            ]
            for pattern in patterns:
                for m in re.finditer(pattern, html):
                    url = decode_url(m.group(1))
                    if url.startswith("http") and "15s" not in url.lower():
                        self._log("✅ [HTML scan] Video URL found")
                        return url
        except Exception as e:
            _log.debug(f"HTML scan error: {e}")
            
        return None

    def bypass(self, episode_url: str, html: str = None) -> Optional[str]:
        """Try all strategies to get video URL.

        Order: API → HTML (if provided) → Fetch HTML + scan
        """
        base_url = extract_base_url(episode_url)
        book_id, chapter_id = extract_ids_from_url(episode_url)
        
        if book_id and chapter_id:
            video_url = self.bypass_via_api(book_id, chapter_id, base_url)
            if video_url:
                return video_url
                
        if html:
            video_url = self.bypass_from_html(html, episode_url)
            if video_url:
                return video_url
        else:
            self._log("📥 Fetching episode page…")
            try:
                resp = self.session.get(
                    episode_url,
                    timeout=15,
                    headers={"Referer": base_url + "/"}
                )
                if resp.status_code == 200:
                    video_url = self.bypass_from_html(resp.text, episode_url)
                    if video_url:
                        return video_url
            except Exception as e:
                _log.debug(f"HTML fetch error: {e}")
                
        self._log("❌ API bypass failed — episode may require VIP")
        return None


class ReelShortVIPBypass(ReelShortAPIBypass):
    """Extended bypass with VIP-specific API endpoints.

    Tries alternative endpoints that may unlock paid/VIP content
    when proper session cookies are present.
    """
    name = "ReelShort-VIP"

    def bypass_vip(self, book_id: str, chapter_id: str, base_url: str) -> Optional[str]:
        """Try VIP-specific API endpoints."""
        rs_cookies = [c for c in self.session.cookies if "reelshort" in getattr(c, "domain", "")]
        if rs_cookies:
            self._log(f"🍪 Using {len(rs_cookies)} VIP cookie(s)…")
        else:
            self._log("⚠ No VIP cookies — VIP bypass may fail")
            
        vip_endpoints = [
            f"{base_url}/api/video/book/getChapterInfo",
            f"{base_url}/api/v1/video/chapter",
            f"{base_url}/api/v1/book/chapter",
            f"{base_url}/api/video/unlock"
        ]
        
        for endpoint in vip_endpoints:
            try:
                resp = self.session.get(
                    endpoint,
                    params={"book_id": book_id, "chapter_id": chapter_id},
                    timeout=15,
                    headers={
                        "Referer": f"{base_url}/",
                        "Origin": base_url,
                        "Accept": "application/json"
                    }
                )
                if resp.status_code == 200:
                    data = resp.json()
                    video_url = (data.get("data", {}).get("video_url") or 
                                 data.get("data", {}).get("videoUrl") or 
                                 data.get("video_url") or 
                                 data.get("videoUrl"))
                    if video_url:
                        self._log("✅ [VIP] Video URL unlocked")
                        return video_url
            except json.JSONDecodeError:
                continue
            except Exception as e:
                _log.debug(f"VIP endpoint error: {e}")
                
        return None

    def bypass(self, episode_url: str, html: str = None) -> Optional[str]:
        """Enhanced bypass: standard + VIP strategies."""
        base_url = extract_base_url(episode_url)
        book_id, chapter_id = extract_ids_from_url(episode_url)
        
        video_url = super().bypass(episode_url, html)
        if video_url:
            return video_url
            
        if book_id and chapter_id:
            video_url = self.bypass_vip(book_id, chapter_id, base_url)
            if video_url:
                return video_url
                
        return None
