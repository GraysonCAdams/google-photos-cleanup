/**
 * batchexecute.ts — Core RPC client for Google Photos internal API.
 * Modeled after xob0t/Google-Photos-Toolkit src/api/api.ts
 */

import type { GPTokens } from '../types';

const MAX_RETRIES = 3;
const RETRY_DELAY_MS = 2000;
const LOG_URL = 'http://localhost:8787/api/log';

function sendLog(level: string, message: string, data?: unknown) {
  fetch(LOG_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ level, message, data }),
  }).catch(() => {});
}

export async function makeApiRequest(
  tokens: GPTokens,
  rpcId: string,
  requestData: unknown[],
): Promise<unknown> {
  const wrappedData = [[[rpcId, JSON.stringify(requestData), null, 'generic']]];

  const params = new URLSearchParams({
    'rpcids': rpcId,
    'source-path': window.location.pathname,
    'f.sid': tokens.sid,
    'bl': tokens.bl,
    'pageId': 'none',
    'rt': 'c',
  });

  const body = new URLSearchParams({
    'f.req': JSON.stringify(wrappedData),
    'at': tokens.at,
  });

  const path = (tokens.path || '_/PhotosUi').replace(/^\/+|\/+$/g, '');
  const url = `https://photos.google.com/${path}/data/batchexecute?${params.toString()}`;

  sendLog('info', 'batchexecute request', {
    rpcId,
    path,
    url,
    tokenPath: tokens.path,
    hasAt: !!tokens.at,
    hasSid: !!tokens.sid,
    bl: tokens.bl,
  });

  for (let attempt = 1; attempt <= MAX_RETRIES; attempt++) {
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8',
        },
        credentials: 'include',
        body: body.toString(),
      });

      sendLog('info', `batchexecute response`, {
        rpcId,
        attempt,
        status: response.status,
        statusText: response.statusText,
        url,
      });

      if (response.status === 401 || response.status === 403) {
        throw new Error(`Auth error (${response.status}) — tokens may be expired`);
      }

      if (response.status === 429) {
        const delay = RETRY_DELAY_MS * attempt * 2;
        sendLog('warn', `Rate limited, waiting ${delay}ms`);
        await sleep(delay);
        continue;
      }

      if (!response.ok) {
        // Capture response body for debugging
        const errorBody = await response.text().catch(() => '(unreadable)');
        sendLog('error', `HTTP error from Google`, {
          status: response.status,
          statusText: response.statusText,
          url,
          responseBody: errorBody.substring(0, 500),
        });
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }

      const text = await response.text();
      return parseResponse(text);
    } catch (e) {
      const errMsg = e instanceof Error ? e.message : String(e);
      sendLog('error', `Request failed (attempt ${attempt}/${MAX_RETRIES})`, { error: errMsg, rpcId, url });
      if (attempt === MAX_RETRIES) throw e;
      await sleep(RETRY_DELAY_MS * attempt);
    }
  }

  throw new Error('All retries exhausted');
}

/**
 * Parse the batchexecute response envelope.
 * Per xob0t/Google-Photos-Toolkit: filter lines containing 'wrb.fr',
 * parse first match, extract payload from [0][2].
 */
function parseResponse(text: string): unknown {
  const jsonLines = text.split('\n').filter(line => line.includes('wrb.fr'));
  if (jsonLines.length === 0) {
    throw new Error('Failed to parse batchexecute response: no wrb.fr lines');
  }
  const parsedData = JSON.parse(jsonLines[0]);
  const payloadStr = parsedData[0][2];
  if (typeof payloadStr === 'string') {
    return JSON.parse(payloadStr);
  }
  return payloadStr;
}

function sleep(ms: number): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, ms));
}
