"""
DramBox DL — Widevine DRM decryption module.

Uses pywidevine CDM with device.wvd to decrypt DRM-protected content.
"""

import base64
import logging
import os
import subprocess
import re
import shutil
from pathlib import Path
from typing import Optional, List, Dict, Tuple

import requests

logger = logging.getLogger(__name__)


class WidevineDecryptor:
    """Handles Widevine DRM key extraction and video decryption."""

    def __init__(self, wvd_path: Optional[str] = None):
        """
        Initialize the decryptor with a Widevine device file.

        Args:
            wvd_path: Path to the .wvd device file.
        """
        self.wvd_path = wvd_path
        self._cdm = None
        self._session_id = None
        self._device = None

        if wvd_path and os.path.exists(wvd_path):
            self._init_cdm()

    def _init_cdm(self) -> bool:
        """Initialize the pywidevine CDM."""
        try:
            from pywidevine.cdm import Cdm
            from pywidevine.device import Device

            self._device = Device.load(self.wvd_path)
            self._cdm = Cdm.from_device(self._device)
            logger.info('CDM initialized with device: %s', self.wvd_path)
            return True
        except ImportError:
            logger.error('pywidevine is not installed. Install via: pip install pywidevine')
            return False
        except Exception as e:
            logger.error('Failed to initialize CDM: %s', e)
            return False

    def set_wvd_path(self, path: str) -> bool:
        """Set and load a new WVD file."""
        if not os.path.exists(path):
            logger.error('WVD file not found: %s', path)
            return False
        self.wvd_path = path
        return self._init_cdm()

    @property
    def is_ready(self) -> bool:
        """Check if the CDM is initialized and ready."""
        return self._cdm is not None

    def get_keys(self, pssh_b64: str, license_url: str,
                 headers: Optional[dict] = None) -> List[Dict[str, str]]:
        """
        Get decryption keys for content.

        Args:
            pssh_b64: Base64-encoded PSSH init data.
            license_url: Widevine license server URL.
            headers: Optional HTTP headers for the license request.

        Returns:
            List of dicts with 'kid' and 'key' fields.
        """
        if not self.is_ready:
            raise RuntimeError('CDM not initialized. Load a .wvd file first.')

        try:
            from pywidevine.cdm import Cdm
            from pywidevine.pssh import PSSH

            # Parse PSSH
            pssh = PSSH(pssh_b64)
            logger.info('PSSH parsed successfully')

            # Open session
            session_id = self._cdm.open()
            self._session_id = session_id

            # Generate challenge
            challenge = self._cdm.get_license_challenge(session_id, pssh)
            logger.info('License challenge generated (%d bytes)', len(challenge))

            # Send challenge to license server
            req_headers = {
                'User-Agent': (
                    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                    'AppleWebKit/537.36 (KHTML, like Gecko) '
                    'Chrome/125.0.0.0 Safari/537.36'
                ),
                'Content-Type': 'application/octet-stream',
            }
            if headers:
                req_headers.update(headers)

            resp = requests.post(
                license_url,
                data=challenge,
                headers=req_headers,
                timeout=30
            )
            resp.raise_for_status()

            # Parse license response
            license_data = resp.content

            # Handle JSON-wrapped responses
            try:
                json_resp = resp.json()
                if isinstance(json_resp, dict):
                    # Some servers wrap the license in a JSON field
                    for key in ('license', 'data', 'response', 'lic'):
                        if key in json_resp:
                            val = json_resp[key]
                            if isinstance(val, str):
                                license_data = base64.b64decode(val)
                            elif isinstance(val, bytes):
                                license_data = val
                            break
            except Exception:
                pass

            self._cdm.parse_license(session_id, license_data)
            logger.info('License parsed successfully')

            # Extract content keys
            keys = []
            for key in self._cdm.get_keys(session_id):
                if key.type == 'CONTENT':
                    keys.append({
                        'kid': key.kid.hex,
                        'key': key.key.hex(),
                    })
                    logger.info('Content key: %s:%s', key.kid.hex, key.key.hex())

            # Close session
            self._cdm.close(session_id)
            self._session_id = None

            return keys

        except Exception as e:
            logger.error('Key extraction failed: %s', e)
            if self._session_id and self._cdm:
                try:
                    self._cdm.close(self._session_id)
                except Exception:
                    pass
                self._session_id = None
            raise

    def extract_pssh_from_mpd(self, mpd_url: str) -> Optional[str]:
        """
        Extract PSSH init data from an MPD manifest.

        Args:
            mpd_url: URL of the DASH MPD manifest.

        Returns:
            Base64-encoded PSSH string, or None if not found.
        """
        try:
            resp = requests.get(mpd_url, timeout=30, headers={
                'User-Agent': (
                    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                    'AppleWebKit/537.36'
                ),
            })
            resp.raise_for_status()
            mpd_text = resp.text

            # Search for cenc:pssh or pssh element
            pssh_matches = re.findall(
                r'<(?:cenc:)?pssh[^>]*>([A-Za-z0-9+/=]+)</(?:cenc:)?pssh>',
                mpd_text, re.I
            )

            if pssh_matches:
                # Return the first Widevine PSSH (starts with AAAA)
                for pssh in pssh_matches:
                    try:
                        decoded = base64.b64decode(pssh)
                        # Check for Widevine system ID
                        if b'\xed\xef\x8b\xa9\x79\xd6\x4a\xce' in decoded:
                            logger.info('Found Widevine PSSH in MPD')
                            return pssh
                    except Exception:
                        pass

                # Return first PSSH if no Widevine-specific one found
                logger.info('Using first PSSH from MPD')
                return pssh_matches[0]

            logger.warning('No PSSH found in MPD')
            return None

        except Exception as e:
            logger.error('Failed to extract PSSH from MPD: %s', e)
            return None

    def decrypt_file(self, input_path: str, output_path: str,
                     keys: List[Dict[str, str]],
                     mp4decrypt_path: Optional[str] = None) -> bool:
        """
        Decrypt an encrypted video file using mp4decrypt or ffmpeg.

        Args:
            input_path: Path to the encrypted file.
            output_path: Path to save the decrypted file.
            keys: List of {kid, key} dicts.
            mp4decrypt_path: Optional path to mp4decrypt binary.

        Returns:
            True if decryption succeeded.
        """
        if not keys:
            logger.error('No keys provided for decryption')
            return False

        # Try mp4decrypt first (preferred)
        mp4decrypt = mp4decrypt_path or shutil.which('mp4decrypt')
        if mp4decrypt:
            return self._decrypt_with_mp4decrypt(
                input_path, output_path, keys, mp4decrypt
            )

        # Fallback to ffmpeg
        ffmpeg = shutil.which('ffmpeg')
        if ffmpeg:
            return self._decrypt_with_ffmpeg(
                input_path, output_path, keys, ffmpeg
            )

        logger.error('Neither mp4decrypt nor ffmpeg found for decryption')
        return False

    def _decrypt_with_mp4decrypt(self, input_path: str, output_path: str,
                                  keys: List[Dict[str, str]],
                                  mp4decrypt: str) -> bool:
        """Decrypt using Bento4's mp4decrypt."""
        try:
            cmd = [mp4decrypt]
            for k in keys:
                cmd.extend(['--key', f'{k["kid"]}:{k["key"]}'])
            cmd.extend([input_path, output_path])

            logger.info('Running mp4decrypt: %s', ' '.join(cmd[:4]) + '...')
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=300
            )

            if result.returncode == 0:
                logger.info('Decryption successful: %s', output_path)
                return True
            else:
                logger.error('mp4decrypt failed: %s', result.stderr)
                return False

        except Exception as e:
            logger.error('mp4decrypt error: %s', e)
            return False

    def _decrypt_with_ffmpeg(self, input_path: str, output_path: str,
                              keys: List[Dict[str, str]],
                              ffmpeg: str) -> bool:
        """Decrypt using ffmpeg (limited CENC support)."""
        try:
            key = keys[0]
            cmd = [
                ffmpeg, '-y',
                '-decryption_key', key['key'],
                '-i', input_path,
                '-c', 'copy',
                output_path
            ]

            logger.info('Running ffmpeg decryption...')
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=300
            )

            if result.returncode == 0:
                logger.info('FFmpeg decryption successful: %s', output_path)
                return True
            else:
                logger.error('FFmpeg decryption failed: %s', result.stderr[-500:])
                return False

        except Exception as e:
            logger.error('FFmpeg decryption error: %s', e)
            return False
