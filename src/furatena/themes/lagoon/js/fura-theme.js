/**
 * Furatena appearance menu — native popover theme picker.
 *
 * Uses packaged chirp-theme `.theme-dropdown__menu--popover` styles and
 * persists to `chirpui-theme` (same key as shell pre-paint init).
 */
(function () {
  'use strict';

  var THEME_KEY = 'chirpui-theme';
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

  function syncQuickModes() {
    var mode = document.documentElement.getAttribute('data-theme') || 'system';
    if (mode === 'system') mode = darkScheme.matches ? 'dark' : 'light';
    if (mode === 'oled') mode = 'dark';
    document.querySelectorAll('[data-lagoon-switch]').forEach(function (button) {
      button.setAttribute('aria-checked', String(mode === 'dark'));
      button.title = mode === 'dark' ? 'Use light mode' : 'Use dark mode';
    });
  }

  darkScheme.addEventListener('change', syncQuickModes);
  window.addEventListener('themechange', syncQuickModes);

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
      btn.classList.toggle('active', btn.getAttribute('data-appearance') === current);
    });
  }

  // The OOB sidebar is usable before the next enhancement animation frame.
  document.addEventListener('click', function (event) {
    if (!(event.target instanceof Element)) return;
    var quick = event.target.closest('[data-lagoon-switch]');
    if (quick) {
      setTheme(quick.getAttribute('aria-checked') === 'true' ? 'light' : 'dark');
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

  // Keep one source of heading targets when the desktop page map is hidden.
  function syncOutline() {
    var metadata = document.querySelector('.lagoon-bar ~ .chirp-theme-docs-layout .chirpui-hero__metadata');
    if (!metadata) return;
    var items = document.querySelectorAll('#toc-panel .toc-link[href^="#"]');
    var previous = metadata.querySelector('.lagoon-outline');
    if (previous) previous.remove();
    if (!items.length) return;
    var outline = document.createElement('details');
    outline.className = 'lagoon-outline';
    var summary = document.createElement('summary');
    summary.textContent = 'On this page';
    var nav = document.createElement('nav');
    nav.setAttribute('aria-label', summary.textContent);
    items.forEach(function (item) {
      var link = document.createElement('a');
      link.href = item.getAttribute('href');
      link.textContent = (item.querySelector('.chirp-theme-doc-toc__label') || item).textContent.trim();
      nav.append(link);
    });
    nav.addEventListener('click', function () { outline.open = false; });
    outline.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') {
        outline.open = false;
        summary.focus();
      }
    });
    outline.append(summary, nav);
    metadata.prepend(outline);
  }

  document.addEventListener('click', function (event) {
    var open = document.querySelector('.lagoon-outline[open]');
    if (open && !open.contains(event.target)) open.open = false;
  });

  function enhance(root) {
    syncOutline();
    syncQuickModes();
    // Retain the original fragment target when Markdown repeats the masthead.
    var title = document.querySelector('.chirp-theme-docs-layout__hero h1');
    var first = document.querySelector('.docs-content > h1:first-child');
    if (first && title) {
      first.toggleAttribute('data-lagoon-repeat', first.textContent.trim() === title.textContent.trim());
    }
    root = root || document;
    root.querySelectorAll('.theme-dropdown__menu--popover[popover]').forEach(bindMenu);
  }

  window.FuraDocsTheme = {
    enhance: enhance,
    setTheme: setTheme,
    getTheme: getStoredTheme,
  };
  if (window.FuraDocs && window.FuraDocs.enhance && window.FuraDocs.enhance.register) {
    window.FuraDocs.enhance.register('theme-menu', { enhance: enhance });
    enhance(document.getElementById('page-root') || document);
  }
})();
