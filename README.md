# 🎬 Hongguo, DramaBox & iQIYI Multi-Platform Downloader (កម្មវិធីទាញយករឿងភាគ)

កម្មវិធីទាញយកវីដេអូរឿងភាគដោយស្វ័យប្រវត្តិពីគេហទំព័រទាំង ៣៖
1. **[Hongguo Duanju](https://hongguoduanju.com/)** (រឿងភាគខ្លីចិន)
2. **[DramaBox](https://www.dramaboxdb.com/)** (រឿងភាគខ្លីអន្តរជាតិពេញនិយម)
3. **[iQIYI](https://www.iq.com/ / https://www.iqiyi.com/)** (រឿងភាគ និងភាពយន្តល្បីៗកម្រិត HD)

ភ្ជាប់មកជាមួយចំណុចប្រទាក់ក្រាហ្វិកទំនើប **Web UI Dark Streaming** និងប្រព័ន្ធទាញយកម្តងបានគ្រប់ភាគទាំងអស់ក្នុងពេលតែមួយ (Multi-threaded Batch Download) រួមទាំងការដោះសោ VIP ដោយស្វ័យប្រវត្តិ។

---

## ✨ លក្ខណៈពិសេសចម្បង (Key Features)

1. **គាំទ្រវេទិកាទាំងបី (Multi-Platform Support)**:
   - **🇨🇳 Hongguo Duanju**: គាំទ្ររឿងពេញនិយម, 真人短剧, 漫剧, AI短剧 ព្រមទាំងដោះសោភាគ VIP CENC Decryption ពេញលេញ។
   - **🎬 DramaBox**: គាំទ្ររឿងភាគអន្តរជាតិពេញនិយម (Werewolves, Billionaire, Romance, Revenge, Dragon, CEO...) ជាមួយការទាញយកកម្រិត HD MP4 ផ្ទាល់ពី High-Speed Signed CDN។
   - **🟢 iQIYI (iq.com)**: គាំទ្ររឿងភាគទូរទស្សន៍ (TV Series), រឿងភាគខ្លី (Short Dramas), គំនូរជីវចល (Anime) និងភាពយន្តខ្នាតធំ (Movies) ជាមួយប្រព័ន្ធ Stream Extractor ល្បឿនលឿន។

2. **ទាញយកម្តងបានគ្រប់ភាគ (1-Click Batch Download All Episodes)**:
   - ប៊ូតុង **"🚀 ទាញយកគ្រប់ភាគទាំងអស់ (Download All)"**៖ ចុចតែ ១ ដង កម្មវិធីនឹងចាប់ផ្តើមទាញយកគ្រប់ភាគក្នុងពេលតែមួយ។
   - គាំទ្រការជ្រើសរើសភាគតាមចិត្ត (Select Range): ជ្រើសទាំងអស់, ដោះទាំងអស់, ឬកំណត់ភាគ 1-50, 51-100។
   - កំណត់ចំនួន Threads ទាញយកព្រមគ្នា (2, 4, 6, ឬ 8 Threads Turbo) តាមល្បឿនអ៊ីនធឺណិត។

3. **ការស្វែងរក និងវិភាគ Link ឆ្លាតវៃ (Smart Search & URL Parser)**:
   - អាចបិទភ្ជាប់ (Paste) Link ពី **Hongguo Duanju**៖
     - `https://hongguoduanju.com/player/7690829699181710361`
     - ឬ Series ID: `7690829699181710361`
   - អាចបិទភ្ជាប់ (Paste) Link ពី **DramaBox**៖
     - `https://www.dramaboxdb.com/movie/42000021382/deny-me-dragon-king`
     - ឬ Book ID: `42000021382`
   - អាចបិទភ្ជាប់ (Paste) Link ពី **iQIYI**៖
     - `https://www.iqiyi.com/a_19rrh8vyqd.html` ឬ `https://www.iq.com/album/...`
     - ឬ Album ID: `5328486914190101`
   - ស្វែងរកតាមឈ្មោះរឿង ឬពាក្យគន្លឹះ (Keyword Search) ឆ្លងកាត់វេទិកាទាំងបីព្រមគ្នា។

4. **ប្តូរ និងជ្រើសរើស Folder រក្សាទុកតាមចិត្ត (Persistent Folder Picker)**:
   - ប៊ូតុងជ្រើសរើសថតតាម Windows Dialog (Folder Picker)។
   - រក្សាទុកការកំណត់ជាប់ក្នុង `config.json` ទោះបីជាបិទបើកម៉ាស៊ីនឡើងវិញក៏មិនបាត់។

5. **ផ្ទាំងគ្រប់គ្រងការទាញយកផ្ទាល់ (Live Download Center Drawer)**:
   - ផ្ទាំង Slide-over នៅខាងស្តាំ បង្ហាញវឌ្ឍនភាព (Progress %) សម្រាប់ភាគនីមួយៗ និងសរុប។
   - បង្ហាញល្បឿនទាញយកផ្ទាល់ (MB/s), ទំហំ MB/Total MB និងស្ថានភាព (`Queued`, `Downloading`, `Completed ✅`)។
   - ប៊ូតុងបើកថតផ្ទុកវីដេអូក្នុង Windows Explorer ដោយផ្ទាល់។

---

## 🚀 របៀបដំណើរការ (How to Run)

### វិធីទី១៖ ដំណើរការដោយចុចពីរដង (ងាយស្រួលបំផុត)
- គ្រាន់តែ **Double-Click** លើឯកសារ `run.bat`
- កម្មវិធីនឹងចាប់ផ្តើមដំណើរការ Local Server និងបើក Browser ទៅកាន់ `http://127.0.0.1:8899` ដោយស្វ័យប្រវត្តិ!

### វិធីទី២៖ ដំណើរការតាម Terminal / PowerShell
```bash
py server.py
```
បន្ទាប់មកបើក Browser ហើយចូលទៅកាន់៖
```
http://127.0.0.1:8899
```

---

## 📂 រចនាសម្ព័ន្ធគម្រោង (Project Structure)

```
d:/New folder (36)/
├── server.py              # FastAPI Backend Server (REST API + WebSockets)
├── downloader.py          # Core Engine ទាញយក + Multi-threaded Queue Manager
├── dramabox_client.py     # DramaBox API Scraper, Metadata & Stream Engine
├── hongguo_resolver.py    # Hongguo Resolver សម្រាប់ដោះសោភាគ VIP CENC Decryption
├── ffmpeg.exe             # ឧបករណ៍ Decrypt MP4 CENC AES-CTR ល្បឿនលឿន
├── config.json            # ឯកសាររក្សាទុកការកំណត់ Folder និង Threads
├── run.bat                # ឯកសារសម្រាប់ចុចដំណើរការលើ Windows
├── downloads/             # ថតរក្សាទុកវីដេអូដែលបានទាញយក (រៀបចំតាមឈ្មោះរឿង)
│   └── [ឈ្មោះរឿង]/
│       ├── [ឈ្មោះរឿង]_EP01.mp4
│       └── [ឈ្មោះរឿង]_EP02.mp4 ...
└── static/                # ចំណុចប្រទាក់ក្រាហ្វិក (UI)
    ├── index.html         # HTML5 Dark Streaming UI (Hongguo + DramaBox)
    ├── style.css          # Design System, Glassmorphism & Custom Badges
    └── app.js             # JavaScript គ្រប់គ្រង WebSockets, Search, និង Batch Download
```

