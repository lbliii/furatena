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
    for (var i = 0; i < modules.length; i += 1) {
      if (modules[i].enhance) {
        modules[i].enhance(root);
      }
    }
  }

  function refresh(root) {
    root = root || document.getElementById('page-root') || document;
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
            copyToClipboardFn(url)
              .then(function () {
                link.innerHTML = copiedIcon;
                link.classList.add('copied');
                link.setAttribute('aria-label', 'Link copied!');
                window.setTimeout(function () {
                  link.innerHTML = linkIcon;
                  link.classList.remove('copied');
                  link.setAttribute('aria-label', 'Copy link to this section');
                  link.blur();
                }, 2000);
              })
              .catch(function () {
                link.setAttribute('aria-label', 'Failed to copy link');
              });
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
      if (pre.closest('.code-block-wrapper, .mermaid, [data-mermaid]')) return;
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
    button.setAttribute('aria-label', success ? 'Code copied!' : 'Retry copying code');
    status.textContent = success ? 'Code copied' : 'Copy failed. Retry or select the code manually.';
    resetCopy.set(button, window.setTimeout(function () {
      button.classList.remove('copied', 'copy-failed');
      button.setAttribute('aria-label', 'Copy');
      button.innerHTML = COPY_ICON;
      status.textContent = '';
      resetCopy.delete(button);
    }, 2000));
  }

  // Leave the full article in place for browser find, deep links and print.
  // On directory pages filter existing links, preserving their route attributes.
  const initializedReferences = new WeakSet();
  function referenceFilter(title, placeholder, entries, directory) {
    const nav = document.createElement(directory ? 'div' : 'nav');
    nav.className = 'fura-jump';
    nav.setAttribute('aria-label', title);
    if (directory) nav.setAttribute('role', 'search');
    const label = document.createElement('label');
    label.textContent = title;
    const search = document.createElement('input');
    search.type = 'search';
    search.placeholder = placeholder;
    search.spellcheck = false;
    search.autocomplete = 'off';
    const count = document.createElement('span');
    count.setAttribute('role', 'status');
    const links = document.createElement('div');
    let first;
    function filter() {
      const words = search.value.trim().toLowerCase().split(/\s+/);
      const matches = entries.filter(entry => {
        const match = words.every(word => entry.text.includes(word));
        if (directory) entry.link.parentElement.hidden = !match;
        return match;
      });
      first = matches[0]?.link;
      count.textContent = first ? matches.length + ' of ' + entries.length : 'No matches';
      if (!directory) links.replaceChildren(...matches.map(entry => entry.link));
    }
    search.addEventListener('input', filter);
    search.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.isComposing && first) {
        event.preventDefault();
        first.click();
      }
    });
    label.append(search);
    nav.append(label, count);
    if (!directory) nav.append(links);
    filter();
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
      }));
      if (entries.length) {
        directory.classList.add('fura-directory');
        directory.before(referenceFilter(
          endpoints ? 'Filter operations' : 'Filter modules',
          endpoints ? 'Method, path or name' : 'Find a module',
          entries, true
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
  function requestExample(language, method, url, body) {
    const quote = JSON.stringify;
    const relative = url.startsWith('/');
    if (language === 'python') {
      const imports = relative ? 'import os\n' : '';
      const args = [quote(method), (relative ? 'os.environ["API_BASE_URL"] + ' : '') + quote(url)];
      if (body) args.push('headers={"Content-Type": "application/json"}', 'data=' + quote(body) + '.encode("utf-8")');
      return imports + 'import requests\n\nresponse = requests.request(\n    ' + args.join(',\n    ') + ',\n)\nprint(response.text)';
    }
    if (language === 'js') {
      const options = {method};
      if (body) Object.assign(options, {headers: {'Content-Type': 'application/json'}, body});
      return 'const response = await fetch(\n  ' + quote(url) + ',\n  ' +
        JSON.stringify(options, null, 2).replaceAll('\n', '\n  ') + '\n);\nconsole.log(await response.text());';
    }
    const shell = value => "'" + value.replaceAll("'", "'\\''") + "'";
    const base = relative ? '"$API_BASE_URL"' : '';
    const args = ['curl --request ' + shell(method), '--url ' + base + shell(url)];
    if (body) args.push("--header 'Content-Type: application/json'", '--data-raw ' + shell(body));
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

  function apiCopy(button, read) {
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
    const items = Array.from(list.querySelectorAll('li[data-operation]'));
    const groups = new Map();
    for (const item of items) {
      const group = item.dataset.group || 'Other';
      if (!groups.has(group)) groups.set(group, []);
      groups.get(group).push(item);
    }
    if (groups.size > 1) {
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
    search.hidden = false;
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
    });
    search.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.isComposing) list.querySelector('li[data-operation]:not([hidden]) a')?.click();
    });
  }

  // Derive a read-only example from the documented shape. Never display a
  // generated example as a gateway response or use it as a request payload.
  function responseSchema(article, panel) {
    const fields = article.querySelector('.fura-response-fields');
    const example = panel.querySelector('[data-response-example]');
    if (!fields || !example) return;
    const groups = new Map();
    const sample = row => {
      if (row.dataset.sample) return JSON.parse(row.dataset.sample);
      const props = Array.from(row.querySelectorAll(':scope > dd > details > dl > div'));
      const nested = props.length ? Object.fromEntries(props.map(pair)) : {};
      switch (row.dataset.type) {
        case 'integer': case 'number': return 0;
        case 'boolean': return false;
        case 'array': return props.length ? [nested] : [];
        case 'object': return nested;
        case 'string': return 'string';
        default: return null;
      }
    };
    const pair = row => [row.querySelector('dt code').textContent, sample(row)];
    for (const row of fields.querySelectorAll(':scope > dl > [data-variant]')) {
      const label = row.dataset.variant;
      if (!groups.has(label)) groups.set(label, []);
      groups.get(label).push(row);
    }
    if (!groups.size) return;
    fields.querySelector('.fura-response-switch')?.remove();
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
      panel.querySelector('[data-example-status]').textContent = active[0].dataset.code;
      paintExample(example, JSON.stringify(Object.fromEntries(active.map(pair)), null, 2));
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
      main.append(article.querySelector('.fura-api-reference__source'),
        section.querySelector('#api-operation-summary'), editor);
      while (section.nextElementSibling) main.append(section.nextElementSibling);
      panel.prepend(main);
    }
    responseSchema(article, panel);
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
    if (title?.querySelector('button')) {
      apiCopy(title.querySelector('button'), () => path);
    } else if (title && title.childElementCount === 0 && title.textContent === method + ' ' + path) {
      const verb = document.createElement('span');
      verb.className = 'fura-verb';
      verb.dataset.method = method;
      verb.textContent = method;
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.textContent = 'Copy path';
      apiCopy(copy, () => path);
      title.replaceChildren(verb, ' ' + path, copy);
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
    let language = find('[data-lang][aria-pressed="true"]')?.dataset.lang || 'curl';
    setupRequestLayout(panel, article, rail);
    rail.hidden = false;
    find('.fura-request__bar').hidden = false;
    snippet.hidden = false;
    apiCopy(find('[data-api-copy="snippet"]'), () => snippet.textContent);
    const languages = panel.querySelectorAll('[data-lang]');
    for (const button of languages) {
      button.addEventListener('click', () => {
        language = button.dataset.lang;
        for (const option of languages) option.setAttribute('aria-pressed', String(button === option));
        update();
      });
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
    let mode = 'local';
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
        mode === 'local' && server ? server.value : '';
      const target = path.replace(/\{([^{}]+)\}/g, (token, key) => {
        const value = paths.get(key).value;
        return value ? encodeURIComponent(value.toWellFormed()) : token;
      });
      const fields = mode === 'local' ? localQueries : queries;
      const query = mode === 'sandbox' ? '' : new URLSearchParams(values(fields)).toString();
      return base.replace(/\/+$/, '') + target + (query ? '?' + query : '');
    }

    function update() {
      const json = body.value.trim();
      const target = destination();
      const example = requestExample(language, method, target, json);
      baseNote.hidden = !target.startsWith('/') || language === 'js';
      paintExample(snippet, example);
      preview.textContent = method + ' ' + target + (json ? '\n\n' + json : '');
    }

    inputs.replaceChildren();
    for (const [, key] of path.matchAll(/\{([^{}]+)\}/g)) addField(paths, key);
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
    if (more.childElementCount > 1) localFields.append(more);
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
    const modes = find('[role="radiogroup"]');
    if (!playgroundUrl || !modes) return;
    const local = modes.querySelector('[value="local"]');
    const demo = modes.querySelector('[value="demo"]');
    const sandbox = modes.querySelector('[value="sandbox"]');
    const live = modes.querySelector('[value="live"]');
    const token = find('[data-token] input');
    const create = find('[data-action="create"]');
    const reset = find('[data-action="reset"]');
    const execute = find('[data-action="execute"]');
    const result = find('.fura-request__result');
    const response = find('[data-response]');
    const responseStatus = find('[data-response-status]');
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
      paintExample(response, full ? fullJSON : summaryJSON || fullJSON);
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

    function clearResponse() {
      revision++;
      result.hidden = true;
      response.textContent = '';
      responseStatus.textContent = '';
      selectedId = summaryJSON = fullJSON = '';
      if (firstMatch) {
        firstMatch.querySelector('strong').textContent = '';
        firstMatch.querySelector('code').textContent = '';
      }
      notice('');
    }

    function showResponse(data) {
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
      responseStatus.textContent = 'Response · HTTP ' + data.status;
      displayResponse(false);
      result.hidden = false;
      notice('Response received · HTTP ' + data.status, data.status >= 400);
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
      token.parentElement.hidden = !isLive;
      create.hidden = !inSandbox || active;
      reset.hidden = !active;
      execute.hidden = !isDemo && !isLive && !active;
      execute.textContent = isDemo ? 'Send request' : isLive ? 'Send live request' : 'Run in sandbox';
      if (isDemo) {
        hint.textContent = 'Read-only GET request to ' + demoBase + '. No token required.';
      } else if (isLive) {
        hint.textContent = 'Live request to ' + liveBase + '. Changes affect real data.';
      } else if (inSandbox) {
        const duration = ttl % 60 ? ttl + ' seconds' : ttl === 60 ? '1 minute' : ttl / 60 + ' minutes';
        hint.textContent = (active ? 'Sandbox active in this tab. ' : 'Start with sample data. ') +
          'Sessions last ' + duration + '. Reset restores the sample data.';
      } else {
        hint.textContent = 'Local preview only. No request is sent.';
      }
      update();
    }

    function setBusy(state, lockFields = false) {
      busy = state;
      panel.setAttribute('aria-busy', String(state));
      panel.querySelectorAll('input, select, textarea, button[data-action]').forEach(control => {
        control.disabled = state && (lockFields || control.matches('button[data-action]'));
      });
    }

    // Only the operator-configured gateway receives requests. Neither the
    // OpenAPI server selector nor the example URL can change this destination.
    async function post(action, payload = {}) {
      const url = new URL(playgroundUrl, location.href);
      if (!['http:', 'https:'].includes(url.protocol) || !url.pathname.endsWith('/_api/try-it')) {
        throw new Error(unavailable);
      }
      const headers = {'Content-Type': 'application/json'};
      if (payload.mode === 'live') headers.Authorization = 'Bearer ' + token.value.trim();
      const reply = await fetch(url, {
        method: 'POST',
        headers,
        credentials: 'omit',
        redirect: 'error',
        cache: 'no-store',
        referrerPolicy: 'no-referrer',
        signal: AbortSignal.timeout(30000),
        body: JSON.stringify({action, node_id: nodeId, operation_id: operationId, ...payload}),
      });
      if (reply.status === 410 && payload.session) {
        if (sessionStorage.getItem(storageKey) === payload.session) sessionStorage.removeItem(storageKey);
        throw new Error('Sandbox expired. Create a new sandbox to continue.');
      }
      const data = await reply.json().catch(() => null);
      if (!reply.ok || !data || typeof data !== 'object') {
        throw new Error(typeof data?.error === 'string' ? data.error : 'Invalid playground response (HTTP ' + reply.status + ').');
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
        payload.query = values(queries);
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
        setBusy(true, action !== 'execute');
        notice(action === 'execute' ? 'Sending request…' : 'Preparing sandbox…');
        const data = await post(action, payload);
        if (!panel.isConnected || revision !== sentRevision) return;
        if (action === 'execute') {
          if (!Number.isInteger(data.status) || !Object.hasOwn(data, 'body')) {
            throw new Error('The playground returned an incomplete response.');
          }
          showResponse(data);
        } else {
          if (typeof data.session !== 'string' || !data.session) throw new Error('Sandbox unavailable.');
          sessionStorage.setItem(storageKey, data.session);
          ttl = data.ttl_seconds;
          notice(action === 'create' ? 'Sandbox ready.' : 'Sandbox reset to sample data.');
        }
      } catch (error) {
        if (!panel.isConnected || revision !== sentRevision) return;
        notice(error instanceof TypeError || error.name === 'TimeoutError' ? unavailable : error.message, true);
      } finally {
        setBusy(false);
        showMode();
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
    const initialRevision = revision;
    post('describe').then(data => {
      if (!panel.isConnected) return;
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
        live.parentElement.hidden = false;
      }
      const required = new Set(data.required_query || []);
      for (const key of data.query || []) {
        addField(queries, key, required.has(key));
        if (demoBase) offerExamples(key, queries.get(key));
      }
      showMode();
      modes.hidden = !demoBase && !liveBase && sandbox.parentElement.hidden;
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
          await copyToClipboard(code.textContent || '');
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
    var field = document.createElement('input');
    field.dataset.sectionFilter = "";
    field.type = 'search';
    field.placeholder = 'Filter sections and pages here';
    field.setAttribute('aria-label', 'Filter sections and current tree');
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
      var pages = document.querySelectorAll('[data-reader-nav] a[href], #docs-sidebar .chirp-theme-docs-nav a');
      pages.forEach(function (page) {
        var label = page.textContent.trim();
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
      if (!matches) results.textContent = 'No matches here. Search the catalog for other pages.';
    }
    field.addEventListener('input', filter);
    sheet.addEventListener('keydown', function (event) {
      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
      var links = Array.from(sheet.querySelectorAll('a:not([hidden])'));
      if (!links.length) return;
      event.preventDefault();
      var index = links.indexOf(event.target);
      if (event.key === 'ArrowUp' && index < 0) index = 0;
      links[(index + (event.key === 'ArrowUp' ? -1 : 1) + links.length) % links.length].focus();
    });
    field.autofocus = true;
    sheet.addEventListener('beforetoggle', function (event) {
      if (event.newState === 'open') {
        field.value = '';
        filter();
      }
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

  // Keep native titles until enhancement. Use the live accessible name for
  // the visual hint too, including the focus mode toggle's changing action.
  // Place the visual label outside the scrollable outline. The button already
  // carries the same accessible name, so the label is silent to screen readers.
  var readerHint;
  function hideReaderHint() {
    if (!readerHint) return;
    readerHint.remove();
    readerHint = null;
  }
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') hideReaderHint();
  });
  document.addEventListener('scroll', hideReaderHint, true);
  window.addEventListener('resize', hideReaderHint);

  function readerHints(guide) {
    guide.querySelectorAll('[data-reader-tools] [aria-label]').forEach(function (tool) {
      if (!tool.hasAttribute('aria-label')) return;
      tool.removeAttribute('title');
      function show(event) {
        if (tool.querySelector('span')?.getClientRects().length) return;
        if (event.pointerType === 'touch' || (event.type === 'focus' && !tool.matches(':focus-visible'))) return;
        hideReaderHint();
        var hint = document.createElement('span');
        hint.setAttribute('data-reader-tooltip', '');
        hint.setAttribute('aria-hidden', 'true');
        hint.textContent = tool.getAttribute('aria-label');
        document.body.append(hint);
        readerHint = hint;
        var rect = tool.getBoundingClientRect();
        var size = hint.getBoundingClientRect();
        var edge = 8;
        var right = document.documentElement.clientWidth - size.width - edge;
        var left = rect.left + (rect.width - size.width) / 2;
        var above = rect.top - size.height - edge;
        var below = rect.bottom + edge;
        // Prefer the space below the lower row so the last outline link stays legible.
        var preferAbove = below + size.height + edge > innerHeight;
        hint.style.left = Math.round(Math.max(edge, Math.min(left, right))) + 'px';
        hint.style.top = Math.round(preferAbove && above >= edge ? above : below) + 'px';
      }
      tool.addEventListener('pointerenter', show);
      tool.addEventListener('focus', show);
      ['pointerleave', 'blur', 'click', 'pointercancel'].forEach(function (type) {
        tool.addEventListener(type, hideReaderHint);
      });
    });
  }

  // Keep one source of heading targets when the desktop page map is hidden.
  function syncOutline() {
    var metadata = document.querySelector('[data-reader-metadata], [data-reader-bar] ~ .chirp-theme-docs-layout .fura-hero__metadata');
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
    var open = document.querySelector('[data-reader-outline][open]');
    if (open && !open.contains(event.target)) open.open = false;
  });

  var readyGuides = new WeakSet();

  function readerTools(guide) {
    var toggle = guide.querySelector('[data-reader-toggle]');
    if (!toggle) return;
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

  function enhanceReader() {
    restoreReaderLink();
    var guide = document.querySelector('[data-reader-guide]');
    var article = document.querySelector('[data-reader-article], #page-content .chirp-theme-docs-layout__article-slot');
    if (!guide || !article || readyGuides.has(guide)) return;
    readyGuides.add(guide);
    readerTools(guide);
    guide.dataset.ready = 'true';
    syncOutline();
    // Retain the original fragment target when Markdown repeats the masthead.
    var title = document.querySelector('[data-reader-title], .chirp-theme-docs-layout__hero h1');
    var first = document.querySelector(':is([data-reader-article], .docs-content) > h1:first-child');
    if (first && title) {
      first.toggleAttribute('data-reader-repeat', first.textContent.trim() === title.textContent.trim());
    }
    var words = article.textContent.trim().split(/\s+/).length;
    var time = document.querySelector('[data-reader-time]');
    if (time) time.textContent = Math.ceil(words / 220) + ' min read';
    var focus = guide.querySelector('[data-reader-focus]');
    readerHints(guide);
    if (focus) focus.hidden = false;
    var focusLabel = focus?.querySelector('span')?.textContent;
    var focusMode = focus?.getAttribute('aria-label');
    var restore = focus?.dataset.restoreLabel || 'Show navigation';
    focus?.addEventListener('click', function () {
      var active = focus.getAttribute('aria-pressed') !== 'true';
      focus.setAttribute('aria-pressed', String(active));
      focus.setAttribute('aria-label', active ? restore : focusMode);
      var label = focus.querySelector('span');
      if (label) label.textContent = active ? restore : focusLabel;
    });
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
      refresh(document.getElementById('page-root') || document);
    };
    // Wait for all deferred reference modules before the first reader refresh.
    if (document.readyState !== "complete") {
      document.addEventListener('DOMContentLoaded', run, { once: true });
    } else {
      run();
    }
  })();
})();
