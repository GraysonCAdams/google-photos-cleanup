/**
 * content.ts — Main content script for photos.google.com.
 * Orchestrates: token extraction, library scanning, thumbnail fetching,
 * backend communication, and overlay management.
 */

import type { GPTokens, MediaItem, ScanState, PhotoClassification, MessageType } from './types';
import { enumerateLibrary, moveItemsToTrash } from './api/methods';
import { OverlayManager } from './overlay/overlay-manager';

const BACKEND_URL = 'http://localhost:8787';
const THUMB_SIZE = 800;  // px — analysis quality
const BATCH_SIZE = 50;   // photos per analysis batch

// ── Remote Logging ──

const logBuffer: Array<{ level: string; message: string; data?: unknown }> = [];
let logFlushTimer: ReturnType<typeof setTimeout> | null = null;

function remoteLog(level: string, message: string, data?: unknown) {
  // Also log locally
  const localFn = level === 'error' ? console.error : level === 'warn' ? console.warn : console.log;
  localFn(`[gpclean] ${message}`, data ?? '');

  logBuffer.push({ level, message, data: data ?? undefined });
  if (!logFlushTimer) {
    logFlushTimer = setTimeout(flushLogs, 500);
  }
}

async function flushLogs() {
  logFlushTimer = null;
  if (logBuffer.length === 0) return;
  const batch = logBuffer.splice(0);
  try {
    await fetch(`${BACKEND_URL}/api/log`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(batch),
    });
  } catch {
    // backend down — drop silently
  }
}

// ── State ──

let tokens: GPTokens | null = null;
let scanState: ScanState = { status: 'idle', totalEnumerated: 0, totalAnalyzed: 0 };
let scanAbort: AbortController | null = null;
const classifications = new Map<string, PhotoClassification>();
const overlay = new OverlayManager(classifications);

// ── Token Extraction ──

// Listen for tokens from page-bridge.ts (MAIN world)
window.addEventListener('message', (event) => {
  if (event.source !== window || event.data?.type !== 'GP_CLEANUP_TOKENS') return;
  tokens = event.data.payload as GPTokens;
  remoteLog('info', 'Tokens received', {
    at: tokens.at ? `${tokens.at.substring(0, 10)}...` : '(empty)',
    sid: tokens.sid ? `${tokens.sid.substring(0, 10)}...` : '(empty)',
    bl: tokens.bl || '(empty)',
    path: tokens.path || '(empty)',
  });

  // Notify service worker
  chrome.runtime.sendMessage({ type: 'GP_TOKENS', payload: tokens });
});

// Inject page-bridge into MAIN world
function injectPageBridge() {
  chrome.runtime.sendMessage({ type: 'INJECT_PAGE_BRIDGE' });
}

// ── Message Handling ──

chrome.runtime.onMessage.addListener((msg: MessageType, _sender, sendResponse) => {
  if (msg.type === 'SCAN_START') {
    startScan();
    sendResponse({ ok: true });
  } else if (msg.type === 'SCAN_STOP') {
    scanState.status = 'idle';
    scanAbort?.abort();
    scanAbort = null;
    broadcastStatus();
    sendResponse({ ok: true });
  } else if (msg.type === 'GET_SCAN_STATUS') {
    sendResponse(scanState);
  } else if (msg.type === 'DELETE_MARKED') {
    deleteMarked();
    sendResponse({ ok: true });
  }
  return true; // async response
});

// ── Scanning ──

async function startScan() {
  if (!tokens) {
    scanState = { status: 'error', totalEnumerated: 0, totalAnalyzed: 0, error: 'No tokens — reload the page' };
    remoteLog('error', 'Scan aborted: no tokens available');
    broadcastStatus();
    return;
  }

  scanAbort?.abort();
  scanAbort = new AbortController();
  const { signal } = scanAbort;

  scanState = { status: 'enumerating', totalEnumerated: 0, totalAnalyzed: 0 };
  broadcastStatus();

  try {
    let pendingBatch: MediaItem[] = [];

    await enumerateLibrary(tokens, async (items, totalSoFar) => {
      if (signal.aborted) return false;

      scanState.totalEnumerated = totalSoFar;
      broadcastStatus();

      pendingBatch.push(...items);

      // Process in batches of BATCH_SIZE
      while (pendingBatch.length >= BATCH_SIZE) {
        if (signal.aborted) return false;
        const batch = pendingBatch.splice(0, BATCH_SIZE);
        await analyzeBatch(batch);
      }

      return true;
    });

    if (signal.aborted) return;

    // Process remaining items
    if (pendingBatch.length > 0) {
      await analyzeBatch(pendingBatch);
    }

    scanState.status = 'complete';
    broadcastStatus();
    remoteLog('info', `Scan complete: ${scanState.totalEnumerated} enumerated, ${scanState.totalAnalyzed} analyzed`);
  } catch (e) {
    scanState.status = 'error';
    scanState.error = e instanceof Error ? e.message : String(e);
    broadcastStatus();
    remoteLog('error', 'Scan failed', { error: scanState.error, stack: e instanceof Error ? e.stack : undefined });
  }
}

async function analyzeBatch(items: MediaItem[]) {
  scanState.status = 'analyzing';

  // Fetch thumbnails
  const formData = new FormData();
  const metadata: any[] = [];

  for (const item of items) {
    metadata.push({
      media_key: item.mediaKey,
      dedup_key: item.dedupKey,
      thumb_url: item.thumb,
      res_width: item.resWidth,
      res_height: item.resHeight,
      timestamp: item.timestamp,
      filename: item.filename,
      is_favorite: item.isFavorite,
      is_archived: item.isArchived,
    });

    // Fetch thumbnail with auth cookies
    try {
      const thumbUrl = `${item.thumb}=w${THUMB_SIZE}`;
      const resp = await fetch(thumbUrl, { credentials: 'include' });
      if (resp.ok) {
        const blob = await resp.blob();
        formData.append(`thumb_${item.mediaKey}`, blob, `${item.mediaKey}.jpg`);
      }
    } catch (e) {
      remoteLog('warn', `Failed to fetch thumbnail for ${item.mediaKey}`, { error: e instanceof Error ? e.message : String(e) });
    }
  }

  formData.append('metadata', JSON.stringify(metadata));

  // Send to backend
  try {
    const resp = await fetch(`${BACKEND_URL}/api/analyze/batch/with-thumbnails`, {
      method: 'POST',
      body: formData,
    });

    if (!resp.ok) {
      remoteLog('error', `Backend error: ${resp.status}`, { url: `${BACKEND_URL}/api/analyze/batch/with-thumbnails` });
      return;
    }

    const data = await resp.json();

    // Store classifications and update overlays
    for (const result of data.results) {
      classifications.set(result.media_key, result);
    }

    scanState.totalAnalyzed += items.length;
    broadcastStatus();

    // Refresh overlays
    overlay.refresh();
  } catch (e) {
    remoteLog('error', 'Failed to send batch to backend', { error: e instanceof Error ? e.message : String(e) });
  }
}

// ── Deletion ──

async function deleteMarked() {
  if (!tokens) return;

  // Get all items classified as 'delete' from the backend
  try {
    const resp = await fetch(`${BACKEND_URL}/api/photos?classification=delete&limit=10000`);
    const data = await resp.json();
    const dedupKeys: string[] = data.photos
      .map((p: any) => p.dedup_key)
      .filter((k: string | null) => k != null);

    if (dedupKeys.length === 0) {
      remoteLog('info', 'No items marked for deletion');
      return;
    }

    remoteLog('info', `Deleting ${dedupKeys.length} items...`);
    await moveItemsToTrash(tokens, dedupKeys);
    remoteLog('info', 'Deletion complete');
  } catch (e) {
    remoteLog('error', 'Deletion failed', { error: e instanceof Error ? e.message : String(e) });
  }
}

// ── Helpers ──

function broadcastStatus() {
  chrome.runtime.sendMessage({ type: 'SCAN_STATUS', payload: scanState });
}

// ── Init ──

injectPageBridge();
overlay.start();
remoteLog('info', 'Content script loaded', { url: window.location.href });
