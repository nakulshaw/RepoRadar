"""Opt-in pytest execution and per-test runtime coverage links."""

from __future__ import annotations

import os
import json
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from .graph import RelateStore
from .models import Edge, ScanResult, Symbol


def run_test_impact_job(repository: str, db_path: str | Path,
                        timeout_seconds: int = 120) -> dict[str, int | bool]:
    """Run checkout, scan, indexing, pytest and evidence storage under one deadline."""
    if timeout_seconds < 1:
        raise ValueError("timeout_seconds must be greater than zero")
    database = Path(db_path).expanduser().resolve()
    command = [
        sys.executable, "-m", "reporadar.cli", "test-impact",
        "--db", str(database), "--timeout", str(timeout_seconds),
    ]
    if repository.startswith("git:"):
        command.extend(["--url", repository[4:]])
    else:
        command.append(str(Path(repository).expanduser().resolve()))

    process = subprocess.Popen(
        command,
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=(os.name == "posix"),
    )
    try:
        output, _ = process.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        # Kill the entire process group so pytest descendants cannot keep the
        # captured output pipe open after the top-level CLI process is stopped.
        if os.name == "posix":
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            process.kill()
        output, _ = process.communicate()
        if not output:
            output = exc.stdout or ""
        if isinstance(output, bytes):
            output = output.decode(errors="replace")
        tail = output[-4000:].strip()
        details = f"\n\nLast output:\n{tail}" if tail else ""
        raise TimeoutError(
            f"Runtime coverage was stopped after {timeout_seconds} seconds total. "
            "This limit includes downloading the repository, scanning it, running pytest, "
            "and saving graph evidence." + details
        ) from exc

    try:
        result = json.loads(output)
    except (TypeError, json.JSONDecodeError) as exc:
        detail = (output or "").strip()[-4000:]
        raise RuntimeError(detail or "Runtime coverage ended without a result") from exc
    if not isinstance(result, dict) or "tests_exit_code" not in result:
        raise RuntimeError((output or "Runtime coverage process failed").strip()[-4000:])
    return result


def edges_from_coverage(root: str | Path, scan: ScanResult,
                        contexts_by_file: dict[str, dict[int, list[str]]]) -> list[Edge]:
    """Map pytest-cov test contexts and executed lines onto scanned functions."""
    root = Path(root).resolve()
    symbols_by_path: dict[str, list[Symbol]] = {}
    for symbol in scan.symbols:
        symbols_by_path.setdefault(symbol.path, []).append(symbol)
    test_modules = {symbol.path: symbol for symbol in scan.symbols if symbol.kind == "Module"}
    unique: dict[tuple[str, str, int], Edge] = {}

    for filename, line_contexts in contexts_by_file.items():
        try:
            relative = Path(filename).resolve().relative_to(root).as_posix()
        except (OSError, ValueError):
            continue
        candidates = symbols_by_path.get(relative, [])
        functions = [s for s in candidates if s.kind == "Function"]
        for line, contexts in line_contexts.items():
            covered = [s for s in functions if s.line <= line <= s.end_line]
            if not covered:
                continue
            target = max(covered, key=lambda s: s.qualified_name.count("."))
            for context in contexts:
                if not context.endswith("|run"):
                    continue
                test_id = context[:-4]
                node_parts = test_id.split("::")
                test_path = Path(node_parts[0]).as_posix()
                test_candidates = [s for s in symbols_by_path.get(test_path, [])
                                   if s.kind == "Function" and s.name == node_parts[-1]]
                test_symbol = test_candidates[0] if len(test_candidates) == 1 else test_modules.get(test_path)
                if test_symbol is None or test_symbol.id == target.id:
                    continue
                key = (test_symbol.id, target.id, line)
                unique[key] = Edge(test_symbol.id, "COVERS", target.id, line,
                    f"executed at {relative}:{line} under pytest test {test_id}", "observed")
    return list(unique.values())


def run_pytest_coverage(root: str | Path, scan: ScanResult, store: RelateStore,
                        pytest_args: list[str] | None = None,
                        timeout_seconds: int = 120) -> dict[str, int | bool]:
    """Run an explicit pytest request with per-test coverage and persist observed edges."""
    try:
        from coverage import CoverageData
    except ImportError as exc:
        raise RuntimeError("Runtime test linkage needs coverage.py and pytest-cov; install project dev dependencies") from exc
    root = Path(root).resolve()
    with tempfile.TemporaryDirectory(prefix="reporadar-coverage-") as tmp:
        coverage_file = Path(tmp) / ".coverage"
        trace_file = Path(tmp) / "runtime-calls.json"
        symbol_file = Path(tmp) / "symbols.json"
        symbol_index: dict[str, list[dict[str, object]]] = {}
        for symbol in scan.symbols:
            if symbol.kind == "Function":
                symbol_index.setdefault(symbol.path, []).append({
                    "id": symbol.id, "kind": symbol.kind,
                    "qualified_name": symbol.qualified_name,
                    "line": symbol.line, "end_line": symbol.end_line,
                })
        symbol_file.write_text(json.dumps(symbol_index), encoding="utf-8")
        env = dict(os.environ)
        env["COVERAGE_FILE"] = str(coverage_file)
        # Python 3.14's sysmon coverage core does not support pytest's dynamic
        # per-test contexts; force the compatible tracer for this run.
        env["COVERAGE_CORE"] = "ctrace"
        env["REPORADAR_TRACE_SYMBOLS"] = str(symbol_file)
        env["REPORADAR_TRACE_FILE"] = str(trace_file)
        env["REPORADAR_REPO_ROOT"] = str(root)
        existing_pythonpath = env.get("PYTHONPATH")
        env["PYTHONPATH"] = str(root) + (os.pathsep + existing_pythonpath if existing_pythonpath else "")
        command = [sys.executable, "-m", "pytest", "-p", "reporadar.pytest_plugin",
                   "--cov=.", "--cov-context=test", "--cov-report=", *(pytest_args or [])]
        try:
            completed = subprocess.run(
                command,
                cwd=root,
                env=env,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            partial_output = exc.stdout or ""
            if isinstance(partial_output, bytes):
                partial_output = partial_output.decode(errors="replace")
            tail = partial_output[-4000:].strip()
            details = f"\n\nLast pytest output:\n{tail}" if tail else ""
            raise TimeoutError(
                f"Pytest was stopped after {timeout_seconds} seconds. "
                "Increase the timeout or run a smaller test selection." + details
            ) from exc
        if not coverage_file.exists():
            raise RuntimeError("pytest-cov produced no coverage data; verify pytest and pytest-cov are installed in this environment")
        data = CoverageData(basename=str(coverage_file))
        data.read()
        contexts: dict[str, dict[int, list[str]]] = {}
        for filename in data.measured_files():
            by_line = data.contexts_by_lineno(filename) or {}
            if by_line:
                contexts[filename] = by_line
        edges = edges_from_coverage(root, scan, contexts)
        if trace_file.exists():
            for event in json.loads(trace_file.read_text(encoding="utf-8")):
                edges.append(Edge(event["source"], "RUNTIME_CALLS", event["target"],
                                  event["line"], event["evidence"], event["confidence"]))
        store.add_edges(scan.root, edges)
        runtime_calls = sum(edge.relation == "RUNTIME_CALLS" for edge in edges)
        coverage_links = sum(edge.relation == "COVERS" for edge in edges)
        return {"tests_exit_code": completed.returncode, "coverage_edges": coverage_links,
                "runtime_calls": runtime_calls,
                "pytest_succeeded": completed.returncode == 0}
