import tempfile
import unittest
from pathlib import Path

from reporadar.scanner import PythonScanner


class ScannerTests(unittest.TestCase):
    def test_extracts_symbols_and_local_edges(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("from .core import run\n")
            (root / "pkg" / "core.py").write_text("class Worker:\n    def run(self):\n        return helper()\n\ndef helper():\n    return 1\n")
            (root / "tests" / "test_core.py").write_text("from pkg.core import helper\n")
            (root / "pyproject.toml").write_text("[tool.pytest.ini_options]\n")
            result = PythonScanner().scan(root)
            names = {s.qualified_name for s in result.symbols}
            self.assertIn("pkg.core.Worker", names)
            self.assertIn("pkg.core.helper", names)
            self.assertTrue(any(e.relation == "IMPORTS" for e in result.edges))
            self.assertTrue(any(e.relation == "TEST_CONFIG" for e in result.edges))

    def test_scope_and_alias_aware_call_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pkg").mkdir()
            (root / "pkg" / "core.py").write_text(
                "def helper(): return 1\n"
                "class Worker:\n"
                "    def helper(self): return 2\n"
                "    def run(self): return self.helper()\n")
            (root / "pkg" / "caller.py").write_text(
                "from .core import helper as compute\n"
                "def run(): return compute()\n")
            (root / "pkg" / "module_caller.py").write_text(
                "import pkg.core as core\n"
                "def run(): return core.helper()\n")
            result = PythonScanner().scan(root)
            by_name = {symbol.qualified_name: symbol for symbol in result.symbols}
            calls = [edge for edge in result.edges if edge.relation == "CALLS"]
            self.assertTrue(any(e.source == by_name["pkg.caller.run"].id and e.target == by_name["pkg.core.helper"].id for e in calls))
            self.assertTrue(any(e.source == by_name["pkg.module_caller.run"].id and e.target == by_name["pkg.core.helper"].id for e in calls))
            self.assertTrue(any(e.source == by_name["pkg.core.Worker.run"].id and e.target == by_name["pkg.core.Worker.helper"].id for e in calls))
            self.assertTrue(all(e.confidence in {"high", "medium"} for e in calls))

    def test_pytest_custom_testpaths_and_filename_pattern(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checks").mkdir()
            (root / "checks" / "spec_prices.py").write_text("def test_total(): pass\n")
            (root / "pyproject.toml").write_text(
                '[tool.pytest.ini_options]\ntestpaths = ["checks"]\npython_files = ["spec_*.py"]\n')
            result = PythonScanner().scan(root)
            test_module = next(s for s in result.symbols if s.kind == "Module" and s.path == "checks/spec_prices.py")
            config = next(s for s in result.symbols if s.kind == "Config")
            self.assertTrue(any(e.relation == "TEST_CONFIG" and e.source == test_module.id and e.target == config.id for e in result.edges))

    def test_syntax_error_is_reported_and_other_files_continue(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad.py").write_text("def broken(:\n")
            (root / "good.py").write_text("def fine(): pass\n")
            result = PythonScanner().scan(root)
            self.assertTrue(result.warnings)
            self.assertTrue(any(s.name == "fine" for s in result.symbols))


if __name__ == "__main__": unittest.main()
