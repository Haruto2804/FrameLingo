import json
import os
import time
import datetime
import threading
import logging
import sqlite3
import tempfile
import uuid
from contextlib import contextmanager
from functools import wraps

from runtime_paths import RUNTIME_ROOT

BASE_DIR = str(RUNTIME_ROOT)
QUEUE_FILE = os.path.join(BASE_DIR, "video_queue.json")
_QUEUE_STORE_KEY = "video_queue.json"
_queue_lock = threading.RLock()
_queue_local = threading.local()
logger = logging.getLogger(__name__)
_worker_lock_file = None


class QueueStorageError(RuntimeError):
    """Queue state could not be read or committed; never pretend it is empty."""


def acquire_queue_worker_lock():
    """Keep a second bot from recovering jobs while this process uploads them."""
    global _worker_lock_file
    if _worker_lock_file is not None:
        return
    conn = _open_queue_database()
    try:
        db_path = conn.execute("PRAGMA database_list").fetchone()[2]
    finally:
        conn.close()
    handle = open(db_path + ".worker.lock", "a+b")
    try:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise QueueStorageError("Một tiến trình bot khác đang sử dụng hàng đợi.") from exc
    _worker_lock_file = handle


def _open_queue_database():
    # Use the existing DB location (outside OneDrive on Windows), but not the
    # shared connection: another thread must not commit this queue transaction.
    from series_manager import _get_bot_sqlite_db
    shared = _get_bot_sqlite_db()
    if shared is None:
        raise QueueStorageError("Không mở được SQLite; hàng đợi được giữ nguyên.")
    db_path = next((row[2] for row in shared.execute("PRAGMA database_list")
                    if row[1] == "main"), None)
    if not db_path:
        raise QueueStorageError("Không xác định được nơi lưu hàng đợi SQLite.")
    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def _validate_queue(data):
    if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
        raise QueueStorageError("Dữ liệu hàng đợi không hợp lệ; cần kiểm tra bản sao lưu.")
    return data


def _read_legacy_queue():
    """Import JSON once. An empty valid file is authoritative, too."""
    found = False
    for path in (QUEUE_FILE, f"{QUEUE_FILE}.bak"):
        if not os.path.exists(path):
            continue
        found = True
        try:
            with open(path, "r", encoding="utf-8") as f:
                return _validate_queue(json.load(f))
        except (OSError, ValueError, QueueStorageError):
            logger.warning("Không đọc được bản hàng đợi %s", path)
    if found:
        raise QueueStorageError("Hàng đợi và bản sao lưu bị lỗi; không tạo hàng đợi rỗng thay thế.")
    return []


def _write_json_snapshot(path, queue_data):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    temp_file = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                         prefix=".video_queue_", suffix=".tmp", delete=False) as f:
            temp_file = f.name
            json.dump(queue_data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(5):
            try:
                os.replace(temp_file, path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.08 * (attempt + 1))
    finally:
        if temp_file and os.path.exists(temp_file):
            os.remove(temp_file)


@contextmanager
def _queue_transaction():
    """Serialize complete read/modify/write operations, including other processes."""
    with _queue_lock:
        if getattr(_queue_local, "connection", None) is not None:
            yield _queue_local.connection
            return
        conn = None
        try:
            conn = _open_queue_database()
            conn.execute("BEGIN IMMEDIATE")
            _queue_local.connection = conn
            _queue_local.snapshot = None
            _queue_local.delete_paths = []
            yield conn
            conn.commit()
            # SQLite is the source of truth. A blocked OneDrive mirror must not
            # turn a successful commit into a failed enqueue and duplicate retry.
            if _queue_local.snapshot is not None:
                try:
                    # Re-read while holding the DB write lock: a different bot
                    # process may have committed since our first transaction.
                    conn.execute("BEGIN IMMEDIATE")
                    latest = _load_raw_queue()
                    for path in (QUEUE_FILE, f"{QUEUE_FILE}.bak"):
                        try:
                            _write_json_snapshot(path, latest)
                        except OSError as exc:
                            logger.warning("Queue đã lưu SQLite; chưa ghi được %s: %s", path, exc)
                    for path in _queue_local.delete_paths:
                        _delete_unshared_temp_video(path, latest)
                    conn.commit()
                except (sqlite3.Error, QueueStorageError) as exc:
                    conn.rollback()
                    logger.warning("Queue đã lưu SQLite; hoãn sao lưu/dọn file: %s", exc)
        except sqlite3.Error as exc:
            if conn is not None:
                conn.rollback()
            raise QueueStorageError("Không lưu/đọc được hàng đợi SQLite; hãy thử lại.") from exc
        except BaseException:
            if conn is not None:
                conn.rollback()
            raise
        finally:
            _queue_local.connection = None
            _queue_local.snapshot = None
            _queue_local.delete_paths = []
            if conn is not None:
                conn.close()


def _queue_mutation(func):
    @wraps(func)
    def wrapped(*args, **kwargs):
        with _queue_transaction():
            return func(*args, **kwargs)
    return wrapped


def _load_raw_queue() -> list[dict]:
    with _queue_transaction() as conn:
        row = conn.execute("SELECT payload FROM bot_kv_store WHERE store_key = ?",
                           (_QUEUE_STORE_KEY,)).fetchone()
        if row is not None:
            try:
                return _validate_queue(json.loads(row[0]))
            except (TypeError, ValueError) as exc:
                raise QueueStorageError("Hàng đợi SQLite bị lỗi; không dùng bản JSON cũ thay thế.") from exc
        queue_data = _read_legacy_queue()
        _save_raw_queue(queue_data)
        return queue_data


def _save_raw_queue(queue_data: list[dict]):
    _validate_queue(queue_data)
    with _queue_transaction() as conn:
        payload = json.dumps(queue_data, ensure_ascii=False)
        conn.execute("INSERT OR REPLACE INTO bot_kv_store (store_key, payload, updated_at) VALUES (?, ?, ?)",
                     (_QUEUE_STORE_KEY, payload, time.time()))
        _queue_local.snapshot = json.loads(payload)


@_queue_mutation
def add_video_to_queue(
    episode: int,
    title: str,
    video_path: str,
    poster_path: str = None,
    reels_caption: str = "",
    tiktok_caption: str = "",
    yt_title: str = "",
    yt_description: str = "",
    pinned_comment: str = None,
    scheduled_time: int = 0,
    chat_id: int = 0,
    enable_fb: bool = True,
    enable_yt: bool = True,
    enable_tt: bool = True,
    tiktok_mode: str = "publish",
    series_id: str = None,
    idempotency_key: str | None = None,
    coalesce_source: bool = False,
) -> dict:
    """Thêm một video mới vào hàng đợi bền vững video_queue.json"""
    queue_list = _load_raw_queue()
    if idempotency_key:
        for existing in queue_list:
            if (existing.get("idempotency_key") == idempotency_key
                    or idempotency_key in (existing.get("idempotency_aliases") or ())):
                return existing
    if coalesce_source and video_path:
        source = os.path.normcase(os.path.realpath(video_path))
        for existing in queue_list:
            targets = existing.get("targets", {})
            if (existing.get("status") in ("pending", "processing") and existing.get("series_id") == series_id
                    and existing.get("episode") == episode and existing.get("chat_id") == chat_id
                    and existing.get("video_path")
                    and os.path.normcase(os.path.realpath(existing["video_path"])) == source
                    and tuple(targets.get(k, {}).get("enabled", True) for k in ("facebook", "youtube", "tiktok"))
                    == (enable_fb, enable_yt, enable_tt)
                    and targets.get("tiktok", {}).get("mode", "publish") == tiktok_mode):
                if idempotency_key:
                    existing.setdefault("idempotency_aliases", []).append(idempotency_key)
                    _save_raw_queue(queue_list)
                return existing
    queue_id = f"vq_{uuid.uuid4().hex}"
    
    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    dt_str = datetime.datetime.fromtimestamp(scheduled_time, tz_vn).strftime("%H:%M - %d/%m/%Y")

    new_item = {
        "queue_id": queue_id,
        "idempotency_key": idempotency_key,
        "series_id": series_id,
        "episode": episode,
        "title": title,
        "video_path": video_path,
        "poster_path": poster_path,
        "reels_caption": reels_caption,
        "tiktok_caption": tiktok_caption,
        "yt_title": yt_title,
        "yt_description": yt_description,
        "pinned_comment": pinned_comment,
        "scheduled_time": scheduled_time,
        "scheduled_time_str": dt_str,
        "chat_id": chat_id,
        "status": "pending",  # pending | processing | completed | failed
        "targets": {
            "facebook": {"enabled": enable_fb, "status": "pending", "result": None},
            "youtube": {"enabled": enable_yt, "status": "pending", "result": None},
            "tiktok": {"enabled": enable_tt, "mode": tiktok_mode, "status": "pending", "result": None}
        },
        "created_at": int(time.time())
    }

    queue_list.append(new_item)
    # Sắp xếp hàng đợi theo thời gian phát hành tăng dần
    queue_list.sort(key=lambda x: x.get("scheduled_time", 0))
    _save_raw_queue(queue_list)
    return new_item


def list_video_queue(include_completed: bool = False) -> list[dict]:
    """Include failed/interrupted jobs so they remain visible and retryable."""
    queue_list = _load_raw_queue()
    pending_items = [i for i in queue_list if include_completed or i.get("status") != "completed"]
    pending_items.sort(key=lambda x: x.get("scheduled_time", 0))
    return pending_items


def enqueue_post_data(post, *, chat_id, scheduled_time=0, fallback_poster=None, idempotency_key=None):
    """Use the same scheduling rules for Telegram approvals and rendered batches."""
    return add_video_to_queue(
        episode=post.get("episode", 1), title=post.get("formatted_title") or "",
        video_path=post.get("video_path") or "", poster_path=post.get("poster_path") or fallback_poster,
        reels_caption=post.get("reels_caption") or "", tiktok_caption=post.get("tiktok_caption") or "",
        yt_title=post.get("yt_title") or "", yt_description=post.get("yt_description") or "",
        pinned_comment=(post.get("raw_data") or {}).get("pinned_comment"), series_id=post.get("series_id"),
        scheduled_time=scheduled_time, chat_id=chat_id, coalesce_source=bool(scheduled_time),
        idempotency_key=idempotency_key,
    )


def get_video_queue_item(queue_id: str) -> dict | None:
    """Lấy thông tin chi tiết của 1 video trong hàng đợi"""
    for item in _load_raw_queue():
        if item.get("queue_id") == queue_id:
            return item
    return None


@_queue_mutation
def update_video_queue_item(queue_id: str, updates: dict) -> bool:
    """Cập nhật thông tin (giờ hẹn, bật/tắt kênh, mode TikTok) của 1 video"""
    queue_list = _load_raw_queue()
    updated = False
    tz_vn = datetime.timezone(datetime.timedelta(hours=7))

    for item in queue_list:
        if item.get("queue_id") == queue_id:
            for k, v in updates.items():
                if k == "scheduled_time":
                    item["scheduled_time"] = v
                    item["scheduled_time_str"] = datetime.datetime.fromtimestamp(v, tz_vn).strftime("%H:%M - %d/%m/%Y")
                elif k in ("targets", "status", "title"):
                    item[k] = v
                else:
                    item[k] = v
            updated = True
            break

    if updated:
        queue_list.sort(key=lambda x: x.get("scheduled_time", 0))
        _save_raw_queue(queue_list)
    return updated


@_queue_mutation
def remove_video_queue_item(queue_id: str, delete_file: bool = False) -> bool:
    """Xóa 1 video khỏi hàng đợi và tùy chọn dọn dẹp file mp4 trên ổ cứng"""
    queue_list = _load_raw_queue()
    matches = [item for item in queue_list if item.get("queue_id") == queue_id]
    if not matches or any(item.get("status") == "processing" for item in matches):
        return False
    new_list = [item for item in queue_list if item.get("queue_id") != queue_id]
    _save_raw_queue(new_list)
    # Queue entries can point into the permanent warehouse. Queue removal never
    # owns those files; only clean an explicitly requested, unshared temp video.
    if delete_file:
        for item in matches:
            _queue_local.delete_paths.append(item.get("video_path"))
    return True


def get_due_video_items(now_ts: int = None) -> list[dict]:
    """Tìm các video đã đến hoặc quá thời gian hẹn giờ (<= now_ts) và đang pending"""
    if now_ts is None:
        tz_vn = datetime.timezone(datetime.timedelta(hours=7))
        now_ts = int(datetime.datetime.now(tz_vn).timestamp())

    queue_list = _load_raw_queue()
    due_items = []
    for item in queue_list:
        if item.get("status") == "pending" and item.get("scheduled_time", 0) <= now_ts:
            due_items.append(item)
    return due_items


@_queue_mutation
def remove_waiting_queue_items(queue_ids):
    """Drop only reviewed, non-running entries, keeping history and source files."""
    ids = set(queue_ids)
    items = _load_raw_queue()
    remaining = [item for item in items if item.get("queue_id") not in ids
                 or item.get("status") not in ("pending", "failed")]
    if len(remaining) != len(items):
        _save_raw_queue(remaining)
    return len(items) - len(remaining)


@_queue_mutation
def relocate_completed_queue_source(source, archived_path):
    """Point completed history at an independently verified warehouse copy."""
    source = os.path.normcase(os.path.realpath(source))
    items = _load_raw_queue()
    references = [item for item in items if item.get("video_path")
                  and os.path.normcase(os.path.realpath(item["video_path"])) == source]
    if not references or any(item.get("status") != "completed" for item in references):
        return False
    for item in references:
        item["video_path"] = archived_path
    _save_raw_queue(items)
    return True


@_queue_mutation
def set_queue_item_status(queue_id: str, status: str):
    """Đổi trạng thái của queue item: pending, processing, completed, failed"""
    return update_video_queue_item(queue_id, {"status": status})


def _delete_unshared_temp_video(path, remaining):
    if not path:
        return
    resolved = os.path.normcase(os.path.realpath(path))
    downloads = os.path.normcase(os.path.realpath(os.path.join(BASE_DIR, "downloads")))
    try:
        if os.path.commonpath((downloads, resolved)) != downloads:
            return
    except ValueError:
        return
    if any(os.path.normcase(os.path.realpath(item.get("video_path") or "")) == resolved
           for item in remaining):
        return
    try:
        if os.path.isfile(resolved):
            os.remove(resolved)
    except OSError as exc:
        logger.warning("Không dọn được video tạm %s: %s", path, exc)


@_queue_mutation
def clear_all_video_queue(delete_files: bool = False):
    """Xóa sạch hàng đợi video và giải phóng dung lượng đĩa"""
    queue_list = _load_raw_queue()
    remaining = [item for item in queue_list if item.get("status") == "processing"]
    _save_raw_queue(remaining)
    if delete_files:
        for item in queue_list:
            if item not in remaining:
                _queue_local.delete_paths.append(item.get("video_path"))
    return len(queue_list) - len(remaining)


@_queue_mutation
def claim_video_queue_item(queue_id: str, allowed_statuses=("pending",), *, due_by=None) -> dict | None:
    """Claim once before uploading. A second worker/click cannot claim it again."""
    queue_list = _load_raw_queue()
    for item in queue_list:
        if item.get("queue_id") == queue_id and item.get("status") in allowed_statuses:
            if due_by is not None and item.get("scheduled_time", 0) > due_by:
                return None
            item["status"] = "processing"
            item["processing_started_at"] = int(time.time())
            item["attempts"] = int(item.get("attempts", 0)) + 1
            _save_raw_queue(queue_list)
            return item
    return None


@_queue_mutation
def recover_interrupted_queue_items() -> int:
    """On startup, retain interrupted work for review instead of reposting blindly."""
    queue_list = _load_raw_queue()
    recovered = 0
    for item in queue_list:
        if item.get("status") != "processing":
            continue
        item["status"] = "failed"
        item["last_error"] = "Bot khởi động lại khi đang đăng; kiểm tra kênh trước khi thử lại."
        item["interrupted_at"] = int(time.time())
        for target in item.get("targets", {}).values():
            if target.get("status") == "processing":
                target["status"] = "uncertain"
        recovered += 1
    if recovered:
        _save_raw_queue(queue_list)
    return recovered


def get_protected_queue_paths() -> set[str]:
    """Files referenced by active jobs and retained completed history."""
    return {os.path.abspath(item[key]) for item in _load_raw_queue()
            for key in ("video_path", "poster_path") if item.get(key)}


SCHEDULE_CONFIG_FILE = os.path.join(BASE_DIR, "queue_schedule_config.json")

SCHEDULE_MODES = {
    "3_per_day": {
        "name": "3 video/ngày (Tăng tốc & Bắt trend)",
        "short_label": "3 clip/ngày",
        "slots": [(11, 30), (17, 30), (21, 30)],
        "description": "11:30 Trưa, 17:30 Chiều tối, 21:30 Đêm (giãn cách 4 - 6 tiếng chuẩn thuật toán)"
    },
    "2_per_day": {
        "name": "2 video/ngày (Tuần 3 - 4 / Ổn định)",
        "short_label": "2 clip/ngày",
        "slots": [(11, 30), (19, 30)],
        "description": "11:30 Trưa & 19:30 Tối (cách nhau 8 tiếng, an toàn cho kênh mới)"
    },
    "1_per_day": {
        "name": "1 video/ngày (Tuần 1 - 2 / Thử nghiệm)",
        "short_label": "1 clip/ngày",
        "slots": [(19, 30)],
        "description": "19:30 Tối (khung giờ vàng đỉnh điểm, chống spam tuyệt đối)"
    }
}


def get_schedule_config() -> dict:
    default_cfg = {
        "mode": "3_per_day",
        "min_spacing_hours": 3.5
    }
    if os.path.exists(SCHEDULE_CONFIG_FILE):
        try:
            with open(SCHEDULE_CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    default_cfg.update(data)
        except Exception:
            pass
    return default_cfg


def save_schedule_config(cfg: dict) -> bool:
    try:
        temp_f = f"{SCHEDULE_CONFIG_FILE}.tmp"
        with open(temp_f, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(temp_f, SCHEDULE_CONFIG_FILE)
        return True
    except Exception:
        return False


def get_active_schedule_mode() -> dict:
    cfg = get_schedule_config()
    mode_key = cfg.get("mode", "3_per_day")
    mode_info = SCHEDULE_MODES.get(mode_key, SCHEDULE_MODES["3_per_day"]).copy()
    mode_info["key"] = mode_key
    return mode_info


def set_schedule_mode(mode_key: str) -> bool:
    if mode_key not in SCHEDULE_MODES:
        return False
    cfg = get_schedule_config()
    cfg["mode"] = mode_key
    return save_schedule_config(cfg)


def get_next_available_golden_hour() -> tuple[int, str]:
    """
    Tự động tính toán mốc khung giờ vàng khả dụng kế tiếp.
    Mặc định 3 video/ngày: 11:30, 17:30, 21:30 (cách nhau 4-6 tiếng tránh tự bóp tương tác).
    Nếu hàng đợi đã có video, mốc tiếp theo sẽ tự động nối đuôi sau video cuối cùng ít nhất 3.5 tiếng.
    """
    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    now = datetime.datetime.now(tz_vn)
    now_ts = int(now.timestamp())

    mode_info = get_active_schedule_mode()
    slots = mode_info.get("slots", [(11, 30), (17, 30), (21, 30)])

    pending = list_video_queue()
    if pending:
        max_ts = max(item.get("scheduled_time", 0) for item in pending)
        # Giãn cách tối thiểu giữa 2 video là 3.5 tiếng (12600 giây) để tránh tự bóp tương tác
        base_ts = max(now_ts + 600, max_ts + 12600)
    else:
        base_ts = now_ts + 600

    base_dt = datetime.datetime.fromtimestamp(base_ts, tz_vn)

    for day_offset in range(30):
        day_date = (base_dt + datetime.timedelta(days=day_offset)).date()
        for hour, minute in slots:
            candidate_dt = datetime.datetime(
                year=day_date.year,
                month=day_date.month,
                day=day_date.day,
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
                tzinfo=tz_vn
            )
            cand_ts = int(candidate_dt.timestamp())
            if cand_ts >= base_ts and (cand_ts - now_ts >= 600):
                if candidate_dt.date() == now.date():
                    label = f"{candidate_dt.strftime('%H:%M')} Hôm nay"
                elif candidate_dt.date() == (now + datetime.timedelta(days=1)).date():
                    label = f"{candidate_dt.strftime('%H:%M')} Ngày mai"
                else:
                    label = candidate_dt.strftime("%H:%M ngày %d/%m")
                return cand_ts, label

    fallback_ts = base_ts
    return fallback_ts, datetime.datetime.fromtimestamp(fallback_ts, tz_vn).strftime("%H:%M ngày %d/%m")


@_queue_mutation
def update_video_queue_title(queue_id: str, new_title: str) -> bool:
    """Cập nhật tiêu đề và đồng bộ lại các caption FB/YT/TikTok cho video trong hàng đợi"""
    clean_title = new_title.strip()
    queue_list = _load_raw_queue()
    updated = False

    for item in queue_list:
        if item.get("queue_id") == queue_id:
            old_title = item.get("title", "")
            item["title"] = clean_title
            item["yt_title"] = clean_title

            # Cập nhật Reels caption
            rc = item.get("reels_caption", "")
            if old_title and old_title in rc:
                item["reels_caption"] = rc.replace(old_title, clean_title)
            else:
                item["reels_caption"] = f"{clean_title}\n\n#shorts #drama #viral"

            # Cập nhật TikTok caption
            tc = item.get("tiktok_caption", "")
            if old_title and old_title in tc:
                item["tiktok_caption"] = tc.replace(old_title, clean_title)
            else:
                item["tiktok_caption"] = f"{clean_title}\n\n#shorts #drama #viral"

            # Cập nhật YouTube description
            yd = item.get("yt_description", "")
            if old_title and old_title in yd:
                item["yt_description"] = yd.replace(old_title, clean_title)
            else:
                item["yt_description"] = f"{clean_title}\n\n#shorts #drama #viral"

            updated = True
            break

    if updated:
        _save_raw_queue(queue_list)
    return updated


def get_today_video_items() -> list[dict]:
    """Lấy danh sách các video trong hàng đợi có lịch phát hành trong ngày hôm nay (giờ VN)"""
    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    now = datetime.datetime.now(tz_vn)
    start_of_day = int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    end_of_day = int(now.replace(hour=23, minute=59, second=59, microsecond=0).timestamp())

    today_items = []
    for item in list_video_queue():
        st = item.get("scheduled_time", 0)
        if start_of_day <= st <= end_of_day:
            today_items.append(item)
    return today_items

