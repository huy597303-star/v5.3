import asyncio
import base64
import hashlib
from datetime import datetime, timedelta, timezone
import email as email_lib
from email.header import decode_header
from email.utils import parsedate_to_datetime
import hmac
import imaplib
import struct
import time
import html
import io
import json
import logging
import os
from typing import Optional
import re
import sqlite3
from contextlib import contextmanager
from urllib.parse import quote
import aiohttp
from aiohttp import web
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from telegram.error import BadRequest, NetworkError, TimedOut
from telegram.request import HTTPXRequest
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ----------------- LOGGING ----------------- #
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

# ----------------- CẤU HÌNH HỆ THỐNG ----------------- #
# Khuyến nghị đặt biến môi trường khi deploy thực tế để bảo mật token
TOKEN = os.getenv("BOT_TOKEN", "9124643930:AAGwIcWlz6DYBQXotvKC6RuiXncQH5vrjl0")
ADMIN_IDS = [8913526767]
SEPAY_API_TOKEN = os.getenv(
    "SEPAY_API_TOKEN",
    "9OAOWJ7EPNEIWSUMZ93V0OACREYI8U3JTFWS1LG7WVSK4DSCUCFZIX6XHFQNBE18",
)
REQUIRE_SEPAY_AUTH = True  # Bật kiểm tra Authorization header từ SePay

# Tự động dùng Railway Volume (/data) nếu có để không mất dữ liệu khi deploy lại
DB_PATH = os.getenv(
    "DB_PATH",
    "/data/bot_store.db" if os.path.isdir("/data") else "bot_store.db",
)
DEFAULT_PRICE = 7000
REG_FB_PRICE = 3800  # Giá dịch vụ reg acc Facebook thuê (VNĐ/acc)
REG_FB_MIN_QTY = 5  # Số lượng tối thiểu mỗi đơn reg FB thuê
AUTO_CHECK_INTERVAL_SEC = 30 * 60  # Tự động kiểm tra live/die kho FB mỗi 30 phút
LOW_STOCK_THRESHOLD = 2  # Ngưỡng cảnh báo sắp hết hàng cho Admin
WARRANTY_HOURS = 10  # Thời hạn bảo hành đơn hàng (giờ)
DAILY_SOLD_REPORT_HOUR = 21  # Giờ gửi tổng hợp UID đã bán (giờ VN)
DAILY_SOLD_REPORT_MINUTE = 30  # Phút gửi tổng hợp UID đã bán (21:30 VN)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()  # Đặt trong Railway Variables để bật ChatGPT (gpt-4o-mini)
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()  # Dự phòng nếu chưa gắn OPENAI_API_KEY
WELCOME_VOUCHER_CODE = "WELCOME10"  # Mã giảm giá tự tặng khách /start lần đầu (đặt "" để tắt)
WELCOME_VOUCHER_PERCENT = 10  # Giảm 10% cho đơn đầu
WELCOME_VOUCHER_MIN_ORDER = 5000  # Đơn tối thiểu 5.000đ

# Danh sách gói thuê tool (có thể thêm nhiều gói sau này)
TOOL_RENT_ITEMS = [
    {
        "code": "reg_fb",
        "name": "Tool Reg FB",
        "price": 250000,
        "duration": "1 tháng",
    },
]

# Bảng giá Clone kẹp Page (bao up avatar + bìa, tối thiểu 5 acc)
CLONE_PAGE_MIN_QTY = 5
CLONE_PAGE_PACKAGES = [
    {"pages": 2, "price": 4500},
    {"pages": 3, "price": 5500},
    {"pages": 4, "price": 6500},
    {"pages": 5, "price": 7000},
    {"pages": 6, "price": 8000},
    {"pages": 7, "price": 9000},
    {"pages": 8, "price": 10000},
    {"pages": 9, "price": 11000},
    {"pages": 10, "price": 12000},
]

# Thông tin ngân hàng & VietQR
# Danh sách ngân hàng nhận tiền (TPBank)
BANK_ACCOUNTS = [
    {
        "code": "TPB",
        "bin": "970423",
        "display_name": "TPBANK",
        "account_no": "83862042009",
        "account_name": "PHAM VAN TUNG",
    },
]

# Giữ biến chính tương thích ngược
BANK_CODE = BANK_ACCOUNTS[0]["code"]
BANK_BIN = BANK_ACCOUNTS[0]["bin"]
BANK_DISPLAY_NAME = BANK_ACCOUNTS[0]["display_name"]
BANK_ACCOUNT_NO = BANK_ACCOUNTS[0]["account_no"]
BANK_ACCOUNT_NAME = BANK_ACCOUNTS[0]["account_name"]

# Thông tin hỗ trợ (đồng bộ toàn hệ thống)
SUPPORT_ADMIN = "@tqclone"
SUPPORT_ZALO = "0376610252"
SUPPORT_GROUP = "https://zalo.me/g/m0bewog9wyz4uynvlbsn"

WARRANTY_POLICY = """CHÍNH SÁCH BẢO HÀNH (10 GIỜ)
• Thời gian bảo hành: 10 giờ kể từ lúc mua hàng thành công.
• Phạm vi: Đổi mới hoặc hoàn tiền nếu tài khoản/mã bị lỗi đăng nhập, sai thông tin hoặc không sử dụng được ngay khi nhận.
• Không bảo hành: Khách đã đổi mật khẩu/thông tin, sử dụng sai nền tảng, vi phạm quy định dịch vụ hoặc quá thời hạn 10 giờ.
• Liên hệ bảo hành: Gửi mã đơn hàng kèm ảnh chụp lỗi cho Admin @tqclone (hoặc Zalo 0376610252)."""

# Bảng giá mặc định (tự động đồng bộ vào database khi khởi chạy)
DEFAULT_PRICES = {
    "voucher 10 bumx": 7000,
}

# ----------------- DATABASE ----------------- #
@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                full_name TEXT DEFAULT '',
                balance INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT NOT NULL,
                account_info TEXT NOT NULL,
                status TEXT DEFAULT 'AVAILABLE',
                buyer_id INTEGER,
                sold_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS product_prices (
                product_key TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                price INTEGER NOT NULL
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product_name TEXT NOT NULL,
                account_info TEXT NOT NULL,
                price INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                tx_type TEXT NOT NULL,
                tx_ref TEXT UNIQUE,
                note TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS deposit_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                full_name TEXT DEFAULT '',
                amount INTEGER DEFAULT 0,
                photo_file_id TEXT NOT NULL,
                caption TEXT DEFAULT '',
                status TEXT DEFAULT 'PENDING',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS reg_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                full_name TEXT DEFAULT '',
                qty INTEGER NOT NULL,
                unit_price INTEGER NOT NULL,
                total_price INTEGER NOT NULL,
                status TEXT DEFAULT 'PENDING',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS vouchers (
                code TEXT PRIMARY KEY,
                discount_type TEXT NOT NULL,
                discount_value INTEGER NOT NULL,
                max_uses INTEGER DEFAULT 0,
                used_count INTEGER DEFAULT 0,
                min_order INTEGER DEFAULT 5000,
                active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS voucher_uses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                used_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(code, user_id)
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS warranty_claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER UNIQUE NOT NULL,
                user_id INTEGER NOT NULL,
                reason TEXT DEFAULT '',
                status TEXT DEFAULT 'PENDING',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS feedbacks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                user_name TEXT DEFAULT '',
                rating INTEGER NOT NULL,
                comment TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # Nâng cấp schema cũ nếu người dùng đã có sẵn bot_store.db từ bản trước
        user_cols = {r["name"] for r in cursor.execute("PRAGMA table_info(users)")}
        if "full_name" not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN full_name TEXT DEFAULT ''")
        if "created_at" not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN created_at TIMESTAMP")
        if "referred_by" not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN referred_by INTEGER")
        if "ref_rewarded" not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN ref_rewarded INTEGER DEFAULT 0")

        voucher_cols = {r["name"] for r in cursor.execute("PRAGMA table_info(vouchers)")}
        if "min_order" not in voucher_cols:
            cursor.execute("ALTER TABLE vouchers ADD COLUMN min_order INTEGER DEFAULT 5000")

        acc_cols = {r["name"] for r in cursor.execute("PRAGMA table_info(accounts)")}
        if "buyer_id" not in acc_cols:
            cursor.execute("ALTER TABLE accounts ADD COLUMN buyer_id INTEGER")
        if "sold_at" not in acc_cols:
            cursor.execute("ALTER TABLE accounts ADD COLUMN sold_at TIMESTAMP")
        if "photo_file_id" not in acc_cols:
            cursor.execute("ALTER TABLE accounts ADD COLUMN photo_file_id TEXT DEFAULT ''")

        # Nạp bảng giá mặc định nếu chưa có
        for key, price in DEFAULT_PRICES.items():
            cursor.execute(
                """
                INSERT OR IGNORE INTO product_prices (product_key, display_name, price)
                VALUES (?, ?, ?)
                """,
                (key.strip().lower(), key.strip().upper(), int(price)),
            )


init_db()


def ensure_user(user_id: int, full_name: str = "") -> int:
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            cursor.execute(
                "INSERT INTO users (user_id, full_name, balance) VALUES (?, ?, 0)",
                (user_id, full_name),
            )
            return 0
        if full_name:
            cursor.execute(
                "UPDATE users SET full_name = ? WHERE user_id = ?",
                (full_name, user_id),
            )
        return int(row["balance"])


def ensure_user_check_new(user_id: int, full_name: str = "") -> tuple:
    """Trả về (balance, is_new_user)."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            cursor.execute(
                "INSERT INTO users (user_id, full_name, balance) VALUES (?, ?, 0)",
                (user_id, full_name),
            )
            return 0, True
        if full_name:
            cursor.execute(
                "UPDATE users SET full_name = ? WHERE user_id = ?",
                (full_name, user_id),
            )
        return int(row["balance"]), False


def ensure_welcome_voucher():
    """Đảm bảo mã WELCOME10 tồn tại & đang hoạt động (mỗi khách chỉ dùng 1 lần nhờ bảng voucher_uses)."""
    if not WELCOME_VOUCHER_CODE:
        return
    with get_db() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO vouchers (code, discount_type, discount_value, max_uses, used_count, min_order, active)
            VALUES (?, 'PERCENT', ?, 0, 0, ?, 1)
            """,
            (WELCOME_VOUCHER_CODE.upper(), WELCOME_VOUCHER_PERCENT, WELCOME_VOUCHER_MIN_ORDER),
        )


def get_user_balance(user_id: int) -> int:
    return ensure_user(user_id)


def update_user_balance(
    user_id: int,
    amount: int,
    tx_type: str = "MANUAL",
    tx_ref: Optional[str] = None,
    note: str = "",
) -> bool:
    """
    Cộng/trừ tiền an toàn, có chống trùng lặp theo tx_ref (idempotent).
    Trả về True nếu ghi nhận thành công, False nếu tx_ref đã tồn tại.
    """
    with get_db() as conn:
        cursor = conn.cursor()
        if tx_ref:
            try:
                cursor.execute(
                    """
                    INSERT INTO transactions (user_id, amount, tx_type, tx_ref, note)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (user_id, amount, tx_type, tx_ref, note),
                )
            except sqlite3.IntegrityError:
                return False
        else:
            cursor.execute(
                """
                INSERT INTO transactions (user_id, amount, tx_type, note)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, amount, tx_type, note),
            )

        cursor.execute(
            """
            INSERT INTO users (user_id, balance) VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?
            """,
            (user_id, amount, amount),
        )
        return True


def norm_product_key(name: str) -> str:
    """Chuẩn hoá tên sản phẩm: gộp nhiều khoảng trắng, chuẩn hoá dấu gạch ngang & chữ thường."""
    s = (name or "").replace("\u00a0", " ")
    s = s.replace("–", "-").replace("—", "-").replace("−", "-")
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def get_product_price(product_name: str) -> int:
    raw_key = (product_name or "").strip().lower()
    norm_key = norm_product_key(product_name)
    with get_db() as conn:
        cursor = conn.cursor()
        # 1. Khớp chính xác (cả key gốc lẫn key chuẩn hoá)
        row = cursor.execute(
            "SELECT price FROM product_prices WHERE product_key = ? OR product_key = ?",
            (raw_key, norm_key),
        ).fetchone()
        if row:
            return int(row["price"])
        # 2. Quét toàn bộ bảng giá theo norm_product_key (trị dứt điểm lỗi 2 dấu cách / gạch ngang lạ)
        rows = cursor.execute(
            "SELECT product_key, display_name, price FROM product_prices"
        ).fetchall()
        for r in rows:
            rk = norm_product_key(r["product_key"])
            dn = norm_product_key(r["display_name"])
            if rk == norm_key or dn == norm_key:
                return int(r["price"])
        # 3. Khớp từ khóa con
        for r in rows:
            rk = norm_product_key(r["product_key"])
            if rk and rk in norm_key:
                return int(r["price"])
    return DEFAULT_PRICE


def get_grouped_stock():
    """Trả về danh sách sản phẩm còn hàng, gom nhóm không phân biệt hoa thường."""
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT MIN(id) AS rep_id,
                   MIN(product_name) AS product_name,
                   COUNT(*) AS qty
            FROM accounts
            WHERE status = 'AVAILABLE'
            GROUP BY LOWER(TRIM(product_name))
            ORDER BY LOWER(TRIM(product_name)) ASC
            """
        ).fetchall()
    result = []
    for r in rows:
        name = r["product_name"]
        result.append(
            {
                "rep_id": r["rep_id"],
                "name": name,
                "qty": r["qty"],
                "price": get_product_price(name),
            }
        )
    return result


def get_user_stats(user_id: int) -> dict:
    with get_db() as conn:
        bal_row = conn.execute(
            "SELECT balance FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        balance = int(bal_row["balance"]) if bal_row else 0
        order_count = conn.execute(
            "SELECT COUNT(*) AS c FROM orders WHERE user_id = ?", (user_id,)
        ).fetchone()["c"]
        total_deposit = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS s FROM transactions WHERE user_id = ? AND amount > 0",
            (user_id,),
        ).fetchone()["s"]
    return {
        "balance": balance,
        "orders": int(order_count),
        "total_deposit": int(total_deposit),
    }


def fmt_vnd(amount: int) -> str:
    return f"{int(amount):,}đ".replace(",", ".")


GAME_KEYWORDS = (
    "liên quân", "lien quan", "free fire", "freefire", "pubg", "roblox",
    "genshin", "valorant", "steam", "lmht", "lol", "game", "minecraft",
    "fifa", "fc online", "tft", "tốc chiến", "toc chien", "naruto",
    "clash", "brawl", "epic", "zing", "garena", "riot",
)


PLATFORM_RULES = {
    "GAME": [
        ("LQ", "⚔️ Liên Quân", ("liên quân", "lien quan", " lq", "lq ")),
        ("FF", "🔥 Free Fire", ("free fire", "freefire", " ff", "ff ")),
        ("PG", "🪂 PUBG", ("pubg",)),
        ("RB", "🧱 Roblox", ("roblox",)),
        ("GS", "🌟 Genshin Impact", ("genshin",)),
        ("VL", "🎯 Valorant", ("valorant", "riot")),
        ("LL", "🏆 LMHT / Tốc Chiến", ("lmht", "lol", "tốc chiến", "toc chien")),
        ("FC", "⚽ FIFA / FC Online", ("fifa", "fc online", "fo4")),
        ("MC", "⛏ Minecraft", ("minecraft",)),
        ("ST", "🎮 Steam / Epic", ("steam", "epic")),
        ("GO", "🎲 Game Khác", ()),
    ],
    "MXH": [
        ("FB", "📘 Facebook", ("facebook", "fb", "via", "bm")),
        ("TT", "🎵 TikTok", ("tiktok", "tik tok")),
        ("IG", "📸 Instagram", ("instagram", "insta", " ig", "ig ")),
        ("TH", "🧵 Threads", ("threads", "thread")),
        ("X", "🐦 X / Twitter", ("twitter", "x.com")),
        ("TG", "✈️ Telegram", ("telegram", "tele", "tdata")),
        ("ML", "📧 Gmail / Mail", ("gmail", "hotmail", "outlook", "yahoo", "mail")),
        ("YT", "▶️ YouTube", ("youtube", "yt")),
        ("VC", "🎟 Voucher", ("voucher", "bumx", "mã giảm")),
        ("OT", "📦 MXH Khác", ()),
    ],
}


def classify_product(product_name: str) -> str:
    """Tự động phân loại cấp 1: GAME hoặc MXH dựa trên tên sản phẩm."""
    norm = f" {norm_product_key(product_name)} "
    for kw in GAME_KEYWORDS:
        if kw in norm:
            return "GAME"
    for p_code, _label, kws in PLATFORM_RULES["GAME"]:
        for kw in kws:
            if kw in norm:
                return "GAME"
    return "MXH"


def detect_platform(product_name: str) -> tuple:
    """
    Tự động phân loại cấp 2: trả về (cat, plat_code, plat_label).
    Ví dụ: ('MXH', 'FB', '📘 Facebook') hoặc ('GAME', 'LQ', '⚔️ Liên Quân').
    """
    cat = classify_product(product_name)
    norm = f" {norm_product_key(product_name)} "
    rules = PLATFORM_RULES[cat]
    for p_code, p_label, kws in rules:
        if not kws:
            continue
        for kw in kws:
            if kw in norm:
                return cat, p_code, p_label
    # Fallback về mục "Khác" cuối danh sách
    last_code, last_label, _ = rules[-1]
    return cat, last_code, last_label


def extract_fb_uid(raw_line: str) -> Optional[str]:
    """Lấy UID Facebook từ chuỗi UID rời hoặc dòng UID|PASS|2FA (bỏ qua nhãn TÀI KHOẢN:)."""
    s = (raw_line or "").strip()
    if "|" in s:
        first = re.sub(r"^(?:TÀI\s*KHOẢN|TAI\s*KHOAN|UID|USER(?:NAME)?|TK)\s*:\s*", "", s.split("|", 1)[0].strip(), flags=re.IGNORECASE).strip()
        if first.isdigit() and 8 <= len(first) <= 20:
            return first
    m = re.search(r"\b(\d{8,20})\b", s)
    return m.group(1) if m else None


def clean_account_info(raw_info: str) -> str:
    """Tự động xoá nhãn thừa như 'TÀI KHOẢN:', 'MẬT KHẨU:', '2FA:' để lưu gọn & đồng bộ."""
    s = (raw_info or "").strip()
    if not s or "|" not in s:
        return s
    parts = []
    for part in s.split("|"):
        cleaned = re.sub(
            r"^(?:TÀI\s*KHOẢN|TAI\s*KHOAN|MẬT\s*KHẨU|MAT\s*KHAU|PASS(?:WORD)?|2FA|MK|TK|UID)\s*:\s*",
            "",
            part.strip(),
            flags=re.IGNORECASE,
        ).strip()
        parts.append(cleaned)
    return "|".join(parts)


def canonical_account_key(account_info: str) -> str:
    """
    Khoá định danh duy nhất của 1 tài khoản (chống trùng xuyên mọi định dạng & tên SP).
    - Nếu có UID số (8–20 chữ số) -> 'UID:<uid>'
    - Nếu không -> chuẩn hoá khoảng trắng & chữ thường của toàn bộ chuỗi.
    """
    cleaned = clean_account_info(account_info)
    uid = extract_fb_uid(cleaned)
    if uid:
        return f"UID:{uid}"
    return "RAW:" + re.sub(r"\s+", " ", cleaned).strip().lower()


async def check_fb_uid_live(session: aiohttp.ClientSession, uid: str) -> str:
    """
    Kiểm tra nhanh trạng thái LIVE / DIE / UNKNOWN của UID Facebook qua endpoint ảnh công khai.
    Trả về: 'LIVE', 'DIE', hoặc 'UNKNOWN' (nếu mạng lỗi / bị giới hạn tốc độ).
    """
    url = f"https://graph.facebook.com/{uid}/picture?type=normal&redirect=false"
    try:
        async with session.get(url) as resp:
            if resp.status == 404:
                return "DIE"
            if resp.status == 200:
                body = await resp.json(content_type=None)
                data = body.get("data", {}) if isinstance(body, dict) else {}
                pic_url = str(data.get("url", "") or "").lower()
                is_silhouette = bool(data.get("is_silhouette", False))
                if not pic_url:
                    return "DIE"
                if "static.xx.fbcdn.net" in pic_url and "rsrc.php" in pic_url and is_silhouette:
                    return "DIE"
                return "LIVE"
            if resp.status in (400,):
                body_txt = (await resp.text()).lower()
                if "error" in body_txt:
                    return "DIE"
            return "UNKNOWN"
    except Exception:
        return "UNKNOWN"


_ALERTED_DIE_IDS = set()


async def scan_stock_die_accounts(bot, notify_if_clean_admin_id: Optional[int] = None) -> tuple:
    """Quét toàn bộ acc FB đang AVAILABLE trong kho, trả về (checked, die_list)."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, product_name, account_info FROM accounts WHERE status = 'AVAILABLE'"
        ).fetchall()

    targets = []
    for r in rows:
        if classify_product(r["product_name"]) != "MXH":
            continue
        p_norm = norm_product_key(r["product_name"])
        if "tiktok" in p_norm or "gmail" in p_norm or "hotmail" in p_norm or "voucher" in p_norm:
            continue
        uid = extract_fb_uid(r["account_info"])
        if uid and (uid.startswith("1000") or uid.startswith("615") or len(uid) >= 12):
            targets.append((r["id"], r["product_name"], uid))

    if not targets:
        if notify_if_clean_admin_id:
            await bot.send_message(
                chat_id=notify_if_clean_admin_id,
                text="ℹ️ Không có tài khoản Facebook nào có UID hợp lệ trong kho để kiểm tra.",
            )
        return 0, []

    timeout = aiohttp.ClientTimeout(total=10)
    headers = {"User-Agent": "Mozilla/5.0"}
    die_list = []
    new_die_list = []

    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        for acc_id, prod_name, uid in targets:
            status = await check_fb_uid_live(session, uid)
            if status == "DIE":
                die_list.append((acc_id, prod_name, uid))
                if acc_id not in _ALERTED_DIE_IDS:
                    new_die_list.append((acc_id, prod_name, uid))
                    _ALERTED_DIE_IDS.add(acc_id)
            elif status == "LIVE":
                _ALERTED_DIE_IDS.discard(acc_id)
            await asyncio.sleep(0.4)

    to_report = die_list if notify_if_clean_admin_id else new_die_list
    if to_report:
        lines = [
            f"🚨 <b>PHÁT HIỆN {len(to_report)} ACC FB DIE TRONG KHO!</b>\n",
            "<blockquote>",
        ]
        for acc_id, prod_name, uid in to_report[:25]:
            lines.append(
                f"• ID <code>{acc_id}</code> | UID <code>{uid}</code>\n"
                f"  └ {html.escape(prod_name[:35])}"
            )
        if len(to_report) > 25:
            lines.append(f"<i>...và {len(to_report) - 25} acc khác.</i>")
        lines.append("</blockquote>\n")
        lines.append("<i>Dùng <code>/xoaacc [ID]</code> để xoá từng con khỏi kho.</i>")
        alert_text = "\n".join(lines)
        recipients = [notify_if_clean_admin_id] if notify_if_clean_admin_id else ADMIN_IDS
        for admin_id in recipients:
            try:
                await bot.send_message(chat_id=admin_id, text=alert_text, parse_mode="HTML")
            except Exception:
                pass
    elif notify_if_clean_admin_id:
        await bot.send_message(
            chat_id=notify_if_clean_admin_id,
            text=f"✅ Đã kiểm tra <b>{len(targets)}</b> acc FB trong kho — <b>không phát hiện acc DIE nào!</b>",
            parse_mode="HTML",
        )
    return len(targets), die_list


_VN_TZ = timezone(timedelta(hours=7))


def _fmt_mail_time_vn(raw_dt: str) -> str:
    """Chuyển thời gian mail (ISO UTC từ Graph hoặc RFC 2822 từ IMAP) sang giờ Việt Nam (UTC+7)."""
    s = (raw_dt or "").strip()
    if not s:
        return ""
    try:
        # ISO 8601 từ Microsoft Graph: 2026-12-30T14:31:29Z
        iso = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(_VN_TZ).strftime("%H:%M:%S • %d/%m/%Y")
    except Exception:
        pass
    try:
        # RFC 2822 từ IMAP Date header
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(_VN_TZ).strftime("%H:%M:%S • %d/%m/%Y")
    except Exception:
        return s[:25]


def _decode_mime_str(val: str) -> str:
    if not val:
        return ""
    parts = []
    for chunk, enc in decode_header(val):
        if isinstance(chunk, bytes):
            try:
                parts.append(chunk.decode(enc or "utf-8", errors="replace"))
            except Exception:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def parse_mail_credentials(raw: str) -> Optional[tuple]:
    """
    Tách (email, password, refresh_token, client_id) từ chuỗi người dùng gửi.
    Hỗ trợ:
    - email|pass|refresh_token|client_id
    - email|pass|refresh_token|client_id | PASS TIKTOK: ...
    - Tên SP | email|pass|refresh_token|client_id
    """
    s = (raw or "").strip()
    if not s or "|" not in s:
        return None
    parts = [p.strip() for p in s.split("|") if p.strip()]
    email_idx = -1
    for i, p in enumerate(parts):
        if "@" in p and "." in p and " " not in p:
            email_idx = i
            break
    if email_idx == -1 or len(parts) < email_idx + 4:
        return None
    addr = parts[email_idx]
    pw = parts[email_idx + 1]
    rt = parts[email_idx + 2]
    cid = parts[email_idx + 3]
    if not addr or not rt or not cid:
        return None
    return (addr, pw, rt, cid)


def extract_mail_otp(text: str) -> str:
    """Trích xuất mã xác minh / OTP (4–8 chữ số) từ tiêu đề và nội dung mail."""
    if not text:
        return ""
    clean = re.sub(r"<[^>]+>", " ", text)
    clean = html.unescape(clean)
    # Ưu tiên mã nằm gần từ khoá xác minh
    m = re.search(
        r"(?:code|mã|otp|pin|verification|security|login|xác\s*minh|xác\s*nhận)[^\d]{0,30}(\b\d{4,8}\b)",
        clean,
        flags=re.IGNORECASE,
    )
    if m:
        return m.group(1)
    # Fallback: mã 6-8 số đứng riêng (tránh năm 2024-2029)
    for cand in re.findall(r"\b(\d{6,8})\b", clean):
        if not cand.startswith("202"):
            return cand
    return ""


def _read_imap_xoauth2(email_addr: str, access_token: str, limit: int = 5) -> list:
    auth_bytes = f"user={email_addr}\x01auth=Bearer {access_token}\x01\x01".encode("utf-8")
    imap = imaplib.IMAP4_SSL("outlook.office365.com", 993)
    try:
        imap.authenticate("XOAUTH2", lambda _x: auth_bytes)
        imap.select("INBOX", readonly=True)
        status, data = imap.search(None, "ALL")
        if status != "OK" or not data or not data[0]:
            return []
        ids = data[0].split()[-limit:][::-1]
        msgs = []
        for mid in ids:
            st, msg_data = imap.fetch(mid, "(RFC822)")
            if st != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            em = email_lib.message_from_bytes(msg_data[0][1])
            sender = _decode_mime_str(em.get("From", ""))
            subj = _decode_mime_str(em.get("Subject", ""))
            date_str = _decode_mime_str(em.get("Date", ""))
            body = ""
            if em.is_multipart():
                for part in em.walk():
                    ctype = part.get_content_type()
                    if ctype == "text/plain":
                        payload = part.get_payload(decode=True)
                        if payload:
                            body = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
                            break
                if not body:
                    for part in em.walk():
                        if part.get_content_type() == "text/html":
                            payload = part.get_payload(decode=True)
                            if payload:
                                raw_h = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
                                body = re.sub(r"<[^>]+>", " ", html.unescape(raw_h))
                                break
            else:
                payload = em.get_payload(decode=True)
                if payload:
                    raw_b = payload.decode(em.get_content_charset() or "utf-8", errors="replace")
                    body = re.sub(r"<[^>]+>", " ", html.unescape(raw_b))
            body_clean = re.sub(r"\s+", " ", body).strip()
            code = extract_mail_otp(f"{subj} {body_clean}")
            msgs.append({
                "sender": sender[:80],
                "subject": subj[:120],
                "time": _fmt_mail_time_vn(date_str),
                "snippet": body_clean[:180],
                "code": code,
            })
        return msgs
    finally:
        try:
            imap.logout()
        except Exception:
            pass


async def fetch_hotmail_messages_oauth2(
    email_addr: str, refresh_token: str, client_id: str, limit: int = 5
) -> tuple:
    """
    Đọc hộp thư Hotmail/Outlook bằng OAuth2 refresh_token + client_id.
    1) Ưu tiên Microsoft Graph API (HTTPS, nhanh, không bị chặn port).
    2) Tự động fallback sang IMAP XOAUTH2 nếu token chỉ có quyền IMAP.
    Trả về: (list_messages, error_str)
    """
    token_url = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
    timeout = aiohttp.ClientTimeout(total=15)
    last_err = ""

    async with aiohttp.ClientSession(timeout=timeout) as session:
        # Bước 1: Thử Microsoft Graph API
        try:
            payload = {
                "client_id": client_id,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
                "scope": "https://graph.microsoft.com/Mail.Read offline_access",
            }
            async with session.post(token_url, data=payload) as resp:
                tdata = await resp.json(content_type=None)
                if resp.status == 200 and tdata.get("access_token"):
                    access_token = tdata["access_token"]
                    g_url = (
                        f"https://graph.microsoft.com/v1.0/me/messages"
                        f"?$top={limit}&$orderby=receivedDateTime%20desc"
                        f"&$select=subject,from,receivedDateTime,bodyPreview"
                    )
                    headers = {"Authorization": f"Bearer {access_token}"}
                    async with session.get(g_url, headers=headers) as mresp:
                        if mresp.status == 200:
                            mdata = await mresp.json(content_type=None)
                            out = []
                            for it in mdata.get("value", []):
                                sender = ((it.get("from") or {}).get("emailAddress") or {}).get("address", "")
                                subj = (it.get("subject") or "").strip()
                                preview = re.sub(r"\s+", " ", (it.get("bodyPreview") or "").strip())
                                rdt = _fmt_mail_time_vn(it.get("receivedDateTime") or "")
                                code = extract_mail_otp(f"{subj} {preview}")
                                out.append({
                                    "sender": sender[:80],
                                    "subject": subj[:120],
                                    "time": rdt,
                                    "snippet": preview[:180],
                                    "code": code,
                                })
                            return out, ""
                        else:
                            last_err = f"Graph API HTTP {mresp.status}"
                else:
                    last_err = str(tdata.get("error_description") or tdata.get("error") or f"Token HTTP {resp.status}")[:140]
        except Exception as e:
            last_err = str(e)[:140]

        # Bước 2: Fallback sang IMAP XOAUTH2
        try:
            payload_imap = {
                "client_id": client_id,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
                "scope": "https://outlook.office.com/IMAP.AccessAsUser.All offline_access",
            }
            async with session.post(token_url, data=payload_imap) as resp:
                tdata = await resp.json(content_type=None)
                if resp.status == 200 and tdata.get("access_token"):
                    msgs = await asyncio.to_thread(_read_imap_xoauth2, email_addr, tdata["access_token"], limit)
                    return msgs, ""
                else:
                    imap_err = str(tdata.get("error_description") or tdata.get("error") or f"IMAP Token HTTP {resp.status}")[:140]
                    last_err = last_err or imap_err
        except Exception as e:
            last_err = f"{last_err} | IMAP: {str(e)[:100]}" if last_err else str(e)[:140]

    return [], last_err or "Không thể đọc hộp thư (token hết hạn hoặc sai định dạng)."


def format_mail_results_html(email_addr: str, messages: list, limit: int = 1) -> str:
    header = f"📩 <b>HỘP THƯ:</b> <code>{html.escape(email_addr)}</code>\n"
    if not messages:
        return (
            f"{header}\n"
            f"<i>📭 Hộp thư trống hoặc chưa có thư mới.</i>\n"
            f"<i>Bấm <b>🔄 Tải lại</b> để kiểm tra lại.</i>"
        )
    shown = messages[:max(1, limit)]
    blocks = [header]
    if limit == 1:
        m = shown[0]
        code_line = f"🔑 <b>MÃ OTP MỚI NHẤT:</b> <code>{html.escape(m['code'])}</code>\n\n" if m["code"] else ""
        snippet_short = (m["snippet"][:180] + "…") if len(m["snippet"]) > 180 else m["snippet"]
        blocks.append(
            f"{code_line}"
            f"<blockquote>"
            f"<b>📌 {html.escape(m['subject'] or '(Không có tiêu đề)')}</b>\n"
            f"👤 <code>{html.escape(m['sender'])}</code>\n"
            f"🕒 {html.escape(m['time'])} (giờ VN)\n"
            f"<i>{html.escape(snippet_short)}</i>"
            f"</blockquote>"
        )
    else:
        for idx, m in enumerate(shown, start=1):
            code_line = f"🔑 <b>MÃ OTP:</b> <code>{html.escape(m['code'])}</code>\n" if m["code"] else ""
            snippet_short = (m["snippet"][:110] + "…") if len(m["snippet"]) > 110 else m["snippet"]
            tag = "MỚI NHẤT" if idx == 1 else f"#{idx}"
            blocks.append(
                f"<blockquote>"
                f"<b>{tag} • {html.escape(m['subject'] or '(Không có tiêu đề)')}</b>\n"
                f"{code_line}"
                f"👤 <code>{html.escape(m['sender'])}</code>\n"
                f"🕒 {html.escape(m['time'])} (giờ VN)\n"
                f"<i>{html.escape(snippet_short)}</i>"
                f"</blockquote>"
            )
    return "\n".join(blocks)


def _mail_result_kb(limit: int = 1) -> InlineKeyboardMarkup:
    toggle_btn = (
        InlineKeyboardButton("📜 Xem 5 thư gần nhất", callback_data="mail_refresh|5")
        if limit == 1
        else InlineKeyboardButton("📌 Chỉ xem thư mới nhất", callback_data="mail_refresh|1")
    )
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔄 Tải lại", callback_data=f"mail_refresh|{limit}"),
            toggle_btn,
        ],
        [
            InlineKeyboardButton("📩 Đọc mail khác", callback_data="read_mail"),
            InlineKeyboardButton("🔙 Trang chủ", callback_data="home"),
        ],
    ])


def extract_uid_from_url_or_text(raw: str) -> str:
    """Tách nhanh UID số trực tiếp từ URL Facebook (profile.php?id=..., /people/.../id, v.v.)."""
    s = (raw or "").strip()
    if not s:
        return ""
    # Dạng số thuần
    if re.fullmatch(r"\d{8,20}", s):
        return s
    # Dạng profile.php?id=...
    m = re.search(r"[?&]id=(\d{8,20})", s)
    if m:
        return m.group(1)
    # Dạng /people/Ten/1000... hoặc facebook.com/1000...
    m = re.search(r"/(?:people/[^/]+/)?(\d{10,20})(?:[/?#]|$)", s)
    if m:
        return m.group(1)
    return ""


async def resolve_fb_uid(raw_input: str) -> tuple:
    """
    Lấy UID Facebook từ link profile/page hoặc username.
    Trả về: (uid_or_empty, method_note)
    """
    s = (raw_input or "").strip()
    if not s:
        return "", "Chuỗi trống"

    direct = extract_uid_from_url_or_text(s)
    if direct:
        return direct, "Tách trực tiếp từ link"

    url = s
    if not url.lower().startswith(("http://", "https://")):
        if "facebook.com" in url.lower() or "fb.com" in url.lower():
            url = "https://" + url.lstrip("/")
        else:
            clean_user = url.lstrip("@").strip("/")
            url = f"https://www.facebook.com/{clean_user}"

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    patterns = (
        r"fb://(?:profile|page)/(\d{8,20})",
        r'"userID"\s*:\s*"(\d{8,20})"',
        r'"entity_id"\s*:\s*"(\d{8,20})"',
        r'"pageID"\s*:\s*"(\d{8,20})"',
        r'"profile_id"\s*:\s*(\d{8,20})',
        r'"delegate_page"\s*:\s*\{[^}]*"id"\s*:\s*"(\d{8,20})"',
    )
    timeout = aiohttp.ClientTimeout(total=12)
    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            async with session.get(url, allow_redirects=True) as resp:
                final_url = str(resp.url)
                u_redir = extract_uid_from_url_or_text(final_url)
                if u_redir:
                    return u_redir, "Từ link chuyển hướng"
                html_txt = await resp.text(errors="replace")
                for pat in patterns:
                    m = re.search(pat, html_txt)
                    if m:
                        return m.group(1), "Tra cứu từ trang FB"
    except Exception as e:
        logger.warning(f"Lỗi resolve_fb_uid({url}): {e}")
        return "", f"Lỗi kết nối ({str(e)[:80]})"

    return "", "Không tìm thấy (link riêng tư / bị FB chặn tra cứu từ server)"


async def fetch_random_avatar_bytes(mode: str = "face") -> tuple:
    """
    Tải ảnh avatar ngẫu nhiên (chỉ chấp nhận bytes ảnh PNG/JPEG thật, bỏ qua HTML/Cloudflare).
    - mode='face': thispersondoesnotexist.com -> randomuser.me -> DiceBear personas.
    - mode='cartoon': DiceBear avataaars -> DiceBear bottts.
    Trả về: (bytes_or_None, label, ext)
    """
    seed = f"{int(time.time() * 1000)}_{os.urandom(3).hex()}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Cache-Control": "no-cache",
    }
    timeout = aiohttp.ClientTimeout(total=12)

    async def _get_valid_img(session: aiohttp.ClientSession, url: str):
        async with session.get(url) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if resp.status != 200 or ("text/html" in ctype):
                return None, None
            data = await resp.read()
            ext = _detect_img_ext(data)
            if ext in ("jpg", "jpeg", "png") and len(data) > 1000:
                return data, ext
        return None, None

    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        if mode == "cartoon":
            for url, label in (
                (f"https://api.dicebear.com/9.x/avataaars/png?seed={seed}&size=512", "Avatar hoạt hình"),
                (f"https://api.dicebear.com/9.x/bottts/png?seed={seed}&size=512", "Avatar robot ngẫu nhiên"),
            ):
                try:
                    data, ext = await _get_valid_img(session, url)
                    if data:
                        return data, label, ext
                except Exception as e:
                    logger.warning(f"Lỗi tải random avatar [{label}]: {e}")
        else:
            # 1) Thử thispersondoesnotexist (chỉ nhận nếu là JPEG/PNG thật)
            try:
                data, ext = await _get_valid_img(session, f"https://thispersondoesnotexist.com/?t={seed}")
                if data:
                    return data, "Ảnh người AI (ngẫu nhiên)", ext
            except Exception as e:
                logger.warning(f"Lỗi tải thispersondoesnotexist: {e}")

            # 2) Fallback ổn định trên Railway: randomuser.me
            try:
                async with session.get("https://randomuser.me/api/?inc=picture&noinfo") as resp:
                    if resp.status == 200:
                        j = await resp.json(content_type=None)
                        pic_url = (j.get("results") or [{}])[0].get("picture", {}).get("large", "")
                        if pic_url:
                            data, ext = await _get_valid_img(session, pic_url)
                            if data:
                                return data, "Ảnh đại diện ngẫu nhiên", ext
            except Exception as e:
                logger.warning(f"Lỗi tải randomuser.me: {e}")

            # 3) Fallback cuối: DiceBear personas (PNG)
            try:
                data, ext = await _get_valid_img(
                    session, f"https://api.dicebear.com/9.x/personas/png?seed={seed}&size=512"
                )
                if data:
                    return data, "Avatar chân dung (dự phòng)", ext
            except Exception as e:
                logger.warning(f"Lỗi tải DiceBear personas: {e}")
    return None, "", ""


def _mask_display_name(name: str, user_id: int) -> str:
    s = (name or "").strip()
    if not s:
        return f"Khách #{str(user_id)[-4:]}"
    if len(s) <= 2:
        return s[0] + "*"
    return s[:2] + "***" + (s[-1] if len(s) > 4 else "")


def save_feedback_entry(user_id: int, user_name: str, rating: int, comment: str) -> int:
    rating = max(1, min(5, int(rating)))
    clean_comment = (comment or "").strip()[:300]
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO feedbacks (user_id, user_name, rating, comment) VALUES (?, ?, ?, ?)",
            (user_id, (user_name or "").strip()[:60], rating, clean_comment),
        )
        return cur.lastrowid


def build_feedback_view(limit: int = 6) -> tuple:
    with get_db() as conn:
        stats = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(AVG(rating), 0) AS avg_r FROM feedbacks"
        ).fetchone()
        rows = conn.execute(
            "SELECT id, user_id, user_name, rating, comment, created_at FROM feedbacks ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()

    cnt = int(stats["cnt"]) if stats else 0
    avg_r = float(stats["avg_r"]) if stats and cnt > 0 else 0.0

    if cnt == 0:
        text = (
            "⭐ <b>ĐÁNH GIÁ &amp; FEEDBACK KHÁCH HÀNG</b>\n\n"
            "<i>Chưa có đánh giá nào. Hãy là người đầu tiên chia sẻ trải nghiệm nhé!</i>"
        )
    else:
        lines = [
            f"⭐ <b>ĐÁNH GIÁ &amp; FEEDBACK KHÁCH HÀNG</b>",
            f"📊 Điểm trung bình: <b>{avg_r:.1f}/5.0</b> ({cnt} lượt đánh giá)\n",
        ]
        for r in rows:
            stars = "⭐" * max(1, min(5, int(r["rating"])))
            who = html.escape(_mask_display_name(r["user_name"], r["user_id"]))
            cmt = (r["comment"] or "").strip()
            cmt_line = f"\n<i>{html.escape(cmt)}</i>" if cmt else ""
            raw_ts = str(r["created_at"] or "")
            ts_vn = _fmt_mail_time_vn(raw_ts.replace(" ", "T") + "Z") if raw_ts else ""
            lines.append(
                f"<blockquote>"
                f"{stars} — <b>{who}</b> <i>(#{r['id']})</i>{cmt_line}\n"
                f"🕒 {html.escape(ts_vn)}"
                f"</blockquote>"
            )
        text = "\n".join(lines)

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ Gửi đánh giá / Feedback", callback_data="fb_new")],
        [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
    ])
    return text, kb


def extract_sold_identifier(account_info: str) -> str:
    """Chỉ lấy UID hoặc tên tài khoản (trường đầu tiên trước dấu |), không kèm mật khẩu/2FA."""
    cleaned = clean_account_info(account_info or "")
    first = cleaned.split("|", 1)[0].strip() if "|" in cleaned else cleaned.strip()
    uid = extract_fb_uid(first)
    return uid if uid else first


def get_today_sold_identifiers_vn() -> tuple:
    """Lấy danh sách UID/tài khoản đã bán trong ngày hiện tại theo giờ Việt Nam (UTC+7)."""
    now_vn = datetime.now(_VN_TZ)
    start_vn = now_vn.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc_str = start_vn.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        rows = conn.execute(
            "SELECT account_info FROM orders WHERE created_at >= ? ORDER BY id ASC",
            (start_utc_str,),
        ).fetchall()
    items = [extract_sold_identifier(r["account_info"]) for r in rows]
    items = [x for x in items if x]
    return now_vn.strftime("%d/%m/%Y"), items


async def send_daily_sold_uids(bot, recipients: list):
    """Gửi danh sách chỉ gồm UID / tài khoản đã bán trong ngày cho Admin."""
    date_str, items = get_today_sold_identifiers_vn()
    if not items:
        return 0
    body = "\n".join(items)
    if len(body) <= 3500:
        msg_txt = f"<b>{date_str} ({len(items)})</b>\n<code>{html.escape(body)}</code>"
        for aid in recipients:
            try:
                await bot.send_message(chat_id=aid, text=msg_txt, parse_mode="HTML")
            except Exception as e:
                logger.warning(f"Lỗi gửi báo cáo 21:30 cho admin {aid}: {e}")
    else:
        for aid in recipients:
            try:
                fobj = io.BytesIO(body.encode("utf-8"))
                fobj.name = f"daban_{date_str.replace('/', '-')}.txt"
                await bot.send_document(
                    chat_id=aid,
                    document=fobj,
                    caption=f"<b>{date_str} ({len(items)})</b>",
                    parse_mode="HTML",
                )
            except Exception as e:
                logger.warning(f"Lỗi gửi file báo cáo 21:30 cho admin {aid}: {e}")
    return len(items)


async def daily_sold_report_loop(bot):
    """Vòng lặp nền: gửi danh sách UID/tài khoản đã bán đúng 21:30 giờ Việt Nam mỗi ngày."""
    while True:
        try:
            now_vn = datetime.now(_VN_TZ)
            target = now_vn.replace(
                hour=DAILY_SOLD_REPORT_HOUR,
                minute=DAILY_SOLD_REPORT_MINUTE,
                second=0,
                microsecond=0,
            )
            if target <= now_vn:
                target += timedelta(days=1)
            wait_sec = max(5, (target - now_vn).total_seconds())
            logger.info(f"Lên lịch gửi UID đã bán lúc {target.strftime('%H:%M %d/%m/%Y')} (VN), chờ {int(wait_sec)}s.")
            await asyncio.sleep(wait_sec)
            sent_n = await send_daily_sold_uids(bot, ADMIN_IDS)
            logger.info(f"Báo cáo 21:30 hoàn tất: {sent_n} UID/tài khoản.")
            await asyncio.sleep(65)  # Tránh gửi lặp trong cùng 1 phút
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning(f"Lỗi vòng lặp daily_sold_report_loop: {e}")
            await asyncio.sleep(60)


async def ask_gemini_support(user_question: str) -> str:
    """Trợ lý AI hỗ trợ khách hàng (dùng Gemini REST API qua aiohttp, tự kèm kho & chính sách shop)."""
    try:
        stock_items = get_grouped_stock()
        stock_summary = (
            "\n".join(
                f"- {item['name']}: {fmt_vnd(item['price'])}, còn {item['qty']}"
                for item in stock_items[:15]
            )
            if stock_items
            else "Hiện đang tạm hết hàng."
        )
    except Exception as e:
        logger.warning(f"Lỗi lấy kho cho AI: {e}")
        stock_summary = "Không tải được danh sách kho hiện tại."
    openai_key = os.getenv("OPENAI_API_KEY", "").strip() or OPENAI_API_KEY
    openai_model = os.getenv("OPENAI_MODEL", "").strip() or OPENAI_MODEL
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip() or GEMINI_API_KEY
    if not openai_key and not gemini_key:
        q_low = (user_question or "").lower()
        if any(k in q_low for k in ("nạp", "nap", "qr", "sepay", "bank", "chuyển khoản")):
            return (
                "💵 <b>Hướng dẫn nạp tiền:</b>\n"
                "Bấm <b>Nạp tiền</b> → quét QR TPBank (hoặc copy STK <code>83862042009</code>) "
                "và ghi đúng nội dung <code>NAP[ID]</code>. Tiền tự cộng sau 5–30 giây."
            )
        if any(k in q_low for k in ("bảo hành", "bao hanh", "lỗi", "loi", "die")):
            return (
                "🛡 <b>Bảo hành 10 giờ:</b>\n"
                "Vào <b>Lịch sử</b> → bấm <b>Báo lỗi #ID</b> để gửi yêu cầu, hoặc liên hệ "
                f"Admin <b>{SUPPORT_ADMIN}</b> (Zalo: <code>{SUPPORT_ZALO}</code>)."
            )
        if any(k in q_low for k in ("2fa", "mail", "otp", "uid", "avatar")):
            return (
                "🛠 Bạn mở mục <b>Tool tiện ích</b> ở trang chủ để dùng miễn phí: "
                "Lấy mã 2FA, Check Live FB, Đọc Mail OAuth2, Random Avatar và Get UID FB nhé!"
            )
        return (
            f"🤖 <i>Chế độ AI chưa được bật khoá <code>OPENAI_API_KEY</code> trên Railway.</i>\n\n"
            f"Nếu cần hỗ trợ trực tiếp, bạn nhắn Admin <b>{SUPPORT_ADMIN}</b> (Zalo: <code>{SUPPORT_ZALO}</code>) nhé!"
        )

    sys_prompt = (
        "Bạn là trợ lý hỗ trợ khách hàng thân thiện, ngắn gọn (tối đa 4-6 dòng) của shop Telegram bán tài khoản tự động. "
        "Chỉ trả lời tiếng Việt, lịch sự, rõ ràng, không bịa thông tin.\n"
        f"Thông tin shop:\n"
        f"- Nạp tiền tự động 24/7 qua TPBank / SePay (nội dung bắt buộc NAP+ID user, cộng sau 5-30 giây).\n"
        f"- Bảo hành: {WARRANTY_HOURS} giờ kể từ lúc mua nếu sai pass/lỗi ngay khi nhận.\n"
        f"- Dịch vụ thuê: Reg FB thuê (gửi API autosms.site + số lượng >= 5), Clone kẹp Page (2-10 page, từ 4.5k-12k/acc, bao up avatar+bìa, >= 5 acc), Thuê Tool Reg FB (250k/tháng).\n"
        f"- Tool tiện ích miễn phí trong bot: Lấy mã 2FA, Check Live FB, Đọc Mail Hotmail OAuth2 (giờ VN), Random Avatar, Get UID FB.\n"
        f"- Liên hệ Admin: {SUPPORT_ADMIN} | Zalo: {SUPPORT_ZALO}.\n"
        f"- Kho hàng hiện tại:\n{stock_summary}"
    )
    timeout = aiohttp.ClientTimeout(total=10)
    if openai_key:
        o_url = "https://api.openai.com/v1/chat/completions"
        o_headers = {
            "Authorization": f"Bearer {openai_key}",
            "Content-Type": "application/json",
        }
        o_payload = {
            "model": openai_model,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_question[:800]},
            ],
            "temperature": 0.4,
            "max_tokens": 350,
        }
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(o_url, headers=o_headers, json=o_payload) as resp:
                    if resp.status == 200:
                        data = await resp.json(content_type=None)
                        choices = data.get("choices") or []
                        if choices:
                            ans = ((choices[0].get("message") or {}).get("content") or "").strip()
                            if ans:
                                return html.escape(ans)
                    else:
                        err_txt = (await resp.text())[:200]
                        logger.warning(f"OpenAI API HTTP {resp.status}: {err_txt}")
        except Exception as e:
            logger.warning(f"Lỗi gọi OpenAI ChatGPT: {e}")
    if gemini_key:
        custom_g_model = os.getenv("GEMINI_MODEL", "").strip()
        g_models = [custom_g_model] if custom_g_model else ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
        g_headers = {
            "x-goog-api-key": gemini_key,
            "Content-Type": "application/json",
        }
        g_payload = {
            "system_instruction": {"parts": [{"text": sys_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_question[:800]}]}],
            "generationConfig": {
                "maxOutputTokens": 450,
            },
        }
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                for g_model in g_models:
                    g_url = f"https://generativelanguage.googleapis.com/v1beta/models/{g_model}:generateContent"
                    async with session.post(g_url, headers=g_headers, json=g_payload) as resp:
                        if resp.status == 200:
                            data = await resp.json(content_type=None)
                            cands = data.get("candidates") or []
                            if cands:
                                parts = (cands[0].get("content") or {}).get("parts") or []
                                ans = "".join(p.get("text", "") for p in parts).strip()
                                if ans:
                                    return html.escape(ans)
                        else:
                            g_err = (await resp.text())[:200]
                            logger.warning(f"Gemini API ({g_model}) HTTP {resp.status}: {g_err}")
                            if resp.status not in (404, 400):
                                break
        except Exception as e:
            logger.warning(f"Lỗi gọi Gemini AI hỗ trợ: {e}")
    return f"⚠️ AI đang bận, bạn vui lòng thử lại hoặc nhắn Admin <b>{SUPPORT_ADMIN}</b> nhé!"


async def auto_check_live_loop(bot):
    """Vòng lặp nền: tự động kiểm tra live/die kho FB mỗi 30 phút và báo Admin nếu có acc DIE."""
    await asyncio.sleep(60)  # Chờ bot khởi động ổn định 1 phút rồi mới chạy lần đầu
    while True:
        try:
            checked, die_list = await scan_stock_die_accounts(bot)
            logger.info(f"Auto check live hoàn tất: đã check {checked} acc FB, phát hiện {len(die_list)} DIE.")
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning(f"Lỗi vòng lặp auto_check_live_loop: {e}")
        await asyncio.sleep(AUTO_CHECK_INTERVAL_SEC)


def build_stats_report() -> str:
    """Báo cáo doanh thu hôm nay / 7 ngày / 30 ngày / tổng, top sản phẩm & top khách."""
    with get_db() as conn:
        today = conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(price), 0) AS s FROM orders WHERE date(created_at) = date('now')"
        ).fetchone()
        d7 = conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(price), 0) AS s FROM orders WHERE created_at >= datetime('now', '-7 days')"
        ).fetchone()
        d30 = conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(price), 0) AS s FROM orders WHERE created_at >= datetime('now', '-30 days')"
        ).fetchone()
        total = conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(price), 0) AS s FROM orders"
        ).fetchone()
        dep_total = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS s FROM transactions WHERE tx_type IN ('SEPAY', 'BILL_MANUAL') AND amount > 0"
        ).fetchone()["s"]
        pending_w = conn.execute(
            "SELECT COUNT(*) AS c FROM warranty_claims WHERE status = 'PENDING'"
        ).fetchone()["c"]
        top_products = conn.execute(
            """
            SELECT product_name, COUNT(*) AS cnt, COALESCE(SUM(price), 0) AS rev
            FROM orders
            GROUP BY LOWER(TRIM(product_name))
            ORDER BY cnt DESC, rev DESC
            LIMIT 5
            """
        ).fetchall()
        top_buyers = conn.execute(
            """
            SELECT u.user_id, COALESCE(u.full_name, '') AS full_name,
                   COALESCE(SUM(t.amount), 0) AS dep
            FROM transactions t
            LEFT JOIN users u ON u.user_id = t.user_id
            WHERE t.amount > 0 AND t.tx_type IN ('SEPAY', 'BILL_MANUAL', 'ADMIN')
            GROUP BY t.user_id
            ORDER BY dep DESC
            LIMIT 5
            """
        ).fetchall()

    lines = [
        "📊 <b>THỐNG KÊ DOANH THU & BÁN HÀNG</b>\n",
        "<blockquote>",
        f"📅 <b>Hôm nay:</b> {today['c']} đơn — <b>{fmt_vnd(today['s'])}</b>",
        f"📆 <b>7 ngày:</b> {d7['c']} đơn — <b>{fmt_vnd(d7['s'])}</b>",
        f"🗓 <b>30 ngày:</b> {d30['c']} đơn — <b>{fmt_vnd(d30['s'])}</b>",
        f"🏆 <b>Tổng cộng:</b> {total['c']} đơn — <b>{fmt_vnd(total['s'])}</b>",
        f"💵 <b>Tổng nạp (SePay/Bill):</b> <b>{fmt_vnd(dep_total)}</b>",
        f"🛠 <b>Bảo hành chờ xử lý:</b> <b>{pending_w}</b>",
        "</blockquote>",
    ]
    if top_products:
        lines.append("\n🔥 <b>Top sản phẩm bán chạy:</b>")
        for idx, p in enumerate(top_products, start=1):
            lines.append(
                f"{idx}. {html.escape(p['product_name'][:32])} — <b>{p['cnt']}</b> đơn ({fmt_vnd(p['rev'])})"
            )
    if top_buyers:
        lines.append("\n👑 <b>Top khách nạp nhiều:</b>")
        for idx, b in enumerate(top_buyers, start=1):
            bname = b["full_name"] or str(b["user_id"])
            lines.append(f"{idx}. {html.escape(bname[:22])} (<code>{b['user_id']}</code>) — <b>{fmt_vnd(b['dep'])}</b>")
    return "\n".join(lines)


def get_setting(key: str, default: str = "") -> str:
    with get_db() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str):
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )


def delete_setting(key: str):
    with get_db() as conn:
        conn.execute("DELETE FROM settings WHERE key = ?", (key,))


def extract_2fa_secret(raw_input: str) -> str:
    """Trích xuất chuỗi key Base32 từ key rời hoặc nguyên dòng acc UID|PASS|2FA."""
    s = (raw_input or "").strip()
    if "|" in s:
        candidates = []
        for part in s.split("|"):
            cleaned = re.sub(r"[^A-Za-z2-7]", "", part).upper()
            if len(cleaned) >= 16 and len(cleaned) % 4 in (0, 2) or (len(cleaned) >= 16 and re.fullmatch(r"[A-Z2-7]+", cleaned)):
                if not part.strip().isdigit():
                    candidates.append(cleaned)
        if candidates:
            # Ưu tiên phần giống Base32 (thường là trường 2FA có cả chữ và số, dài 16-64 ký tự)
            return candidates[0]
    cleaned = re.sub(r"\s+", "", s).replace("-", "").upper().rstrip("=")
    return cleaned


def generate_totp(secret: str, digits: int = 6, interval: int = 30) -> tuple:
    """Tạo mã TOTP 6 số chuẩn RFC 6238 (không cần thư viện ngoài). Trả về (code, remaining_sec)."""
    clean = re.sub(r"[^A-Z2-7]", "", (secret or "").upper())
    if len(clean) < 12:
        raise ValueError("Key 2FA quá ngắn hoặc không đúng định dạng Base32.")
    padded = clean + "=" * ((-len(clean)) % 8)
    key = base64.b32decode(padded, casefold=True)
    now = int(time.time())
    counter = now // interval
    remaining = interval - (now % interval)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code_int).zfill(digits), remaining


def calc_voucher_discount(price: int, v_row) -> tuple:
    """Tính số tiền giảm và giá cuối cùng (không âm)."""
    if not v_row:
        return 0, price
    v_type = str(v_row["discount_type"]).upper()
    v_val = int(v_row["discount_value"])
    if v_type == "PERCENT":
        discount = int(price * min(max(v_val, 0), 100) / 100)
    else:
        discount = max(v_val, 0)
    discount = min(discount, price)
    return discount, max(price - discount, 0)


def parse_vnd_input(raw: str) -> int:
    """Chuyển '5k', '5.000', '5000' -> số nguyên VNĐ."""
    s = (raw or "").strip().lower().replace(",", ".")
    if s.endswith("k"):
        return max(0, int(float(s[:-1]) * 1000))
    digits = re.sub(r"[^\d]", "", s)
    return max(0, int(digits)) if digits else 0


def validate_voucher_for_user(conn, code: str, user_id: int, order_price: int = 0) -> tuple:
    """Kiểm tra mã giảm giá hợp lệ cho user và giá trị đơn hàng tối thiểu. Trả về (row, error_msg)."""
    norm = (code or "").strip().upper()
    if not norm:
        return None, "Mã giảm giá trống."
    row = conn.execute("SELECT * FROM vouchers WHERE code = ?", (norm,)).fetchone()
    if not row:
        return None, f"Mã <code>{html.escape(norm)}</code> không tồn tại."
    if not int(row["active"]):
        return None, f"Mã <code>{html.escape(norm)}</code> đã hết lượt dùng và tự động bị khoá."
    max_uses = int(row["max_uses"])
    used_count = int(row["used_count"])
    if max_uses > 0 and used_count >= max_uses:
        return None, f"Mã <code>{html.escape(norm)}</code> đã hết lượt sử dụng ({used_count}/{max_uses})."
    min_order = int(row["min_order"]) if "min_order" in row.keys() and row["min_order"] is not None else 0
    if order_price > 0 and min_order > 0 and order_price < min_order:
        return None, (
            f"Mã <code>{html.escape(norm)}</code> chỉ áp dụng cho đơn từ "
            f"<b>{fmt_vnd(min_order)}</b> trở lên (đơn hiện tại: <b>{fmt_vnd(order_price)}</b>)."
        )
    used_by_user = conn.execute(
        "SELECT 1 FROM voucher_uses WHERE code = ? AND user_id = ?", (norm, user_id)
    ).fetchone()
    if used_by_user:
        return None, f"Bạn đã sử dụng mã <code>{html.escape(norm)}</code> trước đó rồi."
    return row, ""


async def show_buy_confirm(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    rep_id: int,
    user_id: int,
    buy_qty: int = 1,
    send_new: bool = False,
):
    """Hiển thị màn hình xác nhận mua hàng (có chọn số lượng & áp/gỡ mã giảm giá)."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT product_name FROM accounts WHERE id = ?", (rep_id,)
        ).fetchone()
        if not row:
            txt = "❌ <b>Sản phẩm không tồn tại hoặc đã hết hàng!</b>"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Chọn lại", callback_data="buy_menu")]])
            if send_new:
                await update.effective_message.reply_text(txt, parse_mode="HTML", reply_markup=kb)
            else:
                await safe_edit_or_send(update, context, txt, kb)
            return
        product_name = row["product_name"]
        stock_qty = conn.execute(
            "SELECT COUNT(*) AS c FROM accounts WHERE LOWER(TRIM(product_name)) = LOWER(TRIM(?)) AND status = 'AVAILABLE'",
            (product_name,),
        ).fetchone()["c"]
        photo_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM accounts WHERE LOWER(TRIM(product_name)) = LOWER(TRIM(?)) AND status = 'AVAILABLE' AND COALESCE(photo_file_id, '') != ''",
            (product_name,),
        ).fetchone()["c"]

    safe_name = html.escape(product_name)
    if stock_qty <= 0:
        txt = f"❌ <b>{safe_name}</b> vừa hết hàng!"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Chọn lại", callback_data="buy_menu")]])
        if send_new:
            await update.effective_message.reply_text(txt, parse_mode="HTML", reply_markup=kb)
        else:
            await safe_edit_or_send(update, context, txt, kb)
        return

    buy_qty = max(1, min(int(buy_qty), int(stock_qty)))
    context.user_data["last_buy_qty"] = buy_qty
    unit_price = get_product_price(product_name)
    order_total = unit_price * buy_qty

    applied_code = context.user_data.get("applied_voucher")
    v_row = None
    if applied_code:
        with get_db() as conn:
            v_row, v_err = validate_voucher_for_user(conn, applied_code, user_id, order_price=order_total)
        if v_err:
            context.user_data.pop("applied_voucher", None)
            applied_code = None

    discount, final_price = calc_voucher_discount(order_total, v_row)
    balance = get_user_balance(user_id)

    voucher_line = ""
    if v_row:
        desc = f"-{v_row['discount_value']}%" if v_row["discount_type"] == "PERCENT" else f"-{fmt_vnd(discount)}"
        voucher_line = (
            f"🏷 Tạm tính: <s>{fmt_vnd(order_total)}</s>\n"
            f"🎟 Mã <code>{html.escape(v_row['code'])}</code>: <b>{desc}</b> (-{fmt_vnd(discount)})\n"
        )

    qty_row = [
        InlineKeyboardButton("➖", callback_data=f"buy_qty|{rep_id}|{max(1, buy_qty - 1)}"),
        InlineKeyboardButton(f"SL: {buy_qty}/{stock_qty}", callback_data=f"enter_buy_qty|{rep_id}"),
        InlineKeyboardButton("➕", callback_data=f"buy_qty|{rep_id}|{min(stock_qty, buy_qty + 1)}"),
    ]
    enter_qty_row = [
        InlineKeyboardButton("🔢 Nhập số lượng", callback_data=f"enter_buy_qty|{rep_id}")
    ]

    if balance < final_price:
        missing = final_price - balance
        txt = (
            f"❌ <b>SỐ DƯ KHÔNG ĐỦ</b>\n\n"
            f"<blockquote>"
            f"📌 Sản phẩm: <b>{safe_name}</b>\n"
            f"🔢 Số lượng: <b>{buy_qty}</b> (đơn giá {fmt_vnd(unit_price)})\n"
            f"{voucher_line}"
            f"💳 Cần thanh toán: <b>{fmt_vnd(final_price)}</b>\n"
            f"💰 Số dư hiện tại: <b>{fmt_vnd(balance)}</b>\n"
            f"📉 Còn thiếu: <b>{fmt_vnd(missing)}</b>"
            f"</blockquote>"
        )
        kb_rows = [
            qty_row,
            enter_qty_row,
        ]
        if photo_cnt > 0:
            kb_rows.append([InlineKeyboardButton(f"🖼 Xem ảnh acc ({photo_cnt} acc có ảnh)", callback_data=f"game_gallery|{rep_id}|0")])
        kb_rows.append([InlineKeyboardButton(f"💵 Nạp nhanh {fmt_vnd(missing)}", callback_data=f"qr_amt|{missing}")])
        if v_row:
            kb_rows.append([InlineKeyboardButton("❌ Gỡ mã giảm giá", callback_data=f"remove_voucher|{rep_id}|{buy_qty}")])
        else:
            kb_rows.append([InlineKeyboardButton("🎟 Nhập mã giảm giá", callback_data=f"apply_voucher|{rep_id}|{buy_qty}")])
        kb_rows.append([InlineKeyboardButton("🔙 Quay lại", callback_data="buy_menu")])
        kb = InlineKeyboardMarkup(kb_rows)
        if send_new:
            await update.effective_message.reply_text(txt, parse_mode="HTML", reply_markup=kb)
        else:
            await safe_edit_or_send(update, context, txt, kb)
        return

    txt = (
        f"🧾 <b>XÁC NHẬN ĐƠN HÀNG</b>\n\n"
        f"<blockquote>"
        f"📌 Sản phẩm: <b>{safe_name}</b>\n"
        f"📦 Tồn kho: <b>{stock_qty}</b>\n"
        f"🔢 Số lượng mua: <b>{buy_qty}</b> (đơn giá {fmt_vnd(unit_price)})\n"
        f"{voucher_line}"
        f"🏷 Thanh toán: <b>{fmt_vnd(final_price)}</b>\n"
        f"💰 Số dư sau mua: <b>{fmt_vnd(balance - final_price)}</b>"
        f"</blockquote>\n\n"
        f"Bạn có chắc chắn muốn mua sản phẩm này?"
    )
    kb_rows = [
        qty_row,
        enter_qty_row,
    ]
    if photo_cnt > 0:
        kb_rows.append([InlineKeyboardButton(f"🖼 Xem ảnh acc ({photo_cnt} acc có ảnh)", callback_data=f"game_gallery|{rep_id}|0")])
    kb_rows.append([InlineKeyboardButton(f"✅ Xác nhận mua ({buy_qty} acc)", callback_data=f"confirm_buy|{rep_id}|{buy_qty}")])
    if v_row:
        kb_rows.append([InlineKeyboardButton("❌ Gỡ mã giảm giá", callback_data=f"remove_voucher|{rep_id}|{buy_qty}")])
    else:
        kb_rows.append([InlineKeyboardButton("🎟 Nhập mã giảm giá", callback_data=f"apply_voucher|{rep_id}|{buy_qty}")])
    kb_rows.append([InlineKeyboardButton("🔙 Quay lại", callback_data="buy_menu")])
    kb = InlineKeyboardMarkup(kb_rows)
    if send_new:
        await update.effective_message.reply_text(txt, parse_mode="HTML", reply_markup=kb)
    else:
        await safe_edit_or_send(update, context, txt, kb)


# ----------------- GIAO DIỆN & TIỆN ÍCH HIỂN THỊ ----------------- #
def home_keyboard(user_id: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("📱 Mua MXH", callback_data="buy_cat|MXH"),
            InlineKeyboardButton("🎮 Mua Acc Game", callback_data="buy_cat|GAME"),
        ],
        [
            InlineKeyboardButton("📦 Kho hàng", callback_data="stock"),
            InlineKeyboardButton("💵 Nạp tiền", callback_data="recharge"),
        ],
        [
            InlineKeyboardButton("🧰 Thuê dịch vụ", callback_data="services_menu"),
            InlineKeyboardButton("🛠 Tool tiện ích", callback_data="utils_menu"),
        ],
        [
            InlineKeyboardButton("👤 Tài khoản", callback_data="me"),
            InlineKeyboardButton("📜 Lịch sử", callback_data="history_orders"),
        ],
        [
            InlineKeyboardButton("📖 Hướng dẫn", callback_data="guide"),
            InlineKeyboardButton("💬 Hỗ trợ", callback_data="support"),
        ],
        [
            InlineKeyboardButton("🤖 AI tư vấn", callback_data="ai_support"),
            InlineKeyboardButton("⭐ Đánh giá & Feedback", callback_data="feedback_menu"),
        ],
    ]
    if user_id in ADMIN_IDS:
        rows.append([InlineKeyboardButton("🛠 Bảng quản trị", callback_data="admin_panel")])
    return InlineKeyboardMarkup(rows)


def home_text(user_name: str, user_id: int) -> str:
    stats = get_user_stats(user_id)
    safe_name = html.escape(user_name or "Quý khách")
    return (
        f"🛍 <b>CỬA HÀNG TỰ ĐỘNG V5.3.12</b> • 🟢 <i>24/7</i>\n"
        f"👋 Chào <b>{safe_name}</b>!\n"
        f"<blockquote>"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"👛 Số dư: <b>{fmt_vnd(stats['balance'])}</b> • 🧾 Đã mua: <b>{stats['orders']} đơn</b>"
        f"</blockquote>\n"
        f"⚡ <i>Giao tự động • Bảo hành {WARRANTY_HOURS}h • Có AI hỗ trợ</i>"
    )


async def safe_edit_or_send(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
):
    """Sửa tin nhắn văn bản an toàn; nếu là tin nhắn ảnh thì xoá và gửi tin nhắn mới."""
    query = update.callback_query
    if not query:
        await update.effective_message.reply_text(
            text, parse_mode="HTML", reply_markup=reply_markup
        )
        return

    if query.message and query.message.text:
        try:
            await query.edit_message_text(
                text=text,
                parse_mode="HTML",
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
            return
        except BadRequest as e:
            if "Message is not modified" in str(e):
                return

    await context.bot.send_message(
        chat_id=query.from_user.id,
        text=text,
        parse_mode="HTML",
        reply_markup=reply_markup,
        disable_web_page_preview=True,
    )
    if query.message:
        try:
            await query.message.delete()
        except Exception:
            pass


def build_recharge_view(user_id: int, amount: int = 0):
    memo = f"NAP{user_id}"
    balance = get_user_balance(user_id)
    qr_url = (
        f"https://img.vietqr.io/image/{BANK_CODE}-{BANK_ACCOUNT_NO}-qr_only.png"
        f"?addInfo={quote(memo)}&accountName={quote(BANK_ACCOUNT_NAME)}"
    )
    if amount > 0:
        qr_url += f"&amount={amount}"

    amt_val = f"<code>{fmt_vnd(amount)}</code>" if amount > 0 else "<i>Tuỳ ý</i>"

    if len(BANK_ACCOUNTS) == 1:
        b = BANK_ACCOUNTS[0]
        banks_text = (
            f"🏦 <b>{html.escape(b['display_name'])}</b> | <code>{b['account_no']}</code>\n"
            f"👤 {html.escape(b['account_name'])}"
        )
    else:
        bank_blocks = [
            f"🏦 <b>{html.escape(b['display_name'])}</b> | <code>{b['account_no']}</code> ({html.escape(b['account_name'])})"
            for b in BANK_ACCOUNTS
        ]
        banks_text = "\n".join(bank_blocks)

    caption = (
        f"💳 <b>NẠP TIỀN 24/7</b> • Số dư: <b>{fmt_vnd(balance)}</b>\n"
        f"<blockquote>"
        f"{banks_text}\n"
        f"💵 {amt_val} • 📝 <code>{memo}</code> <i>(bắt buộc)</i>"
        f"</blockquote>\n"
        f"<i>Chạm STK/nội dung để copy • Tự động 5–30s • Lỗi bấm Gửi bill</i>"
    )

    def _amt_btn(val: int, label: str):
        mark = "✅ " if amount == val else ""
        return InlineKeyboardButton(f"{mark}{label}", callback_data=f"qr_amt|{val}")

    presets = (5000, 10000, 20000, 50000, 100000, 200000, 500000)
    custom_mark = "✅ " if amount > 0 and amount not in presets else "✏️ "

    keyboard = [
        [
            _amt_btn(5000, "5k"),
            _amt_btn(10000, "10k"),
            _amt_btn(20000, "20k"),
            _amt_btn(50000, "50k"),
        ],
        [
            _amt_btn(100000, "100k"),
            _amt_btn(200000, "200k"),
            _amt_btn(500000, "500k"),
            InlineKeyboardButton(f"{custom_mark}Khác", callback_data="qr_custom"),
        ],
        [
            InlineKeyboardButton("🧾 Đã CK / Gửi bill", callback_data="send_bill"),
            InlineKeyboardButton("🔄 Làm mới số dư", callback_data="check_balance"),
        ],
        [
            InlineKeyboardButton("📜 Lịch sử nạp", callback_data="history_tx"),
            InlineKeyboardButton("🔙 Trang chủ", callback_data="home"),
        ],
    ]
    return qr_url, caption, InlineKeyboardMarkup(keyboard)


async def send_recharge_screen(context: ContextTypes.DEFAULT_TYPE, user_id: int, amount: int = 0, old_msg=None) -> bool:
    qr_url, caption, markup = build_recharge_view(user_id, amount)
    try:
        await context.bot.send_chat_action(chat_id=user_id, action="upload_photo")
    except Exception:
        pass

    media_group = []
    for bank in BANK_ACCOUNTS:
        cands = await fetch_qr_candidates(user_id, amount, bank)
        if cands:
            _label, ext, qr_bytes = cands[0]
            photo_file = io.BytesIO(qr_bytes)
            photo_file.name = f"vietqr_{bank['code']}_{user_id}_{amount}.{ext}"
            img_caption = (
                f"🏦 {bank['display_name']} — <code>{bank['account_no']}</code> "
                f"({html.escape(bank['account_name'])})"
            )
            media_group.append(
                InputMediaPhoto(
                    media=photo_file,
                    caption=img_caption,
                    parse_mode="HTML",
                )
            )

    sent = False
    if len(media_group) >= 2:
        try:
            sent_msgs = await context.bot.send_media_group(chat_id=user_id, media=media_group)
            context.user_data["qr_msg_ids"] = [m.message_id for m in sent_msgs]
            await context.bot.send_message(
                chat_id=user_id,
                text=caption,
                parse_mode="HTML",
                reply_markup=markup,
            )
            sent = True
        except Exception as e:
            logger.error(f"Lỗi send_media_group (2 QR): {e}")

    if not sent and len(media_group) == 1:
        try:
            sent_photo = await context.bot.send_photo(
                chat_id=user_id,
                photo=media_group[0].media,
                caption=caption,
                parse_mode="HTML",
                reply_markup=markup,
            )
            context.user_data["qr_msg_ids"] = [sent_photo.message_id]
            sent = True
        except Exception as e:
            logger.error(f"Lỗi send_photo fallback (1 QR): {e}")

    if sent and old_msg is not None:
        try:
            await old_msg.delete()
        except Exception:
            pass
    return sent


def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def _crc16_ccitt(data: str) -> str:
    crc = 0xFFFF
    for ch in data.encode("utf-8"):
        crc ^= ch << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def build_vietqr_payload(bank_bin: str, account_no: str, amount: int, memo: str) -> str:
    """Tạo chuỗi VietQR chuẩn EMVCo / NAPAS 247 (quét được trên mọi app ngân hàng VN)."""
    # 00: GUID NAPAS, 01: BIN + STK, 02: QRIBFTTA (chuyển khoản nhanh 24/7 tới số TK)
    beneficiary = _tlv("00", bank_bin) + _tlv("01", account_no)
    merchant_acc = _tlv("00", "A000000727") + _tlv("01", beneficiary) + _tlv("02", "QRIBFTTA")
    clean_memo = re.sub(r"[^A-Za-z0-9 ]", "", memo)[:25]

    payload = (
        _tlv("00", "01")  # Payload Format Indicator
        + _tlv("01", "12" if amount > 0 else "11")  # Dynamic if amount > 0
        + _tlv("38", merchant_acc)
        + _tlv("53", "704")  # VND
    )
    if amount > 0:
        payload += _tlv("54", str(int(amount)))
    payload += _tlv("58", "VN")
    if clean_memo:
        payload += _tlv("62", _tlv("08", clean_memo))
    payload += "6304"
    return payload + _crc16_ccitt(payload)


def _detect_img_ext(data: bytes) -> Optional[str]:
    """Chỉ chấp nhận ảnh PNG hoặc JPEG chuẩn (loại bỏ SVG/WebP/HTML gây lỗi Image_process_failed)."""
    if len(data) < 500:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    return None


async def fetch_qr_candidates(user_id: int, amount: int, bank: Optional[dict] = None) -> list:
    """Tải lần lượt các nguồn ảnh QR chuẩn PNG/JPEG cho từng ngân hàng."""
    b = bank or BANK_ACCOUNTS[0]
    b_code = b["code"]
    bank_bin = b["bin"]
    acc_no = b["account_no"]
    acc_name = b["account_name"]
    memo = f"NAP{user_id}"
    amt_param = f"&amount={amount}" if amount > 0 else ""

    emv_payload = build_vietqr_payload(bank_bin, acc_no, amount, memo)
    urls = [
        (f"{b_code}_vietqr", f"https://img.vietqr.io/image/{b_code}-{acc_no}-qr_only.png?addInfo={quote(memo)}&accountName={quote(acc_name)}{amt_param}"),
        (f"{b_code}_bin", f"https://img.vietqr.io/image/{bank_bin}-{acc_no}-qr_only.png?addInfo={quote(memo)}&accountName={quote(acc_name)}{amt_param}"),
        ("qrserver_emv", f"https://api.qrserver.com/v1/create-qr-code/?format=png&size=280x280&margin=12&data={quote(emv_payload)}"),
        ("quickchart_emv", f"https://quickchart.io/qr?format=png&size=280&margin=1&text={quote(emv_payload)}"),
    ]

    results = []
    headers = {"User-Agent": "Mozilla/5.0"}
    timeout = aiohttp.ClientTimeout(total=12)

    for ssl_opt in (None, False):
        try:
            connector = aiohttp.TCPConnector(ssl=ssl_opt) if ssl_opt is False else None
            async with aiohttp.ClientSession(timeout=timeout, headers=headers, connector=connector) as session:
                for label, url in urls:
                    try:
                        async with session.get(url) as resp:
                            ctype = resp.headers.get("Content-Type", "").lower()
                            data = await resp.read()
                            ext = _detect_img_ext(data)
                            if resp.status == 200 and ext:
                                logger.info(f"Tải QR [{label}] OK: {len(data)} bytes ({ext}, {ctype})")
                                results.append((label, ext, data))
                            else:
                                logger.warning(
                                    f"Bỏ qua [{label}]: HTTP {resp.status}, ctype={ctype}, size={len(data)}, head={data[:12]!r}"
                                )
                    except aiohttp.ClientConnectorCertificateError:
                        raise
                    except Exception as e:
                        logger.warning(f"Lỗi tải QR [{label}]: {e}")
            break
        except aiohttp.ClientConnectorCertificateError as e:
            logger.warning(f"Lỗi SSL Termux, thử lại không kiểm tra SSL: {e}")
            continue
    return results


# ----------------- TELEGRAM BOT HANDLERS ----------------- #
async def clear_qr_messages(context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    """Xoá các ảnh mã QR cũ (media group) để màn hình chat luôn gọn gàng."""
    qr_ids = context.user_data.pop("qr_msg_ids", [])
    for mid in qr_ids:
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=mid)
        except Exception:
            pass


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("awaiting_ai_question", None)
    user = update.effective_user
    _bal, is_new = ensure_user_check_new(user.id, user.full_name)
    await clear_qr_messages(context, user.id)
    await update.message.reply_text(
        home_text(user.first_name, user.id),
        parse_mode="HTML",
        reply_markup=home_keyboard(user.id),
    )
    if is_new and WELCOME_VOUCHER_CODE:
        try:
            ensure_welcome_voucher()
            await update.message.reply_text(
                f"🎁 <b>QUÀ CHÀO MỪNG THÀNH VIÊN MỚI!</b>\n\n"
                f"Tặng bạn mã giảm giá <b>{WELCOME_VOUCHER_PERCENT}%</b> cho đơn từ <b>{fmt_vnd(WELCOME_VOUCHER_MIN_ORDER)}</b>:\n"
                f"🎟 Mã: <code>{WELCOME_VOUCHER_CODE.upper()}</code> <i>(chạm để copy, dùng 1 lần/tài khoản)</i>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📱 Mua hàng ngay", callback_data="buy_cat|MXH")]
                ]),
            )
        except Exception as e:
            logger.warning(f"Lỗi gửi voucher chào mừng: {e}")


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data:
        return
    data = query.data
    user = query.from_user
    user_id = user.id
    logger.info(f"Callback: {data} | user={user_id}")
    if data != "check_balance":
        try:
            await query.answer()
        except Exception as e:
            logger.warning(f"Lỗi query.answer(): {e}")

    if data in (
        "home",
        "buy_menu",
        "stock",
        "me",
        "history_orders",
        "history_tx",
        "support",
        "reg_fb",
        "services_menu",
        "clone_page_menu",
        "utils_menu",
        "random_avatar",
        "get_uid",
        "feedback_menu",
        "ai_support",
        "rent_tool",
        "read_mail",
        "guide",
        "get_2fa",
                "admin_stats",
        "check_live",
        "admin_panel",
        "send_bill",
        "cancel_bill",
        "recharge",
        "qr_custom",
    ) or data.startswith("qr_amt|"):
        await clear_qr_messages(context, user_id)

    if data == "home":
        context.user_data.pop("awaiting_2fa_key", None)
        context.user_data.pop("awaiting_warranty_oid", None)
        context.user_data.pop("awaiting_check_live", None)
        context.user_data.pop("awaiting_recharge_amount", None)
        context.user_data.pop("awaiting_mail_read", None)
        context.user_data.pop("awaiting_get_uid", None)
        context.user_data.pop("awaiting_fb_comment", None)
        context.user_data.pop("awaiting_cp_pages", None)
        context.user_data.pop("awaiting_reg_api", None)
        context.user_data.pop("reg_api_key", None)
        context.user_data.pop("awaiting_ai_question", None)
        context.user_data.pop("pending_fb_rating", None)
        ensure_user(user_id, user.full_name)
        await safe_edit_or_send(
            update, context, home_text(user.first_name, user_id), home_keyboard(user_id)
        )

    elif data == "stock":
        items = get_grouped_stock()
        if not items:
            text = (
                "📦 <b>KHO HÀNG HIỆN ĐANG TRỐNG</b>\n\n"
                "Admin sẽ sớm bổ sung hàng mới. Vui lòng quay lại sau!"
            )
            keyboard = [
                [InlineKeyboardButton("🔄 Làm mới", callback_data="stock")],
                [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
            ]
        else:
            lines = ["📦 <b>BẢNG GIÁ & KHO HÀNG HIỆN CÓ</b>\n"]
            for idx, item in enumerate(items, start=1):
                safe_name = html.escape(item["name"])
                lines.append(
                    f"{idx}. <b>{safe_name}</b>\n"
                    f"   └ Giá: <b>{fmt_vnd(item['price'])}</b>  •  Còn: <b>{item['qty']}</b>"
                )
            text = "\n".join(lines)
            keyboard = [
                [
                    InlineKeyboardButton("🛒 Mua ngay", callback_data="buy_menu"),
                    InlineKeyboardButton("🔄 Làm mới", callback_data="stock"),
                ],
                [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
            ]
        await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(keyboard))

    elif data == "buy_menu" or data.startswith("buy_cat|") or data.startswith("buy_plat|"):
        all_items = get_grouped_stock()
        if not all_items:
            await safe_edit_or_send(
                update,
                context,
                "❌ <b>Hiện chưa có sản phẩm nào còn hàng để mua!</b>",
                InlineKeyboardMarkup(
                    [[InlineKeyboardButton("🔙 Trang chủ", callback_data="home")]]
                ),
            )
            return

        if data == "buy_menu":
            mxh_cnt = sum(1 for i in all_items if classify_product(i["name"]) == "MXH")
            game_cnt = sum(1 for i in all_items if classify_product(i["name"]) == "GAME")
            balance = get_user_balance(user_id)
            await safe_edit_or_send(
                update,
                context,
                f"🛒 <b>CHỌN DANH MỤC MUA HÀNG</b>\n"
                f"💰 Số dư hiện tại: <b>{fmt_vnd(balance)}</b>\n\n"
                f"<i>Chọn nhóm sản phẩm bạn muốn mua bên dưới:</i>",
                InlineKeyboardMarkup(
                    [
                        [
                            InlineKeyboardButton(f"📱 Mua MXH ({mxh_cnt} loại)", callback_data="buy_cat|MXH"),
                            InlineKeyboardButton(f"🎮 Mua Acc Game ({game_cnt} loại)", callback_data="buy_cat|GAME"),
                        ],
                        [
                            InlineKeyboardButton("💵 Nạp tiền", callback_data="recharge"),
                            InlineKeyboardButton("🔙 Trang chủ", callback_data="home"),
                        ],
                    ]
                ),
            )
            return

        if data.startswith("buy_cat|"):
            cat = data.split("|", 1)[1].upper()
            cat_title = "📱 <b>MUA TÀI KHOẢN MXH</b>" if cat == "MXH" else "🎮 <b>MUA ACC GAME</b>"
            other_btn = (
                InlineKeyboardButton("🎮 Mua Acc Game", callback_data="buy_cat|GAME")
                if cat == "MXH"
                else InlineKeyboardButton("📱 Mua MXH", callback_data="buy_cat|MXH")
            )
            # Gom nhóm tự động theo từng nền tảng con (chỉ hiện nền tảng đang còn hàng)
            plat_groups = {}
            for item in all_items:
                i_cat, p_code, p_label = detect_platform(item["name"])
                if i_cat != cat:
                    continue
                if p_code not in plat_groups:
                    plat_groups[p_code] = {"label": p_label, "types": 0, "qty": 0}
                plat_groups[p_code]["types"] += 1
                plat_groups[p_code]["qty"] += int(item["qty"])

            if not plat_groups:
                await safe_edit_or_send(
                    update,
                    context,
                    f"{cat_title}\n\n<i>Hiện danh mục này đang tạm hết hàng!</i>",
                    InlineKeyboardMarkup(
                        [
                            [other_btn],
                            [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                        ]
                    ),
                )
                return

            balance = get_user_balance(user_id)
            keyboard = []
            # Giữ đúng thứ tự ưu tiên trong PLATFORM_RULES
            for p_code, _p_label, _kws in PLATFORM_RULES.get(cat, []):
                if p_code not in plat_groups:
                    continue
                g = plat_groups[p_code]
                btn_text = f"{g['label']} ({g['types']} loại • {g['qty']} acc)"
                keyboard.append([InlineKeyboardButton(btn_text, callback_data=f"buy_plat|{cat}|{p_code}")])
            keyboard.append([other_btn, InlineKeyboardButton("💵 Nạp tiền", callback_data="recharge")])
            keyboard.append([InlineKeyboardButton("🔙 Trang chủ", callback_data="home")])

            await safe_edit_or_send(
                update,
                context,
                f"{cat_title}\n"
                f"💰 Số dư hiện tại: <b>{fmt_vnd(balance)}</b>\n\n"
                f"<i>Chọn nền tảng bạn muốn mua bên dưới:</i>",
                InlineKeyboardMarkup(keyboard),
            )
            return

        # buy_plat|<CAT>|<PLAT_CODE>
        parts = data.split("|")
        cat = parts[1].upper()
        p_code = parts[2].upper()
        plat_label = p_code
        for rc, rl, _ in PLATFORM_RULES.get(cat, []):
            if rc == p_code:
                plat_label = rl
                break

        items = [
            i for i in all_items
            if detect_platform(i["name"])[:2] == (cat, p_code)
        ]
        if not items:
            await safe_edit_or_send(
                update,
                context,
                f"{plat_label}\n\n<i>Nền tảng này vừa hết hàng!</i>",
                InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("🔙 Chọn nền tảng khác", callback_data=f"buy_cat|{cat}")],
                        [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                    ]
                ),
            )
            return

        balance = get_user_balance(user_id)
        keyboard = []
        for item in items:
            label = f"🛒 {item['name']} • {fmt_vnd(item['price'])} ({item['qty']})"
            keyboard.append(
                [InlineKeyboardButton(label, callback_data=f"buy_id|{item['rep_id']}")]
            )
        keyboard.append(
            [
                InlineKeyboardButton("🔙 Nền tảng khác", callback_data=f"buy_cat|{cat}"),
                InlineKeyboardButton("💵 Nạp tiền", callback_data="recharge"),
            ]
        )
        keyboard.append([InlineKeyboardButton("🏠 Trang chủ", callback_data="home")])

        await safe_edit_or_send(
            update,
            context,
            f"<b>{html.escape(plat_label)}</b>\n"
            f"💰 Số dư hiện tại: <b>{fmt_vnd(balance)}</b>\n\n"
            f"<i>Chọn sản phẩm bên dưới để xem chi tiết & xác nhận mua:</i>",
            InlineKeyboardMarkup(keyboard),
        )

    elif data.startswith("buy_id|"):
        rep_id = int(data.split("|", 1)[1])
        context.user_data.pop("awaiting_voucher_ctx", None)
        context.user_data.pop("awaiting_buy_qty_rep_id", None)
        await show_buy_confirm(update, context, rep_id, user_id, buy_qty=1)

    elif data.startswith("buy_qty|"):
        parts = data.split("|")
        rep_id = int(parts[1])
        b_qty = int(parts[2]) if len(parts) >= 3 else 1
        context.user_data.pop("awaiting_buy_qty_rep_id", None)
        await show_buy_confirm(update, context, rep_id, user_id, buy_qty=b_qty)

    elif data.startswith("enter_buy_qty|"):
        rep_id = int(data.split("|", 1)[1])
        context.user_data["awaiting_buy_qty_rep_id"] = rep_id
        context.user_data.pop("awaiting_voucher_ctx", None)
        await safe_edit_or_send(
            update,
            context,
            "🔢 <b>NHẬP SỐ LƯỢNG MUỐN MUA</b>\n\n"
            "<i>Hãy gửi số lượng bằng chữ số vào chat (ví dụ: <code>2</code>, <code>5</code>, <code>10</code>).</i>",
            InlineKeyboardMarkup(
                [[InlineKeyboardButton("❌ Huỷ", callback_data=f"buy_id|{rep_id}")]]
            ),
        )

    elif data.startswith("apply_voucher|"):
        parts = data.split("|")
        rep_id = int(parts[1])
        b_qty = int(parts[2]) if len(parts) >= 3 else int(context.user_data.get("last_buy_qty", 1))
        context.user_data["awaiting_voucher_ctx"] = (rep_id, b_qty)
        context.user_data.pop("awaiting_buy_qty_rep_id", None)
        await safe_edit_or_send(
            update,
            context,
            "🎟 <b>NHẬP MÃ GIẢM GIÁ</b>\n\n"
            "<i>Hãy gửi mã giảm giá vào chat (ví dụ: <code>GIAM2K</code> hoặc <code>SALE10</code>).</i>",
            InlineKeyboardMarkup(
                [[InlineKeyboardButton("❌ Huỷ", callback_data=f"buy_qty|{rep_id}|{b_qty}")]]
            ),
        )

    elif data.startswith("remove_voucher|"):
        parts = data.split("|")
        rep_id = int(parts[1])
        b_qty = int(parts[2]) if len(parts) >= 3 else int(context.user_data.get("last_buy_qty", 1))
        context.user_data.pop("applied_voucher", None)
        await show_buy_confirm(update, context, rep_id, user_id, buy_qty=b_qty)

    elif data.startswith("confirm_buy|"):
        parts = data.split("|")
        rep_id = int(parts[1])
        buy_qty = max(1, int(parts[2])) if len(parts) >= 3 else 1

        # Giao dịch nguyên tử (atomic) hỗ trợ mua nhiều acc + voucher chống race condition
        conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")

            ref_row = cursor.execute(
                "SELECT product_name FROM accounts WHERE id = ?", (rep_id,)
            ).fetchone()
            if not ref_row:
                cursor.execute("ROLLBACK")
                await safe_edit_or_send(
                    update,
                    context,
                    "❌ Sản phẩm không còn khả dụng.",
                    InlineKeyboardMarkup(
                        [[InlineKeyboardButton("🔙 Chọn lại", callback_data="buy_menu")]]
                    ),
                )
                return

            product_name = ref_row["product_name"]
            p_norm = norm_product_key(product_name)
            p_rows = cursor.execute(
                "SELECT product_key, display_name, price FROM product_prices"
            ).fetchall()
            unit_price = None
            for r in p_rows:
                if norm_product_key(r["product_key"]) == p_norm or norm_product_key(r["display_name"]) == p_norm:
                    unit_price = int(r["price"])
                    break
            if unit_price is None:
                unit_price = DEFAULT_PRICE
                for r in p_rows:
                    rk = norm_product_key(r["product_key"])
                    if rk and rk in p_norm:
                        unit_price = int(r["price"])
                        break

            accs = cursor.execute(
                """
                SELECT id, account_info FROM accounts
                WHERE LOWER(TRIM(product_name)) = LOWER(TRIM(?)) AND status = 'AVAILABLE'
                ORDER BY id ASC LIMIT ?
                """,
                (product_name, buy_qty),
            ).fetchall()
            if len(accs) < buy_qty:
                cursor.execute("ROLLBACK")
                await safe_edit_or_send(
                    update,
                    context,
                    f"❌ Kho chỉ còn <b>{len(accs)}</b> acc, không đủ số lượng <b>{buy_qty}</b> bạn chọn!",
                    InlineKeyboardMarkup(
                        [[InlineKeyboardButton("🔙 Chọn lại", callback_data=f"buy_id|{rep_id}")]]
                    ),
                )
                return

            order_total = unit_price * buy_qty
            applied_code = context.user_data.get("applied_voucher")
            v_row = None
            discount = 0
            final_price = order_total
            if applied_code:
                v_row, v_err = validate_voucher_for_user(conn, applied_code, user_id, order_price=order_total)
                if v_err:
                    context.user_data.pop("applied_voucher", None)
                    applied_code = None
                else:
                    discount, final_price = calc_voucher_discount(order_total, v_row)

            bal_row = cursor.execute(
                "SELECT balance FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            current_balance = int(bal_row["balance"]) if bal_row else 0
            if current_balance < final_price:
                cursor.execute("ROLLBACK")
                await safe_edit_or_send(
                    update,
                    context,
                    f"❌ Số dư không đủ! Cần <b>{fmt_vnd(final_price)}</b>, hiện có <b>{fmt_vnd(current_balance)}</b>.",
                    InlineKeyboardMarkup(
                        [
                            [
                                InlineKeyboardButton("💵 Nạp tiền", callback_data="recharge"),
                                InlineKeyboardButton("🔙 Quay lại", callback_data=f"buy_qty|{rep_id}|{buy_qty}"),
                            ]
                        ]
                    ),
                )
                return

            if v_row:
                cursor.execute(
                    """
                    UPDATE vouchers
                    SET used_count = used_count + 1,
                        active = CASE
                            WHEN max_uses > 0 AND (used_count + 1) >= max_uses THEN 0
                            ELSE active
                        END
                    WHERE code = ?
                    """,
                    (v_row["code"],),
                )
                cursor.execute(
                    "INSERT INTO voucher_uses (code, user_id) VALUES (?, ?)",
                    (v_row["code"], user_id),
                )

            cursor.execute(
                "UPDATE users SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
                (final_price, user_id, final_price),
            )

            base_item_price = final_price // buy_qty
            remainder = final_price - (base_item_price * buy_qty)
            order_ids = []
            sold_infos = []
            for idx, acc in enumerate(accs):
                item_p = base_item_price + (remainder if idx == buy_qty - 1 else 0)
                cursor.execute(
                    "UPDATE accounts SET status = 'SOLD', buyer_id = ?, sold_at = CURRENT_TIMESTAMP WHERE id = ? AND status = 'AVAILABLE'",
                    (user_id, acc["id"]),
                )
                cursor.execute(
                    "INSERT INTO orders (user_id, product_name, account_info, price) VALUES (?, ?, ?, ?)",
                    (user_id, product_name, acc["account_info"], item_p),
                )
                order_ids.append(cursor.lastrowid)
                sold_infos.append(acc["account_info"])

            order_id = order_ids[0]
            new_balance = current_balance - final_price
            cursor.execute("COMMIT")
            context.user_data.pop("applied_voucher", None)
            context.user_data.pop("awaiting_buy_qty_rep_id", None)
        except Exception as e:
            logger.error(f"Lỗi mua hàng: {e}")
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            await safe_edit_or_send(
                update,
                context,
                "⚠️ Có lỗi xảy ra khi xử lý đơn hàng. Chưa trừ tiền, vui lòng thử lại!",
                InlineKeyboardMarkup(
                    [[InlineKeyboardButton("🔙 Quay lại", callback_data="buy_menu")]]
                ),
            )
            return
        finally:
            conn.close()

        safe_name = html.escape(product_name)
        joined_raw = "\n".join(sold_infos)
        safe_info = html.escape(joined_raw)
        order_label = f"#{order_id}" if buy_qty == 1 else f"#{order_ids[0]}–#{order_ids[-1]} ({buy_qty} acc)"
        voucher_done = (
            f"🎟 <b>Mã giảm:</b> <code>{html.escape(v_row['code'])}</code> (-{fmt_vnd(discount)})\n"
            if v_row
            else ""
        )
        done_kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("⭐ Đánh giá đơn này", callback_data="fb_new")],
                [
                    InlineKeyboardButton("🛒 Mua tiếp", callback_data="buy_menu"),
                    InlineKeyboardButton("📜 Lịch sử", callback_data="history_orders"),
                ],
                [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
            ]
        )

        if len(safe_info) <= 3000:
            await safe_edit_or_send(
                update,
                context,
                f"✅ <b>MUA HÀNG THÀNH CÔNG ({order_label})</b>\n\n"
                f"<blockquote>"
                f"📌 <b>Sản phẩm:</b> {safe_name}\n"
                f"🔢 <b>Số lượng:</b> {buy_qty} acc\n"
                f"{voucher_done}"
                f"💸 <b>Đã trừ:</b> {fmt_vnd(final_price)}\n"
                f"💰 <b>Số dư còn lại:</b> {fmt_vnd(new_balance)}"
                f"</blockquote>\n\n"
                f"🔑 <b>Thông tin tài khoản:</b>\n"
                f"<pre>{safe_info}</pre>\n\n"
                f"⚠️ <i>Vui lòng đổi thông tin ngay sau khi nhận hàng. Bạn có thể xem lại đơn trong mục Lịch sử.</i>\n\n"
                f"🛡 <b>Bảo hành 10 giờ</b> — nếu lỗi liên hệ {html.escape(SUPPORT_ADMIN)} hoặc Zalo <code>{SUPPORT_ZALO}</code>.",
                done_kb,
            )
        else:
            doc_bytes = io.BytesIO(joined_raw.encode("utf-8"))
            doc_bytes.name = f"order_{order_id}_{buy_qty}acc.txt"
            await context.bot.send_document(
                chat_id=user_id,
                document=doc_bytes,
                caption=(
                    f"✅ <b>MUA HÀNG THÀNH CÔNG ({order_label})</b>\n"
                    f"📌 {safe_name} | 🔢 {buy_qty} acc\n"
                    f"{voucher_done}"
                    f"💸 Đã trừ: <b>{fmt_vnd(final_price)}</b> | 💰 Còn lại: <b>{fmt_vnd(new_balance)}</b>\n"
                    f"🛡 Bảo hành 10 giờ — {html.escape(SUPPORT_ADMIN)}"
                ),
                parse_mode="HTML",
                reply_markup=done_kb,
            )
            if query.message:
                try:
                    await query.message.delete()
                except Exception:
                    pass

        # Báo ngay cho Admin biết acc nào vừa bán
        with get_db() as conn:
            left_qty = conn.execute(
                "SELECT COUNT(*) AS c FROM accounts WHERE LOWER(TRIM(product_name)) = LOWER(TRIM(?)) AND status = 'AVAILABLE'",
                (product_name,),
            ).fetchone()["c"]
        # Đã tắt thông báo từng đơn bán — tự tổng hợp gửi UID/tài khoản lúc 21:30 hằng ngày

        if left_qty == 0:
            alert_txt = (
                f"🚨 <b>ĐÃ HẾT HÀNG!</b>\n"
                f"📌 Sản phẩm: <b>{safe_name}</b>\n"
                f"📦 Tồn kho hiện tại: <b>0 acc</b>\n"
                f"<i>Hãy gửi file <code>.txt</code> hoặc dùng <code>/themacc</code> để bổ sung hàng ngay!</i>"
            )
            for admin_id in ADMIN_IDS:
                try:
                    await context.bot.send_message(chat_id=admin_id, text=alert_txt, parse_mode="HTML")
                except Exception:
                    pass
        elif left_qty <= LOW_STOCK_THRESHOLD:
            alert_txt = (
                f"⚠️ <b>CẢNH BÁO SẮP HẾT HÀNG</b>\n"
                f"📌 Sản phẩm: <b>{safe_name}</b>\n"
                f"📦 Chỉ còn: <b>{left_qty} acc</b> trong kho!"
            )
            for admin_id in ADMIN_IDS:
                try:
                    await context.bot.send_message(chat_id=admin_id, text=alert_txt, parse_mode="HTML")
                except Exception:
                    pass

    elif data == "recharge" or data.startswith("qr_amt|"):
        context.user_data.pop("awaiting_recharge_amount", None)
        amount = 0
        if data.startswith("qr_amt|"):
            try:
                amount = max(0, int(data.split("|", 1)[1]))
            except ValueError:
                amount = 0
        sent = await send_recharge_screen(context, user_id, amount, old_msg=query.message)
        if not sent:
            _qr_url, caption, markup = build_recharge_view(user_id, amount)
            await safe_edit_or_send(update, context, caption, markup)

    elif data == "qr_custom":
        context.user_data["awaiting_recharge_amount"] = True
        prompt_text = (
            "✏️ <b>NHẬP SỐ TIỀN MUỐN NẠP</b>\n\n"
            "Gửi số tiền bạn muốn gắn sẵn vào mã VietQR (tối thiểu <b>1.000đ</b>).\n"
            "Ví dụ: <code>15k</code>, <code>25000</code> hoặc <code>100.000</code>"
        )
        prompt_kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay lại QR", callback_data="recharge")],
            [InlineKeyboardButton("❌ Huỷ", callback_data="home")],
        ])
        await safe_edit_or_send(update, context, prompt_text, prompt_kb)

    elif data == "check_balance":
        balance = get_user_balance(user_id)
        await query.answer(f"Số dư hiện tại: {fmt_vnd(balance)}", show_alert=True)

    elif data == "me":
        stats = get_user_stats(user_id)
        safe_name = html.escape(user.full_name or "Người dùng")
        text = (
            f"👤 <b>HỒ SƠ TÀI KHOẢN</b>\n\n"
            f"<blockquote>"
            f"🪪 <b>Họ tên:</b> {safe_name}\n"
            f"🆔 <b>Telegram ID:</b> <code>{user_id}</code>\n"
            f"💰 <b>Số dư hiện tại:</b> <b>{fmt_vnd(stats['balance'])}</b>\n"
            f"💵 <b>Tổng đã nạp:</b> {fmt_vnd(stats['total_deposit'])}\n"
            f"🧾 <b>Tổng đơn đã mua:</b> {stats['orders']}"
            f"</blockquote>"
        )
        keyboard = [
            [
                InlineKeyboardButton("💵 Nạp tiền", callback_data="recharge"),
                InlineKeyboardButton("📜 Lịch sử", callback_data="history_orders"),
            ],
            [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
        ]
        await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(keyboard))

    elif data == "history_orders":
        with get_db() as conn:
            orders = conn.execute(
                """
                SELECT id, product_name, account_info, price, created_at
                FROM orders WHERE user_id = ?
                ORDER BY id DESC LIMIT 10
                """,
                (user_id,),
            ).fetchall()

        if not orders:
            text = (
                "📜 <b>LỊCH SỬ MUA HÀNG</b>\n\n"
                "<i>Bạn chưa có đơn hàng nào.</i>"
            )
        else:
            lines = ["📜 <b>10 ĐƠN HÀNG GẦN NHẤT</b>\n"]
            for o in orders:
                lines.append(
                    f"• <b>#{o['id']}</b> — {html.escape(o['product_name'])} ({fmt_vnd(o['price'])})\n"
                    f"  └ <code>{html.escape(o['account_info'])}</code>\n"
                    f"  └ <i>{o['created_at']}</i>"
                )
            text = "\n".join(lines)

        warranty_btns = []
        if orders:
            with get_db() as conn:
                eligible = conn.execute(
                    """
                    SELECT o.id FROM orders o
                    WHERE o.user_id = ?
                      AND o.created_at >= datetime('now', ?)
                      AND o.id NOT IN (SELECT order_id FROM warranty_claims)
                    ORDER BY o.id DESC LIMIT 4
                    """,
                    (user_id, f"-{WARRANTY_HOURS} hours"),
                ).fetchall()
            for idx in range(0, len(eligible), 2):
                pair = eligible[idx:idx + 2]
                warranty_btns.append([
                    InlineKeyboardButton(f"🛠 Báo lỗi #{e['id']}", callback_data=f"warranty_req|{e['id']}")
                    for e in pair
                ])
        keyboard = warranty_btns + [
            [
                InlineKeyboardButton("🧾 Đơn đã mua", callback_data="history_orders"),
                InlineKeyboardButton("💵 Lịch sử nạp", callback_data="history_tx"),
            ],
            [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
        ]
        await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(keyboard))

    elif data == "history_tx":
        with get_db() as conn:
            txs = conn.execute(
                """
                SELECT id, amount, tx_type, note, created_at
                FROM transactions WHERE user_id = ?
                ORDER BY id DESC LIMIT 10
                """,
                (user_id,),
            ).fetchall()

        if not txs:
            text = (
                "💵 <b>LỊCH SỬ NẠP TIỀN</b>\n\n"
                "<i>Chưa ghi nhận giao dịch nạp tiền nào.</i>"
            )
        else:
            lines = ["💵 <b>10 GIAO DỊCH NẠP GẦN NHẤT</b>\n"]
            for t in txs:
                sign = "+" if t["amount"] >= 0 else ""
                lines.append(
                    f"• <b>{sign}{fmt_vnd(t['amount'])}</b> — {html.escape(t['tx_type'])}\n"
                    f"  └ <i>{t['created_at']}</i>"
                )
            text = "\n".join(lines)

        keyboard = [
            [
                InlineKeyboardButton("🧾 Đơn đã mua", callback_data="history_orders"),
                InlineKeyboardButton("💵 Lịch sử nạp", callback_data="history_tx"),
            ],
            [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
        ]
        await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(keyboard))

    elif data == "support":
        context.user_data.pop("awaiting_ai_question", None)
        text = (
            f"💬 <b>TRUNG TÂM HỖ TRỢ</b>\n"
            f"<blockquote>"
            f"👨‍💻 <b>Admin:</b> {html.escape(SUPPORT_ADMIN)}\n"
            f"📱 <b>Zalo:</b> <code>{SUPPORT_ZALO}</code>\n"
            f"🤖 <b>Trợ lý AI:</b> Trả lời nhanh 24/7"
            f"</blockquote>\n"
            f"<blockquote>🛡 {html.escape(WARRANTY_POLICY)}</blockquote>"
        )
        keyboard = [
            [InlineKeyboardButton("🤖 Hỏi AI hỗ trợ ngay", callback_data="ai_support")],
            [
                InlineKeyboardButton("👥 Nhóm thông báo", url=SUPPORT_GROUP),
                InlineKeyboardButton("🔙 Trang chủ", callback_data="home"),
            ],
        ]
        await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(keyboard))

    elif data == "ai_support":
        context.user_data["awaiting_ai_question"] = True
        text = (
            "🤖 <b>AI TƯ VẤN & HỖ TRỢ 24/7</b>\n\n"
            "Cứ nhắn thẳng câu hỏi vào chat, <b>không cần gõ lệnh</b> — AI sẽ tư vấn và trả lời ngay!\n"
            "<i>Ví dụ: cách nạp tiền, giá acc FB/TikTok, bảo hành, nên mua loại nào...</i>"
        )
        await safe_edit_or_send(
            update,
            context,
            text,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("💬 Hỗ trợ Admin", callback_data="support"),
                    InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
                ]
            ]),
        )

    elif data == "guide":
        videos = get_guide_videos()
        kb_home = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Trang chủ", callback_data="home")]]
        )
        if not videos:
            await safe_edit_or_send(
                update,
                context,
                "📖 <b>HƯỚNG DẪN ĐĂNG NHẬP</b>\n\n"
                "<i>Admin đang cập nhật video hướng dẫn. Vui lòng quay lại sau!</i>",
                kb_home,
            )
            return

        if len(videos) > 1:
            lines = [f"📖 <b>DANH SÁCH VIDEO HƯỚNG DẪN ({len(videos)} video)</b>\n"]
            rows = []
            for idx, v in enumerate(videos, start=1):
                cap = (v.get("caption") or "").strip()
                title = (cap[:40] + "…") if len(cap) > 40 else (cap or f"Video hướng dẫn #{idx}")
                lines.append(f"• <b>{idx}.</b> {html.escape(title)}")
                rows.append([InlineKeyboardButton(f"▶️ {idx}. {title[:32]}", callback_data=f"guide_watch|{idx - 1}")])
            rows.append([InlineKeyboardButton("🎬 Xem tất cả video", callback_data="guide_watch_all")])
            rows.append([InlineKeyboardButton("🔙 Trang chủ", callback_data="home")])
            await safe_edit_or_send(
                update,
                context,
                "\n".join(lines) + "\n\n<i>Chọn video bên dưới để xem:</i>",
                InlineKeyboardMarkup(rows),
            )
            return

        vid_id = videos[0]["file_id"]
        vid_caption = (videos[0].get("caption") or "").strip()
        caption_text = (
            f"📖 <b>HƯỚNG DẪN ĐĂNG NHẬP</b>\n\n{html.escape(vid_caption)}"
            if vid_caption
            else "📖 <b>HƯỚNG DẪN ĐĂNG NHẬP</b>\n\n<i>Xem video phía trên để làm theo đúng các bước nhé!</i>"
        )
        try:
            await context.bot.send_video(
                chat_id=user_id,
                video=vid_id,
                caption=caption_text,
                parse_mode="HTML",
                reply_markup=kb_home,
            )
            if query.message:
                try:
                    await query.message.delete()
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"Lỗi gửi video hướng dẫn: {e}")
            await safe_edit_or_send(
                update,
                context,
                "⚠️ Không gửi được video hướng dẫn lúc này. Vui lòng báo Admin cập nhật lại bằng lệnh <code>/setvideo</code>.",
                kb,
            )

    elif data == "get_2fa":
        context.user_data["awaiting_2fa_key"] = True
        context.user_data.pop("awaiting_voucher_ctx", None)
        context.user_data.pop("awaiting_buy_qty_rep_id", None)
        context.user_data.pop("awaiting_reg_qty", None)
        await safe_edit_or_send(
            update,
            context,
            "🔐 <b>LẤY MÃ 2FA (TOTP) TỰ ĐỘNG</b>\n\n"
            "<blockquote>"
            "Gửi <b>chuỗi key 2FA</b> vào đây (ví dụ: <code>PWNCCZ4F2DBFHGQB</code>)\n"
            "Hoặc dán nguyên dòng acc <code>UID|PASS|2FA</code> bot tự tách mã giúp bạn."
            "</blockquote>\n"
            "<i>💡 Có thể dùng nhanh lệnh <code>/2fa KEY_2FA</code> ở bất kỳ đâu.</i>",
            InlineKeyboardMarkup(
                [[InlineKeyboardButton("❌ Huỷ", callback_data="home")]]
            ),
        )

    elif data == "refresh_2fa":
        secret = context.user_data.get("last_2fa_key")
        if not secret:
            await query.answer("Bạn chưa nhập key 2FA nào!", show_alert=True)
            return
        try:
            code, rem = generate_totp(secret)
        except Exception as e:
            await query.answer(f"Lỗi: {e}", show_alert=True)
            return
        tip = "⚠️ <i>Sắp hết hạn, hãy bấm Làm mới!</i>" if rem <= 5 else "<i>Chạm vào mã 6 số để sao chép.</i>"
        await safe_edit_or_send(
            update,
            context,
            f"🔐 <b>MÃ 2FA CỦA BẠN</b>\n\n"
            f"<blockquote>"
            f"🔢 Mã 6 số: <code>{code}</code>\n"
            f"⏳ Còn hiệu lực: <b>{rem} giây</b>"
            f"</blockquote>\n"
            f"{tip}",
            InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("🔁 Làm mới mã", callback_data="refresh_2fa"),
                        InlineKeyboardButton("🔑 Nhập key khác", callback_data="get_2fa"),
                    ],
                    [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                ]
            ),
        )

    elif data == "check_live":
        context.user_data["awaiting_check_live"] = True
        context.user_data.pop("awaiting_2fa_key", None)
        context.user_data.pop("awaiting_voucher_ctx", None)
        context.user_data.pop("awaiting_buy_qty_rep_id", None)
        context.user_data.pop("awaiting_reg_qty", None)
        context.user_data.pop("awaiting_warranty_oid", None)
        await safe_edit_or_send(
            update,
            context,
            "🟢 <b>CHECK LIVE UID FACEBOOK</b>\n\n"
            "<blockquote>"
            "Gửi <b>UID Facebook</b> (mỗi dòng 1 UID, tối đa <b>20 UID/lần</b>).\n"
            "Hoặc dán nguyên dòng <code>UID|PASS|2FA</code> bot tự tách UID kiểm tra giúp bạn."
            "</blockquote>\n"
            "<i>💡 Có thể dùng nhanh lệnh <code>/checklive UID</code>.</i>",
            InlineKeyboardMarkup(
                [[InlineKeyboardButton("❌ Huỷ", callback_data="home")]]
            ),
        )

    elif data.startswith("warranty_req|"):
        oid = int(data.split("|", 1)[1])
        with get_db() as conn:
            order = conn.execute(
                """
                SELECT id, product_name, created_at,
                       CASE WHEN created_at >= datetime('now', ?) THEN 1 ELSE 0 END AS in_warranty
                FROM orders WHERE id = ? AND user_id = ?
                """,
                (f"-{WARRANTY_HOURS} hours", oid, user_id),
            ).fetchone()
            existing_c = conn.execute(
                "SELECT status FROM warranty_claims WHERE order_id = ?", (oid,)
            ).fetchone()
        if not order:
            await query.answer("Không tìm thấy đơn hàng này!", show_alert=True)
            return
        if existing_c:
            await query.answer(f"Đơn #{oid} đã gửi bảo hành ({existing_c['status']}).", show_alert=True)
            return
        if not int(order["in_warranty"]):
            await query.answer(f"Đơn #{oid} đã quá hạn bảo hành {WARRANTY_HOURS} giờ!", show_alert=True)
            return
        context.user_data["awaiting_warranty_oid"] = oid
        await safe_edit_or_send(
            update,
            context,
            f"🛠 <b>YÊU CẦU BẢO HÀNH ĐƠN #{oid}</b>\n"
            f"📌 Sản phẩm: <b>{html.escape(order['product_name'])}</b>\n\n"
            f"<i>Hãy nhập ngắn gọn lỗi gặp phải (ví dụ: sai mật khẩu, checkpoint, không đăng nhập được...).</i>",
            InlineKeyboardMarkup(
                [[InlineKeyboardButton("❌ Huỷ", callback_data="history_orders")]]
            ),
        )

    elif data.startswith("warranty_ok|") or data.startswith("warranty_no|"):
        if user_id not in ADMIN_IDS:
            return
        is_ok = data.startswith("warranty_ok|")
        oid = int(data.split("|", 1)[1])
        new_status = "RESOLVED" if is_ok else "REJECTED"
        with get_db() as conn:
            claim = conn.execute("SELECT * FROM warranty_claims WHERE order_id = ?", (oid,)).fetchone()
            if not claim or claim["status"] != "PENDING":
                await query.answer("Yêu cầu bảo hành này đã được xử lý rồi!", show_alert=True)
                return
            conn.execute("UPDATE warranty_claims SET status = ? WHERE order_id = ?", (new_status, oid))
        target_uid = int(claim["user_id"])
        status_label = "✅ ĐÃ XỬ LÝ BẢO HÀNH" if is_ok else "❌ TỪ CHỐI BẢO HÀNH"
        try:
            await query.edit_message_text(
                text=f"{status_label} — Đơn <b>#{oid}</b>\n👤 Khách: <code>{target_uid}</code>\n📝 Lý do: <i>{html.escape(claim['reason'])}</i>",
                parse_mode="HTML",
            )
        except Exception:
            pass
        cust_msg = (
            f"✅ <b>Yêu cầu bảo hành đơn #{oid} đã được Admin xử lý!</b>\nKiểm tra tin nhắn riêng từ {html.escape(SUPPORT_ADMIN)} hoặc liên hệ Zalo <code>{SUPPORT_ZALO}</code> nếu cần thêm."
            if is_ok
            else f"❌ <b>Yêu cầu bảo hành đơn #{oid} không đủ điều kiện bảo hành.</b>\nNếu có thắc mắc, liên hệ {html.escape(SUPPORT_ADMIN)} (Zalo <code>{SUPPORT_ZALO}</code>)."
        )
        try:
            await context.bot.send_message(chat_id=target_uid, text=cust_msg, parse_mode="HTML")
        except Exception:
            pass

    elif data == "admin_stats":
        if user_id not in ADMIN_IDS:
            return
        await safe_edit_or_send(
            update,
            context,
            build_stats_report(),
            InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("🔄 Làm mới", callback_data="admin_stats"),
                        InlineKeyboardButton("🛠 Quản trị", callback_data="admin_panel"),
                    ],
                    [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                ]
            ),
        )

    elif data.startswith("game_gallery|"):
        parts = data.split("|")
        rep_id = int(parts[1])
        idx = int(parts[2]) if len(parts) >= 3 else 0
        with get_db() as conn:
            ref = conn.execute("SELECT product_name FROM accounts WHERE id = ?", (rep_id,)).fetchone()
            if not ref:
                await query.answer("Sản phẩm không còn tồn tại!", show_alert=True)
                return
            prod_name = ref["product_name"]
            photos = conn.execute(
                """
                SELECT id, photo_file_id FROM accounts
                WHERE LOWER(TRIM(product_name)) = LOWER(TRIM(?))
                  AND status = 'AVAILABLE'
                  AND COALESCE(photo_file_id, '') != ''
                ORDER BY id ASC
                """,
                (prod_name,),
            ).fetchall()
        if not photos:
            await query.answer("Sản phẩm này chưa có ảnh xem trước!", show_alert=True)
            return

        total = len(photos)
        idx = idx % total
        item = photos[idx]
        acc_id = item["id"]
        unit_price = get_product_price(prod_name)
        caption = (
            f"🎮 <b>{html.escape(prod_name)}</b>\n\n"
            f"<blockquote>"
            f"🖼 <b>Ảnh xem trước:</b> {idx + 1}/{total} (Mã acc <b>#{acc_id}</b>)\n"
            f"🏷 <b>Giá bán:</b> <b>{fmt_vnd(unit_price)}</b>\n"
            f"🔒 <i>Thông tin đăng nhập (TTTK) chỉ hiển thị sau khi thanh toán thành công!</i>"
            f"</blockquote>"
        )
        nav_row = []
        if total > 1:
            nav_row = [
                InlineKeyboardButton("◀ Trước", callback_data=f"game_gallery|{rep_id}|{(idx - 1) % total}"),
                InlineKeyboardButton(f"{idx + 1}/{total}", callback_data=f"game_gallery|{rep_id}|{idx}"),
                InlineKeyboardButton("Sau ▶", callback_data=f"game_gallery|{rep_id}|{(idx + 1) % total}"),
            ]
        kb_rows = []
        if nav_row:
            kb_rows.append(nav_row)
        kb_rows.append([InlineKeyboardButton(f"✅ Mua đúng acc #{acc_id} ({fmt_vnd(unit_price)})", callback_data=f"buy_exact|{acc_id}")])
        kb_rows.append([InlineKeyboardButton("🔙 Quay lại", callback_data=f"buy_id|{rep_id}")])
        kb = InlineKeyboardMarkup(kb_rows)
        try:
            await context.bot.send_photo(
                chat_id=user_id,
                photo=item["photo_file_id"],
                caption=caption,
                parse_mode="HTML",
                reply_markup=kb,
            )
            if query.message:
                try:
                    await query.message.delete()
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"Lỗi gửi ảnh acc #{acc_id}: {e}")
            await query.answer("Không tải được ảnh acc này!", show_alert=True)

    elif data.startswith("buy_exact|"):
        acc_id = int(data.split("|", 1)[1])
        with get_db() as conn:
            acc = conn.execute(
                "SELECT id, product_name, status FROM accounts WHERE id = ?", (acc_id,)
            ).fetchone()
        if not acc or acc["status"] != "AVAILABLE":
            await query.answer("Acc này vừa được bán hoặc không còn tồn tại!", show_alert=True)
            return
        prod_name = acc["product_name"]
        unit_price = get_product_price(prod_name)
        balance = get_user_balance(user_id)
        if balance < unit_price:
            missing = unit_price - balance
            await safe_edit_or_send(
                update,
                context,
                f"❌ <b>SỐ DƯ KHÔNG ĐỦ</b>\n\n"
                f"<blockquote>"
                f"🎮 Acc đã chọn: <b>#{acc_id} — {html.escape(prod_name)}</b>\n"
                f"🏷 Giá bán: <b>{fmt_vnd(unit_price)}</b>\n"
                f"💰 Số dư hiện tại: <b>{fmt_vnd(balance)}</b>\n"
                f"📉 Còn thiếu: <b>{fmt_vnd(missing)}</b>"
                f"</blockquote>",
                InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton(f"💵 Nạp nhanh {fmt_vnd(missing)}", callback_data=f"qr_amt|{missing}")],
                        [InlineKeyboardButton("🔙 Quay lại", callback_data="buy_cat|GAME")],
                    ]
                ),
            )
            return
        await safe_edit_or_send(
            update,
            context,
            f"🧾 <b>XÁC NHẬN MUA ĐÚNG ACC #{acc_id}</b>\n\n"
            f"<blockquote>"
            f"🎮 Sản phẩm: <b>{html.escape(prod_name)}</b>\n"
            f"🏷 Thanh toán: <b>{fmt_vnd(unit_price)}</b>\n"
            f"💰 Số dư sau mua: <b>{fmt_vnd(balance - unit_price)}</b>"
            f"</blockquote>\n\n"
            f"🔒 <i>Thông tin tài khoản sẽ được gửi ngay sau khi bấm Xác nhận.</i>",
            InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton(f"✅ Xác nhận mua acc #{acc_id}", callback_data=f"confirm_exact|{acc_id}")],
                    [InlineKeyboardButton("🔙 Quay lại", callback_data="buy_cat|GAME")],
                ]
            ),
        )

    elif data.startswith("confirm_exact|"):
        acc_id = int(data.split("|", 1)[1])
        conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            acc = cursor.execute(
                "SELECT id, product_name, account_info, status FROM accounts WHERE id = ?",
                (acc_id,),
            ).fetchone()
            if not acc or acc["status"] != "AVAILABLE":
                cursor.execute("ROLLBACK")
                await safe_edit_or_send(
                    update,
                    context,
                    "❌ Rất tiếc, acc này vừa được người khác mua mất rồi!",
                    InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Xem acc khác", callback_data="buy_cat|GAME")]]),
                )
                return
            product_name = acc["product_name"]
            account_info = acc["account_info"]
            p_norm = norm_product_key(product_name)
            p_rows = cursor.execute("SELECT product_key, display_name, price FROM product_prices").fetchall()
            price = None
            for r in p_rows:
                if norm_product_key(r["product_key"]) == p_norm or norm_product_key(r["display_name"]) == p_norm:
                    price = int(r["price"])
                    break
            if price is None:
                price = DEFAULT_PRICE
                for r in p_rows:
                    rk = norm_product_key(r["product_key"])
                    if rk and rk in p_norm:
                        price = int(r["price"])
                        break
            bal_row = cursor.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)).fetchone()
            cur_bal = int(bal_row["balance"]) if bal_row else 0
            if cur_bal < price:
                cursor.execute("ROLLBACK")
                await safe_edit_or_send(
                    update,
                    context,
                    f"❌ Số dư không đủ! Cần <b>{fmt_vnd(price)}</b>, hiện có <b>{fmt_vnd(cur_bal)}</b>.",
                    InlineKeyboardMarkup([[InlineKeyboardButton("💵 Nạp tiền", callback_data="recharge")]]),
                )
                return
            cursor.execute(
                "UPDATE accounts SET status = 'SOLD', buyer_id = ?, sold_at = CURRENT_TIMESTAMP WHERE id = ? AND status = 'AVAILABLE'",
                (user_id, acc_id),
            )
            cursor.execute(
                "UPDATE users SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
                (price, user_id, price),
            )
            cursor.execute(
                "INSERT INTO orders (user_id, product_name, account_info, price) VALUES (?, ?, ?, ?)",
                (user_id, product_name, account_info, price),
            )
            order_id = cursor.lastrowid
            new_balance = cur_bal - price
            cursor.execute("COMMIT")
        except Exception as e:
            logger.error(f"Lỗi mua acc exact #{acc_id}: {e}")
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            await safe_edit_or_send(update, context, "⚠️ Có lỗi khi xử lý đơn hàng, chưa trừ tiền!")
            return
        finally:
            conn.close()

        safe_name = html.escape(product_name)
        safe_info = html.escape(account_info)
        await safe_edit_or_send(
            update,
            context,
            f"✅ <b>MUA ACC GAME THÀNH CÔNG (#{order_id})</b>\n\n"
            f"<blockquote>"
            f"🎮 <b>Sản phẩm:</b> {safe_name} (Mã acc #{acc_id})\n"
            f"💸 <b>Đã trừ:</b> {fmt_vnd(price)}\n"
            f"💰 <b>Số dư còn lại:</b> {fmt_vnd(new_balance)}"
            f"</blockquote>\n\n"
            f"🔑 <b>Thông tin tài khoản:</b>\n<pre>{safe_info}</pre>\n\n"
            f"🛡 <b>Bảo hành 10 giờ</b> — nếu lỗi liên hệ {html.escape(SUPPORT_ADMIN)} hoặc Zalo <code>{SUPPORT_ZALO}</code>.",
            InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("🎮 Xem acc game khác", callback_data="buy_cat|GAME")],
                    [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                ]
            ),
        )
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=(
                        f"🎮 <b>ĐƠN ACC GAME #{order_id} (Mã acc #{acc_id})</b>\n"
                        f"👤 Khách: <code>{user_id}</code> | 💰 <b>{fmt_vnd(price)}</b>\n"
                        f"📌 {safe_name}\n<pre>{safe_info}</pre>"
                    ),
                    parse_mode="HTML",
                )
            except Exception:
                pass

    elif data == "themgame_cancel":
        if user_id in ADMIN_IDS:
            context.user_data.pop("pending_game_acc", None)
            await safe_edit_or_send(update, context, "Đã huỷ thêm acc game có ảnh.")

    elif data == "send_bill":
        context.user_data["awaiting_bill"] = True
        text = (
            f"🧾 <b>GỬI BILL CHUYỂN KHOẢN (DUYỆT TAY)</b>\n\n"
            f"Dùng khi cổng nạp tự động tạm chậm/bảo trì.\n"
            f"<blockquote>"
            f"1. Gửi <b>ảnh chụp màn hình giao dịch</b> vào đây.\n"
            f"2. Ghi kèm <b>số tiền</b> ở phần chú thích ảnh (ví dụ: <code>50000</code>).\n"
            f"3. Admin kiểm tra và cộng tiền trực tiếp cho bạn."
            f"</blockquote>"
        )
        await safe_edit_or_send(
            update,
            context,
            text,
            InlineKeyboardMarkup(
                [[InlineKeyboardButton("❌ Huỷ gửi bill", callback_data="cancel_bill")]]
            ),
        )

    elif data == "cancel_bill":
        context.user_data["awaiting_bill"] = False
        await safe_edit_or_send(
            update, context, home_text(user.first_name, user_id), home_keyboard(user_id)
        )

    elif data.startswith("approve_bill|"):
        if user_id not in ADMIN_IDS:
            return
        req_id = int(data.split("|", 1)[1])
        with get_db() as conn:
            req = conn.execute(
                "SELECT * FROM deposit_requests WHERE id = ?", (req_id,)
            ).fetchone()
            if not req:
                await query.answer("Không tìm thấy yêu cầu bill này!", show_alert=True)
                return
            if req["status"] != "PENDING":
                await query.answer(f"Bill #{req_id} đã được xử lý ({req['status']}).", show_alert=True)
                return
            amt = int(req["amount"])
            if amt <= 0:
                await query.answer(
                    f"Chưa rõ số tiền! Dùng lệnh: /duyet {req_id} <số_tiền>",
                    show_alert=True,
                )
                return
            conn.execute(
                "UPDATE deposit_requests SET status = 'APPROVED' WHERE id = ?",
                (req_id,),
            )

        target_uid = int(req["user_id"])
        update_user_balance(
            target_uid,
            amt,
            tx_type="BILL_MANUAL",
            tx_ref=f"BILL_{req_id}",
            note=f"Admin {user_id} duyệt bill #{req_id}",
        )
        new_bal = get_user_balance(target_uid)

        try:
            await query.edit_message_caption(
                caption=(
                    f"✅ <b>ĐÃ DUYỆT BILL #{req_id}</b>\n"
                    f"👤 Khách: <code>{target_uid}</code>\n"
                    f"💰 Đã cộng: <b>+{fmt_vnd(amt)}</b>\n"
                    f"👨‍💻 Duyệt bởi: <code>{user_id}</code>"
                ),
                parse_mode="HTML",
                reply_markup=None,
            )
        except Exception:
            pass

        try:
            await context.bot.send_message(
                chat_id=target_uid,
                text=(
                    f"🎉 <b>BILL #{req_id} ĐÃ ĐƯỢC DUYỆT!</b>\n\n"
                    f"<blockquote>"
                    f"💰 Số tiền cộng: <b>+{fmt_vnd(amt)}</b>\n"
                    f"💳 Số dư mới: <b>{fmt_vnd(new_bal)}</b>"
                    f"</blockquote>"
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass

    elif data.startswith("reject_bill|"):
        if user_id not in ADMIN_IDS:
            return
        req_id = int(data.split("|", 1)[1])
        with get_db() as conn:
            req = conn.execute(
                "SELECT * FROM deposit_requests WHERE id = ?", (req_id,)
            ).fetchone()
            if not req or req["status"] != "PENDING":
                await query.answer("Bill này đã được xử lý hoặc không tồn tại!", show_alert=True)
                return
            conn.execute(
                "UPDATE deposit_requests SET status = 'REJECTED' WHERE id = ?",
                (req_id,),
            )

        target_uid = int(req["user_id"])
        try:
            await query.edit_message_caption(
                caption=(
                    f"❌ <b>ĐÃ TỪ CHỐI BILL #{req_id}</b>\n"
                    f"👤 Khách: <code>{target_uid}</code>\n"
                    f"👨‍💻 Xử lý bởi: <code>{user_id}</code>"
                ),
                parse_mode="HTML",
                reply_markup=None,
            )
        except Exception:
            pass

        try:
            await context.bot.send_message(
                chat_id=target_uid,
                text=(
                    f"❌ <b>Bill #{req_id} chưa được duyệt.</b>\n"
                    f"Vui lòng kiểm tra lại ảnh chuyển khoản hoặc liên hệ {html.escape(SUPPORT_ADMIN)} "
                    f"(Zalo <code>{SUPPORT_ZALO}</code>)."
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass

    elif data.startswith("guide_watch|"):
        videos = get_guide_videos()
        try:
            idx = int(data.split("|", 1)[1])
        except ValueError:
            return
        if idx < 0 or idx >= len(videos):
            await safe_edit_or_send(
                update,
                context,
                "❌ Video không tồn tại hoặc đã bị xoá.",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Danh sách video", callback_data="guide")]]),
            )
            return
        v = videos[idx]
        cap = (v.get("caption") or "").strip()
        cap_txt = f"📖 <b>VIDEO {idx + 1}/{len(videos)}</b>\n\n{html.escape(cap)}" if cap else f"📖 <b>VIDEO HƯỚNG DẪN #{idx + 1}</b>"
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🔙 Danh sách video", callback_data="guide"),
                InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
            ]
        ])
        try:
            await context.bot.send_video(
                chat_id=user_id,
                video=v["file_id"],
                caption=cap_txt,
                parse_mode="HTML",
                reply_markup=kb,
            )
            if query.message:
                try:
                    await query.message.delete()
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"Lỗi gửi video hướng dẫn #{idx + 1}: {e}")
            await safe_edit_or_send(update, context, "❌ Không phát được video này.", kb)

    elif data == "guide_watch_all":
        videos = get_guide_videos()
        if not videos:
            return
        for idx, v in enumerate(videos, start=1):
            cap = (v.get("caption") or "").strip()
            cap_txt = f"📖 <b>VIDEO {idx}/{len(videos)}</b>\n\n{html.escape(cap)}" if cap else f"📖 <b>VIDEO HƯỚNG DẪN #{idx}</b>"
            kb = (
                InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("🔙 Danh sách video", callback_data="guide"),
                        InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
                    ]
                ])
                if idx == len(videos)
                else None
            )
            try:
                await context.bot.send_video(
                    chat_id=user_id,
                    video=v["file_id"],
                    caption=cap_txt,
                    parse_mode="HTML",
                    reply_markup=kb,
                )
            except Exception as e:
                logger.error(f"Lỗi gửi video #{idx}: {e}")
        if query.message:
            try:
                await query.message.delete()
            except Exception:
                pass

    elif data == "feedback_menu":
        context.user_data.pop("awaiting_fb_comment", None)
        context.user_data.pop("pending_fb_rating", None)
        text, kb = build_feedback_view(limit=6)
        await safe_edit_or_send(update, context, text, kb)

    elif data == "fb_new":
        context.user_data.pop("awaiting_fb_comment", None)
        context.user_data.pop("pending_fb_rating", None)
        text = (
            "✍️ <b>GỬI ĐÁNH GIÁ / FEEDBACK</b>\n\n"
            "Chọn số sao bạn muốn đánh giá trải nghiệm mua hàng tại shop:"
        )
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("⭐ 1", callback_data="fb_rate|1"),
                InlineKeyboardButton("⭐ 2", callback_data="fb_rate|2"),
                InlineKeyboardButton("⭐ 3", callback_data="fb_rate|3"),
                InlineKeyboardButton("⭐ 4", callback_data="fb_rate|4"),
                InlineKeyboardButton("⭐ 5", callback_data="fb_rate|5"),
            ],
            [InlineKeyboardButton("🔙 Quay lại", callback_data="feedback_menu")],
        ])
        await safe_edit_or_send(update, context, text, kb)

    elif data.startswith("fb_rate|"):
        try:
            rating = max(1, min(5, int(data.split("|", 1)[1])))
        except ValueError:
            rating = 5
        context.user_data["pending_fb_rating"] = rating
        context.user_data["awaiting_fb_comment"] = True
        stars = "⭐" * rating
        text = (
            f"{stars} <b>Bạn đã chọn {rating}/5 sao!</b>\n\n"
            f"Gửi nhận xét / góp ý của bạn ngay trong tin nhắn tiếp theo\n"
            f"<i>(hoặc bấm nút bên dưới để gửi không kèm nội dung).</i>"
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Gửi không kèm nhận xét", callback_data="fb_submit_empty")],
            [InlineKeyboardButton("❌ Huỷ", callback_data="feedback_menu")],
        ])
        await safe_edit_or_send(update, context, text, kb)

    elif data == "fb_submit_empty":
        rating = int(context.user_data.pop("pending_fb_rating", 5))
        context.user_data.pop("awaiting_fb_comment", None)
        fb_id = save_feedback_entry(user_id, user.full_name or user.first_name or "", rating, "")
        stars = "⭐" * rating
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=(
                        f"⭐ <b>FEEDBACK MỚI #{fb_id}</b>\n"
                        f"👤 {html.escape(user.full_name or 'Khách')} (<code>{user_id}</code>)\n"
                        f"🏅 Đánh giá: {stars} ({rating}/5)"
                    ),
                    parse_mode="HTML",
                )
            except Exception:
                pass
        await safe_edit_or_send(
            update,
            context,
            f"✅ <b>Cảm ơn bạn đã đánh giá {stars}!</b>\nGóp ý của bạn giúp shop phục vụ tốt hơn mỗi ngày.",
            InlineKeyboardMarkup([
                [InlineKeyboardButton("⭐ Xem tất cả đánh giá", callback_data="feedback_menu")],
                [InlineKeyboardButton("🏠 Trang chủ", callback_data="home")],
            ]),
        )

    elif data == "utils_menu":
        context.user_data.pop("awaiting_2fa_key", None)
        context.user_data.pop("awaiting_check_live", None)
        context.user_data.pop("awaiting_mail_read", None)
        context.user_data.pop("awaiting_get_uid", None)
        text = (
            f"🛠 <b>TOOL TIỆN ÍCH (MIỄN PHÍ)</b>\n\n"
            f"<blockquote>"
            f"🔐 <b>Lấy mã 2FA</b> — Tạo mã OTP 6 số từ khoá Base32\n"
            f"🟢 <b>Check Live FB</b> — Kiểm tra UID sống/chết nhanh\n"
            f"📩 <b>Đọc Mail</b> — Đọc Hotmail/Outlook OAuth2 (giờ VN)\n"
            f"🖼 <b>Random Avatar</b> — Tạo ảnh đại diện ngẫu nhiên\n"
            f"🆔 <b>Get UID FB</b> — Lấy UID từ link profile / page"
            f"</blockquote>\n\n"
            f"<i>Chọn công cụ bạn muốn sử dụng bên dưới:</i>"
        )
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🔐 Lấy mã 2FA", callback_data="get_2fa"),
                InlineKeyboardButton("🟢 Check Live FB", callback_data="check_live"),
            ],
            [
                InlineKeyboardButton("📩 Đọc Mail", callback_data="read_mail"),
                InlineKeyboardButton("🖼 Random Avatar", callback_data="random_avatar"),
            ],
            [
                InlineKeyboardButton("🆔 Get UID FB", callback_data="get_uid"),
            ],
            [
                InlineKeyboardButton("🔙 Trang chủ", callback_data="home"),
            ],
        ])
        await safe_edit_or_send(update, context, text, kb)

    elif data == "get_uid":
        context.user_data["awaiting_get_uid"] = True
        text = (
            "🆔 <b>GET UID FACEBOOK</b>\n\n"
            "Gửi link profile, link page hoặc username Facebook (có thể gửi nhiều dòng, tối đa 10 link/lần):\n"
            "• <code>https://www.facebook.com/profile.php?id=1000...</code>\n"
            "• <code>https://www.facebook.com/zuck</code>\n"
            "• <code>zuck</code>"
        )
        await safe_edit_or_send(
            update,
            context,
            text,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("🔙 Tool tiện ích", callback_data="utils_menu"),
                    InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
                ]
            ]),
        )

    elif data == "random_avatar" or data.startswith("random_avatar|"):
        mode = data.split("|", 1)[1] if "|" in data else "face"
        if mode not in ("face", "cartoon"):
            mode = "face"
        try:
            await context.bot.send_chat_action(chat_id=user_id, action="upload_photo")
        except Exception:
            pass
        img_bytes, label, ext = await fetch_random_avatar_bytes(mode)
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("👤 Ảnh người AI", callback_data="random_avatar|face"),
                InlineKeyboardButton("🎨 Hoạt hình", callback_data="random_avatar|cartoon"),
            ],
            [
                InlineKeyboardButton("🔙 Tool tiện ích", callback_data="utils_menu"),
                InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
            ],
        ])
        if not img_bytes:
            await safe_edit_or_send(
                update,
                context,
                "❌ Không tải được ảnh avatar lúc này. Bạn thử bấm lại sau vài giây nhé!",
                kb,
            )
            return
        bio = io.BytesIO(img_bytes)
        fname = f"avatar_{mode}_{int(time.time())}.{ext}"
        bio.name = fname
        bio.seek(0)
        caption = f"🖼 <b>{html.escape(label)}</b>\n<i>Bấm nút bên dưới để đổi ảnh khác hoặc lưu về máy.</i>"
        try:
            await context.bot.send_photo(
                chat_id=user_id,
                photo=bio,
                filename=fname,
                caption=caption,
                parse_mode="HTML",
                reply_markup=kb,
            )
            if query.message:
                try:
                    await query.message.delete()
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"Lỗi gửi ảnh random avatar: {e}")
            await safe_edit_or_send(
                update,
                context,
                "❌ Gửi ảnh thất bại. Vui lòng thử lại!",
                kb,
            )

    elif data == "read_mail":
        context.user_data["awaiting_mail_read"] = True
        text = (
            "📩 <b>ĐỌC HỘP THƯ HOTMAIL / OUTLOOK (OAuth2)</b>\n\n"
            "Gửi chuỗi tài khoản mail theo định dạng:\n"
            "<code>email|password|refresh_token|client_id</code>\n\n"
            "<i>💡 Có thể dán nguyên dòng acc TikTok vừa mua, bot sẽ tự tách 4 trường đầu và tự lấy mã OTP mới nhất!</i>"
        )
        await safe_edit_or_send(
            update,
            context,
            text,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
            ]),
        )

    elif data == "mail_refresh" or data.startswith("mail_refresh|"):
        limit = 1
        if "|" in data:
            try:
                limit = max(1, min(5, int(data.split("|", 1)[1])))
            except ValueError:
                limit = 1
        creds = context.user_data.get("last_mail_creds")
        if not creds:
            await safe_edit_or_send(
                update,
                context,
                "⚠️ Chưa có thông tin mail gần nhất. Vui lòng gửi lại chuỗi mail.",
                InlineKeyboardMarkup([[InlineKeyboardButton("📩 Nhập mail khác", callback_data="read_mail")]]),
            )
            return
        addr, _pw, rt, cid = creds
        await safe_edit_or_send(
            update,
            context,
            f"⏳ Đang tải hộp thư <code>{html.escape(addr)}</code>...",
            None,
        )
        msgs, err = await fetch_hotmail_messages_oauth2(addr, rt, cid, limit=limit)
        kb = _mail_result_kb(limit)
        if err:
            await safe_edit_or_send(
                update,
                context,
                f"❌ <b>Không đọc được hộp thư:</b>\n<code>{html.escape(err)}</code>",
                kb,
            )
        else:
            await safe_edit_or_send(
                update,
                context,
                format_mail_results_html(addr, msgs, limit=limit),
                kb,
            )

    elif data == "services_menu":
        context.user_data["awaiting_reg_qty"] = False
        context.user_data.pop("awaiting_reg_api", None)
        context.user_data.pop("reg_api_key", None)
        context.user_data.pop("awaiting_cp_pages", None)
        balance = get_user_balance(user_id)
        min_total = REG_FB_MIN_QTY * REG_FB_PRICE
        tool_card_lines = [
            f"└ <b>{html.escape(it['name'])}</b> — <b>{fmt_vnd(it['price'])}</b> / {html.escape(it['duration'])}"
            for it in TOOL_RENT_ITEMS
        ]
        tool_block = "\n".join(tool_card_lines)
        cp_min_p = CLONE_PAGE_PACKAGES[0]["price"]
        cp_max_p = CLONE_PAGE_PACKAGES[-1]["price"]
        text = (
            f"🧰 <b>TRUNG TÂM THUÊ DỊCH VỤ</b>\n"
            f"👛 Số dư: <b>{fmt_vnd(balance)}</b>\n\n"
            f"<blockquote>"
            f"<b>🧑‍💻 REG FB THUÊ</b>\n"
            f"└ Đơn giá: <b>{fmt_vnd(REG_FB_PRICE)}</b>/acc • Tối thiểu <b>{REG_FB_MIN_QTY} acc</b> ({fmt_vnd(min_total)})\n"
            f"└ Thời gian trả đơn: <b>24–48 giờ</b>"
            f"</blockquote>\n"
            f"<blockquote>"
            f"<b>📄 CLONE KẸP PAGE</b> <i>(Bao up avatar + bìa)</i>\n"
            f"└ Gói 2→10 page: <b>{fmt_vnd(cp_min_p)} – {fmt_vnd(cp_max_p)}</b>/acc\n"
            f"└ Tối thiểu <b>{CLONE_PAGE_MIN_QTY} acc</b> • Trả đơn 24–48 giờ"
            f"</blockquote>\n"
            f"<blockquote>"
            f"<b>🛠 THUÊ TOOL</b>\n"
            f"{tool_block}\n"
            f"└ Bàn giao key &amp; hướng dẫn qua Admin <b>{SUPPORT_ADMIN}</b>"
            f"</blockquote>\n\n"
            f"<i>Chọn dịch vụ bên dưới để xem chi tiết &amp; đặt đơn:</i>"
        )
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(f"🧑‍💻 Reg FB thuê ({fmt_vnd(REG_FB_PRICE)}/acc)", callback_data="reg_fb"),
            ],
            [
                InlineKeyboardButton("📄 Clone kẹp Page (từ 4.5k/acc)", callback_data="clone_page_menu"),
            ],
            [
                InlineKeyboardButton("🛠 Thuê Tool Reg FB (250k/tháng)", callback_data="rent_tool"),
            ],
            [
                InlineKeyboardButton("💵 Nạp tiền", callback_data="recharge"),
                InlineKeyboardButton("💬 Hỗ trợ", callback_data="support"),
            ],
            [
                InlineKeyboardButton("🔙 Trang chủ", callback_data="home"),
            ],
        ])
        await safe_edit_or_send(update, context, text, kb)

    elif data == "clone_page_menu":
        context.user_data.pop("awaiting_cp_pages", None)
        balance = get_user_balance(user_id)
        price_lines = [
            f"• Acc + <b>{p['pages']} page</b>: <b>{fmt_vnd(p['price'])}</b>/acc"
            for p in CLONE_PAGE_PACKAGES
        ]
        def _cp_btn(p):
            k_val = p["price"] / 1000
            k_str = f"{int(k_val)}k" if k_val.is_integer() else f"{k_val:.1f}k"
            return InlineKeyboardButton(f"{p['pages']}P • {k_str}", callback_data=f"cp_pkg|{p['pages']}")
        rows = [
            [_cp_btn(CLONE_PAGE_PACKAGES[i + j]) for j in range(3)]
            for i in range(0, len(CLONE_PAGE_PACKAGES), 3)
        ]
        rows.append([
            InlineKeyboardButton("🔙 Thuê dịch vụ", callback_data="services_menu"),
            InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
        ])
        text = (
            f"📄 <b>CLONE KẸP PAGE</b> <i>(Bao up avatar + bìa)</i>\n"
            f"👛 Số dư: <b>{fmt_vnd(balance)}</b> • Tối thiểu: <b>{CLONE_PAGE_MIN_QTY} acc</b>\n\n"
            f"<blockquote>" + "\n".join(price_lines) + f"</blockquote>\n\n"
            f"<i>Chọn gói số page bên dưới để nhập số lượng đặt đơn:</i>"
        )
        await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(rows))

    elif data.startswith("cp_pkg|"):
        try:
            pages = int(data.split("|", 1)[1])
        except ValueError:
            pages = 0
        pkg = next((p for p in CLONE_PAGE_PACKAGES if p["pages"] == pages), None)
        if not pkg:
            await safe_edit_or_send(
                update,
                context,
                "❌ Không tìm thấy gói này!",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Quay lại", callback_data="clone_page_menu")]]),
            )
            return
        context.user_data["awaiting_cp_pages"] = pages
        balance = get_user_balance(user_id)
        min_total = CLONE_PAGE_MIN_QTY * pkg["price"]
        text = (
            f"📄 <b>ĐẶT CLONE KẸP {pages} PAGE</b> <i>(Bao up avatar + bìa)</i>\n\n"
            f"<blockquote>"
            f"🏷 <b>Đơn giá:</b> <b>{fmt_vnd(pkg['price'])}</b> / acc\n"
            f"📦 <b>Số lượng tối thiểu:</b> <b>{CLONE_PAGE_MIN_QTY} acc</b> ({fmt_vnd(min_total)})\n"
            f"💰 <b>Số dư hiện tại:</b> <b>{fmt_vnd(balance)}</b>"
            f"</blockquote>\n\n"
            f"Nhập số lượng &gt;= <b>{CLONE_PAGE_MIN_QTY}</b> hoặc chọn nhanh bên dưới.\n"
            f"<i>Thời gian trả đơn: 24–48 giờ kể từ khi tạo đơn thành công.</i>"
        )
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("5 acc", callback_data=f"cp_confirm|{pages}|5"),
                InlineKeyboardButton("10 acc", callback_data=f"cp_confirm|{pages}|10"),
                InlineKeyboardButton("20 acc", callback_data=f"cp_confirm|{pages}|20"),
            ],
            [
                InlineKeyboardButton("🔙 Đổi gói", callback_data="clone_page_menu"),
                InlineKeyboardButton("❌ Huỷ", callback_data="services_menu"),
            ],
        ])
        await safe_edit_or_send(update, context, text, kb)

    elif data.startswith("cp_confirm|"):
        context.user_data.pop("awaiting_cp_pages", None)
        parts = data.split("|")
        if len(parts) < 3:
            return
        try:
            pages = int(parts[1])
            qty = int(parts[2])
        except ValueError:
            return
        pkg = next((p for p in CLONE_PAGE_PACKAGES if p["pages"] == pages), None)
        if not pkg or qty < CLONE_PAGE_MIN_QTY:
            await safe_edit_or_send(
                update,
                context,
                f"❌ Số lượng tối thiểu là <b>{CLONE_PAGE_MIN_QTY} acc</b>!",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Quay lại", callback_data="clone_page_menu")]]),
            )
            return
        total = qty * pkg["price"]
        balance = get_user_balance(user_id)
        if balance >= total:
            bal_note = f"💳 Số dư sau thanh toán: <b>{fmt_vnd(balance - total)}</b>"
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Xác nhận đặt đơn", callback_data=f"cp_buy|{pages}|{qty}")],
                [
                    InlineKeyboardButton("🔙 Đổi gói", callback_data="clone_page_menu"),
                    InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
                ],
            ])
        else:
            bal_note = f"⚠️ Thiếu <b>{fmt_vnd(total - balance)}</b> — vui lòng nạp thêm tiền."
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("💵 Nạp tiền ngay", callback_data="recharge")],
                [InlineKeyboardButton("🔙 Đổi gói", callback_data="clone_page_menu")],
            ])
        text = (
            f"📄 <b>XÁC NHẬN ĐƠN CLONE KẸP PAGE</b>\n\n"
            f"<blockquote>"
            f"📌 <b>Gói:</b> Acc + <b>{pages} page</b> <i>(Bao up avatar + bìa)</i>\n"
            f"🏷 <b>Đơn giá:</b> {fmt_vnd(pkg['price'])}/acc\n"
            f"🔢 <b>Số lượng:</b> <b>{qty} acc</b>\n"
            f"💵 <b>Tổng tiền:</b> <b>{fmt_vnd(total)}</b>\n"
            f"👛 <b>Số dư hiện tại:</b> {fmt_vnd(balance)}\n"
            f"{bal_note}"
            f"</blockquote>"
        )
        await safe_edit_or_send(update, context, text, kb)

    elif data.startswith("cp_buy|"):
        parts = data.split("|")
        if len(parts) < 3:
            return
        try:
            pages = int(parts[1])
            qty = int(parts[2])
        except ValueError:
            return
        pkg = next((p for p in CLONE_PAGE_PACKAGES if p["pages"] == pages), None)
        if not pkg or qty < CLONE_PAGE_MIN_QTY:
            return
        total = qty * pkg["price"]
        with get_db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)).fetchone()
            cur_bal = int(row["balance"]) if row else 0
            if cur_bal < total:
                conn.execute("ROLLBACK")
                await safe_edit_or_send(
                    update,
                    context,
                    f"⚠️ Số dư không đủ (còn <b>{fmt_vnd(cur_bal)}</b>, cần <b>{fmt_vnd(total)}</b>).",
                    InlineKeyboardMarkup([
                        [InlineKeyboardButton("💵 Nạp tiền ngay", callback_data="recharge")],
                        [InlineKeyboardButton("🔙 Quay lại", callback_data="clone_page_menu")],
                    ]),
                )
                return
            conn.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (total, user_id))
            conn.execute(
                "INSERT INTO transactions (user_id, amount, tx_type, note) VALUES (?, ?, 'CLONE_PAGE', ?)",
                (user_id, -total, f"Clone kẹp {pages} page x{qty}"),
            )
            conn.commit()
            new_bal = cur_bal - total

        u_name = html.escape(user.full_name or "Khách")
        u_handle = f"@{user.username}" if user.username else "(chưa có username)"
        admin_alert = (
            f"📄 <b>ĐƠN CLONE KẸP PAGE MỚI!</b>\n\n"
            f"<blockquote>"
            f"👤 <b>Khách:</b> {u_name} ({html.escape(u_handle)})\n"
            f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
            f"📌 <b>Gói:</b> Acc + <b>{pages} page</b> (Bao up avatar + bìa)\n"
            f"🔢 <b>Số lượng:</b> <b>{qty} acc</b>\n"
            f"💵 <b>Đã thu:</b> <b>{fmt_vnd(total)}</b>"
            f"</blockquote>\n"
            f"<i>Trả đơn xong bấm nút bên dưới để báo khách.</i>"
        )
        admin_kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Đã giao đơn cho khách", callback_data=f"cp_done|{user_id}|{pages}|{qty}")]
        ])
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=admin_alert,
                    parse_mode="HTML",
                    reply_markup=admin_kb,
                )
            except Exception:
                pass

        await safe_edit_or_send(
            update,
            context,
            f"✅ <b>ĐẶT ĐƠN CLONE KẸP PAGE THÀNH CÔNG!</b>\n\n"
            f"<blockquote>"
            f"📌 <b>Gói:</b> Acc + <b>{pages} page</b> (Bao up avatar + bìa)\n"
            f"🔢 <b>Số lượng:</b> <b>{qty} acc</b>\n"
            f"💵 <b>Đã thanh toán:</b> {fmt_vnd(total)}\n"
            f"👛 <b>Số dư còn lại:</b> {fmt_vnd(new_bal)}"
            f"</blockquote>\n\n"
            f"⏳ Admin <b>{SUPPORT_ADMIN}</b> đã nhận đơn và sẽ bàn giao trong <b>24–48 giờ</b>.",
            InlineKeyboardMarkup([
                [InlineKeyboardButton("⭐ Đánh giá dịch vụ", callback_data="fb_new")],
                [
                    InlineKeyboardButton("💬 Hỗ trợ", callback_data="support"),
                    InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
                ],
            ]),
        )

    elif data.startswith("cp_done|"):
        if user_id not in ADMIN_IDS:
            return
        parts = data.split("|")
        if len(parts) < 4:
            return
        try:
            target_uid = int(parts[1])
            pages = int(parts[2])
            qty = int(parts[3])
        except ValueError:
            return
        try:
            await context.bot.send_message(
                chat_id=target_uid,
                text=(
                    f"✅ <b>ĐƠN CLONE KẸP {pages} PAGE (x{qty}) ĐÃ HOÀN TẤT!</b>\n\n"
                    f"<i>Cảm ơn bạn đã tin tưởng shop! Nếu hài lòng hãy để lại 1 đánh giá nhé.</i>"
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("⭐ Đánh giá dịch vụ", callback_data="fb_new")],
                    [InlineKeyboardButton("🏠 Trang chủ", callback_data="home")],
                ]),
            )
        except Exception as e:
            logger.warning(f"Không báo được cho khách {target_uid}: {e}")
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception:
            pass
        await query.message.reply_text(
            f"✅ Đã đánh dấu <b>đã giao Clone kẹp {pages} page x{qty}</b> cho khách <code>{target_uid}</code>.",
            parse_mode="HTML",
        )

    elif data == "rent_tool":
        balance = get_user_balance(user_id)
        item_lines = []
        kb = []
        for it in TOOL_RENT_ITEMS:
            item_lines.append(
                f"• <b>{html.escape(it['name'])}</b> — <b>{fmt_vnd(it['price'])}</b> / {html.escape(it['duration'])}"
            )
            kb.append([
                InlineKeyboardButton(
                    f"🛒 Thuê {it['name']} ({fmt_vnd(it['price'])}/{it['duration']})",
                    callback_data=f"rent_confirm|{it['code']}",
                )
            ])
        kb.append([
            InlineKeyboardButton("💵 Nạp tiền", callback_data="recharge"),
            InlineKeyboardButton("💬 Hỗ trợ", callback_data="support"),
        ])
        kb.append([
            InlineKeyboardButton("🔙 Thuê dịch vụ", callback_data="services_menu"),
            InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
        ])
        text = (
            f"🧰 <b>DỊCH VỤ THUÊ TOOL</b>\n"
            f"👛 Số dư hiện tại: <b>{fmt_vnd(balance)}</b>\n\n"
            f"<blockquote>" + "\n".join(item_lines) + f"</blockquote>\n\n"
            f"<i>Chọn gói bên dưới để thanh toán qua số dư bot. Admin {SUPPORT_ADMIN} sẽ bàn giao tool & hướng dẫn kích hoạt ngay sau khi đặt.</i>"
        )
        await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(kb))

    elif data.startswith("rent_confirm|"):
        code = data.split("|", 1)[1]
        item = next((x for x in TOOL_RENT_ITEMS if x["code"] == code), None)
        if not item:
            await safe_edit_or_send(
                update,
                context,
                "❌ Không tìm thấy gói thuê tool này!",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Quay lại", callback_data="rent_tool")]]),
            )
            return
        balance = get_user_balance(user_id)
        price = item["price"]
        if balance >= price:
            after_txt = f"💳 Số dư sau thanh toán: <b>{fmt_vnd(balance - price)}</b>"
            kb = [
                [InlineKeyboardButton("✅ Xác nhận thuê", callback_data=f"rent_buy|{code}")],
                [InlineKeyboardButton("🔙 Quay lại", callback_data="rent_tool")],
            ]
        else:
            need = price - balance
            after_txt = f"⚠️ Thiếu <b>{fmt_vnd(need)}</b> — vui lòng nạp thêm tiền."
            kb = [
                [InlineKeyboardButton("💵 Nạp tiền ngay", callback_data="recharge")],
                [InlineKeyboardButton("🔙 Quay lại", callback_data="rent_tool")],
            ]
        text = (
            f"🧰 <b>XÁC NHẬN THUÊ TOOL</b>\n\n"
            f"<blockquote>"
            f"📌 <b>Gói:</b> {html.escape(item['name'])}\n"
            f"⏳ <b>Thời hạn:</b> {html.escape(item['duration'])}\n"
            f"💵 <b>Giá thuê:</b> <b>{fmt_vnd(price)}</b>\n"
            f"👛 <b>Số dư hiện tại:</b> {fmt_vnd(balance)}\n"
            f"{after_txt}"
            f"</blockquote>"
        )
        await safe_edit_or_send(update, context, text, InlineKeyboardMarkup(kb))

    elif data.startswith("rent_buy|"):
        code = data.split("|", 1)[1]
        item = next((x for x in TOOL_RENT_ITEMS if x["code"] == code), None)
        if not item:
            await safe_edit_or_send(
                update,
                context,
                "❌ Không tìm thấy gói thuê tool này!",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Quay lại", callback_data="rent_tool")]]),
            )
            return
        price = item["price"]
        with get_db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)).fetchone()
            cur_bal = int(row["balance"]) if row else 0
            if cur_bal < price:
                conn.execute("ROLLBACK")
                await safe_edit_or_send(
                    update,
                    context,
                    f"⚠️ Số dư không đủ (còn <b>{fmt_vnd(cur_bal)}</b>, cần <b>{fmt_vnd(price)}</b>). Vui lòng nạp thêm tiền!",
                    InlineKeyboardMarkup([
                        [InlineKeyboardButton("💵 Nạp tiền", callback_data="recharge")],
                        [InlineKeyboardButton("🔙 Quay lại", callback_data="rent_tool")],
                    ]),
                )
                return
            conn.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (price, user_id))
            conn.execute(
                "INSERT INTO transactions (user_id, amount, tx_type, note) VALUES (?, ?, 'RENT_TOOL', ?)",
                (user_id, -price, f"Thuê {item['name']} ({item['duration']})"),
            )
            conn.commit()
            new_bal = cur_bal - price

        u_name = html.escape(user.full_name or "Khách")
        u_handle = f"@{user.username}" if user.username else "(chưa có username)"
        admin_alert = (
            f"🧰 <b>ĐƠN THUÊ TOOL MỚI!</b>\n\n"
            f"<blockquote>"
            f"👤 <b>Khách:</b> {u_name} ({html.escape(u_handle)})\n"
            f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
            f"📌 <b>Gói:</b> {html.escape(item['name'])} ({html.escape(item['duration'])})\n"
            f"💵 <b>Đã thu:</b> <b>{fmt_vnd(price)}</b>"
            f"</blockquote>\n"
            f"<i>Vui lòng liên hệ khách để bàn giao key / kích hoạt tool.</i>"
        )
        admin_rent_kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Đã giao tool cho khách", callback_data=f"rent_done|{user_id}|{code}")]
        ])
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=admin_alert,
                    parse_mode="HTML",
                    reply_markup=admin_rent_kb,
                )
            except Exception:
                pass

        done_text = (
            f"✅ <b>ĐẶT THUÊ TOOL THÀNH CÔNG!</b>\n\n"
            f"<blockquote>"
            f"📌 <b>Gói:</b> {html.escape(item['name'])}\n"
            f"⏳ <b>Thời hạn:</b> {html.escape(item['duration'])}\n"
            f"💵 <b>Đã thanh toán:</b> {fmt_vnd(price)}\n"
            f"👛 <b>Số dư còn lại:</b> {fmt_vnd(new_bal)}"
            f"</blockquote>\n\n"
            f"📩 Admin <b>{SUPPORT_ADMIN}</b> (Zalo: <code>{SUPPORT_ZALO}</code>) đã nhận được đơn và sẽ bàn giao tool sớm nhất cho bạn."
        )
        await safe_edit_or_send(
            update,
            context,
            done_text,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("💬 Liên hệ Admin", callback_data="support")],
                [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
            ]),
        )

    elif data.startswith("rent_done|"):
        if user_id not in ADMIN_IDS:
            return
        parts = data.split("|", 2)
        if len(parts) < 3:
            return
        try:
            target_uid = int(parts[1])
        except ValueError:
            return
        code = parts[2]
        item = next((x for x in TOOL_RENT_ITEMS if x["code"] == code), None)
        item_name = item["name"] if item else "Tool"
        item_dur = item["duration"] if item else ""
        try:
            await context.bot.send_message(
                chat_id=target_uid,
                text=(
                    f"✅ <b>ĐƠN THUÊ TOOL ĐÃ ĐƯỢC BÀN GIAO!</b>\n\n"
                    f"📌 <b>Gói:</b> {html.escape(item_name)}"
                    + (f" ({html.escape(item_dur)})" if item_dur else "")
                    + f"\n<i>Cảm ơn bạn đã tin tưởng shop! Nếu hài lòng hãy để lại 1 đánh giá nhé.</i>"
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("⭐ Đánh giá dịch vụ", callback_data="fb_new")],
                    [InlineKeyboardButton("🏠 Trang chủ", callback_data="home")],
                ]),
            )
        except Exception as e:
            logger.warning(f"Không báo được cho khách {target_uid}: {e}")
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception:
            pass
        await query.message.reply_text(
            f"✅ Đã đánh dấu <b>đã giao {html.escape(item_name)}</b> cho khách <code>{target_uid}</code>.",
            parse_mode="HTML",
        )

    elif data == "reg_fb":
        context.user_data["awaiting_reg_api"] = True
        context.user_data["awaiting_reg_qty"] = False
        context.user_data.pop("reg_api_key", None)
        text = (
            f"🧑‍💻 <b>DỊCH VỤ REG ACC FACEBOOK THUÊ</b>\n\n"
            f"<blockquote>"
            f"🏷 <b>Đơn giá:</b> <b>{fmt_vnd(REG_FB_PRICE)}</b> / acc\n"
            f"📦 <b>Số lượng tối thiểu:</b> <b>{REG_FB_MIN_QTY} acc</b>\n"
            f"⏳ <b>Thời gian chờ:</b> 24–48 tiếng kể từ khi tạo đơn"
            f"</blockquote>\n\n"
            f"<b>Bước 1/2:</b> Vui lòng gửi <b>API key của <code>autosms.site</code></b> của bạn:"
        )
        await safe_edit_or_send(
            update,
            context,
            text,
            InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("🔙 Thuê dịch vụ", callback_data="services_menu"),
                        InlineKeyboardButton("❌ Huỷ", callback_data="reg_cancel_input"),
                    ]
                ]
            ),
        )

    elif data == "reg_cancel_input":
        context.user_data["awaiting_reg_qty"] = False
        context.user_data.pop("awaiting_reg_api", None)
        context.user_data.pop("reg_api_key", None)
        await safe_edit_or_send(
            update, context, home_text(user.first_name, user_id), home_keyboard(user_id)
        )

    elif data.startswith("reg_confirm|"):
        try:
            qty = int(data.split("|", 1)[1])
        except ValueError:
            qty = 0
        if qty < REG_FB_MIN_QTY:
            await query.answer(f"Số lượng tối thiểu là {REG_FB_MIN_QTY} acc!", show_alert=True)
            return

        total_price = qty * REG_FB_PRICE
        conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.cursor()
            cur.execute("BEGIN IMMEDIATE")
            bal_row = cur.execute(
                "SELECT balance FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            cur_bal = int(bal_row["balance"]) if bal_row else 0
            if cur_bal < total_price:
                cur.execute("ROLLBACK")
                missing = total_price - cur_bal
                await safe_edit_or_send(
                    update,
                    context,
                    f"❌ <b>SỐ DƯ KHÔNG ĐỦ</b>\n\n"
                    f"<blockquote>"
                    f"📦 Số lượng: <b>{qty} acc</b>\n"
                    f"🏷 Tổng tiền: <b>{fmt_vnd(total_price)}</b>\n"
                    f"💰 Số dư hiện tại: <b>{fmt_vnd(cur_bal)}</b>\n"
                    f"📉 Còn thiếu: <b>{fmt_vnd(missing)}</b>"
                    f"</blockquote>",
                    InlineKeyboardMarkup(
                        [
                            [
                                InlineKeyboardButton(
                                    f"💵 Nạp nhanh {fmt_vnd(missing)}",
                                    callback_data=f"qr_amt|{missing}",
                                )
                            ],
                            [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                        ]
                    ),
                )
                return

            cur.execute(
                "UPDATE users SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
                (total_price, user_id, total_price),
            )
            cur.execute(
                "INSERT INTO transactions (user_id, amount, tx_type, note) VALUES (?, ?, 'REG_FB', ?)",
                (user_id, -total_price, f"Đặt reg FB thuê x{qty}"),
            )
            cur.execute(
                """
                INSERT INTO reg_orders (user_id, full_name, qty, unit_price, total_price, status)
                VALUES (?, ?, ?, ?, ?, 'PENDING')
                """,
                (user_id, user.full_name or "", qty, REG_FB_PRICE, total_price),
            )
            reg_id = cur.lastrowid
            new_bal = cur_bal - total_price
            cur.execute("COMMIT")
        except Exception as e:
            logger.error(f"Lỗi tạo đơn reg FB: {e}")
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            await safe_edit_or_send(
                update,
                context,
                "⚠️ Có lỗi khi đặt đơn, chưa trừ tiền. Vui lòng thử lại!",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Trang chủ", callback_data="home")]]),
            )
            return
        finally:
            conn.close()

        await safe_edit_or_send(
            update,
            context,
            f"✅ <b>ĐẶT ĐƠN REG FB THUÊ THÀNH CÔNG (#{reg_id})</b>\n\n"
            f"<blockquote>"
            f"📦 <b>Số lượng:</b> {qty} acc\n"
            f"🏷 <b>Đơn giá:</b> {fmt_vnd(REG_FB_PRICE)}/acc\n"
            f"💸 <b>Đã thanh toán:</b> {fmt_vnd(total_price)}\n"
            f"💰 <b>Số dư còn lại:</b> {fmt_vnd(new_bal)}\n"
            f"📌 <b>Trạng thái:</b> ⏳ Đang chờ xử lý"
            f"</blockquote>\n\n"
            f"<i>Admin đã nhận được đơn và sẽ xử lý sớm nhất.</i>",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Trang chủ", callback_data="home")]]),
        )

        admin_msg = (
            f"🧑‍💻 <b>ĐƠN REG ACC FACEBOOK THUÊ #{reg_id}</b>\n\n"
            f"<blockquote>"
            f"📦 <b>Số lượng:</b> <b>{qty} acc</b>\n"
            f"💰 <b>Tổng tiền:</b> <b>{fmt_vnd(total_price)}</b> ({fmt_vnd(REG_FB_PRICE)}/acc)\n"
            f"👤 <b>Tên user:</b> {html.escape(user.full_name or 'Người dùng')}\n"
            f"🆔 <b>ID user:</b> <code>{user_id}</code>\n"
            f"📌 <b>Trạng thái:</b> ⏳ Đang chờ xử lý"
            f"</blockquote>"
        )
        admin_kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("📤 Gửi file trả đơn", callback_data=f"reg_deliver|{reg_id}"),
                ],
                [
                    InlineKeyboardButton("✅ Hoàn thành", callback_data=f"reg_done|{reg_id}"),
                    InlineKeyboardButton("❌ Huỷ & Hoàn tiền", callback_data=f"reg_cancel|{reg_id}"),
                ],
            ]
        )
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=admin_msg,
                    parse_mode="HTML",
                    reply_markup=admin_kb,
                )
            except Exception as e:
                logger.warning(f"Không gửi được thông báo đơn reg #{reg_id} cho admin {admin_id}: {e}")

    elif data.startswith("reg_deliver|"):
        if user_id not in ADMIN_IDS:
            return
        reg_id = int(data.split("|", 1)[1])
        with get_db() as conn:
            row = conn.execute("SELECT * FROM reg_orders WHERE id = ?", (reg_id,)).fetchone()
        if not row:
            await query.answer("Không tìm thấy đơn này!", show_alert=True)
            return
        if row["status"] != "PENDING":
            await query.answer(f"Đơn #{reg_id} đã được xử lý ({row['status']}).", show_alert=True)
            return

        context.user_data["delivering_reg_id"] = reg_id
        await context.bot.send_message(
            chat_id=user_id,
            text=(
                f"📤 <b>TRẢ ĐƠN REG FB THUÊ #{reg_id}</b>\n\n"
                f"<blockquote>"
                f"📦 <b>Số lượng:</b> {row['qty']} acc\n"
                f"👤 <b>Khách:</b> {html.escape(row['full_name'] or 'Người dùng')} (<code>{row['user_id']}</code>)"
                f"</blockquote>\n\n"
                f"👉 <i>Hãy gửi file <b>.txt</b> (hoặc file tài liệu bất kỳ) chứa list acc vào đây.\n"
                f"Bot sẽ tự chuyển thẳng file đó cho khách và đánh dấu <b>Hoàn thành</b>!</i>"
            ),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("❌ Huỷ trả đơn", callback_data="reg_deliver_cancel")]]
            ),
        )

    elif data == "reg_deliver_cancel":
        if user_id not in ADMIN_IDS:
            return
        context.user_data.pop("delivering_reg_id", None)
        await safe_edit_or_send(
            update,
            context,
            "Đã huỷ chế độ gửi file trả đơn.",
            InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Trang chủ", callback_data="home")]]),
        )

    elif data.startswith("reg_done|"):
        if user_id not in ADMIN_IDS:
            return
        reg_id = int(data.split("|", 1)[1])
        with get_db() as conn:
            row = conn.execute("SELECT * FROM reg_orders WHERE id = ?", (reg_id,)).fetchone()
            if not row or row["status"] != "PENDING":
                await query.answer("Đơn này đã được xử lý trước đó!", show_alert=True)
                return
            conn.execute("UPDATE reg_orders SET status = 'DONE' WHERE id = ?", (reg_id,))

        await safe_edit_or_send(
            update,
            context,
            f"✅ <b>ĐƠN REG FB THUÊ #{reg_id} — HOÀN THÀNH</b>\n\n"
            f"<blockquote>"
            f"📦 <b>Số lượng:</b> {row['qty']} acc\n"
            f"👤 <b>Tên user:</b> {html.escape(row['full_name'] or 'Người dùng')}\n"
            f"🆔 <b>ID user:</b> <code>{row['user_id']}</code>\n"
            f"📌 <b>Trạng thái:</b> ✅ Đã hoàn thành"
            f"</blockquote>",
        )
        try:
            await context.bot.send_message(
                chat_id=int(row["user_id"]),
                text=(
                    f"🎉 <b>Đơn Reg FB thuê #{reg_id} ({row['qty']} acc) đã hoàn thành!</b>\n"
                    f"Liên hệ {html.escape(SUPPORT_ADMIN)} (Zalo <code>{SUPPORT_ZALO}</code>) để nhận hàng nếu chưa thấy tin nhắn."
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass

    elif data.startswith("reg_cancel|"):
        if user_id not in ADMIN_IDS:
            return
        reg_id = int(data.split("|", 1)[1])
        with get_db() as conn:
            row = conn.execute("SELECT * FROM reg_orders WHERE id = ?", (reg_id,)).fetchone()
            if not row or row["status"] != "PENDING":
                await query.answer("Đơn này đã được xử lý trước đó!", show_alert=True)
                return
            conn.execute("UPDATE reg_orders SET status = 'CANCELLED' WHERE id = ?", (reg_id,))

        target_uid = int(row["user_id"])
        refund_amt = int(row["total_price"])
        update_user_balance(
            target_uid,
            refund_amt,
            tx_type="REG_REFUND",
            tx_ref=f"REG_REFUND_{reg_id}",
            note=f"Hoàn tiền đơn reg FB #{reg_id}",
        )
        new_bal = get_user_balance(target_uid)

        await safe_edit_or_send(
            update,
            context,
            f"❌ <b>ĐƠN REG FB THUÊ #{reg_id} — ĐÃ HUỶ & HOÀN TIỀN</b>\n\n"
            f"<blockquote>"
            f"📦 <b>Số lượng:</b> {row['qty']} acc\n"
            f"👤 <b>Tên user:</b> {html.escape(row['full_name'] or 'Người dùng')}\n"
            f"🆔 <b>ID user:</b> <code>{target_uid}</code>\n"
            f"💸 <b>Đã hoàn:</b> +{fmt_vnd(refund_amt)}\n"
            f"📌 <b>Trạng thái:</b> ❌ Đã huỷ"
            f"</blockquote>",
        )
        try:
            await context.bot.send_message(
                chat_id=target_uid,
                text=(
                    f"❌ <b>Đơn Reg FB thuê #{reg_id} ({row['qty']} acc) đã được huỷ.</b>\n"
                    f"💸 Đã hoàn lại: <b>+{fmt_vnd(refund_amt)}</b>\n"
                    f"💳 Số dư mới: <b>{fmt_vnd(new_bal)}</b>"
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass

    elif data == "admin_sold":
        if user_id not in ADMIN_IDS:
            return
        with get_db() as conn:
            rows = conn.execute(
                """
                SELECT id, user_id, product_name, account_info, price, created_at
                FROM orders
                ORDER BY id DESC LIMIT 15
                """
            ).fetchall()
        if not rows:
            text = "📦 <b>CHƯA CÓ TÀI KHOẢN NÀO ĐÃ BÁN</b>"
        else:
            lines = ["📦 <b>15 TÀI KHOẢN ĐÃ BÁN GẦN NHẤT</b>\n"]
            for r in rows:
                short_name = r["product_name"][:28]
                lines.append(
                    f"• <b>#{r['id']}</b> — {html.escape(short_name)} ({fmt_vnd(r['price'])})\n"
                    f"  └ Khách: <code>{r['user_id']}</code> | <i>{r['created_at']}</i>\n"
                    f"  └ <code>{html.escape(r['account_info'])}</code>"
                )
            lines.append("\n<i>Chạm vào dòng acc để copy & đối chiếu xoá khỏi danhsach.txt.</i>")
            text = "\n".join(lines)
        await safe_edit_or_send(
            update,
            context,
            text,
            InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("🔄 Làm mới", callback_data="admin_sold"),
                        InlineKeyboardButton("🛠 Quản trị", callback_data="admin_panel"),
                    ],
                    [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                ]
            ),
        )

    elif data == "admin_panel":
        if user_id not in ADMIN_IDS:
            return
        with get_db() as conn:
            total_users = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            avail_acc = conn.execute(
                "SELECT COUNT(*) AS c FROM accounts WHERE status = 'AVAILABLE'"
            ).fetchone()["c"]
            sold_acc = conn.execute(
                "SELECT COUNT(*) AS c FROM accounts WHERE status = 'SOLD'"
            ).fetchone()["c"]
            revenue = conn.execute(
                "SELECT COALESCE(SUM(price), 0) AS s FROM orders"
            ).fetchone()["s"]
            pending_bills = conn.execute(
                "SELECT COUNT(*) AS c FROM deposit_requests WHERE status = 'PENDING'"
            ).fetchone()["c"]
            pending_regs = conn.execute(
                "SELECT COUNT(*) AS c FROM reg_orders WHERE status = 'PENDING'"
            ).fetchone()["c"]

        text = (
            f"🛠 <b>BẢNG QUẢN TRỊ ADMIN</b>\n\n"
            f"<blockquote>"
            f"👥 Tổng thành viên: <b>{total_users}</b>\n"
            f"📦 Tài khoản còn kho: <b>{avail_acc}</b>\n"
            f"✅ Tài khoản đã bán: <b>{sold_acc}</b>\n"
            f"💰 Doanh thu đơn hàng: <b>{fmt_vnd(revenue)}</b>\n"
            f"🧾 Bill chờ duyệt: <b>{pending_bills}</b>\n"
            f"🧑‍💻 Đơn Reg FB chờ xử lý: <b>{pending_regs}</b>"
            f"</blockquote>\n\n"
            f"<b>Các lệnh nhanh:</b>\n"
            f"• <code>/themacc Tên SP | Thông tin acc</code>\n"
            f"• <code>/import</code> — Nhập từ file <code>danhsach.txt</code>\n"
            f"• <code>/setgia STT | Giá</code> — Đổi giá nhanh (vd: <code>/setgia 5 | 1500</code>)\n"
            f"• <code>/xoasp STT</code> — Xoá cả 1 mục sản phẩm khỏi kho\n"
            f"• <code>/cong [user_id] [số_tiền]</code>\n"
            f"• <code>/loctrung</code> — Xoá acc bị thêm trùng trong kho\n"
            f"• <code>/xemkho</code> — Xem ID từng acc trong kho\n"
            f"• <code>/xoaacc [id]</code> — Xoá 1 acc theo ID\n"
            f"• <code>/duyet [mã_bill] [số_tiền]</code> — Duyệt bill tay\n"
            f"• <code>/tru [user_id] [số_tiền]</code> — Trừ tiền user\n"
            f"• <code>/daban</code> — Xem lại 15 acc đã bán gần nhất\n"
            f"• <code>/trareg [mã_đơn]</code> — Gửi file trả đơn Reg FB cho khách\n"
            f"• <code>/tb [nội_dung]</code> — Gửi thông báo chủ động tới toàn bộ khách\n"
            f"• <code>/taoma CODE | GIẢM | LƯỢT | ĐTT</code> — Tạo mã giảm (ĐTT mặc định 5k)\n"
            f"• <code>/dsvoucher</code> — Xem danh sách mã giảm giá\n"
            f"• <code>/xoama CODE</code> — Xoá mã giảm giá\n"
            f"• <code>/setvideo</code> — Gửi video hướng dẫn đăng nhập cho khách\n"
            f"• <code>/xoavideo</code> — Xoá video hướng dẫn đăng nhập\n"
            f"• <code>/thongke</code> — Báo cáo doanh thu, top SP & top khách\n"
            f"• <code>/checkkho</code> — Quét live/die acc FB trong kho ngay (tự quét 30p/lần)\n"
            f"• <code>/themgame Tên SP | TTTK</code> — Thêm acc game có ảnh xem trước\n"
            f"• <i>Hoặc gửi thẳng file <code>.txt</code> vào chat để nhập kho (khỏi sửa GitHub)</i>"
        )
        await safe_edit_or_send(
            update,
            context,
            text,
            InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("📊 Thống kê", callback_data="admin_stats"),
                        InlineKeyboardButton("📦 Acc đã bán", callback_data="admin_sold"),
                    ],
                    [InlineKeyboardButton("🔄 Làm mới", callback_data="admin_panel")],
                    [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                ]
            ),
        )


# ----------------- ADMIN COMMANDS ----------------- #
def import_accounts_from_text(text_content: str, allow_sold: bool = False) -> tuple:
    """
    Nhập tài khoản từ văn bản:
    - Tự xoá nhãn thừa ('TÀI KHOẢN:', 'MẬT KHẨU:', '2FA:').
    - Mặc định (allow_sold=False): chống trùng cả AVAILABLE, SOLD và lịch sử orders.
    - Khi allow_sold=True (/readd hoặc /themacc force): chỉ chống trùng với acc đang AVAILABLE,
      cho phép nhập lại acc đã từng bán (vd: acc admin mua để test).
    """
    added = 0
    skipped = 0
    added_by_product = {}
    with get_db() as conn:
        cursor = conn.cursor()
        existing_keys = set()
        if allow_sold:
            for r in cursor.execute("SELECT account_info FROM accounts WHERE status = 'AVAILABLE'").fetchall():
                existing_keys.add(canonical_account_key(r["account_info"]))
        else:
            for r in cursor.execute("SELECT account_info FROM accounts").fetchall():
                existing_keys.add(canonical_account_key(r["account_info"]))
            for r in cursor.execute("SELECT account_info FROM orders").fetchall():
                existing_keys.add(canonical_account_key(r["account_info"]))

        for line in text_content.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "|" not in line:
                continue
            product_name, raw_info = line.split("|", 1)
            p_name = product_name.strip()
            a_info = clean_account_info(raw_info)
            if not p_name or not a_info:
                continue
            c_key = canonical_account_key(a_info)
            if c_key in existing_keys:
                skipped += 1
                continue
            cursor.execute(
                "INSERT INTO accounts (product_name, account_info, status) VALUES (?, ?, 'AVAILABLE')",
                (p_name, a_info),
            )
            existing_keys.add(c_key)
            added += 1
            added_by_product[p_name] = added_by_product.get(p_name, 0) + 1
    return added, skipped, added_by_product


async def admin_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin chủ động gửi thông báo tới toàn bộ user: /tb <nội dung> (không tự spam khi nhập acc)."""
    if update.effective_user.id not in ADMIN_IDS:
        return
    msg = update.effective_message
    content = " ".join(context.args).strip() if context.args else ""
    if not content:
        await msg.reply_text(
            "❌ Sai cú pháp! Dùng:\n"
            "<code>/tb Nội dung thông báo cần gửi cho toàn bộ khách</code>\n\n"
            "<i>Ví dụ: <code>/tb Shop vừa về thêm 20 acc FB mới + giảm giá hôm nay!</code></i>",
            parse_mode="HTML",
        )
        return

    with get_db() as conn:
        users_list = [
            (int(r["user_id"]), (r["full_name"] or "").strip())
            for r in conn.execute("SELECT user_id, full_name FROM users").fetchall()
            if int(r["user_id"]) not in set(ADMIN_IDS)
        ]

    if not users_list:
        await msg.reply_text("⚠️ Chưa có user nào trong hệ thống để gửi thông báo.")
        return

    status_msg = await msg.reply_text(
        f"⏳ Đang gửi thông báo tới <b>{len(users_list)}</b> khách...",
        parse_mode="HTML",
    )

    text_out = (
        f"📢 <b>THÔNG BÁO TỪ SHOP</b>\n\n"
        f"<blockquote>{html.escape(content)}</blockquote>"
    )
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🛒 Mua ngay", callback_data="buy_menu"),
                InlineKeyboardButton("📦 Kho hàng", callback_data="stock"),
            ]
        ]
    )

    sent_ok = 0
    failed_users = []
    for uid, fname in users_list:
        try:
            await context.bot.send_message(
                chat_id=uid,
                text=text_out,
                parse_mode="HTML",
                reply_markup=kb,
            )
            sent_ok += 1
        except Exception:
            failed_users.append((uid, fname or "Chưa lưu tên"))
        await asyncio.sleep(0.05)

    report = (
        f"✅ <b>Đã gửi thông báo xong!</b>\n"
        f"📨 Thành công: <b>{sent_ok}/{len(users_list)}</b> khách\n"
        f"🚫 Không gửi được (chặn bot / lỗi): <b>{len(failed_users)}</b>"
    )
    # Lưu lại danh sách user chặn bot để Admin xem bất kỳ lúc nào bằng /chanbot
    try:
        saved_blocked = [{"id": u, "name": fn} for u, fn in failed_users]
        set_setting("last_blocked_users", json.dumps(saved_blocked, ensure_ascii=False))
        set_setting("last_blocked_at", datetime.now(_VN_TZ).strftime("%H:%M:%S • %d/%m/%Y"))
    except Exception as e:
        logger.warning(f"Không lưu được last_blocked_users: {e}")

    if failed_users:
        fail_lines = [
            f"• {html.escape(fn[:30])} (<code>{u}</code>)"
            for u, fn in failed_users[:30]
        ]
        if len(failed_users) > 30:
            fail_lines.append(f"<i>...và {len(failed_users) - 30} người khác.</i>")
        report += "\n\n<blockquote>" + "\n".join(fail_lines) + "</blockquote>"
        report += "\n<i>Gõ <code>/chanbot</code> để xem lại danh sách này bất kỳ lúc nào.</i>"

    await status_msg.edit_text(report, parse_mode="HTML")


async def admin_view_blocked_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Chỉ Admin: xem danh sách user chặn bot / gửi lỗi từ lần /tb gần nhất."""
    if update.effective_user.id not in ADMIN_IDS:
        return
    raw = get_setting("last_blocked_users")
    checked_at = get_setting("last_blocked_at") or "chưa rõ thời gian"
    if not raw:
        await update.message.reply_text(
            "ℹ️ Chưa có dữ liệu quét người chặn bot.\n"
            "<i>Hãy gửi 1 lần <code>/tb Nội dung</code> — bot sẽ tự lưu danh sách để bạn xem lại bằng <code>/chanbot</code>.</i>",
            parse_mode="HTML",
        )
        return
    try:
        items = json.loads(raw)
        if not isinstance(items, list):
            items = []
    except Exception:
        items = []

    if not items:
        await update.message.reply_text(
            f"✅ Lần gửi thông báo gần nhất (<b>{html.escape(checked_at)}</b>) <b>không có ai chặn bot!</b>",
            parse_mode="HTML",
        )
        return

    lines = [
        f"🚫 <b>DANH SÁCH CHẶN BOT / GỬI LỖI ({len(items)} người)</b>",
        f"🕒 Cập nhật lần <code>/tb</code> gần nhất: <i>{html.escape(checked_at)} (giờ VN)</i>\n",
        "<blockquote>",
    ]
    for idx, it in enumerate(items[:40], start=1):
        uid = it.get("id", "")
        name = (it.get("name") or "Chưa lưu tên").strip()
        lines.append(f"{idx}. {html.escape(name[:30])} (<code>{uid}</code>)")
    if len(items) > 40:
        lines.append(f"<i>...và {len(items) - 40} người khác.</i>")
    lines.append("</blockquote>")
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def admin_import_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    try:
        with open("danhsach.txt", "r", encoding="utf-8") as f:
            text_content = f.read()

        added, skipped, _ = import_accounts_from_text(text_content)
        await update.message.reply_text(
            f"✅ <b>Import từ <code>danhsach.txt</code> hoàn tất!</b>\n"
            f"➕ Đã thêm mới: <b>{added}</b> tài khoản\n"
            f"⏭ Tự bỏ qua (trùng / đã bán): <b>{skipped}</b>",
            parse_mode="HTML",
        )
    except FileNotFoundError:
        await update.message.reply_text(
            "❌ Không tìm thấy tệp <code>danhsach.txt</code>!", parse_mode="HTML"
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Lỗi: <code>{html.escape(str(e))}</code>", parse_mode="HTML")


async def admin_add_account(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return

    raw_msg = (update.message.text or "").strip()
    first_line = raw_msg.splitlines()[0].strip() if raw_msg else ""
    allow_sold = bool(
        re.match(r"^/(?:readd|themaccforce|themacc_force)(?:@\w+)?\b", first_line, flags=re.IGNORECASE)
        or re.match(r"^/themacc(?:@\w+)?\s+force\b", first_line, flags=re.IGNORECASE)
    )

    # Giữ nguyên xuống dòng từ tin nhắn gốc, tách tiền tố lệnh trên từng dòng nếu có
    cleaned_lines = []
    for line in raw_msg.splitlines():
        s = line.strip()
        if not s:
            continue
        s = re.sub(
            r"^/(?:themaccforce|themacc_force|readd|themacc)(?:@\w+)?(?:\s+force\b)?\s*",
            "",
            s,
            flags=re.IGNORECASE,
        ).strip()
        if s and "|" in s:
            cleaned_lines.append(s)

    if not cleaned_lines:
        await update.message.reply_text(
            "❌ Sai cú pháp! Dùng 1 hoặc nhiều dòng:\n"
            "<code>/themacc Tên sản phẩm | Thông_tin_acc</code>\n\n"
            "💡 <i>Có thể dán nhiều dòng cùng lúc ngay sau <code>/themacc</code> (tự lọc trùng cả đã bán).</i>\n"
            "♻️ <i>Muốn nhập lại acc đã bán (vd: acc mua test): dùng <code>/readd</code> hoặc <code>/themacc force</code>.</i>",
            parse_mode="HTML",
        )
        return

    # Trường hợp thêm 1 tài khoản duy nhất (giữ phản hồi chi tiết như cũ)
    if len(cleaned_lines) == 1:
        product_name, raw_info = cleaned_lines[0].split("|", 1)
        product_name = product_name.strip()
        account_info = clean_account_info(raw_info)
        if not product_name or not account_info:
            await update.message.reply_text("❌ Tên sản phẩm và thông tin acc không được để trống!")
            return

        c_key = canonical_account_key(account_info)
        with get_db() as conn:
            if allow_sold:
                rows = conn.execute("SELECT status, account_info FROM accounts WHERE status = 'AVAILABLE'").fetchall()
            else:
                rows = conn.execute("SELECT status, account_info FROM accounts").fetchall()
            for r in rows:
                if canonical_account_key(r["account_info"]) == c_key:
                    await update.message.reply_text(
                        f"⚠️ <b>Tài khoản đã tồn tại trong kho ({r['status']})!</b>\n"
                        f"Không thêm để tránh trùng / thất thoát acc: <code>{html.escape(c_key)}</code>",
                        parse_mode="HTML",
                    )
                    return
            if not allow_sold:
                for r in conn.execute("SELECT account_info FROM orders").fetchall():
                    if canonical_account_key(r["account_info"]) == c_key:
                        await update.message.reply_text(
                            f"⚠️ <b>Tài khoản đã từng bán (trong lịch sử đơn)!</b>\n"
                            f"Nếu đây là acc bạn mua test và muốn nạp lại kho, dùng: <code>/readd</code> hoặc <code>/themacc force</code>\n"
                            f"Mã: <code>{html.escape(c_key)}</code>",
                            parse_mode="HTML",
                        )
                        return
            conn.execute(
                "INSERT INTO accounts (product_name, account_info, status) VALUES (?, ?, 'AVAILABLE')",
                (product_name, account_info),
            )

        mode_note = " <i>(nạp lại kho - bỏ qua lịch sử đã bán)</i>" if allow_sold else ""
        await update.message.reply_text(
            f"✅ <b>Thêm tài khoản thành công!</b>{mode_note}\n\n"
            f"📌 <b>Sản phẩm:</b> {html.escape(product_name)}\n"
            f"📋 <b>Thông tin:</b> <code>{html.escape(account_info)}</code>",
            parse_mode="HTML",
        )
        return

    # Trường hợp dán nhiều dòng cùng lúc (import hàng loạt qua chat)
    added, skipped, added_by_product = import_accounts_from_text("\n".join(cleaned_lines), allow_sold=allow_sold)
    detail_lines = [
        f"• <b>{html.escape(p)}</b>: +{cnt} acc"
        for p, cnt in added_by_product.items()
    ]
    detail_text = ("\n" + "\n".join(detail_lines)) if detail_lines else ""
    if allow_sold:
        title = "♻️ <b>Nạp lại acc (cho phép acc đã bán) hoàn tất!</b>"
        skip_label = "Tự bỏ qua (đang có sẵn AVAILABLE)"
    else:
        title = "✅ <b>Import hàng loạt qua chat hoàn tất!</b>"
        skip_label = "Tự bỏ qua (trùng / đã bán)"
    await update.message.reply_text(
        f"{title}\n"
        f"➕ Đã thêm mới: <b>{added}</b> tài khoản\n"
        f"⏭ {skip_label}: <b>{skipped}</b>{detail_text}",
        parse_mode="HTML",
    )


async def admin_set_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Đặt giá sản phẩm theo TÊN hoặc SỐ THỨ TỰ trong kho: /setgia 5 | 1500"""
    if update.effective_user.id not in ADMIN_IDS:
        return
    raw_msg = (update.effective_message.text or "")
    m = re.match(r"^/setgia(?:@\w+)?\s+(.*)$", raw_msg, re.DOTALL | re.IGNORECASE)
    text_input = m.group(1).strip() if m else " ".join(context.args)
    if "|" not in text_input:
        await update.message.reply_text(
            "❌ Sai cú pháp! Dùng 1 trong 2 cách:\n"
            "• Theo số thứ tự (khuyên dùng): <code>/setgia 5 | 1500</code>\n"
            "• Theo tên: <code>/setgia Tên sản phẩm | 1500</code>",
            parse_mode="HTML",
        )
        return
    try:
        target, price_str = text_input.split("|", 1)
        target = target.strip()
        price = parse_vnd_input(price_str)
        if price < 0:
            raise ValueError("Giá phải >= 0")

        display_name = target
        if target.isdigit():
            items = get_grouped_stock()
            idx = int(target)
            if idx < 1 or idx > len(items):
                await update.message.reply_text(
                    f"❌ Không có sản phẩm số <b>{idx}</b> (kho hiện có {len(items)} mục).",
                    parse_mode="HTML",
                )
                return
            display_name = items[idx - 1]["name"]

        p_key = norm_product_key(display_name)
        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO product_prices (product_key, display_name, price)
                VALUES (?, ?, ?)
                ON CONFLICT(product_key) DO UPDATE SET display_name = ?, price = ?
                """,
                (p_key, display_name, price, display_name, price),
            )
        await update.message.reply_text(
            f"✅ Đã cập nhật giá cho <b>{html.escape(display_name)}</b>: <b>{fmt_vnd(price)}</b>",
            parse_mode="HTML",
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Lỗi: <code>{html.escape(str(e))}</code>", parse_mode="HTML")


async def admin_delete_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Xoá toàn bộ tài khoản đang bán (AVAILABLE) của 1 sản phẩm theo STT hoặc TÊN: /xoasp 2"""
    if update.effective_user.id not in ADMIN_IDS:
        return
    raw_msg = (update.effective_message.text or "")
    m = re.match(r"^/xoasp(?:@\w+)?\s+(.*)$", raw_msg, re.DOTALL | re.IGNORECASE)
    target = m.group(1).strip() if m else " ".join(context.args).strip()
    if not target:
        await update.message.reply_text(
            "❌ Sai cú pháp! Dùng:\n"
            "• Theo số thứ tự trong kho: <code>/xoasp 2</code>\n"
            "• Theo tên: <code>/xoasp Tên sản phẩm</code>",
            parse_mode="HTML",
        )
        return

    product_name = target
    if target.isdigit():
        items = get_grouped_stock()
        idx = int(target)
        if idx < 1 or idx > len(items):
            await update.message.reply_text(
                f"❌ Không có sản phẩm số <b>{idx}</b> (kho hiện có {len(items)} mục).",
                parse_mode="HTML",
            )
            return
        product_name = items[idx - 1]["name"]

    target_norm = norm_product_key(product_name)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, product_name FROM accounts WHERE status = 'AVAILABLE'"
        ).fetchall()
        ids_to_del = [r["id"] for r in rows if norm_product_key(r["product_name"]) == target_norm]
        if not ids_to_del:
            await update.message.reply_text(
                f"❌ Không tìm thấy tài khoản nào đang bán thuộc <b>{html.escape(product_name)}</b>.",
                parse_mode="HTML",
            )
            return
        conn.executemany("DELETE FROM accounts WHERE id = ?", [(i,) for i in ids_to_del])
    await update.message.reply_text(
        f"🗑 Đã xoá <b>{len(ids_to_del)}</b> tài khoản đang bán của mục:\n"
        f"<b>{html.escape(product_name)}</b>",
        parse_mode="HTML",
    )


async def admin_add_money(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    try:
        if len(context.args) < 2:
            await update.message.reply_text(
                "❌ Sai cú pháp! Dùng: <code>/cong [user_id] [số_tiền]</code>",
                parse_mode="HTML",
            )
            return

        target_user_id = int(context.args[0])
        amount = int(context.args[1])

        update_user_balance(
            target_user_id,
            amount,
            tx_type="ADMIN",
            note=f"Admin {update.effective_user.id}",
        )
        new_balance = get_user_balance(target_user_id)
        sign = "+" if amount >= 0 else ""

        await update.message.reply_text(
            f"✅ <b>Cập nhật số dư thành công!</b>\n"
            f"👤 User ID: <code>{target_user_id}</code>\n"
            f"💰 Biến động: <b>{sign}{fmt_vnd(amount)}</b>\n"
            f"💳 Số dư mới: <b>{fmt_vnd(new_balance)}</b>",
            parse_mode="HTML",
        )

        try:
            await context.bot.send_message(
                chat_id=target_user_id,
                text=(
                    f"🎉 <b>Số dư tài khoản đã được cập nhật!</b>\n\n"
                    f"💰 Biến động: <b>{sign}{fmt_vnd(amount)}</b>\n"
                    f"💳 Số dư mới: <b>{fmt_vnd(new_balance)}</b>"
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass
    except Exception as e:
        await update.message.reply_text(f"❌ Lỗi: <code>{html.escape(str(e))}</code>", parse_mode="HTML")


async def handle_bill_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    msg = update.effective_message
    if user and user.id in ADMIN_IDS and msg and msg.photo:
        raw_cap = (msg.caption or "").strip()
        # Hỗ trợ 2 cách thêm acc game có ảnh:
        # 1) Gửi ảnh kèm caption: /themgame Tên SP | Thông tin acc
        # 2) Gõ /themgame Tên SP | Thông tin acc trước, rồi gửi ảnh sau
        pending = context.user_data.get("pending_game_acc")
        if raw_cap.lower().startswith("/themgame ") and "|" in raw_cap:
            payload = raw_cap.split(None, 1)[1]
            p_name, a_info = payload.split("|", 1)
            pending = (p_name.strip(), a_info.strip())
        if pending:
            p_name, a_info = pending
            if p_name and a_info:
                photo_file_id = msg.photo[-1].file_id
                with get_db() as conn:
                    cur = conn.execute(
                        "INSERT INTO accounts (product_name, account_info, status, photo_file_id) VALUES (?, ?, 'AVAILABLE', ?)",
                        (p_name, a_info, photo_file_id),
                    )
                    new_id = cur.lastrowid
                context.user_data.pop("pending_game_acc", None)
                await msg.reply_text(
                    f"✅ <b>ĐÃ THÊM ACC GAME CÓ ẢNH (#{new_id})!</b>\n\n"
                    f"<blockquote>"
                    f"🎮 Sản phẩm: <b>{html.escape(p_name)}</b>\n"
                    f"🆔 Mã acc: <code>#{new_id}</code>\n"
                    f"🔒 <i>Khách chỉ xem được ảnh, KHÔNG thấy TTTK trước khi mua.</i>"
                    f"</blockquote>",
                    parse_mode="HTML",
                )
                return

    if not context.user_data.get("awaiting_bill"):
        return
    user = update.effective_user
    msg = update.effective_message
    if not msg or not msg.photo:
        return

    photo_file_id = msg.photo[-1].file_id
    raw_caption = (msg.caption or "").strip()

    # Tự nhận diện số tiền từ caption (ví dụ: "50000", "50.000", "50k")
    amount = 0
    m_k = re.search(r"(\d+(?:[.,]\d+)?)\s*k\b", raw_caption, re.IGNORECASE)
    if m_k:
        amount = int(float(m_k.group(1).replace(",", ".")) * 1000)
    else:
        m_num = re.search(r"(\d[\d.,]{2,})", raw_caption)
        if m_num:
            digits = re.sub(r"[^\d]", "", m_num.group(1))
            if digits:
                amount = int(digits)

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO deposit_requests (user_id, full_name, amount, photo_file_id, caption, status)
            VALUES (?, ?, ?, ?, ?, 'PENDING')
            """,
            (user.id, user.full_name or "", amount, photo_file_id, raw_caption),
        )
        req_id = cursor.lastrowid

    context.user_data["awaiting_bill"] = False

    await msg.reply_text(
        f"✅ <b>Đã nhận bill #{req_id}!</b>\n"
        f"Số tiền ghi nhận: <b>{fmt_vnd(amount) if amount > 0 else 'Chờ Admin kiểm tra'}</b>\n"
        f"<i>Admin sẽ kiểm tra và cộng tiền trong thời gian sớm nhất.</i>",
        parse_mode="HTML",
        reply_markup=home_keyboard(user.id),
    )

    amt_text = fmt_vnd(amount) if amount > 0 else "Chưa rõ (dùng /duyet)"
    admin_caption = (
        f"🧾 <b>BILL CHỜ DUYỆT #{req_id}</b>\n\n"
        f"<blockquote>"
        f"👤 Khách: <b>{html.escape(user.full_name or 'Người dùng')}</b>\n"
        f"🆔 User ID: <code>{user.id}</code>\n"
        f"💰 Số tiền: <b>{amt_text}</b>\n"
        f"📝 Ghi chú: <code>{html.escape(raw_caption or 'Không có')}</code>"
        f"</blockquote>\n"
        f"<i>Nếu cần nhập lại số tiền: <code>/duyet {req_id} [số_tiền]</code></i>"
    )
    admin_kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ Duyệt & Cộng", callback_data=f"approve_bill|{req_id}"),
                InlineKeyboardButton("❌ Từ chối", callback_data=f"reject_bill|{req_id}"),
            ]
        ]
    )
    for admin_id in ADMIN_IDS:
        try:
            await context.bot.send_photo(
                chat_id=admin_id,
                photo=photo_file_id,
                caption=admin_caption,
                parse_mode="HTML",
                reply_markup=admin_kb,
            )
        except Exception as e:
            logger.error(f"Không gửi được bill #{req_id} cho admin {admin_id}: {e}")


async def admin_dedupe_accounts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Lọc trùng thông minh toàn kho theo UID / canonical key:
    - Tự xoá mọi acc trùng nhau dù khác tên SP (V2/V3) hay khác nhãn ('TÀI KHOẢN:').
    - Tự xoá luôn acc đang AVAILABLE nếu UID đó ĐÃ TỪNG BÁN (nằm trong SOLD hoặc orders).
    """
    if update.effective_user.id not in ADMIN_IDS:
        return
    with get_db() as conn:
        sold_keys = set()
        for r in conn.execute("SELECT account_info FROM accounts WHERE status = 'SOLD'").fetchall():
            sold_keys.add(canonical_account_key(r["account_info"]))
        for r in conn.execute("SELECT account_info FROM orders").fetchall():
            sold_keys.add(canonical_account_key(r["account_info"]))

        avail_rows = conn.execute(
            "SELECT id, account_info FROM accounts WHERE status = 'AVAILABLE' ORDER BY id ASC"
        ).fetchall()

        seen_keys = set()
        dup_ids = []
        already_sold_ids = []
        for r in avail_rows:
            ck = canonical_account_key(r["account_info"])
            if ck in sold_keys:
                already_sold_ids.append(r["id"])
            elif ck in seen_keys:
                dup_ids.append(r["id"])
            else:
                seen_keys.add(ck)

        all_del = dup_ids + already_sold_ids
        if all_del:
            conn.executemany("DELETE FROM accounts WHERE id = ?", [(i,) for i in all_del])

    await update.message.reply_text(
        f"✅ <b>ĐÃ LỌC SẠCH KHO THÔNG MINH (THEO UID)!</b>\n\n"
        f"<blockquote>"
        f"🗑 Acc trùng lặp đã xoá: <b>{len(dup_ids)}</b>\n"
        f"🚫 Acc đã bán bị sót lại đã xoá: <b>{len(already_sold_ids)}</b>\n"
        f"📦 Acc sạch còn lại: <b>{len(seen_keys)}</b>"
        f"</blockquote>\n"
        f"<i>(Bot tự so sánh theo UID — trị dứt điểm trùng V2/V3 và khác nhãn 'TÀI KHOẢN:')</i>",
        parse_mode="HTML",
    )


async def admin_list_stock_ids(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, product_name, account_info
            FROM accounts
            WHERE status = 'AVAILABLE'
            ORDER BY id DESC LIMIT 25
            """
        ).fetchall()
    if not rows:
        await update.message.reply_text("📦 Kho đang trống!")
        return
    lines = ["📋 <b>25 TÀI KHOẢN MỚI NHẤT TRONG KHO:</b>\n"]
    for r in rows:
        short_info = (r["account_info"][:45] + "…") if len(r["account_info"]) > 45 else r["account_info"]
        lines.append(
            f"• ID <code>{r['id']}</code> | <b>{html.escape(r['product_name'][:25])}</b>\n"
            f"  └ <code>{html.escape(short_info)}</code>"
        )
    lines.append("\n<i>Dùng <code>/xoaacc [ID]</code> để xoá 1 tài khoản.</i>")
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def admin_delete_account(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    if not context.args:
        await update.message.reply_text(
            "❌ Sai cú pháp! Dùng: <code>/xoaacc [id]</code>\nXem ID bằng lệnh <code>/xemkho</code>.",
            parse_mode="HTML",
        )
        return
    try:
        acc_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ ID phải là số nguyên!")
        return
    with get_db() as conn:
        row = conn.execute(
            "SELECT product_name, status FROM accounts WHERE id = ?", (acc_id,)
        ).fetchone()
        if not row:
            await update.message.reply_text(f"❌ Không tìm thấy tài khoản ID <code>{acc_id}</code>.", parse_mode="HTML")
            return
        conn.execute("DELETE FROM accounts WHERE id = ? AND status = 'AVAILABLE'", (acc_id,))
        deleted = conn.total_changes
    if row["status"] != "AVAILABLE":
        await update.message.reply_text(
            f"⚠️ Tài khoản ID <code>{acc_id}</code> đã bán ({row['status']}), không xoá.",
            parse_mode="HTML",
        )
        return
    await update.message.reply_text(
        f"✅ Đã xoá tài khoản ID <code>{acc_id}</code> ({html.escape(row['product_name'])}).",
        parse_mode="HTML",
    )


async def admin_approve_bill(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    if len(context.args) < 2:
        await update.message.reply_text(
            "❌ Sai cú pháp! Dùng: <code>/duyet [mã_bill] [số_tiền]</code>",
            parse_mode="HTML",
        )
        return
    try:
        req_id = int(context.args[0])
        amount = int(context.args[1].replace(".", "").replace(",", ""))
        if amount <= 0:
            raise ValueError("Số tiền phải > 0")
    except ValueError as e:
        await update.message.reply_text(f"❌ Tham số không hợp lệ: {e}")
        return

    with get_db() as conn:
        req = conn.execute(
            "SELECT * FROM deposit_requests WHERE id = ?", (req_id,)
        ).fetchone()
        if not req:
            await update.message.reply_text(f"❌ Không tìm thấy bill #{req_id}.")
            return
        if req["status"] != "PENDING":
            await update.message.reply_text(f"⚠️ Bill #{req_id} đã được xử lý ({req['status']}).")
            return
        conn.execute(
            "UPDATE deposit_requests SET status = 'APPROVED', amount = ? WHERE id = ?",
            (amount, req_id),
        )

    target_uid = int(req["user_id"])
    update_user_balance(
        target_uid,
        amount,
        tx_type="BILL_MANUAL",
        tx_ref=f"BILL_{req_id}",
        note=f"Admin {update.effective_user.id} duyệt bill #{req_id}",
    )
    new_bal = get_user_balance(target_uid)

    await update.message.reply_text(
        f"✅ <b>Đã duyệt bill #{req_id}</b>\n"
        f"👤 User ID: <code>{target_uid}</code>\n"
        f"💰 Đã cộng: <b>+{fmt_vnd(amount)}</b>\n"
        f"💳 Số dư mới: <b>{fmt_vnd(new_bal)}</b>",
        parse_mode="HTML",
    )
    try:
        await context.bot.send_message(
            chat_id=target_uid,
            text=(
                f"🎉 <b>BILL #{req_id} ĐÃ ĐƯỢC DUYỆT!</b>\n\n"
                f"<blockquote>"
                f"💰 Số tiền cộng: <b>+{fmt_vnd(amount)}</b>\n"
                f"💳 Số dư mới: <b>{fmt_vnd(new_bal)}</b>"
                f"</blockquote>"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass


async def admin_sold_accounts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, user_id, product_name, account_info, price, created_at
            FROM orders
            ORDER BY id DESC LIMIT 15
            """
        ).fetchall()
    if not rows:
        await update.message.reply_text("📦 Chưa có tài khoản nào đã bán.")
        return
    lines = ["📦 <b>15 TÀI KHOẢN ĐÃ BÁN GẦN NHẤT</b>\n"]
    for r in rows:
        short_name = r["product_name"][:28]
        lines.append(
            f"• <b>#{r['id']}</b> — {html.escape(short_name)} ({fmt_vnd(r['price'])})\n"
            f"  └ Khách: <code>{r['user_id']}</code> | <i>{r['created_at']}</i>\n"
            f"  └ <code>{html.escape(r['account_info'])}</code>"
        )
    lines.append("\n<i>Chạm vào dòng acc để copy & đối chiếu xoá khỏi danhsach.txt.</i>")
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def admin_subtract_money(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    if len(context.args) < 2:
        await update.message.reply_text(
            "❌ Sai cú pháp! Dùng: <code>/tru [user_id] [số_tiền]</code>",
            parse_mode="HTML",
        )
        return
    try:
        target_user_id = int(context.args[0])
        amount = abs(int(context.args[1].replace(".", "").replace(",", "")))
        if amount <= 0:
            raise ValueError("Số tiền phải > 0")
    except ValueError as e:
        await update.message.reply_text(f"❌ Tham số không hợp lệ: {e}")
        return

    current_bal = get_user_balance(target_user_id)
    deduct = min(amount, current_bal)  # Không để số dư bị âm
    if deduct <= 0:
        await update.message.reply_text(
            f"⚠️ User <code>{target_user_id}</code> đang có số dư <b>0đ</b>, không thể trừ thêm.",
            parse_mode="HTML",
        )
        return

    update_user_balance(
        target_user_id,
        -deduct,
        tx_type="ADMIN_SUB",
        note=f"Admin {update.effective_user.id} trừ tiền",
    )
    new_balance = get_user_balance(target_user_id)

    extra = (
        f"\n<i>(Khách chỉ còn {fmt_vnd(current_bal)} nên đã trừ tối đa về 0đ.)</i>"
        if deduct < amount
        else ""
    )
    await update.message.reply_text(
        f"✅ <b>Đã trừ tiền thành công!</b>\n"
        f"👤 User ID: <code>{target_user_id}</code>\n"
        f"💸 Đã trừ: <b>-{fmt_vnd(deduct)}</b>\n"
        f"💳 Số dư mới: <b>{fmt_vnd(new_balance)}</b>{extra}",
        parse_mode="HTML",
    )
    try:
        await context.bot.send_message(
            chat_id=target_user_id,
            text=(
                f"ℹ️ <b>Số dư tài khoản đã được Admin điều chỉnh.</b>\n\n"
                f"💸 Đã trừ: <b>-{fmt_vnd(deduct)}</b>\n"
                f"💳 Số dư mới: <b>{fmt_vnd(new_balance)}</b>"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass


async def handle_txt_import(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    - Nếu Admin đang chọn trả đơn Reg FB thuê -> chuyển thẳng file đó cho khách & chốt DONE.
    - Nếu không -> nhập kho tự động từ file .txt (tự bỏ qua acc trùng / đã bán).
    """
    if update.effective_user.id not in ADMIN_IDS:
        return
    msg = update.effective_message
    doc = msg.document if msg else None
    if not doc:
        return

    deliver_reg_id = context.user_data.get("delivering_reg_id")
    if deliver_reg_id:
        with get_db() as conn:
            row = conn.execute(
                "SELECT * FROM reg_orders WHERE id = ?", (deliver_reg_id,)
            ).fetchone()
            if not row:
                context.user_data.pop("delivering_reg_id", None)
                await msg.reply_text(f"❌ Không tìm thấy đơn Reg FB #{deliver_reg_id}.")
                return
            if row["status"] != "PENDING":
                context.user_data.pop("delivering_reg_id", None)
                await msg.reply_text(
                    f"⚠️ Đơn #{deliver_reg_id} đã được xử lý trước đó ({row['status']})."
                )
                return

        target_uid = int(row["user_id"])
        customer_caption = (
            f"🎉 <b>ĐƠN REG FB THUÊ #{deliver_reg_id} ĐÃ HOÀN THÀNH!</b>\n\n"
            f"<blockquote>"
            f"📦 <b>Số lượng:</b> {row['qty']} acc\n"
            f"📌 <b>Trạng thái:</b> ✅ Hoàn thành"
            f"</blockquote>\n\n"
            f"<i>Tài khoản đã được gửi kèm trong tệp phía trên.\n"
            f"Cần hỗ trợ / bảo hành liên hệ {html.escape(SUPPORT_ADMIN)} (Zalo <code>{SUPPORT_ZALO}</code>).</i>"
        )
        try:
            await context.bot.send_document(
                chat_id=target_uid,
                document=doc.file_id,
                caption=customer_caption,
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error(f"Lỗi gửi file trả đơn reg #{deliver_reg_id} cho {target_uid}: {e}")
            await msg.reply_text(
                f"❌ Không gửi được file cho khách <code>{target_uid}</code>: <code>{html.escape(str(e))}</code>",
                parse_mode="HTML",
            )
            return

        with get_db() as conn:
            conn.execute(
                "UPDATE reg_orders SET status = 'DONE' WHERE id = ?", (deliver_reg_id,)
            )
        context.user_data.pop("delivering_reg_id", None)

        await msg.reply_text(
            f"✅ <b>ĐÃ TRẢ ĐƠN REG FB #{deliver_reg_id}!</b>\n"
            f"📄 Tệp: <code>{html.escape(doc.file_name or 'file')}</code>\n"
            f"👤 Khách: {html.escape(row['full_name'] or 'Người dùng')} (<code>{target_uid}</code>)\n"
            f"📦 Số lượng: <b>{row['qty']} acc</b>\n"
            f"📌 Trạng thái: <b>✅ Đã hoàn thành</b>",
            parse_mode="HTML",
        )
        return

    if context.user_data.get("awaiting_guide_video"):
        fname = (doc.file_name or "").lower()
        mime = (doc.mime_type or "").lower()
        if mime.startswith("video/") or fname.endswith((".mp4", ".mov", ".mkv", ".avi", ".webm")):
            caption = (msg.caption or "").strip()
            total_v = add_guide_video(doc.file_id, caption)
            context.user_data.pop("awaiting_guide_video", None)
            await msg.reply_text(
                f"✅ <b>Đã thêm video hướng dẫn #{total_v}!</b> (<code>{html.escape(doc.file_name or 'video')}</code>)\n"
                f"Tổng hiện có: <b>{total_v} video</b> (không ghi đè video cũ).\n"
                f"<i>Dùng <code>/xoavideo STT</code> nếu muốn xoá bớt.</i>",
                parse_mode="HTML",
            )
            return

    if not (doc.file_name or "").lower().endswith(".txt"):
        return

    try:
        tg_file = await doc.get_file()
        raw_bytes = await tg_file.download_as_bytearray()
        text_content = raw_bytes.decode("utf-8", errors="ignore")

        added, skipped, _ = import_accounts_from_text(text_content)
        await update.effective_message.reply_text(
            f"✅ <b>Nhập kho từ file <code>{html.escape(doc.file_name or 'list.txt')}</code> hoàn tất!</b>\n"
            f"➕ Đã thêm mới: <b>{added}</b> tài khoản\n"
            f"⏭ Tự bỏ qua (trùng / đã bán): <b>{skipped}</b>",
            parse_mode="HTML",
        )
    except Exception as e:
        logger.error(f"Lỗi import file txt qua Telegram: {e}")
        await update.effective_message.reply_text(
            f"❌ Lỗi nhập file: <code>{html.escape(str(e))}</code>", parse_mode="HTML"
        )


async def handle_reg_qty_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("awaiting_ai_question"):
        msg = update.effective_message
        q_txt = (msg.text or "").strip()
        if not q_txt:
            return
        wait_msg = await msg.reply_text("🤖 <i>Đang suy nghĩ...</i>", parse_mode="HTML")
        ans = await ask_gemini_support(q_txt)
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("💬 Nhắn Admin", callback_data="support"),
                InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
            ]
        ])
        out = f"🤖 <b>AI Tư vấn:</b>\n\n{ans}\n\n<i>Bạn có thể nhắn tiếp câu hỏi khác bất cứ lúc nào!</i>"
        try:
            await wait_msg.edit_text(out, parse_mode="HTML", reply_markup=kb)
        except Exception:
            await msg.reply_text(out, parse_mode="HTML", reply_markup=kb)
        return

    if context.user_data.get("awaiting_reg_api"):
        msg = update.effective_message
        api_key = (msg.text or "").strip()
        if not api_key or len(api_key) < 4:
            await msg.reply_text(
                "❌ API key <code>autosms.site</code> không hợp lệ! Vui lòng gửi lại.",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Huỷ", callback_data="reg_cancel_input")]]),
            )
            return
        context.user_data["reg_api_key"] = api_key
        context.user_data.pop("awaiting_reg_api", None)
        context.user_data["awaiting_reg_qty"] = True
        await msg.reply_text(
            f"✅ Đã nhận API <code>autosms.site</code>!\n\n"
            f"<b>Bước 2/2:</b> Vui lòng nhập <b>số lượng</b> bạn muốn reg (tối thiểu <b>{REG_FB_MIN_QTY} acc</b>):",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Huỷ", callback_data="reg_cancel_input")]]),
        )
        return

    if context.user_data.get("awaiting_cp_pages"):
        msg = update.effective_message
        user_id = update.effective_user.id
        pages = int(context.user_data.get("awaiting_cp_pages"))
        pkg = next((p for p in CLONE_PAGE_PACKAGES if p["pages"] == pages), None)
        raw_q = (msg.text or "").strip()
        if not pkg:
            context.user_data.pop("awaiting_cp_pages", None)
            return
        if not raw_q.isdigit() or int(raw_q) < CLONE_PAGE_MIN_QTY:
            await msg.reply_text(
                f"❌ Vui lòng nhập số lượng là số nguyên <b>&gt;= {CLONE_PAGE_MIN_QTY}</b>!",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Đổi gói", callback_data="clone_page_menu")]]),
            )
            return
        qty = int(raw_q)
        context.user_data.pop("awaiting_cp_pages", None)
        total = qty * pkg["price"]
        balance = get_user_balance(user_id)
        if balance >= total:
            bal_note = f"💳 Số dư sau thanh toán: <b>{fmt_vnd(balance - total)}</b>"
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Xác nhận đặt đơn", callback_data=f"cp_buy|{pages}|{qty}")],
                [
                    InlineKeyboardButton("🔙 Đổi gói", callback_data="clone_page_menu"),
                    InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
                ],
            ])
        else:
            bal_note = f"⚠️ Thiếu <b>{fmt_vnd(total - balance)}</b> — vui lòng nạp thêm tiền."
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("💵 Nạp tiền ngay", callback_data="recharge")],
                [InlineKeyboardButton("🔙 Đổi gói", callback_data="clone_page_menu")],
            ])
        await msg.reply_text(
            f"📄 <b>XÁC NHẬN ĐƠN CLONE KẸP PAGE</b>\n\n"
            f"<blockquote>"
            f"📌 <b>Gói:</b> Acc + <b>{pages} page</b> <i>(Bao up avatar + bìa)</i>\n"
            f"🏷 <b>Đơn giá:</b> {fmt_vnd(pkg['price'])}/acc\n"
            f"🔢 <b>Số lượng:</b> <b>{qty} acc</b>\n"
            f"💵 <b>Tổng tiền:</b> <b>{fmt_vnd(total)}</b>\n"
            f"👛 <b>Số dư hiện tại:</b> {fmt_vnd(balance)}\n"
            f"{bal_note}"
            f"</blockquote>",
            parse_mode="HTML",
            reply_markup=kb,
        )
        return

    if context.user_data.get("awaiting_fb_comment"):
        msg = update.effective_message
        user = update.effective_user
        rating = int(context.user_data.pop("pending_fb_rating", 5))
        context.user_data.pop("awaiting_fb_comment", None)
        comment = (msg.text or "").strip()[:300]
        fb_id = save_feedback_entry(user.id, user.full_name or user.first_name or "", rating, comment)
        stars = "⭐" * rating
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=(
                        f"⭐ <b>FEEDBACK MỚI #{fb_id}</b>\n"
                        f"👤 {html.escape(user.full_name or 'Khách')} (<code>{user.id}</code>)\n"
                        f"🏅 Đánh giá: {stars} ({rating}/5)\n"
                        f"💬 <i>{html.escape(comment)}</i>"
                    ),
                    parse_mode="HTML",
                )
            except Exception:
                pass
        await msg.reply_text(
            f"✅ <b>Cảm ơn bạn đã gửi đánh giá {stars}!</b>\n"
            f"<blockquote><i>{html.escape(comment)}</i></blockquote>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("⭐ Xem đánh giá", callback_data="feedback_menu")],
                [InlineKeyboardButton("🏠 Trang chủ", callback_data="home")],
            ]),
        )
        return

    if context.user_data.get("awaiting_get_uid"):
        msg = update.effective_message
        raw_lines = [ln.strip() for ln in (msg.text or "").splitlines() if ln.strip()][:10]
        if not raw_lines:
            await msg.reply_text(
                "❌ Vui lòng gửi ít nhất 1 link hoặc username Facebook!",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Tool tiện ích", callback_data="utils_menu")]]),
            )
            return
        context.user_data.pop("awaiting_get_uid", None)
        wait_msg = await msg.reply_text(f"⏳ Đang lấy UID cho <b>{len(raw_lines)}</b> link...", parse_mode="HTML")
        out_lines = [f"🆔 <b>KẾT QUẢ GET UID ({len(raw_lines)} link)</b>\n"]
        for ln in raw_lines:
            uid, note = await resolve_fb_uid(ln)
            short = (ln[:38] + "…") if len(ln) > 38 else ln
            if uid:
                out_lines.append(f"✅ <code>{uid}</code> — <i>{html.escape(short)}</i>")
            else:
                out_lines.append(f"❌ <i>{html.escape(short)}</i>\n   └ {html.escape(note)}")
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🆔 Lấy thêm UID", callback_data="get_uid"),
                InlineKeyboardButton("🟢 Check Live FB", callback_data="check_live"),
            ],
            [
                InlineKeyboardButton("🔙 Tool tiện ích", callback_data="utils_menu"),
                InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
            ],
        ])
        out_txt = "\n".join(out_lines)
        try:
            await wait_msg.edit_text(out_txt, parse_mode="HTML", reply_markup=kb)
        except Exception:
            await msg.reply_text(out_txt, parse_mode="HTML", reply_markup=kb)
        return

    if context.user_data.get("awaiting_mail_read"):
        msg = update.effective_message
        creds = parse_mail_credentials(msg.text or "")
        if not creds:
            await msg.reply_text(
                "❌ Sai định dạng! Vui lòng gửi đúng:\n"
                "<code>email|password|refresh_token|client_id</code>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Huỷ", callback_data="home")]]),
            )
            return
        addr, pw, rt, cid = creds
        context.user_data.pop("awaiting_mail_read", None)
        context.user_data["last_mail_creds"] = (addr, pw, rt, cid)
        wait_msg = await msg.reply_text(
            f"⏳ Đang đọc hộp thư <code>{html.escape(addr)}</code>...",
            parse_mode="HTML",
        )
        msgs, err = await fetch_hotmail_messages_oauth2(addr, rt, cid, limit=1)
        kb = _mail_result_kb(1)
        if err:
            out_txt = f"❌ <b>Không đọc được hộp thư:</b>\n<code>{html.escape(err)}</code>"
        else:
            out_txt = format_mail_results_html(addr, msgs, limit=1)
        try:
            await wait_msg.edit_text(out_txt, parse_mode="HTML", reply_markup=kb)
        except Exception:
            await msg.reply_text(out_txt, parse_mode="HTML", reply_markup=kb)
        return

    if context.user_data.get("awaiting_recharge_amount"):
        msg = update.effective_message
        user_id = update.effective_user.id
        amt = parse_vnd_input((msg.text or "").strip())
        if amt is None or amt < 1000 or amt > 50_000_000:
            await msg.reply_text(
                "❌ Số tiền không hợp lệ! Vui lòng nhập từ <b>1.000đ</b> đến <b>50.000.000đ</b>.\n"
                "Ví dụ: <code>15k</code>, <code>25000</code>, <code>100.000</code>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔙 Quay lại QR", callback_data="recharge")],
                    [InlineKeyboardButton("❌ Huỷ", callback_data="home")],
                ]),
            )
            return
        context.user_data.pop("awaiting_recharge_amount", None)
        await clear_qr_messages(context, user_id)
        sent = await send_recharge_screen(context, user_id, amt)
        if not sent:
            _qr_url, caption, markup = build_recharge_view(user_id, amt)
            await msg.reply_text(caption, parse_mode="HTML", reply_markup=markup)
        return

    if context.user_data.get("awaiting_check_live"):
        msg = update.effective_message
        raw_lines = [ln.strip() for ln in (msg.text or "").splitlines() if ln.strip()]
        uids = []
        for ln in raw_lines:
            u = extract_fb_uid(ln)
            if u and u not in uids:
                uids.append(u)
        if not uids:
            await msg.reply_text(
                "❌ Không tìm thấy UID Facebook hợp lệ nào!\n"
                "<i>Vui lòng gửi UID (8–20 chữ số) hoặc dòng <code>UID|PASS|2FA</code>.</i>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Huỷ", callback_data="home")]]),
            )
            return
        uids = uids[:20]
        context.user_data.pop("awaiting_check_live", None)
        wait_msg = await msg.reply_text(f"⏳ Đang kiểm tra <b>{len(uids)}</b> UID Facebook...", parse_mode="HTML")

        timeout = aiohttp.ClientTimeout(total=10)
        headers = {"User-Agent": "Mozilla/5.0"}
        res_lines = []
        live_c = die_c = unk_c = 0
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            for u in uids:
                st = await check_fb_uid_live(session, u)
                if st == "LIVE":
                    live_c += 1
                    res_lines.append(f"🟢 <code>{u}</code> — <b>LIVE</b>")
                elif st == "DIE":
                    die_c += 1
                    res_lines.append(f"🔴 <code>{u}</code> — <b>DIE</b>")
                else:
                    unk_c += 1
                    res_lines.append(f"⚪ <code>{u}</code> — <i>Chưa xác định</i>")
                await asyncio.sleep(0.25)

        summary = f"📊 Kết quả: 🟢 <b>{live_c}</b> LIVE • 🔴 <b>{die_c}</b> DIE" + (f" • ⚪ <b>{unk_c}</b>" if unk_c else "")
        await wait_msg.edit_text(
            "🟢 <b>KẾT QUẢ CHECK LIVE FACEBOOK</b>\n\n"
            "<blockquote>" + "\n".join(res_lines) + "</blockquote>\n\n"
            + summary,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("🔄 Check UID khác", callback_data="check_live")],
                    [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                ]
            ),
        )
        return

    w_oid = context.user_data.get("awaiting_warranty_oid")
    if w_oid:
        msg = update.effective_message
        user = update.effective_user
        reason = (msg.text or "").strip()[:300]
        if not reason:
            await msg.reply_text("❌ Vui lòng nhập mô tả lỗi để Admin kiểm tra.")
            return
        context.user_data.pop("awaiting_warranty_oid", None)
        with get_db() as conn:
            order = conn.execute(
                "SELECT * FROM orders WHERE id = ? AND user_id = ?", (int(w_oid), user.id)
            ).fetchone()
            if not order:
                await msg.reply_text("❌ Không tìm thấy đơn hàng này.")
                return
            try:
                conn.execute(
                    "INSERT INTO warranty_claims (order_id, user_id, reason, status) VALUES (?, ?, ?, 'PENDING')",
                    (int(w_oid), user.id, reason),
                )
            except sqlite3.IntegrityError:
                await msg.reply_text(f"ℹ️ Đơn #{w_oid} đã được gửi bảo hành trước đó rồi.")
                return

        await msg.reply_text(
            f"✅ <b>Đã gửi yêu cầu bảo hành đơn #{w_oid}!</b>\n"
            f"Admin sẽ kiểm tra và phản hồi sớm nhất (hoặc liên hệ {html.escape(SUPPORT_ADMIN)} / Zalo <code>{SUPPORT_ZALO}</code>).",
            parse_mode="HTML",
            reply_markup=home_keyboard(user.id),
        )
        admin_w_msg = (
            f"🛠 <b>YÊU CẦU BẢO HÀNH ĐƠN #{w_oid}</b>\n\n"
            f"<blockquote>"
            f"👤 Khách: <b>{html.escape(user.full_name or 'Người dùng')}</b> (<code>{user.id}</code>)\n"
            f"📌 Sản phẩm: <b>{html.escape(order['product_name'])}</b> ({fmt_vnd(order['price'])})\n"
            f"🕒 Mua lúc: <i>{order['created_at']}</i>\n"
            f"📝 Lỗi khách báo: <b>{html.escape(reason)}</b>"
            f"</blockquote>\n"
            f"🔑 Acc đơn #{w_oid}:\n<pre>{html.escape(order['account_info'])}</pre>"
        )
        admin_w_kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Đã xử lý", callback_data=f"warranty_ok|{w_oid}"),
                    InlineKeyboardButton("❌ Từ chối", callback_data=f"warranty_no|{w_oid}"),
                ]
            ]
        )
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=admin_w_msg,
                    parse_mode="HTML",
                    reply_markup=admin_w_kb,
                )
            except Exception:
                pass
        return

    if context.user_data.get("awaiting_2fa_key"):
        msg = update.effective_message
        secret = extract_2fa_secret(msg.text or "")
        try:
            code, rem = generate_totp(secret)
        except Exception:
            await msg.reply_text(
                "❌ <b>Key 2FA không hợp lệ!</b>\n"
                "<i>Vui lòng gửi chuỗi key Base32 (chỉ gồm chữ A–Z và số 2–7, tối thiểu 12 ký tự) "
                "hoặc dán nguyên dòng <code>UID|PASS|2FA</code>.</i>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("❌ Huỷ", callback_data="home")]]
                ),
            )
            return
        context.user_data["last_2fa_key"] = secret
        context.user_data.pop("awaiting_2fa_key", None)
        tip = "⚠️ <i>Sắp hết hạn, hãy bấm Làm mới!</i>" if rem <= 5 else "<i>Chạm vào mã 6 số để sao chép.</i>"
        await msg.reply_text(
            f"🔐 <b>MÃ 2FA CỦA BẠN</b>\n\n"
            f"<blockquote>"
            f"🔢 Mã 6 số: <code>{code}</code>\n"
            f"⏳ Còn hiệu lực: <b>{rem} giây</b>"
            f"</blockquote>\n"
            f"{tip}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("🔁 Làm mới mã", callback_data="refresh_2fa"),
                        InlineKeyboardButton("🔑 Nhập key khác", callback_data="get_2fa"),
                    ],
                    [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                ]
            ),
        )
        return

    b_rep_id = context.user_data.get("awaiting_buy_qty_rep_id")
    if b_rep_id:
        msg = update.effective_message
        user = update.effective_user
        raw_qty = (msg.text or "").strip()
        if not raw_qty.isdigit() or int(raw_qty) <= 0:
            await msg.reply_text(
                "❌ Vui lòng chỉ nhập <b>số lượng</b> bằng chữ số (tối thiểu <b>1</b>).",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("❌ Huỷ", callback_data=f"buy_id|{b_rep_id}")]]
                ),
            )
            return
        context.user_data.pop("awaiting_buy_qty_rep_id", None)
        await show_buy_confirm(update, context, int(b_rep_id), user.id, buy_qty=int(raw_qty), send_new=True)
        return

    v_ctx = context.user_data.get("awaiting_voucher_ctx")
    if v_ctx:
        v_rep_id, v_qty = v_ctx
        msg = update.effective_message
        user = update.effective_user
        raw_code = (msg.text or "").strip().upper()
        with get_db() as conn:
            ref_row = conn.execute(
                "SELECT product_name FROM accounts WHERE id = ?", (int(v_rep_id),)
            ).fetchone()
            unit_p = get_product_price(ref_row["product_name"]) if ref_row else 0
            o_price = unit_p * int(v_qty)
            v_row, err_msg = validate_voucher_for_user(conn, raw_code, user.id, order_price=o_price)
        if err_msg:
            await msg.reply_text(
                f"❌ {err_msg}\n<i>Gửi lại mã khác hoặc bấm Huỷ.</i>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("❌ Huỷ", callback_data=f"buy_qty|{v_rep_id}|{v_qty}")]]
                ),
            )
            return
        context.user_data.pop("awaiting_voucher_ctx", None)
        context.user_data["applied_voucher"] = v_row["code"]
        await show_buy_confirm(update, context, int(v_rep_id), user.id, buy_qty=int(v_qty), send_new=True)
        return

    if not context.user_data.get("awaiting_reg_qty"):
        msg = update.effective_message
        chat = update.effective_chat
        q_txt = (msg.text or "").strip() if msg else ""
        if q_txt and not q_txt.startswith("/") and (chat is None or chat.type == "private"):
            wait_msg = await msg.reply_text("🤖 <i>Đang suy nghĩ...</i>", parse_mode="HTML")
            ans = await ask_gemini_support(q_txt)
            kb = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("💬 Nhắn Admin", callback_data="support"),
                    InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
                ]
            ])
            out = f"🤖 <b>AI Tư vấn:</b>\n\n{ans}"
            try:
                await wait_msg.edit_text(out, parse_mode="HTML", reply_markup=kb)
            except Exception:
                await msg.reply_text(out, parse_mode="HTML", reply_markup=kb)
        return
    msg = update.effective_message
    user = update.effective_user
    raw = (msg.text or "").strip()
    if not raw.isdigit():
        await msg.reply_text(
            f"❌ Vui lòng chỉ nhập <b>số lượng</b> bằng chữ số (tối thiểu <b>{REG_FB_MIN_QTY}</b>).",
            parse_mode="HTML",
        )
        return
    qty = int(raw)
    if qty < REG_FB_MIN_QTY:
        await msg.reply_text(
            f"❌ Số lượng tối thiểu là <b>{REG_FB_MIN_QTY} acc</b>. Vui lòng nhập lại!",
            parse_mode="HTML",
        )
        return

    context.user_data["awaiting_reg_qty"] = False
    api_key = context.user_data.pop("reg_api_key", None)
    if api_key:
        u_name = html.escape(user.full_name or user.first_name or "Khách")
        admin_form = (
            f"🧑‍💻 <b>ĐƠN REG FB THUÊ MỚI</b>\n\n"
            f"<blockquote>"
            f"👤 <b>Tên user:</b> {u_name}\n"
            f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
            f"🔑 <b>API autosms.site:</b> <code>{html.escape(api_key)}</code>\n"
            f"🔢 <b>Số lượng:</b> <b>{qty}</b>"
            f"</blockquote>"
        )
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(chat_id=admin_id, text=admin_form, parse_mode="HTML")
            except Exception as e:
                logger.warning(f"Lỗi gửi đơn reg FB thuê cho admin {admin_id}: {e}")
        await msg.reply_text(
            f"✅ <b>ĐÃ GỬI YÊU CẦU REG FB THUÊ!</b>\n\n"
            f"<blockquote>"
            f"👤 <b>Tên:</b> {u_name}\n"
            f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
            f"🔑 <b>API autosms.site:</b> <code>{html.escape(api_key)}</code>\n"
            f"🔢 <b>Số lượng:</b> <b>{qty}</b>"
            f"</blockquote>\n\n"
            f"<i>Admin {SUPPORT_ADMIN} đã nhận thông tin và sẽ liên hệ / trả đơn cho bạn sớm nhất.</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Thuê dịch vụ", callback_data="services_menu")],
                [InlineKeyboardButton("🏠 Trang chủ", callback_data="home")],
            ]),
        )
        return
    total_price = qty * REG_FB_PRICE
    balance = get_user_balance(user.id)

    if balance < total_price:
        missing = total_price - balance
        await msg.reply_text(
            f"❌ <b>SỐ DƯ KHÔNG ĐỦ</b>\n\n"
            f"<blockquote>"
            f"📦 Số lượng: <b>{qty} acc</b>\n"
            f"🏷 Đơn giá: <b>{fmt_vnd(REG_FB_PRICE)}/acc</b>\n"
            f"💰 Tổng thanh toán: <b>{fmt_vnd(total_price)}</b>\n"
            f"💳 Số dư hiện tại: <b>{fmt_vnd(balance)}</b>\n"
            f"📉 Còn thiếu: <b>{fmt_vnd(missing)}</b>"
            f"</blockquote>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            f"💵 Nạp nhanh {fmt_vnd(missing)}",
                            callback_data=f"qr_amt|{missing}",
                        )
                    ],
                    [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
                ]
            ),
        )
        return

    await msg.reply_text(
        f"🧾 <b>XÁC NHẬN ĐƠN REG ACC FACEBOOK THUÊ</b>\n\n"
        f"<blockquote>"
        f"📦 <b>Số lượng:</b> {qty} acc\n"
        f"🏷 <b>Đơn giá:</b> {fmt_vnd(REG_FB_PRICE)}/acc\n"
        f"💸 <b>Tổng thanh toán:</b> {fmt_vnd(total_price)}\n"
        f"💰 <b>Số dư sau đặt:</b> {fmt_vnd(balance - total_price)}"
        f"</blockquote>\n\n"
        f"Bạn có chắc chắn muốn đặt đơn này?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "✅ Xác nhận đặt đơn", callback_data=f"reg_confirm|{qty}"
                    )
                ],
                [InlineKeyboardButton("❌ Huỷ", callback_data="reg_cancel_input")],
            ]
        ),
    )


async def admin_deliver_reg_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    if not context.args:
        await update.message.reply_text(
            "❌ Sai cú pháp! Dùng: <code>/trareg [mã_đơn]</code>", parse_mode="HTML"
        )
        return
    try:
        reg_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ Mã đơn phải là số!")
        return

    with get_db() as conn:
        row = conn.execute("SELECT * FROM reg_orders WHERE id = ?", (reg_id,)).fetchone()
    if not row:
        await update.message.reply_text(f"❌ Không tìm thấy đơn Reg FB #{reg_id}.")
        return
    if row["status"] != "PENDING":
        await update.message.reply_text(f"⚠️ Đơn #{reg_id} đã được xử lý ({row['status']}).")
        return

    context.user_data["delivering_reg_id"] = reg_id
    await update.message.reply_text(
        f"📤 Đã chọn trả đơn <b>#{reg_id}</b> ({row['qty']} acc — khách <code>{row['user_id']}</code>).\n"
        f"<i>Hãy gửi file <b>.txt</b> (hoặc file bất kỳ) vào đây để bot giao thẳng cho khách!</i>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("❌ Huỷ trả đơn", callback_data="reg_deliver_cancel")]]
        ),
    )


async def admin_create_voucher(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Tạo/cập nhật mã giảm giá: /taoma CODE | GIẢM | LƯỢT | ĐƠN_TỐI_THIỂU (mặc định 5.000đ)."""
    if update.effective_user.id not in ADMIN_IDS:
        return
    raw = " ".join(context.args).strip()
    if "|" not in raw:
        await update.message.reply_text(
            "❌ Sai cú pháp! Dùng:\n"
            "• <code>/taoma GIAM2K | 2000 | 50 | 5000</code>\n"
            "• <code>/taoma SALE10 | 10% | 100 | 5k</code>\n"
            "• <i>Bỏ qua đơn tối thiểu → mặc định <b>5.000đ</b> (ghi 0 để không giới hạn).</i>",
            parse_mode="HTML",
        )
        return
    try:
        parts = [p.strip() for p in raw.split("|")]
        code = re.sub(r"\s+", "", parts[0]).upper()
        if not code:
            raise ValueError("Mã không được để trống")
        disc_raw = parts[1].strip()
        if disc_raw.endswith("%"):
            d_type = "PERCENT"
            d_val = int(disc_raw[:-1].replace(",", ".").split(".")[0])
            if d_val <= 0 or d_val > 100:
                raise ValueError("Phần trăm giảm phải từ 1 đến 100%")
        else:
            d_type = "FIXED"
            d_val = parse_vnd_input(disc_raw)
            if d_val <= 0:
                raise ValueError("Số tiền giảm phải > 0")
        max_uses = 0
        if len(parts) >= 3 and parts[2]:
            max_uses = parse_vnd_input(parts[2])
        min_order = 5000  # Mặc định đơn tối thiểu 5.000đ
        if len(parts) >= 4 and parts[3]:
            min_order = parse_vnd_input(parts[3])

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO vouchers (code, discount_type, discount_value, max_uses, used_count, min_order, active)
                VALUES (?, ?, ?, ?, 0, ?, 1)
                ON CONFLICT(code) DO UPDATE SET
                    discount_type = excluded.discount_type,
                    discount_value = excluded.discount_value,
                    max_uses = excluded.max_uses,
                    min_order = excluded.min_order,
                    active = 1
                """,
                (code, d_type, d_val, max_uses, min_order),
            )
        desc = f"{d_val}%" if d_type == "PERCENT" else fmt_vnd(d_val)
        limit_txt = f"{max_uses} lượt" if max_uses > 0 else "Không giới hạn"
        min_txt = fmt_vnd(min_order) if min_order > 0 else "Không yêu cầu"
        await update.message.reply_text(
            f"✅ <b>Đã tạo/cập nhật mã giảm giá!</b>\n\n"
            f"🎟 Mã: <code>{html.escape(code)}</code>\n"
            f"💸 Mức giảm: <b>{desc}</b>\n"
            f"🔢 Giới hạn: <b>{limit_txt}</b>\n"
            f"🛒 Đơn tối thiểu: <b>{min_txt}</b>\n"
            f"<i>Mỗi khách chỉ dùng được 1 lần / mã. Hết lượt bot tự động khoá mã.</i>",
            parse_mode="HTML",
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Lỗi: <code>{html.escape(str(e))}</code>", parse_mode="HTML")


async def admin_list_vouchers(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM vouchers ORDER BY created_at DESC").fetchall()
    if not rows:
        await update.message.reply_text("🎟 Chưa có mã giảm giá nào. Dùng <code>/taoma</code> để tạo.", parse_mode="HTML")
        return
    lines = ["🎟 <b>DANH SÁCH MÃ GIẢM GIÁ</b>\n"]
    for r in rows:
        desc = f"{r['discount_value']}%" if r["discount_type"] == "PERCENT" else fmt_vnd(r["discount_value"])
        max_u = int(r["max_uses"])
        used_txt = f"{r['used_count']}/{max_u}" if max_u > 0 else f"{r['used_count']}/∞"
        st = "✅" if int(r["active"]) else "⛔"
        min_o = int(r["min_order"]) if "min_order" in r.keys() and r["min_order"] is not None else 0
        min_o_txt = f" | ĐTT {fmt_vnd(min_o)}" if min_o > 0 else ""
        lines.append(f"{st} <code>{html.escape(r['code'])}</code> — Giảm <b>{desc}</b> ({used_txt}{min_o_txt})")
    lines.append("\n<i>Dùng <code>/xoama MÃ</code> để xoá mã.</i>")
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def admin_delete_voucher(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    if not context.args:
        await update.message.reply_text("❌ Sai cú pháp! Dùng: <code>/xoama MÃ</code>", parse_mode="HTML")
        return
    code = context.args[0].strip().upper()
    with get_db() as conn:
        cur = conn.execute("DELETE FROM vouchers WHERE code = ?", (code,))
        conn.execute("DELETE FROM voucher_uses WHERE code = ?", (code,))
    if cur.rowcount == 0:
        await update.message.reply_text(f"❌ Không tìm thấy mã <code>{html.escape(code)}</code>.", parse_mode="HTML")
        return
    await update.message.reply_text(f"🗑 Đã xoá mã giảm giá <code>{html.escape(code)}</code>.", parse_mode="HTML")


def get_guide_videos() -> list:
    """Lấy danh sách video hướng dẫn (tự động chuyển đổi video đơn cũ nếu có)."""
    raw = get_setting("guide_videos")
    if raw:
        try:
            items = json.loads(raw)
            if isinstance(items, list):
                return [x for x in items if isinstance(x, dict) and x.get("file_id")]
        except Exception:
            pass
    # Tương thích ngược: giữ nguyên video đơn cũ từng lưu bằng guide_video_file_id
    old_id = get_setting("guide_video_file_id")
    if old_id:
        old_cap = get_setting("guide_video_caption") or ""
        migrated = [{"file_id": old_id, "caption": old_cap}]
        set_setting("guide_videos", json.dumps(migrated, ensure_ascii=False))
        return migrated
    return []


def add_guide_video(file_id: str, caption: str = "") -> int:
    videos = get_guide_videos()
    videos.append({"file_id": file_id, "caption": (caption or "").strip()})
    set_setting("guide_videos", json.dumps(videos, ensure_ascii=False))
    return len(videos)


def save_guide_videos(videos: list):
    set_setting("guide_videos", json.dumps(videos, ensure_ascii=False))
    if not videos:
        delete_setting("guide_video_file_id")
        delete_setting("guide_video_caption")


async def admin_set_video_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Thêm video hướng dẫn mới (giữ nguyên video cũ): /setvideo hoặc /themvideo"""
    if update.effective_user.id not in ADMIN_IDS:
        return
    cur_count = len(get_guide_videos())
    context.user_data["awaiting_guide_video"] = True
    await update.message.reply_text(
        f"🎬 <b>THÊM VIDEO HƯỚNG DẪN MỚI</b> (hiện có <b>{cur_count}</b> video)\n\n"
        f"<i>Hãy gửi file <b>video</b> (MP4/MOV) vào đây (nên ghi tiêu đề ở phần caption để khách dễ chọn).\n"
        f"Bot sẽ <b>thêm mới</b> và giữ nguyên các video cũ.</i>",
        parse_mode="HTML",
    )


async def admin_delete_video_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    videos = get_guide_videos()
    if not videos:
        await update.message.reply_text("ℹ️ Hiện chưa có video hướng dẫn nào.")
        return
    if not context.args:
        lines = ["🗑 <b>CHỌN VIDEO MUỐN XOÁ:</b>\n"]
        for idx, v in enumerate(videos, start=1):
            cap = (v.get("caption") or "").strip() or f"Video hướng dẫn #{idx}"
            lines.append(f"• <b>{idx}.</b> {html.escape(cap[:50])}")
        lines.append("\nDùng <code>/xoavideo STT</code> (vd: <code>/xoavideo 2</code>) hoặc <code>/xoavideo all</code> để xoá hết.")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
        return
    arg = context.args[0].strip().lower()
    if arg == "all":
        save_guide_videos([])
        context.user_data.pop("awaiting_guide_video", None)
        await update.message.reply_text("🗑 Đã xoá <b>toàn bộ</b> video hướng dẫn.", parse_mode="HTML")
        return
    if not arg.isdigit() or not (1 <= int(arg) <= len(videos)):
        await update.message.reply_text(f"❌ STT không hợp lệ! Nhập từ <b>1</b> đến <b>{len(videos)}</b>.", parse_mode="HTML")
        return
    idx = int(arg)
    removed = videos.pop(idx - 1)
    save_guide_videos(videos)
    # Xoá key đơn cũ nếu video cũ đã bị xoá để không tự khôi phục
    delete_setting("guide_video_file_id")
    delete_setting("guide_video_caption")
    rem_cap = (removed.get("caption") or f"Video #{idx}")[:40]
    await update.message.reply_text(
        f"🗑 Đã xoá video <b>#{idx}</b> ({html.escape(rem_cap)}). Còn lại: <b>{len(videos)}</b> video.",
        parse_mode="HTML",
    )


async def handle_guide_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Nhận video hướng dẫn do Admin gửi khi đang bật /setvideo hoặc /themvideo."""
    if update.effective_user.id not in ADMIN_IDS:
        return
    if not context.user_data.get("awaiting_guide_video"):
        return
    msg = update.effective_message
    vid = msg.video if msg else None
    if not vid:
        return
    caption = (msg.caption or "").strip()
    total_v = add_guide_video(vid.file_id, caption)
    context.user_data.pop("awaiting_guide_video", None)
    await msg.reply_text(
        f"✅ <b>Đã thêm video hướng dẫn #{total_v}!</b>\n"
        f"Tổng hiện có: <b>{total_v} video</b> (giữ nguyên các video cũ).\n"
        f"<i>Dùng <code>/xoavideo STT</code> nếu muốn xoá bớt.</i>",
        parse_mode="HTML",
    )


async def cmd_ai_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q_txt = " ".join(context.args).strip()
    if not q_txt:
        context.user_data["awaiting_ai_question"] = True
        await update.message.reply_text(
            "🤖 <b>TRỢ LÝ AI HỖ TRỢ 24/7</b>\nGửi câu hỏi của bạn hoặc dùng <code>/ai câu hỏi</code>:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Trang chủ", callback_data="home")]]),
        )
        return
    wait_msg = await update.message.reply_text("🤖 <i>Đang suy nghĩ...</i>", parse_mode="HTML")
    ans = await ask_gemini_support(q_txt)
    try:
        await wait_msg.edit_text(f"🤖 <b>Trợ lý AI:</b>\n\n{ans}", parse_mode="HTML")
    except Exception:
        await update.message.reply_text(f"🤖 <b>Trợ lý AI:</b>\n\n{ans}", parse_mode="HTML")


async def admin_report_2130_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Chỉ Admin: gửi ngay danh sách UID/tài khoản đã bán hôm nay (giống bản 21:30)."""
    if update.effective_user.id not in ADMIN_IDS:
        return
    cnt = await send_daily_sold_uids(context.bot, [update.effective_user.id])
    if cnt == 0:
        await update.message.reply_text("ℹ️ Hôm nay chưa có acc nào được bán.")


async def admin_delete_feedback_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    if not context.args:
        await update.message.reply_text("❌ Dùng: <code>/xoafb ID</code>", parse_mode="HTML")
        return
    try:
        fb_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ ID phải là số nguyên!")
        return
    with get_db() as conn:
        cur = conn.execute("DELETE FROM feedbacks WHERE id = ?", (fb_id,))
        deleted = cur.rowcount
    if deleted:
        await update.message.reply_text(f"✅ Đã xoá feedback <b>#{fb_id}</b>.", parse_mode="HTML")
    else:
        await update.message.reply_text(f"ℹ️ Không tìm thấy feedback #{fb_id}.")


async def cmd_get_uid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = " ".join(context.args).strip()
    if not raw:
        context.user_data["awaiting_get_uid"] = True
        await update.message.reply_text(
            "🆔 <b>GET UID FACEBOOK</b>\n\n"
            "Gửi link profile, link page hoặc username Facebook:\n"
            "<code>/getuid https://www.facebook.com/zuck</code>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Tool tiện ích", callback_data="utils_menu")]]),
        )
        return
    wait_msg = await update.message.reply_text("⏳ Đang lấy UID Facebook...")
    uid, note = await resolve_fb_uid(raw)
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🆔 Lấy thêm UID", callback_data="get_uid"),
            InlineKeyboardButton("🟢 Check Live FB", callback_data="check_live"),
        ],
        [
            InlineKeyboardButton("🔙 Tool tiện ích", callback_data="utils_menu"),
            InlineKeyboardButton("🏠 Trang chủ", callback_data="home"),
        ],
    ])
    if uid:
        out_txt = f"✅ <b>UID:</b> <code>{uid}</code>\n<i>({html.escape(note)})</i>"
    else:
        out_txt = f"❌ Không lấy được UID cho <code>{html.escape(raw[:60])}</code>\n<i>{html.escape(note)}</i>"
    try:
        await wait_msg.edit_text(out_txt, parse_mode="HTML", reply_markup=kb)
    except Exception:
        await update.message.reply_text(out_txt, parse_mode="HTML", reply_markup=kb)


async def cmd_read_mail(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = " ".join(context.args).strip()
    if not raw:
        context.user_data["awaiting_mail_read"] = True
        await update.message.reply_text(
            "📩 <b>ĐỌC HỘP THƯ HOTMAIL / OUTLOOK (OAuth2)</b>\n\n"
            "Gửi chuỗi tài khoản mail theo định dạng:\n"
            "<code>email|password|refresh_token|client_id</code>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Trang chủ", callback_data="home")]]),
        )
        return
    creds = parse_mail_credentials(raw)
    if not creds:
        await update.message.reply_text(
            "❌ Sai định dạng! Dùng:\n<code>/docmail email|password|refresh_token|client_id</code>",
            parse_mode="HTML",
        )
        return
    addr, pw, rt, cid = creds
    context.user_data["last_mail_creds"] = (addr, pw, rt, cid)
    wait_msg = await update.message.reply_text(
        f"⏳ Đang đọc hộp thư <code>{html.escape(addr)}</code>...",
        parse_mode="HTML",
    )
    msgs, err = await fetch_hotmail_messages_oauth2(addr, rt, cid, limit=1)
    kb = _mail_result_kb(1)
    out_txt = (
        f"❌ <b>Không đọc được hộp thư:</b>\n<code>{html.escape(err)}</code>"
        if err
        else format_mail_results_html(addr, msgs, limit=1)
    )
    try:
        await wait_msg.edit_text(out_txt, parse_mode="HTML", reply_markup=kb)
    except Exception:
        await update.message.reply_text(out_txt, parse_mode="HTML", reply_markup=kb)


async def cmd_get_2fa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Lệnh nhanh lấy mã 2FA: /2fa <KEY_2FA>"""
    msg = update.effective_message
    raw = " ".join(context.args).strip() if context.args else ""
    if not raw:
        context.user_data["awaiting_2fa_key"] = True
        await msg.reply_text(
            "🔐 <b>LẤY MÃ 2FA (TOTP)</b>\n\n"
            "Dùng: <code>/2fa KEY_2FA</code>\n"
            "Hoặc gửi thẳng key 2FA / dòng <code>UID|PASS|2FA</code> ngay bây giờ.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("❌ Huỷ", callback_data="home")]]
            ),
        )
        return
    secret = extract_2fa_secret(raw)
    try:
        code, rem = generate_totp(secret)
    except Exception:
        await msg.reply_text(
            "❌ Key 2FA không hợp lệ! Vui lòng kiểm tra lại chuỗi Base32 (A–Z, 2–7).",
            parse_mode="HTML",
        )
        return
    context.user_data["last_2fa_key"] = secret
    context.user_data.pop("awaiting_2fa_key", None)
    await msg.reply_text(
        f"🔐 <b>MÃ 2FA CỦA BẠN</b>\n\n"
        f"<blockquote>"
        f"🔢 Mã 6 số: <code>{code}</code>\n"
        f"⏳ Còn hiệu lực: <b>{rem} giây</b>"
        f"</blockquote>\n"
        f"<i>Chạm vào mã 6 số để sao chép.</i>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("🔁 Làm mới mã", callback_data="refresh_2fa"),
                    InlineKeyboardButton("🔑 Nhập key khác", callback_data="get_2fa"),
                ],
                [InlineKeyboardButton("🔙 Trang chủ", callback_data="home")],
            ]
        ),
    )


async def admin_stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return
    await update.message.reply_text(
        build_stats_report(),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔄 Làm mới", callback_data="admin_stats")]]
        ),
    )


async def cmd_check_live(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """User kiểm tra nhanh live/die UID Facebook: /checklive <UID>"""
    msg = update.effective_message
    raw = " ".join(context.args).strip() if context.args else ""
    if not raw:
        context.user_data["awaiting_check_live"] = True
        await msg.reply_text(
            "🟢 <b>CHECK LIVE UID FACEBOOK</b>\n\n"
            "Dùng: <code>/checklive UID</code>\n"
            "Hoặc gửi danh sách UID (tối đa 20 UID/lần) ngay bây giờ.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Huỷ", callback_data="home")]]),
        )
        return
    uid = extract_fb_uid(raw)
    if not uid:
        await msg.reply_text("❌ Không tìm thấy UID Facebook hợp lệ.")
        return
    timeout = aiohttp.ClientTimeout(total=10)
    headers = {"User-Agent": "Mozilla/5.0"}
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        st = await check_fb_uid_live(session, uid)
    label = "🟢 <b>LIVE</b>" if st == "LIVE" else ("🔴 <b>DIE</b>" if st == "DIE" else "⚪ <i>Chưa xác định</i>")
    await msg.reply_text(f"UID <code>{uid}</code>: {label}", parse_mode="HTML")


async def admin_check_stock_live_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin chạy kiểm tra live/die toàn bộ kho FB ngay lập tức: /checkkho"""
    if update.effective_user.id not in ADMIN_IDS:
        return
    await update.message.reply_text("⏳ Đang quét kiểm tra live/die toàn bộ acc FB trong kho...")
    await scan_stock_die_accounts(context.bot, notify_if_clean_admin_id=update.effective_user.id)


async def admin_add_game_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Thêm acc game có ảnh xem trước: /themgame Tên SP | Thông tin acc (rồi gửi ảnh)."""
    if update.effective_user.id not in ADMIN_IDS:
        return
    raw_msg = update.effective_message.text or ""
    m = re.match(r"^/themgame(?:@\w+)?\s+(.*)$", raw_msg, re.DOTALL | re.IGNORECASE)
    text_input = m.group(1).strip() if m else " ".join(context.args)
    if "|" not in text_input:
        await update.message.reply_text(
            "❌ Sai cú pháp! Dùng 1 trong 2 cách:\n"
            "• Cách 1: Gõ <code>/themgame ACC LIÊN QUÂN | tk|mk</code> rồi gửi ảnh tiếp theo.\n"
            "• Cách 2: Gửi thẳng <b>ảnh</b> kèm caption <code>/themgame ACC LIÊN QUÂN | tk|mk</code>.",
            parse_mode="HTML",
        )
        return
    p_name, a_info = text_input.split("|", 1)
    p_name, a_info = p_name.strip(), a_info.strip()
    if not p_name or not a_info:
        await update.message.reply_text("❌ Tên sản phẩm và thông tin acc không được để trống!")
        return
    context.user_data["pending_game_acc"] = (p_name, a_info)
    await update.message.reply_text(
        f"📸 <b>GỬI ẢNH CHO ACC GAME</b>\n\n"
        f"📌 Sản phẩm: <b>{html.escape(p_name)}</b>\n"
        f"<i>Hãy gửi <b>ảnh chụp acc</b> ngay bây giờ. Khách sẽ xem được ảnh này mà KHÔNG thấy thông tin tài khoản trước khi thanh toán!</i>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Huỷ", callback_data="themgame_cancel")]]),
    )


# ----------------- SEPAY WEBHOOK SERVER ----------------- #
def extract_user_id(content: str) -> Optional[int]:
    # Ưu tiên mẫu nội dung mới: NAP123456789
    m = re.search(r"NAP\s*(\d{5,12})", content, re.IGNORECASE)
    if m:
        return int(m.group(1))
    # Tương thích ngược với mã nội dung chỉ gồm Telegram ID (9-11 chữ số)
    m = re.search(r"\b(\d{9,11})\b", content)
    if m:
        return int(m.group(1))
    return None


async def handle_sepay_webhook(request: web.Request):
    try:
        # Xác thực API Key linh hoạt (chấp nhận Apikey/Bearer không phân biệt hoa thường)
        if REQUIRE_SEPAY_AUTH and SEPAY_API_TOKEN.strip():
            auth_header = request.headers.get("Authorization", "").strip()
            parts = auth_header.split(None, 1)
            provided_key = ""
            if len(parts) == 2 and parts[0].lower() in ("apikey", "bearer"):
                provided_key = parts[1].strip()
            elif auth_header:
                provided_key = auth_header
            if not provided_key or not hmac.compare_digest(provided_key, SEPAY_API_TOKEN.strip()):
                logger.warning(
                    f"Từ chối SePay webhook (401): header='{auth_header[:24]}...' "
                    f"(kiểm tra SEPAY_API_TOKEN khớp với API Key trong SePay)"
                )
                return web.json_response({"status": "unauthorized"}, status=401)

        content_type = request.headers.get("Content-Type", "").lower()
        data = None

        if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
            form = await request.post()
            data = {k: str(v) for k, v in form.items()}
        else:
            raw_body = await request.read()
            text_body = raw_body.decode("utf-8-sig", errors="replace").strip()

            if not text_body:
                logger.warning(
                    f"SePay webhook gửi body RỖNG (method={request.method}, "
                    f"url={request.url}, content_type='{content_type}')"
                )
                return web.json_response(
                    {"status": "empty_body", "message": "Body rỗng - kiểm tra URL https:// và Content-Type application/json trên SePay"},
                    status=200,
                )

            try:
                data = json.loads(text_body)
            except json.JSONDecodeError:
                from urllib.parse import parse_qs
                parsed = parse_qs(text_body)
                if parsed:
                    data = {k: v[0] if len(v) == 1 else v for k, v in parsed.items()}

        if not isinstance(data, dict):
            logger.warning(
                f"SePay webhook body không phải JSON hợp lệ "
                f"(content_type='{content_type}', body='{text_body[:300]}')"
            )
            return web.json_response(
                {"status": "invalid_json", "message": "Payload không phải JSON"},
                status=400,
            )
        logger.info(
            f"Nhận SePay webhook: id={data.get('id')} type={data.get('transferType')} "
            f"amount={data.get('transferAmount')} content={data.get('content')!r}"
        )

        # Chỉ xử lý giao dịch tiền vào
        transfer_type = str(data.get("transferType", "in")).strip().lower()
        if transfer_type != "in":
            return web.json_response({"status": "ignored_outgoing"}, status=200)

        raw_amt = str(data.get("transferAmount", 0)).replace(",", "").strip()
        amount = int(float(raw_amt)) if raw_amt else 0
        if amount <= 0:
            return web.json_response({"status": "ignored_amount"}, status=200)

        # Ghép content + description + code để không bỏ sót NAP<user_id>
        content = str(data.get("content", "") or "")
        combined_text = " ".join(
            str(data.get(k, "") or "") for k in ("content", "description", "code")
        )
        tx_ref = str(data.get("id") or data.get("referenceCode") or "").strip() or None

        target_user_id = extract_user_id(combined_text)
        if not target_user_id:
            logger.info(f"Bỏ qua SePay webhook: không tìm thấy ID khách trong '{combined_text}'")
            return web.json_response({"status": "no_user_id"}, status=200)

        credited = update_user_balance(
            target_user_id,
            amount,
            tx_type="SEPAY",
            tx_ref=f"SEPAY_{tx_ref}" if tx_ref else None,
            note=content[:200],
        )
        if not credited:
            logger.info(f"Bỏ qua giao dịch SePay trùng lặp: tx_ref={tx_ref}")
            return web.json_response({"status": "duplicate_ignored"}, status=200)

        new_balance = get_user_balance(target_user_id)
        logger.info(f"AUTO CỘNG TIỀN OK: user={target_user_id} +{amount}đ -> {new_balance}đ")
        bot = request.app["bot"]

        try:
            await bot.send_message(
                chat_id=target_user_id,
                text=(
                    f"🎉 <b>NẠP TIỀN TỰ ĐỘNG THÀNH CÔNG!</b>\n\n"
                    f"<blockquote>"
                    f"💰 Số tiền nạp: <b>+{fmt_vnd(amount)}</b>\n"
                    f"💳 Số dư mới: <b>{fmt_vnd(new_balance)}</b>"
                    f"</blockquote>"
                ),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.warning(f"Không gửi được thông báo cộng tiền cho user {target_user_id}: {e}")

        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(
                    chat_id=admin_id,
                    text=(
                        f"🔔 <b>Nạp tự động SePay</b>\n"
                        f"👤 User ID: <code>{target_user_id}</code>\n"
                        f"💰 Đã cộng: <b>+{fmt_vnd(amount)}</b>\n"
                        f"📝 Nội dung: <code>{html.escape(content)}</code>"
                    ),
                    parse_mode="HTML",
                )
            except Exception:
                pass

        return web.json_response({"status": "success"}, status=200)
    except Exception as e:
        logger.error(f"Lỗi xử lý SePay Webhook: {e}")
        return web.json_response({"status": "error", "message": str(e)}, status=400)


# ----------------- XỬ LÝ LỖI MẠNG & HỆ THỐNG ----------------- #
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    err = context.error
    if isinstance(err, (NetworkError, TimedOut)):
        logger.warning(f"Mất kết nối mạng tạm thời (bot đang tự thử lại): {err}")
        return
    logger.error("Lỗi không mong muốn:", exc_info=err)


# ----------------- CHẠY ỨNG DỤNG ----------------- #
async def main():
    request = HTTPXRequest(
        connect_timeout=20.0,
        read_timeout=30.0,
        write_timeout=20.0,
        pool_timeout=20.0,
    )
    get_updates_request = HTTPXRequest(
        connect_timeout=20.0,
        read_timeout=35.0,
        write_timeout=20.0,
        pool_timeout=20.0,
    )
    app = (
        Application.builder()
        .token(TOKEN)
        .request(request)
        .get_updates_request(get_updates_request)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("import", admin_import_file))
    app.add_handler(CommandHandler("themacc", admin_add_account))
    app.add_handler(CommandHandler("readd", admin_add_account))
    app.add_handler(CommandHandler("themaccforce", admin_add_account))
    app.add_handler(CommandHandler("themacc_force", admin_add_account))
    app.add_handler(CommandHandler("setgia", admin_set_price))
    app.add_handler(CommandHandler("cong", admin_add_money))
    app.add_handler(CommandHandler("tru", admin_subtract_money))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_txt_import))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_reg_qty_text))
    app.add_handler(CommandHandler("loctrung", admin_dedupe_accounts))
    app.add_handler(CommandHandler("xemkho", admin_list_stock_ids))
    app.add_handler(CommandHandler("xoaacc", admin_delete_account))
    app.add_handler(CommandHandler("xoasp", admin_delete_product))
    app.add_handler(CommandHandler("duyet", admin_approve_bill))
    app.add_handler(CommandHandler("daban", admin_sold_accounts))
    app.add_handler(CommandHandler("trareg", admin_deliver_reg_cmd))
    app.add_handler(CommandHandler("tb", admin_broadcast))
    app.add_handler(CommandHandler("thongbao", admin_broadcast))
    app.add_handler(CommandHandler("taoma", admin_create_voucher))
    app.add_handler(CommandHandler("dsvoucher", admin_list_vouchers))
    app.add_handler(CommandHandler("xoama", admin_delete_voucher))
    app.add_handler(CommandHandler("setvideo", admin_set_video_cmd))
    app.add_handler(CommandHandler("themvideo", admin_set_video_cmd))
    app.add_handler(CommandHandler("xoavideo", admin_delete_video_cmd))
    app.add_handler(CommandHandler("2fa", cmd_get_2fa))
    app.add_handler(CommandHandler("docmail", cmd_read_mail))
    app.add_handler(CommandHandler("getuid", cmd_get_uid))
    app.add_handler(CommandHandler("xoafb", admin_delete_feedback_cmd))
    app.add_handler(CommandHandler("chanbot", admin_view_blocked_cmd))
    app.add_handler(CommandHandler("ai", cmd_ai_support))
    app.add_handler(CommandHandler("baocao2130", admin_report_2130_cmd))
    app.add_handler(CommandHandler("thongke", admin_stats_cmd))
    app.add_handler(CommandHandler("checklive", cmd_check_live))
    app.add_handler(CommandHandler("checkkho", admin_check_stock_live_cmd))
    app.add_handler(CommandHandler("themgame", admin_add_game_cmd))
    app.add_handler(MessageHandler(filters.VIDEO, handle_guide_video))
    app.add_handler(MessageHandler(filters.PHOTO, handle_bill_photo))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_error_handler(error_handler)

    await app.initialize()
    await app.start()
    await app.updater.start_polling(timeout=25, drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)

    web_app = web.Application()
    web_app["bot"] = app.bot
    async def healthcheck(_request):
        return web.Response(text="Shop Clone 5.3 Bot is running!", status=200)

    web_app.router.add_get("/", healthcheck)
    web_app.router.add_get("/sepay-webhook", healthcheck)
    web_app.router.add_get("/sepay-webhook/", healthcheck)
    web_app.router.add_post("/sepay-webhook", handle_sepay_webhook)
    web_app.router.add_post("/sepay-webhook/", handle_sepay_webhook)

    port = int(os.environ.get("PORT", 8080))
    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)

    logger.info(f"Bot & Webhook SePay đang chạy trên cổng {port}...")
    await site.start()

    check_task = asyncio.create_task(auto_check_live_loop(app.bot))
    report_task = asyncio.create_task(daily_sold_report_loop(app.bot))
    try:
        await asyncio.Event().wait()
    finally:
        check_task.cancel()
        report_task.cancel()
        try:
            await check_task
        except asyncio.CancelledError:
            pass
        await runner.cleanup()
        await app.updater.stop()
        await app.stop()
        await app.shutdown()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Đã dừng bot theo yêu cầu (Ctrl+C).")
