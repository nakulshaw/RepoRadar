"""Relate tests include a subprocess reopen to verify on-disk persistence."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import relate  # noqa: F401
except ImportError:
    relate = None

from reporadar.graph import RelateStore
from reporadar.scanner import PythonScanner


@unittest.skipIf(relate is None, "install relate-db to run embedded database integration tests")
class RelateIntegrationTests(unittest.TestCase):
    def test_upsert_impact_and_fresh_process_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sample"
            (root / "app").mkdir(parents=True)
            (root / "tests").mkdir()
            (root / "app" / "core.py").write_text("def compute():\n    return 42\n")
            (root / "app" / "service.py").write_text("from app.core import compute\ndef execute():\n    return compute()\n")
            (root / "tests" / "test_core.py").write_text("from app.core import compute\ndef test_compute(): return compute()\n")
            db = Path(tmp) / "graph.rl"
            store = RelateStore(db)
            scan = PythonScanner().scan(root)
            counts = store.index(scan)
            self.assertGreater(counts["symbols"], 0)
            self.assertEqual(store.repository_relationship_count(str(root.resolve())), counts["relationships"])
            target = store.resolve("app.core.compute")
            self.assertEqual(len(target), 1)
            impact = store.impact_paths(target[0]["id"])
            self.assertTrue(impact)
            code = "from reporadar.graph import RelateStore; print(RelateStore(r'%s').count()['symbols'])" % db
            env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
            reopened = subprocess.check_output([sys.executable, "-c", code], env=env, text=True).strip()
            self.assertEqual(int(reopened), counts["symbols"])


if __name__ == "__main__": unittest.main()
