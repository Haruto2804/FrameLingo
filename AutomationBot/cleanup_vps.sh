#!/bin/bash
# ==============================================================================
# Script dọn dẹp dung lượng đĩa an toàn cho VPS 20GB SSD
# Chạy: bash cleanup_vps.sh
# ==============================================================================

echo "=========================================================="
echo "   🧹 BẮT ĐẦU DỌN DẸP DUNG LƯỢNG Ổ CỨNG VPS (20GB SSD)"
echo "=========================================================="

# 1. Dọn dẹp Docker build cache và dangling images cũ
if command -v docker &>/dev/null; then
    echo "[1/5] Dọn dẹp Docker build cache & dangling images..."
    docker system prune -f 2>/dev/null || true
fi

# 2. Dọn dẹp bộ nhớ đệm gói cài đặt Linux (APT)
echo "[2/5] Dọn dẹp cache gói cài đặt Linux (apt-get)..."
apt-get clean 2>/dev/null || true
apt-get autoremove -y 2>/dev/null || true

# 3. Thu nhỏ log hệ thống Ubuntu xuống tối đa 100MB
if command -v journalctl &>/dev/null; then
    echo "[3/5] Giới hạn và dọn dẹp log hệ thống (journalctl)..."
    journalctl --vacuum-size=100M 2>/dev/null || true
fi

# 4. Xóa cache tải thư viện Python (pip)
echo "[4/5] Xóa bộ nhớ đệm pip cache..."
rm -rf ~/.cache/pip 2>/dev/null || true

# 5. Media may still belong to a queued or pending post, regardless of its age.
echo "[5/5] Giu nguyen video, poster va anh bai dang trong downloads/ de bao ve queue."
echo "Chi xoa media qua chuc nang Kho/Queue cua bot sau khi kiem tra."

echo ""
echo "=========================================================="
echo "   🎉 DỌN DẸP HOÀN TẤT! DUNG LƯỢNG Ổ ĐĨA HIỆN TẠI:"
echo "=========================================================="
df -h /

