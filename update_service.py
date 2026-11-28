"""
Update Service for Taikry-Movies VIP-AI Downloader.
Automatically checks for updates from a Telegram Channel (t.me/s/{channel})
or direct JSON URL, parses changelogs, and alerts users.
"""

import os
import re
import json
import logging
from html import unescape
from typing import Dict, Any, Optional, Tuple
from pathlib import Path
import requests

logger = logging.getLogger(__name__)

CURRENT_VERSION = "31.0.0"
DEFAULT_TELEGRAM_CHANNEL = "taikry_movies"  # Public Telegram channel username without @

def get_runtime_base_dir() -> Path:
    import sys
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent

def load_config() -> Dict[str, Any]:
    cfg_file = get_runtime_base_dir() / "config.json"
    if cfg_file.exists():
        try:
            return json.loads(cfg_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}

def save_config(cfg: Dict[str, Any]) -> None:
    cfg_file = get_runtime_base_dir() / "config.json"
    try:
        current = load_config()
        current.update(cfg)
        cfg_file.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        logger.error(f"Failed to save config: {exc}")

def parse_version_tuple(v_str: str) -> Tuple[int, ...]:
    """Parse a version string like 'v32.1.0' into (32, 1, 0) for accurate comparison."""
    if not v_str:
        return (0,)
    # Extract digit sequences
    parts = re.findall(r'\d+', v_str)
    return tuple(map(int, parts)) if parts else (0,)

def compare_versions(current: str, latest: str) -> bool:
    """Return True if latest is newer than current."""
    cur_t = parse_version_tuple(current)
    lat_t = parse_version_tuple(latest)
    return lat_t > cur_t

class UpdateService:
    def __init__(self):
        self.current_version = CURRENT_VERSION
        config = load_config()
        self.telegram_channel = config.get("telegram_update_channel", DEFAULT_TELEGRAM_CHANNEL).lstrip("@").strip()
        self.custom_update_url = config.get("custom_update_url", "").strip()

    def get_channel(self) -> str:
        config = load_config()
        return config.get("telegram_update_channel", self.telegram_channel).lstrip("@").strip()

    def set_channel(self, channel: str) -> str:
        clean = channel.lstrip("@").strip()
        self.telegram_channel = clean
        save_config({"telegram_update_channel": clean})
        return clean

    def check_for_updates(self) -> Dict[str, Any]:
        """
        Check for updates via:
        1. Telegram Channel web preview (https://t.me/s/{channel})
        2. Custom JSON URL if configured
        """
        # Check if Admin posted an update via Telegram Bot
        local_up = get_runtime_base_dir() / "latest_update.json"
        if local_up.exists():
            try:
                data = json.loads(local_up.read_text(encoding="utf-8"))
                latest_v = data.get("version", "")
                if compare_versions(self.current_version, latest_v):
                    return {
                        "success": True,
                        "has_update": True,
                        "current_version": self.current_version,
                        "latest_version": latest_v,
                        "title": f"Version {latest_v}",
                        "changelog": data.get("changelog", ""),
                        "download_url": data.get("download_url", f"https://t.me/{self.telegram_channel}"),
                        "force_update": data.get("force_update", False),
                        "channel": self.telegram_channel
                    }
            except Exception:
                pass

        # If custom URL configured, check that first
        if self.custom_update_url:
            res = self._check_custom_url(self.custom_update_url)
            if res.get("success"):
                return res

        channel = self.get_channel()
        if not channel:
            return {
                "success": False,
                "has_update": False,
                "current_version": self.current_version,
                "message": "Telegram channel is not configured."
            }

        return self._check_telegram_channel(channel)

    def _check_telegram_channel(self, channel: str) -> Dict[str, Any]:
        url = f"https://t.me/s/{channel}"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            )
        }
        try:
            resp = requests.get(url, headers=headers, timeout=12)
            if resp.status_code != 200:
                return {
                    "success": False,
                    "has_update": False,
                    "current_version": self.current_version,
                    "channel": channel,
                    "message": f"Telegram channel preview returned HTTP {resp.status_code}"
                }

            # Extract message blocks
            pattern = r'<div class="[^"]*tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>'
            raw_msgs = re.findall(pattern, resp.text, re.DOTALL)
            if not raw_msgs:
                return {
                    "success": True,
                    "has_update": False,
                    "current_version": self.current_version,
                    "channel": channel,
                    "message": "No messages found in Telegram channel."
                }

            # Search backwards from the latest message for an update post
            for raw in reversed(raw_msgs):
                clean = re.sub(r'<br\s*/?>', '\n', raw)
                clean = re.sub(r'<[^>]+>', '', clean)
                clean = unescape(clean).strip()

                parsed = self._parse_update_message(clean, channel)
                if parsed:
                    latest_version = parsed.get("version", "")
                    has_update = compare_versions(self.current_version, latest_version)
                    return {
                        "success": True,
                        "has_update": has_update,
                        "current_version": self.current_version,
                        "latest_version": latest_version,
                        "title": parsed.get("title", f"Version {latest_version}"),
                        "changelog": parsed.get("changelog", "No changelog provided."),
                        "download_url": parsed.get("download_url", f"https://t.me/{channel}"),
                        "force_update": parsed.get("force_update", False),
                        "channel": channel,
                        "date": parsed.get("date", "")
                    }

            return {
                "success": True,
                "has_update": False,
                "current_version": self.current_version,
                "channel": channel,
                "message": "No #UPDATE post found in channel."
            }

        except Exception as exc:
            logger.error(f"Error checking Telegram update: {exc}")
            return {
                "success": False,
                "has_update": False,
                "current_version": self.current_version,
                "channel": channel,
                "error": str(exc)
            }

    def _parse_update_message(self, text: str, channel: str) -> Optional[Dict[str, Any]]:
        """
        Parses an update post from Telegram message.
        Supports:
        1. JSON in message:
           #UPDATE
           {"version": "32.0.0", "download_url": "...", "changelog": "..."}

        2. Structured Key-Value:
           #UPDATE
           Version: 32.0.0
           Download: https://...
           Changelog:
           - Fixed Hongguo download
           - Added Telegram License
        """
        upper = text.upper()
        if "#UPDATE" not in upper and "VERSION:" not in upper and "UPDATE:" not in upper:
            return None

        # Check for JSON block
        json_match = re.search(r'\{[\s\S]*"version"[\s\S]*\}', text)
        if json_match:
            try:
                data = json.loads(json_match.group(0))
                if "version" in data:
                    if not data.get("download_url"):
                        data["download_url"] = f"https://t.me/{channel}"
                    return data
            except Exception:
                pass

        # Parse line-by-line
        version = ""
        download_url = ""
        changelog_lines = []
        is_changelog = False

        for line in text.splitlines():
            line_s = line.strip()
            if not line_s or line_s.startswith("#"):
                continue

            v_m = re.match(r'^(?:version|ver|v|កំណែ)\s*[:=]\s*(.+)$', line_s, re.IGNORECASE)
            if v_m:
                version = v_m.group(1).strip()
                is_changelog = False
                continue

            d_m = re.match(r'^(?:download|download_url|link|ទាញយក)\s*[:=]\s*(.+)$', line_s, re.IGNORECASE)
            if d_m:
                download_url = d_m.group(1).strip()
                is_changelog = False
                continue

            if re.match(r'^(?:changelog|changes|what\'s new|កំណត់ហេតុកែប្រែ)\s*[:=]?$', line_s, re.IGNORECASE):
                is_changelog = True
                continue

            if is_changelog:
                changelog_lines.append(line_s)

        if not version:
            # Fallback: find any 'vX.Y.Z' pattern
            v_any = re.search(r'\bv?(\d+\.\d+(?:\.\d+)?)\b', text)
            if v_any:
                version = v_any.group(1)

        if not download_url:
            # Extract first link in text
            u_m = re.search(r'https?://[^\s<>"]+', text)
            download_url = u_m.group(0) if u_m else f"https://t.me/{channel}"

        if not version:
            return None

        changelog = "\n".join(changelog_lines).strip()
        if not changelog:
            # Everything after version
            changelog = "កំណែអាប់ដេតថ្មី ជួសជុលបញ្ហា និងបង្កើនល្បឿនដំណើរការ។"

        return {
            "version": version,
            "download_url": download_url,
            "changelog": changelog,
            "force_update": "FORCE" in upper or "CRITICAL" in upper
        }

    def _check_custom_url(self, url: str) -> Dict[str, Any]:
        try:
            r = requests.get(url, timeout=10)
            if r.status_code == 200:
                data = r.json()
                latest_v = data.get("version", "")
                has_update = compare_versions(self.current_version, latest_v)
                return {
                    "success": True,
                    "has_update": has_update,
                    "current_version": self.current_version,
                    "latest_version": latest_v,
                    "title": data.get("title", f"Version {latest_v}"),
                    "changelog": data.get("changelog", ""),
                    "download_url": data.get("download_url", ""),
                    "force_update": data.get("force_update", False)
                }
        except Exception as exc:
            logger.error(f"Failed to check custom update URL: {exc}")
        return {"success": False}

update_service = UpdateService()
