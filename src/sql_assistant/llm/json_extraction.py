"""Shared extraction of a JSON object from an LLM text response.

A single implementation is used by the query pipeline, visualization planner,
and LLM judge so the three agree on how to recover a JSON object — in
particular, reasoning models emit their final JSON after long thinking text, so
the strategy prefers the *last* balanced object that parses as a JSON object.
"""

from __future__ import annotations

import json


def strip_json_fence(content: str) -> str:
    """Strip a leading/trailing ``` fence when the payload is fully fenced."""

    stripped = content.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if len(lines) >= 3 and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1]).strip()
    return stripped


def extract_balanced_json_objects(value: str) -> list[str]:
    """Return every top-level balanced ``{...}`` substring, in order."""

    objects: list[str] = []
    depth = 0
    in_string = False
    is_escaped = False
    start_index = -1
    for index, character in enumerate(value):
        if in_string:
            if is_escaped:
                is_escaped = False
            elif character == "\\":
                is_escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character == "{":
            if depth == 0:
                start_index = index
            depth += 1
        elif character == "}" and depth > 0:
            depth -= 1
            if depth == 0:
                objects.append(value[start_index : index + 1])
    return objects


def extract_balanced_json_object(value: str) -> str | None:
    """Return the first top-level balanced ``{...}`` substring, if any."""

    objects = extract_balanced_json_objects(value)
    return objects[0] if objects else None


def extract_json_object_text(content: str) -> str:
    """Return the most likely JSON object substring from a model response."""

    stripped = strip_json_fence(content)
    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped
    # Reasoning models emit their final JSON after long thinking text, so prefer
    # the last balanced object that parses as a JSON object over the first one.
    for candidate in reversed(extract_balanced_json_objects(stripped)):
        try:
            if isinstance(json.loads(candidate), dict):
                return candidate
        except json.JSONDecodeError:
            continue
    return extract_balanced_json_object(stripped) or stripped
