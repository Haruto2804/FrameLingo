# FrameLingo

FrameLingo xử lý video từ Telegram hoặc qua API. HaruAI nhận diện lời thoại, dịch phụ đề, lồng tiếng và xuất MP4. AutomationBot nhận tệp hoặc URL, theo dõi tiến độ, quản lý kho theo series và lên lịch đăng tới các kênh đã cấu hình.

| Dịch vụ | Thành phần | Vai trò |
| --- | --- | --- |
| `haru-ai` | Node.js, Python, FFmpeg, SQLite | Cung cấp API và chạy worker xử lý video. |
| `automation-bot` | Pyrogram, Python, FFmpeg, Playwright | Điều khiển qua Telegram và quản lý hàng đợi đăng bài. |

## 1. Chuẩn bị

- Dùng Docker Desktop ở chế độ Linux containers trên Windows/macOS, hoặc Docker Engine với Compose v2.24 trở lên trên Linux. [Cài Docker Compose](https://docs.docker.com/compose/install/)
- Có thể bắt đầu với 4 vCPU, 8 GB RAM và 20 GB trống. Dành thêm dung lượng cho model, video nguồn và thành phẩm nếu chạy nhiều tập. Image mặc định chạy CPU.
- Lần build đầu cần tải image nền, FFmpeg, Chromium và các thư viện AI. Các lần build tiếp theo dùng lại cache Docker.
- Mở terminal ở thư mục chứa `compose.yaml` sau khi clone repo hoặc giải nén bộ mã nguồn.

```sh
git clone https://github.com/Haruto2804/FrameLingo.git
cd FrameLingo
```

## 2. Chạy thử HaruAI

```sh
docker compose up -d --build --wait haru-ai
docker compose ps
curl http://127.0.0.1:4000/api/health
```

Trên PowerShell có thể dùng `Invoke-RestMethod http://127.0.0.1:4000/api/health`. Phản hồi có `"status":"online"` khi API sẵn sàng. Các người dùng cùng máy có thể gọi API qua `127.0.0.1`, còn bot gọi qua `http://haru-ai:4000` trong mạng Compose.

Để đổi cổng máy chủ, sao chép `.env.example` ở thư mục gốc thành `.env`, sửa `HARUAI_PORT` rồi chạy lại lệnh `up`.

## 3. Chạy cả bot Telegram

Tạo các tệp cấu hình từ mẫu khi cài đặt lần đầu.

**Linux, macOS hoặc Git Bash**

```sh
cp AutomationBot/.env.example AutomationBot/.env
cp HaruAI/.env.example HaruAI/.env
```

**PowerShell**

```powershell
Copy-Item AutomationBot/.env.example AutomationBot/.env
Copy-Item HaruAI/.env.example HaruAI/.env
```

| Biến bắt buộc trong `AutomationBot/.env` | Giá trị |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Token của bot do [BotFather](https://t.me/BotFather) cấp. |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | Thông tin ứng dụng Telegram lấy từ [my.telegram.org](https://my.telegram.org/apps). |
| `ADMIN_USER_IDS` | ID người dùng Telegram dạng số. Dùng dấu phẩy giữa các ID. |

Nếu cần lấy ID, đặt tạm `ADMIN_USER_IDS=0`, khởi động bot và gửi `/start` trong chat riêng. Bot sẽ từ chối truy cập và trả về ID của bạn. Điền ID vào tệp rồi chạy lại `docker compose up -d`.

Chạy một tiến trình AutomationBot cho mỗi token để một bot duy nhất nhận yêu cầu và xử lý lịch đăng.

Để dịch và tạo nội dung bằng Gemini, điền `GEMINI_API_KEY` trong `HaruAI/.env` và `GEMINI_KEY` trong `AutomationBot/.env`. Có thể dùng cùng một key cho hai dịch vụ. `GEMINI_API_KEYS` nhận danh sách khóa phân cách bằng dấu phẩy. `GEMINI_MODEL` chọn model dịch và `AI_MODEL` chọn model tạo nội dung của bot. Đổi `AUTOMATIONBOT_CHANNEL_NAME` trong cấu hình bot để dùng tên kênh của bạn trong prompt và mẫu tiêu đề.

```sh
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps
docker compose logs --tail=80 automation-bot
```

Mở chat riêng với bot và gửi `/start`. Gửi tệp MP4 hoặc URL video bạn có quyền xử lý. Chọn chế độ phụ đề hoặc lồng tiếng, sau đó chọn model và giọng trong menu. `/status` kiểm tra kết nối HaruAI, `/q` mở hàng đợi và `/k` mở kho video.

## 4. Model, giọng đọc và đăng bài

| Tính năng | Cấu hình |
| --- | --- |
| Nhận diện giọng nói | Mẫu cấu hình dùng `WHISPER_MODEL=small` để chạy thử CPU. Có thể chọn Whisper hoặc SenseVoice trong menu bot. Worker tải model ở lần dùng đầu và lưu vào volume cache. |
| Phụ đề và dịch | Chế độ phụ đề xuất MP4 và SRT. Thiết lập Gemini cho bản dịch. Đặt `GEMINI_ENABLED=false` trong `HaruAI/.env` khi muốn giữ lời gốc. |
| Giọng đọc | Edge TTS có Hoài My và Nam Minh. Gemini TTS dùng key Gemini. Điền `ELEVENLABS_API_KEYS` nếu chọn ElevenLabs. |
| VieNeu | Đặt `HARU_VIENEU=1` trong `.env` gốc rồi chạy `docker compose up -d --build haru-ai`. Worker tải model VieNeu khi dùng lần đầu. |
| CapCut | Image HaruAI cài SDK CapCut theo commit đã ghim. Worker chuyển sang Edge TTS nếu dịch vụ giọng đang chọn gặp lỗi. [Mã nguồn SDK](https://github.com/K07VN/capcut-tts-api) |
| Facebook | Điền `FB_PAGE_ID` và `FB_PAGE_ACCESS_TOKEN` trong `AutomationBot/.env`. Trình đổi token trong bot dùng thêm `FB_APP_ID`. |
| YouTube | Điền `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` và `YOUTUBE_REFRESH_TOKEN` cho kênh của bạn. |
| TikTok | Có thể thiết lập phiên của tài khoản trong menu bot. Nếu tài khoản và ứng dụng TikTok được cấp quyền đăng qua API, cấu hình `TIKTOK_USE_API=1`, `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` và `TIKTOK_REFRESH_TOKEN`. |

Các kênh đăng bài là tùy chọn. Kết nối từng kênh trong menu bot và kiểm tra bằng một tác vụ với nội dung bạn có quyền đăng. Giữ các tệp `.env`, khóa, cookie và phiên Telegram ở máy triển khai. API hiện dùng trong phạm vi nội bộ, vì các route tác vụ và cài đặt tin cậy người gọi.

## 5. Dữ liệu, cập nhật và sao lưu

| Volume | Đường dẫn trong container | Dữ liệu |
| --- | --- | --- |
| `bot-data` | `/var/lib/automationbot` | SQLite, cấu hình, phiên Telegram, kho series và tệp tải xuống. |
| `haru-data` | `/app/backend/data` | Cơ sở dữ liệu tác vụ, danh sách giọng và cài đặt từ API. |
| `haru-media` | `/app/backend/public` | Tệp upload, MP4, SRT và kết quả theo series. |
| `haru-cache` | `/var/lib/haru` | Checkpoint, model Hugging Face và bộ nhớ đệm worker. |

Tệp `.env` của mỗi dịch vụ cấp cấu hình lúc tạo container. Cài đặt mà bot hoặc API lưu trong volume được nạp lại sau khi khởi động và có thể ghi đè cùng biến từ tệp trên máy chủ.

```sh
# Cập nhật sau khi clone repo
git pull --ff-only
docker compose up -d --build --wait

# Theo dõi hoặc dừng
docker compose logs -f haru-ai automation-bot
docker compose down
```

`docker compose down` giữ dữ liệu. Tùy chọn `--volumes` xóa các volume của dự án.

Để sao lưu, dừng hai dịch vụ bằng `docker compose stop` và tạo một thư mục riêng để ghi bản sao. Ví dụ dưới đây giả sử thư mục `backup` đã tồn tại.

```sh
docker compose cp automation-bot:/var/lib/automationbot ./backup/bot
docker compose cp haru-ai:/app/backend/data ./backup/haru-data
docker compose cp haru-ai:/app/backend/public ./backup/haru-media
docker compose cp haru-ai:/var/lib/haru ./backup/haru-cache
docker compose up -d
```

Bản sao có thể chứa thông tin đăng nhập và video riêng tư. Lưu cùng bản sao cấu hình máy triển khai ở nơi giới hạn truy cập. Bản cài mới bắt đầu với volume trống. Nếu chuyển từ bản cài trực tiếp hoặc VPS cũ, sao lưu trước và kiểm tra các đường dẫn tuyệt đối của tác vụ hoặc video trước khi nhập dữ liệu. [Runbook AutomationBot](AutomationBot/RUNBOOK.md)

## 6. Xử lý sự cố

| Hiện tượng | Cách kiểm tra |
| --- | --- |
| Docker báo chưa kết nối engine | Mở Docker Desktop hoặc kiểm tra dịch vụ Docker trên máy Linux, rồi chạy `docker info`. |
| Máy hết RAM lúc build | Build từng image bằng `docker compose build haru-ai` rồi `docker compose build automation-bot`. Sau đó chạy `docker compose up -d --wait`. |
| Cổng 4000 đã được dùng | Đổi `HARUAI_PORT` trong `.env` gốc, rồi chạy lại `docker compose up -d`. |
| Bot khởi động lại liên tục | Xem `docker compose logs --tail=100 automation-bot`. Kiểm tra token, API ID, API hash và danh sách ID admin. |
| Bot báo HaruAI đang offline | Chạy `docker compose ps` và `docker compose logs --tail=100 haru-ai`. Chờ API báo `healthy`. |
| Lần nhận diện đầu mất nhiều thời gian | Xem log HaruAI để theo dõi tải model. Thử Whisper `small` và một video ngắn trước. |
| Bản dịch hoặc giọng bị lỗi | Kiểm tra key, model, hạn mức và kết nối tới nhà cung cấp. Chọn phụ đề hoặc thử giọng Edge trong menu để kiểm tra từng bước. |
| Đổi cấu hình qua `.env` chưa có hiệu lực | Chạy `docker compose up -d --force-recreate`. Kiểm tra giá trị đã lưu từ menu nếu biến này cũng tồn tại trong volume. |

## 7. Đưa mã nguồn lên GitHub

Từ workspace phát triển, tạo bản ZIP để đăng.

```sh
python scripts/export_github.py FrameLingo-GitHub.zip
```

Gói ZIP chứa mã nguồn, mẫu cấu hình, Dockerfile, Compose và workflow kiểm tra. Để đưa bản ZIP lên một repo khác, giải nén rồi mở thư mục `FrameLingo` bên trong.

```sh
git init -b main
git add .
git commit -m "Add Docker deployment for FrameLingo"
git remote add origin https://github.com/TAI_KHOAN/TEN_REPO.git
git push -u origin main
```

Người khác có thể clone repo vừa tạo rồi làm theo mục 2 hoặc 3. Workflow GitHub Actions build hai image, kiểm tra kết nối bot → HaruAI, kết xuất một video thử và mở Chromium headless. Các bước đó dùng dữ liệu tổng hợp và chạy được với cấu hình mẫu trống.

Giấy phép các bộ font đi kèm nằm trong thư mục `fonts/licenses` tương ứng. Chủ dự án chọn giấy phép cho phần mã nguồn khi công bố repo.
