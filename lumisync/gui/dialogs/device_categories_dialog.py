"""Manage custom device categories and apply one colour to every member."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QDialog, QDialogButtonBox, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QVBoxLayout,
)

from ...groups import device_key


class DeviceCategoriesDialog(QDialog):
    """Create categories with exclusive device membership and a shared colour."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Custom device categories")
        self.resize(470, 520)

        root = QVBoxLayout(self)
        root.addWidget(QLabel(
            "Create categories, choose the devices in each one, and apply one colour "
            "to every compatible device in that category. Each device can belong to only one category."
        ))
        self.category_list = QListWidget(self)
        root.addWidget(self.category_list, 1)

        actions = QHBoxLayout()
        self.new_button = QPushButton("New")
        self.edit_button = QPushButton("Edit")
        self.delete_button = QPushButton("Delete")
        actions.addWidget(self.new_button)
        actions.addWidget(self.edit_button)
        actions.addWidget(self.delete_button)
        root.addLayout(actions)

        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        root.addWidget(close)

        self.new_button.clicked.connect(lambda: self._edit_category())
        self.edit_button.clicked.connect(self._edit_selected)
        self.delete_button.clicked.connect(self._delete_selected)
        self.category_list.itemDoubleClicked.connect(lambda _item: self._edit_selected())
        self._refresh()

    def _categories(self):
        return self.controller.get_device_categories()

    def _refresh(self, select_name=None):
        self.category_list.clear()
        for category in self._categories():
            name = str(category.get("name") or "")
            color = str(category.get("color") or "#FFFFFF")
            members = sum(
                1 for device in self.controller.devices if device.get("category") == name
            )
            item = QListWidgetItem(f"{name}  ·  {members} device(s)  ·  {color}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setForeground(QColor(color))
            self.category_list.addItem(item)
            if name == select_name:
                self.category_list.setCurrentItem(item)

    def _selected_name(self):
        item = self.category_list.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _edit_selected(self):
        name = self._selected_name()
        if name:
            category = next((c for c in self._categories() if c.get("name") == name), None)
            if category:
                self._edit_category(category)

    def _edit_category(self, existing=None):
        old_name = str(existing.get("name") or "") if existing else ""
        old_color = QColor(str(existing.get("color") or "#FFFFFF")) if existing else QColor("#FFFFFF")
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit category" if existing else "New category")
        dialog.resize(400, 460)
        layout = QVBoxLayout(dialog)

        layout.addWidget(QLabel("Category name"))
        name_edit = QLineEdit(old_name, dialog)
        name_edit.setPlaceholderText("e.g. Living room")
        layout.addWidget(name_edit)

        color = QColor(old_color)
        color_button = QPushButton(f"Category colour: {color.name().upper()}", dialog)
        def update_colour_button(chosen):
            color_button.setText(f"Category colour: {chosen.name().upper()}")
            color_button.setStyleSheet(
                f"background-color: {chosen.name()}; "
                f"color: {'black' if chosen.lightness() > 140 else 'white'};"
            )

        def preview_category_colour(chosen):
            # Apply the colour while the picker is being adjusted; no picker OK
            # confirmation is needed to see the devices change.
            for index, device in enumerate(self.controller.devices):
                key = device_key(device)
                if not key or key not in selected_device_keys():
                    continue
                cap = self.controller.get_capabilities_at(index)
                if getattr(cap, "supports_color", False):
                    self.controller.set_color_at(
                        index, chosen.red(), chosen.green(), chosen.blue()
                    )

        def selected_device_keys():
            return {
                str(device_list.item(i).data(Qt.ItemDataRole.UserRole))
                for i in range(device_list.count())
                if device_list.item(i).checkState() == Qt.CheckState.Checked
            }

        def choose_color():
            nonlocal color
            picker = QColorDialog(color, dialog)
            picker.setWindowTitle("Choose category colour")
            picker.currentColorChanged.connect(
                lambda chosen: (
                    update_colour_button(chosen),
                    preview_category_colour(chosen),
                )
            )
            if picker.exec() == QDialog.DialogCode.Accepted and picker.currentColor().isValid():
                color = QColor(picker.currentColor())
                update_colour_button(color)
            else:
                update_colour_button(color)

        color_button.clicked.connect(choose_color)
        layout.addWidget(color_button)

        layout.addWidget(QLabel("Select the devices for this category:"))
        device_list = QListWidget(dialog)
        layout.addWidget(device_list, 1)
        for device in self.controller.devices:
            key = device_key(device)
            if not key:
                continue
            label = str(device.get("name") or device.get("model") or key)
            model = str(device.get("model") or "")
            if model and model.casefold() not in label.casefold():
                label = f"{label} ({model})"
            item = QListWidgetItem(label, device_list)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            assigned = str(device.get("category") or "")
            checked = assigned == old_name if existing else False
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            if assigned and assigned != old_name:
                item.setToolTip(f"Currently in category: {assigned}. Saving here will move it.")
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        name = name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Category", "Enter a category name.")
            return
        selected = [
            str(device_list.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(device_list.count())
            if device_list.item(i).checkState() == Qt.CheckState.Checked
        ]
        if not selected:
            QMessageBox.warning(self, "Category", "Select at least one device.")
            return
        if not self.controller.save_device_category(
            name, selected, color.name(), previous_name=old_name
        ):
            return
        self._refresh(name)

    def _delete_selected(self):
        name = self._selected_name()
        if not name:
            return
        if QMessageBox.question(
            self, "Delete category",
            f"Delete '{name}'? Its devices will become uncategorised; their current colours will not change.",
        ) != QMessageBox.StandardButton.Yes:
            return
        if self.controller.delete_device_category(name):
            self._refresh()
