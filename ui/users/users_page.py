# ui/administration/user_management.py

import sys
import os

from PyQt5.QtWidgets import (
    QWidget,
    QMessageBox,
    QAbstractItemView,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QDialog,
    QInputDialog,
    QLabel,
    QLineEdit,
    QComboBox,
    QPushButton,
    QTabWidget,
    QAbstractScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QFileDialog,
)

from PyQt5.QtCore import (
    Qt,
    QThread,
    pyqtSignal,
    QTimer,
)

from PyQt5.QtGui import (
    QColor,
    QIcon,
)
from ui.users.user_sacco_allocation_page import UserSaccoAllocationPage

from services.user_service import UserService
from ui.resources import resource_path

# ============================================================
# RESOURCE PATH
# ============================================================


# ============================================================
# STARTUP WORKER
# ============================================================
class UserManagementStartupWorker(QThread):

    finished = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def run(self):

        try:
            data = UserService.load_startup_data()
            self.finished.emit(data)
        except Exception as e:
            self.failed.emit(str(e))


# ============================================================
# PERMISSION DIALOG
# ============================================================
class PermissionDialog(QDialog):

    def __init__(self, parent=None):

        super().__init__(parent)
        self.setWindowTitle("Add Permission")
        self.resize(400, 300)
        layout = QVBoxLayout(self)

        # ----------------------------------------------------
        # Permission name
        # ----------------------------------------------------
        layout.addWidget(QLabel("Permission Name"))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("e.g. Create Group")
        layout.addWidget(self.name_input)

        # ----------------------------------------------------
        # UI type
        # ----------------------------------------------------

        layout.addWidget(QLabel("UI Type"))
        self.ui_type_combo = QComboBox()
        self.ui_type_combo.addItems(
            [
                "Button",
                "Tab",
                "Window",
                "Widget",
            ]
        )

        layout.addWidget(self.ui_type_combo)

        # ----------------------------------------------------
        # UI key
        # ----------------------------------------------------
        layout.addWidget(QLabel("UI Key"))
        self.ui_key_input = QLineEdit()
        self.ui_key_input.setPlaceholderText("e.g. create_grp")
        layout.addWidget(self.ui_key_input)

        # ----------------------------------------------------
        # Category
        # ----------------------------------------------------

        layout.addWidget(QLabel("Category"))

        self.category_input = QLineEdit()

        self.category_input.setPlaceholderText("e.g. administration")
        layout.addWidget(self.category_input)
        # ----------------------------------------------------
        # Buttons
        # ----------------------------------------------------

        button_layout = QHBoxLayout()

        cancel_btn = QPushButton("Cancel")

        save_btn = QPushButton("Save")

        save_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                border-radius: 6px;
                padding: 7px 15px;
            }

            QPushButton:hover {
                background-color: #45a049;
            }
        """)

        cancel_btn.clicked.connect(self.reject)
        save_btn.clicked.connect(self.accept)
        button_layout.addWidget(cancel_btn)
        button_layout.addWidget(save_btn)
        layout.addLayout(button_layout)

    def get_data(self):

        return {
            "name": self.name_input.text().strip(),
            "ui_type": self.ui_type_combo.currentText(),
            "ui_key": self.ui_key_input.text().strip(),
            "category": self.category_input.text().strip(),
        }


# ============================================================
# USER MANAGEMENT WINDOW
# ============================================================


class UserManagementWindow(QWidget):

    def __init__(self, user, parent=None):

        super().__init__(parent)

        self.user = user
        self.user_id = user.get("user_id")

        user_group = UserService.get_user_group(self.user_id)

        self.is_admin_user = (
            user_group
            and (user_group.get("group_name") or "").strip().lower() == "admin"
        )

        self.cached_users = []
        self.groups = []
        self.permissions = []
        self.group_permissions = []

        self.setWindowTitle("User Management")
        self.setMinimumSize(1000, 650)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.setup_ui()
        self.setEnabled(False)
        QTimer.singleShot(0, self.load_user_worker)

    # ========================================================
    # UI
    # ========================================================

    def setup_ui(self):

        main_layout = QVBoxLayout(self)

        # ====================================================
        # FORM
        # ====================================================

        form_widget = QWidget()
        grid = QGridLayout(form_widget)
        grid.setSpacing(10)

        input_width = 220
        input_height = 30

        # Username
        grid.addWidget(QLabel("Username:"), 0, 0)
        self.username_input = QLineEdit()
        self.username_input.setFixedSize(input_width, input_height)
        grid.addWidget(self.username_input, 0, 1)
        # Full name
        grid.addWidget(QLabel("Full Name:"), 1, 0)
        self.fullname_input = QLineEdit()
        self.fullname_input.setFixedSize(input_width, input_height)
        grid.addWidget(self.fullname_input, 1, 1)

        # Email
        grid.addWidget(QLabel("Email:"), 1, 2)
        self.email_input = QLineEdit()
        self.email_input.setFixedSize(input_width, input_height)
        grid.addWidget(self.email_input, 1, 3)

        # Group
        grid.addWidget(QLabel("Group:"), 2, 0)
        self.group_combo = QComboBox()
        self.group_combo.setFixedSize(input_width, input_height)
        grid.addWidget(self.group_combo, 2, 1)

        # Status
        grid.addWidget(QLabel("Status:"), 2, 2)
        self.status_combo = QComboBox()
        self.status_combo.addItems(
            [
                "Active",
                "Inactive",
            ]
        )

        self.status_combo.setFixedSize(input_width, input_height)
        grid.addWidget(self.status_combo, 2, 3)
        main_layout.addWidget(form_widget)

        # ====================================================
        # FORM BUTTONS
        # ====================================================

        button_layout = QHBoxLayout()
        button_layout.addStretch()
        self.clear_btn = QPushButton("Clear Form")
        self.save_btn = QPushButton("Save User")
        self.clear_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
                color: white;
                border-radius: 6px;
                padding: 7px 15px;
            }

            QPushButton:hover {
                background-color: #c0392b;
            }
        """)

        self.save_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                border-radius: 6px;
                padding: 7px 15px;
            }

            QPushButton:hover {
                background-color: #45a049;
            }
        """)

        self.clear_btn.clicked.connect(self.clear_form)
        self.save_btn.clicked.connect(self.save_user)
        button_layout.addWidget(self.clear_btn)
        button_layout.addWidget(self.save_btn)
        main_layout.addLayout(button_layout)

        # ====================================================
        # TABS
        # ====================================================

        self.tabs = QTabWidget()

        # self.create_users_tab()
        # self.create_groups_tab()

        # ---------------------------------------------------------
        # Users in Group - available to all authorized users
        # ---------------------------------------------------------

        self.create_users_tab()

        # ---------------------------------------------------------
        # Admin-only tabs
        # ---------------------------------------------------------

        if self.is_admin_user:

            self.create_groups_tab()

            # SACCO Allocation
            self.sacco_allocation_tab = UserSaccoAllocationPage(
                current_user=self.user,
                parent=self,
            )

            self.tabs.addTab(self.sacco_allocation_tab, "SACCO Allocation")

        main_layout.addWidget(self.tabs)

    def is_admin(self):
        """Return True if the logged-in user belongs to the Admin group."""

        group = self.user.get("group_name") or self.user.get("group") or ""

        return group.strip().lower() == "Admin"

    # ========================================================
    # USERS TAB
    # ========================================================

    def create_users_tab(self):

        layout = QVBoxLayout()

        # Search
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search username or group...")
        self.search_input.textChanged.connect(self.filter_users)
        layout.addWidget(self.search_input)
        # Table
        self.users_in_group_table = QTableWidget(0, 3)
        self.users_in_group_table.setHorizontalHeaderLabels(
            [
                "Username",
                "Group Name",
                "Status",
            ]
        )

        self.users_in_group_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )

        self.users_in_group_table.verticalHeader().setVisible(False)
        self.users_in_group_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.users_in_group_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.users_in_group_table.setEditTriggers(QAbstractItemView.DoubleClicked)
        self.users_in_group_table.itemChanged.connect(self.mark_edited_cell)

        layout.addWidget(self.users_in_group_table)

        # Buttons
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        self.save_user_changes_btn = QPushButton("Save Changes")
        self.delete_user_btn = QPushButton("Delete User")
        self.save_user_changes_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                border-radius: 6px;
                padding: 7px 15px;
            }
        """)

        self.delete_user_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
                color: white;
                border-radius: 6px;
                padding: 7px 15px;
            }
        """)

        self.save_user_changes_btn.clicked.connect(self.save_user_changes)
        self.delete_user_btn.clicked.connect(self.delete_user)
        button_layout.addWidget(self.save_user_changes_btn)
        button_layout.addWidget(self.delete_user_btn)
        layout.addLayout(button_layout)
        tab = QWidget()
        tab.setLayout(layout)

        self.tabs.addTab(tab, "Users in Group")

    # ========================================================
    # GROUPS TAB
    # ========================================================
    def create_groups_tab(self):

        layout = QVBoxLayout()
        self.groups_available_table = QTableWidget()
        self.groups_available_table.verticalHeader().setVisible(False)
        self.groups_available_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.groups_available_table.setSizeAdjustPolicy(
            QAbstractScrollArea.AdjustIgnored
        )

        layout.addWidget(self.groups_available_table)

        # Buttons
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        self.add_perm_btn = QPushButton("➕ Add Permission")
        self.delete_perm_btn = QPushButton("❌ Delete Permission")
        self.add_group_btn = QPushButton("🅖 Add Group")
        self.save_group_btn = QPushButton("💾 Save")
        self.del_group_btn = QPushButton("🗑 Delete Group")
        self.add_perm_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                padding: 7px 12px;
            }
        """)

        self.delete_perm_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
                color: white;
                padding: 7px 12px;
            }
        """)

        self.add_group_btn.setStyleSheet("""
            QPushButton {
                background-color: #3498db;
                color: white;
                padding: 7px 12px;
            }
        """)

        self.save_group_btn.setStyleSheet("""
            QPushButton {
                background-color: #f39c12;
                color: black;
                padding: 7px 12px;
            }
        """)

        self.del_group_btn.setStyleSheet("""
            QPushButton {
                background-color: #922b21;
                color: white;
                padding: 7px 12px;
            }
        """)

        self.add_perm_btn.clicked.connect(self.add_permission)
        self.delete_perm_btn.clicked.connect(self.delete_permission)
        self.add_group_btn.clicked.connect(self.add_group)
        self.save_group_btn.clicked.connect(self.save_group_changes)
        self.del_group_btn.clicked.connect(self.delete_group)

        for button in [
            self.add_perm_btn,
            self.delete_perm_btn,
            self.add_group_btn,
            self.save_group_btn,
            self.del_group_btn,
        ]:
            button.setMinimumHeight(32)
            button.setCursor(Qt.PointingHandCursor)

        button_layout.addWidget(self.add_perm_btn)
        button_layout.addWidget(self.delete_perm_btn)
        button_layout.addWidget(self.add_group_btn)
        button_layout.addWidget(self.save_group_btn)
        button_layout.addWidget(self.del_group_btn)

        layout.addLayout(button_layout)
        tab = QWidget()
        tab.setLayout(layout)
        self.tabs.addTab(tab, "Groups Available")

    # ========================================================
    # LOAD DATA
    # ========================================================
    def load_user_worker(self):
        self.worker = UserManagementStartupWorker()
        self.worker.finished.connect(self.on_startup_loaded)
        self.worker.failed.connect(self.on_startup_failed)
        self.worker.start()

    def on_startup_failed(self, error):
        self.setEnabled(True)
        QMessageBox.critical(
            self, "Startup Error", f"Failed to load User Management:\n\n{error}"
        )

    def on_startup_loaded(self, data):
        self.cached_users = data.get("users", [])
        self.groups = data.get("groups", [])
        self.permissions = data.get("perms", [])

        self.group_permissions = data.get("gp_map", [])

        # Group combo is needed for user management
        self.load_group_combo()

        # Users tab is available to authorized users
        self._populate_users(self.cached_users)

        # Groups tab is Admin-only
        if self.is_admin_user:
            self._populate_groups(self.groups, self.permissions, self.group_permissions)

        self.setEnabled(True)

    # ========================================================
    # GROUP COMBO
    # ========================================================

    def load_group_combo(self):
        self.group_combo.clear()
        self.group_combo.addItem("")
        for group in self.groups:

            self.group_combo.addItem(group["group_name"])

    # ========================================================
    # ADD USER
    # ========================================================

    def save_user(self):
        username = self.username_input.text().strip()
        fullname = self.fullname_input.text().strip()
        email = self.email_input.text().strip()
        group_name = self.group_combo.currentText().strip()
        status = self.status_combo.currentText().strip()

        if not username:
            QMessageBox.warning(self, "Missing Information", "Username is required.")

            return

        group_id = None

        if group_name:

            group = UserService.get_group_by_name(group_name)

            if not group:

                QMessageBox.warning(
                    self, "Invalid Group", f"Group '{group_name}' was not found."
                )

                return

            group_id = group["group_id"]

        try:

            result = UserService.create_user(
                {
                    "username": username,
                    "email": email,
                    "status": status or "Active",
                    "group_id": group_id,
                    "SNo": None,
                    "created_by": self.user.get("username"),
                }
            )

            QMessageBox.information(
                self,
                "User Created",
                (
                    f"User '{username}' created successfully.\n\n"
                    f"User ID: {result['user_id']}\n"
                    f"Default password: root\n\n"
                    "The user must change the password "
                    "during the first login."
                ),
            )

            self.clear_form()

            self.reload_users()

        except Exception as e:

            QMessageBox.critical(self, "Error", f"Could not save user:\n\n{e}")

    # ========================================================
    # CLEAR FORM
    # ========================================================

    def clear_form(self):

        self.username_input.clear()
        self.fullname_input.clear()
        self.email_input.clear()

        self.group_combo.setCurrentIndex(0)

        self.status_combo.setCurrentIndex(0)

    # ========================================================
    # USERS TABLE
    # ========================================================

    def _populate_users(self, users):
        self.users_in_group_table.setRowCount(0)
        group_names = sorted({u["group_name"] for u in users if u.get("group_name")})

        for user in users:

            row = self.users_in_group_table.rowCount()
            self.users_in_group_table.insertRow(row)

            # Username
            username_item = QTableWidgetItem(user["username"])
            username_item.setData(Qt.UserRole, user["user_id"])
            username_item.setFlags(username_item.flags() | Qt.ItemIsEditable)
            self.users_in_group_table.setItem(row, 0, username_item)

            # Group
            group_combo = QComboBox()
            group_combo.addItems(group_names)
            group_combo.setCurrentText(user.get("group_name") or "")
            self.users_in_group_table.setCellWidget(row, 1, group_combo)

            # Status
            status_combo = QComboBox()

            status_combo.addItems(
                [
                    "Active",
                    "Inactive",
                    "Dormant",
                ]
            )

            current_status = user.get("status") or "Active"

            status_combo.setCurrentText(current_status)

            self.users_in_group_table.setCellWidget(row, 2, status_combo)

    # ========================================================
    # RELOAD USERS
    # ========================================================

    def reload_users(self):

        try:
            self.cached_users = UserService.get_users()
            self._populate_users(self.cached_users)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to reload users:\n\n{e}")

    # ========================================================
    # SEARCH
    # ========================================================

    def filter_users(self, text):
        text = text.lower().strip()
        for row in range(self.users_in_group_table.rowCount()):
            username_item = self.users_in_group_table.item(row, 0)
            group_combo = self.users_in_group_table.cellWidget(row, 1)
            username = username_item.text().lower() if username_item else ""
            group = group_combo.currentText().lower() if group_combo else ""
            match = text in username or text in group
            self.users_in_group_table.setRowHidden(row, not match)

    # ========================================================
    # SAVE USER CHANGES
    # ========================================================

    def save_user_changes(self):

        row = self.users_in_group_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "No Selection", "Please select a user.")
            return

        username_item = self.users_in_group_table.item(row, 0)
        user_id = username_item.data(Qt.UserRole)
        username = username_item.text().strip()
        group_combo = self.users_in_group_table.cellWidget(row, 1)
        status_combo = self.users_in_group_table.cellWidget(row, 2)
        group_name = group_combo.currentText().strip()
        status = status_combo.currentText().strip()

        if not username:
            QMessageBox.warning(self, "Invalid Username", "Username cannot be empty.")
            return
        group = UserService.get_group_by_name(group_name)
        if not group:
            QMessageBox.warning(
                self, "Invalid Group", f"Group '{group_name}' does not exist."
            )
            return

        confirm = QMessageBox.question(
            self, "Confirm", "Save these changes?", QMessageBox.Yes | QMessageBox.No
        )

        if confirm != QMessageBox.Yes:
            return

        try:

            UserService.update_user(
                user_id,
                username,
                group["group_id"],
                status,
            )

            QMessageBox.information(
                self, "Success", f"User '{username}' updated successfully."
            )

            self.reload_users()

        except Exception as e:

            QMessageBox.critical(self, "Error", f"Failed to update user:\n\n{e}")

    # ========================================================
    # DELETE USER
    # ========================================================

    def delete_user(self):

        row = self.users_in_group_table.currentRow()

        if row < 0:

            QMessageBox.warning(self, "No Selection", "Please select a user.")

            return

        username_item = self.users_in_group_table.item(row, 0)
        username = username_item.text()
        user_id = username_item.data(Qt.UserRole)
        confirm = QMessageBox.question(
            self,
            "Confirm Delete",
            (f"Are you sure you want to delete " f"user '{username}'?"),
            QMessageBox.Yes | QMessageBox.No,
        )

        if confirm != QMessageBox.Yes:
            return

        try:

            UserService.delete_user(user_id)
            QMessageBox.information(
                self, "Deleted", f"User '{username}' deleted successfully."
            )

            self.reload_users()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to delete user:\n\n{e}")

    # ========================================================
    # EDIT HIGHLIGHT
    # ========================================================

    def mark_edited_cell(self, item):
        item.setBackground(QColor("#fff3b0"))

    # ========================================================
    # GROUP TABLE
    # ========================================================

    def _populate_groups(self, groups, permissions, gp_map):

        table = self.groups_available_table
        table.blockSignals(True)
        table.clearContents()
        table.setRowCount(0)
        table.setColumnCount(3 + len(permissions))

        headers = [
            "Grp ID",
            "Group Name",
            "Description",
        ]

        headers += [permission["perm_name"] for permission in permissions]
        table.setHorizontalHeaderLabels(headers)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)

        for column in range(3, table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.Interactive)

        # ----------------------------------------------------
        # Permission lookup
        # ----------------------------------------------------

        gp_lookup = {
            (row["group_id"], row["perm_id"]): row["allowed"] for row in gp_map
        }

        # ----------------------------------------------------
        # Populate
        # ----------------------------------------------------

        for group in groups:

            row = table.rowCount()

            table.insertRow(row)

            # Group ID
            item = QTableWidgetItem(str(group["group_id"]))

            item.setFlags(item.flags() & ~Qt.ItemIsEditable)

            table.setItem(row, 0, item)
            # Group name
            table.setItem(row, 1, QTableWidgetItem(group["group_name"]))
            # Description
            table.setItem(row, 2, QTableWidgetItem(group.get("description") or ""))
            # Permissions
            for index, permission in enumerate(permissions):
                combo = QComboBox()
                combo.addItems(
                    [
                        "NO",
                        "YES",
                    ]
                )

                allowed = gp_lookup.get((group["group_id"], permission["perm_id"]), 0)
                combo.setCurrentText("YES" if allowed else "NO")
                table.setCellWidget(row, 3 + index, combo)
        table.blockSignals(False)
        table.resizeColumnsToContents()
        table.viewport().update()

    # ========================================================
    # ADD GROUP
    # ========================================================

    def add_group(self):

        name, ok = QInputDialog.getText(self, "New Group", "Enter Group Name:")

        if not ok or not name.strip():
            return

        description, ok = QInputDialog.getText(
            self, "Group Description", "Enter Description:"
        )

        if not ok:
            description = ""

        try:

            UserService.create_group(name, description)
            QMessageBox.information(self, "Success", f"Group '{name}' added.")
            self.reload_management_data()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to add group:\n\n{e}")

    # ========================================================
    # DELETE GROUP
    # ========================================================

    def delete_group(self):

        row = self.groups_available_table.currentRow()

        if row < 0:

            QMessageBox.warning(self, "No Selection", "Please select a group.")

            return

        gid_item = self.groups_available_table.item(row, 0)
        name_item = self.groups_available_table.item(row, 1)
        group_id = int(gid_item.text())
        group_name = name_item.text()
        confirm = QMessageBox.question(
            self,
            "Confirm Delete",
            (f"Are you sure you want to delete " f"group '{group_name}'?"),
            QMessageBox.Yes | QMessageBox.No,
        )

        if confirm != QMessageBox.Yes:
            return

        try:

            UserService.delete_group(group_id)
            QMessageBox.information(self, "Deleted", f"Group '{group_name}' deleted.")
            self.reload_management_data()

        except Exception as e:

            QMessageBox.critical(self, "Error", f"Could not delete group:\n\n{e}")

    # ========================================================
    # ADD PERMISSION
    # ========================================================

    def add_permission(self):

        dialog = PermissionDialog(self)

        if dialog.exec_() != QDialog.Accepted:
            return

        data = dialog.get_data()

        if not data["name"]:

            QMessageBox.warning(self, "Error", "Permission name is required.")

            return

        try:

            UserService.create_permission(
                name=data["name"],
                ui_key=data["ui_key"],
                ui_type=data["ui_type"],
                category=data["category"],
            )

            QMessageBox.information(self, "Success", "Permission created successfully.")

            self.reload_management_data()

        except Exception as e:

            QMessageBox.critical(self, "Error", f"Could not create permission:\n\n{e}")

    # ========================================================
    # DELETE PERMISSION
    # ========================================================

    def delete_permission(self):

        column = self.groups_available_table.currentColumn()

        if column < 3:

            QMessageBox.warning(
                self, "Invalid Selection", "Select a permission column first."
            )

            return

        header_item = self.groups_available_table.horizontalHeaderItem(column)

        if not header_item:
            return

        permission_name = header_item.text()

        confirm = QMessageBox.question(
            self,
            "Confirm Delete",
            (
                f"Delete permission "
                f"'{permission_name}'?\n\n"
                "It will be removed from all groups."
            ),
            QMessageBox.Yes | QMessageBox.No,
        )

        if confirm != QMessageBox.Yes:
            return

        try:

            UserService.delete_permission(permission_name)

            QMessageBox.information(
                self, "Deleted", f"Permission '{permission_name}' deleted."
            )

            self.reload_management_data()

        except Exception as e:

            QMessageBox.critical(self, "Error", f"Failed to delete permission:\n\n{e}")

    # ========================================================
    # SAVE GROUP PERMISSIONS
    # ========================================================

    def save_group_changes(self):

        groups = []
        permission_values = {}

        table = self.groups_available_table

        # ----------------------------------------------------
        # Collect groups
        # ----------------------------------------------------

        for row in range(table.rowCount()):

            group_id = int(table.item(row, 0).text())

            description_item = table.item(row, 2)

            description = description_item.text() if description_item else ""

            groups.append(
                {
                    "group_id": group_id,
                    "description": description,
                }
            )

        # ----------------------------------------------------
        # Collect permission values
        # ----------------------------------------------------

        for permission_index, permission in enumerate(self.permissions):

            column = 3 + permission_index

            # We save the UI element only once
            ui_element = permission.get("ui_element") or ""

            # The value can differ by group
            for row in range(table.rowCount()):

                group_id = int(table.item(row, 0).text())

                combo = table.cellWidget(row, column)

                allowed = combo.currentText() == "YES" if combo else False

                permission_values[(group_id, permission["perm_id"])] = {
                    "perm_id": permission["perm_id"],
                    "ui_element": ui_element,
                    "allowed": allowed,
                }

        # ----------------------------------------------------
        # Convert to service format
        # ----------------------------------------------------

        permission_rows = []

        for permission in self.permissions:

            permission_rows.append(
                {
                    "perm_id": permission["perm_id"],
                    "ui_element": permission.get("ui_element") or "",
                    "allowed": False,
                }
            )

        try:

            # Update group descriptions and
            # permissions individually.
            for group in groups:

                group_permissions = []

                for permission in self.permissions:

                    key = (group["group_id"], permission["perm_id"])

                    value = permission_values.get(key)

                    group_permissions.append(
                        {
                            "perm_id": permission["perm_id"],
                            "ui_element": permission.get("ui_element") or "",
                            "allowed": value["allowed"] if value else False,
                        }
                    )

                UserService.save_group_permissions([group], group_permissions)

            QMessageBox.information(
                self, "Saved", "Group permissions updated successfully."
            )

            self.reload_management_data()

        except Exception as e:

            QMessageBox.critical(
                self, "Error", f"Could not save group permissions:\n\n{e}"
            )

    # ========================================================
    # REFRESH EVERYTHING
    # ========================================================

    def reload_management_data(self):

        try:

            data = UserService.load_startup_data()

            self.cached_users = data["users"]
            self.groups = data["groups"]
            self.permissions = data["perms"]
            self.group_permissions = data["gp_map"]

            self.load_group_combo()

            self._populate_users(self.cached_users)

            self._populate_groups(self.groups, self.permissions, self.group_permissions)

        except Exception as e:

            QMessageBox.critical(
                self, "Refresh Error", f"Failed to refresh data:\n\n{e}"
            )
