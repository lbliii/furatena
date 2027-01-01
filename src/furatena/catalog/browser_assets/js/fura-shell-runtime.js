(function () {
  // Let htmx own the short-lived response and hand it to the click. Only
  // explicit shell links may speculate, including links in a hydrated rail.
  function setupNavigationIntent() {
    if (document.documentElement.dataset.furaIntentBound) return;
    document.documentElement.dataset.furaIntentBound = "1";
    // Opt out of implicit mousedown/touchstart fetches on inherited boost links
    // such as Studio and source actions. Normal click handling is unchanged.
    if (window.htmx?.config) {
      htmx.config.preload ??= {};
      htmx.config.preload.autoBoost = false;
    }
    const selector = 'a[hx-preload="fura-intent"][hx-boost="true"][href]';
    const reducedData = window.matchMedia("(prefers-reduced-data: reduce)");
    let candidate;
    let timer;

    function cancel() {
      clearTimeout(timer);
      candidate = null;
    }
    function warm(link) {
      cancel();
      const connection = navigator.connection;
      if (document.hidden || navigator.onLine === false || reducedData.matches ||
          connection?.saveData || /^(slow-)?2g$/.test(connection?.effectiveType)) return;
      // Directory-style pages only. Never warm actions, assets, a different
      // origin, or navigation away from the current editing session.
      if (!(link instanceof HTMLAnchorElement) || !link.isConnected || !link.matches(selector) ||
          link.origin !== location.origin || link.search || link.pathname === location.pathname ||
          !link.pathname.endsWith("/") || link.pathname.includes("/_") ||
          link.closest("form, [contenteditable], [download], [target], [hx-disable]") ||
          document.getElementById("author-studio-workspace")) return;
      link.dispatchEvent(new Event("fura-intent"));
    }
    function modified(event) {
      return event.ctrlKey || event.altKey || event.shiftKey || event.metaKey;
    }
    function consider(event) {
      if (event.pointerType === "touch" || event.buttons || modified(event)) return;
      const link = event.target.closest?.(selector);
      if (!link || link === candidate ||
          (event.type === "focusin" && !link.matches(":focus-visible"))) return;
      cancel();
      candidate = link;
      timer = setTimeout(() => warm(link), 90);
    }
    function leave(event) {
      if (candidate?.contains(event.target) && !candidate.contains(event.relatedTarget)) cancel();
    }
    document.addEventListener("pointerover", consider);
    document.addEventListener("focusin", consider);
    document.addEventListener("pointerout", leave);
    document.addEventListener("focusout", leave);
    document.addEventListener("pointerdown", event => {
      cancel();
      const link = event.target.closest?.(selector);
      if (link && event.button === 0 && !modified(event)) warm(link);
    }, {passive: true});
    document.addEventListener("click", cancel, true);
    document.addEventListener("htmx:before:request", cancel);
    window.addEventListener("pagehide", cancel);
  }

  function setupDocsMobileSidebar() {
    // HTMX restores body attributes, but the document click handler survives.
    if (document.documentElement.dataset.furaDocsSidebarOutsideBound) return;
    document.documentElement.dataset.furaDocsSidebarOutsideBound = "1";
    function closeSidebar(toggle, sidebar, restoreFocus) {
      if (!sidebar || !sidebar.hasAttribute("data-open")) return;
      sidebar.removeAttribute("data-open");
      toggle.setAttribute("aria-expanded", "false");
      document.body.style.overflow = "";
      if (restoreFocus) toggle.focus();
    }
    function controls() {
      const toggle = document.querySelector(".docs-sidebar-toggle");
      const sidebar = toggle && document.getElementById(toggle.getAttribute("aria-controls") || "docs-sidebar");
      return {toggle, sidebar};
    }
    document.addEventListener("click", function (event) {
      const {toggle, sidebar} = controls();
      if (!sidebar || !(event.target instanceof Element)) return;
      if (toggle.contains(event.target)) {
        if (sidebar.hasAttribute("data-open")) {
          closeSidebar(toggle, sidebar, true);
        } else {
          sidebar.setAttribute("data-open", "");
          toggle.setAttribute("aria-expanded", "true");
          document.body.style.overflow = "hidden";
          Array.from(sidebar.querySelectorAll("a[href], button:not([disabled])"))
            .find(item => item.getClientRects().length)?.focus({preventScroll: true});
        }
      } else if (!sidebar.contains(event.target) || event.target.closest("a[href]")) {
        closeSidebar(toggle, sidebar, false);
      }
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Tab") {
        const {toggle, sidebar} = controls();
        if (!sidebar?.hasAttribute("data-open") || document.querySelector(":popover-open")) return;
        const items = Array.from(sidebar.querySelectorAll("a[href],button:not([disabled])"))
          .filter(item => item.getClientRects().length);
        const last = items[items.length - 1];
        if (last && event.target === toggle) {
          event.preventDefault();
          (event.shiftKey ? last : items[0]).focus();
        } else if (last && event.target === (event.shiftKey ? items[0] : last)) {
          event.preventDefault();
          toggle.focus();
        }
        return;
      }
      if (event.key !== "Escape" || document.querySelector(":popover-open")) return;
      const {toggle, sidebar} = controls();
      if (sidebar?.hasAttribute("data-open")) {
        closeSidebar(toggle, sidebar, true);
        event.preventDefault();
      }
    });
    function closeSidebarBeforeSwap(event) {
      const {toggle, sidebar} = controls();
      closeSidebar(toggle, sidebar, false);
      var drawer = document.getElementById("fura-shell-mobile-nav");
      if (drawer?.hasAttribute("data-open") && event?.detail?.target?.contains(drawer)) {
        document.querySelector('[aria-controls="fura-shell-mobile-nav"]')?.click();
      }
    }
    // A queued change on entering mobile can arrive after the first menu click.
    // Only dismiss a mobile control when crossing back to desktop.
    window.matchMedia("(min-width: 64rem)").addEventListener("change", function (event) {
      if (event.matches) closeSidebarBeforeSwap();
    });
    window.matchMedia("(min-width: 768px)").addEventListener("change", function (event) {
      if (!event.matches) return;
      var openMenu = document.querySelector('.chirp-theme-shell__mobile-toggle[aria-expanded="true"]');
      if (openMenu) openMenu.click();
    });
    document.body.addEventListener("htmx:before:swap", closeSidebarBeforeSwap);
  }

  // History restores markup, including data attributes, without its listeners.
  // Track live elements so repeated settle events are safe and old shells can go.
  var boundNavigation = new WeakSet();

  function setupVersionSelector() {
    document.querySelectorAll("[data-docs-version-select]").forEach(function (select) {
      if (boundNavigation.has(select)) return;
      boundNavigation.add(select);
      select.dataset.furaVersionBound = "1";
      select.addEventListener("change", function () {
        var option = select.options[select.selectedIndex];
        if (!option) return;
        var href = option.value;
        var channel = option.getAttribute("data-channel");
        var target = null;
        document.querySelectorAll("[data-docs-version-target]").forEach(function (link) {
          if (!target && link.getAttribute("data-docs-version-target") === channel) {
            target = link;
          }
        });
        if (target && window.htmx) {
          target.click();
          return;
        }
        if (target) {
          window.location.assign(target.href);
          return;
        }
        if (href) window.location.assign(href);
      });
    });
  }

    function setupAuthorReload() {
    if (window.FuraAuthor && typeof window.FuraAuthor.setupAuthorReload === 'function') {
      window.FuraAuthor.setupAuthorReload();
    }
  }


  function setupShellMobileNav() {
    var drawer = document.getElementById("fura-shell-mobile-nav");
    var toggle = document.querySelector(".chirp-theme-shell__mobile-toggle");
    if (!drawer || !toggle || boundNavigation.has(drawer)) return;
    boundNavigation.add(drawer);
    var closeButtons = drawer.querySelectorAll(
      ".chirp-theme-shell__mobile-close, .chirp-theme-shell__mobile-backdrop"
    );

    var previousOverflow;
    function setOpen(open) {
      if (open) {
        previousOverflow = document.body.style.overflow;
        drawer.removeAttribute("inert");
        drawer.removeAttribute("hidden");
        drawer.setAttribute("data-open", "");
        drawer.setAttribute("aria-hidden", "false");
        toggle.setAttribute("aria-expanded", "true");
        document.body.style.overflow = "hidden";
        drawer.querySelector(".chirp-theme-shell__mobile-close")?.focus({preventScroll: true});
      } else {
        if (drawer.contains(document.activeElement)) toggle.focus({preventScroll: true});
        drawer.removeAttribute("data-open");
        drawer.setAttribute("inert", "");
        drawer.setAttribute("hidden", "");
        drawer.setAttribute("aria-hidden", "true");
        toggle.setAttribute("aria-expanded", "false");
        document.body.style.overflow = previousOverflow;
      }
    }

    if (drawer.hasAttribute("data-open")) {
      previousOverflow = "";
      setOpen(false);
    }
    toggle.addEventListener("click", function () {
      setOpen(!drawer.hasAttribute("data-open"));
    });

    closeButtons.forEach(function (button) {
      button.addEventListener("click", function () {
        setOpen(false);
      });
    });

    drawer.querySelectorAll(".chirp-theme-shell__mobile-link").forEach(function (link) {
      link.addEventListener("click", function () {
        setOpen(false);
      });
    });

    drawer.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        setOpen(false);
      } else if (event.key === "Tab") {
        var links = drawer.querySelectorAll(".chirp-theme-shell__mobile-panel :is(a[href],button)");
        var first = links[0], last = links[links.length - 1];
        if (event.shiftKey ? event.target === first : event.target === last) {
          event.preventDefault();
          (event.shiftKey ? last : first).focus();
        }
      }
    });
  }

  function setupShellMegaMenus() {
    // Resolve the current menus on each dismissal. Boosted navigation replaces
    // the shell without replacing the document's outside-click listener.
    function close(menu) {
      menu.removeAttribute("data-open");
      menu.querySelector(".fura-navbar-dropdown__trigger")?.setAttribute("aria-expanded", "false");
      menu.querySelector(".fura-dropdown__menu")?.setAttribute("inert", "");
    }

    function closeOthers(active) {
      document.querySelectorAll("[data-fura-shell-mega]").forEach(function (menu) {
        if (menu !== active) close(menu);
      });
    }

    document.querySelectorAll("[data-fura-shell-mega]").forEach(function (menu) {
      if (boundNavigation.has(menu)) return;
      var trigger = menu.querySelector(".fura-navbar-dropdown__trigger");
      var panel = menu.querySelector(".fura-dropdown__menu");
      if (!trigger || !panel) return;
      boundNavigation.add(menu);
      menu.dataset.furaShellMegaBound = "1";
      close(menu);

      function show() {
        closeOthers(menu);
        panel.removeAttribute("inert");
        trigger.setAttribute("aria-expanded", "true");
      }

      menu.addEventListener("pointerenter", function (event) {
        // Hover never takes a menu away from a reader tabbing through links.
        if (event.pointerType === "mouse" && !document.activeElement?.closest(".fura-dropdown__menu")) show();
      });
      menu.addEventListener("pointerleave", function () {
        if (!menu.hasAttribute("data-open") && !menu.contains(document.activeElement)) close(menu);
      });
      menu.addEventListener("focusin", function () {
        if (trigger.matches(":focus-visible") || panel.contains(document.activeElement)) show();
      });
      menu.addEventListener("focusout", function (event) {
        if (menu.contains(event.relatedTarget)) return;
        if (event.relatedTarget || !menu.hasAttribute("data-open")) close(menu);
      });
      trigger.addEventListener("click", function () {
        if (menu.hasAttribute("data-open")) {
          close(menu);
        } else {
          menu.setAttribute("data-open", "");
          show();
        }
      });
    });

    if (!document.body.dataset.furaShellMegaOutsideBound) {
      document.body.dataset.furaShellMegaOutsideBound = "1";
      window.matchMedia("(min-width: 768px)").addEventListener("change", function (event) {
        if (!event.matches) closeOthers(null);
      });
      document.addEventListener("click", function (event) {
        if (!event.target.closest?.("[data-fura-shell-mega]")) closeOthers(null);
      });
      document.addEventListener("keydown", function (event) {
        if (event.key !== "Escape") return;
        var menu = document.activeElement?.closest("[data-fura-shell-mega]");
        if (menu) menu.querySelector(".fura-navbar-dropdown__trigger").focus({preventScroll: true});
        closeOthers(null);
      });
    }
  }

  function copyTextToClipboard(text) {
    if (!text) return Promise.reject(new Error("Nothing to copy."));
    if (window.FuraDocsUtils?.copyToClipboard) return window.FuraDocsUtils.copyToClipboard(text);
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(text);
    }
    var textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.insetInlineStart = "-9999px";
    document.body.appendChild(textarea);
    textarea.select();
    try {
      if (!document.execCommand("copy")) throw new Error("Clipboard unavailable.");
      return Promise.resolve();
    } catch (error) {
      return Promise.reject(error);
    } finally {
      textarea.remove();
    }
  }

  function copyPayloadForAction(button, action) {
    if (action === "copy-source-path") {
      return Promise.resolve(button.getAttribute("data-source-path") || "");
    }
    if (action === "copy-url") {
      return Promise.resolve(new URL(button.getAttribute("data-url") || window.location.href, document.baseURI).href);
    }
    if (action === "copy-llm-txt") {
      var url = button.getAttribute("data-url");
      if (!url) return Promise.reject(new Error("Missing LLM text URL."));
      return fetch(url, { headers: { "Accept": "text/plain" } }).then(function (response) {
        if (!response.ok) throw new Error("Unable to fetch LLM text.");
        return response.text();
      });
    }
    return Promise.reject(new Error("Unsupported copy action."));
  }

  function setupPageActionCopies() {
    if (document.documentElement.dataset.furaPageActionCopyBound) return;
    document.documentElement.dataset.furaPageActionCopyBound = "1";
    document.addEventListener("click", function (event) {
      var target = event.target;
      if (!target || typeof target.closest !== "function") return;
      var button = target.closest("[data-action]");
      if (!button) return;
      var action = button.getAttribute("data-action");
      if (action !== "copy-url" && action !== "copy-llm-txt" && action !== "copy-source-path") return;
      event.preventDefault();
      if (button.dataset.copyState) return;
      const label = button.querySelector("span");
      const original = label?.textContent;
      function report(state, message) {
        button.dataset.copyState = state;
        if (label) label.textContent = message;
      }
      report("pending", "Copying…");
      copyPayloadForAction(button, action)
        .then(copyTextToClipboard)
        .then(() => report("copied", "Copied"))
        .catch(() => report("failed", "Copy failed"))
        .finally(() => {
          window.setTimeout(() => {
            if (label) label.textContent = original;
            delete button.dataset.copyState;
          }, 1800);
        });
    });
  }

  function syncDocsChrome() {
    setupDocsMobileSidebar();
    setupShellMobileNav();
    setupVersionSelector();
    setupAuthorReload();
    setupShellMegaMenus();
    setupPageActionCopies();
  }

  // Boosted navigation swaps only #fura-page-stage, so the skip link and site
  // header before it persist. Bring those persistent nodes up to date from the
  // response in place: attributes and text change, elements stay the same nodes.
  // Client enhancement markers stay on the live node; the response never ships
  // them, and dropping them makes later settle handlers bind the same control twice.
  function isClientAttribute(name) {
    return name === "data-ready" || name.endsWith("-bound");
  }

  function syncAttributes(live, next) {
    for (const attr of Array.from(live.attributes)) {
      if (!next.hasAttribute(attr.name) && !isClientAttribute(attr.name)) {
        live.removeAttribute(attr.name);
      }
    }
    for (const attr of Array.from(next.attributes)) {
      if (live.getAttribute(attr.name) !== attr.value) live.setAttribute(attr.name, attr.value);
    }
  }

  function syncChildren(live, next) {
    const liveKids = Array.from(live.childNodes);
    const nextKids = Array.from(next.childNodes);
    const sameShape =
      liveKids.length === nextKids.length &&
      liveKids.every(function (kid, i) {
        return kid.nodeType === nextKids[i].nodeType && kid.nodeName === nextKids[i].nodeName;
      });
    if (!sameShape) {
      live.replaceChildren.apply(live, nextKids.map(function (kid) {
        return document.importNode(kid, true);
      }));
      return;
    }
    liveKids.forEach(function (kid, i) {
      syncNode(kid, nextKids[i]);
    });
  }

  function syncNode(live, next) {
    if (live.nodeType !== Node.ELEMENT_NODE) {
      if (live.nodeValue !== next.nodeValue) live.nodeValue = next.nodeValue;
      return;
    }
    syncAttributes(live, next);
    syncChildren(live, next);
  }

  function persistentChrome(root, stage) {
    const nodes = [];
    for (let node = stage.previousSibling; node && node !== root; node = node.previousSibling) {
      nodes.unshift(node);
    }
    return nodes;
  }

  // The site header element itself. Wrappers around it (the reader bar, the
  // gilded frame) may differ between page types; the header node must not.
  var HEADER_SELECTOR =
    "header.top, header.chirp-theme-shell__header, nav[data-fura-primary-nav], nav.docs-site";

  function headerOf(node) {
    if (node.nodeType !== Node.ELEMENT_NODE) return null;
    if (node.matches(HEADER_SELECTOR)) return node;
    return node.querySelector(HEADER_SELECTOR);
  }

  function chromeIndex(nodes) {
    for (var i = 0; i < nodes.length; i += 1) {
      if (headerOf(nodes[i])) return i;
    }
    return -1;
  }

  // Nodes around the header (surface styles, agent discovery, skip link) follow
  // the response; they are not the header, so replacing them cannot flicker it.
  function replaceRun(root, oldNodes, newNodes, before) {
    oldNodes.forEach(function (node) { node.remove(); });
    newNodes.forEach(function (node) { root.insertBefore(document.importNode(node, true), before); });
  }

  function placeChrome(root, liveChrome, nextChrome, liveHeader, nextHeader) {
    if (liveChrome === liveHeader && nextChrome === nextHeader) {
      syncAttributes(liveHeader, nextHeader);
      syncChildren(liveHeader, nextHeader);
      return liveHeader;
    }
    if (
      liveChrome !== liveHeader &&
      nextChrome !== nextHeader &&
      liveChrome.nodeName === nextChrome.nodeName &&
      liveHeader.parentNode === liveChrome &&
      nextHeader.parentNode === nextChrome
    ) {
      // Same wrapper holding the header directly: keep both nodes.
      syncAttributes(liveChrome, nextChrome);
      syncAttributes(liveHeader, nextHeader);
      syncChildren(liveHeader, nextHeader);
      var liveKids = Array.from(liveChrome.childNodes);
      var nextKids = Array.from(nextChrome.childNodes);
      var li = liveKids.indexOf(liveHeader);
      var ni = nextKids.indexOf(nextHeader);
      replaceRun(liveChrome, liveKids.slice(0, li), nextKids.slice(0, ni), liveHeader);
      replaceRun(liveChrome, liveKids.slice(li + 1), nextKids.slice(ni + 1), null);
      return liveChrome;
    }
    // Wrappers differ (reader bar, gilded frame, or bare header). Rebuild the
    // wrapper from the response and move the live header into it.
    var shell = nextChrome === nextHeader ? null : document.importNode(nextChrome, true);
    if (!shell) {
      root.insertBefore(liveHeader, liveChrome);
      syncAttributes(liveHeader, nextHeader);
      syncChildren(liveHeader, nextHeader);
      if (liveChrome !== liveHeader) liveChrome.remove();
      return liveHeader;
    }
    var slot = headerOf(shell);
    root.insertBefore(shell, liveChrome);
    syncAttributes(liveHeader, nextHeader);
    syncChildren(liveHeader, nextHeader);
    slot.replaceWith(liveHeader);
    liveChrome.remove();
    return shell;
  }

  function syncPersistentShell(event) {
    const ctx = event.detail && event.detail.ctx;
    const stage = document.getElementById("fura-page-stage");
    const root = document.getElementById("page-root");
    if (!ctx || typeof ctx.text !== "string" || !stage || !root || stage.parentElement !== root) return;
    if (ctx.target !== stage) return;
    const nextRoot = new DOMParser().parseFromString(ctx.text, "text/html").getElementById("page-root");
    const nextStage = nextRoot && nextRoot.querySelector(":scope > #fura-page-stage");
    if (!nextStage) return;
    syncAttributes(root, nextRoot);
    const live = persistentChrome(root, stage);
    const next = persistentChrome(nextRoot, nextStage);
    const li = chromeIndex(live);
    const ni = chromeIndex(next);
    if (li < 0 || ni < 0) {
      replaceRun(root, live, next, stage);
      return;
    }
    const liveChrome = live[li];
    const nextChrome = next[ni];
    const chrome = placeChrome(
      root, liveChrome, nextChrome, headerOf(liveChrome), headerOf(nextChrome)
    );
    replaceRun(root, live.slice(0, li), next.slice(0, ni), chrome);
    replaceRun(root, live.slice(li + 1), next.slice(ni + 1), stage);
  }

  document.addEventListener("htmx:before:swap", syncPersistentShell);

  // Back and forward restore the whole body from history, which would rebuild
  // the header. Keep the live header node and put it back, updated in place,
  // once the restored body is in the document.
  var historyHeader = null;

  function currentHeader() {
    const stage = document.getElementById("fura-page-stage");
    const root = document.getElementById("page-root");
    if (!stage || !root || stage.parentElement !== root) return null;
    const nodes = persistentChrome(root, stage);
    const index = chromeIndex(nodes);
    return index < 0 ? null : headerOf(nodes[index]);
  }

  function rememberHistoryHeader(event) {
    const ctx = event.detail && event.detail.ctx;
    historyHeader = null;
    if (!ctx || ctx.target !== document.body || ctx.swap !== "outerSync") return;
    historyHeader = currentHeader();
  }

  function restoreHistoryHeader(event) {
    const ctx = event.detail && event.detail.ctx;
    const saved = historyHeader;
    historyHeader = null;
    if (!saved || !ctx || ctx.target !== document.body || ctx.swap !== "outerSync") return;
    const fresh = currentHeader();
    if (!fresh || fresh === saved || fresh.nodeName !== saved.nodeName) return;
    syncAttributes(saved, fresh);
    syncChildren(saved, fresh);
    fresh.replaceWith(saved);
  }

  document.addEventListener("htmx:before:swap", rememberHistoryHeader);
  document.addEventListener("htmx:after:swap", restoreHistoryHeader);

  document.body.addEventListener("htmx:after:settle", syncDocsChrome);
  document.addEventListener("htmx:before:history:restore", syncDocsChrome);
  setupNavigationIntent();
  syncDocsChrome();
})();
