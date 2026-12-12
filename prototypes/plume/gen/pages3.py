def card(title, body, href=None, cls="glass card tilt"):
    tag = 'a href="%s"' % href if href else "div"
    return '<%s class="%s"><div class="tiny">%s</div><p style="margin:8px 0 0">%s</p></%s>' % (
        tag,
        cls,
        E(title),
        E(body),
        "a" if href else "div",
    )


# ---------- landing
LAND = (
    """<section style="display:grid;grid-template-columns:1.05fr 1fr;gap:40px;align-items:center;padding:40px 10px 30px"><div><div class="tiny">Live documentation from markdown</div><h1 class="hero">Docs that update<br>as you write.</h1><p class="lede" style="font-size:19px;max-width:46ch">Furatena turns a folder of markdown into a searchable docs site, a static export and an agent-readable catalog, all from one corpus. Edit in the browser or in your repo; readers see it live.</p>
<div class="row" style="margin-top:20px"><a class="ib pri" style="width:48px;height:48px" href="/onboarding/welcome" title="Get started" aria-label="Get started">[[i:right]]</a><a class="ib" style="width:48px;height:48px" href="/spaces/halyard/read/deploy" title="See a live example" aria-label="See a live example">[[i:eye]]</a></div></div>
<div class="glass opal tilt" style="padding:16px"><div class="row" style="margin-bottom:10px"><span class="dot live"></span><span class="small muted">docs.halyard.dev/deploy</span></div><div class="paper" style="padding:24px 28px"><div class="prose" style="font-size:15px"><h1 style="font-size:26px">Deploy consumers</h1><p>Drain before you stop. A consumer that receives SIGTERM should stop leasing new messages…</p><aside class="callout note"><b>Note</b><p>A target of about 500 messages per consumer keeps latency under a second.</p></aside></div></div></div></section>
<div class="cards" style="grid-template-columns:repeat(4,1fr)">"""
    + "".join(
        card(a, b)
        for a, b in [
            (
                "Live, not rebuilt",
                "Pages render from an indexed graph and swap in place. No static rebuild loop.",
            ),
            (
                "Agent-ready",
                "Every page ships in /catalog.json, llms.txt and an MCP server, scored for readiness.",
            ),
            (
                "Review like code",
                "Suggestions, approvals and governed PR previews before anything goes public.",
            ),
            (
                "Yours to host",
                "MIT, one Python package, one Railway template. Hosted Team adds SSO and audit.",
            ),
        ]
    )
    + """</div>
<section style="display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:24px"><div class="glass card"><div class="tiny">Open source</div><h2 style="font:600 34px var(--display);margin:8px 0">Free</h2><p class="muted">fura CLI, live serve, static export, search, catalog and MCP. Self-host anywhere.</p></div><div class="glass opal sheen card"><div class="row"><div class="tiny sp">Team, hosted</div><span class="pill team">Team</span></div><h2 style="font:600 34px var(--display);margin:8px 0">$12 per editor</h2><p class="muted">Browser editing with comments and suggestions, SSO, roles per space, audit log, preview identity and managed publishing.</p></div></section>"""
)
write_page("", "Furatena · live documentation from markdown", LAND)

# ---------- workspace home dashboard
HOME = (
    """<div class="row" style="margin:6px 4px 16px"><div class="sp"><div class="tiny">Halyard workspace</div><h1 style="font:600 34px var(--display);margin:4px 0">Good afternoon, Maya</h1></div><a class="ib pri" href="/spaces/halyard/new" title="New page" aria-label="New page">[[i:plus]]</a></div>
<div class="cards" style="grid-template-columns:repeat(3,1fr)">"""
    + "".join(
        '<a class="glass opal card tilt" href="/spaces/%s"><div class="row"><span class="tiny sp">%s · %s</span><span class="dot %s"></span></div><h2 style="font:600 22px var(--display);margin:10px 0 4px">%s</h2><p class="small muted" style="margin:0">%s</p><div class="row small" style="margin-top:12px"><span class="pill">%d pages</span><span class="pill vio">Agent score %d</span></div></a>'
        % (
            k,
            s["visibility"],
            s["edition"],
            "live" if s["live"] else "",
            E(s["name"]),
            E(s["tagline"]),
            len(DOCS[k]),
            s["score"],
        )
        for k, s in SPACES.items()
    )
    + """</div>
<div style="display:grid;grid-template-columns:1.2fr 1fr;gap:16px;margin-top:16px"><section class="glass card"><div class="tiny" style="margin-bottom:8px">Waiting for your review</div>
<a class="row" href="/spaces/halyard/comments/deploy/suggestions" style="padding:10px 0;border-bottom:1px solid var(--fine)"><span class="av gold">SR</span><span class="sp">2 suggestions on Deploy consumers to production</span><span class="pill warn">In review</span></a>
<a class="row" href="/spaces/halyard/publish/run-419" style="padding:10px 0;border-bottom:1px solid var(--fine)"><span class="av teal">DP</span><span class="sp">Preview of Migrate from v2 to v3 is building</span><span class="pill">Preview</span></a>
<a class="row" href="/spaces/halyard/publish/run-417" style="padding:10px 0"><span class="av gold">SR</span><span class="sp">Publish failed: one broken link in Configuration reference</span><span class="pill bad">Failed</span></a></section>
<section class="glass card"><div class="tiny" style="margin-bottom:8px">Recent activity</div>"""
    + "".join(
        '<a class="row small" href="%s" style="padding:8px 0;border-bottom:1px solid var(--fine)"><span class="av %s" style="width:24px;height:24px;font-size:9px">%s</span><span class="sp">%s</span><span class="muted">%s</span></a>'
        % (h, c, i, E(t), w)
        for h, c, i, t, w in [
            (
                "/spaces/halyard/history/deploy/r5",
                "",
                "MC",
                "Maya edited Deploy consumers to production",
                "12m",
            ),
            (
                "/spaces/halyard/comments/deploy/open",
                "teal",
                "DP",
                "Dev commented on Scale on queue depth",
                "10m",
            ),
            (
                "/spaces/halyard/edit/migrate-v3/rich",
                "teal",
                "DP",
                "Dev started Migrate from v2 to v3",
                "5m",
            ),
            ("/spaces/api/changelog", "rose", "AR", "Ana regenerated the API reference", "1d"),
            ("/spaces/handbook/read/oncall", "sky", "LO", "Lee updated the On-call guide", "3h"),
        ]
    )
    + """</section></div>"""
)
write_page("home", "Home · Furatena", HOME)

# ---------- search
HITS = [
    dict(
        space="halyard",
        doc="deploy",
        title="Deploy consumers to production",
        section="Halyard Platform › Guides",
        kind="Guide",
        pre="Halyard exports the backlog per ",
        hit="queue depth",
        post=" as a metric. Point your autoscaler at it rather than at CPU.",
    ),
    dict(
        space="halyard",
        doc="config",
        title="Configuration reference",
        section="Halyard Platform › Reference",
        kind="Reference",
        pre="lease · duration · 30s · 5s to 12h. Options that control ",
        hit="queue depth",
        post=" limits and retention.",
    ),
    dict(
        space="api",
        doc="overview",
        title="API overview",
        section="Halyard API › Introduction",
        kind="Guide",
        pre="List endpoints return ",
        hit="queue depth",
        post=" in the stats object for each queue.",
    ),
    dict(
        space="handbook",
        doc="oncall",
        title="On-call guide",
        section="Engineering Handbook › Operations",
        kind="Internal",
        pre="Page when ",
        hit="queue depth",
        post=" stays above 10,000 for five minutes.",
    ),
]
SEARCH = {
    "results": dict(
        slug="results",
        query="queue depth",
        filters=[],
        hits=HITS,
        answer="Scale consumers on the halyard_queue_depth metric, targeting about 500 messages per consumer. See Deploy consumers to production, Scale on queue depth.",
    ),
    "filtered": dict(
        slug="filtered",
        query="queue depth",
        filters=["Halyard Platform", "Guides", "Edition v3"],
        hits=HITS[:1],
        answer=None,
    ),
    "empty": dict(slug="empty", query="kafka connector", filters=[], hits=[], answer=None),
}
SRTYPES = """[types.Hit]
space = "str"
doc = "str"
title = "str"
section = "str"
kind = "str"
pre = "str"
hit = "str"
post = "str"
[types.Search]
slug = "str"
query = "str"
filters = "list[str]"
hits = "list[Hit]"
answer = "str?"
"""
SRCH = """<div class="glass opal sheen" style="padding:22px;margin-bottom:16px"><form action="/search/results" method="get" role="search" class="row"><input class="field" style="font-size:18px;padding:13px 16px" name="q" value="{{ s.query }}" aria-label="Search"><button class="ib pri" style="width:48px;height:48px" title="Search" aria-label="Search">[[i:search]]</button></form>
<div class="row" style="margin-top:12px;flex-wrap:wrap"><a class="ib sm {{ 'on' if s.filters else '' }}" href="/search/{{ 'results' if s.filters else 'filtered' }}" title="Filters" aria-label="Filters">[[i:filter]]</a>{% for f in ['Halyard Platform', 'Halyard API', 'Engineering Handbook', 'Guides', 'Reference', 'Edition v3', 'Edition v2'] %}<a href="/search/{{ 'results' if f in s.filters else 'filtered' }}" class="pill {{ 'vio' if f in s.filters else '' }}">{{ f }}</a>{% end %}</div></div>
{% if s.answer %}<div class="glass opal" style="padding:16px 20px;margin-bottom:14px"><div class="tiny">Answer from the catalog</div><p style="margin:6px 0 0">{{ s.answer }}</p></div>{% end %}
{% if s.hits %}<div class="small muted" style="margin:0 6px 8px">{{ s.hits | length }} results across {{ 'one space' if s.filters else 'every space you can read' }}</div>{% for h in s.hits %}<a href="/spaces/{{ h.space }}/read/{{ h.doc }}" class="paper" style="display:block;padding:18px 24px;margin-bottom:10px"><div class="row"><b style="font-size:16px" class="sp">{{ h.title }}</b><span class="pill">{{ h.kind }}</span></div><div class="small muted">{{ h.section }}</div><p style="margin:8px 0 0;font:15px/1.6 var(--read)">{{ h.pre }}<span class="hl">{{ h.hit }}</span>{{ h.post }}</p></a>{% end %}
{% else %}<div class="paper" style="text-align:center;padding:56px"><h2 style="font:600 28px var(--display)">Nothing matches “{{ s.query }}”</h2><p class="muted">Try fewer words, check another edition, or search every space.</p><div class="row" style="justify-content:center"><a class="pill" href="/search/results">queue depth</a><a class="pill" href="/spaces/halyard/read/concepts">Concepts</a><a class="pill" href="/spaces/halyard/read/config">Configuration reference</a></div></div>{% end %}
<div class="row small" style="justify-content:center;margin-top:14px"><a class="pill {{ 'vio' if state == 'results' else '' }}" href="/search/results">Results</a><a class="pill {{ 'vio' if state == 'filtered' else '' }}" href="/search/filtered">Filtered</a><a class="pill {{ 'vio' if state == 'empty' else '' }}" href="/search/empty">Empty</a></div>"""
write_page(
    "search/{state}",
    "Search · Furatena",
    SRCH,
    data=[("s", "Search", "search.json", SEARCH, ["state"])],
    inputs=["state"],
    types=SRTYPES,
)

# ---------- settings
PANELS = [
    ("workspace", "Workspace", False, "grid"),
    ("account", "Account", False, "user"),
    ("theme", "Theme", False, "palette"),
    ("agents", "Agents and API", False, "bot"),
    ("sso", "Single sign-on", True, "shield"),
    ("roles", "Roles", True, "key"),
    ("audit", "Audit log", True, "scroll"),
    ("billing", "Billing", True, "card"),
]


def F(label, ctrl):
    return '<label class="col small" style="gap:4px;margin-bottom:14px"><b>%s</b>%s</label>' % (
        label,
        ctrl,
    )


def inp(v):
    return '<input class="field" value="%s">' % E(v)


BODY = {
    "workspace": F("Workspace name", inp("Halyard"))
    + F("Docs domain", inp("docs.halyard.dev"))
    + F(
        "Default edition",
        '<select class="field"><option>v3 (latest)</option><option>v2 (maintained)</option></select>',
    )
    + F(
        "Federated mounts",
        '<div class="small muted">api.halyard.dev/docs · handbook.halyard.internal · partner docs (read-only)</div>',
    )
    + F(
        "Browser runtime",
        '<select class="field"><option>htmx 2 (default)</option><option>htmx 4 candidate</option></select>',
    ),
    "account": F("Name", inp("Maya Chen"))
    + F("Email", inp("maya@halyard.dev"))
    + F(
        "Notify me about",
        '<div class="col"><label class="row"><input type="checkbox" checked>Comments and suggestions on my pages</label><label class="row"><input type="checkbox" checked>Publish failures</label><label class="row"><input type="checkbox">Weekly agent-readiness digest</label></div>',
    ),
    "theme": '<div class="row" style="gap:16px;margin-bottom:16px">'
    + "".join(
        '<div class="col" style="align-items:center;gap:6px"><div class="sw" style="background:%s"></div><span class="small">%s</span></div>'
        % (bg, n)
        for bg, n in [
            ("var(--opal)", "Opal"),
            ("#f7f5ef", "Paper"),
            ("#16141f", "Midnight"),
            ("linear-gradient(135deg,#d2efff,#fff)", "Harbor"),
        ]
    )
    + "</div>"
    + F(
        "Presentation pack",
        '<select class="field"><option>furatena/opal-docs 1.2</option><option>furatena/classic</option><option>custom: halyard-brand</option></select>',
    )
    + F(
        "Effects",
        '<div class="col"><label class="row"><input type="checkbox" checked>Glass on chrome</label><label class="row"><input type="checkbox">Glass behind reading text</label><label class="row"><input type="checkbox" checked>Light perspective on cards</label></div>',
    )
    + F(
        "Reading font",
        '<select class="field"><option>Charter</option><option>Inter</option><option>Source Serif</option></select>',
    ),
    "agents": F(
        "Agent catalog",
        '<div class="small">docs.halyard.dev/catalog.json · llms.txt · updated on every publish</div>',
    )
    + F("MCP server", inp("https://docs.halyard.dev/mcp"))
    + F(
        "API tokens",
        '<table class="t"><tr><th>Name</th><th>Scope</th><th>Last used</th></tr><tr><td>ci-publish</td><td>publish</td><td>12 min ago</td></tr><tr><td>support-bot</td><td>read, search</td><td>1 hour ago</td></tr></table>',
    ),
    "sso": F(
        "Identity provider",
        '<select class="field"><option>Okta (SAML)</option><option>Google Workspace (OIDC)</option><option>Microsoft Entra ID</option></select>',
    )
    + F("SSO URL", inp("https://halyard.okta.com/app/furatena/sso/saml"))
    + F(
        "Enforce SSO for",
        '<div class="col"><label class="row"><input type="checkbox" checked>All editors</label><label class="row"><input type="checkbox" checked>Internal and private pages</label></div>',
    )
    + F(
        "Group sync",
        '<div class="small muted">4 groups mapped to teams · last sync 6 min ago</div>',
    ),
    "roles": '<table class="t"><tr><th>Permission</th><th>Anonymous</th><th>Reader</th><th>Contributor</th><th>Publisher</th><th>Admin</th></tr>'
    + "".join(
        "<tr><td>%s</td>%s</tr>"
        % (p, "".join("<td>%s</td>" % ("●" if i >= lvl else "") for i in range(5)))
        for p, lvl in [
            ("read", 0),
            ("search", 0),
            ("retrieve", 0),
            ("export", 0),
            ("author", 2),
            ("publish", 3),
            ("configure", 4),
            ("administer", 4),
        ]
    )
    + '</table><p class="small muted">Anonymous sees public pages only. Mount and page policies can lower a role for one space or page.</p>',
    "audit": '<table class="t"><tr><th>When</th><th>Who</th><th>Action</th><th>Target</th></tr>'
    + "".join(
        "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % r
        for r in [
            ("15:02", "Maya Chen", "publish", "halyard / deploy"),
            ("14:51", "Dev Patel", "preview.create", "halyard / migrate-v3"),
            ("14:40", "Sam Rivera", "publish.failed", "halyard / config"),
            ("13:12", "Okta SCIM", "team.sync", "Support"),
            ("11:03", "Maya Chen", "role.change", "Priya Nair → Reader"),
            ("09:30", "ci-publish", "token.use", "api / *"),
        ]
    )
    + "</table>",
    "billing": F(
        "Plan",
        '<div class="row"><span class="pill team">Team</span><span>9 editors · $108 per month</span></div>',
    )
    + F(
        "Usage this month",
        '<div class="small">1.2M page views · 84k agent catalog reads · 212 publish runs</div>',
    )
    + F("Invoices", '<div class="small muted">Dec 1 · Nov 1 · Oct 1</div>'),
}
PDATA = {k: dict(slug=k, title=t, team=team, body="") for k, t, team, _ in PANELS}
SET = (
    '<div class="twol" style="grid-template-columns:240px 1fr"><aside class="pane glass opal"><div class="tiny" style="margin-bottom:6px">Settings</div><nav class="tree">'
    + "".join(
        "<a href=\"/settings/%s\" class=\"{{ 'on' if panel == '%s' else '' }}\">%s%s</a>"
        % (k, k, t, ' <span class="pill team" style="float:right">Team</span>' if team else "")
        for k, t, team, _ in PANELS
    )
    + """</nav></aside><section class="paper" style="padding:32px 40px"><div class="row" style="margin-bottom:18px"><h1 class="sp" style="font:600 30px var(--display);margin:0">{{ p.title }}</h1>{% if p.team %}<span class="pill team">Hosted Team feature</span>{% end %}</div>"""
    + "".join("{%% if panel == '%s' %%}%s{%% end %%}" % (k, v) for k, v in BODY.items())
    + "</section></div>"
)
write_page(
    "settings/{panel}",
    "Settings · Furatena",
    SET,
    data=[("p", "Panel", "panels.json", PDATA, ["panel"])],
    inputs=["panel"],
    types='[types.Panel]\nslug = "str"\ntitle = "str"\nteam = "bool"\nbody = "str"\n',
)

# ---------- onboarding
STEPS = [
    (
        "welcome",
        "Welcome to Furatena",
        "Let's turn your markdown into a live docs site. It takes about three minutes.",
    ),
    (
        "connect",
        "Connect your content",
        "Point Furatena at a GitHub repo folder, upload markdown, or start from the friendly content pack.",
    ),
    (
        "structure",
        "Check the structure",
        "We found 42 pages in 5 sections. Furatena will build navigation from your folders.",
    ),
    (
        "theme",
        "Pick a look",
        "Opal docs keeps reading calm and puts glass on the chrome. You can change it any time.",
    ),
    (
        "invite",
        "Invite your team",
        "Contributors edit and suggest. Publishers approve what goes public.",
    ),
    (
        "done",
        "Your site is live",
        "docs.halyard.dev is serving. Agents can read it at /catalog.json.",
    ),
]
OB = {
    k: dict(
        slug=k,
        title=t,
        body=b,
        n=i + 1,
        next=STEPS[i + 1][0] if i + 1 < len(STEPS) else None,
        prev=STEPS[i - 1][0] if i else None,
    )
    for i, (k, t, b) in enumerate(STEPS)
}
EXTRA = {
    "connect": '<div class="cards" style="grid-template-columns:repeat(3,1fr)">'
    + card("GitHub", "lbliii/halyard-docs · /docs")
    + card("Upload", "Drop a folder of .md files")
    + card("Content pack", "A starter IA for products")
    + "</div>",
    "structure": '<div class="paper" style="padding:18px 24px;text-align:left"><div class="tree"><div class="tiny sec">Get started</div><a>Quickstart</a><a>Concepts</a><div class="tiny sec">Guides</div><a>Deploy consumers</a><a>Migrate from v2</a><div class="tiny sec">Reference</div><a>Configuration</a><a>CLI</a></div></div>',
    "theme": '<div class="row" style="justify-content:center;gap:16px"><div class="sw" style="background:var(--opal);width:64px;height:64px"></div><div class="sw" style="background:#f7f5ef;width:64px;height:64px"></div><div class="sw" style="background:#16141f;width:64px;height:64px"></div></div>',
    "invite": '<div class="row"><input class="field" placeholder="dev@halyard.dev, sam@halyard.dev" aria-label="Emails"><select class="field"><option>Contributor</option><option>Publisher</option></select></div>',
    "done": '<div class="row" style="justify-content:center"><a class="ib pri" style="width:48px;height:48px" href="/home" title="Go to workspace" aria-label="Go to workspace">[[i:home]]</a><a class="ib" style="width:48px;height:48px" href="/spaces/halyard" title="Open the space" aria-label="Open the space">[[i:grid]]</a></div>',
}
ONB = (
    """<div class="glass opal sheen tilt" style="max-width:720px;margin:30px auto;padding:40px 44px;text-align:center"><div class="row" style="justify-content:center;gap:8px;margin-bottom:20px">{% for i in range(1, 7) %}<span class="dot {{ 'ok' if i <= o.n else '' }}" style="width:10px;height:10px"></span>{% end %}</div><div class="tiny">Step {{ o.n }} of 6</div><h1 style="font:600 40px/1.1 var(--display);margin:10px 0">{{ o.title }}</h1><p class="lede" style="font-size:17px">{{ o.body }}</p><div style="margin:22px 0">"""
    + "".join("{%% if step == '%s' %%}%s{%% end %%}" % (k, v) for k, v in EXTRA.items())
    + """</div><div class="row" style="justify-content:center">{% if o.prev %}<a class="ib" href="/onboarding/{{ o.prev }}" title="Back" aria-label="Back">[[i:left]]</a>{% end %}{% if o.next %}<a class="ib pri" style="width:48px;height:48px" href="/onboarding/{{ o.next }}" title="Continue" aria-label="Continue">[[i:right]]</a>{% end %}</div></div>"""
)
write_page(
    "onboarding/{step}",
    "Get started · Furatena",
    ONB,
    data=[("o", "Step", "steps.json", OB, ["step"])],
    inputs=["step"],
    types='[types.Step]\nslug = "str"\ntitle = "str"\nbody = "str"\nn = "int"\nnext = "str?"\nprev = "str?"\n',
)

# ---------- 404
NF = """<div class="glass opal sheen" style="max-width:640px;margin:50px auto;padding:48px;text-align:center"><div style="font:600 96px/1 var(--display);background:var(--rim);-webkit-background-clip:text;background-clip:text;color:transparent">404</div><h1 style="font:600 30px var(--display)">This page drifted away</h1><p class="muted">It may have moved to another edition or been archived. Search, or jump to a space.</p><form action="/search/results" method="get" role="search"><input class="field" name="q" placeholder="Search every space" aria-label="Search"></form><div class="row" style="justify-content:center;margin-top:16px"><a class="pill" href="/spaces/halyard">Halyard Platform</a><a class="pill" href="/spaces/api">Halyard API</a><a class="pill" href="/home">Home</a></div></div>"""
write_page("not-found", "Not found · Furatena", NF)

# ---------- prototype map
SURF = (
    [
        ("Landing", "/"),
        ("Onboarding", "/onboarding/welcome"),
        ("Workspace home", "/home"),
        ("Space overview", "/spaces/halyard"),
        ("Read: guide", "/spaces/halyard/read/deploy"),
        ("Read: tutorial", "/spaces/halyard/read/quickstart"),
        ("Read: reference", "/spaces/halyard/read/config"),
        ("Read: outline collapsed", "/spaces/halyard/focus/deploy"),
        ("Edit: rich", "/spaces/halyard/edit/deploy/rich"),
        ("Edit: split", "/spaces/halyard/edit/deploy/split"),
        ("Edit: source", "/spaces/halyard/edit/deploy/source"),
        ("Edit: saving", "/spaces/halyard/edit/deploy/saving"),
        ("Edit: conflict", "/spaces/halyard/edit/deploy/conflict"),
        ("New page (empty)", "/spaces/halyard/new"),
        ("Comments: open", "/spaces/halyard/comments/deploy/open"),
        ("Comments: resolved", "/spaces/halyard/comments/deploy/resolved"),
        ("Suggestions", "/spaces/halyard/comments/deploy/suggestions"),
        ("History and diff", "/spaces/halyard/history/deploy/r5"),
        ("Share: people", "/spaces/halyard/share/deploy/people"),
        ("Share: link", "/spaces/halyard/share/deploy/link"),
        ("Share: teams", "/spaces/halyard/share/deploy/teams"),
        ("Publish: live", "/spaces/halyard/publish/run-418"),
        ("Publish: building preview", "/spaces/halyard/publish/run-419"),
        ("Publish: failed", "/spaces/halyard/publish/run-417"),
        ("Changelog", "/spaces/halyard/changelog"),
        ("API reference", "/spaces/api/api/create-queue"),
        ("Search: results", "/search/results"),
        ("Search: filtered", "/search/filtered"),
        ("Search: empty", "/search/empty"),
    ]
    + [("Settings: " + t, "/settings/" + k) for k, t, _, _ in PANELS]
    + [("Internal space", "/spaces/handbook/read/oncall"), ("404", "/not-found")]
)
MAP = (
    '<div class="paper"><div class="prose" style="max-width:none"><h1>Prototype map</h1><p class="muted">Every surface in this Furatena prototype. Each state is its own route, so an agent can open any one directly.</p></div><div class="cards" style="margin-top:18px">'
    + "".join(
        '<a class="glass card" href="%s"><div class="tiny">%s</div><div class="small muted" style="font-family:var(--mono);margin-top:4px">%s</div></a>'
        % (h, E(t), h)
        for t, h in SURF
    )
    + "</div></div>"
)
write_page("map", "Prototype map · Furatena", MAP)
