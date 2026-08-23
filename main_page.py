from PyQt5 import sip
from PyQt5.QtWidgets import (
    QMainWindow,
    QMdiArea,
    QMdiSubWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QMessageBox,
    QSizePolicy,
    QLabel,
    QSpacerItem,
    QPushButton,
    QSizePolicy,
    QSizePolicy,
)
from PyQt5.QtCore import QSize, Qt, QTimer
from PyQt5.QtGui import QIcon

from ui.settings.settings_page import load_settings, apply_appearance_settings, AppearanceSettingsDialog  # type: ignore


from db_connection_b2k import get_connection, get_current_database, get_master_connection  # type: ignore


from services.member_service import MemberService


from ui.users.user_profile import UserProfileWindow
from ui.workers import ConnectionWorker, PermissionsWorker
from ui.loan_win import LoanWindow
from ui.member_win import MemberWindow
from ui.posting_win import PostingWindow
from ui.backup_win import BackupWindow
from ui.sacco import SaccoManager
from ui.user_win import UserWindow
from ui.reports_win import ReportsWindow

from ui.resources import resource_path, make_qicon

MEMBER_CACHE = None


def get_cached_members():  ### Use in all modules
    global MEMBER_CACHE

    if MEMBER_CACHE is None:
        conn = get_connection()
        try:
            MEMBER_CACHE = MemberService.get_members(conn)
        finally:
            conn.close()

    return MEMBER_CACHE


def __init__(self):
    super().__init__()
    # Apply persisted appearance settings immediately so UI builds with them
    try:
        apply_appearance_settings(load_settings())
    except Exception:
        # Do not block startup for appearance errors
        pass
        # Initialize window references as None
    self.member_subwindow = None


def close_parent_subwindow(self):
    """Close the MDI subwindow containing this widget."""
    parent = self.parent()
    while parent:
        if isinstance(parent, QMdiSubWindow):
            parent.close()
            return
        parent = parent.parent()
    # fallback — if not inside MDI, close self
    self.close()


class MainWindow(QMainWindow):
    def __init__(self, parent=None, current_user=None, db_config=None):
        super().__init__()

        self.ui_registry = {}
        self.current_user = current_user or {}
        self.db_config = db_config

        self.current_database = None
        self.sacco_manager = None
        self.setWindowTitle("SACCO System")
        self.resize(1700, 1000)

        self.mdi_area = QMdiArea()

        # --- Connectivity Monitor ---
        self.status_bar = self.statusBar()  # Create a status bar
        self.conn_status_label_bottom = QLabel("  Connection: Checking... ")
        self.status_bar.addPermanentWidget(self.conn_status_label_bottom)

        # Start the Connectivity Monitor
        self.conn_timer = QTimer(self)
        self.conn_timer.timeout.connect(self.check_connection_async)

        self.cache = {"permissions": None, "sacco": {}}
        self.setup_icon_row()

        QTimer.singleShot(
            0, lambda: self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        )

        QTimer.singleShot(100, self.start_connection_monitor)

    def set_logged_in_user(self, user):
        self.current_user = user

        group_id = user.get("group_id")
        if group_id:
            self.perm_worker = PermissionsWorker(group_id)
            self.perm_worker.result.connect(self.on_permissions_loaded)
            self.perm_worker.start()

    def start_connection_monitor(self):
        self.conn_timer.start(5000)
        self.check_connection_async()

    def check_connection_async(self):
        # prevent multiple workers stacking
        if hasattr(self, "conn_worker") and self.conn_worker.isRunning():
            return

        self.conn_worker = ConnectionWorker()
        self.conn_worker.result.connect(self.update_connection_status)
        self.conn_worker.start()

    def set_current_database(self, database_name):
        self.current_database = database_name

        # 🔥 Load sacco instantly (no worker)
        sacco_name = self.get_sacco_name(database_name)

        if not self.sacco_manager:
            self.sacco_manager = SaccoManager()

        if sacco_name:
            self.sacco_manager.load_sacco(sacco_name)

        # Update title immediately
        self.setWindowTitle(f"SACCO System - {sacco_name or 'Unknown'}")

    def get_sacco_name(self, database_name):
        # 🔥 1. Check cache first (instant)
        if database_name in self.cache["sacco"]:
            return self.cache["sacco"][database_name]

        # 🔥 2. Fetch once from DB
        try:
            conn = get_master_connection()
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT sacco_name FROM saccos WHERE database_name=%s",
                    (database_name,),
                )
                row = cursor.fetchone()
            conn.close()

            sacco_name = row["sacco_name"] if row else None

            # 🔥 3. Store in cache
            self.cache["sacco"][database_name] = sacco_name

            return sacco_name

        except Exception as e:
            print("Sacco load error:", e)
            return None

    def on_permissions_loaded(self, perms):
        self.current_user["permissions"] = perms
        self.apply_privileges()

    def set_dynamic_title(self):
        db_name = get_current_database()
        try:
            conn = get_master_connection()
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT sacco_name FROM saccos WHERE database_name=%s", (db_name,)
                )
                row = cursor.fetchone()
            conn.close()

            if row:
                self.setWindowTitle(f"SACCO System - {row['sacco_name']}")
            else:
                self.setWindowTitle("SACCO System - Unknown Database")

        except Exception as e:
            print(f"Title Load Error (Offline?): {e}")
            self.setWindowTitle("SACCO System (OFFLINE)")

    def apply_privileges(self):
        perms = self.current_user.get("permissions", {})

        for perm_name, data in perms.items():

            # 🔥 FIX: handle boolean / int permissions
            if isinstance(data, (bool, int)):
                allowed = int(data)
                ui_key = perm_name  # fallback (or map properly)
                perm_type = "button"
            else:
                ui_key = data.get("ui")
                allowed = data.get("allowed", 0)
                perm_type = data.get("type", "button")

            if not ui_key:
                continue

            ui_obj = self.ui_registry.get(ui_key)

            if not ui_obj:
                print(f"Missing UI element: {ui_key}")
                continue

            widget = ui_obj["widget"]

            if perm_type == "button":
                widget.setEnabled(allowed == 1)

            elif perm_type == "menu":
                widget.setVisible(allowed == 1)

    def setup_icon_row(self):
        # Create a container widget for the icon row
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
        icon_layout.setSpacing(15)  # small space between icons
        icon_layout.setAlignment(Qt.AlignLeft)  # align icons to the left
        icon_widget.setLayout(icon_layout)

        # Helper function to create icon + label widget
        def create_icon_with_label(
            icon_path, tooltip, caallback, label_text, attr_name=None
        ):
            container = QWidget()
            v_layout = QVBoxLayout()
            v_layout.setContentsMargins(0, 0, 0, 0)
            v_layout.setAlignment(Qt.AlignCenter)
            container.setLayout(v_layout)

            btn = QPushButton()
            btn.setIcon(make_qicon(icon_path))
            btn.setIconSize(QSize(48, 48))
            btn.setFixedSize(60, 60)
            btn.setToolTip(tooltip)
            btn.clicked.connect(caallback)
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

            # if attr_name:
            #     setattr(self, attr_name, btn)

            if attr_name:
                self.ui_registry[attr_name] = {"widget": btn, "type": "button"}

            label = QLabel(label_text)
            label.setAlignment(Qt.AlignCenter)

            v_layout.addWidget(btn, alignment=Qt.AlignCenter)
            v_layout.addWidget(label, alignment=Qt.AlignCenter)

            return container

        icon_buttons = [
            (
                "icons/mem.ico",
                "Open Member Window",
                self.open_member_window,
                "Member",
                "open_member",
            ),
            (
                "icons/loan.ico",
                "Open Loan Window",
                self.open_loan_window,
                "Loan",
                "open_loan",
            ),
            (
                "icons/contr.ico",
                "Open Posting Window",
                self.open_posting_window,
                "Posting",
                "open_postings",
            ),
            (
                "icons/repo.ico",
                "Open Reports Window",
                self.open_reports_window,
                "Reports",
                "open_reports",
            ),
            (
                "icons/SETT.ico",
                "Open SetUp",
                self.open_users_window,
                "SetUp",
                "open_users",
            ),
            (
                "icons/m2.ico",
                "Edit User Infor",
                self.open_my_profile,
                "User Infor!",
                None,
            ),
            (
                "icons/login.ico",
                "Detail Management",
                self.open_sacco_management,
                "Group Info",
                "open_sacco_manager",
            ),
            (
                "icons/seet.ico",
                "Appearance",
                self.open_appearance_settings,
                "Appearance",
                None,
            ),
            (
                "icons/noc6.ico",
                "BackUp",
                self.open_backup_window,
                "BackUp",
                "open_backup_window",
            ),
            ("icons/logout.ico", "Exit", self.confirm_exit, "Exit!", None),
        ]

        for icon_path, tooltip, callback, label_text, attr_name in icon_buttons:
            icon_layout.addWidget(
                create_icon_with_label(
                    icon_path, tooltip, callback, label_text, attr_name
                )
            )

        # 2. Add a Spacer to push everything else to the right
        spacer = QSpacerItem(40, 8, QSizePolicy.Expanding, QSizePolicy.Minimum)
        icon_layout.addSpacerItem(spacer)

        # 3. Create the Connection Label
        self.conn_status_label = QLabel("● Checking...")
        self.conn_status_label.setFixedWidth(
            100
        )  # Fixed width prevents the UI from "jumping"
        self.conn_status_label.setFixedHeight(22)
        self.conn_status_label.setAlignment(Qt.AlignCenter)
        self.conn_status_label.setStyleSheet("""
            font-weight: bold; 
            color: #666666; 
            background-color: #e0e0e0; 
            border-radius: 10px; 
            padding: 0px;
            font-size: 10px;
        """)
        icon_layout.addWidget(self.conn_status_label)

        # Now, set up the main layout
        main_layout = QVBoxLayout()
        container_widget = QWidget()
        container_widget.setLayout(main_layout)

        # Add the icon row at the top
        main_layout.addWidget(icon_widget)

        # Add your mdi_area below (assuming it's already defined)
        main_layout.addWidget(self.mdi_area)
        main_layout.setContentsMargins(3, 3, 3, 3)
        main_layout.setSpacing(6)
        main_layout.setAlignment(Qt.AlignLeft)  # align content to the left

        # Set the container as the central widget
        self.setCentralWidget(container_widget)

    def update_connection_status(self, online):

        if hasattr(self, "conn_status_label"):
            if online:
                self.conn_status_label.setText("● Connected")
                self.conn_status_label.setStyleSheet(
                    "color: white; background-color: #27AE60; border-radius: 10px; padding: 5px;"
                )
            else:
                self.conn_status_label.setText("● Disconnected")
                self.conn_status_label.setStyleSheet(
                    "color: white; background-color: #C0392B; border-radius: 10px; padding: 5px;"
                )

        if hasattr(self, "conn_status_label_bottom"):
            if online:
                self.conn_status_label_bottom.setText("  Connected  ")
                self.conn_status_label_bottom.setStyleSheet(
                    "color: green; font-weight: bold;"
                )
            else:
                self.conn_status_label_bottom.setText(
                    "  Disconnected (Check Internet)  "
                )
                self.conn_status_label_bottom.setStyleSheet(
                    "color: red; font-weight: bold;"
                )

    def closeEvent(self, event):
        if getattr(self, "has_unsaved_changes", False):
            reply = QMessageBox.question(
                self,
                "Unsaved Changes",
                "You have unsaved changes. Do you really want to exit?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply == QMessageBox.No:
                event.ignore()
                return
        # optional logout cleanup
        if self.current_user:
            print(f"User {self.current_user['username']} logged out safely.")
        super().closeEvent(event)

    def _open_subwindow(self, ref_name, widget_class, title, size=(900, 700), **kwargs):
        """
        Generic helper to open or refocus a subwindow inside the MDI area.
        Automatically injects parent + current_user.
        """

        # Always inject shared context
        kwargs.setdefault("parent", self)
        kwargs.setdefault("current_user", getattr(self, "current_user", None))
        kwargs.pop("load_immediately", None)
        sub_ref = getattr(self, ref_name, None)

        # Clear closed references
        if sub_ref and not sub_ref.isVisible():
            setattr(self, ref_name, None)
            sub_ref = None

        if sub_ref is None:

            # Create widget (SIMPLE AND SAFE)
            widget = widget_class(**kwargs)
            # widget = widget_class(load_immediately=False)

            sub = QMdiSubWindow()
            sub.setWidget(widget)
            sub.setWindowTitle(title)
            sub.resize(*size)

            sub.setWindowFlags(
                Qt.Window
                | Qt.CustomizeWindowHint
                | Qt.WindowTitleHint
                | Qt.WindowCloseButtonHint
            )

            self.mdi_area.addSubWindow(sub)
            sub.show()

            # Center inside MDI
            mdi_size = self.mdi_area.viewport().size()
            sw, sh = sub.size().width(), sub.size().height()
            x = max(0, (mdi_size.width() - sw) // 2)
            y = max(0, (mdi_size.height() - sh) // 2)
            sub.move(x, y)

            setattr(self, ref_name, sub)

            def on_close(event):
                setattr(self, ref_name, None)
                event.accept()

            sub.closeEvent = on_close

        else:
            self.mdi_area.setActiveSubWindow(sub_ref)
            sub_ref.widget().raise_()
            sub_ref.widget().activateWindow()

    def open_window_with_permission(
        self, perm_name, ref_name, widget_class, title, size=(900, 700), **kwargs
    ):
        user_perms = self.current_user.get("permissions", {})

        # DEBUG PRINTS - Check your console output when clicking a button!
        print(f"Checking permission: '{perm_name}'")
        print(f"Loaded permissions keys: {list(user_perms.keys())}")
        print(f"Permission value for '{perm_name}':", user_perms.get(perm_name))

        # Evaluate permission (handles True, 1, or string "1")
        is_allowed = bool(user_perms.get(perm_name))

        if not is_allowed:
            QMessageBox.warning(
                self,
                "Access Denied",
                f"You don't have permission to access '{title}'.\nRequired: {perm_name}",
            )
            return

        self._open_subwindow(ref_name, widget_class, title, size, **kwargs)

    def open_member_window(self):
        QTimer.singleShot(
            0,
            lambda: self.open_window_with_permission(
                "open_member",
                "member_subwindow",
                MemberWindow,
                "Member Management",
                (900, 370),
            ),
        )

    def open_loan_window(self):

        QTimer.singleShot(
            0,
            lambda: self.open_window_with_permission(
                "open_loan",
                "loan_subwindow",
                LoanWindow,
                "Loan Management",
                (900, 600),
            ),
        )

    def open_posting_window(self):
        QTimer.singleShot(
            0,
            lambda: self.open_window_with_permission(
                "open_postings",
                "posting_subwindow",
                PostingWindow,
                "Monthly Posting Management",
                (900, 600),
            ),
        )

    def open_reports_window(self):
        QTimer.singleShot(
            0,
            lambda: self._open_subwindow(
                ref_name="reports_subwindow",
                widget_class=lambda *args, **kwargs: ReportsWindow(main_window=self),
                title="Financial Reports",
                size=(1200, 600),
            ),
        )

    def open_users_window(self):
        QTimer.singleShot(
            0,
            lambda: self.open_window_with_permission(
                "open_users",
                "users_subwindow",
                lambda *args, **kwargs: UserWindow(
                    main_window=self, current_user=self.current_user
                ),
                "Configurations",
                (900, 600),
            ),
        )

    def open_sacco_management(self):
        # Check permission first
        if not self.current_user["permissions"].get("open_sacco_manager"):
            QMessageBox.warning(self, "Access Denied", "You don't have permission.")
            return

        # Ensure a SACCO is loaded
        if not self.sacco_manager.current_sacco:
            # Try to load the current database SACCO
            db_name = get_current_database()
            self.get_sacco_name(db_name)
            if not self.sacco_manager.current_sacco:
                QMessageBox.warning(
                    self, "Warning", "No SACCO loaded for this database."
                )
                return

        # Create a new instance of SaccoManager for the window
        def manager_widget_factory(*args, **kwargs):
            mgr = SaccoManager(current_user=self.current_user)
            mgr.load_sacco(self.sacco_manager.current_sacco["name"])
            return mgr

        QTimer.singleShot(
            0,
            lambda: self.open_window_with_permission(
                "open_sacco_manager",
                "detail_subwindow",
                manager_widget_factory,
                "Group infor Mgnt",
                size=(650, 480),
            ),
        )

    def open_my_profile(self):
        # Open the "My Profile" window for the current user only
        QTimer.singleShot(
            0,
            lambda: self.open_window_with_permission(
                "open_user_profile",  # permission name
                "user_profile_subwindow",  # reference name for MDI
                UserProfileWindow,  # the window class
                "My Profile",
                size=(600, 400),
                # user=self.current_user  # ✅ pass the current_user dict
            ),
        )

    def open_appearance_settings(self):
        """Open the appearance settings dialog."""
        # parent must be a QWidget (MainWindow)
        self.apprearance_window = AppearanceSettingsDialog(self)
        self.apprearance_window.show()

    def open_backup_window(self):
        self.backup_window = BackupWindow(self, db_config=self.db_config)
        self.backup_window.show()

    def confirm_exit(self):
        msg = QMessageBox(self)
        msg.setWindowTitle("Exit")
        msg.setText("Are you sure you want to exit the application?")
        msg.setIcon(QMessageBox.Warning)

        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg.setDefaultButton(QMessageBox.No)

        result = msg.exec_()

        if result == QMessageBox.Yes:
            self.close()


MASTER_TABLES = {"saccos"}
