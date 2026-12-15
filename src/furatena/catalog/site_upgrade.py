"""Plan and validate site upgrades without executing the candidate in the caller."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from furatena.catalog.exceptions import CatalogConfigError

POLICY = ".furatena/updates.toml"
WORKFLOW = ".github/workflows/furatena-updates.yml"
MODES = ("automatic", "review", "pinned")
_VERSION = r"(?:0|[1-9][0-9]{0,5})"
_RELEASE = rf"{_VERSION}\.{_VERSION}\.{_VERSION}"
_PIN = re.compile(rf"(?i)\s*furatena(?:\[[a-z0-9_,. -]+\])?\s*==\s*({_RELEASE})\s*")
_INDEX = "https://pypi.org/pypi/furatena/json"


def _error(message: str) -> CatalogConfigError:
    return CatalogConfigError(message, operation="upgrade site")


def _path(root: Path, name: str) -> Path:
    file = root
    for part in Path(name).parts:
        file = file / part
        if file.is_symlink():
            raise _error(f"Replace the symlink at {file} before upgrading.")
    return file


@dataclass(frozen=True)
class Site:
    root: Path
    app: Path
    original: bytes
    version: str
    span: tuple[int, int]

    @classmethod
    def open(cls, app: Path) -> Site:
        if not (app / "docs.yaml").is_file():
            raise _error("Run from the site directory or specify --app-root with docs.yaml.")
        root = app
        if not (root / "pyproject.toml").is_file() and root.name == "app":
            root = app.parent
        project = _path(root, "pyproject.toml")
        if not project.is_file():
            raise _error(
                "No pyproject.toml. Upgrade the runtime repository or approved image, not the content checkout."
            )
        original = project.read_bytes()
        source = original.decode("utf-8")
        data = tomllib.loads(source)
        # Locate the exact dependency in the original text. Reparse the replacement
        # to prove that comments, other tables and optional dependencies survived.
        project_data = data.get("project")
        if not isinstance(project_data, dict):
            raise _error(
                "Set [project].dependencies in the site's pyproject.toml before requesting an upgrade."
            )
        deps = project_data.get("dependencies", [])
        if not isinstance(deps, list) or not all(isinstance(dep, str) for dep in deps):
            raise _error("Use an array of strings for [project].dependencies in pyproject.toml.")
        matches = [m for dep in deps if isinstance(dep, str) and (m := _PIN.fullmatch(dep))]
        if (
            len(matches) != 1
            or sum(bool(re.match(r"(?i)^\s*furatena\b(?![-.])", dep)) for dep in deps) != 1
        ):
            raise _error(
                "Use one exact furatena==X.Y.Z pin in [project].dependencies. Ranges, multiple pins and Git sources require manual review."
            )
        tool = data.get("tool", {})
        uv = tool.get("uv", {}) if isinstance(tool, dict) else None
        if not isinstance(uv, dict) or not isinstance(uv.get("sources", {}), dict):
            raise _error(
                "Review the [tool.uv.sources] table in pyproject.toml before upgrading Furatena."
            )
        if any(key.lower() == "furatena" for key in uv.get("sources", {})):
            raise _error("Review the tool.uv.sources override for Furatena before upgrading.")
        match = matches[0]
        literal = match.group()
        locations = list(re.finditer(r"""(['"])""" + re.escape(literal) + r"\1", source))
        for location in locations:
            start = location.start() + 1 + match.start(1)
            end = start + len(match[1])
            probe = source[:start] + "0.0.0+probe" + source[end:]
            expected = deps.copy()
            expected[deps.index(literal)] = literal.replace(match[1], "0.0.0+probe", 1)
            if tomllib.loads(probe)["project"]["dependencies"] == expected:
                return cls(root, app, original, match[1], (start, end))
        raise _error("Write the Furatena dependency as a literal exact pin in pyproject.toml.")

    def updated(self, version: str) -> bytes:
        start, end = self.span
        source = self.original.decode("utf-8")
        return (source[:start] + version + source[end:]).encode()

    def overrides(self) -> list[str]:
        result = []
        for name in ("theme", "templates"):
            for file in sorted((self.app / name).rglob("*")):
                if file.is_file() and file.suffix.lower() in {
                    ".css",
                    ".html",
                    ".kida",
                    ".js",
                    ".jinja",
                    ".jinja2",
                }:
                    result.append(file.relative_to(self.root).as_posix())
        config = yaml.safe_load((self.app / "docs.yaml").read_text()) or {}
        if (
            not isinstance(config, dict)
            or not isinstance(config.get("presentation", {}), dict)
            or not isinstance(config.get("theme", {}), dict)
        ):
            raise _error("Review theme and presentation mappings in docs.yaml before upgrading.")
        presentation = config.get("presentation", {})
        if (
            presentation.get("overrides")
            or presentation.get("layout", "docs") not in ("docs", "vanilla")
            or presentation.get("skin") not in (None, "", "vanilla", "lagoon")
            or config.get("theme", {}).get("use") not in (None, "vanilla", "lagoon")
            or config.get("theme", {}).get("templates")
            or config.get("shell")
            or config.get("views")
        ):
            result.append("docs.yaml (custom presentation)")
        return result


def policy_text(mode: str, runner: str) -> str:
    return f'policy = "{mode}"\nrunner = "{runner}"\n'


def settings(root: Path) -> tuple[str, str]:
    file = _path(root, POLICY)
    if not file.exists():
        return "pinned", "local"
    data = tomllib.loads(file.read_text(encoding="utf-8"))
    mode, runner = data.get("policy"), data.get("runner")
    if mode not in MODES or runner not in ("github", "local") or set(data) != {"policy", "runner"}:
        raise _error(
            f"Check {POLICY}. Choose automatic, review or pinned and the github or local runner."
        )
    return mode, runner


def configure(site: Site, mode: str, *, local: bool) -> dict[str, Any]:
    from furatena.catalog.upgrade_workflow import workflow

    root = site.root
    settings(root)
    runner = "local" if local else "github"
    files = {POLICY: policy_text(mode, runner)}
    if runner == "github" and mode != "pinned":
        if not (root / ".git").exists() and any(
            (parent / ".git").exists() for parent in root.parents
        ):
            raise _error(
                "Install the workflow from a standalone repository root or use --enable --local for a nested site."
            )
        files[WORKFLOW] = workflow()
    changes = {}
    for name, body in files.items():
        file = _path(root, name)
        if file.exists():
            old = file.read_text(encoding="utf-8")
            if old == body:
                continue
            if name == WORKFLOW or old != policy_text(*settings(root)):
                raise _error(
                    f"Preserve your changes in {name}. Review the file before enabling updates."
                )
        changes[name] = body
    for name, body in reversed(changes.items()):
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        if file.exists():
            with tempfile.NamedTemporaryFile(dir=file.parent, delete_on_close=False) as out:
                out.write(body.encode())
                out.close()
                Path(out.name).replace(file)
        else:
            with file.open("x", encoding="utf-8") as out:
                out.write(body)
    return {"policy": mode, "runner": runner, "files": list(changes), "current": site.version}


def releases() -> list[str]:
    """Accept only final package releases with at least one usable wheel."""
    try:
        with urllib.request.urlopen(_INDEX, timeout=15) as response:
            versions = json.load(response)["releases"]
        return [
            version
            for version, files in versions.items()
            if re.fullmatch(_RELEASE, version)
            and any(
                f.get("packagetype") == "bdist_wheel" and not f.get("yanked", False) for f in files
            )
        ]
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        raise _error(
            "Cannot read Furatena releases from PyPI. Check connectivity and retry, or specify --to X.Y.Z."
        ) from exc


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))


def plan(site: Site, *, target: str | None, scheduled: bool, prepare_pr: bool) -> dict[str, Any]:
    mode, runner = settings(site.root)
    result: dict[str, Any] = {
        "current": site.version,
        "policy": mode,
        "runner": runner,
        "action": "pinned",
    }
    if scheduled and (mode == "pinned" or runner != ("github" if prepare_pr else "local")):
        return result
    current = _parts(site.version)
    if target is not None:
        if not re.fullmatch(_RELEASE, target) or _parts(target) <= current:
            raise _error("Choose a newer stable release using --to X.Y.Z.")
    else:
        newer = sorted((v for v in releases() if _parts(v) > current), key=_parts)
        if not newer:
            return {**result, "action": "current"}
        patches = [v for v in newer if _parts(v)[:2] == current[:2]]
        compatible = [v for v in newer if _parts(v)[0] == current[0]]
        target = (patches or compatible or newer)[-1]
        result["latest"] = newer[-1]
    parts = _parts(target)
    kind = "major" if current[0] != parts[0] else ("minor" if current[1] != parts[1] else "patch")
    overrides = site.overrides()
    automatic = mode == "automatic" and kind == "patch" and not overrides
    return {
        **result,
        "target": target,
        "change": kind,
        "requires_explicit_target": bool(overrides)
        or kind == "major"
        or (kind == "minor" and current[0] == 0),
        "overrides": overrides,
        "action": "automatic" if automatic else "review",
    }


def _run(cmd: list[str], root: Path, env: dict[str, str], step: str) -> str:
    try:
        proc = subprocess.run(
            cmd, cwd=root, env=env, text=True, capture_output=True, timeout=600, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise _error(f"Cannot run {step}. Check the executable and retry the upgrade.") from exc
    if proc.returncode:
        raise _error(
            f"Upgrade failed at {step}. Check the site and dependency compatibility before retrying."
        )
    return proc.stdout.strip()


def _stage(site: Site, target: str, stage: Path) -> None:
    def exclude(folder: str, names: list[str]) -> set[str]:
        skipped = {".venv", ".git", ".docs-cache", ".preview", "node_modules", "__pycache__"}
        if Path(folder) == site.app:
            skipped |= {"public", "frozen"}
        return skipped.intersection(names)

    shutil.copytree(site.root, stage, symlinks=True, ignore=exclude)
    candidate = stage / site.app.relative_to(site.root)
    (stage / "pyproject.toml").write_bytes(site.updated(target))
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(
            (
                "FURA_",
                "PYTHONPATH",
                "VIRTUAL_ENV",
                "UV_PROJECT",
                "UV_NO_SYNC",
                "UV_FROZEN",
                "UV_LOCKED",
            )
        )
    }
    env.update(PYTHON_GIL="0", UV_PROJECT_ENVIRONMENT=str(stage / ".venv"), UV_PYTHON="3.14t")
    for key in ("FURA_BASE_URL", "FURA_BASE_PATH"):
        if key in os.environ:
            env[key] = os.environ[key]
    _run(["uv", "lock", "--upgrade-package", "furatena"], stage, env, "uv lock")
    command = ["uv", "run", "--locked", "fura"]
    if _run([*command, "--version"], stage, env, "fura --version") != f"Furatena {target}":
        raise _error(
            "The resolved Furatena version differs from the request. Check uv sources and the project lockfile."
        )
    command.extend(["--app-root", str(candidate)])
    _run([*command, "check", "--content-only", "--warnings-as-errors"], stage, env, "fura check")
    _run([*command, "export", "--fresh"], stage, env, "fura export --fresh")
    if (
        _path(stage, "pyproject.toml").read_bytes() != site.updated(target)
        or not _path(stage, "uv.lock").is_file()
    ):
        raise _error(
            "Candidate dependency files changed unexpectedly. Review the project build before retrying."
        )
    for folder in ("frozen", "public"):
        if not _path(candidate, f"{folder}/catalog.json").is_file():
            raise _error(
                f"Fresh export did not produce {folder}/catalog.json. Review your output settings."
            )


def _hook(script: Path, action: str, site: Site, target: str) -> None:
    env = dict(
        os.environ,
        FURA_PREVIOUS_VERSION=site.version,
        FURA_TARGET_VERSION=target,
        FURA_EXPECTED_VERSION=site.version if action in ("rollback", "verify-rollback") else target,
    )
    _run(
        [str(script), "health" if action == "verify-rollback" else action],
        site.root,
        env,
        f"managed {action}",
    )


def _install(
    site: Site, stage: Path, previous: Path, paths: list[Path], target: str, hook: Path | None
) -> None:
    installed: list[Path] = []
    deploying = False
    try:
        for path in paths:
            backup = previous / path.relative_to(site.root)
            if path.exists():
                backup.parent.mkdir(parents=True, exist_ok=True)
                path.rename(backup)
            installed.append(path)
            (stage / path.relative_to(site.root)).rename(path)
        if hook:
            deploying = True
            _hook(hook, "deploy", site, target)
            _hook(hook, "health", site, target)
    except BaseException:
        for path in reversed(installed):
            if path.exists():
                path.rename(stage / path.relative_to(site.root))
            backup = previous / path.relative_to(site.root)
            if backup.exists():
                backup.rename(path)
        if hook and deploying:
            try:
                _hook(hook, "rollback", site, target)
                _hook(hook, "verify-rollback", site, target)
            except CatalogConfigError as exc:
                raise _error(
                    "Local files restored but managed rollback is unverified. Restore the prior deployment and check readiness immediately."
                ) from exc
            raise _error(
                "Deployment failed. Restored the previous files and verified the previous deployment. Inspect the rollout logs before retrying."
            ) from None
        raise


def apply(site: Site, target: str, *, hook: Path | None = None) -> None:
    """Build on the same filesystem, then swap only verified, site-owned outputs."""
    if (
        os.environ.get("FURA_CONTENT_REPOSITORY")
        or os.environ.get("FURA_OUTPUT_ROOT")
        or os.environ.get("FURA_FROZEN_DIR")
    ):
        raise _error(
            "Use a standalone deployment checkout outside managed volumes and custom output roots."
        )
    if hook is not None and (
        not hook.is_absolute() or not hook.is_file() or not os.access(hook, os.X_OK)
    ):
        raise _error(
            "Pass an absolute executable path for --rollout with deploy, health and rollback actions."
        )
    lock = _path(site.root, "uv.lock")
    original_lock = lock.read_bytes() if lock.exists() else None
    paths = [site.root / "pyproject.toml", lock]
    for folder, marker in (("frozen", "freeze.manifest.json"), ("public", "export.manifest.json")):
        output = _path(site.app, folder)
        if output.exists() and not (output / marker).is_file():
            raise _error(f"Cannot identify {folder}/ as generated output. Move it aside and retry.")
        paths.append(output)
    cache = _path(site.root, ".docs-cache")
    cache.mkdir(exist_ok=True)
    lease = cache / "upgrade-running"
    try:
        lease.mkdir()
    except FileExistsError as exc:
        raise _error("An upgrade is in progress. Wait for it to finish before retrying.") from exc
    try:
        with tempfile.TemporaryDirectory(dir=cache, prefix="upgrade-") as temp:
            stage = Path(temp) / "site"
            _stage(site, target, stage)
            if (
                paths[0].read_bytes() != site.original
                or (lock.read_bytes() if lock.exists() else None) != original_lock
            ):
                raise _error("Dependencies changed during validation. Review your edits and retry.")
            _install(site, stage, Path(temp) / "prior", paths, target, hook)
    finally:
        lease.rmdir()
