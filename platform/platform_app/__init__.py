"""Design Production Agent Platform — V0.3.0 local MVP."""

from pathlib import Path


def version() -> str:
    return (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()


__all__ = ["version"]

