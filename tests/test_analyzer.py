import unittest

from reporadar.analyzer import ImpactAnalyzer


class FakeStore:
    def resolve(self, target):
        return [{"id": "target", "qualified_name": target, "kind": "Function",
                 "name": target.rsplit(".", 1)[-1], "path": "app.py", "line": 1}]

    def impact_paths(self, symbol_id, max_depth):
        return [
            {"id": "test", "kind": "Function", "name": "test_f", "qualified_name": "tests.test_f",
             "path": "tests/test_f.py", "line": 3, "distance": 1,
             "evidence": [{"type": "COVERS", "confidence": "observed", "line": 8, "evidence": "ran"}]},
            {"id": "test", "kind": "Function", "name": "test_f", "qualified_name": "tests.test_f",
             "path": "tests/test_f.py", "line": 3, "distance": 2,
             "evidence": [{"type": "CALLS", "confidence": "high", "line": 4, "evidence": "static"}]},
        ]


class AnalyzerTests(unittest.TestCase):
    def test_report_keeps_shortest_evidence_and_deduplicates_alternate_paths(self):
        report = ImpactAnalyzer(FakeStore()).analyze("app.calculate")
        self.assertEqual(len(report.tests), 1)
        self.assertEqual(report.tests[0].distance, 1)
        self.assertEqual(report.tests[0].reason, "COVERS")
        self.assertEqual([e["confidence"] for e in report.tests[0].evidence], ["observed"])


if __name__ == "__main__": unittest.main()
