# ---------- history and diff
HTYPES = (
    TYPES
    + """[types.Line]
op = "str"
t = "str"
[types.RevSum]
id = "str"
author = "str"
when = "str"
msg = "str"
badge = "str?"
[types.Rev]
id = "str"
author = "str"
when = "str"
msg = "str"
badge = "str?"
diff = "list[Line]"
"""
)
HIST = (
    """<div class="twol"><aside class="pane glass opal"><div class="row" style="margin-bottom:10px">"""
    + DOCTOOLS("History")
    + """</div><div class="tiny" style="margin-bottom:6px">Versions of {{ d.title }}</div>
{% for r in revlist %}<a href="/spaces/{{ space }}/history/{{ doc }}/{{ r.id }}" class="tree" style="display:block"><span style="display:block;padding:8px 10px;border-radius:10px;{{ 'background:#fff;box-shadow:inset 3px 0 0 var(--accent)' if r.id == rev else '' }}"><span class="row"><b class="small sp">{{ r.msg }}</b>{% if r.badge %}<span class="pill {{ 'ok' if r.badge == 'Published' else 'vio' }}">{{ r.badge }}</span>{% end %}</span><span class="small muted">{{ r.id }} · {{ r.author }} · {{ r.when }}</span></span></a>{% end %}</aside>
<section><div class="glass row" style="padding:12px 16px;margin-bottom:12px"><div class="sp"><b>{{ cur.msg }}</b><div class="small muted">{{ cur.id }} by {{ cur.author }}, {{ cur.when }} · compared with the version before</div></div><button class="ib" type="button" title="Restore this version" aria-label="Restore this version">[[i:undo]]</button><a class="ib" href="/spaces/{{ space }}/read/{{ doc }}" title="Read current" aria-label="Read current">[[i:book]]</a></div>
<div class="diff">{% for l in cur.diff %}<div class="{{ 'a' if l.op == '+' else ('d' if l.op == '-' else 's') }}">{{ l.t }}</div>{% end %}</div>
<p class="small muted" style="margin-top:10px">Published versions are immutable edition shards; restoring creates a new draft revision.</p></section></div>"""
)
write_page(
    "spaces/{space}/history/{doc}/{rev}",
    "History",
    HIST,
    data=[
        DOC_PICK,
        ("revlist", "list[RevSum]", "revlist.json", REVLIST, ["space", "doc"]),
        ("cur", "Rev", "revs.json", REVS, ["space", "doc", "rev"]),
    ],
    inputs=["space", "doc", "rev"],
    types=HTYPES,
)

# ---------- sharing and permissions (modal over the page)
STYPES = (
    TYPES
    + """[types.Person]
name = "str"
email = "str"
role = "str"
initials = "str"
hue = "str"
you = "bool"
[types.Team]
name = "str"
members = "int"
role = "str"
"""
)
ROLES = ["Reader", "Contributor", "Publisher", "Admin"]


def roleselect(var):
    return (
        '<select class="field small" aria-label="Role">'
        + "".join(
            "<option {{ 'selected' if %s == '%s' else '' }}>%s</option>" % (var, r, r)
            for r in ROLES
        )
        + "<option>Remove</option></select>"
    )


TABS = {
    "people": dict(slug="people", title="People"),
    "link": dict(slug="link", title="Link"),
    "teams": dict(slug="teams", title="Teams"),
}
SHARE = (
    """<article class="paper"><div class="prose">"""
    + DOCHEAD
    + BLOCKS
    + """</div></article>
<a class="scrim" href="/spaces/{{ space }}/read/{{ doc }}" aria-label="Close"></a>
<div class="modal glass opal" role="dialog" aria-label="Share"><div class="row" style="margin-bottom:14px"><b class="sp" style="font-size:17px">Share {{ d.title }} <span class="small muted">· {{ tb.title }}</span></b><a class="ib sm" href="/spaces/{{ space }}/read/{{ doc }}" title="Close" aria-label="Close">[[i:x]]</a></div>
<nav class="tabs" style="margin-bottom:14px">{% for k in ['people', 'link', 'teams'] %}<a class="{{ 'on' if tab == k else '' }}" href="/spaces/{{ space }}/share/{{ doc }}/{{ k }}">{{ k | capitalize }}</a>{% end %}</nav>
{% if tab == 'people' %}<div class="row" style="margin-bottom:12px"><input class="field" placeholder="Add people by name or email" aria-label="Invite">"""
    + roleselect("'Contributor'")
    + """<button class="ib pri" type="button" title="Invite" aria-label="Invite">[[i:plus]]</button></div>
{% for p in people %}<div class="row" style="padding:8px 0;border-bottom:1px solid var(--fine)"><span class="av {{ p.hue }}">{{ p.initials }}</span><div class="sp"><b class="small">{{ p.name }}{{ ' (you)' if p.you else '' }}</b><div class="small muted">{{ p.email }}</div></div>"""
    + roleselect("p.role")
    + """</div>{% end %}
{% elif tab == 'link' %}<div class="col">{% for v in [['Private', 'Only people and teams added here'], ['Internal', 'Anyone signed in to Halyard SSO'], ['Unlisted', 'Anyone with the link, kept out of search and agent catalogs'], ['Public', 'Published to docs.halyard.dev and /catalog.json']] %}<label class="glass row" style="padding:10px 14px;background:rgba(255,255,255,.75)"><input type="radio" name="vis" {{ 'checked' if v[0] == d.status or (v[0] == 'Private' and d.status == 'In review') else '' }}><div><b class="small">{{ v[0] }}</b><div class="small muted">{{ v[1] }}</div></div></label>{% end %}
<div class="row"><input class="field" readonly value="https://docs.halyard.dev/{{ space }}/{{ doc }}" aria-label="Link"><button class="ib" type="button" title="Copy link" aria-label="Copy link">[[i:copy]]</button></div><label class="small muted row">Preview links expire after<select class="field small"><option>24 hours</option><option selected>7 days</option><option>Never</option></select></label></div>
{% else %}{% for t in teams %}<div class="row" style="padding:10px 0;border-bottom:1px solid var(--fine)"><div class="sp"><b class="small">{{ t.name }}</b><div class="small muted">{{ t.members }} members · synced from SSO</div></div>"""
    + roleselect("t.role")
    + """</div>{% end %}<p class="small muted" style="margin-top:10px">Team access is a hosted Team feature. Roles follow the RBAC ladder: reader, contributor, publisher, admin.</p>{% end %}</div>"""
)
write_page(
    "spaces/{space}/share/{doc}/{tab}",
    "Share",
    SHARE,
    data=[
        DOC_PICK,
        ("people", "list[Person]", "people.json", PEOPLE, None),
        ("teams", "list[Team]", "teams.json", TEAMS, None),
        ("tb", "Lnk", "tabs.json", TABS, ["tab"]),
    ],
    inputs=["space", "doc", "tab"],
    types=STYPES,
)

# ---------- publish / deploy status
RTYPES = """[types.Run]
id = "str"
kind = "str"
state = "str"
title = "str"
who = "str"
when = "str"
dur = "str"
branch = "str"
url = "str"
steps = "list[list[str]]"
notes = "list[str]"
"""
RUNSUM = {sp: list(r.values()) for sp, r in RUNS.items()}
PUB = """<div class="twol"><aside class="pane glass opal"><div class="tiny" style="margin-bottom:8px">Publish runs</div>{% for r in runs %}<a href="/spaces/{{ space }}/publish/{{ r.id }}" style="display:block;padding:10px;border-radius:12px;margin-bottom:4px;{{ 'background:#fff;box-shadow:inset 3px 0 0 var(--accent)' if r.id == run else '' }}"><span class="row"><span class="dot {{ 'live' if r.state == 'Live' else ('run' if r.state == 'Building' else 'bad') }}"></span><b class="small sp">{{ r.title }}</b></span><span class="small muted">{{ r.kind }} · {{ r.when }}</span></a>{% end %}</aside>
<section><div class="glass opal sheen" style="padding:22px 24px;margin-bottom:14px"><div class="row"><span class="pill {{ 'ok' if cur.state == 'Live' else ('warn' if cur.state == 'Building' else 'bad') }}">{{ cur.state }}</span><span class="pill">{{ cur.kind }}</span><span class="sp"></span><span class="small muted">{{ cur.dur }}</span></div><h2 style="margin:10px 0 4px;font:600 26px var(--display)">{{ cur.title }}</h2><div class="small muted">{{ cur.who }} · {{ cur.when }} · {{ cur.branch }} · {{ cur.url }}</div></div>
<div class="glass" style="padding:8px 18px">{% for s in cur.steps %}<div class="row" style="padding:10px 0;border-bottom:1px solid var(--fine)"><span class="dot {{ 'ok' if s[1] == 'ok' else ('run' if s[1] == 'run' else ('bad' if s[1] == 'fail' else '')) }}"></span><span class="sp">{{ s[0] }}</span><span class="small muted">{{ s[2] if s[2] else s[1] }}</span></div>{% end %}</div>
<div class="glass" style="padding:14px 18px;margin-top:14px">{% for n in cur.notes %}<p class="small" style="margin:4px 0">{{ n }}</p>{% end %}</div>
<div class="row" style="margin-top:14px"><button class="ib" type="button" title="Run again" aria-label="Run again">[[i:undo]]</button><button class="ib" type="button" title="Roll back to previous version" aria-label="Roll back">[[i:left]]</button><button class="ib" type="button" title="Download PDF" aria-label="Download PDF">[[i:download]]</button><button class="ib" type="button" title="Open agent catalog" aria-label="Agent catalog">[[i:bot]]</button></div></section></div>"""
write_page(
    "spaces/{space}/publish/{run}",
    "Publish",
    PUB,
    data=[
        ("runs", "list[Run]", "runs.json", RUNSUM, ["space"]),
        ("cur", "Run", "runs_by_id.json", RUNS, ["space", "run"]),
    ],
    inputs=["space", "run"],
    types=RTYPES,
)

# ---------- changelog
CL = """<article class="paper"><div class="prose"><div class="meta"><span class="pill vio">Changelog</span></div><h1>What changed in {{ sp.name }}</h1><p class="small muted">Feed: /spaces/{{ space }}/changelog.atom</p>{% for r in rels %}<section style="display:grid;grid-template-columns:140px 1fr;gap:20px;padding:22px 0;border-top:1px solid var(--fine)"><div><b style="font:600 20px var(--display)">{{ r.ver }}</b><div class="small muted">{{ r.date }}</div></div><div>{% for it in r.items %}<p style="margin:0 0 8px"><span class="pill {{ 'ok' if it[0] == 'Added' else ('warn' if it[0] == 'Deprecated' else ('vio' if it[0] == 'Changed' else '')) }}">{{ it[0] }}</span> {{ it[1] }}</p>{% end %}</div></section>{% end %}</div></article>"""
write_page(
    "spaces/{space}/changelog",
    "Changelog",
    CL,
    data=[SPACE_PICK, ("rels", "list[Rel]", "rels.json", CHANGELOG, ["space"])],
    inputs=["space"],
    types=TYPES + '[types.Rel]\nver = "str"\ndate = "str"\nitems = "list[list[str]]"\n',
)

# ---------- API reference layout
ATYPES = """[types.Op]
method = "str"
path = "str"
title = "str"
tag = "str"
summary = "str"
params = "list[list[str]]"
request = "str"
response = "str"
status = "str"
[types.OpSum]
slug = "str"
method = "str"
title = "str"
tag = "str"
"""
OPSUM = {
    sp: [dict(slug=k, method=v["method"], title=v["title"], tag=v["tag"]) for k, v in ops.items()]
    for sp, ops in API_OPS.items()
}
API = """<div class="three" style="grid-template-columns:250px minmax(0,1fr) 380px"><aside class="pane glass opal"><div class="tiny" style="margin-bottom:6px">Endpoints</div>{% for o in ops %}<a href="/spaces/{{ space }}/api/{{ o.slug }}" class="row" style="padding:7px 10px;border-radius:10px;{{ 'background:#fff' if o.slug == op else '' }}"><span class="method {{ o.method }}">{{ o.method }}</span><span class="small">{{ o.title }}</span></a>{% end %}</aside>
<article class="paper"><div class="prose"><div class="meta"><span class="pill vio">API reference</span><span class="pill">{{ cur.tag }}</span></div><h1>{{ cur.title }}</h1><p class="row" style="font:14px var(--mono)"><span class="method {{ cur.method }}">{{ cur.method }}</span>{{ cur.path }}</p><p>{{ cur.summary }}</p><h2>Parameters</h2><table class="t"><tr><th>Name</th><th>Type</th><th></th><th>Notes</th></tr>{% for p in cur.params %}<tr><td>{{ p[0] }}</td><td>{{ p[1] }}</td><td><span class="pill {{ 'warn' if p[2] == 'required' else '' }}">{{ p[2] }}</span></td><td>{{ p[3] }}</td></tr>{% end %}</table><h2>Responses</h2><p><span class="pill ok">{{ cur.status }}</span></p></div></article>
<aside class="pane glass"><div class="tiny">Request</div><pre class="code" style="margin-top:8px"><span class="lang">json</span><code>{{ cur.request if cur.request else '(no body)' }}</code></pre><div class="tiny">Response {{ cur.status }}</div><pre class="code" style="margin-top:8px"><span class="lang">json</span><code>{{ cur.response if cur.response else '(empty)' }}</code></pre><div class="row"><input class="field small" value="hal_test_••••••••" aria-label="Token"><button class="ib pri" type="button" title="Send test request" aria-label="Send test request">[[i:right]]</button></div><p class="small muted" style="margin-top:8px">Try-it sends against the sandbox project.</p></aside></div>"""
write_page(
    "spaces/{space}/api/{op}",
    "API reference",
    API,
    data=[
        ("ops", "list[OpSum]", "ops.json", OPSUM, ["space"]),
        ("cur", "Op", "op.json", API_OPS, ["space", "op"]),
    ],
    inputs=["space", "op"],
    types=ATYPES,
)
