import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import json
import re
import asyncio
import subprocess
from typing import Optional, List, Dict, Any
from pathlib import Path
from urllib.parse import unquote
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query, HTTPException, Body, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from starlette.background import BackgroundTask
from fastapi.middleware.cors import CORSMiddleware
from downloader import HongguoClient, DownloadManager, extract_series_id, pick_windows_folder_dialog, sanitize_filename
from dramabox_client import DramaboxClient
from iqiyi_client import IQIYIClient
from wetv_client import WeTVClient
from kisskh_client import KissKHClient
from youku_client import YoukuClient
from bilibili_client import BilibiliClient
from subtitle_service import SubtitleService
from dubbing_service import DubbingService
from update_service import update_service, CURRENT_VERSION
from license_service import license_service
from telegram_bot_service import telegram_bot_service
from payway_service import payway_service

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
DEFAULT_DOWNLOAD_DIR = os.path.join(BASE_DIR, "downloads")
os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(DEFAULT_DOWNLOAD_DIR, exist_ok=True)

client = HongguoClient()
db_client = DramaboxClient()
iq_client = IQIYIClient()
wetv_client = WeTVClient()
kisskh_client = KissKHClient()
youku_client = YoukuClient()
bilibili_client = BilibiliClient()
subtitle_service = SubtitleService()
dubbing_service = DubbingService()
download_manager = DownloadManager(default_download_dir=DEFAULT_DOWNLOAD_DIR, max_workers=4)

active_subtitle_jobs: Dict[str, Any] = {}

active_websockets: List[WebSocket] = []
ws_loop = None

def broadcast_status_sync(status_data: Dict):
    global ws_loop
    if ws_loop and active_websockets:
        asyncio.run_coroutine_threadsafe(broadcast_status(status_data), ws_loop)

async def broadcast_status(status_data: Dict):
    disconnected = []
    msg = json.dumps({"type": "progress", "data": status_data})
    for ws in active_websockets:
        try:
            await ws.send_text(msg)
        except Exception:
            disconnected.append(ws)
    for ws in disconnected:
        if ws in active_websockets:
            active_websockets.remove(ws)

download_manager.register_listener(broadcast_status_sync)

@asynccontextmanager
async def lifespan(app: FastAPI):
    global ws_loop
    ws_loop = asyncio.get_running_loop()
    if os.getenv("RENDER", "").strip().lower() != "true":
        try:
            telegram_bot_service.start_background()
        except Exception as e:
            print(f"[Lifespan] Warning: Telegram bot failed to start: {e}")
    yield
    try:
        telegram_bot_service.stop()
    except Exception:
        pass

app = FastAPI(title="Hongguo Short Drama Downloader API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── API Routes ────────────────────────────────────────────────────────

@app.get("/api/home")
async def get_home():
    """Returns homepage sections matching hongguoduanju.com discovery UI."""
    sections = client.get_homepage_sections()
    return {"sections": sections}


@app.get("/api/hongguo/genres")
async def get_hongguo_genres():
    """Returns list of Hongguo categories and popular genre tags in clean Khmer."""
    return {
        "genres": [
            {"id": "real-drama", "name": "រឿងភាគមនុស្សពិត (800+ រឿង)"},
            {"id": "ai-drama", "name": "រឿងភាគ AI (800+ រឿង)"},
            {"id": "comic-drama", "name": "រឿងភាគគំនូរជីវចល (800+ រឿង)"},
            {"id": "comic", "name": "រឿងគំនូរពិសេស (70+ រឿង)"},
            {"id": "featured", "name": "រឿងពេញនិយមប្រចាំថ្ងៃ"},
            {"id": "战神", "name": "ស្តេចសង្គ្រាម"},
            {"id": "重生", "name": "ចាប់ជាតិថ្មី"},
            {"id": "都市", "name": "ទីក្រុងសម័យថ្មី"},
            {"id": "豪门", "name": "មហាសេដ្ឋីអភិជន"},
            {"id": "神医", "name": "កំពូលគ្រូពេទ្យទេព"},
            {"id": "龙王", "name": "ស្តេចនាគរាជ"},
            {"id": "穿越", "name": "ឆ្លងភពឆ្លងសម័យ"},
            {"id": "仙侠", "name": "ទេវកថានិព្វាន"},
            {"id": "古装", "name": "រឿងបុរាណ"},
            {"id": "甜宠", "name": "ស្នេហាផ្អែមល្ហែម"}
        ]
    }


@app.get("/api/category/{cat_name}")
async def get_category(cat_name: str, page: int = Query(1, ge=1)):
    """Fetch dramas by category slug or keyword tag with full pagination."""
    clean_cat = cat_name.strip()
    if clean_cat.lower() == "kisskh":
        return kisskh_client.get_category_dramas(cat_id="all", page=page)

    if clean_cat == "featured":
        sections = client.get_homepage_sections()
        all_vids = []
        for s in sections:
            all_vids.extend(s.get("videos", []))
        seen = set()
        dedup = []
        for v in all_vids:
            if v["series_id"] not in seen:
                seen.add(v["series_id"])
                dedup.append(v)
        return {"category": clean_cat, "items": dedup, "page": 1, "pages": 1, "total": len(dedup), "has_more": False}

    if clean_cat in ["战神", "重生", "都市", "豪门", "神医", "龙王", "穿越", "仙侠", "古装", "甜宠", "逆袭", "赘婿"]:
        items = client.search_dramas(clean_cat)
        return {"category": clean_cat, "items": items, "page": 1, "pages": 1, "total": len(items), "has_more": False}

    target_cat = "real-drama" if clean_cat in ["all", ""] else clean_cat
    res = client.get_category_dramas(category_type=target_cat, page=page)
    if not res.get("items"):
        items = client.search_dramas(clean_cat)
        return {"category": clean_cat, "items": items, "page": page, "pages": 1, "total": len(items), "has_more": False}

    return {
        "category": target_cat,
        "items": res.get("items", []),
        "page": res.get("page", page),
        "pages": res.get("pages", 1),
        "total": res.get("total", len(res.get("items", []))),
        "has_more": res.get("has_more", False)
    }


# ─── DRAMABOX DISCOVERY ENDPOINTS ───────────────────────────────────────

@app.get("/api/dramabox/genres")
async def get_dramabox_genres():
    """Returns list of all DramaBox genre categories."""
    genres = db_client.get_genres()
    return {"genres": genres}


@app.get("/api/dramabox/genres/{type_two_id}")
async def get_dramabox_genre_dramas(type_two_id: str, page: int = Query(1, ge=1)):
    """Returns dramas belonging to a DramaBox genre with pagination."""
    res = db_client.get_genre_dramas(type_two_id, page=page)
    return res


@app.get("/api/dramabox/featured")
async def get_dramabox_featured():
    """Returns featured / trending DramaBox titles."""
    items = db_client.get_featured_dramas()
    return {"items": items}


@app.get("/api/dramabox/detail/{book_id}")
async def get_dramabox_detail(book_id: str):
    """Returns full DramaBox drama detail with all episodes."""
    try:
        clean_id = DramaboxClient.extract_book_id(book_id) or book_id
        detail = db_client.get_drama_detail(clean_id)
        return detail
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


# ─── IQIYI DISCOVERY ENDPOINTS ──────────────────────────────────────────

@app.get("/api/iqiyi/genres")
async def get_iqiyi_genres():
    return {"genres": iq_client.get_genres()}


@app.get("/api/iqiyi/cookie-status")
async def get_iqiyi_cookie_status():
    """Check current iQIYI cookie count and VIP auth status."""
    return iq_client.get_cookie_status()


@app.post("/api/iqiyi/save-cookies")
async def save_iqiyi_cookies(payload: Dict[str, Any] = Body(...)):
    """Save raw cookie string or Netscape cookies.txt content."""
    cookie_str = payload.get("cookie_string", "").strip()
    if not cookie_str:
        raise HTTPException(status_code=400, detail="Empty cookie string provided")

    count = iq_client.load_cookie_string(cookie_str)
    if count == 0:
        raise HTTPException(status_code=400, detail="No valid cookies recognized. Paste 'name=val; name2=val2' or cookies.txt format.")

    # Sync to download_manager's iQIYI client
    download_manager.iqiyi_client.session.cookies.clear()
    for c in iq_client.session.cookies:
        download_manager.iqiyi_client.session.cookies.set(
            c.name, c.value, domain=c.domain, path=c.path
        )
    download_manager.iqiyi_client._sync_cookies_to_bypass()

    return {
        "status": "success",
        "cookies_loaded": count,
        "cookie_status": iq_client.get_cookie_status(),
        "message": f"Successfully loaded and saved {count} cookies"
    }


@app.post("/api/iqiyi/refresh-cookies")
async def refresh_iqiyi_cookies():
    """Re-read iQIYI cookies from file or user's browser."""
    loop = asyncio.get_running_loop()
    browser = await loop.run_in_executor(None, iq_client.refresh_browser_cookies)
    
    # Sync to download_manager
    if browser:
        download_manager.iqiyi_client.session.cookies.clear()
        for c in iq_client.session.cookies:
            download_manager.iqiyi_client.session.cookies.set(
                c.name, c.value, domain=c.domain, path=c.path
            )
        download_manager.iqiyi_client._sync_cookies_to_bypass()
        return {
            "status": "success",
            "browser": browser,
            "cookie_status": iq_client.get_cookie_status(),
            "message": f"Cookies refreshed from {browser}"
        }
    return {
        "status": "not_found",
        "browser": None,
        "cookie_status": iq_client.get_cookie_status(),
        "message": "No iQIYI cookies found. Chrome v130+ requires Admin rights or pasting cookies into the Cookies dialog."
    }

@app.get("/api/iqiyi/category/{channel_id}")
async def get_iqiyi_category(channel_id: str, page: int = Query(1, ge=1)):
    res = iq_client.get_category_dramas(channel_id=channel_id, page=page, page_size=24)
    return res


@app.get("/api/iqiyi/featured")
async def get_iqiyi_featured():
    res = iq_client.get_category_dramas(channel_id="2", page=1, page_size=24)
    items = res.get("items")
    if items:
        return {"items": items}
    return {
        "items": [
            {
                "series_id": "https://www.iqiyi.com/a_19rrh8vyqd.html",
                "title": "狂飙 (The Knockout)",
                "cover": "https://pic0.iqiyipic.com/image/20230114/46/61/a_100484797_m_601_m12.jpg",
                "badge": "iQIYI • 39 ភាគពេញ",
                "episode_cnt": 39,
                "platform": "iqiyi"
            },
            {
                "series_id": "https://www.iqiyi.com/a_19rrhb4hbd.html",
                "title": "苍兰诀 (Love Between Fairy and Devil)",
                "cover": "https://pic0.iqiyipic.com/image/20220809/0a/e7/a_100465545_m_601_m14.jpg",
                "badge": "iQIYI • 36 ភាគពេញ",
                "episode_cnt": 36,
                "platform": "iqiyi"
            },
            {
                "series_id": "https://www.iqiyi.com/a_19rrhb60y5.html",
                "title": "莲花楼 (Mysterious Lotus Casebook)",
                "cover": "https://pic8.iqiyipic.com/image/20230723/2d/7b/a_100511874_m_601_m14.jpg",
                "badge": "iQIYI • 40 ភាគពេញ",
                "episode_cnt": 40,
                "platform": "iqiyi"
            },
            {
                "series_id": "https://www.iqiyi.com/a_19rrhb09ed.html",
                "title": "卿卿日常 (New Life Begins)",
                "cover": "https://pic1.iqiyipic.com/image/20221110/6c/e2/a_100478148_m_601_m10.jpg",
                "badge": "iQIYI • 40 ភាគពេញ",
                "episode_cnt": 40,
                "platform": "iqiyi"
            }
        ]
    }


# ─── WETV / TENCENT VIDEO ENDPOINTS ─────────────────────────────────────

@app.get("/api/wetv/genres")
async def get_wetv_genres():
    return {"genres": wetv_client.get_genres()}

@app.get("/api/wetv/category/{channel_id}")
async def get_wetv_category(channel_id: str = "drama", page: int = Query(1, ge=1)):
    res = wetv_client.get_category_dramas(channel_id=channel_id, page=page, page_size=24)
    return res

@app.get("/api/wetv/featured")
async def get_wetv_featured():
    return wetv_client.get_category_dramas(channel_id="drama", page=1, page_size=24)


# ─── KISSKH (KISSKH.DO) DISCOVERY ENDPOINTS ─────────────────────────────

@app.get("/api/kisskh/genres")
async def get_kisskh_genres():
    return {"genres": kisskh_client.get_genres()}

@app.get("/api/kisskh/category/{cat_id}")
async def get_kisskh_category(cat_id: str = "all", page: int = Query(1, ge=1)):
    res = kisskh_client.get_category_dramas(cat_id=cat_id, page=page, page_size=24)
    return res

@app.get("/api/kisskh/featured")
async def get_kisskh_featured():
    return kisskh_client.get_category_dramas(cat_id="all", page=1, page_size=24)

@app.get("/api/kisskh/detail/{drama_id}")
async def get_kisskh_detail(drama_id: str):
    try:
        detail = kisskh_client.get_series_detail(drama_id)
        return detail
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


# ─── YOUKU (YOUKU.COM) DISCOVERY ENDPOINTS ──────────────────────────────

@app.get("/api/youku/genres")
async def get_youku_genres():
    return {"genres": youku_client.get_genres()}

@app.get("/api/youku/category/{cat_id}")
async def get_youku_category(cat_id: str = "drama", page: int = Query(1, ge=1)):
    return youku_client.get_category_dramas(cat_id=cat_id, page=page, page_size=24)

@app.get("/api/youku/featured")
async def get_youku_featured():
    return youku_client.get_category_dramas(cat_id="drama", page=1, page_size=24)

@app.get("/api/youku/detail/{show_id}")
async def get_youku_detail(show_id: str):
    try:
        detail = youku_client.get_series_detail(show_id)
        return detail
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


# ─── BILIBILI (BILIBILI.COM) DISCOVERY ENDPOINTS ────────────────────────

@app.get("/api/bilibili/genres")
async def get_bilibili_genres():
    return {"genres": bilibili_client.get_genres()}

@app.get("/api/bilibili/category/{cat_id}")
async def get_bilibili_category(cat_id: str = "anime", page: int = Query(1, ge=1)):
    return bilibili_client.get_category_dramas(cat_id=cat_id, page=page, page_size=24)

@app.get("/api/bilibili/featured")
async def get_bilibili_featured():
    return bilibili_client.get_category_dramas(cat_id="anime", page=1, page_size=24)

@app.get("/api/bilibili/detail/{season_id}")
async def get_bilibili_detail(season_id: str):
    try:
        detail = bilibili_client.get_series_detail(season_id)
        return detail
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


# ─── MULTI-PLATFORM SEARCH & DETAIL ─────────────────────────────────────

@app.get("/api/search")
async def search(q: str = Query(..., min_length=1), platform: Optional[str] = Query(None)):
    """
    Unified smart search:
    - Automatically detects Youku URLs or video IDs
    - Automatically detects Bilibili URLs, BVIDs, or Season IDs
    - Automatically detects WeTV / Tencent Video URLs or CIDs
    - Automatically detects DramaBox URLs or numeric IDs
    - Automatically detects Hongguo Duanju URLs or series IDs
    - Automatically detects iQIYI URLs
    - Combines cross-platform results for keyword queries
    """
    clean_q = q.strip()

    clean_strip = clean_q.rstrip("/").lower()

    # 00-0. Bilibili Global (Bstation) Homepage detection
    if any(clean_strip == h or clean_strip.startswith(h) for h in [
        "https://www.bilibili.tv/en", "https://www.bilibili.tv",
        "http://www.bilibili.tv/en", "http://www.bilibili.tv",
        "https://bilibili.tv/en", "https://bilibili.tv",
        "bilibili.tv", "bilibili.tv/en", "www.bilibili.tv",
        "https://www.bilibili.com", "http://www.bilibili.com", "bilibili.com"
    ]) or (("bilibili.tv" in clean_strip or "bilibili.com" in clean_strip) and not any(k in clean_strip for k in ["/play/", "/video/", "/bangumi/", "bv", "av", "ss", "ep"]) and not re.search(r'BV[0-9a-zA-Z]{10}', clean_q)):
        timeline_items = bilibili_client.get_global_timeline()
        return {
            "is_direct_drama": False,
            "platform": "bilibili",
            "results": timeline_items
        }

    # 00-0b. Youku Homepage & Channel detection
    if any(clean_strip == h or clean_strip.startswith(h) for h in [
        "https://www.youku.com/ku/webhome",
        "http://www.youku.com/ku/webhome",
        "https://youku.com/ku/webhome",
        "https://www.youku.com/channel/webhome",
        "https://www.youku.com",
        "http://www.youku.com",
        "https://youku.com",
        "http://youku.com",
        "https://www.youku.tv",
        "https://youku.tv",
        "https://v.youku.com",
        "youku.com",
        "youku.tv"
    ]) or (("youku.com" in clean_strip or "youku.tv" in clean_strip) and not any(k in clean_q for k in ["id_X", "/v_show/", "youku.tv/v/"]) and not re.search(r'X[a-zA-Z0-9+=]{10,}', clean_q)):
        return {
            "is_direct_drama": False,
            "platform": "youku",
            "results": youku_client.get_featured()
        }

    # 00-1. Youku URL detection
    if platform == "youku" or (YoukuClient and YoukuClient.is_youku(clean_q)):
        if any(k in clean_q for k in ["id_X", "/v_show/", "X", "youku.tv/v/"]):
            try:
                detail = youku_client.get_series_detail(clean_q)
                ep_list = detail.get("episodes", [])
                if ep_list and len(ep_list) > 0 and detail.get("title") != "Youku Drama":
                    return {
                        "is_direct_drama": True,
                        "platform": "youku",
                        "drama": detail,
                        "results": [{
                            "series_id": detail.get("series_id", clean_q),
                            "title": detail.get("title", "Youku Drama"),
                            "cover": detail.get("cover", ""),
                            "badge": detail.get("badge", f"Youku • {len(ep_list)} ភាគ"),
                            "episode_cnt": len(ep_list),
                            "intro": detail.get("intro", ""),
                            "tags": detail.get("tags", ["Youku"]),
                            "platform": "youku"
                        }]
                    }
            except Exception as e:
                print(f"[Search] Youku error: {e}")

    # 00-2. Bilibili URL detection
    if platform == "bilibili" or (BilibiliClient and BilibiliClient.is_bilibili(clean_q)):
        id_type, id_val = BilibiliClient.extract_id(clean_q)
        if id_val or any(k in clean_q.lower() for k in ["/play/", "/video/", "/bangumi/", "bv", "ss", "ep"]):
            try:
                detail = bilibili_client.get_series_detail(clean_q)
                ep_list = detail.get("episodes", [])
                if ep_list and len(ep_list) > 0 and detail.get("title") != "Bilibili Video":
                    return {
                        "is_direct_drama": True,
                        "platform": "bilibili",
                        "drama": detail,
                        "results": [{
                            "series_id": detail.get("series_id", clean_q),
                            "title": detail.get("title", "Bilibili Anime"),
                            "cover": detail.get("cover", ""),
                            "badge": detail.get("badge", f"Bilibili • {len(ep_list)} ភាគ"),
                            "episode_cnt": len(ep_list),
                            "intro": detail.get("intro", ""),
                            "tags": detail.get("tags", ["Bilibili"]),
                            "platform": "bilibili"
                        }]
                    }
            except Exception as e:
                print(f"[Search] Bilibili error: {e}")

    # 00. KissKH (kisskh.do) URL detection
    if platform == "kisskh" or KissKHClient.is_kisskh(clean_q):
        d_id, _ = KissKHClient.extract_drama_id_and_ep(clean_q)
        if d_id:
            try:
                detail = kisskh_client.get_series_detail(clean_q)
                ep_list = detail.get("episodes", [])
                return {
                    "is_direct_drama": True,
                    "platform": "kisskh",
                    "drama": detail,
                    "results": [{
                        "series_id": detail.get("series_id", str(d_id)),
                        "title": detail.get("title", "KissKH Drama"),
                        "cover": detail.get("cover", ""),
                        "badge": detail.get("badge", f"KissKH • {len(ep_list)} ភាគ"),
                        "episode_cnt": len(ep_list),
                        "intro": detail.get("intro", ""),
                        "tags": detail.get("tags", ["KissKH"]),
                        "platform": "kisskh"
                    }]
                }
            except Exception as e:
                print(f"[Search] KissKH error: {e}")

    # 0. WeTV / Tencent Video URL detection
    if platform == "wetv" or WeTVClient.is_wetv(clean_q):
        cid_check, _ = WeTVClient.extract_cid_and_vid(clean_q)
        if cid_check:
            try:
                detail = wetv_client.get_series_detail(clean_q)
                ep_list = detail.get("episodes", [])
                return {
                    "is_direct_drama": True,
                    "platform": "wetv",
                    "drama": detail,
                    "results": [{
                        "series_id": detail.get("series_id", clean_q),
                        "title": detail.get("title", "WeTV Drama"),
                        "cover": detail.get("cover", ""),
                        "badge": detail.get("badge", f"WeTV • {len(ep_list)} ភាគ"),
                        "episode_cnt": len(ep_list),
                        "intro": detail.get("intro", ""),
                        "tags": detail.get("tags", ["WeTV"]),
                        "platform": "wetv"
                    }]
                }
            except Exception as e:
                print(f"[Search] WeTV error: {e}")

    # 0a. iQIYI URL detection
    if platform == "iqiyi" or IQIYIClient.is_iqiyi(clean_q):
        try:
            detail = iq_client.get_series_detail(clean_q)
            ep_list = []
            for ep in detail.get("episodes", []):
                ep_list.append({
                    "index": ep.get("index"),
                    "id": ep.get("play_url", ""),
                    "chapter_id": ep.get("play_url", ""),
                    "title": ep.get("title"),
                    "is_locked": False,
                    "unlocked": True,
                    "is_vip": bool(ep.get("is_vip", False)),
                    "tvid": ep.get("tvid", ""),
                    "vid": ep.get("vid", ""),
                    "video_url": ep.get("play_url", ""),
                    "badge": "VIP" if ep.get("is_vip") else "iQIYI"
                })
            res_detail = {
                "platform": "iqiyi",
                "series_id": clean_q,
                "book_id": detail.get("album_id", clean_q),
                "title": detail.get("title", "iQIYI Drama"),
                "cover": detail.get("cover", ""),
                "badge": f"iQIYI • {len(ep_list)} ភាគពេញ",
                "episode_count": len(ep_list),
                "unlocked_count": len(ep_list),
                "intro": detail.get("intro", ""),
                "tags": ["iQIYI", "Drama"],
                "episodes": ep_list
            }
            return {
                "is_direct_drama": True,
                "platform": "iqiyi",
                "drama": res_detail,
                "results": [{
                    "series_id": clean_q,
                    "title": detail.get("title", "iQIYI Drama"),
                    "cover": detail.get("cover", ""),
                    "badge": f"iQIYI • {len(ep_list)} ភាគពេញ",
                    "episode_cnt": len(ep_list),
                    "intro": "",
                    "tags": ["iQIYI"],
                    "platform": "iqiyi"
                }]
            }
        except Exception as e:
            print(f"[Search] iQIYI error: {e}")

    # 0a. ReelShort URL detection
    if platform == "reelshort" or "reelshort.com" in clean_q.lower():
        if download_manager.rs_bypass:
            try:
                title, eps, cover = download_manager.rs_bypass.scraper.get_drama_info(clean_q)
                ep_list = []
                for i, ep in enumerate(eps, 1):
                    ep_list.append({
                        "index": ep.get("episode", i),
                        "id": ep.get("url", ""),
                        "chapter_id": ep.get("url", ""),
                        "title": ep.get("title", f"Episode {i}"),
                        "is_locked": False,
                        "unlocked": True,
                        "video_url": "",
                        "badge": "ReelShort"
                    })
                detail = {
                    "platform": "reelshort",
                    "series_id": clean_q,
                    "book_id": clean_q,
                    "title": title or "ReelShort Drama",
                    "cover": cover,
                    "badge": f"ReelShort • {len(ep_list)} ភាគពេញ",
                    "episode_count": len(ep_list),
                    "unlocked_count": len(ep_list),
                    "intro": "",
                    "tags": ["ReelShort", "Bypass"],
                    "episodes": ep_list
                }
                return {
                    "is_direct_drama": True,
                    "platform": "reelshort",
                    "drama": detail,
                    "results": [{
                        "series_id": clean_q,
                        "title": title or "ReelShort Drama",
                        "cover": cover,
                        "badge": f"ReelShort • {len(ep_list)} ភាគពេញ",
                        "episode_cnt": len(ep_list),
                        "intro": "",
                        "tags": ["ReelShort"],
                        "platform": "reelshort"
                    }]
                }
            except Exception as e:
                print(f"[Search] ReelShort error: {e}")

    # 0b. ShortTV / ShortMax URL detection
    if platform == "shorttv" or any(d in clean_q.lower() for d in ["shorttv.net", "shortmax.com"]):
        if download_manager.st_bypass:
            try:
                title, eps, cover = download_manager.st_bypass.get_drama_info(clean_q)
                ep_list = []
                for i, ep in enumerate(eps, 1):
                    ep_list.append({
                        "index": ep.get("episode", i),
                        "id": ep.get("url", ""),
                        "chapter_id": ep.get("url", ""),
                        "title": ep.get("title", f"Episode {i}"),
                        "is_locked": False,
                        "unlocked": True,
                        "video_url": "",
                        "badge": "ShortTV"
                    })
                detail = {
                    "platform": "shorttv",
                    "series_id": clean_q,
                    "book_id": clean_q,
                    "title": title or "ShortTV Drama",
                    "cover": cover,
                    "badge": f"ShortTV • {len(ep_list)} ភាគពេញ",
                    "episode_count": len(ep_list),
                    "unlocked_count": len(ep_list),
                    "intro": "",
                    "tags": ["ShortTV", "Bypass"],
                    "episodes": ep_list
                }
                return {
                    "is_direct_drama": True,
                    "platform": "shorttv",
                    "drama": detail,
                    "results": [{
                        "series_id": clean_q,
                        "title": title or "ShortTV Drama",
                        "cover": cover,
                        "badge": f"ShortTV • {len(ep_list)} ភាគពេញ",
                        "episode_cnt": len(ep_list),
                        "intro": "",
                        "tags": ["ShortTV"],
                        "platform": "shorttv"
                    }]
                }
            except Exception as e:
                print(f"[Search] ShortTV error: {e}")

    # 1. DramaBox URL or ID detection
    if platform == "dramabox" or DramaboxClient.is_dramabox(clean_q):
        db_id = DramaboxClient.extract_book_id(clean_q)
        if db_id:
            try:
                detail = db_client.get_drama_detail(db_id)
                return {
                    "is_direct_drama": True,
                    "platform": "dramabox",
                    "drama": detail,
                    "results": [{
                        "series_id": detail["series_id"],
                        "book_id": detail["book_id"],
                        "title": detail["title"],
                        "cover": detail["cover"],
                        "badge": f"DramaBox • {detail['episode_count']} ភាគពេញ",
                        "episode_cnt": detail["episode_count"],
                        "intro": detail["intro"],
                        "tags": detail["tags"],
                        "platform": "dramabox"
                    }]
                }
            except Exception as exc:
                print(f"[Search] DramaBox direct lookup failed: {exc}")

        # Keyword search on DramaBox
        db_results = db_client.search_dramas(clean_q)
        for r in db_results:
            r["platform"] = "dramabox"
        return {"is_direct_drama": False, "platform": "dramabox", "results": db_results}

    # 2. Hongguo direct link or ID detection
    sid = extract_series_id(clean_q)
    if sid:
        detail = client.get_series_detail(sid)
        if detail:
            return {
                "is_direct_drama": True,
                "platform": "hongguo",
                "drama": detail,
                "results": [{
                    "series_id": sid,
                    "title": detail["title"],
                    "cover": detail["cover"],
                    "badge": f"{detail['episode_count']} ភាគពេញ",
                    "episode_cnt": detail["episode_count"],
                    "intro": detail["intro"],
                    "tags": detail["tags"],
                    "platform": "hongguo"
                }]
            }

    # 3. Universal Search (or platform-filtered when platform is specified)
    async def _safe_search(fn, platform_name):
        try:
            res = await asyncio.to_thread(fn, clean_q)
            for r in res:
                r["platform"] = platform_name
            return res
        except Exception as exc:
            print(f"[Search] {platform_name} error: {exc}")
            return []

    plat_filter = (platform or "").strip().lower()
    search_map = {
        "hongguo": client.search_dramas,
        "dramabox": db_client.search_dramas,
        "iqiyi": iq_client.search_dramas,
        "kisskh": kisskh_client.search_dramas,
        "youku": youku_client.search_dramas,
        "bilibili": bilibili_client.search_dramas,
    }
    if plat_filter in search_map:
        res = await _safe_search(search_map[plat_filter], plat_filter)
        return {"is_direct_drama": False, "platform": plat_filter, "results": res}

    results_lists = await asyncio.gather(
        _safe_search(client.search_dramas, "hongguo"),
        _safe_search(db_client.search_dramas, "dramabox"),
        _safe_search(iq_client.search_dramas, "iqiyi"),
        _safe_search(kisskh_client.search_dramas, "kisskh"),
        _safe_search(youku_client.search_dramas, "youku"),
        _safe_search(bilibili_client.search_dramas, "bilibili")
    )
    hg_results, db_results, iq_results, kisskh_results, youku_results, bilibili_results = results_lists

    if any(c.isascii() for c in clean_q):
        combined = kisskh_results + db_results + hg_results + iq_results + youku_results + bilibili_results
    else:
        combined = hg_results + kisskh_results + youku_results + bilibili_results + db_results + iq_results
    return {"is_direct_drama": False, "results": combined}


@app.get("/api/drama/{series_id:path}")
async def get_drama(series_id: str, platform: Optional[str] = Query(None)):
    """Returns full series metadata, episode count, and episode list for any platform."""
    clean_id = series_id.strip()

    # Youku check
    if platform == "youku" or YoukuClient.is_youku(clean_id):
        try:
            detail = youku_client.get_series_detail(clean_id)
            return detail
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Youku series failed: {str(e)}")

    # Bilibili check
    if platform == "bilibili" or BilibiliClient.is_bilibili(clean_id):
        try:
            detail = bilibili_client.get_series_detail(clean_id)
            return detail
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Bilibili series failed: {str(e)}")

    # KissKH check
    if platform == "kisskh" or KissKHClient.is_kisskh(clean_id):
        try:
            detail = kisskh_client.get_series_detail(clean_id)
            return detail
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"KissKH series failed: {str(e)}")

    # WeTV check
    if platform == "wetv" or WeTVClient.is_wetv(clean_id):
        try:
            detail = wetv_client.get_series_detail(clean_id)
            return detail
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"WeTV series failed: {str(e)}")

    # iQIYI check
    if platform == "iqiyi" or IQIYIClient.is_iqiyi(clean_id):
        try:
            detail = iq_client.get_series_detail(clean_id)
            ep_list = []
            for ep in detail.get("episodes", []):
                ep_list.append({
                    "index": ep.get("index"),
                    "id": ep.get("play_url", ""),
                    "chapter_id": ep.get("play_url", ""),
                    "title": ep.get("title"),
                    "is_locked": False,
                    "unlocked": True,
                    "is_vip": bool(ep.get("is_vip", False)),
                    "tvid": ep.get("tvid", ""),
                    "vid": ep.get("vid", ""),
                    "video_url": ep.get("play_url", ""),
                    "badge": "VIP" if ep.get("is_vip") else "iQIYI"
                })
            return {
                "platform": "iqiyi",
                "series_id": clean_id,
                "book_id": detail.get("album_id", clean_id),
                "title": detail.get("title", "iQIYI Drama"),
                "cover": detail.get("cover", ""),
                "badge": f"iQIYI • {len(ep_list)} ភាគពេញ",
                "episode_count": len(ep_list),
                "unlocked_count": len(ep_list),
                "intro": detail.get("intro", ""),
                "tags": ["iQIYI", "Drama"],
                "episodes": ep_list
            }
        except Exception as e:
            print(f"[Drama] iQIYI error: {e}")

    # ReelShort check
    if platform == "reelshort" or "reelshort.com" in clean_id.lower():
        if download_manager.rs_bypass:
            try:
                title, eps, cover = download_manager.rs_bypass.scraper.get_drama_info(clean_id)
                ep_list = []
                for i, ep in enumerate(eps, 1):
                    ep_list.append({
                        "index": ep.get("episode", i),
                        "id": ep.get("url", ""),
                        "chapter_id": ep.get("url", ""),
                        "title": ep.get("title", f"Episode {i}"),
                        "is_locked": False,
                        "unlocked": True,
                        "video_url": "",
                        "badge": "ReelShort"
                    })
                return {
                    "platform": "reelshort",
                    "series_id": clean_id,
                    "book_id": clean_id,
                    "title": title or "ReelShort Drama",
                    "cover": cover,
                    "badge": f"ReelShort • {len(ep_list)} ភាគពេញ",
                    "episode_count": len(ep_list),
                    "unlocked_count": len(ep_list),
                    "intro": "",
                    "tags": ["ReelShort", "Bypass"],
                    "episodes": ep_list
                }
            except Exception as e:
                print(f"[Drama] ReelShort error: {e}")

    # ShortTV check
    if platform == "shorttv" or any(d in clean_id.lower() for d in ["shorttv.net", "shortmax.com"]):
        if download_manager.st_bypass:
            try:
                title, eps, cover = download_manager.st_bypass.get_drama_info(clean_id)
                ep_list = []
                for i, ep in enumerate(eps, 1):
                    ep_list.append({
                        "index": ep.get("episode", i),
                        "id": ep.get("url", ""),
                        "chapter_id": ep.get("url", ""),
                        "title": ep.get("title", f"Episode {i}"),
                        "is_locked": False,
                        "unlocked": True,
                        "video_url": "",
                        "badge": "ShortTV"
                    })
                return {
                    "platform": "shorttv",
                    "series_id": clean_id,
                    "book_id": clean_id,
                    "title": title or "ShortTV Drama",
                    "cover": cover,
                    "badge": f"ShortTV • {len(ep_list)} ភាគពេញ",
                    "episode_count": len(ep_list),
                    "unlocked_count": len(ep_list),
                    "intro": "",
                    "tags": ["ShortTV", "Bypass"],
                    "episodes": ep_list
                }
            except Exception as e:
                print(f"[Drama] ShortTV error: {e}")

    # DramaBox check
    if platform == "dramabox" or DramaboxClient.is_dramabox(clean_id):
        book_id = DramaboxClient.extract_book_id(clean_id) or clean_id
        try:
            return db_client.get_drama_detail(book_id)
        except Exception:
            pass

    # Try Hongguo
    detail = client.get_series_detail(clean_id)
    if detail:
        detail["platform"] = "hongguo"
        return detail

    # Fallback to DramaBox
    try:
        book_id = DramaboxClient.extract_book_id(clean_id) or clean_id
        detail = db_client.get_drama_detail(book_id)
        if detail:
            return detail
    except Exception:
        pass

    raise HTTPException(status_code=404, detail="Drama not found or could not be loaded")


@app.get("/api/stream/{stream_path:path}")
async def get_stream_url(
    stream_path: str,
    vid: Optional[str] = Query(None),
    platform: Optional[str] = Query(None),
    series_title: Optional[str] = Query(None),
    title: Optional[str] = Query(None),
    index: Optional[int] = Query(None)
):
    """Returns playable stream URL for in-app preview across all supported platforms."""
    clean_target = unquote(stream_path.strip())
    if clean_target.startswith("http:/") and not clean_target.startswith("http://"):
        clean_target = "http://" + clean_target[6:]
    elif clean_target.startswith("https:/") and not clean_target.startswith("https://"):
        clean_target = "https://" + clean_target[7:]

    clean_id = clean_target
    clean_vid = vid or ""

    if "/" in clean_target and not (clean_target.startswith("http://") or clean_target.startswith("https://")):
        parts = clean_target.rsplit("/", 1)
        clean_id = parts[0]
        if not clean_vid:
            clean_vid = parts[1]
    elif clean_target.startswith("http://") or clean_target.startswith("https://"):
        clean_vid = clean_target

    if platform == "youku" or (YoukuClient and (YoukuClient.is_youku(clean_id) or YoukuClient.is_youku(clean_target))):
        st_url = youku_client.get_episode_stream(clean_id, ep_index=index or 1, video_url=clean_target or clean_vid, series_title=series_title or "")
        if st_url:
            return {"main_url": st_url, "is_vip": False}

    if platform == "bilibili" or (BilibiliClient and (BilibiliClient.is_bilibili(clean_id) or BilibiliClient.is_bilibili(clean_target))):
        st_url = bilibili_client.get_episode_stream(video_url=clean_target or clean_vid or clean_id, ep_index=index or 1, series_title=series_title or "")
        if st_url:
            return {"main_url": st_url, "is_vip": False}

    if platform == "kisskh" or KissKHClient.is_kisskh(clean_id) or KissKHClient.is_kisskh(clean_target):
        d_id, ep_id = KissKHClient.extract_drama_id_and_ep(clean_target)
        if not ep_id and clean_vid:
            try:
                ep_id = int(clean_vid)
            except Exception:
                pass
        if not d_id:
            d_id, _ = KissKHClient.extract_drama_id_and_ep(clean_id)
        if d_id and ep_id:
            stream_url = kisskh_client.get_episode_stream(d_id, ep_id, index or 1.0, series_title or "")
            if stream_url:
                return {"main_url": stream_url, "is_vip": False}

    if platform == "wetv" or WeTVClient.is_wetv(clean_id) or WeTVClient.is_wetv(clean_target):
        target_ep_url = clean_target if (clean_target.startswith("http://") or clean_target.startswith("https://")) else (
            clean_vid if (clean_vid.startswith("http://") or clean_vid.startswith("https://")) else f"https://wetv.vip/en/play/{clean_id}/{clean_vid}"
        )
        stream_url = wetv_client.resolve_stream(target_ep_url)
        if stream_url and stream_url.startswith("http") and not stream_url.startswith("https://wetv.vip"):
            return {"main_url": stream_url, "is_vip": False}

        # Check mirror aggregators for VIP / Express / Pay-Limit episodes
        ep_idx = index
        if not ep_idx:
            m_idx = re.search(r'(\d+)', clean_vid) or re.search(r'(\d+)', title or "")
            if m_idx:
                ep_idx = int(m_idx.group(1))

        st_title = series_title or ""
        if not st_title:
            cid, _ = WeTVClient.extract_cid_and_vid(clean_target)
            if cid:
                try:
                    det = wetv_client.get_series_detail(cid)
                    st_title = det.get("title", "")
                except Exception:
                    pass

        if st_title and ep_idx:
            mirror_url = wetv_client.resolve_mirror_stream(st_title, ep_idx, title or "")
            if mirror_url:
                return {"main_url": mirror_url, "is_vip": False}

        if stream_url:
            return {"main_url": stream_url, "is_vip": False}
        raise HTTPException(status_code=404, detail="WeTV stream unavailable")

    if platform == "iqiyi" or IQIYIClient.is_iqiyi(clean_id):
        target_page_url = None
        target_tvid = None
        target_vid = None
        try:
            detail = iq_client.get_series_detail(clean_id)
            for ep in detail.get("episodes", []):
                if str(ep.get("index")) == clean_vid or ep.get("play_url") == clean_vid or ep.get("tvid") == clean_vid:
                    target_page_url = ep.get("play_url")
                    target_tvid = ep.get("tvid")
                    target_vid = ep.get("vid")
                    if target_tvid and target_vid:
                        stream_url = iq_client.get_stream_tmts(target_tvid, target_vid)
                        if stream_url:
                            return {"main_url": stream_url, "is_vip": False}
                    break
        except Exception:
            pass

        lookup_url = target_page_url or (clean_vid if clean_vid.startswith("http") else clean_id)
        stream_url = iq_client.get_stream_url(lookup_url, vid=target_vid)
        if not stream_url and iq_client.bypass and lookup_url.startswith("http"):
            stream_url = iq_client.bypass.get_stream_url(lookup_url)
        if not stream_url and lookup_url.startswith("http"):
            stream_url = iq_client.resolve_via_parsers(lookup_url)
        if stream_url:
            return {"main_url": stream_url, "is_vip": False}
        raise HTTPException(status_code=404, detail="iQIYI stream unavailable")

    if platform == "dramabox" or DramaboxClient.is_dramabox(clean_id):
        book_id = DramaboxClient.extract_book_id(clean_id) or clean_id
        detail = db_client.get_drama_detail(book_id)
        if detail and detail.get("episodes"):
            for ep in detail["episodes"]:
                if str(ep.get("chapter_id")) == clean_vid or str(ep.get("index")) == clean_vid:
                    if ep.get("video_url"):
                        return {"main_url": ep["video_url"], "is_vip": not ep.get("unlocked")}
        raise HTTPException(status_code=404, detail="DramaBox episode locked or stream unavailable")

    info = client.get_episode_video_url(clean_id, clean_vid)
    if not info or not info.get("main_url"):
        raise HTTPException(status_code=404, detail="Video stream unavailable")
    return info


@app.get("/api/episode/video-url")
async def get_episode_video_url_alias(
    series_id: Optional[str] = Query(None),
    vid: Optional[str] = Query(None),
    platform: Optional[str] = Query(None),
    series_title: Optional[str] = Query(None),
    title: Optional[str] = Query(None),
    index: Optional[int] = Query(None)
):
    """Query parameter alias for /api/stream/{stream_path}."""
    path = f"{series_id}/{vid}" if (series_id and vid) else (series_id or vid or "")
    return await get_stream_url(
        stream_path=path,
        vid=vid,
        platform=platform,
        series_title=series_title,
        title=title,
        index=index
    )


@app.post("/api/download/start")
async def start_batch_download(request: Request, payload: Dict[str, Any] = Body(...)):
    """
    Starts batch download for a drama.
    Payload:
    - series_id: str (required, Hongguo series_id OR DramaBox book_id)
    - platform: str (optional, "hongguo" or "dramabox")
    - episodes: List[int] (optional, default: all)
    - workers: int (optional, 1-16)
    - download_dir: str (optional)
    """
    series_id = str(payload.get("series_id", "")).strip()
    if not series_id or series_id.lower() in ("undefined", "null", "none"):
        print(f"[download/start] Rejected invalid series_id: {series_id}")
        raise HTTPException(status_code=400, detail="A valid series_id is required")

    # Check VIP License status (supports per-device web cookie + local desktop license.json)
    lic_stat = _get_effective_license_status(request)
    if not lic_stat.get("licensed", False):
        raise HTTPException(
            status_code=403,
            detail="កម្មវិធីរបស់អ្នកផុតកំណត់ VIP License ហើយ! សូមទទួល Free Trial 3 ថ្ងៃ ឬ ស្កេន Bakong KHQR ដើម្បីដោះសោរ។"
        )

    platform = payload.get("platform")
    if not platform or platform in ["hongguo", "all", ""]:
        clean_s = str(series_id).strip()
        if KissKHClient and KissKHClient.is_kisskh(clean_s):
            platform = "kisskh"
        elif YoukuClient and YoukuClient.is_youku(clean_s):
            platform = "youku"
        elif BilibiliClient and BilibiliClient.is_bilibili(clean_s):
            platform = "bilibili"
        elif WeTVClient and WeTVClient.is_wetv(clean_s):
            platform = "wetv"

    episodes = payload.get("episodes")  # List of indices or None for all
    workers = payload.get("workers")
    if workers:
        download_manager.set_max_workers(int(workers))

    custom_dir = payload.get("download_dir")
    if custom_dir:
        download_manager.set_download_dir(custom_dir)

    print(f"[download/start] Queuing batch: series_id='{series_id}', platform='{platform}', episodes={episodes}")

    loop = asyncio.get_running_loop()
    try:
        task_ids = await loop.run_in_executor(
            None,
            lambda: download_manager.add_batch(
                series_id=series_id,
                episode_indices=episodes,
                platform=platform
            )
        )
        return {
            "status": "success",
            "message": f"Added {len(task_ids)} episodes to queue",
            "task_ids": task_ids,
            "download_dir": download_manager.download_dir
        }
    except ValueError as e:
        print(f"[download/start] ValueError: {e} (series_id={series_id}, platform={platform})")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"[download/start] Unexpected error: {e} (series_id={series_id}, platform={platform})")
        raise HTTPException(status_code=500, detail=f"Failed to start download: {e}")



@app.post("/api/download/pause")
async def pause_downloads():
    download_manager.pause_all()
    return {"status": "paused"}


@app.post("/api/download/resume")
async def resume_downloads():
    download_manager.resume_all()
    return {"status": "resumed"}


@app.post("/api/download/cancel")
async def cancel_download(payload: Dict[str, Any] = Body(default={})):
    task_id = payload.get("task_id")
    if task_id:
        download_manager.cancel_task(task_id)
    else:
        download_manager.cancel_all()
    return {"status": "cancelled"}


@app.post("/api/download/clear")
async def clear_downloads():
    download_manager.clear_completed()
    return {"status": "cleared"}


@app.post("/api/download/retry/{task_id}")
async def retry_single_download(task_id: str):
    ok = download_manager.retry_task(task_id)
    if not ok:
        raise HTTPException(status_code=400, detail="Task not found or not in failed/cancelled state")
    return {"status": "retrying", "task_id": task_id}


@app.post("/api/download/retry-failed")
async def retry_all_failed_downloads(payload: Dict[str, Any] = Body(default={})):
    series_id = payload.get("series_id")
    retried = download_manager.retry_all_failed(series_id=series_id)
    return {
        "status": "success",
        "retried_count": len(retried),
        "task_ids": retried,
        "message": f"Retrying {len(retried)} failed tasks"
    }


@app.get("/api/download/status")
async def get_download_status():
    return download_manager.get_status()


@app.get("/api/download/file/{task_id}")
async def download_completed_file(task_id: str):
    """Stream a completed MP4 file directly to any phone or PC browser for saving locally."""
    task = download_manager.tasks.get(task_id)
    if not task or not task.dest_path or not os.path.exists(task.dest_path):
        raise HTTPException(status_code=404, detail="Completed video file not found")
    return FileResponse(
        path=task.dest_path,
        filename=os.path.basename(task.dest_path),
        media_type="application/octet-stream",
    )


def _cleanup_temp_file(path: str) -> None:
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


@app.get("/api/download/direct")
async def direct_device_download(
    request: Request,
    series_id: str = Query(...),
    ep_index: int = Query(1, ge=1),
    platform: Optional[str] = Query(None),
):
    """
    Streams an episode directly to the user's Phone/PC browser (Content-Disposition: attachment)
    without storing permanent files on the Render server.
    """
    lic_stat = _get_effective_license_status(request)
    if not lic_stat.get("licensed", False):
        raise HTTPException(
            status_code=403,
            detail="សូមទទួល Free Trial 3 ថ្ងៃ ឬ ស្កេន Bakong KHQR ដើម្បីដោះសោរមុនទាញយក។",
        )

    import tempfile
    import requests as _req
    from urllib.parse import quote
    from downloader import get_ffmpeg_path

    clean_id = series_id.strip()
    plat = (platform or "").strip().lower()
    if not plat or plat in ("hongguo", "all"):
        if KissKHClient and KissKHClient.is_kisskh(clean_id):
            plat = "kisskh"
        elif YoukuClient and YoukuClient.is_youku(clean_id):
            plat = "youku"
        elif BilibiliClient and BilibiliClient.is_bilibili(clean_id):
            plat = "bilibili"
        elif WeTVClient and WeTVClient.is_wetv(clean_id):
            plat = "wetv"
        elif DramaboxClient.is_dramabox(clean_id):
            plat = "dramabox"
        else:
            plat = "hongguo"

    loop = asyncio.get_running_loop()

    def _resolve() -> Dict[str, Any]:
        title = f"Series_{clean_id}"
        stream_url = ""
        dec_key = None
        headers: Dict[str, str] = {"User-Agent": "Mozilla/5.0"}

        if plat == "dramabox":
            det = db_client.get_drama_detail(clean_id)
            if not det:
                raise ValueError("DramaBox series not found")
            title = det.get("title", title)
            ep = next((e for e in det.get("episodes", []) if int(e.get("index", 0)) == ep_index), None)
            if not ep:
                raise ValueError(f"Episode {ep_index} not found")
            stream_url = ep.get("video_url") or ""
            if not stream_url and hasattr(db_client, "get_episode_video_url"):
                stream_url = db_client.get_episode_video_url(clean_id, ep.get("chapter_id") or ep.get("id")) or ""
        elif plat == "hongguo":
            det = client.get_series_detail(clean_id)
            if not det:
                raise ValueError("Hongguo series not found")
            title = det.get("title", title)
            ep = next((e for e in det.get("episodes", []) if int(e.get("index", 0)) == ep_index), None)
            if not ep:
                raise ValueError(f"Episode {ep_index} not found")
            vinfo = client.get_episode_video_url(clean_id, ep["vid"])
            if not vinfo or not vinfo.get("main_url"):
                raise ValueError("Could not resolve Hongguo stream URL")
            stream_url = vinfo["main_url"]
            dec_key = vinfo.get("decryption_key")
            headers["Referer"] = "https://hongguoduanju.com/"
        elif plat == "kisskh":
            det = kisskh_client.get_series_detail(clean_id)
            title = det.get("title", title)
            ep = next((e for e in det.get("episodes", []) if int(e.get("index", 0)) == ep_index), None)
            if not ep:
                raise ValueError(f"Episode {ep_index} not found")
            stream_url = kisskh_client.get_episode_stream(clean_id, ep["ep_id"]) or ""
            headers["Referer"] = "https://kisskh.co/"
        elif plat == "youku":
            det = youku_client.get_series_detail(clean_id)
            title = det.get("title", title)
            ep = next((e for e in det.get("episodes", []) if int(e.get("index", 0)) == ep_index), None)
            if not ep:
                raise ValueError(f"Episode {ep_index} not found")
            stream_url = youku_client.get_episode_stream(clean_id, ep_index=ep_index, video_url=ep.get("video_url", ""), series_title=title) or ""
        elif plat == "bilibili":
            det = bilibili_client.get_series_detail(clean_id)
            title = det.get("title", title)
            ep = next((e for e in det.get("episodes", []) if int(e.get("index", 0)) == ep_index), None)
            if not ep:
                raise ValueError(f"Episode {ep_index} not found")
            stream_url = bilibili_client.get_episode_stream(ep_id=str(ep.get("ep_id", "")), ep_index=ep_index, video_url=ep.get("video_url", ""), series_title=title) or ""
        elif plat == "wetv":
            det = wetv_client.get_series_detail(clean_id)
            title = det.get("title", title)
            ep = next((e for e in det.get("episodes", []) if int(e.get("index", 0)) == ep_index), None)
            if not ep:
                raise ValueError(f"Episode {ep_index} not found")
            stream_url = wetv_client.resolve_stream(clean_id, ep.get("vid") or ep.get("id")) or ""
        elif plat == "iqiyi":
            det = iq_client.get_series_detail(clean_id)
            title = det.get("title", title)
            ep = next((e for e in det.get("episodes", []) if int(e.get("index", 0)) == ep_index), None)
            if not ep:
                raise ValueError(f"Episode {ep_index} not found")
            stream_url = iq_client.get_stream_url(ep.get("play_url") or ep.get("id")) or ""

        if not stream_url:
            raise ValueError(f"No stream URL resolved for {plat} EP {ep_index}")
        return {"title": title, "stream_url": stream_url, "dec_key": dec_key, "headers": headers}

    try:
        resolved = await loop.run_in_executor(None, _resolve)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Stream resolution failed: {exc}")

    safe_name = sanitize_filename(f"{resolved['title']}_EP{ep_index:02d}") + ".mp4"
    disp_header = f"attachment; filename=\"episode_{ep_index:02d}.mp4\"; filename*=utf-8''{quote(safe_name)}"
    stream_url = resolved["stream_url"]

    # Direct MP4 stream -> zero temp disk on Render!
    if not resolved["dec_key"] and ".m3u8" not in stream_url.lower():
        upstream = _req.get(stream_url, headers=resolved["headers"], stream=True, timeout=30)
        if upstream.status_code not in (200, 206):
            upstream.close()
            raise HTTPException(status_code=502, detail=f"Upstream video returned HTTP {upstream.status_code}")

        resp_headers = {"Content-Disposition": disp_header}
        if upstream.headers.get("content-length"):
            resp_headers["Content-Length"] = upstream.headers["content-length"]

        def _iter_upstream():
            try:
                for chunk in upstream.iter_content(chunk_size=131072):
                    if chunk:
                        yield chunk
            finally:
                upstream.close()

        return StreamingResponse(_iter_upstream(), media_type="video/mp4", headers=resp_headers)

    # HLS (.m3u8) or CENC-encrypted stream -> remux to temp file, stream to device, auto-delete
    tmp_fd, tmp_path = tempfile.mkstemp(prefix="tk_direct_", suffix=".mp4")
    os.close(tmp_fd)
    try:
        if resolved["dec_key"]:
            ok = await loop.run_in_executor(
                None,
                lambda: client.download_file(stream_url, tmp_path, decryption_key=resolved["dec_key"]),
            )
            if not ok or not os.path.exists(tmp_path):
                raise RuntimeError("Decryption/download failed")
        else:
            ff = get_ffmpeg_path()
            cmd = [ff, "-y", "-i", stream_url, "-c", "copy", "-bsf:a", "aac_adtstoasc", "-movflags", "+faststart", tmp_path]
            proc = await asyncio.to_thread(subprocess.run, cmd, capture_output=True, timeout=180)
            if proc.returncode != 0 or not os.path.exists(tmp_path) or os.path.getsize(tmp_path) == 0:
                raise RuntimeError("FFmpeg remux failed")

        return FileResponse(
            path=tmp_path,
            filename=safe_name,
            media_type="video/mp4",
            background=BackgroundTask(_cleanup_temp_file, tmp_path),
        )
    except Exception as exc:
        _cleanup_temp_file(tmp_path)
        raise HTTPException(status_code=500, detail=f"Direct download failed: {exc}")


@app.post("/api/system/open-folder")
async def open_download_folder(payload: Dict[str, Any] = Body(default={})):
    folder = payload.get("folder") or download_manager.download_dir
    if not os.path.exists(folder):
        os.makedirs(folder, exist_ok=True)
    try:
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            subprocess.run(["xdg-open", folder])
        return {"status": "success", "folder": folder}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/system/browse-folder")
async def browse_folder():
    """Opens native Windows folder picker dialog and returns the selected path."""
    # Run in thread pool so it doesn't block async event loop
    loop = asyncio.get_running_loop()
    selected = await loop.run_in_executor(None, pick_windows_folder_dialog, download_manager.download_dir)
    if selected:
        download_manager.set_download_dir(selected)
        return {"status": "success", "folder": download_manager.download_dir, "changed": True}
    return {"status": "cancelled", "folder": download_manager.download_dir, "changed": False}


@app.post("/api/system/set-folder")
async def set_download_folder(payload: Dict[str, Any] = Body(...)):
    new_dir = payload.get("folder", "").strip()
    if not new_dir:
        raise HTTPException(status_code=400, detail="Folder path cannot be empty")
    abs_dir = os.path.abspath(new_dir)
    os.makedirs(abs_dir, exist_ok=True)
    download_manager.set_download_dir(abs_dir)
    return {"status": "success", "folder": download_manager.download_dir}


@app.get("/api/system/config")
async def get_system_config():
    cfg = {}
    cfg_file = os.path.join(BASE_DIR, "config.json")
    if os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            pass
    return {
        "download_dir": download_manager.download_dir,
        "max_workers": download_manager.max_workers,
        "dramabox_token": cfg.get("dramabox_token", ""),
        "ffmpeg_available": os.path.exists(os.path.join(BASE_DIR, "ffmpeg.exe")) or bool(subprocess.run(["where", "ffmpeg"], capture_output=True).returncode == 0),
        "version": CURRENT_VERSION,
        "telegram_channel": update_service.get_channel(),
        "telegram_bot_username": telegram_bot_service.bot_username,
        "hwid": license_service.hwid,
        "is_licensed": license_service.get_status().get("licensed", False)
    }


@app.get("/api/system/check-update")
async def check_system_update():
    """Checks for new app versions from the Telegram Channel or custom URL."""
    loop = asyncio.get_running_loop()
    res = await loop.run_in_executor(None, update_service.check_for_updates)
    return res


@app.post("/api/system/update-channel")
async def set_update_channel(payload: Dict[str, Any] = Body(...)):
    """Set the Telegram channel username used for update detection."""
    channel = payload.get("channel", "").strip()
    if not channel:
        raise HTTPException(status_code=400, detail="Channel name cannot be empty")
    clean = update_service.set_channel(channel)
    return {"status": "success", "channel": clean}


import hmac
import hashlib
import secrets
from datetime import datetime
from license_service import sign_license, is_valid_hwid

DEVICE_HWID_COOKIE = "tk_device_hwid"
DEVICE_LICENSE_COOKIE = "tk_license"


def _is_remote_web_client(request: Request) -> bool:
    if os.getenv("RENDER", "").strip().lower() == "true":
        return True
    host = request.headers.get("host", "").split(":")[0].strip().lower()
    return host not in ("127.0.0.1", "localhost", "")


def _get_or_create_device_hwid(request: Request) -> tuple[str, bool]:
    if not _is_remote_web_client(request):
        return license_service.hwid, False
    cookie_hwid = request.cookies.get(DEVICE_HWID_COOKIE, "").strip().upper()
    if is_valid_hwid(cookie_hwid):
        return cookie_hwid, False
    raw = secrets.token_hex(6).upper()
    return f"TK-{raw[:4]}-{raw[4:8]}-{raw[8:12]}", True


def _verify_key_for_hwid(hwid: str, key: str) -> Dict[str, Any]:
    clean_hwid = (hwid or "").strip().upper()
    clean_key = (key or "").strip().upper()
    parts = clean_key.split("-")
    if len(parts) != 4 or parts[0] != "TK":
        return {"valid": False, "message": "Key មិនត្រឹមត្រូវ (Invalid format)"}
    _, tier, expiry, sig = parts
    expected = sign_license(clean_hwid, tier, expiry)
    if not hmac.compare_digest(sig, expected):
        return {"valid": False, "message": "Key មិនត្រូវជាមួយ Device ID នេះទេ (HWID Mismatch)"}
    if expiry in ("LIFETIME", "PERMANENT"):
        return {"valid": True, "tier": tier, "expires_at": "LIFETIME", "days_remaining": "អចិន្ត្រៃយ៍ (Lifetime)"}
    try:
        exp_dt = datetime.strptime(expiry, "%Y%m%d")
        days_left = (exp_dt - datetime.now()).days + 1
        exp_str = exp_dt.strftime("%Y-%m-%d")
    except Exception:
        return {"valid": False, "message": "Invalid expiry date"}
    if days_left < 0:
        return {"valid": False, "message": "Key នេះបានផុតកំណត់ហើយ (Key Expired)"}
    return {"valid": True, "tier": tier, "expires_at": exp_str, "days_remaining": days_left}


def _get_effective_license_status(request: Request) -> Dict[str, Any]:
    if not _is_remote_web_client(request):
        return license_service.get_status()

    from portal_app import _verify_token
    dev_hwid, _ = _get_or_create_device_hwid(request)
    lic_cookie = request.cookies.get(DEVICE_LICENSE_COOKIE, "")
    payload = _verify_token(lic_cookie)
    if payload and payload.get("hwid") == dev_hwid:
        v = _verify_key_for_hwid(dev_hwid, payload.get("key", ""))
        if v.get("valid"):
            is_trial = v["tier"] == "TRIAL"
            return {
                "licensed": True,
                "is_vip": True,
                "tier": v["tier"],
                "hwid": dev_hwid,
                "expires_at": v["expires_at"],
                "days_remaining": v["days_remaining"],
                "status_text": f"សកម្ម ({v['tier']})",
                "is_trial": is_trial,
            }
    return {
        "licensed": False,
        "is_vip": False,
        "tier": "FREE",
        "hwid": dev_hwid,
        "status_text": "គ្មានអាជ្ញាប័ណ្ណ (Not Licensed)",
        "is_trial": False,
    }


@app.get("/api/license/status")
async def get_license_status(request: Request, response: Response):
    """Retrieve per-device HWID and license activation status."""
    if not _is_remote_web_client(request):
        return license_service.get_status()
    dev_hwid, is_new = _get_or_create_device_hwid(request)
    status = _get_effective_license_status(request)
    status["hwid"] = dev_hwid
    if is_new:
        from portal_app import _is_https_request
        response.set_cookie(
            key=DEVICE_HWID_COOKIE,
            value=dev_hwid,
            max_age=365 * 86400,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            path="/",
        )
    return status


@app.post("/api/license/activate")
async def activate_license(request: Request, payload: Dict[str, Any] = Body(...)):
    """Activate customer license key for local desktop or remote phone/PC browser."""
    key = str(payload.get("key", "")).strip()
    if not key:
        raise HTTPException(status_code=400, detail="License key is required")

    if not _is_remote_web_client(request):
        return license_service.activate_key(key)

    dev_hwid, is_new = _get_or_create_device_hwid(request)
    target_hwid = str(payload.get("hwid", "")).strip().upper() or dev_hwid
    v = _verify_key_for_hwid(target_hwid, key)
    if not v.get("valid"):
        return {"success": False, "message": v.get("message", "Invalid key")}

    from portal_app import _sign_token, _is_https_request
    import time
    signed = _sign_token({
        "hwid": target_hwid,
        "key": key.upper(),
        "exp": time.time() + 365 * 86400,
    })
    out = JSONResponse({
        "success": True,
        "tier": v["tier"],
        "hwid": target_hwid,
        "expires_at": v["expires_at"],
        "days_remaining": v["days_remaining"],
        "message": "បានដោះសោជោគជ័យ! (License Activated Successfully!)",
    })
    if is_new or target_hwid != dev_hwid:
        out.set_cookie(
            key=DEVICE_HWID_COOKIE,
            value=target_hwid,
            max_age=365 * 86400,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            path="/",
        )
    out.set_cookie(
        key=DEVICE_LICENSE_COOKIE,
        value=signed,
        max_age=365 * 86400,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    return out


# ─── Bakong Open API & ABA PayWay KHQR Payment Endpoints ─────────────────

@app.post("/api/payway/create")
async def payway_create_payment(request: Request, payload: Dict[str, Any] = Body(...)):
    """Creates a Bakong Open API KHQR (or ABA PayWay fallback) purchase transaction."""
    dev_hwid, _ = _get_or_create_device_hwid(request)
    hwid = payload.get("hwid", "").strip().upper() or dev_hwid
    plan_days = int(payload.get("plan_days", 30))
    provider = payload.get("provider")
    loop = asyncio.get_running_loop()
    try:
        res = await loop.run_in_executor(
            None,
            lambda: payway_service.create_payment(hwid, plan_days, provider=provider),
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/payway/check-status")
async def payway_check_status(tran_id: str = Query(...)):
    """Polls payment status. When scan completes, returns the key and expiry date."""
    loop = asyncio.get_running_loop()
    res = await loop.run_in_executor(None, lambda: payway_service.check_status(tran_id))
    return res


@app.get("/api/payway/stream/{tran_id}")
async def payway_stream_status(tran_id: str, request: Request):
    """Real-time SSE stream checking Bakong Open API / ABA PayWay transaction status."""
    clean_id = tran_id.strip()

    async def event_generator():
        loop = asyncio.get_running_loop()
        while True:
            if await request.is_disconnected():
                break
            try:
                res = await loop.run_in_executor(None, lambda: payway_service.check_status(clean_id))
            except Exception as exc:
                res = {"success": False, "paid": False, "status": "ERROR", "message": str(exc)}
            yield f"event: status\ndata: {json.dumps(res, ensure_ascii=False)}\n\n"
            if res.get("paid") or res.get("status") in ("EXPIRED", "NOT_FOUND"):
                break
            await asyncio.sleep(2.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.post("/api/payway/simulate")
async def payway_simulate_paid(payload: Dict[str, Any] = Body(...)):
    """Simulates payment completion for testing/demo without spending real money."""
    tran_id = payload.get("tran_id", "").strip()
    if not tran_id:
        raise HTTPException(status_code=400, detail="tran_id is required")
    loop = asyncio.get_running_loop()
    res = await loop.run_in_executor(None, lambda: payway_service.simulate_paid(tran_id))
    return res


@app.get("/api/payway/config")
async def payway_get_config():
    """Returns public Bakong & PayWay configuration and pricing."""
    return payway_service.get_public_config()


@app.post("/api/payway/config")
async def payway_save_config(payload: Dict[str, Any] = Body(...)):
    """Updates Bakong Open API settings, PayWay merchant settings, and pricing."""
    m_id = str(payload.get("merchant_id", "")).strip()
    a_key = str(payload.get("api_key", "")).strip()
    sandbox = bool(payload.get("is_sandbox", True))
    pricing = payload.get("pricing")
    extra = {}
    for k in (
        "bakong_account_id",
        "bakong_token",
        "bakong_merchant_name",
        "bakong_merchant_city",
        "bakong_currency",
        "bakong_base_url",
    ):
        if k in payload:
            extra[k] = payload[k]
    return payway_service.save_settings(m_id, a_key, sandbox, pricing, **extra)


@app.post("/api/system/dramabox-token")
async def set_dramabox_token(payload: Dict[str, Any] = Body(...)):
    token = payload.get("token", "").strip()
    cfg_file = os.path.join(BASE_DIR, "config.json")
    cfg = {}
    if os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            pass
    cfg["dramabox_token"] = token
    try:
        with open(cfg_file, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    db_client.custom_token = token if token else None
    download_manager.dramabox_client.custom_token = token if token else None
    return {"status": "success", "token_set": bool(token)}


# ─── Khmer & Multi-Language Subtitle AI Endpoints ─────────────────────────

async def run_batch_subtitle_job(series_id: str, platform: str, folder: str, episodes: Optional[List[int]] = None):
    job_id = f"sub_{series_id}"
    active_subtitle_jobs[job_id] = {"status": "running", "series_id": series_id, "processed": 0, "total": 0}
    try:
        eps_to_process = []
        safe_series_folder = "Drama"
        if platform == "wetv":
            detail = wetv_client.get_series_detail(series_id)
            if detail and detail.get("episodes"):
                safe_series_folder = sanitize_filename(detail.get("title") or "WeTV Drama")
                all_eps = detail["episodes"]
                if episodes:
                    eps_to_process = [ep for ep in all_eps if ep.get("index") in episodes]
                else:
                    eps_to_process = all_eps
        elif platform == "iqiyi":
            detail = iq_client.get_series_detail(series_id)
            if detail and detail.get("episodes"):
                safe_series_folder = sanitize_filename(detail.get("title") or "iQIYI Drama")
                all_eps = detail["episodes"]
                if episodes:
                    eps_to_process = [ep for ep in all_eps if ep.get("index") in episodes]
                else:
                    eps_to_process = all_eps

        series_dir = os.path.join(folder, safe_series_folder)
        os.makedirs(series_dir, exist_ok=True)
        active_subtitle_jobs[job_id]["total"] = len(eps_to_process)

        loop = asyncio.get_running_loop()
        for i, ep in enumerate(eps_to_process):
            idx = ep.get("index", i + 1)
            base_name = f"{safe_series_folder}_EP{idx:02d}"
            video_url = ep.get("play_url")
            if not video_url:
                if platform == "wetv":
                    video_url = f"https://wetv.vip/play/{series_id}/{ep.get('vid', '')}"
                elif platform == "iqiyi":
                    video_url = ep.get("play_url", "")

            if not video_url:
                continue

            def on_progress(p_data):
                p_data["current_ep"] = idx
                p_data["total_eps"] = len(eps_to_process)
                p_data["ep_title"] = ep.get("title", f"EP {idx}")
                broadcast_status_sync({"type": "subtitle_batch_progress", "data": p_data})

            await loop.run_in_executor(
                None,
                lambda v=video_url, b=base_name, cb=on_progress: subtitle_service.auto_extract_and_translate(
                    video_url=v,
                    output_dir=series_dir,
                    base_name=b,
                    progress_callback=cb
                )
            )
            active_subtitle_jobs[job_id]["processed"] = i + 1

        active_subtitle_jobs[job_id]["status"] = "completed"
        broadcast_status_sync({
            "type": "subtitle_batch_completed",
            "data": {"series_id": series_id, "folder": series_dir, "total": len(eps_to_process)}
        })
    except Exception as e:
        active_subtitle_jobs[job_id]["status"] = "error"
        active_subtitle_jobs[job_id]["error"] = str(e)
        broadcast_status_sync({"type": "subtitle_batch_error", "data": {"error": str(e)}})


@app.post("/api/subtitles/auto")
async def auto_extract_and_translate_sub(payload: Dict[str, Any] = Body(...)):
    """
    Extracts official subtitles from video URL and auto-translates to Khmer (.km.srt & .km.vtt).
    """
    video_url = payload.get("video_url", "").strip()
    folder = payload.get("folder", "").strip() or download_manager.download_dir
    base_name = payload.get("base_name", "").strip()
    target_lang = payload.get("target_lang", "km").strip()
    embed_mp4 = bool(payload.get("embed_mp4", False))

    if not video_url or not base_name:
        raise HTTPException(status_code=400, detail="video_url and base_name are required")

    os.makedirs(folder, exist_ok=True)
    loop = asyncio.get_running_loop()

    def progress_cb(info):
        broadcast_status_sync({"type": "subtitle_progress", "data": info})

    result = await loop.run_in_executor(
        None,
        lambda: subtitle_service.auto_extract_and_translate(
            video_url=video_url,
            output_dir=folder,
            base_name=base_name,
            progress_callback=progress_cb
        )
    )

    if result.get("success") and embed_mp4:
        mp4_path = os.path.join(folder, f"{base_name}.mp4")
        km_srt = result.get("khmer_srt")
        if os.path.exists(mp4_path) and km_srt and os.path.exists(km_srt):
            embedded = await loop.run_in_executor(
                None,
                lambda: subtitle_service.embed_subtitle_to_mp4(mp4_path, km_srt)
            )
            result["embedded"] = embedded

    return result


@app.post("/api/subtitles/translate-file")
async def translate_srt_file_endpoint(payload: Dict[str, Any] = Body(...)):
    """Translates a local SRT file into Khmer (.km.srt and .km.vtt)."""
    srt_path = payload.get("srt_path", "").strip()
    target_lang = payload.get("target_lang", "km").strip()
    if not srt_path or not os.path.exists(srt_path):
        raise HTTPException(status_code=400, detail="Valid srt_path is required")

    base, _ = os.path.splitext(srt_path)
    clean_base = re.sub(r'\.(en|zh|zh-cn|zh-tw|th|vi|id|ja|ko)$', '', base, flags=re.IGNORECASE)
    out_srt = f"{clean_base}.km.srt"
    loop = asyncio.get_running_loop()

    def progress_cb(pct):
        broadcast_status_sync({
            "type": "subtitle_progress",
            "data": {"status": "translating", "percent": pct, "message": f"កំពុងបកប្រែជាភាសាខ្មែរ ({pct:.0f}%)..."}
        })

    ok = await loop.run_in_executor(
        None,
        lambda: subtitle_service.translate_srt_file(
            input_srt_path=srt_path,
            output_srt_path=out_srt,
            target_lang=target_lang,
            progress_callback=progress_cb
        )
    )
    if ok:
        vtt_path = re.sub(r'\.srt$', '.vtt', out_srt, flags=re.IGNORECASE)
        return {"success": True, "khmer_srt": out_srt, "khmer_vtt": vtt_path}
    raise HTTPException(status_code=500, detail="Translation failed")


@app.post("/api/subtitles/translate-text")
async def translate_text_endpoint(payload: Dict[str, Any] = Body(...)):
    """Translates raw SRT text passed from browser and returns translated SRT and VTT."""
    srt_text = payload.get("srt_text", "")
    target_lang = payload.get("target_lang", "km")
    if not srt_text:
        raise HTTPException(status_code=400, detail="srt_text is required")
    loop = asyncio.get_running_loop()
    translated = await loop.run_in_executor(
        None,
        lambda: subtitle_service.translate_srt_content(srt_text, target_lang=target_lang)
    )
    vtt_text = SubtitleService.srt_to_vtt(translated)
    return {"success": True, "translated_srt": translated, "translated_vtt": vtt_text}


@app.get("/api/subtitles/list")
async def list_subtitles(folder: str = Query(...), base_name: Optional[str] = Query(None)):
    """Lists existing SRT/VTT subtitles in a directory."""
    if not os.path.exists(folder):
        return {"subtitles": []}
    files = []
    try:
        for f in os.listdir(folder):
            if f.endswith((".srt", ".vtt")):
                if base_name and not f.startswith(base_name):
                    continue
                full_path = os.path.join(folder, f)
                is_km = ".km." in f
                is_vtt = f.endswith(".vtt")
                lang_label = "ភាសាខ្មែរ (Khmer)" if is_km else ("English" if ".en." in f else ("Chinese" if (".zh." in f or ".zh-cn." in f) else "Other"))
                files.append({
                    "name": f,
                    "path": full_path,
                    "size": os.path.getsize(full_path),
                    "is_km": is_km,
                    "format": "vtt" if is_vtt else "srt",
                    "label": lang_label
                })
    except Exception:
        pass
    return {"subtitles": files}


@app.get("/api/subtitles/track")
async def get_subtitle_track(path: str = Query(...)):
    """Serves WebVTT subtitle track for HTML5 video player."""
    clean_path = unquote(path)
    if not os.path.exists(clean_path):
        raise HTTPException(status_code=404, detail="Subtitle file not found")

    if clean_path.endswith(".srt"):
        vtt_path = clean_path[:-4] + ".vtt"
        if os.path.exists(vtt_path):
            return FileResponse(vtt_path, media_type="text/vtt; charset=utf-8")
        with open(clean_path, "r", encoding="utf-8", errors="ignore") as f:
            vtt_content = SubtitleService.srt_to_vtt(f.read())
        from fastapi.responses import Response
        return Response(content=vtt_content, media_type="text/vtt; charset=utf-8")

    return FileResponse(clean_path, media_type="text/vtt; charset=utf-8")


@app.get("/api/subtitles/download")
async def download_subtitle_file(path: str = Query(...)):
    """Downloads the subtitle file as an attachment."""
    clean_path = unquote(path)
    if not os.path.exists(clean_path):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(clean_path, filename=os.path.basename(clean_path))


@app.post("/api/subtitles/embed")
async def embed_subtitle(payload: Dict[str, Any] = Body(...)):
    """Soft-muxes Khmer subtitles into MP4."""
    mp4_path = payload.get("mp4_path", "").strip()
    srt_path = payload.get("srt_path", "").strip()
    if not os.path.exists(mp4_path) or not os.path.exists(srt_path):
        raise HTTPException(status_code=400, detail="mp4_path and srt_path must exist")
    loop = asyncio.get_running_loop()
    ok = await loop.run_in_executor(
        None,
        lambda: subtitle_service.embed_subtitle_to_mp4(mp4_path, srt_path)
    )
    return {"success": ok}


@app.post("/api/subtitles/batch-drama")
async def batch_translate_drama_subtitles(payload: Dict[str, Any] = Body(...)):
    """Starts batch subtitle extraction & translation for a whole series."""
    series_id = payload.get("series_id", "").strip()
    platform = payload.get("platform", "wetv").strip()
    folder = payload.get("folder", "").strip() or download_manager.download_dir
    episodes = payload.get("episodes")
    if not series_id:
        raise HTTPException(status_code=400, detail="series_id is required")

    asyncio.create_task(run_batch_subtitle_job(series_id, platform, folder, episodes))
    return {"status": "started", "message": "បានចាប់ផ្តើមដំណើរការទាញយក Subtitle ខ្មែរគ្រប់ភាគ"}


# ─── Khmer AI Voiceover & Dubbing Endpoints ──────────────────────────────

@app.get("/api/dubbing/voices")
async def get_dubbing_voices():
    """Returns available Khmer neural AI voices."""
    return {"voices": DubbingService.get_available_voices()}


@app.post("/api/dubbing/start")
async def start_dubbing_video(payload: Dict[str, Any] = Body(...)):
    """
    Synthesizes Khmer speech from subtitle and dubs it onto video with audio ducking.
    """
    video_path = payload.get("video_path", "").strip()
    srt_path = payload.get("srt_path", "").strip()
    voice = payload.get("voice", "female").strip()
    bg_vol = float(payload.get("bg_volume", 0.20))
    voice_vol = float(payload.get("voice_volume", 1.25))
    dual_audio = bool(payload.get("dual_audio", True))

    if not video_path or not os.path.exists(video_path):
        raise HTTPException(status_code=400, detail=f"Video file not found: {video_path}")
    if not srt_path or not os.path.exists(srt_path):
        raise HTTPException(status_code=400, detail=f"Subtitle file not found: {srt_path}")

    loop = asyncio.get_running_loop()

    def progress_cb(info):
        broadcast_status_sync({"type": "dubbing_progress", "data": info})

    result = await loop.run_in_executor(
        None,
        lambda: dubbing_service.dub_video(
            video_path=video_path,
            srt_path=srt_path,
            voice=voice,
            bg_volume=bg_vol,
            voice_volume=voice_vol,
            dual_audio=dual_audio,
            progress_callback=progress_cb
        )
    )

    if not result.get("success"):
        raise HTTPException(status_code=500, detail=result.get("error", "Dubbing failed"))

    return result


@app.post("/api/dubbing/auto-episode")
async def auto_dub_episode(payload: Dict[str, Any] = Body(...)):
    """
    Full automated pipeline for an episode:
    1. Extract official subtitles (if not already present).
    2. Auto-translate to Khmer .km.srt (if not already present).
    3. Generate synchronized Khmer AI speech and mix with video.
    """
    video_path = payload.get("video_path", "").strip()
    video_url = payload.get("video_url", "").strip()
    folder = payload.get("folder", "").strip() or download_manager.download_dir
    base_name = payload.get("base_name", "").strip()
    voice = payload.get("voice", "female").strip()

    if not video_path or not os.path.exists(video_path):
        raise HTTPException(status_code=400, detail="Valid video_path is required")

    loop = asyncio.get_running_loop()
    base_no_ext, _ = os.path.splitext(video_path)
    km_srt = f"{base_no_ext}.km.srt"

    def progress_cb(info):
        broadcast_status_sync({"type": "dubbing_progress", "data": info})

    if not os.path.exists(km_srt):
        if not video_url:
            raise HTTPException(status_code=400, detail="Khmer subtitle not found and video_url not provided")

        progress_cb({"status": "extracting_sub", "message": "កំពុងទាញយក & បកប្រែ Subtitle ខ្មែរជាមុន...", "percent": 5.0})
        sub_res = await loop.run_in_executor(
            None,
            lambda: subtitle_service.auto_extract_and_translate(
                video_url=video_url,
                output_dir=folder,
                base_name=base_name,
                progress_callback=lambda p: progress_cb({
                    "status": "translating_sub",
                    "message": p.get("message", ""),
                    "percent": p.get("percent", 10.0) * 0.3
                })
            )
        )
        if not sub_res.get("success") or not os.path.exists(sub_res.get("khmer_srt", "")):
            raise HTTPException(status_code=500, detail="Failed to prepare Khmer subtitle for dubbing")
        km_srt = sub_res["khmer_srt"]

    result = await loop.run_in_executor(
        None,
        lambda: dubbing_service.dub_video(
            video_path=video_path,
            srt_path=km_srt,
            voice=voice,
            progress_callback=progress_cb
        )
    )

    if not result.get("success"):
        raise HTTPException(status_code=500, detail=result.get("error", "Dubbing failed"))

    return result


# ─── WebSocket Endpoint ───────────────────────────────────────────────

@app.websocket("/ws/downloads")
async def websocket_downloads(websocket: WebSocket):
    await websocket.accept()
    active_websockets.append(websocket)
    # Send initial state
    try:
        init_status = download_manager.get_status()
        await websocket.send_text(json.dumps({"type": "progress", "data": init_status}))
        while True:
            # Keep connection alive & handle incoming ping
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        if websocket in active_websockets:
            active_websockets.remove(websocket)
    except Exception:
        if websocket in active_websockets:
            active_websockets.remove(websocket)


# ─── Static Files & Frontend ──────────────────────────────────────────

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def serve_index():
    index_file = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"message": "Hongguo Downloader Backend is Running. Frontend not yet initialized."}


def free_port(port: int = 8899):
    try:
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                if sys.platform == "win32":
                    cmd = f'powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort {port} -ErrorAction SilentlyContinue | ForEach-Object {{ Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }}"'
                    subprocess.run(cmd, shell=True, capture_output=True)
                    import time
                    time.sleep(0.8)
    except Exception:
        pass


# Mount unified Bakong, Trial, Auth, Counter & Admin APIs onto Full WebUI server
from portal_app import portal_router, PORTAL_STATIC_DIR  # noqa: E402
app.include_router(portal_router)
app.mount("/portal-static", StaticFiles(directory=str(PORTAL_STATIC_DIR)), name="portal_static")


@app.get("/store")
async def serve_store_portal():
    store_file = PORTAL_STATIC_DIR / "index.html"
    if store_file.exists():
        return FileResponse(str(store_file))
    return {"message": "License Store UI not found."}


if __name__ == "__main__":
    import uvicorn
    free_port(8899)
    print("\n" + "=" * 65)
    print("Hongguo Duanju Batch Downloader Server Starting...")
    print("Web UI available at: http://127.0.0.1:8899")
    print("Current Download Folder:", download_manager.download_dir)
    print("=" * 65 + "\n")
    uvicorn.run(app, host="127.0.0.1", port=8899, log_level="info")
