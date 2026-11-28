"""
ShortTV Bypass Manager
======================
Manages scraping and bypassing for ShortTV/ShortMax pages.
"""

import re
import json
import logging
import requests
from typing import Optional, List, Dict, Tuple, Any
from urllib.parse import urlparse

_log = logging.getLogger("dramabox.bypass")

class ShortTVBypassManager:
    """
    Orchestrates scraping, metadata extraction, and Widevine decryption bypass for ShortTV/ShortMax.
    """

    def __init__(self, session=None, status_callback=None, progress_callback=None, cancelled_fn=None):
        self._report = status_callback if status_callback else (lambda msg: None)
        self._progress = progress_callback if progress_callback else (lambda cur, total: None)
        self._is_cancelled = cancelled_fn if cancelled_fn else (lambda: False)

        self.session = session if session else requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9"
        })
        self._widevine_keys = []
        self._widevine_mpd = None

    def get_drama_info(self, url: str) -> Tuple[str, List[Dict], str]:
        """
        Extract drama title, episode list, and cover image URL from ShortTV/ShortMax URL.
        Accepts homepage, series page, or episode page URL.
        """
        self._report("🔍 Fetching ShortTV drama page...")
        base_url = self._extract_base_url(url)
        try:
            resp = self.session.get(url, timeout=20)
            resp.raise_for_status()
            html = resp.text
        except Exception as e:
            self._report(f"❌ Failed to fetch page: {e}")
            return "Unknown", [], ""

        title = "Unknown ShortTV Drama"
        episodes = []
        cover_url = ""

        # Extract title & cover from NUXT data or html meta tags as fallback
        nuxt_m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
        if nuxt_m:
            try:
                arr = json.loads(nuxt_m.group(1))
                def _r(v):
                    if isinstance(v, int) and 0 <= v < len(arr):
                        return arr[v]
                    return v
                
                # Try finding playlet name and cover
                for item in arr:
                    if isinstance(item, dict) and "shortPlayName" in item:
                        title = _r(item.get("shortPlayName", title))
                        cover_idx = item.get("shortPlayCover", item.get("shortPlayCoverWeb", ""))
                        cover = _r(cover_idx) if cover_idx else ""
                        if isinstance(cover, int):
                            cover = _r(cover)
                        if isinstance(cover, str) and cover.startswith("http"):
                            cover_url = cover
                        break
            except Exception as e:
                _log.debug(f"Error parsing main Nuxt data: {e}")

        # Fallback meta tag for title and image if nuxt parsing didn't find it
        if title == "Unknown ShortTV Drama" or not cover_url:
            m_title = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html)
            if m_title:
                title = m_title.group(1)
            m_img = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', html)
            if m_img:
                cover_url = m_img.group(1)

        # Call the helper method to parse the full episode list
        try:
            title, episodes = self._netshort_drama_info(html, url, base_url, title)
        except Exception as e:
            self._report(f"❌ Error extracting episode list: {e}")

        return title, episodes, cover_url

    def bypass(self, episode_url: str, html: str = None) -> Optional[str]:
        """
        Bypasses payment wall for ShortTV/ShortMax.
        Returns the direct stream URL (m3u8, mp4) or DRM:mpd_url for Widevine episodes.
        """
        self._report("🔓 Running ShortTV/ShortMax bypass strategy...")
        base_url = self._extract_base_url(episode_url)
        if not html:
            try:
                resp = self.session.get(episode_url, timeout=20)
                resp.raise_for_status()
                html = resp.text
            except Exception as e:
                self._report(f"❌ Failed to fetch episode page: {e}")
                return None

        try:
            video_url = self._netshort_video_url(html, episode_url)
            return video_url
        except Exception as e:
            self._report(f"❌ ShortTV bypass failed: {e}")
            return None

    def get_homepage_dramas(self, url: str) -> List[Dict[str, Any]]:
        """
        Fetch and parse dramas on ShortTV/ShortMax homepage.
        """
        base_url = self._extract_base_url(url)
        try:
            resp = self.session.get(url, timeout=20)
            resp.raise_for_status()
            html = resp.text
        except Exception as e:
            _log.error(f"Failed to fetch homepage: {e}")
            return []

        dramas = []
        seen_urls = set()

        def _add(title, d_url, thumb, ep_count):
            abs_url = d_url if d_url.startswith("http") else (base_url.rstrip("/") + "/" + d_url.lstrip("/"))
            if abs_url not in seen_urls:
                seen_urls.add(abs_url)
                dramas.append({
                    'title': title,
                    'url': abs_url,
                    'thumbnail': thumb,
                    'ep_count': ep_count or ''
                })

        # Try parsing from HTML first (highly reliable for SSR pages)
        import html as html_mod
        
        # 1. Parse hero image banners
        hero_pattern = re.compile(
            r'<img[^>]+class="hero-image"[^>]+(?:data-src|src)="([^"]+)".*?<a[^>]+href="(/drama/[^"]+)"[^>]+class="hero-title"[^>]*>(.*?)</a>',
            re.DOTALL
        )
        for m in hero_pattern.finditer(html):
            cover = m.group(1)
            d_url = m.group(2)
            title = html_mod.unescape(m.group(3).strip())
            _add(title, d_url, cover, "")

        # 2. Parse regular drama cards
        card_pattern = re.compile(
            r'<div class="drama-card"[^>]*>.*?<img[^>]+(?:data-src|src)="([^"]+)"[^>]*>.*?<a[^>]+href="(/drama/[^"]+)"[^>]*>.*?<p[^>]+class="card-title"[^>]*>(.*?)</p>',
            re.DOTALL
        )
        for m in card_pattern.finditer(html):
            cover = m.group(1)
            d_url = m.group(2)
            title = html_mod.unescape(m.group(3).strip())
            _add(title, d_url, cover, "")

        # 3. Fallback: Parse from NUXT data if HTML parsing found nothing
        if not dramas:
            nuxt_m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
            if nuxt_m:
                self._parse_nuxt_data(nuxt_m.group(1), base_url, _add, html)

        return dramas

    def _extract_base_url(self, url: str) -> str:
        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}"

    def _parse_nuxt_data(self, raw_json: str, base_url: str, _add, html: str = None):
        try:
            arr = json.loads(raw_json)
        except Exception:
            return
        if not isinstance(arr, list):
            return

        def _resolve(idx):
            if isinstance(idx, int) and 0 <= idx < len(arr):
                val = arr[idx]
                if isinstance(val, list):
                    return val
                return val
            return idx

        for item in arr:
            if not isinstance(item, dict):
                continue
            if "shortPlayName" in item:
                title = _resolve(item.get("shortPlayName", ""))
                cover_idx = item.get("shortPlayCover", item.get("shortPlayCoverWeb", ""))
                cover = _resolve(cover_idx) if cover_idx else ""
                if isinstance(cover, int):
                    cover = _resolve(cover)
                thumb = cover if isinstance(cover, str) and cover.startswith("http") else ""
                
                url_ref = item.get("shortPlayNameUrl", "")
                ep_url = _resolve(url_ref) if url_ref else ""
                if isinstance(ep_url, str) and ep_url:
                    drama_path = ep_url.replace("/episode/", "/drama/")
                    drama_url = base_url.rstrip("/") + drama_path
                    if isinstance(title, str) and title:
                        _add(title, drama_url, thumb, "")

    def _netshort_drama_info(self, html: str, url: str, base_url: str, title: str) -> Tuple[str, List[Dict]]:
        episodes = []
        self._report("Extracting episodes from ShortTV...")
        nuxt_m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
        
        full_ep_path = ""
        total_from_main = 0
        
        if nuxt_m:
            try:
                _arr = json.loads(nuxt_m.group(1))
                def _r1(v):
                    if isinstance(v, int) and 0 <= v < len(_arr):
                        return _arr[v]
                    return v
                    
                for _item in _arr:
                    if isinstance(_item, dict) and "shortPlayName" in _item:
                        full_ep_path = _r1(_item.get("fullEpisodeNameUrl", ""))
                        nd_title = _r1(_item.get("shortPlayName", ""))
                        import html as html_mod
                        if nd_title and isinstance(nd_title, str):
                            title = html_mod.unescape(nd_title)
                            
                        video_infos_idx = _item.get("videoEpisodeInfos", [])
                        video_infos = _r1(video_infos_idx)
                        if isinstance(video_infos, list) and len(video_infos) > 0:
                            total_from_main = len(video_infos)
                        else:
                            for _tk in ('episodeTotal', 'totalEpisode', 'totalCount', 'episodeCount'):
                                _t = _r1(_item.get(_tk, 0))
                                if isinstance(_t, int) and _t > 0:
                                    total_from_main = _t
                                    break
            except Exception as e:
                _log.exception(f"NetShort main page NUXT parse error: {e}")
                
        if not full_ep_path:
            return title, episodes
            
        self._report("Fetching full episodes page from ShortTV...")
        try:
            fe_html = self.session.get(base_url.rstrip('/') + full_ep_path, timeout=20).text
        except Exception as e:
            _log.error(f"Failed to fetch full episodes page: {e}")
            return title, episodes
            
        fe_nuxt_m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', fe_html, re.DOTALL)
        if not fe_nuxt_m:
            return title, episodes
            
        try:
            fa = json.loads(fe_nuxt_m.group(1))
            def _r(v):
                if isinstance(v, int) and 0 <= v < len(fa):
                    return fa[v]
                return v
                
            drama_base_path = ""
            total_from_fe = 0
            
            for _it in fa:
                if isinstance(_it, dict) and "shortPlayUrl" in _it and "shortPlayId" in _it:
                    drama_base_path = _r(_it.get("shortPlayUrl", ""))
                    nd_title2 = _r(_it.get("shortPlayName", ""))
                    import html as html_mod
                    if nd_title2 and isinstance(nd_title2, str):
                        title = html_mod.unescape(nd_title2)
                    for _tk in ('episodeTotal', 'totalEpisode', 'totalCount', 'episodeCount'):
                        _t = _r(_it.get(_tk, 0))
                        if isinstance(_t, int) and _t > 0:
                            total_from_fe = _t
                            break
                            
            ep_map = {}
            for _it in fa:
                if isinstance(_it, dict) and "episodeNo" in _it and "episodeId" in _it:
                    ep_no = _r(_it["episodeNo"])
                    ep_id = _r(_it["episodeId"])
                    if isinstance(ep_no, int) and ep_no > 0:
                        ep_map[ep_no] = str(ep_id) if ep_id else ""
                        
            total_episodes = total_from_fe or total_from_main or (max(ep_map.keys()) if ep_map else 0)
            if not drama_base_path or total_episodes == 0:
                return title, episodes
                
            for ep_no in range(1, total_episodes + 1):
                if ep_no == 1:
                    ep_url = base_url.rstrip('/') + drama_base_path
                else:
                    ep_url = f"{base_url.rstrip('/')}{drama_base_path}-ep-{ep_no}"
                    
                episodes.append({
                    'num': ep_no,
                    'url': ep_url,
                    'title': f"{title}_EP{ep_no:03d}",
                    'locked': ep_map.get(ep_no) is not None
                })
        except Exception as e:
            _log.exception(f"NetShort NUXT parse error: {e}")
            self._report(f"NetShort NUXT parse error: {e}")
            
        return title, episodes

    def _netshort_video_url(self, html: str, episode_url: str) -> Optional[str]:
        nuxt_m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
        if not nuxt_m:
            _log.debug("NetShort: no __NUXT_DATA__ found on episode page")
            return None
            
        try:
            arr = json.loads(nuxt_m.group(1))
            def _r(v):
                if isinstance(v, int) and 0 <= v < len(arr):
                    return arr[v]
                return v
                
            for item in arr:
                if isinstance(item, dict) and "playVoucher" in item:
                    is_lock_idx = item.get("isLock")
                    is_locked = _r(is_lock_idx) if is_lock_idx is not None else False
                    
                    if is_locked:
                        ep_no = _r(item.get("episodeNo", "?"))
                        _log.info(f"🔒 NetShort EP {ep_no} is VIP-locked — trying Widevine DRM bypass...")
                        drm_url = self._netshort_try_widevine(arr, item, ep_no)
                        if drm_url:
                            return drm_url
                        raise Exception(f"NetShort EP {ep_no} is VIP/locked (Widevine DRM failed)")
                    else:
                        voucher_idx = item.get("playVoucher")
                        video_url = _r(voucher_idx)
                        if isinstance(video_url, str) and video_url.startswith("http"):
                            _log.debug(f"NetShort: found playVoucher: {video_url[:80]}...")
                            return video_url
                        else:
                            _log.debug(f"NetShort: playVoucher is empty or null (playVoucher={video_url})")
                            return None
                            
            # Fallback
            for item in arr:
                if isinstance(item, str) and item.startswith("http") and (".m3u8" in item or ".mp4" in item):
                    _log.debug(f"NetShort: fallback video URL: {item[:80]}...")
                    return item
                    
            _log.debug("NetShort: no playVoucher or video URL found in NUXT data")
            return None
        except Exception as e:
            _log.exception(f"NetShort video URL extraction error: {e}")
            return None

    def _netshort_try_widevine(self, nuxt_array: list, episode_item: dict, ep_no: int) -> Optional[str]:
        try:
            from widevine_helper import WidevineHelper
        except ImportError:
            _log.warning("⚠️ widevine_helper not found — install: pip install pywidevine")
            return None
            
        def _r(v):
            if isinstance(v, int) and 0 <= v < len(nuxt_array):
                return nuxt_array[v]
            return v
            
        mpd_url = None
        license_url = None
        
        for key in ('drmManifest', 'mpdUrl', 'dashUrl', 'manifestUrl', 'videoUrl'):
            if key in episode_item:
                url = _r(episode_item[key])
                if isinstance(url, str) and url.startswith("http"):
                    mpd_url = url
                    _log.debug(f"Found MPD URL in [{key}]: {mpd_url[:60]}...")
                    break
                    
        for key in ('licenseUrl', 'drmLicenseUrl', 'widevineUrl'):
            if key in episode_item:
                url = _r(episode_item[key])
                if isinstance(url, str) and url.startswith("http"):
                    license_url = url
                    _log.debug(f"Found license URL in [{key}]: {license_url[:60]}...")
                    break
                    
        if not mpd_url or not license_url:
            for item in nuxt_array:
                if isinstance(item, str) and item.startswith("http"):
                    if ".mpd" in item.lower() and not mpd_url:
                        mpd_url = item
                    elif "license" in item.lower() and not license_url:
                        license_url = item

        if not mpd_url:
            _log.debug("NetShort Widevine: no MPD manifest URL found")
            return None
            
        if not license_url:
            _log.warning("⚠️ NetShort Widevine: no license server URL found — trying default")
            m = re.match(r"(https?://[^/]+)", mpd_url)
            if m:
                license_url = m.group(1) + "/api/drm/license"
                
        helper = WidevineHelper(session=self.session)
        if not helper.cdm:
            _log.warning("⚠️ Widevine CDM not available — place device.wvd in drm/ folder")
            return None
            
        _log.info(f"🔐 Attempting Widevine decryption for EP {ep_no}...")
        result = helper.decrypt_video_info(mpd_url, license_url)
        if result and result.get("keys"):
            keys_str = ", ".join(result["keys"])
            _log.info(f"✅ Widevine keys obtained for EP {ep_no}!")
            _log.info(f"🔑 Keys: {keys_str}")
            
            self._widevine_keys = result["keys"]
            self._widevine_mpd = result["mpd_url"]
            
            return f"DRM:{mpd_url}"
        else:
            _log.warning(f"⚠️ Widevine decryption failed for EP {ep_no}")
            return None
