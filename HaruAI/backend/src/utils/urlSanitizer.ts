/**
 * URL Sanitizer & Normalizer for Douyin, TikTok, YouTube, and Kuaishou URLs.
 * Extracts clean URLs from cluttered share texts (emojis, Chinese copy, tracking params).
 */

export function cleanVideoUrl(rawUrl: string): string | null {
  if (!rawUrl || typeof rawUrl !== 'string') return null;
  const trimmed = rawUrl.trim();

  // Match URL pattern
  const urlMatch = trimmed.match(/https?:\/\/[^\s"'<>]+/i);
  if (!urlMatch) return null;

  let url = urlMatch[0];

  // Strip query tracking parameters (anything after '?')
  // e.g. https://www.douyin.com/video/123456?previous_page=... -> https://www.douyin.com/video/123456
  // But preserve base path
  if (url.includes('?')) {
    url = url.split('?')[0];
  }

  // Normalize trailing slash for short urls like v.douyin.com
  url = url.replace(/\/+$/, '');
  if (url.includes('v.douyin.com')) {
    url += '/';
  }

  // Validate supported video domains
  const supportedDomains = ['douyin.com', 'tiktok.com', 'youtube.com', 'youtu.be', 'kuaishou.com'];
  const hasSupportedDomain = supportedDomains.some((d) => url.toLowerCase().includes(d));

  return hasSupportedDomain ? url : null;
}

export function extractCleanVideoUrls(rawText: string): string[] {
  if (!rawText || typeof rawText !== 'string') return [];

  // Match all http/https URLs in the text
  const urlRegex = /https?:\/\/[^\s"'<>]+/gi;
  const matches = rawText.match(urlRegex) || [];

  const seen = new Set<string>();
  const results: string[] = [];

  for (const m of matches) {
    const cleaned = cleanVideoUrl(m);
    if (cleaned && !seen.has(cleaned)) {
      seen.add(cleaned);
      results.push(cleaned);
    }
  }

  return results;
}

export function slugify(text: string): string {
  return text
    .toString()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '') // Remove Vietnamese accents
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-') // Replace non-alphanumeric with -
    .replace(/^-+|-+$/g, '') || 'series';
}

