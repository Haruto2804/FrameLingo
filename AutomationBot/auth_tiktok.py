import os
import urllib.parse
import webbrowser
import base64
import hashlib
import secrets
import requests
from http.server import HTTPServer, BaseHTTPRequestHandler
from dotenv import load_dotenv

load_dotenv()

CLIENT_KEY = os.getenv("TIKTOK_CLIENT_KEY", "").strip()
CLIENT_SECRET = os.getenv("TIKTOK_CLIENT_SECRET", "").strip()
REDIRECT_URI = "http://localhost:8080/"
SCOPE = os.getenv("TIKTOK_SCOPE", "user.info.basic,video.upload")

auth_code = None

class OAuthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        global auth_code
        query = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(query)
        if "code" in params:
            auth_code = params["code"][0]
            self.send_response(200)
            self.send_header("Content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>Xác thực TikTok thành công!</h2><p>Bạn có thể đóng tab này và quay lại terminal.</p>".encode("utf-8"))
        else:
            self.send_response(400)
            self.end_headers()
            self.wfile.write("Không tìm thấy code.".encode("utf-8"))

    def log_message(self, format, *args):
        pass  # Ẩn log server không cần thiết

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

def main():
    global CLIENT_KEY, CLIENT_SECRET, auth_code
    print("=" * 65)
    print(" CÔNG CỤ XÁC THỰC TIKTOK OAUTH 2.0 (HỖ TRỢ PKCE S256)")
    print("=" * 65)

    if not CLIENT_KEY:
        CLIENT_KEY = input("Nhập TIKTOK_CLIENT_KEY: ").strip()
        update_env("TIKTOK_CLIENT_KEY", CLIENT_KEY)
    if not CLIENT_SECRET:
        CLIENT_SECRET = input("Nhập TIKTOK_CLIENT_SECRET: ").strip()
        update_env("TIKTOK_CLIENT_SECRET", CLIENT_SECRET)

    # 1. Tạo PKCE code_verifier và code_challenge chuẩn TikTok v2
    chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
    code_verifier = "".join(secrets.choice(chars) for _ in range(64))
    sha256_hash = hashlib.sha256(code_verifier.encode("utf-8")).digest()
    code_challenge = base64.urlsafe_b64encode(sha256_hash).decode("utf-8").rstrip("=")

    params = {
        "client_key": CLIENT_KEY,
        "scope": SCOPE,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "state": "automation_bot",
        "code_challenge": code_challenge,
        "code_challenge_method": "S256"
    }
    auth_url = f"https://www.tiktok.com/v2/auth/authorize/?{urllib.parse.urlencode(params)}"

    print("\n1. Đang mở trình duyệt để bạn đăng nhập và cấp quyền cho kênh TikTok...")
    print(f"Nếu trình duyệt không tự mở, hãy copy link sau vào trình duyệt:\n{auth_url}\n")
    webbrowser.open(auth_url)

    # Khởi động server chờ callback tự động
    try:
        server = HTTPServer(("localhost", 8080), OAuthHandler)
        server.timeout = 60
        print("Đang chờ xác thực từ trình duyệt (hoặc bạn có thể dán link vào bên dưới)...")
        while not auth_code:
            server.handle_request()
            if auth_code:
                break
    except Exception:
        pass

    if not auth_code:
        redirect_input = input("\n👉 Hãy copy toàn bộ URL trên thanh địa chỉ hoặc mã 'code' dán vào đây: ").strip()
        auth_code = redirect_input
        if "code=" in redirect_input:
            parsed = urllib.parse.urlparse(redirect_input)
            params_qs = urllib.parse.parse_qs(parsed.query)
            auth_code = params_qs.get("code", [redirect_input])[0]

    print("\nĐang đổi mã code lấy Refresh Token từ TikTok...")
    token_url = "https://open.tiktokapis.com/v2/oauth/token/"
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    data = {
        "client_key": CLIENT_KEY,
        "client_secret": CLIENT_SECRET,
        "code": auth_code,
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
        "code_verifier": code_verifier
    }

    res = requests.post(token_url, headers=headers, data=data).json()

    refresh_token = res.get("refresh_token") or res.get("data", {}).get("refresh_token")
    if refresh_token:
        update_env("TIKTOK_REFRESH_TOKEN", refresh_token)
        print("✅ THÀNH CÔNG! TIKTOK_REFRESH_TOKEN đã được lưu tự động vào .env")
        print("Tài khoản TikTok của bạn đã được kết nối vĩnh viễn với bot!")
    else:
        print(f"❌ Lỗi khi lấy token từ TikTok: {res}")

if __name__ == "__main__":
    main()
