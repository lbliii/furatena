/**
 * Furatena appearance menu — native popover theme picker.
 *
 * Uses packaged chirp-theme `.theme-dropdown__menu--popover` styles and
 * persists to `chirpui-theme` (same key as shell pre-paint init).
 */
(function () {
  'use strict';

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

  // The header is replaced during boosted navigation. Bind each instance once.
  function updateFinish() {
    const finish = safeGet('gilded-finish');
    const look = ['Valley', 'Engraved'].includes(finish) ? finish : 'Gilded';
    document.documentElement.dataset.finish = look;
    document.querySelectorAll('.gilded .finish span').forEach(el => el.textContent = look);
    document.querySelectorAll('.gilded [data-look]').forEach(el =>
      el.setAttribute('aria-pressed', String(el.dataset.look === look)));
    document.querySelectorAll('.gilded [data-light]').forEach(el =>
      el.setAttribute('aria-pressed', String(el.dataset.light === getStoredTheme())));
    document.querySelectorAll('.gilded [data-token]').forEach(el => {
      const swatch = el.parentElement.querySelector('[data-swatch]');
      const color = getComputedStyle(swatch).backgroundColor;
      el.textContent = color.startsWith('rgb(')
        ? '#' + color.match(/[0-9]+/g).map(n => Number(n).toString(16).padStart(2, '0')).join('')
        : color;
    });
  }

  function bindGilded() {
    const nav = document.querySelector('#gilded-links');
    if (!nav || nav.dataset.ready) return;
    nav.dataset.ready = 'true';
    const toggle = document.querySelector('[aria-controls="gilded-links"]');
    const menus = Array.from(nav.querySelectorAll('details'));
    function close() {
      nav.classList.remove('open');
      toggle.setAttribute('aria-expanded', 'false');
      menus.forEach(menu => menu.open = false);
    }
    toggle.addEventListener('click', () => {
      if (nav.classList.contains('open')) return close();
      nav.classList.add('open');
      toggle.setAttribute('aria-expanded', 'true');
      nav.querySelector('summary').focus();
    });
    for (const menu of menus) {
      const trigger = menu.querySelector('summary');
      let hover = false;
      menu.addEventListener('toggle', () => trigger.setAttribute('aria-expanded', String(menu.open)));
      menu.addEventListener('pointerenter', event => {
        if (event.pointerType === 'mouse' && !toggle.offsetWidth) {
          menu.open = true;
          hover = true;
        }
      });
      menu.addEventListener('pointerleave', () => {
        if (hover && !menu.contains(document.activeElement)) menu.open = false;
        hover = false;
      });
      trigger.addEventListener('click', event => {
        if (hover && menu.open && event.detail) event.preventDefault();
        hover = false;
      });
      trigger.addEventListener('keydown', event => {
        if (event.key === 'ArrowDown') {
          event.preventDefault();
          menu.open = true;
          menu.querySelector('a').focus();
        }
      });
    }
    nav.querySelectorAll('a[href]').forEach(link => {
      if (link.pathname === location.pathname) link.setAttribute('aria-current', 'page');
    });
    updateFinish();
    const ns = 'http://www.w3.org/2000/svg';
    function threads(parent, path, gap) {
      for (let i = -3; i <= 3; ++i) {
        const strand = document.createElementNS(ns, 'path');
        strand.setAttribute('class', i === 0 ? 'thread pick' : 'thread');
        strand.setAttribute('d', path);
        strand.setAttribute('transform', 'translate(0 ' + i * gap + ')');
        parent.append(strand);
      }
    }
    const drawing = document.querySelector('.gilded .figure .trunk')?.parentElement;
    if (drawing) {
      for (const y of [60, 160, 260]) {
        const start = 160 + (y - 160) * 0.135;
        threads(drawing, 'M149 '+start+' C220 '+start+' 230 '+y+' 304 '+y, 2.7);
      }
    }
    const routes = document.querySelector('.gilded .routes');
    if (routes) {
      const svg = document.createElementNS(ns, 'svg');
      svg.setAttribute('viewBox','0 0 200 260');
      svg.setAttribute('preserveAspectRatio','none');
      svg.setAttribute('aria-hidden','true');
      routes.append(svg);
      routes.querySelectorAll('a').forEach((link, i) => {
        const group = document.createElementNS(ns,'g');
        const start = 94 + i * 24, y = 32.5 + i * 65;
        threads(group,'M0 '+start+' C94 '+start+' 104 '+y+' 200 '+y,2.65);
        svg.append(group);
        const light = () => Array.from(svg.children).forEach(g => g.classList.toggle('lit', g === group));
        link.addEventListener('mouseenter', light);
        link.addEventListener('focus', light);
        if (!i) light();
      });
    }
  }

  function dismissNav(event) {
    // WebKit focuses the main landmark between pressing a link and sending
    // its click. Hiding the link at that point sends the click to the page.
    if (event.type === 'focusin' && event.target.id === 'main') return;
    const nav = document.querySelector('#gilded-links');
    if (!nav) return;
    const toggle = document.querySelector('[aria-controls="gilded-links"]');
    const open = nav.querySelector('details[open]');
    const escape = event.key === 'Escape';
    if (open && (escape || !open.contains(event.target) || (event.type === 'click' && event.target.closest('a')))) {
      open.open = false;
      if (escape) {open.querySelector('summary').focus();return;}
    }
    if (!nav.classList.contains('open') || toggle.contains(event.target)) return;
    if (escape || !nav.contains(event.target) || (event.type === 'click' && event.target.closest('a,button'))) {
      nav.classList.remove('open');
      toggle.setAttribute('aria-expanded', 'false');
      if (escape) toggle.focus();
    }
  }
  document.addEventListener('focusin', dismissNav);
  document.addEventListener('keydown', event => {if (event.key === 'Escape') dismissNav(event);});
  document.addEventListener('click', async event => {
    dismissNav(event);
    const el = event.target.closest('.gilded button, .gilded dialog');
    if (!el) return;
    const dialog = el.closest('dialog');
    if (dialog && event.target.closest('a')) dialog.close();
    const design = el.closest('#design');
    if (el.dataset.state && design) {
      design.querySelectorAll('[data-state]').forEach(option =>
        option.setAttribute('aria-pressed', String(el === option)));
      design.querySelectorAll('[data-sample]').forEach(sample =>
        sample.hidden = sample.dataset.sample !== el.dataset.state);
    } else if (el.matches('.nav-search-trigger') && dialog) dialog.close();
    else if (el.dataset.gildedDialog) {
      dialog?.close();
      document.getElementById(el.dataset.gildedDialog)?.showModal();
    } else if (el.dataset.look || el.dataset.light) {
      if (el.dataset.look) safeSet('gilded-finish', el.dataset.look);
      if (el.dataset.light) setTheme(el.dataset.light);
      updateFinish();
      dialog?.close();
    } else if (el.hasAttribute('data-dismiss')) dialog?.close();
    else if (el.closest('.code')) {
      try {
        await navigator.clipboard.writeText(el.previousElementSibling.textContent.trim());
        el.classList.add('copied');
        setTimeout(() => el.classList.remove('copied'), 2000);
      } catch (_) {
        window.getSelection().selectAllChildren(el.previousElementSibling);
      }
    }
  });
  window.addEventListener('themechange', () => {
    updateFinish();
    if (!window.matchMedia('(prefers-reduced-motion: no-preference)').matches) return;
    document.querySelectorAll('.gilded .art.valley').forEach(scene => {
      scene.getAnimations().filter(a => a.id === 'dusk').forEach(a => a.cancel());
      scene.animate([{opacity: 0.85}, {opacity: 1, offset: 0.22}, {opacity: 0}],
        {id: 'dusk', pseudoElement: '::before', duration: 850, easing: 'ease-out'});
    });
  });

  function enhance(root) {
    bindGilded();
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
