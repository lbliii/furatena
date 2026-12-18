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
  var SIDEBAR_LABEL = 'Documentation sections';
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

  function initToggles(root) {
    var toggles = root.querySelectorAll(TOGGLE_SELECTOR);
    toggles.forEach(function (toggle) {
      var expanded = toggle.getAttribute('aria-expanded') === 'true';
      setExpanded(toggle, expanded);

      if (toggle.dataset.docsNavBound === '1') return;
      toggle.dataset.docsNavBound = '1';
      toggle.addEventListener('click', function () {
        var isOpen = toggle.getAttribute('aria-expanded') === 'true';
        setExpanded(toggle, !isOpen);
      });
    });
  }

  function openActiveTrail(root) {
    var active = root.querySelector(ACTIVE_SELECTOR);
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

  function enhanceCatalogRoot(root) {
    labelSidebarLandmark(root);
    initToggles(root);
    openActiveTrail(root);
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
        link.classList.remove('is-active', 'fura-sidebar__link--active');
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
    var nojsCopy = aside.querySelector(':scope > [data-fura-nav-nojs]');
    aside.innerHTML = html;
    if (nojsCopy && isOutsideFragmentSection(aside)) {
      // The page is outside the fragment's section (e.g. the /docs/ landing).
      // The fragment was rendered for the section landing, so it can omit the
      // section title the server renders for this page. Use the page's own
      // inline copy of the sidebar instead, which matches the server output.
      var inlineRoot = nojsCopy.firstElementChild;
      aside.innerHTML = '';
      if (inlineRoot) {
        inlineRoot = inlineRoot.cloneNode(true);
        if (inlineRoot.getAttribute('data-chirp-theme-doc-nav') === 'catalog-nojs') {
          inlineRoot.setAttribute('data-chirp-theme-doc-nav', 'catalog');
        }
        // The hidden no-JS copy may already have been enhanced; cloned nodes carry
        // the bound marker but not the listeners, so clear it before enhancing.
        inlineRoot.querySelectorAll('[data-docs-nav-bound]').forEach(function (el) {
          delete el.dataset.docsNavBound;
        });
        if (inlineRoot.dataset) delete inlineRoot.dataset.docsNavBound;
        aside.appendChild(inlineRoot);
      }
      aside.dataset.furaNavLoaded = src;
      aside.querySelectorAll(ROOT_SELECTOR).forEach(enhanceCatalogRoot);
      return;
    }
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

  function hydrateExternalSidebar(scope) {
    var aside =
      (scope.matches && scope.matches('#docs-sidebar[data-fura-nav-src]') && scope) ||
      scope.querySelector('#docs-sidebar[data-fura-nav-src]') ||
      document.querySelector('#docs-sidebar[data-fura-nav-src]');
    if (!aside) return;
    var src = aside.getAttribute('data-fura-nav-src');
    if (!src) return;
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
    if (aside.dataset.furaNavLoading === src) return;
    aside.dataset.furaNavLoading = src;
    fetch(src, { credentials: 'same-origin' })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.text();
      })
      .then(function (html) {
        try {
          if (window.sessionStorage) window.sessionStorage.setItem(cacheKey, html);
        } catch (_err) {
          // ignore quota errors
        }
        applyExternalNavHtml(aside, src, html);
      })
      .catch(function () {
        delete aside.dataset.furaNavLoading;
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

  window.FuraDocsNav = {
    enhance: enhance,
  };
})();
