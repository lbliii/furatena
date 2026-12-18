"""Install site update preferences or check and apply a release."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from furatena.catalog.exceptions import CatalogConfigError
from furatena.cli.commands._shared import CommandCategory, CommandModule
from furatena.cli.contracts import CommandResult


def _run(args: argparse.Namespace) -> CommandResult:
    import os

    import yaml

    from furatena.catalog import site_upgrade as upgrade

    if args.config or args.autodoc_config:
        raise CatalogConfigError(
            "Use --app-root with the site's standard docs.yaml and autodoc config."
        )
    if args.local and not args.enable:
        raise CatalogConfigError("Use --local with --enable for a self-hosted scheduler.")
    if args.rollout and not (args.apply or args.scheduled):
        raise CatalogConfigError("Use --rollout with --apply or --scheduled.")
    configured = args.app_root or os.environ.get("FURA_APP_ROOT")
    app = Path(configured).expanduser().resolve() if configured else Path.cwd()
    if not configured and not (app / "docs.yaml").is_file() and (app / "app/docs.yaml").is_file():
        app /= "app"
    scheduled = args.scheduled or args.prepare_pr
    if args.to and (scheduled or args.enable):
        raise CatalogConfigError("Use --to with a manual check or --apply.")
    try:
        site = upgrade.Site.open(app)
        if args.enable:
            data = upgrade.configure(site, args.enable, local=args.local)
            summary = f"Furatena updates are {args.enable}. The site remains on {site.version}."
            if data["files"]:
                summary += " Commit " + " and ".join(data["files"]) + "."
            if args.enable != "pinned":
                if args.local:
                    summary += " Schedule fura upgrade --scheduled in your deployment checkout."
                else:
                    summary += " Run Furatena updates on GitHub or wait for the daily check. Allow workflow PRs."
                    if args.enable == "automatic":
                        summary += " Set FURA_UPGRADE_TOKEN for automatic patch merges. Without it, review the PR."
        else:
            data = upgrade.plan(
                site, target=args.to, scheduled=scheduled, prepare_pr=args.prepare_pr
            )
            target = data.get("target")
            if not target:
                summary = f"Keeping Furatena {site.version}. " + (
                    "No update scheduled." if data["action"] == "pinned" else "Already current."
                )
            else:
                summary = (
                    f"Furatena {site.version} → {target} ({data['change']}, {data['action']})."
                )
                if data["overrides"]:
                    summary += (
                        " Review custom presentation files: "
                        + ", ".join(data["overrides"][:5])
                        + "."
                    )
                if args.apply and data["requires_explicit_target"] and not args.to:
                    raise CatalogConfigError(
                        f"{summary} Review compatibility before running fura upgrade --apply --to {target}."
                    )
                if (
                    args.apply
                    or args.prepare_pr
                    or (args.scheduled and data["action"] == "automatic")
                ):
                    upgrade.apply(site, target, hook=args.rollout)
                    data["applied"] = True
                    summary += " Verified the release and rebuilt frozen/ and public/."
                    if args.rollout:
                        summary += " Deployment health verified."
                    elif not args.prepare_pr:
                        summary += " Deploy public/ or use uv run to start the upgraded site."
                else:
                    summary += f" To approve, run fura upgrade --apply --to {target}."
    except CatalogConfigError:
        raise
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise CatalogConfigError(
            "Cannot upgrade this site. Check pyproject.toml, docs.yaml, update policy and file permissions."
        ) from exc
    return CommandResult(command="upgrade", ok=True, summary=summary, data=data)


def configure(sub: Any) -> None:
    parser = sub.add_parser(
        "upgrade", help="Check for Furatena releases, opt in to updates or rebuild a site"
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--enable",
        choices=("automatic", "review", "pinned"),
        nargs="?",
        const="automatic",
        help="Set an update policy and install the GitHub workflow unless pinned or local",
    )
    actions.add_argument(
        "--disable",
        dest="enable",
        action="store_const",
        const="pinned",
        help="Pause scheduled updates at the current version",
    )
    actions.add_argument(
        "--apply",
        action="store_true",
        help="Validate, update the project pin and lock, and rebuild",
    )
    actions.add_argument(
        "--scheduled",
        action="store_true",
        help="Apply only automatic local patches, respecting site policy",
    )
    actions.add_argument(
        "--prepare-pr",
        action="store_true",
        help="Build a candidate in a disposable GitHub checkout under the site's policy",
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="Save preferences for a local scheduler without installing a GitHub workflow",
    )
    parser.add_argument(
        "--to",
        metavar="X.Y.Z",
        help="Select an exact newer release, required for custom themes or possible breaking changes",
    )
    parser.add_argument(
        "--rollout",
        type=Path,
        metavar="EXECUTABLE",
        help="Run a managed deploy, health and rollback adapter",
    )
    parser.add_argument("--json", action="store_true", help="Emit the standard command result JSON")
    parser.set_defaults(handler=_run)


COMMAND = CommandModule("upgrade", configure, CommandCategory.START)
