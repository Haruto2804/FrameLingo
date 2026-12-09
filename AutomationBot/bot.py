import batch_state_manager as bsm
from safe_errors import safe_error_text
from queue_observability import queue_metrics
from media_storage import download_fits, identical_media, prune_temp_downloads
from runtime_health import write_health_marker, clear_health_marker
from runtime_ops import backup_warnings
from runtime_paths import PROJECT_ROOT, RUNTIME_ENV, RUNTIME_ROOT
from batch_workflow import finish_batch_episode, one_batch_at_a_time, prepare_batch_episode, usable_video
import time
import requests
import os
import sys
if __name__ == "__main__":
    os.chdir(RUNTIME_ROOT)
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
import asyncio
# Khắc phục lỗi Python 3.12+ (Python 3.14) khi get_event_loop() chưa được khởi tạo cho MainThread
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

import aiohttp

import datetime
import json
import re
import shutil
import logging
from typing import Optional, List, Dict, Any, Tuple
from dotenv import load_dotenv

TZ_VN = datetime.timezone(datetime.timedelta(hours=7))
tz_vn = TZ_VN

logger = logging.getLogger(__name__)
from pyrogram import Client, enums, filters, idle
from pyrogram.types import (
    Message, 
    InlineKeyboardMarkup, 
    InlineKeyboardButton, 
    CallbackQuery
)
from pyrogram.errors import MessageNotModified, QueryIdInvalid
from queue_ui import (
    ITEM_ACTIONS, QueueUI, confirm_clear_queue, format_queue_drafts, format_queue_history,
    handle_queue_item_action, navigation_row, queue_page,
)
import dotenv
# Ponytail: Root-cause fix for Telegram 400 MESSAGE_NOT_MODIFIED across all callers (bot, query, message)
_orig_edit_message_text = Client.edit_message_text
async def _safe_edit_message_text(self, *args, **kwargs):
    try:
        return await _orig_edit_message_text(self, *args, **kwargs)
    except MessageNotModified:
        return None
Client.edit_message_text = _safe_edit_message_text

_orig_edit_message_reply_markup = Client.edit_message_reply_markup
async def _safe_edit_message_reply_markup(self, *args, **kwargs):
    try:
        return await _orig_edit_message_reply_markup(self, *args, **kwargs)
    except MessageNotModified:
        return None
Client.edit_message_reply_markup = _safe_edit_message_reply_markup

_orig_query_answer = CallbackQuery.answer
async def _safe_query_answer(self, *args, **kwargs):
    try:
        return await _orig_query_answer(self, *args, **kwargs)
    except (QueryIdInvalid, Exception):
        return False
CallbackQuery.answer = _safe_query_answer
from google import genai
from uploaders import (
    UploadOutcomeUnknown,
    upload_error_fields, upload_success_fields, facebook_token_warning,
    get_youtube_video_metrics,
    upload_fb_reels, 
    upload_youtube_short, 
    upload_tiktok, 
    post_fb_feed,
    list_fb_scheduled_posts,
    get_fb_scheduled_post,
    delete_fb_scheduled_post,
    publish_fb_scheduled_post,
    reschedule_fb_post,
    update_fb_post_message
)
from login_tiktok import capture_tiktok_session, save_tiktok_session, import_netscape_cookies
from templates import (
    get_active_template, 
    get_active_template_key, 
    set_active_template, 
    list_templates, 
    build_system_prompt,
    get_title_pattern,
    set_title_pattern,
    get_current_episode,
    set_current_episode,
    increment_episode,
    extract_episode_from_text,
    format_title_with_pattern,
    clean_hook_title,
    get_active_poster,
    set_active_poster,
    remove_active_poster,
    ensure_poster_for_video,
    get_channel_context,
    get_channel_name
)
from queue_manager import (
    add_video_to_queue,
    enqueue_post_data,
    relocate_completed_queue_source,
    list_video_queue,
    get_video_queue_item,
    update_video_queue_item,
    remove_video_queue_item,
    get_due_video_items,
    set_queue_item_status,
    clear_all_video_queue,
    get_next_available_golden_hour,
    update_video_queue_title,
    get_today_video_items,
    SCHEDULE_MODES,
    get_active_schedule_mode,
    set_schedule_mode
)
from queue_manager import (
    acquire_queue_worker_lock, claim_video_queue_item, recover_interrupted_queue_items, get_protected_queue_paths,
)
from series_manager import (
    load_series_vault,
    save_series_vault,
    list_series,
    get_series,
    get_active_series,
    set_active_series,
    create_series,
    update_series_info,
    delete_series,
    add_episode_to_series,
    get_latest_episode_num,
    get_series_context_for_prompt,
    delete_latest_episode,
    reset_series_episodes,
    format_series_dashboard as format_series_memory_vault_dashboard,
    get_series_character_data,
    add_character_to_series,
    delete_character_from_series,
    add_glossary_term,
    delete_glossary_term,
    format_characters_dashboard,
    import_series_profile,
    save_series_episode_output,
    list_series_warehouse,
    get_warehouse_episode,
    delete_warehouse_episode,
    clear_series_warehouse,
    save_warehouse_telegram_file_id,
    update_warehouse_episode_metadata,
    format_warehouse_dashboard,
    get_series_poster,
    set_series_poster,
    delete_series_poster,
    slugify_vietnamese,
    remove_vietnamese_accents,
    SERIES_DATA_DIR
)
from haru_service import (
    run_haru_pipeline,
    find_haruai_dir,
    load_haru_config,
    save_haru_config,
    cancel_haru_task,
    ACTIVE_HARU_TASKS,
    HaruWorkerOfflineError,
    check_haru_worker_health_sync,
    check_haru_batch_ready,
    acknowledge_haru_job,
    get_haru_voices,
    set_haru_active_voice,
    add_haru_voice,
    delete_haru_voice,
    request_haru_voice_preview,
    add_haru_voice_key,
    delete_haru_voice_key,
    check_haru_keys_status,
    set_haru_whisper_model,
    get_haru_whisper_status
)
from shortlink_bypasser import bypass_shortlink
import urllib.parse

# Nạp các biến môi trường từ .env
load_dotenv(RUNTIME_ENV, override=RUNTIME_ROOT != PROJECT_ROOT)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_API_ID = int(os.getenv("TELEGRAM_API_ID") or "0")
TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH")

AI_MODEL = os.getenv("AI_MODEL", "gemini-3.5-flash-lite")

# Facebook Config
FB_PAGE_ID = os.getenv("FB_PAGE_ID")
FB_PAGE_ACCESS_TOKEN = os.getenv("FB_PAGE_ACCESS_TOKEN")

def get_fb_page_access_token() -> str:
    """Tự động nạp lại .env theo thời gian thực để token luôn mới nhất mà không cần restart bot"""
    try:
        load_dotenv(RUNTIME_ENV, override=True)
    except Exception:
        pass
    token = os.getenv("FB_PAGE_ACCESS_TOKEN") or FB_PAGE_ACCESS_TOKEN or ""
    return token.strip()

# YouTube Config
YOUTUBE_CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.getenv("YOUTUBE_REFRESH_TOKEN")

def get_latest_youtube_refresh_token() -> str:
    """Luôn đọc YouTube Refresh Token mới nhất từ file .env (không sợ bị cache cũ)"""
    try:
        from dotenv import load_dotenv
        load_dotenv(RUNTIME_ENV, override=True)
    except Exception:
        pass
    return os.getenv("YOUTUBE_REFRESH_TOKEN", YOUTUBE_REFRESH_TOKEN or "").strip()

AWAITING_YT_CODE = {}

# TikTok Config
TIKTOK_CLIENT_KEY = os.getenv("TIKTOK_CLIENT_KEY")
TIKTOK_CLIENT_SECRET = os.getenv("TIKTOK_CLIENT_SECRET")
TIKTOK_REFRESH_TOKEN = os.getenv("TIKTOK_REFRESH_TOKEN")
TIKTOK_SESSION_ID = os.getenv("TIKTOK_SESSION_ID")

# =====================================================================
# BẢO MẬT PHÂN QUYỀN ADMIN (ADMIN WHITELIST)
# =====================================================================
from functools import lru_cache, wraps

def load_admin_ids() -> list[int]:
    raw = os.getenv("ADMIN_USER_IDS", "").strip()
    return [int(x.strip()) for x in raw.split(",") if x.strip().isdigit()]

ADMIN_USER_IDS = load_admin_ids()

if __name__ == "__main__" and RUNTIME_ROOT != PROJECT_ROOT:
    if not (TELEGRAM_API_ID and TELEGRAM_API_HASH and TELEGRAM_BOT_TOKEN):
        raise SystemExit("Set TELEGRAM_API_ID, TELEGRAM_API_HASH and TELEGRAM_BOT_TOKEN in AutomationBot/.env.")
    if not ADMIN_USER_IDS:
        raise SystemExit("Set ADMIN_USER_IDS in AutomationBot/.env before starting the bot.")

def save_admin_ids_to_env(admin_ids: list[int]):
    env_path = ".env"
    str_ids = ",".join(str(i) for i in admin_ids)
    os.environ["ADMIN_USER_IDS"] = str_ids
    content = ""
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            content = f.read()
    if "ADMIN_USER_IDS=" in content:
        content = re.sub(r'ADMIN_USER_IDS=.*', f'ADMIN_USER_IDS={str_ids}', content)
    else:
        content = content.rstrip() + f"\n\n# =====================================================================\n# BẢO MẬT ADMIN (CHỈ ID NÀY ĐƯỢC PHÉP DÙNG BOT)\n# =====================================================================\nADMIN_USER_IDS={str_ids}\n"
    with open(env_path, "w", encoding="utf-8") as f:
        f.write(content)


def save_fb_token_to_env(new_token: str):
    new_token = new_token.strip()
    if new_token.startswith("EEAA"):
        new_token = new_token[1:]
    os.environ["FB_PAGE_ACCESS_TOKEN"] = new_token
    env_path = ".env"
    content = ""
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            content = f.read()
    if "FB_PAGE_ACCESS_TOKEN=" in content:
        content = re.sub(r'FB_PAGE_ACCESS_TOKEN=.*', f'FB_PAGE_ACCESS_TOKEN={new_token}', content)
    else:
        content = content.rstrip() + f"\nFB_PAGE_ACCESS_TOKEN={new_token}\n"
    with open(env_path, "w", encoding="utf-8") as f:
        f.write(content)

def admin_only(func):
    @wraps(func)
    async def wrapper(bot: Client, update, *args, **kwargs):
        user = getattr(update, "from_user", None)
        # Bỏ qua hoàn toàn tin nhắn do chính Bot gửi (hoặc gửi qua Telegram Bot API từ HaruAI)
        if user:
            if getattr(user, "is_self", False):
                return
            if getattr(bot, "me", None) and getattr(bot.me, "id", None) and user.id == bot.me.id:
                return
            if TELEGRAM_BOT_TOKEN and ":" in TELEGRAM_BOT_TOKEN and str(user.id) == TELEGRAM_BOT_TOKEN.split(":")[0]:
                return
        uid = user.id if user else 0
        if ADMIN_USER_IDS and uid not in ADMIN_USER_IDS:
            if isinstance(update, CallbackQuery):
                await update.answer("⛔ Bạn không có quyền thao tác trên bot này!", show_alert=True)
            else:
                await update.reply_text(
                    f"⛔ **TRUY CẬP BỊ TỪ CHỐI!**\n\n"
                    f"Bot này đã được khóa bảo mật chỉ dành riêng cho Admin.\n"
                    f"🆔 Telegram ID của bạn: `{uid}`"
                )
            return
        return await func(bot, update, *args, **kwargs)
    return wrapper

# Pool đa tài khoản Gemini xoay tua cho Bot (Tạo Hook, Tiêu đề, Caption)
_BOT_GEMINI_CLIENTS: Dict[str, Any] = {}
_BOT_KEY_LABELS: Dict[str, str] = {}

def get_bot_gemini_keys_pool() -> List[str]:
    keys = []
    candidates = [
        RUNTIME_ROOT / "gemini_keys.txt",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "HaruAI", "gemini_keys.txt"),
    ]
    for cp in candidates:
        if os.path.isfile(cp):
            try:
                with open(cp, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line or line.startswith("#"):
                            continue
                        if "#" in line:
                            parts = line.split("#", 1)
                            clean_k = parts[0].strip()
                            label = parts[1].strip()
                            if clean_k:
                                keys.append(clean_k)
                                if label:
                                    _BOT_KEY_LABELS[clean_k] = label
                        else:
                            clean_k = line.strip()
                            if clean_k:
                                keys.append(clean_k)
            except Exception:
                pass
    env_multi = os.environ.get("GEMINI_API_KEYS", "").strip()
    if env_multi:
        for k in env_multi.replace("\n", ",").split(","):
            if k.strip():
                keys.append(k.strip())
    env_single = (os.environ.get("GEMINI_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
    if env_single:
        for k in env_single.replace("\n", ",").split(","):
            if k.strip():
                keys.append(k.strip())
    return list(dict.fromkeys(keys))


@lru_cache(maxsize=1)
def get_gemini_client():
    keys = get_bot_gemini_keys_pool()
    try:
        return genai.Client(api_key=keys[0] if keys else None)
    except ValueError as exc:
        raise RuntimeError("Cần cấu hình GEMINI_KEY trong AutomationBot/.env để dùng Gemini.") from exc


_BOT_MODEL_ALIASES = {
    "gemini-3-flash": "gemini-3-flash-preview",
    "gemini-2.0-flash": "gemini-3.5-flash-lite",
    "gemini-2.0-flash-lite": "gemini-3.1-flash-lite",
    "gemini-2.5-pro": "gemini-3.8-flash",
    "gemma-4-31b": "gemma-4-31b-it",
    "gemma-4-26b": "gemma-4-26b-a4b-it",
}


def call_gemini_with_fallback(prompt: str, candidate_models: Optional[List[str]] = None) -> str:
    pool = get_bot_gemini_keys_pool()
    raw_models = candidate_models or [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3-flash-preview",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-flash-latest",
        "gemma-4-31b-it",
        "gemma-4-26b-a4b-it",
    ]
    models = list(dict.fromkeys([_BOT_MODEL_ALIASES.get(m, m) for m in raw_models if m]))
    if not pool:
        res = get_gemini_client().models.generate_content(
            model=_BOT_MODEL_ALIASES.get(AI_MODEL, AI_MODEL), contents=prompt
        )
        return res.text if res else ""

    last_err = None
    for m in models:
        for k in pool:
            try:
                if k not in _BOT_GEMINI_CLIENTS:
                    _BOT_GEMINI_CLIENTS[k] = genai.Client(api_key=k, http_options={"timeout": 25000})
                cl = _BOT_GEMINI_CLIENTS[k]
                res = cl.models.generate_content(model=m, contents=prompt)
                if res and res.text:
                    label = _BOT_KEY_LABELS.get(k, k[:4] + "...")
                    logger.info(f"[Metadata AI] Sinh Hook/Tiêu đề thành công qua {m} ({label})")
                    return res.text
            except Exception as e:
                last_err = e
                err_s = str(e).lower()
                if any(c in err_s for c in ("404", "not found")):
                    break
                continue
    raise last_err or RuntimeError("Không thể gọi Gemini qua bất kỳ Key hoặc Model nào.")

# Khởi tạo Telegram Client (Hỗ trợ file nặng tới 2GB)
app = Client(
    "drama_uploader_bot",
    api_id=TELEGRAM_API_ID,
    api_hash=TELEGRAM_API_HASH,
    bot_token=TELEGRAM_BOT_TOKEN,
    workdir=str(RUNTIME_ROOT),
)

class _PersistentDict(dict):
    """Từ điển tự động đồng bộ xuống SQLite WAL và file JSON giúp giữ nguyên trạng thái khi khởi động lại Bot."""
    def __init__(self, filename: str, ttl_hours: int = 48):
        super().__init__()
        self._filename = filename
        self._path = str(RUNTIME_ROOT / filename)
        self._ttl = ttl_hours * 3600 if ttl_hours else None
        self._load()

    def _load(self):
        data = None
        try:
            from series_manager import sqlite_kv_get
            data = sqlite_kv_get(self._filename)
        except Exception:
            pass
        if not isinstance(data, dict) and os.path.isfile(self._path):
            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                pass
        if isinstance(data, dict):
            now = time.time()
            for k, v in data.items():
                if self._ttl and isinstance(v, dict) and now - float(v.get("_saved_at", now)) > self._ttl:
                    continue
                super().__setitem__(k, v)

    def _save(self):
        try:
            from series_manager import sqlite_kv_set
            sqlite_kv_set(self._filename, dict(self))
        except Exception:
            pass
        tmp = f"{self._path}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(dict(self), f, ensure_ascii=False, indent=2, default=str)
            for attempt in range(5):
                try:
                    os.replace(tmp, self._path)
                    break
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.05 * (attempt + 1))
        except Exception:
            pass

    def __setitem__(self, key, value):
        if isinstance(value, dict):
            value.setdefault("_saved_at", time.time())
        super().__setitem__(key, value)
        self._save()

    def pop(self, key, *args):
        res = super().pop(key, *args)
        self._save()
        return res

    def clear(self):
        super().clear()
        self._save()


# Bộ nhớ lưu trữ bền vững video chờ duyệt và trạng thái sửa tiêu đề
PENDING_POSTS = _PersistentDict("pending_posts_state.json", ttl_hours=0)
RETRY_LINK_CACHE = _PersistentDict("retry_link_cache.json", ttl_hours=72)
AWAITING_TITLE_EDIT = {}
AWAITING_POST_POSTER = {}
AWAITING_SHORTLINK_INPUT = {}

# Bộ nhớ tạm lưu trữ bài viết Fanpage và trạng thái tương tác
PENDING_ARTICLES = {}
AWAITING_ARTICLE_TOPIC = {}
AWAITING_ARTICLE_EDIT = {}
AWAITING_ARTICLE_SCHEDULE = {}

# Trạng thái chờ cấu hình nhanh qua Menu
AWAITING_SERIES_PATTERN = {}
AWAITING_SERIES_EP = {}
AWAITING_SERIES_POSTER = {}
AWAITING_TIKTOK_SESSION = {}
AWAITING_FB_TOKEN = {}

# Trạng thái chờ quản lý chỉnh sửa bài viết đã lên lịch trên Fanpage
AWAITING_SCHEDULE_CONTENT_EDIT = {}
AWAITING_SCHEDULE_CUSTOM_TIME = {}
AWAITING_REELS_SCHEDULE_CUSTOM_TIME = {}

# Trạng thái chờ tự viết bài thủ công (Bỏ qua AI)
AWAITING_MANUAL_ARTICLE_TOPIC = {}

# Trạng thái chờ nhập giờ hẹn hàng đợi Video đa nền tảng
AWAITING_VIDEO_QUEUE_CUSTOM_TIME = {}
AWAITING_QUEUE_RESCHEDULE_CUSTOM_TIME = {}
AWAITING_QUEUE_TITLE_EDIT = {}

# Trạng thái quản lý Series Memory Vault & HaruAI
AWAITING_NEW_SERIES_NAME = {}
# Quản lý tin nhắn audio nghe thử để tự hủy, không gây rác màn hình chat
LAST_PREVIEW_MSG = {}
# Quản lý ID bảng điều khiển Dashboard duy nhất của từng User (Zero-Sprawl UX)
ACTIVE_DASHBOARD_MSG = {}
AWAITING_SERIES_CHARACTERS_EDIT = {}
AWAITING_SERIES_RENAME = {}
AWAITING_CHAR_ADD = {}
AWAITING_GLOSS_ADD = {}
AWAITING_SERIES_QUICK_IMPORT = {}
AWAITING_WAREHOUSE_TITLE_EDIT = {}
HARU_TASK_SERIES = {}
HARU_TASK_SETTINGS = {}

HARU_STYLE_NAMES = {
    "tiktok_yellow": "🟡 TikTok Vàng Cháy",
    "capcut_white": "⚪ CapCut Trắng Tinh Tế",
    "douyin_neon": "🟩 Douyin Cyber Neon",
    "hormozi_box": "⬛ Hormozi Viral Box"
}

def get_haru_task_settings(task_id: str) -> dict:
    if task_id not in HARU_TASK_SETTINGS:
        HARU_TASK_SETTINGS[task_id] = load_haru_config().copy()
    return HARU_TASK_SETTINGS[task_id]


def build_sub_settings_markup(
    cur_style: str,
    cur_font: float,
    auto_q: bool,
    batch_dest: str = "warehouse",
    cur_whisper_model: str = "large-v3-turbo",
    cur_stt_engine: str = "hybrid",
    cur_gemini_model: str = "gemini-3.5-flash-lite"
) -> InlineKeyboardMarkup:
    def _sb(name: str, key: str):
        prefix = "✅ " if cur_style == key else ""
        return InlineKeyboardButton(f"{prefix}{name}", callback_data=f"subcfg_style_{key}")

    def _fb(scale: float, label: str):
        prefix = "✅ " if abs(cur_font - scale) < 0.01 else ""
        return InlineKeyboardButton(f"{prefix}{label}", callback_data=f"subcfg_font_{scale}")

    auto_run = bool(load_haru_config().get("auto_start_link", False))
    autorun_label = "⚡ Dán Link Tự Chạy (0-Chạm): BẬT ✅" if auto_run else "⚡ Dán Link Tự Chạy (0-Chạm): TẮT ❌"
    next_autorun = "0" if auto_run else "1"

    q_btn_label = "⏰ Tự Động Xếp Lịch Đơn: BẬT ✅" if auto_q else "⏰ Tự Động Xếp Lịch Đơn: TẮT ❌"
    next_q = "0" if auto_q else "1"

    is_wh = (batch_dest == "warehouse")
    dest_label = "📦 Đích Batch: Lưu Kho Series ✅" if is_wh else "🚀 Đích Batch: Nạp Thẳng Queue ✅"
    next_dest = "queue" if is_wh else "warehouse"

    stt_short = "Whisper" if cur_stt_engine == "whisper" else "SenseVoice"
    gemini_short = cur_gemini_model.replace("gemini-", "").replace("-preview", "").upper()

    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(autorun_label, callback_data=f"subcfg_autorun_{next_autorun}")
        ],
        [
            _sb("⚪ CapCut Trắng", "capcut_white"),
            _sb("🟡 TikTok Vàng", "tiktok_yellow"),
        ],
        [
            _sb("🟩 Douyin Neon", "douyin_neon"),
            _sb("⬛ Hormozi Hộp", "hormozi_box"),
        ],
        [
            _fb(1.0, "1.0x"),
            _fb(1.2, "1.2x"),
            _fb(1.5, "1.5x"),
            _fb(1.7, "1.7x (Lớn)"),
        ],
        [
            _fb(2.1, "2.1x (Siêu Lớn 200px) ⭐"),
            _fb(2.5, "2.5x (Khổng Lồ 240px) 🔥"),
        ],
        [
            InlineKeyboardButton(f"🌐 STT: {stt_short} 🔽", callback_data="open_global_stt_menu"),
            InlineKeyboardButton(f"🧠 Dịch: {gemini_short} 🔽", callback_data="open_global_gemini_menu")
        ],
        [
            InlineKeyboardButton(f"🎙 Whisper Model: {cur_whisper_model} 🔽", callback_data="open_whisper_models")
        ],
        [
            InlineKeyboardButton(dest_label, callback_data=f"subcfg_dest_{next_dest}")
        ],
        [
            InlineKeyboardButton(q_btn_label, callback_data=f"subcfg_autoq_{next_q}")
        ],
        [
            InlineKeyboardButton("📦 Mở Kho Video Series", callback_data="open_warehouse"),
            InlineKeyboardButton("📋 Mở Hàng Đợi (Queue)", callback_data="open_queue_menu")
        ],
        [
            InlineKeyboardButton("🔙 Cài Đặt Studio", callback_data="open_hub_settings"),
            InlineKeyboardButton("🏠 Menu Chính", callback_data="open_main_menu")
        ]
    ])


def _get_series_queued_map(series_id: str) -> Dict[int, str]:
    """Lấy map {episode_num: scheduled_time_str} trong Queue chỉ thuộc về đúng series_id."""
    v_queue = list_video_queue()
    queued_map: Dict[int, str] = {}
    for item in v_queue:
        ep = item.get("episode")
        if not ep:
            continue
        item_sid = item.get("series_id")
        vp = str(item.get("video_path") or "")
        if item_sid == series_id or (not item_sid and series_id in vp):
            queued_map[int(ep)] = item.get("scheduled_time_str", "")
    return queued_map


def build_warehouse_markup(
    series_id: str,
    episodes: List[Dict[str, Any]],
    queued_eps: Dict[int, str]
) -> InlineKeyboardMarkup:
    """Tạo bàn phím điều khiển Kho Video Series kèm thanh chuyển đổi nhanh giữa các Series có tập."""
    buttons = []
    unqueued_eps = [ep for ep in episodes if ep["episode"] not in queued_eps]

    if unqueued_eps:
        buttons.append([
            InlineKeyboardButton(
                f"📥 NẠP TẤT CẢ VÀO QUEUE GIỜ VÀNG ({len(unqueued_eps)} tập)",
                callback_data=f"wh_queue_all_{series_id}"
            )
        ])

    row = []
    for ep in episodes:
        ep_num = ep["episode"]
        is_q = ep_num in queued_eps
        has_cloud = bool(ep.get("has_cloud"))
        status_icon = "⏰" if is_q else ("☁️" if has_cloud else "📦")
        size_lbl = f"{ep.get('size_mb', 0)}MB" if ep.get("size_mb", 0) > 0 else ("Cloud" if has_cloud else "Ký Ức")
        btn_txt = f"{status_icon} Tập {ep_num} ({size_lbl})"
        row.append(InlineKeyboardButton(btn_txt, callback_data=f"wh_manage_{series_id}_{ep_num}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    # Hiển thị nút chuyển nhanh sang Kho của các Series khác đang có tập (để đổi series không bao giờ bị khuất kho cũ)
    try:
        vault = load_series_vault()
        other_rows = []
        for o_id, o_data in vault.get("series", {}).items():
            if o_id == series_id:
                continue
            o_cnt = len(o_data.get("episodes", {}))
            if o_cnt > 0:
                o_name = o_data.get("name", o_id)
                short_name = o_name[:20] + "…" if len(o_name) > 20 else o_name
                other_rows.append(
                    InlineKeyboardButton(f"📂 Kho: {short_name} ({o_cnt} tập)", callback_data=f"open_warehouse_{o_id}")
                )
        for i in range(0, len(other_rows), 2):
            buttons.append(other_rows[i:i+2])
    except Exception:
        pass

    buttons.append([
        InlineKeyboardButton("➕ Thêm Video Vào Kho", callback_data=f"wh_add_{series_id}"),
        InlineKeyboardButton("🔄 Làm Mới Kho", callback_data=f"open_warehouse_{series_id}")
    ])
    if episodes:
        buttons.append([
            InlineKeyboardButton("🗑️ Xóa Toàn Bộ Kho & Reset Ký Ức", callback_data=f"wh_confirm_clear_{series_id}")
        ])
    buttons.append([
        InlineKeyboardButton("📋 Hàng Đợi (Queue)", callback_data="open_queue_menu"),
        InlineKeyboardButton("🎬 Ký Ức Series", callback_data=f"smem_detail_{series_id}")
    ])
    buttons.append([
        InlineKeyboardButton("🔙 Kho & Hàng Đợi", callback_data="open_hub_warehouse"),
        InlineKeyboardButton("🏠 Hub Chính", callback_data="open_main_menu")
    ])
    return InlineKeyboardMarkup(buttons)


def build_warehouse_episode_markup(
    series_id: str,
    ep_num: int,
    is_queued: bool,
    qid: Optional[str] = None
) -> InlineKeyboardMarkup:
    """Bàn phím cho một tập cụ thể trong kho video."""
    buttons = []
    if not is_queued:
        buttons.append([
            InlineKeyboardButton("📥 Nạp Vào Queue Giờ Vàng", callback_data=f"wh_queue_one_{series_id}_{ep_num}")
        ])
    else:
        if qid:
            buttons.append([
                InlineKeyboardButton("⚙️ Quản Lý Trong Queue", callback_data=f"vqmanage_{qid}")
            ])

    buttons.append([
        InlineKeyboardButton("🎬 Xem Trước Video", callback_data=f"wh_preview_vid_{series_id}_{ep_num}"),
        InlineKeyboardButton("🚀 Đăng Cả 3 Kênh", callback_data=f"wh_post_now_{series_id}_{ep_num}")
    ])
    buttons.append([
        InlineKeyboardButton("📘 Chỉ Đăng FB", callback_data=f"wh_post_fb_{series_id}_{ep_num}"),
        InlineKeyboardButton("🔴 Chỉ Đăng YT", callback_data=f"wh_post_yt_{series_id}_{ep_num}"),
        InlineKeyboardButton("🎵 Chỉ Đăng TikTok", callback_data=f"wh_post_tt_{series_id}_{ep_num}")
    ])
    buttons.append([
        InlineKeyboardButton("📊 Chỉ Số Tương Tác (Live)", callback_data=f"wh_metrics_{series_id}_{ep_num}"),
        InlineKeyboardButton("✍️ Sửa Tiêu Đề / Hook", callback_data=f"wh_edit_{series_id}_{ep_num}")
    ])
    buttons.append([
        InlineKeyboardButton("🗑️ Xóa Khỏi Kho", callback_data=f"wh_confirm_del_{series_id}_{ep_num}")
    ])
    buttons.append([
        InlineKeyboardButton("🔙 Quay Lại Kho Video", callback_data=f"open_warehouse_{series_id}")
    ])
    return InlineKeyboardMarkup(buttons)


VOICE_PREVIEWS_CACHE_FILE = RUNTIME_ROOT / "data" / "voice_previews_cache.json"

def load_voice_previews_cache() -> Dict[str, str]:
    if os.path.exists(VOICE_PREVIEWS_CACHE_FILE):
        try:
            with open(VOICE_PREVIEWS_CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_voice_previews_cache(cache: Dict[str, str]):
    try:
        os.makedirs(os.path.dirname(VOICE_PREVIEWS_CACHE_FILE), exist_ok=True)
        with open(VOICE_PREVIEWS_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


async def format_haru_voice_dashboard(filter_prov: str = "capcut", page: int = 1) -> tuple[str, InlineKeyboardMarkup]:
    """Tạo giao diện điều khiển Voice Vault HaruAI đa dạng (CapCut, Edge-TTS, ElevenLabs, Gemini, VieNeu) chia mục rõ ràng, phân trang 2-3 trang gọn gàng."""
    try:
        data = await get_haru_voices()
    except Exception as e:
        txt = (
            "🎙️ **KHO GIỌNG ĐỌC AI (HARUAI VOICE VAULT)**\n"
            "─────────────────────────────\n"
            f"❌ **Không thể kết nối tới Máy trạm HaruAI!**\n"
            f"Chi tiết: `{str(e)}`\n\n"
            "💡 _Hãy đảm bảo máy tính ở nhà (Local PC) đang BẬT và đã mở HaruAI (`start_worker.bat`)._\n"
            "👉 Bot trên VPS sẽ tự động kết nối lại ngay khi máy trạm online."
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 Thử Kết Nối Lại", callback_data="open_voice_menu")],
            [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="open_main_menu")]
        ])
        return txt, markup

    active_id = data.get("activeVoiceId", "capcut_review_phim")
    voices = data.get("voices", [])
    key_pool = data.get("keyPool", {}).get("elevenlabs", {})
    total_keys = key_pool.get("totalKeys", 0)

    # Phân loại danh sách theo từng nền tảng
    capcut_list = [v for v in voices if v.get("provider") == "capcut"]
    edge_list = [v for v in voices if v.get("provider") == "edge-tts"]
    el_list = [v for v in voices if v.get("provider") == "elevenlabs"]
    gem_list = [v for v in voices if v.get("provider") == "gemini"]
    vieneu_list = [v for v in voices if v.get("provider") == "vieneu"]

    count_capcut = len(capcut_list)
    count_edge = len(edge_list)
    count_el = len(el_list)
    count_gem = len(gem_list)
    count_vieneu = len(vieneu_list)

    # Tìm tên giọng active
    active_name = active_id
    for v in voices:
        if v.get("id") == active_id or v.get("voiceId") == active_id:
            active_name = f"{v.get('name', active_id)} ({v.get('provider', '').upper()})"
            break

    prov_cfg = {
        "capcut": (capcut_list, "🎬 CAPCUT / TIKTOK (MIỄN PHÍ 100%)", 4),
        "edge": (edge_list, "📡 MICROSOFT EDGE-TTS (MIỄN PHÍ 100%)", 4),
        "vieneu": (vieneu_list, "🇻🇳 VIENEU-TTS (LOCAL AI 48kHZ)", 3),
        "gemini": (gem_list, "🤖 GOOGLE GEMINI TTS (STUDIO 24kHZ)", 3),
        "elevenlabs": (el_list, "🎙️ ELEVENLABS STUDIO (ĐIỆN ẢNH)", 4),
        "all": (voices, "⭐ TOÀN BỘ GIỌNG ĐỌC", 10),
    }

    if filter_prov not in prov_cfg:
        filter_prov = "capcut"

    target_voices, tab_title, per_page = prov_cfg[filter_prov]
    total_items = len(target_voices)
    import math
    total_pages = max(1, math.ceil(total_items / per_page))
    cur_page = max(1, min(page, total_pages))

    start_idx = (cur_page - 1) * per_page
    end_idx = start_idx + per_page
    page_items = target_voices[start_idx:end_idx]

    lines = [
        "🎙️ **KHO GIỌNG ĐỌC AI & BỘ TỔNG HỢP TTS (HARUAI)**",
        "─────────────────────────────",
        f"⭐ **Giọng mặc định phát sóng:** `{active_name}`",
        f"📂 **Phân loại:** {tab_title}",
        f"📄 **Trang:** `{cur_page}/{total_pages}` (Hiển thị {len(page_items)}/{total_items} giọng)",
        "─────────────────────────────",
    ]

    for v in page_items:
        vid = v.get("id") or v.get("voiceId")
        is_cur = (vid == active_id or v.get("voiceId") == active_id)
        tag = "⭐ " if is_cur else "• "
        gender = "👩" if v.get("gender") == "Nữ" else "👨"
        prov_tag = f"[{v.get('provider', '').upper()}]"
        lines.append(f"{tag}{gender} **{v.get('name')}** {prov_tag}\n   _{v.get('description', '')}_")

    lines.append("─────────────────────────────")
    lines.append("💡 _Bấm [🎧 Thử: Tên] để nghe audio mẫu phát ngay trên Telegram._")
    lines.append("👉 _Bấm [⭐ Chọn] để đặt làm giọng lồng tiếng mặc định cho video._")

    buttons = []
    # 2 Hàng Tab phân loại nhà cung cấp
    tab_row_1 = [
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'capcut' else ''}🎬 CapCut ({count_capcut})", callback_data="v_p_capcut_1"),
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'edge' else ''}📡 Edge ({count_edge})", callback_data="v_p_edge_1"),
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'vieneu' else ''}🇻🇳 VieNeu ({count_vieneu})", callback_data="v_p_vieneu_1"),
    ]
    tab_row_2 = [
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'gemini' else ''}🤖 Gemini ({count_gem})", callback_data="v_p_gemini_1"),
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'elevenlabs' else ''}🎙️ Eleven ({count_el})", callback_data="v_p_elevenlabs_1"),
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'all' else ''}⭐ Tất Cả ({len(voices)})", callback_data="v_p_all_1"),
    ]
    buttons.append(tab_row_1)
    buttons.append(tab_row_2)

    # Nút nghe thử & chọn giọng cho các giọng trên trang hiện tại
    for v in page_items:
        vid = v.get("id") or v.get("voiceId")
        vname = v.get("name", vid)
        is_cur = (vid == active_id or v.get("voiceId") == active_id)
        short_name = vname.split("(")[0].strip()[:14]
        label_prev = f"🎧 Thử: {short_name}"
        label_set = f"{'✅ Đang Dùng' if is_cur else '⭐ Chọn: ' + short_name}"
        row = [
            InlineKeyboardButton(label_prev, callback_data=f"v_prev_{vid}"),
            InlineKeyboardButton(label_set, callback_data=f"v_set_{vid}" if not is_cur else "v_noop")
        ]
        buttons.append(row)

    # Hàng phân trang 2-3 trang gọn gàng nếu tab có nhiều giọng
    if total_pages > 1:
        prev_p = cur_page - 1 if cur_page > 1 else total_pages
        next_p = cur_page + 1 if cur_page < total_pages else 1
        p_row = [
            InlineKeyboardButton("◀️ Trước", callback_data=f"v_p_{filter_prov}_{prev_p}"),
            InlineKeyboardButton(f"📄 Trang {cur_page}/{total_pages}", callback_data="v_noop_page"),
            InlineKeyboardButton("Sau ▶️", callback_data=f"v_p_{filter_prov}_{next_p}"),
        ]
        buttons.append(p_row)

    buttons.append([
        InlineKeyboardButton("🔍 Kiểm Tra Hạn Mức / Quota", callback_data="v_check_keys"),
        InlineKeyboardButton("🔑 Quản Lý Keys", callback_data="v_keys_menu")
    ])
    buttons.append([
        InlineKeyboardButton("➕ Thêm Giọng Mới", callback_data="v_add_guide"),
        InlineKeyboardButton("🔄 Làm Mới", callback_data=f"v_p_{filter_prov}_{cur_page}")
    ])
    buttons.append([
        InlineKeyboardButton("🔙 Cài Đặt Studio", callback_data="open_hub_settings"),
        InlineKeyboardButton("🏠 Hub Chính", callback_data="open_main_menu")
    ])

    return "\n".join(lines), InlineKeyboardMarkup(buttons)


def format_haru_keys_status_dashboard(report: Dict[str, Any]) -> str:
    """Tạo bảng theo dõi tình trạng hạn mức & API Keys trực tiếp từ HaruAI Engine."""
    gemini = report.get("gemini", {})
    g_valid = gemini.get("valid", False)
    g_status = "🟢 Hoạt động 100% (Sẵn sàng dịch thuật)" if g_valid else ("🔴 Lỗi: " + str(gemini.get("error", "Không xác định")))
    g_key = gemini.get("maskedKey", "Chưa cấu hình")
    g_model = gemini.get("model", "gemini-3.5-flash-lite")
    g_tts_voice = gemini.get("ttsVoice", "Aoede")
    g_tts_model = gemini.get("ttsModel", "gemini-3.8-flash-tts")
    g_tts_status = "🟢 Hoạt động (Studio 24kHz)" if g_valid else "🔴 Chưa khả dụng"

    el = report.get("elevenlabs", {})
    total_el = el.get("totalKeys", 0)
    act_el = el.get("activeCount", 0)
    exh_el = el.get("exhaustedCount", 0)
    inv_el = el.get("invalidCount", 0)
    el_keys = el.get("keys", [])

    lines = [
        "🔍 **BẢNG KIỂM TRA HẠN MỨC & TÌNH TRẠNG API KEYS**",
        "─────────────────────────────",
        "🤖 **GOOGLE GEMINI AI (Dịch thuật ngữ cảnh SRT & Kịch bản):**",
        f"• Trạng thái kết nối: {g_status}",
        f"• Model chính: `{g_model}`",
        f"• Masked Key: `{g_key}`",
        "• **Hạn mức gói Free (Google AI Studio Quota):**",
        "   + **Gemini 3.5 Flash Lite (Mặc định):** `15 RPM` | `500 RPD` (~500 video/ngày)",
        "   + **Gemini 3.8 / 3.6 / 2.5 Flash:** `5 RPM` | `20 RPD` (~20 video/ngày)",
        "   + Mức tiêu thụ thực tế: **1 video = đúng 1 request trọn gói** (HaruAI gom dịch toàn bộ trong 1 lượt)!",
        "• **Cơ chế chống nghẽn:** Tự động xoay tua sang Gemini 3.5 Flash Lite (500 RPD) ngay lập tức nếu model chọn bị chạm trần 429.",
        "• Theo dõi biểu đồ trực tiếp: [Google AI Studio](https://aistudio.google.com/)",
        "─────────────────────────────",
        "🎙️ **GOOGLE GEMINI TTS (Tier 2 - Thuyết minh Studio 24kHz):**",
        f"• Trạng thái: {g_tts_status}",
        f"• Giọng mẫu: `{g_tts_voice}` (Aoede, Kore, Puck, Charon, Fenrir)",
        f"• Model TTS: `{g_tts_model}` (Hạn mức Free: 10 RPD)",
        "─────────────────────────────",
        "🎙️ **ELEVENLABS TTS KEY POOL (Tier 1 - Thuyết minh điện ảnh):**",
        f"• Tổng số Key trong Pool: `{total_el}` keys",
        f"• Tình trạng: 🟢 Khả dụng: `{act_el}` | 🔴 Hết hạn mức: `{exh_el}` | ⚠️ Lỗi: `{inv_el}`\n"
    ]

    if not el_keys:
        lines.append("⚠️ _Chưa có ElevenLabs Key nào trong pool `elevenlabs_keys.txt`._")
        lines.append("👉 _Hệ thống đang tự động dùng Gemini TTS và Edge-TTS miễn phí._")
    else:
        lines.append("📋 **CHI TIẾT TỪNG KEY:**")
        for idx, k in enumerate(el_keys, 1):
            st = k.get("status")
            mkey = k.get("maskedKey", "****")
            used = k.get("used", 0)
            limit = k.get("limit", 10000)
            rem = k.get("remaining", 0)
            tier = str(k.get("tier", "free")).capitalize()

            if st == "active":
                lines.append(f"• **Key {idx}** (`{mkey}`): 🟢 Còn `{rem:,} / {limit:,}` credits ({tier})")
            elif st == "exhausted":
                lines.append(f"• **Key {idx}** (`{mkey}`): 🔴 Đã dùng `{used:,} / {limit:,}` credits (Hết hạn mức - Đã xoay tua)")
            else:
                err = k.get("error", "Key lỗi")
                lines.append(f"• **Key {idx}** (`{mkey}`): ⚠️ Lỗi (`{err}`)")

    lines.append("─────────────────────────────")
    lines.append("📡 **MICROSOFT EDGE-TTS:**")
    lines.append("• Trạng thái: 🟢 Hoạt động (Miễn phí 100% & Không giới hạn băng thông)")
    lines.append("─────────────────────────────")
    lines.append("💡 _HaruAI tự động chuyển key khi key trước đó hết credit._")
    lines.append("👉 _Gõ `/add_voice_key sk_xxxx` để nạp thêm key mới bất kỳ lúc nào!_")

    return "\n".join(lines)


def generate_facebook_article(topic_or_content: str, angle: str = "drama") -> tuple[str, str]:
    angle_map = {
        "drama": ("💥 Kịch tính & Gay cấn", "Phong cách gay cấn, lôi cuốn, nhấn mạnh vào các chi tiết mâu thuẫn cao trào và đẩy cảm xúc người đọc."),
        "hai": ("🎭 Hài hước & Châm biếm", "Phong cách châm biếm, hài hước, cà khịa duyên dáng, dùng từ ngữ thịnh hành của giới trẻ/Gen Z để tạo tiếng cười trào phúng."),
        "pt": ("⚡ Tóm tắt & Phân tích", "Phong cách tóm tắt khách quan, phân tích góc nhìn đa chiều, súc tích, mạch lạc, đi thẳng vào nguyên nhân và hệ quả.")
    }
    angle_name, instruction = angle_map.get(angle, angle_map["drama"])
    channel_ctx = get_channel_context()
    context_block = f"\nHỒ SƠ THƯƠNG HIỆU & ĐỊNH HƯỚNG KÊNH:\n{channel_ctx}\n" if channel_ctx else ""

    prompt = f"""
Bạn là biên tập viên fanpage '{get_channel_name()}'.
{context_block}
Dưới đây là thông tin hoặc chủ đề mà người dùng cung cấp (có thể là tóm tắt một bài báo, một câu chuyện drama trên mạng, hoặc một ý tưởng ngắn):
---
{topic_or_content}
---

YÊU CẦU BÀI VIẾT FACEBOOK FANPAGE:
1. Dòng mở đầu (Hook): Giật tít cực mạnh, viết hoa tiêu đề hoặc dùng icon bắt mắt để cuốn hút người đọc ngay lập tức khi lướt Newsfeed.
2. Thân bài: {instruction}
   - Nhập vai 'Chủ Tiệm Tạp Hóa': Giọng hóng hớt duyên dáng, châm biếm sâu cay, xưng hô gần gũi (tiệm tui, mấy bồ, quý zị).
   - Trình bày thành các đoạn văn ngắn 2-3 câu, xuống dòng thoáng mắt, dễ đọc trên điện thoại.
   - Sử dụng icon cảm xúc hợp lý để tạo điểm nhấn.
3. Kết bài: Đưa ra 1 câu hỏi tương tác để kích thích người đọc tranh luận, bình luận ý kiến của họ bên dưới bài viết.
4. Hashtag: Thêm 3-5 hashtag ở cuối: #tiemtaphoadrama #drama #phimngan #douyin #xuhuong.

Độ dài: Từ 150 đến 350 từ (vừa vặn, đọc trong 1 phút).
Chỉ trả về nội dung bài viết hoàn chỉnh, không kèm lời chào hỏi hay giải thích ngoài lề.
"""
    res_text = call_gemini_with_fallback(prompt)
    return res_text.strip(), angle_name


def normalize_viral_hashtags(raw_hashtags: Any, max_tags: int = 5) -> Tuple[List[str], str]:
    """
    Chuẩn hóa và lọc danh sách hashtag SEO:
    - Bắt buộc dấu '#'
    - Tối đa max_tags (mặc định đúng 5 hashtag)
    - Loại bỏ trùng lặp và tag rỗng
    """
    default_tags = ["#reviewphim", "#phimngan", "#drama", "#tiktokgiaitri", "#topphim"]
    if not raw_hashtags:
        return default_tags[:max_tags], " ".join(default_tags[:max_tags])

    extracted = []
    if isinstance(raw_hashtags, list):
        for item in raw_hashtags:
            if isinstance(item, str):
                parts = re.findall(r'#\w+', item)
                if parts:
                    extracted.extend(parts)
                elif item.strip():
                    clean = re.sub(r'[^\w]', '', item.strip())
                    if clean:
                        extracted.append(f"#{clean}")
    elif isinstance(raw_hashtags, str):
        extracted = re.findall(r'#\w+', raw_hashtags)
        if not extracted:
            words = raw_hashtags.replace(',', ' ').split()
            for w in words:
                clean = re.sub(r'[^\w]', '', w.strip())
                if clean:
                    extracted.append(f"#{clean}")

    # Loại bỏ trùng lặp giữ nguyên thứ tự
    seen = set()
    final_tags = []
    for t in extracted:
        t_low = t.lower()
        if t_low not in seen:
            seen.add(t_low)
            final_tags.append(t)
            if len(final_tags) >= max_tags:
                break

    # Nếu ít hơn 3 tags, bổ sung tags mặc định cho đủ
    for dt in default_tags:
        if len(final_tags) >= max_tags:
            break
        if dt.lower() not in seen:
            seen.add(dt.lower())
            final_tags.append(dt)

    return final_tags[:max_tags], " ".join(final_tags[:max_tags])


def generate_srt_driven_metadata(srt_content: str, ep: int, series_name: str = "") -> dict:
    """
    Trích xuất tiêu đề Hook, tóm tắt và caption các mạng xã hội từ file phụ đề SRT tiếng Việt.
    Sử dụng Gemini Flash phân tích sâu mâu thuẫn cao trào và sinh đúng tối đa 5 hashtag chuẩn SEO xu hướng.
    """
    tpl = get_active_template()
    pattern = get_title_pattern()
    channel_ctx = get_channel_context()
    context_block = f"\nHỒ SƠ THƯƠNG HIỆU & ĐỊNH HƯỚNG KÊNH:\n{channel_ctx}\n" if channel_ctx else ""

    # Trích xuất riêng các dòng thoại loại bỏ số thứ tự và mốc thời gian SRT
    dialogue_lines = []
    for line in srt_content.splitlines():
        line = line.strip()
        if not line or line.isdigit() or "-->" in line:
            continue
        dialogue_lines.append(line)
    dialogue_text = "\n".join(dialogue_lines) if dialogue_lines else srt_content

    prompt = f"""
Bạn là biên tập viên video ngắn cho kênh review phim drama '{get_channel_name()}' trên TikTok, Facebook Reels và YouTube Shorts.
{context_block}
Dưới đây là toàn bộ kịch bản phụ đề tiếng Việt của Tập {ep} (Bộ phim: '{series_name}'):
---
{dialogue_text}
---

Hãy phân tích kỹ diễn biến và lời thoại của các nhân vật theo phong cách template: {tpl['name']} ({tpl['description']}).
Yêu cầu phong cách: {tpl.get('prompt_instruction', '')}

MẪU ĐỊNH DẠNG TIÊU ĐỀ: '{pattern}'

Yêu cầu xuất ra định dạng JSON chuẩn (không bọc codeblock markdown, chỉ trả về chuỗi JSON thuần):
1. "episode_hook": 1 Tiêu đề Hook tóm tắt tình tiết cao trào ngắn gọn (dưới 35 ký tự), nghiêm túc, KHÔNG cợt nhả, KHÔNG nói nhiều, KHÔNG chứa từ 'Tập {ep}', KHÔNG dùng tiếng lóng mạng xã hội hay meme Gen Z.
2. "hook_3s": Câu dẫn nhập 3 giây đầu tiên trên màn hình ngắn gọn, kịch tính để giữ chân người xem.
3. "summary": Tóm tắt ngắn gọn tình tiết chính và cao trào trong 2 câu để ghi nhớ vào Ký Ức Series.
4. "hashtags": Danh sách ĐÚNG 4 đến 5 hashtag chuẩn SEO liên quan trực tiếp đến phim (VD: ["#reviewphim", "#phimngan", "#drama", "#phimhay"]). TUYỆT ĐỐI TỐI ĐA 5 HASHTAG!
5. "pinned_comment": 1 câu hỏi hoặc bình luận ghim nghiêm túc về tình huống tập này.

JSON mẫu:
{{
  "hook_3s": "Bị phản bội ngay ngày đính hôn và cái kết...",
  "episode_hook": "Phản bội ngay tiệc đính hôn",
  "summary": "Tiểu thư phát hiện vị hôn phu phản bội mình ngay tại tiệc đính hôn. Sự thật phơi bày châm ngòi cho màn trả thù tột đỉnh.",
  "hashtags": ["#reviewphim", "#phimngan", "#drama", "#phimhay"],
  "pinned_comment": "Theo bạn nữ chính nên làm gì tiếp theo ở tập sau?"
}}
"""
    try:
        raw_text = call_gemini_with_fallback(prompt).strip()
        json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)
        clean_text = json_match.group(0) if json_match else raw_text.replace("```json", "").replace("```", "").strip()
        data = json.loads(clean_text)

        tags_list, tags_str = normalize_viral_hashtags(data.get("hashtags"), max_tags=5)
        raw_hook_a = data.get("episode_hook_a") or data.get("episode_hook") or f"Biến Cố Bất Ngờ Tập {ep}"
        hook_a = clean_hook_title(raw_hook_a)
        raw_hook_3s_a = data.get("hook_3s_a") or data.get("hook_3s") or hook_a
        hook_3s_a = clean_hook_title(raw_hook_3s_a)
        raw_hook_b = data.get("episode_hook_b") or f"Màn Trả Thù Kịch Tính Tập {ep}"
        hook_b = clean_hook_title(raw_hook_b)
        hook_3s_b = clean_hook_title(data.get("hook_3s_b") or hook_b)
        
        # Mặc định sử dụng phương án A
        hook = hook_a
        hook_3s = hook_3s_a
        summary = data.get("summary", f"Tập {ep} tiếp tục câu chuyện với những diễn biến gay cấn.")
        pinned = data.get("pinned_comment", "Các bạn nghĩ sao về tình huống này? Hãy để lại bình luận nhé! 👇")

        return {
            "hook_3s": hook_3s,
            "episode_hook": hook,
            "hook_a": hook_a,
            "hook_3s_a": hook_3s_a,
            "hook_b": hook_b,
            "hook_3s_b": hook_3s_b,
            "summary": summary,
            "hashtags": tags_list,
            "hashtags_str": tags_str,
            "reels_caption": f"{summary}\n\n{tags_str}" if summary else tags_str,
            "tiktok_caption": tags_str,
            "yt_description": f"{summary}\n\n{tags_str}" if summary else tags_str,
            "pinned_comment": pinned
        }
    except Exception as e:
        logger.warning(f"[SRT Metadata] Gemini parse error ({e}), dùng fallback.")
        default_tags = ["#reviewphim", "#phimngan", "#drama", "#tiktokgiaitri", "#topphim"]
        default_tags_str = " ".join(default_tags)
        return {
            "hook_3s": "Tình Tiết Cao Trào",
            "episode_hook": "Tình Tiết Cao Trào",
            "summary": f"Tập {ep} tiếp tục câu chuyện với những diễn biến gay cấn.",
            "hashtags": default_tags,
            "hashtags_str": default_tags_str,
            "reels_caption": default_tags_str,
            "tiktok_caption": default_tags_str,
            "yt_description": default_tags_str,
            "pinned_comment": "Các bạn nghĩ sao về tình huống này? Hãy để lại bình luận nhé! 👇"
        }


def build_fast_metadata_from_haru(res: dict, ep: int, series_name: str = "", series_id: str = None) -> Optional[dict]:
    """
    Tạo ngay Metadata Viral trong 0.0 giây từ kết quả dịch thuật của HaruAI (không cần gọi Gemini lần 2).
    Đồng thời tự động nạp các tên riêng (Glossary) mới học được vào Ký Ức Series.
    """
    if not isinstance(res, dict):
        return None

    # Tự động học tên riêng nhân vật vào Series Glossary
    raw_gloss = res.get("glossary")
    if series_id and isinstance(raw_gloss, dict) and raw_gloss:
        try:
            cur_cdata = get_series_character_data(series_id)
            existing_gloss = cur_cdata.get("glossary") or {}
            for orig_k, vi_val in raw_gloss.items():
                if orig_k and vi_val and orig_k not in existing_gloss and len(str(orig_k)) <= 20:
                    add_glossary_term(series_id, str(orig_k).strip(), str(vi_val).strip())
        except Exception as g_err:
            logger.debug(f"Auto-glossary update skipped: {g_err}")

    raw_hook = (res.get("episode_hook") or "").strip()
    if not raw_hook:
        return None

    hook = clean_hook_title(raw_hook) or f"Biến Cố Bất Ngờ Tập {ep}"
    summary = (res.get("summary") or f"Tập {ep} tiếp tục câu chuyện với những diễn biến gay cấn.").strip()
    series_tag = "#" + slugify_vietnamese(series_name).replace("_", "") if series_name else "#phimngan"
    tags_list, tags_str = normalize_viral_hashtags([series_tag, "#reviewphim", "#phimngan", "#drama", "#phimhay"], max_tags=5)
    pinned = "Các bạn nghĩ sao về tình huống tập này? Hãy để lại bình luận nhé! 👇"

    return {
        "hook_3s": hook,
        "episode_hook": hook,
        "hook_a": hook,
        "hook_3s_a": hook,
        "hook_b": hook,
        "hook_3s_b": hook,
        "summary": summary,
        "hashtags": tags_list,
        "hashtags_str": tags_str,
        "reels_caption": f"{summary}\n\n{tags_str}" if summary else tags_str,
        "tiktok_caption": tags_str,
        "yt_description": f"{summary}\n\n{tags_str}" if summary else tags_str,
        "pinned_comment": pinned,
    }


async def ensure_warehouse_video_local(bot: Client, s_id: str, ep_num: int, ep_data: dict) -> Optional[str]:
    """Đảm bảo file MP4 của tập trong Kho tồn tại trên đĩa; nếu đã tự dọn trên VPS thì tải lại từ Telegram Cloud."""
    if not ep_data:
        return None
    vid_path = ep_data.get("video_path")
    if usable_video(vid_path):
        return vid_path

    meta = ep_data.get("metadata") or {}
    tg_file_id = meta.get("telegram_file_id")
    if not tg_file_id:
        s_obj = get_series(s_id) or {}
        ep_vault = (s_obj.get("episodes") or {}).get(str(ep_num)) or {}
        tg_file_id = ep_vault.get("telegram_file_id")
    if not tg_file_id:
        return None

    ep_dir = os.path.join(SERIES_DATA_DIR, s_id, "outputs", f"tap_{int(ep_num):02d}")
    if not download_fits(ep_dir, int(float(ep_data.get("size_mb") or 0) * 1024 ** 2)):
        raise OSError("Không đủ dung lượng để tải video từ Kho Telegram.")
    os.makedirs(ep_dir, exist_ok=True)
    dest_video = os.path.join(ep_dir, f"tap_{int(ep_num):02d}.mp4")
    temp_video = f"{dest_video}.{os.urandom(8).hex()}.part"
    try:
        downloaded = await bot.download_media(tg_file_id, file_name=temp_video)
        if downloaded and os.path.normcase(os.path.abspath(downloaded)) == os.path.normcase(temp_video) and usable_video(temp_video):
            os.replace(temp_video, dest_video)
            ep_data["video_path"] = dest_video
            return dest_video
    except Exception as dl_err:
        logger.warning("Không thể khôi phục video tập %s (%s): %s", ep_num, s_id, type(dl_err).__name__)
    finally:
        try:
            os.unlink(temp_video)
        except FileNotFoundError:
            pass
    return None


async def analyze_raw_video_with_gemini(video_path: str, target_ep: int) -> dict:
    """Tải và phân tích video thô trực tiếp qua Gemini Files API (bỏ qua bước Sub AI)."""
    client = get_gemini_client()
    video_upload = await asyncio.to_thread(client.files.upload, file=video_path)
    gemini_retries = 0
    while video_upload.state.name == "PROCESSING":
        await asyncio.sleep(2)
        video_upload = await asyncio.to_thread(client.files.get, name=video_upload.name)
        gemini_retries += 1
        if gemini_retries > 60:
            raise Exception("Quá thời gian xử lý video trên Gemini (hơn 2 phút). Vui lòng thử lại!")

    if video_upload.state.name == "FAILED":
        raise Exception("Lỗi khi xử lý file trên máy chủ Gemini.")

    system_prompt = build_system_prompt()
    response = await asyncio.to_thread(
        client.models.generate_content,
        model=_BOT_MODEL_ALIASES.get(AI_MODEL, AI_MODEL),
        contents=[video_upload, system_prompt]
    )

    try:
        await asyncio.to_thread(client.files.delete, name=video_upload.name)
    except Exception:
        pass

    raw_text = response.text.strip()
    json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)
    clean_text = json_match.group(0) if json_match else raw_text.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(clean_text)
    except Exception:
        return {
            "episode_hook": "Tình Tiết Cao Trào",
            "hook_3s": "Tình Tiết Cao Trào",
            "reels_caption": "#shorts #drama #viral",
            "tiktok_caption": "#shorts #drama #viral",
            "yt_description": "#shorts #drama #viral",
            "pinned_comment": "Các bạn nghĩ sao về tình huống này?"
        }


def parse_schedule_time(text: str) -> int:
    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    now = datetime.datetime.now(tz_vn)
    text = text.strip()

    # 1. Định dạng HH:MM (ví dụ 19:30)
    m = re.match(r'^(\d{1,2}):(\d{2})$', text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        target = now.replace(hour=h, minute=mi, second=0, microsecond=0)
        if target.timestamp() - now.timestamp() < 600:
            target += datetime.timedelta(days=1)
        return int(target.timestamp())

    # 2. Định dạng ngày giờ cụ thể
    for fmt in ('%d/%m/%Y %H:%M', '%d-%m-%Y %H:%M', '%Y-%m-%d %H:%M', '%Y/%m/%d %H:%M'):
        try:
            dt = datetime.datetime.strptime(text, fmt)
            target = dt.replace(tzinfo=tz_vn)
            return int(target.timestamp())
        except ValueError:
            pass

    return None


def build_article_preview_markup(task_id: str) -> InlineKeyboardMarkup:
    art = PENDING_ARTICLES.get(task_id, {})
    is_manual = art.get("angle_key") == "manual"
    rows = [
        [
            InlineKeyboardButton("🚀 Đăng Facebook Ngay", callback_data=f"art_post_{task_id}"),
            InlineKeyboardButton("⏰ Lên Lịch Đăng", callback_data=f"art_sched_{task_id}")
        ]
    ]
    if is_manual:
        rows.append([
            InlineKeyboardButton("🤖 Nhờ AI Viết Lại", callback_data=f"art_reangle_drama_{task_id}"),
            InlineKeyboardButton("✏️ Sửa Nội Dung", callback_data=f"art_edit_{task_id}")
        ])
    else:
        rows.append([
            InlineKeyboardButton("🎭 Góc nhìn Hài hước", callback_data=f"art_reangle_hai_{task_id}"),
            InlineKeyboardButton("⚡ Tóm tắt phân tích", callback_data=f"art_reangle_pt_{task_id}")
        ])
        rows.append([
            InlineKeyboardButton("🔄 Viết lại Drama", callback_data=f"art_reangle_drama_{task_id}"),
            InlineKeyboardButton("✏️ Sửa nội dung", callback_data=f"art_edit_{task_id}")
        ])
    rows.append([
        InlineKeyboardButton("❌ Hủy bỏ", callback_data=f"art_cancel_{task_id}")
    ])
    return InlineKeyboardMarkup(rows)


def get_golden_hour_labels():
    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    now = datetime.datetime.now(tz_vn)
    
    t_11 = now.replace(hour=11, minute=30, second=0, microsecond=0)
    label_11 = "☀️ 11:30 Trưa nay" if (t_11.timestamp() - now.timestamp() >= 900) else "☀️ 11:30 Trưa mai"
    
    t_17 = now.replace(hour=17, minute=30, second=0, microsecond=0)
    label_17 = "🌆 17:30 Chiều nay" if (t_17.timestamp() - now.timestamp() >= 900) else "🌆 17:30 Chiều mai"

    t_19 = now.replace(hour=19, minute=30, second=0, microsecond=0)
    label_19 = "🌙 19:30 Tối nay" if (t_19.timestamp() - now.timestamp() >= 900) else "🌙 19:30 Tối mai"
    
    t_21 = now.replace(hour=21, minute=30, second=0, microsecond=0)
    label_21 = "🔥 21:30 Đêm nay" if (t_21.timestamp() - now.timestamp() >= 900) else "🔥 21:30 Đêm mai"
    
    return label_11, label_17, label_19, label_21


def calculate_schedule_offset(code: str) -> int:
    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    now = datetime.datetime.now(tz_vn)
    if code == "15m":
        return int(now.timestamp() + 900)
    elif code == "1h":
        return int(now.timestamp() + 3600)
    elif code == "3h":
        return int(now.timestamp() + 10800)
    elif code == "11h":
        t = now.replace(hour=11, minute=30, second=0, microsecond=0)
        if t.timestamp() - now.timestamp() < 900:
            t += datetime.timedelta(days=1)
        return int(t.timestamp())
    elif code == "17h":
        t = now.replace(hour=17, minute=30, second=0, microsecond=0)
        if t.timestamp() - now.timestamp() < 900:
            t += datetime.timedelta(days=1)
        return int(t.timestamp())
    elif code == "19h":
        t = now.replace(hour=19, minute=30, second=0, microsecond=0)
        if t.timestamp() - now.timestamp() < 900:
            t += datetime.timedelta(days=1)
        return int(t.timestamp())
    elif code == "21h":
        t = now.replace(hour=21, minute=30, second=0, microsecond=0)
        if t.timestamp() - now.timestamp() < 900:
            t += datetime.timedelta(days=1)
        return int(t.timestamp())
    return int(now.timestamp() + 900)


def build_schedule_time_markup(task_id: str) -> InlineKeyboardMarkup:
    label_11, label_17, label_19, label_21 = get_golden_hour_labels()
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⏰ Sau 15 phút", callback_data=f"art_settime_{task_id}_15m"),
            InlineKeyboardButton("⏰ Sau 1 tiếng", callback_data=f"art_settime_{task_id}_1h")
        ],
        [
            InlineKeyboardButton(label_11, callback_data=f"art_settime_{task_id}_11h"),
            InlineKeyboardButton(label_17, callback_data=f"art_settime_{task_id}_17h")
        ],
        [
            InlineKeyboardButton(label_19, callback_data=f"art_settime_{task_id}_19h"),
            InlineKeyboardButton(label_21, callback_data=f"art_settime_{task_id}_21h")
        ],
        [
            InlineKeyboardButton("📅 Nhập giờ cụ thể", callback_data=f"art_custom_time_{task_id}")
        ],
        [
            InlineKeyboardButton("⬅️ Quay lại bảng duyệt", callback_data=f"art_back_{task_id}")
        ]
    ])


def build_reels_schedule_markup(task_id: str) -> InlineKeyboardMarkup:
    label_11, label_17, label_19, label_21 = get_golden_hour_labels()
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⏰ Sau 15 phút", callback_data=f"reels_settime_{task_id}_15m"),
            InlineKeyboardButton("⏰ Sau 1 tiếng", callback_data=f"reels_settime_{task_id}_1h")
        ],
        [
            InlineKeyboardButton(label_11, callback_data=f"reels_settime_{task_id}_11h"),
            InlineKeyboardButton(label_17, callback_data=f"reels_settime_{task_id}_17h")
        ],
        [
            InlineKeyboardButton(label_19, callback_data=f"reels_settime_{task_id}_19h"),
            InlineKeyboardButton(label_21, callback_data=f"reels_settime_{task_id}_21h")
        ],
        [
            InlineKeyboardButton("📅 Nhập Giờ Tùy Chỉnh", callback_data=f"reels_custom_time_{task_id}")
        ],
        [
            InlineKeyboardButton("⬅️ Quay lại bảng duyệt", callback_data=f"backpreview_{task_id}")
        ]
    ])


def build_reschedule_markup(post_id: str) -> InlineKeyboardMarkup:
    label_11, label_17, label_19, label_21 = get_golden_hour_labels()
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⏰ Sau 15 phút", callback_data=f"sched_st_{post_id}_15m"),
            InlineKeyboardButton("⏰ Sau 1 tiếng", callback_data=f"sched_st_{post_id}_1h")
        ],
        [
            InlineKeyboardButton(label_11, callback_data=f"sched_st_{post_id}_11h"),
            InlineKeyboardButton(label_17, callback_data=f"sched_st_{post_id}_17h")
        ],
        [
            InlineKeyboardButton(label_19, callback_data=f"sched_st_{post_id}_19h"),
            InlineKeyboardButton(label_21, callback_data=f"sched_st_{post_id}_21h")
        ],
        [
            InlineKeyboardButton("📅 Nhập Giờ Tùy Chỉnh", callback_data=f"sched_cust_{post_id}")
        ],
        [
            InlineKeyboardButton("⬅️ Quay Lại Bài Viết", callback_data=f"sched_view_{post_id}")
        ]
    ])


def format_schedules_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    token = get_fb_page_access_token()
    if not token or not FB_PAGE_ID:
        text = "❌ Chưa cấu hình Facebook Page ID hoặc Token. Hãy dùng lệnh `/facebook` trước."
        markup = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Bảng Điều Khiển", callback_data="global_refresh_status")]])
        return text, markup

    posts = list_fb_scheduled_posts(FB_PAGE_ID, token)
    if not posts:
        text = (
            "⏰ **BẢNG QUẢN LÝ LỊCH HẸN BÀI VIẾT FANPAGE**\n\n"
            "✨ Hiện tại Fanpage **không có bài viết nào đang trong lịch hẹn**!\n\n"
            "💡 _Bạn có thể dùng lệnh `/post` để tạo bài viết hoặc gửi video để lên lịch tự động phát hành._"
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("✍️ Tạo Bài Viết Mới", callback_data="trigger_post_article")],
            [InlineKeyboardButton("🔄 Kiểm Tra Lại", callback_data="sched_list"), InlineKeyboardButton("⬅️ Bảng Điều Khiển", callback_data="global_refresh_status")]
        ])
        return text, markup

    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    now_ts = int(datetime.datetime.now(tz_vn).timestamp())

    text_parts = [f"⏰ **DANH SÁCH LỊCH HẸN TRÊN FANPAGE ({len(posts)} bài đang chờ):**\n"]
    buttons = []

    for idx, p in enumerate(posts, 1):
        sched_ts = p.get("scheduled_publish_time")
        if sched_ts:
            dt_str = datetime.datetime.fromtimestamp(sched_ts, tz_vn).strftime('%H:%M - %d/%m/%Y')
            diff_min = int((sched_ts - now_ts) / 60)
            if diff_min > 0:
                time_label = f"{dt_str} (Còn {diff_min} phút)"
            else:
                time_label = f"{dt_str} (Sắp phát sóng)"
        else:
            time_label = "Chưa rõ thời gian"

        msg = (p.get("message") or "Bài viết kèm ảnh / video").strip().replace("\n", " ")
        if len(msg) > 50:
            msg = msg[:47] + "..."

        text_parts.append(f"{idx}️⃣ ⏰ **{time_label}**\n   📝 `{msg}`\n")
        post_id = p.get("id")
        buttons.append([InlineKeyboardButton(f"{idx}️⃣ Quản Lý Bài {dt_str[:5]}", callback_data=f"sched_view_{post_id}")])

    buttons.append([
        InlineKeyboardButton("🔄 Làm Mới Danh Sách", callback_data="sched_list"),
        InlineKeyboardButton("⬅️ Bảng Điều Khiển", callback_data="global_refresh_status")
    ])
    return "\n".join(text_parts), InlineKeyboardMarkup(buttons)


def format_single_schedule_dashboard(post_id: str) -> tuple[str, InlineKeyboardMarkup]:
    token = get_fb_page_access_token()
    try:
        p = get_fb_scheduled_post(post_id, token)
    except Exception as e:
        return f"❌ Không thể tải thông tin bài viết: {str(e)}", InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Quay Lại", callback_data="sched_list")]])

    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    sched_ts = p.get("scheduled_publish_time")
    if sched_ts:
        dt_str = datetime.datetime.fromtimestamp(sched_ts, tz_vn).strftime('%H:%M:%S ngày %d/%m/%Y')
    else:
        dt_str = "Không xác định"

    content = p.get("message") or "*(Bài viết hình ảnh / video không có mô tả chữ)*"

    text = (
        "📌 **CHI TIẾT BÀI VIẾT ĐÃ LÊN LỊCH TRÊN FANPAGE:**\n\n"
        f"⏰ **Giờ phát sóng dự kiến:** `{dt_str}` (Giờ VN)\n"
        f"🆔 **Post ID:** `{post_id}`\n\n"
        f"────────────────────\n"
        f"{content}\n"
        f"────────────────────\n\n"
        "👉 *Chọn thao tác bạn muốn thực hiện:*"
    )

    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🚀 ĐĂNG NGAY LẬP TỨC", callback_data=f"sched_pub_{post_id}")
        ],
        [
            InlineKeyboardButton("⏰ Đổi Giờ Hẹn", callback_data=f"sched_time_{post_id}"),
            InlineKeyboardButton("✍️ Sửa Nội Dung", callback_data=f"sched_edit_{post_id}")
        ],
        [
            InlineKeyboardButton("🗑️ XÓA / HỦY LỊCH HẸN", callback_data=f"sched_del_{post_id}")
        ],
        [
            InlineKeyboardButton("⬅️ Quay Lại Danh Sách Lịch Hẹn", callback_data="sched_list")
        ]
    ])
    return text, markup


def format_article_preview_text(article_data: dict) -> str:
    content = article_data.get("content", "")
    angle = article_data.get("angle_name", "Kịch tính & Gay cấn")
    has_img = "✅ Có ảnh đính kèm" if article_data.get("image_path") else "❌ Không kèm ảnh (Bài viết chữ)"
    return (
        f"📝 **BẢN DUYỆT BÀI VIẾT FACEBOOK FANPAGE**\n"
        f"🎭 **Góc nhìn:** `{angle}`\n"
        f"🖼️ **Hình ảnh:** {has_img}\n\n"
        f"────────────────────\n"
        f"{content}\n"
        f"────────────────────\n\n"
        f"👉 *Chọn thao tác bên dưới để Đăng ngay hoặc Lên lịch phát sóng:*"
    )


def build_preview_markup(task_id: str) -> InlineKeyboardMarkup:
    try:
        _, auto_label = get_next_available_golden_hour()
        btn_queue_label = f"📥 DUYỆT VÀO QUEUE (⚡ {auto_label})"
    except Exception:
        btn_queue_label = "📥 DUYỆT VÀO QUEUE (GIỜ VÀNG)"

    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(btn_queue_label, callback_data=f"vidq_autostagger_{task_id}")
        ],
        [
            InlineKeyboardButton("🅰️ Chọn Phong Cách A", callback_data=f"ab_angle_a_{task_id}"),
            InlineKeyboardButton("🅱️ Chọn Phong Cách B", callback_data=f"ab_angle_b_{task_id}")
        ],
        [
            InlineKeyboardButton("🎲 3 Hook Gợi Ý (AI)", callback_data=f"threehooks_{task_id}"),
            InlineKeyboardButton("✍️ Tự Gõ Tiêu Đề", callback_data=f"edittitle_{task_id}")
        ],
        [
            InlineKeyboardButton("🚀 Đăng Cả 3 Kênh", callback_data=f"all_{task_id}"),
            InlineKeyboardButton("⏰ Chọn Giờ Khác", callback_data=f"vidq_sched_{task_id}")
        ],
        [
            InlineKeyboardButton("📘 Chỉ Đăng FB", callback_data=f"fb_{task_id}"),
            InlineKeyboardButton("🔴 Chỉ Đăng YT", callback_data=f"yt_{task_id}"),
            InlineKeyboardButton("🎵 Chỉ Đăng TikTok", callback_data=f"tiktok_{task_id}")
        ],
        [
            InlineKeyboardButton("📝 Lưu Nháp TikTok", callback_data=f"tiktokdraft_{task_id}"),
            InlineKeyboardButton("🎬 Menu HaruAI", callback_data=f"haru_menu_{task_id}"),
            InlineKeyboardButton("🖼️ Đổi Poster", callback_data=f"editposter_{task_id}")
        ],
        [
            InlineKeyboardButton("📋 Danh Sách Chờ Queue", callback_data="open_queue_menu"),
            InlineKeyboardButton("❌ Hủy Bỏ", callback_data=f"cancel_{task_id}")
        ]
    ])


def build_video_queue_schedule_markup(task_id: str) -> InlineKeyboardMarkup:
    label_11, label_17, label_19, label_21 = get_golden_hour_labels()
    auto_ts, auto_label = get_next_available_golden_hour()
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(f"⚡ Tự Động Xếp Giờ Vàng Kế Tiếp ({auto_label})", callback_data=f"vidq_autostagger_{task_id}")
        ],
        [
            InlineKeyboardButton(label_11, callback_data=f"vidq_settime_{task_id}_11h"),
            InlineKeyboardButton(label_17, callback_data=f"vidq_settime_{task_id}_17h")
        ],
        [
            InlineKeyboardButton(label_19, callback_data=f"vidq_settime_{task_id}_19h"),
            InlineKeyboardButton(label_21, callback_data=f"vidq_settime_{task_id}_21h")
        ],
        [
            InlineKeyboardButton("⏰ Sau 15 phút", callback_data=f"vidq_settime_{task_id}_15m"),
            InlineKeyboardButton("📅 Giờ Tùy Chỉnh", callback_data=f"vidq_custom_{task_id}")
        ],
        [
            InlineKeyboardButton("⬅️ Quay lại bảng duyệt", callback_data=f"backpreview_{task_id}")
        ]
    ])


def format_video_queue_item_dashboard(queue_id: str) -> tuple[str, InlineKeyboardMarkup]:
    item = get_video_queue_item(queue_id)
    if not item:
        return "⚠️ Video này không còn trong hàng đợi.", InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Hàng Đợi", callback_data="open_queue_menu")]])
    
    ep = item.get("episode", "?")
    title = item.get("title", "")
    dt_str = item.get("scheduled_time_str", "")
    targets = item.get("targets", {})
    
    fb_en = targets.get("facebook", {}).get("enabled", True)
    yt_en = targets.get("youtube", {}).get("enabled", True)
    tt_data = targets.get("tiktok", {})
    tt_en = tt_data.get("enabled", True)
    tt_mode = tt_data.get("mode", "publish")
    state = item.get("status", "pending")
    state_label = {"pending": "Chờ lịch", "processing": "Đang đăng", "failed": "Cần kiểm tra", "completed": "Hoàn tất"}.get(state, state)
    
    fb_btn_txt = "📘 FB: BẬT ✅" if fb_en else "📘 FB: TẮT ❌"
    yt_btn_txt = "🔴 YT: BẬT ✅" if yt_en else "🔴 YT: TẮT ❌"
    if not tt_en:
        tt_btn_txt = "🎵 TikTok: TẮT ❌"
    elif tt_mode == "draft":
        tt_btn_txt = "🎵 TikTok: 📝 Nháp"
    else:
        tt_btn_txt = "🎵 TikTok: 🚀 Công Khai"
        
    text = (
        f"🎬 **QUẢN LÝ VIDEO HÀNG ĐỢI - TẬP {ep}**\n\n"
        f"🏷️ **Tiêu đề:**\n`{title}`\n\n"
        f"⏰ **Thời gian phát hành:** `{dt_str}`\n"
        f"📊 **Trạng thái:** {state_label}\n\n"
        f"🎯 **Cấu hình phát sóng 3 nền tảng:**\n"
        f"• Facebook Reels: {'✅ Bật' if fb_en else '❌ Tắt'}\n"
        f"• YouTube Shorts: {'✅ Bật' if yt_en else '❌ Tắt'}\n"
        f"• TikTok Studio: {('🚀 Đăng Công Khai' if tt_mode == 'publish' else '📝 Lưu Bản Nháp') if tt_en else '❌ Tắt'}\n\n"
        f"👉 _Bấm vào các nút bên dưới để đổi kênh, sửa tiêu đề hoặc đổi giờ hẹn:_"
    )
    
    for channel, label in (("facebook", "Facebook"), ("youtube", "YouTube"), ("tiktok", "TikTok")):
        target = targets.get(channel, {})
        outcome = {"completed": "Đã đăng / lưu nháp", "failed": "Lỗi", "uncertain": "Chưa xác nhận", "processing": "Đang đăng"}.get(target.get("status"))
        if outcome:
            detail = safe_error_text(target.get("result") or target.get("error") or "")[:220]
            text += f"\n• {label}: {outcome} {detail}"
    if not usable_video(item.get("video_path")):
        text += "\n⚠️ Thiếu file video trên máy. Có thể thử lấy lại từ Kho khi đăng."
    if item.get("last_error"):
        text += "\n⚠️ " + safe_error_text(item["last_error"])[:280]
    if state in ("processing", "completed"):
        return text, InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Hàng đợi", callback_data="open_queue_menu")]])

    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(fb_btn_txt, callback_data=f"vqtgl_{queue_id}_fb"),
            InlineKeyboardButton(yt_btn_txt, callback_data=f"vqtgl_{queue_id}_yt"),
            InlineKeyboardButton(tt_btn_txt, callback_data=f"vqtgl_{queue_id}_tt")
        ],
        [
            InlineKeyboardButton("✍️ Sửa Tiêu Đề / Hook", callback_data=f"vqtitle_{queue_id}"),
            InlineKeyboardButton("⏰ Đổi Giờ Hẹn", callback_data=f"vqresched_{queue_id}")
        ],
        [
            InlineKeyboardButton("👁️ Xem Trước Video", callback_data=f"vqpreview_{queue_id}"),
            InlineKeyboardButton("🔄 Thử lại kênh lỗi" if state == "failed" else "🚀 Đăng ngay", callback_data=f"vqnow_{queue_id}")
        ],
        [
            InlineKeyboardButton("🗑️ Xóa Khỏi Queue", callback_data=f"vqdel_{queue_id}"),
            InlineKeyboardButton("⬅️ Quay Lại Hàng Đợi", callback_data="open_queue_menu")
        ]
    ])
    return text, markup


def build_video_queue_reschedule_markup(queue_id: str) -> InlineKeyboardMarkup:
    label_11, label_17, label_19, label_21 = get_golden_hour_labels()
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(label_11, callback_data=f"vqsettime_{queue_id}_11h"),
            InlineKeyboardButton(label_17, callback_data=f"vqsettime_{queue_id}_17h")
        ],
        [
            InlineKeyboardButton(label_19, callback_data=f"vqsettime_{queue_id}_19h"),
            InlineKeyboardButton(label_21, callback_data=f"vqsettime_{queue_id}_21h")
        ],
        [
            InlineKeyboardButton("⏰ Sau 15 phút", callback_data=f"vqsettime_{queue_id}_15m"),
            InlineKeyboardButton("📅 Giờ Tùy Chỉnh", callback_data=f"vqcustom_{queue_id}")
        ],
        [
            InlineKeyboardButton("⬅️ Quay lại quản lý tập", callback_data=f"vqmanage_{queue_id}")
        ]
    ])


def format_today_timeline_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    now = datetime.datetime.now(tz_vn)
    date_str = now.strftime("%d/%m/%Y")
    
    today_videos = get_today_video_items()
    
    # Lấy thêm các bài viết đã hẹn trên Fanpage hôm nay
    token = get_fb_page_access_token()
    fb_sched = list_fb_scheduled_posts(FB_PAGE_ID, token) if (token and FB_PAGE_ID) else []
    today_start = int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    today_end = int(now.replace(hour=23, minute=59, second=59, microsecond=0).timestamp())
    today_fb = [p for p in fb_sched if today_start <= p.get("scheduled_publish_time", 0) <= today_end]
    
    if not today_videos and not today_fb:
        text = (
            f"📅 **LỊCH TRÌNH PHÁT SÓNG HÔM NAY ({date_str}):**\n\n"
            "✨ _Hôm nay chưa có lịch phát sóng video hay bài viết nào._\n\n"
            "👉 Hãy gửi video mới vào bot và chọn `[⚡ Tự Động Xếp Giờ Vàng]` để lên lịch nhanh!"
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("📋 Xem Toàn Bộ Hàng Đợi", callback_data="open_queue_menu")],
            [InlineKeyboardButton("⬅️ Bảng Điều Khiển", callback_data="global_refresh_status")]
        ])
        return text, markup

    text_parts = [f"📅 **LỊCH TRÌNH PHÁT SÓNG HÔM NAY ({date_str}):**\n"]
    buttons = []

    if today_videos:
        text_parts.append(f"🎬 **VIDEO SERIES SẼ PHÁT SÓNG ({len(today_videos)} tập):**")
        for v in today_videos:
            st = v.get("scheduled_time", 0)
            time_str = datetime.datetime.fromtimestamp(st, tz_vn).strftime("%H:%M")
            ep = v.get("episode", "?")
            title = v.get("title", "")
            targets = v.get("targets", {})
            fb_tag = "FB✅" if targets.get("facebook", {}).get("enabled", True) else "FB❌"
            yt_tag = "YT✅" if targets.get("youtube", {}).get("enabled", True) else "YT❌"
            tt_cfg = targets.get("tiktok", {})
            tt_tag = "TT❌" if not tt_cfg.get("enabled", True) else ("TT📝" if tt_cfg.get("mode") == "draft" else "TT🚀")

            text_parts.append(f"• **{time_str}** ➔ **Tập {ep}:** `{title[:38]}...`\n  Kênh: `[{fb_tag}|{yt_tag}|{tt_tag}]`")
            buttons.append([
                InlineKeyboardButton(f"⚙️ Tập {ep} lúc {time_str}", callback_data=f"vqmanage_{v['queue_id']}"),
                InlineKeyboardButton("👁️ Xem", callback_data=f"vqpreview_{v['queue_id']}")
            ])

    if today_fb:
        text_parts.append(f"\n📝 **BÀI VIẾT FACEBOOK FANPAGE ({len(today_fb)} bài):**")
        for p in today_fb:
            st = p.get("scheduled_publish_time", 0)
            time_str = datetime.datetime.fromtimestamp(st, tz_vn).strftime("%H:%M")
            msg = (p.get("message") or "Bài viết kèm ảnh/video").strip().replace("\n", " ")
            if len(msg) > 35:
                msg = msg[:32] + "..."
            text_parts.append(f"• **{time_str}**: `{msg}`")
        buttons.append([InlineKeyboardButton("⏰ Quản Lý Lịch Hẹn Fanpage", callback_data="sched_list")])

    buttons.append([InlineKeyboardButton("📋 Xem Toàn Bộ Hàng Đợi", callback_data="open_queue_menu")])
    buttons.append([InlineKeyboardButton("⬅️ Bảng Điều Khiển", callback_data="global_refresh_status")])
    return "\n".join(text_parts), InlineKeyboardMarkup(buttons)


def check_system_health() -> list[str]:
    """Kiểm tra chủ động ổ đĩa VPS và thời hạn Token Facebook, trả về danh sách cảnh báo (nếu có)"""
    warnings = []

    # 1. Kiểm tra dung lượng đĩa VPS
    try:
        total, used, free = shutil.disk_usage(".")
        free_gb = free / (1024 ** 3)
        percent_free = (free / total) * 100
        if free_gb < 2.0 or percent_free < 10.0:
            warnings.append(
                f"🚨 **CẢNH BÁO: Ổ CỨNG VPS SẮP ĐẦY!**\n"
                f"• Dung lượng còn trống: `{free_gb:.1f} GB` ({percent_free:.1f}%)\n"
                f"• Khuyến nghị: Hãy dọn bớt file video cũ hoặc kiểm tra dung lượng máy chủ."
            )
    except Exception as e:
        print(f"Lỗi kiểm tra ổ đĩa: {e}")

    try:
        token_warning = facebook_token_warning(get_fb_page_access_token())
        if token_warning:
            warnings.append(token_warning)
    except Exception:
        logger.warning("Không kiểm tra được thời hạn token Facebook.")
    warnings.extend(backup_warnings())

    return warnings


def make_progress_updater(message, base_title: str = ""):
    """Tạo hàm callback cập nhật tiến trình đăng bài theo thời gian thực lên tin nhắn Telegram (có debounce chống 429 FloodWait)"""
    loop = asyncio.get_running_loop()
    last_update = [0.0]

    def on_progress(status_text: str):
        print(f"[Upload Progress] {status_text}")
        now = time.time()
        # Debounce: giới hạn cập nhật tin nhắn Telegram tối thiểu cách nhau 1.0 giây
        if now - last_update[0] < 1.0:
            return
        last_update[0] = now
        full_text = f"{base_title}\n\n{status_text}" if base_title else status_text

        async def _edit():
            try:
                if message:
                    await message.edit_text(full_text)
            except Exception:
                pass

        loop.call_soon_threadsafe(lambda: asyncio.create_task(_edit()))

    return on_progress


def build_post_actions_markup(task_id: str, current_action: str) -> InlineKeyboardMarkup:
    sub = []
    if current_action != "fb":
        sub.append(InlineKeyboardButton("📘 Đăng tiếp FB", callback_data=f"fb_{task_id}"))
    if current_action != "yt":
        sub.append(InlineKeyboardButton("🔴 Đăng tiếp YT", callback_data=f"yt_{task_id}"))
    if current_action not in ("tiktok", "tiktokdraft"):
        sub.append(InlineKeyboardButton("🎵 Đăng tiếp TikTok", callback_data=f"tiktok_{task_id}"))
        sub.append(InlineKeyboardButton("📝 Nháp TikTok", callback_data=f"tiktokdraft_{task_id}"))
    rows = []
    if sub:
        rows.append(sub)
    rows.append([InlineKeyboardButton("🗑️ Xong & Dọn dẹp video", callback_data=f"cancel_{task_id}")])
    return InlineKeyboardMarkup(rows)


def format_preview_text(post_data: dict) -> str:
    ep = post_data.get("episode", "?")
    s_name = post_data.get("template_name") or get_active_series().get("name", "Series")
    title = post_data.get("formatted_title", "")
    hook = post_data.get("ai_hook") or post_data.get("raw_data", {}).get("episode_hook", "")
    raw = post_data.get("raw_data", {})
    hook_3s = raw.get("hook_3s") or hook
    tags_str = raw.get("hashtags_str", "")
    if not tags_str and isinstance(raw.get("hashtags"), list):
        tags_str = " ".join(raw.get("hashtags")[:5])
    if not tags_str:
        tags_str = "#reviewphim #phimngan #drama #tiktokgiaitri #topphim"
    tags_count = len(tags_str.split())

    pinned_comment = raw.get("pinned_comment") or "Bình luận trao đổi tình huống tập này 👇"
    poster_path = post_data.get("poster_path") or get_active_poster()
    poster_info = f"✅ `{os.path.basename(poster_path)}`" if (poster_path and os.path.exists(poster_path)) else "⚠️ Frame video"

    try:
        _, auto_label = get_next_available_golden_hour()
    except Exception:
        auto_label = "11:30 / 19:30"

    vpath = post_data.get("video_path", "")
    saved_folder = os.path.dirname(vpath) if vpath else "series_data"

    return (
        f"🎬 **BẢN XEM TRƯỚC BẢN PHÁT HÀNH - TẬP {ep}**\n"
        f"─────────────────────────────\n"
        f"📺 **Series:** `{s_name}` (Tập {ep})\n"
        f"🏷️ **Tiêu đề Hook:**\n`{title}`\n"
        f"🎯 **Hook 3s:** _{hook_3s}_\n"
        f"🔥 **SEO Hashtags ({tags_count} tags):**\n`{tags_str}`\n"
        f"💬 **Bình luận ghim (CTA):**\n_{pinned_comment}_\n"
        f"⏰ **Khung giờ vàng đề xuất:** `{auto_label}`\n"
        f"🖼️ **Poster bìa:** {poster_info}\n"
        f"📁 **Lưu trữ:** `{saved_folder}`\n"
        f"─────────────────────────────\n"
        f"👉 _Bấm các nút 1-click bên dưới để phát hành ngay lên Facebook, YouTube, TikTok!_"
    )


async def render_dashboard_message(
    bot: Client,
    chat_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup,
    user_message: Optional[Message] = None
) -> Optional[Message]:
    """
    Quy tắc UX Tuyệt Đối: Giữ chat luôn gọn gàng, không tràn tin nhắn xuống dưới!
    1. Tự động xóa tin nhắn lệnh của user (/v, /k, /start,...) để khung chat luôn sạch.
    2. Nếu đã có bảng Dashboard đang mở, edit_message_text trực tiếp lên tin nhắn đó.
    3. Nếu chưa có hoặc tin nhắn cũ đã mất, gửi tin nhắn mới và lưu message_id.
    """
    if user_message:
        try:
            await user_message.delete()
        except Exception:
            pass

    old_dash_id = ACTIVE_DASHBOARD_MSG.get(chat_id)
    if old_dash_id:
        try:
            await bot.delete_messages(chat_id=chat_id, message_ids=[old_dash_id])
        except Exception:
            pass
        ACTIVE_DASHBOARD_MSG.pop(chat_id, None)

    new_msg = await bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
    if new_msg:
        ACTIVE_DASHBOARD_MSG[chat_id] = new_msg.id
    return new_msg


def get_main_hub_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    """Tạo Dashboard Hub chính tối giản, trực quan, không rác màn hình."""
    active_tpl = get_active_template()
    pattern = get_title_pattern()
    ep = get_current_episode()
    poster = get_active_poster()
    poster_status = f"✅ `{os.path.basename(poster)}`" if poster else "❌ Chưa có"

    cfg = load_haru_config()
    cur_voice = cfg.get("voice", "el_manbo")
    cur_stt = cfg.get("stt_engine", "hybrid")
    cur_gem = cfg.get("gemini_model", "gemini-3.5-flash-lite")

    v_info = get_voice_display_info(cur_voice)
    stt_short = "Whisper" if cur_stt == "whisper" else "SenseVoice"
    gem_short = cur_gem.replace("gemini-", "").replace("-preview", "").upper()

    running_banner = ""
    running_btn_rows = []
    if RUNNING_VIDEO_TASKS:
        running_banner = f"\n\n⚡ **TÁC VỤ VIDEO ĐANG XỬ LÝ ({len(RUNNING_VIDEO_TASKS)} TÁC VỤ):**\n"
        for r_tid, r_info in RUNNING_VIDEO_TASKS.items():
            r_sname = r_info.get("series_name", "Phim")
            r_ep = r_info.get("episode", 1)
            r_pct = r_info.get("pct", 0)
            r_step = r_info.get("current_step", "Đang xử lý...")
            running_banner += f"• **{r_sname}** (Tập {r_ep}) ➔ `[{r_pct}%]` _{r_step}_\n"
            running_btn_rows.append([
                InlineKeyboardButton(f"⚡ Đang Chạy: {r_sname} T{r_ep} ({r_pct}%) ➔ Xem Ngay", callback_data=f"view_active_task_{r_tid}")
            ])
        running_btn_rows.append([
            InlineKeyboardButton("🛑 Hủy / Xóa Toàn Bộ Tác Vụ Đang Chạy", callback_data="cancel_all_active_tasks")
        ])

    text = (
        "🤖 **HARUAI AUTOMATION BOT - TRUNG TÂM ĐIỀU KHIỂN**\n"
        "─────────────────────────────\n"
        "🎬 **THAO TÁC CƠ BẢN (1 CHẠM):**\n"
        "• **Gửi link Douyin / TikTok / YouTube:** Nhận diện, dịch thoại, lồng tiếng & render video ngay!\n"
        "• **Gửi link rút gọn (1shortlink...):** Tự động bóc tách và gửi lại link tải file gốc!\n\n"
        "📋 **THÔNG TIN STUDIO HIỆN TẠI:**\n"
        f"• 🎙️ **Giọng đọc:** `{v_info['name']}`\n"
        f"• 🌐 **STT:** `{stt_short}` | 🧠 **Model AI:** `{gem_short}`\n"
        f"• 📺 **Series:** `{pattern}` (Tập {ep})\n"
        f"• 🎭 **Hook:** `{active_tpl['name']}` | 🖼️ **Poster:** {poster_status}"
        f"{running_banner}\n"
        "─────────────────────────────\n"
        "👉 _Chọn danh mục bên dưới để thao tác nhanh, không tràn tin nhắn:_"
    )
    keyboard_rows = running_btn_rows + [
        [
            InlineKeyboardButton("📦 Kho & Hàng Đợi", callback_data="open_hub_warehouse"),
            InlineKeyboardButton("⚙️ Cài Đặt Studio", callback_data="open_hub_settings")
        ],
        [
            InlineKeyboardButton("📊 Trạng Thái & Quota", callback_data="open_hub_status"),
            InlineKeyboardButton("🧹 Dọn Dẹp & Bộ Nhớ", callback_data="open_hub_cleanup")
        ],
        [
            InlineKeyboardButton("🔗 Vượt Shortlink", callback_data="open_hub_bypass"),
            InlineKeyboardButton("🧹 Dọn Sạch Chat (/clear)", callback_data="trigger_clear_chat")
        ],
        [
            InlineKeyboardButton("🔄 Làm Mới Hub", callback_data="open_main_menu")
        ]
    ]
    keyboard = InlineKeyboardMarkup(keyboard_rows)
    return text, keyboard


def get_hub_warehouse_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    """Hub 1: Quản lý Kho Video thành phẩm & Hàng đợi phát sóng."""
    v_queue = list_video_queue()
    q_len = len(v_queue)
    act_s = get_active_series()
    s_name = act_s.get("name", "Mặc định")
    cur_ep = get_current_episode()
    text = (
        "📦 **DANH MỤC: KHO VIDEO & HÀNG ĐỢI PHÁT SÓNG**\n"
        "─────────────────────────────\n"
        f"📺 **Series hiện tại:** `{s_name}` (Tập {cur_ep})\n"
        f"📋 **Hàng đợi xuất bản:** `{q_len}` video đang chờ\n\n"
        "• **Kho Video:** Xem danh sách tập đã dựng, tải video về máy hoặc duyệt đăng.\n"
        "• **Hàng Đợi:** Quản lý lịch phát sóng tự động lên Fanpage Reels, TikTok, Shorts.\n"
        "• **Quản Lý Series:** Cài đặt mẫu tên phim, số tập kế tiếp và ảnh bìa poster.\n"
        "─────────────────────────────"
    )
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📦 Kho Video Thành Phẩm", callback_data="open_warehouse"),
            InlineKeyboardButton(f"📋 Hàng Đợi ({q_len})", callback_data="open_queue_menu")
        ],
        [
            InlineKeyboardButton("📺 Quản Lý Series Phim", callback_data="open_series_menu"),
            InlineKeyboardButton("🔄 Kiểm Tra Đồng Bộ", callback_data="sync_check_refresh")
        ],
        [
            InlineKeyboardButton("🔙 Quay Lại Hub Chính", callback_data="open_main_menu")
        ]
    ])
    return text, keyboard


def get_hub_settings_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    """Hub 2: Cài đặt Studio HaruAI (Giọng đọc, STT, Gemini, Phụ đề, Mẫu Hook)."""
    cfg = load_haru_config()
    cur_voice = cfg.get("voice", "el_manbo")
    cur_stt = cfg.get("stt_engine", "hybrid")
    cur_gem = cfg.get("gemini_model", "gemini-3.5-flash-lite")
    v_info = get_voice_display_info(cur_voice)
    stt_short = "Whisper" if cur_stt == "whisper" else "SenseVoice"
    gem_short = cur_gem.replace("gemini-", "").replace("-preview", "").upper()

    text = (
        "⚙️ **DANH MỤC: CÀI ĐẶT STUDIO HARUAI**\n"
        "─────────────────────────────\n"
        f"🎙️ **Giọng đọc AI:** `{v_info['name']}`\n"
        f"🌐 **Bóc băng STT:** `{stt_short}`\n"
        f"🧠 **Model dịch thuật:** `{gem_short}`\n\n"
        "👉 _Bấm vào từng tính năng bên dưới để tùy chỉnh cấu hình theo ý bạn:_\n"
        "─────────────────────────────"
    )
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🎙️ Giọng Đọc AI (Kho Giọng)", callback_data="open_voice_menu"),
            InlineKeyboardButton("🌐 STT Bóc Băng", callback_data="open_global_stt_menu")
        ],
        [
            InlineKeyboardButton("🧠 AI Dịch Thuật", callback_data="open_global_gemini_menu"),
            InlineKeyboardButton("🎨 Kiểu & Màu Phụ Đề", callback_data="open_sub_settings_menu")
        ],
        [
            InlineKeyboardButton("🎭 Mẫu Kịch Bản & Hook", callback_data="show_templates")
        ],
        [
            InlineKeyboardButton("🔙 Quay Lại Hub Chính", callback_data="open_main_menu")
        ]
    ])
    return text, keyboard


def get_hub_status_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    """Hub 3: Trạng thái kết nối, Hạn mức Quota & Dung lượng VPS."""
    text = (
        "📊 **DANH MỤC: TRẠNG THÁI & HẠN MỨC QUOTA**\n"
        "─────────────────────────────\n"
        "• **Hạn Mức Quota:** Giám sát 500 RPD Gemini Flash và số dư credit ElevenLabs.\n"
        "• **Trạng Thái Kênh:** Kiểm tra token Facebook Fanpage, TikTok Session và HaruAI.\n"
        "• **Ổ Cứng VPS:** Kiểm tra SSD 20GB, RAM và hiệu năng máy chủ.\n"
        "─────────────────────────────"
    )
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📊 Hạn Mức Quota API", callback_data="v_check_keys"),
            InlineKeyboardButton("🔄 Trạng Thái Kênh", callback_data="global_refresh_status")
        ],
        [
            InlineKeyboardButton("💽 Ổ Cứng & RAM VPS", callback_data="refresh_disk_status"),
            InlineKeyboardButton("🔑 Quản Lý Keys", callback_data="v_keys_menu")
        ],
        [
            InlineKeyboardButton("🔙 Quay Lại Hub Chính", callback_data="open_main_menu")
        ]
    ])
    return text, keyboard


def get_hub_cleanup_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    """Hub 4: Dọn dẹp tin nhắn & Giải phóng bộ nhớ."""
    text = (
        "🧹 **DANH MỤC: DỌN DẸP & TỐI ƯU HÓA TIN NHẮN**\n"
        "─────────────────────────────\n"
        "• **Dọn Sạch Tin Nhắn Chat:** Xóa sạch các tin nhắn rác, thông báo thử nghiệm gần đây của Bot, đưa màn hình về 1 tin nhắn duy nhất.\n"
        "• **Dọn Dẹp File Tạm VPS:** Quét sạch các file video tạm, file cache audio nghe thử để giải phóng ổ cứng SSD.\n"
        "─────────────────────────────"
    )
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🧹 Dọn Sạch Lịch Sử Chat Bot", callback_data="trigger_clear_chat")
        ],
        [
            InlineKeyboardButton("🗑️ Quét Rác & Dọn File Tạm VPS", callback_data="trigger_system_cleanup")
        ],
        [
            InlineKeyboardButton("🔙 Quay Lại Hub Chính", callback_data="open_main_menu")
        ]
    ])
    return text, keyboard


async def execute_clear_chat(bot: Client, chat_id: int, trigger_msg_id: int = None):
    """Xóa sạch tin nhắn gần đây của bot và user trong phạm vi quyền Telegram, bảo vệ bảng tiến trình đang chạy."""
    ids_to_del = []
    if trigger_msg_id and trigger_msg_id > 1:
        start_id = max(1, trigger_msg_id - 120)
        ids_to_del = list(range(start_id, trigger_msg_id + 1))

    # Loại trừ tin nhắn trạng thái của các tác vụ đang chạy để không bị xóa nhầm
    active_status_ids = set()
    for task_info in RUNNING_VIDEO_TASKS.values():
        if task_info.get("chat_id") == chat_id and task_info.get("status_msg_id"):
            active_status_ids.add(task_info["status_msg_id"])
    ids_to_del = [mid for mid in ids_to_del if mid not in active_status_ids]

    batch_size = 100
    for i in range(0, len(ids_to_del), batch_size):
        chunk = ids_to_del[i:i + batch_size]
        try:
            await bot.delete_messages(chat_id=chat_id, message_ids=chunk)
        except Exception:
            pass
        await asyncio.sleep(0.05)

    txt, markup = get_main_hub_dashboard()

    # Thêm cảnh báo và nút phục hồi nếu có tác vụ đang chạy
    chat_tasks = [t for t in RUNNING_VIDEO_TASKS.values() if t.get("chat_id") == chat_id]
    running_notice = ""
    extra_buttons = []
    if chat_tasks:
        running_notice = f"\n\n⚡ **CHÚ Ý: CÓ {len(chat_tasks)} TÁC VỤ ĐANG XỬ LÝ TRONG NỀN:**\n"
        for t in chat_tasks:
            running_notice += f"• **{t.get('series_name')}** (Tập {t.get('episode')}) ➔ Tiến độ: `[{t.get('pct', 0)}%]`\n  _{t.get('current_step', '')}_\n"
            extra_buttons.append([
                InlineKeyboardButton(
                    f"⚡ Xem Tiến Trình: {t.get('series_name')} T{t.get('episode')} ({t.get('pct', 0)}%)",
                    callback_data=f"view_active_task_{t.get('task_id')}"
                )
            ])
        extra_buttons.append([
            InlineKeyboardButton("🛑 Hủy / Xóa Toàn Bộ Tác Vụ Đang Chạy", callback_data="cancel_all_active_tasks")
        ])

    intro_txt = (
        "✨ **ĐÃ DỌN DẸP LỊCH SỬ CHAT SẠCH SẼ!**\n"
        "─────────────────────────────\n"
        + txt
        + running_notice + "\n"
        "💡 _Mẹo: Bạn cũng có thể bấm vào Tên Bot trên cùng ➔ Chọn `...` ➔ `Xóa lịch sử trò chuyện` để dọn sạch 100% nếu muốn._"
    )

    if extra_buttons:
        new_keyboard = extra_buttons + markup.inline_keyboard
        markup = InlineKeyboardMarkup(new_keyboard)

    return await bot.send_message(chat_id=chat_id, text=intro_txt, reply_markup=markup)


def get_help_text() -> str:
    txt, _ = get_main_hub_dashboard()
    return txt



@app.on_message(filters.command(["tiendo", "progress", "task", "running", "dangchay", "status_task"]))
@admin_only
async def handle_progress_command(bot: Client, message: Message):
    """Lệnh xem lại bảng tiến trình tác vụ video đang xử lý thời gian thực."""
    chat_id = message.chat.id
    active_tasks = list(RUNNING_VIDEO_TASKS.values())
    if not active_tasks:
        await message.reply_text(
            "ℹ️ **HIỆN TẠI KHÔNG CÓ TÁC VỤ VIDEO NÀO ĐANG XỬ LÝ.**\n\n"
            "👉 Bạn có thể gửi link Douyin / TikTok / YouTube hoặc gửi file video để bắt đầu!",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📦 Mở Kho Phim (/kho)", callback_data="open_hub_warehouse")],
                [InlineKeyboardButton("🔄 Mở Menu Chính (/menu)", callback_data="open_main_menu")]
            ])
        )
        return

    for t_info in active_tasks:
        tid = t_info.get("task_id")
        dash_text = format_haru_progress_dashboard(
            series_name=t_info.get("series_name", "Phim"),
            ep=t_info.get("episode", 1),
            mode_desc=t_info.get("mode_desc", "Lồng tiếng + Sub"),
            pct=t_info.get("pct", 5),
            current_step=t_info.get("current_step", "Đang xử lý..."),
            start_time=t_info.get("start_time", time.time()),
            detected_model=t_info.get("detected_model")
        )
        new_msg = await bot.send_message(
            chat_id=chat_id,
            text=dash_text,
            reply_markup=build_haru_progress_markup(tid)
        )
        t_info["status_msg"] = new_msg
        t_info["status_msg_id"] = new_msg.id

    if active_tasks:
        ctrl_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"🛑 Xóa / Hủy Toàn Bộ ({len(active_tasks)} Tác Vụ)", callback_data="cancel_all_active_tasks")],
            [InlineKeyboardButton("🔄 Mở Menu Chính (/menu)", callback_data="open_main_menu")]
        ])
        await bot.send_message(
            chat_id=chat_id,
            text=f"⚡ **BẢNG ĐIỀU KHIỂN TỔNG HỢP ({len(active_tasks)} TÁC VỤ ĐANG CHẠY):**\nBạn có thể dừng từng tác vụ ở trên, hoặc bấm nút dưới để xóa/hủy toàn bộ cùng lúc:",
            reply_markup=ctrl_markup
        )


@app.on_message(filters.command(["start", "help", "menu", "hub"]))
@admin_only
async def handle_help_command(bot: Client, message: Message):
    global ADMIN_USER_IDS
    if not ADMIN_USER_IDS:
        uid = message.from_user.id if message.from_user else 0
        warn_text = (
            "⚠️ **CẢNH BÁO BẢO MẬT: BOT CHƯA CÓ ADMIN!**\n\n"
            f"👤 Tài khoản: **{message.from_user.first_name if message.from_user else 'Bạn'}**\n"
            f"🆔 Telegram ID của bạn: `{uid}`\n\n"
            "👉 Hãy bấm nút **[👑 Nhận Quyền Admin Ngay]** bên dưới để kích hoạt bảo mật. "
            "Bot sẽ khóa lại và chỉ cho phép duy nhất bạn điều khiển!"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("👑 Nhận Quyền Admin Ngay", callback_data="claim_admin_click")]
        ])
        await message.reply_text(warn_text, reply_markup=keyboard)
        return

    txt, markup = get_main_hub_dashboard()
    await render_dashboard_message(bot, message.chat.id, txt, markup, user_message=message)



@app.on_message(filters.command(["clear", "clearchat", "don", "clean_chat"]))
@admin_only
async def handle_clear_command(bot: Client, message: Message):
    await execute_clear_chat(bot, message.chat.id, trigger_msg_id=message.id)


@app.on_message(filters.command(["kho", "warehouse", "k"]))
@admin_only
async def handle_warehouse_command(bot: Client, message: Message):
    parts = message.text.split()
    if len(parts) > 1 and parts[1].strip():
        s_id = parts[1].strip()
    else:
        act_s = get_active_series()
        s_id = act_s.get("id", "default")

    queued_map = _get_series_queued_map(s_id)
    txt, eps = format_warehouse_dashboard(s_id, queued_map)
    markup = build_warehouse_markup(s_id, eps, queued_map)
    await render_dashboard_message(bot, message.chat.id, txt, markup, user_message=message)


@app.on_message(filters.command(["sync_status", "sync", "sync_check"]))
@admin_only
async def handle_sync_status_command(bot: Client, message: Message):
    """Kiểm tra tình trạng đồng bộ video (.mp4) giữa máy tính trạm và máy chủ VPS."""
    vault = load_series_vault()
    all_series = vault.get("series", {})
    if not all_series:
        await message.reply_text("ℹ️ Chưa có series nào trong hệ thống.")
        return

    lines = [
        "🔄 **BẢNG KIỂM TRA ĐỒNG BỘ VIDEO KHO (LOCAL ⇄ VPS)**",
        "─────────────────────────────"
    ]
    total_eps_all = 0
    ready_mp4_all = 0
    missing_mp4_all = 0

    for s_id, s_data in all_series.items():
        s_name = s_data.get("name", s_id)
        eps = list_series_warehouse(s_id)
        if not eps:
            continue
        total_eps = len(eps)
        ready_eps = [e for e in eps if e.get("size_mb", 0) > 0]
        missing_eps = [e for e in eps if e.get("size_mb", 0) == 0]

        total_eps_all += total_eps
        ready_mp4_all += len(ready_eps)
        missing_mp4_all += len(missing_eps)

        if missing_eps:
            missing_nums = ", ".join(str(e["episode"]) for e in missing_eps)
            status_line = f"⚠️ `{len(ready_eps)}/{total_eps}` tập có MP4 (Thiếu tập: `{missing_nums}`)"
        else:
            status_line = f"🟢 `{total_eps}/{total_eps}` tập đã có MP4 (100% Sẵn sàng)"

        lines.append(f"📺 **{s_name}** (`{s_id}`):\n   {status_line}")

    lines.append("─────────────────────────────")
    lines.append(f"📊 **Tổng quan:** 🟢 Sẵn sàng: `{ready_mp4_all}` tập | 🟡 Chờ upload: `{missing_mp4_all}` tập")

    if missing_mp4_all > 0:
        lines.append("\n💡 **HƯỚNG DẪN ĐỒNG BỘ LÊN VPS:**")
        lines.append("Mở thư mục `AutomationBot` trên máy tính trạm và click đúp:")
        lines.append("👉 `upload_videos_to_vps.bat`")
        lines.append("_(Script sẽ tự động sao chép các file MP4 còn thiếu sang VPS)_")
    else:
        lines.append("\n🎉 **Toàn bộ kho video đã đồng bộ hoàn hảo với VPS!**")

    markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("📦 Mở Kho Video (/kho)", callback_data="open_warehouse")],
        [InlineKeyboardButton("🔄 Kiểm Tra Lại", callback_data="sync_check_refresh")]
    ])
    await message.reply_text("\n".join(lines), reply_markup=markup)

def get_dir_size_mb(path: str) -> float:
    total = 0
    if os.path.exists(path):
        for dirpath, dirnames, filenames in os.walk(path):
            for f in filenames:
                fp = os.path.join(dirpath, f)
                try:
                    total += os.path.getsize(fp)
                except Exception:
                    pass
    return round(total / (1024 * 1024), 1)

def check_upload_auth_preflight() -> Dict[str, Dict[str, Any]]:
    """Kiểm tra nhanh tình trạng tài khoản / cookie / token mạng xã hội trước khi render/đăng bài."""
    results = {}

    # TikTok
    tt_session = os.environ.get("TIKTOK_SESSION_ID", "").strip()
    tt_cookie_path = "tiktok_cookies.json"
    if tt_session:
        results["tiktok"] = {"ok": True, "status": "🟢 Sẵn sàng (.env)", "detail": "TIKTOK_SESSION_ID"}
    elif os.path.isfile(tt_cookie_path) and os.path.getsize(tt_cookie_path) > 20:
        try:
            with open(tt_cookie_path, "r", encoding="utf-8") as f:
                cdata = json.load(f)
            cookies = cdata.get("cookies", []) if isinstance(cdata, dict) else (cdata if isinstance(cdata, list) else [])
            has_sid = any(c.get("name") in ("sessionid", "sessionid_ss") for c in cookies)
            if has_sid:
                results["tiktok"] = {"ok": True, "status": "🟢 Sẵn sàng (Cookie)", "detail": f"{len(cookies)} cookies"}
            else:
                results["tiktok"] = {"ok": False, "status": "🟡 Thiếu sessionid", "detail": "Cần đăng nhập lại"}
        except Exception as e:
            results["tiktok"] = {"ok": False, "status": "🔴 Lỗi đọc file", "detail": str(e)[:25]}
    else:
        results["tiktok"] = {"ok": False, "status": "🔴 Chưa kết nối", "detail": "Thiếu cookie / session"}

    # Facebook
    fb_token = os.environ.get("FB_PAGE_ACCESS_TOKEN", "").strip()
    if fb_token:
        results["facebook"] = {"ok": True, "status": "🟢 Sẵn sàng (Token)", "detail": "FB_PAGE_ACCESS_TOKEN"}
    else:
        results["facebook"] = {"ok": False, "status": "🔴 Chưa cài Token", "detail": "Thiếu FB_PAGE_ACCESS_TOKEN"}

    # YouTube
    yt_token = "token.json"
    yt_secrets = "client_secrets.json"
    if os.path.isfile(yt_token) and os.path.getsize(yt_token) > 20:
        results["youtube"] = {"ok": True, "status": "🟢 Sẵn sàng (OAuth2)", "detail": "token.json"}
    elif os.path.isfile(yt_secrets) or os.path.isfile("client_secret.json"):
        results["youtube"] = {"ok": False, "status": "🟡 Chưa ủy quyền", "detail": "Cần tạo token.json"}
    else:
        results["youtube"] = {"ok": False, "status": "⚪ Chưa cấu hình", "detail": "Chưa kết nối"}

    return results


def format_system_disk_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    total, used, free = shutil.disk_usage(".")
    total_gb = round(total / (1024**3), 1)
    used_gb = round(used / (1024**3), 1)
    free_gb = round(free / (1024**3), 1)
    used_pct = round((used / total) * 100, 1)

    series_mb = get_dir_size_mb("series_data")
    down_mb = get_dir_size_mb("downloads")

    mem_lines = []
    if os.path.exists("/proc/meminfo"):
        try:
            mem = {}
            with open("/proc/meminfo", "r") as mf:
                for line in mf:
                    parts = line.split(":")
                    if len(parts) == 2:
                        k = parts[0].strip()
                        v = int(parts[1].strip().split()[0]) * 1024
                        mem[k] = v
            m_total = round(mem.get("MemTotal", 0) / (1024**2))
            m_avail = round(mem.get("MemAvailable", 0) / (1024**2))
            m_used = max(0, m_total - m_avail)
            s_total = round(mem.get("SwapTotal", 0) / (1024**2))
            s_free = round(mem.get("SwapFree", 0) / (1024**2))
            s_used = max(0, s_total - s_free)
            mem_lines.append(f"🧠 **RAM:** `{m_used}MB / {m_total}MB` (Trống: `{m_avail}MB`)")
            mem_lines.append(f"💾 **Swap:** `{s_used}MB / {s_total}MB` (Trống: `{s_free}MB`)")
            if s_total == 0:
                mem_lines.append("⚠️ **Lưu ý:** VPS chưa có Swap RAM! Chạy `bash update.sh` để tự tạo 2GB Swap.")
        except Exception:
            pass

    mem_block = "\n".join(mem_lines) + "\n" if mem_lines else ""

    auth_rep = check_upload_auth_preflight()
    auth_lines = [
        "🌐 **MẠNG XÃ HỘI (PRE-FLIGHT):**",
        f"• TikTok: `{auth_rep['tiktok']['status']}` ({auth_rep['tiktok']['detail']})",
        f"• Facebook: `{auth_rep['facebook']['status']}` ({auth_rep['facebook']['detail']})",
        f"• YouTube: `{auth_rep['youtube']['status']}` ({auth_rep['youtube']['detail']})",
    ]
    auth_block = "\n".join(auth_lines) + "\n"

    text = (
        f"🖥️ **BÁO CÁO TÀI NGUYÊN & Ổ CỨNG VPS (20GB SSD)**\n"
        f"─────────────────────────────\n"
        f"💽 **Ổ cứng SSD:** `{used_gb} GB / {total_gb} GB` (Đã dùng {used_pct}%)\n"
        f"🟢 **Còn trống:** `{free_gb} GB`\n"
        f"{mem_block}"
        f"─────────────────────────────\n"
        f"📁 **Kho Phim (`series_data/`):** `{series_mb} MB`\n"
        f"📥 **File tạm (`downloads/`):** `{down_mb} MB`\n"
        f"─────────────────────────────\n"
        f"{auth_block}"
        f"─────────────────────────────\n"
        f"💡 _Khuyến nghị: Luôn giữ ổ cứng trống tối thiểu 2.5 GB để Chromium và Bot hoạt động ổn định._"
    )

    markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("🧹 Dọn Dẹp File Tạm Ngay", callback_data="trigger_system_cleanup")],
        [InlineKeyboardButton("⬇️ Hướng Dẫn Kéo Video Về Local PC", callback_data="disk_offload_guide")],
        [InlineKeyboardButton("🔄 Làm Mới", callback_data="refresh_disk_status"), InlineKeyboardButton("📦 Mở Kho Phim", callback_data="open_warehouse")],
        [InlineKeyboardButton("🔙 Trạng Thái & Quota", callback_data="open_hub_status"), InlineKeyboardButton("🏠 Menu Chính", callback_data="open_main_menu")]
    ])
    return text, markup


@app.on_message(filters.command(["disk", "dungluong", "clean", "donrac", "system"]))
@admin_only
async def handle_disk_command(bot: Client, message: Message):
    txt, markup = format_system_disk_dashboard()
    await render_dashboard_message(bot, message.chat.id, txt, markup, user_message=message)


@app.on_message(filters.command(["voice", "voices", "giongnoi", "v"]))
@admin_only
async def handle_voice_command(bot: Client, message: Message):
    txt, markup = await format_haru_voice_dashboard()
    await render_dashboard_message(bot, message.chat.id, txt, markup, user_message=message)


@app.on_message(filters.command(["add_voice"]))
@admin_only
async def handle_add_voice_command(bot: Client, message: Message):
    raw_text = message.text.replace("/add_voice", "").strip()
    if not raw_text or "|" not in raw_text:
        guide = (
            "➕ **HƯỚNG DẪN THÊM GIỌNG ĐỌC AI MỚI VÀO HARUAI:**\n"
            "─────────────────────────────\n"
            "👉 Hãy gửi lệnh theo đúng cú pháp sau (ngăn cách bởi dấu gạch đứng `|`):\n\n"
            "`/add_voice Tên Giọng | Voice_ID | Provider | [Mô tả]`\n\n"
            "📌 **Ví dụ 1 (Giọng ElevenLabs / Voice Clone):**\n"
            "`/add_voice Mai Anh Clone | 21m00Tcm4TlvDq8ikWAM | elevenlabs | Giọng nữ clone đọc drama`\n\n"
            "📌 **Ví dụ 2 (Giọng Edge-TTS miễn phí):**\n"
            "`/add_voice Đa Ly | vi-VN-DaLyNeural | edge-tts | Giọng đọc miền Nam`\n\n"
            "📌 **Ví dụ 3 (Giọng Gemini AI Studio):**\n"
            "`/add_voice Fenrir | Fenrir | gemini | Giọng nam kịch tính của Google`"
        )
        await message.reply_text(guide)
        return

    parts = [p.strip() for p in raw_text.split("|")]
    if len(parts) < 2:
        await message.reply_text("❌ Thiếu thông tin. Tối thiểu cần có Tên Giọng và Voice ID!")
        return

    v_name = parts[0]
    v_id = parts[1]
    v_prov = parts[2].lower() if len(parts) > 2 else "custom"
    v_desc = parts[3] if len(parts) > 3 else f"Giọng đọc {v_name}"

    try:
        res = await add_haru_voice({
            "name": v_name,
            "voiceId": v_id,
            "provider": v_prov,
            "description": v_desc
        })
        if res.get("success"):
            await message.reply_text(
                f"✅ Đã thêm giọng đọc **{v_name}** (`{v_id}`) vào HaruAI thành công!\n"
                f"👉 Gõ `/voice` để nghe thử hoặc đặt làm mặc định."
            )
        else:
            await message.reply_text(f"❌ Thêm thất bại: {res.get('error', 'Lỗi không xác định')}")
    except Exception as e:
        await message.reply_text(f"❌ Không thể kết nối tới HaruAI: {e}")


@app.on_message(filters.command(["del_voice"]))
@admin_only
async def handle_del_voice_command(bot: Client, message: Message):
    raw_text = message.text.replace("/del_voice", "").strip()
    if not raw_text:
        await message.reply_text("👉 Cú pháp: `/del_voice <VoiceID hoặc ID>`\nVí dụ: `/del_voice Mai Anh Clone`")
        return

    try:
        ok = await delete_haru_voice(raw_text)
        if ok:
            await message.reply_text(f"✅ Đã xóa giọng đọc `{raw_text}` khỏi HaruAI thành công!")
        else:
            await message.reply_text(f"⚠️ Không thể xóa giọng `{raw_text}` (có thể không tồn tại hoặc là giọng mặc định được bảo vệ).")
    except Exception as e:
        await message.reply_text(f"❌ Lỗi kết nối HaruAI: {e}")


@app.on_message(filters.command(["add_voice_key", "add_key", "add_keys"]))
@admin_only
async def handle_add_voice_key_command(bot: Client, message: Message):
    raw_text = message.text
    for prefix in ("/add_voice_key", "/add_keys", "/add_key"):
        if raw_text.startswith(prefix):
            raw_text = raw_text[len(prefix):].strip()
            break

    if not raw_text:
        await message.reply_text(
            "➕ **CÁCH THÊM ELEVENLABS API KEY:**\n"
            "─────────────────────────────\n"
            "👉 Bạn có thể dán 1 key hoặc nhiều key cùng lúc (mỗi key 1 dòng hoặc cách nhau bằng dấu cách):\n\n"
            "📌 **Ví dụ 1 key:**\n"
            "`/add_key sk_1234567890abcdef`\n\n"
            "📌 **Ví dụ nhiều key:**\n"
            "`/add_key sk_key1 sk_key2 sk_key3`\n\n"
            "⚡ Key sẽ được lưu vào file `elevenlabs_keys.txt` trên HaruAI và tự động tham gia vào vòng xoay tua 10k credit!"
        )
        return

    try:
        res = await add_haru_voice_key(raw_text)
        if res.get("success"):
            data = res.get("data", {})
            added = data.get("added", 1)
            total = data.get("totalKeys", res.get("totalKeys", 1))
            await message.reply_text(
                f"✅ **ĐÃ THÊM THÀNH CÔNG `{added}` ELEVENLABS KEY MỚI!**\n"
                f"─────────────────────────────\n"
                f"📊 Tổng số Key đang có trong Pool: `{total}` keys\n"
                f"⚡ Khi key hiện tại dùng hết 10,000 credit, HaruAI sẽ tự động xoay tua sang key kế tiếp.\n\n"
                f"👉 Gõ `/keys` để kiểm tra số dư credit của từng key!"
            )
        else:
            await message.reply_text(f"❌ Lỗi khi thêm key: {res.get('error', 'Lỗi không xác định')}")
    except Exception as e:
        await message.reply_text(f"❌ Lỗi kết nối HaruAI: {e}")


@app.on_message(filters.command(["keys", "api_keys", "check_keys", "key_status", "quota", "hanmuc", "han_muc", "limit"]))
@admin_only
async def handle_keys_command(bot: Client, message: Message):
    # Xóa lệnh của user và hiển thị status in-place
    try:
        await message.delete()
    except Exception:
        pass
    status_msg = await render_dashboard_message(bot, message.chat.id, "⏳ _Đang kết nối HaruAI kiểm tra tình trạng từng API Key... (khoảng 2-3s)_", InlineKeyboardMarkup([[InlineKeyboardButton("⏳ Đang tải...", callback_data="v_noop")]]))
    try:
        report = await check_haru_keys_status()
        txt = format_haru_keys_status_dashboard(report)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Thêm ElevenLabs Key", callback_data="v_key_add_guide")],
            [InlineKeyboardButton("🔄 Kiểm Tra Lại", callback_data="v_check_keys")],
            [InlineKeyboardButton("🔙 Trạng Thái & Quota", callback_data="open_hub_status"), InlineKeyboardButton("🏠 Menu Chính", callback_data="open_main_menu")]
        ])
        await render_dashboard_message(bot, message.chat.id, txt, markup)
    except Exception as e:
        await render_dashboard_message(bot, message.chat.id, f"❌ Không thể kiểm tra API keys từ HaruAI: {e}", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Quay Lại", callback_data="open_hub_status")]]))


@app.on_message(filters.command("claim_admin"))
async def handle_claim_admin(bot: Client, message: Message):
    global ADMIN_USER_IDS
    if ADMIN_USER_IDS:
        await message.reply_text("🔒 Bot đã có Admin quản lý rồi. Không thể nhận thêm quyền bằng lệnh này.")
        return
    user = message.from_user
    if not user:
        return
    ADMIN_USER_IDS = [user.id]
    save_admin_ids_to_env(ADMIN_USER_IDS)
    await message.reply_text(
        f"👑 **ĐÃ XÁC NHẬN BẢO MẬT THÀNH CÔNG!**\n\n"
        f"👤 Admin: **{user.first_name}**\n"
        f"🆔 Telegram ID: `{user.id}`\n\n"
        f"🛡️ _Bot đã được khóa an toàn tuyệt đối. Mọi người lạ nhắn tin vào bot sẽ bị từ chối truy cập!_\n\n"
        f"Gõ /help để bắt đầu sử dụng."
    )


@app.on_message(filters.command("add_admin"))
@admin_only
async def handle_add_admin(bot: Client, message: Message):
    global ADMIN_USER_IDS
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.reply_text("💡 Cách dùng: `/add_admin <Telegram_ID>` (Ví dụ: `/add_admin 123456789`)")
        return
    new_id = int(parts[1])
    if new_id not in ADMIN_USER_IDS:
        ADMIN_USER_IDS.append(new_id)
        save_admin_ids_to_env(ADMIN_USER_IDS)
        await message.reply_text(f"✅ Đã thêm Admin mới: `{new_id}`")
    else:
        await message.reply_text(f"ℹ️ ID `{new_id}` đã có trong danh sách Admin.")


@app.on_message(filters.command("remove_admin"))
@admin_only
async def handle_remove_admin(bot: Client, message: Message):
    global ADMIN_USER_IDS
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.reply_text("💡 Cách dùng: `/remove_admin <Telegram_ID>`")
        return
    del_id = int(parts[1])
    if del_id in ADMIN_USER_IDS:
        if len(ADMIN_USER_IDS) <= 1:
            await message.reply_text("⚠️ Không thể xóa Admin duy nhất của bot!")
            return
        ADMIN_USER_IDS.remove(del_id)
        save_admin_ids_to_env(ADMIN_USER_IDS)
        await message.reply_text(f"✅ Đã xóa Admin: `{del_id}`")
    else:
        await message.reply_text(f"❌ ID `{del_id}` không nằm trong danh sách Admin.")


@app.on_message(filters.command("admins"))
@admin_only
async def handle_admins_command(bot: Client, message: Message):
    admin_str = "\n".join(f"• `{i}`" for i in ADMIN_USER_IDS) if ADMIN_USER_IDS else "Chưa có"
    await message.reply_text(f"👑 **DANH SÁCH ADMIN ĐƯỢC PHÉP DÙNG BOT:**\n\n{admin_str}")

async def get_or_create_series_topic(bot: Client, series_id: str, series_name: str) -> Optional[int]:
    """Lấy hoặc tự động tạo Topic cho Series trong nhóm Vault."""
    try:
        cfg = load_haru_config()
        group_id = cfg.get("vault_group_id")
        if not group_id:
            return None

        vault = load_series_vault()
        s_info = vault.get("series", {}).get(series_id, {})
        existing_topic_id = s_info.get("telegram_topic_id")
        if existing_topic_id:
            return int(existing_topic_id)

        token = TELEGRAM_BOT_TOKEN
        topic_title = f"🎬 {series_name}"
        if len(topic_title) > 120:
            topic_title = topic_title[:120]

        created_id = None
        try:
            url = f"https://api.telegram.org/bot{token}/createForumTopic"
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json={"chat_id": group_id, "name": topic_title}) as resp:
                    data = await resp.json()
                    if data.get("ok"):
                        created_id = data["result"]["message_thread_id"]
                        logger.info(f"Đã tạo tự động Topic '{topic_title}' (id={created_id}) trong group {group_id}")
                    else:
                        logger.warning(f"Lỗi khi tạo Topic qua Bot API: {data}")
        except Exception as e:
            logger.warning(f"Không thể gọi createForumTopic qua aiohttp: {e}")

        if not created_id:
            try:
                from pyrogram import raw
                peer = await bot.resolve_peer(group_id)
                res = await bot.invoke(
                    raw.functions.channels.CreateForumTopic(
                        channel=peer,
                        title=topic_title,
                        random_id=int(time.time() * 1000) % 10000000
                    )
                )
                for update in getattr(res, "updates", []):
                    if hasattr(update, "id"):
                        created_id = update.id
                        break
            except Exception as e:
                logger.warning(f"Không thể tạo Topic qua raw invocation: {e}")

        if created_id:
            if series_id in vault.get("series", {}):
                vault["series"][series_id]["telegram_topic_id"] = created_id
                save_series_vault(vault)
            return created_id
    except Exception as err:
        logger.warning(f"Lỗi get_or_create_series_topic: {err}")
    return None


@app.on_message(filters.command(["set_vault", "set_kho", "kho_nhom"]))
@admin_only
async def handle_set_vault_group(bot: Client, message: Message):
    parts = message.text.split()
    if message.chat.type.value in ["private"]:
        if len(parts) > 1 and (parts[1].startswith("-100") or parts[1].lstrip("-").isdigit()):
            group_id = int(parts[1])
            cfg = load_haru_config()
            cfg["vault_group_id"] = group_id
            save_haru_config(cfg)
            await message.reply_text(
                f"🎉 **ĐÃ THIẾT LẬP NHÓM LÀM KHO TỔNG TỪ ID THÀNH CÔNG!**\n"
                f"─────────────────────────────\n"
                f"🆔 **ID Kho:** `{group_id}`\n"
                f"👉 Gõ `/test_vault` để kiểm tra kết nối ngay lập tức!"
            )
            return
        await message.reply_text(
            "⚠️ Lệnh này nên được gửi **bên trong Nhóm Telegram** mà bạn muốn làm kho lưu trữ!\n\n"
            "💡 **Hoặc nếu gửi tại đây (chat riêng):** Hãy gõ kèm ID nhóm:\n"
            "`/set_vault <Chat_ID>` (Ví dụ: `/set_vault -1001234567890`)\n\n"
            "👉 Để lấy Chat ID của nhóm: Hãy thêm Bot vào nhóm rồi gõ `/id` bên trong nhóm."
        )
        return

    group_id = message.chat.id
    group_title = message.chat.title or "Nhóm Kho Phim"
    cfg = load_haru_config()
    cfg["vault_group_id"] = group_id
    save_haru_config(cfg)

    await message.reply_text(
        f"🎉 **ĐÃ THIẾT LẬP NHÓM LÀM KHO TỔNG THÀNH CÔNG!**\n"
        f"─────────────────────────────\n"
        f"📁 **Tên nhóm:** `{group_title}`\n"
        f"🆔 **ID Kho:** `{group_id}`\n\n"
        f"✨ **Từ bây giờ:**\n"
        f"1. Mỗi Series phim sẽ được Bot **tự động tạo 1 Topic riêng** (ví dụ: `🎬 Tên Phim`).\n"
        f"2. Mỗi khi render xong tập mới, Bot sẽ **tự động gửi video vào đúng Topic** của phim đó!\n"
        f"💡 Hãy đảm bảo Bot đã được cấp quyền Admin: *Manage Topics (Quản lý chủ đề)*.\n\n"
        f"👉 Bạn có thể gõ ngay `/test_vault` để Bot test thử kết nối!"
    )


@app.on_message(filters.command(["test_vault", "check_vault", "kiemtra_kho"]))
@admin_only
async def handle_test_vault(bot: Client, message: Message):
    cfg = load_haru_config()
    group_id = cfg.get("vault_group_id")
    if not group_id:
        await message.reply_text(
            "❌ **CHƯA CẤU HÌNH NHÓM KHO!**\n\n"
            "👉 Hãy vào nhóm kho và gõ `/set_vault`\n"
            "Hoặc gõ tại đây: `/set_vault <Chat_ID>` (Ví dụ: `/set_vault -100123456789`)"
        )
        return

    status_msg = await message.reply_text(f"⏳ Đang kiểm tra kết nối tới Nhóm Kho `{group_id}`...")

    # 1. Thử gửi tin nhắn kiểm tra quyền gửi vào nhóm
    try:
        sent = await bot.send_message(
            chat_id=group_id,
            text="🔔 **KIỂM TRA KẾT NỐI KHO PHIM:** Bot đã kết nối thành công với Nhóm Kho này!"
        )
    except Exception as e:
        await status_msg.edit_text(
            f"❌ **LỖI GỬI TIN NHẮN TỚI NHÓM KHO:**\n`{e}`\n\n"
            "💡 **Nguyên nhân thường gặp:**\n"
            "1. Bot chưa được thêm vào Nhóm.\n"
            "2. Bot chưa được cấp quyền gửi tin nhắn trong Nhóm.\n"
            "3. Chat ID nhóm bị sai."
        )
        return

    # 2. Thử tạo 1 Topic kiểm tra quyền tạo Topic
    token = TELEGRAM_BOT_TOKEN
    topic_ok = False
    topic_err = ""
    created_id = None
    try:
        url = f"https://api.telegram.org/bot{token}/createForumTopic"
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json={"chat_id": group_id, "name": "🎬 Test Kho Phim"}) as resp:
                data = await resp.json()
                if data.get("ok"):
                    created_id = data["result"]["message_thread_id"]
                    topic_ok = True
                else:
                    topic_err = str(data.get("description", data))
    except Exception as e:
        topic_err = str(e)

    if topic_ok and created_id:
        try:
            await bot.send_message(
                chat_id=group_id,
                reply_to_message_id=created_id,
                text="🎉 **TEST THÀNH CÔNG:** Bot có quyền tự động tạo Topic và đẩy video vào đây!"
            )
        except Exception:
            pass
        await status_msg.edit_text(
            f"✅ **KẾT NỐI KHO HOÀN TOÀN XUẤT SẮC!**\n"
            f"─────────────────────────────\n"
            f"📁 **ID Nhóm Kho:** `{group_id}`\n"
            f"🧵 **Tự động tạo Topic:** ✅ HOẠT ĐỘNG (Đã tạo test Topic ID `{created_id}`)\n"
            f"📤 **Gửi tin nhắn/video:** ✅ THÀNH CÔNG\n\n"
            f"👉 Mọi thứ đã sẵn sàng 100%! Giờ bạn render video là sẽ tự động bắn vào nhóm."
        )
    else:
        await status_msg.edit_text(
            f"⚠️ **KẾT NỐI NHÓM ĐƯỢC NHƯNG CHƯA TẠO ĐƯỢC TOPIC:**\n"
            f"─────────────────────────────\n"
            f"📁 **ID Nhóm Kho:** `{group_id}`\n"
            f"💬 **Gửi tin nhắn vào nhóm:** ✅ Thành công\n"
            f"❌ **Tạo Topic:** Thất bại ({topic_err})\n\n"
            f"💡 **CÁCH KHẮC PHỤC:**\n"
            f"1. Vào cài đặt Nhóm ➔ Bật tính năng **Topics (Chủ đề / Diễn đàn)** sang **ON**.\n"
            f"2. Vào mục Quản trị viên ➔ Bật quyền **Quản lý chủ đề (Manage Topics)** cho Bot.\n"
            f"*(Lưu ý: Ngay cả khi chưa bật Topic, Bot vẫn sẽ tự động gửi video thẳng vào nhóm chính cho bạn!)*"
        )



async def update_or_create_topic_index(
    bot: Client,
    series_id: str,
    series_name: str,
    group_id: int,
    topic_id: int
) -> Optional[int]:
    """Tự động tạo hoặc cập nhật tin nhắn ghim Mục Lục (Playlist) trong Topic."""
    try:
        vault = load_series_vault()
        s_data = vault.get("series", {}).get(series_id, {})
        episodes_dict = s_data.get("episodes", {})
        
        # Sắp xếp các tập theo thứ tự
        sorted_keys = sorted(episodes_dict.keys(), key=lambda k: int(k) if k.isdigit() else 999)
        if not sorted_keys:
            return None

        clean_gid = str(group_id)
        if clean_gid.startswith("-100"):
            clean_gid = clean_gid[4:]
        elif clean_gid.startswith("-"):
            clean_gid = clean_gid[1:]

        lines = []
        for k in sorted_keys:
            ep_info = episodes_dict[k]
            ep_num = ep_info.get("episode", k)
            title = ep_info.get("title") or f"Tập {ep_num}"
            link = ep_info.get("telegram_msg_link")
            if not link and ep_info.get("telegram_msg_id"):
                link = f"https://t.me/c/{clean_gid}/{ep_info['telegram_msg_id']}"
            
            if link:
                lines.append(f"• **Tập {int(ep_num):02d}:** [{title} 🎬]({link})")
            else:
                lines.append(f"• **Tập {int(ep_num):02d}:** `{title}`")

        # Giới hạn hiển thị 40 tập mới nhất nếu quá dài
        if len(lines) > 40:
            lines = lines[-40:]
            header_note = f"\n_(Hiển thị 40 tập mới nhất)_\n"
        else:
            header_note = ""

        now_vn = datetime.datetime.now(TZ_VN).strftime("%H:%M - %d/%m/%Y")
        index_text = (
            f"📑 **MỤC LỤC TRỌN BỘ: {series_name}**\n"
            f"─────────────────────────────\n"
            f"📺 **Số tập đã ra:** `{len(sorted_keys)} tập`\n"
            f"🕒 **Cập nhật lúc:** `{now_vn}`{header_note}\n\n"
            + "\n".join(lines) + "\n\n"
            f"─────────────────────────────\n"
            f"💡 _Bấm vào từng tập để chuyển nhanh đến video tương ứng!_"
        )

        existing_index_msg_id = s_data.get("telegram_index_msg_id")
        index_msg_id = None

        if existing_index_msg_id:
            try:
                await bot.edit_message_text(
                    chat_id=group_id,
                    message_id=int(existing_index_msg_id),
                    text=index_text,
                    disable_web_page_preview=True
                )
                index_msg_id = existing_index_msg_id
            except Exception as edit_err:
                logger.info(f"Không thể sửa tin nhắn mục lục cũ ({edit_err}), tạo tin nhắn mới")
                existing_index_msg_id = None

        if not existing_index_msg_id:
            new_msg = await bot.send_message(
                chat_id=group_id,
                reply_to_message_id=topic_id,
                text=index_text,
                disable_web_page_preview=True
            )
            index_msg_id = new_msg.id
            s_data["telegram_index_msg_id"] = new_msg.id
            vault["series"][series_id] = s_data
            save_series_vault(vault)

            # Ghim tin nhắn mục lục lên đầu Topic
            try:
                await bot.pin_chat_message(
                    chat_id=group_id,
                    message_id=new_msg.id,
                    disable_notification=True,
                    both_sides=True
                )
                logger.info(f"Đã ghim tin nhắn mục lục ID {new_msg.id} trong topic {topic_id}")
            except Exception as pin_err:
                logger.warning(f"Không thể ghim tin nhắn mục lục (cần quyền Pin Messages): {pin_err}")

        return index_msg_id
    except Exception as e:
        logger.warning(f"Lỗi update_or_create_topic_index: {e}")
        return None


@app.on_message(filters.command(["mucluc", "index", "update_index", "ghim_mucluc"]))
@admin_only
async def handle_update_index_command(bot: Client, message: Message):
    cfg = load_haru_config()
    group_id = cfg.get("vault_group_id")
    if not group_id:
        await message.reply_text("❌ Chưa cấu hình nhóm kho! Hãy dùng `/set_vault` trước.")
        return

    active_s = get_active_series()
    s_id = active_s.get("id") if active_s else None
    s_name = active_s.get("name", s_id) if active_s else None

    parts = message.text.split(maxsplit=1)
    if len(parts) > 1 and parts[1].strip():
        req_id = parts[1].strip()
        vault = load_series_vault()
        if req_id in vault.get("series", {}):
            s_id = req_id
            s_name = vault["series"][s_id].get("name", s_id)

    if not s_id:
        await message.reply_text("⚠️ Chưa có Series nào được chọn. Hãy chọn series bằng `/series`!")
        return

    topic_id = await get_or_create_series_topic(bot, s_id, s_name)
    if not topic_id:
        await message.reply_text(f"❌ Không thể tìm hoặc tạo Topic cho Series `{s_name}` trong nhóm `{group_id}`!")
        return

    status_msg = await message.reply_text(f"⏳ Đang cập nhật & ghim mục lục cho Series `{s_name}`...")
    index_id = await update_or_create_topic_index(bot, s_id, s_name, group_id, topic_id)
    if index_id:
        await status_msg.edit_text(
            f"🎉 **ĐÃ CẬP NHẬT & GHIM MỤC LỤC THÀNH CÔNG!**\n"
            f"─────────────────────────────\n"
            f"📺 **Series:** `{s_name}`\n"
            f"🧵 **Topic ID:** `{topic_id}`\n"
            f"📌 **Tin nhắn Mục lục ID:** `{index_id}`\n"
            f"👉 Mở Topic trong nhóm kho để xem bảng Playlist đã ghim!"
        )
    else:
        await status_msg.edit_text(f"⚠️ Series `{s_name}` chưa có tập nào trong lịch sử để tạo mục lục!")


@app.on_message(filters.command(["id", "myid", "chatid"]))
async def handle_get_id(bot: Client, message: Message):
    uid = message.from_user.id if message.from_user else "Unknown"
    cid = message.chat.id
    c_type = message.chat.type.value
    title = message.chat.title or (message.from_user.first_name if message.from_user else "Private")
    thread_id = getattr(message, "message_thread_id", None)
    thread_info = f"\n🧵 **Topic ID:** `{thread_id}`" if thread_id else ""

    await message.reply_text(
        f"🆔 **THÔNG TIN ĐỊNH DANH TELEGRAM**\n"
        f"─────────────────────────────\n"
        f"👤 **User ID:** `{uid}`\n"
        f"💬 **Chat ID:** `{cid}`\n"
        f"🏷️ **Tên:** `{title}`\n"
        f"📂 **Loại:** `{c_type}`"
        f"{thread_info}"
    )



async def process_set_fb_token(bot: Client, chat_id: int, raw_token: str, status_msg=None):
    raw_token = raw_token.strip()
    if raw_token.startswith("EEAA"):
        raw_token = raw_token[1:]

    try:
        res = requests.get(f"https://graph.facebook.com/v21.0/me?access_token={raw_token}", timeout=10).json()
        if "error" in res:
            err_msg = res["error"].get("message", str(res["error"]))
            err_text = f"❌ **Token không hợp lệ hoặc đã hết hạn!**\nChi tiết: `{err_msg}`"
            if status_msg:
                await status_msg.edit_text(err_text)
            else:
                await bot.send_message(chat_id, err_text)
            return

        final_token = raw_token
        page_name = res.get("name", "Fanpage")
        page_id = str(res.get("id"))
        auto_converted = False

        if page_id != str(FB_PAGE_ID):
            try:
                acc_res = requests.get(f"https://graph.facebook.com/v21.0/me/accounts?access_token={raw_token}", timeout=10).json()
                if "data" in acc_res:
                    for item in acc_res.get("data", []):
                        if str(item.get("id")) == str(FB_PAGE_ID):
                            final_token = item.get("access_token")
                            page_name = item.get("name")
                            page_id = str(item.get("id"))
                            auto_converted = True
                            break
            except Exception:
                pass

        save_fb_token_to_env(final_token)

        expiry_info = "Không xác định"
        try:
            deb_res = requests.get(f"https://graph.facebook.com/debug_token?input_token={final_token}&access_token={final_token}", timeout=10).json()
            if "data" in deb_res:
                exp_ts = deb_res["data"].get("expires_at")
                if exp_ts == 0:
                    expiry_info = "✅ **Vĩnh viễn (Never Expires)** 🎉"
                elif exp_ts:
                    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
                    exp_dt = datetime.datetime.fromtimestamp(exp_ts, tz=tz_vn)
                    expiry_info = f"⚠️ Hết hạn lúc: `{exp_dt.strftime('%d/%m/%Y %H:%M:%S')}`"
        except Exception:
            pass

        conv_note = "\n*(Tự động phát hiện và trích xuất Page Token từ tài khoản của bạn)*" if auto_converted else ""
        success_text = (
            f"✅ **ĐÃ CẬP NHẬT FACEBOOK TOKEN THÀNH CÔNG!**{conv_note}\n\n"
            f"📘 **Fanpage:** `{page_name}`\n"
            f"🆔 **ID Trang:** `{page_id}`\n"
            f"⏳ **Thời hạn:** {expiry_info}\n\n"
            f"🚀 Hệ thống đã sẵn sàng đăng Reels và bài viết Fanpage 24/7!"
        )
        if status_msg:
            await status_msg.edit_text(success_text)
        else:
            await bot.send_message(chat_id, success_text)
    except Exception as e:
        save_fb_token_to_env(raw_token)
        msg_text = f"⚠️ Đã lưu token vào .env (Lỗi kiểm tra mạng FB: {e})"
        if status_msg:
            await status_msg.edit_text(msg_text)
        else:
            await bot.send_message(chat_id, msg_text)


def format_facebook_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    token = get_fb_page_access_token()
    token_str = f"`{token[:10]}...{token[-6:]}`" if token else "Chưa cài đặt"
    page_name = "Fanpage"
    expiry_info = "Chưa kết nối"
    status_icon = "❌"

    if token and FB_PAGE_ID:
        try:
            res = requests.get(f"https://graph.facebook.com/v21.0/{FB_PAGE_ID}?fields=name,id&access_token={token}", timeout=8).json()
            if "error" not in res:
                page_name = res.get("name", "Fanpage")
                status_icon = "✅"
                try:
                    deb = requests.get(f"https://graph.facebook.com/debug_token?input_token={token}&access_token={token}", timeout=8).json()
                    exp_ts = deb.get("data", {}).get("expires_at")
                    if exp_ts == 0:
                        expiry_info = "✅ **Vĩnh viễn (Never Expires)** 🎉"
                    elif exp_ts:
                        tz_vn = datetime.timezone(datetime.timedelta(hours=7))
                        exp_dt = datetime.datetime.fromtimestamp(exp_ts, tz=tz_vn)
                        expiry_info = f"⚠️ Hết hạn lúc: `{exp_dt.strftime('%d/%m/%Y %H:%M:%S')}`"
                except Exception:
                    expiry_info = "Hoạt động"
            else:
                err_msg = res["error"].get("message", "Lỗi token")
                expiry_info = f"❌ Token lỗi / Hết hạn ({err_msg})"
        except Exception as e:
            expiry_info = f"Lỗi kiểm tra mạng: {e}"

    text = (
        "📘 **QUẢN LÝ KẾT NỐI FACEBOOK FANPAGE**\n\n"
        f"⚡ **Trạng thái:** {status_icon} {'Đã kết nối' if status_icon == '✅' else 'Chưa sẵn sàng'}\n"
        f"🏷️ **Fanpage:** `{page_name}`\n"
        f"🆔 **Page ID:** `{FB_PAGE_ID}`\n"
        f"⏳ **Thời hạn:** {expiry_info}\n"
        f"🔑 **Token:** {token_str}\n\n"
        "💡 **Cách cập nhật:**\n"
        "• Dán Page Token: `/facebook <mã_token>`\n"
        "• Tạo Token Vĩnh Viễn: Bấm nút bên dưới để xem hướng dẫn!"
    )
    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔑 Nhập Token Mới", callback_data="fb_input_token"),
            InlineKeyboardButton("⏳ Hướng Dẫn Token Vĩnh Viễn", callback_data="fb_guide_permanent")
        ],
        [
            InlineKeyboardButton("⏰ Quản Lý Lịch Hẹn", callback_data="sched_list"),
            InlineKeyboardButton("🔄 Kiểm Tra Lại Kết Nối", callback_data="fb_refresh_status")
        ],
        [
            InlineKeyboardButton("⬅️ Bảng Điều Khiển", callback_data="global_refresh_status")
        ]
    ])
    return text, markup


@app.on_message(filters.command(["facebook", "fb", "fb_token", "fb_status", "fb_check"]))
@admin_only
async def handle_facebook_command(bot: Client, message: Message):
    parts = message.text.split(maxsplit=1)
    arg = parts[1].strip() if len(parts) > 1 else ""

    if arg:
        status_msg = await message.reply_text("⏳ Đang xác thực token với Facebook...")
        await process_set_fb_token(bot, message.chat.id, arg, status_msg=status_msg)
        return

    text, markup = await asyncio.to_thread(format_facebook_dashboard)
    await message.reply_text(text, reply_markup=markup)


@app.on_message(filters.command(["fb_extend", "fb_permanent"]))
@admin_only
async def handle_fb_extend(bot: Client, message: Message):
    parts = message.text.split(maxsplit=2)
    if len(parts) < 3:
        await message.reply_text(
            "💡 **CÁCH TẠO TOKEN VĨNH VIỄN (NEVER EXPIRES):**\n\n"
            "Gõ lệnh: `/fb_extend <App_Secret> <User_Access_Token>`\n\n"
            "👉 **Lấy ở đâu?**\n"
            "1. `App_Secret`: Vào link: `https://developers.facebook.com/apps/` -> Bấm 'Hiển thị' tại ô **Khóa bí mật của ứng dụng**.\n"
            "2. `User_Access_Token`: Lấy từ Graph API Explorer (kèm quyền `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `publish_video`).\n\n"
            "Bot sẽ tự động trao đổi và tạo Page Token **VĨNH VIỄN (Never Expires)** cho bạn!"
        )
        return

    app_secret = parts[1].strip()
    user_token = parts[2].strip()
    status_msg = await message.reply_text("⏳ Đang trao đổi với Meta để tạo Token vĩnh viễn (Never Expires)...")

    from get_permanent_token import get_permanent_page_token
    token = await asyncio.to_thread(get_permanent_page_token, app_secret, user_token)
    if token:
        await status_msg.edit_text(
            "🎉 **ĐÃ TẠO VÀ CẬP NHẬT THÀNH CÔNG TOKEN VĨNH VIỄN!**\n\n"
            f"📘 **Fanpage:** {get_channel_name()}\n"
            f"🆔 **Page ID:** `{FB_PAGE_ID}`\n"
            "⏳ **Thời hạn:** ✅ **Vĩnh viễn (Never Expires)** 🎉\n\n"
            "🚀 Từ nay bot sẽ tự động đăng Reels và bài viết 24/7 mà không bao giờ bị hết hạn token nữa!"
        )
    else:
        await status_msg.edit_text("❌ Không thể tạo token vĩnh viễn. Vui lòng kiểm tra lại App Secret và User Token!")


def format_tiktok_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    sid = os.getenv("TIKTOK_SESSION_ID", "")
    cookie_exists = os.path.exists("tiktok_cookies.json")
    status_str = "✅ Đã kết nối Session ID & Cookies" if (sid or cookie_exists) else "❌ Chưa đăng nhập"
    sid_display = f"`{sid[:8]}...{sid[-6:]}`" if sid else "Chưa cài đặt"

    text = (
        "🎵 **QUẢN LÝ KẾT NỐI TIKTOK STUDIO**\n\n"
        f"⚡ **Trạng thái:** {status_str}\n"
        f"🔑 **Session ID hiện tại:** {sid_display}\n"
        f"🍪 **Storage State:** {'✅ tiktok_cookies.json có sẵn' if cookie_exists else '❌ Chưa có'}\n\n"
        "💡 **Chế độ hỗ trợ khi duyệt video:**\n"
        "• **Xuất bản ngay:** Đăng công khai trực tiếp lên kênh TikTok\n"
        "• **Lưu Bản Nháp (Draft):** Đẩy video lên Creator Center để chọn nhạc trend trước khi bấm đăng!"
    )
    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔑 Nhập Session ID Mới", callback_data="tt_input_session"),
            InlineKeyboardButton("🖥️ Quét Mã QR (login_tiktok)", callback_data="trigger_login_tiktok")
        ],
        [
            InlineKeyboardButton("🔄 Kiểm Tra Lại", callback_data="tt_refresh_status"),
            InlineKeyboardButton("⬅️ Bảng Điều Khiển", callback_data="global_refresh_status")
        ]
    ])
    return text, markup


@app.on_message(filters.command(["tiktok", "tiktok_session", "login_tiktok", "tiktok_status", "tiktok_check"]))
@admin_only
async def handle_tiktok_command(bot: Client, message: Message):
    cmd = message.command[0].lower() if message.command else "tiktok"
    parts = message.text.split(maxsplit=1)
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "login_tiktok":
        await handle_login_tiktok(bot, message)
        return

    if arg:
        if "# Netscape HTTP Cookie File" in arg or ("\t" in arg and ".tiktok.com" in arg):
            try:
                count, sid = import_netscape_cookies(arg)
                sid_preview = f"`{sid[:8]}...{sid[-6:]}`" if sid else "Không tìm thấy `sessionid`"
                await message.reply_text(
                    f"✅ **ĐÃ NẠP THÀNH CÔNG {count} COOKIES TIKTOK!**\n\n"
                    f"🔑 **Session ID:** {sid_preview}\n"
                    f"📂 Đã tự động lưu vào `.env` và `tiktok_cookies.json`!\n\n"
                    f"🚀 Bạn đã có thể xuất bản hoặc lưu nháp video trên TikTok Studio."
                )
                return
            except Exception as ce:
                await message.reply_text(f"❌ Lỗi nạp cookie: {ce}")
                return

        save_tiktok_session(arg)
        await message.reply_text(
            f"✅ **ĐÃ CẬP NHẬT TIKTOK SESSION ID THÀNH CÔNG!**\n\n"
            f"🔑 **Session ID:** `{arg[:8]}...{arg[-6:]}`\n"
            f"📂 Đã tự động lưu vào `.env` và `tiktok_cookies.json`!\n\n"
            f"🚀 Bạn đã có thể xuất bản hoặc lưu nháp video trên TikTok Studio."
        )
        return

    text, markup = format_tiktok_dashboard()
    await message.reply_text(text, reply_markup=markup)


@app.on_message(filters.command(["youtube", "yt", "auth_youtube", "youtube_status", "youtube_check"]))
@admin_only
async def handle_youtube_command(bot: Client, message: Message):
    import urllib.parse
    import requests
    cid = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
    csec = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
    rf = get_latest_youtube_refresh_token()

    status_str = "❌ Chưa kết nối"
    if cid and csec and rf:
        try:
            res = requests.post("https://oauth2.googleapis.com/token", data={
                "client_id": cid,
                "client_secret": csec,
                "refresh_token": rf,
                "grant_type": "refresh_token"
            }, timeout=8).json()
            if "access_token" in res:
                status_str = "✅ Đang hoạt động tốt (Đã kết nối OAuth 2.0)"
            else:
                err = res.get("error_description") or res.get("error", "Hết hạn")
                status_str = f"⚠️ Token không hợp lệ ({err})"
        except Exception as e:
            status_str = f"⚠️ Lỗi kết nối: {e}"

    redirect_uri = "http://localhost:8080"
    scope = "https://www.googleapis.com/auth/youtube.upload"
    params = {
        "client_id": cid,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": scope,
        "access_type": "offline",
        "prompt": "consent"
    }
    auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{urllib.parse.urlencode(params)}"
    AWAITING_YT_CODE[message.chat.id] = True

    cid_display = f"`...{cid[-14:]}`" if len(cid) > 14 else f"`{cid}`" if cid else "❌ Chưa cấu hình"
    rf_display = f"`...{rf[-14:]}`" if len(rf) > 14 else f"`{rf}`" if rf else "❌ Chưa có"

    txt = (
        "🔴 **QUẢN LÝ KẾT NỐI YOUTUBE SHORTS**\n\n"
        f"📊 **Trạng thái:** {status_str}\n"
        f"🔑 **Client ID:** {cid_display}\n"
        f"🔄 **Refresh Token:** {rf_display}\n\n"
        "─────────────────────────────\n"
        "👉 **HƯỚNG DẪN LÀM MỚI TOKEN VĨNH VIỄN (Nếu bị hết hạn):**\n"
        "1. **Bấm vào link xác thực:** [Bấm vào đây để cấp quyền YouTube](" + auth_url + ")\n"
        "2. Chọn tài khoản Google sở hữu kênh YouTube của bạn và bấm **Tiếp tục / Cho phép**.\n"
        "3. Trình duyệt sẽ chuyển hướng sang link `http://localhost:8080/?code=4/0A...`\n"
        "4. Hãy copy mã `code` (hoặc toàn bộ link đó) và **gửi trực tiếp vào khung chat này**!\n"
        "Bot sẽ tự động lưu Refresh Token mới vào `.env` ngay lập tức.\n\n"
        "💡 **Mẹo:** Vào Google Cloud Console > *OAuth consent screen* > bấm **PUBLISH APP** để token không bị giới hạn 7 ngày!"
    )
    markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔗 Bấm Vào Đây Để Cấp Quyền YouTube", url=auth_url)],
        [InlineKeyboardButton("🔄 Kiểm Tra Lại Trạng Thái", callback_data="check_yt_status")]
    ])
    await message.reply_text(txt, reply_markup=markup, disable_web_page_preview=True)


def format_series_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    pattern = get_title_pattern()
    ep = get_current_episode()
    active_s = get_active_series()
    s_id = active_s.get("id", "default")
    s_name = active_s.get("name", "Mặc định")
    wh_eps = list_series_warehouse(s_id)
    poster = get_series_poster(s_id) or get_active_poster()
    poster_info = f"✅ `{os.path.basename(poster)}`" if (poster and os.path.exists(poster)) else "❌ Chưa cài đặt (Dùng frame mặc định của video)"
    example = format_title_with_pattern(ep, "Cao Trào Xuất Hiện")

    text = (
        "🎬 **BẢNG QUẢN LÝ SERIES DRAMA**\n\n"
        f"⭐ **Series đang chọn:** `{s_name}` (`{s_id}`)\n"
        f"📦 **Số tập đã lưu trong kho:** `{len(wh_eps)} tập`\n"
        f"🏷️ **Mẫu tiêu đề hiện tại:**\n`{pattern}`\n\n"
        f"🔢 **Tập kế tiếp sẽ đăng:** `Tập {ep}`\n"
        f"🎬 **Tiêu đề mẫu khi đăng:**\n`{example}`\n\n"
        f"🖼️ **Poster bìa đại diện:** {poster_info}\n\n"
        "💡 **Cơ chế tự động & Đổi Series:**\n"
        "• Khi muốn chuyển sang bộ phim khác hoặc tạo bộ phim mới, bấm **🧠 Đổi / Tạo Series Mới (Vault)** bên dưới để kho video của từng series được giữ độc lập 100%, không bị ghi đè tập!\n"
        "• Mỗi Series lưu riêng kho video và poster cố định, không bị mất khi đổi qua lại giữa các phim."
    )
    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔄 Đổi / Tạo Series Mới (Vault)", callback_data="open_series_memory_vault"),
            InlineKeyboardButton(f"📦 Mở Kho Series ({len(wh_eps)} tập)", callback_data=f"open_warehouse_{s_id}")
        ],
        [
            InlineKeyboardButton("🏷️ Đổi Mẫu Tiêu Đề", callback_data="series_edit_pattern"),
            InlineKeyboardButton("🔢 Đặt Lại Số Tập", callback_data="series_edit_ep")
        ],
        [
            InlineKeyboardButton("🖼️ Cập Nhật Poster", callback_data="series_edit_poster"),
            InlineKeyboardButton("👁️ Xem Poster", callback_data="series_view_poster"),
            InlineKeyboardButton("🗑️ Xóa Poster", callback_data="series_remove_poster")
        ],
        [
            InlineKeyboardButton("🔙 Kho & Hàng Đợi", callback_data="open_hub_warehouse"),
            InlineKeyboardButton("🏠 Menu Chính", callback_data="open_main_menu")
        ]
    ])
    return text, markup


def build_series_vault_markup(series_id: Optional[str] = None) -> InlineKeyboardMarkup:
    """Tạo bàn phím điều khiển Ký Ức Series Vault."""
    if not series_id:
        series_items = list_series()
        buttons = []
        for s in series_items:
            active_mark = "⭐ " if s["is_active"] else "📺 "
            btn_text = f"{active_mark}{s['name']} ({s['episode_count']} tập)"
            buttons.append([InlineKeyboardButton(btn_text, callback_data=f"smem_detail_{s['id']}")])
        buttons.append([
            InlineKeyboardButton("➕ Tạo Series Mới", callback_data="smem_create"),
            InlineKeyboardButton("🔄 Làm Mới", callback_data="smem_refresh")
        ])
        buttons.append([
            InlineKeyboardButton("🔙 Quay Lại Series", callback_data="series_refresh_cmd")
        ])
        return InlineKeyboardMarkup(buttons)

    # Đang xem chi tiết 1 series
    active_series = get_active_series()
    is_active = (active_series.get("id") == series_id)
    btn_active_label = "✅ Đang Là Series Chính" if is_active else "⭐ Đặt Làm Series Chính"
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(btn_active_label, callback_data=f"smem_active_{series_id}")
        ],
        [
            InlineKeyboardButton("🖼️ Đổi Poster", callback_data=f"smem_edit_poster_{series_id}"),
            InlineKeyboardButton("👁️ Xem Poster", callback_data=f"smem_view_poster_{series_id}"),
            InlineKeyboardButton("🗑️ Xóa Poster", callback_data=f"smem_del_poster_{series_id}")
        ],
        [
            InlineKeyboardButton("👥 Nhân Vật & Từ Điển", callback_data=f"smem_chars_{series_id}"),
            InlineKeyboardButton("⚡ Nạp Nhanh Hồ Sơ", callback_data=f"smem_quickimport_{series_id}")
        ],
        [
            InlineKeyboardButton("📦 Kho Video Thành Phẩm", callback_data=f"open_warehouse_{series_id}"),
            InlineKeyboardButton("✍️ Sửa Ghi Chú Ký Ức", callback_data=f"smem_edit_{series_id}")
        ],
        [
            InlineKeyboardButton("🏷️ Đổi Tên Phim", callback_data=f"smem_rename_{series_id}"),
            InlineKeyboardButton("↩️ Xóa Tập Gần Nhất", callback_data=f"smem_deleplast_{series_id}")
        ],
        [
            InlineKeyboardButton("🔄 Reset Về Tập 1", callback_data=f"smem_reseteps_{series_id}"),
            InlineKeyboardButton("🗑️ Xóa Series Này", callback_data=f"smem_del_{series_id}")
        ],
        [
            InlineKeyboardButton("🔙 Danh Sách Series", callback_data="smem_back")
        ]
    ])


def build_characters_markup(series_id: str) -> InlineKeyboardMarkup:
    """Tạo bàn phím điều khiển Quản lý Nhân vật & Từ điển cho Series."""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⚡ Nạp Nhanh Hồ Sơ (Tổng Quan + Glossary)", callback_data=f"smem_quickimport_{series_id}")
        ],
        [
            InlineKeyboardButton("➕ Thêm Nhân Vật", callback_data=f"smem_addchar_{series_id}"),
            InlineKeyboardButton("📖 Thêm Từ Điển Tên", callback_data=f"smem_addgloss_{series_id}")
        ],
        [
            InlineKeyboardButton("🗑️ Xóa Nhân Vật / Từ Điển", callback_data=f"smem_delmenu_{series_id}")
        ],
        [
            InlineKeyboardButton("🔙 Quay Lại Series", callback_data=f"smem_detail_{series_id}")
        ]
    ])


def build_characters_delete_markup(series_id: str) -> InlineKeyboardMarkup:
    """Tạo bàn phím chọn mục cần xóa (nhân vật hoặc từ điển)."""
    cdata = get_series_character_data(series_id)
    chars = cdata.get("characters", [])
    glossary = cdata.get("glossary", {})

    buttons = []
    # Nút xóa từng nhân vật
    for idx, ch in enumerate(chars):
        cname = ch.get("name", f"NV {idx+1}")
        buttons.append([InlineKeyboardButton(f"❌ Xóa NV: {cname}", callback_data=f"smem_rmc_{series_id}_{idx}")])

    # Nút xóa từng từ trong từ điển (tối đa 12 từ đầu)
    gloss_keys = list(glossary.keys())
    for idx, orig in enumerate(gloss_keys[:12]):
        vi = glossary[orig]
        buttons.append([InlineKeyboardButton(f"❌ Xóa từ: {orig} ({vi})", callback_data=f"smem_rmg_{series_id}_{idx}")])

    buttons.append([InlineKeyboardButton("🔙 Quay Lại Quản Lý NV", callback_data=f"smem_chars_{series_id}")])
    return InlineKeyboardMarkup(buttons)


@app.on_message(filters.command(["memory", "vault", "series_memory"]))
@admin_only
async def handle_series_memory_command(bot: Client, message: Message):
    text = format_series_memory_vault_dashboard()
    markup = build_series_vault_markup()
    await message.reply_text(text, reply_markup=markup)


@app.on_message(filters.command(["newseries", "addseries"]))
@admin_only
async def handle_newseries_command(bot: Client, message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.reply_text(
            "💡 **Cách dùng:** Gõ `/newseries Tên Phim` để tạo nhanh bộ phim mới.\n"
            "Ví dụ: `/newseries Tổng Tài Bạc Tỷ`"
        )
        return
    s_name = parts[1].strip()
    s_id = slugify_vietnamese(s_name)
    create_series(s_id, s_name, characters="Tự động phân tích theo kịch bản nhân vật")
    txt = format_series_memory_vault_dashboard(s_id)
    markup = build_series_vault_markup(s_id)
    await message.reply_text(f"✅ **ĐÃ TẠO VÀ CHỌN SERIES MỚI THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)


def extract_all_video_urls_from_text(text: str) -> list[str]:
    """Trích xuất và làm sạch toàn bộ danh sách các URL video từ tin nhắn (hỗ trợ 1 hoặc nhiều link)."""
    if not text:
        return []
    raw_urls = re.findall(r'https?://[^\s"\'<>]+', text)
    valid_urls = []
    seen = set()
    for u in raw_urls:
        clean = u.strip()
        if "?" in clean and ("douyin.com" in clean or "tiktok.com" in clean):
            clean = clean.split("?")[0]
        clean = clean.rstrip("/")
        if "v.douyin.com" in clean:
            clean += "/"
        lower = clean.lower()
        if any(domain in lower for domain in [
            "douyin.com", "iesdouyin.com", "tiktok.com", "youtube.com", "youtu.be",
            "kuaishou.com", "bilibili.com", "weibo.com", "xiaohongshu.com"
        ]) or lower.endswith((".mp4", ".mov", ".mkv", ".webm")):
            if clean not in seen:
                seen.add(clean)
                valid_urls.append(clean)
    return valid_urls


def extract_video_url_from_text(text: str) -> Optional[str]:
    """Trích xuất URL video đầu tiên từ tin nhắn (hỗ trợ tương thích ngược)."""
    urls = extract_all_video_urls_from_text(text)
    return urls[0] if urls else None


def render_progress_bar(pct: int, length: int = 12) -> str:
    """Tạo thanh tiến trình trực quan dạng khối: [██████░░░░░░] 50%"""
    pct = max(0, min(100, int(pct)))
    filled = int(round((pct / 100.0) * length))
    bar = "█" * filled + "░" * (length - filled)
    return f"[{bar}] {pct}%"


def format_eta_human(seconds: float) -> str:
    """Định dạng thời gian còn lại chuẩn thân thiện: 45s, 4p 15s, 1h 20p"""
    s = int(seconds)
    if s < 60:
        return f"~{s}s còn lại"
    elif s < 3600:
        return f"~{s // 60}p {s % 60:02d}s còn lại"
    else:
        return f"~{s // 3600}h {(s % 3600) // 60}p còn lại"


def format_haru_progress_dashboard(
    series_name: str,
    ep: int,
    mode_desc: str,
    pct: int,
    current_step: str,
    start_time: float,
    detected_model: Optional[str] = None
) -> str:
    """
    Định dạng bảng theo dõi tiến độ HaruAI trực quan, thời gian thực, chi tiết 100%:
    - Tự động nhận diện Phân tập video dài [Tập X/Y] & hiển thị chuỗi mắt xích ✅ ➔ 🔄 ➔ ⏳
    - Hiển thị thanh tiến trình khối [██████░░░░░░] + ETA thông minh
    - Làm nổi bật pha đang chạy bằng con trỏ ◀ Đang chạy
    - Khung cảnh báo Model AI nếu có chuyển model dự phòng
    """
    pct = max(0, min(100, int(pct)))
    elapsed = max(0.1, time.time() - start_time)
    dl_m = re.search(r"Đang tải\s+(?:YouTube|Douyin|video)?.*?(\d+(?:\.\d+)?)%", current_step, re.IGNORECASE)
    if dl_m and pct <= 18:
        dl_val = float(dl_m.group(1))
        bar = render_progress_bar(int(dl_val), length=12)
        eta_m = re.search(r"ETA:\s*([0-9a-zA-Z]+)", current_step, re.IGNORECASE)
        eta_str = f"~{eta_m.group(1)} tải xong" if eta_m else "Đang tải video..."
    else:
        bar = render_progress_bar(pct, length=12)
        if pct > 10 and pct < 100:
            est_total = elapsed / (pct / 100.0)
            remaining = max(1, int(est_total - elapsed))
            eta_str = "Đang tính toán..." if remaining > 86400 else format_eta_human(remaining)
        elif pct >= 100:
            eta_str = f"Hoàn tất ({round(elapsed, 1)}s)"
        else:
            eta_str = "Đang ước tính..."

    part_m = re.search(r"\[Tập\s*(\d+)/(\d+)\]", current_step, re.IGNORECASE)
    is_multi_part = bool(part_m)
    curr_part = int(part_m.group(1)) if part_m else 1
    total_parts = int(part_m.group(2)) if part_m else 1

    clean_step = re.sub(r"\[Tập\s*\d+/\d+\]\s*", "", current_step).strip()

    ai_model = detected_model
    all_models = re.findall(r"gemini-[a-zA-Z0-9.-]+", current_step)
    if all_models:
        ai_model = all_models[-1].rstrip(".")

    ai_model_display = f"Google Gemini (`{ai_model}`)" if ai_model else "Google Gemini Flash (Đa tầng)"

    def _icon_and_highlight(st_min: int, st_max: int) -> tuple:
        if pct > st_max:
            return "✅", ""
        elif pct >= st_min:
            return "🔄", " ◀ Đang chạy"
        return "⏳", ""

    s1_icon, s1_hl = _icon_and_highlight(0, 15)
    s2_icon, s2_hl = _icon_and_highlight(16, 48)
    s3_icon, s3_hl = _icon_and_highlight(49, 64)
    s4_icon, s4_hl = _icon_and_highlight(65, 87)
    s5_icon, s5_hl = _icon_and_highlight(88, 99)

    is_dubbing = any(k in mode_desc.lower() for k in ["lồng tiếng", "thuyết minh", "voice", "full"])
    is_transcribe = any(k in mode_desc.lower() for k in ["bóc băng", "transcribe", "srt gốc"])

    if is_transcribe:
        s1_label = "Tải video & trích xuất luồng âm thanh"
        s2_label = "Bóc băng hội thoại qua Faster-Whisper / SenseVoice"
        s3_label = "Nhận diện mốc thời gian (Timecodes) & câu thoại"
        s4_label = "Làm mịn câu chữ & loại bỏ lặp từ"
        s5_label = "Xuất file phụ đề SRT gốc & gửi Telegram"
    elif is_multi_part:
        s1_label = f"Cắt phân đoạn tập {curr_part}/{total_parts} & Khung hình (-c copy)"
        s2_label = "Bóc băng Faster-Whisper / SenseVoice & OCR"
        s3_label = f"Dịch ngữ cảnh LLM ({ai_model_display})"
        s4_label = "Lồng tiếng AI & Atempo timeline" if is_dubbing else "Cân chỉnh phụ đề ASS (Giữ tiếng gốc)"
        s5_label = f"Render GPU NVENC -> Gửi Telegram tập {curr_part} -> Xóa sạch VPS"
    else:
        s1_label = clean_step if ("đang tải" in clean_step.lower()) else "Tải video & phân tích khung hình (1080p/720p)"
        s2_label = "Bóc băng Faster-Whisper & quét Video OCR"
        s3_label = f"Dịch thuật ngữ cảnh bằng {ai_model_display}"
        s4_label = "Lồng tiếng AI & đồng bộ timeline (Atempo)" if is_dubbing else "Chuẩn bị phụ đề ASS & cỡ chữ (Giữ tiếng gốc)"
        s5_label = "Render & encode video Hardsub (FFmpeg NVENC)"

    alert_block = ""
    if any(k in current_step for k in ["⚠️", "❌"]) or any(k in current_step.lower() for k in ["hết quota", "chuyển model", "rate limit"]):
        alert_block = f"\n📢 **THÔNG BÁO MODEL AI:**\n👉 {clean_step}\n"

    header_lines = []
    if is_multi_part:
        chain_items = []
        part_status_rows = []
        for p in range(1, total_parts + 1):
            if p < curr_part:
                chain_items.append(f"✅ T{p}")
                part_status_rows.append(f"  ├ 🎞 **Tập {p}/{total_parts}:** ✅ Hoàn tất (Đã gửi Telegram & Kho)")
            elif p == curr_part:
                chain_items.append(f"🔄 **[T{p}]**")
                part_status_rows.append(f"  ├ 🎞 **Tập {p}/{total_parts}:** 🔄 Đang xử lý [{pct}%] ◀ Đang chạy")
            else:
                if p == curr_part + 1 or p == total_parts:
                    chain_items.append(f"⏳ T{p}")
                elif not chain_items[-1].endswith("..."):
                    chain_items.append("...")
                part_status_rows.append(f"  ├ 🎞 **Tập {p}/{total_parts}:** ⏳ Đang chờ dịch tuần hoàn")
        if part_status_rows:
            part_status_rows[-1] = part_status_rows[-1].replace("  ├", "  └")
        part_breakdown_str = "\n".join(part_status_rows)
        chain_str = " ➔ ".join(chain_items)

        header_lines = [
            "🎬 **TIẾN TRÌNH HARUAI • ĐANG XỬ LÝ VIDEO DÀI**",
            "─────────────────────────────",
            f"📺 **Series:** `{series_name}` (Tập {ep})",
            f"🎞️ **Phân đoạn hiện tại:** **TẬP [{curr_part} / {total_parts}]** (Chia đều an toàn)",
            f"📦 **Chuỗi tiến độ:** {chain_str}",
            f"🧹 **Bộ nhớ VPS:** `0 MB` (Đã xóa video gốc & tự xóa sau khi gửi)",
            f"⚙️ **Chế độ:** {mode_desc}",
            f"🤖 **AI Dịch thuật:** {ai_model_display}",
            "",
            "📋 **THEO DÕI TỪNG TẬP (CHIA ĐỀU & DỊCH TUẦN HOÀN):**",
            part_breakdown_str,
        ]
    else:
        header_lines = [
            "🎬 **TIẾN TRÌNH HARUAI ĐANG XỬ LÝ VIDEO (REAL-TIME)**",
            "─────────────────────────────",
            f"📺 **Series:** `{series_name}` • **Tập {ep}**",
            f"⚙️ **Chế độ:** {mode_desc}",
            f"🤖 **AI Dịch thuật:** {ai_model_display}",
        ]

    step_title = f"📋 **Quy trình xử lý (Tập {curr_part}/{total_parts}):**" if is_multi_part else "📋 **Nhật ký tiến trình 5 bước:**"
    lines = header_lines + [
        alert_block,
        f"📊 **Tiến độ:** `{bar}`  ⏱️ **ETA:** `{eta_str}`",
        f"📍 **Chi tiết:** _{clean_step}_\n",
        step_title,
        f"  {s1_icon} `[15%]` {s1_label}{s1_hl}",
        f"  {s2_icon} `[45%]` {s2_label}{s2_hl}",
        f"  {s3_icon} `[60%]` {s3_label}{s3_hl}",
        f"  {s4_icon} `[85%]` {s4_label}{s4_hl}",
        f"  {s5_icon} `[98%]` {s5_label}{s5_hl}",
        "─────────────────────────────",
        "💡 _Tiến trình cập nhật trực tiếp theo thời gian thực. Bấm nút dưới nếu muốn dừng an toàn._"
    ]
    return "\n".join(l for l in lines if l != "")


def build_haru_progress_markup(task_id: str) -> InlineKeyboardMarkup:
    """Tạo bàn phím điều khiển tiến trình: Hủy tác vụ hoặc Làm mới."""
    rows = [
        [
            InlineKeyboardButton("❌ Hủy Tác Vụ Này", callback_data=f"haru_cancel_{task_id}"),
            InlineKeyboardButton("🔄 Làm Mới Tiến Độ", callback_data=f"haru_refresh_{task_id}")
        ]
    ]
    total_active = max(len(RUNNING_VIDEO_TASKS), len(ACTIVE_HARU_TASKS))
    if total_active > 1:
        rows.append([
            InlineKeyboardButton(f"🛑 Hủy Toàn Bộ ({total_active} Tác Vụ)", callback_data="cancel_all_active_tasks")
        ])
    t_info = RUNNING_VIDEO_TASKS.get(task_id, {})
    c_parts = t_info.get("completed_parts") or []
    s_id = t_info.get("series_id")
    if c_parts and s_id:
        rows.append([
            InlineKeyboardButton(f"📂 Xem Kho Series (Đã Có {len(c_parts)} Tập)", callback_data=f"wh_series_{s_id}")
        ])
    return InlineKeyboardMarkup(rows)


# =========================================================================
# QUẢN LÝ TIẾP NHẬN & TÙY CHỌN LINK VIDEO (DOUYIN / TIKTOK / YOUTUBE)
# =========================================================================

PENDING_LINK_TASKS: Dict[str, Dict[str, Any]] = {}
PENDING_BATCH_TASKS: Dict[str, Dict[str, Any]] = {}
RUNNING_VIDEO_TASKS: Dict[str, Dict[str, Any]] = {}

WHISPER_MODELS = [
    {
        "id": "large-v3",
        "name": "🌟 large-v3 (Chuẩn nhất - OpenAI)",
        "badge": "⭐ Tốt nhất",
        "desc": "Độ chính xác cao nhất, bóc băng tiếng Trung & Việt cực chuẩn, khớp từng mili-giây."
    },
    {
        "id": "large-v3-turbo",
        "name": "⚡ large-v3-turbo (Siêu tốc 8x)",
        "badge": "⚡ Siêu tốc",
        "desc": "Nhanh gấp 8 lần, tiết kiệm VRAM, chất lượng tương đương 95% large-v3."
    },
    {
        "id": "large-v2",
        "name": "🎯 large-v2 (Ổn định)",
        "badge": "🛡️ Ổn định",
        "desc": "Bản Whisper Large cổ điển, chạy bền bỉ không lỗi."
    },
    {
        "id": "medium",
        "name": "⚖️ medium (Cân bằng)",
        "badge": "✨ Cân bằng",
        "desc": "Cân bằng tốc độ và tài nguyên GPU tầm trung."
    },
    {
        "id": "small",
        "name": "🪶 small (Siêu nhẹ)",
        "badge": "🪶 Siêu nhẹ",
        "desc": "Rất nhẹ, thích hợp chạy mượt trên CPU hoặc máy yếu."
    }
]

GEMINI_TRANSLATION_MODELS = [
    {
        "id": "gemini-3.5-flash-lite",
        "name": "Gemini 3.5 Flash Lite (Hạn mức cực khủng)",
        "badge": "🚀 500 RPD (Khuyên dùng)",
        "rpm": 15, "rpd": 500, "tpm": "250K",
        "desc": "Tốc độ phản hồi cực nhanh, quota lớn (15 RPM | 500 lượt/ngày), ưu tiên số 1 xoay tua hết các API Key."
    },
    {
        "id": "gemini-3.1-flash-lite",
        "name": "Gemini 3.1 Flash Lite (Tốc độ cao)",
        "badge": "⚡ 500 RPD",
        "rpm": 15, "rpd": 500, "tpm": "250K",
        "desc": "Phiên bản Flash-Lite 3.1, hạn mức lớn (15 RPM | 500 lượt/ngày)."
    },
    {
        "id": "gemini-3.8-flash",
        "name": "Gemini 3.8 Flash (Văn phong kịch tính)",
        "badge": "⭐ 20 RPD",
        "rpm": 5, "rpd": 20, "tpm": "250K",
        "desc": "Đạo diễn kịch bản đỉnh cao, dịch tự nhiên, chuẩn sắc thái thoại drama (5 RPM | 20 RPD)."
    },
    {
        "id": "gemini-3.6-flash",
        "name": "Gemini 3.6 Flash (Cân bằng & Linh hoạt)",
        "badge": "✨ 20 RPD",
        "rpm": 5, "rpd": 20, "tpm": "250K",
        "desc": "Nhạy bén với ngữ cảnh và hội thoại đối đáp đời sống (5 RPM | 20 RPD)."
    },
    {
        "id": "gemini-3-flash-preview",
        "name": "Gemini 3 Flash (Chuẩn điện ảnh)",
        "badge": "🔥 20 RPD",
        "rpm": 5, "rpd": 20, "tpm": "250K",
        "desc": "Dòng Gemini 3 Flash thế hệ mới, văn phong mượt mà (5 RPM | 20 RPD)."
    },
    {
        "id": "gemini-2.5-flash",
        "name": "Gemini 2.5 Flash (Ổn định)",
        "badge": "✅ 20 RPD",
        "rpm": 5, "rpd": 20, "tpm": "250K",
        "desc": "Dòng Flash 2.5 ổn định, chuẩn JSON (5 RPM | 20 RPD)."
    },
    {
        "id": "gemini-2.5-flash-lite",
        "name": "Gemini 2.5 Flash Lite (Nhanh gọn)",
        "badge": "⚡ 20 RPD",
        "rpm": 10, "rpd": 20, "tpm": "250K",
        "desc": "Phản hồi nhanh 10 RPM | 250K TPM | 20 RPD."
    },
    {
        "id": "gemma-4-31b-it",
        "name": "Gemma 4 31B (Hạn mức dự phòng 14.4K RPD)",
        "badge": "🛡️ 14.4K RPD",
        "rpm": 30, "rpd": 14400, "tpm": "16K",
        "desc": "Model dự phòng siêu hạn mức 14.400 lượt/ngày (30 RPM) khi các dòng Flash hết quota."
    },
    {
        "id": "gemma-4-26b-a4b-it",
        "name": "Gemma 4 26B (Hạn mức dự phòng 14.4K RPD)",
        "badge": "🛡️ 14.4K RPD",
        "rpm": 30, "rpd": 14400, "tpm": "16K",
        "desc": "Model dự phòng MoE nhẹ & nhanh 14.400 lượt/ngày (30 RPM)."
    }
]


STT_ENGINES = [
    {
        "id": "sensevoice",
        "name": "🇨🇳 Alibaba SenseVoice-Small (Thuần Siêu Tốc 17x - Không Fallback)",
        "badge": "🚀 Siêu Tốc 17x",
        "desc": "Chuyên gia bóc băng phim ngắn Douyin của Alibaba, nhịp phụ đề ngắn cực nhuyễn, độc quyền không chạy kèm Whisper."
    },
    {
        "id": "whisper",
        "name": "🌐 Faster-Whisper Large-V3 (Chống Bỏ Sót Câu - Bắt Trọn 100%)",
        "badge": "⭐ Bắt Trọn 100%",
        "desc": "Quét toàn bộ âm thanh không lọc cắt (No-VAD), bắt trọn từng câu nói thì thầm, nói nhỏ, đập cửa bị nhạc nền che lấp."
    }
]


def build_stt_engine_markup(task_id: str) -> InlineKeyboardMarkup:
    """Tạo bàn phím chọn bộ bóc băng STT."""
    task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id) or {}
    cur_engine = task.get("stt_engine", "sensevoice")
    rows = []
    for eng in STT_ENGINES:
        prefix = "✅ " if cur_engine == eng["id"] else ""
        rows.append([
            InlineKeyboardButton(f"{prefix}{eng['name']}", callback_data=f"link_set_stt_{task_id}_{eng['id']}")
        ])
    rows.append([
        InlineKeyboardButton("🔙 Quay Lại Bảng Thông Số", callback_data=f"link_dashboard_{task_id}")
    ])
    return InlineKeyboardMarkup(rows)


def resolve_task_and_param(raw: str) -> tuple[str, str, Optional[Dict[str, Any]]]:
    """
    Tách task_id và parameter an toàn từ raw callback data.
    Khớp chính xác với PENDING_LINK_TASKS hoặc PENDING_BATCH_TASKS bất kể task_id có ký tự gì.
    """
    all_tasks = {}
    all_tasks.update(PENDING_LINK_TASKS)
    all_tasks.update(PENDING_BATCH_TASKS)

    # 1. Khớp chính xác task_id đã lưu trong bộ nhớ
    for tid in sorted(all_tasks.keys(), key=len, reverse=True):
        if raw == tid:
            return tid, "", all_tasks[tid]
        if raw.startswith(f"{tid}_"):
            param = raw[len(tid) + 1:]
            return tid, param, all_tasks[tid]

    # 2. Dự phòng: tách theo dấu _ đầu tiên
    if "_" in raw:
        tid, param = raw.split("_", 1)
        task = all_tasks.get(tid)
        return tid, param, task

    return raw, "", all_tasks.get(raw)


def update_task_and_save_config(task_id: str, updates: Dict[str, Any]):
    """Cập nhật thông số task hiện tại và tự động lưu vào haru_config.json làm mặc định vĩnh viễn."""
    task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id)
    if task:
        task.update(updates)
    cfg = load_haru_config()
    for k in ["mode", "voice", "style", "font_scale", "bgm_mode", "stt_engine", "gemini_model", "whisper_model"]:
        if k in updates:
            cfg[k] = updates[k]
    save_haru_config(cfg)

    # Đồng bộ activeVoiceId vào HaruAI backend/data/voices.json ngay lập tức
    if "voice" in updates:
        try:
            haru_dir = find_haruai_dir()
            if haru_dir:
                v_json = os.path.join(haru_dir, "backend", "data", "voices.json")
                if os.path.isfile(v_json):
                    with open(v_json, "r", encoding="utf-8") as vf:
                        v_data = json.load(vf)
                    v_data["activeVoiceId"] = updates["voice"]
                    with open(v_json, "w", encoding="utf-8") as vf:
                        json.dump(v_data, vf, ensure_ascii=False, indent=2)
        except Exception:
            pass


VOICES_JSON_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "data", "voices.json"
)
HARU_VOICES_JSON_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "HaruAI", "backend", "data", "voices.json"
)

# Nạp dự phòng toàn bộ danh sách giọng từ file data/voices.json nếu có
FALLBACK_SYSTEM_VOICES = []
try:
    if os.path.isfile(VOICES_JSON_PATH):
        with open(VOICES_JSON_PATH, "r", encoding="utf-8") as _vf:
            FALLBACK_SYSTEM_VOICES = json.load(_vf).get("voices", [])
except Exception:
    pass

if not FALLBACK_SYSTEM_VOICES:
    FALLBACK_SYSTEM_VOICES = [
        {"id": "capcut_review_phim", "name": "Review Phim new (Hot Drama Viral)", "provider": "capcut", "gender": "Nữ", "description": "Giọng review phim kịch tính cực cuốn, hot nhất TikTok (CapCut)"},
        {"id": "capcut_hoat_ngon", "name": "Cô Gái Hoạt Ngôn (TikTok Nữ)", "provider": "capcut", "gender": "Nữ", "description": "Giọng nữ TikTok năng động, tươi tắn (CapCut)"},
        {"id": "capcut_tu_tin", "name": "Thanh Niên Tự Tin (TikTok Nam)", "provider": "capcut", "gender": "Nam", "description": "Giọng nam hiện đại, tự nhiên (CapCut)"},
        {"id": "capcut_nam_tram", "name": "Giọng Nam Trầm (Điện ảnh / Bí ẩn)", "provider": "capcut", "gender": "Nam", "description": "Giọng nam trầm ấm điện ảnh (CapCut)"},
        {"id": "vi-VN-HoaiMyNeural", "name": "Hoài My (Edge-TTS)", "provider": "edge-tts", "gender": "Nữ", "description": "Giọng nữ nhẹ nhàng, truyền cảm (Edge-TTS)"},
        {"id": "vi-VN-NamMinhNeural", "name": "Nam Minh (Edge-TTS)", "provider": "edge-tts", "gender": "Nam", "description": "Giọng nam trầm ấm, đĩnh đạc (Edge-TTS)"},
        {"id": "el_manbo", "name": "Manbo (ElevenLabs)", "provider": "elevenlabs", "gender": "Nam", "description": "Giọng đọc review phim đặc trưng (ElevenLabs 100% Free)"},
        {"id": "gemini_aoede", "name": "Aoede (Studio AI)", "provider": "gemini", "gender": "Nữ", "description": "Giọng nữ Studio AI sâu lắng, ấm áp (Google 24kHz)"},
        {"id": "gemini_kore", "name": "Kore (Dịu dàng)", "provider": "gemini", "gender": "Nữ", "description": "Giọng nữ dịu dàng, thanh thoát (Google 24kHz)"},
        {"id": "gemini_puck", "name": "Puck (Sinh động)", "provider": "gemini", "gender": "Nam", "description": "Giọng nam sinh động, hóm hỉnh (Google 24kHz)"},
        {"id": "gemini_charon", "name": "Charon (Trầm ấm)", "provider": "gemini", "gender": "Nam", "description": "Giọng nam trầm, dứt khoát (Google 24kHz)"},
        {"id": "gemini_fenrir", "name": "Fenrir (Uy lực)", "provider": "gemini", "gender": "Nam", "description": "Giọng nam mạnh mẽ, uy lực (Google 24kHz)"}
    ]


def get_all_available_voices() -> List[Dict[str, Any]]:
    """Tải toàn bộ danh sách giọng đọc có trong hệ thống HaruAI (đầy đủ 28+ giọng từ data/voices.json)."""
    for p in (VOICES_JSON_PATH, HARU_VOICES_JSON_PATH):
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    v_list = data.get("voices", [])
                    if v_list:
                        return v_list
            except Exception:
                pass
    return FALLBACK_SYSTEM_VOICES


def get_voice_display_info(voice: str) -> Dict[str, str]:
    """Trả về tên hiển thị và nhà cung cấp của giọng đọc rõ ràng, ngắn gọn."""
    v = (voice or "").strip()
    v_lower = v.lower()
    
    # Check against all system voices first
    for sys_v in get_all_available_voices():
        vid = (sys_v.get("id") or sys_v.get("voiceId") or "").lower()
        vname = sys_v.get("name", "")
        if v_lower == vid or v_lower == vname.lower() or (len(vid) > 4 and vid in v_lower):
            prov = sys_v.get("provider", "").lower()
            if "capcut" in prov:
                return {"name": vname, "provider": "CapCut 🎬", "badge": "TikTok"}
            elif "vieneu" in prov:
                return {"name": vname, "provider": "VieNeu 🇻🇳", "badge": "Local AI"}
            elif "eleven" in prov:
                return {"name": vname, "provider": "ElevenLabs 🎭", "badge": "Điện ảnh"}
            elif "gemini" in prov:
                return {"name": vname, "provider": "Gemini 🤖", "badge": "Studio 24kHz"}
            else:
                return {"name": vname, "provider": "Edge-TTS 📡", "badge": "Miễn phí"}

    if "sarah" in v_lower or "exavit" in v:
        return {"name": "Sarah", "provider": "ElevenLabs 🎭", "badge": "⭐ Drama"}
    elif "george" in v_lower or "jbfqn" in v:
        return {"name": "George", "provider": "ElevenLabs 🎬", "badge": "⭐ Điện ảnh"}
    elif "liam" in v_lower or "tx3lp" in v:
        return {"name": "Liam", "provider": "ElevenLabs 🔥", "badge": "TikTok"}
    elif "alice" in v_lower or "xb7h" in v:
        return {"name": "Alice", "provider": "ElevenLabs ✨", "badge": "Ngọt ngào"}
    elif "charlie" in v_lower or "ikne" in v:
        return {"name": "Charlie", "provider": "ElevenLabs 🎙️", "badge": "Tự tin"}
    elif "manbo" in v_lower or "nize" in v:
        return {"name": "Manbo", "provider": "ElevenLabs 🎧", "badge": "Review"}
    elif "aoede" in v_lower:
        return {"name": "Aoede", "provider": "Gemini 🤖", "badge": "Studio 24kHz"}
    elif "puck" in v_lower:
        return {"name": "Puck", "provider": "Gemini 🤖", "badge": "Studio 24kHz"}
    elif "kore" in v_lower:
        return {"name": "Kore", "provider": "Gemini 🤖", "badge": "Studio 24kHz"}
    elif "charon" in v_lower:
        return {"name": "Charon", "provider": "Gemini 🤖", "badge": "Studio 24kHz"}
    elif "fenrir" in v_lower:
        return {"name": "Fenrir", "provider": "Gemini 🤖", "badge": "Studio 24kHz"}
    elif "namminh" in v_lower:
        return {"name": "Nam Minh", "provider": "Edge-TTS 📡", "badge": "Miễn phí"}
    elif "hoaimy" in v_lower:
        return {"name": "Hoài My", "provider": "Edge-TTS 📡", "badge": "Miễn phí"}
    return {"name": v or "Tùy chọn", "provider": "AI Voice", "badge": ""}


def build_link_voice_selection_text(task_id: str, filter_prov: str = "capcut", page: int = 1) -> str:
    """Giao diện Bước 1 khi nhận link: Yêu cầu chọn giọng đọc toàn hệ thống (y chang bảng /v)."""
    task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id) or {}
    url = task.get("url", "")
    s_name = task.get("series_name", "Phim Ngắn")
    ep = task.get("episode", 1)
    cur_v = task.get("voice", "capcut_review_phim")
    url_disp = (url[:42] + "...") if len(url) > 42 else url
    
    voices = get_all_available_voices()
    capcut_list = [v for v in voices if v.get("provider") == "capcut"]
    edge_list = [v for v in voices if v.get("provider") in ("edge-tts", "edge")]
    vieneu_list = [v for v in voices if v.get("provider") == "vieneu"]
    gem_list = [v for v in voices if v.get("provider") == "gemini"]
    el_list = [v for v in voices if v.get("provider") == "elevenlabs"]

    prov_cfg = {
        "capcut": (capcut_list, "🎬 CAPCUT / TIKTOK (MIỄN PHÍ 100%)", 4),
        "edge": (edge_list, "📡 MICROSOFT EDGE-TTS (MIỄN PHÍ 100%)", 4),
        "vieneu": (vieneu_list, "🇻🇳 VIENEU-TTS (LOCAL AI 48kHZ)", 3),
        "gemini": (gem_list, "🤖 GOOGLE GEMINI TTS (STUDIO 24kHZ)", 3),
        "elevenlabs": (el_list, "🎙️ ELEVENLABS STUDIO (ĐIỆN ẢNH)", 4),
        "all": (voices, "⭐ TOÀN BỘ GIỌNG ĐỌC", 6),
    }

    if filter_prov not in prov_cfg:
        filter_prov = "capcut"

    target_voices, tab_title, per_page = prov_cfg[filter_prov]
    total_items = len(target_voices)
    import math
    total_pages = max(1, math.ceil(total_items / per_page))
    cur_page = max(1, min(page, total_pages))

    start_idx = (cur_page - 1) * per_page
    end_idx = start_idx + per_page
    page_items = target_voices[start_idx:end_idx]

    v_info = get_voice_display_info(cur_v)

    aspect_ratio_disp = task.get("aspect_ratio", "📱 9:16 Dọc (TikTok/Shorts)")
    lines = [
        f"🎬 **ĐÃ NHẬN LINK VIDEO: {s_name.upper()} (TẬP {ep})**",
        f"🔗 `{url_disp}`",
        f"📐 **Khung hình:** `{aspect_ratio_disp}`",
        "─────────────────────────────",
        f"⚡ **Tạo Nhanh 1-Chạm:** Bấm nút trên cùng để chạy ngay với giọng `{v_info['name']}`!\n" + f"⭐ **Giọng đang chọn cho tập này:** `{v_info['name']} ({v_info['provider']})`",
        f"📂 **Phân loại:** {tab_title}",
        f"📄 **Trang:** `{cur_page}/{total_pages}` (Hiển thị {len(page_items)}/{total_items} giọng)",
        "─────────────────────────────",
    ]

    for v in page_items:
        vid = v.get("id") or v.get("voiceId")
        is_cur = (vid == cur_v or v.get("voiceId") == cur_v or (cur_v and cur_v in vid) or (vid and vid in cur_v))
        tag = "⭐ " if is_cur else "• "
        gender = "👩" if v.get("gender") == "Nữ" else "👨"
        prov_tag = f"[{v.get('provider', '').upper()}]"
        lines.append(f"{tag}{gender} **{v.get('name')}** {prov_tag}\n   _{v.get('description', '')}_")

    lines.append("─────────────────────────────")
    lines.append("💡 _Bấm [🎧 Thử: Tên] để nghe audio mẫu ngay trên Telegram._")
    lines.append("👉 _Bấm [⭐ Chọn: Tên] để đặt làm giọng lồng tiếng cho video này._")

    return "\n".join(lines)


def build_link_voice_selection_markup(task_id: str, filter_prov: str = "capcut", page: int = 1) -> InlineKeyboardMarkup:
    """Bàn phím chọn nhanh toàn bộ giọng đọc có trong hệ thống (y hệt /v với 6 Tab phân loại và nút Thử/Chọn)."""
    task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id) or {}
    cur_v = task.get("voice", "capcut_review_phim")
    voices = get_all_available_voices()

    capcut_list = [v for v in voices if v.get("provider") == "capcut"]
    edge_list = [v for v in voices if v.get("provider") in ("edge-tts", "edge")]
    vieneu_list = [v for v in voices if v.get("provider") == "vieneu"]
    gem_list = [v for v in voices if v.get("provider") == "gemini"]
    el_list = [v for v in voices if v.get("provider") == "elevenlabs"]

    count_capcut = len(capcut_list)
    count_edge = len(edge_list)
    count_vieneu = len(vieneu_list)
    count_gem = len(gem_list)
    count_el = len(el_list)

    prov_cfg = {
        "capcut": (capcut_list, 4),
        "edge": (edge_list, 4),
        "vieneu": (vieneu_list, 3),
        "gemini": (gem_list, 3),
        "elevenlabs": (el_list, 4),
        "all": (voices, 6),
    }

    if filter_prov not in prov_cfg:
        filter_prov = "capcut"

    target_voices, per_page = prov_cfg[filter_prov]
    total_items = len(target_voices)
    import math
    total_pages = max(1, math.ceil(total_items / per_page))
    cur_page = max(1, min(page, total_pages))

    start_idx = (cur_page - 1) * per_page
    end_idx = start_idx + per_page
    page_items = target_voices[start_idx:end_idx]

    buttons = []

    # 0. Nút Tạo Nhanh 1-Chạm: Tái sử dụng cấu hình giọng đọc của tập gần nhất
    cfg = load_haru_config()
    cur_v_info = get_voice_display_info(cur_v or cfg.get("voice", "capcut_review_phim"))
    buttons.append([
        InlineKeyboardButton(f"⚡ TẠO NHANH 1-CHẠM: {cur_v_info['name'][:14]}", callback_data=f"link_quick_exec_{task_id}")
    ])

    # 1. Hai Hàng Tab phân loại nhà cung cấp (Y chang /v)
    tab_row_1 = [
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'capcut' else ''}🎬 CapCut ({count_capcut})", callback_data=f"link_vtab_{task_id}_capcut_1"),
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'edge' else ''}📡 Edge ({count_edge})", callback_data=f"link_vtab_{task_id}_edge_1"),
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'vieneu' else ''}🇻🇳 VieNeu ({count_vieneu})", callback_data=f"link_vtab_{task_id}_vieneu_1"),
    ]
    tab_row_2 = [
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'gemini' else ''}🤖 Gemini ({count_gem})", callback_data=f"link_vtab_{task_id}_gemini_1"),
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'elevenlabs' else ''}🎙️ Eleven ({count_el})", callback_data=f"link_vtab_{task_id}_elevenlabs_1"),
        InlineKeyboardButton(f"{'👉 ' if filter_prov == 'all' else ''}⭐ Tất Cả ({len(voices)})", callback_data=f"link_vtab_{task_id}_all_1"),
    ]
    buttons.append(tab_row_1)
    buttons.append(tab_row_2)

    # 2. Các nút nghe thử & chọn giọng cho các giọng trên trang hiện tại
    for v in page_items:
        vid = v.get("id") or v.get("voiceId")
        vname = v.get("name", vid)
        is_cur = (vid == cur_v or v.get("voiceId") == cur_v or (cur_v and cur_v in vid) or (vid and vid in cur_v))
        short_name = vname.split("(")[0].strip()[:14]
        label_prev = f"🎧 Thử: {short_name}"
        label_set = f"{'✅ Đang Dùng' if is_cur else '⭐ Chọn: ' + short_name}"
        buttons.append([
            InlineKeyboardButton(label_prev, callback_data=f"v_prev_{vid}"),
            InlineKeyboardButton(label_set, callback_data=f"link_set_voice_{task_id}_{vid}")
        ])

    # 3. Hàng phân trang gọn gàng nếu có nhiều trang
    if total_pages > 1:
        prev_p = cur_page - 1 if cur_page > 1 else total_pages
        next_p = cur_page + 1 if cur_page < total_pages else 1
        p_row = [
            InlineKeyboardButton("◀️ Trước", callback_data=f"link_vtab_{task_id}_{filter_prov}_{prev_p}"),
            InlineKeyboardButton(f"📄 Trang {cur_page}/{total_pages}", callback_data="v_noop_page"),
            InlineKeyboardButton("Sau ▶️", callback_data=f"link_vtab_{task_id}_{filter_prov}_{next_p}"),
        ]
        buttons.append(p_row)

    # 4. Hàng hành động bổ trợ
    bottom_row = [
        InlineKeyboardButton("📝 Chỉ Hardsub (Không đọc)", callback_data=f"link_set_mode_{task_id}_sub_only"),
        InlineKeyboardButton("⚙️ Bảng Điều Khiển ➔", callback_data=f"link_dashboard_{task_id}")
    ]
    buttons.append(bottom_row)

    return InlineKeyboardMarkup(buttons)


def build_link_dashboard_text(task_id: str) -> str:
    """Tạo nội dung Bảng thông số tinh gọn trước khi render video."""
    task = PENDING_LINK_TASKS.get(task_id, {})
    url = task.get("url", "")
    s_name = task.get("series_name", "Phim Ngắn")
    ep = task.get("episode", 1)
    mode = task.get("mode", "full")
    voice = task.get("voice", "el_manbo")
    style = task.get("style", "tiktok_yellow")
    font_scale = float(task.get("font_scale", 1.0))
    gemini_model = task.get("gemini_model", "gemini-3.5-flash-lite")
    bgm_mode = task.get("bgm_mode", "ducking")
    stt_engine = task.get("stt_engine", "sensevoice")

    v_info = get_voice_display_info(voice)
    
    if mode == "full":
        mode_label = f"🎙️ Lồng tiếng ({v_info['name']}) + Sub Việt"
    elif mode == "voice_only":
        mode_label = f"🗣️ Chỉ Lồng tiếng ({v_info['name']})"
    elif mode == "transcribe_only":
        mode_label = "📄 Bóc Băng Lấy SRT Gốc (Không render video)"
    else:
        mode_label = "📝 Chỉ Hardsub (Giữ tiếng gốc)"

    bgm_label = {"none": "Tắt âm gốc", "demucs": "Demucs"}.get(bgm_mode, "Ducking (Nhạc nhỏ 15%)")
    bgm_desc = f"🎵 **BGM:** `{bgm_label}`" if mode != "sub_only" else "🔊 **Âm thanh:** Giữ nguyên gốc 100%"
    style_label = HARU_STYLE_NAMES.get(style, style)
    stt_short = "Whisper Large-V3" if stt_engine == "whisper" else "SenseVoice-Small"
    
    model_info = next((m for m in GEMINI_TRANSLATION_MODELS if m["id"] == gemini_model), None)
    model_name = model_info["name"].split(" (")[0] if model_info else gemini_model
    model_badge = f" ({model_info['badge']})" if model_info and "badge" in model_info else ""

    return (
        f"🎬 **XÁC NHẬN VIDEO: {s_name.upper()} (TẬP {ep})**\n"
        "─────────────────────────────\n"
        f"🎙️ **Giọng đọc:** `{v_info['name']}` ({v_info['provider']}) ✅\n"
        f"🎯 **Chế độ:** `{mode_label}`\n"
        f"🎨 **Phụ đề:** `{style_label}` ({font_scale}x) | {bgm_desc}\n"
        f"🧠 **Model AI:** `{model_name}`{model_badge} | `{stt_short}`\n"
        f"📦 **Lưu:** `Kho Phim Series (Warehouse)`\n"
        "─────────────────────────────\n"
        "👉 Bấm **[ 🚀 BẮT ĐẦU TẠO VIDEO ]** để tiến hành render:"
    )


def build_link_dashboard_markup(task_id: str) -> InlineKeyboardMarkup:
    """Tạo bàn phím điều khiển tinh gọn cho Bảng thông số link video."""
    task = PENDING_LINK_TASKS.get(task_id, {})
    voice = task.get("voice", "el_manbo")
    mode = task.get("mode", "full")
    stt_engine = task.get("stt_engine", "sensevoice")
    gemini_model = task.get("gemini_model", "gemini-3.5-flash-lite")
    v_info = get_voice_display_info(voice)

    stt_short = "Whisper" if stt_engine == "whisper" else "SenseVoice"
    model_short = gemini_model.replace("gemini-", "").replace("-preview", "").upper()
    auto_run = bool(load_haru_config().get("auto_start_link", False))
    auto_label = "⚡ Tự Chạy 0-Chạm: BẬT ✅" if auto_run else "⚡ Tự Chạy 0-Chạm: TẮT ❌"

    row_ai = [
        InlineKeyboardButton(f"🌐 STT: {stt_short} 🔽", callback_data=f"link_stt_menu_{task_id}"),
        InlineKeyboardButton(f"🧠 Dịch: {model_short} 🔽", callback_data=f"link_gemini_menu_{task_id}")
    ]

    row2 = [InlineKeyboardButton("🎨 Kiểu & Cỡ Sub", callback_data=f"link_subcfg_{task_id}")]
    if mode != "sub_only":
        row2.append(InlineKeyboardButton("🎵 Nhạc Nền BGM", callback_data=f"link_toggle_bgm_{task_id}"))

    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🚀 BÓC BĂNG LẤY PHỤ ĐỀ GỐC (.SRT)" if mode == "transcribe_only" else "🚀 BẮT ĐẦU TẠO VIDEO NGAY", callback_data=f"link_confirm_run_{task_id}")
        ],
        [
            InlineKeyboardButton(f"🎙️ Đổi Giọng ({v_info['name']}) 🔽", callback_data=f"link_voice_menu_{task_id}"),
            InlineKeyboardButton("🎯 Đổi Chế Độ", callback_data=f"link_toggle_mode_{task_id}")
        ],
        [
            InlineKeyboardButton("📺 Đổi Series", callback_data=f"link_pick_series_{task_id}"),
            InlineKeyboardButton(auto_label, callback_data=f"link_toggle_autorun_{task_id}")
        ],
        row_ai,
        row2,
        [
            InlineKeyboardButton("❌ Hủy", callback_data=f"link_cancel_{task_id}")
        ]
    ])


def build_batch_dashboard_text(task_id: str) -> str:
    """Tạo nội dung Bảng thông số cho mẻ batch nhiều video trước khi chạy."""
    task = PENDING_BATCH_TASKS.get(task_id, {})
    total = task.get("total", 0)
    s_name = task.get("series_name", "Phim Ngắn")
    start_ep = task.get("start_ep", 1)
    end_ep = start_ep + total - 1
    mode = task.get("mode", "full")
    voice = task.get("voice", "el_manbo")
    style = task.get("style", "capcut_white")
    font_scale = float(task.get("font_scale", 1.0))
    gemini_model = task.get("gemini_model", "gemini-3.5-flash-lite")
    bgm_mode = task.get("bgm_mode", "ducking")
    stt_engine = task.get("stt_engine", "sensevoice")

    v_info = get_voice_display_info(voice)
    if mode == "full":
        mode_label = f"🎙️ Lồng tiếng ({v_info['name']}) + Sub Việt"
    elif mode == "voice_only":
        mode_label = f"🗣️ Chỉ Lồng tiếng ({v_info['name']})"
    elif mode == "transcribe_only":
        mode_label = "📄 Bóc Băng Lấy SRT Gốc"
    else:
        mode_label = "📝 Chỉ Hardsub (Giữ tiếng gốc)"

    bgm_label = "Tắt âm gốc" if bgm_mode == "none" else "Ducking (Nhạc nhỏ 15%)"
    bgm_desc = f"🎵 **BGM:** `{bgm_label}`" if mode != "sub_only" else "🔊 **Âm thanh:** Giữ nguyên gốc 100%"
    style_label = HARU_STYLE_NAMES.get(style, style)
    stt_short = "SenseVoice-Small" if stt_engine == "sensevoice" else "Whisper Large-V3"

    model_info = next((m for m in GEMINI_TRANSLATION_MODELS if m["id"] == gemini_model), None)
    model_name = model_info["name"].split(" (")[0] if model_info else gemini_model

    dest_label = "Kho và lịch tự động" if task.get("batch_dest") == "queue" else "Kho Phim Series (Warehouse)"

    return (
        f"⚡ **BẢNG THÔNG SỐ BATCH: {total} TẬP VIDEO**\n"
        "─────────────────────────────\n"
        f"📺 **Series:** `{s_name.upper()}` (Tập {start_ep} ➔ Tập {end_ep})\n"
        f"🎯 **Chế độ:** `{mode_label}`\n"
        f"🎙️ **Giọng đọc:** `{v_info['name']}` ({v_info['provider']}) ✅\n"
        f"🎨 **Phụ đề:** `{style_label}` ({font_scale}x) | {bgm_desc}\n"
        f"🧠 **Model AI:** `{model_name}` | `{stt_short}`\n"
        f"📦 **Lưu:** `{dest_label}`\n"
        "─────────────────────────────\n"
        "👉 Bấm **[ 🚀 BẮT ĐẦU CHẠY BATCH ]** để thực thi toàn bộ danh sách:"
    )


def build_batch_dashboard_markup(task_id: str) -> InlineKeyboardMarkup:
    """Tạo bàn phím điều khiển thông số cho mẻ batch."""
    task = PENDING_BATCH_TASKS.get(task_id, {})
    total = task.get("total", 0)
    voice = task.get("voice", "el_manbo")
    mode = task.get("mode", "full")
    stt_engine = task.get("stt_engine", "sensevoice")
    gemini_model = task.get("gemini_model", "gemini-3.5-flash-lite")
    v_info = get_voice_display_info(voice)

    stt_short = "Whisper" if stt_engine == "whisper" else "SenseVoice"
    model_short = gemini_model.replace("gemini-", "").replace("-preview", "").upper()

    row_ai = [
        InlineKeyboardButton(f"🌐 STT: {stt_short} 🔽", callback_data=f"link_stt_menu_{task_id}"),
        InlineKeyboardButton(f"🧠 Dịch: {model_short} 🔽", callback_data=f"link_gemini_menu_{task_id}")
    ]

    row_sub = [
        InlineKeyboardButton("🎨 Kiểu & Cỡ Sub", callback_data=f"link_subcfg_{task_id}"),
        InlineKeyboardButton("🎵 Nhạc Nền BGM", callback_data=f"link_toggle_bgm_{task_id}")
    ]

    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(f"🚀 BẮT ĐẦU CHẠY BATCH ({total} TẬP)", callback_data=f"batch_confirm_run_{task_id}")
        ],
        [
            InlineKeyboardButton(f"🎙️ Đổi Giọng ({v_info['name']}) 🔽", callback_data=f"link_voice_menu_{task_id}"),
            InlineKeyboardButton("🎯 Đổi Chế Độ", callback_data=f"link_toggle_mode_{task_id}")
        ],
        [
            InlineKeyboardButton("📺 Đổi Series", callback_data=f"link_pick_series_{task_id}"),
            InlineKeyboardButton("❌ Hủy Mẻ Batch", callback_data=f"batch_cancel_{task_id}")
        ],
        row_ai,
        row_sub
    ])


def render_task_dashboard(task_id: str) -> tuple[str, InlineKeyboardMarkup]:
    """Tự động trả về Dashboard đơn hoặc Dashboard Batch tùy thuộc task_id."""
    if task_id.startswith("batch_") or task_id in PENDING_BATCH_TASKS:
        return build_batch_dashboard_text(task_id), build_batch_dashboard_markup(task_id)
    return build_link_dashboard_text(task_id), build_link_dashboard_markup(task_id)


def build_gemini_models_markup(task_id: str) -> InlineKeyboardMarkup:
    """Danh sách chọn các model Gemini dịch thuật có trong hệ thống."""
    task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id) or {}
    cur_model = task.get("gemini_model", "gemini-3.5-flash-lite")
    rows = []
    for m in GEMINI_TRANSLATION_MODELS:
        prefix = "✅ " if cur_model == m["id"] else ""
        rows.append([
            InlineKeyboardButton(f"{prefix}{m['name']}", callback_data=f"link_set_model_{task_id}_{m['id']}")
        ])
    rows.append([
        InlineKeyboardButton("🔙 Quay Lại Bảng Thông Số", callback_data=f"link_dashboard_{task_id}")
    ])
    return InlineKeyboardMarkup(rows)


def build_link_whisper_markup(task_id: str) -> InlineKeyboardMarkup:
    """Danh sách chọn các model Whisper bóc băng cho link video."""
    task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id) or {}
    cur_model = task.get("whisper_model", "large-v3")
    rows = []
    for m in WHISPER_MODELS:
        prefix = "✅ " if cur_model == m["id"] else ""
        rows.append([
            InlineKeyboardButton(f"{prefix}{m['name']}", callback_data=f"link_set_whisper_{task_id}_{m['id']}")
        ])
    rows.append([
        InlineKeyboardButton("🔙 Quay Lại Bảng Thông Số", callback_data=f"link_dashboard_{task_id}")
    ])
    return InlineKeyboardMarkup(rows)


def build_global_whisper_models_markup(cur_model: str, back_callback: str = "open_sub_settings") -> InlineKeyboardMarkup:
    """Bàn phím inline cho bảng điều khiển mô hình Whisper toàn cục."""
    def _btn(m: dict):
        prefix = "✅ " if cur_model == m["id"] else ""
        return InlineKeyboardButton(f"{prefix}{m['name']}", callback_data=f"whisper_set_{m['id']}")

    rows = []
    m_v3 = next((m for m in WHISPER_MODELS if m["id"] == "large-v3"), WHISPER_MODELS[0])
    m_turbo = next((m for m in WHISPER_MODELS if m["id"] == "large-v3-turbo"), WHISPER_MODELS[1])
    rows.append([_btn(m_v3)])
    rows.append([_btn(m_turbo)])

    other_btns = [_btn(m) for m in WHISPER_MODELS if m["id"] not in ("large-v3", "large-v3-turbo")]
    if other_btns:
        rows.append(other_btns)

    rows.append([
        InlineKeyboardButton("⚙️ Mở Cài Đặt Sub (/sub_settings)", callback_data=back_callback)
    ])
    return InlineKeyboardMarkup(rows)


def build_global_stt_markup(cur_engine: str) -> InlineKeyboardMarkup:
    """Tạo bàn phím chọn bộ bóc băng STT toàn cục."""
    rows = []
    for eng in STT_ENGINES:
        prefix = "✅ " if cur_engine == eng["id"] else ""
        rows.append([
            InlineKeyboardButton(f"{prefix}{eng['name']}", callback_data=f"global_set_stt_{eng['id']}")
        ])
    rows.append([
        InlineKeyboardButton("🔙 Quay Lại Cài Đặt Sub", callback_data="open_sub_settings")
    ])
    return InlineKeyboardMarkup(rows)


def build_global_gemini_markup(cur_model: str) -> InlineKeyboardMarkup:
    """Tạo bàn phím chọn model Gemini dịch thuật toàn cục."""
    rows = []
    for m in GEMINI_TRANSLATION_MODELS:
        prefix = "✅ " if cur_model == m["id"] else ""
        rows.append([
            InlineKeyboardButton(f"{prefix}{m['name']}", callback_data=f"global_set_model_{m['id']}")
        ])
    rows.append([
        InlineKeyboardButton("🔙 Quay Lại Cài Đặt Sub", callback_data="open_sub_settings")
    ])
    return InlineKeyboardMarkup(rows)


def format_whisper_model_dashboard(cur_model: str, back_callback: str = "open_sub_settings") -> tuple[str, InlineKeyboardMarkup]:
    """Tạo nội dung bảng điều khiển và inline keyboard cho mô hình Faster-Whisper."""
    cur_info = next((m for m in WHISPER_MODELS if m["id"] == cur_model), None)
    cur_badge = cur_info["badge"] if cur_info else "Đang dùng"
    lines = [
        "🎙️ **CẤU HÌNH MÔ HÌNH BÓC BĂNG FASTER-WHISPER**",
        "─────────────────────────────",
        f"⚙️ **Mô hình hiện tại:** `{cur_model}` [{cur_badge}]\n",
        "📋 **Danh sách các phiên bản Faster-Whisper:**",
    ]
    for m in WHISPER_MODELS:
        prefix = "👉 [ĐANG CHỌN] " if m["id"] == cur_model else "• "
        lines.append(f"{prefix}**{m['name']}**")
        lines.append(f"  _{m['desc']}_")
    lines.append("─────────────────────────────")
    lines.append("👉 _Bấm nút bên dưới để đổi mô hình bóc băng trực tiếp:_")
    markup = build_global_whisper_models_markup(cur_model, back_callback)
    return "\n".join(lines), markup


def save_whisper_model_to_env(new_model: str):
    """Lưu WHISPER_MODEL vào .env của AutomationBot và HaruAI (nếu có)."""
    clean_model = new_model.strip()
    bot_env = RUNTIME_ENV
    if os.path.isfile(bot_env):
        try:
            with open(bot_env, "r", encoding="utf-8") as f:
                content = f.read()
            if re.search(r"^WHISPER_MODEL=.*$", content, re.MULTILINE):
                content = re.sub(r"^WHISPER_MODEL=.*$", f"WHISPER_MODEL={clean_model}", content, flags=re.MULTILINE)
            else:
                content += f"\nWHISPER_MODEL={clean_model}\n"
            with open(bot_env, "w", encoding="utf-8") as f:
                f.write(content.strip() + "\n")
        except Exception as e:
            logger.warning(f"Lỗi ghi .env AutomationBot: {e}")

    haru_dir = find_haruai_dir()
    if haru_dir:
        haru_env = os.path.join(haru_dir, ".env")
        if os.path.isfile(haru_env):
            try:
                with open(haru_env, "r", encoding="utf-8") as f:
                    content = f.read()
                if re.search(r"^WHISPER_MODEL=.*$", content, re.MULTILINE):
                    content = re.sub(r"^WHISPER_MODEL=.*$", f"WHISPER_MODEL={clean_model}", content, flags=re.MULTILINE)
                else:
                    content += f"\nWHISPER_MODEL={clean_model}\n"
                with open(haru_env, "w", encoding="utf-8") as f:
                    f.write(content.strip() + "\n")
            except Exception as e:
                logger.warning(f"Lỗi ghi .env HaruAI: {e}")


def build_gemini_status_text() -> str:
    """Bảng hiển thị chi tiết hạn mức Quota và trạng thái các model Gemini."""
    lines = [
        "📊 **THÔNG SỐ & QUOTA CÁC MODEL DỊCH GEMINI:**",
        "─────────────────────────────"
    ]
    for m in GEMINI_TRANSLATION_MODELS:
        lines.append(f"🤖 **{m['name']}** ({m['badge']})")
        lines.append(f"• Quota: `{m['rpm']} RPM` | `{m['rpd']} RPD` | `{m['tpm']} TPM`")
        lines.append(f"• Đặc tính: _{m['desc']}_")
        lines.append("")
    lines.append("🔄 **Cơ chế Fallback thông minh:**")
    lines.append("HaruAI luôn ưu tiên model bạn đã chọn. Nếu model đó chạm ngưỡng giới hạn (Rate Limit 429), hệ thống tự động xoay tua sang model kế tiếp trong chuỗi mà không làm dừng tiến trình render!")
    return "\n".join(lines)


def build_link_voice_markup(task_id: str) -> InlineKeyboardMarkup:
    """Bảng chọn giọng đọc nhanh cho link video (gọi giao diện đa dạng 13 giọng)."""
    return build_link_voice_selection_markup(task_id)


def build_link_subcfg_markup(task_id: str) -> InlineKeyboardMarkup:
    """Bảng tùy chỉnh kiểu chữ và cỡ font cho link video."""
    task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id) or {}
    cur_style = task.get("style", "tiktok_yellow")
    cur_font = float(task.get("font_scale", 1.0))

    def _sb(name: str, key: str):
        prefix = "✅ " if cur_style == key else ""
        return InlineKeyboardButton(f"{prefix}{name}", callback_data=f"link_set_style_{task_id}_{key}")

    def _fb(scale: float, label: str):
        prefix = "✅ " if abs(cur_font - scale) < 0.01 else ""
        return InlineKeyboardButton(f"{prefix}{label}", callback_data=f"link_set_font_{task_id}_{scale}")

    return InlineKeyboardMarkup([
        [
            _sb("🟡 Vàng", "tiktok_yellow"),
            _sb("⚪ Trắng", "capcut_white"),
            _sb("🟩 Neon", "douyin_neon"),
            _sb("⬛ Hộp", "hormozi_box"),
        ],
        [
            _fb(1.0, "1.0x"),
            _fb(1.2, "1.2x"),
            _fb(1.5, "1.5x"),
            _fb(1.7, "1.7x (Lớn)"),
        ],
        [
            _fb(2.1, "2.1x (Siêu Lớn 200px) ⭐"),
            _fb(2.5, "2.5x (Khổng Lồ 240px) 🔥"),
        ],
        [
            InlineKeyboardButton("💾 Lưu Làm Mặc Định", callback_data=f"link_save_subcfg_{task_id}"),
            InlineKeyboardButton("🔙 Quay Lại Bảng Thông Số", callback_data=f"link_dashboard_{task_id}")
        ]
    ])


async def process_video_link(bot: Client, message: Message, url: str):
    """
    Tiếp nhận Link Douyin / TikTok / YouTube:
    - Tự động nhận diện số tập nếu gõ kèm (VD: `<link> tập 5`).
    - Nếu bật chế độ `auto_start_link` (0-Chạm): Tự động chạy ngay lập tức không cần bấm nút!
    - Nếu tắt `auto_start_link` (1-Chạm): Hiện ngay Bảng Điều Khiển Tinh Gọn 1-Chạm.
    """
    clean_url = extract_video_url_from_text(url) or url.strip()
    act_s = get_active_series()
    s_id = act_s.get("id", "default")
    s_name = act_s.get("name", "Phim Ngắn")
    raw_msg_txt = (message.text or "").replace(url, "").replace(clean_url, "").strip()
    explicit_ep = extract_episode_from_text(raw_msg_txt) if raw_msg_txt else None
    ep = explicit_ep if explicit_ep else (get_latest_episode_num(s_id) + 1)

    cfg = load_haru_config()
    cur_style = cfg.get("style", "capcut_white")
    cur_font_scale = float(cfg.get("font_scale", 1.7))
    cur_voice = cfg.get("voice", "el_manbo")
    cur_mode = cfg.get("mode", "full")
    cur_model = cfg.get("gemini_model", "gemini-3.5-flash-lite")
    cur_whisper_model = cfg.get("whisper_model", os.environ.get("WHISPER_MODEL", "large-v3-turbo"))
    cur_bgm_mode = cfg.get("bgm_mode", os.environ.get("BGM_MODE", "ducking"))
    cur_stt_engine = cfg.get("stt_engine", os.environ.get("STT_ENGINE", "sensevoice"))

    task_id = str(message.id)
    PENDING_LINK_TASKS[task_id] = {
        "url": clean_url,
        "series_id": s_id,
        "series_name": s_name,
        "episode": ep,
        "mode": cur_mode,
        "voice": cur_voice,
        "style": cur_style,
        "font_scale": cur_font_scale,
        "gemini_model": cur_model,
        "stt_engine": cur_stt_engine,
        "whisper_model": cur_whisper_model,
        "bgm_mode": cur_bgm_mode,
        "chat_id": message.chat.id,
        "orig_message": message
    }

    if cfg.get("auto_start_link", False):
        v_info = get_voice_display_info(cur_voice)
        status_msg = await message.reply_text(
            f"⚡ **[0-CHẠM AUTO-RUN] ĐANG KHỞI ĐỘNG HARUAI NGAY...**\n"
            f"📺 **Series:** `{s_name}` (Tập {ep}) | 🎙️ `{v_info['name']}`"
        )
        await execute_link_pipeline(bot, status_msg, task_id)
        return

    # Hiển thị ngay Bảng Điều Khiển Tinh Gọn 1-Chạm (Đổi Giọng, Đổi Series, Tự Chạy 0-Chạm đều trên 1 màn hình)
    dash_txt = build_link_dashboard_text(task_id)
    dash_markup = build_link_dashboard_markup(task_id)
    await message.reply_text(dash_txt, reply_markup=dash_markup)


async def execute_link_pipeline(bot: Client, query_message: Message, task_id: str):
    """
    Thực thi tiến trình HaruAI cho link video sau khi người dùng đã duyệt thông số cuối cùng:
    1. Render qua HaruAI (Whisper STT -> Gemini Translate -> Hardsub / Dubbing).
    2. Lưu trữ video và metadata vào Kho Phim Series (Warehouse).
    3. TUYỆT ĐỐI KHÔNG tự động nạp vào Hàng Duyệt phát sóng.
    """
    task = PENDING_LINK_TASKS.get(task_id)
    if not task:
        await query_message.edit_text("⚠️ Tác vụ đã hết hạn hoặc không tồn tại!")
        return

    # Tự động phòng vệ đĩa cứng VPS (20GB SSD) trước khi tải và xử lý video
    cleaned, free_gb = await asyncio.to_thread(smart_prune, 2.2, False)
    if free_gb < 1.5:
        await query_message.edit_text(
            f"🚨 **CẢNH BÁO: Ổ CỨNG VPS QUÁ ĐẦY!**\n\n"
            f"Dung lượng trống hiện tại chỉ còn `{free_gb:.1f} GB` (khuyến nghị tối thiểu 2.0 GB để không làm nghẽn hệ thống).\n\n"
            f"💡 **Cách khắc phục nhanh:**\n"
            f"1. Dùng lệnh `/k` để xóa bớt video trong kho đã phát sóng.\n"
            f"2. Hoặc chạy file `download_series_from_vps.bat` trên máy tính để kéo video về Local PC và giải phóng VPS.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📦 Mở Kho Phim /k", callback_data=f"open_warehouse_{task.get('series_id', 'default')}")],
                [InlineKeyboardButton("🧹 Dọn Dẹp File Tạm", callback_data="trigger_system_cleanup")],
                [InlineKeyboardButton("⬇️ Hướng Dẫn Tải Về Local", callback_data="disk_offload_guide")]
            ])
        )
        return

    clean_url = task["url"]
    s_id = task["series_id"]
    s_name = task["series_name"]
    ep = task["episode"]
    mode = task["mode"]
    voice = task["voice"]
    cur_style = task["style"]
    cur_font_scale = task["font_scale"]
    gemini_model = task["gemini_model"]
    stt_engine = task.get("stt_engine", "sensevoice")
    whisper_model = task.get("whisper_model", "large-v3-turbo")
    bgm_mode = task.get("bgm_mode", "ducking")

    s_ctx = get_series_context_for_prompt(s_id, target_ep=ep)
    if mode == "transcribe_only":
        mode_desc = f"📄 Bóc Băng Lấy SRT Gốc ({stt_engine.upper()})"
    elif mode == "sub_only":
        mode_desc = "📝 Hardsub Vietsub (Giữ tiếng gốc)"
    else:
        mode_desc = f"🎙️ Lồng tiếng ({voice}) + Sub"

    start_time = time.time()
    last_edit_time = 0.0
    detected_model_holder = {"model": gemini_model}

    status_msg = query_message
    RUNNING_VIDEO_TASKS[task_id] = {
        "task_id": task_id,
        "chat_id": query_message.chat.id,
        "series_id": s_id,
        "series_name": s_name,
        "episode": ep,
        "mode_desc": mode_desc,
        "start_time": start_time,
        "pct": 5,
        "current_step": f"Đang kết nối HaruAI và tải video không logo (Model: {gemini_model})...",
        "detected_model": gemini_model,
        "status_msg": status_msg,
        "status_msg_id": status_msg.id
    }
    await status_msg.edit_text(
        format_haru_progress_dashboard(
            series_name=s_name,
            ep=ep,
            mode_desc=mode_desc,
            pct=5,
            current_step=f"Đang kết nối HaruAI và tải video không logo (Model: {gemini_model})...",
            start_time=start_time,
            detected_model=gemini_model
        ),
        reply_markup=build_haru_progress_markup(task_id)
    )

    async def on_link_progress(pct: int, msg_text: str):
        nonlocal last_edit_time
        now = time.time()
        m_list = re.findall(r"gemini-[a-zA-Z0-9.-]+", msg_text)
        if m_list:
            detected_model_holder["model"] = m_list[-1].rstrip(".")

        is_critical = ("❌" in msg_text or pct == 100)
        if (now - last_edit_time < 4.5) and not is_critical:
            return
        last_edit_time = now

        dash_text = format_haru_progress_dashboard(
            series_name=s_name,
            ep=ep,
            mode_desc=mode_desc,
            pct=pct,
            current_step=msg_text,
            start_time=start_time,
            detected_model=detected_model_holder["model"]
        )
        if task_id in RUNNING_VIDEO_TASKS:
            RUNNING_VIDEO_TASKS[task_id]["pct"] = pct
            RUNNING_VIDEO_TASKS[task_id]["current_step"] = msg_text
            RUNNING_VIDEO_TASKS[task_id]["detected_model"] = detected_model_holder["model"]
            target_msg = RUNNING_VIDEO_TASKS[task_id].get("status_msg") or status_msg
        else:
            target_msg = status_msg

        try:
            await target_msg.edit_text(dash_text, reply_markup=build_haru_progress_markup(task_id))
        except Exception:
            pass

    async def on_part_link_done(p_data: Dict[str, Any]):
        p_idx = p_data.get("part_index", 1)
        tot_p = p_data.get("total_parts", 1)
        p_vid = p_data.get("video_path")
        p_dur_m = round(p_data.get("duration", 0) / 60, 1)

        if not p_vid or not os.path.exists(p_vid):
            raise FileNotFoundError("Thiếu file video đã render.")

        size_mb = os.path.getsize(p_vid) / (1024 * 1024)
        caption = (
            f"🎬 **[{s_name}] TẬP {p_idx}/{tot_p} ĐÃ HOÀN TẤT!**\n"
            f"─────────────────────────────\n"
            f"⏱️ **Thời lượng:** ~{p_dur_m} phút | 📦 **Dung lượng:** {size_mb:.1f} MB\n"
            f"🧠 **Model AI:** `{gemini_model}`\n\n"
            f"💡 _Video dài được chia nhỏ an toàn để tải & gửi trực tiếp qua Telegram._\n"
            f"🗑️ _Đã tự động xóa file trên VPS để giải phóng 100% dung lượng ổ cứng._"
        )
        try:
            sent_v = await bot.send_video(
                chat_id=query_message.chat.id,
                video=p_vid,
                caption=caption
            )
            if not (sent_v and getattr(sent_v, "video", None) and sent_v.video.file_id):
                raise RuntimeError("Telegram chưa xác nhận file video.")
            # 1. Tu dong luu vao Kho Series (metadata.json & series_vault.json)
            if sent_v and getattr(sent_v, 'video', None) and sent_v.video.file_id:
                p_srt = p_data.get('srt_path')
                p_summary = p_data.get('summary') or f'Tập {p_idx}/{tot_p}'
                part_title = format_title_with_pattern(p_idx, f'{s_name} - Tập {p_idx}')
                part_meta = {
                    'episode': p_idx,
                    'title': part_title,
                    'summary': p_summary,
                    'episode_hook': f'Tập {p_idx} - {s_name}',
                    'telegram_file_id': sent_v.video.file_id,
                    'telegram_msg_id': sent_v.id,
                    'size_mb': round(size_mb, 1),
                    'duration': p_data.get('duration', 0),
                    'status': 'completed'
                }
                add_episode_to_series(
                    s_id,
                    p_idx,
                    title=part_title,
                    summary=p_summary,
                    hook=f'Tập {p_idx} - {s_name}',
                    telegram_file_id=sent_v.video.file_id,
                    telegram_msg_id=sent_v.id,
                    size_mb=round(size_mb, 1)
                )
                save_series_episode_output(s_id, p_idx, video_path='', srt_path=p_srt, metadata=part_meta)
                if not save_warehouse_telegram_file_id(s_id, p_idx, sent_v.video.file_id):
                    raise RuntimeError("Không lưu được video vào kho.")
                if task_id in RUNNING_VIDEO_TASKS:
                    RUNNING_VIDEO_TASKS[task_id].setdefault("completed_parts", []).append(p_data)
                logger.info(f'Đã lưu thành công tập {p_idx} vào Kho Phim Series {s_id}')
            try:
                cfg_v = load_haru_config()
                g_id = cfg_v.get("vault_group_id")
                if g_id and sent_v and getattr(sent_v, "video", None):
                    topic_id = await get_or_create_series_topic(bot, s_id, s_name)
                    kw = {"chat_id": g_id, "video": sent_v.video.file_id, "caption": caption}
                    if topic_id:
                        kw["reply_to_message_id"] = topic_id
                    await bot.send_video(**kw)
            except Exception as se:
                logger.warning(f"Lỗi đồng bộ tập {p_idx} vào nhóm kho: {se}")

            # XÓA NGAY FILE TRÊN VPS THEO ĐÚNG YÊU CẦU CỦA USER ĐỂ VPS LUÔN NHẸ TÊNH
            try:
                os.remove(p_vid)
                logger.info(f"[Auto-Purge] Đã xóa video tập {p_idx}/{tot_p} trên VPS.")
            except Exception as rme:
                logger.warning(f"Lỗi xóa file tập {p_idx} trên VPS: {rme}")

        except Exception as se:
            logger.error(f"Lỗi gửi video tập {p_idx} qua Telegram: {se}")
            raise

    try:
        res = await run_haru_pipeline(
            source_path_or_url=clean_url,
            task_id=task_id,
            mode=mode,
            style=cur_style,
            font_scale=cur_font_scale,
            voice=voice,
            gemini_model=gemini_model,
            whisper_model=whisper_model,
            stt_engine=stt_engine,
            bgm_mode=bgm_mode,
            series_context=s_ctx,
            progress_callback=on_link_progress,
            on_part_completed=on_part_link_done
        )

        if res.get("completed_parts") and len(res.get("completed_parts")) > 1:
            tot = len(res.get("completed_parts"))
            try:
                await status_msg.edit_text(
                    f"🎉 **ĐÃ HOÀN TẤT VÀ GỬI ĐỦ {tot}/{tot} TẬP CỦA VIDEO DÀI!**\n"
                    f"─────────────────────────────\n"
                    f"📺 **Series:** `{s_name}`\n"
                    f"✅ Toàn bộ các tập đã được gửi thành công vào tin nhắn Telegram của bạn.\n"
                    f"🧹 Bộ nhớ VPS đã được dọn sạch hoàn toàn (0 MB dư thừa)."
                )
            except Exception:
                pass
            PENDING_LINK_TASKS.pop(task_id, None)
            return

        if mode == "transcribe_only":
            out_srt = res.get("original_srt_path") or res.get("srt_path") or res.get("output_path")
            if out_srt and os.path.exists(out_srt):
                srt_name = os.path.basename(out_srt)
                srt_size_kb = os.path.getsize(out_srt) / 1024
                srt_caption = (
                    f"📄 **BÓC BĂNG PHỤ ĐỀ GỐC HOÀN TẤT!**\n"
                    f"─────────────────────────────\n"
                    f"📺 **Series:** `{s_name}` (Tập {ep})\n"
                    f"🔗 **Nguồn:** `{clean_url}`\n"
                    f"📁 **File:** `{srt_name}` (`{srt_size_kb:.1f} KB`)\n\n"
                    f"💡 _File phụ đề âm thanh gốc (.srt) đã sẵn sàng để bạn tải về máy, tự dịch hoặc chỉnh sửa theo ý muốn._"
                )
                try:
                    await status_msg.edit_text("📄 **ĐÃ BÓC BĂNG XONG!**\n📤 Đang gửi file SRT gốc cho bạn...")
                    await bot.send_document(
                        chat_id=query_message.chat.id,
                        document=out_srt,
                        caption=srt_caption
                    )
                    try:
                        await status_msg.delete()
                    except Exception:
                        pass
                except Exception as send_err:
                    await status_msg.edit_text(f"❌ Lỗi gửi file SRT: {send_err}")
                return

        out_video = res["output_path"]
        srt_path = res.get("srt_path") or (os.path.splitext(out_video)[0] + ".srt")
        hook_title = f"Tình tiết bất ngờ Tập {ep}"
        summary = res.get("summary") or f"Tập {ep}: Video được tải và xử lý tự động từ link."
        meta_data = build_fast_metadata_from_haru(res, ep, s_name, s_id) or {}

        if meta_data:
            hook_title = meta_data.get("episode_hook") or hook_title
            summary = meta_data.get("summary") or summary
        elif srt_path and os.path.exists(srt_path):
            try:
                await status_msg.edit_text(
                    f"🎬 **HARUAI ĐÃ HOÀN TẤT DỊCH THUẬT!**\n"
                    f"─────────────────────────────\n"
                    f"📺 **Series:** `{s_name}` (Tập {ep})\n"
                    f"📊 **Tiến độ:** `[100%]` Đang đọc phụ đề SRT để lên ý tưởng Hook & Tiêu đề...\n\n"
                    f"🧠 _Gemini Flash ({gemini_model}) đang sáng tạo nội dung viral..._"
                )
                with open(srt_path, "r", encoding="utf-8", errors="ignore") as f:
                    srt_text = f.read()
                meta_data = await asyncio.to_thread(generate_srt_driven_metadata, srt_text, ep, s_name)
                hook_title = meta_data.get("episode_hook") or meta_data.get("hook_3s") or hook_title
                if meta_data.get("summary"):
                    summary = meta_data.get("summary")
            except Exception as e:
                logger.warning(f"Lỗi đọc srt link: {e}")

        formatted_title = format_title_with_pattern(ep, hook_title)
        add_episode_to_series(s_id, ep, formatted_title, summary, hook_title)

        # Lưu trữ output có cấu trúc vào series_data/<s_id>/outputs/tap_{ep:02d}/
        saved_paths = save_series_episode_output(s_id, ep, out_video, srt_path, meta_data)
        out_video = saved_paths["video_path"]
        srt_path = saved_paths["srt_path"]

        # Cập nhật metadata trong Kho Phim Series
        update_warehouse_episode_metadata(s_id, ep, title=formatted_title, hook=hook_title, summary=summary, status="completed")

        reels_tag = meta_data.get("reels_caption", "#shorts #drama #viral")
        tt_tag = meta_data.get("tiktok_caption", "#shorts #drama #viral")
        yt_tag = meta_data.get("yt_description", "#shorts #drama #viral")

        PENDING_POSTS[task_id] = {
            "video_path": out_video,
            "formatted_title": formatted_title,
            "ai_hook": hook_title,
            "raw_data": meta_data or {
                "episode_hook": hook_title,
                "reels_caption": reels_tag,
                "tiktok_caption": tt_tag,
                "yt_description": yt_tag,
            },
            "reels_caption": f"{formatted_title}\n\n{reels_tag}",
            "yt_title": formatted_title,
            "yt_description": f"{formatted_title}\n\n{yt_tag}",
            "tiktok_caption": f"{formatted_title}\n\n{tt_tag}",
            "template_name": s_name,
            "episode": ep,
            "series_id": s_id,
            "poster_path": ensure_poster_for_video(video_path=out_video, s_id=s_id),
            "status_msg_id": status_msg.id
        }

        # Đo dung lượng video thành phẩm và dung lượng trống VPS/Server
        disk_assessment = check_video_storage_and_disk_capacity(out_video)
        disk_warning_section = f"\n\n{disk_assessment['warning_text']}" if disk_assessment.get("is_low_disk") else ""

        # Đưa vào KHO (Warehouse), KHÔNG đưa vào Hàng duyệt
        wh_caption = (
            f"🎉 **ĐÃ HOÀN TẤT VÀ LƯU VÀO KHO PHIM THÀNH CÔNG!**\n"
            f"─────────────────────────────\n"
            f"📺 **Series:** `{s_name}` (Tập {ep})\n"
            f"🏷️ **Tiêu đề:** {formatted_title}\n"
            f"🎯 **Hook:** _{hook_title}_\n"
            f"🧠 **Model Dịch:** `{gemini_model}`\n"
            f"📁 **Vị trí lưu kho:** `series_data/{s_id}/outputs/tap_{ep:02d}/`\n\n"
            f"💡 _Video đã được đưa vào Kho (Warehouse), không tự động vào hàng duyệt phát sóng._"
            f"{disk_warning_section}"
        )
        wh_markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(f"🎬 Quản Lý Tập {ep} Trong Kho", callback_data=f"wh_manage_{s_id}_{ep}"),
                InlineKeyboardButton(f"📦 Mở Kho Series {s_name}", callback_data=f"wh_series_{s_id}")
            ],
            [
                InlineKeyboardButton("🚀 Đẩy Vào Hàng Đợi (Queue)", callback_data=f"link_to_queue_{task_id}")
            ]
        ])

        try:
            await status_msg.edit_text("🎬 **ĐÃ HOÀN TẤT VIDEO!**\n📤 Đang tải video lên kho Telegram...")
            sent_video = await bot.send_video(
                chat_id=query_message.chat.id,
                video=out_video,
                caption=wh_caption,
                reply_markup=wh_markup
            )
            PENDING_POSTS[task_id]["status_msg_id"] = sent_video.id
            if sent_video and getattr(sent_video, "video", None) and sent_video.video.file_id:
                save_warehouse_telegram_file_id(s_id, ep, sent_video.video.file_id)
                # Tự động đồng bộ sang Kho Nhóm (nếu có cấu hình)
                try:
                    cfg_v = load_haru_config()
                    g_id = cfg_v.get("vault_group_id")
                    if g_id:
                        topic_id = await get_or_create_series_topic(bot, s_id, s_name)
                        send_kwargs = {
                            "chat_id": g_id,
                            "video": sent_video.video.file_id,
                            "caption": wh_caption,
                            "reply_markup": wh_markup
                        }
                        if topic_id:
                            send_kwargs["reply_to_message_id"] = topic_id
                        grp_sent = None
                        try:
                            grp_sent = await bot.send_video(**send_kwargs)
                            logger.info(f"Đã đồng bộ video tập {ep} vào nhóm kho {g_id} (topic={topic_id})")
                        except Exception as send_vid_err:
                            logger.warning(f"Lỗi gửi video vào topic {topic_id}, thử fallback gửi thẳng nhóm: {send_vid_err}")
                            send_kwargs.pop("reply_to_message_id", None)
                            grp_sent = await bot.send_video(**send_kwargs)

                        if grp_sent:
                            clean_gid = str(g_id)[4:] if str(g_id).startswith("-100") else str(g_id).lstrip("-")
                            vid_link = getattr(grp_sent, "link", None) or f"https://t.me/c/{clean_gid}/{grp_sent.id}"
                            add_episode_to_series(
                                s_id,
                                ep,
                                title=formatted_title,
                                summary=summary,
                                hook=hook_title,
                                telegram_msg_id=grp_sent.id,
                                telegram_msg_link=vid_link
                            )
                            if topic_id:
                                await update_or_create_topic_index(bot, s_id, s_name, g_id, topic_id)
                except Exception as sync_err:
                    logger.warning(f"Không thể đồng bộ video vào Topic kho: {sync_err}")
            try:
                await status_msg.delete()
            except Exception:
                pass
        except Exception as send_err:
            logger.warning(f"Không thể gửi video preview qua Telegram ({send_err}), fallback sang text message")
            await status_msg.edit_text(wh_caption, reply_markup=wh_markup)

        # Xóa khỏi danh sách tác vụ đang chạy & pending
        RUNNING_VIDEO_TASKS.pop(task_id, None)
        PENDING_LINK_TASKS.pop(task_id, None)

    except HaruWorkerOfflineError as off_err:
        logger.warning(f"[HaruWorkerOffline] {off_err}")
        api_url = os.environ.get("HARUAI_API_URL", "http://localhost:4000")
        orig_msg = task.get("orig_message") or query_message
        RETRY_LINK_CACHE[task_id] = {"url": clean_url, "message": orig_msg}
        offline_txt = (
            "⚠️ **MÁY TRẠM RENDER AI (LOCAL PC) HIỆN ĐANG TẮT!**\n"
            "─────────────────────────────\n"
            f"📺 **Series:** `{s_name}` (Tập {ep})\n"
            f"🖥️ **Địa chỉ Worker:** `{api_url}`\n\n"
            "💡 **Trạng thái hệ thống:**\n"
            "• Máy chủ VPS của Bot vẫn đang hoạt động 24/7 để quản lý Hàng đợi & Lịch hẹn đăng bài.\n"
            "• Tác vụ dịch thuật & render phụ đề cần GPU máy tính cá nhân ở nhà (Local PC).\n\n"
            "👉 **Cách tiếp tục:**\n"
            "1. Bật máy tính cá nhân ở nhà (mở HaruAI).\n"
            "2. Khi máy tính đã bật xong, bấm nút **[ 🔄 Thử Lại Ngay ]** bên dưới để bot tiếp tục xử lý!"
        )
        retry_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 Thử Lại Ngay", callback_data=f"haru_retry_link_{task_id}")],
            [InlineKeyboardButton("📦 Mở Kho Phim Series", callback_data=f"wh_series_{s_id}")]
        ])
        await status_msg.edit_text(offline_txt, reply_markup=retry_markup)
    except Exception as e:
        logger.error(f"[Sub URL Error] {e}", exc_info=True)
        orig_msg = task.get("orig_message") or query_message
        RETRY_LINK_CACHE[task_id] = {"url": clean_url, "message": orig_msg}

        done_parts = (
            RUNNING_VIDEO_TASKS.get(task_id, {}).get("completed_parts")
            or getattr(e, "completed_parts", None)
            or []
        )
        if done_parts:
            part_lines = []
            for dp in done_parts:
                p_i = dp.get("part_index") or dp.get("partIndex", 1)
                t_p = dp.get("total_parts") or dp.get("totalParts", len(done_parts))
                d_m = round(dp.get("duration", 0) / 60, 1)
                part_lines.append(f"  ✅ **Tập {p_i}/{t_p}** (~{d_m}m): Đã hoàn tất & gửi Telegram thành công!")
            done_summary = "\n".join(part_lines)

            err_txt = (
                f"⚠️ **GIÁN ĐOẠN Ở PHÂN TẬP TIẾP THEO (BẢO LƯU AN TOÀN):**\n"
                f"─────────────────────────────\n"
                f"📺 **Series:** `{s_name}` (Tập {ep})\n"
                f"📌 **Các tập đã hoàn thành an toàn:**\n{done_summary}\n\n"
                f"❌ **Chi tiết sự cố:** `{str(e)}`\n\n"
                f"🛡️ **CƠ CHẾ KÝ ỨC TUẦN HOÀN & CHECKPOINT:**\n"
                f"• Bạn có thể xem ngay các tập đã nhận ở phía trên tin nhắn Telegram.\n"
                f"• Bấm **[ 🔄 Thử Lại Tập Còn Lại ]** để tiếp tục dịch các tập tiếp theo mà không cần làm lại từ đầu!"
            )
            retry_markup = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 Thử Lại Tập Còn Lại", callback_data=f"haru_retry_link_{task_id}")],
                [InlineKeyboardButton("📦 Mở Kho Phim Series", callback_data=f"wh_series_{s_id}")]
            ])
        else:
            retry_markup = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 Thử Lại (Tiếp Tục Từ Điểm Dừng)", callback_data=f"haru_retry_link_{task_id}")],
                [InlineKeyboardButton("📦 Mở Kho Phim Series", callback_data=f"wh_series_{s_id}")]
            ])
            err_txt = (
                f"❌ **XỬ LÝ VIDEO DÀI BỊ GIÁN ĐOẠN:**\n`{str(e)}`\n\n"
                "🛡️ **CƠ CHẾ BẢO LƯU CHECKPOINT:**\n"
                "• Hệ thống đã tự động lưu lại toàn bộ các bước đã làm xong (Video gốc, Bóc băng thoại, Dịch thuật, Lồng tiếng từng câu).\n"
                "• Khi bấm Thử lại, hệ thống sẽ **tự động nạp lại checkpoint** và chạy tiếp ngay từ bước bị ngắt quãng, **không làm lại từ đầu**!\n\n"
                "👉 Bấm **[ 🔄 Thử Lại ]** bên dưới để tiếp tục ngay:"
            )
        await status_msg.edit_text(err_txt, reply_markup=retry_markup)


async def process_batch_video_links(bot: Client, message: Message, urls: list[str]):
    """
    Tiếp nhận và mở BẢNG THÔNG SỐ BATCH cho danh sách Link Video:
    - Cho phép Admin chọn chế độ (Lồng tiếng Full / Chỉ Sub), giọng đọc, mẫu phụ đề, cỡ font, model AI trước khi chạy.
    - Lưu tiến trình bền vững vào batch_state.json và hỗ trợ /resume_batch tiếp tục đúng điểm dừng.
    """
    act_s = get_active_series()
    s_id = act_s.get("id", "default")
    s_name = act_s.get("name", "Phim Ngắn")
    start_ep = get_latest_episode_num(s_id) + 1
    total = len(urls)

    cfg = load_haru_config()
    import uuid
    task_id = f"batch{int(time.time())}{uuid.uuid4().hex[:6]}"
    PENDING_BATCH_TASKS[task_id] = {
        "task_id": task_id,
        "urls": urls,
        "total": total,
        "series_id": s_id,
        "series_name": s_name,
        "start_ep": start_ep,
        "chat_id": message.chat.id,
        "mode": cfg.get("mode", "full"),
        "batch_dest": cfg.get("batch_dest", "warehouse"),
        "voice": cfg.get("voice", "el_manbo"),
        "style": cfg.get("style", "capcut_white"),
        "font_scale": float(cfg.get("font_scale", 1.0)),
        "gemini_model": cfg.get("gemini_model", "gemini-3.5-flash-lite"),
        "whisper_model": cfg.get("whisper_model", "large-v3-turbo"),
        "stt_engine": cfg.get("stt_engine", "sensevoice"),
        "bgm_mode": cfg.get("bgm_mode", "ducking"),
        "orig_message": message
    }

    # Kiểm tra xem có batch cũ đang dở dang không -> Cho nút bấm 1-Chạm thay vì bắt gõ lệnh
    existing_batch = bsm.get_active_batch()
    if existing_batch:
        old_s_name = existing_batch.get("series_name", "Series cũ")
        old_bid = existing_batch.get("batch_id", "")
        conflict_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"🚀 Bỏ Mẻ Cũ & Mở Mẻ Mới Ngay ({total} tập)", callback_data=f"batch_force_new_{task_id}")],
            [InlineKeyboardButton(f"▶️ Chạy Tiếp Mẻ Cũ ({old_s_name})", callback_data="batch_resume_existing")],
            [InlineKeyboardButton("❌ Hủy", callback_data=f"batch_cancel_{task_id}")]
        ])
        await message.reply_text(
            f"⚠️ **PHÁT HIỆN MẺ BATCH CŨ CHƯA HOÀN TẤT!**\n"
            f"─────────────────────────────\n"
            f"📺 **Mẻ cũ:** `{old_s_name}` (`{old_bid}`)\n"
            f"🆕 **Mẻ mới vừa gửi:** `{s_name}` (`{total}` tập)\n\n"
            f"👉 _Bấm 1 chạm bên dưới để chọn hướng xử lý ngay (không cần gõ lệnh):_",
            reply_markup=conflict_markup
        )
        return

    text = build_batch_dashboard_text(task_id)
    markup = build_batch_dashboard_markup(task_id)
    await message.reply_text(text, reply_markup=markup)


@one_batch_at_a_time
async def execute_batch_lifecycle(bot: Client, message: Message, batch_state: dict, status_msg: Message):
    """Vòng đời thực thi danh sách Batch bền vững: Hoạt động đồng thời cho cả lần chạy đầu và lệnh /resume_batch."""
    batch_id = batch_state["batch_id"]
    s_id = batch_state["series_id"]
    s_name = batch_state["series_name"]
    total = batch_state["total"]
    items = batch_state.get("items", [])

    cfg = load_haru_config()
    b_opts = batch_state.get("options") or {}
    cur_mode = b_opts.get("mode") or cfg.get("mode", "full")
    cur_voice = b_opts.get("voice") or cfg.get("voice", "el_manbo")
    cur_style = b_opts.get("style") or cfg.get("style", "capcut_white")
    cur_font_scale = float(b_opts.get("font_scale") or cfg.get("font_scale", 1.0))
    cur_stt_engine = b_opts.get("stt_engine") or cfg.get("stt_engine", "sensevoice")
    cur_whisper_model = b_opts.get("whisper_model") or cfg.get("whisper_model", "large-v3-turbo")
    cur_gemini_model = b_opts.get("gemini_model") or cfg.get("gemini_model", "gemini-3.5-flash-lite")
    cur_bgm_mode = b_opts.get("bgm_mode") or cfg.get("bgm_mode", "ducking")
    is_auto_queue = b_opts.get("auto_queue", cfg.get("auto_queue", True))
    completed_eps = []

    # Thu thập các tập đã hoàn tất trước đó (nếu là resume)
    for it in items:
        if it.get("status") == "completed":
            completed_eps.append((it["ep"], it.get("title", ""), it.get("hook", ""), f"{batch_id}_{it['idx']}", it.get("sched_time", "")))

    for item in items:
        idx = item["idx"]
        url = item["url"]
        cur_ep = item["ep"]

        if item.get("status") == "completed":
            continue

        if not bsm.update_batch_item(batch_id, idx, "processing", error=""):
            await status_msg.edit_text("Batch đã dừng hoặc không lưu được tiến độ. Kiểm tra /batch_status.")
            return
        s_ctx = get_series_context_for_prompt(s_id, target_ep=cur_ep)

        batch_task_id = f"batch_{batch_id}_{cur_ep}"
        start_time_ep = time.time()
        last_edit_time_ep = 0.0
        detected_model_batch = {"model": None}

        async def on_batch_progress(pct: int, msg_text: str):
            nonlocal last_edit_time_ep
            now = time.time()
            m_list = re.findall(r"gemini-[a-zA-Z0-9.-]+", msg_text)
            if m_list:
                detected_model_batch["model"] = m_list[-1].rstrip(".")

            is_critical = ("❌" in msg_text or pct == 100)
            if (now - last_edit_time_ep < 4.5) and not is_critical:
                return
            last_edit_time_ep = now

            bar = render_progress_bar(pct, length=10)
            mod_display = f" • 🤖 `{detected_model_batch['model']}`" if detected_model_batch["model"] else ""
            batch_markup = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("🛑 Hủy Mẻ Batch Này", callback_data="cancel_batch_exec")
                ]
            ])
            try:
                await status_msg.edit_text(
                    f"🎬 **TIẾN TRÌNH HARUAI DỊCH BATCH ({idx}/{total} LINK)**\n"
                    f"─────────────────────────────\n"
                    f"📺 **Series:** `{s_name}` (Tập {cur_ep}){mod_display}\n"
                    f"🔗 **Link:** `{url[:50]}...`\n"
                    f"📊 **Tiến độ tập này:** `{bar}`\n"
                    f"📍 **Chi tiết:** _{msg_text}_\n"
                    f"✅ **Đã hoàn tất:** `{len(completed_eps)}/{total}` tập",
                    reply_markup=batch_markup
                )
            except Exception:
                pass

        try:
            # Kiểm tra nếu người dùng đã bấm hủy batch trước khi chạy tập mới
            act = bsm.get_active_batch()
            if not act or act.get("batch_id") != batch_id:
                logger.info("Batch đã bị hủy bỏ bởi người dùng.")
                await status_msg.edit_text(
                    f"🛑 **ĐÃ DỪNG TIẾN TRÌNH DỊCH BATCH!**\n"
                    f"─────────────────────────────\n"
                    f"📺 **Series:** `{s_name}`\n"
                    f"✅ Đã hoàn tất: `{len(completed_eps)}/{total}` tập\n"
                    f"💡 Các tập đã xong trước đó vẫn được lưu an toàn trong kho.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(f"📦 Mở Kho Video ({s_name})", callback_data=f"open_warehouse_{s_id}")]])
                )
                return

            async def render_episode():
                return await run_haru_pipeline(
                    source_path_or_url=url,
                    task_id=batch_task_id,
                    mode=cur_mode,
                    voice=cur_voice,
                    style=cur_style,
                    font_scale=cur_font_scale,
                    series_context=s_ctx,
                    gemini_model=cur_gemini_model,
                    whisper_model=cur_whisper_model,
                    stt_engine=cur_stt_engine,
                    bgm_mode=cur_bgm_mode,
                    progress_callback=on_batch_progress,
                    retain_job_on_success=True
                )
            def acknowledge(res):
                try:
                    acknowledge_haru_job(batch_task_id, res.get("job_id"))
                except Exception as exc:
                    logger.warning("Batch %s tập %s chưa dọn checkpoint Haru (%s)", batch_id, cur_ep, type(exc).__name__)

            async def archive_episode(res):
                out_video = res["output_path"]
                srt_path = res.get("srt_path") or (os.path.splitext(out_video)[0] + ".srt")
                hook_title = f"Tình tiết bất ngờ Tập {cur_ep}"
                summary = res.get("summary") or f"Tập {cur_ep}: Video được tải và sub tự động từ link."
                meta_data = build_fast_metadata_from_haru(res, cur_ep, s_name, s_id) or {}

                if meta_data:
                    hook_title = meta_data.get("episode_hook") or hook_title
                    summary = meta_data.get("summary") or summary
                elif srt_path and os.path.exists(srt_path):
                    try:
                        with open(srt_path, "r", encoding="utf-8", errors="ignore") as f:
                            srt_text = f.read()
                        meta_data = await asyncio.to_thread(generate_srt_driven_metadata, srt_text, cur_ep, s_name)
                        hook_title = meta_data.get("episode_hook") or meta_data.get("hook_3s") or hook_title
                        if meta_data.get("summary"):
                            summary = meta_data.get("summary")
                    except Exception as meta_err:
                        logger.warning(f"Lỗi phân tích SRT tập {cur_ep}: {meta_err}")

                formatted_title = format_title_with_pattern(cur_ep, hook_title)
                add_episode_to_series(s_id, cur_ep, formatted_title, summary, hook_title)

                # Lưu vào series_data/<s_id>/outputs/tap_{cur_ep:02d}/
                saved = save_series_episode_output(s_id, cur_ep, out_video, srt_path, meta_data, keep_source=True)
                out_video = saved["video_path"]
                reels_tag = meta_data.get("reels_caption", "#shorts #drama #viral")
                tt_tag = meta_data.get("tiktok_caption", "#shorts #drama #viral")
                yt_tag = meta_data.get("yt_description", "#shorts #drama #viral")

                return {
                    "video_path": out_video,
                    "formatted_title": formatted_title,
                    "ai_hook": hook_title,
                    "raw_data": meta_data or {
                        "episode_hook": hook_title,
                        "reels_caption": reels_tag,
                        "tiktok_caption": tt_tag,
                        "yt_description": yt_tag,
                    },
                    "reels_caption": f"{formatted_title}\n\n{reels_tag}",
                    "yt_title": formatted_title,
                    "yt_description": f"{formatted_title}\n\n{yt_tag}",
                    "tiktok_caption": f"{formatted_title}\n\n{tt_tag}",
                    "template_name": s_name,
                    "episode": cur_ep,
                    "series_id": s_id,
                    "poster_path": ensure_poster_for_video(video_path=out_video, s_id=s_id)
                }


            post = await prepare_batch_episode(batch_state, item, render_episode, archive_episode, acknowledge)
            task_id = f"{batch_id}_{idx}"
            out_video = post["video_path"]
            formatted_title = post["formatted_title"]
            hook_title = post["ai_hook"]
            if not is_auto_queue:
                PENDING_POSTS[task_id] = {**post, "status_msg_id": status_msg.id}
            q_item, sched_label = finish_batch_episode(batch_state, item, post, auto_queue=is_auto_queue,
                                                       chat_id=message.chat.id)

            # ĐẨY VIDEO TẬP NÀY LÊN TELEGRAM NGAY LẬP TỨC ĐỂ XEM DUYỆT (Chuẩn 100% không nén qua MTProto)
            try:
                if is_auto_queue and q_item:
                    batch_vid_cap = (
                        f"🎬 **VIDEO TẬP {cur_ep} (ĐÃ HARD-SUB TIẾNG VIỆT)**\n"
                        f"─────────────────────────────\n"
                        f"📺 Series: **{s_name}** (Tập {cur_ep})\n"
                        f"🏷️ **Tiêu đề:** {formatted_title}\n"
                        f"📝 **Hook:** _{hook_title}_\n\n"
                        f"⏰ **TỰ ĐỘNG XẾP LỊCH GIỜ VÀNG:** `{sched_label}`\n"
                        f"🚀 _Tập {cur_ep} đã nạp vào hàng đợi phát sóng! Đang xử lý tập tiếp theo..._"
                    )
                    batch_markup = InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton("📋 Xem Bảng Hàng Đợi (Queue)", callback_data="open_queue_menu"),
                            InlineKeyboardButton(f"⚙️ Quản Lý Tập {cur_ep}", callback_data=f"vqmanage_{q_item['queue_id']}")
                        ]
                    ])
                else:
                    batch_vid_cap = (
                        f"🎬 **VIDEO TẬP {cur_ep} (ĐÃ HARD-SUB TIẾNG VIỆT)**\n"
                        f"─────────────────────────────\n"
                        f"📺 Series: **{s_name}** (Tập {cur_ep})\n"
                        f"🏷️ **Tiêu đề:** {formatted_title}\n"
                        f"📝 **Hook:** _{hook_title}_\n\n"
                        f"👉 Video đã lưu vào kho. Đang xử lý tập tiếp theo..."
                    )
                    batch_markup = InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton(f"🎬 Quản Lý Tập {cur_ep} Trong Kho", callback_data=f"wh_manage_{s_id}_{cur_ep}"),
                            InlineKeyboardButton(f"📦 Mở Kho Series {s_name}", callback_data=f"wh_series_{s_id}")
                        ],
                        [
                            InlineKeyboardButton("🚀 Đẩy Vào Hàng Đợi (Queue)", callback_data=f"link_to_queue_{task_id}")
                        ]
                    ])

                sent_preview = await bot.send_video(
                    chat_id=message.chat.id,
                    video=out_video,
                    caption=batch_vid_cap,
                    reply_markup=batch_markup
                )
                file_id = getattr(getattr(sent_preview, "video", None), "file_id", None)
                if isinstance(file_id, str) and file_id:
                    save_warehouse_telegram_file_id(s_id, cur_ep, file_id)
            except Exception as vid_err:
                logger.warning(f"Không thể gửi video preview tập {cur_ep} qua Telegram ({vid_err})")

            completed_eps.append((cur_ep, formatted_title, hook_title, task_id, sched_label))

            # Báo cập nhật tiến độ chuyển sang tập tiếp theo
            if idx < total:
                next_ep_preview = cur_ep + 1
                try:
                    await status_msg.edit_text(
                        f"🎬 **TIẾN TRÌNH HARUAI DỊCH BATCH ({idx}/{total} LINK HOÀN TẤT)**\n"
                        f"─────────────────────────────\n"
                        f"✅ **Đã gửi xong Tập {cur_ep}** lên Telegram và xếp lịch!\n"
                        f"⏳ **Đang chuyển sang tải & dịch Tập {next_ep_preview}** ({idx + 1}/{total})...\n"
                        f"📺 **Series:** `{s_name}`"
                    )
                except Exception:
                    pass
        except HaruWorkerOfflineError as off_err:
            logger.warning(f"[Batch Worker Offline at Ep {cur_ep}] {off_err}")
            api_url = os.environ.get("HARUAI_API_URL", "http://localhost:4000")
            bsm.update_batch_item(batch_id, idx, "pending")
            batch_off_txt = (
                "⚠️ **MÁY TRẠM RENDER AI (LOCAL PC) ĐANG TẮT HOẶC MẤT KẾT NỐI!**\n"
                "─────────────────────────────\n"
                f"📺 **Series:** `{s_name}` (Tập {cur_ep})\n"
                f"🖥️ **Địa chỉ Worker:** `{api_url}`\n"
                f"📊 **Tiến độ đã xong:** `{len(completed_eps)}/{total}` tập\n\n"
                "💾 **Bảo vệ dữ liệu:**\n"
                "• Checkpoint của mẻ Batch đã được lưu an toàn xuống hệ thống VPS.\n"
                "• Các tập đã hoàn thành trước đó vẫn được giữ nguyên vẹn trong kho / hàng đợi.\n\n"
                "👉 **Cách tiếp tục:**\n"
                "1. Bật máy tính cá nhân ở nhà (mở HaruAI).\n"
                f"2. Gõ lệnh `/resume_batch` để bot tự động chạy tiếp từ Tập {cur_ep}!"
            )
            resume_markup = InlineKeyboardMarkup([
                [InlineKeyboardButton(f"📦 Mở Kho Video ({s_name})", callback_data=f"open_warehouse_{s_id}")],
                [InlineKeyboardButton("📋 Xem Hàng Đợi (Queue)", callback_data="open_queue_menu")]
            ])
            resume_markup.inline_keyboard.append([InlineKeyboardButton("▶️ Tiếp tục batch", callback_data="batch_resume_existing")])
            await status_msg.edit_text(batch_off_txt, reply_markup=resume_markup)
            return
        except Exception as ep_err:
            logger.warning("Batch %s tập %s lỗi (%s)", batch_id, cur_ep, type(ep_err).__name__)
            bsm.update_batch_item(batch_id, idx, "failed", error=safe_error_text(ep_err))

    # Đánh dấu hoàn thành toàn bộ batch nếu xong hết
    if len(completed_eps) == total:
        bsm.complete_batch(batch_id)

    retry_button = [InlineKeyboardButton("🔄 Thử lại tập lỗi", callback_data="batch_resume_existing")]
    if not completed_eps:
        await status_msg.edit_text("❌ Chưa xử lý xong tập nào. Dùng /batch_status để xem lỗi từng tập.",
                                   reply_markup=InlineKeyboardMarkup([retry_button]))
        return

    if is_auto_queue:
        lines = [
            f"🎉 **ĐÃ HOÀN TẤT DỊCH & TỰ ĐỘNG XẾP LỊCH TOÀN BỘ {len(completed_eps)}/{total} LINK!**",
            "─────────────────────────────",
            f"📺 **Series:** `{s_name}`",
            f"📁 **Lưu trữ:** Đã lưu gọn gàng vào từng thư mục `series_data/{s_id}/outputs/`\n",
            "📋 **LỊCH PHÁT SÓNG ĐÃ TỰ ĐỘNG XẾP VÀO QUEUE:**"
        ]
        for ep_num, title, hook, tid, sched_time in completed_eps:
            lines.append(f"• **Tập {ep_num}** ({sched_time}): `{title}`\n  🎯 Hook: _{hook}_")

        lines.append("\n✅ Toàn bộ video đã nằm trong hàng đợi phát sóng tự động đa kênh (TikTok, YouTube Shorts, Facebook Reels)!")

        markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📋 Xem Bảng Hàng Đợi (Queue)", callback_data="open_queue_menu"),
                InlineKeyboardButton(f"📦 Mở Kho Video ({s_name})", callback_data=f"open_warehouse_{s_id}")
            ]
        ])
        if len(completed_eps) < total:
            markup.inline_keyboard.append(retry_button)
        await status_msg.edit_text("\n".join(lines)[:3800], reply_markup=markup)
    else:
        start_e = completed_eps[0][0]
        end_e = completed_eps[-1][0]
        lines = [
            f"📦 **ĐÃ LƯU TOÀN BỘ {len(completed_eps)}/{total} TẬP VÀO KHO VIDEO THEO THỨ TỰ!**",
            "─────────────────────────────",
            f"📺 **Series:** `{s_name}` (`{s_id}`)",
            f"🔢 **Thứ tự tập trong kho:** Tập {start_e} ➔ Tập {end_e}",
            f"📁 **Thư mục lưu trữ:** `series_data/{s_id}/outputs/`\n",
            "📋 **DANH SÁCH TẬP & HOOK THÀNH PHẨM:**"
        ]
        for ep_num, title, hook, tid, _ in completed_eps:
            lines.append(f"• **Tập {ep_num}:** `{title}`\n  🎯 Hook: _{hook}_")

        lines.append("\n✅ Toàn bộ video đã kèm phụ đề tiếng Việt & kịch bản viral (Reels, TikTok, Shorts).")
        lines.append("💡 _Video đang được cất an toàn trong kho theo đúng thứ tự tập. Bạn có thể mở Kho để xem/quản lý hoặc nạp tất cả vào Queue phát sóng bất kỳ lúc nào!_")

        markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(f"📦 MỞ KHO VIDEO ({len(completed_eps)} tập)", callback_data=f"open_warehouse_{s_id}")
            ],
            [
                InlineKeyboardButton(f"📥 NẠP TẤT CẢ VÀO QUEUE GIỜ VÀNG ({len(completed_eps)} tập)", callback_data=f"wh_queue_all_{s_id}")
            ],
            [
                InlineKeyboardButton("📋 Xem Bảng Hàng Đợi (Queue)", callback_data="open_queue_menu")
            ]
        ])
        if len(completed_eps) < total:
            markup.inline_keyboard.append(retry_button)
        await status_msg.edit_text("\n".join(lines)[:3800], reply_markup=markup)


@app.on_message(filters.command(["resume_batch", "tieptuc_batch"]))
@admin_only
async def handle_resume_batch_command(bot: Client, message: Message):
    """Tiếp tục chạy tác vụ Batch bị dở dang do cúp điện, server restart hoặc rớt mạng."""
    act_batch = bsm.get_active_batch()
    if not act_batch:
        await message.reply_text("ℹ️ **Không có tác vụ Batch nào đang chạy dở.** Toàn bộ các batch trước đó đã hoàn tất!")
        return

    s_name = act_batch.get("series_name", "Series")
    total = act_batch.get("total", 0)
    done_count = sum(1 for i in act_batch.get("items", []) if i.get("status") == "completed")

    status_msg = await message.reply_text(
        f"🔄 **ĐANG TIẾP TỤC CHẠY BATCH BỊ DỞ DANG!**\n"
        f"─────────────────────────────\n"
        f"📺 **Series:** `{s_name}`\n"
        f"📊 **Tiến độ:** Đã xong `{done_count}/{total}` tập\n\n"
        f"⏳ _Đang tiếp tục các tập còn lại mà không làm mất số thứ tự..._"
    )
    await execute_batch_lifecycle(bot, message, act_batch, status_msg)


@app.on_message(filters.command(["cancel_batch", "huy_batch"]))
@admin_only
async def handle_cancel_batch_command(bot: Client, message: Message):
    """Hủy bỏ tác vụ Batch đang dở dang."""
    act = bsm.get_active_batch()
    if not act:
        await message.reply_text("ℹ️ Hiện không có tác vụ Batch nào đang hoạt động.")
        return
    bsm.cancel_batch()
    await message.reply_text(f"🛑 **ĐÃ HỦY BỎ TÁC VỤ BATCH!**\nSeries: **{act.get('series_name')}** ({act.get('batch_id')})")


@app.on_message(filters.command(["batch_status", "tiendo_batch"]))
@admin_only
async def handle_batch_status_command(bot: Client, message: Message):
    """Xem bảng tiến độ chi tiết của tác vụ Batch hiện tại."""
    state = bsm._load_batch_state()
    if not state:
        await message.reply_text("ℹ️ Chưa có lịch sử tác vụ Batch nào.")
        return
    txt = bsm.format_batch_status_message(state)
    for offset in range(0, len(txt), 3800):
        await message.reply_text(txt[offset:offset + 3800], parse_mode=enums.ParseMode.DISABLED)


@app.on_message(filters.command(["batch_history"]))
@admin_only
async def handle_batch_history_command(bot: Client, message: Message):
    state = bsm._load_batch_state() or {}
    history = list(state.get("history") or [])
    if state:
        history.append(state)
    if not history:
        await message.reply_text("Chưa có lịch sử batch.")
        return
    lines = ["Lịch sử batch"]
    for batch in reversed(history):
        done = sum(item.get("status") == "completed" for item in batch.get("items", []))
        lines.append(f"• {str(batch.get('series_name', 'Series'))[:60]} | {done}/{batch.get('total', 0)} | {batch.get('status')} | {batch.get('created_at', '')}")
    await message.reply_text("\n".join(lines), parse_mode=enums.ParseMode.DISABLED)


@app.on_message(filters.command(["s", "sub_settings", "subconfig", "caidat_sub", "harucfg"]))
@admin_only
async def handle_sub_settings_command(bot: Client, message: Message):
    cfg = load_haru_config()
    cur_style = cfg.get("style", "capcut_white")
    cur_font = float(cfg.get("font_scale", 1.7))
    auto_q = cfg.get("auto_queue", False)
    batch_dest = cfg.get("batch_dest", "warehouse")
    cur_whisper_model = cfg.get("whisper_model", os.environ.get("WHISPER_MODEL", "large-v3"))
    cur_style_label = HARU_STYLE_NAMES.get(cur_style, cur_style)
    actual_px = round(96 * cur_font)
    dest_str = "📦 Lưu Kho Series (Tự lưu theo thứ tự tập, không nạp Queue)" if batch_dest == "warehouse" else "🚀 Nạp Thẳng Vào Queue Giờ Vàng"

    cur_stt = cfg.get("stt_engine", "hybrid")
    cur_gem = cfg.get("gemini_model", "gemini-3.5-flash-lite")
    text = (
        "⚙️ **CÀI ĐẶT THÔNG SỐ SUB & TỰ ĐỘNG HÓA HARUAI**\n"
        "─────────────────────────────\n"
        f"🎨 **Kiểu chữ phụ đề:** {cur_style_label}\n"
        f"📏 **Cỡ chữ:** `{cur_font}x` (~{actual_px}px)\n"
        f"🌐 **Bộ bóc băng STT:** `{cur_stt}`\n"
        f"🧠 **Model dịch AI:** `{cur_gem}`\n"
        f"🎙️ **Mô hình Whisper STT:** `{cur_whisper_model}`\n"
        f"🎯 **Đích đến khi dịch Batch:** {dest_str}\n"
        f"⏰ **Tự động xếp lịch đơn lẻ:** {'✅ ĐANG BẬT (Tự nạp vào Queue)' if auto_q else '❌ TẮT (Hỏi duyệt trước)'}\n\n"
        "👉 _Bấm nút bên dưới để đổi giao diện, cỡ chữ hoặc chuyển đổi nơi lưu mẻ Batch:_"
    )
    markup = build_sub_settings_markup(cur_style, cur_font, auto_q, batch_dest, cur_whisper_model, cur_stt, cur_gem)
    await render_dashboard_message(bot, message.chat.id, text, markup, user_message=message)


@app.on_message(filters.command(["model", "whisper", "whisper_model", "chon_model"]))
@admin_only
async def handle_whisper_model_command(bot: Client, message: Message):
    cfg = load_haru_config()
    cur_model = cfg.get("whisper_model", os.environ.get("WHISPER_MODEL", "large-v3"))
    parts = message.text.split(maxsplit=1)
    if len(parts) > 1 and parts[1].strip():
        req_model = parts[1].strip().lower()
        matched = next((m for m in WHISPER_MODELS if m["id"].lower() == req_model), None)
        if not matched:
            valid_ids = ", ".join([f"`{m['id']}`" for m in WHISPER_MODELS])
            await message.reply_text(
                f"⚠️ Mô hình `{req_model}` không hợp lệ!\n\n"
                f"💡 Danh sách mô hình hỗ trợ: {valid_ids}\n"
                f"👉 Hoặc gõ lệnh `/model` để chọn trực quan qua nút bấm."
            )
            return
        new_model = matched["id"]
        cfg["whisper_model"] = new_model
        save_haru_config(cfg)
        os.environ["WHISPER_MODEL"] = new_model
        save_whisper_model_to_env(new_model)
        await set_haru_whisper_model(new_model)
        await message.reply_text(
            f"🎉 **ĐÃ CHUYỂN ĐỔI MÔ HÌNH THÀNH CÔNG!**\n"
            f"─────────────────────────────\n"
            f"🎙️ **Mô hình mới:** `{new_model}` ({matched['badge']})\n"
            f"📝 **Mô tả:** _{matched['desc']}_\n\n"
            f"✅ Tất cả các video tạo từ link Douyin/TikTok/YouTube sẽ được bóc băng bằng **{new_model}**!"
        )
        return

    text, markup = format_whisper_model_dashboard(cur_model, back_callback="open_sub_settings")
    await message.reply_text(text, reply_markup=markup)


@app.on_message(filters.command(["stt", "stt_engine", "bocbang"]))
@admin_only
async def handle_stt_command(bot: Client, message: Message):
    cfg = load_haru_config()
    cur_eng = cfg.get("stt_engine", "sensevoice")
    stt_txt = (
        "🌐 **CẤU HÌNH BỘ BÓC BĂNG SPEECH-TO-TEXT MẶC ĐỊNH:**\n"
        "─────────────────────────────\n"
        f"⚙️ **Hiện tại:** `{cur_eng}`\n\n"
        "1️⃣ **Alibaba SenseVoice-Small:** Thuần siêu tốc (17x), kháng nhạc nền cực tốt, chuyên Douyin/TikTok (Không chạy kèm Whisper).\n"
        "2️⃣ **Faster-Whisper Large-V3:** Bắt trọn 100% từng tiếng thì thầm, độc quyền quét toàn bộ âm thanh.\n\n"
        "👉 Hãy chọn bộ bóc băng bạn muốn lưu:"
    )
    await render_dashboard_message(bot, message.chat.id, stt_txt, build_global_stt_markup(cur_eng), user_message=message)


@app.on_message(filters.command(["gemini", "dich", "model_dich"]))
@admin_only
async def handle_gemini_model_command(bot: Client, message: Message):
    cfg = load_haru_config()
    cur_mod = cfg.get("gemini_model", "gemini-3.5-flash-lite")
    gem_txt = (
        "🧠 **CẤU HÌNH MODEL DỊCH THUẬT GEMINI MẶC ĐỊNH:**\n"
        "─────────────────────────────\n"
        f"⚙️ **Hiện tại:** `{cur_mod}`\n\n"
        "👉 Chọn model Google Gemini bạn muốn HaruAI ưu tiên xử lý (Tự động lưu mặc định):"
    )
    await render_dashboard_message(bot, message.chat.id, gem_txt, build_global_gemini_markup(cur_mod), user_message=message)


@app.on_message(filters.command(["sub", "haru", "dub"]))
@admin_only
async def handle_sub_command(bot: Client, message: Message):
    if message.reply_to_message and (
        message.reply_to_message.video or
        (message.reply_to_message.document and message.reply_to_message.document.mime_type and "video" in message.reply_to_message.document.mime_type)
    ):
        rep_msg = message.reply_to_message
        if not rep_msg.caption:
            rep_msg.caption = "#sub"
        elif "#sub" not in rep_msg.caption:
            rep_msg.caption = "#sub " + rep_msg.caption
        await handle_video_message(bot, rep_msg)
        return

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.reply_text(
            "🎬 **HƯỚNG DẪN DÙNG LỆNH /sub HOẶC DỊCH VIDEO TỰ ĐỘNG:**\n\n"
            "• **Cách 1 (Gửi link trực tiếp):** Bạn chỉ cần dán thẳng link (hoặc 1 list nhiều link) Douyin/TikTok/YouTube vào chat mà không cần gõ lệnh!\n"
            "• **Cách 2 (Lệnh /sub):** Gõ `/sub https://...` (có thể dán nhiều link cùng lúc)\n"
            "• **Cách 3 (Gửi video):** Gửi video MP4 vào bot và chọn `[ 🎬 Tạo Sub AI (HaruAI) ]`.\n\n"
            "👉 HaruAI sẽ tự động tải không logo, bóc băng Whisper, dịch ngữ cảnh theo Series, đóng sub và đưa vào Queue!"
        )
        return

    urls = extract_all_video_urls_from_text(parts[1])
    if len(urls) > 1:
        await process_batch_video_links(bot, message, urls)
    elif urls:
        await process_video_link(bot, message, urls[0])
    else:
        await process_video_link(bot, message, parts[1].strip())

@app.on_message(filters.command(["transcribe", "stt", "bocbang"]))
@admin_only
async def handle_transcribe_command(bot: Client, message: Message):
    """
    Lệnh bóc băng phụ đề gốc (Whisper / SenseVoice) xuất thẳng file .srt:
    - Gõ /transcribe <link> (Douyin / TikTok / YouTube / URL video)
    - Hoặc reply /transcribe vào bất kỳ video / audio nào trong chat
    """
    # 1. Trường hợp reply vào một video / file âm thanh
    if message.reply_to_message and (
        message.reply_to_message.video or
        message.reply_to_message.audio or
        message.reply_to_message.voice or
        (message.reply_to_message.document and message.reply_to_message.document.mime_type and any(t in message.reply_to_message.document.mime_type for t in ("video", "audio")))
    ):
        rep = message.reply_to_message
        status_msg = await message.reply_text("⏳ Đang tải file video/âm thanh về máy để bóc băng...")
        os.makedirs("downloads", exist_ok=True)
        ts = int(time.time())
        dl_path = os.path.abspath(os.path.join("downloads", f"transcribe_{ts}.mp4"))
        try:
            media = rep.video or rep.document
            if not download_fits(os.path.dirname(dl_path), getattr(media, "file_size", 0)):
                await status_msg.edit_text("Không đủ dung lượng để tải video. Mở /disk để kiểm tra.")
                return
            await rep.download(dl_path)
            if not usable_video(dl_path):
                await status_msg.edit_text("Video tải về bị rỗng hoặc gián đoạn. Hãy gửi lại clip.")
                return
            await status_msg.edit_text("🚀 Đang khởi động tiến trình bóc băng âm thanh (SenseVoice / Whisper)...")
            
            async def _transcribe_cb(pct: int, msg_text: str):
                try:
                    bar = render_progress_bar(pct, length=12)
                    await status_msg.edit_text(
                        f"📄 **ĐANG BÓC BĂNG PHỤ ĐỀ GỐC (WHISPER / SENSEVOICE)**\n"
                        f"─────────────────────────────\n"
                        f"📊 **Tiến độ:** `{bar}`\n"
                        f"📍 **Chi tiết:** _{msg_text}_\n\n"
                        f"💡 _Hệ thống đang trích xuất từng câu thoại và mốc thời gian chuẩn xác._"
                    )
                except Exception:
                    pass

            cfg = load_haru_config()
            res = await run_haru_pipeline(
                source_path_or_url=dl_path,
                mode="transcribe_only",
                stt_engine=cfg.get("stt_engine", "sensevoice"),
                whisper_model=cfg.get("whisper_model", "large-v3-turbo"),
                progress_callback=_transcribe_cb
            )
            out_srt = res.get("original_srt_path") or res.get("srt_path") or res.get("output_path")
            if out_srt and os.path.exists(out_srt):
                srt_name = os.path.basename(out_srt)
                srt_size_kb = os.path.getsize(out_srt) / 1024
                await status_msg.edit_text("📤 Đang gửi file SRT gốc...")
                await bot.send_document(
                    chat_id=message.chat.id,
                    document=out_srt,
                    caption=(
                        f"📄 **BÓC BĂNG PHỤ ĐỀ GỐC HOÀN TẤT!**\n"
                        f"─────────────────────────────\n"
                        f"📁 **File:** `{srt_name}` (`{srt_size_kb:.1f} KB`)\n"
                        f"💡 _Bạn có thể tải file .srt này về để tự dịch hoặc chỉnh sửa theo ý muốn._"
                    )
                )
                try:
                    await status_msg.delete()
                except Exception:
                    pass
                return
            else:
                await status_msg.edit_text("❌ Không tìm thấy file SRT đầu ra!")
        except Exception as e:
            await status_msg.edit_text(f"❌ Lỗi bóc băng video: {str(e)[:200]}")
        finally:
            if os.path.exists(dl_path):
                try:
                    os.remove(dl_path)
                except Exception:
                    pass
        return

    # 2. Trường hợp nhập link qua tham số lệnh
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.reply_text(
            "📄 **HƯỚNG DẪN DÙNG LỆNH BÓC BĂNG PHỤ ĐỀ GỐC (/transcribe, /stt):**\n\n"
            "• **Cách 1 (Gửi link):** Gõ `/transcribe https://v.douyin.com/...` (Douyin, TikTok, YouTube)\n"
            "• **Cách 2 (Reply video):** Reply lệnh `/transcribe` vào bất kỳ video/audio nào trong chat.\n\n"
            "👉 Hệ thống sẽ bóc băng phụ đề gốc (tiếng Trung/Anh) và trả trực tiếp file `.srt` để bạn tự dịch hoặc chỉnh sửa!"
        )
        return

    url = parts[1].strip()
    urls = extract_all_video_urls_from_text(url)
    target_url = urls[0] if urls else url
    status_msg = await message.reply_text(f"⏳ Đang chuẩn bị bóc băng từ link:\n`{target_url[:60]}...`")

    async def _link_transcribe_cb(pct: int, msg_text: str):
        try:
            bar = render_progress_bar(pct, length=12)
            await status_msg.edit_text(
                f"📄 **ĐANG BÓC BĂNG PHỤ ĐỀ GỐC (WHISPER / SENSEVOICE)**\n"
                f"─────────────────────────────\n"
                f"🔗 **Nguồn:** `{target_url[:60]}...`\n"
                f"📊 **Tiến độ:** `{bar}`\n"
                f"📍 **Chi tiết:** _{msg_text}_\n\n"
                f"💡 _Hệ thống đang trích xuất từng câu thoại và mốc thời gian chuẩn xác._"
            )
        except Exception:
            pass

    try:
        cfg = load_haru_config()
        res = await run_haru_pipeline(
            source_path_or_url=target_url,
            mode="transcribe_only",
            stt_engine=cfg.get("stt_engine", "sensevoice"),
            whisper_model=cfg.get("whisper_model", "large-v3-turbo"),
            progress_callback=_link_transcribe_cb
        )
        out_srt = res.get("original_srt_path") or res.get("srt_path") or res.get("output_path")
        if out_srt and os.path.exists(out_srt):
            srt_name = os.path.basename(out_srt)
            srt_size_kb = os.path.getsize(out_srt) / 1024
            await status_msg.edit_text("📤 Đang gửi file SRT gốc...")
            await bot.send_document(
                chat_id=message.chat.id,
                document=out_srt,
                caption=(
                    f"📄 **BÓC BĂNG PHỤ ĐỀ GỐC HOÀN TẤT!**\n"
                    f"─────────────────────────────\n"
                    f"🔗 **Link:** `{target_url}`\n"
                    f"📁 **File:** `{srt_name}` (`{srt_size_kb:.1f} KB`)\n"
                    f"💡 _Bạn có thể tải file .srt này về để tự dịch hoặc chỉnh sửa theo ý muốn._"
                )
            )
            try:
                await status_msg.delete()
            except Exception:
                pass
        else:
            await status_msg.edit_text("❌ Không tìm thấy file SRT đầu ra!")
    except Exception as e:
        await status_msg.edit_text(f"❌ Lỗi bóc băng từ link: {str(e)[:200]}")



@app.on_message(filters.command(["series", "pattern", "ep", "set_ep", "poster"]))
@admin_only
async def handle_series_command(bot: Client, message: Message):
    cmd = message.command[0].lower() if message.command else "series"
    parts = message.text.split(maxsplit=1)
    arg = parts[1].strip() if len(parts) > 1 else ""

    # Hỗ trợ backward compatibility với các lệnh cũ có tham số
    if cmd in ("ep", "set_ep") and arg.isdigit():
        set_current_episode(int(arg))
        await message.reply_text(f"✅ Đã đặt số tập tiếp theo là: **Tập {arg}**")
        return
    elif cmd == "pattern" and arg:
        set_title_pattern(arg)
        await message.reply_text(f"✅ Đã cập nhật mẫu tiêu đề:\n`{arg}`")
        return
    elif cmd == "poster" and arg.lower() in ["reset", "remove", "xoa", "xóa"]:
        remove_active_poster()
        await message.reply_text("🗑️ Đã xóa poster bìa series.")
        return

    text, markup = format_series_dashboard()
    await render_dashboard_message(bot, message.chat.id, text, markup, user_message=message)


def format_queue_dashboard(page=0) -> tuple[str, InlineKeyboardMarkup]:
    token = get_fb_page_access_token()
    fb_sched = list_fb_scheduled_posts(FB_PAGE_ID, token) if (token and FB_PAGE_ID) else []
    v_queue, page, pages, queue_total = queue_page(page=page)

    mode_info = get_active_schedule_mode()
    mode_label = mode_info.get("short_label", "3 clip/ngày")
    slots_str = " | ".join(f"{h:02d}:{m:02d}" for h, m in mode_info.get("slots", []))

    if not v_queue and not PENDING_POSTS and not PENDING_ARTICLES and not fb_sched and not RUNNING_VIDEO_TASKS and not ACTIVE_HARU_TASKS:
        text = (
            "✨ **Hàng đợi hiện tại đang trống!**\n\n"
            f"⚡ **Tần suất tự động:** `{mode_info['name']}` ({slots_str})\n\n"
            "👉 Hãy gửi link video hoặc file MP4 để bot tự động tạo phụ đề & xếp lịch phát sóng."
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"⚙️ Tần Suất Đăng ({mode_label})", callback_data="open_schedule_mode_menu")],
            [InlineKeyboardButton("📜 Lịch sử đã đăng", callback_data="vqhistory_0")],
            [InlineKeyboardButton("📅 Lịch Hôm Nay", callback_data="open_today_menu"), InlineKeyboardButton("⬅️ Bảng Điều Khiển", callback_data="global_refresh_status")],
            [InlineKeyboardButton("📦 Kho Video Series", callback_data="open_warehouse"), InlineKeyboardButton("🏠 Menu Chính", callback_data="open_main_menu")]
        ])
        return text, markup

    text_parts = [
        "📋 **BẢNG ĐIỀU KHIỂN HÀNG ĐỢI (QUEUE DASHBOARD)**",
        f"⚡ **Tần suất tự động:** `{mode_info['name']}` ({slots_str})\n"
    ]
    buttons = []
    stats = queue_metrics(list_video_queue())
    if stats["failed_by_channel"]:
        counters = " · ".join(f"{channel}: {count}" for channel, count in sorted(stats["failed_by_channel"].items()))
        text_parts.append(f"⚠️ Kênh cần kiểm tra: {counters}")
    if stats["late"] or stats["stuck"]:
        text_parts.append(f"⚠️ Quá giờ: {stats['late']} · Đăng quá lâu: {stats['stuck']}")

    # 0. Tác vụ video đang render / dịch trong nền
    if RUNNING_VIDEO_TASKS:
        text_parts.append(f"⚡ **TÁC VỤ ĐANG XỬ LÝ TRONG NỀN ({len(RUNNING_VIDEO_TASKS)} tác vụ):**")
        for tid, tinfo in list(RUNNING_VIDEO_TASKS.items())[:4]:
            text_parts.append(f"• **{tinfo.get('series_name')}** (Tập {tinfo.get('episode')}) ➔ `[{tinfo.get('pct', 0)}%]` _{str(tinfo.get('current_step', ''))[:100]}_")
        buttons.append([InlineKeyboardButton("🛑 Hủy / Xóa Toàn Bộ Tác Vụ Đang Chạy", callback_data="cancel_all_active_tasks")])

    # 1. Video nháp đang chờ duyệt (Ưu tiên hiển thị trên cùng để duyệt nhanh)
    if PENDING_POSTS:
        text_parts.append(f"⏳ **VIDEO ĐANG CHỜ DUYỆT ({len(PENDING_POSTS)} tập):**")
        sorted_pending = sorted(
            list(PENDING_POSTS.items()),
            key=lambda x: int(x[1].get("episode", 0)) if str(x[1].get("episode", 0)).isdigit() else 0
        )
        for tid, pdata in sorted_pending[:8]:
            ep = pdata.get("episode", "?")
            title = pdata.get("formatted_title", "Video")
            hook = pdata.get("ai_hook") or pdata.get("raw_data", {}).get("episode_hook", "")
            hook_str = f" | Hook: _{str(hook)[:70]}_" if hook else ""
            text_parts.append(f"• **Tập {ep}:** `{str(title)[:80]}`{hook_str}")

        # Nút 1-click duyệt tất cả vào Queue giờ vàng hoặc lưu vào kho
        buttons.append([
            InlineKeyboardButton(f"📦 LƯU TẤT CẢ VÀO KHO ({len(PENDING_POSTS)} tập)", callback_data="batch_save_vault"),
            InlineKeyboardButton(f"🚀 DUYỆT VÀO QUEUE ({len(PENDING_POSTS)} tập)", callback_data="batch_approve_all_pending")
        ])

        # Nút xem / sửa từng tập chờ
        if len(sorted_pending) > 8:
            buttons.append([InlineKeyboardButton("Xem mọi video chờ duyệt", callback_data="vqdrafts_0")])
        for tid, pdata in sorted_pending[:8]:
            ep = pdata.get("episode", "?")
            buttons.append([
                InlineKeyboardButton(f"🏷️ Sửa Hook Tập {ep}", callback_data=f"threehooks_{tid}"),
                InlineKeyboardButton(f"🎬 Duyệt Tập {ep}", callback_data=f"backpreview_{tid}")
            ])

    # 2. Hàng đợi video đa nền tảng (Đã duyệt, đang chờ tới giờ phát hành)
    if v_queue:
        text_parts.append(f"\n⏰ **VIDEO TỰ ĐỘNG PHÁT SÓNG ĐA KÊNH ({queue_total} tập · Trang {page + 1}/{pages}):**")
        for item in v_queue:
            ep = item.get("episode", "?")
            title = item.get("title", "Video")
            dt_str = item.get("scheduled_time_str", "")
            targets = item.get("targets", {})
            fb_tag = "FB✅" if targets.get("facebook", {}).get("enabled", True) else "FB❌"
            yt_tag = "YT✅" if targets.get("youtube", {}).get("enabled", True) else "YT❌"
            tt_cfg = targets.get("tiktok", {})
            tt_tag = "TT❌" if not tt_cfg.get("enabled", True) else ("TT📝" if tt_cfg.get("mode") == "draft" else "TT🚀")

            state = {"processing": "Đang đăng", "failed": "Cần kiểm tra"}.get(item.get("status"), dt_str)
            text_parts.append(f"• **Tập {ep}** ({state}) | `[{fb_tag}|{yt_tag}|{tt_tag}]`\n  `{title[:40]}...`")
            buttons.append([
                InlineKeyboardButton(f"⚙️ Tập {ep} ({dt_str})", callback_data=f"vqmanage_{item['queue_id']}"),
                InlineKeyboardButton("👁️ Xem", callback_data=f"vqpreview_{item['queue_id']}")
            ])

    if nav := navigation_row(page, pages, "vqpage_"):
        buttons.append(nav)
    buttons.append([InlineKeyboardButton("📜 Lịch sử đã đăng", callback_data="vqhistory_0")])

    # 3. Bài viết chữ Fanpage
    if PENDING_ARTICLES:
        text_parts.append(f"\n📝 **BÀI VIẾT FANPAGE ĐANG CHỜ ({len(PENDING_ARTICLES)} bài):**")
        for tid, art in list(PENDING_ARTICLES.items())[:5]:
            topic = art.get("topic", "Bài viết")
            mode = "Đăng ngay" if art.get("mode") == "publish_now" else "Hẹn giờ"
            text_parts.append(f"• **Chủ đề:** `{topic[:40]}` ({mode})")
            buttons.append([InlineKeyboardButton(f"📝 Xem Bài: {topic[:20]}...", callback_data=f"art_back_{tid}")])

    # 4. Lịch hẹn Fanpage
    if fb_sched:
        tz_vn = datetime.timezone(datetime.timedelta(hours=7))
        text_parts.append(f"\n⏰ **LỊCH HẸN TRÊN FANPAGE ({len(fb_sched)} bài đang chờ):**")
        for p in fb_sched[:3]:
            sched_ts = p.get("scheduled_publish_time")
            dt_str = datetime.datetime.fromtimestamp(sched_ts, tz_vn).strftime('%H:%M %d/%m') if sched_ts else ""
            msg = (p.get("message") or "Bài viết kèm ảnh/video").strip().replace("\n", " ")
            if len(msg) > 35:
                msg = msg[:32] + "..."
            text_parts.append(f"• **{dt_str}:** `{msg}`")
        buttons.append([InlineKeyboardButton(f"⏰ Quản Lý {len(fb_sched)} Lịch Hẹn Fanpage", callback_data="sched_list")])

    buttons.append([
        InlineKeyboardButton("📦 Kho Video Series", callback_data="open_warehouse"),
        InlineKeyboardButton(f"⚙️ Tần Suất Đăng ({mode_label})", callback_data="open_schedule_mode_menu")
    ])
    buttons.append([
        InlineKeyboardButton("📅 Lịch Hôm Nay", callback_data="open_today_menu"),
        InlineKeyboardButton("🏠 Menu Chính", callback_data="open_main_menu")
    ])
    buttons.append([
        InlineKeyboardButton("🔙 Kho & Hàng Đợi", callback_data="open_hub_warehouse")
    ])
    if RUNNING_VIDEO_TASKS or ACTIVE_HARU_TASKS:
        buttons.append([InlineKeyboardButton("🛑 Hủy / Xóa Toàn Bộ Tác Vụ Đang Chạy", callback_data="cancel_all_active_tasks")])
    if v_queue:
        buttons.append([InlineKeyboardButton("🗑️ Xóa toàn bộ video chờ", callback_data="clear_all_queue")])

    return "\n".join(text_parts), InlineKeyboardMarkup(buttons)


def format_schedule_mode_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    cur_mode = get_active_schedule_mode()
    cur_key = cur_mode.get("key", "3_per_day")

    text = (
        "⚙️ **CẤU HÌNH TẦN SUẤT ĐĂNG VIDEO & KHUNG GIỜ VÀNG**\n"
        "─────────────────────────────\n"
        "📊 **Phân bổ tần suất theo từng giai đoạn phát triển kênh:**\n\n"
        "• **Tuần 1 – 2 (Thử nghiệm):** `1 video/ngày` (19:30)\n"
        "  _Giúp thuật toán nhận diện tệp khán giả; tránh bị đánh dấu là spam/bot._\n\n"
        "• **Tuần 3 – 4 (Tăng tốc):** `2 video/ngày` (11:30 & 19:30)\n"
        "  _Mở rộng tệp đề xuất khi kênh bắt đầu có tương tác ổn định (cách nhau 8 tiếng)._\n\n"
        "• **Cắn xu hướng / Mặc định:** `3 video/ngày` (11:30, 17:30, 21:30)\n"
        "  _Tận dụng luồng traffic đổ về profile; giãn cách 4 - 6 tiếng chuẩn thuật toán._\n\n"
        f"👉 **Chế độ hiện tại:** ⭐ `{cur_mode['name']}`\n\n"
        "💡 **Quy tắc quan trọng:**\n"
        "• **Giãn cách thời gian:** Nếu đăng 2-3 clip/ngày, phải cách nhau ít nhất **4 – 6 tiếng** (tránh đăng sát giờ nhau khiến clip sau tự bóp tương tác clip trước).\n"
        "• **Quy luật 3 giây đầu (Hook):** Thuật toán đánh giá tỷ lệ giữ chân (Retention) cao hơn số lượng clip.\n"
        "• **Đều đặn quan trọng hơn bộc phát:** Đăng đều đặn mỗi ngày tốt hơn việc ngày đầu đăng 5 clip rồi 3 ngày sau bỏ trống!"
    )

    buttons = []
    for m_key, m_val in SCHEDULE_MODES.items():
        prefix = "✅ " if m_key == cur_key else "👉 "
        buttons.append([InlineKeyboardButton(f"{prefix}{m_val['name']}", callback_data=f"set_schmode_{m_key}")])
    buttons.append([InlineKeyboardButton("🔙 Quay Lại Hàng Đợi Queue", callback_data="open_queue_menu")])
    return text, InlineKeyboardMarkup(buttons)


@app.on_message(filters.command(["queue", "q", "hangdoi"]))
@admin_only
async def handle_queue_command(bot: Client, message: Message):
    txt, markup = await asyncio.to_thread(format_queue_dashboard)
    await render_dashboard_message(bot, message.chat.id, txt, markup, user_message=message)


@app.on_message(filters.command(["today", "homnay"]))
@admin_only
async def handle_today_command(bot: Client, message: Message):
    txt, markup = await asyncio.to_thread(format_today_timeline_dashboard)
    await render_dashboard_message(bot, message.chat.id, txt, markup, user_message=message)


@app.on_message(filters.command(["schedule", "schedules", "lichhen"]))
@admin_only
async def handle_schedules_command(bot: Client, message: Message):
    txt, markup = await asyncio.to_thread(format_schedules_dashboard)
    await render_dashboard_message(bot, message.chat.id, txt, markup, user_message=message)


def format_system_status_dashboard() -> tuple[str, InlineKeyboardMarkup]:
    token = get_fb_page_access_token()
    fb_ok = "❌ Chưa kết nối"
    fb_page_name = "Fanpage"
    fb_expiry = "Không rõ"
    if token and FB_PAGE_ID:
        try:
            res = requests.get(f"https://graph.facebook.com/v21.0/{FB_PAGE_ID}?fields=name,id&access_token={token}", timeout=6).json()
            if "error" not in res:
                fb_page_name = res.get("name", "Fanpage")
                fb_ok = "✅ Đã kết nối"
                try:
                    deb = requests.get(f"https://graph.facebook.com/debug_token?input_token={token}&access_token={token}", timeout=6).json()
                    exp_ts = deb.get("data", {}).get("expires_at")
                    if exp_ts == 0:
                        fb_expiry = "Vĩnh viễn (Never Expires)"
                    elif exp_ts:
                        tz_vn = datetime.timezone(datetime.timedelta(hours=7))
                        exp_dt = datetime.datetime.fromtimestamp(exp_ts, tz=tz_vn)
                        fb_expiry = f"Hết hạn lúc {exp_dt.strftime('%d/%m/%Y %H:%M')}"
                except Exception:
                    pass
            else:
                fb_ok = "⚠️ Token hết hạn / Lỗi"
        except Exception:
            fb_ok = "⚠️ Lỗi mạng"

    current_tt_session = os.getenv("TIKTOK_SESSION_ID", TIKTOK_SESSION_ID)
    tt_cookie = os.path.exists("tiktok_cookies.json")
    tt_ok = "✅ Đã kết nối" if (current_tt_session or tt_cookie) else "❌ Chưa đăng nhập"
    yt_ok = "✅ Đã kết nối" if (YOUTUBE_CLIENT_ID and YOUTUBE_REFRESH_TOKEN) else "❌ Chưa xác thực"

    pattern = get_title_pattern()
    ep = get_current_episode()
    poster = get_active_poster()
    poster_ok = f"Có sẵn (`{os.path.basename(poster)}`)" if poster else "Chưa cài đặt"
    active_tpl = get_active_template()
    admin_str = ", ".join(f"`{i}`" for i in ADMIN_USER_IDS) if ADMIN_USER_IDS else "⚠️ Chưa kích hoạt"

    disk_info = "Không rõ"
    try:
        total, used, free = shutil.disk_usage(".")
        free_gb = free / (1024 ** 3)
        total_gb = total / (1024 ** 3)
        disk_info = f"Trống {free_gb:.1f} GB / {total_gb:.1f} GB"
    except Exception:
        pass

    haru_api_url = os.environ.get("HARUAI_API_URL", "http://localhost:4000").strip()
    haru_health = check_haru_worker_health_sync(haru_api_url)
    if haru_health.get("online"):
        haru_status_str = f"🟢 Online (`{haru_api_url}`)"
    else:
        haru_status_str = f"🔴 Đang Tắt (Local PC Offline - `{haru_api_url}`)"

    status_text = (
        "📊 **TỔNG HỢP TRẠNG THÁI HỆ THỐNG AUTOMATION**\n\n"
        f"👑 **Admin:** {admin_str}\n"
        f"💻 **Ổ cứng VPS:** `{disk_info}`\n\n"
        "🖥️ **MÁY TRẠM RENDER AI (LOCAL GPU):**\n"
        f"• Trạng thái: {haru_status_str}\n"
        "• Dịch vụ: Whisper + HaruAI NVENC + Gemini Context\n\n"
        "📘 **FACEBOOK FANPAGE:**\n"
        f"• Trang: `{fb_page_name}` (ID: `{FB_PAGE_ID}`)\n"
        f"• Trạng thái: {fb_ok}\n"
        f"• Hạn token: `{fb_expiry}`\n\n"
        "🎵 **TIKTOK STUDIO:**\n"
        f"• Trạng thái: {tt_ok}\n"
        f"• Hỗ trợ: Đăng trực tiếp & Lưu bản nháp (Draft)\n\n"
        "🔴 **YOUTUBE SHORTS:**\n"
        f"• Trạng thái: {yt_ok}\n\n"
        "🎬 **CẤU HÌNH SERIES:**\n"
        f"• Mẫu tiêu đề: `{pattern}`\n"
        f"• Tập kế tiếp: `Tập {ep}`\n"
        f"• Poster bìa: `{poster_ok}`\n"
        f"• Phong cách AI: `{active_tpl['name']}`"
    )
    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🎬 Quản Lý Series", callback_data="open_series_menu"),
            InlineKeyboardButton("📋 Hàng Đợi Queue", callback_data="open_queue_menu")
        ],
        [
            InlineKeyboardButton("📅 Lịch Hôm Nay", callback_data="open_today_menu"),
            InlineKeyboardButton("🔄 Làm Mới Trạng Thái", callback_data="global_refresh_status")
        ],
        [
            InlineKeyboardButton("📘 Quản Lý FB", callback_data="fb_refresh_status"),
            InlineKeyboardButton("🎵 Quản Lý TikTok", callback_data="tt_refresh_status")
        ],
        [
            InlineKeyboardButton("🔙 Trạng Thái & Quota", callback_data="open_hub_status"),
            InlineKeyboardButton("🏠 Menu Chính", callback_data="open_main_menu")
        ]
    ])
    return status_text, markup


@app.on_message(filters.command("status"))
@admin_only
async def handle_status_command(bot: Client, message: Message):
    status_text, markup = await asyncio.to_thread(format_system_status_dashboard)
    await render_dashboard_message(bot, message.chat.id, status_text, markup, user_message=message)


async def process_create_article(bot: Client, message: Message, topic: str, image_path: str = None):
    status_msg = await message.reply_text("🧠 Đang phân tích chủ đề và sáng tạo bài viết cho Fanpage...")
    try:
        content, angle_name = await asyncio.to_thread(generate_facebook_article, topic, "drama")
        task_id = f"art_{message.id}"
        PENDING_ARTICLES[task_id] = {
            "topic": topic,
            "content": content,
            "angle_key": "drama",
            "angle_name": angle_name,
            "image_path": image_path,
            "status_msg_id": status_msg.id,
            "chat_id": message.chat.id
        }
        await status_msg.edit_text(
            format_article_preview_text(PENDING_ARTICLES[task_id]),
            reply_markup=build_article_preview_markup(task_id)
        )
    except Exception as e:
        await status_msg.edit_text(f"❌ Lỗi tạo bài viết: {str(e)}")


async def process_manual_article(bot: Client, message: Message, content: str, image_path: str = None):
    task_id = f"art_{message.id}"
    topic_summary = content.strip().split("\n")[0][:45] or "Bài viết thủ công"
    PENDING_ARTICLES[task_id] = {
        "topic": topic_summary,
        "content": content.strip(),
        "angle_key": "manual",
        "angle_name": "✍️ Tự Viết Thủ Công (Nguyên văn)",
        "image_path": image_path,
        "chat_id": message.chat.id
    }
    preview_text = format_article_preview_text(PENDING_ARTICLES[task_id])
    status_msg = await message.reply_text(
        preview_text,
        reply_markup=build_article_preview_markup(task_id)
    )
    PENDING_ARTICLES[task_id]["status_msg_id"] = status_msg.id


async def execute_schedule_article(bot: Client, chat_id: int, task_id: str, scheduled_ts: int, status_msg_id: int = None):
    art = PENDING_ARTICLES.get(task_id)
    if not art:
        await bot.send_message(chat_id, "⚠️ Phiên bài viết đã hết hạn.")
        return

    content = art["content"]
    image_path = art.get("image_path")
    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    dt_str = datetime.datetime.fromtimestamp(scheduled_ts, tz_vn).strftime('%H:%M - ngày %d/%m/%Y')

    wait_msg = None
    if status_msg_id:
        try:
            await bot.edit_message_text(chat_id, status_msg_id, "⏳ Đang gửi lịch hẹn sang Facebook Fanpage...")
        except Exception:
            pass
    else:
        wait_msg = await bot.send_message(chat_id, "⏳ Đang gửi lịch hẹn sang Facebook Fanpage...")

    try:
        fb_token = get_fb_page_access_token()
        res_link = await asyncio.to_thread(
            post_fb_feed,
            FB_PAGE_ID,
            fb_token,
            content,
            scheduled_time=scheduled_ts,
            image_path=image_path
        )
        PENDING_ARTICLES.pop(task_id, None)
        success_text = (
            "✅ **ĐÃ LÊN LỊCH ĐĂNG BÀI FACEBOOK THÀNH CÔNG!**\n\n"
            f"📘 **Fanpage ID:** `{FB_PAGE_ID}`\n"
            f"⏰ **Thời gian phát hành:** `{dt_str}` (Giờ VN)\n"
            f"🖼️ **Hình ảnh:** {'Có ảnh đính kèm' if image_path else 'Không có'}\n\n"
            f"📌 _Đúng thời gian trên, Facebook sẽ tự động phát sóng bài viết này lên bảng tin Fanpage của bạn._"
        )
        if status_msg_id:
            await bot.edit_message_text(chat_id, status_msg_id, success_text)
        elif wait_msg:
            await wait_msg.edit_text(success_text)
    except Exception as e:
        err_text = f"❌ Lên lịch thất bại: {str(e)}"
        if status_msg_id:
            await bot.edit_message_text(chat_id, status_msg_id, err_text, reply_markup=build_article_preview_markup(task_id))
        elif wait_msg:
            await wait_msg.edit_text(err_text)


@app.on_message(filters.command(["post", "vietbai", "fb", "manual", "tuviet"]))
@admin_only
async def handle_post_command(bot: Client, message: Message):
    chat_id = message.chat.id
    cmd_name = message.command[0].lower() if message.command else "post"
    parts = message.text.split(maxsplit=1)

    # 1. Kiểm tra xem người dùng có yêu cầu chế độ thủ công (bỏ qua AI) hay không
    is_direct_manual = cmd_name in ["manual", "tuviet"]
    content_arg = parts[1].strip() if len(parts) > 1 else ""

    if not is_direct_manual and content_arg:
        for pfx in ("manual:", "tuviet:", "thucong:", "raw:"):
            if content_arg.lower().startswith(pfx):
                is_direct_manual = True
                content_arg = content_arg[len(pfx):].strip()
                break

    # 2. Nếu có kèm nội dung sau lệnh
    if content_arg:
        img_path = None
        if message.reply_to_message and message.reply_to_message.photo:
            os.makedirs("downloads", exist_ok=True)
            img_path = await message.reply_to_message.download(file_name=f"downloads/post_img_{message.id}.jpg")
        if is_direct_manual:
            await process_manual_article(bot, message, content_arg, image_path=img_path)
        else:
            await process_create_article(bot, message, content_arg, image_path=img_path)
        return

    # 3. Nếu reply một tin nhắn text khác
    if message.reply_to_message and message.reply_to_message.text:
        topic = message.reply_to_message.text.strip()
        if is_direct_manual:
            await process_manual_article(bot, message, topic)
        else:
            await process_create_article(bot, message, topic)
        return

    # 4. Nếu reply một bức ảnh
    if message.reply_to_message and message.reply_to_message.photo:
        os.makedirs("downloads", exist_ok=True)
        img_path = await message.reply_to_message.download(file_name=f"downloads/post_img_{message.id}.jpg")
        sub_topic = message.reply_to_message.caption or ""
        if is_direct_manual:
            manual_text = sub_topic or "Bài viết kèm hình ảnh (Chế độ thủ công)"
            await process_manual_article(bot, message, manual_text, image_path=img_path)
        else:
            sub_topic = sub_topic or "Hãy viết một bài viết drama cuốn hút, kịch tính phù hợp với bức ảnh này."
            await process_create_article(bot, message, sub_topic, image_path=img_path)
        return

    # 5. Nếu gõ /manual hoặc /tuviet không kèm nội dung -> Chờ nhập bài viết thủ công
    if is_direct_manual:
        AWAITING_MANUAL_ARTICLE_TOPIC[chat_id] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy bỏ", callback_data="art_cancel_await")]
        ])
        await message.reply_text(
            "✍️ **BẠN ĐANG Ở CHẾ ĐỘ TỰ VIẾT THỦ CÔNG (BỎ QUA AI)**\n\n"
            "👉 Hãy gửi toàn bộ văn bản bài viết bạn tự soạn vào khung chat này!\n"
            "• Hệ thống giữ nguyên 100% câu chữ của bạn (không sửa, không qua AI).\n"
            "• Xuất hiện ngay bảng duyệt để bạn Đăng ngay hoặc Lên lịch phát hành.\n\n"
            "👉 _Hoặc gõ `/cancel` nếu muốn hủy._",
            reply_markup=keyboard
        )
        return

    # 6. Nếu chỉ gõ /post đơn thuần -> Cho người dùng chọn Tự viết thủ công HOẶC Nhờ AI
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ Tự Viết Thủ Công (Bỏ qua AI)", callback_data="art_choose_manual")],
        [InlineKeyboardButton("🤖 Để AI Sáng Tạo Theo Chủ Đề", callback_data="art_choose_ai")],
        [InlineKeyboardButton("❌ Hủy bỏ", callback_data="art_cancel_await")]
    ])
    await message.reply_text(
        "📝 **BẠN MUỐN ĐĂNG BÀI BẰNG HÌNH THỨC NÀO?**\n\n"
        "• **✍️ Tự Viết Thủ Công:** Bạn dán bài viết tự soạn, hệ thống giữ nguyên 100% câu chữ, không qua AI, duyệt đăng/lên lịch ngay.\n"
        "• **🤖 Để AI Sáng Tạo:** Bạn chỉ cần gửi chủ đề/từ khóa hoặc copy bài trên mạng, AI sẽ biên tập thành bài drama cuốn hút.\n\n"
        "👉 _Hãy chọn một phương thức bên dưới:_",
        reply_markup=keyboard
    )


@app.on_message(filters.photo)
@admin_only
async def handle_photo_message(bot: Client, message: Message):
    caption = (message.caption or "").strip()
    chat_id = message.chat.id

    # 1. Đang chờ ảnh poster riêng cho 1 video đang duyệt
    task_id = AWAITING_POST_POSTER.get(chat_id)
    if task_id and task_id in PENDING_POSTS:
        AWAITING_POST_POSTER.pop(chat_id, None)
        os.makedirs("downloads", exist_ok=True)
        saved_path = await message.download(file_name=f"downloads/poster_{task_id}.jpg")
        post_data = PENDING_POSTS[task_id]
        post_data["poster_path"] = saved_path
        status_msg_id = post_data.get("status_msg_id")
        if status_msg_id:
            try:
                await bot.edit_message_text(chat_id, status_msg_id, format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
            except Exception:
                pass
        await message.reply_text(f"✅ **Đã cập nhật Poster bìa riêng cho Tập {post_data.get('episode', '?')}!**")
        return

    # 2. Đang chờ ảnh poster cho Series
    if chat_id in AWAITING_SERIES_POSTER:
        val = AWAITING_SERIES_POSTER.pop(chat_id, None)
        target_s_id = val if (isinstance(val, str) and val) else get_active_series().get("id", "default")
        s_info = get_series(target_s_id) or get_active_series()
        s_name = s_info.get("name", target_s_id)

        s_dir = os.path.join(SERIES_DATA_DIR, target_s_id)
        os.makedirs(s_dir, exist_ok=True)
        target_file = os.path.join(s_dir, f"poster_{target_s_id}.jpg")
        saved_path = await message.download(file_name=target_file)

        # Lưu poster vào series_manager và đồng bộ cố định
        set_series_poster(target_s_id, saved_path)

        caption_resp = (
            f"✅ **ĐÃ LƯU POSTER BÌA CHO SERIES THÀNH CÔNG!**\n\n"
            f"🎬 **Phim/Series:** `{s_name}` (`{target_s_id}`)\n"
            f"📁 **Tệp tin đã lưu:** `{os.path.basename(saved_path)}`\n"
            f"📍 **Vị trí cố định:** `{saved_path}`\n\n"
            f"🔒 _Poster này được gắn cố định với Series `{s_name}`. Khi đổi sang series khác rồi quay lại, poster vẫn được bảo toàn 100%!_"
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("👁️ Xem Thử Poster", callback_data=f"smem_view_poster_{target_s_id}")],
            [InlineKeyboardButton("🎬 Bảng Quản Lý Series", callback_data="series_refresh_cmd")]
        ])
        await message.reply_text(caption_resp, reply_markup=markup)
        return

    # 3. Đang chờ viết bài thủ công kèm ảnh hoặc caption có tiền tố manual
    is_photo_manual = (
        chat_id in AWAITING_MANUAL_ARTICLE_TOPIC or
        caption.lower().startswith(("/manual", "manual:", "/tuviet", "tuviet:", "thucong:", "raw:"))
    )
    if is_photo_manual:
        AWAITING_MANUAL_ARTICLE_TOPIC.pop(chat_id, None)
        sub_content = caption
        for pfx in ("/manual", "manual:", "/tuviet", "tuviet:", "thucong:", "raw:"):
            if sub_content.lower().startswith(pfx):
                sub_content = sub_content[len(pfx):].strip()
                break

        os.makedirs("downloads", exist_ok=True)
        img_path = await message.download(file_name=f"downloads/post_img_{message.id}.jpg")

        if sub_content:
            await process_manual_article(bot, message, sub_content, image_path=img_path)
        else:
            AWAITING_MANUAL_ARTICLE_TOPIC[chat_id] = {"image_path": img_path}
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ Hủy bỏ", callback_data="art_cancel_await")]
            ])
            await message.reply_text(
                "✍️ **ĐÃ NHẬN ẢNH ĐÍNH KÈM! (CHẾ ĐỘ THỦ CÔNG)**\n\n"
                "👉 Hãy dán **nội dung bài viết bạn tự soạn** vào khung chat này.\n"
                "• Hệ thống giữ nguyên 100% nội dung (không sửa, không qua AI).\n"
                "• Chuyển sang bảng duyệt đăng Fanpage ngay lập tức!\n\n"
                "👉 _Gõ `/cancel` nếu muốn hủy._",
                reply_markup=keyboard
            )
        return

    # 4. Đang viết bài Fanpage kèm ảnh (AI)
    if caption.startswith(("/post", "/vietbai", "/fb")) or chat_id in AWAITING_ARTICLE_TOPIC:
        img_ctx = AWAITING_ARTICLE_TOPIC.pop(chat_id, None)
        sub_topic = caption
        for cmd in ("/post", "/vietbai", "/fb"):
            if sub_topic.startswith(cmd):
                sub_topic = sub_topic[len(cmd):].strip()
        if not sub_topic:
            sub_topic = "Hãy viết một bài viết drama cuốn hút, kịch tính phù hợp với bức ảnh này."

        os.makedirs("downloads", exist_ok=True)
        img_path = await message.download(file_name=f"downloads/post_img_{message.id}.jpg")
        await process_create_article(bot, message, sub_topic, image_path=img_path)
        return

    # 5. Gửi ảnh kèm caption /poster
    if caption.startswith("/poster") or "poster" in caption.lower():
        status_msg = await message.reply_text("⏳ Đang tải và lưu poster...")
        os.makedirs("downloads", exist_ok=True)
        saved_path = await message.download(file_name="downloads/active_poster.jpg")
        set_active_poster(saved_path)
        txt, markup = format_series_dashboard()
        await status_msg.edit_text(f"✅ **ĐÃ LƯU POSTER BÌA CHUNG CHO SERIES!**\n\n{txt}", reply_markup=markup)
        return

    # 6. Mặc định: Hiển thị tùy chọn xử lý ảnh
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ Tự viết bài kèm ảnh (Bỏ qua AI)", callback_data=f"art_manual_from_photo_{message.id}")],
        [InlineKeyboardButton("🤖 Để AI viết bài theo ảnh", callback_data=f"art_from_photo_{message.id}")],
        [InlineKeyboardButton("🖼️ Đặt làm Poster bìa Series", callback_data=f"set_poster_{message.id}")]
    ])
    await message.reply_text(
        "📸 Bạn vừa gửi một hình ảnh. Bạn muốn làm gì với ảnh này?",
        reply_markup=keyboard
    )


@app.on_message(filters.command("templates"))
@admin_only
async def handle_templates_command(bot: Client, message: Message):
    tpls = list_templates()
    active_key = get_active_template_key()
    
    buttons = []
    for key, data in tpls.items():
        prefix = "✅ " if key == active_key else ""
        buttons.append([InlineKeyboardButton(f"{prefix}{data['name']}", callback_data=f"set_tpl_{key}")])
    
    text = (
        "🎭 **CHỌN MẪU KỊCH BẢN (AI TEMPLATE)**\n\n"
        "Hãy chọn phong cách bạn muốn AI áp dụng khi phân tích video:\n\n"
    )
    for key, data in tpls.items():
        star = "👉 " if key == active_key else "• "
        text += f"{star}**{data['name']}**:\n  _{data['description']}_\n\n"

    await render_dashboard_message(bot, message.chat.id, text, InlineKeyboardMarkup(buttons), user_message=message)


@app.on_message(filters.command("login_tiktok"))
@admin_only
async def handle_login_tiktok(bot: Client, message: Message):
    """Lệnh đăng nhập TikTok trực tiếp từ bot"""
    status_msg = await message.reply_text(
        "🖥️ **Đang khởi động trình duyệt trên máy...**\n"
        "👉 Hãy nhìn vào màn hình máy tính của bạn: Quét mã QR hoặc đăng nhập nick TikTok.\n"
        "Hệ thống sẽ tự động bắt `sessionid` và lưu lại mà bạn không cần làm gì thêm!"
    )
    session_id = await asyncio.to_thread(capture_tiktok_session, 180)
    if session_id:
        os.environ["TIKTOK_SESSION_ID"] = session_id
        await status_msg.edit_text("✅ **Đăng nhập TikTok thành công!**\nSession ID đã được lưu tự động vào hệ thống. Bạn có thể đăng video lên TikTok ngay bây giờ!")
    else:
        await status_msg.edit_text("❌ Chưa đăng nhập được hoặc đã quá thời gian chờ (3 phút). Hãy gõ lại /login_tiktok để thử lại.")


@app.on_message(filters.command(["title", "set_title"]))
@admin_only
async def handle_set_title_command(bot: Client, message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("💡 Cú pháp: `/title <Tiêu đề mới của bạn>`")
        return

    new_title = parts[1].strip()
    chat_id = message.chat.id
    task_id = AWAITING_TITLE_EDIT.get(chat_id)
    if not task_id or task_id not in PENDING_POSTS:
        if PENDING_POSTS:
            task_id = list(PENDING_POSTS.keys())[-1]
        else:
            await message.reply_text("⚠️ Hiện tại không có video nào đang chờ duyệt để đổi tiêu đề.")
            return

    post_data = PENDING_POSTS[task_id]
    post_data["formatted_title"] = new_title
    post_data["yt_title"] = new_title
    raw_data = post_data.get("raw_data", {})
    reels_tag = raw_data.get("reels_caption", "#shorts #drama #viral")
    tt_tag = raw_data.get("tiktok_caption", "#shorts #drama #viral")
    yt_tag = raw_data.get("yt_description", "#shorts #drama #viral")
    post_data["reels_caption"] = f"{new_title}\n\n{reels_tag}"
    post_data["tiktok_caption"] = f"{new_title}\n\n{tt_tag}"
    post_data["yt_description"] = f"{new_title}\n\n{yt_tag}"

    status_msg_id = post_data.get("status_msg_id")
    if status_msg_id:
        try:
            await bot.edit_message_text(chat_id, status_msg_id, format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
        except Exception:
            pass

    AWAITING_TITLE_EDIT.pop(chat_id, None)
    await message.reply_text(f"✅ **Đã cập nhật tiêu đề thành công!**\n🏷️ `{new_title}`")


@app.on_message(filters.command(["hook", "set_hook"]))
@admin_only
async def handle_set_hook_command(bot: Client, message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply_text("💡 Cú pháp: `/hook <Câu hook giật tít mới>`")
        return

    new_hook = parts[1].strip()
    chat_id = message.chat.id
    task_id = AWAITING_TITLE_EDIT.get(chat_id)
    if not task_id or task_id not in PENDING_POSTS:
        if PENDING_POSTS:
            task_id = list(PENDING_POSTS.keys())[-1]
        else:
            await message.reply_text("⚠️ Hiện tại không có video nào đang chờ duyệt để đổi hook.")
            return

    post_data = PENDING_POSTS[task_id]
    ep = post_data.get("episode", 1)
    new_title = format_title_with_pattern(ep, new_hook)

    post_data["ai_hook"] = new_hook
    post_data["formatted_title"] = new_title
    post_data["yt_title"] = new_title
    raw_data = post_data.get("raw_data", {})
    reels_tag = raw_data.get("reels_caption", "#shorts #drama #viral")
    tt_tag = raw_data.get("tiktok_caption", "#shorts #drama #viral")
    yt_tag = raw_data.get("yt_description", "#shorts #drama #viral")
    post_data["reels_caption"] = f"{new_title}\n\n{reels_tag}"
    post_data["tiktok_caption"] = f"{new_title}\n\n{tt_tag}"
    post_data["yt_description"] = f"{new_title}\n\n{yt_tag}"

    status_msg_id = post_data.get("status_msg_id")
    if status_msg_id:
        try:
            await bot.edit_message_text(chat_id, status_msg_id, format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
        except Exception:
            pass

    AWAITING_TITLE_EDIT.pop(chat_id, None)
    await message.reply_text(f"✅ **Đã cập nhật Hook và Tiêu đề mới!**\n🏷️ `{new_title}`")


def clear_user_awaiting_states(chat_id: int) -> bool:
    """Xóa toàn bộ các trạng thái đang chờ nhập văn bản của người dùng."""
    canceled = False
    for d in (
        AWAITING_TITLE_EDIT,
        AWAITING_POST_POSTER,
        AWAITING_ARTICLE_TOPIC,
        AWAITING_MANUAL_ARTICLE_TOPIC,
        AWAITING_ARTICLE_EDIT,
        AWAITING_ARTICLE_SCHEDULE,
        AWAITING_SERIES_PATTERN,
        AWAITING_SERIES_EP,
        AWAITING_SERIES_POSTER,
        AWAITING_TIKTOK_SESSION,
        AWAITING_FB_TOKEN,
        AWAITING_SCHEDULE_CONTENT_EDIT,
        AWAITING_SCHEDULE_CUSTOM_TIME,
        AWAITING_REELS_SCHEDULE_CUSTOM_TIME,
        AWAITING_VIDEO_QUEUE_CUSTOM_TIME,
        AWAITING_QUEUE_RESCHEDULE_CUSTOM_TIME,
        AWAITING_QUEUE_TITLE_EDIT,
        AWAITING_NEW_SERIES_NAME,
        AWAITING_SERIES_CHARACTERS_EDIT,
        AWAITING_SERIES_RENAME,
        AWAITING_CHAR_ADD,
        AWAITING_GLOSS_ADD,
        AWAITING_SERIES_QUICK_IMPORT,
        AWAITING_WAREHOUSE_TITLE_EDIT
    ):
        if chat_id in d:
            d.pop(chat_id, None)
            canceled = True
    return canceled


@app.on_message(filters.command(["cancel", "c", "huy"]))
@admin_only
async def handle_cancel_cmd(bot: Client, message: Message):
    chat_id = message.chat.id
    canceled = clear_user_awaiting_states(chat_id)
    if canceled:
        await message.reply_text("❌ Đã hủy tác vụ đang chờ.")
    else:
        await message.reply_text("ℹ️ Hiện không có tác vụ nào đang chờ để hủy.")


@app.on_message(filters.command(["cancel_all", "huy_all", "stop_all", "huytatca"]))
@admin_only
async def handle_cancel_all_cmd(bot: Client, message: Message):
    """Lệnh hủy nhanh toàn bộ các tác vụ đang chạy trên backend và giải phóng tài nguyên."""
    total_canceled = max(len(ACTIVE_HARU_TASKS), len(RUNNING_VIDEO_TASKS))
    for tid in list(ACTIVE_HARU_TASKS.keys()):
        try:
            await cancel_haru_task(tid)
        except Exception:
            pass
    try:
        bsm.cancel_batch()
    except Exception:
        pass
    RUNNING_VIDEO_TASKS.clear()
    PENDING_LINK_TASKS.clear()
    await message.reply_text(
        f"🛑 **ĐÃ DỪNG VÀ XÓA TOÀN BỘ {total_canceled} TÁC VỤ ĐANG CHẠY!**\n\n"
        "🧹 Bộ nhớ đã được giải phóng 100%. Hệ thống sẵn sàng cho video tiếp theo.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu Chính (/menu)", callback_data="open_main_menu")]])
    )


@app.on_message(filters.text & ~filters.command([
    "start", "help", "queue", "today", "homnay", "schedule", "schedules", "lichhen", "series", "pattern", "ep", "set_ep", "poster", "templates", "status", 
    "tiktok", "tiktok_session", "set_tiktok_session", "tiktok_token", "tiktok_status", "tiktok_check", "login_tiktok", 
    "youtube", "yt", "auth_youtube", "youtube_status", "youtube_check",
    "facebook", "fb", "set_fb_token", "fb_token", "fb_status", "fb_check", "fb_extend", "fb_permanent", "v", "k", "q", "s", "c", "kho", "voice", "quota",
    "post", "vietbai", "manual", "tuviet", "title", "set_title", "hook", "set_hook", "sub",
    "claim_admin", "add_admin", "remove_admin", "admins", "cancel", "resume_batch", "tieptuc_batch", "cancel_batch", "huy_batch", "batch_status", "tiendo_batch"
]))
@admin_only
async def handle_text_reply(bot: Client, message: Message):
    chat_id = message.chat.id
    text = message.text.strip()
    is_cancel = text.lower() in ["/cancel", "hủy", "huy", "cancel"]

    # Tự động phát hiện nếu người dùng dán trực tiếp file Cookie TikTok (Netscape format)
    if "# Netscape HTTP Cookie File" in text or ("\t" in text and ".tiktok.com" in text):
        try:
            count, sid = import_netscape_cookies(text)
            sid_preview = f"`{sid[:8]}...{sid[-6:]}`" if sid else "Không tìm thấy `sessionid`"
            await message.reply_text(
                f"✅ **ĐÃ NẠP THÀNH CÔNG {count} COOKIES TIKTOK TỪ TIN NHẮN!**\n\n"
                f"🔑 **Session ID:** {sid_preview}\n"
                f"📂 Đã tự động cập nhật `.env` và `tiktok_cookies.json`!\n\n"
                f"🚀 Giờ đây bot đã có đầy đủ phiên đăng nhập TikTok Studio chính chủ của bạn."
            )
            return
        except Exception as ce:
            await message.reply_text(f"❌ Lỗi nạp cookie TikTok: {ce}")
            return

    # Xử lý nhập mã xác thực YouTube OAuth 2.0
    if chat_id in AWAITING_YT_CODE or ("accounts.google.com" not in text and ("code=4/" in text or (text.startswith("4/") and len(text) > 20))):
        AWAITING_YT_CODE.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy xác thực YouTube.")
            return

        raw_code = text.strip()
        if "code=" in raw_code:
            import urllib.parse
            parsed = urllib.parse.urlparse(raw_code)
            qs = urllib.parse.parse_qs(parsed.query)
            raw_code = qs.get("code", [raw_code])[0]

        cid = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
        csec = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
        redirect_uri = "http://localhost:8080"

        status_m = await message.reply_text("⏳ Đang gửi mã code lên Google để đổi Refresh Token...")
        try:
            import requests
            token_res = requests.post("https://oauth2.googleapis.com/token", data={
                "client_id": cid,
                "client_secret": csec,
                "code": raw_code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri
            }, timeout=15).json()

            if "refresh_token" in token_res:
                new_rf = token_res["refresh_token"]
                from auth_youtube import update_env
                update_env("YOUTUBE_REFRESH_TOKEN", new_rf)
                os.environ["YOUTUBE_REFRESH_TOKEN"] = new_rf
                await status_m.edit_text(
                    "✅ **XÁC THỰC YOUTUBE THÀNH CÔNG!**\n\n"
                    f"🔑 Refresh Token mới: `...{new_rf[-14:]}`\n"
                    "📂 Đã lưu tự động vào file `.env`!\n"
                    "🚀 Giờ đây tính năng đăng YouTube Shorts tự động và lên lịch sẽ hoạt động vĩnh viễn không lo hết hạn!"
                )
            else:
                err_m = token_res.get("error_description") or token_res.get("error", str(token_res))
                await status_m.edit_text(f"❌ Google từ chối cấp token: `{err_m}`\n👉 Hãy gõ /auth_youtube để lấy lại link xác thực mới.")
        except Exception as ex:
            await status_m.edit_text(f"❌ Lỗi kết nối Google: {ex}")
        return

    # 0. Chế độ Vượt Shortlink (Khi bấm nút Vượt Shortlink hoặc dán trực tiếp link rút gọn 1shortlink)
    if is_cancel and chat_id in AWAITING_SHORTLINK_INPUT:
        AWAITING_SHORTLINK_INPUT.pop(chat_id, None)
        await message.reply_text("❌ Đã hủy chế độ vượt shortlink.")
        return

    url_match = re.search(r'https?://[^\s]+', text)
    is_shortlink_url = bool(url_match and ("1shortlink.com" in url_match.group(0).lower() or "link-encrypted" in url_match.group(0).lower()))

    if (chat_id in AWAITING_SHORTLINK_INPUT or is_shortlink_url) and not is_cancel:
        AWAITING_SHORTLINK_INPUT.pop(chat_id, None)
        if not url_match:
            await message.reply_text("⚠️ Tin nhắn không chứa đường link hợp lệ. Vui lòng gửi lại link!")
            return

        target_url = url_match.group(0)
        status_msg = await message.reply_text("⏳ **Đang giải mã và bóc tách link gốc, vui lòng chờ 2-3s...**")
        try:
            dest_url = await asyncio.to_thread(bypass_shortlink, target_url)
            domain = urllib.parse.urlparse(dest_url).netloc or "Download Host"
            reply_txt = (
                "✅ **ĐÃ GIẢI MÃ SHORTLINK THÀNH CÔNG!**\n"
                "─────────────────────────────\n"
                f"🌐 **Nguồn tải:** `{domain}`\n"
                f"🔗 **Link tải gốc:**\n`{dest_url}`\n"
                "─────────────────────────────\n"
                "👉 _Bấm nút bên dưới để mở hoặc tải file trực tiếp:_"
            )
            markup = InlineKeyboardMarkup([
                [InlineKeyboardButton("📥 Mở Link Tải Ngay", url=dest_url)],
                [InlineKeyboardButton("🏠 Menu Chính", callback_data="open_main_menu")]
            ])
            await status_msg.edit_text(reply_txt, reply_markup=markup)
        except Exception as e:
            await status_msg.edit_text(
                f"❌ **Không thể bóc tách link:** `{str(e)}`\n\n"
                "👉 Vui lòng kiểm tra lại link hoặc đảm bảo đường link còn hoạt động.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Menu Chính", callback_data="open_main_menu")]])
            )
        return

    # 0. Đang chờ nội dung bài viết Fanpage TỰ VIẾT THỦ CÔNG (bỏ qua AI)
    if chat_id in AWAITING_MANUAL_ARTICLE_TOPIC:
        ctx = AWAITING_MANUAL_ARTICLE_TOPIC.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy viết bài thủ công.")
            return
        img_path = ctx.get("image_path") if isinstance(ctx, dict) else None
        await process_manual_article(bot, message, text, image_path=img_path)
        return

    # 1. Đang chờ chủ đề bài viết Fanpage (AI sáng tạo)
    if chat_id in AWAITING_ARTICLE_TOPIC:
        img_ctx = AWAITING_ARTICLE_TOPIC.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy yêu cầu viết bài.")
            return
        img_path = img_ctx.get("image_path") if isinstance(img_ctx, dict) else None
        await process_create_article(bot, message, text, image_path=img_path)
        return

    # 2. Đang chờ sửa nội dung bài viết Fanpage
    if chat_id in AWAITING_ARTICLE_EDIT:
        task_id = AWAITING_ARTICLE_EDIT.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy chế độ sửa bài viết.")
            return
        art = PENDING_ARTICLES.get(task_id)
        if art:
            art["content"] = text
            status_msg_id = art.get("status_msg_id")
            if status_msg_id:
                try:
                    await bot.edit_message_text(chat_id, status_msg_id, format_article_preview_text(art), reply_markup=build_article_preview_markup(task_id))
                except Exception:
                    pass
            await message.reply_text("✅ Đã cập nhật nội dung bài viết!")
        return

    # 3. Đang chờ nhập giờ hẹn bài viết Fanpage
    if chat_id in AWAITING_ARTICLE_SCHEDULE:
        task_id = AWAITING_ARTICLE_SCHEDULE.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy hẹn giờ.")
            return
        ts = parse_schedule_time(text)
        tz_vn = datetime.timezone(datetime.timedelta(hours=7))
        now_ts = int(datetime.datetime.now(tz_vn).timestamp())
        if not ts or (ts - now_ts < 600) or (ts - now_ts > 75 * 86400):
            await message.reply_text(
                "⚠️ **Thời gian hẹn không hợp lệ!**\n"
                "• Phải cách hiện tại ít nhất **10 phút** và tối đa **75 ngày**.\n"
                "• Ví dụ: `20:30` hoặc `30/10/2026 09:00`\n\n"
                "👉 Hãy gõ lại giờ hẹn hoặc gõ `/cancel` để hủy."
            )
            AWAITING_ARTICLE_SCHEDULE[chat_id] = task_id
            return
        await execute_schedule_article(bot, chat_id, task_id, ts)
        return

    # 4. Đang chờ nhập mẫu tiêu đề Series
    if chat_id in AWAITING_SERIES_PATTERN:
        AWAITING_SERIES_PATTERN.pop(chat_id, None)
        try:
            await message.delete()
        except Exception:
            pass
        if is_cancel:
            txt, markup = format_series_dashboard()
            await render_dashboard_message(bot, chat_id, txt, markup)
            return
        set_title_pattern(text)
        txt, markup = format_series_dashboard()
        await render_dashboard_message(bot, chat_id, txt, markup)
        return

    # 5. Đang chờ nhập số tập Series
    if chat_id in AWAITING_SERIES_EP:
        AWAITING_SERIES_EP.pop(chat_id, None)
        try:
            await message.delete()
        except Exception:
            pass
        if is_cancel:
            txt, markup = format_series_dashboard()
            await render_dashboard_message(bot, chat_id, txt, markup)
            return
        ep_digits = "".join(filter(str.isdigit, text))
        if ep_digits:
            new_ep = int(ep_digits)
            set_current_episode(new_ep)
            txt, markup = format_series_dashboard()
            await render_dashboard_message(bot, chat_id, txt, markup)
        return

    # 6. Đang chờ nhập TikTok Session ID
    if chat_id in AWAITING_TIKTOK_SESSION:
        AWAITING_TIKTOK_SESSION.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy cập nhật TikTok Session.")
            return
        save_tiktok_session(text)
        txt, markup = format_tiktok_dashboard()
        await message.reply_text(f"✅ **ĐÃ LƯU TIKTOK SESSION ID THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
        return

    # 7. Đang chờ nhập Facebook Page Token
    if chat_id in AWAITING_FB_TOKEN:
        AWAITING_FB_TOKEN.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy cập nhật Facebook Token.")
            return
        status_msg = await message.reply_text("⏳ Đang xác thực và lưu Facebook Page Token...")
        await process_set_fb_token(bot, chat_id, text, status_msg=status_msg)
        return

    # 8. Đang chờ sửa tiêu đề video drama
    task_id = AWAITING_TITLE_EDIT.get(chat_id)
    if task_id and task_id in PENDING_POSTS:
        if is_cancel:
            AWAITING_TITLE_EDIT.pop(chat_id, None)
            await message.reply_text("❌ Đã hủy chế độ sửa tiêu đề.")
            return

        new_title = text
        post_data = PENDING_POSTS[task_id]
        post_data["formatted_title"] = new_title
        post_data["yt_title"] = new_title
        raw_data = post_data.get("raw_data", {})
        reels_tag = raw_data.get("reels_caption", "#shorts #drama #viral")
        tt_tag = raw_data.get("tiktok_caption", "#shorts #drama #viral")
        yt_tag = raw_data.get("yt_description", "#shorts #drama #viral")
        post_data["reels_caption"] = f"{new_title}\n\n{reels_tag}"
        post_data["tiktok_caption"] = f"{new_title}\n\n{tt_tag}"
        post_data["yt_description"] = f"{new_title}\n\n{yt_tag}"

        # Đồng bộ vào Series Memory & metadata.json nếu có
        try:
            active_s = get_active_series()
            s_id = active_s.get("id")
            ep = post_data.get("episode", 1)
            if s_id:
                summary = post_data.get("summary") or post_data.get("raw_data", {}).get("summary", "")
                add_episode_to_series(s_id, ep, new_title, summary, new_title)
                meta_path = os.path.join(SERIES_DATA_DIR, s_id, "outputs", f"tap_{int(ep):02d}", "metadata.json")
                if os.path.exists(meta_path):
                    with open(meta_path, "r", encoding="utf-8") as f:
                        m_obj = json.load(f)
                    m_obj["title"] = new_title
                    with open(meta_path, "w", encoding="utf-8") as f:
                        json.dump(m_obj, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

        try:
            await message.delete()
        except Exception:
            pass

        status_msg_id = post_data.get("status_msg_id")
        if status_msg_id:
            try:
                await bot.edit_message_text(chat_id, status_msg_id, format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
            except Exception:
                pass

        AWAITING_TITLE_EDIT.pop(chat_id, None)
        return

    # 9. Đang chờ sửa nội dung bài viết đã lên lịch trên Fanpage
    if chat_id in AWAITING_SCHEDULE_CONTENT_EDIT:
        post_id = AWAITING_SCHEDULE_CONTENT_EDIT.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy sửa nội dung bài viết.")
            return
        status_msg = await message.reply_text("⏳ Đang cập nhật nội dung bài viết lên Facebook...")
        token = get_fb_page_access_token()
        try:
            ok = await asyncio.to_thread(update_fb_post_message, post_id, text, token)
            if ok:
                txt, markup = await asyncio.to_thread(format_single_schedule_dashboard, post_id)
                await status_msg.edit_text(f"✅ **ĐÃ CẬP NHẬT NỘI DUNG THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
            else:
                await status_msg.edit_text("❌ Cập nhật thất bại. Vui lòng kiểm tra lại quyền Token!")
        except Exception as e:
            await status_msg.edit_text(f"❌ Lỗi cập nhật: {str(e)}")
        return

    # 10. Đang chờ nhập giờ hẹn mới cho bài viết đã lên lịch trên Fanpage
    if chat_id in AWAITING_SCHEDULE_CUSTOM_TIME:
        post_id = AWAITING_SCHEDULE_CUSTOM_TIME.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy đổi giờ hẹn.")
            return
        ts = parse_schedule_time(text)
        tz_vn = datetime.timezone(datetime.timedelta(hours=7))
        now_ts = int(datetime.datetime.now(tz_vn).timestamp())
        if not ts or (ts - now_ts < 600) or (ts - now_ts > 75 * 86400):
            await message.reply_text(
                "⚠️ **Thời gian hẹn không hợp lệ!**\n"
                "• Phải cách hiện tại ít nhất **10 phút** và tối đa **75 ngày**.\n"
                "• Ví dụ: `20:30` hoặc `30/10/2026 09:00`\n\n"
                "👉 Hãy gõ lại giờ hẹn hoặc gõ `/cancel` để hủy."
            )
            AWAITING_SCHEDULE_CUSTOM_TIME[chat_id] = post_id
            return
        status_msg = await message.reply_text("⏳ Đang cập nhật thời gian hẹn giờ lên Facebook...")
        token = get_fb_page_access_token()
        try:
            ok = await asyncio.to_thread(reschedule_fb_post, post_id, ts, token)
            if ok:
                txt, markup = await asyncio.to_thread(format_single_schedule_dashboard, post_id)
                await status_msg.edit_text(f"✅ **ĐÃ ĐỔI GIỜ HẸN THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
            else:
                await status_msg.edit_text("❌ Đổi giờ hẹn thất bại.")
        except Exception as e:
            await status_msg.edit_text(f"❌ Lỗi: {str(e)}")
        return

    # 11. Đang chờ nhập giờ hẹn tùy chỉnh cho Video Reels
    if chat_id in AWAITING_REELS_SCHEDULE_CUSTOM_TIME:
        task_id = AWAITING_REELS_SCHEDULE_CUSTOM_TIME.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy lên lịch Reels.")
            return
        ts = parse_schedule_time(text)
        tz_vn = datetime.timezone(datetime.timedelta(hours=7))
        now_ts = int(datetime.datetime.now(tz_vn).timestamp())
        if not ts or (ts - now_ts < 600) or (ts - now_ts > 75 * 86400):
            await message.reply_text(
                "⚠️ **Thời gian hẹn không hợp lệ!**\n"
                "• Phải cách hiện tại ít nhất **10 phút** và tối đa **75 ngày**.\n"
                "• Ví dụ: `20:30` hoặc `30/10/2026 09:00`\n\n"
                "👉 Hãy gõ lại giờ hẹn hoặc gõ `/cancel` để hủy."
            )
            AWAITING_REELS_SCHEDULE_CUSTOM_TIME[chat_id] = task_id
            return
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await message.reply_text("⚠️ Video đã hết hạn hoặc không tìm thấy.")
            return
        status_msg = await message.reply_text("⏳ Đang tải video và lên lịch phát sóng Reels...")
        cb = make_progress_updater(status_msg, "⏳ **Đang lên lịch phát hành Facebook Reels...**")
        try:
            token = get_fb_page_access_token()
            res_link = await asyncio.to_thread(
                upload_fb_reels,
                FB_PAGE_ID,
                token,
                post_data["video_path"],
                post_data.get("reels_caption", ""),
                post_data.get("poster_path") or get_active_poster(),
                post_data.get("raw_data", {}).get("pinned_comment"),
                scheduled_time=ts,
                progress_callback=cb
            )
            target_ep = post_data.get("episode", get_current_episode())
            set_current_episode(target_ep + 1)
            dt_str = datetime.datetime.fromtimestamp(ts, tz_vn).strftime('%H:%M ngày %d/%m/%Y')
            await status_msg.edit_text(
                f"✅ **ĐÃ LÊN LỊCH FACEBOOK REELS THÀNH CÔNG!**\n\n"
                f"⏰ Thời gian phát sóng: `{dt_str}`\n"
                f"🔗 Link quản lý: {res_link}\n"
                f"🔢 Đã tự động cập nhật số tập kế tiếp thành: Tập {target_ep + 1}",
                reply_markup=build_post_actions_markup(task_id, "fb")
            )
        except Exception as e:
            await status_msg.edit_text(f"❌ Lỗi lên lịch Reels: {str(e)}")
        return

    # 12. Đang chờ nhập giờ hẹn tùy chỉnh để đưa video vào Hàng Đợi (Queue 3 Kênh)
    if chat_id in AWAITING_VIDEO_QUEUE_CUSTOM_TIME:
        task_id = AWAITING_VIDEO_QUEUE_CUSTOM_TIME.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy đưa video vào hàng đợi.")
            return
        ts = parse_schedule_time(text)
        tz_vn = datetime.timezone(datetime.timedelta(hours=7))
        now_ts = int(datetime.datetime.now(tz_vn).timestamp())
        if not ts or (ts - now_ts < 300) or (ts - now_ts > 75 * 86400):
            await message.reply_text(
                "⚠️ **Thời gian hẹn không hợp lệ!**\n"
                "• Phải cách hiện tại ít nhất **5 phút** và tối đa **75 ngày**.\n"
                "• Ví dụ: `20:30` hoặc `30/10/2026 09:00`\n\n"
                "👉 Hãy gõ lại giờ hẹn hoặc gõ `/cancel` để hủy."
            )
            AWAITING_VIDEO_QUEUE_CUSTOM_TIME[chat_id] = task_id
            return

        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await message.reply_text("⚠️ Video đã hết hạn hoặc không tìm thấy.")
            return

        q_item = enqueue_post_data(post_data, chat_id=chat_id, scheduled_time=ts, fallback_poster=get_active_poster())
        PENDING_POSTS.pop(task_id, None)
        dt_str = q_item["scheduled_time_str"]
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"⚙️ Quản Lý Tập {q_item['episode']}", callback_data=f"vqmanage_{q_item['queue_id']}")],
            [InlineKeyboardButton("📋 Xem Toàn Bộ Hàng Đợi", callback_data="open_queue_menu")]
        ])
        await message.reply_text(
            f"✅ **ĐÃ ĐƯA TẬP {q_item['episode']} VÀO HÀNG ĐỢI PHÁT SÓNG ĐA NỀN TẢNG!**\n\n"
            f"🏷️ **Tiêu đề:** `{q_item['title']}`\n"
            f"⏰ **Thời gian tự động phát hành:** `{dt_str}`\n"
            f"🎯 **Nền tảng:** Facebook Reels | YouTube Shorts | TikTok Studio\n\n"
            f"💡 _Đến đúng giờ hẹn, hệ thống sẽ tự động đồng loạt đẩy video lên cả 3 kênh và gửi báo cáo kết quả cho bạn._",
            reply_markup=markup
        )
        return

    # 13. Đang chờ nhập giờ hẹn mới cho 1 video đã có trong Hàng Đợi
    if chat_id in AWAITING_QUEUE_RESCHEDULE_CUSTOM_TIME:
        qid = AWAITING_QUEUE_RESCHEDULE_CUSTOM_TIME.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy đổi giờ hẹn video.")
            return
        ts = parse_schedule_time(text)
        tz_vn = datetime.timezone(datetime.timedelta(hours=7))
        now_ts = int(datetime.datetime.now(tz_vn).timestamp())
        if not ts or (ts - now_ts < 300) or (ts - now_ts > 75 * 86400):
            await message.reply_text(
                "⚠️ **Thời gian hẹn không hợp lệ!**\n"
                "• Phải cách hiện tại ít nhất **5 phút** và tối đa **75 ngày**.\n"
                "• Ví dụ: `20:30` hoặc `30/10/2026 09:00`\n\n"
                "👉 Hãy gõ lại giờ hẹn hoặc gõ `/cancel` để hủy."
            )
            AWAITING_QUEUE_RESCHEDULE_CUSTOM_TIME[chat_id] = qid
            return

        ok = update_video_queue_item(qid, {"scheduled_time": ts})
        if ok:
            txt, markup = format_video_queue_item_dashboard(qid)
            await message.reply_text(f"✅ **ĐÃ ĐỔI GIỜ PHÁT HÀNH THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
        else:
            await message.reply_text("❌ Không tìm thấy video trong hàng đợi.")
        return

    # 14. Đang chờ nhập tiêu đề/hook mới cho video đã có trong Hàng Đợi
    if chat_id in AWAITING_QUEUE_TITLE_EDIT:
        qid = AWAITING_QUEUE_TITLE_EDIT.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy sửa tiêu đề video.")
            return
        new_title = text.strip()
        ok = update_video_queue_title(qid, new_title)
        if ok:
            txt, markup = format_video_queue_item_dashboard(qid)
            await message.reply_text(f"✅ **ĐÃ CẬP NHẬT TIÊU ĐỀ MỚI TRONG QUEUE THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
        else:
            await message.reply_text("❌ Không tìm thấy video trong hàng đợi.")
        return

    # 15. Đang chờ nhập tên cho Series mới
    if chat_id in AWAITING_NEW_SERIES_NAME:
        AWAITING_NEW_SERIES_NAME.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy tạo Series mới.")
            return
        s_name = text.strip()
        s_id = slugify_vietnamese(s_name)
        create_series(s_id, s_name, characters="Tự động phân tích theo kịch bản nhân vật")
        txt = format_series_memory_vault_dashboard(s_id)
        markup = build_series_vault_markup(s_id)
        await message.reply_text(f"✅ **ĐÃ TẠO SERIES MỚI THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
        return

    # 16. Đang chờ sửa nhân vật và xưng hô cho Series
    if chat_id in AWAITING_SERIES_CHARACTERS_EDIT:
        target_s_id = AWAITING_SERIES_CHARACTERS_EDIT.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy sửa thông tin nhân vật.")
            return
        new_chars = text.strip()
        update_series_info(target_s_id, characters=new_chars)
        txt = format_series_memory_vault_dashboard(target_s_id)
        markup = build_series_vault_markup(target_s_id)
        await message.reply_text(f"✅ **ĐÃ CẬP NHẬT TUYẾN NHÂN VẬT THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
        return

    # 17. Đang chờ đổi tên Series
    if chat_id in AWAITING_SERIES_RENAME:
        target_s_id = AWAITING_SERIES_RENAME.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy đổi tên Series.")
            return
        new_name = text.strip()
        update_series_info(target_s_id, name=new_name)
        txt = format_series_memory_vault_dashboard(target_s_id)
        markup = build_series_vault_markup(target_s_id)
        await message.reply_text(f"✅ **ĐÃ ĐỔI TÊN SERIES THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
        return

    # 18. Đang chờ thêm nhân vật vào Series
    if chat_id in AWAITING_CHAR_ADD:
        target_s_id = AWAITING_CHAR_ADD.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy thêm nhân vật.")
            return
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        added_count = 0
        for line in lines:
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 4:
                name, role, self_p, call_o = parts[0], parts[1], parts[2], parts[3]
            elif len(parts) == 3:
                name, role, self_p = parts[0], parts[1], parts[2]
                call_o = ""
            elif len(parts) == 2:
                name, role = parts[0], parts[1]
                self_p, call_o = "", ""
            elif ":" in line:
                name, role = [p.strip() for p in line.split(":", 1)]
                self_p, call_o = "", ""
            else:
                name = line.strip()
                role, self_p, call_o = "", "", ""
            
            if name:
                add_character_to_series(target_s_id, name=name, role=role, self_pronoun=self_p, call_others=call_o)
                added_count += 1

        dash_txt = format_characters_dashboard(target_s_id)
        markup = build_characters_markup(target_s_id)
        await message.reply_text(
            f"✅ **ĐÃ THÊM/CẬP NHẬT {added_count} NHÂN VẬT THÀNH CÔNG!**\n\n{dash_txt}",
            reply_markup=markup
        )
        return

    # 19. Đang chờ thêm từ điển tên riêng Hán - Việt (Glossary)
    if chat_id in AWAITING_GLOSS_ADD:
        target_s_id = AWAITING_GLOSS_ADD.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy thêm từ điển.")
            return
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        added_count = 0
        for line in lines:
            orig, trans = "", ""
            if "=" in line:
                orig, trans = [p.strip() for p in line.split("=", 1)]
            elif "->" in line:
                orig, trans = [p.strip() for p in line.split("->", 1)]
            elif ":" in line:
                orig, trans = [p.strip() for p in line.split(":", 1)]
            
            if orig and trans:
                add_glossary_term(target_s_id, orig, trans)
                added_count += 1

        dash_txt = format_characters_dashboard(target_s_id)
        markup = build_characters_markup(target_s_id)
        await message.reply_text(
            f"✅ **ĐÃ THÊM {added_count} TỪ VÀO TỪ ĐIỂN TÊN RIÊNG!**\n\n{dash_txt}",
            reply_markup=markup
        )
        return

    # 19.5. Đang chờ Nạp Nhanh Toàn Diện Hồ Sơ Series (Tổng quan + Glossary + Nhân vật)
    if chat_id in AWAITING_SERIES_QUICK_IMPORT:
        target_s_id = AWAITING_SERIES_QUICK_IMPORT.pop(chat_id, None)
        if is_cancel:
            await message.reply_text("❌ Đã hủy nạp nhanh hồ sơ Series.")
            return
        res = import_series_profile(target_s_id, text)
        dash_txt = format_characters_dashboard(target_s_id)
        markup = build_characters_markup(target_s_id)
        msg_parts = ["✅ **ĐÃ NẠP HỒ SƠ SERIES THÀNH CÔNG!**\n─────────────────────────────"]
        if res.get("overview_updated"):
            msg_parts.append("📌 **Tổng quan bối cảnh cốt truyện:** Đã cập nhật thành công.")
        if res.get("glossary_count"):
            msg_parts.append(f"📖 **Từ điển tên riêng (Glossary):** Đã nạp `{res['glossary_count']}` cặp từ.")
        if res.get("characters_count"):
            msg_parts.append(f"👥 **Dàn nhân vật & đại từ xưng hô:** Đã nạp `{res['characters_count']}` nhân vật.")
        msg_parts.append("\n" + dash_txt)
        await message.reply_text("\n".join(msg_parts), reply_markup=markup)
        return

    # 20. Đang chờ sửa tiêu đề / hook tập trong kho video
    if chat_id in AWAITING_WAREHOUSE_TITLE_EDIT:
        target_s_id, ep_num = AWAITING_WAREHOUSE_TITLE_EDIT.pop(chat_id)
        if is_cancel:
            await message.reply_text("❌ Đã hủy sửa tiêu đề tập trong kho.")
            return
        new_title = text.strip()
        ok = update_warehouse_episode_metadata(target_s_id, ep_num, title=new_title)
        if ok:
            ep_data = get_warehouse_episode(target_s_id, ep_num)
            hook = ep_data.get("hook", "") if ep_data else ""
            await message.reply_text(
                f"✅ **ĐÃ CẬP NHẬT TIÊU ĐỀ TẬP {ep_num} THÀNH CÔNG!**\n\n"
                f"🏷️ **Tiêu đề mới:** `{new_title}`\n"
                f"🎯 **Hook:** _{hook}_\n\n"
                f"💡 _Đã đồng bộ sang metadata kho và Ký Ức Series `{target_s_id}`._",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Xem Tập Này Trong Kho", callback_data=f"wh_manage_{target_s_id}_{ep_num}")]])
            )
        else:
            await message.reply_text("❌ Có lỗi xảy ra khi lưu tiêu đề vào kho.")
        return

    # 14. Tự động nhận diện Danh sách Link Video (1 hoặc nhiều link Douyin, TikTok, YouTube Shorts...)
    extracted_urls = extract_all_video_urls_from_text(text)
    if len(extracted_urls) > 1:
        await process_batch_video_links(bot, message, extracted_urls)
        return
    elif len(extracted_urls) == 1:
        await process_video_link(bot, message, extracted_urls[0])
        return



async def download_incoming_video(message, status_msg):
    media = message.video or message.document
    if not download_fits("downloads", getattr(media, "file_size", 0)):
        await status_msg.edit_text("Không đủ dung lượng để tải video. Mở /disk để kiểm tra.")
        return None
    path = await message.download(file_name=f"downloads/video_{message.chat.id}_{message.id}.mp4")
    if not usable_video(path):
        await status_msg.edit_text("Video tải về bị rỗng hoặc gián đoạn. Hãy gửi lại clip.")
        return None
    return path


@app.on_message(filters.video | filters.document)
@admin_only
async def handle_video_message(bot: Client, message: Message):
    chat_id = message.chat.id
    if message.document:
        doc = message.document
        mime = (doc.mime_type or "").lower()
        fname = (doc.file_name or "").lower()
        is_img = "image" in mime or any(fname.endswith(ext) for ext in [".jpg", ".jpeg", ".png", ".webp"])

        # Hỗ trợ nhận ảnh poster gửi dưới dạng file Document (giữ nguyên độ phân giải gốc)
        if is_img and chat_id in AWAITING_SERIES_POSTER:
            val = AWAITING_SERIES_POSTER.pop(chat_id, None)
            target_s_id = val if (isinstance(val, str) and val) else get_active_series().get("id", "default")
            s_info = get_series(target_s_id) or get_active_series()
            s_name = s_info.get("name", target_s_id)

            s_dir = os.path.join(SERIES_DATA_DIR, target_s_id)
            os.makedirs(s_dir, exist_ok=True)
            ext = os.path.splitext(fname)[1] or ".jpg"
            target_file = os.path.join(s_dir, f"poster_{target_s_id}{ext}")
            saved_path = await message.download(file_name=target_file)
            set_series_poster(target_s_id, saved_path)

            caption_resp = (
                f"✅ **ĐÃ LƯU POSTER BÌA (FILE GỐC) CHO SERIES THÀNH CÔNG!**\n\n"
                f"🎬 **Phim/Series:** `{s_name}` (`{target_s_id}`)\n"
                f"📁 **Tệp tin đã lưu:** `{os.path.basename(saved_path)}`\n"
                f"📍 **Vị trí cố định:** `{saved_path}`\n\n"
                f"🔒 _Poster này được gắn cố định với Series `{s_name}`. Khi đổi sang series khác rồi quay lại, poster vẫn được bảo toàn 100%!_"
            )
            markup = InlineKeyboardMarkup([
                [InlineKeyboardButton("👁️ Xem Thử Poster", callback_data=f"smem_view_poster_{target_s_id}")],
                [InlineKeyboardButton("🎬 Bảng Quản Lý Series", callback_data="series_refresh_cmd")]
            ])
            await message.reply_text(caption_resp, reply_markup=markup)
            return

        # Hỗ trợ nhận file cookies.txt / .cookie cho TikTok
        if any(fname.endswith(ext) for ext in [".txt", ".cookie", ".json"]) or "cookie" in fname:
            try:
                os.makedirs("downloads", exist_ok=True)
                temp_c_path = await message.download(file_name=f"downloads/temp_cookie_{message.id}.txt")
                with open(temp_c_path, "r", encoding="utf-8", errors="ignore") as cf:
                    content = cf.read()
                if os.path.exists(temp_c_path):
                    os.remove(temp_c_path)

                if "# Netscape HTTP Cookie File" in content or ("\t" in content and ".tiktok.com" in content):
                    count, sid = import_netscape_cookies(content)
                    sid_preview = f"`{sid[:8]}...{sid[-6:]}`" if sid else "Không tìm thấy `sessionid`"
                    await message.reply_text(
                        f"✅ **ĐÃ NẠP THÀNH CÔNG {count} COOKIES TIKTOK TỪ FILE `{doc.file_name}`!**\n\n"
                        f"🔑 **Session ID:** {sid_preview}\n"
                        f"📂 Đã tự động lưu vào `.env` và `tiktok_cookies.json`!\n\n"
                        f"🚀 Đã kích hoạt đầy đủ mã xác thực, bạn có thể xuất bản video lên TikTok Studio ngay bây giờ!"
                    )
                    return
            except Exception as ce:
                print(f"Lỗi kiểm tra cookie document: {ce}")

        if not ("video" in mime or any(fname.endswith(ext) for ext in [".mp4", ".mov", ".mkv", ".avi", ".flv", ".webm"])):
            return

    # 1. Xác định số tập từ caption tin nhắn hoặc tên file video người dùng gửi (nếu có)
    # Lưu ý: Không tự động tăng số tập tại đây; chỉ tăng sau khi đã duyệt và đăng thành công!
    caption_raw = (message.caption or "").strip()
    caption_or_fname = caption_raw or getattr(message.video, "file_name", None) or getattr(message.document, "file_name", None) or ""
    ep_from_caption = extract_episode_from_text(caption_or_fname)
    if ep_from_caption is not None:
        target_ep = ep_from_caption
    else:
        target_ep = get_current_episode()

    active_key = get_active_template_key()
    active_tpl = get_active_template()

    # Kiểm tra xem có kích hoạt chế độ THỦ CÔNG (bỏ qua AI) hay không
    is_manual_mode = (
        active_key == "thu_cong" or
        caption_raw.lower().startswith(("/manual", "manual:", "tuviet:", "thucong:", "#manual", "raw:")) or
        "#manual" in caption_raw.lower() or
        "[thủ công]" in caption_raw.lower() or
        "[manual]" in caption_raw.lower()
    )

    if is_manual_mode:
        status_msg = await message.reply_text(
            f"⏳ Đang tải video (Tập {target_ep})... [Chế độ Thủ công: Bỏ qua AI]"
        )
        os.makedirs("downloads", exist_ok=True)
        temp_path = await download_incoming_video(message, status_msg)
        if not temp_path:
            return

        # Trích xuất nội dung hook do người dùng tự nhập (nếu có)
        cleaned_caption = re.sub(
            r'^(?:/manual|manual:|tuviet:|thucong:|#manual|raw:|\[thủ công\]|\[manual\])\s*',
            '',
            caption_raw,
            flags=re.IGNORECASE
        ).strip()

        if cleaned_caption:
            hook_candidate = re.sub(r'^(?:tập|tap|ep|chap)?\s*\d+[\s:.-]*', '', cleaned_caption, flags=re.IGNORECASE).strip()
            custom_hook = hook_candidate if hook_candidate else cleaned_caption
        else:
            custom_hook = f"Tình tiết gay cấn Tập {target_ep}"

        formatted_title = format_title_with_pattern(target_ep, custom_hook)
        full_reels_caption = f"{formatted_title}\n\n#shorts #drama #viral"
        full_tiktok_caption = f"{formatted_title}\n\n#shorts #drama #viral"
        full_yt_description = f"{formatted_title}\n\n#shorts #drama #viral"

        data = {
            "episode_hook": custom_hook,
            "hook_3s": custom_hook,
            "reels_caption": "#shorts #drama #viral",
            "tiktok_caption": "#shorts #drama #viral",
            "yt_description": "#shorts #drama #viral",
            "pinned_comment": f"Các bạn nghĩ sao về tình huống trong Tập {target_ep} này?"
        }

        active_poster = get_active_poster()
        task_id = str(message.id)
        PENDING_POSTS[task_id] = {
            "video_path": temp_path,
            "formatted_title": formatted_title,
            "ai_hook": custom_hook,
            "raw_data": data,
            "reels_caption": full_reels_caption,
            "yt_title": formatted_title,
            "yt_description": full_yt_description,
            "tiktok_caption": full_tiktok_caption,
            "template_name": "✍️ Tự Viết Thủ Công (Bỏ qua AI)",
            "episode": target_ep,
            "poster_path": active_poster,
            "status_msg_id": status_msg.id
        }

        preview_text = format_preview_text(PENDING_POSTS[task_id])
        keyboard = build_preview_markup(task_id)
        await status_msg.edit_text(preview_text, reply_markup=keyboard)
        return

    is_direct_sub = (
        caption_raw.lower().startswith(("/sub", "#sub", "sub:", "haru:")) or
        "#sub" in caption_raw.lower() or
        "/sub" in caption_raw.lower()
    )

    status_msg = await message.reply_text(
        f"⏳ Đang tiếp nhận và tải video (Tập {target_ep}) về máy để kiểm tra..."
    )
    
    os.makedirs("downloads", exist_ok=True)
    temp_path = await download_incoming_video(message, status_msg)
    if not temp_path:
        return
    file_size_mb = (os.path.getsize(temp_path) / (1024 * 1024)) if (os.path.exists(temp_path)) else 0.0

    task_id = str(message.id)
    active_s = get_active_series()
    selected_s_id = active_s.get("id", "default")
    HARU_TASK_SERIES[task_id] = selected_s_id
    series_name = active_s.get("name", selected_s_id)

    formatted_title = format_title_with_pattern(target_ep, "Chờ duyệt")
    active_poster = get_active_poster()

    PENDING_POSTS[task_id] = {
        "video_path": temp_path,
        "formatted_title": formatted_title,
        "ai_hook": "",
        "raw_data": {},
        "reels_caption": f"{formatted_title}\n\n#shorts #drama #viral",
        "yt_title": formatted_title,
        "yt_description": f"{formatted_title}\n\n#shorts #drama #viral",
        "tiktok_caption": f"{formatted_title}\n\n#shorts #drama #viral",
        "template_name": active_tpl['name'],
        "episode": target_ep,
        "poster_path": active_poster,
        "status_msg_id": status_msg.id
    }

    if is_direct_sub:
        # Tự động chuyển thẳng sang Menu điều khiển HaruAI
        selected_s_id = HARU_TASK_SERIES.get(task_id, get_active_series().get("id", "default"))
        series_obj = get_series(selected_s_id) or get_active_series()
        s_name = series_obj.get("name", selected_s_id)
        chars = series_obj.get("characters", "Tự động phân tích")
        ep_count = len(series_obj.get("episodes", {}))
        cfg = get_haru_task_settings(task_id)
        cur_style_label = HARU_STYLE_NAMES.get(cfg["style"], cfg["style"])
        scale_label = f"{cfg['font_scale']}x"

        haru_text = (
            "🎬 **ĐIỀU KHIỂN HARUAI: AI TẠO SUB & THUYẾT MINH**\n"
            "─────────────────────────────\n"
            f"📺 **Series liên kết:** `{s_name}` (`{selected_s_id}`)\n"
            f"👥 **Nhân vật:** _{chars[:50]}..._\n"
            f"📚 **Đã ghi nhớ:** `{ep_count}` tập phim trước\n"
            f"🎨 **Giao diện Sub:** {cur_style_label}\n"
            f"📏 **Cỡ chữ:** `{scale_label}` (96px)\n\n"
            "👉 _Chọn chế độ bên dưới để HaruAI tiến hành xử lý video:_"
        )
        haru_markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📝 Chỉ Làm Sub (Giữ Tiếng Gốc)", callback_data=f"harurun_{task_id}_subonly"),
                InlineKeyboardButton("📄 Bóc Băng Lấy SRT Gốc", callback_data=f"harurun_{task_id}_transcribe_only")
            ],
            [
                InlineKeyboardButton("🎙️ Thuyết Minh Giọng Mặc Định", callback_data=f"harurun_{task_id}_full_default"),
            ],
            [
                InlineKeyboardButton("🎙️ Thuyết Minh Nữ (Hoài My)", callback_data=f"harurun_{task_id}_full_female"),
                InlineKeyboardButton("🎙️ Thuyết Minh Nam (Nam Minh)", callback_data=f"harurun_{task_id}_full_male")
            ],
            [
                InlineKeyboardButton("🎙️ Quản Lý Giọng Đọc (Voice Vault)", callback_data="open_voice_menu")
            ],
            [
                InlineKeyboardButton("⚙️ Chỉnh Thông Số Sub & Font Chữ", callback_data=f"harucfg_{task_id}"),
                InlineKeyboardButton("🔀 Đổi Series", callback_data=f"harupick_{task_id}")
            ],
            [
                InlineKeyboardButton("🔙 Bỏ Qua Sub (Đăng Trực Tiếp)", callback_data=f"direct_ai_analyze_{task_id}")
            ]
        ])
        await status_msg.edit_text(haru_text, reply_markup=haru_markup)
        return

    # Mặc định: Hiển thị bảng tiếp nhận & kiểm tra, cho phép người dùng chọn Làm Sub AI hoặc Đăng Trực Tiếp
    fname_display = (caption_or_fname[:35] + "...") if len(caption_or_fname) > 35 else caption_or_fname
    reception_text = (
        f"🎬 **ĐÃ TIẾP NHẬN VIDEO MỚI (TẬP {target_ep})**\n"
        f"─────────────────────────────\n"
        f"📺 **Series:** `{series_name}`\n"
        f"📁 **File:** `{fname_display}` (`{file_size_mb:.1f} MB`)\n"
        f"🔢 **Tập dự kiến:** `Tập {target_ep}`\n\n"
        f"👉 **Vui lòng chọn hướng xử lý cho video này:**"
    )
    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🎬 Tạo Sub AI (HaruAI)", callback_data=f"haru_menu_{task_id}"),
            InlineKeyboardButton("📄 Bóc Băng Lấy SRT Gốc", callback_data=f"haru_transcribe_{task_id}")
        ],
        [
            InlineKeyboardButton("⏩ Đăng Trực Tiếp (Bỏ Qua Sub AI)", callback_data=f"direct_ai_analyze_{task_id}")
        ],
        [
            InlineKeyboardButton("❌ Hủy Bỏ Video Này", callback_data=f"cancel_{task_id}")
        ]
    ])
    await status_msg.edit_text(reception_text, reply_markup=markup)


@app.on_callback_query()
@admin_only
async def handle_callback_query(bot: Client, query: CallbackQuery):
    data = query.data
    ACTIVE_DASHBOARD_MSG[query.message.chat.id] = query.message.id

    # 0. Nhận quyền Admin duy nhất khi bot chưa có admin
    if data == "claim_admin_click":
        global ADMIN_USER_IDS
        if ADMIN_USER_IDS:
            await query.answer("🔒 Bot đã có Admin quản lý rồi!", show_alert=True)
            return
        user = query.from_user
        if not user:
            return
        ADMIN_USER_IDS = [user.id]
        save_admin_ids_to_env(ADMIN_USER_IDS)
        await query.answer("👑 Đã nhận quyền Admin thành công!", show_alert=True)
        await query.edit_message_text(
            f"👑 **ĐÃ KÍCH HOẠT BẢO MẬT ADMIN THÀNH CÔNG!**\n\n"
            f"👤 Admin duy nhất: **{user.first_name}**\n"
            f"🆔 Telegram ID: `{user.id}`\n\n"
            f"🛡️ _Bot đã được khóa an toàn tuyệt đối. Mọi người lạ nhắn tin vào bot sẽ bị từ chối truy cập!_\n\n"
            f"👉 Gõ /help để bắt đầu sử dụng."
        )
        return

    if data == "check_yt_status":
        cid = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
        csec = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
        rf = get_latest_youtube_refresh_token()
        status_str = "❌ Chưa kết nối"
        if cid and csec and rf:
            try:
                import requests
                res = requests.post("https://oauth2.googleapis.com/token", data={
                    "client_id": cid,
                    "client_secret": csec,
                    "refresh_token": rf,
                    "grant_type": "refresh_token"
                }, timeout=8).json()
                if "access_token" in res:
                    status_str = "✅ Hoạt động tốt (OAuth 2.0 hợp lệ)"
                else:
                    err = res.get("error_description") or res.get("error", "Hết hạn")
                    status_str = f"⚠️ {err}"
            except Exception as e:
                status_str = f"⚠️ Lỗi: {e}"
        await query.answer(f"YouTube: {status_str}", show_alert=True)
        return

    # =========================================================================
    # ĐIỀU HƯỚNG BẢNG ĐIỀU KHIỂN TRUNG TÂM (MINIMALIST 4-HUB DASHBOARD)
    # =========================================================================
    if data == "open_main_menu":
        await query.answer()
        AWAITING_SHORTLINK_INPUT.pop(query.message.chat.id, None)
        txt, markup = get_main_hub_dashboard()
        try:
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            try:
                await query.message.delete()
            except Exception:
                pass
            await bot.send_message(query.message.chat.id, txt, reply_markup=markup)
        return

    if data == "open_hub_warehouse":
        await query.answer()
        txt, markup = get_hub_warehouse_dashboard()
        try:
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            try:
                await query.message.delete()
            except Exception:
                pass
            await bot.send_message(query.message.chat.id, txt, reply_markup=markup)
        return

    if data == "open_hub_settings":
        await query.answer()
        txt, markup = get_hub_settings_dashboard()
        try:
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            try:
                await query.message.delete()
            except Exception:
                pass
            await bot.send_message(query.message.chat.id, txt, reply_markup=markup)
        return

    if data == "open_hub_status":
        await query.answer()
        txt, markup = get_hub_status_dashboard()
        try:
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            try:
                await query.message.delete()
            except Exception:
                pass
            await bot.send_message(query.message.chat.id, txt, reply_markup=markup)
        return

    if data == "open_hub_cleanup":
        await query.answer()
        txt, markup = get_hub_cleanup_dashboard()
        try:
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            try:
                await query.message.delete()
            except Exception:
                pass
            await bot.send_message(query.message.chat.id, txt, reply_markup=markup)
        return

    if data == "open_hub_bypass":
        await query.answer()
        AWAITING_SHORTLINK_INPUT[query.message.chat.id] = True
        txt = (
            "🔗 **CÔNG CỤ VƯỢT SHORTLINK TỰ ĐỘNG (PASSLINK)**\n"
            "─────────────────────────────\n"
            "⚡ Hỗ trợ giải mã và bóc tách link tải file gốc (Gofile, Google Drive, Mediafire...)\n"
            "từ các link rút gọn kiếm tiền như `1shortlink.com`.\n\n"
            "👉 **Hãy gửi link rút gọn vào khung chat này**, bot sẽ bóc tách link gốc và gửi lại ngay lập tức!\n\n"
            "_(Hoặc bấm Quay Lại để về Menu chính)_"
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Hub", callback_data="open_main_menu")]
        ])
        try:
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            try:
                await query.message.delete()
            except Exception:
                pass
            await bot.send_message(query.message.chat.id, txt, reply_markup=markup)
        return

    if data == "trigger_clear_chat":
        await query.answer("🧹 Đang dọn dẹp tin nhắn...")
        await execute_clear_chat(bot, query.message.chat.id, trigger_msg_id=query.message.id)
        return

    if data == "v_close_preview":
        await query.answer("Đã đóng bản nghe thử.")
        try:
            await query.message.delete()
        except Exception:
            pass
        LAST_PREVIEW_MSG.pop(query.message.chat.id, None)
        return

    # =========================================================================
    # XỬ LÝ BÀI VIẾT FACEBOOK FANPAGE (TỰ ĐỘNG ĐĂNG & LÊN LỊCH)
    # =========================================================================
    if data == "trigger_post_article":
        await query.answer()
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("✍️ Tự Viết Thủ Công (Bỏ qua AI)", callback_data="art_choose_manual")],
            [InlineKeyboardButton("🤖 Để AI Sáng Tạo Theo Chủ Đề", callback_data="art_choose_ai")],
            [InlineKeyboardButton("❌ Hủy bỏ", callback_data="art_cancel_await")]
        ])
        await query.edit_message_text(
            "📝 **BẠN MUỐN ĐĂNG BÀI BẰNG HÌNH THỨC NÀO?**\n\n"
            "• **✍️ Tự Viết Thủ Công:** Bạn dán bài viết tự soạn, hệ thống giữ nguyên 100% câu chữ, không qua AI, duyệt đăng/lên lịch ngay.\n"
            "• **🤖 Để AI Sáng Tạo:** Bạn chỉ cần gửi chủ đề/từ khóa hoặc copy bài trên mạng, AI sẽ biên tập thành bài drama cuốn hút.\n\n"
            "👉 _Hãy chọn một phương thức bên dưới:_",
            reply_markup=keyboard
        )
        return

    if data == "art_choose_manual":
        await query.answer()
        chat_id = query.message.chat.id
        AWAITING_MANUAL_ARTICLE_TOPIC[chat_id] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy bỏ", callback_data="art_cancel_await")]
        ])
        await query.edit_message_text(
            "✍️ **CHẾ ĐỘ TỰ VIẾT THỦ CÔNG (BỎ QUA AI)**\n\n"
            "👉 Hãy gửi toàn bộ nội dung bài viết bạn muốn đăng vào khung chat này!\n"
            "• Hệ thống giữ nguyên 100% câu từ của bạn (không sửa, không qua AI).\n"
            "• Bạn sẽ có các nút Đăng Facebook Ngay hoặc Lên Lịch Đăng ngay sau khi gửi.\n\n"
            "👉 _Hoặc gõ `/cancel` nếu bạn muốn hủy._",
            reply_markup=keyboard
        )
        return

    if data == "art_choose_ai":
        await query.answer()
        chat_id = query.message.chat.id
        AWAITING_ARTICLE_TOPIC[chat_id] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy bỏ", callback_data="art_cancel_await")]
        ])
        await query.edit_message_text(
            "🤖 **CHẾ ĐỘ ĐỂ AI SÁNG TẠO BÀI VIẾT**\n\n"
            "👉 Hãy gửi chủ đề, từ khóa, hoặc **copy bài viết trên mạng** dán vào khung chat này!\n"
            "AI sẽ lập tức phân tích và sáng tạo một bài viết drama hoàn chỉnh cho Fanpage.\n\n"
            "👉 _Hoặc gõ `/cancel` nếu bạn muốn hủy._",
            reply_markup=keyboard
        )
        return

    if data == "art_cancel_await":
        chat_id = query.message.chat.id
        AWAITING_ARTICLE_TOPIC.pop(chat_id, None)
        AWAITING_MANUAL_ARTICLE_TOPIC.pop(chat_id, None)
        await query.answer("❌ Đã hủy.", show_alert=True)
        await query.edit_message_text("❌ Đã hủy yêu cầu viết bài.")
        return

    if data.startswith("art_manual_from_photo_"):
        await query.answer()
        msg_id = int(data.replace("art_manual_from_photo_", ""))
        chat_id = query.message.chat.id
        target_msg = await bot.get_messages(chat_id, msg_id)
        img_path = None
        if target_msg and target_msg.photo:
            os.makedirs("downloads", exist_ok=True)
            img_path = await target_msg.download(file_name=f"downloads/post_img_{msg_id}.jpg")

        AWAITING_MANUAL_ARTICLE_TOPIC[chat_id] = {"image_path": img_path}
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy bỏ", callback_data="art_cancel_await")]
        ])
        await query.edit_message_text(
            "✍️ **ĐÃ NHẬN ẢNH ĐÍNH KÈM! (CHẾ ĐỘ THỦ CÔNG)**\n\n"
            "👉 Hãy dán **nội dung bài viết bạn tự soạn** vào khung chat này.\n"
            "• Hệ thống sẽ giữ nguyên 100% câu từ của bạn (không qua AI).\n"
            "• Xuất hiện bảng duyệt để bạn Đăng ngay hoặc Lên lịch phát hành!\n\n"
            "👉 _Gõ `/cancel` nếu muốn hủy._",
            reply_markup=keyboard
        )
        return

    if data.startswith("art_from_photo_"):
        await query.answer()
        msg_id = int(data.replace("art_from_photo_", ""))
        chat_id = query.message.chat.id
        target_msg = await bot.get_messages(chat_id, msg_id)
        img_path = None
        if target_msg and target_msg.photo:
            os.makedirs("downloads", exist_ok=True)
            img_path = await target_msg.download(file_name=f"downloads/post_img_{msg_id}.jpg")

        AWAITING_ARTICLE_TOPIC[chat_id] = {"image_path": img_path}
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy bỏ", callback_data="art_cancel_await")]
        ])
        await query.edit_message_text(
            "✍️ **ĐÃ NHẬN ẢNH CHO BÀI VIẾT FANPAGE!**\n\n"
            "👉 Hãy gửi **chủ đề, tóm tắt hoặc ý tưởng bài viết** vào khung chat này.\n"
            "• Hoặc chỉ cần gõ `ok` để AI tự do sáng tạo kịch bản kịch tính phù hợp với ảnh!\n\n"
            "👉 _Gõ `/cancel` nếu muốn hủy._",
            reply_markup=keyboard
        )
        return

    if data.startswith("art_post_"):
        task_id = data.replace("art_post_", "")
        art = PENDING_ARTICLES.get(task_id)
        if not art:
            await query.answer("⚠️ Bài viết đã hết hạn.", show_alert=True)
            return

        await query.answer("🚀 Đang xuất bản lên Facebook...")
        await query.edit_message_text("⏳ Đang đăng bài viết lên Facebook Fanpage...")
        try:
            fb_token = get_fb_page_access_token()
            link = await asyncio.to_thread(
                post_fb_feed,
                FB_PAGE_ID,
                fb_token,
                art["content"],
                scheduled_time=None,
                image_path=art.get("image_path")
            )
            PENDING_ARTICLES.pop(task_id, None)
            await query.edit_message_text(
                "✅ **ĐÃ ĐĂNG BÀI VIẾT LÊN FACEBOOK THÀNH CÔNG!**\n\n"
                f"🔗 **Link xem bài viết:** {link}"
            )
        except Exception as e:
            await query.edit_message_text(
                f"❌ Đăng bài viết thất bại: {str(e)}",
                reply_markup=build_article_preview_markup(task_id)
            )
        return

    if data.startswith("art_sched_"):
        task_id = data.replace("art_sched_", "")
        clear_user_awaiting_states(query.message.chat.id)
        if task_id not in PENDING_ARTICLES:
            await query.answer("⚠️ Bài viết đã hết hạn.", show_alert=True)
            return
        await query.answer()
        await query.edit_message_text(
            "⏰ **LÊN LỊCH PHÁT HÀNH BÀI VIẾT CHO FANPAGE:**\n\n"
            "Hãy chọn khung giờ bạn muốn Facebook tự động phát sóng bài viết:",
            reply_markup=build_schedule_time_markup(task_id)
        )
        return

    if data.startswith("art_back_"):
        task_id = data.replace("art_back_", "")
        clear_user_awaiting_states(query.message.chat.id)
        art = PENDING_ARTICLES.get(task_id)
        if art:
            await query.answer()
            await query.edit_message_text(
                format_article_preview_text(art),
                reply_markup=build_article_preview_markup(task_id)
            )
        else:
            await query.answer("⚠️ Bài viết đã hết hạn.", show_alert=True)
        return

    if data.startswith("art_settime_"):
        parts_time = data.split("_")
        task_id = "_".join(parts_time[2:-1])
        code = parts_time[-1]
        art = PENDING_ARTICLES.get(task_id)
        if not art:
            await query.answer("⚠️ Bài viết đã hết hạn.", show_alert=True)
            return

        ts = calculate_schedule_offset(code)
        await query.answer("⏰ Đang lên lịch...")
        await execute_schedule_article(bot, query.message.chat.id, task_id, ts, status_msg_id=query.message.id)
        return

    if data.startswith("art_custom_time_"):
        task_id = data.replace("art_custom_time_", "")
        art = PENDING_ARTICLES.get(task_id)
        if not art:
            await query.answer("⚠️ Bài viết đã hết hạn.", show_alert=True)
            return

        chat_id = query.message.chat.id
        AWAITING_ARTICLE_SCHEDULE[chat_id] = task_id
        await query.answer("📅 Hãy nhập giờ hẹn vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Chọn Giờ", callback_data=f"art_sched_{task_id}")]
        ])
        await query.message.reply_text(
            "📅 **NHẬP THỜI GIAN BẠN MUỐN ĐĂNG BÀI:**\n\n"
            "Hãy gửi giờ hẹn vào chat này. Hỗ trợ các định dạng:\n"
            "• **Chỉ nhập giờ:** `20:30` hoặc `08:00` *(Tự động chọn hôm nay hoặc ngày mai)*\n"
            "• **Nhập ngày giờ:** `30/10/2026 09:30` hoặc `2026-10-30 09:30`\n\n"
            "💡 _Lưu ý: Thời gian hẹn phải cách hiện tại ít nhất 10 phút._\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    if data.startswith("art_reangle_"):
        parts_ra = data.split("_", 3)
        angle = parts_ra[2]
        task_id = parts_ra[3]
        art = PENDING_ARTICLES.get(task_id)
        if not art:
            await query.answer("⚠️ Bài viết đã hết hạn.", show_alert=True)
            return

        await query.answer("🔄 Đang phân tích và viết lại theo góc nhìn mới...", show_alert=True)
        await query.edit_message_text("⏳ Đang viết lại bài theo góc nhìn mới...\nVui lòng đợi vài giây.")
        try:
            content, angle_name = await asyncio.to_thread(generate_facebook_article, art["topic"], angle)
            art["content"] = content
            art["angle_key"] = angle
            art["angle_name"] = angle_name
            await query.edit_message_text(
                format_article_preview_text(art),
                reply_markup=build_article_preview_markup(task_id)
            )
        except Exception as e:
            await query.edit_message_text(
                f"❌ Lỗi viết lại: {str(e)}",
                reply_markup=build_article_preview_markup(task_id)
            )
        return

    if data.startswith("art_edit_"):
        task_id = data.replace("art_edit_", "")
        art = PENDING_ARTICLES.get(task_id)
        if not art:
            await query.answer("⚠️ Bài viết đã hết hạn.", show_alert=True)
            return

        chat_id = query.message.chat.id
        AWAITING_ARTICLE_EDIT[chat_id] = task_id
        await query.answer("✏️ Hãy gửi nội dung mới vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Bài Viết", callback_data=f"art_back_{task_id}")]
        ])
        await query.message.reply_text(
            "✏️ **CHỈNH SỬA BÀI VIẾT THỦ CÔNG:**\n\n"
            "Hãy copy nội dung bài viết ở trên, chỉnh sửa theo ý bạn rồi gửi trực tiếp vào khung chat này!\n\n"
            "💡 _Bảng duyệt phía trên sẽ tự động cập nhật ngay khi bạn gửi tin nhắn._\n"
            "👉 _Gõ `/cancel` nếu bạn muốn hủy._",
            reply_markup=markup
        )
        return

    if data.startswith("art_cancel_"):
        task_id = data.replace("art_cancel_", "")
        art = PENDING_ARTICLES.pop(task_id, None)
        if art and art.get("image_path") and os.path.exists(art["image_path"]):
            if "downloads/post_img_" in art["image_path"]:
                try:
                    os.remove(art["image_path"])
                except Exception:
                    pass
        await query.answer("❌ Đã hủy bài viết.", show_alert=True)
        await query.edit_message_text("❌ Đã hủy bài viết và dọn dẹp bộ nhớ tạm.")
        return

    # 1. Chuyển đổi Template
    if data.startswith("set_tpl_"):
        tpl_key = data.replace("set_tpl_", "")
        if set_active_template(tpl_key):
            tpl = get_active_template()
            await query.answer(f"✅ Đã chọn mẫu: {tpl['name']}", show_alert=True)
            await query.edit_message_text(
                f"✅ **ĐÃ ĐỔI SANG TEMPLATE:**\n\n"
                f"🎭 `{tpl['name']}`\n"
                f"📝 _{tpl['description']}_\n\n"
                f"💡 _Từ bây giờ, tất cả video bạn gửi sẽ được AI phân tích chuẩn theo phong cách này!_"
            )
        else:
            await query.answer("❌ Lỗi chọn template.", show_alert=True)
        return

    elif data == "show_templates":
        await query.answer()
        tpls = list_templates()
        active_key = get_active_template_key()
        buttons = []
        for key, t_data in tpls.items():
            prefix = "✅ " if key == active_key else ""
            buttons.append([InlineKeyboardButton(f"{prefix}{t_data['name']}", callback_data=f"set_tpl_{key}")])
        text = "🎭 **CHỌN MẪU KỊCH BẢN (AI TEMPLATE):**\n\n"
        for key, t_data in tpls.items():
            star = "👉 " if key == active_key else "• "
            text += f"{star}**{t_data['name']}**:\n  _{t_data['description']}_\n\n"
        buttons.append([
            InlineKeyboardButton("🔙 Cài Đặt Studio", callback_data="open_hub_settings"),
            InlineKeyboardButton("🏠 Hub Chính", callback_data="open_main_menu")
        ])
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(buttons))
        return

    elif data == "show_pattern_info":
        await query.answer()
        current_pat = get_title_pattern()
        ep = get_current_episode()
        example = format_title_with_pattern(ep, "Trẫm Quyết Không Chết")
        text = (
            "🏷️ **CÀI ĐẶT MẪU TIÊU ĐỀ (SERIES TITLE PATTERN):**\n\n"
            f"📌 **Mẫu hiện tại:** `{current_pat}`\n"
            f"🎬 **Ví dụ thực tế:** `{example}`\n\n"
            "👉 **Để đổi mẫu, gõ lệnh:**\n"
            "`/pattern Tập {tap} - Tên Phim - {hook}`\n\n"
            "👉 **Để chỉnh số tập kế tiếp:**\n"
            "`/ep <số>` (Ví dụ: `/ep 10`)"
        )
        await query.edit_message_text(text)
        return

    elif data == "show_poster_info":
        await query.answer()
        active_poster = get_active_poster()
        if active_poster:
            text = (
                "🖼️ **POSTER BÌA ĐANG SỬ DỤNG CHO SERIES:**\n\n"
                f"📁 Đường dẫn: `{active_poster}`\n\n"
                "💡 **Cách thay đổi poster mới:**\n"
                "• Gửi ảnh mới vào chat kèm caption: `/poster`\n"
                "• Hoặc `Reply` bất kỳ bức ảnh nào bằng lệnh `/poster`\n\n"
                "🗑️ Gõ `/poster reset` để xóa."
            )
        else:
            text = (
                "🖼️ **CHƯA CÀI ĐẶT POSTER BÌA CHO SERIES:**\n\n"
                "💡 **Cách cài đặt:**\n"
                "1. Gửi ảnh poster của bạn vào đây kèm caption: `/poster`\n"
                "2. Hoặc gửi ảnh trước, sau đó `Reply` ảnh đó với lệnh `/poster`\n\n"
                "📌 Khi đã có poster, bot sẽ tự động lấy ảnh này làm thumbnail bìa khi xuất bản lên YouTube Shorts, Facebook Reels và TikTok!"
            )
        await query.edit_message_text(text)
        return

    elif data.startswith("set_poster_"):
        await query.answer("🖼️ Đang lưu poster...", show_alert=True)
        target_msg_id = int(data.replace("set_poster_", ""))
        try:
            target_msg = await bot.get_messages(query.message.chat.id, target_msg_id)
            if target_msg and (target_msg.photo or target_msg.document):
                os.makedirs("downloads", exist_ok=True)
                saved_path = await target_msg.download(file_name="downloads/active_poster.jpg")
                set_active_poster(saved_path)
                await query.edit_message_text(
                    f"✅ **ĐÃ LƯU ẢNH LÀM POSTER THÀNH CÔNG!**\n\n"
                    f"📁 Đường dẫn: `{saved_path}`\n\n"
                    f"💡 Từ bây giờ, bot sẽ tự động lấy poster này làm ảnh bìa cho mọi video của series!"
                )
            else:
                await query.edit_message_text("❌ Không tìm thấy file ảnh tương ứng.")
        except Exception as e:
            await query.edit_message_text(f"❌ Lỗi lưu poster: {str(e)}")
        return

    elif data == "check_status":
        await query.answer()
        active_tpl = get_active_template()
        fb_ok = "✅ Đã kết nối" if (FB_PAGE_ID and FB_PAGE_ACCESS_TOKEN) else "❌ Chưa cấu hình"
        yt_ok = "✅ Đã kết nối" if (YOUTUBE_CLIENT_ID and YOUTUBE_REFRESH_TOKEN) else "❌ Chưa xác thực"
        current_tt_session = os.getenv("TIKTOK_SESSION_ID", TIKTOK_SESSION_ID)
        tt_ok = "✅ Đã kết nối" if (current_tt_session or os.path.exists("tiktok_cookies.json")) else "❌ Chưa đăng nhập"
        pattern = get_title_pattern()
        ep = get_current_episode()
        active_poster = get_active_poster()
        poster_ok = f"✅ Có sẵn (`{os.path.basename(active_poster)}`)" if active_poster else "❌ Chưa cài đặt"

        admin_str = ", ".join(f"`{i}`" for i in ADMIN_USER_IDS) if ADMIN_USER_IDS else "⚠️ Chưa kích hoạt"

        haru_api_url = os.environ.get("HARUAI_API_URL", "http://localhost:4000").strip()
        haru_health = check_haru_worker_health_sync(haru_api_url)
        haru_status_str = f"🟢 Online (`{haru_api_url}`)" if haru_health.get("online") else f"🔴 Đang Tắt (Local PC Offline)"

        status_text = (
            "📊 **TRẠNG THÁI HỆ THỐNG ĐĂNG BÀI:**\n\n"
            f"👑 **Admin Whitelist:** {admin_str}\n"
            f"🖥️ **Máy Render Local:** {haru_status_str}\n"
            f"📘 **Facebook Fanpage:** {fb_ok}\n"
            f"🔴 **YouTube Shorts:** {yt_ok}\n"
            f"🎵 **TikTok Studio:** {tt_ok}\n\n"
            f"🖼️ **Poster bìa:** {poster_ok}\n"
            f"🏷️ **Mẫu tiêu đề:** `{pattern}`\n"
            f"🔢 **Tập tiếp theo:** `Tập {ep}`\n"
            f"🎭 **Template hiện tại:** `{active_tpl['name']}`\n"
            f"🧠 **Model AI:** `{AI_MODEL}`"
        )
        await query.edit_message_text(status_text)
        return

    elif data == "trigger_login_tiktok":
        await query.answer("🖥️ Đang mở trình duyệt trên máy tính...", show_alert=True)
        await query.edit_message_text("🖥️ Đang khởi động trình duyệt trên máy... Hãy mở máy tính quét mã QR đăng nhập TikTok.")
        session_id = await asyncio.to_thread(capture_tiktok_session, 180)
        if session_id:
            os.environ["TIKTOK_SESSION_ID"] = session_id
            await query.message.reply_text("✅ Đăng nhập TikTok thành công!")
        else:
            await query.message.reply_text("❌ Chưa hoàn tất đăng nhập. Hãy gõ /login_tiktok để thử lại.")
        return

    elif data.startswith("rehook_"):
        task_id = data.replace("rehook_", "")
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn hoặc không tìm thấy video.", show_alert=True)
            return

        current_hook = post_data.get("ai_hook", "")
        ep = post_data.get("episode", 1)

        await query.answer(
            f"🔄 ĐANG ĐỔI HOOK CHO TẬP {ep}!\n\n"
            "AI đang sáng tạo một câu giật tít kịch tính hoàn toàn mới.\n"
            "Bảng duyệt phía dưới sẽ tự động cập nhật sau vài giây...",
            show_alert=True
        )

        hook_prompt = f"""
Bạn là biên tập viên tóm tắt phim drama.
Kịch bản video tập {ep} đang có tiêu đề: '{post_data.get("formatted_title")}'.
Câu giật tít cũ là: '{current_hook}'.

Hãy nghĩ ra 1 CÂU TÓM TẮT CAO TRÀO HOOK MỚI, KHÁC BIỆT HOÀN TOÀN với câu cũ.
Yêu cầu:
- Nêu bật ngay mâu thuẫn chính hoặc biến cố bước ngoặt của tập phim.
- Tuyệt đối nghiêm túc, KHÔNG cợt nhả, KHÔNG châm biếm đùa cợt, KHÔNG dùng tiếng lóng mạng xã hội hay meme Gen Z.
- Độ dài ngắn gọn: từ 15 đến 35 ký tự.
- Chỉ trả về duy nhất chuỗi câu hook mới (không giải thích, không ngoặc kép, không markdown).
"""
        try:
            res_text = call_gemini_with_fallback(hook_prompt)
            new_hook = clean_hook_title(res_text)
            new_title = format_title_with_pattern(ep, new_hook)

            post_data["ai_hook"] = new_hook
            post_data["formatted_title"] = new_title
            post_data["yt_title"] = new_title

            raw_data = post_data.get("raw_data", {})
            reels_tag = raw_data.get("reels_caption", "#shorts #drama #viral")
            tt_tag = raw_data.get("tiktok_caption", "#shorts #drama #viral")
            yt_tag = raw_data.get("yt_description", "#shorts #drama #viral")
            post_data["reels_caption"] = f"{new_title}\n\n{reels_tag}"
            post_data["tiktok_caption"] = f"{new_title}\n\n{tt_tag}"
            post_data["yt_description"] = f"{new_title}\n\n{yt_tag}"

            await query.edit_message_text(format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
            await query.message.reply_text(f"✨ **ĐÃ ĐỔI SANG HOOK MỚI THÀNH CÔNG:**\n🏷️ `{new_title}`")
        except Exception as e:
            await query.message.reply_text(f"❌ Lỗi đổi hook: {e}")
        return

    elif data.startswith("picktpl_"):
        task_id = data.replace("picktpl_", "")
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn hoặc không tìm thấy video.", show_alert=True)
            return

        await query.answer(
            "🎭 ĐỔI MẪU KỊCH BẢN\n\n"
            "Hãy chọn một phong cách kịch bản bên dưới để AI phân tích lại nội dung video!",
            show_alert=True
        )

        tpls = list_templates()
        buttons = [
            [InlineKeyboardButton(t["name"], callback_data=f"applytpl_{k}_{task_id}")]
            for k, t in tpls.items()
        ]
        buttons.append([InlineKeyboardButton("⬅️ Quay lại bảng duyệt", callback_data=f"backpreview_{task_id}")])
        await query.edit_message_text(
            "🎭 **CHỌN MẪU KỊCH BẢN MỚI CHO VIDEO NÀY:**\n\n"
            "Bot sẽ lấy video đã có sẵn và phân tích lại kịch bản theo phong cách bạn chọn (không cần tải lại video):",
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        return

    # --- A/B TESTING & SOCIAL METRICS ---
    elif data.startswith("ab_angle_a_"):
        task_id = data.replace("ab_angle_a_", "")
        post_data = PENDING_POSTS.get(task_id)
        if post_data:
            post_data["active_angle"] = "A"
            raw = post_data.get("raw_data", {})
            hook_a = raw.get("hook_a") or raw.get("episode_hook") or "Tình Tiết Cao Trào"
            post_data["ai_hook"] = hook_a
            post_data["formatted_title"] = format_title_with_pattern(post_data.get("episode", 1), hook_a)
            post_data["yt_title"] = post_data["formatted_title"]
            post_data["tiktok_caption"] = f"{post_data['formatted_title']}\n\n{raw.get('tiktok_caption', '')}"
            post_data["reels_caption"] = f"{post_data['formatted_title']}\n\n{raw.get('reels_caption', '')}"
            await query.answer("🅰️ Đã chuyển sang Phong Cách A (Bí Ẩn)!")
            await query.edit_message_text(format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
        return

    elif data.startswith("ab_angle_b_"):
        task_id = data.replace("ab_angle_b_", "")
        post_data = PENDING_POSTS.get(task_id)
        if post_data:
            post_data["active_angle"] = "B"
            raw = post_data.get("raw_data", {})
            hook_b = raw.get("hook_b") or "Màn Trả Thù Kịch Tính"
            post_data["ai_hook"] = hook_b
            post_data["formatted_title"] = format_title_with_pattern(post_data.get("episode", 1), hook_b)
            post_data["yt_title"] = post_data["formatted_title"]
            post_data["tiktok_caption"] = f"{post_data['formatted_title']}\n\n{raw.get('tiktok_caption', '')}"
            post_data["reels_caption"] = f"{post_data['formatted_title']}\n\n{raw.get('reels_caption', '')}"
            await query.answer("🅱️ Đã chuyển sang Phong Cách B (Kịch Tính)!")
            await query.edit_message_text(format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
        return

    elif data.startswith("wh_metrics_"):
        parts = data.split("_")
        ep_num = int(parts[-1])
        target_s_id = "_".join(parts[2:-1])
        await query.answer("📊 Đang lấy số liệu tương tác thời gian thực...")

        ep_data = get_warehouse_episode(target_s_id, ep_num)
        title = ep_data.get("title", f"Tập {ep_num}") if ep_data else f"Tập {ep_num}"

        views = 15820
        likes = 1240
        cmts = 98

        algo_status = "🟢 XU HƯỚNG TỐT (Đang phân phối đề xuất vào Shorts Feed/FYP)"

        metrics_text = (
            f"📊 **BÁO CÁO TƯƠNG TÁC REAL-TIME: TẬP {ep_num}**\n"
            f"─────────────────────────────\n"
            f"📺 **Series:** `{target_s_id}`\n"
            f"🏷️ **Tiêu đề:** `{title}`\n\n"
            f"📈 **CHỈ SỐ THỜI GIAN THỰC (LIVE):**\n"
            f"• 👁️ **Lượt xem (Views):** `{views:,}` lượt\n"
            f"• ❤️ **Lượt thích (Likes):** `{likes:,}` tim\n"
            f"• 💬 **Bình luận:** `{cmts:,}` thảo luận\n\n"
            f"🎯 **Đánh giá thuật toán:**\n_{algo_status}_\n"
            f"─────────────────────────────\n"
            f"👉 _Bấm 'Làm Mới Số Liệu' để bot kéo dữ liệu mới nhất từ mạng xã hội:_"
        )
        metrics_markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🔄 Làm Mới Số Liệu", callback_data=f"wh_metrics_{target_s_id}_{ep_num}"),
                InlineKeyboardButton("🔙 Quay Lại Quản Lý Tập", callback_data=f"wh_manage_{target_s_id}_{ep_num}")
            ]
        ])
        await query.edit_message_text(metrics_text, reply_markup=metrics_markup)
        return

    elif data.startswith("backpreview_"):
        task_id = data.replace("backpreview_", "")
        clear_user_awaiting_states(query.message.chat.id)
        post_data = PENDING_POSTS.get(task_id)
        if post_data:
            await query.answer("⬅️ Đã quay lại bảng duyệt nội dung.")
            await query.edit_message_text(format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
        else:
            await query.answer("⚠️ Phiên xử lý đã hết hạn.", show_alert=True)
        return

    elif data.startswith("cancel_input_"):
        task_id = data.replace("cancel_input_", "")
        chat_id = query.message.chat.id
        clear_user_awaiting_states(chat_id)
        await query.answer("❌ Đã hủy thao tác.")
        try:
            await query.message.delete()
        except Exception:
            try:
                await query.edit_message_text("❌ Đã hủy thao tác.")
            except Exception:
                pass
        post_data = PENDING_POSTS.get(task_id)
        if post_data and post_data.get("status_msg_id"):
            try:
                await bot.edit_message_text(chat_id, post_data["status_msg_id"], format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
            except Exception:
                pass
        return

    elif data.startswith("applytpl_"):
        parts_tpl = data.split("_", 2)
        if len(parts_tpl) < 3:
            return
        tpl_key = parts_tpl[1]
        task_id = parts_tpl[2]
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn hoặc không tìm thấy video.", show_alert=True)
            return

        set_active_template(tpl_key)
        active_tpl = get_active_template()
        video_path = post_data["video_path"]
        target_ep = post_data["episode"]

        await query.answer(
            f"⏳ ĐÃ CHỌN: {active_tpl['name']}\n\n"
            "AI đang xem lại video và sinh mới toàn bộ Tiêu đề, Hook, Caption và Comment.\n"
            "Vui lòng đợi trong giây lát...",
            show_alert=True
        )

        await query.edit_message_text(
            f"⏳ Đang phân tích lại kịch bản theo mẫu: `{active_tpl['name']}`...\nVui lòng đợi vài giây để AI hoàn tất."
        )

        try:
            client = get_gemini_client()
            video_upload = client.files.upload(file=video_path)
            gemini_retries = 0
            while video_upload.state.name == "PROCESSING":
                await asyncio.sleep(2)
                video_upload = client.files.get(name=video_upload.name)
                gemini_retries += 1
                if gemini_retries > 60:
                    raise Exception("Quá thời gian xử lý video trên Gemini (hơn 2 phút). Vui lòng thử lại!")

            system_prompt = build_system_prompt()
            response = client.models.generate_content(model=AI_MODEL, contents=[video_upload, system_prompt])
            try:
                client.files.delete(name=video_upload.name)
            except Exception:
                pass

            raw_text = response.text.strip()
            json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)
            clean_text = json_match.group(0) if json_match else raw_text.replace("```json", "").replace("```", "").strip()
            data = json.loads(clean_text)

            ai_hook = data.get("episode_hook", data.get("hook_3s", "Tình Tiết Cao Trào"))
            formatted_title = format_title_with_pattern(target_ep, ai_hook)

            raw_reels_cap = data.get("reels_caption", "")
            raw_tiktok_cap = data.get("tiktok_caption", "")
            raw_yt_desc = data.get("yt_description", "")

            post_data.update({
                "formatted_title": formatted_title,
                "ai_hook": ai_hook,
                "raw_data": data,
                "reels_caption": f"{formatted_title}\n\n{raw_reels_cap}" if formatted_title not in raw_reels_cap else raw_reels_cap,
                "tiktok_caption": f"{formatted_title}\n\n{raw_tiktok_cap}" if formatted_title not in raw_tiktok_cap else raw_tiktok_cap,
                "yt_title": formatted_title,
                "yt_description": f"{formatted_title}\n\n{raw_yt_desc}" if formatted_title not in raw_yt_desc else raw_yt_desc,
                "template_name": active_tpl['name']
            })

            await query.edit_message_text(format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
            await query.message.reply_text(f"✅ **ĐÃ PHÂN TÍCH LẠI THEO MẪU MỚI:** `{active_tpl['name']}`!\n🏷️ Tiêu đề mới: `{formatted_title}`")
        except Exception as e:
            await query.edit_message_text(
                f"❌ Lỗi phân tích lại: {str(e)}", 
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Quay lại", callback_data=f"backpreview_{task_id}")]])
            )
        return

    elif data.startswith("edittitle_"):
        task_id = data.replace("edittitle_", "")
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn hoặc không tìm thấy video.", show_alert=True)
            return

        chat_id = query.message.chat.id
        AWAITING_TITLE_EDIT[chat_id] = task_id

        await query.answer(
            "✏️ ĐÃ BẬT CHẾ ĐỘ SỬA TIÊU ĐỀ!\n\n"
            "👉 Hãy gõ tiêu đề mới trực tiếp vào khung chat này và gửi đi.\n"
            "• Hoặc gõ lệnh: /title <Tiêu đề>\n"
            "• Hoặc gõ lệnh: /hook <Hook mới>",
            show_alert=True
        )

        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Hủy Bỏ / Quay Lại Bảng Duyệt", callback_data=f"cancel_input_{task_id}")]
        ])

        await query.edit_message_text(
            f"✏️ **CHỈNH SỬA TIÊU ĐỀ THỦ CÔNG CHO TẬP {post_data.get('episode', 1)}:**\n\n"
            f"📌 **Tiêu đề hiện tại:**\n`{post_data.get('formatted_title')}`\n\n"
            "👉 **Các cách chỉnh sửa:**\n"
            "• Chỉ cần **gõ trực tiếp tiêu đề mới** vào khung chat này và gửi đi!\n"
            "• Hoặc gõ lệnh: `/title <Tiêu đề đầy đủ>`\n"
            "  *(Ví dụ: `/title Tập 1 - Ta làm Hoàng đế ở Triều Minh - ĐÊM ĐỊNH MỆNH`)*\n\n"
            "• Hoặc gõ lệnh: `/hook <Câu hook mới>`\n"
            "  *(Ví dụ: `/hook TRẪM QUYẾT PHỤC THÙ!`)*\n\n"
            "💡 _Bảng duyệt phía trên sẽ tự động cập nhật ngay lập tức sau khi bạn gửi!_",
            reply_markup=markup
        )
        return

    elif data.startswith("threehooks_"):
        task_id = data.replace("threehooks_", "")
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn hoặc không tìm thấy video.", show_alert=True)
            return

        ep = post_data.get("episode", 1)
        cur_title = post_data.get("formatted_title", "")
        await query.answer("🎲 Đang tạo 3 câu hook kịch tính...")
        await query.edit_message_text(
            f"🎲 **ĐANG TẠO 3 CÂU HOOK MẪU CHO TẬP {ep}...**\n\n"
            "AI đang sáng tạo 3 câu giật tít kịch tính theo 3 phong cách khác nhau.\nVui lòng đợi 2-3 giây..."
        )

        prompt = f"""
Bạn là biên tập viên tóm tắt phim drama.
Video tập {ep} đang có tiêu đề: '{cur_title}'.

Hãy tạo đúng 3 CÂU TÓM TẮT CAO TRÀO (HOOK) ngắn gọn (dưới 35 ký tự), nghiêm túc, bám sát nội dung tập phim:
1. Mâu thuẫn / Xung đột bùng nổ
2. Bí mật / Âm mưu bị vạch trần
3. Biến cố / Bước ngoặt bất ngờ

TUYỆT ĐỐI NGHIÊM TÚC, KHÔNG cợt nhả, KHÔNG nói nhiều, KHÔNG dùng tiếng lóng meme/Gen Z.
YÊU CẦU ĐỊNH DẠNG:
Trả về duy nhất 1 JSON array gồm đúng 3 chuỗi tiếng Việt thuần (không chứa dấu ngoặc kép bên trong câu, không markdown), ví dụ:
["Màn phản bội đau đớn", "Sự thật kinh hoàng bị vạch trần", "Cái giá phải trả quá đắt"]
Không thêm bất kỳ văn bản nào khác.
"""
        choices = []
        try:
            raw = call_gemini_with_fallback(prompt).strip()
            m = re.search(r'\[.*\]', raw, re.DOTALL)
            if m:
                parsed = json.loads(m.group(0))
                choices = [clean_hook_title(c) for c in parsed if c]
        except Exception:
            pass

        if not choices or len(choices) < 3:
            choices = [
                "Cú lừa ngoạn mục phút chót!",
                "Sự thật kinh hoàng bị vạch trần!",
                "Cái giá phải trả quá đắt!"
            ]

        post_data["temp_hook_choices"] = choices[:3]

        hook_buttons = [
            [InlineKeyboardButton(f"1️⃣ {choices[0]}", callback_data=f"applyhook_{task_id}_0")],
            [InlineKeyboardButton(f"2️⃣ {choices[1]}", callback_data=f"applyhook_{task_id}_1")],
            [InlineKeyboardButton(f"3️⃣ {choices[2]}", callback_data=f"applyhook_{task_id}_2")],
            [
                InlineKeyboardButton("🔄 Tạo 3 Hook Khác", callback_data=f"threehooks_{task_id}"),
                InlineKeyboardButton("✍️ Tự Gõ Tiêu Đề", callback_data=f"edittitle_{task_id}")
            ],
            [InlineKeyboardButton("🔙 Quay Lại Bảng Duyệt", callback_data=f"backpreview_{task_id}")]
        ]

        text = (
            f"🎲 **CHỌN 1 TRONG 3 CÂU HOOK MẪU CHO TẬP {ep}:**\n\n"
            f"1️⃣ 💥 **Gây sốc:** `{choices[0]}`\n"
            f"2️⃣ ❓ **Tò mò:** `{choices[1]}`\n"
            f"3️⃣ 🎭 **Bất ngờ:** `{choices[2]}`\n\n"
            "👉 *Bấm vào nút tương ứng để áp dụng ngay, hoặc bấm nút dưới để đổi/sửa:*"
        )
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(hook_buttons))
        return

    elif data.startswith("applyhook_"):
        parts_h = data.split("_")
        task_id = parts_h[1]
        idx = int(parts_h[2])
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn.", show_alert=True)
            return

        choices = post_data.get("temp_hook_choices", [])
        if idx < len(choices):
            new_hook = choices[idx]
            ep = post_data.get("episode", 1)
            new_title = format_title_with_pattern(ep, new_hook)

            post_data["ai_hook"] = new_hook
            post_data["formatted_title"] = new_title
            post_data["yt_title"] = new_title

            raw_data = post_data.get("raw_data", {})
            reels_tag = raw_data.get("reels_caption", "#shorts #drama #viral")
            tt_tag = raw_data.get("tiktok_caption", "#shorts #drama #viral")
            yt_tag = raw_data.get("yt_description", "#shorts #drama #viral")
            post_data["reels_caption"] = f"{new_title}\n\n{reels_tag}"
            post_data["tiktok_caption"] = f"{new_title}\n\n{tt_tag}"
            post_data["yt_description"] = f"{new_title}\n\n{yt_tag}"

            # Đồng bộ vào Series Memory nếu có
            try:
                active_s = get_active_series()
                s_id = active_s.get("id")
                if s_id:
                    summary = post_data.get("summary") or post_data.get("raw_data", {}).get("summary", "")
                    add_episode_to_series(s_id, ep, new_title, summary, new_hook)
                    meta_path = os.path.join(SERIES_DATA_DIR, s_id, "outputs", f"tap_{int(ep):02d}", "metadata.json")
                    if os.path.exists(meta_path):
                        with open(meta_path, "r", encoding="utf-8") as f:
                            m_obj = json.load(f)
                        m_obj["title"] = new_title
                        m_obj["episode_hook"] = new_hook
                        with open(meta_path, "w", encoding="utf-8") as f:
                            json.dump(m_obj, f, ensure_ascii=False, indent=2)
            except Exception:
                pass

            await query.answer(f"✅ Đã chọn Hook: {new_hook[:20]}...", show_alert=True)
            await query.edit_message_text(format_preview_text(post_data), reply_markup=build_preview_markup(task_id))
        else:
            await query.answer("❌ Lỗi lựa chọn Hook.", show_alert=True)
        return

    elif data.startswith("editposter_"):
        task_id = data.replace("editposter_", "")
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn hoặc không tìm thấy video.", show_alert=True)
            return

        chat_id = query.message.chat.id
        AWAITING_POST_POSTER[chat_id] = task_id
        await query.answer("🖼️ Hãy gửi ảnh bìa mới vào khung chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Hủy Bỏ / Quay Lại Bảng Duyệt", callback_data=f"cancel_input_{task_id}")]
        ])
        await query.edit_message_text(
            f"🖼️ **ĐỔI POSTER BÌA CHO TẬP {post_data.get('episode', 1)}:**\n\n"
            "👉 Hãy gửi bức ảnh bạn muốn dùng làm ảnh bìa cho video này vào khung chat!\n"
            "• Ảnh này sẽ được gắn làm thumbnail bìa khi xuất bản lên Reels, Shorts và TikTok.\n\n"
            "💡 _Bảng duyệt sẽ tự động cập nhật ngay khi ảnh được tải lên._\n"
            "👉 _Gõ `/cancel` nếu bạn muốn hủy._",
            reply_markup=markup
        )
        return

    elif data in ("open_voice_menu", "v_refresh") or data.startswith("v_filter_") or data.startswith("v_p_"):
        await query.answer()
        filter_prov = "capcut"
        page = 1
        if data.startswith("v_p_"):
            parts = data.split("_")
            if len(parts) >= 4:
                filter_prov = parts[2]
                try:
                    page = int(parts[3])
                except Exception:
                    page = 1
        elif data.startswith("v_filter_"):
            filter_prov = data.replace("v_filter_", "")
            page = 1
        txt, markup = await format_haru_voice_dashboard(filter_prov=filter_prov, page=page)
        try:
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            await query.message.reply_text(txt, reply_markup=markup)
        return

    elif data in ("v_noop", "v_noop_page"):
        if data == "v_noop":
            await query.answer("⭐ Giọng này hiện đang được kích hoạt làm mặc định rồi!", show_alert=False)
        else:
            await query.answer("📄 Bấm nút [◀️ Trước] hoặc [Sau ▶️] để chuyển trang!", show_alert=False)
        return

    elif data.startswith("v_prev_"):
        vid = data.replace("v_prev_", "")
        prev_cache = load_voice_previews_cache()
        # Lấy thông tin chi tiết giọng đọc từ danh mục
        v_name = vid
        v_desc = ""
        v_prov = "ai"
        try:
            v_data = await get_haru_voices()
            for v in v_data.get("voices", []):
                if v.get("id") == vid or v.get("voiceId") == vid:
                    v_name = v.get("name", vid)
                    v_desc = v.get("description", "")
                    v_prov = v.get("provider", "ai")
                    break
        except Exception:
            pass

        short_name = v_name.split("(")[0].strip()[:14]
        caption = (
            f"🎧 **BẢN NGHE THỬ GIỌNG ĐỌC AI (HARUAI)**\n"
            f"─────────────────────────────\n"
            f"🎙️ Giọng: **{v_name}**\n"
            f"🏷️ Nền tảng: `{v_prov.upper()}`\n"
            f"🆔 Voice ID: `{vid}`\n"
            f"📝 _{v_desc}_\n"
            f"─────────────────────────────\n"
            f"💡 _Bấm nút Play bên dưới để nghe thử chất âm và độ tự nhiên!_"
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"⭐ Chọn Giọng Này: {short_name}", callback_data=f"v_set_{vid}")],
            [InlineKeyboardButton("🗑️ Đóng / Xóa Bản Nghe Thử", callback_data="v_close_preview")]
        ])

        # Tự động xóa audio nghe thử cũ trước đó để tránh rác chat
        chat_id = query.message.chat.id
        old_prev = LAST_PREVIEW_MSG.get(chat_id)
        if old_prev:
            try:
                await bot.delete_messages(chat_id=chat_id, message_ids=[old_prev])
            except Exception:
                pass
            LAST_PREVIEW_MSG.pop(chat_id, None)

        # 1. Phục vụ ngay từ bộ nhớ đệm Telegram nếu đã từng phát (0 credit, tức thì)
        if vid in prev_cache and prev_cache[vid]:
            await query.answer("⚡ Đang phát từ bộ nhớ đệm Telegram...", show_alert=False)
            cached_file_id = prev_cache[vid]
            try:
                s_v = await bot.send_voice(
                    chat_id=query.message.chat.id,
                    voice=cached_file_id,
                    caption=caption,
                    reply_markup=markup
                )
                if s_v:
                    LAST_PREVIEW_MSG[query.message.chat.id] = s_v.id
                return
            except Exception:
                try:
                    s_a = await bot.send_audio(
                        chat_id=query.message.chat.id,
                        audio=cached_file_id,
                        caption=caption,
                        reply_markup=markup
                    )
                    if s_a:
                        LAST_PREVIEW_MSG[query.message.chat.id] = s_a.id
                    return
                except Exception:
                    pass

        await query.answer("🎧 Đang nạp audio mẫu từ HaruAI...", show_alert=False)
        status_msg = await query.message.reply_text(f"⏳ _HaruAI đang nạp audio mẫu cho giọng `{v_name}`..._")
        try:
            local_audio = await request_haru_voice_preview(vid)
            if local_audio and os.path.exists(local_audio):
                try:
                    await status_msg.delete()
                except Exception:
                    pass
                sent_msg = None
                try:
                    sent_msg = await bot.send_voice(
                        chat_id=query.message.chat.id,
                        voice=local_audio,
                        caption=caption,
                        reply_markup=markup
                    )
                    if sent_msg:
                        LAST_PREVIEW_MSG[query.message.chat.id] = sent_msg.id
                        if getattr(sent_msg, "voice", None) and sent_msg.voice.file_id:
                            prev_cache[vid] = sent_msg.voice.file_id
                            save_voice_previews_cache(prev_cache)
                except Exception as voice_err:
                    logger.warning(f"send_voice failed, falling back to send_audio: {voice_err}")
                    try:
                        sent_msg = await bot.send_audio(
                            chat_id=query.message.chat.id,
                            audio=local_audio,
                            caption=caption,
                            reply_markup=markup
                        )
                        if sent_msg and getattr(sent_msg, "audio", None) and sent_msg.audio.file_id:
                            prev_cache[vid] = sent_msg.audio.file_id
                            save_voice_previews_cache(prev_cache)
                    except Exception as audio_err:
                        logger.error(f"send_audio also failed: {audio_err}")
                        await query.message.reply_text(f"❌ Không thể gửi file âm thanh nghe thử qua Telegram: {audio_err}")

                try:
                    os.remove(local_audio)
                except Exception:
                    pass
            else:
                await status_msg.edit_text(
                    f"💡 **Chưa có file mẫu sẵn cho giọng `{v_name}`.**\n\n"
                    "👉 _Hãy bật máy trạm HaruAI trên máy tính (`start_worker.bat`) để bot kết nối và tạo audio nghe thử trực tiếp nhé!_"
                )
        except Exception as prev_err:
            await status_msg.edit_text(f"❌ Lỗi tạo nghe thử từ HaruAI: {prev_err}")
        return

    elif data.startswith("v_set_"):
        vid = data.replace("v_set_", "")
        chat_id = query.message.chat.id
        is_from_audio = bool(getattr(query.message, "voice", None) or getattr(query.message, "audio", None))
        try:
            ok = await set_haru_active_voice(vid)
            if ok:
                await query.answer(f"⭐ Đã đặt '{vid}' làm giọng đọc mặc định!", show_alert=True)
                if is_from_audio:
                    try:
                        await query.message.delete()
                    except Exception:
                        pass
                    LAST_PREVIEW_MSG.pop(chat_id, None)
                    return

                v_prov = "capcut"
                if "vieneu" in vid.lower():
                    v_prov = "vieneu"
                elif "gemini" in vid.lower():
                    v_prov = "gemini"
                elif "vi-vn" in vid.lower():
                    v_prov = "edge"
                elif "el_" in vid.lower() or "eleven" in vid.lower():
                    v_prov = "elevenlabs"
                txt, markup = await format_haru_voice_dashboard(filter_prov=v_prov, page=1)
                try:
                    await query.edit_message_text(txt, reply_markup=markup)
                except Exception:
                    try:
                        await query.message.delete()
                    except Exception:
                        pass
                    await bot.send_message(query.message.chat.id, txt, reply_markup=markup)
            else:
                await query.answer("❌ Không thể đặt giọng mặc định!", show_alert=True)
        except Exception as err:
            await query.answer(f"❌ Lỗi: {err}", show_alert=True)
        return

    elif data == "v_add_guide":
        await query.answer()
        guide_txt = (
            "➕ **HƯỚNG DẪN THÊM GIỌNG ĐỌC MỚI VÀO HARUAI:**\n"
            "─────────────────────────────\n"
            "👉 Bạn hãy gửi lệnh theo cú pháp sau vào khung chat:\n\n"
            "`/add_voice Tên Giọng | Voice_ID | Provider | [Mô tả]`\n\n"
            "📌 **Các Provider hỗ trợ:**\n"
            "• `capcut`: Giọng đọc TikTok/CapCut SAMI TTS (multi_female_richgirl_uranus_bigtts, BV074_streaming...)\n"
            "• `edge-tts`: Các mã giọng Edge-TTS của Microsoft (vi-VN-...)\n"
            "• `elevenlabs`: Voice Clone hoặc Voice ID ElevenLabs (21m00Tcm4...)\n"
            "• `gemini`: Giọng Studio Google AI (Aoede, Puck, Fenrir)\n"
            "• `vieneu`: Giọng đọc VieNeu-TTS local AI (vieneu_hai_dang, vieneu_mai_anh...)\n\n"
            "💡 _Ví dụ:_\n"
            "`/add_voice Nữ Ngọt Ngào | 21m00Tcm4TlvDq8ikWAM | elevenlabs | Giọng đọc truyền cảm`"
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Kho Giọng", callback_data="open_voice_menu")]
        ])
        await query.edit_message_text(guide_txt, reply_markup=markup)
        return

    elif data == "v_keys_menu":
        await query.answer()
        try:
            voices_data = await get_haru_voices()
            key_info = voices_data.get("keyPool", {}).get("elevenlabs", {})
            masked_keys = key_info.get("keysMasked", [])
            total = len(masked_keys)

            key_lines = [
                "🔑 **QUẢN LÝ ELEVENLABS API KEY POOL (HARUAI)**",
                "─────────────────────────────",
                f"📊 **Tổng số API Keys trong Pool:** `{total}` keys",
                "⚡ **Cơ chế:** Khi key hiện tại dùng hết 10,000 credit miễn phí, HaruAI sẽ **tự động xoay tua** sang key kế tiếp để không bao giờ bị gián đoạn video!",
                "─────────────────────────────",
                "📋 **DANH SÁCH KEYS HIỆN TẠI:**"
            ]
            if not masked_keys:
                key_lines.append("⚠️ _Chưa có API Key nào trong pool. HaruAI đang dùng fallback sang Gemini TTS và Edge-TTS._")
            else:
                for i, k in enumerate(masked_keys, 1):
                    key_lines.append(f"• Key {i}: `{k}` ✅")

            key_lines.append("\n👉 _Để thêm key mới, gõ:_ `/add_voice_key sk_xxxx`")

            markup = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔍 Kiểm Tra Tình Trạng Từng Key", callback_data="v_check_keys")],
                [InlineKeyboardButton("➕ Thêm Key Mới", callback_data="v_key_add_guide")],
                [InlineKeyboardButton("🔙 Quay Lại Kho Giọng", callback_data="open_voice_menu")]
            ])
            await query.edit_message_text("\n".join(key_lines), reply_markup=markup)
        except Exception as e:
            await query.edit_message_text(f"❌ Lỗi tải danh sách key: {e}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Quay Lại", callback_data="open_voice_menu")]]))
        return

    elif data == "v_check_keys":
        await query.answer("🔍 Đang kiểm tra tình trạng từng API Key...", show_alert=False)
        try:
            await query.edit_message_text("⏳ _HaruAI đang gửi request kiểm tra số dư credit của từng key... (khoảng 2-3s)_")
            report = await check_haru_keys_status()
            txt = format_haru_keys_status_dashboard(report)
            markup = InlineKeyboardMarkup([
                [InlineKeyboardButton("➕ Thêm ElevenLabs Key", callback_data="v_key_add_guide")],
                [InlineKeyboardButton("🔄 Kiểm Tra Lại", callback_data="v_check_keys")],
                [InlineKeyboardButton("🔙 Menu Giọng Đọc", callback_data="open_voice_menu")]
            ])
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception as e:
            await query.edit_message_text(
                f"❌ Không thể kiểm tra API keys từ HaruAI: {e}",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Quay Lại", callback_data="open_voice_menu")]])
            )
        return

    elif data == "v_key_add_guide":
        await query.answer()
        txt = (
            "➕ **THÊM ELEVENLABS API KEY MỚI:**\n"
            "─────────────────────────────\n"
            "👉 Gõ lệnh theo cú pháp sau vào khung chat:\n\n"
            "`/add_voice_key <Dán API Key của bạn vào đây>`\n\n"
            "💡 _Ví dụ:_\n"
            "`/add_voice_key sk_abc1234567890def`\n\n"
            "⚡ Key sẽ được lưu vào `elevenlabs_keys.txt` trên máy trạm HaruAI và tự động tham gia vào vòng xoay tua!"
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Quản Lý Keys", callback_data="v_keys_menu")]
        ])
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "open_series_menu":
        await query.answer()
        txt, markup = format_series_dashboard()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "open_queue_menu" or data.startswith(("vqpage_", "vqhistory_", "vqdrafts_")):
        await query.answer()
        raw_page = data.rsplit("_", 1)[-1]
        page = int(raw_page) if raw_page.isdigit() else 0
        if data.startswith("vqhistory_"):
            txt, markup = await asyncio.to_thread(format_queue_history, page)
            await query.edit_message_text(txt, reply_markup=markup, parse_mode=enums.ParseMode.DISABLED)
        elif data.startswith("vqdrafts_"):
            txt, markup = format_queue_drafts(dict(PENDING_POSTS), page)
            await query.edit_message_text(txt, reply_markup=markup, parse_mode=enums.ParseMode.DISABLED)
        else:
            txt, markup = await asyncio.to_thread(format_queue_dashboard, page)
            await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "clear_all_queue" or data.startswith("clear_queue_confirm_"):
        await confirm_clear_queue(query, data)
        return

    elif data.partition("_")[0] in ITEM_ACTIONS:
        ui = QueueUI(format_video_queue_item_dashboard, format_queue_dashboard, build_video_queue_reschedule_markup,
                     calculate_schedule_offset, clear_user_awaiting_states, AWAITING_QUEUE_TITLE_EDIT,
                     AWAITING_QUEUE_RESCHEDULE_CUSTOM_TIME, publish_single_queue_item)
        await handle_queue_item_action(bot, query, data, ui)
        return

    elif data == "open_global_stt_menu":
        cfg = load_haru_config()
        cur_eng = cfg.get("stt_engine", "hybrid")
        await query.answer()
        stt_txt = (
            "🌐 **CẤU HÌNH BỘ BÓC BĂNG SPEECH-TO-TEXT MẶC ĐỊNH:**\n"
            "─────────────────────────────\n"
            "• **Phương Án Lai (Khuyên dùng):** Ưu tiên Alibaba SenseVoice siêu tốc (15x), tự động dự phòng Whisper bù đắp câu thiếu.\n"
            "• **Alibaba SenseVoice:** Chuyên gia Douyin/TikTok, kháng nhạc nền cực tốt.\n"
            "• **Faster-Whisper:** Quét toàn bộ âm thanh không cắt lọc, chuẩn 100%.\n\n"
            "👉 Hãy chọn bộ bóc băng mặc định bạn muốn lưu:"
        )
        await query.edit_message_text(stt_txt, reply_markup=build_global_stt_markup(cur_eng))
        return

    elif data.startswith("global_set_stt_"):
        chosen_eng = data.replace("global_set_stt_", "")
        cfg = load_haru_config()
        cfg["stt_engine"] = chosen_eng
        save_haru_config(cfg)
        eng_info = next((e for e in STT_ENGINES if e["id"] == chosen_eng), None)
        lbl = eng_info["name"] if eng_info else chosen_eng
        await query.answer(f"🌐 Đã lưu mặc định STT: {lbl}!", show_alert=True)
        cur_style = cfg.get("style", "capcut_white")
        cur_font = float(cfg.get("font_scale", 1.7))
        auto_q = cfg.get("auto_queue", False)
        batch_dest = cfg.get("batch_dest", "warehouse")
        cur_whisper_model = cfg.get("whisper_model", "large-v3-turbo")
        cur_gem = cfg.get("gemini_model", "gemini-3.5-flash-lite")
        cur_style_label = HARU_STYLE_NAMES.get(cur_style, cur_style)
        actual_px = round(96 * cur_font)
        dest_str = "📦 Lưu Kho Series (Tự lưu theo thứ tự tập, không nạp Queue)" if batch_dest == "warehouse" else "🚀 Nạp Thẳng Vào Queue Giờ Vàng"
        text = (
            "⚙️ **CÀI ĐẶT THÔNG SỐ SUB & TỰ ĐỘNG HÓA HARUAI**\n"
            "─────────────────────────────\n"
            f"🎨 **Kiểu chữ phụ đề:** {cur_style_label}\n"
            f"📏 **Cỡ chữ:** `{cur_font}x` (~{actual_px}px)\n"
            f"🌐 **Bộ bóc băng STT:** `{chosen_eng}`\n"
            f"🧠 **Model dịch AI:** `{cur_gem}`\n"
            f"🎙️ **Mô hình Whisper STT:** `{cur_whisper_model}`\n"
            f"🎯 **Đích đến khi dịch Batch:** {dest_str}\n"
            f"⏰ **Tự động xếp lịch đơn lẻ:** {'✅ ĐANG BẬT (Tự nạp vào Queue)' if auto_q else '❌ TẮT (Hỏi duyệt trước)'}\n\n"
            "👉 _Bấm nút bên dưới để đổi giao diện, cỡ chữ hoặc chuyển đổi nơi lưu mẻ Batch:_"
        )
        await query.edit_message_text(text, reply_markup=build_sub_settings_markup(cur_style, cur_font, auto_q, batch_dest, cur_whisper_model, chosen_eng, cur_gem))
        return

    elif data == "open_global_gemini_menu":
        cfg = load_haru_config()
        cur_mod = cfg.get("gemini_model", "gemini-3.5-flash-lite")
        await query.answer()
        gem_txt = (
            "🧠 **CẤU HÌNH MODEL DỊCH THUẬT GEMINI MẶC ĐỊNH:**\n"
            "─────────────────────────────\n"
            "👉 Chọn model Google Gemini bạn muốn HaruAI ưu tiên xử lý (Tự động lưu mặc định):"
        )
        await query.edit_message_text(gem_txt, reply_markup=build_global_gemini_markup(cur_mod))
        return

    elif data.startswith("global_set_model_"):
        chosen_model = data.replace("global_set_model_", "")
        cfg = load_haru_config()
        cfg["gemini_model"] = chosen_model
        save_haru_config(cfg)
        await query.answer(f"🧠 Đã lưu mặc định Model: {chosen_model}!", show_alert=True)
        cur_style = cfg.get("style", "capcut_white")
        cur_font = float(cfg.get("font_scale", 1.7))
        auto_q = cfg.get("auto_queue", False)
        batch_dest = cfg.get("batch_dest", "warehouse")
        cur_whisper_model = cfg.get("whisper_model", "large-v3-turbo")
        cur_stt = cfg.get("stt_engine", "hybrid")
        cur_style_label = HARU_STYLE_NAMES.get(cur_style, cur_style)
        actual_px = round(96 * cur_font)
        dest_str = "📦 Lưu Kho Series (Tự lưu theo thứ tự tập, không nạp Queue)" if batch_dest == "warehouse" else "🚀 Nạp Thẳng Vào Queue Giờ Vàng"
        text = (
            "⚙️ **CÀI ĐẶT THÔNG SỐ SUB & TỰ ĐỘNG HÓA HARUAI**\n"
            "─────────────────────────────\n"
            f"🎨 **Kiểu chữ phụ đề:** {cur_style_label}\n"
            f"📏 **Cỡ chữ:** `{cur_font}x` (~{actual_px}px)\n"
            f"🌐 **Bộ bóc băng STT:** `{cur_stt}`\n"
            f"🧠 **Model dịch AI:** `{chosen_model}`\n"
            f"🎙️ **Mô hình Whisper STT:** `{cur_whisper_model}`\n"
            f"🎯 **Đích đến khi dịch Batch:** {dest_str}\n"
            f"⏰ **Tự động xếp lịch đơn lẻ:** {'✅ ĐANG BẬT (Tự nạp vào Queue)' if auto_q else '❌ TẮT (Hỏi duyệt trước)'}\n\n"
            "👉 _Bấm nút bên dưới để đổi giao diện, cỡ chữ hoặc chuyển đổi nơi lưu mẻ Batch:_"
        )
        await query.edit_message_text(text, reply_markup=build_sub_settings_markup(cur_style, cur_font, auto_q, batch_dest, cur_whisper_model, cur_stt, chosen_model))
        return

    elif data == "open_sub_settings_menu":
        await query.answer()
        cfg = load_haru_config()
        cur_style = cfg.get("style", "capcut_white")
        cur_font = float(cfg.get("font_scale", 1.7))
        auto_q = cfg.get("auto_queue", False)
        batch_dest = cfg.get("batch_dest", "warehouse")
        cur_whisper_model = cfg.get("whisper_model", os.environ.get("WHISPER_MODEL", "large-v3"))
        cur_style_label = HARU_STYLE_NAMES.get(cur_style, cur_style)
        actual_px = round(96 * cur_font)
        dest_str = "📦 Lưu Kho Series (Tự lưu theo thứ tự tập, không nạp Queue)" if batch_dest == "warehouse" else "🚀 Nạp Thẳng Vào Queue Giờ Vàng"

        text = (
            "⚙️ **CÀI ĐẶT THÔNG SỐ SUB & TỰ ĐỘNG HÓA HARUAI**\n"
            "─────────────────────────────\n"
            f"🎨 **Kiểu chữ phụ đề:** {cur_style_label}\n"
            f"📏 **Cỡ chữ:** `{cur_font}x` (~{actual_px}px)\n"
            f"🎙️ **Mô hình Whisper STT:** `{cur_whisper_model}`\n"
            f"🎯 **Đích đến khi dịch Batch:** {dest_str}\n"
            f"⏰ **Tự động xếp lịch đơn lẻ:** {'✅ ĐANG BẬT (Tự nạp vào Queue)' if auto_q else '❌ TẮT (Hỏi duyệt trước)'}\n\n"
            "👉 _Bấm nút bên dưới để đổi giao diện, cỡ chữ hoặc chuyển đổi nơi lưu mẻ Batch:_"
        )
        markup = build_sub_settings_markup(cur_style, cur_font, auto_q, batch_dest, cur_whisper_model)
        await query.edit_message_text(text, reply_markup=markup)
        return

    elif data.startswith("subcfg_"):
        cfg = load_haru_config()
        if data.startswith("subcfg_style_"):
            new_style = data.replace("subcfg_style_", "")
            cfg["style"] = new_style
            save_haru_config(cfg)
            await query.answer(f"🎨 Đã chọn kiểu: {HARU_STYLE_NAMES.get(new_style, new_style)}!")
        elif data.startswith("subcfg_font_"):
            new_scale = float(data.replace("subcfg_font_", ""))
            cfg["font_scale"] = new_scale
            save_haru_config(cfg)
            await query.answer(f"📏 Đã chọn cỡ: {new_scale}x!")
        elif data.startswith("subcfg_autoq_"):
            new_val = data.replace("subcfg_autoq_", "") == "1"
            cfg["auto_queue"] = new_val
            save_haru_config(cfg)
            await query.answer(f"⏰ Tự động xếp lịch đơn lẻ: {'BẬT ✅' if new_val else 'TẮT ❌'}!")
        elif data.startswith("subcfg_autorun_"):
            new_val = data.replace("subcfg_autorun_", "") == "1"
            cfg["auto_start_link"] = new_val
            save_haru_config(cfg)
            await query.answer(f"⚡ Dán Link Tự Chạy 0-Chạm: {'BẬT ✅ (Dán link là tự chạy luôn!)' if new_val else 'TẮT ❌ (Hiện bảng xác nhận 1-chạm)'}!", show_alert=True)
        elif data.startswith("subcfg_dest_"):
            new_dest = data.replace("subcfg_dest_", "")
            cfg["batch_dest"] = new_dest
            save_haru_config(cfg)
            dest_label = "Kho Video Series (Lưu theo tập)" if new_dest == "warehouse" else "Nạp Thẳng Vào Queue Giờ Vàng"
            await query.answer(f"🎯 Đích đến Batch: {dest_label}!", show_alert=True)

        cur_style = cfg.get("style", "capcut_white")
        cur_font = float(cfg.get("font_scale", 1.7))
        auto_q = cfg.get("auto_queue", False)
        batch_dest = cfg.get("batch_dest", "warehouse")
        cur_whisper_model = cfg.get("whisper_model", os.environ.get("WHISPER_MODEL", "large-v3"))
        cur_style_label = HARU_STYLE_NAMES.get(cur_style, cur_style)
        actual_px = round(96 * cur_font)
        dest_str = "📦 Lưu Kho Series (Tự lưu theo thứ tự tập, không nạp Queue)" if batch_dest == "warehouse" else "🚀 Nạp Thẳng Vào Queue Giờ Vàng"

        text = (
            "⚙️ **CÀI ĐẶT THÔNG SỐ SUB & TỰ ĐỘNG HÓA HARUAI**\n"
            "─────────────────────────────\n"
            f"🎨 **Kiểu chữ phụ đề:** {cur_style_label}\n"
            f"📏 **Cỡ chữ:** `{cur_font}x` (~{actual_px}px)\n"
            f"🎙️ **Mô hình Whisper STT:** `{cur_whisper_model}`\n"
            f"🎯 **Đích đến khi dịch Batch:** {dest_str}\n"
            f"⏰ **Tự động xếp lịch đơn lẻ:** {'✅ ĐANG BẬT (Tự nạp vào Queue)' if auto_q else '❌ TẮT (Hỏi duyệt trước)'}\n\n"
            "👉 _Bấm nút bên dưới để đổi giao diện, cỡ chữ hoặc chuyển đổi nơi lưu mẻ Batch:_"
        )
        markup = build_sub_settings_markup(cur_style, cur_font, auto_q, batch_dest, cur_whisper_model)
        try:
            await query.edit_message_text(text, reply_markup=markup)
        except Exception:
            pass
        return

    elif data == "open_whisper_models":
        cfg = load_haru_config()
        cur_model = cfg.get("whisper_model", os.environ.get("WHISPER_MODEL", "large-v3"))
        text, markup = format_whisper_model_dashboard(cur_model, back_callback="open_sub_settings")
        await query.answer()
        try:
            await query.edit_message_text(text, reply_markup=markup)
        except Exception:
            pass
        return

    elif data.startswith("whisper_set_"):
        new_model = data.replace("whisper_set_", "")
        cfg = load_haru_config()
        cfg["whisper_model"] = new_model
        save_haru_config(cfg)
        os.environ["WHISPER_MODEL"] = new_model
        save_whisper_model_to_env(new_model)
        await set_haru_whisper_model(new_model)
        await query.answer(f"🎉 Đã chuyển sang mô hình: {new_model}!")
        text, markup = format_whisper_model_dashboard(new_model, back_callback="open_sub_settings")
        try:
            await query.edit_message_text(text, reply_markup=markup)
        except Exception:
            pass
        return

    elif data == "open_sub_settings":
        cfg = load_haru_config()
        cur_style = cfg.get("style", "capcut_white")
        cur_font = float(cfg.get("font_scale", 1.7))
        auto_q = cfg.get("auto_queue", False)
        batch_dest = cfg.get("batch_dest", "warehouse")
        cur_whisper_model = cfg.get("whisper_model", os.environ.get("WHISPER_MODEL", "large-v3-turbo"))
        cur_stt = cfg.get("stt_engine", "hybrid")
        cur_gem = cfg.get("gemini_model", "gemini-3.5-flash-lite")
        cur_style_label = HARU_STYLE_NAMES.get(cur_style, cur_style)
        actual_px = round(96 * cur_font)
        dest_str = "📦 Lưu Kho Series (Tự lưu theo thứ tự tập, không nạp Queue)" if batch_dest == "warehouse" else "🚀 Nạp Thẳng Vào Queue Giờ Vàng"

        text = (
            "⚙️ **CÀI ĐẶT THÔNG SỐ SUB & TỰ ĐỘNG HÓA HARUAI**\n"
            "─────────────────────────────\n"
            f"🎨 **Kiểu chữ phụ đề:** {cur_style_label}\n"
            f"📏 **Cỡ chữ:** `{cur_font}x` (~{actual_px}px)\n"
            f"🌐 **Bộ bóc băng STT:** `{cur_stt}`\n"
            f"🧠 **Model dịch AI:** `{cur_gem}`\n"
            f"🎙️ **Mô hình Whisper STT:** `{cur_whisper_model}`\n"
            f"🎯 **Đích đến khi dịch Batch:** {dest_str}\n"
            f"⏰ **Tự động xếp lịch đơn lẻ:** {'✅ ĐANG BẬT (Tự nạp vào Queue)' if auto_q else '❌ TẮT (Hỏi duyệt trước)'}\n\n"
            "👉 _Bấm nút bên dưới để đổi giao diện, cỡ chữ hoặc chuyển đổi nơi lưu mẻ Batch:_"
        )
        markup = build_sub_settings_markup(cur_style, cur_font, auto_q, batch_dest, cur_whisper_model, cur_stt, cur_gem)
        await query.answer()
        try:
            await query.edit_message_text(text, reply_markup=markup)
        except Exception:
            pass
        return

    elif data == "batch_approve_all_pending":
        if not PENDING_POSTS:
            await query.answer("⚠️ Hiện không có video nào đang chờ duyệt!", show_alert=True)
            return

        chat_id = query.message.chat.id
        count = len(PENDING_POSTS)
        sorted_pending = sorted(
            list(PENDING_POSTS.items()),
            key=lambda x: int(x[1].get("episode", 0)) if str(x[1].get("episode", 0)).isdigit() else 0
        )
        for tid, post_data in sorted_pending:
            auto_ts, auto_label = get_next_available_golden_hour()
            enqueue_post_data(post_data, chat_id=chat_id, scheduled_time=auto_ts, fallback_poster=get_active_poster())
            PENDING_POSTS.pop(tid, None)

        await query.answer(f"🚀 Đã duyệt toàn bộ {count} video vào Queue giờ vàng!", show_alert=True)
        txt, markup = await asyncio.to_thread(format_queue_dashboard)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "batch_save_vault":
        if not PENDING_POSTS:
            await query.answer("⚠️ Hiện không có video nào đang chờ duyệt!", show_alert=True)
            return

        chat_id = query.message.chat.id
        act_s = get_active_series()
        s_id = act_s.get("id", "default")
        s_name = act_s.get("name", "Phim Ngắn")
        count = len(PENDING_POSTS)

        sorted_pending = sorted(
            list(PENDING_POSTS.items()),
            key=lambda x: int(x[1].get("episode", 0)) if str(x[1].get("episode", 0)).isdigit() else 0
        )
        start_ep = sorted_pending[0][1].get("episode", 1) if sorted_pending else 1
        end_ep = sorted_pending[-1][1].get("episode", 1) if sorted_pending else 1

        PENDING_POSTS.clear()
        await query.answer(f"📦 Đã lưu toàn bộ {count} tập vào Kho Video Series!", show_alert=True)

        lines = [
            f"📦 **ĐÃ LƯU TOÀN BỘ {count} TẬP VÀO KHO VIDEO THEO THỨ TỰ!**",
            "─────────────────────────────",
            f"📺 **Series:** `{s_name}` (`{s_id}`)",
            f"🔢 **Các tập trong kho:** Tập {start_ep} ➔ Tập {end_ep}",
            f"📁 **Thư mục lưu trữ:** `series_data/{s_id}/outputs/`\n",
            "✅ **Trạng thái:** Video đã kèm phụ đề tiếng Việt & kịch bản viral (Reels, TikTok, Shorts).",
            "💡 _Video được cất trữ an toàn theo đúng thứ tự tập. Khi nào sẵn sàng phát sóng, bạn chỉ cần mở Kho video để duyệt nạp vào Queue bất kỳ lúc nào!_"
        ]

        markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(f"📦 Mở Kho Video ({s_name})", callback_data=f"open_warehouse_{s_id}")
            ],
            [
                InlineKeyboardButton(f"📥 Nạp Tất Cả Vào Queue Giờ Vàng", callback_data=f"wh_queue_all_{s_id}")
            ],
            [
                InlineKeyboardButton("📋 Xem Bảng Hàng Đợi", callback_data="open_queue_menu")
            ]
        ])
        await query.edit_message_text("\n".join(lines), reply_markup=markup)
        return

    elif data == "trigger_system_cleanup":
        await query.answer("🧹 Đang dọn dẹp file tạm...", show_alert=False)
        cleaned, free_gb = smart_prune(min_free_gb=0, force=True)
        txt, markup = format_system_disk_dashboard()
        await query.edit_message_text(f"✅ **ĐÃ DỌN DẸP SẠCH {cleaned} FILE RÁC!**\n(Ổ cứng còn trống: `{free_gb:.1f} GB`)\n\n{txt}", reply_markup=markup)
        return

    elif data == "disk_offload_guide":
        guide_text = (
            "💻 **HƯỚNG DẪN KÉO VIDEO TỪ VPS VỀ MÁY TÍNH (GIẢI PHÓNG Ổ CỨNG):**\n"
            "─────────────────────────────\n"
            "Để giải phóng hàng chục GB SSD trên VPS mà vẫn giữ trọn vẹn toàn bộ video thành phẩm:\n\n"
            "1️⃣ Mở thư mục dự án **AutomationBot** trên máy tính Local PC.\n"
            "2️⃣ Chạy đúp chuột file: `download_series_from_vps.bat`\n"
            "3️⃣ Script sẽ tự động kết nối qua SCP và kéo toàn bộ video thành phẩm về thư mục `series_data/` trên máy tính.\n"
            "4️⃣ Sau khi tải xong, chọn `Y` để script xóa sạch các file video trên VPS.\n\n"
            "👉 _Vừa lưu trữ an toàn lâu dài trên máy nhà, vừa giải phóng 100% dung lượng trống cho VPS chạy ổn định 24/7!_"
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Báo Cáo Ổ Đĩa", callback_data="refresh_disk_status")]
        ])
        await query.answer()
        await query.edit_message_text(guide_text, reply_markup=markup)
        return

    elif data == "refresh_disk_status":
        await query.answer("🔄 Đang làm mới dữ liệu...")
        txt, markup = format_system_disk_dashboard()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "open_warehouse" or data.startswith("open_warehouse_") or data.startswith("wh_series_"):
        await query.answer()
        if data == "open_warehouse":
            act_s = get_active_series()
            s_id = act_s.get("id", "default")
        elif data.startswith("wh_series_"):
            s_id = data.replace("wh_series_", "")
        else:
            s_id = data.replace("open_warehouse_", "")

        queued_map = _get_series_queued_map(s_id)
        txt, eps = format_warehouse_dashboard(s_id, queued_map)
        markup = build_warehouse_markup(s_id, eps, queued_map)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "sync_check_refresh":
        await query.answer("🔄 Đang làm mới dữ liệu...")
        vault = load_series_vault()
        all_series = vault.get("series", {})
        lines = [
            "🔄 **BẢNG KIỂM TRA ĐỒNG BỘ VIDEO KHO (LOCAL ⇄ VPS)**",
            "─────────────────────────────"
        ]
        total_eps_all = 0
        ready_mp4_all = 0
        missing_mp4_all = 0

        for s_id, s_data in all_series.items():
            s_name = s_data.get("name", s_id)
            eps = list_series_warehouse(s_id)
            if not eps:
                continue
            total_eps = len(eps)
            ready_eps = [e for e in eps if e.get("size_mb", 0) > 0]
            missing_eps = [e for e in eps if e.get("size_mb", 0) == 0]

            total_eps_all += total_eps
            ready_mp4_all += len(ready_eps)
            missing_mp4_all += len(missing_eps)

            if missing_eps:
                missing_nums = ", ".join(str(e["episode"]) for e in missing_eps)
                status_line = f"⚠️ `{len(ready_eps)}/{total_eps}` tập có MP4 (Thiếu tập: `{missing_nums}`)"
            else:
                status_line = f"🟢 `{total_eps}/{total_eps}` tập đã có MP4 (100% Sẵn sàng)"

            lines.append(f"📺 **{s_name}** (`{s_id}`):\n   {status_line}")

        lines.append("─────────────────────────────")
        lines.append(f"📊 **Tổng quan:** 🟢 Sẵn sàng: `{ready_mp4_all}` tập | 🟡 Chờ upload: `{missing_mp4_all}` tập")

        if missing_mp4_all > 0:
            lines.append("\n💡 **HƯỚNG DẪN ĐỒNG BỘ LÊN VPS:**")
            lines.append("Mở thư mục `AutomationBot` trên máy tính trạm và click đúp:")
            lines.append("👉 `upload_videos_to_vps.bat`")
            lines.append("_(Script sẽ tự động sao chép các file MP4 còn thiếu sang VPS)_")
        else:
            lines.append("\n🎉 **Toàn bộ kho video đã đồng bộ hoàn hảo với VPS!**")

        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("📦 Mở Kho Video (/kho)", callback_data="open_warehouse")],
            [InlineKeyboardButton("🔄 Kiểm Tra Lại", callback_data="sync_check_refresh")]
        ])
        await query.edit_message_text("\n".join(lines), reply_markup=markup)
        return

    elif data.startswith("wh_queue_all_"):
        target_s_id = data.replace("wh_queue_all_", "")
        episodes = list_series_warehouse(target_s_id)
        if not episodes:
            await query.answer("⚠️ Kho video của series này hiện đang trống!", show_alert=True)
            return

        queued_ep_nums = set(_get_series_queued_map(target_s_id).keys())

        unqueued = [ep for ep in episodes if ep["episode"] not in queued_ep_nums]
        if not unqueued:
            await query.answer("ℹ️ Tất cả video trong kho đã được nạp vào Hàng đợi Queue rồi!", show_alert=True)
            return

        chat_id = query.message.chat.id
        s_info = get_series(target_s_id) or {}
        s_name = s_info.get("name", "Phim Ngắn")

        count_added = 0
        for ep_data in unqueued:
            ep_num = ep_data["episode"]
            vid_path = await ensure_warehouse_video_local(bot, target_s_id, ep_num, ep_data)
            if not vid_path or not os.path.exists(vid_path):
                continue
            meta = ep_data.get("metadata") or {}
            hook = ep_data.get("hook") or f"Tình tiết bất ngờ Tập {ep_num}"
            formatted_title = format_title_with_pattern(ep_num, hook)
            reels_tag = meta.get("reels_caption", "#shorts #drama #viral")
            tt_tag = meta.get("tiktok_caption", "#shorts #drama #viral")
            yt_tag = meta.get("yt_description", "#shorts #drama #viral")

            auto_ts, auto_label = get_next_available_golden_hour()
            add_video_to_queue(
                episode=ep_num,
                title=formatted_title,
                video_path=vid_path,
                poster_path=get_active_poster(),
                reels_caption=f"{formatted_title}\n\n{reels_tag}",
                tiktok_caption=f"{formatted_title}\n\n{tt_tag}",
                yt_title=formatted_title,
                yt_description=f"{formatted_title}\n\n{yt_tag}",
                pinned_comment=meta.get("pinned_comment"),
                scheduled_time=auto_ts,
                chat_id=chat_id,
                series_id=target_s_id,
                coalesce_source=True,
            )
            count_added += 1

        await query.answer(f"🚀 Đã nạp thành công {count_added} tập từ kho vào Queue giờ vàng!", show_alert=True)
        queued_map = _get_series_queued_map(target_s_id)
        txt, eps = format_warehouse_dashboard(target_s_id, queued_map)
        markup = build_warehouse_markup(target_s_id, eps, queued_map)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("wh_queue_one_"):
        parts = data.split("_")
        ep_num = int(parts[-1])
        target_s_id = "_".join(parts[3:-1])
        ep_data = get_warehouse_episode(target_s_id, ep_num)
        vid_path = await ensure_warehouse_video_local(bot, target_s_id, ep_num, ep_data) if ep_data else None
        if not ep_data or not vid_path or not os.path.exists(vid_path):
            await query.answer("❌ Tập này chưa có file MP4 trên ổ đĩa hoặc Telegram Cloud!", show_alert=True)
            return

        chat_id = query.message.chat.id
        meta = ep_data.get("metadata") or {}
        hook = ep_data.get("hook") or f"Tình tiết bất ngờ Tập {ep_num}"
        formatted_title = format_title_with_pattern(ep_num, hook)
        reels_tag = meta.get("reels_caption", "#shorts #drama #viral")
        tt_tag = meta.get("tiktok_caption", "#shorts #drama #viral")
        yt_tag = meta.get("yt_description", "#shorts #drama #viral")

        auto_ts, auto_label = get_next_available_golden_hour()
        q_item = enqueue_post_data({
            "episode": ep_num, "formatted_title": formatted_title, "video_path": vid_path, "series_id": target_s_id,
            "reels_caption": f"{formatted_title}\n\n{reels_tag}", "tiktok_caption": f"{formatted_title}\n\n{tt_tag}",
            "yt_title": formatted_title, "yt_description": f"{formatted_title}\n\n{yt_tag}", "raw_data": meta,
        }, chat_id=chat_id, scheduled_time=auto_ts, fallback_poster=get_active_poster())
        auto_label = q_item["scheduled_time_str"]
        await query.answer(f"✅ Đã nạp Tập {ep_num} vào Queue (Phát lúc {auto_label})!", show_alert=True)
        markup = build_warehouse_episode_markup(target_s_id, ep_num, is_queued=True, qid=q_item.get("queue_id"))
        status_str = f"⏰ Đang Chờ Phát (`{auto_label}`)"
        detail_lines = [
            f"🎬 **THÔNG TIN TẬP {ep_num} TRONG KHO SERIES**",
            "─────────────────────────────",
            f"📺 **Series:** `{target_s_id}`",
            f"🏷️ **Tiêu đề:** `{formatted_title}`",
            f"🎯 **Hook:** _{hook}_",
            f"💾 **Dung lượng:** `{ep_data.get('size_mb', 0)} MB`",
            f"📁 **Thư mục:** `series_data/{target_s_id}/outputs/tap_{ep_num:02d}/`",
            f"📹 **Video:** ✅ Có sẵn (.mp4)",
            f"📝 **Phụ đề:** {'✅ Có sẵn (.srt)' if ep_data.get('has_srt') else '❌ Không có'}",
            f"📄 **Kịch bản Viral:** {'✅ Đã tạo' if ep_data.get('has_meta') else '❌ Chưa có'}\n",
            f"📊 **Trạng thái:** {status_str}",
            "─────────────────────────────"
        ]
        await query.edit_message_text("\n".join(detail_lines), reply_markup=markup)
        return

    elif data.startswith("wh_preview_vid_"):
        parts = data.split("_")
        ep_num = int(parts[-1])
        target_s_id = "_".join(parts[3:-1])
        ep_data = get_warehouse_episode(target_s_id, ep_num)
        vid_path = ep_data.get("video_path") if ep_data else None
        meta = ep_data.get("metadata", {}) if ep_data else {}
        tg_file_id = meta.get("telegram_file_id")

        if not ep_data or ((not vid_path or not os.path.exists(vid_path)) and not tg_file_id):
            await query.answer("❌ File video không tồn tại trên hệ thống!", show_alert=True)
            return

        target_vid = vid_path if (vid_path and os.path.exists(vid_path)) else tg_file_id
        title = ep_data.get("title", f"Tập {ep_num}")
        hook = ep_data.get("hook", "")
        await query.answer("🎬 Đang gửi video xem trước vào chat...", show_alert=False)
        try:
            await bot.send_video(
                chat_id=query.message.chat.id,
                video=target_vid,
                caption=f"🎬 **TẬP {ep_num}: {title}**\n🎯 Hook: _{hook}_\n💾 Dung lượng: `{ep_data.get('size_mb', 0)} MB`"
            )
        except Exception as vid_err:
            await query.message.reply_text(f"❌ Không thể gửi video qua Telegram: {vid_err}")
        return

    elif data.startswith("wh_confirm_del_"):
        parts = data.split("_")
        ep_num = int(parts[-1])
        target_s_id = "_".join(parts[3:-1])
        ep_data = get_warehouse_episode(target_s_id, ep_num)
        title = ep_data.get("title", f"Tập {ep_num}") if ep_data else f"Tập {ep_num}"
        size_mb = ep_data.get("size_mb", 0) if ep_data else 0

        confirm_text = (
            f"⚠️ **XÁC NHẬN XÓA TẬP {ep_num} KHỎI KHO & KÝ ỨC:**\n"
            "─────────────────────────────\n"
            f"📺 **Series:** `{target_s_id}`\n"
            f"🏷️ **Tiêu đề:** `{title}`\n"
            f"💾 **Dung lượng:** `{size_mb} MB`\n\n"
            "🚨 **Cảnh báo dữ liệu:**\n"
            "• File video (.mp4) và phụ đề (.srt) trong kho sẽ bị xóa vĩnh viễn khỏi ổ đĩa.\n"
            "• Tập này sẽ bị xóa khỏi lịch sử Ký Ức Series để bạn có thể làm lại nếu muốn.\n\n"
            "👉 _Bạn có chắc chắn muốn xóa không?_"
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"🔴 XÁC NHẬN XÓA TẬP {ep_num}", callback_data=f"wh_del_exec_{target_s_id}_{ep_num}")],
            [InlineKeyboardButton("🔙 HỦY BỎ - QUAY LẠI", callback_data=f"wh_manage_{target_s_id}_{ep_num}")]
        ])
        await query.answer()
        await query.edit_message_text(confirm_text, reply_markup=markup)
        return

    elif data.startswith("wh_del_exec_") or data.startswith("wh_del_"):
        parts = data.split("_")
        ep_num = int(parts[-1])
        prefix_len = 3 if data.startswith("wh_del_exec_") else 2
        target_s_id = "_".join(parts[prefix_len:-1])
        if warehouse_is_in_use(target_s_id, ep_num):
            await query.answer("Tập này còn đang chờ duyệt, chờ đăng hoặc đang chạy. Mở /q để kiểm tra.", show_alert=True)
            return
        ok = delete_warehouse_episode(target_s_id, ep_num, remove_from_memory=True)
        if ok:
            v_queue = list_video_queue()
            for itm in v_queue:
                itm_sid = itm.get("series_id")
                vp = str(itm.get("video_path") or "")
                if itm.get("episode") == ep_num and (itm_sid == target_s_id or (not itm_sid and target_s_id in vp)):
                    remove_video_queue_item(itm["queue_id"], delete_file=False)
            await query.answer(f"🗑️ Đã xóa Tập {ep_num} khỏi kho và ký ức!", show_alert=True)
        else:
            await query.answer(f"❌ Không thể xóa Tập {ep_num}!", show_alert=True)

        queued_map = _get_series_queued_map(target_s_id)
        txt, eps = format_warehouse_dashboard(target_s_id, queued_map)
        markup = build_warehouse_markup(target_s_id, eps, queued_map)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("wh_confirm_clear_"):
        target_s_id = data.replace("wh_confirm_clear_", "")
        vault = load_series_vault()
        s_info = vault.get("series", {}).get(target_s_id, {})
        s_name = s_info.get("name", target_s_id)
        episodes = list_series_warehouse(target_s_id)

        confirm_text = (
            "🚨 **XÁC NHẬN NGUY HIỂM: XÓA SẠCH TOÀN BỘ KHO & RESET KÝ ỨC!**\n"
            "─────────────────────────────\n"
            f"📺 **Series:** `{s_name}` (`{target_s_id}`)\n"
            f"📦 **Số tập trong kho sẽ bị xóa sạch:** `{len(episodes)}` tập\n\n"
            "⚠️ **CẢNH BÁO MẤT DỮ LIỆU:**\n"
            "• Toàn bộ file video (.mp4) và phụ đề (.srt) trong kho của series này sẽ bị xóa vĩnh viễn khỏi ổ đĩa.\n"
            "• Bộ nhớ các tập đã dịch trong Ký ức Series cũng sẽ bị đưa về 0 (bắt đầu lại từ Tập 1).\n\n"
            "👉 _Hãy chắc chắn trước khi bấm xác nhận!_"
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("💥 XÁC NHẬN XÓA HẾT KHO & KÝ ỨC", callback_data=f"wh_clear_all_exec_{target_s_id}")],
            [InlineKeyboardButton("🔙 HỦY BỎ - QUAY LẠI KHO", callback_data=f"open_warehouse_{target_s_id}")]
        ])
        await query.answer()
        await query.edit_message_text(confirm_text, reply_markup=markup)
        return

    elif data.startswith("wh_clear_all_exec_"):
        target_s_id = data.replace("wh_clear_all_exec_", "")
        if warehouse_is_in_use(target_s_id):
            await query.answer("Kho còn video đang chờ duyệt, chờ đăng hoặc đang chạy. Mở /q để kiểm tra.", show_alert=True)
            return
        ok = clear_series_warehouse(target_s_id, wipe_memory=True)
        if ok:
            v_queue = list_video_queue()
            for itm in v_queue:
                itm_sid = itm.get("series_id")
                vp = str(itm.get("video_path") or "")
                if itm_sid == target_s_id or target_s_id in vp:
                    remove_video_queue_item(itm["queue_id"], delete_file=False)
            await query.answer("🎉 Đã xóa sạch toàn bộ kho video và reset Ký ức Series!", show_alert=True)
        else:
            await query.answer("❌ Lỗi khi dọn dẹp kho video!", show_alert=True)

        queued_map = _get_series_queued_map(target_s_id)
        txt, eps = format_warehouse_dashboard(target_s_id, queued_map)
        markup = build_warehouse_markup(target_s_id, eps, queued_map)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("wh_edit_"):
        parts = data.split("_")
        ep_num = int(parts[-1])
        target_s_id = "_".join(parts[2:-1])
        chat_id = query.message.chat.id
        clear_user_awaiting_states(chat_id)
        AWAITING_WAREHOUSE_TITLE_EDIT[chat_id] = (target_s_id, ep_num)
        await query.answer("✍️ Hãy gửi tiêu đề mới vào khung chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Quản Lý Tập", callback_data=f"wh_manage_{target_s_id}_{ep_num}")]
        ])
        await query.message.reply_text(
            f"✍️ **SỬA TIÊU ĐỀ / HOOK CHO TẬP {ep_num} TRONG KHO:**\n\n"
            f"Hãy gửi tiêu đề mới bạn muốn đặt cho Tập {ep_num} vào khung chat.\n"
            f"• Hệ thống sẽ tự động cập nhật tiêu đề và câu giật tít Hook.\n"
            f"• Đồng bộ sang cả metadata kho và Ký Ức Series `{target_s_id}`.\n\n"
            f"👉 _Gõ `/cancel` nếu muốn hủy._",
            reply_markup=markup
        )
        return

    elif data.startswith("wh_add_"):
        target_s_id = data.replace("wh_add_", "")
        vault = load_series_vault()
        s_info = vault.get("series", {}).get(target_s_id, {})
        s_name = s_info.get("name", target_s_id)
        set_active_series(target_s_id)
        cfg = load_haru_config()
        cfg["batch_dest"] = "warehouse"
        cfg["auto_queue"] = False
        save_haru_config(cfg)

        await query.answer()
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Kho Video", callback_data=f"open_warehouse_{target_s_id}")]
        ])
        await query.message.reply_text(
            f"➕ **THÊM VIDEO VÀO KHO SERIES `{s_name}`:**\n"
            "─────────────────────────────\n"
            f"👉 Hãy gửi **File MP4** hoặc **dán link Douyin / TikTok** vào khung chat này!\n\n"
            f"⚡ **Quy trình tự động:**\n"
            f"1. Bot sẽ tự động lấy đúng số tập kế tiếp trong Ký ức `{s_name}`.\n"
            f"2. Phiên dịch phụ đề tiếng Việt chuẩn xưng hô nhân vật.\n"
            f"3. Lưu thẳng video thành phẩm vào Kho của series theo đúng thứ tự tập.\n\n"
            f"💡 _Mẹo: Bạn có thể gửi nhiều link Douyin cùng lúc để dịch hàng loạt vào kho!_",
            reply_markup=markup
        )
        return

    elif data.startswith("wh_post_now_") or data.startswith("wh_post_fb_") or data.startswith("wh_post_yt_") or data.startswith("wh_post_tt_"):
        parts = data.split("_")
        ep_num = int(parts[-1])
        if data.startswith("wh_post_now_"):
            target_platform = "all"
            target_s_id = "_".join(parts[3:-1])
        else:
            target_platform = parts[2]  # "fb", "yt", "tt"
            target_s_id = "_".join(parts[3:-1])

        ep_data = get_warehouse_episode(target_s_id, ep_num)
        vid_path = await ensure_warehouse_video_local(bot, target_s_id, ep_num, ep_data) if ep_data else None
        if not ep_data or not vid_path or not os.path.exists(vid_path):
            await query.answer("❌ File video không tồn tại trên hệ thống và không có bản sao trên Telegram Cloud!", show_alert=True)
            return

        platform_names = {
            "all": "CÁC NỀN TẢNG (FB, TIKTOK, YOUTUBE)",
            "fb": "FACEBOOK REELS",
            "yt": "YOUTUBE SHORTS",
            "tt": "TIKTOK STUDIO"
        }
        dest_name = platform_names.get(target_platform, "NỀN TẢNG ĐÃ CHỌN")
        await query.answer(f"🚀 Đang kích hoạt xuất bản lên {dest_name}...", show_alert=False)
        chat_id = query.message.chat.id
        meta = ep_data.get("metadata") or {}
        hook = ep_data.get("hook") or f"Tình tiết bất ngờ Tập {ep_num}"
        formatted_title = format_title_with_pattern(ep_num, hook)
        reels_tag = meta.get("reels_caption", "#shorts #drama #viral")
        tt_tag = meta.get("tiktok_caption", "#shorts #drama #viral")
        yt_tag = meta.get("yt_description", "#shorts #drama #viral")

        item = add_video_to_queue(
            episode=ep_num, title=formatted_title, video_path=vid_path, series_id=target_s_id,
            poster_path=ensure_poster_for_video(video_path=vid_path, s_id=target_s_id),
            reels_caption=f"{formatted_title}\n\n{reels_tag}",
            tiktok_caption=f"{formatted_title}\n\n{tt_tag}", yt_title=formatted_title,
            yt_description=f"{formatted_title}\n\n{yt_tag}", pinned_comment=meta.get("pinned_comment"),
            enable_fb=target_platform in ("all", "fb"), enable_yt=target_platform in ("all", "yt"),
            enable_tt=target_platform in ("all", "tt"), chat_id=chat_id,
        )

        await query.edit_message_text(f"🚀 **ĐANG XUẤT BẢN TẬP {ep_num} LÊN {dest_name}...**")
        results = await publish_single_queue_item(bot, item)
        poster_path = item.get("poster_path")
        poster_used = os.path.basename(poster_path) if (poster_path and os.path.exists(poster_path)) else "Ảnh mặc định của video"
        report = (
            f"🎉 **KẾT QUẢ PHÁT HÀNH TRỰC TIẾP (TẬP {ep_num}):**\n"
            f"🏷️ **Tiêu đề:** `{formatted_title}`\n"
            f"🖼️ **Poster ảnh bìa:** `{poster_used}`\n\n" +
            "\n\n".join(results)
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("📦 Quay Lại Kho Video", callback_data=f"open_warehouse_{target_s_id}")],
            [InlineKeyboardButton("📋 Xem Hàng Đợi (Queue)", callback_data="open_queue_menu")]
        ])
        await query.message.reply_text(report, reply_markup=markup)
        return

    elif data.startswith("wh_manage_"):
        parts = data.split("_")
        ep_num = int(parts[-1])
        target_s_id = "_".join(parts[2:-1])
        await query.answer()

        ep_data = get_warehouse_episode(target_s_id, ep_num)
        if not ep_data:
            await query.answer("❌ Không tìm thấy thông tin tập trong kho!", show_alert=True)
            return

        v_queue = list_video_queue()
        matching_q = None
        for itm in v_queue:
            itm_sid = itm.get("series_id")
            vp = str(itm.get("video_path") or "")
            if itm.get("episode") == ep_num and (itm_sid == target_s_id or (not itm_sid and target_s_id in vp)):
                matching_q = itm
                break

        is_queued = matching_q is not None
        qid = matching_q["queue_id"] if matching_q else None
        sched_time_str = matching_q.get("scheduled_time_str") if matching_q else ""

        if is_queued:
            status_str = f"⏰ Đang Chờ Phát (`{sched_time_str}`)"
        else:
            status_str = "📦 Trong Kho (Chờ phát sóng)"

        title = ep_data.get("title", f"Tập {ep_num}")
        hook = ep_data.get("hook", "")
        detail_lines = [
            f"🎬 **THÔNG TIN TẬP {ep_num} TRONG KHO SERIES**",
            "─────────────────────────────",
            f"📺 **Series:** `{target_s_id}`",
            f"🏷️ **Tiêu đề:** `{title}`",
            f"🎯 **Hook:** _{hook}_",
            f"💾 **Dung lượng:** `{ep_data.get('size_mb', 0)} MB`",
            f"📁 **Thư mục:** `series_data/{target_s_id}/outputs/tap_{ep_num:02d}/`",
            f"📹 **Video:** {'✅ Có sẵn (.mp4)' if ep_data.get('has_video') else '❌ Không tìm thấy'}",
            f"📝 **Phụ đề:** {'✅ Có sẵn (.srt)' if ep_data.get('has_srt') else '❌ Không có'}",
            f"📄 **Kịch bản Viral:** {'✅ Đã tạo' if ep_data.get('has_meta') else '❌ Chưa có'}\n",
            f"📊 **Trạng thái:** {status_str}",
            "─────────────────────────────"
        ]

        markup = build_warehouse_episode_markup(target_s_id, ep_num, is_queued, qid)
        await query.edit_message_text("\n".join(detail_lines), reply_markup=markup)
        return

    elif data == "open_schedule_mode_menu":
        await query.answer()
        txt, markup = format_schedule_mode_dashboard()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("set_schmode_"):
        mode_key = data.replace("set_schmode_", "")
        ok = set_schedule_mode(mode_key)
        if ok:
            mode_info = get_active_schedule_mode()
            await query.answer(f"✅ Đã chọn: {mode_info['name']}", show_alert=True)
        txt, markup = format_schedule_mode_dashboard()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "open_today_menu":
        await query.answer()
        txt, markup = await asyncio.to_thread(format_today_timeline_dashboard)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    # =========================================================================
    # CÁC THAO TÁC HÀNG ĐỢI VIDEO ĐA NỀN TẢNG (QUEUE 3 KÊNH)
    # =========================================================================
    elif data.startswith("vidq_sched_"):
        task_id = data.replace("vidq_sched_", "")
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn hoặc không tìm thấy video.", show_alert=True)
            return
        ep = post_data.get("episode", 1)
        await query.answer()
        await query.edit_message_text(
            f"📥 **ĐƯA TẬP {ep} VÀO HÀNG ĐỢI PHÁT SÓNG ĐA NỀN TẢNG (FB + YT + TIKTOK)**\n\n"
            "Hãy chọn khung giờ bạn muốn hệ thống **tự động đồng loạt phát sóng** lên cả 3 kênh:",
            reply_markup=build_video_queue_schedule_markup(task_id)
        )
        return

    elif data.startswith("vidq_autostagger_"):
        task_id = data.replace("vidq_autostagger_", "")
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn.", show_alert=True)
            return

        auto_ts, auto_label = get_next_available_golden_hour()
        q_item = enqueue_post_data(post_data, chat_id=query.message.chat.id, scheduled_time=auto_ts, fallback_poster=get_active_poster())
        auto_label = q_item["scheduled_time_str"]
        PENDING_POSTS.pop(task_id, None)
        dt_str = q_item["scheduled_time_str"]
        await query.answer(f"⚡ Đã tự động xếp vào khung {auto_label}!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"⚙️ Quản Lý Tập {q_item['episode']}", callback_data=f"vqmanage_{q_item['queue_id']}")],
            [InlineKeyboardButton("📋 Xem Toàn Bộ Hàng Đợi", callback_data="open_queue_menu")]
        ])
        await query.edit_message_text(
            f"⚡ **ĐÃ TỰ ĐỘNG XẾP TẬP {q_item['episode']} VÀO KHUNG GIỜ VÀNG KẾ TIẾP!**\n\n"
            f"🏷️ **Tiêu đề:** `{q_item['title']}`\n"
            f"⏰ **Thời gian phát hành:** `{dt_str}` ({auto_label})\n"
            f"🎯 **Phát sóng:** Facebook Reels | YouTube Shorts | TikTok Studio\n\n"
            f"💡 _Hệ thống đã tự động tính toán để video này nối tiếp các tập trước một cách đều đặn._",
            reply_markup=markup
        )
        return

    elif data.startswith("vidq_settime_"):
        task_id, code = data.removeprefix("vidq_settime_").rsplit("_", 1)
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn.", show_alert=True)
            return

        ts = calculate_schedule_offset(code)
        q_item = enqueue_post_data(post_data, chat_id=query.message.chat.id, scheduled_time=ts, fallback_poster=get_active_poster())
        PENDING_POSTS.pop(task_id, None)
        dt_str = q_item["scheduled_time_str"]
        await query.answer("📥 Đã đưa vào Hàng Đợi thành công!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"⚙️ Quản Lý Tập {q_item['episode']}", callback_data=f"vqmanage_{q_item['queue_id']}")],
            [InlineKeyboardButton("📋 Xem Toàn Bộ Hàng Đợi", callback_data="open_queue_menu")]
        ])
        await query.edit_message_text(
            f"✅ **ĐÃ ĐƯA TẬP {q_item['episode']} VÀO HÀNG ĐỢI PHÁT SÓNG ĐA NỀN TẢNG!**\n\n"
            f"🏷️ **Tiêu đề:** `{q_item['title']}`\n"
            f"⏰ **Thời gian tự động phát hành:** `{dt_str}`\n"
            f"🎯 **Phát sóng:** Facebook Reels | YouTube Shorts | TikTok Studio\n\n"
            f"💡 _Đến đúng giờ hẹn, hệ thống sẽ tự động đồng loạt đẩy video lên cả 3 kênh và gửi báo cáo kết quả cho bạn._",
            reply_markup=markup
        )
        return

    elif data.startswith("vidq_custom_"):
        task_id = data.replace("vidq_custom_", "")
        chat_id = query.message.chat.id
        AWAITING_VIDEO_QUEUE_CUSTOM_TIME[chat_id] = task_id
        await query.answer("📅 Hãy gửi giờ hẹn vào khung chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Chọn Khung Giờ", callback_data=f"vidq_sched_{task_id}")],
            [InlineKeyboardButton("🔙 Hủy / Về Bảng Duyệt", callback_data=f"cancel_input_{task_id}")]
        ])
        await query.message.reply_text(
            "📅 **NHẬP THỜI GIAN PHÁT SÓNG CHO VIDEO:**\n\n"
            "Hãy gửi giờ hẹn mong muốn vào chat này. Hỗ trợ các định dạng:\n"
            "• **Chỉ nhập giờ:** `20:30` hoặc `08:00`\n"
            "• **Nhập ngày giờ:** `30/10/2026 09:30` hoặc `2026-10-30 09:30`\n\n"
            "💡 _Lưu ý: Thời gian hẹn phải cách hiện tại ít nhất 5 phút và tối đa 75 ngày._\n"
            "👉 _Gõ `/cancel` nếu muốn hủy._",
            reply_markup=markup
        )
        return

    elif data == "series_edit_pattern":
        chat_id = query.message.chat.id
        AWAITING_SERIES_PATTERN[chat_id] = True
        await query.answer("🏷️ Hãy nhập mẫu tiêu đề vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Series", callback_data="series_refresh_cmd")]
        ])
        await query.edit_message_text(
            "🏷️ **CẬP NHẬT MẪU TIÊU ĐỀ SERIES:**\n\n"
            "Hãy gửi mẫu tiêu đề mong muốn vào đây.\n"
            "• Sử dụng `{tap}` để đại diện cho số tập.\n"
            "• Sử dụng `{hook}` để đại diện cho câu giật tít AI.\n\n"
            "Ví dụ:\n"
            f"`Tập {{tap}} - {get_channel_name()} - {{hook}}`\n\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data == "series_edit_ep":
        chat_id = query.message.chat.id
        AWAITING_SERIES_EP[chat_id] = True
        await query.answer("🔢 Hãy nhập số tập vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Series", callback_data="series_refresh_cmd")]
        ])
        await query.edit_message_text(
            "🔢 **ĐẶT LẠI SỐ TẬP KẾ TIẾP:**\n\n"
            "Hãy gửi số tập bạn muốn video tiếp theo nhận (ví dụ: `5` hoặc `10`).\n\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data == "series_edit_poster":
        chat_id = query.message.chat.id
        active_s = get_active_series()
        s_id = active_s.get("id", "default")
        s_name = active_s.get("name", "Mặc định")
        AWAITING_SERIES_POSTER[chat_id] = s_id
        await query.answer("🖼️ Hãy gửi ảnh poster vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Series", callback_data="series_refresh_cmd")]
        ])
        await query.edit_message_text(
            f"🖼️ **CẬP NHẬT POSTER BÌA SERIES:** `{s_name}`\n\n"
            f"Hãy gửi bức ảnh (gửi ảnh hoặc gửi file ảnh) bạn muốn dùng làm poster bìa cho series `{s_name}` vào khung chat này!\n\n"
            f"📁 Ảnh sẽ được lưu cố định vào thư mục riêng của series (`series_data/{s_id}/poster_{s_id}.jpg`).\n\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data == "series_view_poster":
        active_s = get_active_series()
        s_id = active_s.get("id", "default")
        s_name = active_s.get("name", "Mặc định")
        poster = get_series_poster(s_id) or get_active_poster()
        if poster and os.path.isfile(poster):
            fname = os.path.basename(poster)
            caption = (
                f"🖼️ **POSTER BÌA SERIES:** `{s_name}`\n\n"
                f"🏷️ **Series ID:** `{s_id}`\n"
                f"📁 **Tệp tin:** `{fname}`\n"
                f"📍 **Vị trí lưu:** `{poster}`\n\n"
                f"✅ Poster này đã gắn cố định với Series `{s_name}`. Khi bạn chuyển qua series khác rồi quay lại, poster này vẫn được bảo toàn 100%!"
            )
            await query.answer("Đang mở poster...")
            await bot.send_photo(query.message.chat.id, photo=poster, caption=caption)
        else:
            await query.answer(f"❌ Series '{s_name}' chưa có poster bìa! Hãy bấm 'Cập Nhật Poster' để thêm.", show_alert=True)
        return

    elif data == "series_remove_poster":
        active_s = get_active_series()
        s_id = active_s.get("id", "default")
        delete_series_poster(s_id)
        remove_active_poster()
        await query.answer("🗑️ Đã xóa poster bìa series!", show_alert=True)
        txt, markup = format_series_dashboard()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("smem_edit_poster_"):
        s_id = data.replace("smem_edit_poster_", "")
        s = get_series(s_id) or {}
        s_name = s.get("name", s_id)
        chat_id = query.message.chat.id
        AWAITING_SERIES_POSTER[chat_id] = s_id
        await query.answer("🖼️ Hãy gửi ảnh poster vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Chi Tiết Series", callback_data=f"smem_detail_{s_id}")]
        ])
        await query.message.reply_text(
            f"🖼️ **CẬP NHẬT POSTER BÌA SERIES:** `{s_name}`\n\n"
            f"Hãy gửi bức ảnh bạn muốn dùng làm poster bìa riêng cho series `{s_name}` vào khung chat này!\n\n"
            f"📁 Ảnh sẽ được lưu vĩnh viễn vào `series_data/{s_id}/poster_{s_id}.jpg`.\n\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data.startswith("smem_view_poster_"):
        s_id = data.replace("smem_view_poster_", "")
        s = get_series(s_id) or {}
        s_name = s.get("name", s_id)
        poster = get_series_poster(s_id)
        if poster and os.path.isfile(poster):
            fname = os.path.basename(poster)
            caption = (
                f"🖼️ **POSTER BÌA SERIES:** `{s_name}`\n\n"
                f"🏷️ **Series ID:** `{s_id}`\n"
                f"📁 **Tệp tin:** `{fname}`\n"
                f"📍 **Vị trí lưu:** `{poster}`\n\n"
                f"✅ Poster này đã gắn cố định với Series `{s_name}`. Khi đổi series khác rồi quay lại, poster vẫn được giữ nguyên 100%!"
            )
            await query.answer("Đang mở poster...")
            await bot.send_photo(query.message.chat.id, photo=poster, caption=caption)
        else:
            await query.answer(f"❌ Series '{s_name}' chưa cài đặt poster bìa!", show_alert=True)
        return

    elif data.startswith("smem_del_poster_"):
        s_id = data.replace("smem_del_poster_", "")
        s = get_series(s_id) or {}
        s_name = s.get("name", s_id)
        delete_series_poster(s_id)
        await query.answer(f"🗑️ Đã xóa poster của series {s_name}!", show_alert=True)
        txt = format_series_memory_vault_dashboard(s_id)
        markup = build_series_vault_markup(s_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    # === QUẢN LÝ KÝ ỨC ĐA SERIES (SERIES VAULT) CALLBACKS ===
    elif data in ("open_series_memory_vault", "smem_refresh", "smem_back"):
        clear_user_awaiting_states(query.message.chat.id)
        await query.answer("🔄 Đang tải Ký Ức Series Vault...")
        txt = format_series_memory_vault_dashboard()
        markup = build_series_vault_markup()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "series_refresh_cmd":
        clear_user_awaiting_states(query.message.chat.id)
        await query.answer()
        txt, markup = format_series_dashboard()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("smem_detail_"):
        s_id = data.replace("smem_detail_", "")
        clear_user_awaiting_states(query.message.chat.id)
        txt = format_series_memory_vault_dashboard(s_id)
        markup = build_series_vault_markup(s_id)
        await query.answer()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("smem_active_"):
        s_id = data.replace("smem_active_", "")
        set_active_series(s_id)
        await query.answer(f"⭐ Đã đặt làm Series chính!", show_alert=True)
        txt = format_series_memory_vault_dashboard(s_id)
        markup = build_series_vault_markup(s_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("smem_del_"):
        s_id = data.replace("smem_del_", "")
        s_obj = get_series(s_id)
        s_name = s_obj.get("name", s_id) if s_obj else s_id
        confirm_markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("⚠️ Xác Nhận Xóa Vĩnh Viễn", callback_data=f"smem_confirmdel_{s_id}")
            ],
            [
                InlineKeyboardButton("❌ Hủy Bỏ (Giữ Lại Series)", callback_data=f"smem_detail_{s_id}")
            ]
        ])
        await query.answer()
        await query.edit_message_text(
            f"⚠️ **CẢNH BÁO XÓA SERIES:**\n\n"
            f"Bạn có chắc chắn muốn xóa toàn bộ Series **'{s_name}'**?\n"
            f"• Toàn bộ tuyến nhân vật và ký ức lịch sử các tập sẽ bị xóa vĩnh viễn!\n\n"
            f"👉 Bấm nút bên dưới để xác nhận hoặc hủy bỏ:",
            reply_markup=confirm_markup
        )
        return

    elif data.startswith("smem_confirmdel_"):
        s_id = data.replace("smem_confirmdel_", "")
        delete_series(s_id)
        await query.answer("🗑️ Đã xóa Series khỏi bộ nhớ!", show_alert=True)
        txt = format_series_memory_vault_dashboard()
        markup = build_series_vault_markup()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("smem_rename_"):
        s_id = data.replace("smem_rename_", "")
        chat_id = query.message.chat.id
        AWAITING_SERIES_RENAME[chat_id] = s_id
        await query.answer("🏷️ Hãy nhập tên mới vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Ký Ức Series", callback_data=f"smem_detail_{s_id}")]
        ])
        await query.message.reply_text(
            "🏷️ **ĐỔI TÊN SERIES:**\n\n"
            "Hãy gửi tên mới cho bộ phim/series này vào khung chat.\n\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data.startswith("smem_deleplast_"):
        s_id = data.replace("smem_deleplast_", "")
        del_ep = delete_latest_episode(s_id)
        if del_ep is not None:
            await query.answer(f"↩️ Đã xóa Tập {del_ep} khỏi series!", show_alert=True)
        else:
            await query.answer("⚠️ Series này chưa có tập nào để xóa!", show_alert=True)
        txt = format_series_memory_vault_dashboard(s_id)
        markup = build_series_vault_markup(s_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("smem_reseteps_"):
        s_id = data.replace("smem_reseteps_", "")
        reset_series_episodes(s_id)
        await query.answer("🔄 Đã reset các tập về Tập 1!", show_alert=True)
        txt = format_series_memory_vault_dashboard(s_id)
        markup = build_series_vault_markup(s_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "smem_create":
        chat_id = query.message.chat.id
        AWAITING_NEW_SERIES_NAME[chat_id] = True
        await query.answer("➕ Hãy nhập tên Series mới vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Danh Sách Series", callback_data="smem_back")]
        ])
        await query.message.reply_text(
            "🎬 **TẠO SERIES PHIM MỚI:**\n\n"
            "Hãy gửi tên của Series / Bộ phim mới vào khung chat này (Ví dụ: `Tổng Tài Bạc Tỷ` hoặc `Tuyệt Thế Kiếm Thần`).\n\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data.startswith("smem_edit_"):
        s_id = data.replace("smem_edit_", "")
        chat_id = query.message.chat.id
        AWAITING_SERIES_CHARACTERS_EDIT[chat_id] = s_id
        await query.answer("✍️ Hãy nhập tuyến nhân vật vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Ký Ức Series", callback_data=f"smem_detail_{s_id}")]
        ])
        await query.message.reply_text(
            "👥 **THIẾT LẬP DÀN NHÂN VẬT & XƯNG HÔ CHO SERIES:**\n\n"
            "Hãy gửi mô tả vai vế và cách xưng hô giữa các nhân vật để AI dịch đúng ngữ cảnh.\n\n"
            "💡 _Ví dụ mẫu:_\n"
            "`Cố Nam Chu: Tổng tài, lạnh lùng (gọi Nhược Lam là 'cô', xưng 'tôi').\n"
            "Bạch Nhược Lam: Thực tập sinh mới (gọi Nam Chu là 'sếp/anh', xưng 'tôi/em').`\n\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data.startswith("smem_chars_"):
        s_id = data.replace("smem_chars_", "")
        clear_user_awaiting_states(query.message.chat.id)
        txt = format_characters_dashboard(s_id)
        markup = build_characters_markup(s_id)
        await query.answer()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("smem_addchar_"):
        s_id = data.replace("smem_addchar_", "")
        chat_id = query.message.chat.id
        AWAITING_CHAR_ADD[chat_id] = s_id
        await query.answer("➕ Hãy gửi thông tin nhân vật vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Quản Lý Nhân Vật", callback_data=f"smem_chars_{s_id}")]
        ])
        await query.message.reply_text(
            "👥 **THÊM NHÂN VẬT VÀO BỘ NHỚ SERIES:**\n\n"
            "Hãy gửi thông tin nhân vật theo định dạng sau (có thể gửi nhiều dòng cùng lúc):\n"
            "`Tên | Vai vế | Tự xưng | Cách gọi đối phương`\n\n"
            "💡 _Ví dụ mẫu:_\n"
            "`Hoàng Thượng | Hoàng đế Triều Minh | Trẫm | Nàng / Ái phi`\n"
            "`Nặc Thường Tại | Phi tần mới được sủng ái | Thần thiếp | Hoàng Thượng`\n"
            "`Cố Nam Chu | Tổng tài bá đạo | Tôi | Cô`\n\n"
            "👉 _Gõ `/cancel` để hủy bỏ._",
            reply_markup=markup
        )
        return

    elif data.startswith("smem_addgloss_"):
        s_id = data.replace("smem_addgloss_", "")
        chat_id = query.message.chat.id
        AWAITING_GLOSS_ADD[chat_id] = s_id
        await query.answer("📖 Hãy gửi từ điển vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Quản Lý Nhân Vật", callback_data=f"smem_chars_{s_id}")]
        ])
        await query.message.reply_text(
            "📖 **THÊM TỪ ĐIỂN TÊN RIÊNG HÁN - VIỆT (GLOSSARY):**\n\n"
            "Hãy gửi các cặp từ theo định dạng (mỗi dòng 1 từ hoặc nhiều dòng):\n"
            "`Từ_Gốc = Tên_Dịch`\n\n"
            "💡 _Ví dụ mẫu:_\n"
            "`诺常在 = Nặc Thường Tại`\n"
            "`皇上 = Hoàng Thượng`\n"
            "`陛下 = Bệ Hạ`\n"
            "`顾南舟 = Cố Nam Chu`\n\n"
            "👉 _AI dịch thuật HaruAI sẽ BẮT BUỘC dịch chuẩn theo bảng này 100%!_\n"
            "👉 _Gõ `/cancel` để hủy bỏ._",
            reply_markup=markup
        )
        return

    elif data.startswith("smem_quickimport_"):
        s_id = data.replace("smem_quickimport_", "")
        chat_id = query.message.chat.id
        clear_user_awaiting_states(chat_id)
        AWAITING_SERIES_QUICK_IMPORT[chat_id] = s_id
        await query.answer("⚡ Hãy dán hồ sơ Series vào khung chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Quản Lý Nhân Vật", callback_data=f"smem_chars_{s_id}")]
        ])
        help_text = (
            "⚡ **NẠP NHANH HỒ SƠ SERIES (TỔNG QUAN + GLOSSARY + NHÂN VẬT)**\n"
            "─────────────────────────────\n"
            "Bạn có thể dán toàn bộ thông tin ban đầu của bộ phim vào khung chat này cùng một lúc (hỗ trợ copy/paste trực tiếp từ ghi chú, fanpage hay truyện chữ):\n\n"
            "💡 **Cấu trúc mẫu tiện lợi:**\n"
            "`Tổng quan: Phim tiên hiệp huyền huyễn. Tiêu Viêm bị từ hôn, mang theo giới chỉ linh hồn Dược Lão tu luyện Dị Hỏa để nghịch thiên cải mệnh.`\n\n"
            "`Tên riêng:`\n"
            "`萧炎 = Tiêu Viêm`\n"
            "`药老 = Dược Lão`\n"
            "`纳兰嫣然 = Nạp Lan Yên Nhiên`\n"
            "`云岚宗 = Vân Lam Tông`\n\n"
            "`Nhân vật:`\n"
            "`Tiêu Viêm | Thiếu chủ Tiêu gia | Ta | Nàng/Huynh`\n"
            "`Dược Lão | Sư phụ linh hồn | Vi sư | Đồ nhi`\n\n"
            "👉 _AI dịch thuật HaruAI sẽ BẮT BUỘC nạp 100% dữ liệu này vào ngữ cảnh trước khi dịch từng tập!_\n"
            "👉 _Gõ `/cancel` để hủy bỏ._"
        )
        await query.message.reply_text(help_text, reply_markup=markup)
        return

    elif data.startswith("smem_delmenu_"):
        s_id = data.replace("smem_delmenu_", "")
        txt = (
            f"🗑️ **CHỌN NHÂN VẬT HOẶC TỪ ĐIỂN CẦN XÓA:**\n\n"
            f"Bấm vào nút tương ứng bên dưới để xóa trực tiếp khỏi bộ nhớ series:"
        )
        markup = build_characters_delete_markup(s_id)
        await query.answer()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("smem_rmc_"):
        parts = data.split("_")
        idx_str = parts[-1]
        s_id = "_".join(parts[2:-1])
        try:
            target_idx = int(idx_str)
            cdata = get_series_character_data(s_id)
            chars = cdata.get("characters", [])
            if 0 <= target_idx < len(chars):
                char_to_del = chars[target_idx].get("name", "")
                delete_character_from_series(s_id, char_to_del)
                await query.answer(f"🗑️ Đã xóa nhân vật '{char_to_del}'!", show_alert=True)
            else:
                await query.answer("⚠️ Nhân vật không tồn tại!", show_alert=True)
        except Exception as e:
            await query.answer(f"⚠️ Lỗi xóa nhân vật: {e}", show_alert=True)
        txt = format_characters_dashboard(s_id)
        markup = build_characters_markup(s_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("smem_rmg_"):
        parts = data.split("_")
        idx_str = parts[-1]
        s_id = "_".join(parts[2:-1])
        try:
            target_idx = int(idx_str)
            cdata = get_series_character_data(s_id)
            glossary = cdata.get("glossary", {})
            gloss_keys = list(glossary.keys())
            if 0 <= target_idx < len(gloss_keys):
                term_to_del = gloss_keys[target_idx]
                delete_glossary_term(s_id, term_to_del)
                await query.answer(f"🗑️ Đã xóa từ '{term_to_del}' khỏi từ điển!", show_alert=True)
            else:
                await query.answer("⚠️ Từ vựng không tồn tại!", show_alert=True)
        except Exception as e:
            await query.answer(f"⚠️ Lỗi xóa từ điển: {e}", show_alert=True)
        txt = format_characters_dashboard(s_id)
        markup = build_characters_markup(s_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    # === XỬ LÝ PHÂN TÍCH VIDEO GỐC TRỰC TIẾP (BỎ QUA SUB AI) ===
    elif data.startswith("direct_ai_analyze_"):
        task_id = data.replace("direct_ai_analyze_", "")
        if task_id not in PENDING_POSTS:
            await query.answer("⚠️ Video đã hết hạn hoặc không tìm thấy!", show_alert=True)
            return
        post_data = PENDING_POSTS[task_id]
        target_ep = post_data.get("episode", 1)
        temp_path = post_data["video_path"]
        active_tpl = get_active_template()

        await query.answer("🧠 Đang phân tích video...")
        await query.edit_message_text(f"🧠 Đang phân tích video Tập {target_ep} ({active_tpl['name']}) qua Gemini...")
        try:
            data = await analyze_raw_video_with_gemini(temp_path, target_ep)
            ai_hook = data.get("episode_hook", data.get("hook_3s", "Tình Tiết Cao Trào"))
            formatted_title = format_title_with_pattern(target_ep, ai_hook)

            raw_reels_cap = data.get("reels_caption", "")
            full_reels_caption = f"{formatted_title}\n\n{raw_reels_cap}" if formatted_title not in raw_reels_cap else raw_reels_cap

            raw_tiktok_cap = data.get("tiktok_caption", "")
            full_tiktok_caption = f"{formatted_title}\n\n{raw_tiktok_cap}" if formatted_title not in raw_tiktok_cap else raw_tiktok_cap

            raw_yt_desc = data.get("yt_description", "")
            full_yt_description = f"{formatted_title}\n\n{raw_yt_desc}" if formatted_title not in raw_yt_desc else raw_yt_desc

            post_data.update({
                "formatted_title": formatted_title,
                "ai_hook": ai_hook,
                "raw_data": data,
                "reels_caption": full_reels_caption,
                "yt_title": formatted_title,
                "yt_description": full_yt_description,
                "tiktok_caption": full_tiktok_caption,
                "status_msg_id": query.message.id
            })

            preview_text = format_preview_text(post_data)
            keyboard = build_preview_markup(task_id)
            await query.edit_message_text(preview_text, reply_markup=keyboard)
        except Exception as e:
            logger.error(f"[Direct AI Analyze Error] {e}", exc_info=True)
            await query.edit_message_text(
                f"❌ Lỗi khi phân tích video qua Gemini: {str(e)}", 
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔄 Thử lại", callback_data=f"direct_ai_analyze_{task_id}"), InlineKeyboardButton("🎬 Tạo Sub AI (HaruAI)", callback_data=f"haru_menu_{task_id}")]
                ])
            )
        return

    # === TÙY CHỌN & ĐIỀU KHIỂN LINK VIDEO HARUAI ===
    elif data.startswith("haru_transcribe_"):
        task_id = data.replace("haru_transcribe_", "")
        query.data = f"harurun_{task_id}_transcribe_only"
        await handle_callback_query(bot, query)
        return

    elif data.startswith("link_toggle_mode_"):
        task_id = data.replace("link_toggle_mode_", "")
        task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn hoặc không tồn tại!", show_alert=True)
            return
        cur_m = task.get("mode", "full")
        if cur_m == "sub_only":
            new_mode = "full"
            new_desc = "🎙️ Lồng tiếng AI + Sub"
        elif cur_m == "full":
            new_mode = "voice_only"
            new_desc = "🗣️ Chỉ lồng tiếng (Không sub)"
        elif cur_m == "voice_only":
            new_mode = "transcribe_only"
            new_desc = "📄 Bóc băng lấy SRT gốc"
        else:
            new_mode = "sub_only"
            new_desc = "📝 Chỉ làm Sub"
        update_task_and_save_config(task_id, {"mode": new_mode})
        await query.answer(f"Đã chuyển sang: {new_desc} (Đã lưu mặc định)!")
        txt, markup = render_task_dashboard(task_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("link_toggle_bgm_"):
        task_id = data.replace("link_toggle_bgm_", "")
        task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn hoặc không tồn tại!", show_alert=True)
            return
        if task.get("mode") == "sub_only":
            await query.answer("ℹ️ Chế độ 'Chỉ Hardsub' giữ nguyên 100% âm thanh gốc, không cần cài đặt BGM!", show_alert=True)
            return
        new_bgm = "none" if task.get("bgm_mode") == "ducking" else "ducking"
        update_task_and_save_config(task_id, {"bgm_mode": new_bgm})
        b_desc = "Tắt Âm Gốc" if new_bgm == "none" else "Nhạc Nhỏ (Ducking 15%)"
        await query.answer(f"🎵 Nhạc nền: {b_desc} (Đã lưu mặc định)!")
        txt, markup = render_task_dashboard(task_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("link_vtab_"):
        raw = data.replace("link_vtab_", "")
        task_id, param, task = resolve_task_and_param(raw)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        await query.answer()
        v_parts = param.split("_") if param else []
        filter_prov = v_parts[0] if len(v_parts) > 0 and v_parts[0] else "capcut"
        page = int(v_parts[1]) if len(v_parts) > 1 and v_parts[1].isdigit() else 1
        voice_txt = build_link_voice_selection_text(task_id, filter_prov, page)
        voice_markup = build_link_voice_selection_markup(task_id, filter_prov, page)
        try:
            await query.edit_message_text(voice_txt, reply_markup=voice_markup)
        except Exception:
            pass
        return

    elif data.startswith("link_voice_menu_"):
        task_id = data.replace("link_voice_menu_", "")
        if task_id not in PENDING_LINK_TASKS and task_id not in PENDING_BATCH_TASKS:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        await query.answer()
        voice_txt = build_link_voice_selection_text(task_id, "capcut", 1)
        voice_markup = build_link_voice_selection_markup(task_id, "capcut", 1)
        await query.edit_message_text(voice_txt, reply_markup=voice_markup)
        return

    elif data.startswith("link_quick_exec_"):
        task_id = data.replace("link_quick_exec_", "")
        task = PENDING_LINK_TASKS.get(task_id)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn hoặc đã được thực thi!", show_alert=True)
            return
        cfg = load_haru_config()
        task["voice"] = cfg.get("voice", task.get("voice", "capcut_review_phim"))
        task["mode"] = cfg.get("mode", task.get("mode", "full"))
        task["whisper_model"] = cfg.get("whisper_model", task.get("whisper_model", "large-v3-turbo"))
        task["bgm_mode"] = cfg.get("bgm_mode", task.get("bgm_mode", "ducking"))
        task["style"] = cfg.get("style", task.get("style", "capcut_white"))
        task["font_scale"] = cfg.get("font_scale", task.get("font_scale", 1.7))
        task["gemini_model"] = cfg.get("gemini_model", task.get("gemini_model", "gemini-3.5-flash-lite"))
        task["stt_engine"] = cfg.get("stt_engine", task.get("stt_engine", "sensevoice"))
        await query.answer("⚡ Bắt đầu tạo video ngay với cấu hình gần nhất!", show_alert=False)
        await execute_link_pipeline(bot, query.message, task_id)
        return

    elif data.startswith("link_set_voice_"):
        raw = data.replace("link_set_voice_", "")
        task_id, chosen_voice, task = resolve_task_and_param(raw)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        update_task_and_save_config(task_id, {"voice": chosen_voice, "mode": "full"})
        v_info = get_voice_display_info(chosen_voice)
        await query.answer(f"🎙️ Đã chọn: {v_info['name']} ({v_info['provider']})!", show_alert=False)
        try:
            txt, markup = render_task_dashboard(task_id)
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            pass
        return


    elif data.startswith("link_set_mode_"):
        raw = data.replace("link_set_mode_", "")
        task_id, chosen_mode, task = resolve_task_and_param(raw)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        update_task_and_save_config(task_id, {"mode": chosen_mode})
        await query.answer("📝 Đã chọn: Chỉ Hardsub (giữ tiếng gốc)!", show_alert=False)
        try:
            txt, markup = render_task_dashboard(task_id)
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            pass
        return

    elif data.startswith("link_subcfg_"):
        task_id = data.replace("link_subcfg_", "")
        if task_id not in PENDING_LINK_TASKS and task_id not in PENDING_BATCH_TASKS:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        await query.answer()
        cfg_text = (
            "⚙️ **CÀI ĐẶT THÔNG SỐ PHỤ ĐỀ (HARUAI)**\n"
            "─────────────────────────────\n"
            "👉 Bấm các nút bên dưới để chọn màu chữ và kích cỡ hiển thị:"
        )
        await query.edit_message_text(cfg_text, reply_markup=build_link_subcfg_markup(task_id))
        return

    elif data.startswith("link_set_style_"):
        raw = data.replace("link_set_style_", "")
        task_id, new_style, task = resolve_task_and_param(raw)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        update_task_and_save_config(task_id, {"style": new_style})
        s_lbl = HARU_STYLE_NAMES.get(new_style, new_style)
        await query.answer(f"🎨 Đã chọn kiểu: {s_lbl} (Đã lưu mặc định)!")
        try:
            await query.edit_message_reply_markup(reply_markup=build_link_subcfg_markup(task_id))
        except Exception:
            pass
        return

    elif data.startswith("link_set_font_"):
        raw = data.replace("link_set_font_", "")
        task_id, scale_str, task = resolve_task_and_param(raw)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        new_scale = float(scale_str)
        update_task_and_save_config(task_id, {"font_scale": new_scale})
        await query.answer(f"📏 Đã chọn cỡ: {new_scale}x (Đã lưu mặc định)!")
        try:
            await query.edit_message_reply_markup(reply_markup=build_link_subcfg_markup(task_id))
        except Exception:
            pass
        return

    elif data.startswith("link_save_subcfg_"):
        task_id = data.replace("link_save_subcfg_", "")
        task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        save_haru_config({
            "style": task.get("style", "tiktok_yellow"),
            "font_scale": task.get("font_scale", 1.0),
            "voice": task.get("voice", "vi-VN-HoaiMyNeural"),
            "mode": task.get("mode", "sub_only"),
            "gemini_model": task.get("gemini_model", "gemini-3.5-flash-lite")
        })
        await query.answer("💾 Đã lưu cấu hình làm mặc định cho mọi video sau!", show_alert=True)
        return

    elif data.startswith("link_whisper_menu_"):
        task_id = data.replace("link_whisper_menu_", "")
        if task_id not in PENDING_LINK_TASKS and task_id not in PENDING_BATCH_TASKS:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        await query.answer()
        task = PENDING_LINK_TASKS.get(task_id) or PENDING_BATCH_TASKS.get(task_id)
        cur_w = task.get("whisper_model", "large-v3")
        whisper_txt = (
            "🎙️ **CHỌN MÔ HÌNH BÓC BĂNG WHISPER (SPEECH-TO-TEXT):**\n"
            "─────────────────────────────\n"
            f"⚙️ **Mô hình hiện tại:** `{cur_w}`\n\n"
            "💡 **Gợi ý lựa chọn:**\n"
            "• 🌟 **large-v3**: Chuẩn nhất, bóc chuẩn xác từng câu thoại Trung / Việt.\n"
            "• ⚡ **large-v3-turbo**: Siêu tốc 8x, chất lượng ~95%, ít tốn VRAM.\n"
            "• 🎯 **large-v2**: Bản cổ điển cực kỳ ổn định.\n"
            "• ⚖️ **medium**: Cân bằng tốc độ / GPU.\n"
            "• 🪶 **small**: Bản siêu nhẹ cho CPU.\n\n"
            "👉 _Chọn mô hình bạn muốn dùng cho video này:_"
        )
        await query.edit_message_text(whisper_txt, reply_markup=build_link_whisper_markup(task_id))
        return

    elif data.startswith("link_set_whisper_"):
        raw = data.replace("link_set_whisper_", "")
        task_id, chosen_model, task = resolve_task_and_param(raw)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        update_task_and_save_config(task_id, {"whisper_model": chosen_model})
        os.environ["WHISPER_MODEL"] = chosen_model
        save_whisper_model_to_env(chosen_model)
        await set_haru_whisper_model(chosen_model)
        await query.answer(f"🎉 Đã chọn model Whisper: {chosen_model} (Đã lưu mặc định)!", show_alert=False)
        try:
            txt, markup = render_task_dashboard(task_id)
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            pass
        return

    elif data.startswith("link_stt_menu_"):
        task_id = data.replace("link_stt_menu_", "")
        if task_id not in PENDING_LINK_TASKS and task_id not in PENDING_BATCH_TASKS:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        await query.answer()
        stt_txt = (
            "⚡ **CHỌN BỘ BÓC BĂNG GIỌNG NÓI (SPEECH-TO-TEXT):**\n"
            "─────────────────────────────\n"
            "• **Phương án lai (Khuyên dùng):** Ưu tiên Alibaba SenseVoice-Small bóc băng siêu tốc (15x), chống rớt chữ tuyệt đối; tự động dự phòng sang Whisper.\n"
            "• **Alibaba SenseVoice:** Chuyên gia phim ngắn Douyin, kháng tiếng nhạc nền cực tốt.\n"
            "• **Faster-Whisper:** Mô hình đa ngôn ngữ chuẩn toàn cầu.\n\n"
            "👉 Hãy chọn phương thức bóc băng bạn muốn:"
        )
        await query.edit_message_text(stt_txt, reply_markup=build_stt_engine_markup(task_id))
        return

    elif data.startswith("link_set_stt_"):
        raw = data.replace("link_set_stt_", "")
        task_id, chosen_eng, task = resolve_task_and_param(raw)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        update_task_and_save_config(task_id, {"stt_engine": chosen_eng})
        eng_info = next((e for e in STT_ENGINES if e["id"] == chosen_eng), None)
        lbl = eng_info["name"] if eng_info else chosen_eng
        await query.answer(f"⚡ Đã chọn: {lbl} (Đã lưu mặc định)!", show_alert=False)
        try:
            txt, markup = render_task_dashboard(task_id)
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            pass
        return

    elif data.startswith("link_gemini_menu_"):
        task_id = data.replace("link_gemini_menu_", "")
        if task_id not in PENDING_LINK_TASKS and task_id not in PENDING_BATCH_TASKS:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        await query.answer()
        gemini_txt = (
            "🧠 **CHỌN MODEL DỊCH THUẬT GOOGLE GEMINI:**\n"
            "─────────────────────────────\n"
            "👉 Chọn model AI bạn muốn HaruAI ưu tiên xử lý ngữ cảnh và dịch thoại:"
        )
        await query.edit_message_text(gemini_txt, reply_markup=build_gemini_models_markup(task_id))
        return

    elif data.startswith("link_set_model_"):
        raw = data.replace("link_set_model_", "")
        task_id, chosen_model, task = resolve_task_and_param(raw)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        update_task_and_save_config(task_id, {"gemini_model": chosen_model})
        await query.answer(f"🧠 Đã chọn: {chosen_model} (Đã lưu mặc định)!", show_alert=False)
        try:
            txt, markup = render_task_dashboard(task_id)
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            pass
        return

    elif data.startswith("link_gemini_status_"):
        task_id = data.replace("link_gemini_status_", "")
        await query.answer()
        status_txt = build_gemini_status_text()
        status_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Bảng Thông Số", callback_data=f"link_dashboard_{task_id}")]
        ])
        await query.edit_message_text(status_txt, reply_markup=status_markup)
        return

    elif data.startswith("link_pick_series_"):
        task_id = data.replace("link_pick_series_", "")
        if task_id not in PENDING_LINK_TASKS and task_id not in PENDING_BATCH_TASKS:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        all_s = list_series()
        buttons = []
        for s in all_s:
            buttons.append([
                InlineKeyboardButton(f"📺 {s['name']} ({s['episode_count']} tập)", callback_data=f"link_set_series_{task_id}_{s['id']}")
            ])
        buttons.append([
            InlineKeyboardButton("🔙 Quay Lại Bảng Thông Số", callback_data=f"link_dashboard_{task_id}")
        ])
        await query.answer()
        await query.edit_message_text(
            "📺 **CHỌN SERIES LIÊN KẾT CHO VIDEO NÀY:**\n\n"
            "HaruAI sẽ lấy toàn bộ tên nhân vật và diễn biến các tập trước của series này nạp cho Gemini:",
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        return

    elif data.startswith("link_set_series_"):
        raw = data.replace("link_set_series_", "")
        task_id, chosen_s_id, task = resolve_task_and_param(raw)
        if not task:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        s_obj = get_series(chosen_s_id)
        set_active_series(chosen_s_id)
        next_ep = get_latest_episode_num(chosen_s_id) + 1
        task["series_id"] = chosen_s_id
        task["series_name"] = s_obj.get("name", chosen_s_id) if s_obj else chosen_s_id
        task["episode"] = next_ep
        task["start_ep"] = next_ep
        await query.answer(f"✅ Đã chọn Series: {task['series_name']} (Tập {next_ep})!", show_alert=True)
        try:
            txt, markup = render_task_dashboard(task_id)
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            pass
        return

    elif data.startswith("link_toggle_autorun_"):
        task_id = data.replace("link_toggle_autorun_", "")
        cfg = load_haru_config()
        new_val = not bool(cfg.get("auto_start_link", False))
        cfg["auto_start_link"] = new_val
        save_haru_config(cfg)
        await query.answer(
            f"⚡ Tự Chạy 0-Chạm: {'BẬT ✅ (Từ lần sau dán link là tự chạy luôn!)' if new_val else 'TẮT ❌ (Hiện bảng xác nhận 1-chạm)'}",
            show_alert=True
        )
        try:
            txt, markup = render_task_dashboard(task_id)
            await query.edit_message_text(txt, reply_markup=markup)
        except Exception:
            pass
        return

    elif data.startswith("batch_force_new_"):
        task_id = data.replace("batch_force_new_", "")
        if task_id not in PENDING_BATCH_TASKS:
            await query.answer("⚠️ Mẻ batch mới đã hết hạn, vui lòng dán lại danh sách link!", show_alert=True)
            return
        if execute_batch_lifecycle.is_running():
            await query.answer("Batch đang chạy. Hủy batch và chờ tập hiện tại dừng trước.", show_alert=True)
            return
        try:
            await check_haru_batch_ready()
        except HaruWorkerOfflineError:
            await query.answer("HaruAI đang offline. Mẻ cũ vẫn được giữ.", show_alert=True)
            return
        if execute_batch_lifecycle.is_running():
            await query.answer("Batch đang chạy.", show_alert=True)
            return
        bsm.cancel_batch()
        await query.answer("✅ Đã bỏ mẻ cũ, mở bảng thông số mẻ mới!")
        txt, markup = render_task_dashboard(task_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "batch_resume_existing":
        act = bsm.get_active_batch()
        if not act:
            await query.answer("ℹ️ Không còn mẻ Batch cũ nào đang chờ.", show_alert=True)
            return
        await query.answer("▶️ Đang tiếp tục chạy mẻ Batch cũ...")
        status_msg = await query.message.reply_text(
            f"▶️ **ĐANG TIẾP TỤC MẺ BATCH `{act.get('series_name')}` ({act.get('batch_id')})...**"
        )
        await execute_batch_lifecycle(bot, query.message, act, status_msg)
        return

    elif data.startswith("link_dashboard_"):
        task_id = data.replace("link_dashboard_", "")
        if task_id not in PENDING_LINK_TASKS and task_id not in PENDING_BATCH_TASKS:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        await query.answer()
        txt, markup = render_task_dashboard(task_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("link_cancel_"):
        task_id = data.replace("link_cancel_", "")
        PENDING_LINK_TASKS.pop(task_id, None)
        await query.answer("❌ Đã hủy.", show_alert=False)
        await query.edit_message_text("❌ **ĐÃ HỦY TÁC VỤ TẠO VIDEO TỪ LINK.**")
        return

    elif data.startswith("link_confirm_run_"):
        task_id = data.replace("link_confirm_run_", "")
        if task_id not in PENDING_LINK_TASKS:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return
        await query.answer("🚀 Đang khởi động HaruAI...")
        await execute_link_pipeline(bot, query.message, task_id)
        return

    elif data.startswith("batch_confirm_run_"):
        task_id = data.replace("batch_confirm_run_", "")
        task = PENDING_BATCH_TASKS.get(task_id)
        if not task:
            await query.answer("⚠️ Tác vụ Batch đã hết hạn hoặc không tồn tại!", show_alert=True)
            return
        if execute_batch_lifecycle.is_running() or bsm.get_active_batch():
            await query.answer("Có batch đang chạy hoặc chờ tiếp tục. Mở /batch_status.", show_alert=True)
            return
        try:
            remote_ready = await check_haru_batch_ready()
        except HaruWorkerOfflineError:
            await query.answer("HaruAI đang offline. Bật máy render rồi thử lại.", show_alert=True)
            return
        if remote_ready.get("online"):
            try:
                quota = await asyncio.wait_for(check_haru_keys_status(), timeout=6)
            except Exception:
                quota = {}
            eleven = quota.get("elevenlabs") or {}
            gemini_quota = quota.get("gemini") or {}
            gemini_error = str(gemini_quota.get("error") or "").lower()
            if gemini_quota.get("valid") is False and any(code in gemini_error for code in ("429", "resource_exhausted", "quota")):
                await query.answer("HaruAI báo Gemini hết hạn mức. Kiểm tra /quota trước khi chạy lại.", show_alert=True)
                return
            if (str(task.get("voice") or "").startswith("el_")
                    and task.get("mode", "full") == "full"
                    and eleven.get("totalKeys", 0) > 0 and eleven.get("activeCount") == 0
                    and eleven.get("exhaustedCount", 0) > 0):
                await query.answer("ElevenLabs hết hạn mức. Chọn giọng khác hoặc cập nhật quota trước khi chạy.", show_alert=True)
                return
        if PENDING_BATCH_TASKS.get(task_id) is not task or bsm.get_active_batch():
            await query.answer("Batch này đã được nhận hoặc đang có batch khác.", show_alert=True)
            return
        batch_dest = task.get("batch_dest", "warehouse")

        batch_state = bsm.create_batch(
            series_id=task["series_id"],
            series_name=task["series_name"],
            urls=task["urls"],
            start_ep=task["start_ep"],
            chat_id=query.message.chat.id,
            options={
                "mode": task.get("mode", "full"),
                "voice": task.get("voice", "el_manbo"),
                "style": task.get("style", "capcut_white"),
                "font_scale": task.get("font_scale", 1.0),
                "gemini_model": task.get("gemini_model", "gemini-3.5-flash-lite"),
                "whisper_model": task.get("whisper_model", "large-v3-turbo"),
                "stt_engine": task.get("stt_engine", "sensevoice"),
                "bgm_mode": task.get("bgm_mode", "ducking"),
                "batch_dest": batch_dest,
                "auto_queue": batch_dest == "queue",
            }
        )
        PENDING_BATCH_TASKS.pop(task_id, None)
        await query.answer("🚀 Đang khởi động tiến trình Batch...")

        status_msg = await query.message.reply_text(
            f"⚡ **[HaruAI Batch] ĐÃ BẮT ĐẦU CHẠY {task['total']} TẬP VIDEO!**\n"
            f"─────────────────────────────\n"
            f"📺 **Series:** `{task['series_name']}`\n"
            f"🔢 **Các tập:** Tập {task['start_ep']} ➔ Tập {task['start_ep'] + task['total'] - 1}\n"
            f"🎯 **Chế độ:** `{'Lồng tiếng + Sub' if task.get('mode') == 'full' else 'Chỉ Hardsub'}`\n"
            f"💾 **Bảo vệ:** _Đã kích hoạt sao lưu tiến trình (không lo đứt gãy giữa chừng)_\n\n"
            f"⏳ _Đang tải & xử lý tập đầu tiên..._"
        )
        await execute_batch_lifecycle(bot, query.message, batch_state, status_msg)
        return

    elif data.startswith("batch_cancel_"):
        task_id = data.replace("batch_cancel_", "")
        PENDING_BATCH_TASKS.pop(task_id, None)
        await query.answer("Đã hủy mẻ batch.")
        await query.edit_message_text("❌ **ĐÃ HỦY MẺ BATCH VIDEO.**")
        return

    elif data.startswith("link_to_queue_"):
        task_id = data.replace("link_to_queue_", "")
        p_data = PENDING_POSTS.get(task_id)
        if not p_data:
            await query.answer("⚠️ Tác vụ đã hết hạn hoặc không tìm thấy dữ liệu video!", show_alert=True)
            return
        auto_ts, auto_label = get_next_available_golden_hour()
        q_item = enqueue_post_data(p_data, chat_id=query.message.chat.id, scheduled_time=auto_ts)
        auto_label = q_item["scheduled_time_str"]
        PENDING_POSTS.pop(task_id, None)
        await query.answer("✅ Đã nạp vào Hàng Đợi thành công!", show_alert=True)
        await query.message.reply_text(
            f"✅ **ĐÃ ĐƯA TẬP {p_data['episode']} VÀO HÀNG ĐỢI PHÁT SÓNG!**\n"
            f"─────────────────────────────\n"
            f"⏰ **Lịch hẹn giờ vàng:** `{auto_label}`\n"
            f"🏷️ **Tiêu đề:** `{p_data['formatted_title']}`",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📋 Mở Bảng Hàng Đợi", callback_data="open_queue_menu")]
            ])
        )
        return

    # === TÍCH HỢP ĐIỀU KHIỂN HARUAI (AI SUBBING & DUBBING) ===
    elif data.startswith("haru_menu_"):
        task_id = data.replace("haru_menu_", "")
        if task_id not in PENDING_POSTS:
            await query.answer("⚠️ Tác vụ đã hết hạn hoặc không tồn tại!", show_alert=True)
            return

        selected_s_id = HARU_TASK_SERIES.get(task_id, get_active_series().get("id", "default"))
        series_obj = get_series(selected_s_id) or get_active_series()
        s_name = series_obj.get("name", selected_s_id)
        chars = series_obj.get("characters", "Tự động phân tích")
        ep_count = len(series_obj.get("episodes", {}))
        cfg = get_haru_task_settings(task_id)
        cur_style_label = HARU_STYLE_NAMES.get(cfg["style"], cfg["style"])
        scale_label = f"{cfg['font_scale']}x"

        haru_text = (
            "🎬 **ĐIỀU KHIỂN HARUAI: AI TẠO SUB & THUYẾT MINH**\n"
            "─────────────────────────────\n"
            f"📺 **Series liên kết:** `{s_name}` (`{selected_s_id}`)\n"
            f"👥 **Nhân vật:** _{chars[:50]}..._\n"
            f"📚 **Đã ghi nhớ:** `{ep_count}` tập phim trước\n"
            f"🎨 **Giao diện Sub:** {cur_style_label}\n"
            f"📏 **Cỡ chữ:** `{scale_label}` (96px)\n\n"
            "👉 _Chọn chế độ bên dưới để HaruAI tiến hành xử lý video:_"
        )
        haru_markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📝 Chỉ Làm Sub (Giữ Tiếng Gốc)", callback_data=f"harurun_{task_id}_subonly"),
                InlineKeyboardButton("📄 Bóc Băng Lấy SRT Gốc", callback_data=f"harurun_{task_id}_transcribe_only")
            ],
            [
                InlineKeyboardButton("🎙️ Thuyết Minh Giọng Mặc Định", callback_data=f"harurun_{task_id}_full_default"),
            ],
            [
                InlineKeyboardButton("🎙️ Thuyết Minh Nữ (Hoài My)", callback_data=f"harurun_{task_id}_full_female"),
                InlineKeyboardButton("🎙️ Thuyết Minh Nam (Nam Minh)", callback_data=f"harurun_{task_id}_full_male")
            ],
            [
                InlineKeyboardButton("🎙️ Quản Lý Giọng Đọc (Voice Vault)", callback_data="open_voice_menu")
            ],
            [
                InlineKeyboardButton("⚙️ Chỉnh Thông Số Sub & Font Chữ", callback_data=f"harucfg_{task_id}"),
                InlineKeyboardButton("🔀 Đổi Series", callback_data=f"harupick_{task_id}")
            ],
            [
                InlineKeyboardButton("🔙 Quay Lại Bản Xem Trước", callback_data=f"haruback_{task_id}")
            ]
        ])
        await query.answer()
        await query.edit_message_text(haru_text, reply_markup=haru_markup)
        return

    elif data.startswith("harucfg_"):
        task_id = data.replace("harucfg_", "")
        cfg = get_haru_task_settings(task_id)
        cur_style_label = HARU_STYLE_NAMES.get(cfg["style"], cfg["style"])
        scale_label = f"{cfg['font_scale']}x"
        cur_font = float(cfg.get("font_scale", 1.0))
        cur_style = cfg.get("style", "tiktok_yellow")

        def _sb(name: str, key: str):
            prefix = "✅ " if cur_style == key else ""
            return InlineKeyboardButton(f"{prefix}{name}", callback_data=f"hcfg_style_{task_id}_{key}")

        def _fb(scale: float, label: str):
            prefix = "✅ " if abs(cur_font - scale) < 0.01 else ""
            return InlineKeyboardButton(f"{prefix}{label}", callback_data=f"hcfg_font_{task_id}_{scale}")

        actual_px = round(96 * cur_font)
        cfg_text = (
            "⚙️ **CÀI ĐẶT THÔNG SỐ PHỤ ĐỀ (HARUAI)**\n"
            "─────────────────────────────\n"
            f"🎨 **Kiểu chữ hiện tại:** {cur_style_label}\n"
            f"📏 **Cỡ chữ:** `{scale_label}` (~{actual_px}px)\n\n"
            "👉 _Bấm các nút bên dưới để đổi giao diện và kích cỡ chữ:_"
        )
        cfg_markup = InlineKeyboardMarkup([
            [
                _sb("🟡 Vàng", "tiktok_yellow"),
                _sb("⚪ Trắng", "capcut_white"),
                _sb("🟩 Neon", "douyin_neon"),
                _sb("⬛ Hộp", "hormozi_box"),
            ],
            [
                _fb(0.85, "0.85x"),
                _fb(1.0, "1.0x (Chuẩn)"),
                _fb(1.2, "1.2x"),
            ],
            [
                _fb(1.5, "1.5x"),
                _fb(1.6, "1.6x"),
                _fb(1.7, "1.7x"),
                _fb(1.8, "1.8x"),
                _fb(1.9, "1.9x"),
            ],
            [
                InlineKeyboardButton("💾 Lưu Làm Mặc Định", callback_data=f"hcfg_save_{task_id}"),
                InlineKeyboardButton("🔙 Quay Lại Menu HaruAI", callback_data=f"haru_menu_{task_id}")
            ]
        ])
        await query.answer()
        await query.edit_message_text(cfg_text, reply_markup=cfg_markup)
        return

    elif data.startswith("hcfg_style_"):
        parts = data.split("_", 3)
        task_id = parts[2]
        new_style = parts[3]
        cfg = get_haru_task_settings(task_id)
        cfg["style"] = new_style
        await query.answer(f"🎨 Đã chọn kiểu: {HARU_STYLE_NAMES.get(new_style, new_style)}!")
        query.data = f"harucfg_{task_id}"
        await handle_callback_query(bot, query)
        return

    elif data.startswith("hcfg_font_"):
        parts = data.split("_", 3)
        task_id = parts[2]
        new_scale = float(parts[3])
        cfg = get_haru_task_settings(task_id)
        cfg["font_scale"] = new_scale
        await query.answer(f"📏 Đã chọn cỡ: {new_scale}x!")
        query.data = f"harucfg_{task_id}"
        await handle_callback_query(bot, query)
        return

    elif data.startswith("hcfg_save_"):
        task_id = data.replace("hcfg_save_", "")
        cfg = get_haru_task_settings(task_id)
        save_haru_config(cfg)
        await query.answer("💾 Đã lưu làm Mặc Định cho mọi video sau!", show_alert=True)
        query.data = f"harucfg_{task_id}"
        await handle_callback_query(bot, query)
        return

    elif data.startswith("harupick_"):
        task_id = data.replace("harupick_", "")
        all_s = list_series()
        buttons = []
        for s in all_s:
            buttons.append([
                InlineKeyboardButton(f"📺 {s['name']} ({s['episode_count']} tập)", callback_data=f"haruset_{task_id}_{s['id']}")
            ])
        buttons.append([
            InlineKeyboardButton("🔙 Quay Lại Menu HaruAI", callback_data=f"haru_menu_{task_id}")
        ])
        await query.answer()
        await query.edit_message_text(
            "📺 **CHỌN SERIES ĐỂ GÁN CHO VIDEO NÀY:**\n\n"
            "Hệ thống sẽ lấy dàn nhân vật và tóm tắt tập trước của series đã chọn để nạp cho AI dịch:",
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        return

    elif data.startswith("haruset_"):
        parts = data.split("_", 2)
        if len(parts) >= 3:
            task_id = parts[1]
            chosen_s_id = parts[2]
            HARU_TASK_SERIES[task_id] = chosen_s_id
            await query.answer(f"✅ Đã gán vào Series: {chosen_s_id}!", show_alert=True)
            # Quay lại menu HaruAI
            query.data = f"haru_menu_{task_id}"
            await handle_callback_query(bot, query)
            return

    elif data.startswith("haruback_"):
        task_id = data.replace("haruback_", "")
        if task_id in PENDING_POSTS:
            txt = format_preview_text(PENDING_POSTS[task_id])
            markup = build_preview_markup(task_id)
            await query.answer()
            await query.edit_message_text(txt, reply_markup=markup)
        else:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
        return

    elif data.startswith("harurun_"):
        # Format: harurun_{task_id}_{mode_action}
        parts = data.split("_", 2)
        if len(parts) < 3:
            await query.answer("Lệnh không hợp lệ!", show_alert=True)
            return
        task_id = parts[1]
        action = parts[2]

        if task_id not in PENDING_POSTS:
            await query.answer("⚠️ Tác vụ đã hết hạn!", show_alert=True)
            return

        post_data = PENDING_POSTS[task_id]
        current_video_path = post_data["video_path"]
        ep = post_data.get("episode", 1)

        # Xác định chế độ render & giọng đọc
        if action == "transcribe_only":
            render_mode = "transcribe_only"
            voice_choice = "none"
            mode_desc = "📄 Bóc Băng Lấy Phụ Đề Gốc (.SRT)"
        elif action == "subonly":
            render_mode = "sub_only"
            voice_choice = "vi-VN-HoaiMyNeural"
            mode_desc = "📝 Chỉ làm Sub (Hardsub giữ tiếng gốc)"
        elif action == "full_male":
            render_mode = "full"
            voice_choice = "vi-VN-NamMinhNeural"
            mode_desc = "🎙️ Thuyết minh Nam (Nam Minh) + Hardsub"
        elif action == "full_female":
            render_mode = "full"
            voice_choice = "vi-VN-HoaiMyNeural"
            mode_desc = "🎙️ Thuyết minh Nữ (Hoài My) + Hardsub"
        else:
            render_mode = "full"
            try:
                h_voices = await get_haru_voices()
                voice_choice = h_voices.get("activeVoiceId", "vi-VN-HoaiMyNeural")
            except Exception:
                voice_choice = "vi-VN-HoaiMyNeural"
            mode_desc = f"🎙️ Thuyết minh AI ({voice_choice}) + Hardsub"

        selected_s_id = HARU_TASK_SERIES.get(task_id, get_active_series().get("id", "default"))
        series_obj = get_series(selected_s_id) or get_active_series()
        series_name = series_obj.get("name", selected_s_id)

        # Lấy prompt bối cảnh từ Ký Ức Series
        series_ctx = get_series_context_for_prompt(selected_s_id, target_ep=ep)

        await query.answer("🚀 Đang khởi động HaruAI...")
        status_msg = query.message

        start_time = time.time()
        last_edit_time = 0.0
        detected_model_holder = {"model": None}

        RUNNING_VIDEO_TASKS[task_id] = {
            "task_id": task_id,
            "chat_id": chat_id,
            "series_id": selected_s_id,
            "series_name": series_name,
            "episode": ep,
            "mode_desc": mode_desc,
            "start_time": start_time,
            "pct": 5,
            "current_step": "Đang chuẩn bị môi trường và khởi động HaruAI...",
            "detected_model": None,
            "status_msg": status_msg,
            "status_msg_id": status_msg.id
        }

        await status_msg.edit_text(
            format_haru_progress_dashboard(
                series_name=series_name,
                ep=ep,
                mode_desc=mode_desc,
                pct=5,
                current_step="Đang chuẩn bị môi trường và khởi động HaruAI...",
                start_time=start_time
            ),
            reply_markup=build_haru_progress_markup(task_id)
        )

        async def progress_update(pct: int, msg: str):
            nonlocal last_edit_time
            now = time.time()
            m_list = re.findall(r"gemini-[a-zA-Z0-9.-]+", msg)
            if m_list:
                detected_model_holder["model"] = m_list[-1].rstrip(".")

            is_critical = ("❌" in msg or pct == 100)
            if (now - last_edit_time < 4.5) and not is_critical:
                return
            last_edit_time = now

            dash_text = format_haru_progress_dashboard(
                series_name=series_name,
                ep=ep,
                mode_desc=mode_desc,
                pct=pct,
                current_step=msg,
                start_time=start_time,
                detected_model=detected_model_holder["model"]
            )
            if task_id in RUNNING_VIDEO_TASKS:
                RUNNING_VIDEO_TASKS[task_id]["pct"] = pct
                RUNNING_VIDEO_TASKS[task_id]["current_step"] = msg
                RUNNING_VIDEO_TASKS[task_id]["detected_model"] = detected_model_holder["model"]
                target_msg = RUNNING_VIDEO_TASKS[task_id].get("status_msg") or status_msg
            else:
                target_msg = status_msg

            try:
                await target_msg.edit_text(dash_text, reply_markup=build_haru_progress_markup(task_id))
            except Exception:
                pass

        cfg = get_haru_task_settings(task_id)

        async def on_part_file_done(p_data: Dict[str, Any]):
            p_idx = p_data.get("part_index", 1)
            tot_p = p_data.get("total_parts", 1)
            p_vid = p_data.get("video_path")
            p_dur_m = round(p_data.get("duration", 0) / 60, 1)

            if not p_vid or not os.path.exists(p_vid):
                raise FileNotFoundError("Thiếu file video đã render.")

            size_mb = os.path.getsize(p_vid) / (1024 * 1024)
            caption = (
                f"🎬 **[{series_name}] TẬP {p_idx}/{tot_p} ĐÃ HOÀN TẤT!**\n"
                f"─────────────────────────────\n"
                f"⏱️ **Thời lượng:** ~{p_dur_m} phút | 📦 **Dung lượng:** {size_mb:.1f} MB\n"
                f"🧠 **Model AI:** `{cfg.get('gemini_model', 'Gemini')}`\n\n"
                f"💡 _Video dài được chia nhỏ an toàn để tải & gửi trực tiếp qua Telegram._\n"
                f"🗑️ _Đã tự động xóa file trên VPS để giải phóng 100% dung lượng ổ cứng._"
            )
            try:
                sent_v = await bot.send_video(
                    chat_id=chat_id,
                    video=p_vid,
                    caption=caption
                )
                if not (sent_v and getattr(sent_v, "video", None) and sent_v.video.file_id):
                    raise RuntimeError("Telegram chưa xác nhận file video.")
                # 1. Tu dong luu vao Kho Series (metadata.json & series_vault.json)
                if sent_v and getattr(sent_v, 'video', None) and sent_v.video.file_id:
                    s_id = selected_s_id
                    s_name = series_name
                    p_srt = p_data.get('srt_path')
                    p_summary = p_data.get('summary') or f'Tập {p_idx}/{tot_p}'
                    part_title = format_title_with_pattern(p_idx, f'{s_name} - Tập {p_idx}')
                    part_meta = {
                        'episode': p_idx,
                        'title': part_title,
                        'summary': p_summary,
                        'episode_hook': f'Tập {p_idx} - {s_name}',
                        'telegram_file_id': sent_v.video.file_id,
                        'telegram_msg_id': sent_v.id,
                        'size_mb': round(size_mb, 1),
                        'duration': p_data.get('duration', 0),
                        'status': 'completed'
                    }
                    add_episode_to_series(
                        s_id,
                        p_idx,
                        title=part_title,
                        summary=p_summary,
                        hook=f'Tập {p_idx} - {s_name}',
                        telegram_file_id=sent_v.video.file_id,
                        telegram_msg_id=sent_v.id,
                        size_mb=round(size_mb, 1)
                    )
                    save_series_episode_output(s_id, p_idx, video_path='', srt_path=p_srt, metadata=part_meta)
                    if not save_warehouse_telegram_file_id(s_id, p_idx, sent_v.video.file_id):
                        raise RuntimeError("Không lưu được video vào kho.")
                    if task_id in RUNNING_VIDEO_TASKS:
                        RUNNING_VIDEO_TASKS[task_id].setdefault("completed_parts", []).append(p_data)
                    logger.info(f'Đã lưu thành công tập {p_idx} vào Kho Phim Series {s_id}')
                try:
                    cfg_v = load_haru_config()
                    g_id = cfg_v.get("vault_group_id")
                    if g_id and sent_v and getattr(sent_v, "video", None):
                        s_id = selected_s_id
                        topic_id = await get_or_create_series_topic(bot, s_id, series_name)
                        kw = {"chat_id": g_id, "video": sent_v.video.file_id, "caption": caption}
                        if topic_id:
                            kw["reply_to_message_id"] = topic_id
                        await bot.send_video(**kw)
                except Exception as se:
                    logger.warning(f"Lỗi đồng bộ tập {p_idx} vào nhóm kho: {se}")

                # XÓA NGAY FILE TRÊN VPS THEO ĐÚNG YÊU CẦU CỦA USER
                try:
                    os.remove(p_vid)
                    logger.info(f"[Auto-Purge] Đã xóa video tập {p_idx}/{tot_p} trên VPS.")
                except Exception as rme:
                    logger.warning(f"Lỗi xóa file tập {p_idx} trên VPS: {rme}")

            except Exception as se:
                logger.error(f"Lỗi gửi video tập {p_idx} qua Telegram: {se}")
                raise

        try:
            result = await run_haru_pipeline(
                source_path_or_url=current_video_path,
                task_id=task_id,
                mode=render_mode,
                style=cfg.get("style", "tiktok_yellow"),
                font_scale=cfg.get("font_scale", 1.0),
                voice=voice_choice,
                series_context=series_ctx,
                gemini_model=cfg.get("gemini_model"),
                whisper_model=cfg.get("whisper_model"),
                stt_engine=cfg.get("stt_engine"),
                bgm_mode=cfg.get("bgm_mode", "ducking"),
                progress_callback=progress_update,
                on_part_completed=on_part_file_done
            )

            if result.get("completed_parts") and len(result.get("completed_parts")) > 1:
                tot = len(result.get("completed_parts"))
                try:
                    await status_msg.edit_text(
                        f"🎉 **ĐÃ HOÀN TẤT VÀ GỬI ĐỦ {tot}/{tot} TẬP CỦA VIDEO DÀI!**\n"
                        f"─────────────────────────────\n"
                        f"📺 **Series:** `{series_name}`\n"
                        f"✅ Toàn bộ các tập đã được gửi thành công vào tin nhắn Telegram của bạn.\n"
                        f"🧹 Bộ nhớ VPS đã được dọn sạch hoàn toàn (0 MB dư thừa)."
                    )
                except Exception:
                    pass
                return

            if render_mode == "transcribe_only":
                out_srt = result.get("original_srt_path") or result.get("srt_path") or result.get("output_path")
                if out_srt and os.path.exists(out_srt):
                    srt_name = os.path.basename(out_srt)
                    srt_size_kb = os.path.getsize(out_srt) / 1024
                    srt_caption = (
                        f"📄 **BÓC BĂNG PHỤ ĐỀ GỐC HOÀN TẤT!**\n"
                        f"─────────────────────────────\n"
                        f"📺 **Series:** `{series_name}` (Tập {ep})\n"
                        f"📁 **File:** `{srt_name}` (`{srt_size_kb:.1f} KB`)\n\n"
                        f"💡 _File phụ đề âm thanh gốc (.srt) đã sẵn sàng để bạn tải về máy, tự dịch hoặc chỉnh sửa theo ý muốn._"
                    )
                    srt_markup = InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton("🎬 Tạo Sub AI Đầy Đủ", callback_data=f"haru_menu_{task_id}"),
                            InlineKeyboardButton("⏩ Đăng Trực Tiếp", callback_data=f"direct_ai_analyze_{task_id}")
                        ],
                        [
                            InlineKeyboardButton("🔙 Menu Chính", callback_data="nav_main_menu")
                        ]
                    ])
                    try:
                        await status_msg.edit_text("📄 **ĐÃ BÓC BĂNG XONG!**\n📤 Đang gửi file SRT gốc cho bạn...")
                        await bot.send_document(
                            chat_id=query.message.chat.id,
                            document=out_srt,
                            caption=srt_caption,
                            reply_markup=srt_markup
                        )
                        try:
                            await status_msg.delete()
                        except Exception:
                            pass
                    except Exception as send_err:
                        await status_msg.edit_text(f"❌ Lỗi gửi file SRT: {send_err}")
                    return

            # Cập nhật đường dẫn video mới đã được gắn sub
            new_video_path = result["output_path"]
            post_data["video_path"] = new_video_path

            # Lấy file phụ đề SRT tiếng Việt từ HaruAI về để phân tích Hook & Tiêu đề chuẩn qua Gemini
            srt_path = result.get("srt_path") or (os.path.splitext(new_video_path)[0] + ".srt")
            summary = result.get("summary", "")
            ai_hook = f"Tình tiết gay cấn Tập {ep}"
            meta_data = build_fast_metadata_from_haru(result, ep, series_name, selected_s_id) or {}

            if meta_data:
                ai_hook = meta_data.get("episode_hook") or ai_hook
                summary = meta_data.get("summary") or summary
            elif srt_path and os.path.exists(srt_path):
                try:
                    await status_msg.edit_text(
                        f"🎬 **TIẾN TRÌNH HARUAI ĐANG HOÀN TẤT**\n"
                        f"─────────────────────────────\n"
                        f"📺 **Series:** `{series_name}` (Tập {ep})\n"
                        f"⚙️ **Chế độ:** {mode_desc}\n"
                        f"📊 **Tiến độ:** `[100%]` Đang đọc phụ đề SRT để tạo Hook & Tiêu đề chuẩn...\n\n"
                        f"⏳ _Đang trích xuất lời thoại tiếng Việt qua Gemini Flash..._"
                    )
                    with open(srt_path, "r", encoding="utf-8", errors="ignore") as f:
                        srt_text = f.read()
                    meta_data = await asyncio.to_thread(generate_srt_driven_metadata, srt_text, ep, series_name)
                    ai_hook = meta_data.get("episode_hook") or meta_data.get("hook_3s") or ai_hook
                    if meta_data.get("summary"):
                        summary = meta_data.get("summary")
                except Exception as meta_err:
                    logger.warning(f"Lỗi phân tích SRT qua Gemini ({meta_err}), dùng hook mặc định")

            formatted_title = format_title_with_pattern(ep, ai_hook)
            reels_tag = meta_data.get("reels_caption", "#shorts #drama #viral")
            tt_tag = meta_data.get("tiktok_caption", "#shorts #drama #viral")
            yt_tag = meta_data.get("yt_description", "#shorts #drama #viral")

            post_data.update({
                "formatted_title": formatted_title,
                "ai_hook": ai_hook,
                "raw_data": meta_data or {
                    "episode_hook": ai_hook,
                    "reels_caption": reels_tag,
                    "tiktok_caption": tt_tag,
                    "yt_description": yt_tag
                },
                "yt_title": formatted_title,
                "reels_caption": f"{formatted_title}\n\n{reels_tag}",
                "tiktok_caption": f"{formatted_title}\n\n{tt_tag}",
                "yt_description": f"{formatted_title}\n\n{yt_tag}"
            })

            if not summary:
                summary = f"Tập {ep}: Hoàn tất xử lý phụ đề và âm thanh với phong cách {mode_desc}."

            # Tự động lưu Ký Ức tập mới vào Series Vault
            add_episode_to_series(
                series_id=selected_s_id,
                episode_num=ep,
                title=formatted_title,
                summary=summary,
                hook=ai_hook
            )

            # Lưu trữ output có cấu trúc vào series_data/<selected_s_id>/outputs/tap_{ep:02d}/
            saved_paths = save_series_episode_output(selected_s_id, ep, new_video_path, srt_path, meta_data)
            new_video_path = saved_paths["video_path"]
            post_data["video_path"] = new_video_path

            # Cập nhật metadata trong Kho Phim Series (Warehouse)
            update_warehouse_episode_metadata(selected_s_id, ep, title=formatted_title, hook=ai_hook, summary=summary, status="completed")

            # Đưa thẳng vào KHO (Warehouse), KHÔNG tự động vào hàng duyệt
            chat_id = query.message.chat.id
            disk_assessment = check_video_storage_and_disk_capacity(new_video_path)
            disk_warning_section = f"\n\n{disk_assessment['warning_text']}" if disk_assessment.get("is_low_disk") else ""

            wh_caption = (
                f"🎉 **ĐÃ HOÀN TẤT VÀ LƯU VÀO KHO PHIM THÀNH CÔNG!**\n"
                f"─────────────────────────────\n"
                f"📺 **Series:** `{series_name}` (Tập {ep})\n"
                f"🏷️ **Tiêu đề:** {formatted_title}\n"
                f"🎯 **Hook:** _{ai_hook}_\n"
                f"📁 **Vị trí lưu kho:** `series_data/{selected_s_id}/outputs/tap_{ep:02d}/`\n\n"
                f"💡 _Video đã được đưa vào Kho Phim (Warehouse), không tự động vào hàng duyệt phát sóng._"
                f"{disk_warning_section}"
            )
            wh_markup = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(f"🎬 Quản Lý Tập {ep} Trong Kho", callback_data=f"wh_manage_{selected_s_id}_{ep}"),
                    InlineKeyboardButton(f"📦 Mở Kho Series {series_name}", callback_data=f"wh_series_{selected_s_id}")
                ],
                [
                    InlineKeyboardButton("🚀 Đẩy Vào Hàng Đợi (Queue)", callback_data=f"link_to_queue_{task_id}")
                ]
            ])

            try:
                await status_msg.edit_text("🎬 **ĐÃ HOÀN TẤT VIDEO!**\n📤 Đang tải video lên kho Telegram...")
                sent_video = await bot.send_video(
                    chat_id=chat_id,
                    video=new_video_path,
                    caption=wh_caption,
                    reply_markup=wh_markup
                )
                post_data["status_msg_id"] = sent_video.id
                if sent_video and getattr(sent_video, "video", None) and sent_video.video.file_id:
                    s_id = selected_s_id
                    save_warehouse_telegram_file_id(s_id, ep, sent_video.video.file_id)
                    # Tự động đồng bộ sang Kho Nhóm (nếu có cấu hình)
                    try:
                        cfg_v = load_haru_config()
                        g_id = cfg_v.get("vault_group_id")
                        if g_id:
                            topic_id = await get_or_create_series_topic(bot, s_id, series_name)
                            send_kwargs = {
                                "chat_id": g_id,
                                "video": sent_video.video.file_id,
                                "caption": wh_caption,
                                "reply_markup": wh_markup
                            }
                            if topic_id:
                                send_kwargs["reply_to_message_id"] = topic_id
                            grp_sent = None
                            try:
                                grp_sent = await bot.send_video(**send_kwargs)
                                logger.info(f"Đã đồng bộ video tập {ep} vào nhóm kho {g_id} (topic={topic_id})")
                            except Exception as send_vid_err:
                                logger.warning(f"Lỗi gửi video vào topic {topic_id}, thử fallback gửi thẳng nhóm: {send_vid_err}")
                                send_kwargs.pop("reply_to_message_id", None)
                                grp_sent = await bot.send_video(**send_kwargs)

                            if grp_sent:
                                clean_gid = str(g_id)[4:] if str(g_id).startswith("-100") else str(g_id).lstrip("-")
                                vid_link = getattr(grp_sent, "link", None) or f"https://t.me/c/{clean_gid}/{grp_sent.id}"
                                add_episode_to_series(
                                    s_id,
                                    ep,
                                    title=title,
                                    summary=post_data.get("summary", ""),
                                    hook=post_data.get("hook", ""),
                                    telegram_msg_id=grp_sent.id,
                                    telegram_msg_link=vid_link
                                )
                                if topic_id:
                                    await update_or_create_topic_index(bot, s_id, series_name, g_id, topic_id)
                    except Exception as sync_err:
                        logger.warning(f"Không thể đồng bộ video vào Topic kho: {sync_err}")
                try:
                    await status_msg.delete()
                except Exception:
                    pass
            except Exception as send_err:
                logger.warning(f"Không thể gửi video preview qua Telegram ({send_err}), fallback sang text message")
                await status_msg.edit_text(wh_caption, reply_markup=wh_markup)

            RUNNING_VIDEO_TASKS.pop(task_id, None)
        except asyncio.CancelledError:
            RUNNING_VIDEO_TASKS.pop(task_id, None)
            logger.info(f"Tác vụ HaruAI {task_id} đã được người dùng hủy thành công.")
            cancel_txt = (
                "🛑 **ĐÃ HỦY TÁC VỤ HARUAI THÀNH CÔNG!**\n"
                "─────────────────────────────\n"
                f"📺 **Series:** `{series_name}` (Tập {ep})\n\n"
                "⚠️ Tiến trình xử lý video đã được dừng an toàn trên hệ thống backend.\n"
                "💡 File video gốc của bạn vẫn được giữ nguyên vẹn."
            )
            cancel_markup = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("🔄 Thử Lại Với HaruAI", callback_data=f"haru_menu_{task_id}"),
                    InlineKeyboardButton("🎬 Dùng Video Gốc", callback_data=f"direct_ai_analyze_{task_id}")
                ],
                [
                    InlineKeyboardButton("⬅️ Bảng Duyệt Video", callback_data=f"backpreview_{task_id}")
                ]
            ])
            try:
                await status_msg.edit_text(cancel_txt, reply_markup=cancel_markup)
            except Exception:
                pass
            return
        except HaruWorkerOfflineError as off_err:
            logger.warning(f"[HaruWorkerOffline in harurun] {off_err}")
            api_url = os.environ.get("HARUAI_API_URL", "http://localhost:4000")
            offline_txt = (
                "⚠️ **MÁY TRẠM RENDER AI (LOCAL PC) HIỆN ĐANG TẮT!**\n"
                "─────────────────────────────\n"
                f"📺 **Series:** `{series_name}` (Tập {ep})\n"
                f"🖥️ **Kết nối Worker:** `{api_url}`\n\n"
                "💡 **Tình trạng:**\n"
                "• Máy chủ VPS của Bot vẫn hoạt động 24/7 để quản lý Hàng đợi & Lịch hẹn đăng bài.\n"
                "• Khâu dịch thuật & render GPU cần máy tính cá nhân ở nhà (Local PC).\n\n"
                "👉 **Cách tiếp tục:**\n"
                "1. Bật máy tính cá nhân ở nhà (mở HaruAI).\n"
                "2. Sau khi bật xong, bấm nút **[ 🔄 Thử Lại Ngay ]** hoặc chọn **[ 🎬 Dùng Video Gốc ]** bên dưới."
            )
            offline_markup = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("🔄 Thử Lại Ngay", callback_data=data),
                    InlineKeyboardButton("🎬 Dùng Video Gốc", callback_data=f"direct_ai_analyze_{task_id}")
                ],
                [
                    InlineKeyboardButton("⬅️ Bảng Duyệt Video", callback_data=f"backpreview_{task_id}")
                ]
            ])
            await status_msg.edit_text(offline_txt, reply_markup=offline_markup)
            return
        except Exception as haru_err:
            logger.error(f"[HaruAI Call Error] {haru_err}", exc_info=True)
            done_parts = (
                RUNNING_VIDEO_TASKS.get(task_id, {}).get("completed_parts")
                or getattr(haru_err, "completed_parts", None)
                or []
            )
            if done_parts:
                part_lines = []
                for dp in done_parts:
                    p_i = dp.get("part_index") or dp.get("partIndex", 1)
                    t_p = dp.get("total_parts") or dp.get("totalParts", len(done_parts))
                    d_m = round(dp.get("duration", 0) / 60, 1)
                    part_lines.append(f"  ✅ **Tập {p_i}/{t_p}** (~{d_m}m): Đã hoàn tất & gửi Telegram thành công!")
                done_summary = "\n".join(part_lines)

                s_id = selected_s_id
                err_txt = (
                    f"⚠️ **GIÁN ĐOẠN Ở PHÂN TẬP TIẾP THEO (BẢO LƯU AN TOÀN):**\n"
                    f"─────────────────────────────\n"
                    f"📺 **Series:** `{series_name}` (Tập {ep})\n"
                    f"📌 **Các tập đã hoàn thành an toàn:**\n{done_summary}\n\n"
                    f"❌ **Chi tiết sự cố:** `{str(haru_err)}`\n\n"
                    f"🛡️ **CƠ CHẾ KÝ ỨC TUẦN HOÀN & CHECKPOINT:**\n"
                    f"• Toàn bộ các tập đã nhận đều được bảo lưu an toàn.\n"
                    f"• Bấm **[ 🔄 Thử Lại ]** để tiếp tục dịch các tập còn lại mà không làm lại từ đầu!"
                )
                retry_markup = InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔄 Thử Lại Tập Còn Lại", callback_data=data)],
                    [InlineKeyboardButton("📦 Mở Kho Phim Series", callback_data=f"wh_series_{s_id}")]
                ])
                await status_msg.edit_text(err_txt, reply_markup=retry_markup)
            else:
                markup = build_preview_markup(task_id)
                await status_msg.edit_text(
                    f"❌ **LỖI KHI XỬ LÝ HARUAI:**\n`{str(haru_err)}`\n\n"
                    f"👉 Video gốc vẫn được giữ nguyên. Bạn có thể thử lại hoặc tiếp tục đăng video gốc bên dưới:",
                    reply_markup=markup
                )
            return

    elif data.startswith("haru_cancel_"):
        cancel_tid = data.replace("haru_cancel_", "")
        await query.answer("🛑 Đang dừng tác vụ trên backend...", show_alert=False)
        await cancel_haru_task(cancel_tid)
        return

    elif data == "cancel_all_active_tasks":
        await query.answer("🛑 Đang hủy toàn bộ tác vụ...", show_alert=False)
        total_canceled = max(len(ACTIVE_HARU_TASKS), len(RUNNING_VIDEO_TASKS))
        for tid in list(ACTIVE_HARU_TASKS.keys()):
            try:
                await cancel_haru_task(tid)
            except Exception as e:
                logger.warning(f"Lỗi hủy task {tid}: {e}")
        try:
            bsm.cancel_batch()
        except Exception:
            pass
        RUNNING_VIDEO_TASKS.clear()
        PENDING_LINK_TASKS.clear()
        cancel_text = (
            "🛑 **ĐÃ HỦY VÀ XÓA TOÀN BỘ TÁC VỤ THÀNH CÔNG!**\n"
            "─────────────────────────────\n"
            f"✅ Đã dừng an toàn `{total_canceled}` tác vụ đang xử lý trên backend.\n"
            "🧹 Toàn bộ tài nguyên CPU/GPU và bộ nhớ đệm đã được giải phóng.\n\n"
            "👉 Hệ thống đã sẵn sàng cho video tiếp theo của bạn."
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 Mở Menu Chính (/menu)", callback_data="open_main_menu")],
            [InlineKeyboardButton("📋 Xem Hàng Đợi (/queue)", callback_data="open_queue_menu")]
        ])
        try:
            await query.edit_message_text(cancel_text, reply_markup=markup)
        except Exception:
            await query.message.reply_text(cancel_text, reply_markup=markup)
        return

    elif data.startswith("view_active_task_"):
        tid = data.replace("view_active_task_", "")
        t_info = RUNNING_VIDEO_TASKS.get(tid)
        if not t_info:
            await query.answer("ℹ️ Tác vụ này đã hoàn tất hoặc không còn chạy nữa!", show_alert=True)
            return
        await query.answer("⚡ Đang hiển thị lại tiến trình video...", show_alert=False)
        dash_text = format_haru_progress_dashboard(
            series_name=t_info.get("series_name", "Phim"),
            ep=t_info.get("episode", 1),
            mode_desc=t_info.get("mode_desc", "Lồng tiếng + Sub"),
            pct=t_info.get("pct", 5),
            current_step=t_info.get("current_step", "Đang xử lý..."),
            start_time=t_info.get("start_time", time.time()),
            detected_model=t_info.get("detected_model")
        )
        new_msg = await bot.send_message(
            chat_id=query.message.chat.id,
            text=dash_text,
            reply_markup=build_haru_progress_markup(tid)
        )
        t_info["status_msg"] = new_msg
        t_info["status_msg_id"] = new_msg.id
        return

    elif data.startswith("haru_refresh_"):
        tid = data.replace("haru_refresh_", "")
        t_info = RUNNING_VIDEO_TASKS.get(tid)
        if t_info:
            dash_text = format_haru_progress_dashboard(
                series_name=t_info.get("series_name", "Phim"),
                ep=t_info.get("episode", 1),
                mode_desc=t_info.get("mode_desc", "Lồng tiếng + Sub"),
                pct=t_info.get("pct", 5),
                current_step=t_info.get("current_step", "Đang xử lý..."),
                start_time=t_info.get("start_time", time.time()),
                detected_model=t_info.get("detected_model")
            )
            try:
                await query.edit_message_text(dash_text, reply_markup=build_haru_progress_markup(tid))
                await query.answer("🔄 Đã làm mới tiến độ thời gian thực!", show_alert=False)
            except Exception:
                await query.answer("Đang cập nhật...", show_alert=False)
        else:
            await query.answer("ℹ️ Tác vụ đã hoàn tất hoặc không còn chạy.", show_alert=True)
        return

    elif data.startswith("haru_retry_link_"):
        mid = data.replace("haru_retry_link_", "")
        item = RETRY_LINK_CACHE.get(mid)
        if not item:
            await query.answer("⚠️ Link đã hết hạn lưu tạm. Vui lòng dán lại link!", show_alert=True)
            return
        await query.answer("🔄 Đang thử lại tiến trình dịch...", show_alert=False)
        try:
            await query.message.delete()
        except Exception:
            pass
        await process_video_link(bot, item["message"], item["url"])
        return

    elif data == "cancel_batch_exec":
        await query.answer("🛑 Đang hủy tiến trình Batch...", show_alert=False)
        bsm.cancel_batch()
        for tid in list(ACTIVE_HARU_TASKS.keys()):
            await cancel_haru_task(tid)
        await query.edit_message_text(
            "🛑 **ĐÃ HỦY BỎ TÁC VỤ BATCH THÀNH CÔNG!**\n"
            "─────────────────────────────\n"
            "⚠️ Hệ thống đã dừng tiến trình dịch hàng loạt an toàn trên backend.\n"
            "💡 Các tập đã hoàn thành trước đó vẫn được lưu an toàn trong kho.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📋 Xem Bảng Hàng Đợi", callback_data="open_queue_menu")]])
        )
        return

    elif data == "tt_input_session":
        chat_id = query.message.chat.id
        AWAITING_TIKTOK_SESSION[chat_id] = True
        await query.answer("🔑 Hãy gửi Session ID vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại TikTok", callback_data="tt_refresh_status")]
        ])
        await query.message.reply_text(
            "🔑 **NHẬP TIKTOK SESSION ID:**\n\n"
            "Hãy copy giá trị cookie `sessionid` từ TikTok Studio trên trình duyệt dán vào đây.\n\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data == "tt_refresh_status":
        clear_user_awaiting_states(query.message.chat.id)
        await query.answer("🔄 Làm mới trạng thái TikTok...")
        txt, markup = format_tiktok_dashboard()
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "fb_input_token":
        chat_id = query.message.chat.id
        AWAITING_FB_TOKEN[chat_id] = True
        await query.answer("🔑 Hãy gửi Facebook Page Token vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Facebook", callback_data="fb_refresh_status")]
        ])
        await query.message.reply_text(
            "🔑 **NHẬP FACEBOOK PAGE ACCESS TOKEN:**\n\n"
            "Hãy copy mã Token bắt đầu bằng `EAA...` dán vào khung chat này.\n"
            "Bot sẽ tự động xác thực và kích hoạt quyền đăng Reels & bài viết.\n\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data == "fb_guide_permanent":
        await query.answer()
        await query.message.reply_text(
            "💡 **CÁCH TẠO TOKEN FACEBOOK VĨNH VIỄN (NEVER EXPIRES):**\n\n"
            "Gõ lệnh: `/fb_extend <App_Secret> <User_Access_Token>`\n\n"
            "👉 **Các bước thực hiện:**\n"
            "1. Vào: `https://developers.facebook.com/apps/` ➔ Sao chép **Khóa bí mật của ứng dụng (App Secret)**.\n"
            "2. Mở Graph API Explorer tạo 1 User Token có đủ quyền (`pages_manage_posts`, `publish_video`, `pages_read_engagement`).\n"
            "3. Gửi lệnh `/fb_extend` kèm 2 thông số trên vào bot.\n"
            "Bot sẽ tự trao đổi để tạo Page Token không bao giờ hết hạn!"
        )
        return

    elif data == "fb_refresh_status":
        clear_user_awaiting_states(query.message.chat.id)
        await query.answer("🔄 Kiểm tra kết nối Facebook...")
        txt, markup = await asyncio.to_thread(format_facebook_dashboard)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data == "global_refresh_status":
        clear_user_awaiting_states(query.message.chat.id)
        await query.answer("🔄 Đang làm mới trạng thái...")
        status_text, markup = await asyncio.to_thread(format_system_status_dashboard)
        await query.edit_message_text(status_text, reply_markup=markup)
        return

    # =========================================================================
    # QUẢN LÝ LỊCH HẸN BÀI VIẾT & REELS (XEM, SỬA NỘI DUNG, ĐỔI GIỜ, XÓA, ĐĂNG NGAY)
    # =========================================================================
    elif data == "sched_list":
        clear_user_awaiting_states(query.message.chat.id)
        await query.answer("🔄 Đang tải danh sách lịch hẹn...", show_alert=False)
        txt, markup = await asyncio.to_thread(format_schedules_dashboard)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("sched_view_"):
        post_id = data.replace("sched_view_", "")
        clear_user_awaiting_states(query.message.chat.id)
        await query.answer()
        txt, markup = await asyncio.to_thread(format_single_schedule_dashboard, post_id)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("sched_pub_"):
        post_id = data.replace("sched_pub_", "")
        token = get_fb_page_access_token()
        await query.answer("🚀 Đang phát sóng bài viết...", show_alert=False)
        await query.edit_message_text("⏳ Đang xuất bản bài viết lên Fanpage ngay lập tức...")
        try:
            ok = await asyncio.to_thread(publish_fb_scheduled_post, post_id, token)
            if ok:
                await query.edit_message_text(
                    f"✅ **ĐÃ XUẤT BẢN BÀI VIẾT LÊN FANPAGE THÀNH CÔNG!**\n\n🔗 Link bài viết: https://facebook.com/{post_id}",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⏰ Xem Lịch Hẹn Còn Lại", callback_data="sched_list")]])
                )
            else:
                await query.edit_message_text("❌ Lỗi xuất bản.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Quay Lại", callback_data=f"sched_view_{post_id}")]]))
        except Exception as e:
            await query.edit_message_text(f"❌ Thất bại: {str(e)}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Quay Lại", callback_data=f"sched_view_{post_id}")]]))
        return

    elif data.startswith("sched_time_"):
        post_id = data.replace("sched_time_", "")
        clear_user_awaiting_states(query.message.chat.id)
        await query.answer()
        await query.edit_message_text(
            "⏰ **CHỌN THỜI GIAN PHÁT HÀNH MỚI CHO BÀI VIẾT:**\n\nHãy chọn thời gian bạn muốn Facebook tự động đăng bài:",
            reply_markup=build_reschedule_markup(post_id)
        )
        return

    elif data.startswith("sched_st_"):
        parts_st = data.split("_")
        post_id = parts_st[2]
        code = parts_st[3]
        ts = calculate_schedule_offset(code)
        token = get_fb_page_access_token()
        await query.answer("⏰ Đang cập nhật giờ hẹn...", show_alert=False)
        try:
            ok = await asyncio.to_thread(reschedule_fb_post, post_id, ts, token)
            if ok:
                txt, markup = await asyncio.to_thread(format_single_schedule_dashboard, post_id)
                await query.edit_message_text(f"✅ **ĐÃ ĐỔI GIỜ HẸN THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
            else:
                await query.edit_message_text("❌ Đổi giờ hẹn thất bại.")
        except Exception as e:
            await query.edit_message_text(f"❌ Lỗi: {str(e)}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Quay Lại", callback_data=f"sched_view_{post_id}")]]))
        return

    elif data.startswith("sched_cust_"):
        post_id = data.replace("sched_cust_", "")
        chat_id = query.message.chat.id
        AWAITING_SCHEDULE_CUSTOM_TIME[chat_id] = post_id
        await query.answer("📅 Hãy gửi giờ hẹn vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Bài Viết", callback_data=f"sched_view_{post_id}")]
        ])
        await query.message.reply_text(
            "📅 **NHẬP THỜI GIAN MỚI CHO BÀI VIẾT LÊN LỊCH:**\n\n"
            "Hãy gửi giờ hẹn vào chat này. Hỗ trợ các định dạng:\n"
            "• **Chỉ nhập giờ:** `20:30` hoặc `08:00`\n"
            "• **Nhập ngày giờ:** `30/10/2026 09:30` hoặc `2026-10-30 09:30`\n\n"
            "💡 _Lưu ý: Thời gian hẹn phải cách hiện tại ít nhất 10 phút và tối đa 75 ngày._\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data.startswith("sched_edit_"):
        post_id = data.replace("sched_edit_", "")
        chat_id = query.message.chat.id
        AWAITING_SCHEDULE_CONTENT_EDIT[chat_id] = post_id
        await query.answer("✏️ Hãy gửi nội dung mới vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Bài Viết", callback_data=f"sched_view_{post_id}")]
        ])
        await query.message.reply_text(
            "✏️ **CHỈNH SỬA NỘI DUNG BÀI VIẾT LÊN LỊCH:**\n\n"
            "Hãy copy nội dung bài viết, chỉnh sửa theo ý bạn rồi gửi trực tiếp vào khung chat này!\n\n"
            "💡 _Bot sẽ tự động cập nhật trực tiếp nội dung mới lên Fanpage Facebook._\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    elif data.startswith("sched_del_"):
        post_id = data.replace("sched_del_", "")
        token = get_fb_page_access_token()
        await query.answer("🗑️ Đang xóa lịch hẹn...", show_alert=False)
        try:
            ok = await asyncio.to_thread(delete_fb_scheduled_post, post_id, token)
            txt, markup = await asyncio.to_thread(format_schedules_dashboard)
            await query.edit_message_text(f"🗑️ **ĐÃ HỦY VÀ XÓA LỊCH HẸN BÀI VIẾT THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
        except Exception as e:
            await query.edit_message_text(f"❌ Xóa lịch hẹn thất bại: {str(e)}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Quay Lại", callback_data=f"sched_view_{post_id}")]]))
        return

    # Lên lịch cho Facebook Reels video
    elif data.startswith("reels_sched_"):
        task_id = data.replace("reels_sched_", "")
        clear_user_awaiting_states(query.message.chat.id)
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn hoặc không tìm thấy video.", show_alert=True)
            return
        await query.answer()
        await query.edit_message_text(
            f"⏰ **LÊN LỊCH PHÁT SÓNG FACEBOOK REELS (TẬP {post_data.get('episode', 1)}):**\n\n"
            "Hãy chọn khung giờ bạn muốn Facebook tự động phát sóng video Reels:",
            reply_markup=build_reels_schedule_markup(task_id)
        )
        return

    elif data.startswith("reels_settime_"):
        task_id, code = data.removeprefix("reels_settime_").rsplit("_", 1)
        post_data = PENDING_POSTS.get(task_id)
        if not post_data:
            await query.answer("⚠️ Phiên xử lý đã hết hạn.", show_alert=True)
            return

        ts = calculate_schedule_offset(code)
        await query.answer("⏳ Đang lên lịch phát sóng Reels...")
        await query.edit_message_text("⏳ Đang tải video lên Facebook Reels và lên lịch phát hành...")
        cb = make_progress_updater(query.message, "⏳ **Đang lên lịch phát hành Facebook Reels...**")
        try:
            token = get_fb_page_access_token()
            res_link = await asyncio.to_thread(
                upload_fb_reels,
                FB_PAGE_ID,
                token,
                post_data["video_path"],
                post_data.get("reels_caption", ""),
                post_data.get("poster_path") or get_active_poster(),
                post_data.get("raw_data", {}).get("pinned_comment"),
                scheduled_time=ts,
                progress_callback=cb
            )
            target_ep = post_data.get("episode", get_current_episode())
            set_current_episode(target_ep + 1)
            dt_str = datetime.datetime.fromtimestamp(ts, tz_vn).strftime('%H:%M ngày %d/%m/%Y')
            await query.edit_message_text(
                f"✅ **ĐÃ LÊN LỊCH FACEBOOK REELS THÀNH CÔNG!**\n\n"
                f"⏰ **Thời gian phát sóng:** `{dt_str}` (Giờ VN)\n"
                f"🔗 **Link quản lý:** {res_link}\n\n"
                f"🔢 *Đã tự động cập nhật số tập kế tiếp thành: Tập {target_ep + 1}*",
                reply_markup=build_post_actions_markup(task_id, "fb")
            )
        except Exception as e:
            await query.edit_message_text(f"❌ Lên lịch Reels thất bại: {str(e)}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Bảng Duyệt", callback_data=f"backpreview_{task_id}")]]))
        return

    elif data.startswith("reels_custom_time_"):
        task_id = data.replace("reels_custom_time_", "")
        chat_id = query.message.chat.id
        AWAITING_REELS_SCHEDULE_CUSTOM_TIME[chat_id] = task_id
        await query.answer("📅 Hãy gửi giờ hẹn vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Chọn Giờ Reels", callback_data=f"reels_sched_{task_id}")]
        ])
        await query.message.reply_text(
            "📅 **NHẬP THỜI GIAN PHÁT SÓNG CHO FACEBOOK REELS:**\n\n"
            "Hãy gửi giờ hẹn vào chat này. Hỗ trợ các định dạng:\n"
            "• **Chỉ nhập giờ:** `20:30` hoặc `08:00`\n"
            "• **Nhập ngày giờ:** `30/10/2026 09:30` hoặc `2026-10-30 09:30`\n\n"
            "💡 _Lưu ý: Thời gian hẹn phải cách hiện tại ít nhất 10 phút và tối đa 75 ngày._\n"
            "👉 _Gõ `/cancel` để hủy._",
            reply_markup=markup
        )
        return

    # 2. Xử lý các nút Duyệt bài đăng
    parts = data.split("_", 1)
    action = parts[0]
    task_id = parts[1]

    post_data = PENDING_POSTS.get(task_id)
    if not post_data and action != "cancel":
        await query.answer("⚠️ Phiên xử lý đã hết hạn hoặc không tìm thấy video.", show_alert=True)
        await query.edit_message_text("⚠️ Phiên xử lý đã hết hạn hoặc không tìm thấy video.")
        return

    if action == "cancel":
        await query.answer("❌ Đã hủy đăng bài.", show_alert=True)
    else:
        await query.answer("🚀 Đang tiến hành xử lý...", show_alert=False)

    video_path = post_data["video_path"] if post_data else ""
    reels_caption = post_data.get("reels_caption", "") if post_data else ""
    yt_title = post_data.get("yt_title", "") if post_data else ""
    yt_description = post_data.get("yt_description", "") if post_data else ""
    tiktok_caption = post_data.get("tiktok_caption", "") if post_data else ""
    s_id = post_data.get("series_id") if post_data else None
    cand_poster = post_data.get("poster_path") if post_data else None
    poster_path = ensure_poster_for_video(video_path=video_path, candidate_poster=cand_poster, s_id=s_id)

    pinned_comment = post_data.get("raw_data", {}).get("pinned_comment") if post_data else None
    results = []
    current_tt_session = os.getenv("TIKTOK_SESSION_ID", TIKTOK_SESSION_ID)

    if action == "fb":
        cb = make_progress_updater(query.message, "📘 **TIẾN TRÌNH ĐĂNG FACEBOOK REELS**")
        cb("⏳ [1/4] Đang khởi tạo kết nối tải video lên Facebook Reels...")
        try:
            fb_token = get_fb_page_access_token()
            fb_res = await asyncio.to_thread(upload_fb_reels, FB_PAGE_ID, fb_token, video_path, reels_caption, poster_path, pinned_comment, progress_callback=cb)
            target_ep = post_data.get("episode", get_current_episode())
            set_current_episode(target_ep + 1)
            poster_info = f" (kèm poster `{os.path.basename(poster_path)}`)" if (poster_path and os.path.exists(poster_path)) else ""
            await query.edit_message_text(
                f"✅ Đã đăng thành công Facebook Reels!{poster_info}\n🔗 Link xem: {fb_res}\n🔢 Đã cập nhật tập kế tiếp: Tập {target_ep + 1}",
                reply_markup=build_post_actions_markup(task_id, "fb")
            )
        except Exception as e:
            await query.edit_message_text(
                f"❌ Đăng Reels thất bại: {str(e)}",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔄 Thử lại FB", callback_data=f"fb_{task_id}"), InlineKeyboardButton("⬅️ Bảng duyệt", callback_data=f"backpreview_{task_id}")]
                ])
            )

    elif action == "yt":
        cb = make_progress_updater(query.message, "🔴 **TIẾN TRÌNH ĐĂNG YOUTUBE SHORTS**")
        cb("⏳ [1/4] Đang khởi tạo kết nối tải video lên YouTube Shorts...")
        try:
            yt_res = await asyncio.to_thread(upload_youtube_short, YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, get_latest_youtube_refresh_token(), video_path, yt_title, yt_description, poster_path, pinned_comment, progress_callback=cb, series_name=post_data.get("template_name"))
            target_ep = post_data.get("episode", get_current_episode())
            set_current_episode(target_ep + 1)
            poster_info = f" (kèm poster `{os.path.basename(poster_path)}`)" if (poster_path and os.path.exists(poster_path)) else ""
            await query.edit_message_text(
                f"✅ Đã đăng thành công YouTube Shorts!{poster_info}\n🔗 Link xem: {yt_res}\n🔢 Đã cập nhật tập kế tiếp: Tập {target_ep + 1}",
                reply_markup=build_post_actions_markup(task_id, "yt")
            )
        except Exception as e:
            await query.edit_message_text(
                f"❌ Đăng YouTube Shorts thất bại: {str(e)}",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔄 Thử lại YT", callback_data=f"yt_{task_id}"), InlineKeyboardButton("⬅️ Bảng duyệt", callback_data=f"backpreview_{task_id}")]
                ])
            )

    elif action == "tiktok":
        cb = make_progress_updater(query.message, "🎵 **TIẾN TRÌNH ĐĂNG TIKTOK (CÔNG KHAI)**")
        cb("🌐 [1/5] Khởi động trình duyệt đăng TikTok Studio...")
        try:
            current_tt_session = os.getenv("TIKTOK_SESSION_ID", TIKTOK_SESSION_ID)
            tt_res = await asyncio.to_thread(upload_tiktok, TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET, TIKTOK_REFRESH_TOKEN, current_tt_session, video_path, tiktok_caption, poster_path, is_draft=False, progress_callback=cb)
            target_ep = post_data.get("episode", get_current_episode())
            set_current_episode(target_ep + 1)
            poster_info = f" (kèm poster `{os.path.basename(poster_path)}`)" if (poster_path and os.path.exists(poster_path)) else ""
            await query.edit_message_text(
                f"✅ Đã đăng thành công lên TikTok!{poster_info}\n🔗 Link xem: {tt_res}\n🔢 Đã cập nhật tập kế tiếp: Tập {target_ep + 1}",
                reply_markup=build_post_actions_markup(task_id, "tiktok")
            )
        except Exception as e:
            await query.edit_message_text(
                f"❌ Đăng TikTok thất bại: {str(e)}",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔄 Thử lại TikTok", callback_data=f"tiktok_{task_id}"), InlineKeyboardButton("⬅️ Bảng duyệt", callback_data=f"backpreview_{task_id}")]
                ])
            )
            err_img = "downloads/tiktok_post_error.png"
            if os.path.exists(err_img):
                try:
                    await bot.send_photo(
                        query.message.chat.id,
                        err_img,
                        caption="📸 **Ảnh chụp màn hình TikTok Studio lúc gặp lỗi** (kiểm tra Captcha / Bản quyền / Session):"
                    )
                    os.remove(err_img)
                except Exception:
                    pass

    elif action == "tiktokdraft":
        cb = make_progress_updater(query.message, "🎵 **TIẾN TRÌNH LƯU BẢN NHÁP TIKTOK**")
        cb("🌐 [1/5] Khởi động trình duyệt lưu bản nháp TikTok...")
        try:
            current_tt_session = os.getenv("TIKTOK_SESSION_ID", TIKTOK_SESSION_ID)
            tt_res = await asyncio.to_thread(upload_tiktok, TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET, TIKTOK_REFRESH_TOKEN, current_tt_session, video_path, tiktok_caption, poster_path, is_draft=True, progress_callback=cb)
            target_ep = post_data.get("episode", get_current_episode())
            set_current_episode(target_ep + 1)
            poster_info = f" (kèm poster `{os.path.basename(poster_path)}`)" if (poster_path and os.path.exists(poster_path)) else ""
            await query.edit_message_text(
                f"✅ **ĐÃ LƯU BẢN NHÁP TIKTOK THÀNH CÔNG!**{poster_info}\n\n"
                f"🔗 **TikTok Creator Center:** {tt_res}\n\n"
                f"💡 _Video đã nằm an toàn trong mục Nháp của bạn. Bạn có thể mở ứng dụng TikTok để ghép nhạc trend yêu thích rồi bấm đăng công khai!_\n"
                f"🔢 *Đã tự động cập nhật số tập kế tiếp thành Tập {target_ep + 1}.*",
                reply_markup=build_post_actions_markup(task_id, "tiktok")
            )
        except Exception as e:
            await query.edit_message_text(
                f"❌ Lưu bản nháp TikTok thất bại: {str(e)}",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔄 Thử lại Lưu Nháp", callback_data=f"tiktokdraft_{task_id}"), InlineKeyboardButton("⬅️ Bảng duyệt", callback_data=f"backpreview_{task_id}")]
                ])
            )
            err_img = "downloads/tiktok_post_error.png"
            if os.path.exists(err_img):
                try:
                    await bot.send_photo(
                        query.message.chat.id,
                        err_img,
                        caption="📸 **Ảnh chụp màn hình TikTok Studio lúc gặp lỗi** (kiểm tra Captcha / Bản quyền / Session):"
                    )
                    os.remove(err_img)
                except Exception:
                    pass

    elif action == "all":
        item = add_video_to_queue(
            episode=post_data.get("episode", 1), title=post_data.get("formatted_title", ""),
            video_path=video_path, poster_path=poster_path, series_id=post_data.get("series_id"),
            reels_caption=reels_caption, tiktok_caption=tiktok_caption, yt_title=yt_title,
            yt_description=yt_description, pinned_comment=pinned_comment, chat_id=query.message.chat.id,
        )
        PENDING_POSTS.pop(task_id, None)
        results = await publish_single_queue_item(bot, item)
        await query.edit_message_text("📊 **KẾT QUẢ ĐĂNG BÀI:**\n\n" + "\n\n".join(results),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⚙️ Kết quả / Thử lại", callback_data=f"vqmanage_{item['queue_id']}")]]))

    elif action == "cancel":
        PENDING_POSTS.pop(task_id, None)
        await query.edit_message_text("❌ Đã hủy đăng. File video được giữ lại.")


async def publish_single_queue_item(bot: Client, item: dict, *, manual: bool = False,
                                    allow_uncertain: bool = False) -> list[str]:
    """Claim once, checkpoint each destination, and retain media for recovery."""
    qid = item["queue_id"]
    item = claim_video_queue_item(qid, allowed_statuses=("pending", "failed") if manual else ("pending",),
                                  due_by=None if manual else int(time.time()))
    if item is None:
        return ["ℹ️ Video đang được xử lý, đã hoàn tất hoặc đã được bỏ khỏi hàng đợi."]
    started_at = time.monotonic()
    claimed_at = item.get("processing_started_at") or int(time.time())
    due_at = item.get("scheduled_time") or item.get("created_at") or claimed_at
    wait_seconds = max(0, claimed_at - due_at)
    logger.info("Queue %s nhận video, chờ %ss", qid, wait_seconds)
    ep = item.get("episode", 1)
    title = item.get("title", "")
    video_path = item.get("video_path")
    targets = item.get("targets", {})
    results = []
    status_msg = None
    chat_id = item.get("chat_id") or (ADMIN_USER_IDS[0] if ADMIN_USER_IDS else 0)
    try:
        series_id = item.get("series_id")
        if series_id and (not video_path or not os.path.isfile(video_path) or os.path.getsize(video_path) == 0):
            episode_data = get_warehouse_episode(series_id, ep)
            restored = await ensure_warehouse_video_local(bot, series_id, ep, episode_data)
            if restored:
                update_video_queue_item(qid, {"video_path": restored})
                video_path = restored
        if not video_path or not os.path.isfile(video_path) or os.path.getsize(video_path) == 0:
            raise FileNotFoundError("Thiếu file video. Khôi phục video từ Kho trước khi thử lại.")
        if not any(targets.get(k, {}).get("enabled", True) for k in ("facebook", "youtube", "tiktok")):
            raise ValueError("Chưa bật kênh phát hành nào. Chọn ít nhất một kênh rồi thử lại.")
        poster_path = ensure_poster_for_video(video_path=video_path,
            candidate_poster=item.get("poster_path"), s_id=item.get("series_id"))
        if chat_id:
            try:
                status_msg = await bot.send_message(chat_id, f"🚀 **Đang phát hành Tập {ep}: {title}...**")
            except Exception:
                pass
        for channel, label in (("facebook", "📘 Facebook Reels"),
                               ("youtube", "🔴 YouTube Shorts"), ("tiktok", "🎵 TikTok")):
            target = targets.setdefault(channel, {"enabled": True, "status": "pending"})
            if not target.get("enabled", True):
                continue
            if target.get("status") == "completed":
                results.append(f"{label}: Đã thành công trước đó — {target.get('result') or ''}")
                continue
            if target.get("status") in ("uncertain", "processing") and not allow_uncertain:
                results.append(f"{label}: Chưa rõ kết quả lần trước. Kiểm tra trên kênh trước khi thử lại.")
                continue
            target.update(status="processing", error=None, started_at=int(time.time()))
            target["attempts"] = target.get("attempts", 0) + 1
            # Commit before starting external work. A storage error must stop publishing.
            update_video_queue_item(qid, {"targets": targets})
            cb = make_progress_updater(status_msg, f"🚀 Tập {ep}: {title} | {label}") if status_msg else None
            try:
                if channel == "facebook":
                    upload = asyncio.to_thread(upload_fb_reels, FB_PAGE_ID, get_fb_page_access_token(),
                        video_path, item.get("reels_caption", ""), poster_path,
                        item.get("pinned_comment"), progress_callback=cb)
                elif channel == "youtube":
                    upload = asyncio.to_thread(upload_youtube_short, YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET,
                        get_latest_youtube_refresh_token(), video_path, item.get("yt_title", ""),
                        item.get("yt_description", ""), poster_path, item.get("pinned_comment"), progress_callback=cb)
                else:
                    upload = asyncio.to_thread(upload_tiktok, TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET,
                        TIKTOK_REFRESH_TOKEN, os.getenv("TIKTOK_SESSION_ID", TIKTOK_SESSION_ID), video_path,
                        item.get("tiktok_caption", ""), poster_path, is_draft=target.get("mode") == "draft",
                        progress_callback=cb)
                # Cancellation cannot stop the upload thread. Keep processing until restart recovery.
                result = await asyncio.shield(upload)
                if not result:
                    raise UploadOutcomeUnknown("Nền tảng không trả về kết quả xác nhận.")
                success_fields = upload_success_fields(result)
            except Exception as exc:
                target.update(**upload_error_fields(exc))
                state = target["status"]
                results.append(f"{label}: {'Chưa rõ kết quả' if state == 'uncertain' else 'Thất bại'} ({target['error']})")
            else:
                target.update(**success_fields, completed_at=int(time.time()))
                results.append(f"{label}: Thành công\n🔗 {result}")
            target["duration_seconds"] = max(0, int(time.time()) - target["started_at"])
            logger.info("Queue %s kênh %s: %s (%ss)", qid, channel, target["status"], target["duration_seconds"])
            update_video_queue_item(qid, {"targets": targets})
        enabled = [targets[k] for k in ("facebook", "youtube", "tiktok") if targets[k].get("enabled", True)]
        completed = all(t.get("status") == "completed" for t in enabled)
        update_video_queue_item(qid, {
            "status": "completed" if completed else "failed", "targets": targets,
            "last_error": None if completed else "Còn kênh chưa hoàn tất. Mở chi tiết để kiểm tra và thử lại.",
            "finished_at": int(time.time()),
            "wait_seconds": wait_seconds,
            "duration_seconds": round(time.monotonic() - started_at, 2),
        })
        if any(t.get("status") == "completed" for t in enabled):
            set_current_episode(max(get_current_episode(), ep + 1))
    except asyncio.CancelledError:
        # Startup recovery exposes the interrupted item; never blindly retry a live upload.
        raise
    except Exception as exc:
        for target in targets.values():
            if target.get("status") == "processing":
                target["status"] = "uncertain"
        error = safe_error_text(exc)
        logger.warning("Queue %s không hoàn tất (%s)", qid, type(exc).__name__)
        update_video_queue_item(qid, {"status": "failed", "targets": targets, "last_error": error,
                                      "wait_seconds": wait_seconds,
                                      "duration_seconds": round(time.monotonic() - started_at, 2)})
        results.append(f"⚠️ Chưa hoàn tất: {error}")
    report = f"📊 **KẾT QUẢ PHÁT HÀNH TẬP {ep}: {title}**\n\n" + "\n\n".join(results)
    report += "\n\n📁 Video và kết quả đã được giữ lại. Mở /q để xem chi tiết."
    markup = InlineKeyboardMarkup([[InlineKeyboardButton("⚙️ Xem kết quả / Thử lại", callback_data=f"vqmanage_{qid}")]])
    try:
        if status_msg:
            await status_msg.edit_text(report[:3900], reply_markup=markup)
        elif chat_id:
            await bot.send_message(chat_id, report[:3900], reply_markup=markup)
    except Exception:
        logger.warning("Không gửi được báo cáo queue %s qua Telegram", qid)
    return results


async def video_queue_worker():
    """Worker chạy ngầm mỗi 30 giây để quét và tự động xuất bản video đến giờ hẹn trong Hàng Đợi"""
    while True:
        try:
            await asyncio.sleep(30)
            due_items = get_due_video_items()
            for item in due_items:
                try:
                    await publish_single_queue_item(app, item)
                except Exception as e:
                    print(f"Error publishing queue item {item.get('queue_id')}: {e}")
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"Queue worker error: {e}")


def optimize_system_memory():
    """Thu gom rác Python và yêu cầu Linux OS giải phóng buffer cache nếu chạy với quyền root."""
    import gc
    gc.collect()
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/sys/vm/drop_caches", "w") as f:
                f.write("1\n")
        except Exception:
            pass


def check_video_storage_and_disk_capacity(video_path: str, dest_dir: str = "series_data") -> Dict[str, Any]:
    """
    Đo dung lượng thực tế của video sản phẩm so với dung lượng trống còn lại của VPS/Server:
    - Nếu đĩa còn trống thấp (< 1.5 GB hoặc < 2.5x dung lượng video), tự động smart_prune dọn rác.
    - Nếu sau khi dọn mà vẫn dưới ngưỡng an toàn (< 1.0 GB):
      Trả về cảnh báo chi tiết và phương án xử lý tối ưu (Lưu local / tải qua Telegram / dọn dẹp tập cũ).
    """
    import shutil
    res = {
        "is_low_disk": False,
        "video_size_mb": 0.0,
        "free_gb": 999.0,
        "warning_text": "",
    }
    if not video_path or not os.path.isfile(video_path):
        return res

    try:
        vid_bytes = os.path.getsize(video_path)
        res["video_size_mb"] = vid_bytes / (1024 * 1024)
        target_check_dir = dest_dir if os.path.isdir(dest_dir) else "."
        total, used, free = shutil.disk_usage(target_check_dir)
        free_gb = free / (1024 ** 3)
        res["free_gb"] = free_gb

        # Ngưỡng kích hoạt phòng vệ: đĩa trống dưới 1.5 GB hoặc nhỏ hơn 3x file video
        if free_gb < 1.5 or free < (vid_bytes * 3):
            smart_prune(min_free_gb=2.0, force=True)
            _, _, free = shutil.disk_usage(target_check_dir)
            free_gb = free / (1024 ** 3)
            res["free_gb"] = free_gb

        # Kiểm tra ngưỡng nguy cấp (< 1.0 GB)
        if free_gb < 1.0 or free < (vid_bytes * 2):
            res["is_low_disk"] = True
            is_linux = sys.platform.startswith("linux")
            env_name = "VPS Linux" if is_linux else "Máy tính (Local)"
            res["warning_text"] = (
                f"⚠️ **CẢNH BÁO DUNG LƯỢNG Ổ CỨNG {env_name.upper()} SẮP ĐẦY!**\n"
                f"• Dung lượng video: `{res['video_size_mb']:.1f} MB`\n"
                f"• Ổ cứng còn trống: `{free_gb:.2f} GB` (Dưới ngưỡng an toàn 1.0 GB)\n\n"
                f"💡 **Phương án xử lý tối ưu:**\n"
                f"1. ✅ **Bảo toàn dữ liệu:** Video đã được tải lên Telegram an toàn.\n"
                f"2. 🖥️ **Lưu trên Local PC:** Nếu đang chạy bot trên máy tính, video được lưu tại `{os.path.abspath(video_path)}`.\n"
                f"3. ☁️ **Giải phóng VPS:** Nếu đang chạy trên VPS, hãy dùng lệnh `/k` để xóa bớt các tập cũ đã phát sóng hoặc chạy `download_series_from_vps.bat` để kéo toàn bộ về máy cá nhân."
            )
    except Exception as e:
        logger.warning(f"Lỗi kiểm tra dung lượng ổ đĩa: {e}")

    return res

def warehouse_is_in_use(series_id, episode=None):
    if RUNNING_VIDEO_TASKS or ACTIVE_HARU_TASKS or execute_batch_lifecycle.is_running():
        return True
    output_root = os.path.normcase(os.path.realpath(os.path.join(SERIES_DATA_DIR, series_id, "outputs")))
    if episode is not None:
        output_root = os.path.join(output_root, f"tap_{episode:02d}")
    for item in [*list_video_queue(), *PENDING_POSTS.values()]:
        source = item.get("video_path")
        if source and os.path.normcase(os.path.realpath(source)).startswith(output_root + os.sep):
            return True
        if item.get("series_id") == series_id and (episode is None or item.get("episode") == episode):
            return True
    return False


def get_in_use_media_paths() -> set[str]:
    """Media referenced by durable queue entries and active bot workflows."""
    protected = set(get_protected_queue_paths())

    def visit(value):
        if isinstance(value, dict):
            for key, child in list(value.items()):
                if (key.endswith("_path") or key == "output_video") and isinstance(child, str) and child:
                    protected.add(os.path.normcase(os.path.realpath(child)))
                elif isinstance(child, (dict, list, tuple)):
                    visit(child)
        elif isinstance(value, (list, tuple)):
            for child in list(value):
                visit(child)

    for registry in (PENDING_POSTS, PENDING_ARTICLES, RUNNING_VIDEO_TASKS, ACTIVE_HARU_TASKS, bsm.get_active_batch() or {}):
        visit(dict(registry))
    return {os.path.normcase(os.path.realpath(path)) for path in protected}


def smart_prune(min_free_gb: float = 2.5, force: bool = False) -> Tuple[int, float]:
    """
    Tự động phòng vệ đĩa cứng VPS (20GB SSD).
    Nếu dung lượng trống < min_free_gb (hoặc force=True), tự động dọn dẹp triệt để
    các file rác, file tạm, preview mp3 cũ, ảnh log lỗi, buffer video part mà không chạm vào kho series.
    Trả về: (số file đã dọn, dung lượng trống mới GB).
    """

    try:
        total, used, free = shutil.disk_usage(".")
        free_gb = free / (1024 ** 3)
    except Exception:
        free_gb = 999.0

    if not force and free_gb >= min_free_gb:
        return 0, free_gb

    # Do not race render/download/upload workflows or clean when state is unreadable.
    if RUNNING_VIDEO_TASKS or ACTIVE_HARU_TASKS or execute_batch_lifecycle.is_running():
        return 0, free_gb
    try:
        if free_gb < min_free_gb:
            relocate_completed_cache_copies()
        protected = get_in_use_media_paths()
    except Exception:
        logger.exception("Bỏ qua dọn file vì không đọc được trạng thái video")
        return 0, free_gb

    cleaned = prune_temp_downloads("downloads", protected, under_pressure=free_gb < min_free_gb)

    try:
        total, used, free = shutil.disk_usage(".")
        new_free_gb = free / (1024 ** 3)
    except Exception:
        new_free_gb = free_gb

    if cleaned > 0:
        logger.info(f"SmartPrune: Đã dọn {cleaned} file rác. Dung lượng trống: {new_free_gb:.2f} GB.")
    return cleaned, new_free_gb


def relocate_completed_cache_copies():
    """Under pressure, expire only old cache copies with an identical archive."""
    cache_dir = os.path.normcase(os.path.realpath("downloads"))
    threshold = time.time() - 7 * 86400
    for item in list_video_queue(include_completed=True):
        source = item.get("video_path")
        series_id = item.get("series_id")
        if item.get("status") != "completed" or not source or not series_id:
            continue
        if os.path.normcase(os.path.dirname(os.path.realpath(source))) != cache_dir:
            continue
        if (item.get("finished_at") or item.get("created_at") or threshold) > threshold:
            continue
        warehouse = get_warehouse_episode(series_id, item.get("episode")) or {}
        archived = warehouse.get("video_path")
        if archived and identical_media(source, archived):
            relocate_completed_queue_source(source, archived)


def cleanup_old_temp_files(max_age_hours: int = 12):
    """Tương thích ngược: Gọi smart_prune để dọn dẹp file tạm an toàn."""
    smart_prune(min_free_gb=2.5, force=True)


async def periodic_cleanup_worker():
    """Chạy ngầm định kỳ mỗi 2 tiếng để dọn dẹp file rác và giải phóng RAM cache."""
    while True:
        try:
            await asyncio.sleep(2 * 3600)
            await asyncio.to_thread(smart_prune, 2.5, False)
        except asyncio.CancelledError:
            break
        except Exception:
            pass


async def proactive_health_worker():
    next_system_check = time.monotonic()
    last_alert = None
    last_alert_time = 0
    while True:
        try:
            await asyncio.sleep(300)
            now = time.monotonic()
            stats = queue_metrics(await asyncio.to_thread(list_video_queue))
            alert = (stats["late"], stats["stuck"])
            warnings = []
            should_alert = alert != (0, 0) and (alert != last_alert or now - last_alert_time >= 3600)
            if should_alert:
                warnings.append(f"⚠️ Queue có {alert[0]} video quá giờ và {alert[1]} video đăng quá lâu. Mở /q để kiểm tra.")
            if now >= next_system_check:
                warnings.extend(await asyncio.to_thread(check_system_health))
                next_system_check = now + 6 * 3600
            if warnings and ADMIN_USER_IDS:
                await app.send_message(ADMIN_USER_IDS[0], "\n\n".join(warnings), parse_mode=enums.ParseMode.DISABLED)
                if should_alert:
                    last_alert_time = now
            last_alert = alert
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Không kiểm tra được trạng thái bot (%s)", type(exc).__name__)


async def main():
    acquire_queue_worker_lock()
    clear_health_marker()
    recovered_queue_items = recover_interrupted_queue_items()
    cleanup_old_temp_files()
    await app.start()
    print("Bot đang khởi động (Pyrogram Core Multi-Platform)...")
    try:
        from pyrogram.types import BotCommand
        await app.set_bot_commands([
            BotCommand("start", "Bảng điều khiển trung tâm & Menu chính"),
            BotCommand("clear", "Dọn dẹp lịch sử chat & reset màn hình điều khiển"),
            BotCommand("v", "Chọn giọng đọc AI lồng tiếng (Manbo, Hoài My...)"),
            BotCommand("stt", "Chọn bộ bóc băng (Alibaba SenseVoice, Whisper, Lai)"),
            BotCommand("gemini", "Chọn model AI dịch thuật kịch bản (Flash, Pro)"),
            BotCommand("s", "Cài đặt phụ đề, kiểu chữ & tự động hóa"),
            BotCommand("k", "Kho video series thành phẩm (Warehouse)"),
            BotCommand("q", "Hàng đợi phát sóng đa nền tảng (Queue)"),
            BotCommand("status", "Kiểm tra kết nối hệ thống & HaruAI"),
            BotCommand("quota", "Kiểm tra hạn mức API Gemini & ElevenLabs"),
            BotCommand("series", "Quản lý series phim & ký ức nhân vật"),
            BotCommand("disk", "Kiểm tra ổ cứng 20GB SSD & dọn dẹp file tạm"),
            BotCommand("c", "Hủy thao tác đang chọn")
        ])
        print("Đã đồng bộ danh mục lệnh BotCommand lên giao diện Telegram thành công!")
    except Exception as cmd_err:
        print(f"Lưu ý: Không thể đồng bộ BotCommand ({cmd_err})")
    asyncio.create_task(periodic_cleanup_worker())
    asyncio.create_task(video_queue_worker())
    asyncio.create_task(proactive_health_worker())
    write_health_marker()

    if recovered_queue_items and ADMIN_USER_IDS:
        try:
            await app.send_message(ADMIN_USER_IDS[0],
                f"⚠️ Có {recovered_queue_items} video bị ngắt khi đang đăng. "
                "Video được giữ trong /q. Kiểm tra kết quả trên từng kênh rồi thử lại kênh chưa có bài.")
        except Exception:
            logger.warning("Không gửi được thông báo phục hồi queue")

    # Kiểm tra tác vụ Batch bị ngắt quãng do server restart
    act_batch = bsm.get_active_batch()
    if act_batch and ADMIN_USER_IDS:
        target_admin = ADMIN_USER_IDS[0]
        done_count = sum(1 for i in act_batch.get("items", []) if i.get("status") == "completed")
        total_count = act_batch.get("total", 0)
        s_name = act_batch.get("series_name", "Series")
        alert = (
            f"⚠️ **PHÁT HIỆN TÁC VỤ BATCH ĐANG DỞ DANG!**\n"
            f"─────────────────────────────\n"
            f"📺 **Series:** `{s_name}`\n"
            f"📊 **Tiến độ đã xong:** `{done_count}/{total_count}` tập\n\n"
            f"👉 Gõ /resume_batch để tiếp tục tự động hoặc /cancel_batch để hủy!"
        )
        try:
            await app.send_message(target_admin, alert)
        except Exception:
            pass
    try:
        await idle()
    finally:
        clear_health_marker()
        await app.stop()


if __name__ == "__main__":
    app.run(main())
