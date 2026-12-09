#!/bin/bash
set -e

echo "=========================================================="
echo "   🤖 AUTOMATION BOT - AUTO UPDATE & RESTART SCRIPT"
echo "=========================================================="

cd "$(dirname "$0")"
source ./runtime_state.sh
prepare_runtime_update
pull_code_preserving_runtime

update_venv() {
    if [ ! -x "./venv/bin/python" ]; then
        python3 -m venv venv
    fi
    ./venv/bin/python -m pip install -q -r requirements.txt
    ./venv/bin/playwright install chromium
}

# 3. Khởi động lại Bot theo thứ tự ưu tiên: PM2 -> Docker -> Venv trực tiếp
# Ưu tiên 1: PM2 (Quản lý tiến trình 24/7 chuẩn trên VPS)
if [ "$RUNTIME_DOCKER_ACTIVE" != 1 ] && command -v pm2 &> /dev/null; then
    echo "[2/3] Quản lý Bot qua PM2..."
    update_venv
    begin_runtime_start pm2
    pm2 restart automationbot --update-env 2>/dev/null || pm2 start ./venv/bin/python --name "automationbot" --max-memory-restart 800M -- bot.py
    wait_for_runtime_health
    pm2 save 2>/dev/null || true
    echo ""
    echo "[3/3] Trạng thái PM2:"
    pm2 status automationbot
    echo ""
    echo "=========================================================="
    echo "   🎉 CẬP NHẬT HOÀN TẤT! BOT ĐANG CHẠY 24/7 (PM2)."
    echo "=========================================================="
    echo "Log hoạt động mới nhất:"
    sleep 3
    pm2 logs automationbot --lines 10 --nostream 2>/dev/null || true
    exit 0
fi

# Ưu tiên 2: Docker nếu máy chủ có docker daemon
if [ -f "docker-compose.yml" ] || [ -f "docker-compose.yaml" ]; then
    DOCKER_CMD=""
    if docker compose version &>/dev/null; then
        DOCKER_CMD="docker compose"
    elif command -v docker-compose &>/dev/null; then
        DOCKER_CMD="docker-compose"
    fi

    if [ -n "$DOCKER_CMD" ]; then
        echo "[2/3] Phát hiện môi trường Docker. Đang khởi động lại container..."
        begin_runtime_start docker
        $DOCKER_CMD up -d --build --force-recreate
        wait_for_runtime_health
        echo ""
        echo "[3/3] Trạng thái Docker Container:"
        $DOCKER_CMD ps
        echo ""
        echo "=========================================================="
        echo "   🎉 CẬP NHẬT HOÀN TẤT! BOT ĐANG CHẠY 24/7 (DOCKER)."
        echo "=========================================================="
        echo "Log hoạt động mới nhất:"
        $DOCKER_CMD logs --tail=15 2>/dev/null || true
        exit 0
    fi
fi

# Ưu tiên 3: Chạy trực tiếp qua venv bằng nohup
echo "[2/3] PM2 chưa được cài. Đang khởi động Bot trực tiếp qua venv ngầm..."
update_venv
begin_runtime_start direct
nohup ./venv/bin/python bot.py >> bot.log 2>&1 &
RUNTIME_STARTED_PID=$!
wait_for_runtime_health
echo ""
echo "[3/3] Trạng thái tiến trình:"
ps aux | grep -E "python.*bot\.py" | grep -v grep || echo "⚠️ Cảnh báo: Bot chưa thể khởi động. Hãy kiểm tra bot.log!"
echo ""
echo "=========================================================="
echo "   🎉 CẬP NHẬT HOÀN TẤT! BOT ĐANG CHẠY NGẦM (VENV)."
echo "=========================================================="
tail -n 15 bot.log 2>/dev/null || true
