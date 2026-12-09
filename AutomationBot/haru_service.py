"""
Module Cầu Nối HaruAI (Haru Service Bridge)
Tương thích Đa Nền Tảng: Hỗ trợ gọi trực tiếp qua HaruAI API Gateway (POST http://localhost:4000/api/jobs/bot)
hoặc tự động fallback sang chạy ngầm tiến trình CLI không làm nghẽn Bot Telegram, truyền tiến độ % real-time.
"""
import os
import sys
import re
import asyncio
import logging
import time
import shutil
import json
import subprocess
import uuid
import hashlib
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse
from collections import deque
from typing import Optional, Callable, Awaitable, Dict, Any, List
import aiohttp
from runtime_paths import RUNTIME_ROOT

logger = logging.getLogger(__name__)


class HaruWorkerOfflineError(Exception):
    """Ngoại lệ khi Máy trạm Render AI (Local PC / HaruAI API Gateway) đang tắt hoặc không kết nối được."""
    pass


class HaruDeliveryError(RuntimeError):
    """Rendering finished, but its output has not been safely delivered yet."""


class HaruTrackingError(RuntimeError):
    """A submission may exist or a known remote job cannot be reached safely."""


class HaruRenderError(RuntimeError):
    """The worker confirmed that rendering failed."""


HARU_JOB_DIR = RUNTIME_ROOT / ".haru_jobs"


def _timeout_seconds(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def _haru_job_file(task_id: str) -> Path:
    return HARU_JOB_DIR / (hashlib.sha256(task_id.encode("utf-8")).hexdigest() + ".json")


def _load_haru_job(task_id: str) -> Optional[Dict[str, Any]]:
    try:
        record = json.loads(_haru_job_file(task_id).read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("version") != 1:
            raise ValueError("invalid Haru job state")
        return record
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise HaruTrackingError("Không đọc được checkpoint HaruAI. Hãy kiểm tra trạng thái trước khi tạo lại job.") from exc


def _save_haru_job(task_id: str, record: Dict[str, Any]):
    path = _haru_job_file(task_id)
    temp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with temp.open("w", encoding="utf-8") as handle:
            json.dump({"version": 1, **record}, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    except OSError as exc:
        raise HaruTrackingError("Không lưu được checkpoint HaruAI.") from exc
    finally:
        temp.unlink(missing_ok=True)


def acknowledge_haru_job(task_id: str, job_id: Optional[str]) -> bool:
    """Clear recovery metadata after the matching result is durably recorded."""
    if not task_id or not job_id:
        return False
    try:
        record = _load_haru_job(task_id)
        if record and record.get("job_id") == job_id:
            _haru_job_file(task_id).unlink(missing_ok=True)
            return True
    except (HaruTrackingError, OSError):
        logger.warning("Không dọn được checkpoint HaruAI cho job %s", job_id)
    return False


async def _fetch_haru_output(session, api_url: str, remote_path: str, local_path: str):
    """Publish a complete download atomically; never leave a truncated video as output."""
    if not remote_path:
        raise HaruDeliveryError("HaruAI không trả về đường dẫn file kết quả.")
    from media_storage import download_fits
    from safe_errors import safe_error_text

    directory = os.path.dirname(os.path.abspath(local_path))
    os.makedirs(directory, exist_ok=True)
    temp_path = f"{local_path}.{uuid.uuid4().hex}.part"
    try:
        copied = False
        haru_dir = find_haruai_dir() if urlparse(api_url).hostname in {"localhost", "127.0.0.1", "::1"} else None
        if haru_dir:
            clean_rel = urlparse(remote_path).path.lstrip("/")
            for public_dir in ("backend/public", "public"):
                public_root = (Path(haru_dir) / public_dir).resolve()
                cand = (public_root / clean_rel).resolve()
                if cand.is_relative_to(public_root) and cand.is_file() and cand.stat().st_size > 0:
                    if not download_fits(directory, cand.stat().st_size):
                        raise HaruDeliveryError("Không đủ dung lượng để lưu video HaruAI.")
                    shutil.copy2(cand, temp_path)
                    copied = True
                    break
        if not copied:
            download_url = urljoin(api_url.rstrip("/") + "/", remote_path)
            timeout = aiohttp.ClientTimeout(total=_timeout_seconds("HARU_DOWNLOAD_TIMEOUT_SECONDS", 900),
                                            sock_connect=8, sock_read=30)
            async with session.get(download_url, timeout=timeout) as response:
                if response.status != 200:
                    raise HaruDeliveryError(f"Không tải được kết quả HaruAI (HTTP {response.status}).")
                if not download_fits(directory, getattr(response, "content_length", 0)):
                    raise HaruDeliveryError("Không đủ dung lượng để tải kết quả HaruAI.")
                with open(temp_path, "wb") as target:
                    while True:
                        chunk = await response.content.read(64 * 1024)
                        if not chunk:
                            break
                        target.write(chunk)
                    target.flush()
                    os.fsync(target.fileno())
        if not os.path.isfile(temp_path) or os.path.getsize(temp_path) == 0:
            raise HaruDeliveryError("HaruAI trả về file kết quả rỗng.")
        os.replace(temp_path, local_path)
    except asyncio.CancelledError:
        raise
    except HaruDeliveryError:
        raise
    except Exception as error:
        raise HaruDeliveryError(f"Chưa tải xong file kết quả HaruAI: {safe_error_text(error)}") from error
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def normalize_api_url(url: Optional[str] = None) -> str:
    """Chuẩn hóa URL kết nối tới HaruAI API Gateway (đảm bảo luôn có http:// và cổng 4000)."""
    raw = (url or os.environ.get("HARUAI_API_URL", "http://localhost:4000")).strip().rstrip("/")
    if not raw.startswith(("http://", "https://")):
        raw = f"http://{raw}"
    host_part = raw.split("://", 1)[1]
    if ":" not in host_part:
        raw = f"{raw}:4000"
    return raw


async def check_haru_worker_health(api_url: Optional[str] = None) -> Dict[str, Any]:
    """
    Kiểm tra trạng thái kết nối tới Máy trạm Render AI (Local PC).
    Trả về dict: {"online": bool, "api_url": str, "service": str, "error": Optional[str]}
    """
    target_url = normalize_api_url(api_url)
    try:
        timeout = aiohttp.ClientTimeout(total=2.5, sock_connect=2.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{target_url}/api/health") as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return {
                        "online": True,
                        "api_url": target_url,
                        "service": data.get("service", "HaruAI API Gateway"),
                        "error": None
                    }
                return {
                    "online": False,
                    "api_url": target_url,
                    "service": None,
                    "error": f"HTTP {resp.status}"
                }
    except Exception as e:
        return {
            "online": False,
            "api_url": target_url,
            "service": None,
            "error": str(e)
        }


async def check_haru_batch_ready() -> Dict[str, Any]:
    """Check render availability before consuming the user's batch confirmation."""
    health = await check_haru_worker_health()
    if health["online"]:
        return health
    local_dir = find_haruai_dir()
    remote_only = os.getenv("HARUAI_REMOTE_ONLY", "").lower() in ("true", "1", "yes")
    if not remote_only and local_dir and os.path.isfile(os.path.join(local_dir, "worker", "cli.py")):
        return {**health, "local_fallback": True}
    raise HaruWorkerOfflineError("Máy render HaruAI chưa phản hồi. Bật máy và mở HaruAI rồi chọn chạy lại batch.")


def check_haru_worker_health_sync(api_url: Optional[str] = None) -> Dict[str, Any]:
    """Phiên bản đồng bộ nhẹ dùng cho bảng điều khiển trạng thái /status."""
    target_url = normalize_api_url(api_url)
    try:
        import requests
        resp = requests.get(f"{target_url}/api/health", timeout=1.8)
        if resp.status_code == 200:
            data = resp.json()
            return {
                "online": True,
                "api_url": target_url,
                "service": data.get("service", "HaruAI API Gateway"),
                "error": None
            }
        return {
            "online": False,
            "api_url": target_url,
            "service": None,
            "error": f"HTTP {resp.status_code}"
        }
    except Exception as e:
        return {
            "online": False,
            "api_url": target_url,
            "service": None,
            "error": str(e)
        }


def find_haruai_dir() -> Optional[str]:
    """
    Tự động dò tìm thư mục HaruAI theo chuẩn Portable:
    1. Biến môi trường HARUAI_DIR hoặc HARUAI_PATH trong .env
    2. Thư mục anh em '../HaruAI' (Chuẩn VPS khi clone cùng thư mục cha)
    3. Đường dẫn Windows cục bộ
    """
    # 1. Biến môi trường
    env_dir = os.environ.get("HARUAI_DIR") or os.environ.get("HARUAI_PATH")
    if env_dir and os.path.isdir(env_dir):
        return os.path.abspath(env_dir)

    # 2. Thư mục anh em (Sibling Directory) - Khuyên dùng cho VPS
    curr_dir = os.path.dirname(os.path.abspath(__file__))
    sibling_dir = os.path.abspath(os.path.join(curr_dir, "..", "HaruAI"))
    if os.path.isdir(sibling_dir) and os.path.isfile(os.path.join(sibling_dir, "worker", "cli.py")):
        return sibling_dir

    # 3. Đường dẫn cục bộ Windows
    windows_default = r"C:\Users\ngohi\OneDrive\Documents\HaruAI"
    if os.path.isdir(windows_default) and os.path.isfile(os.path.join(windows_default, "worker", "cli.py")):
        return os.path.abspath(windows_default)

    return None


HARU_CONFIG_FILE = str(RUNTIME_ROOT / "haru_config.json")


def load_haru_config() -> Dict[str, Any]:
    """Tải cấu hình mặc định phụ đề HaruAI."""
    defaults = {
        "style": "capcut_white",
        "font_scale": 1.7,
        "voice": os.environ.get("HARUAI_DEFAULT_VOICE") or "el_manbo",
        "mode": "full",
        "bgm_mode": "ducking",
        "stt_engine": os.environ.get("STT_ENGINE") or "sensevoice",
        "gemini_model": os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite",
        "auto_queue": False,
        "auto_start_link": False,
        "batch_dest": "warehouse",
        "whisper_model": os.environ.get("WHISPER_MODEL") or "large-v3-turbo"
    }
    if not os.path.exists(HARU_CONFIG_FILE):
        return defaults
    try:
        import json
        with open(HARU_CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            defaults.update(data)
    except Exception:
        pass
    return defaults


def save_haru_config(cfg: Dict[str, Any]) -> bool:
    """Lưu cấu hình mặc định phụ đề HaruAI an toàn nguyên tử (Atomic)."""
    temp_file = f"{HARU_CONFIG_FILE}.tmp"
    try:
        import json
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        for attempt in range(5):
            try:
                os.replace(temp_file, HARU_CONFIG_FILE)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.08 * (attempt + 1))
        return True
    except Exception:
        if os.path.isfile(temp_file):
            try:
                os.remove(temp_file)
            except Exception:
                pass
        return False


ACTIVE_HARU_TASKS: Dict[str, Dict[str, Any]] = {}
_HARU_SUBMITTING_TASKS = set()


async def cancel_haru_task(task_id: str) -> bool:
    """
    Hủy một tác vụ HaruAI đang chạy trực tiếp trên backend (cả qua API Gateway lẫn tiến trình CLI).
    Trả về True nếu gửi lệnh hủy thành công, False nếu không tìm thấy task.
    """
    tid_str = str(task_id).strip()
    task_info = ACTIVE_HARU_TASKS.get(tid_str)
    if not task_info:
        logger.info(f"[HaruService] Không tìm thấy task {tid_str} trong danh sách đang chạy.")
        return False

    if task_info.get("type") == "api":
        api_url = task_info.get("api_url", "http://localhost:4000").rstrip("/")
        job_id = task_info.get("job_id")
        if job_id:
            try:
                timeout = aiohttp.ClientTimeout(total=5)
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.post(f"{api_url}/api/jobs/{quote(str(job_id), safe='')}/cancel") as response:
                        if response.status not in (200, 204):
                            return False
                    acknowledge_haru_job(tid_str, str(job_id))
                    logger.info("HaruAI đã xác nhận hủy job %s", job_id)
            except Exception as e:
                logger.warning("Chưa xác nhận hủy job HaruAI %s (%s)", job_id, type(e).__name__)
                return False

    elif task_info.get("type") == "cli":
        proc = task_info.get("process")
        if proc and proc.pid:
            try:
                if sys.platform == "win32":
                    import subprocess
                    subprocess.run(["taskkill", "/pid", str(proc.pid), "/f", "/t"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    proc.kill()
                logger.info(f"[HaruService] Đã gửi tín hiệu dừng tiến trình CLI PID {proc.pid}")
            except Exception as e:
                logger.warning(f"[HaruService] Lỗi khi kill process CLI {proc.pid}: {e}")

    cancel_evt = task_info.get("cancel_event")
    if cancel_evt:
        cancel_evt.set()
    ACTIVE_HARU_TASKS.pop(tid_str, None)
    return True


async def _run_haru_api(
    api_url: str,
    source_path_or_url: str,
    output_path: str,
    mode: str,
    style: str,
    font_scale: float,
    voice: str,
    series_context: Optional[str] = None,
    progress_callback: Optional[Callable[[int, str], Awaitable[None]]] = None,
    task_id: Optional[str] = None,
    gemini_model: Optional[str] = None,
    whisper_model: Optional[str] = None,
    stt_engine: str = 'sensevoice',
    bgm_mode: str = 'ducking',
    on_part_completed: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
) -> Dict[str, Any]:
    """
    Gọi HaruAI qua HTTP API Gateway: POST http://localhost:4000/api/jobs/bot
    """
    api_url = normalize_api_url(api_url)
    post_url = f"{api_url}/api/jobs/bot"

    task_key = str(task_id).strip() if task_id else ""
    fingerprint = hashlib.sha256(json.dumps([
        api_url, source_path_or_url, mode, style, font_scale, voice, gemini_model,
        whisper_model, stt_engine, bgm_mode,
    ], ensure_ascii=False).encode("utf-8")).hexdigest()
    record = _load_haru_job(task_key) if task_key else None
    if record and record.get("fingerprint") != fingerprint:
        raise HaruTrackingError("Job HaruAI đang lưu có nguồn hoặc cài đặt khác. Dùng lại cài đặt cũ để tiếp tục.")
    if record and not record.get("job_id"):
        raise HaruTrackingError("Chưa xác định được HaruAI đã nhận yêu cầu hay chưa. Kiểm tra danh sách job trên HaruAI trước khi gửi lại.")

    submit_timeout = aiohttp.ClientTimeout(total=_timeout_seconds("HARU_SUBMIT_TIMEOUT_SECONDS", 1800),
                                           sock_connect=8)
    poll_timeout = aiohttp.ClientTimeout(total=15, sock_connect=8)
    async with aiohttp.ClientSession(timeout=submit_timeout) as session:
        if record:
            job_id = record["job_id"]
            output_path = record["output_path"]
            if progress_callback:
                await progress_callback(5, "Đang kết nối lại job HaruAI đang lưu...")
        else:
            is_url = source_path_or_url.startswith(("http://", "https://"))
            if not is_url and not os.path.isfile(source_path_or_url):
                raise FileNotFoundError(f"Không tìm thấy file video đầu vào: {source_path_or_url}")
            if progress_callback:
                await progress_callback(5, "Đang gửi video sang HaruAI...")

            form = aiohttp.FormData()
            form.add_field("renderMode", mode)
            form.add_field("subStyle", style)
            form.add_field("fontScale", str(font_scale))
            form.add_field("voiceId", voice)
            form.add_field("source", "bot")
            form.add_field("userId", "usr_test_1")
            if mode == "sub_only":
                form.add_field("originalVolume", "1.0")
            for field, value in (("seriesContext", series_context), ("geminiModel", gemini_model),
                                 ("whisperModel", whisper_model), ("sttEngine", stt_engine),
                                 ("bgmMode", bgm_mode)):
                if value and value.strip():
                    form.add_field(field, value.strip())

            record = {"fingerprint": fingerprint, "output_path": output_path, "delivered_parts": []}
            # Reserve the task before POST. A missing ID after interruption is
            # ambiguous and must not cause another submission or a CLI render.
            if task_key:
                _save_haru_job(task_key, record)
            upload_handle = None
            try:
                if is_url:
                    form.add_field("sourceUrl", source_path_or_url.strip())
                elif urlparse(api_url).hostname in {"localhost", "127.0.0.1", "::1"} or (sys.platform == "win32" and find_haruai_dir()):
                    form.add_field("sourceUrl", os.path.abspath(source_path_or_url))
                else:
                    upload_handle = open(source_path_or_url, "rb")
                    form.add_field("video", upload_handle, filename=os.path.basename(source_path_or_url),
                                   content_type="video/mp4")
                async with session.post(post_url, data=form, allow_redirects=False) as resp:
                    if 400 <= resp.status < 500:
                        if task_key:
                            _haru_job_file(task_key).unlink(missing_ok=True)
                        raise HaruRenderError(f"HaruAI từ chối yêu cầu (HTTP {resp.status}).")
                    if resp.status not in (200, 201):
                        raise HaruTrackingError(f"Không xác định được HaruAI đã nhận job (HTTP {resp.status}).")
                    res_json = await resp.json()
                    if not isinstance(res_json, dict):
                        raise HaruTrackingError("Phản hồi tạo job HaruAI không hợp lệ.")
                    if not res_json.get("success"):
                        if task_key:
                            _haru_job_file(task_key).unlink(missing_ok=True)
                        raise HaruRenderError("HaruAI từ chối tạo tác vụ.")
                    job_info = res_json.get("data")
                    job_id = job_info.get("id") if isinstance(job_info, dict) else None
                    if not job_id:
                        raise HaruTrackingError("HaruAI chưa trả ID cho yêu cầu đã gửi.")
            except aiohttp.ClientConnectorError as conn_err:
                if task_key:
                    _haru_job_file(task_key).unlink(missing_ok=True)
                raise HaruWorkerOfflineError("Không thể mở kết nối tới HaruAI API Gateway.") from conn_err
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as conn_err:
                raise HaruTrackingError("Mất phản hồi sau khi gửi video. Kiểm tra job trên HaruAI trước khi thử lại.") from conn_err
            finally:
                if upload_handle:
                    upload_handle.close()

            record["job_id"] = str(job_id)
            if task_key:
                _save_haru_job(task_key, record)

        logger.info(f"[HaruService] Đã nhận Job ID: {job_id}. Bắt đầu theo dõi tiến độ...")
        poll_url = f"{api_url}/api/jobs/{quote(str(job_id), safe='')}"
        last_pct = -1
        last_step = ""
        last_cb_time = 0.0
        delivered_parts = set(record.get("delivered_parts", []))
        final_delivery_attempts = 0
        expected_part_count = max(0, int(record.get("expected_part_count", 0)))
        poll_failures = 0
        deadline = time.monotonic() + _timeout_seconds("HARU_RENDER_TIMEOUT_SECONDS", 14400)

        tid_key = str(task_id).strip() if task_id else str(job_id)
        cancel_evt = asyncio.Event()
        ACTIVE_HARU_TASKS[tid_key] = {
            "type": "api",
            "job_id": job_id,
            "api_url": api_url,
            "cancel_event": cancel_evt,
        }

        try:
            while True:
                if cancel_evt.is_set():
                    logger.info(f"[HaruService] Nhận tín hiệu hủy tác vụ {tid_key} (Job {job_id})")
                    raise asyncio.CancelledError(f"Tác vụ HaruAI {job_id} đã được người dùng hủy.")

                if time.monotonic() >= deadline:
                    raise HaruTrackingError(f"Hết thời gian theo dõi job {job_id}. Chạy tiếp để kết nối lại job đang lưu.")
                await asyncio.sleep(1.0 if poll_failures == 0 else min(2 ** poll_failures, 15))
                if cancel_evt.is_set():
                    raise asyncio.CancelledError(f"Tác vụ HaruAI {job_id} đã được người dùng hủy.")
                try:
                    async with session.get(poll_url, timeout=poll_timeout) as poll_resp:
                        if poll_resp.status != 200:
                            raise HaruTrackingError(f"HaruAI trả HTTP {poll_resp.status} khi đọc job {job_id}.")
                        poll_data = await poll_resp.json()
                        job_data = poll_data.get("data") if isinstance(poll_data, dict) else None
                        if not isinstance(job_data, dict) or job_data.get("status") not in (
                            "QUEUED", "PROCESSING", "COMPLETED", "FAILED",
                        ):
                            raise HaruTrackingError("Phản hồi trạng thái job HaruAI không hợp lệ.")
                except (HaruTrackingError, aiohttp.ClientError, asyncio.TimeoutError, ValueError) as poll_err:
                    poll_failures += 1
                    logger.debug("Lỗi kết nối job HaruAI %s (%s)", job_id, type(poll_err).__name__)
                    if poll_failures >= 6:
                        raise HaruTrackingError(f"Mất kết nối job {job_id}. Chạy tiếp để kết nối lại, job chưa bị gửi lại.") from poll_err
                    continue
                poll_failures = 0

                status = job_data.get("status")
                try:
                    pct = max(0, min(100, int(job_data.get("progress") or 0)))
                except (TypeError, ValueError, OverflowError):
                    pct = 0
                current_step = str(job_data.get("currentStep") or "")
                ai_mod = str(job_data.get("geminiModel") or "")
                if ai_mod and "Gemini" in current_step and ai_mod not in current_step:
                    current_step += f" ({ai_mod})"

                if (pct != last_pct or current_step != last_step) and progress_callback:
                    now_cb = time.time()
                    if (now_cb - last_cb_time >= 4.5) or pct >= 100 or "❌" in current_step:
                        last_pct = pct
                        last_step = current_step
                        last_cb_time = now_cb
                        try:
                            await progress_callback(pct, current_step)
                        except Exception:
                            pass

                parts = job_data.get("completedParts") or []
                if not isinstance(parts, list) or any(not isinstance(p, dict) for p in parts):
                    raise HaruDeliveryError(f"Danh sách phần video của job {job_id} không hợp lệ.")
                announced_counts = [job_data.get("totalParts"), *(p.get("totalParts") for p in parts)]
                new_expected_count = max(
                    [expected_part_count, len(parts)]
                    + [count for count in announced_counts if type(count) is int and count > 0]
                )
                if new_expected_count > expected_part_count:
                    expected_part_count = new_expected_count
                    record["expected_part_count"] = expected_part_count
                    if task_key:
                        _save_haru_job(task_key, record)

                for p_info in parts:
                    p_idx = p_info.get("partIndex")
                    if type(p_idx) is int and p_idx > 0 and p_idx not in delivered_parts:
                        p_vid_rel = p_info.get("outputUrl", "")
                        p_srt_rel = p_info.get("srtUrl", "")
                        dl_dir = os.path.dirname(output_path) or "downloads"
                        safe_job_id = re.sub(r"[^a-zA-Z0-9_-]", "_", str(job_id))
                        local_part_vid = os.path.join(dl_dir, f"part_{safe_job_id}_{p_idx}_{os.path.basename(urlparse(p_vid_rel).path or 'part.mp4')}")
                        local_part_srt = os.path.splitext(local_part_vid)[0] + ".srt"
                        try:
                            if not os.path.isfile(local_part_vid) or os.path.getsize(local_part_vid) == 0:
                                await _fetch_haru_output(session, api_url, p_vid_rel, local_part_vid)
                            if p_srt_rel and not os.path.isfile(local_part_srt):
                                await _fetch_haru_output(session, api_url, p_srt_rel, local_part_srt)
                            if on_part_completed:
                                await on_part_completed({
                                    "part_index": p_idx,
                                    "total_parts": p_info.get("totalParts", len(job_data.get("completedParts") or [])),
                                    "video_path": local_part_vid,
                                    "srt_path": local_part_srt if p_srt_rel else None,
                                    "duration": p_info.get("duration", 0),
                                    "summary": p_info.get("summary", ""),
                                })
                        except Exception as delivery_error:
                            logger.warning("Chưa bàn giao được job %s tập %s (%s)", job_id, p_idx, type(delivery_error).__name__)
                        else:
                            delivered_parts.add(p_idx)
                            if task_key and on_part_completed:
                                record["delivered_parts"] = sorted(delivered_parts)
                                _save_haru_job(task_key, record)

                if status == "COMPLETED":
                    reported_indices = {p.get("partIndex") for p in parts if type(p.get("partIndex")) is int}
                    all_parts_delivered = (reported_indices == delivered_parts
                                           and len(delivered_parts) == expected_part_count
                                           and all(1 <= index <= expected_part_count for index in delivered_parts))
                    if not all_parts_delivered:
                        final_delivery_attempts += 1
                        if final_delivery_attempts < 3:
                            continue
                        error = HaruDeliveryError("Video đã render xong nhưng chưa tải/lưu đủ các tập. File trên HaruAI được giữ để phục hồi.")
                        error.completed_parts = job_data.get("completedParts") or []
                        error.job_data = job_data
                        raise error
                    break
                elif status == "FAILED":
                    err_msg = job_data.get("errorMessage") or "Tiến trình xử lý HaruAI thất bại."
                    c_parts = job_data.get("completedParts") or []
                    if task_key and not (on_part_completed and delivered_parts):
                        acknowledge_haru_job(task_key, str(job_id))
                    ex = HaruRenderError(f"HaruAI xử lý thất bại: {err_msg}")
                    setattr(ex, "completed_parts", c_parts)
                    setattr(ex, "job_data", job_data)
                    raise ex
        finally:
            ACTIVE_HARU_TASKS.pop(tid_key, None)

        # Multipart jobs may intentionally have no combined output video.
        # Only acknowledge that result after every part's callback has succeeded.
        parts_delivered = bool(on_part_completed and len(delivered_parts) > 1)
        output_rel_url = job_data.get("outputUrl", "")
        if mode != "transcribe_only" and not parts_delivered:
            try:
                if len(delivered_parts) > 1 and any(
                    urlparse(str(p.get("outputUrl") or "")).path == urlparse(str(output_rel_url or "")).path
                    for p in parts
                ):
                    raise HaruDeliveryError("HaruAI trả về một phần video thay cho file đầy đủ. Các phần đã tải được giữ trên đĩa.")
                await _fetch_haru_output(session, api_url, output_rel_url, output_path)
            except HaruDeliveryError as error:
                error.completed_parts = job_data.get("completedParts") or []
                error.job_data = job_data
                raise

        # Trích xuất nội dung SRT (ưu tiên bản dịch tiếng Việt khi render video, ưu tiên bản gốc khi chỉ bóc băng)
        expected_srt = os.path.splitext(output_path)[0] + ".srt" if not output_path.endswith(".srt") else output_path
        preferred_srt = (
            (job_data.get("originalSrtContent") or job_data.get("srtContent"))
            if mode == "transcribe_only"
            else (job_data.get("srtContent") or job_data.get("originalSrtContent"))
        )
        received_srt = False
        if preferred_srt:
            os.makedirs(os.path.dirname(os.path.abspath(expected_srt)), exist_ok=True)
            with open(expected_srt, "w", encoding="utf-8") as srt_file:
                srt_file.write(preferred_srt)
            received_srt = True
        else:
            srt_url_val = (
                (job_data.get("originalSrtUrl") or job_data.get("srtUrl") or output_rel_url)
                if mode == "transcribe_only"
                else (job_data.get("srtUrl") or job_data.get("originalSrtUrl"))
            )
            if srt_url_val:
                try:
                    await _fetch_haru_output(session, api_url, srt_url_val, expected_srt)
                    received_srt = True
                except HaruDeliveryError:
                    if mode == "transcribe_only":
                        raise

        srt_path = expected_srt if received_srt and os.path.getsize(expected_srt) > 0 else None
        if mode == "transcribe_only" and not srt_path:
            raise HaruDeliveryError("HaruAI báo hoàn tất nhưng chưa nhận được file phụ đề SRT.")
        final_output = expected_srt if mode == "transcribe_only" else (None if parts_delivered else output_path)

        return {
            "success": True,
            "job_id": str(job_id),
            "task_id": task_key,
            "output_path": final_output,
            "srt_path": srt_path,
            "original_srt_path": srt_path,
            "summary": job_data.get("episodeSummary") or job_data.get("summary", ""),
            "episode_hook": job_data.get("episodeHook") or job_data.get("hook", ""),
            "glossary": job_data.get("glossary") or {},
            "mode": mode,
            "style": style,
            "font_scale": font_scale,
            "completed_parts": job_data.get("completedParts") or [],
            "total_parts": len(job_data.get("completedParts") or [])
        }


async def _run_haru_cli(
    source_path_or_url: str,
    output_path: str,
    mode: str = "sub_only",
    style: str = "tiktok_yellow",
    font_scale: float = 1.0,
    voice: str = "vi-VN-HoaiMyNeural",
    series_context: Optional[str] = None,
    progress_callback: Optional[Callable[[int, str], Awaitable[None]]] = None,
    task_id: Optional[str] = None,
    gemini_model: Optional[str] = None,
    whisper_model: Optional[str] = None,
    stt_engine: str = 'sensevoice',
    bgm_mode: str = 'ducking',
    on_part_completed: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
) -> Dict[str, Any]:
    """
    Fallback: Chạy ngầm tiến trình HaruAI qua CLI subprocess.
    """
    haru_dir = find_haruai_dir()
    if not haru_dir:
        raise FileNotFoundError(
            "Không tìm thấy thư mục HaruAI! Hãy kiểm tra biến HARUAI_DIR trong file .env "
            "hoặc đảm bảo thư mục HaruAI nằm cạnh AutomationBot trên VPS."
        )

    python_bin = sys.executable
    expected_srt = os.path.splitext(output_path)[0] + ".srt" if not output_path.endswith(".srt") else output_path

    if mode == "transcribe_only":
        cmd = [
            python_bin,
            "-m", "worker.cli",
            "--mode", "transcribe",
            "--source", source_path_or_url,
            "--out", expected_srt,
        ]
        if whisper_model and whisper_model.strip():
            cmd.extend(["--whisper-model", whisper_model.strip()])
        if stt_engine and stt_engine.strip():
            cmd.extend(["--stt-engine", stt_engine.strip()])
    else:
        cmd = [
            python_bin,
            "-m", "worker.cli",
            "--mode", "full",
            "--source", source_path_or_url,
            "--render-mode", mode,
            "--style", style,
            "--font-scale", str(font_scale),
            "--voice", voice,
            "--out", output_path,
        ]

    if mode == "sub_only":
        cmd.extend(["--original-volume", "1.0", "--bgm-mode", "ducking"])
    else:
        effective_bgm = bgm_mode or os.environ.get("BGM_MODE", "ducking").strip()
        if effective_bgm:
            cmd.extend(["--bgm-mode", effective_bgm])

    if series_context and series_context.strip():
        cmd.extend(["--series-context", series_context.strip()])
    if gemini_model and gemini_model.strip():
        cmd.extend(["--gemini-model", gemini_model.strip()])
    if whisper_model and whisper_model.strip():
        cmd.extend(["--whisper-model", whisper_model.strip()])
    if stt_engine and stt_engine.strip():
        cmd.extend(["--stt-engine", stt_engine.strip()])

    logger.info("Bắt đầu HaruAI CLI cho tác vụ %s (mode=%s)", task_id, mode)

    process = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=haru_dir,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT
    )

    tid_key = str(task_id).strip() if task_id else f"cli_{process.pid}"
    cancel_evt = asyncio.Event()
    ACTIVE_HARU_TASKS[tid_key] = {
        "type": "cli",
        "process": process,
        "cancel_event": cancel_evt,
    }

    last_progress_time = 0.0
    last_pct = 0
    detected_summary = ""
    detected_hook = ""
    detected_glossary: Dict[str, str] = {}
    last_log_line = ""
    detected_model = ""
    recent_logs = deque(maxlen=8)

    progress_pattern = re.compile(r"^\[(\d+)%\]\s*(.*)$")
    summary_pattern = re.compile(r"^\[EPISODE_SUMMARY\]\s*(.*)$")
    hook_pattern = re.compile(r"^\[EPISODE_HOOK\]\s*(.*)$")
    glossary_pattern = re.compile(r"^\[EPISODE_GLOSSARY\]\s*(\{.*\})$")
    model_pattern = re.compile(r"^\[GEMINI_MODEL\]\s*(.*)$")
    part_pattern = re.compile(r"^\[PART_OUTPUT\]\s*(\{.*\})$")
    completed_parts_cli = []
    expected_part_count = 0
    delivery_failures = set()
    deadline = time.monotonic() + _timeout_seconds("HARU_RENDER_TIMEOUT_SECONDS", 14400)

    try:
        while True:
            if cancel_evt.is_set():
                logger.info(f"[HaruService] Nhận tín hiệu hủy tiến trình CLI PID {process.pid}")
                try:
                    if sys.platform == "win32":
                        import subprocess
                        subprocess.run(["taskkill", "/pid", str(process.pid), "/f", "/t"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        process.kill()
                except Exception:
                    pass
                raise asyncio.CancelledError("Tiến trình HaruAI CLI đã được người dùng hủy.")

            line_bytes = await asyncio.wait_for(process.stdout.readline(), timeout=max(0, deadline - time.monotonic()))
            if not line_bytes:
                break
            try:
                line = line_bytes.decode("utf-8", errors="replace").strip()
            except Exception:
                line = str(line_bytes).strip()

            if not line:
                continue

            last_log_line = line
            recent_logs.append(line)
            logger.debug("HaruAI CLI %s: %s", tid_key, line)

            mm = model_pattern.match(line)
            if mm:
                detected_model = mm.group(1).strip()

            sm = summary_pattern.match(line)
            if sm:
                detected_summary = sm.group(1).strip()

            hm = hook_pattern.match(line)
            if hm:
                detected_hook = hm.group(1).strip()

            gm = glossary_pattern.match(line)
            if gm:
                try:
                    g_obj = json.loads(gm.group(1))
                    if isinstance(g_obj, dict):
                        detected_glossary.update(g_obj)
                except Exception:
                    pass

            pm_part = part_pattern.match(line)
            if pm_part:
                p_data = json.loads(pm_part.group(1))
                p_idx = p_data.get("part_index")
                if type(p_idx) is not int or p_idx <= 0:
                    raise HaruDeliveryError("HaruAI CLI trả về số thứ tự phần không hợp lệ.")
                declared_count = p_data.get("total_parts")
                if type(declared_count) is int and declared_count > 0:
                    expected_part_count = max(expected_part_count, declared_count)
                try:
                    p_video = p_data.get("video_path")
                    if not p_video or not os.path.isfile(p_video) or os.path.getsize(p_video) == 0:
                        raise HaruDeliveryError("Không tìm thấy file video đã render.")
                    if on_part_completed:
                        await on_part_completed(p_data)
                except Exception as p_err:
                    delivery_failures.add(p_idx)
                    logger.warning("Chưa bàn giao được phần %s của HaruAI CLI %s (%s)", p_idx, tid_key, type(p_err).__name__)
                else:
                    completed_parts_cli.append(p_data)
                    delivery_failures.discard(p_idx)

            status_text = None
            pm = progress_pattern.match(line)
            if pm:
                last_pct = int(pm.group(1))
                status_text = pm.group(2).strip()
                if detected_model and "Gemini" in status_text and detected_model not in status_text:
                    status_text += f" ({detected_model})"
            elif any(marker in line for marker in ("⚠️", "❌", "[Warning]", "[Error]", "[TTS Failover]", "[ElevenLabs", "[Gemini Failover]", "[TTS Warning]", "[Worker Error]")):
                # Đưa cảnh báo/lỗi tức thì lên Telegram mà không cần đợi định dạng [xx%]
                status_text = line.strip()

            if status_text and progress_callback:
                now = time.time()
                is_critical = ("❌" in status_text or last_pct == 100)
                if (now - last_progress_time >= 4.5) or is_critical:
                    last_progress_time = now
                    try:
                        await progress_callback(last_pct, status_text)
                    except Exception as cb_err:
                        logger.debug(f"[HaruService] Callback error: {cb_err}")

        return_code = await asyncio.wait_for(process.wait(), timeout=max(0, deadline - time.monotonic()))

        if return_code != 0:
            error_details = "\n".join(recent_logs) if recent_logs else last_log_line
            error = HaruRenderError(f"Tiến trình HaruAI thất bại (Exit code {return_code}):\n{error_details}")
            error.completed_parts = completed_parts_cli
            raise error

        if mode == "transcribe_only":
            if not os.path.exists(expected_srt) or os.path.getsize(expected_srt) == 0:
                raise FileNotFoundError(f"HaruAI báo hoàn tất nhưng không tìm thấy file phụ đề SRT xuất ra tại: {expected_srt}")
            return {
                "success": True,
                "output_path": expected_srt,
                "srt_path": expected_srt,
                "original_srt_path": expected_srt,
                "summary": detected_summary,
                "mode": mode,
                "style": style,
                "font_scale": font_scale
            }

        delivered_indices = {p["part_index"] for p in completed_parts_cli}
        expected_part_count = max(expected_part_count, len(delivered_indices))
        if (delivery_failures or len(delivered_indices) != expected_part_count
                or any(index > expected_part_count for index in delivered_indices)):
            error = HaruDeliveryError("Chưa tải hoặc lưu đủ các phần video của HaruAI CLI.")
            error.completed_parts = completed_parts_cli
            raise error
        parts_delivered = bool(on_part_completed and len(delivered_indices) > 1)
        if not parts_delivered and (not os.path.exists(output_path) or os.path.getsize(output_path) == 0):
            raise FileNotFoundError(f"HaruAI báo hoàn tất nhưng không tìm thấy file video xuất ra tại: {output_path}")

        srt_path = expected_srt if (os.path.exists(expected_srt) and os.path.getsize(expected_srt) > 0) else None

        return {
            "success": True,
            "output_path": None if parts_delivered else output_path,
            "srt_path": srt_path,
            "original_srt_path": srt_path,
            "summary": detected_summary,
            "episode_hook": detected_hook,
            "glossary": detected_glossary,
            "mode": mode,
            "style": style,
            "font_scale": font_scale,
            "completed_parts": completed_parts_cli,
            "total_parts": len(completed_parts_cli)
        }
    except (asyncio.TimeoutError, asyncio.CancelledError) as interrupted:
        if process.returncode is None:
            try:
                process.kill()
                await asyncio.wait_for(process.wait(), timeout=5)
            except (ProcessLookupError, asyncio.TimeoutError):
                pass
        if isinstance(interrupted, asyncio.TimeoutError):
            raise HaruRenderError("HaruAI CLI vượt thời gian render cho phép.") from interrupted
        raise
    finally:
        ACTIVE_HARU_TASKS.pop(tid_key, None)


async def run_haru_pipeline(
    source_path_or_url: str,
    output_path: Optional[str] = None,
    task_id: Optional[str] = None,
    mode: str = "sub_only",              # 'sub_only' (Hardsub giữ tiếng gốc) hoặc 'full' (Lồng tiếng + Sub)
    style: str = "tiktok_yellow",        # 'tiktok_yellow', 'capcut_white', 'hormozi_box', 'douyin_neon'
    font_scale: float = 1.0,            # 0.85 (nhỏ), 1.0 (chuẩn 96px), 1.2 (to)
    voice: str = "vi-VN-HoaiMyNeural",  # 'vi-VN-HoaiMyNeural' (Nữ) hoặc 'vi-VN-NamMinhNeural' (Nam)
    series_context: Optional[str] = None,
    progress_callback: Optional[Callable[[int, str], Awaitable[None]]] = None,
    gemini_model: Optional[str] = None,
    whisper_model: Optional[str] = None,
    stt_engine: str = 'sensevoice',
    bgm_mode: str = 'ducking',
    on_part_completed: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
    *,
    retain_job_on_success: bool = False,
) -> Dict[str, Any]:
    """
    Kích hoạt tiến trình render video HaruAI:
    1. Ưu tiên gọi qua HaruAI API Gateway (POST http://localhost:4000/api/jobs/bot)
    2. Tự động fallback sang chạy CLI ngầm nếu API server offline
    """
    if not output_path:
        os.makedirs("downloads", exist_ok=True)
        ts = f"{int(time.time())}_{uuid.uuid4().hex[:8]}"
        ext = ".srt" if mode == "transcribe_only" else ".mp4"
        prefix = "haru_stt_" if mode == "transcribe_only" else "haru_sub_"
        output_path = os.path.abspath(os.path.join("downloads", f"{prefix}{ts}{ext}"))
    else:
        output_path = os.path.abspath(output_path)
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

    if not whisper_model:
        whisper_model = load_haru_config().get("whisper_model", os.environ.get("WHISPER_MODEL", "large-v3"))

    if not stt_engine or stt_engine == 'hybrid':
        stt_engine = load_haru_config().get("stt_engine", os.environ.get("STT_ENGINE", "sensevoice"))

    api_url = normalize_api_url()

    task_key = str(task_id).strip() if task_id else ""
    if task_key in _HARU_SUBMITTING_TASKS:
        raise HaruTrackingError("Job HaruAI này đang được theo dõi.")
    if task_key:
        _HARU_SUBMITTING_TASKS.add(task_key)
    try:
        try:
            result = await _run_haru_api(
                api_url=api_url,
                source_path_or_url=source_path_or_url,
                output_path=output_path,
                mode=mode,
                style=style,
                font_scale=font_scale,
                voice=voice,
                series_context=series_context,
                progress_callback=progress_callback,
                task_id=task_id,
                gemini_model=gemini_model,
                whisper_model=whisper_model,
                stt_engine=stt_engine,
                bgm_mode=bgm_mode,
                on_part_completed=on_part_completed,
            )
        except HaruWorkerOfflineError as off_err:
            remote_only = os.getenv("HARUAI_REMOTE_ONLY", "").lower() in ("true", "1", "yes")
            if remote_only or not find_haruai_dir():
                raise HaruWorkerOfflineError(
                    "Máy trạm Render AI chưa phản hồi. Hãy bật máy tính và mở HaruAI để tiếp tục."
                ) from off_err
            logger.warning("Không kết nối được HaruAI. Dùng CLI cục bộ cho tác vụ %s", task_key)
            if progress_callback:
                try:
                    await progress_callback(5, "Chuyển sang CLI cục bộ vì chưa kết nối được HaruAI...")
                except Exception:
                    pass
        else:
            if task_key and not retain_job_on_success:
                acknowledge_haru_job(task_key, result.get("job_id"))
            return result

        # A connection that never opened is the only safe automatic fallback.
        return await _run_haru_cli(
            source_path_or_url=source_path_or_url,
            output_path=output_path,
            mode=mode,
            style=style,
            font_scale=font_scale,
            voice=voice,
            series_context=series_context,
            progress_callback=progress_callback,
            task_id=task_id,
            gemini_model=gemini_model,
            whisper_model=whisper_model,
            stt_engine=stt_engine,
            bgm_mode=bgm_mode,
            on_part_completed=on_part_completed,
        )
    finally:
        _HARU_SUBMITTING_TASKS.discard(task_key)


# ==============================================================================
# HARUAI VOICE VAULT & TTS COORDINATION API
# ==============================================================================

async def set_haru_whisper_model(model_name: str, api_url: Optional[str] = None) -> bool:
    """Đồng bộ cài đặt Whisper Model sang HaruAI API Gateway."""
    target_url = normalize_api_url(api_url)
    try:
        timeout = aiohttp.ClientTimeout(total=3.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(f"{target_url}/api/settings/whisper", json={"model": model_name}) as resp:
                return resp.status == 200
    except Exception:
        return False


async def get_haru_whisper_status(api_url: Optional[str] = None) -> Dict[str, Any]:
    """Lấy thông tin Faster-Whisper Model từ HaruAI API Gateway."""
    target_url = normalize_api_url(api_url)
    try:
        timeout = aiohttp.ClientTimeout(total=3.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{target_url}/api/settings/whisper") as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("data", {})
    except Exception:
        pass
    return {"model": os.environ.get("WHISPER_MODEL", "large-v3")}


async def get_haru_voices(api_url: Optional[str] = None) -> Dict[str, Any]:
    """Lấy danh sách toàn bộ giọng đọc từ HaruAI API Gateway hoặc fallback file voices.json cục bộ."""
    target_url = normalize_api_url(api_url)
    try:
        timeout = aiohttp.ClientTimeout(total=3.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{target_url}/api/voices") as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("data", {})
    except Exception:
        pass

    # Fallback trực tiếp đọc backend/data/voices.json nếu API Gateway chưa bật
    haru_dir = find_haruai_dir()
    if haru_dir:
        v_json = os.path.join(haru_dir, "backend", "data", "voices.json")
        if os.path.isfile(v_json):
            try:
                import json
                with open(v_json, "r", encoding="utf-8") as vf:
                    v_data = json.load(vf)
                return {
                    "activeVoiceId": v_data.get("activeVoiceId", "capcut_review_phim"),
                    "voices": v_data.get("voices", []),
                    "keyPool": {"elevenlabs": {"totalKeys": 0}}
                }
            except Exception:
                pass

    # Fallback đọc local data/voices.json của AutomationBot
    local_v_json = os.path.join(os.path.dirname(__file__), "data", "voices.json")
    if os.path.isfile(local_v_json):
        try:
            import json
            with open(local_v_json, "r", encoding="utf-8") as vf:
                v_data = json.load(vf)
            return {
                "activeVoiceId": v_data.get("activeVoiceId", "capcut_review_phim"),
                "voices": v_data.get("voices", []),
                "keyPool": {"elevenlabs": {"totalKeys": 0}}
            }
        except Exception:
            pass

    raise RuntimeError("Không thể kết nối API Gateway và không tìm thấy file voices.json cục bộ")


async def set_haru_active_voice(voice_id: str, api_url: Optional[str] = None) -> bool:
    """Đặt giọng mặc định trên HaruAI và đồng bộ file cấu hình cục bộ."""
    cfg = load_haru_config()
    cfg["voice"] = voice_id
    save_haru_config(cfg)
    
    # Đồng bộ trực tiếp activeVoiceId vào HaruAI backend/data/voices.json
    try:
        haru_dir = find_haruai_dir()
        if haru_dir:
            v_json = os.path.join(haru_dir, "backend", "data", "voices.json")
            if os.path.isfile(v_json):
                import json
                with open(v_json, "r", encoding="utf-8") as vf:
                    v_data = json.load(vf)
                v_data["activeVoiceId"] = voice_id
                with open(v_json, "w", encoding="utf-8") as vf:
                    json.dump(v_data, vf, ensure_ascii=False, indent=2)
    except Exception:
        pass

    target_url = normalize_api_url(api_url)
    try:
        timeout = aiohttp.ClientTimeout(total=4.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(f"{target_url}/api/voices/default", json={"voiceId": voice_id}) as resp:
                return resp.status == 200
    except Exception:
        return True


async def add_haru_voice(voice_data: Dict[str, Any], api_url: Optional[str] = None) -> Dict[str, Any]:
    """Thêm giọng mới vào HaruAI."""
    target_url = normalize_api_url(api_url)
    timeout = aiohttp.ClientTimeout(total=4.0)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(f"{target_url}/api/voices", json=voice_data) as resp:
            return await resp.json()


async def delete_haru_voice(voice_id: str, api_url: Optional[str] = None) -> bool:
    """Xóa giọng khỏi HaruAI."""
    target_url = normalize_api_url(api_url)
    timeout = aiohttp.ClientTimeout(total=4.0)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.delete(f"{target_url}/api/voices/{voice_id}") as resp:
            return resp.status == 200


async def request_haru_voice_preview(voice_id: str, text: Optional[str] = None, api_url: Optional[str] = None) -> Optional[str]:
    """
    Yêu cầu HaruAI tổng hợp một đoạn audio preview ngắn và tải về file tạm để Bot gửi qua Telegram.
    Tự động kiểm tra file mẫu có sẵn trong data/voice_previews/, downloads/capcut_samples/,
    chạy trực tiếp Edge-TTS trên VPS nếu là giọng Edge, hoặc gọi HaruAI API Gateway/CLI.
    """
    haru_dir = find_haruai_dir()
    clean_vid = voice_id.replace("capcut:", "").replace("vieneu:", "").strip()

    # 1. Thu thập danh sách định danh liên quan (cả id, voiceId và alias)
    cands = [clean_vid, voice_id]
    alias_map = {
        "BV074_streaming": "capcut_hoat_ngon",
        "capcut_hoat_ngon": "BV074_streaming",
        "BV075_streaming": "capcut_tu_tin",
        "capcut_tu_tin": "BV075_streaming",
        "multi_female_richgirl_uranus_bigtts": "capcut_review_phim",
        "capcut_review_phim": "multi_female_richgirl_uranus_bigtts",
        "multi_male_felipe_uranus_bigtts": "capcut_nam_tram",
        "capcut_nam_tram": "multi_male_felipe_uranus_bigtts",
        "multi_female_daqi_uranus_bigtts": "capcut_review_phim_3",
        "capcut_review_phim_3": "multi_female_daqi_uranus_bigtts",
        "BV421_vivn_streaming": "capcut_nho_ngot_ngao",
        "capcut_nho_ngot_ngao": "BV421_vivn_streaming",
        "multi_female_sisi_uranus_bigtts": "capcut_ban_tin",
        "capcut_ban_tin": "multi_female_sisi_uranus_bigtts",
        "multi_female_yangguangnv_uranus_bigtts": "capcut_ban_mai",
        "capcut_ban_mai": "multi_female_yangguangnv_uranus_bigtts",
    }
    if clean_vid in alias_map and alias_map[clean_vid] not in cands:
        cands.append(alias_map[clean_vid])

    # Tra cứu data/voices.json để map ID <-> voiceId
    v_paths = [
        os.path.join(os.path.dirname(__file__), "data", "voices.json"),
        os.path.join("data", "voices.json"),
    ]
    if haru_dir:
        v_paths.append(os.path.join(haru_dir, "backend", "data", "voices.json"))

    for vp in v_paths:
        if os.path.isfile(vp):
            try:
                with open(vp, "r", encoding="utf-8") as vf:
                    v_data = json.load(vf)
                for v in v_data.get("voices", []):
                    vid = v.get("id")
                    v_voice_id = v.get("voiceId")
                    if clean_vid in (vid, v_voice_id) or voice_id in (vid, v_voice_id):
                        if vid and vid not in cands:
                            cands.append(vid)
                        if v_voice_id and v_voice_id not in cands:
                            cands.append(v_voice_id)
                break
            except Exception:
                pass

    # 2. Kiểm tra nhanh kho sample audio có sẵn trong data/voice_previews hoặc downloads (0s độ trễ)
    search_dirs = [
        os.path.join(os.path.dirname(__file__), "data", "voice_previews"),
        os.path.join("data", "voice_previews"),
        os.path.join("downloads", "voice_previews"),
        os.path.join("downloads", "capcut_samples"),
        os.path.join("downloads", "vieneu_samples"),
    ]
    if haru_dir:
        search_dirs.extend([
            os.path.join(haru_dir, "downloads", "voice_previews"),
            os.path.join(haru_dir, "downloads", "capcut_samples"),
            os.path.join(haru_dir, "downloads", "vieneu_samples"),
            os.path.join(haru_dir, "backend", "data", "voice_previews"),
        ])

    legacy_capcut_names = {
        "BV074_streaming": "capcut_Co_Gai_Hoat_Ngon.mp3",
        "capcut_hoat_ngon": "capcut_Co_Gai_Hoat_Ngon.mp3",
        "BV075_streaming": "capcut_Thanh_Nien_Tu_Tin.mp3",
        "capcut_tu_tin": "capcut_Thanh_Nien_Tu_Tin.mp3",
        "multi_female_richgirl_uranus_bigtts": "capcut_Review_Phim_New.mp3",
        "capcut_review_phim": "capcut_Review_Phim_New.mp3",
        "multi_male_felipe_uranus_bigtts": "capcut_Giong_Nam_Tram.mp3",
        "capcut_nam_tram": "multi_male_felipe_uranus_bigtts",
        "multi_female_daqi_uranus_bigtts": "capcut_Review_Phim_3.mp3",
        "capcut_review_phim_3": "multi_female_daqi_uranus_bigtts",
        "BV421_vivn_streaming": "capcut_Nho_Ngot_Ngao.mp3",
        "capcut_nho_ngot_ngao": "BV421_vivn_streaming",
        "multi_female_sisi_uranus_bigtts": "capcut_Ban_Tin_Nu.mp3",
        "capcut_ban_tin": "multi_female_sisi_uranus_bigtts",
        "multi_female_yangguangnv_uranus_bigtts": "capcut_Ban_Mai.mp3",
        "capcut_ban_mai": "multi_female_yangguangnv_uranus_bigtts",
    }

    sample_candidates = []
    for sdir in search_dirs:
        if not os.path.isdir(sdir):
            continue
        for c in cands:
            sample_candidates.append(os.path.join(sdir, f"preview_{c}.mp3"))
            sample_candidates.append(os.path.join(sdir, f"{c}.mp3"))
            if c in legacy_capcut_names:
                sample_candidates.append(os.path.join(sdir, legacy_capcut_names[c]))

    for cand in sample_candidates:
        if os.path.isfile(cand) and os.path.getsize(cand) > 1000:
            os.makedirs("downloads", exist_ok=True)
            dst_local = os.path.abspath(os.path.join("downloads", f"preview_{clean_vid}_{int(time.time() * 1000)}.mp3"))
            shutil.copy2(cand, dst_local)
            return dst_local

    # 3. Nếu là giọng Edge-TTS -> Tự động tổng hợp trực tiếp trên VPS/máy chủ bằng thư viện edge-tts (0 phụ thuộc HaruAI)
    is_edge_tts = ("vi-VN" in voice_id) or ("Neural" in voice_id) or voice_id.startswith("edge-tts:")
    if is_edge_tts:
        try:
            import edge_tts
            sample_text = text or f"Xin chào, đây là bản nghe thử giọng đọc {clean_vid} trên hệ thống Tiệm Tạp Hóa Drama."
            edge_voice_name = clean_vid if "Neural" in clean_vid else ("vi-VN-HoaiMyNeural" if "HoaiMy" in clean_vid else "vi-VN-NamMinhNeural")
            os.makedirs("downloads", exist_ok=True)
            local_preview_path = os.path.abspath(os.path.join("downloads", f"preview_{clean_vid}_{int(time.time() * 1000)}.mp3"))
            communicate = edge_tts.Communicate(sample_text, edge_voice_name)
            await communicate.save(local_preview_path)
            if os.path.isfile(local_preview_path) and os.path.getsize(local_preview_path) > 1000:
                return local_preview_path
        except Exception as edge_err:
            logger.warning(f"Tạo preview Edge-TTS trực tiếp không thành công: {edge_err}")

    # 4. Thử gọi qua HaruAI API Gateway nếu đang online
    target_url = normalize_api_url(api_url)
    try:
        timeout = aiohttp.ClientTimeout(total=8.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(f"{target_url}/api/voices/preview", json={"voiceId": voice_id, "text": text}) as resp:
                if resp.status == 200:
                    res_json = await resp.json()
                    audio_rel_url = res_json.get("data", {}).get("audioUrl")
                    if audio_rel_url:
                        dl_url = f"{target_url}{audio_rel_url}" if audio_rel_url.startswith("/") else f"{target_url}/{audio_rel_url}"
                        os.makedirs("downloads", exist_ok=True)
                        local_preview_path = os.path.abspath(os.path.join("downloads", f"preview_{clean_vid}_{int(time.time() * 1000)}.mp3"))
                        async with session.get(dl_url) as dl_resp:
                            if dl_resp.status == 200:
                                with open(local_preview_path, "wb") as f_out:
                                    while True:
                                        chunk = await dl_resp.content.read(64 * 1024)
                                        if not chunk:
                                            break
                                        f_out.write(chunk)
                                return local_preview_path
    except Exception:
        pass

    # 5. Fallback cục bộ: Chạy worker.cli trực tiếp qua subprocess nếu có thư mục HaruAI
    if haru_dir:
        os.makedirs("downloads", exist_ok=True)
        local_preview_path = os.path.abspath(os.path.join("downloads", f"preview_{clean_vid}_{int(time.time() * 1000)}.mp3"))
        sample_text = text or f"Xin chào, đây là bản nghe thử giọng đọc {clean_vid} trên hệ thống Tiệm Tạp Hóa Drama."
        cmd = [
            sys.executable, "-m", "worker.cli",
            "--mode", "preview_tts",
            "--voice", voice_id,
            "--text", sample_text,
            "--out", local_preview_path
        ]
        try:
            res = subprocess.run(cmd, cwd=haru_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            if res.returncode == 0 and os.path.isfile(local_preview_path) and os.path.getsize(local_preview_path) > 100:
                return local_preview_path
        except Exception:
            pass

    return None


async def add_haru_voice_key(key: str, api_url: Optional[str] = None) -> Dict[str, Any]:
    """Thêm một hoặc nhiều ElevenLabs API key vào pool trên HaruAI."""
    target_url = normalize_api_url(api_url)
    timeout = aiohttp.ClientTimeout(total=4.0)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(f"{target_url}/api/voices/keys", json={"key": key}) as resp:
            if resp.status == 200:
                return await resp.json()
            return {"success": False, "error": f"HTTP {resp.status}"}


async def delete_haru_voice_key(key: str, api_url: Optional[str] = None) -> bool:
    """Xóa ElevenLabs API key khỏi pool trên HaruAI."""
    target_url = normalize_api_url(api_url)
    timeout = aiohttp.ClientTimeout(total=4.0)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.delete(f"{target_url}/api/voices/keys", json={"key": key}) as resp:
            return resp.status == 200


async def check_haru_keys_status(api_url: Optional[str] = None) -> Dict[str, Any]:
    """Lấy báo cáo kiểm tra chi tiết tình trạng toàn bộ API Key từ HaruAI."""
    target_url = normalize_api_url(api_url)
    timeout = aiohttp.ClientTimeout(total=25.0)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(f"{target_url}/api/voices/keys/status") as resp:
            if resp.status == 200:
                data = await resp.json()
                return data.get("data", {})
            raise RuntimeError(f"HaruAI trả về HTTP {resp.status}")


