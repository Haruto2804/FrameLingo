# HaruAI

HaruAI xử lý video bằng worker Python và cung cấp API Express cho AutomationBot. Worker nhận video từ URL hoặc tệp cục bộ, nhận diện lời thoại, dịch, lồng tiếng và xuất video kèm phụ đề.

## Khởi động API

Cần Node.js có `node:sqlite`, Python và FFmpeg. Chạy các lệnh dưới đây từ thư mục HaruAI. Trên Windows có thể dùng `start_worker.bat` sau khi cài dependency.

```powershell
python -m pip install -r requirements.txt
npm --prefix backend ci
npm --prefix backend run build
npm --prefix backend start
```

Kiểm tra API ở `http://127.0.0.1:4000/api/health`. Các API tác vụ và hàng đợi nằm dưới `/api/jobs` và `/api/queue`. Kết quả được tải qua `/outputs/…` hoặc `/series/…`.

## Chạy worker trực tiếp

Sao chép `.env.example` thành `.env` để cấu hình API dịch và model nếu cần. Dùng `--help` để xem các chế độ và tham số.

```powershell
python -m worker.cli --help
python -m worker.cli --source "C:/video/input.mp4" --render-mode sub_only --out "outputs/result.mp4"
```

## Dữ liệu lưu trên máy

- `backend/public/outputs/` và `backend/public/series/` lưu video và phụ đề được API cung cấp.
- Checkpoint của worker dùng `HARU_CACHE_DIR` nếu có. Trong thư mục OneDrive trên Windows, mặc định nằm ở `%LOCALAPPDATA%/HaruAI_Cache/checkpoints`.
- Trên Windows, worker tìm DLL CUDA trong các gói NVIDIA đã cài cho Python đang chạy.
