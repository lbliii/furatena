"""Python API documentation extractor — AST-only, Chirp-native."""

from __future__ import annotations

import ast
import fnmatch
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from furatena.catalog.autodoc.elements import DocElement


def _module_name(path: Path, source_root: Path) -> str:
    rel = path.resolve().relative_to(source_root.resolve())
    parts = list(rel.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    prefix = source_root.name
    if not parts:
        return prefix
    return f"{prefix}.{'.'.join(parts)}"


def _should_skip(path: Path, exclude_patterns: list[str], root: Path) -> bool:
    relative = path.relative_to(root).as_posix()
    for pattern in exclude_patterns:
        if Path(pattern).is_absolute():
            if fnmatch.fnmatch(path.as_posix(), pattern):
                return True
        elif (
            fnmatch.fnmatch(relative, pattern)
            or fnmatch.fnmatch("/" + relative, pattern)
            or fnmatch.fnmatch(path.name, pattern)
        ):
            return True
    return False


def _docstring(node: ast.AST) -> str:
    raw = ast.get_docstring(node, clean=True)
    return raw.strip() if raw else ""


def _annotation(node: ast.expr | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def _default(node: ast.expr | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def _signature(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    constructor: str = "",
) -> tuple[str, dict[str, str | None]]:
    args = func.args
    parts: list[str] = []
    defaults: dict[str, str | None] = {}

    def add(arg: ast.arg, value: ast.expr | None = None, prefix: str = "") -> None:
        name = prefix + arg.arg
        chunk = name
        if annotation := _annotation(arg.annotation):
            chunk += f": {annotation}"
        default = _default(value)
        if default is not None:
            chunk += f" = {default}"
        defaults[name] = default
        parts.append(chunk)

    positional = args.posonlyargs + args.args
    offset = len(positional) - len(args.defaults)
    for index, arg in enumerate(positional):
        if constructor and index == 0:
            continue
        add(arg, args.defaults[index - offset] if index >= offset else None)
        if index + 1 == len(args.posonlyargs):
            parts.append("/")
    if args.vararg:
        add(args.vararg, prefix="*")
    elif args.kwonlyargs:
        parts.append("*")
    for arg, value in zip(args.kwonlyargs, args.kw_defaults, strict=True):
        add(arg, value)
    if args.kwarg:
        add(args.kwarg, prefix="**")
    if constructor:
        return f"{constructor}({', '.join(parts)})", defaults
    prefix = "async def" if isinstance(func, ast.AsyncFunctionDef) else "def"
    ret = _annotation(func.returns)
    ret_suffix = f" -> {ret}" if ret else ""
    return f"{prefix} {func.name}({', '.join(parts)}){ret_suffix}", defaults


def _constructor(node: ast.ClassDef) -> str:
    """Show declared inputs only. Do not guess inherited or runtime-generated signatures."""
    for method in node.body:
        if (
            isinstance(method, ast.FunctionDef)
            and method.name == "__init__"
            and not method.decorator_list
        ):
            return _signature(method, constructor=node.name)[0]
    if node.bases or node.keywords:
        return ""
    decorator = next(
        (
            d
            for d in node.decorator_list
            if _annotation(d.func if isinstance(d, ast.Call) else d)
            in {"dataclass", "dataclasses.dataclass"}
        ),
        None,
    )
    if not decorator:
        return ""
    settings = (
        {k.arg: _annotation(k.value) for k in decorator.keywords}
        if isinstance(decorator, ast.Call)
        else {}
    )
    if settings.get("init", "True") != "True":
        return ""
    keyword_only = settings.get("kw_only") == "True"
    regular: list[str] = []
    keywords: list[str] = []
    for field in node.body:
        if not isinstance(field, ast.AnnAssign) or not isinstance(field.target, ast.Name):
            continue
        annotation = _annotation(field.annotation) or ""
        if annotation in {"KW_ONLY", "dataclasses.KW_ONLY"}:
            keyword_only = True
            continue
        if annotation.startswith(("ClassVar[", "typing.ClassVar[")):
            continue
        default = _default(field.value)
        named = keyword_only
        if isinstance(field.value, ast.Call) and _annotation(field.value.func) in {
            "field",
            "dataclasses.field",
        }:
            options = {k.arg: _annotation(k.value) for k in field.value.keywords}
            if options.get("init") == "False":
                continue
            named = options.get("kw_only", str(named)) == "True"
            default = "..." if "default_factory" in options else options.get("default")
        if field.target.id.startswith("_"):
            # Optional private implementation fields are not public call arguments.
            if default is None:
                return ""
            continue
        part = field.target.id + (f"={default}" if default is not None else "")
        (keywords if named else regular).append(part)
    if keywords:
        regular.extend(["*", *keywords])
    return f"{node.name}({', '.join(regular)})"


class PythonExtractor:
    """Extract Python modules/classes/functions via AST parsing."""

    def __init__(
        self,
        *,
        exclude_patterns: list[str] | None = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        self.exclude_patterns = list(exclude_patterns or [])
        cfg = config or {}
        self.include_private = bool(cfg.get("include_private", False))
        self.include_special = bool(cfg.get("include_special", False))

    def _visible(self, name: str) -> bool:
        # Apply the same boundary to all module components and qualified members.
        for part in name.split("."):
            if part.startswith("__") and part.endswith("__"):
                if not self.include_special:
                    return False
            elif part.startswith("_") and not self.include_private:
                return False
        return True

    def source_files(self, source: Path, *, exclude_root: Path | None = None) -> Iterator[Path]:
        """Select the same ordered files for extraction and cache validation."""
        source = source.resolve()
        root = exclude_root if exclude_root is not None else source.parent
        source_root = source.parent if source.is_file() else source
        paths = [source] if source.is_file() else sorted(source.rglob("*.py"))
        for path in paths:
            if not path.is_file() or _should_skip(path, self.exclude_patterns, root):
                continue
            if self._visible(_module_name(path, source_root)):
                yield path

    def extract(self, source: Path, *, exclude_root: Path | None = None) -> list[DocElement]:
        """Extract documentation elements from a file or directory."""
        source = source.resolve()
        source_root = source.parent if source.is_file() else source
        elements: list[DocElement] = []
        for path in self.source_files(source, exclude_root=exclude_root):
            element = self._extract_file(path, source_root=source_root)
            if element is not None:
                elements.append(element)
        return elements

    def _extract_file(self, path: Path, *, source_root: Path) -> DocElement | None:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:
            return None
        module_name = _module_name(path, source_root)
        if not module_name:
            return None
        module = DocElement(
            name=module_name.rsplit(".", 1)[-1] if module_name else path.stem,
            qualified_name=module_name,
            description=_docstring(tree),
            element_type="module",
            source_file=path,
            line_number=1,
        )
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and self._visible(node.name):
                module.children.append(self._extract_class(node, module_name, path))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if self._visible(node.name):
                    module.children.append(self._extract_function(node, module_name, path))
                elif node.name in {"__getattr__", "__dir__"}:
                    module.metadata.setdefault("legacy_fragments", []).append(node.name)
        return module

    def _extract_class(self, node: ast.ClassDef, module_name: str, path: Path) -> DocElement:
        qname = f"{module_name}.{node.name}"
        element = DocElement(
            name=node.name,
            qualified_name=qname,
            description=_docstring(node),
            element_type="class",
            source_file=path,
            line_number=node.lineno,
        )
        if signature := _constructor(node):
            element.metadata["signature"] = signature
        decorators = [d.func if isinstance(d, ast.Call) else d for d in node.decorator_list]
        element.metadata["dataclass"] = any(
            _annotation(d) in {"dataclass", "dataclasses.dataclass"} for d in decorators
        )
        for child in node.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not self._visible(child.name):
                    continue
                element.children.append(self._extract_function(child, qname, path, method=True))
            elif isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
                if self._visible(child.target.id):
                    element.metadata.setdefault("defaults", {})[child.target.id] = _default(
                        child.value
                    )
                    element.metadata.setdefault("annotations", {})[child.target.id] = _annotation(
                        child.annotation
                    )
            elif isinstance(child, ast.Assign):
                for target in child.targets:
                    if isinstance(target, ast.Name):
                        if not self._visible(target.id):
                            if target.id in {"__slots__", "__test__"}:
                                element.metadata.setdefault("legacy_fragments", []).append(
                                    target.id
                                )
                            continue
                        element.children.append(
                            DocElement(
                                name=target.id,
                                qualified_name=f"{qname}.{target.id}",
                                description="",
                                element_type="attribute",
                                source_file=path,
                                line_number=child.lineno,
                            )
                        )
        return element

    def _extract_function(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        parent_name: str,
        path: Path,
        *,
        method: bool = False,
    ) -> DocElement:
        qname = f"{parent_name}.{node.name}"
        args = node.args
        annotations = {
            arg.arg: _annotation(arg.annotation)
            for arg in (*args.posonlyargs, *args.args, args.vararg, *args.kwonlyargs, args.kwarg)
            if arg is not None and arg.annotation is not None
        }
        if node.returns is not None:
            annotations["return"] = _annotation(node.returns)
        signature, defaults = _signature(node)
        return DocElement(
            name=node.name,
            qualified_name=qname,
            description=_docstring(node),
            element_type="method" if method else "function",
            source_file=path,
            line_number=node.lineno,
            metadata={"signature": signature, "annotations": annotations, "defaults": defaults},
        )
