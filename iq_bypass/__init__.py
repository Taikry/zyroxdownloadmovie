import re
import os
import logging
import time
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional, Dict, List, Tuple
import requests

from .base import BypassResult, decode_url, extract_ep_id, is_locked
from .nextdata_bypass import NextDataBypass
from .jsonld_bypass import JsonLdBypass
from .script_bypass import ScriptBypass
from .api_bypass import ApiBypass
from .cache_bypass import CacheBypass
from .internal_bypass import InternalBypass

_log = logging.getLogger("iq.bypass")

PAGE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://www.iq.com/",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

VIDEO_WORKER_POOL = ThreadPoolExecutor(max_workers=4)
VIDEO_TTL = 300


def get_ffmpeg_path() -> str:
    local_ff = Path(__file__).resolve().parent.parent / "ffmpeg.exe"
    if local_ff.exists():
        return str(local_ff)
    return "ffmpeg"


class IQComBypassManager:
    def __init__(
        self,
        status_callback = None,
        cookies_file:  Optional[str]  = None,
        cookies:       Optional[Dict]  = None,
        output_dir:    str             = "downloads",
        quality:       str             = "1080p",
    ):
        self._report     = status_callback or print
        self._quality    = quality
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._session    = self._make_session(cookies, cookies_file)

        self.nextdata = NextDataBypass(self._report)
        self.jsonld   = JsonLdBypass(self._report)
        self.script   = ScriptBypass(self._report)
        self.api      = ApiBypass(self._report, self._session)
        self.cache    = CacheBypass(self._report)
        self.internal = InternalBypass(self._report, self._session)

        self._strategies = [
            self.internal,
            self.nextdata,
            self.jsonld,
            self.script,
            self.cache,
            self.api,
        ]

    def _safe_report(self, msg: str):
        try:
            self._report(msg)
        except UnicodeEncodeError:
            try:
                self._report(msg.encode("ascii", "replace").decode("ascii"))
            except Exception:
                pass
        except Exception:
            pass

    def get_stream_url(self, page_url: str) -> Optional[str]:
        try:
            html = self._fetch_page(page_url)
        except Exception as e:
            self._safe_report(f"Fetch failed: {e}")
            return None

        ep_id = extract_ep_id(page_url) or extract_ep_id(html)
        result = self._run_strategies(ep_id, html)
        if not result or not result.stream_url:
            self._safe_report(f"Bypass failed: {page_url}")
            return None

        self.cache.update(result)
        self._safe_report(
            f"Resolved ep={ep_id} quality={result.quality} source={result.source}"
        )
        return result.stream_url


    def download_episode(
        self,
        page_url: str,
        output:   Optional[str] = None,
    ) -> Optional[Path]:
        stream_url = self.get_stream_url(page_url)
        if not stream_url:
            return None

        ep_id = extract_ep_id(page_url)
        out_path = Path(output) if output else (
            self._output_dir / f"iq_{ep_id}_{int(time.time())}.mp4"
        )

        ok = self._ffmpeg_download(stream_url, out_path)
        return out_path if ok else None

    def get_episode_list(self, series_url: str) -> List[Dict]:
        html = self._fetch_page(series_url)
        episodes = []

        raw_list = self.nextdata.get_episode_list(html)
        if raw_list:
            for item in raw_list:
                ep_id = str(
                    item.get("episodeId")
                    or item.get("id")
                    or item.get("contentId", "")
                )
                title = item.get("name") or item.get("title") or f"EP{ep_id}"
                ep_url = item.get("pageUrl") or item.get("playUrl") or ""
                if not ep_url and ep_id:
                    ep_url = f"https://www.iq.com/play/{ep_id}"

                locked_flag = item.get("isLock") or item.get("is_lock") or False
                episodes.append({
                    "ep_id":  ep_id,
                    "title":  title,
                    "url":    ep_url,
                    "locked": bool(locked_flag),
                })
            self._report(f"📋 Found {len(episodes)} episodes via __NEXT_DATA__")
            return episodes

        for m in re.finditer(r'href="(https?://www\.iq\.com/play/[a-z0-9]+)"', html):
            url   = m.group(1)
            ep_id = extract_ep_id(url)
            if ep_id and not any(e["ep_id"] == ep_id for e in episodes):
                episodes.append({
                    "ep_id":  ep_id,
                    "title":  f"EP{ep_id}",
                    "url":    url,
                    "locked": False,
                })

        self._report(f"📋 Found {len(episodes)} episodes via page scan")
        return episodes

    def download_series(
        self,
        series_url: str,
        ep_range:   Optional[Tuple[int, int]] = None,
        workers:    int = 2,
    ) -> List[Dict]:
        episodes = self.get_episode_list(series_url)
        if not episodes:
            raise RuntimeError("No episodes found")

        if ep_range:
            s, e     = ep_range
            episodes = episodes[s - 1 : e]
            self._report(f"📌 Filtered to EP{s}–EP{e}: {len(episodes)} episodes")

        results = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(self._download_one, ep): ep
                for ep in episodes
            }
            for future in as_completed(futures):
                result = future.result()
                results.append(result)
                status = result["status"]
                ep_num = result.get("ep_id", "?")
                self._report(f"[series] EP{ep_num} status={status}")
                time.sleep(0.3)

        ok      = sum(1 for r in results if r["status"] == "ok")
        skipped = sum(1 for r in results if r["status"] == "skipped")
        failed  = [r for r in results if r["status"] == "error"]

        self._report(f"\n✅ DONE  ok={ok}  skipped={skipped}  failed={len(failed)}")
        for f in failed:
            self._report(f"  ✗ EP{f['ep_id']}: {f.get('error')}")

        return sorted(results, key=lambda x: x.get("ep_id", ""))

    def _download_one(self, ep: Dict) -> Dict:
        ep_id  = ep["ep_id"]
        title  = re.sub(r'[\\/:*?"<>|]', "_", ep.get("title", ep_id))
        output = self._output_dir / f"EP_{title}.mp4"

        if output.exists() and output.stat().st_size > 100 * 1024:
            return {"ep_id": ep_id, "title": title, "status": "skipped", "file": str(output)}

        try:
            path = self.download_episode(ep["url"], str(output))
            if path:
                return {"ep_id": ep_id, "title": title, "status": "ok", "file": str(path)}
            return {"ep_id": ep_id, "title": title, "status": "error", "error": "No stream URL"}
        except Exception as exc:
            return {"ep_id": ep_id, "title": title, "status": "error", "error": str(exc)}

    def _ffmpeg_download(self, stream_url: str, output: Path) -> bool:
        ffmpeg_bin = get_ffmpeg_path()
        cmd = [
            ffmpeg_bin, "-y",
            "-headers", "Referer: https://www.iq.com/\r\nOrigin: https://www.iq.com\r\n",
            "-i", stream_url,
            "-c", "copy",
            "-movflags", "+faststart",
            str(output),
        ]
        try:
            result = subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            ok = result.returncode == 0
            if ok:
                self._report(f"💾 Saved: {output.name}")
            else:
                self._report(f"❌ ffmpeg failed: {output.name}")
            return ok
        except Exception as e:
            self._report(f"❌ ffmpeg error: {e}")
            return False

    def _run_strategies(self, ep_id: str, html: str) -> Optional[BypassResult]:
        for strategy in self._strategies:
            try:
                result = strategy.attempt(ep_id, html)
                if result and result.is_valid:
                    _log.debug(
                        f"[Manager] strategy={strategy.name} "
                        f"ep={ep_id} quality={result.quality}"
                    )
                    return result
            except Exception as e:
                _log.debug(f"[Manager] {strategy.name} error: {e}")
        return None

    def _fetch_page(self, url: str) -> str:
        clean_url = url
        if "iq.com" in clean_url and "lang=" not in clean_url:
            clean_url = clean_url + ("&lang=en_us" if "?" in clean_url else "?lang=en_us")
        r = self._session.get(clean_url, timeout=20)
        r.raise_for_status()
        return r.text

    def _make_session(
        self,
        cookies:      Optional[Dict],
        cookies_file: Optional[str],
    ) -> requests.Session:
        s = requests.Session()
        s.headers.update(PAGE_HEADERS)
        s.cookies.set("lang", "en_us", domain=".iq.com")
        if cookies:
            s.cookies.update(cookies)
        elif cookies_file:
            self._load_cookies(s, cookies_file)
        return s


    def _load_cookies(self, session: requests.Session, path: str):
        loaded = 0
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = line.split("\t")
                    if len(parts) >= 7:
                        domain, _, p, _, _, name, value = parts[:7]
                        session.cookies.set(name, value, domain=domain, path=p)
                        loaded += 1
            _log.debug(f"[Manager] {loaded} cookies loaded from {path}")
        except FileNotFoundError:
            _log.warning(f"[Manager] cookies file not found: {path}")
        except Exception as e:
            _log.warning(f"[Manager] cookie error: {e}")