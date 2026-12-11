import tempfile
import unittest
import subprocess
from pathlib import Path
from unittest.mock import patch

from reporadar.coverage_analysis import edges_from_coverage, run_test_impact_job
from reporadar.scanner import PythonScanner


class CoverageAnalysisTests(unittest.TestCase):
    def test_whole_coverage_job_returns_cli_result(self):
        class Process:
            pid = 42
            returncode = 0

            def communicate(self, timeout):
                self.timeout = timeout
                return '{"tests_exit_code": 0, "coverage_edges": 2, "runtime_calls": 1, "pytest_succeeded": true}', None

        process = Process()
        with patch("reporadar.coverage_analysis.subprocess.Popen", return_value=process):
            with tempfile.TemporaryDirectory() as tmp:
                result = run_test_impact_job(str(Path(tmp)), Path(tmp) / "graph.rl", timeout_seconds=30)
        self.assertTrue(result["pytest_succeeded"])
        self.assertEqual(process.timeout, 30)

    def test_whole_coverage_job_kills_process_group_at_deadline(self):
        class Process:
            pid = 42
            returncode = -9

            def __init__(self):
                self.calls = 0

            def communicate(self, timeout=None):
                self.calls += 1
                if self.calls == 1:
                    raise subprocess.TimeoutExpired("coverage", timeout, output="still running")
                return "still running", None

        process = Process()
        with patch("reporadar.coverage_analysis.subprocess.Popen", return_value=process):
            with patch("reporadar.coverage_analysis.os.killpg") as kill_group:
                with self.assertRaisesRegex(TimeoutError, "total"):
                    with tempfile.TemporaryDirectory() as tmp:
                        run_test_impact_job(str(Path(tmp)), Path(tmp) / "graph.rl", timeout_seconds=10)
        kill_group.assert_called_once()

    def test_maps_per_test_runtime_contexts_to_enclosing_function(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("def calculate():\n    return 42\n")
            (root / "tests").mkdir()
            (root / "tests" / "test_app.py").write_text("from app import calculate\ndef test_calculate():\n    assert calculate() == 42\n")
            scan = PythonScanner().scan(root)
            contexts = {str(root / "app.py"): {
                2: ["tests/test_app.py::test_calculate|run", "tests/test_app.py::test_other|setup"]}}
            edges = edges_from_coverage(root, scan, contexts)
            target = next(s for s in scan.symbols if s.qualified_name == "app.calculate")
            test = next(s for s in scan.symbols if s.qualified_name == "tests.test_app.test_calculate")
            self.assertEqual(len(edges), 1)
            self.assertEqual((edges[0].source, edges[0].target), (test.id, target.id))
            self.assertEqual(edges[0].confidence, "observed")


if __name__ == "__main__": unittest.main()
