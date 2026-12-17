"""Import-linter contract types that Furatena adds to the stock ones."""

from __future__ import annotations

from collections import deque
from itertools import pairwise
from typing import Any

import grimp
from importlinter.application import contract_utils, output
from importlinter.application.contract_utils import AlertLevel
from importlinter.domain import fields
from importlinter.domain.contract import Contract, ContractCheck


class AcyclicModulesContract(Contract):
    """Forbid any import cycle between modules under the containers.

    The stock acyclic_siblings contract compares packages, so a cycle inside one
    package passes. This contract compares modules, and it counts every import:
    module scope, function bodies, and TYPE_CHECKING blocks. A module graph with
    no cycles can be cut into layers along any line that its imports allow.
    """

    type_name = "acyclic_modules"

    containers = fields.SetField(subfield=fields.StringField())
    ignored_imports = fields.SetField(subfield=fields.ImportExpressionField(), required=False)
    unmatched_ignored_imports_alerting = fields.EnumField(AlertLevel, default=AlertLevel.ERROR)

    def check(self, graph: grimp.ImportGraph, verbose: bool, **kwargs: Any) -> ContractCheck:
        removal = contract_utils.remove_ignored_imports_and_report(
            graph=graph,
            ignored_imports=self.ignored_imports,
            unmatched_alerting=self.unmatched_ignored_imports_alerting,
        )
        modules: set[str] = set()
        for container in sorted(self.containers):
            modules |= {container, *graph.find_descendants(container)}
        edges = {
            module: graph.find_modules_directly_imported_by(module) & modules for module in modules
        }
        cycles = [_shortest_cycle(component, edges) for component in _components(edges)]
        return ContractCheck(
            kept=not cycles,
            warnings=list(removal.warnings),
            ignored_import_count=removal.ignored_import_count,
            metadata={"cycles": cycles},
        )

    def render_broken_contract(self, check: ContractCheck) -> None:
        for size, cycle in check.metadata["cycles"]:
            output.print_error(f"{size} modules import each other in a cycle, for example:")
            for importer, imported in pairwise(cycle):
                output.indent_cursor()
                output.print_error(f"{importer} -> {imported}", bold=False)
            output.new_line()


def _components(edges: dict[str, set[str]]) -> list[list[str]]:
    """Return the strongly connected components with more than one module."""

    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: list[list[str]] = []
    for root in sorted(edges):
        if root in index:
            continue
        work = [(root, iter(sorted(edges[root])))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is not None:
                if child not in index:
                    index[child] = low[child] = len(index)
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(edges[child]))))
                elif child in on_stack:
                    low[node] = min(low[node], index[child])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                if len(component) > 1:
                    found.append(sorted(component))
    return sorted(found, key=lambda component: (-len(component), component))


def _shortest_cycle(component: list[str], edges: dict[str, set[str]]) -> tuple[int, list[str]]:
    """Return the component size and one shortest cycle through its first module."""

    members = set(component)
    start = component[0]
    previous: dict[str, str] = {}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        for child in sorted(edges[node] & members):
            if child == start:
                path = [node]
                while path[-1] != start:
                    path.append(previous[path[-1]])
                return len(component), [start, *reversed(path[:-1]), start]
            if child not in previous:
                previous[child] = node
                queue.append(child)
    raise AssertionError(f"{start} is not on a cycle")
