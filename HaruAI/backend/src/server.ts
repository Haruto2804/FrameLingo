import dotenv from 'dotenv';
import fs from 'fs';
import { configPath } from './utils/runtimePaths';

// Ensure global tools (FFmpeg, Python) are always available in PATH across all Windows accounts
if (process.platform === 'win32') {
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
  process.env.PATH = curEnvPath;
}

// Load .env from root HaruAI or backend folder
dotenv.config({
  path: configPath('.env'),
  override: Boolean(process.env.HARU_CONFIG_DIR),
});
dotenv.config();

import { createApp } from './app';

const PORT = process.env.PORT || 4000;
const HOST = process.env.HOST || '0.0.0.0';
const app = createApp();

app.listen(Number(PORT), HOST, () => {
  console.log(`[HaruAI Backend] Server đang chạy tại http://${HOST}:${PORT}`);
  console.log(`[Health check] http://${HOST}:${PORT}/api/health`);
});
