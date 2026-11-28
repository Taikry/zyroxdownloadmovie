import re
import logging
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

_log = logging.getLogger("iq.bypass")

@dataclass
class BypassResult:
    stream_url:  str  = ""
    auth_params: str  = ""
    ep_id:       str  = ""
    quality:     str  = "720p"
    source:      str  = ""
    is_hls:      bool = True

    @property
    def is_valid(self) -> bool:
        return bool(self.stream_url)


def decode_url(url: str) -> str:
    try:
        return re.sub(
            r"\\u([0-9a-fA-F]{4})",
            lambda m: chr(int(m.group(1), 16)),
            url
        )
    except Exception:
        return url


def extract_auth(url: str) -> str:
    m = re.search(r"\?(.+)$", url)
    return m.group(1) if m else ""


def is_valid_stream(url: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    u = url.lower().strip()
    if any(ext in u for ext in [".jpg", ".jpeg", ".png", ".webp", ".gif", ".css", ".js"]):
        return False
    if "/play/" in u or "/album/" in u or u.endswith(".html") or "/v_" in u:
        return False
    return ".m3u8" in u or ".mp4" in u or "tmts" in u or "dash" in u or "m3utx" in u


def extract_ep_id(url_or_html: str) -> str:
    for pat in [
        r'/play/[a-zA-Z0-9_-]+-([a-zA-Z0-9]+)',
        r'/play/([a-zA-Z0-9]+)',
        r'/v_([a-zA-Z0-9]+)\.html',
        r'"episodeId"\s*:\s*"([a-zA-Z0-9]+)"',
        r'"contentId"\s*:\s*"([a-zA-Z0-9]+)"',
        r'[?&]ep_id=([a-zA-Z0-9]+)',
        r'[?&]tvid=([a-zA-Z0-9]+)',
    ]:
        m = re.search(pat, url_or_html)
        if m:
            return m.group(1)
    return ""


def is_locked(url: str) -> bool:
    if not is_valid_stream(url):
        return True
    return "15s" in url.lower() or "preview" in url.lower()


def detect_quality(url: str) -> str:
    u = url.lower()
    if "4k" in u or "2160" in u:
        return "4k"
    if "1080" in u:
        return "1080p"
    if "720" in u:
        return "720p"
    if "480" in u:
        return "480p"
    if "270" in u:
        return "270p"
    return "unknown"


class BaseBypass:
    name: str = "Base"

    def __init__(self, status_callback=None):
        self._report = status_callback or (lambda msg: None)

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        raise NotImplementedError

    def _log_debug(self, msg: str):
        _log.debug(f"[{self.name}] {msg}")

    def _log_status(self, msg: str):
        try:
            self._report(msg)
        except UnicodeEncodeError:
            try:
                self._report(msg.encode("ascii", "replace").decode("ascii"))
            except Exception:
                pass
        except Exception:
            pass
        _log.debug(f"[{self.name}] {msg}")

