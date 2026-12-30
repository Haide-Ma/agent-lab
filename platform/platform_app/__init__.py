"""Design Production Agent Platform — V0.3.1 desktop / LAN MVP."""

import sys
from pathlib import Path


def resource_root() -> Path:
    """Return the directory holding bundled read-only resources.

    Source runs use the ``platform/`` directory. PyInstaller runs unpack
    resources under ``sys._MEIPASS`` in both one-file and one-dir modes.
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def version() -> str:
    return (resource_root() / "VERSION").read_text(encoding="utf-8").strip()


__all__ = ["resource_root", "version"]
