"""
DramBox DL — FFmpeg converter module.

Handles TS→MP4 remuxing and video segment merging.
"""

import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional, List

logger = logging.getLogger(__name__)


class FFmpegConverter:
    """FFmpeg-based video converter and segment merger."""

    def __init__(self, ffmpeg_path: Optional[str] = None):
        """
        Initialize converter.

        Args:
            ffmpeg_path: Path to ffmpeg binary. Auto-detected if not provided.
        """
        self.ffmpeg_path = ffmpeg_path or self._find_ffmpeg()

    @staticmethod
    def _find_ffmpeg() -> Optional[str]:
        """Auto-detect ffmpeg location."""
        # Check PATH
        path = shutil.which('ffmpeg')
        if path:
            return path

        # Check common locations on Windows
        common_paths = [
            os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'ffmpeg.exe'),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ffmpeg.exe'),
            r'C:\ffmpeg\bin\ffmpeg.exe',
            r'C:\Program Files\ffmpeg\bin\ffmpeg.exe',
            os.path.join(os.path.expanduser('~'), 'ffmpeg', 'bin', 'ffmpeg.exe'),
        ]

        for p in common_paths:
            if os.path.isfile(p):
                return p

        return None

    @property
    def is_available(self) -> bool:
        """Check if ffmpeg is available."""
        return self.ffmpeg_path is not None and os.path.isfile(self.ffmpeg_path)

    def get_version(self) -> Optional[str]:
        """Get ffmpeg version string."""
        if not self.is_available:
            return None
        try:
            result = subprocess.run(
                [self.ffmpeg_path, '-version'],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                first_line = result.stdout.split('\n')[0]
                return first_line
            return None
        except Exception:
            return None

    def convert_ts_to_mp4(self, input_path: str, output_path: str,
                          overwrite: bool = True) -> bool:
        """
        Remux a TS file to MP4 (no re-encoding, lossless).

        Args:
            input_path: Path to the .ts input file.
            output_path: Path for the .mp4 output file.
            overwrite: Whether to overwrite existing output file.

        Returns:
            True if conversion succeeded.
        """
        if not self.is_available:
            logger.error('ffmpeg not found')
            return False

        if not os.path.isfile(input_path):
            logger.error('Input file not found: %s', input_path)
            return False

        try:
            cmd = [
                self.ffmpeg_path,
                '-y' if overwrite else '-n',
                '-i', input_path,
                '-c', 'copy',          # No re-encoding
                '-movflags', '+faststart',  # Optimize for streaming
                output_path
            ]

            logger.info('Converting: %s → %s', input_path, output_path)
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=600,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            )

            if result.returncode == 0:
                # Verify output exists and has reasonable size
                if os.path.isfile(output_path):
                    out_size = os.path.getsize(output_path)
                    in_size = os.path.getsize(input_path)
                    if out_size > 0:
                        logger.info(
                            'Conversion successful: %s (%.1f MB → %.1f MB)',
                            output_path, in_size / 1e6, out_size / 1e6
                        )
                        return True
                    else:
                        logger.error('Output file is empty')
                        return False

            logger.error('ffmpeg failed (rc=%d): %s',
                         result.returncode, result.stderr[-500:])
            return False

        except subprocess.TimeoutExpired:
            logger.error('ffmpeg timed out')
            return False
        except Exception as e:
            logger.error('Conversion error: %s', e)
            return False

    def merge_segments(self, segment_paths: List[str], output_path: str,
                       delete_segments: bool = False) -> bool:
        """
        Merge multiple video segments into a single file.

        Args:
            segment_paths: List of segment file paths in order.
            output_path: Path for the merged output file.
            delete_segments: Whether to delete segments after merging.

        Returns:
            True if merge succeeded.
        """
        if not self.is_available:
            logger.error('ffmpeg not found')
            return False

        if not segment_paths:
            logger.error('No segments provided')
            return False

        try:
            # Create concat file list
            concat_dir = os.path.dirname(output_path)
            concat_file = os.path.join(concat_dir, '_concat_list.txt')

            with open(concat_file, 'w', encoding='utf-8') as f:
                for seg in segment_paths:
                    # Escape single quotes in paths
                    safe_path = seg.replace("'", "'\\''")
                    f.write(f"file '{safe_path}'\n")

            cmd = [
                self.ffmpeg_path, '-y',
                '-f', 'concat',
                '-safe', '0',
                '-i', concat_file,
                '-c', 'copy',
                '-movflags', '+faststart',
                output_path
            ]

            logger.info('Merging %d segments → %s', len(segment_paths), output_path)
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=600,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            )

            # Clean up concat file
            if os.path.exists(concat_file):
                os.remove(concat_file)

            if result.returncode == 0 and os.path.isfile(output_path):
                logger.info('Merge successful: %s', output_path)

                # Delete segments if requested
                if delete_segments:
                    for seg in segment_paths:
                        try:
                            os.remove(seg)
                        except OSError:
                            pass

                return True

            logger.error('Merge failed: %s', result.stderr[-500:])
            return False

        except Exception as e:
            logger.error('Merge error: %s', e)
            return False

    def remux_to_mp4(self, input_path: str, output_path: str,
                     audio_path: Optional[str] = None) -> bool:
        """
        Remux video (and optionally merge separate audio) to MP4.

        Args:
            input_path: Path to the video file.
            output_path: Path for the output MP4.
            audio_path: Optional separate audio file to merge.

        Returns:
            True if remux succeeded.
        """
        if not self.is_available:
            logger.error('ffmpeg not found')
            return False

        try:
            cmd = [self.ffmpeg_path, '-y']

            if audio_path and os.path.isfile(audio_path):
                cmd.extend(['-i', input_path, '-i', audio_path])
                cmd.extend([
                    '-c:v', 'copy', '-c:a', 'copy',
                    '-movflags', '+faststart',
                    output_path
                ])
            else:
                cmd.extend([
                    '-i', input_path,
                    '-c', 'copy',
                    '-movflags', '+faststart',
                    output_path
                ])

            logger.info('Remuxing: %s → %s', input_path, output_path)
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=600,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            )

            if result.returncode == 0 and os.path.isfile(output_path):
                logger.info('Remux successful: %s', output_path)
                return True

            logger.error('Remux failed: %s', result.stderr[-500:])
            return False

        except Exception as e:
            logger.error('Remux error: %s', e)
            return False
