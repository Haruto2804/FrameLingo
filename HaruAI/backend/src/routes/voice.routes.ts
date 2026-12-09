import { Router, Request, Response } from 'express';
import { voiceService } from '../services/voice.service';

const router = Router();

/**
 * GET /api/voices
 * Lấy toàn bộ danh sách giọng đọc, giọng đang kích hoạt, và thống kê key pool
 */
router.get('/', (_req: Request, res: Response) => {
  const voices = voiceService.listVoices();
  const activeVoiceId = voiceService.getActiveVoiceId();
  const keys = voiceService.listElevenLabsKeys();

  const maskedKeys = keys.map(k => (k.length > 8 ? `${k.substring(0, 4)}...${k.substring(k.length - 4)}` : '****'));

  res.json({
    success: true,
    data: {
      activeVoiceId,
      totalVoices: voices.length,
      voices,
      keyPool: {
        elevenlabs: {
          totalKeys: keys.length,
          keysMasked: maskedKeys,
        },
      },
    },
  });
});

/**
 * POST /api/voices/default
 * Đặt giọng đọc mặc định cho các video sau này
 */
router.post('/default', (req: Request, res: Response) => {
  const { voiceId } = req.body;
  if (!voiceId) {
    return res.status(400).json({ success: false, error: 'Thiếu tham số voiceId' });
  }

  const ok = voiceService.setActiveVoiceId(voiceId);
  if (!ok) {
    return res.status(404).json({ success: false, error: `Không tìm thấy giọng đọc với ID: ${voiceId}` });
  }

  return res.json({
    success: true,
    message: `Đã đặt giọng mặc định thành công: ${voiceId}`,
    data: { activeVoiceId: voiceId },
  });
});

/**
 * POST /api/voices/preview
 * Tạo đoạn âm thanh nghe thử ngắn (MP3) cho giọng đọc được chọn
 */
router.post('/preview', async (req: Request, res: Response) => {
  const { voiceId, text } = req.body;
  if (!voiceId) {
    return res.status(400).json({ success: false, error: 'Thiếu tham số voiceId' });
  }

  try {
    const result = await voiceService.generatePreview(voiceId, text);
    return res.json({
      success: true,
      message: 'Đã tạo âm thanh nghe thử thành công!',
      data: result,
    });
  } catch (err: any) {
    return res.status(500).json({
      success: false,
      error: `Không thể tạo audio preview: ${err.message}`,
    });
  }
});

/**
 * POST /api/voices
 * Thêm một giọng đọc mới vào kho
 */
router.post('/', (req: Request, res: Response) => {
  const { name, voiceId, provider, gender, description, apiKey } = req.body;
  if (!voiceId || !name) {
    return res.status(400).json({ success: false, error: 'Tên giọng và Voice ID là bắt buộc' });
  }

  const newVoice = voiceService.addVoice({
    name,
    voiceId,
    provider: provider || 'custom',
    gender: gender || 'Khác',
    description: description || '',
    apiKey,
  });

  return res.json({
    success: true,
    message: `Đã thêm giọng đọc "${name}" thành công!`,
    data: newVoice,
  });
});

/**
 * PUT /api/voices/:id
 * Sửa thông tin giọng đọc
 */
router.put('/:id', (req: Request, res: Response) => {
  const id = String(req.params.id);
  const updates = req.body;

  const updated = voiceService.updateVoice(id, updates);
  if (!updated) {
    return res.status(404).json({ success: false, error: `Không tìm thấy giọng đọc: ${id}` });
  }

  return res.json({
    success: true,
    message: `Đã cập nhật giọng đọc "${updated.name}" thành công!`,
    data: updated,
  });
});

/**
 * DELETE /api/voices/:id
 * Xóa một giọng đọc khỏi kho
 */
router.delete('/:id', (req: Request, res: Response) => {
  const id = String(req.params.id);
  const ok = voiceService.deleteVoice(id);

  if (!ok) {
    return res.status(400).json({
      success: false,
      error: `Không thể xóa giọng "${id}". (Các giọng mặc định hệ thống được bảo vệ không thể xóa)`,
    });
  }

  return res.json({
    success: true,
    message: `Đã xóa giọng đọc "${id}" khỏi kho thành công!`,
  });
});

/**
 * GET /api/voices/keys/status
 * Kiểm tra tình trạng trực tiếp của toàn bộ API Keys (Gemini & ElevenLabs)
 */
router.get('/keys/status', async (_req: Request, res: Response) => {
  try {
    const report = await voiceService.checkKeysStatus();
    return res.json({
      success: true,
      message: 'Kiểm tra tình trạng API Keys hoàn tất!',
      data: report,
    });
  } catch (err: any) {
    return res.status(500).json({
      success: false,
      error: `Lỗi kiểm tra API keys: ${err.message}`,
    });
  }
});

/**
 * GET /api/voices/keys
 * Lấy danh sách API Key ElevenLabs
 */
router.get('/keys', (_req: Request, res: Response) => {
  const keys = voiceService.listElevenLabsKeys();
  const maskedKeys = keys.map(k => (k.length > 8 ? `${k.substring(0, 4)}...${k.substring(k.length - 4)}` : '****'));

  res.json({
    success: true,
    data: {
      provider: 'elevenlabs',
      totalKeys: keys.length,
      keysMasked: maskedKeys,
    },
  });
});

/**
 * POST /api/voices/keys
 * Thêm một API Key mới vào danh sách xoay tua
 */
router.post('/keys', (req: Request, res: Response) => {
  const { key, keys } = req.body;
  const input = (key || keys) as string;
  if (!input || typeof input !== 'string' || !input.trim()) {
    return res.status(400).json({ success: false, error: 'Thiếu API Key hoặc Key không hợp lệ' });
  }

  const result = voiceService.addElevenLabsKey(input.trim());
  if (!result.success) {
    return res.status(500).json({ success: false, error: 'Lỗi ghi API Key vào file' });
  }

  return res.json({
    success: true,
    message: `Đã xử lý thêm ${result.added} API Key mới!`,
    data: {
      added: result.added,
      totalKeys: result.total,
    },
    totalKeys: result.total,
  });
});

/**
 * DELETE /api/voices/keys
 * Xóa một API Key khỏi pool
 */
router.delete('/keys', (req: Request, res: Response) => {
  const { key } = req.body;
  if (!key || typeof key !== 'string') {
    return res.status(400).json({ success: false, error: 'Thiếu API Key' });
  }

  const ok = voiceService.deleteElevenLabsKey(key.trim());
  return res.json({
    success: ok,
    message: ok ? 'Đã xóa API Key khỏi pool thành công!' : 'Key không tồn tại hoặc lỗi file',
    totalKeys: voiceService.listElevenLabsKeys().length,
  });
});

export default router;
