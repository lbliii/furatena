"""export command parser and execution."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from furatena.cli.commands._shared import (
    CommandModule,
    _app_root,
    _autodoc_config,
    _docs_yaml,
    _ensure_pythonpath,
    _finish_result,
    _json_output,
    _repo_for_app,
)
from furatena.cli.contracts import CommandResult, ExitCode, command_name, diagnostic_from_message


def _run_export(args: argparse.Namespace) -> None:
    _ensure_pythonpath()
    from furatena.catalog.static_export import export_urls

    with export_urls(site_url=args.base_url, base_path=args.base_path) as (site_url, base_path):
        _export(args, site_url=site_url, base_path=base_path)


def _export(args: argparse.Namespace, *, site_url: str, base_path: str) -> None:
    from furatena.catalog.application_roots import ApplicationRoots
    from furatena.catalog.autodoc_cache import autodoc_needs_refresh
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.exceptions import ExportError
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog
    from furatena.catalog.runtime import ServeConfig, ServeMode, renderer_is_stale
    from furatena.catalog.static_export import (
        StaticExportLifecycleError,
        StaticExportOptions,
        export_static_site,
    )
    from furatena.catalog.visibility_audit import StaticExportVisibilityError

    app_root = _app_root(args)
    roots = ApplicationRoots.from_environment(app_root)
    if args.team and args.audience != "reader":
        raise ExportError("Team membership is only available for authenticated reader exports.")
    if args.audience == "reader":
        from furatena.catalog.reader_export import export_reader
        from furatena.catalog.reader_teams import reader_output_name, reader_teams

        if (
            args.output
            or args.incremental
            or args.frozen
            or args.release_feed
            or args.allow_lifecycle_errors
            or args.no_index_txt
            or base_path
            or roots.managed
            or roots.output != app_root
            or os.environ.get("FURA_FROZEN_DIR")
        ):
            raise ExportError(
                "Reader export requires a local, root-mounted application and fresh, "
                "isolated protected output under the application root. Remove public export options."
            )
        try:
            teams = reader_teams(args.team)
        except ValueError as error:
            raise ExportError(str(error)) from error
        count = export_reader(_docs_yaml(args), site_url=site_url, state=roots.state, teams=teams)
        output = app_root / reader_output_name(teams)
        _finish_result(
            CommandResult(
                command=command_name(args),
                ok=True,
                summary=f"Exported {count} reader pages to {output}. Authentication required.",
                data={
                    "output_dir": output,
                    "page_count": count,
                    "audience": "reader",
                    "requires_authentication": True,
                    **({"teams": list(teams)} if teams else {}),
                },
            ),
            json_output=_json_output(args),
        )
        return
    if roots.managed:
        roots.ensure_writable_roots()
    repo_root = _repo_for_app(app_root)
    output = Path(args.output).expanduser().resolve() if args.output else roots.output / "public"
    configured_frozen = os.environ.get("FURA_FROZEN_DIR", "").strip()
    frozen = (
        Path(args.frozen).expanduser().resolve()
        if args.frozen
        else (
            Path(configured_frozen).expanduser().resolve()
            if configured_frozen
            else roots.output / "frozen"
        )
    )
    from furatena.catalog.packaging import require_public_tree

    require_public_tree(frozen)
    require_public_tree(output, descendants=True)
    expected_build = None
    # Only attest an actual rebuild of a local application with standard inputs.
    if (
        args.fresh
        and not args.incremental
        and not roots.managed
        and _docs_yaml(args) == app_root / "docs.yaml"
        and _autodoc_config(args, repo_root) in (None, repo_root / "config/autodoc.yaml")
    ):
        from furatena.catalog.static_provenance import static_build_inputs

        expected_build = static_build_inputs(
            app_root,
            base_path=base_path,
            site_url=site_url,
            include_index_txt=not args.no_index_txt,
            release_feed=args.release_feed,
        )
    autodoc_config = _autodoc_config(args, repo_root)
    # Explicit frozen inputs are pinned snapshots. Only refresh the local cache.
    if (
        args.fresh
        or not (frozen / "catalog.json").is_file()
        or (
            not args.frozen
            and not configured_frozen
            and (
                autodoc_needs_refresh(frozen, config_path=autodoc_config, repo_root=repo_root)
                or renderer_is_stale(app_root, frozen, config_path=_docs_yaml(args))
            )
        )
    ):
        freeze_catalog(
            FreezeCatalogOptions(
                docs_config=_docs_yaml(args),
                app_root=app_root,
                repo_root=repo_root,
                output_dir=frozen,
                platform_root=roots.platform if roots.managed else None,
                state_root=roots.state,
                full_rebuild=args.fresh,
                autodoc=True,
                autodoc_config=autodoc_config,
                # The static export immediately applies the same shared gate
                # and owns this command's structured lifecycle diagnostics.
                allow_lifecycle_errors=True,
            )
        )
    docs = DocsApp.from_paths(
        _docs_yaml(args),
        repo_root=repo_root,
        autodoc_config=autodoc_config,
        autodoc=False,
        serve=ServeConfig(ServeMode.PREVIEW, frozen, True, False),
    )
    options = StaticExportOptions(
        output_dir=output,
        base_path=base_path,
        site_url=site_url,
        frozen_dir=frozen,
        include_index_txt=not args.no_index_txt,
        release_feed=args.release_feed,
        incremental=args.incremental,
        expected_build=expected_build,
        allow_lifecycle_errors=args.allow_lifecycle_errors,
    )
    try:
        result = export_static_site(docs, options)
    except StaticExportLifecycleError as exc:
        diagnostics = tuple(
            diagnostic_from_message(
                message,
                severity="error",
                rule_id="fura.lifecycle",
                next_action="Fix lifecycle front matter or rerun with --allow-lifecycle-errors.",
            )
            for message in exc.errors
        )
        if _json_output(args):
            _finish_result(
                CommandResult(
                    command=command_name(args),
                    ok=False,
                    exit_code=ExitCode.VALIDATION_ERROR,
                    summary="static export blocked by lifecycle safety checks",
                    diagnostics=diagnostics,
                    data={
                        "error_count": len(exc.errors),
                        "warning_count": len(exc.warnings),
                        "allow_lifecycle_errors": False,
                    },
                ),
                json_output=True,
            )
            return
        for diagnostic in diagnostics:
            print(f"error: {diagnostic.message}")
        raise SystemExit(int(ExitCode.VALIDATION_ERROR)) from exc
    except StaticExportVisibilityError as exc:
        diagnostics = tuple(
            diagnostic_from_message(
                finding.format(),
                severity="error",
                rule_id="fura.visibility_leak",
                next_action=f"Remove the leaked {finding.boundary} content from public outputs.",
            )
            for finding in exc.report.findings
        )
        if _json_output(args):
            _finish_result(
                CommandResult(
                    command=command_name(args),
                    ok=False,
                    exit_code=ExitCode.VALIDATION_ERROR,
                    summary="static export blocked by public visibility leak",
                    diagnostics=diagnostics,
                    data={
                        "leak_count": len(exc.report.findings),
                        "canary_count": len(exc.report.canaries),
                        "scanned_artifacts": exc.report.scanned_artifacts,
                    },
                ),
                json_output=True,
            )
            return
        for diagnostic in diagnostics:
            print(f"error: {diagnostic.message}")
        raise SystemExit(int(ExitCode.VALIDATION_ERROR)) from exc
    base = options.base_path or "/"
    if _json_output(args):
        _finish_result(
            CommandResult(
                command=command_name(args),
                ok=True,
                summary="static export completed",
                data={
                    "output_dir": result.output_dir,
                    "page_count": result.page_count,
                    "sidecar_count": result.sidecar_count,
                    "asset_mounts": result.asset_mounts,
                    "skipped_count": result.skipped_count,
                    "base_path": base,
                    "frozen_dir": frozen,
                    "fresh": bool(args.fresh),
                    "incremental": bool(args.incremental),
                    "visibility_canary_count": result.visibility_canary_count,
                    "visibility_scanned_artifacts": result.visibility_scanned_artifacts,
                },
            ),
            json_output=True,
        )
        return
    print(
        f"Exported {result.page_count} pages + {result.sidecar_count} sidecars "
        f"to {result.output_dir} (base_path={base}, skipped={result.skipped_count}, "
        f"visibility={result.visibility_canary_count} canaries/"
        f"{result.visibility_scanned_artifacts} artifacts)"
    )


def configure(sub: Any) -> None:
    export = sub.add_parser("export", help="Link frozen catalog into static HTML")
    export.add_argument(
        "--audience",
        choices=("public", "reader"),
        default="public",
        help="Build public HTML or a protected reader snapshot requiring authenticated hosting",
    )
    export.add_argument(
        "--team",
        action="append",
        default=[],
        help="Reader membership to include in this exact edition (repeatable)",
    )
    export.add_argument(
        "output",
        nargs="?",
        default=None,
        help="Output directory (default FURA_OUTPUT_ROOT/public or APP_ROOT/public)",
    )
    export.add_argument(
        "--frozen",
        default=None,
        help="Frozen catalog directory (default FURA_FROZEN_DIR or FURA_OUTPUT_ROOT/frozen)",
    )
    export.add_argument("--base-path", help="Public path prefix (defaults to the base URL path)")
    export.add_argument(
        "--base-url",
        help="Public site URL or origin (defaults to FURA_BASE_URL or local preview)",
    )
    export.add_argument(
        "--release-feed", action="store_true", help="Publish rss.xml for dated public release notes"
    )
    export.add_argument("--no-index-txt", action="store_true")
    export.add_argument("--incremental", action="store_true")
    export.add_argument("--fresh", action="store_true", help="Run freeze before export")
    export.add_argument(
        "--allow-lifecycle-errors",
        action="store_true",
        help="Export even when lifecycle safety checks find draft/private leaks",
    )
    export.add_argument("--json", action="store_true", help="Emit the standard command result JSON")
    export.set_defaults(handler=_run_export)


COMMAND = CommandModule("export", configure)
