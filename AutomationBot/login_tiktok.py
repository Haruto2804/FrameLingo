import os
import time
import json
from playwright.sync_api import sync_playwright

def update_env(key: str, value: str):
    env_path = ".env"
    lines = []
    found = False
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    new_lines = []
    for line in lines:
        if line.strip().startswith(f"{key}=") or line.strip().startswith(f"{key} ="):
            new_lines.append(f"{key}={value}\n")
            found = True
        else:
            new_lines.append(line)
    if not found:
        new_lines.append(f"{key}={value}\n")
    with open(env_path, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

def save_tiktok_session(session_id: str) -> None:
    """Lưu session_id vào .env và đồng bộ vào tiktok_cookies.json để Playwright luôn dùng session mới nhất"""
    clean_id = session_id.strip()
    update_env("TIKTOK_SESSION_ID", clean_id)
    os.environ["TIKTOK_SESSION_ID"] = clean_id

    cookie_file = "tiktok_cookies.json"
    data = {}
    if os.path.exists(cookie_file):
        try:
            with open(cookie_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}

    cookies = data.get("cookies", [])
    names_to_update = {"sessionid", "sessionid_ss", "sid_tt"}

    # Loại bỏ các cookie mang token cũ (sid_guard, multi_sids) để không bị TikTok phát hiện mismatch
    cleaned_cookies = []
    for c in cookies:
        c_name = c.get("name", "")
        c_val = str(c.get("value", ""))
        if c_name in ("sid_guard", "multi_sids") and clean_id not in c_val:
            continue
        cleaned_cookies.append(c)

    found_names = set()
    for c in cleaned_cookies:
        if c.get("name") in names_to_update:
            c["value"] = clean_id
            found_names.add(c["name"])

    for name in ["sessionid", "sessionid_ss", "sid_tt"]:
        if name not in found_names:
            cleaned_cookies.append({
                "name": name,
                "value": clean_id,
                "domain": ".tiktok.com",
                "path": "/"
            })

    data["cookies"] = cleaned_cookies
    if "origins" not in data:
        data["origins"] = []
    with open(cookie_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def import_netscape_cookies(content: str) -> tuple[int, str]:
    """Parse Netscape format cookies text, convert to Playwright storage_state and save to tiktok_cookies.json"""
    cookies = []
    found_sid = ""
    for line in content.strip().split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) >= 7:
            domain = parts[0]
            path = parts[2]
            secure = parts[3].upper() == "TRUE"
            try:
                expires = float(parts[4])
            except Exception:
                expires = -1
            name = parts[5]
            val = parts[6]
            if name == "sessionid":
                found_sid = val
            c = {
                "name": name,
                "value": val,
                "domain": domain,
                "path": path,
                "secure": secure,
                "httpOnly": True if ("sid" in name.lower() or "token" in name.lower()) else False,
                "sameSite": "Lax"
            }
            if expires > 0:
                c["expires"] = expires
            cookies.append(c)

    if not cookies:
        raise ValueError("Không tìm thấy dòng cookie hợp lệ trong dữ liệu.")

    out = {"cookies": cookies, "origins": []}
    cookie_file = "tiktok_cookies.json"
    with open(cookie_file, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    if found_sid:
        update_env("TIKTOK_SESSION_ID", found_sid)
        os.environ["TIKTOK_SESSION_ID"] = found_sid

    return len(cookies), found_sid

def capture_tiktok_session(timeout_seconds: int = 180) -> str:
    """Mở trình duyệt, tự động bắt sessionid khi người dùng đăng nhập và lưu vào .env"""
    print("=" * 60)
    print("ĐANG KHỞI ĐỘNG TRÌNH DUYỆT ĐỂ ĐĂNG NHẬP TIKTOK...")
    print("=" * 60)

    session_id = None
    with sync_playwright() as p:
        # Mở trình duyệt có giao diện
        browser = p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"]
        )
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        page.goto("https://www.tiktok.com/login", timeout=60000)

        print("\n👉 Hãy quét mã QR hoặc nhập tài khoản để đăng nhập TikTok trên cửa sổ vừa mở.")
        print("Hệ thống đang tự động theo dõi, ngay khi bạn đăng nhập thành công sẽ tự đóng trình duyệt...")

        start_time = time.time()
        while time.time() - start_time < timeout_seconds:
            try:
                cookies = context.cookies()
                for c in cookies:
                    if c.get("name") == "sessionid" and c.get("value"):
                        session_id = c["value"]
                        break
            except Exception:
                pass

            if session_id:
                break
            time.sleep(1)

        # Lưu trạng thái storage_state để dự phòng
        if session_id:
            context.storage_state(path="tiktok_cookies.json")

        browser.close()

    if session_id:
        save_tiktok_session(session_id)
        print("\n" + "=" * 60)
        print("✅ ĐÃ TỰ ĐỘNG BẮT ĐƯỢC SESSION ID TIKTOK!")
        print(f"Giá trị: {session_id[:10]}...{session_id[-6:]}")
        print("✅ Đã lưu trực tiếp vào file .env!")
        print("=" * 60)
        return session_id
    else:
        print("\n❌ Hết thời gian chờ đăng nhập hoặc chưa đăng nhập thành công.")
        return ""

if __name__ == "__main__":
    capture_tiktok_session()

