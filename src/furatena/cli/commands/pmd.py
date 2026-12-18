"""Experimental Portable Markdown export."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from furatena.cli.commands._shared import (
    CommandCategory,
    CommandModule,
    _app_root,
    _autodoc_config,
    _docs_yaml,
    _repo_for_app,
)
from furatena.cli.contracts import CommandResult, Diagnostic, ExitCode


def _run_pmd(args: argparse.Namespace) -> CommandResult:
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.pmd_export import PMDReviewRequired, export_pmd
    from furatena.catalog.runtime import ServeConfig, ServeMode

    app = _app_root(args)
    repo = _repo_for_app(app)
    frozen = args.frozen.expanduser().resolve() if args.frozen else None
    output = args.output.expanduser().absolute() if args.output else app / "public" / "pmd"
    docs = DocsApp.from_paths(
        _docs_yaml(args),
        repo_root=repo,
        autodoc_config=_autodoc_config(args, repo),
        autodoc=not args.no_autodoc,
        serve=ServeConfig(ServeMode.PREVIEW if frozen else ServeMode.AUTHOR, frozen, True, False),
    )
    try:
        result = export_pmd(
            docs.catalog,
            output,
            page=args.page,
            collection=args.collection,
            base_url=args.base_url,
            font=args.font.expanduser() if args.font else None,
            strict=args.strict,
        )
    except (OSError, ValueError) as exc:
        message = f"PMD export failed: {exc}"
        return CommandResult(
            command="pmd",
            ok=False,
            exit_code=ExitCode.WARNING
            if isinstance(exc, PMDReviewRequired)
            else ExitCode.CONFIG_ERROR,
            summary=message,
            diagnostics=(
                Diagnostic(
                    "warning" if isinstance(exc, PMDReviewRequired) else "error",
                    message,
                    rule_id="fura.pmd",
                ),
            ),
        )
    summary = f"Exported {len(result.paths)} Portable Markdown document(s) to {output}"
    return CommandResult(
        command="pmd",
        ok=True,
        summary=summary,
        data={"output_dir": output, "paths": result.paths, "node_count": len(result.paths)},
        diagnostics=tuple(
            Diagnostic("warning", note, rule_id="fura.pmd") for note in result.warnings
        ),
        terminal_lines=(summary, *result.warnings),
    )


def configure(sub: Any) -> None:
    parser = sub.add_parser("pmd", help="Export public pages as Portable Markdown (experimental)")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--page", help="Public page URL or slug")
    scope.add_argument("--collection", help="Public collection, section or mount")
    parser.add_argument(
        "output", type=Path, nargs="?", help="New directory (default app/public/pmd)"
    )
    parser.add_argument("--base-url", default="", help="Public site URL for resolving links")
    parser.add_argument("--font", type=Path, help="Embed a TrueType font for PMD viewers")
    parser.add_argument(
        "--strict", action="store_true", help="Write nothing on conversion warnings"
    )
    parser.add_argument(
        "--frozen", type=Path, help="Use a frozen catalog instead of current sources"
    )
    parser.add_argument("--no-autodoc", action="store_true", help="Skip autodoc slice")
    parser.add_argument("--json", action="store_true", help="Emit the standard command result JSON")
    parser.set_defaults(handler=_run_pmd)


COMMAND = CommandModule("pmd", configure, CommandCategory.BUILD)
