"""serve command parser and execution."""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from furatena.cli.commands._shared import (
    CommandCategory,
    CommandModule,
    _app_root,
    _autodoc_config,
    _docs_yaml,
    _ensure_pythonpath,
    _json_output,
    _repo_for_app,
)
from furatena.cli.contracts import CommandResult, Diagnostic, ExitCode, command_name

if TYPE_CHECKING:
    from chirp.app import App

    from furatena.catalog.content_deployment import GenerationSelection
    from furatena.catalog.dev_banner import ServeStartupResult
    from furatena.catalog.docs_app import DocsApp


def _is_loopback_host(host: str) -> bool:
    normalized = host.strip().strip("[]").lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _run_serve(args: argparse.Namespace) -> None:
    _ensure_pythonpath()
    if args.channel:
        os.environ["FURA_CHANNEL"] = args.channel
    if args.base_url:
        os.environ["FURA_BASE_URL"] = args.base_url
    if args.port:
        os.environ["FURA_PORT"] = str(args.port)
    if args.workers is not None:
        os.environ["FURA_WORKERS"] = str(args.workers)

    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.runtime import ServeMode, resolve_serve_config

    app_root = _app_root(args)
    repo_root = _repo_for_app(app_root)
    docs_yaml = _docs_yaml(args)
    if not docs_yaml.is_file():
        raise SystemExit(f"docs config not found: {docs_yaml}")
    configured_frozen = os.environ.get("FURA_FROZEN_DIR", "").strip()
    preview = args.preview or bool(configured_frozen or os.environ.get("FURA_FROZEN"))
    mode = ServeMode.PREVIEW if preview else ServeMode.AUTHOR
    os.environ["FURA_MODE"] = mode.value
    frozen_dir = (
        Path(configured_frozen).expanduser().resolve() if configured_frozen else app_root / "frozen"
    )
    selection = None
    if os.environ.get("FURA_CONTENT_REPOSITORY", "").strip():
        from furatena.catalog.application_roots import ApplicationRoots
        from furatena.catalog.content_deployment import (
            ContentDeploymentConfig,
            ContentDeploymentError,
            ContentDeploymentStore,
        )
        from furatena.catalog.exceptions import CatalogConfigError

        roots = ApplicationRoots.from_environment(app_root)
        roots.ensure_writable_roots()
        deployment = ContentDeploymentConfig.from_environment()
        if deployment is None:  # pragma: no cover - guarded by the environment check
            raise ContentDeploymentError(
                "The managed content repository is not configured for generation selection."
            )
        try:
            selection = ContentDeploymentStore(deployment).active_selection()
            selection.require_runtime(
                site_root=app_root,
                frozen_root=frozen_dir,
            )
        except ContentDeploymentError as exc:
            raise CatalogConfigError(str(exc), operation="select managed generation") from exc
    serve = resolve_serve_config(mode, frozen_dir=frozen_dir)
    host = args.host or "127.0.0.1"
    if serve.mode == ServeMode.AUTHOR and not _is_loopback_host(host):
        raise SystemExit(
            "author mode may bind only to a loopback host until a trusted identity integration is configured"
        )
    contract_setting = os.environ.get("CHIRP_SKIP_CONTRACT_CHECKS")
    from furatena.catalog.dev_banner import contract_checks_requested

    run_contract_checks = contract_checks_requested(contract_setting)
    # The composed preflight owns the single check pass. AppConfig snapshots
    # environment during construction, so defer Chirp's constructor-time
    # renderer and restore the caller's process environment immediately after.
    os.environ["CHIRP_SKIP_CONTRACT_CHECKS"] = "1"
    try:
        docs = DocsApp.from_paths(
            docs_yaml,
            repo_root=repo_root,
            autodoc_config=_autodoc_config(args, repo_root),
            autodoc=False if args.no_autodoc else None,
            serve=serve,
            workers=args.workers,
        )
    finally:
        if contract_setting is None:
            os.environ.pop("CHIRP_SKIP_CONTRACT_CHECKS", None)
        else:
            os.environ["CHIRP_SKIP_CONTRACT_CHECKS"] = contract_setting

    _register_playground(docs)
    port = args.port or int(os.environ.get("FURA_PORT", "8001"))
    url = f"http://{host}:{port}/"
    startup = _compose_serve_preflight(
        docs,
        configured_url=url,
        run_contract_checks=(run_contract_checks and docs.serve.mode != ServeMode.PREVIEW),
    )
    result = _startup_command_result(args, startup, host=host, port=port)
    if _json_output(args):
        result.write_json()
    else:
        _write_human_preflight(startup, structured=docs.app.config.log_format == "json")
    if not startup.ok:
        raise SystemExit(int(ExitCode.VALIDATION_ERROR))
    if (
        selection is not None
        and serve.mode == ServeMode.PREVIEW
        and docs.app.config.workers == 1
        and os.environ.get("FURA_ACTIVE_CONTENT_GENERATION") == selection.generation
        and os.environ.get("FURA_CONTENT_RESTART_AFTER_PROMOTION", "1").strip().lower()
        in {"1", "true", "yes", "on"}
    ):
        from furatena.catalog.managed_reader import ManagedReader

        def build(next_selection: GenerationSelection) -> App:
            site = next_selection.site_root
            repo = _repo_for_app(site)
            candidate = DocsApp.from_paths(
                site / "docs.yaml",
                repo_root=repo,
                autodoc_config=_autodoc_config(args, repo),
                autodoc=False if args.no_autodoc else None,
                serve=resolve_serve_config(
                    ServeMode.PREVIEW, frozen_dir=next_selection.frozen_root
                ),
                workers=args.workers,
            )
            _register_playground(candidate)
            return candidate.app

        reader = ManagedReader(selection.generation, docs.app, build)
        del docs
        reader.run(host=host, port=port)
        return
    docs.run_serve(port=port, host=host)


def _register_playground(docs: DocsApp) -> None:
    from furatena.catalog.runtime import ServeMode

    playground_config = os.environ.get("FURA_PLAYGROUND_CONFIG")
    if (
        playground_config
        and docs.serve.mode == ServeMode.PREVIEW
        and docs.preview_environment is None
    ):
        from dataclasses import replace

        from furatena.catalog.export import api_operations_json
        from furatena.catalog.playground import Playground
        from furatena.catalog.playground_policy import ROUTE

        if docs.app.config.workers != 1:
            raise SystemExit("Set FURA_SERVER_WORKERS=1 to keep sandbox sessions in one process.")
        service = Playground.load(Path(playground_config), api_operations_json(docs.catalog))
        service.register(docs.app)
        docs.render_context = replace(docs.render_context, playground_url=ROUTE)


def _compose_serve_preflight(
    docs: Any,
    *,
    configured_url: str,
    run_contract_checks: bool,
) -> ServeStartupResult:
    """Compose descriptor-only serve preflight before enabling remote graph loads."""
    from concurrent.futures import ThreadPoolExecutor

    from furatena.catalog.dev_banner import compose_serve_preflight
    from furatena.catalog.embeddings import EmbeddingIndex
    from furatena.catalog.runtime import ServeMode

    with docs.catalog._defer_remote_materialization(), ThreadPoolExecutor(max_workers=2) as pool:
        # Overlap local scoring with startup checks. Never query remote
        # providers or reuse a previous export to serve live edits.
        index = getattr(docs, "embedding_index", None)
        preparation = []
        if docs.serve.mode == ServeMode.AUTHOR and isinstance(index, EmbeddingIndex):
            preparation.append(pool.submit(index.prepare_author_scoring, docs.roots.state))
            # 404 suggestions include related links. Prepare the existing
            # registry cache only when its graph is entirely local.
            if not docs.catalog._remote_mount_ids():
                preparation.append(pool.submit(docs.catalog.graph_edges))
        result = compose_serve_preflight(
            docs.app,
            docs.serve,
            page_count=docs.catalog._serve_preflight_page_count(),
            mount_count=len(docs.catalog.mounts),
            configured_url=configured_url,
            run_contract_checks=run_contract_checks,
        )
        for future in preparation:
            future.result()
        return result


def _startup_command_result(
    args: argparse.Namespace,
    startup: ServeStartupResult,
    *,
    host: str,
    port: int,
) -> CommandResult:
    diagnostics = tuple(
        Diagnostic(
            severity=item.severity,
            message=item.message,
            source_path=item.source_path,
            rule_id=item.rule_id,
            next_action=item.next_action,
        )
        for item in startup.diagnostics
    )
    data = startup.to_dict()
    data.update({"host": host, "port": port, "workers": args.workers})
    return CommandResult(
        command=command_name(args),
        ok=startup.ok,
        exit_code=ExitCode.SUCCESS if startup.ok else ExitCode.VALIDATION_ERROR,
        summary="serve preflight passed" if startup.ok else "serve preflight failed",
        diagnostics=diagnostics,
        data=data,
    )


def _write_human_preflight(startup: ServeStartupResult, *, structured: bool) -> None:
    if structured:
        payload = {
            "level": "info" if startup.ok else "error",
            "event": "furatena.serve.preflight",
            **startup.to_dict(),
            "diagnostics": [
                {
                    "severity": item.severity,
                    "message": item.message,
                    "source_path": item.source_path,
                    "rule_id": item.rule_id,
                    "next_action": item.next_action,
                }
                for item in startup.diagnostics
            ],
        }
        sys.stderr.write(json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n")
        return
    from furatena.catalog.dev_banner import format_serve_preflight

    for line in format_serve_preflight(startup):
        print(line, file=sys.stderr)


def configure(sub: Any) -> None:
    serve = sub.add_parser("serve", help="Run the Furatena app")
    serve.add_argument("--host", default=None, help="Bind host (default 127.0.0.1)")
    serve.add_argument("--port", type=int, default=None, help="Bind port (default 8001)")
    serve.add_argument(
        "--preview",
        action="store_true",
        help="Serve the catalog written by `fura build` instead of live source",
    )
    serve.add_argument("--no-autodoc", action="store_true", help="Skip autodoc slice")
    serve.add_argument("--channel", default=None, help="Version channel (FURA_CHANNEL)")
    serve.add_argument("--base-url", default=None, help="Public origin (FURA_BASE_URL)")
    serve.add_argument("--workers", type=int, default=None, help="Parallel index workers")
    serve.add_argument(
        "--json", action="store_true", help="Emit preflight as standard command result JSON"
    )
    serve.set_defaults(handler=_run_serve)


COMMAND = CommandModule("serve", configure, CommandCategory.START)
