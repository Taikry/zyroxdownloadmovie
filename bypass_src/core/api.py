"""
DramBox DL — DramaBox API interaction module.

Handles fetching drama info, episode lists, video URLs, and license URLs
from the DramaBox platform.
"""

import re
import json
import logging
import time
from typing import Optional, List, Dict, Any, Callable
from urllib.parse import urlparse, urljoin, parse_qs

import requests

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────────────────────

BASE_DOMAINS = [
    'www.dramabox.com',
    'www.dramaboxdb.com',
    'dramabox.com',
    'dramaboxdb.com',
    'www.dramaboxapp.com',
    'dramaboxapp.com',
]

API_BASE = 'https://www.dramabox.com'

HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/125.0.0.0 Safari/537.36'
    ),
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
    'Accept-Encoding': 'gzip, deflate, br',
    'Referer': 'https://www.dramabox.com/',
    'Origin': 'https://www.dramabox.com',
}

API_HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Linux; Android 13; Pixel 7) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/125.0.0.0 Mobile Safari/537.36'
    ),
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'en-US,en;q=0.9',
    'Referer': 'https://www.dramabox.com/',
    'Origin': 'https://www.dramabox.com',
}


class DramaBoxAPI:
    """Interface for the DramaBox platform API."""

    def __init__(self, cookies: Optional[str] = None,
                 status_callback: Optional[Callable[[str], None]] = None):
        """
        Initialize with optional cookies for VIP access.

        Args:
            cookies: Cookie string or dict for authenticated requests.
            status_callback: Function to call with status messages.
        """
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

        if cookies:
            self._set_cookies(cookies)

        self._status = status_callback or (lambda m: None)

    def _set_cookies(self, cookies: str) -> None:
        """Parse and set cookies from a string or JSON format."""
        try:
            # Try JSON format (EditThisCookie export)
            if cookies.strip().startswith('['):
                cookie_list = json.loads(cookies)
                for c in cookie_list:
                    self.session.cookies.set(
                        c.get('name', ''),
                        c.get('value', ''),
                        domain=c.get('domain', '.dramabox.com')
                    )
                return

            # Try header format: name=value; name2=value2
            for pair in cookies.split(';'):
                pair = pair.strip()
                if '=' in pair:
                    name, value = pair.split('=', 1)
                    self.session.cookies.set(name.strip(), value.strip())
        except Exception as e:
            logger.warning('Failed to parse cookies: %s', e)

    def _request(self, url: str, **kwargs) -> Optional[requests.Response]:
        """Make a request with retry logic."""
        max_retries = 3
        for attempt in range(max_retries):
            try:
                resp = self.session.get(url, timeout=30, **kwargs)
                resp.raise_for_status()
                return resp
            except requests.RequestException as e:
                logger.warning('Request failed (attempt %d/%d): %s',
                               attempt + 1, max_retries, e)
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
        return None

    def _api_request(self, endpoint: str, params: Optional[dict] = None) -> Optional[dict]:
        """Make an API request and return JSON."""
        url = f'{API_BASE}{endpoint}'
        try:
            resp = self.session.get(
                url, params=params, timeout=30,
                headers={**self.session.headers, **API_HEADERS}
            )
            resp.raise_for_status()
            data = resp.json()
            return data
        except Exception as e:
            logger.error('API request failed: %s — %s', endpoint, e)
            return None

    # ──────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────

    def get_drama_info(self, url: str) -> Optional[Dict[str, Any]]:
        """
        Fetch drama information from a DramaBox URL.

        Returns dict with:
            - title: str
            - thumbnail: str (URL)
            - description: str
            - episodes: list of {num, url, title, locked}
            - drama_id: str
        """
        self._status('🔍 Fetching drama page...')
        logger.info('Fetching drama info: %s', url)

        # Normalize URL
        url = self._normalize_url(url)

        resp = self._request(url)
        if not resp:
            raise ConnectionError(f'Failed to fetch: {url}')

        html = resp.text
        return self._parse_drama_page(html, url)

    def _normalize_url(self, url: str) -> str:
        """Normalize a DramaBox URL to the standard format."""
        parsed = urlparse(url)

        # If no scheme, add https
        if not parsed.scheme:
            url = 'https://' + url
            parsed = urlparse(url)

        # Normalize domain
        domain = parsed.netloc.lower()
        is_dramabox = False
        for d in BASE_DOMAINS:
            if d in domain:
                is_dramabox = True
                break
        
        if is_dramabox:
            # Check for old format: /drama/slug-id-XXXXX
            old_match = re.search(r'/drama/([^/]+)-id-(\d+)', parsed.path, re.I)
            if old_match:
                slug, book_id = old_match.groups()
                path = f"/drama/{book_id}/{slug}"
            else:
                path = parsed.path
                
            # Construct standard dramabox.com URL
            url = f"https://www.dramabox.com{path}"
            if parsed.query:
                url += f"?{parsed.query}"
            if parsed.fragment:
                url += f"#{parsed.fragment}"

        return url

    def _parse_drama_page(self, html: str, url: str) -> Dict[str, Any]:
        """Parse drama info from HTML page."""
        info = {
            'title': '',
            'thumbnail': '',
            'description': '',
            'episodes': [],
            'drama_id': '',
            'url': url,
        }

        # Extract drama ID from URL
        # Patterns: /drama/drama-title-id-XXXXX, /drama/XXXXX
        id_match = re.search(r'id[_-](\d+)', url)
        if not id_match:
            id_match = re.search(r'/drama/[^/]*?(\d{4,})', url)
        if not id_match:
            id_match = re.search(r'(\d{5,12})', url)
        if id_match:
            info['drama_id'] = id_match.group(1)

        # Extract title
        title_match = re.search(
            r'<h1[^>]*class="[^"]*title[^"]*"[^>]*>([^<]+)</h1>', html, re.I
        )
        if not title_match:
            title_match = re.search(r'<title>([^<|]+)', html, re.I)
        if not title_match:
            title_match = re.search(
                r'"name"\s*:\s*"([^"]+)"', html
            )
        if title_match:
            info['title'] = title_match.group(1).strip()

        # Extract thumbnail/poster
        thumb_match = re.search(
            r'"image"\s*:\s*"([^"]+)"', html
        )
        if not thumb_match:
            thumb_match = re.search(
                r'og:image["\s]+content="([^"]+)"', html, re.I
            )
        if not thumb_match:
            thumb_match = re.search(
                r'<img[^>]+class="[^"]*poster[^"]*"[^>]+src="([^"]+)"', html, re.I
            )
        if thumb_match:
            info['thumbnail'] = thumb_match.group(1)

        # Extract description
        desc_match = re.search(
            r'"description"\s*:\s*"([^"]*)"', html
        )
        if not desc_match:
            desc_match = re.search(
                r'og:description["\s]+content="([^"]+)"', html, re.I
            )
        if desc_match:
            info['description'] = desc_match.group(1).strip()

        # Extract episodes from JSON-LD or page data
        episodes = self._extract_episodes(html, url, info.get('drama_id', ''))
        info['episodes'] = episodes

        self._status(f'✅ Found: {info["title"]} — {len(episodes)} episodes')
        return info

    def _extract_episodes(self, html: str, base_url: str,
                           drama_id: str) -> List[Dict[str, Any]]:
        """Extract episode list from HTML or API."""
        episodes = []

        # 1. Try id="__NEXT_DATA__" script tag (Next.js SSR data)
        next_data_match = re.search(
            r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>',
            html, re.DOTALL
        )
        if next_data_match:
            try:
                next_data = json.loads(next_data_match.group(1))
                
                # DramaBox specific extraction
                props = next_data.get("props", {}).get("pageProps", {})
                book = props.get("bookInfo", {})
                chapter_list = props.get("chapterList", [])
                if book and chapter_list:
                    parsed = urlparse(base_url)
                    origin = f"{parsed.scheme}://{parsed.netloc}"
                    book_id = book.get("bookId", "")
                    slug = book.get("bookNameLower", "")
                    
                    path_prefix = "video"
                    if re.search(r'href="[^"]*?/ep/', html):
                        path_prefix = "ep"
                        
                    slug_display = slug
                    if slug_display:
                        slug_display = "-".join([w.capitalize() for w in slug_display.split("-")])
                        
                    for ch in chapter_list:
                        ep_num = ch.get("index", 0) + 1
                        ch_id = ch.get("id", "")
                        is_unlocked = ch.get("unlock", True)
                        
                        ep_url = f"{origin}/{path_prefix}/{book_id}_{slug_display}/{ch_id}_Episode-{ep_num}"
                        episodes.append({
                            'num': ep_num,
                            'url': ep_url,
                            'title': f"Episode {ep_num}",
                            'locked': not is_unlocked,
                            'id': str(ch_id)
                        })
                    if episodes:
                        return episodes
                
                # Recursive fallback
                eps = self._dig_episodes_from_next_data(next_data)
                if eps:
                    parsed = urlparse(base_url)
                    origin = f"{parsed.scheme}://{parsed.netloc}"
                    for ep in eps:
                        if not ep.get('url') and ep.get('id') and book:
                            book_id = book.get("bookId", drama_id)
                            slug = book.get("bookNameLower", "")
                            slug_display = "-".join([w.capitalize() for w in slug.split("-")]) if slug else ""
                            path_prefix = "ep" if re.search(r'href="[^"]*?/ep/', html) else "video"
                            ep['url'] = f"{origin}/{path_prefix}/{book_id}_{slug_display}/{ep.get('id')}_Episode-{ep.get('num')}"
                    return eps
            except Exception as e:
                logger.warning("Failed to parse Next.js __NEXT_DATA__: %s", e)

        # 2. Try id="__NUXT_DATA__" script tag (Nuxt.js SSR data)
        nuxt_data_match = re.search(
            r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>',
            html, re.DOTALL
        )
        if nuxt_data_match:
            try:
                nuxt_data = json.loads(nuxt_data_match.group(1))
                if isinstance(nuxt_data, list):
                    pass
            except Exception as e:
                logger.warning("Failed to parse Nuxt.js __NUXT_DATA__: %s", e)

        # 3. Try generic script tag search for episode lists
        script_matches = re.findall(
            r'<script[^>]*>(.*?)</script>', html, re.DOTALL
        )

        for script in script_matches:
            # Look for episode data patterns
            ep_data_match = re.search(
                r'(?:episodeList|episodes|chapterList)\s*[=:]\s*(\[.*?\])',
                script, re.DOTALL
            )
            if ep_data_match:
                try:
                    ep_list = json.loads(ep_data_match.group(1))
                    for i, ep in enumerate(ep_list):
                        episodes.append({
                            'num': ep.get('index', ep.get('seq', i + 1)),
                            'url': ep.get('url', ep.get('link', '')),
                            'title': ep.get('title', f'Episode {i + 1}'),
                            'locked': ep.get('is_lock', ep.get('locked', False)),
                            'id': ep.get('id', ''),
                        })
                    if episodes:
                        return episodes
                except json.JSONDecodeError:
                    pass

        # 4. Extract from HTML episode links (pattern fallback)
        ep_links = re.findall(
            r'<a[^>]+href="([^"]*episode[^"]*)"[^>]*>.*?'
            r'(?:Episode|EP|ភាគ)\s*(\d+)',
            html, re.DOTALL | re.I
        )
        for link, num in ep_links:
            abs_url = urljoin(base_url, link)
            episodes.append({
                'num': int(num),
                'url': abs_url,
                'title': f'Episode {num}',
                'locked': False,
            })

        # 5. Try API endpoint if drama_id is available
        if not episodes and drama_id:
            episodes = self._fetch_episodes_from_api(drama_id)

        # Deduplicate and sort
        seen = set()
        unique_eps = []
        for ep in episodes:
            key = ep.get('num', 0)
            if key not in seen:
                seen.add(key)
                unique_eps.append(ep)
        unique_eps.sort(key=lambda e: e.get('num', 0))

        return unique_eps

    def _dig_episodes_from_next_data(self, data: dict) -> List[Dict[str, Any]]:
        """Recursively search for episode data in Next.js data."""
        episodes = []

        def _search(obj, depth=0):
            if depth > 10:
                return
            if isinstance(obj, dict):
                # Check if this looks like episode data
                if 'episodes' in obj:
                    for i, ep in enumerate(obj['episodes']):
                        if isinstance(ep, dict):
                            episodes.append({
                                'num': ep.get('index', ep.get('seq',
                                              ep.get('number', i + 1))),
                                'url': ep.get('url', ep.get('link', '')),
                                'title': ep.get('title', f'Episode {i + 1}'),
                                'locked': ep.get('is_lock',
                                                 ep.get('locked', False)),
                                'id': str(ep.get('id', '')),
                            })
                elif 'chapterList' in obj:
                    for i, ep in enumerate(obj['chapterList']):
                        if isinstance(ep, dict):
                            episodes.append({
                                'num': ep.get('index', ep.get('seq', i + 1)),
                                'url': ep.get('url', ep.get('link', '')),
                                'title': ep.get('title', f'Episode {i + 1}'),
                                'locked': ep.get('is_lock',
                                                 ep.get('locked', False)),
                                'id': str(ep.get('id', '')),
                            })

                for v in obj.values():
                    _search(v, depth + 1)
            elif isinstance(obj, list):
                for item in obj:
                    _search(item, depth + 1)

        _search(data)
        return episodes

    def _fetch_episodes_from_api(self, drama_id: str) -> List[Dict[str, Any]]:
        """Fetch episodes from the DramaBox API."""
        self._status(f'📡 Fetching episodes from API (ID: {drama_id})...')
        episodes = []

        # Try multiple API patterns
        api_patterns = [
            f'/api/v1/video/episode/list?dramaId={drama_id}',
            f'/api/v1/drama/detail?id={drama_id}',
            f'/api/v1/chapter/list?bookId={drama_id}',
        ]

        for endpoint in api_patterns:
            data = self._api_request(endpoint)
            if data and data.get('code') == 0:
                result = data.get('data', {})

                # Handle list format
                ep_list = result if isinstance(result, list) else result.get(
                    'episodes', result.get('chapterList',
                                          result.get('list', []))
                )

                if isinstance(ep_list, list) and ep_list:
                    for i, ep in enumerate(ep_list):
                        if isinstance(ep, dict):
                            episodes.append({
                                'num': ep.get('index', ep.get('seq',
                                              ep.get('number', i + 1))),
                                'url': ep.get('url', ep.get('link', '')),
                                'title': ep.get('title', f'Episode {i + 1}'),
                                'locked': bool(ep.get('is_lock',
                                                      ep.get('locked', 0))),
                                'id': str(ep.get('id', '')),
                            })
                    if episodes:
                        break

        return episodes

    def get_video_url(self, episode_url: str) -> Optional[Dict[str, Any]]:
        """
        Get the video stream URL for an episode.

        Returns dict with:
            - video_url: str (MPD or M3U8 URL)
            - video_type: str ('mpd' or 'm3u8')
            - license_url: str (Widevine license URL, if DRM)
            - is_drm: bool
            - pssh: str (PSSH init data, if available)
        """
        self._status(f'🎬 Extracting video URL...')
        logger.info('Getting video URL: %s', episode_url)

        resp = self._request(episode_url)
        if not resp:
            return None

        html = resp.text
        result = {
            'video_url': '',
            'video_type': '',
            'license_url': '',
            'is_drm': False,
            'pssh': '',
        }

        # Search in scripts for video data
        scripts = re.findall(r'<script[^>]*>(.*?)</script>', html, re.DOTALL)

        for script in scripts:
            # Pattern: MPD URL
            mpd_match = re.search(r'(https?://[^\s"\']+\.mpd[^\s"\']*)', script)
            if mpd_match:
                result['video_url'] = mpd_match.group(1)
                result['video_type'] = 'mpd'
                result['is_drm'] = True

            # Pattern: M3U8 URL
            m3u8_match = re.search(r'(https?://[^\s"\']+\.m3u8[^\s"\']*)', script)
            if m3u8_match and not result['video_url']:
                result['video_url'] = m3u8_match.group(1)
                result['video_type'] = 'm3u8'

            # Pattern: License URL
            lic_match = re.search(
                r'(?:license[_-]?(?:url|server)|widevine[_-]?(?:url|server))'
                r'\s*[=:]\s*["\']([^"\']+)["\']',
                script, re.I
            )
            if lic_match:
                result['license_url'] = lic_match.group(1)

            # Pattern: Video URL in JSON config
            config_match = re.search(
                r'(?:playUrl|videoUrl|video_url|streamUrl|src)\s*[=:]\s*["\']'
                r'(https?://[^"\']+)["\']',
                script, re.I
            )
            if config_match and not result['video_url']:
                url = config_match.group(1)
                if '.mpd' in url:
                    result['video_url'] = url
                    result['video_type'] = 'mpd'
                    result['is_drm'] = True
                elif '.m3u8' in url:
                    result['video_url'] = url
                    result['video_type'] = 'm3u8'
                else:
                    result['video_url'] = url
                    result['video_type'] = 'mp4'

            # PSSH
            pssh_match = re.search(
                r'(?:pssh|cenc:pssh|init[_-]?data)\s*[=:]\s*["\']([A-Za-z0-9+/=]+)["\']',
                script, re.I
            )
            if pssh_match:
                result['pssh'] = pssh_match.group(1)

        # Try API endpoint for video URL
        if not result['video_url']:
            result = self._get_video_from_api(episode_url, result)

        if result['video_url']:
            self._status(f'✅ Video URL found ({result["video_type"].upper()})')
        else:
            self._status('❌ Video URL not found')

        return result if result['video_url'] else None

    def _get_video_from_api(self, episode_url: str,
                            result: dict) -> dict:
        """Try to get video URL from API endpoint."""
        # Extract episode/chapter ID from URL
        ep_id_match = re.search(r'(\d{5,})', episode_url)
        if not ep_id_match:
            return result

        ep_id = ep_id_match.group(1)

        api_patterns = [
            f'/api/v1/video/episode/play?id={ep_id}',
            f'/api/v1/chapter/content?id={ep_id}',
            f'/api/v1/video/play?episodeId={ep_id}',
        ]

        for endpoint in api_patterns:
            data = self._api_request(endpoint)
            if data and data.get('code') == 0:
                play_data = data.get('data', {})

                video_url = play_data.get(
                    'playUrl', play_data.get(
                        'videoUrl', play_data.get(
                            'url', play_data.get('src', '')
                        )
                    )
                )

                if video_url:
                    result['video_url'] = video_url
                    if '.mpd' in video_url:
                        result['video_type'] = 'mpd'
                        result['is_drm'] = True
                    elif '.m3u8' in video_url:
                        result['video_type'] = 'm3u8'
                    else:
                        result['video_type'] = 'mp4'

                    result['license_url'] = play_data.get(
                        'licenseUrl', play_data.get('license_url', '')
                    )
                    result['pssh'] = play_data.get('pssh', '')
                    break

        return result

    def get_homepage_dramas(self, url: str = None) -> List[Dict[str, Any]]:
        """
        Fetch trending/homepage dramas.

        Returns list of dicts with: title, url, thumbnail, ep_count
        """
        url = url or f'{API_BASE}'
        self._status('📺 Loading homepage dramas...')

        dramas = []

        # Try API first
        api_data = self._api_request('/api/v1/drama/recommend')
        if api_data and api_data.get('code') == 0:
            for item in api_data.get('data', []):
                if isinstance(item, dict):
                    dramas.append({
                        'title': item.get('name', item.get('title', '')),
                        'url': item.get('url', ''),
                        'thumbnail': item.get('cover', item.get('image', '')),
                        'ep_count': item.get('episodeCount',
                                             item.get('chapterCount', '')),
                    })

        # Fallback: scrape HTML
        if not dramas:
            resp = self._request(url)
            if resp:
                dramas = self._parse_homepage(resp.text, url)

        # Deduplicate by URL, preferring entries with thumbnails/better titles
        seen = {}
        for d in dramas:
            d_url = d.get('url', '')
            if not d_url:
                continue
            d_url_norm = d_url.rstrip('/').lower()
            if d_url_norm not in seen:
                seen[d_url_norm] = d
            else:
                existing = seen[d_url_norm]
                # Prefer item with thumbnail
                if not existing.get('thumbnail') and d.get('thumbnail'):
                    existing['thumbnail'] = d['thumbnail']
                # Prefer item with non-empty/longer title
                if d.get('title') and (not existing.get('title') or len(d['title']) > len(existing['title'])):
                    existing['title'] = d['title']
                # Prefer item with episode count
                if not existing.get('ep_count') and d.get('ep_count'):
                    existing['ep_count'] = d['ep_count']
        dramas = list(seen.values())

        self._status(f'✅ Found {len(dramas)} dramas')
        return dramas

    def _parse_homepage(self, html: str, base_url: str) -> List[Dict[str, Any]]:
        """Parse homepage HTML for drama listings."""
        dramas = []

        # 1. Try __NEXT_DATA__ first (high fidelity JSON state containing all cover images)
        next_match = re.search(
            r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>',
            html, re.DOTALL
        )
        if next_match:
            try:
                data = json.loads(next_match.group(1))
                dramas = self._dig_dramas_from_next_data(data)
            except json.JSONDecodeError:
                pass

        # 2. Fallback: Scrape HTML using regex
        if not dramas:
            card_pattern = re.compile(
                r'<a[^>]+href="(/drama/[^"]+)"[^>]*>.*?'
                r'(?:<img[^>]+src="([^"]+)")?.*?'
                r'(?:<[^>]*class="[^"]*title[^"]*"[^>]*>([^<]+))?',
                re.DOTALL | re.I
            )

            for match in card_pattern.finditer(html):
                drama_url = urljoin(base_url, match.group(1))
                thumbnail = match.group(2) or ''
                title = match.group(3) or ''
                if title:
                    title = title.strip()

                if drama_url:
                    dramas.append({
                        'title': title or drama_url.split('/')[-1].replace('-', ' ').title(),
                        'url': drama_url,
                        'thumbnail': thumbnail,
                        'ep_count': '',
                    })

        return dramas

    def _dig_dramas_from_next_data(self, data: dict) -> List[Dict[str, Any]]:
        """Recursively search for drama listings in Next.js data."""
        dramas = []

        def _search(obj, depth=0):
            if depth > 8:
                return
            if isinstance(obj, dict):
                for key in ('dramaList', 'bookList', 'recommend',
                            'hotList', 'list', 'data', 'bigList', 'items'):
                    if key in obj and isinstance(obj[key], list):
                        for item in obj[key]:
                            if isinstance(item, dict) and any(
                                k in item for k in ('name', 'title', 'bookName')
                            ):
                                title = item.get('name', item.get('title', item.get('bookName', '')))
                                url = item.get('url', item.get('link', ''))
                                if not url:
                                    book_id = item.get('bookId', item.get('book_id', ''))
                                    slug = item.get('replacedBookName', item.get('bookNameLower', ''))
                                    if book_id and slug:
                                        url = f"https://www.dramabox.com/drama/{book_id}/{slug.lower()}"
                                
                                if url and not url.startswith('http'):
                                    url = urljoin("https://www.dramabox.com", url)
                                
                                dramas.append({
                                    'title': title,
                                    'url': url,
                                    'thumbnail': item.get('cover',
                                                          item.get('image',
                                                                   item.get('coverUrl', ''))),
                                    'ep_count': str(item.get('episodeCount',
                                                             item.get('chapterCount', ''))),
                                })
                for v in obj.values():
                    _search(v, depth + 1)
            elif isinstance(obj, list):
                for item in obj:
                    _search(item, depth + 1)

        _search(data)
        return dramas

    def scrape_video_links(self, drama_url: str,
                           progress_callback: Optional[Callable] = None
                           ) -> List[Dict[str, Any]]:
        """
        Scrape video links for all episodes of a drama.

        Returns list of dicts with: ep, video_url, source, is_locked
        """
        self._status('🔗 Scraping video links...')

        # First get drama info
        info = self.get_drama_info(drama_url)
        if not info or not info.get('episodes'):
            return []

        episodes = info['episodes']
        results = []
        total = len(episodes)

        for i, ep in enumerate(episodes):
            ep_url = ep.get('url', '')
            if not ep_url:
                results.append({
                    'ep': ep.get('num', i + 1),
                    'video_url': '',
                    'source': 'no_url',
                    'is_locked': ep.get('locked', False),
                })
                continue

            self._status(f'🔗 Scraping EP {ep.get("num", i + 1)}/{total}...')

            try:
                video_info = self.get_video_url(ep_url)
                results.append({
                    'ep': ep.get('num', i + 1),
                    'video_url': video_info['video_url'] if video_info else '',
                    'source': video_info.get('video_type', '') if video_info else 'failed',
                    'is_locked': ep.get('locked', False),
                })
            except Exception as e:
                logger.warning('Failed to scrape EP %s: %s', ep.get('num'), e)
                results.append({
                    'ep': ep.get('num', i + 1),
                    'video_url': '',
                    'source': 'error',
                    'is_locked': ep.get('locked', False),
                })

            if progress_callback:
                progress_callback(int((i + 1) / total * 100))

            # Small delay to avoid rate limiting
            time.sleep(0.5)

        return results
