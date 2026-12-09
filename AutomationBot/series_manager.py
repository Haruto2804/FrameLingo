"""
Module Quản Lý Ký Ức Đa Series (Series Memory Vault)
Cho phép nuôi và phát sóng nhiều Series/Phim bộ cùng lúc mà không bị lẫn lộn bối cảnh.
Hỗ trợ lưu nhân vật cố định, cách xưng hô và tóm tắt diễn biến từng tập (Tập 1, 2, 3...).
Tương thích 100% cả Windows và Linux VPS.
"""
import os
import json
import logging
import re
import shutil
import tempfile
import threading
from functools import wraps
from runtime_paths import RUNTIME_ROOT, database_path, initialize_runtime_database
import unicodedata
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger(__name__)

BASE_DIR = str(RUNTIME_ROOT)
SERIES_DATA_DIR = os.path.join(BASE_DIR, "series_data")
VAULT_FILE = os.path.join(BASE_DIR, "series_vault.json")
CHARACTERS_FILE = os.path.join(BASE_DIR, "series_characters.json")
ACTIVE_SERIES_FILE = os.path.join(SERIES_DATA_DIR, "active_series.json")

# Đảm bảo thư mục gốc của Ký ức series luôn tồn tại
os.makedirs(SERIES_DATA_DIR, exist_ok=True)


def remove_vietnamese_accents(text: str) -> str:
    """Chuyển đổi chuỗi tiếng Việt có dấu thành tiếng Việt không dấu chuẩn (ASCII), loại bỏ hoàn toàn lỗi encoding."""
    if not text:
        return ""
    # Chuyển riêng đ/Đ trước vì NFD không tách đ thành d + dấu
    text = re.sub(r'[đĐ]', lambda m: 'd' if m.group(0) == 'đ' else 'D', str(text))
    # Chuẩn hóa NFD và loại bỏ các ký tự dấu tổ hợp (Combining Diacritical Marks)
    text = unicodedata.normalize('NFD', text)
    text = ''.join(c for c in text if unicodedata.category(c) != 'Mn')
    return unicodedata.normalize('NFC', text)


def slugify_vietnamese(text: str) -> str:
    """
    Chuyển đổi văn bản thành slug/tên thư mục/tên tệp tiếng Việt không dấu chuẩn:
    - Chữ thường (lowercase)
    - Loại bỏ dấu tiếng Việt hoàn toàn (a, ă, â -> a; đ -> d...)
    - Các khoảng trắng và ký tự đặc biệt chuyển thành dấu gạch dưới `_`
    - Loại bỏ các dấu gạch dưới liên tiếp
    Ví dụ: 'Sư Phụ Kiếm Tiền Của Ta Quá Nghịch Thiên' -> 'su_phu_kiem_tien_cua_ta_qua_nghich_thien'
    """
    if not text:
        return "series"
    no_accent = remove_vietnamese_accents(str(text).strip().lower())
    clean = re.sub(r'[^a-z0-9]+', '_', no_accent)
    clean = re.sub(r'_+', '_', clean).strip('_')
    return clean or "series"


def _get_default_vault() -> Dict[str, Any]:
    return {
        "active_series_id": "default",
        "series": {
          "default": {
            "id": "default",
            "name": "Series Phim Ngắn Mặc Định",
            "characters": "Tự động phân tích theo kịch bản nhân vật",
            "episodes": {},
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat()
          }
        }
    }


_BASE_BOT_DIR = BASE_DIR
_SQLITE_DB_CONN = None
_sqlite_lock = threading.RLock()


def _locked_sqlite(function):
    @wraps(function)
    def locked(*args, **kwargs):
        with _sqlite_lock:
            return function(*args, **kwargs)
    return locked


@_locked_sqlite
def _get_bot_sqlite_db():
    """Initialize the shared SQLite runtime store and migrate its schema."""
    global _SQLITE_DB_CONN
    if _SQLITE_DB_CONN is not None:
        return _SQLITE_DB_CONN
    conn = None
    try:
        import sqlite3
        db_path = database_path(_BASE_BOT_DIR)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path, timeout=10.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        initialize_runtime_database(conn)
        _SQLITE_DB_CONN = conn
        return conn
    except Exception as exc:
        if conn is not None:
            conn.close()
        logger.warning("Không mở được SQLite runtime (%s)", type(exc).__name__)
        return None


@_locked_sqlite
def sqlite_kv_set(store_key: str, data: Any) -> bool:
    """Lưu dữ liệu nguyên tử vào bảng bot_kv_store (SQLite WAL)."""
    import time
    conn = _get_bot_sqlite_db()
    if conn is None:
        return False
    try:
        payload = json.dumps(data, ensure_ascii=False, default=str)
        conn.execute(
            "INSERT OR REPLACE INTO bot_kv_store (store_key, payload, updated_at) VALUES (?, ?, ?)",
            (store_key, payload, time.time()),
        )
        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        logger.warning("[SQLiteStore] Lỗi ghi key %s: %s", store_key, type(e).__name__)
        return False


@_locked_sqlite
def sqlite_kv_get(store_key: str) -> Any:
    """Đọc dữ liệu từ bảng bot_kv_store (SQLite WAL)."""
    conn = _get_bot_sqlite_db()
    if conn is None:
        return None
    try:
        row = conn.execute(
            "SELECT payload FROM bot_kv_store WHERE store_key = ?",
            (store_key,),
        ).fetchone()
        if row and row[0]:
            return json.loads(row[0])
    except Exception as e:
        logger.warning(f"[SQLiteStore] Lỗi đọc key {store_key}: {e}")
    return None


def atomic_write_json(file_path: str, data: Any, indent: int = 2) -> bool:
    """Ghi dữ liệu đồng thời vào SQLite WAL và file JSON nguyên tử (Atomic Write) kèm retry chống khóa OneDrive."""
    import time
    try:
        rel_key = os.path.relpath(os.path.abspath(file_path), _BASE_BOT_DIR).replace("\\", "/")
    except Exception:
        rel_key = os.path.basename(file_path)
    sqlite_kv_set(rel_key, data)

    temp_file = f"{file_path}.tmp"
    try:
        dir_name = os.path.dirname(os.path.abspath(file_path))
        os.makedirs(dir_name, exist_ok=True)
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=indent)
        for attempt in range(5):
            try:
                os.replace(temp_file, file_path)
                return True
            except PermissionError:
                if attempt == 4:
                    with open(file_path, "w", encoding="utf-8") as f_direct:
                        json.dump(data, f_direct, ensure_ascii=False, indent=indent)
                    try:
                        os.remove(temp_file)
                    except Exception:
                        pass
                    return True
                time.sleep(0.08 * (attempt + 1))
        return True
    except Exception as e:
        logger.error(f"[AtomicWrite] Lỗi ghi {file_path}: {e}")
        if os.path.isfile(temp_file):
            try:
                os.remove(temp_file)
            except Exception:
                pass
        return False


def migrate_legacy_series_slugs(vault: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    """
    Tự động chuẩn hóa các thư mục và mã Series cũ bị lỗi tiếng Việt (do regex cũ thay nguyên âm có dấu thành '_')
    thành tiếng Việt không dấu chuẩn (ASCII), tự động đổi tên thư mục và các file video/srt/poster liên quan.
    """
    if not isinstance(vault.get("series"), dict):
        return vault, False

    changed = False
    active_id = vault.get("active_series_id", "default")
    new_series_dict = {}

    for s_id, s_data in list(vault.get("series", {}).items()):
        s_name = s_data.get("name", s_id)
        if s_id in ("default", "test"):
            new_series_dict[s_id] = s_data
            continue

        # Chỉ migrate nếu s_id bị lỗi gạch chân què quặt hoặc chứa ký tự không hợp lệ
        is_mangled = bool(re.search(r'_[bcdfghjklmnpqrstvwxyz]_[bcdfghjklmnpqrstvwxyz]_|_[bcdfghjklmnpqrstvwxyz]_', s_id))
        clean_id = slugify_vietnamese(s_name) if is_mangled else slugify_vietnamese(s_id)
        if clean_id != s_id:
            old_dir = os.path.join(SERIES_DATA_DIR, s_id)
            new_dir = os.path.join(SERIES_DATA_DIR, clean_id)

            if os.path.exists(old_dir) and not os.path.exists(new_dir):
                try:
                    os.rename(old_dir, new_dir)
                    logger.info(f"[Migration] Đã đổi tên thư mục: {old_dir} -> {new_dir}")
                except Exception as e:
                    logger.warning(f"[Migration] Không thể đổi tên {old_dir}: {e}")

            # Đổi tên file poster nếu có
            if os.path.exists(new_dir):
                for old_f in os.listdir(new_dir):
                    if old_f.startswith("poster_"):
                        ext = os.path.splitext(old_f)[1]
                        try:
                            os.rename(os.path.join(new_dir, old_f), os.path.join(new_dir, f"poster_{clean_id}{ext}"))
                        except Exception:
                            pass

            s_data["id"] = clean_id
            if s_data.get("poster_path") and s_id in str(s_data.get("poster_path")):
                s_data["poster_path"] = s_data["poster_path"].replace(s_id, clean_id)

            if active_id == s_id:
                active_id = clean_id

            new_series_dict[clean_id] = s_data
            changed = True
        else:
            new_series_dict[s_id] = s_data

    if changed:
        vault["series"] = new_series_dict
        vault["active_series_id"] = active_id
        # Đồng bộ characters_vault
        try:
            c_vault = load_characters_vault()
            c_changed = False
            for old_id, s_obj in vault.get("series", {}).items():
                new_id = s_obj.get("id")
                if old_id in c_vault and old_id != new_id:
                    c_vault[new_id] = c_vault.pop(old_id)
                    c_changed = True
            if c_changed:
                save_characters_vault(c_vault)
        except Exception:
            pass

    return vault, changed


def _sync_series_to_folder(s_id: str, s_data: Dict[str, Any]) -> str:
    """Tạo thư mục riêng cho series và lưu trữ các file cấu hình tương ứng."""
    clean_id = slugify_vietnamese(s_id)
    s_dir = os.path.join(SERIES_DATA_DIR, clean_id)
    os.makedirs(s_dir, exist_ok=True)
    os.makedirs(os.path.join(s_dir, "outputs"), exist_ok=True)

    info_path = os.path.join(s_dir, "info.json")
    info_data = {
        "id": clean_id,
        "name": s_data.get("name", clean_id),
        "characters": s_data.get("characters", ""),
        "poster_path": s_data.get("poster_path", ""),
        "created_at": s_data.get("created_at", datetime.now().isoformat()),
        "updated_at": s_data.get("updated_at", datetime.now().isoformat())
    }
    atomic_write_json(info_path, info_data)

    ep_path = os.path.join(s_dir, "episodes.json")
    atomic_write_json(ep_path, s_data.get("episodes", {}))

    return s_dir


def load_series_vault() -> Dict[str, Any]:
    """Tải dữ liệu Ký ức Series từ SQLite WAL, tự động đồng bộ và phục hồi hai chiều từ folder series_data/<s_id>/ và series_vault.json."""
    vault = None
    db_vault = sqlite_kv_get("series_vault.json")
    if isinstance(db_vault, dict) and "series" in db_vault:
        vault = db_vault

    if os.path.exists(VAULT_FILE):
        try:
            with open(VAULT_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and "series" in data:
                    if not vault:
                        vault = data
                        sqlite_kv_set("series_vault.json", vault)
                    else:
                        for s_k, s_v in data.get("series", {}).items():
                            if s_k not in vault["series"]:
                                vault["series"][s_k] = s_v
                            elif isinstance(s_v.get("episodes"), dict):
                                vault["series"][s_k].setdefault("episodes", {}).update(s_v["episodes"])
        except Exception as e:
            logger.error(f"[SeriesVault] Lỗi đọc file {VAULT_FILE}: {e}")

    if not vault:
        vault = _get_default_vault()

    if "series" not in vault or not isinstance(vault["series"], dict):
        vault["series"] = {}

    # TỰ ĐỘNG KHÔI PHỤC DỮ LIỆU TỪ CÁC THƯ MỤC TRONG series_data/
    # (Đảm bảo tuyệt đối không bị mất Series hay Poster khi VPS reload, git pull, hay docker restart)
    if os.path.exists(SERIES_DATA_DIR):
        for entry in os.listdir(SERIES_DATA_DIR):
            s_dir = os.path.join(SERIES_DATA_DIR, entry)
            if not os.path.isdir(s_dir) or entry.startswith("."):
                continue
            info_file = os.path.join(s_dir, "info.json")
            if os.path.isfile(info_file):
                try:
                    with open(info_file, "r", encoding="utf-8") as inf_f:
                        info = json.load(inf_f)
                    s_id = info.get("id", entry)

                    # Quét tìm file poster hiện diện trong folder riêng của series
                    detected_poster = info.get("poster_path", "")
                    if not detected_poster or not os.path.isfile(detected_poster):
                        for cand in [
                            f"poster_{s_id}.jpg", f"poster_{s_id}.png", f"poster_{s_id}.jpeg", f"poster_{s_id}.webp",
                            "poster.jpg", "poster.png", "poster.jpeg", "poster.webp"
                        ]:
                            cand_p = os.path.join(s_dir, cand)
                            if os.path.isfile(cand_p):
                                detected_poster = cand_p
                                break

                    if s_id not in vault["series"]:
                        # Khôi phục series hoàn chỉnh từ thư mục
                        ep_file = os.path.join(s_dir, "episodes.json")
                        eps = {}
                        if os.path.isfile(ep_file):
                            try:
                                with open(ep_file, "r", encoding="utf-8") as ef:
                                    eps = json.load(ef)
                            except Exception:
                                pass
                        vault["series"][s_id] = {
                            "id": s_id,
                            "name": info.get("name", s_id),
                            "characters": info.get("characters", ""),
                            "poster_path": detected_poster,
                            "episodes": eps,
                            "created_at": info.get("created_at", datetime.now().isoformat()),
                            "updated_at": info.get("updated_at", datetime.now().isoformat())
                        }
                    else:
                        # Series đã có trong vault, bổ sung poster nếu vault chưa lưu đường dẫn thực tế
                        if not vault["series"][s_id].get("poster_path") and detected_poster:
                            vault["series"][s_id]["poster_path"] = detected_poster
                        # Merge thêm các tập nếu info trên đĩa có bổ sung
                        ep_file = os.path.join(s_dir, "episodes.json")
                        if os.path.isfile(ep_file):
                            try:
                                with open(ep_file, "r", encoding="utf-8") as ef:
                                    f_eps = json.load(ef)
                                if isinstance(f_eps, dict):
                                    for ep_k, ep_v in f_eps.items():
                                        if ep_k not in vault["series"][s_id].get("episodes", {}):
                                            vault["series"][s_id].setdefault("episodes", {})[ep_k] = ep_v
                            except Exception:
                                pass
                except Exception as e:
                    logger.warning(f"Lỗi khôi phục series từ folder {s_dir}: {e}")

    # Đọc active_series từ active_series.json trong series_data
    if os.path.exists(ACTIVE_SERIES_FILE):
        try:
            with open(ACTIVE_SERIES_FILE, "r", encoding="utf-8") as f:
                act = json.load(f)
                if act.get("active_series_id") and act["active_series_id"] in vault["series"]:
                    vault["active_series_id"] = act["active_series_id"]
        except Exception:
            pass

    # Tự động chuẩn hóa các thư mục/series cũ bị lỗi tiếng Việt gạch chân (Unicode Mangling)
    vault, was_migrated = migrate_legacy_series_slugs(vault)

    # Đảm bảo active_series_id hợp lệ
    if vault.get("active_series_id") not in vault.get("series", {}):
        if vault.get("series"):
            vault["active_series_id"] = next(iter(vault["series"]))
        else:
            vault["active_series_id"] = "default"
            vault["series"]["default"] = _get_default_vault()["series"]["default"]

    # Tự động đồng bộ ngược lại các file info.json
    for s_id, s_data in vault.get("series", {}).items():
        try:
            _sync_series_to_folder(s_id, s_data)
        except Exception as e:
            logger.warning(f"Lỗi sync folder series {s_id}: {e}")

    if was_migrated:
        save_series_vault(vault)

    return vault


def save_series_vault(data: Dict[str, Any]) -> bool:
    """Lưu dữ liệu Ký ức Series an toàn nguyên tử vào cấu trúc folder series_data/<s_id>/ và series_vault.json."""
    ok = atomic_write_json(VAULT_FILE, data)
    if not ok:
        return False

    # Lưu active_series_id
    atomic_write_json(ACTIVE_SERIES_FILE, {"active_series_id": data.get("active_series_id", "default")})

    # Cập nhật từng folder riêng cho series
    for s_id, s_data in data.get("series", {}).items():
        _sync_series_to_folder(s_id, s_data)

    return True


def _copy_warehouse_file(source, destination):
    descriptor, temp_path = tempfile.mkstemp(dir=os.path.dirname(destination), suffix=".tmp")
    os.close(descriptor)
    try:
        shutil.copy2(source, temp_path)
        if os.path.getsize(temp_path) <= 0:
            raise ValueError("File nguồn trong kho bị rỗng.")
        os.replace(temp_path, destination)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)


def save_series_episode_output(
    series_id: str,
    episode_num: int,
    video_path: str,
    srt_path: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    *, keep_source: bool = False
) -> Dict[str, str]:
    """
    Tổ chức cấu trúc lưu trữ đầu ra chuyên nghiệp theo từng Series:
    series_data/<series_id>/outputs/tap_{ep:02d}/
      ├── video.mp4 (video thành phẩm)
      ├── subtitle.srt (phụ đề tiếng Việt)
      └── metadata.json (toàn bộ nội dung viral: Reels, TikTok, Shorts, pinned comment)
    """
    clean_s_id = slugify_vietnamese(series_id)
    s_dir = os.path.join(SERIES_DATA_DIR, clean_s_id)
    os.makedirs(s_dir, exist_ok=True)
    out_dir = os.path.join(s_dir, "outputs", f"tap_{int(episode_num):02d}")
    os.makedirs(out_dir, exist_ok=True)

    dest_video = os.path.join(out_dir, f"{clean_s_id}_tap_{int(episode_num):02d}.mp4")
    if video_path and os.path.isfile(video_path):
        if os.path.abspath(video_path) != os.path.abspath(dest_video):
            _copy_warehouse_file(video_path, dest_video)
            # Dọn dẹp file tạm trung gian trong downloads/ để tránh nhân đôi dung lượng đĩa
            try:
                norm_p = os.path.normpath(os.path.abspath(video_path))
                if not keep_source and (os.sep + "downloads" + os.sep in norm_p or norm_p.endswith(os.sep + "downloads")) and os.path.exists(dest_video) and os.path.getsize(dest_video) > 0:
                    os.remove(video_path)
            except Exception:
                pass
    else:
        dest_video = video_path

    dest_srt = os.path.join(out_dir, f"{clean_s_id}_tap_{int(episode_num):02d}.srt")
    if srt_path and os.path.isfile(srt_path):
        if os.path.abspath(srt_path) != os.path.abspath(dest_srt):
            _copy_warehouse_file(srt_path, dest_srt)
            try:
                norm_s = os.path.normpath(os.path.abspath(srt_path))
                if not keep_source and (os.sep + "downloads" + os.sep in norm_s or norm_s.endswith(os.sep + "downloads")) and os.path.exists(dest_srt) and os.path.getsize(dest_srt) > 0:
                    os.remove(srt_path)
            except Exception:
                pass
    elif not os.path.exists(dest_srt) and srt_path:
        dest_srt = srt_path

    dest_meta = os.path.join(out_dir, "metadata.json")
    if metadata:
        atomic_write_json(dest_meta, metadata)

    return {
        "video_path": dest_video,
        "srt_path": dest_srt,
        "metadata_path": dest_meta,
        "output_dir": out_dir
    }


# ==============================================================================
# QUẢN LÝ KHO VIDEO SERIES THÀNH PHẨM (SERIES OUTPUTS WAREHOUSE)
# Lưu trữ và phân loại video theo thứ tự tập, không bắt buộc nạp ngay vào Queue
# ==============================================================================

def list_series_warehouse(series_id: str) -> List[Dict[str, Any]]:
    """
    Lấy danh sách toàn bộ các tập video đã hoàn thành trong kho của series:
    Kết hợp dữ liệu vật lý từ thư mục `series_data/<series_id>/outputs/tap_{ep:02d}/`
    và dữ liệu bộ nhớ Ký Ức `series_vault.json` / `episodes.json` (bao gồm cả tập lưu trên Telegram Cloud),
    đảm bảo khi đổi series hoặc dọn ổ cứng VPS vẫn không bao giờ bị mất danh sách tập.
    """
    s_dir = os.path.join(SERIES_DATA_DIR, series_id, "outputs")
    episodes_by_num: Dict[int, Dict[str, Any]] = {}

    if os.path.isdir(s_dir):
        for entry in os.listdir(s_dir):
            full_path = os.path.join(s_dir, entry)
            if not os.path.isdir(full_path):
                continue
            m = re.search(r"(\d+)", entry)
            if not m:
                continue
            ep_num = int(m.group(1))

            vid_file = None
            for f in os.listdir(full_path):
                if f.lower().endswith(".mp4"):
                    candidate = os.path.join(full_path, f)
                    if os.path.isfile(candidate) and os.path.getsize(candidate) > 0:
                        vid_file = candidate
                        break

            srt_file = None
            for f in os.listdir(full_path):
                if f.lower().endswith(".srt"):
                    srt_file = os.path.join(full_path, f)
                    break

            meta_file = os.path.join(full_path, "metadata.json")
            meta = {}
            if os.path.isfile(meta_file):
                try:
                    with open(meta_file, "r", encoding="utf-8") as mf:
                        meta = json.load(mf)
                except Exception:
                    pass

            size_bytes = os.path.getsize(vid_file) if (vid_file and os.path.isfile(vid_file)) else 0
            size_mb = round(size_bytes / (1024 * 1024), 1)
            if size_mb == 0 and meta.get("size_mb"):
                size_mb = float(meta.get("size_mb"))

            title = meta.get("title") or meta.get("episode_hook") or f"Tập {ep_num}"
            hook = meta.get("episode_hook") or meta.get("hook_3s", "")
            summary = meta.get("summary", "")
            has_cloud = bool(meta.get("telegram_file_id"))

            episodes_by_num[ep_num] = {
                "episode": ep_num,
                "folder": full_path,
                "video_path": vid_file,
                "srt_path": srt_file,
                "metadata_path": meta_file if os.path.isfile(meta_file) else None,
                "metadata": meta,
                "title": title,
                "hook": hook,
                "summary": summary,
                "size_mb": size_mb,
                "has_video": bool((vid_file and os.path.isfile(vid_file)) or has_cloud),
                "has_srt": bool(srt_file and os.path.isfile(srt_file)),
                "has_meta": bool(meta),
                "has_cloud": has_cloud
            }

    # Hợp nhất (Merge) các tập từ series_vault.json / episodes.json nếu thư mục outputs/ chưa có hoặc đã dọn MP4
    try:
        vault = load_series_vault()
        vault_eps = vault.get("series", {}).get(series_id, {}).get("episodes", {})
        if isinstance(vault_eps, dict):
            for ep_k, ep_v in vault_eps.items():
                if not isinstance(ep_v, dict):
                    continue
                try:
                    ep_num = int(ep_v.get("episode") or ep_k)
                except Exception:
                    continue

                if ep_num in episodes_by_num:
                    item = episodes_by_num[ep_num]
                    meta = item.get("metadata") or {}
                    if ep_v.get("telegram_file_id") and not meta.get("telegram_file_id"):
                        meta["telegram_file_id"] = ep_v["telegram_file_id"]
                        item["has_cloud"] = True
                        item["has_video"] = True
                    if ep_v.get("telegram_msg_link") and not meta.get("telegram_msg_link"):
                        meta["telegram_msg_link"] = ep_v["telegram_msg_link"]
                    if ep_v.get("telegram_msg_id") and not meta.get("telegram_msg_id"):
                        meta["telegram_msg_id"] = ep_v["telegram_msg_id"]
                    if item.get("size_mb", 0) == 0 and ep_v.get("size_mb"):
                        item["size_mb"] = float(ep_v["size_mb"])
                    if (not item.get("title") or item["title"] == f"Tập {ep_num}") and ep_v.get("title"):
                        item["title"] = ep_v["title"]
                    if not item.get("hook") and ep_v.get("hook"):
                        item["hook"] = ep_v["hook"]
                    if not item.get("summary") and ep_v.get("summary"):
                        item["summary"] = ep_v["summary"]
                    item["metadata"] = meta
                else:
                    default_folder = os.path.join( s_dir, f"tap_{ep_num:02d}")
                    has_cloud = bool(ep_v.get("telegram_file_id"))
                    size_mb = float(ep_v.get("size_mb", 0) or 0)
                    title = ep_v.get("title") or f"Tập {ep_num}"
                    hook = ep_v.get("hook") or ""
                    summary = ep_v.get("summary") or ""
                    meta = {
                        "episode": ep_num,
                        "title": title,
                        "episode_hook": hook,
                        "summary": summary,
                        "telegram_file_id": ep_v.get("telegram_file_id"),
                        "telegram_msg_id": ep_v.get("telegram_msg_id"),
                        "telegram_msg_link": ep_v.get("telegram_msg_link"),
                        "size_mb": size_mb,
                    }
                    episodes_by_num[ep_num] = {
                        "episode": ep_num,
                        "folder": default_folder,
                        "video_path": None,
                        "srt_path": None,
                        "metadata_path": None,
                        "metadata": meta,
                        "title": title,
                        "hook": hook,
                        "summary": summary,
                        "size_mb": size_mb,
                        "has_video": has_cloud,
                        "has_srt": False,
                        "has_meta": True,
                        "has_cloud": has_cloud,
                    }
    except Exception as e:
        logger.warning(f"Lỗi merge episodes từ vault cho kho {series_id}: {e}")

    episodes = list(episodes_by_num.values())
    episodes.sort(key=lambda x: x["episode"])
    return episodes


def get_warehouse_episode(series_id: str, episode_num: int) -> Optional[Dict[str, Any]]:
    """Lấy thông tin chi tiết một tập trong kho."""
    for item in list_series_warehouse(series_id):
        if item["episode"] == int(episode_num):
            return item
    return None


def delete_warehouse_episode(series_id: str, episode_num: int, remove_from_memory: bool = True) -> bool:
    """Xóa 1 tập khỏi kho lưu trữ outputs và tùy chọn xóa khỏi Ký ức Series."""
    ep_item = get_warehouse_episode(series_id, episode_num)
    if not ep_item:
        return False
    try:
        if ep_item.get("folder") and os.path.exists(ep_item["folder"]):
            shutil.rmtree(ep_item["folder"], ignore_errors=True)
        if remove_from_memory:
            vault = load_series_vault()
            if series_id in vault.get("series", {}):
                ep_key = str(episode_num)
                if ep_key in vault["series"][series_id].get("episodes", {}):
                    del vault["series"][series_id]["episodes"][ep_key]
                    save_series_vault(vault)
        return True
    except Exception as e:
        logger.error(f"Lỗi xóa tập {episode_num} trong kho {series_id}: {e}")
        return False


def clear_series_warehouse(series_id: str, wipe_memory: bool = True) -> bool:
    """Xóa toàn bộ các video thành phẩm trong kho của series và xóa bộ nhớ tập."""
    s_dir = os.path.join(SERIES_DATA_DIR, series_id, "outputs")
    try:
        if os.path.exists(s_dir):
            for entry in os.listdir(s_dir):
                full_path = os.path.join(s_dir, entry)
                if os.path.isdir(full_path):
                    shutil.rmtree(full_path, ignore_errors=True)
                elif os.path.isfile(full_path):
                    try:
                        os.remove(full_path)
                    except Exception:
                        pass
        if wipe_memory:
            reset_series_episodes(series_id)
        return True
    except Exception as e:
        logger.error(f"Lỗi xóa toàn bộ kho {series_id}: {e}")
        return False


def update_warehouse_episode_metadata(
    series_id: str,
    episode_num: int,
    title: str,
    hook: Optional[str] = None,
    summary: Optional[str] = None,
    status: Optional[str] = None,
    **kwargs
) -> bool:
    """Cập nhật tiêu đề, hook, tóm tắt và trạng thái của một tập trong kho và đồng bộ sang Ký ức."""
    ep_item = get_warehouse_episode(series_id, episode_num)
    folder = (ep_item.get("folder") if ep_item else None) or os.path.join(SERIES_DATA_DIR, series_id, "outputs", f"tap_{int(episode_num):02d}")
    os.makedirs(folder, exist_ok=True)

    meta_file = os.path.join(folder, "metadata.json")
    meta = (ep_item.get("metadata") if ep_item else None) or {}
    meta["title"] = title.strip()
    if hook is not None:
        meta["episode_hook"] = hook.strip()
        meta["hook_3s"] = hook.strip()
    if summary is not None:
        meta["summary"] = summary.strip()
    if status is not None:
        meta["status"] = status.strip()
    for k, v in kwargs.items():
        if v is not None:
            meta[k] = v

    tags = "#drama #viral #shorts"
    meta["reels_caption"] = f"{meta['title']}\n\n{meta.get('summary', '')}\n\n{tags}"
    meta["tiktok_caption"] = f"{meta['title']}\n\n{tags}"
    meta["yt_description"] = f"{meta['title']}\n\n{meta.get('summary', '')}\n\n{tags}"

    ok = atomic_write_json(meta_file, meta)
    if not ok:
        return False

    # Đồng bộ sang Ký Ức Series
    add_episode_to_series(
        series_id,
        episode_num,
        title=meta["title"],
        summary=meta.get("summary", ""),
        hook=meta.get("episode_hook", "")
    )
    return True


def save_warehouse_telegram_file_id(series_id: str, episode_num: int, file_id: str) -> bool:
    """Lưu telegram_file_id của video đã upload lên Telegram Cloud vào metadata.json và series_vault.json."""
    try:
        clean_s_id = slugify_vietnamese(series_id)
        meta_dir = os.path.join(SERIES_DATA_DIR, clean_s_id, "outputs", f"tap_{int(episode_num):02d}")
        os.makedirs(meta_dir, exist_ok=True)
        meta_file = os.path.join(meta_dir, "metadata.json")
        meta = {}
        if os.path.exists(meta_file):
            try:
                with open(meta_file, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass
        meta["telegram_file_id"] = str(file_id)
        if not meta.get("title"):
            meta["title"] = f"Tập {episode_num}"
        atomic_write_json(meta_file, meta)

        # Cập nhật thêm vào series_vault.json để đảm bảo tính toàn vẹn
        vault = load_series_vault()
        if clean_s_id in vault.get("series", {}):
            ep_k = str(episode_num)
            if "episodes" not in vault["series"][clean_s_id]:
                vault["series"][clean_s_id]["episodes"] = {}
            if ep_k not in vault["series"][clean_s_id]["episodes"]:
                vault["series"][clean_s_id]["episodes"][ep_k] = {
                    "episode": int(episode_num),
                    "title": f"Tập {episode_num}",
                    "created_at": datetime.now().isoformat()
                }
            vault["series"][clean_s_id]["episodes"][ep_k]["telegram_file_id"] = str(file_id)
            save_series_vault(vault)
        return True
    except Exception as e:
        logger.warning(f"Không thể lưu telegram_file_id vào kho {series_id} tập {episode_num}: {e}")
    return False



def format_warehouse_dashboard(
    series_id: Optional[str] = None,
    queued_episodes: Optional[Dict[int, str]] = None
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Tạo nội dung Dashboard hiển thị danh sách toàn bộ video thành phẩm trong kho theo thứ tự tập.
    queued_episodes: dict {episode_num: scheduled_time_str} của các tập đã nạp vào Queue.
    """
    vault = load_series_vault()
    s_id = series_id or vault.get("active_series_id", "default")
    s_info = vault.get("series", {}).get(s_id, {})
    s_name = s_info.get("name", s_id)

    episodes = list_series_warehouse(s_id)
    queued_map = queued_episodes or {}

    total_count = len(episodes)
    total_size_mb = sum(ep.get("size_mb", 0) for ep in episodes)

    lines = [
        "📦 **KHO VIDEO SERIES THÀNH PHẨM (THEO THỨ TỰ TẬP)**",
        "─────────────────────────────",
        f"📺 **Series:** `{s_name}` (`{s_id}`)",
        f"📊 **Số tập trong kho:** `{total_count}` tập",
        f"💾 **Dung lượng lưu trữ:** `{total_size_mb:.1f} MB`\n"
    ]

    if not episodes:
        lines.append("⚠️ _Kho video của series này hiện đang trống._")
        lines.append("💡 _Khi bạn dịch video (đơn lẻ hoặc theo lô batch), các video đã hard-sub kèm kịch bản sẽ được lưu trữ tự động tại đây theo thứ tự tập 1, 2, 3...!_")
    else:
        lines.append("📋 **DANH SÁCH TẬP TRONG KHO (SẮP THEO THỨ TỰ):**")
        missing_mp4_count = 0
        for ep in episodes:
            ep_num = ep["episode"]
            title = ep.get("title", f"Tập {ep_num}")
            hook = ep.get("hook", "")
            size = ep.get("size_mb", 0)

            # Xác định trạng thái: đã nạp vào Queue hay đang chờ trong kho
            if ep_num in queued_map:
                sched_str = queued_map[ep_num]
                status_txt = f"⏰ Đang Chờ Phát (`{sched_str}`)"
            else:
                status_txt = "📦 Trong Kho (Chờ phát sóng)"

            # Kiểm tra xem có file mp4 thực tế hoặc video đã lưu Telegram Cloud
            has_cloud = bool(ep.get("metadata", {}).get("telegram_file_id")) or bool(ep.get("has_cloud"))
            if size > 0 and ep.get("video_path") and os.path.isfile(ep.get("video_path")):
                media_badge = f"🟢 `{size} MB`"
            elif has_cloud:
                media_badge = f"☁️ `Telegram Cloud ({size} MB)`" if size > 0 else "☁️ `Telegram Cloud`"
            else:
                media_badge = f"📝 `Đã lưu Ký Ức ({size} MB)`" if size > 0 else "📝 `Đã lưu Ký Ức / Chờ MP4`"
                missing_mp4_count += 1

            hook_txt = f"\n  🎯 Hook: _{hook}_" if hook else ""
            lines.append(f"• **Tập {ep_num}:** `{title}` [{media_badge}]{hook_txt}\n  Trạng thái: {status_txt}")

        lines.append("─────────────────────────────")
        if missing_mp4_count > 0:
            lines.append(f"ℹ️ _Có `{missing_mp4_count}` tập đang lưu bản ghi Ký Ức (file MP4 gốc trên ổ đĩa đã dọn hoặc chờ đồng bộ)._")
        lines.append("💡 _Video trong kho đã được đóng gói chuẩn kèm Subtitle SRT và kịch bản viral (Reels, TikTok, Shorts)._")
        lines.append("👉 _Bấm nút bên dưới để nạp tất cả vào Queue giờ vàng hoặc chọn từng tập để quản lý._")

    # Hiển thị danh sách các Series khác đang có tập trong kho để người dùng không tưởng nhầm bị mất khi đổi series
    other_with_eps = []
    for o_id, o_data in vault.get("series", {}).items():
        if o_id == s_id:
            continue
        o_cnt = len(o_data.get("episodes", {}))
        if o_cnt > 0:
            other_with_eps.append(f"`{o_data.get('name', o_id)}` ({o_cnt} tập)")
    if other_with_eps:
        lines.append("\n📚 **Kho các Series khác vẫn được bảo toàn:** " + ", ".join(other_with_eps))
        lines.append("👉 _Bấm nút `📂 Kho: ...` bên dưới để chuyển nhanh sang xem kho của Series trước!_")

    return "\n".join(lines), episodes


# ==============================================================================
# QUẢN LÝ TỪ ĐIỂN NHÂN VẬT & QUY ƯỚC XƯNG HÔ (SERIES CHARACTERS VAULT)
# ==============================================================================

def load_characters_vault() -> Dict[str, Any]:
    """Tải dữ liệu Từ điển Nhân vật & Xưng hô từ series_characters.json và đồng bộ thư mục riêng."""
    data = {}
    if os.path.exists(CHARACTERS_FILE):
        try:
            with open(CHARACTERS_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
                if isinstance(raw, dict):
                    data = raw
        except Exception as e:
            logger.error(f"[CharactersVault] Lỗi đọc file {CHARACTERS_FILE}: {e}")

    # Đọc thêm từ từng thư mục series nếu có
    if os.path.exists(SERIES_DATA_DIR):
        for s_id in os.listdir(SERIES_DATA_DIR):
            c_file = os.path.join(SERIES_DATA_DIR, s_id, "characters.json")
            if os.path.isfile(c_file) and s_id not in data:
                try:
                    with open(c_file, "r", encoding="utf-8") as cf:
                        data[s_id] = json.load(cf)
                except Exception:
                    pass

    return data


def save_characters_vault(data: Dict[str, Any]) -> bool:
    """Lưu dữ liệu Từ điển Nhân vật & Xưng hô an toàn nguyên tử vào file master và từng thư mục series riêng."""
    ok = atomic_write_json(CHARACTERS_FILE, data)
    if not ok:
        return False

    # Đồng bộ lưu vào từng folder series_data/<s_id>/characters.json
    for s_id, c_data in data.items():
        s_dir = os.path.join(SERIES_DATA_DIR, s_id)
        os.makedirs(s_dir, exist_ok=True)
        c_path = os.path.join(s_dir, "characters.json")
        atomic_write_json(c_path, c_data)

    return True


def get_series_character_data(series_id: str) -> Dict[str, Any]:
    """Lấy dữ liệu nhân vật, từ điển và quan hệ của một series."""
    c_vault = load_characters_vault()
    if series_id in c_vault:
        return c_vault[series_id]
    return {
        "series_id": series_id,
        "glossary": {},
        "characters": [],
        "relationships": []
    }


def add_character_to_series(
    series_id: str,
    name: str,
    role: str = "",
    self_pronoun: str = "",
    call_others: str = "",
    gender: str = ""
) -> bool:
    """Thêm hoặc cập nhật một nhân vật vào series."""
    clean_name = name.strip()
    if not clean_name:
        return False
    c_vault = load_characters_vault()
    if series_id not in c_vault:
        c_vault[series_id] = {
            "series_id": series_id,
            "glossary": {},
            "characters": [],
            "relationships": []
        }
    chars = c_vault[series_id].setdefault("characters", [])
    found = False
    for ch in chars:
        if ch.get("name", "").lower() == clean_name.lower():
            ch["name"] = clean_name
            if role:
                ch["role"] = role.strip()
            if self_pronoun:
                ch["self_pronoun"] = self_pronoun.strip()
            if call_others:
                ch["call_others"] = call_others.strip()
            if gender:
                ch["gender"] = gender.strip()
            found = True
            break
    if not found:
        chars.append({
            "name": clean_name,
            "role": role.strip(),
            "gender": gender.strip(),
            "self_pronoun": self_pronoun.strip(),
            "call_others": call_others.strip()
        })
    return save_characters_vault(c_vault)


def delete_character_from_series(series_id: str, char_name: str) -> bool:
    """Xóa một nhân vật khỏi series."""
    clean_name = char_name.strip().lower()
    c_vault = load_characters_vault()
    if series_id not in c_vault:
        return False
    chars = c_vault[series_id].get("characters", [])
    initial_len = len(chars)
    c_vault[series_id]["characters"] = [ch for ch in chars if ch.get("name", "").strip().lower() != clean_name]
    if len(c_vault[series_id]["characters"]) != initial_len:
        return save_characters_vault(c_vault)
    return False


def add_glossary_term(series_id: str, original_term: str, translated_term: str) -> bool:
    """Thêm một từ vào từ điển tra cứu (ví dụ: 诺常在 = Nặc Thường Tại)."""
    orig = original_term.strip()
    trans = translated_term.strip()
    if not orig or not trans:
        return False
    c_vault = load_characters_vault()
    if series_id not in c_vault:
        c_vault[series_id] = {
            "series_id": series_id,
            "glossary": {},
            "characters": [],
            "relationships": []
        }
    gloss = c_vault[series_id].setdefault("glossary", {})
    gloss[orig] = trans
    return save_characters_vault(c_vault)


def delete_glossary_term(series_id: str, original_term: str) -> bool:
    """Xóa một từ khỏi từ điển tra cứu."""
    orig = original_term.strip()
    c_vault = load_characters_vault()
    if series_id not in c_vault:
        return False
    gloss = c_vault[series_id].get("glossary", {})
    if orig in gloss:
        del gloss[orig]
        return save_characters_vault(c_vault)
    return False


def build_strict_glossary_prompt(series_id: str) -> str:
    """
    Tạo đoạn quy tắc Từ điển & Xưng hô chuẩn chỉ để nạp thẳng vào AI dịch thuật (HaruAI/Gemini).
    Đảm bảo 100% không bị dịch sai tên Hán-Việt và không bị lộn xưng hô.
    """
    cdata = get_series_character_data(series_id)
    chars = cdata.get("characters", [])
    glossary = cdata.get("glossary", {})
    rels = cdata.get("relationships", [])

    if not chars and not glossary:
        return ""

    parts = [
        "=== BẢNG TỪ ĐIỂN TÊN RIÊNG & QUY ƯỚC XƯNG HÔ BẮT BUỘC ==="
    ]

    if glossary:
        parts.append("[BẢNG TRA CỨU TỪ GỐC -> TIẾNG VIỆT (BẮT BUỘC TUÂN THỦ 100%)]:")
        for orig, vi in glossary.items():
            parts.append(f"  • {orig} -> {vi}")

    if chars:
        parts.append("\n[DANH SÁCH NHÂN VẬT & ĐẠI TỪ XƯNG HÔ]:")
        for idx, ch in enumerate(chars, 1):
            name = ch.get("name", "")
            role = ch.get("role", "")
            self_p = ch.get("self_pronoun", "")
            call_o = ch.get("call_others", "")
            desc = f"{idx}. {name}"
            if role:
                desc += f" ({role})"
            parts.append(desc)
            if self_p:
                parts.append(f"   - Tự xưng: \"{self_p}\"")
            if call_o:
                parts.append(f"   - Gọi người khác: \"{call_o}\"")

    if rels:
        parts.append("\n[QUY ƯỚC MỐI QUAN HỆ CỤ THỂ]:")
        for r in rels:
            parts.append(f"  • {r}")

    parts.append(
        "\n[NGHIÊM CẤM]: Tuyệt đối không tự ý đổi xưng hô sang 'Tôi - Bạn' nếu đã có quy định trên. Giữ nguyên 100% tên riêng theo bảng tra."
    )
    return "\n".join(parts)


def import_series_profile(series_id: str, raw_text: str) -> Dict[str, Any]:
    """
    Nạp nhanh toàn diện hồ sơ Series từ văn bản do người dùng dán vào:
    - Nhận diện phần Tổng quan / Bối cảnh / Cốt truyện
    - Nhận diện các cặp từ điển Tên riêng (Glossary: Từ_Gốc = Tên_Dịch hoặc A -> B)
    - Nhận diện danh sách Nhân vật (Tên | Vai trò | Tự xưng | Cách gọi)
    """
    if not raw_text or not raw_text.strip():
        return {"success": False, "error": "Văn bản rỗng"}

    lines = raw_text.strip().splitlines()
    overview_lines = []
    glossary_added = 0
    characters_added = 0
    current_section = "overview"

    for line in lines:
        line_s = line.strip()
        if not line_s:
            continue

        lower = line_s.lower()
        if any(lower.startswith(k) for k in [
            "tổng quan:", "bối cảnh:", "cốt truyện:", "tóm tắt:", "synopsis:", "overview:", "ghi chú:"
        ]):
            current_section = "overview"
            val = re.sub(r"^(tổng quan|bối cảnh|cốt truyện|tóm tắt|synopsis|overview|ghi chú):\s*", "", line_s, flags=re.I).strip()
            if val:
                overview_lines.append(val)
            continue
        elif any(lower.startswith(k) for k in [
            "từ điển:", "tên riêng:", "glossary:", "bảng tra:", "thuật ngữ:"
        ]):
            current_section = "glossary"
            continue
        elif any(lower.startswith(k) for k in [
            "nhân vật:", "dàn nhân vật:", "characters:", "vai vế:"
        ]):
            current_section = "characters"
            continue

        # Cặp từ điển: chứa = hoặc ->
        if ("=" in line_s or "->" in line_s) and current_section != "characters":
            sep = "=" if "=" in line_s else "->"
            parts = [p.strip() for p in line_s.split(sep, 1)]
            if len(parts) == 2 and parts[0] and parts[1]:
                add_glossary_term(series_id, parts[0], parts[1])
                glossary_added += 1
                continue

        # Nhân vật: phân cách bằng |
        if "|" in line_s:
            parts = [p.strip() for p in line_s.split("|")]
            name = parts[0]
            role = parts[1] if len(parts) > 1 else ""
            self_p = parts[2] if len(parts) > 2 else ""
            call_o = parts[3] if len(parts) > 3 else ""
            if name:
                add_character_to_series(series_id, name=name, role=role, self_pronoun=self_p, call_others=call_o)
                characters_added += 1
                continue

        if current_section == "glossary" and ":" in line_s:
            parts = [p.strip() for p in line_s.split(":", 1)]
            if len(parts) == 2 and parts[0] and parts[1]:
                add_glossary_term(series_id, parts[0], parts[1])
                glossary_added += 1
                continue

        if current_section == "characters" and ":" in line_s:
            parts = [p.strip() for p in line_s.split(":", 1)]
            if len(parts) == 2 and parts[0] and parts[1]:
                add_character_to_series(series_id, name=parts[0], role=parts[1])
                characters_added += 1
                continue

        # Dòng văn bản bình thường thuộc overview
        overview_lines.append(line_s)

    if overview_lines:
        new_overview = "\n".join(overview_lines).strip()
        update_series_info(series_id, characters=new_overview)

    return {
        "success": True,
        "overview_updated": bool(overview_lines),
        "glossary_count": glossary_added,
        "characters_count": characters_added
    }


def format_characters_dashboard(series_id: str) -> str:
    """Định dạng giao diện xem danh sách Nhân vật và Từ điển trên Telegram."""
    series_obj = get_series(series_id)
    series_name = series_obj.get("name", series_id) if series_obj else series_id
    cdata = get_series_character_data(series_id)
    chars = cdata.get("characters", [])
    glossary = cdata.get("glossary", {})

    lines = [
        f"👥 **QUẢN LÝ NHÂN VẬT & TỪ ĐIỂN: {series_name}**",
        "─────────────────────────────",
        f"🏷️ **Mã Series:** `{series_id}`\n",
        f"🎭 **DANH SÁCH NHÂN VẬT ({len(chars)}):**"
    ]

    if not chars:
        lines.append("⚠️ _Chưa có nhân vật nào. Bấm nút [➕ Thêm Nhân Vật] bên dưới!_")
    else:
        for idx, ch in enumerate(chars, 1):
            name = ch.get("name", "Chưa đặt tên")
            role = ch.get("role", "")
            self_p = ch.get("self_pronoun", "")
            call_o = ch.get("call_others", "")
            lines.append(f"**{idx}. {name}**" + (f" - _{role}_" if role else ""))
            pronoun_info = []
            if self_p:
                pronoun_info.append(f"Xưng: `{self_p}`")
            if call_o:
                pronoun_info.append(f"Gọi: `{call_o}`")
            if pronoun_info:
                lines.append(f"   👉 {' | '.join(pronoun_info)}")

    lines.append(f"\n📖 **TỪ ĐIỂN HÁN-VIỆT TÊN RIÊNG ({len(glossary)} từ):**")
    if not glossary:
        lines.append("⚠️ _Chưa có từ điển. Bấm nút [📖 Thêm Từ Điển Tên] để AI không bao giờ dịch sai tên gốc!_")
    else:
        gloss_items = [f"`{k}` ➔ **{v}**" for k, v in glossary.items()]
        lines.append(" • " + "\n • ".join(gloss_items[:20]))
        if len(glossary) > 20:
            lines.append(f"_... và {len(glossary) - 20} từ khác._")

    lines.append("─────────────────────────────")
    lines.append("💡 _Dữ liệu ở đây sẽ được tự động nạp thẳng vào HaruAI mỗi lần bấm Dịch!_")
    return "\n".join(lines)


def list_series() -> List[Dict[str, Any]]:
    """Liệt kê danh sách tất cả các Series."""
    vault = load_series_vault()
    result = []
    for s_id, s_data in vault.get("series", {}).items():
        ep_count = len(s_data.get("episodes", {}))
        result.append({
            "id": s_id,
            "name": s_data.get("name", s_id),
            "characters": s_data.get("characters", ""),
            "episode_count": ep_count,
            "is_active": (s_id == vault.get("active_series_id")),
            "updated_at": s_data.get("updated_at", "")
        })
    return result


def get_series(series_id: str) -> Optional[Dict[str, Any]]:
    """Lấy dữ liệu chi tiết của một series cụ thể."""
    vault = load_series_vault()
    return vault.get("series", {}).get(series_id)


def get_active_series() -> Dict[str, Any]:
    """Lấy series hiện đang được chọn làm mặc định."""
    vault = load_series_vault()
    active_id = vault.get("active_series_id", "default")
    series_dict = vault.get("series", {})
    if active_id in series_dict:
        return series_dict[active_id]
    if series_dict:
        first_id = next(iter(series_dict))
        return series_dict[first_id]
    return _get_default_vault()["series"]["default"]


def get_series_poster(series_id: str) -> Optional[str]:
    """
    Lấy đường dẫn poster bìa của một series cụ thể.
    Ưu tiên file poster trong thư mục riêng: series_data/<series_id>/poster_<series_id>.jpg.
    """
    s_dir = os.path.join(SERIES_DATA_DIR, series_id)
    vault = load_series_vault()
    s_data = vault.get("series", {}).get(series_id, {})
    stored_path = s_data.get("poster_path")
    if stored_path and os.path.isfile(stored_path):
        return os.path.abspath(stored_path)

    # Quét trong thư mục riêng của series
    if os.path.isdir(s_dir):
        for candidate in [
            f"poster_{series_id}.jpg",
            f"poster_{series_id}.png",
            f"poster_{series_id}.jpeg",
            f"poster_{series_id}.webp",
            "poster.jpg",
            "poster.png",
            "poster.jpeg",
            "poster.webp"
        ]:
            cand_p = os.path.join(s_dir, candidate)
            if os.path.isfile(cand_p):
                s_data["poster_path"] = cand_p
                save_series_vault(vault)
                return os.path.abspath(cand_p)

    return None


def set_series_poster(series_id: str, source_image_path: str) -> str:
    """
    Lưu poster bìa cho series vào đúng folder riêng: series_data/<series_id>/poster_<series_id>.jpg.
    Tên file được chuẩn hóa rõ ràng để người dùng dễ nhận biết, không lưu trong downloads/ tạm bợ.
    """
    s_dir = os.path.join(SERIES_DATA_DIR, series_id)
    os.makedirs(s_dir, exist_ok=True)

    ext = os.path.splitext(source_image_path)[1].lower()
    if not ext or ext not in [".jpg", ".jpeg", ".png", ".webp"]:
        ext = ".jpg"

    dest_filename = f"poster_{series_id}{ext}"
    dest_path = os.path.join(s_dir, dest_filename)

    if os.path.abspath(source_image_path) != os.path.abspath(dest_path):
        shutil.copy2(source_image_path, dest_path)

    vault = load_series_vault()
    if series_id in vault.get("series", {}):
        vault["series"][series_id]["poster_path"] = dest_path
        vault["series"][series_id]["updated_at"] = datetime.now().isoformat()
        save_series_vault(vault)

    # Nếu đang là series active, đồng bộ sang templates.py
    if vault.get("active_series_id") == series_id:
        try:
            from templates import set_active_poster
            set_active_poster(dest_path)
        except Exception:
            pass

    return dest_path


def delete_series_poster(series_id: str) -> bool:
    """
    Xóa poster bìa của series khỏi thư mục series_data/<series_id>/ và xóa trong vault.
    """
    vault = load_series_vault()
    s_data = vault.get("series", {}).get(series_id, {})
    stored_path = s_data.get("poster_path")
    if stored_path and os.path.isfile(stored_path):
        try:
            os.remove(stored_path)
        except Exception:
            pass

    s_dir = os.path.join(SERIES_DATA_DIR, series_id)
    if os.path.isdir(s_dir):
        for f in os.listdir(s_dir):
            if f.lower().startswith("poster") and any(f.lower().endswith(x) for x in [".jpg", ".jpeg", ".png", ".webp"]):
                try:
                    os.remove(os.path.join(s_dir, f))
                except Exception:
                    pass

    if "poster_path" in s_data:
        s_data["poster_path"] = ""
        save_series_vault(vault)

    if vault.get("active_series_id") == series_id:
        try:
            from templates import remove_active_poster
            remove_active_poster()
        except Exception:
            pass

    return True


def set_active_series(series_id: str) -> bool:
    """Chọn một series làm series hoạt động chính và đồng bộ số tập kế tiếp + poster của series đó."""
    vault = load_series_vault()
    if series_id in vault.get("series", {}):
        vault["active_series_id"] = series_id
        save_series_vault(vault)
        # Tự động đồng bộ poster và số tập kế tiếp của series này sang templates.py
        try:
            from templates import set_active_poster, remove_active_poster, set_current_episode
            poster = get_series_poster(series_id)
            if poster and os.path.isfile(poster):
                set_active_poster(poster)
            else:
                remove_active_poster()
            next_ep = get_latest_episode_num(series_id) + 1
            set_current_episode(max(1, next_ep))
        except Exception:
            pass
        return True
    return False


def create_series(series_id: str, name: str, characters: str = "") -> Dict[str, Any]:
    """Tạo một Series mới trong bộ nhớ (hoặc kích hoạt lại nếu trùng mã mà KHÔNG làm mất tập cũ)."""
    clean_id = slugify_vietnamese(series_id if series_id and series_id != "series" else name)
    vault = load_series_vault()
    existing = vault.get("series", {}).get(clean_id, {})
    new_series = {
        "id": clean_id,
        "name": name.strip() or existing.get("name", clean_id),
        "characters": characters.strip() or existing.get("characters") or "Tự động phân tích theo kịch bản",
        "poster_path": existing.get("poster_path", ""),
        "episodes": existing.get("episodes", {}),
        "created_at": existing.get("created_at") or datetime.now().isoformat(),
        "updated_at": datetime.now().isoformat()
    }
    for k in ("telegram_topic_id", "telegram_index_msg_id"):
        if k in existing:
            new_series[k] = existing[k]
    vault["series"][clean_id] = new_series
    vault["active_series_id"] = clean_id
    save_series_vault(vault)
    try:
        from templates import set_current_episode, remove_active_poster, set_active_poster
        next_ep = get_latest_episode_num(clean_id) + 1
        set_current_episode(max(1, next_ep))
        poster = get_series_poster(clean_id)
        if poster and os.path.isfile(poster):
            set_active_poster(poster)
        else:
            remove_active_poster()
    except Exception:
        pass
    return new_series


def update_series_info(series_id: str, name: Optional[str] = None, characters: Optional[str] = None) -> bool:
    """Cập nhật tên hoặc danh sách nhân vật cho series."""
    vault = load_series_vault()
    if series_id not in vault.get("series", {}):
        return False
    if name is not None:
        vault["series"][series_id]["name"] = name.strip()
    if characters is not None:
        vault["series"][series_id]["characters"] = characters.strip()
    vault["series"][series_id]["updated_at"] = datetime.now().isoformat()
    return save_series_vault(vault)


def delete_series(series_id: str) -> bool:
    """Xóa một series khỏi bộ nhớ và xóa toàn bộ thư mục dữ liệu outputs liên quan."""
    vault = load_series_vault()
    if series_id in vault.get("series", {}):
        del vault["series"][series_id]
        if vault.get("active_series_id") == series_id:
            vault["active_series_id"] = next(iter(vault.get("series", {})), "default")
        save_series_vault(vault)

        # Xóa khỏi characters vault
        c_vault = load_characters_vault()
        if series_id in c_vault:
            del c_vault[series_id]
            save_characters_vault(c_vault)

        # Xóa toàn bộ thư mục series_data/<series_id>/
        s_dir = os.path.join(SERIES_DATA_DIR, series_id)
        if os.path.exists(s_dir):
            try:
                shutil.rmtree(s_dir, ignore_errors=True)
            except Exception as e:
                logger.warning(f"Lỗi xóa folder series {s_dir}: {e}")

        return True
    return False


def add_episode_to_series(
    series_id: str,
    episode_num: int,
    title: str = "",
    summary: str = "",
    hook: str = "",
    **kwargs
) -> bool:
    """Thêm hoặc cập nhật tập mới vào lịch sử series."""
    vault = load_series_vault()
    if series_id not in vault.get("series", {}):
        return False
    ep_key = str(episode_num)
    cur_ep = vault["series"][series_id].get("episodes", {}).get(ep_key, {})
    ep_data = {
        "episode": int(episode_num),
        "title": title.strip() or cur_ep.get("title", ""),
        "summary": summary.strip() or cur_ep.get("summary", ""),
        "hook": hook.strip() or cur_ep.get("hook", ""),
        "created_at": cur_ep.get("created_at") or datetime.now().isoformat()
    }
    for k, v in kwargs.items():
        if v is not None:
            ep_data[k] = v
    if "episodes" not in vault["series"][series_id]:
        vault["series"][series_id]["episodes"] = {}
    vault["series"][series_id]["episodes"][ep_key] = ep_data
    vault["series"][series_id]["updated_at"] = datetime.now().isoformat()
    return save_series_vault(vault)


def delete_latest_episode(series_id: str) -> Optional[int]:
    """Xóa tập mới nhất của một series để cho phép làm lại tập đó."""
    vault = load_series_vault()
    if series_id not in vault.get("series", {}):
        return None
    episodes = vault["series"][series_id].get("episodes", {})
    if not episodes:
        return None
    try:
        max_ep = max(int(k) for k in episodes.keys())
    except Exception:
        max_ep = len(episodes)
    del episodes[str(max_ep)]
    vault["series"][series_id]["updated_at"] = datetime.now().isoformat()
    save_series_vault(vault)
    return max_ep


def reset_series_episodes(series_id: str) -> bool:
    """Xóa toàn bộ các tập đã làm trong series, đưa series về lại Tập 1."""
    vault = load_series_vault()
    if series_id not in vault.get("series", {}):
        return False
    vault["series"][series_id]["episodes"] = {}
    vault["series"][series_id]["updated_at"] = datetime.now().isoformat()
    return save_series_vault(vault)


def get_latest_episode_num(series_id: str) -> int:
    """Lấy số tập lớn nhất hiện có trong series."""
    series_data = get_series(series_id)
    if not series_data:
        return 0
    episodes = series_data.get("episodes", {})
    if not episodes:
        return 0
    try:
        return max(int(k) for k in episodes.keys())
    except Exception:
        return len(episodes)


def get_series_context_for_prompt(series_id: str, target_ep: Optional[int] = None) -> str:
    """
    Sinh đoạn prompt bối cảnh để nạp vào AI Dịch Thuật.
    Bao gồm tên phim, từ điển nhân vật & xưng hô nghiêm ngặt, và tóm tắt tập liền trước.
    """
    series_data = get_series(series_id)
    if not series_data:
        return ""
    name = series_data.get("name", "Phim Ngắn")
    chars = series_data.get("characters", "")
    episodes = series_data.get("episodes", {})
    
    # Xác định tập liền trước
    prev_ep_num = (target_ep - 1) if (target_ep and target_ep > 1) else get_latest_episode_num(series_id)
    prev_summary = ""
    if prev_ep_num > 0 and str(prev_ep_num) in episodes:
        prev_data = episodes[str(prev_ep_num)]
        prev_summary = prev_data.get("summary", "")

    context_parts = [
        f"THÔNG TIN BỘ PHIM/SERIES: '{name}'"
    ]

    # 1. Nạp Bối cảnh / Tổng quan phim nếu người dùng đã nhập
    if chars and chars != "Tự động phân tích theo kịch bản" and chars != "Tự động phân tích theo kịch bản nhân vật":
        context_parts.append(f"[TỔNG QUAN & BỐI CẢNH PHIM]:\n{chars.strip()}")

    # 2. Nạp Từ điển tên riêng (Glossary) & Quy ước xưng hô nghiêm ngặt từ series_characters.json nếu có
    char_prompt = build_strict_glossary_prompt(series_id)
    if char_prompt:
        context_parts.append(char_prompt)

    if prev_summary:
        context_parts.append(f"- Tóm tắt tập trước (Tập {prev_ep_num}): {prev_summary}")
        context_parts.append("YÊU CẦU: Hãy giữ nguyên tên nhân vật và cách xưng hô của tập trước để đảm bảo tính liền mạch của bộ phim.")
    else:
        context_parts.append("- Đây là tập đầu tiên hoặc chưa có tóm tắt tập trước. Hãy tự động nhận diện tên nhân vật và văn phong phù hợp.")

    return "\n".join(context_parts)


def format_series_dashboard(series_id: Optional[str] = None) -> str:
    """Định dạng giao diện Dashboard xem danh sách Series hoặc chi tiết Ký ức trên Telegram."""
    vault = load_series_vault()
    series_dict = vault.get("series", {})
    active_id = vault.get("active_series_id", "default")

    if not series_id or series_id not in series_dict:
        # Hiển thị danh sách tổng quan tất cả các Series
        lines = [
            "🎬 **DANH SÁCH BỘ NHỚ SERIES (SERIES VAULT)**",
            "─────────────────────────────",
            f"📌 **Số lượng Series đang nuôi:** `{len(series_dict)}`\n"
        ]
        if not series_dict:
            lines.append("⚠️ _Chưa có series nào. Hãy bấm nút tạo mới phía dưới!_")
        else:
            for s_id, s in series_dict.items():
                is_active = "⭐ [ĐANG CHỌN]" if s_id == active_id else ""
                ep_count = len(s.get("episodes", {}))
                max_ep = get_latest_episode_num(s_id)
                lines.append(f"📺 **{s.get('name', s_id)}** {is_active}")
                lines.append(f"• Mã Series: `{s_id}` | Đã làm: `{ep_count}` tập (mới nhất: Tập {max_ep})")
                cdata = get_series_character_data(s_id)
                c_cnt = len(cdata.get("characters", []))
                g_cnt = len(cdata.get("glossary", {}))
                if c_cnt > 0 or g_cnt > 0:
                    lines.append(f"• Dàn nhân vật: `{c_cnt} nhân vật` | `{g_cnt} từ vựng từ điển`")
                else:
                    chars = s.get('characters', 'Chưa đặt')
                    lines.append(f"• Nhân vật: _{chars[:60]}..._" if len(chars) > 60 else f"• Nhân vật: _{chars}_")
                lines.append("─────────────────────────────")
        lines.append("💡 _Bạn có thể bấm vào từng Series để xem ký ức chi tiết hoặc chuyển đổi series._")
        return "\n".join(lines)

    # Hiển thị chi tiết 1 Series cụ thể
    s = series_dict[series_id]
    episodes = s.get("episodes", {})
    is_active = "⭐ [ĐANG KÍCH HOẠT]" if series_id == active_id else ""
    cdata = get_series_character_data(series_id)
    chars_list = cdata.get("characters", [])
    glossary = cdata.get("glossary", {})
    
    char_preview = []
    for ch in chars_list[:4]:
        cp = f"• **{ch.get('name')}**: xưng `{ch.get('self_pronoun', 'Tôi')}` / gọi `{ch.get('call_others', 'Cô/Bạn')}`"
        char_preview.append(cp)
    
    char_summary_str = "\n".join(char_preview) if char_preview else f"_{s.get('characters', 'Tự động phân tích')}_"
    if len(chars_list) > 4:
        char_summary_str += f"\n_... và {len(chars_list) - 4} nhân vật khác._"

    poster = get_series_poster(series_id)
    poster_info = f"✅ `{os.path.basename(poster)}`" if (poster and os.path.isfile(poster)) else "❌ Chưa cài đặt"

    lines = [
        f"🧠 **KÝ ỨC SERIES: {s.get('name', series_id)}** {is_active}",
        "─────────────────────────────",
        f"🏷️ **Mã Series:** `{series_id}`",
        f"🖼️ **Poster bìa riêng:** {poster_info}",
        f"👥 **Dàn Nhân Vật & Xưng Hô ({len(chars_list)} NV, {len(glossary)} từ điển):**\n{char_summary_str}\n",
        f"📚 **LỊCH SỬ CÁC TẬP ĐÃ LÀM ({len(episodes)} tập):**"
    ]
    if not episodes:
        lines.append("⚠️ _Chưa có tập nào được ghi nhớ. Khi bạn gửi video và dịch, AI sẽ tự động tóm tắt lưu vào đây!_")
    else:
        # Sắp xếp theo số tập tăng dần
        sorted_eps = sorted(episodes.items(), key=lambda x: int(x[0]) if x[0].isdigit() else 0)
        for ep_key, ep_val in sorted_eps[-8:]:  # Hiển thị tối đa 8 tập gần nhất
            ep_num = ep_val.get("episode", ep_key)
            title = ep_val.get("title", f"Tập {ep_num}")
            summary = ep_val.get("summary", "Không có tóm tắt")
            lines.append(f"▶️ **Tập {ep_num}:** {title}")
            lines.append(f"   📝 _{summary}_")
    lines.append("─────────────────────────────")
    return "\n".join(lines)

