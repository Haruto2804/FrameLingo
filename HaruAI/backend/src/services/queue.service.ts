import path from 'path';
import fs from 'fs';
import { videoJobRepository, VideoJobRepository } from '../repositories/videoJob.repository';
import { videoJobService, VideoJobService } from './job.service';
import { extractCleanVideoUrls, slugify } from '../utils/urlSanitizer';
import { VideoJob } from '../models/VideoJob';

export interface BatchEnqueueInput {
  seriesName?: string;
  urls: string | string[];
  startEpisode?: number;
  renderMode?: 'full' | 'sub_only' | 'voice_only';
  subStyle?: string;
  voiceId?: string;
  fontSize?: number;
  fontScale?: number;
  originalVolume?: number;
  autoStart?: boolean;
}

export interface SeriesMemory {
  seriesName: string;
  seriesSlug: string;
  totalEpisodes: number;
  contextSummary: string;
  episodes: Record<string, { summary: string; completedAt: string }>;
}

export class QueueService {
  private isRunning: boolean = false;
  private currentRunningJobId: string | null = null;
  private projectRoot: string;
  private seriesDir: string;

  constructor(
    private jobRepo: VideoJobRepository = videoJobRepository,
    private jobSvc: VideoJobService = videoJobService
  ) {
    this.projectRoot = path.resolve(__dirname, '../../../');
    this.seriesDir = path.resolve(__dirname, '../../public/series');
    if (!fs.existsSync(this.seriesDir)) {
      fs.mkdirSync(this.seriesDir, { recursive: true });
    }

    // Listen to job completion to trigger next job in queue automatically
    this.jobSvc.onJobFinished((job) => {
      this.handleJobFinished(job);
    });
  }

  /**
   * Cleans messy Douyin/TikTok URLs and enqueues video jobs in sequential order.
   */
  async enqueueBatch(input: BatchEnqueueInput): Promise<{
    success: boolean;
    count: number;
    seriesSlug: string;
    seriesName: string;
    jobs: VideoJob[];
    cleanedUrls: string[];
    error?: string;
  }> {
    const rawText = Array.isArray(input.urls) ? input.urls.join('\n') : input.urls;
    const cleanedUrls = extractCleanVideoUrls(rawText);

    if (cleanedUrls.length === 0) {
      return {
        success: false,
        count: 0,
        seriesSlug: '',
        seriesName: input.seriesName || '',
        jobs: [],
        cleanedUrls: [],
        error: 'Không tìm thấy đường link video Douyin/TikTok hợp lệ nào trong nội dung bạn cung cấp.',
      };
    }

    const seriesName = (input.seriesName || 'Series Douyin Phim Ngắn').trim();
    const seriesSlug = slugify(seriesName);

    // Create series directories
    const currentSeriesRawDir = path.join(this.seriesDir, seriesSlug, '01_raw');
    const currentSeriesOutputDir = path.join(this.seriesDir, seriesSlug, '02_output');
    if (!fs.existsSync(currentSeriesRawDir)) fs.mkdirSync(currentSeriesRawDir, { recursive: true });
    if (!fs.existsSync(currentSeriesOutputDir)) fs.mkdirSync(currentSeriesOutputDir, { recursive: true });

    // Initialize or load memory.json
    const memoryPath = path.join(this.seriesDir, seriesSlug, 'memory.json');
    let memory: SeriesMemory;
    if (fs.existsSync(memoryPath)) {
      try {
        memory = JSON.parse(fs.readFileSync(memoryPath, 'utf-8'));
      } catch {
        memory = {
          seriesName,
          seriesSlug,
          totalEpisodes: 0,
          contextSummary: '',
          episodes: {},
        };
      }
    } else {
      memory = {
        seriesName,
        seriesSlug,
        totalEpisodes: 0,
        contextSummary: '',
        episodes: {},
      };
      fs.writeFileSync(memoryPath, JSON.stringify(memory, null, 2), 'utf-8');
    }

    let startEp = input.startEpisode && input.startEpisode > 0 ? input.startEpisode : 0;
    if (startEp === 0) {
      const existingJobs = await this.jobRepo.findBySeriesSlug(seriesSlug);
      const maxEp = existingJobs.reduce((max, j) => Math.max(max, j.episodeNumber || 0), 0);
      startEp = maxEp + 1;
    }
    const createdJobs: VideoJob[] = [];

    const customSubStyle: any = {};
    if (input.fontSize) {
      customSubStyle.font_size = input.fontSize;
      customSubStyle.auto_font_size = false;
    }

    for (let i = 0; i < cleanedUrls.length; i++) {
      const epNum = startEp + i;
      const url = cleanedUrls[i];

      const res = await this.jobSvc.createJob({
        userId: 'usr_test_1',
        sourceUrl: url,
        voiceId: input.voiceId || 'vi-VN-HoaiMyNeural',
        subStyle: input.subStyle || 'capcut_white',
        renderMode: input.renderMode || 'sub_only',
        fontScale: input.fontScale || 1.0,
        customSubStyle: Object.keys(customSubStyle).length > 0 ? customSubStyle : undefined,
        originalVolume: input.originalVolume !== undefined ? input.originalVolume : 0.2,
        seriesName,
        seriesSlug,
        episodeNumber: epNum,
        isBatch: true,
        autoStart: false, // Enqueue only!
        costCredits: 0, // Free batch processing for bot & studio
      });

      if (res.success && res.job) {
        createdJobs.push(res.job);
      }
    }

    // Update total episodes in memory.json
    memory.totalEpisodes = Math.max(memory.totalEpisodes, startEp + cleanedUrls.length - 1);
    fs.writeFileSync(memoryPath, JSON.stringify(memory, null, 2), 'utf-8');

    if (input.autoStart) {
      this.startQueue();
    }

    return {
      success: true,
      count: createdJobs.length,
      seriesSlug,
      seriesName,
      jobs: createdJobs,
      cleanedUrls,
    };
  }

  /**
   * Starts the sequential queue runner.
   */
  async startQueue(): Promise<{ isRunning: boolean; currentJobId: string | null; message: string }> {
    if (this.isRunning) {
      return {
        isRunning: true,
        currentJobId: this.currentRunningJobId,
        message: 'Hàng đợi đang trong trạng thái xử lý tuần tự.',
      };
    }

    this.isRunning = true;
    console.log('[Queue] Started sequential batch runner.');
    this.processNext();

    return {
      isRunning: true,
      currentJobId: this.currentRunningJobId,
      message: 'Đã kích hoạt hàng đợi tuần tự. Đang chạy tác vụ đầu tiên.',
    };
  }

  /**
   * Pauses the queue. Current active job will finish, but next job won't start.
   */
  pauseQueue(): { isRunning: boolean; currentJobId: string | null; message: string } {
    this.isRunning = false;
    console.log('[Queue] Paused sequential batch runner.');
    return {
      isRunning: false,
      currentJobId: this.currentRunningJobId,
      message: 'Đã tạm dừng hàng đợi. Video đang xử lý hiện tại sẽ hoàn tất trước khi dừng hẳn.',
    };
  }

  /**
   * Picks the next job from QUEUED status and executes it with series context injection.
   */
  private async processNext(): Promise<void> {
    if (!this.isRunning) return;

    const nextJob = await this.jobRepo.findNextQueuedJob();
    if (!nextJob) {
      this.isRunning = false;
      this.currentRunningJobId = null;
      console.log('[Queue] Tất cả các tác vụ trong hàng đợi đã hoàn tất 100%!');
      return;
    }

    this.currentRunningJobId = nextJob.id;
    console.log(`[Queue] Bắt đầu xử lý Job ${nextJob.id} (Tập ${nextJob.episodeNumber || '?'}, Series: ${nextJob.seriesName || 'N/A'})...`);

    // Inject Series Context Memory if available
    if (nextJob.seriesSlug) {
      const memoryPath = path.join(this.seriesDir, nextJob.seriesSlug, 'memory.json');
      if (fs.existsSync(memoryPath)) {
        try {
          const memory: SeriesMemory = JSON.parse(fs.readFileSync(memoryPath, 'utf-8'));
          let accumulatedContext = `=== BỐI CẢNH SERIES: ${memory.seriesName} ===\n`;
          if (nextJob.episodeNumber) {
            accumulatedContext += `Tập hiện tại đang dịch: Tập ${nextJob.episodeNumber}\n`;
          }

          // Gather summaries of all previous episodes in order
          const prevSummaries: string[] = [];
          const epKeys = Object.keys(memory.episodes || {}).sort((a, b) => parseInt(a) - parseInt(b));
          for (const epKey of epKeys) {
            if (!nextJob.episodeNumber || parseInt(epKey) < nextJob.episodeNumber) {
              prevSummaries.push(`- Tập ${epKey}: ${memory.episodes[epKey].summary}`);
            }
          }

          if (prevSummaries.length > 0) {
            accumulatedContext += `Tóm tắt các tập trước đó:\n${prevSummaries.join('\n')}\n`;
          }

          nextJob.seriesContext = accumulatedContext;
        } catch (e) {
          console.warn('[Queue] Failed to inject series memory:', e);
        }
      }
    }

    await this.jobSvc.executeJob(nextJob.id);
  }

  /**
   * Handler triggered when a job finishes (either COMPLETED or FAILED).
   */
  private async handleJobFinished(job: VideoJob): Promise<void> {
    if (job.id === this.currentRunningJobId) {
      this.currentRunningJobId = null;

      // Update series memory.json with episode summary
      if (job.status === 'COMPLETED' && job.seriesSlug && job.episodeNumber && job.episodeSummary) {
        const memoryPath = path.join(this.seriesDir, job.seriesSlug, 'memory.json');
        try {
          let memory: SeriesMemory;
          if (fs.existsSync(memoryPath)) {
            memory = JSON.parse(fs.readFileSync(memoryPath, 'utf-8'));
          } else {
            memory = {
              seriesName: job.seriesName || 'Series',
              seriesSlug: job.seriesSlug,
              totalEpisodes: 0,
              contextSummary: '',
              episodes: {},
            };
          }

          memory.episodes[String(job.episodeNumber)] = {
            summary: job.episodeSummary,
            completedAt: new Date().toISOString(),
          };

          // Rebuild context summary
          const sortedEps = Object.keys(memory.episodes).sort((a, b) => parseInt(a) - parseInt(b));
          memory.contextSummary = sortedEps.map((ep) => `Tập ${ep}: ${memory.episodes[ep].summary}`).join('\n');

          fs.writeFileSync(memoryPath, JSON.stringify(memory, null, 2), 'utf-8');
          console.log(`[Queue] Đã lưu ký ức Tập ${job.episodeNumber} vào file memory.json của series ${job.seriesSlug}`);
        } catch (e) {
          console.warn('[Queue] Failed to save episode summary into memory.json:', e);
        }
      }

      // If queue is still running, advance to next job
      if (this.isRunning) {
        // Small 1.5s delay to let system settle and clear VRAM before next job
        setTimeout(() => {
          this.processNext();
        }, 1500);
      }
    }
  }

  /**
   * Retrieves live status of the queue.
   */
  async getQueueStatus(): Promise<{
    isRunning: boolean;
    currentRunningJobId: string | null;
    currentJob?: VideoJob | null;
    counts: {
      queued: number;
      processing: number;
      completed: number;
      failed: number;
      total: number;
    };
    jobs: VideoJob[];
  }> {
    const allJobs = await this.jobRepo.getAll();
    const batchJobs = allJobs.filter((j) => j.isBatch || j.seriesSlug);

    const counts = {
      queued: batchJobs.filter((j) => j.status === 'QUEUED').length,
      processing: batchJobs.filter((j) => j.status === 'PROCESSING').length,
      completed: batchJobs.filter((j) => j.status === 'COMPLETED').length,
      failed: batchJobs.filter((j) => j.status === 'FAILED').length,
      total: batchJobs.length,
    };

    let currentJob: VideoJob | null = null;
    if (this.currentRunningJobId) {
      currentJob = await this.jobRepo.findById(this.currentRunningJobId);
    }

    return {
      isRunning: this.isRunning,
      currentRunningJobId: this.currentRunningJobId,
      currentJob,
      counts,
      jobs: batchJobs,
    };
  }

  /**
   * Clears all pending queued jobs.
   */
  async clearPendingQueue(): Promise<number> {
    const allJobs = await this.jobRepo.getAll();
    const pendingJobs = allJobs.filter((j) => (j.isBatch || j.seriesSlug) && j.status === 'QUEUED');
    for (const job of pendingJobs) {
      await this.jobRepo.delete(job.id);
    }
    return pendingJobs.length;
  }

  /**
   * Deletes a single job from the queue.
   */
  async deleteJob(id: string): Promise<boolean> {
    const job = await this.jobRepo.findById(id);
    if (!job) return false;
    if (this.currentRunningJobId === id) {
      await this.jobSvc.cancelJob(id);
      this.currentRunningJobId = null;
    }
    return this.jobRepo.delete(id);
  }

  /**
   * Updates/edits a job's details (episode number, source URL, series name).
   */
  async updateJob(
    id: string,
    updates: { episodeNumber?: number; sourceUrl?: string; seriesName?: string }
  ): Promise<VideoJob | null> {
    const job = await this.jobRepo.findById(id);
    if (!job) return null;
    const patch: any = {};
    if (typeof updates.episodeNumber === 'number') patch.episodeNumber = updates.episodeNumber;
    if (updates.sourceUrl) patch.sourceUrl = updates.sourceUrl;
    if (updates.seriesName) {
      patch.seriesName = updates.seriesName;
      patch.seriesSlug = slugify(updates.seriesName);
    }
    return this.jobRepo.updateJobInfo(id, patch);
  }
}

export const queueService = new QueueService();

