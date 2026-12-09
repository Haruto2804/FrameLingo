"""Telegram actions and pagination for the video queue."""
import asyncio
import os
import secrets
import time
from dataclasses import dataclass
from typing import Callable

from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from batch_workflow import usable_video
from queue_manager import get_video_queue_item, list_video_queue, remove_video_queue_item, remove_waiting_queue_items, update_video_queue_item

ITEM_ACTIONS = frozenset(("vqmanage", "vqtgl", "vqtitle", "vqresched", "vqsettime", "vqcustom",
                          "vqnow", "vqretryconfirm", "vqpreview", "vqdel"))
PAGE_SIZE = 8
_clear_requests = {}


@dataclass(frozen=True)
class QueueUI:
    item_dashboard: Callable
    dashboard: Callable
    reschedule_markup: Callable
    schedule_offset: Callable
    clear_awaiting: Callable
    awaiting_title: dict
    awaiting_schedule: dict
    publish: Callable


def queue_page(history=False, page=0):
    rows = list_video_queue(include_completed=history)
    if history:
        rows = sorted((row for row in rows if row.get("status") == "completed"),
                      key=lambda row: (row.get("finished_at") or 0, row["queue_id"]), reverse=True)
    else:
        rows.sort(key=lambda row: (row.get("scheduled_time") or 0, row.get("created_at") or 0, row["queue_id"]))
    pages = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(0, page), pages - 1)
    return rows[page * PAGE_SIZE:(page + 1) * PAGE_SIZE], page, pages, len(rows)


def navigation_row(page, pages, prefix):
    buttons = []
    if page:
        buttons.append(InlineKeyboardButton("⬅️ Trước", callback_data=f"{prefix}{page - 1}"))
    if page + 1 < pages:
        buttons.append(InlineKeyboardButton("Tiếp ➡️", callback_data=f"{prefix}{page + 1}"))
    return buttons


def format_queue_history(page=0):
    rows, page, pages, total = queue_page(history=True, page=page)
    text = [f"Lịch sử video đã đăng · {total} tập · Trang {page + 1}/{pages}"]
    buttons = []
    for item in rows:
        text.append(f"• Tập {item.get('episode', '?')}: {str(item.get('title') or '')[:80]}")
        buttons.append([InlineKeyboardButton(f"Kết quả tập {item.get('episode', '?')}",
                                             callback_data=f"vqmanage_{item['queue_id']}")])
    if not rows:
        text.append("Chưa có video nào hoàn tất.")
    if nav := navigation_row(page, pages, "vqhistory_"):
        buttons.append(nav)
    buttons.append([InlineKeyboardButton("⬅️ Lịch chờ", callback_data="open_queue_menu")])
    return "\n".join(text), InlineKeyboardMarkup(buttons)


def format_queue_drafts(drafts, page=0):
    entries = sorted(drafts.items(), key=lambda entry: (str(entry[1].get("episode", "")).zfill(8), entry[0]))
    pages = max(1, (len(entries) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(0, page), pages - 1)
    text = [f"Video chờ duyệt · {len(entries)} tập · Trang {page + 1}/{pages}"]
    buttons = []
    for task_id, entry in entries[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
        episode = entry.get("episode", "?")
        text.append(f"• Tập {episode}: {str(entry.get('formatted_title') or '')[:80]}")
        buttons.append([InlineKeyboardButton(f"Duyệt tập {episode}", callback_data=f"backpreview_{task_id}")])
    if nav := navigation_row(page, pages, "vqdrafts_"):
        buttons.append(nav)
    buttons.append([InlineKeyboardButton("⬅️ Hàng đợi", callback_data="open_queue_menu")])
    return "\n".join(text), InlineKeyboardMarkup(buttons)


async def confirm_clear_queue(query, data):
    now = time.monotonic()
    for key, request in list(_clear_requests.items()):
        if request[0] <= now:
            del _clear_requests[key]
    owner = (query.message.chat.id, query.from_user.id)
    if data == "clear_all_queue":
        ids = [item["queue_id"] for item in list_video_queue() if item.get("status") in ("pending", "failed")]
        if not ids:
            await query.answer("Không có video chờ để bỏ lịch.", show_alert=True)
            return
        token = secrets.token_urlsafe(10)
        _clear_requests[token] = (now + 120, owner, ids)
        await query.answer()
        await query.edit_message_text(
            f"Bỏ {len(ids)} video khỏi hàng đợi? File nguồn, lịch sử và tác vụ đang đăng vẫn được giữ.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("Xác nhận bỏ lịch", callback_data=f"clear_queue_confirm_{token}")],
                [InlineKeyboardButton("Quay lại", callback_data="open_queue_menu")],
            ]),
        )
        return
    token = data.removeprefix("clear_queue_confirm_")
    request = _clear_requests.get(token)
    if not request or request[1] != owner:
        await query.answer("Xác nhận đã hết hạn hoặc thuộc người khác.", show_alert=True)
        return
    removed = remove_waiting_queue_items(request[2])
    del _clear_requests[token]
    await query.answer(f"Đã bỏ lịch {removed} video.", show_alert=True)
    await query.edit_message_text("Đã cập nhật hàng đợi.", reply_markup=InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Hàng đợi", callback_data="open_queue_menu")]
    ]))


async def handle_queue_item_action(bot, query, data, ui: QueueUI):
    if data.startswith("vqmanage_"):
        qid = data.replace("vqmanage_", "")
        ui.clear_awaiting(query.message.chat.id)
        await query.answer()
        txt, markup = ui.item_dashboard(qid)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("vqtgl_"):
        parts_tgl = data.split("_")
        qid = "_".join(parts_tgl[1:-1])
        channel = parts_tgl[-1]
        item = get_video_queue_item(qid)
        if not item:
            await query.answer("⚠️ Video không còn trong hàng đợi.", show_alert=True)
            return

        if item.get("status") in ("processing", "completed"):
            await query.answer("Video đang đăng hoặc đã hoàn tất.", show_alert=True)
            return
        targets = item.get("targets", {})
        if channel == "fb":
            cur = targets.get("facebook", {}).get("enabled", True)
            targets.setdefault("facebook", {})["enabled"] = not cur
            label = f"Facebook Reels: {'Bật' if not cur else 'Tắt'}"
        elif channel == "yt":
            cur = targets.get("youtube", {}).get("enabled", True)
            targets.setdefault("youtube", {})["enabled"] = not cur
            label = f"YouTube Shorts: {'Bật' if not cur else 'Tắt'}"
        elif channel == "tt":
            tt_cfg = targets.setdefault("tiktok", {})
            cur_en = tt_cfg.get("enabled", True)
            cur_mode = tt_cfg.get("mode", "publish")
            # Chu kỳ chuyển đổi: Public -> Draft -> Tắt -> Public
            if cur_en and cur_mode == "publish":
                tt_cfg["enabled"] = True
                tt_cfg["mode"] = "draft"
                label = "TikTok: Đổi sang Lưu Nháp (Draft)"
            elif cur_en and cur_mode == "draft":
                tt_cfg["enabled"] = False
                label = "TikTok: Đã TẮT"
            else:
                tt_cfg["enabled"] = True
                tt_cfg["mode"] = "publish"
                label = "TikTok: Đổi sang Đăng Công Khai"

        else:
            return
        update_video_queue_item(qid, {"targets": targets})
        await query.answer(label)
        txt, markup = ui.item_dashboard(qid)
        await query.edit_message_text(txt, reply_markup=markup)
        return

    elif data.startswith("vqtitle_"):
        qid = data.replace("vqtitle_", "")
        chat_id = query.message.chat.id
        ui.awaiting_title[chat_id] = qid
        await query.answer("✍️ Hãy gửi tiêu đề mới vào khung chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Quản Lý Tập", callback_data=f"vqmanage_{qid}")]
        ])
        await query.message.reply_text(
            "✍️ **SỬA TIÊU ĐỀ / HOOK CHO VIDEO TRONG HÀNG ĐỢI:**\n\n"
            "Hãy gửi tiêu đề mới bạn muốn hiển thị trên Facebook, YouTube và TikTok vào khung chat này.\n\n"
            "💡 _Hệ thống sẽ giữ nguyên video và tự động cập nhật lại tiêu đề và caption cho cả 3 kênh._\n"
            "👉 _Gõ `/cancel` nếu muốn hủy._",
            reply_markup=markup
        )
        return

    elif data.startswith("vqresched_"):
        qid = data.replace("vqresched_", "")
        ui.clear_awaiting(query.message.chat.id)
        await query.answer()
        await query.edit_message_text(
            "⏰ **CHỌN THỜI GIAN PHÁT HÀNH MỚI CHO VIDEO TRONG QUEUE:**",
            reply_markup=ui.reschedule_markup(qid)
        )
        return

    elif data.startswith("vqsettime_"):
        parts_st = data.split("_")
        qid = "_".join(parts_st[1:-1])
        code = parts_st[-1]
        ts = ui.schedule_offset(code)
        ok = update_video_queue_item(qid, {"scheduled_time": ts})
        if ok:
            await query.answer("⏰ Đã đổi giờ hẹn thành công!")
            txt, markup = ui.item_dashboard(qid)
            await query.edit_message_text(f"✅ **ĐÃ ĐỔI GIỜ HẸN THÀNH CÔNG!**\n\n{txt}", reply_markup=markup)
        else:
            await query.answer("⚠️ Lỗi cập nhật giờ hẹn.", show_alert=True)
        return

    elif data.startswith("vqcustom_"):
        qid = data.replace("vqcustom_", "")
        chat_id = query.message.chat.id
        ui.awaiting_schedule[chat_id] = qid
        await query.answer("📅 Hãy gửi giờ hẹn mới vào chat!", show_alert=True)
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Chọn Giờ", callback_data=f"vqresched_{qid}")]
        ])
        await query.message.reply_text(
            "📅 **NHẬP THỜI GIAN MỚI CHO VIDEO TRONG QUEUE:**\n\n"
            "Hãy gửi giờ hẹn mới vào khung chat (ví dụ: `20:30` hoặc `31/10/2026 19:30`).\n"
            "👉 _Gõ `/cancel` nếu muốn hủy._",
            reply_markup=markup
        )
        return

    elif data.startswith(("vqnow_", "vqretryconfirm_")):
        allow_uncertain = data.startswith("vqretryconfirm_")
        qid = data.split("_", 1)[1]
        item = get_video_queue_item(qid)
        if not item:
            await query.answer("⚠️ Video không còn trong hàng đợi.", show_alert=True)
            return

        if item.get("status") in ("processing", "completed"):
            await query.answer("Video đang đăng hoặc đã hoàn tất. Mở chi tiết để xem kết quả.", show_alert=True)
            return
        uncertain = any(t.get("enabled", True) and t.get("status") in ("uncertain", "processing")
                        for t in item.get("targets", {}).values())
        if uncertain and not allow_uncertain:
            await query.answer()
            await query.edit_message_text(
                "⚠️ **Chưa xác định được kết quả lần đăng trước.**\n\n"
                "Kiểm tra Facebook / YouTube / TikTok trước. Nếu bài đã có, tắt kênh đó trong cấu hình. "
                "Chỉ thử lại các kênh chưa có bài để tránh đăng trùng.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("Đã kiểm tra, thử lại kênh chưa có bài", callback_data=f"vqretryconfirm_{qid}")],
                    [InlineKeyboardButton("⬅️ Chi tiết / Chọn kênh", callback_data=f"vqmanage_{qid}")],
                ]))
            return
        await query.answer("🚀 Đang kích hoạt phát hành ngay lập tức...", show_alert=False)
        await query.edit_message_text(f"⏳ **ĐANG XUẤT BẢN NGAY LẬP TỨC TẬP {item.get('episode', '?')} LÊN CÁC KÊNH ĐÃ CHỌN...**")
        results = await ui.publish(bot, item, manual=True, allow_uncertain=allow_uncertain)
        poster_path = item.get("poster_path")
        poster_used = os.path.basename(poster_path) if (poster_path and os.path.exists(poster_path)) else "Ảnh mặc định của video"
        report = (
            f"📊 **KẾT QUẢ PHÁT HÀNH NGAY (TẬP {item.get('episode', '?')}):**\n"
            f"🏷️ **Tiêu đề:** `{item.get('title', '')}`\n"
            f"🖼️ **Poster ảnh bìa:** `{poster_used}`\n\n" +
            "\n\n".join(results)
        )
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("📋 Xem Lại Hàng Đợi", callback_data="open_queue_menu")],
            [InlineKeyboardButton("⬅️ Bảng Điều Khiển", callback_data="global_refresh_status")]
        ])
        await query.edit_message_text(report, reply_markup=markup)
        return

    elif data.startswith("vqpreview_"):
        qid = data.replace("vqpreview_", "")
        item = get_video_queue_item(qid)
        if not item:
            await query.answer("⚠️ Video không còn trong hàng đợi.", show_alert=True)
            return

        vid_path = item.get("video_path")
        if not usable_video(vid_path):
            await query.answer("⚠️ File video không tồn tại trên hệ thống!", show_alert=True)
            return

        ep = item.get("episode", "?")
        title = item.get("title", f"Tập {ep}")
        dt_str = item.get("scheduled_time_str", "")
        size_bytes = os.path.getsize(vid_path)
        size_mb = round(size_bytes / (1024 * 1024), 1)

        await query.answer("🎬 Đang gửi video xem trước vào chat...", show_alert=False)
        try:
            markup = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(f"⚙️ Quản Lý Tập {ep}", callback_data=f"vqmanage_{qid}"),
                    InlineKeyboardButton("🚀 Đăng Ngay", callback_data=f"vqnow_{qid}")
                ]
            ])
            await bot.send_video(
                chat_id=query.message.chat.id,
                video=vid_path,
                caption=(
                    f"🎬 **XEM TRƯỚC VIDEO TRONG HÀNG ĐỢI (QUEUE)**\n\n"
                    f"📺 **Tập {ep}:** `{title}`\n"
                    f"⏰ **Lịch phát hành:** `{dt_str}`\n"
                    f"📦 **Dung lượng:** `{size_mb} MB`"
                )[:1000],
                reply_markup=markup
            )
        except Exception as vid_err:
            await query.message.reply_text(f"⚠️ Không thể gửi video qua Telegram: {vid_err}")
        return

    elif data.startswith("vqdel_"):
        qid = data.replace("vqdel_", "")
        removed = remove_video_queue_item(qid, delete_file=False)
        await query.answer("Đã bỏ khỏi queue, giữ nguyên video." if removed else "Không thể xóa video đang đăng hoặc không còn tồn tại.", show_alert=True)
        txt, markup = await asyncio.to_thread(ui.dashboard)
        await query.edit_message_text(txt, reply_markup=markup)
        return
