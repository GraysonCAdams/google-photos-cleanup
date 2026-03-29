/**
 * batchexecute.ts — Core RPC client for Google Photos internal API.
 * Modeled after xob0t/Google-Photos-Toolkit src/api/api.ts
 */

import type { GPTokens } from '../types';

const MAX_RETRIES = 3;
const RETRY_DELAY_MS = 2000;

export async function makeApiRequest(
  tokens: GPTokens,
  rpcId: string,
  requestData: unknown[],
): Promise<unknown> {
  const wrappedData = [[[rpcId, JSON.stringify(requestData), null, 'generic']]];

  const params = new URLSearchParams({
    'rpcids': rpcId,
    'source-path': '/',
    'f.sid': tokens.sid,
    'bl': tokens.bl,
    'rt': 'c',
  });

  const body = new URLSearchParams({
    'f.req': JSON.stringify(wrappedData),
    'at': tokens.at,
  });

  const url = `https://photos.google.com/${tokens.path}/data/batchexecute?${params.toString()}`;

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

      if (response.status === 401 || response.status === 403) {
        throw new Error(`Auth error (${response.status}) — tokens may be expired`);
      }

      if (response.status === 429) {
        // Rate limited — wait longer
        const delay = RETRY_DELAY_MS * attempt * 2;
        console.warn(`[gpclean] Rate limited, waiting ${delay}ms...`);
        await sleep(delay);
        continue;
      }

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }

      const text = await response.text();
      return parseResponse(text);
    } catch (e) {
      if (attempt === MAX_RETRIES) throw e;
      console.warn(`[gpclean] Request failed (attempt ${attempt}/${MAX_RETRIES}):`, e);
      await sleep(RETRY_DELAY_MS * attempt);
    }
  }

  throw new Error('All retries exhausted');
}

/**
 * Parse the batchexecute response envelope.
 * Response format: newline-delimited, first meaningful line contains wrb.fr JSON.
 */
function parseResponse(text: string): unknown {
  // Split by newlines, find the JSON envelope
  const lines = text.split('\n');

  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed || !trimmed.startsWith('[')) continue;

    try {
      const envelope = JSON.parse(trimmed);
      // envelope is [[["wrb.fr", rpcId, jsonPayload, ...]]]
      if (Array.isArray(envelope) && envelope.length > 0) {
        for (const entry of envelope) {
          if (Array.isArray(entry) && entry[0] === 'wrb.fr') {
            const payloadStr = entry[2];
            if (typeof payloadStr === 'string') {
              return JSON.parse(payloadStr);
            }
            return payloadStr;
          }
        }
        // Some responses have nested structure
        if (Array.isArray(envelope[0]) && Array.isArray(envelope[0][0])) {
          const inner = envelope[0];
          for (const entry of inner) {
            if (Array.isArray(entry) && entry[0] === 'wrb.fr') {
              const payloadStr = entry[2];
              if (typeof payloadStr === 'string') {
                return JSON.parse(payloadStr);
              }
              return payloadStr;
            }
          }
        }
      }
    } catch {
      continue;
    }
  }

  throw new Error('Failed to parse batchexecute response');
}

function sleep(ms: number): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, ms));
}
