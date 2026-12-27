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
    let request, operation, applying = false;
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
        dirty() ? "Saved → Edits" : baseline ? "Opened → Saved" : "Public output";
      if (stale() || (action !== "edit" && dirty())) {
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
        menu.toggleAttribute("data-confirming", confirming);
        apply.disabled = false;
        if (confirming) find("comparison").textContent = isPublic ? "Public → Draft" : "Draft → Public";
        message.textContent = "";
        draw(list, data.surfaces, !confirming && !dirty() && !baseline);
        change.hidden = dirty() && !!studio.querySelector("#author-studio-review");
        back.hidden = apply.hidden = !confirming;
        plan.hidden = confirming || dirty() || !["public", "draft"].includes(data.visibility);
        find("visibility-note").textContent = confirming ? "Deploy separately" :
          dirty() ? "Save before changing visibility" : "Saved · " + data.visibility;
        window.FuraAuthor.tool(plan, isPublic ? "unpublish" : "rocket",
          isPublic ? "Review unpublishing" : "Review publishing");
        apply.textContent = isPublic ? "Make draft" : "Make public";
        if (confirming) back.focus();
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
      if (menu.open && !applying) compare();
      else reset();
    };
    field.addEventListener("input", () => {
      if (!menu.open) return;
      reset();
      message.textContent = "Edits changed. Reopen review.";
    });

    apply.onclick = async () => {
      if (applying || !menu.hasAttribute("data-confirming")) return;
      if (dirty() || stale()) {
        reset();
        message.textContent = "Page changed. Reopen review.";
        return;
      }
      applying = true;
      studio.inert = true;
      message.textContent = "Updating…";
      try {
        const response = await fetch("/docs/_author/transition", {
          method:"POST", headers:{"X-CSRF-Token":token},
          body:new URLSearchParams({slug, source_revision:revision, operation,
            dry_run:"false", confirmed:"true", return_to:"studio"}),
        });
        if (!response.ok || !(await response.json()).ok) {
          message.textContent = response.status === 409 ? "Page changed. Reload before publishing." :
            "Visibility update failed. Check access and retry.";
          apply.disabled = true;
          return;
        }
        if (studio.isConnected && !dirty()) {
          const url = new URL(location.href);
          for (const key of ["section", "revision", "range", "new", "profile"]) url.searchParams.delete(key);
          url.searchParams.set("slug", slug);
          location.replace(url);
        }
      } catch {
        message.textContent = "Update unverified. Reload to check visibility.";
        apply.disabled = true;
      } finally {
        studio.inert = false;
        applying = false;
      }
    };
  }

  window.FuraImpact = {bind};
})();
