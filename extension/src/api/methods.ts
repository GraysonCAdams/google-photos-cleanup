/**
 * methods.ts — High-level Google Photos API methods.
 * Modeled after xob0t/Google-Photos-Toolkit src/api/api.ts
 */

import type { GPTokens, LibraryPage, MediaItem } from '../types';
import { makeApiRequest } from './batchexecute';
import { parseLibraryTimelinePage, parseBulkMediaInfo } from './parser';

const RPC = {
  GET_LIBRARY_BY_DATE: 'lcxiM',
  BATCH_MEDIA_INFO: 'EWgK9e',
  MOVE_TO_TRASH: 'XwAOJf',
} as const;

/**
 * Get a page of library items sorted by taken date (newest first).
 *
 * @param pageSize - Items per page (max 500)
 * @param pageId - Pagination token (null for first page)
 * @param source - 1 = library, 2 = archive, 3 = both
 */
export async function getItemsByTakenDate(
  tokens: GPTokens,
  pageSize: number = 500,
  pageId: string | null = null,
  source: number = 1,
): Promise<LibraryPage> {
  const requestData = [pageId, null, null, null, source, null, null, pageSize];
  const raw = await makeApiRequest(tokens, RPC.GET_LIBRARY_BY_DATE, requestData);
  return parseLibraryTimelinePage(raw);
}

/**
 * Get all items in the library by paginating through getItemsByTakenDate.
 * Yields batches via callback for streaming progress.
 */
export async function enumerateLibrary(
  tokens: GPTokens,
  onBatch: (items: MediaItem[], totalSoFar: number) => void | Promise<void>,
  pageSize: number = 500,
): Promise<number> {
  let pageId: string | null = null;
  let total = 0;

  do {
    const page = await getItemsByTakenDate(tokens, pageSize, pageId);
    total += page.items.length;

    await onBatch(page.items, total);

    pageId = page.nextPageId || null;

    // Rate limit: ~1 request per second
    if (pageId) {
      await new Promise(r => setTimeout(r, 1000));
    }
  } while (pageId);

  return total;
}

/**
 * Get extended metadata (filename, size) for a batch of media keys.
 */
export async function getBatchMediaInfo(
  tokens: GPTokens,
  mediaKeys: string[],
): Promise<Map<string, { filename?: string; size?: number }>> {
  // Build the request: [[mediaKeys], [[null * 35, []]]]
  const keysArray = mediaKeys.map(k => [k]);
  const fieldSelector = [
    null, null, null, null, null, null, null, null, null, null,
    null, null, null, null, null, null, null, null, null, null,
    null, null, null, null, null, null, null, null, null, null,
    null, null, null, null, null, [],
  ];
  const requestData = [keysArray, [fieldSelector]];
  const raw = await makeApiRequest(tokens, RPC.BATCH_MEDIA_INFO, requestData);
  return parseBulkMediaInfo(raw);
}

/**
 * Move items to trash.
 *
 * @param dedupKeys - Array of dedupKey values
 * @returns true on success
 */
export async function moveItemsToTrash(
  tokens: GPTokens,
  dedupKeys: string[],
): Promise<boolean> {
  // Batch in chunks of 250
  const CHUNK_SIZE = 250;
  for (let i = 0; i < dedupKeys.length; i += CHUNK_SIZE) {
    const chunk = dedupKeys.slice(i, i + CHUNK_SIZE);
    const requestData = [null, 1, chunk, 3];
    await makeApiRequest(tokens, RPC.MOVE_TO_TRASH, requestData);
    // Brief pause between batches
    if (i + CHUNK_SIZE < dedupKeys.length) {
      await new Promise(r => setTimeout(r, 500));
    }
  }
  return true;
}
