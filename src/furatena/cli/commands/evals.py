"""evals command parser and execution."""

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
from furatena.cli.contracts import CommandResult, Diagnostic, ExitCode, command_name


def _site_result(args: argparse.Namespace) -> CommandResult:
    from furatena.catalog.site_evals import SiteOptions, run_site_evals

    try:
        if (
            not args.questions
            or args.include_private
            or args.retrieval_thresholds
            or args.approve_retrieval_regression
        ):
            raise ValueError(
                "Use --questions for public site checks without packaged policy overrides."
            )
        options = SiteOptions(
            public_dir=args.public_dir,
            preview=args.preview,
            reader=args.reader,
            filters=tuple(args.category),
            reviewed=tuple(args.run_reviewed),
            baseline=args.baseline,
            search_path=args.search_path or SiteOptions.search_path,
            result_selector=args.result_selector or SiteOptions.result_selector,
            empty_selector=args.empty_selector or SiteOptions.empty_selector,
        )
        report = run_site_evals(args.questions, options)
    except (ValueError, OSError) as error:
        message = f"{args.questions or 'evals'}: {error}"
        return CommandResult(
            "evals",
            False,
            ExitCode.CONFIG_ERROR,
            message,
            (Diagnostic("error", message, rule_id="fura.evals.input"),),
        )
    lines = []
    diagnostics = []
    for name, counts in report["coverage"].items():
        lines.append(f"{name}: " + ", ".join(f"{count} {label}" for label, count in counts.items()))
    for row in report["site_cases"]:
        expected = row.get("targets", "abstention")
        lines.append(f"{row['id']} ({row['edition']}) {row['question']} — expected {expected}")
        for key, check in row["checks"].items():
            source = row.get("example" if key == "example" else "source", str(args.questions))
            detail = f"{source} {key}: {check['status']} {check.get('url', '')} {check.get('reason', '')}".strip()
            lines.append(detail)
            if check.get("passage"):
                lines.append(f"Rank {check['rank']} · {check['revision']} · {check['passage']}")
            if row.get("before"):
                lines.append(f"Previously: {row['before'].get(key, 'unavailable')}")
            if check["status"] == "failed" or (check["required"] and check["status"] == "skipped"):
                diagnostics.append(
                    Diagnostic(
                        "error",
                        detail,
                        rule_id=f"fura.evals.{key}",
                        source_path=source,
                        line=check.get("line"),
                    )
                )
    ok = report["ok"]
    return CommandResult(
        "evals",
        ok,
        ExitCode.SUCCESS if ok else ExitCode.VALIDATION_ERROR,
        "Site questions passed" if ok else "Site questions failed or required evidence is missing",
        tuple(diagnostics),
        data=report,
        terminal_lines=(*lines, "Required evidence is missing or a check failed.")
        if not ok
        else tuple(lines),
    )


def _run_evals(args: argparse.Namespace) -> CommandResult | None:
    if any(
        (
            args.questions,
            args.preview,
            args.public_dir,
            args.reader,
            args.search_path,
            args.result_selector,
            args.empty_selector,
            args.run_reviewed,
            args.baseline,
        )
    ):
        return _site_result(args)
    _ensure_pythonpath()
    sys.path.insert(0, str(_app_root(args)))
    from furatena.catalog.agent_evals import run_agent_evaluations
    from furatena.catalog.docs_app import DocsApp
    from furatena.catalog.retrieval_metrics import load_retrieval_thresholds
    from furatena.catalog.runtime import ServeConfig, ServeMode

    app_root = _app_root(args)
    repo_root = _repo_for_app(app_root)
    docs = DocsApp.from_paths(
        _docs_yaml(args),
        repo_root=repo_root,
        autodoc_config=_autodoc_config(args, repo_root),
        autodoc=not args.no_autodoc,
        serve=ServeConfig(ServeMode.AUTHOR, None, False, False),
        workers=args.workers,
    )
    thresholds = load_retrieval_thresholds(
        path=Path(args.retrieval_thresholds).expanduser().resolve()
        if args.retrieval_thresholds
        else None
    )
    report = run_agent_evaluations(
        docs,
        include_private=args.include_private,
        categories=args.category,
        retrieval_thresholds=thresholds,
        retrieval_regression_approval=args.approve_retrieval_regression,
    )
    fail_count = int(report["fail_count"])
    diagnostics = tuple(
        Diagnostic(
            severity="error",
            message=result["message"],
            source_path=result["id"],
            rule_id=f"fura.evals.{result['category']}",
            next_action="Inspect the observed and expected eval data, then fix retrieval or MCP metadata.",
        )
        for result in report["results"]
        if result["status"] == "fail"
    ) + tuple(
        Diagnostic(
            severity="error",
            message=finding,
            source_path="retrieval-thresholds",
            rule_id="fura.evals.retrieval_regression",
            next_action=(
                "Restore the retrieval metric or rerun with "
                "--approve-retrieval-regression and a recorded reason."
            ),
        )
        for finding in report["retrieval_metrics"]["regressions"]
        if not report["retrieval_metrics"]["ok"]
    )
    exit_code = ExitCode.VALIDATION_ERROR if fail_count else ExitCode.SUCCESS
    coverage = ""
    if not report["retrieval_metrics"]["applicable"]:
        coverage = ". No known-answer questions ran. Supply --questions FILE to check your site."
    result = CommandResult(
        command=command_name(args),
        ok=fail_count == 0,
        exit_code=exit_code,
        summary=(
            f"agent evals completed with {report['pass_count']} pass(es), "
            f"{report['fail_count']} failure(s), and {report['skip_count']} skip(s){coverage}"
        ),
        diagnostics=diagnostics,
        data=report,
    )
    if _json_output(args):
        _finish_result(result, json_output=True)
        return
    print(result.summary)
    for item in report["results"]:
        print(f"{item['status']}: {item['id']} - {item['message']}")
    if not report["retrieval_metrics"]["ok"]:
        for finding in report["retrieval_metrics"]["regressions"]:
            print(f"fail: retrieval-regression - {finding}")
    if fail_count:
        raise SystemExit(int(exit_code))


def configure(sub: Any) -> None:
    evals = sub.add_parser(
        "evals", help="Run deterministic agent retrieval and tool-selection evals"
    )
    evals.add_argument(
        "--category",
        action="append",
        default=[],
        help="Run one eval category or case id; may be repeated",
    )
    evals.add_argument(
        "--include-private", action="store_true", help="Exercise include-private author MCP evals"
    )
    evals.add_argument("--no-autodoc", action="store_true", help="Skip autodoc slice")
    evals.add_argument("--workers", type=int, default=None, help="Parallel index workers")
    evals.add_argument(
        "--retrieval-thresholds",
        default=None,
        help="Path to a retrieval threshold policy JSON file",
    )
    evals.add_argument(
        "--approve-retrieval-regression",
        metavar="REASON",
        default=None,
        help="Explicitly approve threshold regressions with a recorded reason",
    )
    evals.add_argument("--json", action="store_true", help="Emit the standard command result JSON")
    evals.add_argument(
        "--questions",
        type=Path,
        help="Version 1 site question JSON. Use --category to select case IDs.",
    )
    evals.add_argument(
        "--preview",
        default="",
        help="Trusted browser preview base URL. Requires Playwright and Chromium.",
    )
    evals.add_argument(
        "--public-dir",
        type=Path,
        help="Check direct heading links in this static output directory.",
    )
    evals.add_argument(
        "--reader", default="", help="Anonymous public MCP reader origin for cited answers."
    )
    evals.add_argument(
        "--search-path", help="Site-relative search URL with {question} and optional {edition}."
    )
    evals.add_argument("--result-selector", help="First search result link selector.")
    evals.add_argument("--empty-selector", help="Visible explicit no-results indicator selector.")
    evals.add_argument(
        "--run-reviewed",
        type=Path,
        action="append",
        default=[],
        help="Execute Python examples in this trusted file only. Repeatable. Not sandboxed.",
    )
    evals.add_argument(
        "--baseline", type=Path, help="Compare with a prior site evaluation JSON report."
    )
    evals.set_defaults(handler=_run_evals)


COMMAND = CommandModule("evals", configure, CommandCategory.AGENTS)
