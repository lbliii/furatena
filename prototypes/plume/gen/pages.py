BLOCKS = """{% for b in d.blocks %}{% if b.k == "h2" %}<h2 id="{{ b.id }}">{{ b.t }}</h2>{% elif b.k == "h3" %}<h3 id="{{ b.id }}">{{ b.t }}</h3>{% elif b.k == "step" %}<h2 class="step" id="{{ b.id }}"><span class="stepn">{{ b.n }}</span>{{ b.t }}</h2>{% elif b.k == "p" %}<p>{{ b.t }}</p>{% elif b.k == "code" %}<pre class="code"><span class="lang">{{ b.lang }}</span><code>{{ b.t }}</code></pre>{% elif b.k == "note" %}<aside class="callout note"><b>Note</b><p>{{ b.t }}</p></aside>{% elif b.k == "warn" %}<aside class="callout warn"><b>Warning</b><p>{{ b.t }}</p></aside>{% elif b.k == "list" %}<ul>{% for it in b.items %}<li>{{ it }}</li>{% end %}</ul>{% elif b.k == "table" %}<table class="t"><tr>{% for h in b.head %}<th>{{ h }}</th>{% end %}</tr>{% for r in b.rows %}<tr>{% for c in r %}<td>{{ c }}</td>{% end %}</tr>{% end %}</table>{% end %}{% end %}"""
STATUS_PILL = """<span class="pill {{ 'ok' if d.status == 'Public' else ('warn' if d.status == 'In review' else ('vio' if d.status == 'Internal' else '')) }}">{{ d.status }}</span>"""
DOCHEAD = (
    """<div class="meta"><span class="pill vio">{{ d.kind | capitalize }}</span>"""
    + STATUS_PILL
    + """<span class="small muted">{{ d.section }} · {{ d.read_min }} min read · updated {{ d.updated }} by {{ d.author }}</span></div><h1>{{ d.title }}</h1><p class="lede">{{ d.summary }}</p>"""
)
TREE = """<div class="tree">{% for s in sp.tree %}<div class="tiny sec">{{ s.title }}</div>{% for it in s.items %}<a href="/spaces/{{ space }}/read/{{ it.slug }}" class="{{ 'on' if it.slug == doc else '' }}">{{ it.title }}</a>{% end %}{% end %}</div>"""


def DOCTOOLS(cur):
    items = [
        ("book", "read", "Read"),
        ("focus", "focus", "Focus"),
        ("pen", "edit/{{ doc }}/rich", "Edit"),
        ("chat", "comments/{{ doc }}/open", "Comments"),
        ("clock", "history/{{ doc }}/{{ d.rev }}", "History"),
        ("users", "share/{{ doc }}/people", "Share"),
    ]
    out = '<div class="row" style="gap:4px">'
    for icn, path, lab in items:
        href = "/spaces/{{ space }}/" + (path if "/" in path else path + "/{{ doc }}")
        out += '<a class="ib sm %s" href="%s" title="%s" aria-label="%s">[[i:%s]]</a>' % (
            "on" if lab == cur else "",
            href,
            lab,
            lab,
            icn,
        )
    return out + "</div>"


SPACE_PICK = ("sp", "Space", "spaces.json", SPACE_DATA, ["space"])
DOC_PICK = ("d", "Doc", "docs.json", DOCS, ["space", "doc"])

# ---------- root layout
ROOT = (
    CSS
    + """
<div class="wrap">
<header class="top glass opal">
<a class="brand" href="/">Furatena</a>
{% block nav %}<nav class="row" style="gap:2px">
<a class="ib {{ 'on' if page.path == '/home' else '' }}" href="/home" title="Home" aria-label="Home">[[i:home]]</a>
<a class="ib {{ 'on' if page.path.startswith('/spaces') else '' }}" href="/spaces/halyard" title="Spaces" aria-label="Spaces">[[i:grid]]</a>
<a class="ib {{ 'on' if page.path.startswith('/search') else '' }}" href="/search/results" title="Search" aria-label="Search">[[i:search]]</a>
</nav>{% end %}
<form class="find" action="/search/results" method="get" role="search"><input class="field" name="q" placeholder="Search every space" aria-label="Search"></form>
<a class="ib" href="/onboarding/welcome" title="Start a new site" aria-label="Start a new site">[[i:plus]]</a>
<a class="ib" href="/map" title="Prototype map" aria-label="Prototype map">[[i:map]]</a>
<a class="ib" href="/settings/workspace" title="Settings" aria-label="Settings">[[i:gear]]</a>
<a href="/settings/account" title="Maya Chen" aria-label="Account"><span class="av">MC</span></a>
</header>
<main>{% block content %}{% end %}</main>
<div class="foot">Furatena prototype · rendered by Plume and Kida · fake content</div>
</div>"""
)
write_page("", "Furatena", ROOT, is_layout=True, types="")

# ---------- space layout
RAIL = [
    ("grid", "", "Overview"),
    ("book", "read/{{ sp.first }}", "Read"),
    ("pen", "edit/{{ sp.first }}/rich", "Edit"),
    ("plus", "new", "New page"),
    ("rocket", "publish/{{ sp.first_run }}", "Publish"),
    ("list", "changelog", "Changelog"),
]
rail = '{% block nav %}<nav class="rail glass opal" aria-label="Space">'
for icn, path, lab in RAIL:
    href = "/spaces/{{ space }}" + ("/" + path if path else "")
    seg = path.split("/")[0]
    cond = (
        "page.path == '/spaces/' ~ space"
        if not path
        else "page.path.startswith('/spaces/' ~ space ~ '/%s')" % seg
    )
    rail += (
        '<a class="ib {{ \'on\' if %s else \'\' }}" href="%s" title="%s" aria-label="%s">[[i:%s]]</a>'
        % (cond, href, lab, lab, icn)
    )
rail += """{% if sp.first_op %}<a class="ib {{ 'on' if page.path.startswith('/spaces/' ~ space ~ '/api') else '' }}" href="/spaces/{{ space }}/api/{{ sp.first_op }}" title="API reference" aria-label="API reference">[[i:braces]]</a>{% end %}<hr><a class="ib" href="/settings/roles" title="Space access" aria-label="Space access">[[i:shield]]</a></nav>{% end %}"""
SPL = '<div class="shell">' + rail + "<div>{% block content %}{% end %}</div></div>"
write_page("spaces/{space}", "Space", SPL, data=[SPACE_PICK], inputs=["space"], is_layout=True)

# ---------- space overview (landing layout)
OVER = """<section class="glass opal sheen" style="padding:34px 36px;margin-bottom:16px">
<div class="row"><span class="tiny">{{ sp.visibility }} space · edition {{ sp.edition }}</span><span class="sp"></span>{% if sp.live %}<span class="dot live" title="Live"></span>{% end %}</div>
<h1 style="font:600 44px/1.1 var(--display);margin:8px 0">{{ sp.name }}</h1><p class="lede" style="font-size:18px;max-width:60ch">{{ sp.tagline }}</p>
<div class="row" style="margin-top:14px"><a class="ib pri" href="/spaces/{{ space }}/read/{{ sp.first }}" title="Start reading" aria-label="Start reading">[[i:right]]</a><a class="ib" href="/spaces/{{ space }}/edit/{{ sp.first }}/rich" title="Edit" aria-label="Edit">[[i:pen]]</a><a class="ib" href="/spaces/{{ space }}/share/{{ sp.first }}/people" title="Share" aria-label="Share">[[i:users]]</a></div>
</section>
<div class="two"><div class="cards">{% for s in sp.tree %}<div class="glass card tilt"><div class="tiny">{{ s.title }}</div>{% for it in s.items %}<a href="/spaces/{{ space }}/read/{{ it.slug }}" class="row" style="padding:8px 0;border-bottom:1px solid var(--fine)"><span class="sp">{{ it.title }}</span><span class="pill {{ 'ok' if it.status == 'Public' else ('warn' if it.status == 'In review' else '') }}">{{ it.status }}</span></a>{% end %}</div>{% end %}</div>
<div class="col"><div class="glass card"><div class="tiny">Agent readiness</div><div class="row" style="margin-top:10px"><div class="ring" style="--v:{{ sp.score }}"><span>{{ sp.score }}</span></div><div class="small muted">Catalog, llms.txt and MCP answers are in sync with the published pages. {{ sp.mounts }} mounted catalogs.</div></div></div>
<a class="glass card" href="/spaces/{{ space }}/publish/{{ sp.first_run }}"><div class="tiny">Latest publish</div><p style="margin:8px 0 0">See the last run, its checks and its preview link.</p></a>
<a class="glass card" href="/spaces/{{ space }}/changelog"><div class="tiny">Changelog</div><p style="margin:8px 0 0">Release notes for this space.</p></a></div></div>"""
write_page("spaces/{space}", "Space overview", OVER, data=[SPACE_PICK], inputs=["space"])

# ---------- reading mode, expanded outline
READ = (
    """<div class="three"><aside class="pane glass opal" aria-label="Outline"><div class="row" style="margin-bottom:6px"><a href="/spaces/{{ space }}" style="font-weight:600" class="sp">{{ sp.name }}</a><a class="ib sm" href="/spaces/{{ space }}/focus/{{ doc }}" title="Collapse outline" aria-label="Collapse outline">[[i:panel]]</a></div><div class="row small muted" style="margin:0 10px 6px"><span class="pill">{{ sp.edition }}</span><span class="pill">{{ sp.visibility }}</span></div>"""
    + TREE
    + """</aside>
<article class="paper"><div class="prose">"""
    + DOCHEAD
    + BLOCKS
    + """
<div class="pn">{% if d.prev %}<a href="/spaces/{{ space }}/read/{{ d.prev.slug }}"><div class="tiny">Previous</div>{{ d.prev.title }}</a>{% else %}<span></span>{% end %}{% if d.next %}<a class="r" href="/spaces/{{ space }}/read/{{ d.next.slug }}"><div class="tiny">Next</div>{{ d.next.title }}</a>{% end %}</div></div></article>
<aside class="pane glass" aria-label="On this page">"""
    + DOCTOOLS("Read")
    + """<hr class="vr" style="margin:10px 0"><div class="tiny" style="margin-bottom:6px">On this page</div><nav class="toc">{% for t in d.toc %}<a class="{{ 'l3' if t.lvl == 3 else '' }}" href="#{{ t.id }}">{{ t.t }}</a>{% end %}</nav>
{% if d.comments %}<a href="/spaces/{{ space }}/comments/{{ doc }}/open" class="row small" style="margin-top:14px"><span class="pill warn">{{ d.comments }} open</span><span class="muted">comments</span></a>{% end %}
<div class="row" style="margin-top:14px;gap:4px"><a class="ib sm" href="/spaces/{{ space }}/publish/{{ sp.first_run }}" title="Export PDF" aria-label="Export PDF">[[i:download]]</a><a class="ib sm" href="/spaces/{{ space }}/publish/{{ sp.first_run }}" title="Agent view" aria-label="Agent view">[[i:bot]]</a></div></aside></div>"""
)
write_page(
    "spaces/{space}/read/{doc}", "Read", READ, data=[SPACE_PICK, DOC_PICK], inputs=["space", "doc"]
)

FOCUS = (
    """<div style="display:grid;grid-template-columns:52px minmax(0,1fr) 52px;gap:16px;align-items:start"><aside class="rail glass" aria-label="Outline collapsed"><a class="ib" href="/spaces/{{ space }}/read/{{ doc }}" title="Expand outline" aria-label="Expand outline">[[i:panel]]</a>{% if d.prev %}<a class="ib" href="/spaces/{{ space }}/focus/{{ d.prev.slug }}" title="{{ d.prev.title }}" aria-label="Previous page">[[i:left]]</a>{% end %}{% if d.next %}<a class="ib" href="/spaces/{{ space }}/focus/{{ d.next.slug }}" title="{{ d.next.title }}" aria-label="Next page">[[i:right]]</a>{% end %}</aside>
<article class="paper" style="padding:56px 9vw"><div class="prose" style="margin:0 auto">"""
    + DOCHEAD
    + BLOCKS
    + """</div></article><aside class="rail glass"><a class="ib" href="/spaces/{{ space }}/edit/{{ doc }}/rich" title="Edit" aria-label="Edit">[[i:pen]]</a><a class="ib" href="/spaces/{{ space }}/comments/{{ doc }}/open" title="Comments" aria-label="Comments">[[i:chat]]</a></aside></div>"""
)
write_page("spaces/{space}/focus/{doc}", "Focus", FOCUS, data=[DOC_PICK], inputs=["space", "doc"])

# ---------- editor
MODES = {
    "rich": dict(slug="rich", title="Rich", status="Saved"),
    "split": dict(slug="split", title="Split", status="Saved"),
    "source": dict(slug="source", title="Source", status="Saved"),
    "saving": dict(slug="saving", title="Rich", status="Saving"),
    "conflict": dict(slug="conflict", title="Rich", status="Conflict"),
}
TOOLBAR = (
    """<div class="glass opal row" style="padding:8px 10px;margin-bottom:14px;position:sticky;top:84px;z-index:10">
<a class="ib sm" href="/spaces/{{ space }}/read/{{ doc }}" title="Back to reading" aria-label="Back to reading">[[i:left]]</a><b class="small" style="margin:0 8px">{{ d.title }}</b>"""
    + STATUS_PILL
    + """
<span class="vr" style="height:22px;border-left:1px solid var(--line);margin:0 6px"></span>
<span class="ib sm" title="Heading">[[i:h]]</span><span class="ib sm" title="Bold">[[i:bold]]</span><span class="ib sm" title="Italic">[[i:italic]]</span><span class="ib sm" title="Link">[[i:link]]</span><span class="ib sm" title="Code">[[i:code]]</span><span class="ib sm" title="List">[[i:list]]</span><span class="ib sm" title="Callout directive">[[i:callout]]</span><span class="ib sm" title="Image">[[i:image]]</span>
<span class="sp"></span>
<span class="small {{ 'muted' if m.status == 'Saved' else '' }}" style="{{ 'color:var(--gold)' if m.status == 'Saving' else ('color:#a3283d' if m.status == 'Conflict' else '') }}">{{ 'Saved to draft · r5' if m.status == 'Saved' else ('Saving…' if m.status == 'Saving' else 'Edit conflict') }}</span>
<span class="row" style="gap:-6px;margin:0 6px"><span class="av teal" title="Dev Patel is editing">DP</span></span>
<div class="tabs" style="padding:2px"><a class="ib sm {{ 'on' if m.title == 'Rich' else '' }}" href="/spaces/{{ space }}/edit/{{ doc }}/rich" title="Rich editor" aria-label="Rich editor">[[i:pen]]</a><a class="ib sm {{ 'on' if mode == 'split' else '' }}" href="/spaces/{{ space }}/edit/{{ doc }}/split" title="Markdown and preview" aria-label="Markdown and preview">[[i:split]]</a><a class="ib sm {{ 'on' if mode == 'source' else '' }}" href="/spaces/{{ space }}/edit/{{ doc }}/source" title="Markdown source" aria-label="Markdown source">[[i:code]]</a></div>
<a class="ib sm" href="/spaces/{{ space }}/comments/{{ doc }}/open" title="Comments" aria-label="Comments">[[i:chat]]</a><a class="ib sm" href="/spaces/{{ space }}/history/{{ doc }}/{{ d.rev }}" title="History" aria-label="History">[[i:clock]]</a><a class="ib sm" href="/spaces/{{ space }}/share/{{ doc }}/people" title="Share" aria-label="Share">[[i:users]]</a><a class="ib sm pri" href="/spaces/{{ space }}/publish/{{ sp.first_run }}" title="Submit for review and publish" aria-label="Publish">[[i:rocket]]</a></div>"""
)
SRCVIEW = """<div class="row" style="align-items:stretch;gap:0"><div class="gutter">{% for l in src %}{{ loop.index }}<br>{% end %}</div><textarea class="ed-src" style="padding-left:14px" aria-label="Markdown source">{% for l in src %}{{ l }}
{% end %}</textarea></div>"""
EDIT = (
    TOOLBAR
    + """
{% if mode == 'conflict' %}<div class="glass" style="padding:14px 18px;margin-bottom:14px;border-color:#f2c4cc;background:rgba(255,241,243,.8)"><div class="row"><b class="sp">Dev Patel saved a newer version while you were editing</b><a class="ib sm" href="/spaces/{{ space }}/history/{{ doc }}/{{ d.rev }}" title="Compare" aria-label="Compare">[[i:split]]</a></div>
<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:10px"><div class="paper" style="padding:16px 18px"><div class="tiny">Yours</div><p class="prose" style="font-size:15px;margin:6px 0">Set terminationGracePeriodSeconds above the lease length.</p><a class="ib sm ok" href="/spaces/{{ space }}/edit/{{ doc }}/rich" title="Keep yours" aria-label="Keep yours">[[i:check]]</a></div><div class="paper" style="padding:16px 18px"><div class="tiny">Theirs · r5 · 1 min ago</div><p class="prose" style="font-size:15px;margin:6px 0">Set terminationGracePeriodSeconds to at least twice the lease length.</p><a class="ib sm ok" href="/spaces/{{ space }}/edit/{{ doc }}/rich" title="Keep theirs" aria-label="Keep theirs">[[i:check]]</a></div></div></div>{% end %}
{% if mode == 'split' %}<div style="display:grid;grid-template-columns:1fr 1fr;gap:14px"><div class="glass" style="padding:18px">"""
    + SRCVIEW
    + """</div><article class="paper" style="padding:32px 36px"><div class="prose" style="font-size:16px">"""
    + DOCHEAD
    + BLOCKS
    + """</div></article></div>
{% elif mode == 'source' %}<div class="two"><div class="paper" style="padding:22px">"""
    + SRCVIEW
    + """</div><aside class="pane glass"><div class="tiny">Check</div><div class="col small" style="margin-top:8px"><div class="row"><span class="dot ok"></span><span>Front matter valid</span></div><div class="row"><span class="dot ok"></span><span>Directives known</span></div><div class="row"><span class="dot run"></span><span>1 link waits for an unpublished page</span></div><div class="row"><span class="dot ok"></span><span>Agent summary present</span></div></div><hr class="vr" style="margin:12px 0"><div class="tiny">Directives</div><p class="small muted" style="margin-top:6px">Type <span class="kbd">:::</span> for note, warning, tabs, steps, cards or api.</p></aside></div>
{% else %}<div class="two"><article class="paper" style="{{ 'opacity:.75' if mode == 'saving' else '' }}"><div class="prose" contenteditable="true" spellcheck="true">"""
    + DOCHEAD
    + BLOCKS
    + """</div></article>
<aside class="pane glass"><div class="tiny">Page</div><div class="col small" style="margin-top:8px"><label>Visibility<select class="field" style="display:block;margin-top:4px;width:100%"><option>Draft</option><option>Private preview</option><option>Unlisted</option><option selected>Public</option><option>Archived</option></select></label><label>View kind<select class="field" style="display:block;margin-top:4px;width:100%"><option selected>{{ d.kind }}</option><option>guide</option><option>reference</option><option>tutorial</option><option>changelog</option></select></label><label>Summary for agents<textarea class="field" rows="3" style="margin-top:4px">{{ d.summary }}</textarea></label></div>
<hr class="vr" style="margin:12px 0"><div class="tiny">Here now</div><div class="row small" style="margin-top:8px"><span class="av">MC</span><span class="av teal">DP</span><span class="muted">Dev is in Roll out safely</span></div></aside></div>{% end %}
{% if mode == 'saving' %}<div class="toast glass opal row"><span class="dot run"></span><span class="small">Saving to draft…</span></div>{% end %}"""
)
EDIT = EDIT.replace("{{ sp.first_run }}", "{{ run }}")
RUNOF = {sp: s["first_run"] for sp, s in SPACES.items()}
write_page(
    "spaces/{space}/edit/{doc}/{mode}",
    "Edit",
    EDIT,
    data=[
        DOC_PICK,
        ("m", "Lnkm", "modes.json", MODES, ["mode"]),
        ("src", "list[str]", "src.json", SRC, ["space", "doc"]),
        ("run", "str", "first_run.json", RUNOF, ["space"]),
    ],
    inputs=["space", "doc", "mode"],
    types=TYPES + '[types.Lnkm]\nslug = "str"\ntitle = "str"\nstatus = "str"\n',
)

# ---------- new page (empty state)
NEW = (
    """<div class="glass opal sheen" style="padding:40px;text-align:center;margin-bottom:16px"><h1 style="font:600 38px var(--display)">A blank page in {{ sp.name }}</h1><p class="muted">Pick a starting shape, or press <span class="kbd">/</span> on the empty line to insert any directive.</p></div>
<div class="cards">"""
    + "".join(
        '<a class="glass card tilt" href="/spaces/{{ space }}/edit/{{ sp.first }}/rich"><div class="tiny">%s</div><p style="margin:8px 0 0">%s</p></a>'
        % (a, b)
        for a, b in [
            ("Guide", "Explain how to do a job, with sections and callouts."),
            ("Tutorial", "Numbered steps that end in a working result."),
            ("Reference", "Tables of options, flags or endpoints."),
            ("Changelog", "Dated release entries."),
            ("Blank", "Just a title and an empty line."),
        ]
    )
    + """</div>
<article class="paper" style="margin-top:16px"><div class="prose"><h1 class="muted" contenteditable="true">Untitled</h1><p class="muted" contenteditable="true">Start writing, or type / for blocks…</p></div></article>"""
)
write_page("spaces/{space}/new", "New page", NEW, data=[SPACE_PICK], inputs=["space"])

# ---------- comments and suggestions
FILTERS = {
    "open": dict(slug="open", title="Open"),
    "resolved": dict(slug="resolved", title="Resolved"),
    "suggestions": dict(slug="suggestions", title="Suggestions"),
}
CTYPES = (
    TYPES
    + """[types.Reply]
author = "str"
initials = "str"
text = "str"
when = "str"
[types.Thread]
id = "str"
anchor = "str"
author = "str"
initials = "str"
when = "str"
state = "str"
text = "str"
replies = "list[Reply]"
dele = "str?"
ins = "str?"
"""
)
COMM = (
    """<div class="two"><article class="paper"><div class="prose">"""
    + DOCHEAD
    + """<div class="tiny" style="margin:18px 0 8px">{{ f.title }} on this page</div>{% for th in threads %}{% if (view == 'suggestions' and th.state == 'suggestion') or th.state == view %}<p><mark class="c">{{ th.anchor }}</mark>{% if th.dele %} <del>{{ th.dele }}</del> <ins>{{ th.ins }}</ins>{% end %}</p>{% end %}{% end %}"""
    + BLOCKS
    + """</div></article>
<aside class="pane glass opal"><div class="row" style="margin-bottom:12px">"""
    + DOCTOOLS("Comments")
    + """</div><nav class="tabs" style="margin-bottom:12px">{% for k in ['open', 'resolved', 'suggestions'] %}<a class="{{ 'on' if view == k else '' }}" href="/spaces/{{ space }}/comments/{{ doc }}/{{ k }}">{{ k | capitalize }}</a>{% end %}</nav>
{% for th in threads %}{% if (view == 'suggestions' and th.state == 'suggestion') or th.state == view %}<div class="glass" style="padding:12px 14px;margin-bottom:10px;background:rgba(255,255,255,.8)"><div class="row"><span class="av {{ 'teal' if th.initials == 'DP' else ('gold' if th.initials == 'SR' else ('rose' if th.initials == 'AR' else ('sky' if th.initials == 'PN' else ''))) }}">{{ th.initials }}</span><b class="small">{{ th.author }}</b><span class="small muted sp">{{ th.when }}</span>{% if th.state == 'open' %}<button class="ib sm ok" type="button" title="Resolve" aria-label="Resolve">[[i:check]]</button>{% elif th.state == 'resolved' %}<button class="ib sm" type="button" title="Reopen" aria-label="Reopen">[[i:undo]]</button>{% else %}<button class="ib sm ok" type="button" title="Accept suggestion" aria-label="Accept suggestion">[[i:check]]</button><button class="ib sm no" type="button" title="Reject suggestion" aria-label="Reject suggestion">[[i:x]]</button>{% end %}</div>
<div class="small muted" style="margin:6px 0;border-left:2px solid #e9c46a;padding-left:8px">{{ th.anchor }}</div>{% if th.dele %}<div class="small" style="margin-bottom:6px"><del>{{ th.dele }}</del> <ins>{{ th.ins }}</ins></div>{% end %}<div class="small">{{ th.text }}</div>
{% for r in th.replies %}<div class="row small" style="margin-top:8px;align-items:flex-start"><span class="av" style="width:22px;height:22px;font-size:9px">{{ r.initials }}</span><div><b>{{ r.author }}</b> <span class="muted">{{ r.when }}</span><div>{{ r.text }}</div></div></div>{% end %}
{% if th.state != 'resolved' %}<input class="field small" style="margin-top:8px" placeholder="Reply" aria-label="Reply">{% end %}</div>{% end %}{% end %}</aside></div>"""
)
write_page(
    "spaces/{space}/comments/{doc}/{view}",
    "Comments",
    COMM,
    data=[
        DOC_PICK,
        ("threads", "list[Thread]", "threads.json", THREADS, ["space", "doc"]),
        ("f", "Lnk", "filters.json", FILTERS, ["view"]),
    ],
    inputs=["space", "doc", "view"],
    types=CTYPES,
)
