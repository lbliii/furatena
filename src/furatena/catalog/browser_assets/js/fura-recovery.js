/* Recovery belongs to this author server. Never put Markdown in browser storage. */
(function () {
  "use strict";
  let active;
  const endpoint = "/docs/_author/studio/save?recovery=1";

  async function send(token, recovery, fields, leaving = false) {
    const body = new URLSearchParams({mode: "recovery", recovery, ...fields});
    const response = await fetch(endpoint, {
      method: "POST", headers: {"X-CSRF-Token": token}, body,
      keepalive: leaving && body.toString().length < 60000,
    });
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }

  function element(tag, text) {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  }

  function button(icon, label, onClick) {
    const control = window.FuraAuthor.tool(element("button", ""), icon, label);
    control.type = "button";
    control.addEventListener("click", onClick);
    return control;
  }

  // File revision and private persistence are independent. Only an acknowledged
  // snapshot of the exact current text can silence the navigation guard.
  function isSaved(field) {
    return active?.field === field && !active.pending && !active.timer &&
      active.persisted === field.value;
  }

  function syncStatus(field) {
    const state = active;
    if (state?.field !== field) return;
    const root = state.root;
    const saved = isSaved(field);
    const dirty = window.FuraAuthor.studioHasDraft(field);
    const status = root.querySelector(".fura-save-state");
    const detail = root.querySelector("[data-backup-state]");
    const label = saved ? "Private draft saved · kept for 7 days" : "";
    if (detail.textContent !== label) detail.textContent = label;
    root.querySelector("[data-draft-retry]").hidden = !state.error || !dirty;
    root.querySelector("[data-recovery-state]").textContent = state.error || "";
    if (status.hasAttribute("data-error") || field.readOnly || field.disabled) return;
    let message = status.hasAttribute("data-author-studio-saved") ? "Applied" : "";
    if (dirty) message = saved ? "Draft saved" : state.error ? "" : "Saving…";
    status.toggleAttribute("data-draft-saved", dirty && saved);
    const hint = label || message;
    if (status.title !== hint) status.title = hint;
    if (status.textContent !== message) status.textContent = message;
  }

  function failure(error) {
    if (error.message === "413") return "Draft too large · 512 KiB limit";
    if (error.message === "409") return "Draft limit reached · clear old drafts";
    return "Draft not saved";
  }

  function cancelTimer(state) {
    clearTimeout(state.timer);
    state.timer = null;
    state.started = null;
  }

  function close(state) {
    cancelTimer(state);
    const copy = state.copy;
    state.copy = null;
    state.persisted = undefined;
    state.pending = null;
    state.error = "";
    if (!copy) return Promise.resolve();
    // Wait for the last write to supply its version before deleting this copy.
    return state.queue.then(() => send(state.token, "discard", copy, true)).catch(error => {
      if (!state.copy && error.message !== "409") state.copy = copy;
      throw error;
    });
  }

  function newCopy(state) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    const copy = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
    return {copy, slug: state.slug, source_revision: state.revision};
  }

  function flush(state, leaving = false) {
    if (!state?.timer) return;
    cancelTimer(state);
    const source = state.field.value;
    const copy = state.copy ||= newCopy(state);
    const save = async () => {
      if (state.copy !== copy || state.field.value !== source) return;
      const put = () => send(state.token, "put", {...copy, source, title: state.title}, leaving);
      try {
        let result;
        try {
          result = await put();
        } catch (error) {
          if (error.message !== "409" || !copy.version || state.copy !== copy) throw error;
          // Another tab advanced this draft. Fork instead of overwriting it.
          delete copy.version;
          Object.assign(copy, newCopy(state));
          result = await put();
        }
        copy.version = result.version;
        if (state.copy === copy) {
          state.persisted = source;
          state.error = "";
        }
      } catch (error) {
        if (state.copy === copy && state.field.value === source) state.error = failure(error);
      }
    };
    const task = state.queue.then(save);
    state.pending = task;
    state.queue = task.then(() => {
      if (state.pending !== task) return;
      state.pending = null;
      syncStatus(state.field);
      if (active === state) window.FuraStudio?.remember();
    });
  }

  function changed(state) {
    state.touched = true;
    state.error = "";
    const field = state.field;
    delete state.root.querySelector(".fura-save-state").dataset.error;
    if (!window.FuraAuthor.studioHasDraft(field)) {
      close(state).catch(() => {
        state.error = "Could not clear draft";
        syncStatus(field);
      });
    } else if (!isSaved(field)) {
      clearTimeout(state.timer);
      state.started ??= Date.now();
      state.timer = setTimeout(() => flush(state), Math.min(450, state.started + 3000 - Date.now()));
    }
    syncStatus(field);
  }

  function flushNow() {
    if (!active?.field.isConnected) return;
    if (active.error) changed(active);
    flush(active);
  }

  function resume(state, info, source, restore) {
    state.copy = info;
    state.persisted = source;
    restore(source);
  }

  function identity(draft) {
    return {copy: draft.id, slug: draft.slug, source_revision: draft.revision, version: draft.modified};
  }

  function comparison(box, data) {
    box.replaceChildren();
    box.hidden = false;
    let first = 0;
    while (first < data.source.length && data.source[first] === data.current[first]) first++;
    const same = data.source === data.current;
    const line = data.source.slice(0, first).split("\n").length;
    const summary = element("span", same ? "Identical text" : "First difference on line " + line);
    box.append(summary);
    for (const [label, text] of [["Recovery copy", data.source], ["Current file", data.current]]) {
      const column = element("label", label);
      const field = document.createElement("textarea");
      field.readOnly = true;
      field.rows = 9;
      column.append(field);
      box.append(column);
      // Measure the wrapped prefix in the real column, including on phones.
      field.value = text.slice(0, first);
      const top = field.scrollHeight > field.clientHeight ? field.scrollHeight - field.clientHeight / 2 : 0;
      field.value = text;
      if (!same && first) field.scrollTop = top;
      field.setSelectionRange(first, first);
    }
  }

  function showCopy(state, panel, draft, restore) {
    const info = identity(draft);
    const row = element("div", "");
    const date = new Date(draft.modified / 1000);
    const when = element("time", date.toLocaleString(undefined, {
      month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
    }));
    when.dateTime = date.toISOString();
    when.title = date.toLocaleString();
    const box = document.createElement("div");
    box.className = "fura-compare";
    box.hidden = true;
    const message = element("span", "");
    message.setAttribute("role", "status");
    function removeCopy() {
      row.remove();
      const remaining = panel.querySelector("[data-copy]");
      if (!remaining) {
        panel.close();
        state.root.querySelector("[data-open-recovery]").hidden = true;
      } else remaining.querySelector("a, button").focus();
    }
    const discard = button("trash", "Discard", async () => {
      if (!confirm("Permanently discard this recovery copy?")) return;
      try {
        await send(state.token, "discard", info);
        removeCopy();
      } catch {
        message.textContent = "Could not discard. Try again.";
      }
    });
    discard.dataset.discard = "";
    row.dataset.copy = "";
    if (!state.field) {
      const link = element("a", draft.slug);
      link.className = "fura-studio-link";
      const params = new URLSearchParams({slug: draft.slug, view: "body"});
      if (!draft.revision) {
        params.set("new", "1");
        params.set("title", draft.title);
      }
      link.href = "/docs/_author/studio?" + params + "#drafts";
      link.setAttribute("hx-boost", "false");
      row.append(link, when, discard, message);
    } else {
      const stale = draft.revision !== state.revision;
      const open = async apply => {
        if (!apply) state.comparing = draft.id;
        try {
          const data = await send(state.token, "read", info);
          if (!state.root.isConnected || !row.isConnected || (apply && !panel.open)) return;
          if (data.revision !== state.revision || stale) {
            message.textContent = "Copy the edits you want into the latest file.";
          } else if (apply) {
            if (window.FuraAuthor.studioHasDraft(state.field) || state.field.readOnly ||
                state.field.disabled) {
              message.textContent = "Apply or discard your current draft first.";
            } else {
              resume(state, info, data.source, restore);
              removeCopy();
              panel.close();
              state.field.focus();
              return;
            }
          }
          comparison(box, data);
          if (panel.open) box.scrollIntoView({block: "nearest"});
        } catch {
          message.textContent = "Recovery unavailable. Check access and try again.";
        }
      };
      if (stale) row.append(element("strong", "File changed"));
      row.append(when);
      if (!stale) row.append(button("restore", "Restore", () => open(true)));
      const compare = button("compare", "Compare", () => {
        if (!box.hidden) {
          box.hidden = true;
          state.comparing = null;
        } else open(false);
      });
      compare.dataset.compare = "";
      row.append(compare, discard, message, box);
    }
    panel.append(row);
    state.root.querySelector("[data-open-recovery]").hidden = false;
    if (state.field && state.comparing === draft.id) row.querySelector("[data-compare]").click();
  }

  async function bind(root, restore) {
    const panel = root?.querySelector("[data-recovery-panel]");
    if (!panel || panel.dataset.bound) return;
    panel.dataset.bound = "true";
    const token = root.querySelector('input[name="_csrf_token"]')?.value;
    if (!token) return;
    const field = root.querySelector("#author-studio-source");
    const slug = root.dataset.authorStudioSlug || "";
    const revision = field?.form.elements.source_revision.value || "";
    let state = {root, token, slug, revision, field, queue: Promise.resolve()};
    let reopen = false;
    try {
      if (field) {
        const previous = active;
        const wasOpen = previous?.root.querySelector("[data-recovery-panel]")?.open;
        const saved = root.querySelector("[data-author-studio-saved]");
        if (previous?.slug === slug && !saved && previous.revision === revision &&
            (field === previous.field || window.FuraAuthor.studioHasDraft(field))) {
          state = Object.assign(previous, {root, token, field});
        }
        if (previous?.slug === slug && !saved) {
          reopen = wasOpen;
          state.comparing = wasOpen ? previous.comparing : null;
        }
        active = state;
        state.title = field.form.elements.title.value;
        if (!field.dataset.recoveryBound) {
          field.dataset.recoveryBound = "true";
          field.addEventListener("input", () => changed(state));
        }
        root.querySelector("[data-draft-retry]").onclick = flushNow;
        root.querySelector("[data-discard-draft]").onclick = async () => {
          if (!confirm("Discard this private draft and revert your edits?")) return;
          const source = field.value;
          try {
            await close(state);
            if (root.isConnected && field.value === source) restore(field.defaultValue);
          } catch {
            state.error = "Could not discard draft";
            syncStatus(field);
          }
        };
        if (saved && previous?.slug === slug) {
          try {
            await close(previous);
          } catch {
            state.error = "File updated · previous draft retained";
          }
        }
        if (!state.touched && window.FuraAuthor.studioHasDraft(field)) changed(state);
        else syncStatus(field);
      }
      const {copies} = await send(token, "list", {slug});
      if (!root.isConnected) return;
      const trigger = root.querySelector("[data-open-recovery]");
      const header = element("header", "");
      const closeButton = button("close", "Close", () => panel.close());
      header.append(element("strong", "Private drafts"), element("small", "Kept for 7 days"), closeButton);
      panel.append(header);
      trigger.onclick = () => panel.showModal();
      panel.onclose = () => { state.comparing = null; };
      const url = new URL(location.href);
      const fresh = field && url.searchParams.has("fresh");
      if (fresh) {
        url.searchParams.delete("fresh");
        history.replaceState(history.state, "", url);
      }
      const matching = copies.filter(d => d.revision === revision && (revision || d.title === state.title));
      const canResume = () => field && root.isConnected && !state.touched && !field.readOnly &&
        !field.disabled && !window.FuraAuthor.studioHasDraft(field) &&
        !root.querySelector("[data-author-studio-saved]") && location.hash !== "#drafts" && !fresh;
      if (matching.length === 1 && canResume()) {
        const info = identity(matching[0]);
        try {
          const data = await send(token, "read", info);
          if (canResume() && data.revision === revision) resume(state, info, data.source, restore);
        } catch {
          // Leave it in the picker if a concurrent write or network error won.
        }
      }
      for (const draft of copies) {
        if (draft.id !== state.copy?.copy) {
          showCopy(state, panel, draft, restore);
        }
      }
      if (field && location.hash === "#drafts") {
        history.replaceState(history.state, "", location.pathname + location.search);
        reopen = true;
      }
      if (reopen && !trigger.hidden) panel.showModal();
    } catch {
      if (!state.touched) root.querySelector("[data-recovery-state]").textContent = "Could not load drafts. Reload to retry.";
    }
  }

  window.addEventListener("pagehide", () => flush(active, true));
  document.addEventListener("visibilitychange", () => { if (document.hidden) flush(active, true); });
  window.addEventListener("online", () => { if (active?.error) flushNow(); });
  function version() {
    if (!active?.copy?.version) return null;
    return {id:active.copy.copy, version:active.copy.version};
  }
  window.FuraRecovery = {bind, flushNow, isSaved, version};
})();
