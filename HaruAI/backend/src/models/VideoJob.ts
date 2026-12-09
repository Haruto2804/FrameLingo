export type JobStatus = 'QUEUED' | 'PROCESSING' | 'COMPLETED' | 'FAILED';

export interface CompletedPart {
  partIndex: number;
  totalParts: number;
  outputUrl: string;
  srtUrl?: string;
  summary?: string;
  duration?: number;
}

export interface VideoJob {
  id: string;
  userId: string;
  sourceUrl: string;
  voiceId: string;
  subStyle: string;
  fontScale?: number;
  customSubStyle?: any;
  segments?: Array<{
    id: number;
    start: number;
    end: number;
    originalText: string;
    translatedText: string;
  }>;
  bgmMode: string;
  originalVolume?: number;
  renderMode?: 'full' | 'sub_only' | 'voice_only' | 'transcribe_only';
  enableOcr?: boolean;
  blurOriginalSub?: boolean;
  blurBox?: { x: number; y: number; w: number; h: number; text_height?: number };
  autoFontSize?: boolean;
  forceTranslate?: boolean;
  seriesContext?: string;
  seriesName?: string;
  seriesSlug?: string;
  episodeNumber?: number;
  isBatch?: boolean;
  episodeSummary?: string;
  geminiModel?: string;
  whisperModel?: string;
  sttEngine?: string;
  ocrDetected?: boolean;
  status: JobStatus;
  progress: number;       // 0 to 100
  currentStep: string;    // Human-readable status message
  outputUrl?: string;
  srtUrl?: string;
  srtContent?: string;
  originalSrtUrl?: string;
  originalSrtContent?: string;
  costCredits: number;
  errorMessage?: string;
  createdAt: Date;
  startedAt?: Date;
  completedAt?: Date;
  estimatedSecondsRemaining?: number;
  completedParts?: CompletedPart[];
}
