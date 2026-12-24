"""Read commands from a root entry in an explicitly selected workspace."""
import shlex


def commands(root, workspace):
    try:
        import yaml
    except ImportError as exc:
        raise ValueError("QUALITY_WORKSPACE: install PyYAML for workspace YAML") from exc
    path = workspace if workspace.is_absolute() else root / workspace
    doc = yaml.safe_load(path.read_text(encoding="utf8"))
    roots = doc.get("roots", doc.get("repos", []))
    if isinstance(roots, dict):
        roots = [dict(v, path=v.get("path", k)) for k, v in roots.items()]
    base = path.parent.parent if path.parent.name == ".ai-sdlc" else path.parent
    matches = [r for r in roots if isinstance(r, dict) and (base / r.get("path", ".")).resolve() == root.resolve()]
    if len(matches) != 1:
        raise ValueError("QUALITY_WORKSPACE: expected one matching root")
    item = matches[0].get("commands", matches[0])
    result = {}
    for key in ("tests", "lint", "typecheck", "format", "build"):
        value = item.get(key)
        if value:
            result[key] = shlex.split(value) if isinstance(value, str) else value
    return {"version": 1, "required": result}
