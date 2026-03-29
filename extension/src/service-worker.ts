/**
 * service-worker.ts — Extension background service worker.
 * Handles: page-bridge injection, scan state, badge updates.
 */

import type { ScanState } from './types';

let latestScanState: ScanState = { status: 'idle', totalEnumerated: 0, totalAnalyzed: 0 };

// ── Register page-bridge for MAIN world injection ──

chrome.runtime.onInstalled.addListener(() => {
  chrome.scripting.registerContentScripts([{
    id: 'gpclean-page-bridge',
    matches: ['https://photos.google.com/*'],
    js: ['page-bridge.js'],
    world: 'MAIN' as any,
    runAt: 'document_idle',
  }]).catch(err => {
    // May already exist
    if (!String(err).includes('Duplicate script ID')) {
      console.error('[gpclean] Failed to register page-bridge:', err);
    }
  });
});

// ── Message handling ──

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === 'INJECT_PAGE_BRIDGE') {
    // Content script requested page-bridge injection
    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      const tabId = tabs[0]?.id;
      if (!tabId) return;
      chrome.scripting.executeScript({
        target: { tabId },
        files: ['page-bridge.js'],
        world: 'MAIN' as any,
      }).catch(console.error);
    });
    sendResponse({ ok: true });
  }

  if (msg.type === 'SCAN_STATUS') {
    latestScanState = msg.payload;
    updateBadge(latestScanState);
  }

  if (msg.type === 'GP_TOKENS') {
    // Tokens received from content script — update badge to show connected
    chrome.action.setBadgeBackgroundColor({ color: '#e8a838' });
    chrome.action.setBadgeText({ text: '●' });
  }

  return true;
});

// ── Badge updates ──

function updateBadge(state: ScanState) {
  switch (state.status) {
    case 'enumerating':
    case 'analyzing':
      chrome.action.setBadgeBackgroundColor({ color: '#e8a838' });
      chrome.action.setBadgeText({ text: `${Math.floor(state.totalAnalyzed / 1000)}k` });
      break;
    case 'complete':
      chrome.action.setBadgeBackgroundColor({ color: '#5a9a5a' });
      chrome.action.setBadgeText({ text: '✓' });
      break;
    case 'error':
      chrome.action.setBadgeBackgroundColor({ color: '#c44040' });
      chrome.action.setBadgeText({ text: '!' });
      break;
    default:
      chrome.action.setBadgeText({ text: '' });
  }
}
