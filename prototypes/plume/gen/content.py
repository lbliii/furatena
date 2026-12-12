# Furatena prototype content: fake company "Halyard" (a hosted message-queue cloud)
SPACES = {
    "halyard": dict(
        name="Halyard Platform",
        tagline="Run durable queues and event streams without running brokers.",
        visibility="Public",
        edition="v3",
        hue="violet",
        first="quickstart",
        first_run="run-418",
        first_op=None,
        mounts=3,
        score=92,
        live=True,
    ),
    "api": dict(
        name="Halyard API",
        tagline="Every endpoint, parameter and error, generated from the OpenAPI spec.",
        visibility="Public",
        edition="2026-10",
        hue="teal",
        first="overview",
        first_run="run-77",
        first_op="create-queue",
        mounts=1,
        score=97,
        live=True,
    ),
    "handbook": dict(
        name="Engineering Handbook",
        tagline="How the Halyard team ships, reviews and runs production.",
        visibility="Internal",
        edition="living",
        hue="gold",
        first="oncall",
        first_run="run-12",
        first_op=None,
        mounts=1,
        score=71,
        live=False,
    ),
}


def B(k, t="", id=None, items=None, lang=None, rows=None):
    return dict(k=k, t=t, id=id, items=items, lang=lang, rows=rows)


DOCS = {"halyard": {}, "api": {}, "handbook": {}}


def doc(space, slug, title, kind, section, summary, status, updated, author, blocks, comments=0):
    DOCS[space][slug] = dict(
        slug=slug,
        title=title,
        kind=kind,
        section=section,
        summary=summary,
        status=status,
        updated=updated,
        author=author,
        blocks=blocks,
        comments=comments,
    )


doc(
    "halyard",
    "quickstart",
    "Quickstart: your first queue",
    "tutorial",
    "Get started",
    "Create a queue, publish a message and consume it in under ten minutes.",
    "Public",
    "2 hours ago",
    "Maya Chen",
    [
        B(
            "p",
            "By the end of this tutorial you will have a running queue, a producer that publishes order events and a consumer that acknowledges them.",
        ),
        B(
            "note",
            "You need a Halyard account and the hal CLI 3.2 or newer. Check your version with hal --version.",
        ),
        B("step", "Install the CLI", id="install"),
        B("code", "brew install halyard/tap/hal\nhal login", lang="shell"),
        B("step", "Create a queue", id="create"),
        B(
            "p",
            "Queues live in a region and keep messages for seven days by default. Name this one orders.",
        ),
        B("code", "hal queues create orders --region us-east-2 --retention 7d", lang="shell"),
        B("step", "Publish a message", id="publish"),
        B("code", 'hal publish orders --body \'{"id": 1042, "total": 38.50}\'', lang="shell"),
        B("step", "Consume and acknowledge", id="consume"),
        B(
            "p",
            "A consumer leases a message for 30 seconds. Acknowledge it before the lease ends or it returns to the queue.",
        ),
        B("code", "hal consume orders --ack", lang="shell"),
        B(
            "warn",
            "Unacknowledged messages are redelivered. Make your handler idempotent before you turn on parallel consumers.",
        ),
        B("step", "Next steps", id="next"),
        B(
            "list",
            "",
            items=[
                "Read Concepts to understand leases and ordering",
                "Follow the Deploy guide to run consumers on your own infrastructure",
                "Browse the Configuration reference for every queue option",
            ],
        ),
    ],
    comments=2,
)
doc(
    "halyard",
    "concepts",
    "Concepts",
    "guide",
    "Get started",
    "Queues, streams, leases and ordering, explained once and linked from everywhere.",
    "Public",
    "yesterday",
    "Dev Patel",
    [
        B(
            "p",
            "Halyard has two kinds of channel. A queue hands each message to one consumer. A stream keeps an ordered log that many consumers read at their own pace.",
        ),
        B("h2", "Queues", id="queues"),
        B(
            "p",
            "Messages in a queue are leased, not removed, when a consumer reads them. The lease is the window in which the consumer must acknowledge.",
        ),
        B("h2", "Streams", id="streams"),
        B(
            "p",
            "A stream is partitioned by key. Messages with the same key always land in the same partition, so their order is kept.",
        ),
        B(
            "note",
            "Pick a key with many distinct values, such as a customer id, so load spreads evenly across partitions.",
        ),
        B("h2", "Delivery guarantees", id="delivery"),
        B(
            "table",
            "",
            rows=[
                ["Channel", "Delivery", "Ordering"],
                ["Queue", "At least once", "None"],
                ["FIFO queue", "Exactly once per group", "Per group"],
                ["Stream", "At least once", "Per partition"],
            ],
        ),
    ],
    comments=0,
)
doc(
    "halyard",
    "deploy",
    "Deploy consumers to production",
    "guide",
    "Guides",
    "Run Halyard consumers on Kubernetes, Railway or bare VMs with safe rollouts and autoscaling.",
    "In review",
    "12 minutes ago",
    "Maya Chen",
    [
        B(
            "p",
            "This guide takes the consumer from the Quickstart and runs it in production. It covers credentials, scaling on queue depth, and rolling out new versions without losing messages.",
        ),
        B("h2", "Before you start", id="before"),
        B(
            "list",
            "",
            items=[
                "A queue with at least one producer",
                "A service account with the consume role",
                "A container image of your consumer",
            ],
        ),
        B("h2", "Store credentials", id="credentials"),
        B(
            "p",
            "Never bake a token into the image. Mount it from your platform's secret store and read it at start-up.",
        ),
        B(
            "code",
            "kubectl create secret generic halyard \\\n  --from-literal=HAL_TOKEN=$HAL_TOKEN",
            lang="shell",
        ),
        B("h2", "Scale on queue depth", id="scale"),
        B(
            "p",
            "Halyard exports the backlog per queue as a metric. Point your autoscaler at it rather than at CPU, which lags behind real demand.",
        ),
        B(
            "code",
            'metrics:\n  - type: External\n    external:\n      metric: { name: halyard_queue_depth }\n      target: { type: AverageValue, averageValue: "500" }',
            lang="yaml",
        ),
        B(
            "note",
            "A target of about 500 messages per consumer keeps latency under a second for typical order events.",
        ),
        B("h3", "Railway", id="railway"),
        B(
            "p",
            "On Railway, set HAL_TOKEN as a service variable and turn on horizontal scaling with the queue-depth template.",
        ),
        B("h2", "Roll out safely", id="rollout"),
        B(
            "p",
            "Drain before you stop. A consumer that receives SIGTERM should stop leasing new messages, finish its current batch and exit.",
        ),
        B(
            "warn",
            "If your grace period is shorter than the lease, in-flight messages will be redelivered to the new version. Set terminationGracePeriodSeconds above the lease length.",
        ),
        B("h2", "Verify", id="verify"),
        B(
            "p",
            "Watch the dead-letter count and consumer lag for ten minutes after each rollout. Both should stay flat.",
        ),
    ],
    comments=5,
)
doc(
    "halyard",
    "config",
    "Configuration reference",
    "reference",
    "Reference",
    "Every queue and stream option, its type, default and limits.",
    "Public",
    "3 days ago",
    "Sam Rivera",
    [
        B(
            "p",
            "Options can be set at creation time with hal queues create or changed later with hal queues update. Changes apply to new messages only.",
        ),
        B("h2", "Queue options", id="queue-options"),
        B(
            "table",
            "",
            rows=[
                ["Option", "Type", "Default", "Notes"],
                ["retention", "duration", "7d", "1h to 14d"],
                ["lease", "duration", "30s", "5s to 12h"],
                ["max_receives", "int", "5", "Then moves to the dead-letter queue"],
                ["fifo", "bool", "false", "Cannot be changed after creation"],
                ["encryption", "string", "managed", "managed or a KMS key ARN"],
            ],
        ),
        B("h2", "Stream options", id="stream-options"),
        B(
            "table",
            "",
            rows=[
                ["Option", "Type", "Default", "Notes"],
                ["partitions", "int", "4", "1 to 256, can only grow"],
                ["retention", "duration", "24h", "Up to 30d on Team plans"],
                ["compaction", "bool", "false", "Keeps the latest message per key"],
            ],
        ),
        B("h2", "Limits", id="limits"),
        B(
            "list",
            "",
            items=[
                "Message size up to 256 KB",
                "Batch size up to 100 messages",
                "10,000 queues per project",
            ],
        ),
    ],
    comments=1,
)
doc(
    "halyard",
    "cli",
    "CLI reference",
    "reference",
    "Reference",
    "Commands and flags for hal, the Halyard command line.",
    "Public",
    "last week",
    "Sam Rivera",
    [
        B(
            "p",
            "hal is a single binary. Every command accepts --json for machine-readable output and --profile to pick a credential set.",
        ),
        B("h2", "hal queues", id="queues"),
        B(
            "table",
            "",
            rows=[
                ["Command", "What it does"],
                ["hal queues create NAME", "Create a queue"],
                ["hal queues update NAME", "Change options"],
                ["hal queues purge NAME", "Delete every message"],
                ["hal queues delete NAME", "Delete the queue"],
            ],
        ),
        B("h2", "hal publish", id="publish"),
        B("code", "hal publish QUEUE --body JSON [--key KEY] [--delay 10s]", lang="shell"),
        B("h2", "hal consume", id="consume"),
        B("code", "hal consume QUEUE [--ack] [--batch 10] [--lease 60s]", lang="shell"),
    ],
    comments=0,
)
doc(
    "halyard",
    "migrate-v3",
    "Migrate from v2 to v3",
    "tutorial",
    "Guides",
    "Move producers and consumers to the v3 protocol with zero downtime.",
    "Draft",
    "5 minutes ago",
    "Dev Patel",
    [
        B(
            "p",
            "Version 3 replaces polling with server push and renames a few options. You can run v2 and v3 clients side by side during the move.",
        ),
        B("step", "Upgrade the SDK", id="sdk"),
        B("code", "pip install 'halyard>=3,<4'", lang="shell"),
        B("step", "Rename options", id="rename"),
        B(
            "table",
            "",
            rows=[["v2", "v3"], ["visibility_timeout", "lease"], ["max_attempts", "max_receives"]],
        ),
        B("step", "Switch consumers to push", id="push"),
        B(
            "p",
            "Replace the polling loop with a subscription. The SDK keeps the connection open and resumes from the last acknowledged message.",
        ),
        B(
            "warn",
            "This page is still a draft. The push section needs a code sample before it can be published.",
        ),
    ],
    comments=3,
)
doc(
    "api",
    "overview",
    "API overview",
    "guide",
    "Introduction",
    "Base URLs, versioning and request conventions for the Halyard REST API.",
    "Public",
    "1 day ago",
    "Ana Ruiz",
    [
        B(
            "p",
            "The API is JSON over HTTPS. Every request is versioned with a date header so your integration never changes underneath you.",
        ),
        B(
            "code",
            "curl https://api.halyard.dev/v1/queues \\\n  -H 'Authorization: Bearer $HAL_TOKEN' \\\n  -H 'Halyard-Version: 2026-10-01'",
            lang="shell",
        ),
        B("h2", "Pagination", id="pagination"),
        B("p", "List endpoints return a next_cursor. Pass it back as cursor until it is null."),
    ],
    comments=0,
)
doc(
    "api",
    "auth",
    "Authentication",
    "guide",
    "Introduction",
    "Tokens, scopes and rotating credentials safely.",
    "Public",
    "4 days ago",
    "Ana Ruiz",
    [
        B("p", "Create a token in Settings, scoped to the smallest set of queues it needs."),
        B("h2", "Scopes", id="scopes"),
        B(
            "table",
            "",
            rows=[
                ["Scope", "Allows"],
                ["queues:read", "List and describe queues"],
                ["messages:write", "Publish"],
                ["messages:read", "Consume and acknowledge"],
            ],
        ),
    ],
    comments=0,
)
doc(
    "api",
    "errors",
    "Errors",
    "reference",
    "Reference",
    "Every error code the API returns and what to do about it.",
    "Public",
    "2 weeks ago",
    "Ana Ruiz",
    [
        B(
            "table",
            "",
            rows=[
                ["Code", "Status", "Meaning"],
                ["queue_not_found", "404", "The queue does not exist in this region"],
                ["lease_expired", "409", "Acknowledged after the lease ended"],
                ["rate_limited", "429", "Back off and retry with jitter"],
            ],
        ),
    ],
    comments=0,
)
doc(
    "handbook",
    "oncall",
    "On-call guide",
    "guide",
    "Operations",
    "What to do when the pager goes off, and how to hand over.",
    "Internal",
    "3 hours ago",
    "Lee Okafor",
    [
        B(
            "p",
            "Each rotation is one week, Monday to Monday. The primary owns pages, the secondary owns follow-ups.",
        ),
        B("h2", "When you are paged", id="paged"),
        B(
            "list",
            "",
            items=[
                "Acknowledge within five minutes",
                "Open an incident channel",
                "Post status every 30 minutes",
            ],
        ),
        B("warn", "Never fail over a region without the incident commander's go-ahead."),
    ],
    comments=1,
)
doc(
    "handbook",
    "release-process",
    "Release process",
    "guide",
    "Shipping",
    "From merged pull request to every region, with the checks in between.",
    "Internal",
    "last month",
    "Lee Okafor",
    [
        B("p", "Releases go out every weekday at 10:00 ET through the deploy train."),
        B("h2", "Freeze windows", id="freeze"),
        B("p", "No releases during the last week of the quarter or on public holidays."),
    ],
    comments=0,
)

ORDER = {
    "halyard": [
        ("Get started", ["quickstart", "concepts"]),
        ("Guides", ["deploy", "migrate-v3"]),
        ("Reference", ["config", "cli"]),
    ],
    "api": [("Introduction", ["overview", "auth"]), ("Reference", ["errors"])],
    "handbook": [("Operations", ["oncall"]), ("Shipping", ["release-process"])],
}

API_OPS = {
    "api": {
        "create-queue": dict(
            method="POST",
            path="/v1/queues",
            title="Create a queue",
            tag="Queues",
            summary="Creates a queue in the region of the token's project.",
            params=[
                ["name", "string", "required", "Lowercase letters, digits and hyphens"],
                ["retention", "duration", "optional", "Default 7d"],
                ["fifo", "boolean", "optional", "Default false"],
            ],
            request='{\n  "name": "orders",\n  "retention": "7d"\n}',
            response='{\n  "id": "q_8f2c",\n  "name": "orders",\n  "region": "us-east-2",\n  "created_at": "2026-12-12T15:02:11Z"\n}',
            status="201",
        ),
        "list-queues": dict(
            method="GET",
            path="/v1/queues",
            title="List queues",
            tag="Queues",
            summary="Returns queues in the project, newest first.",
            params=[
                ["cursor", "string", "optional", "From next_cursor"],
                ["limit", "integer", "optional", "1 to 100, default 20"],
            ],
            request="",
            response='{\n  "data": [{ "id": "q_8f2c", "name": "orders" }],\n  "next_cursor": null\n}',
            status="200",
        ),
        "delete-queue": dict(
            method="DELETE",
            path="/v1/queues/{id}",
            title="Delete a queue",
            tag="Queues",
            summary="Deletes the queue and every message in it. This cannot be undone.",
            params=[["id", "string", "required", "Queue id"]],
            request="",
            response="",
            status="204",
        ),
        "publish": dict(
            method="POST",
            path="/v1/queues/{id}/messages",
            title="Publish messages",
            tag="Messages",
            summary="Publishes up to 100 messages in one call.",
            params=[
                ["id", "string", "required", "Queue id"],
                ["messages", "array", "required", "Each has body and optional key"],
            ],
            request='{\n  "messages": [{ "body": { "id": 1042 } }]\n}',
            response='{\n  "accepted": 1\n}',
            status="202",
        ),
        "consume": dict(
            method="POST",
            path="/v1/queues/{id}/leases",
            title="Lease messages",
            tag="Messages",
            summary="Leases messages for the given duration.",
            params=[
                ["id", "string", "required", "Queue id"],
                ["max", "integer", "optional", "1 to 100"],
                ["lease", "duration", "optional", "Default 30s"],
            ],
            request='{\n  "max": 10\n}',
            response='{\n  "messages": [{ "receipt": "r_19a", "body": { "id": 1042 } }]\n}',
            status="200",
        ),
    }
}

RUNS = {
    "halyard": {
        "run-418": dict(
            id="run-418",
            kind="Production",
            state="Live",
            title="Publish Deploy guide and Concepts edits",
            who="Maya Chen",
            when="12 min ago",
            dur="48s",
            branch="main",
            url="docs.halyard.dev",
            steps=[
                ["Check corpus", "ok", "3.1s"],
                ["Freeze catalog", "ok", "6.4s"],
                ["Export static HTML", "ok", "21.0s"],
                ["Publish agent catalog", "ok", "2.2s"],
                ["Upload and swap", "ok", "9.7s"],
                ["Verify live SLOs", "ok", "5.6s"],
            ],
            notes=["128 pages, 0 broken links", "Agent catalog updated: /catalog.json"],
        ),
        "run-419": dict(
            id="run-419",
            kind="Preview",
            state="Building",
            title="Preview: Migrate from v2 to v3",
            who="Dev Patel",
            when="just now",
            dur="22s so far",
            branch="docs/migrate-v3",
            url="pr-migrate-v3.preview.halyard.dev",
            steps=[
                ["Check corpus", "ok", "2.9s"],
                ["Freeze catalog", "ok", "6.1s"],
                ["Export static HTML", "run", ""],
                ["Publish agent catalog", "wait", ""],
                ["Upload and swap", "wait", ""],
                ["Verify live SLOs", "wait", ""],
            ],
            notes=["Preview is private to reviewers"],
        ),
        "run-417": dict(
            id="run-417",
            kind="Production",
            state="Failed",
            title="Rename visibility_timeout",
            who="Sam Rivera",
            when="2 hours ago",
            dur="11s",
            branch="main",
            url="docs.halyard.dev",
            steps=[
                ["Check corpus", "fail", "4.0s"],
                ["Freeze catalog", "skip", ""],
                ["Export static HTML", "skip", ""],
                ["Publish agent catalog", "skip", ""],
                ["Upload and swap", "skip", ""],
                ["Verify live SLOs", "skip", ""],
            ],
            notes=[
                "config.md line 41: link to /reference/limits matches no page",
                "Live site kept the previous version",
            ],
        ),
    },
    "api": {
        "run-77": dict(
            id="run-77",
            kind="Production",
            state="Live",
            title="Regenerate from OpenAPI 2026-10-01",
            who="Ana Ruiz",
            when="yesterday",
            dur="1m 04s",
            branch="main",
            url="api.halyard.dev/docs",
            steps=[
                ["Check corpus", "ok", "2.0s"],
                ["Freeze catalog", "ok", "8.8s"],
                ["Export static HTML", "ok", "40.2s"],
                ["Publish agent catalog", "ok", "3.1s"],
                ["Upload and swap", "ok", "7.0s"],
                ["Verify live SLOs", "ok", "3.3s"],
            ],
            notes=["42 operations"],
        )
    },
    "handbook": {
        "run-12": dict(
            id="run-12",
            kind="Internal",
            state="Live",
            title="On-call handover checklist",
            who="Lee Okafor",
            when="3 hours ago",
            dur="31s",
            branch="main",
            url="handbook.halyard.internal",
            steps=[
                ["Check corpus", "ok", "1.2s"],
                ["Freeze catalog", "ok", "3.0s"],
                ["Export static HTML", "ok", "14.4s"],
                ["Publish agent catalog", "skip", ""],
                ["Upload and swap", "ok", "6.1s"],
                ["Verify live SLOs", "ok", "4.9s"],
            ],
            notes=["Behind SSO, not in the public index"],
        )
    },
}

CHANGELOG = {
    "halyard": [
        dict(
            ver="3.4.0",
            date="Dec 10, 2026",
            items=[
                ["Added", "Queue-depth autoscaling template for Railway"],
                ["Added", "Exactly-once FIFO groups"],
                ["Fixed", "Leases no longer expire early after a broker failover"],
            ],
        ),
        dict(
            ver="3.3.2",
            date="Nov 21, 2026",
            items=[
                ["Fixed", "hal consume --batch ignored values above 50"],
                ["Changed", "Default retention for streams raised to 24h"],
            ],
        ),
        dict(
            ver="3.3.0",
            date="Nov 2, 2026",
            items=[["Added", "Stream compaction"], ["Deprecated", "visibility_timeout, use lease"]],
        ),
    ],
    "api": [
        dict(
            ver="2026-10-01",
            date="Oct 1, 2026",
            items=[
                ["Added", "Batch publish up to 100 messages"],
                ["Changed", "Errors now include a docs_url field"],
            ],
        )
    ],
    "handbook": [
        dict(
            ver="Week 50",
            date="Dec 7, 2026",
            items=[["Changed", "On-call handover moved to Monday 11:00"]],
        )
    ],
}

PEOPLE = [
    dict(
        name="Maya Chen",
        email="maya@halyard.dev",
        role="Admin",
        initials="MC",
        hue="violet",
        you=True,
    ),
    dict(
        name="Dev Patel",
        email="dev@halyard.dev",
        role="Publisher",
        initials="DP",
        hue="teal",
        you=False,
    ),
    dict(
        name="Sam Rivera",
        email="sam@halyard.dev",
        role="Contributor",
        initials="SR",
        hue="gold",
        you=False,
    ),
    dict(
        name="Ana Ruiz",
        email="ana@halyard.dev",
        role="Contributor",
        initials="AR",
        hue="rose",
        you=False,
    ),
    dict(
        name="Priya Nair",
        email="priya@partner.io",
        role="Reader",
        initials="PN",
        hue="sky",
        you=False,
    ),
]
TEAMS = [
    dict(name="Docs", members=6, role="Publisher"),
    dict(name="Platform engineering", members=14, role="Contributor"),
    dict(name="Support", members=9, role="Reader"),
    dict(name="Everyone at Halyard", members=86, role="Reader"),
]
