/* Progressive editing controls. Keep unsaved content in the textarea only. */
(function () {
  "use strict";
  const narrow = window.matchMedia("(max-width: 760px)");
  let studio;
  let editor;
  let sourceField;
  let prefix;
  let bodyOnly;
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

  function setArea(body) {
    bodyOnly = body;
    const profileView = studio.querySelector('input[name="view"]');
    if (profileView) profileView.value = body ? "body" : "source";
    const field = studio.querySelector("#author-studio-body");
    sourceField.hidden = body;
    field.hidden = !body;
    prefix = body ? frontmatter(sourceField.value) : "";
    const text = sourceField.value.slice(prefix.length);
    if (body && field.value !== text) field.value = text;
    editor = body ? field : sourceField;
    studio.querySelectorAll("[data-edit-area]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.editArea === (body ? "body" : "source")));
    });
    update();
  }

  function setView(view) {
    mode = view;
    const active = view === "split" && narrow.matches ? "write" : view;
    studio.dataset.view = active;
    studio.querySelectorAll("[data-studio-view]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.studioView === active));
    });
    if (active !== "write") schedulePreview();
  }

  // Never activate links, resource loads, form controls or htmx attributes
  // from a draft. Keep the original saved preview intact for comparison.
  function previewBody(html) {
    const template = document.createElement("template");
    template.innerHTML = html;
    template.content.querySelectorAll(".code-header-inline, button").forEach(el => el.remove());
    const allowed = /^(P|BR|HR|EM|STRONG|S|A|UL|OL|LI|BLOCKQUOTE|PRE|CODE|SPAN|DIV|SECTION|ASIDE|H[1-6]|TABLE|THEAD|TBODY|TR|TD|TH|DL|DT|DD|SUP|SUB|MARK)$/;
    for (const el of template.content.querySelectorAll("*")) {
      if (!allowed.test(el.tagName)) {
        el.replaceWith(el.textContent || el.getAttribute("alt") || "");
        continue;
      }
      for (const attr of el.getAttributeNames()) el.removeAttribute(attr);
    }
    return template.content;
  }

  function schedulePreview() {
    clearTimeout(timer);
    request?.abort();
    const panel = studio.querySelector(".chirp-theme-author-studio__preview");
    const label = panel.querySelector("[data-preview-state]");
    const body = panel.querySelector(".docs-content");
    const composing = studio.dataset.authorStudioMode === "create";
    if (!live || (!composing && !window.FuraAuthor.studioHasDraft(sourceField))) {
      if (savedBody) body.replaceChildren(savedBody);
      savedBody = null;
      label.textContent = composing ? "Draft title" : "Saved preview";
      return;
    }
    if (studio.dataset.view === "write") return;
    label.textContent = "Updating…";
    timer = setTimeout(async () => {
      const controller = new AbortController();
      request = controller;
      try {
        const response = await fetch("/docs/_author/studio/save", {
          method: "POST",
          signal: controller.signal,
          headers: {"X-CSRF-Token": editor.form.elements._csrf_token.value},
          body: new URLSearchParams({mode: "preview", source: sourceField.value}),
        });
        if (!response.ok) throw new Error(String(response.status));
        const data = await response.json();
        if (controller.signal.aborted || !body.isConnected) return;
        const fragment = previewBody(data.html);
        if (!savedBody) {
          savedBody = document.createDocumentFragment();
          savedBody.append(...body.childNodes);
        }
        body.replaceChildren(fragment);
        label.textContent = "Draft preview";
      } catch (error) {
        if (!controller.signal.aborted) {
          label.textContent = error.message === "413" ? "Preview limit exceeded · 512 KiB" : "Preview out of date · edit to retry";
        }
      }
    }, 300);
  }

  function update() {
    const dirty = window.FuraAuthor.studioHasDraft(sourceField);
    const status = studio.querySelector(".fura-save-state");
    status.textContent = dirty ? "Unsaved changes" :
      studio.dataset.authorStudioMode === "create" ? "New draft" : "Saved";
    status.dataset.unsaved = String(dirty);
    if (dirty) status.removeAttribute("data-author-studio-saved");
    const source = sourceField.value;
    const content = bodyOnly ? editor.value : source.slice(frontmatter(source).length);
    const words = content.match(/[\p{L}\p{N}]+/gu)?.length || 0;
    studio.querySelector("[data-writing-stats]").textContent = words + (words === 1 ? " word" : " words");
    const outline = studio.querySelector("[data-studio-outline]");
    outline.length = 1;
    let fence;
    let start = source.length - content.length - prefix.length;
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

  function bind() {
    const next = document.querySelector("main#author-studio-workspace");
    if (next === studio) return;
    clearTimeout(timer);
    request?.abort();
    const samePage = studio && next && studio.dataset.authorStudioSlug === next.dataset.authorStudioSlug;
    studio = next;
    editor = null;
    sourceField = studio?.querySelector("#author-studio-source");
    savedBody = null;
    if (!sourceField?.form || !studio.querySelector("[data-live-preview]")) return;
    studio.querySelector('label[for="author-studio-source"]').hidden = true;
    if (!samePage) {
      pending = null;
      bodyOnly = new URLSearchParams(location.search).get("view") === "body";
      live = false;
      // Reader and library entry favors prose. Existing source links keep
      // their side-by-side view, including on a workspace refresh.
      mode = bodyOnly ? "write" : "split";
    }
    studio.querySelectorAll(".fura-studio-modes, .fura-format-tools, .fura-writing-footer").forEach(el => el.hidden = false);
    const toggle = studio.querySelector("[data-live-preview]");
    toggle.parentElement.hidden = false;
    toggle.checked = live;
    studio.querySelector("[data-save-shortcut]").textContent =
      (/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ S" : "Ctrl S") + " to save";
    studio.addEventListener("click", event => {
      const button = event.target.closest("button");
      if (button?.dataset.editArea && !editor.readOnly && !editor.disabled) {
        setArea(button.dataset.editArea === "body");
        editor.focus();
      }
      if (button?.dataset.format) format(button.dataset.format);
      if (button?.dataset.studioView) {
        if (button.dataset.studioView === "preview") live = toggle.checked = true;
        setView(button.dataset.studioView);
        if (mode === "write") editor.focus({preventScroll: true});
      }
    });
    studio.addEventListener("input", event => {
      if (event.target !== editor) return;
      if (bodyOnly) {
        sourceField.value = prefix + editor.value;
        sourceField.dispatchEvent(new Event("input", {bubbles: true}));
      }
      update();
    });
    studio.addEventListener("change", event => {
      if (event.target === toggle) {
        live = toggle.checked;
        schedulePreview();
      } else if (event.target.matches("[data-studio-outline]") && event.target.value) {
        const start = Number(event.target.value);
        event.target.selectedIndex = 0;
        if (studio.dataset.view === "preview") setView("write");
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
    setArea(bodyOnly);
    setView(mode);
    if (samePage && pending) {
      editor.setSelectionRange(pending.start, pending.end);
      editor.scrollTop = pending.scroll;
      if (pending.focus) editor.focus({preventScroll: true});
      pending = null;
    }
  }

  document.addEventListener("keydown", event => {
    if (!editor?.isConnected || (!event.ctrlKey && !event.metaKey) || event.altKey) return;
    const key = event.key.toLowerCase();
    if (key === "s") {
      event.preventDefault();
      if (!editor.readOnly && !editor.disabled) editor.form.requestSubmit();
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
          window.FuraAuthor.studioHasDraft(sourceField) &&
          !window.confirm("Leave this page and discard unsaved changes?")) {
        event.preventDefault();
      }
      return;
    }
    if (editor.readOnly || editor.disabled) {
      event.preventDefault();
      return;
    }
    pending = {start: editor.selectionStart, end: editor.selectionEnd, scroll: editor.scrollTop,
      focus: document.activeElement === editor};
    editor.readOnly = true;
    studio.querySelector(".fura-save-state").textContent = "Saving…";
  });
  document.addEventListener("htmx:before:swap", event => {
    const ctx = event.detail.ctx;
    if (!editor || ctx.target !== studio) return;
    // Validation and revision conflicts return a full workspace with the
    // draft intact. Never swap an expired session, login or JSON error into it.
    const response = document.createElement("template");
    response.innerHTML = ctx.text || "";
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
    studio.querySelector(".fura-save-state").textContent = denied
      ? "Save failed · check your access and retry"
      : "Save failed · check your connection and retry";
  });
  narrow.addEventListener("change", () => { if (editor?.isConnected && mode) setView(mode); });
  window.FuraStudio = {bind};
})();
