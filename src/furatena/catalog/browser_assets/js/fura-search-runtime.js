(function () {
  var searchRequest = 0;
  var searchModalActiveIndex = -1;
  var searchModalSuggestTimer = null;
  var searchReturnFocus = null;

  function searchModalElements() {
    return {
      modal: document.getElementById("search-modal"),
      input: document.getElementById("search-modal-input"),
      results: document.getElementById("search-modal-results-list"),
    };
  }

  function searchModalResultLinks(results) {
    if (!results) return [];
    return Array.prototype.slice.call(results.querySelectorAll(".search-modal__result-link"));
  }

  function setSearchModalActiveIndex(index) {
    var els = searchModalElements();
    if (!els.input || !els.results) return;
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

  function isTypingTarget(target) {
    if (!target || typeof target.closest !== "function") return false;
    return !!target.closest("input, textarea, select, [contenteditable='true'], [contenteditable='']");
  }

  function closeSearchModal() {
    var modal = searchModalElements().modal;
    if (!modal) return;
    if (modal.open && typeof modal.close === "function") {
      modal.close();
      return;
    }
    modal.removeAttribute("open");
    document.body.classList.remove("search-modal-open");
    searchModalActiveIndex = -1;
    var restore = searchReturnFocus;
    searchReturnFocus = null;
    if (restore && restore !== document.body && typeof restore.focus === "function" && document.contains(restore)) {
      restore.focus();
    }
  }

  function openSearchModal() {
    var els = searchModalElements();
    if (!els.modal || !els.input || !els.results) return;
    if (!els.modal.open && document.activeElement && document.activeElement !== document.body) {
      searchReturnFocus = document.activeElement;
    }
    if (typeof els.modal.showModal === "function" && !els.modal.open) {
      els.modal.showModal();
    } else if (!els.modal.open) {
      els.modal.setAttribute("open", "");
    }
    document.body.classList.add("search-modal-open");
    els.input.value = "";
    els.input.dispatchEvent(new Event("input"));
    els.input.focus();
  }

  function focusPageSearch() {
    var pageInput = document.getElementById("search-page-input");
    if (!pageInput) return false;
    pageInput.focus();
    pageInput.select();
    return true;
  }

  function openSearchUi() {
    var sidebarToggle = document.querySelector('.docs-sidebar-toggle[aria-expanded="true"]');
    if (sidebarToggle) sidebarToggle.click();
    var siteToggle = document.querySelector('.chirp-theme-shell__mobile-toggle[aria-expanded="true"]');
    if (siteToggle) siteToggle.click();
    if (focusPageSearch()) return;
    openSearchModal();
  }

  function setupSearchModal() {
    var els = searchModalElements();
    if (!els.modal || !els.input || !els.results) return;
    if (els.modal.dataset.furaSearchModalBound) return;
    els.modal.dataset.furaSearchModalBound = "1";

    els.modal.addEventListener("click", function (event) {
      if (event.target === els.modal || event.target.closest("[data-close-modal], a[href]")) {
        closeSearchModal();
      }
    });

    els.modal.addEventListener("close", function () {
      // Native close events are queued. A newer dialog or a newly focused
      // link already owns keyboard input when the event finally arrives.
      if (els.modal.open) return;
      window.visualViewport?.removeEventListener("resize", sizeForKeyboard);
      ++searchRequest;
      window.clearTimeout(searchModalSuggestTimer);
      document.body.classList.remove("search-modal-open");
      searchModalActiveIndex = -1;
      var restore = searchReturnFocus;
      searchReturnFocus = null;
      if (document.activeElement === document.body && restore && document.contains(restore)) {
        restore.focus();
      }
    });

    els.input.addEventListener("keydown", function (event) {
      var links = searchModalResultLinks(els.results);
      if (event.isComposing || !links.length) return;
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setSearchModalActiveIndex(searchModalActiveIndex + 1);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        setSearchModalActiveIndex(searchModalActiveIndex <= 0 ? links.length - 1 : searchModalActiveIndex - 1);
      } else if (event.key === "Enter" && searchModalActiveIndex >= 0 && links[searchModalActiveIndex]) {
        event.preventDefault();
        links[searchModalActiveIndex].click();
      }
    });

    var empty = els.modal.querySelector("#search-modal-empty");
    var shortcutsList = empty?.querySelector("[data-search-shortcuts]");
    if (shortcutsList) els.modal.addEventListener("keydown", function (event) {
      if (empty.hidden || event.isComposing || !["ArrowDown", "ArrowUp"].includes(event.key)) return;
      var shortcuts = Array.from(shortcutsList.querySelectorAll("a:not([hidden])"));
      var current = shortcuts.indexOf(event.target);
      if (!shortcuts.length || (current < 0 && event.target !== els.input)) return;
      event.preventDefault();
      var next = current + (event.key === "ArrowDown" ? 1 : -1);
      if (next < -1) next = shortcuts.length - 1;
      (shortcuts[next] || els.input).focus();
    });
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
    var searchPath = window.FURA_STATIC ? window.FURA_STATIC.basePath + "/search/" : full && full.getAttribute("href");
    els.input.addEventListener("input", function () {
      if (els.modal.open) window.visualViewport?.addEventListener("resize", sizeForKeyboard);
      sizeForKeyboard();
      var query = els.input.value.trim();
      var request = ++searchRequest;
      window.clearTimeout(searchModalSuggestTimer);
      els.results.replaceChildren();
      setSearchModalActiveIndex(-1);
      if (empty) empty.hidden = Boolean(query);
      if (full) {
        full.href = searchPath + (query ? "?q=" + encodeURIComponent(query) : "");
        full.textContent = query ? full.dataset.resultsLabel || "View all results" : fullLabel;
      }
      if (status) status.textContent = query ? status.dataset.loading || "Searching…" : "";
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
      if (!query) return;
      searchModalSuggestTimer = window.setTimeout(async function () {
        try {
          var content;
          if (window.FURA_STATIC) {
            content = await window.FuraStaticSearch.suggest(query);
          } else {
            var response = await fetch("/search/suggest?q=" + encodeURIComponent(query), {
              headers: { "HX-Request": "true" },
            });
            if (!response.ok) throw new Error("Search unavailable");
            content = await response.text();
          }
          if (request !== searchRequest || !els.modal.open) return;
          if (typeof content === "string") els.results.innerHTML = content;
          else els.results.replaceChildren(content);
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
          // A listbox contains options only. Announce an empty response once.
          var hasMatches = searchModalResultLinks(els.results).length > 0;
          if (!hasMatches) els.results.replaceChildren();
          if (status) status.textContent = hasMatches ? "" : status.dataset.empty || "No matches. Try a different keyword.";
          setSearchModalActiveIndex(0);
        } catch (error) {
          if (request === searchRequest && status) {
            status.textContent = status.dataset.error || "Couldn’t load results. Check your connection and try again.";
          }
        }
      }, 180);
    });
  }

  if (!document.body.dataset.furaSearchUiBound) {
    document.body.dataset.furaSearchUiBound = "1";

    document.addEventListener("keydown", function (event) {
      var modal = searchModalElements().modal;
      if (!modal && !document.getElementById("search-page-input")) return;
      var modalOpen = !!(modal && (modal.open || modal.hasAttribute("open")));
      if (event.key === "Escape" && modalOpen) {
        event.preventDefault();
        closeSearchModal();
        return;
      }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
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
      openSearchUi();
    });
  }

  function setupSearchPageSync(swapped) {
    if (window.FURA_STATIC) return;
    var panel = document.getElementById("search-results-panel");
    var sectionSelect = document.getElementById("search-page-section");
    if (!panel || (!swapped && panel.dataset.furaSearchSyncBound)) return;
    panel.dataset.furaSearchSyncBound = "1";

    var params = new URLSearchParams(window.location.search);
    var query = params.get("q") || "";
    var section = params.get("section") || "";
    var globalSearch = params.get("global") === "1";
    var input = document.getElementById("search-page-input");
    var globalToggle = document.getElementById("search-page-global");
    if (input && input.value !== query) {
      input.value = query;
    }
    if (sectionSelect && sectionSelect.value !== section) {
      sectionSelect.value = section;
    }
    if (globalToggle) {
      globalToggle.disabled = !query;
      globalToggle.checked = globalSearch && Boolean(query);
    }
  }

  // The previous query's links are still visible during the input delay.
  // The live search response replaces the entire panel, including inert.
  document.addEventListener("input", function (event) {
    if (window.FURA_STATIC || event.target.id !== "search-page-input") return;
    var panel = document.getElementById("search-results-panel");
    var current = new URLSearchParams(location.search).get("q") || "";
    if (panel) panel.inert = event.target.value.trim() !== current.trim();
  });

  function syncSearchAfterSwap(event) {
    var panel = document.getElementById("search-results-panel");
    if (panel && (event.target === panel || event.detail?.target === panel)) {
      setupSearchPageSync(true);
    }
  }

  function syncSearch() {
    setupSearchModal();
    setupSearchPageSync();
  }

  document.body.addEventListener("htmx:after:swap", syncSearchAfterSwap);
  document.body.addEventListener("htmx:after:settle", syncSearch);
  syncSearch();
})();
