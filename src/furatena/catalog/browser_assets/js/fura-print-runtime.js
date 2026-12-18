(function () {
  'use strict';

  var printState = null;

  function cleanPrintUrl(raw) {
    if (!raw) return null;
    var url;
    try {
      url = new URL(raw, document.baseURI);
    } catch (_err) {
      return null;
    }
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
    Array.from(url.searchParams.keys()).forEach(function (key) {
      if (/^(utm_|fbclid$|gclid$)/i.test(key)) url.searchParams.delete(key);
    });
    return url;
  }

  function printableLink(link, article) {
    if (link.closest('[inert], [role="menu"], details:not([open]) > :not(summary), [data-print-hidden], .print-hidden') ||
        getComputedStyle(link).visibility !== 'visible') return false;
    // Native beforeprint can run while screen CSS still hides public tab panels.
    var publicTabs = 'fura-doc-tabs > .fura-tab-panels > .fura-tab-panel, ' +
      'fura-doc-tabs > .fura-tab-panels > .fura-tab-panel > .fura-tab-panel__label';
    for (var node = link; node; node = node.parentElement) {
      if (!(node.hidden && node.matches(publicTabs)) &&
          (node.hidden || getComputedStyle(node).display === 'none')) return false;
      if (node === article) break;
    }
    return true;
  }

  function preparePrintPublication() {
    if (printState) return;
    // Prefer the authored prose. Marketing pages use articles for individual cards.
    var article = document.querySelector('#page-root article.prose') ||
      document.getElementById('page-content') || document.getElementById('page-root') ||
      document.querySelector('main, article');
    if (!article) return;
    var root = document.documentElement;
    var canonical = cleanPrintUrl(document.querySelector('link[rel="canonical"]')?.href) || cleanPrintUrl(location.href);
    if (!canonical) return;
    var footer = document.createElement('footer');
    footer.dataset.furaPrintNotes = '';
    var title = document.createElement('strong');
    title.textContent = document.title;
    var source = document.createElement('a');
    source.href = canonical.href;
    source.textContent = canonical.href;
    footer.append(title, document.createElement('br'), source);
    printState = { theme: root.getAttribute('data-theme'), links: [], footer: footer };
    root.setAttribute('data-theme', 'light');

    var external = new Set();
    var visibleUrls = new Set([canonical.href]);
    article.querySelectorAll('a[href]').forEach(function (link) {
      if (!printableLink(link, article)) return;
      var original = link.getAttribute('href');
      var url = cleanPrintUrl(original);
      if (!url) return;
      var originalUrl = new URL(original, document.baseURI);
      var externalLink = url.origin !== location.origin && url.origin !== canonical.origin;
      var text = link.textContent.trim();
      var visibleUrl = text === originalUrl.href || text === url.href;
      var printedLabel = externalLink && visibleUrls.has(url.href) ? url.host : url.href;
      var changes = [];
      if (visibleUrl && text !== printedLabel) {
        // Preserve markup (and listeners) inside authored autolinks on restoration.
        var nodes = document.createTreeWalker(link, NodeFilter.SHOW_TEXT);
        var node;
        while ((node = nodes.nextNode())) {
          if (!node.data.trim()) continue;
          changes.push([node, node.data]);
          node.data = changes.length === 1 ? printedLabel : '';
        }
      }
      if (url.href !== originalUrl.href || changes.length) {
        printState.links.push({ link: link, href: original, changes: changes });
        if (url.href !== originalUrl.href) link.href = url.href;
      }
      if (visibleUrl) visibleUrls.add(url.href);
      if (externalLink) external.add(url.href);
    });
    var list = document.createElement('ol');
    external.forEach(function (href) {
      if (visibleUrls.has(href)) return;
      var item = document.createElement('li');
      var link = document.createElement('a');
      link.href = href;
      link.textContent = href;
      item.append(link);
      list.append(item);
    });
    if (list.children.length) footer.append(list);
    article.append(footer);
    // A boosted navigation replaces the article without leaving the document.
    // Watch only while printing, using the same lifecycle for every htmx tier.
    printState.outlet = new MutationObserver(function () {
      if (!footer.isConnected) restorePrintPublication();
    });
    printState.outlet.observe(document.body, { childList: true, subtree: true });
  }

  function restorePrintPublication() {
    if (!printState) return;
    printState.outlet.disconnect();
    printState.footer.remove();
    printState.links.forEach(function (record) {
      record.link.setAttribute('href', record.href);
      record.changes.forEach(function (change) { change[0].data = change[1]; });
    });
    if (printState.theme === null) document.documentElement.removeAttribute('data-theme');
    else document.documentElement.setAttribute('data-theme', printState.theme);
    printState = null;
  }

  window.addEventListener('beforeprint', preparePrintPublication);
  window.addEventListener('afterprint', restorePrintPublication);
  window.addEventListener('pagehide', restorePrintPublication);
  window.addEventListener('popstate', restorePrintPublication);
})();
