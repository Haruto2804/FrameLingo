import path from 'path';

export function configPath(filename: string): string {
  const projectRoot = path.resolve(__dirname, '../../..');
  return path.join(process.env.HARU_CONFIG_DIR || projectRoot, filename);
}
