import { Router, Request, Response } from 'express';
import fs from 'fs';
import { telegramService } from '../services/telegram.service';
import { configPath } from '../utils/runtimePaths';

const router = Router();
const rootEnvPath = configPath('.env');

/**
 * GET /api/settings/gemini
 * Get current Gemini API configuration status
 */
router.get('/gemini', (req: Request, res: Response) => {
  const key = process.env.GEMINI_API_KEY || '';
  const maskedKey = key
    ? `${key.substring(0, 6)}...${key.substring(key.length - 4)}`
    : '';
  const model = process.env.GEMINI_MODEL || 'gemini-3.5-flash-lite';
  const isEnabled = process.env.GEMINI_ENABLED !== 'false';

  res.json({
    success: true,
    data: {
      isConfigured: !!key,
      maskedKey,
      model,
      enabled: isEnabled,
    },
  });
});

/**
 * POST /api/settings/gemini
 * Save Gemini API Key, Model, and Enabled status into memory and .env file
 */
router.post('/gemini', (req: Request, res: Response) => {
  const { apiKey, model, enabled } = req.body;
  const currentKey = process.env.GEMINI_API_KEY || '';

  // Use provided key or keep existing key
  let cleanKey = currentKey;
  if (typeof apiKey === 'string') {
    cleanKey = apiKey.trim();
  }

  const cleanModel = (model || process.env.GEMINI_MODEL || 'gemini-3.5-flash-lite').trim();
  const newEnabled = typeof enabled === 'boolean' ? enabled : (process.env.GEMINI_ENABLED !== 'false');

  process.env.GEMINI_API_KEY = cleanKey;
  process.env.GEMINI_MODEL = cleanModel;
  process.env.GEMINI_ENABLED = newEnabled ? 'true' : 'false';

  try {
    let envContent = '';
    if (fs.existsSync(rootEnvPath)) {
      envContent = fs.readFileSync(rootEnvPath, 'utf-8');
      if (/^GEMINI_API_KEY=/m.test(envContent)) {
        envContent = envContent.replace(/^GEMINI_API_KEY=.*$/m, `GEMINI_API_KEY=${cleanKey}`);
      } else {
        envContent += `\nGEMINI_API_KEY=${cleanKey}`;
      }

      if (/^GEMINI_MODEL=/m.test(envContent)) {
        envContent = envContent.replace(/^GEMINI_MODEL=.*$/m, `GEMINI_MODEL=${cleanModel}`);
      } else {
        envContent += `\nGEMINI_MODEL=${cleanModel}`;
      }

      if (/^GEMINI_ENABLED=/m.test(envContent)) {
        envContent = envContent.replace(/^GEMINI_ENABLED=.*$/m, `GEMINI_ENABLED=${newEnabled}`);
      } else {
        envContent += `\nGEMINI_ENABLED=${newEnabled}`;
      }
    } else {
      envContent = `# HaruAI Environment Variables\nGEMINI_API_KEY=${cleanKey}\nGEMINI_MODEL=${cleanModel}\nGEMINI_ENABLED=${newEnabled}\nPORT=4000\n`;
    }

    fs.writeFileSync(rootEnvPath, envContent.trim() + '\n', 'utf-8');
  } catch (err: any) {
    console.warn('[Settings] Không thể ghi file .env:', err.message);
  }

  return res.json({
    success: true,
    message: newEnabled
      ? 'Đã lưu cấu hình Gemini API Key thành công!'
      : 'Đã lưu cấu hình! Gemini API hiện đang TẮT (bỏ qua dịch SRT).',
    data: {
      isConfigured: !!cleanKey,
      maskedKey: cleanKey ? `${cleanKey.substring(0, 6)}...${cleanKey.substring(cleanKey.length - 4)}` : '',
      model: cleanModel,
      enabled: newEnabled,
    },
  });
});

/**
 * POST /api/settings/gemini/test
 * Test if the provided or stored Gemini API Key works
 */
router.post('/gemini/test', async (req: Request, res: Response) => {
  const key = req.body.apiKey ? String(req.body.apiKey).trim() : process.env.GEMINI_API_KEY;

  if (!key) {
    return res.status(400).json({
      success: false,
      error: 'Chưa có Gemini API Key để kiểm tra. Vui lòng nhập key hoặc lưu vào .env.',
    });
  }

  try {
    const testUrl = `https://generativelanguage.googleapis.com/v1beta/models?key=${key}`;
    const testRes = await fetch(testUrl);

    if (testRes.ok) {
      const data = (await testRes.json()) as any;
      const models = (data.models || []).map((m: any) =>
        (m.name || '').replace('models/', '')
      );
      return res.json({
        success: true,
        message: 'Kết nối Google Gemini API thành công! API Key hợp lệ 100%.',
        availableFlashModels: models.filter((m: string) => m.includes('flash')),
      });
    } else {
      const errData = (await testRes.json().catch(() => ({}))) as any;
      const errMsg =
        errData.error?.message || `HTTP ${testRes.status}: ${testRes.statusText}`;
      return res.status(400).json({
        success: false,
        error: `Google Gemini từ chối: ${errMsg}`,
      });
    }
  } catch (err: any) {
    return res.status(500).json({
      success: false,
      error: `Không thể kết nối đến máy chủ Google: ${err.message}`,
    });
  }
});

/**
 * GET /api/settings/telegram
 * Get current Telegram Bot configuration status
 */
router.get('/telegram', (req: Request, res: Response) => {
  res.json({
    success: true,
    data: telegramService.getConfig(),
  });
});

/**
 * POST /api/settings/telegram
 * Save Telegram Bot token, chatId, enabled
 */
router.post('/telegram', (req: Request, res: Response) => {
  const { botToken, chatId, enabled } = req.body;
  const currentToken = process.env.TELEGRAM_BOT_TOKEN || '';
  const currentChatId = process.env.TELEGRAM_CHAT_ID || '';

  const cleanToken = typeof botToken === 'string' && botToken.trim() ? botToken.trim() : currentToken;
  const cleanChatId = typeof chatId === 'string' && chatId.trim() ? chatId.trim() : currentChatId;

  telegramService.saveConfig(cleanToken, cleanChatId, enabled);

  res.json({
    success: true,
    message: 'Đã lưu cấu hình Telegram Bot thành công!',
    data: telegramService.getConfig(),
  });
});

/**
 * POST /api/settings/telegram/test
 * Test Telegram bot connection and send test message
 */
router.post('/telegram/test', async (req: Request, res: Response) => {
  const { botToken, chatId } = req.body;
  const result = await telegramService.testConnection(botToken, chatId);
  if (result.success) {
    return res.json({
      success: true,
      message: result.message,
      botUsername: result.botUsername,
    });
  } else {
    return res.status(400).json({
      success: false,
      error: result.error,
    });
  }
});

/**
 * GET /api/settings/whisper
 * Get current Faster-Whisper model configuration status
 */
router.get('/whisper', (req: Request, res: Response) => {
  const model = process.env.WHISPER_MODEL || 'large-v3';
  const availableModels = [
    { id: 'large-v3', name: 'large-v3 (Chuẩn nhất - OpenAI)', desc: 'Độ chính xác cao nhất, bóc băng tiếng Trung & Việt chuẩn nhất.' },
    { id: 'large-v3-turbo', name: 'large-v3-turbo (Siêu tốc 8x)', desc: 'Tối ưu tốc độ cao, tiết kiệm VRAM.' },
    { id: 'large-v2', name: 'large-v2 (Ổn định)', desc: 'Bản Whisper cổ điển ổn định.' },
    { id: 'medium', name: 'medium (Cân bằng)', desc: 'Tốc độ cao, cân bằng cho GPU trung bình.' },
    { id: 'small', name: 'small (Siêu nhẹ)', desc: 'Chạy tốt trên CPU.' }
  ];

  res.json({
    success: true,
    data: {
      model,
      availableModels,
    },
  });
});

/**
 * POST /api/settings/whisper
 * Save Faster-Whisper model into memory and .env file
 */
router.post('/whisper', (req: Request, res: Response) => {
  const { model } = req.body;
  const cleanModel = (model || process.env.WHISPER_MODEL || 'large-v3').trim();

  process.env.WHISPER_MODEL = cleanModel;

  try {
    let envContent = '';
    if (fs.existsSync(rootEnvPath)) {
      envContent = fs.readFileSync(rootEnvPath, 'utf-8');
      if (/^WHISPER_MODEL=/m.test(envContent)) {
        envContent = envContent.replace(/^WHISPER_MODEL=.*$/m, `WHISPER_MODEL=${cleanModel}`);
      } else {
        envContent += `\nWHISPER_MODEL=${cleanModel}`;
      }
    } else {
      envContent = `WHISPER_MODEL=${cleanModel}\nPORT=4000\n`;
    }

    fs.writeFileSync(rootEnvPath, envContent.trim() + '\n', 'utf-8');
  } catch (err: any) {
    console.warn('[Settings] Không thể ghi file .env cho WHISPER_MODEL:', err.message);
  }

  return res.json({
    success: true,
    message: `Đã chuyển đổi Faster-Whisper Model sang "${cleanModel}" thành công!`,
    data: {
      model: cleanModel,
    },
  });
});

export default router;
