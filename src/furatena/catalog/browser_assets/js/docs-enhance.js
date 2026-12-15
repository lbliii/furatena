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

  function requestPreview(panel) {
    if (requestPanels.has(panel) || !panel.isConnected) return;
    requestPanels.add(panel);
    // Only HTMX 2 stores a history snapshot locally. Keep API data out of it.
    if (window.htmx?.version?.startsWith('2.')) panel.setAttribute('hx-history', 'false');
    const find = selector => panel.querySelector(selector);
    const {method, path, nodeId, operationId, playgroundUrl} = panel.dataset;
    const title = panel.closest('article')?.querySelector('.fura-api-reference__source > h1') ||
      panel.closest('.chirp-theme-docs-layout')?.querySelector('[data-fura-part="article-title"]');
    if (title && title.childElementCount === 0 && title.textContent === method + ' ' + path) {
      const verb = document.createElement('span');
      verb.className = 'fura-verb';
      verb.dataset.method = method;
      verb.textContent = method;
      title.replaceChildren(verb, ' ' + path);
    }
    // Keep the request editor above long parameter tables without hiding
    // them from Markdown readers or moving their fragment targets.
    const source = panel.closest('article')?.querySelector('.fura-api-reference__source');
    const parameters = source?.querySelector(':scope > h2#query-parameters');
    const summary = panel.closest('.fura-api-reference__summary');
    if (parameters && summary && parameters.nextElementSibling?.matches('table')) {
      summary.after(parameters, parameters.nextElementSibling);
    }
    const preview = find('[data-preview]');
    const hint = find('[data-hint]');
    const status = find('[data-status]');
    const server = find('[data-server] select');
    const inputs = find('[data-fields]');
    const body = find('[data-body] textarea');
    const paths = new Map();
    const queries = new Map();
    let mode = 'local';
    let liveBase = '';
    let demoBase = '';
    let queryDefaults = {};
    let busy = false;

    function notice(message, error = false) {
      status.textContent = message;
      status.classList.toggle('is-error', error);
    }

    function addField(fields, key, required = false) {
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
        label.dataset.queryField = key;
        input.required = required;
        input.placeholder = required ? 'Required query parameter' : 'Optional query parameter';
        if (required) {
          const marker = document.createElement('small');
          marker.setAttribute('aria-hidden', 'true');
          marker.textContent = ' · Required';
          label.append(marker);
        }
        label.hidden = true;
      }
      label.append(input);
      fields.set(key, input);
      inputs.append(label);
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
      const query = mode === 'live' || mode === 'demo' ? new URLSearchParams(values(queries)).toString() : '';
      return base.replace(/\/+$/, '') + target + (query ? '?' + query : '');
    }

    function update() {
      const json = body.value.trim();
      preview.textContent = method + ' ' + destination() + (json ? '\n\n' + json : '');
    }

    inputs.replaceChildren();
    for (const [, key] of path.matchAll(/\{([^{}]+)\}/g)) addField(paths, key);
    body.parentElement.hidden = !['POST', 'PATCH', 'PUT'].includes(method);
    if (server) server.parentElement.hidden = !server.options.length;
    panel.addEventListener('input', update);
    update();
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

    function clearResponse() {
      result.hidden = true;
      response.textContent = '';
      responseStatus.textContent = '';
    }

    function showMode() {
      const inSandbox = mode === 'sandbox';
      const isLive = mode === 'live';
      const isDemo = mode === 'demo';
      const active = inSandbox && !!sessionStorage.getItem(storageKey);
      if (server) server.parentElement.hidden = mode !== 'local' || !server.options.length;
      for (const field of queries.values()) field.parentElement.hidden = !isLive && !isDemo;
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

    function setBusy(state) {
      busy = state;
      panel.setAttribute('aria-busy', String(state));
      panel.querySelectorAll('input, select, textarea, button[data-action]').forEach(control => {
        control.disabled = state;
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
      try {
        const payload = action === 'execute' ? request() :
          action === 'reset' ? {session: sessionStorage.getItem(storageKey)} : {};
        if (!payload) {
          notice('Cancelled. No request was sent.');
          return;
        }
        setBusy(true);
        notice(action === 'execute' ? 'Sending request…' : 'Preparing sandbox…');
        const data = await post(action, payload);
        if (!panel.isConnected) return;
        if (action === 'execute') {
          if (!Number.isInteger(data.status) || !Object.hasOwn(data, 'body')) {
            throw new Error('The playground returned an incomplete response.');
          }
          responseStatus.textContent = 'Response · HTTP ' + data.status;
          response.textContent = JSON.stringify(data.body, null, 2);
          result.hidden = false;
          notice('Response received · HTTP ' + data.status, data.status >= 400);
        } else {
          if (typeof data.session !== 'string' || !data.session) throw new Error('Sandbox unavailable.');
          sessionStorage.setItem(storageKey, data.session);
          ttl = data.ttl_seconds;
          notice(action === 'create' ? 'Sandbox ready.' : 'Sandbox reset to sample data.');
        }
      } catch (error) {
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
        queryDefaults = data.query_defaults || {};
        demo.parentElement.hidden = false;
      }
      if (data.live && data.live_base_url) {
        liveBase = data.live_base_url;
        live.parentElement.hidden = false;
      }
      const required = new Set(data.required_query || []);
      for (const key of data.query || []) addField(queries, key, required.has(key));
      modes.hidden = !demoBase && !liveBase && sandbox.parentElement.hidden;
      if (modes.hidden) notice(unavailable);
      update();
    }).catch(() => notice(unavailable, true));
  }

  window.addEventListener('pagehide', () => {
    document.querySelectorAll('.fura-request [data-token] input').forEach(input => { input.value = ''; });
  });

  register('request-preview', {
    enhance: function (root) {
      root.querySelectorAll('.fura-api-reference__summary > .fura-request[data-path]').forEach(requestPreview);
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

  function toAbsoluteUrl(relativeUrl) {
    if (!relativeUrl) return window.location.href;
    if (relativeUrl.indexOf('http://') === 0 || relativeUrl.indexOf('https://') === 0) {
      return relativeUrl;
    }
    return window.location.origin + relativeUrl;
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

  function flashActionItem(button, html, className, delay) {
    var originalHTML = button.innerHTML;
    if (className) button.classList.add(className);
    button.innerHTML = html;
    window.setTimeout(function () {
      if (className) button.classList.remove(className);
      button.innerHTML = originalHTML;
    }, delay || 2000);
  }

  register('page-actions', {
    enhance: function () {
      if (pageActionsBound) return;
      pageActionsBound = true;

      document.addEventListener('click', async function (event) {
        var copyButton = event.target.closest('[data-action^="copy"]');
        if (copyButton) {
          event.preventDefault();
          var action = copyButton.getAttribute('data-action');
          var url = copyButton.getAttribute('data-url');
          if (!url) return;
          try {
            if (action === 'copy-url') {
              await copyToClipboard(toAbsoluteUrl(url));
              flashActionItem(
                copyButton,
                '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><polyline points="20 6 9 17 4 12"></polyline></svg><span>URL copied!</span>',
                'success'
              );
            } else if (action === 'copy-llm-txt') {
              var response = await fetch(url);
              if (!response.ok) throw new Error('HTTP ' + response.status);
              await copyToClipboard(await response.text());
              flashActionItem(
                copyButton,
                '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><polyline points="20 6 9 17 4 12"></polyline></svg><span>LLM text copied!</span>',
                'success'
              );
            }
          } catch (_err) {
            flashActionItem(
              copyButton,
              '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M6 18L18 6M6 6l12 12"></path></svg><span>Copy failed</span>'
            );
          }
          return;
        }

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
            toAbsoluteUrl(llmTxtUrl) +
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
    var sections = Array.from(sheet.querySelectorAll('a'));
    var pages = Array.from(document.querySelectorAll('[data-reader-nav] a[href], #docs-sidebar .chirp-theme-docs-nav a'));
    var field = document.createElement('input');
    field.type = 'search';
    field.placeholder = 'Filter sections and pages here';
    field.setAttribute('aria-label', 'Filter sections and current tree');
    var results = document.createElement('div');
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
    field.autofocus = true;
    sheet.addEventListener('beforetoggle', function (event) {
      if (event.newState === 'open') {
        field.value = '';
        filter();
      }
    });
  }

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
    guide.querySelectorAll('[data-reader-tools] [title]').forEach(function (tool) {
      if (!tool.hasAttribute('aria-label')) return;
      tool.removeAttribute('title');
      function show(event) {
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
    var open = document.querySelector('[data-reader-outline][open]');
    if (open && !open.contains(event.target)) open.open = false;
  });

  function enhanceReader() {
    restoreReaderLink();
    var guide = document.querySelector('[data-reader-guide]');
    var article = document.querySelector('[data-reader-article], #page-content .chirp-theme-docs-layout__article-slot');
    if (!guide || !article || guide.dataset.ready) return;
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
    focus?.addEventListener('click', function () {
      var active = focus.getAttribute('aria-pressed') !== 'true';
      focus.setAttribute('aria-pressed', String(active));
      focus.setAttribute('aria-label', active ? 'Show navigation' : 'Focus mode');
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
    if (window.FuraDocsUtils && window.FuraDocsUtils.ready) {
      window.FuraDocsUtils.ready(run);
    } else if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', run, { once: true });
    } else {
      run();
    }
  })();
})();
