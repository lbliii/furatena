/* Studio components use plain data. Never activate author HTML or arbitrary URLs. */
const fence = "```";
const label = name => name === "seealso" ? "See also" : name[0].toUpperCase() + name.slice(1);
const titles = {callout: "Callout", tabs: "Code tabs", code: "Code block", image: "Image", link: "Link", table: "Table"};
const languages = /^\w+$/;
const unsafeFence = /\x60{3}|^\s*:{3,}/m;

// Patitas has already identified a table. Keep the original delimiter spelling
// and cell whitespace. Complex or irregular tables remain intact in Source.
const maxRows = 100, maxCols = 20;
function tableFrom(raw) {
  const lines = raw.split("\n");
  if (lines.length < 3 || lines.length > maxRows + 1 || raw.includes("\\\\")) return;
  const rows = lines.map(line => line.trim().replace(/^\||(?<!\\)\|$/g, "").split(/(?<!\\)\|/));
  const [align] = rows.splice(1, 1);
  if (align.length > maxCols || !align.every(cell => /^\s*:?-+:?\s*$/.test(cell)) ||
      !rows.every(row => row.length === align.length)) return;
  return {type:"table", rows, align};
}

export function componentFrom(raw, kind, callouts) {
  if (kind === "table") return tableFrom(raw) || {type:"source", text:raw};
  if (callouts.includes(kind)) {
    const match = raw.match(/^:::\{(\w+)\}(?: ([^\n]+))?\n([\s\S]+)\n:::$/);
    if (match && !/^\s*:/m.test(match[3])) {
      return {type: "callout", tone: kind, title: match[2] || "", text: match[3]};
    }
  }
  if (kind === "image") {
    const image = raw.match(/^!\[([^\]\n]*)\]\(([^()\s]+)\)$/);
    if (image) return {type: "image", text: image[1], url: image[2]};
  }
  if (kind === "code") {
    const code = raw.match(/^\x60{3}(\w*)\n([\s\S]*?)\n\x60{3}$/);
    if (code) return {type: "code", language: code[1], text: code[2]};
  }
  if (kind === "code-tabs") {
    const match = raw.match(/^::::\{code-tabs\}\n(?::sync: ([\w-]+)\n)?\n?([\s\S]+)\n::::$/);
    if (match) {
      const tabs = [];
      const rest = match[2].replace(/^\x60{3}(\w+) title="([^"\n]+)"\n([\s\S]*?)\n\x60{3}$/gm,
        (_, language, title, text) => { tabs.push({language, title, text}); return ""; });
      if (!rest.trim() && tabs.length >= 2 && tabs.every(tab => !unsafeFence.test(tab.text))) {
        return {type: "tabs", sync: match[1], tabs};
      }
    }
  }
  return {type: "source", text: raw};
}

export function componentMarkdown(data) {
  switch (data.type) {
    case "table":
      return [data.rows[0], data.align, ...data.rows.slice(1)].map(row => "|" + row.join("|") + "|").join("\n");
    case "image": return "![" + data.text + "](" + data.url + ")";
    case "callout": return ":::{"+ data.tone + "}" + (data.title ? " " + data.title : "") + "\n" + data.text + "\n:::";
    case "tabs": {
      const sync = data.sync ? ":sync: " + data.sync + "\n" : "";
      return "::::{code-tabs}\n" + sync + "\n" + data.tabs.map(tab =>
        fence + tab.language + ' title="' + tab.title + '"\n' + tab.text + "\n" + fence
      ).join("\n\n") + "\n::::";
    }
    case "code": return fence + data.language + "\n" + data.text + "\n" + fence;
    default: return data.text;
  }
}

function element(tag, text = "") {
  const item = document.createElement(tag);
  item.textContent = text;
  return item;
}

function button(text, click) {
  const item = element("button", text);
  item.type = "button";
  item.onclick = click;
  return item;
}

function grid(data, edit, selected) {
  const table = element("table");
  table.setAttribute("aria-label", "Table cells");
  data.rows.forEach((row, r) => {
    const tr = table.insertRow();
    row.forEach((raw, c) => {
      const cell = element(r ? "td" : "th");
      const text = raw.trim().replaceAll("\\|", "|");
      if (edit) {
        const input = element("input");
        input.setAttribute("aria-label", (r ? "Row " + r : "Header") + ", column " + (c + 1));
        input.value = text;
        input.placeholder = r ? "" : "Heading";
        input.onfocus = () => selected(r, c);
        input.oninput = () => {
          const escaped = input.value.trim().replace(/(?<!\\)\|/g, "\\|");
          row[c] = input.value === text ? raw : " " + escaped + " ";
        };
        input.onkeydown = event => {
          if (event.key !== "Enter" || event.ctrlKey || event.metaKey) return;
          event.preventDefault();
          const next = table.rows[r + (event.shiftKey ? -1 : 1)];
          next?.cells[c].firstChild.focus();
        };
        cell.append(input);
      } else {
        cell.textContent = text;
        const rule = data.align[c].trim();
        cell.dataset.align = rule.endsWith(":") ? (rule.startsWith(":") ? "center" : "right") : "left";
      }
      tr.append(cell);
    });
  });
  return table;
}

function editGrid(inputs, data, [r,c]) {
  const {rows, align} = data;
  const actions = element("div");
  actions.className = "fura-code-options";
  const viewport = element("div");
  viewport.className = "fura-cell-grid";
  inputs.append(actions, viewport);
  function draw() {
    const table = grid(data, true, (row, col) => {
      r = row;
      c = col;
      removeRow.disabled = !r || rows.length <= 2;
    });
    viewport.replaceChildren(table);
    addRow.disabled = rows.length >= maxRows;
    addCol.disabled = align.length >= maxCols;
    removeCol.disabled = align.length <= 1;
    table.rows[r].cells[c].firstChild.focus();
  }
  const addRow = tool("row-add", "Add row below", () => {
    rows.splice(++r, 0, Array(align.length).fill("  "));
    draw();
  });
  const addCol = tool("column-add", "Add column right", () => {
    align.splice(++c, 0, " --- ");
    for (const row of rows) row.splice(c, 0, "  ");
    draw();
  });
  const removeRow = tool("row-remove", "Remove row", () => {
    rows.splice(r, 1);
    r = Math.min(r, rows.length - 1);
    draw();
  });
  const removeCol = tool("column-remove", "Remove column", () => {
    align.splice(c, 1);
    for (const row of rows) row.splice(c, 1);
    c = Math.min(c, align.length - 1);
    draw();
  });
  actions.append(addRow, addCol, removeRow, removeCol);
  draw();
}

function validUrl(value, image) {
  if (!value || /[\s()<>\\]|^\/\//.test(value)) return false;
  try {
    const url = new URL(value, location.origin);
    return !url.username && !url.password && (url.protocol === "https:" ||
      (url.protocol === "http:" && url.origin === location.origin) || (!image && url.protocol === "mailto:"));
  } catch { return false; }
}

export function renderComponent(data, selected = 0) {
  const box = element("div");
  box.className = "fura-block-preview";
  box.dataset.kind = data.type;
  switch (data.type) {
    case "table":
      box.append(grid(data, false));
      break;
    case "callout":
      box.dataset.tone = data.tone;
      box.append(element("strong", data.title || label(data.tone)), element("div", data.text));
      break;
    case "image": {
      const url = validUrl(data.url, true) && new URL(data.url, location.origin);
      // External images stay inert while drafting. Never request author routes.
      if (url && url.origin === location.origin && /^\/(?:docs-theme|docs-presentation|docs-assets|images|assets|media)\//.test(url.pathname)
          && /\.(?:png|jpe?g|gif|webp|avif|svg)$/i.test(url.pathname)) {
        const image = element("img");
        image.alt = data.text;
        image.title = data.text;
        image.onerror = () => image.replaceWith(element("span", "Image unavailable · check the path"));
        image.src = url.href;
        box.append(image);
      } else if (data.url) {
        box.append(element("strong", data.text || "Image description"), element("small", data.url));
      }
      break;
    }
    case "tabs": {
      const strip = element("div");
      strip.className = "fura-code-options";
      strip.setAttribute("role", "group");
      strip.setAttribute("aria-label", "Preview code tabs");
      const code = element("pre");
      const activate = i => {
        [...strip.children].forEach((tab, n) => tab.setAttribute("aria-pressed", String(i === n)));
        code.textContent = data.tabs[i].text;
      };
      data.tabs.forEach((tab, i) => strip.append(button(tab.title || "Tab " + (i + 1), () => activate(i))));
      activate(selected);
      box.append(strip, code);
      break;
    }
    case "link": box.append(element("strong", data.text), element("small", data.url)); break;
    default:
      box.append(element("small", data.type === "source" ? "Source block" : data.language || "Code"),
        element("pre", data.text));
  }
  return box;
}

function tool(icon, label, click) {
  return window.FuraAuthor.tool(button("", click), icon, label);
}

async function addImage(dialog, file) {
  const encoded = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
  const form = dialog.closest("form");
  const response = await fetch(form.action, {
    method:"POST", headers:{"X-CSRF-Token":form.elements._csrf_token.value},
    body:new URLSearchParams({mode:"import-image", visibility:"public", image:encoded}),
    signal:AbortSignal.timeout(30000),
  });
  if (response.status === 403) throw new Error("A publisher can add public images.");
  if ([413,422].includes(response.status)) throw new Error("Choose a smaller still PNG, JPEG or WebP.");
  const result = await response.json();
  if (!response.ok || !result.ok) throw new Error("Check write access to site images.");
  return result.url;
}

const choices = [
  ["callout", "Callout", "Highlight a note, tip or warning", "info"],
  ["tabs", "Code tabs", "Switch between examples", "tabs"],
  ["image", "Image", "Add an image and description", "image"],
  ["table", "Table", "Arrange rows and columns", "table"],
  ["code", "Code block", "Show a single snippet", "code"],
  ["heading", "Heading", "Start a new section", "heading"],
  ["bullets", "Bullet list", "Group related points", "list"],
  ["ordered", "Numbered list", "Write a sequence of steps", "ordered"],
  ["link", "Link", "Connect to another page", "link"],
];

export function insertDialog(dialog, {callouts, images, canImport}, selection, onApply, onReturn,
  existing = null, editing = !!existing, {cell = [0,0], file} = {}) {
  const content = dialog.querySelector("[data-insert-content]");
  const heading = dialog.querySelector("h2");
  const error = dialog.querySelector("[data-insert-error]");
  const footer = dialog.querySelector("footer");
  const submit = dialog.querySelector("[data-apply]");
  const cancel = dialog.querySelector("[data-close]");
  const close = () => { dialog.close(); onReturn(); };
  const unlink = tool("unlink", "Remove link", () => apply({type:"unlink"}));
  if (editing && existing?.type === "link") submit.before(unlink);
  dialog.querySelectorAll("[data-close]").forEach(control => control.onclick = close);
  dialog.onclose = () => {
    content.replaceChildren();
    unlink.remove();
    dialog.onkeydown = null;
    dialog.oncancel = dialog.ondrop = dialog.ondragover = dialog.onpaste = null;
    submit.onclick = null;
    onReturn();
  };
  const apply = data => {
    onApply(data);
    close();
  };
  function configure(data) {
    if (!titles[data.type]) return apply(data);
    submit.disabled = false;
    heading.textContent = titles[data.type];
    window.FuraAuthor.tool(submit, "check", editing ? "Apply changes" : "Insert " + titles[data.type].toLowerCase());
    footer.hidden = false;
    error.hidden = true;
    content.replaceChildren();
    let tab = 0;
    const preview = element("div");
    preview.className = "fura-block-sample";
    const refresh = () => {
      error.hidden = true;
      if (data.type === "image" && !file && !data.url) preview.replaceChildren();
      else if (data.type === "callout" || (data.type === "image" && !file)) {
        preview.replaceChildren(renderComponent(data));
      }
    };
    const inputs = element("div");
    function field(key, title, placeholder, type = "input", target = data) {
      const wrapper = element("label", title);
      const input = element(type);
      if (type === "select") {
        for (const tone of callouts) input.add(new Option(label(tone), tone));
      }
      input.value = target[key] || "";
      input.placeholder = placeholder;
      input.autocomplete = "off";
      input.spellcheck = !["url", "language"].includes(key) && !["tabs", "code"].includes(data.type);
      input.oninput = () => { target[key] = input.value; refresh(); };
      wrapper.append(input);
      inputs.append(wrapper);
      return input;
    }
    function tabFields() {
      inputs.replaceChildren();
      const nav = element("div");
      nav.className = "fura-code-options";
      nav.setAttribute("role", "group");
      nav.setAttribute("aria-label", "Edit code tabs");
      data.tabs.forEach((entry, i) => {
        const control = button(entry.title || "Tab " + (i + 1), () => { tab = i; tabFields(); });
        control.setAttribute("aria-pressed", String(i === tab));
        nav.append(control);
      });
      nav.append(tool("plus", "Add tab", () => {
        tab = data.tabs.push({title: "", language: "", text: ""}) - 1;
        tabFields();
      }));
      inputs.append(nav);
      const current = data.tabs[tab];
      const name = field("title", "Tab label", "e.g. Python", "input", current);
      name.addEventListener("input", () => {
        nav.children[tab].textContent = current.title || "Tab " + (tab + 1);
      });
      field("language", "Language", "e.g. python", "input", current);
      field("text", "Code", "Paste a snippet", "textarea", current);
      const actions = element("div");
      actions.className = "fura-code-options";
      function move(delta) {
        data.tabs.splice(tab, 1);
        data.tabs.splice(tab += delta, 0, current);
        tabFields();
      }
      const left = tool("arrow-left", "Move left", () => move(-1));
      const right = tool("arrow-right", "Move right", () => move(1));
      const remove = tool("trash", "Remove tab", () => {
        data.tabs.splice(tab, 1);
        tab = Math.min(tab, data.tabs.length - 1);
        tabFields();
      });
      left.disabled = tab === 0;
      right.disabled = tab === data.tabs.length - 1;
      remove.disabled = data.tabs.length <= 2;
      if (!left.disabled) actions.append(left);
      if (!right.disabled) actions.append(right);
      if (!remove.disabled) actions.append(remove);
      inputs.append(actions);
      name.focus();
      refresh();
    }
    content.append(inputs);
    if (data.type === "callout" || data.type === "image") content.append(preview);
    if (data.type === "table") {
      data.rows ??= [["  ", "  "], ["  ", "  "]];
      data.align ??= [" --- ", " --- "];
      editGrid(inputs, data, cell);
    } else if (data.type === "tabs") tabFields();
    else if (data.type === "callout") {
      field("tone", "Style", "", "select");
      field("title", "Title (optional)", "Use the style name");
      field("text", "Message", "What does the reader need to know?", "textarea");
    } else if (data.type === "code") {
      field("language", "Language", "e.g. bash");
      field("text", "Code", "Paste a snippet", "textarea");
    } else {
      const address = field("url", data.type === "image" ? "Image path or URL" : "Destination", "/path or https://…");
      const alt = field("text", data.type === "image" ? "Image description" : "Link text", "Describe the " + data.type);
      if (data.type === "image") {
        const path = address.parentElement;
        const picker = element("input");
        picker.type = "file";
        picker.accept = "image/png,image/jpeg,image/webp";
        picker.hidden = true;
        picker.setAttribute("aria-label", "Choose site image file");
        const upload = tool("upload", "Choose image file", () => picker.click());
        const clear = tool("close", "Use image address", () => choose(null));
        const notice = element("small", "This image will be public, even for drafts.");
        const row = element("div");
        row.className = "fura-import-row";
        const gallery = element("div");
        gallery.className = "fura-site-images";
        gallery.setAttribute("role", "group");
        gallery.setAttribute("aria-label", "Site images");
        function showImages(open) {
          gallery.hidden = !open;
          library.setAttribute("aria-expanded", String(open));
          gallery.replaceChildren();
          if (!open) return;
          const list = element("div");
          const search = element("input");
          search.type = "search";
          search.setAttribute("aria-label", "Find an image");
          search.placeholder = "Find an image…";
          search.oninput = () => {
            const term = search.value.trim().toLowerCase();
            const matches = images.filter(name => name.toLowerCase().includes(term));
            list.replaceChildren();
            let cursor = 0;
            function batch() {
              for (const name of matches.slice(cursor, cursor + 24)) {
                const url = name.split("/").map(encodeURIComponent).join("/");
                const pick = button("", () => {
                  address.value = data.url = url;
                  showImages(false);
                  refresh();
                  alt.focus();
                });
                pick.title = name.split("/").pop();
                pick.setAttribute("aria-label", pick.title);
                pick.setAttribute("aria-pressed", String(data.url === url));
                const thumb = element("img");
                thumb.alt = "";
                thumb.loading = "lazy";
                thumb.src = url;
                pick.append(thumb);
                list.append(pick);
              }
              cursor += 24;
              if (cursor < matches.length) {
                const more = tool("more", "Show more images", () => {
                  more.remove();
                  batch();
                  list.children[cursor - 24].focus();
                });
                list.append(more);
              }
            }
            batch();
            if (!matches.length) list.textContent = "No matching images.";
          };
          if (images.length > 12) gallery.append(search);
          gallery.append(list);
          search.oninput();
        }
        const library = tool("image", "Site images", () => showImages(gallery.hidden));
        path.before(row);
        row.append(path, picker, library, upload, notice, clear);
        row.after(gallery);
        function choose(candidate) {
          file = candidate;
          picker.value = "";
          path.hidden = !!file;
          library.hidden = !!file || !images?.length;
          showImages(false);
          clear.hidden = notice.hidden = !file;
          upload.hidden = !canImport;
          preview.replaceChildren();
          window.FuraAuthor.tool(submit, "check", file ? "Add public image" :
            editing ? "Apply changes" : "Insert image");
          error.hidden = true;
          submit.disabled = !!file;
          if (!file) return refresh();
          alt.focus();
          const message = !canImport ? "Public imports need a publisher on a writable site." :
            file.size > 3000000 || !picker.accept.split(",").includes(file.type) ?
              "Choose one still PNG, JPEG or WebP under 3 MB." : "";
          if (message) {
            notice.textContent = message;
            return;
          }
          notice.textContent = "This image will be public, even for drafts.";
          // Only paint pixels locally. No URL, file name or bytes leave the tab before confirmation.
          createImageBitmap(file).then(bitmap => {
            try {
              if (candidate !== file || !preview.isConnected) return;
              if (Math.max(bitmap.width, bitmap.height) > 4096) {
                notice.textContent = "Use an image up to 4096 pixels per side.";
                return;
              }
              const canvas = element("canvas");
              const scale = Math.min(1, 840 / bitmap.width, 480 / bitmap.height);
              canvas.width = Math.max(1, Math.round(bitmap.width * scale));
              canvas.height = Math.max(1, Math.round(bitmap.height * scale));
              canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
              preview.append(canvas);
              submit.disabled = false;
            } finally { bitmap.close(); }
          }).catch(() => {
            if (candidate === file) notice.textContent = "Choose a valid PNG, JPEG or WebP image.";
          });
        }
        picker.onchange = () => { if (picker.files.length) choose(picker.files[0]); };
        dialog.ondragover = event => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); };
        dialog.ondrop = dialog.onpaste = event => {
          const files = (event.clipboardData || event.dataTransfer).files;
          if (!files.length) return;
          event.preventDefault();
          if (!cancel.disabled) choose(files[0]);
        };
        choose(file);
      }
    }
    refresh();
    submit.onclick = async () => {
      function fail(message, index) {
        if (index != null && index !== tab) { tab = index; tabFields(); }
        error.textContent = message;
        error.hidden = false;
        error.scrollIntoView({block: "nearest"});
      }
      if (data.type === "table") {
        if (data.rows[0].some(value => !value.trim())) return fail("Give each column a heading.");
        return apply(data);
      }
      if (data.type === "tabs") {
        const labels = new Set();
        for (const [i, item] of data.tabs.entries()) {
          const key = item.title.trim().toLowerCase();
          if (!key || /["\n]/.test(key) || labels.has(key)) return fail("Give each tab a unique label without double quotes.", i);
          labels.add(key);
          if (!languages.test(item.language)) return fail("Use a language name such as bash, python or text.", i);
          if (!item.text.trim() || unsafeFence.test(item.text)) return fail("Add code without nested fences.", i);
        }
      } else if (!data.text.trim()) return fail("Add " + (data.type === "image" ? "an image description." : "content to continue."));
      if (data.type === "image" && /[\[\]]/.test(data.text)) return fail("Remove square brackets from the description.");
      if (data.type === "image" && file) {
        submit.disabled = cancel.disabled = inputs.inert = true;
        dialog.oncancel = event => event.preventDefault();
        dialog.setAttribute("aria-busy", "true");
        try {
          data.url = await addImage(dialog, file);
          if (!images.includes(data.url)) images.unshift(data.url);
        } catch (reason) {
          return fail(reason instanceof TypeError || !reason.message ? "Image unavailable. Check the connection and try again." : reason.message);
        } finally {
          submit.disabled = cancel.disabled = inputs.inert = false;
          dialog.oncancel = null;
          dialog.removeAttribute("aria-busy");
        }
      }
      if (data.type === "code" && ((data.language && !languages.test(data.language)) || unsafeFence.test(data.text))) {
        return fail("Use a simple language name and code without nested fences.");
      }
      if (data.type === "callout" && /^\s*:/m.test(data.text)) return fail("Start the message with text. Use Source for nested directives.");
      if (["image", "link"].includes(data.type) && !validUrl(data.url, data.type === "image")) {
        return fail("Enter a site path or HTTPS URL. Encode spaces and parentheses.");
      }
      apply(data);
    };
    dialog.onkeydown = event => {
      if (file && event.key === "Enter" && event.target.matches("input")) {
        // A public asset outlives the draft. Do not upload on implicit form submission.
        event.preventDefault();
        submit.focus();
        return;
      }
      if (!event.defaultPrevented && event.key === "Enter" && (event.ctrlKey || event.metaKey || event.target.matches("input"))) {
        event.preventDefault();
        submit.click();
      }
    };
    if (data.type !== "table" && !file) inputs.querySelector("input,textarea,select").focus();
  }

  function picker() {
    heading.textContent = "Insert";
    footer.hidden = error.hidden = true;
    const search = element("input");
    search.type = "search";
    search.placeholder = "Find a block…";
    search.setAttribute("aria-label", "Find a block");
    const results = element("div");
    results.className = "fura-insert-list";
    content.replaceChildren(search, results);
    function filter() {
      results.replaceChildren();
      const query = search.value.trim().toLowerCase();
      const tone = callouts.find(value => value === query);
      for (const [type, title, hint, icon] of choices) {
        if (!(title + " " + hint).toLowerCase().includes(query) && !(tone && type === "callout")) continue;
        const item = button("", () => configure({
          type, text: selection, tone: tone || "note", title: "", url: "", language: "",
          ...(type === "tabs" ? {tabs: [{title:"", language:"", text:selection}, {title:"", language:"", text:""}]} : {}),
        }));
        const glyph = element("span");
        glyph.append(window.FuraAuthor.icon(icon) || "");
        glyph.setAttribute("aria-hidden", "true");
        item.append(glyph, title);
        results.append(item);
      }
      if (!results.childElementCount) results.append(element("p", "No matching blocks."));
    }
    search.oninput = filter;
    filter();
    dialog.onkeydown = event => {
      const buttons = [...results.querySelectorAll("button")];
      if (event.key === "Enter" && event.target === search) {
        event.preventDefault();
        buttons[0]?.click();
      }
      if (["ArrowUp","ArrowDown"].includes(event.key)) {
        event.preventDefault();
        const index = buttons.indexOf(document.activeElement);
        const next = index + (event.key === "ArrowUp" ? -1 : 1);
        if (next < 0 || !buttons.length) search.focus();
        else buttons[next % buttons.length].focus();
      }
    };
    search.focus();
  }
  dialog.showModal();
  if (existing) configure(structuredClone(existing));
  else picker();
}
