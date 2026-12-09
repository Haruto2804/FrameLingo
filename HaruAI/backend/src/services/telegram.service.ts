import fs from 'fs';
import path from 'path';
import os from 'os';
import { spawn } from 'child_process';
import { VideoJob } from '../models/VideoJob';
import { videoJobService } from './job.service';
import { configPath } from '../utils/runtimePaths';

const MAX_TELEGRAM_VIDEO_BYTES = 50 * 1024 * 1024; // 50MB (Telegram Bot API limit)

function escapeHtml(text: string): string {
  return String(text || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

export class TelegramService {
  private projectRoot: string;
  private envPath: string;

  constructor() {
    this.projectRoot = path.resolve(__dirname, '../../../');
    this.envPath = configPath('.env');

    // Subscribe to VideoJob lifecycle events
    videoJobService.onJobFinished((job: VideoJob) => {
      this.handleJobFinished(job).catch((err) => {
        console.error('[TelegramService] Lỗi khi gửi thông báo job hoàn tất:', err.message);
      });
    });
  }

  /**
   * Check if Telegram notifications are enabled and configured
   */
  public isConfigured(): boolean {
    const token = (process.env.TELEGRAM_BOT_TOKEN || '').trim();
    const chatId = (process.env.TELEGRAM_CHAT_ID || '').trim();
    return Boolean(token && chatId);
  }

  public isEnabled(): boolean {
    return this.isConfigured() && process.env.TELEGRAM_ENABLED !== 'false';
  }

  public getConfig() {
    const token = (process.env.TELEGRAM_BOT_TOKEN || '').trim();
    const chatId = (process.env.TELEGRAM_CHAT_ID || '').trim();
    const maskedToken = token.length > 10
      ? `${token.substring(0, 5)}...${token.substring(token.length - 4)}`
      : '';
    return {
      isConfigured: Boolean(token && chatId),
      enabled: process.env.TELEGRAM_ENABLED !== 'false',
      maskedToken,
      chatId,
    };
  }

  /**
   * Save Telegram configuration into memory and root .env
   */
  public saveConfig(token: string, chatId: string, enabled?: boolean): void {
    const cleanToken = token.trim();
    const cleanChatId = chatId.trim();
    const isEnabled = typeof enabled === 'boolean' ? enabled : (process.env.TELEGRAM_ENABLED !== 'false');

    if (cleanToken) process.env.TELEGRAM_BOT_TOKEN = cleanToken;
    if (cleanChatId) process.env.TELEGRAM_CHAT_ID = cleanChatId;
    process.env.TELEGRAM_ENABLED = isEnabled ? 'true' : 'false';

    try {
      let content = fs.existsSync(this.envPath) ? fs.readFileSync(this.envPath, 'utf-8') : '';

      const updateKey = (key: string, val: string) => {
        const regex = new RegExp(`^${key}=.*$`, 'm');
        if (regex.test(content)) {
          content = content.replace(regex, `${key}=${val}`);
        } else {
          content += `\n${key}=${val}`;
        }
      };

      if (cleanToken) updateKey('TELEGRAM_BOT_TOKEN', cleanToken);
      if (cleanChatId) updateKey('TELEGRAM_CHAT_ID', cleanChatId);
      updateKey('TELEGRAM_ENABLED', String(isEnabled));

      fs.writeFileSync(this.envPath, content.trim() + '\n', 'utf-8');
    } catch (e: any) {
      console.warn('[TelegramService] Không thể ghi file .env:', e.message);
    }
  }

  /**
   * Test connection to Telegram with provided or stored credentials
   */
  public async testConnection(
    customToken?: string,
    customChatId?: string
  ): Promise<{ success: boolean; botUsername?: string; message?: string; error?: string }> {
    const token = (customToken || process.env.TELEGRAM_BOT_TOKEN || '').trim();
    const chatId = (customChatId || process.env.TELEGRAM_CHAT_ID || '').trim();

    if (!token) {
      return { success: false, error: 'Chưa có Bot Token. Vui lòng nhập token lấy từ @BotFather.' };
    }

    try {
      // 1. Verify Bot Token via getMe
      const meRes = await fetch(`https://api.telegram.org/bot${token}/getMe`, {
        signal: AbortSignal.timeout(10000),
      });
      const meData = (await meRes.json()) as any;

      if (!meRes.ok || !meData.ok) {
        return {
          success: false,
          error: `Bot Token không hợp lệ: ${meData.description || 'Lỗi xác thực'}`,
        };
      }

      const botUsername = meData.result?.username || 'HaruAIBot';

      // 2. If Chat ID provided, send a friendly greeting test message
      if (chatId) {
        const testText =
          `🎉 <b>[HaruAI] Kết Nối Telegram Bot Thành Công!</b>\n\n` +
          `🤖 <b>Bot:</b> @${botUsername}\n` +
          `💬 <b>Chat ID:</b> <code>${chatId}</code>\n` +
          `⏰ <b>Thời gian:</b> ${new Date().toLocaleString('vi-VN')}\n\n` +
          `✅ Từ bây giờ, mỗi khi có video dịch xong, HaruAI sẽ tự động gửi video và phụ đề SRT trực tiếp về khung chat này!`;

        const sendRes = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            chat_id: chatId,
            text: testText,
            parse_mode: 'HTML',
          }),
          signal: AbortSignal.timeout(10000),
        });

        const sendData = (await sendRes.json()) as any;
        if (!sendRes.ok || !sendData.ok) {
          return {
            success: false,
            botUsername,
            error: `Bot hợp lệ nhưng không thể gửi tin nhắn tới Chat ID "${chatId}": ${sendData.description || 'Vui lòng nhấn START bot trước khi gửi tin nhắn'}`,
          };
        }
      }

      return {
        success: true,
        botUsername,
        message: chatId
          ? `Đã kết nối thành công với bot @${botUsername} và gửi tin nhắn test đến Chat ID ${chatId}!`
          : `Bot Token hợp lệ (@${botUsername}). Vui lòng nhập thêm Chat ID để nhận video!`,
      };
    } catch (e: any) {
      return { success: false, error: `Lỗi kết nối Telegram: ${e.message}` };
    }
  }

  /**
   * Sends plain text message to the configured Chat ID
   */
  public async sendMessage(text: string): Promise<boolean> {
    if (!this.isEnabled()) return false;
    const token = (process.env.TELEGRAM_BOT_TOKEN || '').trim();
    const chatId = (process.env.TELEGRAM_CHAT_ID || '').trim();

    try {
      const res = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          chat_id: chatId,
          text,
          parse_mode: 'HTML',
          disable_web_page_preview: true,
        }),
        signal: AbortSignal.timeout(15000),
      });
      const data = (await res.json()) as any;
      return Boolean(data.ok);
    } catch (e: any) {
      console.error('[TelegramService] Lỗi khi gửi tin nhắn:', e.message);
      return false;
    }
  }

  /**
   * Upload video file to Telegram (up to 50MB)
   */
  /**
   * Upload video file to Telegram (Chuẩn 100% gốc không nén)
   * Tự động điều hướng: <= 48MB dùng HTTP Bot API; > 48MB (lên tới 2GB) dùng MTProto Pyrogram
   */
  public async sendVideo(videoPath: string, caption?: string): Promise<boolean> {
    if (!this.isEnabled()) return false;
    if (!fs.existsSync(videoPath)) {
      console.warn(`[TelegramService] Video không tồn tại: ${videoPath}`);
      return false;
    }

    const stats = fs.statSync(videoPath);
    // Nếu video > 48MB, tự động dùng MTProto Pyrogram để đảm bảo gửi chuẩn 100% không nén (hỗ trợ tới 2GB)
    if (stats.size > 48 * 1024 * 1024) {
      console.log(`[TelegramService] Video ${(stats.size / 1024 / 1024).toFixed(1)}MB > 48MB -> Dùng MTProto Pyrogram gửi chuẩn 100% không nén...`);
      return await this.uploadViaMtProto(videoPath, caption);
    }

    const token = (process.env.TELEGRAM_BOT_TOKEN || '').trim();
    const chatId = (process.env.TELEGRAM_CHAT_ID || '').trim();

    try {
      const blob = await fs.openAsBlob(videoPath, { type: 'video/mp4' });
      const filename = path.basename(videoPath);

      const form = new FormData();
      form.append('chat_id', chatId);
      form.append('video', blob, filename);
      if (caption) {
        const safeCaption = caption.length > 1000 ? caption.substring(0, 995) + '...' : caption;
        form.append('caption', safeCaption);
        form.append('parse_mode', 'HTML');
      }
      form.append('supports_streaming', 'true');

      console.log(`[TelegramService] Đang tải video lên Telegram (${(blob.size / 1024 / 1024).toFixed(1)}MB): ${filename}`);

      const res = await fetch(`https://api.telegram.org/bot${token}/sendVideo`, {
        method: 'POST',
        body: form,
        signal: AbortSignal.timeout(180000), // 3 min timeout for video upload
      });

      const data = (await res.json()) as any;
      if (data.ok) {
        console.log(`[TelegramService] ✅ Gửi video thành công tới chat ${chatId}`);
        return true;
      }

      console.warn(`[TelegramService] sendVideo HTTP thất bại (${data.description}), chuyển sang MTProto chuẩn 100% không nén...`);
      return await this.uploadViaMtProto(videoPath, caption);
    } catch (e: any) {
      console.error('[TelegramService] Lỗi khi upload video qua HTTP, chuyển sang MTProto:', e.message);
      return await this.uploadViaMtProto(videoPath, caption);
    }
  }

  /**
   * Upload video chuẩn 100% không nén (lên tới 2000MB) thông qua MTProto Pyrogram
   */
  public async uploadViaMtProto(videoPath: string, caption?: string): Promise<boolean> {
    const chatId = (process.env.TELEGRAM_CHAT_ID || '').trim();
    if (!chatId) return false;

    const uploaderScript = path.join(this.projectRoot, 'worker', 'engine', 'tg_uploader.py');
    const pythonExe = process.platform === 'win32'
      ? (fs.existsSync('C:\\Users\\ngohi\\AppData\\Local\\Programs\\Python\\Python310\\python.exe')
          ? 'C:\\Users\\ngohi\\AppData\\Local\\Programs\\Python\\Python310\\python.exe'
          : 'python')
      : 'python3';

    return new Promise((resolve) => {
      console.log(`[TelegramService] Đang gửi video chuẩn 100% không nén qua MTProto: ${path.basename(videoPath)}`);
      const child = spawn(pythonExe, [uploaderScript, chatId, videoPath, caption || ''], {
        cwd: this.projectRoot,
        env: process.env,
      });

      let stdout = '';
      let stderr = '';
      child.stdout.on('data', (d) => { stdout += d.toString(); });
      child.stderr.on('data', (d) => { stderr += d.toString(); });

      child.on('close', (code) => {
        if (code === 0 && (stdout.includes('uploaded successfully') || stdout.includes('Upload thành công'))) {
          console.log(`[TelegramService] ✅ Upload video chuẩn 100% thành công qua MTProto!`);
          resolve(true);
        } else {
          console.error(`[TelegramService] MTProto upload thất bại (code ${code}):`, stderr || stdout);
          resolve(false);
        }
      });

      child.on('error', (err) => {
        console.error(`[TelegramService] Lỗi spawn MTProto uploader:`, err.message);
        resolve(false);
      });
    });
  }

  /**
   * Upload document file to Telegram (such as .srt or fallback video)
   */
  public async sendDocument(docPath: string, caption?: string): Promise<boolean> {
    if (!this.isEnabled()) return false;
    if (!fs.existsSync(docPath)) return false;

    const token = (process.env.TELEGRAM_BOT_TOKEN || '').trim();
    const chatId = (process.env.TELEGRAM_CHAT_ID || '').trim();

    try {
      const fileBuffer = fs.readFileSync(docPath);
      const filename = path.basename(docPath);
      const blob = new Blob([fileBuffer]);

      const form = new FormData();
      form.append('chat_id', chatId);
      form.append('document', blob, filename);
      if (caption) {
        const safeCaption = caption.length > 1000 ? caption.substring(0, 995) + '...' : caption;
        form.append('caption', safeCaption);
        form.append('parse_mode', 'HTML');
      }

      const res = await fetch(`https://api.telegram.org/bot${token}/sendDocument`, {
        method: 'POST',
        body: form,
        signal: AbortSignal.timeout(180000),
      });

      const data = (await res.json()) as any;
      return Boolean(data.ok);
    } catch (e: any) {
      console.error('[TelegramService] Lỗi khi gửi file document:', e.message);
      return false;
    }
  }

  /**
   * Triggered automatically whenever any VideoJob finishes.
   */
  public async handleJobFinished(job: VideoJob): Promise<void> {
    if (!this.isEnabled()) return;

    if (job.status === 'COMPLETED') {
      await this.notifyJobCompleted(job);
    } else if (job.status === 'FAILED') {
      await this.notifyJobFailed(job);
    }
  }

  private async notifyJobCompleted(job: VideoJob): Promise<void> {
    const epStr = job.episodeNumber ? `Tập ${job.episodeNumber}` : 'Video';
    const seriesTitle = job.seriesName || 'Series Phim Ngắn';

    let caption =
      `🎬 <b>[HaruAI] Dịch Hoàn Tất: ${escapeHtml(seriesTitle)} (${epStr})</b>\n\n` +
      `📌 <b>Tập:</b> ${job.episodeNumber || 1}\n` +
      `🎞 <b>Series:</b> ${escapeHtml(seriesTitle)}\n`;

    if (job.episodeSummary) {
      caption += `💡 <b>Ký ức / Tóm tắt:</b> <i>${escapeHtml(job.episodeSummary)}</i>\n`;
    }

    if (job.sourceUrl) {
      caption += `🔗 <b>Nguồn gốc:</b> ${escapeHtml(job.sourceUrl)}\n`;
    }

    caption += `\n✨ <i>Được biên dịch & render tự động bởi HaruAI</i>`;

    // Locate video file on disk
    let videoDiskPath: string | null = null;
    if (job.outputUrl) {
      const cleanRel = job.outputUrl.replace(/^\//, '').split('/').join(path.sep);
      const fullCandidate = path.join(this.projectRoot, 'backend', 'public', cleanRel);
      if (fs.existsSync(fullCandidate)) {
        videoDiskPath = fullCandidate;
      }
    }

    if (!videoDiskPath && job.seriesSlug && job.episodeNumber) {
      const epCode = `ep${String(job.episodeNumber).padStart(3, '0')}`;
      const candidate = path.join(
        this.projectRoot,
        'backend',
        'public',
        'series',
        job.seriesSlug,
        '02_output',
        `${epCode}_vietsub.mp4`
      );
      if (fs.existsSync(candidate)) videoDiskPath = candidate;
    }

    if (!videoDiskPath) {
      const fallbackOut = path.join(this.projectRoot, 'backend', 'public', 'outputs', `${job.id}.mp4`);
      if (fs.existsSync(fallbackOut)) videoDiskPath = fallbackOut;
    }

    // Locate .srt file on disk
    let srtDiskPath: string | null = null;
    if (job.srtUrl) {
      const cleanRel = job.srtUrl.replace(/^\//, '').split('/').join(path.sep);
      const fullCandidate = path.join(this.projectRoot, 'backend', 'public', cleanRel);
      if (fs.existsSync(fullCandidate)) srtDiskPath = fullCandidate;
    }
    if (!srtDiskPath) {
      const candidateSrt = path.join(this.projectRoot, 'backend', 'public', 'outputs', `${job.id}.srt`);
      if (fs.existsSync(candidateSrt)) srtDiskPath = candidateSrt;
    }

    if (videoDiskPath) {
      // Gửi video gốc chuẩn 100% không nén (tự động chuyển sang MTProto Pyrogram nếu > 48MB)
      await this.sendVideo(videoDiskPath, caption);
    } else {
      // No video file found on disk, send notification message
      await this.sendMessage(caption);
    }

    // Also send the .srt subtitle file if available
    if (srtDiskPath) {
      const srtCaption = `📝 <b>File phụ đề Vietsub (.srt)</b> - ${escapeHtml(seriesTitle)} (${epStr})`;
      await this.sendDocument(srtDiskPath, srtCaption);
    }
  }

  private async notifyJobFailed(job: VideoJob): Promise<void> {
    const epStr = job.episodeNumber ? `Tập ${job.episodeNumber}` : 'Video';
    const seriesTitle = job.seriesName || 'Series Phim Ngắn';

    const text =
      `❌ <b>[HaruAI] Lỗi Xử Lý: ${escapeHtml(seriesTitle)} (${epStr})</b>\n\n` +
      `⚠️ <b>Nguyên nhân:</b> <code>${escapeHtml(job.errorMessage || 'Lỗi không xác định')}</code>\n` +
      (job.sourceUrl ? `🔗 <b>Nguồn:</b> ${escapeHtml(job.sourceUrl)}\n` : '') +
      `⏰ <b>Thời gian:</b> ${new Date().toLocaleString('vi-VN')}`;

    await this.sendMessage(text);
  }

  
}

export const telegramService = new TelegramService();
