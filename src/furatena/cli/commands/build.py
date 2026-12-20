"""build command: one step from source to a deployable site.

`fura build` brings the catalog artifact up to date (incrementally, unless
``--full``) and renders the static site from it. The catalog is an internal
artifact that ``fura serve --preview`` and hosted images read; it is never a
separate user step.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from furatena.cli.commands._shared import (
    CommandCategory,
    CommandModule,
    _app_root,
    _autodoc_config,
    _docs_yaml,
    _ensure_pythonpath,
    _repo_for_app,
)
from furatena.cli.contracts import (
    CommandResult,
    Diagnostic,
    ExitCode,
    command_name,
    diagnostic_from_message,
)

if TYPE_CHECKING:
    from furatena.catalog.application_roots import ApplicationRoots
    from furatena.catalog.freeze import FreezeCatalogResult


def _run_build(args: argparse.Namespace) -> CommandResult:
    _ensure_pythonpath()
    if args.workers is not None:
        os.environ["FURA_WORKERS"] = str(args.workers)
    from furatena.catalog.application_roots import ApplicationRoots

    app_root = _app_root(args)
    roots = ApplicationRoots.from_environment(app_root)
    if args.audience == "reader":
        return _build_reader(args, app_root=app_root, roots=roots)
    if args.team:
        from furatena.catalog.exceptions import ExportError

        raise ExportError("Team membership is only available for authenticated reader builds.")
    if roots.managed:
        roots.ensure_writable_roots()
    if args.catalog_only:
        return _build_catalog_only(args, app_root=app_root, roots=roots)
    from furatena.catalog.static_export import export_urls

    with export_urls(site_url=args.base_url, base_path=args.base_path) as (site_url, base_path):
        return _build_site(
            args, app_root=app_root, roots=roots, site_url=site_url, base_path=base_path
        )


def _pinned_catalog(args: argparse.Namespace) -> Path | None:
    """An explicit catalog input is rendered as-is and never rewritten."""
    raw = args.frozen or os.environ.get("FURA_FROZEN_DIR", "").strip()
    return Path(raw).expanduser().resolve() if raw else None


def _build_catalog(
    args: argparse.Namespace,
    *,
    app_root: Path,
    roots: ApplicationRoots,
    output_dir: Path,
    allow_lifecycle_errors: bool,
) -> FreezeCatalogResult:
    from furatena.catalog.freeze import FreezeCatalogOptions, freeze_catalog

    repo_root = _repo_for_app(app_root)
    return freeze_catalog(
        FreezeCatalogOptions(
            docs_config=_docs_yaml(args),
            app_root=app_root,
            repo_root=repo_root,
            output_dir=output_dir,
            platform_root=roots.platform if roots.managed else None,
            state_root=roots.state,
            full_rebuild=args.full,
            workers=args.workers,
            autodoc=True,
            autodoc_config=_autodoc_config(args, repo_root),
            allow_lifecycle_errors=allow_lifecycle_errors,
            # Only site builds repeat lifecycle validation during export.
            cache_local_catalog=allow_lifecycle_errors,
        )
    )


def _catalog_data(result: FreezeCatalogResult) -> dict[str, Any]:
    return {
        "status": "updated" if result.frozen_mounts or result.frozen_editions else "up_to_date",
        "output_dir": result.output_dir,
        "frozen_mounts": result.frozen_mounts,
        "frozen_editions": result.frozen_editions,
        "reused_editions": result.reused_editions,
        "page_count": result.page_count,
        "index_seconds": round(result.index_seconds, 3),
        "export_seconds": round(result.export_seconds, 3),
        "edition_seconds": round(result.edition_seconds, 3),
        "worker_count": result.worker_count,
    }


def _build_catalog_only(
    args: argparse.Namespace, *, app_root: Path, roots: ApplicationRoots
) -> CommandResult:
    from furatena.catalog.exceptions import ExportError

    if args.frozen or args.output or args.incremental or args.release_feed or args.no_index_txt:
        raise ExportError("--catalog-only writes only the catalog. Remove static site options.")
    output_dir = roots.output / "frozen"
    result = _build_catalog(
        args,
        app_root=app_root,
        roots=roots,
        output_dir=output_dir,
        allow_lifecycle_errors=args.allow_lifecycle_errors,
    )
    catalog = _catalog_data(result)
    return CommandResult(
        command=command_name(args),
        ok=True,
        summary=(
            f"Catalog {catalog['status'].replace('_', ' ')}: {result.page_count} pages "
            f"-> {result.output_dir} ({result.worker_count} workers)"
        ),
        data={"catalog": catalog},
    )


def _build_site(
    args: argparse.Namespace,
    *,
    app_root: Path,
    roots: ApplicationRoots,
    site_url: str,
    base_path: str,
) -> CommandResult:
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.exceptions import ExportError
    from furatena.catalog.packaging import require_public_tree
    from furatena.catalog.runtime import ServeConfig, ServeMode
    from furatena.catalog.static_export import (
        StaticExportLifecycleError,
        StaticExportOptions,
        export_static_site,
    )
    from furatena.catalog.visibility_audit import StaticExportVisibilityError

    repo_root = _repo_for_app(app_root)
    autodoc_config = _autodoc_config(args, repo_root)
    output = Path(args.output).expanduser().resolve() if args.output else roots.output / "public"
    pinned = _pinned_catalog(args)
    frozen = pinned or roots.output / "frozen"
    require_public_tree(frozen)
    require_public_tree(output, descendants=True)
    if pinned is not None and not (pinned / "catalog.json").is_file():
        raise ExportError(f"Pinned catalog not found: {pinned / 'catalog.json'}")
    expected_build = None
    # Only attest a full rebuild of a local application with standard inputs.
    # Inputs are captured before the catalog build so that edits made while it
    # runs fail the attestation instead of being silently published.
    if (
        args.full
        and pinned is None
        and not args.incremental
        and not roots.managed
        and _docs_yaml(args) == app_root / "docs.yaml"
        and autodoc_config in (None, repo_root / "config/autodoc.yaml")
    ):
        from furatena.catalog.static_provenance import static_build_inputs

        expected_build = static_build_inputs(
            app_root,
            base_path=base_path,
            site_url=site_url,
            include_index_txt=not args.no_index_txt,
            release_feed=args.release_feed,
        )
    from furatena.catalog.loader import reuse_frozen_pages

    catalog_result = None
    with reuse_frozen_pages():
        if pinned is None:
            # The static export applies the same lifecycle gate next and owns
            # this command's structured lifecycle diagnostics.
            catalog_result = _build_catalog(
                args, app_root=app_root, roots=roots, output_dir=frozen, allow_lifecycle_errors=True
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
        local_receipt=catalog_result.local_receipt if catalog_result else "",
        previous_local_receipt=catalog_result.previous_local_receipt if catalog_result else "",
        allow_lifecycle_errors=args.allow_lifecycle_errors,
    )
    try:
        result = export_static_site(docs, options)
    except StaticExportLifecycleError as exc:
        return _failure(
            args,
            summary="build blocked by lifecycle safety checks",
            diagnostics=tuple(
                diagnostic_from_message(
                    message,
                    severity="error",
                    rule_id="fura.lifecycle",
                    next_action="Fix lifecycle front matter or rerun with --allow-lifecycle-errors.",
                )
                for message in exc.errors
            ),
            data={
                "error_count": len(exc.errors),
                "warning_count": len(exc.warnings),
                "allow_lifecycle_errors": False,
            },
        )
    except StaticExportVisibilityError as exc:
        return _failure(
            args,
            summary="build blocked by public visibility leak",
            diagnostics=tuple(
                diagnostic_from_message(
                    finding.format(),
                    severity="error",
                    rule_id="fura.visibility_leak",
                    next_action=f"Remove the leaked {finding.boundary} content from public outputs.",
                )
                for finding in exc.report.findings
            ),
            data={
                "leak_count": len(exc.report.findings),
                "canary_count": len(exc.report.canaries),
                "scanned_artifacts": exc.report.scanned_artifacts,
            },
        )
    base = options.base_path or "/"
    diagnostics = ()
    if urlsplit(site_url).hostname in {"localhost", "127.0.0.1", "::1"}:
        diagnostics = (
            Diagnostic(
                severity="warning",
                rule_id="build.local_origin",
                message="This build uses a local address for canonical links and the sitemap.",
                next_action="Before publishing, rebuild with --base-url https://docs.example.com using your public URL.",
            ),
        )
    summary = (
        f"Built {result.page_count} pages + {result.sidecar_count} sidecars "
        f"to {result.output_dir} (base_path={base}, skipped={result.skipped_count}, "
        f"visibility={result.visibility_canary_count} canaries/"
        f"{result.visibility_scanned_artifacts} artifacts)"
    )
    return CommandResult(
        command=command_name(args),
        ok=True,
        diagnostics=diagnostics,
        summary=summary,
        terminal_lines=(summary, *(f"{d.message} {d.next_action}" for d in diagnostics)),
        data={
            "output_dir": result.output_dir,
            "page_count": result.page_count,
            "sidecar_count": result.sidecar_count,
            "asset_mounts": result.asset_mounts,
            "skipped_count": result.skipped_count,
            "base_path": base,
            "frozen_dir": frozen,
            "full": bool(args.full),
            "incremental": bool(args.incremental),
            "visibility_canary_count": result.visibility_canary_count,
            "visibility_scanned_artifacts": result.visibility_scanned_artifacts,
            "catalog": _catalog_data(catalog_result) if catalog_result else None,
        },
    )


def _failure(
    args: argparse.Namespace,
    *,
    summary: str,
    diagnostics: tuple[Diagnostic, ...],
    data: dict[str, Any],
) -> CommandResult:
    return CommandResult(
        command=command_name(args),
        ok=False,
        exit_code=ExitCode.VALIDATION_ERROR,
        summary=summary,
        diagnostics=diagnostics,
        data=data,
        terminal_lines=tuple(f"error: {item.message}" for item in diagnostics),
    )


def _build_reader(
    args: argparse.Namespace, *, app_root: Path, roots: ApplicationRoots
) -> CommandResult:
    from furatena.catalog.exceptions import ExportError
    from furatena.catalog.reader_export import export_reader
    from furatena.catalog.reader_teams import reader_output_name, reader_teams
    from furatena.catalog.static_export import export_urls

    if (
        args.output
        or args.incremental
        or args.frozen
        or args.catalog_only
        or args.release_feed
        or args.allow_lifecycle_errors
        or args.no_index_txt
        or roots.managed
        or roots.output != app_root
        or os.environ.get("FURA_FROZEN_DIR")
    ):
        raise ExportError(
            "Reader builds require a local, root-mounted application and fresh, "
            "isolated protected output under the application root. Remove public build options."
        )
    with export_urls(site_url=args.base_url, base_path=args.base_path) as (site_url, base_path):
        if base_path:
            raise ExportError(
                "Reader builds require a local, root-mounted application and fresh, "
                "isolated protected output under the application root. Remove public build options."
            )
        try:
            teams = reader_teams(args.team)
        except ValueError as error:
            raise ExportError(str(error)) from error
        count = export_reader(_docs_yaml(args), site_url=site_url, state=roots.state, teams=teams)
    output = app_root / reader_output_name(teams)
    return CommandResult(
        command=command_name(args),
        ok=True,
        summary=f"Built {count} reader pages to {output}. Authentication required.",
        data={
            "output_dir": output,
            "page_count": count,
            "audience": "reader",
            "requires_authentication": True,
            **({"teams": list(teams)} if teams else {}),
        },
    )


def configure(sub: Any) -> None:
    build = sub.add_parser("build", help="Build the deployable site (catalog + static HTML)")
    build.add_argument(
        "output",
        nargs="?",
        default=None,
        help="Site output directory (default FURA_OUTPUT_ROOT/public or APP_ROOT/public)",
    )
    build.add_argument(
        "--full", action="store_true", help="Rebuild everything instead of reusing unchanged pages"
    )
    build.add_argument(
        "--catalog-only",
        action="store_true",
        help="Write only the catalog that `fura serve --preview` reads (hosted images)",
    )
    build.add_argument(
        "--frozen",
        default=None,
        help="Render this existing catalog as-is instead of rebuilding one (default FURA_FROZEN_DIR)",
    )
    build.add_argument(
        "--audience",
        choices=("public", "reader"),
        default="public",
        help="Build public HTML or a protected reader snapshot requiring authenticated hosting",
    )
    build.add_argument(
        "--team",
        action="append",
        default=[],
        help="Reader membership to include in this exact edition (repeatable)",
    )
    build.add_argument("--base-path", help="Public path prefix (defaults to the base URL path)")
    build.add_argument(
        "--base-url",
        help="Public site URL or origin (defaults to FURA_BASE_URL or local preview)",
    )
    build.add_argument(
        "--release-feed", action="store_true", help="Publish rss.xml for dated public release notes"
    )
    build.add_argument("--no-index-txt", action="store_true")
    build.add_argument("--incremental", action="store_true", help="Rewrite only changed site files")
    build.add_argument("--workers", type=int, default=None, help="Parallel workers")
    build.add_argument(
        "--allow-lifecycle-errors",
        action="store_true",
        help="Build even when lifecycle safety checks find draft/private leaks",
    )
    build.add_argument("--json", action="store_true", help="Emit the standard command result JSON")
    build.set_defaults(handler=_run_build)


COMMAND = CommandModule("build", configure, CommandCategory.BUILD)
