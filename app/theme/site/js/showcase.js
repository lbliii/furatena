/* Product navigation for the official site. */
(function () {
  'use strict';
  const docs = window.FuraDocs;
  if (!docs?.enhance || docs.showcase) return;
  docs.showcase = true;

  // The header persists during boosted navigation. Bind each live instance once.
  // data-ready is also the CSS hook for the collapsed menu, so restore it when
  // a settle re-enters this binder on a node that already has listeners.
  const boundGilded = new WeakSet();
  function bindGilded() {
    const nav = document.querySelector('#gilded-links');
    if (!nav) return;
    if (boundGilded.has(nav)) {
      nav.dataset.ready = 'true';
      return;
    }
    boundGilded.add(nav);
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
    const el = event.target.closest('.gilded .code button');
    if (el) {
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
    if (!window.matchMedia('(prefers-reduced-motion: no-preference)').matches) return;
    document.querySelectorAll('.gilded .art.valley').forEach(scene => {
      scene.getAnimations().filter(a => a.id === 'dusk').forEach(a => a.cancel());
      scene.animate([{opacity: 0.85}, {opacity: 1, offset: 0.22}, {opacity: 0}],
        {id: 'dusk', pseudoElement: '::before', duration: 850, easing: 'ease-out'});
    });
  });

  // Native radios and CSS select the visible answer, including without scripts.
  // Replay just the verdict and evidence. The question and focus stay put.
  function enhance() {
    bindGilded();
    if (docs.retrievalMotion || !window.PlumeMotion?.choreograph ||
        !document.querySelector('[data-plume-timeline="retrieval"]')) return;
    window.PlumeMotion.choreograph('retrieval', {
      duration: 240,
      tracks: [
        {target: 'verdict', end: .72, easing: 'ease-out',
          frames: [{opacity: .55, transform: 'translateY(3px)'}, {opacity: 1, transform: 'none'}]},
        {target: 'answer', at: .2, frames: [{opacity: .55}, {opacity: 1}]}
      ],
      setup({root, clock, signal}) {
        clock.seek(1);
        root.addEventListener('change', event => {
          if (!event.target.matches('input[name="run"], input[name="question"]')) return;
          clock.seek(0);
          clock.play();
        }, {signal});
      }
    });
    docs.retrievalMotion = true;
  }

  docs.enhance.register('showcase', { enhance });
  enhance();
})();
