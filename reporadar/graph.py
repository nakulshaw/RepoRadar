from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    import relate
except ImportError:  # Allows scanner-only use; storage requires relate-db.
    relate = None

from .models import Edge, ScanResult, Symbol


class RelateStore:
    """Persistent Relate graph store. Connections are opened and closed per operation."""

    def __init__(self, path: str | Path):
        if relate is None:
            raise RuntimeError("Relate is not installed. Install requirements.txt (relate-db).")
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)

    def _connect(self):
        return relate.connect(self.path)

    @staticmethod
    def _chunks(items: list[dict[str, Any]], size: int = 500):
        for start in range(0, len(items), size):
            yield items[start:start + size]

    def index(self, scan: ScanResult) -> dict[str, int]:
        conn = self._connect()
        try:
            conn.autocommit = False
            # Remove the previous snapshot for this repository so deleted files and
            # obsolete edges cannot survive a re-index.
            conn.execute("MATCH (r:Repository {path: $path})-[:CONTAINS]->(n:CodeSymbol) DETACH DELETE n", {"path": scan.root})
            conn.execute("MERGE (r:Repository {path: $path}) SET r.indexed_at = datetime()", {"path": scan.root})
            # Bulk UNWIND keeps database round-trips bounded for large repositories.
            # Relate properties accept scalar graph values; encode arbitrary scanner
            # metadata as JSON text instead of assigning a nested map to each node.
            symbols = [
                {"id": s.id, "kind": s.kind, "name": s.name, "qualified": s.qualified_name,
                 "path": s.path, "line": s.line, "end_line": s.end_line,
                 "docstring": s.docstring, "metadata_json": json.dumps(s.metadata, sort_keys=True)}
                for s in scan.symbols
            ]
            for batch in self._chunks(symbols):
                conn.execute(
                    "UNWIND $rows AS s MERGE (n:CodeSymbol {id: s.id}) "
                    "SET n.kind=s.kind, n.name=s.name, n.qualified_name=s.qualified, "
                    "n.path=s.path, n.line=s.line, n.end_line=s.end_line, "
                    "n.docstring=s.docstring, n.metadata_json=s.metadata_json",
                    {"rows": batch},
                )
                conn.execute(
                    "UNWIND $rows AS s MATCH (r:Repository {path: $root}) "
                    "MATCH (n:CodeSymbol {id: s.id}) MERGE (r)-[:CONTAINS]->(n)",
                    {"root": scan.root, "rows": batch},
                )

            grouped_edges: dict[str, list[dict[str, Any]]] = {}
            for edge in scan.edges:
                relation = self._relation(edge.relation)
                grouped_edges.setdefault(relation, []).append({
                    "source": edge.source, "target": edge.target, "line": edge.line or 0,
                    "evidence": edge.evidence, "confidence": edge.confidence,
                })
            for relation, rows in grouped_edges.items():
                query = (
                    "UNWIND $rows AS e MATCH (a:CodeSymbol {id: e.source}), "
                    f"(b:CodeSymbol {{id: e.target}}) MERGE (a)-[r:{relation}]->(b) "
                    "SET r.line=e.line, r.evidence=e.evidence, r.confidence=e.confidence"
                )
                for batch in self._chunks(rows):
                    conn.execute(query, {"rows": batch})
            conn.commit()
            conn.flush()
            return {"symbols": len(scan.symbols), "relationships": len(scan.edges)}
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def add_edges(self, repository_id: str, edges: list[Edge]) -> int:
        """Add supplemental evidence to an already indexed repository snapshot."""
        conn = self._connect()
        try:
            conn.autocommit = False
            for edge in edges:
                relation = self._relation(edge.relation)
                conn.execute("MATCH (r:Repository {path: $root})-[:CONTAINS]->(a:CodeSymbol {id: $source}), (r)-[:CONTAINS]->(b:CodeSymbol {id: $target}) MERGE (a)-[e:" + relation + " {line: $line, evidence: $evidence}]->(b) SET e.confidence=$confidence",
                    {"root": repository_id, "source": edge.source, "target": edge.target,
                     "line": edge.line or 0, "evidence": edge.evidence, "confidence": edge.confidence})
            conn.commit(); conn.flush()
            return len(edges)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _relation(name: str) -> str:
        if not name.replace("_", "").isalnum() or not name.isupper():
            raise ValueError(f"Unsafe relationship type: {name}")
        return name

    def search_symbols(self, repository_id: str, query: str = "", limit: int = 150) -> list[dict[str, Any]]:
        """List matching scan targets within one indexed repository."""
        limit = max(1, min(int(limit), 500))
        statement = (
            "MATCH (r:Repository {path: $root})-[:CONTAINS]->(n:CodeSymbol) "
            "WHERE n.kind IN ['Function', 'Class', 'Module'] "
            "AND ($query = '' OR n.name CONTAINS $query OR n.qualified_name CONTAINS $query OR n.path CONTAINS $query) "
            "RETURN n.id AS id, n.kind AS kind, n.name AS name, n.qualified_name AS qualified_name, "
            "n.path AS path, n.line AS line ORDER BY n.path, n.line LIMIT $limit"
        )
        with self._connect() as conn:
            rows = conn.execute(statement, {"root": repository_id, "query": query.strip(), "limit": limit}).fetchall()
        return [dict(row) for row in rows]

    def impact_paths(self, symbol_id: str, max_depth: int = 5,
                     repository_id: str | None = None) -> list[dict[str, Any]]:
        depth = max(1, min(int(max_depth), 8))
        if repository_id:
            query = (f"MATCH (repo:Repository {{path: $repository_id}})-[:CONTAINS]->(t:CodeSymbol {{id: $id}}) "
                     f"MATCH p=(n:CodeSymbol)-[:IMPORTS|CALLS|COVERS|RUNTIME_CALLS*1..{depth}]->(t) "
                     "RETURN n.id AS id, n.kind AS kind, n.name AS name, n.qualified_name AS qualified_name, "
                     "n.path AS path, n.line AS line, length(p) AS distance, "
                     "[r IN relationships(p) | {type: type(r), line: r.line, evidence: r.evidence, confidence: r.confidence}] AS evidence "
                     "ORDER BY distance, path, line")
            params = {"id": symbol_id, "repository_id": repository_id}
        else:
            query = f"MATCH p=(n:CodeSymbol)-[:IMPORTS|CALLS|COVERS|RUNTIME_CALLS*1..{depth}]->(t:CodeSymbol {{id: $id}}) RETURN n.id AS id, n.kind AS kind, n.name AS name, n.qualified_name AS qualified_name, n.path AS path, n.line AS line, length(p) AS distance, [r IN relationships(p) | {{type: type(r), line: r.line, evidence: r.evidence, confidence: r.confidence}}] AS evidence ORDER BY distance, path, line"
            params = {"id": symbol_id}
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(query, params).fetchall()]

    def count(self) -> dict[str, int]:
        with self._connect() as conn:
            n = conn.execute("MATCH (n:CodeSymbol) RETURN count(n) AS n").single()["n"]
            r = conn.execute("MATCH (:CodeSymbol)-[r]->(:CodeSymbol) RETURN count(r) AS n").single()["n"]
        return {"symbols": n, "relationships": r}

    def list_repositories(self) -> list[dict[str, Any]]:
        statement = (
            "MATCH (r:Repository) OPTIONAL MATCH (r)-[:CONTAINS]->(n:CodeSymbol) "
            "RETURN r.path AS repository_id, count(n) AS symbols, r.indexed_at AS indexed_at "
            "ORDER BY repository_id"
        )
        with self._connect() as conn:
            repositories = []
            for result in conn.execute(statement).fetchall():
                row = dict(result)
                indexed_at = row.get("indexed_at")
                if hasattr(indexed_at, "text"):
                    row["indexed_at"] = indexed_at.text
                repositories.append(row)
            return repositories

    def repository_relationship_count(self, repository_id: str) -> int:
        statement = (
            "MATCH (r:Repository {path: $root})-[:CONTAINS]->(a:CodeSymbol)-[e]->(b:CodeSymbol) "
            "MATCH (r)-[:CONTAINS]->(b) RETURN count(e) AS relationships"
        )
        with self._connect() as conn:
            row = conn.execute(statement, {"root": repository_id}).single()
        return int(row["relationships"]) if row else 0

    def delete_repository(self, repository_id: str) -> None:
        """Remove one repository and its indexed code graph from the store."""
        conn = self._connect()
        try:
            conn.autocommit = False
            conn.execute(
                "MATCH (r:Repository {path: $root})-[:CONTAINS]->(n:CodeSymbol) DETACH DELETE n",
                {"root": repository_id},
            )
            conn.execute("MATCH (r:Repository {path: $root}) DELETE r", {"root": repository_id})
            conn.commit()
            conn.flush()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def resolve(self, target: str, repository_id: str | None = None) -> list[dict[str, Any]]:
        match = "MATCH (r:Repository {path: $repository_id})-[:CONTAINS]->(n:CodeSymbol)" if repository_id else "MATCH (n:CodeSymbol)"
        statement = (
            f"{match} WHERE n.name=$target OR n.qualified_name=$target OR n.path=$target OR n.id=$target "
            "RETURN n.id AS id, n.kind AS kind, n.name AS name, n.qualified_name AS qualified_name, "
            "n.path AS path, n.line AS line ORDER BY n.path, n.line"
        )
        params = {"target": target}
        if repository_id:
            params["repository_id"] = repository_id
        with self._connect() as conn:
            rows = conn.execute(statement, params).fetchall()
        return [dict(row) for row in rows]

    def relationships(self, repository_id: str, symbol_id: str = "",
                      relation_type: str = "", limit: int = 100) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        statement = (
            "MATCH (r:Repository {path: $repository_id})-[:CONTAINS]->(a:CodeSymbol) "
            "MATCH (r)-[:CONTAINS]->(b:CodeSymbol) MATCH (a)-[e]->(b) "
            "WHERE ($symbol_id = '' OR a.id = $symbol_id OR b.id = $symbol_id) "
            "AND ($relation_type = '' OR type(e) = $relation_type) "
            "RETURN a.id AS source_id, a.qualified_name AS source, a.path AS source_path, "
            "b.id AS target_id, b.qualified_name AS target, b.path AS target_path, "
            "type(e) AS relation, e.line AS line, e.evidence AS evidence, e.confidence AS confidence "
            "ORDER BY source_path, line LIMIT $limit"
        )
        params = {"repository_id": repository_id, "symbol_id": symbol_id,
                  "relation_type": relation_type.upper(), "limit": limit}
        with self._connect() as conn:
            rows = conn.execute(statement, params).fetchall()
        return [dict(row) for row in rows]
