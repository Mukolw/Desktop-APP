from PyQt5.QtWidgets import (
    QWidget,
    QFormLayout,
    QMessageBox,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QLabel,
    QMainWindow,
    QStackedWidget,
    QPushButton,
)
import pymysql
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from db_connection_b2k import get_master_connection, get_connection
from PyQt5.QtGui import QIcon
from PyQt5.QtCore import QThread
from ui.users.users_page import UserDatabase


class LoadUserWorker(QThread):
    data_loaded = pyqtSignal(dict)

    def __init__(self, user_id):
        super().__init__()
        self.user_id = user_id

    def run(self):
        conn = get_master_connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute(
                    "SELECT full_name, email FROM users WHERE user_id=%s",
                    (self.user_id,),
                )
                result = cur.fetchone() or {}
                self.data_loaded.emit(result)
        finally:
            conn.close()


class UserProfileWindow(QMainWindow):
    """Window for current user to edit info and change password."""

    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.user_id = self.current_user.get("user_id")
        # self.db = UserDatabase()             # ✅ fix
        self.db = None

        self.setWindowTitle("User Profile")
        self.setFixedSize(450, 350)
        self.setup_ui()
        QTimer.singleShot(0, self.start_loading_user_info)

    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)

        # --- Top toolbar with icon buttons ---
        toolbar_layout = QHBoxLayout()
        self.edit_info_btn = QPushButton("📝 Edit Info")
        self.change_pwd_btn = QPushButton("🔑 Change Password")
        toolbar_layout.addWidget(self.edit_info_btn)
        toolbar_layout.addWidget(self.change_pwd_btn)
        toolbar_layout.addStretch()
        main_layout.addLayout(toolbar_layout)

        # --- Stacked widget ---
        self.stack = QStackedWidget()
        main_layout.addWidget(self.stack)

        # --- Page 0: Edit Member Info ---
        self.page_edit = QWidget()
        form_layout = QFormLayout()
        self.username_label = QLabel(f"Username: {self.current_user['username']}")
        self.name_input = QLineEdit(self.current_user.get("name", ""))
        self.email_input = QLineEdit(self.current_user.get("email", ""))
        form_layout.addRow("Username:", self.username_label)
        form_layout.addRow("Full Name:", self.name_input)
        form_layout.addRow("Email:", self.email_input)
        self.save_info_btn = QPushButton("💾 Save Info")
        form_layout.addRow(self.save_info_btn)
        self.page_edit.setLayout(form_layout)
        self.stack.addWidget(self.page_edit)

        # --- Page 1: Change Password ---
        self.page_pwd = QWidget()
        pwd_layout = QFormLayout()
        self.current_pwd_input = QLineEdit()
        self.current_pwd_input.setEchoMode(QLineEdit.Password)
        self.new_pwd_input = QLineEdit()
        self.new_pwd_input.setEchoMode(QLineEdit.Password)
        self.confirm_pwd_input = QLineEdit()
        self.confirm_pwd_input.setEchoMode(QLineEdit.Password)
        pwd_layout.addRow("Current Password:", self.current_pwd_input)
        pwd_layout.addRow("New Password:", self.new_pwd_input)
        pwd_layout.addRow("Confirm Password:", self.confirm_pwd_input)
        self.save_pwd_btn = QPushButton("🔑 Update Password")
        pwd_layout.addRow(self.save_pwd_btn)
        self.page_pwd.setLayout(pwd_layout)
        self.stack.addWidget(self.page_pwd)

        # --- Connections ---
        self.edit_info_btn.clicked.connect(
            lambda: self.stack.setCurrentWidget(self.page_edit)
        )
        self.change_pwd_btn.clicked.connect(
            lambda: self.stack.setCurrentWidget(self.page_pwd)
        )
        self.save_info_btn.clicked.connect(self.save_member_info)
        self.save_pwd_btn.clicked.connect(self.change_password)

    def get_db(self):
        if self.db is None:
            self.db = UserDatabase()
        return self.db

    def start_loading_user_info(self):
        self.worker = LoadUserWorker(self.user_id)
        self.worker.data_loaded.connect(self.on_user_data_loaded)
        self.worker.start()

    def on_user_data_loaded(self, member):
        self.name_input.setText(member.get("full_name", ""))
        self.email_input.setText(member.get("email", ""))

    def save_member_info(self):
        """Save edited member info."""
        name = self.name_input.text().strip()
        email = self.email_input.text().strip()
        if not name or not email:
            QMessageBox.warning(self, "Input Error", "Name and email cannot be empty.")
            return
        conn = get_master_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE users
                    SET full_name=%s, email=%s
                    WHERE user_id=%s
                """,
                    (name, email, self.user_id),
                )
                conn.commit()
            QMessageBox.information(
                self, "Success", "Information updated successfully."
            )
        finally:
            conn.close()

    def change_password(self):
        """Allow current user to change their own password."""
        current = self.current_pwd_input.text().strip()
        new_pwd = self.new_pwd_input.text().strip()
        confirm = self.confirm_pwd_input.text().strip()

        if not current or not new_pwd or not confirm:
            QMessageBox.warning(self, "Input Error", "All fields are required.")
            return
        if new_pwd != confirm:
            QMessageBox.warning(self, "Mismatch", "New passwords do not match.")
            return
        if len(new_pwd) < 8 or not any(c.isdigit() for c in new_pwd):
            QMessageBox.warning(
                self,
                "Invalid Password",
                "Password must be 8+ characters and include a number.",
            )
            return

        conn = get_master_connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute(
                    "SELECT password_hash FROM users WHERE user_id=%s", (self.user_id,)
                )
                user = cur.fetchone()
                if not user:
                    QMessageBox.warning(self, "Error", "User not found.")
                    return
                if not self.db.verify_password(current, user["password_hash"]):
                    QMessageBox.warning(self, "Error", "Current password is incorrect.")
                    return

                # Update password
                hashed = self.db.hash_password(new_pwd)
                cur.execute(
                    """
                    UPDATE users
                    SET password_hash=%s, must_change_pwd=0
                    WHERE user_id=%s
                """,
                    (hashed, self.user_id),
                )
                conn.commit()
                QMessageBox.information(
                    self, "Success", "Password updated successfully."
                )
                self.current_pwd_input.clear()
                self.new_pwd_input.clear()
                self.confirm_pwd_input.clear()
        finally:
            conn.close()
