"""Export an indexed Markdown knowledge graph as the open JSON Canvas format."""

from __future__ import annotations

import hashlib
from pathlib import PurePosixPath
from typing import Any

from aletheia.ingestion.indexer import LocalIndexer


def build_json_canvas(indexer: LocalIndexer) -> dict[str, Any]:
    """Build a deterministic, source-linked Canvas document from indexed notes."""
    paths = sorted(indexer.note_links, key=str.casefold)
    known_paths = {path.casefold(): path for path in paths}
    lookup: dict[str, str] = {}
    for path in paths:
        pure = PurePosixPath(path)
        lookup[pure.stem.casefold()] = path
        lookup[str(pure.with_suffix("")).casefold()] = path

    def resolve(target: str) -> str | None:
        normalized = target.replace("\\", "/").strip().casefold()
        if normalized in known_paths:
            return known_paths[normalized]
        if normalized.endswith(".md"):
            normalized = normalized[:-3]
        return lookup.get(normalized) or lookup.get(PurePosixPath(normalized).stem)

    node_ids = {
        path: hashlib.sha256(("note:" + path).encode("utf-8")).hexdigest()[:16]
        for path in paths
    }
    nodes: list[dict[str, Any]] = []
    for index, path in enumerate(paths):
        nodes.append({
            "id": node_ids[path],
            "type": "file",
            "x": (index % 4) * 440,
            "y": (index // 4) * 260,
            "width": 360,
            "height": 200,
            "file": path,
        })

    edges: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for source in paths:
        for target_name in indexer.note_links.get(source, []):
            target = resolve(target_name)
            if target is None or target == source or (source, target) in seen:
                continue
            seen.add((source, target))
            edge_id = hashlib.sha256(f"link:{source}:{target}".encode("utf-8")).hexdigest()[:16]
            edges.append({
                "id": edge_id,
                "fromNode": node_ids[source],
                "toNode": node_ids[target],
                "toEnd": "arrow",
            })
    return {"nodes": nodes, "edges": edges}
