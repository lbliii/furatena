import {
  Schema, EditorState, EditorView, NodeSelection, TextSelection, keymap,
  baseKeymap, toggleMark, setBlockType, wrapInList, splitListItem, liftListItem,
  history, undo, redo, undoDepth, redoDepth, closeHistory,
} from "./fura-prosemirror.js";
import {componentFrom, componentMarkdown, renderComponent, insertDialog} from "./fura-components.js";

const origin = {default: null};
const prose = {group: "block", content: "text*", whitespace: "pre"};
const list = {group: "block", content: "item+", attrs: {origin, start: {default: 1}}};
const schema = new Schema({
  nodes: {
    doc: {content: "block+"},
    paragraph: {...prose, attrs: {origin, spacer:{default:false}}, parseDOM: [{tag:"p"}], toDOM: () => ["p", 0]},
    heading: {...prose, attrs: {origin, level: {default: 2}}, defining: true,
      parseDOM: [1,2,3,4,5,6].map(level => ({tag:"h"+level, attrs:{level}})),
      toDOM: node => ["h" + node.attrs.level, 0]},
    bullets: {...list, parseDOM: [{tag:"ul"}], toDOM: () => ["ul", 0]},
    ordered: {...list, parseDOM: [{tag:"ol"}], toDOM: node => ["ol", {start:node.attrs.start}, 0]},
    item: {content: "paragraph", defining: true, parseDOM: [{tag:"li"}], toDOM: () => ["li", 0]},
    component: {group:"block", atom:true, attrs:{origin, data:{}},
      toDOM: node => ["pre", componentMarkdown(node.attrs.data)]},
    text: {group:"inline"},
  },
  marks: {
    wiki: {attrs:{target:{}}, inclusive:false, toDOM: mark => ["span", {"data-wiki":mark.attrs.target}, 0],
      parseDOM: [{tag:"span[data-wiki]", getAttrs: el => ({target:el.dataset.wiki})}]},
    link: {attrs:{href:{}}, inclusive:false, toDOM: mark => ["span", {"data-link":mark.attrs.href}, 0],
      parseDOM: [{tag:"span[data-link]", getAttrs: el => ({href:el.dataset.link})}]},
    strong: {toDOM: () => ["strong",0], parseDOM:[{tag:"strong"},{tag:"b"}]},
    em: {toDOM: () => ["em",0], parseDOM:[{tag:"em"},{tag:"i"}]},
    strike: {toDOM: () => ["s",0], parseDOM:[{tag:"s"}]},
    code: {code:true, toDOM: () => ["code",0], parseDOM:[{tag:"code"}]},
  },
});

function inline(node) {
  let value = "";
  let active = [];
  const markers = {strong:"**", em:"*", strike:"~~", code:"`", link:"["};
  function change(marks) {
    let i = 0;
    while (i < active.length && i < marks.length && active[i].eq(marks[i])) i++;
    for (const mark of active.slice(i).reverse()) {
      value += mark.type === schema.marks.link ? "](" + mark.attrs.href + ")" :
        mark.type === schema.marks.wiki ? "]]" : markers[mark.type.name];
    }
    for (const mark of marks.slice(i)) {
      value += mark.type === schema.marks.wiki ? "[[" + mark.attrs.target + "|" : markers[mark.type.name];
    }
    active = marks;
  }
  node.forEach(child => {
    change(child.marks);
    value += child.marks.some(m => m.type === schema.marks.code) ? child.text :
      child.text.replace(/([\\*`~<>])/g, "\\$1");
  });
  change([]);
  return value;
}

function markdown(node) {
  switch (node.type.name) {
    case "component": return componentMarkdown(node.attrs.data);
    case "heading": return "#".repeat(node.attrs.level) + " " + inline(node);
    case "ordered":
    case "bullets": {
      const lines = [];
      node.forEach((item, _, i) => {
        const marker = node.type === schema.nodes.bullets ? "- " : (Number(node.attrs.start) + i) + ". ";
        lines.push(marker + inline(item.firstChild).replaceAll("\n", "\n" + " ".repeat(marker.length)));
      });
      return lines.join("\n");
    }
    default: return inline(node).replace(/^(#{1,6}|[-+>])(?= )/gm, "\\$1");
  }
}

// Preserve the exact spelling and separators of untouched blocks, even on
// undo or after moving a component. Never rebuild the file from editor HTML.
function project(text, {blocks, callouts}) {
  const lines = text.split("\n");
  const leading = text.match(/^([ \t]*\n)*/)[0];
  const trailing = text.slice(leading.length).match(/(?:\n[ \t]*)*$/)[0];
  const originals = blocks.map(({line, model}, index) => {
    const part = lines.slice(line - 1, index + 1 < blocks.length ? blocks[index + 1].line - 1 : lines.length).join("\n");
    const raw = part.replace(/(?:\n[ \t]*)*$/, "");
    const gap = part.slice(raw.length) + "\n";
    const attrs = {...model.attrs, origin:index};
    if (model.type === "component") attrs.data = componentFrom(raw, model.kind, callouts);
    return {node: schema.nodeFromJSON({...model, attrs}), raw, gap};
  });
  const nodes = originals.map(item => item.node);
  if (!nodes.length || nodes.at(-1).isAtom) nodes.push(schema.node("paragraph", {spacer:true}));
  const doc = schema.node("doc", null, nodes);
  function serialize(current, positions = []) {
    let result = leading;
    let previous;
    current.forEach((node, pos) => {
      // A caret after an atomic block is an affordance, not an authored blank line.
      if (node.attrs.spacer && !node.content.size) return;
      const original = originals[node.attrs.origin];
      if (positions.length) result += previous != null && node.attrs.origin === previous + 1 ?
        originals[previous].gap : "\n\n";
      const raw = original?.node.eq(node) ? original.raw : markdown(node);
      positions.push({pos, start: result.length, raw});
      result += raw;
      previous = node.attrs.origin;
    });
    return result + trailing;
  }
  if (serialize(doc) !== text) throw new Error("Unmapped Markdown");
  return {doc, serialize};
}

export function mountVisual(form, field, model, onSource) {
  const {doc, serialize} = project(field.value, model);
  const host = form.querySelector("#studio-visual");
  const dialog = form.querySelector("#studio-insert");
  // A live refresh can retain this form and replace the toolbar around it.
  const toolbar = () => form.closest("#author-studio-workspace");
  const controls = key => toolbar().querySelector('[data-visual-action="' + key + '"]');
  const locked = () => field.readOnly || field.disabled || !form.isConnected;
  const marks = {bold:schema.marks.strong, italic:schema.marks.em, code:schema.marks.code};
  const apply = command => command(view.state, view.dispatch, view);
  const focus = () => { if (!locked()) view.focus(); };
  // Reader anchors disappear when we replace the article. Reuse its outline
  // with live editor positions so renamed headings and repeated titles work.
  const outline = form.closest(".fura-inline-editor") && document.querySelector("#toc-panel .toc-items");
  let headings = [], indexed;
  function syncOutline(state) {
    if (!outline) return;
    if (indexed !== state.doc) {
      indexed = state.doc;
      const previous = headings;
      headings = [];
      indexed.forEach((node, pos) => {
        if (node.type === schema.nodes.heading) headings.push({pos, title:node.textContent});
      });
      if (!previous.length || previous.length !== headings.length || headings.some((h, i) => h.title !== previous[i].title)) {
        outline.removeAttribute("role");
        outline.replaceChildren(...headings.map(({title}, index) => {
          const row = document.createElement("li");
          const button = document.createElement("button");
          button.type = "button";
          button.textContent = title || "Untitled";
          button.onclick = () => {
            const at = headings[index].pos + 1;
            view.dispatch(view.state.tr.setSelection(TextSelection.create(view.state.doc, at)).scrollIntoView());
            focus();
            view.nodeDOM(at - 1)?.scrollIntoView({block:"center"});
          };
          row.append(button);
          return row;
        }));
      }
    }
    const active = headings.findLastIndex(h => h.pos < state.selection.from);
    [...outline.children].forEach((row, index) => {
      row.firstElementChild.setAttribute("aria-current", index === active ? "location" : "false");
    });
  }
  const sync = state => {
    syncOutline(state);
    controls("undo").disabled = !undoDepth(state) || locked();
    controls("redo").disabled = !redoDepth(state) || locked();
    controls("insert").disabled = locked();
    for (const button of toolbar().querySelectorAll("[data-format]")) {
      const kind = button.dataset.format;
      const mark = marks[kind] || schema.marks[kind];
      const {from, to, empty, $from} = state.selection;
      const active = mark ? (empty ? mark.isInSet(state.storedMarks || $from.marks()) :
        state.doc.rangeHasMark(from, to, mark)) : $from.parent.type === schema.nodes.heading;
      button.setAttribute("aria-pressed", String(!!active));
      button.disabled = locked() || !$from.parent.isTextblock || (kind === "heading" && $from.depth > 1);
    }
  };
  function commit(tr) {
    if (locked()) return;
    view.dispatch(closeHistory(tr).scrollIntoView());
    focus();
  }
  function place(data, position, before) {
    const {state} = view;
    if (position != null) {
      const node = state.doc.nodeAt(position);
      return commit(state.tr.setNodeMarkup(position, null, {...node.attrs, data}));
    }
    if (data.type === "heading") return format("heading");
    if (["bullets", "ordered"].includes(data.type)) {
      if (state.selection.$from.depth > 1) return apply(liftListItem(schema.nodes.item));
      return apply(wrapInList(schema.nodes[data.type]));
    }
    const {from, to, $from, empty} = state.selection;
    if (data.type === "unlink") return commit(state.tr.removeMark(from, to, schema.marks.link));
    if (data.type === "link") {
      const mark = schema.marks.link.create({href:data.url});
      if (!empty && data.text === state.doc.textBetween(from,to)) {
        return commit(state.tr.addMark(from, to, mark));
      }
      return commit(state.tr.replaceSelectionWith(schema.text(data.text, [mark]), false));
    }
    const block = schema.node("component", {data});
    const tr = state.tr;
    if (before != null) {
      tr.insert(before, block);
    } else if (!empty && $from.depth === 1 && $from.parentOffset === 0 &&
        to === $from.end() && $from.parent.isTextblock) {
      tr.replaceWith($from.before(), $from.after(), block);
    } else if (state.selection instanceof NodeSelection) {
      tr.insert(to, block);
    } else if (empty && $from.depth && $from.parent.content.size) {
      tr.insert($from.after(1), block);
    } else tr.replaceSelectionWith(block);
    let end;
    tr.doc.forEach((node, pos) => { if (node === block) end = pos + node.nodeSize; });
    if (end != null) {
      const after = tr.doc.nodeAt(end);
      if (!after || after.type !== schema.nodes.paragraph || after.content.size) {
        tr.insert(end, schema.node("paragraph", {spacer:true}));
      }
      tr.setSelection(TextSelection.near(tr.doc.resolve(end), 1));
    }
    commit(tr);
  }
  function insert(data = null, position = null, options = {}) {
    if (locked() || dialog.open) return;
    const {from, to} = view.state.selection;
    const selected = view.state.doc.textBetween(from, to, "\n");
    insertDialog(dialog, model, selected, value => place(value, position, options.before), focus,
      data, position != null || !!data?.url, options);
  }
  function pasteFile(file, before) {
    insert({type:"image", url:"", text:""}, null, {file, before});
  }

  function format(kind) {
    if (locked()) return;
    const {selection, doc} = view.state;
    if (kind === "undo" || kind === "redo") apply(kind === "undo" ? undo : redo);
    else if (kind === "insert") return insert();
    else if (marks[kind]) apply(toggleMark(marks[kind]));
    else if (kind === "heading") {
      apply(setBlockType(selection.$from.parent.type === schema.nodes.heading ?
        schema.nodes.paragraph : schema.nodes.heading));
    } else if (kind === "link") {
      let {from, to, $from} = selection;
      const mark = schema.marks.link.isInSet($from.marks()) ||
        schema.marks.link.isInSet($from.nodeAfter?.marks || []);
      if (mark && selection.empty) {
        while (from > $from.start() && doc.rangeHasMark(from - 1, from, schema.marks.link)) from--;
        while (to < $from.end() && doc.rangeHasMark(to, to + 1, schema.marks.link)) to++;
        view.dispatch(view.state.tr.setSelection(TextSelection.create(doc, from, to)));
      }
      return insert({type:"link", text:doc.textBetween(from, to), url:mark?.attrs.href || ""});
    }
    focus();
  }

  // Move actual top-level nodes. Never round-trip a drag through the clipboard
  // or rebuild its contents from rendered Markdown.
  function blocks() {
    const items = [];
    view.state.doc.forEach((node, pos, index) => {
      if (!node.attrs.spacer || node.content.size) items.push({node, pos, dom:view.dom.children[index]});
    });
    return items;
  }
  function relocate({pos, node}, before) {
    if (locked() || view.state.doc.nodeAt(pos) !== node) return;
    const end = pos + node.nodeSize;
    if (before >= pos && before <= end) return;
    const target = before > pos ? before - node.nodeSize : before;
    const tr = view.state.tr.delete(pos, end).insert(target, node);
    const selection = node.isTextblock ? TextSelection.create(tr.doc, target + 1) :
      NodeSelection.create(tr.doc, target);
    commit(tr.setSelection(selection));
  }
  function move(pos, direction) {
    const items = blocks();
    const index = items.findIndex(item => item.pos === pos);
    if (index < 0 || !items[index + direction]) return;
    const next = items[index + direction];
    relocate(items[index], direction < 0 ? next.pos : next.pos + next.node.nodeSize);
  }
  function moveSelected(direction) {
    const {selection} = view.state;
    if (!selection.empty && !(selection instanceof NodeSelection)) return false;
    const cursor = selection.$from;
    move(cursor.depth ? cursor.before(1) : cursor.pos, direction);
    return true;
  }

  function component(node, editor, getPos) {
    const dom = document.createElement("div");
    dom.className = "fura-visual-block";
    const data = node.attrs.data;
    const menu = document.createElement("details");
    menu.className = "fura-menu";
    const trigger = document.createElement("summary");
    window.FuraAuthor.tool(trigger, "more", "Block actions");
    const actions = document.createElement("div");
    actions.className = "fura-block-actions fura-popover";
    menu.append(trigger, actions);
    menu.ontoggle = () => {
      if (menu.open) actions.scrollIntoView({block: "nearest"});
    };
    function action(icon, title, handler) {
      const control = document.createElement("button");
      control.type = "button";
      window.FuraAuthor.tool(control, icon, title);
      control.onclick = () => { if (!locked()) handler(getPos()); };
      actions.append(control);
    }
    if (data.type === "source") {
      action("code", "Edit source block", pos => {
        const positions = [];
        serialize(editor.state.doc, positions);
        const block = positions.find(item => item.pos === pos);
        onSource(block.start, block.start + block.raw.length);
      });
    } else {
      action("pencil", "Edit " + data.type, pos => insert(data, pos));
      action("arrow-up", "Move block up", pos => move(pos, -1));
      action("arrow-down", "Move block down", pos => move(pos, 1));
      action("copy", "Duplicate block", pos => commit(editor.state.tr.insert(pos + node.nodeSize, node)));
      action("trash", "Remove block", pos => commit(editor.state.tr.delete(pos, pos + node.nodeSize)));
    }
    const preview = renderComponent(data);
    if (data.type === "table") preview.onclick = event => {
      const cell = event.target.closest("td,th");
      if (cell) insert(data, getPos(), {cell:[cell.parentElement.rowIndex, cell.cellIndex]});
    };
    preview.ondblclick = event => {
      if (!event.target.closest("button")) actions.firstElementChild.click();
    };
    dom.append(menu, preview);
    return {dom, stopEvent: event => !!event.target.closest("button, details"), ignoreMutation: () => true};
  }

  const view = new EditorView(host, {
    state: EditorState.create({doc, plugins:[
      history(), keymap({
        "Mod-z":undo, "Mod-y":redo, "Shift-Mod-z":redo,
        "Alt-ArrowUp":() => moveSelected(-1), "Alt-ArrowDown":() => moveSelected(1),
        "Mod-b":toggleMark(marks.bold), "Mod-i":toggleMark(marks.italic),
        "Mod-k":() => { format("link"); return true; },
        Enter: (state, dispatch) => liftEmptyItem(state, dispatch) || splitListItem(schema.nodes.item)(state, dispatch),
        Backspace: liftEmptyItem,
        "Shift-Enter": (state, dispatch) => { dispatch(state.tr.insertText("\n")); return true; },
      }), keymap(baseKeymap),
    ]}),
    nodeViews:{component},
    editable: () => !locked(),
    attributes:{role:"textbox", "aria-label":"Visual editor", "aria-multiline":"true",
      "aria-keyshortcuts":"Alt+ArrowUp Alt+ArrowDown", spellcheck:"true"},
    handleTextInput(_, from, to, text) {
      const cursor = view.state.selection.$from;
      if (text !== "/" || from !== to || view.composing || cursor.parentOffset ||
          cursor.depth !== 1 || cursor.parent.type !== schema.nodes.paragraph) return false;
      insert();
      return true;
    },
    handlePaste(editor, event) {
      if (event.clipboardData?.files.length) {
        pasteFile(event.clipboardData.files[0]);
        return true;
      }
      const plain = event.clipboardData?.getData("text/plain");
      if (plain && !locked()) editor.dispatch(editor.state.tr.insertText(plain).scrollIntoView());
      return true;
    },
    handleDrop: (_, _event, _slice, moved) => !moved,
    dispatchTransaction(tr) {
      if (locked()) return;
      const state = this.state.apply(tr);
      this.updateState(state);
      if (tr.docChanged) {
        grip.hidden = true;
        field.value = serialize(state.doc);
        field.dispatchEvent(new Event("input", {bubbles:true}));
      }
      sync(state);
    },
  });
  const grip = window.FuraAuthor.tool(document.createElement("button"), "grip", "Drag block");
  grip.type = "button";
  grip.tabIndex = -1;
  grip.title = "Drag block · Alt+↑/↓";
  grip.classList.add("fura-block-grip");
  const marker = document.createElement("div");
  marker.className = "fura-block-drop";
  marker.hidden = grip.hidden = true;
  form.append(grip, marker);
  let hovered, dragged;
  const cleanup = new AbortController();
  const capture = {capture:true, signal:cleanup.signal};
  view.dom.addEventListener("mouseover", event => {
    if (dragged || locked() || event.target === view.dom || matchMedia("(hover:none), (width < 48rem)").matches) return;
    const item = blocks().find(item => item.dom?.contains(event.target));
    if (!item) return;
    hovered = item;
    grip.hidden = false;
    const box = hovered.dom.getBoundingClientRect(), frame = form.getBoundingClientRect();
    const left = box.left - grip.offsetWidth;
    grip.style.left = Math.max(0, left) - frame.left + "px";
    grip.style.top = box.top - frame.top + "px";
  }, capture);
  function hide() { grip.hidden = true; }
  host.addEventListener("scroll", hide, capture);
  form.addEventListener("mouseleave", hide, {signal:cleanup.signal});
  grip.onpointerdown = event => {
    if (locked() || !hovered || event.button) return;
    event.preventDefault();
    dragged = hovered;
    grip.setPointerCapture(event.pointerId);
  };
  document.addEventListener("keydown", event => {
    if (dragged && event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      dragged = null;
      marker.hidden = grip.hidden = true;
    }
  }, capture);
  grip.onpointermove = event => {
    if (!dragged) return;
    destination(event);
    marker.hidden = false;
  };
  grip.onpointerup = event => {
    if (!dragged || locked()) return;
    const box = host.getBoundingClientRect();
    if (marker.hidden) {
      if (view.state.doc.nodeAt(dragged.pos) !== dragged.node) return;
      view.dispatch(view.state.tr.setSelection(NodeSelection.create(view.state.doc, dragged.pos)));
      focus();
    } else if (event.clientY >= box.top && event.clientY <= box.bottom &&
               event.clientX >= box.left - grip.offsetWidth && event.clientX <= box.right) {
      relocate(dragged, destination(event));
    }
  };
  grip.onlostpointercapture = () => { dragged = null; marker.hidden = grip.hidden = true; };
  function destination(event) {
    const items = blocks();
    let line = 0, before = 0;
    for (const {node, pos, dom} of items) {
      const box = dom.getBoundingClientRect();
      if (event.clientY < box.top + box.height / 2) {
        line = box.top;
        before = pos;
        break;
      }
      line = box.bottom;
      before = pos + node.nodeSize;
    }
    marker.style.top = line - form.getBoundingClientRect().top + "px";
    return before;
  }
  host.addEventListener("dragover", event => {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = "copy";
    destination(event);
    marker.hidden = false;
  }, capture);
  host.addEventListener("dragleave", event => {
    if (!host.contains(event.relatedTarget)) marker.hidden = true;
  }, capture);
  host.addEventListener("drop", event => {
    if (!event.dataTransfer.files.length) return;
    event.preventDefault();
    event.stopPropagation();
    const target = destination(event);
    marker.hidden = grip.hidden = true;
    pasteFile(event.dataTransfer.files[0], target);
  }, capture);
  function liftEmptyItem(state, dispatch) {
    if (state.selection.$from.parent.content.size) return false;
    return liftListItem(schema.nodes.item)(state, dispatch);
  }
  function jump(start, end = start, shouldFocus = true) {
    const positions = [];
    serialize(view.state.doc, positions);
    const item = positions.findLast(p => p.start <= start) || positions[0];
    if (!item) return focus();
    const node = view.state.doc.nodeAt(item.pos);
    const text = field.value.slice(start, end);
    let at = text && node.isTextblock ? node.textContent.indexOf(text) : -1;
    if (!text && node.isTextblock && item.raw.includes(node.textContent)) {
      at = Math.min(node.content.size, Math.max(0, start - item.start - item.raw.indexOf(node.textContent)));
    }
    const selection = at >= 0 ? TextSelection.create(view.state.doc, item.pos + 1 + at, item.pos + 1 + at + text.length) :
      TextSelection.near(view.state.doc.resolve(item.pos), 1);
    view.dispatch(view.state.tr.setSelection(selection).scrollIntoView());
    if (shouldFocus) focus();
  }
  const observer = new MutationObserver(() => {
    view.setProps({editable: () => !locked()});
    sync(view.state);
  });
  observer.observe(field, {attributes:true, attributeFilter:["disabled","readonly"]});
  sync(view.state);
  function sourceRange() {
    const positions = [];
    const {doc, selection} = view.state;
    serialize(doc, positions);
    const block = positions.findLast(item => item.pos <= selection.from);
    if (!block) return [0, 0];
    const {start, raw, pos} = block;
    const selected = doc.textBetween(selection.from, selection.to, "\n");
    if (selected && raw.includes(selected) && raw.indexOf(selected) === raw.lastIndexOf(selected)) {
      const index = start + raw.indexOf(selected);
      return [index, index + selected.length];
    }
    const node = doc.nodeAt(pos);
    // Select a block only when it is selected visually. For text with
    // formatting, anchor the caret using a unique run of adjacent prose.
    if (selection instanceof NodeSelection) return [start, start + raw.length];
    let cursor = start;
    if (node.isTextblock) {
      const offset = Math.min(selection.from - pos - 1, node.content.size);
      const before = node.textContent.slice(0, offset);
      if (raw.includes(node.textContent)) cursor += raw.indexOf(node.textContent) + offset;
      else {
        for (let n = Math.min(48, before.length); n > 0; n--) {
          const text = before.slice(-n);
          const at = raw.indexOf(text);
          if (at >= 0 && at === raw.lastIndexOf(text)) { cursor += at + n; break; }
        }
      }
    }
    return [cursor, cursor];
  }
  function startWriting() {
    const {doc, tr} = view.state;
    if (doc.childCount !== 1 || doc.firstChild.type !== schema.nodes.heading) return;
    tr.insert(doc.content.size, schema.node("paragraph", {spacer:true}));
    // The empty insertion point is part of the view, not an authored edit.
    view.updateState(view.state.apply(tr.setSelection(TextSelection.atEnd(tr.doc)).setMeta("addToHistory", false)));
    focus();
  }

  function placeCaret(point) {
    const normal = text => text.replace(/\s+/g, " ").trim();
    const matches = [];
    view.state.doc.forEach((node, pos) => {
      if (node.type === schema.nodes.paragraph && normal(node.textContent) === normal(point.text)) {
        matches.push({node, pos});
      }
    });
    if (matches.length !== point.count || !matches[point.occurrence]) return;
    const {node, pos} = matches[point.occurrence];
    const length = point.text.slice(0, point.offset).replace(/\s+/g, " ").trimStart().length;
    let offset = 0, count = 0;
    for (const part of node.textContent.matchAll(/\s+|\S/g)) {
      if (count++ >= length) break;
      offset += part[0].length;
    }
    const at = pos + 1 + offset;
    view.dispatch(view.state.tr.setSelection(TextSelection.create(view.state.doc, at)));
    focus();
    const rect = view.coordsAtPos(at);
    window.scrollBy({top:rect.top - Math.max(120, point.y - 10), behavior:"instant"});
  }

  function bookmark() {
    const {from, to} = view.state.selection;
    return {from, to, top:host.scrollTop, focused:view.hasFocus(), source:field.value};
  }
  function restore(saved) {
    if (saved.source != null && saved.source !== field.value) return;
    const doc = view.state.doc;
    const clamp = pos => doc.resolve(Math.min(pos, doc.content.size));
    view.dispatch(view.state.tr.setSelection(TextSelection.between(clamp(saved.from), clamp(saved.to))));
    host.scrollTop = saved.top;
    if (saved.focused) focus();
  }
  return {focus, jump, format, placeCaret, startWriting, bookmark, restore, sourceRange, sync: () => sync(view.state), value: () => serialize(view.state.doc),
    hasTextSelection: () => view.state.selection instanceof TextSelection && !view.state.selection.empty,
    owns: el => view.dom.contains(el), destroy() {
      cleanup.abort();
      marker.remove();
      grip.remove();
      observer.disconnect();
      view.destroy();
    }};
}
