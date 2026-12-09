"""TTS Provider Engine: 3-Tier Waterfall Synthesis
Tier 1: ElevenLabs with Auto-Rotating Key Pool (10k free credit accounts)
Tier 2: Gemini Flash TTS (Free Google AI audio generation)
Tier 3: Edge-TTS (Unlimited Microsoft Azure neural voices)
"""

import os
import sys
import re
import time
import json
import threading
import subprocess
from typing import List, Optional, Dict, Any

from dotenv import load_dotenv
_config_dir = os.environ.get("HARU_CONFIG_DIR") or os.path.join(os.path.dirname(__file__), "..", "..")
load_dotenv(os.path.join(_config_dir, ".env"))
load_dotenv()

# Ensure UTF-8 output on Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')


# Popular default ElevenLabs Voice IDs (Sử dụng Premade / Configured Voices)
DEFAULT_ELEVENLABS_VOICES = {
    "female": "NIze0SMhXMGPF6MCm7q0",  # Manbo (100% Free Voice Design)
    "male": "NIze0SMhXMGPF6MCm7q0",    # Manbo (100% Free Voice Design)
}

# Exact 100% Voice Settings matching ElevenLabs API configuration
ELEVENLABS_VOICE_SETTINGS = {
    "f5q6kePPoQAjCPYG6moa": {"stability": 0.50, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True, "speed": 1.09},
    "KJmTHSk3TjHp87WObL98": {"stability": 0.50, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True, "speed": 1.00},
    "O23Cqi4uAGNdt3mzZNEx": {"stability": 0.50, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True, "speed": 1.00},
    "xeRzNgA5BGMAmllSnOuF": {"stability": 0.50, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True, "speed": 1.00},
    "0ggMuQ1r9f9jqBu50nJn": {"stability": 0.75, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True, "speed": 1.00},
    "aHC3XZOMg3HZuXVYK6hy": {"stability": 0.49, "similarity_boost": 0.73, "style": 0.0, "use_speaker_boost": True, "speed": 1.00},
    "NIze0SMhXMGPF6MCm7q0": {"stability": 0.50, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True, "speed": 1.00},
}

_ELEVENLABS_SEMAPHORE = threading.Semaphore(2)

# Full system voice catalog mapping (matching AutomationBot and backend)
SYSTEM_VOICE_MAP = {
    # Vietnamese ElevenLabs Voice IDs
    "el_giang": "f5q6kePPoQAjCPYG6moa",
    "giang": "f5q6kePPoQAjCPYG6moa",
    "el_baluc": "KJmTHSk3TjHp87WObL98",
    "baluc": "KJmTHSk3TjHp87WObL98",
    "ba_luc": "KJmTHSk3TjHp87WObL98",
    "el_trantes": "O23Cqi4uAGNdt3mzZNEx",
    "trantes": "O23Cqi4uAGNdt3mzZNEx",
    "tran_tes": "O23Cqi4uAGNdt3mzZNEx",
    "el_oanh": "xeRzNgA5BGMAmllSnOuF",
    "oanh": "xeRzNgA5BGMAmllSnOuF",
    "el_tham": "0ggMuQ1r9f9jqBu50nJn",
    "tham": "0ggMuQ1r9f9jqBu50nJn",
    "el_yuna": "aHC3XZOMg3HZuXVYK6hy",
    "yuna": "aHC3XZOMg3HZuXVYK6hy",
    # Premade / Custom ElevenLabs IDs
    "el_sarah": "EXAVITQu4vr4xnSDxMaL",
    "el_george": "JBFqnCBsd6RMkjVDRZzb",
    "el_liam": "TX3LPaxmHKxFdv7VOQHJ",
    "el_alice": "Xb7hH8MSUJpSbSDYk0k2",
    "el_charlie": "IKne3meq5aSn9XLyUdCD",
    "el_manbo": "NIze0SMhXMGPF6MCm7q0",
    "sarah": "EXAVITQu4vr4xnSDxMaL",
    "george": "JBFqnCBsd6RMkjVDRZzb",
    "liam": "TX3LPaxmHKxFdv7VOQHJ",
    "alice": "Xb7hH8MSUJpSbSDYk0k2",
    "charlie": "IKne3meq5aSn9XLyUdCD",
    "manbo": "NIze0SMhXMGPF6MCm7q0",
    # Gemini Voices
    "gemini_aoede": "Aoede",
    "gemini_kore": "Kore",
    "gemini_puck": "Puck",
    "gemini_charon": "Charon",
    "gemini_fenrir": "Fenrir",
    "aoede": "Aoede",
    "kore": "Kore",
    "puck": "Puck",
    "charon": "Charon",
    "fenrir": "Fenrir",
    # CapCut / TikTok Vietnamese Voices (ByteDance SAMI TTS)
    "capcut_hoat_ngon": "BV074_streaming",
    "capcut_tu_tin": "BV075_streaming",
    "capcut_nho_ngot_ngao": "BV421_vivn_streaming",
    "capcut_review_phim": "multi_female_richgirl_uranus_bigtts",
    "capcut_review_phim_2": "multi_female_xyf04auto_uranus_bigtts",
    "capcut_review_phim_3": "multi_female_daqi_uranus_bigtts",
    "capcut_review_phim_4": "multi_female_stokie_uranus_bigtts",
    "capcut_nam_tram": "multi_male_felipe_uranus_bigtts",
    "capcut_ban_tin": "multi_female_sisi_uranus_bigtts",
    "capcut_ban_mai": "multi_female_yangguangnv_uranus_bigtts",
    "capcut_huong": "vi_female_huong",
}


class ElevenLabsKeyPool:
    """
    Manages a pool of ElevenLabs API keys.
    Automatically rotates to the next available key when a key's 10,000 credit quota is exhausted.
    """
    _instance = None
    _lock = threading.Lock()

    def __init__(self):
        self.keys: List[str] = []
        self.exhausted_keys: set = set()
        self.current_idx: int = 0
        self.reload_keys()

    @classmethod
    def get_instance(cls) -> "ElevenLabsKeyPool":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def reload_keys(self):
        """Loads API keys from .env or elevenlabs_keys.txt file."""
        loaded = []

        # 1. From environment variable (comma or semicolon separated)
        env_keys = os.environ.get("ELEVENLABS_API_KEYS", "") or os.environ.get("ELEVENLABS_API_KEY", "")
        if env_keys:
            for k in env_keys.replace(";", ",").split(","):
                k_clean = k.strip().strip('"').strip("'")
                if k_clean and k_clean not in loaded:
                    loaded.append(k_clean)

        # 2. From elevenlabs_keys.txt in project root or current working dir
        key_files = [
            os.path.join(os.getcwd(), "elevenlabs_keys.txt"),
            os.path.join(_config_dir, "elevenlabs_keys.txt"),
            os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "backend", "elevenlabs_keys.txt")),
            os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "AutomationBot", "elevenlabs_keys.txt")),
            "/root/AutomationBot/elevenlabs_keys.txt",
            "/root/elevenlabs_keys.txt",
            os.path.expanduser("~/AutomationBot/elevenlabs_keys.txt"),
            os.path.expanduser("~/elevenlabs_keys.txt"),
        ]
        for kf in key_files:
            if os.path.isfile(kf):
                try:
                    with open(kf, "r", encoding="utf-8") as f:
                        for line in f:
                            m = re.search(r"(sk_[a-zA-Z0-9]{20,})", line)
                            if m:
                                k = m.group(1).strip()
                                if k not in loaded and "test_key" not in k:
                                    loaded.append(k)
                except Exception:
                    pass

        self.keys = loaded

    def has_available_keys(self) -> bool:
        """Returns True if there is at least one non-exhausted key."""
        available = [k for k in self.keys if k not in self.exhausted_keys]
        return len(available) > 0

    def get_active_key(self) -> Optional[str]:
        """Gets current active key. If exhausted, advances to the next non-exhausted key."""
        with self._lock:
            if not self.keys:
                return None
            # Find next non-exhausted key starting from current_idx
            total = len(self.keys)
            for offset in range(total):
                idx = (self.current_idx + offset) % total
                candidate = self.keys[idx]
                if candidate not in self.exhausted_keys:
                    self.current_idx = idx
                    return candidate
            return None

    def mark_key_exhausted(self, key: str, reason: str = ""):
        """Marks a key as exhausted (e.g. quota exceeded) and rotates to next."""
        with self._lock:
            if key in self.exhausted_keys:
                return
            self.exhausted_keys.add(key)
            masked = f"...{key[-4:]}" if len(key) > 4 else "key"
            remaining = sum(1 for k in self.keys if k not in self.exhausted_keys)
            print(
                f"[ElevenLabs Pool] Key {masked} đã hết credit ({reason}). "
                f"Tự động xoay tua sang key tiếp theo (Còn lại {remaining}/{len(self.keys)} keys)!"
            )


def synthesize_elevenlabs(text: str, voice_id: str, output_path: str) -> bool:
    """
    Synthesizes speech using ElevenLabs API with automatic Key Pool rotation.
    Returns True if synthesized successfully, False if all keys exhausted or voice invalid.
    """
    import requests
    pool = ElevenLabsKeyPool.get_instance()
    if not pool.has_available_keys():
        return False

    # Normalize voice_id: lookup alias or strip prefix
    v_key = (voice_id or "").strip().lower()
    if v_key in SYSTEM_VOICE_MAP:
        clean_voice = SYSTEM_VOICE_MAP[v_key]
    else:
        clean_voice = voice_id
        if clean_voice.startswith("el:"):
            clean_voice = clean_voice[3:]
        elif clean_voice.startswith("el_"):
            clean_voice = clean_voice[3:]
        elif clean_voice.startswith("elevenlabs:"):
            clean_voice = clean_voice[11:]
        clean_voice = SYSTEM_VOICE_MAP.get(clean_voice.lower(), clean_voice)

    if clean_voice in ("vi-VN-HoaiMyNeural", "female"):
        clean_voice = os.environ.get("ELEVENLABS_VOICE_FEMALE") or os.environ.get("ELEVENLABS_VOICE_ID") or DEFAULT_ELEVENLABS_VOICES["female"]
    elif clean_voice in ("vi-VN-NamMinhNeural", "male"):
        clean_voice = os.environ.get("ELEVENLABS_VOICE_MALE") or os.environ.get("ELEVENLABS_VOICE_ID") or DEFAULT_ELEVENLABS_VOICES["male"]
    elif not clean_voice or len(clean_voice) < 10:
        clean_voice = os.environ.get("ELEVENLABS_VOICE_ID") or DEFAULT_ELEVENLABS_VOICES["male"]

    model_id = os.environ.get("ELEVENLABS_MODEL", "eleven_turbo_v2_5")

    clean_text = text.replace("[", "").replace("]", "").replace("<", "").replace(">", "").strip()
    if not clean_text:
        clean_text = "..."

    attempts = 0
    max_attempts = max(3, len(pool.keys) * 2)

    while pool.has_available_keys() and attempts < max_attempts:
        attempts += 1
        api_key = pool.get_active_key()
        if not api_key:
            return False

        url = f"https://api.elevenlabs.io/v1/text-to-speech/{clean_voice}"
        headers = {
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg"
        }
        # Inject exact voice settings matching ElevenLabs API
        v_settings = ELEVENLABS_VOICE_SETTINGS.get(
            clean_voice,
            {
                "stability": 0.50,
                "similarity_boost": 0.75,
                "style": 0.0,
                "use_speaker_boost": True,
                "speed": 1.00
            }
        )

        payload = {
            "text": clean_text,
            "model_id": model_id,
            "voice_settings": v_settings,
            "language_code": "vi"
        }

        try:
            with _ELEVENLABS_SEMAPHORE:
                res = requests.post(url, json=payload, headers=headers, timeout=25)
            
            if res.status_code == 200 and res.content and len(res.content) > 100:
                with open(output_path, "wb") as f:
                    f.write(res.content)
                return True

            # Case A: 429 Rate limit / Concurrency spike -> backoff and retry, DO NOT exhaust the key!
            if res.status_code == 429:
                print(f"[ElevenLabs RateLimit] Concurrency/rate limit reached (HTTP 429). Đang chờ 1.5s và thử lại...")
                time.sleep(1.5)
                continue

            # Case B: 402 paid_plan_required -> Community library voice requires paid subscription (Starter+)
            if res.status_code == 402 and "paid_plan_required" in res.text.lower():
                print(f"⚠️ [ElevenLabs Error] Giọng đọc ({clean_voice}) là giọng thư viện cộng đồng, ElevenLabs yêu cầu gói trả phí (Starter $5/tháng trở lên) để gọi qua API.")
                return False

            # Case C: Actual auth or credit quota exhaustion -> mark key exhausted and rotate to next key
            if res.status_code in (401, 402) or "quota_exceeded" in res.text.lower() or "insufficient" in res.text.lower():
                pool.mark_key_exhausted(api_key, reason=f"HTTP {res.status_code}")
                continue

            # Case D: 400 or 404 (e.g. invalid voice ID / not in account library)
            if res.status_code in (400, 404):
                print(f"[ElevenLabs Error] Voice ID không hợp lệ hoặc chưa thêm vào thư viện tài khoản ({clean_voice}, HTTP {res.status_code}): {res.text[:120]}")
                return False

            print(f"[ElevenLabs Warning] API Error HTTP {res.status_code}: {res.text[:120]}")
            time.sleep(1.0)
        except Exception as e:
            print(f"[ElevenLabs Error] Request failed ({e})")
            time.sleep(1.0)

    return False


def synthesize_gemini_tts(text: str, voice_name: str, output_path: str) -> bool:
    """
    Tier 2: Synthesizes speech using Google Gemini Live / Flash TTS API (gemini-2.5-flash-preview-tts).
    Free tier with 24kHz studio PCM audio, converted to MP3.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return False

    clean_text = text.replace("[", "").replace("]", "").replace("<", "").replace(">", "").strip()
    if not clean_text:
        clean_text = "..."

    # Determine voice: Puck (male), Aoede/Kore (female), Charon/Fenrir (male deep)
    v_lower = voice_name.lower().replace("gemini:", "").replace("gemini_", "").strip()
    selected_voice = SYSTEM_VOICE_MAP.get(v_lower, SYSTEM_VOICE_MAP.get(voice_name.lower()))
    if not selected_voice or selected_voice not in ("Aoede", "Kore", "Puck", "Charon", "Fenrir"):
        gemini_voices = {"puck": "Puck", "charon": "Charon", "kore": "Kore", "fenrir": "Fenrir", "aoede": "Aoede"}
        if v_lower in gemini_voices:
            selected_voice = gemini_voices[v_lower]
        elif os.environ.get("GEMINI_TTS_VOICE"):
            selected_voice = os.environ.get("GEMINI_TTS_VOICE")
        elif any(f in v_lower for f in ("hoaimy", "female", "nu", "sarah", "alice")):
            selected_voice = "Aoede"
        else:
            selected_voice = "Puck"

    temp_pcm = output_path + ".pcm"
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key)

        tts_models = [
            "gemini-3.8-flash-lite-tts",
            "gemini-3.8-flash-tts",
            "gemini-3.1-flash-tts-preview",
            "gemini-2.5-flash-preview-tts",
        ]
        response = None
        for model_name in tts_models:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=clean_text,
                    config=types.GenerateContentConfig(
                        response_modalities=["AUDIO"],
                        speech_config=types.SpeechConfig(
                            voice_config=types.VoiceConfig(
                                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                    voice_name=selected_voice
                                )
                            )
                        )
                    )
                )
                if response and response.candidates and response.candidates[0].content.parts:
                    break
            except Exception as me:
                continue

        if not response or not response.candidates:
            return False

        parts = response.candidates[0].content.parts
        audio_parts = [p for p in parts if p.inline_data]
        if not audio_parts or not audio_parts[0].inline_data.data:
            return False

        pcm_data = audio_parts[0].inline_data.data
        with open(temp_pcm, "wb") as f:
            f.write(pcm_data)

        # Convert raw 24kHz 16-bit mono PCM to MP3 using FFmpeg
        cmd = [
            "ffmpeg", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1",
            "-i", temp_pcm,
            "-acodec", "libmp3lame", "-q:a", "2",
            output_path
        ]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if os.path.exists(temp_pcm):
            try:
                os.remove(temp_pcm)
            except Exception:
                pass

        return res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0
    except Exception as e:
        print(f"[Gemini TTS Warning] Lỗi tạo giọng Gemini ({e})")
        if os.path.exists(temp_pcm):
            try:
                os.remove(temp_pcm)
            except Exception:
                pass
        return False




def synthesize_capcut_tts(text: str, voice_name: str, output_path: str) -> bool:
    """
    Synthesizes speech using CapCut / TikTok API (ByteDance SAMI TTS).
    Free, unlimited, high-quality audio directly from TikTok CDN.
    """
    clean_text = text.replace("[", "").replace("]", "").replace("<", "").replace(">", "").strip()
    if not clean_text:
        clean_text = "..."

    v_lower = voice_name.lower().replace("capcut:", "").replace("capcut_", "").replace("tiktok:", "").replace("tiktok_", "").strip()
    # Resolve against SYSTEM_VOICE_MAP or pass raw voice id
    voice_type = SYSTEM_VOICE_MAP.get(f"capcut_{v_lower}", SYSTEM_VOICE_MAP.get(v_lower, voice_name))
    if voice_type.startswith("capcut:") or voice_type.startswith("capcut_"):
        voice_type = voice_type.replace("capcut:", "").replace("capcut_", "")

    try:
        from capcut_tts_api import CapCutClient
        client = CapCutClient(timeout=30)
        res = client.generate_speech(texts=clean_text, voice=voice_type)
        if res.get("errmsg") == "success" and res.get("data", {}).get("tasks"):
            client.download_tts_audio(res, output_path)
            return os.path.exists(output_path) and os.path.getsize(output_path) > 100
        return False
    except Exception as e:
        print(f"[CapCut TTS Error] Lỗi tạo giọng CapCut ({e})")
        return False



_VIENEU_ENGINE = None

def get_vieneu_engine():
    global _VIENEU_ENGINE
    if _VIENEU_ENGINE is None:
        try:
            from vieneu import Vieneu
            _VIENEU_ENGINE = Vieneu()
        except Exception as e:
            print(f"[VieNeu Init Warning] {e}")
    return _VIENEU_ENGINE


def synthesize_vieneu_tts(text: str, voice_name: str, output_path: str) -> bool:
    """
    Synthesizes speech using VieNeu-TTS local ONNX CPU engine (48kHz).
    100% offline, natural Vietnamese 3-region accents.
    """
    clean_text = text.replace("[", "").replace("]", "").replace("<", "").replace(">", "").strip()
    if not clean_text:
        clean_text = "..."

    v_clean = voice_name.lower().replace("vieneu:", "").replace("vieneu_", "").strip()
    v_map = {
        "hai_dang": "Hải Đăng",
        "mai_anh": "Mai Anh",
        "thien_minh": "Thiện Minh",
        "truc_ly": "Trúc Ly",
        "thuy_dung": "Thùy Dung",
        "quang_son": "Quang Sơn",
        "adam_bua": "Adam bựa",
        "thien_tam_duc": "Thiền Tâm Đức",
        "ngoc_huyen": "Ngọc Huyền",
        "ngoc_tran": "Ngọc Trân",
    }
    target_voice = v_map.get(v_clean, voice_name)

    engine = get_vieneu_engine()
    if not engine:
        return False

    temp_wav = output_path + ".wav" if not output_path.endswith(".wav") else output_path
    try:
        audio = engine.infer(clean_text, voice=target_voice)
        engine.save(audio, temp_wav)
        if os.path.exists(temp_wav) and os.path.getsize(temp_wav) > 100:
            if output_path.endswith(".mp3"):
                cmd = ["ffmpeg", "-y", "-i", temp_wav, "-acodec", "libmp3lame", "-q:a", "2", output_path]
                res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                try:
                    os.remove(temp_wav)
                except Exception:
                    pass
                return res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0
            return True
        return False
    except Exception as e:
        print(f"[VieNeu TTS Error] Lỗi tạo giọng VieNeu ({e})")
        if os.path.exists(temp_wav) and temp_wav != output_path:
            try:
                os.remove(temp_wav)
            except Exception:
                pass
        return False


def synthesize_waterfall_tts(text: str, voice_id: str, output_path: str, fallback_func=None):
    """
    4-Tier Waterfall TTS Orchestrator with Intelligent Routing:
    - Nếu chọn Edge-TTS (vi-VN-..., edge:...): phát trực tiếp qua Edge-TTS (không tốn credit).
    - Nếu chọn CapCut (capcut:..., capcut_..., tiktok:..., BV..., uranus_bigtts): phát qua CapCut API.
    - Nếu chọn Gemini (gemini:..., gemini_..., Aoede, Puck...): phát trực tiếp qua Gemini Studio TTS.
    - Nếu chọn ElevenLabs (el:..., el_..., elevenlabs:..., Voice ID): phát qua ElevenLabs Key Pool.
    - Cơ chế Fallback tự động: ElevenLabs -> Gemini TTS -> CapCut TTS -> Edge-TTS.
    """
    v_clean = (voice_id or "").strip()
    v_lower = v_clean.lower()

    # 0. Định tuyến CapCut / TikTok TTS trực tiếp
    is_capcut_explicit = (
        v_clean.startswith("capcut:") or
        v_clean.startswith("capcut_") or
        v_clean.startswith("tiktok:") or
        v_clean.startswith("tiktok_") or
        v_clean.startswith("BV") or
        "uranus_bigtts" in v_lower
    )
    if is_capcut_explicit:
        ok = synthesize_capcut_tts(text, v_clean, output_path)
        if ok and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            return
        print(f"⚠️ [CapCut Failover] Không thể tạo giọng CapCut ({v_clean}), chuyển tiếp sang Edge-TTS...")
        if fallback_func:
            fallback_voice = "vi-VN-NamMinhNeural" if any(f in v_lower for f in ("nam", "male", "tu_tin", "tram")) else "vi-VN-HoaiMyNeural"
            fallback_func(text, fallback_voice, output_path)
            return

    # 0.5. Định tuyến VieNeu-TTS trực tiếp
    is_vieneu_explicit = (
        v_clean.startswith("vieneu:") or
        v_clean.startswith("vieneu_") or
        "vieneu" in v_lower
    )
    if is_vieneu_explicit:
        ok = synthesize_vieneu_tts(text, v_clean, output_path)
        if ok and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            return
        print(f"⚠️ [VieNeu Failover] Không thể tạo giọng VieNeu ({v_clean}), chuyển tiếp sang Edge-TTS...")
        if fallback_func:
            fallback_voice = "vi-VN-NamMinhNeural" if any(f in v_lower for f in ("nam", "male", "hai_dang", "thien_minh", "adam")) else "vi-VN-HoaiMyNeural"
            fallback_func(text, fallback_voice, output_path)
            return

    # 1. Định tuyến Edge-TTS trực tiếp
    is_edge_explicit = (
        v_clean.startswith("vi-VN-") or
        v_clean.startswith("edge:") or
        "neural" in v_lower
    )
    if is_edge_explicit and fallback_func:
        edge_voice = v_clean.replace("edge:", "")
        fallback_func(text, edge_voice, output_path)
        if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            return

    # 2. Định tuyến Gemini Studio TTS trực tiếp
    is_gemini_explicit = (
        v_clean.startswith("gemini:") or
        v_clean.startswith("gemini_") or
        v_lower in ("aoede", "kore", "puck", "charon", "fenrir")
    )
    if is_gemini_explicit and os.environ.get("GEMINI_ENABLED", "true").lower() not in ("false", "0", "no"):
        ok = synthesize_gemini_tts(text, v_clean, output_path)
        if ok and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            return
        print(f"⚠️ [Gemini Failover] Không thể tạo giọng Gemini ({v_clean}), chuyển tiếp sang Edge-TTS...")
        if fallback_func:
            fallback_voice = "vi-VN-HoaiMyNeural" if any(f in v_lower for f in ("aoede", "kore", "nu", "female")) else "vi-VN-NamMinhNeural"
            fallback_func(text, fallback_voice, output_path)
            return

    # 3. Định tuyến ElevenLabs
    pool = ElevenLabsKeyPool.get_instance()
    is_eleven_explicit = (
        v_clean.startswith("el:") or
        v_clean.startswith("el_") or
        v_clean.startswith("elevenlabs:") or
        v_lower in ("sarah", "george", "liam", "alice", "charlie", "manbo", "giang", "baluc", "ba_luc", "trantes", "tran_tes", "oanh", "tham", "yuna") or
        (len(v_clean) >= 18 and not is_edge_explicit and not is_gemini_explicit)
    )
    has_eleven_keys = pool.has_available_keys()

    if has_eleven_keys and (is_eleven_explicit or os.environ.get("TTS_PROVIDER") == "elevenlabs"):
        ok = synthesize_elevenlabs(text, v_clean, output_path)
        if ok and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            return
        print(f"⚠️ [TTS Failover] ElevenLabs ({v_clean}) lỗi hoặc hết quota. Chuyển sang Tier 2 (Gemini Flash TTS)...")

    # 4. Fallback Tier 2: Gemini TTS
    if os.environ.get("GEMINI_ENABLED", "true").lower() not in ("false", "0", "no"):
        ok = synthesize_gemini_tts(text, v_clean, output_path)
        if ok and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            return
        print(f"⚠️ [TTS Failover] Gemini TTS không phản hồi. Chuyển tiếp sang Tier 3 (Edge-TTS)...")

    # 5. Fallback Tier 3: Edge-TTS (Cứu cánh an toàn cuối cùng)
    if fallback_func:
        male_keys = ("nam", "male", "charon", "puck", "fenrir", "adam", "liam", "george", "roger", "charlie", "manbo", "baluc", "trantes")
        is_male = any(k in v_lower for k in male_keys)
        edge_voice = "vi-VN-NamMinhNeural" if is_male else "vi-VN-HoaiMyNeural"
        fallback_func(text, edge_voice, output_path)

