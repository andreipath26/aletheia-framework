"""Local document indexer and citation engine for Aletheia Framework."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from pydantic import BaseModel, Field

SUPPORTED_EXTENSIONS = {".txt", ".md", ".markdown", ".json", ".csv"}


class Citation(BaseModel):
    """A cited evidence excerpt traceable to a local file."""

    source_path: str
    relative_path: str
    line_start: int
    line_end: int
    excerpt: str
    score: float = 0.0


class DocumentChunk(BaseModel):
    """Chunk of an indexed document."""

    source_path: str
    relative_path: str
    line_start: int
    line_end: int
    text: str


class LocalIndexer:
    """Indexes a local folder and retrieves cited passages."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.chunks: list[DocumentChunk] = []

    def index(self, chunk_size_lines: int = 20) -> int:
        """Indexes all supported files under root_dir."""
        self.chunks.clear()
        if not self.root_dir.exists():
            return 0

        for path in self.root_dir.rglob("*"):
            if not path.is_symlink() and path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
                try:
                    rel_path = str(path.relative_to(self.root_dir))
                    with open(path, "r", encoding="utf-8", errors="replace") as f:
                        lines = f.readlines()

                    if not lines:
                        continue

                    # Chunk by lines
                    for i in range(0, len(lines), chunk_size_lines):
                        chunk_lines = lines[i : i + chunk_size_lines]
                        chunk_text = "".join(chunk_lines).strip()
                        if chunk_text:
                            self.chunks.append(
                                DocumentChunk(
                                    source_path=str(path),
                                    relative_path=rel_path,
                                    line_start=i + 1,
                                    line_end=i + len(chunk_lines),
                                    text=chunk_text,
                                )
                            )
                except Exception:
                    continue

        return len(self.chunks)

    def retrieve(self, query: str, top_k: int = 3) -> list[Citation]:
        """Simple deterministic term-frequency matching for local retrieval."""
        terms = [t.lower() for t in query.split() if len(t) > 2]
        if not terms or not self.chunks:
            return []

        scored_chunks: list[tuple[float, DocumentChunk]] = []
        for chunk in self.chunks:
            lower_text = chunk.text.lower()
            matches = sum(lower_text.count(term) for term in terms)
            if matches > 0:
                scored_chunks.append((float(matches), chunk))

        scored_chunks.sort(key=lambda x: x[0], reverse=True)
        results: list[Citation] = []
        for score, chunk in scored_chunks[:top_k]:
            results.append(
                Citation(
                    source_path=chunk.source_path,
                    relative_path=chunk.relative_path,
                    line_start=chunk.line_start,
                    line_end=chunk.line_end,
                    excerpt=chunk.text[:300] + ("..." if len(chunk.text) > 300 else ""),
                    score=score,
                )
            )
        return results
