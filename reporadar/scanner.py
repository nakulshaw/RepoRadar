from __future__ import annotations

import ast
import configparser
import hashlib
import os
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 uses the backport declared in pyproject.toml.
    import tomli as tomllib

from .models import Edge, ScanResult, Symbol

SKIP_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "ENV", "__pycache__", "node_modules",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", ".cache", ".tox", ".nox",
    ".idea", ".vscode", "htmlcov", "dist", "build",
}
CONFIG_NAMES = {"pyproject.toml", "pytest.ini", "tox.ini", "setup.cfg", "setup.py", "conftest.py"}


def _id(kind: str, qualified: str, path: str, repository_id: str) -> str:
    return hashlib.sha1(f"{repository_id}:{kind}:{path}:{qualified}".encode()).hexdigest()


class _ModuleVisitor(ast.NodeVisitor):
    """Collect lexical declarations, imports, and call sites without losing scope."""

    def __init__(self, module: Symbol, path: str, repository_id: str):
        self.module = module
        self.path = path
        self.repository_id = repository_id
        self.scope: list[str] = []
        self.owner_stack: list[Symbol] = [module]
        self.class_stack: list[str] = []
        self.symbols: list[Symbol] = []
        self.edges: list[Edge] = []
        self.import_edges: list[tuple[str, int, str]] = []
        self.aliases: dict[str, str] = {}
        self.calls: list[tuple[Symbol, ast.expr, int, tuple[str, ...], str | None]] = []

    def _define(self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef, kind: str) -> Symbol:
        qualified = ".".join((self.module.qualified_name, *self.scope, node.name))
        symbol = Symbol(_id(kind, qualified, self.path, self.repository_id), kind, node.name, qualified,
                        self.path, node.lineno, getattr(node, "end_lineno", node.lineno),
                        ast.get_docstring(node) or "")
        self.symbols.append(symbol)
        parent = self.owner_stack[-1]
        self.edges.append(Edge(parent.id, "DECLARES", symbol.id, node.lineno,
                               f"{kind.lower()} declared in {parent.qualified_name}", "high"))
        return symbol

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        symbol = self._define(node, "Class")
        self.scope.append(node.name)
        self.class_stack.append(symbol.qualified_name)
        self.owner_stack.append(symbol)
        self.generic_visit(node)
        self.owner_stack.pop(); self.class_stack.pop(); self.scope.pop()

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        symbol = self._define(node, "Function")
        self.scope.append(node.name); self.owner_stack.append(symbol)
        self.generic_visit(node)
        self.owner_stack.pop(); self.scope.pop()

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            local = alias.asname or alias.name.split(".")[0]
            self.aliases[local] = alias.name if alias.asname else local
            self.import_edges.append((alias.name, node.lineno, f"import {alias.name}"))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        base = "." * node.level + (node.module or "")
        self.import_edges.append((base, node.lineno, f"from {base} import ..."))
        for alias in node.names:
            if alias.name == "*":
                continue
            self.aliases[alias.asname or alias.name] = f"{base}.{alias.name}"

    def visit_Call(self, node: ast.Call) -> None:
        self.calls.append((self.owner_stack[-1], node.func, node.lineno,
                           tuple(self.scope), self.class_stack[-1] if self.class_stack else None))
        self.generic_visit(node)


class PythonScanner:
    """Scope-aware Python AST scanner; runtime-only behavior remains unresolved."""

    def scan(self, root: str | Path, repository_id: str | None = None) -> ScanResult:
        root = Path(root).resolve()
        if not root.exists():
            raise FileNotFoundError(f"Repository folder does not exist: {root}")
        if not root.is_dir():
            raise NotADirectoryError(f"Repository path is not a folder: {root}")
        result = ScanResult(repository_id or str(root))
        files: list[Path] = []
        for current, directories, names in os.walk(root, topdown=True):
            directories[:] = sorted(name for name in directories if name not in SKIP_DIRS)
            current_path = Path(current)
            files.extend(
                current_path / name for name in names
                if Path(name).suffix == ".py" or name in CONFIG_NAMES
            )
        files.sort()
        parsed: list[tuple[Path, str, str, ast.Module, str]] = []
        module_symbols: dict[str, Symbol] = {}
        configs: list[Symbol] = []
        config_data: dict[str, dict[str, Any]] = {}

        for path in files:
            rel = path.relative_to(root).as_posix()
            if path.suffix != ".py":
                symbol = Symbol(_id("Config", rel, rel, result.root), "Config", path.name, path.name, rel, 1, 1)
                configs.append(symbol); result.symbols.append(symbol)
                config_data[rel] = self._read_test_config(path, result)
                continue
            try:
                text = path.read_text(encoding="utf-8")
                tree = ast.parse(text, filename=rel)
            except (OSError, UnicodeError, SyntaxError) as exc:
                result.warnings.append(f"Skipped {rel}: {exc}")
                continue
            module_name = rel[:-3].replace("/", ".")
            if module_name.startswith("src."):
                module_name = module_name[4:]
            if module_name.endswith(".__init__"):
                module_name = module_name[:-9]
            module = Symbol(_id("Module", module_name, rel, result.root), "Module", path.stem, module_name,
                            rel, 1, max(1, len(text.splitlines())), ast.get_docstring(tree) or "")
            parsed.append((path, rel, module_name, tree, text))
            module_symbols[module_name] = module
            result.symbols.append(module)

        visitors: list[_ModuleVisitor] = []
        symbols_by_qualified: dict[str, Symbol] = {s.qualified_name: s for s in module_symbols.values()}
        ambiguous_symbols: set[str] = set()
        for _, rel, module_name, tree, _ in parsed:
            visitor = _ModuleVisitor(module_symbols[module_name], rel, result.root)
            visitor.visit(tree)
            visitors.append(visitor)
            for symbol in visitor.symbols:
                if symbol.qualified_name in symbols_by_qualified:
                    result.warnings.append(f"Duplicate qualified symbol {symbol.qualified_name}; references to it may be ambiguous")
                    symbols_by_qualified.pop(symbol.qualified_name, None)
                    ambiguous_symbols.add(symbol.qualified_name)
                elif symbol.qualified_name not in ambiguous_symbols:
                    symbols_by_qualified[symbol.qualified_name] = symbol
                result.symbols.append(symbol)
            result.edges.extend(visitor.edges)

        for visitor in visitors:
            for imported, line, evidence in visitor.import_edges:
                module_name = self._resolve_relative(imported, visitor.module.qualified_name)
                target = self._resolve_module(module_name, module_symbols)
                if target:
                    result.edges.append(Edge(visitor.module.id, "IMPORTS", target.id, line, evidence, "high"))
            for caller, func, line, scope, class_name in visitor.calls:
                matches, certainty = self._resolve_call(func, visitor, scope, class_name, symbols_by_qualified)
                if len(matches) == 1 and matches[0].id != caller.id:
                    target = matches[0]
                    result.edges.append(Edge(caller.id, "CALLS", target.id, line,
                        f"resolved call {self._format_call(func)} to {target.qualified_name}", certainty))
                elif len(matches) > 1:
                    result.warnings.append(f"Ambiguous call {self._format_call(func)} at {visitor.path}:{line}; left unresolved")

        test_modules = [m for m in module_symbols.values() if self._is_test_path(m.path)]
        patterns = {"test_*.py", "*_test.py"}
        for options in config_data.values():
            patterns.update(options.get("python_files", []))
        for config in configs:
            options = config_data.get(config.path, {})
            paths = options.get("testpaths") or ["tests", "test"]
            for module in module_symbols.values():
                if module in test_modules or self._matches_test(module.path, paths, patterns):
                    result.edges.append(Edge(module.id, "TEST_CONFIG", config.id, 1,
                        f"test discovery setting in {config.name}", "configuration"))
        return result

    @staticmethod
    def _is_test_path(path: str) -> bool:
        parts = Path(path).parts
        return any(p in {"tests", "test"} for p in parts) or Path(path).name.startswith("test_") or Path(path).name.endswith("_test.py")

    @staticmethod
    def _matches_test(path: str, testpaths: list[str], patterns: set[str]) -> bool:
        p = Path(path)
        return any(p.match(f"{base}/**/{pattern}") or p.match(f"{base}/{pattern}")
                   for base in testpaths for pattern in patterns)

    @staticmethod
    def _read_test_config(path: Path, result: ScanResult) -> dict[str, Any]:
        try:
            if path.name == "pyproject.toml":
                data = tomllib.loads(path.read_text(encoding="utf-8"))
                raw = data.get("tool", {}).get("pytest", {}).get("ini_options", {})
                return {key: (value.split() if isinstance(value, str) else value)
                        for key, value in raw.items() if key in {"testpaths", "python_files", "python_classes", "python_functions"}}
            if path.name in {"pytest.ini", "tox.ini", "setup.cfg"}:
                parser = configparser.ConfigParser()
                parser.read(path, encoding="utf-8")
                section = "tool:pytest" if path.name == "setup.cfg" else "pytest"
                if parser.has_section(section):
                    return {key: parser.get(section, key).split() for key in ("testpaths", "python_files", "python_classes", "python_functions") if parser.has_option(section, key)}
        except (OSError, UnicodeError, ValueError, configparser.Error) as exc:
            result.warnings.append(f"Could not read test settings from {path.name}: {exc}")
        return {}

    @staticmethod
    def _resolve_relative(imported: str, source_module: str) -> str:
        if not imported.startswith("."):
            return imported
        dots = len(imported) - len(imported.lstrip("."))
        parent = source_module.rsplit(".", 1)[0] if "." in source_module else ""
        pieces = parent.split(".") if parent else []
        keep = max(0, len(pieces) - dots + 1)
        return ".".join([*pieces[:keep], imported[dots:]]).strip(".")

    @staticmethod
    def _resolve_module(name: str, modules: dict[str, Symbol]) -> Symbol | None:
        if name in modules:
            return modules[name]
        candidates = [key for key in modules if key.startswith(name + ".") or name.startswith(key + ".")]
        return modules[candidates[0]] if len(candidates) == 1 else None

    @staticmethod
    def _format_call(func: ast.expr) -> str:
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            return f"{PythonScanner._format_call(func.value)}.{func.attr}"
        return "<dynamic>"

    @staticmethod
    def _attribute_parts(node: ast.expr) -> list[str] | None:
        if isinstance(node, ast.Name):
            return [node.id]
        if isinstance(node, ast.Attribute):
            prefix = PythonScanner._attribute_parts(node.value)
            return [*prefix, node.attr] if prefix else None
        return None

    @staticmethod
    def _resolve_call(func: ast.expr, visitor: _ModuleVisitor, scope: tuple[str, ...],
                      class_name: str | None, symbols: dict[str, Symbol]) -> tuple[list[Symbol], str]:
        module = visitor.module.qualified_name
        qualified: list[str] = []
        certainty = "high"
        if isinstance(func, ast.Name):
            alias_target = visitor.aliases.get(func.id)
            if alias_target:
                qualified.append(PythonScanner._resolve_relative(alias_target, module))
            else:
                for count in range(len(scope), -1, -1):
                    prefix = ".".join((module, *scope[:count]))
                    qualified.append(f"{prefix}.{func.id}" if prefix else func.id)
        elif isinstance(func, ast.Attribute):
            base = func.value
            if isinstance(base, ast.Name) and base.id == "self" and class_name:
                qualified.append(f"{class_name}.{func.attr}")
                certainty = "high"
            else:
                parts = PythonScanner._attribute_parts(func)
                if not parts:
                    return [], "unresolved"
                if parts[0] in visitor.aliases:
                    imported = PythonScanner._resolve_relative(visitor.aliases[parts[0]], module)
                    qualified.append(".".join([imported, *parts[1:]]))
                else:
                    qualified.append(".".join([module, *parts]))
                certainty = "medium"
        else:
            return [], "unresolved"
        for name in qualified:
            if name in symbols:
                return [symbols[name]], certainty
        # No global same-name guessing: it created false links across unrelated code.
        return [], "unresolved"
