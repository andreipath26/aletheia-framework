"""Safe subset of Obsidian Bases for saved, property-driven note views."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import yaml

from aletheia.ingestion.indexer import LocalIndexer


class _Filter:
    def __init__(self, record: dict[str, Any]) -> None:
        self.record = record

    def value(self, node: ast.AST) -> Any:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id.casefold() in {"true", "false", "null", "none"}:
                return {"true": True, "false": False, "null": None, "none": None}[node.id.casefold()]
            return self.record["properties"].get(node.id)
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "note":
                return self.record["properties"].get(node.attr)
            if isinstance(node.value, ast.Name) and node.value.id == "file":
                return self.file_value(node.attr)
            raise ValueError("Only note.property and file.property references are supported.")
        if isinstance(node, (ast.List, ast.Tuple)):
            return [self.value(item) for item in node.elts]
        if isinstance(node, ast.BoolOp):
            values = [bool(self.value(item)) for item in node.values]
            return all(values) if isinstance(node.op, ast.And) else any(values)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not self.value(node.operand)
        if isinstance(node, ast.Compare):
            left = self.value(node.left)
            for operator, comparator in zip(node.ops, node.comparators):
                right = self.value(comparator)
                if isinstance(operator, ast.Eq):
                    result = left == right
                elif isinstance(operator, ast.NotEq):
                    result = left != right
                elif isinstance(operator, ast.In):
                    try:
                        result = left in right if right is not None else False
                    except TypeError as exc:
                        raise ValueError("Saved view membership comparison uses an incompatible property type.") from exc
                elif isinstance(operator, ast.NotIn):
                    try:
                        result = left not in right if right is not None else True
                    except TypeError as exc:
                        raise ValueError("Saved view membership comparison uses an incompatible property type.") from exc
                elif isinstance(operator, ast.Gt):
                    result = self._ordered(left, right, lambda a, b: a > b)
                elif isinstance(operator, ast.GtE):
                    result = self._ordered(left, right, lambda a, b: a >= b)
                elif isinstance(operator, ast.Lt):
                    result = self._ordered(left, right, lambda a, b: a < b)
                elif isinstance(operator, ast.LtE):
                    result = self._ordered(left, right, lambda a, b: a <= b)
                else:
                    raise ValueError("Unsupported comparison in saved view filter.")
                if not result:
                    return False
                left = right
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = node.func.value
            if not isinstance(owner, ast.Name) or owner.id != "file" or len(node.args) != 1 or node.keywords:
                raise ValueError("Only file.hasTag() and file.inFolder() filters are supported.")
            argument = self.value(node.args[0])
            if not isinstance(argument, str):
                raise ValueError("Saved view helper functions require a string argument.")
            if node.func.attr == "hasTag":
                return argument.lstrip("#") in self.record["tags"]
            if node.func.attr == "inFolder":
                folder = self.record["file"]["folder"]
                return folder == argument or folder.startswith(argument.rstrip("/") + "/")
            raise ValueError("Unsupported saved view helper function.")
        raise ValueError(f"Unsupported expression in saved view: {type(node).__name__}")

    @staticmethod
    def _ordered(left: Any, right: Any, compare: Any) -> bool:
        if left is None or right is None:
            return False
        try:
            return compare(left, right)
        except TypeError as exc:
            raise ValueError("Saved view comparison uses incompatible property types.") from exc

    def file_value(self, key: str) -> Any:
        return self.record["file"].get(key)

    def matches(self, expression: str) -> bool:
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            raise ValueError(f"Invalid saved view filter: {exc}") from exc
        return bool(self.value(tree.body))


def _matches(filters: Any, record: dict[str, Any]) -> bool:
    if filters is None or filters == "":
        return True
    if isinstance(filters, str):
        return _Filter(record).matches(filters)
    if isinstance(filters, list):
        return all(_matches(item, record) for item in filters)
    if isinstance(filters, dict) and len(filters) == 1:
        operator, children = next(iter(filters.items()))
        if not isinstance(children, list):
            raise ValueError("Saved view logical groups must contain lists.")
        if operator == "and":
            return all(_matches(item, record) for item in children)
        if operator == "or":
            return any(_matches(item, record) for item in children)
        if operator == "not":
            return not any(_matches(item, record) for item in children)
    raise ValueError("Saved view filters must use a string or a single and/or/not group.")


def run_saved_view(
    base_file: str | Path,
    indexer: LocalIndexer,
    view_name: str | None = None,
) -> dict[str, Any]:
    """Evaluate safe Base filters/sorts against indexed Markdown properties.

    Formula references fail explicitly; no expression is passed to eval or
    executed as Python.
    """
    try:
        raw = yaml.safe_load(Path(base_file).read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid Base YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("Base file must contain a YAML object.")
    views = raw.get("views")
    if not isinstance(views, list) or not views:
        raise ValueError("Base file contains no views.")
    selected = next((view for view in views if isinstance(view, dict) and (view_name is None or view.get("name") == view_name)), None)
    if selected is None:
        raise ValueError("Requested view was not found in the Base file.")
    if selected.get("type", "table") not in {"table", "list", "cards"}:
        raise ValueError("This saved view type is not supported.")

    records: list[dict[str, Any]] = []
    for path, properties in indexer.note_properties.items():
        if not path.casefold().endswith((".md", ".markdown")):
            continue
        tags = properties.get("tags", [])
        tags = [tags] if isinstance(tags, str) else tags if isinstance(tags, list) else []
        full = indexer.root_dir / path
        stat = full.stat()
        relative = Path(path)
        record = {
            "file": {
                "name": relative.name,
                "basename": relative.stem,
                "path": path,
                "folder": str(relative.parent) if str(relative.parent) != "." else "",
                "ext": relative.suffix.lstrip("."),
                "size": stat.st_size,
                "mtime": stat.st_mtime,
            },
            "properties": properties,
            "tags": [str(tag).lstrip("#") for tag in tags],
        }
        if _matches(raw.get("filters"), record) and _matches(selected.get("filters"), record):
            records.append(record)

    sorts = selected.get("sort", [])
    if not isinstance(sorts, list):
        raise ValueError("Saved view sort must be a list.")
    for item in reversed(sorts):
        if not isinstance(item, dict):
            raise ValueError("Each saved view sort must name a property and direction.")
        key = item.get("property")
        direction = item.get("direction", "ASC")
        if direction not in {"ASC", "DESC"}:
            raise ValueError("Saved view sort direction must be ASC or DESC.")

        def sort_key(row: dict[str, Any]) -> tuple[int, Any]:
            value = _property(row, key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return 0, value
            if value is None:
                return 2, ""
            return 1, str(value).casefold()
        records.sort(key=sort_key, reverse=direction == "DESC")

    limit = selected.get("limit")
    if limit is not None:
        if type(limit) is not int or limit < 0:
            raise ValueError("Saved view limit must be a non-negative integer.")
        records = records[:limit]
    columns = selected.get("order", ["file.name"])
    if not isinstance(columns, list):
        raise ValueError("Saved view order must be a list of property names.")
    return {
        "name": selected.get("name", "Unnamed view"),
        "type": selected.get("type", "table"),
        "columns": columns,
        "rows": [{column: _property(row, column) for column in columns} for row in records],
    }


def _property(record: dict[str, Any], key: str | None) -> Any:
    if not isinstance(key, str):
        raise ValueError("Saved view property references must be strings.")
    if key.startswith("formula."):
        raise ValueError("Formula properties are not enabled in Aletheia saved views.")
    if key.startswith("file."):
        return record["file"].get(key.removeprefix("file."))
    if key.startswith("note."):
        key = key.removeprefix("note.")
    return record["properties"].get(key)
