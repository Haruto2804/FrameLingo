"""HaruAI MTProto Telegram Uploader (Pyrogram Engine)
Uploads 100% uncompressed master videos (up to 2000MB) without size restrictions.
"""

import sys
import os
import asyncio

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

from dotenv import load_dotenv

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
load_dotenv(os.path.join(os.environ.get("HARU_CONFIG_DIR") or project_root, ".env"))

auto_bot_env = os.path.abspath(os.path.join(project_root, "..", "AutomationBot", ".env"))
if os.path.isfile(auto_bot_env):
    load_dotenv(auto_bot_env)

from pyrogram import Client


async def upload_master_video(chat_id: str, video_path: str, caption: str = ""):
    api_id_raw = os.getenv("TELEGRAM_API_ID", "0").strip()
    api_id = int(api_id_raw) if api_id_raw.isdigit() else 0
    api_hash = os.getenv("TELEGRAM_API_HASH", "").strip()
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

    if not (bot_token and api_id and api_hash):
        print("ERROR: Set TELEGRAM_BOT_TOKEN, TELEGRAM_API_ID and TELEGRAM_API_HASH")
        sys.exit(1)

    if not os.path.isfile(video_path):
        print(f"ERROR: Video file not found: {video_path}")
        sys.exit(1)

    file_size_mb = os.path.getsize(video_path) / (1024 * 1024)
    print(f"[MTProto Uploader] Uploading 100% uncompressed video ({file_size_mb:.1f}MB) to chat {chat_id}...")

    app = Client(
        ":memory:",
        api_id=api_id,
        api_hash=api_hash,
        bot_token=bot_token,
        in_memory=True
    )

    clean_caption = caption[:1024] if caption else None

    async with app:
        target_chat = int(chat_id) if (chat_id.startswith("-") and chat_id[1:].isdigit()) or chat_id.isdigit() else chat_id
        await app.send_video(
            chat_id=target_chat,
            video=video_path,
            caption=clean_caption,
            supports_streaming=True
        )
        print(f"[MTProto Uploader] Video uploaded successfully ({file_size_mb:.1f}MB)!")


async def upload_master_audio(chat_id: str, audio_path: str, caption: str = "", title: str = "HaruAI Voice Preview", performer: str = "HaruAI"):
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not bot_token or not os.path.isfile(audio_path):
        return False

    # Send audio via Telegram HTTP Bot API (ultra-fast, no MTProto FLOOD_WAIT on auth)
    import requests
    target_chat = int(chat_id) if (chat_id.startswith("-") and chat_id[1:].isdigit()) or chat_id.isdigit() else chat_id
    clean_caption = caption[:1024] if caption else None

    try:
        url = f"https://api.telegram.org/bot{bot_token}/sendAudio"
        with open(audio_path, "rb") as f:
            data = {
                "chat_id": target_chat,
                "title": title,
                "performer": performer
            }
            if clean_caption:
                data["caption"] = clean_caption
            files = {"audio": f}
            res = requests.post(url, data=data, files=files, timeout=30)
            if res.status_code == 200 and res.json().get("ok"):
                print(f"[Telegram Uploader] Audio preview sent to chat {chat_id} successfully!")
                return True
    except requests.RequestException:
        print("[Telegram Warning] HTTP sendAudio failed, trying MTProto...")

    api_id_raw = os.getenv("TELEGRAM_API_ID", "0").strip()
    api_id = int(api_id_raw) if api_id_raw.isdigit() else 0
    api_hash = os.getenv("TELEGRAM_API_HASH", "").strip()

    if not (api_id and api_hash):
        return False

    app = Client(
        ":memory:",
        api_id=api_id,
        api_hash=api_hash,
        bot_token=bot_token,
        in_memory=True
    )

    async with app:
        await app.send_audio(
            chat_id=target_chat,
            audio=audio_path,
            caption=clean_caption,
            title=title,
            performer=performer
        )
        print(f"[MTProto Uploader] Audio preview sent to chat {chat_id} successfully!")
        return True


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python tg_uploader.py <chat_id> <video_path> [caption] OR python tg_uploader.py --audio <chat_id> <audio_path> [caption] [title]")
        sys.exit(1)
    if sys.argv[1] == "--audio":
        target_chat_id = sys.argv[2]
        target_audio_path = sys.argv[3]
        target_caption = sys.argv[4] if len(sys.argv) > 4 else ""
        target_title = sys.argv[5] if len(sys.argv) > 5 else "HaruAI Voice Preview"
        asyncio.run(upload_master_audio(target_chat_id, target_audio_path, target_caption, target_title))
    else:
        target_chat_id = sys.argv[1]
        target_video_path = sys.argv[2]
        target_caption = sys.argv[3] if len(sys.argv) > 3 else ""
        asyncio.run(upload_master_video(target_chat_id, target_video_path, target_caption))

