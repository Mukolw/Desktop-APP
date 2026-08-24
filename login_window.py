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

        self.setWindowTitle("ProfitPulse - Login")
        self.setFixedSize(520, 550)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))

        self.setFont(QFont("Segoe UI", 10))

        self.setup_ui()

    def setup_ui(self):

        # =====================================================
        # MAIN WINDOW
        # =====================================================

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(35, 30, 35, 30)
        main_layout.setSpacing(0)

        # =====================================================
        # LOGO
        # =====================================================

        logo_container = QWidget()

        logo_layout = QVBoxLayout(logo_container)
        logo_layout.setContentsMargins(0, 0, 0, 5)
        logo_layout.setSpacing(5)

        logo_label = QLabel()

        pixmap = QPixmap(resource_path("icons/cash_crafters.png"))

        if not pixmap.isNull():

            pixmap = pixmap.scaled(95, 95, Qt.KeepAspectRatio, Qt.SmoothTransformation)

            logo_label.setPixmap(pixmap)

        else:

            logo_label.setText("💰")

        logo_label.setAlignment(Qt.AlignCenter)

        logo_layout.addWidget(logo_label)

        main_layout.addWidget(logo_container)

        # =====================================================
        # APPLICATION NAME
        # =====================================================

        title = QLabel("ProfitPulse")

        title.setAlignment(Qt.AlignCenter)

        title.setStyleSheet("""
            QLabel {
                font-size: 27px;
                font-weight: 700;
                color: #2c3e50;
            }
        """)

        main_layout.addWidget(title)

        # =====================================================
        # SUBTITLE
        # =====================================================

        subtitle = QLabel("Sign in to access your account")

        subtitle.setAlignment(Qt.AlignCenter)

        subtitle.setStyleSheet("""
            QLabel {
                font-size: 13px;
                color: #7f8c8d;
                margin-bottom: 20px;
            }
        """)

        main_layout.addWidget(subtitle)

        # =====================================================
        # LOGIN CARD
        # =====================================================

        login_card = QWidget()

        login_card.setObjectName("loginCard")

        card_layout = QVBoxLayout(login_card)

        card_layout.setContentsMargins(25, 22, 25, 22)

        card_layout.setSpacing(7)

        # =====================================================
        # USERNAME
        # =====================================================

        username_label = QLabel("Username")

        username_label.setObjectName("fieldLabel")

        card_layout.addWidget(username_label)

        self.username_input = QLineEdit()

        self.username_input.setPlaceholderText("Enter your username")

        self.username_input.setMinimumHeight(40)

        self.username_input.setClearButtonEnabled(True)

        card_layout.addWidget(self.username_input)

        # =====================================================
        # PASSWORD
        # =====================================================

        password_label = QLabel("Password")

        password_label.setObjectName("fieldLabel")

        card_layout.addWidget(password_label)

        password_container = QWidget()

        password_layout = QHBoxLayout(password_container)

        password_layout.setContentsMargins(0, 0, 0, 0)

        password_layout.setSpacing(5)

        self.password_input = QLineEdit()

        self.password_input.setPlaceholderText("Enter your password")

        self.password_input.setEchoMode(QLineEdit.Password)

        self.password_input.setMinimumHeight(40)

        self.toggle_pwd_btn = QPushButton("👁")

        self.toggle_pwd_btn.setFixedSize(42, 42)

        self.toggle_pwd_btn.setCheckable(True)

        self.toggle_pwd_btn.setCursor(Qt.PointingHandCursor)

        self.toggle_pwd_btn.setToolTip("Show / Hide Password")

        password_layout.addWidget(self.password_input)

        password_layout.addWidget(self.toggle_pwd_btn)

        card_layout.addWidget(password_container)

        # =====================================================
        # FORGOT PASSWORD
        # =====================================================

        forgot_layout = QHBoxLayout()

        forgot_layout.setContentsMargins(0, 0, 0, 0)

        forgot_layout.addStretch()

        self.forgot_password_link = QLabel('<a href="#">Forgot Password?</a>')

        self.forgot_password_link.setOpenExternalLinks(False)

        self.forgot_password_link.setCursor(Qt.PointingHandCursor)

        self.forgot_password_link.setStyleSheet("""
            QLabel {
                color: #3498db;
                font-size: 12px;
            }

            QLabel:hover {
                color: #21618c;
            }
        """)

        self.forgot_password_link.linkActivated.connect(self.open_forgot_password)

        forgot_layout.addWidget(self.forgot_password_link)

        card_layout.addLayout(forgot_layout)

        # =====================================================
        # LOGIN BUTTON
        # =====================================================

        self.login_btn = QPushButton("🔐  Sign In")

        self.login_btn.setObjectName("loginButton")

        self.login_btn.setMinimumHeight(40)

        self.login_btn.setCursor(Qt.PointingHandCursor)

        card_layout.addWidget(self.login_btn)

        # =====================================================
        # CANCEL BUTTON
        # =====================================================

        self.cancel_btn = QPushButton("Cancel")

        self.cancel_btn.setObjectName("cancelButton")

        self.cancel_btn.setMinimumHeight(38)

        self.cancel_btn.setCursor(Qt.PointingHandCursor)

        card_layout.addWidget(self.cancel_btn)

        main_layout.addWidget(login_card)

        # =====================================================
        # FOOTER
        # =====================================================

        main_layout.addStretch()

        footer = QLabel("© ProfitPulse • Secure Financial Management")

        footer.setAlignment(Qt.AlignCenter)

        footer.setStyleSheet("""
            QLabel {
                color: #95a5a6;
                font-size: 10px;
                padding-top: 12px;
            }
        """)

        main_layout.addWidget(footer)

        # =====================================================
        # WINDOW STYLE
        # =====================================================

        self.setStyleSheet("""
            QDialog {
                background-color: #fff5e6;
            }

            QWidget#loginCard {
                background-color: white;
                border: 1px solid #eadfd0;
                border-radius: 12px;
            }

            QLabel#fieldLabel {
                color: #34495e;
                font-size: 12px;
                font-weight: 600;
                border: none;
            }

            QLineEdit {
                background-color: #f8f9fa;
                border: 1px solid #dcdfe3;
                border-radius: 6px;
                padding: 8px 10px;
                font-size: 13px;
                color: #2c3e50;
            }

            QLineEdit:focus {
                background-color: white;
                border: 1px solid #3498db;
            }

            QLineEdit:hover {
                border: 1px solid #bfc5ca;
            }

            QPushButton {
                border-radius: 6px;
                font-size: 13px;
            }

            QPushButton#loginButton {
                background-color: #27ae60;
                color: white;
                border: none;
                font-weight: 600;
                margin-top: 8px;
            }

            QPushButton#loginButton:hover {
                background-color: #219150;
            }

            QPushButton#loginButton:pressed {
                background-color: #1e8449;
            }

            QPushButton#loginButton:disabled {
                background-color: #95a5a6;
            }

            QPushButton#cancelButton {
                background-color: #ecf0f1;
                color: #34495e;
                border: none;
            }

            QPushButton#cancelButton:hover {
                background-color: #dfe4e6;
            }

            QPushButton#cancelButton:pressed {
                background-color: #d5dbdb;
            }
        """)

        # =====================================================
        # PASSWORD TOGGLE STYLE
        # =====================================================

        self.toggle_pwd_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: none;
                color: #7f8c8d;
                font-size: 17px;
            }

            QPushButton:hover {
                background-color: #ecf0f1;
                border-radius: 5px;
            }

            QPushButton:pressed {
                background-color: #dfe4e6;
            }
        """)

        # =====================================================
        # CONNECTIONS
        # =====================================================

        self.toggle_pwd_btn.clicked.connect(self.toggle_password_visibility)

        self.login_btn.clicked.connect(self.try_login)

        self.cancel_btn.clicked.connect(self.reject)

        # =====================================================
        # KEYBOARD BEHAVIOUR
        # =====================================================

        self.username_input.returnPressed.connect(self.password_input.setFocus)

        self.password_input.returnPressed.connect(self.try_login)

        self.login_btn.setDefault(True)

        # Initial focus
        self.username_input.setFocus()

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
        dialog = ChangePasswordDialog(user_id=user_id, mode="first_login", parent=self)

        result = dialog.exec_()

        return result == QDialog.Accepted

    def open_forgot_password(self):

        dialog = ChangePasswordDialog(user_id=None, mode="forgot_password", parent=self)

        if dialog.exec_() == QDialog.Accepted:

            self.username_input.clear()
            self.password_input.clear()
            self.password_input.setFocus()


class ChangePasswordDialog(QDialog):

    def __init__(self, user_id=None, mode="first_login", parent=None):
        super().__init__(parent)

        self.user_id = user_id
        self.mode = mode

        self.is_forgot_password = mode == "forgot_password"

        if self.is_forgot_password:
            self.setWindowTitle("Reset Password")
            self.setFixedSize(430, 500)
        else:
            self.setWindowTitle("Change Password")
            self.setFixedSize(430, 430)

        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))

        self.setup_ui()

    def setup_ui(self):

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(30, 25, 30, 25)
        main_layout.setSpacing(12)

        # =====================================================
        # HEADER
        # =====================================================

        icon_label = QLabel("🔑" if self.is_forgot_password else "🔐")

        icon_label.setAlignment(Qt.AlignCenter)

        icon_label.setStyleSheet("""
            QLabel {
                font-size: 38px;
            }
        """)

        main_layout.addWidget(icon_label)

        # =====================================================
        # TITLE
        # =====================================================

        title = QLabel(
            "Reset Your Password" if self.is_forgot_password else "Change Your Password"
        )

        title.setAlignment(Qt.AlignCenter)

        title.setStyleSheet("""
            QLabel {
                font-size: 21px;
                font-weight: 600;
                color: #2c3e50;
            }
        """)

        main_layout.addWidget(title)

        # =====================================================
        # SUBTITLE
        # =====================================================

        subtitle = QLabel(
            "Enter your username and create a new password."
            if self.is_forgot_password
            else "Create a strong password to keep your account secure."
        )

        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setWordWrap(True)

        subtitle.setStyleSheet("""
            QLabel {
                font-size: 12px;
                color: #7f8c8d;
                padding-bottom: 8px;
            }
        """)

        main_layout.addWidget(subtitle)

        # =====================================================
        # USERNAME - FORGOT PASSWORD ONLY
        # =====================================================

        if self.is_forgot_password:

            username_label = QLabel("Username")

            username_label.setStyleSheet("""
                QLabel {
                    font-size: 13px;
                    font-weight: 600;
                    color: #34495e;
                }
            """)

            main_layout.addWidget(username_label)

            self.username_input = QLineEdit()

            self.username_input.setPlaceholderText("Enter your username")

            self.username_input.setMinimumHeight(40)

            self.username_input.setClearButtonEnabled(True)

            main_layout.addWidget(self.username_input)

        # =====================================================
        # NEW PASSWORD
        # =====================================================

        new_label = QLabel("New Password")

        new_label.setStyleSheet("""
            QLabel {
                font-size: 13px;
                font-weight: 600;
                color: #34495e;
            }
        """)

        main_layout.addWidget(new_label)

        new_password_layout = QHBoxLayout()
        new_password_layout.setSpacing(5)

        self.new_password_input = QLineEdit()

        self.new_password_input.setPlaceholderText("Enter your new password")

        self.new_password_input.setEchoMode(QLineEdit.Password)

        self.new_password_input.setMinimumHeight(40)

        self.toggle_new_btn = QPushButton("👁")

        self.toggle_new_btn.setFixedSize(40, 40)
        self.toggle_new_btn.setCursor(Qt.PointingHandCursor)

        new_password_layout.addWidget(self.new_password_input)

        new_password_layout.addWidget(self.toggle_new_btn)

        main_layout.addLayout(new_password_layout)

        # =====================================================
        # PASSWORD REQUIREMENTS
        # =====================================================

        self.requirements_label = QLabel(
            "Password must contain at least 8 characters and one number."
        )

        self.requirements_label.setWordWrap(True)

        self.requirements_label.setStyleSheet("""
            QLabel {
                font-size: 11px;
                color: #7f8c8d;
                padding-left: 3px;
            }
        """)

        main_layout.addWidget(self.requirements_label)

        # =====================================================
        # CONFIRM PASSWORD
        # =====================================================

        confirm_label = QLabel("Confirm Password")

        confirm_label.setStyleSheet("""
            QLabel {
                font-size: 13px;
                font-weight: 600;
                color: #34495e;
            }
        """)

        main_layout.addWidget(confirm_label)

        confirm_password_layout = QHBoxLayout()
        confirm_password_layout.setSpacing(5)

        self.confirm_password_input = QLineEdit()

        self.confirm_password_input.setPlaceholderText("Confirm your new password")

        self.confirm_password_input.setEchoMode(QLineEdit.Password)

        self.confirm_password_input.setMinimumHeight(40)

        self.toggle_confirm_btn = QPushButton("👁")

        self.toggle_confirm_btn.setFixedSize(40, 40)

        self.toggle_confirm_btn.setCursor(Qt.PointingHandCursor)

        confirm_password_layout.addWidget(self.confirm_password_input)

        confirm_password_layout.addWidget(self.toggle_confirm_btn)

        main_layout.addLayout(confirm_password_layout)

        # =====================================================
        # PASSWORD MATCH
        # =====================================================

        self.match_label = QLabel("")

        self.match_label.setStyleSheet("""
            QLabel {
                font-size: 11px;
                padding-left: 3px;
            }
        """)

        main_layout.addWidget(self.match_label)

        # =====================================================
        # BUTTONS
        # =====================================================

        main_layout.addStretch()

        button_layout = QHBoxLayout()
        button_layout.setSpacing(10)

        self.cancel_btn = QPushButton("Cancel")

        self.cancel_btn.setMinimumHeight(40)

        self.cancel_btn.setCursor(Qt.PointingHandCursor)

        self.submit_btn = QPushButton(
            "🔑 Reset Password" if self.is_forgot_password else "🔒 Change Password"
        )

        self.submit_btn.setMinimumHeight(40)

        self.submit_btn.setCursor(Qt.PointingHandCursor)

        button_layout.addWidget(self.cancel_btn)

        button_layout.addWidget(self.submit_btn)

        main_layout.addLayout(button_layout)

        # =====================================================
        # STYLE
        # =====================================================

        self.setStyleSheet("""
            QDialog {
                background-color: #ffffff;
            }

            QLineEdit {
                background-color: #f8f9fa;
                border: 1px solid #dcdfe3;
                border-radius: 6px;
                padding: 8px 10px;
                font-size: 13px;
                color: #2c3e50;
            }

            QLineEdit:focus {
                border: 1px solid #3498db;
                background-color: #ffffff;
            }

            QPushButton {
                border: none;
                border-radius: 6px;
                font-size: 13px;
                font-weight: 500;
            }
        """)

        # Cancel
        self.cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #ecf0f1;
                color: #34495e;
                padding: 8px 15px;
            }

            QPushButton:hover {
                background-color: #dfe4e6;
            }
        """)

        # Submit
        self.submit_btn.setStyleSheet("""
            QPushButton {
                background-color: #4169E1;
                color: white;
                padding: 8px 15px;
                font-weight: 600;
            }

            QPushButton:hover {
                background-color: #3157c9;
            }

            QPushButton:pressed {
                background-color: #2447a8;
            }

            QPushButton:disabled {
                background-color: #b0b0b0;
                color: #eeeeee;
            }
        """)

        # Password buttons
        password_button_style = """
            QPushButton {
                background-color: transparent;
                color: #7f8c8d;
                font-size: 16px;
            }

            QPushButton:hover {
                background-color: #ecf0f1;
            }
        """

        self.toggle_new_btn.setStyleSheet(password_button_style)

        self.toggle_confirm_btn.setStyleSheet(password_button_style)

        # =====================================================
        # CONNECTIONS
        # =====================================================

        self.cancel_btn.clicked.connect(self.reject)

        self.submit_btn.clicked.connect(self.change_password)

        self.toggle_new_btn.clicked.connect(self.toggle_new_password)

        self.toggle_confirm_btn.clicked.connect(self.toggle_confirm_password)

        self.new_password_input.textChanged.connect(self.check_password_strength)

        self.confirm_password_input.textChanged.connect(self.check_password_match)

        self.submit_btn.setDefault(True)

        # Focus appropriate field
        if self.is_forgot_password:
            self.username_input.setFocus()
        else:
            self.new_password_input.setFocus()

    # =========================================================
    # SHOW / HIDE NEW PASSWORD
    # =========================================================

    def toggle_new_password(self):

        if self.new_password_input.echoMode() == QLineEdit.Password:
            self.new_password_input.setEchoMode(QLineEdit.Normal)
            self.toggle_new_btn.setText("🙈")
        else:
            self.new_password_input.setEchoMode(QLineEdit.Password)
            self.toggle_new_btn.setText("👁")

    # =========================================================
    # SHOW / HIDE CONFIRM PASSWORD
    # =========================================================

    def toggle_confirm_password(self):

        if self.confirm_password_input.echoMode() == QLineEdit.Password:
            self.confirm_password_input.setEchoMode(QLineEdit.Normal)
            self.toggle_confirm_btn.setText("🙈")
        else:
            self.confirm_password_input.setEchoMode(QLineEdit.Password)
            self.toggle_confirm_btn.setText("👁")

    # =========================================================
    # PASSWORD STRENGTH
    # =========================================================

    def check_password_strength(self, password):

        if not password:
            self.requirements_label.setText(
                "Password must contain at least 8 characters and one number."
            )

            self.requirements_label.setStyleSheet("""
                QLabel {
                    font-size: 11px;
                    color: #7f8c8d;
                    padding-left: 3px;
                }
            """)

            return

        errors = []

        if len(password) < 8:
            errors.append("8+ characters")

        if not any(c.isdigit() for c in password):
            errors.append("one number")

        if not any(c.isupper() for c in password):
            errors.append("one uppercase letter")

        if not any(c.islower() for c in password):
            errors.append("one lowercase letter")

        if not errors:

            self.requirements_label.setText("✓ Strong password")

            self.requirements_label.setStyleSheet("""
                QLabel {
                    font-size: 11px;
                    color: #27ae60;
                    font-weight: 600;
                    padding-left: 3px;
                }
            """)

        else:

            self.requirements_label.setText(
                "Requirements remaining: " + ", ".join(errors)
            )

            self.requirements_label.setStyleSheet("""
                QLabel {
                    font-size: 11px;
                    color: #e67e22;
                    padding-left: 3px;
                }
            """)

    # =========================================================
    # PASSWORD MATCH
    # =========================================================

    def check_password_match(self):

        new_pwd = self.new_password_input.text()
        confirm_pwd = self.confirm_password_input.text()

        if not confirm_pwd:
            self.match_label.setText("")
            return

        if new_pwd == confirm_pwd:

            self.match_label.setText("✓ Passwords match")

            self.match_label.setStyleSheet("""
                QLabel {
                    font-size: 11px;
                    color: #27ae60;
                    font-weight: 600;
                    padding-left: 3px;
                }
            """)

        else:

            self.match_label.setText("✗ Passwords do not match")

            self.match_label.setStyleSheet("""
                QLabel {
                    font-size: 11px;
                    color: #e74c3c;
                    font-weight: 600;
                    padding-left: 3px;
                }
            """)

    # =========================================================
    # CHANGE PASSWORD
    # =========================================================

    def change_password(self):

        # =====================================================
        # 1. FORGOT PASSWORD → FIND USER BY USERNAME
        # =====================================================

        if self.is_forgot_password:

            username = self.username_input.text().strip()

            if not username:

                QMessageBox.warning(
                    self, "Username Required", "Please enter your username."
                )

                self.username_input.setFocus()
                return

            conn = None

            try:

                conn = get_master_connection()

                with conn.cursor() as cur:

                    cur.execute(
                        """
                        SELECT user_id, username, status
                        FROM users
                        WHERE username=%s
                        LIMIT 1
                        """,
                        (username,),
                    )

                    user = cur.fetchone()

                if not user:

                    QMessageBox.warning(
                        self,
                        "Account Not Found",
                        "No account was found with that username.",
                    )

                    self.username_input.setFocus()
                    return

                # ---------------------------------------------
                # Check account status
                # ---------------------------------------------

                if str(user["status"]).lower() != "active":

                    QMessageBox.warning(
                        self,
                        "Account Inactive",
                        "This user account is inactive. "
                        "Please contact an administrator.",
                    )

                    return

                # ---------------------------------------------
                # Store user ID
                # ---------------------------------------------

                self.user_id = user["user_id"]

            except Exception as e:

                QMessageBox.critical(
                    self,
                    "Account Lookup Failed",
                    f"Unable to find your account.\n\n{e}",
                )

                return

            finally:

                if conn:
                    conn.close()

        # =====================================================
        # 2. VALIDATE USER ID
        # =====================================================

        if not self.user_id:

            QMessageBox.warning(
                self, "Invalid User", "Unable to determine the user account."
            )

            return

        # =====================================================
        # 3. GET PASSWORDS
        # =====================================================

        new_pwd = self.new_password_input.text()
        confirm_pwd = self.confirm_password_input.text()

        # =====================================================
        # 4. REQUIRED FIELDS
        # =====================================================

        if not new_pwd or not confirm_pwd:

            QMessageBox.warning(
                self,
                "Missing Information",
                "Please enter and confirm your new password.",
            )

            return

        # =====================================================
        # 5. PASSWORD MATCH
        # =====================================================
        if new_pwd != confirm_pwd:

            QMessageBox.warning(
                self,
                "Passwords Do Not Match",
                "The passwords you entered do not match.",
            )

            self.confirm_password_input.setFocus()
            return

        # =====================================================
        # 6. PASSWORD STRENGTH
        # =====================================================
        error = self.validate_password(new_pwd)

        if error:

            QMessageBox.warning(self, "Weak Password", error)

            self.new_password_input.setFocus()
            return

        # =====================================================
        # 7. CONFIRM
        # =====================================================

        if self.is_forgot_password:
            message = "Are you sure you want to reset your password?"
            title = "Confirm Password Reset"

        else:

            message = "Are you sure you want to change your password?"
            title = "Confirm Password Change"

        reply = QMessageBox.question(
            self, title, message, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )

        if reply != QMessageBox.Yes:
            return

        # =====================================================
        # 8. DISABLE BUTTON
        # =====================================================

        self.submit_btn.setEnabled(False)

        self.submit_btn.setText(
            "Resetting..." if self.is_forgot_password else "Changing..."
        )

        conn = None

        try:
            conn = get_master_connection()

            # =================================================
            # HASH PASSWORD
            # =================================================

            hashed_pwd = bcrypt.hashpw(
                new_pwd.encode("utf-8"), bcrypt.gensalt()
            ).decode("utf-8")

            # =================================================
            # UPDATE PASSWORD
            # =================================================

            with conn.cursor() as cur:

                cur.execute(
                    """
                    UPDATE users
                    SET password_hash=%s,
                        must_change_pwd=0,
                        updated_at=NOW()
                    WHERE user_id=%s
                    """,
                    (
                        hashed_pwd,
                        self.user_id,
                    ),
                )

                # =============================================
                # IMPORTANT
                # Make sure a row was actually updated
                # =============================================
                if cur.rowcount != 1:

                    conn.rollback()

                    raise Exception(
                        "The password was not updated. "
                        "The user account could not be found."
                    )
            conn.commit()
            # =================================================
            # SUCCESS
            # =================================================

            if self.is_forgot_password:

                QMessageBox.information(
                    self,
                    "Password Reset",
                    "Your password has been reset successfully.\n\n"
                    "You can now log in using your new password.",
                )

            else:

                QMessageBox.information(
                    self,
                    "Password Changed",
                    "Your password has been changed successfully.",
                )

            self.accept()

        except Exception as e:

            # =================================================
            # ROLLBACK
            # =================================================

            if conn:

                try:
                    conn.rollback()
                except Exception:
                    pass

            QMessageBox.critical(
                self,
                "Password Update Failed",
                f"Unable to update your password.\n\n{e}",
            )

        finally:

            if conn:
                conn.close()

            self.submit_btn.setEnabled(True)

            self.submit_btn.setText(
                "🔑 Reset Password" if self.is_forgot_password else "🔒 Change Password"
            )

    # =========================================================
    # PASSWORD VALIDATION
    # =========================================================

    def validate_password(self, pwd):

        if len(pwd) < 8:
            return "Password must be at least 8 characters long."

        if not any(c.isdigit() for c in pwd):
            return "Password must contain at least one number."

        if not any(c.isupper() for c in pwd):
            return "Password must contain at least one uppercase letter."

        if not any(c.islower() for c in pwd):
            return "Password must contain at least one lowercase letter."

        return None
