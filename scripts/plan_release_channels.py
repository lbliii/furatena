"""Preview discovery and retirement from a complete, public pilot inventory. Never write it."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timedelta
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Remove duplicate JSON keys before previewing a release plan.")
    return obj


def _fields(obj: Any, required: str, optional: str = "") -> None:
    keys = set(required.split())
    if not isinstance(obj, dict) or not keys <= obj.keys() <= keys.union(optional.split()):
        raise ValueError(
            f"Check the pilot fields. Required fields are {required}. Optional fields are {optional or 'none'}."
        )


def _id(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value):
        raise ValueError(
            "Use a nonempty identifier with letters, digits, dots, underscores or hyphens."
        )


def _time(value: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("Supply a UTC timestamp ending in Z for each cutoff and build.")
    return datetime.fromisoformat(value)


def _collections(
    groups: dict[str, list[str]], policies: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Preserve distinct pins across consumers and account for missing public products."""
    if not isinstance(groups, dict):
        raise ValueError("Provide named collections as a map of product lists.")
    plans = {}
    for name, members in groups.items():
        _id(name)
        if not isinstance(members, list):
            raise ValueError(
                f"Specify the list of requested public products for collection {name}."
            )
        for member in members:
            _id(member)
        sources: dict[str, list[str]] = {}
        missing = []
        for product in sorted(set(members)):
            if product not in policies:
                missing.append(product)
                continue
            for target in policies[product]["context"].values():
                sources.setdefault(target, []).append(product)
        plans[name] = {
            "sources": sources,
            "missing_products": missing,
            "complete_inventory": not missing,
        }
    return plans


def preview(data: dict[str, Any]) -> dict[str, Any]:
    """Resolve one current snapshot per product, then walk all retained dependency pins."""
    _fields(data, "as_of products", "collections")
    cutoff = _time(data["as_of"])
    products: dict[str, Any] = data["products"]
    if not isinstance(products, dict) or not products:
        raise ValueError("Supply at least one product in the public pilot inventory.")
    snapshots: dict[str, dict[str, Any]] = {}
    reasons: dict[str, set[str]] = {}
    pins: dict[str, list[str]] = {}
    policies: dict[str, dict[str, Any]] = {}
    for product, policy in sorted(products.items()):
        _id(product)
        _fields(policy, "owner latest nightly_days releases snapshots")
        _id(policy["owner"])
        if policy["latest"] not in ("stable", "nightly", "dev"):
            raise ValueError(f"Choose stable, nightly or dev for the latest channel of {product}.")
        for field in ("nightly_days", "releases"):
            count = policy[field]
            if type(count) is not int or not 0 <= count <= 100000:
                raise ValueError(f"Set {product} {field} to an integer from zero through 100000.")
        builds: dict[str, Any] = policy["snapshots"]
        if not isinstance(builds, dict):
            raise ValueError(f"Provide a map of immutable build identifiers for product {product}.")
        channels: dict[str, dict[datetime, str]] = {"dev": {}, "nightly": {}, "stable": {}}
        for version, build in builds.items():
            _id(version)
            key = f"{product}@{version}"
            _fields(build, "channel at passed", "requires hold")
            when = _time(build["at"])
            channel = build["channel"]
            if (
                not isinstance(channel, str)
                or channel not in channels
                or when > cutoff
                or when in channels[channel]
            ):
                raise ValueError(
                    f"Check the channel and unique UTC build time through the cutoff for {key}."
                )
            channels[channel][when] = key
            if type(build["passed"]) is not bool or not isinstance(build.get("requires", {}), dict):
                raise ValueError(
                    f"Supply a boolean check result and exact dependency map for {key}."
                )
            snapshots[key] = build
            reasons[key] = set()
            if "hold" in build:
                _id(build["hold"])
                reasons[key].add(f"hold:{build['hold']}")
            pins[key] = []
            for dependency, target in sorted(build.get("requires", {}).items()):
                _id(dependency)
                _id(target)
                pins[key].append(f"{dependency}@{target}")
        heads = {}
        held_back = {}
        for channel, history in channels.items():
            passed = [
                (at, key)
                for at, key in sorted(history.items(), reverse=True)
                if snapshots[key]["passed"]
            ]
            if history and not snapshots[history[max(history)]]["passed"]:
                held_back[channel] = history[max(history)]
            if not passed:
                continue
            heads[channel] = passed[0][1]
            reasons[heads[channel]].add(f"head:{channel}")
            for index, (at, key) in enumerate(passed):
                if channel == "stable" and index < policy["releases"]:
                    reasons[key].add("release window")
                if channel == "nightly" and cutoff - at < timedelta(days=policy["nightly_days"]):
                    reasons[key].add("nightly window")
        latest = policy["latest"]
        if latest not in heads:
            raise ValueError(
                f"No passing {latest} for {product}. Restore a verified snapshot before promotion."
            )
        policies[product] = {
            "owner": policy["owner"],
            "latest": heads[latest],
            "channel": latest,
            "heads": heads,
            "failed_heads": held_back,
        }

    for source, targets in pins.items():
        for target in targets:
            if (
                target not in snapshots
                or not snapshots[target]["passed"]
                or _time(snapshots[target]["at"]) > _time(snapshots[source]["at"])
            ):
                raise ValueError(
                    f"Resolve the missing, failed or later dependency {target} pinned by {source}."
                )
    try:
        order = list(TopologicalSorter(pins).static_order())
    except CycleError as exc:
        raise ValueError(
            "Remove circular snapshot dependencies before reviewing the release plan."
        ) from exc

    # A retained consumer protects its exact dependencies, including indirect ones.
    for key in reversed(order):
        if reasons[key]:
            for target in pins[key]:
                reasons[target].add(f"required by {key}")

    for policy in policies.values():
        pending = [policy["latest"]]
        context: dict[str, str] = {}
        while pending:
            key = pending.pop()
            product = key.split("@")[0]
            if product in context:
                if context[product] != key:
                    raise ValueError(
                        f"Resolve conflicting pins for {product} under {policy['latest']} before discovery."
                    )
                continue
            context[product] = key
            pending.extend(pins[key])
        policy["context"] = context
    return {
        "as_of": data["as_of"],
        "products": policies,
        "collections": _collections(data.get("collections", {}), policies),
        "retained": {key: sorted(why) for key, why in reasons.items() if why},
        "archive_review": sorted(
            key for key, why in reasons.items() if not why and snapshots[key]["passed"]
        ),
        "failed": sorted(key for key, build in snapshots.items() if not build["passed"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    args = parser.parse_args()
    try:
        result = preview(
            json.loads(args.inventory.read_text(encoding="utf-8"), object_pairs_hook=_unique)
        )
    except (ValueError, OSError) as exc:
        parser.error(f"Fix the pilot inventory at {args.inventory}. {exc}")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
