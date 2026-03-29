// ── Google Photos internal tokens ──

export interface GPTokens {
  at: string;       // Auth token (WIZ_global_data.SNlM0e)
  sid: string;      // Session ID (WIZ_global_data.FdrFJe)
  bl: string;       // Build label (WIZ_global_data.cfb2h)
  path: string;     // API path (WIZ_global_data.eptZe)
}

// ── Media item from Google Photos API ──

export interface MediaItem {
  mediaKey: string;
  dedupKey: string;
  thumb: string;        // Thumbnail base URL
  resWidth: number;
  resHeight: number;
  timestamp: number;    // ms since epoch
  isFavorite: boolean;
  isArchived: boolean;
  duration?: number;    // video duration in ms
  filename?: string;
  geoLocation?: {
    coordinates?: [number, number];
    name?: string;
  };
}

// ── Library page response ──

export interface LibraryPage {
  items: MediaItem[];
  nextPageId?: string;
}

// ── Analysis result from backend ──

export interface PhotoClassification {
  media_key: string;
  classification: 'keep' | 'delete' | 'maybe' | 'duplicate';
  scores: Record<string, number>;
  reason?: string;
}

export interface AnalyzeBatchResponse {
  results: PhotoClassification[];
  batch_size: number;
  processing_time_ms: number;
}

// ── Scan state ──

export type ScanStatus = 'idle' | 'enumerating' | 'analyzing' | 'complete' | 'error';

export interface ScanState {
  status: ScanStatus;
  totalEnumerated: number;
  totalAnalyzed: number;
  lastPageId?: string;
  error?: string;
}

// ── Messages between content script and popup/service worker ──

export type MessageType =
  | { type: 'GP_TOKENS'; payload: GPTokens }
  | { type: 'SCAN_START' }
  | { type: 'SCAN_STOP' }
  | { type: 'SCAN_STATUS'; payload: ScanState }
  | { type: 'DELETE_MARKED' }
  | { type: 'GET_SCAN_STATUS' }
  | { type: 'BACKEND_STATUS'; payload: { connected: boolean } };
