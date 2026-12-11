from __future__ import annotations

from collections import defaultdict

from .explainer import ExplanationProvider, default_explainer
from .graph import RelateStore
from .models import ImpactItem, ImpactReport


class ImpactAnalyzer:
    def __init__(self, store: RelateStore, explainer: ExplanationProvider | None = None):
        self.store = store
        self.explainer = explainer or default_explainer()

    def analyze(self, target: str, max_depth: int = 5,
                repository_id: str | None = None) -> ImpactReport:
        candidates = (self.store.resolve(target, repository_id) if repository_id
                      else self.store.resolve(target))
        if not candidates:
            raise LookupError(f"No indexed symbol matches {target!r}")
        if len(candidates) > 1:
            choices = ", ".join(f"{x['qualified_name']} ({x['path']}:{x['line']})" for x in candidates[:8])
            raise ValueError(f"Ambiguous target {target!r}; use a qualified name. Matches: {choices}")
        selected = candidates[0]
        rows = (self.store.impact_paths(selected["id"], max_depth, repository_id)
                if repository_id else self.store.impact_paths(selected["id"], max_depth))
        rows_by_id: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            rows_by_id[row["id"]].append(row)
        unique: dict[str, ImpactItem] = {}
        for node_id, candidates in rows_by_id.items():
            shortest = min(row["distance"] for row in candidates)
            shortest_rows = [row for row in candidates if row["distance"] == shortest]
            evidence = []
            seen_evidence = set()
            for row in shortest_rows:
                for e in row.get("evidence") or []:
                    key = (e.get("type"), e.get("line"), e.get("evidence"), e.get("confidence"))
                    if key not in seen_evidence:
                        seen_evidence.add(key); evidence.append(e)
            row = shortest_rows[0]
            relation_types = list(dict.fromkeys(str(e.get("type", "relationship")) for e in evidence))
            reason = " → ".join(relation_types) or "connected dependency"
            unique[node_id] = ImpactItem(row["kind"], row["qualified_name"], row["path"], row["line"] or 1, shortest, reason, evidence)
        impacted: list[ImpactItem] = []
        tests: list[ImpactItem] = []
        for item in unique.values():
            if "test" in item.path.lower() or item.name.rsplit(".", 1)[-1].startswith("test_"):
                tests.append(item)
            else:
                impacted.append(item)
        raw = [x.__dict__ for x in impacted + tests]
        summary = self.explainer.explain(selected["qualified_name"], raw)
        warnings = ["Runtime profiling only observes tests and call paths that ran. Untested branches, subprocess work, native extension internals, and behavior not exercised under pytest may remain undiscovered.",
                    "Evidence confidence is attached to each relationship: runtime call and coverage links are observed; high/medium static links are source-based estimates."]
        provider_error = getattr(self.explainer, "last_error", None)
        if provider_error:
            warnings.append(f"AI explanation provider failed; deterministic fallback was used: {provider_error}")
        return ImpactReport(selected, summary, impacted, tests, warnings)
