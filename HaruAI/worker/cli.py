"""CLI runner for HaruAI Worker engine with Full, Transcribe-only, and Translate-only modes."""
import argparse
import os
import sys
import time
import json
import tempfile
import shutil

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

from worker.models import JobConfig, SubtitleSegment
from worker.pipeline import run_pipeline
from worker.engine.downloader import resolve_video_input
from worker.engine.audio_proc import extract_audio_for_stt
from worker.engine.whisper_stt import transcribe_audio, transcribe_hybrid_stt
from worker.engine.video_ocr import detect_video_subtitles
from worker.engine.translator import translate_segments_with_gemini
from worker.engine.hardsub import generate_srt_file, parse_srt_text


def run_transcribe_mode(args):
    """Trích xuất phụ đề gốc: ưu tiên Video OCR trước, nếu không có chữ thì fallback sang Faster-Whisper."""
    if not args.source:
        print("[Error] --source is required for transcribe mode", file=sys.stderr)
        sys.exit(1)

    def report(pct: int, msg: str):
        print(f"[{pct}%] {msg}", flush=True)

    work_dir = tempfile.mkdtemp(prefix="haruai_stt_")
    try:
        report(5, f"Đang chuẩn bị video từ: {os.path.basename(args.source)}...")
        video_path = resolve_video_input(
            args.source,
            work_dir,
            progress_callback=lambda p, m: report(int(5 + p * 0.05), m)
        )

        segments = []
        blur_box = None
        ocr_detected = False

        # PRIORITY 0: Check if companion .srt file already exists
        if (
            (os.path.isfile(video_path) and os.path.isfile(os.path.splitext(video_path)[0] + ".srt")) or
            (os.path.isfile(args.source) and os.path.isfile(os.path.splitext(args.source)[0] + ".srt"))
        ):
            target_srt = (
                os.path.splitext(video_path)[0] + ".srt"
                if os.path.isfile(os.path.splitext(video_path)[0] + ".srt")
                else os.path.splitext(args.source)[0] + ".srt"
            )
            report(35, f"Tìm thấy file phụ đề SRT có sẵn '{os.path.basename(target_srt)}'. Bỏ qua hoàn toàn quét OCR & Whisper!")
            with open(target_srt, "r", encoding="utf-8", errors="ignore") as f:
                segments = parse_srt_text(f.read())

        # STEP 1: Audio transcription (SenseVoice or Faster-Whisper based on --stt-engine)
        if not segments:
            stt_eng = getattr(args, "stt_engine", "sensevoice") or "sensevoice"
            report(15, f"Bắt đầu bóc băng âm thanh bằng {stt_eng.upper()}...")
            wav_path = os.path.join(work_dir, "stt.wav")
            extract_audio_for_stt(video_path, wav_path)
            segments = transcribe_hybrid_stt(
                wav_path,
                engine=stt_eng,
                model_size=getattr(args, "whisper_model", "large-v3-turbo"),
                progress_callback=lambda p, m: report(int(15 + p * 0.40), m)
            )
            report(55, f"Bóc băng âm thanh hoàn tất: {len(segments)} câu thoại qua {stt_eng.upper()}!")

        # STEP 2: Video OCR for hardsub bounding box detection (or fallback if audio is silent)
        if not args.no_ocr and args.enable_ocr:
            report(60, "Đang quét phụ đề trên video bằng RapidOCR...")
            has_subs, ocr_segs, detected_box = detect_video_subtitles(
                video_path,
                sample_fps=2.0,
                whisper_segments=segments,
                progress_callback=lambda p, m: report(int(60 + p * 0.30), m)
            )
            if detected_box:
                blur_box = detected_box
                ocr_detected = True
            if not segments and has_subs and ocr_segs:
                segments = ocr_segs
                report(85, f"Video không có tiếng nói nhưng phát hiện {len(segments)} câu phụ đề thoại qua OCR!")
            elif segments and has_subs and ocr_segs:
                report(85, f"Đã đối soát OCR: Giữ nguyên vẹn 100% câu thoại chính xác từ Whisper ({len(segments)} câu).")

        report(100, f"Đã xuất ra {len(segments)} câu thoại phụ đề gốc.")

        if args.out:
            out_srt = os.path.abspath(args.out)
            os.makedirs(os.path.dirname(out_srt), exist_ok=True)
        else:
            base_name = os.path.splitext(os.path.basename(args.source))[0]
            out_srt = os.path.join(os.getcwd(), f"{base_name}_original.srt")
        generate_srt_file(segments, out_srt, use_original=True)

        segments_data = [
            {
                "id": seg.id,
                "start": round(seg.start, 2),
                "end": round(seg.end, 2),
                "originalText": seg.original_text,
                "translatedText": "",
                "bbox": seg.bbox,
                "orientation": getattr(seg, "orientation", "horizontal"),
                "isSpeech": getattr(seg, "is_speech", True)
            }
            for seg in segments
        ]

        if blur_box:
            print(f"[BLUR_BOX] {json.dumps(blur_box)}")
        print(f"[OCR_DETECTED] {1 if ocr_detected else 0}")
        print(f"[ORIGINAL_SRT] {out_srt}")
        print(f"[SEGMENTS_JSON] {json.dumps(segments_data, ensure_ascii=False)}")
        print(f"[OK] Đã trích xuất thành công {len(segments)} câu phụ đề gốc!")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def run_translate_mode(args):
    """Dịch phụ đề sang tiếng Việt chuẩn văn phong và khống chế âm tiết qua Gemini Flash API."""
    if not args.custom_segments:
        print("[Error] --custom-segments is required for translate mode", file=sys.stderr)
        sys.exit(1)

    raw_list = json.loads(args.custom_segments)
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
        for idx, s in enumerate(raw_list)
    ]

    is_gemini_disabled = getattr(args, "disable_gemini", False) or os.environ.get("GEMINI_ENABLED", "").lower() in ("false", "0", "no")
    if is_gemini_disabled:
        print("[Gemini] Gemini API đang bị tắt. Bỏ qua bước dịch SRT, giữ nguyên nội dung gốc.")
        translated_segs = segments
        for seg in translated_segs:
            if not seg.translated_text:
                seg.translated_text = seg.original_text
    else:
        print(f"[Gemini] Đang dịch {len(segments)} câu phụ đề bằng Gemini Flash...")
        translated_segs = translate_segments_with_gemini(segments, api_key=args.api_key)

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
        for seg in translated_segs
    ]

    if args.out:
        generate_srt_file(translated_segs, args.out, use_original=False)
        print(f"[OUTPUT_SRT] {args.out}")

    print(f"[SEGMENTS_JSON] {json.dumps(segments_data, ensure_ascii=False)}")
    print(f"[OK] Đã dịch xong {len(translated_segs)} câu phụ đề qua Gemini!")


def run_preview_tts(args):
    """Generates preview TTS audio for a voice and prints JSON result."""
    import tempfile
    import time
    from worker.engine.tts_provider import synthesize_waterfall_tts
    from worker.engine.tts_syncer import synthesize_edge_tts
    out_path = args.out
    if not out_path:
        out_path = os.path.join(tempfile.gettempdir(), f"preview_{int(time.time())}.mp3")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    text = args.text or "Xin chào! Đây là bản nghe thử giọng đọc của Tiệm Tạp Hóa Drama."
    voice = args.voice or "vi-VN-HoaiMyNeural"

    try:
        synthesize_waterfall_tts(text, voice, out_path, fallback_func=synthesize_edge_tts)
        if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            print(f"[PREVIEW_AUDIO] {os.path.abspath(out_path)}")
            print(f"[OK] Đã tạo âm thanh nghe thử thành công ({os.path.getsize(out_path)} bytes)!")
        else:
            print("[Error] Không tạo được file âm thanh", file=sys.stderr)
            sys.exit(1)
    except Exception as e:
        print(f"[Error] Lỗi tạo preview: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="HaruAI Video Dubbing, STT & Translation CLI")
    parser.add_argument("--mode", choices=["full", "transcribe", "translate", "preview_tts"], default="full", help="Execution mode (default: full)")
    parser.add_argument("--text", default=None, help="Text to speak for preview_tts mode")
    parser.add_argument("--source", "-s", default=None, help="Video URL (TikTok/Douyin/YouTube) or local .mp4 path")
    parser.add_argument("--voice", "-v", default="vi-VN-HoaiMyNeural", help="Edge-TTS voice (default: vi-VN-HoaiMyNeural, or vi-VN-NamMinhNeural)")
    parser.add_argument("--style", "-st", default="tiktok_yellow", help="Subtitle style preset (tiktok_yellow, capcut_white, hormozi_box, douyin_neon)")
    parser.add_argument("--font-scale", "-fs", type=float, default=1.0, help="Font scale factor: 1.0 (auto standard), 1.2 (large), 0.85 (compact)")
    parser.add_argument("--custom-style", default=None, help="JSON string for custom visual subtitle parameters")
    parser.add_argument("--custom-segments", default=None, help="JSON string for custom dialogue subtitle segments")
    parser.add_argument("--custom-segments-file", default=None, help="Path to JSON file containing custom dialogue subtitle segments")
    parser.add_argument("--out", "-o", default=None, help="Output file path (.mp4 or .srt)")
    parser.add_argument("--api-key", "-k", default=None, help="Gemini API Key for translation (optional, will check GEMINI_API_KEY env)")
    parser.add_argument("--disable-gemini", action="store_true", help="Vô hiệu hóa Gemini API, bỏ qua bước dịch SRT")
    parser.add_argument("--original-volume", "-ov", type=float, default=0.2, help="Original video volume (0.0=mute, 0.2=standard ducking, 1.0=full volume)")
    parser.add_argument("--force-translate", action="store_true", help="Force re-translation of all segments with Gemini")
    parser.add_argument("--render-mode", "-rm", choices=["full", "sub_only", "voice_only"], default="full", help="Output mode: 'full' (voice+subs), 'sub_only' (subtitles only, no voice), 'voice_only' (voice only, no subs)")
    parser.add_argument("--enable-ocr", type=lambda x: str(x).lower() in ['true', '1', 'yes'], default=True, help="Enable Video OCR subtitle priority (default: True)")
    parser.add_argument("--no-ocr", action="store_true", help="Explicitly disable Video OCR")
    parser.add_argument("--blur-original", type=lambda x: str(x).lower() in ['true', '1', 'yes'], default=True, help="Automatically blur detected original subtitle zone (default: True)")
    parser.add_argument("--no-blur", action="store_true", help="Disable blurring of original subtitle zone")
    parser.add_argument("--blur-box", default=None, help="Pre-detected subtitle blur box JSON: {x,y,w,h}")
    parser.add_argument("--auto-font-size", type=lambda x: str(x).lower() in ['true', '1', 'yes'], default=True, help="Automatically scale font size to match OCR-scanned text height")
    parser.add_argument("--no-auto-font-size", action="store_true", help="Disable automatic font size from OCR")
    parser.add_argument("--whisper-model", default=os.environ.get("WHISPER_MODEL", "large-v3-turbo"), help="Faster-Whisper model size (small, medium, large-v3-turbo, large-v3, default: large-v3)")
    parser.add_argument("--gemini-model", default=os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"), help="Google Gemini translation model")
    parser.add_argument("--stt-engine", default=os.environ.get("STT_ENGINE", "hybrid"), choices=["hybrid", "sensevoice", "whisper"], help="STT engine (hybrid, sensevoice, whisper, default: hybrid)")
    parser.add_argument("--bgm-mode", default="ducking", help="Chế độ xử lý nhạc nền (ducking: hạ âm lượng nhạc gốc)")
    parser.add_argument("--series-context", default=None, help="Context/summary from previous episodes of the series")

    args = parser.parse_args()

    if args.mode == "transcribe":
        run_transcribe_mode(args)
        return

    if args.mode == "preview_tts":
        run_preview_tts(args)
        return

    if args.mode == "translate":
        run_translate_mode(args)
        return

    # Full mode
    if not args.source:
        print("[Error] --source is required for full pipeline mode", file=sys.stderr)
        sys.exit(1)

    custom_style_obj = json.loads(args.custom_style) if args.custom_style else None
    custom_segments_obj = None
    if args.custom_segments_file and os.path.isfile(args.custom_segments_file):
        try:
            with open(args.custom_segments_file, "r", encoding="utf-8") as f:
                custom_segments_obj = json.load(f)
        except Exception as e:
            sys.stderr.write(f"[Warning] Failed to read custom-segments-file: {e}\n")
    elif args.custom_segments:
        try:
            custom_segments_obj = json.loads(args.custom_segments)
        except Exception:
            custom_segments_obj = parse_srt_text(args.custom_segments)

    blur_box_obj = json.loads(args.blur_box) if args.blur_box else None

    use_ocr = not args.no_ocr and args.enable_ocr
    use_blur = not args.no_blur and args.blur_original
    use_gemini = not args.disable_gemini and os.environ.get("GEMINI_ENABLED", "").lower() not in ("false", "0", "no")
    use_auto_font_size = not args.no_auto_font_size and args.auto_font_size

    config = JobConfig(
        video_source=args.source,
        voice_id=args.voice,
        sub_style=args.style,
        font_scale=args.font_scale,
        custom_sub_style=custom_style_obj,
        custom_segments=custom_segments_obj,
        output_path=args.out,
        gemini_api_key=args.api_key,
        enable_gemini=use_gemini,
        original_volume=args.original_volume,
        force_translate=args.force_translate,
        render_mode=args.render_mode,
        enable_ocr=use_ocr,
        blur_original_sub=use_blur,
        blur_box=blur_box_obj,
        auto_font_size=use_auto_font_size,
        whisper_model=args.whisper_model,
        gemini_model=args.gemini_model,
        stt_engine=args.stt_engine,
        bgm_mode=args.bgm_mode,
        series_context=args.series_context,
    )

    print(f"\n=== Bắt đầu tiến trình HaruAI cho: {args.source} ===")
    result = run_pipeline(config)

    if result.success:
        print(f"\n Thành công! Video đã lưu tại: {result.output_path}")
        if result.srt_path:
            print(f" File phụ đề tiếng Việt SRT: {result.srt_path}")
        if result.original_srt_path:
            print(f" File phụ đề âm thanh gốc SRT: {result.original_srt_path}")
        print(f" Số câu phụ đề: {result.segment_count}")
        print(f" Thời gian xử lý: {result.duration}s\n")
    else:
        sys.stderr.write(f"\n[Worker Error] Thất bại: {result.error}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
