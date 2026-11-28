import re
import json
from typing import Optional, Dict
from .base import BaseBypass, BypassResult, decode_url, extract_ep_id, is_locked, detect_quality, extract_auth


class JsonLdBypass(BaseBypass):
    name = "JSON-LD"

    def attempt(self, ep_id: str, html: str) -> Optional[BypassResult]:
        schema = self._extract_schema(html)
        if not schema:
            self._log_debug("No JSON-LD VideoObject found")
            return None

        raw_url = schema.get("contentUrl", "")
        if not raw_url:
            self._log_debug("contentUrl missing")
            return None

        url = decode_url(raw_url)
        if is_locked(url):
            self._log_debug("contentUrl is 15s preview")
            return None

        self._log_status("🔑 [JSON-LD] contentUrl extracted")
        return BypassResult(
            stream_url  = url,
            auth_params = extract_auth(url),
            ep_id       = ep_id or extract_ep_id(url),
            quality     = detect_quality(url),
            source      = self.name,
            is_hls      = ".m3u8" in url,
        )

    def detect_locked(self, html: str) -> bool:
        schema = self._extract_schema(html)
        if not schema:
            return False
        duration = schema.get("duration", "").upper()
        content  = schema.get("contentUrl", "")
        return duration == "PT15S" or "15s" in content.lower()

    def get_metadata(self, html: str) -> Dict:
        schema = self._extract_schema(html) or {}
        return {
            "title":     schema.get("name", ""),
            "thumbnail": schema.get("thumbnailUrl", ""),
            "duration":  schema.get("duration", ""),
            "upload":    schema.get("uploadDate", ""),
        }

    def _extract_schema(self, html: str) -> Optional[Dict]:
        for m in re.finditer(
            r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
            html, re.DOTALL
        ):
            try:
                obj = json.loads(m.group(1))
                if isinstance(obj, list):
                    obj = next(
                        (x for x in obj if x.get("@type") == "VideoObject"),
                        {}
                    )
                if obj.get("@type") == "VideoObject" or "contentUrl" in obj:
                    return obj
            except Exception:
                continue
        return None
