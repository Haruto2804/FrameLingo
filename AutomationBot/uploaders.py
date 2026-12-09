import os
import json
import requests
import re
import time
import shutil
import tempfile
import threading
from functools import wraps
from runtime_paths import RUNTIME_ENV

_CHANNEL_LOCKS = {channel: threading.Lock() for channel in ("facebook", "youtube", "tiktok")}


class UploadError(RuntimeError):
    """Safe, user-facing upload failure without provider payloads or URLs."""

    kind = "rejected"

    def __init__(self, message, *, remote_id=None):
        super().__init__(message)
        self.remote_id = _safe_remote_id(remote_id)


class UploadAuthError(UploadError):
    kind = "auth"


class UploadNetworkError(UploadError):
    kind = "network"


class UploadQuotaError(UploadError):
    kind = "quota"


class UploadOutcomeUnknown(UploadError):
    """A publish action was attempted, but the platform did not confirm its outcome."""

    kind = "uncertain"


def _safe_remote_id(value):
    value = str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
    return value if re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value) else None


class UploadReceipt(str):
    """Confirmed result, still usable as a string by the original bot handlers."""

    def __new__(cls, text, remote_id=None):
        result = super().__new__(cls, text)
        result.remote_id = _safe_remote_id(remote_id)
        return result


def upload_error_fields(error):
    """Fields safe to store in the queue and display in Telegram."""
    if not isinstance(error, UploadError):
        if isinstance(error, requests.exceptions.RequestException):
            error = UploadNetworkError("Lỗi kết nối khi tải video. Kiểm tra mạng rồi thử lại.")
        elif isinstance(error, FileNotFoundError):
            error = UploadError("Không tìm thấy file video cần đăng.")
        else:
            error = UploadError("Không thể xử lý yêu cầu đăng video.")
    return {
        "status": "uncertain" if error.kind == "uncertain" else "failed",
        "error_type": error.kind,
        "error": str(error),
        "result": None,
        "remote_id": error.remote_id,
    }


def upload_success_fields(result):
    if not result:
        raise UploadOutcomeUnknown("Nền tảng không trả về xác nhận đăng video.")
    return {
        "status": "completed",
        "result": str(result),
        "error": None,
        "error_type": None,
        "remote_id": _safe_remote_id(getattr(result, "remote_id", None)),
    }


def _serialize_upload(channel):
    """Hold a channel lock in the upload thread until its request really ends."""
    def decorate(func):
        @wraps(func)
        def upload(*args, **kwargs):
            with _CHANNEL_LOCKS[channel]:
                return func(*args, **kwargs)
        return upload
    return decorate


def _progress(callback, message):
    if callback:
        try:
            callback(message)
        except Exception:
            # A progress UI failure cannot invalidate a confirmed upload.
            pass


def _outcome_unknown(stage, remote_id=None):
    return UploadOutcomeUnknown(
        f"{stage}: nền tảng chưa xác nhận kết quả. Kiểm tra trên kênh trước khi thử lại.",
        remote_id=remote_id,
    )


def _request(operation, url, stage, *, timeout, publishes=False, remote_id=None, **kwargs):
    try:
        response = operation(url, timeout=timeout, **kwargs)
    except requests.exceptions.RequestException:
        if publishes:
            raise _outcome_unknown(stage, remote_id) from None
        raise UploadNetworkError(f"{stage}: lỗi kết nối hoặc hết thời gian chờ.") from None
    if publishes and (response.status_code >= 500 or response.status_code == 408):
        raise _outcome_unknown(stage, remote_id)
    if response.status_code >= 500 or response.status_code == 408:
        raise UploadNetworkError(f"{stage}: nền tảng tạm thời không phản hồi.")
    return response


def _json_object(response):
    try:
        payload = response.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _error_codes(payload):
    raw = payload.get("error")
    if isinstance(raw, dict):
        errors = raw.get("errors")
        return {str(raw.get("code", "")).lower(), str(raw.get("status", "")).lower()} | {
            str(entry.get("reason", "")).lower() for entry in (errors if isinstance(errors, list) else [])
            if isinstance(entry, dict)
        }
    return {str(raw or "").lower()}


def _reject(response, payload, stage):
    codes = _error_codes(payload)
    if response.status_code in (401, 403) or codes & {
        "190", "102", "invalid_grant", "invalid_client", "access_token_invalid",
        "scope_not_authorized", "autherror", "invalidcredentials", "unauthenticated",
    }:
        if not codes & {"quotaexceeded", "dailylimitexceeded", "uploadlimitexceeded",
                        "ratelimitexceeded", "resource_exhausted"}:
            raise UploadAuthError(f"{stage}: tài khoản chưa được cấp quyền hoặc phiên đăng nhập đã hết hạn.")
    if response.status_code == 429 or codes & {
        "4", "17", "32", "613", "rate_limit_exceeded", "quotaexceeded",
        "dailylimitexceeded", "uploadlimitexceeded", "ratelimitexceeded", "resource_exhausted",
    }:
        raise UploadQuotaError(f"{stage}: nền tảng đã giới hạn lượt tải hoặc hết hạn mức.")
    raise UploadError(f"{stage}: nền tảng từ chối yêu cầu (HTTP {response.status_code}).")


def facebook_token_warning(access_token, *, now=None, warn_before=86400):
    """Return an expiry/invalid warning only when Meta provided that information."""
    if not access_token:
        return None
    response = _request(requests.get, "https://graph.facebook.com/debug_token",
                        "Kiểm tra Facebook Token", timeout=(5, 8),
                        params={"input_token": access_token, "access_token": access_token})
    payload = _json_object(response)
    data = payload.get("data")
    if not isinstance(data, dict):
        if "190" in _error_codes(payload):
            return "⚠️ Facebook Token không còn hợp lệ. Dùng /facebook để kết nối lại."
        return None
    if data.get("is_valid") is False:
        return "⚠️ Facebook Token không còn hợp lệ. Dùng /facebook để kết nối lại."
    expiries = [data.get(key) for key in ("expires_at", "data_access_expires_at")]
    expiries = [expiry for expiry in expiries if type(expiry) in (int, float) and expiry > 0]
    if not expiries:
        return None
    left = min(expiries) - (time.time() if now is None else now)
    if left <= 0:
        return "⚠️ Facebook Token đã hết hạn. Dùng /facebook để kết nối lại."
    if left < warn_before:
        return f"⚠️ Facebook Token hết hạn trong khoảng {int(left // 3600)} giờ. Dùng /facebook để cập nhật."
    return None


def _wait_for_tiktok_confirmation(page, *, is_draft=False, timeout=35):
    """Require an explicit success message; an old post/content page is not proof."""
    phrases = (
        ["saved to drafts", "saved as draft", "draft saved", "draft has been saved",
         "đã lưu bản nháp", "bản nháp đã được lưu", "lưu bản nháp thành công"]
        if is_draft else
        ["your video was uploaded", "video của bạn đã được tải lên",
         "uploaded to tiktok", "video uploaded successfully", "đăng video thành công"]
    )
    deadline = time.monotonic() + timeout
    while True:
        try:
            body = page.evaluate("() => (document.body.innerText || '').toLowerCase()")
            if any(phrase in str(body).lower() for phrase in phrases):
                return
        except Exception:
            raise UploadOutcomeUnknown(
                "Đã gửi thao tác TikTok nhưng không đọc được xác nhận. "
                "Hãy kiểm tra TikTok Studio trước khi thử lại để tránh đăng trùng."
            ) from None
        if time.monotonic() >= deadline:
            action = "lưu bản nháp" if is_draft else "đăng video"
            raise UploadOutcomeUnknown(
                f"TikTok chưa xác nhận {action}. Video vẫn được giữ; "
                "hãy kiểm tra TikTok Studio trước khi thử lại để tránh đăng trùng."
            )
        time.sleep(1)


@_serialize_upload("facebook")
def upload_fb_reels(page_id: str, access_token: str, video_path: str, caption: str, thumbnail_path: str = None, pinned_comment: str = None, scheduled_time: int = None, progress_callback: callable = None) -> str:
    """Upload video trực tiếp lên Reels của Fanpage qua Meta Graph API kèm Thumbnail & Pinned Comment (nếu có), hỗ trợ lên lịch phát hành."""
    if not page_id or not access_token:
        raise UploadAuthError("Chưa cấu hình FB_PAGE_ID hoặc FB_PAGE_ACCESS_TOKEN trong .env")

    # Tự động chuẩn hóa token nếu vô tình dính thừa ký tự (ví dụ EEAA thay vì EAA)
    access_token = access_token.strip()
    if access_token.startswith("EEAA"):
        access_token = access_token[1:]

    # Bước 1: Khởi tạo upload
    _progress(progress_callback, "⏳ [1/4] Đang khởi tạo phiên upload Meta Graph API...")
    init_url = f"https://graph.facebook.com/v21.0/{page_id}/video_reels"
    init_response = _request(requests.post, init_url, "Khởi tạo Facebook Reels", data={
            "upload_phase": "start",
            "access_token": access_token
        }, timeout=(10, 30))
    init_res = _json_object(init_response)
    video_id = _safe_remote_id(init_res.get("video_id"))
    if not video_id or init_response.status_code not in (200, 201) or init_res.get("error"):
        _reject(init_response, init_res, "Khởi tạo Facebook Reels")
    upload_url = init_res.get("upload_url")
    if not isinstance(upload_url, str) or not upload_url.startswith("https://"):
        raise UploadError("Không nhận được URL tải video hợp lệ từ Facebook.")

    # Bước 2: Tải binary video lên Facebook (Yêu cầu bắt buộc Content-Type: application/octet-stream)
    file_size = os.path.getsize(video_path)
    _progress(progress_callback, f"📤 [2/4] Đang tải video ({round(file_size/(1024*1024), 1)} MB) lên Facebook Reels...")
    with open(video_path, "rb") as f:
        headers = {
            "Authorization": f"OAuth {access_token}",
            "Content-Type": "application/octet-stream",
            "offset": "0",
            "file_size": str(file_size)
        }
        upload_req = _request(requests.post, upload_url, "Tải video lên Facebook",
                              headers=headers, data=f, timeout=(10, 180))

    upload_res = _json_object(upload_req)
    if upload_req.status_code not in (200, 201) or upload_res.get("success") is not True:
        _reject(upload_req, upload_res, "Tải video lên Facebook")

    # Bước 3: Hoàn tất xuất bản Reels (hoặc lên lịch phát hành)
    _progress(progress_callback, "🚀 [3/4] Đang hoàn tất xuất bản video lên Facebook Reels...")
    publish_url = f"https://graph.facebook.com/v21.0/{page_id}/video_reels"
    finish_data = {
        "upload_phase": "finish",
        "access_token": access_token,
        "video_id": video_id,
        "description": caption
    }
    if scheduled_time:
        finish_data["video_state"] = "SCHEDULED"
        finish_data["scheduled_publish_time"] = str(int(scheduled_time))
    else:
        finish_data["video_state"] = "PUBLISHED"

    publish_stage = "Xác nhận phát hành Facebook Reels"
    publish_response = _request(requests.post, publish_url, publish_stage,
                                data=finish_data, timeout=(10, 30), publishes=True,
                                remote_id=video_id)
    publish_res = _json_object(publish_response)
    if publish_res.get("error") or publish_res.get("success") is False or publish_response.status_code >= 400:
        _reject(publish_response, publish_res, publish_stage)
    if publish_response.status_code not in (200, 201) or publish_res.get("success") is not True:
        raise _outcome_unknown(publish_stage, video_id)

    # Bước 4: Đính kèm ảnh Poster làm Thumbnail nếu có
    if video_id and thumbnail_path and os.path.exists(thumbnail_path):
        _progress(progress_callback, "🖼️ [4/4] Đang gắn poster bìa & ghim bình luận...")
        try:
            mime = "image/png" if thumbnail_path.lower().endswith(".png") else "image/jpeg"
            with open(thumbnail_path, "rb") as tf:
                requests.post(
                    f"https://graph.facebook.com/v21.0/{video_id}/thumbnails",
                    data={"access_token": access_token, "is_preferred": "true"},
                    files={"source": (os.path.basename(thumbnail_path), tf, mime)},
                    timeout=25
                )
        except Exception:
            print("Không thể đặt ảnh bìa Facebook Reels.")

    # Bước 5: Tự động ghim bình luận (pinned comment) nếu có
    if video_id and pinned_comment:
        try:
            requests.post(
                f"https://graph.facebook.com/v21.0/{video_id}/comments",
                data={"access_token": access_token, "message": pinned_comment},
                timeout=15
            )
        except Exception:
            print("Không thể gửi bình luận Facebook Reels.")

    return UploadReceipt(f"https://facebook.com/reel/{video_id}", video_id)


@_serialize_upload("facebook")
def post_fb_feed(page_id: str, access_token: str, message: str, scheduled_time: int = None, image_path: str = None) -> str:
    """Đăng bài viết (text status hoặc kèm ảnh) lên Fanpage Facebook ngay lập tức hoặc lên lịch phát hành."""
    if not page_id or not access_token:
        raise UploadAuthError("Chưa cấu hình FB_PAGE_ID hoặc FB_PAGE_ACCESS_TOKEN trong .env")

    access_token = access_token.strip()
    if access_token.startswith("EEAA"):
        access_token = access_token[1:]

    payload = {
        "access_token": access_token
    }

    if scheduled_time:
        payload["published"] = "false"
        payload["scheduled_publish_time"] = str(int(scheduled_time))
    else:
        payload["published"] = "true"

    stage = "Đăng bài Facebook"
    if image_path and os.path.exists(image_path):
        payload["caption"] = message
        url = f"https://graph.facebook.com/v21.0/{page_id}/photos"
        with open(image_path, "rb") as f:
            response = _request(requests.post, url, stage, data=payload,
                                files={"source": f}, timeout=(10, 30), publishes=True)
    else:
        payload["message"] = message
        url = f"https://graph.facebook.com/v21.0/{page_id}/feed"
        response = _request(requests.post, url, stage, data=payload, timeout=(10, 30), publishes=True)

    res = _json_object(response)
    if res.get("error") or response.status_code >= 400:
        _reject(response, res, stage)
    post_id = _safe_remote_id(res.get("post_id") or res.get("id"))
    if response.status_code not in (200, 201) or not post_id:
        raise _outcome_unknown(stage)

    return UploadReceipt(f"https://facebook.com/{post_id}", post_id)


def list_fb_scheduled_posts(page_id: str, access_token: str) -> list[dict]:
    """Lấy danh sách các bài viết đang được lên lịch hẹn trên Fanpage"""
    if not page_id or not access_token:
        return []
    access_token = access_token.strip()
    if access_token.startswith("EEAA"):
        access_token = access_token[1:]
    url = f"https://graph.facebook.com/v21.0/{page_id}/scheduled_posts"
    params = {
        "fields": "id,message,scheduled_publish_time,created_time,is_published",
        "access_token": access_token,
        "limit": 25
    }
    try:
        res = requests.get(url, params=params, timeout=12).json()
        if "error" in res:
            return []
        return res.get("data", [])
    except Exception:
        return []


def get_fb_scheduled_post(post_id: str, access_token: str) -> dict:
    """Lấy chi tiết một bài viết đang lên lịch trên Fanpage"""
    access_token = access_token.strip()
    if access_token.startswith("EEAA"):
        access_token = access_token[1:]
    url = f"https://graph.facebook.com/v21.0/{post_id}"
    params = {
        "fields": "id,message,scheduled_publish_time,created_time,is_published",
        "access_token": access_token
    }
    res = requests.get(url, params=params, timeout=10).json()
    if "error" in res:
        raise Exception(res["error"].get("message", "Lỗi lấy chi tiết bài viết"))
    return res


def delete_fb_scheduled_post(post_id: str, access_token: str) -> bool:
    """Xóa / Hủy lịch hẹn của một bài viết trên Fanpage"""
    access_token = access_token.strip()
    if access_token.startswith("EEAA"):
        access_token = access_token[1:]
    url = f"https://graph.facebook.com/v21.0/{post_id}"
    res = requests.delete(url, params={"access_token": access_token}, timeout=12).json()
    if "error" in res:
        raise Exception(res["error"].get("message", "Lỗi xóa lịch hẹn"))
    return res.get("success", False)


def publish_fb_scheduled_post(post_id: str, access_token: str) -> bool:
    """Đăng ngay lập tức một bài viết đang trong danh sách lên lịch"""
    access_token = access_token.strip()
    if access_token.startswith("EEAA"):
        access_token = access_token[1:]
    url = f"https://graph.facebook.com/v21.0/{post_id}"
    res = requests.post(url, data={"is_published": "true", "access_token": access_token}, timeout=12).json()
    if "error" in res:
        raise Exception(res["error"].get("message", "Lỗi xuất bản bài viết ngay"))
    return res.get("success", False)


def reschedule_fb_post(post_id: str, new_ts: int, access_token: str) -> bool:
    """Thay đổi thời gian hẹn giờ phát sóng bài viết trên Fanpage"""
    access_token = access_token.strip()
    if access_token.startswith("EEAA"):
        access_token = access_token[1:]
    url = f"https://graph.facebook.com/v21.0/{post_id}"
    res = requests.post(url, data={"scheduled_publish_time": str(int(new_ts)), "access_token": access_token}, timeout=12).json()
    if "error" in res:
        raise Exception(res["error"].get("message", "Lỗi cập nhật thời gian hẹn"))
    return res.get("success", False)


def update_fb_post_message(post_id: str, new_message: str, access_token: str) -> bool:
    """Cập nhật nội dung văn bản (caption/message) của một bài viết đang lên lịch"""
    access_token = access_token.strip()
    if access_token.startswith("EEAA"):
        access_token = access_token[1:]
    url = f"https://graph.facebook.com/v21.0/{post_id}"
    res = requests.post(url, data={"message": new_message, "access_token": access_token}, timeout=12).json()
    if "error" in res:
        raise Exception(res["error"].get("message", "Lỗi cập nhật nội dung bài viết"))
    return res.get("success", False)


def refresh_youtube_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    """Lấy Access Token mới từ Google OAuth 2.0 bằng Refresh Token"""
    # Nạp token mới nhất từ .env phòng trường hợp vừa được cập nhật
    try:
        from dotenv import load_dotenv
        load_dotenv(RUNTIME_ENV, override=True)
        env_token = os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip()
        if env_token:
            refresh_token = env_token
    except Exception:
        pass

    stage = "Làm mới YouTube Token"
    response = _request(requests.post, "https://oauth2.googleapis.com/token", stage, timeout=(10, 30), data={
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token"
    })

    res = _json_object(response)
    if res.get("error") == "invalid_grant":
        raise UploadAuthError("YouTube Refresh Token đã hết hạn hoặc bị thu hồi. Dùng /auth_youtube để kết nối lại.")
    if response.status_code != 200 or not res.get("access_token"):
        _reject(response, res, stage)
    return res["access_token"]


def bind_video_to_youtube_playlist(access_token: str, video_id: str, playlist_title: str):
    """Tự động tìm hoặc tạo Playlist theo tên Series và nhét video vào Playlist đó."""
    if not playlist_title or not video_id:
        return None
    try:
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }
        # 1. Tìm Playlist đã tồn tại có tên trùng playlist_title
        list_url = "https://www.googleapis.com/youtube/v3/playlists?part=snippet&mine=true&maxResults=50"
        res = requests.get(list_url, headers=headers, timeout=15).json()
        target_playlist_id = None
        for item in res.get("items", []):
            if item.get("snippet", {}).get("title", "").strip().lower() == playlist_title.strip().lower():
                target_playlist_id = item["id"]
                break

        # 2. Nếu chưa có -> Tự động tạo Playlist mới
        if not target_playlist_id:
            create_url = "https://www.googleapis.com/youtube/v3/playlists?part=snippet,status"
            create_body = {
                "snippet": {
                    "title": playlist_title,
                    "description": f"Trọn bộ series {playlist_title} - Được tự động cập nhật liên tục."
                },
                "status": {
                    "privacyStatus": "public"
                }
            }
            create_res = requests.post(create_url, headers=headers, json=create_body, timeout=15).json()
            target_playlist_id = create_res.get("id")

        # 3. Thêm video vào Playlist
        if target_playlist_id:
            item_url = "https://www.googleapis.com/youtube/v3/playlistItems?part=snippet"
            item_body = {
                "snippet": {
                    "playlistId": target_playlist_id,
                    "resourceId": {
                        "kind": "youtube#video",
                        "videoId": video_id
                    }
                }
            }
            add_res = requests.post(item_url, headers=headers, json=item_body, timeout=15).json()
            print(f"[YouTube Playlist] Đã gom video {video_id} vào Playlist '{playlist_title}' (ID: {target_playlist_id})")
            return target_playlist_id
    except Exception:
        print(f"[YouTube Playlist] Không thể thêm video {video_id} vào playlist.")
    return None


def get_youtube_video_metrics(client_id: str, client_secret: str, refresh_token: str, video_id: str) -> dict:
    """Lấy số liệu view, like, comment của video YouTube Shorts theo thời gian thực."""
    try:
        access_token = refresh_youtube_token(client_id, client_secret, refresh_token)
        url = f"https://www.googleapis.com/youtube/v3/videos?part=statistics,snippet&id={video_id}"
        headers = {"Authorization": f"Bearer {access_token}"}
        res = requests.get(url, headers=headers, timeout=15).json()
        items = res.get("items", [])
        if items:
            stats = items[0].get("statistics", {})
            return {
                "views": int(stats.get("viewCount", 0)),
                "likes": int(stats.get("likeCount", 0)),
                "comments": int(stats.get("commentCount", 0)),
                "title": items[0].get("snippet", {}).get("title", "")
            }
    except Exception as e:
        print(f"[YouTube Metrics] Không thể đọc thống kê ({type(e).__name__}).")
    return {"views": 0, "likes": 0, "comments": 0, "title": ""}

@_serialize_upload("youtube")
def upload_youtube_short(client_id: str, client_secret: str, refresh_token: str, video_path: str, title: str, description: str, thumbnail_path: str = None, pinned_comment: str = None, progress_callback: callable = None, series_name: str = None) -> str:
    """Upload video Shorts lên YouTube qua YouTube Data API v3 (Resumable Upload) kèm Thumbnail & Pinned Comment (nếu có)"""
    if not client_id or not client_secret or not refresh_token:
        raise UploadAuthError("Chưa cấu hình đầy đủ thông tin OAuth của YouTube. Dùng /auth_youtube để kết nối.")

    _progress(progress_callback, "⏳ [1/4] Đang làm mới Google OAuth Token & tạo phiên Resumable...")
    access_token = refresh_youtube_token(client_id, client_secret, refresh_token)
    file_size = os.path.getsize(video_path)

    short_title = (title or "")[:90]
    if "#Shorts" not in short_title and "#shorts" not in short_title:
        short_title = f"{short_title} #Shorts"

    metadata = {
        "snippet": {
            "title": short_title,
            "description": f"{description}\n\n#Shorts",
            "tags": ["Shorts", "drama", "viral"],
            "categoryId": "24"
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }

    # Bước 1: Khởi tạo Resumable Upload
    init_headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Length": str(file_size),
        "X-Upload-Content-Type": "video/mp4"
    }

    init_url = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
    init_res = _request(requests.post, init_url, "Khởi tạo YouTube Shorts",
                        headers=init_headers, json=metadata, timeout=(10, 30))

    if init_res.status_code != 200:
        _reject(init_res, _json_object(init_res), "Khởi tạo YouTube Shorts")

    upload_url = init_res.headers.get("Location")
    if not isinstance(upload_url, str) or not upload_url.startswith("https://"):
        raise UploadError("Không nhận được URL tải video hợp lệ từ YouTube.")

    # Bước 2: Tải binary video lên
    _progress(progress_callback, f"📤 [2/4] Đang truyền video ({round(file_size/(1024*1024), 1)} MB) lên YouTube Shorts...")
    with open(video_path, "rb") as f:
        upload_headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Length": str(file_size),
            "Content-Type": "video/mp4"
        }
        upload_res = _request(requests.put, upload_url, "Tải video lên YouTube",
                              headers=upload_headers, data=f, timeout=(10, 180), publishes=True)

    res_data = _json_object(upload_res)
    if res_data.get("error") or upload_res.status_code >= 400:
        _reject(upload_res, res_data, "Tải video lên YouTube")
    video_id = _safe_remote_id(res_data.get("id"))
    if upload_res.status_code not in (200, 201) or not video_id:
        raise _outcome_unknown("Xác nhận phát hành YouTube Shorts")

    if video_id and thumbnail_path and os.path.exists(thumbnail_path):
        _progress(progress_callback, "🖼️ [3/4] Đang gắn ảnh bìa Poster lên YouTube Shorts...")
        try:
            mime = "image/png" if thumbnail_path.lower().endswith(".png") else "image/jpeg"
            thumb_url = f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}"
            with open(thumbnail_path, "rb") as tf:
                res_thumb = requests.post(
                    thumb_url,
                    headers={"Authorization": f"Bearer {access_token}", "Content-Type": mime},
                    data=tf,
                    timeout=25
                )
                print(f"YouTube thumbnail result: {res_thumb.status_code}")
        except Exception:
            print("Không thể đặt ảnh bìa YouTube Shorts.")

    # Bước 3: Tự động ghim bình luận (pinned top-level comment) nếu có
    if video_id and pinned_comment:
        _progress(progress_callback, "💬 [4/4] Đang ghim bình luận video YouTube...")
        try:
            comment_url = "https://www.googleapis.com/youtube/v3/commentThreads?part=snippet"
            comment_body = {
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {
                        "snippet": {
                            "textOriginal": pinned_comment
                        }
                    }
                }
            }
            res_comm = requests.post(
                comment_url,
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                json=comment_body,
                timeout=15
            )
            print(f"YouTube Shorts comment result: {res_comm.status_code}")
        except Exception:
            print("Không thể gửi bình luận YouTube Shorts.")

    # Bước 4: Tự động gom video vào Playlist theo tên Series nếu có
    if video_id and series_name:
        _progress(progress_callback, f"📁 [4/4] Đang gom video vào Playlist '{series_name}'...")
        bind_video_to_youtube_playlist(access_token, video_id, series_name)

    return UploadReceipt(f"https://youtube.com/shorts/{video_id}", video_id)


@_serialize_upload("tiktok")
def upload_tiktok_playwright(session_id: str, video_path: str, caption: str, thumbnail_path: str = None, is_draft: bool = False, progress_callback: callable = None) -> str:
    """Upload video tự động lên TikTok Studio bằng Playwright kèm Poster ảnh bìa (nếu có) và tùy chọn Lưu Nháp (Draft)"""
    return _upload_tiktok_playwright_locked(session_id, video_path, caption, thumbnail_path, is_draft, progress_callback)


def _upload_tiktok_playwright_locked(session_id: str, video_path: str, caption: str, thumbnail_path: str = None, is_draft: bool = False, progress_callback: callable = None) -> str:
    if not os.path.exists(video_path):
        raise Exception(f"Không tìm thấy file video: {video_path}")
    import time
    import shutil
    import re
    import unicodedata
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright
    abs_video_path = os.path.abspath(video_path)
    if progress_callback:
        original_callback = progress_callback
        progress_callback = lambda message: _progress(original_callback, message)

    # Chuẩn hóa caption sang Unicode chuẩn NFC (tránh lỗi tách dấu NFD làm vỡ font chữ)
    caption = unicodedata.normalize('NFC', str(caption or "")).strip()

    # 0. Chuẩn bị file: Đổi tên video theo tiêu đề bài đăng
    # Vì TikTok Studio tự động lấy tên file làm Title mặc định khi upload!
    try:
        from series_manager import remove_vietnamese_accents
    except Exception:
        def remove_vietnamese_accents(s):
            import unicodedata
            s = re.sub(r'[đĐ]', lambda m: 'd' if m.group(0) == 'đ' else 'D', str(s))
            s = unicodedata.normalize('NFD', s)
            return ''.join(c for c in s if unicodedata.category(c) != 'Mn')

    first_line = caption.strip().split("\n")[0]
    # Chuyển đổi tên file sang tiếng Việt không dấu (ASCII) để tránh lỗi filesystem trên Linux VPS và Playwright
    clean_line = remove_vietnamese_accents(first_line)
    safe_title = re.sub(r'[^a-zA-Z0-9_\-\s]', '', clean_line).strip()
    safe_title = re.sub(r'\s+', ' ', safe_title)[:60].strip()
    if not safe_title:
        safe_title = "Video_Drama"

    target_video_path = abs_video_path
    temp_dir = None
    if os.path.basename(abs_video_path) != f"{safe_title}.mp4":
        try:
            # The caption-derived filename may already be a different episode.
            # Create a unique directory so we cannot overwrite the original.
            temp_dir = tempfile.TemporaryDirectory(prefix=".tiktok-", dir=os.path.dirname(abs_video_path))
            target_video_path = os.path.join(temp_dir.name, f"{safe_title}.mp4")
            try:
                os.link(abs_video_path, target_video_path)
            except OSError:
                shutil.copy2(abs_video_path, target_video_path)
        except OSError:
            target_video_path = abs_video_path

    if progress_callback:
        progress_callback("🌐 [1/5] Đang khởi động trình duyệt và nạp Cookie TikTok...")

    publication_attempted = False
    confirmed_receipt = None
    try:
        with sync_playwright() as p:
            launch_args = [
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-software-rasterizer",
                "--disable-blink-features=AutomationControlled",
                "--renderer-process-limit=1",
                "--js-flags=--max-old-space-size=256",
                "--disable-background-networking",
                "--disable-default-apps",
                "--disable-extensions",
                "--disable-sync",
                "--mute-audio",
                "--no-first-run",
                "--disk-cache-size=10485760"
            ]
            try:
                browser = p.chromium.launch(headless=True, args=launch_args, timeout=30000)
            except Exception as launch_err:
                err_str = str(launch_err)
                if "Executable doesn't exist" in err_str or "playwright install" in err_str:
                    raise UploadError(
                        "Chromium chưa được cài đặt. Chạy playwright install chromium trên máy chạy bot."
                    ) from None
                else:
                    raise launch_err

            context_opts = {
                "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
                "viewport": {"width": 1440, "height": 900},
                "locale": "vi-VN",
                "timezone_id": "Asia/Ho_Chi_Minh"
            }
            if os.path.exists("tiktok_cookies.json"):
                try:
                    with open("tiktok_cookies.json", "r", encoding="utf-8") as f:
                        c_dict = json.load(f)
                    if session_id:
                        clean_sid = session_id.strip()
                        c_dict["cookies"] = [
                            c for c in c_dict.get("cookies", [])
                            if not (c.get("name") in ("sid_guard", "multi_sids") and clean_sid not in str(c.get("value", "")))
                        ]
                    context_opts["storage_state"] = c_dict
                except Exception:
                    context_opts["storage_state"] = "tiktok_cookies.json"

            context = browser.new_context(**context_opts)

            # Bật cờ ẩn navigator.webdriver & giả lập môi trường Chrome thật chống TikTok nhận diện bot
            page = context.new_page()
            page.set_default_timeout(10000)
            page.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', { get: () => false });
                if (!window.chrome) { window.chrome = {}; }
                if (!window.chrome.runtime) { window.chrome.runtime = {}; }
                Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
                Object.defineProperty(navigator, 'languages', { get: () => ['vi-VN', 'vi', 'en-US', 'en'] });
            """)

            # Đảm bảo session_id mới nhất luôn được nạp đè vào context dù đã có tiktok_cookies.json
            if session_id:
                clean_sid = session_id.strip()
                for d in [".tiktok.com", "www.tiktok.com", ".www.tiktok.com"]:
                    try:
                        context.add_cookies([
                            {"name": "sessionid", "value": clean_sid, "domain": d, "path": "/"},
                            {"name": "sessionid_ss", "value": clean_sid, "domain": d, "path": "/"},
                            {"name": "sid_tt", "value": clean_sid, "domain": d, "path": "/"},
                        ])
                    except Exception:
                        pass

            upload_urls = [
                "https://www.tiktok.com/tiktokstudio/upload",
                "https://www.tiktok.com/creator-center/upload?from=upload",
                "https://www.tiktok.com/upload?lang=en"
            ]

            file_input = None
            uploaded_via_chooser = False
            last_checked_url = ""
            last_page_title = ""

            for u_idx, u_url in enumerate(upload_urls):
                try:
                    print(f"[TikTok Upload] Đang mở trang: {u_url}...")
                    if progress_callback:
                        progress_callback(f"🔗 [2/5] Đang mở giao diện TikTok Studio ({u_idx+1}/3)...")
                    try:
                        page.goto(u_url, wait_until="domcontentloaded", timeout=30000)
                    except Exception as goto_err:
                        print(f"[TikTok Upload] Không tải được trang ({type(goto_err).__name__}). Tiếp tục kiểm tra giao diện.")

                    time.sleep(2)
                    last_checked_url = page.url
                    last_page_title = page.title()

                    # Kiểm tra nếu bị chuyển hướng sang trang đăng nhập (Session ID hết hạn)
                    if "login" in page.url.lower() or "passport" in page.url.lower():
                        print("[TikTok Upload] Trang chuyển hướng đến đăng nhập. Thử trang tải video tiếp theo.")
                        continue

                    # Chờ linh hoạt tối đa 30 giây tìm input upload (quét Shadow DOM, main frame, iframes)
                    start_look = time.time()
                    while time.time() - start_look < 30:
                        # Tự động đóng banner Cookie Consent hoặc Modal chào mừng nếu xuất hiện
                        try:
                            page.evaluate("""
                                () => {
                                    const btns = Array.from(document.querySelectorAll('button, div[role="button"], a[role="button"]'));
                                    for (const b of btns) {
                                        const txt = (b.innerText || '').trim().toLowerCase();
                                        if (["accept all", "accept all cookies", "allow all", "agree", "got it", "i understand", "đã hiểu", "chấp nhận", "bỏ qua", "close", "đóng"].includes(txt)) {
                                            try { b.click(); } catch(e) {}
                                        }
                                    }
                                }
                            """)
                        except Exception:
                            pass

                        # 1. Tìm bằng Locator ở main frame
                        try:
                            main_loc = page.locator('input[type="file"]').first
                            if main_loc.count() > 0:
                                file_input = main_loc
                                print(f"[TikTok Upload] Tìm thấy input file trong main page!")
                                break
                        except Exception:
                            pass

                        # 2. Tìm ở các IFRAME con (TikTok Studio uploader thường nằm trong iframe)
                        for fr in page.frames:
                            try:
                                fr_loc = fr.locator('input[type="file"]').first
                                if fr_loc.count() > 0:
                                    file_input = fr_loc
                                    print("[TikTok Upload] Tìm thấy ô tải file trong iframe.")
                                    break
                            except Exception:
                                pass

                        if file_input:
                            break

                        time.sleep(1)

                    # 3. Nếu chưa tìm thấy input[type=file] qua selector thông thường, thử 1 lần kích hoạt file chooser
                    if not file_input and not uploaded_via_chooser:
                        for sel in ['button:has-text("Select video")', 'button:has-text("Select file")', 'button:has-text("Chọn video")', 'button:has-text("Chọn tệp")']:
                            try:
                                btn = page.locator(sel).first
                                if btn.count() > 0 and btn.is_visible():
                                    with page.expect_file_chooser(timeout=2500) as fc_info:
                                        btn.click(timeout=1500)
                                    file_chooser = fc_info.value
                                    file_chooser.set_files(target_video_path)
                                    uploaded_via_chooser = True
                                    print(f"[TikTok Upload] Đã nạp video qua File Chooser dialog thành công!")
                                    break
                            except Exception:
                                pass

                    if file_input or uploaded_via_chooser:
                        print(f"[TikTok Upload] Đã kết nối với bộ tải lên video tại {u_url}!")
                        break
                except Exception as nav_err:
                    print(f"[TikTok Upload] Không mở được trang tải video ({type(nav_err).__name__}).")

            if not file_input and not uploaded_via_chooser:
                os.makedirs("downloads", exist_ok=True)
                for p_path in ("downloads/tiktok_post_error.png", "tiktok_error.png"):
                    try:
                        page.screenshot(path=p_path)
                    except Exception:
                        pass

                # Chuẩn đoán nguyên nhân chi tiết
                cur_url = page.url or last_checked_url
                cur_title = page.title() or last_page_title
                is_login = "login" in cur_url.lower() or "passport" in cur_url.lower()
                is_stuck_loading = "loading" in cur_title.lower() or cur_title == cur_url
                has_cookie_file = os.path.exists("tiktok_cookies.json")
                has_captcha = False
                try:
                    has_captcha = page.locator('div[class*="captcha"], div[id*="captcha"], [class*="verify-bar"], iframe[src*="captcha"]').count() > 0
                except Exception:
                    pass

                browser.close()

                if is_login:
                    raise UploadAuthError("Phiên đăng nhập TikTok đã hết hạn. Dùng /tiktok để cập nhật.")
                elif is_stuck_loading or not has_cookie_file:
                    diag = (
                        "TikTok bị kẹt ở màn hình chờ. "
                        f"Nguyên nhân: Thiếu hoặc chưa có đầy đủ bộ Cookie Netscape (ttwid, msToken, odin_tt) trên VPS.\n"
                        f"👉 Cách khắc phục: Hãy gửi file 'www.tiktok.com_cookies.txt' trực tiếp vào khung chat Telegram này để bot tự nạp vào VPS!"
                    )
                elif has_captcha:
                    diag = f"TikTok yêu cầu giải Captcha xác minh (kéo mảnh ghép/chọn hình). 👉 Hãy mở trình duyệt đăng nhập TikTok trên máy tính/VPS để vượt Captcha rồi lấy lại sessionid."
                else:
                    diag = "Không tìm thấy nút tải video trong TikTok Studio. Kiểm tra tài khoản trong Studio."

                raise UploadError(diag)

            if file_input and not uploaded_via_chooser:
                print(f"[TikTok Upload] Đang gắn file video vào input ({target_video_path})...")
                if progress_callback:
                    progress_callback("📤 [3/5] Đã kết nối! Đang truyền file video lên TikTok Studio...")
                file_input.set_input_files(target_video_path)
                print(f"[TikTok Upload] Đã gắn video thành công! Bắt đầu chờ giao diện chỉnh sửa video...")

            # 2. Chờ form upload và ô caption xuất hiện (chờ linh hoạt tối đa 45 giây)
            caption_box = None
            selectors = [
                'div[contenteditable="true"]',
                '.notranslate.public-DraftEditor-content',
                'div[data-contents="true"]',
                'div[role="combobox"]',
                'div[data-placeholder]',
                'textarea'
            ]

            start_wait_form = time.time()
            while time.time() - start_wait_form < 45:
                # Đóng popup bản quyền hoặc popup hướng dẫn nếu xuất hiện (Tiếng Anh & Tiếng Việt)
                page.evaluate("""
                    () => {
                        const buttons = Array.from(document.querySelectorAll('div.TUXModal button, [data-floating-ui-portal] button, div[role="dialog"] button, [class*="modal"] button'));
                        for (const b of buttons) {
                            const txt = (b.innerText || '').trim().toLowerCase();
                            if (txt === "turn on" || txt === "got it" || txt === "cancel" || txt === "đã hiểu" || txt === "bỏ qua" || txt === "đóng" || txt === "hủy" || txt === "bật") {
                                try { b.click(); } catch(e) {}
                                break;
                            }
                        }
                    }
                """)
                for sel in selectors:
                    try:
                        el = page.query_selector(sel)
                        if el and el.is_visible():
                            caption_box = el
                            break
                    except Exception:
                        pass
                if caption_box:
                    break
                time.sleep(2)

            # 3. Điền caption mới vào ô mô tả (gõ nguyên khối UTF-8 chống lỗi font chữ / bể dấu)
            if caption_box:
                if progress_callback:
                    progress_callback("📝 [4/5] Đang nạp tiêu đề, hashtag và thông tin video...")
                try:
                    caption_box.click(force=True)
                    time.sleep(0.3)

                    # Bôi đen và xóa sạch text mặc định (tên file) bằng Control+A & Backspace
                    page.keyboard.press("Control+A")
                    time.sleep(0.1)
                    page.keyboard.press("Backspace")
                    time.sleep(0.2)

                    # Đảm bảo xóa sạch cả qua Selection API
                    page.evaluate("""
                        (el) => {
                            el.focus();
                            const range = document.createRange();
                            range.selectNodeContents(el);
                            const sel = window.getSelection();
                            sel.removeAllRanges();
                            sel.addRange(range);
                            document.execCommand('delete', false, null);
                        }
                    """, caption_box)
                    time.sleep(0.2)

                    # Điền caption bằng insert_text (giữ 100% font tiếng Việt chuẩn đẹp, không bị tách dấu)
                    page.keyboard.insert_text(caption)
                    time.sleep(0.5)

                    # Kiểm tra lại nội dung ô caption, nếu trống thì fallback execCommand
                    cur_caption = page.evaluate("(el) => (el.innerText || '').trim()", caption_box)
                    if not cur_caption:
                        page.evaluate("""
                            ({el, text}) => {
                                el.focus();
                                document.execCommand('selectAll', false, null);
                                document.execCommand('insertText', false, text);
                            }
                        """, {"el": caption_box, "text": caption})
                    time.sleep(0.5)
                    print(f"[TikTok Upload] Đã điền caption thành công: {caption[:60]}...")
                except Exception as e:
                    print(f"Không thể cập nhật caption TikTok ({type(e).__name__}).")

            # 3.1 Chờ video tải lên 100% và sẵn sàng trên TikTok Studio trước khi gắn ảnh bìa
            if progress_callback:
                progress_callback("⏳ [5/5] Đang chờ TikTok tải lên & sẵn sàng chỉnh ảnh bìa...")
            start_proc = time.time()
            video_ready = False
            while time.time() - start_proc < 120:
                is_ready = page.evaluate("""
                    () => {
                        // 1. Kiểm tra nếu nút Post / Đăng đã active (không bị disabled)
                        const buttons = Array.from(document.querySelectorAll('button, div[role="button"]'));
                        for (const b of buttons) {
                            const txt = (b.innerText || '').trim().toLowerCase();
                            if (["post", "đăng", "xuất bản"].includes(txt)) {
                                const isDisabled = b.disabled || b.getAttribute('aria-disabled') === 'true' || (b.className && typeof b.className === 'string' && b.className.includes('disabled'));
                                if (!isDisabled && b.offsetParent !== null) return true;
                            }
                        }
                        // 2. Hoặc kiểm tra nếu nút Edit cover đã xuất hiện và hiển thị
                        for (const b of buttons) {
                            const txt = (b.innerText || '').trim().toLowerCase();
                            if (txt.includes('edit cover') || txt.includes('chỉnh sửa ảnh bìa') || txt.includes('chọn ảnh bìa')) {
                                if (b.offsetParent !== null) return true;
                            }
                        }
                        // 3. Hoặc kiểm tra nếu thẻ video preview đã nạp xong
                        const vid = document.querySelector('video');
                        if (vid && (vid.readyState >= 1 || vid.duration > 0)) return true;

                        return false;
                    }
                """)
                if is_ready:
                    video_ready = True
                    break
                time.sleep(2)

            # 3.2 Đính kèm ảnh bìa Poster lên TikTok Studio (nếu có)
            if thumbnail_path and os.path.exists(thumbnail_path):
                abs_thumb = os.path.abspath(thumbnail_path)
                print(f"[TikTok Poster] Đang tiến hành nạp poster: {abs_thumb}")
                if progress_callback:
                    progress_callback(f"🖼️ Đang gắn ảnh bìa Poster ({os.path.basename(thumbnail_path)}) lên TikTok...")
                try:
                    clicked_cover = False
                    start_cover_wait = time.time()
                    while time.time() - start_cover_wait < 35:
                        # 1. Hover qua vùng ảnh bìa trên giao diện TikTok Studio để kích hoạt nút
                        try:
                            page.locator('[class*="cover"], [class*="Cover"], [class*="poster"], [class*="thumb"]').first.hover(timeout=1500)
                        except Exception:
                            pass

                        # 2. Tìm và click nút Edit cover / Chỉnh sửa ảnh bìa
                        for sel in [
                            'div.cover-container',
                            '[class*="cover-container"]',
                            'button:has-text("Sửa ảnh bìa")',
                            'button:has-text("Edit cover")',
                            'button:has-text("Chỉnh sửa ảnh bìa")',
                            'div[role="button"]:has-text("Sửa ảnh bìa")',
                            'div[role="button"]:has-text("Edit cover")',
                            '[class*="edit-cover"]',
                            '[class*="editCover"]'
                        ]:
                            try:
                                btn = page.locator(sel).first
                                if btn.count() > 0 and btn.is_visible():
                                    btn.click(timeout=2000)
                                    clicked_cover = True
                                    print(f"[TikTok Poster] Đã click nút Edit Cover qua selector: {sel}")
                                    break
                            except Exception:
                                pass
                        if clicked_cover:
                            break

                        # 3. Quét trực tiếp bằng DOM evaluate nếu selector chưa bắt được
                        res_eval = page.evaluate("""
                            () => {
                                const elements = Array.from(document.querySelectorAll('button, div[role="button"], a, div'));
                                for (const el of elements) {
                                    const txt = (el.innerText || '').trim().toLowerCase();
                                    if (['edit cover', 'sửa ảnh bìa', 'chỉnh sửa ảnh bìa', 'chọn ảnh bìa', 'select cover'].includes(txt)) {
                                        if (el.offsetParent !== null && el.offsetWidth > 0 && el.offsetHeight > 0) {
                                            el.click();
                                            return true;
                                        }
                                    }
                                }
                                return false;
                            }
                        """)
                        if res_eval:
                            clicked_cover = True
                            print("[TikTok Poster] Đã click nút Edit Cover qua DOM evaluate!")
                            break

                        time.sleep(2)

                    if clicked_cover:
                        time.sleep(2.5)

                        # Tìm input file ảnh bìa (ưu tiên input có accept='image/*')
                        cover_input = None
                        try:
                            img_inps = page.locator('input[type="file"][accept*="image"]')
                            if img_inps.count() > 0:
                                cover_input = img_inps.first
                                print("[TikTok Poster] Tìm thấy input[type=file][accept*='image']!")
                            else:
                                for inp in page.locator('input[type="file"]').all():
                                    acc = (inp.get_attribute("accept") or "").lower()
                                    if any(ext in acc for ext in ["image", "jpg", "jpeg", "png", "webp"]):
                                        cover_input = inp
                                        break
                        except Exception:
                            pass

                        if not cover_input:
                            all_inps = page.locator('input[type="file"]').all()
                            if len(all_inps) > 1:
                                cover_input = all_inps[-1]
                                print("[TikTok Poster] Sử dụng input file cuối cùng trong DOM!")

                        if cover_input:
                            try:
                                cover_input.set_input_files(abs_thumb)
                                print(f"[TikTok Poster] Đã gán file poster ({abs_thumb}) thành công!")
                            except Exception as set_err:
                                print(f"[TikTok Poster] Không thể chọn file ({type(set_err).__name__}).")
                        else:
                            # Thử click vào vùng upload cover / label ImageUpload
                            try:
                                with page.expect_file_chooser(timeout=3500) as fc_info:
                                    page.locator('label[class*="upload"], label[class*="Upload"], [class*="uploadArea"]').first.click()
                                fc_info.value.set_files(abs_thumb)
                                print("[TikTok Poster] Đã gán file poster qua expect_file_chooser!")
                            except Exception as fc_err:
                                print(f"[TikTok Poster] Không thể mở hộp chọn file ({type(fc_err).__name__}).")

                        time.sleep(2.5)

                        # Bấm nút Lưu / Save bên TRONG Modal dialog
                        saved_success = False
                        start_save_wait = time.time()
                        while time.time() - start_save_wait < 25:
                            # 1. Thử click nút Lưu / Save bên trong dialog thông qua Playwright locator chính xác
                            try:
                                dialog = page.locator('div[role="dialog"], [class*="Dialog__content"], [class*="modal" i]').first
                                if dialog.count() > 0 and dialog.is_visible():
                                    save_btn = dialog.locator('.header-button:has-text("Lưu"), .header-button:has-text("Save"), button:has-text("Lưu"), button:has-text("Save"), button:has-text("Confirm"), button:has-text("Xác nhận")').first
                                    if save_btn.count() == 0:
                                        save_btn = dialog.locator('.header-button').last
                                    if save_btn.count() > 0 and save_btn.is_visible():
                                        save_btn.click(timeout=2000)
                                        print("[TikTok Poster] Đã click nút Lưu / Save bên trong dialog modal!")
                                        time.sleep(2)
                            except Exception as click_err:
                                print(f"[TikTok Poster] Không thể bấm nút lưu ({type(click_err).__name__}).")

                            # 2. Kiểm tra xem modal dialog đã đóng chưa
                            is_closed = (page.locator('div[role="dialog"]').count() == 0) or page.evaluate("""
                                () => {
                                    const d = document.querySelector('div[role="dialog"]');
                                    return !d || d.getAttribute('data-open') === 'false' || d.offsetParent === null;
                                }
                            """)
                            if is_closed:
                                saved_success = True
                                print("[TikTok Poster] Modal Edit Cover đã đóng hoàn tất thành công!")
                                break

                            time.sleep(1.5)

                        if saved_success:
                            print(f"[TikTok Poster] GẮN POSTER ẢNH BÌA TIKTOK THÀNH CÔNG: {abs_thumb}")
                        else:
                            print("[TikTok Poster Warning] Đã hoàn tất các thao tác gán poster.")
                    else:
                        print("[TikTok Poster Warning] Không tìm thấy nút 'Edit cover' sau 35 giây chờ.")
                except Exception as e:
                    print(f"[TikTok Poster] Không thể đặt ảnh bìa ({type(e).__name__}).")
                    # Đóng modal nếu gặp exception lỗi để không che nút Đăng
                    try:
                        page.evaluate("""
                            () => {
                                const modal = document.querySelector('div.TUXModal, [data-floating-ui-portal], div[role="dialog"], [class*="modal"], [class*="Modal"]');
                                if (modal && modal.offsetParent !== null) {
                                    const closeBtns = Array.from(modal.querySelectorAll('button'));
                                    for (const b of closeBtns) {
                                        const txt = (b.innerText || '').trim().toLowerCase();
                                        if (['cancel', 'hủy', 'close', 'đóng'].includes(txt) && b.offsetParent !== null) {
                                            b.click();
                                            break;
                                        }
                                    }
                                }
                            }
                        """)
                    except Exception:
                        pass
                time.sleep(1.5)

            # 3.3 Nếu chọn chế độ chỉ lưu Bản nháp (Draft)
            if is_draft:
                print("Đang lưu video dạng Bản nháp (Draft) trên TikTok Studio...")
                if progress_callback:
                    progress_callback("💾 Đang lưu video vào Bản nháp TikTok...")
                clicked_draft = False
                try:
                    draft_btn = page.locator('button[data-e2e="save_draft_button"], button:has-text("Lưu bản nháp"), button:has-text("Save draft"), button:has-text("Lưu nháp")').first
                    if draft_btn.count() > 0 and draft_btn.is_visible():
                        draft_btn.click(timeout=3000)
                        clicked_draft = True
                    else:
                        clicked_draft = page.evaluate("""
                            () => {
                                const buttons = Array.from(document.querySelectorAll('button, div[role="button"]'));
                                for (const b of buttons) {
                                    const txt = (b.innerText || '').trim().toLowerCase();
                                    if (["save draft", "save as draft", "lưu bản nháp", "lưu nháp", "bản nháp"].includes(txt)) {
                                        if (!b.disabled && b.offsetParent !== null) {
                                            b.click();
                                            return true;
                                        }
                                    }
                                }
                                return false;
                            }
                        """)
                except Exception:
                    raise UploadOutcomeUnknown(
                        "Không xác định được kết quả lưu bản nháp TikTok. "
                        "Hãy kiểm tra TikTok Studio trước khi thử lại."
                    ) from None
                if not clicked_draft:
                    raise UploadError("Không tìm thấy nút lưu bản nháp TikTok; video chưa được gửi lưu.")
                _wait_for_tiktok_confirmation(page, is_draft=True)
                try:
                    context.storage_state(path="tiktok_cookies.json")
                except Exception:
                    pass
                try:
                    browser.close()
                except Exception:
                    pass
                confirmed_receipt = UploadReceipt("https://www.tiktok.com/tiktokstudio/content (Đã lưu bản nháp TikTok Studio)")
                return confirmed_receipt

            # 4. Bấm nút Post / Đăng bằng evaluate để đảm bảo không bị chặn pointer events
            if progress_callback:
                progress_callback("🚀 Đang bấm nút xuất bản (Post)...")
            clicked_post = False
            start_wait = time.time()
            while time.time() - start_wait < 90:
                # Đóng các modal phụ nếu xuất hiện che màn hình
                page.evaluate("""
                    () => {
                        const btns = Array.from(document.querySelectorAll('div.TUXModal button, [data-floating-ui-portal] button, div[role="dialog"] button, [class*="modal"] button'));
                        for (const b of btns) {
                            const txt = (b.innerText || '').trim().toLowerCase();
                            if (txt === "turn on" || txt === "got it" || txt === "đã hiểu" || txt === "bỏ qua" || txt === "đóng" || txt === "bật") {
                                try { b.click(); } catch(e) {}
                            }
                        }
                    }
                """)
                publication_attempted = True
                res_click = page.evaluate("""
                    () => {
                        const buttons = Array.from(document.querySelectorAll('button, div[role="button"]'));
                        for (const b of buttons) {
                            const txt = (b.innerText || '').trim();
                            const isPostBtn = ["post", "đăng", "xuất bản", "post video", "đăng video"].includes(txt.toLowerCase());
                            const isDisabled = b.disabled || b.getAttribute('aria-disabled') === 'true' || (b.className && typeof b.className === 'string' && b.className.includes('disabled'));
                            if (isPostBtn && !isDisabled && b.offsetParent !== null) {
                                b.click();
                                return "OK";
                            }
                        }
                        return "WAIT";
                    }
                """)
                if res_click == "OK":
                    clicked_post = True
                    break
                publication_attempted = False
                time.sleep(3)

            if not clicked_post:
                try:
                    os.makedirs("downloads", exist_ok=True)
                    page.screenshot(path="downloads/tiktok_post_error.png")
                except Exception:
                    pass
                browser.close()
                raise UploadError("Không thể bấm nút Đăng trên TikTok Studio sau 90 giây. Kiểm tra video và tài khoản trong Studio.")

            # 4.1 Kiểm tra và bấm nút xác nhận 'Post anyway' / 'Vẫn đăng' nếu TikTok hiện cảnh báo kiểm tra bản quyền
            start_conf = time.time()
            while time.time() - start_conf < 15:
                res_conf = page.evaluate("""
                    () => {
                        const buttons = Array.from(document.querySelectorAll('button, div[role="button"]'));
                        for (const b of buttons) {
                            const txt = (b.innerText || '').trim();
                            const matches = ['post anyway', 'vẫn đăng', 'tiếp tục đăng', 'đăng ngay', 'post now', 'xác nhận', 'confirm', 'upload anyway'];
                            if (matches.includes(txt.toLowerCase()) && b.offsetParent !== null) {
                                b.click();
                                return txt;
                            }
                        }
                        return null;
                    }
                """)
                if res_conf:
                    print(f"Đã bấm nút xác nhận đăng TikTok: '{res_conf}'")
                    if progress_callback:
                        progress_callback(f"🛡️ Đã bấm xác nhận bản quyền: '{res_conf}'...")
                    break
                time.sleep(1)

            # Only the upload confirmation proves this attempt succeeded. The content
            # page can show a previous video even when this upload failed.
            if progress_callback:
                progress_callback("⏳ Đang chờ TikTok xác nhận đã nhận video...")
            _wait_for_tiktok_confirmation(page)

            # Cập nhật session cookie mới an toàn nguyên tử (chống lỗi khóa file OneDrive)
            try:
                tmp_cookie = "tiktok_cookies.json.tmp"
                context.storage_state(path=tmp_cookie)
                for attempt in range(5):
                    try:
                        os.replace(tmp_cookie, "tiktok_cookies.json")
                        break
                    except PermissionError:
                        if attempt == 4:
                            raise
                        time.sleep(0.08 * (attempt + 1))
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass
            confirmed_receipt = UploadReceipt("https://www.tiktok.com/tiktokstudio/content (TikTok đã xác nhận nhận video)")
            return confirmed_receipt

    except Exception as error:
        if confirmed_receipt is not None:
            return confirmed_receipt
        if isinstance(error, UploadError):
            raise
        if publication_attempted:
            raise _outcome_unknown("Xác nhận phát hành TikTok Studio") from None
        if isinstance(error, PlaywrightTimeoutError):
            raise UploadNetworkError("TikTok Studio không phản hồi trong thời gian chờ.") from None
        raise UploadError("Không thể tải video trong TikTok Studio. Kiểm tra tài khoản và kết nối.") from None
    finally:
        if temp_dir:
            try:
                temp_dir.cleanup()
            except OSError:
                pass


def refresh_tiktok_token(client_key: str, client_secret: str, refresh_token: str) -> str:
    """Làm mới Access Token của TikTok Content Posting API qua OAuth 2.0 Refresh Token"""
    url = "https://open.tiktokapis.com/v2/oauth/token/"
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    data = {
        "client_key": client_key,
        "client_secret": client_secret,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token
    }
    stage = "Làm mới TikTok Token"
    response = _request(requests.post, url, stage, headers=headers, data=data, timeout=(10, 30))
    res = _json_object(response)

    data = res.get("data")
    data = data if isinstance(data, dict) else {}
    access_token = res.get("access_token") or data.get("access_token")
    if response.status_code != 200 or not access_token:
        _reject(response, res, stage)

    # Cập nhật Refresh Token mới nếu TikTok thực hiện token rotation
    new_refresh = res.get("refresh_token") or data.get("refresh_token")
    if new_refresh and new_refresh != refresh_token:
        try:
            from login_tiktok import update_env
            update_env("TIKTOK_REFRESH_TOKEN", new_refresh)
        except Exception:
            pass

    return access_token


def _wait_for_tiktok_api_confirmation(headers, publish_id, *, is_draft, timeout=90):
    url = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"
    stage = "Xác nhận kết quả TikTok API"
    deadline = time.monotonic() + timeout
    while True:
        try:
            response = _request(requests.post, url, stage, headers=headers,
                                json={"publish_id": publish_id}, timeout=(5, 8))
        except UploadNetworkError:
            response = None
        if response is not None and response.status_code == 200:
            payload = _json_object(response)
            data = payload.get("data")
            if isinstance(data, dict):
                status = data.get("status")
                if status == "FAILED":
                    raise UploadError("TikTok từ chối xử lý video sau khi nhận file.", remote_id=publish_id)
                if is_draft and status == "SEND_TO_USER_INBOX":
                    return UploadReceipt(
                        "https://www.tiktok.com/tiktokstudio/content (TikTok đã gửi video vào hộp thư để duyệt)",
                        publish_id,
                    )
                if not is_draft and status == "PUBLISH_COMPLETE":
                    return UploadReceipt(
                        "https://www.tiktok.com/tiktokstudio/content (TikTok đã xác nhận đăng)",
                        publish_id,
                    )
            if _error_codes(payload) - {"", "ok"}:
                raise _outcome_unknown(stage, publish_id)
        elif response is not None and response.status_code != 429:
            raise _outcome_unknown(stage, publish_id)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _outcome_unknown(stage, publish_id)
        time.sleep(min(3, remaining))


@_serialize_upload("tiktok")
def upload_tiktok_api(client_key: str, client_secret: str, refresh_token: str, video_path: str, caption: str, thumbnail_path: str = None, is_draft: bool = False, progress_callback: callable = None) -> str:
    """Upload video trực tiếp lên TikTok qua Content Posting API chính thức (Direct Post & Inbox Draft)"""
    if not os.path.exists(video_path):
        raise Exception(f"Không tìm thấy file video: {video_path}")

    _progress(progress_callback, "⏳ [1/4] Đang làm mới TikTok Developer OAuth Token...")
    access_token = refresh_tiktok_token(client_key, client_secret, refresh_token)
    file_size = os.path.getsize(video_path)
    if file_size <= 0:
        raise UploadError("File video TikTok rỗng.")

    _progress(progress_callback, "📡 [2/4] Đang khởi tạo phiên upload TikTok Content Posting API...")

    # Inbox upload requires the creator to finish the draft in TikTok.
    init_url = ("https://open.tiktokapis.com/v2/post/publish/inbox/video/init/" if is_draft
                else "https://open.tiktokapis.com/v2/post/publish/video/init/")
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json; charset=UTF-8"
    }
    body = {
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": file_size,
            "chunk_size": file_size,
            "total_chunk_count": 1
        }
    }
    if not is_draft:
        body["post_info"] = {
            "title": (caption or "")[:2200],
            "privacy_level": "PUBLIC_TO_EVERYONE",
            "disable_duet": False,
            "disable_stitch": False,
            "disable_comment": False,
            "video_cover_timestamp_ms": 1000,
        }

    stage = "Khởi tạo TikTok API"
    init_response = _request(requests.post, init_url, stage, headers=headers, json=body, timeout=(10, 30))
    init_res = _json_object(init_response)
    if init_response.status_code != 200 or _error_codes(init_res) - {"", "ok"}:
        _reject(init_response, init_res, stage)
    data = init_res.get("data")
    if not isinstance(data, dict):
        raise UploadError("TikTok không trả về thông tin phiên tải video.")
    upload_url = data.get("upload_url")
    publish_id = _safe_remote_id(data.get("publish_id"))
    if not isinstance(upload_url, str) or not upload_url.startswith("https://") or not publish_id:
        raise UploadError("TikTok không trả về phiên tải video hợp lệ.")

    _progress(progress_callback, f"📤 [3/4] Đang truyền video ({round(file_size/(1024*1024), 1)} MB) lên máy chủ TikTok API...")

    headers_chunk = {
        "Content-Type": "video/mp4",
        "Content-Length": str(file_size),
        "Content-Range": f"bytes 0-{file_size-1}/{file_size}"
    }

    stage = "Tải video lên TikTok API"
    with open(video_path, "rb") as vf:
        up_res = _request(requests.put, upload_url, stage, headers=headers_chunk, data=vf,
                          timeout=(10, 120), publishes=True, remote_id=publish_id)
    if up_res.status_code >= 400:
        _reject(up_res, _json_object(up_res), stage)
    if up_res.status_code not in (200, 201):
        raise _outcome_unknown(stage, publish_id)

    _progress(progress_callback, "⏳ [4/4] Đang chờ TikTok xác nhận kết quả.")
    return _wait_for_tiktok_api_confirmation(headers, publish_id, is_draft=is_draft)


def upload_tiktok(client_key: str, client_secret: str, refresh_token: str, session_id: str, video_path: str, caption: str, thumbnail_path: str = None, is_draft: bool = False, progress_callback: callable = None) -> str:
    """Tự động chọn upload TikTok qua Session ID hoặc Developer API kèm Poster ảnh bìa (nếu có) và tùy chọn Nháp (Draft)"""
    use_api = os.getenv("TIKTOK_USE_API", "").lower() in ("true", "1", "yes")
    has_api_creds = bool(client_key and client_secret and refresh_token)

    # Ưu tiên API chính thức nếu được bật TIKTOK_USE_API hoặc khi có API credentials
    if (use_api and has_api_creds) or (has_api_creds and not (session_id or os.path.exists("tiktok_cookies.json"))):
        return upload_tiktok_api(client_key, client_secret, refresh_token, video_path, caption, thumbnail_path, is_draft=is_draft, progress_callback=progress_callback)
    elif session_id or os.path.exists("tiktok_cookies.json"):
        return upload_tiktok_playwright(session_id, video_path, caption, thumbnail_path, is_draft=is_draft, progress_callback=progress_callback)
    elif has_api_creds:
        return upload_tiktok_api(client_key, client_secret, refresh_token, video_path, caption, thumbnail_path, is_draft=is_draft, progress_callback=progress_callback)
    else:
        raise UploadAuthError("Chưa kết nối tài khoản TikTok. Dùng /tiktok để cập nhật.")
