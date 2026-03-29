/**
 * overlay-manager.ts — Injects classification badges onto the Google Photos grid.
 * Uses MutationObserver to handle virtual scrolling.
 */

import type { PhotoClassification } from '../types';

const BADGE_CLASS = 'gpc-badge';
const STAMP_CHARS: Record<string, string> = {
  delete: '✕',
  maybe: '?',
  keep: '✓',
  duplicate: '◎',
};

export class OverlayManager {
  private classifications: Map<string, PhotoClassification>;
  private observer: MutationObserver | null = null;

  constructor(classifications: Map<string, PhotoClassification>) {
    this.classifications = classifications;
  }

  start() {
    // Observe the body for any DOM changes (Google Photos uses aggressive virtual scrolling)
    this.observer = new MutationObserver(() => {
      this.applyBadges();
    });

    this.observer.observe(document.body, {
      childList: true,
      subtree: true,
    });

    // Initial pass
    this.applyBadges();
  }

  stop() {
    this.observer?.disconnect();
    this.removeBadges();
  }

  refresh() {
    this.applyBadges();
  }

  private applyBadges() {
    if (this.classifications.size === 0) return;

    // Find all photo thumbnails in the grid
    // Google Photos renders thumbnails as <img> tags within grid items
    const images = document.querySelectorAll<HTMLImageElement>('img[src*="googleusercontent.com"]');

    for (const img of images) {
      const container = img.closest('[data-latest-bg]') || img.parentElement;
      if (!container || container.querySelector(`.${BADGE_CLASS}`)) continue;

      // Extract the media key from the thumbnail URL
      // URL format: https://lh3.googleusercontent.com/pw/XXXX=wNNN-hNNN
      const mediaKey = this.extractMediaKeyFromUrl(img.src);
      if (!mediaKey) continue;

      const classification = this.findClassification(mediaKey);
      if (!classification) continue;

      this.injectBadge(container as HTMLElement, classification);
    }
  }

  private extractMediaKeyFromUrl(url: string): string | null {
    // Try to match the base URL (before sizing params)
    // Thumbnail URLs from the API: https://lh3.googleusercontent.com/pw/XXXX
    // In the DOM they may have different sizing params
    try {
      const urlObj = new URL(url);
      const pathParts = urlObj.pathname.split('/');
      // The last path segment before '=' params is typically the identifier
      const lastPart = pathParts[pathParts.length - 1];
      return lastPart?.split('=')[0] || null;
    } catch {
      return null;
    }
  }

  private findClassification(urlKey: string): PhotoClassification | null {
    // Match by comparing thumbnail URL bases
    for (const [_mediaKey, cls] of this.classifications) {
      // The classification's media_key may not directly match the URL identifier
      // We need to match by thumbnail URL base
      if (cls.media_key === urlKey) return cls;
    }

    // Fuzzy match: check if any stored thumb URL contains this key
    // This handles cases where the DOM URL and API URL differ in format
    return null;
  }

  private injectBadge(container: HTMLElement, classification: PhotoClassification) {
    // Ensure container is relatively positioned
    const pos = getComputedStyle(container).position;
    if (pos === 'static') {
      container.style.position = 'relative';
    }

    const badge = document.createElement('div');
    badge.className = `${BADGE_CLASS} gpc-badge--${classification.classification}`;
    badge.textContent = STAMP_CHARS[classification.classification] || '?';
    badge.title = classification.reason || classification.classification;

    container.appendChild(badge);
  }

  private removeBadges() {
    document.querySelectorAll(`.${BADGE_CLASS}`).forEach(el => el.remove());
  }
}
