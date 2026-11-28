"""
DramBox DL — Download manager module.

Handles downloading video episodes with progress tracking,
DRM decryption, and MP4 conversion.
"""

import logging
import os
import re
import time
import threading
import json
from pathlib import Path
from typing import Optional, List, Dict, Any, Callable
from urllib.parse import urlparse, urljoin

import requests

from core.api import DramaBoxAPI
from core.decryptor import WidevineDecryptor
from core.converter import FFmpegConverter
from core.bypass import DramaBoxBypassManager
from core.bypass.reelshort import ReelShortBypassManager
from core.bypass.shorttv import ShortTVBypassManager

logger = logging.getLogger(__name__)

# Chunk size for download streaming (512 KB)
CHUNK_SIZE = 512 * 1024


class DownloadManager:
    """
    Manages the full download workflow:
    1. Extract video URL
    2. Download segments / full file
    3. Decrypt if DRM protected
    4. Convert TS → MP4
    """

    def __init__(self,
                 wvd_path: Optional[str] = None,
                 ffmpeg_path: Optional[str] = None,
                 progress_callback: Optional[Callable[[int], None]] = None,
                 status_callback: Optional[Callable[[str], None]] = None,
                 cookies: Optional[str] = None):
        """
        Initialize the download manager.

        Args:
            wvd_path: Path to Widevine device file (.wvd).
            ffmpeg_path: Path to ffmpeg binary.
            progress_callback: Function called with progress percentage (0-100).
            status_callback: Function called with status messages.
            cookies: Cookie string for VIP access.
        """
        self.api = DramaBoxAPI(cookies=cookies, status_callback=status_callback)
        self.decryptor = WidevineDecryptor(wvd_path)
        self.converter = FFmpegConverter(ffmpeg_path)
        self.bypass = DramaBoxBypassManager(status_callback=status_callback)

        self._progress = progress_callback or (lambda v: None)
        self._status = status_callback or (lambda m: None)

        self._cancel_event = threading.Event()
        self._session = requests.Session()
        self._session.headers.update({
            'User-Agent': (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/125.0.0.0 Safari/537.36'
            ),
        })
        self.rs_bypass = ReelShortBypassManager(
            session=self._session,
            status_callback=status_callback,
            progress_callback=self._progress,
            cancelled_fn=self._cancel_event.is_set
        )
        self.st_bypass = ShortTVBypassManager(
            session=self._session,
            status_callback=status_callback,
            progress_callback=self._progress,
            cancelled_fn=self._cancel_event.is_set
        )

    def cancel(self):
        """Cancel the current download operation."""
        self._cancel_event.set()

    def reset_cancel(self):
        """Reset the cancel flag for new operations."""
        self._cancel_event.clear()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    # ──────────────────────────────────────────────────────────
    # Public Download Methods
    # ──────────────────────────────────────────────────────────

    def get_drama_info(self, url: str) -> Dict[str, Any]:
        """Fetch drama info from URL."""
        if "reelshort" in url.lower():
            title, episodes, cover_url = self.rs_bypass.get_drama_info(url)
            book_id, _ = self.rs_bypass.extract_ids(url)
            return {
                'title': title,
                'thumbnail': cover_url,
                'description': '',
                'episodes': episodes,
                'drama_id': book_id or '',
                'url': url,
            }
        if "shorttv" in url.lower() or "shortmax" in url.lower():
            title, episodes, cover_url = self.st_bypass.get_drama_info(url)
            return {
                'title': title,
                'thumbnail': cover_url,
                'description': '',
                'episodes': episodes,
                'drama_id': '',
                'url': url,
            }
        return self.api.get_drama_info(url)

    def get_homepage_dramas(self, url: str = None) -> List[Dict[str, Any]]:
        """Fetch homepage dramas list."""
        if url and "reelshort" in url.lower():
            try:
                resp = self._session.get(url, timeout=30)
                if resp.status_code == 200:
                    return self._parse_reelshort_homepage(resp.text, url)
            except Exception as e:
                logger.error("Failed to fetch ReelShort homepage: %s", e)
            return []
        if url and ("shorttv" in url.lower() or "shortmax" in url.lower()):
            try:
                return self.st_bypass.get_homepage_dramas(url)
            except Exception as e:
                logger.error("Failed to fetch ShortTV homepage: %s", e)
            return []
        return self.api.get_homepage_dramas(url)

    def _parse_reelshort_homepage(self, html: str, base_url: str) -> List[Dict[str, Any]]:
        dramas = []
        next_match = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
        if next_match:
            try:
                data = json.loads(next_match.group(1))
                found_dramas = []
                seen_urls = set()
                
                def _search(obj, depth=0):
                    if depth > 10:
                        return
                    if isinstance(obj, dict):
                        book_id = obj.get('book_id', obj.get('bookId', ''))
                        title = obj.get('book_title', obj.get('bookName', obj.get('title', '')))
                        cover = obj.get('book_pic', obj.get('bookPic', obj.get('cover', obj.get('cover_url', obj.get('coverUrl', '')))))
                        if book_id and title:
                            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
                            drama_url = f"{base_url.rstrip('/')}/movie/{slug}-{book_id}"
                            if drama_url not in seen_urls:
                                seen_urls.add(drama_url)
                                found_dramas.append({
                                    'title': title,
                                    'url': drama_url,
                                    'thumbnail': cover,
                                    'ep_count': str(obj.get('episodeCount', obj.get('chapterCount', obj.get('serial_count', '')))),
                                })
                        for key, val in obj.items():
                            _search(val, depth + 1)
                    elif isinstance(obj, list):
                        for item in obj:
                            _search(item, depth + 1)
                            
                _search(data)
                dramas = found_dramas
            except Exception as e:
                logger.error("Error parsing ReelShort NEXT_DATA: %s", e)
                
        if not dramas:
            links = re.findall(r'<a[^>]+href="(/movie/[^"]+|/drama/[^"]+)"[^>]*>.*?<img[^>]+src="([^"]+)"', html, re.DOTALL)
            for path, img in links:
                drama_url = urljoin(base_url, path)
                part = path.split('/')[-1]
                m = re.search(r'^(.*?)-([a-f0-9]{24})$', part)
                if m:
                    title_slug = m.group(1)
                else:
                    title_slug = part
                title = title_slug.replace('-', ' ').title()
                dramas.append({
                    'title': title,
                    'url': drama_url,
                    'thumbnail': img,
                    'ep_count': '',
                })
        return dramas

    def download_episodes(self, episodes_data: List[Dict[str, Any]],
                          save_dir: str, drama_title: str,
                          auto_convert: bool = True) -> str:
        """
        Download multiple episodes.

        Args:
            episodes_data: List of episode dicts with 'url', 'num', 'title'.
            save_dir: Directory to save files.
            drama_title: Drama title for folder naming.
            auto_convert: Automatically convert TS→MP4.

        Returns:
            'completed', 'cancelled', or 'failed:N' where N is failure count.
        """
        self.reset_cancel()
        total = len(episodes_data)
        failed_count = 0

        # Create drama folder
        safe_title = re.sub(r'[\\/:*?"<>|]', '_', drama_title).strip()
        drama_dir = os.path.join(save_dir, safe_title)
        os.makedirs(drama_dir, exist_ok=True)

        self._status(f'📂 Saving to: {drama_dir}')

        for i, ep in enumerate(episodes_data):
            if self.is_cancelled:
                return 'cancelled'

            ep_num = ep.get('num', i + 1)
            ep_url = ep.get('url', '')
            ep_title = ep.get('title', f'Episode {ep_num}')

            self._status(f'⬇ Downloading EP {ep_num}/{total}: {ep_title}')

            try:
                success = self._download_single_episode(
                    ep_url, ep_num, ep_title, drama_dir, auto_convert
                )
                if not success:
                    failed_count += 1
                    self._status(f'❌ EP {ep_num} download failed')
            except Exception as e:
                logger.error('Error downloading EP %d: %s', ep_num, e)
                failed_count += 1
                self._status(f'❌ EP {ep_num} error: {e}')

            # Update overall progress
            overall_pct = int((i + 1) / total * 100)
            self._progress(overall_pct)

            # Small delay between episodes
            if not self.is_cancelled and i < total - 1:
                time.sleep(1)

        if failed_count > 0:
            return f'failed:{failed_count}'
        return 'completed'

    def _extract_ep_id(self, url: str) -> Optional[str]:
        """Extract episode ID from DramaBox URL."""
        m_id = re.search(r'/(\d+)_Episode[-_]?\d+', url, re.I)
        if not m_id:
            m_id = re.search(r'/(\d{6,})(?:[_-]|$)', url)
        if m_id:
            return m_id.group(1)
        return None

    def _download_segments(self, seg_url: str, save_path: str, ep_num: int) -> bool:
        """Download locked episode by fetching TS segments directly."""
        try:
            _, payload = seg_url.split("://", 1)
            parts = payload.split("|", 2)
            if len(parts) != 3:
                self._status(f"❌ EP {ep_num}: Invalid segments URL format")
                return False
            base_path, chapter_id, auth_params = parts
            
            if base_path.startswith("http"):
                parsed = urlparse(base_path)
                cdn_origin = f"{parsed.scheme}://{parsed.netloc}"
            else:
                cdn_origin = f"https://{base_path.split('/')[0]}"
                
            cdn_headers = {
                'Referer': 'https://www.dramabox.com/',
                'Origin': cdn_origin,
                'Accept': '*/*',
                'Accept-Language': 'en-US,en;q=0.9',
                'User-Agent': (
                    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                    'AppleWebKit/537.36 (KHTML, like Gecko) '
                    'Chrome/125.0.0.0 Safari/537.36'
                ),
            }
            
            # Probe resolution suffix (.720p or .480p or empty)
            res_suffix = ".720p"
            for suffix in [".720p", ".480p", ""]:
                test_name = f"{chapter_id}{suffix}-00001.ts"
                url = f"{base_path}/{test_name}?{auth_params}"
                if not url.startswith("http"):
                    url = f"https://{url}"
                try:
                    probe = self._session.head(url, headers=cdn_headers, timeout=8)
                    if probe.status_code == 200:
                        res_suffix = suffix
                        break
                except Exception:
                    continue

            seg_count = 0
            for i in range(1, 200):
                if self.is_cancelled:
                    return False
                seg_name = f"{chapter_id}{res_suffix}-{i:05d}.ts"
                url = f"{base_path}/{seg_name}?{auth_params}"
                if not url.startswith("http"):
                    url = f"https://{url}"
                    
                try:
                    probe = self._session.head(url, headers=cdn_headers, timeout=10)
                    if probe.status_code == 200:
                        seg_count = i
                    elif probe.status_code in (401, 403) and i == 1:
                        cached_auth = self.bypass.cache._cached_auth
                        if cached_auth and auth_params != cached_auth:
                            self._status(f"🔄 EP {ep_num}: Auth expired, retrying with cached auth…")
                            auth_params = cached_auth
                            retry_url = url.split("?")[0] + "?" + auth_params
                            probe2 = self._session.head(retry_url, headers=cdn_headers, timeout=10)
                            if probe2.status_code == 200:
                                seg_count = i
                    else:
                        break
                except Exception:
                    break
                    
            if seg_count == 0:
                seg_count = 50
                self._status(f"⬇ EP {ep_num}: Probing/Downloading segments (count unknown)...")
            else:
                self._status(f"⬇ EP {ep_num}: Downloading {seg_count} segments with resolution {res_suffix or 'default'}...")
                
            success = False
            total_written = 0
            os.makedirs(os.path.dirname(save_path), exist_ok=True)
            
            try:
                with open(save_path, "wb") as f:
                    for i in range(1, seg_count + 1):
                        if self.is_cancelled:
                            self._status(f"❌ EP {ep_num}: Download cancelled")
                            break
                            
                        seg_name = f"{chapter_id}{res_suffix}-{i:05d}.ts"
                        url = f"{base_path}/{seg_name}?{auth_params}"
                        if not url.startswith("http"):
                            url = f"https://{url}"
                            
                        seg_data = None
                        for attempt in range(1, 4):
                            if self.is_cancelled:
                                break
                            try:
                                resp = self._session.get(url, headers=cdn_headers, timeout=25)
                                if resp.status_code == 200 and len(resp.content) > 0:
                                    seg_data = resp.content
                                    break
                                elif resp.status_code in (401, 403):
                                    cached_auth = self.bypass.cache._cached_auth
                                    if cached_auth and auth_params != cached_auth:
                                        auth_params = cached_auth
                                        url = url.split("?")[0] + "?" + cached_auth
                                        continue
                                    elif i == 1:
                                        self._status(f"❌ EP {ep_num}: First segment auth failed ({resp.status_code})")
                                        break
                                elif resp.status_code == 404:
                                    break
                                else:
                                    time.sleep(1)
                            except Exception as e:
                                if attempt < 3:
                                    time.sleep(1.5 * attempt)
                                else:
                                    self._status(f"⚠ EP {ep_num}: Segment {i} failed: {e}")
                                    
                        if seg_data is None:
                            if i == 1:
                                self._status(f"❌ EP {ep_num}: First segment failed to download")
                                break
                            else:
                                break
                                
                        f.write(seg_data)
                        total_written += len(seg_data)
                        
                        pct = int(i / max(seg_count, 1) * 100)
                        self._progress(pct)
                        
                self._progress(100)
                success = total_written > 0 and not self.is_cancelled
            finally:
                if not success and os.path.exists(save_path):
                    try:
                        os.remove(save_path)
                    except Exception:
                        pass
            return success
            
        except Exception as e:
            logger.error("Segments download failed: %s", e)
            self._status(f"❌ EP {ep_num}: Segments download error: {e}")
            return False

    def _download_single_episode(self, ep_url: str, ep_num: int,
                                  ep_title: str, save_dir: str,
                                  auto_convert: bool) -> bool:
        """
        Download a single episode.

        Steps:
        1. Get video URL (checking/handling bypass)
        2. Download video file (or segments)
        3. Decrypt if DRM
        4. Convert to MP4 if needed
        """
        if "reelshort" in ep_url.lower():
            self._status(f'🔓 EP {ep_num}: ReelShort episode detected — bypassing...')
            video_url = self.rs_bypass.bypass(ep_url)
            if not video_url:
                self._status(f'❌ EP {ep_num}: ReelShort bypass failed')
                return False
                
            safe_ep = f'EP{ep_num:03d}'
            if '.m3u8' in video_url:
                download_ext = '.ts'
                video_type = 'm3u8'
            else:
                download_ext = '.mp4'
                video_type = 'mp4'

            download_path = os.path.join(save_dir, f'{safe_ep}{download_ext}')
            final_path = os.path.join(save_dir, f'{safe_ep}.mp4')

            if video_type == 'm3u8':
                success = self._download_m3u8(video_url, download_path, ep_num)
            else:
                success = self._download_file(video_url, download_path, ep_num)

            if not success:
                return False

            if auto_convert and download_path.endswith('.ts') and self.converter.is_available:
                self._status(f'🔄 EP {ep_num}: Converting to MP4...')
                if self.converter.convert_ts_to_mp4(download_path, final_path):
                    os.remove(download_path)
                    self._status(f'✅ EP {ep_num}: Converted to MP4')
                else:
                    self._status(f'⚠ EP {ep_num}: Conversion failed, keeping TS')
            elif download_path != final_path:
                os.rename(download_path, final_path)

            self._status(f'✅ EP {ep_num}: Download complete')
            return True

        if "shorttv" in ep_url.lower() or "shortmax" in ep_url.lower():
            self._status(f'🔓 EP {ep_num}: ShortTV episode detected — bypassing...')
            video_url = self.st_bypass.bypass(ep_url)
            if not video_url:
                self._status(f'❌ EP {ep_num}: ShortTV bypass failed')
                return False

            is_drm = False
            if video_url.startswith("DRM:"):
                is_drm = True
                video_url = video_url[4:]

            safe_ep = f'EP{ep_num:03d}'
            if is_drm:
                download_ext = '.enc.mp4'
                video_type = 'mpd'
            elif '.m3u8' in video_url:
                download_ext = '.ts'
                video_type = 'm3u8'
            else:
                download_ext = '.mp4'
                video_type = 'mp4'

            download_path = os.path.join(save_dir, f'{safe_ep}{download_ext}')
            final_path = os.path.join(save_dir, f'{safe_ep}.mp4')

            if video_type == 'mpd':
                success = self._download_mpd(video_url, download_path, ep_num)
            elif video_type == 'm3u8':
                success = self._download_m3u8(video_url, download_path, ep_num)
            else:
                success = self._download_file(video_url, download_path, ep_num)

            if not success:
                return False

            if is_drm:
                self._status(f'🔓 EP {ep_num}: Decrypting...')
                keys_raw = getattr(self.st_bypass, '_widevine_keys', [])
                keys = []
                for k in keys_raw:
                    if isinstance(k, str) and ':' in k:
                        parts = k.split(':')
                        keys.append({'kid': parts[0], 'key': parts[1]})
                    elif isinstance(k, dict):
                        keys.append(k)
                    elif isinstance(k, tuple) and len(k) == 2:
                        keys.append({'kid': k[0], 'key': k[1]})

                if keys:
                    decrypted_path = download_path.replace('.enc.mp4', '.dec.mp4')
                    if self.decryptor.decrypt_file(download_path, decrypted_path, keys):
                        os.remove(download_path)
                        download_path = decrypted_path
                        self._status(f'✅ EP {ep_num}: Decrypted successfully')
                    else:
                        self._status(f'⚠ EP {ep_num}: Decryption failed, keeping encrypted')
                else:
                    self._status(f'⚠ EP {ep_num}: No content keys found')

            if auto_convert and download_path.endswith('.ts') and self.converter.is_available:
                self._status(f'🔄 EP {ep_num}: Converting to MP4...')
                if self.converter.convert_ts_to_mp4(download_path, final_path):
                    os.remove(download_path)
                    self._status(f'✅ EP {ep_num}: Converted to MP4')
                else:
                    self._status(f'⚠ EP {ep_num}: Conversion failed, keeping TS')
            elif download_path != final_path and not download_path.endswith('.enc.mp4'):
                if download_path.endswith('.dec.mp4'):
                    os.rename(download_path, final_path)
                else:
                    os.rename(download_path, final_path)

            self._status(f'✅ EP {ep_num}: Download complete')
            return True

        # Step 1: Get video URL
        self._status(f'🔍 EP {ep_num}: Analysing episode URL...')
        ep_id = self._extract_ep_id(ep_url)
        
        try:
            resp = self._session.get(ep_url, timeout=30)
            resp.raise_for_status()
            html = resp.text
        except Exception as e:
            self._status(f'❌ EP {ep_num}: Failed to fetch episode page: {e}')
            return False

        is_locked = self.bypass.is_locked(html)
        bypass_url = None
        
        if is_locked and ep_id:
            self._status(f'🔓 EP {ep_num}: Locked episode detected — bypassing...')
            bypass_url = self.bypass.build_bypass_url(ep_id, html)
            
        video_info = None
        if bypass_url and bypass_url.startswith('segments://'):
            self._status(f'🎬 EP {ep_num}: Locked bypass mode — segments protocol found')
            video_type = 'segments'
            video_url = bypass_url
            is_drm = False
        else:
            if is_locked:
                self._status(f'⚠ EP {ep_num}: Bypass failed for locked episode.')
                
            free_url = self.bypass.get_free_url(html, ep_id) if ep_id else None
            if free_url:
                video_url = free_url
                video_type = 'm3u8' if '.m3u8' in free_url else ('mp4' if '.mp4' in free_url else 'mp4')
                is_drm = False
                self._status(f'🎬 EP {ep_num}: {video_type.upper()} stream found (extracted free url)')
                
                # Seed bypass cache with details from this free episode URL
                try:
                    from core.bypass.base import extract_auth, extract_book_path, extract_host
                    auth_p = extract_auth(free_url)
                    bp_p = extract_book_path(free_url)
                    host_p = extract_host(free_url)
                    if auth_p and bp_p:
                        self.bypass.update_cache(auth_p, bp_p, host_p)
                        self._status(f'🔑 EP {ep_num}: Seeding bypass cache with free episode auth/bookPath')
                except Exception as e:
                    logger.debug(f"Failed to seed cache from free URL: {e}")
            else:
                video_info = self.api.get_video_url(ep_url)
                if not video_info:
                    self._status(f'❌ EP {ep_num}: Could not find video URL')
                    return False
                video_url = video_info['video_url']
                video_type = video_info['video_type']
                is_drm = video_info['is_drm']
                self._status(f'🎬 EP {ep_num}: {video_type.upper()} stream found')
                
                # Seed cache from this video URL if possible
                try:
                    from core.bypass.base import extract_auth, extract_book_path, extract_host
                    auth_p = extract_auth(video_url)
                    bp_p = extract_book_path(video_url)
                    host_p = extract_host(video_url)
                    if auth_p and bp_p:
                        self.bypass.update_cache(auth_p, bp_p, host_p)
                except Exception:
                    pass

        # Determine file extension
        safe_ep = f'EP{ep_num:03d}'
        if is_drm:
            download_ext = '.enc.mp4'
        elif video_type in ('m3u8', 'segments'):
            download_ext = '.ts'
        else:
            download_ext = '.mp4'

        download_path = os.path.join(save_dir, f'{safe_ep}{download_ext}')
        final_path = os.path.join(save_dir, f'{safe_ep}.mp4')

        # Step 2: Download
        if video_type == 'segments':
            success = self._download_segments(video_url, download_path, ep_num)
        elif video_type == 'm3u8':
            success = self._download_m3u8(video_url, download_path, ep_num)
        elif video_type == 'mpd':
            success = self._download_mpd(video_url, download_path, ep_num)
        else:
            success = self._download_file(video_url, download_path, ep_num)

        if not success:
            return False

        # Step 3: Decrypt if DRM
        if is_drm and self.decryptor.is_ready and video_info:
            self._status(f'🔓 EP {ep_num}: Decrypting...')

            pssh = video_info.get('pssh', '')
            license_url = video_info.get('license_url', '')

            if not pssh and video_type == 'mpd':
                pssh = self.decryptor.extract_pssh_from_mpd(video_url)

            if pssh and license_url:
                try:
                    keys = self.decryptor.get_keys(pssh, license_url)
                    if keys:
                        decrypted_path = download_path.replace('.enc.mp4', '.dec.mp4')
                        if self.decryptor.decrypt_file(
                            download_path, decrypted_path, keys
                        ):
                            os.remove(download_path)
                            download_path = decrypted_path
                            self._status(f'✅ EP {ep_num}: Decrypted successfully')
                        else:
                            self._status(f'⚠ EP {ep_num}: Decryption failed, keeping encrypted')
                    else:
                        self._status(f'⚠ EP {ep_num}: No content keys found')
                except Exception as e:
                    self._status(f'⚠ EP {ep_num}: Decryption error: {e}')
            else:
                self._status(f'⚠ EP {ep_num}: Missing PSSH or license URL')

        # Step 4: Convert TS → MP4
        if auto_convert and download_path.endswith('.ts') and self.converter.is_available:
            self._status(f'🔄 EP {ep_num}: Converting to MP4...')
            if self.converter.convert_ts_to_mp4(download_path, final_path):
                os.remove(download_path)
                self._status(f'✅ EP {ep_num}: Converted to MP4')
            else:
                self._status(f'⚠ EP {ep_num}: Conversion failed, keeping TS')
        elif download_path != final_path and not download_path.endswith('.enc.mp4'):
            if download_path.endswith('.dec.mp4'):
                os.rename(download_path, final_path)
            else:
                os.rename(download_path, final_path)

        self._status(f'✅ EP {ep_num}: Download complete')
        return True

    # ──────────────────────────────────────────────────────────
    # Download implementations
    # ──────────────────────────────────────────────────────────

    def _download_file(self, url: str, save_path: str,
                       ep_num: int = 0) -> bool:
        """Download a direct video file with progress."""
        success = False
        try:
            resp = self._session.get(url, stream=True, timeout=60)
            resp.raise_for_status()

            total_size = int(resp.headers.get('content-length', 0))
            downloaded = 0

            os.makedirs(os.path.dirname(save_path), exist_ok=True)

            with open(save_path, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                    if self.is_cancelled:
                        break

                    f.write(chunk)
                    downloaded += len(chunk)

                    if total_size > 0:
                        pct = int(downloaded / total_size * 100)
                        if ep_num:
                            self._status(
                                f'⬇ EP {ep_num}: '
                                f'{downloaded / 1e6:.1f} / {total_size / 1e6:.1f} MB '
                                f'({pct}%)'
                            )

            success = os.path.isfile(save_path) and os.path.getsize(save_path) > 0 and not self.is_cancelled
        except Exception as e:
            logger.error('Download failed: %s', e)
        finally:
            if not success and os.path.exists(save_path):
                try:
                    os.remove(save_path)
                except Exception:
                    pass
        return success

    def _download_m3u8(self, m3u8_url: str, save_path: str,
                       ep_num: int = 0) -> bool:
        """Download HLS (M3U8) stream by fetching segments."""
        success = False
        try:
            # Fetch playlist
            resp = self._session.get(m3u8_url, timeout=30)
            resp.raise_for_status()
            playlist = resp.text

            # Parse segment URLs
            base_url = m3u8_url.rsplit('/', 1)[0] + '/'
            segments = []

            for line in playlist.strip().split('\n'):
                line = line.strip()
                if line and not line.startswith('#'):
                    seg_url = line if line.startswith('http') else urljoin(base_url, line)
                    segments.append(seg_url)

            if not segments:
                # Check if it's a master playlist
                variant_match = re.findall(
                    r'(https?://[^\s]+\.m3u8[^\s]*)', playlist
                )
                if not variant_match:
                    variant_match = re.findall(
                        r'^(?!#)(.+\.m3u8.*)$', playlist, re.MULTILINE
                    )
                    variant_match = [urljoin(base_url, v) for v in variant_match]

                if variant_match:
                    # Use the last variant (usually highest quality)
                    return self._download_m3u8(variant_match[-1], save_path, ep_num)
                else:
                    self._status(f'❌ EP {ep_num}: No segments found in playlist')
                    return False

            # Download segments and concatenate
            total_segs = len(segments)
            self._status(f'⬇ EP {ep_num}: Downloading {total_segs} segments...')

            os.makedirs(os.path.dirname(save_path), exist_ok=True)

            with open(save_path, 'wb') as f:
                for i, seg_url in enumerate(segments):
                    if self.is_cancelled:
                        break

                    for retry in range(3):
                        try:
                            seg_resp = self._session.get(seg_url, timeout=30)
                            seg_resp.raise_for_status()
                            f.write(seg_resp.content)
                            break
                        except Exception as e:
                            if retry == 2:
                                logger.warning('Segment %d/%d failed: %s',
                                               i + 1, total_segs, e)
                            time.sleep(1)

                    if (i + 1) % 5 == 0 or i == total_segs - 1:
                        pct = int((i + 1) / total_segs * 100)
                        self._status(
                            f'⬇ EP {ep_num}: Segment {i + 1}/{total_segs} ({pct}%)'
                        )

            success = os.path.isfile(save_path) and os.path.getsize(save_path) > 0 and not self.is_cancelled
        except Exception as e:
            logger.error('M3U8 download failed: %s', e)
        finally:
            if 'segments' in locals() and segments and not success and os.path.exists(save_path):
                try:
                    os.remove(save_path)
                except Exception:
                    pass
        return success

    def _download_mpd(self, mpd_url: str, save_path: str,
                       ep_num: int = 0) -> bool:
        """
        Download DASH (MPD) stream.

        This downloads the init segment + media segments for video and audio,
        then merges them.
        """
        success = False
        try:
            # Fetch MPD manifest
            resp = self._session.get(mpd_url, timeout=30)
            resp.raise_for_status()
            mpd_text = resp.text
            base_url = mpd_url.rsplit('/', 1)[0] + '/'

            # Extract segment URLs from MPD
            # Look for SegmentTemplate or SegmentList patterns
            init_url, seg_urls = self._parse_mpd_segments(mpd_text, base_url)

            if not seg_urls:
                # Fallback: try to download the MPD URL directly as a media file
                self._status(f'⚠ EP {ep_num}: MPD parsing limited, trying direct download')
                return self._download_file(mpd_url, save_path, ep_num)

            total_segs = len(seg_urls)
            self._status(f'⬇ EP {ep_num}: Downloading {total_segs} DASH segments...')

            os.makedirs(os.path.dirname(save_path), exist_ok=True)

            with open(save_path, 'wb') as f:
                # Download init segment
                if init_url:
                    try:
                        init_resp = self._session.get(init_url, timeout=30)
                        f.write(init_resp.content)
                    except Exception as e:
                        logger.warning('Init segment failed: %s', e)

                # Download media segments
                for i, seg_url in enumerate(seg_urls):
                    if self.is_cancelled:
                        break

                    for retry in range(3):
                        try:
                            seg_resp = self._session.get(seg_url, timeout=30)
                            seg_resp.raise_for_status()
                            f.write(seg_resp.content)
                            break
                        except Exception as e:
                            if retry == 2:
                                logger.warning('Segment %d failed: %s', i + 1, e)
                            time.sleep(1)

                    if (i + 1) % 5 == 0 or i == total_segs - 1:
                        pct = int((i + 1) / total_segs * 100)
                        self._status(
                            f'⬇ EP {ep_num}: Segment {i + 1}/{total_segs} ({pct}%)'
                        )

            success = os.path.isfile(save_path) and os.path.getsize(save_path) > 0 and not self.is_cancelled
        except Exception as e:
            logger.error('MPD download failed: %s', e)
        finally:
            if not success and os.path.exists(save_path):
                try:
                    os.remove(save_path)
                except Exception:
                    pass
        return success

    def _parse_mpd_segments(self, mpd_text: str,
                            base_url: str) -> tuple:
        """Parse MPD manifest for segment URLs."""
        init_url = None
        seg_urls = []

        # Look for SegmentTemplate
        template_match = re.search(
            r'<SegmentTemplate[^>]+media="([^"]+)"[^>]*'
            r'(?:initialization="([^"]+)")?',
            mpd_text, re.I
        )
        if not template_match:
            template_match = re.search(
                r'<SegmentTemplate[^>]+initialization="([^"]+)"[^>]*'
                r'media="([^"]+)"',
                mpd_text, re.I
            )
            if template_match:
                template_match = type('Match', (), {
                    'group': lambda s, n: [None, template_match.group(2),
                                           template_match.group(1)][n]
                })()

        if template_match:
            media_template = template_match.group(1)
            init_template = template_match.group(2) if template_match.group(2) else None

            # Get timeline
            timeline_matches = re.findall(
                r'<S\s+(?:t="(\d+)")?\s*d="(\d+)"(?:\s+r="(\d+)")?\s*/?>',
                mpd_text
            )

            if timeline_matches:
                segment_number = 1
                for t, d, r in timeline_matches:
                    repeat = int(r) + 1 if r else 1
                    for _ in range(repeat):
                        seg_url = media_template.replace('$Number$', str(segment_number))
                        seg_url = seg_url.replace('$Time$', str(t if t else ''))
                        if not seg_url.startswith('http'):
                            seg_url = urljoin(base_url, seg_url)
                        seg_urls.append(seg_url)
                        segment_number += 1
            else:
                # Try with number range
                start_match = re.search(
                    r'startNumber="(\d+)"', mpd_text
                )
                start = int(start_match.group(1)) if start_match else 1

                # Estimate segment count from duration
                duration_match = re.search(
                    r'mediaPresentationDuration="PT(\d+(?:\.\d+)?)S"',
                    mpd_text, re.I
                )
                seg_duration_match = re.search(
                    r'duration="(\d+)".*?timescale="(\d+)"',
                    mpd_text
                )

                if duration_match and seg_duration_match:
                    total_dur = float(duration_match.group(1))
                    seg_dur = int(seg_duration_match.group(1))
                    timescale = int(seg_duration_match.group(2))
                    seg_dur_s = seg_dur / timescale
                    num_segs = int(total_dur / seg_dur_s) + 1

                    for n in range(start, start + num_segs):
                        seg_url = media_template.replace('$Number$', str(n))
                        if not seg_url.startswith('http'):
                            seg_url = urljoin(base_url, seg_url)
                        seg_urls.append(seg_url)

            if init_template:
                init_url = init_template
                if not init_url.startswith('http'):
                    init_url = urljoin(base_url, init_url)

        # Fallback: SegmentList / BaseURL
        if not seg_urls:
            seg_urls_raw = re.findall(
                r'<SegmentURL\s+media="([^"]+)"', mpd_text
            )
            for s in seg_urls_raw:
                url = s if s.startswith('http') else urljoin(base_url, s)
                seg_urls.append(url)

            init_match = re.search(
                r'<Initialization\s+sourceURL="([^"]+)"', mpd_text
            )
            if init_match:
                init_url = init_match.group(1)
                if not init_url.startswith('http'):
                    init_url = urljoin(base_url, init_url)

        return init_url, seg_urls
