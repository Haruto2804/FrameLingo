import fs from 'fs';
import path from 'path';
import { VideoJob, JobStatus } from '../models/VideoJob';

// Sử dụng module SQLite tích hợp sẵn trong Node.js (node:sqlite) chế độ WAL
const { DatabaseSync } = require('node:sqlite');

export class VideoJobRepository {
  private jobs: Map<string, VideoJob> = new Map();
  private storageFile: string;
  private db: any = null;
  private upsertStmt: any = null;
  private deleteStmt: any = null;
  private lastDiskSaveMs: number = 0;

  constructor() {
    const dataDir = path.join(process.cwd(), 'data');
    if (!fs.existsSync(dataDir)) {
      try {
        fs.mkdirSync(dataDir, { recursive: true });
      } catch (e) {}
    }
    this.storageFile = path.join(dataDir, 'jobs_store.json');

    const dbDir =
      process.cwd().toLowerCase().includes('onedrive') && process.env.LOCALAPPDATA
        ? path.join(process.env.LOCALAPPDATA, 'HaruAI_Cache')
        : dataDir;
    try {
      fs.mkdirSync(dbDir, { recursive: true });
      const dbPath = path.join(dbDir, 'haru_jobs.db');
      this.db = new DatabaseSync(dbPath);
      this.db.exec(`
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = NORMAL;
        PRAGMA busy_timeout = 5000;
        CREATE TABLE IF NOT EXISTS video_jobs (
          id TEXT PRIMARY KEY,
          status TEXT,
          updated_at INTEGER,
          payload TEXT NOT NULL
        );
      `);
      this.upsertStmt = this.db.prepare(
        'INSERT OR REPLACE INTO video_jobs (id, status, updated_at, payload) VALUES (?, ?, ?, ?)'
      );
      this.deleteStmt = this.db.prepare('DELETE FROM video_jobs WHERE id = ?');
    } catch (e) {
      console.warn('[VideoJobRepository] Không thể khởi tạo SQLite, dùng JSON fallback:', e);
    }

    this.loadFromDisk();
  }

  private normalizeJobItem(item: any): VideoJob | null {
    if (!item || !item.id) return null;
    item.createdAt = new Date(item.createdAt);
    if (item.startedAt) item.startedAt = new Date(item.startedAt);
    if (item.completedAt) item.completedAt = new Date(item.completedAt);
    if (item.status === 'PROCESSING') {
      item.status = 'FAILED';
      item.errorMessage = 'Tiến trình bị gián đoạn do hệ thống khởi động lại. Bạn có thể bấm Thử Lại (Retry).';
      item.completedAt = new Date();
    }
    return item as VideoJob;
  }

  private loadFromDisk() {
    if (this.db) {
      try {
        const rows = this.db.prepare('SELECT payload FROM video_jobs').all() as Array<{ payload: string }>;
        if (rows && rows.length > 0) {
          for (const r of rows) {
            try {
              const parsed = this.normalizeJobItem(JSON.parse(r.payload));
              if (parsed) this.jobs.set(parsed.id, parsed);
            } catch {}
          }
          return;
        }
      } catch (e) {
        console.warn('[VideoJobRepository] Lỗi đọc từ SQLite:', e);
      }
    }

    const tryLoadJson = (filePath: string): boolean => {
      if (!fs.existsSync(filePath)) return false;
      try {
        const raw = fs.readFileSync(filePath, 'utf-8');
        if (!raw.trim()) return false;
        const list: any[] = JSON.parse(raw);
        for (const rawItem of list) {
          const item = this.normalizeJobItem(rawItem);
          if (item) {
            this.jobs.set(item.id, item);
            this.persistSingleJob(item);
          }
        }
        return true;
      } catch (e) {
        console.warn(`[VideoJobRepository] Lỗi đọc jobs từ ${filePath}:`, e);
        return false;
      }
    };

    const primaryOk = tryLoadJson(this.storageFile);
    if (!primaryOk) {
      const bakFile = `${this.storageFile}.bak`;
      if (tryLoadJson(bakFile)) {
        console.log('[VideoJobRepository] ✅ Khôi phục dữ liệu jobs từ .bak vào SQLite!');
      }
    }
  }

  private persistSingleJob(job: VideoJob) {
    this.lastDiskSaveMs = Date.now();
    if (this.upsertStmt) {
      try {
        this.upsertStmt.run(job.id, job.status, Date.now(), JSON.stringify(job));
        return;
      } catch (e) {
        console.warn('[VideoJobRepository] Lỗi ghi SQLite:', e);
      }
    }
    this.saveToDisk();
  }

  private saveToDisk(targetJob?: VideoJob) {
    if (targetJob && this.upsertStmt) {
      this.persistSingleJob(targetJob);
      return;
    }
    this.lastDiskSaveMs = Date.now();
    if (this.upsertStmt) {
      try {
        for (const j of this.jobs.values()) {
          this.upsertStmt.run(j.id, j.status, Date.now(), JSON.stringify(j));
        }
        return;
      } catch {}
    }
    try {
      const list = Array.from(this.jobs.values());
      const jsonStr = JSON.stringify(list, null, 2);
      const tmpFile = `${this.storageFile}.tmp`;
      fs.writeFileSync(tmpFile, jsonStr, 'utf-8');
      try {
        fs.renameSync(tmpFile, this.storageFile);
      } catch {
        fs.writeFileSync(this.storageFile, jsonStr, 'utf-8');
        try { fs.unlinkSync(tmpFile); } catch {}
      }
    } catch (e) {
      console.warn('[VideoJobRepository] Could not save jobs to disk:', e);
    }
  }

  async findById(id: string): Promise<VideoJob | null> {
    return this.jobs.get(id) || null;
  }

  async create(job: VideoJob): Promise<VideoJob> {
    this.jobs.set(job.id, job);
    this.persistSingleJob(job);
    return job;
  }

  async updateProgress(
    id: string,
    progress: number,
    currentStep: string,
    status?: JobStatus,
    estimatedSecondsRemaining?: number
  ): Promise<VideoJob | null> {
    const job = this.jobs.get(id);
    if (!job) return null;
    job.progress = progress;
    job.currentStep = currentStep;
    if (status) job.status = status;
    if (typeof estimatedSecondsRemaining === 'number') {
      job.estimatedSecondsRemaining = estimatedSecondsRemaining;
    }
    if (Date.now() - this.lastDiskSaveMs >= 2500 || progress >= 100) {
      this.persistSingleJob(job);
    }
    return job;
  }

  async updateStatus(
    id: string,
    status: JobStatus,
    outputUrl?: string,
    errorMessage?: string,
    srtUrl?: string,
    srtContent?: string,
    segments?: any[],
    originalSrtUrl?: string,
    originalSrtContent?: string
  ): Promise<VideoJob | null> {
    const job = this.jobs.get(id);
    if (!job) return null;
    job.status = status;
    if (outputUrl) job.outputUrl = outputUrl;
    if (errorMessage) job.errorMessage = errorMessage;
    if (srtUrl) job.srtUrl = srtUrl;
    if (srtContent) job.srtContent = srtContent;
    if (originalSrtUrl) job.originalSrtUrl = originalSrtUrl;
    if (originalSrtContent) job.originalSrtContent = originalSrtContent;
    if (segments && segments.length > 0) job.segments = segments;
    if (status === 'COMPLETED') {
      job.progress = 100;
      job.currentStep = 'Hoàn tất xử lý video!';
      job.completedAt = new Date();
      job.estimatedSecondsRemaining = 0;
    } else if (status === 'FAILED') {
      job.completedAt = new Date();
      job.estimatedSecondsRemaining = 0;
    }
    this.persistSingleJob(job);
    return job;
  }

  async updateBlurAndOcr(
    id: string,
    blurBox?: { x: number; y: number; w: number; h: number },
    ocrDetected?: boolean
  ): Promise<VideoJob | null> {
    const job = this.jobs.get(id);
    if (!job) return null;
    if (blurBox) job.blurBox = blurBox;
    if (typeof ocrDetected === 'boolean') job.ocrDetected = ocrDetected;
    this.persistSingleJob(job);
    return job;
  }

  async updateEpisodeSummary(id: string, episodeSummary: string): Promise<VideoJob | null> {
    const job = this.jobs.get(id);
    if (!job) return null;
    job.episodeSummary = episodeSummary;
    this.persistSingleJob(job);
    return job;
  }

  async updateJobInfo(
    id: string,
    updates: {
      episodeNumber?: number;
      sourceUrl?: string;
      seriesName?: string;
      seriesSlug?: string;
    }
  ): Promise<VideoJob | null> {
    const job = this.jobs.get(id);
    if (!job) return null;
    if (typeof updates.episodeNumber === 'number') job.episodeNumber = updates.episodeNumber;
    if (updates.sourceUrl) job.sourceUrl = updates.sourceUrl;
    if (updates.seriesName) job.seriesName = updates.seriesName;
    if (updates.seriesSlug) job.seriesSlug = updates.seriesSlug;
    this.persistSingleJob(job);
    return job;
  }

  async findByUserId(userId: string): Promise<VideoJob[]> {
    return Array.from(this.jobs.values())
      .filter((j) => j.userId === userId)
      .sort((a, b) => b.createdAt.getTime() - a.createdAt.getTime());
  }

  async getAll(): Promise<VideoJob[]> {
    return Array.from(this.jobs.values()).sort(
      (a, b) => b.createdAt.getTime() - a.createdAt.getTime()
    );
  }

  async findNextQueuedJob(): Promise<VideoJob | null> {
    const queuedJobs = Array.from(this.jobs.values())
      .filter((j) => j.status === 'QUEUED')
      .sort((a, b) => {
        if (a.seriesSlug && b.seriesSlug && a.seriesSlug === b.seriesSlug) {
          return (a.episodeNumber || 0) - (b.episodeNumber || 0);
        }
        return a.createdAt.getTime() - b.createdAt.getTime();
      });
    return queuedJobs[0] || null;
  }

  async findBySeriesSlug(slug: string): Promise<VideoJob[]> {
    return Array.from(this.jobs.values())
      .filter((j) => j.seriesSlug === slug)
      .sort((a, b) => (a.episodeNumber || 0) - (b.episodeNumber || 0));
  }

  async addCompletedPart(id: string, part: any): Promise<VideoJob | null> {
    const job = this.jobs.get(id);
    if (!job) return null;
    if (!job.completedParts) {
      job.completedParts = [];
    }
    const exists = job.completedParts.some((p: any) => p.partIndex === part.partIndex);
    if (!exists) {
      job.completedParts.push(part);
      this.persistSingleJob(job);
    }
    return job;
  }

  async delete(id: string): Promise<boolean> {
    const res = this.jobs.delete(id);
    if (res) {
      if (this.deleteStmt) {
        try {
          this.deleteStmt.run(id);
          return true;
        } catch {}
      }
      this.saveToDisk();
    }
    return res;
  }
}

export const videoJobRepository = new VideoJobRepository();
