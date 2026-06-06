#Main_b2k.py
import sys, os, traceback, configparser
from sacco_selection import SaccoSelectionDialog

try:
    from PyQt5.QtWidgets import QApplication,QSplashScreen
    from PyQt5.QtGui import QFont
    from PyQt5.QtCore import Qt, QTimer
except Exception:
    print("Failed importing PyQt5:", file=sys.stderr)
    traceback.print_exc()
    sys.exit(2)

try:
    import init_b2k
    MainWindow = getattr(init_b2k, "MainWindow", None)
    LoginWindow = getattr(init_b2k, "LoginWindow", None)
    print("Imported init_b2k OK. MainWindow found:", MainWindow is not None, "LoginWindow found:", LoginWindow is not None)
except Exception:
    print("Failed importing init_b2k:", file=sys.stderr)
    traceback.print_exc()
    sys.exit(3)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 12))
    from init_b2k import  MainWindow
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

    db_config = {
        **base_config,
        "database": selected_db   # 🔥 inject selected DB
    }

    main_win = MainWindow(
        current_user=user,
        db_config=db_config
    )

    main_win.show()
    main_win.set_current_database(selected_db)

    sys.exit(app.exec_())


def load_base_db_config():
    config = configparser.ConfigParser()
    config.read("db_config.ini")

    return {
        "host": config.get("mysql", "host"),
        "user": config.get("mysql", "user"),
        "password": config.get("mysql", "password"),
        "port": config.get("mysql", "port")
    }


if __name__ == "__main__":
    main()

