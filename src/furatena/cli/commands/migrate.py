"""migrate command parser and execution."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from furatena.cli.commands._shared import (
    CommandCategory,
    CommandModule,
    _app_root,
    _autodoc_config,
    _docs_yaml,
    _ensure_pythonpath,
    _finish_result,
    _json_output,
    _repo_for_app,
)
from furatena.cli.commands.check import _content_rule_id
from furatena.cli.contracts import (
    CommandResult,
    Diagnostic,
    ExitCode,
    command_name,
    diagnostic_from_message,
)


def _run_migrate(args: argparse.Namespace) -> None:
    _ensure_pythonpath()
    sys.path.insert(0, str(_app_root(args)))
    from furatena.catalog.config import load_docs_config
    from furatena.catalog.migrate import (
        migrate_mdx_paths,
        migrate_mounts,
        remediate_mdx_paths_safely,
    )

    if getattr(args, "hugo", None):
        _run_hugo_migrate(args)
        return

    if args.config:
        _run_config_migrations(args)
        return
    if args.report:
        result = _run_migration_report(args)
        if _json_output(args):
            _finish_result(result, json_output=True)
            return
        from furatena.catalog.migrate import render_migration_report

        print(render_migration_report(result.data["migration_report"]))
        if result.exit_code:
            raise SystemExit(int(result.exit_code))
        return

    config = load_docs_config(_docs_yaml(args))
    mounts = config.mounts
    if args.apply_safe:
        paths = [Path(path).expanduser().resolve() for path in args.paths]
        if not paths:
            paths = [
                path
                for mount in mounts
                if mount.content_root.is_dir()
                for path in sorted(mount.content_root.rglob("*.mdx"))
            ]
        remediations = remediate_mdx_paths_safely(paths, write=not args.dry_run)
        manual = [item for item in remediations if not item.safe]
        diagnostics = tuple(
            Diagnostic(
                severity="warning",
                source_path=str(item.source_path),
                message=item.reason,
                rule_id="fura.migration.remediation.manual",
                next_action="Assign an owner and resolve this source-specific blocker manually.",
            )
            for item in manual
        )
        exit_code = ExitCode.WARNING if manual else ExitCode.SUCCESS
        result = CommandResult(
            command=command_name(args),
            ok=not manual,
            exit_code=exit_code,
            summary=(
                f"safe migration remediation processed {len(remediations)} source(s): "
                f"{sum(item.status == 'applied' for item in remediations)} applied, "
                f"{sum(item.status == 'planned' for item in remediations)} planned, "
                f"{sum(item.status == 'unchanged' for item in remediations)} unchanged, "
                f"{len(manual)} manual"
            ),
            diagnostics=diagnostics,
            data={
                "apply_safe": True,
                "dry_run": bool(args.dry_run),
                "source_preservation": "required",
                "overwrite_existing": False,
                "count": len(remediations),
                "manual_count": len(manual),
                "remediations": [item.to_dict() for item in remediations],
            },
            terminal_lines=(
                *(
                    f"{item.status}: {item.source_path} -> {item.target_path}: {item.reason}"
                    for item in remediations
                ),
                f"manual blockers: {len(manual)}",
            ),
        )
        _finish_result(result, json_output=_json_output(args))
        return
    write = not args.dry_run
    remove_source = not args.keep_mdx

    if args.paths:
        paths = [Path(p).resolve() for p in args.paths]
        reports = migrate_mdx_paths(paths, write=write, remove_source=remove_source)
    else:
        reports = migrate_mounts(mounts, write=write, remove_source=remove_source)

    if not reports:
        if _json_output(args):
            _finish_result(
                CommandResult(
                    command=command_name(args),
                    ok=True,
                    summary="no MDX files found",
                    data={
                        "reports": [],
                        "count": 0,
                        "dry_run": bool(args.dry_run),
                        "keep_mdx": bool(args.keep_mdx),
                    },
                ),
                json_output=True,
            )
            return
        print("No MDX files found.")
        return

    errors = 0
    diagnostics: list[Diagnostic] = []
    report_payloads: list[dict[str, object]] = []
    for report in reports:
        report_payloads.append(
            {
                "source_path": report.source_path,
                "target_path": report.target_path,
                "changed": report.changed,
                "written": report.written,
                "removed_source": report.removed_source,
                "unmigrated_components": report.unmigrated_components,
                "warning_count": len(report.warnings) + len(report.unmigrated_components),
                "error_count": len(report.errors),
            }
        )
        if report.errors:
            errors += 1
            diagnostics.extend(
                Diagnostic(
                    severity="error",
                    source_path=str(report.source_path),
                    message=message,
                    rule_id="fura.migrate",
                    next_action="Fix the source path or MDX input and rerun fura migrate.",
                )
                for message in report.errors
            )
            if _json_output(args):
                continue
            for message in report.errors:
                print(f"error: {report.source_path}: {message}")
            continue
        if not report.changed and not report.written:
            if _json_output(args):
                continue
            print(f"skip {report.source_path} (already canonical)")
            continue
        status = "would write" if not write else "migrated"
        if not _json_output(args):
            print(f"{status} {report.source_path} -> {report.target_path}")
        for component in report.unmigrated_components:
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    source_path=str(report.source_path),
                    message=f"unmigrated JSX component {component}",
                    rule_id="fura.migrate.unmigrated_component",
                    next_action="Replace or manually port the remaining JSX component.",
                )
            )
            if not _json_output(args):
                print(f"warning: {report.source_path}: unmigrated JSX component {component}")
        for message in report.warnings:
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    source_path=str(report.source_path),
                    message=message,
                    rule_id="fura.migrate",
                    next_action="Review the migrated markdown output.",
                )
            )
            if not _json_output(args):
                print(f"warning: {report.source_path}: {message}")

    if _json_output(args):
        _finish_result(
            CommandResult(
                command=command_name(args),
                ok=errors == 0,
                exit_code=ExitCode.VALIDATION_ERROR if errors else ExitCode.SUCCESS,
                summary=f"processed {len(reports)} MDX migration report(s)",
                diagnostics=tuple(diagnostics),
                data={
                    "reports": report_payloads,
                    "count": len(reports),
                    "changed_count": sum(1 for report in reports if report.changed),
                    "written_count": sum(1 for report in reports if report.written),
                    "dry_run": bool(args.dry_run),
                    "keep_mdx": bool(args.keep_mdx),
                },
            ),
            json_output=True,
        )
        return
    if errors:
        raise SystemExit(1)


def _run_migration_report(args: argparse.Namespace) -> CommandResult:
    from furatena.catalog.check import check_catalog
    from furatena.catalog.config import load_docs_config
    from furatena.catalog.migrate import build_migration_report
    from furatena.catalog.registry import CatalogRegistry
    from furatena.catalog.theme import DocsTheme
    from furatena.catalog.views import ViewRegistry

    app_root = _app_root(args)
    repo = _repo_for_app(app_root)
    config = load_docs_config(_docs_yaml(args))
    theme = DocsTheme.from_docs_config(config)
    registry = CatalogRegistry(
        config.mounts,
        repo_root=repo,
        app_root=app_root,
        rewrites_path=config.rewrites_path,
        inventories_path=config.inventories_path,
        catalog_identity=config.identity.to_meta(),
        autodoc=False,
        autodoc_config=_autodoc_config(args, repo),
        include_private=True,
    )
    views = ViewRegistry(config)
    errors, warnings = check_catalog(
        registry,
        views=views,
        docs=config,
        theme=theme,
        strict_views=False,
        strict_edition_links=False,
        inventory_store=registry.inventory_store,
    )
    diagnostics = [
        diagnostic_from_message(
            message,
            severity="error",
            rule_id=_content_rule_id(message, dcp_errors=[]),
            next_action="Fix this migration blocker before switching platforms.",
        )
        for message in errors
    ]
    diagnostics.extend(
        diagnostic_from_message(
            message,
            severity="warning",
            rule_id=_content_rule_id(message, dcp_errors=[]),
            next_action="Review this migration risk before switching platforms.",
        )
        for message in warnings
    )
    for mount in registry.source_health()["mounts"]:
        if mount["loaded"]:
            continue
        index_error = mount["index"].get("error") or {}
        detail = str(index_error.get("message") or "catalog shard did not load")
        diagnostics.append(
            Diagnostic(
                severity="error",
                source_path=f"mount:{mount['id']}",
                message=f"migration source mount is unavailable: {detail}",
                rule_id="fura.migration.source_unavailable",
                next_action=(
                    "Fix the mount source or format configuration, then rerun the migration report."
                ),
            )
        )
    report = build_migration_report(registry, diagnostics=tuple(diagnostics))
    finding_diagnostics = tuple(
        Diagnostic(
            severity=str(finding["severity"]),
            source_path=str(finding["source_path"]),
            line=finding.get("line"),
            message=str(finding["message"]),
            rule_id=str(finding.get("rule_id") or "fura.migration.report"),
            next_action=str(finding["next_action"]),
        )
        for finding in report["findings"]
        if finding["severity"] in {"error", "warning"}
    )
    summary = report["summary"]
    exit_code = ExitCode.VALIDATION_ERROR if summary["error_count"] else ExitCode.SUCCESS
    return CommandResult(
        command=command_name(args),
        ok=exit_code == ExitCode.SUCCESS,
        exit_code=exit_code,
        summary=(
            "migration report completed with "
            f"{summary['error_count']} error(s), "
            f"{summary['warning_count']} warning(s), "
            f"{summary['info_count']} info"
        ),
        diagnostics=finding_diagnostics,
        data={
            "migration_report": report,
            "report": True,
            "dry_run": True,
            "include_private": True,
        },
    )


def _run_hugo_migrate(args: argparse.Namespace) -> None:
    from furatena.catalog.migrate.hugo import (
        build_hugo_dry_run_report,
        import_hugo_site,
        render_hugo_dry_run_markdown,
        run_hugo_build,
        write_hugo_dry_run_report,
    )

    source_dir = Path(args.hugo).expanduser().resolve()
    output_dir = (
        Path(args.output or (source_dir.parent / f"{source_dir.name}-furatena"))
        .expanduser()
        .resolve()
    )
    locales_arg = getattr(args, "locales", None)
    locales = (
        tuple(item.strip() for item in locales_arg.split(",") if item.strip())
        if locales_arg
        else None
    )
    try:
        result = import_hugo_site(
            source_dir,
            output_dir,
            locales=locales,
            hugo_link_map=Path(args.hugo_link_map).expanduser()
            if getattr(args, "hugo_link_map", None)
            else None,
            hugo_sitemaps=tuple(
                Path(item).expanduser() for item in getattr(args, "hugo_sitemap", ()) or ()
            ),
            hugo_public=Path(args.hugo_public).expanduser()
            if getattr(args, "hugo_public", None)
            else None,
            section=getattr(args, "section", None),
            fallback_to_default=not bool(getattr(args, "no_fallback", False)),
            include_drafts=bool(getattr(args, "include_drafts", False)),
            dry_run=bool(args.dry_run),
        )
    except (ValueError, OSError) as exc:
        raise SystemExit(f"Hugo migration failed: {exc}") from exc
    build_metrics = None
    build_output_dir = None
    if bool(getattr(args, "build", False)) and not args.dry_run:
        build_output_dir = Path(args.build_output or (output_dir / "public")).expanduser().resolve()
        build_metrics = run_hugo_build(output_dir, build_output_dir)
    report = build_hugo_dry_run_report(
        result,
        build_metrics=build_metrics,
        build_output_dir=build_output_dir,
    )
    report_dir = Path(args.report_dir or output_dir).expanduser().resolve()
    md_path, json_path = write_hugo_dry_run_report(report, report_dir)
    if _json_output(args):
        _finish_result(
            CommandResult(
                command=command_name(args),
                ok=True,
                exit_code=ExitCode.SUCCESS,
                summary=f"imported Hugo site {result.site.title} ({len(result.selected_locales)} locale(s))",
                data={
                    "report": report,
                    "report_md": str(md_path),
                    "report_json": str(json_path),
                },
            ),
            json_output=True,
        )
        return
    print(render_hugo_dry_run_markdown(report))
    print(f"Reports written to: {md_path} and {json_path}")


def _run_config_migrations(args: argparse.Namespace) -> None:
    from furatena.catalog.migrate.config import ConfigMigrationError, migrate_config

    app_root = _app_root(args)
    try:
        results = migrate_config(
            app_root,
            docs_yaml=app_root / "docs.yaml",
            target_version=args.to_version,
            write=not args.dry_run,
        )
    except ConfigMigrationError as exc:
        raise SystemExit(f"migrate failed: {exc}") from exc
    if _json_output(args):
        _finish_result(
            CommandResult(
                command=command_name(args),
                ok=True,
                summary=f"processed {len(results)} configuration migration(s)",
                data={
                    "config": True,
                    "dry_run": bool(args.dry_run),
                    "migrations": [item.to_dict() for item in results],
                },
            ),
            json_output=True,
        )
        return
    for item in results:
        files = ", ".join([*item.changed, *(f"removed {name}" for name in item.removed)])
        print(f"{item.status} {item.migration} ({item.version})" + (f": {files}" if files else ""))


def configure(sub: Any) -> None:
    migrate = sub.add_parser("migrate", help="Lower MDX JSX to Patitas directives")
    migrate.add_argument("paths", nargs="*", help="Optional .mdx files")
    mode = migrate.add_mutually_exclusive_group()
    mode.add_argument(
        "--report",
        action="store_true",
        help="Report migration readiness risks without writing files",
    )
    mode.add_argument(
        "--hugo",
        metavar="DIR",
        help="Import a Hugo documentation site and emit a migration dry-run report",
    )
    mode.add_argument(
        "--apply-safe",
        action="store_true",
        help="Create reversible canonical siblings only for conflict-free MDX conversions",
    )
    migrate.add_argument("--output", help="Target directory for imported Furatena project (--hugo)")
    migrate.add_argument("--locales", help="Comma-separated locale codes to import (--hugo)")
    migrate.add_argument(
        "--section", help="Optional content subdirectory to import, e.g. docs (--hugo)"
    )
    migrate.add_argument(
        "--build", action="store_true", help="Run Furatena static export after Hugo import"
    )
    migrate.add_argument(
        "--build-output", help="Output directory for static export (--hugo --build)"
    )
    migrate.add_argument(
        "--hugo-link-map",
        help="JSON map of unresolved source paths to reviewed local or HTTPS destinations",
    )
    migrate.add_argument(
        "--hugo-public", help="Existing Hugo public directory for verifying source-hosted links"
    )
    migrate.add_argument(
        "--hugo-sitemap",
        action="append",
        metavar="FILE",
        help="Local XML sitemap of source URLs for missing pages (repeatable, no network access)",
    )
    migrate.add_argument("--report-dir", help="Directory for dry-run-report.{md,json} (--hugo)")
    migrate.add_argument(
        "--no-fallback", action="store_true", help="Disable default-language fallback (--hugo)"
    )
    migrate.add_argument(
        "--include-drafts", action="store_true", help="Include Hugo draft pages (--hugo)"
    )
    migrate.add_argument(
        "--config",
        action="store_true",
        help="Apply versioned configuration migrations, such as inlining mounts.yaml into docs.yaml",
    )
    migrate.add_argument(
        "--to-version",
        default=None,
        metavar="VERSION",
        help="With --config, apply only migrations introduced up to this Furatena version",
    )
    migrate.add_argument("--dry-run", action="store_true")
    migrate.add_argument("--keep-mdx", action="store_true")
    migrate.add_argument(
        "--json", action="store_true", help="Emit the standard command result JSON"
    )
    migrate.set_defaults(handler=_run_migrate)


COMMAND = CommandModule("migrate", configure, CommandCategory.AUTHOR)
