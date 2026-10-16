"""Python AST parser. Never crashes on syntax errors."""
from __future__ import annotations

import ast
from dataclasses import dataclass, field


@dataclass
class ParsedSymbol:
    name: str
    qualified_name: str
    kind: str
    lineno: int
    end_lineno: int
    signature: str
    docstring: str
    calls: list[str] = field(default_factory=list)
    certainty: str = "known"


@dataclass
class ParseResult:
    symbols: list[ParsedSymbol] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    error: str | None = None


class _CallVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.calls: list[str] = []

    def visit_Call(self, node: ast.Call) -> None:
        name = _call_name(node.func)
        if name:
            self.calls.append(name)
        self.generic_visit(node)


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _call_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return None


class _SymbolVisitor(ast.NodeVisitor):
    def __init__(self, source_lines: list[str]) -> None:
        self.stack: list[str] = []
        self.symbols: list[ParsedSymbol] = []
        self.imports: list[str] = []
        self.source_lines = source_lines

    def _src(self, node: ast.AST) -> str:
        try:
            seg = ast.get_source_segment("\n".join(self.source_lines), node)
            return (seg or "").split("\n")[0][:300]
        except Exception:
            return ""

    def visit_Import(self, node: ast.Import) -> None:
        for a in node.names:
            self.imports.append(a.name)
            self.symbols.append(ParsedSymbol(
                name=a.asname or a.name, qualified_name=a.name, kind="import",
                lineno=node.lineno, end_lineno=node.end_lineno or node.lineno,
                signature=f"import {a.name}", docstring="", certainty="known"))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        mod = node.module or ""
        self.imports.append(mod)
        for a in node.names:
            q = f"{mod}.{a.name}" if mod else a.name
            self.symbols.append(ParsedSymbol(
                name=a.asname or a.name, qualified_name=q, kind="import",
                lineno=node.lineno, end_lineno=node.end_lineno or node.lineno,
                signature=f"from {mod} import {a.name}", docstring="", certainty="inferred"))
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        q = ".".join([*self.stack, node.name])
        doc = ast.get_docstring(node) or ""
        bases = [ast.unparse(b)[:120] if hasattr(ast, "unparse") else "" for b in node.bases]
        sig = f"class {node.name}({', '.join(bases)})" if bases else f"class {node.name}"
        calls = _calls_in(node)
        self.symbols.append(ParsedSymbol(
            name=node.name, qualified_name=q, kind="class",
            lineno=node.lineno, end_lineno=node.end_lineno or node.lineno,
            signature=sig, docstring=doc[:1000], calls=calls, certainty="known"))
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._func(node, "function" if not self.stack else "method")

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._func(node, "function" if not self.stack else "method")

    def _func(self, node: ast.FunctionDef | ast.AsyncFunctionDef, kind: str) -> None:
        q = ".".join([*self.stack, node.name])
        doc = ast.get_docstring(node) or ""
        try:
            args = [a.arg for a in node.args.args]
            sig = f"def {node.name}({', '.join(args)})"
        except Exception:
            sig = f"def {node.name}(...)"
        calls = _calls_in(node)
        self.symbols.append(ParsedSymbol(
            name=node.name, qualified_name=q, kind=kind,
            lineno=node.lineno, end_lineno=node.end_lineno or node.lineno,
            signature=sig, docstring=doc[:1000], calls=calls, certainty="known"))
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()


def _calls_in(node: ast.AST) -> list[str]:
    v = _CallVisitor()
    try:
        v.visit(node)
    except Exception:
        pass
    # Deduplicate, preserve order.
    seen: set[str] = set()
    out: list[str] = []
    for c in v.calls:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out[:50]


def parse_python_source(source: str) -> ParseResult:
    """Parse Python source; on SyntaxError return partial result with error set."""
    lines = source.splitlines()
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        # Best effort: try to extract top-level defs via line scan so the
        # file still yields something searchable instead of nothing.
        partial = ParseResult(error=f"SyntaxError line {exc.lineno}: {exc.msg}")
        try:
            import re

            for i, line in enumerate(lines, start=1):
                m = re.match(r"\s*(?:def|class)\s+(\w+)", line)
                if m:
                    kind = "class" if line.strip().startswith("class") else "function"
                    partial.symbols.append(ParsedSymbol(
                        name=m.group(1), qualified_name=m.group(1), kind=kind,
                        lineno=i, end_lineno=i, signature=line.strip()[:200],
                        docstring="", certainty="uncertain"))
        except Exception:
            pass
        return partial
    except Exception as exc:  # never crash
        return ParseResult(error=f"parse failure: {exc}")
    visitor = _SymbolVisitor(lines)
    try:
        visitor.visit(tree)
    except Exception as exc:
        return ParseResult(symbols=[], imports=visitor.imports, error=f"visitor failure: {exc}")
    all_calls = _calls_in(tree)
    return ParseResult(symbols=visitor.symbols, imports=visitor.imports, calls=all_calls)
