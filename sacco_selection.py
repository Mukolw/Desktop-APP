from PyQt5.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QHBoxLayout,
    QFormLayout,
    QMessageBox,
    QTableWidget,
    QLineEdit,
    QListWidget,
    QTableWidgetItem,
    QListWidgetItem,
    QDoubleSpinBox,
)
from PyQt5.QtGui import QFont
from db_connection_b2k import (
    set_current_database,
    get_master_connection,
    initialize_master_database,
    initialize_database,
    get_connection,
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
import re, bcrypt


class MasterLoginDialog(QDialog):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Admin Login Required")
        self.setFixedSize(350, 200)

        layout = QVBoxLayout(self)

        # -------- Title --------
        title = QLabel("Admin Login")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size:18px; font-weight:bold;")
        layout.addWidget(title)

        self.setStyleSheet("""
            QLineEdit {
                padding:10px;
                font-size:15px;
            }
            QPushButton {
                padding:10px;
                font-size:15px;
            }
        """)
        # -------- Username --------
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Enter username")
        self.username_input.setFocus()
        layout.addWidget(self.username_input)

        # -------- Password --------
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Enter password")
        self.password_input.setEchoMode(QLineEdit.Password)
        self.password_input.returnPressed.connect(self.authenticate)
        layout.addWidget(self.password_input)

        # -------- Buttons --------
        btn_layout = QHBoxLayout()

        self.login_btn = QPushButton("Login")
        self.cancel_btn = QPushButton("Cancel")

        btn_layout.addWidget(self.login_btn)
        btn_layout.addWidget(self.cancel_btn)

        layout.addLayout(btn_layout)

        # -------- Flags --------
        self.is_admin = False

        # -------- Connections --------
        self.login_btn.clicked.connect(self.authenticate)
        self.cancel_btn.clicked.connect(self.reject)

    # ---------------------------------------------------
    def authenticate(self):
        username = self.username_input.text().strip()
        password = self.password_input.text().strip()

        if not username or not password:
            QMessageBox.warning(self, "Error", "Enter username and password")
            return

        conn = get_master_connection()
        cursor = conn.cursor()

        try:
            # 🔥 STEP 1: GET USER ONLY
            cursor.execute(
                """
                SELECT u.username, u.password_hash,  u.group_id, g.group_name, g.edit_database
                FROM users u
                LEFT JOIN group_s g ON u.group_id = g.group_id
                WHERE LOWER(u.username) = LOWER(%s)
            """,
                (username,),
            )

            user = cursor.fetchone()

            if not user:
                QMessageBox.warning(
                    self, "Login Failed", "Invalid username or password"
                )
                return

            # 🔥 STEP 2: CHECK PASSWORD USING BCRYPT
            stored_hash = user["password_hash"]

            if not bcrypt.checkpw(password.encode(), stored_hash.encode()):
                QMessageBox.warning(
                    self, "Login Failed", "Invalid username or password"
                )
                return

            # 🔥 STEP 3: PERMISSION CHECK
            is_admin = user.get("group_name", "").lower() == "admin"
            can_edit_db = (
                user["edit_database"] == 1
                if user["edit_database"] is not None
                else False
            )

            if is_admin or can_edit_db:
                self.is_admin = True
                self.accept()
            else:
                QMessageBox.critical(
                    self,
                    "Access Denied",
                    "You do not have permission to create a SACCO",
                )

        finally:
            conn.close()


class SaccoWorker(QThread):

    finished = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, user, parent=None):
        super().__init__(parent)
        self.user = user

    def run(self):

        conn = None

        try:

            conn = get_master_connection()

            with conn.cursor() as cursor:

                # =================================================
                # ADMIN → LOAD ALL SACCOs
                # =================================================

                if self.user.get("group_id") == 1:

                    cursor.execute("""
                        SELECT
                            sacco_id,
                            sacco_name,
                            database_name
                        FROM saccos
                        ORDER BY sacco_name
                    """)

                # =================================================
                # NORMAL USER → LOAD ASSIGNED SACCOs ONLY
                # =================================================

                else:

                    cursor.execute(
                        """
                        SELECT
                            s.sacco_id,
                            s.sacco_name,
                            s.database_name
                        FROM saccos s
                        INNER JOIN user_saccos us
                            ON us.sacco_id = s.sacco_id
                        WHERE us.user_id = %s
                        ORDER BY s.sacco_name
                        """,
                        (self.user["user_id"],),
                    )

                # =================================================
                # IMPORTANT:
                # fetchall() may return a tuple depending on
                # the cursor configuration.
                # The signal expects a list.
                # =================================================

                rows = cursor.fetchall()

                data = list(rows) if rows else []

            # Always emit a LIST
            self.finished.emit(data)

        except Exception as e:

            self.failed.emit(str(e))

        finally:

            if conn:
                conn.close()


class SaccoSelectionDialog(QDialog):

    def __init__(self, user):
        super().__init__()
        self.user = user
        self.selected_db = None

        initialize_master_database()
        self.setWindowTitle("ProfitPulse")
        self.setFixedSize(550, 400)

        font = QFont("Segoe UI", 12)
        self.setFont(font)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(25, 20, 25, 20)
        main_layout.setSpacing(18)

        # ---------- Title ----------
        title = QLabel("")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("""
            QLabel{
                font-size:22px;
                font-weight:600;
                color:#2c3e50;
            }
        """)
        main_layout.addWidget(title)

        info = QLabel("Double click to open")
        info.setAlignment(Qt.AlignCenter)
        info.setStyleSheet("""
            QLabel{
                font-size:13px;
                color:#7f8c8d;
            }
        """)
        main_layout.addWidget(info)

        # ---------- Table ----------
        self.table = QTableWidget()
        self.table.setColumnCount(1)
        self.table.setRowCount(1)
        self.table.setItem(0, 0, QTableWidgetItem("Loading..."))
        self.table.setHorizontalHeaderLabels(["Select Me"])

        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)

        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumHeight(200)

        main_layout.addWidget(self.table)

        # ---------- Buttons ----------
        btn_layout = QHBoxLayout()

        self.add_btn = QPushButton("➕ Add New")
        self.manage_groups_btn = QPushButton("⚙ Manage All")
        self.manage_groups_btn.setMinimumHeight(40)
        self.open_btn = QPushButton("Open")
        self.open_btn.setDefault(True)
        self.open_btn.setAutoDefault(True)

        self.add_btn.setMinimumHeight(40)
        btn_layout.addWidget(self.manage_groups_btn)
        self.open_btn.setMinimumHeight(40)

        btn_layout.addWidget(self.add_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self.open_btn)

        main_layout.addLayout(btn_layout)

        # ---------- Styling ----------
        self.setStyleSheet("""
            QDialog{
                background-color:#e8f1d4;
            }

            QTableWidget{
                border:1px solid #dcdcdc; gridline-color:#e8f1d4;
                background:white;  font-size:16px; selection-background-color:#3498db; selection-color:white;
            }

            QHeaderView::section{
                background:#ecf0f1; padding:6px; border:1px solid #dcdcdc;font-weight:bold;font-size:16px;
            }

            QPushButton{
                padding:8px 18px;
                border-radius:6px;
                font-size:13px;
            }

            QPushButton:hover{
                background-color:#3498db;
                color:white;
            }

            QPushButton#add{
                background-color:#27ae60;
                color:white;
            }

            QPushButton#open{
                background-color:#8e44ad;
                color:white;
            }
        """)

        # ---------- Load Data ----------

        # ---------- Connections ----------
        self.open_btn.clicked.connect(self.accept_selection)
        self.manage_groups_btn.clicked.connect(self.manage_saccos)
        self.add_btn.clicked.connect(self.add_sacco)
        self.table.cellDoubleClicked.connect(self.accept_selection)
        QTimer.singleShot(0, self.load_saccos_async)

    # ---------------------------------------------------

    def load_saccos_async(self):
        self.worker = SaccoWorker(self.user)
        self.worker.finished.connect(self.apply_saccos)
        self.worker.start()

    def apply_saccos(self, rows):
        self.table.setRowCount(len(rows))

        for i, row in enumerate(rows):
            item = QTableWidgetItem(row["sacco_name"])
            item.setData(Qt.UserRole, row["database_name"])
            self.table.setItem(i, 0, item)

    '''def load_saccos(self):

        conn = get_master_connection()
        cursor = conn.cursor()

        try:
            # 🔐 ADMIN: sees all
            if self.user.get("group_id") == 1:
                cursor.execute("SELECT sacco_name, database_name FROM saccos")

            # 👤 NORMAL USER: sees only assigned SACCOs
            else:
                cursor.execute("""
                    SELECT s.sacco_name, s.database_name
                    FROM saccos s
                    JOIN user_saccos us ON us.sacco_id = s.sacco_id
                    WHERE us.user_id = %s
                """, (self.user["user_id"],))

            rows = cursor.fetchall()

            self.table.setRowCount(len(rows))

            for i, row in enumerate(rows):
                item = QTableWidgetItem(row["sacco_name"])
                item.setData(Qt.UserRole, row["database_name"])
                self.table.setItem(i, 0, item)

        finally:
            conn.close()'''

    # ---------------------------------------------------
    def accept_selection(self):

        row = self.table.currentRow()

        if row < 0:
            QMessageBox.warning(self, "Select SACCO", "Please choose a SACCO")
            return

        item = self.table.item(row, 0)

        db = item.data(Qt.UserRole)

        set_current_database(db)
        self.selected_db = db
        self.accept()

    # ---------------------------------------------------
    def add_sacco(self):
        """
        Add a new SACCO using a two-dialog flow:
        1. Admin login
        2. SACCO creation form with labels beside inputs
        """
        # Step 1: Admin login
        login = MasterLoginDialog()
        if login.exec_() != QDialog.Accepted or not login.is_admin:
            QMessageBox.critical(
                self, "Access Denied", "Only administrators can create a SACCO"
            )
            return

        # Step 2: SACCO creation dialog
        create_dialog = QDialog(self)
        create_dialog.setWindowTitle("Create New")
        create_dialog.setFixedSize(500, 450)

        layout = QVBoxLayout(create_dialog)

        # Form layout: label beside input
        form_layout = QFormLayout()
        form_layout.setLabelAlignment(Qt.AlignRight)
        form_layout.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
        form_layout.setHorizontalSpacing(15)
        form_layout.setVerticalSpacing(10)

        # SACCO fields
        self.sacco_name_input = QLineEdit()
        form_layout.addRow("SACCO Name:", self.sacco_name_input)

        self.db_name_input = QLineEdit()
        self.db_name_input.setPlaceholderText("Lowercase, max 10 chars, no numbers")
        form_layout.addRow("Database Name:", self.db_name_input)

        self.prefix_input = QLineEdit()
        form_layout.addRow("Prefix:", self.prefix_input)

        self.address_input = QLineEdit()
        form_layout.addRow("Address:", self.address_input)

        self.reg_no_input = QLineEdit()
        form_layout.addRow("Registration No:", self.reg_no_input)

        self.phone_input = QLineEdit()
        form_layout.addRow("Phone:", self.phone_input)

        self.email_input = QLineEdit()
        form_layout.addRow("Email:", self.email_input)

        self.logo_path_input = QLineEdit()
        form_layout.addRow("Logo Path:", self.logo_path_input)

        self.entry_fee_input = QDoubleSpinBox()
        self.entry_fee_input.setMaximum(1000000)
        self.entry_fee_input.setValue(500.0)
        form_layout.addRow("Entry Fee:", self.entry_fee_input)

        self.min_share_input = QDoubleSpinBox()
        self.min_share_input.setMaximum(1000000)
        self.min_share_input.setValue(2000.0)
        form_layout.addRow("Minimum Share:", self.min_share_input)

        self.contr_multiplier_input = QDoubleSpinBox()
        self.contr_multiplier_input.setMaximum(100)
        self.contr_multiplier_input.setValue(3.0)
        form_layout.addRow("Contribution Multiplier:", self.contr_multiplier_input)

        layout.addLayout(form_layout)

        # Buttons
        btn_layout = QHBoxLayout()
        self.create_btn = QPushButton("Create New")
        self.cancel_btn = QPushButton("Cancel")
        btn_layout.addStretch()
        btn_layout.addWidget(self.cancel_btn)
        btn_layout.addWidget(self.create_btn)
        layout.addLayout(btn_layout)

        # Button connections
        self.create_btn.clicked.connect(lambda: self._create_sacco(create_dialog))
        self.cancel_btn.clicked.connect(create_dialog.reject)

        create_dialog.exec_()

    def _create_sacco(self, dialog_widget):

        # ---------- Read form inputs ----------
        sacco_name = self.sacco_name_input.text().strip()
        db_name = self.db_name_input.text().strip()
        prefix = self.prefix_input.text().strip()
        address = self.address_input.text().strip()
        reg_no = self.reg_no_input.text().strip()
        phone = self.phone_input.text().strip()
        email = self.email_input.text().strip()
        logo_path = self.logo_path_input.text().strip()
        entry_fee = self.entry_fee_input.value()  # assuming QDoubleSpinBox
        min_share = self.min_share_input.value()  # assuming QDoubleSpinBox
        contr_multiplier = (
            self.contr_multiplier_input.value()
        )  # assuming QDoubleSpinBox

        # ---------- Validation ----------

        if not sacco_name or not db_name or not prefix:
            QMessageBox.warning(
                dialog_widget, "Error", "SACCO name, DB name, and prefix are required"
            )
            return

        if len(db_name) > 15 or not re.match(r"^[a-z][a-z_]{0,14}$", db_name):
            QMessageBox.warning(
                dialog_widget,
                "Error",
                "Database name must be lowercase, max 15 chars, no numbers or capitals",
            )
            return

        # ---------- Create Database ----------

        try:
            # Step 1: Create DB
            conn_master = get_master_connection()
            cursor_master = conn_master.cursor()
            cursor_master.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}`")

            conn_new = get_connection(db_name)
            cursor_new = conn_new.cursor()
            initialize_database(conn_new)

            # Step 4: Insert defaults

            cursor_new.execute(
                """
                INSERT INTO sacco_details (
                    name, address, reg_no, phone, email, logo_path,
                    entry_fee, min_share, Contr_Multiplier
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
                (
                    sacco_name,
                    address,
                    reg_no,
                    phone,
                    email,
                    logo_path,
                    entry_fee,
                    min_share,
                    contr_multiplier,
                ),
            )

            conn_new.commit()
            cursor_new.close()
            conn_new.close()

        except Exception as e:
            try:
                conn_server = get_master_connection()
                cursor_server = conn_server.cursor()
                cursor_server.execute(f"DROP DATABASE IF EXISTS `{db_name}`")
                conn_server.close()
            except:
                pass  # avoid crashing during cleanup
            QMessageBox.critical(
                dialog_widget, "Error", f"Failed to create SACCO:\n{str(e)}"
            )
            return

        # ---------- Insert into master ----------
        # Insert into master database
        conn_master = get_master_connection()
        cursor_master = conn_master.cursor()
        try:
            default_group_name = "admin"
            cursor_master.execute(
                """
                INSERT IGNORE INTO group_s (
                    group_name, description, edit_database
                )
                VALUES (%s, %s, %s)
            """,
                (default_group_name, "", 1),
            )

            default_username = "bantu"
            default_password = "13An+u"
            hashed_pw = bcrypt.hashpw(
                default_password.encode(), bcrypt.gensalt()
            ).decode()

            cursor_master.execute(
                """
                SELECT group_id FROM group_s WHERE group_name = %s
            """,
                (default_group_name,),
            )
            group = cursor_master.fetchone()

            if not group:
                raise Exception("Default group not found")

            group_id = group["group_id"]

            cursor_master.execute(
                """
                INSERT IGNORE INTO users (
                    user_id, username, password_hash, status, group_id
                ) VALUES (%s, %s, %s, %s, %s)
            """,
                (default_username, default_username, hashed_pw, "active", group_id),
            )

            cursor_master.execute(
                """
                INSERT INTO saccos (sacco_name, database_name, prefix)
                VALUES (%s, %s, %s)
            """,
                (sacco_name, db_name, prefix),
            )
            conn_master.commit()
        finally:
            cursor_master.close()
            conn_master.close()

        QMessageBox.information(
            dialog_widget,
            "Success",
            f"SACCO created successfully\nDefault user: {default_username} / {default_password}",
        )
        self.load_saccos_async()
        dialog_widget.accept()

    def manage_saccos(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Manage SACCOs")
        dialog.setFixedSize(400, 400)
        layout = QVBoxLayout(dialog)

        list_widget = QListWidget()
        layout.addWidget(list_widget)

        # Load all SACCOs
        conn = get_master_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT sacco_name, database_name FROM saccos ORDER BY sacco_name"
            )
            saccos = cursor.fetchall()
            for s in saccos:
                item = QListWidgetItem(s["sacco_name"])
                item.setData(Qt.UserRole, s["database_name"])
                list_widget.addItem(item)
        finally:
            conn.close()

        # Delete button
        delete_btn = QPushButton("🗑 Delete Selected SACCO")
        layout.addWidget(delete_btn)

        def delete_selected_sacco():
            selected_item = list_widget.currentItem()
            if not selected_item:
                QMessageBox.warning(dialog, "Error", "Select a SACCO to delete")
                return

            sacco_name = selected_item.text()
            db_name = selected_item.data(Qt.UserRole)
            reply = QMessageBox.question(
                dialog,
                "Confirm Delete",
                f"Are you sure you want to delete SACCO '{sacco_name}'?\nThis will delete its database permanently!",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

            # Delete the SACCO from master database
            conn = get_master_connection()
            cursor = conn.cursor()
            try:
                cursor.execute(f"DROP DATABASE `{db_name}`")
                cursor.execute("DELETE FROM saccos WHERE database_name=%s", (db_name,))
                conn.commit()
            finally:
                conn.close()

        delete_btn.clicked.connect(delete_selected_sacco)
        dialog.exec_()
