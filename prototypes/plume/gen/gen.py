import json, os, shutil, html, copy
from content import *

OUT = os.path.join(os.path.dirname(__file__), "..", "app")
if os.path.exists(OUT):
    shutil.rmtree(OUT)
E = html.escape
P = 'fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"'
IC = {
    "home": '<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
    "map": '<path d="M9 4l-6 2v14l6-2 6 2 6-2V4l-6 2z"/><path d="M9 4v14M15 6v14"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
    "spark": '<path d="M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z"/>',
    "grid": '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
    "book": '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19V5"/>',
    "pen": '<path d="M4 20l4-1 11-11-3-3L5 16z"/><path d="M14 6l3 3"/>',
    "chat": '<path d="M4 5h16v11H9l-5 4z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14a6 6 0 0 1 3.5 6"/>',
    "rocket": '<path d="M12 15l-3-3c1-5 4-8 10-9-1 6-4 9-9 10z"/><path d="M9 12l-4 1-2 3 4 1M12 15l-1 4 3 2 1-4"/>',
    "list": '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
    "braces": '<path d="M8 3c-2 0-3 1-3 3v3l-2 3 2 3v3c0 2 1 3 3 3M16 3c2 0 3 1 3 3v3l2 3-2 3v3c0 2-1 3-3 3"/>',
    "check": '<path d="M5 12l5 5 9-10"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
    "link": '<path d="M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1"/><path d="M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1"/>',
    "left": '<path d="M15 5l-7 7 7 7"/>',
    "right": '<path d="M9 5l7 7-7 7"/>',
    "panel": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
    "focus": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "split": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/>',
    "code": '<path d="M8 7l-5 5 5 5M16 7l5 5-5 5"/>',
    "download": '<path d="M12 4v11M7 10l5 5 5-5M4 20h16"/>',
    "bold": '<path d="M7 5h6a3.5 3.5 0 0 1 0 7H7zM7 12h7a3.5 3.5 0 0 1 0 7H7z"/>',
    "italic": '<path d="M10 5h8M6 19h8M14 5l-4 14"/>',
    "h": '<path d="M6 5v14M18 5v14M6 12h12"/>',
    "image": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 16l-5-5-9 8"/>',
    "callout": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 9v4M12 16h.01"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M4 16V6a2 2 0 0 1 2-2h10"/>',
    "filter": '<path d="M3 5h18l-7 8v6l-4 2v-8z"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
    "key": '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l3 3"/>',
    "palette": '<path d="M12 3a9 9 0 1 0 0 18c1 0 2-1 2-2s-1-2 0-3 3 0 4-1 3-3 3-5c0-4-4-7-9-7z"/><circle cx="7.5" cy="11" r="1"/><circle cx="11" cy="7.5" r="1"/><circle cx="15.5" cy="8.5" r="1"/>',
    "scroll": '<path d="M6 3h11a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H7a3 3 0 0 1-3-3V5"/><path d="M8 8h7M8 12h7M8 16h4"/>',
    "card": '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "bolt": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    "bot": '<rect x="4" y="8" width="16" height="12" rx="3"/><path d="M12 4v4M9 13h.01M15 13h.01"/>',
    "more": '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    "branch": '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="8" r="2"/><path d="M6 7v10M18 10c0 4-6 3-11 7"/>',
    "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "bell": '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 21h4"/>',
}


def ic(n, s=18):
    return '<svg width="%d" height="%d" viewBox="0 0 24 24" %s aria-hidden="true">%s</svg>' % (
        s,
        s,
        P,
        IC[n],
    )


def tok(s):
    import re

    return re.sub(r"\[\[i:([a-z]+)\]\]", lambda m: ic(m.group(1)), s)


CSS = open(os.path.join(os.path.dirname(__file__), "theme.css")).read()

TYPES = """
[types.Block]
k = "str"
t = "str"
n = "int?"
id = "str?"
items = "list[str]?"
lang = "str?"
head = "list[str]?"
rows = "list[list[str]]?"
[types.Toc]
id = "str"
t = "str"
lvl = "int"
[types.Lnk]
slug = "str"
title = "str"
[types.Doc]
slug = "str"
title = "str"
kind = "str"
section = "str"
summary = "str"
status = "str"
updated = "str"
author = "str"
comments = "int"
read_min = "int"
rev = "str"
blocks = "list[Block]"
toc = "list[Toc]"
prev = "Lnk?"
next = "Lnk?"
[types.Item]
slug = "str"
title = "str"
status = "str"
[types.Sec]
title = "str"
items = "list[Item]"
[types.Space]
slug = "str"
name = "str"
tagline = "str"
visibility = "str"
edition = "str"
hue = "str"
first = "str"
first_run = "str"
first_op = "str?"
mounts = "int"
score = "int"
live = "bool"
tree = "list[Sec]"
"""

# ---------- derived data
for sp, docs in DOCS.items():
    for slug, d in docs.items():
        n = 0
        toc = []
        for b in d["blocks"]:
            b["head"] = None
            if b["k"] == "table":
                b["head"], b["rows"] = b["rows"][0], b["rows"][1:]
            if b["k"] == "step":
                n += 1
                b["n"] = n
            else:
                b["n"] = None
            if b["k"] in ("h2", "h3", "step"):
                toc.append(dict(id=b["id"], t=b["t"], lvl=3 if b["k"] == "h3" else 2))
        d["toc"] = toc
        words = sum(len(b["t"].split()) for b in d["blocks"])
        d["read_min"] = max(2, words // 60)
        d["rev"] = "r5"
    flat = [s for _, sl in ORDER[sp] for s in sl]
    for i, s in enumerate(flat):
        d = docs[s]
        d["prev"] = dict(slug=flat[i - 1], title=docs[flat[i - 1]]["title"]) if i > 0 else None
        d["next"] = (
            dict(slug=flat[i + 1], title=docs[flat[i + 1]]["title"]) if i + 1 < len(flat) else None
        )
SPACE_DATA = {}
for sp, s in SPACES.items():
    tree = [
        dict(
            title=t,
            items=[
                dict(slug=x, title=DOCS[sp][x]["title"], status=DOCS[sp][x]["status"]) for x in sl
            ],
        )
        for t, sl in ORDER[sp]
    ]
    SPACE_DATA[sp] = dict(slug=sp, tree=tree, **s)


def md(d):
    out = [
        "---",
        "title: " + d["title"],
        "kind: " + d["kind"],
        "visibility: " + d["status"].lower().replace(" ", "-"),
        "---",
        "",
        "# " + d["title"],
        "",
    ]
    for b in d["blocks"]:
        k = b["k"]
        if k == "p":
            out += [b["t"], ""]
        elif k in ("h2", "step"):
            out += ["## " + b["t"], ""]
        elif k == "h3":
            out += ["### " + b["t"], ""]
        elif k == "code":
            out += [chr(96) * 3 + (b["lang"] or "")] + b["t"].split("\n") + [chr(96) * 3, ""]
        elif k in ("note", "warn"):
            out += [":::{" + ("note" if k == "note" else "warning") + "}", b["t"], ":::", ""]
        elif k == "list":
            out += ["- " + x for x in b["items"]] + [""]
        elif k == "table":
            out += (
                ["| " + " | ".join(b["head"]) + " |", "|" + "---|" * len(b["head"])]
                + ["| " + " | ".join(r) + " |" for r in b["rows"]]
                + [""]
            )
    return out


SRC = {sp: {s: md(d) for s, d in docs.items()} for sp, docs in DOCS.items()}


def threads(sp, slug, d):
    if d["comments"] == 0 and slug != "deploy":
        return [
            dict(
                id="t1",
                anchor=d["summary"][:40],
                author="Sam Rivera",
                initials="SR",
                when="last week",
                state="resolved",
                text="Is this still accurate after the v3 launch?",
                replies=[
                    dict(
                        author="Maya Chen",
                        initials="MC",
                        text="Yes, checked against 3.4.",
                        when="last week",
                    )
                ],
                dele=None,
                ins=None,
            )
        ]
    return [
        dict(
            id="t1",
            anchor="Point your autoscaler at it rather than at CPU",
            author="Dev Patel",
            initials="DP",
            when="10 min ago",
            state="open",
            text="Can we link to the metrics reference here? People will ask which exporter emits this.",
            replies=[
                dict(
                    author="Maya Chen",
                    initials="MC",
                    text="Good call, adding a link once the reference page ships.",
                    when="8 min ago",
                )
            ],
            dele=None,
            ins=None,
        ),
        dict(
            id="t2",
            anchor="Never bake a token into the image",
            author="Priya Nair",
            initials="PN",
            when="1 hour ago",
            state="open",
            text="Should we mention workload identity as the preferred option on GKE and EKS?",
            replies=[],
            dele=None,
            ins=None,
        ),
        dict(
            id="t3",
            anchor="about 500 messages per consumer",
            author="Sam Rivera",
            initials="SR",
            when="25 min ago",
            state="suggestion",
            text="Our benchmark numbers changed in 3.4.",
            replies=[],
            dele="about 500 messages",
            ins="about 800 messages",
        ),
        dict(
            id="t4",
            anchor="Set terminationGracePeriodSeconds above the lease length",
            author="Ana Ruiz",
            initials="AR",
            when="20 min ago",
            state="suggestion",
            text="Clearer as an instruction with a number.",
            replies=[],
            dele="above the lease length",
            ins="to at least twice the lease length",
        ),
        dict(
            id="t5",
            anchor="Watch the dead-letter count",
            author="Lee Okafor",
            initials="LO",
            when="yesterday",
            state="resolved",
            text="Add the dashboard link?",
            replies=[dict(author="Maya Chen", initials="MC", text="Done in r4.", when="yesterday")],
            dele=None,
            ins=None,
        ),
    ]


THREADS = {sp: {s: threads(sp, s, d) for s, d in docs.items()} for sp, docs in DOCS.items()}


def revs(sp, slug, d):
    title = d["title"]
    base = [
        ("r5", d["author"], d["updated"], "Tighten rollout warning", "Current"),
        ("r4", "Maya Chen", "yesterday", "Add verify section", "Published"),
        ("r3", "Dev Patel", "3 days ago", "Railway notes", None),
        ("r2", "Sam Rivera", "last week", "Scale on queue depth", "Published"),
        ("r1", d["author"], "2 weeks ago", "First draft", None),
    ]
    paras = [b["t"] for b in d["blocks"] if b["k"] in ("p", "warn", "note")][:4] or [d["summary"]]
    out = {}
    for i, (rid, who, when, msg, badge) in enumerate(base):
        diff = [dict(op=" ", t="# " + title)]
        p = paras[i % len(paras)]
        diff += [
            dict(op="-", t=p[: max(20, len(p) // 2)] + "..."),
            dict(op="+", t=p),
            dict(op=" ", t=""),
        ]
        if i == 0:
            diff += [
                dict(op="-", t="If your grace period is short, messages may be redelivered."),
                dict(
                    op="+",
                    t="If your grace period is shorter than the lease, in-flight messages will be redelivered to the new version.",
                ),
            ]
        if i == 1:
            diff += [
                dict(op="+", t="## Verify"),
                dict(
                    op="+",
                    t="Watch the dead-letter count and consumer lag for ten minutes after each rollout.",
                ),
            ]
        out[rid] = dict(id=rid, author=who, when=when, msg=msg, badge=badge, diff=diff)
    return out


REVS = {sp: {s: revs(sp, s, d) for s, d in docs.items()} for sp, docs in DOCS.items()}
REVLIST = {
    sp: {
        s: [
            dict(id=r["id"], author=r["author"], when=r["when"], msg=r["msg"], badge=r["badge"])
            for r in rv.values()
        ]
        for s, rv in docs.items()
    }
    for sp, docs in REVS.items()
}


# ---------- writer
def write_page(rel, title, layout, data=(), inputs=(), types=TYPES, is_layout=False):
    folder = os.path.join(OUT, rel)
    os.makedirs(folder, exist_ok=True)
    parts = ["@plume 1", "title = %s" % json.dumps(title), "", "@data"]
    used_types = types if data else ""
    parts.append(used_types)
    for name in inputs:
        parts += ["[%s]" % name, 'type = "str"', "input = true", ""]
    for name, typ, fname, obj, pick in data:
        stem = fname[:-5]
        sdir = os.path.join(OUT, "_data")
        os.makedirs(sdir, exist_ok=True)
        sp = os.path.join(sdir, fname)
        text = json.dumps(obj, indent=1)
        if os.path.exists(sp):
            assert open(sp).read() == text, "two different objects share _data/" + fname
        else:
            open(sp, "w").write(text)
        parts += ["[%s]" % name, 'type = "%s"' % typ, 'shared = "%s"' % stem]
        if pick:
            parts.append("pick = %s" % json.dumps(pick))
        parts.append("")
    parts += ["@layout", tok(layout)]
    with open(os.path.join(folder, "_layout.plume" if is_layout else "page.plume"), "w") as f:
        f.write("\n".join(parts))


for _f in ("pages.py", "pages2.py", "pages3.py"):
    _p = os.path.join(os.path.dirname(__file__), _f)
    if os.path.exists(_p):
        exec(open(_p).read())
print("ok")
