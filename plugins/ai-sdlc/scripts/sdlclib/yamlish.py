"""Flat YAML frontmatter with JSON-compatible scalars and arrays."""
import json
import re


def load(text):
    data = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        key, sep, value = line.partition(":")
        if not sep or not re.fullmatch("[a-z_]+", key) or key in data:
            raise ValueError("TASK_FRONTMATTER: invalid or duplicate field")
        value = value.strip()
        try:
            data[key] = json.loads(value)
        except ValueError:
            if value.startswith(("[", "{", '"')):
                raise ValueError("TASK_FRONTMATTER: malformed value")
            data[key] = value
    return data


def dump(data):
    return "\n".join(f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in data.items())
