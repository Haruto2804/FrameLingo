import { Request, Response, NextFunction } from 'express';
import { videoJobService } from '../services/job.service';

export class VideoJobController {
  async listJobs(req: Request, res: Response, next: NextFunction) {
    try {
      const userId = (req.query.userId as string) || 'usr_test_1';
      const jobs = await videoJobService.listUserJobs(userId);
      res.json({ success: true, data: jobs });
    } catch (err) {
      next(err);
    }
  }

  async createJob(req: Request, res: Response, next: NextFunction) {
    try {
      const { userId, sourceUrl, voiceId, subStyle, fontScale, customSubStyle, segments, bgmMode, originalVolume, renderMode, costCredits, enableOcr, blurOriginalSub, blurBox, autoFontSize, forceTranslate, geminiModel, gemini_model, preferredModel } = req.body;
      const targetUserId = userId || 'usr_test_1';

      if (!sourceUrl) {
        return res.status(400).json({ success: false, error: 'sourceUrl is required' });
      }

      let parsedCustomStyle = typeof customSubStyle === 'string' ? JSON.parse(customSubStyle) : customSubStyle;
      const rawFontSize = req.body.fontSize || req.body.font_size;
      if (rawFontSize) {
        parsedCustomStyle = parsedCustomStyle || {};
        parsedCustomStyle.font_size = parseFloat(rawFontSize);
        parsedCustomStyle.auto_font_size = false;
      }
      const rawFontScale = fontScale || req.body.font_scale;
      const parsedFontScale = rawFontScale ? parseFloat(rawFontScale) : 1.0;
      const parsedSegments = typeof segments === 'string' ? JSON.parse(segments) : segments;
      const parsedOriginalVolume = originalVolume !== undefined ? parseFloat(originalVolume) : 0.2;
      const validatedRenderMode = ['full', 'sub_only', 'voice_only', 'transcribe_only'].includes(renderMode) ? renderMode : 'full';
      const parsedBlurBox = typeof blurBox === 'string' ? JSON.parse(blurBox) : blurBox;

      const result = await videoJobService.createJob({
        userId: targetUserId,
        sourceUrl,
        voiceId,
        subStyle,
        fontScale: parsedFontScale,
        customSubStyle: parsedCustomStyle,
        segments: parsedSegments,
        bgmMode,
        originalVolume: parsedOriginalVolume,
        renderMode: validatedRenderMode,
        costCredits,
        enableOcr: enableOcr !== undefined ? (enableOcr === true || enableOcr === 'true') : true,
        blurOriginalSub: blurOriginalSub !== undefined ? (blurOriginalSub === true || blurOriginalSub === 'true') : true,
        blurBox: parsedBlurBox,
        autoFontSize: autoFontSize !== undefined ? (autoFontSize === true || autoFontSize === 'true') : true,
        forceTranslate: forceTranslate !== undefined ? (forceTranslate === true || forceTranslate === 'true') : false,
      });

      if (!result.success) {
        return res.status(402).json({ success: false, error: result.error }); // 402 Payment Required
      }

      res.status(201).json({
        success: true,
        data: result.job,
        message: 'Tạo tác vụ dịch video thành công. Đã trừ xu và đưa vào hàng đợi.',
      });
    } catch (err) {
      next(err);
    }
  }

  async uploadVideo(req: Request, res: Response, next: NextFunction) {
    try {
      const hasUrl = Boolean(req.body && (req.body.sourceUrl || req.body.url || req.body.source));
      if (!req.file && !hasUrl) {
        return res.status(400).json({ success: false, error: 'No video file or sourceUrl provided' });
      }

      const userId = (req.body.userId as string) || 'usr_test_1';
      const voiceId = (req.body.voiceId || req.body.voice_id as string) || 'vi-VN-HoaiMyNeural';
      const subStyle = (req.body.subStyle || req.body.sub_style as string) || 'tiktok_yellow';
      const rawFontScale = req.body.fontScale || req.body.font_scale;
      const fontScale = rawFontScale ? parseFloat(rawFontScale) : 1.0;
      let customSubStyle = req.body.customSubStyle
        ? (typeof req.body.customSubStyle === 'string' ? JSON.parse(req.body.customSubStyle) : req.body.customSubStyle)
        : undefined;

      const rawFontSize = req.body.fontSize || req.body.font_size;
      if (rawFontSize) {
        customSubStyle = customSubStyle || {};
        customSubStyle.font_size = parseFloat(rawFontSize);
        customSubStyle.auto_font_size = false;
      }
      const isFromBot = req.path.includes('/bot') || req.body.source === 'bot';
      // If from Bot: strictly ignore any incoming segments, guarantee full Whisper STT -> Gemini Translate -> Hardsub pipeline
      const segments = isFromBot
        ? undefined
        : (req.body.segments
          ? (typeof req.body.segments === 'string' ? JSON.parse(req.body.segments) : req.body.segments)
          : undefined);
      const seriesContext = req.body.seriesContext 
        || req.body.series_context 
        || req.body.seriesMemory 
        || req.body.series_memory 
        || req.body.memory 
        || req.body.context 
        || undefined;
      const bgmMode = (req.body.bgmMode as string) || 'ducking';
      const originalVolume = req.body.originalVolume !== undefined ? parseFloat(req.body.originalVolume) : 0.2;
      const renderMode = ['full', 'sub_only', 'voice_only', 'transcribe_only'].includes(req.body.renderMode) ? req.body.renderMode : 'full';
      const enableOcr = req.body.enableOcr !== undefined ? (req.body.enableOcr === true || req.body.enableOcr === 'true') : true;
      const blurOriginalSub = req.body.blurOriginalSub !== undefined ? (req.body.blurOriginalSub === true || req.body.blurOriginalSub === 'true') : true;
      const blurBox = req.body.blurBox ? (typeof req.body.blurBox === 'string' ? JSON.parse(req.body.blurBox) : req.body.blurBox) : undefined;
      const autoFontSize = req.body.autoFontSize !== undefined ? (req.body.autoFontSize === true || req.body.autoFontSize === 'true') : true;
      const forceTranslate = isFromBot ? true : (req.body.forceTranslate !== undefined ? (req.body.forceTranslate === true || req.body.forceTranslate === 'true') : false);
      const geminiModel = req.body.geminiModel || req.body.gemini_model || req.body.preferredModel || undefined;
      const whisperModel = req.body.whisperModel || req.body.whisper_model || undefined;
      const filePath = req.file ? req.file.path : (req.body.sourceUrl || req.body.url || req.body.source);
      if (!filePath) {
        return res.status(400).json({ success: false, error: 'File video hoặc link video (sourceUrl) là bắt buộc' });
      }

      const result = await videoJobService.createJob({
        userId,
        sourceUrl: filePath,
        voiceId,
        subStyle,
        fontScale,
        customSubStyle,
        segments,
        bgmMode,
        originalVolume,
        renderMode,
        costCredits: isFromBot ? 0 : 10,
        enableOcr,
        blurOriginalSub,
        blurBox,
        autoFontSize,
        forceTranslate,
        geminiModel,
        sttEngine: req.body.sttEngine || req.body.stt_engine || 'hybrid',
        whisperModel,
        seriesContext,
      });

      if (!result.success) {
        return res.status(402).json({ success: false, error: result.error });
      }

      res.status(201).json({
        success: true,
        data: result.job,
        message: 'Tải lên video thành công và bắt đầu tiến trình xử lý!',
      });
    } catch (err) {
      next(err);
    }
  }

  async getJobStatus(req: Request, res: Response, next: NextFunction) {
    try {
      const id = req.params.id as string;
      const job = await videoJobService.getJob(id);
      if (!job) {
        return res.status(404).json({ success: false, error: 'Job not found' });
      }
      res.json({ success: true, data: job });
    } catch (err) {
      next(err);
    }
  }

  async updateJobResult(req: Request, res: Response, next: NextFunction) {
    try {
      const id = req.params.id as string;
      const { status, outputUrl, errorMessage } = req.body;

      if (status === 'COMPLETED') {
        const job = await videoJobService.completeJob(id, outputUrl || '');
        return res.json({ success: true, data: job });
      } else if (status === 'FAILED') {
        const job = await videoJobService.failJob(id, errorMessage || 'Unknown worker error');
        return res.json({ success: true, data: job, message: 'Đã cập nhật lỗi và hoàn Xu cho khách hàng.' });
      }

      res.status(400).json({ success: false, error: 'Invalid status update' });
    } catch (err) {
      next(err);
    }
  }

  async cancelJob(req: Request, res: Response, next: NextFunction) {
    try {
      const id = req.params.id as string;
      await videoJobService.cancelJob(id);
      res.json({ success: true, message: 'Đã hủy tác vụ thành công và hoàn xu.' });
    } catch (err) {
      next(err);
    }
  }

  async transcribeVideo(req: Request, res: Response, next: NextFunction) {
    try {
      let sourceUrl = req.body.sourceUrl;
      if (req.file) {
        sourceUrl = req.file.path;
      }
      if (!sourceUrl) {
        return res.status(400).json({ success: false, error: 'sourceUrl hoặc file video là bắt buộc để bóc băng âm thanh' });
      }

      const enableOcr = req.body.enableOcr !== undefined ? (req.body.enableOcr === true || req.body.enableOcr === 'true') : true;
      const isAsync = req.body.async === true || req.body.async === 'true' || req.query.async === 'true';

      const jobId = `stt_${Date.now()}_${Math.random().toString(36).substring(7)}`;

      if (isAsync) {
        // Run transcribe in background and return jobId for live progress polling
        videoJobService.transcribeAudio(sourceUrl, enableOcr, jobId).catch((err) => {
          console.error(`[Transcribe Async Error] Job ${jobId}:`, err);
        });

        return res.json({
          success: true,
          data: {
            jobId,
            status: 'PROCESSING',
          },
          message: 'Đã khởi tạo tác vụ bóc băng & quét OCR!',
        });
      }

      // Synchronous execution fallback
      const result = await videoJobService.transcribeAudio(sourceUrl, enableOcr, jobId);
      if (!result.success) {
        return res.status(500).json({ success: false, error: result.error });
      }

      res.json({
        success: true,
        data: {
          jobId,
          segments: result.segments,
          srtContent: result.srtContent,
          srtUrl: result.srtUrl,
          blurBox: result.blurBox,
          ocrDetected: result.ocrDetected,
        },
        message: result.ocrDetected
          ? 'Đã nhận diện chữ trên video bằng Video OCR!'
          : 'Bóc băng âm thanh thành công qua Faster-Whisper!',
      });
    } catch (err) {
      next(err);
    }
  }

  async translateSegments(req: Request, res: Response, next: NextFunction) {
    try {
      const { segments } = req.body;
      const parsedSegments = typeof segments === 'string' ? JSON.parse(segments) : segments;

      if (!parsedSegments || !Array.isArray(parsedSegments) || parsedSegments.length === 0) {
        return res.status(400).json({ success: false, error: 'segments mảng là bắt buộc để dịch thuật' });
      }

      const result = await videoJobService.translateSegments(parsedSegments);
      if (!result.success) {
        return res.status(500).json({ success: false, error: result.error });
      }

      res.json({
        success: true,
        data: {
          segments: result.segments,
          srtContent: result.srtContent,
          skipped: result.skipped || false,
        },
        message: result.skipped
          ? 'Gemini API đang tắt trong cấu hình: Bỏ qua bước dịch SRT.'
          : 'Dịch phụ đề thành công qua Gemini Flash API!',
      });
    } catch (err) {
      next(err);
    }
  }

  async splitVideo(req: Request, res: Response, next: NextFunction) {
    try {
      let sourceUrl = req.body.sourceUrl;
      if (req.file) {
        sourceUrl = req.file.path;
      }
      if (!sourceUrl) {
        return res.status(400).json({ success: false, error: 'sourceUrl hoặc file video tải lên là bắt buộc' });
      }

      const partDuration = req.body.partDuration ? parseFloat(req.body.partDuration) : 90;
      const result = await videoJobService.splitVideo(sourceUrl, partDuration);

      if (!result.success) {
        return res.status(500).json({ success: false, error: result.error });
      }

      res.json({
        success: true,
        data: result,
        message: `Đã cắt video thành công thành ${result.parts?.length} phần (mỗi phần tối đa ${result.partDuration}s)!`,
      });
    } catch (err) {
      next(err);
    }
  }

  async deleteJob(req: Request, res: Response, next: NextFunction) {
    try {
      const id = String(req.params.id);
      const success = await videoJobService.deleteJob(id);
      if (!success) {
        return res.status(404).json({ success: false, error: 'Không tìm thấy video để xoá' });
      }
      res.json({ success: true, message: 'Đã xoá video khỏi kho thành công!' });
    } catch (err) {
      next(err);
    }
  }
}


export const videoJobController = new VideoJobController();
