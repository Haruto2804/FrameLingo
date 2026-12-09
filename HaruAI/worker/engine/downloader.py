"""Downloader service for fetching videos from Douyin/TikTok/YouTube or local paths."""
import os
import re
import json
import time
import shutil
import tempfile
from typing import Tuple


def clean_source_url(source: str) -> str:
    """Extracts and sanitizes clean video URL from cluttered share text (Douyin/TikTok/YouTube)."""
    if not source or not isinstance(source, str):
        return source
    match = re.search(r'https?://[^\s"\'<>]+', source)
    if not match:
        return source
    url = match.group(0)
    # Strip tracking query params
    if "?" in url and ("douyin.com" in url or "tiktok.com" in url):
        url = url.split("?")[0]
    url = url.rstrip("/")
    if "v.douyin.com" in url:
        url += "/"
    return url


def download_douyin_native(source: str, work_dir: str, cookie_candidates: list, progress_callback=None) -> str:
    """Specialized high-speed native Douyin video downloader with watermark removal and cookie support."""
    import json
    import http.cookiejar
    import requests

    headers = {
        'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Referer': 'https://www.douyin.com/',
    }

    session = requests.Session()
    for cp in cookie_candidates:
        if os.path.isfile(cp):
            try:
                cj = http.cookiejar.MozillaCookieJar(cp)
                cj.load(ignore_discard=True, ignore_expires=True)
                session.cookies = cj
                break
            except Exception:
                pass

    resp = session.get(source, headers=headers, allow_redirects=True, timeout=15)
    final_url = resp.url

    m = re.search(r'/video/(\d+)', final_url)
    if not m:
        m = re.search(r'item_ids=(\d+)', final_url)
    if not m:
        m = re.search(r'/(\d{15,25})', final_url)
    if not m:
        raise ValueError(f"Không tìm thấy video ID từ URL Douyin: {final_url}")

    video_id = m.group(1)
    share_url = f"https://www.iesdouyin.com/share/video/{video_id}/"
    page_resp = session.get(share_url, headers=headers, timeout=15)
    page_text = page_resp.text

    play_url = None
    router_match = re.search(r'window\._ROUTER_DATA\s*=\s*(.*?)</script>', page_text, re.DOTALL)
    if router_match:
        try:
            raw = router_match.group(1).strip()
            if raw.endswith(';'):
                raw = raw[:-1]
            data = json.loads(raw)
            page_data = data.get('loaderData', {}).get('video_(id)/page', {})
            item_list = page_data.get('videoInfoRes', {}).get('item_list', [])
            if item_list:
                item = item_list[0]
                video_obj = item.get('video', {})
                # Ưu tiên lấy stream bitrate cao nhất (1080p Full HD) từ danh sách bit_rate thay vì bản xem trước 540p thấp
                bit_rate_list = video_obj.get('bit_rate', [])
                if bit_rate_list:
                    sorted_rates = sorted(bit_rate_list, key=lambda x: x.get('bit_rate', 0), reverse=True)
                    for b in sorted_rates:
                        urls = b.get('play_addr', {}).get('url_list', [])
                        if urls:
                            play_url = urls[0]
                            break
                if not play_url:
                    url_list = video_obj.get('play_addr_h264', {}).get('url_list', []) or video_obj.get('play_addr', {}).get('url_list', [])
                    if url_list:
                        play_url = url_list[0]
        except Exception:
            pass

    if not play_url:
        regex_matches = re.findall(r'https?://[^\s"\'<>]+(?:playwm|video/tos)[^\s"\'<>]+', page_text)
        if regex_matches:
            play_url = regex_matches[0]

    if not play_url:
        raise RuntimeError("Không tìm thấy link video stream trong dữ liệu Douyin.")

    # Convert to watermark-free
    clean_play_url = play_url.replace('/playwm/', '/play/')
    out_file = os.path.join(work_dir, "downloaded_video.mp4")

    # Download with robust retry and generous stream timeout for international CDN routing
    last_err = None
    for attempt in range(1, 4):
        try:
            stream_resp = session.get(clean_play_url, headers=headers, stream=True, timeout=(15, 120))
            stream_resp.raise_for_status()

            total_bytes = int(stream_resp.headers.get('content-length', 0))
            downloaded = 0
            start_time = time.time()
            last_report_time = 0.0

            with open(out_file, 'wb') as f:
                for chunk in stream_resp.iter_content(chunk_size=1024 * 512):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        now = time.time()
                        if progress_callback and (now - last_report_time >= 0.8 or (total_bytes and downloaded >= total_bytes)):
                            elapsed = max(0.1, now - start_time)
                            speed_mb = (downloaded / elapsed) / (1024 * 1024)
                            pct = (downloaded / total_bytes * 100) if total_bytes > 0 else 0
                            mb_done = downloaded / (1024 * 1024)
                            mb_total = total_bytes / (1024 * 1024) if total_bytes > 0 else 0
                            eta_sec = (total_bytes - downloaded) / max(1, (downloaded / elapsed)) if total_bytes > 0 else 0
                            eta_str = f"{int(eta_sec//60)}m{int(eta_sec%60):02d}s" if eta_sec < 3600 else f"{int(eta_sec//3600)}h{int((eta_sec%3600)//60)}m"

                            if total_bytes > 0:
                                status_msg = f"Đang tải Douyin: {pct:.1f}% ({mb_done:.1f}/{mb_total:.1f} MB, {speed_mb:.1f} MB/s, ETA: {eta_str})"
                            else:
                                status_msg = f"Đang tải Douyin: {mb_done:.1f} MB ({speed_mb:.1f} MB/s)"
                            progress_callback(pct, status_msg)
                            last_report_time = now

            if os.path.exists(out_file) and os.path.getsize(out_file) > 10000:
                if progress_callback:
                    final_mb = os.path.getsize(out_file) / (1024 * 1024)
                    progress_callback(100, f"Đã tải xong video Douyin ({final_mb:.1f} MB)!")
                return out_file
        except Exception as dl_e:
            last_err = dl_e
            import time
            time.sleep(1.5)

    if os.path.exists(out_file) and os.path.getsize(out_file) > 10000:
        return out_file
    raise RuntimeError(f"Không thể tải video từ Douyin CDN sau 3 lần thử: {last_err}")


def resolve_video_input(source: str, work_dir: str, progress_callback=None) -> str:
    """
    Resolves video input. If `source` is a local path, validates and copies/links it.
    If it is a URL, downloads via yt-dlp.
    Returns the absolute path to the local video file.
    """
    if os.path.isfile(source):
        return os.path.abspath(source)

    # Sanitize and extract URL from cluttered Douyin/TikTok share text if present
    source = clean_source_url(source)

    # Auto-fallback for sample video on VPS where Windows local path doesn't exist
    if source.lower() in ("sample", "demo") or "starry" in source.lower():
        # Check if any sample exists in public/samples
        for rel in ["public/samples/sample.mp4", "backend/public/samples/sample.mp4"]:
            cand = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", rel))
            if os.path.isfile(cand):
                return cand
        # Fallback to high-speed demo link
        source = "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4"

    if not source.startswith(("http://", "https://")):
        raise FileNotFoundError(
            f"Không tìm thấy tệp video nguồn '{source}' trên máy chủ. "
            f"Vui lòng bấm 'Tải File Từ Máy' để tải video từ máy bạn lên hệ thống."
        )

    # URL download via yt-dlp
    import yt_dlp

    output_template = os.path.join(work_dir, "downloaded_video.%(ext)s")
    ydl_opts = {
        # Ưu tiên chất lượng cao nhất lên tới 1080p Full HD kèm âm thanh gốc chất lượng cao
        "format": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/bestvideo+bestaudio/best",
        "format_sort": ["res:1080", "tbr", "vcodec:h264", "acodec:m4a"],
        "merge_output_format": "mp4",
        "js_runtimes": {"deno": {}, "node": {}},
        "outtmpl": output_template,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 60,
        "retries": 10,
        "fragment_retries": 10,
        "file_access_retries": 5,
        "concurrent_fragment_downloads": 5,  # Tải song song 5 luồng tăng tốc tải 3x-5x cho video dài
        "buffersize": 1024 * 1024,
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        },
    }

    last_hook_time = [0.0]
    if progress_callback:
        def _yt_dlp_progress(d):
            status = d.get("status")
            if status == "downloading":
                now = time.time()
                # Giới hạn tần suất ghi log tối đa 1 lần / 0.8s chống nghẽn log và lag tiến trình
                if now - last_hook_time[0] < 0.8:
                    return
                last_hook_time[0] = now

                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                downloaded = d.get("downloaded_bytes") or 0
                speed = d.get("speed") or 0
                eta = d.get("eta") or 0
                pct = (downloaded / total * 100) if total > 0 else 0
                mb_done = downloaded / (1024 * 1024)
                mb_total = total / (1024 * 1024) if total > 0 else 0
                speed_mb = speed / (1024 * 1024) if speed else 0
                eta_str = f"{int(eta//60)}m{int(eta%60):02d}s" if eta else "..."

                info_dict = d.get("info_dict") or {}
                vcodec = info_dict.get("vcodec", "")
                acodec = info_dict.get("acodec", "")
                tag = "Video" if (vcodec and vcodec != "none") else ("Audio" if (acodec and acodec != "none") else "")
                tag_str = f"[{tag}] " if tag else ""

                if total > 0:
                    status_msg = f"{tag_str}Đang tải YouTube: {pct:.1f}% ({mb_done:.1f}/{mb_total:.1f} MB, {speed_mb:.1f} MB/s, ETA: {eta_str})"
                else:
                    status_msg = f"{tag_str}Đang tải YouTube: {mb_done:.1f} MB ({speed_mb:.1f} MB/s)"
                progress_callback(pct, status_msg)

            elif status == "finished":
                progress_callback(100, "Đã tải xong dữ liệu video! Đang ghép âm thanh và hình ảnh...")

        ydl_opts["progress_hooks"] = [_yt_dlp_progress]

    # Auto-detect cookies.txt if provided by user to bypass YouTube/Douyin/TikTok bot blocks
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cookie_candidates = [
        os.path.join(os.environ.get("HARU_CONFIG_DIR") or project_root, "cookies.txt"),
        os.path.join(project_root, "worker", "cookies.txt"),
        os.path.join(os.environ.get("HARU_CONFIG_DIR") or project_root, "cookies_youtube.txt"),
        os.path.join(os.getcwd(), "cookies.txt"),
        os.path.join(os.getcwd(), "cookies_youtube.txt"),
        os.path.join(os.path.dirname(project_root), "AutomationBot", "cookies.txt"),
        os.path.join(os.path.dirname(project_root), "AutomationBot", "cookies_youtube.txt"),
        "/root/AutomationBot/cookies.txt",
        "/root/AutomationBot/cookies_youtube.txt",
        "/root/cookies.txt",
        os.path.expanduser("~/AutomationBot/cookies.txt"),
        os.path.expanduser("~/cookies.txt"),
    ]

    # Specialized native downloader for Douyin (bypasses ArgusSecurityPlugin / yt-dlp 403 blocks)
    if "douyin.com" in source:
        return download_douyin_native(source, work_dir, cookie_candidates, progress_callback=progress_callback)

    def _cookie_matches_url(cookie_path: str, target_url: str) -> bool:
        try:
            from urllib.parse import urlparse
            host = urlparse(target_url).netloc.lower()
            key = "youtube" if ("youtube" in host or "youtu.be" in host) else ("douyin" if "douyin" in host else ("tiktok" if "tiktok" in host else host))
            with open(cookie_path, "r", encoding="utf-8", errors="ignore") as f:
                for _ in range(50):
                    line = f.readline()
                    if not line:
                        break
                    if key in line.lower():
                        return True
            return False
        except Exception:
            return False

    for cp in cookie_candidates:
        if os.path.isfile(cp) and _cookie_matches_url(cp, source):
            ydl_opts["cookiefile"] = cp
            break

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(source, download=True)
            downloaded_file = ydl.prepare_filename(info)
            # Ensure it exists (some formats may rename extension)
            if not os.path.exists(downloaded_file):
                base, _ = os.path.splitext(downloaded_file)
                for ext in [".mp4", ".mkv", ".webm"]:
                    if os.path.exists(base + ext):
                        return base + ext
            return downloaded_file
    except Exception as e:
        err_msg = str(e).replace("\r\n", " ").replace("\n", " ").strip()
        err_msg = re.sub(r'\s+', ' ', err_msg)
        if any(k in err_msg.lower() for k in ["cookies are needed", "sign in to confirm you", "fresh cookies", "use --cookies"]):
            raise RuntimeError(
                f"YouTube chặn tải tự động vì phát hiện dải IP Datacenter của VPS (Bot Challenge). "
                f"Giải pháp: 1) Xuất file 'cookies.txt' từ YouTube bỏ vào thư mục AutomationBot, hoặc 2) Chạy lệnh 'pip install -U yt-dlp' trên VPS."
            )
        raise RuntimeError(f"Lỗi khi tải video online từ '{source}': {err_msg}")
