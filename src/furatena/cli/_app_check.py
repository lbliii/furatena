"""Run an explicitly named application check in its own import environment."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from furatena.catalog.exceptions import CatalogError

if TYPE_CHECKING:
    from chirp.contracts import CheckResult

_RESOLUTION_ERRORS = (ModuleNotFoundError, AttributeError, TypeError)


def check_imported_app(app_root: Path, spec: str, *, deploy: bool) -> CheckResult:
    from chirp.contracts import CheckResult, ContractIssue, Owner, Severity

    # Preserve caller-supplied import locations for the app and its lazy imports.
    env = os.environ | {"PYTHONPATH": os.pathsep.join(sys.path), "CHIRP_SKIP_CONTRACT_CHECKS": "1"}
    with TemporaryDirectory() as folder:
        output = Path(folder) / "result.json"
        subprocess.run(
            [
                sys.executable,
                "-P",
                "-m",
                __name__,
                str(app_root),
                spec,
                str(output),
                str(int(deploy)),
            ],
            env=env,
            check=True,
        )
        payload = json.loads(output.read_text(encoding="utf-8"))
    if error := payload.get("catalog_error"):
        failure = CatalogError(error["message"], **error["context"])
        failure.code = error["code"]
        failure.exit_code = payload["exit_code"]
        raise failure
    if "exception" in payload:
        errors = {kind.__name__: kind for kind in _RESOLUTION_ERRORS}
        raise errors[payload["exception"]](payload["message"])
    return CheckResult(
        routes_checked=payload["routes_checked"],
        templates_scanned=payload["templates_scanned"],
        issues=[
            ContractIssue(
                **(
                    issue
                    | {
                        "severity": Severity(issue["severity"]),
                        "owner": Owner(issue["owner"]) if issue.get("owner") else None,
                    }
                )
            )
            for issue in payload["issues"]
        ],
    )


def _main() -> None:
    from importlib import import_module

    from chirp.app import App
    from chirp.contracts import check_hypermedia_surface
    from chirp.contracts.serialize import issue_to_dict

    root, spec, output, deploy = sys.argv[1:]
    sys.path.insert(0, root)
    module, _, attr = spec.partition(":")
    try:
        app = getattr(import_module(module), attr or "app")
        if callable(app) and not isinstance(app, App):
            try:
                app = app()
            except Exception as exc:
                raise TypeError(f"Factory function {spec!r} raised an error: {exc}") from exc
        if not isinstance(app, App):
            raise TypeError(f"{spec!r} resolved to {type(app).__name__}, not a chirp.App instance")
        app.freeze()
        result = check_hypermedia_surface(app, deploy=bool(int(deploy)))
        payload = {
            "routes_checked": result.routes_checked,
            "templates_scanned": result.templates_scanned,
            "issues": [issue_to_dict(issue) for issue in result.issues],
        }
    except CatalogError as exc:
        payload = {"catalog_error": exc.to_dict(), "exit_code": exc.exit_code}
    except _RESOLUTION_ERRORS as exc:
        kind = next(kind for kind in _RESOLUTION_ERRORS if isinstance(exc, kind))
        payload = {"exception": kind.__name__, "message": str(exc)}
    Path(output).write_text(json.dumps(payload), encoding="utf-8")


if __name__ == "__main__":
    _main()
