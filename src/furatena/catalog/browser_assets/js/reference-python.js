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
  }

  function directory(content, data) {
    const list = content.querySelector(':scope > #modules ~ ul');
    if (!list) return;
    list.classList.add('fura-directory');
    const modules = Array.from(list.querySelectorAll(':scope > li:not([data-python-result]) > a'));
    const symbols = modules.flatMap(module => (data[module.textContent] || []).map(
      ([name, kind, id]) => ({ name, kind, id, module })
    ));
    const nav = element('nav', 'fura-jump');
    list.before(nav);
    const initial = new URLSearchParams(location.search).get('symbol') || '';
    filter(nav, initial, (query, match) => {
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
  }

  function linkTypes(node, types) {
    const parts = node.textContent.split(/([\p{L}_][\p{L}\p{N}_]*)/u);
    node.replaceChildren(...parts.map(part => types.has(part) ? link('#' + types.get(part), part) : part));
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
    if (['method', 'function'].includes(kind) &&
        signature?.querySelector('pre code')?.textContent.match(/^(?:async )?def (.+?)\(/)?.[1] === name) {
      blocks.pop();
      signature.classList.add('fura-py-signature');
      for (const token of signature.querySelectorAll('pre .syntax-variable')) {
        if (types.has(token.textContent)) linkTypes(token, types);
      }
    }
    const table = body.querySelector(':scope > table:last-of-type');
    if (table?.tHead?.rows[0]?.textContent.trim().match(/^(Field|Parameter)\s*Type\s*Default$/)) {
      table.classList.add('fura-py-fields');
      table.before(element(heading.matches('h2') ? 'h3' : 'h4', 'fura-py-label', kind === 'class' ? 'Fields' : 'Parameters'));
      for (const row of table.tBodies[0].rows) {
        linkTypes(row.cells[1], types);
        row.cells[2].dataset.default = row.cells[2].textContent;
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
      return { heading, member, name, target: link('#' + heading.id, name, member[1]) };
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
    const intro = content.querySelector(':scope > p');
    const summary = content.closest('[data-reference-layout]').querySelector('.fura-hero__subtitle');
    if (summary && intro?.matches('p') && intro.textContent.trim() === summary.textContent.trim()) {
      intro.classList.add('fura-module-repeat');
    }
    filter(nav, '', (query, match) => {
      const matches = entries.filter(item => match(item.member[0])).map(item => item.target);
      results.replaceChildren(...matches);
      library.href = directoryUrl + (query ? '?symbol=' + encodeURIComponent(query) : '');
      library.textContent = query ? 'Search all modules ↗' : 'All modules ↗';
      return matches;
    });

    const initial = entries.find(item => item.section.querySelector('.fura-py-usage')) || entries[0];
    return function select() {
      const fragment = document.getElementById(location.hash.slice(1));
      const selected = entries.find(item => item.section.contains(fragment)) || initial;
      for (const item of entries) {
        item.section.classList.toggle('is-current', item === selected);
        if (item === selected) item.target.setAttribute('aria-current', 'location');
        else item.target.removeAttribute('aria-current');
      }
      if (selected.heading === fragment) selected.section.scrollIntoView({ block: 'start' });
      else if (selected.section.contains(fragment)) fragment.scrollIntoView({ block: 'nearest' });
    };
  }

  function shortenModuleLabels(layout) {
    // The parent package already names the prefix. Preserve the full title and URL.
    for (const link of layout.querySelectorAll('#docs-sidebar .chirp-theme-docs-nav__link--api[title]')) {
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
  const watchSidebar = () => {
    const aside = document.getElementById('docs-sidebar');
    if (!aside || aside.dataset.furaPyLabelsWatched) return;
    aside.dataset.furaPyLabelsWatched = 'true';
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
