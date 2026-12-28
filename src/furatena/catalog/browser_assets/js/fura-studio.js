/* Progressive editing controls. The complete Markdown file remains the only submitted value. */
(function () {
  "use strict";
  // Observe the available pane, not the measure-limited writing column.
  // Using the latter would trap a collapsed split view in single-column mode.
  const layout = new ResizeObserver(() => {
    if (!editor?.isConnected || !mode) return;
    fitToolbar();
    if (studio.querySelector('[data-studio-view="split"]').hidden !== narrow()) setView(mode);
  });
  function narrow() {
    return studio.parentElement.clientWidth <= 760;
  }
  let studio;
  let editor;
  let sourceField;
  let prefix;
  let suffix = "";
  let section;
  let bodyOnly;
  let visual = false;
  let composer;
  let projecting;
  let restoreVisual;
  let mode;
  let live;
  let timer;
  let request;
  let savedBody;
  let pending;

  // The original field is the only submitted value and the revision guard's
  // source of truth. Preserve the exact metadata prefix, including comments.
  function frontmatter(source) {
    return source.match(/^---[ \t]*\n[\s\S]*?\n---[ \t]*(?:\n[ \t]*\n|\n|$)/)?.[0] || "";
  }

  // Carry only rendered paragraph coordinates across navigation. Recheck
  // the selected words against the saved preview and the exact revision.
  function selectionHint(article) {
    const selection = window.getSelection();
    if (!selection?.rangeCount || selection.isCollapsed) return "";
    const range = selection.getRangeAt(0);
    const p = range.startContainer.parentElement?.closest("p");
    if (!p || !p.contains(range.endContainer) || !article.contains(p)) return "";
    const before = range.cloneRange();
    before.selectNodeContents(p);
    before.setEnd(range.startContainer, range.startOffset);
    return [[...article.querySelectorAll("p")].indexOf(p), before.toString().length,
      range.toString().length].join("-");
  }

  let anchorPoint;
  let readerPosition;
  // Reaching the page toolbar can scroll a selection out of view. Remember
  // its original viewport only for the lifetime of that native range.
  const selectionTops = new WeakMap();
  document.addEventListener("selectionchange", () => {
    const selection = window.getSelection();
    if (!selection?.isCollapsed && selection?.rangeCount &&
        selection.anchorNode?.parentElement?.closest(".docs-content[data-editable-prose]")) {
      selectionTops.set(selection.getRangeAt(0), window.scrollY);
    }
  });

  // A full navigation separates the authorized editor from its reader. Only
  // transfer offsets, once, for the same source revision in the current tab.
  function handoff(target, revision, position) {
    if (!revision || !position) return;
    try {
      sessionStorage.setItem("fura-reader-position", JSON.stringify({
        target, revision, top:position.top, at:Date.now(),
        range:position.revision === revision ? position.range : "",
      }));
    } catch { /* Normal links also work with storage disabled. */ }
  }

  function takePosition(target, revision) {
    try {
      const key = "fura-reader-position";
      const saved = JSON.parse(sessionStorage.getItem(key));
      if (!saved) return;
      sessionStorage.removeItem(key);
      if (revision && saved.target === target && saved.revision === revision &&
          Date.now() - saved.at < 30000 && Number.isFinite(saved.top) &&
          /^([0-9]+-[0-9]+-[0-9]+)?$/.test(saved.range)) {
        return {top:saved.top, range:saved.range, revision};
      }
    } catch { /* Optional tab-local position. */ }
  }

  function restoreReader(article, position) {
    window.scrollTo({top:position.top, behavior:"instant"});
    if (!position.range) return;
    const [index, start, length] = position.range.split("-").map(Number);
    const p = article.querySelectorAll("p")[index];
    if (!p || start + length > p.textContent.length) return;
    // Walk text nodes so a selection spanning emphasis or links survives.
    const text = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
    const selection = document.createRange();
    let offset = 0;
    for (let node; (node = text.nextNode()); offset += node.length) {
      if (offset <= start && offset + node.length >= start) selection.setStart(node, start - offset);
      if (offset + node.length < start + length) continue;
      selection.setEnd(node, start + length - offset);
      window.getSelection().removeAllRanges();
      window.getSelection().addRange(selection);
      // Reaching Edit page can move the passage off screen on phones.
      const rect = selection.getBoundingClientRect();
      if (rect.bottom < 0 || rect.top > innerHeight) p.scrollIntoView({block:"center", behavior:"instant"});
      break;
    }
  }

  function directClick(event) {
    return !event.defaultPrevented && !event.button && !event.shiftKey && !event.metaKey &&
      !event.altKey && !event.ctrlKey;
  }

  // Reuse the authorized workspace in the reading column. Never serialize the
  // rendered article, which can include computed or expanded content.
  function bindProse(page, chrome) {
    const slot = chrome.parentElement.querySelector(".chirp-theme-docs-layout__article-slot");
    const article = slot?.querySelector("article > .docs-content");
    if (!article || !window.htmx?.process || !window.getSelection) return;
    const position = takePosition("reader", page.dataset.revision);
    if (position && !location.hash) {
      restoreReader(article, position);
      // Hold this coordinate through the reader's first layout, including
      // a late font swap on phones. Preserve a relocated selection instead.
      const guide = document.querySelector("[data-reader-guide]");
      if (guide && !guide.dataset.ready) guide.dataset.returnTop = String(window.scrollY);
    }
    // Keep the native selection alive while activating Edit page with a mouse.
    page.addEventListener("mousedown", event => {
      if (directClick(event) && selectionHint(article)) event.preventDefault();
    });
    page.addEventListener("click", event => {
      if (!directClick(event)) return;
      const range = selectionHint(article);
      const top = range ? selectionTops.get(window.getSelection().getRangeAt(0)) : null;
      handoff("studio", page.dataset.revision, {top:top ?? window.scrollY, range, revision:page.dataset.revision});
    });
    article.dataset.editableProse = "";
    let timer, opening;
    article.addEventListener("click", event => {
      clearTimeout(timer);
      const p = event.target.closest("p");
      if (!p || p.parentElement !== article || event.detail !== 1 || event.defaultPrevented ||
          event.altKey || event.metaKey || event.shiftKey || event.ctrlKey ||
          event.target.closest("a, button, input, code, img, [contenteditable]") ||
          !getSelection()?.isCollapsed || opening) return;
      const caret = document.caretPositionFromPoint?.(event.clientX, event.clientY);
      const range = caret ? document.createRange() : document.caretRangeFromPoint?.(event.clientX, event.clientY);
      if (caret) range.setStart(caret.offsetNode, caret.offset);
      if (!range || !p.contains(range.startContainer)) return;
      range.setEnd(range.startContainer, range.startOffset);
      range.setStart(p, 0);
      const normal = node => node.textContent.replace(/\s+/g, " ").trim();
      const text = normal(p);
      const peers = [...article.querySelectorAll(":scope > p")].filter(node => normal(node) === text);
      const point = {text:p.textContent, offset:range.toString().length, y:event.clientY,
        occurrence:peers.indexOf(p), count:peers.length};
      timer = setTimeout(async () => {
        if (!p.isConnected || !getSelection()?.isCollapsed) return;
        opening = true;
        article.setAttribute("aria-busy", "true");
        try {
          const response = await fetch(page.href, {cache:"no-store"});
          if (!response.ok || response.redirected) throw new Error();
          const template = document.createElement("template");
          template.innerHTML = await response.text();
          const root = template.content.querySelector("main#author-studio-workspace");
          const form = root?.querySelector("#author-studio-form");
          if (!form || !root.querySelector("#studio-visual") ||
              form.elements.source_revision.value !== page.dataset.revision) throw new Error();
          if (!p.isConnected || !getSelection()?.isCollapsed) return;
          readerPosition = {top:window.scrollY, range:""};
          anchorPoint = point;
          window.FuraDocsTOC?.cleanup();
          // A site skin can override the reader defaults for article paragraphs.
          const prose = getComputedStyle(p);
          slot.style.setProperty("--reader-body", prose.fontSize);
          slot.style.setProperty("--reader-leading", prose.lineHeight);
          slot.classList.add("fura-inline-editor");
          slot.replaceChildren(root);
          htmx.process(root);
          window.FuraAuthor.bindStudioReview();
        } catch {
          if (page.isConnected) location.assign(page.href);
        } finally {
          article.removeAttribute("aria-busy");
          opening = false;
        }
      }, 240);
    });
  }

  function bindReader() {
    const chrome = document.querySelector("#fura-author-chrome");
    const page = chrome?.querySelector("[data-edit-page]");
    const map = chrome?.querySelector("[data-editable-sections]");
    if (!page || !map || map.dataset.bound) return;
    map.dataset.bound = "true";
    bindProse(page, chrome);
    for (const item of map.content.children) {
      const anchor = item.dataset.anchor;
      const matches = document.querySelectorAll(".docs-content :is(h1,h2,h3,h4,h5,h6)#" + CSS.escape(anchor));
      if (matches.length !== 1) continue;
      const heading = matches[0];
      const article = heading.closest(".docs-content");
      heading.querySelector(".fura-edit-section")?.remove();
      const link = document.createElement("a");
      const url = new URL(page.href);
      url.searchParams.set("section", anchor);
      url.searchParams.set("revision", page.dataset.revision);
      link.href = url;
      link.className = "fura-edit-section";
      link.setAttribute("hx-boost", "false");
      link.setAttribute("aria-label", "Edit this section · " + heading.textContent.trim());
      link.title = "Edit section";
      link.append(page.querySelector("svg")?.cloneNode(true) || link.title);
      link.addEventListener("mousedown", event => event.preventDefault());
      link.addEventListener("click", () => {
        const hint = selectionHint(article);
        if (hint) url.searchParams.set("range", hint);
        else url.searchParams.delete("range");
        link.href = url;
      });
      heading.append(link);
      if (location.hash === "#" + encodeURIComponent(anchor)) {
        heading.tabIndex = -1;
        heading.focus({preventScroll: true});
      }
    }
  }

  function wholePage(body = true) {
    // Anchor the selection in the file before replacing the section buffer.
    const rich = body && visual;
    const range = body && (rich ? composer?.sourceRange() : [editor.selectionStart, editor.selectionEnd]);
    const offset = prefix.length;
    section = null;
    suffix = "";
    const context = studio.querySelector(".fura-section-context");
    context.hidden = true;
    const back = studio.querySelector("[data-return-page]");
    if (back) {
      back.hash = "";
      back.title = "View page";
      back.setAttribute("aria-label", back.title);
    }
    const url = new URL(location.href);
    for (const key of ["section", "revision", "range"]) url.searchParams.delete(key);
    history.replaceState(history.state, "", url);
    setArea(body);
    if (range) {
      const [start, end] = range.map(n => Math.max(0, n + offset - prefix.length));
      revealRange(editor, start, end);
    } else editor.focus();
    if (rich) setArea(true, true);
  }

  function openSection(saved, retained) {
    const url = new URL(location.href);
    const anchor = url.searchParams.get("section");
    const context = studio.querySelector(".fura-section-context");
    if (!anchor || !context) {
      section = null;
      return;
    }
    const revision = sourceField.form.elements.source_revision.value;
    const map = studio.querySelector("[data-section-map]").content;
    const entry = [...map.children].find(item => item.dataset.anchor === anchor);
    if (!retained || !section) {
      const valid = entry && ((saved && section && entry.dataset.start === section.start) ||
        (revision && revision === url.searchParams.get("revision")));
      if (!valid) {
        section = null;
        studio.querySelector("[data-section-warning]").hidden = false;
        return;
      }
      const lines = sourceField.value.split("\n");
      const start = Number(entry.dataset.start);
      const stop = Number(entry.dataset.stop);
      const before = start ? lines.slice(0, start).join("\n") + "\n" : "";
      const text = lines.slice(start, stop).join("\n").replace(/\n+$/, "");
      suffix = sourceField.value.slice(before.length + text.length);
      section = {start: entry.dataset.start, before};
    }
    bodyOnly = true;
    context.hidden = false;
    const back = studio.querySelector("[data-return-page]");
    if (back) {
      back.hash = anchor;
      back.title = "Back to section";
      back.setAttribute("aria-label", back.title);
    }
    url.searchParams.set("revision", revision);
    history.replaceState(history.state, "", url);
  }

  function focusSection(hint) {
    const url = new URL(location.href);
    hint ||= url.searchParams.get("range");
    editor.focus();
    editor.setSelectionRange(0, 0);
    if (!hint) return;
    const [index, start, length] = hint.split("-").map(Number);
    const p = studio.querySelectorAll(".docs-content p")[index];
    const phrase = p?.textContent.slice(start, start + length);
    const offset = phrase ? editor.value.indexOf(phrase) : -1;
    if (offset >= 0 && offset === editor.value.lastIndexOf(phrase)) {
      editor.setSelectionRange(offset, offset + phrase.length);
    }
    url.searchParams.delete("range");
    history.replaceState(history.state, "", url);
  }

  function revealRange(field, start, end) {
    field.setSelectionRange(start, end);
    field.focus({preventScroll:true});
    // Measure wrapped lines at this viewport without touching the live
    // textarea value or its undo stack.
    const measure = document.createElement("textarea");
    measure.tabIndex = -1;
    measure.setAttribute("aria-hidden", "true");
    measure.className = "fura-caret-measure";
    measure.value = field.value.slice(0, start) + " ";
    field.after(measure);
    field.scrollTop = Math.max(0, measure.scrollHeight - field.clientHeight * .45);
    measure.remove();
  }

  async function showVisual(field, host, status) {
    const token = new AbortController();
    projecting = token;
    const source = field.value;
    const focus = document.activeElement === field;
    try {
      field.hidden = true;
      if (!composer || composer.value() !== source) {
        composer?.destroy();
        composer = null;
        status.textContent = "Opening visual editor…";
        status.hidden = false;
        const [module, response] = await Promise.all([
          import("./fura-visual.js"),
          fetch("/docs/_author/studio/save?visual=1", {
            method:"POST", signal: token.signal,
            headers: {"X-CSRF-Token": field.form.elements._csrf_token.value},
            body:new URLSearchParams({mode:"preview", projection:"visual", source}),
          }),
        ]);
        if (!response.ok) throw new Error("Model unavailable");
        const model = await response.json();
        if (token.signal.aborted || !field.isConnected) return;
        if (!model.ok || source !== field.value) throw new Error("Incomplete model");
        composer = module.mountVisual(field.form, field, model, (start, end) => {
          setArea(true);
          revealRange(field, start, end);
        });
        host.hidden = false;
        if (anchorPoint) {
          composer.placeCaret(anchorPoint);
          anchorPoint = null;
        } else if (restoreVisual) composer.restore(restoreVisual);
        else if (studio.dataset.authorStudioMode === "create" && !window.FuraAuthor.studioHasDraft(sourceField)) composer.startWriting();
        else if (focus || field.selectionStart !== field.selectionEnd) {
          if (focus) composer.focus();
          composer.jump(field.selectionStart, field.selectionEnd, focus);
          // The editor normally scrolls just enough to expose the cursor.
          // Leave space around a carried passage for its floating toolbar.
          const selection = window.getSelection();
          if (readerPosition?.range && selection?.rangeCount && !selection.isCollapsed && host.contains(selection.anchorNode)) {
            const line = selection.getRangeAt(0).getBoundingClientRect();
            const pane = host.getBoundingClientRect();
            host.scrollTop += line.top - pane.top - pane.height * .45;
          }
        }
        restoreVisual = null;
      }
      status.hidden = true;
      host.hidden = false;
      studio.querySelectorAll("[data-visual-action]").forEach(control => control.hidden = false);
      composer.sync();
      if (focus) composer.focus();
    } catch {
      if (token.signal.aborted || !field.isConnected) return;
      setArea(true);
      status.textContent = "Visual editing is unavailable for this draft. Your Markdown is intact.";
      status.hidden = false;
    }
  }

  // Overflow the same control so tab order follows the layout. Write stays
  // in the toolbar as the direct way back from a full-page preview.
  function fitToolbar() {
    const preview = studio?.querySelector('[data-studio-view="preview"]');
    if (!preview) return;
    // Reserve two lines of status beside six 40px targets. A section can
    // also have both Expand and Recover, with status below the controls.
    const bar = studio.querySelector(".fura-writing-bar");
    const review = bar.querySelector(".fura-review > summary");
    const labelWidth = Math.max(0, (review?.offsetWidth || 0) - 40);
    const anchor = studio.querySelector(bar.clientWidth < (section ? 336 : 320) + labelWidth
      ? '[data-studio-view="split"]' : '[data-studio-view="write"]');
    if (preview.nextElementSibling !== anchor) anchor.before(preview);
  }

  function setArea(body, rich = false) {
    projecting?.abort();
    visual = rich;
    const area = rich ? "visual" : body ? "body" : "source";
    const host = studio.querySelector("#studio-visual");
    const status = studio.querySelector("[data-visual-status]");
    if (status) status.hidden = true;
    if (host) host.hidden = true;
    studio.querySelectorAll("[data-visual-action]").forEach(control => control.hidden = true);
    studio.querySelectorAll("[data-format]").forEach(control => {
      control.removeAttribute("aria-pressed");
      control.disabled = false;
    });
    bodyOnly = body;
    fitToolbar();
    const profileView = studio.querySelector('input[name="view"]');
    if (profileView) profileView.value = area;
    const field = studio.querySelector("#author-studio-body");
    sourceField.hidden = body;
    field.hidden = !body;
    prefix = section ? section.before : body ? frontmatter(sourceField.value) : "";
    field.setAttribute("aria-label", section ? "Section Markdown" : "Page body");
    const text = sourceField.value.slice(prefix.length, sourceField.value.length - suffix.length);
    if (body && field.value !== text) field.value = text;
    editor = body ? field : sourceField;
    studio.querySelectorAll("[data-edit-area]").forEach(button => {
      if (button.dataset.editArea === "body") {
        button.setAttribute("aria-label", section ? "Section" : "Body");
        button.title = section ? "Section Markdown" : "Markdown body";
      }
      button.setAttribute("aria-pressed", String(button.dataset.editArea === area));
    });
    update();
    if (rich && host) showVisual(field, host, status);
  }

  // The standalone editor scrolls inside the pane. Inline writing uses the
  // document instead. Capture before display:none collapses those scroll boxes.
  let writingPosition;
  function writerPosition() {
    const pane = visual ? studio.querySelector("#studio-visual") : editor;
    const inline = !!studio.closest(".fura-inline-editor");
    const inPage = inline && visual && studio.dataset.view === "write";
    const top = inPage ? Math.max(0, -pane.getBoundingClientRect().top) : pane.scrollTop;
    const extent = pane.scrollHeight - (inPage ? innerHeight : pane.clientHeight);
    return {top:pane.scrollTop, y:inline ? scrollY : null, ratio:extent > 0 ? Math.min(1, top / extent) : 0};
  }

  function setView(view) {
    mode = view;
    const single = narrow();
    const active = view === "split" && single ? "write" : view;
    const previous = studio.dataset.view;
    if (active === "preview" && previous !== "preview") writingPosition = writerPosition();
    studio.dataset.view = active;
    if (previous === "preview" && active !== previous && writingPosition) {
      const pane = visual ? studio.querySelector("#studio-visual") : editor;
      pane.scrollTop = writingPosition.top;
      if (writingPosition.y != null) window.scrollTo({top:writingPosition.y, behavior:"instant"});
      writingPosition = null;
    }
    studio.querySelectorAll("[data-studio-view]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.studioView === active));
    });
    studio.querySelector('[data-studio-view="split"]').hidden = single;
    // Keep a single checkbox and its keyboard order when the pane changes size.
    const toggle = studio.querySelector("[data-live-preview]").parentElement;
    const host = studio.querySelector(active === "preview" && single
      ? ".fura-page-options .fura-writing-footer" : ".chirp-theme-author-studio__preview .fura-panel-bar");
    if (toggle.parentElement !== host) host.append(toggle);
    if (active !== "write") schedulePreview();
  }

  // Resolve relative links against the reader page, never the author route.
  function previewLinks(root) {
    const base = new URL(location.origin);
    base.pathname = studio.querySelector("[data-return-page]")?.pathname ||
      (studio.closest(".fura-inline-editor") ? location.pathname : "/" + studio.dataset.authorStudioSlug + "/");
    const targets = new Map();
    for (const el of root.querySelectorAll("[id], [data-preview-anchor]")) {
      targets.set(el.id || el.dataset.previewAnchor, el);
    }
    for (const link of root.querySelectorAll("a[href]")) {
      const href = link.getAttribute("href").trim();
      link.removeAttribute("href");
      link.removeAttribute("ping");
      link.removeAttribute("download");
      if (!href) continue;
      let url;
      try { url = new URL(href, base); } catch { continue; }
      if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) continue;
      link.setAttribute("hx-boost", "false");
      if (href.startsWith("#")) {
        let id;
        try { id = decodeURIComponent(href.slice(1)); } catch { continue; }
        const target = targets.get(id);
        if (id && !target) continue;
        link.setAttribute("href", href);
        link.addEventListener("click", event => {
          event.preventDefault();
          const body = link.closest(".docs-content");
          const destination = target || body;
          const pane = body.parentElement;
          pane.scrollTop += destination.getBoundingClientRect().top - pane.getBoundingClientRect().top;
          destination.tabIndex = -1;
          destination.focus({preventScroll: true});
        });
      } else {
        link.href = url.href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.setAttribute("aria-description", "Opens in a new tab");
        link.title = url.href + " · Opens in a new tab";
      }
    }
  }

  // Draft HTML stays inert while rebuilding. Preserve only link destinations
  // and local jump targets, never resource loads, controls or author attributes.
  function previewBody(html, {links = false} = {}) {
    const template = document.createElement("template");
    template.innerHTML = html;
    template.content.querySelectorAll(".code-header-inline, button").forEach(el => el.remove());
    const allowed = /^(P|BR|HR|EM|STRONG|S|A|UL|OL|LI|BLOCKQUOTE|PRE|CODE|SPAN|DIV|SECTION|ASIDE|H[1-6]|TABLE|THEAD|TBODY|TR|TD|TH|DL|DT|DD|SUP|SUB|MARK)$/;
    for (const el of template.content.querySelectorAll("*")) {
      if (!allowed.test(el.tagName)) {
        el.replaceWith(el.textContent || el.getAttribute("alt") || "");
        continue;
      }
      const id = el.id;
      const href = el.tagName === "A" && el.getAttribute("href");
      for (const attr of el.getAttributeNames()) el.removeAttribute(attr);
      if (links && id) el.dataset.previewAnchor = id;
      if (links && href) el.setAttribute("href", href);
    }
    if (links) previewLinks(template.content);
    return template.content;
  }

  function schedulePreview() {
    clearTimeout(timer);
    request?.abort();
    const panel = studio.querySelector(".chirp-theme-author-studio__preview");
    const label = panel.querySelector("[data-preview-state]");
    const body = panel.querySelector(".docs-content");
    const composing = studio.dataset.authorStudioMode === "create";
    const viewport = body.parentElement;
    const position = studio.dataset.view === "preview" && writingPosition;
    if (position) viewport.scrollTop = position.ratio * (viewport.scrollHeight - viewport.clientHeight);
    const initial = viewport.scrollTop;
    if (!live || (!section && !composing && !window.FuraAuthor.studioHasDraft(sourceField))) {
      if (savedBody) body.replaceChildren(savedBody);
      savedBody = null;
      label.dataset.previewState = live ? "current" : "saved";
      label.textContent = composing ? "Title only" : "Saved preview";
      return;
    }
    if (studio.dataset.view === "write") return;
    label.dataset.previewState = "updating";
    label.textContent = "Updating…";
    timer = setTimeout(async () => {
      const controller = new AbortController();
      request = controller;
      try {
        const response = await fetch("/docs/_author/studio/save", {
          method: "POST",
          signal: controller.signal,
          headers: {"X-CSRF-Token": editor.form.elements._csrf_token.value},
          body: new URLSearchParams({mode: "preview", source: section ? editor.value : sourceField.value}),
        });
        if (!response.ok) throw new Error(String(response.status));
        const data = await response.json();
        if (controller.signal.aborted || !body.isConnected) return;
        const fragment = previewBody(data.html, {links:true});
        const previousTop = viewport.scrollTop;
        const follow = position && previousTop === initial;
        if (!savedBody) {
          savedBody = document.createDocumentFragment();
          savedBody.append(...body.childNodes);
        }
        body.replaceChildren(fragment);
        label.dataset.previewState = "current";
        if (position) viewport.scrollTop = follow ?
          position.ratio * (viewport.scrollHeight - viewport.clientHeight) : previousTop;
        label.textContent = section ? "Section preview" : "Draft preview";
      } catch (error) {
        if (!controller.signal.aborted) {
          label.dataset.previewState = "error";
          label.textContent = error.message === "413" ? "Preview limit exceeded · 512 KiB" : "Preview out of date · edit to retry";
        }
      }
    }, 300);
  }

  function update() {
    const dirty = window.FuraAuthor.studioHasDraft(sourceField);
    const status = studio.querySelector(".fura-save-state");
    status.dataset.unsaved = String(dirty);
    if (dirty) status.removeAttribute("data-author-studio-saved");
    const review = studio.querySelector(".fura-review");
    const actions = review.querySelector("[data-draft-actions]");
    actions.hidden = !dirty && studio.dataset.authorStudioMode !== "create";
    review.hidden = actions.hidden && !review.querySelector("[data-impact], #author-studio-review");
    actions.querySelector("[data-discard-draft]").hidden = !dirty || studio.dataset.authorStudioOk === "false";
    const source = sourceField.value;
    const content = bodyOnly ? editor.value : source.slice(frontmatter(source).length);
    const title = studio.querySelector(":scope > header h1");
    // Keep the toolbar still while the writer edits the leading heading.
    if (title) title.hidden = !!studio.closest(".fura-inline-editor") || !!section || (visual && /^#(?:[ \t]|$)/.test(content.trimStart()));
    const words = content.match(/[\p{L}\p{N}]+/gu)?.length || 0;
    studio.querySelector("[data-writing-stats]").textContent = words + (words === 1 ? " word" : " words");
    const outline = studio.querySelector("[data-studio-outline]");
    outline.length = 1;
    let fence;
    let start = bodyOnly ? 0 : source.length - content.length;
    for (const line of content.split("\n")) {
      const marker = line.match(/^ {0,3}(`{3,}|~{3,})/);
      if (marker && !fence) fence = marker[1];
      else if (fence && line.trim().startsWith(fence)) fence = null;
      else if (!fence) {
        const heading = line.match(/^ {0,3}#{1,6}\s+(.+)/);
        if (heading) outline.add(new Option(heading[1], String(start)));
      }
      start += line.length + 1;
    }
    outline.disabled = outline.length === 1;
    schedulePreview();
  }

  function format(kind) {
    if (editor.disabled || editor.readOnly) return;
    let start = editor.selectionStart;
    const end = editor.selectionEnd;
    let [prefix, suffix, hint] = {
      heading: ["## ", "", "Heading"], bold: ["**", "**", "bold text"],
      italic: ["*", "*", "italic text"], code: ["`", "`", "code"],
      link: ["[", "](url)", "link text"],
    }[kind];
    if (kind === "heading") {
      start = editor.value.slice(0, start).lastIndexOf("\n") + 1;
      hint = editor.value[end] && editor.value[end] !== "\n" ? "" : hint;
    }
    const selected = editor.value.slice(start, end);
    const text = selected || hint;
    if (kind === "heading" && /^#{1,6} /.test(selected)) prefix = "";
    const replacement = prefix + text + suffix;
    editor.focus();
    editor.setSelectionRange(start, end);
    // Native insertion participates in the browser's undo history.
    if (!document.execCommand("insertText", false, replacement)) {
      editor.setRangeText(replacement, start, end);
      editor.dispatchEvent(new Event("input", {bubbles: true}));
    }
    const position = start + prefix.length;
    if (kind === "link" && selected) editor.setSelectionRange(end + 3, end + 6);
    else editor.setSelectionRange(position, position + text.length);
  }

  // Float the existing controls, so keyboard access, selected states and
  // formatting commands remain identical to the pinned Formatting menu.
  let floating, selectionFrame, dismissed;
  function selectionKey() {
    const range = composer?.bookmark();
    return range && range.from !== range.to ? range.from + ":" + range.to : null;
  }
  function hideSelection() {
    if (!floating) return;
    const box = floating;
    floating = null;
    box.hidePopover();
    box.removeAttribute("popover");
    box.style.removeProperty("left");
    box.style.removeProperty("top");
    box.parentElement.open = false;
  }

  function positionSelection() {
    if (dismissed && dismissed === selectionKey()) return;
    dismissed = null;
    const selection = getSelection();
    const host = studio?.querySelector("#studio-visual");
    if (!visual || !host?.isConnected || host.hidden || !host.contains(selection?.anchorNode) ||
        !host.contains(selection.focusNode) || selection.isCollapsed || !selection.rangeCount ||
        !composer?.hasTextSelection() || !composer.owns(selection.anchorNode) ||
        studio.querySelector("dialog[open]") ||
        (!host.contains(document.activeElement) && !floating?.contains(document.activeElement))) {
      hideSelection();
      return;
    }
    const box = studio.querySelector(".fura-format-tools .fura-popover");
    if (!box?.showPopover || (box.parentElement.open && !floating)) return;
    const bounds = host.getBoundingClientRect();
    const range = selection.getRangeAt(0).getBoundingClientRect();
    const viewport = window.visualViewport;
    const top = Math.max(bounds.top, viewport?.offsetTop || 0);
    const bottom = Math.min(bounds.bottom, (viewport?.offsetTop || 0) + (viewport?.height || innerHeight));
    if (!range.width || range.bottom < top || range.top > bottom) return hideSelection();
    if (!floating) {
      floating = box;
      box.parentElement.open = true;
      box.setAttribute("popover", "manual");
      box.showPopover();
    }
    const {width, height} = box.getBoundingClientRect();
    const left = Math.max(6, Math.min(innerWidth - width - 6, bounds.right - width));
    box.style.left = Math.min(left, Math.max(bounds.left, (range.left + range.right - width) / 2)) + "px";
    const above = range.top - height - 6;
    box.style.top = (above >= top ? above : Math.min(bottom - height, range.bottom + 6)) + "px";
  }
  function scheduleSelection() {
    if (!visual && !floating) return;
    cancelAnimationFrame(selectionFrame);
    selectionFrame = requestAnimationFrame(positionSelection);
  }
  document.addEventListener("selectionchange", scheduleSelection);
  document.addEventListener("scroll", scheduleSelection, true);
  window.addEventListener("resize", scheduleSelection);
  document.addEventListener("pointerdown", event => {
    if (floating?.contains(event.target)) event.preventDefault();
    else {
      dismissed = null;
      hideSelection();
    }
  }, true);

  function closeMenus(event) {
    studio?.querySelectorAll(".fura-menu[open]").forEach(menu => {
      if (!menu.contains(event.target) ||
          (event.type === "click" && event.target.closest("button, a") &&
           !event.target.closest("[data-impact]"))) menu.open = false;
    });
  }
  document.addEventListener("click", closeMenus, true);
  document.addEventListener("focusin", closeMenus);

  // A deliberate combined action belongs only to this exact file request.
  // Failed validation, a different swap or another keystroke cancels it.
  let intent;
  function applyThen(next) {
    if (!editor?.isConnected || editor.readOnly || editor.disabled || pending ||
        sourceField.hasAttribute("data-reload-pending") || !window.FuraAuthor.studioHasDraft(sourceField)) return;
    intent = {next, source:sourceField.value};
    editor.form.requestSubmit();
    intent = null;
  }

  function submitRevision(root) {
    const form = root.querySelector("#author-studio-review");
    const button = root.querySelector('[form="author-studio-review"]');
    if (!form || button?.disabled) return;
    form.requestSubmit();
  }

  // A review URL carries only the page and an opaque fragment. Opening it
  // never replaces the visitor's editor, autosave or published file.
  function bindFeedback(root, field, restore) {
    const dialog = root.querySelector("dialog[data-feedback]");
    if (!dialog) return;
    const get = key => dialog.querySelector("[data-" + key + "]");
    const {slug, source_revision, _csrf_token} = field.form.elements;
    const linkKey = location.hash.match(/^#feedback-([a-f0-9]{32})$/)?.[1];
    const preview = get("excerpt"), compose = get("compose"), notice = get("notice");
    const comment = get("comment"), proposal = get("proposal"), share = get("share");
    let data = {}, quote = "", busy = false, rendered;
    const sourceToggle = tool("Snapshot Markdown", "code", () => {
      if (!rendered || busy) return;
      const active = sourceToggle.getAttribute("aria-pressed") !== "true";
      sourceToggle.setAttribute("aria-pressed", String(active));
      preview.replaceChildren(active ? element("pre", data.source) : rendered.cloneNode(true));
      pointTo(quote || latestQuote(), true);
    });
    sourceToggle.hidden = true;
    get("refresh").before(sourceToggle);
    const latest = () => data.proposed || data.source;
    const dirty = () => data.mine && field.value !== data.source;
    const valid = () => field.isConnected && !field.hasAttribute("data-reload-pending") &&
      !editor.disabled && !editor.readOnly;
    const element = (tag, text) => {
      const node = document.createElement(tag);
      node.textContent = text;
      return node;
    };
    function tool(label, icon, action) {
      const button = window.FuraAuthor.tool(document.createElement("button"), icon, label);
      button.type = "button";
      button.onclick = action;
      return button;
    }
    async function request(action, extra = {}) {
      const response = await fetch(field.form.action + "?feedback=1", {
        method:"POST", headers:{"X-CSRF-Token":_csrf_token.value},
        body:new URLSearchParams({mode:"feedback", action, slug:slug.value,
          source_revision:source_revision.value, thread:data.thread || "", version:data.version || "", ...extra}),
      });
      if (!response.ok) throw new Error(String(response.status));
      data = await response.json();
      if (!data.thread) data = {source:field.value, mine:true, notes:[]};
    }
    function anchor(text) {
      const usable = text && text.length <= 1000 && data.source?.includes(text);
      quote = usable ? text : "";
      get("anchor-text").hidden = !quote;
      get("anchor-text").querySelector("q").textContent = quote;
      get("suggest").hidden = !quote || data.source.indexOf(quote) !== data.source.lastIndexOf(quote);
      get("suggest").setAttribute("aria-pressed", "false");
      proposal.hidden = true;
      proposal.value = "";
      if (text && !usable) notice.textContent = "Select one phrase in the preview.";
    }
    // A draft can diverge while a reviewer has the link. Let the owner
    // explicitly map a suggestion to new text without sharing that draft.
    function compare(card, note) {
      const open = card.querySelector("textarea");
      if (open) { open.parentElement.remove(); return; }
      const current = field.value;
      const box = element("div", "");
      box.dataset.retarget = "";
      const draft = element("textarea", "");
      draft.readOnly = true;
      draft.rows = 6;
      draft.value = current;
      draft.setAttribute("aria-label", "Current draft");
      const applyHere = tool("Replace selected text", "check", () => {
        const start = draft.selectionStart, stop = draft.selectionEnd;
        if (field.value !== current || !valid() || start === stop) {
          notice.textContent = "Draft changed. Compare again.";
          return;
        }
        const next = current.slice(0, start) + note.replacement + current.slice(stop);
        run("retarget", {note:note.id}, "", {current, next});
      });
      applyHere.disabled = true;
      draft.onselect = () => { applyHere.disabled = draft.selectionStart === draft.selectionEnd; };
      box.append(element("small", "Select text to replace"), applyHere, draft);
      card.append(box);
      draft.focus();
      const start = current.indexOf(note.quote);
      if (start >= 0 && start === current.lastIndexOf(note.quote)) {
        revealRange(draft, start, start + note.quote.length);
      }
    }
    const latestQuote = () => data.notes?.findLast(note => note.state === "open" && note.quote)?.quote;
    // Highlight the exact words without inserting markup into selectable prose.
    function pointTo(phrase, reveal) {
      CSS.highlights?.delete("studio-phrase");
      if (!phrase || data.source.indexOf(phrase) !== data.source.lastIndexOf(phrase)) return;
      const walker = document.createTreeWalker(preview, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) {
        const start = node.data.indexOf(phrase);
        if (start < 0) continue;
        const range = document.createRange();
        range.setStart(node, start);
        range.setEnd(node, start + phrase.length);
        if (CSS.highlights) CSS.highlights.set("studio-phrase", new Highlight(range));
        if (reveal) {
          const rect = range.getBoundingClientRect();
          const pane = preview.getBoundingClientRect();
          preview.scrollTop += rect.top - pane.top - Math.max(0, (preview.clientHeight - rect.height) / 2);
        }
        return;
      }
    }
    function render() {
      const changed = dirty();
      compose.hidden = share.hidden = false;
      get("approve").hidden = !data.canApprove || !!data.approved || data.notes.some(n => n.state !== "dismissed");
      get("revoke").hidden = !data.mine || !data.thread;
      window.FuraAuthor.tool(share, "link", changed ? "Share new snapshot" : "Copy review link");
      notice.textContent = changed ? "Earlier snapshot · Share again to update" :
        data.approved ? "Snapshot approved by " + data.approved : "Editors with the link · 7 days";
      const list = get("notes");
      list.replaceChildren();
      if (data.proposed && field.value === data.source) {
        list.append(tool("Restore accepted changes", "restore", () => apply(data.source)));
      }
      for (const note of data.notes) {
        const card = document.createElement("section");
        const line = element("div", "");
        line.append(element("strong", note.author));
        if (note.state !== "open") {
          line.append(element("small", note.state === "dismissed" ? "Resolved" : "Accepted"));
        } else if (data.mine) {
          if (note.replacement) {
            line.append(latest() === field.value
              ? tool("Accept suggestion", "check", () => run("accept", {note:note.id, source:field.value}))
              : tool("Compare with draft", "compare", () => compare(card, note)));
          }
          line.append(tool(note.replacement ? "Dismiss suggestion" : "Resolve comment",
            note.replacement ? "close" : "check", () => run("dismiss", {note:note.id})));
        }
        card.append(line);
        if (note.quote) {
          const excerpt = element("q", note.quote);
          if (data.source.indexOf(note.quote) === data.source.lastIndexOf(note.quote)) {
            const jump = element("button", "");
            jump.type = "button";
            jump.title = "Show passage";
            jump.dataset.passage = "";
            jump.append(excerpt);
            jump.onclick = () => pointTo(note.quote, true);
            card.append(jump);
          } else card.append(excerpt);
        }
        if (note.replacement) card.append(element("ins", note.replacement));
        if (note.text) card.append(element("p", note.text));
        list.prepend(card);
      }
    }
    function apply(previous, next = data.proposed) {
      if (!valid() || field.value !== previous || !next) {
        notice.textContent = "Draft changed. Refresh before applying.";
        return;
      }
      dialog.close();
      restore(next);
      window.FuraRecovery?.flushNow();
    }
    async function copy() {
      const url = new URL("/docs/_author/studio", location.origin);
      url.searchParams.set("slug", slug.value);
      url.searchParams.set("view", "visual");
      url.hash = "feedback-" + data.thread;
      try {
        await navigator.clipboard.writeText(url.href);
        notice.textContent = "Link copied · Editors only";
      } catch {
        const box = get("url");
        box.value = url.href;
        box.hidden = false;
        box.select();
        notice.textContent = "Copy this link · Editors only";
      }
    }
    async function run(action, extra = {}, selected = "", local = null) {
      if (busy) return;
      busy = true;
      dialog.setAttribute("aria-busy", "true");
      get("url").hidden = true;
      const old = data.source;
      try {
        if (!valid()) throw new Error("409");
        if (action === "post" && !data.thread) await request("share", {source:data.source});
        await request(action, extra);
        if (!dialog.open || !field.isConnected) return;
        if (action === "accept") return apply(extra.source);
        if (action === "retarget") return apply(local.current, local.next);
        if (action === "revoke") {
          history.replaceState(history.state, "", location.pathname + location.search);
          dialog.close();
          return;
        }
        if (action === "share") {
          if (linkKey) history.replaceState(history.state, "", location.pathname + location.search);
          selected = "";
        }
        render();
        if (action === "post") {
          comment.value = "";
          anchor("");
          get("notes").scrollTop = 0;
        }
        if (old !== data.source || !preview.childNodes.length) {
          preview.textContent = "";
          anchor(selected);
          const response = await fetch(field.form.action, {
            method:"POST", headers:{"X-CSRF-Token":_csrf_token.value},
            body:new URLSearchParams({mode:"preview", source:data.source}),
          });
          rendered = response.ok ? previewBody((await response.json()).html) : null;
          preview.replaceChildren(rendered ? rendered.cloneNode(true) : element("pre", data.source));
          sourceToggle.hidden = !rendered;
          sourceToggle.setAttribute("aria-pressed", "false");
        } else if (selected) anchor(selected);
        pointTo(selected || latestQuote(), true);
        if (action === "share") await copy();
        if (selected) comment.focus();
      } catch (error) {
        if (error.message === "403" || error.message === "404") {
          preview.replaceChildren();
          rendered = null;
          sourceToggle.hidden = true;
          get("notes").replaceChildren();
          get("approve").hidden = get("revoke").hidden = share.hidden = compose.hidden = true;
          data = {thread:data.thread};
        }
        notice.textContent = ({
          403:"Editing access required.", 404:"This review link expired.",
          409:"Review changed. Refresh to compare.", 413:"Check draft size · 512 KiB limit",
          422:"Select a unique phrase and try again.", 429:"Review limit reached.",
        })[error.message] || "Couldn’t load feedback. Try again.";
      } finally {
        dialog.removeAttribute("aria-busy");
        busy = false;
      }
    }
    function open(key, selected = "") {
      if (busy) return;
      hideSelection();
      dialog.showModal();
      data = {thread:key};
      anchor("");
      sourceToggle.hidden = true;
      rendered = null;
      preview.replaceChildren();
      get("notes").replaceChildren();
      get("approve").hidden = get("revoke").hidden = true;
      notice.textContent = "Loading…";
      run(key ? "read" : "mine", {}, selected);
    }
    for (const button of root.querySelectorAll("[data-comments]")) {
      button.hidden = false;
      button.onclick = () => {
        const range = visual ? composer?.sourceRange() : [editor.selectionStart, editor.selectionEnd];
        const selected = button.closest(".fura-format-tools") && range ? editor.value.slice(...range) : "";
        open(data.thread || "", selected);
      };
    }
    dialog.onclose = () => CSS.highlights?.delete("studio-phrase");
    get("dismiss").onclick = () => dialog.close();
    get("refresh").onclick = () => run(data.thread ? "read" : "mine");
    get("revoke").onclick = () => {
      if (confirm("Revoke this link and delete its comments?")) run("revoke");
    };
    share.onclick = () => {
      if (busy || !data.source) return;
      if (section && !confirm("Share the whole draft, including other sections and metadata?")) return;
      if (data.thread && !dirty()) return copy();
      if (!data.thread || confirm("Replace the previous link and its comments with this draft?")) {
        run("share", {source:field.value});
      }
    };
    get("approve").onclick = () => run("approve");
    preview.addEventListener("mouseup", pick);
    preview.addEventListener("keyup", pick);
    preview.addEventListener("touchend", () => setTimeout(pick, 0));
    function pick() {
      const selection = getSelection();
      if (selection?.isCollapsed || !preview.contains(selection?.anchorNode) ||
          !preview.contains(selection?.focusNode)) return;
      const text = selection.toString().trim();
      if (text && proposal.hidden) {
        anchor(text);
        if (quote) pointTo(quote, false);
      }
    }
    get("unselect").onclick = () => anchor("");
    get("suggest").onclick = () => {
      proposal.hidden = !proposal.hidden;
      get("suggest").setAttribute("aria-pressed", String(!proposal.hidden));
      if (!proposal.hidden) {
        proposal.value ||= quote;
        proposal.focus();
        proposal.select();
      }
    };
    get("post").onclick = () => {
      const text = comment.value.trim(), replacement = proposal.hidden ? "" : proposal.value;
      if (data.source && (text || replacement)) run("post", {text, quote, replacement});
    };
    compose.onkeydown = event => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        get("post").click();
      }
    };
    if (linkKey) open(linkKey);
  }

  function bind() {
    dismissed = null;
    bindReader();
    const dashboard = document.querySelector("main#author-dashboard");
    window.FuraPages?.bind(dashboard);
    window.FuraRecovery?.bind(dashboard);
    const next = document.querySelector("main#author-studio-workspace");
    if (next === studio) return;
    hideSelection();
    clearTimeout(timer);
    request?.abort();
    const samePage = studio && next && studio.dataset.authorStudioSlug === next.dataset.authorStudioSlug;
    const retained = sourceField && next?.contains(sourceField);
    window.FuraImpact?.bind(next, samePage);
    projecting?.abort();
    if (!retained) {
      restoreVisual = samePage && pending && visual ? composer?.bookmark() : null;
      composer?.destroy();
      composer = null;
    }
    layout.disconnect();
    studio = next;
    editor = null;
    sourceField = studio?.querySelector("#author-studio-source");
    savedBody = null;
    writingPosition = null;
    if (!sourceField?.form || !studio.querySelector("[data-live-preview]")) return;
    previewLinks(studio.querySelector(".chirp-theme-author-studio__preview .docs-content"));
    layout.observe(studio.parentElement);
    const inline = studio.parentElement.classList.contains("fura-inline-editor");
    if (inline) {
      const back = studio.querySelector(".fura-studio-crumb a");
      back.setAttribute("aria-label", "Return to reading");
      back.title = "Return to reading";
      back.href = location.href;
      back.onclick = event => {
        if (!directClick(event)) return;
        event.preventDefault();
        handoff("reader", sourceField.form.elements.source_revision.value, readerPosition);
        location.reload();
      };
      studio.querySelector("[data-return-page]")?.remove();
    } else {
      const revision = sourceField.form.elements.source_revision.value;
      if (!samePage) readerPosition = takePosition("studio", revision);
      studio.querySelector("[data-return-page]")?.addEventListener("click", event => {
        if (directClick(event) && !event.currentTarget.hash) handoff("reader", revision, readerPosition);
      });
    }
    studio.querySelector('label[for="author-studio-source"]').hidden = true;
    if (!retained) suffix = "";
    if (!samePage) {
      section = null;
      pending = null;
      const area = inline ? "visual" : new URLSearchParams(location.search).get("view");
      visual = area === "visual" && !!studio.querySelector("#studio-visual");
      bodyOnly = visual || area === "body";
      live = !bodyOnly;
      // Reader and library entry favors prose. Existing source links keep
      // their side-by-side view, including on a workspace refresh.
      mode = bodyOnly ? "write" : "split";
    }
    studio.querySelectorAll(".fura-studio-modes, .fura-format-tools, .fura-writing-footer").forEach(el => el.hidden = false);
    const toggle = studio.querySelector("[data-live-preview]");
    toggle.parentElement.hidden = false;
    toggle.checked = live;
    studio.addEventListener("click", event => {
      const button = event.target.closest("button");
      if (button?.dataset.editArea && !editor.readOnly && !editor.disabled) {
        if (mode === "preview") setView("write");
        const nextArea = button.dataset.editArea;
        const offset = prefix.length;
        const range = visual ? composer?.sourceRange() : [editor.selectionStart, editor.selectionEnd];
        if (section && nextArea === "source") wholePage(false);
        else setArea(nextArea !== "source", nextArea === "visual");
        if (range) {
          const [start, end] = range.map(n => Math.max(0, n + offset - prefix.length));
          if (!visual) revealRange(editor, start, end);
          else if (composer) composer.jump(start, end);
          else editor.setSelectionRange(start, end);
        }
        if (visual) composer?.focus();
        remember();
      }
      if (button?.hasAttribute("data-whole-page") && !editor.readOnly && !editor.disabled) {
        if (mode === "preview") setView("write");
        wholePage();
      }
      if (button?.hasAttribute("data-submit-draft")) applyThen(submitRevision);
      if (button?.dataset.visualAction) composer?.format(button.dataset.visualAction);
      if (button?.dataset.format) {
        hideSelection();
        if (visual) {
          composer?.format(button.dataset.format);
          // A mark can recreate the DOM selection. Keep the palette dismissed
          // until the writer makes a new selection.
          dismissed = selectionKey();
        } else format(button.dataset.format);
      }
      if (button?.dataset.studioView) {
        const target = button.dataset.studioView;
        if (target === "preview" || (target === "split" && mode !== "split")) {
          live = toggle.checked = true;
        }
        setView(target === "split" && mode === "split" ? "write" : target);
        if (mode === "preview") studio.querySelector('[data-studio-view="write"]').focus();
        if (mode === "split") studio.querySelector(".fura-page-options summary").focus();
        if (mode === "write") {
          if (visual) composer?.focus();
          else editor.focus({preventScroll: true});
        }
      }
    });
    studio.addEventListener("input", event => {
      if (event.target !== editor) return;
      if (bodyOnly) {
        sourceField.value = prefix + editor.value + suffix;
        sourceField.dispatchEvent(new Event("input", {bubbles: true}));
      }
      update();
    });
    studio.addEventListener("change", event => {
      if (event.target === toggle) {
        live = toggle.checked;
        schedulePreview();
      } else if (event.target.matches("[data-studio-outline]") && event.target.value) {
        event.target.closest("details").open = false;
        const start = Number(event.target.value);
        event.target.selectedIndex = 0;
        if (studio.dataset.view === "preview") setView("write");
        if (visual) return composer?.jump(start);
        editor.focus();
        editor.setSelectionRange(start, start);
        // Scroll to the caret even when the textarea is already focused.
        editor.blur();
        editor.focus();
      }
    });
    if (studio.dataset.authorStudioMode === "edit" && studio.querySelector("[data-author-studio-saved]")) {
      const url = new URL(location.href);
      if (url.searchParams.has("new")) {
        url.searchParams.delete("new");
        url.searchParams.delete("title");
        url.searchParams.delete("profile");
        history.replaceState(history.state, "", url);
      }
    }
    const saved = studio.querySelector("[data-author-studio-saved]");
    openSection(saved, retained);
    const rich = visual;
    setArea(bodyOnly);
    setView(mode);
    const explicit = !!(anchorPoint || readerPosition?.range || new URLSearchParams(location.search).has("range"));
    if (!samePage && (section || readerPosition?.range)) focusSection(readerPosition?.range);
    if (rich) setArea(true, true);
    function restoreDraft(source) {
      sourceField.value = source;
      if (section && (!source.startsWith(section.before) || !source.endsWith(suffix) ||
          source.length < section.before.length + suffix.length)) wholePage(false);
      else {
        const saved = !explicit && recall();
        const area = saved ? saved.area : editArea();
        if (saved && area === "visual") restoreVisual = saved;
        setArea(area !== "source", area === "visual");
        if (saved && !visual) {
          editor.focus({preventScroll:true});
          editor.setSelectionRange(saved.from, saved.to, saved.direction);
          editor.scrollTop = saved.top;
        }
      }
      setView("write");
      sourceField.dispatchEvent(new Event("input", {bubbles: true}));
    }
    window.FuraRecovery?.bind(studio, restoreDraft);
    bindFeedback(studio, sourceField, restoreDraft);
    if (samePage && pending) {
      editor.setSelectionRange(pending.start, pending.end);
      editor.scrollTop = pending.scroll;
      if (pending.focus) editor.focus({preventScroll: true});
      const action = pending.approved;
      pending = null;
      if (saved && action && action.source === sourceField.value) {
        const root = studio;
        queueMicrotask(() => {
          if (studio === root && root.isConnected && sourceField.value === action.source &&
              !sourceField.hasAttribute("data-reload-pending") && !window.FuraAuthor.studioHasDraft(sourceField)) {
            action.next(root);
          }
        });
      }
    }
  }

  document.addEventListener("keydown", event => {
    if (studio?.querySelector("dialog[open]")) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") event.preventDefault();
      return;
    }
    const menu = studio?.querySelector(".fura-menu[open]");
    if (event.key === "Escape" && floating) {
      dismissed = selectionKey();
      hideSelection();
      event.preventDefault();
      return;
    }
    if (event.key === "Escape" && menu) {
      menu.open = false;
      menu.querySelector("summary").focus();
      event.preventDefault();
      return;
    }
    if (event.key === "Escape" && studio?.closest(".fura-inline-editor") && !event.defaultPrevented &&
        !studio.querySelector("dialog[open]")) {
      studio.querySelector(".fura-studio-crumb a").click();
      return;
    }
    if (event.key === "Escape" && section && editor?.isConnected &&
        (!window.FuraAuthor.studioHasDraft(sourceField) || window.FuraRecovery?.isSaved(sourceField)) &&
        !event.defaultPrevented &&
        !document.querySelector("dialog[open]")) {
      studio.querySelector("[data-return-page]")?.click();
      return;
    }
    if (!editor?.isConnected || (!event.ctrlKey && !event.metaKey) || event.altKey) return;
    const key = event.key.toLowerCase();
    if (key === "s") {
      event.preventDefault();
      if (!editor.readOnly && !editor.disabled) window.FuraRecovery?.flushNow();
    } else if (event.target === editor && ["b", "i", "k"].includes(key)) {
      event.preventDefault();
      format({b: "bold", i: "italic", k: "link"}[key]);
    }
  });
  document.addEventListener("htmx:before:request", event => {
    if (!editor?.isConnected) return;
    const ctx = event.detail.ctx;
    if (ctx.sourceElement !== editor.form) {
      if (ctx.target?.contains(studio) && ctx.target !== studio &&
          window.FuraAuthor.studioHasDraft(sourceField) && !window.FuraRecovery?.isSaved(sourceField) &&
          !window.confirm("Leave this page and discard unsaved changes?")) {
        event.preventDefault();
      }
      return;
    }
    if (editor.readOnly || editor.disabled) {
      event.preventDefault();
      return;
    }
    pending = {intent, ctx, start: editor.selectionStart, end: editor.selectionEnd, scroll: editor.scrollTop,
      focus: document.activeElement === editor || (visual && composer?.owns(document.activeElement))};
    editor.readOnly = true;
    const status = studio.querySelector(".fura-save-state");
    delete status.dataset.error;
    delete status.dataset.unsaved;
    status.textContent = "Applying…";
  });
  document.addEventListener("htmx:before:swap", event => {
    const ctx = event.detail.ctx;
    if (!editor || ctx.target !== studio) return;
    // Validation and revision conflicts return a full workspace with the
    // draft intact. Never swap an expired session, login or JSON error into it.
    const response = document.createElement("template");
    response.innerHTML = ctx.text || "";
    if (pending?.ctx === ctx && ctx.response?.status === 200 &&
        response.content.querySelector("#author-studio-workspace [data-author-studio-saved]")) {
      pending.approved = pending.intent;
    }
    if (!response.content.querySelector("#author-studio-workspace")) {
      ctx.swap = "none";
      event.preventDefault();
    }
  });
  document.addEventListener("htmx:finally:request", event => {
    const ctx = event.detail.ctx;
    if (!editor?.isConnected || ctx.sourceElement !== editor.form) return;
    pending = null;
    editor.readOnly = false;
    const denied = [401, 403].includes(ctx.response?.status);
    const status = studio.querySelector(".fura-save-state");
    status.dataset.error = "";
    status.textContent = denied
      ? "Apply failed · check your access and retry"
      : "Apply failed · check your connection and retry";
  });
  // Tab-local coordinates keyed to the exact acknowledged private copy.
  // Neither Markdown nor the selected text belongs in browser storage.
  function positionKey(copy, area) {
    return "fura-position:" + copy + ":" + (section?.start ?? "page") + ":" + area;
  }
  function editArea() {
    return visual ? "visual" : bodyOnly ? "body" : "source";
  }
  function remember() {
    if (!editor?.isConnected || !window.FuraRecovery?.isSaved(sourceField)) return;
    const copy = window.FuraRecovery.version();
    if (!copy || (visual && !composer)) return;
    const {from, to, top} = visual ? composer.bookmark() :
      {from:editor.selectionStart, to:editor.selectionEnd, top:editor.scrollTop};
    try {
      const area = editArea();
      const key = positionKey(copy.id, area);
      sessionStorage.setItem("fura-area:" + copy.id, area);
      sessionStorage.setItem(key, JSON.stringify([copy.version, from, to,
        writingPosition?.top ?? top, editor.selectionDirection]));
      // The area belongs to this history entry. A new URL with an explicit
      // view must not inherit a previous tab's choice of Markdown vs visual.
      if (history.state?.furaDraftArea !== area && !studio.closest(".fura-inline-editor")) {
        history.replaceState({...history.state, furaDraftArea:area}, "");
      }
    } catch { /* Private browsing may disable session storage. */ }
  }
  function recall() {
    const copy = window.FuraRecovery?.version();
    if (!copy) return null;
    try {
      const last = history.state?.furaDraftArea;
      const reuse = ["visual", "body", "source"].includes(last) && !studio.closest(".fura-inline-editor");
      const area = reuse ? last : editArea();
      const [revision, from, to, top, direction] = JSON.parse(sessionStorage.getItem(positionKey(copy.id, area)) || "[]");
      if (revision !== copy.version || ![from, to, top].every(n => Number.isFinite(n) && n >= 0) ||
          !Number.isInteger(from) || !Number.isInteger(to) || from > to) return null;
      return {area, from, to, top, direction, focused:true};
    } catch { return null; }
  }
  window.addEventListener("pagehide", remember);
  document.addEventListener("visibilitychange", () => { if (document.hidden) remember(); });
  window.FuraStudio = {bind, remember, applyThen};
})();
