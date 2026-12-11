import os
import subprocess
import sys

_REQ_FALLBACK = [
    "aiogram>=3.13,<4", "aiohttp>=3.9", "telethon>=1.36", "yt-dlp[default]",
    "qrcode[pil]", "Pillow", "python-docx", "edge-tts", "reportlab", "lameenc",
]


def _ensure_deps():
    """Render'da kutubxonalar o'rnatilmagan bo'lsa (ModuleNotFoundError), ularni o'zi o'rnatib, botni qayta ishga tushiradi."""
    try:
        import aiohttp  # noqa: F401
        import aiogram  # noqa: F401
        import telethon  # noqa: F401
        return
    except ImportError as e:
        if os.environ.get("_DEPS_BOOTSTRAPPED"):
            raise
        print(f"Kutubxona topilmadi ({e}). O'rnatilmoqda...", flush=True)
        req = os.path.join(os.path.dirname(os.path.abspath(__file__)), "requirements.txt")
        args = ["-r", req] if os.path.exists(req) else _REQ_FALLBACK
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--no-cache-dir", *args])
        os.environ["_DEPS_BOOTSTRAPPED"] = "1"
        os.execv(sys.executable, [sys.executable] + sys.argv)


_ensure_deps()

import asyncio
import copy
import time
import aiohttp
import base64
import glob
import hashlib
import io
import logging
from datetime import datetime, timedelta, timezone, date
import json
import os
import random
import re
import threading
from urllib.parse import quote
from collections import OrderedDict
from http.server import HTTPServer, BaseHTTPRequestHandler

from aiogram import BaseMiddleware, Bot, Dispatcher, F, types
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeDefault,
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    WebAppInfo,
)
from telethon import TelegramClient, functions
from telethon.sessions import StringSession
from telethon.errors import (
    PhoneCodeInvalidError,
    PhoneCodeExpiredError,
    AuthKeyDuplicatedError,
    UserDeactivatedError,
    SessionPasswordNeededError,
)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "8817958511:AAF6VJWPiwjSlsy9nefL2SbqVXGvpq5PG1I")

API_ID = int(os.environ.get("API_ID", 27309538))
API_HASH = os.environ.get("API_HASH", "a728b10f5fe73b9d2eec290147f7c74c")

CARD_NUMBER = "9860606758705960"
CARD_OWNER = "Muxiddinova V"

ADMIN_ID = 8488328091

TASHKENT_TZ = timezone(timedelta(hours=5))

DAYS_OF_WEEK_UZ = {
    0: "dushanba",
    1: "seshanba",
    2: "chorshanba",
    3: "payshanba",
    4: "juma",
    5: "shanba",
    6: "yakshanba"
}

ADMIN_USERNAME = "soatbotSUPPORT"
DEV_USERNAME = "mrCODERRR"

PREMIUM_EMOJI = {}

os.makedirs("sessions", exist_ok=True)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip().strip('"').strip("'")
GITHUB_REPO = os.environ.get("GITHUB_REPO", "isaqjonovabdulloh59-svg/REPO_NOMI")
GITHUB_REPO = re.sub(r"^(https?://)?(www\.)?github\.com/", "", GITHUB_REPO.strip()).strip("/").removesuffix(".git")
GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main")

DB_FILE = "users_db.json"
PROMO_FILE = "promos_db.json"

db_lock = threading.Lock()


def pe(name, fallback):
    """Premium emoji (agar ID berilgan bo'lsa), aks holda oddiy emoji. HTML parse_mode uchun."""
    eid = PREMIUM_EMOJI.get(name)
    return f'<tg-emoji emoji-id="{eid}">{fallback}</tg-emoji>' if eid else fallback


_BTN_FIELDS = InlineKeyboardButton.model_fields


def ibtn(text, callback_data=None, url=None, style=None, icon=None):
    """Inline tugma. aiogram yangi bo'lsa rangli (style) va premium ikonka (icon) qo'llanadi,
    eski bo'lsa jimgina oddiy tugma bo'ladi. style: 'primary' | 'success' | 'danger'."""
    kw = {"text": text}
    if callback_data:
        kw["callback_data"] = callback_data
    if url:
        kw["url"] = url
    if style and "style" in _BTN_FIELDS:
        kw["style"] = style
    if icon and "icon_custom_emoji_id" in _BTN_FIELDS:
        kw["icon_custom_emoji_id"] = icon
    return InlineKeyboardButton(**kw)


def strip_clock(name):
    """Faqat boshidagi eski soat emojisini (🕐–🕧) olib tashlaydi. Bo'sh bo'lsa '' qaytaradi."""
    name = re.sub(r"^[\U0001F550-\U0001F567\s]+", "", name or "")
    return name if name.strip() else ""


def clean_first_name(name):
    return strip_clock(name) or "User"


async def current_first_name(user_id, u_data):
    """Odamning HOZIRGI ismini Telegram'dan o'qiydi (u o'zgartirgan bo'lsa ham). Topilmasa — saqlangan ismni."""
    conn_id = u_data.get("biz_connection_id")
    fresh = ""
    if conn_id:
        try:
            conn = await bot.get_business_connection(business_connection_id=conn_id)
            fresh = strip_clock(conn.user.first_name)
        except Exception:
            fresh = ""
    if fresh:
        if u_data.get("biz_first_name") != fresh:
            u_data["biz_first_name"] = fresh
            save_db(db)
        return fresh
    return clean_first_name(u_data.get("biz_first_name"))


WEBAPP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webapp", "index.html")


def webapp_url():
    """Mini App manzili: WEBAPP_URL yoki Render'ning RENDER_EXTERNAL_URL (+ /app). Yo'q bo'lsa None."""
    base = (os.environ.get("WEBAPP_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if not base.startswith("https://"):
        return None
    return base if base.endswith("/app") else base + "/app"


class SimpleHandler(BaseHTTPRequestHandler):
    def _api(self, fn, arg):
        import asyncio as _aio
        code, out = 200, {"ok": False}
        try:
            if MAIN_LOOP is None:
                raise RuntimeError("bot hali ishga tushmagan")
            out = _aio.run_coroutine_threadsafe(fn(arg), MAIN_LOOP).result(timeout=15)
        except Exception as e:
            print("API xatosi:", repr(e)[:200])
            code, out = 500, {"ok": False, "error": "server"}
        data = json.dumps(out, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        fn = API_ROUTES.get(self.path.split("?")[0])
        if fn:
            try:
                n = min(int(self.headers.get("Content-Length", 0)), 4096)
                body = json.loads(self.rfile.read(n) or b"{}")
            except Exception:
                body = {}
            self._api(fn, body if isinstance(body, dict) else {})
            return
        self.send_response(404)
        self.end_headers()

    def do_GET(self):
        if self.path.split("?")[0] == "/api/top":
            from urllib.parse import parse_qs, urlparse
            self._api(game_top, (parse_qs(urlparse(self.path).query).get("d") or [""])[0])
            return
        if self.path.split("?")[0].rstrip("/") in ("/app", "/app/index.html"):
            try:
                with open(WEBAPP_FILE, "rb") as f:
                    page = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(page)
            except Exception:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"webapp/index.html topilmadi")
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running successfully!")
    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

def run_web_server():
    port = int(os.environ.get("PORT", 10000))
    from http.server import ThreadingHTTPServer
    server = ThreadingHTTPServer(("0.0.0.0", port), SimpleHandler)
    server.serve_forever()


def load_db():
    with db_lock:
        if os.path.exists(DB_FILE):
            try:
                with open(DB_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}


def save_db(data):
    with db_lock:
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
    request_backup()


def load_promos():
    if os.path.exists(PROMO_FILE):
        try:
            with open(PROMO_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {"DEFAULTPROMO": {"amount": 2000, "uses": 10}}


def save_promos(data):
    with open(PROMO_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)
    request_backup()


db = load_db()
promos_db = load_promos()

_backup_scheduled = False


def request_backup():
    global _backup_scheduled
    if not GITHUB_TOKEN or _backup_scheduled:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _backup_scheduled = True
    loop.create_task(_delayed_github_push())


async def _delayed_github_push(delay=5):
    global _backup_scheduled
    await asyncio.sleep(delay)
    _backup_scheduled = False
    await push_to_github()

_github_lock = asyncio.Lock()

_last_pushed_fp = None
_github_fail_count = 0


def _db_fingerprint():
    raw = json.dumps([db, promos_db], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _github_explain(status):
    if status == 401:
        return "TOKEN yaroqsiz yoki muddati tugagan (401). Yangi GITHUB_TOKEN yarating va Render'ga qo'ying."
    if status == 403:
        return "Token ruxsati yetmaydi yoki limit tugagan (403). Token 'Contents: Read and write' ruxsatiga ega bo'lsin."
    if status == 404:
        return f"Repo/branch topilmadi yoki token reponi ko'rmaydi (404). GITHUB_REPO={GITHUB_REPO}, GITHUB_BRANCH={GITHUB_BRANCH}"
    return f"HTTP {status}"


async def _github_put_file(session, path, content: bytes, message):
    """Faylni GitHub'ga yozadi. Vaqtincha xatolarda (409/422/5xx/tarmoq) 4 martagacha qayta urinadi. True/False qaytaradi."""
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
    }
    for attempt in range(4):
        try:
            sha = None
            async with session.get(url, headers=headers, params={"ref": GITHUB_BRANCH}) as r:
                if r.status == 200:
                    sha = (await r.json()).get("sha")
                elif r.status in (401, 403):
                    logging.error(f"GitHub {path}: {_github_explain(r.status)}")
                    return False
            body = {
                "message": message,
                "content": base64.b64encode(content).decode("ascii"),
                "branch": GITHUB_BRANCH,
            }
            if sha:
                body["sha"] = sha
            async with session.put(url, headers=headers, json=body) as r:
                if r.status in (200, 201):
                    return True
                text = await r.text()
                if r.status in (401, 403, 404):
                    logging.error(f"GitHub {path} yozilmadi: {_github_explain(r.status)}")
                    return False
                logging.error(f"GitHub {path} yozilmadi (urinish {attempt + 1}/4): {r.status} {text[:200]}")
        except Exception as e:
            logging.error(f"GitHub {path} tarmoq xatosi (urinish {attempt + 1}/4): {e}")
        await asyncio.sleep(2 * (attempt + 1))
    return False


async def push_to_github():
    """users_db.json va promos_db.json ni GitHub'ga yangilaydi. Muvaffaqiyatli bo'lsa True."""
    global _last_synced, _last_pushed_fp, _github_fail_count
    if not GITHUB_TOKEN:
        return False
    async with _github_lock:
        try:
            now = datetime.now(TASHKENT_TZ).strftime("%Y-%m-%d %H:%M:%S")
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as session:
                remote = await fetch_remote_db(session)
                if remote is None:
                    logging.error("GitHub bazasini o'qib bo'lmadi — zaxira eski nusxa ustiga yozilmaydi (keyingi urinishda qayta uriniladi)")
                    _github_fail_count += 1
                    return False
                banned = merge_remote(remote)
                if banned:
                    await kick_banned(banned)
                fp = _db_fingerprint()
                users_bytes = json.dumps(db, ensure_ascii=False, indent=4).encode("utf-8")
                promos_bytes = json.dumps(promos_db, ensure_ascii=False, indent=4).encode("utf-8")
                ok1 = await _github_put_file(session, "users_db.json", users_bytes, f"Auto backup {now} [skip render] [skip ci]")
                ok2 = await _github_put_file(session, "promos_db.json", promos_bytes, f"Auto backup {now} [skip render] [skip ci]")
                await _github_put_file(session, SCAM_FILE, json.dumps(scammers_db, ensure_ascii=False, indent=1).encode("utf-8"),
                                       f"Auto backup {now} [skip render] [skip ci]")
            if ok1 and ok2:
                _last_synced = copy.deepcopy(db)
                _last_pushed_fp = fp
                _github_fail_count = 0
                return True
            _github_fail_count += 1
            return False
        except Exception as e:
            logging.error(f"GitHub push xatosi: {e}")
            _github_fail_count += 1
            return False


async def github_autosave_loop():
    """Baza o'zgargan bo'lsa (kim nima o'rnatgan bo'lsa ham) GitHub'ga o'zi yozadi. Xato bo'lsa qayta uriniladi."""
    await asyncio.sleep(15)
    while True:
        try:
            if GITHUB_TOKEN and not _github_lock.locked() and _db_fingerprint() != _last_pushed_fp:
                await push_to_github()
        except Exception as e:
            logging.error(f"Avto-saqlash xatosi: {e}")
        await asyncio.sleep(min(30 * (2 ** min(_github_fail_count, 4)), 300) if _github_fail_count else 30)


_last_synced = {}


async def fetch_remote_db(session):
    """GitHub'dagi users_db.json ni o'qiydi. Xato bo'lsa None."""
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/users_db.json"
    headers = {"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github.raw+json"}
    try:
        async with session.get(url, headers=headers, params={"ref": GITHUB_BRANCH}) as r:
            if r.status == 404:
                logging.error(f"GitHub: users_db.json topilmadi yoki repo/token noto'g'ri (404). GITHUB_REPO={GITHUB_REPO}")
                return {}
            if r.status != 200:
                logging.error(f"GitHub baza o'qilmadi: HTTP {r.status} — {_github_explain(r.status)}")
                return None
            data = json.loads(await r.text())
            return data if isinstance(data, dict) else None
    except Exception as e:
        logging.error(f"GitHub baza o'qilmadi: {e}")
        return None


def merge_remote(remote):
    """Tashqarida (userbot orqali) o'zgargan maydonlarni xotiradagi db ga qo'shadi.
    Faqat GitHub'da asosdan farq qilgan maydonlar olinadi; balans — farq (delta) sifatida qo'shiladi.
    -> yangi bloklangan foydalanuvchilar ro'yxati"""
    newly_banned = []
    for uid, r in remote.items():
        if not isinstance(r, dict):
            continue
        cur = db.get(uid)
        if cur is None:
            db[uid] = copy.deepcopy(r)
            continue
        base = _last_synced.get(uid)
        if base is None:
            continue
        for k, rv in r.items():
            if rv == base.get(k):
                continue
            if k == "balance" and isinstance(rv, (int, float)) and isinstance(base.get(k, 0), (int, float)):
                cur[k] = (cur.get(k, 0) or 0) + (rv - (base.get(k, 0) or 0))
            elif k == "banned" or cur.get(k) == base.get(k):
                if k == "banned" and rv and not cur.get("banned"):
                    newly_banned.append(uid)
                cur[k] = copy.deepcopy(rv)
    return newly_banned


async def kick_banned(uids):
    """Bloklanganlarning soatini to'xtatadi (aylanalar active_* dan chiqib ketadi)."""
    for uid in uids:
        try:
            i = int(uid)
        except ValueError:
            continue
        active_biz_clocks.pop(i, None)
        cl = active_clocks.pop(i, None)
        u = db.get(uid, {})
        u["clock_active"] = False
        u["biz_active"] = False
        u["antidelete_active"] = False
        if cl is not None:
            try:
                await cl.disconnect()
            except Exception:
                pass
        print(f"BLOKLANDI: {uid} — soat to'xtatildi")


async def sync_remote_loop():
    """Har 60 soniyada GitHub'dagi o'zgarishlarni (userbot amallarini) olib turadi."""
    global _last_synced
    while True:
        await asyncio.sleep(60)
        if not GITHUB_TOKEN or _github_lock.locked():
            continue
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
                remote = await fetch_remote_db(session)
            if remote is None:
                continue
            banned = merge_remote(remote)
            _last_synced = copy.deepcopy(remote)
            if banned:
                await kick_banned(banned)
            with db_lock:
                with open(DB_FILE, "w", encoding="utf-8") as f:
                    json.dump(db, f, ensure_ascii=False, indent=4)
        except Exception as e:
            logging.error(f"Sinxron xatosi: {e}")


_ban_notice_at = {}


def ban_notice_text(reason=None):
    r = f"\n\n📝 <b>Sabab:</b> {esc(reason)}" if reason else ""
    return (
        "🚫 <b>Siz bloklangansiz!</b>"
        f"{r}\n\n"
        "Agar buni xato deb hisoblasangiz, to'lov chekingiz yoki muammo <b>skrinshotini</b> "
        f"@{ADMIN_USERNAME} ga yuboring — admin ko'rib chiqadi."
    )


def ban_notice_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [ibtn("📞 Support", url=f"https://t.me/{ADMIN_USERNAME}", style="primary")]
    ])


class BanMiddleware(BaseMiddleware):
    """banned=true bo'lgan foydalanuvchiga 'Siz bloklangansiz' + Support tugmasi ko'rsatiladi (admin bundan mustasno)."""
    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if user and user.id != ADMIN_ID and db.get(str(user.id), {}).get("banned"):
            if isinstance(event, types.CallbackQuery):
                try:
                    await event.answer(f"🚫 Siz bloklangansiz! Support: @{ADMIN_USERNAME}", show_alert=True)
                except Exception:
                    pass
            else:
                now = time.time()
                if now - _ban_notice_at.get(user.id, 0) > 30:
                    _ban_notice_at[user.id] = now
                    try:
                        await bot.send_message(
                            user.id,
                            ban_notice_text(db.get(str(user.id), {}).get("banned_reason")),
                            reply_markup=ban_notice_kb(), parse_mode="HTML",
                        )
                    except Exception:
                        pass
            return
        return await handler(event, data)


def _apply_backup(data):
    """Zaxira ma'lumotini xotiraga va diskka (sessiyalar bilan) tiklaydi."""
    db.clear(); db.update(data.get("db", {}))
    promos_db.clear(); promos_db.update(data.get("promos", {}))
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=4)
    with open(PROMO_FILE, "w", encoding="utf-8") as f:
        json.dump(promos_db, f, ensure_ascii=False, indent=4)
    os.makedirs("sessions", exist_ok=True)
    count = 0
    for name, b64 in data.get("sessions", {}).items():
        safe = os.path.basename(name)
        if not safe.endswith(".session"):
            continue
        with open(os.path.join("sessions", safe), "wb") as f:
            f.write(base64.b64decode(b64))
        count += 1
    return count

user_sessions = {}
active_clocks = {}
active_biz_clocks = {}
biz_conn_to_user = {}
business_msg_cache = OrderedDict()
BUSINESS_CACHE_LIMIT = 3000

apk_alerts = {}
APK_ALERTS_LIMIT = 30


def get_user_data(user_id):
    str_id = str(user_id)
    if str_id not in db:
        db[str_id] = {
            "balance": 0,
            "plan": "Free",
            "joined_date": datetime.now(TASHKENT_TZ).strftime("%Y-%m-%d %H:%M:%S"),
            "clock_active": False,
            "nick_clock": True,
            "bio_clock": False,
            "bio_type": "oddiy",
            "online_mode": False,
            "referrals_count": 0,
            "clock_installed_referrals": 0,
            "used_promos": [],
            "birthday_date": "12-25",
            "plan_expire": "Mavjud emas",
            "plan_start": None,
            "font_style": "Default",
            "saved_pubg_id": None,
            "setup_method": None,
            "biz_connection_id": None,
            "biz_active": False,
            "biz_can_name": False,
            "biz_can_bio": False,
            "biz_can_msg": False,
            "biz_base_bio": "",
            "antidelete_active": False,
            "biz_first_name": "",
            "apk_guard_active": False,
        }
        save_db(db)
    return db[str_id]


def apply_font(text, font_style):
    if font_style == "Monospace":
        trans = str.maketrans("0123456789", "𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿")
        return text.translate(trans)
    elif font_style == "Bold":
        trans = str.maketrans("0123456789", "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗")
        return text.translate(trans)
    elif font_style == "Double Struck":
        trans = str.maketrans("0123456789", "𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡")
        return text.translate(trans)
    elif font_style == "Circle":
        trans = str.maketrans("0123456789", "⓪①②③④⑤⑥⑦⑧⑨")
        return text.translate(trans)
    elif font_style == "SuperScript":
        trans = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
        return text.translate(trans)
    elif font_style == "SubScript":
        trans = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
        return text.translate(trans)
    elif font_style == "Strike-Through":
        return "".join([c + "\u0336" if c.isdigit() else c for c in text])
    elif font_style == "Bold Serif":
        trans = str.maketrans("0123456789", "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗")
        return text.translate(trans)
    elif font_style == "Double Circle":
        trans = str.maketrans("0123456789", "⓪①②③④⑤⑥⑦⑧⑨")
        return text.translate(trans)
    elif font_style == "Dark Circle":
        trans = str.maketrans("0123456789", "⓪①②③④⑤⑥⑦⑧⑨")
        return text.translate(trans)
    elif font_style == "Crazify":
        styles = ["Default", "Monospace", "Bold", "Double Struck", "Circle"]
        chosen = random.choice(styles)
        if chosen != "Crazify":
            return apply_font(text, chosen)
    return text


FREE_BIO_TAG = "✨ Soat @tmclock_bot orqali qo'yildi"
BIO_MAX = 70


def effective_font(u_data):
    """Font faqat Premium tarifida ishlaydi. Boshqalarda doim oddiy (Default) shrift."""
    if u_data.get("plan") in PREMIUM_PLANS:
        return u_data.get("font_style", "Default")
    return "Default"


def biz_should_set_bio(u_data):
    """Business usulida bioni yangilash kerakmi? Free'da doim (yozuv o'chirilsa qayta chiqadi)."""
    if not u_data.get("biz_can_bio", False):
        return False
    plan = u_data.get("plan")
    if plan == "Free":
        u_data["biz_tag_set"] = True
        return True
    if u_data.get("bio_clock", False) and plan in BIO_PLANS:
        u_data["biz_tag_set"] = True
        return True
    if u_data.get("biz_tag_set", False):
        u_data["biz_tag_set"] = False
        return True
    return False


def get_hijri_qurbon_hayiti(year):
    qurbon_dates = {
        2025: (datetime(2025, 6, 6, tzinfo=TASHKENT_TZ), "05:30"),
        2026: (datetime(2026, 5, 27, tzinfo=TASHKENT_TZ), "05:30"),
        2027: (datetime(2027, 5, 17, tzinfo=TASHKENT_TZ), "05:30"),
        2028: (datetime(2028, 5, 6, tzinfo=TASHKENT_TZ), "05:30"),
    }
    target_dt = qurbon_dates.get(year, (datetime(year, 6, 1, tzinfo=TASHKENT_TZ), "05:30"))
    return target_dt


PREMIUM_PLANS = ("Premium", "Ultra")
BIO_PLANS = ["Standard", "Plus", "Premium", "Ultra"]
BIO_PLANS_TEXT = "Standard ⏰, Plus ✨, Premium ⭐️ va Ultra 💎"


def fmt_dur(seconds):
    """Soniyani '15 kun 4 soat 15 min' ko'rinishiga o'tkazadi (nol birliklar tushirib qoldiriladi)."""
    total_min = max(int(seconds) // 60, 0)
    days, rem = divmod(total_min, 1440)
    hours, mins = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days} kun")
    if days or hours:
        parts.append(f"{hours} soat")
    parts.append(f"{mins} min")
    return " ".join(parts)


def _minute_floor(dt):
    return dt.replace(second=0, microsecond=0)


def countdown_line(emoji, title, month, day, now_dt, today_text, show_wday=True):
    """Aniq sanagacha (har yili 00:00 da boshlanadi) qancha vaqt qolganini hisoblaydi."""
    now_m = _minute_floor(now_dt)
    if now_m.month == month and now_m.day == day:
        return today_text
    target = datetime(now_m.year, month, day, 0, 0, tzinfo=TASHKENT_TZ)
    if target <= now_m:
        target = datetime(now_m.year + 1, month, day, 0, 0, tzinfo=TASHKENT_TZ)
    left = fmt_dur((target - now_m).total_seconds())
    wd = f" ({DAYS_OF_WEEK_UZ[target.weekday()]})" if show_wday else ""
    return f"{emoji} {title} {left} qoldi{wd}"


NAMOZ_CITIES = {
    "toshkent":  ("Toshkent",  41.2995, 69.2401, 1,   ["toshkent-shahri", "toshkent"]),
    "fargona":   ("Farg'ona",  40.3842, 71.7843, 77,  ["fargona-shahri", "fargona"]),
    "qoqon":     ("Qo'qon",    40.5286, 70.9425, 78,  ["qoqon-shahri", "qoqon"]),
    "namangan":  ("Namangan",  40.9983, 71.6726, 149, ["namangan-shahri", "namangan"]),
    "andijon":   ("Andijon",   40.7821, 72.3442, 17,  ["andijon-shahri", "andijon"]),
    "samarqand": ("Samarqand", 39.6542, 66.9597, 47,  ["samarqand-shahri", "samarqand"]),
    "buxoro":    ("Buxoro",    39.7747, 64.4286, 34,  ["buxoro-shahri", "buxoro"]),
    "navoiy":    ("Navoiy",    40.0844, 65.3792, 136, ["navoiy-shahri", "navoiy"]),
    "jizzax":    ("Jizzax",    40.1158, 67.8422, 107, ["jizzax-shahri", "jizzax"]),
    "guliston":  ("Guliston",  40.4897, 68.7842, 67,  ["guliston-shahri", "guliston"]),
    "qarshi":    ("Qarshi",    38.8606, 65.7891, 121, ["qarshi-shahri", "qarshi"]),
    "termiz":    ("Termiz",    37.2242, 67.2783, 162, ["termiz-shahri", "termiz"]),
    "urganch":   ("Urganch",   41.5500, 60.6333, 96,  ["urganch-shahri", "urganch"]),
    "nukus":     ("Nukus",     42.4531, 59.6103, 176, ["nukus-shahri", "nukus"]),
}
DEFAULT_CITY = "toshkent"
PRAYER_NAMES = {"bomdod": "Bomdod", "peshin": "Peshin", "asr": "Asr", "shom": "Shom", "xufton": "Xufton"}


def city_of(u_data):
    c = (u_data or {}).get("prayer_city", DEFAULT_CITY)
    return c if c in NAMOZ_CITIES else DEFAULT_CITY


def city_name(key):
    return NAMOZ_CITIES.get(key, NAMOZ_CITIES[DEFAULT_CITY])[0]


def calc_prayer_local(d, city=DEFAULT_CITY):
    """Internet bo'lmasa ishlatiladigan zaxira hisob (astronomik formula). Taxminiy: bir necha daqiqa xato."""
    import math
    _, lat, lng, _, _ = NAMOZ_CITIES.get(city, NAMOZ_CITIES[DEFAULT_CITY])
    tz = 5
    y, m, dd = d.year, d.month, d.day
    if m <= 2:
        y -= 1
        m += 12
    A = y // 100
    jd = int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + dd + (2 - A + A // 4) - 1524.5
    jd -= lng / (15 * 24.0)
    D = jd + 0.5 - 2451545.0
    g = math.radians((357.529 + 0.98560028 * D) % 360)
    q = (280.459 + 0.98564736 * D) % 360
    L = math.radians((q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360)
    e = math.radians(23.439 - 0.00000036 * D)
    RA = (math.degrees(math.atan2(math.cos(e) * math.sin(L), math.cos(L))) / 15.0) % 24
    decl = math.asin(math.sin(e) * math.sin(L))
    eqt = q / 15.0 - RA
    while eqt > 12:
        eqt -= 24
    while eqt < -12:
        eqt += 24
    la = math.radians(lat)
    noon = 12 + tz - lng / 15.0 - eqt

    def hour_angle(sin_alt):
        x = (sin_alt - math.sin(decl) * math.sin(la)) / (math.cos(decl) * math.cos(la))
        return math.degrees(math.acos(max(-1.0, min(1.0, x)))) / 15.0

    alt_asr = math.atan(1.0 / (2 + math.tan(abs(la - decl))))
    vals = {
        "bomdod": noon - hour_angle(-math.sin(math.radians(16.0))),
        "quyosh": noon - hour_angle(-math.sin(math.radians(0.833))),
        "peshin": noon + 1 / 60.0,
        "asr": noon + hour_angle(math.sin(alt_asr)),
        "shom": noon + hour_angle(-math.sin(math.radians(0.833))) + 3 / 60.0,
        "xufton": noon + hour_angle(-math.sin(math.radians(15.0))),
    }
    base = datetime(d.year, d.month, d.day, tzinfo=TASHKENT_TZ)
    return {k: base + timedelta(hours=v) for k, v in vals.items()}


PRAYER_FILE = "prayer_cache.json"
PRAYER_CACHE = {}
PRAYER_SOURCE = {}
PRAYER_KEYS = ["bomdod", "quyosh", "peshin", "asr", "shom", "xufton"]
UZ_MONTHS = {"yanvar": 1, "fevral": 2, "mart": 3, "aprel": 4, "may": 5, "iyun": 6,
             "iyul": 7, "avgust": 8, "sentabr": 9, "oktabr": 10, "noyabr": 11, "dekabr": 12}
PRAYER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
}


def _norm(s):
    return re.sub(r"[^a-z]", "", (s or "").lower())


def _hhmm_to_dt(d, s):
    m = re.search(r"(\d{1,2}):(\d{2})", str(s))
    if not m:
        raise ValueError(f"vaqt formati xato: {s}")
    return datetime(d.year, d.month, d.day, int(m.group(1)), int(m.group(2)), tzinfo=TASHKENT_TZ)


def _times_from_strings(d, t):
    return {k: _hhmm_to_dt(d, t[k]) for k in PRAYER_KEYS}


def _valid_day(times, d, city=DEFAULT_CITY):
    """Vaqtlar tartibli va hisob-kitobdan 25 daqiqadan ortiq farq qilmasligini tekshiradi (xato ma'lumotni rad etadi)."""
    try:
        seq = [times[k] for k in PRAYER_KEYS]
    except KeyError:
        return False
    if any(seq[i] >= seq[i + 1] for i in range(len(seq) - 1)):
        return False
    ref = calc_prayer_local(d, city)
    return all(abs((times[k] - ref[k]).total_seconds()) <= 25 * 60 for k in PRAYER_KEYS)


async def _http_get(session, url, as_json=False):
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        if as_json:
            return await r.json(content_type=None)
        return await r.text()


def _parse_month_json(data, city=DEFAULT_CITY):
    """namoz-vaqti.uz JSON (Musulmonlar idorasi / Din ishlari qo'mitasi ma'lumotlari). Shahar nomi tekshiriladi."""
    try:
        reg = data["meta"]["region"]
        label = _norm(f"{reg.get('name', '')}{reg.get('slug', '')}")
        if label and _norm(city_name(city)) not in label:
            return {}
    except Exception:
        pass
    days = {}
    for row in (data.get("period_table") or []):
        try:
            dd, mm, yy = row["date"].split(".")
            d = date(int(yy), int(mm), int(dd))
            t = _times_from_strings(d, row["times"])
            if _valid_day(t, d, city):
                days[d] = t
        except Exception:
            continue
    try:
        y, m, dd = data["meta"]["date"].split("-")
        d = date(int(y), int(m), int(dd))
        t = _times_from_strings(d, data["today"]["times"])
        if _valid_day(t, d, city):
            days.setdefault(d, t)
    except Exception:
        pass
    return days


def _parse_month_html(text, city=DEFAULT_CITY):
    """Oylik jadval HTML sahifasi (zaxira usul): 'DD.MM.YYYY | 05:52 | 07:15 | ...' qatorlari."""
    tm = re.search(r"<title>(.*?)</title>", text, re.S | re.I)
    if tm and _norm(city_name(city)) not in _norm(tm.group(1)):
        return {}
    plain = re.sub(r"<[^>]+>", " ", text)
    days = {}
    for m in re.finditer(r"(\d{2})\.(\d{2})\.(\d{4})((?:\s*\|?\s*\d{1,2}:\d{2}){6})", plain):
        try:
            d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            hh = re.findall(r"\d{1,2}:\d{2}", m.group(4))
            t = _times_from_strings(d, dict(zip(PRAYER_KEYS, hh)))
            if _valid_day(t, d, city):
                days[d] = t
        except Exception:
            continue
    return days


async def _fetch_month(session, city, y, mth):
    ym = f"{y}-{mth:02d}"
    slugs = NAMOZ_CITIES[city][4]
    for slug in slugs:
        try:
            data = await _http_get(
                session, f"https://namoz-vaqti.uz/index.php?format=json&lang=en&period={ym}&region={slug}", True)
            days = _parse_month_json(data, city)
            if days:
                return days
        except Exception as e:
            print(f"namoz-vaqti.uz JSON xatosi ({slug}):", e)
    for slug in slugs:
        try:
            html = await _http_get(session, f"https://namoz-vaqti.uz/en/namoz-vaqtlari/{slug}/oylik/{ym}")
            days = _parse_month_html(html, city)
            if days:
                return days
        except Exception as e:
            print(f"namoz-vaqti.uz HTML xatosi ({slug}):", e)
    return {}


async def _fetch_praytime_today(session, city, today):
    """praytime.uz (Muftiyat taqvimi) - faqat bugun uchun zaxira manba."""
    try:
        rid = NAMOZ_CITIES[city][3]
        html = await _http_get(session, f"https://praytime.uz/?region_id={rid}&lng=uz")
        plain = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
        plain = re.sub(r"<[^>]+>", " ", plain)
        dm = re.search(r"(\d{1,2})-(" + "|".join(UZ_MONTHS) + ")", plain, re.I)
        if not dm or int(dm.group(1)) != today.day or UZ_MONTHS[dm.group(2).lower()] != today.month:
            print("praytime.uz: sahifa sanasi bugungi sanaga mos emas")
            return {}
        times = re.findall(r"(?<![\d:])(\d{2}:\d{2})(?![\d:])", plain[dm.end():])
        if len(times) < 7:
            return {}
        t = {"bomdod": times[0], "quyosh": times[1], "peshin": times[3],
             "asr": times[4], "shom": times[5], "xufton": times[6]}
        parsed = _times_from_strings(today, t)
        return {today: parsed} if _valid_day(parsed, today, city) else {}
    except Exception as e:
        print("praytime.uz xatosi:", e)
        return {}


def _save_prayer_cache():
    try:
        today = datetime.now(TASHKENT_TZ).date()
        out = {}
        for city, days in PRAYER_CACHE.items():
            out[city] = {d.isoformat(): {k: v[k].strftime("%H:%M") for k in PRAYER_KEYS}
                         for d, v in days.items() if d >= today - timedelta(days=3)}
        with open(PRAYER_FILE, "w", encoding="utf-8") as f:
            json.dump(out, f)
    except Exception as e:
        print("Namoz keshini saqlashda xato:", e)


def _load_prayer_cache():
    """Bot qayta ishga tushganda (internet vaqtincha yo'q bo'lsa ham) oxirgi rasmiy vaqtlar tiklanadi."""
    try:
        if not os.path.exists(PRAYER_FILE):
            return
        with open(PRAYER_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        for city, days in raw.items():
            if city not in NAMOZ_CITIES:
                continue
            for k, v in days.items():
                d = date.fromisoformat(k)
                t = _times_from_strings(d, v)
                if _valid_day(t, d, city):
                    PRAYER_CACHE.setdefault(city, {})[d] = t
                    PRAYER_SOURCE.setdefault(city, {}).setdefault(d, "kesh")
    except Exception as e:
        print("Namoz keshini o'qishda xato:", e)


def used_prayer_cities():
    """Foydalanuvchilar tanlagan shaharlar (+ Toshkent har doim)."""
    cities = {DEFAULT_CITY}
    try:
        for u in list(db.values()):
            if isinstance(u, dict) and (u.get("bio_type") in ("namoz", "taroveh") or u.get("prayer_notify") is True):
                cities.add(city_of(u))
    except Exception:
        pass
    return cities


def prayer_data_ok(cities=None):
    """Bugun va ertaga uchun rasmiy (yangi) ma'lumot bormi?"""
    today = datetime.now(TASHKENT_TZ).date()
    for c in (cities or used_prayer_cities()):
        src = PRAYER_SOURCE.get(c, {})
        if not all(src.get(d) in ("namoz-vaqti.uz", "praytime.uz") for d in (today, today + timedelta(days=1))):
            return False
    return True


async def refresh_prayer_cache(cities=None):
    """Rasmiy manbalardan vaqtlarni yangilaydi. Vaqtlar o'zgargan bo'lsa, eskisi ustiga yoziladi."""
    today = datetime.now(TASHKENT_TZ).date()
    months = sorted({(d.year, d.month) for d in (today - timedelta(days=1), today, today + timedelta(days=1))})
    changed = False
    async with aiohttp.ClientSession(headers=PRAYER_HEADERS) as session:
        for city in (cities or used_prayer_cities()):
            cache = PRAYER_CACHE.setdefault(city, {})
            srcs = PRAYER_SOURCE.setdefault(city, {})
            for (y, mth) in months:
                days = await _fetch_month(session, city, y, mth)
                for d, t in days.items():
                    if cache.get(d) != t:
                        changed = True
                    cache[d] = t
                    srcs[d] = "namoz-vaqti.uz"
            if srcs.get(today) != "namoz-vaqti.uz":
                for d, t in (await _fetch_praytime_today(session, city, today)).items():
                    if cache.get(d) != t:
                        changed = True
                    cache[d] = t
                    srcs[d] = "praytime.uz"
            for d in list(cache):
                if d < today - timedelta(days=3):
                    cache.pop(d, None)
                    srcs.pop(d, None)
            print(f"Namoz vaqtlari ({city_name(city)}): manba = {srcs.get(today, 'hisob')}")
    if changed:
        _save_prayer_cache()


PN_KEYS = ("bomdod", "peshin", "asr", "shom", "xufton")
_pn_done = set()


def _pn_text(key, hhmm, city):
    return (f"🕌 <b>{PRAYER_NAMES[key]} namozi vaqti kirdi!</b>\n⏰ {hhmm} · 📍 {esc(city_name(city))}\n\n"
            "🎁 Namoz o'qib, joynamozda rasm yuborsangiz — haftalik <b>Premium</b> sovg'a!")


def _pn_kb(on=True, key=None, day=None):
    rows = []
    if key and day:
        rows.append([InlineKeyboardButton(text="🕌 Namoz o'qishni boshladim 🎁", callback_data=f"pq:{key}:{day}")])
    rows.append([InlineKeyboardButton(
        text="🔕 Namoz eslatmasini o'chirish" if on else "🔔 Namoz eslatmasini yoqish",
        callback_data="pn_off" if on else "pn_on")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _pn_send_user(uid, key, hhmm, city):
    day = datetime.now(TASHKENT_TZ).strftime("%Y%m%d")
    try:
        await bot.send_message(uid, _pn_text(key, hhmm, city), parse_mode="HTML", reply_markup=_pn_kb(True, key, day))
    except TelegramForbiddenError:
        get_user_data(uid)["prayer_notify"] = False   # bot bloklangan
    except Exception as e:
        fs = flood_seconds(e)
        if fs:
            await asyncio.sleep(min(fs, 30))


async def _pn_send_group(uids, key, hhmm, city):
    sem = asyncio.Semaphore(15)

    async def one(uid):
        async with sem:
            await _pn_send_user(uid, key, hhmm, city)
    await asyncio.gather(*(one(u) for u in uids), return_exceptions=True)
    try:
        save_db(db)
    except Exception:
        pass


async def prayer_notify_loop():
    """Har bir namoz vaqti kirganda (bomdod, peshin, asr, shom, xufton) rozilik bergan foydalanuvchiga 1 tadan xabar yuboradi."""
    await asyncio.sleep(25)
    while True:
        try:
            now = datetime.now(TASHKENT_TZ)
            now_m = _minute_floor(now)
            by_city = {}
            for k, u in list(db.items()):
                if not isinstance(u, dict) or u.get("banned") or u.get("prayer_notify") is not True:
                    continue
                if not str(k).isdigit():
                    continue
                by_city.setdefault(city_of(u), []).append(int(k))
            for city, uids in by_city.items():
                t = get_prayer_times(now_m.date(), city)
                for key in PN_KEYS:
                    start = t[key]
                    diff = (now_m - start).total_seconds()
                    pk = f"{now_m.date()}:{city}:{key}"
                    if 0 <= diff <= 120 and pk not in _pn_done:
                        _pn_done.add(pk)
                        asyncio.create_task(_pn_send_group(uids, key, start.strftime("%H:%M"), city))
            if len(_pn_done) > 400:
                _pn_done.clear()
        except Exception as e:
            print("Namoz bildirishnomasi xatosi:", repr(e)[:200])
        await asyncio.sleep(15)


PN_ASK_KB = InlineKeyboardMarkup(inline_keyboard=[[
    InlineKeyboardButton(text="✅ Roziman", callback_data="pn_agree"),
    InlineKeyboardButton(text="❌ Kerak emas", callback_data="pn_deny")]])


async def pn_ask_consent(message: types.Message):
    """Bir marta so'raydi: namoz vaqtlari haqida ogohlantirish."""
    await message.answer(
        "🕌 <b>Namoz vaqtlari eslatmasi</b>\n━━━━━━━━━━━━━━━\n"
        "Har bir namoz vaqti kirganda sizga <b>bitta qisqa xabar</b> yuboramiz.\n\n"
        "Rozilik bildirasizmi? 👇", reply_markup=PN_ASK_KB, parse_mode="HTML")


@dp.callback_query(F.data.in_({"pn_agree", "pn_deny"}))
async def pn_consent_cb(call: types.CallbackQuery):
    u = get_user_data(call.from_user.id)
    u["prayer_notify"] = call.data == "pn_agree"
    u["prayer_asked"] = True
    save_db(db)
    await call.answer()
    txt = ("✅ Rahmat! Endi namoz vaqtlari kirganda sizga xabar yuboramiz.\n"
           "Xohlasangiz, istalgan xabar tagidan o'chirib qo'yishingiz mumkin 🔕"
           if u["prayer_notify"] else "👌 Xo'p, namoz eslatmalari yuborilmaydi.")
    try:
        await call.message.edit_text(txt)
    except Exception:
        pass


@dp.callback_query(F.data.in_({"pn_off", "pn_on"}))
async def pn_toggle_cb(call: types.CallbackQuery):
    u = get_user_data(call.from_user.id)
    on = call.data == "pn_on"
    u["prayer_notify"] = on
    u["prayer_asked"] = True
    save_db(db)
    await call.answer("🔔 Namoz eslatmasi yoqildi" if on else "🔕 Namoz eslatmasi o'chirildi", show_alert=False)
    try:
        key = day = None
        for row in (call.message.reply_markup.inline_keyboard if call.message.reply_markup else []):
            for b in row:
                if (b.callback_data or "").startswith("pq:"):
                    _, key, day = b.callback_data.split(":")
        await call.message.edit_reply_markup(reply_markup=_pn_kb(on, key, day))
    except Exception:
        pass


# ======================= NAMOZ O'QIGANLARGA PREMIUM =======================
PRAYER_REWARD_PLAN = "Premium"
PRAYER_REWARD_DAYS = 7          # mukofot muddati
PRAYER_STREAK_DAYS = 7          # ketma-ket nechta kun namoz o'qilsa mukofot beriladi
PRAYER_MIN_PER_DAY = 1          # kun hisoblanishi uchun rasm bilan tasdiqlangan kamida nechta namoz
PRAYER_PHOTO_WAIT = 40 * 60     # "boshladim" bosilgach rasm yuborish uchun soniya
PRAYER_HASH_FILE = "prayer_photos.json"
PRAYER_HASH_DIST = 12           # 256 bitli dHash: shundan kam farq = bir xil rasm
_pray_hashes = []               # [(hex, uid)] — boshqa odamning/oldingi rasmini qayta yuborishni ushlaydi
_pray_lock = threading.Lock()


class PrayerPhotoState(StatesGroup):
    waiting = State()


def _pray_load_hashes():
    try:
        with open(PRAYER_HASH_FILE, "r", encoding="utf-8") as f:
            _pray_hashes[:] = [tuple(x) for x in json.load(f)][-5000:]
    except Exception:
        pass


def _pray_save_hashes():
    try:
        with _pray_lock, open(PRAYER_HASH_FILE, "w", encoding="utf-8") as f:
            json.dump(_pray_hashes[-5000:], f)
    except Exception as e:
        print("Namoz rasm hashini saqlashda xato:", e)


_pray_load_hashes()


def _dhash_hex(data):
    """256 bitli dHash (Pillow bor bo'lsa). Yo'q bo'lsa None."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("L").resize((17, 16))
        px = list(im.getdata())
        bits = 0
        for y in range(16):
            for x in range(16):
                bits = (bits << 1) | (1 if px[y * 17 + x] > px[y * 17 + x + 1] else 0)
        return f"{bits:064x}"
    except Exception:
        return None


def _is_dup_hash(h):
    hv = int(h, 16)
    for old, _uid in _pray_hashes:
        if bin(hv ^ int(old, 16)).count("1") <= PRAYER_HASH_DIST:
            return True
    return False


def _pq_window(key, d, city):
    """Namoz vaqti oralig'i: (boshlanishi, tugashi)."""
    t = get_prayer_times(d, city)
    start = t[key]
    if key == "bomdod":
        end = t["quyosh"]
    elif key == "xufton":
        end = start + timedelta(hours=7)
    else:
        end = t[PN_KEYS[PN_KEYS.index(key) + 1]]
    return start, end


def _pray_register(u, key, day_iso):
    """Tasdiqlangan namozni yozadi. (bugungi soni, mukofot berilsinmi, ketma-ketlik) qaytaradi."""
    log = u.setdefault("pray_log", {})
    lst = log.setdefault(day_iso, [])
    if key not in lst:
        lst.append(key)
    for dk in sorted(log)[:-45]:
        log.pop(dk, None)
    rewarded = False
    last = u.get("pray_last_day")
    if len(lst) >= PRAYER_MIN_PER_DAY and last != day_iso and (not last or day_iso > last):
        prev = (date.fromisoformat(day_iso) - timedelta(days=1)).isoformat()
        u["pray_streak"] = (u.get("pray_streak", 0) + 1) if last == prev else 1
        u["pray_last_day"] = day_iso
        rewarded = u["pray_streak"] % PRAYER_STREAK_DAYS == 0
    return len(lst), rewarded, u.get("pray_streak", 0)


def _pray_streak_now(u):
    """Bugun yoki kecha davom etayotgan bo'lsa ketma-ketlikni, uzilgan bo'lsa 0 qaytaradi."""
    last = u.get("pray_last_day")
    if not last:
        return 0
    today = datetime.now(TASHKENT_TZ).date()
    try:
        gap = (today - date.fromisoformat(last)).days
    except Exception:
        return 0
    return u.get("pray_streak", 0) if gap <= 1 else 0


def _pray_grant(u):
    """Premium'ni PRAYER_REWARD_DAYS kunga beradi (yaxshiroq tarif bo'lsa — uni uzaytiradi, hech qachon pasaytirmaydi)."""
    now = apk_now()
    fmt = "%Y-%m-%d %H:%M:%S"
    cur = get_active_paid_plan(u)
    if cur and PLAN_RANK.get(cur[0], 0) >= PLAN_RANK[PRAYER_REWARD_PLAN]:
        u["plan_expire"] = (cur[2] + timedelta(days=PRAYER_REWARD_DAYS)).strftime(fmt)
        return f"{PLAN_TITLES.get(cur[0], cur[0])} tarifingiz <b>+{PRAYER_REWARD_DAYS} kunga</b> uzaytirildi"
    exp = now + timedelta(days=PRAYER_REWARD_DAYS)
    if cur and cur[2] > exp:
        exp = cur[2]
    u["plan"], u["plan_start"], u["plan_expire"] = PRAYER_REWARD_PLAN, now.strftime(fmt), exp.strftime(fmt)
    return f"{PLAN_TITLES[PRAYER_REWARD_PLAN]} tarifi <b>{PRAYER_REWARD_DAYS} kunga BEPUL</b> berildi"


def _pq_cancel_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Bekor qilish", callback_data="pq_cancel")]])


@dp.callback_query(F.data.startswith("pq:"))
async def pq_start_cb(call: types.CallbackQuery, state: FSMContext):
    try:
        _, key, ds = call.data.split(":")
        d = datetime.strptime(ds, "%Y%m%d").date()
        if key not in PN_KEYS:
            raise ValueError
    except Exception:
        await call.answer("⚠️ Tugma eskirgan.", show_alert=True)
        return
    u = get_user_data(call.from_user.id)
    now = datetime.now(TASHKENT_TZ)
    try:
        start, end = _pq_window(key, d, city_of(u))
    except Exception:
        await call.answer("⚠️ Namoz vaqtini aniqlab bo'lmadi. Birozdan so'ng urinib ko'ring.", show_alert=True)
        return
    if not (start <= now <= end + timedelta(minutes=10)):
        await call.answer("⌛ Bu namozning vaqti o'tib ketgan. Keyingi namoz vaqtida tugma yana chiqadi.", show_alert=True)
        return
    if key in (u.get("pray_log") or {}).get(d.isoformat(), []):
        await call.answer("✅ Bu namoz allaqachon tasdiqlangan. Alloh qabul qilsin!", show_alert=True)
        return
    await state.set_state(PrayerPhotoState.waiting)
    await state.update_data(pq_key=key, pq_date=d.isoformat(), pq_t=time.time())
    await call.answer()
    nm = PRAYER_NAMES[key]
    await call.message.answer(
        f"🤲 <b>{nm} namozi — Alloh qabul qilsin!</b>\n\n"
        "Bilib qo'ying: siz namozni <b>meni emas, Allohni rozi qilish uchun</b> o'qiyapsiz. "
        "Men faqat eslatib turuvchi yordamchiman — rasm ham sizni tekshirish uchun emas, o'zingiz bilan halol bo'lishingiz uchun.\n\n"
        "📸 Agar aldamayotgan bo'lsangiz — namozdan so'ng <b>joynamoz ustida</b> turib (yoki joynamozni) rasmga olib, shu yerga yuboring.\n\n"
        f"🎁 <b>Mukofot:</b> {PRAYER_STREAK_DAYS} kun ketma-ket namoz o'qib, rasm bilan tasdiqlasangiz — sizga "
        f"<b>{PRAYER_REWARD_DAYS} kunlik ⭐️ Premium</b> beriladi. Namozni to'xtatmasangiz, Premium sizga <b>bepul</b> bo'lib qolaveradi.\n\n"
        f"⏳ Rasmni {PRAYER_PHOTO_WAIT // 60} daqiqa ichida yuboring.",
        reply_markup=_pq_cancel_kb(), parse_mode="HTML")


@dp.callback_query(F.data == "pq_cancel")
async def pq_cancel_cb(call: types.CallbackQuery, state: FSMContext):
    if await state.get_state() == PrayerPhotoState.waiting.state:
        await state.clear()
    await call.answer("Bekor qilindi")
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


@dp.message(PrayerPhotoState.waiting, F.photo)
async def pq_photo(message: types.Message, state: FSMContext):
    data = await state.get_data()
    key, day_iso = data.get("pq_key"), data.get("pq_date")
    if not key or not day_iso or time.time() - data.get("pq_t", 0) > PRAYER_PHOTO_WAIT:
        await state.clear()
        await message.answer("⌛ Vaqt tugadi. Keyingi namozda «🕌 Namoz o'qishni boshladim» tugmasini qayta bosing.")
        return
    if message.forward_origin:
        await message.answer("⚠️ Boshqadan yo'naltirilgan rasm qabul qilinmaydi. Joynamoz ustida o'zingiz olgan rasmni yuboring 📸")
        return
    uid = message.from_user.id
    u = get_user_data(uid)
    if key in (u.get("pray_log") or {}).get(day_iso, []):
        await state.clear()
        await message.answer("✅ Bu namoz allaqachon tasdiqlangan.")
        return
    h = None
    try:
        buf = io.BytesIO()
        await bot.download(message.photo[-1], destination=buf)
        h = await asyncio.to_thread(_dhash_hex, buf.getvalue())
    except Exception as e:
        print("Namoz rasmini yuklashda xato:", repr(e)[:150])
    if h and _is_dup_hash(h):
        await message.answer("⚠️ Bu rasm avval yuborilgan. Iltimos, <b>hozir</b> joynamoz ustida yangi rasm oling 📸", parse_mode="HTML")
        return
    if h:
        _pray_hashes.append((h, uid))
        _pray_save_hashes()
    await state.clear()
    n_today, rewarded, streak = _pray_register(u, key, day_iso)
    gift = _pray_grant(u) if rewarded else None
    save_db(db)
    nm = PRAYER_NAMES[key]
    if gift:
        await message.answer(
            f"🎉 <b>Alloh namozlaringizni qabul qilsin!</b>\n━━━━━━━━━━━━━━━\n"
            f"🕌 {nm} tasdiqlandi.\n🔥 {streak} kun ketma-ket namoz o'qidingiz!\n\n"
            f"🎁 {gift}.\n\nNamozni to'xtatmasangiz, har {PRAYER_STREAK_DAYS} kunda Premium bepul yangilanib turadi 🤲",
            parse_mode="HTML")
    else:
        cur = _pray_streak_now(u)
        left = PRAYER_STREAK_DAYS - (cur % PRAYER_STREAK_DAYS if cur % PRAYER_STREAK_DAYS else 0)
        await message.answer(
            f"✅ <b>{nm}</b> tasdiqlandi. Alloh qabul qilsin! 🤲\n"
            f"📅 Bugun: {n_today} ta namoz · 🔥 Ketma-ketlik: {cur} kun\n"
            f"🎁 Premium'gacha yana {left} kun.", parse_mode="HTML")


@dp.message(F.text.in_({"/namozlarim", "/namoz_mukofot"}))
async def pq_stats(message: types.Message):
    u = get_user_data(message.from_user.id)
    today = datetime.now(TASHKENT_TZ).date().isoformat()
    done = (u.get("pray_log") or {}).get(today, [])
    cur = _pray_streak_now(u)
    names = ", ".join(PRAYER_NAMES[k] for k in done) or "hali yo'q"
    await message.answer(
        "🕌 <b>Namoz mukofoti</b>\n━━━━━━━━━━━━━━━\n"
        f"📅 Bugun tasdiqlangan: {names}\n🔥 Ketma-ketlik: {cur} kun\n"
        f"🎁 {PRAYER_STREAK_DAYS} kun ketma-ket namoz o'qib rasm yuborsangiz — {PRAYER_REWARD_DAYS} kunlik Premium bepul.\n"
        "Namoz vaqti kirganda eslatma ostidagi «🕌 Namoz o'qishni boshladim» tugmasini bosing.", parse_mode="HTML")


async def prayer_refresh_loop():
    _load_prayer_cache()
    while True:
        try:
            await refresh_prayer_cache()
        except Exception as e:
            print("Namoz yangilash sikli xatosi:", e)
        await asyncio.sleep(600 if not prayer_data_ok() else 7200)


def get_prayer_times(d, city=DEFAULT_CITY):
    """Rasmiy vaqt bo'lsa — o'sha. Bo'lmasa: eng yaqin rasmiy kunning farqi (siljishi) bilan to'g'rilangan hisob."""
    cache = PRAYER_CACHE.get(city) or {}
    if d in cache:
        return cache[d]
    local = calc_prayer_local(d, city)
    if cache:
        ref_d = min(cache, key=lambda x: abs((x - d).days))
        if abs((ref_d - d).days) <= 45:
            ref_local = calc_prayer_local(ref_d, city)
            off = {k: cache[ref_d][k] - ref_local[k] for k in PRAYER_KEYS}
            return {k: local[k] + off[k] for k in PRAYER_KEYS}
    return local


def prayer_line(now_dt, city=DEFAULT_CITY):
    """Hozirgi namoz: qachon kirdi/qachon chiqadi va necha soat-daqiqa qolgani. Chiqqach keyingisigacha."""
    now_m = _minute_floor(now_dt)
    today = now_m.date()
    windows = []
    for off in (-1, 0, 1):
        d = today + timedelta(days=off)
        t = get_prayer_times(d, city)
        nxt = get_prayer_times(d + timedelta(days=1), city)
        windows += [
            ("bomdod", t["bomdod"], t["quyosh"]),
            ("peshin", t["peshin"], t["asr"]),
            ("asr", t["asr"], t["shom"]),
            ("shom", t["shom"], t["xufton"]),
            ("xufton", t["xufton"], nxt["bomdod"]),
        ]
    windows.sort(key=lambda w: w[1])
    for name, start, end in windows:
        if start <= now_m < end:
            left = fmt_dur((end - now_m).total_seconds())
            return (f"🕌 {PRAYER_NAMES[name]} {start.strftime('%H:%M')}-{end.strftime('%H:%M')} "
                    f"| chiqishiga {left} qoldi")
    for name, start, end in windows:
        if start > now_m:
            left = fmt_dur((start - now_m).total_seconds())
            return f"🕌 {PRAYER_NAMES[name]} {start.strftime('%H:%M')} da kiradi | {left} qoldi"
    return "🕌 Namoz vaqti"


TAROVEH_OFFSET_MIN = 0   # taroveh xufton jamoatidan keyin boshlanadi; kerak bo'lsa masalan 20 qiling


def taroveh_line(now_dt, city=DEFAULT_CITY):
    """🌙 Taroveh: xufton (+offset) dan bomdodgacha. Kirmagan bo'lsa — qachon kirishi va qancha qolgani."""
    now_m = _minute_floor(now_dt)
    today = now_m.date()
    wins = []
    for off in (-1, 0, 1):
        d = today + timedelta(days=off)
        t = get_prayer_times(d, city)
        nxt = get_prayer_times(d + timedelta(days=1), city)
        wins.append((t["xufton"] + timedelta(minutes=TAROVEH_OFFSET_MIN), nxt["bomdod"]))
    wins.sort()
    for start, end in wins:
        if start <= now_m < end:
            return f"🌙 Taroveh {start.strftime('%H:%M')} dan | tugashiga {fmt_dur((end - now_m).total_seconds())} qoldi"
    for start, end in wins:
        if start > now_m:
            return f"🌙 Taroveh {start.strftime('%H:%M')} da | {fmt_dur((start - now_m).total_seconds())} qoldi"
    return "🌙 Taroveh namozi"


def build_bio_extra(u_data, now_dt, now_str):
    """Bio uchun qo'shimcha matn (bio tipiga qarab). Ikkala soat usuli (telefon va Business) shundan foydalanadi."""
    extra = []
    if not (u_data.get("bio_clock", False) and u_data.get("plan") in BIO_PLANS):
        return extra
    b_type = u_data.get("bio_type", "oddiy")
    if b_type == "oddiy":
        extra.append(f"🕒 {now_str}")
    elif b_type == "salomlashish":
        hour = now_dt.hour
        if 5 <= hour < 12:
            extra.append("Good morning ☀️")
        elif 12 <= hour < 17:
            extra.append("Good afternoon 🌤")
        elif 17 <= hour < 22:
            extra.append("Good evening 🌙")
        else:
            extra.append("Good night 🌠")
    elif b_type == "tugilgan_kun":
        try:
            b_month, b_day = map(int, u_data.get("birthday_date", "12-25").split("-"))
            extra.append(countdown_line("🎂", "Tug'ilgan kunga", b_month, b_day, now_dt, "🎂 Bugun tug'ilgan kun! 🎉"))
        except Exception:
            extra.append("🎂 Tug'ilgan kun")
    elif b_type == "yangi_yil":
        extra.append(countdown_line("🎄", "Yangi yilga", 1, 1, now_dt, "🎄 Yangi yil muborak! 🎉", show_wday=False))
    elif b_type == "vatan_himoyachilari":
        extra.append(countdown_line("🎖", "14-yanvarga", 1, 14, now_dt, "🎖 Bugun Vatan himoyachilari kuni!"))
    elif b_type == "sakkiz_mart":
        extra.append(countdown_line("🌷", "8-martga", 3, 8, now_dt, "🌷 Bugun 8-mart bayrami!"))
    elif b_type == "namoz":
        extra.append(prayer_line(now_dt, city_of(u_data)))
    elif b_type == "taroveh":
        extra.append(taroveh_line(now_dt, city_of(u_data)))
    elif b_type == "qurbon_hayiti":
        qh_dt, namoz_time = get_hijri_qurbon_hayiti(now_dt.year)
        if qh_dt.date() < now_dt.date():
            qh_dt, namoz_time = get_hijri_qurbon_hayiti(now_dt.year + 1)
        if qh_dt.date() == now_dt.date():
            extra.append(f"🕌 Bugun Qurbon hayiti! Namoz: {namoz_time}")
        else:
            left = fmt_dur((qh_dt - _minute_floor(now_dt)).total_seconds())
            extra.append(f"🕌 Qurbon hayitiga {left} qoldi ({DAYS_OF_WEEK_UZ[qh_dt.weekday()]})")
    return extra


def build_final_bio(clean_bio, extra_bio, is_free):
    """Free tarifda reklama yozuvi doim qoladi. Boshqalarda soat matni DOIM sig'adi:
    kerak bo'lsa foydalanuvchining o'z bio matni qisqartiriladi (soat kesilib qolmaydi)."""
    if is_free:
        room = max(BIO_MAX - len(FREE_BIO_TAG) - 1, 0)
        base = clean_bio[:room].rstrip()
        return f"{base} {FREE_BIO_TAG}".strip()
    if not extra_bio:
        return clean_bio[:BIO_MAX]
    extra = " | ".join(extra_bio)[:BIO_MAX]
    room = BIO_MAX - len(extra) - 3
    if room <= 0 or not clean_bio:
        return extra
    return f"{clean_bio[:room].rstrip()} | {extra}"[:BIO_MAX]


class ClockSetup(StatesGroup):
    waiting_for_phone = State()
    waiting_for_code = State()
    waiting_for_password = State()
    waiting_for_birthday = State()


class PaymentState(StatesGroup):
    waiting_for_amount = State()
    waiting_for_receipt = State()


class PromoState(StatesGroup):
    waiting_for_promo = State()


class NickGenState(StatesGroup):
    waiting_for_name = State()
    waiting_for_choice = State()


class PubgState(StatesGroup):
    waiting_for_pubg_id = State()
    waiting_for_new_pubg_id = State()


class AdminBroadcast(StatesGroup):
    composing = State()


_WA_URL = webapp_url()

main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="Soat Sozlamalari ⚙️"),
            KeyboardButton(text="Mening Hisobim 👤"),
        ],
        [
            KeyboardButton(text="PUBG UC 🎮"),
        ],
        [
            KeyboardButton(text="Hisobni To'ldirish 💰"),
            KeyboardButton(text="Tariflar 🛍"),
        ],
        [
            KeyboardButton(text="Referral 💸"),
            KeyboardButton(text="Promokod 🎟"),
        ],
        [
            KeyboardButton(text="Savollar (FAQ) ❓"),
            KeyboardButton(text="Nik yaratish 🤩"),
        ],
        [
            KeyboardButton(text="Avto javob 🤖"),
            KeyboardButton(text="Chat nazorati 💬"),
        ],
        [
            KeyboardButton(text="Yuklash 📥"),
            KeyboardButton(text="Musiqa topish 🎵"),
        ],
        [
            KeyboardButton(text="Matn → Ovoz 🔊"),
            KeyboardButton(text="Ovoz → Matn 🎙"),
        ],
        [
            KeyboardButton(text="Brifing ☀️"),
            KeyboardButton(text="APK qo'riqchi 🛡"),
        ],
        [
            KeyboardButton(text="Rasm → Matn 📷"),
        ],
        [KeyboardButton(text="Tarjimon 🌐"), KeyboardButton(text="Referat/Esse ✍️")],
        [KeyboardButton(text="QR kod 🔳"), KeyboardButton(text="Tekshirish 🔍")],
        [KeyboardButton(text="Omad g'ildiragi 🎡")],
        [
            KeyboardButton(text="Qiziqarli bo'lim 🎁"),
        ],
    ],
    resize_keyboard=True,
)

# Mini App yoqilgan bo'lsa, «qiziqarli bo'lim» tugmalari ilova ichida; bot ichidagi xizmatlardan keyin asosiy menyuga qaytiladi.
fun_menu = main_menu if _WA_URL else ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Shaxmat ♟"), KeyboardButton(text="Shashka ⚪")],
        [KeyboardButton(text="Omad g'ildiragi 🎡"), KeyboardButton(text="QR kod 🔳")],
        [KeyboardButton(text="Tarjimon 🌐"), KeyboardButton(text="Referat/Esse ✍️")],
        [KeyboardButton(text="Qog'ozga yozish 📝"), KeyboardButton(text="Tekshirish 🔍")],
        [KeyboardButton(text="Eslatma ⏰")],
        [KeyboardButton(text="⬅️ Asosiy menyu")],
    ],
    resize_keyboard=True,
)

cancel_keyboard = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="⬅️ Bekor qilish")]], resize_keyboard=True
)

phone_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📞 Telefon raqamni jo'natish", request_contact=True)],
        [KeyboardButton(text="⬅️ Bekor qilish")],
    ],
    resize_keyboard=True,
)


def online_status_text(u_data):
    """Online rejim holati. Premium bo'lmasa, eskirib qolgan 'yoniq' belgisi avtomatik o'chiriladi."""
    if u_data.get("online_mode", False) and u_data.get("plan") not in PREMIUM_PLANS:
        u_data["online_mode"] = False
        save_db(db)
    return "Yoniq 🟢" if u_data.get("online_mode", False) else "O'chiq 🔴"


async def keep_online_loop(user_id, client):
    """Online rejim yoqilgan bo'lsa, profilni doimo 'online' holatda ushlab turadi (har 10 soniyada).
    Ulanish uzilsa avtomatik qayta ulanadi, FloodWait bo'lsa kutadi, sessiya o'lsa to'xtaydi."""
    from telethon.errors import FloodWaitError
    fails = 0
    while user_id in active_clocks:
        delay = 10
        try:
            u = get_user_data(user_id)
            if u.get("plan") in PREMIUM_PLANS and u.get("online_mode", False):
                if not client.is_connected():
                    await client.connect()
                await client(functions.account.UpdateStatusRequest(offline=False))
                fails = 0
        except FloodWaitError as fw:
            delay = min(int(getattr(fw, "seconds", 30)) + 1, 120)
            print(f"Online holat FloodWait ({user_id}): {delay}s")
        except (AuthKeyDuplicatedError, UserDeactivatedError) as e:
            print(f"Online holat: sessiya yaroqsiz ({user_id}):", e)
            return
        except asyncio.CancelledError:
            raise
        except Exception as e:
            fails += 1
            print(f"Online holat xatosi ({user_id}) [{fails}]:", e)
            if fails >= 3:
                try:
                    await client.disconnect()
                except Exception:
                    pass
                try:
                    await client.connect()
                except Exception:
                    pass
                fails = 0
        await asyncio.sleep(delay)


online_tasks = {}


def ensure_online_task(user_id):
    """Telefon (Telethon) sessiyasi bor bo'lsa, online-ushlagich ishlab turganiga ishonch hosil qiladi."""
    client = active_clocks.get(user_id)
    if client is None:
        return False
    t = online_tasks.get(user_id)
    if t is None or t.done():
        online_tasks[user_id] = asyncio.create_task(keep_online_loop(user_id, client))
    return True


ULTRA_STEP_DEFAULT = 5          # Ultra: har 5 soniyada yangilanadi (22:11:00 → 22:11:05 → 22:11:10 ...)
ultra_step = {}
ultra_step_ts = {}
_ULTRA_SLOW = {5: 10, 10: 15, 15: 30, 30: 60}


def ultra_cur_step(user_id):
    """Hozirgi qadam. Telegram 'flood' bergan bo'lsa qadam vaqtincha kattalashadi, 3 daqiqa xatosiz o'tsa — yana bittaga tezlashadi."""
    cur = ultra_step.get(user_id, ULTRA_STEP_DEFAULT)
    if cur > ULTRA_STEP_DEFAULT and time.time() - ultra_step_ts.get(user_id, 0) > 180:
        cur = {v: k for k, v in _ULTRA_SLOW.items()}.get(cur, ULTRA_STEP_DEFAULT)
        ultra_step[user_id] = cur
        ultra_step_ts[user_id] = time.time()
    return cur


def is_ultra(u_data):
    return u_data.get("plan") == "Ultra"


def clock_time_text(user_id, u_data, now_dt):
    """Oddiy tariflarda HH:MM, Ultra'da HH:MM:SS (soniya qadam bo'yicha yaxlitlanadi, masalan 12:25:50)."""
    if is_ultra(u_data):
        step = ultra_cur_step(user_id)
        return now_dt.strftime("%H:%M:") + f"{(now_dt.second // step) * step:02d}"
    return now_dt.strftime("%H:%M")


def clock_sleep_seconds(user_id, u_data):
    now = datetime.now(TASHKENT_TZ)
    if is_ultra(u_data) and u_data.get("nick_clock", True):
        step = ultra_cur_step(user_id)
        return max(step - ((now.second + now.microsecond / 1e6) % step), 0.2)
    sleep_time = 60 - now.second
    return sleep_time if sleep_time > 0 else 60


def flood_seconds(err):
    """Telegram 'flood wait' xatosidan kutish soniyasini ajratib oladi (yo'q bo'lsa None)."""
    for attr in ("retry_after", "seconds"):
        v = getattr(err, attr, None)
        if isinstance(v, (int, float)) and v > 0:
            return int(v)
    m = re.search(r"(?:retry after|wait of|flood_wait_)\D{0,3}(\d+)", str(err).lower())
    return int(m.group(1)) if m else None


def ultra_slow_down(user_id, secs):
    """Flood bo'lsa qadamni kattalashtiradi (10 → 15 → 30 → 60 soniya) va kutish vaqtini qaytaradi."""
    cur = ultra_step.get(user_id, ULTRA_STEP_DEFAULT)
    ultra_step[user_id] = _ULTRA_SLOW.get(cur, 60)
    ultra_step_ts[user_id] = time.time()
    return min(secs, 600)


def compute_clock_name_and_bio(user_id, u_data, base_bio_text):
    """Joriy vaqt asosida yangi last_name va bio matnini hisoblaydi.
    base_bio_text — foydalanuvchining soat qo'shilmagan "toza" bio matni."""
    now_dt = datetime.now(TASHKENT_TZ)
    now_raw = now_dt.strftime("%H:%M")
    font_style = effective_font(u_data)
    now = apply_font(now_raw, font_style)

    new_last_name = apply_font(clock_time_text(user_id, u_data, now_dt), font_style) if u_data.get("nick_clock", True) else ""

    about_text = base_bio_text or ""
    if "|" in about_text:
        clean_bio = about_text.split("|")[0].strip()
    else:
        clean_bio = about_text
    clean_bio = re.sub(r"(🕒|⏳|🎂|🎄|✨|🕌|🌙|Soat @tmclock_bot|Good|Tug'ilgan|Yangi|Vatan|Qurbon|8-mart).*$", "", clean_bio).strip()

    extra_bio = build_bio_extra(u_data, now_dt, now)
    final_bio = build_final_bio(clean_bio, extra_bio, u_data.get("plan") == "Free")
    return new_last_name, final_bio


async def apply_business_clock_now(user_id):
    """Soat/bio'ni kutmasdan darhol yangilaydi ('Avtomatik o'rnatish' va qayta tekshirish uchun)."""
    try:
        u_data = get_user_data(user_id)
        conn_id = u_data.get("biz_connection_id")
        if not conn_id:
            return
        new_last_name, final_bio = compute_clock_name_and_bio(user_id, u_data, u_data.get("biz_base_bio", ""))
        if u_data.get("biz_can_name", False):
            await bot.set_business_account_name(
                business_connection_id=conn_id,
                first_name=await current_first_name(user_id, u_data),
                last_name=new_last_name,
            )
        if biz_should_set_bio(u_data):
            await bot.set_business_account_bio(business_connection_id=conn_id, bio=final_bio)
    except Exception as e:
        print(f"Darhol soat yangilash xatosi ({user_id}):", e)


async def start_business_clock(user_id):
    """Telegram Business ulanishi orqali (kodsiz) ism/bio'ni har daqiqada yangilab turadi."""
    while user_id in active_biz_clocks:
        try:
            u_data = get_user_data(user_id)
            conn_id = u_data.get("biz_connection_id")
            if not conn_id:
                break

            if u_data.get("plan") != "Free" and u_data.get("plan_expire") != "Mavjud emas":
                try:
                    exp_dt = datetime.strptime(u_data.get("plan_expire"), "%Y-%m-%d %H:%M:%S")
                    exp_dt = exp_dt.replace(tzinfo=TASHKENT_TZ)
                    if datetime.now(TASHKENT_TZ) > exp_dt:
                        u_data["plan"] = "Free"
                        u_data["plan_expire"] = "Mavjud emas"
                        save_db(db)
                except Exception:
                    pass

            if (is_ultra(u_data) and u_data.get("nick_clock", True) and u_data.get("biz_can_name", False)
                    and datetime.now(TASHKENT_TZ).second >= ultra_cur_step(user_id)):
                try:
                    _nd = datetime.now(TASHKENT_TZ)
                    await bot.set_business_account_name(
                        business_connection_id=conn_id,
                        first_name=await current_first_name(user_id, u_data),
                        last_name=apply_font(clock_time_text(user_id, u_data, _nd), effective_font(u_data)),
                    )
                except Exception as e:
                    fs = flood_seconds(e)
                    if fs:
                        await asyncio.sleep(ultra_slow_down(user_id, fs))
                    else:
                        raise
                await asyncio.sleep(clock_sleep_seconds(user_id, u_data))
                continue

            new_last_name, final_bio = compute_clock_name_and_bio(user_id, u_data, u_data.get("biz_base_bio", ""))

            if u_data.get("biz_can_name", False):
                try:
                    await bot.set_business_account_name(
                        business_connection_id=conn_id,
                        first_name=await current_first_name(user_id, u_data),
                        last_name=new_last_name,
                    )
                except Exception as e:
                    fs = flood_seconds(e)
                    if fs and is_ultra(u_data):
                        await asyncio.sleep(ultra_slow_down(user_id, fs))
                    print(f"Biznes ism yangilash xatosi ({user_id}):", e)

            if biz_should_set_bio(u_data):
                try:
                    await bot.set_business_account_bio(business_connection_id=conn_id, bio=final_bio)
                except Exception as e:
                    print(f"Biznes bio yangilash xatosi ({user_id}):", e)

        except Exception as err:
            msg = str(err).lower()
            if "business" in msg and ("not found" in msg or "connection" in msg):
                active_biz_clocks.pop(user_id, None)
                u_data = get_user_data(user_id)
                u_data["biz_active"] = False
                save_db(db)
                try:
                    await bot.send_message(user_id, "⚠️ Telegram Business ulanishi uzildi. Soatni qaytadan ulang.")
                except Exception:
                    pass
                break
            else:
                print(f"Biznes soat xatosi ({user_id}):", err)

        await asyncio.sleep(clock_sleep_seconds(user_id, get_user_data(user_id)))


async def start_user_clock(user_id, client):
    old_task = online_tasks.get(user_id)
    if old_task and not old_task.done():
        old_task.cancel()
    online_tasks[user_id] = asyncio.create_task(keep_online_loop(user_id, client))
    persist_session(user_id, client)
    while user_id in active_clocks:
        try:
            u_data = get_user_data(user_id)
            if u_data.get("online_mode", False):
                ensure_online_task(user_id)

            if u_data.get("plan") != "Free" and u_data.get("plan_expire") != "Mavjud emas":
                try:
                    exp_dt = datetime.strptime(u_data.get("plan_expire"), "%Y-%m-%d %H:%M:%S")
                    exp_dt = exp_dt.replace(tzinfo=TASHKENT_TZ)
                    if datetime.now(TASHKENT_TZ) > exp_dt:
                        u_data["plan"] = "Free"
                        u_data["plan_expire"] = "Mavjud emas"
                        u_data["online_mode"] = False
                        save_db(db)
                except Exception:
                    pass

            now_dt = datetime.now(TASHKENT_TZ)
            now_raw = now_dt.strftime("%H:%M")
            font_style = effective_font(u_data)
            now = apply_font(now_raw, font_style)
            if (is_ultra(u_data) and u_data.get("nick_clock", True)
                    and now_dt.second >= ultra_cur_step(user_id)):
                try:
                    await client(functions.account.UpdateProfileRequest(
                        last_name=apply_font(clock_time_text(user_id, u_data, now_dt), font_style)))
                except Exception as e:
                    fs = flood_seconds(e)
                    if fs:
                        await asyncio.sleep(ultra_slow_down(user_id, fs))
                    else:
                        raise
                await asyncio.sleep(clock_sleep_seconds(user_id, u_data))
                continue

            me = await client.get_me()
            full_user = await client(functions.users.GetFullUserRequest(id=me))

            about_text = ""
            if hasattr(full_user, "about"):
                about_text = full_user.about or ""
            elif hasattr(full_user, "full_user") and hasattr(full_user.full_user, "about"):
                about_text = full_user.full_user.about or ""

            if u_data.get("plan") in PREMIUM_PLANS and u_data.get("online_mode", False):
                try:
                    await client(functions.account.UpdateStatusRequest(offline=False))
                except Exception:
                    pass

            first_name = clean_first_name(me.first_name)

            if u_data.get("nick_clock", True):
                new_last_name = apply_font(clock_time_text(user_id, u_data, now_dt), font_style)
            else:
                new_last_name = ""

            if "|" in about_text:
                clean_bio = about_text.split("|")[0].strip()
            else:
                clean_bio = about_text

            clean_bio = re.sub(r"(🕒|⏳|🎂|🎄|✨|🕌|🌙|Soat @tmclock_bot|Good|Tug'ilgan|Yangi|Vatan|Qurbon|8-mart).*$", "", clean_bio).strip()

            extra_bio = build_bio_extra(u_data, now_dt, now)
            final_bio = build_final_bio(clean_bio, extra_bio, u_data.get("plan") == "Free")

            await client(
                functions.account.UpdateProfileRequest(
                    first_name=first_name, last_name=new_last_name, about=final_bio[:70]
                )
            )

        except (AuthKeyDuplicatedError, UserDeactivatedError, Exception) as err:
            if "authorization" in str(err).lower() or "session" in str(err).lower() or isinstance(err, (AuthKeyDuplicatedError, UserDeactivatedError)):
                active_clocks.pop(user_id, None)
                u_data = get_user_data(user_id)
                u_data["clock_active"] = False
                save_db(db)
                try:
                    await bot.send_message(user_id, "Siz botni profilingizdan chiqarib yubordingiz, iltimos qaytadan urinib ko'ring")
                except Exception:
                    pass
                break
            else:
                fs = flood_seconds(err)
                if fs and is_ultra(get_user_data(user_id)):
                    await asyncio.sleep(ultra_slow_down(user_id, fs))
                print(f"Soat yangilash xatosi ({user_id}):", err)

        await asyncio.sleep(clock_sleep_seconds(user_id, get_user_data(user_id)))


async def process_business_connection(business_connection: types.BusinessConnection, manual_recheck=False):
    """business_connection event kelganda HAM, qo'lda 'qayta tekshirish' bosilganda HAM shu funksiya ishlaydi.
    Telefon orqali ulangan soat bor bo'lsa yoki ism huquqi berilmagan bo'lsa — bu ulanish FAQAT chat nazorati
    va avto javob uchun ishlatiladi (soat/ism huquqi talab qilinmaydi)."""
    user_id = business_connection.user.id
    u_data = get_user_data(user_id)
    if u_data.get("banned"):
        return
    rights = business_connection.rights

    if not business_connection.is_enabled:
        try:
            fresh = await bot.get_business_connection(business_connection_id=business_connection.id)
            if fresh and fresh.is_enabled:
                business_connection = fresh
                rights = fresh.rights
        except Exception:
            pass

    if not business_connection.is_enabled:
        stored = u_data.get("biz_connection_id")
        if stored and stored != business_connection.id:
            return
        biz_conn_to_user.pop(stored, None)
        active_biz_clocks.pop(user_id, None)
        u_data["biz_active"] = False
        u_data["biz_connection_id"] = None
        u_data["antidelete_active"] = False
        save_db(db)
        try:
            await bot.send_message(user_id, "🔴✨ Telegram Business ulanishi o'chirildi — chat nazorati va avto javob to'xtatildi.")
        except Exception:
            pass
        return

    can_name = bool(getattr(rights, "can_edit_name", False)) if rights else False
    can_bio = bool(getattr(rights, "can_edit_bio", False)) if rights else False
    can_msg = bool(getattr(rights, "can_reply", False)) if rights else False

    was_new = u_data.get("biz_connection_id") != business_connection.id
    u_data["biz_first_name"] = strip_clock(business_connection.user.first_name) or u_data.get("biz_first_name", "")
    u_data["biz_can_read"] = chatctl_can_read(business_connection, user_id)
    u_data["biz_connection_id"] = business_connection.id
    u_data["biz_can_name"] = can_name
    u_data["biz_can_bio"] = can_bio
    u_data["biz_can_msg"] = can_msg
    biz_conn_to_user[business_connection.id] = user_id

    if u_data.get("clock_active") and user_id not in active_clocks:
        if not await restore_phone_clock(user_id):
            u_data["clock_active"] = False
    phone_clock = user_id in active_clocks

    if phone_clock or not can_name:
        active_biz_clocks.pop(user_id, None)
        u_data["biz_active"] = False
        if was_new:
            u_data["antidelete_active"] = True
        save_db(db)
        lines = ["💬✅ <b>Chat nazorati ulandi!</b> ✅💬", "━━━━━━━━━━━━━━━"]
        if phone_clock:
            lines.append("🕒 Soat telefon orqali ishlashda davom etadi.")
        lines.append("📡 Chat nazorati yoqildi: o'chirilgan 🗑 va tahrirlangan ✏️ xabarlarni sizga yuboraman.")
        lines.append("🤖 Avto javob uchun menyudagi «Avto javob 🤖» bo'limiga kiring.")
        if not can_msg:
            lines.append("\nℹ️ Avto javob ishlashi uchun Chatbots'da «Xabarlarga javob berish» ruxsatini ham yoqing.")
        if not phone_clock:
            lines.append("\nℹ️ Soatni Business orqali ishlatmoqchi bo'lsangiz «Ism va bio» ruxsatini ham bering va "
                         "«Soat Sozlamalari» dagi 🔄 tugmani bosing (ixtiyoriy).")
        try:
            await bot.send_message(user_id, "\n".join(lines), reply_markup=main_menu, parse_mode="HTML")
        except Exception:
            pass
        return

    if not u_data.get("biz_base_bio"):
        try:
            chat = await bot.get_chat(user_id)
            u_data["biz_base_bio"] = getattr(chat, "bio", None) or ""
        except Exception:
            pass

    u_data["biz_active"] = True
    u_data["setup_method"] = "business"
    save_db(db)

    if user_id not in active_biz_clocks:
        active_biz_clocks[user_id] = True
        asyncio.create_task(start_business_clock(user_id))
    else:
        await apply_business_clock_now(user_id)

    bio_note = "" if can_bio else "\nℹ️ Bio huquqi berilmagan — faqat ismdagi soat ishlaydi."
    msg_note = (
        "\n💬 Chat nazorati va 🤖 Avto javob ham mavjud — asosiy menyudan boshqaring."
        if can_msg
        else ""
    )
    title = "🔄✅ <b>Qayta tekshirildi — hammasi joyida!</b> ✅🔄" if manual_recheck else "🎉✅ <b>Soat bot muvaffaqiyatli qo'shildi!</b> ✅🎉"
    try:
        await bot.send_message(
            user_id,
            f"{title}\n"
            "━━━━━━━━━━━━━━━\n"
            "💼 Ulanish usuli: <b>Telegram Business</b>\n\n"
            "🕒 Soat 1 daqiqa ichida ismingizda avtomatik ko'rinadi!"
            f"{bio_note}{msg_note}",
            reply_markup=main_menu,
            parse_mode="HTML",
        )
    except Exception:
        pass


@dp.message(F.web_app_data)
async def webapp_tool(message: types.Message, state: FSMContext):
    """Mini App'dagi tugma bosilganda (sendData) tegishli xizmatni botda ochadi."""
    await state.clear()
    key = (message.web_app_data.data or "").replace("tool:", "", 1)
    if key == "apk":
        await apk_guard_menu(message)
        return
    fn = {"apkg": apkg_menu_btn, "wheel": wheel_menu, "qr": qr_menu, "tr": tr_menu, "ai": ai_menu, "hw": hw_menu,
          "check": apk_check_start, "brief": brief_menu, "rem": rem_menu}.get(key)
    if fn:
        await fn(message, state)


@dp.business_connection()
async def handle_business_connection(business_connection: types.BusinessConnection):
    """Foydalanuvchi botni Sozlamalar → Telegram Business → Chatbots orqali ulasa/uzsa shu yerga keladi."""
    await process_business_connection(business_connection, manual_recheck=False)


@dp.callback_query(F.data == "recheck_business")
async def recheck_business_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    conn_id = u_data.get("biz_connection_id")
    if not conn_id:
        await call.answer(
            "⚠️ Hali ulanish topilmadi. Avval botni Sozlamalar → Telegram Business → Chatbots orqali qo'shing.",
            show_alert=True,
        )
        return
    await call.answer("🔄 Tekshirilmoqda...")
    try:
        fresh_connection = await bot.get_business_connection(business_connection_id=conn_id)
        await process_business_connection(fresh_connection, manual_recheck=True)
    except Exception as e:
        try:
            await call.message.answer(f"❌ Tekshirishda xatolik: {e}\n\nBotni Chatbots ro'yxatidan o'chirib, qaytadan qo'shib ko'ring.")
        except Exception:
            pass


def extract_msg_content(message):
    """(matn, tur, file_id) qaytaradi."""
    caption = message.caption or ""
    if message.text:
        return message.text, "text", None
    if message.photo:
        return caption or "[rasm]", "photo", message.photo[-1].file_id
    if message.video:
        return caption or "[video]", "video", message.video.file_id
    if message.voice:
        return caption or "[ovozli xabar]", "voice", message.voice.file_id
    if message.video_note:
        return "[dumaloq video]", "video_note", message.video_note.file_id
    if message.audio:
        return caption or "[audio]", "audio", message.audio.file_id
    if message.animation:
        return caption or "[GIF]", "animation", message.animation.file_id
    if message.document:
        return caption or "[fayl]", "document", message.document.file_id
    if message.sticker:
        return "[stiker]", "sticker", message.sticker.file_id
    return "[boshqa turdagi xabar]", "other", None


def is_apk_file(document):
    """Kelgan hujjat .apk fayl (Android ilova o'rnatuvchisi) ekanini aniqlaydi."""
    if not document:
        return False
    name = (document.file_name or "").lower()
    mime = (document.mime_type or "").lower()
    return name.endswith(".apk") or mime == "application/vnd.android.package-archive"


KIND_LABEL = {
    "text": "💬 Matn", "photo": "🖼 Rasm", "video": "🎬 Video", "voice": "🎤 Ovozli xabar",
    "video_note": "⭕️ Dumaloq video", "audio": "🎵 Audio", "animation": "🎞 GIF",
    "document": "📎 Fayl", "sticker": "😀 Stiker", "other": "📦 Xabar",
}


async def resend_cached_media(owner_id, cached, caption):
    kind, fid = cached.get("kind"), cached.get("file_id")
    if not fid:
        return
    sender = {
        "photo": bot.send_photo, "video": bot.send_video, "voice": bot.send_voice,
        "video_note": bot.send_video_note, "audio": bot.send_audio,
        "animation": bot.send_animation, "document": bot.send_document, "sticker": bot.send_sticker,
    }.get(kind)
    if not sender:
        return
    param = {"photo": "photo", "video": "video", "voice": "voice", "video_note": "video_note",
             "audio": "audio", "animation": "animation", "document": "document", "sticker": "sticker"}[kind]
    kwargs = {"chat_id": owner_id, param: fid}
    if kind not in ("video_note", "sticker"):
        kwargs["caption"] = caption
        kwargs["parse_mode"] = "HTML"
    await sender(**kwargs)


def esc(t):
    return (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def person_line(user_id, username):
    """Odamning @username'i, bo'lmasa — chatiga kiruvchi havola."""
    if username:
        return f"🔗 Username: @{esc(username)}\n"
    if user_id:
        return f'🔗 Username: yo\'q — <a href="tg://user?id={user_id}">chatga kirish</a>\n'
    return ""


async def resolve_owner(conn_id):
    """business_connection_id -> egasining ID si. Bot qayta ishga tushib xotira/baza yo'qolgan bo'lsa ham,
    Telegram'dan so'rab, ulanishni qayta tiklaydi (shuning uchun 'o'rnatmadingiz' xatosi chiqmaydi)."""
    if not conn_id:
        return None
    owner = biz_conn_to_user.get(conn_id)
    if owner:
        return owner
    try:
        conn = await bot.get_business_connection(business_connection_id=conn_id)
    except Exception as e:
        print("Ulanishni aniqlab bo'lmadi:", e)
        return None
    if not conn or not conn.is_enabled:
        return None
    owner = conn.user.id
    biz_conn_to_user[conn_id] = owner
    u = get_user_data(owner)
    rights = conn.rights
    u["biz_connection_id"] = conn_id
    u["biz_can_name"] = bool(getattr(rights, "can_edit_name", False)) if rights else False
    u["biz_can_bio"] = bool(getattr(rights, "can_edit_bio", False)) if rights else False
    u["biz_can_msg"] = bool(getattr(rights, "can_reply", False)) if rights else False
    if not u.get("biz_first_name"):
        u["biz_first_name"] = strip_clock(conn.user.first_name)
    save_db(db)
    return owner


AUTOREPLY_MAX_PER_HOUR = 3
OWNER_ACTIVE_WINDOW = 10 * 60
AUTO_AWAY_AFTER = 15 * 60
autoreply_sent = {}
owner_last_write = {}
owner_last_any = {}


def autoreply_mode(u_data):
    """'open' (Ochiq — yubormaydi) | 'closed' (Yopiq — doim yuboradi) | 'auto' (Avtomatik)."""
    m = u_data.get("autoreply_mode")
    if m in ("open", "closed", "auto"):
        return m
    return "closed" if u_data.get("autoreply_active") else "open"


async def maybe_autoreply(message, owner_id, u_data):
    if not (u_data.get("autoreply_text") or "").strip():
        return
    mode = autoreply_mode(u_data)
    if mode == "open":
        return
    if not u_data.get("biz_can_msg", False):
        return
    chat = message.chat
    if chat.type != "private" or (message.from_user and message.from_user.is_bot):
        return
    key = (message.business_connection_id, chat.id)
    now = time.time()
    if mode == "auto" and now - owner_last_any.get(owner_id, 0) < AUTO_AWAY_AFTER:
        return
    if now - owner_last_write.get(key, 0) < OWNER_ACTIVE_WINDOW:
        return
    recent = [t for t in autoreply_sent.get(key, []) if now - t < 3600]
    if len(recent) >= AUTOREPLY_MAX_PER_HOUR:
        autoreply_sent[key] = recent
        return
    first_in_window = not recent
    recent.append(now)
    autoreply_sent[key] = recent
    try:
        await bot.send_message(
            chat_id=chat.id,
            text=u_data["autoreply_text"],
            business_connection_id=message.business_connection_id,
        )
    except Exception as e:
        recent.pop()
        print(f"Avto javob yuborilmadi ({owner_id}):", e)
        return

    if first_in_window:
        fu = message.from_user
        if fu and fu.username:
            who = f"@{esc(fu.username)}"
        elif fu:
            who = f'<a href="tg://user?id={fu.id}">{esc(fu.full_name)}</a>'
        else:
            who = esc(chat.full_name or chat.title or "Noma'lum")
        try:
            await bot.send_message(owner_id, f"📨 Sizga yozdi: {who}", parse_mode="HTML")
        except Exception as e:
            print(f"Avto javob bildirishnomasi yuborilmadi ({owner_id}):", e)


APK_SEEN_LIMIT = 2000
apk_seen = OrderedDict()
apk_alert_seq = 0

HARD_EXT = {"apk", "xapk", "apks", "apkm", "exe", "scr", "msi", "bat", "cmd", "com", "pif", "jar", "vbs", "ps1", "lnk"}
ARCHIVE_EXT = {"zip", "rar", "7z", "tar", "gz"}
DECOY_EXT = r"(?:jpg|jpeg|png|gif|mp3|mp4|ogg|wav|pdf|docx?|xlsx?|txt|heic|webp|mov)"
SHORTENERS = ("bit.ly", "tinyurl.com", "cutt.ly", "clck.ru", "is.gd", "t.ly", "rebrand.ly", "shorturl.at",
              "goo.gl", "ow.ly", "tiny.cc", "rb.gy", "vk.cc")
BAD_TLDS = (".xyz", ".top", ".click", ".site", ".online", ".icu", ".shop", ".cc", ".buzz", ".pw", ".tk",
            ".ml", ".ga", ".cf", ".gq", ".work", ".fun")

_SCAM_RULES = [
    ("vote", 35, "«Ovoz bering» firibgarligi belgisi",
     r"ovoz\s*(?:ber|bos|tashla|yubor|qo'y)|ovozingiz|проголосу|отда(?:й|и)те?\s+(?:свой\s+)?голос|голос\s+за\s+меня|vote\s+(?:for|me)"),
    ("prize", 30, "Yutuq / sovg'a va'dasi",
     r"yutdingiz|yutib\s*oldingiz|bepul\s*premium|premium\s*(?:sovg|bepul|hadya)|вы\s+выиграли|бесплатн\w+\s+premium"),
    ("code", 45, "Tasdiqlash (SMS) kodini so'rash",
     r"(?:sms|tasdiqlash|kirish|telegram|login)\s*kod\w*\s*(?:ni)?\s*(?:ayt|yubor|jo'nat|kiriting)|kodni\s*(?:ayt|yubor|jo'nat)|код\s+из\s+(?:смс|sms)|скажите\s+код|пришл\w+\s+код"),
    ("card", 20, "Karta / parol ma'lumotini so'rash",
     r"\bcvv\b|\bcvc\b|karta\s*(?:raqam|ma'lumot)\w*\s*(?:ni)?\s*(?:yubor|kirit|ayt|jo'nat)|parol\w*\s*(?:ni)?\s*(?:yubor|ayt|kirit)|номер\s+карты|пароль"),
    ("urgent", 20, "Shoshiltirish / qo'rqitish uslubi",
     r"zudlik\s*bilan|akkaunt\w*\s*(?:bloklan|o'chiril)|bloklanadi|срочно|аккаунт\w*\s+(?:заблокир|удал)|hurmatli\s+foydalanuvchi"),
    ("apktxt", 30, "Ilova o'rnatishga undash",
     r"\.apk\b|apk\s*(?:fayl|ilova)|ilovani\s*(?:o'rnat|yuklab)|установите\s+приложение|скачайте\s+приложение"),
]
_SCAM_RULES = [(k, s, r, re.compile(p)) for k, s, r, p in _SCAM_RULES]
_URL_RE = re.compile(
    r"(?:https?://|www\.)\S+|\b(?:t\.me|telegram\.me)/\S+|"
    r"\b[a-z0-9][a-z0-9-]*\.(?:uz|ru|com|net|org|xyz|top|click|site|online|icu|shop|cc|me|ly|gl|app|link|live|buzz|tk)\b/?\S*")


def apk_now():
    return datetime.now(TASHKENT_TZ).replace(tzinfo=None)


def apk_parse(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def apk_try_activate(u_data):
    """APK qo'riqchi hamma uchun BEPUL — shunchaki yoqadi."""
    u_data["apk_guard_active"] = True
    return True, "✅ APK qo'riqchi yoqildi! Endi firibgarlik xabarlaridan himoyalangansiz."


SCAM_FILE = "scammers_db.json"
scammers_db = {}


def _write_scammers():
    try:
        with open(SCAM_FILE, "w", encoding="utf-8") as f:
            json.dump(scammers_db, f, ensure_ascii=False, indent=1)
    except Exception as e:
        print("scammers_db yozilmadi:", e)


def _load_scammers():
    try:
        if os.path.exists(SCAM_FILE):
            with open(SCAM_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                scammers_db.update(d)
    except Exception as e:
        print("scammers_db o'qilmadi:", e)


_load_scammers()


def report_scammer(sender_id, owner_id, name):
    """Xavfli xabar yuborgan odamni hamjamiyat bazasiga qo'shadi (har xil egalar sonini hisoblaydi)."""
    rec = scammers_db.setdefault(str(sender_id), {"owners": [], "name": (name or "")[:30],
                                                  "first": apk_now().strftime("%Y-%m-%d")})
    if owner_id not in rec["owners"]:
        rec["owners"].append(owner_id)
    _write_scammers()
    request_backup()


async def fetch_remote_json(session, path):
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}"
    headers = {"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github.raw+json"}
    try:
        async with session.get(url, headers=headers, params={"ref": GITHUB_BRANCH}) as r:
            if r.status != 200:
                return None
            return json.loads(await r.text())
    except Exception:
        return None


def _host_of(u):
    u = re.sub(r"^[a-z]+://", "", u.lower().strip())
    return re.split(r"[/?#:]", u, maxsplit=1)[0].removeprefix("www.")


def scan_message(message, sender_id=None):
    """Xabarni firibgarlik belgilari bo'yicha baholaydi. -> {score, reasons, links, kind}"""
    score, reasons, links, kind = 0, [], [], "scam"
    seen_reasons = set()

    def add(pts, why):
        nonlocal score
        if why not in seen_reasons:
            seen_reasons.add(why)
            score += pts
            reasons.append(why)

    raw = message.text or message.caption or ""
    text = raw.lower().replace("ʻ", "'").replace("’", "'").replace("ʼ", "'").replace("`", "'")

    doc = message.document
    if doc:
        name = (doc.file_name or "").lower()
        ext = name.rsplit(".", 1)[-1] if "." in name else ""
        mime = (doc.mime_type or "").lower()
        if ext in HARD_EXT or mime == "application/vnd.android.package-archive":
            kind = "apk"
            add(100, "Android o'rnatuvchi fayl (.apk) — telefonni yuqtirishi mumkin" if ext in ("apk", "xapk", "apks", "apkm") or "android" in mime
                else f"Xavfli dastur fayli (.{ext})")
        if re.search(r"\." + DECOY_EXT + r"\.(?:apk|xapk|exe|scr|bat|jar|vbs|msi|cmd)$", name):
            add(20, "Rasm/audio niqobidagi virus fayl (ikki qavatli kengaytma)")
        if "\u202e" in name:
            add(60, "Fayl nomida yashirin belgi (kengaytmani yashirish hiylasi)")
        if ext in ARCHIVE_EXT:
            add(15, "Arxiv fayl")

    hit_vote = False
    for key, pts, why, rx in _SCAM_RULES:
        if rx.search(text):
            add(pts, why)
            if key == "vote":
                hit_vote = True

    urls = [m.group(0).rstrip(").,;!") for m in _URL_RE.finditer(text)]
    for e in (message.entities or message.caption_entities or []):
        try:
            if e.type == "text_link" and e.url:
                urls.append(e.url)
                label = (e.extract_from(raw) or "").lower()
                if re.search(r"[a-z0-9-]+\.[a-z]{2,}", label) and _host_of(e.url) not in label:
                    add(30, "Havola yozuvi va haqiqiy manzili farq qiladi (yashirin havola)")
        except Exception:
            pass
    try:
        rm = message.reply_markup
        if rm and rm.inline_keyboard:
            for row in rm.inline_keyboard:
                for b in row:
                    if getattr(b, "url", None) or getattr(b, "web_app", None):
                        urls.append(b.url or "webapp")
                        add(25, "Xabarda havola-tugma bor")
    except Exception:
        pass
    if getattr(message, "via_bot", None):
        add(15, "Bot orqali yuborilgan")

    uniq = []
    for u in urls:
        if u not in uniq:
            uniq.append(u)
    links = uniq[:3]
    if uniq:
        add(10, "Havola bor")
    for u in uniq:
        host, low = _host_of(u), u.lower()
        if any(host == s or host.endswith("." + s) for s in SHORTENERS):
            add(25, "Qisqartirilgan (yashirin) havola")
        elif host in ("t.me", "telegram.me"):
            if re.search(r"bot\b|bot/|\?start=|_bot", low):
                add(25, "Telegram bot havolasi")
        elif "openbudget" in low or "ochiqbyudjet" in low or "ochiq-byudjet" in low:
            if not (host == "openbudget.uz" or host.endswith(".openbudget.uz")):
                add(40, "Soxta «Ochiq byudjet» sayti")
        elif host.endswith(BAD_TLDS):
            add(15, "Shubhali domen")
        elif re.fullmatch(r"\d+\.\d+\.\d+\.\d+", host):
            add(25, "IP manzilli sayt")

    if hit_vote and uniq and message.photo:
        add(15, "Rasm + «ovoz bering» + havola (keng tarqalgan aldov)")

    base = score
    rec = scammers_db.get(str(sender_id)) if sender_id else None
    if rec:
        n = len(rec.get("owners", []))
        add(50 if n >= 2 else 25, f"🌐 Hamjamiyat bazasi: bu odam {n} ta foydalanuvchiga firibgarlik yuborgan")
    return {"score": score, "reasons": reasons, "links": links, "kind": kind, "base": base}


def defang(u):
    return esc(u.replace("http", "hxxp").replace(".", "[.]")[:70])


async def guard_delete(conn_id, message_id):
    try:
        await bot.delete_business_messages(business_connection_id=conn_id, message_ids=[message_id])
        return True, ""
    except Exception as e:
        return False, str(e)


APK_WARNING_TEXT = (
    "🚫 <b>Bu xabar / faylni OCHMANG va o'rnatmang!</b> 🚫\n"
    "━━━━━━━━━━━━━━━\n"
    "🛡 APK qo'riqchi uni ataylab sizga ochib ko'rsatmaydi.\n\n"
    "⚠️ Bunday firibgarlik orqali jinoyatchilar:\n"
    "💳 Kartangizdagi barcha pulni o'g'irlashi\n"
    "🔐 Shaxsiy va maxfiy ma'lumotlaringizni hammaga oshkor qilishi\n"
    "📲 Telefoningizni masofadan boshqarib olishi mumkin\n\n"
    "❗️ «Menga ovoz bering» deb rasm yuborish, .apk fayl, «kodni ayting» — bularning hammasi aldov.\n"
    "Agar bosib yoki o'rnatib qo'ygan bo'lsangiz — darhol internetni o'chiring, bankingizga qo'ng'iroq qilib kartani bloklang."
)


GUARD_RETURN_WARN = (
    "🚨☠️ <b>HAKERLAR HUJUMI!</b> ☠️🚨\n"
    "━━━━━━━━━━━━━━━\n"
    "👤 Bu narsani sizga <b>{who}</b> yubordi.\n"
    "🧹 Men uni chatingizdan o'chirib tashladim.\n\n"
    "❌ <b>BUNI ASLO OCHMANG!</b>\n"
    "Bu — hakerlar tomonidan uyushtirilgan hujum. Ochsangiz yoki o'rnatsangiz, kartangizdagi pul va "
    "shaxsiy ma'lumotlaringiz o'g'irlanishi va hammaga oshkor bo'lishi mumkin."
)
APK_QUARANTINE_LIMIT = 20


def quarantine_add(u_data, entry):
    q = u_data.setdefault("apk_quarantine", [])
    entry["id"] = (max(e.get("id", 0) for e in q) + 1) if q else 1
    q.append(entry)
    while len(q) > APK_QUARANTINE_LIMIT:
        q.pop(0)
    return entry


async def quarantine_send(owner_id, entry, fresh=False):
    """Karantindagi narsani (fayl/rasm/matn) katta ogohlantirish bilan egasiga ko'rsatadi."""
    warn = GUARD_RETURN_WARN.format(who=esc(entry["sender"]))
    if not fresh:
        warn += f"\n🕒 {entry['time']}"
    text, kind, fid = entry.get("text") or "", entry["kind"], entry.get("file_id")
    if fid and kind != "text":
        cap = warn
        if text and not text.startswith("["):
            cap += "\n\n📝 Yozuvi:\n<blockquote>" + defang_text(text[:250]) + "</blockquote>"
        if kind in ("video_note", "sticker"):
            await bot.send_message(owner_id, warn, parse_mode="HTML")
            await resend_cached_media(owner_id, {"kind": kind, "file_id": fid}, "")
        else:
            await resend_cached_media(owner_id, {"kind": kind, "file_id": fid}, cap)
    else:
        await bot.send_message(
            owner_id, warn + "\n\n📝 Yozilgani (havolalar xavfsiz ko'rinishda):\n<blockquote>"
            + defang_text(text[:1500]) + "</blockquote>", parse_mode="HTML")


def defang_text(t):
    t = esc(t)
    t = re.sub(r"https?://", "hxxp://", t)
    return re.sub(r"(?<=\w)\.(?=\w)", "[.]", t)


async def guard_scan_and_act(message, owner_id, u_data):
    """Business chatga kelgan xabarni tekshiradi. Xavfli (HIGH) bo'lsa True qaytaradi — xabar keshlanmaydi/qayta yuborilmaydi."""
    global apk_alert_seq
    if not u_data.get("apk_guard_active", False):
        return False
    sender_id = message.from_user.id if message.from_user else None
    if sender_id and str(sender_id) in (u_data.get("apk_trusted") or {}):
        return False

    res = scan_message(message, sender_id)
    if res["score"] < 40:
        return False
    level = "high" if res["score"] >= 70 else "medium"

    conn_id, chat = message.business_connection_id, message.chat
    key = (conn_id, chat.id, message.message_id)
    if apk_seen.get(key) == level:
        return level == "high"
    apk_seen[key] = level
    while len(apk_seen) > APK_SEEN_LIMIT:
        apk_seen.popitem(last=False)

    mode = u_data.get("apk_mode", "delete")
    deleted, err = False, ""
    if level == "high" and mode == "delete":
        deleted, err = await guard_delete(conn_id, message.message_id)

    if level == "high":
        u_data["apk_blocked"] = u_data.get("apk_blocked", 0) + (1 if deleted else 0)
    u_data["apk_warned"] = u_data.get("apk_warned", 0) + (0 if deleted else 1)
    save_db(db)
    if level == "high" and res.get("base", 0) >= 70 and sender_id:
        report_scammer(sender_id, owner_id, message.from_user.full_name)

    sender = message.from_user.full_name if message.from_user else "Noma'lum"
    sender_username = message.from_user.username if message.from_user else None
    chat_title = chat.title or chat.full_name or chat.first_name or "Noma'lum chat"
    doc = message.document
    title = (doc.file_name if doc and doc.file_name else (message.text or message.caption or "xabar"))[:40]

    apk_alert_seq += 1
    seq = apk_alert_seq
    bucket = apk_alerts.setdefault(owner_id, OrderedDict())
    bucket[seq] = {
        "title": title, "level": level, "sender": sender, "sender_id": sender_id,
        "sender_username": sender_username, "chat_title": chat_title, "reasons": res["reasons"],
        "links": res["links"], "deleted": deleted, "time": apk_now().strftime("%d.%m %H:%M"),
    }
    while len(bucket) > APK_ALERTS_LIMIT:
        bucket.popitem(last=False)

    if deleted:
        status = "🧹 Xabar <b>avtomatik o'chirildi</b>. Dalil sifatida pastda ogohlantirish bilan qaytarildi."
    elif level == "high" and mode == "delete":
        status = ("⚠️ O'chirib bo'lmadi. Telegram → Sozlamalar → Business → Chatbots'da botga "
                  "<b>«Xabarlarni o'chirish»</b> ruxsatini bering.")
    else:
        status = "👁 Xabar o'chirilmadi (ogohlantirish rejimi / shubhali daraja) — <b>ochmang</b>."
    head = "🔴🛡 <b>XAVFLI xabar to'sildi!</b>" if level == "high" else "🟡🛡 <b>Shubhali xabar aniqlandi</b>"
    why = "\n".join(f"• {esc(r)}" for r in res["reasons"][:5])
    links_txt = ("\n🔗 Havola (xavfsiz ko'rinishda): <code>" + "</code>, <code>".join(defang(u) for u in res["links"]) + "</code>") if res["links"] else ""
    try:
        await bot.send_message(
            owner_id,
            f"{head}\n━━━━━━━━━━━━━━━\n"
            f"💬 Chat: <b>{esc(chat_title)}</b>\n"
            f"👤 Kim yubordi: <b>{esc(sender)}</b>\n"
            f"{person_line(sender_id, sender_username)}"
            f"📊 Xavf bali: <b>{min(res['score'], 100)}/100</b>\n"
            f"🔎 Sabablar:\n{why}{links_txt}\n\n{status}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [ibtn("👁 Nima bu?", callback_data=f"apkv:{seq}", style="danger"),
                 ibtn("✅ Ishonchli odam", callback_data=f"apkt:{seq}", style="success")],
                [ibtn("📣 Do'stlarni ogohlantirish", callback_data="apkshare", style="primary")],
            ]),
            parse_mode="HTML",
        )
    except Exception as e:
        print(f"APK qo'riqchi xabar yuborishda xato ({owner_id}):", e)

    if deleted:
        try:
            content, kind, fid = extract_msg_content(message)
            entry = quarantine_add(u_data, {
                "time": apk_now().strftime("%d.%m %H:%M"), "kind": kind, "file_id": fid, "sender": sender,
                "sender_id": sender_id, "text": content[:300], "title": title, "level": level})
            save_db(db)
            await quarantine_send(owner_id, entry, fresh=True)
        except Exception as e:
            print(f"APK qo'riqchi: kontentni qaytarishda xato ({owner_id}):", e)
    return level == "high"


@dp.business_message()
async def cache_business_message(message: types.Message):
    """Business chatlardagi xabarlarni keshlaymiz (matn + rasm/ovoz/video file_id) — chat nazorati yoqilgan bo'lsa."""
    conn_id = message.business_connection_id
    owner_id = await resolve_owner(conn_id)
    if not owner_id:
        return
    biz_msg_seen[owner_id] = time.time()
    u_data = get_user_data(owner_id)
    if u_data.get("banned"):
        return

    if message.from_user and message.from_user.id == owner_id:
        owner_last_write[(conn_id, message.chat.id)] = time.time()
        owner_last_any[owner_id] = time.time()
        return

    try:
        if await guard_scan_and_act(message, owner_id, u_data):
            return
    except Exception as e:
        print(f"APK qo'riqchi xatosi ({owner_id}):", e)

    try:
        await maybe_autoreply(message, owner_id, u_data)
    except Exception as e:
        print("Avto javob xatosi:", e)

    if not u_data.get("antidelete_active", False):
        return

    content, kind, file_id = extract_msg_content(message)
    sender = message.from_user.full_name if message.from_user else "Noma'lum"
    sender_id = message.from_user.id if message.from_user else None
    sender_username = message.from_user.username if message.from_user else None
    chat = message.chat
    chat_title = chat.title or chat.full_name or chat.first_name or "Shaxsiy chat"

    business_msg_cache[(conn_id, chat.id, message.message_id)] = {
        "text": content, "kind": kind, "file_id": file_id,
        "sender": sender, "chat_title": chat_title,
        "sender_id": sender_id, "sender_username": sender_username,
    }
    while len(business_msg_cache) > BUSINESS_CACHE_LIMIT:
        business_msg_cache.popitem(last=False)


@dp.edited_business_message()
async def handle_edited_business_message(message: types.Message):
    """Xabar tahrirlansa: avval yozilgan matn va tahrirdan keyingi matnni ko'rsatadi."""
    conn_id = message.business_connection_id
    owner_id = await resolve_owner(conn_id)
    if not owner_id:
        return
    u_data = get_user_data(owner_id)
    if not (message.from_user and message.from_user.id == owner_id):
        try:
            if await guard_scan_and_act(message, owner_id, u_data):
                return
        except Exception as e:
            print(f"APK qo'riqchi (tahrir) xatosi ({owner_id}):", e)
    if not u_data.get("antidelete_active", False):
        return
    if message.from_user and message.from_user.id == owner_id:
        return

    chat = message.chat
    chat_title = chat.title or chat.full_name or chat.first_name or "Shaxsiy chat"
    sender = message.from_user.full_name if message.from_user else "Noma'lum"
    sender_id = message.from_user.id if message.from_user else None
    sender_username = message.from_user.username if message.from_user else None
    new_text, kind, file_id = extract_msg_content(message)

    key = (conn_id, chat.id, message.message_id)
    cached = business_msg_cache.get(key)
    old_text = cached["text"] if cached else None

    business_msg_cache[key] = {"text": new_text, "kind": kind, "file_id": file_id,
                               "sender": sender, "chat_title": chat_title,
                               "sender_id": sender_id, "sender_username": sender_username}
    try:
        if old_text is not None and old_text != new_text:
            await bot.send_message(
                owner_id,
                f"✏️ <b>Xabar tahrirlandi!</b> ✏️\n"
                "━━━━━━━━━━━━━━━\n"
                f"💬 Chat: <b>{esc(chat_title)}</b>\n"
                f"👤 Kim: <b>{esc(sender)}</b>\n"
                f"{person_line(sender_id, sender_username)}\n"
                f"⏮ <b>Avval yozgani:</b>\n<blockquote>{esc(old_text)}</blockquote>\n"
                f"⏭ <b>Tahrirdan keyin:</b>\n<blockquote>{esc(new_text)}</blockquote>",
                parse_mode="HTML",
            )
    except Exception as e:
        print(f"Anti-edit xabar yuborishda xato ({owner_id}):", e)


@dp.deleted_business_messages()
async def handle_deleted_business_messages(event: types.BusinessMessagesDeleted):
    """Xabar o'chirilganda: kim yozgan, nima yozgan — matn bo'lsa matnni, rasm/ovoz/video bo'lsa o'zini qaytarib beradi."""
    owner_id = await resolve_owner(event.business_connection_id)
    if not owner_id:
        return
    u_data = get_user_data(owner_id)
    if not u_data.get("antidelete_active", False):
        return

    chat = event.chat
    chat_title = chat.title or chat.full_name or chat.first_name or "Noma'lum chat"

    for message_id in event.message_ids:
        key = (event.business_connection_id, chat.id, message_id)
        cached = business_msg_cache.pop(key, None)
        if not cached:
            continue
        label = KIND_LABEL.get(cached.get("kind"), "📦 Xabar")
        s_id = cached.get("sender_id") or (chat.id if chat.id > 0 else None)
        head = (
            "🗑 <b>Xabar o'chirildi!</b> 🗑\n"
            "━━━━━━━━━━━━━━━\n"
            f"💬 Chat: <b>{esc(chat_title)}</b>\n"
            f"👤 Yozgan odam: <b>{esc(cached['sender'])}</b>\n"
            f"{person_line(s_id, cached.get('sender_username'))}"
            f"📌 Turi: {label}\n"
        )
        try:
            if cached.get("kind") == "text" or not cached.get("file_id"):
                await bot.send_message(
                    owner_id, head + f"\n📝 <b>Yozgani:</b>\n<blockquote>{esc(cached['text'])}</blockquote>",
                    parse_mode="HTML",
                )
            else:
                await bot.send_message(owner_id, head + "\n⬇️ <b>O'chirilgan fayl pastda:</b>", parse_mode="HTML")
                await resend_cached_media(owner_id, cached, f"🗑 {esc(cached['sender'])} o'chirgan {label.lower()}" +
                                          (f"\n\n{esc(cached['text'])}" if cached['text'] and not cached['text'].startswith('[') else ""))
        except Exception as e:
            print(f"Anti-delete xabar yuborishda xato ({owner_id}):", e)


def reset_business_state(user_id, u_data):
    """Ulanish yo'q bo'lib qolgan (eskirgan) holatni tozalaydi."""
    biz_conn_to_user.pop(u_data.get("biz_connection_id"), None)
    active_biz_clocks.pop(user_id, None)
    u_data["biz_active"] = False
    u_data["biz_connection_id"] = None
    u_data["antidelete_active"] = False
    save_db(db)


async def verify_business_connection(user_id, u_data):
    """Ulanish HAQIQATAN mavjudligini Telegram'dan tekshiradi.
    (conn, status) qaytaradi: status = 'ok' | 'gone' | 'error'."""
    conn_id = u_data.get("biz_connection_id")
    if not conn_id:
        return None, "gone"
    try:
        conn = await bot.get_business_connection(business_connection_id=conn_id)
    except TelegramBadRequest as e:
        m = str(e).lower()
        if "not found" in m or "invalid" in m:
            conn = None
        else:
            print(f"Business ulanishni tekshirishda xato ({user_id}):", e)
            return None, "error"
    except Exception as e:
        print(f"Business ulanishni tekshirishda xato ({user_id}):", e)
        return None, "error"
    if conn is None or not conn.is_enabled:
        reset_business_state(user_id, u_data)
        return None, "gone"
    return conn, "ok"


biz_msg_seen = {}


def rights_summary(conn):
    """Telegram haqiqatda bergan ruxsatlar ro'yxati (tashxis uchun)."""
    r = getattr(conn, "rights", None)
    if r is None:
        return "rights yo'q"
    try:
        flags = r.model_dump(exclude_none=True)
    except Exception:
        flags = {k: getattr(r, k) for k in dir(r) if k.startswith("can_")}
    on = [k.replace("can_", "") for k, v in flags.items() if v is True]
    return ", ".join(on) or "hech narsa"


def chatctl_can_read(conn, user_id=None):
    """Xabarlarni o'qish ruxsati bormi? Telegram `can_read_messages` ni faqat YOQILGAN bo'lsagina yuboradi
    (o'chiq bo'lsa maydon None bo'ladi) — shuning uchun None/yo'qni darhol 'yo'q' deb hisoblamaymiz:
    eski ulanishlarda `can_reply` bor bo'lsa, yoki ulanish orqali xabarlar HAQIQATAN kelayotgan bo'lsa — ruxsat bor."""
    rights = getattr(conn, "rights", None)
    if rights is not None and getattr(rights, "can_read_messages", None) is True:
        return True
    if rights is None and getattr(conn, "can_reply", None):
        return True
    if user_id and time.time() - biz_msg_seen.get(user_id, 0) < 3 * 86400:
        return True
    return False


def chatctl_missing(conn, user_id=None):
    """Ruxsat YETISHMASLIGI endi chat nazoratini bloklamaydi: ulanish mavjud bo'lsa, Telegram xabarlarni
    baribir yuboradi. (Avval 'xabarlarni o'qish' bayrog'i kelmasa ham 'o'rnatmadingiz' deb chiqardi — shu xato edi.)"""
    return []


def chat_control_text(u_data, missing=None):
    if missing:
        status = "⚠️ Ruxsat yetarli emas"
    elif u_data.get("antidelete_active", False):
        status = "✅ Yoqilgan"
    else:
        status = "⭕️ O'chiq"
    warn = ""
    if missing:
        warn = (
            f"\n\n⚠️ Yetishmayotgan ruxsat: <b>{', '.join(missing)}</b>\n"
            "Sozlamalar → Telegram Business → Chatbots bo'limida botga shu ruxsatni bering, "
            "so'ng 🔄 tugmasini bosing."
        )
    return (
        "💬✨ <b>Chat nazorati</b> ✨💬\n"
        "━━━━━━━━━━━━━━━\n"
        f"📡 Holati: <b>{status}</b>\n\n"
        "Kimdir sizga yozib, keyin xabarni <b>o'chirsa</b> 🗑 yoki <b>tahrirlasa</b> ✏️ — men darhol sizga yuboraman:\n\n"
        "🗑 O'chirilgan matn — kim yozgani bilan\n"
        "🖼 O'chirilgan rasm / 🎤 ovozli xabar / 🎬 video — o'zini qaytarib beraman\n"
        "✏️ Tahrirlangan xabar — <b>avval yozgani</b> va <b>tahrirdan keyingisi</b>\n\n"
        "ℹ️ Bot faqat ulanganidan keyingi xabarlarni ko'ra oladi.\n"
        "Agar xabarlar kelmasa: Sozlamalar → Telegram Business → Chatbots bo'limida botga <b>«Xabarlarni o'qish»</b> ruxsatini bering."
        f"{warn}"
    )


def chat_control_kb(u_data, missing=None):
    rows = []
    if not missing:
        on = u_data.get("antidelete_active", False)
        rows.append([ibtn("⭕️ O'chirish" if on else "✅ Yoqish", callback_data="toggle_chatctl",
                          style="danger" if on else "success")])
    rows.append([ibtn("🔄 Ruxsatlarni qayta tekshirish", callback_data="recheck_chatctl", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def chatctl_guide_view():
    username = (await bot.get_me()).username
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [ibtn("🛡 Ruxsat berish", url=PERMISSION_URL, style="primary")],
        [ibtn("🎬 Video Qo'llanma", url=VIDEO_GUIDE_URL, style="primary")],
        [ibtn("🔄 Qayta tekshirish (ulagandan keyin bosing)", callback_data="recheck_chatctl", style="success")],
    ])
    text = (
        "💬✨ <b>Chat nazorati</b> ✨💬\n━━━━━━━━━━━━━━━\n\n"
        "Bu funksiya uchun botni Telegram Business orqali ulang 👇\n\n"
        "1️⃣ \"🛡 <b>Ruxsat berish</b>\" tugmasini bosing.\n\n"
        "2️⃣ Ochilgan oynada \"<b>Chat automation</b>\" (Chatlarni avtomatlashtirish) qatorini bosing.\n\n"
        "3️⃣ Qidiruv maydoniga bot username'ini kiriting:\n"
        f"<code>@{username}</code>\n\n"
        "4️⃣ Ruxsatlarda faqat shuni yoqish yetarli:\n"
        "     ✅ <b>Xabarlarni o'qish</b> (chat nazorati uchun)\n"
        "     ➕ «Xabarlarga javob berish» — faqat Avto javob uchun (ixtiyoriy)\n\n"
        "5️⃣ Saqlang va botga qayting 👇 «Qayta tekshirish» ni bosing.\n\n"
        "ℹ️ Soat telefon orqali ishlayotgan bo'lsa, ism va bio ruxsatlari kerak emas — soatingizga tegilmaydi."
    )
    return text, kb


async def show_chatctl_guide(call):
    try:
        text, kb = await chatctl_guide_view()
        await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass


@dp.message(F.text == "Chat nazorati 💬")
async def chat_control_menu(message: types.Message):
    user_id = message.from_user.id
    u_data = get_user_data(user_id)
    conn, st = await verify_business_connection(user_id, u_data)

    if st == "gone":
        text, kb = await chatctl_guide_view()
        await message.answer(text, reply_markup=kb, parse_mode="HTML")
        return
    if st == "error":
        await message.answer("❌ Telegram bilan bog'lanib bo'lmadi, birozdan so'ng qayta urinib ko'ring.")
        return

    missing = chatctl_missing(conn, user_id) if conn else []
    if missing:
        if u_data.get("antidelete_active", False):
            u_data["antidelete_active"] = False
            save_db(db)
    elif conn and not u_data.get("antidelete_active", False):
        u_data["antidelete_active"] = True
        save_db(db)
    await message.answer(chat_control_text(u_data, missing), reply_markup=chat_control_kb(u_data, missing),
                         parse_mode="HTML")


@dp.callback_query(F.data == "toggle_chatctl")
async def toggle_chatctl_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    conn, st = await verify_business_connection(user_id, u_data)
    if st == "gone":
        await call.answer("⚠️ Bot Telegram Business orqali ulanmagan. Avval ruxsat bering.", show_alert=True)
        await show_chatctl_guide(call)
        return
    missing = chatctl_missing(conn, user_id) if conn else []
    if missing:
        u_data["antidelete_active"] = False
        save_db(db)
        await call.answer("⚠️ Yetishmayotgan ruxsat: " + ", ".join(missing), show_alert=True)
    else:
        u_data["antidelete_active"] = not u_data.get("antidelete_active", False)
        save_db(db)
        await call.answer("✅ Chat nazorati yoqildi!" if u_data["antidelete_active"] else "⭕️ Chat nazorati o'chirildi.")
    try:
        await call.message.edit_text(chat_control_text(u_data, missing), reply_markup=chat_control_kb(u_data, missing),
                                     parse_mode="HTML")
    except Exception:
        pass


@dp.callback_query(F.data == "recheck_chatctl")
async def recheck_chatctl_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    conn, st = await verify_business_connection(user_id, u_data)
    if st == "gone":
        await call.answer(
            "⚠️ Ulanish topilmadi. Sozlamalar → Telegram Business → Chatbots orqali botni qo'shing va hamma ruxsatlarni bering.",
            show_alert=True,
        )
        await show_chatctl_guide(call)
        return
    if st == "error":
        await call.answer("❌ Tekshirib bo'lmadi, birozdan so'ng qayta urinib ko'ring.", show_alert=True)
        return

    rights = conn.rights
    u_data["biz_can_msg"] = bool(getattr(rights, "can_reply", False)) if rights else False
    missing = chatctl_missing(conn, user_id)
    u_data["antidelete_active"] = not missing
    print(f"Ruxsat tekshiruvi {user_id}: Telegram bergan = {rights_summary(conn)}; yetishmayotgan = {missing}")
    save_db(db)

    others = []
    if rights:
        if not getattr(rights, "can_reply", False):
            others.append("javob berish")
    if missing:
        msg = ("⚠️ Chat nazorati yoqilmadi. Yetishmayotgan ruxsat: " + ", ".join(missing) +
               f"\nTelegram bergan: {rights_summary(conn)}")[:195]
    elif others:
        msg = "✅ Chat nazorati yoqildi! (Avto javob uchun «javob berish» ruxsati ham kerak)"
    else:
        msg = "✅ Hammasi joyida, chat nazorati yoqilgan!"
    await call.answer(msg, show_alert=True)
    try:
        await call.message.edit_text(chat_control_text(u_data, missing), reply_markup=chat_control_kb(u_data, missing),
                                     parse_mode="HTML")
    except Exception:
        pass


class ApkCheckState(StatesGroup):
    waiting = State()


@dp.message(F.text == "Tekshirish 🔍")
async def apk_check_start(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(ApkCheckState.waiting)
    await message.answer(
        "🔍 <b>Firibgarlik tekshiruvi</b>\n━━━━━━━━━━━━━━━\n"
        "Shubhali xabarni (rasm, fayl, havola, matn) shu yerga <b>forward qiling</b> yoki yuboring.\n\n"
        "🛡 Men uni <b>ochmayman va yuklab olmayman</b> — faqat xavf belgilarini tahlil qilib, javob beraman.\n"
        "Bu funksiya Business ulanishisiz ham ishlaydi.",
        reply_markup=cancel_keyboard, parse_mode="HTML")


@dp.message(ApkCheckState.waiting)
async def apk_check_run(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🎁 Qiziqarli bo'lim", reply_markup=fun_menu)
        return
    if is_menu_text(message.text):
        await state.clear()
        await message.answer("↩️ Tekshiruv yopildi. Kerakli tugmani yana bir marta bosing.", reply_markup=fun_menu)
        return
    sid = None
    try:
        fo = message.forward_origin
        sid = getattr(getattr(fo, "sender_user", None), "id", None)
    except Exception:
        pass
    res = scan_message(message, sid)
    sc = min(res["score"], 100)
    if sc >= 70:
        head = "🔴 <b>XAVFLI! Firibgarlik / virus ehtimoli yuqori</b>"
        tip = "❌ <b>Ochmang, bosmang, o'rnatmang!</b> Yuborgan odamni bloklang va Telegramga shikoyat qiling."
    elif sc >= 40:
        head = "🟡 <b>Shubhali</b>"
        tip = "⚠️ Ehtiyot bo'ling: havolani bosmang, hech qanday kod yoki karta ma'lumotini bermang."
    else:
        head = "🟢 <b>Aniq xavf belgisi topilmadi</b>"
        tip = "ℹ️ Bu 100% kafolat emas. Notanish odamning havola/faylini baribir ehtiyotkorlik bilan ko'ring."
    why = ("\n🔎 Sabablar:\n" + "\n".join(f"• {esc(r)}" for r in res["reasons"][:6])) if res["reasons"] else ""
    links = ("\n🔗 Havola (xavfsiz ko'rinishda): <code>" + "</code>, <code>".join(defang(u) for u in res["links"]) + "</code>") if res["links"] else ""
    await message.answer(f"{head}\n📊 Xavf bali: <b>{sc}/100</b>{why}{links}\n\n{tip}\n\n"
                         "Yana tekshirish uchun yuboring yoki «⬅️ Bekor qilish» ni bosing.", parse_mode="HTML")


def apk_guard_text(u_data):
    on = u_data.get("apk_guard_active", False)
    mode = "🧹 Ogohlantir + avtomatik o'chir" if u_data.get("apk_mode", "delete") == "delete" else "👁 Faqat ogohlantir"
    trusted = len(u_data.get("apk_trusted") or {})
    return (
        "🛡 <b>APK qo'riqchi</b> — firibgarlardan himoya 🛡\n"
        "━━━━━━━━━━━━━━━\n"
        f"📡 Holati: <b>{'✅ Yoqilgan' if on else '⭕️ O‘chiq'}</b>\n"
        "🎁 <b>Mutlaqo BEPUL</b>\n"
        f"⚙️ Rejim: <b>{mode}</b>\n"
        f"📈 To'silgan: <b>{u_data.get('apk_blocked', 0)}</b> · Ogohlantirilgan: <b>{u_data.get('apk_warned', 0)}</b> · Ishonchli: <b>{trusted}</b>\n☣️ Karantinda: <b>{len(u_data.get('apk_quarantine') or [])}</b>\n\n"
        "<b>Nimalardan himoya qiladi:</b>\n"
        "📦 .apk / .exe va rasm-audio niqobidagi virus fayllar\n"
        "🗳 «Menga ovoz bering» + rasm + havola (soxta Ochiq byudjet)\n"
        "🔑 SMS / tasdiqlash kodini so'rash\n"
        "🎁 «Premium yutdingiz» kabi aldovlar\n"
        "🔗 Qisqartirilgan va soxta havolalar\n"
        "🌐 <b>Hamjamiyat himoyasi:</b> bitta foydalanuvchini aldagan firibgar boshqa hammada ham avtomatik tanib olinadi\n\n"
        "✅ <b>Oddiy odamlarning xabarlariga tegilmaydi</b> — faqat bir nechta xavf belgisi birga kelganda "
        "o'chiriladi, shubhali bo'lsa faqat ogohlantiriladi. Ishonchli odamni ro'yxatga qo'shsangiz, uni umuman tekshirmaydi.\n\n"
        "ℹ️ O'chirish uchun Telegram → Sozlamalar → Business → Chatbots'da botga <b>«Xabarlarni o'chirish»</b> ruxsatini bering."
    )


def apk_guard_kb(u_data, owner_id):
    on = u_data.get("apk_guard_active", False)
    rows = []
    if on:
        rows.append([ibtn("⭕️ O'chirish", callback_data="toggle_apkguard", style="danger")])
    else:
        rows.append([ibtn("✅ Yoqish (bepul)", callback_data="toggle_apkguard", style="success")])
    mode_del = u_data.get("apk_mode", "delete") == "delete"
    rows.append([ibtn("🧹 Rejim: o'chir ✅" if mode_del else "👁 Rejim: faqat ogohlantir ✅", callback_data="apk_mode")])
    rows.append([ibtn(f"☣️ Karantin — o'chirilganlar ({len(u_data.get('apk_quarantine') or [])})",
                      callback_data="apkq_list", style="danger")])
    rows.append([ibtn(f"👥 Ishonchli odamlar ({len(u_data.get('apk_trusted') or {})})", callback_data="apktr_list"),
                 ibtn("📣 Ulashish", callback_data="apkshare")])
    bucket = apk_alerts.get(owner_id)
    if bucket:
        for seq, info in list(bucket.items())[-6:][::-1]:
            icon = "🔴" if info["level"] == "high" else "🟡"
            rows.append([ibtn(f"{icon} {info['time']} — {info['title']}"[:60], callback_data=f"apkv:{seq}")])
    rows.append([ibtn("🔄 Ruxsatlarni qayta tekshirish", callback_data="recheck_apkguard", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def apk_refresh(call, user_id, u_data):
    try:
        await call.message.edit_text(apk_guard_text(u_data), reply_markup=apk_guard_kb(u_data, user_id), parse_mode="HTML")
    except Exception:
        pass


@dp.message(F.text == "APK qo'riqchi 🛡")
async def apk_guard_menu(message: types.Message):
    user_id = message.from_user.id
    u_data = get_user_data(user_id)
    conn, st = await verify_business_connection(user_id, u_data)
    if st == "gone":
        text, kb = await chatctl_guide_view()
        text = text.replace("Chat nazorati", "APK qo'riqchi", 1)
        await message.answer(text, reply_markup=kb, parse_mode="HTML")
        return
    if st == "error":
        await message.answer("❌ Telegram bilan bog'lanib bo'lmadi, birozdan so'ng qayta urinib ko'ring.")
        return
    await message.answer(apk_guard_text(u_data), reply_markup=apk_guard_kb(u_data, user_id), parse_mode="HTML")


@dp.callback_query(F.data == "toggle_apkguard")
async def toggle_apkguard_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    conn, st = await verify_business_connection(user_id, u_data)
    if st == "gone":
        await call.answer("⚠️ Bot Telegram Business orqali ulanmagan. Avval ruxsat bering.", show_alert=True)
        await show_chatctl_guide(call)
        return
    if u_data.get("apk_guard_active", False):
        u_data["apk_guard_active"] = False
        msg = "⭕️ APK qo'riqchi o'chirildi."
    else:
        _, msg = apk_try_activate(u_data)
    save_db(db)
    await call.answer(msg[:190], show_alert=True)
    await apk_refresh(call, user_id, u_data)


@dp.callback_query(F.data == "toggle_apkguard_s")
async def toggle_apkguard_settings_cb(call: types.CallbackQuery):
    """Soat sozlamalari ichidagi tugma."""
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    conn, st = await verify_business_connection(user_id, u_data)
    if st != "ok":
        await call.answer("⚠️ Bot Telegram Business orqali ulanmagan. Avval «APK qo'riqchi 🛡» bo'limidan ulang.", show_alert=True)
        return
    if u_data.get("apk_guard_active", False):
        u_data["apk_guard_active"] = False
        msg = "⭕️ APK qo'riqchi o'chirildi."
    else:
        _, msg = apk_try_activate(u_data)
    save_db(db)
    await call.answer(msg[:190], show_alert=True)
    text, kb = settings_panel(u_data)
    try:
        await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass


@dp.callback_query(F.data == "recheck_apkguard")
async def recheck_apkguard_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    conn, st = await verify_business_connection(user_id, u_data)
    if st == "gone":
        await call.answer("⚠️ Ulanish topilmadi. Sozlamalar → Telegram Business → Chatbots orqali botni qo'shing.", show_alert=True)
        await show_chatctl_guide(call)
        return
    if st == "error":
        await call.answer("❌ Tekshirib bo'lmadi, birozdan so'ng qayta urinib ko'ring.", show_alert=True)
        return
    rights = getattr(conn, "rights", None)
    can_del = bool(getattr(rights, "can_delete_all_messages", False)) if rights else False
    await call.answer(
        "✅ Ulanish joyida. " + ("O'chirish ruxsati bor." if can_del else
                                 "⚠️ «Xabarlarni o'chirish» ruxsati yo'q — faqat ogohlantirish ishlaydi."),
        show_alert=True)
    await apk_refresh(call, user_id, u_data)


@dp.callback_query(F.data == "apk_mode")
async def apk_mode_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    u_data["apk_mode"] = "warn" if u_data.get("apk_mode", "delete") == "delete" else "delete"
    save_db(db)
    await call.answer("🧹 Xavfli xabarlar o'chiriladi." if u_data["apk_mode"] == "delete" else "👁 Faqat ogohlantiriladi.")
    await apk_refresh(call, user_id, u_data)


@dp.callback_query(F.data.startswith("apkv:"))
async def apkview_cb(call: types.CallbackQuery):
    """'Nima bu?' — xavfli narsaning o'zi ochilmaydi, faqat ogohlantirish va sabablar ko'rsatiladi."""
    await call.answer()
    info = None
    try:
        info = apk_alerts.get(call.from_user.id, {}).get(int(call.data.split(":", 1)[1]))
    except Exception:
        pass
    extra = ""
    if info:
        extra = (
            f"👤 Yuborgan: <b>{esc(info['sender'])}</b> · 💬 {esc(info['chat_title'])}\n"
            f"🕒 {info['time']} · {'🧹 o‘chirilgan' if info['deleted'] else '👁 o‘chirilmagan'}\n"
            "🔎 Sabablar:\n" + "\n".join(f"• {esc(r)}" for r in info["reasons"][:6]) + "\n\n"
        )
    try:
        await call.message.answer(extra + APK_WARNING_TEXT, parse_mode="HTML")
    except Exception:
        pass


@dp.callback_query(F.data.startswith("apkt:"))
async def apk_trust_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    try:
        info = apk_alerts.get(user_id, {}).get(int(call.data.split(":", 1)[1]))
    except Exception:
        info = None
    if not info or not info.get("sender_id"):
        await call.answer("Bu odamni ro'yxatga qo'shib bo'lmadi.", show_alert=True)
        return
    trusted = u_data.setdefault("apk_trusted", {})
    trusted[str(info["sender_id"])] = info["sender"][:30]
    save_db(db)
    await call.answer(f"✅ {info['sender'][:30]} ishonchli ro'yxatga qo'shildi — endi uning xabarlari tekshirilmaydi.", show_alert=True)


@dp.callback_query(F.data == "apktr_list")
async def apk_trusted_list_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    trusted = u_data.get("apk_trusted") or {}
    rows = [[ibtn(f"❌ {name}", callback_data=f"apktrd:{uid}")] for uid, name in list(trusted.items())[:20]]
    rows.append([ibtn("🔙 Orqaga", callback_data="apk_back")])
    text = ("👥 <b>Ishonchli odamlar</b>\n━━━━━━━━━━━━━━━\nBularning xabarlari tekshirilmaydi. Olib tashlash uchun ❌ bosing."
            if trusted else "👥 Ishonchli odamlar ro'yxati bo'sh.\n\nXavf haqidagi xabarda «✅ Ishonchli odam» tugmasi orqali qo'shasiz.")
    try:
        await call.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML")
    except Exception:
        pass
    await call.answer()


@dp.callback_query(F.data.startswith("apktrd:"))
async def apk_trusted_del_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    (u_data.get("apk_trusted") or {}).pop(call.data.split(":", 1)[1], None)
    save_db(db)
    await apk_trusted_list_cb(call)


@dp.callback_query(F.data == "apk_back")
async def apk_back_cb(call: types.CallbackQuery):
    await call.answer()
    await apk_refresh(call, call.from_user.id, get_user_data(call.from_user.id))


@dp.callback_query(F.data == "apkshare")
async def apk_share_cb(call: types.CallbackQuery):
    await call.answer()
    me = await bot.get_me()
    link = f"https://t.me/{me.username}"
    text = (
        "⚠️ DIQQAT! Telegramda yangi firibgarlik tarqalmoqda:\n"
        "• «Menga ovoz bering» deb rasm va havola yuboradilar\n"
        "• .apk fayl yuborib «ilovani o'rnating» deydilar\n"
        "• «Kodni ayting» deb SMS kod so'raydilar\n"
        "Bularni OCHMANG — kartangizdagi pul va shaxsiy ma'lumotlaringiz o'g'irlanadi!\n\n"
        f"🛡 Bunday xabarlarni bot o'zi to'sadi: {link} (APK qo'riqchi, 1 kun bepul)"
    )
    url = "https://t.me/share/url?url=" + quote(link) + "&text=" + quote(text)
    await call.message.answer(
        "📣 Yaqinlaringiz ham firibgarlarga tushmasligi uchun ogohlantirishni yuboring 👇",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[ibtn("📤 Do'stlarga yuborish", url=url, style="success")]]))


def quarantine_kb(u_data):
    rows = []
    for e in (u_data.get("apk_quarantine") or [])[-15:][::-1]:
        icon = KIND_LABEL.get(e["kind"], "📦").split()[0]
        rows.append([ibtn(f"{icon} {e['time']} — {e['title']}"[:60], callback_data=f"apkq:{e['id']}")])
    if rows:
        rows.append([ibtn("🧹 Hammasini tozalash", callback_data="apkq_clear", style="danger")])
    rows.append([ibtn("🔙 Orqaga", callback_data="apk_back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.callback_query(F.data == "apkq_list")
async def apkq_list_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    n = len(u_data.get("apk_quarantine") or [])
    text = ("☣️ <b>KARANTIN</b> ☣️\n━━━━━━━━━━━━━━━\n"
            + (f"Hakerlar yuborgan va men o'chirgan <b>{n} ta</b> narsa shu yerda saqlanadi (dalil sifatida).\n\n"
               "Bosib ko'rsangiz, u sizga <b>faqat katta ogohlantirish bilan</b> ko'rsatiladi.\n"
               "❌ Hech qachon ochmang va o'rnatmang!" if n else "Hozircha bo'sh — hech qanday xavfli narsa o'chirilmagan. 🎉"))
    try:
        await call.message.edit_text(text, reply_markup=quarantine_kb(u_data), parse_mode="HTML")
    except Exception:
        pass
    await call.answer()


@dp.callback_query(F.data.startswith("apkq:"))
async def apkq_open_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    try:
        qid = int(call.data.split(":", 1)[1])
    except Exception:
        await call.answer()
        return
    entry = next((e for e in (u_data.get("apk_quarantine") or []) if e.get("id") == qid), None)
    if not entry:
        await call.answer("Bu yozuv topilmadi.", show_alert=True)
        return
    await call.answer("⚠️ Ehtiyot bo'ling! Ochmang!", show_alert=False)
    try:
        await quarantine_send(call.from_user.id, entry)
    except Exception as e:
        await call.message.answer("⚠️ Faylni qayta ko'rsatib bo'lmadi (Telegram uni o'chirib yuborgan bo'lishi mumkin).")
        print("Karantin ochishda xato:", e)


@dp.callback_query(F.data == "apkq_clear")
async def apkq_clear_cb(call: types.CallbackQuery):
    await call.answer()
    try:
        await call.message.edit_text(
            "🧹 Karantindagi hamma yozuvlar o'chiriladi (dalillar yo'qoladi). Rostdan ham tozalaymizmi?",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                ibtn("✅ Ha, tozala", callback_data="apkq_clear_yes", style="danger"),
                ibtn("❌ Yo'q", callback_data="apkq_list")]]))
    except Exception:
        pass


@dp.callback_query(F.data == "apkq_clear_yes")
async def apkq_clear_yes_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    u_data["apk_quarantine"] = []
    save_db(db)
    await apkq_list_cb(call)


APKG_SCENARIOS = [
    ("🎁 Tabriklaymiz! Siz Telegram Premium yutdingiz. Olish uchun: t.me/premium_sovga_bot?start=77", True,
     "Notanish bot orqali «yutuq» — klassik aldov. Bot sizdan telefon raqam va SMS kod so'raydi."),
    ("Assalomu alaykum, ertaga soat 10 da uchrashamiz, kelasizmi?", False,
     "Oddiy xabar: havola ham, fayl ham, pul yoki kod so'rash ham yo'q."),
    ("Salom, men bankdan. Kartangizga ruxsatsiz kirishdi. Bloklash uchun SMS kodni ayting.", True,
     "Haqiqiy bank SMS kodni HECH QACHON so'ramaydi. Kodni aytsangiz, hisobingiz bo'shaydi."),
    ("Qizimga ovoz bering iltimos 🙏 https://openbudget-uz.xyz/vote/55", True,
     "Haqiqiy sayt faqat openbudget.uz. «openbudget-uz.xyz» — soxta, telefon raqamingizni o'g'irlaydi."),
    ("Onajon, bozordan non olib kelaymi?", False, "Oddiy oilaviy xabar."),
    ("Do'stim, to'y rasmlari shu yerda. O'rnatib ko'r: Tuy_foto.apk", True,
     "Rasm .apk bo'lmaydi! .apk — ilova o'rnatuvchi. Ochsangiz, telefoningiz hakerlar qo'liga o'tadi."),
    ("Hurmatli foydalanuvchi, akkauntingiz 24 soatda bloklanadi! Tasdiqlash: bit.ly/tg-verify", True,
     "Qo'rqitish + qisqartirilgan havola = fishing. Telegram bunday xabar yubormaydi."),
    ("Mana ertangi dars jadvali (hisobot.pdf)", False,
     "Oddiy PDF hujjat, tanish odamdan va hech narsa so'ralmayapti. (Baribir notanishdan kelsa ehtiyot bo'ling.)"),
    ("Sizga pul o'tkazaman. Karta raqamingiz va orqasidagi CVV kodni yuboring.", True,
     "Pul qabul qilish uchun faqat karta raqami yetadi. CVV so'rashsa — bu o'g'rilik."),
    ("Ish taklifi! Kuniga 500 000 so'm, faqat anketa to'ldiring: cutt.ly/ish-uz", True,
     "Oson katta pul + qisqa havola — aldov. Ular oldindan «to'lov» so'rab, pulingizni olib qochadi."),
    ("Konkurs! 1-o'rin uchun ovoz yetmayapti, bosing: t.me/ovoz_uz_bot?start=1", True,
     "Bot havolasi orqali «ovoz» — telefon raqamingiz va SMS kodni olish uchun tuzoq."),
    ("Karta raqamim shu: 8600 12** **** 3456. Pulni shunga tashlab qo'ying, rahmat!", False,
     "O'z karta raqamini yozish xavfsiz — pul faqat unga KIRADI. Xavfli narsa — SMS kod, CVV va parol."),
    ("Kechirasiz, men sizga adashib kod yubordim. Telegramdan kelgan kodni aytib yuboring 🙏", True,
     "Bu — akkauntingizni o'g'irlash usuli. Telegram kodini hech kimga aytmang, hatto tanishga ham."),
    ("Sinfdoshlar guruhi uchun rasm yubordim, ko'rib qo'ying 😊", False,
     "Fayl yoki havola yo'q, hech narsa so'ralmayapti — oddiy xabar."),
]
apkg_sessions = {}


def apkg_rank(xp):
    for lim, name in ((7, "🐣 Yangi boshlovchi"), (21, "🥉 Ehtiyotkor"), (49, "🥈 Zukko"), (105, "🥇 Firibgar ovchisi")):
        if xp < lim:
            return name, lim
    return "👑 Temir qalqon", None


def apkg_intro_text(u_data):
    xp = u_data.get("apk_xp", 0)
    rank, lim = apkg_rank(xp)
    nxt = f"\n📈 Keyingi darajagacha: <b>{lim - xp} XP</b>" if lim else "\n🏆 Siz eng yuqori darajadasiz!"
    return (
        "🎯 <b>FIRIBGARNI TOP!</b> 🎯\n━━━━━━━━━━━━━━━\n"
        "Sizga 5 ta xabar ko'rsataman. Qaysi biri <b>firibgarlik</b>, qaysi biri <b>oddiy</b> — toping!\n"
        "Har to'g'ri javob +1 XP, 5/5 bo'lsa +2 bonus (bitta o'yinda ko'pi bilan 7 XP).\n\n"
        f"🎖 Darajangiz: <b>{rank}</b>\n⭐️ XP: <b>{xp}</b>{nxt}\n"
        f"🎮 O'yinlar: <b>{u_data.get('apk_games', 0)}</b> · Eng yaxshi natija: <b>{u_data.get('apk_best', 0)}/5</b>\n\n"
        "💡 Bu o'yin sizni va oilangizni haqiqiy hakerlardan himoya qilishni o'rgatadi.\n\n"
        "🏆 <b>HAFTALIK MUSOBAQA</b> — TOP-1 ⭐️ Premium, TOP-2 ✨ Plus, TOP-3…5 ⏰ Standard: <b>15 kun BEPUL!</b>\n"
        f"📊 Shu haftadagi XP: <b>{u_data.get('apk_sxp', 0) if u_data.get('apk_season') == season_id() else 0}</b> · "
        f"⏳ Hafta tugashiga: <b>{season_left_text()}</b>\n"
        f"ℹ️ Bitta odamga kuniga ko'pi bilan <b>{APKG_DAILY_XP} XP</b> beriladi, sovrin uchun kamida {APKG_MIN_XP} XP kerak."
    )


APKG_INTRO_KB = InlineKeyboardMarkup(inline_keyboard=[
    [ibtn("▶️ O'yinni boshlash", callback_data="apkg_go", style="success")],
    [ibtn("🏆 TOP-5 himoyachilar", callback_data="apkg_top", style="primary")],
])


@dp.message(F.text == "Firibgarni top 🎯")
async def apkg_menu_btn(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(apkg_intro_text(get_user_data(message.from_user.id)), reply_markup=APKG_INTRO_KB, parse_mode="HTML")


@dp.callback_query(F.data == "apkg_intro")
async def apkg_intro_cb(call: types.CallbackQuery):
    await call.answer()
    await call.message.answer(apkg_intro_text(get_user_data(call.from_user.id)), reply_markup=APKG_INTRO_KB, parse_mode="HTML")


def apkg_question(sess):
    txt = APKG_SCENARIOS[sess["q"][sess["i"]]][0]
    return (f"🎯 <b>Firibgarni top</b> — {sess['i'] + 1}/5\n━━━━━━━━━━━━━━━\n"
            f"📩 Sizga shu xabar keldi:\n\n<blockquote>{esc(txt)}</blockquote>\n\n<b>Bu nima?</b>")


APKG_ANSWER_KB = InlineKeyboardMarkup(inline_keyboard=[[
    ibtn("✅ Oddiy xabar", callback_data="apkg:s", style="success"),
    ibtn("🚨 Firibgarlik", callback_data="apkg:x", style="danger")]])


@dp.callback_query(F.data == "apkg_go")
async def apkg_go_cb(call: types.CallbackQuery):
    import random as _rnd
    await call.answer()
    sess = {"q": _rnd.sample(range(len(APKG_SCENARIOS)), 5), "i": 0, "score": 0, "answered": False}
    apkg_sessions[call.from_user.id] = sess
    try:
        await call.message.edit_text(apkg_question(sess), reply_markup=APKG_ANSWER_KB, parse_mode="HTML")
    except Exception:
        await call.message.answer(apkg_question(sess), reply_markup=APKG_ANSWER_KB, parse_mode="HTML")


@dp.callback_query(F.data.in_({"apkg:s", "apkg:x"}))
async def apkg_answer_cb(call: types.CallbackQuery):
    sess = apkg_sessions.get(call.from_user.id)
    if not sess:
        await call.answer("O'yin eskirgan. Qaytadan boshlang.", show_alert=True)
        return
    if sess["answered"]:
        await call.answer()
        return
    sess["answered"] = True
    _, scam, why = APKG_SCENARIOS[sess["q"][sess["i"]]]
    correct = (call.data == "apkg:x") == scam
    sess["score"] += 1 if correct else 0
    last = sess["i"] == 4
    verdict = ("✅ <b>To'g'ri!</b>" if correct else "❌ <b>Xato!</b>") + \
              (" Bu <b>FIRIBGARLIK</b> edi 🚨" if scam else " Bu <b>oddiy xabar</b> edi ✅")
    await call.answer("To'g'ri! 🎉" if correct else "Xato 😬")
    try:
        await call.message.edit_text(
            f"{apkg_question(sess).rsplit(chr(10) + chr(10) + '<b>Bu nima?</b>', 1)[0]}\n\n{verdict}\n💡 {esc(why)}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                ibtn("🏁 Natijani ko'rish" if last else "➡️ Keyingisi", callback_data="apkg:n", style="primary")]]),
            parse_mode="HTML")
    except Exception:
        pass


@dp.callback_query(F.data == "apkg:n")
async def apkg_next_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    sess = apkg_sessions.get(user_id)
    if not sess or not sess["answered"]:
        await call.answer()
        return
    await call.answer()
    if sess["i"] < 4:
        sess["i"] += 1
        sess["answered"] = False
        try:
            await call.message.edit_text(apkg_question(sess), reply_markup=APKG_ANSWER_KB, parse_mode="HTML")
        except Exception:
            pass
        return
    await apkg_finalize()
    u_data = get_user_data(user_id)
    score = sess["score"]
    base_gain = score + (2 if score == 5 else 0)
    today = apk_now().strftime("%Y-%m-%d")
    if u_data.get("apk_day") != today:
        u_data["apk_day"], u_data["apk_day_xp"] = today, 0
    gained = max(0, min(base_gain, APKG_DAILY_XP - u_data.get("apk_day_xp", 0)))
    u_data["apk_day_xp"] = u_data.get("apk_day_xp", 0) + gained
    sid = season_id()
    if u_data.get("apk_season") != sid:
        u_data["apk_season"], u_data["apk_sxp"] = sid, 0
    u_data["apk_xp"] = u_data.get("apk_xp", 0) + gained
    u_data["apk_sxp"] = u_data.get("apk_sxp", 0) + gained
    if gained:
        u_data["apk_sxp_t"] = time.time()
    u_data["apk_games"] = u_data.get("apk_games", 0) + 1
    u_data["apk_best"] = max(u_data.get("apk_best", 0), score)
    save_db(db)
    apkg_sessions.pop(user_id, None)
    rank, _ = apkg_rank(u_data["apk_xp"])
    comment = {5: "Hakerlar sizdan qo'rqadi! 😎🛡", 4: "Deyarli mukammal! Hakerga yutqazmaysiz 💪",
               3: "Yomon emas, lekin ehtiyot bo'lib yuring 🙂", 2: "Hakerlar sizni yaxshi ko'rishi mumkin 😅",
               1: "Ehtiyot bo'ling — avval o'ylab, keyin bosing! ⚠️", 0: "Eh! APK qo'riqchini yoqib qo'ying 😄🛡"}[score]
    me = await bot.get_me()
    link = f"https://t.me/{me.username}"
    share_text = (f"🎯 Men «Firibgarni top» o'yinida {score}/5 natija oldim va «{rank}» darajasiga chiqdim! "
                  "Sen hakerdan qochib qutula olasanmi? 😏")
    url = "https://t.me/share/url?url=" + quote(link) + "&text=" + quote(share_text)
    try:
        await call.message.edit_text(
            f"🏁 <b>NATIJA: {score}/5</b>  {'⭐️' * score}{'▫️' * (5 - score)}\n━━━━━━━━━━━━━━━\n"
            f"{comment}\n\n"
            + (f"➕ <b>+{gained} XP</b> (jami: {u_data['apk_xp']}) · 🏆 shu hafta: <b>{u_data['apk_sxp']}</b>"
               if gained else f"⏳ Bugungi {APKG_DAILY_XP} XP limiti tugadi — o'ynashingiz mumkin, XP ertaga yoziladi.")
            + f"\n🎖 Daraja: <b>{rank}</b>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [ibtn("🔁 Yana o'ynash", callback_data="apkg_go", style="success")],
                [ibtn("📤 Do'stlarga yuborish", url=url, style="primary"), ibtn("🏆 TOP-5", callback_data="apkg_top")]]),
            parse_mode="HTML")
    except Exception:
        pass


APKG_DAILY_XP = 7
APKG_MIN_XP = 10
APKG_PRIZES = [("Premium", 15), ("Plus", 15), ("Standard", 15), ("Standard", 15), ("Standard", 15)]
_apkg_final_done = set()


def season_id(dt=None):
    y, w, _ = (dt or apk_now()).isocalendar()
    return f"{y}-W{w:02d}"


def season_left_text():
    now = apk_now()
    nxt = (now + timedelta(days=7 - now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return fmt_dur((nxt - now).total_seconds())


async def apkg_award(uid, v, place, plan, days, season):
    """G'olibga tarifni sovg'a qiladi (hech qachon pasaytirmaydi, yaxshiroq tarifi bo'lsa muddatini uzaytiradi)."""
    now = apk_now()
    fmt = "%Y-%m-%d %H:%M:%S"
    cur = get_active_paid_plan(v)
    if cur and PLAN_RANK.get(cur[0], 0) >= PLAN_RANK[plan]:
        v["plan_expire"] = (cur[2] + timedelta(days=days)).strftime(fmt)
        gift = f"{PLAN_TITLES.get(cur[0], cur[0])} tarifingiz <b>+{days} kunga</b> uzaytirildi"
    else:
        exp = now + timedelta(days=days)
        if cur and cur[2] > exp:
            exp = cur[2]
        v["plan"], v["plan_start"], v["plan_expire"] = plan, now.strftime(fmt), exp.strftime(fmt)
        gift = f"{PLAN_TITLES[plan]} tarifi <b>{days} kunga BEPUL</b> berildi"
    v["apk_prize_season"] = season
    save_db(db)
    medal = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"][place - 1]
    try:
        await bot.send_message(
            uid,
            f"🏆🎉 <b>TABRIKLAYMIZ!</b> 🎉🏆\n━━━━━━━━━━━━━━━\n"
            f"Shaxmat/Shashka haftalik musobaqasida {medal} <b>{place}-o'rin</b> — <b>{v.get('g_pts', 0)} ball</b>!\n\n"
            f"🎁 {gift}.\n\nKeyingi haftada ham qatnashing — yana yutib oling! 🚀",
            parse_mode="HTML")
    except Exception as e:
        print(f"Sovrin xabari yuborilmadi ({uid}):", e)


async def apkg_finalize():
    """O'tgan hafta «Stack» TOP-5 ga sovrinlarni topshiradi (qayta chaqirilsa ham ikki marta bermaydi)."""
    prev = season_id(apk_now() - timedelta(days=7))
    if prev in _apkg_final_done:
        return
    rows = [(uid, v) for uid, v in list(db.items())
            if isinstance(v, dict) and v.get("g_season") == prev and v.get("g_pts", 0) >= APKG_MIN_XP]
    rows.sort(key=lambda x: (-x[1].get("g_pts", 0), x[1].get("g_t", 0)))
    for place, (uid, v) in enumerate(rows[:5], start=1):
        if v.get("apk_prize_season") == prev:
            continue
        plan, days = APKG_PRIZES[place - 1]
        try:
            await apkg_award(int(uid), v, place, plan, days, prev)
        except Exception as e:
            print("Sovrin topshirishda xato:", e)
    _apkg_final_done.add(prev)


MAIN_LOOP = None


def _verify_init(init_data):
    """Telegram Mini App initData imzosini tekshiradi. To'g'ri bo'lsa — foydalanuvchi (dict), aks holda None."""
    from urllib.parse import parse_qsl
    import hmac
    try:
        pairs = dict(parse_qsl(init_data or "", keep_blank_values=True))
        h = pairs.pop("hash", "")
        dcs = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        if not h or not hmac.compare_digest(hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest(), h):
            return None
        if time.time() - int(pairs.get("auth_date", 0)) > 86400:
            return None
        user = json.loads(pairs.get("user", "{}"))
        return user if user.get("id") else None
    except Exception:
        return None


def _add_points(uid, pts, name=None):
    """Haftalik ballga qo'shadi (kunlik chegara bilan). Haqiqatda qo'shilgan ballni qaytaradi."""
    if pts <= 0:
        return 0
    u = get_user_data(uid)
    sid, today = season_id(), apk_now().strftime("%Y%m%d")
    if u.get("g_season") != sid:
        u["g_season"], u["g_pts"] = sid, 0
    if u.get("g_pday") != today:
        u["g_pday"], u["g_pday_n"] = today, 0
    pts = max(0, min(pts, GAME_DAILY_CAP - u.get("g_pday_n", 0)))
    if not pts:
        return 0
    u["g_pday_n"] += pts
    u["g_pts"] = u.get("g_pts", 0) + pts
    u["g_t"] = time.time()
    if name:
        u["g_name"] = name[:14]
    save_db(db)
    return pts


def _game_board(uid=None):
    sid = season_id()
    rows = [(k, v) for k, v in db.items() if isinstance(v, dict) and v.get("g_season") == sid and v.get("g_pts", 0) > 0]
    rows.sort(key=lambda x: (-x[1].get("g_pts", 0), x[1].get("g_t", 0)))
    top = [{"name": v.get("g_name") or ("…" + str(k)[-4:]), "score": v["g_pts"], "me": str(k) == str(uid)} for k, v in rows[:5]]
    pos = next((i + 1 for i, (k, _) in enumerate(rows) if str(k) == str(uid)), None)
    me = db.get(str(uid), {}) if uid else {}
    return {"top": top, "rank": pos, "best": me.get("g_pts", 0) if me.get("g_season") == sid else 0,
            "left": season_left_text(), "min": APKG_MIN_XP}


async def game_top(init_data):
    user = _verify_init(init_data)
    return {"ok": bool(user), **_game_board(user["id"] if user else None)}


GAME_BOT_PTS = {1: 1, 2: 2, 3: 4, 4: 7}
GAME_WIN_PTS, GAME_DRAW_PTS, GAME_DAILY_CAP = 8, 3, 40
PVP_TC = {"3+0": (180000, 0), "5+0": (300000, 0), "10+0": (600000, 0), "15+10": (900000, 10000)}
PVP_ROOMS, BOT_GAMES, PVP_PAIR = {}, {}, {}


def _auth(body):
    return _verify_init(body.get("initData", ""))


async def bot_start(body):
    user = _auth(body)
    if not user:
        return {"ok": False, "error": "auth"}
    now = time.time()
    for k in [k for k, v in BOT_GAMES.items() if now - v[1] > 7200]:
        del BOT_GAMES[k]
    import secrets
    gid = secrets.token_hex(6)
    BOT_GAMES[gid] = [user["id"], now, False]
    return {"ok": True, "gid": gid}


async def bot_finish(body):
    user = _auth(body)
    g = BOT_GAMES.get(str(body.get("gid", "")))
    if not user or not g or g[0] != user["id"] or g[2]:
        return {"ok": False, "error": "auth"}
    try:
        level, plies = int(body.get("level", 1)), int(body.get("plies", 0))
    except Exception:
        return {"ok": False, "error": "bad"}
    g[2] = True
    res = body.get("result")
    if time.time() - g[1] < 45 or plies < 10 or level not in GAME_BOT_PTS:
        return {"ok": False, "error": "short"}
    pts = GAME_BOT_PTS[level] if res == "win" else (GAME_BOT_PTS[level] // 2 if res == "draw" else 0)
    got = _add_points(user["id"], pts, user.get("first_name") or "O'yinchi")
    return {"ok": True, "pts": got, **_game_board(user["id"])}


def _view(r, uid):
    clock = dict(r["clock"])
    if r["status"] == "play":
        clock[r["turn"]] = max(0, clock[r["turn"]] - (time.time() * 1000 - r["t_last"]))
    col = "w" if r["w"] == uid else ("b" if r["b"] == uid else None)
    return {"ok": True, "room": r["id"], "status": r["status"], "color": col, "turn": r["turn"], "moves": r["moves"],
            "clock": clock, "names": r["names"], "result": r["result"], "reason": r["reason"], "game": r["game"],
            "mypts": r["pts"].get(str(uid), 0), "code": r.get("code")}


def _room_end(r, winner, reason):
    if r["status"] == "end":
        return
    r["status"], r["result"], r["reason"], r["end_t"] = "end", winner, reason, time.time()
    if len(r["moves"]) < 8 or not r["w"] or not r["b"]:
        return
    key = (tuple(sorted((r["w"], r["b"]))), apk_now().strftime("%Y%m%d"))
    PVP_PAIR[key] = PVP_PAIR.get(key, 0) + 1
    if PVP_PAIR[key] > 3:
        return
    for col in "wb":
        pts = GAME_DRAW_PTS if winner == "draw" else (GAME_WIN_PTS if winner == col else 0)
        if pts:
            r["pts"][str(r[col])] = _add_points(r[col], pts, r["names"].get(col))


def _room_tick(r):
    if r["status"] == "play" and r["clock"][r["turn"]] - (time.time() * 1000 - r["t_last"]) <= 0:
        _room_end(r, "b" if r["turn"] == "w" else "w", "timeout")


async def pvp_find(body):
    out = await _pvp_find(body)
    if out.get("ok"):
        try:
            out["bot"] = (await bot_tag()).lstrip("@")
        except Exception:
            out["bot"] = ""
    return out


async def _pvp_find(body):
    import random
    user = _auth(body)
    code, private = str(body.get("code") or "").strip().upper(), bool(body.get("private"))
    game, tc = body.get("game"), body.get("tc")
    if not user or (not code and (game not in ("chess", "dr") or tc not in PVP_TC)):
        return {"ok": False, "error": "auth"}
    uid, now = user["id"], time.time()
    name = (user.get("first_name") or "O'yinchi")[:14]
    for k in [k for k, r in PVP_ROOMS.items() if now - r["created"] > 14400 or (
            r["status"] == "wait" and now - max(r["seen"].values() or [0]) > (900 if r.get("private") else 30))]:
        del PVP_ROOMS[k]
    if code or private:
        for k in [k for k, r in PVP_ROOMS.items() if r["status"] == "wait" and r["creator"] == uid]:
            del PVP_ROOMS[k]
    if code:
        for r in PVP_ROOMS.values():
            if r.get("code") == code and r["status"] == "wait" and uid != r["creator"]:
                slot = "b" if r["w"] else "w"
                r[slot], r["names"][slot], r["status"], r["t_last"] = uid, name, "play", now * 1000
                r["seen"][uid] = now
                return _view(r, uid)
        return {"ok": False, "error": "code"}
    for r in PVP_ROOMS.values():
        if uid in (r["w"], r["b"]) and r["status"] in ("wait", "play"):
            _room_tick(r)
            if r["status"] in ("wait", "play"):
                r["seen"][uid] = now
                return _view(r, uid)
    for r in PVP_ROOMS.values():
        if (r["status"] == "wait" and not r.get("private") and r["game"] == game and r["tc"] == tc and uid not in (r["w"], r["b"])
                and now - r["seen"].get(r["creator"], 0) < 8):
            slot = "b" if r["w"] else "w"
            r[slot], r["names"][slot], r["status"], r["t_last"] = uid, name, "play", now * 1000
            r["seen"][uid] = now
            return _view(r, uid)
    import secrets
    col = random.choice("wb")
    base, inc = PVP_TC[tc]
    rid = secrets.token_hex(5)
    PVP_ROOMS[rid] = {"id": rid, "game": game, "tc": tc, "w": uid if col == "w" else None, "b": uid if col == "b" else None,
                      "names": {col: name}, "moves": [], "turn": "w", "clock": {"w": base, "b": base}, "inc": inc,
                      "t_last": now * 1000, "status": "wait", "result": None, "reason": None, "created": now,
                      "creator": uid, "seen": {uid: now}, "pts": {}, "private": private,
                      "code": "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(5)) if private else None}
    return _view(PVP_ROOMS[rid], uid)


async def pvp_state(body):
    user, r = _auth(body), PVP_ROOMS.get(str(body.get("room", "")))
    if not user or not r or user["id"] not in (r["w"], r["b"]):
        return {"ok": False, "error": "room"}
    r["seen"][user["id"]] = time.time()
    _room_tick(r)
    return _view(r, user["id"])


async def pvp_move(body):
    user, r = _auth(body), PVP_ROOMS.get(str(body.get("room", "")))
    if not user or not r or user["id"] not in (r["w"], r["b"]):
        return {"ok": False, "error": "room"}
    uid = user["id"]
    _room_tick(r)
    col = "w" if r["w"] == uid else "b"
    mv = body.get("move")
    if r["status"] != "play" or col != r["turn"] or not isinstance(mv, list) or len(json.dumps(mv)) > 800:
        return {**_view(r, uid), "ok": r["status"] == "end", "error": "turn"}
    now = time.time() * 1000
    r["clock"][col] = r["clock"][col] - (now - r["t_last"]) + r["inc"]
    r["t_last"] = now
    r["moves"].append(mv)
    r["turn"] = "b" if col == "w" else "w"
    return _view(r, uid)


async def pvp_end(body):
    user, r = _auth(body), PVP_ROOMS.get(str(body.get("room", "")))
    if not user or not r or user["id"] not in (r["w"], r["b"]):
        return {"ok": False, "error": "room"}
    uid = user["id"]
    col = "w" if r["w"] == uid else "b"
    other, res = ("b" if col == "w" else "w"), body.get("result")
    _room_tick(r)
    if r["status"] == "play":
        if res == "resign":
            _room_end(r, other, "resign")
        elif res == "mate" and r["turn"] != col and r["moves"]:
            _room_end(r, col, "mate")
        elif res == "draw" and r["turn"] != col and r["moves"]:
            _room_end(r, "draw", "draw")
        elif res == "cheat":
            _room_end(r, col, "cheat")
    return _view(r, uid)


async def pvp_cancel(body):
    user, r = _auth(body), PVP_ROOMS.get(str(body.get("room", "")))
    if user and r and r["status"] == "wait" and r["creator"] == user["id"]:
        del PVP_ROOMS[r["id"]]
    return {"ok": True}


async def api_tool(body):
    """Mini App'dagi xizmat tugmasi: tegishli xizmatni foydalanuvchining chatida ochadi."""
    user = _auth(body)
    fn = {"wheel": wheel_menu, "qr": qr_menu, "tr": tr_menu, "ai": ai_menu, "hw": hw_menu, "check": apk_check_start,
          "rem": rem_menu, "brief": brief_menu}.get(str(body.get("tool", "")))
    if not user or not fn:
        return {"ok": False}
    from aiogram.fsm.storage.base import StorageKey
    uid = user["id"]
    msg = types.Message(message_id=0, date=datetime.now(), chat=types.Chat(id=uid, type="private"),
                        from_user=types.User(id=uid, is_bot=False, first_name=user.get("first_name") or "U")).as_(bot)
    state = FSMContext(storage=dp.fsm.storage, key=StorageKey(bot_id=bot.id, chat_id=uid, user_id=uid))
    await state.clear()
    await fn(msg, state)
    return {"ok": True}


API_ROUTES = {"/api/tool": api_tool, "/api/bot/start": bot_start, "/api/bot/finish": bot_finish, "/api/pvp/find": pvp_find, "/api/pvp/state": pvp_state,
              "/api/pvp/move": pvp_move, "/api/pvp/end": pvp_end, "/api/pvp/cancel": pvp_cancel}


@dp.callback_query(F.data == "apkg_top")
async def apkg_top_cb(call: types.CallbackQuery):
    await call.answer()
    sid = season_id()
    rows = [(uid, v) for uid, v in db.items() if isinstance(v, dict) and v.get("apk_season") == sid and v.get("apk_sxp", 0) > 0]
    rows.sort(key=lambda x: (-x[1].get("apk_sxp", 0), x[1].get("apk_sxp_t", 0)))
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
    prize_txt = ["⭐️ Premium", "✨ Plus", "⏰ Standard", "⏰ Standard", "⏰ Standard"]
    me_id = str(call.from_user.id)
    lines = [f"{medals[i]} ID …{str(uid)[-4:]} — <b>{v['apk_sxp']} XP</b> → {prize_txt[i]} (15 kun)" + (" 👈 siz" if str(uid) == me_id else "")
             for i, (uid, v) in enumerate(rows[:5])]
    pos = next((i + 1 for i, (uid, _) in enumerate(rows) if str(uid) == me_id), None)
    text = ("🏆 <b>HAFTALIK TOP-5</b>\n━━━━━━━━━━━━━━━\n" + ("\n".join(lines) if lines else "Bu hafta hali hech kim o'ynamagan — birinchi bo'ling! 🚀")
            + (f"\n\n📍 Sizning o'rningiz: <b>{pos}</b>" if pos else "\n\n📍 Reytingga kirish uchun o'yin o'ynang.")
            + f"\n⏳ Hafta tugashiga: <b>{season_left_text()}</b>\n🎁 G'oliblar sovrini hafta tugagach avtomatik beriladi.")
    await call.message.answer(text, reply_markup=APKG_INTRO_KB, parse_mode="HTML")


_brief_cache = {}
BRIEF_PRAYER_NAMES = {"bomdod": "Bomdod", "quyosh": "Quyosh", "peshin": "Peshin", "asr": "Asr", "shom": "Shom", "xufton": "Xufton"}


async def _cached_json(key, url, ttl=1800):
    ent = _brief_cache.get(key)
    if ent and time.time() - ent[0] < ttl:
        return ent[1]
    async with aiohttp.ClientSession() as session:
        data = await _http_get(session, url, as_json=True)
    _brief_cache[key] = (time.time(), data)
    return data


def weather_desc(code):
    if code == 0:
        return "☀️", "Ochiq osmon"
    if code in (1, 2):
        return "🌤", "Asosan ochiq"
    if code == 3:
        return "☁️", "Bulutli"
    if code in (45, 48):
        return "🌫", "Tuman"
    if 51 <= code <= 57:
        return "🌦", "Mayda yomg'ir"
    if 61 <= code <= 67 or 80 <= code <= 82:
        return "🌧", "Yomg'ir"
    if 71 <= code <= 77 or code in (85, 86):
        return "❄️", "Qor"
    if code >= 95:
        return "⛈", "Momaqaldiroq"
    return "🌡", "Ob-havo"


async def brief_weather(lat, lon):
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
           "&current=temperature_2m,weather_code"
           "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
           "&timezone=Asia%2FTashkent&forecast_days=1")
    d = await _cached_json(f"w:{lat},{lon}", url)
    cur, day = d["current"], d["daily"]
    t, code = round(cur["temperature_2m"]), int(cur["weather_code"])
    tmax, tmin = round(day["temperature_2m_max"][0]), round(day["temperature_2m_min"][0])
    pr = (day.get("precipitation_probability_max") or [None])[0]
    emoji, name = weather_desc(code)
    line = f"{emoji} <b>{t}°C</b>, {name}\n🌡 Bugun: {tmin}° … {tmax}°"
    if pr is not None:
        line += f" · 🌧 yog'ingarchilik {pr}%"
    tips = []
    if (pr is not None and pr >= 50) or 51 <= code <= 67 or 80 <= code <= 82 or code >= 95:
        tips.append("☂️ Soyabon oling")
    if tmax >= 35:
        tips.append("💧 Ko'proq suv iching, tush payti quyoshdan saqlaning")
    if tmin <= 0:
        tips.append("🧣 Issiq kiyining, ko'cha sirpanchiq bo'lishi mumkin")
    return line + ("\n" + " · ".join(tips) if tips else "")


async def brief_rates():
    data = await _cached_json("cbu", "https://cbu.uz/uz/arkhiv-kursov-valyut/json/", ttl=3600)
    want = {"USD": "💵", "EUR": "💶", "RUB": "🇷🇺"}
    out = []
    for ccy in ("USD", "EUR", "RUB"):
        for it in data:
            if it.get("Ccy") == ccy:
                rate, diff = float(it["Rate"]), float(it.get("Diff") or 0)
                arrow = "🔺" if diff > 0 else ("🔻" if diff < 0 else "▫️")
                out.append(f"{want[ccy]} 1 {ccy} = <b>{rate:,.0f}</b> so'm {arrow} {abs(diff):.1f}".replace(",", " "))
                break
    if not out:
        raise RuntimeError("kurs topilmadi")
    return "\n".join(out) + "\n<i>(O'zbekiston Markaziy banki kursi)</i>"


def brief_prayer(city):
    now = datetime.now(TASHKENT_TZ)
    t = get_prayer_times(now.date(), city)
    times = " · ".join(f"{BRIEF_PRAYER_NAMES[k]} <b>{t[k].strftime('%H:%M')}</b>" for k in PRAYER_KEYS)
    try:
        cur = prayer_line(now, city)
    except Exception:
        cur = ""
    return times + (f"\n{cur}" if cur else "")


async def build_brief(u_data):
    now = datetime.now(TASHKENT_TZ)
    city = city_of(u_data)
    cname, lat, lon = NAMOZ_CITIES[city][0], NAMOZ_CITIES[city][1], NAMOZ_CITIES[city][2]
    greet = "Xayrli tong" if now.hour < 11 else ("Xayrli kun" if now.hour < 18 else "Xayrli kech")
    blocks = [f"☀️ <b>{greet}!</b>\n📅 {DAYS_OF_WEEK_UZ[now.weekday()].capitalize()}, {now.strftime('%d.%m.%Y')} · 📍 {esc(cname)}"]
    try:
        blocks.append("🌤 <b>Ob-havo</b>\n" + await brief_weather(lat, lon))
    except Exception as e:
        print("Brifing ob-havo xatosi:", e)
        blocks.append("🌤 <b>Ob-havo</b>\nHozircha olinmadi.")
    try:
        blocks.append("💱 <b>Valyuta kursi</b>\n" + await brief_rates())
    except Exception as e:
        print("Brifing kurs xatosi:", e)
        blocks.append("💱 <b>Valyuta kursi</b>\nHozircha olinmadi.")
    try:
        blocks.append("🕌 <b>Namoz vaqtlari</b>\n" + brief_prayer(city))
    except Exception as e:
        print("Brifing namoz xatosi:", e)
    blocks.append("🌟 Kuningiz barakali va omadli o'tsin!")
    return "\n\n".join(blocks)


def brief_menu_text(u_data):
    on = u_data.get("brief_on", False)
    return (
        "☀️ <b>KUNLIK BRIFING</b> ☀️\n━━━━━━━━━━━━━━━\n"
        "Har kuni <b>bitta xabarda</b>: 🌤 ob-havo, 💱 dollar/yevro/rubl kursi, 🕌 namoz vaqtlari.\n\n"
        f"📡 Har kuni yuborish: <b>{'✅ Yoqilgan' if on else '⭕️ O‘chiq'}</b>\n"
        f"⏰ Vaqti: <b>{u_data.get('brief_time', '07:00')}</b>\n"
        f"📍 Shahar: <b>{city_name(city_of(u_data))}</b>\n\n"
        "🎁 Mutlaqo BEPUL!"
    )


def brief_kb(u_data):
    on = u_data.get("brief_on", False)
    t = u_data.get("brief_time", "07:00")
    return InlineKeyboardMarkup(inline_keyboard=[
        [ibtn("👁 Hozir ko'rish", callback_data="brf_now", style="primary")],
        [ibtn("🔕 O'chirish" if on else "🔔 Har kuni yuborilsin", callback_data="brf_toggle", style="danger" if on else "success")],
        [ibtn(("✅ " if t == x else "") + x, callback_data="brf_t:" + x.replace(":", "")) for x in ("06:00", "07:00", "08:00", "09:00")],
        [ibtn(f"📍 Shahar: {city_name(city_of(u_data))}", callback_data="brf_city")],
    ])


@dp.message(F.text == "Brifing ☀️")
async def brief_menu(message: types.Message, state: FSMContext):
    await state.clear()
    u_data = get_user_data(message.from_user.id)
    await message.answer(brief_menu_text(u_data), reply_markup=brief_kb(u_data), parse_mode="HTML")


async def brief_refresh(call, u_data):
    try:
        await call.message.edit_text(brief_menu_text(u_data), reply_markup=brief_kb(u_data), parse_mode="HTML")
    except Exception:
        pass


@dp.callback_query(F.data == "brf_now")
async def brief_now_cb(call: types.CallbackQuery):
    await call.answer("⏳ Tayyorlanyapti...")
    await call.message.answer(await build_brief(get_user_data(call.from_user.id)), parse_mode="HTML")


@dp.callback_query(F.data == "brf_toggle")
async def brief_toggle_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    u_data["brief_on"] = not u_data.get("brief_on", False)
    u_data.setdefault("brief_time", "07:00")
    save_db(db)
    await call.answer(f"✅ Har kuni {u_data['brief_time']} da yuboraman!" if u_data["brief_on"] else "🔕 O'chirildi.")
    await brief_refresh(call, u_data)


@dp.callback_query(F.data.startswith("brf_t:"))
async def brief_time_cb(call: types.CallbackQuery):
    raw = call.data.split(":", 1)[1]
    u_data = get_user_data(call.from_user.id)
    if raw in ("0600", "0700", "0800", "0900"):
        u_data["brief_time"] = f"{raw[:2]}:{raw[2:]}"
        u_data["brief_last"] = ""
        save_db(db)
    await call.answer(f"⏰ Vaqt: {u_data.get('brief_time', '07:00')}")
    await brief_refresh(call, u_data)


@dp.callback_query(F.data == "brf_city")
async def brief_city_cb(call: types.CallbackQuery):
    keys = list(NAMOZ_CITIES)
    rows = [[ibtn(NAMOZ_CITIES[k][0], callback_data=f"brf_c:{k}") for k in keys[i:i + 3]] for i in range(0, len(keys), 3)]
    rows.append([ibtn("🔙 Orqaga", callback_data="brf_back")])
    try:
        await call.message.edit_text("📍 Shaharni tanlang:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    except Exception:
        pass
    await call.answer()


@dp.callback_query(F.data.startswith("brf_c:"))
async def brief_city_set_cb(call: types.CallbackQuery):
    key = call.data.split(":", 1)[1]
    u_data = get_user_data(call.from_user.id)
    if key in NAMOZ_CITIES:
        u_data["prayer_city"] = key
        save_db(db)
        asyncio.create_task(_after_city_change(call.from_user.id, key))
    await call.answer(f"📍 {city_name(city_of(u_data))}")
    await brief_refresh(call, u_data)


@dp.callback_query(F.data == "brf_back")
async def brief_back_cb(call: types.CallbackQuery):
    await call.answer()
    await brief_refresh(call, get_user_data(call.from_user.id))


REM_LIMIT = 20


class RemState(StatesGroup):
    custom_time = State()
    text = State()


def rem_text(u_data):
    rems = sorted(u_data.get("reminders") or [], key=lambda r: r["due"])
    body = "\n".join(f"⏰ <b>{apk_parse(r['due']).strftime('%d.%m %H:%M')}</b> — {esc(r['text'][:60])}" for r in rems) if rems else "Hozircha eslatma yo'q."
    return f"⏰ <b>ESLATMALAR</b>\n━━━━━━━━━━━━━━━\n{body}\n\nVaqti kelganda bot sizga o'zi yozadi 🔔"


def rem_kb(u_data):
    rows = [[ibtn("➕ Yangi eslatma", callback_data="rem_new", style="success")]]
    for r in sorted(u_data.get("reminders") or [], key=lambda r: r["due"])[:10]:
        rows.append([ibtn(f"🗑 {apk_parse(r['due']).strftime('%d.%m %H:%M')} — {r['text'][:25]}", callback_data=f"rem_del:{r['id']}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(F.text == "Eslatma ⏰")
async def rem_menu(message: types.Message, state: FSMContext):
    await state.clear()
    u_data = get_user_data(message.from_user.id)
    await message.answer(rem_text(u_data), reply_markup=rem_kb(u_data), parse_mode="HTML")


@dp.callback_query(F.data == "rem_new")
async def rem_new_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    if len(u_data.get("reminders") or []) >= REM_LIMIT:
        await call.answer(f"Eng ko'pi bilan {REM_LIMIT} ta eslatma. Avval ba'zilarini o'chiring.", show_alert=True)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [ibtn("⏱ 15 daqiqa", callback_data="rem_w:15"), ibtn("⏱ 1 soat", callback_data="rem_w:60"), ibtn("⏱ 3 soat", callback_data="rem_w:180")],
        [ibtn("🌙 Bugun 20:00", callback_data="rem_w:t20"), ibtn("☀️ Ertaga 08:00", callback_data="rem_w:m08")],
        [ibtn("🕐 Aniq vaqt yozaman", callback_data="rem_w:c")],
        [ibtn("🔙 Orqaga", callback_data="rem_back")],
    ])
    try:
        await call.message.edit_text("⏰ <b>Qachon eslatay?</b>", reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass
    await call.answer()


@dp.callback_query(F.data == "rem_back")
async def rem_back_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    try:
        await call.message.edit_text(rem_text(u_data), reply_markup=rem_kb(u_data), parse_mode="HTML")
    except Exception:
        pass
    await call.answer()


@dp.callback_query(F.data.startswith("rem_w:"))
async def rem_when_cb(call: types.CallbackQuery, state: FSMContext):
    w = call.data.split(":", 1)[1]
    now = apk_now()
    fmt = "%Y-%m-%d %H:%M:%S"
    await call.answer()
    if w == "c":
        await state.set_state(RemState.custom_time)
        await call.message.answer("🕐 Soatni yozing (masalan: <b>18:30</b>). Vaqt o'tib ketgan bo'lsa — ertangi kunga qo'yaman.",
                                  reply_markup=cancel_keyboard, parse_mode="HTML")
        return
    if w.isdigit():
        due = now + timedelta(minutes=int(w))
    elif w == "t20":
        due = now.replace(hour=20, minute=0, second=0, microsecond=0)
        if due <= now:
            due += timedelta(days=1)
    else:
        due = (now + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
    await state.update_data(due=due.strftime(fmt))
    await state.set_state(RemState.text)
    await call.message.answer(f"✍️ <b>{due.strftime('%d.%m %H:%M')}</b> da nima haqida eslatay? Matnni yozing:",
                              reply_markup=cancel_keyboard, parse_mode="HTML")


@dp.message(RemState.custom_time)
async def rem_custom_time(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🎁 Qiziqarli bo'lim", reply_markup=fun_menu)
        return
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", message.text or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        await message.answer("❌ Soatni to'g'ri yozing, masalan: 18:30", reply_markup=cancel_keyboard)
        return
    now = apk_now()
    due = now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    if due <= now:
        due += timedelta(days=1)
    await state.update_data(due=due.strftime("%Y-%m-%d %H:%M:%S"))
    await state.set_state(RemState.text)
    await message.answer(f"✍️ <b>{due.strftime('%d.%m %H:%M')}</b> da nima haqida eslatay? Matnni yozing:",
                         reply_markup=cancel_keyboard, parse_mode="HTML")


@dp.message(RemState.text)
async def rem_save_text(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🎁 Qiziqarli bo'lim", reply_markup=fun_menu)
        return
    if not message.text:
        await message.answer("✍️ Iltimos, eslatma matnini yozing.", reply_markup=cancel_keyboard)
        return
    data = await state.get_data()
    await state.clear()
    u_data = get_user_data(message.from_user.id)
    rems = u_data.setdefault("reminders", [])
    rems.append({"id": (max([r["id"] for r in rems]) + 1) if rems else 1, "due": data["due"], "text": message.text[:300]})
    save_db(db)
    await message.answer(f"✅ Saqlandi! <b>{apk_parse(data['due']).strftime('%d.%m %H:%M')}</b> da eslataman 🔔",
                         reply_markup=fun_menu, parse_mode="HTML")
    await message.answer(rem_text(u_data), reply_markup=rem_kb(u_data), parse_mode="HTML")


@dp.callback_query(F.data.startswith("rem_del:"))
async def rem_del_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    try:
        rid = int(call.data.split(":", 1)[1])
        u_data["reminders"] = [r for r in (u_data.get("reminders") or []) if r["id"] != rid]
        save_db(db)
    except Exception:
        pass
    await call.answer("🗑 O'chirildi")
    await rem_back_cb(call)


@dp.callback_query(F.data.startswith("rem_sn:"))
async def rem_snooze_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    try:
        mins = int(call.data.split(":", 1)[1])
        text = (call.message.text or "").split("\n", 1)[1].strip()
    except Exception:
        await call.answer()
        return
    rems = u_data.setdefault("reminders", [])
    due = apk_now() + timedelta(minutes=mins)
    rems.append({"id": (max([r["id"] for r in rems]) + 1) if rems else 1, "due": due.strftime("%Y-%m-%d %H:%M:%S"), "text": text[:300]})
    save_db(db)
    await call.answer(f"⏰ {mins} daqiqadan keyin yana eslataman")


async def _send_brief_to(uid, v):
    try:
        await bot.send_message(uid, await build_brief(v), parse_mode="HTML")
    except Exception as e:
        msg = str(e).lower()
        if "blocked" in msg or "deactivated" in msg or "chat not found" in msg:
            v["brief_on"] = False
            save_db(db)
        else:
            print(f"Brifing yuborilmadi ({uid}):", e)


async def services_tick():
    now = apk_now()
    for _gid, _m in list(GAMES.items()):
        if time.time() - _m.created > 43200:
            GAMES.pop(_gid, None)
    today = now.strftime("%Y-%m-%d")
    changed = False
    for uid, v in list(db.items()):
        if not isinstance(v, dict):
            continue
        rems = v.get("reminders")
        if rems:
            due = [r for r in rems if (apk_parse(r.get("due")) or now + timedelta(days=1)) <= now]
            if due:
                v["reminders"] = [r for r in rems if r not in due]
                changed = True
                for r in due:
                    try:
                        await bot.send_message(
                            int(uid), "⏰ Eslatma!\n" + r["text"],
                            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                                ibtn("⏰ +10 daqiqa", callback_data="rem_sn:10"), ibtn("⏰ +1 soat", callback_data="rem_sn:60")]]))
                    except Exception as e:
                        print(f"Eslatma yuborilmadi ({uid}):", e)
        if v.get("brief_on") and v.get("brief_last") != today:
            try:
                hh, mm = v.get("brief_time", "07:00").split(":")
                sched = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
            except Exception:
                continue
            if sched <= now < sched + timedelta(hours=3):
                v["brief_last"] = today
                changed = True
                asyncio.create_task(_send_brief_to(int(uid), v))
                await asyncio.sleep(0.05)
    if changed:
        save_db(db)


async def services_loop():
    n = 0
    while True:
        try:
            await services_tick()
            if n % 60 == 0:
                await apkg_finalize()
        except Exception as e:
            print("services_loop xatosi:", e)
        n += 1
        await asyncio.sleep(30)


import random as _random
import time as _time
from types import SimpleNamespace as _NS

CH_VAL = {"p": 100, "n": 320, "b": 330, "r": 500, "q": 900, "k": 0}
CH_KN = ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))
CH_KG = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))
CH_DG = ((1, 1), (1, -1), (-1, 1), (-1, -1))
CH_OR = ((1, 0), (-1, 0), (0, 1), (0, -1))
CH_CENT = [min(sq & 7, 7 - (sq & 7)) + min(sq >> 3, 7 - (sq >> 3)) for sq in range(64)]
CH_MATE = 100000


class Chess:
    def __init__(self, fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"):
        self.stack = []
        self.set_fen(fen)

    def set_fen(self, fen):
        parts = fen.split()
        self.b = ["."] * 64
        for i, row in enumerate(parts[0].split("/")):
            r, f = 7 - i, 0
            for ch in row:
                if ch.isdigit():
                    f += int(ch)
                else:
                    self.b[r * 8 + f] = ch
                    f += 1
        self.white = parts[1] == "w"
        self.castle = set(parts[2]) - {"-"}
        self.ep = -1 if parts[3] == "-" else (int(parts[3][1]) - 1) * 8 + "abcdefgh".index(parts[3][0])
        self.half = int(parts[4]) if len(parts) > 4 else 0
        self.full = int(parts[5]) if len(parts) > 5 else 1
        self.kpos = {True: self.b.index("K"), False: self.b.index("k")}
        self.rep = {self.key(): 1}

    def copy(self):
        g = Chess.__new__(Chess)
        g.b, g.white, g.castle, g.ep = self.b[:], self.white, set(self.castle), self.ep
        g.half, g.full, g.kpos, g.stack, g.rep = self.half, self.full, dict(self.kpos), [], dict(self.rep)
        return g

    def key(self):
        return ("".join(self.b), self.white, "".join(sorted(self.castle)), self.ep)

    def attacked(self, sq, by_white):
        b, f, r = self.b, sq & 7, sq >> 3
        if by_white:
            pr, pawn, N, K, B, R, Q = r - 1, "P", "N", "K", "B", "R", "Q"
        else:
            pr, pawn, N, K, B, R, Q = r + 1, "p", "n", "k", "b", "r", "q"
        if 0 <= pr < 8:
            if f > 0 and b[pr * 8 + f - 1] == pawn:
                return True
            if f < 7 and b[pr * 8 + f + 1] == pawn:
                return True
        for df, dr in CH_KN:
            ff, rr = f + df, r + dr
            if 0 <= ff < 8 and 0 <= rr < 8 and b[rr * 8 + ff] == N:
                return True
        for df, dr in CH_KG:
            ff, rr = f + df, r + dr
            if 0 <= ff < 8 and 0 <= rr < 8 and b[rr * 8 + ff] == K:
                return True
        for dirs, a, c in ((CH_DG, B, Q), (CH_OR, R, Q)):
            for df, dr in dirs:
                ff, rr = f + df, r + dr
                while 0 <= ff < 8 and 0 <= rr < 8:
                    p = b[rr * 8 + ff]
                    if p != ".":
                        if p == a or p == c:
                            return True
                        break
                    ff += df
                    rr += dr
        return False

    def pseudo(self):
        b, w, moves = self.b, self.white, []
        for sq in range(64):
            p = b[sq]
            if p == "." or p.isupper() != w:
                continue
            f, r, pl = sq & 7, sq >> 3, p.lower()
            if pl == "p":
                d, start, last = (1, 1, 7) if w else (-1, 6, 0)
                rr = r + d
                if 0 <= rr < 8:
                    to = rr * 8 + f
                    if b[to] == ".":
                        if rr == last:
                            for pr in "qrbn":
                                moves.append((sq, to, pr))
                        else:
                            moves.append((sq, to, ""))
                            if r == start and b[to + 8 * d] == ".":
                                moves.append((sq, to + 8 * d, ""))
                    for df in (-1, 1):
                        ff = f + df
                        if 0 <= ff < 8:
                            to = rr * 8 + ff
                            t = b[to]
                            if t != "." and t.isupper() != w:
                                if rr == last:
                                    for pr in "qrbn":
                                        moves.append((sq, to, pr))
                                else:
                                    moves.append((sq, to, ""))
                            elif t == "." and to == self.ep:
                                moves.append((sq, to, ""))
            elif pl == "n" or pl == "k":
                for df, dr in (CH_KN if pl == "n" else CH_KG):
                    ff, rr = f + df, r + dr
                    if 0 <= ff < 8 and 0 <= rr < 8:
                        t = b[rr * 8 + ff]
                        if t == "." or t.isupper() != w:
                            moves.append((sq, rr * 8 + ff, ""))
                if pl == "k":
                    if w and sq == 4:
                        if "K" in self.castle and b[5] == "." and b[6] == "." and b[7] == "R" \
                                and not self.attacked(4, False) and not self.attacked(5, False):
                            moves.append((4, 6, ""))
                        if "Q" in self.castle and b[3] == "." and b[2] == "." and b[1] == "." and b[0] == "R" \
                                and not self.attacked(4, False) and not self.attacked(3, False):
                            moves.append((4, 2, ""))
                    elif (not w) and sq == 60:
                        if "k" in self.castle and b[61] == "." and b[62] == "." and b[63] == "r" \
                                and not self.attacked(60, True) and not self.attacked(61, True):
                            moves.append((60, 62, ""))
                        if "q" in self.castle and b[59] == "." and b[58] == "." and b[57] == "." and b[56] == "r" \
                                and not self.attacked(60, True) and not self.attacked(59, True):
                            moves.append((60, 58, ""))
            else:
                dirs = CH_DG if pl == "b" else (CH_OR if pl == "r" else CH_KG)
                for df, dr in dirs:
                    ff, rr = f + df, r + dr
                    while 0 <= ff < 8 and 0 <= rr < 8:
                        t = b[rr * 8 + ff]
                        if t == ".":
                            moves.append((sq, rr * 8 + ff, ""))
                        else:
                            if t.isupper() != w:
                                moves.append((sq, rr * 8 + ff, ""))
                            break
                        ff += df
                        rr += dr
        return moves

    def make(self, m):
        fr, to, pr = m
        b, w = self.b, self.white
        p, cap = b[fr], b[to]
        st = [m, cap, set(self.castle), self.ep, self.half, -1, self.full]
        b[to], b[fr] = p, "."
        epcap = -1
        if p in "Pp":
            if to == self.ep and cap == "." and (fr & 7) != (to & 7):
                epcap = to - 8 if w else to + 8
                st[1], st[5] = b[epcap], epcap
                b[epcap] = "."
            if pr:
                b[to] = pr.upper() if w else pr
            self.ep = (fr + to) // 2 if abs(to - fr) == 16 else -1
        else:
            self.ep = -1
        if p in "Kk":
            self.kpos[w] = to
            if abs(to - fr) == 2:
                if to > fr:
                    b[to - 1], b[to + 1] = b[to + 1], "."
                else:
                    b[to + 1], b[to - 2] = b[to - 2], "."
            self.castle -= ({"K", "Q"} if w else {"k", "q"})
        for sqr, rt in ((0, "Q"), (7, "K"), (56, "q"), (63, "k")):
            if fr == sqr or to == sqr:
                self.castle.discard(rt)
        self.half = 0 if (p in "Pp" or cap != "." or epcap >= 0) else self.half + 1
        if not w:
            self.full += 1
        self.white = not w
        self.stack.append(st)

    def unmake(self):
        m, cap, castle, ep, half, epcap, full = self.stack.pop()
        fr, to, pr = m
        self.white = not self.white
        w, b = self.white, self.b
        p = b[to]
        if pr:
            p = "P" if w else "p"
        b[fr] = p
        if epcap >= 0:
            b[to] = "."
            b[epcap] = cap
        else:
            b[to] = cap
        if p in "Kk":
            self.kpos[w] = fr
            if abs(to - fr) == 2:
                if to > fr:
                    b[to + 1], b[to - 1] = b[to - 1], "."
                else:
                    b[to - 2], b[to + 1] = b[to + 1], "."
        self.castle, self.ep, self.half, self.full = castle, ep, half, full

    def in_check(self):
        return self.attacked(self.kpos[self.white], not self.white)

    def legal(self):
        out, w = [], self.white
        for m in self.pseudo():
            self.make(m)
            if not self.attacked(self.kpos[w], not w):
                out.append(m)
            self.unmake()
        return out

    def play(self, m):
        self.make(m)
        self.stack.clear()
        k = self.key()
        self.rep[k] = self.rep.get(k, 0) + 1

    def insufficient(self):
        minors = [p for p in self.b if p not in ".Kk"]
        if not minors:
            return True
        return len(minors) == 1 and minors[0].lower() in "nb"

    def result(self, legal=None):
        legal = self.legal() if legal is None else legal
        chk = self.in_check()
        if not legal:
            return "mate" if chk else "stalemate"
        if self.half >= 100:
            return "50"
        if self.insufficient():
            return "material"
        if self.rep.get(self.key(), 0) >= 3:
            return "rep"
        return "check" if chk else None


def ch_sqname(sq):
    return "abcdefgh"[sq & 7] + str((sq >> 3) + 1)


def ch_eval(g):
    score, mat = 0, 0
    for p in g.b:
        if p != "." and p not in "Pp":
            mat += CH_VAL[p.lower()]
    for sq in range(64):
        p = g.b[sq]
        if p == ".":
            continue
        pl, f, r = p.lower(), sq & 7, sq >> 3
        rr = r if p.isupper() else 7 - r
        cen = CH_CENT[sq]
        if pl == "p":
            bonus = rr * 8 + (cen * 3 if 2 <= f <= 5 else 0)
        elif pl in "nb":
            bonus = cen * 6
        elif pl == "r":
            bonus = 12 if rr == 6 else 0
        elif pl == "q":
            bonus = cen * 2
        else:
            bonus = (cen * 8) if mat < 1500 else ((20 if rr == 0 and f in (1, 2, 6) else 0) - cen * 3)
        v = CH_VAL[pl] + bonus
        score += v if p.isupper() else -v
    return score if g.white else -score


def ch_order(g, moves):
    b = g.b

    def key(m):
        t = b[m[1]]
        k = 0
        if t != ".":
            k = 1000 + 10 * CH_VAL[t.lower()] - CH_VAL[b[m[0]].lower()] // 10
        if m[2]:
            k += 800
        return -k
    moves.sort(key=key)
    return moves


def ch_quiesce(g, alpha, beta, qd):
    stand = ch_eval(g)
    if stand >= beta:
        return stand
    if qd >= 6:
        return stand
    if stand > alpha:
        alpha = stand
    w = g.white
    caps = [m for m in g.pseudo() if g.b[m[1]] != "." or m[2] or (g.b[m[0]] in "Pp" and m[1] == g.ep)]
    for m in ch_order(g, caps):
        g.make(m)
        if g.attacked(g.kpos[w], not w):
            g.unmake()
            continue
        sc = -ch_quiesce(g, -beta, -alpha, qd + 1)
        g.unmake()
        if sc >= beta:
            return sc
        if sc > alpha:
            alpha = sc
    return alpha


def ch_nega(g, depth, alpha, beta, ctx, ply):
    ctx.nodes += 1
    if ctx.nodes & 255 == 0 and _time.time() > ctx.deadline:
        ctx.stop = True
    if ctx.stop:
        return 0
    if depth <= 0:
        return ch_quiesce(g, alpha, beta, 0)
    w, best, n = g.white, -10 * CH_MATE, 0
    for m in ch_order(g, g.pseudo()):
        g.make(m)
        if g.attacked(g.kpos[w], not w):
            g.unmake()
            continue
        n += 1
        sc = -ch_nega(g, depth - 1, -beta, -alpha, ctx, ply + 1)
        g.unmake()
        if ctx.stop:
            return 0
        if sc > best:
            best = sc
        if sc > alpha:
            alpha = sc
        if alpha >= beta:
            break
    if n == 0:
        return -(CH_MATE - ply) if g.attacked(g.kpos[w], not w) else 0
    return best


CH_LEVELS = {2: (1, 0.5), 3: (2, 2.0), 4: (4, 3.0), 5: (8, 5.0)}


def ch_best_move(g0, level):
    g = g0.copy()
    legal = g.legal()
    if not legal:
        return None
    if len(legal) == 1:
        return legal[0]
    if level <= 1:
        caps = [m for m in legal if g.b[m[1]] != "."]
        return _random.choice(caps) if caps and _random.random() < 0.5 else _random.choice(legal)
    maxd, tl = CH_LEVELS.get(level, CH_LEVELS[3])
    ctx = _NS(nodes=0, stop=False, deadline=_time.time() + tl)
    ch_order(g, legal)
    best, scores = legal[0], {}
    for d in range(1, maxd + 1):
        cur, alpha, cur_scores = None, -10 * CH_MATE, {}
        for m in legal:
            g.make(m)
            sc = -ch_nega(g, d - 1, -10 * CH_MATE, -alpha if level > 2 else 10 * CH_MATE, ctx, 1)
            g.unmake()
            if ctx.stop:
                break
            cur_scores[m] = sc
            if cur is None or sc > cur[1]:
                cur = (m, sc)
            if level > 2 and sc > alpha:
                alpha = sc
        if ctx.stop and d > 1:
            break
        if cur:
            best, scores = cur[0], cur_scores
            legal.remove(best)
            legal.insert(0, best)
            if cur[1] > CH_MATE - 50:
                break
    if level == 2 and scores:
        top = sorted(scores.items(), key=lambda x: -x[1])[:3]
        near = [m for m, s in top if s >= top[0][1] - 60]
        return _random.choice(near)
    return best


def ch_perft(g, depth):
    if depth == 0:
        return 1
    n = 0
    for m in g.legal():
        g.make(m)
        n += ch_perft(g, depth - 1)
        g.unmake()
    return n


DR_DIRS = ((1, 1), (1, -1), (-1, 1), (-1, -1))
DR_MATE = 100000


class Dr:
    def __init__(self):
        self.b = ["."] * 64
        for r in (0, 1, 2):
            for f in range(8):
                if (r + f) % 2 == 0:
                    self.b[r * 8 + f] = "w"
        for r in (5, 6, 7):
            for f in range(8):
                if (r + f) % 2 == 0:
                    self.b[r * 8 + f] = "b"
        self.white, self.chain, self.quiet = True, None, 0

    def copy(self):
        g = Dr.__new__(Dr)
        g.b, g.white, g.chain, g.quiet = self.b[:], self.white, self.chain, self.quiet
        return g

    def steps(self):
        b = self.b
        side = "wW" if self.white else "bB"
        if self.chain:
            return dr_caps(b, self.chain[0], self.chain[1])
        caps = []
        for pos in range(64):
            if b[pos] in side:
                caps += dr_caps(b, pos, frozenset())
        if caps:
            return caps
        quiet = []
        for pos in range(64):
            if b[pos] in side:
                quiet += dr_quiet(b, pos)
        return quiet

    def step(self, s):
        fr, to, cap = s
        b = self.b
        p = b[fr]
        b[fr], b[to] = ".", p
        if cap >= 0:
            caps = (self.chain[1] if self.chain else frozenset()) | {cap}
            if p == "w" and to >> 3 == 7:
                p = b[to] = "W"
            elif p == "b" and to >> 3 == 0:
                p = b[to] = "B"
            if dr_caps(b, to, caps):
                self.chain = (to, caps)
                return
            for c in caps:
                b[c] = "."
            self.chain, self.quiet = None, 0
        else:
            if p == "w" and to >> 3 == 7:
                b[to] = "W"
            elif p == "b" and to >> 3 == 0:
                b[to] = "B"
            self.quiet = 0 if p in "wb" else self.quiet + 1
        self.white = not self.white

    def result(self):
        """None | 'w' (oq yutdi) | 'b' (qora yutdi) | 'draw'"""
        if not self.steps():
            return "b" if self.white else "w"
        if self.quiet >= 30:
            return "draw"
        return None


def dr_caps(b, pos, caps):
    p = b[pos]
    white, king = p in "wW", p.isupper()
    enemy = "bB" if white else "wW"
    r, f, out = pos >> 3, pos & 7, []
    for dr, df in DR_DIRS:
        if king:
            rr, ff = r + dr, f + df
            while 0 <= rr < 8 and 0 <= ff < 8 and b[rr * 8 + ff] == ".":
                rr += dr
                ff += df
            if not (0 <= rr < 8 and 0 <= ff < 8):
                continue
            q = rr * 8 + ff
            if b[q] in enemy and q not in caps:
                lr, lf = rr + dr, ff + df
                while 0 <= lr < 8 and 0 <= lf < 8 and b[lr * 8 + lf] == ".":
                    out.append((pos, lr * 8 + lf, q))
                    lr += dr
                    lf += df
        else:
            rr, ff, lr, lf = r + dr, f + df, r + 2 * dr, f + 2 * df
            if 0 <= lr < 8 and 0 <= lf < 8:
                q = rr * 8 + ff
                if b[q] in enemy and q not in caps and b[lr * 8 + lf] == ".":
                    out.append((pos, lr * 8 + lf, q))
    return out


def dr_quiet(b, pos):
    p = b[pos]
    r, f, out = pos >> 3, pos & 7, []
    if p.isupper():
        for dr, df in DR_DIRS:
            rr, ff = r + dr, f + df
            while 0 <= rr < 8 and 0 <= ff < 8 and b[rr * 8 + ff] == ".":
                out.append((pos, rr * 8 + ff, -1))
                rr += dr
                ff += df
    else:
        dr = 1 if p == "w" else -1
        for df in (-1, 1):
            rr, ff = r + dr, f + df
            if 0 <= rr < 8 and 0 <= ff < 8 and b[rr * 8 + ff] == ".":
                out.append((pos, rr * 8 + ff, -1))
    return out


def dr_sequences(g):
    res = []

    def dfs(gm, seq):
        if gm.chain is None:
            res.append((seq, gm))
            return
        for s in gm.steps():
            g2 = gm.copy()
            g2.step(s)
            dfs(g2, seq + [s])
    for s in g.steps():
        g2 = g.copy()
        g2.step(s)
        dfs(g2, [s])
    return res


def dr_eval(g):
    score = 0
    for sq in range(64):
        p = g.b[sq]
        if p == ".":
            continue
        r, f = sq >> 3, sq & 7
        if p in "wb":
            rr = r if p == "w" else 7 - r
            v = 100 + rr * 5 + (4 if 2 <= f <= 5 else 0) + (8 if rr == 0 else 0)
        else:
            v = 330 + (6 if 2 <= f <= 5 and 2 <= r <= 5 else 0)
        score += v if p in "wW" else -v
    return score if g.white else -score


def dr_nega(g, depth, alpha, beta, ctx, ply):
    ctx.nodes += 1
    if ctx.nodes & 127 == 0 and _time.time() > ctx.deadline:
        ctx.stop = True
    if ctx.stop:
        return 0
    seqs = dr_sequences(g)
    if not seqs:
        return -(DR_MATE - ply)
    forced = seqs[0][0][0][2] >= 0
    if depth <= 0 and (not forced or depth <= -4):
        return dr_eval(g)
    seqs.sort(key=lambda x: -len(x[0]))
    best = -10 * DR_MATE
    for seq, g2 in seqs:
        sc = -dr_nega(g2, depth - 1, -beta, -alpha, ctx, ply + 1)
        if ctx.stop:
            return 0
        if sc > best:
            best = sc
        if sc > alpha:
            alpha = sc
        if alpha >= beta:
            break
    return best


DR_LEVELS = {2: (2, 0.5), 3: (4, 1.5), 4: (6, 3.0), 5: (10, 5.0)}


def dr_best(g0, level):
    """Bot yurishi: qadamlar ro'yxati (ko'p sakrashli yurish bo'lishi mumkin)."""
    g = g0.copy()
    seqs = dr_sequences(g)
    if not seqs:
        return []
    if len(seqs) == 1:
        return seqs[0][0]
    if level <= 1:
        return _random.choice(seqs)[0]
    maxd, tl = DR_LEVELS.get(level, DR_LEVELS[3])
    ctx = _NS(nodes=0, stop=False, deadline=_time.time() + tl)
    best, scores = seqs[0][0], {}
    for d in range(1, maxd + 1):
        alpha, cur, cur_scores = -10 * DR_MATE, None, {}
        for seq, g2 in seqs:
            sc = -dr_nega(g2, d - 1, -10 * DR_MATE, -alpha if level > 2 else 10 * DR_MATE, ctx, 1)
            if ctx.stop:
                break
            cur_scores[tuple(seq)] = sc
            if cur is None or sc > cur[1]:
                cur = (seq, sc)
            if level > 2 and sc > alpha:
                alpha = sc
        if ctx.stop and d > 1:
            break
        if cur:
            best, scores = cur[0], cur_scores
            seqs.sort(key=lambda x: x[0] != best)
            if cur[1] > DR_MATE - 50:
                break
    if level == 2 and scores:
        top = sorted(scores.items(), key=lambda x: -x[1])[:3]
        near = [k for k, v in top if v >= top[0][1] - 40]
        return list(_random.choice(near))
    return best


BOT_USERNAME = ""


async def bot_tag():
    global BOT_USERNAME
    if not BOT_USERNAME:
        try:
            BOT_USERNAME = (await bot.get_me()).username or ""
        except Exception:
            return ""
    return f"@{BOT_USERNAME}" if BOT_USERNAME else ""


HUB_TEXT = (
    "🎁 <b>QIZIQARLI BO'LIM</b> 🎁\n━━━━━━━━━━━━━━━\n"
    "🎮 <b>O'yinlar:</b> Shaxmat ♟ · Shashka ⚪ · Omad g'ildiragi 🎡\n"
    "🎵 <b>Musiqa va yuklash:</b> qo'shiq topish (nomi yoki ovozi bilan) · video/audio yuklash\n"
    "🧰 <b>Foydali:</b> QR kod 🔳 · Tarjimon 🌐 · Referat/Esse ✍️ · Qog'ozga yozish 📝 (printerga tayyor)\n"
    "🛡 <b>Xavfsizlik:</b> APK qo'riqchi · Tekshirish\n"
    "☀️ <b>Kundalik:</b> Brifing · Eslatma\n\n"
    "👇 Pastdagi tugmalardan tanlang:"
)


@dp.message(F.text == "Qiziqarli bo'lim 🎁")
async def fun_hub(message: types.Message, state: FSMContext):
    await state.clear()
    if _WA_URL:
        await message.answer(
            "🎮 <b>QIZIQARLI BO'LIM</b>\n━━━━━━━━━━━━━━━\n♟ Shaxmat · ⚪ Shashka — bot, <b>do'st</b> yoki tasodifiy raqib bilan online\n"
            "🏆 Haftalik TOP-5 ga kiring — Premium / Plus / Standard tarif sovg'a!\n\n👇 Ochish uchun bosing:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎮 Ochish", web_app=WebAppInfo(url=_WA_URL))]]),
            parse_mode="HTML")
    else:
        await message.answer(HUB_TEXT, reply_markup=fun_menu, parse_mode="HTML")


@dp.message(F.text == "⬅️ Asosiy menyu")
async def back_to_main(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("🏠 Asosiy menyu", reply_markup=main_menu)


def is_menu_text(t):
    return bool(t) and t in {b.text for kb in (main_menu, fun_menu) for row in kb.keyboard for b in row}


GAMES = {}
CH_GLYPH = {"K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙", "k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟"}
DR_GLYPH = {"w": "⚪", "W": "🌕", "b": "⚫", "B": "🌑"}
GAME_LEVELS = {1: "🐣 Yangi boshlovchi", 2: "🙂 Havaskor", 3: "💪 Kuchli", 4: "🔥 Usta", 5: "👹 Eng kuchli"}
GAME_NAME = {"ch": "♟ SHAXMAT", "dr": "⚪ SHASHKA"}


class Match:
    def __init__(self, kind):
        import uuid
        self.gid = uuid.uuid4().hex[:6]
        self.kind = kind
        self.g = Chess() if kind == "ch" else Dr()
        self.p = {"w": None, "b": None}
        self.names = {"w": "…", "b": "…"}
        self.bot_side = None
        self.level = 3
        self.msgs = {}
        self.sel = {}
        self.over = None
        self.last = ""
        self.thinking = False
        self.created = time.time()
        self.lock = asyncio.Lock()

    def side_of(self, uid):
        if self.p["w"] == uid:
            return "w"
        if self.p["b"] == uid:
            return "b"
        return None

    def turn(self):
        return "w" if self.g.white else "b"


def match_owner_is(m, p, side):
    if p == ".":
        return False
    white = p.isupper() if m.kind == "ch" else p in "wW"
    return white == (side == "w")


def match_targets(m, sel):
    g = m.g
    if sel is None:
        return {}
    if m.kind == "ch":
        return {mv[1]: (g.b[mv[1]] != "." or (g.b[mv[0]] in "Pp" and mv[1] == g.ep)) for mv in g.legal() if mv[0] == sel}
    return {s[1]: s[2] >= 0 for s in g.steps() if s[0] == sel}


def match_label(m, side):
    return ("⚪ " if side == "w" else "⚫ ") + esc(m.names[side])


def match_check_over(m):
    g = m.g
    if m.kind == "ch":
        res = g.result()
        if res == "mate":
            m.over = f"🏁 <b>MAT!</b> {match_label(m, 'b' if g.white else 'w')} g'alaba qozondi 🎉"
        elif res == "stalemate":
            m.over = "🤝 <b>Durang</b> (pat — yurish qolmadi)"
        elif res in ("50", "material", "rep"):
            m.over = "🤝 <b>Durang</b>"
    else:
        res = g.result()
        if res in ("w", "b"):
            m.over = f"🏁 {match_label(m, res)} g'alaba qozondi 🎉"
        elif res == "draw":
            m.over = "🤝 <b>Durang</b>"


def match_text(m, uid, tag=""):
    g, side = m.g, m.side_of(uid)
    lines = [f"<b>{GAME_NAME[m.kind]}</b>", f"⚪ {esc(m.names['w'])}  vs  ⚫ {esc(m.names['b'])}"]
    if m.over:
        lines.append(m.over)
    else:
        t = m.turn()
        if t == side:
            lines.append("🟢 <b>Sizning navbatingiz</b>")
        elif m.bot_side == t:
            lines.append("🤖 Bot o'ylayapti…")
        else:
            lines.append("⏳ Rakib yurishini kuting")
        if m.kind == "ch" and g.in_check():
            lines.append("⚠️ <b>Shoh ostida!</b>")
        if m.kind == "dr" and g.chain:
            lines.append("🔁 Davom eting — yana urish kerak!")
    if m.last:
        lines.append(f"Oxirgi yurish: <b>{m.last}</b>")
    if tag:
        lines.append(f"\n<i>🤖 {tag}</i>")
    return "\n".join(lines)


def match_kb(m, uid):
    g = m.g
    side = m.side_of(uid) or "w"
    sel = None if m.over else m.sel.get(uid)
    if m.kind == "dr" and g.chain and not m.over and m.turn() == side:
        sel = g.chain[0]
    targets = match_targets(m, sel) if (sel is not None and not m.over) else {}
    rows = []
    for r in (range(7, -1, -1) if side == "w" else range(8)):
        row = []
        for f in (range(8) if side == "w" else range(7, -1, -1)):
            sq = r * 8 + f
            p = g.b[sq]
            glyph = (CH_GLYPH if m.kind == "ch" else DR_GLYPH).get(p)
            txt = glyph or ("⬜" if (r + f) % 2 else ("⬛" if m.kind == "ch" else "🟫"))
            if sq == sel:
                txt = "🟡" if m.kind == "dr" else f"[{glyph}]"
            elif sq in targets:
                txt = (f"❗{glyph}" if glyph else "🟢")
            row.append(InlineKeyboardButton(text=txt, callback_data=f"gt:{m.gid}:{sq}"))
        rows.append(row)
    if m.over:
        rows.append([InlineKeyboardButton(text="🔁 Yangi o'yin", callback_data=f"gm:{m.kind}:menu")])
    else:
        rows.append([InlineKeyboardButton(text="🏳️ Taslim bo'lish", callback_data=f"gr:{m.gid}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def match_push(m, notify_uid=None):
    tag = await bot_tag()
    for side in ("w", "b"):
        uid = m.p[side]
        if uid is None:
            continue
        text, kb = match_text(m, uid, tag), match_kb(m, uid)
        mid = m.msgs.get(uid)
        if notify_uid == uid and mid and not m.over:
            try:
                await bot.delete_message(uid, mid)
            except Exception:
                pass
            mid = None
        if mid:
            try:
                await bot.edit_message_text(text, chat_id=uid, message_id=mid, reply_markup=kb, parse_mode="HTML")
                continue
            except TelegramBadRequest as e:
                if "not modified" in str(e).lower():
                    continue
            except Exception as e:
                print("O'yin taxtasini yangilashda xato:", e)
        try:
            msg = await bot.send_message(uid, text, reply_markup=kb, parse_mode="HTML")
            m.msgs[uid] = msg.message_id
        except Exception as e:
            print("O'yin taxtasini yuborishda xato:", e)


def match_move_text(m, fr, to, cap=False, promo=""):
    return f"{ch_sqname(fr)}{'×' if cap else '→'}{ch_sqname(to)}" + (f"={CH_GLYPH.get(promo.upper(), promo)}" if promo else "")


def match_tap(m, side, sq):
    """-> (holat, ogohlantirish): holat 'moved' | 'select' | 'none'"""
    g = m.g
    uid = m.p[side]
    sel = m.sel.get(uid)
    if m.kind == "dr" and g.chain:
        sel = g.chain[0]
        step = next((s for s in g.steps() if s[0] == sel and s[1] == sq), None)
        if not step:
            return "none", "🔁 Yana urishni davom ettiring!"
        g.step(step)
        m.last = match_move_text(m, step[0], step[1], True)
        m.sel[uid] = None
        return "moved", None
    p = g.b[sq]
    if sel is not None:
        if m.kind == "ch":
            cands = [mv for mv in g.legal() if mv[0] == sel and mv[1] == sq]
            if cands:
                mv = next((c for c in cands if c[2] == "q"), cands[0])
                capture = g.b[mv[1]] != "." or (g.b[mv[0]] in "Pp" and mv[1] == g.ep and (mv[0] & 7) != (mv[1] & 7))
                g.play(mv)
                m.last = match_move_text(m, mv[0], mv[1], capture, mv[2])
                m.sel[uid] = None
                return "moved", None
        else:
            step = next((s for s in g.steps() if s[0] == sel and s[1] == sq), None)
            if step:
                g.step(step)
                m.last = match_move_text(m, step[0], step[1], step[2] >= 0)
                m.sel[uid] = None
                return "moved", None
    if match_owner_is(m, p, side):
        if match_targets(m, sq):
            m.sel[uid] = sq
            return "select", None
        if m.kind == "dr":
            return "none", "Bu dona yura olmaydi (urish majburiy bo'lishi mumkin)."
        return "none", "Bu dona yura olmaydi."
    m.sel[uid] = None
    return "select", None


async def match_bot_turn(m):
    m.thinking = True
    try:
        while not m.over and m.bot_side == m.turn():
            if m.kind == "ch":
                mv = await asyncio.to_thread(ch_best_move, m.g.copy(), m.level)
                if mv is None:
                    break
                capture = m.g.b[mv[1]] != "." or (m.g.b[mv[0]] in "Pp" and mv[1] == m.g.ep and (mv[0] & 7) != (mv[1] & 7))
                m.last = match_move_text(m, mv[0], mv[1], capture, mv[2])
                m.g.play(mv)
            else:
                seq = await asyncio.to_thread(dr_best, m.g.copy(), m.level)
                if not seq:
                    break
                m.last = match_move_text(m, seq[0][0], seq[-1][1], seq[0][2] >= 0)
                for s in seq:
                    m.g.step(s)
            match_check_over(m)
    except Exception as e:
        print("Bot yurishida xato:", e)
    finally:
        m.thinking = False
    await match_push(m)


@dp.callback_query(F.data.startswith("gt:"))
async def game_tap(call: types.CallbackQuery):
    try:
        _, gid, sq = call.data.split(":")
        sq = int(sq)
    except Exception:
        await call.answer()
        return
    m = GAMES.get(gid)
    if not m:
        await call.answer("⚠️ O'yin eskirgan (bot qayta ishga tushgan). Yangi o'yin boshlang.", show_alert=True)
        return
    uid = call.from_user.id
    side = m.side_of(uid)
    if side is None:
        await call.answer("Siz bu o'yinda ishtirok etmaysiz.", show_alert=True)
        return
    if m.over:
        await call.answer("O'yin tugagan.")
        return
    if m.thinking:
        await call.answer("🤖 Bot o'ylayapti…")
        return
    if side != m.turn():
        await call.answer("⏳ Navbat sizniki emas")
        return
    async with m.lock:
        before = m.turn()
        status, alert = match_tap(m, side, sq)
        if status == "moved":
            match_check_over(m)
    await call.answer(alert or "")
    if status == "none":
        return
    now_turn = m.turn()
    opp_uid = m.p[now_turn] if now_turn != before and now_turn != side else None
    await match_push(m, notify_uid=opp_uid if (opp_uid and opp_uid != uid) else None)
    if status == "moved" and not m.over and m.bot_side == m.turn():
        await match_bot_turn(m)


@dp.callback_query(F.data.startswith("gr:"))
async def game_resign(call: types.CallbackQuery):
    parts = call.data.split(":")
    m = GAMES.get(parts[1])
    side = m.side_of(call.from_user.id) if m else None
    if not m or side is None or m.over:
        await call.answer("O'yin topilmadi yoki tugagan.", show_alert=True)
        return
    if len(parts) == 2:
        await call.answer()
        try:
            await call.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="✅ Ha, taslim bo'laman", callback_data=f"gr:{m.gid}:y"),
                InlineKeyboardButton(text="❌ Yo'q", callback_data=f"gr:{m.gid}:n")]]))
        except Exception:
            pass
        return
    await call.answer()
    if parts[2] == "y":
        m.over = f"🏳️ {match_label(m, side)} taslim bo'ldi. {match_label(m, 'b' if side == 'w' else 'w')} g'olib! 🎉"
    await match_push(m)


def game_menu_kb(kind):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🤖 Botga qarshi (daraja tanlang)", callback_data=f"gm:{kind}:bot")],
        [InlineKeyboardButton(text="👥 Do'st bilan (ulashish orqali)", callback_data=f"gm:{kind}:fr")],
    ])


GAME_INTRO = {
    "ch": "♟ <b>SHAXMAT</b>\n━━━━━━━━━━━━━━━\nTo'liq qoidalar: rokirovka, en passant, piyoda ko'tarilishi, mat va pat.\n"
          "Dona ustiga bosing → yurish joyi ustiga bosing.\n\n"
          "🤖 Bot 5 darajada: boshlovchidan to <b>juda kuchli</b> gacha. 👥 Yoki do'stingiz bilan o'ynang!",
    "dr": "⚪ <b>SHASHKA</b> (rus shashkasi)\n━━━━━━━━━━━━━━━\nMajburiy urish, uchuvchi dama, ko'p sakrash — hammasi bor.\n"
          "Dona ustiga bosing → yurish joyi ustiga bosing.\n\n"
          "🤖 Bot 5 darajada: boshlovchidan to <b>juda kuchli</b> gacha. 👥 Yoki do'stingiz bilan o'ynang!",
}


@dp.message(F.text.in_({"Shaxmat ♟", "Shashka ⚪"}))
async def game_menu_msg(message: types.Message, state: FSMContext):
    await state.clear()
    kind = "ch" if message.text.startswith("Shaxmat") else "dr"
    await message.answer(GAME_INTRO[kind], reply_markup=game_menu_kb(kind), parse_mode="HTML")


async def game_start_bot(call, kind, level, color):
    uid = call.from_user.id
    if color == "r":
        color = random.choice("wb")
    m = Match(kind)
    opp = "b" if color == "w" else "w"
    m.p[color], m.p[opp], m.bot_side, m.level = uid, None, opp, level
    m.names[color] = call.from_user.first_name or "Siz"
    m.names[opp] = "Bot · " + GAME_LEVELS[level].split(" ", 1)[1]
    GAMES[m.gid] = m
    try:
        await call.message.delete()
    except Exception:
        pass
    tag = await bot_tag()
    msg = await bot.send_message(uid, match_text(m, uid, tag), reply_markup=match_kb(m, uid), parse_mode="HTML")
    m.msgs[uid] = msg.message_id
    if m.bot_side == "w":
        await match_push(m)
        await match_bot_turn(m)


@dp.callback_query(F.data.startswith("gm:"))
async def game_menu_cb(call: types.CallbackQuery):
    parts = call.data.split(":")
    kind, act = parts[1], parts[2]
    if kind not in ("ch", "dr"):
        await call.answer()
        return
    await call.answer()
    if act == "menu":
        try:
            await call.message.edit_text(GAME_INTRO[kind], reply_markup=game_menu_kb(kind), parse_mode="HTML")
        except Exception:
            await call.message.answer(GAME_INTRO[kind], reply_markup=game_menu_kb(kind), parse_mode="HTML")
    elif act == "bot":
        rows = [[InlineKeyboardButton(text=f"{n}-daraja · {GAME_LEVELS[n]}", callback_data=f"gm:{kind}:lv:{n}")] for n in range(1, 6)]
        rows.append([InlineKeyboardButton(text="🔙 Orqaga", callback_data=f"gm:{kind}:menu")])
        await call.message.edit_text("🤖 <b>Bot darajasini tanlang:</b>\n5-daraja — eng kuchli, juda qiyin!",
                                     reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML")
    elif act == "lv":
        lv = int(parts[3])
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⚪ Oq (birinchi yuraman)", callback_data=f"gm:{kind}:go:{lv}:w"),
             InlineKeyboardButton(text="⚫ Qora", callback_data=f"gm:{kind}:go:{lv}:b")],
            [InlineKeyboardButton(text="🎲 Tasodifiy", callback_data=f"gm:{kind}:go:{lv}:r")],
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data=f"gm:{kind}:bot")]])
        await call.message.edit_text(f"{GAME_LEVELS[lv]} — rangni tanlang:", reply_markup=kb)
    elif act == "go":
        await game_start_bot(call, kind, int(parts[3]), parts[4])
    elif act == "fr":
        uid = call.from_user.id
        m = Match(kind)
        m.p["w"] = uid
        m.names["w"] = call.from_user.first_name or "O'yinchi"
        GAMES[m.gid] = m
        tag = await bot_tag()
        link = f"https://t.me/{tag.lstrip('@')}?start=g_{m.gid}"
        share = "https://t.me/share/url?url=" + quote(link) + "&text=" + quote(f"{GAME_NAME[m.kind]} o'ynaymizmi? Bosing 👇")
        m.msgs[uid] = call.message.message_id
        await call.message.edit_text(
            f"👥 <b>Do'st bilan {GAME_NAME[kind]}</b>\n━━━━━━━━━━━━━━━\n⏳ <b>Do'st kutilmoqda…</b>\n\n"
            f"«📤 Do'stga yuborish» tugmasini bosing. Do'stingiz havolani ochishi bilan o'yin <b>o'zi boshlanadi</b> "
            f"(siz oq donalar bilan boshlaysiz).\n\n<code>{link}</code>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📤 Do'stga yuborish", url=share)],
                [InlineKeyboardButton(text="🔙 Orqaga", callback_data=f"gm:{kind}:menu")]]),
            parse_mode="HTML")


async def game_join(message, gid):
    m = GAMES.get(gid)
    uid = message.from_user.id
    if not m or m.over:
        await message.answer("⚠️ Bu o'yin havolasi eskirgan yoki o'yin tugagan.", reply_markup=main_menu)
        return
    if m.p["w"] == uid:
        await message.answer("🙂 O'zingiz bilan o'ynay olmaysiz — havolani do'stingizga yuboring.")
        return
    if m.p["b"] is not None and m.p["b"] != uid:
        await message.answer("⚠️ Bu o'yinda allaqachon ikkita o'yinchi bor.")
        return
    m.p["b"] = uid
    m.names["b"] = message.from_user.first_name or "O'yinchi"
    tag = await bot_tag()
    msg = await message.answer(match_text(m, uid, tag), reply_markup=match_kb(m, uid), parse_mode="HTML")
    m.msgs[uid] = msg.message_id
    await match_push(m, notify_uid=m.p["w"])


def _env(name, default=""):
    return (os.environ.get(name) or default).strip().strip('"').strip("'")


AI_KEY = _env("GEMINI_API_KEY") or _env("GOOGLE_API_KEY")
AI_MODEL = _env("GEMINI_MODEL", "gemini-3.8-flash")
AI_BASE_URL = _env("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com").rstrip("/")
AI_PROXY = _env("GEMINI_PROXY") or None
AI_FALLBACK_MODELS = ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-2.5-flash-lite")
DL_FREE_PER_DAY, DL_PAID_PER_DAY = 110, 110
AI_FREE_PER_DAY, AI_PAID_PER_DAY = 110, 110
TR_PER_DAY = 110


@dp.message(F.text.startswith("/aitest"), F.from_user.id == ADMIN_ID)
async def admin_ai_test(message: types.Message, state: FSMContext):
    """Admin: Gemini serverdan ishlayaptimi (region, kalit, model) — tezkor tashxis."""
    await state.clear()
    host = re.sub(r"^https?://", "", AI_BASE_URL)
    proxy = "bor" if (AI_PROXY or os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")) else "yo'q"
    lines = ["🔎 Gemini tashxisi", f"🔑 Kalit: {'bor' if AI_KEY else 'YOQ'}",
             f"🤖 Model: {AI_MODEL}", f"🌐 Manzil: {host}", f"🛡 Proksi: {proxy}"]
    if not AI_KEY:
        lines.append("❌ GEMINI_API_KEY Render sozlamalarida yo'q.")
        await message.answer("\n".join(lines))
        return
    t0 = time.time()
    try:
        out = await ai_complete("Reply with one short word.", "Say OK", max_tokens=30)
        lines.append(f"✅ Matn so'rovi ishlayapti ({time.time() - t0:.1f}s): {out[:40]}")
        lines.append("🎤 Audioni sinash uchun «Musiqa topish 🎵» ga ovozli xabar yuboring.")
    except Exception as e:
        kind = getattr(e, "kind", "other")
        lines.append(f"❌ Xato turi: {kind}")
        lines.append(str(getattr(e, "detail", e))[:350])
        if kind == "location":
            lines.append("💡 Server joylashgan hudud qo'llab-quvvatlanmaydi. Render'da GEMINI_BASE_URL (relay) yoki GEMINI_PROXY qo'ying, "
                         "yoki servisni boshqa hududda (Frankfurt/Oregon/Singapore) qayta yarating.")
        elif kind == "key":
            lines.append("💡 Kalitni aistudio.google.com dan qayta oling va GEMINI_API_KEY ga qo'ying.")
        elif kind == "model":
            lines.append("💡 Render'dagi GEMINI_MODEL o'zgaruvchisini o'chiring yoki gemini-3.8-flash qiling.")
        elif kind == "quota":
            lines.append("💡 Bepul limit tugagan. Biroz kuting yoki Google AI Studio'da billing yoqing.")
    await message.answer("\n".join(lines))


@dp.message(F.text.startswith("/yttest"), F.from_user.id == ADMIN_ID)
async def admin_yt_test(message: types.Message, state: FSMContext):
    """Admin: /yttest <youtube havola> — har bir usulni alohida sinab, aniq xatoni ko'rsatadi."""
    await state.clear()
    parts = (message.text or "").split(maxsplit=1)
    url = parts[1].strip() if len(parts) > 1 else "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    try:
        import yt_dlp
        ver = yt_dlp.version.__version__
    except Exception as e:
        await message.answer(f"yt-dlp yo'q: {e}")
        return
    import shutil
    import tempfile
    lines = [f"🔎 yt-dlp {ver}", f"🍪 Cookie: {'bor' if _ytdlp_cookiefile() else 'YOQ'}",
             f"🟢 JS muhit: {'deno' if shutil.which('deno') else ('node' if shutil.which('node') else 'YOQ')}", f"🔗 {url[:80]}", ""]
    st = await message.answer("⏳ Sinab ko'ryapman…")
    for name, clients, use_ck in _YT_STRATEGIES:
        tmp = tempfile.mkdtemp(prefix="yt_")
        try:
            extra = {"extractor_args": {"youtube": {"player_client": clients}}} if clients else None
            path, info = await asyncio.wait_for(asyncio.to_thread(_dl_one, url, "a", tmp, extra, use_ck), timeout=120)
            lines.append(f"✅ {name}: ishladi ({os.path.getsize(path) // 1024} KB)")
            break
        except Exception as e:
            lines.append(f"❌ {name}: {str(e).strip()[:230]}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    try:
        await st.delete()
    except Exception:
        pass
    await message.answer("\n".join(lines)[:4000])


DL_URL_RE = re.compile(r"https?://\S+")
dl_pending = {}
dl_sem = asyncio.Semaphore(4)


class DlState(StatesGroup):
    waiting = State()


class MusicState(StatesGroup):
    waiting = State()


def day_quota(u_data, key, limit):
    """Kunlik limit: (ruxsat bormi, ishlatilgani). Ruxsat bo'lsa hisoblagichni oshiradi."""
    today = apk_now().strftime("%Y-%m-%d")
    if u_data.get(key + "_day") != today:
        u_data[key + "_day"], u_data[key + "_n"] = today, 0
    if u_data.get(key + "_n", 0) >= limit:
        return False, u_data[key + "_n"]
    u_data[key + "_n"] = u_data.get(key + "_n", 0) + 1
    save_db(db)
    return True, u_data[key + "_n"]


def is_paid_user(u_data):
    return bool(get_active_paid_plan(u_data))


_COOKIE_CACHE = {"path": None, "sig": None}


def _ytdlp_cookiefile():
    """Instagram/YouTube serverni bloklasa: YTDLP_COOKIES_B64 (base64) yoki YTDLP_COOKIES (Netscape matn) orqali kirish."""
    raw_b64, raw = _env("YTDLP_COOKIES_B64"), os.environ.get("YTDLP_COOKIES", "")
    sig = hash((raw_b64, raw))
    if _COOKIE_CACHE["path"] and _COOKIE_CACHE["sig"] == sig and os.path.exists(_COOKIE_CACHE["path"]):
        return _COOKIE_CACHE["path"]
    try:
        if raw_b64:
            data = base64.b64decode(raw_b64)
        elif raw.strip():
            data = raw.replace("\\n", "\n").encode("utf-8")
        else:
            return None
        # Windows qator oxirlari (CRLF) va bosh bo'sh joylar cookie faylini buzadi -> tozalaymiz
        txt = data.decode("utf-8", "ignore").replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff \n\t")
        if not txt.startswith("# Netscape HTTP Cookie File") and not txt.startswith("# HTTP Cookie File"):
            txt = "# Netscape HTTP Cookie File\n" + txt
        data = txt.encode("utf-8")
        with open("cookies.txt", "wb") as f:
            f.write(data)
        _COOKIE_CACHE.update(path="cookies.txt", sig=sig)
        return "cookies.txt"
    except Exception as e:
        print("Cookie faylini yozib bo'lmadi:", e)
        return None


def _cookie_tmp():
    """yt-dlp cookie faylini yopilganda qayta yozadi (sessiyani buzishi mumkin) — shuning uchun har safar NUSXA beramiz."""
    import shutil
    import tempfile
    cf = _ytdlp_cookiefile()
    if not cf:
        return None
    fd, p = tempfile.mkstemp(prefix="ck_", suffix=".txt")
    os.close(fd)
    shutil.copyfile(cf, p)
    return p


_dl_reported = [0.0]


_AD_RE = re.compile(r"[\(\[]?\s*(?:https?://)?(?:www\.)?[\w-]+\.(?:net|com|ru|org|uz|me|fm|info|biz|su|tv|cc|io|xyz)\b[^\s)\]]*\s*[\)\]]?", re.I)


def clean_title(t):
    """Sarlavhadagi sayt reklamalari (zaycev.net kabi) va ortiqcha belgilarni olib tashlaydi."""
    t = _AD_RE.sub(" ", t or "")
    t = re.sub(r"\s*(?:\.{2,}|…)\s*$", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -–—|•·")
    return t or "Qo'shiq"


_YT = {"down_until": 0.0}


def _yt_alive():
    return time.time() >= _YT["down_until"]


def _yt_mark(err):
    """YouTube serverni bloklagan bo'lsa, 15 daqiqa uni o'tkazib yuboradi (kutib vaqt yo'qotmaymiz)."""
    m = str(err).lower()
    if any(k in m for k in ("sign in", "not a bot", "403", "429", "timed out", "timeout", "confirm", "unable to download", "blocked")):
        _YT["down_until"] = time.time() + 900


def _ensure_js_runtime():
    """YouTube formatlarini ochish uchun JavaScript muhiti (deno) kerak. Yo'q bo'lsa, ./bin ga yuklab oladi."""
    import shutil
    import platform
    import zipfile
    import urllib.request
    if shutil.which("deno") or shutil.which("node"):
        return
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bin")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "deno")
    if not os.path.exists(p):
        arch = "aarch64" if platform.machine().lower() in ("aarch64", "arm64") else "x86_64"
        zp = os.path.join(d, "deno.zip")
        urllib.request.urlretrieve(f"https://github.com/denoland/deno/releases/latest/download/deno-{arch}-unknown-linux-gnu.zip", zp)
        with zipfile.ZipFile(zp) as z:
            z.extract("deno", d)
        os.chmod(p, 0o755)
        os.remove(zp)
        print("deno o'rnatildi")
    os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


async def update_ytdlp_bg():
    """yt-dlp ni ishga tushganda va har 12 soatda yangilaydi: YouTube/Instagram tez-tez o'zgaradi, eski versiya sekin va xatoli ishlaydi."""
    def work():
        try:
            _ensure_js_runtime()
        except Exception as e:
            print("JS runtime o'rnatilmadi:", repr(e)[:150])
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "-U", "--pre", "--no-cache-dir", "--quiet", "yt-dlp[default]"],
                           timeout=180, check=False, capture_output=True)
            for m in [m for m in list(sys.modules) if m == "yt_dlp" or m.startswith("yt_dlp.")]:
                del sys.modules[m]
            import yt_dlp
            print("yt-dlp versiyasi:", yt_dlp.version.__version__)
        except Exception as e:
            print("yt-dlp yangilanmadi:", repr(e)[:150])
    while True:
        await asyncio.to_thread(work)
        await asyncio.sleep(12 * 3600)


def _flat_search(prefix, q, n=10):
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True,
            "socket_timeout": 5, "retries": 0, "extractor_retries": 0}
    cf = _cookie_tmp()
    if cf:
        opts["cookiefile"] = cf
    if _env("YTDLP_PROXY"):
        opts["proxy"] = _env("YTDLP_PROXY")
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"{prefix}{n}:{q}", download=False)
    finally:
        if cf:
            try:
                os.remove(cf)
            except OSError:
                pass
    out = []
    for e in (info or {}).get("entries") or []:
        url = e.get("url") or e.get("webpage_url")
        if url and not url.startswith("http") and e.get("id"):
            url = "https://www.youtube.com/watch?v=" + e["id"]
        if not url:
            continue
        out.append({"title": clean_title(e.get("title")), "dur": int(e.get("duration") or 0), "url": url, "src": prefix})
    return out


_search_cache = {}


async def music_search(q):
    """YouTube va SoundCloud parallel. Birinchi natija kelishi bilan 1.2 soniya kutib qaytaradi. Natijalar 30 daqiqa keshlanadi."""
    key = re.sub(r"\s+", " ", q.lower().strip())
    hit = _search_cache.get(key)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    prefixes = ["scsearch"] + (["ytsearch"] if _yt_alive() else [])
    tasks = {asyncio.ensure_future(asyncio.wait_for(asyncio.to_thread(_flat_search, p, q, 10), 6)): p for p in prefixes}
    pending, found = set(tasks), {}
    while pending:
        done, pending = await asyncio.wait(pending, timeout=(0.6 if found else None), return_when=asyncio.FIRST_COMPLETED)
        if not done:
            break
        for d in done:
            p = tasks[d]
            try:
                r = d.result()
            except Exception as e:
                print("Qidiruv xatosi:", p, repr(e)[:160])
                if p == "ytsearch":
                    _yt_mark(e)
                continue
            if r:
                found[p] = r
                if p == "ytsearch":
                    _YT["down_until"] = 0.0
    for t in pending:
        t.cancel()
    lists = [found[p] for p in ("ytsearch", "scsearch") if p in found]
    out, seen = [], set()
    for i in range(10):
        for lst in lists:
            if i < len(lst) and lst[i]["url"] not in seen:
                seen.add(lst[i]["url"])
                out.append(lst[i])
    out = out[:20]
    if out:
        _search_cache[key] = (time.time(), out)
        if len(_search_cache) > 200:
            _search_cache.pop(next(iter(_search_cache)))
    return out


music_results = {}
music_prefetch = {}


def _prefetch_drop(uid, only=None):
    """Oldindan yuklangan faylni (ishlatilmagan bo'lsa) tozalaydi."""
    import shutil
    pf = music_prefetch.get(uid)
    if not pf or (only is not None and pf["task"] is not only):
        return
    music_prefetch.pop(uid, None)
    t = pf["task"]
    if t.done():
        if not t.cancelled() and t.exception() is None:
            shutil.rmtree(t.result()[2], ignore_errors=True)
    else:
        t.add_done_callback(lambda f: (not f.cancelled() and f.exception() is None) and shutil.rmtree(f.result()[2], ignore_errors=True))


def _mm(sec):
    return f"{sec // 60}:{sec % 60:02d}" if sec else ""


def music_view(uid):
    d = music_results[uid]
    items, page = d["items"], d["page"]
    chunk = items[page * 10:(page + 1) * 10]
    lines = [f"🔍 <code>{esc(d['q'][:80])}</code>", ""]
    for i, it in enumerate(chunk, 1):
        lines.append(f"<b>{i}.</b> {esc(it['title'][:70])}  <b>{_mm(it['dur'])}</b>")
    nums = [InlineKeyboardButton(text=str(i), callback_data=f"ms:{page * 10 + i - 1}") for i in range(1, len(chunk) + 1)]
    rows = [nums[i:i + 5] for i in range(0, len(nums), 5)]
    nav = [InlineKeyboardButton(text="⬅️", callback_data="msp:-1"), InlineKeyboardButton(text="❌", callback_data="msx"),
           InlineKeyboardButton(text="➡️", callback_data="msp:1")]
    rows.append(nav)
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


async def music_show_list(message, text, st=None):
    """Qo'shiq nomi bo'yicha 10 ta natija ro'yxati (raqamli tugmalar bilan)."""
    uid = message.from_user.id
    try:
        items = await music_search(text[:120])
    except Exception as e:
        print("music_search:", repr(e)[:200])
        items = []
    if st:
        try:
            await st.delete()
        except Exception:
            pass
    if not items:
        u_data = get_user_data(uid)
        quota_refund(u_data, "dl")
        await message.answer("😕 Hech narsa topilmadi. Boshqacha yozib ko'ring (artist + qo'shiq nomi).")
        return
    music_results[uid] = {"q": text, "items": items, "page": 0}
    t, kb = music_view(uid)
    await message.answer(t, reply_markup=kb, parse_mode="HTML")
    top = items[0]
    if dl_sem._value > 0 and (top["src"] != "ytsearch" or _yt_alive()):
        _prefetch_drop(uid)
        task = asyncio.ensure_future(_fetch_only(top["url"], "a"))
        music_prefetch[uid] = {"url": top["url"], "task": task}
        asyncio.get_running_loop().call_later(300, _prefetch_drop, uid, task)


@dp.callback_query(F.data.startswith("msp:"))
async def music_page_cb(call: types.CallbackQuery):
    d = music_results.get(call.from_user.id)
    if not d:
        await call.answer("Ro'yxat eskirdi, qayta qidiring.", show_alert=True)
        return
    pages = max(1, (len(d["items"]) + 9) // 10)
    d["page"] = (d["page"] + int(call.data.split(":")[1])) % pages
    t, kb = music_view(call.from_user.id)
    await call.answer()
    try:
        await call.message.edit_text(t, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass


@dp.callback_query(F.data == "msx")
async def music_close_cb(call: types.CallbackQuery):
    music_results.pop(call.from_user.id, None)
    _prefetch_drop(call.from_user.id)
    await call.answer()
    try:
        await call.message.delete()
    except Exception:
        pass


@dp.callback_query(F.data.startswith("ms:"))
async def music_pick_cb(call: types.CallbackQuery):
    d = music_results.get(call.from_user.id)
    try:
        it = d["items"][int(call.data.split(":")[1])]
    except Exception:
        await call.answer("Ro'yxat eskirdi, qayta qidiring.", show_alert=True)
        return
    await call.answer("⏳ Yuklanmoqda…")
    uid, idx = call.from_user.id, int(call.data.split(":")[1])
    pf, pre = music_prefetch.get(uid), None
    if pf and idx == 0 and pf["url"] == it["url"]:
        music_prefetch.pop(uid, None)
        pre = pf["task"]
    else:
        _prefetch_drop(uid)
    st = await call.message.answer(f"⏳ «{esc(it['title'][:50])}» yuklanmoqda…", parse_mode="HTML")
    if it["src"] == "ytsearch" and not _yt_alive() and pre is None:
        ok = await dl_send(call.message.chat.id, "scsearch1:" + it["title"], "a", st)
        return
    ok = await dl_send(call.message.chat.id, it["url"], "a", st, pre=pre)
    if not ok and it["src"] == "ytsearch":
        st = await call.message.answer("🔁 Boshqa manbadan urinib ko'ryapman…")
        await dl_send(call.message.chat.id, "ytsearch1:" + it["title"], "a", st)


_YT_URL_RE = re.compile(r"(?:youtube\.com|youtu\.be|music\.youtube\.com)", re.I)
_YT_CLIENT_CHAIN = [None, ["mweb", "web_safari"], ["tv", "web_embedded"]]   # cookie bilan ishlaydigan mijozlar
_NO_RETRY = ("private video", "video unavailable", "this video is unavailable", "does not pass", "unsupported url", "copyright", "has been removed", "terminated")
# (nom, player_client, cookie ishlatilsinmi). Cookie bilan ishlamaydigan mijozlar (android_vr...) cookie'siz sinab ko'riladi.
_YT_STRATEGIES = [
    ("default+cookie", None, True),
    ("tv,web_safari+cookie", ["tv", "web_safari"], True),
    ("mweb+cookie", ["mweb"], True),
    ("android_vr", ["android_vr", "tv_simply"], False),
    ("web_embedded", ["web_embedded"], False),
    ("default (cookie'siz)", None, False),
]


def _cobalt_download(url, mode, outdir):
    """Zaxira: o'zingizning Cobalt serveringiz (COBALT_API_URL, ixtiyoriy COBALT_API_KEY). Yo'q bo'lsa None."""
    api = _env("COBALT_API_URL")
    if not api:
        return None
    import urllib.request
    headers = {"Accept": "application/json", "Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
    if _env("COBALT_API_KEY"):
        headers["Authorization"] = "Api-Key " + _env("COBALT_API_KEY")
    body = json.dumps({"url": url, "downloadMode": "audio" if mode == "a" else "auto", "videoQuality": "720", "audioFormat": "mp3"}).encode()
    with urllib.request.urlopen(urllib.request.Request(api.rstrip("/") + "/", data=body, headers=headers, method="POST"), timeout=20) as r:
        d = json.loads(r.read())
    if d.get("status") not in ("tunnel", "redirect") or not d.get("url"):
        return None
    fname = re.sub(r"[^\w.\- ]", "_", d.get("filename") or ("audio.mp3" if mode == "a" else "video.mp4"))[:80]
    path = os.path.join(outdir, fname)
    total = 0
    with urllib.request.urlopen(urllib.request.Request(d["url"], headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r, open(path, "wb") as f:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            total += len(chunk)
            if total > 49 * 1024 * 1024:
                raise RuntimeError("fayl 50 MB dan katta")
            f.write(chunk)
    return path, {"title": os.path.splitext(fname)[0], "duration": 0}


def _dl_sync(target, mode, outdir):
    """Havola bo'lsa — to'g'ridan-to'g'ri (YouTube bo'lsa bir necha mijoz/cookie kombinatsiyasi, keyin Cobalt). Qo'shiq nomi bo'lsa: YouTube, bo'lmasa SoundCloud."""
    if not target.startswith("ytsearch1:"):
        if not _YT_URL_RE.search(target):
            return _dl_one(target, mode, outdir)
        errs = []
        for name, clients, use_ck in _YT_STRATEGIES:
            try:
                extra = {"extractor_args": {"youtube": {"player_client": clients}}} if clients else None
                return _dl_one(target, mode, outdir, extra, use_cookies=use_ck)
            except Exception as e:
                errs.append(f"[{name}] {str(e).strip()[:220]}")
                print("YouTube urinish xatosi:", errs[-1])
                if any(k in str(e).lower() for k in _NO_RETRY):
                    break
        try:
            r = _cobalt_download(target, mode, outdir)
            if r:
                return r
        except Exception as e:
            errs.append(f"[cobalt] {str(e)[:150]}")
            print("Cobalt xatosi:", str(e)[:160])
        raise RuntimeError(" || ".join(errs) or "noma'lum xato")
    q = target.split(":", 1)[1]
    tries = ([("ytsearch1:" + q, {"extractor_args": {"youtube": {"player_client": ["tv", "mweb", "android_vr"]}}})] if _yt_alive() else []) \
        + [("scsearch1:" + q, None)]
    first_err = None
    for t, extra in tries:
        try:
            return _dl_one(t, mode, outdir, extra)
        except Exception as e:
            print(f"Qidiruv ({t[:2]}) xatosi:", str(e)[:200])
            if t.startswith("ytsearch"):
                _yt_mark(e)
            first_err = first_err or e
    raise first_err


class _DlLog:
    """yt-dlp xabarlarini yig'adi (nega fayl yuklanmaganini bilish uchun)."""
    def __init__(self):
        self.msgs = []

    def debug(self, m):
        if "[download]" not in m or "skip" in m or "does not pass" in m or "larger" in m:
            self.msgs.append(str(m))

    info = debug
    warning = debug

    def error(self, m):
        self.msgs.append(str(m))


def _dl_one(target, mode, outdir, extra=None, use_cookies=True):
    import yt_dlp
    from yt_dlp.utils import match_filter_func
    if mode == "v":
        fmt = ("best[ext=mp4][height<=720][filesize<49M]/best[ext=mp4][height<=720]/best[ext=mp4][filesize<49M]/best[ext=mp4]"
               "/best[height<=720]/best/worst")
    else:
        fmt = "bestaudio[ext=m4a][filesize<49M]/bestaudio[filesize<49M]/bestaudio/best/worst"
    opts = {
        "format": fmt, "outtmpl": os.path.join(outdir, "%(id)s.%(ext)s"), "quiet": True, "no_warnings": True,
        "noplaylist": True, "max_filesize": 49 * 1024 * 1024, "socket_timeout": 12, "retries": 1, "extractor_retries": 1,
        "fragment_retries": 1, "concurrent_fragment_downloads": 8, "http_chunk_size": 10485760,
        "noprogress": True, "cachedir": "/tmp/yt-dlp-cache",
        "js_runtimes": {"deno": {}, "node": {}}, "remote_components": ["ejs:github"],   # YouTube "format not available" xatosi uchun
        "match_filter": match_filter_func("duration <? 1500"), "logger": _DlLog(),
    }
    cf = _cookie_tmp() if use_cookies else None
    if cf:
        opts["cookiefile"] = cf
    if _env("YTDLP_PROXY"):
        opts["proxy"] = _env("YTDLP_PROXY")
    if extra:
        opts.update(extra)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target, download=True)
            if info and info.get("entries"):
                info = info["entries"][0]
            rd = info.get("requested_downloads") or []
            path = rd[0].get("filepath") if rd else ydl.prepare_filename(info)
    finally:
        if cf:
            try:
                os.remove(cf)
            except OSError:
                pass
    if not path or not os.path.exists(path):
        import glob
        files = [f for f in glob.glob(os.path.join(outdir, "*")) if os.path.isfile(f) and not f.endswith((".part", ".ytdl"))]
        if files:
            path = max(files, key=os.path.getmtime)
    if not path or not os.path.exists(path):
        why = " | ".join(m for m in opts["logger"].msgs[-4:])[:350]
        raise RuntimeError("fayl topilmadi" + (": " + why if why else ""))
    return path, info


async def _fetch_only(target, mode):
    """Faqat yuklab oladi: (path, info, tmpdir)."""
    import shutil
    import tempfile
    tmp = tempfile.mkdtemp(prefix="dl_")
    try:
        async with dl_sem:
            path, info = await asyncio.wait_for(asyncio.to_thread(_dl_sync, target, mode, tmp), timeout=240)
        return path, info, tmp
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


async def dl_send(chat_id, target, mode, status_msg=None, pre=None):
    """target: havola yoki 'ytsearch1:nom'. mode: 'v' video | 'a' audio. pre — oldindan yuklanayotgan vazifa. Muvaffaqiyatli bo'lsa True."""
    import shutil
    import tempfile
    tmp = None
    tag = await bot_tag()
    try:
        got = None
        if pre is not None:
            try:
                got = await asyncio.wait_for(asyncio.shield(pre), timeout=60)
            except Exception:
                got = None
        if got:
            path, info, tmp = got
        else:
            tmp = tempfile.mkdtemp(prefix="dl_")
            async with dl_sem:
                path, info = await asyncio.wait_for(asyncio.to_thread(_dl_sync, target, mode, tmp), timeout=240)
        if not path or not os.path.exists(path):
            raise RuntimeError("fayl topilmadi")
        if os.path.getsize(path) > 49.5 * 1024 * 1024:
            await bot.send_message(chat_id, "⚠️ Fayl 50 MB dan katta — Telegram bot orqali yuborishga ruxsat bermaydi.")
            return False
        title = clean_title(info.get("title") or "Fayl")[:150]
        ad = f"\n\n⬇️ {tag} orqali yuklandi" if tag else ""
        f = types.FSInputFile(path)
        if mode == "v":
            try:
                await bot.send_video(chat_id, f, caption=f"🎬 {esc(title)}{ad}", supports_streaming=True, parse_mode="HTML")
            except Exception:
                await bot.send_document(chat_id, types.FSInputFile(path), caption=f"🎬 {esc(title)}{ad}", parse_mode="HTML")
        else:
            ad = f"\n\n🎧 {tag} orqali topildi va yuklandi" if tag else ""
            try:
                await bot.send_audio(chat_id, f, title=title, performer=("" if " - " in title else (info.get("artist") or "")[:60]),
                                     duration=int(info.get("duration") or 0) or None, caption=f"🎵 {esc(title)}{ad}", parse_mode="HTML")
            except Exception:
                await bot.send_document(chat_id, types.FSInputFile(path), caption=f"🎵 {esc(title)}{ad}", parse_mode="HTML")
        return True
    except ImportError:
        await bot.send_message(chat_id, "⚠️ Yuklash moduli o'rnatilmagan. Admin <code>yt-dlp</code> ni requirements.txt ga qo'shishi kerak.", parse_mode="HTML")
    except asyncio.TimeoutError:
        await bot.send_message(chat_id, "⏳ Yuklash juda uzoq cho'zildi. Qisqaroq video yoki boshqa havolani sinab ko'ring.")
    except Exception as e:
        msg = str(e).lower()
        print("Yuklashda xato:", str(e)[:300])
        if time.time() - _dl_reported[0] > 120:
            _dl_reported[0] = time.time()
            try:
                await bot.send_message(ADMIN_ID, f"⚠️ Yuklash xatosi\n{str(target)[:120]}\n\n{str(e)[:1800]}\n\n"
                                       "Tashxis: admin /yttest <havola> yuboring. Cookie eskirgan bo'lsa YTDLP_COOKIES_B64 ni yangilang.")
            except Exception:
                pass
        if ("sign in" in msg or "not a bot" in msg or "login" in msg or "private" in msg or "cookies" in msg
                or "empty media" in msg or "rate-limit" in msg or "rate limit" in msg or "403" in msg or "429" in msg):
            hint = "Sayt bu havolani yuklashga ruxsat bermadi (yopiq/himoyalangan yoki serverni bloklagan). Admin xabardor qilindi."
        elif "requested format is not available" in msg or "po token" in msg or "challenge" in msg or "only images" in msg:
            hint = "YouTube hozir bu videoni serverga bermayapti. Bir ozdan so'ng qayta urinib ko'ring yoki boshqa havola yuboring. Admin xabardor qilindi."
        elif "duration" in msg or "does not pass filter" in msg:
            hint = "Video juda uzun (25 daqiqadan oshmasligi kerak)."
        elif "unsupported url" in msg:
            hint = "Bu havola qo'llab-quvvatlanmaydi."
        else:
            hint = "Yuklab bo'lmadi. Havola ochiq ekanini tekshiring yoki keyinroq urinib ko'ring."
        await bot.send_message(chat_id, f"❌ {hint}")
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        if status_msg:
            try:
                await status_msg.delete()
            except Exception:
                pass
    return False


@dp.message(F.text == "Yuklash 📥")
async def dl_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(DlState.waiting)
    await message.answer(
        "📥 <b>VIDEO / AUDIO YUKLASH</b>\n━━━━━━━━━━━━━━━\n"
        "Havolani yuboring: Instagram, TikTok, YouTube, Facebook, X (Twitter), Pinterest va boshqalar.\n"
        "Men uni <b>video</b> yoki <b>audio</b> qilib yuboraman.\n\n"
        "💡 Havola o'rniga <b>qo'shiq nomini</b> yozsangiz — topib yuboraman.\n\n"
        f"📊 Kuniga: {DL_FREE_PER_DAY} ta (pullik tarifda {DL_PAID_PER_DAY} ta) · Hajm: 50 MB gacha\n"
        "⚖️ Faqat shaxsiy foydalanish uchun — mualliflik huquqiga rioya qiling.",
        reply_markup=cancel_keyboard, parse_mode="HTML")


@dp.message(DlState.waiting)
async def dl_receive(message: types.Message, state: FSMContext):
    text = (message.text or "").strip()
    if text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🎁 Qiziqarli bo'lim", reply_markup=fun_menu)
        return
    if is_menu_text(text):
        await state.clear()
        await message.answer("↩️ Yuklash yopildi. Kerakli tugmani yana bir marta bosing.", reply_markup=fun_menu)
        return
    if not text:
        await message.answer("🔗 Havola yoki qo'shiq nomini yozing.")
        return
    mt = DL_URL_RE.search(text)
    if mt:
        uid = message.from_user.id
        u_data = get_user_data(uid)
        ok, _ = day_quota(u_data, "dl", DL_PAID_PER_DAY if is_paid_user(u_data) else DL_FREE_PER_DAY)
        if not ok:
            await message.answer("⏳ Bugungi yuklash limiti tugadi. Ertaga qaytib keling yoki pullik tarifga o'ting.")
            return
        url = mt.group(0)
        dl_last[uid] = url
        st = await message.answer("⏳ Video yuklanmoqda…")
        if await dl_send(message.chat.id, url, "v", st):
            await message.answer("🎧 Faqat qo'shig'i (audio) kerakmi?", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="🎧 Audioni olish", callback_data="dla")]]))
        else:
            quota_refund(u_data, "dl")
        return
    u_data = get_user_data(message.from_user.id)
    ok, _ = day_quota(u_data, "dl", DL_PAID_PER_DAY if is_paid_user(u_data) else DL_FREE_PER_DAY)
    if not ok:
        await message.answer("⏳ Bugungi yuklash limiti tugadi. Ertaga qaytib keling yoki pullik tarifga o'ting.")
        return
    st = await message.answer(f"🔎 «{esc(text[:60])}» qidirilmoqda…", parse_mode="HTML")
    await music_show_list(message, text, st)


dl_last = {}


@dp.callback_query(F.data == "dla")
async def dl_audio_after(call: types.CallbackQuery):
    url = dl_last.get(call.from_user.id)
    if not url:
        await call.answer("Havola eskirgan, qaytadan yuboring.", show_alert=True)
        return
    await call.answer("⏳ Audio tayyorlanmoqda…")
    try:
        await call.message.delete()
    except Exception:
        pass
    st = await call.message.answer("⏳ Audio tayyorlanmoqda…")
    await dl_send(call.message.chat.id, url, "a", st)


@dp.callback_query(F.data.in_({"dl:v", "dl:a"}))
async def dl_choose(call: types.CallbackQuery):
    uid = call.from_user.id
    url = dl_pending.pop(uid, None)
    if not url:
        await call.answer("Havola eskirgan, qaytadan yuboring.", show_alert=True)
        return
    u_data = get_user_data(uid)
    ok, _ = day_quota(u_data, "dl", DL_PAID_PER_DAY if is_paid_user(u_data) else DL_FREE_PER_DAY)
    if not ok:
        await call.answer("⏳ Bugungi limit tugadi.", show_alert=True)
        return
    await call.answer()
    try:
        await call.message.edit_text("⏳ Yuklanmoqda… (bir necha soniya)")
    except Exception:
        pass
    await dl_send(call.message.chat.id, url, call.data.split(":")[1], call.message)


@dp.message(F.text == "Musiqa topish 🎵")
async def music_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(MusicState.waiting)
    await message.answer(
        "🎵 <b>MUSIQA TOPISH</b>\n━━━━━━━━━━━━━━━\n"
        "Quyidagilardan birini yuboring:\n"
        "✍️ qo'shiq yoki artist <b>nomi</b>\n"
        "🎤 <b>ovozli xabar</b> — qo'shiqdan bir necha so'zni kuylang yoki ayting (10–20 soniya, so'zlar aniq bo'lsin)\n"
        "🎧 audio / video — ichidagi qo'shiqni aniqlashga urinaman\n\n"
        "Topib, <b>yuklab beraman</b> 🎶",
        reply_markup=cancel_keyboard, parse_mode="HTML")


MUSIC_SYSTEM = ("You are a music search assistant. The user sent a short audio clip. It may be: (a) the user SPEAKING and asking for a song or artist by name "
                "(Uzbek, Russian, English or other language) - then query = exactly the name they said; (b) a song playing, or someone singing/humming it - "
                "then identify it; (c) unclear. Reply with ONLY one JSON object: {\"artist\": \"\", \"title\": \"\", \"query\": \"\", \"heard\": \"\", \"confidence\": 0}. "
                "heard = the exact words you hear (max 150 characters, original language, Uzbek in Latin script). "
                "query = the best search text: 'Artist Title' if you recognise the song, otherwise the name the user said, otherwise the words heard. "
                "confidence = 0-100 how sure you are about artist and title (leave artist/title empty if below 50). Never invent a song.")


MUSIC_SYSTEM_NOLYRICS = ("You identify songs from audio. Reply with ONLY one JSON object: {\"artist\": \"\", \"title\": \"\", \"confidence\": 0}. "
                         "Do NOT quote any lyrics. confidence = 0-100 how sure you are. If you are not sure, leave artist and title empty. Never invent a song.")


async def identify_song(data, mime):
    """Audio -> (artist, title, query, confidence). Mualliflik filtri bo'lsa, so'zlarsiz qayta so'raydi."""
    try:
        raw = await ai_complete(MUSIC_SYSTEM, "Listen to this audio and return the JSON.", max_tokens=1024,
                                media=(data, mime), json_mode=True, temp=0.0, fast=True)
    except GeminiError as e:
        if e.kind not in ("blocked", "empty"):
            raise
        raw = await ai_complete(MUSIC_SYSTEM_NOLYRICS, "Identify the song in this audio. Do not quote lyrics.",
                                max_tokens=512, media=(data, mime), json_mode=True, fast=True)
    try:
        d = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception:
        return parse_song_json(raw)
    try:
        conf = int(float(d.get("confidence") or 0))
    except Exception:
        conf = 0
    return (str(d.get("artist") or "").strip(), str(d.get("title") or "").strip(),
            str(d.get("query") or d.get("heard") or "").strip(), conf)


def parse_song_json(txt):
    txt = re.sub(r"^```(?:json)?|```$", "", (txt or "").strip(), flags=re.M).strip()
    try:
        d = json.loads(txt)
    except Exception:
        m = re.search(r"\{.*\}", txt, re.S)
        try:
            d = json.loads(m.group(0)) if m else {}
        except Exception:
            d = {}
    if not isinstance(d, dict):
        d = {}

    def f(k):
        return re.sub(r"\s+", " ", str(d.get(k) or "")).strip()[:120]
    try:
        conf = int(float(d.get("confidence") or 0))
    except Exception:
        conf = 0
    return f("artist"), f("title"), f("lyrics"), conf


@dp.message(MusicState.waiting)
async def music_receive(message: types.Message, state: FSMContext):
    text = (message.text or "").strip()
    if text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🎁 Qiziqarli bo'lim", reply_markup=fun_menu)
        return
    if is_menu_text(text):
        await state.clear()
        await message.answer("↩️ Musiqa qidirish yopildi. Kerakli tugmani yana bir marta bosing.", reply_markup=fun_menu)
        return
    u_data = get_user_data(message.from_user.id)
    media = message.voice or message.audio or message.video_note or message.video
    if media:
        if not AI_KEY:
            await message.answer(AI_OFF_TEXT, parse_mode="HTML")
            return
        if (getattr(media, "file_size", 0) or 0) > 15 * 1024 * 1024:
            await message.answer("⚠️ Fayl katta (15 MB gacha bo'lishi kerak). 10–20 soniyalik parcha yetarli.")
            return
        ok, _ = day_quota(u_data, "dl", DL_PAID_PER_DAY if is_paid_user(u_data) else DL_FREE_PER_DAY)
        if not ok:
            await message.answer("⏳ Bugungi limit tugadi. Ertaga qaytib keling yoki pullik tarifga o'ting.")
            return
        mime = gemini_mime(getattr(media, "mime_type", None) or ("audio/ogg" if message.voice else ("video/mp4" if (message.video_note or message.video) else "audio/mpeg")))
        st = await message.answer("🎧 Tinglayapman…")
        artist = title = lyrics = ""
        conf = 0
        try:
            buf = io.BytesIO()
            await bot.download(media, destination=buf)
            artist, title, lyrics, conf = await identify_song(buf.getvalue(), mime)
        except GeminiError as e:
            print("Musiqa aniqlashda Gemini xatosi:", e)
            if e.kind not in ("blocked", "empty"):
                quota_refund(u_data, "dl")
                await ai_report_admin(e)
                try:
                    await st.edit_text(gemini_user_text(e))
                except Exception:
                    pass
                return
        except Exception as e:
            print("Musiqa aniqlashda xato:", e)
            quota_refund(u_data, "dl")
            try:
                await st.edit_text("❌ Audioni yuklab olib yoki tahlil qilib bo'lmadi. Qayta urinib ko'ring.")
            except Exception:
                pass
            return
        if getattr(media, "duration", None) is not None and media.duration < 2:
            quota_refund(u_data, "dl")
            await st.edit_text("🎤 Ovoz juda qisqa. 3–20 soniya, aniq gapirib yoki kuylab yuboring.")
            return
        if title and conf >= 50:
            query = f"{artist} {title}".strip()
            shown = f"✅ Ehtimol: <b>{esc(artist + ' — ' if artist else '')}{esc(title)}</b>"
        elif lyrics:
            query = lyrics[:100]
            shown = f"🎤 Eshitganim: <i>«{esc(lyrics[:100])}»</i>\n🔎 Shu bo'yicha qidiryapman…"
        else:
            try:
                await st.edit_text("😕 Aniqlay olmadim. Aniqroq (10–20 soniya, so'zlar tushunarli) yozib yuboring yoki qo'shiq nomini yozing.")
            except Exception:
                pass
            return
        await message.answer(shown, parse_mode="HTML")
        await music_show_list(message, query, st)
        return
    if not text:
        await message.answer("✍️ Qo'shiq nomini yozing yoki ovozli xabar yuboring.")
        return
    ok, _ = day_quota(u_data, "dl", DL_PAID_PER_DAY if is_paid_user(u_data) else DL_FREE_PER_DAY)
    if not ok:
        await message.answer("⏳ Bugungi limit tugadi. Ertaga qaytib keling yoki pullik tarifga o'ting.")
        return
    st = await message.answer(f"🔎 «{esc(text[:60])}» qidirilmoqda…", parse_mode="HTML")
    await music_show_list(message, text, st)


class QrState(StatesGroup):
    waiting = State()


def _qr_png(data):
    try:
        import qrcode
    except ImportError:
        return None
    img = qrcode.make(data, box_size=12, border=3)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


async def make_qr(data):
    png = await asyncio.to_thread(_qr_png, data)
    if png:
        return png
    url = "https://api.qrserver.com/v1/create-qr-code/?size=800x800&margin=12&data=" + quote(data)
    async with aiohttp.ClientSession() as s:
        async with s.get(url, timeout=aiohttp.ClientTimeout(total=25)) as r:
            if r.status == 200:
                return await r.read()
    return None


@dp.message(F.text == "QR kod 🔳")
async def qr_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(QrState.waiting)
    await message.answer("🔳 <b>QR KOD</b>\n━━━━━━━━━━━━━━━\nMatn, havola, telefon raqam, Wi-Fi ma'lumoti — istagan narsani yuboring, "
                         "men uni <b>QR kodga</b> aylantiraman.", reply_markup=cancel_keyboard, parse_mode="HTML")


@dp.message(QrState.waiting)
async def qr_receive(message: types.Message, state: FSMContext):
    text = (message.text or "").strip()
    if text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🎁 Qiziqarli bo'lim", reply_markup=fun_menu)
        return
    if is_menu_text(text):
        await state.clear()
        await message.answer("↩️ QR yopildi. Kerakli tugmani yana bir marta bosing.", reply_markup=fun_menu)
        return
    if not text or len(text) > 1500:
        await message.answer("✍️ 1 dan 1500 gacha belgidan iborat matn yuboring.")
        return
    try:
        png = await make_qr(text)
    except Exception as e:
        print("QR xatosi:", e)
        png = None
    if not png:
        await message.answer("❌ QR yaratib bo'lmadi, keyinroq urinib ko'ring.")
        return
    tag = await bot_tag()
    await message.answer_photo(BufferedInputFile(png, "qr.png"),
                               caption=f"🔳 QR kod tayyor!\n\n🔳 {tag} orqali yaratildi".strip())
    await message.answer("Yana matn yuborishingiz mumkin yoki «⬅️ Bekor qilish» ni bosing.")


class GeminiError(Exception):
    """kind: no_key | location | key | quota | overload | model | blocked | empty | network | other"""

    def __init__(self, kind, detail=""):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail = kind, detail


_GEMINI_MIME_FIX = {
    "audio/mp4": "audio/aac", "audio/x-m4a": "audio/aac", "audio/m4a": "audio/aac", "audio/x-aac": "audio/aac",
    "audio/x-wav": "audio/wav", "audio/wave": "audio/wav", "audio/vnd.wave": "audio/wav",
    "audio/x-flac": "audio/flac", "audio/opus": "audio/ogg", "audio/x-ogg": "audio/ogg",
    "audio/vorbis": "audio/ogg", "application/ogg": "audio/ogg", "audio/x-mpeg": "audio/mp3",
}


def gemini_mime(mime):
    mime = (mime or "").lower().split(";")[0].strip()
    return _GEMINI_MIME_FIX.get(mime, mime or "audio/ogg")


_GEMINI_USER_TEXT = {
    "no_key": "⚠️ Sun'iy intellekt xizmati hali ulanmagan.",
    "location": "🌍 Sun'iy intellekt xizmati hozir serverimiz joylashgan hududda ishlamayapti. Admin xabardor qilindi — keyinroq urinib ko'ring.",
    "key": "🔑 Sun'iy intellekt kaliti yaroqsiz. Admin xabardor qilindi.",
    "quota": "⏳ Sun'iy intellekt hozir band (limit). 1–2 daqiqadan keyin qayta urinib ko'ring.",
    "overload": "⏳ Sun'iy intellekt serveri band. Birozdan keyin qayta urinib ko'ring.",
    "model": "⚙️ Sun'iy intellekt modeli topilmadi. Admin xabardor qilindi.",
    "blocked": "🚫 Buni qayta ishlay olmadim (mualliflik yoki xavfsizlik filtri). Boshqa parcha yuborib ko'ring.",
    "empty": "😕 Sun'iy intellekt bo'sh javob qaytardi. Qayta urinib ko'ring.",
    "network": "🌐 Sun'iy intellekt serveriga ulanib bo'lmadi. Birozdan keyin qayta urinib ko'ring.",
    "other": "❌ Sun'iy intellekt xatosi. Birozdan keyin qayta urinib ko'ring.",
}


def gemini_user_text(e):
    return _GEMINI_USER_TEXT.get(getattr(e, "kind", "other"), _GEMINI_USER_TEXT["other"])


_ai_reported = {}


async def ai_report_admin(e):
    """Jiddiy Gemini xatosini (region, kalit, model, ulanish) adminga 1 soatda 1 marta yozadi."""
    kind = getattr(e, "kind", "other")
    if kind in ("quota", "overload", "blocked", "empty", "no_key"):
        return
    now = time.time()
    if now - _ai_reported.get(kind, 0) < 3600:
        return
    _ai_reported[kind] = now
    try:
        await bot.send_message(ADMIN_ID, f"⚠️ Gemini xatosi [{kind}]\n{str(getattr(e, 'detail', e))[:300]}\n\nTekshirish: /aitest")
    except Exception:
        pass


def quota_refund(u_data, key):
    """Sun'iy intellekt xato bersa, foydalanuvchining kunlik limiti behuda sarflanmasin."""
    if u_data.get(key + "_n", 0) > 0:
        u_data[key + "_n"] -= 1
        save_db(db)


async def _gemini_one(s, model, system, parts_in, max_tokens, json_mode, temp=None, fast=False):
    """Bitta model bilan so'rov. Muvaffaqiyatda matn qaytaradi, aks holda GeminiError."""
    cfg = {"maxOutputTokens": max_tokens, "temperature": temp if temp is not None else (0.2 if json_mode else 0.7)}
    if json_mode:
        cfg["responseMimeType"] = "application/json"
    if "2.5" in model and "pro" not in model:
        cfg["thinkingConfig"] = {"thinkingBudget": 0}
    elif "2.5" not in model:
        cfg["maxOutputTokens"] = max_tokens + 2048
        if fast and "pro" not in model:
            cfg["thinkingConfig"] = {"thinkingLevel": "minimal"}   # 400 bo'lsa pastda avtomatik olib tashlanadi
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": parts_in}],
        "generationConfig": cfg,
    }
    url = f"{AI_BASE_URL}/v1beta/models/{model}:generateContent"
    headers = {"x-goog-api-key": AI_KEY, "content-type": "application/json"}
    for attempt in range(2):
        try:
            async with s.post(url, json=payload, headers=headers, proxy=AI_PROXY) as r:
                status = r.status
                raw = await r.text()
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            if attempt == 0:
                await asyncio.sleep(1.5)
                continue
            raise GeminiError("network", f"{type(e).__name__}: {e}"[:250])
        try:
            data = json.loads(raw)
        except Exception:
            data = {"raw": raw[:300]}
        if status == 200:
            break
        err = data.get("error") if isinstance(data, dict) else None
        msg = str((err or {}).get("message") or data)[:300] if isinstance(err, dict) or err is None else str(err)[:300]
        low = msg.lower()
        if "location is not supported" in low or "not available in your country" in low or "unsupported location" in low:
            raise GeminiError("location", msg)
        if status in (401, 403) or ("api key" in low and ("not valid" in low or "expired" in low or "invalid" in low)):
            raise GeminiError("key", f"{status}: {msg}")
        if status == 404:
            raise GeminiError("model", f"{model}: {msg}")
        if status == 429:
            raise GeminiError("quota", f"{model}: {msg}")
        if status in (500, 502, 503, 504):
            if attempt == 0:
                await asyncio.sleep(2.5)
                continue
            raise GeminiError("overload", f"{status}: {msg}")
        if status == 400 and "thinking" in low and "thinkingConfig" in cfg and attempt == 0:
            cfg.pop("thinkingConfig", None)
            continue
        raise GeminiError("other", f"{status}: {msg}")
    cands = data.get("candidates") or []
    if not cands:
        raise GeminiError("blocked", f"promptFeedback={data.get('promptFeedback')}"[:250])
    cand = cands[0]
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if text:
        return text
    reason = str(cand.get("finishReason") or "")
    if reason in ("RECITATION", "SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
        raise GeminiError("blocked", reason)
    raise GeminiError("empty", reason or "bo'sh javob")


_models_cache = {"at": 0, "list": []}


async def _discover_models(s):
    """Google'dan hozir mavjud flash modellarni so'raydi (eskirgan modellar o'chib ketgani uchun). Xato bo'lsa — bo'sh ro'yxat."""
    if time.time() - _models_cache["at"] < 6 * 3600 and _models_cache["list"]:
        return _models_cache["list"]
    try:
        async with s.get(f"{AI_BASE_URL}/v1beta/models", params={"pageSize": 200},
                         headers={"x-goog-api-key": AI_KEY}, proxy=AI_PROXY) as r:
            if r.status != 200:
                return []
            data = json.loads(await r.text())
    except Exception as e:
        print("Modellar ro'yxatini olib bo'lmadi:", e)
        return []
    found = []
    for m in data.get("models") or []:
        name = str(m.get("name", "")).replace("models/", "")
        mt = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-(?:flash|pro)(-lite)?", name)
        if mt and "generateContent" in (m.get("supportedGenerationMethods") or []):
            found.append((-float(mt.group(1)), 1 if mt.group(2) else 0, name))
    found.sort()
    names = [n for _, _, n in found][:6]
    if names:
        _models_cache.update(at=time.time(), list=names)
        print("Mavjud Gemini modellari:", names)
    return names


async def ai_complete(system, user, max_tokens=2500, media=None, json_mode=False, temp=None, prefer_pro=False, fast=False):
    """Gemini'dan javob oladi. Xatoda GeminiError (kind bilan) tashlaydi. Kvota/model xatosida keyingi modelga o'tadi."""
    if not AI_KEY:
        raise GeminiError("no_key")
    models = []
    for m in (AI_MODEL,) + AI_FALLBACK_MODELS:
        if m and m not in models:
            models.append(m)
    parts_in = [{"text": user}]
    if media:
        parts_in.insert(0, {"inline_data": {"mime_type": gemini_mime(media[1]), "data": base64.b64encode(media[0]).decode()}})
    last = None
    timeout = aiohttp.ClientTimeout(total=120, connect=20)
    async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as s:
        avail = await _discover_models(s)
        if avail:
            base = [m for m in avail if "pro" not in m]
            pros = [m for m in avail if "pro" in m]
            models = ([AI_MODEL] if AI_MODEL in base else []) + [m for m in base if m != AI_MODEL]
            if prefer_pro:
                models = pros[:2] + models
        for model in models:
            try:
                return await _gemini_one(s, model, system, parts_in, max_tokens, json_mode, temp, fast)
            except GeminiError as e:
                if e.kind in ("quota", "model", "empty", "overload"):
                    print(f"Gemini {model}: {e}")
                    last = e
                    continue
                raise
    raise last or GeminiError("other", "model topilmadi")


AI_OFF_TEXT = "⚠️ Sun'iy intellekt xizmati hali ulanmagan. Admin <code>GEMINI_API_KEY</code> ni Render sozlamalariga qo'shishi kerak."
AI_KINDS = {
    "ref": ("📄 Referat", "a school/university referat (essay-report) with: Kirish, 3-4 titled sections, Xulosa"),
    "ese": ("📝 Esse", "a personal argumentative essay with a clear thesis, arguments and a conclusion"),
    "gap": ("💬 Gap/ibora tuzish", "well-formed sentences/phrases on the given word or topic (10-15 varied sentences)"),
    "ari": ("✉️ Ariza / Xat", "a formal application or letter in the proper official format"),
}


class AiState(StatesGroup):
    topic = State()


class TrState(StatesGroup):
    text = State()


@dp.message(F.text == "Referat/Esse ✍️")
async def ai_menu(message: types.Message, state: FSMContext):
    await state.clear()
    rows = [[InlineKeyboardButton(text=v[0], callback_data=f"aiw:{k}")] for k, v in AI_KINDS.items()]
    await message.answer(
        "✍️ <b>REFERAT · ESSE · MATN YOZUVCHI</b>\n━━━━━━━━━━━━━━━\nNima yozib beray? 👇\n\n"
        f"📊 Kuniga: {AI_FREE_PER_DAY} ta (pullik tarifda {AI_PAID_PER_DAY} ta)",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML")


@dp.callback_query(F.data.startswith("aiw:"))
async def ai_kind_cb(call: types.CallbackQuery, state: FSMContext):
    kind = call.data.split(":", 1)[1]
    if kind not in AI_KINDS:
        await call.answer()
        return
    await call.answer()
    await state.set_state(AiState.topic)
    await state.update_data(kind=kind)
    await call.message.answer(
        f"{AI_KINDS[kind][0]} — <b>mavzuni yozing</b>.\n\nMasalan: <i>«Ekologiya muammolari»</i>\n"
        "Hajmi: mavzu oxiriga <b>qisqa</b> yoki <b>uzun</b> deb yozing. Qaysi tilda yozsangiz, shu tilda yozaman.",
        reply_markup=cancel_keyboard, parse_mode="HTML")


def _docx_bytes(title, body):
    try:
        from docx import Document
    except ImportError:
        return None
    d = Document()
    d.add_heading(title, 1)
    for para in body.split("\n\n"):
        if para.strip():
            d.add_paragraph(para.strip())
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


ref_cache = {}


def ref_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📝 Qog'ozga yozilgan", callback_data="refo:h"), InlineKeyboardButton(text="📄 PDF", callback_data="refo:p")],
        [InlineKeyboardButton(text="📎 Word fayl", callback_data="refo:d")]])


async def _ensure_pkg(mod, pip_name=None):
    try:
        __import__(mod)
    except ImportError:
        await asyncio.to_thread(subprocess.run, [sys.executable, "-m", "pip", "install", "--no-cache-dir", pip_name or mod], check=True)
        __import__(mod)


async def ensure_text_font():
    for cand in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"):
        if os.path.exists(cand):
            return cand
    p = os.path.join("fonts", "text.ttf")
    if os.path.exists(p) and os.path.getsize(p) > 50000:
        return p
    os.makedirs("fonts", exist_ok=True)
    for url in ("https://raw.githubusercontent.com/dejavu-fonts/dejavu-fonts/master/ttf/DejaVuSans.ttf",
                "https://raw.githubusercontent.com/google/fonts/main/ofl/ptsans/PT_Sans-Web-Regular.ttf"):
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(url, timeout=aiohttp.ClientTimeout(total=40)) as r:
                    if r.status == 200:
                        data = await r.read()
                        if len(data) > 50000:
                            with open(p, "wb") as f:
                                f.write(data)
                            return p
        except Exception as e:
            print("Shrift yuklashda xato:", e)
    return None


def _pdf_bytes(title, body, font_path):
    from xml.sax.saxutils import escape as xesc
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate
    pdfmetrics.registerFont(TTFont("RefFont", font_path))
    base = ParagraphStyle("b", fontName="RefFont", fontSize=12, leading=18, spaceAfter=8, alignment=4)
    head = ParagraphStyle("h", parent=base, fontSize=17, leading=22, spaceAfter=14, alignment=0)
    for a, b in (("ʻ", "'"), ("ʼ", "'"), ("’", "'"), ("‘", "'")):
        title, body = title.replace(a, b), body.replace(a, b)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=60, rightMargin=60, topMargin=60, bottomMargin=60, title=title)
    story = [Paragraph(xesc(title), head)]
    for para in body.split("\n\n"):
        if para.strip():
            story.append(Paragraph(xesc(para.strip()).replace("\n", "<br/>"), base))
    doc.build(story)
    return buf.getvalue()


@dp.callback_query(F.data.startswith("refo:"))
async def ref_out_cb(call: types.CallbackQuery):
    kind = call.data.split(":", 1)[1]
    item = ref_cache.get(call.from_user.id)
    if not item:
        await call.answer("Matn eskirdi — mavzuni qayta yozing.", show_alert=True)
        return
    await call.answer("⏳ Tayyorlanmoqda…")
    chat, title, body, tag = call.message.chat.id, item["title"], item["body"], await bot_tag()
    try:
        if kind == "h":
            o = hw_opts.get(call.from_user.id, {"paper": "lined", "ink": "blue"})
            pages = await asyncio.to_thread(render_handwriting, body, await ensure_hand_font(), o["paper"], o["ink"])
            media = []
            for i, pg in enumerate(pages):
                pv = pg.copy()
                pv.thumbnail((1240, 1754))
                bio = io.BytesIO()
                pv.save(bio, format="JPEG", quality=88)
                media.append(types.InputMediaPhoto(media=BufferedInputFile(bio.getvalue(), f"bet{i + 1}.jpg"),
                                                   caption=f"📝 Qog'ozga yozilgan ({len(pages)} bet) · {tag}".strip() if i == 0 else None))
            if len(media) == 1:
                await bot.send_photo(chat, media[0].media, caption=media[0].caption)
            else:
                await bot.send_media_group(chat, media)
            pdf = io.BytesIO()
            pages[0].save(pdf, format="PDF", save_all=True, append_images=pages[1:], resolution=200.0)
            await bot.send_document(chat, BufferedInputFile(pdf.getvalue(), "yozuv_A4.pdf"), caption="🖨 A4 PDF — chop etish uchun")
        elif kind == "p":
            await _ensure_pkg("reportlab")
            fp = await ensure_text_font()
            if not fp:
                raise RuntimeError("shrift yo'q")
            data = await asyncio.to_thread(_pdf_bytes, title, body + (f"\n\n— {tag} orqali yozildi" if tag else ""), fp)
            await bot.send_document(chat, BufferedInputFile(data, "referat.pdf"), caption=f"📄 PDF · {tag}".strip())
        else:
            data = await asyncio.to_thread(_docx_bytes, title, body + (f"\n\n— {tag} orqali yozildi" if tag else ""))
            if data:
                await bot.send_document(chat, BufferedInputFile(data, "referat.docx"), caption=f"📎 Word fayl · {tag}".strip())
            else:
                await bot.send_document(chat, BufferedInputFile((title + "\n\n" + body).encode("utf-8"), "referat.txt"), caption="📎 Matn fayli")
    except Exception as e:
        print("Referat chiqarishda xato:", repr(e)[:300])
        await bot.send_message(chat, "❌ Bu ko'rinishda tayyorlab bo'lmadi. Boshqa ko'rinishni tanlang yoki keyinroq urinib ko'ring.")


@dp.message(AiState.topic)
async def ai_write(message: types.Message, state: FSMContext):
    text = (message.text or "").strip()
    if text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🎁 Qiziqarli bo'lim", reply_markup=fun_menu)
        return
    if is_menu_text(text):
        await state.clear()
        await message.answer("↩️ Yopildi. Kerakli tugmani yana bir marta bosing.", reply_markup=fun_menu)
        return
    if len(text) < 3:
        await message.answer("✍️ Mavzuni batafsilroq yozing.")
        return
    if not AI_KEY:
        await message.answer(AI_OFF_TEXT, parse_mode="HTML")
        return
    u_data = get_user_data(message.from_user.id)
    ok, _ = day_quota(u_data, "ai", AI_PAID_PER_DAY if is_paid_user(u_data) else AI_FREE_PER_DAY)
    if not ok:
        await message.answer("⏳ Bugungi limit tugadi. Ertaga qaytib keling yoki pullik tarifga o'ting.")
        return
    kind = (await state.get_data()).get("kind", "ref")
    await state.clear()
    low = text.lower()
    words = 350 if ("qisqa" in low or "short" in low or "кратк" in low) else (1200 if ("uzun" in low or "batafsil" in low or "long" in low) else 700)
    st = await message.answer("⏳ Yozyapman… (30–60 soniya)", reply_markup=fun_menu)
    system = ("You are a careful academic writing assistant for students in Uzbekistan. Write in the language of the user's topic "
              "(default: Uzbek, Latin script). Output PLAIN TEXT only: no markdown symbols like ** or #; separate paragraphs with blank lines; "
              "put section titles on their own line. Do NOT invent specific books, articles, quotes or statistics; if sources are useful, "
              "say the student should verify and add real references.")
    user = f"Write {AI_KINDS[kind][1]}. Topic/request: {text}\nTarget length: about {words} words."
    try:
        body = await ai_complete(system, user, max_tokens=min(4000, int(words * 3.2) + 300))
    except Exception as e:
        print("AI xatosi:", e)
        quota_refund(u_data, "ai")
        await ai_report_admin(e)
        await st.edit_text(gemini_user_text(e))
        return
    tag = await bot_tag()
    footer = f"\n\n— {tag} orqali yozildi" if tag else ""
    try:
        await st.delete()
    except Exception:
        pass
    ref_cache[message.from_user.id] = {"title": text[:60], "body": body}
    parts, cur = [], ""
    for para in body.split("\n\n"):
        if len(cur) + len(para) + 2 > 3500 and cur:
            parts.append(cur)
            cur = ""
        cur += (("\n\n" if cur else "") + para)
    parts.append(cur)
    for i, ch in enumerate(parts):
        last = i == len(parts) - 1
        await message.answer(esc(ch) + (f"\n\n✍️ <i>{tag} orqali yozildi</i>\n\n👇 Boshqa ko'rinishda ham olishingiz mumkin:" if last else ""),
                             parse_mode="HTML", reply_markup=ref_kb() if last else None)


TR_LANGS = {
    "uz": ("🇺🇿 O'zbekcha", "Uzbek (Latin script)"), "ru": ("🇷🇺 Ruscha", "Russian"), "en": ("🇬🇧 Inglizcha", "English"),
    "tr": ("🇹🇷 Turkcha", "Turkish"), "ar": ("🇸🇦 Arabcha", "Arabic"), "ko": ("🇰🇷 Koreyscha", "Korean"),
    "zh": ("🇨🇳 Xitoycha", "Chinese"), "de": ("🇩🇪 Nemischa", "German"), "fr": ("🇫🇷 Fransuzcha", "French"),
    "es": ("🇪🇸 Ispancha", "Spanish"), "ja": ("🇯🇵 Yaponcha", "Japanese"), "fa": ("🇮🇷 Forscha", "Persian"),
}


def tr_lang_kb():
    keys = list(TR_LANGS)
    rows = [[InlineKeyboardButton(text=TR_LANGS[k][0], callback_data=f"trl:{k}") for k in keys[i:i + 2]] for i in range(0, len(keys), 2)]
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(F.text == "Tarjimon 🌐")
async def tr_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("🌐 <b>TARJIMON</b>\n━━━━━━━━━━━━━━━\nQaysi tilga tarjima qilay? 👇", reply_markup=tr_lang_kb(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("trl:"))
async def tr_lang_cb(call: types.CallbackQuery, state: FSMContext):
    code = call.data.split(":", 1)[1]
    if code not in TR_LANGS:
        await call.answer()
        return
    await call.answer()
    await state.set_state(TrState.text)
    await state.update_data(lang=code)
    await call.message.answer(f"✅ Til: <b>{TR_LANGS[code][0]}</b>\n\nTarjima qilinadigan matnni yuboring (tilni o'zim aniqlayman).\n"
                              "Tilni almashtirish uchun «Tarjimon 🌐» ni qayta bosing.", reply_markup=cancel_keyboard, parse_mode="HTML")


async def translate_text(text, code):
    if AI_KEY:
        try:
            return await ai_complete(
                "You are a professional translator. Translate the user's text into the requested language. "
                "Detect the source language automatically. Output ONLY the translation, nothing else.",
                f"Target language: {TR_LANGS[code][1]}\n\nText:\n{text}", max_tokens=2000)
        except GeminiError as e:
            print("Gemini tarjima xatosi, MyMemory'ga o'tilmoqda:", e)
            await ai_report_admin(e)
    url = "https://api.mymemory.translated.net/get?q=" + quote(text[:480]) + f"&langpair=Autodetect|{code}"
    async with aiohttp.ClientSession() as s:
        async with s.get(url, timeout=aiohttp.ClientTimeout(total=25)) as r:
            data = await r.json(content_type=None)
    out = ((data or {}).get("responseData") or {}).get("translatedText")
    if not out or "MYMEMORY WARNING" in out.upper() or str((data or {}).get("responseStatus")) not in ("200", "None"):
        raise RuntimeError("zaxira tarjimon limiti tugagan yoki javob bermadi")
    return out


@dp.message(TrState.text)
async def tr_receive(message: types.Message, state: FSMContext):
    text = (message.text or "").strip()
    if text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🎁 Qiziqarli bo'lim", reply_markup=fun_menu)
        return
    if is_menu_text(text):
        await state.clear()
        await message.answer("↩️ Tarjimon yopildi. Kerakli tugmani yana bir marta bosing.", reply_markup=fun_menu)
        return
    if not text:
        await message.answer("✍️ Matn yuboring.")
        return
    u_data = get_user_data(message.from_user.id)
    ok, _ = day_quota(u_data, "tr", TR_PER_DAY)
    if not ok:
        await message.answer("⏳ Bugungi tarjima limiti tugadi. Ertaga davom eting.")
        return
    code = (await state.get_data()).get("lang", "uz")
    try:
        out = await translate_text(text[:2000], code)
    except Exception as e:
        print("Tarjima xatosi:", e)
        await message.answer("❌ Tarjima qilib bo'lmadi, keyinroq urinib ko'ring.")
        return
    tag = await bot_tag()
    await message.answer(f"{TR_LANGS[code][0]}\n\n{esc(out)}\n\n🌐 <i>{tag} orqali tarjima qilindi</i>", parse_mode="HTML")


class SttState(StatesGroup):
    waiting = State()


class TtsState(StatesGroup):
    text = State()


STT_SYSTEM = ("You are a precise speech-to-text transcriber. Transcribe the audio EXACTLY as spoken, word for word, without translating, "
              "summarizing or correcting grammar. Add punctuation and paragraph breaks. Output ONLY the transcript, no comments. "
              "Listen carefully; never skip or invent words; if a word is unclear, choose the most probable word from the context. "
              "Even if the audio is very short (1-5 seconds), quiet, forwarded or noisy, transcribe whatever words you can hear. "
              "Only if the audio is completely silent or has no human voice at all, output exactly: [nutq topilmadi]")
STT_LANGS = {
    "uz": ("🇺🇿 O'zbek", "The speech is in UZBEK (Latin script, plain apostrophe: o', g'). It may contain some Russian or English words — keep them as spoken. "
                       "Do NOT confuse it with Turkish, Kazakh, Azerbaijani or Kyrgyz. Typical Uzbek letters/sounds: o', g', sh, ch, ng, q, x, h."),
    "ru": ("🇷🇺 Rus", "The speech is in RUSSIAN. Write it in Cyrillic."),
    "en": ("🇬🇧 Ingliz", "The speech is in ENGLISH."),
    "auto": ("🌐 Avto", "Detect the spoken language and transcribe in that same language (Uzbek in Latin script)."),
}
STT_FREE_PER_DAY, STT_PAID_PER_DAY, TTS_FREE_PER_DAY, TTS_PAID_PER_DAY = 110, 110, 110, 110
TTS_VOICES = {
    "gk": ("✨ Gemini · Kore (ayol)", "gemini:Kore"), "ga": ("✨ Gemini · Aoede (ayol)", "gemini:Aoede"),
    "gp": ("✨ Gemini · Puck (erkak)", "gemini:Puck"), "gc": ("✨ Gemini · Charon (erkak)", "gemini:Charon"),
    "uf": ("🇺🇿 Madina (ayol)", "uz-UZ-MadinaNeural"), "um": ("🇺🇿 Sardor (erkak)", "uz-UZ-SardorNeural"),
    "rf": ("🇷🇺 Svetlana", "ru-RU-SvetlanaNeural"), "rm": ("🇷🇺 Dmitriy", "ru-RU-DmitryNeural"),
    "ef": ("🇬🇧 Aria", "en-US-AriaNeural"), "em": ("🇬🇧 Guy", "en-US-GuyNeural"),
}


def stt_lang_kb(sel):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=("✅ " if k == sel else "") + v[0], callback_data=f"sttl:{k}") for k, v in list(STT_LANGS.items())[i:i + 2]]
        for i in range(0, len(STT_LANGS), 2)])


@dp.message(F.text == "Ovoz → Matn 🎙")
async def stt_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(SttState.waiting)
    await state.update_data(lang="uz")
    await message.answer(
        "🎙 <b>OVOZ → MATN</b>\n━━━━━━━━━━━━━━━\nOvozli xabar, audio yoki dumaloq video yuboring — men uni <b>matnga</b> aylantiraman.\n\n"
        "🎯 <b>Aniq chiqishi uchun nutq tilini tanlang</b> (hozir: O'zbek):\n\n"
        f"📊 Kuniga: {STT_FREE_PER_DAY} ta (pullik tarifda {STT_PAID_PER_DAY} ta) · Hajm: 14 MB gacha",
        reply_markup=stt_lang_kb("uz"), parse_mode="HTML")
    await message.answer("👇 Endi ovozli xabar yuboring.", reply_markup=cancel_keyboard)


@dp.callback_query(F.data.startswith("sttl:"))
async def stt_lang_cb(call: types.CallbackQuery, state: FSMContext):
    key = call.data.split(":", 1)[1]
    if key not in STT_LANGS:
        await call.answer()
        return
    await state.set_state(SttState.waiting)
    await state.update_data(lang=key)
    await call.answer(f"Til: {STT_LANGS[key][0]}")
    try:
        await call.message.edit_reply_markup(reply_markup=stt_lang_kb(key))
    except Exception:
        pass


@dp.message(SttState.waiting)
async def stt_receive(message: types.Message, state: FSMContext):
    text = (message.text or "").strip()
    if text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🏠 Asosiy menyu", reply_markup=main_menu)
        return
    if is_menu_text(text):
        await state.clear()
        await message.answer("↩️ Yopildi. Kerakli tugmani yana bir marta bosing.", reply_markup=main_menu)
        return
    media = message.voice or message.audio or message.video_note or message.video
    if not media:
        await message.answer("🎤 Ovozli xabar, audio yoki video yuboring.")
        return
    if not AI_KEY:
        await message.answer(AI_OFF_TEXT, parse_mode="HTML")
        return
    if (getattr(media, "file_size", 0) or 0) > 14 * 1024 * 1024:
        await message.answer("⚠️ Fayl katta (14 MB gacha bo'lishi kerak).")
        return
    u_data = get_user_data(message.from_user.id)
    ok, _ = day_quota(u_data, "stt", STT_PAID_PER_DAY if is_paid_user(u_data) else STT_FREE_PER_DAY)
    if not ok:
        await message.answer("⏳ Bugungi limit tugadi. Ertaga qaytib keling yoki pullik tarifga o'ting.")
        return
    mime = gemini_mime(getattr(media, "mime_type", None) or ("audio/ogg" if message.voice else ("video/mp4" if (message.video_note or message.video) else "audio/mpeg")))
    st = await message.answer("🎧 Tinglayapman…")
    try:
        buf = io.BytesIO()
        await bot.download(media, destination=buf)
        lang = (await state.get_data()).get("lang", "uz")
        out = await ai_complete(STT_SYSTEM + " " + STT_LANGS.get(lang, STT_LANGS["uz"])[1], "Transcribe this audio.",
                                max_tokens=6000, media=(buf.getvalue(), mime), temp=0.0, prefer_pro=True)
        if "nutq topilmadi" in out.lower() or not out.strip():
            # 2-urinish: til avtomatik, tezkor model, "so'z topilmadi" qoidasiz
            out2 = await ai_complete(
                "You transcribe short voice messages. The user sent a voice message of a few seconds. Write down exactly the words you hear "
                "(Uzbek in Latin script, Russian in Cyrillic, English as is). Output ONLY the words, nothing else. "
                "Never answer 'no speech' unless the recording is totally silent.",
                "Transcribe this voice message.", max_tokens=1500, media=(buf.getvalue(), mime), temp=0.2, fast=True)
            if out2.strip() and "nutq topilmadi" not in out2.lower():
                out = out2
    except Exception as e:
        print("Ovoz→matn xatosi:", e)
        quota_refund(u_data, "stt")
        await ai_report_admin(e)
        try:
            await st.edit_text(gemini_user_text(e) if isinstance(e, GeminiError) else "❌ Audioni yuklab olib bo'lmadi. Qayta urinib ko'ring.")
        except Exception:
            pass
        return
    tag = await bot_tag()
    try:
        await st.delete()
    except Exception:
        pass
    if len(out) <= 3800:
        await message.answer(f"📝 <b>Matn:</b>\n\n{esc(out)}\n\n🎙 <i>{tag} orqali matnga aylantirildi</i>", parse_mode="HTML")
    else:
        await message.answer_document(BufferedInputFile(out.encode("utf-8"), "matn.txt"), caption=f"📝 Matn tayyor · {tag}".strip())
    await message.answer("Yana ovoz yuborishingiz mumkin yoki «⬅️ Bekor qilish» ni bosing.")


def tts_voice_kb():
    keys = list(TTS_VOICES)
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=TTS_VOICES[k][0], callback_data=f"ttsv:{k}") for k in keys[i:i + 2]] for i in range(0, len(keys), 2)])


@dp.message(F.text == "Matn → Ovoz 🔊")
async def tts_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("🔊 <b>MATN → OVOZ</b>\n━━━━━━━━━━━━━━━\nQaysi ovozda o'qiyin? 👇\n\n"
                         "✨ <b>Gemini</b> — eng tabiiy, o'zbekchani yaxshi o'qiydi (tavsiya)\n🇺🇿 Madina/Sardor — Microsoft ovozlari\n\n"
                         f"📊 Kuniga: {TTS_FREE_PER_DAY} ta (pullik tarifda {TTS_PAID_PER_DAY} ta) · 1500 belgigacha",
                         reply_markup=tts_voice_kb(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("ttsv:"))
async def tts_voice_cb(call: types.CallbackQuery, state: FSMContext):
    key = call.data.split(":", 1)[1]
    if key not in TTS_VOICES:
        await call.answer()
        return
    await call.answer()
    await state.set_state(TtsState.text)
    await state.update_data(voice=key)
    await call.message.answer(f"✅ Ovoz: <b>{TTS_VOICES[key][0]}</b>\n\nO'qiladigan matnni yuboring ✍️\nOvozni almashtirish uchun «Matn → Ovoz 🔊» ni qayta bosing.",
                              reply_markup=cancel_keyboard, parse_mode="HTML")


async def gemini_tts(text, voice_name):
    """Gemini 3.8 TTS: o'zbek tilini o'zi aniqlaydi. WAV bayt qaytaradi."""
    if not AI_KEY:
        raise RuntimeError("Gemini kaliti yo'q")
    url = f"{AI_BASE_URL}/v1beta/models/gemini-3.8-flash-tts:generateContent"

    def payload(meta):
        part = {"text": text}
        if meta:
            part["speech_metadata"] = {"speaker": "Diktor", "style": "Natural, fluent, warm native Uzbek speech with correct stress, clear pronunciation and natural pauses"}
        return {"contents": [{"parts": [part]}], "generationConfig": {"responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}}}}
    async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=120)) as s:
        for meta in (True, False):
            async with s.post(url, json=payload(meta), headers={"x-goog-api-key": AI_KEY}, proxy=AI_PROXY) as r:
                status, raw = r.status, await r.text()
            if status == 200:
                break
            if status == 400 and meta:
                continue
            raise RuntimeError(f"Gemini TTS {status}: {raw[:200]}")
    part = json.loads(raw)["candidates"][0]["content"]["parts"][0]
    inl = part.get("inlineData") or part.get("inline_data")
    audio = base64.b64decode(inl["data"])
    mime = (inl.get("mimeType") or inl.get("mime_type") or "").lower()
    if audio[:4] != b"RIFF":
        import wave
        bio = io.BytesIO()
        with wave.open(bio, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(int(re.search(r"rate=(\d+)", mime).group(1)) if "rate=" in mime else 24000)
            w.writeframes(audio)
        audio = bio.getvalue()
    return audio


async def wav_to_mp3(wav):
    await _ensure_pkg("lameenc")

    def enc():
        import wave
        import lameenc
        w = wave.open(io.BytesIO(wav))
        e = lameenc.Encoder()
        e.set_bit_rate(96)
        e.set_in_sample_rate(w.getframerate())
        e.set_channels(w.getnchannels())
        e.set_quality(2)
        return bytes(e.encode(w.readframes(w.getnframes())) + e.flush())
    return await asyncio.to_thread(enc)


async def tts_synth(text, voice):
    if voice.startswith("gemini:"):
        wav = await gemini_tts(text, voice.split(":", 1)[1])
        try:
            return await wav_to_mp3(wav), "mp3"
        except Exception as e:
            print("MP3 ga o'girib bo'lmadi, WAV yuboriladi:", repr(e)[:200])
            return wav, "wav"
    return await _edge_synth(text, voice), "mp3"


async def _edge_synth(text, voice):
    try:
        import edge_tts
    except ImportError:
        await asyncio.to_thread(subprocess.run, [sys.executable, "-m", "pip", "install", "--no-cache-dir", "edge-tts"], check=True)
        import edge_tts
    buf = bytearray()
    async for ch in edge_tts.Communicate(text, voice).stream():
        if ch.get("type") == "audio":
            buf += ch["data"]
    if not buf:
        raise RuntimeError("bo'sh audio")
    return bytes(buf)


@dp.message(TtsState.text)
async def tts_receive(message: types.Message, state: FSMContext):
    text = (message.text or "").strip()
    if text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🏠 Asosiy menyu", reply_markup=main_menu)
        return
    if is_menu_text(text):
        await state.clear()
        await message.answer("↩️ Yopildi. Kerakli tugmani yana bir marta bosing.", reply_markup=main_menu)
        return
    if not text or len(text) > 1500:
        await message.answer("✍️ 1 dan 1500 gacha belgidan iborat matn yuboring.")
        return
    u_data = get_user_data(message.from_user.id)
    ok, _ = day_quota(u_data, "tts", TTS_PAID_PER_DAY if is_paid_user(u_data) else TTS_FREE_PER_DAY)
    if not ok:
        await message.answer("⏳ Bugungi limit tugadi. Ertaga qaytib keling yoki pullik tarifga o'ting.")
        return
    key = (await state.get_data()).get("voice", "gk")
    clean = re.sub(r"https?://\S+", " ", text)
    for a in ("ʻ", "ʼ", "’", "‘", "`"):
        clean = clean.replace(a, "'")
    st = await message.answer("🔊 Ovozga aylantiryapman…")
    try:
        audio = await asyncio.wait_for(tts_synth(clean, TTS_VOICES[key][1]), timeout=90)
    except Exception as e:
        print("Matn→ovoz xatosi:", repr(e)[:300])
        quota_refund(u_data, "tts")
        try:
            await st.edit_text("❌ Ovozga aylantirib bo'lmadi. Birozdan keyin qayta urinib ko'ring.")
        except Exception:
            pass
        return
    tag = await bot_tag()
    try:
        await st.delete()
    except Exception:
        pass
    cap = f"🔊 {tag} orqali ovozga aylantirildi".strip()
    audio, ext = audio
    if ext == "wav":
        await message.answer_document(BufferedInputFile(audio, "ovoz.wav"), caption=cap)
        return
    try:
        await message.answer_voice(BufferedInputFile(audio, "ovoz.mp3"), caption=cap)
    except Exception:
        await message.answer_audio(BufferedInputFile(audio, "ovoz.mp3"), caption=cap, title="Ovoz")


class OcrState(StatesGroup):
    waiting = State()


OCR_SYSTEM = ("You are an OCR engine. Extract ALL text from the image exactly as written, in reading order, preserving line breaks. "
              "Keep the original language and script (Uzbek Latin or Cyrillic, Russian, English). Do not translate, summarize or comment. "
              "Keep table rows on separate lines with cells separated by ' | '. If there is no text, output exactly: [matn topilmadi]")


@dp.message(F.text == "Rasm → Matn 📷")
async def ocr_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(OcrState.waiting)
    await message.answer("📷 <b>RASM → MATN</b>\n━━━━━━━━━━━━━━━\nKitob, hujjat, doska yoki skrinshot rasmini yuboring — undagi yozuvni <b>matn</b> qilib beraman "
                         "(nusxa ko'chirish va tarjima qilish mumkin).\n💡 Rasm tiniq va yorug' bo'lsa, natija aniqroq.\n\n"
                         "📊 Kuniga: 110 ta", reply_markup=cancel_keyboard, parse_mode="HTML")


@dp.message(OcrState.waiting)
async def ocr_receive(message: types.Message, state: FSMContext):
    text = (message.text or "").strip()
    if text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🏠 Asosiy menyu", reply_markup=main_menu)
        return
    if is_menu_text(text):
        await state.clear()
        await message.answer("↩️ Yopildi. Kerakli tugmani yana bir marta bosing.", reply_markup=main_menu)
        return
    media, mime = None, "image/jpeg"
    if message.photo:
        media = message.photo[-1]
    elif message.document and (message.document.mime_type or "").startswith("image/"):
        media, mime = message.document, message.document.mime_type
    if not media:
        await message.answer("📷 Rasm yuboring (foto yoki rasm fayli).")
        return
    if not AI_KEY:
        await message.answer(AI_OFF_TEXT, parse_mode="HTML")
        return
    if (getattr(media, "file_size", 0) or 0) > 12 * 1024 * 1024:
        await message.answer("⚠️ Rasm katta (12 MB gacha).")
        return
    u_data = get_user_data(message.from_user.id)
    ok, _ = day_quota(u_data, "ocr", 110)
    if not ok:
        await message.answer("⏳ Bugungi limit tugadi. Ertaga qaytib keling yoki pullik tarifga o'ting.")
        return
    st = await message.answer("🔎 O'qiyapman…")
    try:
        buf = io.BytesIO()
        await bot.download(media, destination=buf)
        out = await ai_complete(OCR_SYSTEM, "Extract the text from this image.", max_tokens=6000, media=(buf.getvalue(), mime), temp=0.0)
    except Exception as e:
        print("OCR xatosi:", e)
        quota_refund(u_data, "ocr")
        await ai_report_admin(e)
        try:
            await st.edit_text(gemini_user_text(e) if isinstance(e, GeminiError) else "❌ Rasmni o'qib bo'lmadi. Qayta urinib ko'ring.")
        except Exception:
            pass
        return
    try:
        await st.delete()
    except Exception:
        pass
    tag = await bot_tag()
    if len(out) <= 3800:
        await message.answer(f"📝 <b>Matn:</b>\n\n{esc(out)}\n\n📷 <i>{tag} orqali o'qildi</i>", parse_mode="HTML")
    else:
        await message.answer_document(BufferedInputFile(out.encode("utf-8"), "matn.txt"), caption=f"📝 Matn tayyor · {tag}".strip())
    await message.answer("Yana rasm yuborishingiz mumkin yoki «⬅️ Bekor qilish» ni bosing.")


HW_FONT_URLS = [
    "https://raw.githubusercontent.com/google/fonts/main/ofl/badscript/BadScript-Regular.ttf",
    "https://raw.githubusercontent.com/google/fonts/main/ofl/marckscript/MarckScript-Regular.ttf",
    "https://raw.githubusercontent.com/google/fonts/main/ofl/caveat/Caveat%5Bwght%5D.ttf",
]
hw_opts = {}


class HwState(StatesGroup):
    text = State()


async def ensure_hand_font():
    p = os.path.join("fonts", "hand.ttf")
    if os.path.exists(p) and os.path.getsize(p) > 20000:
        return p
    os.makedirs("fonts", exist_ok=True)
    for url in HW_FONT_URLS:
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(url, timeout=aiohttp.ClientTimeout(total=40)) as r:
                    if r.status == 200:
                        data = await r.read()
                        if len(data) > 20000:
                            with open(p, "wb") as f:
                                f.write(data)
                            return p
        except Exception as e:
            print("Qo'lyozma shrifti yuklanmadi:", e)
    for cand in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/google-fonts/ofl/opensans/OpenSans[wdth,wght].ttf"):
        if os.path.exists(cand):
            return cand
    return None


def render_handwriting(text, font_path, paper, ink):
    from PIL import Image, ImageDraw, ImageFont
    W, H, LH, SIZE = 1654, 2339, 76, 52
    left, top, right, bottom = 200, 250, 110, 170
    try:
        font = ImageFont.truetype(font_path, SIZE)
    except Exception:
        font = ImageFont.load_default()
    for a, b in (("ʻ", "'"), ("ʼ", "'"), ("’", "'"), ("‘", "'"), ("`", "'")):
        text = text.replace(a, b)
    maxw = W - left - right
    lines = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split(" "):
            test = (cur + " " + w).strip()
            if font.getlength(test) <= maxw:
                cur = test
            else:
                if cur:
                    lines.append(cur)
                cur = w
        lines.append(cur)
    per_page = (H - top - bottom) // LH
    chunks = [lines[i:i + per_page] for i in range(0, len(lines), per_page)][:6]
    color = (28, 52, 150) if ink == "blue" else (35, 35, 38)
    pages = []
    for chunk in chunks:
        img = Image.new("RGB", (W, H), (253, 251, 245))
        d = ImageDraw.Draw(img)
        if paper == "lined":
            for y in range(top, H - bottom + LH, LH):
                d.line((90, y + 10, W - 90, y + 10), fill=(186, 206, 236), width=2)
            d.line((left - 40, 0, left - 40, H), fill=(228, 120, 120), width=3)
        elif paper == "grid":
            for x in range(90, W - 80, 42):
                d.line((x, 120, x, H - 120), fill=(200, 215, 238), width=1)
            for y in range(120, H - 110, 42):
                d.line((90, y, W - 90, y), fill=(200, 215, 238), width=1)
        y = top
        for line in chunk:
            x = left
            for word in line.split(" "):
                dy = random.randint(-3, 3)
                try:
                    d.text((x, y + dy), word, font=font, fill=color, anchor="ls")
                except Exception:
                    d.text((x, y + dy - SIZE), word, font=font, fill=color)
                x += font.getlength(word + " ") + random.uniform(-2, 5)
            y += LH
        pages.append(img)
    return pages


def hw_kb(uid):
    o = hw_opts.setdefault(uid, {"paper": "lined", "ink": "blue"})
    mark = lambda cond: "✅ " if cond else ""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{mark(o['paper'] == 'lined')}📒 Chiziqli", callback_data="hw:p:lined"),
         InlineKeyboardButton(text=f"{mark(o['paper'] == 'grid')}🔲 Katakli", callback_data="hw:p:grid"),
         InlineKeyboardButton(text=f"{mark(o['paper'] == 'plain')}📄 Oq", callback_data="hw:p:plain")],
        [InlineKeyboardButton(text=f"{mark(o['ink'] == 'blue')}🔵 Ko'k ruchka", callback_data="hw:i:blue"),
         InlineKeyboardButton(text=f"{mark(o['ink'] == 'black')}⚫ Qora ruchka", callback_data="hw:i:black")],
        [InlineKeyboardButton(text="✍️ Matn yozish", callback_data="hw:go")],
    ])


@dp.message(F.text == "Qog'ozga yozish 📝")
async def hw_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "📝 <b>QOG'OZGA YOZISH</b>\n━━━━━━━━━━━━━━━\nMatningizni qo'l yozuvi bilan <b>daftar varag'iga</b> yozib beraman.\n"
        "Natija: rasm + <b>A4 PDF</b> — printerda chiqarishga tayyor 🖨\n\nQog'oz va ruchkani tanlang:",
        reply_markup=hw_kb(message.from_user.id), parse_mode="HTML")


@dp.callback_query(F.data.startswith("hw:"))
async def hw_cb(call: types.CallbackQuery, state: FSMContext):
    parts = call.data.split(":")
    uid = call.from_user.id
    o = hw_opts.setdefault(uid, {"paper": "lined", "ink": "blue"})
    if parts[1] == "p" and parts[2] in ("lined", "grid", "plain"):
        o["paper"] = parts[2]
    elif parts[1] == "i" and parts[2] in ("blue", "black"):
        o["ink"] = parts[2]
    elif parts[1] == "go":
        await call.answer()
        await state.set_state(HwState.text)
        await call.message.answer("✍️ Yoziladigan matnni yuboring (3000 belgigacha, ko'p qatorli bo'lishi mumkin):",
                                  reply_markup=cancel_keyboard)
        return
    await call.answer()
    try:
        await call.message.edit_reply_markup(reply_markup=hw_kb(uid))
    except Exception:
        pass


@dp.message(HwState.text)
async def hw_render(message: types.Message, state: FSMContext):
    text = (message.text or "").strip()
    if text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("🎁 Qiziqarli bo'lim", reply_markup=fun_menu)
        return
    if is_menu_text(text):
        await state.clear()
        await message.answer("↩️ Yopildi. Kerakli tugmani yana bir marta bosing.", reply_markup=fun_menu)
        return
    if not text or len(text) > 3000:
        await message.answer("✍️ 1 dan 3000 gacha belgidan iborat matn yuboring.")
        return
    await state.clear()
    o = hw_opts.get(message.from_user.id, {"paper": "lined", "ink": "blue"})
    st = await message.answer("⏳ Yozyapman…", reply_markup=fun_menu)
    try:
        font_path = await ensure_hand_font()
        pages = await asyncio.to_thread(render_handwriting, text, font_path, o["paper"], o["ink"])
        pdf = io.BytesIO()
        pages[0].save(pdf, format="PDF", save_all=True, append_images=pages[1:], resolution=200.0)
        prev = io.BytesIO()
        pv = pages[0].copy()
        pv.thumbnail((1100, 1560))
        pv.save(prev, format="JPEG", quality=88)
    except ImportError:
        await st.edit_text("⚠️ Rasm kutubxonasi o'rnatilmagan. Admin <code>pillow</code> ni requirements.txt ga qo'shishi kerak.", parse_mode="HTML")
        return
    except Exception as e:
        print("Qo'lyozma xatosi:", e)
        await st.edit_text("❌ Yozib bo'lmadi, keyinroq urinib ko'ring.")
        return
    tag = await bot_tag()
    try:
        await st.delete()
    except Exception:
        pass
    await message.answer_photo(BufferedInputFile(prev.getvalue(), "yozuv.jpg"), caption=f"📝 Tayyor! ({len(pages)} bet)\n\n✍️ {tag} orqali yozildi".strip())
    await message.answer_document(BufferedInputFile(pdf.getvalue(), "yozuv_A4.pdf"),
                                  caption="🖨 A4 PDF — printerda chiqaring. (Bot printerni o'zi boshqara olmaydi, faylni telefon/kompyuteringizdan chop eting.)")


WHEEL_TIPS = [
    "🔐 SMS kodni hech kimga aytmang — hatto «bankdan» deb qo'ng'iroq qilishsa ham.",
    "📦 Notanish odam yuborgan .apk faylni hech qachon o'rnatmang.",
    "🕌 Namoz vaqtlari ertalabki Brifingda ham keladi — «Brifing ☀️» ni yoqing.",
    "🔳 Wi-Fi parolini QR kod qilib mehmonlarga ko'rsating — «QR kod 🔳».",
    "⏰ Muhim ishni unutmaslik uchun «Eslatma ⏰» dan foydalaning.",
    "♟ Shaxmat va Shashka (Qiziqarli bo'lim) haftalik TOP-5 ga kirib, bepul tarif yuting!",
]
WHEEL_PRIZES = [
    (26, "🙂 Bugun g'ildirak jim turdi… ertaga omad kulib boqadi!", None),
    (24, "⭐️ <b>+1 XP</b> yutdingiz!", ("xp", 1)),
    (18, "⭐️⭐️ <b>+2 XP</b> yutdingiz!", ("xp", 2)),
    (10, "🔥 <b>+3 XP</b> yutdingiz!", ("xp", 3)),
    (19, "💡 Bugungi maslahat sizga!", ("tip", 0)),
    (3, "🎁🎁 <b>JACKPOT!</b> Standard tarif <b>1 kun BEPUL!</b>", ("plan", 1)),
]


@dp.message(F.text == "Omad g'ildiragi 🎡")
async def wheel_menu(message: types.Message, state: FSMContext):
    await state.clear()
    u = get_user_data(message.from_user.id)
    done = u.get("wheel_day") == apk_now().strftime("%Y-%m-%d")
    await message.answer(
        "🎡 <b>OMAD G'ILDIRAGI</b>\n━━━━━━━━━━━━━━━\nKuniga <b>1 marta</b> bepul aylantiring: XP, maslahat yoki JACKPOT — "
        "<b>Standard tarif 1 kun bepul</b>!\n"
        f"🔥 Ketma-ket kunlar: <b>{u.get('wheel_streak', 0)}</b> (7 kun ketma-ket = +5 XP bonus)\n\n"
        + ("✅ Bugun aylantirdingiz. Ertaga qaytib keling!" if done else "👇 Aylantiring!"),
        reply_markup=None if done else InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎡 Aylantirish", callback_data="wheel_spin")]]),
        parse_mode="HTML")


WHEEL_RING = ["🎁", "⭐", "💡", "🔥", "🌟", "🙂", "💎"]
_PRIZE_EMOJI = {None: "🙂", ("xp", 1): "⭐", ("xp", 2): "🌟", ("xp", 3): "🔥", ("tip", 0): "💡", ("plan", 1): "🎁"}


async def wheel_animate(msg, win):
    """G'ildirak emojilari aylanib, sekinlashib, yutuq emojisida to'xtaydi."""
    n = len(WHEEL_RING)
    target, start = WHEEL_RING.index(win), random.randrange(len(WHEEL_RING))
    steps = ((target - start) % n) + n
    for k in range(1, steps + 1):
        pos = (start + k) % n
        row = "  ".join(WHEEL_RING[(pos + d) % n] if d else f"【{WHEEL_RING[pos]}】" for d in (-2, -1, 0, 1, 2))
        text = f"🎡 <b>G'ildirak aylanmoqda…</b>\n\n⠀⠀⠀⠀⠀⠀🔻\n⠀{row}\n⠀⠀⠀⠀⠀⠀🔺"
        try:
            await msg.edit_text(text, parse_mode="HTML")
        except Exception:
            pass
        left = steps - k
        await asyncio.sleep(0.55 if left > 4 else (0.7, 0.9, 1.1, 1.3)[4 - left] if left else 0.4)


def _slot_prize_index(v):
    """🎰 natijasi (1..64) -> WHEEL_PRIZES indeksi. 777 (64) va BAR-BAR-BAR (1) = JACKPOT. Qolganlari vazn bo'yicha."""
    if v in (64, 1):
        return len(WHEEL_PRIZES) - 1
    ws = [p[0] for p in WHEEL_PRIZES[:-1]]
    r = ((v - 2) % 62) / 62.0 * sum(ws)
    acc = 0
    for i, w in enumerate(ws):
        acc += w
        if r < acc:
            return i
    return 0


def _wheel_apply(u, prize, now):
    extra = ""
    if prize:
        kind, val = prize
        if kind == "xp":
            u["apk_xp"] = u.get("apk_xp", 0) + val
        elif kind == "tip":
            extra = "\n\n" + random.choice(WHEEL_TIPS)
        elif kind == "plan":
            fmt = "%Y-%m-%d %H:%M:%S"
            cur = get_active_paid_plan(u)
            if cur:
                u["plan_expire"] = (cur[2] + timedelta(days=1)).strftime(fmt)
            else:
                u["plan"], u["plan_start"], u["plan_expire"] = "Standard", now.strftime(fmt), (now + timedelta(days=1)).strftime(fmt)
    return extra


@dp.callback_query(F.data == "wheel_spin")
async def wheel_spin(call: types.CallbackQuery):
    u = get_user_data(call.from_user.id)
    now = apk_now()
    today = now.strftime("%Y-%m-%d")
    if u.get("wheel_day") == today:
        await call.answer("Bugun aylantirgansiz. Ertaga qaytib keling! 🙂", show_alert=True)
        return
    yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    u["wheel_streak"] = (u.get("wheel_streak", 0) + 1) if u.get("wheel_day") == yesterday else 1
    u["wheel_day"] = today
    save_db(db)
    await call.answer("🎰 Aylanmoqda…")
    try:
        await call.message.edit_text("🎰 <b>OMAD G'ILDIRAGI aylanmoqda…</b>\n\n🍀 Omad sizga yor bo'lsin!", parse_mode="HTML")
    except Exception:
        pass
    # 1) Telegram'ning haqiqiy aylanuvchi 🎰 emojisi (natijani bot emas, Telegram tanlaydi — halol)
    prize, emoji, value = None, None, None
    try:
        dmsg = await bot.send_dice(call.message.chat.id, emoji="🎰")
        value = dmsg.dice.value
        await asyncio.sleep(3.2)   # aylanish animatsiyasi tugashi uchun
        idx = _slot_prize_index(value)
        _, text, prize = WHEEL_PRIZES[idx]
        emoji = _PRIZE_EMOJI.get(prize, "🙂")
    except Exception as e:
        print("🎰 dice xatosi, eski animatsiya:", e)
        weights = [p[0] for p in WHEEL_PRIZES]
        _, text, prize = random.choices(WHEEL_PRIZES, weights=weights, k=1)[0]
        emoji = _PRIZE_EMOJI.get(prize, "🙂")
        try:
            await wheel_animate(call.message, emoji)
        except Exception as e2:
            print("G'ildirak animatsiyasi:", e2)
    extra = _wheel_apply(u, prize, now)
    if u["wheel_streak"] % 7 == 0:
        u["apk_xp"] = u.get("apk_xp", 0) + 5
        extra += "\n\n🔥 7 kun ketma-ket! <b>+5 XP</b> bonus!"
    save_db(db)
    burst = "🎉🎊🎉🎊🎉\n" if prize and prize[0] == "plan" else ""
    try:
        await call.message.edit_text(f"🎡 <b>G'ildirak to'xtadi!</b> {emoji}\n\n{burst}{text}{extra}\n\n🔥 Ketma-ket: <b>{u['wheel_streak']}</b> kun", parse_mode="HTML")
    except Exception:
        await call.message.answer(f"🎡 <b>G'ildirak to'xtadi!</b> {emoji}\n\n{burst}{text}{extra}", parse_mode="HTML")


class AutoReplyState(StatesGroup):
    waiting_text = State()


def autoreply_view(u_data, can_reply=True):
    text_saved = (u_data.get("autoreply_text") or "").strip()
    mode = autoreply_mode(u_data)
    mode_label = {"open": "🟢 Ochiq", "closed": "🔴 Yopiq", "auto": "🤖 Avtomatik"}[mode]
    shown = f"<blockquote>{esc(text_saved)}</blockquote>" if text_saved else "<i>Hali matn kiritilmagan</i>"
    warn = "" if can_reply else (
        "\n\n⚠️ Botga <b>«Javob berish»</b> ruxsati berilmagan. Sozlamalar → Telegram Business → Chatbots "
        "bo'limida shu ruxsatni yoqing."
    )
    text = (
        "🤖✨ <b>Avto javob</b> ✨🤖\n"
        "━━━━━━━━━━━━━━━\n\n"
        "Siz offline (Telegramdan chiqib ketgan) yoki band bo'lsangiz, sizga yozgan odamlarga "
        "o'zingiz yozgan xabarni men yuboraman 📨\n\n"
        "<b>Rejimlar:</b>\n"
        "🟢 <b>Ochiq</b> — yubormayman. Siz Telegramda o'zingiz javob berasiz.\n"
        "🔴 <b>Yopiq</b> — odamlarga har doim xabaringizni yuboraman (siz band yoki chetdasiz).\n"
        "🤖 <b>Avtomatik</b> — aqlli rejim: siz Telegramda faol bo'lsangiz yubormayman, "
        "chiqib ketsangiz (15 daqiqa hech narsa yozmasangiz) o'zim javob beraman.\n\n"
        f"📡 Hozirgi rejim: <b>{mode_label}</b>\n"
        f"📝 Matn:\n{shown}\n\n"
        "ℹ️ Bir odamga 1 soatda ko'pi bilan <b>3 ta</b> xabar yuboriladi. Siz shu chatda o'zingiz yozayotgan bo'lsangiz "
        "(oxirgi 10 daqiqa) — yuborilmaydi.\n"
        "ℹ️ Telegram botlarga online holatingizni ko'rsatmaydi, shuning uchun «Avtomatik» rejim sizning "
        "yozishingizga qarab aniqlaydi."
        f"{warn}"
    )
    rows = []
    if text_saved:
        def mb(label, m, style):
            return ibtn(("✅ " if mode == m else "") + label, callback_data=f"ar_mode_{m}",
                        style=style if mode == m else None)
        rows.append([mb("Ochiq", "open", "success"), mb("Yopiq", "closed", "danger"), mb("Avtomatik", "auto", "primary")])
        rows.append([
            ibtn("✏️ Matnni tahrirlash", callback_data="ar_edit", style="primary"),
            ibtn("🗑 Matnni o'chirish", callback_data="ar_delete", style="danger"),
        ])
    else:
        rows.append([ibtn("✏️ Matn kiritish", callback_data="ar_edit", style="primary")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


async def autoreply_open(target, user_id, edit=False):
    """target: Message (yangi xabar) yoki CallbackQuery.message (tahrirlash)."""
    u_data = get_user_data(user_id)
    conn, st = await verify_business_connection(user_id, u_data)
    if st == "gone":
        text, kb = await chatctl_guide_view()
        text = text.replace("Chat nazorati", "Avto javob", 1).replace(
            "Bu funksiya uchun botni Telegram Business orqali ulang", "Avto javob uchun botni Telegram Business orqali ulang", 1)
        if edit:
            try:
                await target.edit_text(text, reply_markup=kb, parse_mode="HTML")
                return
            except Exception:
                pass
        await target.answer(text, reply_markup=kb, parse_mode="HTML")
        return
    if st == "error":
        await target.answer("❌ Telegram bilan bog'lanib bo'lmadi, birozdan so'ng qayta urinib ko'ring.")
        return
    rights = conn.rights if conn else None
    can_reply = bool(getattr(rights, "can_reply", False)) if rights else bool(getattr(conn, "can_reply", False))
    u_data["biz_can_msg"] = can_reply
    save_db(db)
    text, kb = autoreply_view(u_data, can_reply)
    if edit:
        try:
            await target.edit_text(text, reply_markup=kb, parse_mode="HTML")
            return
        except Exception:
            pass
    await target.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.message(F.text == "Avto javob 🤖")
async def autoreply_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await autoreply_open(message, message.from_user.id)


@dp.callback_query(F.data == "ar_edit")
async def autoreply_edit_cb(call: types.CallbackQuery, state: FSMContext):
    await state.set_state(AutoReplyState.waiting_text)
    await call.message.answer(
        "✍️ <b>Avto javob matnini yozing</b>\n\n"
        "Odamlar sizga yozganda shu matn yuboriladi. Masalan:\n"
        "<i>Salom! Hozir band/offlineman, tez orada javob beraman 🙌</i>\n\n"
        "Matnni hozir yuboring 👇",
        reply_markup=cancel_keyboard, parse_mode="HTML",
    )
    await call.answer()


@dp.message(AutoReplyState.waiting_text, F.text)
async def autoreply_save_text(message: types.Message, state: FSMContext):
    txt = (message.text or "").strip()
    if not txt:
        await message.answer("❌ Matn bo'sh bo'lmasligi kerak. Qaytadan yuboring:", reply_markup=cancel_keyboard)
        return
    if len(txt) > 1000:
        await message.answer("❌ Matn juda uzun (1000 belgidan oshmasin). Qisqaroq yuboring:", reply_markup=cancel_keyboard)
        return
    user_id = message.from_user.id
    u_data = get_user_data(user_id)
    first_time = not (u_data.get("autoreply_text") or "").strip()
    u_data["autoreply_text"] = txt
    if first_time:
        u_data["autoreply_mode"] = "auto"
    save_db(db)
    await state.clear()
    await message.answer("✅ Matn saqlandi!" + (" Rejim: 🤖 Avtomatik" if first_time else ""), reply_markup=main_menu)
    await autoreply_open(message, user_id)


@dp.message(AutoReplyState.waiting_text)
async def autoreply_wrong_input(message: types.Message):
    await message.answer("❌ Faqat matn yuboring (rasm/stiker emas).", reply_markup=cancel_keyboard)


@dp.callback_query(F.data.startswith("ar_mode_"))
async def autoreply_mode_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    if not (u_data.get("autoreply_text") or "").strip():
        await call.answer("Avval matn kiriting.", show_alert=True)
        return
    mode = call.data.replace("ar_mode_", "")
    if mode not in ("open", "closed", "auto"):
        await call.answer()
        return
    if autoreply_mode(u_data) == mode:
        await call.answer("Bu rejim allaqachon tanlangan.")
        return
    u_data["autoreply_mode"] = mode
    u_data["autoreply_active"] = mode != "open"
    save_db(db)
    msgs = {
        "open": "🟢 Ochiq: Telegramdagi vaqtingizda odamlarga xabar yubormayman.",
        "closed": "🔴 Yopiq: odamlarga xabaringizni yuboraman.",
        "auto": "🤖 Avtomatik: Telegramdan chiqib ketsangiz, o'zim javob beraman.",
    }
    await call.answer(msgs[mode], show_alert=True)
    await autoreply_open(call.message, user_id, edit=True)


@dp.callback_query(F.data == "ar_delete")
async def autoreply_delete_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    u_data["autoreply_text"] = ""
    u_data["autoreply_mode"] = "open"
    u_data["autoreply_active"] = False
    save_db(db)
    await call.answer("🗑 Matn o'chirildi")
    await autoreply_open(call.message, user_id, edit=True)


BROADCAST_EMOJIS = [
    "🔥", "✨", "🎉", "🕒", "💎", "🎁",
    "📢", "⚡️", "👑", "💰", "✅", "❤️",
    "🚀", "🌟", "🎮", "💬", "📌", "😊",
]


def broadcast_preview_kb():
    rows = []
    row = []
    for i, e in enumerate(BROADCAST_EMOJIS):
        row.append(InlineKeyboardButton(text=e, callback_data=f"bemoji_{i}"))
        if len(row) == 6:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append(
        [
            InlineKeyboardButton(text="✅ Hammaga yuborish", callback_data="broadcast_send"),
            InlineKeyboardButton(text="❌ Bekor qilish", callback_data="broadcast_cancel"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def broadcast_preview_text(text):
    return (
        "📢✨ <b>Xabar oldindan ko'rinishi</b> ✨📢\n"
        "━━━━━━━━━━━━━━━\n\n"
        f"{text}\n\n"
        "━━━━━━━━━━━━━━━\n"
        "👇 Pastdagi emojilardan bosib matningizga qo'shing, yoki yangi matn yozing (oxiriga qo'shiladi)."
    )


@dp.message(F.text == "/xabar", F.from_user.id == ADMIN_ID)
async def admin_broadcast_start(message: types.Message, state: FSMContext):
    await state.set_state(AdminBroadcast.composing)
    await state.update_data(text="")
    await message.answer(
        "📢✨ <b>Hammaga xabar yuborish</b> ✨📢\n\nYubormoqchi bo'lgan matningizni yozing 👇",
        parse_mode="HTML",
    )


@dp.message(AdminBroadcast.composing, F.text)
async def admin_broadcast_text(message: types.Message, state: FSMContext):
    data = await state.get_data()
    current = data.get("text", "")
    new_text = (current + "\n" + message.text).strip() if current else message.text
    await state.update_data(text=new_text)
    await message.answer(
        broadcast_preview_text(new_text), reply_markup=broadcast_preview_kb(), parse_mode="HTML"
    )


@dp.callback_query(AdminBroadcast.composing, F.data.startswith("bemoji_"))
async def admin_broadcast_add_emoji(call: types.CallbackQuery, state: FSMContext):
    idx = int(call.data.split("_", 1)[1])
    emoji = BROADCAST_EMOJIS[idx]
    data = await state.get_data()
    new_text = (data.get("text", "") + " " + emoji).strip()
    await state.update_data(text=new_text)
    try:
        await call.message.edit_text(
            broadcast_preview_text(new_text), reply_markup=broadcast_preview_kb(), parse_mode="HTML"
        )
    except Exception:
        pass
    await call.answer(f"{emoji} qo'shildi")


@dp.callback_query(AdminBroadcast.composing, F.data == "broadcast_cancel")
async def admin_broadcast_cancel(call: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("❌ Xabar yuborish bekor qilindi.")
    await call.answer()


@dp.callback_query(AdminBroadcast.composing, F.data == "broadcast_send")
async def admin_broadcast_send(call: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    text = data.get("text", "").strip()
    if not text:
        await call.answer("⚠️ Matn bo'sh!", show_alert=True)
        return
    await state.clear()
    try:
        await call.message.edit_text("⏳ Yuborilmoqda...")
    except Exception:
        pass

    sent, failed = 0, 0
    for str_id in list(db.keys()):
        try:
            await bot.send_message(int(str_id), text, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    try:
        await call.message.edit_text(
            f"✅✨ <b>Xabar yuborildi!</b>\n\n📬 Yetib bordi: <b>{sent}</b> ta\n🚫 Yetib bormadi: <b>{failed}</b> ta",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await call.answer("Yuborildi ✅")


@dp.message(F.document, F.from_user.id == ADMIN_ID)
async def admin_restore_from_file(message: types.Message):
    """Admin backup.json faylini botga yuborsa, ma'lumotlar shundan tiklanadi."""
    doc = message.document
    if not (doc.file_name or "").lower().endswith(".json"):
        return
    try:
        f = await bot.get_file(doc.file_id)
        buf = io.BytesIO()
        await bot.download_file(f.file_path, buf)
        data = json.loads(buf.getvalue().decode("utf-8"))
        if not isinstance(data, dict) or "db" not in data:
            await message.answer("❌ Bu zaxira (backup.json) fayliga o'xshamaydi.")
            return
        sess = _apply_backup(data)
        await message.answer(
            f"♻️ Fayldan tiklandi:\n👥 Foydalanuvchilar: {len(db)}\n"
            f"🎟 Promokodlar: {len(promos_db)}\n🕒 Soat sessiyalari: {sess}\n\n"
            f"🕒 Soatlar qayta yoqilmoqda, Restart shart emas.\n"
            f"Agar biror soat ishlamasa, o'sha foydalanuvchi soatni qayta ulashi kerak."
        )
        asyncio.create_task(resume_active_clocks())
    except Exception as e:
        await message.answer(f"❌ Tiklab bo'lmadi: {e}")


@dp.message(F.text.startswith("/addpromo"))
async def add_promo_admin_cmd(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) == 4:
        _, code, amount_str, uses_str = parts
        code_upper = code.upper()
        promos_db[code_upper] = {
            "amount": int(amount_str),
            "uses": int(uses_str)
        }
        save_promos(promos_db)

        copy_text = f"copromo {code_upper} {amount_str} {uses_str}"
        resp_msg = (
            f"✅ Promokod yaratildi: <b>{code_upper}</b> ({int(amount_str):,} so'm, {uses_str} ta limit)\n\n"
            f"📋 <b>Copy promo uchun:</b>\n"
            f"<code>{copy_text}</code>"
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="📋 Copy promo", callback_data=f"copy_promo_info_{code_upper}")]
            ]
        )
        await message.answer(resp_msg, parse_mode="HTML", reply_markup=kb)
    else:
        await message.answer("ℹ️ Foydalanish: <code>/addpromo <KOD> <summa> <limit></code>", parse_mode="HTML")


@dp.message(F.text.startswith("/3"))
async def admin_add_balance_cmd(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) == 3:
        _, target_user_id_str, amount_str = parts
        if target_user_id_str.isdigit() and amount_str.isdigit():
            target_user_id = int(target_user_id_str)
            amount = int(amount_str)

            u_data = get_user_data(target_user_id)
            u_data["balance"] += amount
            save_db(db)

            await message.answer(
                f"✅ Foydalanuvchi (<code>{target_user_id}</code>) balansiga <b>{amount:,} so'm</b> qo'shildi!\n"
                f"Jami balans: <b>{u_data['balance']:,} so'm</b>",
                parse_mode="HTML"
            )
            try:
                await bot.send_message(
                    target_user_id,
                    f"🎁 Admin tomonidan hisobingizga <b>{amount:,} so'm</b> qo'shildi! 💰",
                    parse_mode="HTML"
                )
            except Exception:
                pass
        else:
            await message.answer("❌ ID va summa faqat raqamlardan iborat bo'lishi kerak!")
    else:
        await message.answer("ℹ️ Foydalanish: <code>/3 &lt;user_id&gt; &lt;summa&gt;</code>", parse_mode="HTML")


@dp.message(F.text.startswith("/setzero"))
async def admin_set_zero_cmd(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) == 2:
        _, target_user_id_str = parts
        if target_user_id_str.isdigit():
            target_user_id = int(target_user_id_str)
            u_data = get_user_data(target_user_id)
            u_data["balance"] = 0
            save_db(db)
            await message.answer(f"✅ Foydalanuvchi (<code>{target_user_id}</code>) balansi <b>0 so'm</b> qilindi!", parse_mode="HTML")
            try:
                await bot.send_message(
                    target_user_id,
                    "⚠️ Admin tomonidan hisobingiz <b>0 so'm</b> qilib qo'yildi.",
                    parse_mode="HTML"
                )
            except Exception:
                pass
        else:
            await message.answer("❌ ID raqam noto'g'ri!")
    else:
        await message.answer("ℹ️ Foydalanish: <code>/setzero &lt;user_id&gt;</code>", parse_mode="HTML")


@dp.callback_query(F.data.startswith("copy_promo_info_"))
async def copy_promo_callback(call: types.CallbackQuery):
    c_code = call.data.replace("copy_promo_info_", "")
    pdata = promos_db.get(c_code, {})
    amt = pdata.get("amount", 0)
    uses = pdata.get("uses", 0)
    copy_payload = f"copromo {c_code} {amt} {uses}"
    await call.message.answer(
        f"📋 <b>Nusxalash uchun matn:</b>\n<code>{copy_payload}</code>",
        parse_mode="HTML"
    )
    await call.answer("Tayyor!")


@dp.message(CommandStart())
async def start_cmd(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    get_user_data(user_id)
    args = message.text.split()
    if len(args) > 1 and args[1].startswith("g_"):
        await game_join(message, args[1][2:])
        return
    if len(args) > 1 and args[1].startswith("play_") and _WA_URL:
        await message.answer("👥 Do'stingiz sizni o'yinga chaqirdi!\n⏳ U sizni kutyapti — pastdagi tugmani bosing, o'yin darhol boshlanadi 👇",
                             reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
                                 text="🎮 O'yinga kirish", web_app=WebAppInfo(url=f"{_WA_URL}?join={args[1][5:15]}"))]]))
        return
    if len(args) > 1 and args[1].isdigit():
        ref_id = int(args[1])
        if ref_id != user_id:
            u_data = get_user_data(user_id)
            if u_data.get("referred_by") is None:
                u_data["referred_by"] = ref_id
                ref_data = get_user_data(ref_id)
                ref_data["referrals_count"] = ref_data.get("referrals_count", 0) + 1
                save_db(db)

    get_user_data(user_id)
    first_name = esc(message.from_user.first_name or "Foydalanuvchi")
    await message.answer(
        f"👋✨ <b>Xush kelibsiz, {first_name}!</b> ✨\n"
        f"━━━━━━━━━━━━━━━\n"
        f"🕒 Profilingizga soat o'rnating, 🎮 PUBG UC xarid qiling va ko'proq imkoniyatlardan foydalaning.\n\n"
        f"👇 Pastdagi menyudan birini tanlang:",
        reply_markup=main_menu,
        parse_mode="HTML",
    )
    if not get_user_data(user_id).get("prayer_asked"):
        await pn_ask_consent(message)


@dp.message(F.text == "⬅️ Bekor qilish")
async def cancel_all_states(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("❌✨ Amal bekor qilindi.", reply_markup=main_menu)


@dp.message(F.text == "PUBG UC 🎮")
async def pubg_uc_menu(message: types.Message, state: FSMContext):
    await state.clear()
    text = (
        "🎮✨ <b>PUBG Mobile UC do'koni</b> ✨🎮\n"
        "━━━━━━━━━━━━━━━\n\n"
        "💎 Kerakli UC miqdorini tanlang 👇"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="60 UC - 12,500 so'm", callback_data="buy_uc_60"),
                InlineKeyboardButton(text="325 UC - 58,200 so'm", callback_data="buy_uc_325"),
            ],
            [
                InlineKeyboardButton(text="660 UC - 117,300 so'm", callback_data="buy_uc_660"),
                InlineKeyboardButton(text="1800 UC - 290,000 so'm", callback_data="buy_uc_1800"),
            ],
            [
                InlineKeyboardButton(text="3850 UC - 570,200 so'm", callback_data="buy_uc_3850"),
                InlineKeyboardButton(text="8100 UC - 1,220,000 so'm", callback_data="buy_uc_8100"),
            ],
            [
                InlineKeyboardButton(text="16200 UC - 2,400,000 so'm", callback_data="buy_uc_16200"),
                InlineKeyboardButton(text="24300 UC - 3,520,000 so'm", callback_data="buy_uc_24300"),
            ],
            [
                InlineKeyboardButton(text="32400 UC - 4,620,000 so'm", callback_data="buy_uc_32400"),
                InlineKeyboardButton(text="40500 UC - 6,000,000 so'm", callback_data="buy_uc_40500"),
            ]
        ]
    )
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data.startswith("buy_uc_"))
async def process_uc_selection(call: types.CallbackQuery, state: FSMContext):
    uc_amount = call.data.replace("buy_uc_", "")

    prices = {
        "60": 12500,
        "325": 58200,
        "660": 117300,
        "1800": 290000,
        "3850": 570200,
        "8100": 1220000,
        "16200": 2400000,
        "24300": 3520000,
        "32400": 4620000,
        "40500": 6000000,
    }

    price = prices.get(uc_amount, 0)
    user_id = call.from_user.id
    u_data = get_user_data(user_id)

    if u_data["balance"] < price:
        await call.answer(f"❌ Hisobingizda mablag' yetarli emas! Kerakli summa: {price:,} so'm", show_alert=True)
        return

    await state.update_data(uc_amount=uc_amount, uc_price=price)

    saved_id = u_data.get("saved_pubg_id")
    if saved_id:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=f"Saqlangan ID: {saved_id} ✅", callback_data=f"use_saved_id_{saved_id}")],
                [InlineKeyboardButton(text="Boshqa ID kiritish ✍️", callback_data="enter_new_pubg_id")]
            ]
        )
        await call.message.edit_text(
            f"🛒 Siz tanladingiz: <b>{uc_amount} UC</b> — <b>{price:,} so'm</b>\n\n"
            f"Sizda oldindan saqlangan PUBG ID mavjud. Qaysi biridan foydalanasiz?",
            reply_markup=kb,
            parse_mode="HTML"
        )
    else:
        await state.set_state(PubgState.waiting_for_pubg_id)
        await call.message.edit_text(
            f"🛒 Siz tanladingiz: <b>{uc_amount} UC</b> — <b>{price:,} so'm</b>\n\n"
            f"🆔 Iltimos, PUBG ID raqamingizni yuboring (Nik emas!):",
            parse_mode="HTML"
        )


@dp.callback_query(F.data.startswith("use_saved_id_"))
async def use_saved_pubg_id_cb(call: types.CallbackQuery, state: FSMContext):
    pubg_id = call.data.replace("use_saved_id_", "")
    await finalize_pubg_order(call.message, state, pubg_id, call.from_user)
    await call.answer()


@dp.callback_query(F.data == "enter_new_pubg_id")
async def enter_new_pubg_id_cb(call: types.CallbackQuery, state: FSMContext):
    await state.set_state(PubgState.waiting_for_pubg_id)
    await call.message.edit_text(
        "🆔 Iltimos, yangi PUBG ID raqamingizni yuboring (Nik emas!):",
        parse_mode="HTML"
    )


@dp.message(PubgState.waiting_for_pubg_id)
async def process_pubg_id(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("❌ Amal bekor qilindi.", reply_markup=main_menu)
        return

    pubg_id = message.text.strip()

    if not pubg_id.isdigit():
        await message.answer(
            "❌ <b>Xato!</b> Faqat ID raqamingizni tashlang (faqat raqamlardan iborat bo'lsin):",
            parse_mode="HTML"
        )
        return

    await state.update_data(pubg_id=pubg_id)

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Ha ✅", callback_data="save_pubg_yes"),
                InlineKeyboardButton(text="Yo'q ❌", callback_data="save_pubg_no")
            ]
        ]
    )
    await message.answer(
        "Shu ID ni eslab qolaylikmi?",
        reply_markup=kb
    )


@dp.callback_query(F.data.in_(["save_pubg_yes", "save_pubg_no"]))
async def process_save_pubg_choice(call: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    pubg_id = data.get("pubg_id")
    user_id = call.from_user.id
    u_data = get_user_data(user_id)

    if call.data == "save_pubg_yes":
        u_data["saved_pubg_id"] = pubg_id
        save_db(db)
        await finalize_pubg_order(call.message, state, pubg_id, call.from_user, ask_update=True)
    else:
        u_data["saved_pubg_id"] = None
        save_db(db)
        await finalize_pubg_order(call.message, state, pubg_id, call.from_user, ask_update=False)
    await call.answer()


async def finalize_pubg_order(message_obj, state: FSMContext, pubg_id: str, user_obj, ask_update=False):
    data = await state.get_data()
    uc_amount = data.get("uc_amount")
    uc_price = data.get("uc_price")

    user_id = user_obj.id
    u_data = get_user_data(user_id)

    if u_data["balance"] >= uc_price:
        u_data["balance"] -= uc_price
        save_db(db)
        await state.clear()

        await message_obj.answer(
            f"✅ <b>Buyurtmangiz qabul qilindi!</b>\n\n"
            f"🎮 Miqdor: <b>{uc_amount} UC</b>\n"
            f"🆔 PUBG ID: <code>{pubg_id}</code>\n"
            f"💵 Narxi: <b>{uc_price:,} so'm</b>\n\n"
            f"⏳ Admin UC ni profilingizga tushirgach, xabar beramiz.",
            reply_markup=main_menu,
            parse_mode="HTML"
        )

        admin_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="✅ Tushdi (Bajarildi)",
                        callback_data=f"uc_done_{user_id}_{uc_amount}"
                    )
                ]
            ]
        )

        extra_note = "\n📌 (Saqlangan ID orqali buyurtma berildi)" if ask_update else ""
        try:
            await bot.send_message(
                ADMIN_ID,
                f"🔔 <b>Yangi PUBG UC buyurtmasi!</b>{extra_note}\n\n"
                f"👤 Foydalanuvchi: <a href='tg://user?id={user_id}'>{user_obj.first_name}</a> (ID: <code>{user_id}</code>)\n"
                f"🎮 UC miqdori: <b>{uc_amount} UC</b>\n"
                f"🆔 PUBG ID: <code>{pubg_id}</code>\n"
                f"💵 Narxi: <b>{uc_price:,} so'm</b>",
                reply_markup=admin_kb,
                parse_mode="HTML"
            )
        except Exception:
            pass
    else:
        await state.clear()
        await message_obj.answer(
            "❌ Hisobingizda yetarli mablag' qolmadi.",
            reply_markup=main_menu
        )


@dp.callback_query(F.data.startswith("uc_done_"))
async def admin_uc_done(call: types.CallbackQuery):
    parts = call.data.split("_")
    if len(parts) >= 4:
        target_user_id = int(parts[2])
        uc_amount = parts[3]
    else:
        await call.answer("Xatolik: ma'lumot formati noto'g'ri!", show_alert=True)
        return

    try:
        await bot.send_message(
            target_user_id,
            f"✅ Xarid qilgan <b>{uc_amount} UC</b> pubg mobile akkauntingizga tushirib berildi! 🎮",
            parse_mode="HTML"
        )
        old_text = call.message.text or ""
        await call.message.edit_text(old_text + "\n\n<b>✅ STATUS: Bajarildi (Tushirildi)</b>", parse_mode="HTML")
        await call.answer("Foydalanuvchiga xabar yuborildi!")
    except Exception as e:
        await call.answer(f"Xatolik yuz berdi: {e}", show_alert=True)


class SupportState(StatesGroup):
    waiting_for_message = State()


support_reply_map = {}

FAQ_ITEMS = {
    "money": (
        "💰 Hisobni qanday to'ldirish mumkin?",
        "💰 <b>Hisobni qanday to'ldirish mumkin?</b>\n\n"
        "Balansingizni to'ldirish uchun \"💰 <b>Hisobni To'ldirish</b>\" bo'limiga o'ting.\n\n"
        "💳 Mavjud to'lov usulini tanlang va ko'rsatilgan ma'lumotlar bo'yicha to'lovni amalga oshiring.\n\n"
        "📸 To'lov chekini yuboring. Administrator tekshirganidan so'ng mablag' balansingizga qo'shiladi.",
    ),
    "free": (
        "🆓 Botdan bepul foydalanish mumkinmi?",
        "🆓 <b>Botdan bepul foydalanish mumkinmi?</b>\n\n"
        "Ha! Botda bepul tarif mavjud.\n\n"
        "🔰 <b>Bepul tarif:</b>\n"
        "• Profil soatidan foydalanish.\n"
        "• Default shrift.\n"
        "• Asosiy imkoniyatlar.\n\n"
        "💎 Qo'shimcha shriftlar va kengaytirilgan imkoniyatlar uchun pullik tariflardan foydalanishingiz mumkin.",
    ),
    "nopay": (
        "❓ Hisobimga pul nega tushmadi?",
        "❓ <b>Hisobimga pul nega tushmadi?</b>\n\n"
        "To'lovlar administrator tomonidan qo'lda tekshiriladi va tasdiqlanadi.\n\n"
        "⏳ Odatda tekshirish jarayoni 5–30 daqiqa davom etadi.\n\n"
        "🆘 Agar to'lovingiz uzoq vaqt tasdiqlanmasa, \"📞 <b>Admin</b>\" tugmasi orqali administratorga murojaat qiling.",
    ),
    "safe": (
        "🔒 Botni akkauntga ulash xavfsizmi?",
        "🔐 <b>Botni akkauntga ulash xavfsizmi?</b>\n\n"
        "Bot Telegram Business imkoniyatlari orqali ishlaydi.\n\n"
        "🔒 Ulanish vaqtida Telegram akkauntingiz paroli so'ralmaydi.\n\n"
        "⚠️ Bot faqat siz ruxsat bergan imkoniyatlardan foydalanishi mumkin. Ruxsatlarni ulashdan oldin diqqat bilan tekshiring.",
    ),
    "ref": (
        "🎁 Referal orqali nega pul to'lanmaydi?",
        "🎁 <b>Referal bonusi nega to'lanmadi?</b>\n\n"
        "Referal bonusi quyidagi shartlar bajarilganda beriladi:\n\n"
        "1️⃣ Do'stingiz botga aynan sizning havolangiz orqali kirishi kerak.\n\n"
        "2️⃣ Botni muvaffaqiyatli ulashi kerak.\n\n"
        "3️⃣ Birinchi marta soat funksiyasini yoqishi kerak.\n\n"
        "✅ Barcha shartlar bajarilgandan so'ng bonus hisobingizga o'tkaziladi.",
    ),
}


def help_menu_text():
    return (
        f"{pe('help', '🛟')} <b>Yordam markazi</b> {pe('spark', '✨')}\n"
        "━━━━━━━━━━━━━━━\n\n"
        "Sizga yordam berishga doimo tayyormiz!\n\n"
        "💬 Savollaringiz, takliflaringiz yoki muammolaringiz bo'lsa, bizga murojaat qiling.\n\n"
        "⚡ Murojaatlaringiz imkon qadar tez ko'rib chiqiladi."
    )


def help_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [ibtn("❓ Ko'p beriladigan savollar", callback_data="faq_list", style="danger")],
        [
            ibtn("📞 Admin", url=f"https://t.me/{ADMIN_USERNAME}", style="primary"),
            ibtn("💬 Online murojaat", callback_data="support_start", style="primary"),
        ],
        [ibtn("🧑‍💻 Dasturchi", url=f"https://t.me/{DEV_USERNAME}", style="primary")],
    ])


def faq_list_kb():
    rows = [[ibtn(title, callback_data=f"faq_{key}", style="primary")] for key, (title, _) in FAQ_ITEMS.items()]
    rows.append([ibtn("🔙 Orqaga", callback_data="faq_back_help", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(F.text == "Savollar (FAQ) ❓")
async def faq_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(help_menu_text(), reply_markup=help_menu_kb(), parse_mode="HTML")


@dp.callback_query(F.data == "faq_back_help")
async def faq_back_help_cb(call: types.CallbackQuery):
    await call.message.edit_text(help_menu_text(), reply_markup=help_menu_kb(), parse_mode="HTML")
    await call.answer()


@dp.callback_query(F.data == "faq_list")
async def faq_list_cb(call: types.CallbackQuery):
    await call.message.edit_text(
        "❓ <b>KO'P BERILADIGAN SAVOLLAR</b>\n\nJavob olmoqchi bo'lgan savolingizni tanlang:",
        reply_markup=faq_list_kb(), parse_mode="HTML",
    )
    await call.answer()


@dp.callback_query(F.data.startswith("faq_") & ~F.data.in_({"faq_list", "faq_back_help"}))
async def faq_answer_cb(call: types.CallbackQuery):
    key = call.data[4:]
    item = FAQ_ITEMS.get(key)
    if not item:
        await call.answer()
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[[ibtn("🔙 Orqaga", callback_data="faq_list", style="danger")]])
    await call.message.edit_text(item[1], reply_markup=kb, parse_mode="HTML")
    await call.answer()


@dp.callback_query(F.data == "support_start")
async def support_start_cb(call: types.CallbackQuery, state: FSMContext):
    await state.set_state(SupportState.waiting_for_message)
    await call.message.answer(
        "💬✨ <b>Online murojaat</b>\n\n"
        "Savol yoki muammoingizni yozing (matn, rasm yoki chek yuborishingiz mumkin) — xabaringiz to'g'ridan-to'g'ri adminga boradi 📨",
        reply_markup=cancel_keyboard, parse_mode="HTML",
    )
    await call.answer()


@dp.message(SupportState.waiting_for_message)
async def support_receive(message: types.Message, state: FSMContext):
    user = message.from_user
    uname = f"@{user.username}" if user.username else "username yo'q"
    try:
        copied = await bot.copy_message(ADMIN_ID, message.chat.id, message.message_id)
        info = await bot.send_message(
            ADMIN_ID,
            "📨 <b>Yangi murojaat</b>\n"
            f"👤 {esc(user.full_name)} ({uname})\n"
            f"🆔 <code>{user.id}</code>\n\n"
            "↩️ Javob berish uchun shu xabarga <b>reply</b> qiling.",
            reply_to_message_id=copied.message_id, parse_mode="HTML",
        )
        support_reply_map[copied.message_id] = user.id
        support_reply_map[info.message_id] = user.id
        await state.clear()
        await message.answer("✅ Murojaatingiz adminga yuborildi! Tez orada javob beramiz 🙌", reply_markup=main_menu)
    except Exception as e:
        print("Murojaat yuborishda xato:", e)
        await state.clear()
        await message.answer("❌ Murojaatni yuborib bo'lmadi, birozdan so'ng qayta urinib ko'ring.", reply_markup=main_menu)


@dp.message(F.from_user.id == ADMIN_ID, F.reply_to_message, F.reply_to_message.message_id.func(lambda i: i in support_reply_map))
async def admin_support_reply(message: types.Message):
    target = support_reply_map.get(message.reply_to_message.message_id)
    try:
        await bot.send_message(target, "👨‍💼 <b>Admin javobi:</b>", parse_mode="HTML")
        await bot.copy_message(target, message.chat.id, message.message_id)
        await message.answer("✅ Javob foydalanuvchiga yuborildi.")
    except Exception as e:
        await message.answer(f"❌ Yuborib bo'lmadi: {e}")


@dp.message(F.text == "Referral 💸")
async def referral_menu(message: types.Message):
    user_id = message.from_user.id
    u_data = get_user_data(user_id)
    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
    installed_count = u_data.get("clock_installed_referrals", 0)

    share_text = f"🤖 Eng zo'r profil soat boti!\n\n🔗 Mening havolam orqali kiring va soat o'rnating: {ref_link}"
    share_url = f"https://t.me/share/url?url={ref_link}&text={share_text}"

    text = (
        f"🔗✨ <b>Referral bo'limi</b> ✨🔗\n"
        f"━━━━━━━━━━━━━━━\n\n"
        f"✅ Do'stingiz havolangiz orqali botga kirib, <b>soat o'rnatganida</b> referral hisobga olinadi.\n"
        f"❌ Faqat /start bosib chiqib ketsa — hisoblanmaydi.\n\n"
        f"🎁 <b>Har bir referral uchun 900 so'm beriladi!</b>\n"
        f"📊 Jami natijangiz: <b>{installed_count} ta do'st soat o'rnatgan.</b>\n\n"
        f"🔗 Sizning havolangiz:\n<code>{ref_link}</code>\n\n"
        f"🔻 👤 <b>Do'stlarga yuborish</b> tugmasini bosing — chat tanlaysiz va tayyor post o'zi yuboriladi."
    )

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="👤 Do'stlarga yuborish",
                    url=share_url
                )
            ]
        ]
    )
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.message(F.text == "Promokod 🎟")
async def promo_menu(message: types.Message, state: FSMContext):
    await state.set_state(PromoState.waiting_for_promo)
    await message.answer(
        "🎟✨ Promokodni kiriting 👇",
        reply_markup=cancel_keyboard,
    )


@dp.message(PromoState.waiting_for_promo)
async def process_promo_code(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("❌ Amal bekor qilindi.", reply_markup=main_menu)
        return

    code = message.text.strip().upper()
    user_id = message.from_user.id
    u_data = get_user_data(user_id)

    if "used_promos" not in u_data:
        u_data["used_promos"] = []

    if code in u_data["used_promos"]:
        await message.answer("❌ Siz bu promokoddan allaqachon foylangansiz!", reply_markup=main_menu)
        await state.clear()
        return

    if code in promos_db:
        promo_info = promos_db[code]
        if promo_info["uses"] > 0:
            promo_info["uses"] -= 1
            amount = promo_info["amount"]
            u_data["balance"] += amount
            u_data["used_promos"].append(code)
            save_promos(promos_db)
            save_db(db)
            await message.answer(f"🎉 Tabriklaymiz! Promokod muvaffaqiyatli faollashtirildi va balansingizga <b>{amount:,} so'm</b> qo'shildi! 💰", reply_markup=main_menu, parse_mode="HTML")
        else:
            await message.answer("❌ Bu promokodning ishlatish limiti tugagan!", reply_markup=main_menu)
    else:
        await message.answer("❌ Bunday promokod mavjud emas yoki xato kiritildi!", reply_markup=main_menu)

    await state.clear()


def _map_range(txt, upper, lower, digits=None, exc=None):
    out = []
    for ch in txt:
        if exc and ch in exc:
            out.append(exc[ch])
        elif "A" <= ch <= "Z" and upper:
            out.append(chr(upper + ord(ch) - 65))
        elif "a" <= ch <= "z" and lower:
            out.append(chr(lower + ord(ch) - 97))
        elif "0" <= ch <= "9" and digits:
            out.append(chr(digits + ord(ch) - 48))
        else:
            out.append(ch)
    return "".join(out)


_SMALLCAPS = dict(zip("abcdefghijklmnopqrstuvwxyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ"))
_DS_EXC = {"C": "ℂ", "H": "ℍ", "N": "ℕ", "P": "ℙ", "Q": "ℚ", "R": "ℝ", "Z": "ℤ"}
_IT_EXC = {"h": "ℎ"}


def nick_fonts(t):
    """Matn uchun turli Unicode shriftlar."""
    return [
        ("Qalin", _map_range(t, 0x1D400, 0x1D41A, 0x1D7CE)),
        ("Kursiv", _map_range(t, 0x1D434, 0x1D44E, None, _IT_EXC)),
        ("Qalin kursiv", _map_range(t, 0x1D468, 0x1D482, 0x1D7CE)),
        ("Yozma (script)", _map_range(t, 0x1D4D0, 0x1D4EA, 0x1D7CE)),
        ("Gotik", _map_range(t, 0x1D56C, 0x1D586, 0x1D7CE)),
        ("Ikki chiziqli", _map_range(t, 0x1D538, 0x1D552, 0x1D7D8, _DS_EXC)),
        ("Sans", _map_range(t, 0x1D5A0, 0x1D5BA, 0x1D7E2)),
        ("Sans qalin", _map_range(t, 0x1D5D4, 0x1D5EE, 0x1D7EC)),
        ("Sans kursiv", _map_range(t, 0x1D608, 0x1D622, None)),
        ("Monospace", _map_range(t, 0x1D670, 0x1D68A, 0x1D7F6)),
        ("Keng (fullwidth)", _map_range(t, 0xFF21, 0xFF41, 0xFF10)),
        ("Aylana", _map_range(t, 0x24B6, 0x24D0, None)),
        ("To'ldirilgan aylana", _map_range(t.upper(), 0x1F150, None)),
        ("Kvadrat", _map_range(t.upper(), 0x1F130, None)),
        ("To'ldirilgan kvadrat", _map_range(t.upper(), 0x1F170, None)),
        ("Kichik bosh harf", "".join(_SMALLCAPS.get(c, c) for c in t.lower())),
        ("Chizilgan", "".join(c + "\u0336" if c.strip() else c for c in t)),
        ("Tagiga chizilgan", "".join(c + "\u0332" if c.strip() else c for c in t)),
        ("Nuqtali", "".join(c + "\u0307" if c.strip() else c for c in t)),
    ]


def nick_decorated(t, bold, script):
    """Bezak (ramka, belgilar) bilan niklar."""
    return [
        ("Qirollik", f"꧁ {bold} ꧂"),
        ("Toj", f"♛ {script} ♛"),
        ("Chaqmoq", f"⚡️ {bold} ⚡️"),
        ("Yulduz", f"★彡 {bold} 彡★"),
        ("Kitob ramka", f"『 {bold} 』"),
        ("Qalin ramka", f"【 {bold} 】"),
        ("Gul", f"༺ {script} ༻"),
        ("Olov", f"🔥 {bold} 🔥"),
        ("Yulduzcha", f"✦ {script} ✦"),
        ("Yurak", f"♡ {script} ♡"),
        ("Brilliant", f"💎 {bold} 💎"),
        ("Strelka", f"»»— {bold} —««"),
        ("Qalqon", f"🛡 {bold} 🛡"),
        ("Premium", f"✧･ﾟ: *✧･ﾟ:* {script} *:･ﾟ✧*:･ﾟ✧"),
        ("Zamonaviy", f"•°•{bold}•°•"),
        ("Oddiy chiziqlar", f"▁▂▃ {bold} ▃▂▁"),
    ]


def build_nicks(name):
    name = name.strip()[:25]
    fonts = nick_fonts(name)
    bold = fonts[0][1]
    script = fonts[3][1]
    allnicks = fonts + nick_decorated(name, bold, script)
    return {str(i + 1): (title, nick) for i, (title, nick) in enumerate(allnicks)}


@dp.message(F.text == "Nik yaratish 🤩")
async def nick_gen_menu(message: types.Message, state: FSMContext):
    await state.set_state(NickGenState.waiting_for_name)
    await message.answer(
        "🤩 <b>Nik yaratish</b>\n\n"
        "Ismingizni yoki xohlagan so'zni yozing (lotin harflarida yaxshiroq chiqadi) — "
        "men sizga <b>30 dan ortiq</b> chiroyli nik tayyorlab beraman: har xil shriftlar, ramkalar va belgilar bilan ✨",
        reply_markup=cancel_keyboard,
        parse_mode="HTML",
    )


@dp.message(NickGenState.waiting_for_name)
async def process_nick_generation(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("❌ Amal bekor qilindi.", reply_markup=main_menu)
        return
    if not message.text or not message.text.strip():
        await message.answer("✍️ Iltimos, matn yuboring.", reply_markup=cancel_keyboard)
        return

    nicks = build_nicks(message.text)
    await state.update_data(nicks=nicks)
    await state.set_state(NickGenState.waiting_for_choice)

    lines = [f"{k}. {nick}" for k, (title, nick) in nicks.items()]
    res = (
        "✨ <b>Siz uchun chiroyli niklar:</b>\n\n"
        + "\n".join(esc(l) for l in lines)
        + f"\n\n<i>💡 Kerakli nik raqamini (1 dan {len(nicks)} gacha) yuboring — men uni nusxalash uchun qulay ko'rinishda beraman. "
        "Yangi so'z bilan qayta yaratish uchun «⬅️ Bekor qilish» ni bosib, Nik yaratishni qaytadan tanlang.</i>"
    )
    await message.answer(res, reply_markup=cancel_keyboard, parse_mode="HTML")


@dp.message(NickGenState.waiting_for_choice)
async def process_nick_choice(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("❌ Amal bekor qilindi.", reply_markup=main_menu)
        return

    choice = (message.text or "").strip()
    data = await state.get_data()
    nicks = data.get("nicks", {})

    if choice in nicks:
        title, selected_nick = nicks[choice]
        await message.answer(
            f"✅ Siz tanlagan nik (<b>{esc(title)}</b>):\n\n<code>{esc(selected_nick)}</code>\n\n"
            "👆 Ustiga bossangiz nusxalanadi. Boshqasini tanlash uchun yana raqam yuboring.",
            reply_markup=cancel_keyboard,
            parse_mode="HTML",
        )
    else:
        await message.answer(f"❌ Iltimos, 1 dan {len(nicks)} gacha bo'lgan raqamlardan birini yuboring yoki Bekor qilishni bosing:", reply_markup=cancel_keyboard)


PLAN_PRICES = {"Free": 0, "Standard": 4000, "Plus": 7000, "Premium": 13000, "Ultra": 20000}
PLAN_RANK = {"Free": 0, "Standard": 1, "Plus": 2, "Premium": 3, "Ultra": 4}
PLAN_TITLES = {"Free": "🔰 Free", "Standard": "⏰ Standard", "Plus": "✨ Plus", "Premium": "⭐️ Premium", "Ultra": "💎 Ultra Premium"}


def tariffs_view(prefix="buy_plan_", changing=False):
    text = (
        "📋✨ <b>Tariflar haqida ma'lumot</b> ✨📋\n"
        "━━━━━━━━━━━━━━━\n\n"
        "📌 Tarif: 🔰 Free\n"
        "💰 Narxi: 0 so'm / oy\n"
        "✨ Imkoniyatlar:\n"
        "> Profil soat: ✅\n\n"
        "📌 Tarif: ⏰ Standard\n"
        "💰 Narxi: 4,000 so'm / oy\n"
        "✨ Imkoniyatlar:\n"
        "> Profil soat: ✅\n"
        "> Reklamasiz: ✅\n"
        "> Bioga soat: ✅\n\n"
        "📌 Tarif: ✨ Plus\n"
        "💰 Narxi: 7,000 so'm / oy\n"
        "✨ Imkoniyatlar:\n"
        "> Profil soat: ✅\n"
        "> Reklamasiz: ✅\n"
        "> Bioga soat: ✅\n\n"
        "📌 Tarif: ⭐️ Premium ✔️\n"
        "💰 Narxi: 13,000 so'm / oy\n"
        "✨ Imkoniyatlar:\n"
        "> Profil soat: ✅\n"
        "> Reklamasiz: ✅\n"
        "> Bioga soat: ✅\n"
        "> Online Mode: ✅\n"
        "> Soat fontlari: ✅\n\n"
        "📌 Tarif: 💎 Ultra Premium 🔥\n"
        "💰 Narxi: 20,000 so'm / oy\n"
        "✨ Imkoniyatlar:\n"
        "> Premium'ning HAMMA imkoniyati: ✅\n"
        "> Soat har 5 soniyada yuradi (22:11:00 → 22:11:05 → 22:11:10…): ✅\n"
        "> Telegram cheklov qo'ysa, avtomatik sekinlashib, keyin yana tezlashadi: ✅\n\n"
        "🏆 <b>Haftalik musobaqa:</b> «Firibgarni top» o'yinida TOP-1 ⭐️ Premium, TOP-2 ✨ Plus, "
        "TOP-3…5 ⏰ Standard — 15 kun BEPUL!\n\n"
        "━━━━━━━━━━━━━━━\n"
        "🛡 <b>APK qo'riqchi</b> — firibgarlardan himoya\n"
        "🎁 Mutlaqo BEPUL — hamma uchun\n\n"
        "💵 Ko'rsatilgan narxlar 1 oy uchun!\n"
        "👇 Tariflardan birini tanlang:"
    )
    if changing:
        text = "🔄 <b>Tarifni almashtirish</b>\n⚠️ Yangi tarif to'liq narxda olinadi va 30 kunga amal qiladi.\n\n" + text
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔰 Free", callback_data=f"{prefix}Free"),
                InlineKeyboardButton(text="⏰ Standard", callback_data=f"{prefix}Standard"),
            ],
            [
                InlineKeyboardButton(text="✨ Plus", callback_data=f"{prefix}Plus"),
                InlineKeyboardButton(text="⭐️ Premium", callback_data=f"{prefix}Premium"),
            ],
            [InlineKeyboardButton(text="💎 Ultra Premium — soniyali soat", callback_data=f"{prefix}Ultra")],
            [
                InlineKeyboardButton(text="🔙 Orqaga", callback_data="back_to_tariffs")
                if changing else
                InlineKeyboardButton(text="💰 Hisobni to'ldirish", callback_data="go_topup")
            ],
        ]
    )
    return text, kb


def get_active_paid_plan(u_data):
    """Faol pullik tarif bo'lsa (plan, boshlanish_dt, tugash_dt) qaytaradi, aks holda None."""
    plan = u_data.get("plan", "Free")
    exp_str = u_data.get("plan_expire", "Mavjud emas")
    if plan == "Free" or exp_str == "Mavjud emas":
        return None
    try:
        exp_dt = datetime.strptime(exp_str, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None
    if exp_dt <= datetime.now(TASHKENT_TZ).replace(tzinfo=None):
        return None
    start_str = u_data.get("plan_start")
    try:
        start_dt = datetime.strptime(start_str, "%Y-%m-%d %H:%M:%S")
    except Exception:
        start_dt = exp_dt - timedelta(days=30)
    return plan, start_dt, exp_dt


async def apply_plan_purchase(call: types.CallbackQuery, plan_name: str):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    cost = PLAN_PRICES.get(plan_name, 0)
    if u_data["balance"] < cost:
        await call.answer("❌ Hisobingizda mablag' yetarli emas! Avval hisobni to'ldiring.", show_alert=True)
        return
    u_data["balance"] -= cost
    u_data["plan"] = plan_name
    if plan_name == "Free":
        u_data["plan_expire"] = "Mavjud emas"
        u_data["plan_start"] = None
    else:
        now_dt = datetime.now(TASHKENT_TZ)
        u_data["plan_start"] = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        u_data["plan_expire"] = (now_dt + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    save_db(db)
    await call.message.edit_text(
        f"🎉 Tabriklaymiz! Siz muvaffaqiyatli <b>{plan_name}</b> tarifini tanladingiz!", parse_mode="HTML"
    )


@dp.message(F.text == "Tariflar 🛍")
async def tariffs_menu(message: types.Message):
    text, kb = tariffs_view()
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data == "back_to_tariffs")
async def back_to_tariffs_cb(call: types.CallbackQuery):
    text, kb = tariffs_view()
    await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await call.answer()


@dp.callback_query(F.data.startswith("buy_plan_"))
async def choose_plan_callback(call: types.CallbackQuery):
    plan_name = call.data.replace("buy_plan_", "")
    u_data = get_user_data(call.from_user.id)

    active = get_active_paid_plan(u_data)
    if active:
        cur_plan, start_dt, exp_dt = active
        info = (
            f"ℹ️ <b>Sizda tarif allaqachon faol!</b>\n\n"
            f"📌 Tarif: <b>{PLAN_TITLES.get(cur_plan, cur_plan)}</b>\n"
            f"🛒 Siz bu tarifni <b>{start_dt.strftime('%d.%m.%Y %H:%M')}</b> da sotib olgansiz.\n"
            f"⏳ Tarifingiz <b>{exp_dt.strftime('%d.%m.%Y %H:%M')}</b> da tugaydi."
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🔄 Tarifni almashtirish", callback_data="change_plan")],
                [InlineKeyboardButton(text="🔙 Orqaga", callback_data="back_to_tariffs")],
            ]
        )
        await call.message.edit_text(info, reply_markup=kb, parse_mode="HTML")
        await call.answer()
        return

    if u_data.get("plan") == plan_name:
        await call.answer(f"Siz allaqachon {plan_name} tarifidasiz!", show_alert=True)
        return

    await apply_plan_purchase(call, plan_name)


@dp.callback_query(F.data == "change_plan")
async def change_plan_cb(call: types.CallbackQuery):
    text, kb = tariffs_view(prefix="switch_plan_", changing=True)
    await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await call.answer()


@dp.callback_query(F.data.startswith("switch_plan_"))
async def switch_plan_cb(call: types.CallbackQuery):
    plan_name = call.data.replace("switch_plan_", "")
    u_data = get_user_data(call.from_user.id)
    if u_data.get("plan") == plan_name:
        await call.answer(f"Siz allaqachon {plan_name} tarifidasiz!", show_alert=True)
        return
    await apply_plan_purchase(call, plan_name)


@dp.callback_query(F.data == "go_topup")
async def go_topup_cb(call: types.CallbackQuery, state: FSMContext):
    await call.message.delete()
    await state.set_state(PaymentState.waiting_for_amount)
    await call.message.answer(
        "🌀 To'lov miqdorini so'mda kiriting (masalan: 10000):",
        reply_markup=cancel_keyboard,
    )


def settings_panel(u_data):
    """Soat sozlamalari matni va tugmalari (hamma joyda bir xil, tugmalar yo'qolib qolmaydi)."""
    online_status = online_status_text(u_data)
    method = u_data.get("setup_method")
    method_label = "📞 Telefon raqam" if method != "business" else "💼 Telegram Business"
    rows = [
        [InlineKeyboardButton(text="👤 Nickdagi soat sozlamalari", callback_data="set_nick_menu")],
        [InlineKeyboardButton(text="📝 Biodagi soat sozlamalari", callback_data="set_bio_menu")],
        [InlineKeyboardButton(text=f"🌐 Online rejim ({online_status})", callback_data="toggle_online_mode")],
    ]
    if u_data.get("biz_connection_id"):
        st = "✅ Yoqilgan" if u_data.get("antidelete_active", False) else "⭕️ O'chiq"
        rows.append([InlineKeyboardButton(
            text=f"💬 Chat nazorati — o'chirilgan/tahrirlangan ({st})", callback_data="toggle_antidelete")])
        ast = "✅ Yoqilgan" if u_data.get("apk_guard_active", False) else "⭕️ O'chiq"
        rows.append([InlineKeyboardButton(
            text=f"🛡 APK qo'riqchi — firibgarlikdan himoya ({ast})", callback_data="toggle_apkguard_s")])
    text = (
        f"⚙️ <b>✨ Soat sozlamalari ✨</b>\n"
        f"━━━━━━━━━━━━━━━\n"
        f"🔗 Ulanish usuli: <b>{method_label}</b>\n"
        f"━━━━━━━━━━━━━━━\n\n"
        f"Quyidagi bo'limlardan birini tanlang 👇"
    )
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(F.text == "Soat Sozlamalari ⚙️")
async def clock_settings(message: types.Message):
    user_id = message.from_user.id
    u_data = get_user_data(user_id)

    if u_data.get("clock_active") and user_id not in active_clocks:
        if not await restore_phone_clock(user_id):
            u_data["clock_active"] = False
            save_db(db)
            await message.answer(
                "⚠️ Telefon sessiyangiz topilmadi (bot qayta ishga tushgan bo'lishi mumkin). Soatni qaytadan ulang 👇"
            )
    if u_data.get("biz_active") and u_data.get("biz_connection_id") and user_id not in active_biz_clocks:
        active_biz_clocks[user_id] = True
        asyncio.create_task(start_business_clock(user_id))

    if user_id in active_clocks or user_id in active_biz_clocks:
        text, kb = settings_panel(u_data)
        await message.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        text = (
            "🕒✨ <b>Profil soatini o'rnatish</b> ✨🕒\n"
            "━━━━━━━━━━━━━━━\n\n"
            "Profilingizga chiroyli, avtomatik yangilanadigan soat qo'yish uchun 2 ta usuldan birini tanlang 👇\n\n"
            "1️⃣ <b>Telefon raqam orqali</b>\n"
            "   📞 Raqam, 🔢 Telegram kodi va (agar bo'lsa) 2 bosqichli parol orqali ulanadi.\n"
            "   ✅ Hamma uchun ishlaydi.\n\n"
            "2️⃣ <b>Telegram Business orqali</b> 💼 (tavsiya etiladi!)\n"
            "   🚫 Kod ham, parol ham kerak emas!\n"
            "   Faqat botni Sozlamalar → Telegram Business → Chatbots bo'limidan ulaysiz — tamom ✅\n"
            f"   ⚠️ Faqat Telegram Premium/Business foydalanuvchilari uchun.\n"
            "━━━━━━━━━━━━━━━\n"
            "🔒 Ma'lumotlaringiz 100% maxfiy saqlanadi va faqat soat funksiyasi uchun ishlatiladi."
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="1️⃣ 📞 Telefon raqam orqali", callback_data="setup_method_phone")],
                [InlineKeyboardButton(text="2️⃣ 💼 Telegram Business orqali", callback_data="setup_method_business")],
            ]
        )
        await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data == "setup_method_phone")
async def setup_method_phone_cb(call: types.CallbackQuery):
    text = (
        "📞✨ <b>1-usul: Telefon raqam orqali</b> ✨\n"
        "━━━━━━━━━━━━━━━\n\n"
        "📌 <b>Shartlar</b>\n"
        "1. Tekin tarifda bot profil bioingizga avtomatik kichik reklama qo'shadi.\n"
        "2. Reklamasiz soat uchun pullik tariflardan birini tanlang (🛍 Tariflar bo'limida).\n\n"
        "📖 <b>O'rnatish qo'llanmasi</b>\n"
        "1. 📞 Telefon raqamingizni yuboring.\n"
        "2. Telegramdan kelgan kodni pastdagi raqam tugmalari bilan kiriting.\n"
        "3. 2 bosqichli parolingiz bo'lsa, uni ham yuboring.\n"
        "4. 1 daqiqa ichida profilingizda avtomatik soat chiqadi ⏱\n\n"
        "🔒 <b>Xavfsizlik</b>\n"
        "Telefon, kod va parol faqat soat o'rnatish uchun ishlatiladi, uchinchi shaxslarga berilmaydi."
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="O'qib chiqdim, boshlayman ✅", callback_data="read_rules")]]
    )
    await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await call.answer()


PERMISSION_URL = "tg://settings/edit_profile"
VIDEO_GUIDE_URL = "https://t.me/profilsoat/2"


def business_guide_text(username):
    return (
        "💼✨ <b>2-usul: Telegram Business orqali</b> ✨\n"
        "━━━━━━━━━━━━━━━\n\n"
        "1️⃣ \"🛡 <b>Ruxsat berish</b>\" tugmasini bosing.\n\n"
        "2️⃣ Ochilgan oynada \"<b>Chat automation</b>\" (Chatlarni avtomatlashtirish) qatorini bosing.\n\n"
        "3️⃣ Qidiruv maydoniga bot username'ini kiriting:\n"
        f"<code>@{username}</code>\n\n"
        "4️⃣ Ruxsatlar bo'limida <b>hamma ruxsatlarni</b> yoqing:\n"
        "     ✅ Ism va bionni tahrirlash\n"
        "     ✅ Xabarlarni o'qish va boshqarish (chat nazorati uchun)\n\n"
        "5️⃣ Sozlamalarni saqlang va botga qayting — soat o'zi qo'shiladi 🕒\n\n"
        "ℹ️ Ismingiz (first name) o'zgarmaydi — soat faqat familiya o'rnida chiqadi.\n"
        "⚠️ Bu usul faqat Telegram Premium/Business foydalanuvchilari uchun mavjud."
    )


def business_guide_kb(extra_back=True):
    rows = [
        [ibtn("🛡 Ruxsat berish", url=PERMISSION_URL, style="primary")],
        [ibtn("🎬 Video Qo'llanma", url=VIDEO_GUIDE_URL, style="primary")],
        [ibtn("🔄 Qayta tekshirish (ulagandan keyin bosing)", callback_data="recheck_business", style="success")],
    ]
    if extra_back:
        rows.append([ibtn("🔙 Orqaga", callback_data="back_to_setup_methods", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.callback_query(F.data == "setup_method_business")
async def setup_method_business_cb(call: types.CallbackQuery):
    username = (await bot.get_me()).username
    await call.message.edit_text(business_guide_text(username), reply_markup=business_guide_kb(), parse_mode="HTML")
    await call.answer()


@dp.callback_query(F.data == "back_to_setup_methods")
async def back_to_setup_methods_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    text = (
        "🕒✨ <b>Profil soatini o'rnatish</b> ✨🕒\n"
        "━━━━━━━━━━━━━━━\n\n"
        "Profilingizga chiroyli, avtomatik yangilanadigan soat qo'yish uchun 2 ta usuldan birini tanlang 👇\n\n"
        "1️⃣ <b>Telefon raqam orqali</b>\n"
        "   📞 Raqam, 🔢 Telegram kodi va (agar bo'lsa) 2 bosqichli parol orqali ulanadi.\n"
        "   ✅ Hamma uchun ishlaydi.\n\n"
        "2️⃣ <b>Telegram Business orqali</b> 💼 (tavsiya etiladi!)\n"
        "   🚫 Kod ham, parol ham kerak emas!\n"
        "   Faqat botni Sozlamalar → Telegram Business → Chatbots bo'limidan ulaysiz — tamom ✅\n"
        "   ⚠️ Faqat Telegram Premium/Business foydalanuvchilari uchun.\n"
        "━━━━━━━━━━━━━━━\n"
        "🔒 Ma'lumotlaringiz 100% maxfiy saqlanadi va faqat soat funksiyasi uchun ishlatiladi."
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="1️⃣ 📞 Telefon raqam orqali", callback_data="setup_method_phone")],
            [InlineKeyboardButton(text="2️⃣ 💼 Telegram Business orqali", callback_data="setup_method_business")],
        ]
    )
    await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await call.answer()


@dp.callback_query(F.data == "toggle_antidelete")
async def toggle_antidelete_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)
    conn, st = await verify_business_connection(user_id, u_data)
    if st != "ok":
        await call.answer(
            "⚠️ Bot Telegram Business orqali ulanmagan. Avval \"Chat nazorati 💬\" bo'limidan ulang.",
            show_alert=True,
        )
        return

    u_data["antidelete_active"] = not u_data.get("antidelete_active", False)
    save_db(db)

    if u_data["antidelete_active"]:
        await call.answer(
            "✅ Chat nazorati yoqildi!\nEndi shaxsiy chatlaringizda kimdir xabarni O'CHIRSA yoki TAHRIRLASA, sizga darhol xabar beraman.",
            show_alert=True,
        )
    else:
        await call.answer("⭕️ Chat nazorati o'chirildi.", show_alert=True)

    text, kb = settings_panel(u_data)
    try:
        await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass


@dp.callback_query(F.data == "toggle_online_mode")
async def toggle_online_mode_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    u_data = get_user_data(user_id)

    if u_data.get("plan") not in PREMIUM_PLANS:
        if u_data.get("online_mode", False):
            u_data["online_mode"] = False
            save_db(db)
        await call.answer("❌ Online rejim faqat Premium ⭐️ / Ultra 💎 tarifidagi foydalanuvchilar uchun!", show_alert=True)
        return

    if user_id not in active_clocks:
        await call.answer("ℹ️ Online rejim faqat telefon raqam orqali ulanganda ishlaydi.", show_alert=True)
        await call.message.answer(
            "🌐 <b>Online rejim haqida</b>\n\n"
            "Telegram <b>Business</b> orqali ulangan botlar akkauntingizni «online» qila olmaydi — bu Telegram cheklovi.\n\n"
            "Online rejim ishlashi uchun soatni <b>📞 Telefon raqam orqali</b> ulang. "
            "Chat nazorati va Avto javob Business ulanishida avvalgidek qolaveradi ✅",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [ibtn("📞 Telefon orqali ulash", callback_data="setup_method_phone", style="primary")]
            ]),
            parse_mode="HTML",
        )
        return

    u_data["online_mode"] = not u_data.get("online_mode", False)
    save_db(db)
    if u_data["online_mode"]:
        ensure_online_task(user_id)
        try:
            client = active_clocks[user_id]
            if not client.is_connected():
                await client.connect()
            await client(functions.account.UpdateStatusRequest(offline=False))
        except Exception as e:
            print(f"Online rejim yoqishda xato ({user_id}):", e)
    await call.answer("Online rejim yoqildi 🟢" if u_data["online_mode"] else "Online rejim o'chirildi 🔴")

    text, kb = settings_panel(u_data)
    try:
        await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass


@dp.callback_query(F.data == "read_rules")
async def rules_accepted(call: types.CallbackQuery, state: FSMContext):
    u_data = get_user_data(call.from_user.id)
    u_data["setup_method"] = "phone"
    save_db(db)
    await call.message.delete()
    await state.set_state(ClockSetup.waiting_for_phone)
    await call.message.answer(
        "🕒✨ <b>Soat O'rnatish</b> ✨\n\n📞 Telefon raqamingizni jo'nating:",
        reply_markup=phone_keyboard,
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "set_nick_menu")
async def nick_menu_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    current_font = effective_font(u_data)
    sample_time = apply_font("22:55", current_font)
    font_btn_text = "✏️ Fontni o'zgartirish" + ("" if u_data.get("plan") in PREMIUM_PLANS else " 🔒")

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔴 Soatni o'chirish", callback_data="toggle_clock_off"
                )
            ],
            [
                InlineKeyboardButton(
                    text=font_btn_text, callback_data="choose_font_menu"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 Orqaga", callback_data="back_to_main_settings"
                )
            ],
        ]
    )
    await call.message.edit_text(
        f"🌐ℹ️ <b>Nickdagi soat sozlamalari</b>\n\n📊 Holat: <i>Yoniq</i> 🟢\n✏️ Font: <i>{current_font}</i>\n✨ Misol: {sample_time}",
        reply_markup=kb,
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "set_bio_menu")
async def set_bio_menu_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    bio_active = u_data.get("bio_clock", False)
    status_text = "Yoniq 🟢" if bio_active else "O'chiq 🔴"

    b_type = u_data.get("bio_type", "oddiy")
    type_names = {
        "oddiy": "Oddiy bio soat",
        "salomlashish": "Salomlashish",
        "tugilgan_kun": "Tug'ilgan kun hisoblagichi",
        "yangi_yil": "Yangi yil hisoblagichi",
        "vatan_himoyachilari": "14-yanvar (Vatan himoyachilari)",
        "sakkiz_mart": "8-mart (Xalqaro xotin-qizlar)",
        "namoz": "Namoz vaqtlari (Toshkent)",
        "taroveh": "Taroveh namozi 🌙",
        "qurbon_hayiti": "Qurbon hayiti & Namoz vaqti"
    }
    bio_type_text = type_names.get(b_type, "Oddiy bio soat")
    if b_type == "namoz":
        bio_type_text = f"Namoz vaqtlari ({city_name(city_of(u_data))})"
    elif b_type == "taroveh":
        bio_type_text = f"Taroveh namozi ({city_name(city_of(u_data))})"

    toggle_text = "Bioni o'chirish" if bio_active else "Bioni yoqish"
    toggle_cb = "toggle_bio_off" if bio_active else "toggle_bio_on"

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"🟢 {toggle_text}" if not bio_active else f"🔴 {toggle_text}", callback_data=toggle_cb
                )
            ],
            [
                InlineKeyboardButton(
                    text="🎨 Bio tipini o'zgartirish", callback_data="choose_bio_type_menu"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 Orqaga", callback_data="back_to_main_settings"
                )
            ],
        ]
    )

    if b_type in ("namoz", "taroveh"):
        kb.inline_keyboard.insert(2, [InlineKeyboardButton(text="🏙 Shaharni o'zgartirish", callback_data="namoz_city_menu")])

    info_note = ""
    if u_data.get("plan") not in BIO_PLANS:
        info_note = f"\n\nℹ️ Biodagi soat funksiyasi faqat {BIO_PLANS_TEXT} tariflarida ishlaydi."

    await call.message.edit_text(
        f"🎨 <b>Biodagi soat sozlamalari</b>\n\n📊 Holat: <i>{status_text}</i>\n🎨 Bio tipi: <i>{bio_type_text}</i>{info_note}",
        reply_markup=kb,
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "toggle_bio_on")
async def toggle_bio_on_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    if u_data.get("plan") not in BIO_PLANS:
        await call.answer(f"❌ Biodagi soat funksiyasi {BIO_PLANS_TEXT} tariflarida mavjud!", show_alert=True)
        return
    u_data["bio_clock"] = True
    save_db(db)
    asyncio.create_task(apply_business_clock_now(call.from_user.id))
    await set_bio_menu_cb(call)


@dp.callback_query(F.data == "toggle_bio_off")
async def toggle_bio_off_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    u_data["bio_clock"] = False
    u_data["biz_tag_set"] = True
    save_db(db)
    asyncio.create_task(apply_business_clock_now(call.from_user.id))
    await set_bio_menu_cb(call)


@dp.callback_query(F.data == "choose_bio_type_menu")
async def choose_bio_type_menu_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    if u_data.get("plan") not in BIO_PLANS:
        await call.answer(f"❌ Bio tiplarini o'zgartirish {BIO_PLANS_TEXT} tariflarida mavjud!", show_alert=True)
        return

    cur = u_data.get("bio_type", "oddiy")

    def mark(name, key):
        return f"{name}" + (" ✅" if cur == key else " ❌")

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=mark("Oddiy bio soat", "oddiy"), callback_data="set_btype_oddiy")],
            [InlineKeyboardButton(text=mark("Salomlashish", "salomlashish"), callback_data="set_btype_salomlashish")],
            [InlineKeyboardButton(text=mark("Tug'ilgan kun", "tugilgan_kun"), callback_data="set_btype_tugilgan_kun")],
            [InlineKeyboardButton(text=mark("Yangi yil", "yangi_yil"), callback_data="set_btype_yangi_yil")],
            [InlineKeyboardButton(text=mark("14-yanvar", "vatan_himoyachilari"), callback_data="set_btype_vatan_himoyachilari")],
            [InlineKeyboardButton(text=mark("8-mart", "sakkiz_mart"), callback_data="set_btype_sakkiz_mart")],
            [InlineKeyboardButton(text=mark("Namoz vaqtlari 🕌", "namoz"), callback_data="set_btype_namoz")],
            [InlineKeyboardButton(text=mark("Taroveh namozi 🌙", "taroveh"), callback_data="set_btype_taroveh")],
            [InlineKeyboardButton(text=mark("Qurbon hayiti & Namoz", "qurbon_hayiti"), callback_data="set_btype_qurbon_hayiti")],
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="set_bio_menu")],
        ]
    )

    desc_text = (
        "🎨 <b>Bio tipini tanlang:</b>\n\n"
        "🕒 Oddiy - Standart vaqt\n"
        "☀️ Salomlashish - Kun vaqti salomi\n"
        "🎂 Tug'ilgan kun - Shaxsiy sana\n"
        "🎄 Yangi yil - 1-yanvar 00:00 gacha kun, soat va daqiqa\n"
        "🕌 Namoz vaqtlari - Toshkent bo'yicha: hozirgi namoz qachon kirdi/chiqadi va qancha vaqt qolgani\n"
        "🌙 Taroveh namozi - xufton namozidan bomdodgacha: taroveh qachon boshlanadi va qancha vaqt qolgani\n"
        "🎖 14-yanvar - Vatan himoyachilari kuni va qolgan vaqt/hafta kuni\n"
        "🌷 8-mart - Xalqaro xotin-qizlar kuni va qolgan vaqt/hafta kuni\n"
        "🕌 Qurbon hayiti - Hayit kuni, hafta kuni, qolgan soat/kun va hayit namoz vaqti"
    )
    await call.message.edit_text(desc_text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data.startswith("set_btype_"))
async def set_btype_callback(call: types.CallbackQuery, state: FSMContext):
    btype = call.data.replace("set_btype_", "")
    u_data = get_user_data(call.from_user.id)
    if u_data.get("plan") not in BIO_PLANS:
        await call.answer(f"❌ Bio tiplarini tanlash {BIO_PLANS_TEXT} tariflarida mavjud!", show_alert=True)
        return

    u_data["bio_type"] = btype
    save_db(db)
    asyncio.create_task(apply_business_clock_now(call.from_user.id))

    if btype == "tugilgan_kun":
        await state.set_state(ClockSetup.waiting_for_birthday)
        await call.message.answer(
            "🎂 Tug'ilgan kuningizni OY-KUN formatida kiriting (masalan: 25-dekabr uchun 12-25):",
            reply_markup=cancel_keyboard
        )
        return

    if btype in ("namoz", "taroveh"):
        await call.answer("Bio tipi o'zgartirildi!")
        await show_namoz_city_menu(call)
        return

    await call.answer("Bio tipi o'zgartirildi!")
    await choose_bio_type_menu_cb(call)


def namoz_city_kb(cur):
    rows, row = [], []
    for key, val in NAMOZ_CITIES.items():
        row.append(InlineKeyboardButton(
            text=("✅ " if key == cur else "") + val[0], callback_data=f"namoz_city_{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="🔙 Orqaga", callback_data="set_bio_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show_namoz_city_menu(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    cur = city_of(u_data)
    await call.message.edit_text(
        "🕌 <b>Namoz vaqtlari</b>\n\n"
        "Shaharingizni tanlang — bio'ngizda shu shahar bo'yicha namoz vaqtlari chiqadi: "
        "hozirgi namoz qachon kirgan/qachon chiqishi va qancha vaqt qolgani. "
        "Vaqtlar O'zbekiston Musulmonlari idorasi taqvimidan olinadi va avtomatik yangilanib turadi.\n\n"
        f"📍 Hozirgi shahar: <b>{city_name(cur)}</b>",
        reply_markup=namoz_city_kb(cur),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "namoz_city_menu")
async def namoz_city_menu_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    if u_data.get("plan") not in BIO_PLANS:
        await call.answer(f"❌ Bio tiplarini o'zgartirish {BIO_PLANS_TEXT} tariflarida mavjud!", show_alert=True)
        return
    await show_namoz_city_menu(call)


async def _after_city_change(user_id, city):
    try:
        await refresh_prayer_cache([city])
    except Exception as e:
        print("Shahar vaqtlarini olishda xato:", e)
    await apply_business_clock_now(user_id)


@dp.callback_query(F.data.startswith("namoz_city_"))
async def namoz_city_pick_cb(call: types.CallbackQuery):
    key = call.data.replace("namoz_city_", "", 1)
    if key == "menu":
        return
    if key not in NAMOZ_CITIES:
        await call.answer("❌ Shahar topilmadi", show_alert=True)
        return
    u_data = get_user_data(call.from_user.id)
    if u_data.get("plan") not in BIO_PLANS:
        await call.answer(f"❌ Bio tiplarini o'zgartirish {BIO_PLANS_TEXT} tariflarida mavjud!", show_alert=True)
        return
    u_data["prayer_city"] = key
    if u_data.get("bio_type") != "taroveh":
        u_data["bio_type"] = "namoz"
    save_db(db)
    asyncio.create_task(_after_city_change(call.from_user.id, key))
    await call.answer(f"✅ {city_name(key)} tanlandi")
    await show_namoz_city_menu(call)


@dp.message(ClockSetup.waiting_for_birthday)
async def process_birthday_input(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("❌ Amal bekor qilindi.", reply_markup=main_menu)
        return

    text = message.text.strip()
    if not re.match(r"^\d{2}-\d{2}$", text):
        await message.answer("❌ Noto'g'ri format! OY-KUN ko'rinishida kiriting (masalan: 12-25):", reply_markup=cancel_keyboard)
        return

    u_data = get_user_data(message.from_user.id)
    u_data["birthday_date"] = text
    save_db(db)
    await state.clear()
    await message.answer("✅ Tug'ilgan kun muvaffaqiyatli saqlandi va bot uni avtomatik hisoblaydi! 🎂", reply_markup=main_menu)


@dp.callback_query(F.data == "back_to_main_settings")
async def back_settings_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    online_status = online_status_text(u_data)

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="👤 Nickdagi soat sozlamalari",
                    callback_data="set_nick_menu",
                )
            ],
            [
                InlineKeyboardButton(
                    text="📝 Biodagi soat sozlamalari",
                    callback_data="set_bio_menu",
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"🌐 Online rejim ({online_status})",
                    callback_data="toggle_online_mode",
                )
            ]
        ]
    )
    await call.message.edit_text(
        "⚙️ <b>Soat sozlamalari</b>\n\nQuyidagi bo'limlardan birini tanlang:",
        reply_markup=kb,
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "choose_font_menu")
async def choose_font_menu_cb(call: types.CallbackQuery):
    u_data = get_user_data(call.from_user.id)
    if u_data.get("plan") not in PREMIUM_PLANS:
        await call.answer("❌ Font o'zgartirish faqat Premium ⭐️ / Ultra 💎 tarifidagi foydalanuvchilar uchun!", show_alert=True)
        return
    cur = u_data.get("font_style", "Default")

    def mark(name):
        styled_sample = apply_font("22:55", name)
        is_selected = (cur == name)
        icon = " ✅" if is_selected else " ❌"
        return f"{name} {styled_sample}{icon}"

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=mark("Default"), callback_data="set_font_Default"),
                InlineKeyboardButton(text=mark("Monospace"), callback_data="set_font_Monospace"),
            ],
            [
                InlineKeyboardButton(text=mark("Strike-Through"), callback_data="set_font_Strike-Through"),
                InlineKeyboardButton(text=mark("SuperScript"), callback_data="set_font_SuperScript"),
            ],
            [
                InlineKeyboardButton(text=mark("SubScript"), callback_data="set_font_SubScript"),
                InlineKeyboardButton(text=mark("Bold"), callback_data="set_font_Bold"),
            ],
            [
                InlineKeyboardButton(text=mark("Bold Serif"), callback_data="set_font_Bold Serif"),
                InlineKeyboardButton(text=mark("Double Struck"), callback_data="set_font_Double Struck"),
            ],
            [
                InlineKeyboardButton(text=mark("Circle"), callback_data="set_font_Circle"),
                InlineKeyboardButton(text=mark("Double Circle"), callback_data="set_font_Double Circle"),
            ],
            [
                InlineKeyboardButton(text=mark("Dark Circle"), callback_data="set_font_Dark Circle"),
                InlineKeyboardButton(text=mark("Crazify"), callback_data="set_font_Crazify"),
            ],
            [
                InlineKeyboardButton(text="🔙 Orqaga", callback_data="set_nick_menu"),
            ],
        ]
    )

    text = (
        "✏️ <b>Font tanlash</b>\n\n"
        "Crazify Fonti barcha fontlarining aralashmasi bo'lib, har safar turli fontda soat ko'rsatadi ✨\n\n"
        "Qaysi fontni tanlaysiz?"
    )
    await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data.startswith("set_font_"))
async def set_font_callback(call: types.CallbackQuery):
    font_name = call.data.replace("set_font_", "")
    u_data = get_user_data(call.from_user.id)
    if u_data.get("plan") not in PREMIUM_PLANS:
        await call.answer("❌ Font o'zgartirish faqat Premium ⭐️ / Ultra 💎 tarifidagi foydalanuvchilar uchun!", show_alert=True)
        return
    u_data["font_style"] = font_name
    save_db(db)
    await call.answer(f"Font o'zgartirildi: {font_name}")
    await choose_font_menu_cb(call)


@dp.callback_query(F.data == "toggle_clock_off")
async def stop_clock_cb(call: types.CallbackQuery):
    user_id = call.from_user.id
    active_clocks.pop(user_id, None)
    active_biz_clocks.pop(user_id, None)
    u_data = get_user_data(user_id)
    u_data["clock_active"] = False
    u_data["biz_active"] = False
    save_db(db)
    await call.message.edit_text("🔴✨ Soat to'xtatildi!")
    await call.message.answer(
        "🏠 Asosiy menyuga qaytdingiz:", reply_markup=main_menu
    )


@dp.message(F.text == "Mening Hisobim 👤")
async def my_account(message: types.Message):
    user_id = message.from_user.id
    u_data = get_user_data(user_id)

    plan_name = u_data.get("plan", "Free")
    plan_expire = u_data.get("plan_expire", "Mavjud emas")

    text = (
        f"Sizning hisobingiz 🏷:\n\n"
        f"ID: <code>{user_id}</code>\n"
        f"Username: @{esc(message.from_user.username or 'Mavjud emas')}\n"
        f"Ism: {esc(message.from_user.full_name)}\n"
        f"Hisobdagi mablag': {u_data['balance']:,} so'm\n"
        f"Botga qo'shilgan sana: {u_data['joined_date']}\n\n"
        f"Tug'ilgan kun: {u_data.get('birthday_date', '12-25')}\n\n"
        f"Tarif: 🌟 {plan_name}\n"
        f"Tarif tugash sanasi: {plan_expire}"
    )
    await message.answer(text, reply_markup=main_menu, parse_mode="HTML")


@dp.message(F.text == "Hisobni To'ldirish 💰")
async def topup_start(message: types.Message, state: FSMContext):
    await state.set_state(PaymentState.waiting_for_amount)
    await message.answer(
        "🌀 To'lov miqdorini so'mda kiriting (masalan: 10000):",
        reply_markup=cancel_keyboard,
    )


@dp.message(PaymentState.waiting_for_amount)
async def process_amount(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("❌ Amal bekor qilindi.", reply_markup=main_menu)
        return
    if not (message.text or "").isdigit() or int(message.text) <= 0:
        await message.answer("❌ Faqat musbat raqam yuboring!", reply_markup=cancel_keyboard)
        return

    amount = int(message.text)
    await state.update_data(amount=amount)
    await state.set_state(PaymentState.waiting_for_receipt)

    text = (
        f"💳 <b>To'lov qilish uchun karta:</b>\n"
        f"<code>{CARD_NUMBER}</code>\n"
        f"👤 Egasi: {CARD_OWNER}\n"
        f"💰 Miqdor: {amount:,} so'm\n\n"
        f"📸 Yuqoridagi kartaga pul o'tkazing va to'lov cheki rasmini shu yerga yuboring:"
    )
    await message.answer(text, reply_markup=cancel_keyboard, parse_mode="HTML")


@dp.message(PaymentState.waiting_for_receipt, F.photo)
async def process_receipt(message: types.Message, state: FSMContext):
    data = await state.get_data()
    amount = data.get("amount")
    user_id = message.from_user.id
    username = esc(message.from_user.username or "Mavjud emas")
    full_name = esc(message.from_user.full_name)

    photo_file_id = message.photo[-1].file_id

    admin_text = (
        f"💰 <b>Yangi to'lov cheki!</b>\n\n"
        f"👤 Foydalanuvchi: {full_name} (@{username})\n"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"💵 Summa: <b>{amount:,} so'm</b>"
    )

    admin_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Tasdiqlash ✅",
                    callback_data=f"pay_yes_{user_id}_{amount}",
                ),
                InlineKeyboardButton(
                    text="Rad etish ❌", callback_data=f"pay_no_{user_id}"
                ),
            ]
        ]
    )

    try:
        await bot.send_photo(
            chat_id=ADMIN_ID,
            photo=photo_file_id,
            caption=admin_text,
            reply_markup=admin_kb,
            parse_mode="HTML",
        )
        await message.answer(
            "✅ Chekingiz adminga yuborildi!", reply_markup=main_menu
        )
    except Exception as e:
        await message.answer(f"❌ Xatolik yuz berdi: {e}", reply_markup=main_menu)

    await state.clear()


@dp.message(PaymentState.waiting_for_receipt)
async def receipt_not_photo(message: types.Message):
    await message.answer("📸 Iltimos, to'lov <b>chekining rasmini</b> yuboring.", reply_markup=cancel_keyboard, parse_mode="HTML")


@dp.callback_query(F.data.startswith("pay_yes_"))
async def admin_approve_payment(call: types.CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        await call.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    if "STATUS" in (call.message.caption or ""):
        await call.answer("Bu to'lov allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    parts = call.data.split("_")
    try:
        target_user_id = int(parts[2])
        amount = int(parts[3])
    except (IndexError, ValueError):
        await call.answer("Xatolik!", show_alert=True)
        return

    u_data = get_user_data(target_user_id)
    u_data["balance"] += amount
    save_db(db)

    try:
        await call.message.edit_caption(
            caption=(call.message.html_text or "") + f"\n\n<b>✅ STATUS: Tasdiqlandi ({amount:,} so'm qo'shildi)</b>",
            parse_mode="HTML",
        )
    except Exception as e:
        print("Caption tahrirlashda xato:", e)
    try:
        await bot.send_message(
            chat_id=target_user_id,
            text=f"✅ Pulingiz muvaffaqiyatli hisobingizga qo'shildi! Summa: <b>{amount:,} so'm</b> 💰",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await call.answer("Tasdiqlash bajarildi!")


class RejectState(StatesGroup):
    waiting_reason = State()
    confirm = State()


def reject_confirm_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            ibtn("🚫 Block", callback_data="rej_block", style="danger"),
            ibtn("💾 Save", callback_data="rej_save", style="success"),
        ],
        [ibtn("✏️ Sababni o'zgartirish", callback_data="rej_edit", style="primary")],
    ])


@dp.callback_query(F.data.startswith("pay_no_"))
async def admin_reject_payment(call: types.CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID:
        await call.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    if "STATUS" in (call.message.caption or ""):
        await call.answer("Bu to'lov allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    try:
        target_user_id = int(call.data.split("_")[2])
    except (IndexError, ValueError):
        await call.answer("Xatolik!", show_alert=True)
        return
    await state.set_state(RejectState.waiting_reason)
    await state.update_data(
        target=target_user_id, chat_id=call.message.chat.id,
        msg_id=call.message.message_id, caption_html=call.message.html_text or "",
    )
    await call.message.answer(
        "✍️ <b>To'lov nima uchun bekor qilindi?</b>\nSababni yozing (foydalanuvchiga ko'rsatiladi) 👇",
        reply_markup=cancel_keyboard, parse_mode="HTML",
    )
    await call.answer()


@dp.message(RejectState.waiting_reason, F.from_user.id == ADMIN_ID, F.text)
async def admin_reject_reason(message: types.Message, state: FSMContext):
    reason = (message.text or "").strip()[:500]
    if not reason:
        await message.answer("❌ Sabab bo'sh bo'lmasin. Qaytadan yozing:")
        return
    await state.update_data(reason=reason)
    await state.set_state(RejectState.confirm)
    await message.answer(
        "📋 <b>Foydalanuvchiga boradigan sabab:</b>\n"
        f"<blockquote>{esc(reason)}</blockquote>\n"
        "🚫 <b>Block</b> — foydalanuvchi botda bloklanadi\n"
        "💾 <b>Save</b> — faqat to'lov bekor qilinadi, bloklanmaydi",
        reply_markup=reject_confirm_kb(), parse_mode="HTML",
    )


@dp.callback_query(RejectState.confirm, F.data == "rej_edit")
async def admin_reject_edit(call: types.CallbackQuery, state: FSMContext):
    await state.set_state(RejectState.waiting_reason)
    await call.message.answer("✍️ Yangi sababni yozing 👇", reply_markup=cancel_keyboard)
    await call.answer()


async def _finish_reject(call: types.CallbackQuery, state: FSMContext, block: bool):
    if call.from_user.id != ADMIN_ID:
        await call.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    d = await state.get_data()
    target, reason = d.get("target"), d.get("reason", "")
    await state.clear()
    if not target:
        await call.answer("Ma'lumot topilmadi, qaytadan urinib ko'ring.", show_alert=True)
        return

    if block:
        u = get_user_data(target)
        u["banned"] = True
        u["banned_reason"] = reason
        save_db(db)
        await kick_banned([str(target)])

    status = "🚫 STATUS: Rad etildi va BLOKLANDI" if block else "❌ STATUS: Rad etildi"
    try:
        await bot.edit_message_caption(
            chat_id=d["chat_id"], message_id=d["msg_id"],
            caption=d.get("caption_html", "") + f"\n\n<b>{status}</b>\n📝 Sabab: {esc(reason)}",
            parse_mode="HTML",
        )
    except Exception as e:
        print("Chek captionini yangilashda xato:", e)

    try:
        await bot.send_message(
            target,
            "❌ <b>To'lov so'rovingiz bekor qilindi.</b>\n\n"
            "<b>Sabab:</b>\n"
            f"<blockquote>{esc(reason)}</blockquote>"
            + ("" if block else "\n\nQayta urinib ko'ring."),
            parse_mode="HTML",
        )
        if block:
            await bot.send_message(target, ban_notice_text(), reply_markup=ban_notice_kb(), parse_mode="HTML")
    except Exception:
        pass

    try:
        await call.message.edit_text(
            ("🚫 Foydalanuvchi <b>bloklandi</b> va to'lov bekor qilindi." if block
             else "💾 To'lov bekor qilindi, sabab foydalanuvchiga yuborildi.")
            + f"\n🆔 <code>{target}</code>",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await bot.send_message(ADMIN_ID, "🏠 Asosiy menyu", reply_markup=main_menu)
    await call.answer("Bajarildi ✅")


@dp.callback_query(RejectState.confirm, F.data == "rej_block")
async def admin_reject_block(call: types.CallbackQuery, state: FSMContext):
    await _finish_reject(call, state, block=True)


@dp.callback_query(RejectState.confirm, F.data == "rej_save")
async def admin_reject_save(call: types.CallbackQuery, state: FSMContext):
    await _finish_reject(call, state, block=False)


@dp.message(F.text.regexp(r"^/ban(\s|$)"), F.from_user.id == ADMIN_ID)
async def admin_ban_cmd(message: types.Message):
    parts = message.text.split(maxsplit=2)
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("ℹ️ Foydalanish: <code>/ban &lt;user_id&gt; [sabab]</code>", parse_mode="HTML")
        return
    uid = int(parts[1])
    u = get_user_data(uid)
    u["banned"] = True
    u["banned_reason"] = parts[2] if len(parts) > 2 else ""
    save_db(db)
    await kick_banned([str(uid)])
    try:
        await bot.send_message(uid, ban_notice_text(u["banned_reason"] or None), reply_markup=ban_notice_kb(), parse_mode="HTML")
    except Exception:
        pass
    await message.answer(f"🚫 <code>{uid}</code> bloklandi.", parse_mode="HTML")


@dp.message(F.text.regexp(r"^/unban(\s|$)"), F.from_user.id == ADMIN_ID)
async def admin_unban_cmd(message: types.Message):
    parts = message.text.split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("ℹ️ Foydalanish: <code>/unban &lt;user_id&gt;</code>", parse_mode="HTML")
        return
    uid = int(parts[1])
    u = get_user_data(uid)
    u["banned"] = False
    u["banned_reason"] = ""
    save_db(db)
    try:
        await bot.send_message(uid, "✅ Blokdan chiqarildingiz! Botdan qayta foydalanishingiz mumkin. /start", parse_mode="HTML")
    except Exception:
        pass
    await message.answer(f"✅ <code>{uid}</code> blokdan chiqarildi.", parse_mode="HTML")


@dp.message(ClockSetup.waiting_for_phone, F.contact | F.text)
async def process_phone(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("❌ Amal bekor qilindi.", reply_markup=main_menu)
        return

    phone = message.contact.phone_number if message.contact else message.text
    phone = re.sub(r"[^\d+]", "", phone)

    await state.set_state(ClockSetup.waiting_for_code)
    sent_msg = await message.answer("🔄 Kod yuborilmoqda...", reply_markup=ReplyKeyboardRemove())

    os.makedirs("sessions", exist_ok=True)
    old = user_sessions.pop(message.from_user.id, None)
    if old:
        try:
            await old["client"].disconnect()
        except Exception:
            pass
    client = TelegramClient(f"sessions/user_{message.from_user.id}", API_ID, API_HASH)
    await client.connect()

    try:
        send_code = await client.send_code_request(phone)
        user_sessions[message.from_user.id] = {
            "client": client,
            "phone": phone,
            "phone_code_hash": send_code.phone_code_hash,
            "code_len": getattr(getattr(send_code, "type", None), "length", None) or 5,
            "digits": "",
            "kp_msg_id": None,
        }
        await sent_msg.delete()
        await send_keypad(message, message.from_user.id)
    except Exception as e:
        await sent_msg.delete()
        await message.answer(f"❌ Xatolik: {e}", reply_markup=main_menu)
        await state.clear()


def code_keypad_text(sd):
    n = sd.get("code_len", 5)
    digits = sd.get("digits", "")
    shown = " ".join(list(digits) + ["_"] * max(0, n - len(digits)))
    return f"🔢 <b>Kod:</b>  {shown}\n\nTelegramdan kelgan kodni tugmalar bilan kiriting 👇"


def code_keypad_markup():
    def b(text, data):
        return InlineKeyboardButton(text=text, callback_data=f"kp_{data}")
    return InlineKeyboardMarkup(inline_keyboard=[
        [b("1", "1"), b("2", "2"), b("3", "3")],
        [b("4", "4"), b("5", "5"), b("6", "6")],
        [b("7", "7"), b("8", "8"), b("9", "9")],
        [b("⌫", "del"), b("0", "0"), b("✅", "ok")],
        [b("🔄 Yangi kod", "new"), b("❌ Bekor", "cancel")],
    ])


async def send_keypad(message, user_id):
    sd = user_sessions.get(user_id)
    if not sd:
        return
    sd["digits"] = ""
    sent = await message.answer(code_keypad_text(sd), reply_markup=code_keypad_markup(), parse_mode="HTML")
    sd["kp_msg_id"] = sent.message_id


async def do_sign_in(message, state, user_id, code):
    session_data = user_sessions.get(user_id)

    if not session_data:
        await message.answer("❌ Sessiya topilmadi. Qaytadan /start bosing.", reply_markup=main_menu)
        await state.clear()
        return

    client = session_data["client"]
    session_data["digits"] = ""
    phone = session_data["phone"]
    phone_code_hash = session_data["phone_code_hash"]

    try:
        await client.sign_in(phone=phone, code=code, phone_code_hash=phone_code_hash)
        active_clocks[user_id] = client
        persist_session(user_id, client)
        u_data = get_user_data(user_id)
        u_data["clock_active"] = True
        active_biz_clocks.pop(user_id, None)
        u_data["biz_active"] = False

        if not u_data.get("clock_bonus_given", False):
            u_data["clock_bonus_given"] = True
            ref_id = u_data.get("referred_by")
            if ref_id:
                ref_data = get_user_data(ref_id)
                ref_data["clock_installed_referrals"] = ref_data.get("clock_installed_referrals", 0) + 1
                ref_data["balance"] += 900
                try:
                    await bot.send_message(
                        chat_id=ref_id,
                        text="🎉 Siz taklif qilgan do'st soat o'rnatdi va balansingizga <b>900 so'm</b> qo'shildi! 💸",
                        parse_mode="HTML"
                    )
                except Exception:
                    pass

        save_db(db)

        asyncio.create_task(start_user_clock(user_id, client))
        await message.answer("✅ Muvaffaqiyatli ulandi va soat ishga tushdi! 🕒", reply_markup=main_menu)
        await state.clear()

    except SessionPasswordNeededError:
        await state.set_state(ClockSetup.waiting_for_password)
        await message.answer(
            "🔐 Akkauntingizda <b>ikki bosqichli parol (2-step verification)</b> yoqilgan ekan.\n"
            "Iltimos, Telegram parolingizni kiriting:",
            reply_markup=cancel_keyboard,
            parse_mode="HTML"
        )
    except PhoneCodeInvalidError:
        await message.answer("❌ Kod noto'g'ri. To'g'ri kodni qaytadan yuboring:", reply_markup=cancel_keyboard)
        await send_keypad(message, user_id)
    except PhoneCodeExpiredError:
        try:
            if not client.is_connected():
                await client.connect()
            new_code = await client.send_code_request(phone)
            session_data["phone_code_hash"] = new_code.phone_code_hash
            await message.answer(
                "⌛ Kod eskirgan yoki Telegram uni bloklagan edi.\n"
                "📞 Yangi kod yuborildi, uni tugmalar bilan kiriting 👇",
                reply_markup=cancel_keyboard
            )
            await send_keypad(message, user_id)
        except Exception as e2:
            await message.answer(f"❌ Yangi kod yuborib bo'lmadi: {e2}\nBekor qilib, qaytadan boshlang.", reply_markup=cancel_keyboard)
    except Exception as e:
        try:
            if not client.is_connected():
                await client.connect()
        except Exception:
            pass
        await message.answer(f"❌ Kod qabul qilinmadi: {e}\nKodni qaytadan yuboring:", reply_markup=cancel_keyboard)
        await send_keypad(message, user_id)


@dp.message(ClockSetup.waiting_for_code)
async def process_code(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("❌ Amal bekor qilindi.", reply_markup=main_menu)
        return
    code = re.sub(r"[^\d]", "", message.text or "")
    await do_sign_in(message, state, message.from_user.id, code)


@dp.callback_query(F.data.startswith("kp_"), ClockSetup.waiting_for_code)
async def code_keypad_press(call: types.CallbackQuery, state: FSMContext):
    user_id = call.from_user.id
    sd = user_sessions.get(user_id)
    if not sd:
        await call.answer("Sessiya topilmadi. /start bosing.", show_alert=True)
        await state.clear()
        return
    action = call.data[3:]

    if action == "cancel":
        await call.answer()
        old = user_sessions.pop(user_id, None)
        if old:
            try:
                await old["client"].disconnect()
            except Exception:
                pass
        await state.clear()
        try:
            await call.message.delete()
        except Exception:
            pass
        await call.message.answer("❌ Amal bekor qilindi.", reply_markup=main_menu)
        return

    if action == "new":
        try:
            client = sd["client"]
            if not client.is_connected():
                await client.connect()
            res = await client.send_code_request(sd["phone"])
            sd["phone_code_hash"] = res.phone_code_hash
            sd["digits"] = ""
            await call.answer("Yangi kod yuborildi ✅")
            try:
                await call.message.edit_text(code_keypad_text(sd), reply_markup=code_keypad_markup(), parse_mode="HTML")
            except Exception:
                pass
        except Exception as e:
            await call.answer(f"Xatolik: {e}"[:190], show_alert=True)
        return

    submit = False
    if action == "del":
        sd["digits"] = sd.get("digits", "")[:-1]
    elif action == "ok":
        if len(sd.get("digits", "")) < 4:
            await call.answer("Kod hali to'liq emas", show_alert=True)
            return
        submit = True
    elif action.isdigit():
        if len(sd.get("digits", "")) < 8:
            sd["digits"] = sd.get("digits", "") + action
        if len(sd["digits"]) >= sd.get("code_len", 5):
            submit = True
    await call.answer()

    if submit:
        code = sd["digits"]
        try:
            await call.message.delete()
        except Exception:
            pass
        await do_sign_in(call.message, state, user_id, code)
        return

    try:
        await call.message.edit_text(code_keypad_text(sd), reply_markup=code_keypad_markup(), parse_mode="HTML")
    except Exception:
        pass


@dp.callback_query(F.data.startswith("kp_"))
async def code_keypad_stale(call: types.CallbackQuery):
    await call.answer("Bu tugmalar eskirgan. Soatni qaytadan ulang.", show_alert=True)


@dp.message(ClockSetup.waiting_for_password)
async def process_password(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Bekor qilish":
        await state.clear()
        await message.answer("❌ Amal bekor qilindi.", reply_markup=main_menu)
        return

    password = message.text
    user_id = message.from_user.id
    session_data = user_sessions.get(user_id)

    if not session_data:
        await message.answer("❌ Sessiya topilmadi. Qaytadan /start bosing.", reply_markup=main_menu)
        await state.clear()
        return

    client = session_data["client"]

    try:
        await client.sign_in(password=password)
        active_clocks[user_id] = client
        persist_session(user_id, client)
        u_data = get_user_data(user_id)
        u_data["clock_active"] = True
        active_biz_clocks.pop(user_id, None)
        u_data["biz_active"] = False

        if not u_data.get("clock_bonus_given", False):
            u_data["clock_bonus_given"] = True
            ref_id = u_data.get("referred_by")
            if ref_id:
                ref_data = get_user_data(ref_id)
                ref_data["clock_installed_referrals"] = ref_data.get("clock_installed_referrals", 0) + 1
                ref_data["balance"] += 900
                try:
                    await bot.send_message(
                        chat_id=ref_id,
                        text="🎉 Siz taklif qilgan do'st so'rnatdi va balansingizga <b>900 so'm</b> qo'shildi! 💸",
                        parse_mode="HTML"
                    )
                except Exception:
                    pass

        save_db(db)

        asyncio.create_task(start_user_clock(user_id, client))
        await message.answer("✅ Parol qabul qilindi! Muvaffaqiyatli ulandi va soat ishga tushdi! 🕒", reply_markup=main_menu)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Parol xato: {e}\nQaytadan parolni kiriting:", reply_markup=cancel_keyboard)


_restore_locks = {}


def persist_session(user_id, client):
    """Telethon sessiyasini matn (StringSession) ko'rinishida bazaga saqlaydi.
    Baza GitHub'ga zaxiralanadi — shuning uchun bot qayta ishga tushsa/deploy bo'lsa ham sessiya YO'QOLMAYDI."""
    try:
        s = StringSession.save(client.session)
        if not s:
            return
        u = get_user_data(user_id)
        if u.get("tg_session") != s:
            u["tg_session"] = s
            save_db(db)
    except Exception as e:
        print(f"Sessiyani saqlash xatosi {user_id}: {e}")


async def _try_client(session_obj, user_id):
    """Sessiya bilan ulanib ko'radi. -> (client|None, holat) holat: 'ok' | 'invalid' | 'error'"""
    client = None
    try:
        client = TelegramClient(session_obj, API_ID, API_HASH)
        await client.connect()
        if await client.is_user_authorized():
            return client, "ok"
        await client.disconnect()
        return None, "invalid"
    except (AuthKeyDuplicatedError, UserDeactivatedError):
        status = "invalid"
    except Exception as e:
        print(f"Sessiyani tiklash xatosi {user_id}: {e}")
        status = "error"
    if client is not None:
        try:
            await client.disconnect()
        except Exception:
            pass
    return None, status


async def restore_phone_clock(user_id, retries=3):
    """Bazada soat 'faol' deb turgan, lekin xotirada ulanishi yo'q (bot qayta ishga tushgan, tarmoq xatosi...)
    foydalanuvchi uchun sessiyani tiklaydi: avval disk fayli, keyin bazadagi matnli sessiya (tg_session).
    Muvaffaqiyatli bo'lsa True. Bir foydalanuvchi uchun bir vaqtda faqat bitta tiklash ishlaydi."""
    if user_id in active_clocks:
        return True
    lock = _restore_locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        if user_id in active_clocks:
            return True
        for attempt in range(retries):
            candidates = []
            if os.path.exists(f"sessions/user_{user_id}.session"):
                candidates.append(f"sessions/user_{user_id}")
            s = get_user_data(user_id).get("tg_session")
            if s:
                candidates.append(StringSession(s))
            if not candidates:
                return False
            had_error = False
            for cand in candidates:
                client, status = await _try_client(cand, user_id)
                if status == "ok":
                    active_clocks[user_id] = client
                    persist_session(user_id, client)
                    asyncio.create_task(start_user_clock(user_id, client))
                    return True
                if status == "error":
                    had_error = True
            if not had_error:
                return False
            await asyncio.sleep(5 * (attempt + 1))
        return False


async def fallback_to_business_clock(user_id, u_data):
    """Telefon sessiyasi yo'qolgan bo'lsa-yu, Business ulanishida ism huquqi bo'lsa — soatni avtomatik Business'ga o'tkazadi."""
    if u_data.get("biz_connection_id") and u_data.get("biz_can_name"):
        u_data["biz_active"] = True
        u_data["setup_method"] = "business"
        save_db(db)
        if user_id not in active_biz_clocks:
            active_biz_clocks[user_id] = True
            asyncio.create_task(start_business_clock(user_id))
        return True
    return False


async def bootstrap_from_github():
    """Bot ishga tushganda GitHub'dagi bazadan yetishmayotgan foydalanuvchilar va sessiyalarni (tg_session) qo'shib oladi."""
    if not GITHUB_TOKEN:
        return
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
            remote = await fetch_remote_db(session)
            if not scammers_db:
                rs = await fetch_remote_json(session, SCAM_FILE)
                if isinstance(rs, dict) and rs:
                    scammers_db.update(rs)
                    _write_scammers()
        if not remote:
            return
        changed = False
        for uid, r in remote.items():
            if not isinstance(r, dict):
                continue
            cur = db.get(uid)
            if cur is None:
                db[uid] = copy.deepcopy(r)
                changed = True
                continue
            cur_fresh = (cur.get("plan", "Free") == "Free" and not cur.get("balance")
                         and not cur.get("tg_session") and not cur.get("biz_connection_id"))
            if cur_fresh and (r.get("plan", "Free") != "Free" or r.get("balance")
                              or r.get("apk_trial_start") or r.get("apk_paid_until")):
                db[uid] = copy.deepcopy(r)
                changed = True
                continue
            for k in ("tg_session", "clock_active", "biz_connection_id", "biz_can_name", "biz_can_bio", "biz_can_msg", "biz_can_read",
                      "antidelete_active", "apk_guard_active", "apk_mode", "apk_trial_start", "apk_paid_until",
                      "apk_trusted", "apk_blocked", "apk_warned", "apk_quarantine", "apk_xp", "apk_games", "apk_best",
                      "apk_sxp", "apk_season", "apk_sxp_t", "apk_prize_season", "apk_day", "apk_day_xp", "wheel_day", "wheel_streak", "dl_day", "dl_n", "ai_day", "ai_n", "tr_day", "tr_n",
                      "reminders", "brief_on", "brief_time", "brief_last"):
                if r.get(k) and not cur.get(k):
                    cur[k] = copy.deepcopy(r[k])
                    changed = True
        if changed:
            with db_lock:
                with open(DB_FILE, "w", encoding="utf-8") as f:
                    json.dump(db, f, ensure_ascii=False, indent=4)
    except Exception as e:
        print("GitHub'dan tiklashda xato:", e)


async def resume_active_clocks():
    for str_id, u_data in list(db.items()):
        if u_data.get("banned"):
            continue
        if u_data.get("biz_connection_id"):
            await verify_business_connection(int(str_id), u_data)
            await asyncio.sleep(0.05)
        if u_data.get("biz_connection_id"):
            biz_conn_to_user[u_data["biz_connection_id"]] = int(str_id)

        if u_data.get("biz_active", False) and u_data.get("biz_connection_id"):
            user_id = int(str_id)
            if user_id not in active_biz_clocks:
                active_biz_clocks[user_id] = True
                asyncio.create_task(start_business_clock(user_id))

        if u_data.get("clock_active", False):
            user_id = int(str_id)
            if user_id in active_clocks:
                continue
            if not await restore_phone_clock(user_id):
                u_data["clock_active"] = False
                switched = await fallback_to_business_clock(user_id, u_data)
                save_db(db)
                if switched:
                    note = (
                        "ℹ️ Telefon sessiyangiz yaroqsiz bo'lib qoldi, shuning uchun soat avtomatik "
                        "💼 Telegram Business orqali davom etmoqda.\n"
                        "💬 Chat nazorati va avto javob ishlashda davom etadi.\n"
                        "Telefon orqali qayta ulash uchun «Soat Sozlamalari ⚙️» ga kiring."
                    )
                else:
                    biz_note = (
                        "\n💬 Chat nazorati va avto javob (Business orqali) ishlashda davom etadi."
                        if u_data.get("biz_connection_id") else ""
                    )
                    note = (
                        "⚠️ Telefon orqali ulangan soat sessiyangiz yaroqsiz bo'lib qoldi, shuning uchun soat to'xtadi."
                        f"{biz_note}\n«Soat Sozlamalari ⚙️» orqali qaytadan ulang 🙏"
                    )
                try:
                    await bot.send_message(user_id, note)
                except Exception:
                    pass


async def self_keepalive():
    """Render bepul tarifida 15 daqiqa harakatsizlikdan keyin servis uxlaydi — shuni oldini oladi (kech javobning asosiy sababi)."""
    url = (os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if not url:
        return
    while True:
        await asyncio.sleep(540)
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(url + "/", timeout=aiohttp.ClientTimeout(total=20)) as r:
                    await r.read()
        except Exception as e:
            print("keepalive:", repr(e)[:100])


async def main():
    global MAIN_LOOP
    MAIN_LOOP = asyncio.get_running_loop()
    os.makedirs("sessions", exist_ok=True)
    print("ABDULLOHNING BOTI ISHGA TUSHDI")
    try:
        await bot.delete_webhook(drop_pending_updates=True)
    except Exception as e:
        print("Webhook tozalashda xato (e'tiborsiz qoldirsa bo'ladi):", e)

    try:
        await bot.set_my_commands(
            [BotCommand(command="start", description="🏠 Botni ishga tushirish")],
            scope=BotCommandScopeDefault(),
        )
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="🏠 Botni ishga tushirish"),
                BotCommand(command="xabar", description="📢 Hammaga xabar yuborish"),
                BotCommand(command="aitest", description="🔎 Gemini tashxisi"),
            ],
            scope=BotCommandScopeChat(chat_id=ADMIN_ID),
        )
    except Exception as e:
        print("Buyruqlar menyusini sozlashda xato:", e)
    await bootstrap_from_github()
    global _last_synced
    _last_synced = copy.deepcopy(db)
    asyncio.create_task(prayer_refresh_loop())
    asyncio.create_task(prayer_notify_loop())
    asyncio.create_task(update_ytdlp_bg())
    asyncio.create_task(resume_active_clocks())
    asyncio.create_task(services_loop())
    asyncio.create_task(self_keepalive())
    dp.message.outer_middleware(BanMiddleware())
    dp.callback_query.outer_middleware(BanMiddleware())
    if GITHUB_TOKEN:
        asyncio.create_task(sync_remote_loop())
        asyncio.create_task(github_autosave_loop())

    try:
        import signal

        async def _graceful_stop():
            try:
                await asyncio.wait_for(push_to_github(), timeout=20)
            except Exception as e:
                print("O'chirishdan oldin saqlashda xato:", e)
            try:
                await dp.stop_polling()
            except Exception:
                pass

        asyncio.get_running_loop().add_signal_handler(
            signal.SIGTERM, lambda: asyncio.create_task(_graceful_stop()))
    except Exception as e:
        print("SIGTERM handler o'rnatilmadi:", e)

    await dp.start_polling(bot)


if __name__ == "__main__":
    os.makedirs("sessions", exist_ok=True)
    threading.Thread(target=run_web_server, daemon=True).start()
    asyncio.run(main())
