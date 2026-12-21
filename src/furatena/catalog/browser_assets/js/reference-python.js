/* Progressive reader for AST-generated Python references. All content and anchors
   remain in the original article, including on static, mounted exports. */
(function () {
  'use strict';

  const scope = '[data-reference-layout="python"] .docs-content[data-autodoc]';
  const readers = new WeakMap();

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function link(href, text, kind) {
    const node = element('a', '', text);
    node.href = href;
    if (kind) {
      node.title = kind + ' ' + text;
      node.dataset.kind = kind;
    }
    return node;
  }

  function filter(nav, initial, update) {
    const input = element('input');
    input.type = 'search';
    input.value = initial;
    input.placeholder = 'Find symbol or module';
    input.setAttribute('aria-label', input.placeholder);
    input.spellcheck = false;
    const count = element('span');
    count.setAttribute('role', 'status');
    nav.prepend(element('strong', '', 'Python library'), input, count);
    let first;
    function refresh() {
      const query = input.value.trim().toLowerCase();
      const words = query.split(/\s+/);
      const matches = update(query, text => words.every(word => text.toLowerCase().includes(word)));
      first = matches[0];
      const unit = query ? ['match', 'matches'] : ['entry', 'entries'];
      count.textContent = first ? matches.length + ' ' + unit[matches.length === 1 ? 0 : 1] : 'No matches';
    }
    input.addEventListener('input', refresh);
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.isComposing && first) {
        event.preventDefault();
        first.click();
      }
    });
    refresh();
    return input;
  }

  function directory(content, data) {
    const list = content.querySelector(':scope > #modules ~ ul');
    if (!list) return;
    list.classList.add('fura-directory');
    list.querySelectorAll('[data-python-result-group]').forEach(item => item.remove());
    const modules = Array.from(list.querySelectorAll(':scope > li:not([data-python-result]) > a'));
    const symbols = modules.flatMap(module => (data[module.textContent] || []).map(
      ([name, kind, id]) => ({ name, kind, id, module })
    ));
    const nav = element('nav', 'fura-jump');
    list.before(nav);
    const origin = content.querySelector(':scope > p:has(+ #modules)');
    if (origin?.textContent.startsWith('Auto-generated from ') && origin.querySelector('code')) {
      origin.classList.add('fura-py-origin');
    }
    const initial = new URLSearchParams(location.search).get('symbol') || '';
    const input = filter(nav, initial, (query, match) => {
      list.querySelectorAll('[data-python-result]').forEach(row => row.remove());
      const matches = modules.filter(module => {
        const show = match(module.textContent);
        module.parentElement.hidden = !show;
        return show;
      });
      if (!query) return matches;
      const results = symbols.filter(item => match(item.name) ||
        (item.module.parentElement.hidden && match(item.module.textContent + '.' + item.name)));
      const exact = item => item.name.split('.').pop().toLowerCase() === query;
      results.sort((a, b) => Number(exact(b)) - Number(exact(a)));
      const rows = document.createDocumentFragment();
      const links = results.map(({ name, kind, id, module }) => {
        const row = element('li');
        row.dataset.pythonResult = '';
        const target = link(module.href + '#' + id, name, kind);
        target.append(element('small', '', module.textContent));
        row.append(target);
        rows.append(row);
        return target;
      });
      list.prepend(rows);
      return links.concat(matches);
    });
    // A flat module grid obscures namespace boundaries. Keep the real links
    // and their full names for keyboard search, history and no-script readers.
    if (modules.length < 18) return;
    const groups = new Map();
    const root = modules[0].textContent.split('.')[0];
    const shared = modules.every(item => item.textContent.split('.')[0] === root);
    for (const item of modules) {
      const parts = item.textContent.split('.');
      const prefix = parts.slice(0, shared ? 2 : 1).join('.');
      if (!groups.has(prefix)) groups.set(prefix, []);
      groups.get(prefix).push(item);
    }
    const headers = [];
    for (const [prefix, items] of groups) {
      for (const item of items) {
        const name = item.textContent;
        const count = (data[name] || []).length;
        item.title = name + ' · ' + count + (count === 1 ? ' symbol' : ' symbols');
        item.dataset.members = count;
        item.setAttribute('aria-label', name);
        if (name !== prefix && !item.firstElementChild) {
          item.replaceChildren(element('span', 'fura-py-namespace', prefix + '.'), name.slice(prefix.length + 1));
        }
      }
      if (items.length === 1) continue;
      const header = element('li', 'fura-package');
      header.dataset.pythonResultGroup = '';
      const pick = element('button', '', prefix);
      pick.type = 'button';
      pick.title = 'Filter by ' + prefix;
      pick.addEventListener('click', () => {
        input.value = input.value === prefix ? '' : prefix;
        input.dispatchEvent(new Event('input'));
        input.focus();
        input.scrollIntoView({block: 'center'});
      });
      header.append(pick, element('small', '', String(items.length)));
      items[0].parentElement.before(header);
      headers.push({header, items});
    }
    list.classList.add('fura-packages');
    function updateGroups() {
      for (const {header, items} of headers) {
        header.hidden = !!input.value.trim() || items.every(item => item.parentElement.hidden);
      }
    }
    input.addEventListener('input', updateGroups);
    updateGroups();
  }

  function linkTypes(node, types) {
    const parts = node.textContent.split(/([\p{L}_][\p{L}\p{N}_]*)/u);
    node.replaceChildren(...parts.map(part => types.has(part) ? link('#' + types.get(part), part) : part));
  }

  // Only combine an unambiguous one-to-one docstring list. Leave partial,
  // annotated or free-form argument sections exactly as the author wrote them.
  function mergeArguments(body, table, title) {
    const args = Array.from(body.querySelectorAll(':scope > p > strong:only-child'))
      .find(node => /^(Args|Arguments|Parameters):?$/i.test(node.textContent.trim()) &&
        node.parentElement.textContent.trim() === node.textContent.trim());
    const list = args?.parentElement.nextElementSibling;
    if (!list?.matches('ul')) return;
    const rows = Array.from(table.tBodies[0].rows);
    if (list.children.length !== rows.length) return;
    const descriptions = new Map();
    for (const item of list.children) {
      const key = item.firstChild;
      if (key?.nodeName !== 'CODE' || key.nextSibling?.nodeType !== Node.TEXT_NODE ||
          !/^:\s/.test(key.nextSibling.textContent)) return;
      descriptions.set(key.textContent, item);
    }
    if (descriptions.size !== rows.length || rows.some(row => !descriptions.has(row.cells[0].textContent))) return;
    table.tHead.rows[0].append(element('th', '', 'Description'));
    for (const row of rows) {
      const item = descriptions.get(row.cells[0].textContent);
      item.firstChild.remove();
      item.firstChild.textContent = item.firstChild.textContent.replace(/^:\s+/, '');
      const cell = row.insertCell();
      cell.className = 'fura-py-description';
      cell.append(...item.childNodes);
    }
    args.parentElement.replaceWith(title, table);
    list.remove();
  }

  function memberSection(heading, member, types, source, module) {
    const [qualified, kind, line] = member;
    const section = element('section', 'fura-py-member');
    const body = element('div', 'fura-py-body');
    const info = element('div', 'fura-py-meta');
    info.append(element('span', '', kind));
    if (source.startsWith('https://github.com/')) {
      info.append(link(source + '#L' + line, 'View source ↗'));
    }
    heading.before(section);
    section.append(body);
    body.append(info);
    const code = heading.querySelector('code');
    const prefix = module + '.';
    code.replaceChildren(element('span', 'fura-py-prefix', prefix), qualified.slice(prefix.length));
    // Wrap only the declared member. Authored subheadings stay with their docs.
    do {
      body.append(section.nextElementSibling);
    } while (section.nextElementSibling && !section.nextElementSibling.matches('[data-python-member], [data-python]'));

    const blocks = Array.from(body.querySelectorAll(':scope > .code-block-wrapper, :scope > .rosettes'));
    const signature = blocks.at(-1);
    const name = qualified.split('.').pop();
    const declaration = signature?.querySelector('pre code')?.textContent.trim();
    if ((kind === 'class' && declaration?.startsWith(name + '(') && declaration.endsWith(')')) ||
        (['method', 'function'].includes(kind) && declaration?.match(/^(?:async )?def (.+?)\(/)?.[1] === name)) {
      blocks.pop();
      signature.classList.add('fura-py-signature');
      if (kind === 'class' && declaration.length > 230) {
        const expanded = element('details', 'fura-py-constructor');
        const preview = element('summary');
        preview.append(element('code', '', declaration.slice(0, declaration.lastIndexOf(',', 120) > 0 ?
          declaration.lastIndexOf(',', 120) : 100) + '…)'));
        expanded.append(preview, signature);
        heading.after(expanded);
      } else heading.after(signature);
      for (const token of signature.querySelectorAll('pre .syntax-variable')) {
        if (types.has(token.textContent)) linkTypes(token, types);
      }
    }
    const table = body.querySelector(':scope > table:last-of-type');
    if (table?.tHead?.rows[0]?.textContent.trim().match(/^(Field|Parameter)\s*Type\s*Default$/)) {
      table.classList.add('fura-py-fields');
      const title = element(heading.matches('h2') ? 'h3' : 'h4', 'fura-py-label', kind === 'class' ? 'Fields' : 'Parameters');
      table.before(title);
      for (const row of table.tBodies[0].rows) {
        linkTypes(row.cells[1], types);
        row.cells[2].dataset.default = row.cells[2].textContent;
      }
      if (kind !== 'class') {
        mergeArguments(body, table, title);
      } else if (table.tBodies[0].rows.length && heading.id) {
        title.id = heading.id + '-fields';
        title.tabIndex = -1;
        const jump = link('#' + title.id, table.tBodies[0].rows.length + ' fields ↓');
        jump.className = 'fura-py-jump';
        info.firstChild.after(jump);
        const controls = title.previousElementSibling;
        if (controls?.matches('[data-directory-controls]')) {
          title.after(controls);
          const input = controls.querySelector('input');
          input.placeholder = 'Filter fields';
          input.setAttribute('aria-label', input.placeholder);
        }
      }
    }
    const returns = body.querySelector(':scope > p:last-child > strong:first-child');
    if (returns?.textContent === 'Returns') {
      const type = element('span', 'fura-py-return', returns.parentElement.textContent.slice(7).trim());
      linkTypes(type, types);
      returns.parentElement.replaceChildren(returns, type);
    }

    const example = blocks.find(block => /^Examples?:$/i.test(block.previousElementSibling?.textContent.trim()));
    if (example) {
      const usage = element('div', 'fura-py-usage');
      const label = example.previousElementSibling;
      label.textContent = 'Usage';
      label.classList.add('fura-py-label');
      // A wide example retains source line boundaries and scrolls by keyboard.
      const pre = example.querySelector('pre');
      if (pre) {
        pre.tabIndex = 0;
        pre.setAttribute('role', 'region');
        pre.setAttribute('aria-label', name + ' usage');
      }
      const wrap = element('button', 'fura-py-wrap', 'Wrap');
      wrap.type = 'button';
      wrap.setAttribute('aria-label', 'Wrap example lines');
      wrap.setAttribute('aria-pressed', 'false');
      wrap.addEventListener('click', () => {
        wrap.setAttribute('aria-pressed', String(usage.classList.toggle('wrap-lines')));
      });
      label.append(wrap);
      usage.append(label, example);
      section.append(usage);
    }
    return section;
  }

  function moduleReader(content, data) {
    const title = content.querySelector(':scope > h1 code') ||
      content.closest('[data-reference-layout]')?.querySelector('[data-fura-part="article-title"]');
    if (!title || !data.members?.length) return;
    const module = title.textContent;
    const records = new Map(data.members.map(member => [member[0], member]));
    const headings = Array.from(content.querySelectorAll('h2[id], h3[id], h4[id]')).filter(heading =>
      records.has(heading.querySelector(':scope > code')?.textContent)
    );
    if (!headings.length) return;
    const types = new Map();
    const entries = headings.map(heading => {
      const member = records.get(heading.querySelector('code').textContent);
      const name = member[0].slice(module.length + 1);
      heading.dataset.pythonMember = '';
      if (member[1] === 'class') types.set(name, heading.id);
      const target = link('#' + heading.id, name, member[1]);
      const owner = name.slice(0, name.lastIndexOf('.'));
      if (member[1] === 'method' && types.has(owner)) {
        target.setAttribute('aria-label', name);
        target.textContent = name.slice(owner.length + 1);
        target.dataset.owner = owner;
      }
      return { heading, member, name, target };
    });
    for (const item of entries) {
      item.section = item.heading.closest('.fura-py-member') ||
        memberSection(item.heading, item.member, types, data.source, module);
    }
    // Keep type links navigable. Copy only text, never anchors or controls.
    const classes = new Map(entries.filter(item => item.member[1] === 'class')
      .map(item => [item.heading.id, item]));
    for (const item of entries) {
      const body = item.section.querySelector('.fura-py-body');
      const params = body.querySelector(':scope > .fura-py-fields');
      if (!params || item.member[1] === 'class' || body.querySelector('.fura-py-inspect')) continue;
      const seen = new Set();
      let previous = params;
      for (const anchor of params.querySelectorAll('a[href^="#"]')) {
        const record = classes.get(anchor.hash.slice(1));
        const table = record?.section.querySelector('.fura-py-fields');
        if (!table || seen.has(record)) continue;
        const preview = element('details', 'fura-py-inspect');
        preview.open = !seen.size;
        seen.add(record);
        const rows = table.tBodies[0].rows;
        const summary = element('summary', '', record.name + ' · ' + rows.length + ' fields');
        const list = element('dl');
        for (const row of Array.from(rows).slice(0, 6)) {
          const [field, type, value] = Array.from(row.cells, cell => cell.textContent.trim());
          const pair = element('div');
          pair.append(element('dt', '', field), element('dd', '', [type, value].filter(Boolean).join(' · ')));
          list.append(pair);
        }
        preview.append(summary, list, link(anchor.hash, 'View class →'));
        previous.after(preview);
        previous = preview;
      }
    }
    const rail = element('aside', 'fura-py-rail');
    const nav = element('nav', 'fura-jump');
    const results = element('div');
    const library = link('../'.repeat(module.split('.').length), 'All modules ↗');
    const directoryUrl = library.href;
    nav.append(element('b', 'fura-py-path', module), results);
    rail.append(nav, library);
    content.prepend(rail);
    content.classList.add('fura-py-browser');
    filter(nav, '', (query, match) => {
      const matches = entries.filter(item => match(item.member[0])).map(item => {
        item.target.toggleAttribute('data-nested', !!item.target.dataset.owner && !query);
        if (item.target.dataset.owner) {
          item.target.textContent = query ? item.name : item.name.slice(item.target.dataset.owner.length + 1);
        }
        return item.target;
      });
      results.replaceChildren(...matches);
      library.href = directoryUrl + (query ? '?symbol=' + encodeURIComponent(query) : '');
      library.textContent = query ? 'Search all modules ↗' : 'All modules ↗';
      return matches;
    });

    // Flow the entire reading column independently of the sticky rail.
    // A two-row rail otherwise stretches short docstring paragraphs apart.
    if (!content.querySelector(':scope > .fura-py-reading')) {
      const reading = element('div', 'fura-py-reading');
      for (const item of Array.from(content.children)) {
        if (item !== rail && !item.matches('h1, [data-python]')) reading.append(item);
      }
      rail.after(reading);
      const first = entries[0].section;
      const notes = [];
      for (let part = reading.firstElementChild; part && part !== first; part = part.nextElementSibling) {
        if (!part.matches('[hidden], .fura-module-repeat')) notes.push(part);
      }
      if (first.parentElement === reading && notes.length) {
        const about = element('details', 'fura-module-info');
        about.append(element('summary', '', module));
        first.before(about);
        about.append(...notes);
        if (location.hash && about.contains(document.getElementById(location.hash.slice(1)))) about.open = true;
      }
    }
    const initial = entries.find(item => item.section.querySelector('.fura-py-usage')) || entries[0];
    return function select() {
      const fragment = document.getElementById(location.hash.slice(1));
      const selected = entries.find(item => item.section.contains(fragment)) || initial;
      for (const item of entries) {
        item.section.classList.toggle('is-current', item === selected);
        if (item === selected) item.target.setAttribute('aria-current', 'location');
        else item.target.removeAttribute('aria-current');
      }
      if (selected.target.isConnected && results.clientHeight) {
        const y = selected.target.getBoundingClientRect().top - results.getBoundingClientRect().top;
        if (y < 0 || y + selected.target.offsetHeight > results.clientHeight) {
          results.scrollTop += y - results.clientHeight / 3;
        }
      }
      if (selected.heading === fragment) {
        const top = selected.heading.getBoundingClientRect().top;
        if (top < 0 || top > window.innerHeight * .5) selected.heading.scrollIntoView({ block: 'start' });
      }
      else if (selected.section.contains(fragment)) fragment.scrollIntoView({ block: 'start' });
    };
  }

  function shortenModuleLabels(layout) {
    // Packages can have a docstring and child modules but no symbols. Reuse
    // only immediate children from the published, permission-filtered tree.
    const body = layout.querySelector('.docs-content[data-autodoc]');
    const active = layout.querySelector('#docs-sidebar .chirp-theme-docs-nav a[aria-current=page]');
    const children = active?.closest('.chirp-theme-docs-nav__section-header')?.nextElementSibling;
    if (body && children && !body.querySelector('.fura-py-submodules, #modules, h2 > code, .fura-py-member')) {
      const list = element('nav', 'fura-py-submodules');
      list.setAttribute('aria-label', 'Submodules');
      for (const item of children.querySelectorAll(':scope > a[title], :scope > div > .chirp-theme-docs-nav__section-header > a[title]')) {
        if (!item.title.startsWith(active.title + '.') || !item.hasAttribute('href')) continue;
        const child = link(item.getAttribute('href'), item.title.slice(active.title.length + 1));
        child.title = item.title;
        list.append(child);
      }
      if (list.childElementCount) body.querySelector(':scope > [data-python]')?.before(list);
    }
    // The parent package already names the prefix. Preserve the full title and URL.
    for (const link of layout.querySelectorAll('#docs-sidebar .chirp-theme-docs-nav a[title]')) {
      const section = link.closest('.chirp-theme-docs-nav__section-links');
      const parent = section?.previousElementSibling?.querySelector('.chirp-theme-docs-nav__summary-link[title]');
      const label = link.querySelector('.chirp-theme-docs-nav__label');
      if (parent && label && link.title.startsWith(parent.title + '.') && label.textContent.trim() === link.title) {
        label.textContent = link.title.slice(parent.title.length + 1);
      }
    }
  }

  function enhance(content) {
    if (readers.has(content)) return;
    const payload = content.querySelector(':scope > [data-python]:last-child');
    if (!payload) return;
    const intro = content.querySelector(':scope > p');
    const summary = content.closest('[data-reference-layout]').querySelector('.fura-hero__subtitle');
    if (summary && intro?.matches('p') && intro.textContent.trim() === summary.textContent.trim()) {
      intro.classList.add('fura-module-repeat');
    }
    shortenModuleLabels(content.closest('[data-reference-layout]'));
    let data;
    try { data = JSON.parse(payload.dataset.python); }
    catch { return; }
    // Restore behavior after HTMX rehydrates a serialized page.
    content.querySelector(':scope > .fura-jump, :scope > .fura-py-rail')?.remove();
    const select = content.querySelector(':scope > #modules ~ ul') ? directory(content, data) : moduleReader(content, data);
    readers.set(content, select);
    select?.();
  }

  window.addEventListener('hashchange', () => {
    document.querySelectorAll(scope).forEach(content => readers.get(content)?.());
  });

  // Static exports load the shared sidebar fragment after the page enhancers
  // run, so the module links are not in the sidebar yet when shortenModuleLabels
  // first runs. Shorten again whenever the sidebar's contents are replaced.
  const watched = new WeakSet();
  const watchSidebar = () => {
    const aside = document.getElementById('docs-sidebar');
    if (!aside || watched.has(aside)) return;
    watched.add(aside);
    new MutationObserver(() => {
      if (!document.querySelector(scope)) return;
      const layout = aside.closest('[data-reference-layout]') || document.querySelector('[data-reference-layout="python"]');
      if (layout) shortenModuleLabels(layout);
    }).observe(aside, { childList: true, subtree: true });
  };
  watchSidebar();
  document.addEventListener('DOMContentLoaded', watchSidebar, { once: true });
  window.FuraDocs?.enhance?.register('python-reference', {
    enhance(root) { watchSidebar(); root.querySelectorAll(scope).forEach(enhance); },
  });
})();
