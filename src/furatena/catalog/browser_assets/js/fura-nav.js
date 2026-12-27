/**
 * Furatena — catalog sidebar disclosure enhancement.
 *
 * Lifecycle: initialized only via FuraDocs.enhance (docs-enhance.js) on
 * htmx:afterSettle. Do not self-bootstrap — #page-root is ephemeral.
 *
 * Progressive enhancement for partials/docs_sidebar.html.
 */

(function () {
  'use strict';

  var ROOT_SELECTOR = '[data-chirp-theme-doc-nav="catalog"]';
  var SIDEBAR_LABEL = document.body.dataset.furaLabelDocSections || 'Documentation sections';
  var SECTION_SELECTOR = '.chirp-theme-docs-nav__section--has-toggle';
  var TOGGLE_SELECTOR = '.chirp-theme-docs-nav__toggle';
  var ACTIVE_SELECTOR =
    '.chirp-theme-docs-nav__summary-link--active,' +
    '.chirp-theme-docs-nav [aria-current="page"],' +
    '.chirp-theme-docs-nav__link.fura-sidebar__link--active';

  function resolveRoot(root) {
    if (root && root.nodeType === 1) {
      return root;
    }
    return document.getElementById('page-root') || document;
  }

  function labelSidebarLandmark(root) {
    var nav = root.querySelector('.chirp-theme-docs-nav.fura-sidebar') ||
              root.querySelector('[data-chirp-theme-doc-nav="sections"] .fura-sidebar');
    if (nav && !nav.getAttribute('aria-label')) {
      nav.setAttribute('aria-label', SIDEBAR_LABEL);
    }
  }

  function panelFor(toggle) {
    var section = toggle.closest(SECTION_SELECTOR);
    var direct = section
      ? section.querySelector(':scope > .chirp-theme-docs-nav__section-links')
      : null;
    if (direct) return direct;
    var id = toggle.getAttribute('aria-controls');
    return id ? document.getElementById(id) : null;
  }

  function setExpanded(toggle, expanded) {
    var panel = panelFor(toggle);
    toggle.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    if (!panel) return;
    // HTMX serializes inline styles into history, where CSP blocks them.
    panel.hidden = !expanded;
  }

  var boundToggles = new WeakSet();

  function initToggles(root) {
    var toggles = root.querySelectorAll(TOGGLE_SELECTOR);
    toggles.forEach(function (toggle) {
      var expanded = toggle.getAttribute('aria-expanded') === 'true';
      setExpanded(toggle, expanded);

      if (boundToggles.has(toggle)) return;
      boundToggles.add(toggle);
      toggle.addEventListener('click', function () {
        var isOpen = toggle.getAttribute('aria-expanded') === 'true';
        setExpanded(toggle, !isOpen);
      });
    });
  }

  function openActiveTrail(root) {
    // Shared fragments may still mark the section root as the active summary.
    var active = root.querySelector('.chirp-theme-docs-nav [aria-current="page"]') ||
      root.querySelector(ACTIVE_SELECTOR);
    if (!active) return;

    var node = active.parentElement;
    while (node && !(node.matches && node.matches(ROOT_SELECTOR))) {
      if (node.matches && node.matches(SECTION_SELECTOR)) {
        var toggle = node.querySelector(':scope > .chirp-theme-docs-nav__section-header > ' + TOGGLE_SELECTOR);
        if (toggle && toggle.getAttribute('aria-expanded') !== 'true') {
          setExpanded(toggle, true);
        }
      }
      node = node.parentElement;
    }
  }

  // The scrolling element is the catalog on desktop, its secondary column
  // in the drawer, or the tree itself. Never scroll the article to reveal a link.
  function railScroller(tree) {
    for (let node = tree; node && node.id !== 'docs-sidebar'; node = node.parentElement) {
      if (node.scrollHeight > node.clientHeight && /auto|scroll/.test(getComputedStyle(node).overflowY)) return node;
    }
    return null;
  }

  // Keep only geometry and explicit choices. Fingerprint the ordered controls
  // so a changed catalog cannot apply yesterday's positions to different groups.
  function keepPlace(tree) {
    const active = tree.querySelector('a[aria-current=page]');
    if (!active) return;
    const toggles = Array.from(tree.querySelectorAll(TOGGLE_SELECTOR));
    const section = tree.closest('#docs-sidebar')?.dataset.furaNavSrc ||
      tree.querySelector('a[href]')?.getAttribute('href');
    if (!section) return;
    const identity = [section, ...toggles.map(toggle => toggle.getAttribute('aria-controls'))].join('|');
    let key = 0;
    for (let i = 0; i < identity.length; i++) key = (Math.imul(key, 31) + identity.charCodeAt(i)) | 0;
    const read = () => {
      try {
        const list = JSON.parse(sessionStorage.getItem('fura-rail') || '[]');
        if (Array.isArray(list)) return list.filter(item => Number.isInteger(item?.key));
      } catch {}
      return [];
    };
    const state = read().find(item => item.key === key) || {key, top: 0};
    // Do not pin branches that were opened automatically for the current URL.
    const choices = Array.isArray(state.choices) ? state.choices.slice(0, toggles.length) : [];
    toggles.forEach((toggle, i) => {
      if (typeof choices[i] === 'boolean') setExpanded(toggle, choices[i]);
    });
    const save = () => {
      const scroller = railScroller(tree);
      if (scroller) state.top = scroller.scrollTop;
      state.choices = choices;
      try {
        const others = read().filter(item => item.key !== key).slice(0, 7);
        sessionStorage.setItem('fura-rail', JSON.stringify([state, ...others]));
      } catch {}
    };
    // Toggle handlers run first. Capture navigation before the drawer closes.
    tree.addEventListener('click', event => {
      const toggle = event.target.closest(TOGGLE_SELECTOR);
      if (toggle) {
        choices[toggles.indexOf(toggle)] = toggle.getAttribute('aria-expanded') === 'true';
        save();
      } else if (event.target.closest('a[href]') && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
        save();
      }
    });
    // A closed drawer has no geometry. Wait for the first visible layout.
    const observer = new ResizeObserver(() => {
      if (!active.getClientRects().length) return;
      observer.disconnect();
      const scroller = railScroller(tree);
      if (!scroller) return;
      if (Number.isFinite(state.top)) scroller.scrollTop = state.top;
      const offset = active.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
      if (offset < 0 || offset + active.offsetHeight > scroller.clientHeight) {
        scroller.scrollTop += offset - scroller.clientHeight / 3;
      }
    });
    observer.observe(tree);
    return expand => {
      toggles.forEach((_, i) => { choices[i] = expand; });
      save();
    };
  }

  // Search only the links shipped in this authorized section. Preserve the
  // disclosure tree so clearing the filter restores the original reading state.
  var preparedTrees = new WeakSet();
  function prepareTree(root) {
    const tree = root.querySelector('.chirp-theme-docs-nav');
    if (!tree || !root.querySelector('.docs-field-guide')) {
      openActiveTrail(root);
      return;
    }
    if (preparedTrees.has(tree)) return;
    preparedTrees.add(tree);
    root.querySelectorAll('[data-tree-filter]').forEach(item => item.remove());
    if (tree.hasAttribute('data-filtered')) {
      tree.hidden = false;
      tree.removeAttribute('data-filtered');
    }
    // A cross-section collection has no current branch. The article and
    // section switcher already link to its children. Skip the fallback tree.
    const page = root.closest('.chirp-theme-docs-layout');
    if (!tree.querySelector('[aria-current=page]') && root.querySelector('.docs-section-card button')) {
      const children = page?.querySelectorAll('.docs-section-children a[href]') || [];
      if (children.length > 1) {
        const sections = new Set(Array.from(page.querySelectorAll('#reader-sections > a[href]'), item => item.href));
        if (Array.from(children).filter(child => sections.has(child.href)).length > 1) {
          tree.remove();
          return;
        }
      }
    }
    const rememberGroups = keepPlace(tree);
    // The current page always wins over a previously collapsed group.
    openActiveTrail(root);
    const links = Array.from(tree.querySelectorAll('a[href]'));
    // The symbol index already has a finder. Open the single package
    // root so the rail displays its namespaces rather than a second input.
    if (page?.dataset.referenceLayout === 'python' && page.querySelector('#modules ~ ul')) {
      const packages = tree.querySelectorAll('.chirp-theme-docs-nav__section--depth-1');
      if (packages.length === 1) {
        const toggle = packages[0].querySelector(TOGGLE_SELECTOR);
        if (toggle) setExpanded(toggle, true);
      }
      return;
    }
    if (links.length < 24) return;
    // A quiet count on a closed branch shows which groups contain deep
    // catalogs. Keep accessible names and filter text unchanged.
    for (const header of tree.querySelectorAll('.chirp-theme-docs-nav__section--depth-1 > .chirp-theme-docs-nav__section-header')) {
      const count = header.nextElementSibling?.querySelectorAll('a[href]').length;
      if (count) header.dataset.pages = count;
    }
    const field = document.createElement('input');
    field.type = 'search';
    field.dataset.treeFilter = '';
    field.autocomplete = 'off';
    field.placeholder = tree.closest('#docs-sidebar')?.dataset.furaFilterLabel || 'Filter this section';
    field.setAttribute('aria-label', field.placeholder);
    const results = document.createElement('div');
    results.dataset.treeFilter = '';
    results.hidden = true;
    const tools = document.createElement('header');
    tools.dataset.treeFilter = '';
    tools.className = 'fura-tree-tools';
    tools.append(field);
    tree.before(tools, results);
    const toggles = Array.from(tree.querySelectorAll(TOGGLE_SELECTOR));
    if (toggles.length > 1) {
      const fold = document.createElement('button');
      fold.type = 'button';
      fold.innerHTML = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 7 5-4 5 4m-10 6 5 4 5-4"/></svg>';
      const sync = () => {
        const collapse = toggles.some(toggle => toggle.getAttribute('aria-expanded') === 'true');
        fold.dataset.collapse = String(collapse);
        fold.querySelector('path').setAttribute('d', collapse
          ? 'm5 3 5 4 5-4M5 17l5-4 5 4' : 'm5 7 5-4 5 4m-10 6 5 4 5-4');
        fold.title = collapse ? (document.body.dataset.furaLabelCollapseGroups || 'Collapse all groups') : (document.body.dataset.furaLabelExpandGroups || 'Expand all groups');
        fold.setAttribute('aria-label', fold.title);
      };
      fold.addEventListener('click', () => {
        const expand = fold.dataset.collapse !== 'true';
        for (const toggle of toggles) setExpanded(toggle, expand);
        sync();
        tree.scrollTop = 0;
        rememberGroups?.(expand);
      });
      field.addEventListener('input', () => { fold.hidden = !!field.value.trim(); });
      tree.addEventListener('click', sync);
      sync();
      tools.append(fold);
    }
    const rows = links.map(link => {
      const name = page?.dataset.referenceLayout === 'python' && link.title
        ? link.title : link.textContent.trim();
      const branch = link.closest('.chirp-theme-docs-nav__section-links');
      const group = branch?.parentElement.querySelector(':scope > a, :scope > .chirp-theme-docs-nav__section-header a');
      const context = group?.textContent.trim() || '';
      return {link, name, context, text: (name + ' ' + context).toLowerCase()};
    });
    field.addEventListener('input', () => {
      const query = field.value.trim().toLowerCase();
      tree.toggleAttribute('data-filtered', !!query);
      tree.hidden = !!query;
      results.hidden = !query;
      results.replaceChildren();
      if (!query) return;
      const words = query.split(/\s+/);
      for (const row of rows) {
        if (!words.every(word => row.text.includes(word))) continue;
        const link = row.link.cloneNode(false);
        link.removeAttribute('class');
        link.removeAttribute('id');
        link.textContent = row.name;
        if (row.context) {
          const group = document.createElement('small');
          group.textContent = row.context;
          link.append(group);
        }
        results.append(link);
      }
      if (!results.childElementCount) results.textContent = 'No pages in this section.';
    });
    function navigate(event) {
      if (event.isComposing || results.hidden) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        field.value = '';
        field.dispatchEvent(new Event('input'));
        field.focus();
        return;
      }
      if (event.key === 'Enter' && event.target === field) {
        event.preventDefault();
        results.querySelector('a')?.click();
      }
      if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
      const controls = [field, ...results.children];
      const step = event.key === 'ArrowDown' ? 1 : -1;
      event.preventDefault();
      controls[(controls.indexOf(event.target) + step + controls.length) % controls.length].focus();
    }
    field.addEventListener('keydown', navigate);
    results.addEventListener('keydown', navigate);
  }

  // A theme can hide the whole rail or just its search field. Follow the
  // rendered control, including when a deferred sidebar replaces its shell.
  let searchObserver;
  function syncSearchEntry() {
    const header = document.querySelector('.docs-bar');
    const search = document.querySelector('#docs-sidebar .docs-field-guide .nav-search-trigger');
    header?.toggleAttribute('data-rail-search', !!search?.getClientRects().length);
  }

  function enhanceCatalogRoot(root) {
    if (root.closest('#docs-sidebar')) {
      const search = root.querySelector('.docs-field-guide .nav-search-trigger');
      searchObserver?.disconnect();
      if (search) {
        searchObserver ??= new ResizeObserver(syncSearchEntry);
        searchObserver.observe(search);
      }
      syncSearchEntry();
    }
    labelSidebarLandmark(root);
    initToggles(root);
    prepareTree(root);
  }

  function normalizePath(path) {
    if (!path) return '/';
    var clean = path.split('#')[0].split('?')[0];
    return clean.length > 1 && clean.endsWith('/') ? clean.slice(0, -1) : clean;
  }

  function markActiveLinks(container) {
    var current = normalizePath(window.location.pathname);
    var links = container.querySelectorAll('a[href]');
    links.forEach(function (link) {
      var href = link.getAttribute('href');
      if (!href || href.startsWith('http://') || href.startsWith('https://') || href.startsWith('#')) {
        return;
      }
      var match = normalizePath(href) === current;
      if (match) {
        link.setAttribute('aria-current', 'page');
        link.classList.add('is-active');
        if (link.classList.contains('chirp-theme-docs-nav__link')) {
          link.classList.add('fura-sidebar__link--active');
        }
      } else {
        link.removeAttribute('aria-current');
        link.classList.remove('is-active', 'fura-sidebar__link--active', 'chirp-theme-docs-nav__summary-link--active');
      }
    });
  }

  var PAGE_PART_SELECTORS = ['.docs-section-card', '.chirp-theme-locale-switcher', '.version-selector'];

  function applyExternalNavHtml(aside, src, html) {
    // The page keeps its own section card and locale/version switchers inline
    // (they depend on the current page); carry them into the shared fragment.
    var pageParts = aside.querySelector('[data-fura-nav-page]');
    var saved = [];
    if (pageParts) {
      PAGE_PART_SELECTORS.forEach(function (selector) {
        saved.push([selector, pageParts.querySelector(selector)]);
      });
    }
    const operationNav = aside.querySelector('.fura-api-links, .fura-resources');
    aside.innerHTML = html;
    if (operationNav) aside.querySelector('.docs-field-guide')?.after(operationNav);
    saved.forEach(function (entry) {
      var node = entry[1];
      if (!node) return;
      var target = aside.querySelector(entry[0]);
      if (target) {
        target.replaceWith(node);
      } else if (entry[0] === '.docs-section-card') {
        var guide = aside.querySelector('.docs-field-guide');
        var fallbackCard = guide ? guide.querySelector(':scope > div') : null;
        if (fallbackCard) {
          fallbackCard.replaceWith(node);
        } else if (guide) {
          guide.appendChild(node);
        }
      }
    });
    aside.dataset.furaNavLoaded = src;
    resetForeignSectionState(aside);
    markActiveLinks(aside);
    labelCurrentSectionOverview(aside);
    var catalogs = aside.querySelectorAll(ROOT_SELECTOR);
    catalogs.forEach(enhanceCatalogRoot);
  }

  // The shared fragment is rendered without a current page, so the current
  // section's landing link keeps its section title. Server-rendered sidebars
  // label it "Overview" (reader layout, more than three rail entries).
  function labelCurrentSectionOverview(aside) {
    if (!document.querySelector('.docs-section-card')) return;
    var rails = aside.querySelectorAll('.chirp-theme-doc-catalog-rail__group--sections a[href]');
    if (rails.length <= 1) return;
    var current = normalizePath(window.location.pathname);
    var sectionHref = null;
    rails.forEach(function (rail) {
      var href = normalizePath(rail.getAttribute('href'));
      if (href === '/' || !(current === href || current.indexOf(href + '/') === 0)) return;
      if (sectionHref === null || href.length > sectionHref.length) sectionHref = href;
    });
    if (sectionHref === null) return;
    var sections = aside.querySelectorAll('.chirp-theme-docs-nav__section--depth-0');
    sections.forEach(function (section) {
      var title = section.querySelector(':scope > a.chirp-theme-docs-nav__summary-link[href]');
      if (!title || normalizePath(title.getAttribute('href')) !== sectionHref) return;
      var children = section.querySelector(':scope > .chirp-theme-docs-nav__section-links');
      if (!children) return;
      var grouped = true;
      children.querySelectorAll(':scope > a[href], :scope > .chirp-theme-docs-nav__section > .chirp-theme-docs-nav__section-header > a[href]').forEach(function (child) {
        if (normalizePath(child.getAttribute('href')) === sectionHref) grouped = false;
        if (/\/overview\/?$/.test(normalizePath(child.getAttribute('href')))) grouped = false;
      });
      if (!grouped) return;
      var label = title.querySelector('.chirp-theme-docs-nav__label');
      if (label) label.textContent = 'Overview';
      title.setAttribute('title', 'Overview');
    });
  }

  // A shared section fragment is rendered for the section's own landing page, so
  // it carries that page's active marks and expanded branches. When the page that
  // loads it is outside the section (e.g. the /docs/ landing loads the first
  // section's fragment), drop those marks and collapse those branches, matching
  // the sidebar the server renders for that page (NEW-4). Branches that contain
  // the current page are reopened by openActiveTrail().
  function isOutsideFragmentSection(aside) {
    var current = normalizePath(window.location.pathname);
    var rails = aside.querySelectorAll('.chirp-theme-doc-catalog-rail__group--sections a[href]');
    if (!rails.length) {
      rails = aside.querySelectorAll('.chirp-theme-doc-catalog-rail a[href]');
    }
    var inside = false;
    var hasActiveRail = false;
    rails.forEach(function (rail) {
      if (!rail.classList.contains('is-active')) return;
      hasActiveRail = true;
      var href = normalizePath(rail.getAttribute('href'));
      if (href === '/') return;
      if (current === href || current.indexOf(href + '/') === 0) inside = true;
    });
    return hasActiveRail && !inside;
  }

  function resetForeignSectionState(aside) {
    if (!isOutsideFragmentSection(aside)) return;
    aside.querySelectorAll('[aria-current="page"]').forEach(function (el) {
      if (el.closest('.chirp-theme-doc-catalog-rail')) return;
      el.removeAttribute('aria-current');
    });
    aside.querySelectorAll('.chirp-theme-docs-nav__summary-link--active').forEach(function (el) {
      el.classList.remove('chirp-theme-docs-nav__summary-link--active');
    });
    aside.querySelectorAll('.fura-sidebar__link--active, .chirp-theme-docs-nav .is-active').forEach(function (el) {
      el.classList.remove('fura-sidebar__link--active', 'is-active');
    });
    aside.querySelectorAll(TOGGLE_SELECTOR + '[aria-expanded="true"]').forEach(function (toggle) {
      setExpanded(toggle, false);
    });
    aside.querySelectorAll(SECTION_SELECTOR + '.is-active').forEach(function (section) {
      section.classList.remove('is-active');
    });
  }

  // HTMX may restore an in-flight or failed sidebar from serialized markup.
  // Only live requests count. Keep Retry stable across repeated enhancements.
  var pendingSidebars = new WeakSet();
  document.addEventListener('click', function (event) {
    var retry = event.target.closest?.('[data-nav-retry] button');
    if (retry) hydrateExternalSidebar(retry.closest('#docs-sidebar'), true);
  });

  function hydrateExternalSidebar(scope, retrying) {
    var aside =
      (scope.matches && scope.matches('#docs-sidebar[data-fura-nav-src]') && scope) ||
      scope.querySelector('#docs-sidebar[data-fura-nav-src]') ||
      document.querySelector('#docs-sidebar[data-fura-nav-src]');
    if (!aside) return;
    var src = aside.getAttribute('data-fura-nav-src');
    if (!src) return;
    // Compact exports already contain the exact server-rendered branch,
    // including locale fallback and current-page state. Reuse it on history
    // restores too, before checking storage or making any network request.
    var inline = aside.querySelector(':scope > [data-fura-nav-nojs] > [data-chirp-theme-doc-nav]');
    if (inline) {
      inline.setAttribute('data-chirp-theme-doc-nav', 'catalog');
      aside.replaceChildren(inline);
      aside.dataset.furaNavLoaded = src;
      return;
    }
    if (aside.dataset.furaNavLoaded === src) {
      markActiveLinks(aside);
      aside.querySelectorAll(ROOT_SELECTOR).forEach(enhanceCatalogRoot);
      return;
    }
    var releaseMeta = document.querySelector('meta[name="furatena:release"]');
    var release = releaseMeta ? releaseMeta.getAttribute('content') || '' : '';
    var cacheKey = 'fura-nav:' + release + ':' + src;
    try {
      var cached = window.sessionStorage && window.sessionStorage.getItem(cacheKey);
      if (cached) {
        applyExternalNavHtml(aside, src, cached);
        return;
      }
    } catch (_err) {
      // sessionStorage may be blocked in private contexts
    }
    var alert = aside.querySelector('[data-nav-retry]');
    if (pendingSidebars.has(aside) || (alert && !retrying && !alert.querySelector('button').disabled)) return;
    pendingSidebars.add(aside);
    if (alert) {
      alert.querySelector('span').textContent = 'Loading navigation…';
      alert.querySelector('button').disabled = true;
    }
    fetch(src, { credentials: 'same-origin', signal: AbortSignal.timeout(10000) })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.text();
      })
      .then(function (html) {
        if (!html.includes('data-chirp-theme-doc-nav="catalog"')) {
          throw new Error('Missing navigation');
        }
        try {
          if (window.sessionStorage) window.sessionStorage.setItem(cacheKey, html);
        } catch (_err) {
          // ignore quota errors
        }
        pendingSidebars.delete(aside);
        var focused = aside.contains(document.activeElement);
        applyExternalNavHtml(aside, src, html);
        if (focused) {
          var current = aside.querySelector('.chirp-theme-docs-nav a[aria-current="page"]');
          (current || aside.querySelector('button, a[href]'))?.focus({preventScroll: true});
        }
      })
      .catch(function () {
        pendingSidebars.delete(aside);
        if (!alert) {
          alert = document.createElement('div');
          alert.dataset.navRetry = '';
          var message = document.createElement('span');
          message.setAttribute('role', 'status');
          var retry = document.createElement('button');
          retry.type = 'button';
          retry.textContent = 'Retry';
          alert.append(message, retry);
          aside.prepend(alert);
        }
        alert.querySelector('span').textContent = 'Couldn’t load the full menu.';
        alert.querySelector('button').disabled = false;
      });
  }

  function enhance(root) {
    var scope = resolveRoot(root);
    hydrateExternalSidebar(scope);
    var catalogs = scope.querySelectorAll(ROOT_SELECTOR);
    if (catalogs.length === 0) {
      if (scope.matches && scope.matches(ROOT_SELECTOR)) {
        enhanceCatalogRoot(scope);
      }
      return;
    }
    catalogs.forEach(enhanceCatalogRoot);
  }

  // Top-nav overflow: direct links that do not fit beside the actions move into the
  // Documentation menu, so labels stay whole and the strip never scrolls or overlaps search.
  const fitDirectLinks = () => {
    for (const strip of document.querySelectorAll('.docs-direct-links')) {
      const links = [...strip.children].filter(el => el.tagName === 'A');
      for (const link of links) link.hidden = false;
      if (!strip.getClientRects().length || !links.length) continue;
      const nav = strip.closest('.chirp-theme-shell__desktop-nav') || strip.parentElement;
      const bar = strip.closest('.fura-navbar') || nav.parentElement;
      const end = bar.querySelector('.fura-navbar__links--end');
      const limit = (end || bar).getBoundingClientRect()[end ? 'left' : 'right'] - 8;
      const fits = () => strip.getBoundingClientRect().right <= limit && strip.scrollWidth <= strip.clientWidth + 1;
      const overflow = [];
      for (let i = links.length - 1; i >= 0 && !fits(); i--) {
        links[i].hidden = true;
        overflow.unshift(links[i]);
      }
      strip.toggleAttribute('data-fura-nav-fitted', true);
    }
  };
  let fitFrame = 0;
  const scheduleFit = () => {
    cancelAnimationFrame(fitFrame);
    fitFrame = requestAnimationFrame(fitDirectLinks);
  };
  scheduleFit();
  window.addEventListener('resize', scheduleFit);
  document.fonts?.ready.then(scheduleFit);
  document.addEventListener('htmx:after:swap', scheduleFit);
  document.addEventListener('htmx:after:settle', scheduleFit);

  window.FuraDocsNav = {
    enhance: enhance,
  };
})();
