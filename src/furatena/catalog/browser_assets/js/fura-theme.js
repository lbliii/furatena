/**
 * Furatena appearance menu — native popover theme picker.
 *
 * Uses packaged chirp-theme `.theme-dropdown__menu--popover` styles and
 * persists to `fura-theme` (same key as shell pre-paint init).
 */
(function () {
  'use strict';

  // History restores can replay scripts in the same document. The registry
  // refreshes new page elements, but delegated listeners must only bind once.
  if (window.FuraDocsTheme) return;

  // Retry an interrupted theme download once, in place to retain cascade order.
  window.addEventListener('load', () => {
    for (const link of document.head.querySelectorAll('link[rel="stylesheet"]')) {
      if (link.disabled) continue;
      const url = new URL(link.href);
      if (url.origin !== location.origin || !url.pathname.includes('/docs-theme/local/')) continue;
      if (!url.searchParams.has('v') || url.searchParams.has('retry')) continue;
      // Chromium may expose a sheet with inaccessible rules after a failed request.
      try {
        if (link.sheet?.cssRules.length) continue;
      } catch (error) {
        if (error.name !== 'SecurityError') continue;
      }
      url.searchParams.set('retry', '1');
      link.href = url.href;
    }
  }, {once: true});

  var THEME_KEY = 'fura-theme';
  var THEMES = ['system', 'light', 'dark', 'oled'];
  var boundMenus = new WeakSet();

  function safeGet(key) {
    try {
      return localStorage.getItem(key);
    } catch (_err) {
      return null;
    }
  }

  function safeSet(key, value) {
    try {
      localStorage.setItem(key, value);
      return true;
    } catch (_err2) {
      return false;
    }
  }

  function getStoredTheme() {
    var stored = safeGet(THEME_KEY);
    return THEMES.indexOf(stored) >= 0 ? stored : 'system';
  }

  var darkScheme = window.matchMedia('(prefers-color-scheme: dark)');

  function isDarkMode() {
    var mode = document.documentElement.dataset.theme || 'system';
    return mode === 'system' ? darkScheme.matches : mode === 'dark' || mode === 'oled';
  }

  function syncQuickModes() {
    var dark = isDarkMode();
    document.querySelectorAll('[data-fura-theme-switch]').forEach(function (button) {
      button.setAttribute('aria-checked', String(dark));
      button.title = dark ? 'Use light mode' : 'Use dark mode';
    });
  }

  darkScheme.addEventListener('change', syncQuickModes);
  window.addEventListener('themechange', syncQuickModes);
  document.addEventListener('htmx:after:swap', syncQuickModes);
  document.addEventListener('htmx:before:history:restore', syncQuickModes);

  function setTheme(theme) {
    if (THEMES.indexOf(theme) < 0) {
      return;
    }
    document.documentElement.setAttribute('data-theme', theme);
    safeSet(THEME_KEY, theme);
    document.querySelectorAll('.theme-dropdown__menu--popover[popover]').forEach(updatePopoverActiveStates);
    window.dispatchEvent(new CustomEvent('themechange', { detail: { theme: theme } }));
  }

  function positionPopover(popover, trigger) {
    if (!trigger) {
      return;
    }
    var triggerRect = trigger.getBoundingClientRect();
    var popoverRect = popover.getBoundingClientRect();
    var viewportWidth = window.innerWidth;
    var viewportHeight = window.innerHeight;
    var gap = 8;
    var inCatalogRail = trigger.closest('.chirp-theme-doc-catalog-rail__theme');

    if (inCatalogRail) {
      var railTop = triggerRect.top + (triggerRect.height - popoverRect.height) / 2;
      var railLeft = triggerRect.right + gap;
      railTop = Math.max(gap, Math.min(railTop, viewportHeight - popoverRect.height - gap));
      if (railLeft + popoverRect.width > viewportWidth - gap) {
        railLeft = triggerRect.left - popoverRect.width - gap;
      }
      popover.style.top = railTop + 'px';
      popover.style.left = Math.max(gap, railLeft) + 'px';
      popover.style.right = 'auto';
      return;
    }

    var top = triggerRect.bottom + gap;
    var right = viewportWidth - triggerRect.right;
    var left = viewportWidth - right - popoverRect.width;
    if (left < gap) {
      right = viewportWidth - popoverRect.width - gap;
    }
    popover.style.top = top + 'px';
    popover.style.right = right + 'px';
    popover.style.left = 'auto';
  }

  function updatePopoverActiveStates(menu) {
    var current = getStoredTheme();
    menu.querySelectorAll('[data-appearance]').forEach(function (btn) {
      const selected = btn.getAttribute('data-appearance') === current;
      btn.classList.toggle('active', selected);
      btn.setAttribute('aria-pressed', String(selected));
    });
  }

  // The OOB sidebar is usable before the next enhancement animation frame.
  document.addEventListener('click', function (event) {
    if (!(event.target instanceof Element)) return;
    var quick = event.target.closest('[data-fura-theme-switch]');
    if (quick) {
      // A new header can still have the server's unchecked state during a swap.
      setTheme(isDarkMode() ? 'light' : 'dark');
      return;
    }
    var btn = event.target.closest('.theme-dropdown__menu--popover[popover] [data-appearance]');
    if (!btn) return;
    setTheme(btn.getAttribute('data-appearance'));
    var menu = btn.closest('.theme-dropdown__menu--popover[popover]');
    if (typeof menu.hidePopover === 'function') menu.hidePopover();
  });

  function bindMenu(menu) {
    if (boundMenus.has(menu)) {
      return;
    }
    boundMenus.add(menu);

    var triggerId = menu.id;
    var triggerBtn = triggerId
      ? document.querySelector('[popovertarget="' + triggerId + '"]')
      : menu.previousElementSibling;

    menu.addEventListener('toggle', function (event) {
      if (event.newState === 'open') {
        positionPopover(menu, triggerBtn);
        updatePopoverActiveStates(menu);
      }
    });

    updatePopoverActiveStates(menu);
  }

  function enhance(root) {
    syncQuickModes();
    root = root || document;
    root.querySelectorAll('.theme-dropdown__menu--popover[popover]').forEach(bindMenu);
  }

  window.FuraDocsTheme = {
    enhance: enhance,
    setTheme: setTheme,
    getTheme: getStoredTheme,
  };
  enhance(document.getElementById('page-root') || document);
})();
