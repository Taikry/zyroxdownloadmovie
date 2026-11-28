import re
import json
import logging
import requests
from typing import Optional, List, Dict, Any
from .base import BaseBypass, BypassResult, decode_url, extract_auth, extract_book_path, extract_chapter_suffix, extract_host

_log = logging.getLogger('dramabox.bypass')

class ApiBypass(BaseBypass):
    """Fetch auth + bookPath via Next.js data API route."""
    name = 'API'

    def __init__(self, status_callback=None):
        super().__init__(status_callback)
        self._build_id = ''
        self._session = requests.Session()
        self._session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'application/json',
            'Accept-Language': 'en-US,en;q=0.9',
            'Referer': 'https://www.dramabox.com/'
        })

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        try:
            build_id = self._extract_build_id(html)
            if not build_id:
                self._log_debug('No buildId found in HTML')
                return None
            page_path = self._extract_page_path(html, ep_id)
            if not page_path:
                self._log_debug('Could not determine page path for API call')
                return None
            api_url = f'https://www.dramabox.com/_next/data/{build_id}/{page_path}.json'
            self._log_debug(f'Calling API: {api_url[:120]}')
            resp = self._session.get(api_url, timeout=15)
            if resp.status_code != 200:
                self._log_debug(f'API returned {resp.status_code}')
                return None
            
            data = resp.json()
            auth_params = ''
            book_path = ''
            chapter_suffix = '2'
            host = ''
            raw_json = json.dumps(data)
            
            # 1. Search in m3u8Url
            all_m3u8 = re.findall(r'"m3u8Url"\s*:\s*"([^"]+)"', raw_json)
            for raw in all_m3u8:
                decoded = decode_url(raw)
                if '15s' in decoded.lower():
                    continue
                if not auth_params:
                    auth_params = extract_auth(decoded)
                if not book_path:
                    book_path = extract_book_path(decoded)
                    if book_path:
                        chapter_suffix = extract_chapter_suffix(decoded)
                if not host:
                    host = extract_host(decoded)

            # 2. Fallback to contentUrl
            if not auth_params or not book_path:
                all_content = re.findall(r'"contentUrl"\s*:\s*"([^"]+)"', raw_json)
                for raw in all_content:
                    decoded = decode_url(raw)
                    if '15s' in decoded.lower():
                        continue
                    if not auth_params:
                        auth_params = extract_auth(decoded)
                    if not book_path:
                        book_path = extract_book_path(decoded)
                        if book_path:
                            chapter_suffix = extract_chapter_suffix(decoded)
                    if not host:
                        host = extract_host(decoded)

            # 3. Fallback to mp4
            if not auth_params or not book_path:
                all_mp4 = re.findall(r'"mp4"\s*:\s*"([^"]+)"', raw_json)
                for raw in all_mp4:
                    decoded = decode_url(raw)
                    if '15s' in decoded.lower():
                        continue
                    if not auth_params:
                        auth_params = extract_auth(decoded)
                    if not book_path:
                        book_path = extract_book_path(decoded)
                        if book_path:
                            chapter_suffix = extract_chapter_suffix(decoded)
                    if not host:
                        host = extract_host(decoded)

            if auth_params and book_path:
                self._log_status(f"🔑 [API] Fresh tokens: auth={'YES' if auth_params else 'NO'}, bookPath={'YES' if book_path else 'NO'}")
                return BypassResult(auth_params, book_path, self.name, chapter_suffix, host)
        except Exception as e:
            self._log_debug(f'Request/JSON parse error: {e}')
        return None

    def get_fresh_video_url(self, ep_id: str, html: str) -> Optional[str]:
        try:
            build_id = self._extract_build_id(html)
            if not build_id:
                return None
            page_path = self._extract_page_path(html, ep_id)
            if not page_path:
                return None
            api_url = f'https://www.dramabox.com/_next/data/{build_id}/{page_path}.json'
            resp = self._session.get(api_url, timeout=15)
            if resp.status_code != 200:
                return None
            data = resp.json()
            raw_json = json.dumps(data)
            for raw in re.findall(r'"m3u8Url"\s*:\s*"([^"]+)"', raw_json):
                decoded = decode_url(raw)
                if ep_id in decoded and '15s' not in decoded.lower():
                    return decoded
            
            page_props = data.get('pageProps', {})
            chapter_list = page_props.get('chapterList', [])
            for ch in chapter_list:
                if str(ch.get('id', '')) == ep_id:
                    mp4 = ch.get('mp4', '')
                    if mp4 and '15s' not in mp4.lower():
                        return decode_url(mp4)
        except Exception as e:
            self._log_debug(f'get_fresh_video_url error: {e}')
        return None

    def get_chapter_list(self, html: str) -> List[Dict[str, Any]]:
        try:
            build_id = self._extract_build_id(html)
            if not build_id:
                return []
            page_path = self._extract_page_path(html, '')
            if not page_path:
                return []
            api_url = f'https://www.dramabox.com/_next/data/{build_id}/{page_path}.json'
            resp = self._session.get(api_url, timeout=15)
            if resp.status_code != 200:
                return []
            data = resp.json()
            return data.get('pageProps', {}).get('chapterList', [])
        except Exception:
            return []

    def _extract_build_id(self, html: str) -> str:
        if self._build_id:
            return self._build_id
        m = re.search(r'"buildId"\s*:\s*"([^"]+)"', html)
        if m:
            self._build_id = m.group(1)
            return self._build_id
        m2 = re.search(r'/_next/static/([^/]+)/_', html)
        if m2:
            self._build_id = m2.group(1)
            return self._build_id
        return ''

    def _extract_page_path(self, html: str, ep_id: str) -> str:
        for pattern in (r'<link[^>]+rel="canonical"[^>]+href="[^"]*?/([^"]*?)"', r'<meta[^>]+property="og:url"[^>]+content="[^"]*?/([^"]*?)"'):
            m = re.search(pattern, html, re.IGNORECASE)
            if m:
                path = m.group(1)
                if 'video/' in path or 'ep/' in path:
                    vm = re.search(r'((?:video|ep)/[^?#]+)', path)
                    if vm:
                        return vm.group(1)
        
        nd = re.search(r'__NEXT_DATA__[^>]*>(.*?)</script>', html, re.DOTALL)
        if nd:
            try:
                nd_data = json.loads(nd.group(1))
                props = nd_data.get('props', {}).get('pageProps', {})
                book_info = props.get('bookInfo', {})
                chapter_id = ep_id
                if book_info:
                    book_id = book_info.get('bookId', '')
                    slug = book_info.get('bookNameLower', '')
                    if book_id and slug:
                        chapter_list = props.get('chapterList', [])
                        ep_num = 1
                        for idx, ch in enumerate(chapter_list):
                            if str(ch.get('id', '')) == str(chapter_id):
                                ep_num = idx + 1
                                break
                        slug_cap = slug[0].upper() + slug[1:] if slug else slug
                        if not chapter_id and chapter_list:
                            chapter_id = chapter_list[0].get('id', '')
                        return f'video/{book_id}_{slug_cap}/{chapter_id}_Episode-{ep_num}'
            except Exception as e:
                self._log_debug(f'Error parsing __NEXT_DATA__ for path: {e}')
                
        m = re.search(r'href="[^"]*/((?:video|ep)/[^"]+_Episode-\d+)', html, re.IGNORECASE)
        if m:
            return m.group(1)
        return ''
