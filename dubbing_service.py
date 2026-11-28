import os
import re
import sys
import json
import time
import asyncio
import subprocess
from typing import List, Dict, Any, Optional, Callable
from pathlib import Path

class DubbingService:
    """
    Automated Khmer AI Dubbing & Voiceover Engine (Text-to-Speech + Audio Ducking + Dual Audio Muxer).
    Uses Microsoft Azure/Edge Neural Voices (Sreymom & Piseth) for fluent Khmer speech.
    """

    VOICES = {
        "female": {
            "id": "km-KH-SreymomNeural",
            "name": "ស្រី (Sreymom - ពិរោះ រលូន)",
            "gender": "Female"
        },
        "male": {
            "id": "km-KH-PisethNeural",
            "name": "ប្រុស (Piseth - រឹងមាំ ថ្លៃថ្នូរ)",
            "gender": "Male"
        }
    }

    def __init__(self):
        try:
            from downloader import get_ffmpeg_path
            self.ffmpeg_bin = get_ffmpeg_path()
        except Exception:
            self.ffmpeg_bin = "ffmpeg"

    @classmethod
    def get_available_voices(cls) -> List[Dict[str, str]]:
        return [
            {"key": k, "id": v["id"], "name": v["name"], "gender": v["gender"]}
            for k, v in cls.VOICES.items()
        ]

    @staticmethod
    def timecode_to_ms(tc: str) -> int:
        """Converts '00:01:30,340' or '00:01:30.340' to milliseconds."""
        tc = tc.strip().replace(",", ".")
        parts = tc.split(":")
        if len(parts) != 3:
            return 0
        h = int(parts[0])
        m = int(parts[1])
        s_parts = parts[2].split(".")
        s = int(s_parts[0])
        ms = int(s_parts[1]) if len(s_parts) > 1 else 0
        if len(s_parts) > 1 and len(s_parts[1]) == 2:
            ms *= 10
        return (h * 3600 + m * 60 + s) * 1000 + ms

    def clean_subtitle_text(self, text: str, skip_lyrics: bool = True, strip_tags: bool = True) -> Optional[str]:
        """Cleans subtitle text for speech synthesis."""
        if not text or not text.strip():
            return None

        t = text.strip()

        # Skip song lyrics if requested
        if skip_lyrics and ("♪" in t or "♫" in t):
            return None

        # Clean bracketed character identifiers e.g. (Shen Jialan)
        if strip_tags:
            # If the entire line is inside parentheses, e.g. (Cui Xuemei...)
            if re.match(r'^\s*[\(\[（].*?[\)\]）]\s*$', t):
                return None
            t = re.sub(r'[\(\[（].*?[\)\]）]', '', t)

        # Remove header markers like = ភាគទី 1 =
        t = re.sub(r'^[=\-—\s]+|[=\-—\s]+$', '', t)

        # Remove HTML tags if any
        t = re.sub(r'<[^>]+>', '', t).strip()

        # If after cleaning nothing significant remains
        if len(t) < 2 or not re.search(r'[\u1780-\u17FFa-zA-Z0-9]', t):
            return None

        return t

    def parse_srt_timeline(self, srt_content: str, skip_lyrics: bool = True) -> List[Dict[str, Any]]:
        """Parses SRT into timed segments."""
        blocks = re.split(r'\n\s*\n', srt_content.replace("\r\n", "\n").replace("\r", "\n").strip())
        timeline = []

        for block in blocks:
            lines = [l for l in block.strip().split("\n") if l.strip()]
            if len(lines) < 2:
                continue

            tc_line = lines[1].strip()
            if "-->" not in tc_line:
                continue

            tc_parts = tc_line.split("-->")
            start_ms = self.timecode_to_ms(tc_parts[0])
            end_ms = self.timecode_to_ms(tc_parts[1])
            raw_text = " ".join([l.strip() for l in lines[2:]])

            cleaned_text = self.clean_subtitle_text(raw_text, skip_lyrics=skip_lyrics)
            if cleaned_text and end_ms > start_ms:
                timeline.append({
                    "start_ms": start_ms,
                    "end_ms": end_ms,
                    "duration_ms": end_ms - start_ms,
                    "text": cleaned_text
                })

        return timeline

    def get_video_duration(self, video_path: str) -> float:
        """Returns video duration in seconds using ffprobe or ffmpeg."""
        # Try ffprobe first
        try:
            cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", video_path]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if proc.returncode == 0:
                data = json.loads(proc.stdout)
                return float(data["format"]["duration"])
        except Exception:
            pass

        # Fallback using ffmpeg -i
        try:
            cmd = [self.ffmpeg_bin, "-i", video_path]
            proc = subprocess.run(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True, timeout=10)
            m = re.search(r'Duration:\s*(\d+):(\d+):(\d+\.\d+)', proc.stderr)
            if m:
                h, m_val, s = m.groups()
                return int(h) * 3600 + int(m_val) * 60 + float(s)
        except Exception:
            pass

        return 0.0

    async def _synthesize_line(self, text: str, voice_id: str, out_path: str, sem: asyncio.Semaphore) -> bool:
        """Synthesizes a single line to MP3 with retry."""
        import edge_tts
        async with sem:
            for attempt in range(3):
                try:
                    communicate = edge_tts.Communicate(text, voice_id)
                    await communicate.save(out_path)
                    if os.path.exists(out_path) and os.path.getsize(out_path) > 100:
                        return True
                except Exception as e:
                    await asyncio.sleep(0.5 * (attempt + 1))
            return False

    def mp3_to_pcm(self, mp3_path: str, target_duration_ms: int = 0) -> bytes:
        """
        Converts MP3 snippet to 44100Hz 16-bit stereo raw PCM bytes.
        If target_duration_ms is provided and speech is too long, applies gentle atempo speedup.
        """
        if not os.path.exists(mp3_path) or os.path.getsize(mp3_path) < 100:
            return b""

        # 1. Probe audio snippet duration
        cmd = [self.ffmpeg_bin, "-i", mp3_path, "-f", "s16le", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2", "pipe:1"]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        pcm = proc.stdout

        if target_duration_ms > 0:
            spoken_ms = (len(pcm) / (44100 * 4)) * 1000
            # If spoken audio exceeds subtitle slot by more than 20%
            if spoken_ms > target_duration_ms * 1.2 and spoken_ms > 1200:
                speed = min(1.45, spoken_ms / target_duration_ms)
                # Apply atempo filter
                cmd_speed = [
                    self.ffmpeg_bin, "-i", mp3_path,
                    "-filter:a", f"atempo={speed:.2f}",
                    "-f", "s16le", "-acodec", "pcm_s16le",
                    "-ar", "44100", "-ac", "2",
                    "pipe:1"
                ]
                proc_speed = subprocess.run(cmd_speed, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                if proc_speed.stdout:
                    pcm = proc_speed.stdout

        return pcm

    async def generate_dubbed_audio_track(
        self,
        timeline: List[Dict[str, Any]],
        total_duration_sec: float,
        output_aac_path: str,
        voice: str = "female",
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> bool:
        """
        Synthesizes all dialogue lines, arranges on PCM timeline, and encodes to AAC.
        """
        voice_info = self.VOICES.get(voice, self.VOICES["female"])
        voice_id = voice_info["id"]

        import tempfile
        temp_dir = tempfile.mkdtemp(prefix="agy_dub_")
        total_lines = len(timeline)

        if total_lines == 0:
            # Generate silent audio track
            cmd = [
                self.ffmpeg_bin, "-y",
                "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo",
                "-t", str(total_duration_sec),
                "-c:a", "aac", "-b:a", "192k",
                output_aac_path
            ]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return os.path.exists(output_aac_path)

        if progress_callback:
            progress_callback({
                "status": "synthesizing",
                "message": f"កំពុងបញ្ចេញសំឡេងនិយាយខ្មែរ AI ({voice_info['name']})...",
                "percent": 10.0,
                "current": 0,
                "total": total_lines
            })

        # 1. Synthesize all lines in parallel batches
        sem = asyncio.Semaphore(6)
        tasks = []
        snippet_paths = []

        for idx, item in enumerate(timeline):
            snip_path = os.path.join(temp_dir, f"line_{idx:04d}.mp3")
            snippet_paths.append(snip_path)
            tasks.append(self._synthesize_line(item["text"], voice_id, snip_path, sem))

        # Progress tracking during synthesis
        done_count = 0
        for fut in asyncio.as_completed(tasks):
            ok = await fut
            done_count += 1
            if progress_callback and (done_count % 5 == 0 or done_count == total_lines):
                pct = 10.0 + ((done_count / total_lines) * 65.0)
                progress_callback({
                    "status": "synthesizing",
                    "message": f"បានបញ្ចេញសំឡេង {done_count}/{total_lines} ឃ្លា ({pct:.0f}%)...",
                    "percent": pct,
                    "current": done_count,
                    "total": total_lines
                })

        if progress_callback:
            progress_callback({
                "status": "aligning",
                "message": "កំពុងរៀបចំ និងផ្គុំ Timeline សំឡេងខ្មែរ (Timeline Alignment)...",
                "percent": 80.0
            })

        # 2. Allocate Master PCM Buffer (44100Hz, 16-bit, 2 channels = 4 bytes per sample)
        total_samples = int(total_duration_sec * 44100) + 44100 * 2  # plus 2s buffer
        total_bytes = total_samples * 4
        master_pcm = bytearray(total_bytes)

        # 3. Convert all snippets to PCM in parallel with ThreadPoolExecutor
        from concurrent.futures import ThreadPoolExecutor
        pcm_results = [None] * total_lines

        def convert_one(idx):
            snip_mp3 = snippet_paths[idx]
            item = timeline[idx]
            return idx, self.mp3_to_pcm(snip_mp3, target_duration_ms=item["duration_ms"])

        with ThreadPoolExecutor(max_workers=8) as executor:
            for idx, pcm_data in executor.map(convert_one, range(total_lines)):
                pcm_results[idx] = pcm_data

        for idx, item in enumerate(timeline):
            pcm_bytes = pcm_results[idx]
            if not pcm_bytes:
                continue

            start_sample = int((item["start_ms"] / 1000.0) * 44100)
            byte_offset = start_sample * 4

            if byte_offset >= total_bytes:
                continue

            end_byte = min(byte_offset + len(pcm_bytes), total_bytes)
            master_pcm[byte_offset:end_byte] = pcm_bytes[:end_byte - byte_offset]

        if progress_callback:
            progress_callback({
                "status": "encoding",
                "message": "កំពុង Encode សំឡេងខ្មែរទៅជា High-Definition AAC (192kbps)...",
                "percent": 90.0
            })

        # 4. Pipe master PCM buffer into FFmpeg AAC encoder
        os.makedirs(os.path.dirname(os.path.abspath(output_aac_path)), exist_ok=True)
        encode_cmd = [
            self.ffmpeg_bin, "-y",
            "-f", "s16le",
            "-ar", "44100",
            "-ac", "2",
            "-i", "pipe:0",
            "-t", str(total_duration_sec),
            "-c:a", "aac",
            "-b:a", "192k",
            output_aac_path
        ]

        proc = subprocess.Popen(encode_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        proc.communicate(input=master_pcm)

        # Clean temp directory
        try:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception:
            pass

        return os.path.exists(output_aac_path) and os.path.getsize(output_aac_path) > 1024

    def dub_video(
        self,
        video_path: str,
        srt_path: str,
        output_path: Optional[str] = None,
        voice: str = "female",
        bg_volume: float = 0.20,
        voice_volume: float = 1.25,
        dual_audio: bool = True,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None
    ) -> Dict[str, Any]:
        """
        High-level orchestrator:
        1. Reads and parses .km.srt.
        2. Probes video duration.
        3. Generates synchronized Khmer voice track.
        4. Mixes video + ducked background + Khmer voice into Dual-Audio MP4 with soft-subs.
        """
        voice_info = self.VOICES.get(voice, self.VOICES["female"])
        if not os.path.exists(video_path):
            return {"success": False, "error": f"Video not found: {video_path}"}
        if not os.path.exists(srt_path):
            return {"success": False, "error": f"SRT not found: {srt_path}"}

        # 1. Read SRT
        content = None
        for enc in ["utf-8", "utf-8-sig", "latin1"]:
            try:
                with open(srt_path, "r", encoding=enc) as f:
                    content = f.read()
                break
            except Exception:
                continue

        if not content:
            return {"success": False, "error": "Unable to read subtitle file"}

        timeline = self.parse_srt_timeline(content)
        if not timeline:
            return {"success": False, "error": "No valid subtitle dialogue lines found"}

        # 2. Get video duration
        dur = self.get_video_duration(video_path)
        if dur <= 0:
            dur = (timeline[-1]["end_ms"] / 1000.0) + 5.0

        target_output = output_path or (os.path.splitext(video_path)[0] + "_KhmerDub.mp4")
        temp_aac = os.path.splitext(video_path)[0] + "_khmer_vox.aac"

        # 3. Generate dubbed audio track asynchronously
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        ok_audio = loop.run_until_complete(
            self.generate_dubbed_audio_track(
                timeline=timeline,
                total_duration_sec=dur,
                output_aac_path=temp_aac,
                voice=voice,
                progress_callback=progress_callback
            )
        )

        if not ok_audio or not os.path.exists(temp_aac):
            return {"success": False, "error": "Failed to generate Khmer speech audio track"}

        if progress_callback:
            progress_callback({
                "status": "muxing",
                "message": "កំពុងបញ្ចូលសំឡេងខ្មែរទៅក្នុងវីដេអូ MP4 (Lossless Fast Mux)...",
                "percent": 95.0
            })

        # 4. Final Video Mux with Audio Ducking & Dual-Audio
        filter_complex = f"[0:a]volume={bg_volume:.2f}[bg];[1:a]volume={voice_volume:.2f}[vox];[bg][vox]amix=inputs=2:duration=first:dropout_transition=2[aout]"

        mux_cmd = [
            self.ffmpeg_bin, "-y",
            "-i", video_path,
            "-i", temp_aac,
            "-i", srt_path,
            "-filter_complex", filter_complex,
            "-map", "0:v",
            "-map", "[aout]",
        ]

        if dual_audio:
            mux_cmd.extend(["-map", "0:a?"])

        # Map soft subtitles
        mux_cmd.extend([
            "-map", "2:s",
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "192k",
            "-c:s", "mov_text",
            "-metadata:s:a:0", "language=khm",
            "-metadata:s:a:0", "title=Khmer Dubbed (និយាយខ្មែរ)",
        ])

        if dual_audio:
            mux_cmd.extend([
                "-metadata:s:a:1", "language=chi",
                "-metadata:s:a:1", "title=Original Audio (សំឡេងដើម)"
            ])

        mux_cmd.extend([
            "-metadata:s:s:0", "language=khm",
            "-metadata:s:s:0", "title=Khmer Subtitle (អក្សរខ្មែរ)",
            target_output
        ])

        try:
            proc = subprocess.run(
                mux_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                timeout=300
            )
            if proc.returncode == 0 and os.path.exists(target_output) and os.path.getsize(target_output) > 1024 * 50:
                if os.path.exists(temp_aac):
                    try:
                        os.remove(temp_aac)
                    except Exception:
                        pass

                if progress_callback:
                    progress_callback({
                        "status": "completed",
                        "message": "បានបង្កើតវីដេអូនិយាយខ្មែរជោគជ័យ ១០០% ✓",
                        "percent": 100.0
                    })

                return {
                    "success": True,
                    "dubbed_video": target_output,
                    "duration": dur,
                    "size": os.path.getsize(target_output),
                    "voice": voice_info["name"]
                }
            else:
                err_log = proc.stderr.decode("utf-8", errors="ignore")[-400:]
                return {"success": False, "error": f"FFmpeg muxing error: {err_log}"}
        except Exception as e:
            return {"success": False, "error": f"Muxing exception: {e}"}
        finally:
            if os.path.exists(temp_aac):
                try:
                    os.remove(temp_aac)
                except Exception:
                    pass
