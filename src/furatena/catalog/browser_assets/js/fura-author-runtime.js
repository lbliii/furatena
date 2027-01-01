(function () {
  'use strict';
  function studioHasDraft(editor) {
    var workspace = editor.closest("#author-studio-workspace");
    // A rejected save re-renders the draft as the new textarea default.
    return editor.value !== editor.defaultValue ||
      !!(workspace && workspace.dataset.authorStudioOk === "false" &&
        !workspace.querySelector("[data-review-ok]"));
  }

  function syncStudioReview() {
    var form = document.getElementById("author-studio-review");
    if (!form) return true;
    var editor = document.getElementById("author-studio-source");
    var button = document.querySelector('button[form="author-studio-review"]');
    var hint = document.getElementById("studio-review-hint");
    var workspace = form.closest("#author-studio-workspace");
    if (!editor || !button || !hint || !workspace) return true;
    // A live refresh can retain the original editor beside a newer review form.
    var sourceRevision = editor.form && editor.form.elements.namedItem("source_revision");
    var reviewRevision = form.elements.namedItem("source_revision");
    var stale = editor.hasAttribute("data-reload-pending") ||
      (sourceRevision && reviewRevision && sourceRevision.value !== reviewRevision.value);
    var dirty = stale || studioHasDraft(editor);
    var saved = workspace.querySelector("[data-author-studio-saved]");
    if (saved && !saved.matches(".fura-save-state")) saved.hidden = dirty;
    button.disabled = dirty;
    var combined = workspace.querySelector("[data-submit-draft]");
    if (combined) {
      combined.hidden = !dirty || stale;
      button.hidden = !combined.hidden;
    }
    var message = dirty ? "Submitting updates the file first." : "Review sends the saved page.";
    if (stale) {
      message = "The page changed. Copy your edits before reloading.";
      const review = form.closest("details");
      if (review) review.open = true;
    }
    if (hint.textContent !== message) hint.textContent = message;
    return !dirty;
  }

  function bindStudioReview() {
    window.FuraStudio?.bind();
    var form = document.getElementById("author-studio-review");
    if (!form) return;
    // Keep edits from racing a review response that replaces the workspace.
    var disable = "hx-disable";
    form.setAttribute(disable, "#author-studio-source, #author-studio-body");
    syncStudioReview();
  }

  document.addEventListener("input", function (event) {
    if (event.target.id === "author-studio-source") syncStudioReview();
  });
  document.addEventListener("submit", function (event) {
    if (event.target.id !== "author-studio-review" || syncStudioReview()) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);
  window.addEventListener("pageshow", bindStudioReview);
  // A development server or the browser can navigate outside the author refresh path.
  window.addEventListener("beforeunload", function (event) {
    var editor = document.getElementById("author-studio-source");
    if (!(editor instanceof HTMLTextAreaElement) || !studioHasDraft(editor) ||
        window.FuraRecovery?.isSaved(editor)) return;
    event.preventDefault();
    event.returnValue = true;
  });

  function setupAuthorReload() {
    bindStudioReview();
    var state = window.__furaDocsAuthorReloadState || {
      reloading: false,
      pollTimer: null,
      eventSource: null,
      eventSourceSlug: "",
      sseOwnershipTimer: null,
    };
    window.__furaDocsAuthorReloadState = state;

    function updateAuthorConnection(connectionState, label, compact) {
      var chrome = document.getElementById("fura-author-chrome");
      if (!chrome) return;
      chrome.setAttribute("data-author-connection", connectionState);
      chrome.querySelectorAll("[data-author-connection-status]").forEach(function (status) {
        var text = status.querySelector(":scope > span:last-child");
        if (!text) return;
        if (status.classList.contains("fura-author-chrome__connection-compact")) {
          status.title = label;
          text.textContent = compact || {connected: "Live updates", connecting: "Connecting", reconnecting: "Reconnecting"}[connectionState] || label;
        } else {
          text.textContent = label;
        }
      });
    }

    function authorViewStorageKey() {
      return "fura-author-view:" + (document.getElementById("fura-author-chrome")?.getAttribute("data-fura-author-slug") || "page");
    }

    function preferredAuthorView() {
      var params = new URLSearchParams(window.location.search);
      if (params.get("author") === "workflow") return "workflow";
      if (window.location.hash === "#fura-author-workflow") return "workflow";
      try {
        return sessionStorage.getItem(authorViewStorageKey()) || "read";
      } catch (error) {
        return "read";
      }
    }

    function setAuthorView(view, options) {
      var chrome = document.getElementById("fura-author-chrome");
      if (!chrome) return;
      var open = view === "workflow";
      var tray = chrome.querySelector(".fura-author-tray");
      var scrim = chrome.querySelector(".fura-author-tray__scrim");
      var openButton = chrome.querySelector("[data-fura-author-open-workflow]");
      chrome.setAttribute("data-fura-author-tray-open", open ? "true" : "false");
      chrome.setAttribute("data-fura-author-view", open ? "workflow" : "read");
      if (tray) {
        tray.setAttribute("aria-hidden", open ? "false" : "true");
        if (open && typeof tray.inert !== "undefined") {
          tray.inert = false;
        } else if (!open && typeof tray.inert !== "undefined") {
          tray.inert = true;
        }
      }
      if (scrim) {
        scrim.hidden = !open || window.matchMedia("(min-width: 72rem)").matches;
        scrim.tabIndex = open ? 0 : -1;
      }
      if (openButton) {
        openButton.setAttribute("aria-expanded", open ? "true" : "false");
      }
      document.body.style.overflow = open && window.matchMedia("(max-width: 71.99rem)").matches ? "hidden" : "";
      try {
        sessionStorage.setItem(authorViewStorageKey(), open ? "workflow" : "read");
      } catch (error) {
        /* ignore */
      }
      if (open && options && options.focusTray) {
        var closeButton = chrome.querySelector(".fura-author-tray [data-fura-author-close-workflow]");
        if (closeButton && typeof closeButton.focus === "function") {
          window.requestAnimationFrame(function () {
            closeButton.focus({ preventScroll: true });
          });
        }
      }
      if (options && options.openFeedback && open) {
        var feedbackDiff = chrome.querySelector(".fura-author-truth__feedback-diff");
        if (feedbackDiff) feedbackDiff.open = true;
        window.requestAnimationFrame(focusAuthorFeedback);
      }
    }

    function setupAuthorViewToggle(forcedView, options) {
      var chrome = document.getElementById("fura-author-chrome");
      if (!chrome || chrome.dataset.furaAuthorViewBound) return;
      chrome.dataset.furaAuthorViewBound = "1";
      chrome.setAttribute("data-fura-author-enhanced", "true");
      chrome.addEventListener("click", function (event) {
        if (event.target.closest("[data-fura-author-open-workflow]")) {
          event.preventDefault();
          setAuthorView("workflow", { focusTray: true });
          return;
        }
        if (event.target.closest("[data-fura-author-close-workflow]")) {
          event.preventDefault();
          setAuthorView("read");
        }
      });
      if (!document.body.dataset.furaAuthorViewLinksBound) {
        document.body.dataset.furaAuthorViewLinksBound = "1";
        document.body.addEventListener("click", function (event) {
          var link = event.target.closest("[data-fura-author-open-workflow-link]");
          if (!link) return;
          event.preventDefault();
          setAuthorView("workflow", { focusTray: true });
        });
      }
      if (!document.body.dataset.furaAuthorTrayEscapeBound) {
        document.body.dataset.furaAuthorTrayEscapeBound = "1";
        document.addEventListener("keydown", function (event) {
          var activeChrome = document.getElementById("fura-author-chrome");
          if (!activeChrome || activeChrome.getAttribute("data-fura-author-tray-open") !== "true") return;
          if (event.key === "Escape") {
            event.preventDefault();
            setAuthorView("read");
            var openButton = activeChrome.querySelector("[data-fura-author-open-workflow]");
            if (openButton && typeof openButton.focus === "function") {
              openButton.focus({ preventScroll: true });
            }
          }
        });
      }
      var pending = forcedView || window.__furaAuthorViewPending;
      window.__furaAuthorViewPending = null;
      setAuthorView(pending || preferredAuthorView(), options);
    }

    window.__furaSetAuthorView = setAuthorView;

    function focusAuthorFeedback() {
      var feedback = document.getElementById("fura-author-feedback");
      if (feedback && typeof feedback.focus === "function") {
        feedback.focus({ preventScroll: true });
      }
    }

    function bindAuthorTruthSurface() {
      if (document.body.dataset.furaAuthorTruthBound) return;
      document.body.dataset.furaAuthorTruthBound = "1";
      function markAuthorRequestLoading(event) {
        var ctx = event.detail && event.detail.ctx;
        var trigger = ctx && ctx.sourceElement;
        var step = trigger && trigger.closest && trigger.closest("[data-author-action]");
        var chrome = step && step.closest("#fura-author-chrome");
        if (!step || !chrome) return;
        window.__furaAuthorViewPending = "workflow";
        step.setAttribute("data-author-job-state", "loading");
        chrome.setAttribute("aria-busy", "true");
        var job = step.querySelector(".fura-author-truth__job");
        if (job) job.textContent = "loading";
      }
      document.body.addEventListener("htmx:before:request", markAuthorRequestLoading);
      function refreshAuthorChromeAfterSwap(event) {
        var ctx = event.detail && event.detail.ctx;
        var target = ctx && ctx.target;
        if (target && target.id === "fura-author-chrome") {
          setupAuthorViewToggle(null, { openFeedback: true });
        }
      }
      document.body.addEventListener("htmx:after:swap", refreshAuthorChromeAfterSwap);
      function handleAuthorResponseError(event) {
        var detail = event.detail || {};
        var ctx = detail.ctx || null;
        var rawResponse = ctx && ctx.response && ctx.response.raw;
        var target = ctx && ctx.target;
        var status = rawResponse && rawResponse.status;
        var responseText = ctx && ctx.text;
        if (!target || target.id !== "fura-author-chrome") return;
        if (status !== 409 && status !== 422) return;
        var template = document.createElement("template");
        template.innerHTML = responseText || "";
        var replacement = template.content.querySelector("#fura-author-chrome");
        if (!replacement) return;
        target.replaceWith(replacement);
        if (ctx) ctx.swap = "none";
        setupAuthorReload();
        setupAuthorViewToggle();
        setAuthorView("workflow", { openFeedback: true });
        window.requestAnimationFrame(focusAuthorFeedback);
      }
      document.body.addEventListener("htmx:response:error", handleAuthorResponseError);
    }

    bindAuthorTruthSurface();
    setupAuthorViewToggle();
    updateAuthorConnection("connecting", "Connecting live author updates");

    function authorMarker() {
      return document.getElementById("fura-author-sse");
    }

    function currentSlug() {
      var marker = authorMarker();
      var connect = marker && (
        marker.getAttribute("hx-sse:connect")
      );
      if (connect) {
        try {
          var url = new URL(connect, window.location.origin);
          var markerSlug = url.searchParams.get("slug");
          if (markerSlug) return markerSlug;
        } catch (error) {}
      }
      return document.body.getAttribute("data-fura-slug") || "";
    }

    function focusSnapshot() {
      var active = document.activeElement;
      if (!active || active === document.body || !active.matches) return null;
      var selector = active.id && window.CSS && CSS.escape ? "#" + CSS.escape(active.id) : null;
      if (!selector && active.name && window.CSS && CSS.escape) {
        selector = active.tagName.toLowerCase() + "[name=\"" + CSS.escape(active.name) + "\"]";
      }
      return {
        selector: selector,
        start: typeof active.selectionStart === "number" ? active.selectionStart : null,
        end: typeof active.selectionEnd === "number" ? active.selectionEnd : null,
      };
    }

    function restoreViewport(snapshot) {
      if (!snapshot) return;
      if (snapshot.focus && snapshot.focus.selector) {
        var target = document.querySelector(snapshot.focus.selector);
        if (target && typeof target.focus === "function") {
          target.focus({ preventScroll: true });
          if (snapshot.focus.start !== null && typeof target.setSelectionRange === "function") {
            target.setSelectionRange(snapshot.focus.start, snapshot.focus.end);
          }
        }
      }
      // A redundant scrollTo would interrupt an in-progress smooth scroll.
      if (window.scrollX !== snapshot.scrollX || window.scrollY !== snapshot.scrollY) {
        window.scrollTo(snapshot.scrollX, snapshot.scrollY);
      }
    }

    function payloadFromSseEvent(event) {
      var detail = event && event.detail ? event.detail : event;
      var raw = detail && typeof detail.data === "string" ? detail.data : "";
      if (!raw && detail && detail.event && typeof detail.event.data === "string") {
        raw = detail.event.data;
      }
      if (!raw && event && typeof event.data === "string") {
        raw = event.data;
      }
      if (!raw) return null;
      try {
        return JSON.parse(raw);
      } catch (error) {
        return null;
      }
    }

    function requestHardReload() {
      // Metadata changes require a full navigation. A dirty editor cannot travel with it.
      var editor = document.getElementById("author-studio-source");
      if (editor instanceof HTMLTextAreaElement && studioHasDraft(editor)) {
        editor.setAttribute("data-reload-pending", "");
        var warning = document.getElementById("studio-reload-warning");
        if (warning) warning.hidden = false;
        syncStudioReview();
        return;
      }
      if (window.location && typeof window.location.reload === "function") {
        window.location.reload();
      }
    }

    function replaceFragmentById(fragment, id) {
      var next = fragment.querySelector("#" + id);
      var current = document.getElementById(id);
      if (!next || !current) return null;
      current.replaceWith(next);
      return next;
    }

    function applyAuthorReloadHtml(html, forceFullReload) {
      if (forceFullReload || !html) return;
      // The reader may have moved or changed focus while the request was in flight.
      var snapshot = {
        focus: focusSnapshot(),
        scrollX: window.scrollX,
        scrollY: window.scrollY,
      };
      var template = document.createElement("template");
      template.innerHTML = html;
      var editor = document.getElementById("author-studio-source");
      var incoming = template.content.querySelector("#author-studio-source");
      // A reader response cannot replace a live inline editor with article HTML.
      if (editor?.closest(".fura-inline-editor") && !incoming) {
        const revision = template.content.querySelector("[data-edit-page]")?.dataset.revision;
        if (revision !== editor.form.elements.source_revision.value && !editor.readOnly) requestHardReload();
        return;
      }
      if (editor instanceof HTMLTextAreaElement && incoming instanceof HTMLTextAreaElement) {
        var currentStudio = editor.closest("[data-author-studio-slug]");
        var nextStudio = incoming.closest("[data-author-studio-slug]");
        if (currentStudio && nextStudio && currentStudio.dataset.authorStudioSlug &&
            currentStudio.dataset.authorStudioSlug === nextStudio.dataset.authorStudioSlug) {
          // A delayed echo of this file update must not dismiss the comparison.
          if ((currentStudio.inert || currentStudio.querySelector(".fura-review[open]")) &&
              editor.form?.elements.source_revision?.value &&
              editor.form.elements.source_revision.value === incoming.form?.elements.source_revision?.value) return;
          // A delayed save refresh can arrive during or after a review of that same revision.
          var revision = nextStudio.querySelector('#author-studio-review input[name="source_revision"]');
          var current = currentStudio.querySelector('#author-studio-review input[name="source_revision"]');
          if (revision && revision.value && current && current.value === revision.value &&
              nextStudio.dataset.authorStudioOk === "true" && !nextStudio.querySelector("[data-review-ok]")) {
            if (editor.disabled) return;
            var receipt = currentStudio.querySelector(':scope > [data-review-ok="true"]');
            if (receipt && receipt.dataset.reviewRevision === revision.value) {
              nextStudio.querySelector(":scope > header")?.after(receipt);
            }
          }
          if (studioHasDraft(editor)) {
            // The draft, its revision and its submit controls belong to the original form.
            // A standalone textarea in a custom view stays standalone.
            (incoming.closest("form") || incoming).replaceWith(editor.closest("form") || editor);
          }
        }
      }
      var marker = authorMarker();
      var nextMarker = template.content.querySelector("#fura-author-sse");
      if (marker && nextMarker) {
        // Preserve the live connection when replacing its surrounding root.
        marker.dataset.furaRevision = nextMarker.dataset.furaRevision || "";
        nextMarker.remove();
      }
      var title = template.content.querySelector("title");
      if (title) document.title = title.textContent;
      template.content.querySelectorAll('meta[id], link[id], script[type="application/ld+json"][id]').forEach(function (item) {
        var previous = document.head.querySelector("#" + CSS.escape(item.id));
        if (previous) previous.replaceWith(item);
      });
      var root = replaceFragmentById(template.content, "page-root");
      var fallback = root ? null : document.getElementById("page-root");
      ["toc-panel", "docs-sidebar"].forEach(function (id) {
        // A nested panel travels with the fallback content. Move external panels separately.
        if (!fallback || !fallback.contains(document.getElementById(id))) {
          replaceFragmentById(template.content, id);
        }
      });
      if (fallback) {
        if (marker && !nextMarker && fallback.contains(marker)) {
          template.content.prepend(marker);
        }
        fallback.replaceChildren(template.content);
        root = fallback;
      }
      bindStudioReview();
      if (root && window.htmx && typeof htmx.process === "function") {
        htmx.process(root);
      }
      // The existing marker has already been processed by htmx.
      if (root && marker && nextMarker) root.prepend(marker);
      restoreViewport(snapshot);
      // #page-root is ephemeral. Boosted navigation re-enhances it on
      // htmx:afterSettle; author reload replaces the same root itself.
      if (root && window.FuraDocs && window.FuraDocs.enhance &&
          typeof window.FuraDocs.enhance.refresh === "function") {
        var guide = root.querySelector("[data-reader-guide]");
        // Enhancement otherwise samples scroll on the next frame and snaps
        // back, which cancels an in-flight reader scroll after reload.
        if (guide) guide.dataset.returnTop = "0";
        window.FuraDocs.enhance.refresh(root);
        window.requestAnimationFrame(function () {
          var first = window.scrollY;
          window.requestAnimationFrame(function () {
            // A settled viewport can still shift when the swapped chrome
            // finishes enhancing. Leave an in-flight scroll alone.
            if (window.scrollY === first) restoreViewport(snapshot);
          });
        });
      }
      setupAuthorViewToggle();
      restoreAuthorConnectionAfterReload();
    }

    function restoreAuthorConnectionAfterReload() {
      if (!document.getElementById("fura-author-chrome")) return;
      if (window.__furaAuthorReloadMode === "sse" ||
          (state.eventSource && state.eventSource.readyState === EventSource.OPEN)) {
        updateAuthorConnection("connected", "Live author updates connected");
        return;
      }
      if (window.__furaAuthorReloadMode === "poll") {
        updateAuthorConnection(
          "reconnecting",
          "Live stream unavailable; polling for changes",
          "Polling"
        );
        return;
      }
      startSseReload(true);
    }

    function reloadCurrentPage(forceFullReload) {
      if (state.reloading) {
        state.pending = true;
        return;
      }
      if (!window.fetch) {
        if (forceFullReload) requestHardReload();
        return;
      }
      state.reloading = true;
      var slug = currentSlug();
      var location = window.location.pathname + window.location.search;
      var generation = state.requested;
      var finished = false;
      function finishReload() {
        if (finished) return;
        finished = true;
        state.reloading = false;
        if (state.pending) {
          state.pending = false;
          if (state.requestedSlug === currentSlug()) reloadCurrentPage(state.forceFullReload);
          return;
        }
        window.setTimeout(function () {
          if (slug !== currentSlug() || location !== window.location.pathname + window.location.search) return;
          if (forceFullReload) requestHardReload();
        }, 0);
      }
      fetch(location, {
        cache: "no-store",
        headers: {
          "Accept": "text/html",
          "HX-Request": "true",
          "HX-Docs-Author-Reload": "1",
          "X-Fura-Author-Revision": generation || "current",
        },
      })
        .then(function (response) {
          window.__furaAuthorLastReloadStatus = response.status;
          if (!response.ok || response.redirected) {
            if (slug === currentSlug() && !state.pending) requestHardReload();
            return "";
          }
          return response.text();
        })
        .then(function (html) {
          window.__furaAuthorLastReloadHtmlLength = html.length;
          window.__furaAuthorLastReloadHadPageRoot = html.indexOf("id=\"page-root\"") >= 0;
          window.__furaAuthorLastReloadHtmlSample = html.slice(0, 300);
          return html;
        })
        .then(function (html) {
          if (state.pending || slug !== currentSlug() ||
              location !== window.location.pathname + window.location.search) return;
          applyAuthorReloadHtml(html, forceFullReload);
          if (html) {
            state.applied = generation;
            state.appliedSlug = slug;
          }
        })
        .catch(function () {
          if (slug === currentSlug()) startPollingFallback();
        })
        .finally(finishReload);
    }

    function applyAuthorInvalidation(payload) {
      window.__furaAuthorLastInvalidation = payload || null;
      if (payload && payload.current && payload.current.dirty) {
        // Studio owns its stream without an htmx marker. Its workspace carries
        // the same catalog revision as the preview rendered inside it.
        var marker = authorMarker() || document.querySelector("main#author-studio-workspace");
        var slug = currentSlug();
        if (payload.current.slug && payload.current.slug !== slug) return;
        if (payload.generation && (
            (state.appliedSlug === slug && state.applied === payload.generation) ||
            (marker && marker.dataset.furaRevision === payload.generation) ||
            (state.reloading && state.requestedSlug === slug && state.requested === payload.generation))) return;
        state.requestedSlug = slug;
        state.requested = payload.generation;
        window.__furaAuthorReloadCount = (window.__furaAuthorReloadCount || 0) + 1;
        window.__furaAuthorLastReloadHints = payload.current.target_hints || payload.current.hints || [];
        var forceFullReload = Boolean(payload.current.reload);
        state.forceFullReload = forceFullReload;
        window.__furaAuthorLastReloadKind = forceFullReload ? "full" : "partial";
        reloadCurrentPage(forceFullReload);
      }
    }

    function pollAuthorStale() {
      var slug = currentSlug();
      if (!slug) return;
      fetch("/docs/_author/stale?slug=" + encodeURIComponent(slug) + "&watch=1", {
        headers: { "Accept": "application/json" },
      })
        .then(function (response) { return response.json(); })
        .then(applyAuthorInvalidation)
        .catch(function () {});
    }

    function startPollingFallback() {
      if (state.pollTimer) return;
      window.__furaAuthorReloadMode = "poll";
      updateAuthorConnection("reconnecting", "Live stream unavailable; polling for changes", "Polling");
      state.pollTimer = window.setInterval(pollAuthorStale, 2000);
    }

    function stopPollingFallback() {
      if (!state.pollTimer) return;
      window.clearInterval(state.pollTimer);
      state.pollTimer = null;
    }

    function closeCustomEventSource() {
      if (!state.eventSource) return;
      state.eventSource.close();
      state.eventSource = null;
      state.eventSourceSlug = "";
    }

    function htmxOwnsAuthorSse(marker) {
      return Boolean(
        marker &&
        window.htmx &&
        (
          (marker.dataset.furaSseExtensionActive === "1" && !window.__furaSseExtensionFailed) ||
          Boolean(marker._htmx && marker._htmx.sse) ||
          (
            !markerUsesHtmx4Sse(marker) &&
            markerDeclaresHtmxSse(marker) &&
            typeof window.htmx.createEventSource === "function"
          )
        )
      );
    }

    function markerDeclaresHtmxSse(marker) {
      if (!marker || !window.htmx) return false;
      var extensions = marker.getAttribute("hx-ext") || marker.getAttribute("data-hx-ext") || "";
      return Boolean(marker.getAttribute("hx-sse:connect")) ||
        extensions.split(/\s*,\s*|\s+/).indexOf("sse") >= 0;
    }

    function markerUsesHtmx4Sse(marker) {
      return Boolean(marker && marker.getAttribute("hx-sse:connect"));
    }

    function clearSseOwnershipProbe() {
      if (!state.sseOwnershipTimer) return;
      window.clearTimeout(state.sseOwnershipTimer);
      state.sseOwnershipTimer = null;
    }

    function deferSseOwnershipProbe(marker) {
      if (state.sseOwnershipTimer) return;
      bindHtmxSse(marker);
      window.__furaAuthorReloadMode = "sse-pending";
      updateAuthorConnection("connecting", "Connecting live author updates");
      state.sseOwnershipTimer = window.setTimeout(function () {
        state.sseOwnershipTimer = null;
        if (!document.body.contains(marker)) return;
        if (!startSseReload(true)) startPollingFallback();
      }, 100);
    }

    function bindHtmxSse(marker) {
      if (!marker || marker.dataset.furaAuthorSseBound === "1") return;
      marker.dataset.furaAuthorSseBound = "1";
      var handleMessage = function (event) {
        applyAuthorInvalidation(payloadFromSseEvent(event));
      };
      var handleOpen = function () {
        clearSseOwnershipProbe();
        closeCustomEventSource();
        stopPollingFallback();
        window.__furaAuthorReloadMode = "sse";
        updateAuthorConnection("connected", "Live author updates connected");
      };
      var handleError = function () {
        updateAuthorConnection("reconnecting", "Live updates reconnecting");
        window.setTimeout(function () {
          if (document.body.contains(marker)) startPollingFallback();
        }, 500);
      };
      marker.addEventListener("author-invalidate", handleMessage);
      marker.addEventListener("htmx:sse:after:connection", handleOpen);
      marker.addEventListener("htmx:sse:error", handleError);
    }

    function startSseReload(allowCompatibilityFallback) {
      var marker = authorMarker();
      if (htmxOwnsAuthorSse(marker)) {
        clearSseOwnershipProbe();
        closeCustomEventSource();
        bindHtmxSse(marker);
        stopPollingFallback();
        window.__furaAuthorReloadMode = "sse";
        updateAuthorConnection("connected", "Live author updates connected");
        return true;
      }
      if (!allowCompatibilityFallback && markerDeclaresHtmxSse(marker)) {
        deferSseOwnershipProbe(marker);
        return true;
      }
      var slug = currentSlug();
      if (!slug || !window.EventSource) {
        return false;
      }
      if (
        state.eventSource &&
        state.eventSourceSlug === slug &&
        state.eventSource.readyState !== EventSource.CLOSED
      ) {
        stopPollingFallback();
        window.__furaAuthorReloadMode = "sse";
        updateAuthorConnection("connected", "Live author updates connected");
        return true;
      }
      closeCustomEventSource();
      // The marker claims the SSE extension owns the stream; the native fallback means it does not.
      if (marker) marker.removeAttribute("data-fura-sse-extension-active");
      try {
        var source = new EventSource("/docs/_author/events?slug=" + encodeURIComponent(slug));
        state.eventSource = source;
        state.eventSourceSlug = slug;
        stopPollingFallback();
        window.__furaAuthorReloadMode = "sse";
        updateAuthorConnection("connecting", "Connecting live author updates");
        source.onopen = function () {
          updateAuthorConnection("connected", "Live author updates connected");
        };
        source.addEventListener("author-invalidate", function (event) {
          applyAuthorInvalidation(payloadFromSseEvent(event));
        });
        source.addEventListener("author-validation", function () {
          var chrome = document.getElementById("fura-author-chrome");
          var pageSlug = currentSlug();
          if (!chrome || !pageSlug || state.reloading) return;
          fetch("/docs/_author/page.json?slug=" + encodeURIComponent(pageSlug), {
            headers: { "Accept": "application/json" },
          })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
              if (!data || !data.validation) return;
              var states = chrome.querySelector(".fura-author-chrome__states");
              if (!states) return;
              var validating = states.querySelector('[data-author-state="validating"]');
              if (validating && !data.validation.stale && !data.validation.pending) {
                validating.remove();
              }
              var badge = states.querySelector('[data-author-state="valid"], [data-author-state="invalid"]');
              if (badge) {
                var nextState = data.validation.error_count > 0 ? "invalid" : "valid";
                badge.setAttribute("data-author-state", nextState);
                badge.textContent = nextState;
              }
            })
            .catch(function () {});
        });
        source.onerror = function () {
          updateAuthorConnection("reconnecting", "Live updates reconnecting");
          source.close();
          if (state.eventSource === source) {
            state.eventSource = null;
            state.eventSourceSlug = "";
          }
          window.setTimeout(startPollingFallback, 500);
        };
        function cleanupSource() {
          source.close();
          if (state.eventSource === source) {
            state.eventSource = null;
            state.eventSourceSlug = "";
          }
        }
        if (marker) {
          marker.addEventListener("htmx:before:cleanup", cleanupSource, { once: true });
        }
        window.addEventListener("pagehide", cleanupSource, { once: true });
        return true;
      } catch (error) {
        return false;
      }
    }

    if (!startSseReload(false)) {
      startPollingFallback();
    }
  }
  // Clone the active workspace's Plume glyphs, including after an HTMX swap.
  function icon(name) {
    const bank = document.querySelector("main:is(#author-dashboard, #author-studio-workspace) > template[data-studio-icons]");
    return bank?.content.querySelector('[data-glyph="' + name + '"] svg')?.cloneNode(true);
  }

  // Actions use one glyph and a stable accessible name. Fall back to the name
  // alone when a custom theme does not include the Studio icon template.
  function tool(control, name, label) {
    control.title = label;
    control.setAttribute("aria-label", label);
    const glyph = icon(name);
    control.classList.toggle("fura-tool", !!glyph);
    control.replaceChildren(glyph || label);
    return control;
  }

  window.FuraAuthor = { setupAuthorReload, bindStudioReview, studioHasDraft, icon, tool };
})();
