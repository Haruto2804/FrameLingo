import fs from 'fs';
import path from 'path';
import { spawn } from 'child_process';
import { configPath } from '../utils/runtimePaths';

export interface VoiceItem {
  id: string;
  name: string;
  voiceId: string;
  provider: 'edge-tts' | 'elevenlabs' | 'gemini' | 'capcut' | 'vieneu' | 'custom';
  gender?: 'Nam' | 'Nữ' | 'Khác';
  description?: string;
  isBuiltin?: boolean;
  apiKey?: string;
}

export interface VoiceStore {
  activeVoiceId: string;
  voices: VoiceItem[];
}

export const DEFAULT_BUILTIN_VOICES: VoiceItem[] = [
  {
    id: 'vi-VN-HoaiMyNeural',
    name: 'Hoài My',
    voiceId: 'vi-VN-HoaiMyNeural',
    provider: 'edge-tts',
    gender: 'Nữ',
    description: 'Giọng nữ truyền cảm, tự nhiên, kịch tính drama (Edge-TTS miễn phí)',
    isBuiltin: true,
  },
  {
    id: 'vi-VN-NamMinhNeural',
    name: 'Nam Minh',
    voiceId: 'vi-VN-NamMinhNeural',
    provider: 'edge-tts',
    gender: 'Nam',
    description: 'Giọng nam trầm ấm, đĩnh đạc, dẫn truyện (Edge-TTS miễn phí)',
    isBuiltin: true,
  },
  {
    id: 'el_sarah',
    name: 'Sarah',
    voiceId: 'EXAVITQu4vr4xnSDxMaL',
    provider: 'elevenlabs',
    gender: 'Nữ',
    description: 'Giọng nữ tự tin, biểu cảm sâu sắc, kịch tính điện ảnh cao (ElevenLabs)',
    isBuiltin: true,
  },
  {
    id: 'el_george',
    name: 'George',
    voiceId: 'JBFqnCBsd6RMkjVDRZzb',
    provider: 'elevenlabs',
    gender: 'Nam',
    description: 'Giọng nam trầm ấm, người kể chuyện phim lôi cuốn (ElevenLabs)',
    isBuiltin: true,
  },
  {
    id: 'el_liam',
    name: 'Liam',
    voiceId: 'TX3LPaxmHKxFdv7VOQHJ',
    provider: 'elevenlabs',
    gender: 'Nam',
    description: 'Giọng nam trẻ trung, năng động, chuẩn TikTok/Reels (ElevenLabs)',
    isBuiltin: true,
  },
  {
    id: 'el_alice',
    name: 'Alice',
    voiceId: 'Xb7hH8MSUJpSbSDYk0k2',
    provider: 'elevenlabs',
    gender: 'Nữ',
    description: 'Giọng nữ trong trẻo, tự nhiên, phát thanh viên rõ chữ (ElevenLabs)',
    isBuiltin: true,
  },
  {
    id: 'el_charlie',
    name: 'Charlie',
    voiceId: 'IKne3meq5aSn9XLyUdCD',
    provider: 'elevenlabs',
    gender: 'Nam',
    description: 'Giọng nam tự tin, phóng khoáng, tự nhiên (ElevenLabs)',
    isBuiltin: true,
  },
  {
    id: 'el_manbo',
    name: 'Manbo',
    voiceId: 'NIze0SMhXMGPF6MCm7q0',
    provider: 'elevenlabs',
    gender: 'Nam',
    description: 'Giọng đọc review phim đặc trưng (ElevenLabs xoay tua key)',
    isBuiltin: true,
  },
  {
    id: 'gemini_aoede',
    name: 'Aoede',
    voiceId: 'Aoede',
    provider: 'gemini',
    gender: 'Nữ',
    description: 'Giọng nữ Studio AI sâu lắng, ấm áp, truyền cảm (Google 24kHz)',
    isBuiltin: true,
  },
  {
    id: 'gemini_kore',
    name: 'Kore',
    voiceId: 'Kore',
    provider: 'gemini',
    gender: 'Nữ',
    description: 'Giọng nữ dịu dàng, thanh thoát, êm dịu (Google 24kHz)',
    isBuiltin: true,
  },
  {
    id: 'gemini_puck',
    name: 'Puck',
    voiceId: 'Puck',
    provider: 'gemini',
    gender: 'Nam',
    description: 'Giọng nam sinh động, hóm hỉnh, bắt tai (Google 24kHz)',
    isBuiltin: true,
  },
  {
    id: 'gemini_charon',
    name: 'Charon',
    voiceId: 'Charon',
    provider: 'gemini',
    gender: 'Nam',
    description: 'Giọng nam trầm, dứt khoát, điềm tĩnh (Google 24kHz)',
    isBuiltin: true,
  },
  {
    id: 'gemini_fenrir',
    name: 'Fenrir',
    voiceId: 'Fenrir',
    provider: 'gemini',
    gender: 'Nam',
    description: 'Giọng nam mạnh mẽ, uy lực, kịch tính cao (Google 24kHz)',
    isBuiltin: true,
  },
];

export class VoiceService {
  private static instance: VoiceService;
  private readonly projectRoot: string;
  private readonly dataFilePath: string;
  private readonly keysFilePath: string;
  private readonly outputsDir: string;

  private constructor() {
    this.projectRoot = path.resolve(__dirname, '../../../');
    this.dataFilePath = path.join(this.projectRoot, 'backend', 'data', 'voices.json');
    this.keysFilePath = configPath('elevenlabs_keys.txt');
    this.outputsDir = path.join(this.projectRoot, 'backend', 'public', 'outputs');

    if (!fs.existsSync(this.outputsDir)) {
      fs.mkdirSync(this.outputsDir, { recursive: true });
    }
  }

  public static getInstance(): VoiceService {
    if (!VoiceService.instance) {
      VoiceService.instance = new VoiceService();
    }
    return VoiceService.instance;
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

  private loadStore(): VoiceStore {
    let store: VoiceStore = {
      activeVoiceId: 'vi-VN-HoaiMyNeural',
      voices: [...DEFAULT_BUILTIN_VOICES],
    };

    if (fs.existsSync(this.dataFilePath)) {
      try {
        const raw = fs.readFileSync(this.dataFilePath, 'utf-8');
        const parsed = JSON.parse(raw);
        if (parsed && Array.isArray(parsed.voices)) {
          const existingIds = new Set(parsed.voices.map((v: VoiceItem) => v.id));
          const missingBuiltins = DEFAULT_BUILTIN_VOICES.filter(bv => !existingIds.has(bv.id));
          store = {
            activeVoiceId: parsed.activeVoiceId || 'vi-VN-HoaiMyNeural',
            voices: [...parsed.voices, ...missingBuiltins],
          };
        }
      } catch (e) {
        console.warn('[VoiceService] Lỗi đọc voices.json, dùng dữ liệu mặc định:', e);
      }
    } else {
      this.saveStore(store);
    }
    return store;
  }

  public resolveVoiceId(voiceId?: string): string {
    const store = this.loadStore();
    const targetId = (voiceId || store.activeVoiceId || 'vi-VN-HoaiMyNeural').trim();
    const found = store.voices.find(v => v.id === targetId || v.voiceId === targetId);
    if (!found) return targetId;

    const actualVoiceId = found.voiceId || found.id || targetId;

    if (found.provider === 'gemini' && !actualVoiceId.startsWith('gemini:')) {
      return `gemini:${actualVoiceId}`;
    }
    if (found.provider === 'elevenlabs' && !actualVoiceId.startsWith('el:') && !actualVoiceId.startsWith('elevenlabs:')) {
      return `el:${actualVoiceId}`;
    }
    if (found.provider === 'capcut' && !actualVoiceId.startsWith('capcut:')) {
      return `capcut:${actualVoiceId}`;
    }
    if (found.provider === 'vieneu' && !actualVoiceId.startsWith('vieneu:')) {
      return `vieneu:${actualVoiceId}`;
    }
    return actualVoiceId;
  }

  private saveStore(store: VoiceStore): boolean {
    try {
      const dir = path.dirname(this.dataFilePath);
      if (!fs.existsSync(dir)) {
        fs.mkdirSync(dir, { recursive: true });
      }
      fs.writeFileSync(this.dataFilePath, JSON.stringify(store, null, 2), 'utf-8');
      return true;
    } catch (e) {
      console.error('[VoiceService] Lỗi ghi voices.json:', e);
      return false;
    }
  }

  public listVoices(): VoiceItem[] {
    return this.loadStore().voices;
  }

  public getActiveVoiceId(): string {
    return this.loadStore().activeVoiceId || 'vi-VN-HoaiMyNeural';
  }

  public setActiveVoiceId(voiceId: string): boolean {
    const store = this.loadStore();
    const found = store.voices.find(v => v.id === voiceId || v.voiceId === voiceId);
    if (!found) {
      return false;
    }
    store.activeVoiceId = found.id;
    return this.saveStore(store);
  }

  public addVoice(voice: Partial<VoiceItem>): VoiceItem {
    const store = this.loadStore();
    const id = (voice.id || voice.voiceId || `voice_${Date.now()}`).trim();
    const cleanVoiceId = (voice.voiceId || id).trim();

    const existingIdx = store.voices.findIndex(v => v.id === id || v.voiceId === cleanVoiceId);
    const newItem: VoiceItem = {
      id,
      name: (voice.name || id).trim(),
      voiceId: cleanVoiceId,
      provider: voice.provider || 'custom',
      gender: voice.gender || 'Khác',
      description: (voice.description || '').trim(),
      isBuiltin: false,
      apiKey: voice.apiKey ? voice.apiKey.trim() : undefined,
    };

    if (existingIdx >= 0) {
      store.voices[existingIdx] = { ...store.voices[existingIdx], ...newItem };
    } else {
      store.voices.push(newItem);
    }

    this.saveStore(store);
    return newItem;
  }

  public updateVoice(id: string, updates: Partial<VoiceItem>): VoiceItem | null {
    const store = this.loadStore();
    const idx = store.voices.findIndex(v => v.id === id || v.voiceId === id);
    if (idx < 0) return null;

    store.voices[idx] = {
      ...store.voices[idx],
      ...updates,
      id: store.voices[idx].id, // keep immutable id
    };

    this.saveStore(store);
    return store.voices[idx];
  }

  public deleteVoice(id: string): boolean {
    const store = this.loadStore();
    const idx = store.voices.findIndex(v => v.id === id || v.voiceId === id);
    if (idx < 0) return false;

    // Không cho phép xóa giọng mặc định của hệ thống
    if (store.voices[idx].isBuiltin) {
      return false;
    }

    store.voices.splice(idx, 1);
    if (store.activeVoiceId === id) {
      store.activeVoiceId = 'vi-VN-HoaiMyNeural';
    }
    return this.saveStore(store);
  }

  public async generatePreview(voiceId: string, text?: string): Promise<{ audioUrl: string; duration?: number }> {
    const store = this.loadStore();
    const targetVoice = store.voices.find(v => v.id === voiceId || v.voiceId === voiceId);
    const resolvedVoiceId = this.resolveVoiceId(voiceId);

    // Cache permanent preview files per voiceId so each voice is synthesized ONLY ONCE, preserving 100% credit!
    const safeVoiceKey = resolvedVoiceId.replace(/[^a-zA-Z0-9_-]/g, '_');
    const cachedFilename = `preview_cache_${safeVoiceKey}.mp3`;
    const cachedPath = path.join(this.outputsDir, cachedFilename);

    if (fs.existsSync(cachedPath) && fs.statSync(cachedPath).size > 1000) {
      return { audioUrl: `/outputs/${cachedFilename}` };
    }

    const voiceDisplayName = targetVoice ? targetVoice.name : resolvedVoiceId;
    const sampleText = text && text.trim() ? text.trim() : `Xin chào! Đây là bản nghe thử giọng đọc ${voiceDisplayName} trên hệ thống HaruAI.`;

    const args = [
      '-m', 'worker.cli',
      '--mode', 'preview_tts',
      '--voice', resolvedVoiceId,
      '--text', sampleText,
      '--out', cachedPath,
    ];

    return new Promise((resolve, reject) => {
      const proc = spawn(this.getPythonExecutable(), args, {
        cwd: this.projectRoot,
        env: this.getGlobalEnv(),
      });

      let errOutput = '';
      proc.stderr.on('data', (d) => {
        errOutput += d.toString();
      });

      proc.on('close', (code) => {
        if (code === 0 && fs.existsSync(cachedPath) && fs.statSync(cachedPath).size > 0) {
          resolve({ audioUrl: `/outputs/${cachedFilename}` });
        } else {
          reject(new Error(`Tạo audio preview thất bại (code ${code}): ${errOutput.slice(0, 200)}`));
        }
      });
    });
  }

  public listElevenLabsKeys(): string[] {
    if (!fs.existsSync(this.keysFilePath)) {
      return [];
    }
    try {
      const lines = fs.readFileSync(this.keysFilePath, 'utf-8').split('\n');
      const keys: string[] = [];
      for (const line of lines) {
        const match = line.match(/(sk_[a-zA-Z0-9]{20,})/);
        if (match) {
          const k = match[1].trim();
          if (!keys.includes(k) && !k.includes('test_key')) {
            keys.push(k);
          }
        }
      }
      return keys;
    } catch {
      return [];
    }
  }

  public addElevenLabsKey(keyInput: string): { success: boolean; added: number; total: number } {
    const rawList = keyInput.split(/[\r\n,;\s]+/);
    const currentKeys = this.listElevenLabsKeys();
    let addedCount = 0;

    for (const raw of rawList) {
      const cleanKey = raw.trim().replace(/["']/g, '');
      if (cleanKey && cleanKey.length >= 10 && !cleanKey.startsWith('#') && !currentKeys.includes(cleanKey)) {
        currentKeys.push(cleanKey);
        addedCount++;
      }
    }

    if (addedCount > 0) {
      try {
        let content = '# =====================================================================\n# DANH SÁCH ELEVENLABS API KEYS\n# =====================================================================\n';
        content += currentKeys.join('\n') + '\n';
        fs.writeFileSync(this.keysFilePath, content, 'utf-8');
      } catch (e) {
        console.error('[VoiceService] Lỗi ghi elevenlabs_keys.txt:', e);
        return { success: false, added: 0, total: this.listElevenLabsKeys().length };
      }
    }

    return { success: true, added: addedCount, total: currentKeys.length };
  }

  public deleteElevenLabsKey(key: string): boolean {
    const cleanKey = key.trim().replace(/["']/g, '');
    if (!fs.existsSync(this.keysFilePath)) return false;

    try {
      const lines = fs.readFileSync(this.keysFilePath, 'utf-8').split('\n');
      const filtered = lines.filter(l => {
        const c = l.trim().replace(/["']/g, '');
        return c !== cleanKey;
      });
      fs.writeFileSync(this.keysFilePath, filtered.join('\n'), 'utf-8');
      return true;
    } catch {
      return false;
    }
  }

  public async checkKeysStatus(): Promise<{
    gemini: {
      configured: boolean;
      valid: boolean;
      maskedKey: string;
      model: string;
      ttsVoice?: string;
      ttsModel?: string;
      ttsStatus?: string;
      error?: string;
    };
    elevenlabs: {
      totalKeys: number;
      activeCount: number;
      exhaustedCount: number;
      invalidCount: number;
      keys: Array<{
        maskedKey: string;
        status: 'active' | 'exhausted' | 'invalid';
        tier?: string;
        used?: number;
        limit?: number;
        remaining?: number;
        error?: string;
      }>;
    };
    edgeTts: {
      status: string;
      description: string;
    };
  }> {
    // 1. Kiểm tra Gemini API Key & Gemini TTS
    let geminiKey = process.env.GEMINI_API_KEY || '';
    if (!geminiKey) {
      const envPath = configPath('.env');
      if (fs.existsSync(envPath)) {
        try {
          const envContent = fs.readFileSync(envPath, 'utf-8');
          const m = envContent.match(/GEMINI_API_KEY\s*=\s*([^\r\n]+)/);
          if (m) geminiKey = m[1].trim().replace(/["']/g, '');
        } catch {}
      }
    }
    const geminiModel = process.env.GEMINI_MODEL || 'gemini-3.5-flash-lite';
    const geminiTtsVoice = process.env.GEMINI_TTS_VOICE || 'Aoede';
    let geminiValid = false;
    let geminiError: string | undefined;

    if (geminiKey) {
      try {
        const testRes = await fetch(`https://generativelanguage.googleapis.com/v1beta/models?key=${geminiKey}`, {
          signal: AbortSignal.timeout(5000),
        });
        if (testRes.ok) {
          geminiValid = true;
        } else {
          const errData = await testRes.json().catch(() => ({})) as any;
          geminiError = errData.error?.message || `HTTP ${testRes.status}`;
        }
      } catch (e: any) {
        geminiError = e.message;
      }
    }

    const maskedGemini = geminiKey
      ? `${geminiKey.substring(0, 6)}...${geminiKey.substring(geminiKey.length - 4)}`
      : 'Chưa cấu hình';

    // 2. Kiểm tra ElevenLabs Key Pool
    const keys = this.listElevenLabsKeys();
    const elResults: Array<{
      maskedKey: string;
      status: 'active' | 'exhausted' | 'invalid';
      tier?: string;
      used?: number;
      limit?: number;
      remaining?: number;
      error?: string;
    }> = [];

    let activeCount = 0;
    let exhaustedCount = 0;
    let invalidCount = 0;

    for (const k of keys) {
      const masked = k.length > 8 ? `${k.substring(0, 4)}...${k.substring(k.length - 4)}` : '****';
      try {
        const res = await fetch('https://api.elevenlabs.io/v1/user/subscription', {
          headers: { 'xi-api-key': k },
          signal: AbortSignal.timeout(6000),
        });

        if (res.ok) {
          const data = await res.json() as any;
          const used = data.character_count || 0;
          const limit = data.character_limit || 10000;
          const remaining = Math.max(0, limit - used);
          const tier = data.tier || 'free';

          if (remaining <= 0) {
            exhaustedCount++;
            elResults.push({
              maskedKey: masked,
              status: 'exhausted',
              tier,
              used,
              limit,
              remaining: 0,
              error: 'Đã hết 10,000 credit',
            });
          } else {
            activeCount++;
            elResults.push({
              maskedKey: masked,
              status: 'active',
              tier,
              used,
              limit,
              remaining,
            });
          }
        } else if (res.status === 401) {
          invalidCount++;
          elResults.push({
            maskedKey: masked,
            status: 'invalid',
            error: 'API Key không hợp lệ hoặc đã bị thu hồi',
          });
        } else if (res.status === 402 || res.status === 429) {
          exhaustedCount++;
          elResults.push({
            maskedKey: masked,
            status: 'exhausted',
            error: `Hết hạn mức (HTTP ${res.status})`,
          });
        } else {
          invalidCount++;
          elResults.push({
            maskedKey: masked,
            status: 'invalid',
            error: `Lỗi kết nối HTTP ${res.status}`,
          });
        }
      } catch (e: any) {
        invalidCount++;
        elResults.push({
          maskedKey: masked,
          status: 'invalid',
          error: e.message || 'Timeout',
        });
      }
    }

    return {
      gemini: {
        configured: !!geminiKey,
        valid: geminiValid,
        maskedKey: maskedGemini,
        model: geminiModel,
        ttsVoice: geminiTtsVoice,
        ttsModel: 'gemini-3.1-flash-tts-preview',
        ttsStatus: geminiValid ? 'online' : 'error',
        error: geminiError,
      },
      elevenlabs: {
        totalKeys: keys.length,
        activeCount,
        exhaustedCount,
        invalidCount,
        keys: elResults,
      },
      edgeTts: {
        status: 'online',
        description: 'Miễn phí, không giới hạn băng thông (Microsoft Azure Neural)',
      },
    };
  }
}

export const voiceService = VoiceService.getInstance();

