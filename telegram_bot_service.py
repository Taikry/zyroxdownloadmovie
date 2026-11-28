"""
Telegram Bot Service for Taikry-Movies VIP-AI Downloader.
Handles automatic license requests, admin key generation, and version update broadcasts.
Bot: @tkmovieai_bot
"""

import os
import sys
import json
import time
import re
import asyncio
import logging
import threading
from typing import Dict, Any, Optional
from pathlib import Path
import requests

from license_service import generate_key, get_hwid
from update_service import save_config, load_config

logger = logging.getLogger(__name__)

def get_runtime_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent

class TelegramBotService:
    def __init__(self):
        self.config = load_config()
        self.token = self.config.get("telegram_bot_token", os.getenv("TELEGRAM_BOT_TOKEN", ""))
        self.bot_username = self.config.get("telegram_bot_username", "tkmovieai_bot")
        self.admin_chat_ids = set(self.config.get("telegram_admin_ids", []))
        # Support multiple authorized admin usernames (e.g. Heng_Taikry)
        raw_usernames = self.config.get("telegram_admin_usernames", ["Heng_Taikry"])
        self.admin_usernames = set(u.lower().lstrip("@") for u in raw_usernames)
        self.base_url = f"https://api.telegram.org/bot{self.token}"
        self.last_update_id = 0
        self.is_running = False
        self._thread: Optional[threading.Thread] = None

    def _save_admins(self):
        """Persist admin list to config.json."""
        try:
            save_config({
                "telegram_admin_ids": list(self.admin_chat_ids),
                "telegram_admin_usernames": list(self.admin_usernames)
            })
        except Exception as e:
            logger.error(f"[TelegramBot] Failed saving admins: {e}")

    def start_background(self):
        """Starts the bot polling in a background daemon thread."""
        if self.is_running or not self.token:
            return
        self.is_running = True
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()
        logger.info(f"[TelegramBot] Started polling for @{self.bot_username}...")

    def stop(self):
        self.is_running = False

    def send_message(self, chat_id: int, text: str, parse_mode: str = "Markdown", reply_markup: Optional[Dict] = None) -> bool:
        """Sends a Telegram message."""
        try:
            payload = {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": parse_mode
            }
            if reply_markup:
                payload["reply_markup"] = reply_markup if isinstance(reply_markup, (dict, list)) else json.loads(reply_markup)
            r = requests.post(f"{self.base_url}/sendMessage", json=payload, timeout=10)
            return r.status_code == 200
        except Exception as exc:
            logger.error(f"[TelegramBot] Send error: {exc}")
            return False

    def _poll_loop(self):
        while self.is_running:
            try:
                url = f"{self.base_url}/getUpdates"
                params = {
                    "offset": self.last_update_id + 1,
                    "timeout": 15
                }
                resp = requests.get(url, params=params, timeout=20)
                if resp.status_code == 200:
                    data = resp.json()
                    for item in data.get("result", []):
                        self.last_update_id = item["update_id"]
                        self._handle_update(item)
                elif resp.status_code == 409:
                    time.sleep(5)
                else:
                    time.sleep(2)
            except Exception as exc:
                time.sleep(3)

    def _handle_update(self, item: Dict[str, Any]):
        # Handle Callback Queries (inline buttons)
        if "callback_query" in item:
            self._handle_callback_query(item["callback_query"])
            return

        msg = item.get("message", {})
        chat = msg.get("chat", {})
        chat_id = chat.get("id")
        text = msg.get("text", "").strip()
        from_user = msg.get("from", {})
        username = from_user.get("username", "")
        first_name = from_user.get("first_name", "User")

        if not chat_id or not text:
            return

        # Auto-detect if user is in authorized admin usernames (e.g. Heng_Taikry)
        clean_user = username.lower().lstrip("@")
        if clean_user and clean_user in self.admin_usernames:
            if chat_id not in self.admin_chat_ids:
                self.admin_chat_ids.add(chat_id)
                self._save_admins()
                logger.info(f"[TelegramBot] Auto-registered admin @{username} (Chat ID: {chat_id})")

        is_adm = self._is_admin(chat_id, username)

        # 1. /start command
        if text.startswith("/start"):
            if is_adm:
                welcome = (
                    f"👑 **សួស្តី Super Admin @{username or first_name}!**\n"
                    f"ស្វាគមន៍មកកាន់ផ្ទាំងគ្រប់គ្រង **Taikry DOWNLOADER MOVIE AI**!\n\n"
                    f"🛠️ **Admin Commands សម្រាប់គ្រប់គ្រង:**\n"
                    f"• `/genkey <HWID> <days>` : បង្កើត Key តាមចំនួនថ្ងៃ (ឧ. `/genkey TK-ABE9-8BE0-A7DE 30`)\n"
                    f"• `/lifetime <HWID>` : បង្កើត Key អចិន្ត្រៃយ៍\n"
                    f"• `/payway` : មើលព័ត៌មាន និងតម្លៃ ABA PayWay KHQR\n"
                    f"• `/setpayway <m_id> <key> [mode]` : កំណត់គណនី ABA PayWay\n"
                    f"• `/postupdate <ver> <url> <changes>` : បង្ហោះកំណែថ្មីទៅ Users ទាំងអស់\n"
                    f"• `/admins` : មើលបញ្ជី Admin ទាំងអស់\n"
                    f"• `/addadmin <@user ឬ id>` : បន្ថែម Admin ថ្មី\n"
                    f"• `/removeadmin <@user ឬ id>` : ដក Admin ចេញ\n"
                    f"• `/myid` : មើល Chat ID របស់អ្នក\n\n"
                    f"💡 *នៅពេលភ្ញៀវផ្ញើ HWID ឬស្កេនទូទាត់តាម ABA PayWay ប្រព័ន្ធនឹងចេញ Key ជូនភ្ញៀវភ្លាមៗ!*"
                )
            else:
                welcome = (
                    f"👋 **សួស្តី {first_name}!**\n"
                    f"ស្វាគមន៍មកកាន់ **Taikry DOWNLOADER MOVIE AI** VIP Bot!\n\n"
                    f"🔑 **របៀបស្នើសុំ VIP License:**\n"
                    f"សូម Copy លេខកូដ **HWID** ពីក្នុងកម្មវិធីរបស់អ្នក (ឧ. `TK-ABE9-8BE0-A7DE`) "
                    f"រួចផ្ញើចូលមកក្នុង Bot នេះដើម្បីស្នើសុំ License Key។\n\n"
                    f"💬 **ទំនាក់ទំនង Admin ផ្ទាល់:** [@Heng_Taikry](https://t.me/Heng_Taikry)"
                )
            self.send_message(chat_id, welcome)
            return

        # 2. /myid command
        if text.startswith("/myid"):
            self.send_message(chat_id, f"🆔 **Telegram Chat ID របស់អ្នក:** `{chat_id}`\nAdmin Status: {'✅ មេ (Admin)' if is_adm else '❌ សមាជិក (User)'}")
            return

        # 3. /setadmin command (Allows the bot owner to register themselves)
        if text.startswith("/setadmin"):
            self.admin_chat_ids.add(chat_id)
            if username:
                self.admin_usernames.add(username.lower().lstrip("@"))
            self._save_admins()
            self.send_message(chat_id, f"🎉 **ជោគជ័យ!** Chat ID `{chat_id}` (@{username or first_name}) ត្រូវបានកំណត់ជា **Bot Admin** រួចរាល់ហើយ!")
            return

        # 4. /admins command (View all admins)
        if text.startswith("/admins"):
            if not is_adm:
                self.send_message(chat_id, "⚠️ អ្នកមិនមែនជា Admin ទេ!")
                return
            u_list = "\n".join([f"• @{u}" for u in self.admin_usernames]) if self.admin_usernames else "គ្មាន"
            id_list = "\n".join([f"• `{i}`" for i in self.admin_chat_ids]) if self.admin_chat_ids else "គ្មាន"
            msg = (
                f"👑 **បញ្ជីអ្នកគ្រប់គ្រង (Bot Admins):**\n\n"
                f"👤 **Admin Usernames:**\n{u_list}\n\n"
                f"🆔 **Active Admin Chat IDs:**\n{id_list}\n\n"
                f"➕ បន្ថែម Admin: `/addadmin <@user>`\n"
                f"➖ ដក Admin: `/removeadmin <@user>`"
            )
            self.send_message(chat_id, msg)
            return

        # 5. /addadmin command (Add new admin)
        if text.startswith("/addadmin"):
            if not is_adm:
                self.send_message(chat_id, "⚠️ អ្នកមិនមែនជា Admin ទេ!")
                return
            parts = text.split()
            if len(parts) < 2:
                self.send_message(chat_id, "⚠️ **ទម្រង់:** `/addadmin <@username ឬ Chat_ID>`\nឧទាហរណ៍៖ `/addadmin @co_admin` ឬ `/addadmin 123456789`")
                return
            target = parts[1].strip()
            if target.isdigit():
                t_id = int(target)
                self.admin_chat_ids.add(t_id)
                self._save_admins()
                self.send_message(chat_id, f"✅ បានបន្ថែម Admin Chat ID `{t_id}` ជោគជ័យ!")
            else:
                t_user = target.lstrip("@").lower()
                self.admin_usernames.add(t_user)
                self._save_admins()
                self.send_message(chat_id, f"✅ បានបន្ថែម Admin `@{target.lstrip('@')}` ជោគជ័យ!\n(នៅពេលគាត់ចូលទៅ Bot នោះប្រព័ន្ធនឹងកំណត់គាត់ជា Admin ដោយស្វ័យប្រវត្តិ)")
            return

        # 6. /removeadmin command (Remove an admin)
        if text.startswith("/removeadmin"):
            if not is_adm:
                self.send_message(chat_id, "⚠️ អ្នកមិនមែនជា Admin ទេ!")
                return
            parts = text.split()
            if len(parts) < 2:
                self.send_message(chat_id, "⚠️ **ទម្រង់:** `/removeadmin <@username ឬ Chat_ID>`")
                return
            target = parts[1].strip()
            if target.isdigit():
                t_id = int(target)
                self.admin_chat_ids.discard(t_id)
                self._save_admins()
                self.send_message(chat_id, f"🗑️ បានដក Admin Chat ID `{t_id}` ចេញជោគជ័យ!")
            else:
                t_user = target.lstrip("@").lower()
                if t_user == "heng_taikry":
                    self.send_message(chat_id, "⚠️ មិនអាចលុប Super Admin `@Heng_Taikry` បានទេ!")
                    return
                self.admin_usernames.discard(t_user)
                self._save_admins()
                self.send_message(chat_id, f"🗑️ បានដក Admin `@{target.lstrip('@')}` ចេញជោគជ័យ!")
            return

        # 7. /payway command (Admin only: View ABA PayWay settings & pricing)
        if text.startswith("/payway"):
            if not is_adm:
                self.send_message(chat_id, "⚠️ អ្នកមិនមែនជា Admin ទេ!")
                return
            from payway_service import payway_service
            cfg = payway_service.get_public_config()
            prices = cfg.get("pricing", {})
            msg = (
                f"💳 **ABA PAYWAY & KHQR CONFIGURATION**\n\n"
                f"🏢 **Merchant ID:** `{cfg.get('merchant_id') or 'មិនទាន់កំណត់ (Demo Mode)'}`\n"
                f"🔑 **API Key:** `{cfg.get('api_key_masked') or 'មិនទាន់កំណត់'}`\n"
                f"🌐 **Mode:** `{'SANDBOX (តេស្ត)' if cfg.get('is_sandbox') else 'LIVE (ផលិតកម្ម)'}`\n\n"
                f"💵 **តម្លៃកញ្ចប់ VIP:**\n"
                f"• 30 ថ្ងៃ: `${prices.get('30', 5.0):.2f} USD`\n"
                f"• 1 ឆ្នាំ: `${prices.get('365', 30.0):.2f} USD`\n"
                f"• Lifetime: `${prices.get('0', 50.0):.2f} USD`\n\n"
                f"⚙️ **កំណត់ ABA PayWay ថ្មី:**\n"
                f"`/setpayway <merchant_id> <api_key> [sandbox/live]`"
            )
            self.send_message(chat_id, msg)
            return

        # 8. /setpayway command (Admin only: Update ABA PayWay credentials)
        if text.startswith("/setpayway"):
            if not is_adm:
                self.send_message(chat_id, "⚠️ អ្នកមិនមែនជា Admin ទេ!")
                return
            parts = text.split()
            if len(parts) < 3:
                self.send_message(chat_id, "⚠️ **ទម្រង់:** `/setpayway <merchant_id> <api_key> [sandbox|live]`\n\nឧទាហរណ៍៖\n`/setpayway ec438491 582d93e8... live`")
                return
            m_id = parts[1].strip()
            a_key = parts[2].strip()
            mode = parts[3].strip().lower() if len(parts) > 3 else "sandbox"
            is_sand = mode != "live"
            from payway_service import payway_service
            payway_service.save_settings(merchant_id=m_id, api_key=a_key, is_sandbox=is_sand)
            self.send_message(chat_id, f"✅ **បានរក្សាទុក ABA PayWay ជោគជ័យ!**\nMerchant ID: `{m_id}`\nMode: `{'SANDBOX' if is_sand else 'LIVE'}`\nអតិថិជនអាចស្កេនទូទាត់ចេញ Key ស្វ័យប្រវត្តិតាម Web UI បានភ្លាមៗ!")
            return

        # 9. /genkey command (Admin only)
        if text.startswith("/genkey"):
            if not is_adm:
                self.send_message(chat_id, "⚠️ អ្នកមិនមែនជា Admin ទេ! សូមទាក់ទង Super Admin @Heng_Taikry។")
                return

            parts = text.split()
            if len(parts) < 2:
                self.send_message(chat_id, "⚠️ **ទម្រង់មិនត្រឹមត្រូវ:**\nសូមប្រើ៖ `/genkey <HWID> [days]`\nឧទាហរណ៍៖ `/genkey TK-ABE9-8BE0-A7DE 30`")
                return

            hwid = parts[1].strip().upper()
            days = 30
            if len(parts) >= 3:
                try:
                    days = int(parts[2])
                except ValueError:
                    days = 30

            key = generate_key(hwid=hwid, days=days, tier="VIP")
            resp = (
                f"🎉 **VIP LICENSE KEY GENERATED!**\n\n"
                f"👤 **Target HWID:** `{hwid}`\n"
                f"⏳ **Duration:** {days} ថ្ងៃ\n"
                f"💎 **Tier:** VIP\n"
                f"────────────────────\n"
                f"🔑 **Key:** `{key}`\n"
                f"────────────────────\n"
                f"👉 ចុចលើ Key ខាងលើដើម្បី Copy រួចផ្ញើទៅភ្ញៀវ!"
            )
            self.send_message(chat_id, resp)
            return

        # 5. /lifetime command (Admin only)
        if text.startswith("/lifetime"):
            if not self._is_admin(chat_id):
                self.send_message(chat_id, "⚠️ អ្នកមិនមែនជា Admin ទេ! សូមវាយ `/setadmin` ដើម្បីកំណត់ខ្លួនជា Admin។")
                return

            parts = text.split()
            if len(parts) < 2:
                self.send_message(chat_id, "⚠️ **ទម្រង់មិនត្រឹមត្រូវ:**\nសូមប្រើ៖ `/lifetime <HWID>`\nឧទាហរណ៍៖ `/lifetime TK-ABE9-8BE0-A7DE`")
                return

            hwid = parts[1].strip().upper()
            key = generate_key(hwid=hwid, days=0, tier="VIP")
            resp = (
                f"🌟 **LIFETIME VIP LICENSE KEY GENERATED!**\n\n"
                f"👤 **Target HWID:** `{hwid}`\n"
                f"♾️ **Duration:** អចិន្ត្រៃយ៍ (Lifetime Permanent)\n"
                f"💎 **Tier:** VIP\n"
                f"────────────────────\n"
                f"🔑 **Key:** `{key}`\n"
                f"────────────────────\n"
                f"👉 ចុចលើ Key ខាងលើដើម្បី Copy រួចផ្ញើទៅភ្ញៀវ!"
            )
            self.send_message(chat_id, resp)
            return

        # 6. /postupdate command (Admin only: Broadcast new version to all users)
        if text.startswith("/postupdate"):
            if not self._is_admin(chat_id):
                self.send_message(chat_id, "⚠️ អ្នកមិនមែនជា Admin ទេ!")
                return

            # Format: /postupdate <version> <download_url> <changelog>
            # Example: /postupdate 32.0.0 https://t.me/c/123 - Fixed Hongguo VIP
            parts = text.split(maxsplit=3)
            if len(parts) < 4:
                self.send_message(chat_id, "⚠️ **ទម្រង់មិនត្រឹមត្រូវ:**\n`/postupdate <version> <download_url> <changelog>`\n\nឧទាហរណ៍៖\n`/postupdate 32.0.0 https://t.me/tkmovieai_bot - Fixed Hongguo download issue`")
                return

            ver = parts[1].strip()
            dl_url = parts[2].strip()
            changelog = parts[3].strip()

            update_data = {
                "version": ver,
                "download_url": dl_url,
                "changelog": changelog,
                "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")
            }

            up_file = get_runtime_base_dir() / "latest_update.json"
            up_file.write_text(json.dumps(update_data, indent=2, ensure_ascii=False), encoding="utf-8")

            self.send_message(chat_id, f"🚀 **កំណែអាប់ដេតថ្មី v{ver} ត្រូវបានរក្សាទុកជោគជ័យ!**\nរាល់ពេល User បើកកម្មវិធី វានឹងលោតផ្ទាំង Popup ឱ្យគេ Download ភ្លាមៗ!")
            return

        # 7. Customer sends an HWID (Regex match: TK-XXXX-XXXX-XXXX)
        hwid_match = re.search(r'\bTK-[A-F0-9]{4}-[A-F0-9]{4}-[A-F0-9]{4}\b', text.upper())
        if hwid_match:
            customer_hwid = hwid_match.group(0)
            u_tag = f"@{username}" if username else first_name

            # Confirm to customer
            self.send_message(
                chat_id,
                f"✅ **បានទទួលសំណើសុំ VIP License!**\n\n"
                f"💻 **HWID របស់អ្នក:** `{customer_hwid}`\n\n"
                f"សូមរង់ចាំ Admin ពិនិត្យ និងចេញ Key ជូនអ្នកក្នុងពេលបន្តិចទៀតនេះ។"
            )

            # Forward to Admin(s) with quick inline buttons
            for adm_id in self.admin_chat_ids:
                keyboard = {
                    "inline_keyboard": [
                        [
                            {"text": "🔑 ចេញ Key 30 ថ្ងៃ", "callback_data": f"gen:{customer_hwid}:30:{chat_id}"},
                            {"text": "🔑 ចេញ Key 365 ថ្ងៃ", "callback_data": f"gen:{customer_hwid}:365:{chat_id}"}
                        ],
                        [
                            {"text": "🌟 ចេញ Key Lifetime", "callback_data": f"gen:{customer_hwid}:0:{chat_id}"}
                        ]
                    ]
                }
                admin_alert = (
                    f"📩 **មានសំណើសុំ VIP LICENSE ថ្មី!**\n\n"
                    f"👤 **Customer:** {u_tag} (ID: `{chat_id}`)\n"
                    f"💻 **HWID:** `{customer_hwid}`\n\n"
                    f"👇 សូមជ្រើសរើសដើម្បីបង្កើត Key ជូនភ្ញៀវដោយស្វ័យប្រវត្តិ៖"
                )
                self.send_message(adm_id, admin_alert, reply_markup=keyboard)
            return

        # Default echo / help
        self.send_message(chat_id, "💡 សូមផ្ញើលេខ **HWID** (ឧ. `TK-ABE9-8BE0-A7DE`) ដើម្បីស្នើសុំ License VIP ឬ វាយ `/start` ដើម្បីមើលបញ្ជី Commands។")

    def _handle_callback_query(self, query: Dict[str, Any]):
        """Handles 1-click license generation buttons clicked by Admin."""
        query_id = query.get("id")
        data = query.get("data", "")
        from_user = query.get("from", {})
        admin_id = from_user.get("id")

        if query_id:
            try:
                requests.post(f"{self.base_url}/answerCallbackQuery", json={"callback_query_id": query_id}, timeout=5)
            except Exception:
                pass

        if not data.startswith("gen:"):
            return

        # Format: gen:<hwid>:<days>:<customer_chat_id>
        parts = data.split(":")
        if len(parts) < 4:
            return

        hwid = parts[1]
        days = int(parts[2])
        customer_id = int(parts[3])

        key = generate_key(hwid=hwid, days=days, tier="VIP")
        dur_str = "អចិន្ត្រៃយ៍ (Lifetime)" if days == 0 else f"{days} ថ្ងៃ"

        # 1. Send key to Customer
        customer_msg = (
            f"🎉 **អបអរសាទរ! VIP LICENSE របស់អ្នកត្រូវបានបង្កើតហើយ!**\n\n"
            f"💻 **HWID:** `{hwid}`\n"
            f"⏳ **សុពលភាព:** {dur_str}\n"
            f"────────────────────\n"
            f"🔑 **Activation Key:**\n`{key}`\n"
            f"────────────────────\n"
            f"👉 សូម Copy កូដខាងលើ រួចយកទៅ Paste ក្នុងប្រអប់ដោះសោលើកម្មវិធី Taikry-Movies ដើម្បីប្រើប្រាស់ Full VIP!"
        )
        self.send_message(customer_id, customer_msg)

        # 2. Notify Admin
        self.send_message(
            admin_id,
            f"✅ **បានបង្កើត និងផ្ញើ Key ទៅកាន់ភ្ញៀវជោគជ័យ!**\n"
            f"Target: `{customer_id}`\nKey: `{key}`"
        )

    def _is_admin(self, chat_id: int, username: str = "") -> bool:
        if chat_id in self.admin_chat_ids:
            return True
        clean_user = (username or "").lower().lstrip("@")
        if clean_user and clean_user in self.admin_usernames:
            self.admin_chat_ids.add(chat_id)
            self._save_admins()
            return True
        if not self.admin_chat_ids and not self.admin_usernames:
            return True
        return False

telegram_bot_service = TelegramBotService()
