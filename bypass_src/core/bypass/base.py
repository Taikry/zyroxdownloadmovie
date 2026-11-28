import re
import json
import logging
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

_log = logging.getLogger("dramabox.bypass")

@dataclass
class BypassResult:
    """Holds the extracted auth + bookPath needed to build a segment URL."""
    auth_params: str = ""
    book_path: str = ""
    source: str = ""
    chapter_suffix: str = "2"
    host: str = ""

    @property
    def is_valid(self) -> bool:
        return bool(self.auth_params and self.book_path)

def extract_host(cdn_url: str) -> str:
    """Extract the scheme + netloc from a CDN URL."""
    try:
        parsed = urlparse(cdn_url)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
    except Exception:
        pass
    return ""

def decode_url(url: str) -> str:
    """Decode unicode escapes like \\u0026 → & that appear in JSON-embedded URLs."""
    try:
        return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), url)
    except Exception:
        return url

def extract_auth(url: str) -> str:
    """Extract query-string auth params from a signed CDN URL."""
    m = re.search(r"\?(.+)$", url)
    return m.group(1) if m else ""

def extract_book_path(cdn_url: str) -> Optional[str]:
    """Extract the bookPath from a CDN URL."""
    try:
        parsed = urlparse(cdn_url)
        parts = parsed.path.strip("/").split("/")
        ch_idx = None
        for i, part in enumerate(parts):
            if re.match(r"\d{6,}_\d+$", part):
                ch_idx = i
                break
        if ch_idx is not None and ch_idx >= 2:
            return "/".join(parts[1:ch_idx])
    except Exception:
        pass
    return None

def extract_chapter_suffix(cdn_url: str) -> str:
    """Extract the numeric suffix from a CDN chapter directory."""
    try:
        parsed = urlparse(cdn_url)
        parts = parsed.path.strip("/").split("/")
        for part in parts:
            m = re.match(r"\d{6,}_(\d+)$", part)
            if m:
                return m.group(1)
    except Exception:
        pass
    return "2"

class BaseBypass:
    """Base class for all bypass strategies."""
    name: str = "BaseBypass"

    def __init__(self, status_callback=None):
        self._report = status_callback if status_callback else (lambda msg: None)

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        raise NotImplementedError()

    def _log_debug(self, msg: str):
        _log.debug(f"[{self.name}] {msg}")

    def _log_status(self, msg: str):
        self._report(msg)
        _log.debug(f"[{self.name}] {msg}")
