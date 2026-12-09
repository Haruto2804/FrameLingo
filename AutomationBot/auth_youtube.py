import os
import urllib.parse
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
import requests
from dotenv import load_dotenv

load_dotenv()

CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
REDIRECT_URI = "http://localhost:8080"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"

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
            self.wfile.write("<h2>Xác thực YouTube thành công!</h2><p>Bạn có thể đóng tab này và quay lại terminal.</p>".encode("utf-8"))
        else:
            self.send_response(400)
            self.end_headers()
            self.wfile.write("Không tìm thấy code xác thực.".encode("utf-8"))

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
    global CLIENT_ID, CLIENT_SECRET
    print("=" * 60)
    print(" CÔNG CỤ XÁC THỰC YOUTUBE OAUTH 2.0 (LẤY REFRESH TOKEN)")
    print("=" * 60)
    
    if not CLIENT_ID:
        CLIENT_ID = input("Nhập YOUTUBE_CLIENT_ID: ").strip()
        update_env("YOUTUBE_CLIENT_ID", CLIENT_ID)
    if not CLIENT_SECRET:
        CLIENT_SECRET = input("Nhập YOUTUBE_CLIENT_SECRET: ").strip()
        update_env("YOUTUBE_CLIENT_SECRET", CLIENT_SECRET)

    auth_url = (
        "https://accounts.google.com/o/oauth2/v2/auth?"
        + urllib.parse.urlencode({
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent"
        })
    )

    print("\nĐang mở trình duyệt để bạn đăng nhập và cấp quyền...")
    print(f"Nếu trình duyệt không tự mở, hãy truy cập link sau:\n{auth_url}\n")
    webbrowser.open(auth_url)

    server = HTTPServer(("localhost", 8080), OAuthHandler)
    print("Đang chờ xác thực từ trình duyệt (cổng 8080)...")
    while not auth_code:
        server.handle_request()

    print("\nĐang đổi mã xác thực lấy Refresh Token...")
    token_res = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "code": auth_code,
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI
    }).json()

    if "refresh_token" in token_res:
        refresh_token = token_res["refresh_token"]
        update_env("YOUTUBE_REFRESH_TOKEN", refresh_token)
        print("✅ Thành công! YOUTUBE_REFRESH_TOKEN đã được lưu tự động vào .env")
    else:
        print(f"❌ Lỗi khi lấy refresh token: {token_res}")

if __name__ == "__main__":
    main()

