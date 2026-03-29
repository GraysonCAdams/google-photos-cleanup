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

// ── State ──

let tokens: GPTokens | null = null;
let scanState: ScanState = { status: 'idle', totalEnumerated: 0, totalAnalyzed: 0 };
const classifications = new Map<string, PhotoClassification>();
const overlay = new OverlayManager(classifications);

// ── Token Extraction ──

// Listen for tokens from page-bridge.ts (MAIN world)
window.addEventListener('message', (event) => {
  if (event.source !== window || event.data?.type !== 'GP_CLEANUP_TOKENS') return;
  tokens = event.data.payload as GPTokens;
  console.log('[gpclean] Tokens received');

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
    broadcastStatus();
    return;
  }

  scanState = { status: 'enumerating', totalEnumerated: 0, totalAnalyzed: 0 };
  broadcastStatus();

  try {
    let pendingBatch: MediaItem[] = [];

    await enumerateLibrary(tokens, async (items, totalSoFar) => {
      scanState.totalEnumerated = totalSoFar;
      broadcastStatus();

      pendingBatch.push(...items);

      // Process in batches of BATCH_SIZE
      while (pendingBatch.length >= BATCH_SIZE) {
        const batch = pendingBatch.splice(0, BATCH_SIZE);
        await analyzeBatch(batch);
      }
    });

    // Process remaining items
    if (pendingBatch.length > 0) {
      await analyzeBatch(pendingBatch);
    }

    scanState.status = 'complete';
    broadcastStatus();
    console.log(`[gpclean] Scan complete: ${scanState.totalEnumerated} enumerated, ${scanState.totalAnalyzed} analyzed`);
  } catch (e) {
    scanState.status = 'error';
    scanState.error = e instanceof Error ? e.message : String(e);
    broadcastStatus();
    console.error('[gpclean] Scan failed:', e);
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
      console.warn(`[gpclean] Failed to fetch thumbnail for ${item.mediaKey}:`, e);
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
      console.error(`[gpclean] Backend error: ${resp.status}`);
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
    console.error('[gpclean] Failed to send batch to backend:', e);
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
      console.log('[gpclean] No items marked for deletion');
      return;
    }

    console.log(`[gpclean] Deleting ${dedupKeys.length} items...`);
    await moveItemsToTrash(tokens, dedupKeys);
    console.log(`[gpclean] Deletion complete`);
  } catch (e) {
    console.error('[gpclean] Deletion failed:', e);
  }
}

// ── Helpers ──

function broadcastStatus() {
  chrome.runtime.sendMessage({ type: 'SCAN_STATUS', payload: scanState });
}

// ── Init ──

injectPageBridge();
overlay.start();
console.log('[gpclean] Content script loaded');
