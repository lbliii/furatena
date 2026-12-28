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

  function prepareNewPage(details) {
    const form = details.querySelector("form");
    const {title, slug} = form.elements;
    const path = form.querySelector("#new-page-path");
    const toggle = form.querySelector("[data-path-toggle]");
    if (!toggle.hidden) return title.focus();
    let manual = !!slug.value;
    function expand(open) {
      path.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
    }
    function suggest() {
      if (manual) return;
      const name = title.value.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase()
        .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      slug.value = name ? "docs/" + name : "";
      toggle.title = slug.value || "Edit page path";
    }
    toggle.hidden = false;
    expand(manual);
    toggle.onclick = () => {
      expand(path.hidden);
      (path.hidden ? title : slug).focus();
    };
    title.oninput = suggest;
    slug.oninput = () => { manual = !!slug.value; toggle.title = slug.value || "Edit page path"; };
    slug.oninvalid = () => expand(true);
    if (!manual) suggest();
    (manual ? slug : title).focus();
  }

  async function organize(token, slug, action, fields = {}, signal) {
    const response = await fetch("/docs/_author/studio/save", {
      method: "POST", signal, headers: {"X-CSRF-Token": token},
      body: new URLSearchParams({mode:"organize", action, slug, ...fields}),
    });
    const data = await response.json().catch(() => ({}));
    if (!data.ok) throw new Error(data.error || "Reopen Pages and try again.");
    return data;
  }

  function rename(button) {
    const row = button.closest("li");
    const active = row.querySelector(".fura-rename input");
    if (active) return active.focus();
    const dashboard = row.closest("#author-dashboard");
    const token = dashboard.querySelector('[name="_csrf_token"]').value;
    const slug = button.dataset.rename;
    const form = el("form");
    form.className = "fura-rename fura-library-fields";
    const input = el("input");
    input.value = slug;
    input.required = true;
    input.spellcheck = false;
    input.setAttribute("aria-label", "New page path");
    const note = el("small", "The old address will redirect here.");
    note.setAttribute("role", "status");
    const close = () => { form.remove(); button.focus(); };
    const apply = tool("Move and redirect", "check");
    apply.type = "submit";
    apply.disabled = true;
    form.append(input, apply, tool("Cancel", "close", close), note);
    row.append(form);
    input.focus();
    input.setSelectionRange(slug.lastIndexOf("/") + 1, slug.length);
    form.onkeydown = e => { if (e.key === "Escape") close(); };
    const update = () => { apply.disabled = !input.value.trim() || input.value.trim() === slug; };
    input.oninput = update;
    const loading = organize(token, slug, "load").catch(error => {
      note.textContent = error.message;
      return null;
    });
    form.onsubmit = async e => {
      e.preventDefault();
      if (apply.disabled || form.inert) return;
      form.inert = true;
      try {
        const state = await loading;
        if (!state || !form.isConnected) return;
        if (!state.movable) throw new Error("Only individual pages can move.");
        const result = await organize(token, slug, "move", {
          revision:state.revision, destination:input.value.trim(),
        });
        followMove(result.url);
      } catch (error) {
        note.textContent = error.message;
      } finally {
        form.inert = false;
        input.focus();
      }
    };
  }

  function followMove(path) {
    const url = new URL(location.href);
    url.searchParams.set("q", path.slice(1, -1) + ".md");
    for (const key of ["page", "new", "slug", "title"]) url.searchParams.delete(key);
    location.replace(url);
  }

  // Only allow drops between visible peers. Use the server's full ordering
  // (including off-screen siblings), revision and access checks for writes.
  let drag, ordering = false;
  const leaf = '#docs-sidebar a.chirp-theme-docs-nav__leaf-link[href^="/docs/"]';
  const path = link => new URL(link.href).pathname.slice(1, -1);
  const navToken = () => document.querySelector('[data-navigation-token] input')?.value;
  async function reorder(from, to) {
    const token = navToken();
    if (!token || ordering || !from.isConnected || from.parentNode !== to.parentNode) return;
    ordering = true;
    const slug = path(from);
    const notice = el("div", "Updating navigation…");
    notice.dataset.organized = "";
    notice.setAttribute("role", "status");
    document.querySelector("body > [data-organized]")?.remove();
    document.body.append(notice);
    try {
      const state = await organize(token, slug, "load");
      const before = state.pages.map(p => p.slug);
      const order = before.slice();
      const source = order.indexOf(slug), destination = order.indexOf(path(to));
      if (source < 0 || destination < 0 || source === destination) throw new Error("Choose a page in the same group.");
      order.splice(destination, 0, ...order.splice(source, 1));
      const save = (revision, values) => organize(token, slug, "order", {revision, values:JSON.stringify(values)});
      const result = await save(state.revision, order);
      if (from.isConnected && from.parentNode === to.parentNode) {
        if (source < destination) to.after(from);
        else to.before(from);
        from.focus({preventScroll:true});
      }
      const undo = {revision:result.revision, slug, source, destination, expires:Date.now() + 10000};
      // Updating order can trigger a full metadata reload. Retain only the
      // moved address and positions in this tab, never a list of private pages.
      try { sessionStorage.setItem("fura-order", JSON.stringify(undo)); } catch {}
      showUndo(notice, undo);
    } catch (error) {
      notice.textContent = error.message;
    } finally {
      ordering = false;
      if (!notice.querySelector("button")) setTimeout(() => notice.remove(), 4500);
    }
  }

  function showUndo(notice, undo) {
    notice.textContent = "Navigation updated";
    const button = el("button", "Undo");
    button.dataset.undoOrder = undo.slug;
    button.setAttribute("aria-keyshortcuts", "Control+Z Meta+Z");
    const shortcut = el("kbd", /Mac/.test(navigator.platform) ? "⌘Z" : "Ctrl Z");
    shortcut.setAttribute("aria-hidden", "true");
    button.append(shortcut);
    const clear = () => {
      try {
        if (JSON.parse(sessionStorage.getItem("fura-order"))?.revision === undo.revision) {
          sessionStorage.removeItem("fura-order");
        }
      } catch {}
    };
    const timeout = setTimeout(() => {
      clear();
      if (button.matches(":focus")) button.onblur = () => notice.remove();
      else notice.remove();
    }, undo.expires - Date.now());
    button.onclick = async () => {
      if (ordering) return;
      clearTimeout(timeout);
      clear();
      ordering = button.disabled = true;
      try {
        const token = navToken();
        const state = await organize(token, undo.slug, "load");
        const order = state.pages.map(item => item.slug);
        if (state.revision !== undo.revision || order[undo.destination] !== undo.slug) {
          throw new Error("Navigation changed. Reopen Pages.");
        }
        order.splice(undo.source, 0, ...order.splice(undo.destination, 1));
        await organize(token, undo.slug, "order", {revision:state.revision, values:JSON.stringify(order)});
        notice.textContent = "Order restored";
        if (!document.querySelector("#author-studio-workspace")) location.reload();
      } catch (error) {
        notice.textContent = error.message;
      } finally {
        ordering = false;
        setTimeout(() => notice.remove(), 3500);
      }
    };
    notice.append(button);
  }

  function clearDrop() {
    if (drag?.target) delete drag.target.dataset.drop;
    drag = null;
  }
  document.addEventListener("dragstart", e => {
    const link = e.target.closest?.(leaf);
    if (link && navToken()) drag = {link};
  });
  document.addEventListener("dragend", clearDrop);
  document.addEventListener("dragover", e => {
    if (!drag) return;
    if (drag.target) delete drag.target.dataset.drop;
    const target = e.target.closest?.(leaf);
    drag.target = null;
    if (!target || target === drag.link || target.parentNode !== drag.link.parentNode) return;
    e.preventDefault();
    drag.target = target;
    target.dataset.drop = drag.link.compareDocumentPosition(target) & Node.DOCUMENT_POSITION_FOLLOWING ? "after" : "before";
  });
  document.addEventListener("drop", e => {
    if (!drag) return;
    const {link, target} = drag;
    clearDrop();
    if (!target?.contains(e.target)) return;
    e.preventDefault();
    reorder(link, target);
  });
  document.addEventListener("keydown", e => {
    const link = e.target.closest?.(leaf);
    // Never take over text history. Route undo through the same revision-
    // checked action, only while the moved link or its Undo button has focus.
    if (!e.defaultPrevented && !e.isComposing && !e.altKey && !e.shiftKey &&
        (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      const undo = document.querySelector("body > [data-organized] button[data-undo-order]");
      if (!undo || (e.target !== undo && (!link || path(link) !== undo.dataset.undoOrder))) return;
      e.preventDefault();
      if (!e.repeat) undo.click();
      return;
    }
    if (!link || !e.altKey || !["ArrowUp", "ArrowDown"].includes(e.key) || !navToken()) return;
    e.preventDefault();
    const neighbor = e.key === "ArrowUp" ? link.previousElementSibling : link.nextElementSibling;
    if (neighbor?.matches(leaf)) reorder(link, neighbor);
  });

  function releaseDialog(root) {
    const panel = root.querySelector("[data-release]");
    const opener = root.querySelector("[data-open-release]");
    if (!panel || !opener || !panel.showModal) return;
    const token = root.querySelector('[name="_csrf_token"]').value;
    const title = panel.querySelector("strong");
    const body = panel.querySelector("[data-changes]");
    const alert = panel.querySelector("[role=alert]");
    const status = panel.querySelector("[role=status]");
    const back = panel.querySelector("[data-back]");
    const history = panel.querySelector("[data-history]");
    const preview = panel.querySelector("[data-release-preview]");
    const apply = panel.querySelector("[data-apply]");
    const close = panel.querySelector("[data-close]");
    const selection = new Set();
    const titles = new Map();
    let task, changed;

    async function request(release, fields, signal) {
      const response = await fetch("/docs/_author/transition", {
        method:"POST", mode:"same-origin", redirect:"error", signal,
        headers:{"X-CSRF-Token":token}, body:new URLSearchParams({release, ...fields})
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.ok) throw new Error(data.error || "Reopen Releases and try again.");
      return data;
    }

    function screen(name, message, previous) {
      title.textContent = name;
      body.replaceChildren();
      alert.textContent = "";
      status.textContent = message;
      back.hidden = !previous;
      back.onclick = previous;
      history.hidden = preview.hidden = apply.hidden = true;
      apply.disabled = false;
      preview.onclick = apply.onclick = null;
      body.scrollTop = 0;
      title.focus({preventScroll:true});
    }

    function action(label, run) {
      apply.textContent = label;
      apply.hidden = false;
      // A double-click on Review must never carry over to Publish.
      apply.onclick = event => { if (event.detail < 2) run(); };
    }

    async function run(name, fields, then, writing = false) {
      const controller = task = new AbortController();
      alert.textContent = "";
      const idle = status.textContent;
      status.textContent = {list:"Loading…",review:"Checking pages…",submit:"Sending…",
        recovery:"Checking recovery…",status:"Checking…",deploy:"Publishing…",restore:"Restoring…",answer:"Checking answer…",publish:"Saving…",rollback:"Restoring…"}[name];
      panel.setAttribute("aria-busy", "true");
      close.disabled = writing;
      body.inert = back.disabled = history.disabled = preview.disabled = apply.disabled = true;
      try {
        const data = await request(name, fields, controller.signal);
        if (task !== controller) return;
        then(data);
      } catch (error) {
        if (task !== controller) return;
        status.textContent = name === "list" ? "" : idle;
        alert.textContent = error instanceof TypeError ? "Can’t reach Studio. Check your connection and try again." : error.message;
        if (name === "list") action("Try again", choose);
        if (name === "status") {
          title.textContent = "Can’t confirm status";
          apply.hidden = false;
        }
      } finally {
        if (task === controller) {
          task = null;
          panel.removeAttribute("aria-busy");
          close.disabled = body.inert = back.disabled = history.disabled = preview.disabled = apply.disabled = false;
          if (!panel.contains(document.activeElement)) (body.querySelector("input,summary") || close).focus();
        }
      }
    }

    function folder(label) {
      const details = el("details");
      details.append(el("summary", label));
      return details;
    }

    function countLabel(count) {
      return count + (count === 1 ? " page" : " pages");
    }

    function result(restored) {
      changed = true;
      selection.clear();
      screen(restored ? "Previous files restored" : "Changes saved locally", "");
      body.append(el("span", restored ? "The live site hasn’t changed." :
        "Deploy the site when you’re ready for readers to see these changes."));
      action("Done", () => panel.close());
    }

    function link(label, url) {
      const anchor = el("a", label);
      anchor.href = url;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      const icon = window.FuraAuthor.icon("external");
      if (icon) {
        icon.setAttribute("aria-hidden", "true");
        anchor.append(icon);
      }
      return anchor;
    }

    function checkReview(fields, previous) {
      screen("Checking status", "", previous);
      action("Try again", () => checkReview(fields, previous));
      apply.hidden = true;
      run("status", fields, data => remoteResult(data.review, fields, previous));
    }

    function remoteResult(receipt, fields, previous, asked = "") {
      const feedback = {
        draft: ["Draft sent to GitHub", "Mark the draft ready and choose a reviewer."],
        ready: ["Ready for review", "Choose a reviewer on GitHub."],
        waiting: ["Waiting for review", "You can close this window and check back in History."],
        changes_requested: ["Changes requested", "Read the feedback, update the same pages and send them again."],
        outdated: ["Review needed again", "The pages changed after review. Ask for a fresh review on GitHub."],
        approval_recorded: ["Review approved", "Check the remaining requirements on GitHub before merging. The pages aren’t live yet."],
        unavailable: ["Can’t check feedback", "Open GitHub to see the latest review."]
      };
      const deployment = {
        verified: ["Your changes are live", ""],
        recoverable: ["Recovery available", "This release is selected. You can restore the site that preceded it."],
        recheck_restore: ["Checking recovery", "The earlier site was selected. Check again to verify its pages after restart."],
        ready: ["Ready to publish", "The reviewed changes are merged. The previous version is still live."],
        deploying: ["Publishing changes", "Check again after the site restarts. You can return from History."],
        restoring: ["Restoring the previous site", "Check again after the site restarts."],
        restored: ["Previous site restored", "The earlier release is serving again. GitHub and your drafts are unchanged."],
        failed: ["Publishing failed", "The site kept its previous version. Check the deployment before retrying."],
        policy: ["Check the GitHub branch", "Confirm the branch is protected, the latest merge matches the approved files and Studio can read branch rules."],
        base_changed: ["Live version changed", "Review against the current site before publishing."],
        review_unverified: ["Approval unclear", "Check that a reviewer approved these changes before they were merged."],
        unconfigured: ["Can’t check the live site", "Ask the site owner to connect the live site to Studio."],
        different_revision: ["Another version is live", "If publishing is still in progress, check again in a moment."],
        rollback: ["Previous version restored", "These changes were rolled back. Check with the site owner before publishing again."],
        mismatch: ["Some changes don’t match", "Check these pages before sharing the release."],
        restricted: ["Can’t check these pages", "Check which pages are public before sharing them."],
        unavailable: ["Can’t confirm publication", "The changes were merged. Check again before sharing them."]
      };
      const closed = !receipt.merged && receipt.state === "closed";
      const [heading, note] = receipt.merged ? deployment[receipt.deployment_status] || deployment.unavailable :
        closed ? ["Review closed", "The changes weren’t merged. The preview has expired."] :
        feedback[receipt.review_status] || feedback.unavailable;
      const live = receipt.merged && receipt.deployment_status === "verified";
      const pull = "https://github.com/" + receipt.repository + "/pull/" + receipt.pull_number;
      const refresh = () => receipt.recovery ?
        run("recovery", fields, data => remoteResult(data.review, fields, previous)) : checkReview(fields, previous);
      screen(heading, "", live ? null : previous);
      if (note) body.append(el("span", note));
      if (receipt.origin) body.append(el("small", receipt.origin));
      function confirmDelivery(restore) {
        const operation = restore ? "restore" : "deploy";
        const label = restore ? "Restore previous site" : "Publish to site";
        screen(label + "?", "", refresh);
        body.append(el("span", restore ?
          "This replaces the entire live site with its previous version. GitHub and local files stay unchanged." :
          "This publishes the approved release for all readers. The site will restart."), el("small", receipt.origin));
        if (!restore) for (const name of receipt.pages || []) body.append(el("span", name));
        action(label, () => run(operation, {...fields, confirmed:"1", receipt:receipt[operation]},
          data => remoteResult(data.review, fields, previous), true));
      }
      const details = folder("Release details");
      const checks = receipt.checks || [];
      const issues = {article:"Page content differs", navigation:"Check the sidebar link",
        markdown:"Check the Markdown version", agent:"Check the agent download",
        search:"Check the search result", redirect:"Check the old address"};
      for (const item of checks) {
        const name = item.title || item.url;
        const duplicate = checks.some(other => other !== item && other.title === item.title);
        if (live) {
          const page = link(name, item.live_url);
          page.dataset.livePage = "";
          if (duplicate) page.insertBefore(el("small", item.url), page.querySelector("svg"));
          body.append(page);
        } else if (item.status !== "verified") {
          const row = el("span", duplicate ? name + " · " + item.url : name);
          row.append(el("small", issues[item.status] || "Check this page"));
          body.append(row);
        }
        details.append(el("p", item.url + (item.status === "verified" ? " · Checked" : " · Needs attention")));
      }
      const needsGitHub = (!receipt.merged && !closed && receipt.review_status !== "waiting") ||
        receipt.deployment_status === "review_unverified";
      const github = link(receipt.review_status === "changes_requested" && !receipt.merged ?
        "Read feedback on GitHub" : "Open on GitHub", pull);
      if (needsGitHub) { github.dataset.nextStep = ""; body.append(github); }
      else details.append(github);
      if (receipt.preview_url && receipt.preview_token && !closed && !receipt.merged) {
        body.append(link(receipt.full_site_preview ? "Preview full site" : "Protected preview", receipt.preview_url));
        const access = folder("Share preview access");
        const password = el("input");
        password.type = "text";
        password.readOnly = true;
        password.autocomplete = "off";
        password.setAttribute("aria-label", "Preview password");
        password.value = receipt.preview_token;
        password.onfocus = () => password.select();
        access.append(el("p", "Send the link and password separately. Use the username preview."), password);
        body.append(access);
      }
      if (live && receipt.can_check_answer) {
        const ask = folder("Check a reader question");
        const question = el("input");
        question.type = "search";
        question.value = asked;
        question.autocomplete = "off";
        const row = el("p");
        row.append(question);
        question.maxLength = 180;
        question.placeholder = "Reader question";
        question.setAttribute("aria-label", "Reader question");
        ask.append(el("p", "Send a public question to the live site. Leave out private information."), row,
          tool("Check answer", null, () => run("answer", {...fields, confirmed:"1", question:question.value},
            data => remoteResult(data.review, fields, previous, question.value))));
        if (receipt.answer) {
          ask.open = true;
          ask.append(el("p", receipt.answer.passage), link("Open citation · " + receipt.answer.edition, receipt.answer.url));
        }
        body.append(ask);
      }
      if (receipt.restore) body.append(tool("Restore previous site", null, () => confirmDelivery(true)));
      if (live) details.append(tool("Check again", null, refresh));
      if (details.childElementCount > 1) body.append(details);
      if (receipt.deploy) action("Publish to site", () => confirmDelivery(false));
      else if (live || closed || receipt.deployment_status === "restored") action("Done", () => panel.close());
      else if (needsGitHub) action("Check status", refresh);
      else action("Check again", refresh);
    }

    function showHistory(receipts, reviews, managed) {
      const reopen = () => showHistory(receipts, reviews, managed);
      screen("Release history", "Last 7 days", choose);
      function historyGroup(kind, entry, names) {
        const date = new Date(entry.created*1000).toLocaleString(undefined, {dateStyle:"short", timeStyle:"short"});
        const group = folder(kind + " · " + date);
        for (const name of names) group.append(el("p", name));
        return group;
      }
      for (const entry of reviews) {
        const names = Object.keys(entry.versions).map(slug => titles.get(slug) || slug);
        const group = historyGroup("Review", entry, names);
        group.append(tool("Check status", null, () =>
          checkReview({pages:JSON.stringify(entry.versions)}, reopen)));
        if (managed) group.append(tool("Check recovery", null, () => {
          const fields = {pages:JSON.stringify(entry.versions)};
          run("recovery", fields, data => remoteResult(data.review, fields, reopen));
        }));
        body.append(group);
      }
      for (const entry of receipts) {
        const names = entry.titles || entry.slugs;
        const group = historyGroup("Local changes", entry, names);
        group.append(tool("Restore previous files", null, () => {
          screen("Restore previous files?", "", reopen);
          body.append(el("span", "This replaces the local files listed below. The live site stays as it is."));
          for (const name of names) body.append(el("span", name));
          action("Restore files", () => run("rollback",
            {receipt:entry.id, confirmed:"1"}, () => result(true), true));
        }));
        body.append(group);
      }
    }

    function review({pages, repository, base}) {
      const fields = {pages:JSON.stringify(Object.fromEntries(pages.map(p => [p.slug,p.revision])))};
      const revisit = () => review({pages, repository, base});
      const affected = pages.filter(p => p.issues.some(i => i.blocking));
      const blocked = affected.length > 0;
      screen(blocked ? "Fix before continuing" : "Review changes", "", choose);
      body.append(el("span", blocked ? "Resolve the issues on " + countLabel(affected.length) + " to continue." :
        repository ? "Check what readers will see. Sending for review won’t publish these pages." :
        "This updates local files and clears matching drafts. Readers see changes after deployment."));
      for (const page of [...affected, ...pages.filter(p => !affected.includes(p))]) {
        const row = el("section");
        const group = folder(page.title);
        group.querySelector("summary").append(el("small", page.saved ? "Saved" : page.edit ? "Update" : "New"));
        const edit = tool("Edit " + page.title, "pencil", () => {
          location.assign("/docs/_author/studio?slug=" + encodeURIComponent(page.slug) + "&view=visual");
        });
        const path = el("div");
        path.append(el("small", page.url), edit);
        group.append(path);
        for (const surface of page.surfaces) {
          const items = surface.fields.filter(f => (f.before || "") !== (f.after || ""));
          // Start with what readers will see, before less common page settings.
          const article = items.findIndex(f => f.name === "Page Markdown");
          if (article > 0) items.unshift(...items.splice(article, 1));
          if (!items.length) {
            group.append(el("small", surface.name + " · " + surface.state));
            continue;
          }
          const section = folder(surface.name + " · " + surface.state);
          for (const field of items) {
            section.append(el("small", field.name));
            const edits = field.edits || [[[field.before], [field.after]]];
            for (const [old, next] of edits) {
              if (old.join("\n")) section.append(el("del", "− " + old.join("\n")));
              if (next.join("\n")) section.append(el("ins", "+ " + next.join("\n")));
            }
          }
          group.append(section);
        }
        row.append(group);
        for (const issue of page.issues) {
          const message = el("p", issue.message);
          if (issue.blocking) {
            message.className = "blocking";
            group.open = true;
            path.after(message);
          } else row.append(message);
        }
        body.append(row);
      }
      preview.hidden = false;
      preview.onclick = () => {
        const load = (path, signal) => request("preview", {...fields, path}, signal);
        document.dispatchEvent(new CustomEvent("fura:release-preview", {detail:{pages,button:preview,load}}));
      };
      if (blocked) {
        action("Change selection", choose);
        return;
      }
      const save = () => run("publish", {...fields, confirmed:"1"}, () => result(false), true);
      if (!repository) {
        action("Apply locally", save);
        return;
      }
      const options = folder("More options");
      options.append(tool("Check existing review", null, () => checkReview(fields, revisit)));
      if (!pages.some(p => p.saved)) {
        options.append(tool("Apply locally instead", null, () => {
          screen("Skip review?", "", revisit);
          body.append(el("span", "This updates local files and clears matching drafts without a GitHub review. The live site won’t change."));
          for (const page of pages) body.append(el("span", page.title));
          action("Apply locally", save);
        }));
      }
      body.append(options);
      action("Continue", () => {
        screen("Send for review?", "", revisit);
        body.append(el("span", "Anyone with access to " + repository +
          " on GitHub can read the full files, including comments and metadata."));
        for (const page of pages) body.append(el("span", page.title));
        body.append(el("small", "Your local drafts and the live site stay unchanged."));
        const details = folder("Review details");
        details.append(el("p", "This opens or updates a draft pull request for " + base + "."));
        body.append(details);
        action("Send for review", () => run("submit", {...fields, confirmed:"1"},
          data => remoteResult(data.review, fields, revisit), true));
      });
    }

    function choose() {
      screen("Choose pages", "Loading…");
      run("list", {}, data => {
        titles.clear();
        for (const page of data.pages) titles.set(page.slug, page.title);
        const reviews = data.reviews || [];
        history.hidden = !data.history.length && !reviews.length;
        history.onclick = () => showHistory(data.history, reviews, data.managed);
        const available = data.pages.filter(p => !p.conflict);
        for (const slug of selection) if (!available.some(p => p.slug === slug)) selection.delete(slug);
        if (!data.pages.length) {
          status.textContent = "";
          body.append(el("span", "No drafts or pending edits."));
          action("Done", () => panel.close());
          return;
        }
        const hint = el("span");
        body.append(hint);
        const update = () => {
          hint.textContent = !available.length ? "Open Recover drafts in Pages to resolve conflicting edits." :
            data.managed ? "Send up to 20 pages for review before publishing." :
            data.group_review && selection.size < 2 ? "Select at least two pages for a GitHub review. For one page, open Review in the editor." :
            data.group_review ? "These pages will go together in one review." : "Select the changes to apply to your local files.";
          status.textContent = selection.size === 20 ? "20 selected · limit reached" : selection.size + " selected";
          const needsGroup = !data.managed && selection.size === 1 && available.some(p => p.saved && selection.has(p.slug));
          if (needsGroup) status.textContent = "Select another page";
          else if (selection.size === 1 && data.group_review && !data.managed) status.textContent = "Local only";
          apply.hidden = !selection.size || needsGroup;
          for (const field of body.querySelectorAll("input[type=checkbox]:not([data-conflict])")) {
            field.disabled = !field.checked && selection.size >= 20;
          }
        };
        if (available.length === 1 && !available[0].saved) selection.add(available[0].slug);
        if (data.pages.length > 7) {
          const filter = el("input");
          filter.type = "search";
          filter.placeholder = "Find pages";
          filter.setAttribute("aria-label", "Find release pages");
          filter.oninput = () => {
            for (const row of body.querySelectorAll("label")) {
              row.hidden = !(row.textContent + " " + row.dataset.slug).toLowerCase().includes(filter.value.trim().toLowerCase());
            }
          };
          body.append(filter);
        }
        for (const page of data.pages) {
          const label = el("label");
          const check = el("input");
          check.type = "checkbox";
          check.checked = selection.has(page.slug);
          if (page.conflict) { check.disabled = true; check.dataset.conflict = ""; }
          check.onchange = () => {
            if (check.checked) selection.add(page.slug);
            else selection.delete(page.slug);
            update();
          };
          const name = el("span", page.title);
          label.dataset.slug = page.slug;
          if (data.pages.some(other => other !== page && other.title === page.title)) name.append(el("small", page.slug));
          label.append(check, name, el("small", page.conflict ? "Recover first" : page.saved ? "Saved" : page.edit ? "Edited" : "Draft"));
          body.append(label);
        }
        action("Review changes", () => run("review",
          {pages:JSON.stringify(Object.fromEntries([...selection].map(slug => [slug,""])))}, review));
        update();
      });
    }

    opener.hidden = false;
    opener.onclick = () => {
      selection.clear();
      changed = false;
      panel.showModal();
      choose();
    };
    close.onclick = () => panel.close();
    panel.oncancel = event => { if (close.disabled) event.preventDefault(); };
    panel.onclose = () => {
      task?.abort();
      if (changed) location.reload();
      else opener.focus();
    };
  }

  function bind(root) {
    if (navToken() && !document.querySelector("body > [data-organized]")) {
      try {
        const undo = JSON.parse(sessionStorage.getItem("fura-order"));
        if (undo?.expires > Date.now()) {
          const notice = el("div");
          notice.dataset.organized = "";
          notice.setAttribute("role", "status");
          document.body.append(notice);
          showUndo(notice, undo);
        } else sessionStorage.removeItem("fura-order");
      } catch {}
    }
    if (!root) return;
    releaseDialog(root);
    root.querySelectorAll("[data-rename]").forEach(button => {
      button.hidden = false;
      button.onclick = () => rename(button);
    });
    const details = root.querySelector(".fura-new-page[open]");
    if (details) prepareNewPage(details);
  }
  window.FuraPages = {bind};

  document.addEventListener("click", async event => {
    const button = event.target.closest("[data-answer-question], [data-resolve-question], [data-inbox-action]");
    if (!button) return;
    const box = button.closest("[data-reader-questions]");
    const row = button.closest("li");
    const root = box.closest("#author-dashboard");
    const status = root.querySelector("[data-question-feedback]");
    status.textContent = "";
    if (button.hasAttribute("data-answer-question")) {
      const details = root.querySelector(".fura-new-page");
      const field = details.querySelector('[name="title"]');
      details.open = true;
      prepareNewPage(details);
      if (!field.value) {
        field.value = row.querySelector("a").textContent;
        field.dispatchEvent(new Event("input"));
      }
      field.focus();
      field.select();
      return;
    }
    const action = button.dataset.inboxAction || "resolve";
    const resolve = row.querySelector("[data-resolve-question]");
    const result = row.querySelector("[data-answer-result]");
    const fields = {[action]:resolve.dataset.resolveQuestion};
    if (action === "resolve" && row.dataset.revision) fields.revision = row.dataset.revision;
    if (row.hasAttribute("aria-busy")) return;
    row.setAttribute("aria-busy","true");
    button.disabled = true;
    try {
      const response = await fetch("/search/questions", {
        method:"POST", mode:"same-origin", redirect:"error",
        headers:{"X-Fura-Question":"1", "X-CSRF-Token":root.querySelector('[name="_csrf_token"]').value},
        body:new URLSearchParams(fields),
      });
      if (response.status === 409) {
        result.textContent = "The answer changed. Check again before resolving.";
        return;
      }
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error();
      if (action === "claim" || action === "release") {
        const label = row.querySelector("small");
        label.textContent = label.textContent.split(" · ").slice(0,2).join(" · ") +
          (data.owner ? " · " + data.owner : "");
        button.dataset.inboxAction = data.owner ? "release" : "claim";
        button.textContent = data.owner ? "Unassign me" : "Assign to me";
        return;
      }
      if (action === "check") {
        const answer = data.answer;
        delete row.dataset.revision;
        result.replaceChildren();
        if (answer.status !== "answered") {
          result.textContent = "No public answer in this edition.";
          return;
        }
        row.dataset.revision = answer.revision;
        result.append(el("small", "Public catalog · " + answer.edition), el("p",answer.passage));
        const citation = el("a",answer.title);
        citation.href = answer.url;
        result.append(citation);
        return;
      }
      row.remove();
      const count = box.querySelectorAll("li").length;
      box.querySelector("summary span").textContent = count;
      if (count) box.querySelector("summary").focus();
      else {
        box.remove();
        root.querySelector('.fura-library [name="q"]').focus();
      }
      status.textContent = "Question resolved";
      setTimeout(() => { if (status.textContent === "Question resolved") status.textContent = ""; }, 2000);
    } catch {
      status.textContent = "Couldn’t update this question. Refresh and try again.";
    } finally {
      button.disabled = false;
      row.removeAttribute("aria-busy");
    }
  });

  document.addEventListener("toggle", event => {
    if (!event.target.matches(".fura-new-page")) return;
    const summary = event.target.querySelector("summary");
    summary.title = event.target.open ? "Close new page" : "New page";
    summary.setAttribute("aria-label", summary.title);
    if (event.target.open) prepareNewPage(event.target);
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

    const send = (action, fields) => organize(token, slug, action, fields, request.signal);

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
    title.textContent = opener.closest("li").querySelector("strong").title;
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
          followMove(result.url);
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
