# Main_b2k.py
import sys, os, traceback, configparser
from sacco_selection import SaccoSelectionDialog
from db_connection_b2k import set_current_database, load_base_db_config
from collections import defaultdict

try:
    from PyQt5.QtWidgets import QApplication, QSplashScreen
    from PyQt5.QtGui import QFont
    from PyQt5.QtCore import Qt, QTimer
except Exception:
    print("Failed importing PyQt5:", file=sys.stderr)
    traceback.print_exc()
    sys.exit(2)

try:
    import main_page

    MainWindow = getattr(main_page, "MainWindow", None)
    LoginWindow = getattr(main_page, "LoginWindow", None)
    print(
        "Imported exce_file OK. MainWindow found:",
        MainWindow is not None,
        "LoginWindow found:",
        LoginWindow is not None,
    )
except Exception:
    print("Failed importing exce_file:", file=sys.stderr)
    traceback.print_exc()
    sys.exit(3)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 12))
    from main_page import MainWindow
    from login_window import LoginWindow

    # ---------------- LOGIN FIRST ----------------
    login = LoginWindow()

    if login.exec_() != login.Accepted:
        sys.exit(0)

    user = login.logged_in_user

    # ---------------- SACCO SELECTION (USER FILTERED) ----------------
    from sacco_selection import SaccoSelectionDialog

    sacco_dialog = SaccoSelectionDialog(user=user)

    if sacco_dialog.exec_() != sacco_dialog.Accepted:
        sys.exit(0)

    selected_db = sacco_dialog.selected_db

    # ---------------- MAIN WINDOW ----------------
    base_config = load_base_db_config()

    db_config = {**base_config, "database": selected_db}  # 🔥 inject selected DB

    main_win = MainWindow(current_user=user, db_config=db_config)

    main_win.show()
    main_win.set_current_database(selected_db)

    sys.exit(app.exec_())


"""
def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 12))

    from main_page import MainWindow

    # ---------------- DEV BYPASS CONFIGURATION ----------------
    # 1. Set mock DevUser (Include group_id/permissions if needed)
    # Direct mapping of your database permission names
    dev_permissions = {
        "open_banks": True,
        "open_loan": True,
        "open_member": True,
        "open_user_profile": True,
        "open_reports": True,
        "open_ledgers": True,
        "open_postings": True,
        "open_sacco_manager": True,
        "open_companies": True,
        "open_loan_types": True,
        "open_user_config": True,
        "open_users": True,
        "open_backup": True,
        "reverse_loan": True,
    }

    dev_user = {
        "user_id": 1,
        "username": "DevUser",
        "group_id": 1,
        "group_name": "Admin",
        "permissions": dev_permissions,
    }

    # 2. Target Database Name
    selected_db = "divine"

    # 3. CRITICAL: Register database in global connection state
    set_current_database(selected_db)
    # ---------------------------------------------------------

    # ---------------- MAIN WINDOW SETUP ----------------
    # Load base configuration and inject selected database
    base_config = load_base_db_config()
    db_config = {**base_config, "database": selected_db}

    # Instantiate MainWindow with dev user and db_config
    main_win = MainWindow(current_user=dev_user, db_config=db_config)

    # Show and set database context on window instance
    main_win.show()
    if hasattr(main_win, "set_current_database"):
        main_win.set_current_database(selected_db)

    sys.exit(app.exec_())

"""


def load_base_db_config():
    config = configparser.ConfigParser()
    config.read("db_config.ini")

    return {
        "host": config.get("mysql", "host"),
        "user": config.get("mysql", "user"),
        "password": config.get("mysql", "password"),
        "port": config.get("mysql", "port"),
    }


if __name__ == "__main__":
    main()
