/**
 * Furatena enhancement registry — one lifecycle for HTMX-swapped chrome.
 *
 * Contract:
 * - Shell binds once (document delegation, search modal, author poll).
 * - Anything inside #page-root is ephemeral — re-enhance on htmx:afterSettle.
 * - Entry point: FuraDocs.enhance.refresh(#page-root)
 */
(function () {
  'use strict';

  if (window.FuraDocs?.enhance) return;
  var modules = [];
  var copyDelegationBound = false;
  var pageActionsBound = false;
  var BODY_SHELL_CLASSES = [
    'chirp-theme-shell--rail-only',
    'fura-surface--catalog',
    'fura-surface--app',
  ];

  function register(name, handlers) {
    modules.push({ name: name, enhance: handlers.enhance, cleanup: handlers.cleanup });
  }

  function cleanup(root) {
    for (var i = 0; i < modules.length; i += 1) {
      if (modules[i].cleanup) {
        modules[i].cleanup(root);
      }
    }
  }

  function enhance(root) {
    const guide = root.querySelector('[data-reader-guide]');
    let restoredTop = 0;
    if (guide && !readyGuides.has(guide) && !location.hash) {
      restoredTop = Number(guide.dataset.returnTop ?? window.scrollY);
      delete guide.dataset.returnTop;
    }
    for (var i = 0; i < modules.length; i += 1) {
      if (modules[i].enhance) {
        modules[i].enhance(root);
      }
    }
    // Browser scroll anchoring can otherwise shift a restored history entry
    // when code controls and the page toolbar finish laying out.
    if (Number.isFinite(restoredTop) && restoredTop > 0) requestAnimationFrame(() => {
      if (guide.isConnected && !location.hash && window.scrollY !== restoredTop) {
        window.scrollTo({top: restoredTop, behavior: 'instant'});
      }
    });
  }

  function refresh(root) {
    root = root || document.getElementById('page-root') || document;
    restoreReaderLayout(root);
    cleanup(root);
    window.requestAnimationFrame(function () {
      window.requestAnimationFrame(function () {
        enhance(root);
        if (window.Alpine && typeof window.Alpine.initTree === 'function') {
          window.Alpine.initTree(root);
        }
      });
    });
  }

  var copyToClipboard =
    (window.FuraDocsUtils && window.FuraDocsUtils.copyToClipboard) ||
    (async function (text) {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        return;
      }
      var area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.left = '-9999px';
      const previousFocus = document.activeElement;
      document.body.appendChild(area);
      area.select();
      try {
        if (!document.execCommand('copy')) throw new Error('Clipboard unavailable');
      } finally {
        const restoreFocus = document.activeElement === area;
        area.remove();
        if (restoreFocus && previousFocus instanceof HTMLElement && previousFocus.isConnected) {
          previousFocus.focus({ preventScroll: true });
        }
      }
    });

  var COPY_ICON =
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">' +
    '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>' +
    '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>' +
    '</svg><span>Copy</span>';

  var COPIED_ICON =
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">' +
    '<polyline points="20 6 9 17 4 12"></polyline></svg><span>Copied</span>';

  register('body-surface', {
    enhance: function () {
      var pageRoot = document.getElementById('page-root');
      var surface = (pageRoot && pageRoot.getAttribute('data-fura-surface')) || 'app';
      var body = document.body;
      if (!body || !body.matches('.chirp-theme-shell, .fura-root')) return;
      // Older history responses may predate the server-rendered shell classes.
      body.classList.add('chirp-theme-shell', 'fura-root');
      BODY_SHELL_CLASSES.forEach(function (cls) {
        body.classList.remove(cls);
      });
      body.classList.add('fura-surface--' + surface);
      if (surface === 'catalog') {
        body.classList.add('chirp-theme-shell--rail-only');
      }
    },
  });

  register('heading-anchors', {
    enhance: function (root) {
      var copyToClipboardFn =
        (window.FuraDocsUtils && window.FuraDocsUtils.copyToClipboard) || copyToClipboard;
      var scopes = root.querySelectorAll(
        '[data-reader-article], .chirp-theme-docs-layout__content, .chirp-theme-track-section__body, .chirp-theme-page__content, .chirp-theme-home__content, .docs-content'
      );
      if (!scopes.length) {
        return;
      }
      var linkIcon =
        '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path>' +
        '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path>' +
        '</svg>';
      var copiedIcon =
        '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        '<polyline points="20 6 9 17 4 12"></polyline></svg>';

      scopes.forEach(function (scope) {
        scope.querySelectorAll('h2[id], h3[id], h4[id], h5[id], h6[id]').forEach(function (heading) {
          if (heading.closest('.steps')) return;
          if (heading.querySelector('.copy-link')) return;

          var id = heading.getAttribute('id');
          if (!id) return;

          heading.classList.add('heading-anchor');

          var link = document.createElement('a');
          link.href = '#' + id;
          link.className = 'copy-link';
          link.setAttribute('aria-label', 'Copy link to this section');
          link.setAttribute('title', 'Copy link to section');
          link.innerHTML = linkIcon;

          link.addEventListener('click', function (event) {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
            event.preventDefault();
            var url =
              window.location.origin + window.location.pathname + window.location.search + '#' + id;
            if (link.dataset.copyState === 'pending') return;
            clearTimeout(resetCopy.get(link));
            link.dataset.copyState = 'pending';
            copyToClipboardFn(url).then(() => report(true), () => report(false));
            function report(success) {
              if (!link.isConnected) return;
              link.dataset.copyState = success ? 'copied' : 'failed';
              link.innerHTML = success ? copiedIcon : linkIcon;
              link.classList.toggle('copied', success);
              hideReaderHint();
              placeHint(link, success ? 'Link copied' : 'Copy failed', true);
              resetCopy.set(link, setTimeout(() => {
                delete link.dataset.copyState;
                link.classList.remove('copied');
                link.innerHTML = linkIcon;
                resetCopy.delete(link);
              }, 1800));
            }
          });

          heading.appendChild(link);
        });
      });
    },
  });

  // Both live and static articles can contain plain fences without the highlighter's toolbar.
  function enhancePlainCode(root) {
    root.querySelectorAll(':is([data-reader-article], .docs-content) pre > code:only-child').forEach(function (code) {
      var pre = code.parentElement;
      if (pre.closest('.code-block-wrapper, .mermaid, [data-mermaid], [data-response-example]')) return;
      var language = Array.from(code.classList).find(function (name) {
        return name.startsWith('language-');
      });
      if (language === 'language-mermaid') return;
      var wrapper = document.createElement('div');
      wrapper.className = 'code-block-wrapper';
      var header = document.createElement('div');
      header.className = 'code-header-inline';
      if (language) {
        var label = document.createElement('span');
        label.className = 'code-language';
        label.textContent = language.slice(9).replace(/-/g, ' ').toUpperCase();
        header.append(label);
      }
      var button = document.createElement('button');
      button.type = 'button';
      button.className = 'code-copy-button';
      button.setAttribute('data-fura-copy-code', '');
      button.setAttribute('aria-label', 'Copy');
      button.innerHTML = COPY_ICON;
      header.append(button);
      pre.replaceWith(wrapper);
      wrapper.append(header, pre);
    });
    // Measure all toolbars before inserting controls. Alternating layout
    // reads and writes stalls long reference articles with hundreds of blocks.
    const viewers = [];
    root.querySelectorAll(':is([data-reader-article], #page-content .docs-content) .code-block-wrapper').forEach(function (block) {
      const header = block.querySelector('.code-header-inline');
      const code = block.querySelector('pre code');
      if (!header || !code || block.closest('.fura-request') || header.querySelector('[data-expand-code]')?.onclick) return;
      viewers.push({block, code, header, overlay: getComputedStyle(header).position === 'absolute'});
    });
    for (const {block, code, header, overlay} of viewers) {
      const copy = header.querySelector('[data-fura-copy-code]');
      if (copy && !copy.title) copy.title = 'Copy code';
      // Overlay toolbars reserve only the copy button's width in the code gutter.
      if (!overlay) codeViewer(block, code, header);
    }
  }

  // Keep feedback local to each block, including rapid repeat copies.
  var resetCopy = new WeakMap();
  function copyFeedback(button, success) {
    var header = button.parentElement;
    var status = header.querySelector('[role="status"]');
    if (!status) {
      status = document.createElement('span');
      status.setAttribute('role', 'status');
      status.className = 'fura-copy-status';
      header.append(status);
    }
    button.classList.toggle('copied', success);
    button.classList.toggle('copy-failed', !success);
    button.innerHTML = success ? COPIED_ICON : COPY_ICON;
    if (!success) button.querySelector('span').textContent = 'Retry';
    button.title = success ? 'Code copied!' : 'Retry copying code';
    button.setAttribute('aria-label', button.title);
    status.textContent = success ? 'Code copied' : 'Copy failed. Retry or select the code manually.';
    resetCopy.set(button, window.setTimeout(function () {
      button.classList.remove('copied', 'copy-failed');
      button.title = 'Copy code';
      button.setAttribute('aria-label', 'Copy');
      button.innerHTML = COPY_ICON;
      status.textContent = '';
      resetCopy.delete(button);
    }, 2000));
  }

  // Leave the full article in place for browser find, deep links and print.
  // On directory pages filter existing links, preserving their route attributes.
  const initializedReferences = new WeakSet();
  // Keep the original links usable for deep linking and opening in a new tab.
  function highlightPath(node, path, editable = false) {
    node.replaceChildren();
    for (const part of path.split(/(\{[^{}]+\})/)) {
      if (!part.startsWith('{') || !part.endsWith('}')) {
        node.append(part);
        continue;
      }
      const token = document.createElement(editable ? 'button' : 'span');
      token.className = 'fura-path-key';
      token.textContent = part;
      if (editable) {
        token.type = 'button';
        token.dataset.parameter = part.slice(1, -1);
        token.title = 'Edit ' + token.dataset.parameter;
        token.setAttribute('aria-label', token.title);
      }
      node.append(token);
    }
  }

  function operationInspector(list, entries) {
    const content = list.parentElement;
    content.querySelector(':scope > .fura-inspector')?.remove();
    list.querySelectorAll('[data-inspect]').forEach(button => button.remove());
    const inspector = document.createElement('section');
    inspector.className = 'fura-inspector';
    inspector.setAttribute('aria-label', 'Operation preview');
    inspector.id = 'operation-preview';
    inspector.tabIndex = -1;
    list.after(inspector);
    let current;
    function select(entry) {
      if (entry === current) return;
      current?.button.setAttribute('aria-pressed', 'false');
      current = entry;
      inspector.hidden = !entry;
      inspector.replaceChildren();
      if (!entry) return;
      entry.button.setAttribute('aria-pressed', 'true');
      const open = entry.link.cloneNode(false);
      open.textContent = entries.length > 32 ? 'Open' : 'Open operation';
      open.setAttribute('aria-label', 'Open operation');
      // Materialize only the selected preview. All spec strings remain plain text.
      const data = entry.preview;
      function append(parent, tag, text) {
        const node = document.createElement(tag);
        if (text != null) node.textContent = text;
        parent.append(node);
        return node;
      }
      const header = append(inspector, 'div');
      header.className = 'fura-inspector__heading';
      const path = entry.link.querySelector('code').cloneNode(true);
      highlightPath(path, path.textContent);
      header.append(entry.link.querySelector('.fura-verb').cloneNode(true), path, open);
      const id = entry.link.querySelector('small').textContent;
      append(inspector, 'h3', entry.link.querySelector('span > span')?.textContent || id);
      const details = append(inspector, 'dl');
      function value(label, kind) {
        const row = append(details, 'div');
        if (kind) row.dataset.fact = kind;
        append(row, 'dt', label);
        row.title = label;
        return append(row, 'dd');
      }
      append(value('Operation ID', 'id'), 'code', id);
      if (data.tags) value('Tags', 'tags').textContent = data.tags.join(', ');
      if (data.auth) value('Authentication').textContent = data.auth.join(', ');
      if (data.query_names) {
        const query = value('Query', 'query');
        for (const key of data.query_names) {
          append(query, 'code', key);
          query.append(' ');
        }
      }
      if (data.body) value('Body').textContent = data.body;
      if (data.responses) {
        const statuses = value('Responses', 'responses');
        for (const code of data.responses) {
          append(statuses, 'code', code).dataset.responseCode = code;
          statuses.append(' ');
        }
      }
      if (data.shape) {
        const shape = append(inspector, 'div');
        shape.className = 'fura-inspector__shape';
        append(shape, 'strong', data.shape);
        for (const [name, type] of data.fields) {
          const row = append(shape, 'div');
          append(row, 'code', name);
          append(row, 'span', type);
        }
        if (data.total > data.fields.length) {
          append(shape, 'span', '+ ' + (data.total - data.fields.length) + ' more fields');
        }
      }
      const back = document.createElement('button');
      back.type = 'button';
      back.textContent = 'Back to operations';
      back.addEventListener('click', () => entry.button.focus());
      inspector.append(back);
    }
    for (const entry of entries) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.inspect = '';
      button.setAttribute('aria-label', 'Preview ' + entry.link.querySelector('small').textContent);
      button.setAttribute('aria-controls', inspector.id);
      button.setAttribute('aria-pressed', 'false');
      button.title = 'Preview operation';
      button.textContent = '›';
      entry.button = button;
      entry.link.after(button);
      entry.link.addEventListener('focus', () => select(entry));
      button.addEventListener('click', () => {
        select(entry);
        inspector.focus({preventScroll: true});
        inspector.scrollIntoView({block: 'nearest'});
      });
    }
    return select;
  }

  // HTMX initializes the previous history entry just before pushing its first route.
  const directoryStates = new WeakMap();
  document.addEventListener('htmx:before:history:update', event => {
    const state = directoryStates.get(event.detail.sourceElement);
    if (state?.path === location.pathname) {
      history.replaceState({...history.state, furaDirectory: state}, '');
    }
  });

  // Index groups use the same select as the narrow layout, so every path
  // through the navigator drives exactly the same result set.
  function resourceRail(guide, tag, entries, activate) {
    const rail = document.createElement('nav');
    rail.className = 'fura-resources';
    rail.setAttribute('aria-label', 'API resources');
    guide.after(rail);
    const toolbar = document.createElement('div');
    toolbar.className = 'fura-resource-tools';
    const find = document.createElement('input');
    find.type = 'search';
    find.placeholder = 'Find resource';
    find.autocomplete = 'off';
    find.setAttribute('aria-label', 'Filter API resources');
    const sort = document.createElement('button');
    sort.type = 'button';
    sort.title = 'Sort by operation count';
    sort.setAttribute('aria-label', sort.title);
    sort.setAttribute('aria-pressed', 'false');
    sort.innerHTML = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 5h14M3 10h10M3 15h6"/></svg>';
    toolbar.append(find, sort);
    const list = document.createElement('div');
    list.className = 'fura-resource-list';
    const status = document.createElement('small');
    status.setAttribute('role', 'status');
    const key = 'fura-resources:' + location.pathname;
    let pins = new Set();
    try {
      const saved = JSON.parse(sessionStorage.getItem(key) || '[]');
      if (Array.isArray(saved)) pins = new Set(saved);
    } catch {
      // Pins still work for this visit when browser storage is unavailable.
      pins.clear();
    }
    const groups = new Map();
    for (const entry of entries) {
      for (const name of new Set(entry.tags)) {
        if (!groups.has(name)) groups.set(name, []);
        groups.get(name).push(entry);
      }
    }
    const max = Math.max(1, ...Array.from(groups.values(), group => group.length));
    const rows = [];
    const all = document.createElement('button');
    all.type = 'button';
    all.className = 'fura-resource-all';
    all.innerHTML = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 3h5v5H3zM12 3h5v5h-5zM3 12h5v5H3zM12 12h5v5h-5z"/></svg>All operations';
    const total = document.createElement('span');
    total.textContent = entries.length;
    all.append(total);
    all.addEventListener('click', () => {
      find.value = '';
      filter();
      activate('');
    });
    rail.append(toolbar, all, status, list);

    function filter() {
      const terms = find.value.toLowerCase().trim().split(/[\s_-]+/);
      let previous;
      let matches = 0;
      for (const row of rows) {
        row.node.hidden = !terms.every(term => row.name.toLowerCase().includes(term));
        if (row.node.hidden) continue;
        const group = pins.has(row.name) ? '★' : sort.getAttribute('aria-pressed') === 'true'
          ? '' : Array.from(row.name)[0].toUpperCase();
        row.node.dataset.letter = previous !== group ? group : '';
        row.node.toggleAttribute('data-break', previous !== undefined && previous !== group);
        previous = group;
        matches++;
      }
      status.textContent = matches ? '' : 'No matching resources';
    }
    function order() {
      const bySize = sort.getAttribute('aria-pressed') === 'true';
      rows.sort((a, b) => Number(pins.has(b.name)) - Number(pins.has(a.name)) ||
        (bySize && b.count - a.count) || a.name.localeCompare(b.name));
      list.replaceChildren(...rows.map(row => row.node));
      filter();
    }
    for (const [name, group] of groups) {
      const node = document.createElement('div');
      const choose = document.createElement('button');
      choose.type = 'button';
      choose.value = name;
      choose.title = name;
      const label = document.createElement('span');
      label.textContent = name.replace(/[-_]+/g, ' ');
      const count = document.createElement('span');
      count.textContent = group.length;
      const bar = document.createElement('meter');
      bar.max = max;
      bar.value = group.length;
      bar.setAttribute('aria-hidden', 'true');
      choose.append(label, bar, count);
      choose.addEventListener('click', () => activate(name));
      const pin = document.createElement('button');
      pin.type = 'button';
      pin.className = 'fura-pin';
      pin.title = 'Pin ' + name;
      pin.setAttribute('aria-label', pin.title);
      pin.setAttribute('aria-pressed', String(pins.has(name)));
      pin.innerHTML = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m10 2 2.4 5 5.4.8-3.9 3.8.9 5.4-4.8-2.6L5.2 17l.9-5.4-3.9-3.8 5.4-.8Z"/></svg>';
      pin.addEventListener('click', () => {
        if (pins.has(name)) pins.delete(name);
        else pins.add(name);
        pin.setAttribute('aria-pressed', String(pins.has(name)));
        try { sessionStorage.setItem(key, JSON.stringify([...pins])); }
        catch { pin.title = 'Pin ' + name + ' for this page'; }
        order();
        pin.focus({preventScroll: true});
        node.scrollIntoView({block: 'nearest'});
      });
      node.append(choose, pin);
      rows.push({name, node, choose, bar, amount: count, count: group.length});
    }
    order();
    sort.addEventListener('click', () => {
      sort.setAttribute('aria-pressed', String(sort.getAttribute('aria-pressed') !== 'true'));
      order();
      list.scrollTop = 0;
    });
    find.addEventListener('input', filter);
    rail.addEventListener('keydown', event => {
      if (event.isComposing) return;
      const buttons = rows.filter(row => !row.node.hidden && !row.choose.disabled).map(row => row.choose);
      if (event.key === 'Enter' && event.target === find && buttons.length) {
        event.preventDefault();
        buttons[0].click();
      }
      if (!['ArrowUp', 'ArrowDown'].includes(event.key)) return;
      const i = buttons.indexOf(event.target);
      if (i < 0 && event.target !== find) return;
      event.preventDefault();
      (buttons[i + (event.key === 'ArrowUp' ? -1 : 1)] || find).focus();
    });
    return function sync(reveal, matches) {
      if (matches) {
        const counts = new Map();
        for (const entry of matches) {
          for (const name of new Set(entry.tags)) counts.set(name, (counts.get(name) || 0) + 1);
        }
        total.textContent = matches.length;
        const largest = Math.max(1, ...counts.values());
        for (const row of rows) {
          row.count = counts.get(row.name) || 0;
          row.amount.textContent = row.count;
          row.bar.max = largest;
          row.bar.value = row.count;
          row.choose.disabled = !row.count && row.name !== tag.value;
        }
        if (sort.getAttribute('aria-pressed') === 'true') order();
      }
      all.setAttribute('aria-pressed', String(!tag.value));
      for (const row of rows) {
        const current = row.name === tag.value;
        row.choose.setAttribute('aria-pressed', String(current));
        if (current && reveal) requestAnimationFrame(() => {
          list.scrollTop += row.node.getBoundingClientRect().top - list.getBoundingClientRect().top - list.clientHeight / 3;
        });
      }
    };
  }

  function referenceFilter(title, placeholder, entries, directory, inspect) {
    const nav = document.createElement(directory ? 'div' : 'nav');
    nav.className = 'fura-jump';
    nav.setAttribute('aria-label', title);
    if (directory) nav.setAttribute('role', 'search');
    const label = document.createElement('label');
    const caption = document.createElement('span');
    caption.textContent = title;
    label.append(caption);
    const search = document.createElement('input');
    search.type = 'search';
    search.placeholder = placeholder;
    search.spellcheck = false;
    search.autocomplete = 'off';
    const count = document.createElement('span');
    count.setAttribute('role', 'status');
    const links = document.createElement('div');
    let first;
    let visible;
    let cursor;
    const verbs = new Set();
    const methods = new Set(entries.map(entry => entry.method).filter(Boolean));
    const tags = new Map();
    const tag = document.createElement('select');
    const pageSize = inspect && entries.length > 32 ? 12 : entries.length;
    const paged = pageSize < entries.length;
    let shown = entries;
    let pageStart = 0;
    const pager = document.createElement('div');
    const previous = document.createElement('button');
    const next = document.createElement('button');
    const reset = document.createElement('button');
    const range = document.createElement('span');
    let resources;
    function showPage(position) {
      pageStart = Math.floor(position / pageSize) * pageSize;
      const batch = visible.slice(pageStart, pageStart + pageSize);
      const retained = new Set(batch);
      // Touch only rows that enter or leave this window. The full list
      // remains in the document for history, printing and non-JS clients.
      for (const item of shown) {
        if (!retained.has(item)) item.link.parentElement.hidden = true;
      }
      for (const item of batch) {
        item.link.parentElement.hidden = false;
        if (inspect && !item.highlighted) {
          const path = item.link.querySelector('code');
          highlightPath(path, path.textContent);
          item.highlighted = true;
        }
      }
      shown = batch;
      if (paged) {
        previous.disabled = pageStart === 0;
        next.disabled = pageStart + pageSize >= visible.length;
        previous.hidden = next.hidden = range.hidden = visible.length <= pageSize;
        range.textContent = (pageStart + 1) + '–' + (pageStart + batch.length) + ' of ' + visible.length;
        reset.hidden = !(verbs.size || tag.value || search.value);
        pager.hidden = next.hidden && reset.hidden;
      }
    }
    function select(position) {
      cursor = position;
      first = visible[position]?.link;
      if (inspect) inspect(visible[position]);
    }
    if (inspect) {
      for (const entry of entries) {
        entry.tags = entry.preview.tags || [];
        entry.text += ' ' + entry.tags.join(' ').toLowerCase();
        for (const label of entry.tags) tags.set(label, (tags.get(label) || 0) + 1);
      }
    }
    function filter() {
      const words = search.value.trim().toLowerCase().split(/\s+/);
      const found = entries.filter(entry => words.every(word => entry.text.includes(word)));
      const scoped = tag.value ? found.filter(entry => entry.tags.includes(tag.value)) : found;
      if (paged) {
        for (const button of nav.querySelectorAll('.fura-methods [data-method]')) {
          const verb = button.dataset.method;
          const size = verb ? scoped.filter(entry => entry.method === verb).length : scoped.length;
          button.dataset.count = size;
          button.disabled = !!verb && !size && !verbs.has(verb);
          button.setAttribute('aria-description', size + ' matching operations');
        }
      }
      const acceptsVerb = entry => !verbs.size || verbs.has(entry.method);
      const matches = scoped.filter(acceptsVerb);
      visible = matches;
      if (directory) showPage(0);
      select(0);
      resources?.(false, verbs.size ? found.filter(acceptsVerb) : found);
      count.textContent = first ? matches.length + ' of ' + entries.length : 'No matches';
      if (!directory) links.replaceChildren(...matches.map(entry => entry.link));
    }
    search.addEventListener('input', filter);
    if (inspect) search.addEventListener('focus', () => {
      const index = visible.findIndex(entry => entry.button.getAttribute('aria-pressed') === 'true');
      if (index !== -1) {
        cursor = index;
        first = visible[index].link;
      }
    });
    search.addEventListener('keydown', event => {
      if (event.isComposing || !first) return;
      if (inspect && ['ArrowUp', 'ArrowDown'].includes(event.key)) {
        event.preventDefault();
        const position = (cursor + (event.key === 'ArrowDown' ? 1 : -1) + visible.length) % visible.length;
        if (position < pageStart || position >= pageStart + pageSize) showPage(position);
        select(position);
        first.scrollIntoView({block: 'nearest'});
        count.textContent = (cursor + 1) + ' of ' + visible.length + ' · ' + first.querySelector('small').textContent;
      }
      if (event.key === 'Enter') {
        event.preventDefault();
        first.click();
      }
    });
    label.append(search);
    nav.append(label, count);
    if (methods.size > 1 || tags.size > 1) {
      const choices = document.createElement('div');
      choices.className = 'fura-methods';
      choices.setAttribute('role', 'group');
      choices.setAttribute('aria-label', 'HTTP method');
      for (const verb of methods.size > 1 ? ['', ...methods] : []) {
        const button = document.createElement('button');
        button.type = 'button';
        button.dataset.method = verb;
        button.textContent = verb || (paged ? 'All' : 'All methods');
        if (!verb) button.setAttribute('aria-label', 'All methods');
        button.setAttribute('aria-pressed', String(!verb));
        button.addEventListener('click', () => {
          if (!verb || !paged) verbs.clear();
          if (verb) {
            if (verbs.has(verb)) verbs.delete(verb);
            else verbs.add(verb);
          }
          for (const item of choices.querySelectorAll('button')) {
            item.setAttribute('aria-pressed', String(item.dataset.method ? verbs.has(item.dataset.method) : !verbs.size));
          }
          filter();
        });
        choices.append(button);
      }
      if (tags.size > 1) {
        tag.setAttribute('aria-label', 'Filter by tag');
        tag.append(new Option('All tags', ''));
        for (const label of Array.from(tags.keys()).sort()) tag.append(new Option(label, label));
        tag.addEventListener('change', () => { filter(); resources?.(true); });
        choices.append(tag);
        choices.setAttribute('aria-label', 'Operation filters');
      }
      nav.append(choices);
    }
    if (inspect) {
      const keys = document.createElement('small');
      keys.textContent = '↑ ↓ Preview · Enter Open';
      nav.append(keys);
    }
    if (paged) {
      pager.className = 'fura-operation-pages';
      previous.type = next.type = reset.type = 'button';
      for (const [button, action] of [[previous, 'Previous'], [next, 'Next'], [reset, 'Reset']]) {
        button.dataset.action = action.toLowerCase();
        const text = document.createElement('span');
        text.textContent = button.title = action;
        button.append(text);
        button.setAttribute('aria-label', action);
      }
      function move(position) {
        showPage(position);
        select(position);
        first.focus({preventScroll: true});
        nav.scrollIntoView({block: 'nearest'});
      }
      previous.addEventListener('click', () => move(pageStart - pageSize));
      next.addEventListener('click', () => move(pageStart + pageSize));
      reset.addEventListener('click', () => {
        tag.value = search.value = '';
        verbs.clear();
        for (const button of nav.querySelectorAll('[data-method]')) {
          button.setAttribute('aria-pressed', String(!button.dataset.method));
        }
        filter();
        search.focus();
      });
      pager.append(range, reset, previous, next);
      nav.append(pager);
      const layout = entries[0].link.closest('.chirp-theme-docs-layout');
      const guide = layout?.querySelector('#docs-sidebar .docs-field-guide');
      layout?.querySelector('.fura-resources')?.remove();
      if (guide && tags.size > 1) {
        resources = resourceRail(guide, tag, entries, name => {
          tag.value = name;
          filter();
          document.querySelector('.docs-sidebar-toggle[aria-expanded=true]')?.click();
          nav.scrollIntoView({block: 'nearest'});
        });
      }
    }
    if (!directory) nav.append(links);
    // Back returns to the exact filtered result, without adding a history entry
    // per keystroke. No request values, credentials or server settings are saved.
    const saved = paged && history.state?.furaDirectory;
    const resume = saved?.path === location.pathname &&
      entries.some(entry => entry.link.href === saved.href);
    if (resume) {
      search.value = saved.query;
      if (tags.has(saved.tag)) tag.value = saved.tag;
      for (const verb of Array.isArray(saved.verbs) ? saved.verbs : [saved.method]) {
        if (methods.has(verb)) verbs.add(verb);
      }
      for (const button of nav.querySelectorAll('[data-method]')) {
        button.setAttribute('aria-pressed', String(button.dataset.method ? verbs.has(button.dataset.method) : !verbs.size));
      }
    }
    filter();
    if (paged) {
      const content = entries[0].link.closest('.fura-api-reference__index');
      content.addEventListener('click', event => {
        const link = event.target.closest('a[href]');
        if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        const state = {path: location.pathname, href: link.href, verbs: [...verbs], tag: tag.value, query: search.value};
        directoryStates.set(link, state);
        history.replaceState({...history.state, furaDirectory: state}, '');
      }, true);
      if (resume) {
        const position = visible.findIndex(entry => entry.link.href === saved.href);
        if (position >= 0) {
          showPage(position);
          select(position);
        }
        resources?.(true);
      }
    }
    return nav;
  }

  function referenceIndex(content) {
    if (content.closest('[data-reference-layout="python"]')) return;
    if (initializedReferences.has(content)) return;
    const commands = content.querySelector(':scope > h2#cli-commands-and-options');
    const python = content.hasAttribute('data-autodoc');
    const layout = content.closest('.chirp-theme-docs-layout');
    const title = layout?.querySelector('[data-fura-part="article-title"], .fura-hero__title');
    const endpoints = content.querySelector(':scope > ul.fura-endpoints');
    const directory = endpoints || (python && content.querySelector(':scope > #modules ~ ul'));
    const module = python && !directory && (content.querySelector(':scope > h1 code') || title);
    if (!commands && !module && !directory) return;
    initializedReferences.add(content);
    // HTMX history restores serialized controls without their listeners.
    content.querySelector(':scope > .fura-jump')?.remove();
    if (directory) {
      const entries = Array.from(directory.querySelectorAll(':scope > li > a'), link => ({
        link, text: link.textContent.toLowerCase(),
        method: endpoints && link.querySelector('.fura-verb')?.dataset.method,
        preview: JSON.parse(link.parentElement.dataset.operationPreview || 'null'),
      }));
      if (entries.length) {
        directory.classList.add('fura-directory');
        directory.before(referenceFilter(
          endpoints ? 'Filter operations' : 'Filter modules',
          endpoints ? 'Method, path or name' : 'Find a module',
          entries, true, endpoints && entries.every(entry => entry.preview)
            ? operationInspector(endpoints, entries) : undefined
        ));
      }
      return;
    }

    const entries = [];
    const prefix = module ? module.textContent + '.' : '';
    const start = commands || (module === title ? null : module.parentElement);
    const first = start ? start.nextElementSibling : content.firstElementChild;
    if (module) {
      if (title?.textContent.trim() === module.textContent) {
        // Break long module paths at dots without changing their copyable text.
        title.replaceChildren(...module.textContent.split('.').flatMap((part, index) =>
          index ? ['.', document.createElement('wbr'), part] : [part]
        ));
      }
      const summary = layout?.querySelector('.fura-hero__subtitle');
      const intro = first;
      if (summary && intro?.matches('p') && intro.textContent.trim() === summary.textContent.trim()) {
        intro.classList.add('fura-module-repeat');
      }
      // Avoid repeating the same module path for every entry in the narrow outline.
      for (const link of layout?.querySelectorAll('.toc-link') || []) {
        const text = link.querySelector('.chirp-theme-doc-toc__label') || link;
        const name = text.textContent.trim();
        if (name.startsWith(prefix)) {
          link.title = name;
          text.textContent = name.slice(prefix.length);
        }
      }
    }
    for (let heading = first; heading; heading = heading.nextElementSibling) {
      if (commands && heading.matches('h2')) break;
      if (!heading.matches(commands ? 'h3[id]' : 'h2[id],h3[id],h4[id]')) continue;
      const code = heading.querySelector(':scope > code');
      const name = code?.textContent;
      if (!name || !name.startsWith(prefix)) continue;
      const label = name.slice(prefix.length);
      if (module) {
        const namespace = document.createElement('span');
        namespace.className = 'fura-namespace';
        namespace.textContent = prefix;
        code.replaceChildren(namespace, label);
      }
      const terms = [name];
      if (commands) {
        const next = heading.nextElementSibling;
        const table = next?.matches('p') ? next.nextElementSibling : next;
        if (table?.matches('table')) {
          for (const row of table.querySelectorAll('tbody tr')) {
            terms.push(row.cells[0]?.textContent || '');
          }
        }
      }
      const link = document.createElement('a');
      link.href = '#' + heading.id;
      link.textContent = label;
      entries.push({link, text: terms.join(' ').toLowerCase()});
    }
    if (!entries.length) return;
    if (commands) {
      const note = commands.previousElementSibling;
      if (note?.matches('p') && note.querySelector('code')?.textContent.includes('fura docs-reference')) {
        const details = document.createElement('details');
        const summary = document.createElement('summary');
        summary.textContent = 'How this reference is generated';
        note.replaceWith(details);
        details.append(summary, note);
      }
      for (const table of content.querySelectorAll(':scope > table')) {
        const headers = table.tHead?.rows[0]?.cells;
        if (!headers || !['Argument or option', 'Field', 'Variable'].includes(headers[0]?.textContent.trim())) continue;
        table.classList.add('fura-options');
        for (const row of table.querySelectorAll('tbody tr')) {
          for (let i = 1; i < row.cells.length && i < headers.length; i++) {
            const cell = row.cells[i];
            if (cell.textContent === '—' || cell.textContent === '==SUPPRESS==') {
              cell.classList.add('fura-unset');
            } else if (headers[i].textContent !== 'Purpose') {
              cell.dataset.field = headers[i].textContent;
            }
          }
        }
      }
    }
    const filter = referenceFilter(
      commands ? 'Commands' : 'Python members',
      commands ? 'Find a command or flag' : 'Find a member',
      entries, false
    );
    if (start) start.after(filter);
    else content.prepend(filter);
  }

  register('reference', {
    enhance: function (root) {
      root.querySelectorAll('.docs-content').forEach(referenceIndex);
    },
  });

  // Serialized history restores the DOM without its listeners. Rebuild fields
  // on a restored panel, but never rebind a panel that survived a partial swap.
  const requestPanels = new WeakSet();

  // A boosted guide link keeps the document alive. Transfer only public GET
  // query fields, in memory, to the next matching editor. No URL or storage.
  let pendingExplorer;
  function cancelExplorer() {
    clearTimeout(pendingExplorer?.timer);
    pendingExplorer = undefined;
  }
  document.addEventListener('click', cancelExplorer, true);
  window.addEventListener('pagehide', cancelExplorer);
  window.addEventListener('popstate', cancelExplorer);

  function takeExplorer(panel) {
    const next = pendingExplorer;
    if (!next || panel.id !== 'api-runtime') return;
    cancelExplorer();
    const {nodeId, operationId, method, path, playgroundUrl} = panel.dataset;
    if (nodeId === next.nodeId && operationId === next.operationId && method === 'GET' &&
        path === next.path && playgroundUrl === next.playgroundUrl) return next;
  }

  // Format direct examples from public request fields. Never include a
  // gateway access token, sandbox session, or private proxy configuration.
  // Local settings are snippet inputs only. Live requests have separate,
  // operator-approved header fields and never accept a destination or secret.
  function httpSettings(root, server) {
    if (!root) return;
    const local = root.querySelector('[data-http-local]');
    const live = root.querySelector('[data-http-live]');
    const url = local.querySelector('[type=url]');
    const scheme = local.querySelector('select');
    const cookie = local.querySelector('[data-cookie]');
    const key = local.querySelector('[data-key-name]');
    const env = local.querySelector('[data-env]');
    const rows = local.querySelector('[data-http-rows]');
    const [header,query] = local.querySelectorAll('button');
    const alert = root.querySelector('[role=alert]');
    const summary = root.querySelector('summary span');
    const labels = {bearer:'API_TOKEN',basic:'API_USER · API_PASSWORD',api_key:'API_KEY',
      oauth2:'ACCESS_TOKEN',cookie:'API_COOKIE'};
    const credential = /authoriz|token|api[-_]?key|cookie|secret|password|signature/i;
    const safeName = name => /^[a-z][\w.-]{0,63}$/i.test(name) &&
      !/^(host|connection|transfer-encoding|content-length|content-type|__proto__|authorization|cookie)$/i.test(name);
    const notify = () => root.dispatchEvent(new Event('input',{bubbles:true}));
    const input = (label,value) => {
      const field = document.createElement('input');
      field.setAttribute('aria-label',label);
      field.autocomplete = 'off';
      field.spellcheck = false;
      field.maxLength = 512;
      field.value = value;
      return field;
    };
    function add(kind, name='', value='', enabled=true) {
      const row = document.createElement('div');
      row.dataset.kind = kind;
      const toggle = input('Include ' + kind,'');
      toggle.type = 'checkbox';
      toggle.checked = enabled;
      const key = input(kind + ' name',name);
      key.placeholder = kind;
      const entry = input(kind + ' value',value);
      entry.placeholder = 'Value';
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.textContent = '×';
      remove.setAttribute('aria-label','Remove ' + kind);
      remove.onclick = () => {
        row.remove();
        notify();
        (kind === 'Header' ? header : query).focus();
      };
      const type = document.createElement('span');
      type.textContent = kind;
      type.title = kind;
      const include = document.createElement('label');
      include.append(toggle);
      row.append(include,key,entry,remove,type);
      rows.append(row);
      return key;
    }
    header.onclick = () => add('Header').focus();
    query.onclick = () => add('Query').focus();
    let upstream = {};
    function configure(data) {
      upstream = {auth:data.live_auth || '',cookie:data.cookie_name,key:'X-API-Key'};
      live.replaceChildren();
      if (upstream.auth && !data.oauth) {
        const info = document.createElement('small');
        info.dataset.env = '';
        info.textContent = 'Server credential · ' + (data.cookie_name || (data.live_auth === 'api_key' ? 'X-API-Key' : 'Authorization'));
        live.append(info);
      }
      for (const name of data.headers || []) {
        const label = document.createElement('label');
        label.append(name,input(name,''));
        live.append(label);
      }
    }
    function read(mode,language) {
      const result = {headers:new Map(),query:[]};
      local.hidden = mode !== 'local';
      live.hidden = mode !== 'live';
      root.hidden = local.hidden && (live.hidden || !live.children.length);
      alert.hidden = true;
      if (root.hidden) return result;
      let error = '';
      function check(field, valid, message) {
        field.setAttribute('aria-invalid',String(!valid));
        if (!valid && !error) error = message;
        return valid;
      }
      const validValue = field => check(field,/^[ -~]{1,512}$/.test(field.value),'Use printable ASCII in HTTP headers.');
      if (mode === 'live') {
        Object.assign(result,upstream);
        for (const field of live.querySelectorAll('input')) {
          if (field.value && validValue(field)) result.headers.set(field.getAttribute('aria-label'),field.value);
        }
      } else {
        url.placeholder = server?.value || 'https://api.example.com';
        const raw = url.value.trim();
        let base;
        try { base = new URL(raw); } catch { base = null; }
        if (check(url,!raw || (/^https:\/\//i.test(raw) && base?.protocol === 'https:' && !base.username && !base.password && !/[?#]/.test(raw)),
          'Use an HTTPS base URL without credentials, query or fragment.') && raw) result.base = base.href;
        result.auth = scheme.value;
        const connect = root.querySelector('[data-connect]');
        if (connect) connect.hidden = result.auth !== 'oauth2';
        cookie.parentElement.hidden = result.auth !== 'cookie';
        key.parentElement.hidden = result.auth !== 'api_key';
        if (result.auth === 'cookie' && check(cookie,/^[\w.-]{1,64}$/.test(cookie.value),'Enter a cookie name.')) result.cookie = cookie.value;
        if (result.auth === 'api_key' && check(key,safeName(key.value),'Enter a valid API key header name.')) result.key = key.value;
        env.hidden = !result.auth;
        if (result.auth) env.textContent = (language === 'js' ? 'Node.js · ' : 'Environment · ') + labels[result.auth];
        const used = new Set(result.key ? [result.key.toLowerCase()] : []);
        for (const row of rows.children) {
          const [toggle,name,field] = row.querySelectorAll('input');
          const include = toggle.checked && !!(name.value || field.value);
          const param = row.dataset.kind === 'Query';
          const normalized = name.value.toLowerCase();
          const safe = param ? /^[\w.-]+$/.test(name.value) : safeName(name.value) && !used.has(normalized);
          const valid = check(name,!include || (safe && !credential.test(name.value)),
            credential.test(name.value) ? 'Use Authentication for credentials.' : 'Check the name or remove duplicate headers.');
          field.removeAttribute('aria-invalid');
          if (!include || !valid) continue;
          if (param) result.query.push([name.value,field.value]);
          else if (validValue(field)) {
            used.add(normalized);
            result.headers.set(name.value,field.value);
          }
        }
      }
      const auth = Array.from(scheme.options).find(o => o.value === result.auth)?.text;
      summary.textContent = [auth && (mode === 'live' ? 'Server · ' : '') + auth,
        result.headers.size ? result.headers.size + (result.headers.size === 1 ? ' header' : ' headers') : '',
        result.query.length ? '+' + result.query.length + ' query' : ''].filter(Boolean).join(' · ');
      if (error) {
        alert.textContent = error;
        alert.hidden = false;
        result.error = error;
        summary.textContent = 'Check settings';
      }
      return result;
    }
    const controls = [url,scheme,cookie,key];
    function snapshot() {
      return {settings:controls.map(field => field.value),rows:Array.from(rows.children,row => {
        const [toggle,key,field] = row.querySelectorAll('input');
        return [row.dataset.kind,key.value,field.value,toggle.checked];
      })};
    }
    function restore(saved) {
      controls.forEach((field,i) => field.value = saved?.settings[i] ?? field.defaultValue ?? '');
      rows.replaceChildren();
      for (const row of saved?.rows || []) add(...row);
    }
    return {read,configure,snapshot,restore};
  }

  function requestExample(language, method, url, body, config) {
    const quote = JSON.stringify;
    const relative = url.startsWith('/');
    const {auth, key, cookie, error} = config || {};
    const headers = new Map(config?.headers);
    if (error) return error;
    if (body) headers.set('Content-Type','application/json');
    const name = auth === 'cookie' ? 'Cookie' : auth === 'api_key' ? key : 'Authorization';
    const prefix = auth === 'cookie' ? cookie + '=' : auth === 'api_key' ? '' : 'Bearer ';
    const variable = {cookie:'API_COOKIE',api_key:'API_KEY',bearer:'API_TOKEN',oauth2:'ACCESS_TOKEN'}[auth];
    const pairs = Array.from(headers,([k,v]) => quote(k) + ': ' + quote(v));
    if (language === 'python') {
      const imports = relative || auth ? 'import os\n' : '';
      const args = [quote(method), (relative ? 'os.environ["API_BASE_URL"] + ' : '') + quote(url)];
      if (auth === 'basic') args.push('auth=(os.environ["API_USER"], os.environ["API_PASSWORD"])');
      else if (variable) pairs.push(quote(name) + ': ' + (prefix ? quote(prefix) + ' + ' : '') + 'os.environ[' + quote(variable) + ']');
      if (pairs.length) args.push('headers={\n        ' + pairs.join(',\n        ') + ',\n    }');
      if (body) args.push('data=' + quote(body) + '.encode("utf-8")');
      return imports + 'import requests\n\nresponse = requests.request(\n    ' + args.join(',\n    ') + ',\n)\nprint(response.text)';
    }
    if (language === 'js') {
      const options = ['method: ' + quote(method)];
      if (auth === 'basic') pairs.push('"Authorization": "Basic " + Buffer.from(process.env.API_USER + ":" + process.env.API_PASSWORD).toString("base64")');
      else if (variable) pairs.push(quote(name) + ': ' + (prefix ? quote(prefix) + ' + ' : '') + 'process.env.' + variable);
      if (pairs.length) options.push('headers: {\n    ' + pairs.join(',\n    ') + ',\n  }');
      if (body) options.push('body: ' + quote(body));
      return 'const response = await fetch(' + (relative && auth ? 'process.env.API_BASE_URL + ' : '') + quote(url) +
        ', {\n  ' + options.join(',\n  ') + '\n});\nconsole.log(await response.text());';
    }
    const shell = value => "'" + value.replaceAll("'", "'\\''") + "'";
    const base = relative ? '"$API_BASE_URL"' : '';
    const args = ['curl --request ' + shell(method), '--url ' + base + shell(url)];
    if (auth === 'basic') args.push('--user "$API_USER:$API_PASSWORD"');
    else if (variable) args.push('--header "' + name + ': ' + prefix + '$' + variable + '"');
    for (const [k,v] of headers) args.push('--header ' + shell(k + ': ' + v));
    if (body) args.push('--data-raw ' + shell(body));
    return args.join(' \\\n  ');
  }


  // Highlight short examples using text nodes. Full payloads can be large.
  function paintExample(block, text) {
    if (text.length >= 8192) {
      block.textContent = text;
      return;
    }
    block.replaceChildren();
    let start = 0;
    for (const match of text.matchAll(/"[^"\\]*(?:\\.[^"\\]*)*"|^(?:curl|import|const)|--[a-z-]+/gm)) {
      const end = match.index + match[0].length;
      const token = document.createElement('span');
      token.className = text[end] === ':' || !match[0].startsWith('"') ? 'api-key' : 'api-value';
      token.textContent = match[0];
      block.append(text.slice(start, match.index), token);
      start = end;
    }
    block.append(text.slice(start));
  }

  // Dynamic responses stay in the tab. Mirror Rosettes' JSON classes using
  // text nodes, without treating any returned data as HTML.
  function paintJSON(block, text) {
    const fragment = document.createDocumentFragment();
    const tokens = /"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:e[+-]?\d+)?|true|false|null/gi;
    let start = 0, count = 0;
    for (const match of text.matchAll(tokens)) {
      if (++count > 16000) break;
      const value = match[0];
      const end = match.index + value.length;
      const span = document.createElement('span');
      const type = value.startsWith('"') ? (/^\s*:/.test(text.slice(end,end+32)) ? 'attribute' : 'string') :
        value === 'null' ? 'constant' : /^(true|false)$/.test(value) ? 'boolean' : 'number';
      span.className = 'syntax-' + type;
      span.textContent = value;
      fragment.append(text.slice(start,match.index),span);
      start = end;
    }
    fragment.append(text.slice(start));
    block.replaceChildren(fragment);
  }


  // Only fixed paths belong here. All labels, including API content, stay text.
  function iconButton(button, label, path) {
    if (hintTool === button) hideReaderHint();
    button.setAttribute('aria-label', label);
    button.title = label;
    button.dataset.icon = '';
    button.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24" width="16" height="16" stroke="currentColor" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="' + path + '"/></svg>';
  }

  function apiCopy(button, read, asIcon = false) {
    if (asIcon || button.matches('[data-api-copy]:not([data-api-copy=id]), .fura-api-reference__source > h1 button') ||
        ['Copy output', 'Copy path', 'Copy URL'].includes(button.textContent)) {
      iconButton(button, button.getAttribute('aria-label') || button.textContent,
        'M9 9h12v12H9z M5 15H3V3h12v2');
      button.addEventListener('click', async () => {
        let success = true;
        try { await copyToClipboard(read()); } catch { success = false; }
        if (!button.isConnected) return;
        hideReaderHint();
        placeHint(button, success ? 'Copied' : 'Copy failed. Try again.', true);
      });
      return;
    }
    const label = button.textContent;
    let timer;
    button.addEventListener('click', async () => {
      clearTimeout(timer);
      try {
        await copyToClipboard(read());
        button.textContent = 'Copied';
      } catch {
        button.textContent = 'Retry';
      }
      timer = setTimeout(() => { button.textContent = label; }, 1800);
    });
  }

  function operationList(layout) {
    const list = layout?.querySelector('.fura-api-links');
    if (!list) return;
    const sidebar = layout.querySelector('#docs-sidebar .chirp-theme-doc-catalog__secondary');
    const guide = sidebar?.querySelector('.docs-field-guide');
    if (guide) {
      guide.after(list);
      list.open = true;
    }
    const search = list.querySelector('input');
    if (!search) return;
    const items = Array.from(list.querySelectorAll('li[data-operation]'));
    const all = list.querySelector('.fura-all-operations');
    if (all) {
      list.querySelector('summary').after(all);
      const total = list.querySelector('summary span') || document.createElement('span');
      total.textContent = items.length;
      list.querySelector('summary').append(total);
    }
    const groups = new Map();
    for (const item of items) {
      const route = item.querySelector('code').textContent;
      const parts = route.split('/').filter(part => part && !part.startsWith('{'));
      const group = all && items.length > 12 && parts.length
        ? parts.slice(0, 2).join(' › ') : item.dataset.group || 'Other';
      if (!groups.has(group)) groups.set(group, []);
      groups.get(group).push(item);
    }
    if (groups.size > 1 && (!all || groups.size < items.length / 2)) {
      list.querySelectorAll('.fura-api-links__group').forEach(heading => heading.remove());
      const ul = list.querySelector('ul');
      for (const [group, members] of groups) {
        const label = document.createElement('li');
        label.className = 'fura-api-links__group';
        label.textContent = group;
        ul.append(label, ...members);
      }
    }
    const status = list.querySelector('[role="status"]');
    search.hidden = !!all && items.length < 7;
    const ul = list.querySelector('ul');
    const active = ul.querySelector('[aria-current=page]');
    const reveal = () => {
      if (!active?.isConnected || !ul.clientHeight) return;
      ul.scrollTop += active.getBoundingClientRect().top - ul.getBoundingClientRect().top - ul.clientHeight / 3;
    };
    requestAnimationFrame(reveal);
    list.addEventListener('toggle', () => { if (list.open && !search.value) reveal(); });
    search.addEventListener('input', () => {
      const words = search.value.toLowerCase().trim().split(/\s+/);
      for (const item of items) {
        const text = [item.dataset.operation, item.dataset.group, item.textContent].join(' ').toLowerCase();
        item.hidden = !words.every(word => text.includes(word));
      }
      for (const label of list.querySelectorAll('.fura-api-links__group')) {
        label.hidden = groups.get(label.textContent).every(item => item.hidden);
      }
      status.textContent = items.every(item => item.hidden) ? 'No matches' : '';
      if (!search.value) reveal();
      else ul.scrollTop = 0;
    });
    search.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.isComposing) list.querySelector('li[data-operation]:not([hidden]) a')?.click();
    });
  }

  // Filter documentation only. Keep the complete request and example intact.
  function fieldFilter(before, rows, title) {
    const bar = document.createElement('div');
    bar.className = 'fura-field-filter';
    const input = document.createElement('input');
    input.type = 'search';
    input.autocomplete = 'off';
    input.placeholder = title;
    input.setAttribute('aria-label', title);
    const status = document.createElement('span');
    status.setAttribute('role', 'status');
    bar.append(input, status);
    before.before(bar);
    const entries = rows.map(row => ({
      row, text: row.textContent.toLowerCase(),
      presets: row.nextElementSibling?.matches('.fura-query-presets') ? row.nextElementSibling : null
    }));
    function filter() {
      const terms = input.value.trim().toLowerCase().split(/\s+/);
      let total = 0;
      let matches = 0;
      for (const {row, text, presets} of entries) {
        row.hidden = !terms.every(term => text.includes(term));
        if (presets) presets.hidden = row.hidden;
        if (row.classList.contains('is-inactive')) continue;
        total++;
        if (!row.hidden) matches++;
      }
      status.textContent = matches ? matches + ' of ' + total : 'No matches';
    }
    input.addEventListener('input', event => {
      event.stopPropagation();
      filter();
    });
    input.addEventListener('change', event => event.stopPropagation());
    filter();
    return filter;
  }

  // Derive a read-only example from the documented shape, separate from gateway responses.
  function responseSchema(article, panel) {
    const fields = article.querySelector('.fura-response-fields');
    const example = panel.querySelector('[data-response-example]');
    if (!fields || !example) return;
    const groups = new Map();
    const samples = new Map(Array.from(panel.querySelectorAll('template[data-example-variant]'),
      item => [item.dataset.exampleVariant, item.content.querySelector('code')]));
    for (const row of fields.querySelectorAll(':scope > dl > [data-variant]')) {
      const label = row.dataset.variant;
      if (!groups.has(label)) groups.set(label, []);
      groups.get(label).push(row);
    }
    if (!groups.size) return;
    // The example and the tree are two views of the same sanitized field list.
    const schema = example.parentElement;
    schema.querySelector('[data-schema-tree]')?.remove();
    schema.querySelector('[data-schema-toggle]')?.remove();
    const tree = document.createElement('div');
    tree.dataset.schemaTree = '';
    tree.hidden = true;
    example.hidden = false;
    schema.querySelector('strong').textContent = 'Example response';
    schema.querySelector('small').hidden = false;
    example.after(tree);
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.dataset.schemaToggle = '';
    toggle.setAttribute('aria-pressed', 'false');
    toggle.textContent = 'Schema';
    const copy = schema.querySelector('[data-api-copy="schema"]');
    copy.hidden = false;
    copy.before(toggle);
    toggle.addEventListener('click', () => {
      tree.hidden = !tree.hidden;
      example.hidden = copy.hidden = !tree.hidden;
      toggle.setAttribute('aria-pressed', String(!tree.hidden));
      toggle.textContent = tree.hidden ? 'Schema' : 'JSON';
      schema.querySelector('strong').textContent = tree.hidden ? 'Example response' : 'Response schema';
      schema.querySelector('small').hidden = !tree.hidden;
    });
    function describe(row, parent) {
      const branch = document.createElement('div');
      const key = document.createElement('code');
      key.textContent = row.querySelector('dt code').textContent;
      const type = document.createElement('span');
      type.textContent = row.querySelector('dt small').textContent.trim();
      branch.append(key, type);
      const text = row.querySelector(':scope > dd:not(:has(details))');
      if (text) {
        const note = document.createElement('p');
        note.textContent = text.textContent;
        branch.append(note);
      }
      for (const child of row.querySelectorAll(':scope > dd > details > dl > div')) describe(child, branch);
      parent.append(branch);
    }
    fields.querySelector('.fura-response-switch')?.remove();
    fields.querySelector('.fura-field-filter')?.remove();
    let refresh;
    const controls = document.createElement('div');
    controls.className = 'fura-response-switch';
    controls.setAttribute('role', 'group');
    controls.setAttribute('aria-label', 'Response shape');
    function select(label) {
      const active = groups.get(label);
      for (const [name, rows] of groups) {
        for (const row of rows) row.classList.toggle('is-inactive', name !== label);
      }
      for (const button of controls.children) button.setAttribute('aria-pressed', String(button.value === label));
      refresh?.();
      panel.querySelector('[data-example-status]').textContent = active[0].dataset.code;
      tree.replaceChildren();
      for (const row of active) describe(row, tree);
      const code = samples.get(label)?.cloneNode(true);
      example.replaceChildren();
      if (code) {
        for (const token of code.querySelectorAll('.syntax-string')) {
          if (token.nextSibling?.textContent === ':') token.classList.add('syntax-attribute');
        }
        example.append(code);
      }
      example.scrollTop = 0;
    }
    if (groups.size > 1) {
      for (const label of groups.keys()) {
        const button = document.createElement('button');
        button.type = 'button';
        button.value = label;
        button.textContent = label.replace(/([a-z])([A-Z])/g, '$1 $2');
        button.addEventListener('click', () => select(label));
        controls.append(button);
      }
      fields.querySelector('dl').before(controls);
    }
    if (Array.from(groups.values()).some(rows => rows.length >= 10)) {
      refresh = fieldFilter(fields.querySelector('dl'), Array.from(groups.values()).flat(), 'Filter response fields');
    }
    select(groups.keys().next().value);
    apiCopy(panel.querySelector('[data-api-copy="schema"]'), () => example.textContent);
    example.parentElement.hidden = false;
    fields.classList.add('has-preview');
  }

  function setupRequestLayout(panel, article, rail) {
    const editor = panel.querySelector('.fura-request__editor');
    if (!article) {
      const code = rail.querySelector('.fura-request__example');
      if (!code.closest('details.fura-request-code')) {
        const details = document.createElement('details');
        details.className = 'fura-request-code';
        const label = document.createElement('summary');
        label.textContent = 'Show request code';
        details.append(label, code);
        rail.append(details);
      }
      return;
    }
    if (!panel.querySelector('.fura-request__primary')) {
      const section = panel.closest('.fura-api-reference__summary');
      const main = document.createElement('div');
      main.className = 'fura-request__primary';
      const source = article.querySelector('.fura-api-reference__source');
      // The exporter can list the same external links in the prose and
      // related resources. Preserve both deep links with one visible list.
      const external = source.querySelector('h2#external-docs');
      const related = article.querySelector('[aria-labelledby="api-related-docs"]');
      const links = external?.nextElementSibling;
      if (related && links?.matches('ul') && links.children.length &&
          Array.from(links.children).every(row => {
            const anchor = row.querySelector(':scope > a:only-child');
            return anchor && row.textContent.trim() === anchor.textContent.trim() &&
              Array.from(related.querySelectorAll('a[href]')).some(other =>
                other.href === anchor.href && other.textContent === anchor.textContent);
          })) {
        const alias = document.createElement('span');
        alias.id = external.id;
        related.prepend(alias);
        external.remove();
        links.remove();
      }
      const description = source.querySelector('#description');
      if (description && source.textContent.length > 580) {
        const more = document.createElement('details');
        more.className = 'fura-operation-notes';
        const summary = document.createElement('summary');
        summary.textContent = 'Usage notes';
        const intro = description.nextElementSibling;
        let item = intro?.matches('p') && intro.textContent.length <= 220 ? intro.nextElementSibling : intro;
        more.append(summary, description);
        while (item) {
          const next = item.nextElementSibling;
          more.append(item);
          item = next;
        }
        if (more.childElementCount > 2) {
          if (/\b(permissions?|scopes?|access tokens?)\b/i.test(more.textContent)) {
            summary.textContent = 'Access & usage notes';
            const scopes = new Set(Array.from(more.querySelectorAll('li code, p code'))
              .filter(code => /^(?:[\w.-]+:)+(?:read|write)$/.test(code.textContent))
              .map(code => code.textContent));
            for (const scope of scopes) {
              const chip = document.createElement('code');
              chip.textContent = scope;
              summary.append(' ', chip);
            }
          }
          more.open = !!location.hash && more.contains(document.getElementById(location.hash.slice(1)));
          source.append(more);
        } else source.prepend(description);
      }
      main.append(source, section.querySelector('#api-operation-summary'), editor);
      while (section.nextElementSibling) main.append(section.nextElementSibling);
      panel.prepend(main);
    }
    responseSchema(article, panel);
  }

  const readerScript = document.currentScript?.src;
  const projectVersion = document.currentScript?.dataset.projectPython;
  const pythonName = projectVersion ? 'CPython 3.14' : 'MicroPython';
  function engine(block) {
    const lang = block.querySelector('.code-language')?.textContent.trim().toLowerCase();
    if (!readerScript) return '';
    if (lang === 'python' || lang === 'py' ||
        (!lang && block.closest('[data-language=python]') &&
          block.querySelector('pre code')?.textContent.trimStart().startsWith('>>> '))) return 'python';
    if (lang === 'js' || lang === 'javascript') return 'javascript';
    if (lang === 'json') return 'json';
    return '';
  }

  // Published examples need a usable runtime. A reader can still edit any
  // snippet into a standalone program and run the draft in the same sandbox.
  function runnable(block, lang) {
    if (!lang || lang === 'json') return !!lang;
    const code = block.querySelector('pre code').textContent;
    if (lang === 'javascript') {
      return !/\b(?:window|document)\s*\.|\bfetch\s*\(/.test(code);
    }
    const kind = block.querySelector('.code-header-inline')?.dataset.pythonExample;
    if (kind) return kind === 'browser' || (kind === 'project' && !!projectVersion);
    // Plain fences and older exports lack the publisher's syntax check.
    if (code.trimStart().startsWith('>>> ')) return !!projectVersion;
    return !/^return\b/m.test(code) && /^print\s*\(/m.test(code) &&
      (!!projectVersion || !/^\s*(?:from|import)\s+/m.test(code));
  }

  // One disposable frame per attempt. Do not load the interpreter until Run.
  function runExample(language, code, done, progress) {
    const exampleAssets = new URL('../examples/', readerScript);
    const frame = document.createElement('iframe');
    frame.setAttribute('sandbox', 'allow-scripts');
    frame.hidden = true;
    frame.title = 'Example runtime';
    frame.referrerPolicy = 'no-referrer';
    const controller = new AbortController();
    const {port1, port2} = new MessageChannel();
    const project = language === 'python' && projectVersion;
    const timeout = setTimeout(() => finish('Runtime unavailable or timed out.', true), project ? 60000 : 12000);
    function dispose() {
      clearTimeout(timeout);
      controller.abort();
      port1.close();
      frame.remove();
    }
    function finish(text, failed) {
      if (controller.signal.aborted) return;
      dispose();
      done(text, failed);
    }
    port1.onmessage = ({data}) => finish(data.text, data.failed);
    frame.onload = async () => {
      try {
        const load = async file => {
          const response = await fetch(new URL(file, exampleAssets), {
            signal: controller.signal, credentials: 'omit', redirect: 'error', mode: 'same-origin',
          });
          if (!response.ok) throw new Error();
          return response.arrayBuffer();
        };
        if (project) {
          const manifest = JSON.parse(new TextDecoder().decode(await load('../python/runtime.json?v=' + project)));
          const names = ['pyodide.mjs','pyodide.asm.mjs','pyodide.asm.wasm','python_stdlib.zip','pyodide-lock.json','project.zip'];
          progress('Loading CPython ' + manifest.python + '…',manifest.packages.join(', '));
          const files = await Promise.all(names.map(name => load('../python/' + name + '?v=' + manifest.files[name])));
          if (controller.signal.aborted) return;
          progress('Starting CPython…',manifest.packages.join(', '));
          frame.contentWindow.postMessage({code, language:'cpython', files}, '*', [port2,...files]);
        } else {
          const assets = language === 'python' ?
            await Promise.all([load('micropython.mjs'), load('micropython.wasm')]) : [];
          if (!controller.signal.aborted) {
            frame.contentWindow.postMessage({code, language, module: assets[0], binary: assets[1]},
              '*', [port2, ...assets]);
          }
        }
      } catch { finish('Could not load the local example runtime.', true); }
    };
    frame.src = new URL('runner.html', exampleAssets);
    document.body.append(frame);
    return dispose;
  }

  function exampleConsole(dialog, head, read, inline) {
    const run = inline || document.createElement('button');
    run.type = 'button';
    run.dataset.run = '';
    run.setAttribute('aria-keyshortcuts', 'Control+Enter Meta+Enter');
    // Articles can contain hundreds of examples. Allocate a console only
    // when the reader explicitly runs one.
    let consolePane, status, output, copy;
    function mountOutput() {
      consolePane = document.createElement('section');
      consolePane.className = 'fura-console';
      consolePane.hidden = true;
      status = document.createElement('span');
      status.setAttribute('role', 'status');
      output = document.createElement('samp');
      output.tabIndex = 0;
      output.setAttribute('aria-label', 'Example output');
      copy = document.createElement('button');
      copy.type = 'button';
      copy.textContent = 'Copy output';
      apiCopy(copy, () => output.textContent);
      const bar = document.createElement('header');
      bar.append(status, copy);
      consolePane.append(bar, output);
      dialog.append(consolePane);
    }
    if (!inline) head.querySelector('button').before(run);
    const runLabel = (label, path) => iconButton(run, label, path);
    let cancel, lang, original;
    const updateRun = () => {
      run.hidden = !lang || (original != null && read() === original);
    };
    const reset = (next, blockedSource = original) => {
      original = blockedSource;
      if (consolePane) {
        consolePane.hidden = true;
        output.textContent = '';
      }
      cancel?.();
      cancel = null;
      lang = next;
      updateRun();
      run.toggleAttribute('data-validate', lang === 'json');
      if (lang === 'json') runLabel('Validate', 'M4 13l5 5L20 6');
      else runLabel('Run', 'M6 4l14 8-14 8z');
      run.title = (lang === 'python' ? 'Run in ' + pythonName : lang === 'json' ? 'Validate JSON' : 'Run JavaScript') + ' · ⌘/Ctrl + Enter';
    };
    run.onclick = () => {
      if (run.hidden) return;
      if (!consolePane) mountOutput();
      if (cancel) {
        reset(lang);
        consolePane.hidden = false;
        status.textContent = 'Stopped';
        return;
      }
      const source = read();
      const runtime = {python:pythonName, javascript:'JavaScript', json:'JSON'}[lang];
      run.removeAttribute('data-validate');
      runLabel('Stop', 'M5 5h14v14H5z');
      consolePane.hidden = false;
      consolePane.removeAttribute('data-error');
      copy.hidden = true;
      status.removeAttribute('title');
      status.textContent = runtime + ' · Running…';
      output.textContent = '';
      const start = performance.now();
      const complete = (text, failed) => {
        reset(lang);
        consolePane.hidden = false;
        consolePane.toggleAttribute('data-error', failed);
        copy.hidden = !text;
        status.textContent = runtime + (failed ? ' · Error' : ' · Done') +
          ' · ' + Math.round(performance.now() - start) + ' ms';
        output.textContent = text || (lang === 'python' ? 'No output. Use print() to show a value.' : 'No output');
        if (failed) {
          if (lang === 'javascript' && /failed to fetch|networkerror/i.test(text)) status.textContent += ' · Network disabled';
          if (lang === 'python' && /ImportError|ModuleNotFoundError/.test(text)) status.textContent += ' · Check installed packages';
          if (lang === 'python' && /SyntaxError: 'return' outside function/.test(text)) {
            output.textContent += '\nPut return inside a function and print its result, or use print("Hello") directly.';
          }
        }
        output.scrollTop = 0;
      };
      if (new TextEncoder().encode(source).length > 65536) complete('Shorten the example to 64 KiB.', true);
      else cancel = runExample(lang, source, complete, (message,packages) => {
        status.textContent = message;
        status.title = packages;
      });
    };
    dialog.addEventListener('keydown', event => {
      if (!run.hidden && (event.ctrlKey || event.metaKey) && event.key === 'Enter') {
        event.preventDefault();
        if (!event.repeat) run.click();
      }
    });
    dialog.addEventListener('input', e => {
      if (!e.target.matches('textarea')) return;
      if (consolePane && !consolePane.hidden) reset(lang);
      else updateRun();
    });
    dialog.addEventListener('close', () => reset(''), {once:true});
    return reset;
  }


  // One preference for guides, embedded operations and the API client.
  // Never persist snippets, input values or author-provided tab labels.
  const exampleLanguages = ['curl', 'python', 'js'];
  const examplePanels = new WeakMap();
  let preferredLanguage;
  try { preferredLanguage = localStorage.getItem('fura-code-language'); } catch {}
  function selectLanguage(language) {
    if (!exampleLanguages.includes(language)) return;
    preferredLanguage = language;
    try { localStorage.setItem('fura-code-language', language); } catch {}
    for (const panel of document.querySelectorAll('.fura-request')) examplePanels.get(panel)?.(language);
    for (const group of document.querySelectorAll('fura-doc-tabs[data-sync="language"]')) group.selectLanguage?.(language);
  }
  // Reuse syntax colors without copying IDs, handlers or arbitrary article markup.
  // Edits are always plain text, even if they contain HTML.
  function showExample(dialog, code, current, source) {
    const fence = current.closest('.rosettes');
    dialog.classList.toggle('rosettes', !!fence);
    dialog.dataset.language = fence?.dataset.language || '';
    if (!fence || (source != null && source !== current.textContent)) {
      code.textContent = source ?? current.textContent;
      return;
    }
    const tokens = document.createElement('code');
    for (const node of current.childNodes) {
      if (node.nodeName === 'SPAN' && /^syntax-[a-z-]+$/.test(node.className)) {
        const token = document.createElement('span');
        token.className = node.className;
        token.textContent = node.textContent;
        tokens.append(token);
      } else tokens.append(node.textContent);
    }
    code.replaceChildren(tokens);
  }

  const editIcon = 'M4 20l4-1L20 7l-3-3L5 16z M14 7l3 3';
  const resetIcon = 'M3 11a9 9 0 1 1 3 8 M3 5v6h6';
  function codeViewer(panel, snippet, header) {
    const bar = header || snippet.previousElementSibling;
    bar.querySelector('[data-expand-code]')?.remove();
    const expand = document.createElement('button');
    expand.type = 'button';
    expand.dataset.expandCode = '';
    expand.setAttribute('aria-haspopup', 'dialog');
    expand.title = header ? 'Expand code' : 'Expand request code';
    expand.setAttribute('aria-label', expand.title);
    expand.innerHTML = '<svg aria-hidden="true" viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M7 3H3v4m10-4h4v4M3 13v4h4m10-4v4h-4"/></svg>';
    bar.append(expand);
    const language = header && engine(panel);
    if (language) {
      const launch = document.createElement('button');
      launch.type = 'button';
      launch.dataset.tryCode = '';
      const edit = document.createElement('button');
      edit.type = 'button';
      edit.dataset.inlineEdit = '';
      const pre = snippet.closest('pre');
      let editor;
      const standalone = runnable(panel, language);
      const pencil = () => {
        iconButton(edit, 'Edit example', editIcon);
        if (!standalone) edit.title = 'Edit this snippet to run a standalone example';
      };
      pencil();
      edit.onclick = () => {
        if (editor) {
          editor.remove();
          editor = null;
          pre.hidden = false;
          refresh(language);
          pencil();
          return;
        }
        refresh(language);
        editor = document.createElement('textarea');
        editor.setAttribute('aria-label','Edit inline example');
        editor.value = snippet.textContent;
        editor.rows = Math.max(3, Math.min(16, editor.value.split('\n').length + 1));
        editor.spellcheck = false;
        pre.hidden = true;
        pre.after(editor);
        iconButton(edit, 'Reset example', resetIcon);
        editor.focus();
      };
      const label = header.querySelector('.code-language');
      if (label) label.after(launch,edit);
      else header.prepend(launch,edit);
      const refresh = exampleConsole(panel, header, () => editor?.value ?? snippet.textContent, launch);
      refresh(language, standalone ? null : snippet.textContent);
    }
    expand.onclick = () => {
      const dialog = document.createElement('dialog');
      dialog.className = 'fura-code-viewer';
      dialog.autofocus = true;
      dialog.setAttribute('aria-label', header ? 'Code example' : 'Request code');
      const head = document.createElement('div');
      head.className = 'fura-code-toolbar';
      const label = document.createElement('strong');
      label.textContent = header ? header.querySelector('.code-language')?.textContent || 'Code'
        : panel.querySelector('[data-lang][aria-pressed=true]').textContent;
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.setAttribute('aria-label', 'Copy code');
      apiCopy(copy, () => editor?.value ?? code.textContent, true);
      const close = document.createElement('button');
      close.type = 'button';
      iconButton(close, 'Close', 'M6 6l12 12M18 6L6 18');
      close.addEventListener('click', () => dialog.close());
      head.append(label, copy, close);
      const code = document.createElement('pre');
      let current = snippet;
      let editor;
      dialog.append(head, code);
      if (header) {
        const article = panel.closest('.docs-content');
        const samples = article && !article.closest('[data-reference-layout]') ?
          Array.from(article.querySelectorAll('.code-block-wrapper pre code')) : [snippet];
        const drafts = new Map();
        const edit = document.createElement('button');
        edit.type = 'button';
        head.insertBefore(edit, copy);
        const refresh = exampleConsole(dialog, head, () => editor?.value ?? code.textContent);
        const render = () => {
          const block = current.closest('.code-block-wrapper');
          const language = engine(block);
          label.textContent = block.querySelector('.code-language')?.textContent || (language === 'python' ? 'Python' : 'Code');
          editor?.remove();
          editor = null;
          iconButton(edit, 'Edit', editIcon);
          code.hidden = false;
          const source = drafts.get(current) ?? block.querySelector('textarea')?.value;
          showExample(dialog, code, current, source);
          const standalone = runnable(block, language);
          if (language && !standalone) edit.title = 'Edit this snippet to run a standalone example';
          refresh(language, standalone ? null : current.textContent);
        };
        edit.addEventListener('click', () => {
          if (editor) {
            drafts.set(current, current.textContent);
            render();
            return;
          }
          editor = document.createElement('textarea');
          editor.setAttribute('aria-label', 'Edit example');
          editor.value = code.textContent;
          editor.spellcheck = false;
          editor.rows = Math.max(5, Math.min(18, editor.value.split('\n').length + 1));
          editor.addEventListener('input', () => drafts.set(current, editor.value));
          code.hidden = true;
          code.after(editor);
          iconButton(edit, 'Reset', resetIcon);
          editor.focus();
        });
        if (samples.length > 1 && samples.includes(snippet)) {
          const select = document.createElement('select');
          select.setAttribute('aria-label', 'Code examples');
          const headings = Array.from(article.querySelectorAll('h2, h3, h4'));
          for (const [i, sample] of samples.entries()) {
            const heading = headings.findLast(h => h.compareDocumentPosition(sample) & Node.DOCUMENT_POSITION_FOLLOWING);
            const title = heading?.textContent.trim() || sample.textContent.trim().split('\n')[0].slice(0, 60);
            select.add(new Option((i+1) + '  ' + title, i));
          }
          select.selectedIndex = samples.indexOf(snippet);
          select.addEventListener('change', () => { current = samples[select.selectedIndex]; render(); });
          const picker = document.createElement('div');
          picker.className = 'fura-code-picker';
          picker.append(select);
          head.after(picker);
        }
        render();
      } else paintExample(code, snippet.textContent);
      (panel.closest('#page-root') || document.body).append(dialog);
      dialog.addEventListener('close', () => dialog.remove(), {once: true});
      // WebKit does not focus a tapped button. Give the dialog a return target.
      expand.focus({preventScroll: true});
      dialog.showModal();
    };
  }

  // A nested draft is isolated from the raw editor until the reader adds it.
  // Build controls from public schema data, never the contents of a request.
  function propertyDraft(schema, host, label) {
    const make = (tag, text) => {
      const el = document.createElement(tag);
      if (text !== undefined) el.textContent = text;
      return el;
    };
    if (schema.choices) {
      const select = make('select');
      select.setAttribute('aria-label', label + ' type');
      schema.choices.forEach((item, index) => {
        const keys = item.children?.slice(0, 3).map(child => child.name).join(', ');
        select.add(new Option(keys || item.type, index));
      });
      const current = make('div');
      host.append(select, current);
      let read;
      const switchType = () => {
        current.replaceChildren();
        read = propertyDraft(schema.choices[select.selectedIndex], current, label);
      };
      select.addEventListener('change', switchType);
      switchType();
      return () => read();
    }
    if (schema.children) {
      const entries = schema.children.map(child => {
        const row = make('div');
        const toggle = make('label');
        const check = make('input');
        check.type = 'checkbox';
        check.checked = child.required;
        check.disabled = child.required;
        toggle.append(check, make('code', child.name), make('small', child.type));
        const inputs = make('div');
        inputs.hidden = !child.required;
        let read;
        const reveal = () => {
          inputs.hidden = !check.checked;
          if (!inputs.hidden && !read) read = propertyDraft(child, inputs, label + '.' + child.name);
        };
        check.addEventListener('change', reveal);
        reveal();
        row.append(toggle, inputs);
        host.append(row);
        return () => child.required || check.checked ? [[child.name, read()]] : [];
      });
      return () => Object.fromEntries(entries.flatMap(read => read()));
    }
    if (schema.items) {
      const items = new Map();
      const add = make('button', '+ Item');
      add.type = 'button';
      host.append(add);
      let serial = 0;
      const append = () => {
        const row = make('div');
        const remove = make('button', 'Remove item');
        remove.type = 'button';
        items.set(row, propertyDraft(schema.items, row, label + ' item ' + (++serial)));
        remove.addEventListener('click', () => {
          items.delete(row);
          row.remove();
          add.focus();
        });
        row.append(remove);
        add.before(row);
      };
      append();
      add.addEventListener('click', append);
      return () => Array.from(items.values(), read => read());
    }
    const input = make(schema.type === 'boolean' ? 'select' : 'input');
    input.setAttribute('aria-label', label);
    if (schema.type === 'boolean') {
      input.add(new Option('false'));
      input.add(new Option('true'));
    } else if (schema.type !== 'string') {
      input.type = 'number';
      input.step = schema.type === 'integer' ? '1' : 'any';
      input.value = '0';
      input.required = true;
    } else input.placeholder = 'string';
    host.append(input);
    return () => {
      if (schema.type === 'string') return input.value;
      if (schema.type === 'boolean') return input.value === 'true';
      if (!input.reportValidity() || (schema.type === 'integer' && !Number.isSafeInteger(input.valueAsNumber))) {
        input.focus();
        throw new RangeError('Check the number or enter it directly in JSON.');
      }
      return input.valueAsNumber;
    };
  }

  // The client reparents the existing controls, so the operation, preview and
  // execution policy cannot drift between the reader and the focused view.
  function requestClient(panel, title, rail, destination, http, fields, changed) {
    const make = (tag, text) => {
      const node = document.createElement(tag);
      if (text) node.textContent = text;
      if (tag === 'button') node.type = 'button';
      return node;
    };
    title.querySelector('[data-client]')?.remove();
    panel.querySelector('.fura-client')?.remove();
    const editor = panel.querySelector('.fura-request__editor');
    const launch = make('button');
    iconButton(launch, 'Open client', 'M3 4h18v16H3z M3 9h18 M7 12l2 2-2 2 M12 16h4');
    launch.dataset.client = '';
    launch.setAttribute('aria-haspopup','dialog');
    title.append(launch);
    const dialog = make('dialog');
    dialog.className = 'fura-client';
    dialog.setAttribute('aria-label','API client');
    const toolbar = make('div');
    toolbar.className = 'fura-client-route';
    const verb = make('strong',panel.dataset.method);
    verb.className = 'fura-verb';
    verb.dataset.method = panel.dataset.method;
    const address = make('code');
    const copy = make('button','Copy URL');
    apiCopy(copy, destination);
    const close = make('button','Close');
    close.onclick = () => dialog.close();
    toolbar.append(verb,address,copy,close);

    const tools = make('div');
    tools.className = 'fura-client-tools';
    const drafts = make('select');
    drafts.setAttribute('aria-label','Request drafts');
    const duplicate = make('button','Duplicate');
    const discard = make('button','Discard');
    const clear = make('button','Clear fields');
    const find = make('input');
    find.type = 'search';
    find.placeholder = 'Find in response';
    find.setAttribute('aria-label',find.placeholder);
    const count = make('span');
    count.setAttribute('role','status');
    const results = make('div');
    results.className = 'fura-matches';
    results.hidden = true;
    let baseline;
    const pin = make('button');
    const store = [];
    let current = 0, serial = 1;
    function reset() {
      baseline = undefined;
      store.length = 0;
      current = 0;
      serial = 1;
      drafts.replaceChildren(new Option('Draft 1','1'));
      discard.disabled = true;
      duplicate.disabled = false;
    }
    reset();
    // Explicitly exclude auth and server-managed sessions. Never persist drafts.
    const server = editor.querySelector('[data-server] select');
    const snapshot = () => ({values: fields().map(field => field.value), server:server?.value, http:http?.snapshot()});
    function restore(draft) {
      const values = draft?.values || [];
      if (server) server.value = draft?.server ?? server.options[0]?.value ?? '';
      http?.restore(draft?.http);
      fields().forEach((field, i) => {
        field.value = values[i] ?? '';
        if (field.value && field.closest('details')) field.closest('details').open = true;
      });
      changed();
      refresh();
    }
    function activate(index) {
      current = index;
      drafts.selectedIndex = current;
      discard.disabled = drafts.length < 2;
      duplicate.disabled = drafts.length >= 8;
      restore(store[current]);
    }
    duplicate.onclick = () => {
      store[current] = snapshot();
      drafts.add(new Option('Draft ' + ++serial, String(serial)));
      store.push(snapshot());
      activate(drafts.length - 1);
    };
    drafts.onchange = () => {
      store[current] = snapshot();
      activate(drafts.selectedIndex);
    };
    discard.onclick = () => {
      store.splice(current,1);
      drafts.remove(current);
      activate(Math.min(current, drafts.length - 1));
    };
    clear.onclick = () => {
      restore();
      fields()[0]?.focus();
    };
    tools.append(drafts,duplicate,discard,clear);
    const search = make('div');
    search.className = 'fura-client-search';
    search.append(find,count,pin);
    const left = make('div');
    const right = make('div');
    left.append(tools);
    right.append(search,results);
    dialog.append(toolbar,left,right);
    panel.append(dialog);

    // Keep a single set of controls and a single textarea across both views.
    const icon = (button,path) => iconButton(button,button.textContent,path);
    icon(close,'M6 6l12 12M6 18L18 6');
    icon(duplicate,'M4 15V4h11M9 9h11v11H9z M12 14.5h5 M14.5 12v5');
    icon(discard,'M4 6h16 M9 6V3h6v3 M6 6l1 15h10l1-15 M10 10v7 M14 10v7');
    icon(clear,'M4 11a8 8 0 1 1 1 6 M4 5v6h6');
    const modes = editor.querySelector('.fura-request__modes');
    const actions = editor.querySelector('.fura-request__actions');
    const body = editor.querySelector('[data-body] textarea');
    const bar = editor.querySelector('.fura-body-tools');
    const shape = editor.querySelector('.fura-body-shape');
    const modeLabel = make('span','Local preview');
    modeLabel.className = 'fura-client-mode-label';
    const dock = make('div');
    dock.className = 'fura-client-dock';
    tools.before(dock);
    dock.append(modeLabel,tools);
    const modeSlot = document.createComment('modes');
    const actionSlot = document.createComment('actions');
    const bodySlot = document.createComment('body fields');
    const exampleSlot = document.createComment('request snippet');
    const example = rail.querySelector('.fura-request__example');
    const split = make('div');
    split.className = 'fura-client-code';
    const position = make('span');
    position.className = 'fura-json-position';
    function cursor() {
      if (!dialog.open || !body || body.parentElement.hidden) return;
      const text = body.value.slice(0,body.selectionStart);
      const lines = text.split('\n');
      position.textContent = 'Ln ' + lines.length + '   Col ' + (lines.at(-1).length+1);
    }
    body?.addEventListener('selectionchange',cursor);
    body?.addEventListener('keydown',event => {
      if (!dialog.open || event.isComposing) return;
      if (event.shiftKey && (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'f') {
        event.preventDefault();
        bar.querySelector('[data-format-json]:not([hidden])')?.click();
      }
    });
    const toggle = make('button');
    toggle.dataset.fieldToggle = '';
    toggle.setAttribute('aria-expanded','false');
    toggle.onclick = () => {
      const open = toggle.getAttribute('aria-expanded') !== 'true';
      toggle.setAttribute('aria-expanded',String(open));
      if (open) shape.querySelector('input[type=search]')?.focus({preventScroll:true});
    };
    const label = make('strong','Body');
    const mirror = make('span');
    const gutter = make('span');
    mirror.setAttribute('aria-hidden','true');
    gutter.setAttribute('aria-hidden','true');
    mirror.className = 'fura-json-source';
    gutter.className = 'fura-json-lines';
    function scroll() {
      mirror.scrollTop = gutter.scrollTop = body.scrollTop;
      mirror.scrollLeft = body.scrollLeft;
    }
    let previous;
    function paint() {
      if (!body || body.parentElement.hidden || body.value === previous) return;
      previous = body.value;
      cursor();
      const plain = previous.length > 50000;
      body.parentElement.toggleAttribute('data-plain',plain);
      if (plain) return;
      paintJSON(mirror,previous + '\u200b');
      gutter.textContent = previous.split('\n').map((_,i) => i+1).join('\n') + '\n';
      scroll();
    }
    body?.addEventListener('scroll',scroll);
    function enter() {
      if (modes) {
        modes.before(modeSlot);
        dock.prepend(modes);
      }
      if (actions) {
        actions.before(actionSlot);
        close.before(actions);
      }
      if (example && (rail.querySelector('[data-response-example]') || actual())) {
        example.before(exampleSlot);
        split.append(example);
        left.append(split);
      }
      if (bar && body && !body.parentElement.hidden) {
        bar.prepend(label);
        if (shape) {
          shape.before(bodySlot);
          bar.after(shape);
          toggle.textContent = 'Fields · ' + shape.querySelectorAll('[data-body-key]').length;
          label.after(toggle);
        }
        body.setAttribute('aria-label','Request body · JSON');
        body.before(gutter,mirror);
        bar.append(position);
        previous = undefined;
      }
    }
    function leave() {
      if (modes) modeSlot.replaceWith(modes);
      if (actions) actionSlot.replaceWith(actions);
      if (shape && bodySlot.isConnected) bodySlot.replaceWith(shape);
      if (exampleSlot.isConnected) exampleSlot.replaceWith(example);
      position.remove();
      split.remove();
      for (const el of [label,toggle,mirror,gutter]) el.remove();
      body?.removeAttribute('aria-label');
    }


    // Search scalar values and their JSON Pointer paths. Rendering a bounded
    // result list leaves the original payload and Copy response untouched.
    const actual = () => rail.querySelector('.fura-request__result:not([hidden]) [data-response]');
    function entries(source) {
      const values = new Map();
      function visit(value, path, depth) {
        if (value !== null && typeof value === 'object' && depth < 64 && Object.keys(value).length) {
          for (const [key,item] of Object.entries(value)) {
            visit(item, path + '/' + key.replaceAll('~','~0').replaceAll('/','~1'), depth+1);
          }
        } else values.set(path, JSON.stringify(value));
      }
      visit(JSON.parse(source.textContent),'',0);
      return values;
    }
    function inspect() {
      const response = actual();
      const source = response || (!baseline && rail.querySelector('[data-response-example]'));
      search.hidden = !source?.textContent && !baseline;
      pin.hidden = (!response && !baseline) || panel.dataset.requestMode === 'live';
      if (pin.getAttribute('aria-pressed') !== String(!!baseline)) {
        iconButton(pin, baseline ? 'Unpin' : 'Pin response', 'M8 3h8 M9 3v7l-4 4v1h14v-1l-4-4V3 M12 15v6');
        if (!baseline) pin.title = 'Pin response for comparison';
      }
      pin.setAttribute('aria-pressed',String(!!baseline));
      const term = find.value.trim().toLowerCase();
      results.replaceChildren();
      count.textContent = '';
      results.hidden = (!term && !baseline) || search.hidden;
      if (results.hidden) return;
      if (!source) {
        count.textContent = 'Response pinned';
        return;
      }
      const next = entries(source);
      let matches = 0;
      const keys = baseline ? new Set([...baseline.keys(),...next.keys()]) : next.keys();
      for (const path of keys) {
        const before = baseline?.get(path);
        const after = next.get(path);
        if (baseline && before === after) continue;
        if (![path, before, after].some(value => value?.toLowerCase().includes(term))) continue;
        matches++;
        if (matches > 80) continue;
        const row = make('div');
        const button = make('button','Copy value');
        const value = after ?? before;
        apiCopy(button, () => value.startsWith('"') ? JSON.parse(value) : value);
        row.append(make('code',path || '/'),button);
        if (before !== undefined) row.append(make('del',before.slice(0,500)));
        if (after !== undefined) row.append(make(baseline ? 'ins' : 'span',after.slice(0,500)));
        results.append(row);
      }
      count.textContent = (matches > 80 ? '80 of ' : '') + matches +
        (baseline ? (matches === 1 ? ' change' : ' changes') : (matches === 1 ? ' match' : ' matches'));
    }
    pin.onclick = () => {
      baseline = baseline ? undefined : entries(actual());
      inspect();
    };
    editor.querySelector('[data-action=reset]')?.addEventListener('click',reset);
    find.oninput = event => { event.stopPropagation(); inspect(); };
    find.onchange = event => event.stopPropagation();
    drafts.oninput = event => event.stopPropagation();
    const watcher = new MutationObserver(inspect);
    function refresh() {
      if (!dialog.open) return;
      address.textContent = destination();
      paint();
      toggle.hidden = !!shape?.hidden;
      tools.hidden = (!fields().length && (!http || !editor.querySelector('.fura-http:not([hidden])'))) || panel.dataset.requestMode === 'live';
      modeLabel.hidden = !!modes && !modes.hidden;
      for (const child of tools.children) {
        child.inert = panel.getAttribute('aria-busy') === 'true';
      }
    }
    modes?.addEventListener('change', () => {
      reset();
    });
    const slot = document.createComment('request editor');
    const railSlot = document.createComment('request examples');
    launch.onclick = () => {
      editor.before(slot);
      rail.before(railSlot);
      left.append(editor);
      right.append(rail);
      enter();
      dialog.showModal();
      refresh();
      inspect();
      watcher.observe(rail,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden']});
      (fields().find(field => field.getClientRects().length) || close).focus({preventScroll:true});
    };
    dialog.addEventListener('keydown', event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'f' && !event.shiftKey && !search.hidden) {
        event.preventDefault();
        find.focus();
        find.select();
      }
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && !event.repeat) {
        event.preventDefault();
        panel.querySelector('[data-action=execute]:not([hidden])')?.click();
      }
    });
    dialog.onclose = () => {
      watcher.disconnect();
      baseline = undefined;
      leave();
      slot.replaceWith(editor);
      railSlot.replaceWith(rail);
      find.value = '';
      results.replaceChildren();
      launch.focus({preventScroll:true});
    };
    return refresh;
  }


  // The playground keeps provider credentials. Only a rotating, operation-bound
  // handle stays here, in memory, until the reader leaves or clears the token.
  function connectOAuth(provider, token, post, changed) {
    const make = (tag,text) => {
      const node = document.createElement(tag);
      if (text) node.textContent = text;
      if (tag === 'button') node.type = 'button';
      return node;
    };
    const root = make('section');
    token.closest('.fura-request__editor').querySelector('.fura-oauth')?.remove();
    root.className = 'fura-oauth';
    root.setAttribute('aria-label','OAuth 2.0');
    root.hidden = true;
    token.closest('.fura-token-row').after(root);
    const bar = make('div');
    const grant = make('select');
    grant.setAttribute('aria-label','OAuth grant');
    for (const flow of provider.grants) {
      grant.add(new Option(flow === 'authorization_code' ? 'Authorization code · PKCE' : 'Client credentials',flow));
    }
    const authorize = make('button','Authorize');
    const disconnect = make('button','Disconnect');
    const status = make('span');
    status.setAttribute('role','status');
    const scopes = make('div');
    scopes.setAttribute('role','group');
    scopes.setAttribute('aria-label','Scopes');
    const options = provider.scopes.map(name => {
      const item = make('label');
      const input = make('input');
      input.type = 'checkbox';
      input.value = name;
      item.append(input,name);
      scopes.append(item);
      return input;
    });
    if (options.length === 1) options[0].checked = true;
    bar.append(make('strong','OAuth 2.0'),grant,authorize,disconnect);
    const meta = make('div');
    const host = make('code',provider.provider);
    const copy = make('button','Copy callback URL');
    apiCopy(copy, () => location.origin + provider.redirect_path);
    meta.append(host,copy,status);
    root.append(bar,scopes,meta);

    let opening, pending, session, expires, deadline, channel, attempt = 0;
    let interval, ticket = '', error = '';
    const active = () => session && Date.now() < expires ? session.connection : '';
    const selected = () => options.filter(input => input.checked).map(input => input.value);
    function render() {
      const waiting = !!pending;
      const connected = !!active();
      const needsScope = options.length && !selected().length;
      const canRefresh = session?.refreshable && Date.now() < deadline;
      authorize.textContent = canRefresh ? 'Refresh' : session ? 'Reconnect' : 'Authorize';
      authorize.hidden = waiting || (connected && !canRefresh);
      authorize.disabled = !token.value.trim() || !!needsScope;
      disconnect.hidden = !session && !waiting;
      disconnect.textContent = waiting ? 'Cancel' : 'Disconnect';
      grant.disabled = !!session || waiting;
      copy.hidden = grant.value !== 'authorization_code' || waiting || !!session;
      for (const field of options) field.disabled = !!session || waiting;
      root.toggleAttribute('data-connected',connected);
      root.toggleAttribute('data-error',!!error);
      const remaining = Math.max(0,Math.ceil((expires - Date.now())/1000));
      status.textContent = error || (waiting ? pending.message : connected ?
        'Connected · ' + Math.floor(remaining/60) + ':' + String(remaining%60).padStart(2,'0') :
        session ? 'Expired' : needsScope ? 'Choose scopes' : '');
      changed();
    }
    const release = (id,key) => {
      if (id && key) post('oauth_disconnect',{connection:id},key).catch(() => {});
    };
    function cleanup() {
      clearInterval(interval);
      channel?.close();
      if (opening && !opening.closed) opening.close();
      channel = opening = pending = undefined;
    }
    function reset(message = '') {
      ++attempt;
      release(session?.connection || pending?.connection,ticket);
      ticket = '';
      session = undefined;
      cleanup();
      error = message;
      render();
    }
    function done(result,id,key) {
      if (attempt !== id || !root.isConnected) {
        release(result.connection,key);
        return;
      }
      cleanup();
      session = result;
      expires = Date.now() + result.expires_in * 1000;
      deadline = Date.now() + 3600000;
      for (const option of options) option.checked = result.scopes.includes(option.value);
      render();
      interval = setInterval(() => {
        if (!root.isConnected) return reset();
        if (!active()) clearInterval(interval);
        render();
      },1000);
    }
    function fail(id,message) {
      if (id === attempt) reset(message);
    }
    authorize.onclick = async () => {
      const refresh = session?.refreshable && Date.now() < deadline && session.connection;
      if (refresh) session = undefined;
      reset();
      const id = attempt;
      const key = ticket = token.value.trim();
      const interactive = !refresh && grant.value === 'authorization_code';
      if (interactive) {
        opening = window.open('about:blank','_blank','popup,width=550,height=720');
        if (!opening) return fail(id,'Allow popups and try again.');
        opening.opener = null;
      }
      pending = {message:refresh ? 'Refreshing…' : 'Connecting…'};
      render();
      const failed = () => fail(id,'Authorization failed. Reconnect.');
      try {
        const result = refresh ? await post('oauth_refresh',{connection:refresh},key) :
          await post('oauth_start',{grant:grant.value,scopes:selected()},key);
        if (!interactive) return done(result,id,key);
        if (attempt !== id || !root.isConnected) return release(result.connection,key);
        pending = {connection:result.connection,message:'Waiting for approval…'};
        const url = new URL(result.url);
        if (url.protocol !== 'https:' || url.hostname !== provider.provider ||
            url.searchParams.get('redirect_uri') !== location.origin + provider.redirect_path) return failed();
        channel = new BroadcastChannel('fura-oauth-' + result.state);
        channel.onmessage = async ({data}) => {
          if (attempt !== id || data?.state !== result.state) return;
          cleanup();
          if (!data.code) {
            release(result.connection,key);
            return fail(id,'Authorization declined.');
          }
          pending = {message:'Exchanging code…'};
          render();
          try {
            done(await post('oauth_finish',{connection:result.connection,state:result.state,code:data.code},key),id,key);
          } catch { failed(); }
        };
        opening.location.replace(url.href);
        // A provider can sever the opener through COOP. The channel remains
        // valid, so a closed window alone is not proof of cancellation.
        interval = setInterval(() => fail(id,'Approval timed out.'), 300000);
        render();
      } catch { failed(); }
    };
    disconnect.onclick = () => {
      reset();
      token.dispatchEvent(new Event('input',{bubbles:true}));
    };
    grant.onchange = render;
    scopes.onchange = render;
    token.addEventListener('input',() => reset());
    return {
      active,
      show(visible) {
        if (root.hidden === !visible) return;
        root.hidden = !visible;
        if (visible) render();
        else reset();
      },
    };
  }


  function requestPreview(panel) {
    if (requestPanels.has(panel) || !panel.isConnected) return;
    requestPanels.add(panel);
    // Only HTMX 2 stores a history snapshot locally. Keep API data out of it.
    if (window.htmx?.version?.startsWith('2.')) panel.setAttribute('hx-history', 'false');
    const find = selector => panel.querySelector(selector);
    const {method, path, nodeId, operationId, playgroundUrl} = panel.dataset;
    const article = panel.closest('.fura-api-reference__operation');
    const title = article?.querySelector('.fura-api-reference__source > h1') ||
      article?.closest('.chirp-theme-docs-layout')?.querySelector('[data-fura-part="article-title"]');
    if (title?.querySelector(':scope > button')) {
      apiCopy(title.querySelector(':scope > button'), () => path);
    } else if (title && title.childElementCount === 0 && title.textContent === method + ' ' + path) {
      const verb = document.createElement('span');
      verb.className = 'fura-verb';
      verb.dataset.method = method;
      verb.textContent = method;
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.textContent = 'Copy path';
      apiCopy(copy, () => path);
      const route = document.createElement('span');
      route.className = 'fura-operation-path';
      highlightPath(route, path, true);
      title.replaceChildren(verb, ' ', route, copy);
    }
    if (article) operationList(article.closest('.chirp-theme-docs-layout'));
    // Keep original fragment targets and descriptions in reach while
    // bringing the editor ahead of potentially long parameter tables.
    const parameters = article?.querySelector('h2#query-parameters');
    const queryInfo = new Map();
    if (parameters?.nextElementSibling?.matches('table')) {
      const table = parameters.nextElementSibling;
      for (const row of table.querySelectorAll('tbody tr')) {
        const [name, type, info] = row.cells;
        if (!info) continue;
        const key = name.textContent.trim();
        queryInfo.set(key.replace(/ · required$/, ''), {
          required: key.endsWith(' · required'), type: type.textContent.trim(), text: info.textContent.trim(),
        });
      }
      if (!parameters.closest('details')) {
        const details = document.createElement('details');
        const summary = document.createElement('summary');
        summary.textContent = 'Query parameter reference';
        details.append(summary, parameters, table);
        details.open = location.hash === '#query-parameters';
        panel.closest('.fura-api-reference__summary').after(details);
      }
    }
    const snippet = find('[data-snippet]');
    const rail = find('.fura-request__rail');
    let language = exampleLanguages.includes(preferredLanguage) ? preferredLanguage : 'curl';
    setupRequestLayout(panel, article, rail);
    rail.hidden = false;
    find('.fura-request__bar').hidden = false;
    snippet.hidden = false;
    apiCopy(find('[data-api-copy="snippet"]'), () => snippet.textContent);
    const languages = panel.querySelectorAll('[data-lang]');
    if (article) codeViewer(panel, snippet);
    examplePanels.set(panel, next => {
      language = next;
      for (const option of languages) option.setAttribute('aria-pressed', String(option.dataset.lang === language));
      update();
    });
    for (const button of languages) {
      button.setAttribute('aria-pressed', String(button.dataset.lang === language));
      button.addEventListener('click', () => selectLanguage(button.dataset.lang));
    }
    const baseNote = find('[data-base-note]');
    const preview = find('[data-preview]');
    const hint = find('[data-hint]');
    const status = find('[data-status]');
    const server = find('[data-server] select');
    const inputs = find('[data-fields]');
    const body = find('[data-body] textarea');
    const paths = new Map();
    const queries = new Map();
    const localQueries = new Map();
    const localFields = find('[data-local-fields]');
    const http = httpSettings(find('.fura-http'),server);
    let config;
    let mode = 'local';
    let oauth;
    let liveBase = '';
    let demoBase = '';
    let queryDefaults = {};
    let busy = false;

    function notice(message, error = false) {
      status.textContent = message;
      status.classList.toggle('is-error', error);
    }

    function addField(fields, key, required = false, parent = inputs) {
      if (fields.has(key)) return;
      const label = document.createElement('label');
      const input = document.createElement('input');
      input.autocomplete = 'off';
      input.spellcheck = false;
      label.textContent = key;
      if (fields === paths) {
        label.dataset.pathField = key;
        input.required = true;
        input.placeholder = '{' + key + '}';
      } else {
        if (fields === queries) label.dataset.queryField = key;
        else label.dataset.localField = key;
        input.required = required;
        input.placeholder = required ? 'Required query parameter' : 'Optional query parameter';
        if (required) {
          const marker = document.createElement('small');
          marker.setAttribute('aria-hidden', 'true');
          marker.textContent = ' · Required';
          label.append(marker);
        }
        label.hidden = fields === queries;
      }
      if (fields !== paths && queryInfo.has(key)) {
        const info = queryInfo.get(key);
        const description = document.createElement('small');
        description.className = 'fura-request__description';
        description.textContent = [info.type, info.text].filter(value => value && value !== '—').join(' · ');
        input.setAttribute('aria-label', key);
        input.setAttribute('aria-description', description.textContent);
        label.append(description);
      }
      label.append(input);
      fields.set(key, input);
      parent.append(label);
    }

    function values(fields) {
      return Object.fromEntries(Array.from(fields, ([key, field]) => [key, field.value]).filter(([, value]) => value));
    }

    function destination() {
      const base = mode === 'demo' ? demoBase : mode === 'live' ? liveBase :
        mode === 'local' ? config?.base || server?.value || '' : '';
      const target = path.replace(/\{([^{}]+)\}/g, (token, key) => {
        const value = paths.get(key).value;
        return value ? encodeURIComponent(value.toWellFormed()) : token;
      });
      const fields = mode === 'local' ? localQueries : queries;
      const params = new URLSearchParams(values(fields));
      for (const [name,value] of config?.query || []) params.append(name,value);
      const query = mode === 'sandbox' ? '' : params.toString();
      return base.replace(/\/+$/, '') + target + (query ? '?' + query : '');
    }

    const presetButtons = new Map();
    const format = find('[data-format-json]');
    if (format) format.title = 'Format JSON · ⌘/Ctrl + Shift + F';
    const validation = find('[data-json-state]');
    const insert = find('[data-insert-body]');
    const shape = find('.fura-body-shape');
    const properties = Array.from(shape?.querySelectorAll('[data-body-key]') || []);
    if (properties.length && insert) {
      const defaults = JSON.parse(insert.dataset.insertBody);
      if (properties.length > 8) {
        const search = document.createElement('input');
        search.type = 'search';
        search.placeholder = 'Find a body field';
        search.setAttribute('aria-label', search.placeholder);
        const empty = document.createElement('small');
        empty.setAttribute('role', 'status');
        empty.hidden = true;
        empty.textContent = 'No matching fields';
        shape.prepend(search, empty);
        search.addEventListener('input', () => {
          const term = search.value.trim().toLowerCase();
          const more = shape.querySelector(':scope > details:not(.fura-property)');
          if (more) more.open = !!term;
          for (const button of properties) {
            const item = button.closest('.fura-property') || button;
            item.hidden = !button.textContent.toLowerCase().includes(term);
          }
          if (more) {
            const hits = Array.from(more.children).slice(1).filter(item => !item.hidden).length;
            more.hidden = !hits;
            more.firstChild.textContent = hits + (term ? ' matching' : ' more') + (hits === 1 ? ' field' : ' fields');
          }
          empty.hidden = properties.some(button => !(button.closest('.fura-property') || button).hidden);
        });
      }
      const optional = properties.filter(button => !button.querySelector('strong'));
      const extra = optional.slice(Math.max(0, 2 - (properties.length - optional.length)));
      if (extra.length > 1) {
        const more = document.createElement('details');
        const summary = document.createElement('summary');
        summary.textContent = extra.length + ' more fields';
        more.append(summary, ...extra);
        shape.append(more);
      }
      for (const button of properties) {
        const key = button.dataset.bodyKey;
        const field = button.dataset.property ? JSON.parse(button.dataset.property) : null;
        let read = () => field ? field.value : defaults[key];
        if (field && (field.children || field.items || field.choices)) {
          const box = document.createElement('details');
          box.className = 'fura-property';
          const title = document.createElement('summary');
          const draft = document.createElement('div');
          title.append(...button.childNodes);
          button.before(box);
          button.textContent = 'Add ' + key;
          box.append(title, draft, button);
          box.addEventListener('toggle', () => {
            if (box.open && !draft.childElementCount) read = propertyDraft(field, draft, key);
          });
        }
        button.addEventListener('click', () => {
          if (mode !== 'local' || button.disabled) return;
          // Splice into the original JSON. Preserve duplicate keys, escapes and large IDs.
          const raw = body.value.trimEnd() || '{}';
          const start = raw.slice(0, -1).trimEnd();
          const prefix = start + (start.trimStart() === '{' ? '' : ',') + '\n  ' + JSON.stringify(key) + ': ';
          let draft;
          try { draft = read(); }
          catch (error) {
            if (!(error instanceof RangeError)) throw error;
            validation.textContent = error.message;
            return;
          }
          const structured = draft && typeof draft === 'object';
          const value = JSON.stringify(draft, null, 2).replaceAll('\n', '\n  ');
          const inset = typeof draft === 'string' ? 1 : 0;
          body.value = prefix + value + '\n}';
          body.dispatchEvent(new Event('input', {bubbles: true}));
          body.focus();
          body.setSelectionRange(prefix.length + (structured ? value.length : inset), prefix.length + value.length - inset);
          body.scrollTop = body.scrollHeight;
        });
      }
    }
    insert?.addEventListener('click', () => {
      if (body.value.trim() || mode !== 'local') return;
      body.value = insert.dataset.insertBody;
      body.dispatchEvent(new Event('input', {bubbles: true}));
      body.focus();
    });
    if (format && ['POST', 'PATCH', 'PUT'].includes(method)) {
      format.parentElement.hidden = false;
      format.addEventListener('click', () => {
        // Only rewrite whitespace. JSON round-tripping loses large IDs and duplicate keys.
        let depth = 0;
        const newline = () => '\n' + '  '.repeat(Math.min(depth, 32));
        body.value = body.value.replace(/"(?:[^"\\]|\\.)*"|\s+|[{}[\],:]/g, token => {
          if (token.startsWith('"')) return token;
          if (token === ':') return ': ';
          if (token === ',') return ',' + newline();
          if (token === '{' || token === '[') {
            depth++;
            return token + newline();
          }
          if (token === '}' || token === ']') {
            depth--;
            return newline() + token;
          }
          return '';
        });
        body.dispatchEvent(new Event('input', {bubbles: true}));
        body.focus();
      });
    }
    let refreshClient;
    function update() {
      config = http?.read(mode,language);
      for (const [button, input] of presetButtons) {
        button.setAttribute('aria-pressed', String(input.value === button.textContent));
      }
      const json = body.value.trim();
      if (format && !format.parentElement.hidden) {
        let valid = true;
        let parsed = {};
        if (json) {
          try {
            parsed = JSON.parse(json);
          } catch {
            valid = false;
          }
        }
        if (shape) {
          shape.hidden = mode !== 'local';
          const object = valid && parsed !== null && typeof parsed === 'object' && !Array.isArray(parsed);
          for (const button of properties) {
            const key = button.dataset.bodyKey;
            const present = object && Object.hasOwn(parsed, key);
            button.disabled = !object || present;
            if (button.parentElement.matches('.fura-property')) {
              button.parentElement.toggleAttribute('data-present', present);
              button.textContent = (present ? 'Included ' : 'Add ') + key;
            }
            button.toggleAttribute('data-present', present);
            button.setAttribute('aria-label', (present ? 'Included ' : 'Add ') + key);
          }
        }
        if (insert) insert.hidden = Boolean(json) || mode !== 'local';
        format.hidden = !json;
        format.disabled = !valid || !json;
        body.setAttribute('aria-invalid', String(!valid));
        validation.textContent = !json ? '' : valid ? 'Valid JSON' : 'Invalid JSON';
      }
      refreshClient?.();
      const target = destination();
      const example = requestExample(language, method, target, json, config);
      find('[data-api-copy="snippet"]').disabled = !!config?.error;
      baseNote.hidden = !target.startsWith('/') || (language === 'js' && !config?.auth);
      paintExample(snippet, example);
      preview.textContent = method + ' ' + target + (json ? '\n\n' + json : '');
    }

    inputs.replaceChildren();
    for (const [, key] of path.matchAll(/\{([^{}]+)\}/g)) addField(paths, key);
    for (const token of title?.querySelectorAll('[data-parameter]') || []) {
      const input = paths.get(token.dataset.parameter);
      if (!input) continue;
      token.addEventListener('click', () => {
        input.focus();
        input.select();
        input.scrollIntoView({block: 'center'});
      });
      input.addEventListener('focus', () => token.classList.add('is-editing'));
      input.addEventListener('blur', () => token.classList.remove('is-editing'));
    }
    // Keep local edits separate from the fields authorized by the gateway.
    const more = document.createElement('details');
    const heading = document.createElement('summary');
    heading.textContent = 'Other query parameters';
    more.append(heading);
    localFields.querySelectorAll('label, details, .fura-query-presets').forEach(field => field.remove());
    const presets = new Map();
    function offerExamples(key, input) {
      const values = presets.get(key);
      if (!values || values.length < 2) return;
      const group = document.createElement('div');
      group.className = 'fura-query-presets';
      group.setAttribute('role', 'group');
      group.setAttribute('aria-label', 'Examples for ' + key);
      for (const value of values) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = value;
        presetButtons.set(button, input);
        button.addEventListener('click', () => {
          input.value = value;
          input.dispatchEvent(new Event('input', {bubbles: true}));
          input.focus();
        });
        group.append(button);
      }
      input.parentElement.after(group);
    }
    const authored = new Map(Array.from(panel.querySelectorAll('[data-demo-key]'),
      entry => [entry.dataset.demoKey, entry.dataset.demoValue]));
    for (const item of localFields.querySelectorAll('[data-local-key]')) {
      const key = item.dataset.localKey;
      const required = queryInfo.get(key)?.required || false;
      const parent = required || !localQueries.size ? localFields : more;
      addField(localQueries, key, required, parent);
      const samples = Array.from(item.querySelectorAll('[data-local-example]'), entry => entry.dataset.localExample);
      presets.set(key, samples);
      const initial = authored.get(key) ?? (parent === localFields ? samples[0] : undefined);
      if (initial !== undefined) localQueries.get(key).value = initial;
      offerExamples(key, localQueries.get(key));
    }
    const optional = Array.from(more.querySelectorAll('label'));
    if (optional.length >= 6) {
      heading.textContent += ' (' + optional.length + ')';
      fieldFilter(optional[0], optional, 'Filter optional parameters');
    }
    if (optional.length) localFields.append(more);
    localFields.hidden = !localQueries.size;
    body.parentElement.hidden = !['POST', 'PATCH', 'PUT'].includes(method);
    if (server) server.parentElement.hidden = !server.options.length;
    panel.addEventListener('input', update);
    panel.addEventListener('change', update);
    update();
    let handoff = takeExplorer(panel);
    const explorer = panel.closest('.fura-api-embed')?.querySelector(':scope > a[href$="#api-runtime"]');
    if (explorer && method === 'GET') {
      explorer.addEventListener('click', event => {
        if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
            explorer.origin !== location.origin || explorer.target || event.defaultPrevented) return;
        const fields = mode === 'demo' ? queries : mode === 'local' ? localQueries : new Map();
        pendingExplorer = {
          nodeId, operationId, path, playgroundUrl, mode,
          query: new Map(Array.from(fields, ([key, field]) => [key, field.value])),
          timer: setTimeout(cancelExplorer, 15000),
        };
      }, true);
    }

    function restoreEditor(fields) {
      const {query} = handoff;
      handoff = undefined;
      let first;
      for (const [key, field] of fields) {
        if (!query.has(key)) continue;
        field.value = query.get(key);
        if (field.value && field.closest('details')) field.closest('details').open = true;
        if (!first || (!first.value && field.value)) first = field;
      }
      update();
      requestAnimationFrame(() => {
        if (!panel.isConnected) return;
        const target = first || panel.querySelector('input:not([type=hidden]), select, button') || panel;
        target.focus({preventScroll: true});
        target.scrollIntoView({block: 'center'});
      });
    }
    if (handoff && handoff.mode !== 'demo') restoreEditor(localQueries);
    if (article && title) {
      // The credential input never enters a snapshot.
      refreshClient = requestClient(panel, title, rail, destination, http, () => [
        ...paths.values(),
        ...(mode === 'local' ? localQueries : queries).values(),
        ...(body.parentElement.hidden ? [] : [body]),
      ], () => inputs.dispatchEvent(new Event('input', {bubbles:true})));
    }
    const modes = find('[role="radiogroup"]');
    if (!playgroundUrl || !modes) {
      // No form to edit. Keep the preview hint with the actual example
      // and the fragment target in the document, including on small screens.
      if (article && !inputs.querySelector('input, select') && !localQueries.size &&
          find('[data-body]').hidden && (!server || server.options.length <= 1)) {
        const heading = find('#api-operation-summary');
        heading.classList.add('fura-request-anchor');
        find('.fura-request__example').after(hint);
        find('.fura-request__editor').classList.add('fura-request-empty');
        const codes = find('#api-contract .fura-response')?.parentElement;
        if (codes && !find('.fura-status-strip, .fura-response-notes')) {
          const strip = document.createElement('a');
          strip.className = 'fura-status-strip';
          strip.href = '#api-contract';
          strip.setAttribute('aria-label', 'Response codes ' + codes.textContent.trim());
          for (const code of codes.querySelectorAll('.fura-response')) strip.append(code.cloneNode(true));
          heading.after(strip);
        }
        find('.fura-status-strip')?.addEventListener('click', () => { find('#api-contract').open = true; });
      }
      return;
    }
    const local = modes.querySelector('[value="local"]');
    const demo = modes.querySelector('[value="demo"]');
    const sandbox = modes.querySelector('[value="sandbox"]');
    const live = modes.querySelector('[value="live"]');
    const token = find('[data-token] input');
    const tokenRow = token.closest('.fura-token-row') || document.createElement('div');
    tokenRow.className = 'fura-token-row';
    (find('.fura-http') || inputs).before(tokenRow);
    tokenRow.append(token.parentElement);
    const reset = find('[data-action="reset"]');
    const execute = find('[data-action="execute"]');
    iconButton(reset, 'Reset sandbox', resetIcon);
    reset.title = 'Reset sandbox to sample data';
    const result = find('.fura-request__result');
    const response = find('[data-response]');
    const responseStatus = find('[data-response-status]');
    const metrics = document.createElement('span');
    metrics.dataset.responseMetrics = '';
    responseStatus.after(metrics);
    const compact = document.createElement('button');
    compact.type = 'button';
    iconButton(compact, 'Compact', 'M4 3v5h5 M20 3v5h-5 M4 21v-5h5 M20 21v-5h-5');
    compact.setAttribute('aria-pressed','false');
    find('[data-api-copy="response"]').before(compact);
    const cancel = document.createElement('button');
    cancel.type = 'button';
    cancel.hidden = true;
    iconButton(cancel, 'Cancel', 'M6 6h12v12H6z');
    execute.after(cancel);
    const guidance = document.createElement('small');
    guidance.dataset.recovery = '';
    response.before(guidance);
    let controller;
    cancel.onclick = () => controller?.abort();
    const unavailable = 'Playground unavailable. You can still preview requests locally.';
    const namespace = nodeId.split(':', 2).join(':');
    const storageKey = 'fura-sandbox:' + playgroundUrl + ':' + namespace;
    let ttl = 0;

    let revision = 0;
    let selectedId = '';
    let summaryJSON = '';
    let fullJSON = '';
    const selection = find('[data-selection]');
    const toggle = find('[data-full]');
    apiCopy(find('[data-api-copy="response"]'), () => response.textContent);
    apiCopy(find('[data-api-copy="id"]'), () => selectedId);
    const firstMatch = find('[data-first-match]');
    let expanded = false;
    function displayResponse(full) {
      expanded = full;
      const json = full ? fullJSON : summaryJSON || fullJSON;
      const compressed = compact.getAttribute('aria-pressed') === 'true';
      paintJSON(response, compressed ? JSON.stringify(JSON.parse(json)) : json);
      toggle.textContent = full ? 'Summary' : 'Full JSON';
      selection.querySelector('span').textContent = full ? 'Complete response · first match' : 'First match · selected fields';
      if (firstMatch) {
        firstMatch.hidden = full || !selectedId;
        response.hidden = !firstMatch.hidden;
        if (!full && selectedId) toggle.textContent = 'Full JSON';
      }
      response.scrollTop = 0;
    }
    toggle.addEventListener('click', () => displayResponse(!expanded));
    compact.onclick = () => {
      compact.setAttribute('aria-pressed', String(compact.getAttribute('aria-pressed') !== 'true'));
      displayResponse(expanded);
    };

    function clearResponse() {
      revision++;
      result.hidden = true;
      response.textContent = '';
      responseStatus.textContent = '';
      metrics.textContent = '';
      guidance.textContent = '';
      result.removeAttribute('data-error');
      selectedId = summaryJSON = fullJSON = '';
      if (firstMatch) {
        firstMatch.querySelector('strong').textContent = '';
        firstMatch.querySelector('code').textContent = '';
      }
      notice('');
    }

    // Explain an HTTP error beside the original JSON. Never resubmit a
    // write automatically, even after a timeout or sandbox expiry.
    function recovery(code) {
      if (code === 401) return mode === 'live' ? 'Check your access token and reconnect if needed.' : 'Check access to this operation.';
      if (code === 403) return 'Check that your account has permission for this operation.';
      if (code === 404) return mode === 'sandbox' ? 'Check the record ID or reset the sample data.' : 'Check the resource ID and API version.';
      if (code === 409) return 'Read the latest record before changing it.';
      if (code === 413) return 'Reduce the request size.';
      if (code === 429) return 'Wait before sending another request.';
      if (code >= 500) return method === 'GET' ? 'The service is unavailable. Try again later.' : 'Check whether the change took effect before retrying.';
      if (code >= 400) return 'Check required fields and the request format.';
      return '';
    }

    function showResponse(data, elapsed) {
      const bytes = new TextEncoder().encode(JSON.stringify(data.body)).length;
      metrics.textContent = Math.round(elapsed) + ' ms · ' + bytes.toLocaleString() + ' B';
      metrics.title = 'Round trip · JSON body size';
      result.toggleAttribute('data-error', data.status >= 400);
      fullJSON = JSON.stringify(data.body, null, 2);
      const first = data.body?.results?.[0];
      if (typeof first?.node_id === 'string' && first.node_id) {
        selectedId = first.node_id;
        const {query, count} = data.body;
        const {title, node_id} = first;
        if (firstMatch) {
          firstMatch.querySelector('strong').textContent = title || 'First match';
          firstMatch.querySelector('code').textContent = node_id;
        }
        summaryJSON = JSON.stringify({query, count, results: [{title, node_id}]}, null, 2);
      }
      toggle.hidden = selection.hidden = !selectedId;
      responseStatus.textContent = 'HTTP ' + data.status;
      guidance.textContent = recovery(data.status);
      displayResponse(false);
      result.hidden = false;
      notice('HTTP ' + data.status + ' ' + guidance.textContent, data.status >= 400);
      // Disabling the send button can move focus back to the document body.
      // Reveal the response only if the reader is still at this editor.
      const button = execute.getBoundingClientRect();
      if (button.bottom > 0 && button.top < innerHeight &&
          (document.activeElement === document.body || panel.contains(document.activeElement))) {
        result.scrollIntoView({block: 'nearest'});
      }
    }

    // Keep edits possible during execution. A response belongs only to the
    // revision that sent it, even when a user changes a value and changes it back.
    panel.addEventListener('input', clearResponse);
    server?.addEventListener('change', clearResponse);
    inputs.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.isComposing && mode === 'demo') run('execute');
    });

    function showMode() {
      const inSandbox = mode === 'sandbox';
      const isLive = mode === 'live';
      const isDemo = mode === 'demo';
      const active = inSandbox && !!sessionStorage.getItem(storageKey);
      localFields.hidden = mode !== 'local' || !localQueries.size;
      if (server) server.parentElement.hidden = mode !== 'local' || !server.options.length;
      for (const field of queries.values()) field.parentElement.hidden = !isLive && !isDemo;
      for (const group of inputs.querySelectorAll('.fura-query-presets')) group.hidden = !isDemo;
      tokenRow.hidden = token.parentElement.hidden = !isLive;
      oauth?.show(isLive);
      panel.dataset.requestMode = mode;
      reset.hidden = !active;
      execute.hidden = !isDemo && !isLive && !inSandbox;
      const action = isDemo ? 'Send request' : isLive ? 'Send live request' : 'Run in sandbox';
      execute.setAttribute('aria-label', action);
      execute.title = action;
      execute.textContent = isLive ? 'Send live' : isDemo ? 'Send' : 'Run';
      if (isDemo) {
        hint.textContent = 'Read-only GET request to ' + demoBase + '. No token required.';
      } else if (isLive) {
        hint.textContent = 'Live request to ' + liveBase + '. Changes affect real data.';
      } else if (inSandbox) {
        const duration = ttl % 60 ? ttl + ' seconds' : ttl === 60 ? '1 minute' : ttl / 60 + ' minutes';
        hint.textContent = 'Sample data · ' + duration + ' per session';
      } else {
        hint.textContent = 'Local preview only. No request is sent.';
      }
      update();
    }

    function setBusy(state, lockFields = false) {
      busy = state;
      const oauthPanel = find('.fura-oauth');
      if (oauthPanel) oauthPanel.inert = state;
      panel.setAttribute('aria-busy', String(state));
      cancel.hidden = !state || lockFields;
      refreshClient?.();
      panel.querySelectorAll('input:not(.fura-property *, .fura-oauth *), select:not(.fura-property *, .fura-oauth *), textarea, button[data-action]').forEach(control => {
        control.disabled = state && (lockFields || control.matches('button[data-action]'));
      });
    }

    // Only the operator-configured gateway receives requests. Neither the
    // OpenAPI server selector nor the example URL can change this destination.
    async function post(action, payload = {}, access = '') {
      const url = new URL(playgroundUrl, location.href);
      if (!['http:', 'https:'].includes(url.protocol) || !url.pathname.endsWith('/_api/try-it')) {
        throw new Error(unavailable);
      }
      const headers = {'Content-Type': 'application/json'};
      if (payload.mode === 'live' || access) headers.Authorization = 'Bearer ' + (access || token.value.trim());
      const reply = await fetch(url, {
        method: 'POST',
        headers,
        credentials: 'omit',
        redirect: 'error',
        cache: 'no-store',
        referrerPolicy: 'no-referrer',
        signal: controller && action === 'execute'
          ? AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]) : AbortSignal.timeout(30000),
        body: JSON.stringify({action, node_id: nodeId, operation_id: operationId, ...payload}),
      });
      // A site may publish thousands of operations but enable only a few.
      // Leave unauthorized operations in local preview without an error banner.
      if (action === 'describe' && reply.status === 403) return null;
      if (reply.status === 410 && payload.session) {
        if (sessionStorage.getItem(storageKey) === payload.session) sessionStorage.removeItem(storageKey);
        throw new Error('Sandbox expired. Run again to start with fresh sample data.');
      }
      const data = await reply.json().catch(() => null);
      if (!reply.ok || !data || typeof data !== 'object') {
        const message = typeof data?.error === 'string' ? data.error : 'Invalid playground response (HTTP ' + reply.status + ').';
        const advice = reply.status === 404 || reply.status === 401 || reply.status >= 500 ? recovery(reply.status) : '';
        throw new Error(advice ? message + ' ' + advice : message);
      }
      return data;
    }

    function request() {
      const payload = {mode, path_params: values(paths), body: null};
      for (const [key, field] of [...paths, ...queries]) {
        if (field.parentElement.hidden || !field.required) continue;
        if (!field.value.trim()) {
          field.focus();
          throw new Error('Enter a value for ' + key + '.');
        }
      }
      if (body.value.trim()) {
        try {
          payload.body = JSON.parse(body.value);
          if (!payload.body || typeof payload.body !== 'object' || Array.isArray(payload.body)) {
            throw new Error();
          }
        } catch {
          body.focus();
          throw new Error('Enter a valid JSON object or leave the body blank.');
        }
      }
      if (mode === 'demo') {
        return {mode, path_params: payload.path_params, query: values(queries), body: null};
      }
      if (mode === 'live') {
        if (!token.value.trim()) {
          token.focus();
          throw new Error('Enter your playground access token.');
        }
        if (oauth) {
          payload.connection = oauth.active();
          if (!payload.connection) throw new Error('Connect OAuth before sending.');
        }
        payload.query = values(queries);
        const current = http?.read(mode,language);
        if (current?.error) throw new Error(current.error);
        if (current?.headers.size) payload.headers = Object.fromEntries(current.headers);
        if (!['GET', 'HEAD', 'OPTIONS'].includes(method) &&
            !window.confirm('Send ' + method + ' ' + destination() + '?\nThis changes live data.')) {
          return null;
        }
      } else {
        payload.session = sessionStorage.getItem(storageKey);
      }
      return payload;
    }

    async function run(action) {
      if (busy || mode === 'local') return;
      clearResponse();
      const sentRevision = revision;
      try {
        const payload = action === 'execute' ? request() :
          action === 'reset' ? {session: sessionStorage.getItem(storageKey)} : {};
        if (!payload) {
          notice('Cancelled. No request was sent.');
          return;
        }
        const start = performance.now();
        if (payload.mode === 'sandbox' && !payload.session) {
          // An explicit Run authorizes one session and this request only.
          // Validate before allocation and never send after an edit or swap.
          setBusy(true, true);
          notice('Preparing sandbox…');
          const created = await post('create');
          if (!panel.isConnected || revision !== sentRevision) return;
          if (typeof created.session !== 'string' || !created.session) throw new Error('Sandbox unavailable.');
          sessionStorage.setItem(storageKey, created.session);
          ttl = created.ttl_seconds;
          payload.session = created.session;
        }
        setBusy(true, action !== 'execute');
        notice(action === 'execute' ? 'Sending request…' : 'Resetting sandbox…');
        if (action === 'execute') controller = new AbortController();
        const data = await post(action, payload);
        if (!panel.isConnected || revision !== sentRevision) return;
        if (action === 'execute') {
          if (!Number.isInteger(data.status) || !Object.hasOwn(data, 'body')) {
            throw new Error('The playground returned an incomplete response.');
          }
          showResponse(data, performance.now() - start);
        } else {
          if (typeof data.session !== 'string' || !data.session) throw new Error('Sandbox unavailable.');
          sessionStorage.setItem(storageKey, data.session);
          ttl = data.ttl_seconds;
          notice('Sample data restored.');
        }
      } catch (error) {
        if (!panel.isConnected || revision !== sentRevision) return;
        if (error.name === 'AbortError') notice('Stopped waiting for the response. The server may still process the request.');
        else if (error.name === 'TimeoutError' || error instanceof TypeError) {
          notice(method === 'GET' ? 'Check your connection and try again.' : 'No reply. Check whether the change took effect before retrying.', true);
        } else notice(error.message, true);
      } finally {
        controller = undefined;
        setBusy(false);
        showMode();
        syncToken();
      }
    }

    modes.hidden = true;
    local.checked = true;
    token.value = '';
    clearResponse();
    setBusy(false);
    showMode();
    modes.addEventListener('change', event => {
      mode = event.target.value;
      // A demo query must never become an input to a live operation.
      for (const [key, field] of queries) {
        field.value = mode === 'demo' && Object.hasOwn(queryDefaults, key) ? queryDefaults[key] : '';
      }
      token.value = '';
      notice('');
      clearResponse();
      showMode();
    });
    panel.querySelectorAll('button[data-action]').forEach(button => {
      button.addEventListener('click', () => run(button.dataset.action));
    });
    tokenRow.querySelector('[data-clear-token]')?.remove();
    const forget = document.createElement('button');
    forget.type = 'button';
    forget.textContent = 'Clear token';
    forget.dataset.clearToken = '';
    forget.hidden = true;
    token.parentElement.after(forget);
    function syncToken() {
      forget.hidden = mode !== 'live' || !token.value;
      token.setAttribute('aria-required', String(mode === 'live'));
      if (mode === 'live') execute.disabled = busy || !token.value.trim() || !!(oauth && !oauth.active());
    }
    forget.addEventListener('click', () => {
      token.value = '';
      token.dispatchEvent(new Event('input', {bubbles: true}));
      clearResponse();
      token.focus();
    });
    token.addEventListener('input', syncToken);
    modes.addEventListener('change', () => {
      execute.disabled = busy;
      syncToken();
      if (mode === 'live') token.focus();
    });
    const initialRevision = revision;
    post('describe').then(data => {
      if (!data || !panel.isConnected) return;
      ttl = data.ttl_seconds;
      if (!body.parentElement.hidden && data.example && typeof data.example === 'object' && !body.value) {
        body.value = JSON.stringify(data.example, null, 2);
      }
      try {
        sessionStorage.getItem(storageKey);
        sandbox.parentElement.hidden = !data.sandbox;
      } catch {
        sandbox.parentElement.hidden = true;
      }
      if (demo && method === 'GET' && data.demo && data.demo_base_url) {
        demoBase = data.demo_base_url;
        queryDefaults = {...data.query_defaults};
        for (const entry of panel.querySelectorAll('[data-demo-key]')) {
          const {demoKey, demoValue} = entry.dataset;
          if (data.query?.includes(demoKey)) queryDefaults[demoKey] = demoValue;
        }
        demo.parentElement.hidden = false;
      }
      if (data.live && data.live_base_url) {
        liveBase = data.live_base_url;
        http?.configure(data);
        if (data.oauth) {
          oauth = connectOAuth(data.oauth,token,post,syncToken);
          const connect = document.createElement('button');
          connect.type = 'button';
          connect.textContent = 'Connect OAuth';
          connect.dataset.connect = '';
          connect.hidden = true;
          connect.onclick = () => live.click();
          find('[data-http-add]')?.append(connect);
        }
        live.parentElement.hidden = false;
      }
      const required = new Set(data.required_query || []);
      for (const key of data.query || []) {
        addField(queries, key, required.has(key));
        if (demoBase) offerExamples(key, queries.get(key));
      }
      showMode();
      modes.hidden = !demoBase && !liveBase && sandbox.parentElement.hidden;
      refreshClient?.();
      if (modes.hidden) notice(unavailable);
      // Wait for fresh authorization and intersect with the destination's
      // approved keys. Do not override a reader who already edited this form.
      if (handoff?.mode === 'demo' && revision === initialRevision && !panel.contains(document.activeElement)) {
        if (demoBase) {
          demo.checked = true;
          demo.dispatchEvent(new Event('change', {bubbles: true}));
          restoreEditor(queries);
        } else {
          panel.scrollIntoView({block: 'center'});
        }
      }
      update();
    }).catch(() => {
      notice(unavailable, true);
      if (handoff && panel.isConnected && revision === initialRevision) panel.scrollIntoView({block: 'center'});
    }).finally(() => { handoff = undefined; });
  }

  window.addEventListener('pagehide', () => {
    document.querySelectorAll('.fura-request [data-token] input').forEach(input => {
      input.value = '';
      input.dispatchEvent(new Event('input', {bubbles: true}));
    });
  });

  register('request-preview', {
    enhance: function (root) {
      root.querySelectorAll('.fura-request[data-path]').forEach(requestPreview);
    },
  });

  register('code-copy', {
    enhance: function (root) {
      enhancePlainCode(root);
      if (copyDelegationBound) return;
      copyDelegationBound = true;
      document.addEventListener('click', async function (event) {
        var button = event.target.closest('[data-fura-copy-code]');
        if (!button) return;
        event.preventDefault();
        var wrapper = button.closest('.code-block-wrapper');
        var code = wrapper && wrapper.querySelector('pre code');
        if (!code || button.hasAttribute('aria-busy')) return;
        window.clearTimeout(resetCopy.get(button));
        button.setAttribute('aria-busy', 'true');
        var success = false;
        try {
          await copyToClipboard(wrapper.querySelector('textarea')?.value ?? code.textContent ?? '');
          success = true;
        } catch (_err) {
          // Clipboard access can be denied even on secure origins.
        } finally {
          button.removeAttribute('aria-busy');
        }
        if (button.isConnected) copyFeedback(button, success);
      });
    },
  });

  function closePageActionsMenu(fromEl) {
    var root = fromEl && fromEl.closest('[data-chirp-page-actions]');
    if (!root) return;
    if (root._x_dataStack && root._x_dataStack[0] && typeof root._x_dataStack[0].close === 'function') {
      var trigger = root.querySelector('.chirp-theme-page-actions__trigger');
      root._x_dataStack[0].close(trigger);
      return;
    }
    var menu = root.querySelector('[popover]');
    if (menu && typeof menu.hidePopover === 'function') {
      menu.hidePopover();
    }
  }

  function buildAIUrl(aiName, prompt) {
    var encodedPrompt = encodeURIComponent(prompt);
    var baseUrls = {
      claude: 'https://claude.ai/new?q=',
      chatgpt: 'https://chatgpt.com/?q=',
      gemini: 'https://gemini.google.com/app?q=',
    };
    return (baseUrls[aiName] || baseUrls.claude) + encodedPrompt;
  }

  register('page-actions', {
    enhance: function (root) {
      // Keep the ordinary link usable on a hosted export, including when
      // clipboard permissions are denied or the user opens a new tab.
      root.querySelectorAll('[data-chirp-page-actions]').forEach(function (menu) {
        var text = menu.querySelector('[data-action="copy-llm-txt"]');
        if (!text || !text.dataset.url?.startsWith('./')) return;
        var prompt = 'Please help me understand this documentation: ' +
          new URL(text.dataset.url, document.baseURI).href;
        menu.querySelectorAll('[data-ai]').forEach(function (link) {
          link.href = buildAIUrl(link.dataset.ai, prompt);
        });
      });
      if (pageActionsBound) return;
      pageActionsBound = true;

      document.addEventListener('click', async function (event) {
        // The shell owns clipboard buttons, including source paths.
        var aiLink = event.target.closest('[data-ai]');
        if (!aiLink) return;
        event.preventDefault();
        var menuRoot = aiLink.closest('[data-chirp-page-actions]');
        var copyLlmBtn = menuRoot && menuRoot.querySelector('[data-action="copy-llm-txt"]');
        var llmTxtUrl = copyLlmBtn && copyLlmBtn.getAttribute('data-url');
        if (!llmTxtUrl) {
          window.open(aiLink.getAttribute('href'), '_blank', 'noopener,noreferrer');
          return;
        }
        var originalHTML = aiLink.innerHTML;
        aiLink.innerHTML = '<span>Loading...</span>';
        try {
          var llmResponse = await fetch(llmTxtUrl);
          if (!llmResponse.ok) throw new Error('HTTP ' + llmResponse.status);
          await copyToClipboard(await llmResponse.text());
          var aiPrompt =
            'I have documentation content from ' +
            new URL(llmTxtUrl, document.baseURI).href +
            ' copied to my clipboard. Please help me understand it.';
          var aiUrl = buildAIUrl(aiLink.getAttribute('data-ai'), aiPrompt);
          aiLink.innerHTML = '<span>Copied! Opening...</span>';
          window.setTimeout(function () {
            aiLink.innerHTML = originalHTML;
            closePageActionsMenu(aiLink);
            window.open(aiUrl, '_blank', 'noopener,noreferrer');
          }, 500);
        } catch (_err2) {
          aiLink.innerHTML = originalHTML;
          window.open(aiLink.getAttribute('href'), '_blank', 'noopener,noreferrer');
        }
      });
    },
  });

  // Only the current reader's authorized links participate. Searching here
  // never expands a collapsed branch or mutates the user's navigation state.
  function sectionFinder(guide) {
    var sheet = guide.querySelector('#reader-sections');
    if (!sheet) return;
    sheet.querySelectorAll('[data-section-filter]').forEach(function (el) { el.remove(); });
    var sections = Array.from(sheet.querySelectorAll('a'));
    var descriptions = new Map(Array.from(document.querySelectorAll('.chirp-theme-shell__mega-item'),
      item => [item.href, item.querySelector('.chirp-theme-shell__mega-item-desc')?.textContent]));
    sections.forEach(function (link) {
      const description = descriptions.get(link.href);
      if (description) link.title = description.trim();
    });
    var field = document.createElement('input');
    field.dataset.sectionFilter = "";
    field.type = 'search';
    field.placeholder = document.body.dataset.furaLabelFindSection || 'Find a section or page';
    field.setAttribute('aria-label', document.body.dataset.furaLabelFilterTree || 'Filter sections and current tree');
    var results = document.createElement('div');
    results.dataset.sectionFilter = '';
    sheet.querySelector('h2').after(field);
    sheet.append(results);
    function filter() {
      var query = field.value.toLowerCase().trim();
      var matches = 0;
      results.replaceChildren();
      sections.forEach(function (link) {
        link.hidden = query !== '' && !link.textContent.toLowerCase().includes(query);
        if (!link.hidden) matches++;
      });
      if (!query) return;
      var visited = new Set(sections.map(function (link) { return link.href; }));
      // The sidebar can arrive after the reader or after a successful retry.
      var pages = document.querySelectorAll('[data-reader-nav] a[href], #docs-sidebar .chirp-theme-docs-nav a, .fura-api-links li[data-operation] a');
      pages.forEach(function (page) {
        var label = page.textContent.trim().replace(/\s+/g, ' ');
        if (visited.has(page.href) || !label.toLowerCase().includes(query)) return;
        var path = [];
        var parent = page.closest('.chirp-theme-docs-nav__section-links');
        while (parent) {
          var heading = parent.parentElement.querySelector(':scope > a, :scope > .chirp-theme-docs-nav__section-header .chirp-theme-docs-nav__summary-link');
          if (heading) path.unshift(heading.textContent.trim());
          parent = parent.parentElement.closest('.chirp-theme-docs-nav__section-links');
        }
        var link = document.createElement('a');
        link.href = page.href;
        link.textContent = label;
        if (path.length) {
          var trail = document.createElement('small');
          trail.textContent = path.join(' / ');
          link.append(trail);
        }
        results.append(link);
        visited.add(page.href);
        matches++;
      });
      if (!matches) {
        results.textContent = 'No matching sections or pages here. ';
        const search = document.querySelector('#search-modal [data-search-all]');
        if (search) {
          const link = document.createElement('a');
          const url = window.FURA_STATIC
            ? new URL(window.FURA_STATIC.basePath + '/search/', document.baseURI)
            : new URL(search.href);
          url.searchParams.set('q', field.value.trim());
          link.href = url.href;
          link.textContent = 'Search all documentation';
          results.append(link);
        }
      }
    }
    field.addEventListener('input', filter);
    sheet.addEventListener('keydown', function (event) {
      if (event.isComposing) return;
      if (event.key === 'Enter' && event.target === field && field.value.trim()) {
        event.preventDefault();
        sheet.querySelector('a:not([hidden])')?.click();
        return;
      }
      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
      var links = Array.from(sheet.querySelectorAll('a:not([hidden])'));
      if (!links.length) return;
      event.preventDefault();
      var index = links.indexOf(event.target);
      if (event.key === 'ArrowUp' && index < 0) index = 0;
      links[(index + (event.key === 'ArrowUp' ? -1 : 1) + links.length) % links.length].focus();
    });
    field.autofocus = true;
    let invoker;
    sheet.addEventListener('beforetoggle', function (event) {
      if (event.newState === 'open') {
        invoker = event.source || document.activeElement;
        field.value = '';
        filter();
      }
    });
    // Escape in a nested sheet returns to its menu item. A nonempty search
    // still gets the browser's normal first Escape to clear the query.
    sheet.addEventListener('keydown', function (event) {
      if (event.key !== 'Escape' || event.isComposing || (event.target === field && field.value)) return;
      if (!invoker?.closest('[data-fura-part="page-actions-menu"]:popover-open')) return;
      event.preventDefault();
      sheet.hidePopover();
      invoker.focus({preventScroll: true});
    });
  }

  function filterControls(list, label) {
    var previous = list.previousElementSibling;
    var filter = document.createElement('input');
    filter.type = 'search';
    filter.placeholder = label;
    filter.setAttribute('aria-label', filter.placeholder);
    if (previous?.matches('[data-directory-controls]')) {
      filter.value = previous.querySelector('input').value;
      previous.remove();
    }
    var controls = document.createElement('div');
    controls.setAttribute('data-directory-controls', '');
    var count = document.createElement('span');
    count.setAttribute('role', 'status');
    controls.append(filter, count);
    list.before(controls);
    return {filter, count};
  }

  // Keep short field values next to their labels on narrow screens. Leave
  // complex tables (spans, nested headers or controls) in their original form.
  var boundTables = new WeakSet();
  function enhanceTable(table) {
    if (boundTables.has(table) || table.tBodies.length !== 1 || table.tHead?.rows.length !== 1 ||
        table.tFoot || table.querySelector('[rowspan],[colspan],input,button,table')) return;
    var body = table.tBodies[0];
    if (body.rows.length < 25) return;
    var headers = Array.from(table.tHead.rows[0].cells, cell => cell.textContent.trim());
    var rows = Array.from(body.rows);
    if (headers.some(label => !label) || rows.some(row => row.cells.length !== headers.length)) return;
    boundTables.add(table);
    if (headers.length >= 4 && headers.length <= 5 &&
        rows.every(row => row.cells[0].querySelector('code'))) {
      table.classList.add('fura-records');
      for (var row of rows) {
        for (var i = 1; i < headers.length; i++) row.cells[i].dataset.field = headers[i];
      }
    }
    var {filter, count} = filterControls(table, 'Filter table');
    var terms = rows.map(row => Array.from(row.cells, cell => cell.textContent).join(' ').toLowerCase());
    function update() {
      var query = filter.value.trim().toLowerCase();
      var shown = 0;
      rows.forEach(function (row, index) {
        var match = terms[index].includes(query);
        if (row.hidden === match) row.hidden = !match;
        if (match) shown++;
      });
      count.textContent = shown ? shown + ' of ' + rows.length : 'No matching rows';
    }
    filter.addEventListener('input', update);
    update();
  }

  // Keep every destination in the HTML for search engines and no-script readers.
  // History restores markup without listeners, so rebuild only the controls.
  var boundDirectories = new WeakSet();
  function enhanceDirectory(list) {
    if (boundDirectories.has(list)) return;
    boundDirectories.add(list);
    var batch = 12;
    var rows = Array.from(list.children, function (el) {
      return {el: el, title: el.textContent.trim().toLowerCase()};
    });
    var {filter, count} = filterControls(list, list.dataset.pageDirectory);
    var oldMore = list.nextElementSibling;
    if (oldMore?.matches('[data-directory-more]')) oldMore.remove();
    var more = document.createElement('button');
    more.type = 'button';
    more.setAttribute('data-directory-more', '');
    more.textContent = 'Show more pages';
    list.after(more);
    var matches;
    var shown;

    function reveal() {
      var start = shown;
      shown = Math.min(shown + batch, matches.length);
      for (var row of matches.slice(start, shown)) row.el.hidden = false;
      count.textContent = shown ? shown + ' of ' + matches.length : 'No matching pages';
      more.hidden = shown >= matches.length;
      if (start) matches[start].el.querySelector('a').focus();
    }

    function reset() {
      var needle = filter.value.trim().toLowerCase();
      matches = rows.filter(function (row) { return row.title.includes(needle); });
      for (var row of rows) row.el.hidden = true;
      shown = 0;
      reveal();
    }

    more.addEventListener('click', reveal);
    filter.addEventListener('input', reset);
    reset();
  }

  register('directories', {
    enhance: function (root) {
      root.querySelectorAll('[data-page-directory]').forEach(enhanceDirectory);
      root.querySelectorAll('.docs-content > table:not(.fura-options)').forEach(enhanceTable);
    },
  });

  function pageConnections(guide, article) {
    var outgoing = guide.querySelector('[data-reader-outgoing]');
    if (!outgoing) return;
    var seen = new Set();
    var content = article.querySelector('.chirp-theme-docs-layout__content') || article;
    content.querySelectorAll('a[href]').forEach(function (ref) {
      if (ref.origin !== location.origin || ref.pathname === location.pathname ||
          seen.has(ref.pathname) || !ref.textContent.trim()) return;
      var link = document.createElement('a');
      link.href = ref.href;
      link.textContent = ref.textContent.trim();
      outgoing.append(link);
      seen.add(ref.pathname);
    });
    outgoing.hidden = seen.size === 0;
  }

  // Use the same Markdown sidecars for live, frozen and prefixed static
  // pages. Never treat a sign-in page or a redirect as document content.
  async function readMarkdown(page, signal) {
    var url = new URL(page, location.href);
    url.pathname = url.pathname.replace(/\/?$/, '/index.md');
    url.search = url.hash = '';
    var response = await fetch(url, { mode: 'same-origin', redirect: 'error', signal: signal });
    if (!response.ok || /html/i.test(response.headers.get('Content-Type') || '')) {
      throw new Error('Markdown unavailable');
    }
    return response.text();
  }

  function previewMarkdown(guide) {
    var sheet = guide.querySelector('#reader-formats');
    if (!sheet) return;
    var preview = sheet.querySelector('pre');
    var print = sheet.querySelector('[data-reader-print]');
    print.hidden = false;
    print.addEventListener('click', function () {
      sheet.hidePopover();
      window.print();
    });
    var request;
    sheet.addEventListener('toggle', async function (event) {
      if (request) request.abort();
      if (event.newState !== 'open') return;
      request = new AbortController();
      preview.hidden = false;
      preview.textContent = 'Loading Markdown…';
      try {
        preview.textContent = await readMarkdown(location.href, request.signal);
      } catch (error) {
        if (error.name !== 'AbortError') preview.textContent = 'Preview unavailable. Use Open Markdown to retry.';
      }
    });
  }

  function restoreReaderLink() {
    var resume = document.querySelector('[data-reader-resume]');
    if (resume && document.referrer) {
      var previous = new URL(document.referrer);
      var base = location.pathname.replace(/portal\/?$/, '');
      if (previous.origin === location.origin && previous.pathname.startsWith(base + 'docs/') &&
          !previous.pathname.includes('/_') && previous.pathname.endsWith('/')) {
        resume.href = previous.pathname;
        resume.hidden = false;
      }
    }
  }

  window.addEventListener('pageshow', restoreReaderLink);

  // One floating label for reader and author tools, including controls added
  // after a swap. Icons require an accessible name. A title can add a shortcut
  // or a compact version of the name. Never echo a visible text label.
  const toolScope = [
    '[data-reader-tools]', '[data-chirp-page-actions]', '[data-reader-bar]',
    '.fura-request', '.fura-api-reference__source', '.fura-console', '.fura-code-viewer',
    '.fura-author-chrome', '.fura-writing-bar', '.fura-popover', '.fura-organizer',
    '#author-dashboard', '#search-modal', '[data-bookmark]', '.heading-anchor', '.code-header-inline'
  ].join(',');
  let hint, hintTool, hintTitle, hintTimer;
  function hideReaderHint() {
    clearTimeout(hintTimer);
    hint?.remove();
    if (hintTitle && !hintTool.title) hintTool.title = hintTitle;
    hint = hintTool = hintTitle = null;
  }

  function placeHint(tool, text, feedback) {
    const rect = tool.getBoundingClientRect();
    if (!tool.isConnected || !rect.width || rect.bottom < 0 || rect.top > innerHeight) {
      hideReaderHint();
      return;
    }
    hint = document.createElement('span');
    hint.dataset.readerTooltip = '';
    // The icon already has a name. Only a new action result needs announcing.
    if (feedback) hint.setAttribute('role', 'status');
    else hint.setAttribute('aria-hidden', 'true');
    const layer = tool.closest('dialog[open], :popover-open');
    if (layer && hint.showPopover) hint.popover = 'manual';
    (layer || document.body).append(hint);
    if (hint.popover) hint.showPopover();
    hint.textContent = text;
    const size = hint.getBoundingClientRect();
    const edge = 8;
    const right = document.documentElement.clientWidth - size.width - edge;
    const bottom = innerHeight - size.height - edge;
    const left = rect.left + (rect.width - size.width) / 2;
    // Leave the document title below the writing bar unobstructed.
    const above = rect.top - size.height - edge;
    const top = above >= edge ? above : rect.bottom + edge;
    hint.style.left = Math.round(Math.max(edge, Math.min(left, right))) + 'px';
    hint.style.top = Math.round(Math.max(edge, Math.min(top, bottom))) + 'px';
    if (feedback) {
      hintTimer = setTimeout(hideReaderHint, 1800);
    } else {
      // Allow the pointer to cross the small gap and rest on the hint.
      hint.onpointerenter = () => clearTimeout(hintTimer);
      hint.onpointerleave = hideReaderHint;
    }
  }

  function toolHint(event) {
    if (event.pointerType === 'touch') return;
    const tool = event.target.closest?.(':is(button, a, summary)[aria-label]');
    if (!tool || !tool.closest(toolScope)) return;
    if (tool === hintTool) {
      if (event.type === 'pointerover' && hintTitle === tool.title) tool.removeAttribute('title');
      return;
    }
    const keyboard = event.type === 'focusin';
    if (keyboard && !tool.matches(':focus-visible')) return;
    if (tool.matches(':disabled, [data-copy-state], .copied, .copy-failed') ||
        !tool.querySelector('svg, b, i')) return;
    // Copy buttons can have a visually hidden label or a visible one.
    const label = tool.querySelector('span');
    const icon = tool.matches('[data-format]') || (label && label.offsetWidth <= 1);
    if (!icon && tool.innerText.trim()) return;
    hideReaderHint();
    hintTool = tool;
    hintTitle = tool.title;
    // Avoid a second native hover bubble. On keyboard focus retain the
    // title as an accessible description, including any shortcut.
    if (hintTitle && !keyboard) tool.removeAttribute('title');
    const show = () => placeHint(tool, hintTitle || tool.getAttribute('aria-label'), false);
    if (keyboard) show();
    else hintTimer = setTimeout(show, 260);
  }
  document.addEventListener('pointerover', toolHint);
  document.addEventListener('focusin', toolHint);
  document.addEventListener('pointerout', event => {
    if (!hintTool?.contains(event.target) || hintTool.contains(event.relatedTarget)) return;
    if (hint) hintTimer = setTimeout(hideReaderHint, 150);
    else hideReaderHint();
  });
  document.addEventListener('focusout', event => {
    if (hintTool?.contains(event.target)) hideReaderHint();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') hideReaderHint();
  }, true);
  for (const name of ['click', 'pointerdown', 'pointercancel', 'scroll']) {
    document.addEventListener(name, hideReaderHint, true);
  }
  window.addEventListener('resize', hideReaderHint);
  window.addEventListener('pagehide', hideReaderHint);

  // Keep one source of heading targets when the desktop page map is hidden.
  function syncOutline() {
    var metadata = document.querySelector('[data-reader-metadata], [data-reader-bar] ~ :where(#fura-page-stage) > .chirp-theme-docs-layout .fura-hero__metadata');
    if (!metadata) return;
    var items = document.querySelectorAll('[data-reader-toc] a[href^="#"], #toc-panel .toc-link[href^="#"]');
    var previous = metadata.querySelector('[data-reader-outline]');
    if (previous) previous.remove();
    if (!items.length) return;
    var outline = document.createElement('details');
    outline.setAttribute('data-reader-outline', '');
    var summary = document.createElement('summary');
    summary.textContent = document.querySelector('[data-reader-guide]')?.dataset.outlineLabel || 'On this page';
    var nav = document.createElement('nav');
    nav.setAttribute('aria-label', summary.textContent);
    items.forEach(function (item) {
      var link = document.createElement('a');
      link.href = item.getAttribute('href');
      // The compact list is flat. Mirror the actual nesting, including skipped heading levels.
      let depth = 0;
      let group = item.closest('.toc-subitems');
      while (group) {
        depth++;
        group = group.parentElement.closest('.toc-subitems');
      }
      link.style.setProperty('--outline-depth', depth);
      link.textContent = (item.querySelector('.chirp-theme-doc-toc__label') || item).textContent.trim();
      nav.append(link);
    });
    outline.addEventListener('toggle', () => {
      const current = nav.querySelector('[aria-current]');
      if (outline.open && current) {
        nav.scrollTop = Math.max(0, current.offsetTop - nav.clientHeight / 2);
      }
    });
    nav.addEventListener('click', function (event) {
      if (event.target.closest('a')) outline.open = false;
    });
    outline.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') {
        outline.open = false;
        summary.focus();
      }
    });
    outline.append(summary, nav);
    metadata.prepend(outline);
    document.dispatchEvent(new Event('fura:outline-ready'));
  }

  document.addEventListener('click', function (event) {
    var open = document.querySelector('[data-reader-outline][open]');
    if (open && !open.contains(event.target)) open.open = false;
  });

  var readyGuides = new WeakSet();
  var readyTools = new WeakSet();

  // The guide holds native popovers. Keep them in place, moving only their
  // invokers so live, exported and restored pages always have a single set.
  const compactTools = window.matchMedia('(width < 80rem)');
  function arrangePageTools() {
    const layout = document.querySelector('.chirp-theme-docs-layout');
    const guide = layout?.querySelector('.docs-guide[data-reader-guide]');
    const actions = layout?.querySelector('.fura-hero__actions [data-chirp-page-actions]');
    const menu = actions?.querySelector('[data-fura-part="page-actions-menu"]');
    if (!guide || !menu || !menu.showPopover) return;
    const bar = guide.querySelector('[data-reader-tools]:not([data-reader-explore])');
    const explore = layout.querySelector('[data-reader-explore]');
    const focus = layout.querySelector('[data-reader-focus]');
    const copy = actions.querySelector('[data-action="copy-url"]');
    const sections = layout.querySelector('[data-reader-tools] [popovertarget="reader-sections"]');
    const siteMenu = document.querySelector('.docs-bar .gilded .tools .menu');
    const spaces = layout.querySelector('[data-reader-tools] .docs-spaces')
      || siteMenu?.parentElement.querySelector('.docs-spaces');
    if (!bar || !explore || !focus || !copy || !sections || !spaces) return;
    if (menu.matches(':popover-open')) menu.hidePopover();
    guide.toggleAttribute('data-compact', compactTools.matches);
    guide.setAttribute('data-page-tools', '');
    if (menu.contains(copy)) actions.prepend(copy);
    if (!actions.contains(focus)) actions.prepend(focus);
    if (!menu.contains(explore)) menu.prepend(explore);
    // CSS follows the live catalog and deferred reference browser. Either may
    // mount after this menu, including on a restored history entry.
    if (!explore.contains(sections)) explore.append(sections);
    if (siteMenu && !compactTools.matches) siteMenu.before(spaces);
    else explore.append(spaces);
    const studio = bar.querySelector('[data-reader-studio]');
    // Author menus already link to the same Studio page. Keep the reader
    // fallback for skins without that action and unenhanced navigation.
    if (studio && !Array.from(menu.querySelectorAll('a[href]')).some(a => a.href === studio.href)) {
      explore.append(studio);
    }
    const info = layout.querySelector('.fura-hero__metadata > [data-reader-byline]');
    if (info) menu.append(info);
  }
  compactTools.addEventListener('change', arrangePageTools);

  function readerTools(guide) {
    var toggle = guide.querySelector('[data-reader-toggle]');
    if (!toggle || readyTools.has(toggle)) return;
    readyTools.add(toggle);
    toggle.hidden = false;
    toggle.setAttribute('aria-expanded', 'false');
    toggle.addEventListener('click', function () {
      var open = toggle.getAttribute('aria-expanded') === 'true';
      toggle.setAttribute('aria-expanded', String(!open));
    });
    guide.addEventListener('keydown', function (event) {
      if (event.key !== 'Escape' || document.querySelector(':popover-open')) return;
      if (toggle.getAttribute('aria-expanded') !== 'true') return;
      toggle.setAttribute('aria-expanded', 'false');
      toggle.focus();
      event.preventDefault();
    });
  }

  // Focus hides a persistent rail. Suspend the tab preference while the
  // layout uses a drawer, including when the reader rotates or zooms.
  const docsRail = window.matchMedia('(min-width: 64rem)');
  const vanillaRail = window.matchMedia('(min-width: 48rem)');
  let focusPreferred = false;
  function hasReaderRail(focus) {
    return (focus.closest('.vanilla-page') ? vanillaRail : docsRail).matches;
  }

  function syncReaderFocus(focus) {
    const label = focus.querySelector('span');
    // History snapshots can already contain the translated restore label.
    focus.dataset.focusMode ??= focus.getAttribute('aria-label');
    focus.dataset.focusLabel ??= label?.textContent || '';
    focus.hidden = !hasReaderRail(focus);
    const active = !focus.hidden && focusPreferred;
    const restore = focus.dataset.restoreLabel || 'Show navigation';
    focus.setAttribute('aria-pressed', String(active));
    focus.setAttribute('aria-label', active ? restore : focus.dataset.focusMode);
    if (label) label.textContent = active ? restore : focus.dataset.focusLabel;
  }

  function updateReaderRail() {
    const focus = document.querySelector('[data-reader-focus]');
    if (focus) syncReaderFocus(focus);
  }
  docsRail.addEventListener('change', updateReaderRail);
  vanillaRail.addEventListener('change', updateReaderRail);

  // Restore geometry before history positions the article. The other reader
  // enhancements wait two frames for styles and layout measurements.
  function restoreReaderLayout(root) {
    const guide = root.querySelector('[data-reader-guide]');
    if (!guide || readyGuides.has(guide)) return;
    // Retain the original fragment target when Markdown repeats the masthead.
    var title = document.querySelector('[data-reader-title], .chirp-theme-docs-layout__hero h1');
    var first = document.querySelector(':is([data-reader-article], .docs-content) > h1:first-child');
    if (first && title) {
      first.toggleAttribute('data-reader-repeat', first.textContent.trim() === title.textContent.trim());
    }
    const focus = root.querySelector('[data-reader-focus]');
    if (focus) {
      try { focusPreferred = sessionStorage.getItem('fura-reader-focus') === '1'; } catch {}
      focus.setAttribute('aria-pressed', String(hasReaderRail(focus) && focusPreferred));
    }
  }

  function enhanceReader() {
    restoreReaderLink();
    var guide = document.querySelector('[data-reader-guide]');
    var article = document.querySelector('[data-reader-article], #page-content .chirp-theme-docs-layout__article-slot');
    if (!guide || !article || readyGuides.has(guide)) return;
    readyGuides.add(guide);
    readerTools(guide);
    guide.dataset.ready = 'true';
    syncOutline();
    var words = article.textContent.trim().split(/\s+/).length;
    var time = document.querySelector('[data-reader-time]');
    if (time) time.textContent = (time.dataset.readerTimeLabel || '{count} min read').replace('{count}', String(Math.ceil(words / 220)));
    // History snapshots may already have the compact controls in the hero.
    var reader = guide.closest('.chirp-theme-docs-layout') || guide;
    var focus = reader.querySelector('[data-reader-focus]');
    reader.querySelectorAll('[data-reader-tools] [aria-label], [data-reader-focus]').forEach(tool => {
      tool.removeAttribute('title');
    });
    if (focus) {
      syncReaderFocus(focus);
      focus.addEventListener('click', function () {
        if (focus.hidden) return;
        const active = !focusPreferred;
        // Keep the visible passage in place as the reading column reflows.
        const box = article.getBoundingClientRect();
        const passage = box.top < 0 && Array.from(article.querySelectorAll('h2,h3,p,pre,li,table'))
          .find(node => node.getBoundingClientRect().bottom > 96);
        const top = passage ? passage.getBoundingClientRect().top : null;
        focusPreferred = active;
        syncReaderFocus(focus);
        if (top !== null) requestAnimationFrame(() => {
          if (passage.isConnected) window.scrollBy({top: passage.getBoundingClientRect().top - top, behavior: 'instant'});
        });
        try {
          if (active) sessionStorage.setItem('fura-reader-focus', '1');
          else sessionStorage.removeItem('fura-reader-focus');
        } catch {}
      });
    }
    if (!guide.closest('[data-reference-layout]')) {
      const examples = article.querySelectorAll('.code-block-wrapper pre code');
      const byline = reader.querySelector('.docs-byline');
      if (examples.length > 1 && byline) {
        const browse = byline.querySelector('[data-examples]') || document.createElement('button');
        browse.type = 'button';
        browse.dataset.examples = '';
        browse.textContent = examples.length + ' examples';
        browse.title = 'Browse code examples';
        browse.addEventListener('click', () => examples[0].closest('.code-block-wrapper')
          .querySelector('[data-expand-code]')?.click());
        byline.append(browse);
      }
    }
    arrangePageTools();
    sectionFinder(guide);
    previewMarkdown(guide);
    guide.querySelector('#reader-links')?.addEventListener('beforetoggle', function (event) {
      if (event.newState === 'open') pageConnections(guide, article);
    }, { once: true });
  }

  register('reader', { enhance: enhanceReader, cleanup: hideReaderHint });

  register('toc', {
    enhance: function (root) {
      if (window.FuraDocsTOC) {
        window.FuraDocsTOC.init(root);
      }
    },
    cleanup: function (root) {
      if (window.FuraDocsTOC) {
        window.FuraDocsTOC.cleanup(root);
      }
    },
  });

  register('theme-menu', {
    enhance: function (root) {
      window.FuraDocsTheme?.enhance(root);
    },
  });

  register('docs-nav', {
    enhance: function (root) {
      if (window.FuraDocsNav) {
        window.FuraDocsNav.enhance(root);
      }
    },
  });

  window.FuraDocs = window.FuraDocs || {};
  window.FuraDocs.examples = { get language() { return preferredLanguage; }, selectLanguage };
  window.FuraDocs.enhance = {
    register: register,
    refresh: refresh,
    cleanup: cleanup,
    enhance: enhance,
  };

  window.FuraDocsChrome = { refresh: refresh };

  window.furaDocsTabSet = function (initial, syncKey, tabIds) {
    tabIds = tabIds || [];
    var storageKey = syncKey && syncKey.toLowerCase() !== 'none' ? 'fura-tabs-sync-' + syncKey : '';
    var active = initial;
    if (storageKey) {
      try {
        var stored = localStorage.getItem(storageKey);
        if (stored !== null && stored !== '') {
          var storedIndex = parseInt(stored, 10);
          if (!isNaN(storedIndex) && tabIds[storedIndex]) {
            active = tabIds[storedIndex];
          } else if (tabIds.indexOf(stored) !== -1) {
            active = stored;
          }
        }
      } catch (_err) {}
    }
    if (tabIds.length && tabIds.indexOf(active) === -1) {
      active = initial;
    }
    return {
      active: active,
      tabIds: tabIds,
      pick: function (id) {
        var clickedIndex = tabIds.indexOf(id);
        this.active = id;
        if (syncKey && syncKey.toLowerCase() !== 'none' && clickedIndex !== -1) {
          document.querySelectorAll('[data-sync="' + syncKey + '"]').forEach(function (el) {
            var stack = el._x_dataStack && el._x_dataStack[0];
            if (!stack || !stack.tabIds) return;
            if (clickedIndex < stack.tabIds.length) {
              stack.active = stack.tabIds[clickedIndex];
            }
          });
        }
        if (!storageKey) return;
        try {
          localStorage.setItem(storageKey, String(clickedIndex >= 0 ? clickedIndex : 0));
        } catch (_err2) {}
      },
    };
  };

  document.addEventListener('click', async function (event) {
    const link = event.target.closest('[data-reader-guide] a[data-catalog-explorer], [data-reader-workspace] a[data-catalog-explorer]');
    if (!link || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey || !window.HTMLDialogElement) return;
    event.preventDefault();
    try {
      const explorer = await import('./catalog-explorer.js');
      if (link.isConnected && !document.querySelector('dialog.catalog-explorer')) {
        explorer.openExplorer(link);
      }
    } catch (error) {
      console.warn('Catalog explorer unavailable. Opening catalog.json.', error);
      if (link.isConnected) location.assign(link.href);
    }
  });

  (function bootstrapEnhancements() {
    var run = function () {
      // Collapse the phone toolbar before load, without waiting for layout measurements.
      const guide = document.querySelector('[data-reader-guide]');
      if (guide) readerTools(guide);
      refresh(document.getElementById('page-root') || document);
    };
    // Wait for all deferred reference modules before the first reader refresh.
    if (document.readyState !== "complete") {
      document.addEventListener('DOMContentLoaded', run, { once: true });
    } else {
      run();
    }
  })();

  // Large "Linked from" lists (> 50 pages) load their full list on first open.
  // Without JavaScript the <noscript>-free fallback link opens the list page.
  document.addEventListener('toggle', function (event) {
    const details = event.target;
    if (!(details instanceof HTMLDetailsElement) || !details.open) return;
    const src = details.getAttribute('data-fura-backlinks-src');
    const body = details.querySelector('[data-fura-backlinks-body]');
    if (!src || !body || details.hasAttribute('data-fura-backlinks-loaded')) return;
    details.setAttribute('data-fura-backlinks-loaded', '');
    fetch(src, { credentials: 'same-origin' })
      .then(function (response) {
        if (!response.ok) throw new Error(String(response.status));
        return response.text();
      })
      .then(function (html) {
        const doc = new DOMParser().parseFromString(html, 'text/html');
        const list = doc.querySelector('[data-fura-backlinks-list]');
        if (!list) throw new Error('missing list');
        body.replaceChildren(document.importNode(list, true));
      })
      .catch(function () {
        details.removeAttribute('data-fura-backlinks-loaded');
      });
  }, true);

})();
