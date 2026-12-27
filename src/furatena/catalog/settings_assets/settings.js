"use strict";
const $ = (id) => document.getElementById(id);
const csrf = document.querySelector('meta[name="csrf-token"]').content;
const copy = structuredClone;
let state,
  page,
  draft,
  dirty = false,
  dark = false,
  mobile = false,
  selected,
  article;
const localAssets = new Map();
let systemPage = "";
let returnScroll;

function message(text = "", error = false) {
  const target = $("modal").open ? $("dialogStatus") : $("message");
  target.textContent = text;
  target.className = error ? "error" : "";
  if (text && !$("modal").open) target.scrollIntoView({ block: "nearest" });
}
function run(fn) {
  return async (event) => {
    try {
      await fn(event);
    } catch (error) {
      message(error.message, true);
    }
  };
}
async function request(action, params = {}) {
  const response = await fetch(location.pathname, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    body: JSON.stringify({
      action,
      kind: page,
      revision: state?.[page]?.revision,
      ...params,
    }),
  });
  const data = await response.json();
  if (!response.ok)
    throw new Error(
      data.error || "Reload and sign in to the author workspace.",
    );
  return data;
}
function el(parent, tag, text, cls) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (cls) element.className = cls;
  parent.append(element);
  return element;
}
function reset(id) {
  const node = $(id);
  node.replaceChildren();
  return node;
}
function button(parent, title, fn, primary = false) {
  const node = el(parent, "button", title, primary ? "primary" : "");
  node.onclick = run(fn);
  return node;
}
// Settings is a standalone, script-only document. Keep each icon named
// for keyboard and assistive technology users, including after a toggle.
const icons = {
  edit: "M4 17 17 4l3 3L7 20H4z M14 7l3 3",
  download: "M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5",
  history: "M4 4v5h5 M4 9a9 9 0 1 1 0 6 M12 7v5l3 2",
  moon: "M20 14A9 9 0 0 1 10 3a9 9 0 1 0 10 11Z",
  sun: "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0 M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1",
  mobile: "M7 3h10v18H7z M11 18h2",
  desktop: "M3 4h18v12H3z M12 16v4m-4 0h8",
  close: "m5 5 14 14M19 5 5 19",
  eye: "M2 12q10-15 20 0-10 15-20 0Z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  back: "M20 12H4m7-7-7 7 7 7",
};
function icon(node, name, title) {
  node.classList.add("icon");
  node.setAttribute("aria-label", title);
  node.title = title;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", icons[name]);
  svg.append(path);
  node.replaceChildren(svg);
}
icon($("close"), "close", "Close");
function dialog(title) {
  $("title").textContent = title;
  const body = reset("dialogBody");
  el(body, "p").id = "dialogStatus";
  if (!$("modal").open) $("modal").showModal();
  return body;
}
$("close").onclick = () => $("modal").close();
function section(parent, title) {
  const group = el(parent, "fieldset");
  el(group, "h2", title);
  return group;
}
function input(parent, title, value, fn, type = "text") {
  const label = el(parent, "label", title, type === "checkbox" ? "check" : "");
  const box = el(label, type === "textarea" ? "textarea" : "input");
  if (type !== "textarea") box.type = type;
  if (type === "checkbox") box.checked = value;
  else box.value = value;
  box.oninput = run(() => fn(type === "checkbox" ? box.checked : box.value));
  return box;
}
function select(parent, title, pairs, value, fn) {
  const label = el(parent, "label", title);
  const box = el(label, "select");
  for (const [id, name] of pairs) box.add(new Option(name, id));
  box.value = value;
  box.onchange = run(() => fn(box.value));
  return box;
}
function choices(values) {
  return values.map((v) => [v, v]);
}
function edit() {
  dirty = true;
  message();
  if (page === "brand") previewBrand();
}
function imageHint(parent, identity, key, slot) {
  const hint = el(parent, "small");
  const icon = key === "favicon";
  const source = identity[key] || identity.logo;
  if (key === "dark_logo" && identity.dark_logo && !identity.logo) {
    hint.textContent = "Add a primary logo to use this dark variant.";
    return;
  }
  if (!source) {
    hint.textContent = icon ? "No custom icon." : "Site name only.";
    return;
  }
  const inherited = identity[key] ? "" : "Uses the primary logo. ";
  hint.textContent = inherited;
  const url = localAssets.get(source);
  if (!url) return;
  const image = new Image();
  image.onload = () => {
    const { naturalWidth: w, naturalHeight: h } = image;
    const vector = url.startsWith("data:image/svg+xml") || source.endsWith(".svg");
    const size = vector ? "Scalable SVG" : w + " × " + h + " px";
    const warning = icon && (w !== h || (!vector && w < 32))
      ? " Check at tab size. Use a square icon, ideally 32 × 32 px or larger."
      : "";
    const mismatch = slot && !vector && w * slot.height !== h * slot.width;
    hint.textContent = inherited + size + "." + warning +
      (mismatch ? " Different aspect ratio. Check what gets cropped." : "");
  };
  image.onerror = () => {
    hint.textContent = "Unable to preview this image.";
  };
  image.src = url;
}
function file(parent, title, accept, fn) {
  const box = el(el(parent, "label", title), "input");
  box.type = "file";
  box.accept = accept;
  box.onchange = run(async () => {
    if (box.files.length) await fn(box.files[0]);
  });
}
function download(filename, content) {
  const url = URL.createObjectURL(
    new Blob([content], { type: "text/plain;charset=utf-8" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
function readFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("Choose a readable file."));
    reader.readAsDataURL(file);
  });
}
async function asset(file, font = false) {
  if (file.size > (font ? 3000000 : 1000000))
    throw new Error("Choose a smaller file.");
  const local = await readFile(file);
  const result = await request("upload", {
    name: file.name,
    font,
    bytes: local.split(",")[1],
  });
  localAssets.set(result.path, local);
  return result.path;
}
function go(next) {
  if (dirty && !confirm("Discard unsaved edits?")) return;
  page = next;
  dirty = false;
  selected = null;
  article = null;
  systemPage = "";
  returnScroll = undefined;
  const data = state[page];
  draft = copy(
    data?.data ??
      (data?.rules
        ? { overrides: data.overrides, team_settings: data.team_settings }
        : {}),
  );
  message();
  render();
}
async function reload(next) {
  state = await request("read");
  const kit = state.brand?.data ?? state.brand?.effective;
  for (const [path, url] of Object.entries(state.brand?.previews ?? {})) {
    if (!localAssets.has(path)) localAssets.set(path, url);
    for (const [family, file] of Object.entries(kit.font_files ?? {})) {
      if (file === path)
        document.fonts.add(new FontFace(family, 'url("' + url + '")'));
    }
  }
  dirty = false;
  go(next || (state.brand ? "brand" : state.standards ? "standards" : "guide"));
}
function render() {
  const nav = reset("nav"),
    editor = reset("editor"),
    actions = reset("reviews"),
    tools = reset("actions");
  reset("preview").removeAttribute("style");
  $("preview").className = "";
  reset("toolbar");
  $("canvas").append(reset("notes"));
  for (const [id, title] of Object.entries({
    brand: "Brand kit",
    standards: "Standards",
    guide: "Author view",
    mcp: "MCP preview",
  })) {
    if ((id === "brand" || id === "standards") && !state[id]) continue;
    if (
      (id === "guide" || id === "mcp") &&
      !state.standards &&
      !Object.keys(state.guidance).length
    )
      continue;
    button(nav, title, () => go(id)).setAttribute("aria-pressed", page === id);
  }
  if (state.team !== "default" || state.site !== "default")
    el(editor, "small", state.team + " / " + state.site);
  if (page === "guide" || page === "mcp") {
    readGuidance(editor);
    return;
  }
  if (page === "brand") brand(editor);
  else library(editor);
  tools.className = "buttons";
  const submitButton = button(tools, "Submit", submit, true);
  submitButton.title = "Submit for review";
  submitButton.setAttribute("aria-label", submitButton.title);
  // A phone puts the preview below the form. Preserve the editing position.
  if (page === "brand") {
    const jump = button(tools, "", () => {
      returnScroll = window.scrollY;
      $("canvas").scrollIntoView();
      $("preview-back").focus({ preventScroll: true });
    });
    icon(jump, "eye", "Jump to preview");
    jump.classList.add("phone-only");
    jump.id = "preview-jump";
  }
  if (state.admin) {
    icon(button(tools, "", yamlEditor), "edit", "Edit YAML");
    if (page === "brand")
      icon(button(tools, "", async () => {
        const result = await request("download", { data: draft });
        download(
          "brand.zip",
          Uint8Array.from(atob(result.archive), (c) => c.charCodeAt(0)),
        );
      }), "download", "Download kit");
    icon(button(tools, "", historyView), "history", "Version history");
    const drafts = state[page].drafts;
    if (drafts.length) {
      el(actions, "h3", "Pending review");
      for (const item of drafts)
        button(
          actions,
          "Review · " + item.actor + " · " + item.id.slice(0, 7),
          () => review(item.id),
        );
    }
  }
  el(
    actions,
    "p",
    "Private until approved. Reload to discard edits.",
  );
}
function artwork(editor, slots) {
  const names = Object.keys(slots);
  const inactive = Object.keys(draft.artwork ?? {}).filter(name => !names.includes(name));
  if (!names.length && !inactive.length) return;
  const panel = section(editor, "Theme artwork");
  el(panel, "p", "Use SVG, PNG or WebP up to 1 MB. Sizes are recommendations. Check text over images at each crop.");
  for (const name of [...names, ...inactive]) {
    const slot = slots[name];
    const entry = draft.artwork?.[name];
    const field = el(panel, "div", undefined, "art-slot");
    el(field, "strong", name);
    if (slot) {
      el(field, "p", slot.purpose);
      el(field, "small", [slot.kind, slot.width + " × " + slot.height + " px", slot.decorative ? "decorative" : "alt text required"].join(" · "));
      el(field, "p", slot.crop);
      el(field, "p", "Without an upload · " + slot.fallback);
      if (slot.kind !== "bundled") {
        file(field, (entry ? "Replace image for " : "Image for ") + name, ".png,.webp,.svg", async (f) => {
          const src = await asset(f);
          draft.artwork ??= {};
          draft.artwork[name] = {src, alt: ""};
          edit();
          render();
        });
        if (!entry && slot.kind === "required") el(field, "strong", "Add an image before approval.");
        if (entry) {
          imageHint(field, entry, "src", slot);
          if (!slot.decorative)
            input(field, "Alt text for " + name, entry.alt ?? "", (v) => {
              entry.alt = v;
              edit();
            }).maxLength = 120;
        }
      }
    } else el(field, "p", "Inactive slot. Remove this image before approval.");
    if (entry)
      button(field, "Remove " + name, () => {
        delete draft.artwork[name];
        if (!Object.keys(draft.artwork).length) delete draft.artwork;
        edit();
        render();
      });
  }
}
function previewArtwork(box, kit) {
  for (const [name, slot] of Object.entries(state.brand.slots ?? {})) {
    const entry = kit.artwork?.[name];
    const source = entry && localAssets.get(entry.src);
    const row = el(box, "figure");
    if (source && slot.kind !== "bundled") {
      const image = el(row, "img");
      image.alt = slot.decorative ? "" : entry.alt || "";
      image.style.aspectRatio = slot.width + " / " + slot.height;
      image.style.setProperty("--crop-width", 320 * slot.width / slot.height + "px");
      image.src = source;
      el(row, "figcaption", name + " · Center crop preview. Check the final layout.");
    } else el(row, "figcaption", name + " · " + slot.fallback);
  }
}
function systemPages(editor, info) {
  const panel = section(editor, "System pages");
  const labels = Object.entries(info.system_pages);
  select(panel, "Page to customize", [
    ["", "Choose a page"],
    ...labels.map(([key, title]) => [key, /^\d+$/.test(key) ? key + " · " + title : title]),
  ], systemPage, (key) => {
    systemPage = key;
    render();
  });
  if (!systemPage) return;
  const key = systemPage;
  const entry = draft.system_pages?.[key] ?? {};
  function update(fields) {
    Object.assign(entry, fields);
    for (const field of Object.keys(entry)) if (!entry[field]) delete entry[field];
    draft.system_pages ??= {};
    if (Object.keys(entry).length) draft.system_pages[key] = entry;
    else delete draft.system_pages[key];
    if (!Object.keys(draft.system_pages).length) delete draft.system_pages;
    edit();
  }
  el(panel, "p", "Leave fields blank to use the default. Only public copy and artwork belong here.");
  for (const [field, title, hint] of [
    ["headline", "Headline", info.system_pages[key]],
    ["body", "Message", "Help readers find their next step"],
    ["action", "Link label", "Browse guides"],
    ["href", "Site path", "/docs/"],
  ]) {
    const box = input(panel, title, entry[field] || "", (v) => update({[field]: v}));
    box.maxLength = 120;
    box.placeholder = hint;
  }
  el(panel, "small", "Use a published site path without the hosting prefix. The link label and path go together.");
  file(panel, "Page illustration", ".png,.webp,.svg", async (f) => {
    const src = await asset(f);
    update({src, alt: ""});
    render();
  });
  el(panel, "small", "SVG, PNG or WebP up to 1 MB. A landscape illustration works well.");
  if (entry.src) {
    input(panel, "Image description", entry.alt || "", (alt) => update({alt})).maxLength = 120;
    el(panel, "small", "Leave blank for decorative artwork.");
    button(panel, "Remove illustration", () => {
      update({src: "", alt: ""});
      render();
    });
  }
  if (draft.system_pages?.[key]) button(panel, "Restore page defaults", () => {
    delete draft.system_pages[key];
    if (!Object.keys(draft.system_pages).length) delete draft.system_pages;
    edit();
    render();
  });
}
async function previewSharing() {
  const body = dialog("Link preview");
  const status = $("dialogStatus");
  status.textContent = "Rendering your draft…";
  const result = await request("preview", { data: draft, social: true });
  if (!status.isConnected || !$("modal").open) return;
  status.textContent = "Sample page with your default artwork. A page can supply its own image.";
  const formats = el(body, "div", undefined, "buttons");
  const image = el(body, "img", undefined, "social-sample");
  image.alt = "Link preview for Getting started";
  const buttons = [];
  function show(format) {
    image.src = "data:image/" + (format === "jpg" ? "jpeg" : "png") + ";base64," + result.social[format];
    for (const b of buttons) b.setAttribute("aria-pressed", b.value === format);
  }
  for (const [format, title] of [["png", "Open Graph · 1200 × 630"], ["jpg", "X · 1200 × 600"]]) {
    const b = button(formats, title, () => show(format));
    b.value = format;
    buttons.push(b);
  }
  show("png");
}

function sharing(editor, info) {
  const group = section(editor, "Link previews");
  el(group, "p", "Choose a background for shared links or upload a finished card.");
  const list = el(group, "div", undefined, "social-options");
  let uploadVersion = 0;
  for (const pattern of info.social_patterns) {
    const tile = el(list, "label");
    const radio = el(tile, "input");
    radio.type = "radio";
    radio.name = "social-pattern";
    radio.value = pattern;
    radio.checked = !draft.social_image && (draft.social_pattern ?? "minimal") === pattern;
    radio.onchange = () => {
      uploadVersion++;
      draft.social_pattern = pattern;
      delete draft.social_image;
      edit();
      upload.classList.remove("chosen");
      thumb.style.removeProperty("background-image");
    };
    el(tile, "span", undefined, "pattern " + pattern);
    el(tile, "span", pattern[0].toUpperCase() + pattern.slice(1));
  }
  const upload = el(list, "label");
  const picker = el(upload, "input");
  picker.type = "file";
  picker.accept = ".png";
  picker.setAttribute("aria-label", "Custom artwork");
  const thumb = el(upload, "span", undefined, "pattern custom");
  thumb.setAttribute("aria-hidden", "true");
  el(upload, "span", "Custom");
  function showUpload() {
    upload.classList.add("chosen");
    const src = localAssets.get(draft.social_image);
    if (src) thumb.style.backgroundImage = 'url("' + src + '")';
  }
  if (draft.social_image) showUpload();
  picker.onchange = run(async () => {
    const file = picker.files[0];
    picker.value = "";
    if (!file) return;
    const target = draft;
    const version = ++uploadVersion;
    const error = "Choose a still 1200 × 630 PNG up to 1 MB.";
    if (file.size > 1000000 || file.type !== "image/png") throw new Error(error);
    const image = new Image();
    image.src = await readFile(file);
    try {
      await image.decode();
    } catch {
      throw new Error(error);
    }
    if (image.naturalWidth !== 1200 || image.naturalHeight !== 630) throw new Error(error);
    if (draft !== target || version !== uploadVersion) return;
    const path = await asset(file);
    if (draft !== target || version !== uploadVersion) return;
    draft.social_image = path;
    edit();
    render();
  });
  el(group, "small", "Custom artwork replaces the entire card. Use a 1200 × 630 PNG up to 1 MB.");
  button(group, "Preview link", previewSharing).className = "social-preview";
}

function brand(editor) {
  el(editor, "h1", "Brand kit");
  const info = state.brand;
  if (!state.admin) {
    el(
      editor,
      "p",
      "Choose the values delegated to your site. Locked values follow the controlling policy.",
    );
    for (const [key, rule] of Object.entries(info.rules)) {
      const label = key === "accent" ? "Accent color" : "Heading font";
      if (rule.locked_by) {
        el(editor, "h3", label + " · " + rule.value);
        el(editor, "p", "Locked by " + rule.locked_by);
        continue;
      }
      select(
        editor,
        label,
        [["", "Inherit · " + rule.default], ...choices(rule.allowed)],
        draft.overrides[key] || "",
        (v) => {
          if (v) draft.overrides[key] = v;
          else delete draft.overrides[key];
          edit();
        },
      );
    }
    if (info.team_settings)
      teamFields(editor, draft.team_settings, info.organization);
  } else {
    systemPages(editor, info);
    sharing(editor, info);
    if (!draft.governance) {
      const theme = section(editor, "Site styling");
      input(theme, "Keep existing site identity, fonts and colors", !!draft.inherit_theme, (v) => {
        draft.inherit_theme = v;
        edit();
        render();
      }, "checkbox");
      if (draft.inherit_theme) {
        el(theme, "p", "Link previews use the site theme. The site preview uses sample colors.");
        artwork(editor, info.slots ?? {});
        brandToolbar();
        return;
      }
    }
    const id = draft.identity;
    const identity = section(editor, "Identity");
    input(identity, "Site name", id.name, (v) => {
      id.name = v;
      edit();
    });
    el(
      identity,
      "p",
      "Images are optional. Use a square mark or icon in SVG, PNG or WebP up to 1 MB. Raster images can be up to 4096 px per side.",
    );
    for (const [key, title] of Object.entries({
      logo: "Logo",
      dark_logo: "Dark logo",
      favicon: "Favicon",
    })) {
      file(identity, title, ".png,.webp,.svg", async (f) => {
        id[key] = await asset(f);
        edit();
        render();
      });
      imageHint(identity, id, key);
      if (id[key])
        button(identity, "Remove " + title.toLowerCase(), () => {
          id[key] = "";
          edit();
          render();
        });
    }
    input(
      identity,
      "Show Furatena credit",
      id.show_credit,
      (v) => {
        id.show_credit = v;
        edit();
      },
      "checkbox",
    );
    artwork(editor, info.slots ?? {});
    const colors = section(editor, "Color palette");
    const mode = dark ? "dark" : "light";
    const swatches = el(colors, "div", undefined, "swatches");
    if (!draft.governance) {
      for (const [title, pair] of Object.entries(state.pairs)) {
        const b = button(swatches, "", () => {
          draft.colors.light.accent = pair[0];
          draft.colors.dark.accent = pair[1];
          edit();
          render();
        });
        b.title = title;
        b.setAttribute("aria-label", title);
        b.style.backgroundColor = pair[0];
        b.setAttribute("aria-pressed", pair[0] === draft.colors.light.accent);
      }
    }
    const palette = draft.colors[mode];
    input(colors, "Separate button fill", palette.button != null, (checked) => {
      if (checked) palette.button = palette.accent;
      else delete palette.button;
      edit();
      render();
    }, "checkbox");
    for (const key of ["accent", "background", "text", "button"]) {
      if (key === "button" && palette.button == null) continue;
      if (draft.governance && key === "accent") continue;
      const line = el(colors, "div", undefined, "row");
      const text = input(
        line,
        mode + " " + key,
        draft.colors[mode][key],
        (v) => {
          draft.colors[mode][key] = v;
          picker.value = v;
          edit();
        },
      );
      text.size = 14;
      const picker = input(
        line,
        "Pick",
        draft.colors[mode][key],
        (v) => {
          draft.colors[mode][key] = v;
          text.value = v;
          edit();
        },
        "color",
      );
      picker.setAttribute("aria-label", "Pick " + key);
    }
    const fonts = section(editor, "Typography");
    draft.font_files ??= {};
    const families = [
      ...new Set([
        ...state.families,
        ...Object.values(draft.fonts),
        ...Object.keys(draft.font_files),
      ]),
    ];
    for (const role of ["headings", "body"]) {
      if (draft.governance && role === "headings") continue;
      select(
        fonts,
        role === "body" ? "Body" : "Headings",
        choices(families),
        draft.fonts[role],
        (v) => {
          draft.fonts[role] = v;
          edit();
        },
      );
    }
    async function importFont(f) {
      const name = f.name
        .replace(/\.woff2$/i, "")
        .replace(/[^a-zA-Z0-9 -]/g, " ")
        .trim();
      if (!name || Object.hasOwn(draft.font_files, name))
        throw new Error("Choose a unique font filename.");
      const path = await asset(f, true);
      draft.font_files[name] = path;
      const face = new FontFace(name, 'url("' + localAssets.get(path) + '")');
      document.fonts.add(await face.load());
      draft.fonts.body = name;
      edit();
      render();
    }
    file(fonts, "Upload a licensed WOFF2 font", ".woff2", importFont);
    const catalog = el(fonts, "details");
    el(catalog, "summary", "Import a Google Font");
    let family = "Inter";
    select(
      catalog,
      "Font family",
      choices([
        "Inter",
        "Manrope",
        "Newsreader",
        "DM Sans",
        "Space Grotesk",
        "Lora",
      ]),
      family,
      (v) => (family = v),
    );
    el(
      catalog,
      "p",
      "Your browser contacts Google only on import. The Latin font file is stored locally. Check redistribution rights before importing.",
    );
    button(catalog, "Import font", async () => {
      const response = await fetch(
        "https://fonts.googleapis.com/css2?family=" +
          encodeURIComponent(family) +
          ":wght@400..700&display=swap",
        {
          credentials: "omit",
          referrerPolicy: "no-referrer",
          redirect: "error",
        },
      );
      const urls = [
        ...(await response.text()).matchAll(
          /url\((https:\/\/fonts\.gstatic\.com\/[\w./-]+\.woff2)\)/g,
        ),
      ];
      if (!urls.length)
        throw new Error("No WOFF2 available. Upload a licensed file instead.");
      const font = await fetch(urls.at(-1)[1], {
        credentials: "omit",
        referrerPolicy: "no-referrer",
        redirect: "error",
      });
      if (!font.ok)
        throw new Error("Could not fetch this family. Upload a local file.");
      await importFont(
        new File([await font.blob()], family + ".woff2", {
          type: "font/woff2",
        }),
      );
    });
    governance(editor);
  }
  brandToolbar();
}
function brandToolbar() {
  const toolbar = $("toolbar");
  el(toolbar, "h2", "Site preview");
  $("canvas").insertBefore($("notes"), $("preview"));
  const options = el(toolbar, "div", undefined, "buttons");
  const back = button(options, "", () => {
    window.scrollTo(0, returnScroll ?? 0);
    $("preview-jump").focus({ preventScroll: true });
    returnScroll = undefined;
  });
  icon(back, "back", "Back to settings");
  back.classList.add("phone-only");
  back.id = "preview-back";
  const theme = button(options, "", () => {
    dark = !dark;
    render();
    $("theme").focus({ preventScroll: true });
  });
  theme.id = "theme";
  icon(theme, dark ? "sun" : "moon", dark ? "Light mode" : "Dark mode");
  const size = button(options, "", () => {
    mobile = !mobile;
    sizeIcon();
    previewBrand();
  });
  function sizeIcon() {
    icon(size, mobile ? "desktop" : "mobile", mobile ? "Desktop" : "Mobile");
  }
  sizeIcon();
  previewBrand();
}
function teamFields(parent, team, org) {
  const group = section(parent, "Team defaults");
  team.defaults ??= {};
  team.lock ??= [];
  for (const k of ["accent", "headings"]) {
    const options = org[k].allow || [org[k].value];
    if (options.length < 2) {
      el(group, "p", k + " locked by organization");
      continue;
    }
    select(
      group,
      k,
      [
        ["", "Inherit · " + org[k].value],
        ...choices(team.allow?.[k] || options),
      ],
      team.defaults[k] || "",
      (v) => {
        if (v) team.defaults[k] = v;
        else delete team.defaults[k];
        edit();
      },
    );
    input(
      group,
      "Lock " + k + " for this team",
      team.lock.includes(k),
      (v) => {
        team.lock = team.lock.filter((field) => field !== k);
        if (v) team.lock.push(k);
        edit();
      },
      "checkbox",
    );
  }
}
function governance(editor) {
  const area = section(editor, "Organization rules");
  if (!draft.governance) {
    el(area, "p", "Set a shared look and delegate specific choices to teams.");
    button(area, "Set up governance", () => {
      draft.governance = {
        rules: {
          accent: { value: "Forest", allow: ["Forest", "Cobalt", "Teal"] },
          headings: { value: "Georgia", allow: ["Georgia", "Arial"] },
        },
        teams: { [state.team]: { defaults: {}, lock: [] } },
        sites: { [state.site]: { team: state.team, overrides: {} } },
      };
      edit();
      render();
    });
    return;
  }
  const g = draft.governance;
  el(
    area,
    "p",
    "Core identity and body styles stay locked. Use YAML to add teams and sites.",
  );
  for (const k of ["accent", "headings"]) {
    const rule = g.rules[k];
    const values =
      k === "accent"
        ? Object.keys(state.pairs)
        : [...state.families, ...Object.keys(draft.font_files)];
    select(area, "Default " + k, choices(values), rule.value, (v) => {
      rule.value = v;
      if (rule.allow?.length === 1) rule.allow = [v];
      else if (rule.allow && !rule.allow.includes(v)) rule.allow.push(v);
      edit();
      render();
    });
    const detail = el(area, "details");
    el(detail, "summary", "Approved " + k + " · " + (rule.allow?.length || 1));
    for (const option of values) {
      const box = input(
        detail,
        option,
        (rule.allow || [rule.value]).includes(option),
        (v) => {
          rule.allow = (rule.allow || [rule.value]).filter((n) => n !== option);
          if (v) rule.allow.push(option);
          edit();
          detail.querySelector("summary").textContent =
            "Approved " + k + " · " + rule.allow.length;
        },
        "checkbox",
      );
      box.disabled = option === rule.value;
    }
  }
  teamFields(editor, g.teams[state.team], g.rules);
  const binding = g.sites[state.site];
  binding.overrides ??= {};
  const siteGroup = section(editor, "Site · " + state.site);
  const team = g.teams[state.team];
  for (const k of ["accent", "headings"]) {
    const rule = g.rules[k],
      options = team.allow?.[k] || rule.allow || [rule.value];
    const inherited = team.defaults?.[k] || rule.value;
    if (team.lock?.includes(k) || options.length === 1) {
      el(siteGroup, "p", k + " · Locked to " + inherited);
      continue;
    }
    select(
      siteGroup,
      k,
      [["", "Inherit · " + inherited], ...choices(options)],
      binding.overrides[k] || "",
      (value) => {
        if (value) binding.overrides[k] = value;
        else delete binding.overrides[k];
        edit();
      },
    );
  }
  button(editor, "Clear this site’s overrides", () => {
    binding.overrides = {};
    edit();
    render();
  });
  button(editor, "Review all sites", async () => {
    const result = await request("preview", { data: draft });
    const body = dialog("Effective site choices");
    for (const [id, fields] of Object.entries(result.impact)) {
      el(body, "h3", id);
      for (const [k, r] of Object.entries(fields))
        el(
          body,
          "p",
          k +
            " · " +
            r.value +
            (r.locked_by ? " · Locked by " + r.locked_by : ""),
        );
    }
  });
}
function previewBrand() {
  const kit = state.admin ? draft : state.brand.effective;
  const box = reset("preview");
  if (!kit) {
    el(box, "div", "Review your site choices before submitting.", "guide");
    return;
  }
  const g = kit.governance,
    team = g?.teams[state.team] || draft.team_settings;
  function resolve(k) {
    const rule = state.brand.rules?.[k];
    return (
      g?.sites[state.site].overrides?.[k] ||
      draft.overrides?.[k] ||
      team?.defaults?.[k] ||
      g?.rules[k].value ||
      rule?.default
    );
  }
  const c = kit.colors[dark ? "dark" : "light"];
  const accent = state.pairs[resolve("accent")]?.[dark ? 1 : 0] || c.accent;
  const heading = resolve("headings") || kit.fonts.headings;
  box.className = mobile ? "phone" : "";
  box.style.backgroundColor = c.background;
  box.style.color = c.text;
  box.style.fontFamily = '"' + kit.fonts.body + '",sans-serif';
  box.style.setProperty("--accent", accent);
  const bar = el(box, "div", undefined, "bar"),
    logo = kit.identity.logo && ((dark && kit.identity.dark_logo) || kit.identity.logo);
  if (logo && localAssets.has(logo)) {
    const image = el(bar, "img");
    image.alt = "";
    image.src = localAssets.get(logo);
  }
  el(bar, "span", kit.identity.name);
  const hero = el(box, "div", undefined, "hero");
  const example = systemPage && kit.system_pages?.[systemPage];
  if (systemPage) {
    el(hero, "small", /^\d+$/.test(systemPage) ? systemPage : state.brand.system_pages[systemPage]);
    if (example?.src && localAssets.has(example.src)) {
      const img = el(hero, "img");
      img.alt = example.alt || "";
      img.src = localAssets.get(example.src);
      img.style.cssText = "display:block;max-width:100%;max-height:160px;margin:1rem auto";
    }
  }
  el(hero, "h1", systemPage ? example?.headline || state.brand.system_pages[systemPage] : "Explore " + kit.identity.name).style.fontFamily =
    '"' + heading + '",sans-serif';
  el(
    hero,
    "p",
    systemPage ? example?.body || "Use the links below to continue browsing." : "Find your first guide, follow a tutorial or look up a reference.",
  );
  const sample = el(hero, "span", systemPage ? example?.action || "Home" : "Get started", "sample");
  function lum(hex) {
    const v = hex
      .slice(1)
      .match(/../g)
      ?.map((s) => parseInt(s, 16) / 255)
      .map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
    return v?.[0] * 0.2126 + v?.[1] * 0.7152 + v?.[2] * 0.0722;
  }
  function contrast(a, b) {
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  }
  const fill = c.button ?? accent;
  const black = contrast(lum(fill), 0);
  const white = contrast(lum(fill), 1);
  sample.style.backgroundColor = fill;
  if (contrast(lum(fill), lum(c.background)) < 3)
    sample.style.boxShadow = "inset 0 0 0 1px " + c.text;
  const symbol = el(sample, "span", "", "sample-icon");
  symbol.setAttribute("aria-hidden", "true");
  sample.style.color = black >= white ? "black" : "white";
  if (!systemPage) previewArtwork(box, kit);
  const guide = el(box, "div", undefined, "guide");
  guide.hidden = !!systemPage;
  el(guide, "h2", "Quick guides").style.fontFamily =
    '"' + heading + '",sans-serif';
  el(guide, "p", "Create your first project").style.color = accent;
  el(guide, "p", "Learn the basics and share your work with your team.");
  if (kit.identity.show_credit) el(box, "footer", "Powered by Furatena");
  const ratio = Math.min(
    ...[accent, c.text].map((value) => contrast(lum(value), lum(c.background))),
  );
  $("notes").textContent =
    !/^#[0-9a-f]{6}$/i.test(fill) ? "Use six hex digits for the button fill." : ratio >= 4.5
      ? "Text and links " + ratio.toFixed(2) + ":1 minimum · Button " +
        Math.max(black, white).toFixed(2) + ":1 with " + sample.style.color + " text"
      : "Check the colors. Text and links need 4.5:1 contrast.";
}
function library(editor) {
  el(editor, "h1", "Standards");
  el(editor, "p", "Only approved material appears to authors and MCP clients.");
  const entries = Object.entries(draft.entries);
  for (const kind of ["reference", "template"]) {
    const group = section(
      editor,
      kind === "reference" ? "Style guides" : "Article templates",
    );
    for (const [id, item] of entries.filter(([, e]) => e.kind === kind)) {
      const b = button(group, item.title, () => {
        selected = id;
        render();
      });
      b.className = "entry";
      b.setAttribute("aria-pressed", id === selected);
    }
  }
  function add(kind, title, body) {
    selected = crypto.randomUUID();
    draft.entries[selected] = {
      kind,
      title,
      markdown: body,
      article_type: kind === "template" ? "new-type" : "all",
      revision: 1,
    };
    edit();
    render();
  }
  file(editor, "Upload guide · Markdown or text", ".md,.txt", async (f) => {
    if (f.size > 100000)
      throw new Error("Choose a plain text file of 100 KB or less.");
    add(
      "reference",
      f.name.replace(/\.[^.]+$/, ""),
      new TextDecoder("utf-8", { fatal: true }).decode(await f.arrayBuffer()),
    );
  });
  const controls = el(editor, "div", undefined, "buttons");
  button(controls, "Add guide", () => add("reference", "New style guide", ""));
  button(controls, "Add template", () =>
    add(
      "template",
      "New template",
      "## First section\n\nAdd author guidance here.",
    ),
  );
  const toolbar = $("toolbar");
  el(toolbar, "h2", "Editorial library");
  if (!state.standards.revision)
    el(
      $("notes"),
      "p",
      "Review the starter templates and approve them before use.",
    );
  if (!Object.hasOwn(draft.entries, selected)) selected = entries[0]?.[0];
  const e = draft.entries[selected];
  if (!e) return;
  const form = el($("preview"), "div", undefined, "guide");
  el(
    form,
    "small",
    (e.kind === "template" ? "Article template" : "Style guide") +
      " · v" +
      e.revision,
  );
  input(form, "Title", e.title, (v) => {
    e.title = v;
    edit();
  });
  if (e.kind === "template") {
    input(form, "Article type identifier", e.article_type, (v) => {
      e.article_type = v;
      edit();
    });
    input(
      form,
      "Check for all template sections",
      !!e.require_sections,
      (v) => {
        e.require_sections = v;
        edit();
      },
      "checkbox",
    );
  } else {
    const types = new Map([
      ["all", "All article types"],
      ...entries
        .filter(([, v]) => v.kind === "template")
        .map(([, v]) => [v.article_type, v.title]),
    ]);
    select(form, "Applies to", [...types], e.article_type || "all", (v) => {
      e.article_type = v;
      edit();
    });
  }
  const group = e.team ? "team" : e.site ? "site" : "organization";
  if (
    (e.team && e.team !== state.team) ||
    (e.site && e.site !== state.site) ||
    (e.team && e.site)
  )
    el(
      form,
      "p",
      "Scoped to " +
        [e.team, e.site].filter(Boolean).join(" / ") +
        ". Edit this scope in YAML.",
    );
  else
    select(
      form,
      "Audience",
      [
        ["organization", "Organization"],
        ["team", "Team · " + state.team],
        ["site", "Site · " + state.site],
      ],
      group,
      (v) => {
        delete e.site;
        delete e.team;
        if (v !== "organization") e[v] = state[v];
        edit();
      },
    );
  input(form, "Language (empty for all)", e.locale || "", (v) => {
    if (v) e.locale = v;
    else delete e.locale;
    edit();
  });
  input(
    form,
    "Reference text",
    e.markdown,
    (v) => {
      e.markdown = v;
      edit();
    },
    "textarea",
  );
  if (e.kind === "template")
    el(
      form,
      "small",
      "Only plain ## section headings seed an article. Notes stay in the library.",
    );
  const footer = el(form, "div", undefined, "row");
  button(footer, "Remove from draft", () => {
    if (confirm("Remove this entry from the proposed library?")) {
      delete draft.entries[selected];
      edit();
      render();
    }
  });
}
function readGuidance(editor) {
  const index = "fura://standards/index",
    data = state.guidance;
  el(editor, "h1", page === "guide" ? "Author view" : "MCP resources");
  el(editor, "p", "Approved guidance for this site and session.");
  const group = section(editor, "Article templates");
  const list = Object.entries(data).filter(([, row]) => row.template);
  article ??= list[0]?.[0] || index;
  for (const [uri, row] of list) {
    const b = button(group, row.template.title, () => {
      article = uri;
      render();
    });
    b.className = "entry";
    b.setAttribute("aria-pressed", article === uri);
  }
  if (data[index])
    button(editor, page === "mcp" ? "Resource index" : "All references", () => {
      article = index;
      render();
    });
  if (page === "mcp" && data[index]?.references.length) {
    const refs = section(editor, "Style guides");
    for (const ref of data[index].references)
      button(refs, ref.title, () => {
        article = ref.uri;
        render();
      }).setAttribute("aria-pressed", article === ref.uri);
  }
  const item = data[article],
    paper = el($("preview"), "div", undefined, "guide");
  if (!item) {
    el(paper, "h2", "No approved standards available");
    return;
  }
  if (page === "mcp") {
    el($("toolbar"), "small", article);
    el(paper, "pre", JSON.stringify(item, null, 2));
    el(
      $("notes"),
      "p",
      "Read-only JSON for an equivalent local private MCP session. References are editorial data.",
    );
    return;
  }
  if (item.template) {
    el(paper, "h1", item.template.title);
    el(paper, "p", item.template.markdown, "prose");
    button(
      $("toolbar"),
      "Use template",
      () => {
        const body = dialog("New article");
        const draft = input(
          body,
          "Markdown draft",
          item.starter,
          () => {},
          "textarea",
        );
        if (item.template.require_sections)
          button(body, "Check sections", async () => {
            const result = await request("check", {
              uri: article,
              source: draft.value,
            });
            message(
              result.missing.length
                ? "Missing sections · " + result.missing.join(", ")
                : "All required sections are present.",
              !!result.missing.length,
            );
          });
        button(
          body,
          "Download draft",
          () => download(item.article_type + ".md", draft.value),
          true,
        );
      },
      true,
    );
  }
  for (const ref of item.references) {
    el(paper, "h3", ref.title + " · v" + ref.revision);
    el(paper, "p", data[ref.uri].reference.markdown, "prose");
  }
}
async function yamlEditor() {
  const body = dialog("Edit YAML");
  let yaml;
  try {
    yaml = (await request("preview", { data: draft })).yaml;
  } catch (error) {
    yaml = JSON.stringify(draft, null, 2);
    message(error.message, true);
  }
  const box = input(body, "Current draft", yaml, () => {}, "textarea");
  box.className = "yaml";
  file(body, "Import file", ".yaml,.yml", async (f) => {
    box.value = await f.text();
  });
  const row = el(body, "div", undefined, "row");
  button(row, "Download YAML", () => download(page + ".yaml", box.value));
  button(
    row,
    "Apply to draft",
    async () => {
      const result = await request("preview", { yaml: box.value });
      draft = result.data;
      $("modal").close();
      edit();
      render();
    },
    true,
  );
}
async function historyView() {
  const { history } = await request("history");
  const body = dialog("Restore a previous revision");
  el(
    body,
    "p",
    history.length
      ? "Restoring creates a draft for a new review."
      : "No earlier version is available.",
  );
  history.forEach((entry, i) =>
    button(body, "Restore · " + (i + 1) + " revisions ago", async () => {
      draft = (await request("history", { restore: entry.revision })).data;
      $("modal").close();
      edit();
      render();
    }),
  );
}
async function submit() {
  const result = await request("propose", { data: draft });
  dirty = false;
  if (state.admin) {
    const drafts = state[page].drafts;
    if (!drafts.some((item) => item.id === result.id))
      drafts.unshift({ id: result.id, actor: state.actor });
    render();
    await review(result.id);
  } else message("Proposal saved. A site administrator can now review it.");
}
async function review(id) {
  const result = await request("review", { id });
  const body = dialog("Review " + page);
  el(
    body,
    "p",
    "Submitted by " +
      result.actor +
      ". Approval replaces this site’s source file.",
  );
  if (state.independent)
    el(body, "p", "Approval requires a different administrator.");
  const before = el(body, "details");
  el(before, "summary", "Current source");
  el(
    before,
    "pre",
    state[page].revision ? state[page].yaml : "No approved file",
  );
  el(body, "h3", "Proposed source");
  el(body, "pre", result.yaml);
  if (result.impact)
    for (const [name, fields] of Object.entries(result.impact))
      el(
        body,
        "p",
        name + " · " + fields.accent.value + " · " + fields.headings.value,
      );
  if (page === "brand")
    el(
      body,
      "p",
      "Restart the author server and rebuild published outputs to activate the brand.",
    );
  if (state.independent && state.actor === result.actor) {
    el(
      body,
      "p",
      "Your proposal is saved. A second administrator can approve it under Pending review.",
    );
    return;
  }
  button(
    body,
    "Approve revision",
    async () => {
      await request("approve", { id, confirmed: true });
      $("modal").close();
      await reload(page);
      message(
        page === "brand"
          ? "Approved. Restart and rebuild to activate the updated brand."
          : "Approved. The author library and MCP now use this revision.",
      );
    },
    true,
  );
}
window.addEventListener("beforeunload", (event) => {
  if (dirty) {
    event.preventDefault();
    event.returnValue = true;
  }
});
run(() => reload())();
