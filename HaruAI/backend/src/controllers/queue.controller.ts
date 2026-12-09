import { Request, Response, NextFunction } from 'express';
import { queueService } from '../services/queue.service';
import { extractCleanVideoUrls } from '../utils/urlSanitizer';

export class QueueController {
  async cleanUrls(req: Request, res: Response, next: NextFunction) {
    try {
      const { text } = req.body;
      const urls = extractCleanVideoUrls(text || '');
      res.json({
        success: true,
        count: urls.length,
        urls,
      });
    } catch (err) {
      next(err);
    }
  }

  async batchEnqueue(req: Request, res: Response, next: NextFunction) {
    try {
      const {
        seriesName,
        urls,
        startEpisode,
        renderMode,
        subStyle,
        voiceId,
        fontSize,
        fontScale,
        originalVolume,
        autoStart,
      } = req.body;

      const result = await queueService.enqueueBatch({
        seriesName,
        urls,
        startEpisode: startEpisode ? parseInt(startEpisode, 10) : 1,
        renderMode,
        subStyle,
        voiceId,
        fontSize: fontSize ? parseFloat(fontSize) : undefined,
        fontScale: fontScale ? parseFloat(fontScale) : 1.0,
        originalVolume: originalVolume !== undefined ? parseFloat(originalVolume) : 0.2,
        autoStart: autoStart === true || autoStart === 'true',
      });

      if (!result.success) {
        return res.status(400).json(result);
      }

      res.status(201).json(result);
    } catch (err) {
      next(err);
    }
  }

  async startQueue(req: Request, res: Response, next: NextFunction) {
    try {
      const result = await queueService.startQueue();
      res.json({ success: true, data: result });
    } catch (err) {
      next(err);
    }
  }

  async pauseQueue(req: Request, res: Response, next: NextFunction) {
    try {
      const result = queueService.pauseQueue();
      res.json({ success: true, data: result });
    } catch (err) {
      next(err);
    }
  }

  async getStatus(req: Request, res: Response, next: NextFunction) {
    try {
      const status = await queueService.getQueueStatus();
      res.json({ success: true, data: status });
    } catch (err) {
      next(err);
    }
  }

  async clearPending(req: Request, res: Response, next: NextFunction) {
    try {
      const count = await queueService.clearPendingQueue();
      res.json({ success: true, message: `Đã xóa ${count} tác vụ đang chờ trong hàng đợi.` });
    } catch (err) {
      next(err);
    }
  }

  async deleteJob(req: Request, res: Response, next: NextFunction) {
    try {
      const id = String(req.params.id);
      const success = await queueService.deleteJob(id);
      if (!success) {
        return res.status(404).json({ success: false, error: 'Không tìm thấy tác vụ.' });
      }
      res.json({ success: true, message: 'Đã xóa tác vụ khỏi hàng đợi.' });
    } catch (err) {
      next(err);
    }
  }

  async updateJob(req: Request, res: Response, next: NextFunction) {
    try {
      const id = String(req.params.id);
      const { episodeNumber, sourceUrl, seriesName } = req.body;
      const updated = await queueService.updateJob(id, {
        episodeNumber: episodeNumber !== undefined ? parseInt(episodeNumber, 10) : undefined,
        sourceUrl,
        seriesName,
      });
      if (!updated) {
        return res.status(404).json({ success: false, error: 'Không tìm thấy tác vụ để cập nhật.' });
      }
      res.json({ success: true, data: updated });
    } catch (err) {
      next(err);
    }
  }
}

export const queueController = new QueueController();

