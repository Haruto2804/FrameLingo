"""Speech-to-Text module using faster-whisper with CUDA acceleration and CPU fallback."""
import os
import sys

# Ensure UTF-8 output on Windows to prevent UnicodeEncodeError crashes
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

# Prevent OpenMP thread contention deadlocks on Windows
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

# Support HuggingFace Mirror in regions where huggingface.co has connection issues
if "HF_ENDPOINT" not in os.environ:
    os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

from typing import List, Optional, Callable
from faster_whisper import WhisperModel
from worker.models import SubtitleSegment, collapse_consecutive_repetitions


def _setup_cuda_dll_paths():
    """Finds and registers NVIDIA CUDA/cuBLAS runtime DLLs on Windows into PATH and DLL search paths."""
    if sys.platform != "win32":
        return
    try:
        import site
        search_roots = list(sys.path)
        if hasattr(site, "getsitepackages"):
            try:
                search_roots.extend(site.getsitepackages())
            except Exception:
                pass
        if hasattr(site, "getusersitepackages"):
            try:
                search_roots.append(site.getusersitepackages())
            except Exception:
                pass

        added_bins = []
        for p in search_roots:
            if not p or not os.path.isdir(p):
                continue
            nvidia_dir = os.path.join(p, "nvidia")
            if os.path.isdir(nvidia_dir):
                for sub in ("cublas", "cudnn", "cuda_nvrtc", "cuda_runtime"):
                    bin_dir = os.path.join(nvidia_dir, sub, "bin")
                    if os.path.isdir(bin_dir):
                        added_bins.append(bin_dir)
                        if hasattr(os, "add_dll_directory"):
                            try:
                                os.add_dll_directory(bin_dir)
                            except Exception:
                                pass
            ct_dir = os.path.join(p, "ctranslate2")
            if os.path.isdir(ct_dir):
                added_bins.append(ct_dir)
                if hasattr(os, "add_dll_directory"):
                    try:
                        os.add_dll_directory(ct_dir)
                    except Exception:
                        pass

        if added_bins:
            os.environ["PATH"] = ";".join(added_bins) + ";" + os.environ.get("PATH", "")
    except Exception:
        pass


# Run setup immediately at import
_setup_cuda_dll_paths()


def _join_words(word_objs) -> str:
    """Helper to join Whisper Word objects preserving correct spacing for both Latin and Asian scripts."""
    parts = [w.word for w in word_objs if w.word]
    if not parts:
        return ""
    joined = "".join(parts).strip()
    if " " not in joined and len(parts) > 1 and any(p.strip().isascii() for p in parts):
        joined = " ".join(p.strip() for p in parts)
    return joined


def _refine_whisper_segments(generator) -> List[SubtitleSegment]:
    """
    Refines raw Whisper generator chunks into tight, naturally timed subtitle segments.
    Preserves 100% of Whisper's true acoustic start and end timestamps so words are never cut off.
    Only splits on long internal pauses (>1.5s) if word timestamps are present.
    """
    raw_chunks = []

    for seg in generator:
        text = collapse_consecutive_repetitions(seg.text.strip())
        if not text:
            continue

        s_start = max(0.0, round(seg.start, 2))
        s_end = max(s_start + 0.8, round(seg.end, 2))

        words = [w for w in (seg.words or []) if w.word.strip()]
        if not words:
            raw_chunks.append({
                "start": s_start,
                "end": s_end,
                "text": text
            })
            continue

        # Check if there is any long internal pause inside the segment (>1.5s)
        has_internal_split = any(
            (words[idx].start - words[idx - 1].end) > 1.5
            for idx in range(1, len(words))
        )

        if not has_internal_split:
            # Respect true acoustic boundaries of Whisper, never truncate words early!
            raw_chunks.append({
                "start": s_start,
                "end": s_end,
                "text": text
            })
            continue

        # If there IS an internal silence pause > 1.5s, split into distinct sub-segments
        current_chunk_words = [words[0]]
        for w in words[1:]:
            gap = w.start - current_chunk_words[-1].end
            if gap > 1.5:
                chunk_text = collapse_consecutive_repetitions(_join_words(current_chunk_words))
                if chunk_text:
                    c_start = max(0.0, round(current_chunk_words[0].start - 0.05, 2))
                    c_end = max(c_start + 0.8, round(current_chunk_words[-1].end + 0.1, 2))
                    raw_chunks.append({
                        "start": c_start,
                        "end": c_end,
                        "text": chunk_text
                    })
                current_chunk_words = [w]
            else:
                current_chunk_words.append(w)

        if current_chunk_words:
            chunk_text = collapse_consecutive_repetitions(_join_words(current_chunk_words))
            if chunk_text:
                c_start = max(0.0, round(current_chunk_words[0].start - 0.05, 2))
                c_end = max(c_start + 0.8, round(seg.end, 2))
                raw_chunks.append({
                    "start": c_start,
                    "end": c_end,
                    "text": chunk_text
                })

    # Post-process: ensure sequential non-overlapping ordering
    segs: List[SubtitleSegment] = []
    for i in range(len(raw_chunks)):
        c = raw_chunks[i]
        start = c["start"]
        end = c["end"]
        if i < len(raw_chunks) - 1:
            next_start = raw_chunks[i + 1]["start"]
            if end > next_start:
                # Only clamp end if it overlaps with the next sentence start
                end = max(start + 0.5, round(next_start - 0.03, 2))

        segs.append(
            SubtitleSegment(
                id=i + 1,
                start=round(start, 2),
                end=round(end, 2),
                original_text=c["text"]
            )
        )
    return segs


# In-memory Model Cache to eliminate redundant disk-to-VRAM loading overhead
_MODEL_CACHE: dict = {}


def _get_cached_whisper_model(model_name: str, dev: str, comp_type: str, cpu_threads: int) -> WhisperModel:
    cache_key = (model_name, dev, comp_type, cpu_threads)
    if cache_key in _MODEL_CACHE:
        return _MODEL_CACHE[cache_key]
    m = WhisperModel(
        model_name,
        device=dev,
        compute_type=comp_type,
        cpu_threads=cpu_threads,
        num_workers=1
    )
    _MODEL_CACHE[cache_key] = m
    return m


def transcribe_audio(
    audio_wav_path: str,
    model_size: str = None,
    device: str = "auto",
    language: str = None,
    progress_callback: Optional[Callable[[int, str], None]] = None
) -> List[SubtitleSegment]:
    """
    Transcribes audio using faster-whisper with word-level DTW synchronization.
    Tries CUDA first; if cublas/cudnn DLLs are missing on Windows, falls back gracefully to CPU.
    Reports fine-grained decoding progress via progress_callback.
    """
    _setup_cuda_dll_paths()
    raw_model = model_size or os.environ.get("WHISPER_MODEL", "large-v3-turbo")
    # Normalize common alias spellings for large-v3-turbo
    if raw_model.strip().lower() in ("large-turbo-v3", "large_turbo_v3", "turbo-v3", "turbo_v3", "v3-turbo"):
        selected_model = "large-v3-turbo"
    else:
        selected_model = raw_model.strip()

    def _run_transcribe(dev: str, comp_type: str, beam_size: int = 3):
        cpu_threads = max(2, min(6, (os.cpu_count() or 4) - 1)) if dev == "cpu" else 0
        cache_key = (selected_model, dev, comp_type, cpu_threads)
        is_cached = cache_key in _MODEL_CACHE

        if progress_callback:
            if is_cached:
                progress_callback(5, f"Mô hình Faster-Whisper ({dev.upper()}) đã sẵn sàng trong VRAM...")
            else:
                progress_callback(5, f"Đang nạp mô hình Faster-Whisper ({dev.upper()})...")

        m = _get_cached_whisper_model(selected_model, dev, comp_type, cpu_threads)

        if progress_callback:
            progress_callback(12, f"Mô hình ({dev.upper()}) đang giải mã âm thanh với độ chuẩn xác cao...")

        # Prompt bối cảnh chống mất chữ khi nhân vật nói nhanh hoặc BGM lấn át
        chinese_drama_prompt = (
            "这是一段普通话短剧影视对白，台词包含激烈交谈与快节奏语气词，"
            "请完整逐字识别每一句对白，保留短句与感叹词，切勿遗漏任何字词。"
        )

        # Optimized high-fidelity beam search with anti-word-drop guards & loosened VAD
        generator, info = m.transcribe(
            audio_wav_path,
            beam_size=beam_size,
            best_of=beam_size,
            temperature=[0.0, 0.2],
            repetition_penalty=1.02,
            no_repeat_ngram_size=4,
            word_timestamps=True,
            condition_on_previous_text=False,
            initial_prompt=chinese_drama_prompt if (not language or language == "zh") else None,
            no_speech_threshold=0.88,
            log_prob_threshold=-1.5,
            vad_filter=os.environ.get("WHISPER_VAD", "false").lower() in ("true", "1", "yes"),
            vad_parameters=dict(
                threshold=0.10,
                min_speech_duration_ms=20,
                min_silence_duration_ms=400,
                speech_pad_ms=500
            ) if os.environ.get("WHISPER_VAD", "false").lower() in ("true", "1", "yes") else None,
            language=language
        )
        total_sec = max(1.0, info.duration if (info and hasattr(info, "duration") and info.duration) else 60.0)

        def _wrap_generator(gen):
            for seg in gen:
                if progress_callback:
                    pct = min(96, max(15, int((seg.end / total_sec) * 100)))
                    snippet = seg.text.strip()[:24]
                    progress_callback(
                        pct,
                        f"Bóc băng ({pct}%): {round(seg.end, 1)}s/{round(total_sec, 1)}s - '{snippet}'"
                    )
                yield seg

        segs = _refine_whisper_segments(_wrap_generator(generator))

        # If VAD filter dropped everything (e.g. vocal music or heavy BGM),
        # fall back to transcribe without VAD filter to ensure dialogue isn't lost.
        if not segs:
            print("[Whisper] VAD filter trả về 0 câu thoại. Đang bóc băng trực tiếp (bỏ lọc VAD)...")
            if progress_callback:
                progress_callback(50, "Đang bóc băng lại chế độ mở rộng (bỏ lọc VAD)...")
            generator, info = m.transcribe(
                audio_wav_path,
                beam_size=2,
                best_of=2,
                word_timestamps=True,
                condition_on_previous_text=False,
                no_speech_threshold=0.90,
                log_prob_threshold=-2.0,
                vad_filter=False,
                language=language
            )
            segs = _refine_whisper_segments(_wrap_generator(generator))

        if progress_callback:
            progress_callback(100, f"Hoàn tất bóc băng âm thanh Whisper: {len(segs)} câu thoại!")

        return segs

    # Attempt CUDA first if GPU is available
    can_try_cuda = device in ("auto", "cuda")
    if can_try_cuda:
        try:
            import ctranslate2
            can_try_cuda = ctranslate2.get_cuda_device_count() > 0
        except Exception:
            can_try_cuda = False

    if can_try_cuda:
        try:
            return _run_transcribe("cuda", "float16", beam_size=3)
        except Exception as e:
            print(f"[Whisper Info] CUDA chưa sẵn sàng ({e}). Chuyển sang CPU tối ưu đa luồng...")
            if progress_callback:
                progress_callback(8, "CUDA chưa sẵn sàng, đang chuyển sang CPU tối ưu đa luồng...")

    # CPU fallback with optimized multi-threading (never freezes OS)
    return _run_transcribe("cpu", "int8", beam_size=2)

def transcribe_hybrid_stt(
    audio_wav_path: str,
    engine: str = "hybrid",
    model_size: str = None,
    device: str = "auto",
    language: str = None,
    progress_callback: Optional[Callable[[int, str], None]] = None
) -> List[SubtitleSegment]:
    """
    Điều phối bộ bóc băng âm thanh (STT Engine):
    - sensevoice / sensesmall: Sử dụng độc quyền Alibaba SenseVoice-Small, tuyệt đối KHÔNG fallback sang Whisper.
    - whisper: Sử dụng độc quyền Faster-Whisper.
    - hybrid: Thử SenseVoice trước, nếu thiếu thoại hoặc lỗi thì bù bằng Whisper.
    """
    raw_engine = (engine or os.environ.get("STT_ENGINE", "hybrid")).strip().lower()
    is_force_sense = os.environ.get("FORCE_SENSEVOICE") == "1"
    is_sense_only = is_force_sense or raw_engine in ("sensevoice", "sensesmall", "sense-small", "sense_small", "sense")

    if is_sense_only:
        from worker.engine.sensevoice_stt import transcribe_sensevoice
        if progress_callback:
            progress_callback(12, "Đang bóc băng bằng Alibaba SenseVoice-Small (Thuần Siêu Tốc 17x)...")
        return transcribe_sensevoice(
            audio_wav_path=audio_wav_path,
            language=language or "zh",
            progress_callback=progress_callback
        )

    if raw_engine in ("whisper", "faster-whisper", "faster_whisper", "large-v3", "large-v3-turbo"):
        resolved_model = model_size or os.environ.get("WHISPER_MODEL", "large-v3-turbo")
        return transcribe_audio(
            audio_wav_path=audio_wav_path,
            model_size=resolved_model,
            device=device,
            language=language,
            progress_callback=progress_callback
        )

    # Hybrid mode: Thử SenseVoice trước, chỉ fallback nếu thực sự thiếu câu thoại
    try:
        from worker.engine.sensevoice_stt import transcribe_sensevoice
        if progress_callback:
            progress_callback(12, "Đang bóc băng bằng Alibaba SenseVoice-Small (Kháng nhạc nền, chống rớt chữ)...")
        segs = transcribe_sensevoice(
            audio_wav_path=audio_wav_path,
            language=language or "zh",
            progress_callback=progress_callback
        )
        import wave
        audio_dur = 0.0
        try:
            with wave.open(audio_wav_path, "rb") as wf:
                audio_dur = wf.getnframes() / float(wf.getframerate()) if wf.getframerate() > 0 else 0.0
        except Exception:
            pass

        min_expected = max(1, int(audio_dur / 25.0)) if audio_dur > 30.0 else 1
        tail_covered = (not segs) or (audio_dur <= 20.0) or (segs[-1].end >= audio_dur - 12.0)
        if segs and len(segs) >= min_expected and tail_covered:
            return segs

        print(f"[Hybrid STT] SenseVoice trả về quá ít câu thoại ({len(segs) if segs else 0} câu cho {round(audio_dur, 1)}s âm thanh). Tự động chuyển giao sang Faster-Whisper dự phòng...")
    except Exception as sv_err:
        print(f"[Hybrid STT Warning] SenseVoice không thể chạy ({sv_err}). Tự động fallback sang Faster-Whisper...")

    resolved_model = model_size or os.environ.get("WHISPER_MODEL", "large-v3-turbo")
    return transcribe_audio(
        audio_wav_path=audio_wav_path,
        model_size=resolved_model,
        device=device,
        language=language,
        progress_callback=progress_callback
    )

