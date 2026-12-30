"""Checksum used to label the source of each value."""
import hashlib
from pathlib import Path


def sha12(path) -> str:
    """First 12 characters of a file's SHA-256 checksum."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]
