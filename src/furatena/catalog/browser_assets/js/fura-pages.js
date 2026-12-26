/* Pages stays a list of links. Fetch one folder only when a writer opens its controls. */
(function () {
  "use strict";

  function el(tag, text) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    return node;
  }

  function tool(label, symbol, run) {
    const button = el("button", label);
    button.type = "button";
    if (symbol) window.FuraAuthor.tool(button, symbol, label);
    button.onclick = run;
    return button;
  }

  document.addEventListener("toggle", event => {
    if (!event.target.matches(".fura-new-page")) return;
    const summary = event.target.querySelector("summary");
    summary.title = event.target.open ? "Close new page" : "New page";
    summary.setAttribute("aria-label", summary.title);
  }, true);

  document.addEventListener("click", async event => {
    const opener = event.target.closest("[data-manage]");
    if (!opener) return;
    const root = opener.closest("#author-dashboard");
    const panel = root.querySelector(".fura-organizer");
    const form = panel.querySelector("form");
    const title = form.querySelector("strong");
    const modes = form.querySelector("[role=group]");
    const body = form.querySelector("[data-controls]");
    const status = form.querySelector("[role=status]");
    const error = form.querySelector("[role=alert]");
    const save = form.querySelector("[type=submit]");
    const token = root.querySelector('[name="_csrf_token"]').value;
    const slug = opener.dataset.manage;
    const request = new AbortController();
    let state, mode, saving = false;
    let selected = slug;

    async function send(action, fields = {}) {
      const response = await fetch("/docs/_author/studio/save", {
        method: "POST", signal: request.signal, headers: {"X-CSRF-Token": token},
        body: new URLSearchParams({mode: "organize", action, slug, ...fields}),
      });
      const data = await response.json().catch(() => ({}));
      if (!data.ok) throw new Error(data.error || "Reopen Pages and try again.");
      return data;
    }

    function showError(reason) {
      if (request.signal.aborted) return;
      error.hidden = false;
      error.textContent = reason.message;
      status.textContent = "";
    }

    function update() {
      error.hidden = true;
      const changed = {
        order: () => state.pages.some((p, i) => p.slug !== state.order[i]),
        move: () => state.path !== slug,
        redirects: () => JSON.stringify(state.redirects) !== JSON.stringify(state.aliases),
      };
      save.disabled = saving || !changed[mode]();
    }

    function navigation() {
      const list = el("ol");
      let dragged;
      function move(from, to, which) {
        selected = state.order[from];
        state.order.splice(to, 0, ...state.order.splice(from, 1));
        draw();
        const row = list.children[to];
        const button = row.querySelectorAll("button")[which + 1];
        (button.disabled ? row.querySelector("button:enabled") : button).focus();
        status.textContent = (to + 1) + " of " + state.order.length;
        update();
      }
      function draw() {
        list.replaceChildren();
        const pages = new Map(state.pages.map(p => [p.slug, p.title]));
        state.order.forEach((path, i) => {
          const row = el("li");
          const name = pages.get(path);
          const label = tool(name, null, () => {
            selected = path;
            for (const item of list.children) item.removeAttribute("aria-current");
            row.setAttribute("aria-current", "page");
          });
          label.className = "fura-order-label";
          label.title = name + " · /" + path + "/";
          if (path === selected) row.setAttribute("aria-current", "page");
          const up = tool("Move " + name + " up", "arrow-up", () => move(i, i - 1, 0));
          const down = tool("Move " + name + " down", "arrow-down", () => move(i, i + 1, 1));
          up.disabled = !i;
          down.disabled = i === state.order.length - 1;
          row.draggable = true;
          row.ondragstart = e => {
            dragged = i;
            e.dataTransfer.setData("text/plain", path);
            e.dataTransfer.effectAllowed = "move";
          };
          row.ondragover = e => {
            if (dragged == null || dragged === i) return;
            e.preventDefault();
            row.dataset.drop = dragged < i ? "after" : "before";
          };
          row.ondragleave = () => delete row.dataset.drop;
          row.ondragend = () => { dragged = null; };
          row.ondrop = e => {
            e.preventDefault();
            if (dragged != null && dragged !== i) move(dragged, i, dragged < i ? 1 : 0);
            dragged = null;
          };
          row.append(label, up, down);
          list.append(row);
        });
      }
      draw();
      body.append(el("small", state.group), list);
      const row = list.querySelector("[aria-current]");
      if (row) list.scrollTop = row.offsetTop - list.clientHeight / 2;
    }

    function movePage() {
      const folder = el("select");
      const name = el("input");
      const preview = el("small");
      const index = state.path.lastIndexOf("/");
      for (const path of state.folders) folder.add(new Option("/" + path + "/", path));
      folder.value = state.path.slice(0, index);
      folder.setAttribute("aria-label", "Destination folder");
      name.value = state.path.slice(index + 1);
      name.setAttribute("aria-label", "Page slug");
      name.required = true;
      name.autocomplete = "off";
      name.spellcheck = false;
      const refresh = () => {
        state.path = folder.value + "/" + name.value.trim();
        preview.textContent = state.path === slug ? "Keep the old address as a redirect" :
          state.url + " → /" + state.path + "/";
        update();
      };
      folder.onchange = name.oninput = refresh;
      name.title = "Use a slash for a new subfolder";
      const fields = el("div");
      fields.append(folder, name);
      body.append(fields, preview);
      refresh();
    }

    function redirects() {
      function draw() {
        body.replaceChildren(el("small", "Redirect to " + state.url));
        state.aliases.forEach((path, i) => {
          const row = el("div");
          const input = el("input");
          input.placeholder = "/docs/old-path/";
          input.value = path;
          input.autocomplete = "off";
          input.spellcheck = false;
          input.required = true;
          input.setAttribute("aria-label", "Old path " + (i + 1));
          input.oninput = () => { state.aliases[i] = input.value; update(); };
          row.append(input, tool("Remove redirect " + (i + 1), "trash", () => {
            state.aliases.splice(i, 1);
            draw();
            update();
            body.lastElementChild.focus();
          }));
          body.append(row);
        });
        body.append(tool("Add redirect", "plus", () => {
          state.aliases.push("");
          draw();
          update();
          body.querySelectorAll("input")[state.aliases.length - 1].focus();
        }));
      }
      draw();
    }

    function select(next) {
      mode = next;
      for (const item of modes.children) item.setAttribute("aria-pressed", item.dataset.mode === mode);
      body.replaceChildren();
      status.textContent = "";
      window.FuraAuthor.tool(save, "check", {order: "Save order", move: "Move page", redirects: "Save redirects"}[mode]);
      ({order: navigation, move: movePage, redirects})[mode]();
      update();
    }

    panel.oncancel = e => { if (saving) e.preventDefault(); };
    panel.onclose = () => request.abort();
    for (const button of form.querySelectorAll("[data-close]")) button.onclick = () => panel.close();
    title.textContent = opener.previousElementSibling.querySelector("strong").title;
    title.title = "/" + slug + "/";
    body.replaceChildren();
    status.textContent = "Loading…";
    modes.hidden = error.hidden = save.disabled = true;
    window.FuraAuthor.tool(save, "check", "Save");
    panel.showModal();
    form.onsubmit = async e => {
      e.preventDefault();
      if (save.disabled) return;
      saving = true;
      form.inert = true;
      status.textContent = "Saving…";
      try {
        const result = await send(mode, {
          revision: state.revision, destination: state.path,
          values: JSON.stringify(mode === "order" ? state.order : state.aliases),
        });
        panel.close();
        if (mode === "move") {
          const url = new URL(location.href);
          url.searchParams.set("q", result.url.slice(1, -1) + ".md");
          url.searchParams.delete("page");
          location.replace(url);
        } else {
          const notice = root.querySelector("[data-organized]");
          notice.textContent = mode === "order" ? "Navigation saved" : "Redirects saved";
          clearTimeout(notice.timeout);
          notice.timeout = setTimeout(() => { notice.textContent = ""; }, 2400);
        }
      } catch (reason) {
        showError(reason);
      } finally {
        saving = false;
        form.inert = false;
      }
    };
    try {
      state = await send("load");
      if (request.signal.aborted) return;
      title.textContent = state.title;
      state.order = state.pages.map(p => p.slug);
      state.path = slug;
      state.aliases = state.redirects.slice();
      modes.hidden = false;
      modes.querySelector("[data-mode=move]").hidden = !state.movable;
      for (const button of modes.children) button.onclick = () => {
        if (button.dataset.mode === mode) return;
        if (!save.disabled && !confirm("Discard unsaved changes?")) return;
        state.path = slug;
        state.order = state.pages.map(p => p.slug);
        state.aliases = state.redirects.slice();
        select(button.dataset.mode);
      };
      select(state.pages.length > 1 ? "order" : state.movable ? "move" : "redirects");
    } catch (reason) {
      showError(reason);
    }
  });
})();
