"""Consume the latest released upstream stack versions in this downstream repo.

Stdlib only. Needs the repo Python (3.14, PEP 758 except syntax): run it with uv run --no-project python scripts/auto_upgrade.py.

Upstream stack (PyPI name -> GitHub repo): kida-templates, bengal-chirp,
bengal-pounce, milo-cli.

Commands:
  plan   read-only: print what would change (no git writes, no uv lock)
  run    plan, then branch, lock, gate and (only when AUTO_UPGRADE_LIVE=true) push,
         and open/refresh ONE rolling draft PR (label needs-approval) or an issue.

Hard rules this script enforces:
  * never merges, tags, publishes, enables auto-merge, or edits workflows/settings
  * never edits git pins (uv sources / constraint-dependencies); it only reports
    when a released tag now contains a pinned commit ("graduation ready")
  * PyPI is the source of truth; a repository_dispatch payload is only a hint
  * without AUTO_UPGRADE_LIVE=true everything except commit/push/PR/issue still
    runs (lock + gates), so a dry run is an honest rehearsal
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

STACK = {
    "kida-templates": "lbliii/kida",
    "bengal-chirp": "lbliii/chirp",
    "bengal-pounce": "lbliii/pounce",
    "milo-cli": "lbliii/milo-cli",
}
BRANCH = "auto-upgrade/upstream-stack"
BT = chr(96)
LABELS = {
    "needs-approval": ("D93F0B", "Agent-opened; needs Lawrence's explicit approval"),
    "auto-upgrade": ("0E8A16", "Opened by the upstream auto-upgrade workflow"),
    "auto-upgrade:red": ("B60205", "Auto-upgrade gates failed; PR is intentionally red"),
}
FINAL = re.compile(r"^\d+(?:\.\d+)*$")
OPS = re.compile(r"^\s*(===|==|~=|!=|>=|<=|<|>)\s*([0-9][0-9A-Za-z.*+!-]*)\s*$")
REQ = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?P<extras>\[[^\]]*\])?\s*(?P<spec>[^;@]*?)\s*(?P<tail>;.*)?$"
)


def code(s: str) -> str:
    return f"{BT}{s}{BT}"


def fence(s: str) -> str:
    return f"{BT * 3}\n{s}\n{BT * 3}"


# ---------------------------------------------------------------- helpers
def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def vt(v: str) -> list[int]:
    return [int(x) for x in v.split(".")]


def vcmp(a: str, b: str) -> int:
    x, y = vt(a), vt(b)
    n = max(len(x), len(y))
    x += [0] * (n - len(x))
    y += [0] * (n - len(y))
    return (x > y) - (x < y)


def satisfies(ver: str, spec: str) -> bool:
    for part in (p for p in spec.split(",") if p.strip()):
        m = OPS.match(part)
        if not m or not FINAL.match(m.group(2)):
            return False  # wildcard / odd specifier: let a human look
        op, v = m.groups()
        c = vcmp(ver, v)
        if op == "~=":
            up = v.split(".")[:-1] or ["0"]
            up[-1] = str(int(up[-1]) + 1)
            ok = c >= 0 and vcmp(ver, ".".join(up)) < 0
        else:
            ok = {
                "==": c == 0,
                "===": c == 0,
                "!=": c != 0,
                ">=": c >= 0,
                "<=": c <= 0,
                "<": c < 0,
                ">": c > 0,
            }[op]
        if not ok:
            return False
    return True


def bump_spec(spec: str, latest: str) -> str:
    """Rewrite only the comparators that reject the latest release."""
    out = []
    for part in (p.strip() for p in spec.split(",") if p.strip()):
        m = OPS.match(part)
        op, v = m.groups()
        if satisfies(latest, part):
            out.append(part)
        elif op in ("==", "==="):
            out.append(f"{op}{latest}")
        elif op == "<=":
            out.append(f"<={latest}")
        elif op == "<":
            n = len(v.split("."))
            nxt = vt(latest)[:2] + [0]
            nxt[1] += 1  # next minor above the release
            out.append("<" + ".".join(str(x) for x in (nxt + [0] * n)[: max(n, 2)]))
        else:
            out.append(part)
    return ",".join(out)


def run(cmd, *, check=True, env=None, timeout=None):
    p = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
        timeout=timeout,
        check=False,
    )
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} -> {p.returncode}\n{p.stdout}\n{p.stderr}")
    return p


def gh_json(args: list[str], default=None):
    p = run(["gh", *args], check=False)
    if p.returncode != 0:
        return default
    try:
        return json.loads(p.stdout or "null")
    except json.JSONDecodeError:
        return default


def http_json(url: str, timeout: int = 20):
    req = urllib.request.Request(url, headers={"User-Agent": "lbliii-auto-upgrade"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def summary(md: str) -> None:
    print(md)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(md + "\n")


# ---------------------------------------------------------------- inspection
def load_config(path: str) -> dict:
    cfg = {
        "base": "main",
        "sync": "uv sync --locked --group dev",
        "min_release_age_minutes": 60,
        "allow_cap_bump": True,
        "gate_timeout_seconds": 1800,
        "preflight": ["make preflight"],
        "preflight_fallback": [],
        "extra_checks": [],
        "merge_warning": "",
        "env": {},
    }
    p = Path(path)
    if p.exists():
        cfg.update(tomllib.loads(p.read_text()))
    return cfg


def locked_packages(lock: Path) -> dict[str, dict]:
    data = tomllib.loads(lock.read_text())
    out = {}
    for pkg in data.get("package", []):
        src = pkg.get("source", {})
        kind = (
            "registry"
            if "registry" in src
            else "git"
            if "git" in src
            else next(iter(src), "unknown")
        )
        out[norm(pkg["name"])] = {"version": pkg.get("version"), "kind": kind, "source": src}
    return out


def direct_requirements(py: dict) -> list[dict]:
    raw: list[tuple[str, str]] = []
    proj = py.get("project", {})
    raw += [("dependencies", s) for s in proj.get("dependencies", [])]
    for k, v in proj.get("optional-dependencies", {}).items():
        raw += [(f"optional:{k}", s) for s in v]
    for k, v in py.get("dependency-groups", {}).items():
        raw += [(f"group:{k}", s) for s in v if isinstance(s, str)]
    out = []
    for where, s in raw:
        if "@" in s.split(";")[0]:
            continue  # direct URL / git requirement: never rewritten here
        m = REQ.match(s.strip())
        if m and norm(m["name"]) in STACK:
            out.append(
                {
                    "where": where,
                    "raw": s,
                    "name": norm(m["name"]),
                    "extras": m["extras"] or "",
                    "spec": m["spec"].strip(),
                    "tail": m["tail"] or "",
                }
            )
    return out


def latest_release(pypi: str, min_age_min: int):
    data = http_json(f"https://pypi.org/pypi/{pypi}/json")
    now = dt.datetime.now(dt.UTC)
    best = None
    for ver, files in data["releases"].items():
        if not FINAL.match(ver) or not files or all(f.get("yanked") for f in files):
            continue
        first = min(dt.datetime.fromisoformat(f["upload_time_iso_8601"]) for f in files)
        if (now - first).total_seconds() < min_age_min * 60:
            continue
        if best is None or vcmp(ver, best[0]) > 0:
            best = (ver, first.isoformat())
    return best


def wait_for_expected() -> None:
    pkg, ver = os.environ.get("EXPECT_PACKAGE"), os.environ.get("EXPECT_VERSION")
    if not (pkg and ver and norm(pkg) in STACK):
        return
    for _ in range(20):  # up to 10 minutes for PyPI to list the file
        try:
            if ver in http_json(f"https://pypi.org/pypi/{norm(pkg)}/json")["releases"]:
                return
        except OSError, ValueError, KeyError:  # PyPI not ready yet, retry
            pass
        time.sleep(30)


def release_info(repo: str, ver: str) -> dict:
    rel = gh_json(["api", f"repos/{repo}/releases/tags/v{ver}"], default={}) or {}
    body = (rel.get("body") or "").strip()
    return {
        "url": f"https://github.com/{repo}/releases/tag/v{ver}",
        "changelog": f"https://github.com/{repo}/blob/v{ver}/CHANGELOG.md",
        "excerpt": body[:1500] + ("\n..." if len(body) > 1500 else ""),
    }


def build_plan(cfg: dict) -> dict:
    py = tomllib.loads(Path("pyproject.toml").read_text())
    lock = locked_packages(Path("uv.lock"))
    reqs = direct_requirements(py)
    wait_for_expected()
    plan = {"changes": [], "git_pinned": [], "blocked": [], "current": []}
    for pypi, repo in STACK.items():
        cur = lock.get(pypi)
        if not cur:
            continue
        latest = latest_release(pypi, cfg["min_release_age_minutes"])
        if not latest:
            continue
        ver = latest[0]
        base = {
            "name": pypi,
            "repo": repo,
            "from": cur["version"],
            "to": ver,
            "uploaded": latest[1],
        }
        if cur["kind"] != "registry":
            rev = cur["source"].get("git", "").split("rev=")[-1].split("#")[0]
            cmpd = gh_json(["api", f"repos/{repo}/compare/{rev}...v{ver}"], default={}) or {}
            plan["git_pinned"].append(
                {
                    **base,
                    "rev": rev,
                    "tag_contains_pin": cmpd.get("status") in ("ahead", "identical"),
                }
            )
            continue
        if vcmp(cur["version"], ver) >= 0:
            plan["current"].append(base)
            continue
        bad = [r for r in reqs if r["name"] == pypi and not satisfies(ver, r["spec"])]
        if bad and not cfg["allow_cap_bump"]:
            plan["blocked"].append({**base, "specs": [r["spec"] for r in bad]})
            continue
        edits = [
            {
                "old": r["raw"],
                "where": r["where"],
                "new": f"{r['name']}{r['extras']}{bump_spec(r['spec'], ver)}{r['tail']}",
            }
            for r in bad
        ]
        plan["changes"].append(
            {
                **base,
                "kind": "spec+lock" if edits else "lock",
                "edits": edits,
                **release_info(repo, ver),
            }
        )
    key = ";".join(
        f"{c['name']}=={c['to']}" for c in sorted(plan["changes"], key=lambda c: c["name"])
    )
    plan["hash"] = hashlib.sha256(key.encode()).hexdigest()[:12] if key else ""
    plan["has_work"] = bool(plan["changes"])
    return plan


# ---------------------------------------------------------------- gates
def run_gates(cfg: dict) -> dict:
    env = {str(k): str(v) for k, v in cfg["env"].items()}
    res = {"sync": None, "preflight": None, "preflight_cmds": [], "extra": [], "log": ""}
    t = cfg["gate_timeout_seconds"]

    def sh(cmd):
        p = run(["bash", "-lc", cmd], check=False, env=env, timeout=t)
        return p.returncode, p.stdout + p.stderr

    rc, out = sh(cfg["sync"])
    res["sync"] = rc
    res["log"] += f"$ {cfg['sync']}\n{out[-3000:]}\n"
    if rc != 0:
        return res
    has_target = (
        Path("Makefile").exists() and run(["make", "-n", "preflight"], check=False).returncode == 0
    )
    res["preflight_cmds"] = cfg["preflight"] if has_target else cfg["preflight_fallback"]
    res["preflight"] = 0
    for c in res["preflight_cmds"]:
        rc, out = sh(c)
        res["log"] += f"$ {c}\n{out[-4000:]}\n"
        if rc != 0:
            res["preflight"] = rc
            break
    for c in cfg["extra_checks"]:
        rc, out = sh(c)
        res["extra"].append((c, rc))
        res["log"] += f"$ {c}\n{out[-3000:]}\n"
    return res


def is_green(g: dict) -> bool:
    return g["sync"] == 0 and g["preflight"] == 0 and all(rc == 0 for _, rc in g["extra"])


# ---------------------------------------------------------------- PR / issue text
def pr_body(cfg, plan, gates) -> str:
    L = [
        (
            "> Opened by the upstream auto-upgrade workflow. **Draft. Needs Lawrence's explicit approval. "
            "Nothing here merges, tags or publishes.**"
        ),
        "",
        "## Upstream releases consumed",
        "",
        "| Package | From | To | Change | Notes |",
        "|---|---|---|---|---|",
    ]
    for c in plan["changes"]:
        L.append(
            f"| {code(c['name'])} | {c['from']} | **{c['to']}** | {c['kind']} | [release]({c['url']}) / "
            f"[changelog]({c['changelog']}) / [diff](https://github.com/{c['repo']}/compare/v{c['from']}...v{c['to']}) |"
        )
    edits = [e for c in plan["changes"] for e in c["edits"]]
    if edits:
        L += [
            "",
            "### Declared specifier changes (pyproject.toml)",
            "",
            "These cross a pin or upper bound that was set on purpose. Review as a possible breaking change.",
            "",
        ]
        L += [f"- {code(e['old'])} -> {code(e['new'])} ({e['where']})" for e in edits]
    L += ["", "## Gates run by the workflow", ""]
    L.append(f"- install ({code(cfg['sync'])}): {'pass' if gates['sync'] == 0 else 'FAIL'}")
    cmds = " && ".join(gates["preflight_cmds"])
    if gates["sync"] == 0:
        L.append(
            f"- preflight ({code(cmds) if cmds else 'none available yet'}): "
            f"{'FAIL' if gates['preflight'] else ('pass' if cmds else 'skipped')}"
        )
        L += [f"- {code(c)}: {'pass' if rc == 0 else 'FAIL'}" for c, rc in gates["extra"]]
    if not is_green(gates):
        L += [
            "",
            "**This PR is intentionally red.** Last gate output:",
            "",
            fence(gates["log"][-3500:]),
        ]
    L += [
        "",
        "Full CI runs on this PR through the repo's normal pull_request workflows. Review only after it is green.",
        "",
    ]
    if cfg.get("merge_warning"):
        L += [f"> Heads-up: {cfg['merge_warning']}", ""]
    for c in plan["changes"]:
        if c["excerpt"]:
            L += [
                f"<details><summary>{c['name']} {c['to']} release notes</summary>",
                "",
                c["excerpt"],
                "",
                "</details>",
                "",
            ]
    if plan["git_pinned"]:
        L += ["## Git-pinned packages (not touched)", ""]
        L += [
            f"- {code(g['name'])} pinned at {code(g['rev'][:8])}; v{g['to']} "
            f"{'contains' if g['tag_contains_pin'] else 'does not contain'} that commit"
            for g in plan["git_pinned"]
        ]
        L.append("")
    L += [
        (
            f"**Stop the bot:** set repo variable {code('AUTO_UPGRADE_ENABLED')} to {code('false')}, edit the global flag file, "
            f"or run {code('gh workflow disable auto-upgrade.yml')}."
        ),
        f"<!-- auto-upgrade:targets={plan['hash']} -->",
    ]
    return "\n".join(L)


def title(plan) -> str:
    bits = ", ".join(f"{c['name']} {c['from']} -> {c['to']}" for c in plan["changes"])
    crossing = any(c["edits"] for c in plan["changes"])
    return f"chore(deps): consume upstream releases: {bits}" + (
        " [crosses declared pin/cap]" if crossing else ""
    )


def ensure_labels() -> None:
    for name, (color, desc) in LABELS.items():
        run(
            ["gh", "label", "create", name, "--color", color, "--description", desc, "--force"],
            check=False,
        )


def open_issue(kind: str, key: str, heading: str, body: str, live: bool) -> None:
    marker = f"[auto-upgrade:{kind}:{key}]"
    existing = (
        gh_json(
            [
                "issue",
                "list",
                "--label",
                "auto-upgrade",
                "--state",
                "open",
                "--json",
                "number,title",
                "-L",
                "100",
            ],
            default=[],
        )
        or []
    )
    hit = next((i for i in existing if marker in i["title"]), None)
    text = body + f"\n\n<!-- auto-upgrade:{kind}:{key} -->"
    state = (
        f"already open as #{hit['number']}, staying quiet"
        if hit
        else ("opening" if live else "dry run, would open")
    )
    summary(f"issue ({state}): {marker} {heading}" + ("" if hit or live else "\n\n" + text))
    if not live or hit:
        return  # an open issue for this exact key already exists: stay quiet
    ensure_labels()
    run(
        [
            "gh",
            "issue",
            "create",
            "--title",
            f"{marker} {heading}",
            "--body",
            text,
            "--label",
            "needs-approval",
            "--label",
            "auto-upgrade",
        ]
    )


# ---------------------------------------------------------------- apply
def find_blockers(target_pkg: str, target_ver: str, lock: dict[str, dict]) -> list[str]:
    """Which other locked packages declare a requirement that rejects target_ver?"""
    out = []
    for name, info in lock.items():
        if name == target_pkg or info["kind"] != "registry" or not info["version"]:
            continue
        try:
            reqs = (
                http_json(f"https://pypi.org/pypi/{name}/{info['version']}/json")["info"].get(
                    "requires_dist"
                )
                or []
            )
        except OSError, ValueError, KeyError:  # best-effort diagnosis only
            continue
        for r in reqs:
            m = REQ.match(r.split(";")[0].strip())
            if (
                m
                and norm(m["name"]) == target_pkg
                and m["spec"]
                and not satisfies(target_ver, m["spec"])
            ):
                out.append(f"{name} {info['version']} requires {target_pkg}{m['spec']}")
    return out


def apply_changes(plan) -> list[str]:
    py_path = Path("pyproject.toml")
    text = py_path.read_text()
    for c in plan["changes"]:
        for e in c["edits"]:
            for q in ('"', "'"):
                if f"{q}{e['old']}{q}" in text:
                    text = text.replace(f"{q}{e['old']}{q}", f"{q}{e['new']}{q}")
                    break
            else:
                raise RuntimeError(f"could not find requirement {e['old']!r} in pyproject.toml")
    py_path.write_text(text)
    cmd = ["uv", "lock"]
    for c in plan["changes"]:
        cmd += ["--upgrade-package", c["name"]]
    run(cmd)
    lock = locked_packages(Path("uv.lock"))
    short = []
    for c in plan["changes"]:
        got = lock.get(c["name"], {}).get("version")
        if got != c["to"]:
            why = "; ".join(find_blockers(c["name"], c["to"], lock)) or "see uv lock -v"
            short.append(f"{c['name']} stayed at {got} (wanted {c['to']}). Held back by: {why}")
    return short


def cmd_run(cfg: dict, live: bool) -> int:
    plan = build_plan(cfg)
    summary("## auto-upgrade plan\n" + fence(json.dumps(plan, indent=2)[:6000]))
    for g in plan["git_pinned"]:
        if g["tag_contains_pin"]:
            open_issue(
                "graduate",
                f"{g['name']}-{g['to']}",
                f"{g['name']} {g['to']} contains pinned commit {g['rev'][:8]}: drop the git pin",
                f"Released v{g['to']} ([notes](https://github.com/{g['repo']}/releases/tag/v{g['to']})) contains the commit "
                "this repo pins via a git source or constraint. Remove the git pin and re-lock. The bot never edits git pins.",
                live,
            )
    for b in plan["blocked"]:
        open_issue(
            "blocked",
            f"{b['name']}-{b['to']}",
            f"{b['name']} {b['to']} is outside the declared specifier",
            f"Specifiers {b['specs']} reject {b['to']} and allow_cap_bump=false.",
            live,
        )
    if not plan["has_work"]:
        summary("Nothing to upgrade.")
        return 0

    base = cfg["base"]
    open_prs = (
        gh_json(
            ["pr", "list", "--head", BRANCH, "--state", "open", "--json", "number,body,isDraft"],
            default=[],
        )
        or []
    )
    pr = open_prs[0] if open_prs else None
    marker = f"auto-upgrade:targets={plan['hash']}"
    if pr and marker in (pr["body"] or ""):
        summary(f"Dedup: open PR #{pr['number']} already targets {plan['hash']}.")
        return 0
    closed = (
        gh_json(
            [
                "pr",
                "list",
                "--head",
                BRANCH,
                "--state",
                "closed",
                "--json",
                "number,body,mergedAt",
                "-L",
                "30",
            ],
            default=[],
        )
        or []
    )
    if any(marker in (c["body"] or "") and not c["mergedAt"] for c in closed):
        summary(
            f"Dedup: a PR for targets {plan['hash']} was closed unmerged; honouring the rejection."
        )
        return 0

    run(["git", "fetch", "origin", base])
    run(["git", "fetch", "origin", BRANCH], check=False)
    run(["git", "checkout", "-B", BRANCH, f"origin/{base}"])
    try:
        short = apply_changes(plan)
    except RuntimeError as exc:
        open_issue(
            "lock-failed",
            plan["hash"],
            f"cannot lock upstream upgrade {plan['hash']}",
            f"{code('uv lock')} failed:\n\n" + fence(str(exc)[-3000:]),
            live,
        )
        return 1
    if short:
        open_issue(
            "lock-partial",
            plan["hash"],
            f"resolver held back upstream upgrade {plan['hash']}",
            f"After {code('uv lock')} these did not reach the target (another released package pins them back). "
            "The bot will retry on every run and PR as soon as a release unblocks it:\n\n"
            + "\n".join(f"- {s}" for s in short),
            live,
        )
        return 0  # held back by a released package is an expected state, reported via the issue; not a failed run

    gates = run_gates(cfg)
    green = is_green(gates)
    summary(f"gates: {'GREEN' if green else 'RED'}; live={live}")
    if not live:
        summary(
            "Dry run: no commit, push, PR or issue.\n\n" + run(["git", "diff", "--stat"]).stdout
        )
        return 0

    body = pr_body(cfg, plan, gates)
    run(["git", "add", "pyproject.toml", "uv.lock"])
    run(["git", "commit", "-m", title(plan) + "\n\nauto-upgrade targets " + plan["hash"]])
    run(["git", "push", "--force-with-lease", "origin", BRANCH])
    ensure_labels()
    labels = ["needs-approval", "auto-upgrade"] + ([] if green else ["auto-upgrade:red"])
    Path(".auto-upgrade-body.md").write_text(body)
    if pr:
        n = str(pr["number"])
        edit = [
            "gh",
            "pr",
            "edit",
            n,
            "--title",
            title(plan),
            "--body-file",
            ".auto-upgrade-body.md",
        ]
        for lab in labels:
            edit += ["--add-label", lab]
        run(edit)
        if green:
            run(["gh", "pr", "edit", n, "--remove-label", "auto-upgrade:red"], check=False)
        if not pr["isDraft"]:
            run(["gh", "pr", "ready", n, "--undo"], check=False)
        run(
            [
                "gh",
                "pr",
                "comment",
                n,
                "--body",
                f"Targets changed to {code(plan['hash'])}; bot-owned branch force-updated, PR returned to draft for re-review.",
            ]
        )
    else:
        create = [
            "gh",
            "pr",
            "create",
            "--draft",
            "--base",
            base,
            "--head",
            BRANCH,
            "--title",
            title(plan),
            "--body-file",
            ".auto-upgrade-body.md",
        ]
        for lab in labels:
            create += ["--label", lab]
        run(create)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["plan", "run"])
    ap.add_argument("--config", default=".github/auto-upgrade.toml")
    a = ap.parse_args()
    cfg = load_config(a.config)
    if a.command == "plan":
        print(json.dumps(build_plan(cfg), indent=2))
        return 0
    return cmd_run(cfg, os.environ.get("AUTO_UPGRADE_LIVE") == "true")


if __name__ == "__main__":
    sys.exit(main())
