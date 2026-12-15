/**
 * Furatena Default Theme
 * Shared Utilities
 *
 * Common utilities used across multiple theme JavaScript modules.
 * Load this before other modules that depend on it.
 */

(function () {
  'use strict';

  // Debug mode flag (set via window.FuraDocs.debug = true)
  const DEBUG = (window.FuraDocs && window.FuraDocs.debug) || false;

  /**
   * Debug logging helper
   * Only logs if DEBUG is enabled
   */
  function log(...args) {
    if (DEBUG) {
      console.log('[FuraDocs]', ...args);
    }
  }

  /**
   * Guarded localStorage access.
   *
   * localStorage throws (not returns null) in Safari private mode,
   * sandboxed iframes, and when the storage quota is exceeded. Every
   * persistence call site should route through here so a blocked store
   * degrades gracefully instead of breaking theme switching, scroll
   * resume, etc. Mirrors the guarded inline FOUC script in base.html and
   * Furatena's safeSetItem pattern.
   */
  const safeStorage = {
    /**
     * @param {string} key
     * @returns {string|null} Stored value, or null when storage is unavailable.
     */
    get(key) {
      try {
        return localStorage.getItem(key);
      } catch (err) {
        console.warn('[FuraDocs] localStorage.getItem blocked:', err);
        return null;
      }
    },

    /**
     * @param {string} key
     * @param {string} value
     * @returns {boolean} True if the write succeeded.
     */
    set(key, value) {
      try {
        localStorage.setItem(key, value);
        return true;
      } catch (err) {
        console.warn('[FuraDocs] localStorage.setItem blocked:', err);
        return false;
      }
    },

    /**
     * @param {string} key
     * @returns {boolean} True if the removal succeeded.
     */
    remove(key) {
      try {
        localStorage.removeItem(key);
        return true;
      } catch (err) {
        console.warn('[FuraDocs] localStorage.removeItem blocked:', err);
        return false;
      }
    }
  };

  /**
   * Returns true when the user has requested reduced motion.
   * Single source of truth shared across Furatena theme JS modules.
   * @returns {boolean}
   */
  function prefersReducedMotion() {
    return typeof window.matchMedia === 'function'
      && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  /**
   * Copy text to clipboard with fallback
   * @param {string} text - Text to copy
   * @returns {Promise<void>}
   */
  async function copyToClipboard(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        return;
      } catch (err) {
        log('Clipboard API failed, using fallback:', err);
        // Fall through to fallback
      }
    }

    // Fallback for older browsers
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.style.position = 'fixed';
    textarea.style.top = '0';
    textarea.style.left = '0';
    textarea.style.opacity = '0';
    textarea.style.pointerEvents = 'none';
    const previousFocus = document.activeElement;
    document.body.appendChild(textarea);

    try {
      textarea.select();
      textarea.setSelectionRange(0, text.length); // For iOS
      const successful = document.execCommand('copy');
      if (!successful) {
        throw new Error('execCommand copy failed');
      }
    } finally {
      const restoreFocus = document.activeElement === textarea;
      document.body.removeChild(textarea);
      if (restoreFocus && previousFocus instanceof HTMLElement && previousFocus.isConnected) {
        previousFocus.focus({ preventScroll: true });
      }
    }
  }

  /**
   * Throttle function calls using requestAnimationFrame
   * @param {Function} callback - Function to throttle
   * @returns {Function} Throttled function
   */
  function throttleScroll(callback) {
    let ticking = false;
    return function throttled(...args) {
      const context = this;
      if (!ticking) {
        window.requestAnimationFrame(() => {
          callback.apply(context, args);
          ticking = false;
        });
        ticking = true;
      }
    };
  }

  /**
   * Debounce function calls
   * @param {Function} func - Function to debounce
   * @param {number} wait - Wait time in milliseconds
   * @returns {Function} Debounced function
   */
  function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
      const context = this;
      const later = () => {
        clearTimeout(timeout);
        func.apply(context, args);
      };
      clearTimeout(timeout);
      timeout = setTimeout(later, wait);
    };
  }

  /**
   * DOM ready helper
   * @param {Function} callback - Function to call when DOM is ready
   */
  function ready(callback) {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', callback, { once: true });
    } else {
      callback();
    }
  }

  /**
   * Normalize origin for localhost comparison.
   * localhost and 127.0.0.1 are treated as same origin (browsers treat them differently).
   * @param {string} origin - e.g. "http://localhost:8000"
   * @returns {string} Normalized origin for comparison
   */
  function normalizeOrigin(origin) {
    if (!origin) return origin;
    try {
      const u = new URL(origin);
      const host = u.hostname.toLowerCase();
      if (host === 'localhost' || host === '127.0.0.1') {
        return u.protocol + '//127.0.0.1:' + (u.port || (u.protocol === 'https:' ? '443' : '80'));
      }
      return origin;
    } catch (e) {
      return origin;
    }
  }

  /**
   * Check if URL is external
   * @param {string} href - URL to check
   * @returns {boolean} True if external
   */
  function isExternalUrl(href) {
    // Skip anchor links, mailto, tel, etc.
    if (!href || href.startsWith('#') || href.startsWith('mailto:') || href.startsWith('tel:')) {
      return false;
    }

    // Relative paths (starting with / or ./ or ../) are always internal
    if (href.startsWith('/') || href.startsWith('./') || href.startsWith('../')) {
      return false;
    }

    try {
      // Parse URL - if href is relative, resolve it relative to current page
      const url = new URL(href, window.location.href);
      const currentOrigin = window.location.origin;

      // Compare origins - normalize localhost/127.0.0.1 so they match
      const urlOriginNorm = normalizeOrigin(url.origin);
      const currentOriginNorm = normalizeOrigin(currentOrigin);
      return urlOriginNorm !== currentOriginNorm;
    } catch (e) {
      // Invalid URL or parsing error - assume internal to be safe
      return false;
    }
  }

  /**
   * Escape regex special characters
   * @param {string} str - String to escape
   * @returns {string} Escaped string
   */
  function escapeRegex(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  /**
   * Scroll manager for consolidating scroll listeners
   */
  const scrollManager = {
    listeners: new Set(),
    handler: null,

    add(callback) {
      this.listeners.add(callback);
      if (this.listeners.size === 1) {
        this.handler = throttleScroll(() => {
          this.listeners.forEach(cb => {
            try {
              cb();
            } catch (err) {
              log('Scroll listener error:', err);
            }
          });
        });
        window.addEventListener('scroll', this.handler, { passive: true });
      }
    },

    remove(callback) {
      this.listeners.delete(callback);
      if (this.listeners.size === 0 && this.handler) {
        window.removeEventListener('scroll', this.handler);
        this.handler = null;
      }
    }
  };

  /**
   * Focus trap utility for modals/dropdowns
   * @param {HTMLElement} container - Container element
   * @returns {Function} Keydown handler
   */
  function createFocusTrap(container) {
    const FOCUSABLE = 'a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])';

    return function handleKeydown(e) {
      if (e.key !== 'Tab') return;

      const focusables = Array.from(container.querySelectorAll(FOCUSABLE));
      if (focusables.length === 0) return;

      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      const active = document.activeElement;

      if (e.shiftKey) {
        // Shift+Tab
        if (active === first || !container.contains(active)) {
          e.preventDefault();
          last.focus();
        }
      } else {
        // Tab
        if (active === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
  }

  /**
   * Load icon SVG content (for use in JavaScript)
   * @param {string} iconName - Icon name (e.g., "close", "enlarge")
   * @returns {Promise<string>} SVG HTML string
   */
  async function loadIcon(iconName) {
    // Check if icon paths are available
    if (!window.FURA_ICONS || !window.FURA_ICONS[iconName]) {
      log('Icon not found:', iconName);
      return '';
    }

    const iconPath = window.FURA_ICONS[iconName];
    try {
      const response = await fetch(iconPath);
      if (!response.ok) {
        log('Failed to load icon:', iconName, response.status);
        return '';
      }
      const svgText = await response.text();
      // Ensure SVG uses currentColor for theme compatibility, but preserve 'none'
      return svgText.replace(/fill="(?!(?:none|transparent))[^"]*"/g, 'fill="currentColor"')
                    .replace(/stroke="(?!(?:none|transparent))[^"]*"/g, 'stroke="currentColor"');
    } catch (err) {
      log('Error loading icon:', iconName, err);
      return '';
    }
  }

  /**
   * Resolve a CSS color expression to an sRGB value Mermaid can consume.
   * Handles var(), oklch(), light-dark(), and color-mix() via browser compute.
   * @param {string} expr
   * @returns {string}
   */
  function resolveCssColor(expr) {
    if (!expr) return '';
    var probe = document.createElement('span');
    probe.style.color = expr;
    probe.style.display = 'none';
    document.documentElement.appendChild(probe);
    var computed = getComputedStyle(probe).color;
    probe.remove();
    if (!computed) return '';
    try {
      var ctx = document.createElement('canvas').getContext('2d');
      ctx.fillStyle = computed;
      return ctx.fillStyle;
    } catch (_err) {
      return computed;
    }
  }

  /**
   * Read a theme CSS custom property as a resolved sRGB color.
   * @param {string} variable
   * @param {string} fallback
   * @returns {string}
   */
  function cssColorVar(variable, fallback) {
    var resolved = resolveCssColor('var(' + variable + ')');
    if (resolved) return resolved;
    var styles = getComputedStyle(document.documentElement);
    var value = styles.getPropertyValue(variable).trim();
    return value || fallback;
  }

  // Export utilities
  window.FuraDocsUtils = {
    log,
    safeStorage,
    prefersReducedMotion,
    copyToClipboard,
    throttleScroll,
    debounce,
    ready,
    isExternalUrl,
    escapeRegex,
    scrollManager,
    createFocusTrap,
    loadIcon,
    resolveCssColor,
    cssColorVar
  };
  log('Utilities initialized');
})();
