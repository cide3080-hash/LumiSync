"""Save and restore named lighting scenes."""

from __future__ import annotations

import json
from typing import Optional

from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget,
    QMessageBox, QPushButton, QVBoxLayout,
)

from ...groups import device_key
from ..app_settings import app_settings

_SCENES_KEY = "devices/saved_scenes"


class ScenesDialog(QDialog):
    """Store device power, brightness and colour in named scenes."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Lighting scenes")
        self.resize(430, 390)

        root = QVBoxLayout(self)
        root.addWidget(QLabel("Save the current lighting of your connected devices, then restore it later."))
        self.scene_list = QListWidget(self)
        root.addWidget(self.scene_list)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Save current")
        self.apply_button = QPushButton("Apply")
        self.update_button = QPushButton("Update")
        self.delete_button = QPushButton("Delete")
        actions.addWidget(self.save_button)
        actions.addWidget(self.apply_button)
        actions.addWidget(self.update_button)
        actions.addWidget(self.delete_button)
        root.addLayout(actions)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        root.addWidget(close_button)

        self.save_button.clicked.connect(self._save_scene)
        self.apply_button.clicked.connect(self._apply_scene)
        self.update_button.clicked.connect(self._update_scene)
        self.delete_button.clicked.connect(self._delete_scene)
        self.scene_list.itemDoubleClicked.connect(lambda _item: self._apply_scene())
        self._refresh()

    def _load(self) -> list[dict]:
        raw = app_settings().value(_SCENES_KEY, "[]")
        try:
            value = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            value = []
        return value if isinstance(value, list) else []

    def _store(self, scenes: list[dict]) -> None:
        settings = app_settings()
        settings.setValue(_SCENES_KEY, json.dumps(scenes, ensure_ascii=False))
        settings.sync()

    def _refresh(self) -> None:
        self.scene_list.clear()
        for scene in self._load():
            if isinstance(scene, dict) and scene.get("name"):
                self.scene_list.addItem(str(scene["name"]))

    def _selected_name(self) -> Optional[str]:
        item = self.scene_list.currentItem()
        return item.text() if item is not None else None

    def _capture(self) -> list[dict]:
        captured = []
        for index, device in enumerate(self.controller.devices):
            state = self.controller.get_device_state_at(index) or {}
            entry = {"device_key": device_key(device),
                     "name": str(device.get("name") or device.get("model") or "Device"),
                     "power_on": state.get("power_on"),
                     "brightness": state.get("brightness"),
                     "color": state.get("color"),
                     "color_temp": state.get("color_temp")}
            if any(entry[field] is not None for field in ("power_on", "brightness", "color", "color_temp")):
                captured.append(entry)
        return captured

    def _save_scene(self) -> None:
        name, ok = QInputDialog.getText(self, "Save scene", "Scene name:")
        name = name.strip()
        if not ok or not name:
            return
        devices = self._capture()
        if not devices:
            QMessageBox.information(self, "Lighting scenes", "No device state is available to save yet.")
            return
        scenes = self._load()
        existing = next((scene for scene in scenes if scene.get("name", "").casefold() == name.casefold()), None)
        if existing and QMessageBox.question(self, "Replace scene", f"Replace '{name}'?") != QMessageBox.StandardButton.Yes:
            return
        scenes = [scene for scene in scenes if scene.get("name", "").casefold() != name.casefold()]
        scenes.append({"name": name, "devices": devices})
        self._store(scenes)
        self._refresh()
        matches = self.scene_list.findItems(name, 0)
        if matches:
            self.scene_list.setCurrentItem(matches[0])

    def _update_scene(self) -> None:
        name = self._selected_name()
        if not name:
            return
        devices = self._capture()
        scenes = self._load()
        for scene in scenes:
            if scene.get("name") == name:
                scene["devices"] = devices
                self._store(scenes)
                self._refresh()
                return

    def _delete_scene(self) -> None:
        name = self._selected_name()
        if not name:
            return
        if QMessageBox.question(self, "Delete scene", f"Delete '{name}'?") != QMessageBox.StandardButton.Yes:
            return
        self._store([scene for scene in self._load() if scene.get("name") != name])
        self._refresh()

    def _apply_scene(self) -> None:
        name = self._selected_name()
        if not name:
            return
        scene = next((item for item in self._load() if item.get("name") == name), None)
        if not scene:
            return
        current = {device_key(device): index for index, device in enumerate(self.controller.devices)}
        applied = 0
        for saved in scene.get("devices", []):
            index = current.get(saved.get("device_key"))
            if index is None:
                continue
            state = self.controller.get_device_state_at(index) or {}
            power = saved.get("power_on")
            if power is not None and state.get("power_on") is not None and bool(power) != bool(state.get("power_on")):
                self.controller.turn_on_off_at(index, bool(power))
            color_temp = saved.get("color_temp")
            color = saved.get("color")
            if color_temp not in (None, 0, "0"):
                try:
                    self.controller.set_color_temperature_at(index, int(color_temp))
                except (AttributeError, TypeError, ValueError):
                    pass
            elif isinstance(color, (tuple, list)) and len(color) >= 3:
                self.controller.set_color_at(index, *[int(v) for v in color[:3]])
            elif isinstance(color, str) and color.startswith("#") and len(color) == 7:
                try:
                    self.controller.set_color_at(index, int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16))
                except ValueError:
                    pass
            brightness = saved.get("brightness")
            if brightness is not None:
                try:
                    self.controller.set_brightness_at(index, int(brightness))
                except (TypeError, ValueError):
                    pass
            applied += 1
        QMessageBox.information(self, "Lighting scenes", f"Scene '{name}' sent to {applied} device(s). Devices not currently found were skipped.")
