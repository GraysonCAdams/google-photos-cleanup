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

      // Log all available keys for debugging
      const allKeys = Object.keys(gd);
      console.log('[gpclean] WIZ_global_data keys:', allKeys);
      console.log('[gpclean] WIZ_global_data sample:', JSON.stringify(
        Object.fromEntries(allKeys.slice(0, 20).map(k => [k, typeof gd[k] === 'string' ? gd[k].substring(0, 80) : typeof gd[k]])),
        null, 2
      ));

      const tokens = {
        at: gd.SNlM0e || '',
        sid: gd.FdrFJe || '',
        bl: gd.cfb2h || '',
        path: gd.eptZe || '',
      };

      console.log('[gpclean] Extracted tokens:', {
        at: tokens.at ? `${tokens.at.substring(0, 10)}...` : '(empty)',
        sid: tokens.sid ? `${tokens.sid.substring(0, 10)}...` : '(empty)',
        bl: tokens.bl || '(empty)',
        path: tokens.path || '(empty)',
      });

      if (!tokens.at) {
        console.warn('[gpclean] Auth token (SNlM0e) is empty');
        return;
      }

      window.postMessage({ type: GP_MSG_TYPE, payload: tokens }, '*');
      console.log('[gpclean] Tokens posted to content script');
    } catch (e) {
      console.error('[gpclean] Failed to extract tokens:', e);
    }
  }

  // Try immediately, then retry after a short delay for slow page loads
  extractTokens();
  setTimeout(extractTokens, 2000);
  setTimeout(extractTokens, 5000);
})();
