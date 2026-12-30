(function () {
  var searchRequest = 0;
  var searchModalActiveIndex = -1;
  var searchReturnFocus = null;

  // A question is never shared by typing, opening a link or pressing Enter
  // in search. Confirm the visible text before sending it to site authors.
  document.addEventListener("click", async event => {
    const button = event.target.closest("[data-search-gap]");
    if (!button || button.disabled) return;
    const modal = button.closest("#search-modal");
    const field = document.getElementById(modal ? "search-modal-input" : "search-page-input");
    const note = button.parentElement.querySelector("span");
    const question = button.dataset.searchGap;
    if (!field || !note || field.value.trim() !== question) return;
    note.setAttribute("role", "status");
    if (!button.hasAttribute("data-confirm")) {
      const original = note.textContent;
      const label = button.getAttribute("aria-label");
      const reset = () => {
        if (!button.disabled) {
          note.textContent = original;
          button.title = label;
          button.setAttribute("aria-label", label);
          button.removeAttribute("data-confirm");
        }
      };
      button.dataset.confirm = "";
      button.title = "Send question";
      button.setAttribute("aria-label", button.title);
      note.textContent = field.scrollWidth > field.clientWidth
        ? "Send to authors? “" + question + "”"
        : "Send this question to site authors?";
      button.focus({preventScroll:true});
      button.onblur = reset;
      button.onkeydown = e => {
        if (e.key === "Escape") {
          e.preventDefault();
          field.focus({preventScroll:true});
        }
      };
      return;
    }
    button.disabled = true;
    note.textContent = "Sending…";
    const edition = button.dataset.searchEdition || (modal ? "" : field.form?.elements.channel?.value || "");
    const proof = document.querySelector('meta[name="csrf-token"]')?.content;
    try {
      const response = await fetch("/search/questions", {
        method:"POST", mode:"same-origin", redirect:"error",
        headers:{"X-Fura-Question":"1", ...(proof ? {"X-CSRF-Token":proof} : {})},
        body:new URLSearchParams({question, edition}),
      });
      if (!response.ok || !(await response.json()).ok) throw new Error();
      note.textContent = "Shared with authors";
      button.remove();
      if (document.activeElement === document.body) field.focus({preventScroll:true});
    } catch {
      button.disabled = false;
      note.textContent = "Couldn’t send. Try again.";
      button.removeAttribute("data-confirm");
      button.onblur = null;
      button.setAttribute("aria-label", "Retry sharing");
      button.title = "Retry sharing";
    }
  });
  var searchScroll;

  function searchModalElements() {
    return {
      modal: document.getElementById("search-modal"),
      input: document.getElementById("search-modal-input"),
      results: document.getElementById("search-modal-results-list"),
    };
  }

  function searchModalResultLinks(results) {
    if (!results) return [];
    return Array.from(results.querySelectorAll(".search-modal__result-link")).filter(function (link) {
      return !link.closest("[hidden]");
    });
  }

  function setSearchModalActiveIndex(index) {
    var els = searchModalElements();
    if (!els.input || !els.results) return;
    els.results.querySelectorAll("[aria-selected], [id^=search-option-]").forEach(function (link) {
      link.removeAttribute("aria-selected");
      link.removeAttribute("id");
      link.classList.remove("is-active");
    });
    var links = searchModalResultLinks(els.results);
    searchModalActiveIndex = links.length ? Math.max(0, Math.min(index, links.length - 1)) : -1;
    links.forEach(function (link, i) {
      link.id = "search-option-" + i;
      link.classList.toggle("is-active", i === searchModalActiveIndex);
      if (i === searchModalActiveIndex) link.setAttribute("aria-selected", "true");
      else link.removeAttribute("aria-selected");
    });
    if (searchModalActiveIndex >= 0 && links[searchModalActiveIndex]) {
      els.input.setAttribute("aria-activedescendant", links[searchModalActiveIndex].id);
      links[searchModalActiveIndex].scrollIntoView({ block: "nearest" });
    }
    if (!links.length) els.input.removeAttribute("aria-activedescendant");
    els.input.setAttribute("aria-expanded", links.length > 0 ? "true" : "false");
  }

  // Preserve query highlights, text and accessible names while distinguishing verbs.
  function markOperations(root) {
    root.querySelectorAll(".search-modal__result-title, .search-product-card__title a").forEach(function (title) {
      if (title.querySelector("[data-method]")) return;
      var match = /^(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS|TRACE) \//.exec(title.textContent);
      if (!match) return;
      var method = document.createElement("span");
      method.dataset.method = match[1];
      method.className = "fura-verb";
      var text = document.createTreeWalker(title, NodeFilter.SHOW_TEXT);
      var remaining = match[1].length;
      var node = text.nextNode();
      while (node && remaining > node.length) {
        remaining -= node.length;
        node = text.nextNode();
      }
      if (!node) return;
      var range = document.createRange();
      range.setStart(title, 0);
      range.setEnd(node, remaining);
      method.append(range.extractContents());
      title.prepend(method);
    });
  }
  document.addEventListener("fura:search-results", function (event) {
    markOperations(event.target);
    scopeCaption(document.getElementById("search-page-section"));
    enablePreviews(event.target);
  });

  function isTypingTarget(target) {
    if (!target || typeof target.closest !== "function") return false;
    return target.isContentEditable ||
      !!target.closest("input, textarea, select, [role=textbox], [role=combobox]");
  }

  function closeSearchModal(navigating) {
    var modal = searchModalElements().modal;
    if (!modal) return;
    if (modal.open && typeof modal.close === "function") {
      modal.close();
      if (!navigating && searchScroll) window.scrollTo(searchScroll);
      return;
    }
    modal.removeAttribute("open");
    document.body.classList.remove("search-modal-open");
    searchModalActiveIndex = -1;
    var restore = searchReturnFocus;
    searchReturnFocus = null;
    if (restore && restore !== document.body && typeof restore.focus === "function" && document.contains(restore)) {
      restore.focus({preventScroll:true});
    }
  }

  function openSearchModal(trigger) {
    var els = searchModalElements();
    if (!els.modal || !els.input || !els.results) return;
    if (!els.modal.open) {
      searchReturnFocus = trigger || document.activeElement;
      searchScroll = {top:window.scrollY, left:window.scrollX, behavior:"instant"};
    }
    if (typeof els.modal.showModal === "function" && !els.modal.open) {
      els.modal.showModal();
    } else if (!els.modal.open) {
      els.modal.setAttribute("open", "");
    }
    document.body.classList.add("search-modal-open");
    els.input.value = "";
    els.input.dispatchEvent(new Event("input"));
    els.input.focus({preventScroll:true});
  }

  function focusPageSearch() {
    var pageInput = document.getElementById("search-page-input");
    if (!pageInput) return false;
    pageInput.focus();
    pageInput.select();
    return true;
  }

  function openSearchUi(trigger) {
    if (document.querySelector('dialog[open]:not(#search-modal)')) return;
    var sidebarToggle = document.querySelector('.docs-sidebar-toggle[aria-expanded="true"]');
    if (sidebarToggle) {
      if (trigger?.closest("#docs-sidebar")) trigger = sidebarToggle;
      sidebarToggle.click();
    }
    var siteToggle = document.querySelector('.chirp-theme-shell__mobile-toggle[aria-expanded="true"]');
    if (siteToggle) siteToggle.click();
    if (focusPageSearch()) return;
    openSearchModal(trigger);
  }

  // Only compare identifiers. Never show a stored title, issue a speculative
  // request or follow a stored URL. Resolve every target in the current DOM.
  function readingKey(value) {
    let key = 2166136261;
    for (let i = 0; i < value.length; i++) key = Math.imul(key ^ value.charCodeAt(i), 16777619);
    return (key >>> 0).toString(36);
  }

  const savedKey = "fura:bookmarks:v1";
  const positionKey = "fura:reading:v1";
  const jumpKey = "fura:continue:v1";
  const fallback = new Map();
  function readingList(key, items) {
    if (!items && fallback.has(key)) return fallback.get(key);
    try {
      const storage = key === savedKey ? localStorage : sessionStorage;
      if (items) {
        storage.setItem(key, JSON.stringify(items));
        fallback.delete(key);
        return items;
      }
      const list = JSON.parse(storage.getItem(key));
      if (Array.isArray(list)) return list.filter(item => typeof item === "string" && /^[a-z0-9]+:[a-z0-9]+$/.test(item));
    } catch {
      // Private browsing can deny storage or exhaust the quota.
      if (items) fallback.set(key, items);
    }
    return fallback.get(key) || [];
  }

  function readerPage(path = location.pathname) {
    return readingKey([document.documentElement.lang,
      document.getElementById("search-modal")?.dataset.searchEdition, path.replace(/\/$/, "")].join("|")) + ":";
  }

  function sections() {
    const prefix = readerPage();
    const items = new Map();
    for (const link of document.querySelectorAll('[data-reader-guide] .toc-link[href^="#"]')) {
      const id = link.getAttribute("href").slice(1);
      const target = document.getElementById(id);
      if (!target?.matches("h2,h3,h4,h5,h6") || !target.closest("[data-reader-article]")) continue;
      const name = (link.querySelector(".chirp-theme-doc-toc__label") || link).textContent.trim();
      items.set(prefix + readingKey(id), {name, target, link});
    }
    return items;
  }

  function currentSection(items = sections()) {
    let active;
    for (const [key, {link, target}] of items) {
      const rect = target.getBoundingClientRect();
      if (!rect.height) continue;
      if (link.hash === location.hash && rect.bottom > 0 && rect.top < innerHeight) return key;
      if (rect.top <= 120) active = key;
    }
    return active;
  }

  function rememberSection() {
    if (!document.querySelector("[data-reader-article]") || document.querySelector("dialog[open]")) return;
    const key = currentSection();
    if (!key) return;
    const list = readingList(positionKey);
    if (list[0] === key) return;
    readingList(positionKey, [key, ...list.filter(item => !item.startsWith(readerPage()))].slice(0, 12));
  }
  window.addEventListener("pagehide", rememberSection);
  document.addEventListener("scrollend", rememberSection);
  document.addEventListener("htmx:before:swap", event => {
    if (["main", "page-root"].includes(event.detail?.target?.id)) rememberSection();
  });

  function updateBookmarks() {
    const template = document.getElementById("reader-bookmark-action");
    if (!template) return;
    const labels = template.dataset;
    const saved = new Set(readingList(savedKey));
    const mobile = new Map(Array.from(document.querySelectorAll("[data-reader-outline] nav a"), a => [a.hash, a]));
    for (const [key, {name, link}] of sections()) {
      for (const row of [link, mobile.get(link.hash)]) {
        if (!row) continue;
        let button = row.nextElementSibling;
        if (!button?.matches("[data-bookmark]")) {
          button = template.content.firstElementChild.cloneNode(true);
          row.after(button);
        }
        button.dataset.bookmark = key;
        button.setAttribute("aria-pressed", String(saved.has(key)));
        const action = saved.has(key) ? labels.remove : labels.save;
        button.setAttribute("aria-label", action + " · " + name);
        button.title = action;
      }
    }
  }
  document.addEventListener("fura:outline-ready", updateBookmarks);
  window.addEventListener("storage", event => {
    if (event.key === savedKey || event.key === null) updateBookmarks();
  });
  document.addEventListener("click", event => {
    const button = event.target.closest("#toc-panel [data-bookmark], [data-reader-outline] [data-bookmark]");
    if (!button) return;
    event.preventDefault();
    const key = button.dataset.bookmark;
    if (!sections().has(key)) return;
    const saved = readingList(savedKey);
    readingList(savedKey, saved.includes(key) ? saved.filter(entry => entry !== key) : [key, ...saved]);
    updateBookmarks();
  });

  // Switching between drawer and sidebar changes line breaks above a
  // bookmarked heading. Keep the jump aligned until the reader scrolls away.
  let sectionJump;
  window.addEventListener("resize", () => {
    if (!sectionJump || sectionJump.width === innerWidth) return;
    const {target, hash} = sectionJump;
    if (!target.isConnected || hash !== location.hash) {
      sectionJump = null;
      return;
    }
    alignSection(target);
  });
  document.addEventListener("scrollend", () => {
    if (!sectionJump || sectionJump.width !== innerWidth) return;
    const rect = sectionJump.target.getBoundingClientRect();
    if (rect.bottom <= 0 || rect.top >= innerHeight) sectionJump = null;
  });
  function alignSection(target) {
    target.scrollIntoView({block:"start", behavior:"instant"});
    sectionJump = {target, hash: location.hash, width: innerWidth};
  }

  // A cross-page shortcut carries a one-use section key. An explicit
  // fragment, a changed heading or a different destination wins every time.
  function followSection() {
    if (sectionJump && !sectionJump.target.isConnected) sectionJump = null;
    const [key] = readingList(jumpKey);
    if (!key) return;
    readingList(jumpKey, []);
    if (location.hash || !key.startsWith(readerPage())) return;
    const match = sections().get(key);
    if (!match) return;
    history.replaceState(history.state, "", match.link.hash);
    alignSection(match.target);
  }

  // Prefer a guide referenced by the passage being read. Only promote a
  // destination that is also in the current navigation and not already shown.
  function nextReading(target, allowed) {
    for (let block = target?.nextElementSibling; block; block = block.nextElementSibling) {
      if (block.matches("h1,h2,h3,h4,h5,h6")) break;
      for (const link of block.querySelectorAll("a[href]")) {
        if (link.origin !== location.origin || link.search || link.hash || link.closest("[hidden]")) continue;
        const key = readerPage(link.pathname);
        if (allowed.has(key)) return key;
      }
    }
    const next = document.querySelector(".page-navigation a[rel=next]");
    if (next && next.origin === location.origin) return readerPage(next.pathname);
  }

  function recentPages(shortcuts, label) {
    if (!shortcuts) return;
    const template = document.getElementById("reader-bookmark-action");
    const labels = template?.dataset;
    const allowed = new Map();
    const currentPage = readerPage();
    for (const link of document.querySelectorAll("#docs-sidebar a[href], [data-search-shortcuts] a[href], .page-navigation a[rel=next]")) {
      const name = link.querySelector(".fura-sidebar__label, .fura-card__title, strong")?.textContent.trim();
      if (!name || link.origin !== location.origin || link.search || link.hash) continue;
      const key = readerPage(link.pathname);
      if (key !== currentPage && (!allowed.has(key) || link.closest("#docs-sidebar"))) {
        allowed.set(key, {name, href:link.href});
      }
    }
    const rows = document.createDocumentFragment();
    const here = sections();
    const current = currentSection(here);
    const seen = new Set();
    function add(key, text, kind) {
      if (seen.has(key)) return;
      const page = key.split(":")[0] + ":";
      const section = here.get(key);
      const destination = section || allowed.get(page);
      if (!destination) return;
      const link = document.createElement("a");
      link.href = section ? section.link.hash : destination.href;
      link.dataset.reading = kind;
      if (kind === "recent") link.dataset.recent = "";
      if (section) {
        for (const item of shortcuts.querySelectorAll("[data-current-outline] a")) {
          if (item.hash === section.link.hash) item.hidden = true;
        }
      } else {
        allowed.delete(page);
        if (key !== page) {
          link.setAttribute("hx-boost", "false");
          link.addEventListener("click", event => {
            if (!event.metaKey && !event.ctrlKey && !event.shiftKey) readingList(jumpKey, [key]);
          });
        }
        for (const original of shortcuts.querySelectorAll("a[href]")) {
          if (original.pathname === link.pathname) {
            original.hidden = true;
            original.dataset.replaced = "";
          }
        }
      }
      const name = document.createElement("strong");
      name.textContent = destination.name;
      const badge = document.createElement("small");
      if (kind === "saved") {
        badge.append(template.content.querySelector("svg").cloneNode(true));
        badge.title = text;
        link.setAttribute("aria-label", destination.name + " · " + text);
      } else badge.textContent = text;
      link.append(name, badge);
      rows.append(link);
      seen.add(key);
      return true;
    }
    if (labels) {
      for (const key of readingList(savedKey)) add(key, labels.saved, "saved");
      for (const key of readingList(positionKey)) {
        if (key !== current && add(key, labels.continue, "continue")) break;
      }
    }
    const entries = window.navigation?.entries?.() || [];
    for (let i = (window.navigation?.currentEntry?.index || 0) - 1; i >= 0 && seen.size < 3; i--) {
      if (!entries[i]?.url) continue;
      const url = new URL(entries[i].url);
      if (url.origin === location.origin) add(readerPage(url.pathname), label, "recent");
    }
    const next = nextReading(here.get(current)?.target, allowed);
    if (labels && next) add(next, labels.next, "next");
    // Leave room for the current section and a next step in a tall saved list.
    const saved = rows.querySelectorAll("[data-reading=saved]");
    if (saved.length > 3) {
      const more = document.createElement("details");
      const summary = document.createElement("summary");
      more.dataset.reading = "more";
      summary.textContent = labels.saved + " · +" + (saved.length - 2);
      more.append(summary, ...Array.from(saved).slice(2));
      saved[1].after(more);
    }
    const group = shortcuts.querySelector("[data-current-outline]");
    if (group && !group.querySelector("a:not([hidden]), button")) group.remove();
    shortcuts.prepend(rows);
  }

  // One requested article at a time. Only text and heading ids from the
  // published reader are used. No page HTML is attached to the live document.
  let preview;
  function closePreview() {
    if (!preview) return;
    preview.controller.abort();
    preview.button.setAttribute("aria-expanded", "false");
    preview.button.removeAttribute("aria-controls");
    preview.panel.remove();
    preview = null;
  }

  async function togglePreview(button, link, labels) {
    const collapse = preview?.button === button;
    closePreview();
    if (collapse) return;
    // A preview opened on another row becomes the keyboard destination too.
    const list = link.closest("#search-modal-results-list");
    if (list) setSearchModalActiveIndex(searchModalResultLinks(list).indexOf(link));
    const panel = document.createElement("section");
    panel.id = "search-passage";
    panel.setAttribute("aria-live", "polite");
    panel.textContent = labels.loading;
    button.setAttribute("aria-expanded", "true");
    button.setAttribute("aria-controls", panel.id);
    button.after(panel);
    const controller = new AbortController();
    preview = {button, panel, controller};
    const url = new URL(link.href);
    try {
      const response = await fetch(url, {mode:"same-origin", redirect:"error",
        referrerPolicy:"no-referrer", signal:controller.signal});
      if (!response.ok || !response.headers.get("content-type")?.includes("text/html")) throw new Error();
      const html = await response.text();
      if (controller.signal.aborted || !panel.isConnected) return;
      const source = document.createElement("template");
      source.innerHTML = html;
      const article = source.content.querySelector("article.prose, .chirp-theme-docs-layout__article");
      if (!article) throw new Error();
      article.querySelectorAll("script, style, [hidden], [aria-hidden=true], template, form, nav, button").forEach(el => el.remove());
      const headings = Array.from(article.querySelectorAll("h2[id], h3[id], h4[id]"));
      const matched = source.content.getElementById(decodeURIComponent(url.hash.slice(1)));
      const start = headings.includes(matched) ? matched : null;
      const extract = document.createRange();
      extract.selectNodeContents(article);
      if (start) extract.setStartAfter(start);
      const next = headings[headings.indexOf(start) + 1];
      if (next) extract.setEndBefore(next);
      const content = extract.cloneContents();
      for (const row of content.querySelectorAll("tr")) {
        const labels = Array.from(row.cells, cell => cell.textContent.trim());
        row.replaceWith("\n" + labels.join(" · ") + "\n");
      }
      const text = content.textContent.trim().replace(/[ \t]+/g, " ").replace(/\n+/g, "\n");
      const snippet = document.createElement("p");
      snippet.textContent = text.length > 420 ? text.slice(0, 420).replace(/\s+\S*$/, "") + "…" : text;
      panel.replaceChildren();
      function headingLink(heading) {
        const jump = document.createElement("a");
        url.hash = heading.id;
        jump.href = url.href;
        jump.textContent = heading.textContent.trim();
        panel.append(jump);
      }
      if (start && !button.parentElement.querySelector(".search-direct-match")) headingLink(start);
      if (text) panel.append(snippet);
      if (!start) headings.slice(0, 4).forEach(headingLink);
      if (!panel.children.length) throw new Error();
      panel.scrollIntoView({block:"nearest"});
    } catch {
      if (!controller.signal.aborted) panel.textContent = labels.error;
    }
  }

  function enablePreviews(container) {
    const template = document.getElementById("search-preview-action");
    if (!template) return;
    const results = ".search-modal__result a[role=option], .search-product-card__title a, .search-page__result-link";
    for (const link of container.querySelectorAll(results)) {
      const row = link.closest("li, .search-product-card");
      // Only reader routes emitted by search. Skip downloads, actions,
      // other sites and service endpoints, even in a custom result template.
      if (link.matches(".search-answer") || !row || row.querySelector("[data-search-preview]") || link.origin !== location.origin ||
          link.search || link.hasAttribute("download") || /\/(?:_|%5f)|%2f|%5c/i.test(link.pathname) ||
          !/\/$|\.html?$/.test(link.pathname) && !(link.hash && /\/[^/.]+$/.test(link.pathname))) continue;
      const button = template.content.firstElementChild.cloneNode(true);
      const title = link.querySelector(".search-modal__result-title") || link;
      button.setAttribute("aria-label", button.getAttribute("aria-label") + " · " + title.textContent.trim());
      button.addEventListener("click", () => togglePreview(button, link, template.dataset));
      row.append(button);
    }
  }

  // Native selects keep their full option text and keyboard navigation.
  // Mirror only the closed value so WebKit also ellipsizes long names.
  function scopeCaption(select) {
    if (!select?.parentElement?.classList.contains("search-scope-control")) return;
    const option = select.selectedOptions[0];
    let caption = select.nextElementSibling;
    if (!caption) {
      caption = document.createElement("span");
      caption.setAttribute("aria-hidden", "true");
      select.after(caption);
    }
    select.title = option?.dataset.name || option?.text || "";
    caption.textContent = select.title;
    const allLabel = document.getElementById("search-modal")?.dataset.allLabel;
    if (option?.value === "" && allLabel) {
      const short = document.createElement("span");
      short.className = "search-scope-short";
      short.textContent = allLabel;
      caption.append(short);
    }
  }

  function setupSearchModal() {
    var els = searchModalElements();
    if (!els.modal || !els.input || !els.results) return;
    if (els.modal.dataset.furaSearchModalBound) return;
    els.modal.dataset.furaSearchModalBound = "1";

    // Keep an early Enter local to the current query and the current dialog.
    // Switching scope, editing, blurring or cancelling invalidates the intent.
    var pending;
    function cancelSuggestions() {
      if (!pending) return;
      window.clearTimeout(pending.timer);
      pending.controller.abort();
      pending = null;
    }
    els.input.addEventListener("blur", function () {
      if (pending) pending.openFirst = false;
    });

    els.modal.addEventListener("click", function (event) {
      if (event.target === els.modal || event.target.closest("[data-close-modal], a[href]")) {
        closeSearchModal(!!event.target.closest("a[href]"));
      }
    });

    els.modal.addEventListener("cancel", function (event) {
      event.preventDefault();
      closeSearchModal();
    });

    els.modal.addEventListener("close", function () {
      // Native close events are queued. A newer dialog or a newly focused
      // link already owns keyboard input when the event finally arrives.
      if (els.modal.open) return;
      window.visualViewport?.removeEventListener("resize", sizeForKeyboard);
      closePreview();
      ++searchRequest;
      cancelSuggestions();
      document.body.classList.remove("search-modal-open");
      searchModalActiveIndex = -1;
      var restore = searchReturnFocus;
      searchReturnFocus = null;
      if (document.activeElement === document.body && restore && document.contains(restore)) {
        restore.focus({preventScroll:true});
      }
    });

    els.input.addEventListener("keydown", function (event) {
      if (event.isComposing || event.defaultPrevented) return;
      if (event.key === "Enter" && pending && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        pending.openFirst = true;
        if (pending.timer != null) {
          window.clearTimeout(pending.timer);
          pending.run();
        }
        return;
      }
      var links = searchModalResultLinks(els.results);
      if (!links.length) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") closePreview();
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setSearchModalActiveIndex((searchModalActiveIndex + 1) % links.length);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        setSearchModalActiveIndex(searchModalActiveIndex <= 0 ? links.length - 1 : searchModalActiveIndex - 1);
      } else if (event.key === "Enter" && searchModalActiveIndex >= 0 && links[searchModalActiveIndex]) {
        event.preventDefault();
        var target = links[searchModalActiveIndex];
        if (target.href && (event.metaKey || event.ctrlKey)) window.open(target.href, "_blank", "noopener");
        else target.click();
      }
    });

    var empty = els.modal.querySelector("#search-modal-empty");
    var shortcutsList = empty?.querySelector("[data-search-shortcuts]");
    if (empty && !shortcutsList && empty.querySelector(".search-modal__empty-hint")) {
      shortcutsList = document.createElement("div");
      shortcutsList.className = "docs-section-shortcuts";
      shortcutsList.dataset.searchShortcuts = "";
      empty.prepend(shortcutsList);
    }
    // Resolve the current outline on each open, including after a boosted page change.
    function outline() {
      var studio = document.getElementById("author-studio-workspace");
      if (studio) {
        // The live outline knows draft positions, even in section-only editing.
        var select = studio.querySelector("[data-studio-outline]");
        if (!select || select.disabled) return [];
        return Array.from(select.options).slice(1).map(option => ({
          label: option.textContent,
          jump: function () {
            if (!option.isConnected) return;
            select.value = option.value;
            select.dispatchEvent(new Event("change", {bubbles:true}));
          },
        }));
      }
      return Array.from(document.querySelectorAll('[data-reader-guide] a.toc-link[href^="#"]'))
        .filter(item => !item.closest(".toc-item")?.matches(".toc-level-1"))
        .map(item => ({
          label: (item.querySelector(".chirp-theme-doc-toc__label") || item).textContent.trim(),
          href: item.getAttribute("href"),
        })).filter(item => item.label);
    }
    function setQuery(value) {
      els.input.value = value;
      els.input.dispatchEvent(new Event("input"));
      els.input.focus({preventScroll:true});
    }

    function localOption(label, run, icon, keepOpen = false) {
      var option = document.createElement("button");
      option.type = "button";
      option.className = "search-modal__result-link";
      option.setAttribute("role", "option");
      option.tabIndex = -1;
      if (icon) {
        var symbol = icon.cloneNode(true);
        symbol.setAttribute("aria-hidden", "true");
        option.append(symbol);
      } else {
        option.dataset.heading = "";
      }
      option.append(label);
      option.addEventListener("click", function () {
        if (!keepOpen) closeSearchModal();
        run();
      });
      els.results.append(option);
    }

    var commands = els.modal.querySelector("[data-search-commands]");
    var listLabel = els.results.getAttribute("aria-label");
    commands?.addEventListener("click", function () {
      var query = els.input.value.trimStart();
      setQuery(query.startsWith(">") ? query.slice(1).trimStart() : "> " + query);
    });

    // Resolve against this page on every query. Reuse the controls rendered
    // by the host, never infer author permissions or construct author URLs.
    function showCommands(query) {
      var labels = commands.dataset;
      var terms = query.slice(1).trim().toLowerCase().split(/\s+/);
      function matches(label, aliases) {
        // Match word prefixes so "review" never activates "preview".
        var words = (label + " " + aliases).toLowerCase().split(/\s+/);
        return terms.every(term => words.some(word => word.startsWith(term)));
      }
      function action(control, label, aliases) {
        if (!control || control.closest("[hidden]") || control.matches(":disabled")) return;
        label = label || control.getAttribute("aria-label");
        if (!label || !matches(label, aliases)) return;
        localOption(label, function () {
          if (!control.isConnected || control.matches(":disabled") || control.closest("[hidden]")) return;
          if (control.matches("summary")) control.focus({preventScroll:true});
          control.click();
        }, control.querySelector("svg"));
      }
      var studio = document.getElementById("author-studio-workspace");
      var pages = document.getElementById("author-dashboard");
      if (studio) {
        // Stay in the draft. Review opens a menu, never an apply or publish button.
        var bar = studio.querySelector(".fura-writing-bar");
        var view = studio.dataset.view === "preview" ? "write" : "preview";
        if (view === "preview") action(bar?.querySelector('[data-visual-action="insert"]'), null, "block component");
        action(bar?.querySelector('[data-studio-view="' + view + '"]'), null, "view");
        action(bar?.querySelector(".fura-review:not([open]) > summary"), null, "changes save file");
      } else if (pages) {
        action(pages.querySelector(".fura-new-page:not([open]) > summary"), null, "create");
        action(pages.querySelector('a[href="#workspace-health"]'), null, "diagnostics");
      } else {
        var author = document.querySelector("#fura-author-chrome .fura-author-chrome__read-actions");
        action(author?.querySelector("a[data-edit-page]"), null, "studio");
        action(author?.querySelector('a[href$="/_author/dashboard"]'), null, "manage library");
        action(document.querySelector('[data-chirp-page-actions] [data-action="copy-url"]'), labels.copy, "url");
        action(document.querySelector("[data-reader-focus]"), null, "focus");
        const active = currentSection();
        if (active) action(document.querySelector('#toc-panel [data-bookmark="' + active + '"]'), null, "save bookmark");
      }
      action((studio || pages)?.querySelector("[data-open-recovery]"), null, "restore");
      if (matches(labels.jump, "outline #") && outline().length) {
        localOption(labels.jump, () => setQuery("# "), null, true);
      }
      var theme = document.querySelector("[data-fura-theme-switch]");
      if (theme) {
        action(theme, theme.getAttribute("aria-checked") === "true" ? labels.light : labels.dark, "theme appearance");
      } else {
        var mode = document.documentElement.dataset.theme;
        var dark = mode === "dark" || mode === "oled" ||
          ((!mode || mode === "system") && matchMedia("(prefers-color-scheme: dark)").matches);
        var appearance = dark ? "light" : "dark";
        action(document.querySelector('.theme-dropdown__menu--popover [data-appearance="' + appearance + '"]'),
          labels[appearance], "theme appearance");
      }
      if (status) status.textContent = els.results.children.length ? "" : labels.empty;
      setSearchModalActiveIndex(0);
    }

    function pageShortcuts() {
      if (!shortcutsList || scopes) return;
      shortcutsList.querySelector("[data-current-outline]")?.remove();
      var items = outline();
      if (!items.length || items[0].jump) return;
      var group = document.createElement("div");
      group.dataset.currentOutline = "";
      var heading = document.createElement("span");
      heading.textContent = document.querySelector("[data-reader-guide]").dataset.outlineLabel || "On this page";
      group.append(heading);
      if (items.length > 5) {
        var browse = document.createElement("button");
        browse.type = "button";
        browse.textContent = "Find a heading (" + items.length + ")";
        browse.addEventListener("click", function () {
          setQuery("# ");
        });
        heading.append(browse);
      }
      items.slice(0, 5).forEach(function (item) {
        var link = document.createElement("a");
        link.href = item.href;
        link.textContent = item.label;
        group.append(link);
      });
      shortcutsList.append(group);
    }

    function findHeading(query) {
      var terms = query.slice(1).toLowerCase().trim().split(/\s+/);
      var items = outline();
      if (!items.length && !document.getElementById("author-studio-workspace")) return false;
      items.forEach(function (item) {
        if (!terms.every(term => item.label.toLowerCase().includes(term))) return;
        if (item.jump) return localOption(item.label, item.jump);
        var link = document.createElement("a");
        link.href = item.href;
        link.className = "search-modal__result-link";
        link.setAttribute("role", "option");
        link.textContent = item.label;
        els.results.append(link);
      });
      if (status) status.textContent = els.results.children.length ? "" : "No matching headings on this page.";
      setSearchModalActiveIndex(0);
      return true;
    }

    if (shortcutsList) els.modal.addEventListener("keydown", function (event) {
      if (empty.hidden || event.isComposing || !["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
      var sideways = event.key === "ArrowLeft" || event.key === "ArrowRight";
      if (sideways && event.target === els.input) return;
      var shortcuts = Array.from(shortcutsList.querySelectorAll("a:not([hidden]), [data-reading] summary"))
        .filter(item => item.getClientRects().length);
      var current = shortcuts.indexOf(event.target);
      if (!shortcuts.length || (current < 0 && event.target !== els.input)) return;
      event.preventDefault();
      var step = 1;
      // Use the rendered grid, leaving text editing and single-column lists alone.
      if (!sideways && current >= 0 && shortcuts[current].parentElement === shortcutsList &&
          shortcuts.length > 1 && shortcuts[1].offsetTop === shortcuts[0].offsetTop) {
        step = 2;
      }
      var next = current + (["ArrowDown", "ArrowRight"].includes(event.key) ? step : -step);
      if (next < 0 && step > 1) next = -1;
      if (next < -1) next = shortcuts.length - 1;
      (shortcuts[next] || els.input).focus();
    });
    // Keep a native picker outside the listbox. Its compact caption omits
    // counts, while the opened menu includes the full section names.
    var sectionControl = document.createElement("span");
    sectionControl.className = "search-scope-control";
    sectionControl.hidden = true;
    var sectionPicker = document.createElement("select");
    sectionPicker.className = "search-suggestion-filters";
    sectionPicker.setAttribute("aria-label", document.body.dataset.furaLabelFilterSuggestions || "Filter suggestions by section");
    sectionPicker.setAttribute("aria-controls", els.results.id);
    sectionControl.append(sectionPicker);
    els.input.after(sectionControl);
    els.input.closest(".search-modal__input-wrapper")?.addEventListener("click", event => {
      if (!sectionControl.contains(event.target)) els.input.focus({preventScroll:true});
    });
    function showScope() {
      const option = sectionPicker.selectedOptions[0];
      sectionControl.hidden = !option || els.modal.hasAttribute("data-local-search");
      scopeCaption(sectionPicker);
    }
    function groupSuggestions() {
      const links = searchModalResultLinks(els.results);
      const groups = new Map();
      links.forEach(function (link) {
        const key = link.dataset.searchSection;
        if (key) groups.set(key, (groups.get(key) || 0) + 1);
        const label = link.querySelector(".search-modal__result-badge")?.textContent.trim();
        // Use the label only for the visible breadcrumb. The filter uses
        // the original section key, even for translated or omitted badges.
        if (link.matches(".search-answer")) return;
        var path = new URL(link.href, location.href).pathname.split("/").filter(Boolean);
        var section = label?.split(" · ")[0].toLowerCase();
        var index = path.findIndex(part => part.replace(/[-_]/g, " ").toLowerCase() === section);
        var trail = path.slice(index + 1, -1);
        var badge = link.querySelector(".search-modal__result-badge");
        if (badge && index >= 0 && trail.length && !link.querySelector(".fura-verb, .fura-suggestion-path")) {
          var parent = document.createElement("span");
          parent.className = "fura-suggestion-path";
          parent.textContent = trail.slice(-2).join(" › ").replace(/[-_]/g, " ");
          badge.after(parent);
        }
      });
      // A scoped response has only one section. Keep the menu that led
      // here, even when there are no hits, so the reader can switch back.
      if (scopes || sectionPicker.value) return;
      sectionPicker.replaceChildren();
      if (groups.size > 1) {
        const add = (key, name, count) => {
          const option = new Option(name + " (" + count + ")", key);
          option.dataset.name = name;
          sectionPicker.add(option);
        };
        add("", els.modal.dataset.allSections || "All sections", links.length);
        groups.forEach((count, key) => {
          add(key, key === "api" ? "API" : key.replace(/[-_]/g, " "), count);
        });
      }
      showScope();
    }
    var status = els.modal.querySelector(".search-modal__status");
    var full = els.modal.querySelector("[data-search-all]");
    var fullLabel = full?.textContent;
    function sizeForKeyboard() {
      var viewport = window.visualViewport;
      if (viewport && els.modal.open) {
        els.modal.style.setProperty("--visible-height", viewport.height + "px");
      }
    }
    var scopes = els.modal.querySelector(".search-scopes");
    var allScope = scopes?.dataset.searchAllScope || "All";
    var catalogScope = scopes?.dataset.searchCatalogScope || "Docs";
    var scope = allScope;
    function storyLinks(query) {
      var fragment = document.createDocumentFragment();
      document.querySelectorAll("[data-search-groups] details").forEach(function (menu) {
        var group = menu.querySelector("summary")?.textContent.trim();
        if (!group) return;
        if (scope !== allScope && scope !== group) return;
        menu.querySelectorAll("a[href]").forEach(function (item) {
          var title = (item.querySelector("strong") || item).textContent.trim();
          var detail = item.querySelector("small")?.textContent || "";
          if (query && !(title + " " + detail).toLowerCase().includes(query.toLowerCase())) return;
          var link = document.createElement("a");
          link.href = item.href;
          var badge = document.createElement("small");
          badge.textContent = group;
          var name = document.createElement("strong");
          name.textContent = title;
          var description = document.createElement("span");
          description.textContent = detail;
          link.append(badge, name, description);
          link.dataset.story = group;
          if (query) {
            link.className = "search-modal__result-link";
            link.setAttribute("role", "option");
          }
          fragment.append(link);
        });
      });
      return fragment;
    }
    if (scopes) {
      if (scopes.dataset.searchPlaceholder) els.input.placeholder = scopes.dataset.searchPlaceholder;
      const choices = Array.from(scopes.querySelectorAll("[data-search-scope]"));
      // A custom partial may supply only shortcuts. Preserve those buttons
      // unless there is an explicit option to return to the whole catalog.
      if (choices.some(button => button.dataset.searchScope === allScope)) {
        for (const button of choices) {
          sectionPicker.add(new Option(button.textContent.trim(), button.dataset.searchScope));
        }
        sectionPicker.value = scope;
        sectionPicker.setAttribute("aria-label", scopes.getAttribute("aria-label") || "Search scope");
        scopes.remove();
        showScope();
      }
      scopes.addEventListener("click", function (event) {
        var button = event.target.closest("[data-search-scope]");
        if (!button) return;
        scope = button.dataset.searchScope;
        scopes.querySelectorAll("button").forEach(function (el) {
          el.setAttribute("aria-pressed", String(el === button));
        });
        els.input.dispatchEvent(new Event("input"));
        els.input.focus();
      });
    }
    sectionPicker.addEventListener("change", function () {
      if (scopes) scope = sectionPicker.value;
      // Counts describe the original, unfiltered suggestion set only.
      for (const option of sectionPicker.options) {
        if (option.dataset.name) option.text = option.dataset.name;
      }
      els.input.dispatchEvent(new Event("input"));
      if (matchMedia("(pointer: coarse)").matches) els.input.focus({preventScroll:true});
    });
    var searchPath = window.FURA_STATIC ? window.FURA_STATIC.basePath + "/search/" : full && full.getAttribute("href");
    els.input.addEventListener("input", function () {
      if (els.modal.open) window.visualViewport?.addEventListener("resize", sizeForKeyboard);
      sizeForKeyboard();
      var query = els.input.value.trim();
      els.modal.querySelector(".search-answer-gap")?.remove();
      closePreview();
      var request = ++searchRequest;
      cancelSuggestions();
      els.results.replaceChildren();
      setSearchModalActiveIndex(-1);
      if (empty) empty.hidden = Boolean(query);
      var commandMode = !!commands && query.startsWith(">");
      var headingMode = /^#\s/.test(els.input.value) && findHeading(query);
      commands?.setAttribute("aria-pressed", String(commandMode));
      var label = headingMode ? commands?.dataset.jump : listLabel;
      els.results.setAttribute("aria-label", commandMode ? commands.getAttribute("aria-label") : label || listLabel);
      els.modal.toggleAttribute("data-local-search", commandMode || headingMode);
      if (!scopes && (!query || commandMode || headingMode)) sectionPicker.replaceChildren();
      showScope();
      if (commandMode) return showCommands(query);
      if (headingMode) return;
      const params = new URLSearchParams(location.search);
      const edition = params.get("edition") || params.get("channel") || els.modal.dataset.searchEdition;
      const section = scopes ? "" : sectionPicker.value;
      const suffix = (edition && edition !== "latest" ? "&channel=" + encodeURIComponent(edition) : "") +
        (section ? "&section=" + encodeURIComponent(section) : "");
      if (full) {
        full.href = searchPath + (query ? "?q=" + encodeURIComponent(query) + suffix : "");
        full.textContent = query ? full.dataset.resultsLabel || "View all results" : fullLabel;
      }
      if (status) status.textContent = query ? status.dataset.loading || "Searching…" : "";
      shortcutsList?.querySelectorAll("[data-reading]").forEach(link => link.remove());
      shortcutsList?.querySelectorAll("[data-replaced]").forEach(link => {
        link.hidden = false;
        delete link.dataset.replaced;
      });
      if (scopes) {
        shortcutsList?.querySelectorAll("[data-story]").forEach(function (link) { link.remove(); });
        shortcutsList?.querySelectorAll("a").forEach(function (link) {
          link.hidden = scope !== catalogScope && scope !== allScope;
        });
        if (!query) shortcutsList?.append(storyLinks(""));
        if (query && scope !== catalogScope && scope !== allScope) {
          els.results.append(storyLinks(query));
          if (status) status.textContent = els.results.children.length ? "" : "No matches in this section.";
          setSearchModalActiveIndex(0);
          return;
        }
      }
      if (!query) {
        pageShortcuts();
        if (scope === allScope) recentPages(shortcutsList, els.modal.dataset.recentLabel);
        const hint = empty?.querySelector(".search-modal__empty-hint");
        if (hint) hint.hidden = !!shortcutsList?.childElementCount;
        return;
      }
      var job = pending = {controller:new AbortController(), openFirst:false, run:load};
      job.timer = window.setTimeout(load, window.FURA_STATIC ? 50 : 110);
      async function load() {
        job.timer = null;
        try {
          var content;
          if (window.FURA_STATIC) {
            content = await window.FuraStaticSearch.suggest(query, edition, section);
          } else {
            var response = await fetch("/search/suggest?q=" + encodeURIComponent(query) + suffix, {
              headers: { "HX-Request": "true" }, signal: job.controller.signal,
            });
            if (!response.ok) throw new Error("Search unavailable");
            content = await response.text();
          }
          if (request !== searchRequest || !els.modal.open) return;
          if (typeof content === "string") els.results.innerHTML = content;
          else els.results.replaceChildren(content);
          // The gap action is not a listbox option. Keep it out of arrow navigation.
          const gap = els.results.querySelector(".search-answer-gap");
          if (gap) {
            const row = gap.closest("li");
            els.results.before(gap);
            row?.remove();
          }
          if (scopes) {
            var stories = storyLinks(query);
            var urls = new Set(Array.from(document.querySelectorAll("[data-search-groups] details a"), function (a) {return a.pathname;}));
            searchModalResultLinks(els.results).forEach(function (link) {
              if (urls.has(link.pathname) && (scope === catalogScope ||
                  Array.from(stories.children).some(function (item) {return item.pathname === link.pathname;}))) {
                (link.closest("li") || link).remove();
              }
            });
            if (!searchModalResultLinks(els.results).length) els.results.replaceChildren();
            if (scope === allScope) els.results.append(stories);
          }
          markOperations(els.results);
          groupSuggestions();
          enablePreviews(els.results);
          // A listbox contains options only. Announce an empty response once.
          var hasMatches = searchModalResultLinks(els.results).length > 0;
          if (!hasMatches) els.results.replaceChildren();
          if (status) status.textContent = hasMatches || gap ? "" : status.dataset.empty || "No matches. Try a different keyword.";
          setSearchModalActiveIndex(0);
          if (job.openFirst && document.activeElement === els.input) {
            searchModalResultLinks(els.results)[0]?.click();
          }
        } catch (error) {
          if (request === searchRequest && status) {
            status.textContent = status.dataset.error || "Couldn’t load results. Check your connection and try again.";
          }
        } finally {
          if (pending === job) pending = null;
        }
      }
    });
  }

  if (!document.body.dataset.furaSearchUiBound) {
    document.body.dataset.furaSearchUiBound = "1";

    document.addEventListener("keydown", function (event) {
      if (event.defaultPrevented || event.isComposing) return;
      if (event.key === "Escape" && preview?.panel.isConnected) {
        event.preventDefault();
        const {button, panel} = preview;
        if (button.closest("#search-modal")) {
          searchModalElements().input?.focus({preventScroll:true});
        } else if (panel.contains(event.target)) {
          button.focus({preventScroll:true});
        }
        closePreview();
        return;
      }
      if (event.altKey && !event.metaKey && !event.ctrlKey && event.code === "KeyP") {
        const link = event.target.id === "search-modal-input"
          ? document.querySelector("#search-modal .is-active") : event.target;
        const button = link?.closest(".search-modal__result, .search-product-card, .search-page__result-item")
          ?.querySelector("[data-search-preview]");
        if (button) {
          event.preventDefault();
          button.click();
          return;
        }
      }
      if (!event.altKey && !event.ctrlKey && !event.metaKey &&
          (event.key === "ArrowUp" || event.key === "ArrowDown")) {
        var pageInput = document.getElementById("search-page-input");
        var pageLinks = Array.from(document.querySelectorAll(".search-page__result-link, .search-product-card__title a"));
        var cursor = pageLinks.indexOf(event.target);
        if (pageLinks.length && (event.target === pageInput || cursor !== -1)) {
          event.preventDefault();
          var next = cursor + (event.key === "ArrowUp" ? -1 : 1);
          if (next < -1) next = pageLinks.length - 1;
          (pageLinks[next] || pageInput)?.focus();
          return;
        }
      }
      var modal = searchModalElements().modal;
      if (!modal && !document.getElementById("search-page-input")) return;
      var modalOpen = !!(modal && (modal.open || modal.hasAttribute("open")));
      if (event.key === "Escape" && modalOpen) {
        event.preventDefault();
        closeSearchModal();
        return;
      }
      if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === "k") {
        // Local navigation filters can hand off to global search. Leave the
        // same chord available to editors for inserting links.
        if (!modalOpen && isTypingTarget(event.target) &&
            !event.target.matches("#search-page-input, input[data-tree-filter]")) return;
        event.preventDefault();
        if (modalOpen) {
          var input = searchModalElements().input;
          if (input) {
            input.focus();
            input.select();
          }
          return;
        }
        openSearchUi();
        return;
      }
      if (
        event.key === "/" &&
        !event.repeat &&
        !event.metaKey &&
        !event.ctrlKey &&
        !event.altKey &&
        !event.isComposing &&
        !modalOpen &&
        !isTypingTarget(event.target)
      ) {
        event.preventDefault();
        openSearchUi();
      }
    });

    document.addEventListener("click", function (event) {
      var trigger = event.target.closest("[data-fura-search], .nav-search-trigger");
      if (!trigger || !searchModalElements().modal) return;
      event.preventDefault();
      openSearchUi(trigger);
    });
  }

  function setupSearchPageSync(swapped) {
    if (window.FURA_STATIC) return;
    var panel = document.getElementById("search-results-panel");
    var sectionSelect = document.getElementById("search-page-section");
    if (!panel || (!swapped && panel.dataset.furaSearchSyncBound)) return;
    panel.dataset.furaSearchSyncBound = "1";
    markOperations(panel);

    var params = new URLSearchParams(window.location.search);
    var query = params.get("q") || "";
    var section = params.get("section") || "";
    var globalSearch = params.get("global") === "1";
    var input = document.getElementById("search-page-input");
    var globalToggle = document.getElementById("search-page-global");
    if (input && input.value !== query) {
      input.value = query;
    }
    // Facet links replace the results and rails, but the form stays mounted.
    // Keep the next keystroke inside the selected source, topic and edition.
    if (input?.form) {
      var form = input.form;
      ["mount", "tag", "channel", "edition", "scope", "lang"].forEach(function (name) {
        var value = params.get(name);
        var field = form.querySelector('input[type="hidden"][name="' + name + '"]');
        if (!value) {
          field?.remove();
          return;
        }
        if (!field) {
          field = document.createElement("input");
          field.type = "hidden";
          field.name = name;
          form.append(field);
        }
        field.value = value;
      });
    }
    if (sectionSelect && sectionSelect.value !== section) {
      sectionSelect.value = section;
    }
    if (globalToggle) {
      globalToggle.disabled = !query;
      globalToggle.checked = globalSearch && Boolean(query);
    }
  }

  // Keep keyboard entry in the field when the clear link disappears.
  document.addEventListener("click", function (event) {
    if (event.target.closest(".search-workspace__clear") && !event.metaKey && !event.ctrlKey) {
      document.getElementById("search-page-input")?.focus({preventScroll:true});
    }
  });

  // Choosing a specific section re-applies filters, just like a rail click.
  document.addEventListener("change", function (event) {
    if (event.target.id !== "search-page-section") return;
    scopeCaption(event.target);
    var toggle = document.getElementById("search-page-global");
    if (toggle) toggle.checked = false;
    if (matchMedia("(pointer: coarse)").matches) {
      document.getElementById("search-page-input")?.focus({preventScroll:true});
    }
  }, true);

  // The previous query's links are still visible during the input delay.
  // The live search response replaces the entire panel, including inert.
  document.addEventListener("input", function (event) {
    if (event.target.id !== "search-page-input") return;
    closePreview();
    if (window.FURA_STATIC) return;
    var panel = document.getElementById("search-results-panel");
    var current = new URLSearchParams(location.search).get("q") || "";
    if (panel) panel.inert = event.target.value.trim() !== current.trim();
  });

  function syncSearchAfterSwap(event) {
    var panel = document.getElementById("search-results-panel");
    if (panel && (event.target === panel || event.detail?.target === panel)) {
      setupSearchPageSync(true);
      scopeCaption(document.getElementById("search-page-section"));
    }
  }

  function syncSearch() {
    updateBookmarks();
    followSection();
    setupSearchModal();
    setupSearchPageSync();
    scopeCaption(document.getElementById("search-page-section"));
    const results = document.getElementById("search-results-panel");
    if (results) enablePreviews(results);
    if (preview && !preview.panel.isConnected) closePreview();
  }

  document.body.addEventListener("htmx:after:swap", syncSearchAfterSwap);
  document.body.addEventListener("htmx:after:settle", syncSearch);
  syncSearch();
})();
