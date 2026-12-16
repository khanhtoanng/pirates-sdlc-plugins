"""Shared exclusions for evidence, context and learning inputs."""
SENSITIVE_PARTS = {
    ".env", ".aws", ".ssh", ".gnupg", "secrets", "secret", "credentials",
    "credential", "private", "certs",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore"}


def is_sensitive(path):
    parts = {part.lower() for part in path.parts}
    return (bool(parts & SENSITIVE_PARTS) or path.suffix.lower() in SENSITIVE_SUFFIXES
            or any(part.startswith(".env.") for part in parts))
