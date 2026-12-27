(function () {
  var searchRequest = 0;
  var searchModalActiveIndex = -1;
  var searchReturnFocus = null;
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
  document.addEventListener("fura:search-results", function (event) { markOperations(event.target); });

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
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setSearchModalActiveIndex((searchModalActiveIndex + 1) % links.length);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        setSearchModalActiveIndex(searchModalActiveIndex <= 0 ? links.length - 1 : searchModalActiveIndex - 1);
      } else if (event.key === "Enter" && searchModalActiveIndex >= 0 && links[searchModalActiveIndex]) {
        event.preventDefault();
        var target = links[searchModalActiveIndex];
        if (event.metaKey || event.ctrlKey) window.open(target.href, "_blank", "noopener");
        else target.click();
      }
    });

    var empty = els.modal.querySelector("#search-modal-empty");
    var shortcutsList = empty?.querySelector("[data-search-shortcuts]");
    // Resolve the current outline on each open, including after a boosted page change.
    function outline() {
      return Array.from(document.querySelectorAll('[data-reader-guide] a.toc-link[href^="#"]'))
        .filter(item => !item.closest(".toc-item")?.matches(".toc-level-1"))
        .map(item => ({
          label: (item.querySelector(".chirp-theme-doc-toc__label") || item).textContent.trim(),
          href: item.getAttribute("href"),
        })).filter(item => item.label);
    }
    function pageShortcuts() {
      if (!shortcutsList || scopes) return;
      shortcutsList.querySelector("[data-current-outline]")?.remove();
      var items = outline();
      if (!items.length) return;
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
          els.input.value = "# ";
          els.input.dispatchEvent(new Event("input"));
          els.input.focus();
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
      if (!items.length) return false;
      items.forEach(function (item) {
        if (!terms.every(term => item.label.toLowerCase().includes(term))) return;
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
      var shortcuts = Array.from(shortcutsList.querySelectorAll("a:not([hidden])"));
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
    // Only filter suggestions already returned by the authorized search surface.
    var filters = document.createElement("div");
    filters.className = "search-suggestion-filters";
    filters.setAttribute("role", "group");
    filters.setAttribute("aria-label", document.body.dataset.furaLabelFilterSuggestions || "Filter suggestions by section");
    filters.hidden = true;
    els.modal.querySelector(".search-modal__header").after(filters);
    function groupSuggestions() {
      var links = searchModalResultLinks(els.results);
      var groups = new Map();
      links.forEach(function (link) {
        var label = link.querySelector(".search-modal__result-badge")?.textContent.trim();
        if (label) groups.set(label, (groups.get(label) || 0) + 1);
        // Keep badges machine-readable for filtering. Disambiguate similar
        // titles with the parent section, never the domain or export prefix.
        var path = new URL(link.href, location.href).pathname.split("/").filter(Boolean);
        var section = label?.split(" · ")[0].toLowerCase();
        var index = path.findIndex(part => part.replace(/[-_]/g, " ").toLowerCase() === section);
        var trail = path.slice(index + 1, -1);
        var badge = link.querySelector(".search-modal__result-badge");
        if (badge && index >= 0 && trail.length && !link.querySelector(".fura-verb, .fura-suggestion-path")) {
          var parent = document.createElement("span");
          parent.className = "fura-suggestion-path";
          parent.textContent = trail.slice(-2).join(" › ").replace(/[-_]/g, " ");
          badge.before(parent);
        }
      });
      if (scopes || groups.size < 2) return;
      filters.hidden = false;
      [[null, links.length], ...groups].forEach(function ([label, count]) {
        var button = document.createElement("button");
        button.type = "button";
        button.textContent = (label || "All") + " " + count;
        button.setAttribute("aria-pressed", String(!label));
        button.addEventListener("click", function () {
          links.forEach(function (link) {
            var section = link.querySelector(".search-modal__result-badge")?.textContent.trim();
            (link.closest("li") || link).hidden = Boolean(label && label !== section);
          });
          Array.from(filters.children).forEach(function (item) {
            item.setAttribute("aria-pressed", String(item === button));
          });
          setSearchModalActiveIndex(0);
          els.input.focus();
        });
        filters.append(button);
      });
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
      cancelSuggestions();
      els.results.replaceChildren();
      filters.replaceChildren();
      filters.hidden = true;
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
      if (!query) {
        pageShortcuts();
        return;
      }
      if (/^#\s/.test(els.input.value) && findHeading(query)) return;
      var job = pending = {controller:new AbortController(), openFirst:false, run:load};
      job.timer = window.setTimeout(load, window.FURA_STATIC ? 50 : 110);
      async function load() {
        job.timer = null;
        try {
          var content;
          if (window.FURA_STATIC) {
            content = await window.FuraStaticSearch.suggest(query);
          } else {
            var response = await fetch("/search/suggest?q=" + encodeURIComponent(query), {
              headers: { "HX-Request": "true" }, signal: job.controller.signal,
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
          markOperations(els.results);
          groupSuggestions();
          // A listbox contains options only. Announce an empty response once.
          var hasMatches = searchModalResultLinks(els.results).length > 0;
          if (!hasMatches) els.results.replaceChildren();
          if (status) status.textContent = hasMatches ? "" : status.dataset.empty || "No matches. Try a different keyword.";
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
      ["mount", "tag", "channel", "scope", "lang"].forEach(function (name) {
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

  // Choosing a specific section re-applies filters, just like a rail click.
  document.addEventListener("change", function (event) {
    if (event.target.id !== "search-page-section") return;
    var toggle = document.getElementById("search-page-global");
    if (toggle) toggle.checked = false;
  }, true);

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
