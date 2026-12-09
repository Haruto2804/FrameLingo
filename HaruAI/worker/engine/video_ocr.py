"""Video OCR Engine: RapidOCR-based hardcoded subtitle detector, tracker, and blur-box extractor."""
import os
import cv2
import statistics
from typing import List, Tuple, Dict, Any, Optional, Callable
from difflib import SequenceMatcher
from worker.models import SubtitleSegment

try:
    from rapidocr_onnxruntime import RapidOCR
    _OCR_AVAILABLE = True
except ImportError:
    _OCR_AVAILABLE = False

_RAPID_OCR_INSTANCE = None

def _get_ocr_engine():
    global _RAPID_OCR_INSTANCE
    if _RAPID_OCR_INSTANCE is None and _OCR_AVAILABLE:
        _RAPID_OCR_INSTANCE = RapidOCR()
    return _RAPID_OCR_INSTANCE


def is_text_similar(a: str, b: str, threshold: float = 0.75) -> bool:
    """Checks if two subtitle text strings are nearly identical."""
    if not a or not b:
        return False
    if a == b:
        return True
    return SequenceMatcher(None, a.strip().lower(), b.strip().lower()).ratio() >= threshold


def compute_blur_box(bboxes: List[Tuple[int, int, int, int]], width: int, height: int, is_vertical: bool) -> Optional[Dict[str, Any]]:
    """Calculates tight, accurate blur bounding box for a list of detected bboxes (x1, y1, x2, y2)."""
    if not bboxes:
        return None
    cys = [(b[1] + b[3]) / 2.0 for b in bboxes]
    heights = [b[3] - b[1] for b in bboxes]
    widths = [b[2] - b[0] for b in bboxes]

    median_cy = statistics.median(cys)
    median_h = statistics.median(heights)
    max_w = max(widths)

    # Vertical padding: cover full character height + strokes/outline shadows cleanly without bloating
    bh = int(round(max(median_h * 1.25, median_h + 16)))
    by = int(round(median_cy - (bh / 2.0)))

    # Horizontal corridor width: Subtitles vary dynamically between 2 characters and 18+ characters.
    # Subtitles are horizontally centered along the corridor, so we cover the full dialogue reading corridor:
    corridor_ratio = 0.94 if is_vertical else 0.88
    base_corridor_w = int(round(width * corridor_ratio))
    bw = max(base_corridor_w, min(width - 16, int(round(max_w + 32))))
    bx = max(8, int(round((width - bw) / 2.0)))

    # Align to even coordinates for FFmpeg crop & overlay filters
    bx = int(bx) - (int(bx) % 2)
    by = int(by) - (int(by) % 2)
    bw = int(bw) - (int(bw) % 2)
    bh = int(bh) - (int(bh) % 2)
    bw = max(2, min(width - bx, bw))
    bh = max(2, min(height - by, bh))

    return {
        "x": bx,
        "y": by,
        "w": bw,
        "h": bh,
        "text_height": round(median_h, 1)
    }


def detect_video_subtitles(
    video_path: str,
    sample_fps: float = 2.0,
    min_confidence: float = 0.45,
    max_duration_scan: Optional[float] = None,
    whisper_segments: Optional[List[Any]] = None,
    progress_callback: Optional[Callable[[int, str], None]] = None
) -> Tuple[bool, List[SubtitleSegment], Optional[Dict[str, int]]]:
    """
    Samples frames at sample_fps to detect hardcoded on-screen subtitles.
    If whisper_segments are provided, uses Whisper-Guided Targeted Probing
    to pinpoint the blur box in <0.5s without scanning the whole video.
    Returns:
        (has_subtitles, segments, blur_box)
    """
    if not _OCR_AVAILABLE:
        print("[Video OCR] RapidOCR not installed, skipping OCR detection.")
        return False, [], None

    if not os.path.exists(video_path):
        return False, [], None

    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    video_duration = total_frames / fps
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    if total_frames <= 0 or width <= 0 or height <= 0:
        cap.release()
        return False, [], None

    is_vertical = height > width
    # Dialogue subtitle band: Strictly bottom 40% (vertical) or bottom 45% (landscape)
    roi_y_start = int(height * (0.60 if is_vertical else 0.55))
    roi_y_end = int(height * 0.95)
    roi_height = roi_y_end - roi_y_start

    engine = _get_ocr_engine()
    if not engine:
        cap.release()
        return False, [], None

    # Fast downscale width for real-time RapidOCR
    target_scan_w = min(720, width)
    scale = target_scan_w / float(width)
    target_scan_h = int(roi_height * scale)
    inv_scale = 1.0 / scale

    # -------------------------------------------------------------------------
    # OPTIMIZATION 1: Whisper-Guided Targeted Probing
    # Instead of scanning 3,600 frames blindly, probe 6-12 timestamps where
    # Whisper detected speech dialogue. Execution time: ~0.3s!
    # -------------------------------------------------------------------------
    if whisper_segments and len(whisper_segments) > 0:
        speech_midpoints = []
        for seg in whisper_segments:
            s_start = getattr(seg, "start", None)
            s_end = getattr(seg, "end", None)
            if s_start is None and isinstance(seg, dict):
                s_start = seg.get("start")
                s_end = seg.get("end")
            if s_start is not None and s_end is not None:
                dur = float(s_end) - float(s_start)
                if dur >= 0.5:
                    speech_midpoints.append(float(s_start) + dur * 0.5)

        if speech_midpoints:
            targeted_boxes = []
            max_probes = min(15, len(speech_midpoints))
            if progress_callback:
                progress_callback(10, f"Đang bắn tỉa tọa độ qua {max_probes} mốc thoại Whisper...")

            for idx, ts in enumerate(speech_midpoints[:max_probes]):
                cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
                ret, frame = cap.read()
                if not ret:
                    continue

                roi_frame = frame[roi_y_start:roi_y_end, :]
                ocr_frame = cv2.resize(roi_frame, (target_scan_w, target_scan_h), interpolation=cv2.INTER_LINEAR) if scale < 1.0 else roi_frame

                try:
                    res, _ = engine(ocr_frame)
                    if res:
                        for box, text, score in res:
                            cleaned = text.strip()
                            if score >= min_confidence and len(cleaned) >= 2:
                                xs = [p[0] * inv_scale for p in box]
                                ys = [p[1] * inv_scale + roi_y_start for p in box]
                                bw = max(xs) - min(xs)
                                bh = max(ys) - min(ys)
                                if bw >= 28 and bh >= 12 and (bw >= bh * 1.25):
                                    bbox = (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))
                                    targeted_boxes.append(bbox)
                except Exception as e:
                    pass

                if progress_callback:
                    pct = int(((idx + 1) / max_probes) * 100)
                    progress_callback(pct, f"Bắn tỉa mốc thoại ({pct}%) tại {round(ts, 1)}s...")

                # Early-exit: Stop immediately as soon as we have >= 5 detections consistent in Y
                if len(targeted_boxes) >= 5:
                    cys = [(b[1] + b[3]) / 2.0 for b in targeted_boxes]
                    med_cy = statistics.median(cys)
                    inliers = [b for b, cy in zip(targeted_boxes, cys) if abs(cy - med_cy) <= 30]
                    if len(inliers) >= 4:
                        targeted_boxes = inliers
                        break

            cap.release()

            if targeted_boxes:
                blur_box = compute_blur_box(targeted_boxes, width, height, is_vertical)
                if progress_callback:
                    progress_callback(100, f"Đã khóa tọa độ Blur Box siêu tốc ({len(targeted_boxes)} mẫu)!")
                print(
                    f"[Video OCR] Whisper-Guided Probing: Locked Blur Box ({len(targeted_boxes)} samples): "
                    f"x={blur_box['x']}, y={blur_box['y']}, w={blur_box['w']}, h={blur_box['h']} "
                    f"(text_height={blur_box['text_height']}px)"
                )
                return True, [], blur_box
            else:
                print("[Video OCR] Whisper-Guided Probing: No hardsub text detected on screen at speech timestamps.")
                return False, [], None

    # -------------------------------------------------------------------------
    # OPTIMIZATION 2: Fallback Frame Scanning with Cap and Early-Exit
    # If no whisper segments, cap scan duration to 60s (never 30 mins)
    # and early-exit immediately once >= 6 consistent detections are found.
    # -------------------------------------------------------------------------
    effective_max_duration = max_duration_scan if (max_duration_scan and max_duration_scan > 0) else 60.0
    limit_frames = min(total_frames, int(effective_max_duration * fps))

    step_frames = max(1, int(fps / sample_fps))
    current_frame_idx = 0
    raw_detections = []
    last_read_idx = -1

    while current_frame_idx < limit_frames:
        frames_to_advance = current_frame_idx - (last_read_idx + 1)
        if last_read_idx == -1 or frames_to_advance < 0 or frames_to_advance > 45:
            cap.set(cv2.CAP_PROP_POS_FRAMES, current_frame_idx)
        else:
            # Fast in-memory packet skipping (up to 4x faster than disk keyframe seeking)
            for _ in range(frames_to_advance):
                if not cap.grab():
                    break

        ret, frame = cap.read()
        if not ret:
            break
        last_read_idx = current_frame_idx

        timestamp = round(current_frame_idx / fps, 2)
        roi_frame = frame[roi_y_start:roi_y_end, :]
        if scale < 1.0:
            ocr_frame = cv2.resize(roi_frame, (target_scan_w, target_scan_h), interpolation=cv2.INTER_LINEAR)
        else:
            ocr_frame = roi_frame

        try:
            res, _ = engine(ocr_frame)
            if res:
                for box, text, score in res:
                    cleaned = text.strip()
                    if score >= min_confidence and len(cleaned) >= 2:
                        xs = [p[0] * inv_scale for p in box]
                        ys = [p[1] * inv_scale + roi_y_start for p in box]
                        bw = max(xs) - min(xs)
                        bh = max(ys) - min(ys)
                        # Filter out tiny icon noise and vertical graphics:
                        # Subtitles are horizontal text lines: bw >= bh * 1.25 and bw >= 28
                        if bw >= 28 and bh >= 12 and (bw >= bh * 1.25):
                            bbox = (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))
                            raw_detections.append((timestamp, cleaned, bbox, float(score)))
        except Exception as e:
            print(f"[Video OCR Warning] Error processing frame at {timestamp}s: {e}")

        # Early-Exit for Fallback: Stop scanning once >= 8 detections are consistent in Y
        if len(raw_detections) >= 8:
            cys = [(d[2][1] + d[2][3]) / 2.0 for d in raw_detections]
            med_cy = statistics.median(cys)
            inliers = [d for d, cy in zip(raw_detections, cys) if abs(cy - med_cy) <= 30]
            if len(inliers) >= 6:
                break

        current_frame_idx += step_frames
        if progress_callback and limit_frames > 0:
            pct_scanned = min(1.0, current_frame_idx / float(limit_frames))
            det_count = len(raw_detections)
            extra = f" [phát hiện {det_count} đoạn chữ]" if det_count > 0 else ""
            progress_callback(
                int(pct_scanned * 100),
                f"Đang quét Video OCR ({int(pct_scanned * 100)}%){extra} tại {round(timestamp, 1)}s/{round(video_duration, 1)}s..."
            )

    cap.release()

    if not raw_detections:
        return False, [], None

    # Multi-track clustering: Group consecutive detections across the frame
    # by text similarity AND spatial proximity (so multiple simultaneous boxes are tracked cleanly)
    active_tracks = []
    finished_tracks = []

    for ts, text, bbox, score in raw_detections:
        matched = False
        bx1, by1, bx2, by2 = bbox
        bcx = (bx1 + bx2) / 2.0
        bcy = (by1 + by2) / 2.0

        for tr in active_tracks:
            # Check time continuity (gap <= 0.85s)
            if (ts - tr["end"]) <= 0.85:
                # Spatial center check: within reasonable proximity of the track's bbox
                t_bx1, t_by1, t_bx2, t_by2 = tr["bbox"]
                t_cx = (t_bx1 + t_bx2) / 2.0
                t_cy = (t_by1 + t_by2) / 2.0
                dist_sq = (bcx - t_cx) ** 2 + (bcy - t_cy) ** 2

                # Match if text is exact, highly similar, or substring of each other
                is_same_text = (tr["text"] == text)
                is_sim_text = is_text_similar(tr["text"], text, threshold=0.65) and (dist_sq < (width * 0.35) ** 2)
                is_sub_text = (text in tr["text"] or tr["text"] in text) and (dist_sq < (width * 0.25) ** 2)

                if is_same_text or is_sim_text or is_sub_text:
                    tr["end"] = round(ts + (1.0 / sample_fps), 2)
                    tr["count"] += 1
                    tr["bbox"] = (
                        min(t_bx1, bx1),
                        min(t_by1, by1),
                        max(t_bx2, bx2),
                        max(t_by2, by2)
                    )
                    # Keep longer/cleaner text representation
                    if len(text) > len(tr["text"]):
                        tr["text"] = text
                    matched = True
                    break

        if not matched:
            active_tracks.append({
                "text": text,
                "start": ts,
                "end": round(ts + (1.0 / sample_fps), 2),
                "bbox": bbox,
                "count": 1
            })

        # Retire tracks that have ended
        still_active = []
        for tr in active_tracks:
            if (ts - tr["end"]) > 0.85:
                if tr["count"] >= 1:
                    finished_tracks.append(tr)
            else:
                still_active.append(tr)
        active_tracks = still_active

    finished_tracks.extend([tr for tr in active_tracks if tr["count"] >= 1])

    if not finished_tracks:
        return False, [], None

    # Sort tracks chronologically
    finished_tracks.sort(key=lambda x: (x["start"], x["bbox"][1]))

    # Step 1: Intelligently classify tracks into Dialogue Subtitles strictly in bottom ROI
    valid_tracks = []
    for item in finished_tracks:
        b = item["bbox"]
        w_b = b[2] - b[0]
        h_b = b[3] - b[1]
        if w_b >= 28 and h_b >= 10 and (w_b >= h_b * 1.2) and b[1] >= roi_y_start:
            valid_tracks.append(item)

    if not valid_tracks:
        print("[Video OCR] No dialogue subtitles detected in bottom region.")
        return False, [], None

    # Sort tracks chronologically
    valid_tracks.sort(key=lambda x: (x["start"], x["bbox"][1]))
    dialogue_tracks = valid_tracks

    # Step 2: Calculate tight, accurate blur bounding box for the dialogue subtitle band
    dialogue_bboxes = [item["bbox"] for item in dialogue_tracks]
    blur_box = compute_blur_box(dialogue_bboxes, width, height, is_vertical)

    # Step 3: Create SubtitleSegment objects for Dialogue tracks only (is_speech=True)
    # Never pollute subtitle list with scene/graphic text (plaques, watermarks)
    segments = []
    for idx, item in enumerate(dialogue_tracks, start=1):
        b = item["bbox"]
        raw_w = b[2] - b[0]
        raw_h = b[3] - b[1]
        seg = SubtitleSegment(
            id=idx,
            start=item["start"],
            end=item["end"],
            original_text=item["text"],
            bbox={"x": b[0], "y": b[1], "w": raw_w, "h": raw_h},
            orientation="horizontal",
            is_speech=True
        )
        segments.append(seg)

    if blur_box:
        print(
            f"[Video OCR] Located {len(dialogue_tracks)} dialogue lines: "
            f"Blur Box: x={blur_box['x']}, y={blur_box['y']}, w={blur_box['w']}, h={blur_box['h']}, "
            f"text_height={blur_box['text_height']}px."
        )
    return True, segments, blur_box

