"""
Test suite for Series Initial Overview & Glossary Injection (Nạp thông tin ban đầu trước khi dịch).
Verifies:
1. `import_series_profile`: Parses overview, glossary terms, and characters in one single text block.
2. `get_series_context_for_prompt`: Asserts both general overview and strict glossary are compiled into AI prompt.
3. Telegram UI markups include the quick import button.
"""

import os
import sys
import tempfile
import time

if sys.stdout.encoding != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if BOT_DIR not in sys.path:
    sys.path.insert(0, BOT_DIR)

from series_manager import (
    create_series,
    get_series,
    delete_series,
    import_series_profile,
    get_series_context_for_prompt,
    get_series_character_data,
    format_characters_dashboard,
)
from bot import (
    build_characters_markup,
    build_series_vault_markup,
)


def test_quick_profile_import_and_prompt_generation():
    test_sid = "test_series_dau_pha"
    create_series(test_sid, "Đấu Phá Thương Khung")

    raw_input = """
Tổng quan: Thế giới Đấu Khí Đại Lục. Tiêu Viêm bị Nạp Lan Yên Nhiên từ hôn, quyết tâm khổ luyện tu vi đạt tới Đấu Thánh.
Tên riêng:
萧炎 = Tiêu Viêm
药老 = Dược Lão
纳兰嫣然 -> Nạp Lan Yên Nhiên
云岚宗 = Vân Lam Tông
青莲地心火 = Thanh Liên Địa Tâm Hỏa
Nhân vật:
Tiêu Viêm | Thiếu chủ Tiêu gia | Ta | Nàng/Huynh
Dược Lão | Linh hồn sư phụ | Vi sư | Đồ nhi
"""

    res = import_series_profile(test_sid, raw_input)
    assert res["success"] is True
    assert res["overview_updated"] is True
    assert res["glossary_count"] == 5
    assert res["characters_count"] == 2

    # Kiểm tra dữ liệu được lưu
    cdata = get_series_character_data(test_sid)
    gloss = cdata.get("glossary", {})
    assert gloss.get("萧炎") == "Tiêu Viêm"
    assert gloss.get("药老") == "Dược Lão"
    assert gloss.get("云岚宗") == "Vân Lam Tông"
    assert gloss.get("纳兰嫣然") == "Nạp Lan Yên Nhiên"
    assert gloss.get("青莲地心火") == "Thanh Liên Địa Tâm Hỏa"

    chars = cdata.get("characters", [])
    assert len(chars) == 2
    assert chars[0]["name"] == "Tiêu Viêm"
    assert chars[0]["self_pronoun"] == "Ta"
    assert chars[1]["name"] == "Dược Lão"
    assert chars[1]["self_pronoun"] == "Vi sư"

    # Kiểm tra Prompt được sinh ra nạp cho Gemini
    prompt = get_series_context_for_prompt(test_sid, target_ep=1)
    assert "Đấu Phá Thương Khung" in prompt
    assert "[TỔNG QUAN & BỐI CẢNH PHIM]:" in prompt
    assert "Đấu Khí Đại Lục" in prompt
    assert "=== BẢNG TỪ ĐIỂN TÊN RIÊNG & QUY ƯỚC XƯNG HÔ BẮT BUỘC ===" in prompt
    assert "萧炎 -> Tiêu Viêm" in prompt
    assert "药老 -> Dược Lão" in prompt
    assert "Tiêu Viêm (Thiếu chủ Tiêu gia)" in prompt
    assert "Dược Lão (Linh hồn sư phụ)" in prompt
    assert "Tuyệt đối không tự ý đổi xưng hô" in prompt

    # Dọn dẹp series test
    delete_series(test_sid)
    print("✅ test_quick_profile_import_and_prompt_generation PASSED!")


def test_ui_markups_include_quick_import():
    # Kiểm tra bàn phím Characters
    c_markup = build_characters_markup("demo_series")
    btn_callbacks = [b.callback_data for row in c_markup.inline_keyboard for b in row]
    assert "smem_quickimport_demo_series" in btn_callbacks

    # Kiểm tra bàn phím Vault Detail
    v_markup = build_series_vault_markup("demo_series")
    v_callbacks = [b.callback_data for row in v_markup.inline_keyboard for b in row]
    assert "smem_quickimport_demo_series" in v_callbacks

    print("✅ test_ui_markups_include_quick_import PASSED!")


if __name__ == "__main__":
    test_quick_profile_import_and_prompt_generation()
    test_ui_markups_include_quick_import()
    print("🎉 ALL GLOSSARY INJECTION TESTS PASSED (2/2)!")

