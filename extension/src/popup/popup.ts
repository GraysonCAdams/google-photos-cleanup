/**
 * popup.ts — Extension popup logic.
 * Controls scan start/stop, shows progress, connects to backend.
 */

const BACKEND_URL = 'http://localhost:8787';

// ── Elements ──

const connectionDot = document.getElementById('connection-dot')!;
const scannedCount = document.getElementById('scanned-count')!;
const deleteCount = document.getElementById('delete-count')!;
const maybeCount = document.getElementById('maybe-count')!;
const keepCount = document.getElementById('keep-count')!;
const barDelete = document.getElementById('bar-delete')!;
const barMaybe = document.getElementById('bar-maybe')!;
const barKeep = document.getElementById('bar-keep')!;
const scanProgress = document.getElementById('scan-progress')!;
const progressFill = document.getElementById('progress-fill')!;
const progressText = document.getElementById('progress-text')!;
const scanBtn = document.getElementById('scan-btn')! as HTMLButtonElement;
const dashboardBtn = document.getElementById('dashboard-btn')! as HTMLButtonElement;
const deleteBtn = document.getElementById('delete-btn')! as HTMLButtonElement;
const statusText = document.getElementById('status-text')!;

// ── Backend health check ──

async function checkBackend() {
  try {
    const resp = await fetch(`${BACKEND_URL}/api/health/basic`, { signal: AbortSignal.timeout(2000) });
    if (resp.ok) {
      connectionDot.classList.add('connected');
      connectionDot.title = 'Backend connected';
      return true;
    }
  } catch {}
  connectionDot.classList.remove('connected');
  connectionDot.title = 'Backend disconnected — run: gpclean serve';
  return false;
}

// ── Fetch stats from backend ──

async function fetchStats() {
  try {
    const resp = await fetch(`${BACKEND_URL}/api/stats`);
    if (!resp.ok) return;
    const stats = await resp.json();

    scannedCount.textContent = stats.total.toLocaleString();
    deleteCount.textContent = stats.delete.toLocaleString();
    maybeCount.textContent = stats.maybe.toLocaleString();
    keepCount.textContent = stats.keep.toLocaleString();

    const total = Math.max(stats.classified, 1);
    barDelete.style.width = `${(stats.delete / total) * 100}%`;
    barMaybe.style.width = `${(stats.maybe / total) * 100}%`;
    barKeep.style.width = `${(stats.keep / total) * 100}%`;

    if (stats.delete > 0) {
      deleteBtn.style.display = 'block';
    }
  } catch {}
}

// ── Get scan status from content script ──

async function getScanStatus() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) return;

    const response = await chrome.tabs.sendMessage(tab.id, { type: 'GET_SCAN_STATUS' });
    if (!response) return;

    updateScanUI(response);
  } catch {
    statusText.textContent = 'Open photos.google.com to start';
  }
}

function updateScanUI(state: any) {
  switch (state.status) {
    case 'idle':
      scanBtn.textContent = 'Scan Library';
      scanBtn.disabled = false;
      scanProgress.style.display = 'none';
      statusText.textContent = 'Ready to scan';
      connectionDot.classList.remove('scanning');
      break;

    case 'enumerating':
      scanBtn.textContent = 'Stop Scan';
      scanBtn.disabled = false;
      scanProgress.style.display = 'block';
      progressText.textContent = `Enumerating... ${state.totalEnumerated.toLocaleString()} found`;
      progressFill.style.width = '30%'; // indeterminate-ish
      connectionDot.classList.add('scanning');
      statusText.textContent = 'Discovering photos...';
      break;

    case 'analyzing':
      scanBtn.textContent = 'Stop Scan';
      scanBtn.disabled = false;
      scanProgress.style.display = 'block';
      const pct = state.totalEnumerated > 0
        ? Math.round((state.totalAnalyzed / state.totalEnumerated) * 100)
        : 0;
      progressFill.style.width = `${pct}%`;
      progressText.textContent = `Analyzing... ${state.totalAnalyzed.toLocaleString()} / ${state.totalEnumerated.toLocaleString()}`;
      connectionDot.classList.add('scanning');
      statusText.textContent = 'AI analysis in progress';
      break;

    case 'complete':
      scanBtn.textContent = 'Scan Again';
      scanBtn.disabled = false;
      scanProgress.style.display = 'none';
      connectionDot.classList.remove('scanning');
      statusText.textContent = `Scan complete — ${state.totalAnalyzed.toLocaleString()} photos analyzed`;
      fetchStats(); // Refresh stats
      break;

    case 'error':
      scanBtn.textContent = 'Retry Scan';
      scanBtn.disabled = false;
      scanProgress.style.display = 'none';
      connectionDot.classList.remove('scanning');
      statusText.textContent = `Error: ${state.error || 'Unknown error'}`;
      break;
  }
}

// ── Button handlers ──

let isScanning = false;

scanBtn.addEventListener('click', async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) return;

  if (isScanning) {
    chrome.tabs.sendMessage(tab.id, { type: 'SCAN_STOP' });
    isScanning = false;
  } else {
    const connected = await checkBackend();
    if (!connected) {
      statusText.textContent = 'Start the backend first: gpclean serve';
      return;
    }
    chrome.tabs.sendMessage(tab.id, { type: 'SCAN_START' });
    isScanning = true;
  }
});

dashboardBtn.addEventListener('click', () => {
  chrome.tabs.create({ url: `${BACKEND_URL}/dashboard` });
});

deleteBtn.addEventListener('click', async () => {
  if (!confirm('Move all marked photos to Google Photos trash?\n\nPhotos can be recovered from trash for 60 days.')) {
    return;
  }
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) return;
  chrome.tabs.sendMessage(tab.id, { type: 'DELETE_MARKED' });
  statusText.textContent = 'Deleting...';
});

// ── Listen for scan status updates ──

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.type === 'SCAN_STATUS') {
    updateScanUI(msg.payload);
  }
});

// ── Init ──

async function init() {
  const connected = await checkBackend();
  if (connected) {
    await fetchStats();
  }
  await getScanStatus();
}

init();

// Refresh periodically while popup is open
setInterval(() => {
  getScanStatus();
  fetchStats();
}, 3000);
