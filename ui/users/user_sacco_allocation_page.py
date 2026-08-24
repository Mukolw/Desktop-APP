from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QHeaderView,
    QGroupBox,
    QAbstractItemView,
)

from PyQt5.QtCore import Qt

from services.user_service import UserService


class UserSaccoAllocationPage(QWidget):

    def __init__(self, current_user=None, parent=None):
        super().__init__(parent)

        self.current_user = current_user
        self.selected_user_id = None

        # group_name = str(self.current_user.get("group_name", "")).strip().lower()
        # print(group_name)

        # if group_name != "Admin":
        #     QMessageBox.warning(
        #         self,
        #         "Access Denied",
        #         "Only Administarators users can access SACCO allocation.",
        #     )
        #     self.setEnabled(False)
        #     return

        self.users = []
        self.saccos = []
        self.allocations = []

        self.setup_ui()
        self.load_users()
        self.load_saccos()

        self._allocation_loaded = False

    # ==========================================================
    # UI
    # ==========================================================

    def setup_ui(self):

        main_layout = QVBoxLayout(self)

        # ------------------------------------------------------
        # TITLE
        # ------------------------------------------------------

        title = QLabel("User SACCO Allocation")
        title.setStyleSheet("""
            QLabel {
                font-size: 20px;
                font-weight: bold;
                padding: 8px;
            }
            """)

        main_layout.addWidget(title)

        # ------------------------------------------------------
        # USER SELECTION
        # ------------------------------------------------------

        user_group = QGroupBox("Select User")

        user_layout = QHBoxLayout()

        user_layout.addWidget(QLabel("Search User:"))

        self.user_search = QLineEdit()
        self.user_search.setPlaceholderText("Search username, name or user ID...")

        user_layout.addWidget(self.user_search)

        user_layout.addWidget(QLabel("User:"))

        self.user_combo = QComboBox()
        self.user_combo.setMinimumWidth(300)

        user_layout.addWidget(self.user_combo)

        user_group.setLayout(user_layout)

        main_layout.addWidget(user_group)

        # ------------------------------------------------------
        # SACCO ALLOCATION
        # ------------------------------------------------------

        allocation_group = QGroupBox("Allocate SACCO")

        allocation_layout = QHBoxLayout()

        allocation_layout.addWidget(QLabel("Available SACCO:"))

        self.sacco_combo = QComboBox()
        self.sacco_combo.setMinimumWidth(350)

        allocation_layout.addWidget(self.sacco_combo)

        self.allocate_btn = QPushButton("Allocate SACCO")

        self.allocate_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                border-radius: 6px;
                padding: 7px 14px;
            }

            QPushButton:hover {
                background-color: #45a049;
            }
            """)

        allocation_layout.addWidget(self.allocate_btn)

        allocation_group.setLayout(allocation_layout)

        main_layout.addWidget(allocation_group)

        # ------------------------------------------------------
        # ALLOCATED SACCOS TABLE
        # ------------------------------------------------------

        allocated_label = QLabel("SACCOs Allocated to Selected User")

        allocated_label.setStyleSheet("""
            QLabel {
                font-weight: bold;
                font-size: 15px;
                padding-top: 10px;
            }
            """)

        main_layout.addWidget(allocated_label)

        self.allocation_table = QTableWidget(0, 6)

        self.allocation_table.setHorizontalHeaderLabels(
            [
                "ID",
                "SACCO",
                "Database",
                "Prefix",
                "Entry Fee",
                "Minimum Share",
            ]
        )

        self.allocation_table.setSelectionBehavior(QAbstractItemView.SelectRows)

        self.allocation_table.setSelectionMode(QAbstractItemView.SingleSelection)

        self.allocation_table.setEditTriggers(QAbstractItemView.NoEditTriggers)

        self.allocation_table.verticalHeader().setVisible(False)

        self.allocation_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )

        main_layout.addWidget(self.allocation_table)

        # ------------------------------------------------------
        # BUTTONS
        # ------------------------------------------------------

        button_layout = QHBoxLayout()

        self.refresh_btn = QPushButton("Refresh")

        self.remove_btn = QPushButton("Remove SACCO")

        self.remove_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
                color: white;
                border-radius: 6px;
                padding: 7px 14px;
            }

            QPushButton:hover {
                background-color: #c0392b;
            }
            """)

        button_layout.addStretch()

        button_layout.addWidget(self.refresh_btn)

        button_layout.addWidget(self.remove_btn)

        main_layout.addLayout(button_layout)

        # ------------------------------------------------------
        # SIGNALS
        # ------------------------------------------------------

        self.user_search.textChanged.connect(self.filter_users)

        self.user_combo.currentIndexChanged.connect(self.user_changed)

        self.allocate_btn.clicked.connect(self.allocate_sacco)

        self.remove_btn.clicked.connect(self.remove_sacco)

        self.refresh_btn.clicked.connect(self.refresh_current_user)

    # ==========================================================
    # LOAD USERS
    # ==========================================================

    def load_users(self):

        try:

            self.users = UserService.get_users_for_sacco_allocation()

            self.populate_users(self.users)

        except Exception as e:

            QMessageBox.critical(
                self,
                "Error",
                f"Failed to load users:\n{e}",
            )

    # ==========================================================
    # POPULATE USERS
    # ==========================================================

    def populate_users(self, users):

        self.user_combo.blockSignals(True)

        self.user_combo.clear()

        for user in users:

            username = user.get("username") or ""

            full_name = user.get("full_name") or ""

            user_id = user.get("user_id")

            if full_name:

                label = f"{username} - " f"{full_name} " f"({user_id})"

            else:

                label = f"{username} " f"({user_id})"

            self.user_combo.addItem(
                label,
                user_id,
            )

        self.user_combo.blockSignals(False)

        if self.user_combo.count() > 0:

            self.user_combo.setCurrentIndex(0)

            self.user_changed(0)

    # ==========================================================
    # FILTER USERS
    # ==========================================================

    def filter_users(self, text):

        text = (text or "").strip().lower()

        if not text:

            filtered = self.users

        else:

            filtered = []

            for user in self.users:

                username = str(user.get("username") or "").lower()

                full_name = str(user.get("full_name") or "").lower()

                user_id = str(user.get("user_id") or "").lower()

                if text in username or text in full_name or text in user_id:

                    filtered.append(user)

        self.populate_users(filtered)

    # ==========================================================
    # LOAD SACCOS
    # ==========================================================

    def load_saccos(self):

        try:

            self.saccos = UserService.get_saccos()

        except Exception as e:

            QMessageBox.critical(
                self,
                "Error",
                f"Failed to load SACCOs:\n{e}",
            )

    # ==========================================================
    # USER CHANGED
    # ==========================================================

    def user_changed(self, index):

        if index < 0:
            return

        user_id = self.user_combo.itemData(index)

        if not user_id:
            return

        self.selected_user_id = user_id

        self.refresh_current_user()

    # ==========================================================
    # REFRESH
    # ==========================================================

    def refresh_current_user(self):

        if not self.selected_user_id:
            return

        try:

            self.load_allocations()
            self.load_available_saccos()

        except Exception as e:

            QMessageBox.critical(
                self,
                "Error",
                f"Failed to refresh allocations:\n{e}",
            )

    # ==========================================================
    # LOAD ALLOCATIONS
    # ==========================================================

    def load_allocations(self):

        self.allocations = UserService.get_user_saccos(self.selected_user_id)

        self.allocation_table.setRowCount(0)

        for allocation in self.allocations:

            row = self.allocation_table.rowCount()

            self.allocation_table.insertRow(row)

            values = [
                allocation.get("id"),
                allocation.get("sacco_name"),
                allocation.get("database_name"),
                allocation.get("prefix"),
                allocation.get("entry_fee"),
                allocation.get("min_share"),
            ]

            for col, value in enumerate(values):

                item = QTableWidgetItem(str(value or ""))

                self.allocation_table.setItem(
                    row,
                    col,
                    item,
                )

    # ==========================================================
    # AVAILABLE SACCOS
    # ==========================================================

    def load_available_saccos(self):

        self.sacco_combo.clear()

        if not self.selected_user_id:
            return

        available = UserService.get_available_saccos(self.selected_user_id)

        for sacco in available:

            name = sacco.get("sacco_name") or ""

            database = sacco.get("database_name") or ""

            label = name

            if database:
                label += f" ({database})"

            self.sacco_combo.addItem(
                label,
                sacco.get("sacco_id"),
            )

    # ==========================================================
    # ALLOCATE SACCO
    # ==========================================================

    def allocate_sacco(self):

        if not self.selected_user_id:

            QMessageBox.warning(
                self,
                "No User",
                "Please select a user first.",
            )

            return

        sacco_id = self.sacco_combo.currentData()

        if not sacco_id:

            QMessageBox.warning(
                self,
                "No SACCO",
                "Please select a SACCO.",
            )

            return

        sacco_name = self.sacco_combo.currentText()

        confirm = QMessageBox.question(
            self,
            "Confirm Allocation",
            ("Allocate the following SACCO " "to this user?\n\n" f"{sacco_name}"),
            QMessageBox.Yes | QMessageBox.No,
        )

        if confirm != QMessageBox.Yes:
            return

        try:

            UserService.allocate_sacco_to_user(
                self.selected_user_id,
                sacco_id,
            )

            QMessageBox.information(
                self,
                "Success",
                "SACCO allocated successfully.",
            )

            self.refresh_current_user()

        except Exception as e:

            QMessageBox.critical(
                self,
                "Allocation Error",
                f"Failed to allocate SACCO:\n\n{e}",
            )

    # ==========================================================
    # REMOVE SACCO
    # ==========================================================

    def remove_sacco(self):

        row = self.allocation_table.currentRow()

        if row < 0:

            QMessageBox.warning(
                self,
                "No Selection",
                "Please select a SACCO allocation.",
            )

            return

        allocation_id = self.allocation_table.item(
            row,
            0,
        ).text()

        sacco_name = self.allocation_table.item(
            row,
            1,
        ).text()

        confirm = QMessageBox.question(
            self,
            "Confirm Removal",
            (f"Remove SACCO '{sacco_name}' " "from this user?"),
            QMessageBox.Yes | QMessageBox.No,
        )

        if confirm != QMessageBox.Yes:
            return

        try:

            UserService.remove_sacco_from_user(
                self.selected_user_id,
                int(allocation_id),
            )

            QMessageBox.information(
                self,
                "Removed",
                "SACCO allocation removed successfully.",
            )

            self.refresh_current_user()

        except Exception as e:

            QMessageBox.critical(
                self,
                "Error",
                f"Failed to remove SACCO:\n\n{e}",
            )
