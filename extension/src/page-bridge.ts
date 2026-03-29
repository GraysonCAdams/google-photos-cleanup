/**
 * page-bridge.ts — Injected into the MAIN world of photos.google.com
 * Extracts authentication tokens from window.WIZ_global_data
 * and posts them to the content script via window.postMessage.
 */

(function () {
  const GP_MSG_TYPE = 'GP_CLEANUP_TOKENS';

  function extractTokens() {
    try {
      const gd = (window as any).WIZ_global_data;
      if (!gd) {
        console.warn('[gpclean] WIZ_global_data not found');
        return;
      }

      const tokens = {
        at: gd.SNlM0e || '',
        sid: gd.FdrFJe || '',
        bl: gd.cfb2h || '',
        path: gd.eptZe || '',
      };

      if (!tokens.at) {
        console.warn('[gpclean] Auth token (SNlM0e) is empty');
        return;
      }

      window.postMessage({ type: GP_MSG_TYPE, payload: tokens }, '*');
      console.log('[gpclean] Tokens extracted successfully');
    } catch (e) {
      console.error('[gpclean] Failed to extract tokens:', e);
    }
  }

  // Try immediately, then retry after a short delay for slow page loads
  extractTokens();
  setTimeout(extractTokens, 2000);
  setTimeout(extractTokens, 5000);
})();
