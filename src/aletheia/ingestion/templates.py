"""Small, non-executable Markdown template renderer for local knowledge artifacts."""

from __future__ import annotations

from string import Template
from typing import Any


def render_markdown_template(template_text: str, data: dict[str, Any]) -> str:
    """Substitute scalar values only; no expressions, imports, or code execution."""
    values = {
        str(key): value if isinstance(value, (str, int, float, bool)) else str(value)
        for key, value in data.items()
    }
    return Template(template_text).substitute(values)
