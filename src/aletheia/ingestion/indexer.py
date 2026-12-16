"""Local document indexer and citation engine for Aletheia Framework."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from html.parser import HTMLParser
from typing import Any
from pydantic import BaseModel, Field
import yaml

SUPPORTED_EXTENSIONS = {".txt", ".md", ".markdown", ".json", ".csv", ".html", ".htm", ".canvas"}
EXCLUDED_DIRS = {".git", ".obsidian", ".trash", "node_modules", "__pycache__"}
_WIKILINK = re.compile(r"!?\[\[([^\]]+)\]\]")
_TAG = re.compile(r"(?<!\w)#([\w/-]+)", re.UNICODE)
_WORD = re.compile(r"[\w]+", re.UNICODE)
_STOP_WORDS = {"the", "and", "for", "with", "from", "that", "this", "what", "when", "where", "how", "are", "was", "were", "you", "your", "does", "into"}


class Citation(BaseModel):
    """A cited evidence excerpt traceable to a local file."""

    source_path: str
    relative_path: str
    line_start: int
    line_end: int
    excerpt: str
    score: float = 0.0
    title: str | None = None
    tags: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    properties: dict[str, Any] = Field(default_factory=dict)
    source_url: str | None = None
    related_notes: list[str] = Field(default_factory=list)


class DocumentChunk(BaseModel):
    """Chunk of an indexed document."""

    source_path: str
    relative_path: str
    line_start: int
    line_end: int
    text: str
    title: str | None = None
    tags: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    properties: dict[str, Any] = Field(default_factory=dict)
    wikilinks: list[str] = Field(default_factory=list)


class _VisibleText(HTMLParser):
    """Extract visible HTML text while retaining approximate source line numbers."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: dict[int, list[str]] = {}
        self.hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "template"}:
            self.hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "template"} and self.hidden_depth:
            self.hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.hidden_depth or not data.strip():
            return
        line = self.getpos()[0]
        self.lines.setdefault(line, []).append(data.strip())


class LocalIndexer:
    """Indexes a local folder and retrieves cited passages."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.chunks: list[DocumentChunk] = []
        self.note_links: dict[str, list[str]] = {}
        self.note_properties: dict[str, dict[str, Any]] = {}

    def index(self, chunk_size_lines: int = 20) -> int:
        """Indexes all supported files under root_dir."""
        self.chunks.clear()
        self.note_links.clear()
        self.note_properties.clear()
        if not self.root_dir.exists():
            return 0
        for path in sorted(self.root_dir.rglob("*")):
            try:
                relative_parts = path.relative_to(self.root_dir).parts
            except ValueError:
                continue
            if any(part in EXCLUDED_DIRS for part in relative_parts):
                continue
            if not path.is_symlink() and path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
                try:
                    rel_path = str(path.relative_to(self.root_dir))
                    with open(path, "r", encoding="utf-8", errors="replace") as f:
                        lines = f.readlines()

                    title, tags, aliases, properties, body_start = self._metadata(lines, path.stem)
                    self.note_properties[rel_path] = properties
                    links = self._wikilinks(lines[body_start:]) if path.suffix.lower() in {".md", ".markdown"} else []
                    if path.suffix.lower() in {".md", ".markdown"}:
                        self.note_links[rel_path] = links
                    if path.suffix.lower() in {".html", ".htm"}:
                        parser = _VisibleText()
                        parser.feed("".join(lines))
                        lines = ["\n"] * (max(parser.lines, default=1))
                        for source_line, parts in parser.lines.items():
                            lines[source_line - 1] = " ".join(parts) + "\n"
                        body_start = 0
                    if path.suffix.lower() in {".md", ".markdown"}:
                        lines = self._hide_comments(lines)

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
                                    title=title,
                                    tags=tags,
                                    aliases=aliases,
                                    properties=properties,
                                    wikilinks=links,
                                )
                            )
                except Exception:
                    continue

        return len(self.chunks)

    def retrieve(self, query: str, top_k: int = 3) -> list[Citation]:
        """Deterministic lexical retrieval with source metadata and exact line citations."""
        terms = [t for t in self._terms(query) if len(t) > 2 and t not in _STOP_WORDS]
        if not terms or not self.chunks:
            return []

        scored_chunks: list[tuple[float, DocumentChunk]] = []
        for chunk in self.chunks:
            lower_text = chunk.text.lower()
            word_counts: dict[str, int] = {}
            for word in self._terms(lower_text):
                word_counts[word] = word_counts.get(word, 0) + 1
            matches = sum(min(word_counts.get(term, 0), 4) for term in terms)
            title_match = sum(term in (chunk.title or "").lower() for term in terms)
            metadata_match = sum(any(term in value.lower() for value in chunk.tags) for term in terms)
            alias_match = sum(any(term in value.casefold() for value in chunk.aliases) for term in terms)
            phrase_bonus = 2 if query.strip() and query.casefold() in lower_text else 0
            score = matches + title_match * 2 + metadata_match + alias_match * 2 + phrase_bonus
            if score > 0:
                scored_chunks.append((float(score), chunk))

        scored_chunks.sort(key=lambda x: (-x[0], x[1].relative_path.casefold(), x[1].line_start))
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
                    title=chunk.title,
                    tags=chunk.tags,
                    aliases=chunk.aliases,
                    properties=chunk.properties,
                    source_url=self._source_url(chunk.properties),
                    related_notes=self.note_links.get(chunk.relative_path, []),
                )
            )
        return results

    @staticmethod
    def _terms(text: str) -> list[str]:
        return [word.casefold() for word in _WORD.findall(text)]

    @staticmethod
    def _wikilinks(lines: list[str]) -> list[str]:
        links: list[str] = []
        for line in lines:
            for match in _WIKILINK.finditer(line):
                target = match.group(1).split("|", 1)[0].split("#", 1)[0].strip()
                if target and target not in links:
                    links.append(target)
        return links

    @staticmethod
    def _metadata(lines: list[str], fallback_title: str) -> tuple[str, list[str], list[str], dict[str, Any], int]:
        title = fallback_title
        tags: list[str] = []
        aliases: list[str] = []
        properties: dict[str, Any] = {}
        body_start = 0
        if lines and lines[0].strip() == "---":
            end = next((i for i in range(1, len(lines)) if lines[i].strip() in {"---", "..."}), None)
            if end is not None:
                body_start = end + 1
                try:
                    loaded = yaml.safe_load("".join(lines[1:end]))
                    if isinstance(loaded, dict):
                        properties = loaded
                except yaml.YAMLError:
                    properties = {}
                if isinstance(properties.get("title"), str):
                    title = properties["title"]
                raw_aliases = properties.get("aliases", properties.get("alias", []))
                aliases = [raw_aliases] if isinstance(raw_aliases, str) else [v for v in raw_aliases if isinstance(v, str)] if isinstance(raw_aliases, list) else []
                raw_tags = properties.get("tags", [])
                tags = [raw_tags] if isinstance(raw_tags, str) else [v for v in raw_tags if isinstance(v, str)] if isinstance(raw_tags, list) else []
        if title == fallback_title:
            for line in lines[body_start:]:
                heading = re.match(r"^#\s+(.+?)\s*#*\s*$", line.strip())
                if heading:
                    title = heading.group(1)
                    break
        for line in lines[body_start:]:
            tags.extend(tag for tag in _TAG.findall(line) if tag not in tags)
        properties = LocalIndexer._json_safe(dict(properties))
        properties["tags"] = list(dict.fromkeys(tag.lstrip("#") for tag in tags))
        return title, list(dict.fromkeys(tags)), aliases, properties, body_start

    @staticmethod
    def _json_safe(value: Any) -> Any:
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, dict):
            return {str(key): LocalIndexer._json_safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [LocalIndexer._json_safe(item) for item in value]
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        return str(value)

    @staticmethod
    def _source_url(properties: dict[str, Any]) -> str | None:
        for key in ("source", "source_url", "url"):
            value = properties.get(key)
            if isinstance(value, str) and value.startswith(("https://", "http://")):
                return value
        return None

    @staticmethod
    def _hide_comments(lines: list[str]) -> list[str]:
        hidden = False
        output: list[str] = []
        for line in lines:
            pieces: list[str] = []
            cursor = 0
            while True:
                marker = line.find("%%", cursor)
                if marker < 0:
                    if not hidden:
                        pieces.append(line[cursor:])
                    break
                if not hidden:
                    pieces.append(line[cursor:marker])
                hidden = not hidden
                cursor = marker + 2
            output.append("".join(pieces) if "\n" in line else "".join(pieces) + "\n")
        return output
