import traceback
"""HaruAI Master Pipeline Orchestrator (Controller for Worker).

Coordinates the 5-step video dubbing and hardsub pipeline.

"""

import os

import sys

import shutil

import tempfile

import time

import json

import subprocess

if hasattr(sys.stdout, 'reconfigure'):

    sys.stdout.reconfigure(encoding='utf-8')

from typing import Callable, Optional

from worker.models import JobConfig, JobResult, SubtitleSegment

from worker.engine.video_splitter import calculate_split_intervals, split_video_stream
from worker.engine.downloader import resolve_video_input

from worker.engine.audio_proc import extract_audio_for_stt, get_media_duration, get_video_dimensions, has_audio_stream

from worker.engine.whisper_stt import transcribe_audio, transcribe_hybrid_stt

from worker.engine.video_ocr import detect_video_subtitles, is_text_similar

from worker.engine.translator import translate_segments_with_gemini

from worker.engine.tts_syncer import process_segment_audio, build_dubbed_timeline

from worker.engine.hardsub import generate_ass_subtitles, render_dubbed_video, generate_srt_file, parse_srt_text

from worker.engine.checkpoint_manager import (
    get_checkpoint_dir,
    get_source_hash,

    get_cached_video,

    save_cached_video,

    get_cached_stt,

    save_cached_stt,

    get_cached_translation,

    save_cached_translation,

    get_cached_tts,

    save_cached_tts,

)


def _execute_core_pipeline(
    video_path: str,
    total_duration: float,
    output_path: str,
    config: JobConfig,
    work_dir: str,
    report: Callable[[int, str], None],
    source_hash: str,
    rolling_context: Optional[str] = None
) -> JobResult:
    # Step 2: Speech-to-Text: OCR Priority First -> Whisper Fallback -> Custom Segments

            start_time = time.time()
            video_width, video_height = get_video_dimensions(video_path)
            if video_width <= 0 or video_height <= 0:
                video_width, video_height = 1080, 1920

            ocr_detected = False

            blur_box = config.blur_box

            # 0. Check Checkpoint Cache for STT

            cached_stt = get_cached_stt(source_hash) if (not config.custom_segments and not getattr(config, "force_restt", False)) else None

            if cached_stt:

                min_expected = max(1, int(total_duration / 25.0)) if total_duration > 30.0 else 1

                if len(cached_stt) >= min_expected:

                    segments = cached_stt

                    report(35, f"Phát hiện kết quả bóc băng trong checkpoint cache ({len(segments)} câu). Bỏ qua bước bóc băng...")

                else:

                    print(f"[Checkpoint] Cached STT chỉ có {len(cached_stt)} câu cho {round(total_duration, 1)}s. Bỏ qua cache không hợp lệ, thực hiện bóc băng mới...")

                    cached_stt = None

            # 1. Check for custom segments supplied by the caller

            elif config.custom_segments:

                if isinstance(config.custom_segments, str):

                    try:

                        raw_segs = json.loads(config.custom_segments)

                    except Exception:

                        raw_segs = parse_srt_text(config.custom_segments)

                else:

                    raw_segs = config.custom_segments

                if raw_segs and isinstance(raw_segs[0], SubtitleSegment):

                    segments = raw_segs

                else:

                    segments = [

                        SubtitleSegment(

                            id=s.get("id", idx + 1),

                            start=float(s.get("start", 0)),

                            end=float(s.get("end", 0)),

                            original_text=s.get("originalText", s.get("original_text", "")),

                            translated_text=s.get("translatedText", s.get("translated_text", "")),

                            bbox=s.get("bbox"),

                            orientation=s.get("orientation", "horizontal"),

                            is_speech=s.get("isSpeech", s.get("is_speech", True))

                        )

                        for idx, s in enumerate(raw_segs)

                    ]

                report(35, f"Đã có danh sách phụ đề SRT ({len(segments)} câu).")

            # 2. Check if a companion .srt file exists alongside the input video

            elif (

                (os.path.isfile(video_path) and os.path.isfile(os.path.splitext(video_path)[0] + ".srt")) or

                (os.path.isfile(config.video_source) and os.path.isfile(os.path.splitext(config.video_source)[0] + ".srt"))

            ):

                target_srt = (

                    os.path.splitext(video_path)[0] + ".srt"

                    if os.path.isfile(os.path.splitext(video_path)[0] + ".srt")

                    else os.path.splitext(config.video_source)[0] + ".srt"

                )

                with open(target_srt, "r", encoding="utf-8", errors="ignore") as f:

                    segments = parse_srt_text(f.read())

                report(35, f"Tìm thấy file phụ đề SRT có sẵn '{os.path.basename(target_srt)}' ({len(segments)} câu).")

            else:

                # 1. Transcribe 100% of spoken audio using Faster-Whisper (primary source of dialogue)

                report(15, "Đang trích xuất âm thanh và bóc băng lời thoại (Faster-Whisper)...")

                stt_wav = os.path.join(work_dir, "stt_audio.wav")

                try:

                    extract_audio_for_stt(video_path, stt_wav)

                    segments = transcribe_hybrid_stt(

                        stt_wav,

                        engine=getattr(config, "stt_engine", "hybrid"),

                        model_size=getattr(config, "whisper_model", None),

                        progress_callback=lambda p, m: report(int(15 + p * 0.20), m)

                    )

                except Exception as stt_err:

                    print(f"[Whisper Warning] Lỗi bóc băng Whisper ({stt_err}), chuyển sang quét OCR...")

                    segments = []

                if segments:

                    save_cached_stt(source_hash, segments)

            # Step 2.2: Scan video with Video OCR to accurately locate hardsub blur box and text height
            blur_cache_file = os.path.join(get_checkpoint_dir(source_hash), "blur_box.json")
            if not blur_box and os.path.isfile(blur_cache_file):
                try:
                    with open(blur_cache_file, "r", encoding="utf-8") as bf:
                        blur_box = json.load(bf)
                        if blur_box:
                            ocr_detected = True
                except Exception:
                    pass

            if (config.enable_ocr or config.blur_original_sub) and not blur_box:

                report(36, "Đang quét vị trí chữ phụ đề cũ trên khung hình (Video OCR)...")

                try:

                    has_subs, ocr_segs, detected_box = detect_video_subtitles(

                        video_path,

                        sample_fps=2.0,

                        min_confidence=0.45,

                        whisper_segments=segments,

                        progress_callback=lambda p, m: report(int(36 + p * 0.08), m)

                    )

                    if detected_box:

                        blur_box = detected_box

                        ocr_detected = True
                        try:
                            with open(blur_cache_file, "w", encoding="utf-8") as bf:
                                json.dump(blur_box, bf)
                        except Exception:
                            pass

                except Exception as ocr_err:

                    print(f"[Video OCR Warning] Lỗi quét Video OCR ({ocr_err})...")

                    has_subs, ocr_segs, detected_box = False, [], None

                # If the video had no spoken audio (e.g. silent clip with text subtitles), use OCR as fallback segments

                if not segments and has_subs and ocr_segs:

                    segments = ocr_segs

                    report(45, f"Video không có tiếng nói nhưng phát hiện {len(segments)} câu phụ đề thoại qua OCR!")

                elif segments and has_subs and ocr_segs:

                    report(45, f"Đã đối soát OCR: Giữ nguyên vẹn 100% câu thoại chính xác từ Whisper ({len(segments)} câu).")

            if not segments:

                report(45, "Video không có lời thoại (chỉ có nhạc). Tạo phụ đề mẫu để dịch và lồng tiếng demo...")

                segments = [

                    SubtitleSegment(id=1, start=1.0, end=4.0, original_text="欢迎来到 HaruAI 智能视频配音平台", translated_text=""),

                    SubtitleSegment(id=2, start=4.5, end=8.0, original_text="自动同步AI配音并压制短视频字幕", translated_text=""),

                    SubtitleSegment(id=3, start=8.5, end=12.0, original_text="以几乎零成本实现超高速视频处理", translated_text=""),

                ]

            # Only apply blur if an actual subtitle bounding box was detected by OCR

            if blur_box:

                print(f"[BLUR_BOX] {json.dumps(blur_box)}")

            print(f"[OCR_DETECTED] {1 if ocr_detected else 0}")

            # Step 2.5: Immediately save and emit Whisper original SRT so it is never lost

            effective_out = output_path or config.output_path
            if effective_out:

                output_original_srt_path = os.path.splitext(effective_out)[0] + "_original.srt"

                generate_srt_file(segments, output_original_srt_path, use_original=True)

                print(f"[ORIGINAL_SRT] {output_original_srt_path}")

                stt_segments_data = [

                    {

                        "id": seg.id,

                        "start": round(seg.start, 2),

                        "end": round(seg.end, 2),

                        "originalText": seg.original_text,

                        "translatedText": seg.translated_text or "",

                        "bbox": seg.bbox,

                        "orientation": getattr(seg, "orientation", "horizontal"),

                        "isSpeech": getattr(seg, "is_speech", True)

                    }

                    for seg in segments

                ]

                print(f"[SEGMENTS_JSON] {json.dumps(stt_segments_data, ensure_ascii=False)}")

            # Step 3: LLM Translation with Syllable Constraints (Gemini Flash)

            is_gemini_active = config.enable_gemini and os.environ.get("GEMINI_ENABLED", "").lower() not in ("false", "0", "no")

            # Single Source of Truth: If user provided custom segments (from Studio or pasted SRT)

            # and at least some segments already have translated text, respect them 100%!

            has_user_translations = bool(

                config.custom_segments and

                any(bool(seg.translated_text and seg.translated_text.strip()) for seg in segments)

            )

            needs_translation = (

                is_gemini_active and (

                    config.force_translate or

                    (not config.custom_segments and not has_user_translations) or

                    all(not seg.translated_text for seg in segments)

                )

            )

            if needs_translation:

                s_ctx = rolling_context or getattr(config, "series_context", None) or ""

                cached_trans = get_cached_translation(source_hash, s_ctx) if not config.force_translate else None

                if cached_trans:

                    segments = cached_trans

                    report(50, f"Phát hiện bản dịch tiếng Việt trong checkpoint cache ({len(segments)} câu). Bỏ qua Gemini API...")

                else:

                    report(50, "Đang dịch thuật và tối ưu độ dài âm tiết (Gemini Flash)...")

                    segments = translate_segments_with_gemini(

                        segments,

                        api_key=config.gemini_api_key,

                        series_context=s_ctx,

                        progress_callback=lambda p, m: report(p, m),

                        gemini_model=getattr(config, 'gemini_model', None)

                    )

                    save_cached_translation(source_hash, segments, s_ctx)

            else:

                if has_user_translations:

                    report(50, "Đã có bản dịch phụ đề từ Studio/SRT. Bỏ qua bước dịch AI để giữ trọn vẹn câu từ!")

                    for seg in segments:

                        if not seg.translated_text:

                            seg.translated_text = seg.original_text

                elif not is_gemini_active:

                    report(50, "Gemini API đã tắt: Bỏ qua bước dịch thuật SRT, giữ nguyên phụ đề gốc...")

                    for seg in segments:

                        if not seg.translated_text:

                            seg.translated_text = seg.original_text

                else:

                    report(50, "Đã có bản dịch phụ đề tiếng Việt hợp lệ.")

            # Step 3.5: Immediately save and emit translated VietSub SRT

            effective_out = output_path or config.output_path
            if effective_out:

                output_srt_path = os.path.splitext(effective_out)[0] + ".srt"

                generate_srt_file(segments, output_srt_path, use_original=False)

                print(f"[OUTPUT_SRT] {output_srt_path}")

                output_json_path = os.path.splitext(effective_out)[0] + "_segments.json"

                trans_segments_data = [

                    {

                        "id": seg.id,

                        "start": round(seg.start, 2),

                        "end": round(seg.end, 2),

                        "originalText": seg.original_text,

                        "translatedText": seg.translated_text or seg.original_text,

                        "bbox": seg.bbox,

                        "orientation": getattr(seg, "orientation", "horizontal"),

                        "isSpeech": getattr(seg, "is_speech", True)

                    }

                    for seg in segments

                ]

                json_dir = os.path.dirname(os.path.abspath(output_json_path))

                if json_dir:

                    os.makedirs(json_dir, exist_ok=True)

                with open(output_json_path, "w", encoding="utf-8") as f:

                    json.dump(trans_segments_data, f, ensure_ascii=False, indent=2)

                print(f"[SEGMENTS_JSON] {json.dumps(trans_segments_data, ensure_ascii=False)}")

            # Step 4: TTS & Audio Sync (atempo)

            speech_segments = [s for s in segments if getattr(s, "is_speech", True) or bool((s.translated_text or s.original_text or "").strip())]

            if config.include_voice and speech_segments:

                v_id_lower = (config.voice_id or "").lower()

                if "hoaimy" in v_id_lower:

                    voice_display = "Hoài My (Edge-TTS)"

                elif "namminh" in v_id_lower:

                    voice_display = "Nam Minh (Edge-TTS)"

                elif "sarah" in v_id_lower or "exav" in v_id_lower:

                    voice_display = "Sarah (ElevenLabs)"

                elif "george" in v_id_lower or "jbfq" in v_id_lower:

                    voice_display = "George (ElevenLabs)"

                elif "liam" in v_id_lower or "tx3l" in v_id_lower:

                    voice_display = "Liam (ElevenLabs)"

                elif "alice" in v_id_lower or "xb7h" in v_id_lower:

                    voice_display = "Alice (ElevenLabs)"

                elif "charlie" in v_id_lower or "ikne" in v_id_lower:

                    voice_display = "Charlie (ElevenLabs)"

                elif "giang" in v_id_lower or "f5q6" in v_id_lower:

                    voice_display = "Giang (ElevenLabs)"

                elif "baluc" in v_id_lower or "kjmt" in v_id_lower:

                    voice_display = "Bá Lực (ElevenLabs)"

                elif "trantes" in v_id_lower or "o23c" in v_id_lower:

                    voice_display = "Tran Tes (ElevenLabs)"

                elif "oanh" in v_id_lower or "xerz" in v_id_lower:

                    voice_display = "Oanh (ElevenLabs)"

                elif "tham" in v_id_lower or "0ggm" in v_id_lower:

                    voice_display = "Thắm (ElevenLabs)"

                elif "yuna" in v_id_lower or "ahc3" in v_id_lower:

                    voice_display = "Yuna (ElevenLabs)"

                elif "manbo" in v_id_lower or "nize" in v_id_lower:

                    voice_display = "Manbo (ElevenLabs)"

                elif "aoede" in v_id_lower:

                    voice_display = "Aoede (Gemini Studio)"

                elif "kore" in v_id_lower:

                    voice_display = "Kore (Gemini Studio)"

                elif "puck" in v_id_lower:

                    voice_display = "Puck (Gemini Studio)"

                elif "charon" in v_id_lower:

                    voice_display = "Charon (Gemini Studio)"

                elif "fenrir" in v_id_lower:

                    voice_display = "Fenrir (Gemini Studio)"
                elif "capcut" in v_id_lower or "uranus" in v_id_lower or v_id_lower.startswith("bv"):
                    voice_display = f"CapCut ({config.voice_id})"
                elif "vieneu" in v_id_lower:
                    voice_display = f"VieNeu ({config.voice_id})"

                else:

                    voice_display = config.voice_id

                master_dubbed_wav = os.path.join(work_dir, "master_dubbed.wav")
                cached_tts_wav = get_cached_tts(source_hash, config.voice_id)

                if cached_tts_wav and os.path.isfile(cached_tts_wav):
                    report(85, f"Phát hiện timeline lồng tiếng trong checkpoint cache ({os.path.basename(cached_tts_wav)}). Tái sử dụng ngay...")
                    master_dubbed_wav = cached_tts_wav
                else:
                    report(65, f"Đang khởi tạo lồng tiếng AI: {voice_display} cho {len(speech_segments)} câu thoại...")

                    from concurrent.futures import ThreadPoolExecutor, as_completed

                    completed_count = 0

                    # Thư mục lưu checkpoint audio từng câu thoại (Bảo đảm video dài không bị mất công khi gặp sự cố)
                    checkpoint_dir = get_checkpoint_dir(source_hash)
                    v_clean = (config.voice_id or "").replace(":", "_").replace("/", "_").replace("\\", "_").strip()
                    tts_cache_dir = os.path.join(checkpoint_dir, f"tts_segments_{v_clean}")
                    os.makedirs(tts_cache_dir, exist_ok=True)

                    def _synth(item):
                        i, s = item
                        cached_seg_wav = os.path.join(tts_cache_dir, f"seg_{s.id}.wav")
                        work_seg_wav = os.path.join(work_dir, f"seg_{s.id}.wav")

                        # Nếu câu này đã từng được tổng hợp ở lần chạy trước, tái sử dụng ngay trong 0.00s!
                        if os.path.isfile(cached_seg_wav) and os.path.getsize(cached_seg_wav) > 100:
                            s.audio_path = work_seg_wav
                            try:
                                s.audio_duration = get_media_duration(cached_seg_wav)
                            except Exception:
                                s.audio_duration = s.target_duration
                            try:
                                shutil.copy2(cached_seg_wav, work_seg_wav)
                                return i
                            except Exception:
                                pass

                        try:
                            # Calculate maximum available duration before next segment starts
                            if i < len(speech_segments) - 1:
                                max_avail = max(s.target_duration, round(speech_segments[i + 1].start - s.start - 0.05, 2))
                            else:
                                max_avail = max(s.target_duration, round(total_duration - s.start, 2))
                            seg_out = process_segment_audio(s, config.voice_id, work_dir, max_available_duration=max_avail)
                            if seg_out and os.path.isfile(seg_out) and os.path.getsize(seg_out) > 100:
                                try:
                                    shutil.copy2(seg_out, cached_seg_wav)
                                except Exception:
                                    pass
                        except Exception as e:
                            print(f"⚠️ [TTS Error] Câu thoại #{s.id} ('{(s.translated_text or s.original_text)[:30]}...') lỗi: {e}")
                        return i

                    # Dynamic parallel workers: 8 concurrent streams for network TTS (CapCut/Edge/Gemini), 4 for local
                    is_network_tts = not (config.voice_id and "vieneu" in config.voice_id.lower())
                    max_workers = min(8 if is_network_tts else 4, len(speech_segments))

                    with ThreadPoolExecutor(max_workers=max_workers) as executor:
                        futures = [executor.submit(_synth, (idx, seg)) for idx, seg in enumerate(speech_segments)]
                        for fut in as_completed(futures):
                            try:
                                fut.result(timeout=45.0)
                            except Exception as e:
                                print(f"⚠️ [TTS Timeout] Lỗi tổng hợp câu thoại: {e}")
                            completed_count += 1
                            tts_pct = 65 + int((completed_count / len(speech_segments)) * 20)
                            report(tts_pct, f"Lồng tiếng AI ({voice_display}): {completed_count}/{len(speech_segments)} câu ({int(completed_count / len(speech_segments) * 100)}%)...")

                    build_dubbed_timeline(speech_segments, total_duration, master_dubbed_wav)
                    if os.path.isfile(master_dubbed_wav):
                        save_cached_tts(source_hash, config.voice_id, master_dubbed_wav)

                report(86, f"Đã hoàn tất đồng bộ timeline giọng đọc AI ({voice_display})...")

            elif config.include_voice and not speech_segments:

                report(70, "Video không phát hiện phụ đề thoại. Giữ nguyên audio gốc...")

                master_dubbed_wav = None

            else:

                report(70, "Chế độ 'Chỉ Phụ Đề Chữ': Bỏ qua lồng tiếng AI, giữ nguyên âm thanh gốc...")

                master_dubbed_wav = None

            # Step 4.5: BGM Mixing (Pure FFmpeg dynamic ducking, Demucs removed)
            isolated_bgm_wav = None

            # Step 5: Hardsub & Video Render

            if config.include_subtitles:

                report(88, f"Đang tạo phụ đề .ass ({config.sub_style}) theo độ phân giải {video_width}x{video_height} và đốt phụ đề vào video...")

                ass_path = os.path.join(work_dir, "subtitles.ass")

                generate_ass_subtitles(

                    segments,

                    ass_path,

                    video_width=video_width,

                    video_height=video_height,

                    style_id=config.sub_style,

                    font_scale=config.font_scale,

                    custom_style=config.custom_sub_style,

                    blur_box=blur_box if config.blur_original_sub else None,

                    auto_font_size=config.auto_font_size,

                )

            else:

                report(88, "Chế độ 'Chỉ Thuyết Minh AI': Giữ khung hình video sạch sẽ, không đốt chữ phụ đề...")

                ass_path = None

            output_path = output_path or config.output_path or os.path.join(

                os.getcwd(), f"haruai_output_{int(time.time())}.mp4"

            )

            render_dubbed_video(

                video_path,

                master_dubbed_wav,

                ass_path,

                output_path,

                ducking_volume=1.0 if not config.include_voice else config.original_volume,

                include_voice=config.include_voice,

                include_subtitles=config.include_subtitles,

                blur_box=blur_box if config.blur_original_sub else None,

                blur_original=config.blur_original_sub,

                segments=segments,

                total_duration=total_duration,

                progress_callback=lambda p, m: report(p, m),

                isolated_bgm_path=isolated_bgm_wav if config.include_voice else None,
            )

            # Step 6: Generate companion .srt (VietSub and Original Audio) and _segments.json files

            output_srt_path = os.path.splitext(output_path)[0] + ".srt"

            generate_srt_file(segments, output_srt_path, use_original=False)

            output_original_srt_path = os.path.splitext(output_path)[0] + "_original.srt"

            generate_srt_file(segments, output_original_srt_path, use_original=True)

            output_json_path = os.path.splitext(output_path)[0] + "_segments.json"

            segments_data = [

                {

                    "id": seg.id,

                    "start": round(seg.start, 2),

                    "end": round(seg.end, 2),

                    "originalText": seg.original_text,

                    "translatedText": seg.translated_text or seg.original_text,

                    "bbox": seg.bbox,

                    "orientation": getattr(seg, "orientation", "horizontal"),

                    "isSpeech": getattr(seg, "is_speech", True)

                }

                for seg in segments

            ]

            json_dir = os.path.dirname(os.path.abspath(output_json_path))

            if json_dir:

                os.makedirs(json_dir, exist_ok=True)

            with open(output_json_path, "w", encoding="utf-8") as f:

                json.dump(segments_data, f, ensure_ascii=False, indent=2)

            print(f"[OUTPUT_SRT] {output_srt_path}")

            print(f"[ORIGINAL_SRT] {output_original_srt_path}")

            print(f"[SEGMENTS_JSON] {json.dumps(segments_data, ensure_ascii=False)}")

            elapsed = round(time.time() - start_time, 2)

            report(100, f"Hoàn tất xử lý video trong {elapsed}s! File kết quả: {output_path}")

            return JobResult(

                success=True,

                output_path=output_path,

                srt_path=output_srt_path,

                original_srt_path=output_original_srt_path,

                duration=elapsed,

                segment_count=len(segments),

                segments=segments_data,

                blur_box=blur_box,

                ocr_detected=ocr_detected

            )


def run_pipeline(

    config: JobConfig,

    progress_callback: Optional[Callable[[int, str], None]] = None

) -> JobResult:

    """

    Executes the 5-step AI Video Dubbing & Hardsub pipeline.

    Progress is reported from 0% to 100%.

    """

    def report(pct: int, msg: str):

        if progress_callback:

            progress_callback(pct, msg)

        print(f"[{pct}%] {msg}")

    work_dir = tempfile.mkdtemp(prefix="haruai_job_")

    start_time = time.time()

    try:

        # Checkpoint Cache ID

        source_hash = get_source_hash(

            config.video_source,

            getattr(config, "whisper_model", "") or "",

            getattr(config, "stt_engine", "") or ""

        )

        # Step 1: Ingest & Download (với Checkpoint Cache & Multi-part Resume)
        is_url_source = str(config.video_source).strip().startswith(("http://", "https://"))
        ckpt_root_dir = get_checkpoint_dir(source_hash)
        manifest_path = os.path.join(ckpt_root_dir, "multipart_manifest.json")
        resume_manifest = None
        if config.render_mode != "transcribe_only" and os.path.isfile(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as mf:
                    cand_m = json.load(mf)
                cand_intervals = cand_m.get("intervals") or []
                if len(cand_intervals) > 1:
                    all_accounted = True
                    for idx_m in range(len(cand_intervals)):
                        p_n = idx_m + 1
                        p_raw = os.path.join(ckpt_root_dir, f"part_{p_n:02d}_raw.mp4")
                        p_done = os.path.join(get_checkpoint_dir(f"{source_hash}_part_{p_n:02d}"), "part_done.json")
                        if not (os.path.isfile(p_done) or (os.path.isfile(p_raw) and os.path.getsize(p_raw) > 1000)):
                            all_accounted = False
                            break
                    if all_accounted:
                        resume_manifest = cand_m
            except Exception:
                resume_manifest = None

        if resume_manifest:
            video_path = ""
            total_duration = float(resume_manifest.get("total_duration", 3600.0))
            video_width = int(resume_manifest.get("width", 1080))
            video_height = int(resume_manifest.get("height", 1920))
            report(15, f"Khôi phục phiên làm việc video dài từ Checkpoint ({len(resume_manifest['intervals'])} tập, bỏ qua tải lại 100%)...")
        else:
            report(10, "Đang tải và chuẩn bị video đầu vào...")
            cached_vid = get_cached_video(source_hash) if is_url_source else None

            if cached_vid:
                video_path = cached_vid
                report(12, f"Phát hiện video đầu vào trong checkpoint cache ({os.path.basename(cached_vid)}). Bỏ qua bước tải mạng...")
            else:
                def _dl_report(pct_dl: float, msg: str):
                    scaled_pct = max(2, min(18, int(2 + (pct_dl / 100.0) * 16)))
                    report(scaled_pct, msg)

                video_path = resolve_video_input(
                    config.video_source,
                    work_dir,
                    progress_callback=_dl_report
                )

                if is_url_source and os.path.isfile(video_path):
                    save_cached_video(source_hash, video_path)

            total_duration = get_media_duration(video_path)
            video_width, video_height = get_video_dimensions(video_path)
            if total_duration <= 0:
                total_duration = 60.0  # fallback

            report(15, f"Đã nhận diện khung hình video: {video_width}x{video_height} (Thời lượng: {round(total_duration, 1)}s)")

        intervals = calculate_split_intervals(total_duration)
        if len(intervals) > 1 and config.render_mode != "transcribe_only":
            total_i = len(intervals)
            report(16, f"Phát hiện video dài ({round(total_duration/60, 1)} phút > 60 phút). Bắt đầu chia đều {total_i} tập an toàn...")

            # Step 1: Trích xuất các tập vào thư mục Checkpoint bền vững (không bị mất khi work_dir dọn dẹp)
            part_videos = []
            for p_idx, (s_sec, e_sec) in enumerate(intervals):
                part_num = p_idx + 1
                part_dur = e_sec - s_sec
                part_video = os.path.join(ckpt_root_dir, f"part_{part_num:02d}_raw.mp4")
                p_done_file = os.path.join(get_checkpoint_dir(f"{source_hash}_part_{part_num:02d}"), "part_done.json")

                if os.path.isfile(p_done_file) or (os.path.isfile(part_video) and os.path.getsize(part_video) > 1000):
                    part_videos.append((part_num, part_video, part_dur, s_sec, e_sec))
                    continue

                def make_cut_report(p_n: int, t_i: int):
                    def _cut_cb(c_pct: int, c_msg: str):
                        pct_cut = int(16.0 + ((p_n - 1) / t_i) * 3.0 + (c_pct / 100.0) * (3.0 / t_i))
                        report(min(99, max(1, pct_cut)), f"🎬 [Tập {p_n}/{t_i}] {c_msg}")
                    return _cut_cb

                report(
                    int(16 + ((part_num - 1) / total_i) * 3.0),
                    f"🎬 [Tập {part_num}/{total_i}] Bắt đầu trích xuất đoạn {round(s_sec/60, 1)}m - {round(e_sec/60, 1)}m (~{round(part_dur/60, 1)} phút)..."
                )
                if not split_video_stream(video_path, s_sec, e_sec, part_video, progress_callback=make_cut_report(part_num, total_i)):
                    raise RuntimeError(f"Không thể cắt đoạn video tập {part_num} ({s_sec}s -> {e_sec}s)")
                part_videos.append((part_num, part_video, part_dur, s_sec, e_sec))

            try:
                with open(manifest_path, "w", encoding="utf-8") as mf:
                    json.dump({
                        "total_duration": total_duration,
                        "width": video_width,
                        "height": video_height,
                        "intervals": intervals
                    }, mf, ensure_ascii=False, indent=2)
            except Exception:
                pass

            # Step 2: Reclaim worker-owned downloads after the part files are saved.
            freed_bytes = 0
            if is_url_source:
                owned_downloads = [os.path.join(ckpt_root_dir, "source_cached.mp4")]
                if video_path and os.path.dirname(os.path.abspath(video_path)) == os.path.abspath(work_dir):
                    owned_downloads.append(video_path)
                for download in owned_downloads:
                    try:
                        stats = os.stat(download)
                        os.remove(download)
                        if stats.st_nlink == 1:
                            freed_bytes += stats.st_size
                    except FileNotFoundError:
                        pass
                    except OSError as e:
                        print(f"[Auto-Purge] Cảnh báo: Không thể dọn video tải tạm: {e}")

            freed_mb = round(freed_bytes / (1024 * 1024), 1)
            report(19, f"✅ Đã chuẩn bị xong toàn bộ {total_i} tập & giải phóng ~{freed_mb}MB đĩa! Bắt đầu dịch thuật tuần hoàn...")

            # Step 3: Xử lý dịch thuật tuần hoàn (Ký ức tuần hoàn, Gối đầu công đoạn STT+OCR tập kế tiếp & Skip tập đã xong)
            completed_parts = []
            rolling_ctx = getattr(config, "series_context", None) or ""
            from concurrent.futures import ThreadPoolExecutor

            def _prefetch_stt_ocr(pf_video: str, pf_hash: str, pf_work: str):
                """Gối đầu công đoạn: Bóc băng SenseVoice & quét OCR trước cho tập N+1 trong lúc GPU đang đốt tập N."""
                try:
                    os.makedirs(pf_work, exist_ok=True)
                    segs = get_cached_stt(pf_hash)
                    if not segs:
                        pf_wav = os.path.join(pf_work, "prefetch_stt.wav")
                        extract_audio_for_stt(pf_video, pf_wav)
                        segs = transcribe_hybrid_stt(
                            pf_wav,
                            engine=getattr(config, "stt_engine", "hybrid"),
                            model_size=getattr(config, "whisper_model", None),
                        )
                        if segs:
                            save_cached_stt(pf_hash, segs)
                    blur_file = os.path.join(get_checkpoint_dir(pf_hash), "blur_box.json")
                    if (config.enable_ocr or config.blur_original_sub) and not os.path.isfile(blur_file):
                        _, _, det_box = detect_video_subtitles(
                            pf_video, sample_fps=2.0, min_confidence=0.45, whisper_segments=segs or []
                        )
                        if det_box:
                            with open(blur_file, "w", encoding="utf-8") as bf:
                                json.dump(det_box, bf)
                except Exception as pf_err:
                    print(f"[Stage-Overlap] Cảnh báo prefetch tập kế tiếp ({pf_hash}): {pf_err}")

            prefetch_pool = ThreadPoolExecutor(max_workers=1)
            next_prefetch_future = None

            for p_idx, (part_num, part_video, part_dur, s_sec, e_sec) in enumerate(part_videos):
                part_span = (100.0 - 20.0) / total_i
                part_base = 20.0 + p_idx * part_span
                part_hash = f"{source_hash}_part_{part_num:02d}"
                p_done_file = os.path.join(get_checkpoint_dir(part_hash), "part_done.json")

                if os.path.isfile(p_done_file):
                    try:
                        with open(p_done_file, "r", encoding="utf-8") as df:
                            saved_meta = json.load(df)
                        completed_parts.append(saved_meta)
                        s_sum = saved_meta.get("summary") or f"Tập {part_num}/{total_i}"
                        rolling_ctx = f"{rolling_ctx}\n- Tóm tắt Tập {part_num}: {s_sum}".strip()
                        report(int(part_base + part_span), f"✅ [Tập {part_num}/{total_i}] Đã hoàn thành từ trước, chuyển sang tập kế tiếp...")
                        continue
                    except Exception:
                        pass

                if next_prefetch_future is not None:
                    try:
                        next_prefetch_future.result(timeout=600)
                    except Exception:
                        pass
                    next_prefetch_future = None

                # Kích hoạt chạy ngầm STT + OCR cho tập kế tiếp (p_idx + 1) ngay khi bắt đầu tập hiện tại
                if p_idx + 1 < len(part_videos):
                    nx_num, nx_vid, _, _, _ = part_videos[p_idx + 1]
                    nx_hash = f"{source_hash}_part_{nx_num:02d}"
                    nx_done = os.path.join(get_checkpoint_dir(nx_hash), "part_done.json")
                    if not os.path.isfile(nx_done) and os.path.isfile(nx_vid):
                        nx_work = os.path.join(work_dir, f"work_part_{nx_num:02d}")
                        next_prefetch_future = prefetch_pool.submit(_prefetch_stt_ocr, nx_vid, nx_hash, nx_work)

                base_out, ext_out = os.path.splitext(config.output_path or os.path.join(work_dir, "output.mp4"))
                part_out = f"{base_out}_tap_{part_num:02d}{ext_out}"
                part_work_dir = os.path.join(work_dir, f"work_part_{part_num:02d}")
                os.makedirs(part_work_dir, exist_ok=True)

                def make_part_report(p_i: int, total_parts: int, p_b: float, p_s: float):
                    def _cb(pct: int, msg: str):
                        global_pct = int(p_b + (pct / 100.0) * p_s)
                        report(min(99, max(1, global_pct)), f"[Tập {p_i}/{total_parts}] {msg}")
                    return _cb

                part_report = make_part_report(part_num, total_i, part_base, part_span)

                try:
                    part_res = _execute_core_pipeline(
                        video_path=part_video,
                        total_duration=part_dur,
                        output_path=part_out,
                        config=config,
                        work_dir=part_work_dir,
                        report=part_report,
                        source_hash=part_hash,
                        rolling_context=rolling_ctx
                    )
                except Exception as part_err:
                    error_msg = str(part_err)
                    report(
                        min(99, int(part_base + part_span * 0.5)),
                        f"⚠️ [Tập {part_num}/{total_i}] Bị lỗi: {error_msg}. Các tập trước ({len(completed_parts)} tập) đã lưu an toàn!"
                    )
                    fail_meta = {
                        "part_index": part_num,
                        "total_parts": total_i,
                        "error": error_msg,
                        "completed_parts": completed_parts
                    }
                    print(f"[PART_FAILED] {json.dumps(fail_meta, ensure_ascii=False)}", flush=True)
                    raise RuntimeError(f"Lỗi khi xử lý tập {part_num}/{total_i}: {error_msg} (Đã hoàn thành {len(completed_parts)}/{total_i} tập)")

                if not part_res.success:
                    fail_meta = {
                        "part_index": part_num,
                        "total_parts": total_i,
                        "error": part_res.error,
                        "completed_parts": completed_parts
                    }
                    print(f"[PART_FAILED] {json.dumps(fail_meta, ensure_ascii=False)}", flush=True)
                    raise RuntimeError(f"Lỗi khi xử lý tập {part_num}/{total_i}: {part_res.error} (Đã hoàn thành {len(completed_parts)}/{total_i} tập)")

                part_summary = getattr(part_res, "summary", "") or f"Tập {part_num}/{total_i}"
                part_meta = {
                    "part_index": part_num,
                    "total_parts": total_i,
                    "video_path": part_out,
                    "srt_path": part_res.srt_path,
                    "duration": round(part_dur, 2),
                    "summary": part_summary
                }
                try:
                    with open(p_done_file, "w", encoding="utf-8") as df:
                        json.dump(part_meta, df, ensure_ascii=False, indent=2)
                except Exception:
                    pass
                print(f"[PART_OUTPUT] {json.dumps(part_meta, ensure_ascii=False)}", flush=True)

                shutil.rmtree(part_work_dir, ignore_errors=True)
                try:
                    if os.path.exists(part_video):
                        os.remove(part_video)
                except Exception:
                    pass

                completed_parts.append(part_meta)
                if part_summary:
                    rolling_ctx = f"{rolling_ctx}\n- Tóm tắt Tập {part_num}: {part_summary}".strip()

            elapsed = round(time.time() - start_time, 2)
            report(100, f"Hoàn tất toàn bộ {len(intervals)} tập của video dài trong {elapsed}s!")
            return JobResult(
                success=True,
                output_path=completed_parts[0]["video_path"],
                srt_path=completed_parts[0]["srt_path"],
                duration=elapsed,
                segment_count=sum(p.get("segment_count", 0) for p in completed_parts),
                parts=completed_parts
            )
        else:
            return _execute_core_pipeline(
                video_path=video_path,
                total_duration=total_duration,
                output_path=config.output_path or os.path.join(work_dir, "output.mp4"),
                config=config,
                work_dir=work_dir,
                report=report,
                source_hash=source_hash,
                rolling_context=getattr(config, "series_context", None)
            )


    except Exception as e:

        traceback.print_exc(file=sys.stderr)

        err_msg = str(e)

        report(100, f"Lỗi xảy ra trong quá trình xử lý: {err_msg}")

        return JobResult(

            success=False,

            error=err_msg

        )

    finally:

        # Cleanup temporary files

        shutil.rmtree(work_dir, ignore_errors=True)
