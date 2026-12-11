from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Symbol:
    id: str
    kind: str
    name: str
    qualified_name: str
    path: str
    line: int
    end_line: int
    docstring: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Edge:
    source: str
    relation: str
    target: str
    line: int | None = None
    evidence: str = ""
    confidence: str = "static"


@dataclass
class ScanResult:
    root: str
    symbols: list[Symbol] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"root": self.root, "symbols": [asdict(x) for x in self.symbols],
                "edges": [asdict(x) for x in self.edges], "warnings": self.warnings}


@dataclass
class ImpactItem:
    kind: str
    name: str
    path: str
    line: int
    distance: int
    reason: str
    evidence: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ImpactReport:
    target: dict[str, Any]
    summary: str
    impacted: list[ImpactItem]
    tests: list[ImpactItem]
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {"target": self.target, "summary": self.summary,
                "impacted": [asdict(x) for x in self.impacted],
                "tests": [asdict(x) for x in self.tests], "warnings": self.warnings}
