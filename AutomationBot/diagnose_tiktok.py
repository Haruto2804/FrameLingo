#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Công cụ chuẩn đoán kết nối và phiên đăng nhập TikTok trên VPS / Local.
Chạy: python diagnose_tiktok.py (hoặc ./venv/bin/python diagnose_tiktok.py)
"""
import os
import sys
import json
import time

def log(msg):
    print(msg, flush=True)

# Đảm bảo stdout hiển thị tiếng Việt UTF-8
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

try:
    from dotenv import load_dotenv
    load_dotenv(override=True)
except ImportError:
    if os.path.exists(".env"):
        with open(".env", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

log("=" * 60)
log("🔍 BẮT ĐẦU KIỂM TRA TRẠNG THÁI TIKTOK TRÊN HỆ THỐNG")
log("=" * 60)

# 1. Kiểm tra cấu hình .env
env_session = os.getenv("TIKTOK_SESSION_ID", "").strip()
log("\n[1] Kiểm tra file .env:")
if env_session:
    log(f"   ✅ TIKTOK_SESSION_ID: {env_session[:8]}...{env_session[-6:]} (độ dài: {len(env_session)})")
else:
    log("   ⚠️ TIKTOK_SESSION_ID trong .env trống hoặc chưa có!")

# 2. Kiểm tra tiktok_cookies.json
cookie_file = "tiktok_cookies.json"
log(f"\n[2] Kiểm tra file {cookie_file}:")
cookies_list = []
if os.path.exists(cookie_file):
    try:
        with open(cookie_file, "r", encoding="utf-8") as f:
            c_data = json.load(f)
        cookies_list = c_data.get("cookies", [])
        log(f"   ✅ File tồn tại, chứa {len(cookies_list)} cookies.")
        
        # Tìm cookie sessionid
        sids = [c for c in cookies_list if c.get("name") == "sessionid"]
        if sids:
            for s in sids:
                val = s.get("value", "")
                dom = s.get("domain", "")
                exp = s.get("expires", 0)
                log(f"   🔑 Cookie 'sessionid' domain [{dom}]: {val[:8]}... (Hết hạn: {exp})")
        else:
            log("   ❌ Không tìm thấy cookie 'sessionid' trong file!")
    except Exception as e:
        log(f"   ❌ Lỗi đọc file {cookie_file}: {e}")
else:
    log(f"   ❌ File {cookie_file} KHÔNG tồn tại trên máy này!")

# 3. Khởi động Playwright kiểm tra kết nối thực tế tới TikTok Studio
log(f"\n[3] Khởi động trình duyệt Playwright kiểm tra TikTok Studio...")
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    log("   ❌ Chưa cài đặt thư viện playwright! Chạy: pip install playwright")
    sys.exit(1)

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
    log("   ⏳ Đang khởi chạy nhân trình duyệt Chromium headless...")
    try:
        browser = p.chromium.launch(headless=True, args=launch_args)
        log("   ✅ Chromium đã khởi chạy thành công!")
    except Exception as e:
        log(f"   ❌ Không thể khởi động Chromium: {e}")
        log("   👉 Hãy chạy: ./venv/bin/playwright install --with-deps chromium")
        sys.exit(1)

    context_opts = {
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "viewport": {"width": 1440, "height": 900},
        "locale": "vi-VN",
        "timezone_id": "Asia/Ho_Chi_Minh"
    }
    if os.path.exists(cookie_file):
        try:
            with open(cookie_file, "r", encoding="utf-8") as f:
                context_opts["storage_state"] = json.load(f)
        except Exception:
            context_opts["storage_state"] = cookie_file

    log("   🍪 Đang nạp Cookie vào Browser Context...")
    context = browser.new_context(**context_opts)
    page = context.new_page()

    page.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', { get: () => false });
        if (!window.chrome) { window.chrome = {}; }
        if (!window.chrome.runtime) { window.chrome.runtime = {}; }
    """)

    if env_session:
        for d in [".tiktok.com", "www.tiktok.com", ".www.tiktok.com"]:
            try:
                context.add_cookies([
                    {"name": "sessionid", "value": env_session, "domain": d, "path": "/"},
                    {"name": "sessionid_ss", "value": env_session, "domain": d, "path": "/"},
                    {"name": "sid_tt", "value": env_session, "domain": d, "path": "/"},
                ])
            except Exception:
                pass

    test_url = "https://www.tiktok.com/tiktokstudio/upload"
    log(f"   🌐 Đang kết nối tới: {test_url}...")
    try:
        page.goto(test_url, wait_until="domcontentloaded", timeout=30000)
        log("   ✅ Đã tải xong DOM của trang!")
    except Exception as e:
        log(f"   ⚠️ Goto timeout hoặc cảnh báo: {e}")

    log("   ⏳ Đang chờ React nạp giao diện và tìm nút tải lên (tối đa 20s)...")
    has_file_input = False
    start_look = time.time()
    while time.time() - start_look < 20:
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

        # 1. Tìm input ở main page
        try:
            if page.locator('input[type="file"]').count() > 0:
                has_file_input = True
                log("   🎯 Đã tìm thấy input[type=file] trong main page!")
                break
        except Exception:
            pass

        # 2. Tìm input ở iframes
        for fr in page.frames:
            try:
                if fr.locator('input[type="file"]').count() > 0:
                    has_file_input = True
                    log(f"   🎯 Đã tìm thấy input[type=file] trong iframe: {fr.url}!")
                    break
            except Exception:
                pass

        if has_file_input:
            break

        time.sleep(2)

    final_url = page.url
    page_title = page.title()
    log(f"   📍 URL hiện tại: {final_url}")
    log(f"   📑 Tiêu đề trang: '{page_title}'")

    # Kiểm tra Captcha
    has_captcha = False
    try:
        has_captcha = page.locator('div[class*="captcha"], div[id*="captcha"], [class*="verify-bar"], iframe[src*="captcha"]').count() > 0
    except Exception:
        pass

    # Chụp ảnh màn hình lưu lại
    os.makedirs("downloads", exist_ok=True)
    shot_path = "downloads/tiktok_diag_screenshot.png"
    page.screenshot(path=shot_path)
    log(f"   📸 Đã chụp ảnh màn hình lưu tại: {shot_path}")

    # Tự động gửi ảnh chụp màn hình về Telegram nếu có cấu hình bot
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    admin_ids = os.getenv("ADMIN_USER_IDS", "")
    if bot_token and admin_ids:
        first_admin = admin_ids.split(",")[0].strip()
        try:
            import requests
            with open(shot_path, "rb") as pf:
                requests.post(
                    f"https://api.telegram.org/bot{bot_token}/sendPhoto",
                    data={
                        "chat_id": first_admin,
                        "caption": f"📸 [TikTok VPS Diag]\n📍 URL: {final_url}\n📑 Tiêu đề: {page_title}\n🎯 Input Upload: {'Có ✅' if has_file_input else 'Chưa thấy ❌'}"
                    },
                    files={"photo": pf},
                    timeout=15
                )
            log("   📲 Đã tự động gửi ảnh chụp màn hình về Telegram của bạn!")
        except Exception as tg_err:
            log(f"   ⚠️ Không gửi được ảnh qua Telegram: {tg_err}")

    browser.close()

log("\n" + "=" * 60)
log("📊 KẾT QUẢ CHUẨN ĐOÁN:")
if "login" in final_url.lower() or "passport" in final_url.lower():
    log("❌ THẤT BẠI: TikTok chuyển hướng về trang ĐĂNG NHẬP (Login).")
    log("   👉 Nguyên nhân: Session ID hoặc Cookie TikTok trên máy này đã hết hạn!")
    log("   👉 Khắc phục: Lấy lại cookie mới từ trình duyệt và gửi cho bot.")
elif has_captcha:
    log("⚠️ BỊ CHẶN CAPTCHA: TikTok phát hiện IP Data Center và yêu cầu xác minh Captcha.")
    log("   👉 Khắc phục: Kiểm tra ảnh chụp màn hình vừa gửi về Telegram.")
elif has_file_input:
    log("✅ THÀNH CÔNG RỰC RỠ: Trình duyệt đã kết nối và tìm thấy nút Upload!")
    log("   👉 TikTok Studio hoạt động bình thường, sẵn sàng đăng video.")
else:
    log(f"⚠️ CHƯA TÌM THẤY NÚT UPLOAD: URL={final_url}, Tiêu đề='{page_title}'.")
    log("   👉 Hãy mở ảnh vừa gửi về Telegram để xem TikTok đang hiển thị gì!")
log("=" * 60)
