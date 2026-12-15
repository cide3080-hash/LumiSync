"""Local HTTP bridge for SimHub to control LumiSync-managed lights.

The bridge is deliberately separate from the desktop GUI and binds only to
127.0.0.1. Set LUMISYNC_SIMHUB_TOKEN before starting it; every API request
must carry that token in the Authorization: Bearer header.
"""

from __future__ import annotations

import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import unquote, urlparse

from . import devices, groups
from .device import as_device
from .drivers.registry import create_adapter

HOST = "127.0.0.1"
DEFAULT_PORT = 17891
MAX_BODY = 16_384


def _inventory() -> dict[str, Any]:
    settings = devices.load_settings()
    raw_devices = settings.get("devices", [])
    safe_devices = []
    for raw in raw_devices:
        device = as_device(raw)
        safe_devices.append({
            "id": device.identity,
            "name": device.name or device.model or device.identity,
            "model": device.model,
            "transport": device.transport,
            "online": None,
        })
    return {
        "devices": safe_devices,
        "groups": groups.list_groups(settings),
    }


def _find_device(device_id: str) -> dict[str, Any]:
    settings = devices.load_settings()
    for raw in settings.get("devices", []):
        device = as_device(raw)
        if device.identity == device_id or device.device_id == device_id:
            return device.to_dict()
    raise KeyError("Unknown device")


def _apply(device_id: str, action: str, payload: dict[str, Any]) -> None:
    descriptor = _find_device(device_id)
    adapter = create_adapter(descriptor)
    try:
        if action == "power":
            value = payload.get("on")
            if not isinstance(value, bool):
                raise ValueError("'on' must be a boolean")
            adapter.set_power(value)
        elif action == "brightness":
            value = payload.get("percent")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("'percent' must be a number")
            if not 0 <= value <= 100:
                raise ValueError("'percent' must be between 0 and 100")
            adapter.set_brightness(round(value))
        elif action == "color":
            values = [payload.get(k) for k in ("r", "g", "b")]
            if any(isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 255 for v in values):
                raise ValueError("r, g and b must be integers between 0 and 255")
            adapter.set_color(*values)
        else:
            raise ValueError("Unsupported action")


    finally:
        close = getattr(adapter, "close", None)
        if callable(close):
            close()


class _Handler(BaseHTTPRequestHandler):
    server_version = "LumiSyncSimHubBridge/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep the bridge quiet by default; SimHub exposes connection status.
        return

    def _send(self, status: int, data: dict[str, Any]) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        expected = self.server.token  # type: ignore[attr-defined]
        supplied = self.headers.get("Authorization", "")
        prefix = "Bearer "
        return supplied.startswith(prefix) and hmac.compare_digest(supplied[len(prefix):], expected)

    def do_GET(self) -> None:
        if not self._authorized():
            self._send(401, {"error": "unauthorized"})
            return
        if urlparse(self.path).path == "/api/v1/health":
            self._send(200, {"ok": True, "service": "LumiSync"})
        elif urlparse(self.path).path == "/api/v1/inventory":
            try:
                self._send(200, _inventory())
            except Exception:
                self._send(500, {"error": "inventory_unavailable"})
        else:
            self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if not self._authorized():
            self._send(401, {"error": "unauthorized"})
            return
        parts = urlparse(self.path).path.strip("/").split("/")
        if len(parts) != 5 or parts[:2] != ["api", "v1"] or parts[2] != "devices":
            self._send(404, {"error": "not_found"})
            return
        device_id, action = unquote(parts[3]), parts[4]
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                raise ValueError("Invalid request size")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("JSON object required")
            _apply(device_id, action, payload)
            self._send(200, {"ok": True})
        except KeyError:
            self._send(404, {"error": "unknown_device"})
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            self._send(400, {"error": "invalid_request"})
        except Exception:
            self._send(502, {"error": "device_command_failed"})

    def do_OPTIONS(self) -> None:
        self._send(405, {"error": "method_not_allowed"})


def serve(host: str = HOST, port: int = DEFAULT_PORT) -> None:
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise ValueError("The SimHub bridge may only listen on loopback.")
    token = os.environ.get("LUMISYNC_SIMHUB_TOKEN", "").strip()
    if len(token) < 32:
        raise RuntimeError("Set LUMISYNC_SIMHUB_TOKEN to a random value of at least 32 characters.")
    server = ThreadingHTTPServer((host, int(port)), _Handler)
    server.token = token  # type: ignore[attr-defined]
    print(f"LumiSync SimHub bridge listening on http://{host}:{port}")
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()
