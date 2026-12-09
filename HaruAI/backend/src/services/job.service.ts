import { spawn } from 'child_process';
import path from 'path';
import fs from 'fs';
import { videoJobRepository, VideoJobRepository } from '../repositories/videoJob.repository';
import { creditService, CreditService } from './credit.service';
import { VideoJob } from '../models/VideoJob';
import { voiceService } from './voice.service';

export interface CreateJobInput {
  userId: string;
  sourceUrl: string;
  voiceId?: string;
  subStyle?: string;
  fontScale?: number;
  customSubStyle?: any;
  segments?: any[];
  bgmMode?: string;
  originalVolume?: number;
  renderMode?: 'full' | 'sub_only' | 'voice_only';
  enableOcr?: boolean;
  blurOriginalSub?: boolean;
  blurBox?: any;
  autoFontSize?: boolean;
  forceTranslate?: boolean;
  geminiModel?: string;
  sttEngine?: 'hybrid' | 'sensevoice' | 'whisper';
  whisperModel?: string;
  seriesContext?: string;
  seriesName?: string;
  seriesSlug?: string;
  episodeNumber?: number;
  isBatch?: boolean;
  autoStart?: boolean;
  costCredits?: number;
}

export class VideoJobService {
  private outputsDir: string;
  private projectRoot: string;
  private activeProcesses: Map<string, any> = new Map();
  private jobFinishedListeners: Array<(job: VideoJob) => void> = [];

  constructor(
    private jobRepo: VideoJobRepository = videoJobRepository,
    private creditSvc: CreditService = creditService
  ) {
    this.projectRoot = path.resolve(__dirname, '../../../');
    this.outputsDir = path.resolve(__dirname, '../../public/outputs');
    if (!fs.existsSync(this.outputsDir)) {
      fs.mkdirSync(this.outputsDir, { recursive: true });
    }
  }

  public onJobFinished(listener: (job: VideoJob) => void): void {
    this.jobFinishedListeners.push(listener);
  }

  private notifyJobFinished(job: VideoJob): void {
    for (const listener of this.jobFinishedListeners) {
      try {
        listener(job);
      } catch (e) {
        console.error('[JobService] Error in jobFinishedListener:', e);
      }
    }
  }

  public async executeJob(jobId: string): Promise<boolean> {
    const job = await this.jobRepo.findById(jobId);
    if (!job) return false;
    this.executeWorker(job).catch((err) => {
      console.error(`[Worker Error] Failed to execute job ${jobId}:`, err);
      this.failJob(jobId, err.message || 'Worker execution failed');
    });
    return true;
  }

  private getPythonExecutable(): string {
    const venvPython = process.platform === 'win32'
      ? path.join(this.projectRoot, 'venv', 'Scripts', 'python.exe')
      : path.join(this.projectRoot, 'venv', 'bin', 'python');
    if (fs.existsSync(venvPython)) {
      return venvPython;
    }
    const defaultWinPy = 'C:\\Users\\ngohi\\AppData\\Local\\Programs\\Python\\Python310\\python.exe';
    if (process.platform === 'win32' && fs.existsSync(defaultWinPy)) {
      return defaultWinPy;
    }
    return process.platform === 'win32' ? 'python' : 'python3';
  }

  private getPublicMediaUrl(filePath: unknown): string | undefined {
    if (typeof filePath !== 'string' || !filePath) return undefined;

    const absolutePath = path.resolve(this.projectRoot, filePath);
    const segments = path.relative(path.dirname(this.outputsDir), absolutePath).split(path.sep);
    if (segments.length < 2 || (segments[0] !== 'outputs' && segments[0] !== 'series')) return undefined;

    const stats = fs.statSync(absolutePath, { throwIfNoEntry: false });
    return stats?.isFile() && stats.size > 0 ? `/${segments.join('/')}` : undefined;
  }

  private getGlobalEnv(): NodeJS.ProcessEnv {
    const extraToolPaths = [
      'C:\\ffmpeg\\bin',
      'C:\\Users\\ngohi\\AppData\\Local\\Programs\\Python\\Python310',
      'C:\\Users\\ngohi\\AppData\\Local\\Programs\\Python\\Python310\\Scripts',
      'C:\\Program Files\\nodejs',
    ];
    let curEnvPath = process.env.PATH || '';
    for (const ep of extraToolPaths) {
      if (fs.existsSync(ep) && !curEnvPath.toLowerCase().includes(ep.toLowerCase())) {
        curEnvPath = `${ep};${curEnvPath}`;
      }
    }
    return {
      ...process.env,
      PATH: curEnvPath,
      PYTHONUNBUFFERED: '1',
      PYTHONIOENCODING: 'utf-8',
      PYTHONUTF8: '1',
    };
  }

  async createJob(input: CreateJobInput): Promise<{ success: boolean; job?: VideoJob; error?: string }> {
    const cost = input.costCredits !== undefined ? input.costCredits : 10;

    // Check & lock credits immediately if cost > 0
    if (cost > 0) {
      const hasEnoughCredits = await this.creditSvc.deductCredits(input.userId, cost);
      if (!hasEnoughCredits) {
        return { success: false, error: 'Không đủ số dư Xu. Vui lòng nạp thêm qua VietQR.' };
      }
    }

    const jobId = `job_${Date.now()}_${Math.random().toString(36).substring(7)}`;
    const job: VideoJob = {
      id: jobId,
      userId: input.userId,
      sourceUrl: input.sourceUrl,
      voiceId: voiceService.resolveVoiceId(input.voiceId),
      subStyle: input.subStyle || 'tiktok_yellow',
      fontScale: input.fontScale || 1.0,
      customSubStyle: input.customSubStyle,
      segments: input.segments,
      bgmMode: input.bgmMode || 'ducking',
      originalVolume: typeof input.originalVolume === 'number' ? input.originalVolume : 0.2,
      renderMode: input.renderMode || 'full',
      enableOcr: input.enableOcr !== false,
      blurOriginalSub: input.blurOriginalSub !== false,
      blurBox: input.blurBox,
      autoFontSize: input.autoFontSize !== false,
      forceTranslate: Boolean(input.forceTranslate),
      geminiModel: input.geminiModel,
      sttEngine: input.sttEngine || 'hybrid',
      whisperModel: input.whisperModel,
      seriesContext: input.seriesContext,
      seriesName: input.seriesName,
      seriesSlug: input.seriesSlug,
      episodeNumber: input.episodeNumber,
      isBatch: Boolean(input.isBatch),
      status: 'QUEUED',
      progress: 5,
      currentStep: 'Khởi tạo tác vụ và xếp hàng đợi...',
      costCredits: cost,
      createdAt: new Date(),
    };

    const savedJob = await this.jobRepo.create(job);

    const shouldAutoStart = input.autoStart !== false;
    if (shouldAutoStart) {
      // Trigger Python Worker process asynchronously
      this.executeWorker(savedJob).catch((err) => {
        console.error(`[Worker Error] Failed to execute job ${jobId}:`, err);
        this.failJob(jobId, err.message || 'Worker execution failed');
      });
    }

    return { success: true, job: savedJob };
  }

  private async executeWorker(job: VideoJob): Promise<void> {
    if (!fs.existsSync(this.outputsDir)) {
      fs.mkdirSync(this.outputsDir, { recursive: true });
    }
    let outputFilename = `${job.id}.mp4`;
    let outputPath = path.join(this.outputsDir, outputFilename);
    let publicOutputUrl = `/outputs/${outputFilename}`;

    if (job.seriesSlug && job.episodeNumber) {
      const epStr = `ep${String(job.episodeNumber).padStart(3, '0')}`;
      outputFilename = `${epStr}_vietsub.mp4`;
      const seriesOutputDir = path.join(this.projectRoot, 'backend', 'public', 'series', job.seriesSlug, '02_output');
      if (!fs.existsSync(seriesOutputDir)) {
        fs.mkdirSync(seriesOutputDir, { recursive: true });
      }
      outputPath = path.join(seriesOutputDir, outputFilename);
      publicOutputUrl = `/series/${job.seriesSlug}/02_output/${outputFilename}`;
    }

    const isTranscribeOnly = job.renderMode === 'transcribe_only';
    const targetOut = isTranscribeOnly ? path.join(this.outputsDir, `${job.id}_original.srt`) : outputPath;

    const args = [
      'worker/cli.py',
      '--source', job.sourceUrl,
      '--voice', job.voiceId,
      '--style', job.subStyle || 'tiktok_yellow',
      '--font-scale', String(job.fontScale || 1.0),
      '--out', targetOut,
      '--whisper-model', job.whisperModel || process.env.WHISPER_MODEL || 'large-v3-turbo',
    ];

    if (isTranscribeOnly) {
      args.push('--mode', 'transcribe');
    }

    if (job.customSubStyle) {
      args.push('--custom-style', JSON.stringify(job.customSubStyle));
    }

    const hasSegments = Array.isArray(job.segments) && job.segments.length > 0;
    if (hasSegments) {
      // Write segments to a file to prevent shell argument size overflow
      const segsFile = path.join(this.outputsDir, `${job.id}_input_segments.json`);
      try {
        fs.writeFileSync(segsFile, JSON.stringify(job.segments), 'utf-8');
        args.push('--custom-segments-file', segsFile);
      } catch {
        args.push('--custom-segments', JSON.stringify(job.segments));
      }
      if (job.blurOriginalSub === false && job.enableOcr === false) {
        args.push('--no-ocr');
      } else {
        args.push('--enable-ocr', 'true');
      }
    } else if (job.enableOcr === false && job.blurOriginalSub === false) {
      args.push('--no-ocr');
    } else {
      args.push('--enable-ocr', 'true');
    }

    if (typeof job.originalVolume === 'number') {
      args.push('--original-volume', String(job.originalVolume));
    }

    if (job.renderMode && !isTranscribeOnly) {
      args.push('--render-mode', job.renderMode);
    }

    if (job.blurOriginalSub === false) {
      args.push('--no-blur');
    } else {
      args.push('--blur-original', 'true');
    }

    if (job.blurBox) {
      args.push('--blur-box', JSON.stringify(job.blurBox));
    }

    if (job.autoFontSize === false) {
      args.push('--no-auto-font-size');
    } else {
      args.push('--auto-font-size', 'true');
    }

    if (job.forceTranslate) {
      args.push('--force-translate');
    }

    if (job.seriesContext) {
      args.push('--series-context', job.seriesContext);
    }

    if (job.geminiModel) {
      args.push('--gemini-model', job.geminiModel);
    }

    if (job.sttEngine) {
      args.push('--stt-engine', job.sttEngine);
    }

    if (job.bgmMode) {
      args.push('--bgm-mode', job.bgmMode);
    }

    if (process.env.GEMINI_ENABLED === 'false') {
      args.push('--disable-gemini');
    } else if (process.env.GEMINI_API_KEY) {
      args.push('--api-key', process.env.GEMINI_API_KEY);
    }

    console.log(`[Worker] Starting Python pipeline for Job ${job.id}: ${this.getPythonExecutable()} ${args.join(' ')}`);
    job.startedAt = new Date();
    const initialProgress = hasSegments ? 35 : 10;
    const initialStep = hasSegments
      ? `Đã nhận diện file phụ đề SRT (${job.segments!.length} câu). Bỏ qua bước OCR & bóc băng!`
      : 'Đang chuẩn bị video và bóc băng Faster-Whisper...';
    await this.jobRepo.updateProgress(job.id, initialProgress, initialStep, 'PROCESSING');

    const workerProcess = spawn(this.getPythonExecutable(), args, {
      cwd: this.projectRoot,
      env: this.getGlobalEnv(),
    });
    this.activeProcesses.set(job.id, workerProcess);

    let stderrOutput = '';
    let lastReportedError = '';
    let stdoutRemainder = '';

    const handleWorkerOutput = (text: string) => {
      console.log(`[Worker stdout] ${text.trim()}`);

      if (text.includes('Lỗi xảy ra trong quá trình xử lý:')) {
        const errMatch = text.match(/Lỗi xảy ra trong quá trình xử lý:\s*([\s\S]+)/);
        if (errMatch) {
          lastReportedError = errMatch[1].split('\n').map((s: string) => s.trim()).filter(Boolean).slice(0, 3).join('; ');
        }
      } else if (text.includes('Thất bại:')) {
        const errMatch = text.match(/Thất bại:\s*([\s\S]+)/);
        if (errMatch) {
          lastReportedError = errMatch[1].split('\n').map((s: string) => s.trim()).filter(Boolean).slice(0, 3).join('; ');
        }
      }

      const lines = text.split('\n');
      for (const line of lines) {
        const match = line.match(/\[(\d+)%\]\s*(.*)/);
        if (match) {
          const pct = parseInt(match[1], 10);
          const msg = match[2].trim();
          const startTime = job.startedAt ? job.startedAt.getTime() : job.createdAt.getTime();
          const elapsedSec = (Date.now() - startTime) / 1000;
          let remainingSec: number | undefined = undefined;
          if (pct > 5 && pct < 100) {
            const totalEstSec = elapsedSec / (pct / 100);
            remainingSec = Math.max(1, Math.round(totalEstSec - elapsedSec));
          } else if (pct >= 100) {
            remainingSec = 0;
          }
          this.jobRepo.updateProgress(job.id, pct, msg, 'PROCESSING', remainingSec);
        }

        const origMatch = line.match(/\[ORIGINAL_SRT\]\s*(.*)/);
        if (origMatch) {
          const origPath = origMatch[1].trim();
          const origFilename = path.basename(origPath);
          let origContent: string | undefined = undefined;
          if (fs.existsSync(origPath)) {
            try { origContent = fs.readFileSync(origPath, 'utf-8'); } catch (e) {}
          }
          this.jobRepo.updateStatus(
            job.id,
            'PROCESSING',
            undefined,
            undefined,
            undefined,
            undefined,
            undefined,
            `/outputs/${origFilename}`,
            origContent
          );
        }

        const outSrtMatch = line.match(/\[OUTPUT_SRT\]\s*(.*)/);
        if (outSrtMatch) {
          const srtPath = outSrtMatch[1].trim();
          const srtFilename = path.basename(srtPath);
          let srtContent: string | undefined = undefined;
          if (fs.existsSync(srtPath)) {
            try { srtContent = fs.readFileSync(srtPath, 'utf-8'); } catch (e) {}
          }
          this.jobRepo.updateStatus(
            job.id,
            'PROCESSING',
            undefined,
            undefined,
            `/outputs/${srtFilename}`,
            srtContent
          );
        }

        const segsMatch = line.match(/\[SEGMENTS_JSON\]\s*(\{.*\}|\[.*\])/);
        if (segsMatch) {
          try {
            const segs = JSON.parse(segsMatch[1]);
            if (Array.isArray(segs) && segs.length > 0) {
              this.jobRepo.updateStatus(
                job.id,
                'PROCESSING',
                undefined,
                undefined,
                undefined,
                undefined,
                segs
              );
            }
          } catch (e) {}
        }

        const blurMatch = line.match(/\[BLUR_BOX\]\s*(\{.*\})/);
        if (blurMatch) {
          try {
            const bBox = JSON.parse(blurMatch[1]);
            job.blurBox = bBox;
            this.jobRepo.updateBlurAndOcr(job.id, bBox, undefined);
          } catch (e) {}
        }

        const ocrMatch = line.match(/\[OCR_DETECTED\]\s*([01])/);
        if (ocrMatch) {
          this.jobRepo.updateBlurAndOcr(job.id, undefined, ocrMatch[1] === '1');
        }

        const modelMatch = line.match(/\[GEMINI_MODEL\]\s*(.*)/);
        if (modelMatch) {
          const mod = modelMatch[1].trim();
          job.geminiModel = mod;
        }


        const partMatch = line.match(/\[PART_OUTPUT\]\s*(\{.*\})/);
        if (partMatch) {
          try {
            const pData = JSON.parse(partMatch[1]);
            const outputUrl = this.getPublicMediaUrl(pData.video_path);
            if (!outputUrl) throw new Error('Không tìm thấy video kết quả trong thư mục xuất.');

            this.jobRepo.addCompletedPart(job.id, {
              partIndex: pData.part_index,
              totalParts: pData.total_parts,
              outputUrl,
              srtUrl: this.getPublicMediaUrl(pData.srt_path),
              duration: pData.duration,
              summary: pData.summary,
            });
            console.log(`[JobService] Registered completed part ${pData.part_index}/${pData.total_parts} for Job ${job.id}`);
          } catch (e) {
            console.warn('[JobService] Lỗi xử lý [PART_OUTPUT]:', e);
          }
        }

        const partFailMatch = line.match(/\[PART_FAILED\]\s*(\{.*\})/);
        if (partFailMatch) {
          try {
            const pfData = JSON.parse(partFailMatch[1]);
            console.warn(`[JobService] Part ${pfData.part_index}/${pfData.total_parts} failed: ${pfData.error}`);
          } catch (e) {}
        }

        const summaryMatch = line.match(/\[EPISODE_SUMMARY\]\s*(.*)/);
        if (summaryMatch) {
          const sumText = summaryMatch[1].trim();
          job.episodeSummary = sumText;
          this.jobRepo.updateEpisodeSummary(job.id, sumText);
          try {
            fs.writeFileSync(path.join(this.outputsDir, `${job.id}_summary.txt`), sumText, 'utf-8');
          } catch (e) {}
        }
      }
    };

    workerProcess.stdout.setEncoding('utf-8');
    workerProcess.stdout.on('data', (chunk: string) => {
      stdoutRemainder += chunk;
      const lastNewline = stdoutRemainder.lastIndexOf('\n');
      if (lastNewline < 0) return;
      const completeLines = stdoutRemainder.slice(0, lastNewline);
      stdoutRemainder = stdoutRemainder.slice(lastNewline + 1);
      if (completeLines) handleWorkerOutput(completeLines);
    });

    workerProcess.stderr.on('data', (data) => {
      const errText = data.toString('utf-8');
      stderrOutput += errText;
      console.warn(`[Worker stderr] ${errText.trim()}`);
    });

    workerProcess.on('close', async (code) => {
      if (stdoutRemainder) handleWorkerOutput(stdoutRemainder);
      this.activeProcesses.delete(job.id);
      const isTranscribeOnly = job.renderMode === 'transcribe_only';
      const originalSrtFilename = `${job.id}_original.srt`;
      const originalSrtPath = path.join(this.outputsDir, originalSrtFilename);
      const hasParts = job.completedParts && job.completedParts.length > 0;
      const isSuccess = isTranscribeOnly
        ? (fs.existsSync(originalSrtPath) || fs.existsSync(outputPath))
        : (fs.existsSync(outputPath) || hasParts);

      if (code === 0 && isSuccess) {
        console.log(`[Worker] Job ${job.id} completed successfully! File: ${outputPath}`);

        const srtFilename = `${job.id}.srt`;
        const srtPath = path.join(this.outputsDir, srtFilename);
        const originalSrtFilename = `${job.id}_original.srt`;
        const originalSrtPath = path.join(this.outputsDir, originalSrtFilename);
        const jsonFilename = `${job.id}_segments.json`;
        const jsonPath = path.join(this.outputsDir, jsonFilename);

        let parsedSegments: any[] | undefined = undefined;
        if (fs.existsSync(jsonPath)) {
          try {
            parsedSegments = JSON.parse(fs.readFileSync(jsonPath, 'utf-8'));
          } catch (e) {
            console.warn(`[Worker] Failed to parse segments JSON:`, e);
          }
        }

        let srtContent: string | undefined = undefined;
        let srtUrl: string | undefined = undefined;
        if (fs.existsSync(srtPath)) {
          srtUrl = `/outputs/${srtFilename}`;
          srtContent = fs.readFileSync(srtPath, 'utf-8');
        }

        let originalSrtContent: string | undefined = undefined;
        let originalSrtUrl: string | undefined = undefined;
        if (fs.existsSync(originalSrtPath)) {
          originalSrtUrl = `/outputs/${originalSrtFilename}`;
          originalSrtContent = fs.readFileSync(originalSrtPath, 'utf-8');
        }

        const finalOutputUrl = (isTranscribeOnly && originalSrtUrl) ? originalSrtUrl : publicOutputUrl;
        await this.completeJob(
          job.id,
          finalOutputUrl,
          srtUrl || originalSrtUrl,
          srtContent || originalSrtContent,
          parsedSegments,
          originalSrtUrl,
          originalSrtContent
        );

        // Tự động dọn file video tạm trong backend/public/uploads sau khi xử lý xong để tiết kiệm đĩa & tránh nghẽn OneDrive
        if (job.sourceUrl && job.sourceUrl.includes(path.join('public', 'uploads')) && fs.existsSync(job.sourceUrl)) {
          try {
            fs.unlinkSync(job.sourceUrl);
          } catch {}
        }
      } else {
        const errorReason = lastReportedError || stderrOutput.trim() || `Worker exited with code ${code}`;
        console.error(`[Worker] Job ${job.id} exited with code ${code}. Reason: ${errorReason}`);
        await this.failJob(job.id, errorReason);
      }
    });

    workerProcess.on('error', async (err) => {
      this.activeProcesses.delete(job.id);
      console.error(`[Worker] Process spawn error for Job ${job.id}:`, err);
      await this.failJob(job.id, err.message);
    });
  }

  async cancelJob(id: string): Promise<boolean> {
    const proc = this.activeProcesses.get(id);
    if (proc && proc.pid) {
      try {
        if (process.platform === 'win32') {
          spawn('taskkill', ['/pid', String(proc.pid), '/f', '/t']);
        } else {
          try {
            process.kill(-proc.pid, 'SIGKILL');
          } catch {
            proc.kill('SIGKILL');
          }
        }
      } catch (e) {
        console.warn(`[JobService] Error killing process ${proc.pid}:`, e);
      }
      this.activeProcesses.delete(id);
    }
    await this.failJob(id, 'Người dùng đã hủy tác vụ.');
    return true;
  }

  async deleteJob(id: string): Promise<boolean> {
    const proc = this.activeProcesses.get(id);
    if (proc && proc.pid) {
      try {
        if (process.platform === 'win32') {
          spawn('taskkill', ['/pid', String(proc.pid), '/f', '/t']);
        } else {
          try {
            process.kill(-proc.pid, 'SIGKILL');
          } catch {
            proc.kill('SIGKILL');
          }
        }
      } catch (e) {
        console.warn(`[JobService] Error killing process ${proc.pid}:`, e);
      }
      this.activeProcesses.delete(id);
    }
    return this.jobRepo.delete(id);
  }

  /**
   * Bóc băng nhanh video bằng Faster-Whisper để xuất ra file SRT âm thanh gốc và danh sách câu thoại.
   */
  async transcribeAudio(
    sourceUrl: string,
    enableOcr: boolean = true,
    jobId?: string
  ): Promise<{ success: boolean; segments?: any[]; srtContent?: string; srtUrl?: string; blurBox?: any; ocrDetected?: boolean; error?: string }> {
    const transcribeId = jobId || `stt_${Date.now()}_${Math.random().toString(36).substring(7)}`;
    const originalSrtFilename = `${transcribeId}_original.srt`;
    const originalSrtPath = path.join(this.outputsDir, originalSrtFilename);

    if (jobId) {
      await this.jobRepo.create({
        id: jobId,
        userId: 'usr_test_1',
        sourceUrl,
        voiceId: 'none',
        subStyle: 'none',
        bgmMode: 'none',
        costCredits: 0,
        status: 'PROCESSING',
        progress: 5,
        currentStep: 'Khởi tạo bóc băng và quét OCR...',
        createdAt: new Date(),
        enableOcr,
      });
    }

    const args = [
      'worker/cli.py',
      '--mode', 'transcribe',
      '--source', sourceUrl,
      '--out', originalSrtPath,
      '--whisper-model', process.env.WHISPER_MODEL || 'large-v3-turbo',
    ];

    if (!enableOcr) {
      args.push('--no-ocr');
    } else {
      args.push('--enable-ocr', 'true');
    }

    return new Promise((resolve) => {
      console.log(`[Transcribe] Running: ${this.getPythonExecutable()} ${args.join(' ')}`);
      const proc = spawn(this.getPythonExecutable(), args, {
        cwd: this.projectRoot,
        env: this.getGlobalEnv(),
      });

      let stdoutText = '';
      let stderrText = '';

      proc.stdout.on('data', (d) => {
        const text = d.toString('utf-8');
        stdoutText += text;
        const lines = text.split('\n');
        for (const line of lines) {
          const match = line.match(/\[(\d+)%\]\s*(.*)/);
          if (match && jobId) {
            const pct = parseInt(match[1], 10);
            const msg = match[2].trim();
            this.jobRepo.updateProgress(jobId, pct, msg, 'PROCESSING');
          }
        }
      });

      proc.stderr.on('data', (d) => { stderrText += d.toString('utf-8'); });

      proc.on('close', async (code) => {
        if (code === 0 && fs.existsSync(originalSrtPath)) {
          const srtContent = fs.readFileSync(originalSrtPath, 'utf-8');
          let segments: any[] = [];
          const match = stdoutText.match(/\[SEGMENTS_JSON\]\s*(\{.*\}|\[.*\])/);
          if (match) {
            try { segments = JSON.parse(match[1]); } catch (e) {}
          }
          let blurBox: any = undefined;
          const bMatch = stdoutText.match(/\[BLUR_BOX\]\s*(\{.*\})/);
          if (bMatch) {
            try { blurBox = JSON.parse(bMatch[1]); } catch (e) {}
          }
          let ocrDetected: boolean = false;
          const oMatch = stdoutText.match(/\[OCR_DETECTED\]\s*([01])/);
          if (oMatch) {
            ocrDetected = oMatch[1] === '1';
          }

          if (jobId) {
            this.jobRepo.updateStatus(
              jobId,
              'COMPLETED',
              undefined,
              undefined,
              `/outputs/${originalSrtFilename}`,
              srtContent,
              segments,
              `/outputs/${originalSrtFilename}`,
              srtContent
            );
            this.jobRepo.updateBlurAndOcr(jobId, blurBox, ocrDetected);
          }

          resolve({
            success: true,
            segments,
            srtContent,
            srtUrl: `/outputs/${originalSrtFilename}`,
            blurBox,
            ocrDetected,
          });
        } else {
          if (jobId) {
            this.jobRepo.updateStatus(jobId, 'FAILED', undefined, stderrText || `Lỗi bóc băng audio (exit code ${code})`);
          }
          resolve({
            success: false,
            error: stderrText || `Lỗi bóc băng audio (exit code ${code})`,
          });
        }
      });

      proc.on('error', (err) => {
        if (jobId) {
          this.jobRepo.updateStatus(jobId, 'FAILED', undefined, err.message);
        }
        resolve({ success: false, error: err.message });
      });
    });
  }

  /**
   * Dịch phụ đề sang tiếng Việt chuẩn văn phong & độ dài âm tiết bằng Gemini Flash.
   */
  async translateSegments(segments: any[]): Promise<{ success: boolean; segments?: any[]; srtContent?: string; skipped?: boolean; error?: string }> {
    if (process.env.GEMINI_ENABLED === 'false') {
      console.log('[Translate] Gemini API đang bị tắt (GEMINI_ENABLED=false). Bỏ qua bước dịch SRT.');
      const fallbackSegments = segments.map((s: any) => ({
        ...s,
        translatedText: s.translatedText || s.originalText || '',
      }));
      return {
        success: true,
        segments: fallbackSegments,
        skipped: true,
      };
    }

    const transId = `trans_${Date.now()}_${Math.random().toString(36).substring(7)}`;
    const srtFilename = `${transId}_vietsub.srt`;
    const srtPath = path.join(this.outputsDir, srtFilename);

    const args = [
      'worker/cli.py',
      '--mode', 'translate',
      '--custom-segments', JSON.stringify(segments),
      '--out', srtPath,
    ];

    if (process.env.GEMINI_ENABLED === 'false') {
      args.push('--disable-gemini');
    } else if (process.env.GEMINI_API_KEY) {
      args.push('--api-key', process.env.GEMINI_API_KEY);
    }

    return new Promise((resolve) => {
      console.log(`[Translate] Running Gemini translation...`);
      const proc = spawn(this.getPythonExecutable(), args, {
        cwd: this.projectRoot,
        env: this.getGlobalEnv(),
      });

      let stdoutText = '';
      let stderrText = '';

      proc.stdout.on('data', (d) => { stdoutText += d.toString('utf-8'); });
      proc.stderr.on('data', (d) => { stderrText += d.toString('utf-8'); });

      proc.on('close', (code) => {
        if (code === 0) {
          let translatedSegments: any[] = segments;
          const match = stdoutText.match(/\[SEGMENTS_JSON\]\s*(\{.*\}|\[.*\])/);
          if (match) {
            try { translatedSegments = JSON.parse(match[1]); } catch (e) {}
          }
          let srtContent = '';
          if (fs.existsSync(srtPath)) {
            srtContent = fs.readFileSync(srtPath, 'utf-8');
          }
          resolve({
            success: true,
            segments: translatedSegments,
            srtContent,
          });
        } else {
          resolve({
            success: false,
            error: stderrText || `Lỗi dịch phụ đề qua Gemini (exit code ${code})`,
          });
        }
      });

      proc.on('error', (err) => {
        resolve({ success: false, error: err.message });
      });
    });
  }

  /**
   * Helper: Trích xuất thời lượng (giây) của video qua ffmpeg
   */
  private async getVideoDuration(inputPath: string): Promise<number> {
    return new Promise((resolve) => {
      const proc = spawn('ffmpeg', ['-i', inputPath], { env: this.getGlobalEnv() });
      let stderrText = '';
      proc.stderr.on('data', (d) => { stderrText += d.toString(); });
      proc.on('close', () => {
        const match = stderrText.match(/Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)/);
        if (match) {
          const h = parseFloat(match[1]) || 0;
          const m = parseFloat(match[2]) || 0;
          const s = parseFloat(match[3]) || 0;
          resolve(h * 3600 + m * 60 + s);
        } else {
          resolve(0);
        }
      });
      proc.on('error', () => resolve(0));
    });
  }

  /**
   * Cắt video thành nhiều phần bằng nhau (mặc định 90s cho Facebook Reels, hoặc 60s TikTok, 30s Story)
   */
  async splitVideo(
    sourceUrl: string,
    partDuration: number = 90
  ): Promise<{
    success: boolean;
    totalDuration?: number;
    partDuration?: number;
    parts?: Array<{
      part: number;
      totalParts: number;
      start: number;
      end: number;
      duration: number;
      url: string;
      filename: string;
    }>;
    error?: string;
  }> {
    try {
      let resolvedPath = sourceUrl;
      // Handle local outputs URL
      if (sourceUrl.includes('/outputs/') || sourceUrl.includes('\\outputs\\')) {
        const basename = path.basename(sourceUrl);
        resolvedPath = path.join(this.outputsDir, basename);
      } else if (!fs.existsSync(resolvedPath) && sourceUrl.startsWith('/')) {
        resolvedPath = path.join(this.projectRoot, 'backend/public', sourceUrl);
      }

      if (!fs.existsSync(resolvedPath) && !resolvedPath.startsWith('http://') && !resolvedPath.startsWith('https://')) {
        return { success: false, error: 'Không tìm thấy file video nguồn để cắt' };
      }

      const totalDuration = await this.getVideoDuration(resolvedPath);
      if (totalDuration <= 0) {
        return { success: false, error: 'Không thể đọc được thời lượng của video' };
      }

      const targetPartDuration = Math.max(10, Math.min(600, partDuration || 90));
      const totalParts = Math.max(1, Math.ceil(totalDuration / targetPartDuration));
      const parts = [];

      for (let i = 0; i < totalParts; i++) {
        const start = i * targetPartDuration;
        const dur = Math.min(targetPartDuration, totalDuration - start);
        if (dur <= 0.5) continue; // Bỏ qua đoạn dư quá ngắn dưới nửa giây

        const outFilename = `trim_${Date.now()}_part${i + 1}_of_${totalParts}.mp4`;
        const outPath = path.join(this.outputsDir, outFilename);

        // Fast stream copy (lossless, instant trong 0.15s)
        const copyOk = await new Promise<boolean>((resolve) => {
          const proc = spawn('ffmpeg', [
            '-y',
            '-ss', String(start),
            '-t', String(dur),
            '-i', resolvedPath,
            '-c', 'copy',
            '-avoid_negative_ts', 'make_zero',
            outPath,
          ], { env: this.getGlobalEnv() });
          proc.on('close', (code) => resolve(code === 0 && fs.existsSync(outPath) && fs.statSync(outPath).size > 1024));
          proc.on('error', () => resolve(false));
        });

        if (!copyOk) {
          // Fallback nhanh nếu stream copy gặp lỗi keyframe
          await new Promise<boolean>((resolve) => {
            const proc = spawn('ffmpeg', [
              '-y',
              '-ss', String(start),
              '-t', String(dur),
              '-i', resolvedPath,
              '-c:v', 'libx264',
              '-preset', 'ultrafast',
              '-c:a', 'aac',
              outPath,
            ], { env: this.getGlobalEnv() });
            proc.on('close', (code) => resolve(code === 0));
            proc.on('error', () => resolve(false));
          });
        }

        parts.push({
          part: i + 1,
          totalParts,
          start: Math.round(start * 10) / 10,
          end: Math.round((start + dur) * 10) / 10,
          duration: Math.round(dur * 10) / 10,
          url: `/outputs/${outFilename}`,
          filename: outFilename,
        });
      }

      return {
        success: true,
        totalDuration: Math.round(totalDuration * 10) / 10,
        partDuration: targetPartDuration,
        parts,
      };
    } catch (err: any) {
      return { success: false, error: err.message || 'Lỗi khi cắt video' };
    }
  }

  async getJob(id: string): Promise<VideoJob | null> {
    return await this.jobRepo.findById(id);
  }

  async listUserJobs(userId: string): Promise<VideoJob[]> {
    return await this.jobRepo.findByUserId(userId);
  }

  async listAllJobs(): Promise<VideoJob[]> {
    return await this.jobRepo.getAll();
  }

  /**
   * Called upon failure -> triggers automated refund.
   */
  async failJob(jobId: string, errorMsg: string): Promise<VideoJob | null> {
    const job = await this.jobRepo.findById(jobId);
    if (!job) return null;

    if (job.status !== 'FAILED') {
      await this.jobRepo.updateStatus(jobId, 'FAILED', undefined, errorMsg);
      // Auto-refund held credits
      await this.creditSvc.refundCredits(job.userId, job.costCredits, `Job ${jobId} thất bại: ${errorMsg}`);
    }

    const updatedJob = await this.jobRepo.findById(jobId);
    if (updatedJob) this.notifyJobFinished(updatedJob);
    return updatedJob || job;
  }

  /**
   * Called upon successful completion.
   */
  async completeJob(
    jobId: string,
    outputUrl: string,
    srtUrl?: string,
    srtContent?: string,
    segments?: any[],
    originalSrtUrl?: string,
    originalSrtContent?: string
  ): Promise<VideoJob | null> {
    const updated = await this.jobRepo.updateStatus(
      jobId,
      'COMPLETED',
      outputUrl,
      undefined,
      srtUrl,
      srtContent,
      segments,
      originalSrtUrl,
      originalSrtContent
    );
    if (updated) this.notifyJobFinished(updated);
    return updated;
  }
}


export const videoJobService = new VideoJobService();
