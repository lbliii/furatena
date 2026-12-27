/* Studio review is a read-only comparison until the writer explicitly confirms.
   The opening buffer lives only in this tab through same-page workspace swaps. */
(function () {
  "use strict";
  let opening;

  function el(tag, text) {
    const item = document.createElement(tag);
    if (text != null) item.textContent = text;
    return item;
  }

  // Match runs inside short replacement lines so two edits don't paint
  // the unchanged sentence between them. Long lines retain the line diff.
  function wordDiff(old, next) {
    if (old.length !== 1 || next.length !== 1 || !old[0] || !next[0]) return null;
    if (old[0].length + next[0].length > 8000) return null;
    const [a, b] = [old, next].map(([line]) => line.match(/\s*\S+|\s+$/g));
    if (a.length * b.length > 100000) return null;
    const lengths = Array.from({length:a.length + 1}, () => new Uint16Array(b.length + 1));
    for (let i = a.length - 1; i >= 0; i--) {
      for (let k = b.length - 1; k >= 0; k--) {
        lengths[i][k] = a[i] === b[k] ? 1 + lengths[i + 1][k + 1] :
          Math.max(lengths[i + 1][k], lengths[i][k + 1]);
      }
    }
    const left = el("span"), right = el("span");
    let i = 0, k = 0;
    while (i < a.length || k < b.length) {
      if (a[i] === b[k]) {
        left.append(a[i++]);
        right.append(b[k++]);
      } else if (k === b.length || (i < a.length && lengths[i + 1][k] >= lengths[i][k + 1])) {
        left.append(el("mark", a[i++]));
      } else {
        right.append(el("mark", b[k++]));
      }
    }
    return [left, right];
  }

  function excerpt(field, content) {
    if (field.name === "Snippet" && Array.from(content.textContent).length === 240) {
      content.classList.add("fura-excerpt-limit");
      content.title = "Search snippet limit · 240 characters";
    }
    return content;
  }

  function fieldRow(field, changed) {
    const row = el("div");
    row.className = "fura-impact-field";
    row.append(el("strong", field.name));
    if (!changed) {
      row.append(excerpt(field, el("p", field.after)));
      return row;
    }
    for (const [old, next] of field.edits || [[
      field.before == null ? [] : [field.before], field.after == null ? [] : [field.after],
    ]]) {
      const words = wordDiff(old, next);
      for (const [lines, side, tag, sign] of [[old, 0, "del", "−"], [next, 1, "ins", "+"]]) {
        if (!lines.length) continue;
        const content = words?.[side] || el("span", lines.join("\n") || "(empty)");
        const part = el(tag);
        part.append(el("span", sign), excerpt(field, content));
        row.append(part);
      }
    }
    return row;
  }

  function summary(surface, changes, snapshot) {
    if (surface.state === "Updated") return changes === 1 ? "1 field" : changes + " fields";
    if (!snapshot || surface.state !== "Unchanged") return surface.state;
    if (surface.name === "Website") return surface.fields.find(f => f.name === "Address").after;
    const search = surface.name === "Search";
    const count = surface.fields.filter(({name}) => search ?
      name.startsWith("#") || name === "Introduction" : name.startsWith("Retrieval · ")).length;
    if (!count) return "Included";
    return count + (search ? " section" : " chunk") + (count === 1 ? "" : "s");
  }

  function draw(host, surfaces, snapshot) {
    host.replaceChildren();
    for (const surface of surfaces) {
      const row = el("div");
      const toggle = el("button");
      toggle.type = "button";
      const panel = el("div");
      const changes = surface.fields.filter(field => field.before !== field.after);
      const fields = changes.length ? changes : surface.fields;
      const icon = {Website:"monitor", Search:"search", AI:"sparkle"}[surface.name];
      toggle.className = "fura-impact-row";
      const status = summary(surface, changes.length, snapshot);
      toggle.append(window.FuraAuthor.icon(icon) || "", el("span", surface.name), el("small", status));
      toggle.dataset.effect = surface.state;
      toggle.disabled = !fields.length;
      panel.hidden = true;
      panel.id = "impact-" + surface.name;
      toggle.setAttribute("aria-controls", panel.id);
      toggle.setAttribute("aria-expanded", "false");
      toggle.onclick = () => {
        if (!panel.childElementCount) {
          for (const field of fields) panel.append(fieldRow(field, changes.length > 0));
        }
        panel.hidden = !panel.hidden;
        toggle.setAttribute("aria-expanded", String(!panel.hidden));
      };
      row.append(toggle, panel);
      host.append(row);
    }
  }

  function bind(studio, samePage) {
    const panel = studio?.querySelector("[data-impact]");
    if (!panel) { opening = null; return; }
    const menu = panel.closest("details");
    const field = studio.querySelector("#author-studio-source");
    const form = field.form;
    const revision = form.elements.source_revision.value;
    if (!samePage || opening == null) opening = field.defaultValue;
    const find = key => panel.querySelector("[data-" + key + "]");
    const message = find("impact-message");
    const list = find("surfaces");
    const change = find("change-visibility");
    const back = find("impact-back");
    const plan = find("impact-plan");
    const apply = find("impact-apply");
    const token = form.elements._csrf_token.value;
    const slug = form.elements.slug.value;
    const direct = studio.dataset.fileVisibility === "draft" && !studio.querySelector("#author-studio-review");
    menu.toggleAttribute("data-direct", direct);
    let request, operation, compared, projection, applying = false;
    panel.hidden = menu.hidden = false;

    const stale = () => !field.isConnected || field.hasAttribute("data-reload-pending") ||
      form.elements.source_revision.value !== revision;
    const dirty = () => window.FuraAuthor.studioHasDraft(field);
    function reset() {
      request?.abort();
      list.replaceChildren();
      change.hidden = true;
      menu.removeAttribute("data-confirming");
    }
    async function compare(action = "edit") {
      const returning = action === "edit" && menu.hasAttribute("data-confirming");
      reset();
      panel.parentElement.scrollTop = 0;
      const source = field.value;
      const baseline = action === "edit" && !dirty() && opening !== field.defaultValue ? opening : "";
      find("comparison").textContent = action !== "edit" ? "Visibility change" :
        dirty() ? "Draft changes" : baseline ? "Changes since opening" : "What readers see";
      if (stale() || (action === "unpublish" && dirty())) {
        message.textContent = "Page changed. Reopen review.";
        return;
      }
      const controller = new AbortController();
      request = controller;
      message.textContent = "Comparing…";
      try {
        const response = await fetch(form.action + "?impact=1", {
          method:"POST", signal:controller.signal, headers:{"X-CSRF-Token":token},
          body:new URLSearchParams({mode:"preview", projection:"impact", operation:action,
            source_revision:revision, slug, source, baseline}),
        });
        const data = await response.json();
        if (controller.signal.aborted || !menu.open || !studio.isConnected) return;
        if (!response.ok) {
          message.textContent = data.error || "Review unavailable. Check access and retry.";
          return;
        }
        if (stale() || field.value !== source || revision !== data.revision) {
          message.textContent = "Page changed. Reopen review.";
          return;
        }
        const confirming = action !== "edit";
        const isPublic = data.visibility === "public";
        operation = isPublic ? "unpublish" : "publish";
        if (confirming && action !== operation) {
          message.textContent = "Visibility changed. Reopen review.";
          return;
        }
        compared = source;
        projection = JSON.stringify(data.surfaces);
        menu.toggleAttribute("data-confirming", confirming);
        apply.disabled = false;
        if (confirming) find("comparison").textContent = isPublic ? "Make this a draft?" : "Make this page public?";
        message.textContent = !confirming ? "" : isPublic ?
          "Readers will lose access after the next deployment." :
          (dirty() ? "This saves your edits. " : "") + "Readers will see this page after the next deployment.";
        draw(list, data.surfaces, !confirming && !dirty() && !baseline);
        change.hidden = dirty() && isPublic;
        back.hidden = !confirming || direct;
        apply.hidden = !confirming;
        plan.hidden = confirming || (dirty() && isPublic) || !["public", "draft"].includes(data.visibility);
        find("visibility-note").textContent = confirming ? "Local file only" :
          (isPublic ? "Public page" : "Draft page");
        window.FuraAuthor.tool(plan, isPublic ? "unpublish" : "rocket",
          isPublic ? "Review unpublishing" : "Review publishing");
        apply.textContent = isPublic ? "Make draft" : "Make public";
        if (confirming && !direct) back.focus();
        else if (returning) plan.focus();
      } catch {
        if (!controller.signal.aborted) message.textContent = "Review unavailable. Reopen to retry.";
      }
    }

    plan.onclick = () => compare(operation);
    back.onclick = () => compare();
    find("impact-close").onclick = () => {
      menu.open = false;
      menu.querySelector("summary").focus();
    };
    menu.ontoggle = () => {
      if (menu.open && !applying) {
        // Show the publication diff directly for local drafts. A configured
        // review workflow always opens on the submission options first.
        compare(direct ? "publish" : "edit");
      }
      else reset();
    };
    field.addEventListener("input", () => {
      if (!menu.open) return;
      reset();
      message.textContent = "Edits changed. Reopen review.";
    });

    apply.onclick = () => {
      if (applying || !menu.hasAttribute("data-confirming")) return;
      if (stale() || field.value !== compared) {
        reset();
        message.textContent = "Page changed. Reopen review.";
        return;
      }
      if (dirty()) {
        if (operation !== "publish") return;
        const expected = projection;
        menu.open = false;
        window.FuraStudio.applyThen(root => transition(root, "publish", expected));
      } else {
        applying = true;
        transition(studio, operation).finally(() => { applying = false; });
      }
    };
  }

  async function transition(studio, operation, expected) {
    const field = studio.querySelector("#author-studio-source");
    const form = field.form;
    const revision = form.elements.source_revision.value;
    const slug = form.elements.slug.value;
    const headers = {"X-CSRF-Token":form.elements._csrf_token.value};
    const status = studio.querySelector(".fura-save-state");
    const message = studio.querySelector("[data-impact-message]");
    const stale = () => !studio.isConnected || field.hasAttribute("data-reload-pending") ||
      window.FuraAuthor.studioHasDraft(field) || form.elements.source_revision.value !== revision;
    const fail = text => {
      status.dataset.error = "";
      status.textContent = text;
      if (message) message.textContent = text;
      studio.querySelector("[data-impact-apply]")?.setAttribute("disabled", "");
    };
    studio.inert = true;
    if (message) message.textContent = "Updating…";
    try {
      if (expected) {
        // Recompute against the committed revision before issuing the separate
        // visibility request. The transition endpoint checks that revision again.
        status.textContent = "Checking…";
        const check = await fetch(form.action + "?impact=1", {
          method:"POST", headers,
          body:new URLSearchParams({mode:"preview", projection:"impact", operation,
            source_revision:revision, slug, source:field.value}),
        });
        const data = check.ok && await check.json();
        if (!data || data.revision !== revision || data.visibility !== "draft" ||
            JSON.stringify(data.surfaces) !== expected) {
          return fail("File updated. Review changes again before publishing.");
        }
      }
      if (stale()) return fail("Page changed. Reopen review.");
      status.textContent = "Updating…";
      const response = await fetch("/docs/_author/transition", {
        method:"POST", headers,
        body:new URLSearchParams({slug, source_revision:revision, operation,
          dry_run:"false", confirmed:"true", return_to:"studio"}),
      });
      if (!response.ok || !(await response.json()).ok) {
        return fail(response.status === 409 ? "Page changed. Reload before publishing." :
          "Visibility update failed. Check access and retry.");
      }
      if (!stale()) {
        if (studio.closest(".fura-inline-editor")) return location.reload();
        const url = new URL(location.href);
        for (const key of ["section", "revision", "range", "new", "profile"]) url.searchParams.delete(key);
        url.searchParams.set("slug", slug);
        location.replace(url);
      }
    } catch {
      fail("Update unverified. Reload to check visibility.");
    } finally {
      studio.inert = false;
    }
  }

  window.FuraImpact = {bind};
})();

// The preview belongs to the open review, not browser history. Recheck the
// reviewed revisions on navigation and never run projected scripts or forms.
document.addEventListener("fura:release-preview", ({detail: {pages, button, load}}) => {
  const host = button.closest("#author-dashboard");
  if (!host || !pages.length || host.querySelector("[data-site-preview]")) return;
  const dialog = document.createElement("dialog");
  dialog.setAttribute("aria-label", "Site preview");
  dialog.dataset.sitePreview = "";
  const bar = document.createElement("header");
  function action(icon, label, run) {
    const control = window.FuraAuthor.tool(document.createElement("button"), icon, label);
    control.type = "button";
    control.onclick = run;
    bar.append(control);
    return control;
  }
  const stack = [];
  let current, request;
  const back = action("arrow-left", "Back in preview", () => show(stack.at(-1), true));
  const picker = document.createElement("select");
  picker.setAttribute("aria-label", "Preview page");
  for (const page of pages) picker.add(new Option(page.title, page.url));
  picker.onchange = () => show({path: picker.value});
  bar.append(picker);
  const phone = action("phone", "Phone width", () => {
    phone.setAttribute("aria-pressed", String(dialog.toggleAttribute("data-phone")));
  });
  phone.setAttribute("aria-pressed", "false");
  action("close", "Close preview", () => dialog.close());
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-same-origin");
  frame.setAttribute("referrerpolicy", "no-referrer");
  frame.title = "Proposed site";
  dialog.append(bar, status, frame);
  host.append(dialog);
  dialog.onclose = () => {
    request?.abort();
    dialog.remove();
    if (button.isConnected) button.focus();
  };

  function display(page, destination) {
    const routes = new Set(page.paths);
    const doc = document.implementation.createHTMLDocument("");
    doc.documentElement.innerHTML = page.html;
    doc.querySelectorAll("script,base,iframe,object,embed,meta[http-equiv],link:not([rel=stylesheet])")
      .forEach(el => el.remove());
    for (const el of doc.querySelectorAll("img,source,video,audio,link")) {
      el.removeAttribute("srcset");
      const url = el.getAttribute(el.localName === "link" ? "href" : "src");
      if (url && URL.parse(url, location.origin)?.origin !== location.origin) el.remove();
    }
    for (const el of doc.querySelectorAll("input,button,textarea,select")) el.disabled = true;
    const base = new URL(page.url, location.origin);
    for (const link of doc.querySelectorAll("a[href]")) {
      const url = URL.parse(link.getAttribute("href"), base);
      link.removeAttribute("target");
      link.removeAttribute("download");
      link.removeAttribute("ping");
      link.removeAttribute("href");
      if (url?.origin !== location.origin || !routes.has(url.pathname)) {
        link.setAttribute("aria-disabled", "true");
        continue;
      }
      link.setAttribute("href", "#");
      link.dataset.previewPath = url.pathname;
      link.dataset.previewHash = url.hash;
    }
    for (const key of ["theme","style"]) {
      const value = document.documentElement.dataset[key];
      if (value) doc.documentElement.dataset[key] = value;
    }
    frame.onload = () => {
      const body = frame.contentDocument;
      if (!body || current !== destination) return;
      status.hidden = true;
      frame.hidden = false;
      const jump = hash => {
        if (!hash) return frame.contentWindow.scrollTo(0, destination.scroll || 0);
        let id = hash.slice(1);
        try { id = decodeURIComponent(id); } catch { /* Keep literal percent signs. */ }
        body.getElementById(id)?.scrollIntoView();
      };
      body.addEventListener("click", event => {
        const link = event.target.closest("a[data-preview-path]");
        if (!link) return;
        event.preventDefault();
        const {previewPath: path, previewHash: hash} = link.dataset;
        if (path === page.url) jump(hash);
        else show({path, hash});
      });
      body.addEventListener("keydown", e => { if (e.key === "Escape") dialog.close(); });
      jump(destination.scroll == null ? destination.hash : "");
    };
    frame.srcdoc = "<!doctype html>" + doc.documentElement.outerHTML;
  }

  async function show(destination, returning = false) {
    if (!destination) return;
    request?.abort();
    request = new AbortController();
    const {signal} = request;
    if (current && !frame.hidden) current.scroll = frame.contentWindow.scrollY;
    frame.hidden = true;
    status.textContent = "Loading preview…";
    status.hidden = false;
    back.disabled = true;
    try {
      const page = await load(destination.path, signal);
      if (signal.aborted || !dialog.open) return;
      if (!page.html || page.url !== destination.path) throw new Error("Page unavailable in preview.");
      display(page, destination);
      if (returning) stack.pop();
      else if (current) stack.push(current);
      current = destination;
      picker.querySelector("[data-linked]")?.remove();
      if (!pages.some(p => p.url === page.url)) {
        const option = new Option(page.title, page.url);
        option.dataset.linked = "";
        picker.add(option);
      }
      picker.value = page.url;
      picker.title = page.title;
    } catch (error) {
      if (signal.aborted) return;
      status.textContent = error.message || "Preview unavailable.";
      if (current) {
        picker.value = current.path;
        frame.hidden = false;
      }
    } finally {
      if (!signal.aborted) back.disabled = !stack.length;
    }
  }
  back.disabled = true;
  dialog.showModal();
  show({path: pages[0].url});
});
