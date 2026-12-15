"""Authenticated localhost API for the Sk1net MOZA Overlay.

The bridge deliberately exposes only lighting controls and scene names. It is
bound to loopback and requires a per-run bearer token stored in the user's
LumiSync application-data directory.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from PySide6.QtCore import QObject, Qt, Signal, Slot

from ... import groups
from ..app_settings import app_settings


_SCENES_KEY = "devices/saved_scenes"
_MAX_BODY = 16 * 1024


def _bridge_config_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CONFIG_HOME")
    if base:
        root = Path(base)
    elif os.name == "nt":
        root = Path.home() / "AppData" / "Local"
    else:
        root = Path.home() / ".config"
    return root / "LumiSync" / "overlay_bridge.json"


class _Dispatcher(QObject):
    request = Signal(str, object, object)

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.request.connect(self._execute, Qt.ConnectionType.QueuedConnection)

    @Slot(str, object, object)
    def _execute(self, operation: str, args: object, reply: object) -> None:
        try:
            reply["value"] = self._run(operation, args if isinstance(args, dict) else {})
            reply["error"] = None
        except Exception as exc:
            reply["value"] = None
            reply["error"] = str(exc)[:240] or "Lighting command failed."
        finally:
            reply["event"].set()

    def invoke(self, operation: str, args: dict[str, Any] | None = None) -> Any:
        event = threading.Event()
        reply: dict[str, Any] = {"event": event}
        self.request.emit(operation, args or {}, reply)
        if not event.wait(8.0):
            raise TimeoutError("LumiSync did not respond in time.")
        if reply.get("error"):
            raise RuntimeError(reply["error"])
        return reply.get("value")

    def _run(self, operation: str, args: dict[str, Any]) -> Any:
        controller = self.controller
        if operation == "status":
            return {"running": True, "application": "LumiSync"}

        if operation == "devices":
            categories = controller.get_device_categories()
            category_colors = {item["name"].casefold(): item["color"] for item in categories}
            result = []
            for index, device in enumerate(controller.devices):
                key = groups.device_key(device)
                if not key:
                    continue
                state = controller.get_device_state_at(index) or {}
                category = str(device.get("category") or "")
                try:
                    from ...drivers.registry import capabilities_for_device
                    capabilities = capabilities_for_device(device)
                    supports_color = bool(getattr(capabilities, "supports_color", False))
                except Exception:
                    supports_color = False
                color = state.get("color")
                if isinstance(color, (tuple, list)):
                    color = "#{:02X}{:02X}{:02X}".format(*[max(0, min(255, int(v))) for v in color[:3]])
                elif not isinstance(color, str):
                    color = None
                result.append({
                    "key": str(key),
                    "name": str(device.get("name") or device.get("model") or "Device"),
                    "model": str(device.get("model") or ""),
                    "category": category,
                    "category_color": category_colors.get(category.casefold(), "#64748B"),
                    "power_on": state.get("power_on"),
                    "brightness": state.get("brightness"),
                    "color": color,
                    "online": bool(state.get("online", False)),
                    "supports_color": supports_color,
                })
            return {"devices": result, "categories": categories}

        if operation == "scenes":
            raw = app_settings().value(_SCENES_KEY, "[]")
            try:
                scenes = json.loads(raw) if isinstance(raw, str) else raw
            except (TypeError, ValueError):
                scenes = []
            return {"scenes": [
                str(scene.get("name")) for scene in scenes
                if isinstance(scene, dict) and scene.get("name")
            ]} if isinstance(scenes, list) else {"scenes": []}

        if operation == "device":
            key = str(args.get("key") or "")
            index = next((i for i, device in enumerate(controller.devices)
                          if groups.device_key(device) == key), None)
            if index is None:
                raise ValueError("Device not found. Refresh the device list.")
            action = str(args.get("action") or "")
            if action == "power":
                controller.turn_on_off_at(index, bool(args.get("on")))
            elif action == "brightness":
                value = int(args.get("value"))
                if not 0 <= value <= 100:
                    raise ValueError("Brightness must be between 0 and 100.")
                controller.set_brightness_at(index, value)
            elif action == "color":
                rgb = args.get("rgb")
                if not isinstance(rgb, list) or len(rgb) != 3:
                    raise ValueError("A color must contain three RGB values.")
                values = [int(value) for value in rgb]
                if any(value < 0 or value > 255 for value in values):
                    raise ValueError("RGB values must be between 0 and 255.")
                controller.set_color_at(index, *values)
            else:
                raise ValueError("Unknown device action.")
            return {"accepted": True}

        if operation == "scene":
            name = str(args.get("name") or "")
            raw = app_settings().value(_SCENES_KEY, "[]")
            try:
                scenes = json.loads(raw) if isinstance(raw, str) else raw
            except (TypeError, ValueError):
                scenes = []
            scene = next((item for item in scenes if isinstance(item, dict)
                          and item.get("name") == name), None) if isinstance(scenes, list) else None
            if scene is None:
                raise ValueError("Saved scene not found.")
            current = {groups.device_key(device): index
                       for index, device in enumerate(controller.devices)}
            applied = 0
            for saved in scene.get("devices", []):
                index = current.get(saved.get("device_key"))
                if index is None:
                    continue
                power = saved.get("power_on")
                if power is not None:
                    controller.turn_on_off_at(index, bool(power))
                color_temp = saved.get("color_temp")
                color = saved.get("color")
                if color_temp not in (None, 0, "0"):
                    try:
                        controller.set_color_temperature_at(index, int(color_temp))
                    except (AttributeError, TypeError, ValueError):
                        pass
                elif isinstance(color, (tuple, list)) and len(color) >= 3:
                    controller.set_color_at(index, *[int(v) for v in color[:3]])
                elif isinstance(color, str) and color.startswith("#") and len(color) == 7:
                    try:
                        controller.set_color_at(index, int(color[1:3], 16),
                                                int(color[3:5], 16), int(color[5:7], 16))
                    except ValueError:
                        pass
                brightness = saved.get("brightness")
                if brightness is not None:
                    try:
                        controller.set_brightness_at(index, int(brightness))
                    except (TypeError, ValueError):
                        pass
                applied += 1
            if not applied:
                raise ValueError("No device from this scene is currently available.")
            return {"accepted": True, "applied": applied}

        raise ValueError("Unknown request.")


class OverlayBridgeServer:
    """Start/stop the authenticated loopback bridge used by the overlay."""

    def __init__(self, controller):
        self._dispatcher = _Dispatcher(controller)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._token: str | None = None
        self._config_path = _bridge_config_path()

    def start(self) -> None:
        if self._server is not None:
            return
        dispatcher = self._dispatcher
        token = secrets.token_urlsafe(32)

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, _format, *_args):
                return

            def _send(self, status: int, payload: dict[str, Any]) -> None:
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def _authorized(self) -> bool:
                supplied = self.headers.get("Authorization", "")
                return secrets.compare_digest(supplied, f"Bearer {token}")

            def _dispatch(self, operation: str, args: dict[str, Any] | None = None) -> None:
                if not self._authorized():
                    self._send(401, {"error": "Unauthorized"})
                    return
                try:
                    value = dispatcher.invoke(operation, args)
                    self._send(200, value if isinstance(value, dict) else {"result": value})
                except TimeoutError as exc:
                    self._send(504, {"error": str(exc)})
                except (ValueError, RuntimeError) as exc:
                    self._send(400, {"error": str(exc)})
                except Exception:
                    self._send(500, {"error": "LumiSync lighting request failed."})

            def do_GET(self):
                path = urlsplit(self.path).path.rstrip("/")
                if path == "/api/v1/status":
                    self._dispatch("status")
                elif path == "/api/v1/devices":
                    self._dispatch("devices")
                elif path == "/api/v1/scenes":
                    self._dispatch("scenes")
                else:
                    self._send(404, {"error": "Not found"})

            def do_POST(self):
                path = urlsplit(self.path).path.rstrip("/")
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > _MAX_BODY:
                        self._send(413, {"error": "Request too large"})
                        return
                    raw = self.rfile.read(length) if length else b"{}"
                    payload = json.loads(raw.decode("utf-8"))
                    if not isinstance(payload, dict):
                        raise ValueError("Expected a JSON object.")
                except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
                    self._send(400, {"error": "Invalid JSON request"})
                    return
                if path == "/api/v1/device":
                    self._dispatch("device", payload)
                elif path == "/api/v1/scene/apply":
                    self._dispatch("scene", payload)
                else:
                    self._send(404, {"error": "Not found"})

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        self._server = server
        self._token = token
        self._config_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._config_path.with_suffix(".tmp")
        temporary.write_text(json.dumps({
            "protocol": 1, "host": "127.0.0.1",
            "port": int(server.server_address[1]), "token": token,
        }), encoding="utf-8")
        temporary.replace(self._config_path)
        self._thread = threading.Thread(
            target=server.serve_forever, name="lumisync-overlay-bridge", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
            server.server_close()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=1.5)
        try:
            data = json.loads(self._config_path.read_text(encoding="utf-8"))
            if self._token and secrets.compare_digest(str(data.get("token", "")), self._token):
                self._config_path.unlink(missing_ok=True)
        except (OSError, ValueError, TypeError):
            pass
        self._token = None
