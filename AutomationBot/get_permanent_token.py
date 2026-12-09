import os
import sys
import requests
import dotenv
from runtime_paths import RUNTIME_ENV

dotenv.load_dotenv(RUNTIME_ENV, override=True)

APP_ID = os.getenv("FB_APP_ID", "").strip()
PAGE_ID = os.getenv("FB_PAGE_ID", "").strip()

def get_permanent_page_token(app_secret: str, user_token: str, app_id: str = APP_ID, page_id: str = PAGE_ID):
    if not (app_id and page_id):
        print("Cần cấu hình FB_APP_ID và FB_PAGE_ID trong AutomationBot/.env.")
        return None

    print("=" * 60)
    print("🚀 BẮT ĐẦU TẠO FACEBOOK PAGE ACCESS TOKEN VĨNH VIỄN (NEVER EXPIRES)")
    print("=" * 60)

    app_secret = app_secret.strip()
    user_token = user_token.strip()
    if user_token.startswith("EEAA"):
        user_token = user_token[1:]

    # Bước 1: Đổi Short-Lived User Token sang Long-Lived User Token (60 ngày)
    print("\n[1/3] Đang gửi yêu cầu nâng cấp sang Long-Lived Token (60 ngày)...")
    exchange_url = "https://graph.facebook.com/v21.0/oauth/access_token"
    params = {
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": user_token
    }
    
    res = requests.get(exchange_url, params=params, timeout=15).json()
    if "error" in res:
        print(f"❌ Lỗi khi đổi Long-Lived Token: {res['error'].get('message', res['error'])}")
        return None

    long_lived_user_token = res.get("access_token")
    expires_in = res.get("expires_in", 0)
    print(f"✅ Đã nhận Long-Lived User Token thành công (Hạn: {expires_in // 86400} ngày)!")

    # Bước 2: Dùng Long-Lived User Token để lấy Page Access Token vĩnh viễn từ /me/accounts
    print(f"\n[2/3] Đang truy vấn danh sách Trang (/me/accounts) để tìm Page ID {page_id}...")
    accounts_url = f"https://graph.facebook.com/v21.0/me/accounts?access_token={long_lived_user_token}"
    acc_res = requests.get(accounts_url, timeout=15).json()

    if "error" in acc_res:
        print(f"❌ Lỗi khi lấy danh sách Trang: {acc_res['error'].get('message', acc_res['error'])}")
        return None

    pages = acc_res.get("data", [])
    target_page = None
    for p in pages:
        if str(p.get("id")) == str(page_id):
            target_page = p
            break

    if not target_page:
        print(f"⚠️ Không tìm thấy Page ID {page_id} trong tài khoản của bạn.")
        print(f"Các trang bạn đang quản trị: {[p.get('name') + ' (' + str(p.get('id')) + ')' for p in pages]}")
        return None

    permanent_page_token = target_page.get("access_token")
    page_name = target_page.get("name")
    print(f"✅ Đã tìm thấy trang: '{page_name}' (ID: {page_id})!")

    # Bước 3: Kiểm tra tính vĩnh viễn qua debug_token
    print("\n[3/3] Đang xác thực thời hạn token qua debug_token...")
    deb_res = requests.get(
        f"https://graph.facebook.com/debug_token?input_token={permanent_page_token}&access_token={permanent_page_token}",
        timeout=15
    ).json()

    exp_ts = deb_res.get("data", {}).get("expires_at", -1)
    if exp_ts == 0:
        print("🎉 XÁC NHẬN: Token này là VĨNH VIỄN (Never Expires / expires_at = 0)!")
    else:
        print(f"ℹ️ Thời hạn token: {exp_ts}")

    # Bước 4: Lưu vào .env
    from bot import save_fb_token_to_env
    save_fb_token_to_env(permanent_page_token)
    print("\n" + "=" * 60)
    print("✅ ĐÃ TỰ ĐỘNG CẬP NHẬT VÀ LƯU VÀO FILE .env!")
    print("=" * 60)
    return permanent_page_token

if __name__ == "__main__":
    if len(sys.argv) >= 3:
        secret = sys.argv[1]
        token = sys.argv[2]
        get_permanent_page_token(secret, token)
    else:
        print("💡 Cú pháp: python get_permanent_token.py <APP_SECRET> <USER_ACCESS_TOKEN>")
        print("Hoặc nhập trực tiếp bên dưới:")
        sec = input("Nhập FB App Secret: ").strip()
        tok = input("Nhập FB User Access Token: ").strip()
        if sec and tok:
            get_permanent_page_token(sec, tok)

