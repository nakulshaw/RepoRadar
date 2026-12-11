from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path

from .analyzer import ImpactAnalyzer
from .coverage_analysis import run_pytest_coverage
from .graph import RelateStore
from .git_source import GitRepositorySource
from .scanner import PythonScanner


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reporadar", description="Index a Python repository and inspect change impact")
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan")
    source = scan.add_mutually_exclusive_group(required=True)
    source.add_argument("repository", nargs="?", type=Path, help="local repository directory")
    source.add_argument("--url", help="Git repository URL (HTTPS or SSH)")
    scan.add_argument("--db", type=Path, default=Path(".reporadar/graph.rl"))
    test_impact = sub.add_parser("test-impact", help="run pytest and record per-test runtime coverage evidence")
    test_source = test_impact.add_mutually_exclusive_group(required=True)
    test_source.add_argument("repository", nargs="?", type=Path, help="local repository directory")
    test_source.add_argument("--url", help="Git repository URL (HTTPS or SSH)")
    test_impact.add_argument("--db", type=Path, default=Path(".reporadar/graph.rl"))
    test_impact.add_argument("--timeout", type=int, default=120, help="stop pytest after this many seconds")
    impact = sub.add_parser("impact")
    impact.add_argument("target")
    impact.add_argument("--db", type=Path, default=Path(".reporadar/graph.rl"))
    impact.add_argument("--depth", type=int, default=5)
    return parser


def _execute(args: argparse.Namespace) -> None:
    store = RelateStore(args.db)
    scanner = PythonScanner()
    if args.command == "test-impact":
        if args.timeout < 1:
            raise ValueError("--timeout must be greater than zero")
        if args.url:
            source = GitRepositorySource(args.url)
            with source.checkout() as checkout:
                scan_result = scanner.scan(checkout, repository_id=source.repository_id)
                store.index(scan_result)
                outcome = run_pytest_coverage(
                    checkout, scan_result, store, timeout_seconds=args.timeout
                )
        else:
            scan_result = scanner.scan(args.repository)
            store.index(scan_result)
            outcome = run_pytest_coverage(
                args.repository, scan_result, store, timeout_seconds=args.timeout
            )
        print(json.dumps(outcome, indent=2))
        if not outcome["pytest_succeeded"]:
            raise SystemExit(int(outcome["tests_exit_code"]))
        return

    if args.command == "scan":
        if args.url:
            source = GitRepositorySource(args.url)
            with source.checkout() as checkout:
                result = scanner.scan(checkout, repository_id=source.repository_id)
                counts = store.index(result)
        else:
            result = scanner.scan(args.repository)
            counts = store.index(result)
        print(json.dumps({"indexed": counts, "warnings": result.warnings}, indent=2))
        return

    print(json.dumps(ImpactAnalyzer(store).analyze(args.target, args.depth).to_dict(), indent=2))


def main() -> None:
    parser = _parser()
    args = parser.parse_args()
    try:
        _execute(args)
    except SystemExit:
        raise
    except Exception as exc:
        if os.getenv("REPORADAR_DEBUG") == "1":
            traceback.print_exc()
        parser.exit(2, f"reporadar: error: {exc}\n")


if __name__ == "__main__":
    main()
