"""Discover local documentation contracts without importing or running examples."""

from __future__ import annotations

import ast
import builtins
import re
import symtable
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from kida.lexer import LexerError, tokenize
from kida.parser import ParseError, Parser
from patitas import parse
from patitas.nodes import Directive, FencedCode, Node, Paragraph

from furatena.catalog.example_runner import check_imports, run_example


@dataclass(slots=True)
class _Check:
    path: str
    line: int
    kind: str
    subject: str
    status: str = "pending"
    reason: str = ""
    inferred: bool = True
    example_line: int | None = None

    def resolve(self, error: str) -> None:
        self.status = "failed" if error else "passed"
        self.reason = error


_BINDING = re.compile(r"\x60(\w+):\w+\x60\s+on\s+\x60{%\s*(\w+)\s*%}\x60")
_TAG = re.compile(r"{%\s*(\w+)\b([^%]*?)%}")
_INDENT = re.compile(
    r"\b(\w+) with class \x60([\w-]+)\x60 around (?:the )?"
    r"(first|second|third|fourth|fifth|\d+(?:st|nd|rd|th)?) line,\s+"
    r"(including|excluding) (?:its )?indentation\b",
    re.I,
)


def _valid_template(source: str) -> bool:
    try:
        Parser(tokenize(source), "example", None, source).parse()
    except ParseError, LexerError:
        return False
    return True


def _binding_check(path: str, line: int, prose: str, code: str, start: int) -> _Check | None:
    """Move a demonstrated binding to the tag named in prose and ask Kida to parse it."""
    claim = _BINDING.search(prose)
    if not claim or not _valid_template(code):
        return None
    line += prose.count("\n", 0, claim.start())
    prefix, owner = claim.groups()
    tags = list(_TAG.finditer(code))
    bound = [
        (tag, token)
        for tag in tags
        for token in re.findall(rf"(?<!\S){re.escape(prefix)}:\w+(?=\s|$)", tag[2])
    ]
    targets = [tag for tag in tags if tag[1] == owner]
    if len(bound) != 1 or len(targets) != 1:
        return None
    actual, token = bound[0]
    check = _Check(path, line, "binding", f"{token} on {owner}", example_line=start)
    if actual == targets[0]:
        check.resolve("")
    else:

        def relocate(match: re.Match[str]) -> str:
            if match.start() == actual.start():
                return match[0].replace(token, "", 1)
            if match.start() == targets[0].start():
                return match[0][:-2].rstrip() + " " + token + " %}"
            return match[0]

        if _valid_template(_TAG.sub(relocate, code)):
            check.reason = "Example uses a different tag. Both placements parse. Review semantics."
        else:
            check.resolve(f"Kida rejects {token} on {owner}. The example places it on {actual[1]}.")
    return check


def _imports(tree: ast.Module) -> list[tuple[int, str, str]]:
    """Include standalone imports only. Nested and optional imports need path context."""
    refs = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            refs.extend((alias.lineno, alias.name, "") for alias in node.names)
        elif (
            isinstance(node, ast.ImportFrom)
            and not node.level
            and node.module
            and node.module != "__future__"
        ):
            refs.extend(
                (alias.lineno, node.module, alias.name) for alias in node.names if alias.name != "*"
            )
    return refs


def _indent_claim(found: re.Match[str]) -> tuple[str, str, int, bool]:
    tag, css, number, include = found.groups()
    words = ["first", "second", "third", "fourth", "fifth"]
    index = (
        words.index(number.lower()) + 1
        if number.lower() in words
        else int(re.sub(r"\D", "", number))
    )
    return tag.lower(), css, index, include.lower() == "including"


def _fences(nodes: Sequence[Node]) -> Iterator[tuple[Node | None, FencedCode, Node | None]]:
    """Stay within a single container, including examples in nested documentation tabs."""
    for i, node in enumerate(nodes):
        if isinstance(node, Directive):
            yield from _fences(node.children)
        elif isinstance(node, FencedCode):
            yield nodes[i - 1] if i else None, node, nodes[i + 1] if i + 1 < len(nodes) else None


def _printed(tree: ast.Module, code: str) -> str | None:
    """A single final print followed by its one-line output comment."""
    if not tree.body:
        return None
    last = tree.body[-1]
    if not (
        isinstance(last, ast.Expr)
        and isinstance(last.value, ast.Call)
        and isinstance(last.value.func, ast.Name)
        and last.value.func.id == "print"
        and last.end_lineno
    ):
        return None
    tail = code.splitlines()[last.end_lineno :]
    if len(tail) == 1 and tail[0].startswith("# Output: "):
        return tail[0].removeprefix("# Output: ")
    return None


def _missing_inputs(code: str) -> list[str]:
    """Look for global reads a page assumes an earlier example provided."""
    table = symtable.symtable(code, "<example>", "exec")
    return sorted(
        symbol.get_name()
        for symbol in table.get_symbols()
        if symbol.is_referenced()
        and not symbol.is_assigned()
        and not symbol.is_imported()
        and symbol.get_name() != "__name__"
        and not hasattr(builtins, symbol.get_name())
    )


# Conservative subset of the packaged WebAssembly interpreter. An importable
# module need not have all the features of its CPython counterpart.
_BROWSER_MODULES = frozenset(
    {
        "array",
        "binascii",
        "cmath",
        "gc",
        "heapq",
        "io",
        "itertools",
        "json",
        "math",
        "random",
        "re",
        "struct",
        "sys",
        "time",
    }
)


def python_example_runtime(code: str) -> str:
    """Classify published snippets without importing packages or running author code."""
    if len(code.encode()) > 65536:
        return "fragment"
    if code.lstrip().startswith(">>> "):
        return "project"
    try:
        tree = ast.parse(code)
        # Parsing alone accepts return, break and yield outside their enclosing scopes.
        compile(tree, "<example>", "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT, dont_inherit=True)
        if _missing_inputs(code):
            return "fragment"
    except SyntaxError, ValueError, RecursionError, OverflowError:
        return "fragment"

    runtime = "browser"
    output = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name not in _BROWSER_MODULES for alias in node.names):
                runtime = "project"
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in _BROWSER_MODULES:
                runtime = "project"
        elif isinstance(node, ast.Await):
            runtime = "project"
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in {"read_text", "read_bytes", "write_text", "write_bytes"}:
                return "fragment"
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"open", "input"}:
                return "fragment"
            if node.func.id == "print":
                output = True
    if not output or all(
        isinstance(
            stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)
        )
        for stmt in tree.body
    ):
        return "fragment"
    return runtime


def _discover(
    path: Path,
    source: str,
    checks: list[_Check],
    imports: dict[tuple[str, str], list[_Check]],
    examples: list[tuple[_Check, str, str | None, tuple[str, str, int, bool] | None]],
    counts: Counter[str],
) -> None:
    # A following output must be a sibling, never a fence inside a quoted example.
    header = re.match(r"\A---[ \t]*\n.*?\n---[ \t]*\n", source, re.S)
    if header:
        source = "\n" * header[0].count("\n") + source[header.end() :]
    nodes = parse(source).children
    lines = source.splitlines()
    name = str(path)
    for previous, node, following in _fences(nodes):
        if not node.location:
            continue
        counts["fences"] += 1
        info = (node.info or "").split()
        lang = info[0].lower() if info else ""
        start = node.location.lineno
        claim_line = start
        prose = ""
        if isinstance(previous, Paragraph) and previous.location:
            claim_line = previous.location.lineno
            prose = "\n".join(lines[claim_line - 1 : start - 1])
        code = node.get_code(source)
        if lang == "kida":
            binding = _binding_check(name, claim_line, prose, code, start)
            if binding:
                checks.append(binding)
            continue
        if lang not in {"python", "py"}:
            continue
        counts["python_fences"] += 1
        if "skip" in info[1:]:
            counts["skipped"] += 1
            continue
        declared = "contract" in info[1:]
        syntax = _Check(name, start, "syntax", "Python", inferred=not declared)
        checks.append(syntax)
        try:
            tree = ast.parse(code)
            compile(tree, "<example>", "exec", dont_inherit=True)
        except (SyntaxError, ValueError) as error:
            if isinstance(error, SyntaxError):
                syntax.line += error.lineno or 0
            if declared:
                syntax.resolve("Declared example is not valid standalone Python.")
            else:
                syntax.reason = (
                    "Partial example or invalid standalone Python. Review before running."
                )
            continue
        syntax.resolve("")
        for offset, module, symbol in _imports(tree):
            subject = f"from {module} import {symbol}" if symbol else f"import {module}"
            item = _Check(name, start + offset, "import", subject)
            item.reason = f"Use --probe {module.split('.')[0]} to check this installed package."
            checks.append(item)
            imports.setdefault((module, symbol), []).append(item)
        expected = _printed(tree, code)
        if isinstance(following, FencedCode) and (following.info or "").strip() == "output":
            expected = following.get_code(source)
        match = _INDENT.search(prose)
        indent = _indent_claim(match) if match else None
        if match:
            claim_line += prose.count("\n", 0, match.start())
        asserted = any(isinstance(stmt, ast.Assert) for stmt in tree.body)
        if not (declared or asserted or expected is not None or indent):
            continue
        subject = "standalone Python"
        if expected is not None:
            subject = "printed output"
        elif asserted:
            subject = "Python assertions"
        if indent:
            tag, css, index, include = indent
            subject = (
                f"{tag}.{css} {'includes' if include else 'excludes'} indentation on line {index}"
            )
        check = _Check(
            name,
            claim_line if indent else start,
            "example",
            subject,
            reason="Review the example and use --run to execute it.",
            inferred=not declared,
            example_line=start,
        )
        checks.append(check)
        if not declared and (missing := _missing_inputs(code)):
            check.reason = (
                "Needs setup for " + ", ".join(missing) + ". Include setup in this fence."
            )
            counts["needs_setup"] += 1
            continue
        examples.append((check, code, expected, indent))


def check_documentation_contracts(
    paths: list[Path],
    *,
    packages: tuple[str, ...] = (),
    run: bool = False,
    python: str = sys.executable,
    timeout: float = 10,
    strict: bool = False,
) -> dict[str, Any]:
    """Inspect Markdown files. Execution requires explicit opt-in and trusted local inputs."""
    python = str(Path(python).expanduser().absolute())
    if not 0 < timeout <= 300:
        raise ValueError("Timeout must be larger than zero and at most 300 seconds.")
    if not all(package.isidentifier() for package in packages):
        raise ValueError("Pass a top-level Python import name to --probe.")
    files: set[Path] = set()
    for path in paths:
        if path.is_symlink():
            raise ValueError(f"{path} is a symlink. Select the original file or directory.")
        if path.is_dir():
            files.update(
                p
                for p in path.rglob("*.md")
                if p.is_file()
                and not p.is_symlink()
                and not any(x.startswith(".") for x in p.relative_to(path).parts)
            )
        elif path.is_file() and path.suffix == ".md":
            files.add(path)
        else:
            raise ValueError(f"Cannot read {path}. Select an existing Markdown file or directory.")
    if not files:
        raise ValueError("No Markdown files found. Select a directory containing .md files.")
    checks: list[_Check] = []
    counts: Counter[str] = Counter(
        files=len(files), fences=0, python_fences=0, skipped=0, needs_setup=0
    )
    imports: dict[tuple[str, str], list[_Check]] = {}
    examples: list[tuple[_Check, str, str | None, tuple[str, str, int, bool] | None]] = []
    for file in sorted(files):
        _discover(file, file.read_text(encoding="utf-8"), checks, imports, examples, counts)
    selected = [ref for ref in imports if ref[0].split(".")[0] in packages]
    counts["examples"] = len(examples)
    counts["probed_occurrences"] = sum(len(imports[ref]) for ref in selected)
    counts["unique_imports"] = len(imports)
    counts["probed_imports"] = len(selected)
    if selected:
        for ref, result in zip(selected, check_imports(python, selected, timeout), strict=True):
            for found in imports[ref]:
                found.status, found.reason = result
    if run:
        for check, code, expected, indent in examples:
            check.status, check.reason = run_example(python, code, timeout, expected, indent)
    for package in sorted(set(packages)):
        if not any(mod.split(".")[0] == package for mod, _ in selected):
            checks.append(
                _Check(
                    "",
                    0,
                    "selection",
                    package,
                    "failed",
                    "No matching imports. Check the module name.",
                    False,
                )
            )
    if run and not examples and not any(c.status == "failed" for c in checks):
        checks.append(
            _Check("", 0, "selection", "--run", "failed", "No executable examples selected.", False)
        )
    if strict and not checks:
        checks.append(
            _Check("", 0, "selection", "--strict", "failed", "No contracts found.", False)
        )
    for key in ("passed", "failed", "pending", "blocked"):
        counts[key] = sum(item.status == key for item in checks)
    return {
        "schema_version": 1,
        "ok": not counts["failed"] and not counts["blocked"] and not (strict and counts["pending"]),
        "summary": dict(counts),
        "contracts": [asdict(c) for c in checks],
    }
