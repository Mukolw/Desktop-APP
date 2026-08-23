# login_window.py
from PyQt5.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QHBoxLayout,
    QComboBox,
    QMessageBox,
    QFormLayout,
    QWidget,
)
from PyQt5.QtGui import QFont, QIcon, QPixmap
from PyQt5.QtCore import Qt
import os, pymysql, sys, bcrypt

from PyQt5.QtCore import Qt, QTimer
from db_connection_b2k import get_master_connection, initialize_database  # type: ignore
from ui.users.users_page import UserDatabase


def resource_path(relative_path):
    """Get absolute path to resource (works in dev and PyInstaller exe)"""
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)


class LoginWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)

        # will be needed later for password verification and user management
        # self.db = UserDatabase()

        font = QFont("Segoe UI", 10)
        self.setFont(font)

        self.setWindowTitle("User Login")
        self.setFixedSize(500, 300)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.setup_ui()

    def setup_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(25, 20, 25, 20)
        main_layout.setSpacing(20)

        # ------------------ LEFT : LOGO ------------------
        logo_label = QLabel()
        pixmap = QPixmap(resource_path("icons/cash_crafters.png"))  # your logo path
        pixmap = pixmap.scaled(100, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        logo_label.setPixmap(pixmap)
        logo_label.setAlignment(Qt.AlignCenter)

        main_layout.addWidget(logo_label)

        # ------------------ RIGHT : LOGIN FORM ------------------
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setSpacing(15)

        # -------- Title --------
        title = QLabel("SYSTEM LOGIN")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("""
            QLabel {
                font-size: 22px;
                font-weight: 600;
                color: #2c3e50;
            }
        """)
        right_layout.addWidget(title)

        # -------- Form Layout --------
        form_layout = QFormLayout()
        form_layout.setSpacing(12)

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Enter username")

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Enter password")
        self.password_input.setEchoMode(QLineEdit.Password)

        # 👁️ toggle button
        self.toggle_pwd_btn = QPushButton("👁️")
        self.toggle_pwd_btn.setCheckable(True)
        self.toggle_pwd_btn.setCursor(Qt.PointingHandCursor)
        self.toggle_pwd_btn.setToolTip("Show/Hide Password")

        self.toggle_pwd_btn.setStyleSheet("""
            QPushButton {
                border: none;
                background: transparent;
            }
        """)

        form_layout.addRow("Username:", self.username_input)
        # form_layout.addRow("Password:", self.password_input)
        pwd_layout = QHBoxLayout()
        pwd_layout.setSpacing(5)

        pwd_layout.addWidget(self.password_input)
        pwd_layout.addWidget(self.toggle_pwd_btn)

        form_layout.addRow("Password:", pwd_layout)

        right_layout.addLayout(form_layout)

        # -------- Buttons --------
        btn_layout = QHBoxLayout()

        self.login_btn = QPushButton("🔐 Login")
        self.login_btn.setObjectName("login")
        self.cancel_btn = QPushButton("❌ Cancel")
        self.cancel_btn.setObjectName("cancel")

        self.login_btn.setMinimumHeight(38)
        self.cancel_btn.setMinimumHeight(38)

        btn_layout.addStretch()
        btn_layout.addWidget(self.cancel_btn)
        btn_layout.addWidget(self.login_btn)

        right_layout.addLayout(btn_layout)

        main_layout.addWidget(right_widget)

        # --- Enter key behavior ---
        self.login_btn.setDefault(True)
        self.username_input.returnPressed.connect(self.password_input.setFocus)

        # -------- Style --------
        self.setStyleSheet("""
        QDialog{
            background-color:#fff5e6;}

        QLabel{
            font-size:16px; 
            font-weight:500}

        QLineEdit{
            padding:7px;
            border:1px solid #cfcfcf;
            border-radius:5px;
            font-size:13px;}

        QLineEdit:focus{
            border:1px solid #3498db;}

        QPushButton{
            padding:8px 16px;
            border-radius:5px;
            font-size:13px;}

        QPushButton#login{
            background-color:#27ae60;
            color:white;}

        QPushButton#login:hover{
            background-color:#219150;}

        QPushButton#cancel{
            background-color:#e67e22;
            color:white;}

        QPushButton#cancel:hover{
            background-color:#cf711f;}
    """)

        # -------- Connections --------
        self.toggle_pwd_btn.clicked.connect(self.toggle_password_visibility)
        self.login_btn.clicked.connect(self.try_login)
        self.cancel_btn.clicked.connect(self.reject)

    '''def show_welcome_toast(self, username, duration=2000):
        toast = QLabel(f"Welcome {username}!", self)
        toast.setStyleSheet("""
            QLabel {
                background-color: #3498db;
                color: white;  padding: 10px 20px; border-radius: 8px;
                font-weight: bold; font-size: 14pt;
            }
        """)
        toast.setAlignment(Qt.AlignCenter)

        toast.setWindowFlags(Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        toast.adjustSize()

        # ✅ Get center of the parent window
        parent_rect = self.rect()
        center_point = parent_rect.center()

        # ✅ Move toast to exact center
        toast.move(
            center_point.x() - toast.width() // 2,
            center_point.y() - toast.height() // 2
        )

        toast.show()

        QTimer.singleShot(duration, toast.close)'''

    def toggle_password_visibility(self):
        if self.toggle_pwd_btn.isChecked():
            self.password_input.setEchoMode(QLineEdit.Normal)
            self.toggle_pwd_btn.setText("🙈")
        else:
            self.password_input.setEchoMode(QLineEdit.Password)
            self.toggle_pwd_btn.setText("👁️")

    def try_login(self):
        """Verify username and password, then load user permissions."""
        uname = self.username_input.text().strip()
        pwd = self.password_input.text().strip()

        # --- Basic validation ---
        if not uname or not pwd:
            QMessageBox.warning(
                self, "Missing Info", "Please enter username and password."
            )
            return

        # conn = get_connection()
        conn = get_master_connection()

        try:
            with conn.cursor() as cur:

                # --- Check user record ---
                cur.execute(
                    """
                    SELECT user_id, username, password_hash, group_id, status, must_change_pwd
                    FROM users WHERE username=%s
                """,
                    (uname,),
                )  # <-- comma required for tuple

                user = cur.fetchone()

                if not user:
                    QMessageBox.warning(self, "Login Failed", "Invalid username.")
                    return

                if user["status"].lower() != "active":
                    QMessageBox.warning(
                        self, "Inactive User", "This user account is inactive."
                    )
                    return

                # --- Verify password ---
                if not bcrypt.checkpw(pwd.encode(), user["password_hash"].encode()):
                    QMessageBox.warning(self, "Login Failed", "Incorrect password.")
                    return

                # --- Check if user must change password ---
                if user.get("must_change_pwd", 0) == 1:
                    changed = self.prompt_change_password(user["user_id"])

                    if not changed:
                        return  # block login until password is changed

                # --- Load group permissions automatically ---
                cur.execute(
                    """
                    SELECT gp.*, p.perm_name
                    FROM group_permissions gp
                    JOIN permissions p ON gp.perm_id = p.perm_id
                    WHERE gp.group_id = %s
                """,
                    (user["group_id"],),
                )  # pass the integer ID

                group_perms = cur.fetchall()

                if not group_perms:
                    QMessageBox.warning(
                        self, "Error", "User group permissions not found."
                    )
                    return

                # Convert to a dictionary for easy access
                permissions = {
                    row["perm_name"]: bool(row["allowed"]) for row in group_perms
                }

                # Store in session
                self.logged_in_user = {
                    "user_id": user["user_id"],
                    "username": user["username"],
                    "group_id": user["group_id"],
                    "status": user["status"],
                    "permissions": permissions,
                }

            from main_page import MainWindow

            main_window = MainWindow(current_user=self.logged_in_user)
            # main_window.show()
            self.close()  # close the login window

            # QMessageBox.information(self, "Welcome", f"Welcome {user['username']}!")
            # self.show_welcome_toast(user['username'], duration=2000)
            self.accept()

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Login error:\n{e}")

        finally:
            conn.close()

    def prompt_change_password(self, user_id):
        """Open password change dialog and return True if successful."""
        dialog = ChangePasswordDialog(user_id, self)
        result = dialog.exec_()
        # exec_() returns QDialog.Accepted if user successfully changed password
        return result == QDialog.Accepted


class ChangePasswordDialog(QDialog):
    def __init__(self, user_id, parent=None):
        super().__init__(parent)
        self.user_id = user_id

        self.setWindowTitle("Change Password")
        self.setFixedSize(300, 200)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Enter New Password:"))
        self.new_password_input = QLineEdit()
        self.new_password_input.setEchoMode(QLineEdit.Password)
        layout.addWidget(self.new_password_input)

        layout.addWidget(QLabel("Confirm New Password:"))
        self.confirm_password_input = QLineEdit()
        self.confirm_password_input.setEchoMode(QLineEdit.Password)
        layout.addWidget(self.confirm_password_input)

        self.submit_btn = QPushButton("Change Password")
        self.submit_btn.clicked.connect(self.change_password)
        self.submit_btn = QPushButton("Change Password")
        self.submit_btn.clicked.connect(self.change_password)

        self.submit_btn.setStyleSheet("""
            QPushButton {
                background-color: #4169E1;
                color: white;
                border: none;
                border-radius: 8px;
                padding: 10px 18px;
                font-size: 13px;
                font-weight: bold;
            }

            QPushButton:hover {
                background-color: #3157c9;
            }

            QPushButton:pressed {
                background-color: #2447a8;
            }

            QPushButton:disabled {
                background-color: #b0b0b0;
                color: #f0f0f0;
            }
        """)
        layout.addWidget(self.submit_btn)

    def change_password(self):
        new_pwd = self.new_password_input.text().strip()
        confirm_pwd = self.confirm_password_input.text().strip()

        if not new_pwd or not confirm_pwd:
            QMessageBox.warning(self, "Input Error", "Both fields are required.")
            return

        if new_pwd != confirm_pwd:
            QMessageBox.warning(self, "Mismatch", "Passwords do not match.")
            return

        # Validate password strength
        error = self.validate_password(new_pwd)
        if error:
            QMessageBox.warning(self, "Invalid Password", error)
            return

        # --- Update DB ---
        conn = get_master_connection()
        try:
            hashed_pwd = bcrypt.hashpw(new_pwd.encode(), bcrypt.gensalt()).decode()
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE users
                    SET password_hash=%s, must_change_pwd=0, updated_at=NOW()
                    WHERE user_id=%s
                """,
                    (hashed_pwd, self.user_id),
                )
                conn.commit()
            QMessageBox.information(self, "Success", "Password changed successfully.")
            self.accept()  # closes dialog with QDialog.Accepted
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to change password:\n{e}")
        finally:
            conn.close()

    def validate_password(self, pwd):
        if len(pwd) < 8:
            return "Password must be at least 8 characters"
        if not any(c.isdigit() for c in pwd):
            return "Password must include a number"
        return None
