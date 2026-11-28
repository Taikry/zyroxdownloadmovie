# Taikry-Movies VIP License & Bakong KHQR Portal (Render Deployment)

Online license storefront using **Bakong Open API (`api-bakong.nbc.gov.kh`)** real-time KHQR verification (with SSE streaming + polling fallback) and **ABA PayWay** fallback.

## 1. Deploy to Render
1. Push this repository to GitHub.
2. On [Render](https://dashboard.render.com/), click **New +** -> **Blueprint** (or **Web Service**) and select your GitHub repository.
3. Render reads `render.yaml` automatically:
   - **Build Command:** `pip install -r requirements-render.txt`
   - **Start Command:** `uvicorn portal_app:app --host 0.0.0.0 --port $PORT`
   - **Health Check:** `/health`

## 2. Required Render Environment Variables
Set these in Render Dashboard -> **Environment**:
- `BAKONG_ACCOUNT_ID`: Your Bakong ID (e.g. `heng_taikry@bkrt`)
- `BAKONG_API_TOKEN` (or `BAKONG_TOKEN`): Your Bakong Open API Bearer token from `https://api-bakong.nbc.gov.kh`
- `BAKONG_API_URL`: `https://api-bakong.nbc.gov.kh` (or a Cambodia relay URL if hosted outside Cambodia and NBC blocks non-KH IPs)
- `BAKONG_MERCHANT_NAME`: Display name on KHQR (max 25 chars, e.g. `ZYROX AI`)
- `BAKONG_CURRENCY`: `USD` or `KHR`
- `LICENSE_SECRET_SALT`: Must match `license_service.py` in your desktop app
- `ADMIN_SECRET`: Secret token for `/api/admin/*` endpoints (`X-Admin-Secret` header)
- `SESSION_SECRET`: Secret key for signing user login cookies
- `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`: From Google Cloud Console (add `https://<your-app>.onrender.com/auth/google/callback` as Authorized Redirect URI)
- `ADMIN_EMAILS`: Comma-separated Google emails allowed to open the Admin Dashboard in the web UI
- *(Optional)* `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ADMIN_IDS`: For instant Telegram alerts when a customer pays

## 3. Run Locally
```powershell
.\.venv\Scripts\python.exe -m uvicorn portal_app:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` (or prefill HWID: `http://127.0.0.1:8000/?hwid=TK-ABE9-8BE0-A7DE&plan=30`).
