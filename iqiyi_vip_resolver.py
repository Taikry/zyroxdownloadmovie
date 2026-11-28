# language: Python 3, target: iQIYI VIP episode resolver (no cookies, no VIP account)
# Resolves VIP-locked iQIYI streams via public parser/jiexi APIs and embedded-player scraping.

import re
import json
import time
import html as html_module
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional, Dict, Any, List, Callable
from urllib.parse import quote, urljoin, unquote, urlparse
import requests


def _is_valid_stream(url: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    u = url.lower().strip()
    if any(ext in u for ext in [".jpg", ".jpeg", ".png", ".webp", ".gif", ".css", ".js"]):
        return False
    if "/play/" in u or "/album/" in u or u.endswith(".html") or "/v_" in u:
        return False
    return ".m3u8" in u or ".mp4" in u or "tmts" in u or "dash" in u or "m3utx" in u


def _decode_obfuscated_url(raw: str) -> str:
    s = raw.strip()
    s = html_module.unescape(s)
    s = s.replace(r"\/", "/").replace(r"\u002F", "/")
    try:
        if s.startswith("http%3A") or s.startswith("https%3A"):
            s = unquote(s)
    except Exception:
        pass
    if s.startswith("//"):
        s = "https:" + s
    return s


class IQIYIVipResolver:
    """
    Resolve iQIYI VIP episodes without cookies or VIP account.
    Strategy: public jiexi/parser APIs + embedded iframe extraction.
    """

    BASE_HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://www.iqiyi.com/",
    }

    # Public VIP video parser/jiexi endpoints. Many are transient; the resolver races them.
    PARSER_APIS: List[str] = [
        # Tier-1: typically fast and reliable
        "https://jx.xmflv.com/?url=",
        "https://jx.jsonplayer.com/player/?url=",
        "https://api.qianqi.net/vip/?url=",
        "https://bd.jx.cn/?url=",
        "https://jx.aidouer.net/?url=",
        "https://jx.m3u8.tv/jiexi/?url=",
        "https://dmjx.m3u8.tv/?url=",
        "https://jx.yangtu.top/?url=",
        "https://okjx.cc/?url=",
        "https://api.jiexi.la/?url=",
        # Tier-2
        "https://jx.202617.xyz/tv.php?url=",
        "https://bfq.txnp.cn/player?url=",
        "https://free.maccms.xyz/?url=",
        "https://jx.hls.one/?url=",
        "https://www.8090g.cn/jiexi/?url=",
        "https://jx.2s0.cn/player/?url=",
        "https://svip.bljiex.cc/?v=",
        "https://z1.im1907.top/?jx=",
        "https://jx.qqwtt.com/?url=",
        "https://www.ckplayer.vip/jiexi/?url=",
        "https://www.pangujiexi.com/jiexi/?url=",
        "https://www.playm3u8.cn/jiexi.php?url=",
        "https://www.yemu.xyz/?url=",
        "https://yparse.ik9.cc/index.php?url=",
        "https://jx.we-vip.com/?url=",
        "https://vip.mpos.ren/v/?url=",
        "https://www.ckmov.com/?url=",
        "https://jx.playerjy.com/?url=",
        "https://jx.yparse.com/index.php?url=",
        "https://jx.iztyy.com/Bei/?url=",
        "https://www.8090.la/8090/?url=",
        "https://jx.973973.xyz/?url=",
        "https://jx.wzslro.cn/?url=",
        "https://jx.bozrc.com:4433/?url=",
        "https://vip.parwix.com:4433/player/?url=",
        "https://jx.rdhk.net/?v=",
        "https://www.gai4.com/?url=",
        "https://jx.m3u8.tv:99/jiexi/?url=",
        # Additional endpoints
        "https://jx.quankan.app/?url=",
        "https://jx.ckmov.net/?url=",
        "https://jx.do1do.cn/?url=",
        "https://jx.xmflv.cc/?url=",
        "https://jx.yinfans.com/?url=",
        "https://jx.nxflv.com/?url=",
        "https://jx.fdyy.top/?url=",
        "https://vip.1080pzy.com/jx/?url=",
    ]

    STREAM_PATTERNS = [
        r'(?:"|\')(?:url|src|video|m3u8|mp4|playurl|playUrl|contentUrl|videoUrl)["\']?\s*[:=]\s*["\'](https?://[^"\']+\.(?:m3u8|mp4)[^"\']*)["\']',
        r'(https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*)',
        r'<source[^>]+src=["\'](https?://[^"\']+)["\']',
        r'src\s*=\s*["\'](https?://[^"\']+\.(?:m3u8|mp4))["\']',
        r'"(https?://cache[^"]+\.m3u8[^"]*)"',
        r'"(https?://[^"]*iqiyi[^"]*\.m3u8[^"]*)"',
        r'["\'](https?://[^"\']+api[^"\']*m3u8[^"\']*)["\']',
    ]

    IFRAME_PATTERNS = [
        r'<iframe[^>]+src=["\']([^"\']+)["\']',
        r'<iframe[^>]+data-src=["\']([^"\']+)["\']',
        r'iframe\s*src\s*=\s*["\']([^"\']+)["\']',
    ]

    def __init__(self, session: Optional[requests.Session] = None, status_callback: Optional[Callable[[str], None]] = None):
        self.session = session or requests.Session()
        self.session.headers.update(self.BASE_HEADERS)
        self._report = status_callback or (lambda msg: None)

    def _safe_report(self, msg: str):
        try:
            self._report(msg)
        except Exception:
            pass

    def resolve(self, page_url: str, timeout: float = 5.0, workers: int = 15) -> Optional[str]:
        """
        Race public parser APIs and embedded iframe sources to find a playable stream.
        Returns the first valid m3u8/mp4 URL, or None.
        """
        if not page_url or not page_url.startswith("http"):
            return None

        self._safe_report(f"[VIP] resolving without account: {page_url[:80]}...")

        # 1) Direct parser API race (all APIs, higher concurrency)
        stream = self._race_parsers(page_url, timeout=timeout, workers=workers)
        if stream:
            self._safe_report(f"[VIP] parser resolved: {stream[:80]}...")
            return stream

        # 2) Try to find an embedded player/iframe and scrape its stream
        stream = self._resolve_via_iframes(page_url, timeout=timeout)
        if stream:
            self._safe_report(f"[VIP] iframe resolved: {stream[:80]}...")
            return stream

        self._safe_report("[VIP] all public resolvers failed")
        return None

    def _race_parsers(self, page_url: str, timeout: float, workers: int) -> Optional[str]:
        normalized_url = page_url.replace("http://", "https://") if page_url.startswith("http://") else page_url

        def try_one(api: str) -> Optional[str]:
            for target_u in (normalized_url, page_url):
                target = api + quote(target_u, safe="")
                try:
                    r = self.session.get(target, timeout=timeout, allow_redirects=True)
                    if r.status_code in (200, 302, 301):
                        extracted = self._extract_stream(r.text, r.url)
                        if extracted and _is_valid_stream(extracted):
                            return extracted
                        if "#EXTM3U" in r.text[:500]:
                            return r.url if _is_valid_stream(r.url) else target

                        # Follow sub-iframes inside parser output
                        for m in re.finditer(r'<iframe[^>]+src=["\']([^"\']+)["\']', r.text, re.I):
                            sub_src = m.group(1).strip()
                            if sub_src.startswith("javascript:") or sub_src.startswith("about:"):
                                continue
                            sub_url = urljoin(r.url, sub_src)
                            try:
                                sub_r = self.session.get(sub_url, headers={"Referer": r.url}, timeout=timeout)
                                if sub_r.status_code == 200:
                                    sub_ext = self._extract_stream(sub_r.text, sub_r.url)
                                    if sub_ext and _is_valid_stream(sub_ext):
                                        return sub_ext
                                    if "#EXTM3U" in sub_r.text[:500]:
                                        return sub_r.url
                            except Exception:
                                pass
                except Exception:
                    pass
            return None

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(try_one, api): api for api in self.PARSER_APIS}
            for future in as_completed(futures):
                try:
                    result = future.result()
                    if result:
                        # Cancel remaining futures eagerly on first success
                        for f in futures:
                            f.cancel()
                        return result
                except Exception:
                    pass
        return None

    def _resolve_via_iframes(self, page_url: str, timeout: float) -> Optional[str]:
        try:
            r = self.session.get(page_url, timeout=timeout)
            if r.status_code != 200:
                return None
            html = r.text

            # Collect iframe candidates
            candidates: List[str] = []
            for pat in self.IFRAME_PATTERNS:
                for m in re.finditer(pat, html, re.IGNORECASE):
                    src = m.group(1).strip()
                    if src.startswith("javascript:") or src.startswith("about:"):
                        continue
                    candidates.append(urljoin(r.url, src))

            # Also look for raw player URLs in script tags
            for raw in re.findall(r'["\'](https?://[^"\']+player[^"\']*\?[^"\']*)["\']', html, re.IGNORECASE):
                candidates.append(urljoin(r.url, raw))

            seen = set()
            for ifr_url in candidates:
                if ifr_url in seen:
                    continue
                seen.add(ifr_url)
                try:
                    sub = self.session.get(ifr_url, headers={"Referer": r.url}, timeout=timeout)
                    if sub.status_code == 200:
                        extracted = self._extract_stream(sub.text, sub.url)
                        if extracted and _is_valid_stream(extracted):
                            return extracted
                except Exception:
                    continue
        except Exception:
            pass
        return None

    def _extract_stream(self, text: str, base_url: str = "") -> Optional[str]:
        # 1) Regex patterns
        for pattern in self.STREAM_PATTERNS:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                url = _decode_obfuscated_url(m.group(1))
                if _is_valid_stream(url):
                    if not url.startswith("http") and base_url:
                        url = urljoin(base_url, url)
                    return url

        # 2) JSON blobs
        for blob in re.finditer(r'\{.{20,12000}?\}', text, re.DOTALL):
            try:
                parsed = json.loads(blob.group(0))
                for key in ("url", "src", "m3u8", "mp4", "video", "playUrl", "playurl", "contentUrl", "videoUrl", "realurl", "file"):
                    val = parsed.get(key)
                    if isinstance(val, str):
                        url = _decode_obfuscated_url(val)
                        if _is_valid_stream(url):
                            if not url.startswith("http") and base_url:
                                url = urljoin(base_url, url)
                            return url
            except Exception:
                continue

        # 3) URL decode any encoded m3u8/mp4 strings
        for encoded in re.findall(r'(https?%3A%2F%2F[^\s"\'<>]+)', text):
            try:
                url = unquote(encoded)
                if _is_valid_stream(url):
                    return url
            except Exception:
                continue

        return None

    def is_vip_episode(self, episode_info: Dict[str, Any]) -> bool:
        """Heuristic to detect VIP/locked episodes from episode metadata."""
        if not isinstance(episode_info, dict):
            return False
        flags = (
            episode_info.get("is_vip")
            or episode_info.get("payMark")
            or episode_info.get("isVip")
            or episode_info.get("locked")
            or episode_info.get("isLock")
            or episode_info.get("is_lock")
        )
        if flags:
            return True
        # Sometimes VIP status is only visible from title/subtitle markers
        title = str(episode_info.get("title", ""))
        return "VIP" in title.upper() or "付费" in title or "វីអាយភី" in title


# ─── Convenience wrapper for CLI/test ───────────────────────────────────────

def resolve_vip_stream(page_url: str, status_callback: Optional[Callable[[str], None]] = None) -> Optional[str]:
    resolver = IQIYIVipResolver(status_callback=status_callback)
    return resolver.resolve(page_url)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python iqiyi_vip_resolver.py <iQIYI_URL>")
        sys.exit(1)
    url = sys.argv[1]
    found = resolve_vip_stream(url, status_callback=print)
    if found:
        print(f"\nSTREAM: {found}")
    else:
        print("\nNo stream found.")
