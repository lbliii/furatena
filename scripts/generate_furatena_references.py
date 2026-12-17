"""Build the Furatena site's public CLI and Python reference files."""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

from patitas.utils.text import slugify

from furatena.catalog.autodoc import load_autodoc_config, python_modules
from furatena.catalog.autodoc.elements import DocElement
from furatena.catalog.content_ir import reserve_anchor
from furatena.catalog.docs_reference import cli_reference_records
from furatena.cli.main import build_parser

ROOT = Path(__file__).resolve().parents[1]


def cli_reference() -> dict[str, Any]:
    """Project the same command and flag records used in the reader's tables."""
    url = "/docs/reference/generated-cli-config/"
    commands = []
    for record in cli_reference_records(build_parser()):
        command = str(record["command"])
        options = []
        for option in cast(list[dict[str, Any]], record["options"]):
            if option["help"] == argparse.SUPPRESS:
                continue
            if option["default"] == argparse.SUPPRESS:
                option["default"] = None
            if option["label"] == "--s3-region":
                # argparse resolves this when building the parser from the operator's environment.
                option["default"] = None
                option["default_env"] = "AWS_REGION"
            if not option["type"] or option["type"].startswith("_"):
                option["type"] = "bool" if option["nargs"] == 0 else "str"
            options.append(option)
        commands.append(
            {
                "command": command,
                "description": record["description"] or record["help"],
                "url": url + "#" + slugify(command),
                "options": options,
            }
        )
    return {
        "schema_version": 1,
        "url": url,
        "guide_url": "/docs/reference/cli/",
        "commands": commands,
    }


def _members(element: DocElement) -> Iterator[DocElement]:
    for child in element.children:
        yield child
        yield from _members(child)


def python_reference(root: Path) -> dict[str, Any]:
    """Publish only the checked-out public package, never installed or external sources."""
    config = load_autodoc_config(root / "config/autodoc.yaml").get("python", {})
    if (
        not config.get("enabled", True)
        or config.get("source_dirs") != ["src/furatena"]
        or config.get("include_private")
        or config.get("include_special")
    ):
        raise ValueError(
            "Enable public Python autodoc for src/furatena before generating references."
        )
    prefix = "/" + (config.get("output_prefix") or "api").strip("/") + "/"
    _, modules = python_modules(config, repo_root=root)
    if not modules:
        raise ValueError("Check the public Python source directory and exclusions.")
    records = []
    for module in modules:
        if module.source_file is None:
            raise ValueError("Each Python module must have a portable source path.")
        url = prefix + module.qualified_name.replace(".", "/") + "/"
        anchors = {slugify(module.qualified_name)}
        symbols = []
        for member in _members(module):
            anchor = reserve_anchor(slugify(member.qualified_name), anchors)
            symbol = {
                "qualified_name": member.qualified_name,
                "kind": member.element_type,
                "description": member.description,
                "url": url + "#" + anchor,
            }
            for field in ("signature", "annotations"):
                if value := member.metadata.get(field):
                    symbol[field] = value
            symbols.append(symbol)
        records.append(
            {
                "name": module.qualified_name,
                "description": module.description,
                "source_path": module.source_file.as_posix(),
                "url": url,
                "symbols": symbols,
            }
        )
    return {"schema_version": 1, "url": prefix, "modules": records}


def generate(root: Path, *, check: bool) -> int:
    """Compare exact bytes in check mode, leaving missing files untouched."""
    output = root / "app/reference-data"
    files = {"cli-reference.json": cli_reference(), "python-reference.json": python_reference(root)}
    stale = False
    for name, data in files.items():
        path = output / name
        content = (json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
        if path.is_file() and path.read_bytes() == content:
            continue
        if check:
            print(
                f"Regenerate app/reference-data/{name} with scripts/generate_furatena_references.py"
            )
            stale = True
        else:
            output.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    return int(stale)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Report stale references without writing"
    )
    return generate(ROOT, check=parser.parse_args().check)


if __name__ == "__main__":
    raise SystemExit(main())
