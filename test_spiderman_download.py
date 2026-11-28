import urllib.request
import urllib.parse
import json
import time
import os

BASE = 'http://127.0.0.1:8899'

def req(url, data=None):
    body = json.dumps(data).encode('utf-8') if data is not None else None
    r = urllib.request.Request(
        url,
        data=body,
        method="POST" if data is not None else "GET",
        headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'}
    )
    with urllib.request.urlopen(r) as resp:
        return json.loads(resp.read().decode())

print("=================================================================")
print("  STEP 1: CLEAR EXISTING DOWNLOAD QUEUE")
print("=================================================================")
req(f"{BASE}/api/download/clear", {})
print("[OK] Download queue cleared.")

print("\n=================================================================")
print("  STEP 2: SEARCH 'spider man 2026' ON KISSKH")
print("=================================================================")
sq = urllib.parse.quote("spider man 2026")
s_res = req(f"{BASE}/api/search?q={sq}")
results = s_res.get("results", [])
kisskh_results = [r for r in results if r.get("platform") == "kisskh"]
print(f"[OK] Found {len(kisskh_results)} KissKH results:")
for r in kisskh_results[:3]:
    print(f"   -> {r.get('title')} (ID: {r.get('series_id')})")

target_id = "13857"
print(f"\n=================================================================")
print(f"  STEP 3: FETCH DRAMA DETAILS (ID: {target_id})")
print("=================================================================")
d_res = req(f"{BASE}/api/drama/{target_id}?platform=kisskh")
print(f"[OK] Drama Title: {d_res.get('title')}")
print(f"[OK] Total Episodes: {len(d_res.get('episodes', []))}")
ep = d_res.get("episodes", [])[0]
print(f"   -> Episode 1: {ep.get('title')} (ep_id: {ep.get('ep_id')})")

print("\n=================================================================")
print("  STEP 4: START BATCH DOWNLOAD OF EPISODE 1")
print("=================================================================")
dl_payload = {
    "series_id": target_id,
    "platform": "kisskh",
    "episodes": [1]
}
dl_res = req(f"{BASE}/api/download/start", dl_payload)
print(f"[OK] Download API Response: {dl_res}")
task_id = dl_res.get("task_ids", [""])[0]
print(f"[OK] Queued Task ID: {task_id}")

print("\n=================================================================")
print("  STEP 5: LIVE PROGRESS MONITORING (TURBO FFMPEG STREAM)")
print("=================================================================")
t0 = time.time()
while time.time() - t0 < 60:
    st = req(f"{BASE}/api/download/status")
    tasks = st.get("tasks", [])
    t = next((item for item in tasks if item.get("task_id") == task_id), None)
    if not t:
        print("Waiting for task to register in download manager...")
        time.sleep(1)
        continue

    status = t.get("status")
    progress = t.get("progress", 0.0)
    speed = t.get("speed", 0.0) / (1024 * 1024)
    downloaded = t.get("downloaded_bytes", 0) / (1024 * 1024)

    print(f"[{time.time()-t0:4.1f}s] Status: {status.upper():12} | Progress: {progress:5.1f}% | Speed: {speed:5.2f} MB/s | Downloaded: {downloaded:5.2f} MB", flush=True)

    if status == "completed":
        print("\n[SUCCESS] Episode 1 Download Completed Successfully!")
        break
    elif status == "failed":
        print(f"\n[FAILED] Error: {t.get('error_msg')}")
        break

    time.sleep(1.5)

print("\n=================================================================")
print("  STEP 6: VERIFY FILES & SUBTITLES ON DISK")
print("=================================================================")
folder = r"D:\AI movies\111\Spider-Man Brand New Day (2026)"
if os.path.exists(folder):
    for f in os.listdir(folder):
        size = os.path.getsize(os.path.join(folder, f)) / 1024
        print(f"   * {f:50} ({size:7.1f} KB)")
else:
    print(f"[!] Folder not found: {folder}")
