// One dialog owns its graph, request lifetime and navigation history.
const icons = {
  map: 'M3 5l6-2 6 3 6-2v15l-6 2-6-3-6 2zM9 3v15m6-12v15',
  connections: 'M9 3h6v5H9zM2 16h6v5H2zM16 16h6v5h-6zM12 8v4M5 16v-4h14v4',
  node: 'M5 2h9l5 5v15H5zM14 2v6h5M9 12h6m-6 4h5',
  passages: 'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  json: 'M8 3H6v7l-3 2 3 2v7h2M16 3h2v7l3 2-3 2v7h-2',
  close: 'M5 5l14 14M5 19L19 5',
  back: 'M20 12H4m6-6-6 6 6 6',
  open: 'M5 19L19 5M7 5h12v12',
};

function el(tag, cls, text) {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (text != null) item.textContent = text;
  return item;
}

function svg(tag, attrs = {}) {
  const item = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attrs)) item.setAttribute(name, value);
  return item;
}

function icon(name) {
  const image = svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': true, class: 'ce-icon' });
  image.append(svg('path', { d: icons[name] }));
  return image;
}

function button(text, action, cls = '') {
  const item = el('button', cls, text);
  item.type = 'button';
  item.addEventListener('click', action);
  return item;
}

function anchor(label, url) {
  const item = el('a', '', label);
  item.href = url;
  item.append(icon('open'));
  return item;
}

function localURL(path, base) {
  if (typeof path !== 'string' || !path || !URL.canParse(path, base)) return;
  const url = new URL(path, base);
  if (url.origin === location.origin && /^https?:$/.test(url.protocol) &&
      !url.username && !url.password && url.pathname.startsWith(new URL('.', base).pathname)) return url;
}

async function read(url, signal) {
  const response = await fetch(url, { mode: 'same-origin', redirect: 'error', cache: 'no-store', signal });
  if (!response.ok) throw new Error(url.pathname + ' returned ' + response.status);
  return response.json();
}

function indexCatalog({ pages, edges }, base) {
  if (!Array.isArray(pages) || !Array.isArray(edges)) throw new Error('Invalid catalog');
  const nodes = new Map();
  const groups = new Map();
  for (const page of pages) {
    const url = localURL(page?.url, base);
    if (!url || !page.node_id || nodes.has(page.node_id)) continue;
    const space = [page.mount, page.edition].filter(Boolean).join(' / ');
    const key = JSON.stringify([page.mount, page.edition, page.section]);
    if (!groups.has(key)) {
      const title = !page.section && !page.slug ? page.title || 'Home' : (page.section || page.mount || 'Root').replaceAll('-', ' ')
        .replace(/\b\w/g, c => c.toUpperCase()).replace(/^Api$/, 'API').replace(/^Cli$/, 'CLI');
      groups.set(key, { title, space, members: [], links: new Set() });
    }
    const group = groups.get(key);
    const node = { page, url, group, title: page.title || page.slug || page.node_id,
      incoming: new Set(), links: new Set(), children: new Set() };
    nodes.set(page.node_id, node);
    group.members.push(node);
  }
  for (const edge of edges) {
    const from = nodes.get(edge?.source);
    const to = nodes.get(edge?.target);
    if (!from || !to || from === to) continue;
    if (edge.kind === 'link') {
      from.links.add(to);
      to.incoming.add(from);
      if (from.group !== to.group) from.group.links.add(to.group);
    } else if (edge.kind === 'parent') {
      from.parent = to;
      to.children.add(from);
    }
  }
  return { nodes: [...nodes.values()], groups: [...groups.values()] };
}

function ancestors(node) {
  const path = [];
  const visited = new Set([node]);
  for (let item = node.parent; item && !visited.has(item); item = item.parent) {
    visited.add(item);
    path.unshift(item);
  }
  return path;
}

function label(text, count) {
  return el('h3', '', text + (count == null ? '' : ' · ' + count));
}

function row(item, detail, action) {
  const entry = button('', action, 'ce-row');
  const name = el('span', '', item.title);
  if (detail) name.append(el('small', '', detail));
  entry.append(name);
  return entry;
}

// Draw only the links between the current level's visible nodes. The list
// provides the same destinations with full labels and keyboard navigation.
function network(items, entries) {
  const chart = svg('svg', { class: 'ce-network', viewBox: '-200 -200 400 400', 'aria-hidden': true });
  const points = new Map();
  const lines = svg('g');
  const dots = svg('g');
  const labeled = items.length <= 24;
  const caption = el('small', 'ce-caption');
  chart.append(lines, dots);
  let index = 0;
  // A narrow ellipse leaves room for section names on either side.
  if (labeled) {
    const half = Math.ceil(items.length / 2);
    items.forEach((item, i) => {
      const left = i < half;
      const count = left ? half : items.length - half;
      const y = ((left ? i : i - half) - (count - 1) / 2) * Math.min(92, 344 / Math.max(1, count - 1));
      const x = 82 * Math.sqrt(1 - (y / 193) ** 2);
      points.set(item, [left ? -x : x, y]);
    });
  }
  while (!labeled && index < items.length) {
    const radius = 165 - Math.floor(index / 72) * 31;
    const size = Math.min(items.length - index, 72);
    for (let i = 0; i < size; i++, index++) {
      const angle = i * 2 * Math.PI / size - Math.PI / 2;
      points.set(items[index], [Math.cos(angle) * radius, Math.sin(angle) * radius]);
    }
  }
  const pairs = [];
  for (const [item, [x, y]] of points) {
    for (const target of item.links) {
      if (!points.has(target)) continue;
      const [tx, ty] = points.get(target);
      const path = svg('path', { d: 'M' + x + ' ' + y + ' Q0 0 ' + tx + ' ' + ty });
      lines.append(path);
      pairs.push({ item, target, path });
    }
  }
  function highlight(active) {
    caption.textContent = active ? active.title + (active.space ? ' · ' + active.space : '') : '';
    chart.classList.toggle('ce-highlight', !!active);
    for (const { item, target, path } of pairs) {
      path.classList.toggle('ce-lit', active === item || active === target);
    }
    entries.forEach((entry, i) => {
      entry.classList.toggle('ce-lit', items[i] === active);
      dots.children[i].classList.toggle('ce-lit', items[i] === active);
    });
  }
  items.forEach((item, i) => {
    const [cx, cy] = points.get(item);
    const dot = svg('g');
    const title = svg('title');
    title.textContent = item.title;
    dot.append(title, svg('circle', { cx, cy, r: items.length > 36 ? 5 : 11, class: 'ce-hit' }),
      svg('circle', { cx, cy, r: items.length > 36 ? 2.8 : 5 + Math.min(5, Math.sqrt(item.members?.length || 0)) }));
    if (labeled) {
      const name = svg('text', { x: cx + Math.sign(cx) * 15, y: cy + 4,
        'text-anchor': cx < 0 ? 'end' : 'start' });
      name.textContent = item.title;
      dot.append(name);
    }
    dots.append(dot);
    dot.addEventListener('click', () => entries[i].click());
    for (const control of [dot, entries[i]]) {
      control.onpointerenter = control.onfocus = () => highlight(item);
      control.onpointerleave = control.onblur = () => highlight(null);
    }
  });
  const wrapper = el('div');
  wrapper.append(chart, caption);
  requestAnimationFrame(() => {
    if (!labeled || !chart.isConnected) return;
    for (const name of dots.querySelectorAll('text')) {
      const width = 196 - Math.abs(name.x.baseVal[0].value);
      if (name.getComputedTextLength() <= width) continue;
      let end = Math.min(30, name.textContent.length);
      const full = name.textContent;
      do { name.textContent = full.slice(0, --end) + '…'; }
      while (end > 0 && name.getComputedTextLength() > width);
    }
  });
  return wrapper;
}

function drawMap(body, catalog, state, navigate) {
  const { group } = state;
  const pages = group ? group.members : catalog.nodes;
  const input = el('input');
  input.type = 'search';
  input.placeholder = group ? 'Find a page in this section' : 'Find a page across all spaces';
  input.setAttribute('aria-label', input.placeholder);
  input.value = state.query || '';
  const layout = el('div', 'ce-map');
  const list = el('div', 'ce-index');
  const chart = el('div', 'ce-chart');
  layout.append(chart, list);
  body.append(input, layout);
  function update() {
    state.query = input.value;
    const query = input.value.trim().toLowerCase();
    const items = query ? pages.filter(n => [n.title, n.page.slug, n.group.space].join(' ').toLowerCase().includes(query))
      : group ? pages : catalog.groups;
    // Draw a network only when at least one visible edge can be explored.
    const visible = new Set(items);
    chart.hidden = items.length > 288 || !items.some(item =>
      Array.from(item.links).some(target => visible.has(target)));
    const sections = !query && !group;
    const showSpace = sections && new Set(items.map(item => item.space)).size > 1;
    const sizes = sections && chart.hidden;
    const largest = sizes ? items.reduce((max, item) => Math.max(max, item.members.length), 1) : 1;
    const ordered = sizes ? [...items].sort((a, b) => b.members.length - a.members.length ||
      a.title.localeCompare(b.title)) : items;
    const entries = ordered.map(item => {
      const detail = item.members ? (showSpace ? item.space : '') : item.page.slug;
      const entry = row(item, detail, () =>
        navigate(item.members ? { group: item } : { node: item, view: 'connections' }));
      if (item.members) entry.append(el('span', '', item.members.length));
      if (sizes) {
        const bar = el('meter');
        bar.max = largest;
        bar.value = item.members.length;
        bar.setAttribute('aria-hidden', 'true');
        entry.append(bar);
      }
      return entry;
    });
    list.replaceChildren(label(group || query ? 'Pages' : 'Sections', items.length), ...entries);
    if (!items.length) list.append(el('p', '', 'No pages found.'));
    chart.replaceChildren();
    if (!chart.hidden) chart.append(network(items, entries));
  }
  input.oninput = update;
  update();
}

function connections(body, node, select) {
  const graph = el('div', 'ce-graph');
  const lines = svg('svg', { 'aria-hidden': true });
  const center = el('div', 'ce-center');
  const hub = el('span');
  hub.append(icon('node'));
  center.append(hub, el('strong', '', node.title), el('small', '', node.group.title));
  const dots = [];
  function side(name, links) {
    const column = el('div');
    column.append(label(name, links.size));
    for (const other of links) {
      const entry = row(other, other.group.title, () => select(other));
      const dot = el('i');
      dots.push(dot);
      entry.append(dot);
      column.append(entry);
    }
    if (!links.size) column.append(el('small', '', 'No links'));
    return column;
  }
  graph.append(lines, side('Linked from', node.incoming), center, side('Links to', node.links));
  body.append(graph);
  const observer = new ResizeObserver(() => {
    if (!hub.offsetWidth) return;
    const bounds = graph.getBoundingClientRect();
    function midpoint(element) {
      const rect = element.getBoundingClientRect();
      return [rect.left + rect.width / 2 - bounds.left, rect.top + rect.height / 2 - bounds.top];
    }
    const [x, y] = midpoint(hub);
    lines.replaceChildren(...dots.map(dot => {
      const [dx, dy] = midpoint(dot);
      const mid = dx + (x - dx) * .38;
      return svg('path', { d: 'M' + x + ' ' + y + 'C' + mid + ' ' + y + ' ' + mid + ' ' + dy + ' ' + dx + ' ' + dy });
    }));
  });
  observer.observe(graph);
  for (const col of graph.children) if (col !== lines) observer.observe(col);
  return () => observer.disconnect();
}

function details(body, node, select) {
  const { page } = node;
  const layout = el('div', 'ce-split');
  const tree = el('div');
  tree.append(label('Hierarchy'));
  for (const parent of ancestors(node)) tree.append(row(parent, '', () => select(parent)));
  tree.append(el('strong', 'ce-current', node.title), label('Children', node.children.size));
  for (const child of node.children) tree.append(row(child, '', () => select(child)));
  const info = el('dl');
  const path = page.source_path;
  for (const [key, value] of [
    ['Node ID', page.node_id], ['Space', page.mount], ['Edition', page.edition], ['Language', page.lang],
    ['Provider', page.source_provider], ['Source', path && !/^([A-Za-z]:|[/\\])/.test(path) ? path : page.slug],
    ['Format', page.content_format], ['Revision', page.source_ref], ['Tags', Array.isArray(page.tags) && page.tags.join(', ')],
  ]) {
    if (value) info.append(el('dt', '', key), el('dd', '', value));
  }
  layout.append(tree, info);
  body.append(layout);
}

function passages(body, chunks) {
  if (!chunks.length) {
    body.append(el('p', '', 'No indexed passages for this page.'));
    return;
  }
  const layout = el('div', 'ce-split');
  const list = el('div');
  const content = el('div');
  content.setAttribute('aria-live', 'polite');
  list.append(label('Passages', chunks.length));
  function choose(chunk, entry) {
    list.querySelector('[aria-current]')?.removeAttribute('aria-current');
    entry.setAttribute('aria-current', 'true');
    content.replaceChildren(el('small', '', chunk.chunk_id), el('pre', '', chunk.text));
  }
  chunks.forEach((chunk, i) => {
    const entry = button((i + 1) + '  ' + (chunk.heading || chunk.title), () => choose(chunk, entry), 'ce-row');
    list.append(entry);
    if (!i) choose(chunk, entry);
  });
  layout.append(list, content);
  body.append(layout);
}

export function openExplorer(link) {
  const base = new URL(link.href);
  const semantic = new URL('semantic.json', base);
  const sheet = link.closest('[popover]');
  const opener = sheet ? document.querySelector('nav [popovertarget="' + sheet.id + '"]') : link;
  const dialog = el('dialog', 'catalog-explorer');
  dialog.setAttribute('aria-label', 'Catalog explorer');
  dialog.setAttribute('hx-boost', 'false');
  const top = el('div', 'ce-top');
  const close = button('', () => dialog.close());
  close.title = 'Close explorer';
  close.setAttribute('aria-label', close.title);
  close.append(icon('close'));
  const map = button('Catalog explorer', () => navigate({}));
  map.title = 'Show catalog map';
  map.prepend(icon('map'));
  top.append(map, close);
  const body = el('div', 'ce-body');
  const footer = el('div', 'ce-footer');
  const back = button('Back', () => show(history.pop()));
  back.prepend(icon('back'));
  dialog.append(top, body, footer);
  const controller = new AbortController();
  const history = [];
  let catalog, chunks, state, dispose;
  function navigate(next) {
    history.push({ ...state, scroll: body.scrollTop });
    show(next);
  }
  function failure(url, retry) {
    const notice = el('p', '', 'Could not load ' + url.pathname.split('/').pop() + '. ');
    notice.setAttribute('role', 'alert');
    notice.append(button('Try again', retry));
    return notice;
  }
  async function loadPassages(target, node) {
    target.replaceChildren(el('p', '', 'Loading passages…'));
    try {
      chunks ??= read(semantic, controller.signal).then(data => {
        if (!Array.isArray(data.chunks)) throw new Error('Invalid semantic index');
        return data.chunks;
      });
      const records = await chunks;
      if (!target.isConnected) return;
      target.replaceChildren();
      passages(target, records.filter(chunk => chunk?.node_id === node.page.node_id));
    } catch {
      chunks = null;
      if (target.isConnected) target.replaceChildren(failure(semantic, () => loadPassages(target, node)));
    }
  }
  function show(next) {
    dispose?.();
    dispose = null;
    state = next;
    const { node, group, view } = state;
    const select = other => navigate({ node: other, view: 'connections' });
    const title = el('h2', '', node?.title || group?.title || 'Catalog map');
    title.tabIndex = -1;
    body.replaceChildren();
    map.disabled = !node && !group;
    back.disabled = !history.length;
    footer.replaceChildren(back);
    if (node) {
      const trail = el('div', 'ce-trail');
      trail.append(button(node.group.space, () => navigate({ group: node.group })));
      for (const parent of ancestors(node)) trail.append(button(parent.title, () => select(parent)));
      body.append(trail, title);
      if (node.page.description) body.append(el('p', '', node.page.description));
      const views = el('div', 'ce-views');
      const panel = el('div');
      for (const [key, name] of Object.entries({ connections: 'Connections', node: 'Node', passages: 'AI passages', json: 'JSON' })) {
        const tab = button(name, () => {
          if (view !== key) show({ node, view: key });
          body.querySelector('[aria-pressed="true"]').focus();
        });
        tab.setAttribute('aria-pressed', key === view);
        tab.prepend(icon(key));
        views.append(tab);
      }
      body.append(views, panel);
      footer.append(anchor('Read page', node.url));
      if (view === 'connections') dispose = connections(panel, node, select);
      if (view === 'node') details(panel, node, select);
      if (view === 'passages') loadPassages(panel, node);
      if (view === 'json') panel.append(el('pre', '', JSON.stringify(node.page, null, 2)));
    } else {
      body.append(title, el('p', '', group ? group.space :
        catalog.nodes.length + ' pages across ' + catalog.groups.length + ' sections'));
      if (state.missing) body.append(el('p', '', 'This page is outside the published catalog.'));
      drawMap(body, catalog, state, navigate);
    }
    footer.append(view === 'passages' ? anchor('semantic.json', semantic) : anchor('catalog.json', base));
    title.focus({ preventScroll: true });
    body.scrollTop = state.scroll || 0;
  }
  async function start() {
    map.disabled = true;
    body.replaceChildren(el('p', '', 'Loading catalog…'));
    footer.replaceChildren(anchor('catalog.json', base));
    try {
      catalog = indexCatalog(await read(base, controller.signal), base);
    } catch {
      if (dialog.open) body.replaceChildren(failure(base, start));
      return;
    }
    if (!dialog.open) return;
    const path = url => url.pathname.replace(/\/(index\.html)?$/, '');
    const node = catalog.nodes.find(item => path(item.url) === path(location));
    const view = link.dataset.catalogExplorer;
    show(view === 'map' ? {} : node ? { node, view } : { missing: true });
  }
  dialog.addEventListener('close', () => {
    controller.abort();
    dispose?.();
    dialog.remove();
    // showModal dismisses the containing page menu on compact readers.
    const parent = opener?.closest('[data-chirp-page-actions]');
    const trigger = parent?.querySelector('[data-fura-part="page-actions-trigger"]');
    (trigger || opener)?.focus({ preventScroll: true });
  }, { once: true });
  window.addEventListener('pagehide', () => dialog.close(), { signal: controller.signal });
  document.addEventListener('htmx:before:cleanup', event => {
    if (event.target.contains(dialog)) dialog.close();
  }, { signal: controller.signal });
  dialog.onclick = event => { if (event.target === dialog) dialog.close(); };
  sheet?.hidePopover();
  document.getElementById('page-root').append(dialog);
  dialog.showModal();
  start();
}
