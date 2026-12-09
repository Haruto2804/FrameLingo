"""HaruAI Checkpoint & Resumable Cache Manager
Persists intermediate stages (Download, Whisper STT, Gemini Translation)
so pipeline interruptions (crashes, power loss, network timeouts) resume without re-running or wasting tokens.
"""

import os
import json
import time
import hashlib
import shutil
import sqlite3
import tempfile
from typing import List, Optional, Any, Dict
from worker.models import SubtitleSegment, collapse_consecutive_repetitions

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LEGACY_CHECKPOINT_ROOT = os.path.join(PROJECT_ROOT, "cache", "checkpoints")
if os.environ.get("HARU_CACHE_DIR"):
    CHECKPOINT_ROOT = os.path.abspath(os.environ["HARU_CACHE_DIR"])
elif "onedrive" in PROJECT_ROOT.lower() and os.environ.get("LOCALAPPDATA"):
    CHECKPOINT_ROOT = os.path.join(os.environ["LOCALAPPDATA"], "HaruAI_Cache", "checkpoints")
else:
    CHECKPOINT_ROOT = LEGACY_CHECKPOINT_ROOT

_LAST_GC_TIME = 0.0
_DB_CONN: Optional[sqlite3.Connection] = None


def _get_checkpoint_db() -> Optional[sqlite3.Connection]:
    """Returns a SQLite WAL connection for fast, lock-free checkpoint metadata storage."""
    global _DB_CONN
    if _DB_CONN is not None:
        return _DB_CONN
    try:
        os.makedirs(CHECKPOINT_ROOT, exist_ok=True)
        db_path = os.path.join(CHECKPOINT_ROOT, "haru_checkpoints.db")
        conn = sqlite3.connect(db_path, timeout=10.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS checkpoint_kv (
                source_hash TEXT NOT NULL,
                stage TEXT NOT NULL,
                meta TEXT,
                payload TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (source_hash, stage)
            );
            """
        )
        conn.commit()
        _DB_CONN = conn
        return _DB_CONN
    except Exception as e:
        print(f"[Checkpoint DB] Warning: SQLite init fallback to JSON: {e}")
        return None


def _atomic_replace(temp_file: str, target_file: str) -> None:
    """Replaces target_file with temp_file with retry loop for OneDrive/Windows file locks."""
    for attempt in range(5):
        try:
            os.replace(temp_file, target_file)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.08 * (attempt + 1))


def cleanup_old_checkpoints(max_age_hours: int = 72) -> None:
    """Opportunistically cleans up expired checkpoints (>72h) and stale uploads (>6h)."""
    global _LAST_GC_TIME
    now = time.time()
    if now - _LAST_GC_TIME < 3600:
        return
    _LAST_GC_TIME = now
    cutoff_ckpt = now - (max_age_hours * 3600)
    for root_dir in {CHECKPOINT_ROOT, LEGACY_CHECKPOINT_ROOT}:
        if not os.path.isdir(root_dir):
            continue
        try:
            for entry in os.scandir(root_dir):
                if entry.is_dir() and entry.stat().st_mtime < cutoff_ckpt:
                    shutil.rmtree(entry.path, ignore_errors=True)
        except Exception:
            pass
    uploads_dir = os.path.join(PROJECT_ROOT, "backend", "public", "uploads")
    if os.path.isdir(uploads_dir):
        cutoff_up = now - (6 * 3600)
        try:
            for entry in os.scandir(uploads_dir):
                if entry.is_file() and entry.name != ".gitkeep" and entry.stat().st_mtime < cutoff_up:
                    try:
                        os.remove(entry.path)
                    except Exception:
                        pass
        except Exception:
            pass


def get_source_hash(video_source: str, whisper_model: str = "", stt_engine: str = "") -> str:
    """Computes a stable hash based on video source path/URL, whisper model, and STT engine."""
    key = f"{video_source.strip()}_{whisper_model.strip()}_{stt_engine.strip()}"
    return hashlib.md5(key.encode("utf-8")).hexdigest()


def get_checkpoint_dir(source_hash: str) -> str:
    """Returns and ensures the checkpoint directory for a given hash exists."""
    cleanup_old_checkpoints()
    legacy_path = os.path.join(LEGACY_CHECKPOINT_ROOT, source_hash)
    if legacy_path != os.path.join(CHECKPOINT_ROOT, source_hash) and os.path.isdir(legacy_path):
        try:
            if any(os.scandir(legacy_path)):
                return legacy_path
        except Exception:
            pass
    path = os.path.join(CHECKPOINT_ROOT, source_hash)
    os.makedirs(path, exist_ok=True)
    return path


def get_cached_video(source_hash: str) -> Optional[str]:
    """Returns path to cached downloaded video if valid (> 100KB)."""
    dir_path = get_checkpoint_dir(source_hash)
    cached_file = os.path.join(dir_path, "source_cached.mp4")
    if os.path.isfile(cached_file) and os.path.getsize(cached_file) > 102400:
        return cached_file
    return None


def save_cached_video(source_hash: str, file_path: str) -> str:
    """Cache a completed download, sharing its data blocks when the filesystem allows it."""
    dir_path = get_checkpoint_dir(source_hash)
    dest_file = os.path.join(dir_path, "source_cached.mp4")
    if os.path.abspath(file_path) == os.path.abspath(dest_file):
        return dest_file

    try:
        with tempfile.TemporaryDirectory(prefix=".video-", dir=dir_path) as temp_dir:
            temp_file = os.path.join(temp_dir, "source.mp4")
            try:
                os.link(file_path, temp_file)
            except OSError:
                shutil.copy2(file_path, temp_file)
            _atomic_replace(temp_file, dest_file)
    except OSError as e:
        print(f"[Checkpoint] Warning: Could not cache video: {e}")
        return file_path
    return dest_file


def get_cached_stt(source_hash: str) -> Optional[List[SubtitleSegment]]:
    """Retrieves cached Faster-Whisper / OCR segments from SQLite WAL or legacy JSON."""
    raw = None
    conn = _get_checkpoint_db()
    if conn is not None:
        try:
            row = conn.execute(
                "SELECT payload FROM checkpoint_kv WHERE source_hash = ? AND stage = 'stt'",
                (source_hash,),
            ).fetchone()
            if row and row[0]:
                raw = json.loads(row[0])
        except Exception:
            pass
    if raw is None:
        dir_path = get_checkpoint_dir(source_hash)
        stt_file = os.path.join(dir_path, "stt_segments.json")
        if os.path.isfile(stt_file):
            try:
                with open(stt_file, "r", encoding="utf-8") as f:
                    raw = json.load(f)
            except Exception as e:
                print(f"[Checkpoint] Warning: Could not load STT cache: {e}")
    if isinstance(raw, list) and len(raw) > 0:
        return [
            SubtitleSegment(
                id=s.get("id", idx + 1),
                start=float(s.get("start", 0)),
                end=float(s.get("end", 0)),
                original_text=collapse_consecutive_repetitions(s.get("original_text", s.get("originalText", ""))),
                translated_text=collapse_consecutive_repetitions(s.get("translated_text", s.get("translatedText", ""))),
                bbox=s.get("bbox"),
                orientation=s.get("orientation", "horizontal"),
                is_speech=s.get("is_speech", s.get("isSpeech", True))
            )
            for idx, s in enumerate(raw)
        ]
    return None


def save_cached_stt(source_hash: str, segments: List[SubtitleSegment]) -> None:
    """Saves raw transcribed segments to SQLite WAL checkpoint cache and JSON mirror."""
    if not segments:
        return
    data = [
        {
            "id": s.id,
            "start": round(s.start, 2),
            "end": round(s.end, 2),
            "original_text": s.original_text,
            "translated_text": s.translated_text or "",
            "bbox": s.bbox,
            "orientation": getattr(s, "orientation", "horizontal"),
            "is_speech": getattr(s, "is_speech", True)
        }
        for s in segments
    ]
    payload_str = json.dumps(data, ensure_ascii=False)
    conn = _get_checkpoint_db()
    if conn is not None:
        try:
            conn.execute(
                "INSERT OR REPLACE INTO checkpoint_kv (source_hash, stage, meta, payload, updated_at) VALUES (?, 'stt', '', ?, ?)",
                (source_hash, payload_str, time.time()),
            )
            conn.commit()
        except Exception as e:
            print(f"[Checkpoint DB] Warning: Could not save STT to SQLite: {e}")
    try:
        dir_path = get_checkpoint_dir(source_hash)
        stt_file = os.path.join(dir_path, "stt_segments.json")
        temp_file = f"{stt_file}.tmp"
        with open(temp_file, "w", encoding="utf-8") as f:
            f.write(payload_str)
        _atomic_replace(temp_file, stt_file)
    except Exception as e:
        print(f"[Checkpoint] Warning: Could not save STT cache: {e}")


def get_cached_translation(source_hash: str, series_context: str = "") -> Optional[List[SubtitleSegment]]:
    """Retrieves cached Gemini translated segments from SQLite WAL or legacy JSON."""
    raw = None
    conn = _get_checkpoint_db()
    if conn is not None:
        try:
            row = conn.execute(
                "SELECT meta, payload FROM checkpoint_kv WHERE source_hash = ? AND stage = 'translation'",
                (source_hash,),
            ).fetchone()
            if row and row[1]:
                if not series_context or (row[0] or "") == series_context:
                    raw = json.loads(row[1])
        except Exception:
            pass
    if raw is None:
        dir_path = get_checkpoint_dir(source_hash)
        trans_file = os.path.join(dir_path, "translated_segments.json")
        meta_file = os.path.join(dir_path, "translation_meta.json")
        if not os.path.isfile(trans_file):
            return None
        try:
            if series_context and os.path.isfile(meta_file):
                with open(meta_file, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                if meta.get("series_context", "") != series_context:
                    return None
            with open(trans_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception as e:
            print(f"[Checkpoint] Warning: Could not load translation cache: {e}")
            return None

    if isinstance(raw, list) and len(raw) > 0:
        segments = [
            SubtitleSegment(
                id=s.get("id", idx + 1),
                start=float(s.get("start", 0)),
                end=float(s.get("end", 0)),
                original_text=collapse_consecutive_repetitions(s.get("original_text", s.get("originalText", ""))),
                translated_text=collapse_consecutive_repetitions(s.get("translated_text", s.get("translatedText", ""))),
                bbox=s.get("bbox"),
                orientation=s.get("orientation", "horizontal"),
                is_speech=s.get("is_speech", s.get("isSpeech", True))
            )
            for idx, s in enumerate(raw)
        ]
        real_translated = sum(
            1 for s in segments
            if s.translated_text and s.translated_text.strip() and s.translated_text.strip() != s.original_text.strip()
        )
        if real_translated > 0 or all(not s.original_text.strip() for s in segments):
            return segments
        print('[Checkpoint] Phát hiện cache dịch thuật bị lỗi (văn bản dịch trùng văn bản gốc). Bỏ qua cache để dịch lại!')
    return None


def save_cached_translation(source_hash: str, segments: List[SubtitleSegment], series_context: str = "") -> None:
    """Saves Gemini translated segments to SQLite WAL checkpoint cache and JSON mirror."""
    if not segments:
        return
    real_translated = sum(
        1 for s in segments
        if s.translated_text and s.translated_text.strip() and s.translated_text.strip() != s.original_text.strip()
    )
    if real_translated == 0 and any(s.original_text.strip() for s in segments):
        print("[Checkpoint] Cảnh báo: Bản dịch rỗng hoặc trùng 100% tiếng gốc. Hủy lưu cache để không làm hỏng lần chạy sau!")
        return
    data = [
        {
            "id": s.id,
            "start": round(s.start, 2),
            "end": round(s.end, 2),
            "original_text": s.original_text,
            "translated_text": s.translated_text or s.original_text,
            "bbox": s.bbox,
            "orientation": getattr(s, "orientation", "horizontal"),
            "is_speech": getattr(s, "is_speech", True)
        }
        for s in segments
    ]
    payload_str = json.dumps(data, ensure_ascii=False)
    conn = _get_checkpoint_db()
    if conn is not None:
        try:
            conn.execute(
                "INSERT OR REPLACE INTO checkpoint_kv (source_hash, stage, meta, payload, updated_at) VALUES (?, 'translation', ?, ?, ?)",
                (source_hash, series_context or "", payload_str, time.time()),
            )
            conn.commit()
        except Exception as e:
            print(f"[Checkpoint DB] Warning: Could not save translation to SQLite: {e}")
    dir_path = get_checkpoint_dir(source_hash)
    trans_file = os.path.join(dir_path, "translated_segments.json")
    meta_file = os.path.join(dir_path, "translation_meta.json")
    try:
        temp_file = f"{trans_file}.tmp"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        _atomic_replace(temp_file, trans_file)

        temp_meta = f"{meta_file}.tmp"
        with open(temp_meta, "w", encoding="utf-8") as f:
            json.dump({"series_context": series_context or ""}, f, ensure_ascii=False)
        _atomic_replace(temp_meta, meta_file)
    except Exception as e:
        print(f"[Checkpoint] Warning: Could not save translation cache: {e}")




def get_cached_tts(source_hash: str, voice_id: str) -> Optional[str]:
    """Returns path to cached master_dubbed.wav if exists and valid (> 10KB)."""
    dir_path = get_checkpoint_dir(source_hash)
    v_clean = (voice_id or "").replace(":", "_").replace("/", "_").replace("\\", "_").strip()
    tts_file = os.path.join(dir_path, f"master_dubbed_{v_clean}.wav")
    if os.path.isfile(tts_file) and os.path.getsize(tts_file) > 10240:
        return tts_file
    return None


def save_cached_tts(source_hash: str, voice_id: str, wav_path: str) -> str:
    """Saves generated master_dubbed.wav into checkpoint cache."""
    dir_path = get_checkpoint_dir(source_hash)
    v_clean = (voice_id or "").replace(":", "_").replace("/", "_").replace("\\", "_").strip()
    dest_file = os.path.join(dir_path, f"master_dubbed_{v_clean}.wav")
    if os.path.abspath(wav_path) != os.path.abspath(dest_file):
        try:
            shutil.copy2(wav_path, dest_file)
        except Exception as e:
            print(f"[Checkpoint] Warning: Could not cache TTS wav: {e}")
            return wav_path
    return dest_file


def clear_checkpoint(source_hash: str) -> None:
    """Purges the checkpoint directory for a source."""
    dir_path = os.path.join(CHECKPOINT_ROOT, source_hash)
    if os.path.isdir(dir_path):
        try:
            shutil.rmtree(dir_path, ignore_errors=True)
        except Exception:
            pass

