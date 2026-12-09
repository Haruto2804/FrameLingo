"""Persistent Batch State Manager for AutomationBot.
Keeps checkpoints and recent batch history in the runtime store.
"""

import os
import json
import time
import shutil
import threading
import uuid
from functools import wraps
from typing import Optional, Dict, Any, List
from safe_errors import safe_error_text

from runtime_paths import RUNTIME_ROOT

BATCH_STATE_FILE = str(RUNTIME_ROOT / "batch_state.json")
BATCH_BAK_FILE = str(RUNTIME_ROOT / "batch_state.json.bak")
_batch_lock = threading.RLock()


def _locked(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with _batch_lock:
            return function(*args, **kwargs)
    return wrapped


@_locked
def _save_batch_state(data: Dict[str, Any]) -> bool:
    """Saves batch state atomically to SQLite WAL and temporary JSON file with .bak copy."""
    try:
        from series_manager import _get_bot_sqlite_db, sqlite_kv_set
        database = _get_bot_sqlite_db()
        saved_db = database is not None and sqlite_kv_set("batch_state.json", data)
        if database is not None and not saved_db:
            return False
    except Exception:
        return False
    temp_file = f"{BATCH_STATE_FILE}.tmp"
    try:
        # Create backup of current state if exists
        if os.path.isfile(BATCH_STATE_FILE):
            try:
                shutil.copy2(BATCH_STATE_FILE, BATCH_BAK_FILE)
            except Exception:
                pass

        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(5):
            try:
                os.replace(temp_file, BATCH_STATE_FILE)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.08 * (attempt + 1))
        return True
    except Exception as e:
        print(f"[BatchStateManager] Error saving state: {e}")
        if os.path.isfile(temp_file):
            try:
                os.remove(temp_file)
            except Exception:
                pass
        return saved_db


@_locked
def _load_batch_state() -> Optional[Dict[str, Any]]:
    """Loads batch state from SQLite WAL or disk, falling back to .bak if corrupted."""
    try:
        from series_manager import sqlite_kv_get
        db_state = sqlite_kv_get("batch_state.json")
        if isinstance(db_state, dict) and db_state:
            return db_state
    except Exception:
        pass
    for path in (BATCH_STATE_FILE, BATCH_BAK_FILE):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
                if isinstance(data, dict) and data.get("batch_id"):
                    return data
        except (OSError, ValueError):
            continue
    return None


@_locked
def create_batch(
    series_id: str,
    series_name: str,
    urls: List[str],
    start_ep: int,
    chat_id: int,
    options: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Initializes a new persistent batch on disk with custom parameter options."""
    previous = _load_batch_state()
    if previous and previous.get("status") == "in_progress" and any(
        item.get("status") != "completed" for item in previous.get("items", [])
    ):
        raise RuntimeError("Batch trước vẫn đang chờ. Hãy tiếp tục hoặc hủy batch đó trước.")
    history = list((previous or {}).get("history") or [])
    if previous:
        archived = {key: value for key, value in previous.items() if key != "history"}
        if archived.get("status") == "in_progress":
            archived["status"] = "completed"
        history.append(archived)
    batch_id = f"batch_{uuid.uuid4().hex}"
    items = []
    for idx, url in enumerate(urls, 1):
        items.append({
            "idx": idx,
            "url": url.strip(),
            "ep": start_ep + idx - 1,
            "status": "pending",  # pending, processing, completed, failed
            "output_video": "",
            "title": "",
            "hook": "",
            "sched_time": "",
            "error": ""
        })

    state = {
        "batch_id": batch_id,
        "series_id": series_id,
        "series_name": series_name,
        "chat_id": chat_id,
        "status": "in_progress",
        "start_ep": start_ep,
        "total": len(urls),
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "options": options or {},
        "items": items,
        "history": history[-20:],
    }
    if not _save_batch_state(state):
        raise RuntimeError("Không lưu được batch mới.")
    return state


def get_active_batch() -> Optional[Dict[str, Any]]:
    """Returns active batch if in_progress and has unfinished items."""
    state = _load_batch_state()
    if not state or state.get("status") != "in_progress":
        return None
    # Failed episodes can be retried with /resume_batch.
    has_unfinished = any(item.get("status") != "completed" for item in state.get("items", []))
    if has_unfinished:
        return state
    return None


@_locked
def update_batch_item(
    batch_id: str,
    idx: int,
    status: str,
    **kwargs
) -> bool:
    """Updates status and metadata for a specific item in the batch."""
    state = _load_batch_state()
    if not state or state.get("batch_id") != batch_id or state.get("status") != "in_progress":
        return False

    for item in state.get("items", []):
        if item.get("idx") == idx:
            item["status"] = status
            item["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            for k, v in kwargs.items():
                item[k] = v
            break
    else:
        return False

    state["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    return _save_batch_state(state)


@_locked
def complete_batch(batch_id: str) -> bool:
    """Marks batch as successfully finished."""
    state = _load_batch_state()
    if not state or state.get("batch_id") != batch_id or state.get("status") != "in_progress":
        return False
    items = state.get("items", [])
    if not items or any(item.get("status") != "completed" for item in items):
        return False
    state["status"] = "completed"
    state["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    return _save_batch_state(state)


@_locked
def cancel_batch() -> bool:
    """Cancels/archives the active batch."""
    state = _load_batch_state()
    if not state or state.get("status") != "in_progress":
        return False
    state["status"] = "cancelled"
    state["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    return _save_batch_state(state)


def format_batch_status_message(state: Dict[str, Any]) -> str:
    """Formats current batch progress for Telegram."""
    s_name = state.get("series_name", "Series")
    total = state.get("total", 0)
    items = state.get("items", [])
    completed = [i for i in items if i.get("status") == "completed"]
    failed = [i for i in items if i.get("status") == "failed"]
    pending = [i for i in items if i.get("status") in ("pending", "processing")]

    lines = [
        f"📋 **BẢNG THEO DÕI TIẾN ĐỘ BATCH VIDEO**",
        f"─────────────────────────────",
        f"📺 **Series:** `{s_name}`",
        f"📊 **Tiến độ tổng:** `{len(completed)}/{total}` tập hoàn tất",
        f"⏰ **Tạo lúc:** `{state.get('created_at')}`\n",
        f"📌 **CHI TIẾT TỪNG TẬP:**"
    ]

    for item in items:
        idx = item.get("idx")
        ep = item.get("ep")
        st = item.get("status")
        if st == "completed":
            lines.append(f"• `[✅ Xong]` **Tập {ep}** ({item.get('sched_time', 'Đã lưu')}): {item.get('title', 'Tập ' + str(ep))}")
        elif st == "processing":
            lines.append(f"• `[⏳ Đang làm]` **Tập {ep}**: `{item.get('url', '')[:35]}...`")
        elif st == "failed":
            error = safe_error_text(item.get("error") or "Lỗi tải").replace("`", "'")[:200]
            lines.append(f"• `[❌ Thất bại]` **Tập {ep}**: `{error}`")
        else:
            lines.append(f"• `[⏸ Chờ]` **Tập {ep}**: `{item.get('url', '')[:35]}...`")

    if state.get("status") == "in_progress" and (pending or failed):
        lines.append(f"\n💡 _Gõ /resume_batch để tiếp tục chạy {len(pending) + len(failed)} tập còn lại._")
        lines.append(f"💡 _Gõ /cancel_batch nếu bạn muốn hủy bỏ tiến trình này._")
    elif state.get("status") == "completed":
        lines.append(f"\n🎉 _Toàn bộ các tập đã hoàn thành 100%!_")

    return "\n".join(lines)

