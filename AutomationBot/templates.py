import json
import os
import re
import uuid
from typing import Optional

from runtime_paths import PROJECT_ROOT

TEMPLATES_FILE = "templates.json"

DEFAULT_PATTERN = "Tập {tap} - {hook}"

DEFAULT_TEMPLATES = {
    "drama_kich_tinh": {
        "name": "💥 Kịch tính & Kích war",
        "description": "Đẩy mâu thuẫn lên đỉnh điểm, giật gân, kích thích tranh luận 2 luồng ý kiến",
        "prompt_instruction": "Phong cách gay cấn, hồi hộp, nhấn mạnh vào các chi tiết gây sốc, xung đột drama và mâu thuẫn giữa các bên. Caption và Pinned comment phải đặt câu hỏi kích thích tranh cãi gay gắt."
    },
    "hai_cham_biem": {
        "name": "🎭 Hài hước & Châm biếm",
        "description": "Cà khịa duyên dáng, mỉa mai hài hước, ngôn ngữ Gen Z / Meme",
        "prompt_instruction": "Phong cách châm biếm, hài hước, cà khịa dí dỏm. Dùng từ ngữ thịnh hành của giới trẻ/mạng xã hội để tạo tiếng cười trào phúng về tình huống trong video."
    },
    "tom_tat_nhanh": {
        "name": "⚡ Tóm tắt nhanh & Súc tích",
        "description": "Đi thẳng vào diễn biến, ngắn gọn, súc tích, khách quan",
        "prompt_instruction": "Phong cách tóm tắt nhanh, cô đọng, khách quan, không dài dòng sáo rỗng. Nêu bật ngay nguyên nhân, diễn biến chính và kết quả của tình huống."
    },
    "giat_tit_viral": {
        "name": "🚀 Siêu giật tít & Câu view",
        "description": "Tạo sự tò mò tột độ, khiến người xem bắt buộc phải xem đến giây cuối",
        "prompt_instruction": "Phong cách giật tít tối đa, mở đầu bằng các câu khẳng định gây sốc, úp mở tình tiết bất ngờ khiến người xem không thể lướt qua."
    },
    "thu_cong": {
        "name": "✍️ Tự Viết Thủ Công (Bỏ qua AI)",
        "description": "Bỏ qua phân tích AI, lấy trực tiếp nội dung/tiêu đề bạn tự nhập để lên lịch/đăng ngay",
        "prompt_instruction": ""
    }
}

def load_data() -> dict:
    if os.path.exists(TEMPLATES_FILE):
        try:
            with open(TEMPLATES_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                if "pattern" not in d:
                    d["pattern"] = DEFAULT_PATTERN
                if "current_episode" not in d:
                    d["current_episode"] = 1
                if "templates" not in d:
                    d["templates"] = DEFAULT_TEMPLATES
                else:
                    for k, v in DEFAULT_TEMPLATES.items():
                        if k not in d["templates"]:
                            d["templates"][k] = v
                return d
        except Exception:
            pass
    data = {
        "active": "drama_kich_tinh",
        "pattern": DEFAULT_PATTERN,
        "current_episode": 1,
        "templates": DEFAULT_TEMPLATES
    }
    save_data(data)
    return data

def save_data(data: dict):
    with open(TEMPLATES_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def get_active_template_key() -> str:
    return load_data().get("active", "drama_kich_tinh")

def get_active_template() -> dict:
    data = load_data()
    key = data.get("active", "drama_kich_tinh")
    return data.get("templates", {}).get(key, DEFAULT_TEMPLATES["drama_kich_tinh"])

def set_active_template(key: str) -> bool:
    data = load_data()
    if key in data.get("templates", {}):
        data["active"] = key
        save_data(data)
        return True
    return False

def list_templates() -> dict:
    return load_data().get("templates", DEFAULT_TEMPLATES)

def get_title_pattern() -> str:
    return load_data().get("pattern", DEFAULT_PATTERN)

def set_title_pattern(raw_pattern: str) -> str:
    """Chuẩn hóa và lưu mẫu tiêu đề (ví dụ thay 'Tập ...' thành 'Tập {tap}', '...' thành '{hook}')"""
    pattern = raw_pattern.strip()
    # Tự động thay thế nếu người dùng gõ dấu ...
    if "Tập ..." in pattern:
        pattern = pattern.replace("Tập ...", "Tập {tap}")
    elif "Tập..." in pattern:
        pattern = pattern.replace("Tập...", "Tập {tap}")
    
    # Nếu còn dấu 3 chấm ở cuối thì biến thành {hook}
    if "..." in pattern and "{hook}" not in pattern:
        pattern = pattern.replace("...", "{hook}")

    data = load_data()
    data["pattern"] = pattern
    save_data(data)
    return pattern

def get_current_episode() -> int:
    return load_data().get("current_episode", 1)

def set_current_episode(ep: int):
    data = load_data()
    data["current_episode"] = ep
    save_data(data)

def increment_episode() -> int:
    data = load_data()
    ep = data.get("current_episode", 1) + 1
    data["current_episode"] = ep
    save_data(data)
    return ep

def get_active_poster() -> Optional[str]:
    # 1. Ưu tiên lấy poster riêng của Series hiện đang kích hoạt (Series Memory Vault)
    try:
        from series_manager import get_active_series, get_series_poster
        active_s = get_active_series()
        if active_s and active_s.get("id"):
            s_poster = get_series_poster(active_s["id"])
            if s_poster and os.path.isfile(s_poster):
                return s_poster
    except Exception:
        pass

    # 2. Fallback sang poster lưu trong templates.json hoặc file legacy
    data = load_data()
    path = data.get("active_poster")
    if path and os.path.exists(path):
        return path
    if os.path.exists("downloads/active_poster.jpg"):
        data["active_poster"] = "downloads/active_poster.jpg"
        save_data(data)
        return "downloads/active_poster.jpg"
    return None

def set_active_poster(poster_path: str):
    data = load_data()
    data["active_poster"] = poster_path
    save_data(data)

def remove_active_poster():
    data = load_data()
    data.pop("active_poster", None)
    save_data(data)
    if os.path.exists("downloads/active_poster.jpg"):
        try:
            os.remove("downloads/active_poster.jpg")
        except Exception:
            pass

def ensure_poster_for_video(video_path: str = None, candidate_poster: Optional[str] = None, s_id: Optional[str] = None) -> Optional[str]:
    """
    Đảm bảo LUÔN LUÔN có 1 file ảnh poster hợp lệ khi đăng lên bất kỳ nền tảng nào:
    1. Ưu tiên candidate_poster truyền vào.
    2. Ưu tiên poster riêng của Series (s_id).
    3. Ưu tiên poster của Series đang active hoặc global active_poster.
    4. Fallback tự động: Dùng ffmpeg trích xuất frame tại giây thứ 1 của video làm poster!
    """
    if candidate_poster and os.path.exists(candidate_poster):
        return os.path.abspath(candidate_poster)
    if s_id:
        try:
            from series_manager import get_series_poster
            s_p = get_series_poster(s_id)
            if s_p and os.path.exists(s_p):
                return os.path.abspath(s_p)
        except Exception:
            pass
    active_p = get_active_poster()
    if active_p and os.path.exists(active_p):
        return os.path.abspath(active_p)

    # Fallback tự động: Trích xuất frame 1s từ video để không bao giờ bị thiếu poster
    if video_path and os.path.exists(video_path):
        os.makedirs("downloads", exist_ok=True)
        out_frame = f"downloads/auto_poster_{uuid.uuid4().hex}.jpg"
        import subprocess
        try:
            subprocess.run([
                "ffmpeg", "-y", "-ss", "00:00:01", "-i", video_path,
                "-vframes", "1", "-q:v", "2", out_frame
            ], capture_output=True, check=True, timeout=15)
            if os.path.exists(out_frame):
                return os.path.abspath(out_frame)
        except Exception:
            pass
    return None

def extract_episode_from_text(text: str) -> int:
    """Tìm số tập từ caption hoặc tên file video (ví dụ: 'Tập 5', 'Tap_10.mp4', 'ep-12', '15')"""
    if not text:
        return None
    # Tìm các mẫu như: 'Tập 5', 'tap_10', 'ep-12', 'chap.3', hoặc chỉ gõ số '5'
    match = re.search(r'(?:tập|tap|ep|chap)[\s_.-]*(\d+)', text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    # Nếu tin nhắn chỉ là một con số nguyên
    if text.strip().isdigit():
        return int(text.strip())
    return None

def clean_hook_title(hook: str) -> str:
    """Chuẩn hóa câu hook tiêu đề: khử lỗi font/dấu Unicode NFD, xóa markdown, ngoặc kép, ký tự thừa."""
    import unicodedata
    import html
    if not hook:
        return ""
    text = html.unescape(str(hook))
    text = unicodedata.normalize('NFC', text)
    # Xóa markdown, backticks, ngoặc kép, dấu ngoặc nhọn, ký tự đặc biệt gây lỗi hiển thị
    text = re.sub(r'[*_`"\'“”«»{}#\[\]\\]', '', text)
    # Xóa khoảng trắng thừa
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def format_title_with_pattern(tap: int, hook: str) -> str:
    import re
    pattern = get_title_pattern()
    clean_hook = clean_hook_title(hook)
    # Loại bỏ "Tập 1", "Tập 01", "Ep 1", "Tập 1:", "Tập 1 -" nếu trong hook bị AI tạo trùng với {tap}
    clean_hook = re.sub(rf'^(tập|tap|ep|episode)\s*{tap}\s*[:\-–—\.]*\s*', '', clean_hook, flags=re.IGNORECASE)
    clean_hook = re.sub(r'^(tập|tap|ep|episode)\s*\d+\s*[:\-–—\.]*\s*', '', clean_hook, flags=re.IGNORECASE)
    clean_hook = re.sub(rf'\s*(tập|tap|ep|episode)\s*{tap}\b', '', clean_hook, flags=re.IGNORECASE)
    clean_hook = clean_hook.strip(' -:–—.')

    res = pattern
    if "{tap}" in res:
        res = res.replace("{tap}", str(tap))
    if "{hook}" in res:
        res = res.replace("{hook}", clean_hook)
    return clean_hook_title(res)

def get_channel_context() -> str:
    """Tự động đọc hồ sơ thương hiệu và toàn bộ kỹ năng biên tập từ thư mục skills/ và TIEM_TAP_HOA_DRAMA.md"""
    contexts = []
    # 1. Đọc hồ sơ thương hiệu cốt lõi
    if os.path.exists("TIEM_TAP_HOA_DRAMA.md"):
        try:
            with open("TIEM_TAP_HOA_DRAMA.md", "r", encoding="utf-8") as f:
                contexts.append(f.read().strip())
        except Exception:
            pass

    # 2. Đọc toàn bộ các file SKILL.md trong thư mục skills/
    skill_dir = PROJECT_ROOT / "skills"
    for skill_file in sorted(skill_dir.rglob("SKILL.md")):
        try:
            with open(skill_file, "r", encoding="utf-8") as f:
                contexts.append(f.read().strip())
        except Exception:
            pass

    return "\n\n---\n\n".join(contexts)


def get_channel_name() -> str:
    return os.environ.get("AUTOMATIONBOT_CHANNEL_NAME", "").strip() or "Tiệm Tạp Hóa Drama"


def build_system_prompt() -> str:
    tpl = get_active_template()
    pattern = get_title_pattern()
    channel_ctx = get_channel_context()
    context_block = f"\nHỒ SƠ THƯƠNG HIỆU & ĐỊNH HƯỚNG KÊNH:\n{channel_ctx}\n" if channel_ctx else ""
    channel = get_channel_name()
    return f"""
Bạn là biên tập viên nội dung của kênh '{channel}'.
{context_block}
Hãy xem video được gửi và phân tích nội dung theo phong cách template: {tpl['name']} ({tpl['description']}).

YÊU CẦU PHONG CÁCH KỊCH BẢN:
{tpl['prompt_instruction']}

MẪU ĐỊNH DẠNG TIÊU ĐỀ KÊNH:
Kênh đang áp dụng cấu trúc tiêu đề: '{pattern}'
Trong đó:
- '{{hook}}' là câu giật tít kịch tính ngắn gọn (dưới 35 ký tự) do bạn nghĩ ra dựa trên tình huống cao trào nhất của tập này.

LƯU Ý: Viết câu giật tít {{hook}} và caption ngắn gọn kèm hashtag phù hợp với kênh '{channel}'.

Trích xuất thành định dạng JSON chuẩn (không dùng markdown code block, chỉ trả về chuỗi JSON thuần):
{{
  "hook_3s": "Câu giật tít 3s đầu xuất hiện trên màn hình video",
  "episode_hook": "Câu giật tít ngắn gọn để điền vào phần {{hook}} của tiêu đề (dưới 35 ký tự)",
  "reels_caption": "Hashtag và câu dẫn ngắn gọn cho Facebook Reels",
  "yt_description": "Hashtag và câu dẫn ngắn gọn cho YouTube Shorts",
  "tiktok_caption": "Hashtag và câu dẫn ngắn gọn cho TikTok",
  "pinned_comment": "Bình luận ghim kích war comment"
}}
"""
