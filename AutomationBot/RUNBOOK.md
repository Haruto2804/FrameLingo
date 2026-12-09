# Vận hành và phục hồi AutomationBot

Bản cài cả AutomationBot và HaruAI dùng [README ở thư mục gốc](../README.md). Runbook này dành cho bản cài riêng AutomationBot trên VPS.

## Thiết lập

1. Sao chép `.env.example` thành `.env` nếu chưa có cấu hình. Điền khóa Telegram, ID quản trị viên, Gemini và HaruAI. Chỉ bật những kênh phát hành đã cấu hình. Giữ `.env`, tệp session và cookies trong thư mục chỉ tài khoản chạy bot truy cập.
2. Trên Windows, dùng một môi trường ảo Python riêng, chạy `python -m pip install -r requirements.txt` rồi `python -m playwright install chromium` nếu dùng TikTok Studio. Khởi chạy `python bot.py` trong thư mục dự án. Cài FFmpeg nếu dùng các thao tác xử lý video cục bộ.
3. Trên VPS, dùng một trình quản lý bot. `bash start.sh` thiết lập PM2. `docker compose up -d --build` chạy bot bằng Docker. Dùng `bash update.sh` khi bot đã được thiết lập để giữ trình quản lý hiện tại.

SQLite được lưu ở `automation_bot.db` trong thư mục dự án. Bản Windows đặt trong OneDrive giữ vị trí cũ `%LOCALAPPDATA%\AutomationBot_Data\automation_bot.db`. Nếu dùng `AUTOMATIONBOT_DB_PATH`, đặt cùng đường dẫn trong môi trường bot và lệnh sao lưu. Với Docker, dùng đường dẫn tương đối nằm trong thư mục dự án đã gắn vào container. Khi cập nhật trên VPS, xuất biến này trong shell nếu đã thiết lập DB ở vị trí khác.

## Kiểm tra trước và sau cập nhật

- Cài `python -m pip install -r requirements-dev.txt` trong môi trường kiểm thử rồi chạy `python tools/test_isolated.py`. Bộ test dùng bản sao mã và dữ liệu mẫu, không dùng cấu hình hay tài khoản thật.
- Dùng `/q` để xem lịch, clip lỗi và kết quả từng kênh. Dùng `/batch_status` để kiểm tra tập lỗi và `/resume_batch` để tiếp tục. Với trạng thái đăng chưa xác nhận, kiểm tra bài trên chính nền tảng trước khi thử lại.
- `update.sh` dừng bot, chụp trạng thái vào thư mục `update.*` bên trong `~/.vps_backup/AutomationBot`, lấy mã bằng Git và khởi động lại. Có thể đặt `AUTOMATIONBOT_BACKUP_DIR` để dùng ổ sao lưu khác. Script chỉ báo thành công khi tiến trình còn chạy và bot đã báo sẵn sàng sau khi kết nối Telegram. Bản ghi `.runtime/deployment.json` chứa commit đã chạy, trình quản lý và thời điểm sẵn sàng.
- Sau cập nhật, kiểm tra `/status` và `/q`. Nếu cần thử luồng thực, dùng một clip thử và một kênh. Sau khi kiểm tra kết quả mới mở lịch cho các clip khác.

## Kiểm tra bản sao và diễn tập phục hồi

Chạy từ thư mục dự án, thay đường dẫn ví dụ bằng bản sao cần kiểm tra.

```bash
python3 runtime_ops.py backup-status
python3 runtime_ops.py verify /path/to/backup/update.example
python3 runtime_ops.py restore /path/to/backup/update.example /path/to/empty/recovery-drill
```

Lệnh `verify` đối chiếu SHA-256, kiểm tra SQLite và cho biết JSON khớp, khác hoặc thiếu so với SQLite. Khi hai bản khác nhau, đối chiếu nội dung trong thư mục diễn tập trước khi chọn bản phục hồi. Queue lấy dữ liệu từ SQLite nếu đã có mục lưu, kể cả khi queue rỗng. Lệnh `restore` chỉ chép dữ liệu vào thư mục mới hoặc rỗng và không khởi chạy bot.

Mỗi bản sao chứa SQLite, cấu hình runtime và `manifest.json` ghi danh sách đường dẫn video, ảnh và dung lượng tại thời điểm chụp. Danh sách này giúp tìm file thiếu. Sao lưu riêng `series_data/`, các nguồn clip duy nhất trong `downloads/`, và thông tin xác thực cần thiết để phục hồi máy. Các bản sao chứa trạng thái và có thể chứa cookies, nên lưu trên ổ có quyền truy cập phù hợp.

Nếu cần tự chụp trạng thái, dừng bot rồi chạy `python3 runtime_ops.py capture /path/to/new/snapshot --revision "$(git rev-parse HEAD)"`. Sau khi kiểm tra bản sao, khởi động lại bằng trình quản lý cũ.

## Khi cập nhật hoặc đăng bị lỗi

- Nếu Git pull thất bại, script khôi phục các tệp cấu hình đã chụp và khởi động lại tiến trình đang dùng trước cập nhật. Kiểm tra log trước khi chạy lại lệnh.
- Nếu bản mới không báo sẵn sàng, script dừng tiến trình vừa khởi động. Nó giữ dữ liệu phát sinh sau khởi động để tránh xóa clip mới. Xem `pm2 logs automationbot --lines 50`, `docker compose logs --tail=50` hoặc `bot.log` tùy cách chạy. Ghi lại commit từ bản sao, kiểm tra bản cũ trong một Git worktree riêng và đối chiếu trạng thái đã phát sinh trước khi chuyển bản chạy. Chỉ chép dữ liệu phục hồi vào vị trí thật sau khi đã dừng bot và chụp lại trạng thái hiện tại.
- Nếu clip chờ đăng thiếu file, bot có thể tìm lại từ Kho hoặc Telegram khi có mã series và bản sao. Nếu vẫn lỗi, phục hồi đúng file trước khi bấm thử lại. Không dùng một clip khác thay cho cùng tập.
- Khi gần hết đĩa, kiểm tra file nguồn duy nhất và bản sao trước khi dọn. Chỉ xóa bản cache clip đã đăng khi đã xác nhận có bản lưu độc lập với cùng nội dung. Dùng `python3 runtime_ops.py backup-status` trên máy chủ để kiểm tra ổ sao lưu. Nếu bot chạy trong Docker, cảnh báo định kỳ chỉ thấy thư mục sao lưu mà container có quyền truy cập.
