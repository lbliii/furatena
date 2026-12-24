#!/usr/bin/env python3
"""Deterministic Admin/operator and Agent consumer checks for verify-furatena.

Runs the CLI checks and probes a live fura serve instance (and optionally a
static export served over HTTP), then writes summary.json and SUMMARY.md
under the evidence directory. Exit status is 0 only when every gate check passes.

Usage (from the repo root, after starting the servers described in the skills):

    PYTHON_GIL=0 .venv/bin/python scripts/verify/persona_checks.py \
        --persona all --live-url http://127.0.0.1:8775 \
        --static-url http://127.0.0.1:8776 --run-suites \
        --output .verify-artifacts/personas/<run-id>

The script never starts or stops servers; the caller owns their lifecycle.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FURA = ROOT / ".venv" / "bin" / "fura"
LINK = re.compile(r"\[[^\]\n]*\]\(([^)\s]+)\)")
FENCE = re.compile(r"^(?:```|~~~)")
RETRIEVE_ID = "furatena:latest:docs/get-started/installation"
PAGE_MD = "/docs/get-started/installation.md"


@dataclass
class Result:
    persona: str
    check: str
    status: str  # pass | fail | skip
    detail: str
    evidence: list[str] = field(default_factory=list)


class Runner:
    def __init__(self, out: Path) -> None:
        self.out = out
        self.results: list[Result] = []
        out.mkdir(parents=True, exist_ok=True)

    def record(
        self, persona: str, check: str, ok: bool | None, detail: str, *evidence: str
    ) -> None:
        status = "skip" if ok is None else ("pass" if ok else "fail")
        self.results.append(Result(persona, check, status, detail, list(evidence)))
        print(f"[{status.upper():4}] {persona}: {check} - {detail}", flush=True)

    def save(self, name: str, data: bytes | str) -> str:
        path = self.out / name
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)

    def cli(self, name: str, args: list[str], timeout: int = 1800) -> tuple[int, str, str]:
        env = clean_env()
        started = time.monotonic()
        proc = subprocess.run(
            args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=timeout, check=False
        )
        log = self.save(
            name,
            f"$ {' '.join(args)}\n{proc.stdout}\n{proc.stderr}\nexit={proc.returncode} "
            f"({time.monotonic() - started:.1f}s)\n",
        )
        return proc.returncode, proc.stdout, log


MANAGED_ENV_PREFIXES = (
    "FURA_CONTENT_",
    "FURA_PLATFORM_ROOT",
    "FURA_RUNTIME_STATE_ROOT",
    "FURA_OUTPUT_ROOT",
    "FURA_FROZEN",
)


def clean_env() -> dict[str, str]:
    """Drop managed-content deployment variables so checks exercise the local author app."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(MANAGED_ENV_PREFIXES)}
    env["PYTHON_GIL"] = "0"
    return env


def fetch(url: str) -> tuple[int, str, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=180) as resp:
            return resp.status, resp.headers.get("content-type", ""), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("content-type", ""), exc.read()
    except (urllib.error.URLError, OSError) as exc:
        return 0, "", str(exc).encode()


def slug(path: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", path.strip("/")) or "root"


def probe_json(
    run: Runner, persona: str, label: str, base: str, path: str, keys: tuple[str, ...] = ()
) -> None:
    code, ctype, body = fetch(base + path)
    ev = run.save(f"{label}_{slug(path)}.body", body)
    ok = code == 200
    detail = f"HTTP {code} {ctype}, {len(body)} bytes"
    if ok:
        try:
            data = json.loads(body)
            missing = [k for k in keys if not (isinstance(data, dict) and k in data)]
            if missing:
                ok, detail = False, detail + f"; missing keys {missing}"
            else:
                detail += "; valid JSON"
        except ValueError as exc:
            ok, detail = False, detail + f"; invalid JSON ({exc})"
    run.record(persona, f"{label} GET {path}", ok, detail, ev)


def probe_text(
    run: Runner, persona: str, label: str, base: str, path: str, *, markdown: bool = False
) -> None:
    code, ctype, body = fetch(base + path)
    ev = run.save(f"{label}_{slug(path)}.body", body)
    ok = code == 200 and bool(body.strip())
    detail = f"HTTP {code} {ctype}, {len(body)} bytes"
    if ok and markdown:
        text = body.decode("utf-8", "replace").lstrip()
        leaks = [m for m in ("<!doctype", "<html", "<body", "<nav") if m in text[:2000].lower()]
        if leaks or not text.startswith("#"):
            ok = False
            detail += f"; not clean Markdown (starts {text[:20]!r}, chrome markers {leaks})"
        else:
            detail += "; clean Markdown"
    run.record(persona, f"{label} GET {path}", ok, detail, ev)


def strip_fences(text: str) -> str:
    kept, inside = [], False
    for line in text.splitlines():
        if FENCE.match(line.strip()):
            inside = not inside
            continue
        if not inside:
            kept.append(line)
    return "\n".join(kept)


def link_integrity(run: Runner, persona: str, label: str, base: str) -> None:
    links: set[str] = set()
    # /llms-full.txt is the whole corpus, including code samples and lint examples
    # that intentionally show links to starter or missing pages, so it is not scanned.
    sources = ["/llms.txt"]
    index = fetch(base + "/llms.txt")[2].decode("utf-8", "replace")
    sources += [p for p in LINK.findall(index) if p.startswith("/llms/")]
    for src in sources:
        text = fetch(base + src)[2].decode("utf-8", "replace")
        # Links inside fenced code blocks are documentation examples, not navigation.
        links |= set(LINK.findall(strip_fences(text)))
    code, _, body = fetch(base + "/tools.json")
    if code == 200:
        tools = json.loads(body)
        links |= {
            urllib.parse.urlparse(v).path
            for k, v in tools.items()
            if k.endswith("_url") and isinstance(v, str)
        }
    internal = set()
    for link in links:
        if link.startswith(base):
            link = link[len(base) :] or "/"
        if link.startswith("/"):
            internal.add(link.split("#", 1)[0])
    bad = [(p, c) for p in sorted(internal) for c in [fetch(base + p)[0]] if c != 200]
    ev = run.save(
        f"{label}_link-integrity.txt",
        f"{label}: {len(internal)} internal links from {sources} + tools.json *_url\n"
        + "".join(f"FAIL {p} -> {c}\n" for p, c in bad),
    )
    md = sum(p.endswith(".md") for p in internal)
    run.record(
        persona,
        f"{label} llms/tools link integrity",
        not bad and len(internal) > 0,
        f"{len(internal)} internal links ({md} .md), {len(bad)} failures"
        + (f": {bad[:5]}" if bad else ""),
        ev,
    )


def mcp_stdio(run: Runner) -> None:
    env = clean_env()
    proc = subprocess.Popen(
        [str(FURA), "--app-root", "app", "mcp"],
        cwd=ROOT,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    log: list[dict] = []

    def rpc(msg: dict) -> dict | None:
        assert proc.stdin and proc.stdout
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        line = proc.stdout.readline()
        return json.loads(line) if line else None

    problems: list[str] = []
    detail = ""
    try:
        init = rpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "verify-furatena", "version": "0"},
                },
            }
        )
        log.append({"initialize": init})
        assert proc.stdin
        proc.stdin.write(
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
        )
        proc.stdin.flush()
        tools = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        log.append({"tools/list": tools})
        resources = rpc({"jsonrpc": "2.0", "id": 3, "method": "resources/list"})
        log.append({"resources/list": resources})
        names = [t["name"] for t in (tools or {}).get("result", {}).get("tools", [])]
        for required in ("semantic_search", "retrieve_node"):
            if required not in names:
                problems.append(f"missing tool {required}")
        if "semantic_search" in names:
            call = rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "semantic_search", "arguments": {"query": "quickstart"}},
                }
            )
            log.append({"tools/call semantic_search": call})
            result = (call or {}).get("result", {})
            text = " ".join(c.get("text", "") for c in result.get("content", []))
            if result.get("isError") or "quickstart" not in text.lower():
                problems.append("semantic_search returned no quickstart hit")
        read = rpc(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "resources/read",
                "params": {"uri": "fura://catalog/nodes"},
            }
        )
        log.append({"resources/read fura://catalog/nodes": read})
        if not (read or {}).get("result", {}).get("contents"):
            problems.append("resources/read fura://catalog/nodes returned nothing")
        if not init or "result" not in init:
            problems.append("initialize failed")
        server = (init or {}).get("result", {}).get("serverInfo", {})
        resource_count = len((resources or {}).get("result", {}).get("resources", []))
        detail = (
            f"server {server.get('name')} {server.get('version')}, "
            f"{len(names)} tools, {resource_count} resources"
        )
    except Exception as exc:  # report any protocol failure as a failed check
        problems.append(f"{type(exc).__name__}: {exc}")
    finally:
        if proc.stdin:
            proc.stdin.close()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=10)
    ev = run.save("mcp-stdio.json", json.dumps(log, indent=1))
    run.record(
        "agent",
        "MCP stdio session (initialize, tools, semantic_search, resources)",
        not problems,
        detail + (f"; {problems}" if problems else ""),
        ev,
    )


def post_json(url: str, payload: bytes) -> tuple[int, bytes]:
    req = urllib.request.Request(
        url, data=payload, method="POST", headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def admin(run: Runner, live: str, suites: bool) -> None:
    code, out, log = run.cli("admin-fura-check.txt", [str(FURA), "--app-root", "app", "check"])
    summary = next((line for line in out.splitlines() if line.startswith("check completed")), "")
    run.record("admin", "fura --app-root app check", code == 0, f"exit {code}; {summary}", log)

    for path in (
        "/healthz",
        "/readyz",
        "/deployment-profiles.json",
        "/catalog/operational-status.json",
        "/catalog/source-health.json",
    ):
        probe_json(run, "admin", "live", live, path)

    code, _, body = fetch(live + "/_fura/content/status")
    ev = run.save("live__fura_content_status.body", body)
    run.record(
        "admin",
        "live GET /_fura/content/status (unmanaged local serve)",
        code == 404,
        f"HTTP {code}; expected 404 because only managed-content deployments expose it",
        ev,
    )

    code, ctype, body = fetch(live + "/docs/_author/settings")
    ev = run.save("live_docs__author_settings.body", body)
    run.record(
        "admin",
        "live GET /docs/_author/settings (loopback admin)",
        code == 200 and b"<title>Site settings" in body,
        f"HTTP {code} {ctype}",
        ev,
    )
    pcode, pbody = post_json(live + "/docs/_author/settings", b'{"action": "read"}')
    ev = run.save("settings-post-no-csrf.body", pbody)
    run.record(
        "admin",
        "live POST /docs/_author/settings without CSRF token is refused",
        pcode == 403,
        f"HTTP {pcode} {pbody[:120].decode('utf-8', 'replace')}",
        ev,
    )

    code, _, log = run.cli(
        "admin-template-spec.txt", [sys.executable, "scripts/verify_template_spec.py"]
    )
    run.record(
        "admin",
        "scripts/verify_template_spec.py (Railway template)",
        code == 0,
        f"exit {code}",
        log,
    )

    if suites:
        code, _, log = run.cli("admin-ci-public-safety.txt", ["make", "ci-public-safety"])
        run.record("admin", "make ci-public-safety", code == 0, f"exit {code}", log)
        code, _, log = run.cli(
            "admin-settings-rbac-tests.txt",
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "tests/test_site_settings.py",
            ],
        )
        run.record(
            "admin",
            "settings session/RBAC boundary tests (tests/test_site_settings.py)",
            code == 0,
            f"exit {code}",
            log,
        )
    else:
        run.record("admin", "make ci-public-safety", None, "not run (pass --run-suites)")
    run.record(
        "admin",
        "scripts/verify-unprivileged-image.sh (container, non-root)",
        None,
        "unproven unless a Docker daemon and a published IMAGE@sha256 digest are available",
    )


def agent(run: Runner, live: str, static: str | None, suites: bool) -> None:
    code, out, log = run.cli(
        "agent-check-agent-only.json",
        [str(FURA), "--app-root", "app", "check", "--agent-only", "--json"],
    )
    try:
        data = json.loads(out)
        errors = data.get("data", {}).get("agent_error_count")
        ok = code == 0 and data.get("ok") is True and errors == 0
        detail = f"exit {code}; ok={data.get('ok')}; agent_error_count={errors}"
    except ValueError:
        ok, detail = False, f"exit {code}; output is not JSON"
    run.record("agent", "fura check --agent-only --json", ok, detail, log)

    code, out, log = run.cli(
        "agent-evals.json",
        [
            str(FURA),
            "--app-root",
            "app",
            "evals",
            "--category",
            "prose_docs",
            "--no-autodoc",
            "--json",
        ],
    )
    try:
        data = json.loads(out).get("data", {})
        cases, fails = data.get("case_count", 0), data.get("fail_count", 0)
        ok = code == 0 and cases > 0 and fails == 0
        detail = (
            f"exit {code}; case_count={cases}; pass_count={data.get('pass_count')}; "
            f"fail_count={fails}"
        )
    except ValueError:
        ok, detail = False, f"exit {code}; output is not JSON"
    run.record("agent", "fura evals --category prose_docs --no-autodoc --json", ok, detail, log)

    targets = [("live", live)] + ([("static", static)] if static else [])
    for label, base in targets:
        assert base
        for path in ("/llms.txt", "/llms-full.txt", "/llms/furatena.txt", "/llms/shared.txt"):
            probe_text(run, "agent", label, base, path)
        for path in ("/index.md", "/docs.md", PAGE_MD):
            probe_text(run, "agent", label, base, path, markdown=True)
        for path, keys in (
            ("/routes.json", ("routes",)),
            ("/catalog.json", ("pages",)),
            ("/tools.json", ("tools",)),
            ("/structure.json", ()),
            ("/surface.json", ()),
            ("/search.json", ("entries",)),
            ("/semantic.json", ()),
            ("/reference-data/openapi.json", ("openapi", "paths")),
        ):
            probe_json(run, "agent", label, base, path, keys)
        link_integrity(run, "agent", label, base)

    probe_json(
        run, "agent", "live", live, f"/catalog/retrieve?id={RETRIEVE_ID}", ("node_id", "chunks")
    )
    code, _, body = fetch(live + "/search/semantic?q=quickstart")
    ev = run.save("live_search_semantic.body", body)
    try:
        hits = json.loads(body).get("count", 0)
    except ValueError:
        hits = 0
    run.record(
        "agent",
        "live GET /search/semantic?q=quickstart",
        code == 200 and hits > 0,
        f"HTTP {code}; count={hits}",
        ev,
    )
    if static:
        for path in (f"/catalog/retrieve?id={RETRIEVE_ID}", "/search/semantic?q=quickstart"):
            code, _, _ = fetch(static + path)
            run.record(
                "agent",
                f"static GET {path} is live-only",
                None,
                f"HTTP {code}; query endpoints exist only on a live server; "
                "the static export ships files",
            )

    mcp_stdio(run)
    if suites:
        code, _, log = run.cli("agent-ci-agent.txt", ["make", "ci-agent"])
        run.record("agent", "make ci-agent", code == 0, f"exit {code}", log)
    else:
        run.record("agent", "make ci-agent", None, "not run (pass --run-suites)")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--persona", choices=("admin", "agent", "all"), default="all")
    parser.add_argument("--live-url", default="http://127.0.0.1:8775")
    parser.add_argument(
        "--static-url", default=None, help="static export served over HTTP (optional)"
    )
    parser.add_argument(
        "--run-suites",
        action="store_true",
        help="also run make ci-public-safety, ci-agent, and the settings tests",
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    live = args.live_url.rstrip("/")
    ports = [urllib.parse.urlparse(live).port]
    if args.static_url:
        ports.append(urllib.parse.urlparse(args.static_url).port)
    if 8140 in ports:
        parser.error("port 8140 is the owner's live preview; use 8775, 8776, or 8786")
    code, _, _ = fetch(live + "/healthz")
    if code != 200:
        parser.error(f"{live}/healthz returned HTTP {code}; start the live server first")

    out = args.output if args.output.is_absolute() else ROOT / args.output
    run = Runner(out)
    if args.persona in ("admin", "all"):
        admin(run, live, args.run_suites)
    if args.persona in ("agent", "all"):
        agent(run, live, args.static_url.rstrip("/") if args.static_url else None, args.run_suites)

    head = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()
    counts = {s: sum(r.status == s for r in run.results) for s in ("pass", "fail", "skip")}
    (out / "summary.json").write_text(
        json.dumps(
            {
                "commit": head,
                "live_url": live,
                "static_url": args.static_url,
                "counts": counts,
                "results": [asdict(r) for r in run.results],
            },
            indent=1,
        )
        + "\n"
    )
    lines = [
        f"# Persona checks at {head}",
        "",
        f"live: {live}  static: {args.static_url}",
        "",
        "| Persona | Check | Status | Detail |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {r.persona} | {r.check} | {r.status} | {r.detail.replace('|', '/')} |"
        for r in run.results
    ]
    lines += ["", f"pass={counts['pass']} fail={counts['fail']} skip={counts['skip']}"]
    (out / "SUMMARY.md").write_text("\n".join(lines) + "\n")
    print(f"pass={counts['pass']} fail={counts['fail']} skip={counts['skip']} -> {out}")
    return 1 if counts["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
