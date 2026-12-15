"""
GUI package for LumiSync.
This package contains the PySide6 graphical user interface for the LumiSync application.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from threading import Thread

from .main_window import main as _run_main


def _simhub_token_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return root / "LumiSync" / "simhub-token.txt"


def _start_simhub_bridge() -> None:
    """Start the loopback-only SimHub bridge alongside the desktop GUI."""
    token_path = _simhub_token_path()
    token_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        token = token_path.read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    if len(token) < 32:
        token = secrets.token_urlsafe(48)
        temporary = token_path.with_suffix(".tmp")
        temporary.write_text(token, encoding="utf-8")
        try:
            os.replace(temporary, token_path)
        finally:
            if temporary.exists():
                temporary.unlink()
    os.environ["LUMISYNC_SIMHUB_TOKEN"] = token

    def serve() -> None:
        try:
            from ..simhub_bridge import serve as serve_bridge
            serve_bridge()
        except OSError:
            # A second LumiSync process or another service may already own the port.
            # The bridge is optional for the main GUI; the SimHub plugin will report
            # the connection failure in its own status field.
            from ..utils.logging import setup_logger
            setup_logger("lumisync").exception("Could not start the SimHub bridge")

    Thread(target=serve, name="lumisync-simhub-bridge", daemon=True).start()


def run_gui(scene_name: str | None = None):
    _start_simhub_bridge()
    return _run_main(scene_name=scene_name)


__all__ = ["run_gui"]
