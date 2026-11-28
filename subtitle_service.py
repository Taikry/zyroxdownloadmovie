import os
import re
import sys
import json
import time
import requests
import subprocess
from typing import List, Dict, Any, Optional, Callable
from pathlib import Path
from urllib.parse import quote

class SubtitleService:
    """
    Automated Subtitle Extraction, Batch Translation to Khmer & SRT/VTT Converter.
    Supports WeTV, iQIYI, DramaBox, YouTube, and local video files.
    """

    TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    }

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)

    def translate_batch(self, texts: List[str], target_lang: str = "km", source_lang: str = "auto") -> List[str]:
        """
        Translates a list of strings to target language using batch delimiter.
        """
        if not texts:
            return []

        delimiter = "\n\n=====\n\n"
        combined_text = delimiter.join([t.strip() if t.strip() else "." for t in texts])

        # Google Translate handles up to ~4500 chars safely per request
        if len(combined_text) > 4000:
            mid = len(texts) // 2
            left = self.translate_batch(texts[:mid], target_lang, source_lang)
            right = self.translate_batch(texts[mid:], target_lang, source_lang)
            return left + right

        try:
            params = {
                "client": "gtx",
                "sl": source_lang,
                "tl": target_lang,
                "dt": "t",
                "q": combined_text
            }
            resp = self.session.get(self.TRANSLATE_URL, params=params, timeout=12)
            if resp.status_code == 200:
                data = resp.json()
                translated_full = "".join([part[0] for part in data[0] if part and part[0]])
                parts = re.split(r'\s*=====\s*', translated_full)
                if len(parts) == len(texts):
                    return [p.strip() for p in parts]
                else:
                    # Fallback line-by-line if delimiter got mangled
                    res = []
                    for t in texts:
                        res.append(self.translate_single(t, target_lang, source_lang))
                    return res
        except Exception as e:
            print(f"[SubtitleService] Batch translate error: {e}")

        # Fallback individual translate
        return [self.translate_single(t, target_lang, source_lang) for t in texts]

    def translate_single(self, text: str, target_lang: str = "km", source_lang: str = "auto") -> str:
        """Translates a single line or short text string."""
        if not text or not text.strip():
            return text
        try:
            params = {
                "client": "gtx",
                "sl": source_lang,
                "tl": target_lang,
                "dt": "t",
                "q": text.strip()
            }
            resp = self.session.get(self.TRANSLATE_URL, params=params, timeout=8)
            if resp.status_code == 200:
                data = resp.json()
                return "".join([part[0] for part in data[0] if part and part[0]]).strip()
        except Exception:
            pass
        return text

    def parse_srt(self, srt_content: str) -> List[Dict[str, Any]]:
        """Parses SRT content into structured blocks."""
        # Normalize newlines
        content = srt_content.replace("\r\n", "\n").replace("\r", "\n").strip()
        blocks = re.split(r'\n\s*\n', content)
        parsed = []

        for block in blocks:
            lines = [l for l in block.strip().split("\n") if l.strip()]
            if len(lines) < 2:
                continue

            index_str = lines[0].strip()
            timecode = lines[1].strip()

            if "-->" not in timecode:
                # Malformed header fallback
                continue

            text_lines = lines[2:]
            text = " ".join([l.strip() for l in text_lines])

            parsed.append({
                "index": index_str,
                "timecode": timecode,
                "text": text
            })

        return parsed

    def translate_srt_content(
        self,
        srt_content: str,
        target_lang: str = "km",
        progress_callback: Optional[Callable[[float], None]] = None
    ) -> str:
        """Translates an entire SRT string into Khmer or target language."""
        blocks = self.parse_srt(srt_content)
        if not blocks:
            return srt_content

        total = len(blocks)
        batch_size = 25
        translated_blocks = []

        for i in range(0, total, batch_size):
            chunk = blocks[i:i + batch_size]
            texts = [b["text"] for b in chunk]
            translated_texts = self.translate_batch(texts, target_lang=target_lang)

            for idx, b in enumerate(chunk):
                translated_text = translated_texts[idx] if idx < len(translated_texts) else b["text"]
                translated_blocks.append({
                    "index": b["index"],
                    "timecode": b["timecode"],
                    "text": translated_text
                })

            if progress_callback:
                pct = min(100.0, round(((i + len(chunk)) / total) * 100, 1))
                progress_callback(pct)

        # Build output SRT
        out_lines = []
        for b in translated_blocks:
            out_lines.append(str(b["index"]))
            out_lines.append(b["timecode"])
            out_lines.append(b["text"])
            out_lines.append("")

        return "\n".join(out_lines).strip() + "\n"

    def translate_srt_file(
        self,
        input_srt_path: str,
        output_srt_path: str,
        target_lang: str = "km",
        progress_callback: Optional[Callable[[float], None]] = None
    ) -> bool:
        """Reads, translates, and writes SRT file to output path."""
        if not os.path.exists(input_srt_path):
            return False

        content = None
        for enc in ["utf-8", "utf-8-sig", "gbk", "big5", "latin1"]:
            try:
                with open(input_srt_path, "r", encoding=enc) as f:
                    content = f.read()
                break
            except Exception:
                continue

        if not content:
            return False

        translated_srt = self.translate_srt_content(content, target_lang=target_lang, progress_callback=progress_callback)
        os.makedirs(os.path.dirname(os.path.abspath(output_srt_path)), exist_ok=True)
        with open(output_srt_path, "w", encoding="utf-8") as f:
            f.write(translated_srt)

        # Also generate matching .vtt for browser preview
        vtt_path = re.sub(r'\.srt$', '.vtt', output_srt_path, flags=re.IGNORECASE)
        vtt_content = self.srt_to_vtt(translated_srt)
        with open(vtt_path, "w", encoding="utf-8") as f:
            f.write(vtt_content)

        return True

    @staticmethod
    def srt_to_vtt(srt_content: str) -> str:
        """Converts SRT syntax to WebVTT syntax."""
        # Replace 00:00:01,000 with 00:00:01.000
        vtt = re.sub(r'(\d{2}:\d{2}:\d{2}),(\d{3})', r'\1.\2', srt_content)
        return "WEBVTT\n\n" + vtt.strip() + "\n"

    def extract_subtitles_via_ytdlp(
        self,
        video_url: str,
        output_dir: str,
        base_name: str,
        preferred_langs: List[str] = None
    ) -> Dict[str, str]:
        """
        Extracts subtitles from video URL using yt-dlp.
        Returns dict: {lang_code: absolute_srt_path}
        """
        if preferred_langs is None:
            preferred_langs = ["en", "zh-cn", "zh-Hans", "zh-tw", "th", "vi", "id"]

        os.makedirs(output_dir, exist_ok=True)
        out_template = os.path.join(output_dir, f"{base_name}.%(ext)s")

        sub_files = {}

        # 1. First probe available subtitles
        try:
            langs_str = ",".join(preferred_langs)
            cmd = [
                "yt-dlp",
                "--no-update",
                "--skip-download",
                "--write-sub",
                "--sub-lang", langs_str,
                "--convert-subs", "srt",
                "-o", out_template,
                video_url
            ]
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            proc.communicate(timeout=60)
        except Exception as e:
            print(f"[SubtitleService] yt-dlp sub download exception: {e}")

        # Scan output_dir for created .srt files
        for fname in os.listdir(output_dir):
            if fname.startswith(base_name) and fname.endswith(".srt") and not fname.endswith(".km.srt"):
                parts = fname[:-4].split(".")
                lang = parts[-1] if len(parts) > 1 else "unknown"
                sub_files[lang] = os.path.join(output_dir, fname)

        return sub_files

    def auto_extract_and_translate(
        self,
        video_url: str,
        output_dir: str,
        base_name: str,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> Dict[str, Any]:
        """
        High-level orchestrator:
        1. Extracts official subtitles (English or Chinese).
        2. Automatically translates to Khmer (.km.srt and .km.vtt).
        3. Returns paths to original and Khmer subtitles.
        """
        if progress_callback:
            progress_callback({"status": "extracting", "message": "កំពុងទាញយក Subtitle ពី WeTV/iQIYI...", "percent": 15.0})

        subs = self.extract_subtitles_via_ytdlp(video_url, output_dir, base_name)
        if not subs:
            return {"success": False, "error": "No subtitles found on this stream"}

        # Prefer English, then Chinese for Khmer translation
        source_srt = None
        source_lang = "en"
        for lang in ["en", "zh-cn", "zh-Hans", "zh-tw", "th", "vi", "id"]:
            if lang in subs and os.path.exists(subs[lang]):
                source_srt = subs[lang]
                source_lang = lang
                break

        if not source_srt:
            # Pick first available
            source_lang, source_srt = next(iter(subs.items()))

        if progress_callback:
            progress_callback({"status": "translating", "message": f"កំពុងបកប្រែ Subtitle ({source_lang.upper()}) ទៅជាភាសាខ្មែរ...", "percent": 45.0})

        km_srt_path = os.path.join(output_dir, f"{base_name}.km.srt")
        km_vtt_path = os.path.join(output_dir, f"{base_name}.km.vtt")

        def on_trans_pct(pct):
            if progress_callback:
                progress_callback({
                    "status": "translating",
                    "message": f"កំពុងបកប្រែជាភាសាខ្មែរ ({pct:.0f}%)...",
                    "percent": 45.0 + (pct * 0.5)
                })

        ok = self.translate_srt_file(source_srt, km_srt_path, target_lang="km", progress_callback=on_trans_pct)
        if ok and os.path.exists(km_srt_path):
            if progress_callback:
                progress_callback({"status": "completed", "message": "បានបកប្រែ Subtitle ខ្មែរជោគជ័យ ១០០% ✓", "percent": 100.0})
            return {
                "success": True,
                "source_srt": source_srt,
                "source_lang": source_lang,
                "khmer_srt": km_srt_path,
                "khmer_vtt": km_vtt_path
            }

        return {"success": False, "error": "Khmer translation failed"}

    def embed_subtitle_to_mp4(self, mp4_path: str, srt_path: str, output_path: str = None) -> bool:
        """
        Muxes SRT soft-subtitles into MP4 container using ffmpeg.
        """
        if not os.path.exists(mp4_path) or not os.path.exists(srt_path):
            return False

        from downloader import get_ffmpeg_path
        ffmpeg_bin = get_ffmpeg_path()
        target_out = output_path or (mp4_path[:-4] + "_with_sub.mp4")

        cmd = [
            ffmpeg_bin,
            "-y",
            "-i", mp4_path,
            "-i", srt_path,
            "-c", "copy",
            "-c:s", "mov_text",
            "-metadata:s:s:0", "language=khm",
            "-metadata:s:s:0", "title=Khmer Subtitle",
            target_out
        ]

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            _, _ = proc.communicate(timeout=180)
            if proc.returncode == 0 and os.path.exists(target_out) and os.path.getsize(target_out) > 1024 * 50:
                if output_path is None:
                    # Replace original
                    temp_orig = mp4_path + ".bak"
                    os.replace(mp4_path, temp_orig)
                    os.replace(target_out, mp4_path)
                    try:
                        os.remove(temp_orig)
                    except Exception:
                        pass
                return True
        except Exception as e:
            print(f"[SubtitleService] embed exception: {e}")

        return False
