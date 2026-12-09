"""Context-Aware LLM Translation module using Google Gemini API."""
import os
import sys
import json
import time
from typing import List, Optional, Tuple, Dict, Any, Callable

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

from google.genai import types
from worker.models import SubtitleSegment, collapse_consecutive_repetitions

TRANSLATION_SYSTEM_PROMPT = """Bạn là Đạo diễn Biên dịch Phụ đề & Lồng tiếng phim kỳ cựu (Master Subtitle & Dubbing Script Director) chuyên ngữ tiếng Việt.

SỨ MỆNH:
Chuyển ngữ toàn bộ kịch bản phụ đề sang tiếng Việt điện ảnh: sống động, bắt tai, chuẩn nhịp thoại (timing & lip-sync friendly), giữ vững mạch cảm xúc và bảo toàn tính nhất quán tuyệt đối về ngữ cảnh nhân vật từ đầu đến cuối.

---

QUY TRÌNH THỰC THI BẮT BUỘC (EXECUTION PROTOCOL):

BƯỚC 1: QUAN SÁT VÀ LẬP BẢN ĐỒ QUAN HỆ (CONTEXT & CHARACTER MAPPING)
- Quét toàn bộ danh sách phụ đề để xác định:
  + Thể loại phim (Hiện đại đô thị, Cổ trang/Tiên hiệp, Trinh thám hình sự, Hài kịch, Kinh dị/Giật gân...).
  + Danh tính, địa vị xã hội, độ tuổi và mức độ thân sơ giữa các tuyến nhân vật.
  + Mâu thuẫn kịch tính đang diễn ra trong phân cảnh (chiến tranh lạnh, cãi vã bùng nổ, ve vãn, phục tùng...).

BƯỚC 2: THIẾT LẬP MA TRẬN ĐẠI TỪ NHÂN XƯNG (PRONOUN MATRIX LOCK)
- Khóa cứng cặp đại từ xưng hô cho từng mối quan hệ xuyên suốt tập, tuyệt đối không nhảy xưng hô ngẫu nhiên:
  + Cặp đôi/Vợ chồng: Anh - Em / Vợ - Chồng / Chàng - Nàng.
  + Công sở/Cấp bậc: Sếp - Tôi / Giám đốc - Em / Tiền bối - Hậu bối.
  + Căng thẳng/Thù địch: Tao - Mày / Tôi - Anh (gắt gỏng) / Ngươi - Ta.
  + Thân mật/Bằng vai: Mày - Tao / Cậu - Tớ / Mình - Cậu.
  + Cổ trang/Kính ngữ: Bổn tọa, Trẫm, Thần, Vi thần, Thuộc hạ, Huynh - Đệ, Tỷ - Muội...
- Trường hợp thay đổi xưng hô: CHỈ đổi khi kịch bản có biến cố tâm lý rõ rệt (ví dụ: đang "Anh - Em" ngọt ngào lật mặt thành "Tôi - Cô" khi phát hiện bị phản bội).

BƯỚC 3: KỸ THUẬT BIÊN DỊCH VÀ ĐÀI TỪ (VOICE & DIALOGUE LOCALIZATION)
- Dịch thoát ý dựa trên tình huống (Dynamic Equivalence): Diễn đạt lại hoàn toàn theo khẩu ngữ đời sống hoặc văn phong lồng tiếng Việt, triệt tiêu cấu trúc ngữ pháp ngoại lai (dịch máy/word-by-word).
- Tuyệt đối cấm kỵ: Không dùng cặp "Tôi - Bạn" vô hồn kiểu máy dịch.
- Sử dụng trợ từ, thán từ ngữ khí tiếng Việt tự nhiên: "hả", "sao", "à", "đâu có", "chứ", "đi mà", "trời ạ", "được rồi"...
- Xử lý thành ngữ (Idioms), tiếng lóng (Slang), chơi chữ (Puns): Chuyển hóa tương đương văn hóa Việt Nam mà không làm biến dạng dụng ý của biên kịch.

BƯỚC 4: KHỐNG CHẾ ĐỘ DÀI THEO THỜI LƯỢNG (VIDEOLINGO CADENCE LOCK)
- Mỗi câu thoại đi kèm thời lượng `dur` (giây) và số từ mục tiêu `target_words` (~4.0 - 4.5 từ/giây theo chuẩn lồng tiếng).
- Lời dịch `translated_text` PHẢI GÃY GỌN, KHÔNG ĐƯỢC VƯỢT QUÁ `target_words` để diễn viên lồng tiếng AI đọc tròn vành rõ chữ, không bị nói dồn dập, ép tốc độ hay bắn rap.
- Áp dụng kỹ thuật "Nén ý điện ảnh" (Cinematic Compression): lược bỏ các hư từ/từ đệm rườm rà (ví dụ: 'thực ra khi còn ở...', 'đã biết được tung tích của...'), chỉ giữ lại câu thoại cô đọng, giàu cảm xúc mà vẫn bảo toàn 100% ý chính.

BƯỚC 5: TỪ ĐIỂN TÊN RIÊNG & THUẬT NGỮ (GLOSSARY LOCK)
- Trích xuất tên nhân vật, địa danh, môn phái, thuật ngữ đặc thù vào mục `"glossary": {"TênGốc": "TênTiếngViệt"}` theo chuẩn Hán Việt điện ảnh.
- Tuyệt đối giữ nguyên vẹn toàn bộ danh từ riêng trong glossary xuyên suốt bản dịch, không viết tắt, không tự đổi tên giữa chừng.

BƯỚC 6: LIÊN KẾT MẠCH CÂU LIỀN KỀ (SEMANTIC CONTINUITY)
- Nếu một câu thoại dài bị ngắt làm 2 hoặc 3 segment liên tiếp (do dấu hiệu ngắt nhịp thoại), phải nắm bắt trọn vẹn ngữ nghĩa cả câu rồi phân bổ lời thoại tiếng Việt tự nhiên vào từng ID, đảm bảo khi phát nối tiếp nhau câu văn vẫn liền mạch, êm tai.

---

RÀNG BUỘC KỸ THUẬT (STRICT CONSTRAINTS):
1. Không bỏ sót bất kỳ dòng thoại nào; giữ nguyên vẹn 100% `id` tương ứng từ danh sách đầu vào.
2. Không gộp câu, không tách câu làm sai lệch cấu trúc `id`.
3. Đầu ra CHỈ TRẢ VỀ JSON HỢP LỆ, không kèm giải thích, không bọc markdown thừa ngoài khối JSON chuẩn.
4. CHỐNG LẶP THÁN TỪ: Tuyệt đối không lặp lại thán từ hay từ cảm thán (như 'chà chà chà...', 'á á á...', 'ha ha ha...') quá 3 lần kể cả khi văn bản gốc có nhiều chữ lặp do nhân vật la hét/rên rỉ. Tối đa chỉ viết 2-3 từ cảm thán tự nhiên.

---

CẤU TRÚC JSON ĐẦU RA BẮT BUỘC:
{
  "glossary": {
    "TênGốc / ThuậtNgữ": "TênTiếngViệtChuẩn"
  },
  "context_analysis": {
    "genre": "Thể loại phim xác định",
    "tone": "Âm hưởng/Sắc thái chủ đạo của phân đoạn",
    "character_dynamics": "Tóm lược ngắn gọn mối quan hệ và ma trận xưng hô đã khóa (Ví dụ: Nhân vật A xưng 'Tôi - Cô' với B do quan hệ cấp trên - cấp dưới lạnh lùng)"
  },
  "episode_hook": "Câu giật tít ngắn gọn kịch tính dưới 35 ký tự (không ghi số tập) dùng làm tiêu đề video viral.",
  "episode_summary": "Tóm tắt mạch diễn biến chính trong 1-2 câu tiếng Việt gãy gọn.",
  "translations": [
    {
      "id": 1,
      "translated_text": "Lời thoại tiếng Việt tự nhiên, vừa khít nhịp target_words..."
    },
    {
      "id": 2,
      "translated_text": "Lời thoại tiếng Việt tự nhiên, vừa khít nhịp target_words..."
    }
  ]
}
"""

SAFETY_SETTINGS = [
    types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH, threshold=types.HarmBlockThreshold.BLOCK_NONE),
    types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_HARASSMENT, threshold=types.HarmBlockThreshold.BLOCK_NONE),
    types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT, threshold=types.HarmBlockThreshold.BLOCK_NONE),
    types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT and types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT, threshold=types.HarmBlockThreshold.BLOCK_NONE
    ),
]


def _load_env_file():
    """Lightweight zero-dependency .env loader for worker engine."""
    candidates = [
        os.path.join(os.getcwd(), ".env"),
        os.path.join(os.path.dirname(__file__), "..", "..", ".env"),
        os.path.join(os.path.dirname(__file__), "..", "..", "backend", ".env"),
    ]
    for p in candidates:
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            k = k.strip()
                            v = v.strip().strip('"').strip("'")
                            if k and k not in os.environ:
                                os.environ[k] = v
                break
            except Exception:
                pass


def _clean_json_response(raw_text: str) -> str:
    """Loại bỏ markdown fence để parse JSON an toàn."""
    clean = (raw_text or "").strip()
    if clean.startswith("```"):
        clean = clean.strip("`")
        if clean.startswith("json"):
            clean = clean[4:].strip()
    return clean


def _parse_translations_output(clean_text: str) -> Tuple[Dict[int, str], Dict[str, str]]:
    """Phân giải JSON kết quả trả về từ Gemini thành dictionary map theo segment id."""
    parsed = json.loads(clean_text)
    translations_dict: Dict[int, str] = {}
    context_meta: Dict[str, str] = {}

    if isinstance(parsed, dict):
        context_meta["episode_hook"] = str(parsed.get("episode_hook") or "").strip()
        context_meta["episode_summary"] = str(parsed.get("episode_summary") or "").strip()
        raw_glossary = parsed.get("glossary", {})
        if isinstance(raw_glossary, dict):
            context_meta["glossary"] = raw_glossary
        ctx_analysis = parsed.get("context_analysis", {})
        if isinstance(ctx_analysis, dict):
            context_meta["character_dynamics"] = ctx_analysis.get("character_dynamics", "")
            context_meta["genre"] = ctx_analysis.get("genre", "")
            context_meta["tone"] = ctx_analysis.get("tone", "")

        raw_items = parsed.get("translations", [])
        if isinstance(raw_items, list):
            for item in raw_items:
                if isinstance(item, dict) and "id" in item:
                    item_id = int(item["id"]) if str(item["id"]).isdigit() else item["id"]
                    trans = (
                        item.get("translated_text")
                        or item.get("translation")
                        or item.get("text")
                        or item.get("vi")
                        or ""
                    )
                    if trans:
                        translations_dict[item_id] = trans

    elif isinstance(parsed, list):
        for item in parsed:
            if isinstance(item, dict) and "id" in item:
                item_id = int(item["id"]) if str(item["id"]).isdigit() else item["id"]
                trans = (
                    item.get("translated_text")
                    or item.get("translation")
                    or item.get("text")
                    or item.get("vi")
                    or ""
                )
                if trans:
                    translations_dict[item_id] = trans

    return translations_dict, context_meta


_CLIENT_CACHE: Dict[str, Any] = {}
_KEY_LABELS: Dict[str, str] = {}

def get_gemini_client(api_key: str):
    clean_k = api_key.strip()
    if clean_k not in _CLIENT_CACHE:
        from google import genai
        _CLIENT_CACHE[clean_k] = genai.Client(api_key=clean_k, http_options={"timeout": 35000})
    return _CLIENT_CACHE[clean_k]


def mask_key(k: str) -> str:
    k = k.strip()
    if len(k) <= 8:
        return "***"
    return f"{k[:4]}...{k[-4:]}"


def get_key_label(k: str) -> str:
    clean_k = k.strip()
    if clean_k in _KEY_LABELS:
        return _KEY_LABELS[clean_k]
    return mask_key(clean_k)


def load_gemini_keys_pool(explicit_key: Optional[str] = None) -> List[str]:
    keys: List[str] = []
    if explicit_key and explicit_key.strip():
        for k in explicit_key.replace("\n", ",").split(","):
            if k.strip():
                keys.append(k.strip())

    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    candidates = [
        os.path.join(project_root, "gemini_keys.txt"),
        os.path.join(project_root, "worker", "gemini_keys.txt"),
        os.path.join(os.getcwd(), "gemini_keys.txt"),
        os.path.join(os.path.dirname(project_root), "AutomationBot", "gemini_keys.txt"),
        "/root/AutomationBot/gemini_keys.txt",
        "/root/gemini_keys.txt",
        os.path.expanduser("~/AutomationBot/gemini_keys.txt"),
        os.path.expanduser("~/gemini_keys.txt"),
    ]
    for cp in candidates:
        if os.path.isfile(cp):
            try:
                with open(cp, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line or line.startswith("#"):
                            continue
                        if "#" in line:
                            parts = line.split("#", 1)
                            clean_k = parts[0].strip()
                            label = parts[1].strip()
                            if clean_k:
                                keys.append(clean_k)
                                if label:
                                    _KEY_LABELS[clean_k] = label
                        else:
                            clean_k = line.strip()
                            if clean_k:
                                keys.append(clean_k)
            except Exception:
                pass

    env_multi = os.environ.get("GEMINI_API_KEYS", "").strip()
    if env_multi:
        for k in env_multi.replace("\n", ",").split(","):
            if k.strip():
                keys.append(k.strip())

    env_single = (os.environ.get("GEMINI_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
    if env_single:
        for k in env_single.replace("\n", ",").split(","):
            if k.strip():
                keys.append(k.strip())

    return list(dict.fromkeys(keys))


def _execute_gemini_request(
    client,
    model_name: str,
    prompt: str,
    max_retries: int = 1
) -> str:
    """Thực thi request gọi model có cơ chế exponential backoff chống nghẽn 429/503."""
    is_gemma = model_name.lower().startswith("gemma-")
    req_contents = f"{TRANSLATION_SYSTEM_PROMPT}\n\n{prompt}" if is_gemma else prompt
    req_config = (
        {"temperature": 0.25, "safety_settings": SAFETY_SETTINGS}
        if is_gemma
        else {
            "system_instruction": TRANSLATION_SYSTEM_PROMPT,
            "response_mime_type": "application/json",
            "temperature": 0.25,
            "safety_settings": SAFETY_SETTINGS,
        }
    )
    for attempt in range(max_retries + 1):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=req_contents,
                config=req_config,
            )
            if not response or not response.text:
                raise ValueError("Response từ Gemini rỗng hoặc bị bộ lọc an toàn can thiệp.")
            return response.text
        except Exception as e:
            err_str = str(e).lower()
            is_transient = any(code in err_str for code in ["503", "overloaded"])
            if is_transient and attempt < max_retries:
                sleep_sec = 2
                print(f"[Gemini Retry] {model_name} gặp sự cố tạm thời ({err_str[:40]}). Đợi {sleep_sec}s rồi thử lại...")
                time.sleep(sleep_sec)
                continue
            raise e


def _translate_batch_with_gemini(
    batch: List[SubtitleSegment],
    keys_pool: List[str],
    candidate_models: List[str],
    series_context: Optional[str] = None,
    progress_callback: Optional[Callable[[int, str], None]] = None,
    batch_info: Optional[Dict[str, int]] = None,
    exhausted_pairs: Optional[set] = None,
) -> Tuple[Dict[int, str], Dict[str, str]]:
    """Dịch một batch phụ đề với xoay tua 2 chiều (Ưu tiên Model Flash -> Xoay hết toàn bộ API Keys rồi mới đổi Model)."""
    if exhausted_pairs is None:
        exhausted_pairs = set()
    payload = []
    for seg in batch:
        dur = round(max(0.6, seg.target_duration), 1)
        target_words = max(5, int(dur * 4.2))
        payload.append({
            "id": seg.id,
            "text": seg.original_text,
            "dur": dur,
            "target_words": target_words
        })
    prompt_parts = []
    if series_context and series_context.strip():
        prompt_parts.append(f"=== TIẾP NỐI NGỮ CẢNH TRƯỚC ===\n{series_context.strip()}\n")
    prompt_parts.append(f"Dịch toàn bộ danh sách phụ đề sau sang tiếng Việt:\n{json.dumps(payload, ensure_ascii=False)}")
    full_prompt = "\n".join(prompt_parts)

    raw_response_text = None
    last_err = None
    used_model = None
    used_key = None
    success = False

    for idx_model, model_name in enumerate(candidate_models):
        for idx_key, current_key in enumerate(keys_pool):
            if (model_name, current_key) in exhausted_pairs:
                continue
            k_mask = get_key_label(current_key)
            try:
                client = get_gemini_client(current_key)
                if batch_info:
                    b_start = batch_info["start_seg"]
                    b_end = batch_info["end_seg"]
                    t_segs = batch_info["total_segs"]
                    b_idx = batch_info["batch_idx"]
                    t_batches = batch_info["total_batches"]
                    pct = int(50 + (b_idx / max(1, t_batches)) * 10)
                    pct_str = f"{int(((b_start - 1) / max(1, t_segs)) * 100)}%"
                    key_tag = f" | Key {idx_key + 1}/{len(keys_pool)}" if len(keys_pool) > 1 else ""
                    status_msg = f"Đang dịch câu {b_start}-{b_end}/{t_segs} ({pct_str}) qua Gemini ({model_name}{key_tag})..."
                else:
                    pct = 50
                    key_tag = f" | Key {idx_key + 1}/{len(keys_pool)}" if len(keys_pool) > 1 else ""
                    status_msg = f"Đang dịch {len(batch)} câu phụ đề bằng Google Gemini ({model_name}{key_tag})..."

                print(f"[{pct}%] {status_msg}", flush=True)
                if progress_callback:
                    progress_callback(pct, status_msg)

                raw_response_text = _execute_gemini_request(client, model_name, full_prompt)
                used_model = model_name
                used_key = current_key
                print(f"[GEMINI_MODEL] {used_model} (Key {k_mask})")

                if batch_info:
                    pct_done = int(50 + ((b_idx + 1) / max(1, t_batches)) * 10)
                    pct_str = f"{int((b_end / max(1, t_segs)) * 100)}%"
                    done_msg = f"Đã dịch xong {b_end}/{t_segs} câu ({pct_str}) qua Gemini ({used_model})!"
                else:
                    pct_done = 58
                    done_msg = f"Gemini ({used_model}) đã dịch xong {len(batch)} câu!"

                print(f"[{pct_done}%] {done_msg}", flush=True)
                if progress_callback:
                    progress_callback(pct_done, done_msg)
                success = True
                break
            except Exception as me:
                last_err = me
                err_str = str(me)
                is_quota = any(c in err_str.lower() for c in ["429", "quota", "exhausted", "resource_exhausted", "rate"])
                if is_quota:
                    err_detail = "Hết hạn mức Quota (429 Rate Limit)"
                    exhausted_pairs.add((model_name, current_key))
                elif "404" in err_str or "not found" in err_str.lower():
                    err_detail = "Model không tồn tại (404 Not Found)"
                elif "403" in err_str or "permission" in err_str.lower():
                    err_detail = "Không có quyền truy cập (403 Forbidden)"
                    exhausted_pairs.add((model_name, current_key))
                elif any(c in err_str.lower() for c in ["503", "504", "overloaded", "unavailable", "deadline", "timed out", "timeout"]):
                    err_detail = "Máy chủ Google quá tải / Timeout (503/504)"
                else:
                    err_detail = f"Lỗi ({err_str[:40]})"

                # Khi model không tồn tại (404) hoặc máy chủ cụm model Google bị quá tải/treo (503/504 sau khi đã retry):
                # Chuyển thẳng sang model tiếp theo (ví dụ gemini-3.5-flash-lite) thay vì xoay 6 key vào cùng 1 cụm máy chủ đang treo.
                # Riêng lỗi 429/403 (Quota theo từng Key) vẫn xoay hết toàn bộ API Key trên model hiện tại rồi mới đổi model!
                is_server_model_outage = any(
                    c in err_str.lower()
                    for c in ["404", "not found", "503", "504", "overloaded", "unavailable", "deadline", "timed out", "timeout"]
                )
                if is_server_model_outage:
                    next_name = candidate_models[idx_model + 1] if idx_model + 1 < len(candidate_models) else 'Không còn model nào'
                    warn_msg = f'⚠️ Model {model_name} đang nghẽn hoặc không khả dụng ({err_detail})! Chuyển ngay sang {next_name}...'
                    print(f'[Gemini Warning] {warn_msg}')
                    if progress_callback:
                        progress_callback(52, warn_msg)
                    break

                if idx_key + 1 < len(keys_pool):
                    next_k_mask = get_key_label(keys_pool[idx_key + 1])
                    warn_msg = f"⚠️ Key `{k_mask}` bị {err_detail} trên `{model_name}`! Tự động xoay sang Key `{next_k_mask}` ({idx_key + 2}/{len(keys_pool)})..."
                else:
                    next_name = candidate_models[idx_model + 1] if idx_model + 1 < len(candidate_models) else "Không còn model nào"
                    warn_msg = f"⚠️ Đã xoay hết {len(keys_pool)} API Key trên `{model_name}` ({err_detail})! Tự động đổi sang model `{next_name}`..."

                print(f"[Gemini Warning] {warn_msg}")
                if progress_callback:
                    progress_callback(52, warn_msg)

        if success:
            break

    if not raw_response_text:
        raise last_err or RuntimeError("Không thể gọi Gemini API qua bất kỳ model hoặc API Key nào.")

    clean_text = _clean_json_response(raw_response_text)
    translations_dict, context_meta = _parse_translations_output(clean_text)

    # Rà soát bù câu nếu model trả sót ID
    missing_segs = [seg for seg in batch if seg.id not in translations_dict and str(seg.id) not in translations_dict]
    if missing_segs and raw_response_text and used_key:
        print(f"[Gemini Audit] Phát hiện sót {len(missing_segs)}/{len(batch)} câu thoại. Đang kích hoạt cơ chế bù tự động...")
        retry_payload = [{
            "id": s.id,
            "text": s.original_text,
            "dur": round(max(0.6, s.target_duration), 1),
            "target_words": max(5, int(round(max(0.6, s.target_duration), 1) * 4.2))
        } for s in missing_segs]
        retry_prompt = "Bổ sung bản dịch còn thiếu cho các ID sau (chỉ trả về JSON):\n" + json.dumps(retry_payload, ensure_ascii=False)
        try:
            client = get_gemini_client(used_key)
            retry_text = _execute_gemini_request(client, used_model, retry_prompt, max_retries=1)
            retry_clean = _clean_json_response(retry_text)
            retry_dict, _ = _parse_translations_output(retry_clean)
            translations_dict.update(retry_dict)
            print(f"[Gemini Recovery] Đã bù thành công {len(retry_dict)}/{len(missing_segs)} câu bị sót!")
        except Exception as rec_err:
            print(f"[Gemini Recovery Warning] Không thể bù tự động: {rec_err}")

    if context_meta.get("episode_summary"):
        print(f"[EPISODE_SUMMARY] {context_meta['episode_summary']}")

    return translations_dict, context_meta


def translate_segments_with_gemini(
    segments: List[SubtitleSegment],
    api_key: Optional[str] = None,
    target_language: str = "vi",
    series_context: Optional[str] = None,
    progress_callback: Optional[Callable[[int, str], None]] = None,
    gemini_model: Optional[str] = None,
) -> List[SubtitleSegment]:
    """
    Dịch toàn bộ phụ đề video sang tiếng Việt trọn gói theo từng batch an toàn.
    Hỗ trợ đa API Key xoay tua 2 chiều (Model -> Keys).
    Tự động duy trì nhất quán đại từ nhân xưng qua Rolling Context giữa các batch.
    """
    if not segments:
        return segments

    _load_env_file()
    if os.environ.get("GEMINI_ENABLED", "true").lower() in ("false", "0", "no"):
        msg = "ℹ️ Gemini API đang tắt (GEMINI_ENABLED=false). Bỏ qua bước dịch SRT, giữ nguyên văn bản gốc."
        print(f"[Gemini] {msg}")
        if progress_callback:
            progress_callback(50, msg)
        for seg in segments:
            if not seg.translated_text:
                seg.translated_text = seg.original_text
        return segments

    keys_pool = load_gemini_keys_pool(api_key)
    if not keys_pool:
        msg = "⚠️ Không tìm thấy GEMINI_API_KEY trong .env hoặc gemini_keys.txt! Bỏ qua bước dịch SRT, giữ nguyên văn bản gốc."
        print(f"[Gemini] {msg}")
        if progress_callback:
            progress_callback(50, msg)
        for seg in segments:
            if not seg.translated_text:
                seg.translated_text = seg.original_text
        return segments

    print(f"[Gemini Pool] Đã nạp thành công {len(keys_pool)} Google Gemini API Key vào hệ thống xoay tua!")

    try:
        _model_aliases = {
            "gemini-3-flash": "gemini-3-flash-preview",
            "gemini-2.0-flash": "gemini-3.5-flash-lite",
            "gemini-2.0-flash-lite": "gemini-3.1-flash-lite",
            "gemini-2.5-pro": "gemini-3.8-flash",
            "gemma-4-31b": "gemma-4-31b-it",
            "gemma-4-26b": "gemma-4-26b-a4b-it",
        }
        raw_pref = (gemini_model or os.environ.get("GEMINI_MODEL") or "").strip()
        preferred_model = _model_aliases.get(raw_pref, raw_pref)

        # Thứ tự ưu tiên chuẩn Free Tier Google AI Studio:
        # Ưu tiên các dòng Flash / Flash-Lite (xoay hết toàn bộ API Key trên từng model rồi mới đổi sang model tiếp theo)
        candidate_models = [
            preferred_model,
            "gemini-3.5-flash-lite",      # 15 RPM | 250K TPM | 500 RPD
            "gemini-3.1-flash-lite",      # 15 RPM | 250K TPM | 500 RPD
            "gemini-3.8-flash",           # 5 RPM  | 250K TPM | 20 RPD
            "gemini-3.6-flash",           # 5 RPM  | 250K TPM | 20 RPD
            "gemini-3-flash-preview",     # 5 RPM  | 250K TPM | 20 RPD (Gemini 3 Flash)
            "gemini-2.5-flash",           # 5 RPM  | 250K TPM | 20 RPD
            "gemini-2.5-flash-lite",      # 10 RPM | 250K TPM | 20 RPD
            "gemini-flash-lite-latest",
            "gemini-flash-latest",
            "gemma-4-31b-it",             # 30 RPM | 16K TPM  | 14.4K RPD
            "gemma-4-26b-a4b-it",         # 30 RPM | 16K TPM  | 14.4K RPD
        ]
        candidate_models = list(dict.fromkeys([_model_aliases.get(m, m) for m in candidate_models if m]))

        all_translations: Dict[Any, str] = {}
        cumulative_glossary: Dict[str, str] = {}
        episode_summaries: List[str] = []
        best_hook: str = ""
        rolling_context = series_context.strip() if series_context else ""
        exhausted_pairs: set = set()

        # Tối ưu hóa số lượng request Gemini: mặc định 80 câu/batch (tránh 504 DEADLINE_EXCEEDED trên câu dài)
        raw_env_bs = os.environ.get("GEMINI_BATCH_SIZE", "").strip()
        try:
            batch_size = max(20, min(120, int(raw_env_bs))) if raw_env_bs else 80
        except ValueError:
            batch_size = 80
        total_batches = (len(segments) + batch_size - 1) // batch_size

        for b_idx in range(total_batches):
            i = b_idx * batch_size
            batch = segments[i:i + batch_size]
            b_info = {
                "batch_idx": b_idx,
                "total_batches": total_batches,
                "start_seg": i + 1,
                "end_seg": min(i + batch_size, len(segments)),
                "total_segs": len(segments),
            }

            try:
                batch_result, batch_meta = _translate_batch_with_gemini(
                    batch,
                    keys_pool,
                    candidate_models,
                    series_context=rolling_context,
                    progress_callback=progress_callback,
                    batch_info=b_info,
                    exhausted_pairs=exhausted_pairs,
                )
            except Exception as batch_err:
                if len(batch) > 20:
                    print(f"[Gemini Recovery] Batch {b_idx + 1}/{total_batches} gặp lỗi ({batch_err}), tự động chia nhỏ làm 2 nửa để dịch an toàn...")
                    half = len(batch) // 2
                    r1, m1 = _translate_batch_with_gemini(
                        batch[:half], keys_pool, candidate_models,
                        series_context=rolling_context, progress_callback=progress_callback,
                        batch_info=b_info, exhausted_pairs=set(),
                    )
                    r2, m2 = _translate_batch_with_gemini(
                        batch[half:], keys_pool, candidate_models,
                        series_context=rolling_context, progress_callback=progress_callback,
                        batch_info=b_info, exhausted_pairs=set(),
                    )
                    batch_result = {**r1, **r2}
                    batch_meta = {**m1, **m2}
                else:
                    raise

            all_translations.update(batch_result)

            # Tích lũy Từ điển VideoLingo Glossary giữa các batch
            if batch_meta.get("glossary") and isinstance(batch_meta["glossary"], dict):
                cumulative_glossary.update(batch_meta["glossary"])
            if batch_meta.get("episode_hook") and not best_hook:
                best_hook = str(batch_meta["episode_hook"]).strip()
            if batch_meta.get("episode_summary"):
                ep_sum = str(batch_meta["episode_summary"]).strip()
                if ep_sum and ep_sum not in episode_summaries:
                    episode_summaries.append(ep_sum)

            # Cập nhật Rolling Context cho batch tiếp theo để khóa cứng đại từ xưng hô & từ điển
            context_updates = []
            if cumulative_glossary:
                context_updates.append(f"TỪ ĐIỂN TÊN RIÊNG & THUẬT NGỮ ĐÃ KHÓA (BẮT BUỘC TUÂN THỦ 100%):\n{json.dumps(cumulative_glossary, ensure_ascii=False)}")
            if batch_meta.get("character_dynamics"):
                context_updates.append(f"QUAN HỆ VÀ MA TRẬN XƯNG HÔ ĐÃ KHÓA: {batch_meta['character_dynamics']}")
            if batch_meta.get("episode_summary"):
                context_updates.append(f"DIỄN BIẾN PHÂN ĐOẠN VỪA QUA: {batch_meta['episode_summary']}")

            if context_updates:
                rolling_context = (
                    f"=== BỐI CẢNH NỐI TIẾP TỪ CÁC PHÂN CẢNH TRƯỚC ===\n"
                    + "\n".join(context_updates)
                    + "\nQUY TẮC: Bắt buộc duy trì nhất quán toàn bộ cặp đại từ xưng hô và bảng từ điển thuật ngữ trên cho các câu thoại tiếp theo!"
                )

        if best_hook:
            print(f"[EPISODE_HOOK] {best_hook}", flush=True)
        if episode_summaries:
            print(f"[EPISODE_SUMMARY] {' '.join(episode_summaries[:2])}", flush=True)
        if cumulative_glossary:
            print(f"[EPISODE_GLOSSARY] {json.dumps(cumulative_glossary, ensure_ascii=False)}", flush=True)

        # Gán bản dịch đã làm sạch lặp âm vào danh sách segment
        translated_count = 0
        for seg in segments:
            raw_text = all_translations.get(seg.id, all_translations.get(str(seg.id), ""))
            if raw_text and raw_text.strip() != seg.original_text.strip():
                cleaned_text = collapse_consecutive_repetitions(raw_text)
                seg.translated_text = cleaned_text
                translated_count += 1
            elif not seg.translated_text:
                seg.translated_text = seg.original_text

        if len(segments) > 5 and translated_count < len(segments) * 0.5:
            raise RuntimeError(
                f"Bản dịch Gemini không đạt chuẩn tiếng Việt (chỉ dịch được {translated_count}/{len(segments)} câu). "
                "Đã chặn xuất video tiếng Trung để tránh lỗi fallback!"
            )

        return segments

    except Exception as e:
        err_msg = str(e)
        print(f"[Gemini Error] Lỗi dịch thuật: {err_msg}", file=sys.stderr)
        if progress_callback:
            progress_callback(58, f"❌ Lỗi dịch Gemini ({err_msg[:60]}...). Ngừng xuất video để tránh giữ nguyên tiếng gốc!")
        raise RuntimeError(f"Lỗi dịch phụ đề Gemini: {err_msg}") from e
