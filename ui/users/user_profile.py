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

from PyQt5.QtCore import QThread, pyqtSignal, QTimer

from services.user_service import UserService

# =========================================================
# LOAD USER WORKER
# =========================================================


class LoadUserWorker(QThread):

    data_loaded = pyqtSignal(dict)
    load_error = pyqtSignal(str)

    def __init__(self, user_id):
        super().__init__()

        self.user_id = user_id

    def run(self):

        try:

            user = UserService.get_user_profile(self.user_id)

            if not user:
                raise ValueError("User profile was not found.")

            self.data_loaded.emit(user)

        except Exception as e:

            self.load_error.emit(str(e))


# =========================================================
# USER PROFILE WINDOW
# =========================================================


class UserProfileWindow(QMainWindow):
    """
    Window for the currently logged-in user.

    Responsibilities:
        - Display user profile
        - Update full name and email
        - Change password

    Database access is handled completely by UserService.
    """

    def __init__(self, parent=None, current_user=None):

        super().__init__(parent)

        self.current_user = current_user or {}

        self.user_id = self.current_user.get("user_id")

        if not self.user_id:
            raise ValueError("Current user ID was not provided.")

        self.setWindowTitle("User Profile")

        self.setFixedSize(450, 350)

        self.setup_ui()

        QTimer.singleShot(0, self.start_loading_user_info)

    # =====================================================
    # UI
    # =====================================================

    def setup_ui(self):

        central = QWidget()

        self.setCentralWidget(central)

        main_layout = QVBoxLayout(central)

        # =================================================
        # TOOLBAR
        # =================================================

        toolbar_layout = QHBoxLayout()

        self.edit_info_btn = QPushButton("📝 Edit Info")

        self.change_pwd_btn = QPushButton("🔑 Change Password")

        toolbar_layout.addWidget(self.edit_info_btn)

        toolbar_layout.addWidget(self.change_pwd_btn)

        toolbar_layout.addStretch()

        main_layout.addLayout(toolbar_layout)

        # =================================================
        # STACK
        # =================================================

        self.stack = QStackedWidget()

        main_layout.addWidget(self.stack)

        # =================================================
        # PAGE 1 - PROFILE
        # =================================================

        self.page_edit = QWidget()

        form_layout = QFormLayout()

        self.username_label = QLabel(self.current_user.get("username", ""))

        self.name_input = QLineEdit()

        self.email_input = QLineEdit()

        form_layout.addRow("Username:", self.username_label)

        form_layout.addRow("Full Name:", self.name_input)

        form_layout.addRow("Email:", self.email_input)

        self.save_info_btn = QPushButton("💾 Save Info")

        form_layout.addRow(self.save_info_btn)

        self.page_edit.setLayout(form_layout)

        self.stack.addWidget(self.page_edit)

        # =================================================
        # PAGE 2 - PASSWORD
        # =================================================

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

        # =================================================
        # SIGNALS
        # =================================================

        self.edit_info_btn.clicked.connect(
            lambda: self.stack.setCurrentWidget(self.page_edit)
        )

        self.change_pwd_btn.clicked.connect(
            lambda: self.stack.setCurrentWidget(self.page_pwd)
        )

        self.save_info_btn.clicked.connect(self.save_user_info)

        self.save_pwd_btn.clicked.connect(self.change_password)

    # =====================================================
    # LOAD USER
    # =====================================================

    def start_loading_user_info(self):

        self.setEnabled(False)

        self.worker = LoadUserWorker(self.user_id)

        self.worker.data_loaded.connect(self.on_user_data_loaded)

        self.worker.load_error.connect(self.on_user_load_error)

        self.worker.start()

    # =====================================================
    # USER LOADED
    # =====================================================

    def on_user_data_loaded(self, user):

        self.name_input.setText(user.get("full_name", "") or "")

        self.email_input.setText(user.get("email", "") or "")

        # Keep current user information synchronized
        self.current_user.update(user)

        self.setEnabled(True)

    # =====================================================
    # LOAD ERROR
    # =====================================================

    def on_user_load_error(self, error):

        self.setEnabled(True)

        QMessageBox.critical(
            self, "Profile Error", f"Failed to load user profile:\n\n{error}"
        )

    # =====================================================
    # SAVE USER INFORMATION
    # =====================================================

    def save_user_info(self):

        name = self.name_input.text().strip()

        email = self.email_input.text().strip()

        if not name:

            QMessageBox.warning(self, "Input Error", "Full name is required.")

            return

        if not email:

            QMessageBox.warning(self, "Input Error", "Email is required.")

            return

        try:

            UserService.update_user_profile(
                user_id=self.user_id, full_name=name, email=email
            )

            # Update local session information
            self.current_user["full_name"] = name

            self.current_user["name"] = name

            self.current_user["email"] = email

            QMessageBox.information(
                self, "Success", "Your information was updated successfully."
            )

        except Exception as e:

            QMessageBox.critical(
                self, "Update Error", f"Failed to update information:\n\n{e}"
            )

    # =====================================================
    # CHANGE PASSWORD
    # =====================================================

    def change_password(self):

        current = self.current_pwd_input.text().strip()

        new_pwd = self.new_pwd_input.text().strip()

        confirm = self.confirm_pwd_input.text().strip()

        # -------------------------------------------------
        # Required fields
        # -------------------------------------------------

        if not current:

            QMessageBox.warning(self, "Input Error", "Current password is required.")

            return

        if not new_pwd:

            QMessageBox.warning(self, "Input Error", "New password is required.")

            return

        if not confirm:

            QMessageBox.warning(
                self, "Input Error", "Please confirm your new password."
            )

            return

        # -------------------------------------------------
        # Password match
        # -------------------------------------------------

        if new_pwd != confirm:

            QMessageBox.warning(
                self, "Password Mismatch", "New passwords do not match."
            )

            return

        # -------------------------------------------------
        # Password validation
        # -------------------------------------------------

        if len(new_pwd) < 8:

            QMessageBox.warning(
                self, "Invalid Password", "Password must be at least 8 characters."
            )

            return

        if not any(char.isdigit() for char in new_pwd):

            QMessageBox.warning(
                self, "Invalid Password", "Password must contain at least one number."
            )

            return

        try:

            UserService.change_password(
                user_id=self.user_id, current_password=current, new_password=new_pwd
            )

            QMessageBox.information(self, "Success", "Password updated successfully.")

            self.current_pwd_input.clear()
            self.new_pwd_input.clear()
            self.confirm_pwd_input.clear()

        except Exception as e:

            QMessageBox.warning(self, "Password Error", str(e))
