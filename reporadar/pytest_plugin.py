"""Pytest plugin that records executed Python-to-Python calls inside the repo."""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

_root = Path(os.environ.get("REPORADAR_REPO_ROOT", ".")).resolve()
_events_path = os.environ.get("REPORADAR_TRACE_FILE")
_symbols_path = os.environ.get("REPORADAR_TRACE_SYMBOLS")
_symbols: dict[str, list[dict[str, Any]]] = {}
_events: dict[tuple[str, str, str, int], dict[str, Any]] = {}


def pytest_configure(config: pytest.Config) -> None:
    global _symbols
    if _symbols_path and Path(_symbols_path).exists():
        _symbols = json.loads(Path(_symbols_path).read_text(encoding="utf-8"))


def _symbol(frame: Any) -> dict[str, Any] | None:
    try:
        rel = Path(frame.f_code.co_filename).resolve().relative_to(_root).as_posix()
    except (OSError, ValueError):
        return None
    qualname = getattr(frame.f_code, "co_qualname", frame.f_code.co_name).replace(".<locals>.", ".")
    candidates = [item for item in _symbols.get(rel, [])
                  if item["kind"] == "Function"
                  and (item["qualified_name"].endswith("." + qualname) or item["qualified_name"] == qualname)
                  and item["line"] <= frame.f_code.co_firstlineno <= item["end_line"]]
    if not candidates:
        return None
    return max(candidates, key=lambda item: item["qualified_name"].count("."))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item: pytest.Item):
    previous = sys.getprofile()
    previous_thread = threading.getprofile()
    old_test = os.environ.get("REPORADAR_ACTIVE_TEST")
    os.environ["REPORADAR_ACTIVE_TEST"] = item.nodeid

    def profiler(frame: Any, event: str, arg: Any) -> None:
        if previous is not None:
            previous(frame, event, arg)
        if event != "call" or frame.f_back is None:
            return
        caller, callee = _symbol(frame.f_back), _symbol(frame)
        if caller is None or callee is None or caller["id"] == callee["id"]:
            return
        line = frame.f_back.f_lineno
        key = (caller["id"], callee["id"], item.nodeid, line)
        _events[key] = {
            "source": caller["id"], "target": callee["id"],
            "line": line,
            "evidence": f"observed Python call during pytest test {item.nodeid}",
            "confidence": "observed",
        }

    def thread_profiler(frame: Any, event: str, arg: Any) -> None:
        if previous_thread is not None:
            previous_thread(frame, event, arg)
        if event != "call" or frame.f_back is None:
            return
        caller, callee = _symbol(frame.f_back), _symbol(frame)
        if caller is None or callee is None or caller["id"] == callee["id"]:
            return
        line = frame.f_back.f_lineno
        key = (caller["id"], callee["id"], item.nodeid, line)
        _events[key] = {
            "source": caller["id"], "target": callee["id"],
            "line": line,
            "evidence": f"observed Python call in test thread {item.nodeid}",
            "confidence": "observed",
        }

    sys.setprofile(profiler)
    threading.setprofile(thread_profiler)
    try:
        yield
    finally:
        sys.setprofile(previous)
        threading.setprofile(previous_thread)
        if old_test is None:
            os.environ.pop("REPORADAR_ACTIVE_TEST", None)
        else:
            os.environ["REPORADAR_ACTIVE_TEST"] = old_test


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if _events_path:
        Path(_events_path).write_text(json.dumps(list(_events.values()), indent=2), encoding="utf-8")
