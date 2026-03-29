/**
 * parser.ts — Parse Google Photos batchexecute responses.
 * Modeled after xob0t/Google-Photos-Toolkit src/api/parser.ts
 *
 * Google returns deeply nested arrays where indices matter.
 */

import type { MediaItem, LibraryPage } from '../types';

/**
 * Parse a library timeline page response (RPC: lcxiM).
 */
export function parseLibraryTimelinePage(data: any): LibraryPage {
  if (!data || !Array.isArray(data)) {
    return { items: [] };
  }

  const items: MediaItem[] = [];
  const itemsArray = data[0];

  if (Array.isArray(itemsArray)) {
    for (const item of itemsArray) {
      try {
        const parsed = parseMediaItem(item);
        if (parsed) items.push(parsed);
      } catch {
        // Skip unparseable items
      }
    }
  }

  // data[1] is the pagination cursor; log it for debugging
  const rawNextPage = data[1];
  const nextPageId = rawNextPage || undefined;

  return { items, nextPageId };
}

/**
 * Parse a single media item from the library response.
 */
function parseMediaItem(item: any): MediaItem | null {
  if (!item || !Array.isArray(item)) return null;

  const mediaKey = item[0];
  if (!mediaKey || typeof mediaKey !== 'string') return null;

  const thumbData = item[1];
  const thumb = thumbData?.[0] || '';
  const resWidth = thumbData?.[1] || 0;
  const resHeight = thumbData?.[2] || 0;

  const timestamp = item[2] || 0;
  const dedupKey = item[3] || '';
  const isArchived = item[13] || false;

  // Favorites and other flags are in a dynamic-keyed object at the end
  const lastElem = item[item.length - 1];
  let isFavorite = false;
  let duration: number | undefined;

  if (lastElem && typeof lastElem === 'object' && !Array.isArray(lastElem)) {
    // Key 163238866 = favorite flag
    if (lastElem[163238866]?.[0]) {
      isFavorite = true;
    }
    // Key 76647426 = video duration in ms
    if (lastElem[76647426]?.[0]) {
      duration = lastElem[76647426][0];
    }
  }

  // Geo location
  let geoLocation: MediaItem['geoLocation'] | undefined;
  if (item[11]) {
    const geo = item[11];
    if (Array.isArray(geo) && geo[0]) {
      geoLocation = {
        coordinates: [geo[0][0], geo[0][1]],
        name: geo[1] || undefined,
      };
    }
  }

  return {
    mediaKey,
    dedupKey,
    thumb,
    resWidth,
    resHeight,
    timestamp,
    isFavorite,
    isArchived: !!isArchived,
    duration,
    geoLocation,
  };
}

/**
 * Parse bulk media info response (RPC: EWgK9e).
 */
export function parseBulkMediaInfo(data: any): Map<string, { filename?: string; size?: number }> {
  const result = new Map<string, { filename?: string; size?: number }>();

  if (!data || !Array.isArray(data[0])) return result;

  for (const item of data[0]) {
    if (!Array.isArray(item)) continue;
    const mediaKey = item[0];
    const filename = item[1] || undefined;
    const size = item[6] || undefined;

    if (mediaKey) {
      result.set(mediaKey, { filename, size });
    }
  }

  return result;
}
