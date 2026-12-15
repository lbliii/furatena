"""Kida presentation IR checks for Furatena views."""

from __future__ import annotations

from typing import TYPE_CHECKING

from kida.analysis import check_context_contract
from kida.lexer import LexerError, tokenize
from kida.nodes import Const, FromImport, Globals, Imports
from kida.parser import ParseError, Parser

from furatena.catalog.template_env import (
    build_docs_template_env,
    check_search_shell_templates,
    registered_template_globals,
)
from furatena.catalog.view_kinds import VIEW_KINDS, ViewKindSpec

if TYPE_CHECKING:
    from pathlib import Path

    from kida import Environment, Template

    from furatena.catalog.config import DocsConfig
    from furatena.catalog.registry import CatalogRegistry
    from furatena.catalog.theme import DocsTheme


def _registered_view_templates(
    docs: DocsConfig,
    theme: DocsTheme,
) -> dict[str, ViewKindSpec | None]:
    templates: dict[str, ViewKindSpec | None] = {}
    presentation_views = dict(theme.view_templates)
    for spec in VIEW_KINDS:
        templates[presentation_views.get(spec.kind, spec.default_template)] = spec
    for template in docs.views.values():
        if template not in templates:
            templates[template] = None
    for template in docs.overrides.values():
        if template not in templates:
            templates[template] = None
    return templates


class _ViewContext:
    """Include inherited blocks when Kida checks a route's context contract."""

    def __init__(self, template: Template) -> None:
        self.template = template
        self.name = template.name

    def depends_on(self) -> frozenset[str]:
        metadata = self.template.template_metadata(follow_extends=True)
        return metadata.all_dependencies() if metadata is not None else self.template.depends_on()

    def list_defs(self) -> list[str]:
        return self.template.list_defs()

    def list_blocks(self) -> list[str]:
        return self.template.list_blocks()


def _imported_component_names(template: Template, env: Environment) -> set[str]:
    """Resolve top-level component imports visible to a view and its inherited blocks."""
    names: set[str] = set()
    seen: set[str] = set()
    while template.name and template.name not in seen and env.loader is not None:
        seen.add(template.name)
        deps = template.dependencies()
        if deps.get("imports"):
            source, filename = env.loader.get_source(template.name)
            tree = Parser(tokenize(source), template.name, filename, source).parse()
            declarations = (
                node
                for group in tree.body
                for node in (group.body if isinstance(group, (Globals, Imports)) else (group,))
            )
            for node in declarations:
                if not isinstance(node, FromImport) or not isinstance(node.template, Const):
                    continue
                target = node.template.value
                if isinstance(target, str):
                    definitions = env.get_template(target, caller=template.name).list_defs()
                    names.update(alias or name for name, alias in node.names if name in definitions)
        if not deps.get("extends"):
            break
        template = env.get_template(deps["extends"][0], caller=template.name)
    return names


def check_view_templates(
    docs: DocsConfig,
    theme: DocsTheme,
    *,
    strict: bool = False,
    repo_root: Path | None = None,
    catalog: CatalogRegistry | None = None,
    env: Environment | None = None,
) -> tuple[list[str], list[str]]:
    """Validate view templates declare required blocks and context."""
    errors: list[str] = []
    warnings: list[str] = []
    env = env or build_docs_template_env(docs, theme, repo_root=repo_root)
    template_globals = registered_template_globals(env)

    for template_name, kind_spec in sorted(_registered_view_templates(docs, theme).items()):
        try:
            template = env.get_template(template_name)
        except Exception as exc:
            errors.append(f"{template_name}: failed to load ({exc})")
            continue

        # Required blocks can be inherited from a parent layout.
        blocks = set(template.list_blocks())
        required_blocks = kind_spec.required_blocks if kind_spec else frozenset({"page_root"})
        missing_blocks = required_blocks - blocks
        if missing_blocks:
            errors.append(
                f"{template_name}: missing required blocks: {', '.join(sorted(missing_blocks))}",
            )

        if kind_spec is None:
            continue

        issues = check_context_contract(
            _ViewContext(template),
            kind_spec.required_context,
            optional=kind_spec.optional_context,
            globals=template_globals,
        )
        if issues:
            try:
                imported = _imported_component_names(template, env)
            except LexerError, ParseError:
                # A custom Kida parser extension can make source opaque to this pass.
                imported = set()
            except Exception as exc:
                errors.append(f"{template_name}: failed to inspect template imports ({exc})")
                imported = set()
            issues = [
                issue for issue in issues if issue.code != "K-CTX-001" or issue.path not in imported
            ]
        for issue in issues:
            message = f"{template_name}: {issue.message}"
            if issue.code == "K-CTX-002":
                errors.append(message)
            elif issue.code == "K-CTX-001":
                if strict and kind_spec.surface == "catalog":
                    errors.append(message)
                else:
                    warnings.append(message)

    if catalog is not None and repo_root is not None:
        errors.extend(check_search_shell_templates(env, catalog))

    return sorted(errors), sorted(warnings)
