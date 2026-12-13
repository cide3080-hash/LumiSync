"""Save and restore named lighting scenes."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout,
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
        self.shortcut_button = QPushButton("Create desktop shortcut")
        self.shortcut_button.setToolTip("Create a Windows shortcut that applies this scene, even when LumiSync is closed.")
        self.shortcut_button.setVisible(sys.platform == "win32")
        root.addWidget(self.shortcut_button)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        root.addWidget(close_button)

        self.save_button.clicked.connect(self._save_scene)
        self.apply_button.clicked.connect(self._apply_scene)
        self.update_button.clicked.connect(self._update_scene)
        self.delete_button.clicked.connect(self._delete_scene)
        self.shortcut_button.clicked.connect(self._create_desktop_shortcut)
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

    def _choose_devices(self, initially_checked: Optional[set[str]] = None) -> Optional[set[str]]:
        """Let the user choose exactly which connected devices belong to a scene."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Choose scene devices")
        dialog.resize(390, 430)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Select the lights, smart plugs, and other devices to include:"))
        device_list = QListWidget(dialog)
        layout.addWidget(device_list)
        available: set[str] = set()
        for device in self.controller.devices:
            key = device_key(device)
            if not key:
                continue
            available.add(key)
            name = str(device.get("name") or device.get("model") or "Device")
            model = str(device.get("model") or "")
            label = name if not model or model.casefold() in name.casefold() else f"{name} ({model})"
            item = QListWidgetItem(label, device_list)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            checked = initially_checked is None or key in initially_checked
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return {
            str(device_list.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(device_list.count())
            if device_list.item(i).checkState() == Qt.CheckState.Checked
        }

    def _capture(self, selected_keys: set[str]) -> list[dict]:
        captured = []
        for index, device in enumerate(self.controller.devices):
            if device_key(device) not in selected_keys:
                continue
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
        selected = self._choose_devices()
        if selected is None:
            return
        if not selected:
            QMessageBox.information(self, "Lighting scenes", "Select at least one device for this scene.")
            return
        devices = self._capture(selected)
        if not devices:
            QMessageBox.information(self, "Lighting scenes", "No selected device has a state available to save yet.")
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
        scenes = self._load()
        existing = next((scene for scene in scenes if scene.get("name") == name), None)
        if existing is None:
            return
        previous_keys = {
            str(device.get("device_key"))
            for device in existing.get("devices", [])
            if device.get("device_key")
        }
        selected = self._choose_devices(previous_keys)
        if selected is None:
            return
        if not selected:
            QMessageBox.information(self, "Lighting scenes", "Select at least one device for this scene.")
            return
        devices = self._capture(selected)
        if not devices:
            QMessageBox.information(self, "Lighting scenes", "No selected device has a state available to save yet.")
            return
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
        if name:
            self.apply_scene_named(name, show_message=True)

    def apply_scene_named(self, name: str, *, show_message: bool = False) -> bool:
        """Apply a saved scene by name, including when requested by a shortcut."""
        scene = next((item for item in self._load() if item.get("name") == name), None)
        if not scene:
            if show_message:
                QMessageBox.warning(self, "Lighting scenes", f"Scene {name!r} was not found.")
            return False
        current = {device_key(device): index for index, device in enumerate(self.controller.devices)}
        applied = 0
        for saved in scene.get("devices", []):
            index = current.get(saved.get("device_key"))
            if index is None:
                continue
            power = saved.get("power_on")
            if power is not None:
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
        if show_message:
            QMessageBox.information(self, "Lighting scenes", f"Scene '{name}' sent to {applied} device(s). Devices not currently found were skipped.")
        return applied > 0

    def _create_desktop_shortcut(self) -> None:
        name = self._selected_name()
        if not name:
            QMessageBox.information(self, "Desktop shortcut", "Select a scene first.")
            return
        if sys.platform != "win32":
            return
        desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        if not desktop:
            QMessageBox.warning(self, "Desktop shortcut", "Windows did not provide a Desktop folder.")
            return
        safe_name = re.sub(r'[<>:"/\\\\|?*]', "_", name).strip(" .") or "Scene"
        shortcut_path = Path(desktop) / f"LumiSync - {safe_name}.lnk"
        executable = sys.executable
        if not getattr(sys, "frozen", False):
            pythonw = Path(executable).with_name("pythonw.exe")
            if pythonw.is_file():
                executable = str(pythonw)
        arguments = ["--minimized", "--scene", name] if getattr(sys, "frozen", False) else ["-m", "lumisync", "--minimized", "--scene", name]
        try:
            import win32com.client
            shell = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortcut(str(shortcut_path))
            shortcut.TargetPath = executable
            shortcut.Arguments = subprocess.list2cmdline(arguments)
            shortcut.WorkingDirectory = str(Path(executable).resolve().parent)
            shortcut.Description = f"Apply the LumiSync scene: {name}"
            shortcut.IconLocation = executable
            shortcut.Save()
        except Exception as exc:
            QMessageBox.warning(self, "Desktop shortcut", f"Could not create the shortcut: {exc}")
            return
        QMessageBox.information(self, "Desktop shortcut", f"Shortcut created on the desktop:\n{shortcut_path.name}")
