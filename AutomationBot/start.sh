#!/bin/bash
set -e

echo "=== 🚀 ĐANG CẬP NHẬT VÀ KHỞI ĐỘNG AUTOMATION BOT ==="
cd "$(dirname "$0")"
source ./runtime_state.sh
prepare_runtime_update pm2-only
pull_code_preserving_runtime

# 2. Đảm bảo môi trường ảo Python venv sẵn sàng
if [ ! -d "venv" ] || [ ! -f "venv/bin/pip" ]; then
    echo "--- 📦 Đang kiểm tra & tạo môi trường ảo Python (venv) ---"
    rm -rf venv 2>/dev/null || true
    
    # Tự động cài python3-venv nếu hệ thống thiếu ensurepip/venv
    apt-get update -y && apt-get install -y python3-venv python3-pip python3.14-venv python3-full 2>/dev/null || true
    
    python3 -m venv venv || python3 -m venv --without-pip venv
    if [ ! -f "venv/bin/pip" ]; then
        curl -sS https://bootstrap.pypa.io/get-pip.py | ./venv/bin/python3 2>/dev/null || true
    fi
fi

# 3. Cài đặt phiên bản dependency đã khóa
echo "--- 📚 Đang cập nhật thư viện requirements.txt ---"
./venv/bin/pip install -q -r requirements.txt

# Đảm bảo Playwright Chromium đã được cài đặt trên VPS kèm thư viện hệ thống
echo "--- 🌐 Kiểm tra & cài đặt Playwright Chromium kèm dependencies ---"
./venv/bin/playwright install --with-deps chromium 2>/dev/null || ./venv/bin/playwright install chromium 2>/dev/null || true

# 4. Kiểm tra PM2, nếu chưa có thì tự động cài đặt
if ! command -v pm2 &>/dev/null; then
    echo "--- 📦 PM2 chưa được cài đặt. Đang tiến hành cài đặt PM2 qua npm... ---"
    if ! command -v npm &>/dev/null; then
        apt-get update -y && apt-get install -y nodejs npm
    fi
    npm install -g pm2
fi

# 5. Khởi động bot bằng PM2 (tự restart nếu đang chạy, tự start nếu chưa chạy kèm giới hạn RAM)
echo "--- ⚡ Khởi động Bot bằng PM2 ---"
begin_runtime_start pm2
pm2 restart automationbot --update-env 2>/dev/null || pm2 start ./venv/bin/python --name "automationbot" --max-memory-restart 800M -- bot.py
wait_for_runtime_health

# 6. Lưu trạng thái PM2
pm2 save

echo ""
echo "=== ✅ HOÀN TẤT! BOT ĐANG CHẠY NGẦM 24/7 ==="
pm2 status automationbot
