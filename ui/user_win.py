from PyQt5 import sip
from PyQt5.QtWidgets import (
    QMainWindow,
    QMdiSubWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QMessageBox,
    QStackedWidget,
    QLabel,
    QPushButton,
)
from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QIcon
from ui.resources import resource_path, make_qicon
from ui.ledger.companies_page import CompaniesWindow
from ui.loans.loan_interests import InterestWindow
from ui.users.users_page import UserManagementWindow
from ui.ledger.ledger_page import LedgerManagerWidget
from ui.ledger.banks_page import BankManagement


def exit_window(self):
    # Close the parent QMdiSubWindow
    mdi_subwindow = self.parentWidget()  # This is the QMdiSubWindow
    if mdi_subwindow:
        mdi_subwindow.close()


class UserWindow(QMainWindow):
    def __init__(self, parent=None, main_window=None, current_user=None):
        super().__init__(parent)
        if main_window is None:
            raise ValueError("UserWindow must receive MainWindow reference")
        self.ui_registry = {}
        self.main_window = main_window
        self.current_user = current_user
        self.setWindowTitle("Configurations")
        # self.resize(900, 750)

        self.company_subwindow = None
        self.interest_subwindow = None
        self.bank_subwindow = None

        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        # Step 1: Create the main content widget (forms, tables, tabs)
        self.main_content_widget = QWidget()
        # self.build_ui(self.main_content_widget)  # pass it to build_ui to fill

        self.setup_icon_row()  # <-- Create toolbar here

    def setup_icon_row(self):
        # Container widget for the icon row
        icon_widget = QWidget()
        icon_layout = QHBoxLayout()
        icon_widget.setStyleSheet("""
        QWidget {
            background-color: #f2f2f2;
            border-bottom: 1px solid #cccccc;
        }
        """)
        icon_layout.setSpacing(25)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.setSpacing(10)  # space between icons
        icon_layout.setAlignment(Qt.AlignLeft)
        icon_widget.setLayout(icon_layout)
        self.stacked = QStackedWidget()
        # self.mdi_area = QMdiArea()

        # Helper function to create icon + label
        def create_icon_with_label(
            icon_path, tooltip, callback, label_text, perm_key=None
        ):
            container = QWidget()
            v_layout = QVBoxLayout()
            v_layout.setContentsMargins(0, 0, 0, 0)
            v_layout.setAlignment(Qt.AlignCenter)
            container.setLayout(v_layout)

            btn = QPushButton()

            btn.setIcon(make_qicon(icon_path))
            btn.setIconSize(QSize(30, 30))
            btn.setFixedSize(52, 52)
            btn.setToolTip(tooltip)
            btn.clicked.connect(callback)

            btn.permission_key = perm_key

            btn.setStyleSheet("""
            QPushButton {
                border: none;
                padding: 4px;
            }
            QPushButton:hover {
                background-color: #F433FF;
                border-radius: 6px;
            }
            """)
            label = QLabel(label_text)
            label.setAlignment(Qt.AlignCenter)

            v_layout.addWidget(btn, alignment=Qt.AlignCenter)
            v_layout.addWidget(label, alignment=Qt.AlignCenter)
            return container

        # Add your icons here
        user_widget = create_icon_with_label(
            resource_path("icons/sacc.ico"),
            "Open_banks",
            self.open_bank_widget,
            "Banks",
            "open_banks",
        )
        rate_widget = create_icon_with_label(
            resource_path("icons/tax.ico"),
            "Loan Types",
            self.open_interest_widget,
            "Loan Types",
            "open_loan_types",
        )

        comp_widget = create_icon_with_label(
            resource_path("icons/bank.ico"),
            "Companies",
            self.open_company_widget,
            "Companies",
            "open_companies",
        )

        ledgers_widget = create_icon_with_label(
            resource_path("icons/seet.ico"),
            "Ledgers",
            self.open_ledger_window,
            "Ledgers",
            "open_ledgers",
        )

        # loan_btn.setMenu(loan_menu)
        # loan_btn.setPopupMode(QPushButton.MenuButtonPopup)  # allow normal click + menu arrow
        compfig_widget = create_icon_with_label(
            resource_path("icons/login.ico"),
            "Open_config",
            self.open_users_widget,
            "User Config",
            "open_user_config",
        )

        exit_widget = create_icon_with_label(
            resource_path("icons/noc2.ico"), "Exit", lambda: exit_window(self), "Exit"
        )

        for w in [
            user_widget,
            rate_widget,
            comp_widget,
            ledgers_widget,
            compfig_widget,
            exit_widget,
        ]:
            icon_layout.addWidget(w)

        # Set up the main layout: icon row + existing UI
        main_layout = QVBoxLayout()
        container_widget = QWidget()
        container_widget.setLayout(main_layout)

        # Icon row at the top
        main_layout.addWidget(icon_widget)

        main_layout.addWidget(self.stacked)

        main_layout.setContentsMargins(5, 5, 5, 5)
        main_layout.setSpacing(5)
        self.setCentralWidget(container_widget)

    def open_widget_with_permission(self, perm_name, widget_attr, widget_class):
        if not self.main_window or not getattr(self.main_window, "current_user", None):
            QMessageBox.critical(self, "Error", "User session not available.")
            return

        perms = getattr(self.main_window, "current_user", {}).get("permissions", {})
        data = perms.get(perm_name)

        allowed = 0
        if isinstance(data, (bool, int)):
            allowed = int(data)
        elif data:
            allowed = data.get("allowed", 0)

        if allowed != 1:
            QMessageBox.warning(self, "Access Denied", "You don't have permission.")
            return

        # create widget only if not exists
        if not hasattr(self, widget_attr):
            widget = widget_class()  # <-- FIX HERE (now pass class only)
            setattr(self, widget_attr, widget)
            self.stacked.addWidget(widget)

        self.stacked.setCurrentWidget(getattr(self, widget_attr))

    def apply_privileges(self):
        perms = self.current_user.get("permissions", {})

        for i in range(self.layout().count()):
            widget = self.layout().itemAt(i).widget()
            if not widget:
                continue

            for btn in widget.findChildren(QPushButton):
                key = getattr(btn, "permission_key", None)

                if not key:
                    continue

                data = perms.get(key)

                allowed = 0
                if isinstance(data, (bool, int)):
                    allowed = int(data)
                elif data:
                    allowed = data.get("allowed", 0)

                btn.setEnabled(allowed == 1)

    def open_company_widget(self):
        self.open_widget_with_permission(
            "open_companies", "company_widget", CompaniesWindow
        )

    def open_interest_widget(self):
        self.open_widget_with_permission(
            "open_loan_types", "interest_widget", InterestWindow
        )

    def open_bank_widget(self):
        self.open_widget_with_permission("open_banks", "bank_widget", BankManagement)

    def open_users_widget(self):

        if not self.main_window:
            QMessageBox.critical(self, "Error", "Session not available.")
            return

        perms = self.main_window.current_user.get("permissions", {})

        data = perms.get("open_user_config")

        allowed = 0
        if isinstance(data, (bool, int)):
            allowed = int(data)
        elif data:
            allowed = data.get("allowed", 0)

        if allowed != 1:
            QMessageBox.warning(self, "Access Denied", "You don't have permission.")
            return

        """Open the User Management window as an MDI subwindow inside the main window."""
        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        if mdi_area is None:
            QMessageBox.warning(
                self, "MDI Not Found", "Main window does not have an MDI area."
            )
            return

        # If it's already open, bring it to front
        if (
            hasattr(main_window, "user_management_subwindow")
            and main_window.user_management_subwindow
        ):
            if main_window.user_management_subwindow.isVisible():
                mdi_area.setActiveSubWindow(main_window.user_management_subwindow)
                main_window.user_management_subwindow.widget().raise_()
                main_window.user_management_subwindow.widget().activateWindow()
                return
            else:
                main_window.user_management_subwindow = None

        # Import your widget
        # from models.users import UserManagementWindow
        user_widget = UserManagementWindow(user=self.current_user, parent=self)

        # Create and configure subwindow
        sub = QMdiSubWindow()
        sub.setWidget(user_widget)
        sub.setWindowTitle("User Management")
        sub.resize(1000, 700)
        mdi_area.addSubWindow(sub)
        sub.show()

        # Keep reference in main window
        main_window.user_management_subwindow = sub

        # Reset reference when closed
        def on_close(event):
            main_window.user_management_subwindow = None
            event.accept()

        sub.closeEvent = on_close

    def open_ledger_window(self):

        if not self.main_window:
            QMessageBox.critical(self, "Error", "Session not available.")
            return

        perms = self.main_window.current_user.get("permissions", {})

        data = perms.get("open_ledgers")

        allowed = 0
        if isinstance(data, (bool, int)):
            allowed = int(data)
        elif data:
            allowed = data.get("allowed", 0)

        if allowed != 1:
            QMessageBox.warning(self, "Access Denied", "You don't have permission.")
            return

        """Open the Ledger Management window inside the MDI area, or as standalone if no MDI."""
        # --- Step 1: Find MDI area if it exists ---
        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        # --- Step 2: Check if already open ---
        if (
            hasattr(main_window, "ledger_subwindow")
            and main_window.ledger_subwindow is not None
        ):
            if mdi_area:
                mdi_area.setActiveSubWindow(main_window.ledger_subwindow)
            return

        # --- Step 3: Create LedgerManagerWidget ---
        ledger_window = LedgerManagerWidget(parent=main_window)

        if mdi_area:
            # --- Create MDI subwindow ---
            sub = QMdiSubWindow()
            sub.setWidget(ledger_window)
            sub.setWindowTitle("Ledger Management")
            sub.setFixedSize(950, 550)
            mdi_area.addSubWindow(sub)
            main_window.ledger_subwindow = sub

            # --- Cleanup on close ---
            def on_close(event):
                main_window.ledger_subwindow = None
                event.accept()

            sub.closeEvent = on_close
            sub.show()
        else:
            # --- Fallback: No MDI area found ---
            ledger_window.setWindowTitle("Ledger Management")
            ledger_window.setFixedSize(850, 550)
            ledger_window.show()
