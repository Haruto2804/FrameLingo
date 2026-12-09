"""
Unit test kiểm chứng tính năng Quản lý Poster độc lập theo từng Series
và khả năng tự phục hồi dữ liệu 100% sau khi VPS reload / git pull.
"""
import os
import shutil
import tempfile
import pytest

from series_manager import (
    load_series_vault,
    save_series_vault,
    create_series,
    set_active_series,
    get_active_series,
    get_series_poster,
    set_series_poster,
    delete_series_poster,
    format_series_dashboard as format_vault_dashboard,
    SERIES_DATA_DIR,
    VAULT_FILE
)
from templates import get_active_poster
from bot import format_series_dashboard, build_series_vault_markup


def test_series_poster_isolation_and_switching():
    """Kiểm tra poster được lưu riêng cho từng series và tự động đổi khi chuyển series."""
    # Tạo 2 series thử nghiệm
    s1 = create_series("test_drama_a", "Phim Drama Cung Đấu")
    s2 = create_series("test_drama_b", "Phim Ngắn Hài Hước")

    # Tạo 2 file ảnh poster giả lập
    tmp_dir = tempfile.mkdtemp(prefix="test_posters_")
    try:
        img_a = os.path.join(tmp_dir, "raw_poster_a.jpg")
        img_b = os.path.join(tmp_dir, "raw_poster_b.png")
        with open(img_a, "wb") as f:
            f.write(b"FAKE_JPEG_A_DATA_12345")
        with open(img_b, "wb") as f:
            f.write(b"FAKE_PNG_B_DATA_67890")

        # 1. Lưu poster cho series test_drama_a
        saved_a = set_series_poster("test_drama_a", img_a)
        assert os.path.isfile(saved_a)
        assert "poster_test_drama_a.jpg" in os.path.basename(saved_a)
        assert os.path.dirname(saved_a) == os.path.abspath(os.path.join(SERIES_DATA_DIR, "test_drama_a"))

        # 2. Lưu poster cho series test_drama_b
        saved_b = set_series_poster("test_drama_b", img_b)
        assert os.path.isfile(saved_b)
        assert "poster_test_drama_b.png" in os.path.basename(saved_b)
        assert os.path.dirname(saved_b) == os.path.abspath(os.path.join(SERIES_DATA_DIR, "test_drama_b"))

        # 3. Kích hoạt series test_drama_a -> get_active_poster() phải trả về poster A
        set_active_series("test_drama_a")
        assert get_active_series()["id"] == "test_drama_a"
        active_p = get_active_poster()
        assert active_p is not None
        assert os.path.abspath(active_p) == os.path.abspath(saved_a)

        # 4. Đổi sang series test_drama_b -> get_active_poster() phải chuyển sang poster B
        set_active_series("test_drama_b")
        assert get_active_series()["id"] == "test_drama_b"
        active_p_b = get_active_poster()
        assert active_p_b is not None
        assert os.path.abspath(active_p_b) == os.path.abspath(saved_b)

        # 5. Đổi ngược lại test_drama_a -> poster A vẫn còn nguyên vẹn!
        set_active_series("test_drama_a")
        active_p_a_again = get_active_poster()
        assert os.path.abspath(active_p_a_again) == os.path.abspath(saved_a)
        with open(active_p_a_again, "rb") as f:
            assert f.read() == b"FAKE_JPEG_A_DATA_12345"

    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        # Dọn dẹp series test
        delete_series_poster("test_drama_a")
        delete_series_poster("test_drama_b")
        shutil.rmtree(os.path.join(SERIES_DATA_DIR, "test_drama_a"), ignore_errors=True)
        shutil.rmtree(os.path.join(SERIES_DATA_DIR, "test_drama_b"), ignore_errors=True)
        v = load_series_vault()
        v.get("series", {}).pop("test_drama_a", None)
        v.get("series", {}).pop("test_drama_b", None)
        save_series_vault(v)


def test_vps_reload_auto_recovery_from_series_data():
    """Kiểm tra khi series_vault.json bị xóa hoặc ghi đè, hệ thống tự phục hồi 100% từ series_data/."""
    test_id = "test_persistence_series"
    test_s_dir = os.path.join(SERIES_DATA_DIR, test_id)
    os.makedirs(test_s_dir, exist_ok=True)

    # Giả lập thư mục series tồn tại trên đĩa với info.json và poster
    test_poster_path = os.path.join(test_s_dir, f"poster_{test_id}.jpg")
    with open(test_poster_path, "wb") as f:
        f.write(b"POSTER_SURVIVED_RELOAD")

    info_path = os.path.join(test_s_dir, "info.json")
    with open(info_path, "w", encoding="utf-8") as f:
        f.write('{"id": "test_persistence_series", "name": "Series Phục Hồi Thần Tốc", "poster_path": ""}')

    # Giả lập xóa series khỏi vault (hoặc series_vault.json bị git checkout đè)
    vault = load_series_vault()
    if test_id in vault.get("series", {}):
        del vault["series"][test_id]
        save_series_vault(vault)

    # Gọi load_series_vault() -> phải tự động quét series_data/ và khôi phục series + poster
    restored_vault = load_series_vault()
    assert test_id in restored_vault.get("series", {})
    restored_series = restored_vault["series"][test_id]
    assert restored_series["name"] == "Series Phục Hồi Thần Tốc"
    # Poster phải được tự động phát hiện
    assert restored_series.get("poster_path") is not None
    assert os.path.isfile(restored_series["poster_path"])

    # Dọn dẹp
    shutil.rmtree(test_s_dir, ignore_errors=True)
    restored_vault["series"].pop(test_id, None)
    save_series_vault(restored_vault)


def test_ui_dashboards_contain_view_poster_buttons():
    """Kiểm tra giao diện Dashboard có đầy đủ nút Xem Poster và Cập nhật Poster."""
    # 1. Main series dashboard
    txt, markup = format_series_dashboard()
    assert "BẢNG QUẢN LÝ SERIES DRAMA" in txt
    assert "Poster bìa đại diện:" in txt
    
    # Kiểm tra callback data trong markup
    all_callbacks = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    assert "series_view_poster" in all_callbacks
    assert "series_edit_poster" in all_callbacks
    assert "series_remove_poster" in all_callbacks

    # 2. Series Vault Detail markup
    detail_markup = build_series_vault_markup("default")
    detail_callbacks = [btn.callback_data for row in detail_markup.inline_keyboard for btn in row]
    assert "smem_view_poster_default" in detail_callbacks
    assert "smem_edit_poster_default" in detail_callbacks
    assert "smem_del_poster_default" in detail_callbacks

