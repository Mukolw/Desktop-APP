import sys, os, traceback, itertools, re, calendar, datetime, decimal, pymysql,pandas as pd, subprocess, configparser
from PyQt5 import sip
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QToolBar, QGroupBox, QHeaderView, QAction, QMdiArea, QMdiSubWindow, QWidget, QFileDialog,
    QVBoxLayout, QTableWidget, QTableWidgetItem, QHBoxLayout, QMessageBox,QStackedWidget,QSizePolicy,
    QLineEdit, QLabel, QSpacerItem, QTabWidget,QFileDialog,QCompleter, QCheckBox, QMenu, QToolButton, QPushButton, QSizePolicy,
   QTextEdit,QFormLayout,QComboBox,  QScrollArea, QGridLayout,QDateEdit,QDialog,QSizePolicy,QStyle
)
from PyQt5.QtCore import QDate,  QSize, Qt, QTimer , QThread, pyqtSignal, QObject
from PyQt5.QtGui import QIcon,QFont, QColor
from decimal import Decimal
from datetime import datetime
from openpyxl import Workbook
from dateutil.relativedelta import relativedelta
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors

from login_window import LoginWindow

from models.settings_b2k import (load_settings, apply_appearance_settings, AppearanceSettingsDialog) # type: ignore




from db_connection_b2k import get_connection, get_current_database , get_master_connection # type: ignore

from models.Monthly_postings import (PostTransactionDialog, PostJournalWindow,  get_company_payroll_for_member, get_all_pending_loans, collect_detailed_data, collect_summary_data , get_member_info ,load_ledgers,
            ViewMonthlyPostingWidget, LedgerManagerWidget, JournalManagerWindow,   determine_postings_fast, save_selected_postings, AddLedgerWidget, load_monthly_postings
)
from models.member import (
     get_member_by_sno,  get_all_member_list, get_member_status_and_shares, 
      RegisterNewMemberDialog, ViewMembersDialog ,ImportMembersDialog
    
)
from models.loans_b2k import (get_members  ,get_member_contributions, get_member_totals,ViewMemberLoansWindow,massLoanDialog, AddMemberLoanDialog,LoanImportWidget)



from models.users import ( UserManagementWindow, UserProfileWindow, BankManagement,CompaniesWindow, InterestWindow)

from models.settings_b2k import(open_appearance_settings ) # type: ignore
from models.statements_b2k import (SummaryStatementWidget, MemberListings, CashbookReport, ProfitLossWindow,
                                   StatementWidget,  Ledgers, TrialBalanceWindow, BalanceSheetWindow, saccoName
                                   )
MEMBER_CACHE = None

DATEEDIT_CALENDAR_STYLE = """
QDateEdit {
    background-color: white;border: 1px solid #ccc; padding: 4px;
}

QCalendarWidget QWidget {
    alternate-background-color: #e6f2ff;
}

QCalendarWidget QToolButton {
    background-color: #0078d7;
    color: white; border: none; margin: 2px; padding: 5px;
}

QCalendarWidget QMenu {
    background-color: #0078d7;color: white;
}

QCalendarWidget QSpinBox {
    background-color: #0078d7;color: white; border: none;
}

QCalendarWidget QAbstractItemView {
    selection-background-color: #3399ff; selection-color: white;
}
"""

'''def refresh_ui(window: QMainWindow):
    """
    Refresh the given QMainWindow by deleting its current central widget
    and calling setup_ui() to rebuild the UI.
    """
    if not isinstance(window, QMainWindow):
        # Safety check
        print("refresh_ui called with non-QMainWindow object")
        return

    old_widget = window.centralWidget()
    if old_widget:
        # Delete child widgets first
        for child in old_widget.children():
            child.deleteLater()
        # Delete the old central widget
        old_widget.deleteLater()

    # Rebuild the UI
    window.setup_ui()'''
def refresh_members(self):
    global MEMBER_CACHE
    MEMBER_CACHE = None  # clear cache

    self.member_select.clear()
    self.member_select.addItem("Refreshing...")
    self.member_select.setEnabled(False)

    self.load_members()

def resource_path(relative_path):
    """Get absolute path to a resource.

    Works in development, when bundled by PyInstaller (sys._MEIPASS),
    and when the app is installed (use the executable directory).
    """
    # PyInstaller creates a temp _MEIPASS folder
    if hasattr(sys, '_MEIPASS'):
        base_path = sys._MEIPASS
    elif getattr(sys, 'frozen', False):
        # When frozen (e.g. bundled and installed), resources live next to the exe
        base_path = os.path.dirname(sys.executable)
    else:
        # Running from source — locate resources relative to this file
        base_path = os.path.dirname(os.path.abspath(__file__))

    return os.path.join(base_path, relative_path)


def make_qicon(icon):
    """Return a QIcon handling either a QIcon instance or a relative path string.

    If a string is provided, resolve it via resource_path so installed
    bundles find the file next to the executable.
    """
    try:
        if isinstance(icon, QIcon):
            return icon
    except Exception:
        pass

    if isinstance(icon, str):
        return QIcon(resource_path(icon))

    # Fallback — let QIcon try to coerce the value
    return QIcon(icon)

def load_all_members(conn):
    """
    Returns:
        dict: {name: (company, payroll_no)}
    """
    
    member_map = {}

    with conn.cursor() as cursor:
        cursor.execute("""
            SELECT sno, name, company_name, payroll
            FROM memberinfo        """)

        for row in cursor.fetchall():
            member_map[row["sno"]] = (
                row["name"],
                row["company_name"],
                row["payroll"]
            )

    return member_map

def get_cached_members():### Use in all modules
    global MEMBER_CACHE

    if MEMBER_CACHE is None:
        conn = get_connection()
        try:
            MEMBER_CACHE = load_all_members(conn)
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

def exit_window(self):
    # Close the parent QMdiSubWindow
    mdi_subwindow = self.parentWidget()  # This is the QMdiSubWindow
    if mdi_subwindow:
        mdi_subwindow.close()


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
class MemberWorker(QThread):
    finished = pyqtSignal(dict)

    def run(self):
        conn = get_connection()
        try:
            data = load_all_members(conn)
            self.finished.emit(data)
        finally:
            conn.close()


class LedgerWorker(QThread):
    finished = pyqtSignal(list)

    def run(self):
        conn = get_connection()
        try:
            with conn.cursor() as c:
                c.execute("SELECT ledger_name FROM ledgers WHERE category='Bank'")
                data = [r["ledger_name"] for r in c.fetchall()]
            self.finished.emit(data)
        finally:
            conn.close()


class MemberProfileWorker(QThread):
    finished = pyqtSignal(dict)

    def __init__(self, sno):
        super().__init__()
        self.sno = sno

    def run(self):
        conn = get_connection()
        try:
            data = get_member_status_and_shares(self.sno)
            self.finished.emit(data or {})
        except Exception:
            self.finished.emit({})
        finally:
            conn.close()


class MemberLoanWorker(QThread):
    finished = pyqtSignal(dict)

    def run(self):
        conn = get_connection()
        try:
            data = {
                "members": load_all_members(conn),
                "loans": get_all_pending_loans(conn)
            }
            self.finished.emit(data)
        finally:
            conn.close()

class Worker(QThread):
    result = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self):
        super().__init__()

class ConnectionWorker(QThread):
    result = pyqtSignal(bool)

    def run(self):
        try:
            conn = get_master_connection()
            conn.ping(reconnect=True)
            conn.close()
            self.result.emit(True)
        except Exception:
            self.result.emit(False)

class PermissionsWorker(Worker):
    def __init__(self, group_id):
        super().__init__()
        self.group_id = group_id

    def run(self):
        try:
            conn = get_master_connection()
            with conn.cursor(pymysql.cursors.DictCursor) as cursor:
                cursor.execute("""
                    SELECT p.permission_name, p.ui_element, p.action_type,
                           p.category, gp.is_allowed
                    FROM permissions p
                    JOIN group_permissions gp ON p.id = gp.permission_id
                    WHERE gp.group_id = %s
                """, (self.group_id,))

                rows = cursor.fetchall()

            conn.close()

            permissions = {}
            for row in rows:
                permissions[row['permission_name']] = {
                    "allowed": row['is_allowed'],
                    "ui": row['ui_element'],
                    "type": row['action_type'],
                    "category": row['category']
                }

            self.result.emit(permissions)

        except Exception as e:
            self.error.emit(str(e))
  



      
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
        self.status_bar = self.statusBar() # Create a status bar
        self.conn_status_label_bottom = QLabel("  Connection: Checking... ")
        self.status_bar.addPermanentWidget(self.conn_status_label_bottom)

        # Start the Connectivity Monitor
        self.conn_timer = QTimer(self)
        self.conn_timer.timeout.connect(self.check_connection_async)
        
        self.cache = {
            "permissions": None,
            "sacco": {}
        }
        self.setup_icon_row()
        
        QTimer.singleShot(0, lambda: self.setWindowIcon(QIcon(resource_path('icons/sacc.ico'))))
        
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
                    (database_name,)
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
                cursor.execute("SELECT sacco_name FROM saccos WHERE database_name=%s", (db_name,))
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
                ui_key = perm_name   # fallback (or map properly)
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
        def create_icon_with_label(icon_path, tooltip, caallback, label_text, attr_name=None):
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
                self.ui_registry[attr_name] = {
                    "widget": btn,
                    "type": "button"
                }

            label = QLabel(label_text)
            label.setAlignment(Qt.AlignCenter)

            v_layout.addWidget(btn, alignment=Qt.AlignCenter)
            v_layout.addWidget(label, alignment=Qt.AlignCenter)

            return container
        
        icon_buttons = [
            ("icons/mem.ico", "Open Member Window", self.open_member_window, "Member", "open_member"),
            ("icons/loan.ico", "Open Loan Window", self.open_loan_window, "Loan", "open_loan"),
            ("icons/contr.ico", "Open Posting Window", self.open_posting_window, "Posting", "open_postings"),
            ("icons/repo.ico", "Open Reports Window", self.open_reports_window, "Reports", "open_reports"),
            ("icons/SETT.ico", "Open SetUp", self.open_users_window, "SetUp", "open_users"),
            ("icons/m2.ico", "Edit User Infor", self.open_my_profile, "User Infor!", None),
            ("icons/login.ico", "Detail Management", self.open_sacco_management, "Group Info", "open_sacco_manager"),
            ("icons/seet.ico", "Appearance", self.open_appearance_settings, "Appearance", None),
            ("icons/noc6.ico", "BackUp", self.open_backup_window, "BackUp", "open_backup_window"),
            ("icons/logout.ico", "Exit", self.confirm_exit, "Exit!", None)
        ]

        for icon_path, tooltip, callback, label_text, attr_name in icon_buttons:
            icon_layout.addWidget(create_icon_with_label(icon_path, tooltip, callback, label_text, attr_name))
        
        # 2. Add a Spacer to push everything else to the right
        spacer = QSpacerItem(40, 8, QSizePolicy.Expanding, QSizePolicy.Minimum)
        icon_layout.addSpacerItem(spacer)

        # 3. Create the Connection Label
        self.conn_status_label = QLabel("● Checking...")
        self.conn_status_label.setFixedWidth(100) # Fixed width prevents the UI from "jumping"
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

        if hasattr(self, 'conn_status_label'):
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

        if hasattr(self, 'conn_status_label_bottom'):
            if online:
                self.conn_status_label_bottom.setText("  Connected  ")
                self.conn_status_label_bottom.setStyleSheet("color: green; font-weight: bold;")
            else:
                self.conn_status_label_bottom.setText("  Disconnected (Check Internet)  ")
                self.conn_status_label_bottom.setStyleSheet("color: red; font-weight: bold;")


    def closeEvent(self, event):
        if getattr(self, "has_unsaved_changes", False):
            reply = QMessageBox.question(self, "Unsaved Changes",
                                         "You have unsaved changes. Do you really want to exit?",
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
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
            #widget = widget_class(load_immediately=False)

            sub = QMdiSubWindow()
            sub.setWidget(widget)
            sub.setWindowTitle(title)
            sub.resize(*size)

            sub.setWindowFlags(
                Qt.Window |
                Qt.CustomizeWindowHint |
                Qt.WindowTitleHint |
                Qt.WindowCloseButtonHint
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

    def open_window_with_permission(self, perm_name, ref_name, widget_class, title, size=(900, 700), **kwargs):
        if not self.current_user["permissions"].get(perm_name):
            QMessageBox.warning(self, "Access Denied", "You don't have permission.")
            return
        self._open_subwindow(ref_name, widget_class, title, size, **kwargs)

    
    def open_member_window(self):
        QTimer.singleShot(0, lambda: self.open_window_with_permission(
            "open_member",
            "member_subwindow",
            NewMemberWindow,
            "Member Management",
            (900, 370)
        ))
    def open_loan_window(self):
        
        QTimer.singleShot(0, lambda: self.open_window_with_permission(
            "open_loan", "loan_subwindow", NewLoanWindow, "Loan Management", (900, 600)))
        
       

    def open_posting_window(self):
        QTimer.singleShot(0, lambda: self.open_window_with_permission(
            "open_postings", "posting_subwindow", NewPostingWindow, "Monthly Posting Management", (900, 600)))

        

    def open_reports_window(self):
        QTimer.singleShot(0, lambda: self._open_subwindow(
            ref_name="reports_subwindow",
            widget_class= lambda *args, **kwargs: ReportsWindow(main_window=self),
            title="Financial Reports",
            size=(1200, 600)
        ))
       

    def open_users_window(self):
        QTimer.singleShot(0, lambda: self.open_window_with_permission(
            "open_users", "users_subwindow", lambda *args, **kwargs: UserWindow(main_window=self, current_user=self.current_user), "Configurations", (900, 600)))


     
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
                QMessageBox.warning(self, "Warning", "No SACCO loaded for this database.")
                return

        # Create a new instance of SaccoManager for the window
        def manager_widget_factory(*args, **kwargs):
            mgr = SaccoManager(current_user=self.current_user)
            mgr.load_sacco(self.sacco_manager.current_sacco['name'])
            return mgr

        QTimer.singleShot(0, lambda: self.open_window_with_permission(
            "open_sacco_manager",
            "detail_subwindow",
            manager_widget_factory,
            "Group infor Mgnt",
            size=(650, 480)
        ))
        
    
    def open_my_profile(self):
        # Open the "My Profile" window for the current user only
        QTimer.singleShot(0, lambda: self.open_window_with_permission(
            "open_user_profile",  # permission name
            "user_profile_subwindow",  # reference name for MDI
            UserProfileWindow,  # the window class
            "My Profile",
            size=(600, 400),
            #user=self.current_user  # ✅ pass the current_user dict
        ))
    
    def open_appearance_settings(self):
        """Open the appearance settings dialog."""
        # parent must be a QWidget (MainWindow)
        self.apprearance_window = AppearanceSettingsDialog(self)
        self.apprearance_window.show()

    '''def open_backup_window(self):
        QTimer.singleShot(0, lambda: self.open_window_with_permission(
            "open_backup",              # 🔐 permission name (define this in your system)
            "backup_subwindow",         # 🪟 unique MDI reference
            BackupWindow,               # 🧱 your backup window class
            "Database Backup",          # 🏷️ window title
            size=(400, 200)
            db_config=self.db_config
        ))'''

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

class UserWindow(QMainWindow):
    def __init__(self, parent=None, main_window=None, current_user=None):
        super().__init__(parent)
        if main_window is None:
            raise ValueError("UserWindow must receive MainWindow reference")
        self.ui_registry = {}
        self.main_window = main_window
        self.current_user = current_user
        self.setWindowTitle('Configurations')
        # self.resize(900, 750)
        
        self.company_subwindow = None
        self.interest_subwindow = None
        self.bank_subwindow = None
        
        
        
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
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
        def create_icon_with_label(icon_path, tooltip,callback,  label_text, perm_key=None):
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
            resource_path('icons/sacc.ico'), "Open_banks", self.open_bank_widget , "Banks", "open_banks"
        )
        rate_widget = create_icon_with_label(
            resource_path('icons/tax.ico'), "Loan Types", self.open_interest_widget ,  "Loan Types", "open_loan_types"
        )

        comp_widget = create_icon_with_label(
            resource_path('icons/bank.ico'), "Companies", self.open_company_widget  ,"Companies", "open_companies"
        )

        ledgers_widget = create_icon_with_label(
            resource_path('icons/seet.ico'), "Ledgers", self.open_ledger_window  ,"Ledgers", "open_ledgers"
        )

        #loan_btn.setMenu(loan_menu)
        # loan_btn.setPopupMode(QPushButton.MenuButtonPopup)  # allow normal click + menu arrow
        compfig_widget = create_icon_with_label(
            resource_path('icons/login.ico'), "Open_config", self.open_users_widget  ,"User Config", "open_user_config"
        )


        
        
        exit_widget = create_icon_with_label(
            resource_path("icons/noc2.ico"),
            "Exit", lambda: exit_window(self), "Exit"
        )

        
        for w in [user_widget, rate_widget, comp_widget, ledgers_widget, compfig_widget,  exit_widget]:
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
            widget = widget_class()   # <-- FIX HERE (now pass class only)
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
            "open_companies",
            "company_widget",
            CompaniesWindow
        )
    def open_interest_widget(self):
        self.open_widget_with_permission(
            "open_loan_types",
            "interest_widget",
            InterestWindow
        )
    def open_bank_widget(self):
        self.open_widget_with_permission(
            "open_banks",
            "bank_widget",
            BankManagement
        )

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
            QMessageBox.warning(self, "MDI Not Found", "Main window does not have an MDI area.")
            return

        # If it's already open, bring it to front
        if hasattr(main_window, "user_management_subwindow") and main_window.user_management_subwindow:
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
        if hasattr(main_window, "ledger_subwindow") and main_window.ledger_subwindow is not None:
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


class RestoreWorker(QObject):
    finished = pyqtSignal()
    error = pyqtSignal(str)
    success = pyqtSignal()

    def __init__(self, db_config, file_path):
        super().__init__()
        self.db_config = db_config
        self.file_path = file_path

    def run(self):
        try:
            db = self.db_config

            command = [
                "mysql",
                "-h", db["host"],
                "-P", str(db["port"]),
                "-u", db["user"],
                f"-p{db['password']}",
                db["database"]
            ]

            with open(self.file_path, "r", encoding="utf-8") as f:
                subprocess.run(
                    command,
                    stdin=f,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=True
                )

            self.success.emit()

        except subprocess.CalledProcessError as e:
            self.error.emit(e.stderr)

        except Exception as e:
            self.error.emit(str(e))

        finally:
            self.finished.emit()

class BackupWorker(QObject):
    finished = pyqtSignal()
    error = pyqtSignal(str)
    success = pyqtSignal()

    def __init__(self, db_config, file_path):
        super().__init__()
        self.db_config = db_config
        self.file_path = file_path

    def run(self):
        try:
            db = self.db_config

            command = [
                "mysqldump",
                "-h", db["host"],
                "-P", str(db["port"]),
                "-u", db["user"],
                f"-p{db['password']}",
                db["database"]
            ]

            with open(self.file_path, "w", encoding="utf-8") as f:
                subprocess.run(
                    command,
                    stdout=f,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=True
                )

            self.success.emit()

        except subprocess.CalledProcessError as e:
            self.error.emit(e.stderr)

        except Exception as e:
            self.error.emit(str(e))

        finally:
            self.finished.emit()

class BackupWindow(QDialog):
    def __init__(self, parent=None, db_config=None):
        super().__init__(parent)
        self.db_config = db_config  # ✅ store active DB config
        self.setWindowTitle("Database Backup/Import")
        self.setFixedSize(400,200)

        layout = QVBoxLayout()

        self.backup_btn = QPushButton("Backup (.sql)")
        self.backup_btn.clicked.connect(self.create_backup)

        self.import_btn = QPushButton("Restore (.sql)")
        self.import_btn.clicked.connect(self.import_backup)

        self.backup_btn.setStyleSheet("""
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

        layout.addWidget(self.backup_btn)
        layout.addWidget(self.import_btn)
        self.setLayout(layout) 
        
    def create_backup(self):
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Backup",
            "sacco_backup.sql",
            "SQL Files (*.sql)"
        )

        if not file_path:
            return
        print(self.db_config)
        self.run_backup(file_path)

    def import_backup(self):
        
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Backup File",
            "",
            "SQL Files (*.sql)"
        )

        if not file_path:
            return

        confirm = QMessageBox.critical(
            self,
            "DANGER",
            "This will REPLACE ALL DATA.\nMake sure you have a backup.",
            QMessageBox.Ok
        )

        if confirm == QMessageBox.No:
            return
        self.create_backup()
        self.run_restore(file_path)

    def run_backup(self, file_path):
        self.thread = QThread()
        self.worker = BackupWorker(self.db_config, file_path)

        self.worker.moveToThread(self.thread)

        # Start work
        self.thread.started.connect(self.worker.run)

        # Handle results
        self.worker.success.connect(self.on_backup_success)
        self.worker.error.connect(self.on_backup_error)

        # Cleanup
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()

        self.backup_btn.setEnabled(False)  # optional

    def run_restore(self, file_path):
        self.thread = QThread()
        self.worker = RestoreWorker(self.db_config, file_path)

        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)

        self.worker.success.connect(self.on_restore_success)
        self.worker.error.connect(self.on_restore_error)

        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()

        self.import_btn.setEnabled(False)

    def on_backup_success(self):
        QMessageBox.information(self, "Success", "Backup created successfully!")
        self.backup_btn.setEnabled(True)

    def on_backup_error(self, message):
        QMessageBox.critical(self, "Backup Error", message)
        self.backup_btn.setEnabled(True)

    def load_db_config(self):
        config = configparser.ConfigParser()
        config.read("db_config.ini")

        return {
            "host": config.get("mysql", "host"),
            "user": config.get("mysql", "user"),
            "password": config.get("mysql", "password"),
            "port": config.get("mysql", "port")
        }

    def on_restore_success(self):
        QMessageBox.information(self, "Success", "Database restored successfully!")
        self.import_btn.setEnabled(True)

    def on_restore_error(self, message):
        QMessageBox.critical(self, "Restore Error", message)
        self.import_btn.setEnabled(True)


class NewMemberWindow(QMainWindow):
    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.setWindowTitle("Member Window")
        self.resize(900, 370)

        self.members = {}  # local copy
        self.setup_ui()
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        # 🚀 Load AFTER UI shows
        QTimer.singleShot(100, self.load_members)

    def setup_ui(self):
        self.setStyleSheet("""
        QMainWindow {
            background-color: #f4f6f9;
            font-family: Segoe UI;
        }

        /* ===== ICON BAR ===== */
        QWidget#iconBar {
            background-color: #2c3e50;
            border-bottom: 1px solid #1f2d3a;
        }

        /* ===== BUTTONS ===== */
        QPushButton {
            background-color: #3498db;  color: white; border: none; padding: 6px 12px;
            border-radius: 8px; font-weight: bold;
        }

        QPushButton:hover {
            background-color: #2980b9;
        }

        QPushButton:pressed {
            background-color: #1f618d;
        }

        /* ===== SPECIAL BUTTONS ===== */
        QPushButton#success {
            background-color: #27ae60;
        }

        QPushButton#warning {
            background-color: #f39c12;
        }

        QPushButton#danger {
            background-color: #e74c3c;
        }

        /* ===== GROUP BOX (CARD STYLE) ===== */
        QGroupBox {
            background-color: white; border: 1px solid #dcdcdc; border-radius: 10px;
            margin-top: 10px; padding: 10px;    font-weight: bold;
        }

        QGroupBox::title {
            subcontrol-origin: margin; left: 12px; padding: 0 5px;
        }

        /* ===== INPUTS ===== */
        QComboBox, QLabel {
            font-size: 12px;
        }
        """)
        # --- ICON ROW ---
        icons_widget = QWidget()
        icons_layout = QHBoxLayout(icons_widget)
        icons_widget.setStyleSheet("""
        QWidget {
            background-color: #f2f2f2; border-bottom: 1px solid #cccccc;
        }
        """)
        icons_layout.setContentsMargins(15, 5, 15, 5)
        icons_layout.setSpacing(25)
        icons_layout.setAlignment(Qt.AlignLeft)
        icons_widget.setObjectName("iconBar")
        icons_widget.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)  
        icons_widget.setFixedHeight(80)  # adjust height (try 50–70)

        # helper: normal button + label
        def create_icon_with_label(icon_path, tooltip, callback, label_text):
            container = QWidget()
            v_layout = QVBoxLayout(container)
            v_layout.setContentsMargins(0, 0, 0, 0)
            v_layout.setSpacing(2)
            v_layout.setAlignment(Qt.AlignCenter)

            btn = QPushButton()
            
            btn.setIcon(QIcon(icon_path))
            btn.setIconSize(QSize(30, 30))
            btn.setFixedSize(52, 52)
            btn.setToolTip(tooltip)
            if callback:
                btn.clicked.connect(callback)
            btn.setStyleSheet("""
            QPushButton {
                border: none; background-color: transparent;  border-radius: 10px;
            }

            QPushButton:hover {
                background-color: rgba(255,255,255,0.15);
            }

            QPushButton:pressed {
                background-color: rgba(255,255,255,0.25);
            }
            """)
            label = QLabel(label_text)
            label.setAlignment(Qt.AlignCenter)
            label.setStyleSheet("""
            QLabel {
                color: #ecf0f1;
                font-size: 11px;
            }
            """)

            v_layout.addWidget(btn, alignment=Qt.AlignCenter)
            v_layout.addWidget(label, alignment=Qt.AlignCenter)
            return container

        # helper: dropdown button + label
        def create_menu_icon_with_label(icon_path, tooltip, label_text):
            container = QWidget()
            v_layout = QVBoxLayout(container)
            v_layout.setContentsMargins(0, 0, 0, 0)
            v_layout.setSpacing(2)
            v_layout.setAlignment(Qt.AlignCenter)

            menu_btn = QToolButton()
            menu_btn.setIcon(make_qicon(icon_path))
            menu_btn.setIconSize(QSize(30, 30))
            menu_btn.setFixedSize(52, 52)
            menu_btn.setToolTip(tooltip)
            menu_btn.setPopupMode(QToolButton.InstantPopup)

            # Create menu
            menu = QMenu()
            register_action = QAction("Register", self)
            register_action.triggered.connect(self.open_register_member_dialog)
            view_action = QAction("View", self)
            view_action.triggered.connect(self.open_view_members_dialog)
            menu.addAction(register_action)
            menu.addAction(view_action)
            menu_btn.setMenu(menu)

            label = QLabel(label_text)
            label.setAlignment(Qt.AlignCenter)

            v_layout.addWidget(menu_btn, alignment=Qt.AlignCenter)
            v_layout.addWidget(label, alignment=Qt.AlignCenter)
            return container

        # --- ICON BUTTONS ---
        register_widget = create_menu_icon_with_label(
            resource_path("icons/mem.ico"),
            "Register / View Members", "Register"
        )
        style = QApplication.style()
        refresh_icon = style.standardIcon(QStyle.SP_BrowserReload)
        refresh_widget = create_icon_with_label(
            icon_path=refresh_icon,
            tooltip="Refresh Window", callback=lambda: refresh_members(self),label_text= "Refresh"
        )
        exit_widget = create_icon_with_label(
            resource_path("icons/noc2.ico"),
            "Exit", lambda: exit_window(self), "Exit"
        )

        # add icons to row
        icons_layout.addWidget(register_widget)
        icons_layout.addWidget(refresh_widget)
        icons_layout.addWidget(exit_widget)

        # --- MEMBER MANAGEMENT GRID ---
        grid = QGridLayout()
        grid.setSpacing(15)
        # Member Summary
        member_box = QGroupBox("Member Action:")
        member_form = QFormLayout()

        button_layout = QHBoxLayout()
        self.new_member = QPushButton("Register Member")
        self.new_member.setFixedSize(170, 45)
        self.new_member.setObjectName("success")
        self.new_member.clicked.connect(self.open_register_member_dialog)
        self.post_btn = QPushButton("Deposit")
        self.post_btn.setFixedSize(100, 45)
        self.post_btn.setObjectName("warning")
        self.post_btn.clicked.connect(self.open_posting_dialog)
        self.view = QPushButton("View")
        self.view.setFixedSize(100, 45)
        self.view.setObjectName("info")
        self.view.clicked.connect(self.open_view_members_dialog)

        button_layout.addWidget(self.new_member)
        button_layout.addWidget(self.post_btn)
        button_layout.addWidget(self.view)

        member_form.addRow(button_layout)
        member_box.setLayout(member_form)

       # --- Profile Section ---
        profile_box = QGroupBox("Member Profile")
        profile_form = QFormLayout()

    
        self.member_select = QComboBox()
        
        self.member_select.addItem("Loading members...")
        self.member_select.setEnabled(False)
        
        

        self.member_select.blockSignals(False)

        # Connect signals
        self.member_select.activated[str].connect(self.display_member_profile_from_input)


        self.status_label = QLabel("-")
        self.status_label.setFixedSize(150, 30)
        self.status_label.setStyleSheet("""
        QLabel {
            background-color: #ecf0f1; border-radius: 6px; padding: 4px;
        }
        """)

        profile_form.addRow("Select Member:", self.member_select)
        profile_form.addRow("Status:", self.status_label)
        #profile_form.addRow("Total Shares:", self.shares_label)
        profile_box.setLayout(profile_form)

        # --- STATEMENTS BOX ---
        statements_box = QGroupBox("Mass Registration")
        statements_layout = QVBoxLayout()

        button_layout = QHBoxLayout()
        self.import_members = QPushButton("Import Members")
        self.import_members.setFixedSize(170, 45)
        self.import_members.setObjectName("success")
        self.import_members.clicked.connect(self.open_import_members_window)

        button_layout.addWidget(self.import_members)
        

    
        statements_layout.addLayout(button_layout)
        statements_box.setLayout(statements_layout)


        # Next of Kin
        next_box = QGroupBox("To be added Later Also")
        next_layout = QVBoxLayout()
        next_box.setLayout(next_layout)

        # place in 2x2 grid
        grid.addWidget(member_box, 0, 0)
        grid.addWidget(profile_box, 0, 1)
        grid.addWidget(statements_box, 1, 0)
        grid.addWidget(next_box, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        

        # --- MAIN LAYOUT ---
        main_layout = QVBoxLayout()
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)

        # icons at the very top
        main_layout.addWidget(icons_widget)
        # grid right below icons
        main_layout.addLayout(grid)
        

        # wrap in a container
        container_widget = QWidget()
        container_widget.setLayout(main_layout)

        self.setCentralWidget(container_widget)



    def open_posting_dialog(self):

        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        existing = getattr(main_window, "post_dialog_window", None)

        try:
            if existing and not sip.isdeleted(existing) and existing.isVisible():
                mdi_area.setActiveSubWindow(existing)
                existing.widget().raise_()
                existing.widget().activateWindow()
                return
        except Exception:
            main_window.post_dialog_window = None

        #dialog = PostTransactionDialog(main_window, user=self.current_user)
        dialog = PostTransactionDialog(
            parent=main_window,
            conn=self.conn if hasattr(self, "conn") else get_connection(),
            user=main_window.current_user
        )

        sub = QMdiSubWindow()
        sub.setWidget(dialog)
        sub.setWindowTitle("Post Deposit")
        sub.setAttribute(Qt.WA_DeleteOnClose, True)
        sub.setFixedSize(650, 350)

        mdi_area.addSubWindow(sub)
        sub.show()

        main_window.post_dialog_window = sub

        def on_close(event):
            main_window.post_dialog_window = None
            event.accept()

        sub.closeEvent = on_close

   
    
    def open_register_member_dialog(self):

        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        existing = getattr(main_window, "register_member_window", None)

        try:
            if existing and not sip.isdeleted(existing) and existing.isVisible():
                mdi_area.setActiveSubWindow(existing)
                existing.widget().raise_()
                return
        except Exception:
            main_window.register_member_window = None

        dialog = RegisterNewMemberDialog(main_window, current_user=main_window.current_user)

        sub = QMdiSubWindow()
        sub.setWidget(dialog)
        sub.setWindowTitle("Register Member")
        sub.setAttribute(Qt.WA_DeleteOnClose, True)
        sub.resize(700, 550)

        mdi_area.addSubWindow(sub)
        sub.show()

        main_window.register_member_window = sub

        def on_close(event):
            main_window.register_member_window = None
            event.accept()

        sub.closeEvent = on_close


    def open_view_members_dialog(self):
        """
        Open the Loan Import dialog inside the main MDI area if available,
        otherwise fall back to a modal dialog. Keeps a single subwindow
        reference on the main window to avoid duplicates.
        """
        # Prefer showing inside the application's MDI area so it behaves like other windows
        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        # Reuse existing subwindow if present
        existing = getattr(main_window, "open_view_members_dialog", None)
        try:
            if existing and not sip.isdeleted(existing) and existing.isVisible():
                mdi_area.setActiveSubWindow(existing)
                existing.widget().raise_()
                existing.widget().activateWindow()
                return
        except Exception:
            # If the existing reference is invalid, clear it and continue
            main_window.open_view_members_dialog = None

        # Create the dialog (QDialog) instance
        dialog = ViewMembersDialog(parent=main_window, current_user=main_window.current_user)

        if mdi_area:
            # Create an MDI subwindow to host the dialog so it appears inside the main area
            sub = QMdiSubWindow()
            sub.setWidget(dialog)
            sub.setWindowTitle("View Members")
            sub.setAttribute(Qt.WA_DeleteOnClose, True)
            # Optional: size the subwindow to the dialog's preferred size
            sub.resize(900, 480)

            mdi_area.addSubWindow(sub)
            sub.show()

            # keep reference and clean up when closed
            main_window.open_view_members_dialog = sub

            def on_close(event):
                main_window.open_view_members_dialog = None
                event.accept()

            sub.closeEvent = on_close
        else:
            # Fallback to modal dialog if no MDI present
            dialog.exec_()
    
   
    def display_member_profile(self, sno):
        if not sno:
            self.status_label.setText("-")
            return

        self.status_label.setText("Loading...")

        self.profile_worker = MemberProfileWorker(sno)
        self.profile_worker.finished.connect(self.update_profile)
        self.profile_worker.start()

    def update_profile(self, info):
        if not info:
            self.status_label.setText("Not found")
            return

        status = info.get("status", "Unknown")

        if status.lower() == "active":
            self.status_label.setStyleSheet("background-color: green; color: white;")
        else:
            self.status_label.setStyleSheet("background-color: red; color: white;")

        self.status_label.setText(status)

    def display_member_profile_from_input(self):
        raw_input = self.member_select.currentText().strip()
        # Try to pull text inside parentheses
        match = re.search(r'\(([^)]+)\)', raw_input)
        if match:
            sno = match.group(1).strip()   # e.g. "B2K-00001"
        else:
            # fall back to name if no parentheses
            sno = raw_input

        
        sno = self.member_select.currentData()

        if sno:
            self.display_member_profile(sno)
    
    def open_import_members_window(self):

        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        existing = getattr(main_window, "import_members_window", None)

        try:
            if existing and not sip.isdeleted(existing) and existing.isVisible():
                mdi_area.setActiveSubWindow(existing)
                existing.widget().raise_()
                existing.widget().activateWindow()
                return
        except Exception:
            main_window.import_members_window = None

        dialog = ImportMembersDialog(main_window)

        sub = QMdiSubWindow()
        sub.setWidget(dialog)
        sub.setWindowTitle("Import Members")
        sub.setAttribute(Qt.WA_DeleteOnClose, True)
        sub.resize(700, 450)

        mdi_area.addSubWindow(sub)
        sub.show()

        main_window.import_members_window = sub

        def on_close(event):
            main_window.import_members_window = None
            event.accept()

        sub.closeEvent = on_close

    # ---------------- DATA LOADING ----------------
    def load_members(self):
        # ✅ Use cache first
        cached = get_cached_members()

        if cached:
            self.populate_members(cached)
            return

        # ❗ Otherwise load async
        self.worker = MemberWorker()
        self.worker.finished.connect(self.on_members_loaded)
        self.worker.start()

    def on_members_loaded(self, data):
        global MEMBER_CACHE
        MEMBER_CACHE = data  # save cache
        self.populate_members(data)

    def populate_members(self, members):
        self.members = members

        self.member_select.blockSignals(True)
        self.member_select.setUpdatesEnabled(False)
        self.member_select.clear()

        self.member_select.addItem("Select Member", None)

        for sno, (name, company, payroll) in members.items():
            self.member_select.addItem(name, sno)
        self.member_select.setUpdatesEnabled(True)
        self.member_select.setEnabled(True)
        self.member_select.blockSignals(False)



  

    
class NewLoanWindow(QMainWindow):
    def __init__(self, parent=None, current_user=None):
        super().__init__()

        self.current_user = current_user

        self.setWindowTitle("Loan Management Window")
        self.setWindowIcon(QIcon(resource_path('icons/lo1.ico')))

        #self.setup_ui()
        self.setup_ui()
        QTimer.singleShot(0, self.load_data_async)
        self.resize(900, 520)
        self.raise_()
        #self.activateWindow()
        QTimer.singleShot(0, self.activateWindow)
        
    
    def setup_ui(self):
        self.setStyleSheet("background-color: #fff5e6;")
        # --- ICON ROW ---
        icons_widget = QWidget()
        icons_layout = QHBoxLayout(icons_widget)
        
        
        icons_widget.setStyleSheet("""
        QWidget {
            background-color: #ffffff;
            border-bottom: 1px solid #e0e0e0;
        }
        """)

        icons_layout.setSpacing(18)
        icons_layout.setContentsMargins(10, 5, 10, 5)
        icons_layout.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        icons_widget.setFixedHeight(70)

        # unified helper: creates either a QPushButton or a QToolButton (with menu)
        def create_icon(icon_path, tooltip, label_text, callback=None, menu_actions: list | None = None, size: int = 30):
            """
            Create an icon-with-label widget.
            - If `menu_actions` is provided (list of (action_text, callback)), a QToolButton
              with an InstantPopup QMenu is created.
            - Otherwise a QPushButton is created and wired to `callback`.
            - `size` controls the icon/button size (default 30). Use 52 for larger menu buttons.
            """
            container = QWidget()
            v_layout = QVBoxLayout(container)
            v_layout.setContentsMargins(0, 0, 0, 0)
            v_layout.setSpacing(2)
            v_layout.setAlignment(Qt.AlignCenter)

            if menu_actions:
                btn = QToolButton()
                btn.setPopupMode(QToolButton.InstantPopup)
                menu = QMenu(btn)
                for action_name, cb in menu_actions:
                    act = QAction(action_name, self)
                    act.triggered.connect(cb)
                    menu.addAction(act)
                btn.setMenu(menu)
            else:
                btn = QPushButton()
                if callback:
                    btn.clicked.connect(callback)
            btn.setStyleSheet("""
                QToolButton {
                    border: none; border-radius: 8px; padding: 4px; background-color: transparent;
                }

                QToolButton:hover {
                    background-color: #F433FF;
                }

                QToolButton:pressed {
                    background-color: rgba(0, 120, 215, 0.30);
                }
                """)


            btn.setIcon(make_qicon(icon_path))
            btn.setIconSize(QSize(size, size))
            btn.setFixedSize(size, size)
            btn.setToolTip(tooltip)
            
            btn.setStyleSheet("""
            QPushButton {
                border: none; padding: 4px;
            }
            QPushButton:hover {
                background-color: #F433FF; border-radius: 6px;
            }
            """)

            lbl = QLabel(label_text)
            lbl.setAlignment(Qt.AlignCenter)

            v_layout.addWidget(btn, alignment=Qt.AlignCenter)
            v_layout.addWidget(lbl, alignment=Qt.AlignCenter)
            return container

        # --- ICON BUTTONS ---
        register_widget = create_icon(
            resource_path("icons/loan.ico"),
            "New / View Loans",
            "Loans",
            menu_actions=[
                ("New Loan", self.open_add_member_loan_dialog),
                ("View Loans", self.view_all_loans_dialog)
            ],
            size=52
        )

        style = QApplication.style()
        refresh_icon = style.standardIcon(QStyle.SP_BrowserReload)
        refresh_widget = create_icon(
            icon_path=refresh_icon,
            tooltip="Refresh Window",label_text= "Refresh", callback= lambda: refresh_members(self)
        )

        exit_widget = create_icon(
            resource_path("icons/logout.ico"),
            "Exit",
            "Exit",
            callback=lambda: exit_window(self),
            size=30
        )

        # add icons to row
        icons_layout.addWidget(register_widget)
        icons_layout.addWidget(refresh_widget)
        icons_layout.addWidget(exit_widget)

        # --- Loan MANAGEMENT GRID ---
        grid = QGridLayout()

        # Loan Summary
        loan_box = QGroupBox("Member Loan Action:")
        loan_form = QFormLayout()

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)
        btn_layout.setContentsMargins(5, 10, 5, 10)
        # Single source-of-truth button size for this window
        btn_size = QSize(110, 45)

        # Buttons (use btn_size for all so there's one place to change)
        self.Apply = QPushButton("New Loan")
        self.Apply.setStyleSheet("background-color: #20b2aa; color: white; font-weight: bold; border-radius: 16px")
        self.Apply.setFixedSize(btn_size)


        self.viewloans = QPushButton("View Loans")
        self.viewloans.setStyleSheet("background-color: #9370db; color: white; font-weight: bold; border-radius: 16px")
        self.viewloans.setFixedSize(btn_size)

        self.importloans = QPushButton("Import Loans")
        self.importloans.setStyleSheet("background-color: #008080; color: white; font-weight: bold; border-radius: 16px")
        self.importloans.setFixedSize(btn_size)

        self.massloans = QPushButton("Mass Loans")
        self.massloans.setStyleSheet("background-color: #808000; color: white; font-weight: bold; border-radius: 16px")
        self.massloans.setFixedSize(btn_size)

        self.Apply.clicked.connect(self.open_add_member_loan_dialog)
        # self.repay.clicked.connect(self.open_repay_dialog)
        self.viewloans.clicked.connect(self.view_all_loans_dialog)
        self.importloans.clicked.connect(self.open_loan_import_dialog)
        self.massloans.clicked.connect(self.open_mass_loan_dialog)
        btn_layout.addWidget(self.Apply)
        # btn_layout.addWidget(self.repay)
        btn_layout.addWidget(self.viewloans)
        btn_layout.addWidget(self.importloans)
        btn_layout.addWidget(self.massloans)
        btn_layout.addStretch(1)  # pushes everything cleanly left
        loan_form.addRow(btn_layout)

        # Table of member’s loans
        self.loan_table = QTableWidget()
        self.loan_table.setColumnCount(3)
        self.loan_table.setHorizontalHeaderLabels(["Loan No", "Loan Amount", "Balance"])
        self.loan_table.setAlternatingRowColors(True)
        self.loan_table.setStyleSheet("""
        alternate-background-color: #fafafa;
        background-color: white;
        """)
        header = self.loan_table.horizontalHeader()

        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
        """)

        self.loan_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        self.loan_table.setEditTriggers(QTableWidget.NoEditTriggers)

        # Member Name row
        member_row = QHBoxLayout()  # horizontal layout for label + combo

        label = QLabel("Member Name:")
        self.memberloan_combo = QComboBox()
        self.memberloan_combo.setEditable(False)   # ✅ user can’t type directly
        self.memberloan_combo.setFixedSize(200, 52)
        self.memberloan_combo.addItem("Select Member", None)
        self.memberloan_combo.setEnabled(False)

        

        # Place label + combo in same row
        member_row = QHBoxLayout()
        member_row.addWidget(label)
        member_row.addWidget(self.memberloan_combo)
        loan_form.addRow(member_row)

        self.memberloan_combo.currentIndexChanged.connect(self.on_member_selected)

        # Add the table as a single row spanning label+field
        loan_form.addRow(self.loan_table)

        loan_box.setLayout(loan_form)

        # Loan Profile
        profile_box = QGroupBox("Loan summary")
        profile_form = QFormLayout()

        # Member dropdown (non-editable, with built-in quick search)
        self.member_combo = QComboBox()
        self.member_combo.setEditable(False)              # ✅ user cannot type directly
        self.member_combo.addItem("Select Member", None)  # default placeholder
        self.member_combo.setEnabled(False)
        self.member_combo.setFixedSize(200, 52)

       
        
        self.totals_cache = {}

        # Connect selection change
        self.member_combo.currentIndexChanged.connect(self.update_loan_summary)

        # Add to the form (label + combo on same row)
        profile_form.addRow("Member:", self.member_combo)

        self.total_contributions_label = QLabel("0.00")
        self.total_loans_label = QLabel("0.00")
        self.total_guaranteed_label = QLabel("0.00")
        self.free_amount_label = QLabel("0.00")
        self.free_amount_label.setStyleSheet("""
        font-weight: bold; color: #27ae60;  background-color: #eafaf1;  padding: 6px; border-radius: 4px;
        """)

        profile_form.addRow("Total Contributions:", self.total_contributions_label)
        profile_form.addRow("Total Loan Balance:", self.total_loans_label)
        profile_form.addRow("Total Guaranteed:", self.total_guaranteed_label)
        profile_form.addRow("Free Amount:", self.free_amount_label)

        profile_box.setLayout(profile_form)

        # Other Details
        other_box = QGroupBox("To be Added later")
        other_box.setFixedHeight(120)

        # Next of Kin
        next_box = QGroupBox("To be added Later Also")
        next_layout = QVBoxLayout()
        next_box.setLayout(next_layout)

        # place in 2x2 grid
        grid.addWidget(loan_box, 0, 0)
        grid.addWidget(profile_box, 0, 1)
        grid.addWidget(other_box, 1, 0)
        grid.addWidget(next_box, 1, 1)

        grid.setSpacing(12)
        grid.setContentsMargins(10, 10, 10, 10)

        # --- MAIN LAYOUT ---
        main_layout = QVBoxLayout()
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(5)

        # icons at the very top
        main_layout.addWidget(icons_widget)
        # grid right below icons
        main_layout.addLayout(grid)

        # wrap in a container
        container_widget = QWidget()
        container_widget.setLayout(main_layout)

        self.setCentralWidget(container_widget)
    
        self.setStyleSheet("""
        QGroupBox {
            border: 1px solid #dcdcdc;
            border-radius: 10px;
            margin-top: 10px;
            background-color: #ffffff;
            font-weight: bold;
        }

        QGroupBox::title {
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 5px;
        }

        QLabel {
            color: #2c3e50;
        }

        QTableWidget {
            background-color: white;
            border: 1px solid #ddd;
            gridline-color: #eee;
        }

        QHeaderView::section {
            background-color: #f7f7f7;
            padding: 6px;
            border: none;
            font-weight: bold;
        }
        """)
   
    def load_data_async(self):
        self.worker = MemberLoanWorker()
        self.worker.finished.connect(self.apply_loaded_data)
        self.worker.start()
    def apply_loaded_data(self, data):
        members = data["members"]

        # clear combos
        self.memberloan_combo.clear()
        self.member_combo.clear()

        self.memberloan_combo.addItem("Select Member", None)
        self.member_combo.addItem("Select Member", None)
        self.memberloan_combo.setEnabled(True)
        self.member_combo.setEnabled(True)

        for sno,m in members.items():
            name, company_name, payroll = m

            self.memberloan_combo.addItem(name, sno)  # ✅ store ID
            self.member_combo.addItem(name, sno)
    
    def open_loan_import_dialog(self):
        """
        Open the Loan Import dialog inside the main MDI area if available,
        otherwise fall back to a modal dialog. Keeps a single subwindow
        reference on the main window to avoid duplicates.
        """
        # Prefer showing inside the application's MDI area so it behaves like other windows
        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        # Reuse existing subwindow if present
        existing = getattr(main_window, "loan_import_subwindow", None)
        try:
            if existing and not sip.isdeleted(existing) and existing.isVisible():
                mdi_area.setActiveSubWindow(existing)
                existing.widget().raise_()
                existing.widget().activateWindow()
                return
        except Exception:
            # If the existing reference is invalid, clear it and continue
            main_window.loan_import_subwindow = None

        # Create the dialog (QDialog) instance
        #dialog = LoanImportWidget(parent=main_window)
        dialog = LoanImportWidget(
            parent=main_window,
            current_user=main_window.current_user
        )

        if mdi_area:
            # Create an MDI subwindow to host the dialog so it appears inside the main area
            sub = QMdiSubWindow()
            sub.setWidget(dialog)
            sub.setWindowTitle("Import Loans")
            sub.setAttribute(Qt.WA_DeleteOnClose, True)
            # Optional: size the subwindow to the dialog's preferred size
            sub.resize(900, 480)

            mdi_area.addSubWindow(sub)
            sub.show()

            # keep reference and clean up when closed
            main_window.loan_import_subwindow = sub

            def on_close(event):
                main_window.loan_import_subwindow = None
                event.accept()

            sub.closeEvent = on_close
        else:
            # Fallback to modal dialog if no MDI present
            dialog.exec_()

    def open_view_members_dialog(self):
        dialog = ViewMembersDialog(self, current_user= self.current_user)
        dialog.exec_()
    
    def open_add_member_loan_dialog(self):
        # --- Check if dialog already exists ---
        main_window = self.window()
        existing_sub = getattr(main_window, "_loan_dialog_sub", None)

        if existing_sub and not existing_sub.isHidden():
            # Already open — bring it to the front
            existing_sub.showNormal()       # restore if minimized
            existing_sub.raise_()           # bring on top
            existing_sub.activateWindow()   # focus
            return

        # --- Create new dialog ---
        dialog = AddMemberLoanDialog(self, current_user=self.current_user)
        
        sno = self.member_combo.currentData()
        name = self.member_combo.currentText().strip()
        free_amount = self.free_amount_label.text().strip()

        if sno:
            try:
                dialog.sno_input.setText(sno)
            except Exception:
                pass

        if name:
            try:
                dialog.name_input.setText(name)
            except Exception:
                pass

        if free_amount:
            try:
                dialog.freeamt_input.setText(free_amount)
            except Exception:
                pass

        if hasattr(main_window, "mdi_area"):
            mdi_area = main_window.mdi_area

            sub = QMdiSubWindow()
            sub.setWidget(dialog)
            sub.setWindowTitle("New Loan")
            sub.setAttribute(Qt.WA_DeleteOnClose)
            sub.setFixedSize(780, 600)

            mdi_area.addSubWindow(sub)
            sub.show()

            # Save reference to the subwindow on the main window
            main_window._loan_dialog_sub = sub

            # Cleanup reference when closed
            def on_close(event):
                main_window._loan_dialog_sub = None
                sub.deleteLater()
                event.accept()
            sub.closeEvent = on_close
        else:
            # fallback — show modelessly
            dialog.show()
            main_window._loan_dialog_sub = dialog
    
    def open_mass_loan_dialog(self):
        # --- Check if dialog already exists ---
        main_window = self.window()
        existing_sub = getattr(main_window, "_mass_loan_dialog_sub", None)

        if existing_sub and not existing_sub.isHidden():
            # Already open — bring it to the front
            existing_sub.showNormal()       # restore if minimized
            existing_sub.raise_()           # bring on top
            existing_sub.activateWindow()   # focus
            return

        # --- Create new dialog ---
        dialog = massLoanDialog(self, current_user=self.current_user)
        
        sno = self.member_combo.currentData()
        name = self.member_combo.currentText().strip()
        free_amount = self.free_amount_label.text().strip()

        if sno:
            try:
                dialog.sno_input.setText(sno)
            except Exception:
                pass

        if name:
            try:
                dialog.name_input.setText(name)
            except Exception:
                pass

        if free_amount:
            try:
                dialog.freeamt_input.setText(free_amount)
            except Exception:
                pass

        if hasattr(main_window, "mdi_area"):
            mdi_area = main_window.mdi_area

            sub = QMdiSubWindow()
            sub.setWidget(dialog)
            sub.setWindowTitle("Mass Loan")
            sub.setAttribute(Qt.WA_DeleteOnClose)
            sub.setFixedSize(780, 430)

            mdi_area.addSubWindow(sub)
            sub.show()

            # Save reference to the subwindow on the main window
            main_window._mass_loan_dialog_sub = sub

            # Cleanup reference when closed
            def on_close(event):
                main_window._mass_loan_dialog_sub = None
                sub.deleteLater()
                event.accept()
            sub.closeEvent = on_close
        else:
            # fallback — show modelessly
            dialog.show()
            main_window._mass_loan_dialog_sub = dialog
    

    def open_repay_dialog(self):
        dialog = PostTransactionDialog(
            parent=self,
            conn=self.conn,              # or get_connection()
            user=self.current_user
        )
        dialog.exec_()
   
    

    def update_loan_summary(self):
        sno = self.member_combo.currentData()
        if not sno:
            # reset
            self.total_contributions_label.setText("0.00")
            self.total_loans_label.setText("0.00")
            self.total_guaranteed_label.setText("0.00")
            self.free_amount_label.setText("0.00")
            return

        data = get_member_totals(sno)

        contrib = data["contributions"]
        loans = data["loan_balance"]
        guaranteed = data["guaranteed"]

        # Free amount = contributions – loan balance – guaranteed
        free_amt = contrib - loans - guaranteed
        if free_amt < 0:
            free_amt = 0.0

        # Update UI
        self.total_contributions_label.setText(f"{contrib:,.2f}")
        self.total_loans_label.setText(f"{loans:,.2f}")
        self.total_guaranteed_label.setText(f"{guaranteed:,.2f}")
        self.free_amount_label.setText(f"{free_amt:,.2f}")

    

    

    def on_member_selected(self):
        sno = self.memberloan_combo.currentData()
        if not sno:
            self.loan_table.setRowCount(0)
            return

        loans = get_all_pending_loans(sno)

        self.loan_table.setRowCount(len(loans))
        for row, loan in enumerate(loans):
            self.loan_table.setItem(row, 0, QTableWidgetItem(str(loan["Loan_no"])))
            self.loan_table.setItem(row, 1, QTableWidgetItem(f"{loan['Loan_Amt']:.2f}"))
            self.loan_table.setItem(row, 2, QTableWidgetItem(f"{loan['Remaining']:.2f}"))


    

    def view_all_loans_dialog(self):
        #print("DEBUG current_user in caller:", self.current_user)
        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        existing = getattr(main_window, "view_loans_window", None)

        try:
            if existing and not sip.isdeleted(existing) and existing.isVisible():
                mdi_area.setActiveSubWindow(existing)
                existing.widget().raise_()
                existing.widget().activateWindow()
                return
        except Exception:
            main_window.view_loans_window = None

        win = ViewMemberLoansWindow(main_window, current_user=main_window.current_user)

        sub = QMdiSubWindow()
        sub.setWidget(win)
        sub.setWindowTitle("Member Loans")
        sub.setAttribute(Qt.WA_DeleteOnClose, True)
        sub.resize(900, 500)

        mdi_area.addSubWindow(sub)
        sub.show()

        main_window.view_loans_window = sub

        def on_close(event):
            main_window.view_loans_window = None
            event.accept()

        sub.closeEvent = on_close

    





class NewPostingWindow(QMainWindow):
    def __init__(self, parent=None, current_user=None):
        super().__init__()
        self.current_user = None

        self.setWindowTitle("Monthly Deposits")
        self.resize(900, 600)
        self.member_map = {}
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))

        
        self._startup_done = {
            "members": False,
            "ledgers": False
        }
        self.setup_ui()

        self.checked_rows = set()
        QTimer.singleShot(0, self.load_background_data)
        QTimer.singleShot(50, self.apply_styles)
        
    def apply_styles(self):
       self.setStyleSheet("""
        QMainWindow {
            background-color: #f5f7fa; font-family: Segoe UI; font-size: 12px; }

        /* ===== ICON BAR ===== */
        QWidget#icons_widget {
            background-color: #2c3e50;  border-bottom: 1px solid #1f2d3a;  }

        /* ===== BUTTONS ===== */
        QPushButton {
            background-color: #3498db; color: white; border: none;
            padding: 6px 12px; border-radius: 8px; font-weight: bold;  }

        QPushButton:hover {
            background-color: #2980b9;}

        QPushButton:pressed {
            background-color: #1f618d; }

        /* Danger buttons */
        QPushButton#danger {
            background-color: #e74c3c;  }

        QPushButton#danger:hover {
            background-color: #c0392b; }

        /* sumarry button */
        QPushButton#sumarry {
            background-color: #4169e8;  }

        QPushButton#sumarry:hover {
            background-color: #28a745; }

        /* Detailed button */
        QPushButton#datailed {
            background-color: #d8bfd8;  }

        QPushButton#datailed:hover {
            background-color: #28a745; }

        

        /* Success buttons */
        QPushButton#success {
            background-color: #27ae60;}

        QPushButton#success:hover {
            background-color: #1e8449;  }

        /* ===== TABLE ===== */
        QTableWidget {
            background-color: white;  border: 1px solid #dcdcdc;  gridline-color: #ecf0f1; alternate-background-color: #f9fbfc;
        }

        QHeaderView::section {
            background-color: #34495e;  color: white;  padding: 6px;  border: none; font-weight: bold;  }

        /* ===== GROUP BOX ===== */
        QGroupBox {
            font-weight: bold; border: 1px solid #dcdcdc; border-radius: 8px;
            margin-top: 10px; padding: 8px; }

        QGroupBox::title {
            subcontrol-origin: margin; left: 10px; padding: 0 5px;  }

        QToolButton {
                    border: none; background-color: #ffffff; border-radius: 12px;
                }

        QToolButton#btns:hover { background-color: #e3f2fd; }

        QToolButton#btns:pressed { background-color: #bbdefb; }
        """)


    def setup_ui(self):
        
        self.stacked = QStackedWidget()

        # ----- Icon row (menu bar) -----
        icons_widget = QWidget()
        icons_layout = QHBoxLayout(icons_widget)
        icons_widget.setObjectName("icons_widget")

        icons_layout.setSpacing(30)
        icons_layout.setContentsMargins(15, 5, 15, 5)
        icons_layout.setSpacing(20)
        icons_layout.setAlignment(Qt.AlignLeft)
        icons_widget.setFixedHeight(90)

        # unified helper: creates either a QPushButton or a QToolButton (with menu)
        def create_icon(icon_path, tooltip, label_text, callback=None, menu_actions=None):
            container = QWidget()
            container.setFixedWidth(90)

            layout = QVBoxLayout(container)
            layout.setContentsMargins(5, 5, 5, 5)
            layout.setSpacing(6)
            layout.setAlignment(Qt.AlignCenter)

            # ---------- BUTTON ----------
            if menu_actions:
                btn = QToolButton()
                btn.setPopupMode(QToolButton.InstantPopup)

                menu = QMenu(btn)
                for name, cb in menu_actions:
                    action = QAction(name, self)
                    action.triggered.connect(cb)
                    menu.addAction(action)

                btn.setMenu(menu)
            else:
                btn = QToolButton()
                if callback:
                    btn.clicked.connect(callback)

               
            
            

            btn.setIcon(make_qicon(icon_path))
            btn.setIconSize(QSize(28, 28))
            btn.setFixedSize(52, 52)
            btn.setToolTip(tooltip)
            btn.setObjectName("btns")
            # ---------- LABEL (BELOW ICON) ----------
            lbl = QLabel(label_text)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setWordWrap(True)

            lbl.setStyleSheet("""
                QLabel {
                    color: #2c3e50;  font-size: 11px; font-weight: 500; background: transparent; }
            """)

            # IMPORTANT: strict vertical stacking
            layout.addWidget(btn, alignment=Qt.AlignCenter)
            layout.addWidget(lbl, alignment=Qt.AlignCenter)

            return container

        # Posting menu (uses menu_actions)
        icons_layout.addWidget(create_icon(
            resource_path("icons/contr.ico"),
            "Deposits",
            "Deposits",
            menu_actions=[
                ("View Monthly Deposits", lambda: self.stacked.setCurrentWidget(self.view_page)),
                ("View Journals", lambda: self.stacked.setCurrentWidget(self.journal_viewer_page))
            ]
        ))

        # Expenses/Income menu (uses menu_actions)
        icons_layout.addWidget(create_icon(
            resource_path("icons/led2.ico"),
            "Post Jounal window",
            "Post Journal",
            menu_actions=[
                ("Post Journal", self.open_post_journal_window)
            ]
        ))

        # Exit icon (simple button)
        icons_layout.addWidget(create_icon(
            resource_path("icons/logout.ico"),
            "Exit",
            "Exit",
            callback=lambda: exit_window(self)
        ))


        # ----- Monthly Posting Page -----
        posting_widget = QWidget()
        posting_layout = QVBoxLayout(posting_widget)
        posting_layout.setSpacing(12)
        posting_layout.setContentsMargins(12, 12, 12, 12)
        

        # --- Top part: Table and top buttons ---
        top_widget = QWidget()
        top_layout = QVBoxLayout(top_widget)
        top_layout.setContentsMargins(0,0,0,0)
        top_layout.setSpacing(10)

        # Buttons above table
        btn_controls = QHBoxLayout()
        self.post_btn = QPushButton("Deposit")
        self.post_btn.setObjectName("detailed")
        self.post_btn.setFixedSize(250, 52)
        self.post_btn.clicked.connect(self.open_posting_dialog)

        self.post_journal_btn = QPushButton("Post Journal")
        self.post_journal_btn.setObjectName("sumarry")
        self.post_journal_btn.setFixedSize(250, 52)
        self.post_journal_btn.clicked.connect(self.open_post_journal_window)

        btn_controls.addWidget(self.post_btn)
        btn_controls.addWidget(self.post_journal_btn)
        btn_controls.addStretch()
        top_layout.addLayout(btn_controls)

        # Controls row (Select All, Load, Export buttons)
        controls = QHBoxLayout()
        self.select_all_cb = QCheckBox("Select All")
        self.load_btn = QPushButton("📥 Load")
        self.export_summary_btn = QPushButton("📤 Export Summary")
        self.export_summary_btn.setObjectName("sumarry")
        self.export_detailed_btn = QPushButton("📤 Export Detailed")
        self.export_detailed_btn.setObjectName("detailed")
        
        self.export_summary_btn.clicked.connect(self.preview_summary)
        self.export_detailed_btn.clicked.connect(self.preview_detailed)

        

        controls.addWidget(self.select_all_cb)
        controls.addWidget(self.load_btn)
        controls.addWidget(self.export_summary_btn)
        controls.addWidget(self.export_detailed_btn)
        controls.addStretch()
        top_layout.addLayout(controls)

        # Table
        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setRowCount(0)

        self.table.setHorizontalHeaderLabels(
            ["Select", "SNo", "Name", "Amount", "Description", "Loan No"]
        )

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)  # user can resize columns
        header.setStretchLastSection(False)  # optional: last column fills space

        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        top_layout.addWidget(self.table)

        posting_layout.addWidget(top_widget, stretch=5)  # Top takes most space

        # --- Middle row: Clear/Save buttons ---
        middle_widget = QWidget()
        middle_layout = QHBoxLayout(middle_widget)
        middle_layout.setContentsMargins(0,0,0,0)
        middle_layout.setSpacing(20)
        middle_layout.addStretch()

        self.clear_btn = QPushButton("🧹 Clear")
        self.clear_btn.setObjectName("danger")
        self.save_btn = QPushButton("💾 Save")
        self.save_btn.setObjectName("success")
        middle_layout.addWidget(self.clear_btn)
        middle_layout.addWidget(self.save_btn)
        middle_layout.addStretch()

        posting_layout.addWidget(middle_widget, stretch=0)  # small row

        # --- Bottom part: side by side panels ---
        bottom_widget = QWidget()
        bottom_layout = QHBoxLayout(bottom_widget)
        bottom_layout.setSpacing(15)
        bottom_layout.setContentsMargins(0,0,0,0)
        

        # Bottom left panel (Actions / Info)
        bottom_left = QGroupBox("Actions / Info")
        left_layout = QVBoxLayout(bottom_left)
        left_layout.setSpacing(10)
        bottom_left.setStyleSheet("""
        QGroupBox {
            background-color: #ffffff;
            border-left: 4px solid #27ae60;
        }
        """)    
        # Category
        cat_layout = QHBoxLayout()
        cat_label = QLabel("Category:")
        cat_label.setFixedWidth(110)
        self.cat_combo = QComboBox()
        self.cat_combo.addItems(["All", "Loan Repay", "Contribution", "Share Capital", "Entry Fee"])
        cat_layout.addWidget(cat_label)
        cat_layout.addWidget(self.cat_combo)
        left_layout.addLayout(cat_layout)


        # Debit ledger override (optional)
        # ---------------------------
        debit_layout = QHBoxLayout()

        # Label
        debit_label = QLabel("Debit Ledger (override):")
        debit_label.setFixedWidth(150)

        # Debit ledger combo
        self.debit_account_combo = QComboBox()
        self.debit_account_combo.addItem("Use Company (Auto)")
        self.debit_account_combo.addItem("PETTY CASH")
        self.debit_account_combo.addItem("Suspense")

        

        # No separate bank_combo needed
        # The selection logic in save_selected_postings can just use the selected ledger
        # If the selected ledger is "Use Company (Auto)" → default to PETTY CASH

        # Add widgets to layout
        debit_layout.addWidget(debit_label)
        debit_layout.addWidget(self.debit_account_combo)

        left_layout.addLayout(debit_layout)

        # Date (actual date)
        date_layout = QHBoxLayout()
        date_label = QLabel("Date:")
        date_label.setFixedWidth(110)
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)

        # --- Logic to get the last day of the current month ---
        today = QDate.currentDate()
        year = today.year()
        month = today.month()
        # calendar.monthrange returns (first_day_weekday, number_of_days)
        last_day = calendar.monthrange(year, month)[1] 

        # Set the date to the last day of the current month
        self.date_edit.setDate(QDate(year, month, last_day))

        self.date_edit.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        date_layout.addWidget(date_label)
        date_layout.addWidget(self.date_edit)
        left_layout.addLayout(date_layout)

        left_layout.addStretch()
        bottom_layout.addWidget(bottom_left)

        


        # --- Summary Section ---
        summary_group = QGroupBox("Summary")
        summary_layout = QFormLayout(summary_group)
        summary_group.setStyleSheet("""
        QGroupBox {
            background-color: #fdfefe;
            border-left: 4px solid #3498db;
        }
        """)
        # Labels for totals
        self.total_contrib_label = QLabel("0.00")
        self.total_entry_fee_label = QLabel("0.00")
        self.total_loan_label = QLabel("0.00")
        self.total_sharecap_label = QLabel("0.00")

        # Add to layout
        summary_layout.addRow("Total Contribution:", self.total_contrib_label)
        summary_layout.addRow("Total Entry Fee:", self.total_entry_fee_label)
        summary_layout.addRow("Total Loan Repayment:", self.total_loan_label)
        #summary_layout.addRow("Total Share Capital:", self.total_sharecap_label)

        # Add summary to your bottom layout (e.g., bottom_right panel)
        bottom_layout.addWidget(summary_group)

        bottom_layout.setStretch(0,1)
        bottom_layout.setStretch(1,1)
        posting_layout.addWidget(bottom_widget, stretch=2)

        # ----- Signals -----

        self.load_btn.clicked.connect(self.load_data)
        self.select_all_cb.stateChanged.connect(self.toggle_all_rows)
        self.save_btn.clicked.connect(lambda: save_selected_postings(self, self.table, self.date_edit))
        self.clear_btn.clicked.connect(lambda: self.table.setRowCount(0))
        
        self.reset_after_save()
        # Add posting page to stacked
        self.stacked.addWidget(posting_widget)             # index 0

        # ----- Other pages remain the same -----
        self.view_page = None
        self.journal_viewer_page = None
        self.stacked.addWidget(self.get_view_page())
        self.stacked.addWidget(self.get_journal_view_page())

        # ----- Final layout -----
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0,0,0,0)
        main_layout.setSpacing(0)
        main_layout.addWidget(icons_widget)
        main_layout.addWidget(self.stacked)

        container = QWidget()
        container.setLayout(main_layout)
        container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCentralWidget(container)

    def get_view_page(self):
        if self.view_page is None:
            self.view_page = ViewMonthlyPostingWidget()
            self.stacked.addWidget(self.view_page)
        return self.view_page
    def get_journal_view_page(self):
        if self.journal_viewer_page is None:
            self.journal_viewer_page = JournalManagerWindow()
            self.stacked.addWidget(self.journal_viewer_page)
        return self.journal_viewer_page

    def load_background_data(self):
        self.member_worker = MemberWorker()
        self.member_worker.finished.connect(self.on_members_loaded)
        self.member_worker.start()

        self.ledger_worker = LedgerWorker()
        self.ledger_worker.finished.connect(self.on_ledgers_loaded)
        self.ledger_worker.start()

    def on_members_loaded(self, data):
        self.member_map = data
        self._startup_done["members"] = True
        self.check_startup_complete()

    def on_ledgers_loaded(self, bank_ledgers):
        for ledger in bank_ledgers:
            self.debit_account_combo.addItem(ledger)

        self._startup_done["ledgers"] = True
        self.check_startup_complete()

    def check_startup_complete(self):
        if all(self._startup_done.values()):
            self.setEnabled(True)


    def update_summary(self, transactions):
        total_contrib = sum(t["amount"] for t in transactions if t["desc"] == "Contribution")
        total_entry_fee = sum(t["amount"] for t in transactions if t["desc"] == "Entry Fee")
        total_loan = sum(t["amount"] for t in transactions if t["desc"] == "Loan Repay")
        total_sharecap = sum(t["amount"] for t in transactions if t["desc"] == "Share Capital")

        self.total_contrib_label.setText(f"{total_contrib:,.2f}")
        self.total_entry_fee_label.setText(f"{total_entry_fee:,.2f}")
        self.total_loan_label.setText(f"{total_loan:,.2f}")
        self.total_sharecap_label.setText(f"{total_sharecap:,.2f}")

    
    def open_posting_dialog(self):

        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        existing = getattr(main_window, "post_dialog_window", None)

        try:
            if existing and not sip.isdeleted(existing) and existing.isVisible():
                mdi_area.setActiveSubWindow(existing)
                existing.widget().raise_()
                existing.widget().activateWindow()
                return
        except Exception:
            main_window.post_dialog_window = None

        #dialog = PostTransactionDialog(main_window)
        dialog = PostTransactionDialog(
            parent=main_window,
            #conn=get_connection(),  # or self.conn if you already have it
            conn=self.conn,
            user=main_window.current_user
        )

        sub = QMdiSubWindow()
        sub.setWidget(dialog)
        sub.setWindowTitle("Post Deposit")
        sub.setAttribute(Qt.WA_DeleteOnClose, True)
        sub.setFixedSize(650, 350)

        mdi_area.addSubWindow(sub)
        sub.show()

        main_window.post_dialog_window = sub

        def on_close(event):
            main_window.post_dialog_window = None
            event.accept()

        sub.closeEvent = on_close

   

    def open_view_journals(self):
        self.stacked.setCurrentWidget(self.journal_viewer_page)



    def open_post_journal_window(self):
        """Open Post Journal inside the main MDI area safely."""
        try:
            # Access top-level main window and its MDI area
            main_window = self.window()
            mdi_area = main_window.mdi_area
        except AttributeError:
            QMessageBox.warning(self, "Error", "Unable to access main window MDI area.")
            return

        # Check if a previous subwindow still exists and is valid
        existing = getattr(main_window, "post_journal_subwindow", None)
        if existing:
            try:
                if not sip.isdeleted(existing) and existing.isVisible():
                    existing.raise_()
                    existing.activateWindow()
                    return
            except Exception:
                # Object was deleted or invalid
                main_window.post_journal_subwindow = None

        # ✅ Create a fresh Post Journal subwindow
        post_journal_widget = PostJournalWindow(parent=main_window, current_user=main_window.current_user)
        subwindow = mdi_area.addSubWindow(post_journal_widget)
        subwindow.setWindowTitle("Post Journal Entries")
        subwindow.resize(900, 800)

        # Prevent PyQt from auto-deleting the widget when closed
        subwindow.setAttribute(Qt.WA_DeleteOnClose, False)

        # When user closes, hide instead of delete
        post_journal_widget.destroyed.connect(lambda: setattr(main_window, "post_journal_subwindow", None))
        subwindow.show()

        # Keep a valid reference
        main_window.post_journal_subwindow = subwindow
    
    
    def load_members_cache(self):
        conn = get_connection()
        try:
            self.member_map = load_all_members(conn)
        finally:
            conn.close()

    '''def preview_summary(self):
        #data, err = collect_summary_data(self.table, get_member_info)
        data, err = collect_summary_data(self.table, self.member_map)
        if err:
            QMessageBox.warning(self, "No Data", err)
            return

        if not data or not data.get("groups"):
            QMessageBox.warning(self, "No Data", "Nothing to preview.")
            return

        # Columns for the QTableWidget (match your Excel headers)
        columns = ["SNo", "Payroll No", "Name", "Total Amount"]

        dlg = ExportPreviewDialog(
            parent=self,
            title=data["title"],          # Use the report title
            grouped_data=data["groups"],  # Only the list of company groups
            columns=columns
        )
        if not isinstance(data, dict):
            QMessageBox.warning(self, "Error", "Invalid data format returned.")
            return

        dlg.exec_()
'''
    def preview_summary(self):
        self.worker = PreviewWorker(self.table, self.member_map)
        self.worker.finished.connect(self.show_summary_preview)
        self.worker.start()

    def show_summary_preview(self, data, err):
        if err:
            QMessageBox.warning(self, "No Data", err)
            return

        columns = ["SNo", "Payroll No", "Name", "Total Amount"]

        dlg = ExportPreviewDialog(
            parent=self,
            title=data["title"],
            grouped_data=data["groups"],
            columns=columns
        )
        dlg.exec_()

    def preview_detailed(self):
        #grouped_data, err = collect_detailed_data(self.table, get_member_info)
        grouped_data, err = collect_detailed_data(self.table, self.member_map)
        if err:
            QMessageBox.warning(self, "No Data", err)
            return
        if not grouped_data or not grouped_data.get("groups"):
            QMessageBox.warning(self, "No Data", "Nothing to preview.")
            return

        columns = ["SNo", "Payroll No", "Name", "Amount", "Description", "Loan No"]

        dlg = ExportPreviewDialog(
            parent=self,
            title=grouped_data["title"],       # use the title from the data
            grouped_data=grouped_data["groups"],  # only the list of company groups
            columns=columns
        )
        dlg.exec_()


    def load_data(self):
        load_monthly_postings(self, self.cat_combo.currentText())
        self.attach_checkbox_signals()   # 👈 ADD THIS

    def attach_checkbox_signals(self):
        #self.select_all_cb.clear()

        for r in range(self.table.rowCount()):
            chk = self.table.cellWidget(r, 0)
            if chk:
                chk.setProperty("row", r)  # ✅ ensure correct row

                try:
                    chk.stateChanged.disconnect()
                except:
                    pass

                chk.stateChanged.connect(self.on_row_checkbox_changed)
    

    def _add_row(self, sno, name, amount, description, loan_no):
        r = self.table.rowCount()
        self.table.insertRow(r)

        chk = QCheckBox()
        chk.setProperty("row", r)
        # store reference directly in table (VERY IMPORTANT)
        self.table.setCellWidget(r, 0, chk)

        # connect signal
        #chk.stateChanged.connect(self.on_row_checkbox_changed)

        self.table.setItem(r, 1, QTableWidgetItem(str(sno)))
        self.table.setItem(r, 2, QTableWidgetItem(name))
        self.table.setItem(r, 3, QTableWidgetItem(f"{float(amount):.2f}"))
        self.table.setItem(r, 4, QTableWidgetItem(description))
        self.table.setItem(r, 5, QTableWidgetItem(str(loan_no or "")))

    def update_select_all_state(self):
        total = self.table.rowCount()
        checked = 0

        for r in range(total):
            chk = self.table.cellWidget(r, 0)
            if chk and chk.isChecked():
                checked += 1

        self.select_all_cb.blockSignals(True)

        if checked == 0:
            self.select_all_cb.setCheckState(Qt.Unchecked)
        elif checked == total:
            self.select_all_cb.setCheckState(Qt.Checked)
        else:
            self.select_all_cb.setCheckState(Qt.PartiallyChecked)

        self.select_all_cb.blockSignals(False)

  
    def on_row_checkbox_changed(self):
        chk = self.sender()
        row = chk.property("row")

        if chk.isChecked():
            self.checked_rows.add(row)
        else:
            self.checked_rows.discard(row)

        self.update_summary_totals()
        self.update_select_all_state()

    def toggle_all_rows(self, state):
        

        check = state == Qt.Checked

        for r in range(self.table.rowCount()):
            chk = self.table.cellWidget(r, 0)

           

            if chk:
                chk.blockSignals(True)
                chk.setChecked(check)
                chk.blockSignals(False)

        self.update_summary_totals()

    
    
    def update_summary_totals(self):
        total_contrib = Decimal("0")
        total_entry_fee = Decimal("0")
        total_loan = Decimal("0")
        total_sharecap = Decimal("0")

        for r in range(self.table.rowCount()):
            chk = self.table.cellWidget(r, 0)
            if not chk or not chk.isChecked():
                continue

            # Amount
            amount = Decimal(self.table.item(r, 3).text().replace(",", ""))

            # Description
            desc = self.table.item(r, 4).text().strip()

            if desc == "Contribution":
                total_contrib += amount

            elif desc == "Entry Fee":
                total_entry_fee += amount

            elif desc == "Loan Repay":
                total_loan += amount

            elif desc == "Share Capital":
                total_sharecap += amount

        # Update labels
        self.total_contrib_label.setText(f"{total_contrib:,.2f}")
        self.total_entry_fee_label.setText(f"{total_entry_fee:,.2f}")
        self.total_loan_label.setText(f"{total_loan:,.2f}")
        self.total_sharecap_label.setText(f"{total_sharecap:,.2f}")

    def reset_after_save(self):
        for r in range(self.table.rowCount()):
            chk = self.table.cellWidget(r, 0)
            if chk:
                chk.setChecked(False)

        self.select_all_cb.setCheckState(Qt.Unchecked)
        self.update_summary_totals()

class PreviewWorker(QThread):
    finished = pyqtSignal(object, object)

    def __init__(self, table, member_map):
        super().__init__()
        self.table = table
        self.member_map = member_map

    def run(self):
        data, err = collect_summary_data(self.table, self.member_map)
        self.finished.emit(data, err)

class ExportPreviewDialog(QDialog):
    def __init__(self, parent, title, grouped_data, columns):
        super().__init__(parent)
        self.setWindowTitle(f"Preview – {title}")
        self.resize(900, 600)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.grouped_data = grouped_data      # list of {company, rows}
        self.columns = columns                # visible table columns

        layout = QVBoxLayout(self)

        self.setStyleSheet("""
        QDialog {
            background-color: #f4f6f9;
            font-family: Segoe UI;
            font-size: 12px;
        }

        /* Table */
        QTableWidget {
            background-color: white;
            border: 1px solid #dcdcdc;
            gridline-color: #e6e6e6;
            selection-background-color: #3498db;
            selection-color: white;
        }

        /* Headers */
        QHeaderView::section {
            background-color: #2c3e50;
            color: white;
            padding: 6px;
            border: none;
            font-weight: bold;
        }

        /* Buttons */
        QPushButton {
            background-color: #3498db;
            color: white;
            padding: 6px 12px;
            border-radius: 6px;
            font-weight: bold;
        }

        QPushButton:hover {
            background-color: #2980b9;
        }

        QPushButton:pressed {
            background-color: #1f618d;
        }

        /* Close button special style */
        QPushButton#closeBtn {
            background-color: #e74c3c;
        }

        QPushButton#closeBtn:hover {
            background-color: #c0392b;
        }
        """)

        # ------------------ TABLE PREVIEW ------------------
        self.table = QTableWidget()
        layout.addWidget(self.table)


        self.load_table()

        # ------------------ BUTTONS ------------------
        buttons = QHBoxLayout()
        buttons.addStretch()

        self.btn_excel = QPushButton("💾  Save as Excel")
        self.btn_pdf = QPushButton("📂 Save as PDF")
        self.btn_close = QPushButton("✖️ Close")

        buttons.addWidget(self.btn_excel)
        buttons.addWidget(self.btn_pdf)
        buttons.addWidget(self.btn_close)

        self.btn_excel.setObjectName("excelBtn")
        self.btn_pdf.setObjectName("pdfBtn")
        self.btn_close.setObjectName("closeBtn")

        self.setStyleSheet("""
        QDialog {
            background-color: #f4f6f9;
        }

        /* Excel button */
        QPushButton#excelBtn {
            background-color: #27ae60;
            color: white;
            padding: 6px 12px;
            border-radius: 6px;
        }

        QPushButton#excelBtn:hover {
            background-color: #1e8449;
        }

        /* PDF button */
        QPushButton#pdfBtn {
            background-color: #8e44ad;
            color: white;
            padding: 6px 12px;
            border-radius: 6px;
        }

        QPushButton#pdfBtn:hover {
            background-color: #6c3483;
        }

        /* Close button */
        QPushButton#closeBtn {
            background-color: #e74c3c;
            color: white;
            border-radius: 6px;
        }

        QPushButton#closeBtn:hover {
            background-color: #c0392b;
        }
        """)

        layout.addLayout(buttons)

        # Signals
        self.btn_close.clicked.connect(self.close)
        self.btn_excel.clicked.connect(self.save_excel)  # now calls internal method
        self.btn_pdf.clicked.connect(self.save_pdf)

        self.load_table()

    # ------------------------------------------------------
    # Load preview data EXACTLY LIKE EXCEL EXPORT
    # ------------------------------------------------------
    
    def load_table(self):
        # Count rows needed
        total_rows = 1  # start with 1 for the title
        for block in self.grouped_data:
            total_rows += 1  # company header
            total_rows += 1  # column headers
            total_rows += len(block["rows"])
            total_rows += 1  # company total row
            total_rows += 1  # blank line

        total_rows += 1  # grand total row at the end

        self.table.setColumnCount(len(self.columns))
        self.table.setHorizontalHeaderLabels(self.columns)
        self.table.setRowCount(total_rows)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet("""
        alternate-background-color: #f9f9f9;
        background-color: white;
        """)

        self.table.verticalHeader().setVisible(False)

        current_row = 0
        grand_total = 0

        # --- Report title at top ---
        self.table.setSpan(current_row, 0, 1, len(self.columns))  # span all columns
        self.table.setItem(current_row, 0, QTableWidgetItem(self.windowTitle()))
        current_row += 1
        title_item = QTableWidgetItem(self.windowTitle())
        title_item.setTextAlignment(Qt.AlignCenter)
        title_item.setBackground(QColor("#34495e"))
        title_item.setForeground(QColor("white"))
        title_item.setFont(QFont("Arial", 11, QFont.Bold))

        self.table.setItem(current_row, 0, title_item)

        for block in self.grouped_data:
            # Company header
            self.table.setSpan(current_row, 0, 1, len(self.columns))
            #self.table.setItem(current_row, 0, QTableWidgetItem(block["company"]))
            item = QTableWidgetItem(block["company"])
            item.setBackground(QColor("#ecf0f1"))
            item.setFont(QFont("Arial", 10, QFont.Bold))
            self.table.setItem(current_row, 0, item)

            current_row += 1

            # Column headers
            for col_idx, h in enumerate(self.columns):
                self.table.setItem(current_row, col_idx, QTableWidgetItem(h))
            current_row += 1

            company_total = 0
            for row in block["rows"]:
                for col_idx, h in enumerate(self.columns):
                    value = row.get(h, "")
                    self.table.setItem(current_row, col_idx, QTableWidgetItem(str(value)))
                    # Add numeric values to total
                    if h in ["Total Amount", "Amount"]:
                        try:
                            company_total += float(value)
                        except:
                            pass
                current_row += 1

            # Company total row
            #self.table.setItem(current_row, 0, QTableWidgetItem("TOTAL"))
            item = QTableWidgetItem("TOTAL")
            item.setBackground(QColor("#dff9fb"))
            item.setFont(QFont("Arial", 10, QFont.Bold))
            self.table.setItem(current_row, 0, item)
            amount_col = self.columns.index("Total Amount") if "Total Amount" in self.columns else self.columns.index("Amount")
            self.table.setItem(current_row, amount_col, QTableWidgetItem(str(company_total)))
            grand_total += company_total
            current_row += 1

            # Blank line
            current_row += 1

        # Grand total row
        #self.table.setItem(current_row, 0, QTableWidgetItem("GRAND TOTAL"))
        item = QTableWidgetItem("GRAND TOTAL")
        item.setBackground(QColor("#2c3e50"))
        item.setForeground(QColor("white"))
        item.setFont(QFont("Arial", 11, QFont.Bold))
        self.table.setItem(current_row, 0, item)
        amount_col = self.columns.index("Total Amount") if "Total Amount" in self.columns else self.columns.index("Amount")
        self.table.setItem(current_row, amount_col, QTableWidgetItem(str(grand_total)))

    
    # ------------------------------------------------------
    # Export to Excel
    # ------------------------------------------------------
    def save_excel(self):

        path, _ = QFileDialog.getSaveFileName(
            self, "Save Excel File", "", "Excel (*.xlsx)"
        )
        if not path:
            return

        wb = Workbook()
        ws = wb.active
        ws.title = "Preview Export"

        current_row = 1
        grand_total = 0

        for block in self.grouped_data:

            # Company header
            ws.cell(row=current_row, column=1, value=block["company"])
            current_row += 1

            # Column headers
            for col_idx, h in enumerate(self.columns, start=1):
                ws.cell(row=current_row, column=col_idx, value=h)
            current_row += 1

            # Company total
            company_total = 0

            # Data rows
            for row in block["rows"]:
                for col_idx, h in enumerate(self.columns, start=1):
                    value = row.get(h, "")
                    ws.cell(row=current_row, column=col_idx, value=value)

                    # sum numeric values
                    if h in ["Total Amount", "Amount"]:
                        try:
                            company_total += float(value)
                        except:
                            pass

                current_row += 1

            # Company total row
            ws.cell(row=current_row, column=1, value="TOTAL")

            amount_col = self.columns.index("Total Amount") + 1 if "Total Amount" in self.columns else self.columns.index("Amount") + 1

            ws.cell(row=current_row, column=amount_col, value=company_total)

            grand_total += company_total
            current_row += 2  # blank line

        # Grand total row
        ws.cell(row=current_row, column=1, value="GRAND TOTAL")

        amount_col = self.columns.index("Total Amount") + 1 if "Total Amount" in self.columns else self.columns.index("Amount") + 1

        ws.cell(row=current_row, column=amount_col, value=grand_total)

        wb.save(path)

        QMessageBox.information(self, "Saved", f"Excel exported successfully to:\n{path}")

    # --- Save as PDF ---
    
    def save_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save PDF File", "", "PDF Files (*.pdf)")
        if not path:
            return

        # Prepare document
        pdf = SimpleDocTemplate(path, pagesize=A4)
        elements = []

        # Normalize grouped_data to a list of blocks
        if isinstance(self.grouped_data, dict):
            groups = self.grouped_data.get("groups", [])
            grand_total = self.grouped_data.get("grand_total", 0)
        else:
            groups = self.grouped_data or []
            # compute grand total from company_total fields if available
            grand_total = 0
            for b in groups:
                try:
                    grand_total += float(b.get("company_total", 0))
                except Exception:
                    pass

        # Build table rows (list of lists) for the PDF
        table_data = []

        # Title row (use dialog window title which already includes the passed title)
        table_data.append([self.windowTitle()])
        table_data.append([])

        for block in groups:
            # Company header
            table_data.append([block.get("company", "")])

            # Column headers
            table_data.append(self.columns)

            # Data rows
            for row in block.get("rows", []):
                table_data.append([str(row.get(h, "")) for h in self.columns])

            # Company total row (place in last column)
            total_label_row = [""] * len(self.columns)
            total_label_row[0] = "TOTAL"
            # put company_total in last column if numeric
            try:
                total_val = str(block.get("company_total", ""))
            except Exception:
                total_val = ""
            total_label_row[-1] = total_val
            table_data.append(total_label_row)

            # Blank line
            table_data.append([])

        # Grand total row
        grand_row = [""] * len(self.columns)
        grand_row[0] = "GRAND TOTAL"
        grand_row[-1] = str(grand_total)
        table_data.append(grand_row)

        # Create Table and style
        t = Table(table_data, repeatRows=0)
        t.setStyle(TableStyle([
            ('BACKGROUND', (0,1), (-1,1), colors.lightgrey),
            ('GRID', (0,0), (-1,-1), 0.5, colors.black),
            ('FONT', (0,0), (-1,-1), 'Helvetica', 8),
            ('SPAN', (0,0), (len(self.columns)-1,0)),  # span title across columns
            ('ALIGN',(0,0),(-1,-1),'LEFT'),
        ]))

        elements.append(t)
        pdf.build(elements)
        QMessageBox.information(self, "Saved", f"PDF exported successfully to:\n{path}")

class ReportsWindow(QMainWindow):
    
    def __init__(self , parent=None, main_window=None, current_user=None):
        super().__init__(parent)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        #self.resize(900, 600)
        self.main_window = main_window 
        self.current_user = current_user
        self.trial_balance_win = None
        self.profit_loss_win = None
        self.balance_sheet_win = None

        
        self._setup_ui()

        

    # ------------------------------------------------------------------
    def _setup_ui(self):
        self.setStyleSheet("background-color: #fff5e6;")
        # ===== Top Icon Row =====
        top_icons = QWidget()
        top_layout = QHBoxLayout(top_icons)
        top_icons.setStyleSheet("""
        QWidget {
            background-color: #f2f2f2;
            border-bottom: 1px solid #cccccc;
        }
        """)
        top_layout.setSpacing(25)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(20)
        top_layout.setAlignment(Qt.AlignLeft)

        # Let it expand horizontally but keep fixed height
        top_icons.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        top_icons.setFixedHeight(80)   # slightly taller so icon + label fit

        self.trial_balance_win = TrialBalanceWindow()


        # --- Add report display area here ---
        self.report_area = QWidget()
        self.report_layout = QVBoxLayout(self.report_area)
        self.report_layout.setContentsMargins(0, 0, 0, 0)
        
        # ✅ allow it to grow both directions
        self.report_area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)


        # ---- helper: icon-with-menu ABOVE its label ----
        def menu_icon(icon_path, tooltip, label, actions):
            box = QWidget()
            box.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)  # <-- lock size
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(2)
            v.setAlignment(Qt.AlignCenter)

            btn = QToolButton()
            btn.setIcon(QIcon(icon_path))
            btn.setIconSize(QSize(32, 32))
            btn.setFixedSize(52, 52)
            btn.setToolTip(tooltip)
            btn.setPopupMode(QToolButton.InstantPopup)
            
            btn.setStyleSheet("""
            QToolButton {
                border: none;
                border-radius: 8px;
                padding: 4px;
                background-color: transparent;
            }

            QToolButton:hover {
                background-color: #F433FF;
            }

            QToolButton:pressed {
                background-color: rgba(0, 120, 215, 0.30);
            }
            """)

            def build_menu(items, parent_btn):
                m = QMenu(parent_btn)
                for text, cb in items:
                    if isinstance(cb, list):           # <-- detect submenu
                        sub = build_menu(cb, parent_btn)
                        sub.setTitle(text)
                        m.addMenu(sub)
                    else:
                        act = QAction(text, self)
                        act.triggered.connect(cb)
                        m.addAction(act)
                return m

            menu = build_menu(actions, btn)
            btn.setMenu(menu)

            lbl = QLabel(label)
            lbl.setAlignment(Qt.AlignCenter)
            v.addWidget(btn)
            v.addWidget(lbl)

            v.addWidget(btn, alignment=Qt.AlignCenter)
            v.addWidget(lbl, alignment=Qt.AlignCenter)
            return box

        # ===== Add buttons with their drop-down menus =====
        top_layout.addWidget(menu_icon(
            resource_path("icons/led2.ico"),
            "Ledger Reports",
            "Ledger",
            [("Ledger", self.open_ledgers)]
        ))

        top_layout.addWidget(menu_icon(
            resource_path("icons/cashb1.ico"),
            "Cashbook",
            "Cashbook",
            [
                ("Cashbook", lambda: self.open_cashbook()),
            ]
        ))

        top_layout.addWidget(menu_icon(
            resource_path("icons/bal2.ico"),
            "Trial Balance",
            "Trial Bal.",
            [("Trial Balance", self.open_trial_balance)]
        ))

        top_layout.addWidget(menu_icon(
            resource_path("icons/balsh.ico"),
            "Balance Sheet",
            "Bal. Sheet",
            [("Balance Sheet", self.open_balance_sheet)]
        ))

        top_layout.addWidget(menu_icon(
            resource_path("icons/p&l.ico"),
            "Profit & Loss",
            "Pft & Los",
            [("Profit & Loss", self.open_profit_loss)]
        ))



        top_layout.addWidget(menu_icon(
            resource_path("icons/pdf.ico"),
            "Member Statements",
            "Statements",
            [
                ("Summary", self.show_summary_statement),
                ("Full Statement", self.show_full_statement)
            ]
        ))
        top_layout.addWidget(menu_icon(
            resource_path("icons/mem.ico"),
            "Member Listings",
            "Member Listings",
            [("M Listings", self.open_member_listings)]
        ))
        

        


        # Exit button (no menu)
        exit_box = QWidget()
        vb = QVBoxLayout(exit_box)
        vb.setContentsMargins(0, 0, 0, 0)
        vb.setSpacing(2)
        vb.setAlignment(Qt.AlignCenter)
        exit_btn = QPushButton()
        exit_btn.setIcon(QIcon(resource_path("icons/noc2.ico")))
        exit_btn.setIconSize(QSize(32, 32))
        exit_btn.setFixedSize(35, 35)
        exit_btn.setToolTip("Exit")
        exit_btn.clicked.connect(lambda: close_parent_subwindow(self))
        vb.addWidget(exit_btn)
        vb.addWidget(QLabel("Exit"))
        top_layout.addWidget(exit_box)

        # ===== Main Window Layout =====
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ✅ icon bar locked at the top
        main_layout.addWidget(top_icons, alignment=Qt.AlignTop)

        # ✅ report area takes ALL remaining space
        main_layout.addWidget(self.report_area, stretch=1)
            

        container = QWidget()
        container.setLayout(main_layout)
        self.setCentralWidget(container)





    

    def open_cashbook(self):
        """Create and display the enhanced CashbookReport inside this window."""
        # Clear any existing report widget
        for i in reversed(range(self.report_layout.count())):
            widget = self.report_layout.itemAt(i).widget()
            if widget:
                widget.setParent(None)

        # Create and embed the new CashbookReport
        cashbook_report = CashbookReport(parent=self)
        self.report_layout.addWidget(cashbook_report)


    def open_ledgers(self):
        # remove anything currently displayed
        for i in reversed(range(self.report_layout.count())):
            w = self.report_layout.itemAt(i).widget()
            if w:
                w.setParent(None)

        ledger_widget = Ledgers(parent=self)
        self.report_layout.addWidget(ledger_widget)

    




    def open_trial_balance(self):
        self.main_window._open_subwindow(
            "trial_balance_win",
            TrialBalanceWindow,
            "Trial Balance",
        )

    def open_member_listings(self):
        self.main_window._open_subwindow(
            "member_listing_win",
            MemberListings,
            "Member Listing"
        )

    def open_balance_sheet(self):
        self.main_window._open_subwindow(
            "balance_sheet_win",
            BalanceSheetWindow,
            "Balance Sheet"
        )
    def open_profit_loss(self):
        self.main_window._open_subwindow(
            "profit_loss_win",
            ProfitLossWindow,
            "Profit & Loss"
        )

    def show_summary_statement(self):
        self.main_window._open_subwindow(
            "summary_win",
            SummaryStatementWidget,
            "Summary Statement"
        )

    def show_full_statement(self):
        self.main_window._open_subwindow(
            "full_statement",
            StatementWidget,
            "Full Statement"
        )





MASTER_TABLES = {"saccos"}
    

    

class SaccoWorker(QThread):
    result = pyqtSignal(str, object)

    def __init__(self, action, payload):
        super().__init__()
        self.action = action
        self.payload = payload

    def run(self):
        try:
            # -------------------------
            # SINGLE UPDATE
            # -------------------------
            if self.action == "update":
                sql, params = self.payload

                conn = self._pick_connection(sql)
                with conn.cursor() as cursor:
                    cursor.execute(sql, params)
                    conn.commit()

                conn.close()
                self.result.emit(self.action, True)

            # -------------------------
            # MULTI UPDATE
            # -------------------------
            elif self.action == "multi_update":
                for sql, params in self.payload:
                    conn = self._pick_connection(sql)
                    with conn.cursor() as cursor:
                        cursor.execute(sql, params)
                        conn.commit()
                    conn.close()

                self.result.emit(self.action, True)

            # -------------------------
            # LOAD (SACCO ONLY)
            # -------------------------
            elif self.action == "load":
                conn = get_connection()
                with conn.cursor(pymysql.cursors.DictCursor) as cursor:
                    cursor.execute(
                        "SELECT * FROM sacco_details WHERE name=%s",
                        (self.payload,)
                    )
                    data = cursor.fetchone()

                conn.close()
                self.result.emit(self.action, data)

        except Exception as e:
            print("Worker error:", e)
            self.result.emit(self.action, False)

    # -------------------------
    # CONNECTION ROUTER
    # -------------------------
    def _pick_connection(self, sql):
        sql_lower = sql.lower()

        # ONLY saccos table uses master DB
        if "saccos" in sql_lower:
            return get_master_connection()

        # everything else
        return get_connection()


class SaccoManager(QWidget):
    """Manage SACCO Details with a polished UI."""
    def __init__(self, parent=None, current_user = None, **kwargs):
        super().__init__(parent)
        self.current_user = current_user
        self.current_sacco = None
        self.setWindowTitle("SACCO Management")
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.setFixedSize(600, 460)  # Slightly bigger for spacing

        # Main layout
        self.main_layout = QVBoxLayout()
        self.main_layout.setContentsMargins(15, 15, 15, 15)
        self.main_layout.setSpacing(10)
        self.setLayout(self.main_layout)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane { border: 1px solid #dcdcdc; background: #ffffff; }
            QTabBar::tab { height: 35px; width: 230px; font-weight: bold; }
            QTabBar::tab:selected { background: #F0F0F0; }
        """)
        self.main_layout.addWidget(self.tabs)

        # Info tab (view/edit SACCO details)
        self.info_tab = QWidget()
        self.info_layout = QVBoxLayout()
        self.info_layout.setContentsMargins(20, 20, 20, 20)
        self.info_layout.setSpacing(15)
        self.info_tab.setLayout(self.info_layout)
        self.tabs.addTab(self.info_tab, "Manage SACCO Info")

        # Form group box
        self.form_group = QGroupBox("SACCO Details")
        self.form_group.setStyleSheet("QGroupBox { font-weight: bold; }")
        self.form_layout = QFormLayout()
        self.form_layout.setLabelAlignment(Qt.AlignRight)
        self.form_layout.setFormAlignment(Qt.AlignTop)
        self.form_layout.setHorizontalSpacing(20)
        self.form_layout.setVerticalSpacing(10)
        self.form_group.setLayout(self.form_layout)
        self.info_layout.addWidget(self.form_group)

        # Input fields + buttons
        self.sacco_name_edit = QLineEdit()
        self._add_row("SACCO Name:", self.sacco_name_edit, self.update_sacco_name)

        # Phone
        self.phone_edit = QLineEdit()
        self._add_row("Phone:", self.phone_edit, self.update_phone)

        # Address
        self.address_edit = QLineEdit()
        self._add_row("Address:", self.address_edit, self.update_address)

        # Optional: Email (if needed)
        self.email_edit = QLineEdit()
        self._add_row("Email:", self.email_edit, self.update_email)

        self.entry_fee_edit = QLineEdit()
        self._add_row("Entry Fee:", self.entry_fee_edit, self.update_entry_fee)

        self.min_share_edit = QLineEdit()
        self._add_row("Minimum Share:", self.min_share_edit, self.update_min_share)

        self.multiplier_edit = QLineEdit()
        self._add_row("Loan Multiplier:", self.multiplier_edit, self.update_multiplier)

        # Status label
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: green; font-weight: bold;")
        self.info_layout.addWidget(self.status_lbl, alignment=Qt.AlignCenter)

    def _add_row(self, label_text, line_edit, update_callback):
        """Helper to add a field with a small update button."""
        line_edit.setFixedWidth(200)
        update_btn = QPushButton("Update")
        update_btn.setFixedWidth(100)
        update_btn.setStyleSheet("""
            QPushButton { background-color: #007bff; color: white; border-radius: 5px; padding: 3px; }
            QPushButton:hover { background-color: #0056b3; }
        """)
        update_btn.clicked.connect(update_callback)

        h_layout = QHBoxLayout()
        h_layout.addWidget(line_edit)
        h_layout.addWidget(update_btn)
        self.form_layout.addRow(label_text, h_layout)

    def load_sacco(self, sacco_name):
        self.worker = SaccoWorker("load", sacco_name)
        self.worker.result.connect(self.on_sacco_loaded)
        self.worker.start()
    


    def on_sacco_loaded(self, action, data):
        if not data:
            QMessageBox.warning(self, "No SACCO", "No SACCO found.")
            return

        self.current_sacco = data
        self.refresh_ui()

        self.sacco_name_edit.setText(data['name'])
        self.phone_edit.setText(data.get('phone', ''))
        self.address_edit.setText(data.get('address', ''))
        self.email_edit.setText(data.get('email', ''))
        self.entry_fee_edit.setText(str(data['entry_fee']))
        self.min_share_edit.setText(str(data['min_share']))
        self.multiplier_edit.setText(str(data['Contr_Multiplier']))

        self.status_lbl.setText(f"Loaded SACCO: {data['name']}")

    def refresh_ui(self):
        if not self.current_sacco:
            return

        data = self.current_sacco

        self.sacco_name_edit.setText(data['name'])
        self.phone_edit.setText(data.get('phone', ''))
        self.address_edit.setText(data.get('address', ''))
        self.email_edit.setText(data.get('email', ''))
        self.entry_fee_edit.setText(str(data['entry_fee']))
        self.min_share_edit.setText(str(data['min_share']))
        self.multiplier_edit.setText(str(data['Contr_Multiplier']))

    # ----------------- Database Actions -----------------
    def update_sacco_name(self):
        new_name = self.sacco_name_edit.text().strip()
        old_name = self.current_sacco['name']

        if not new_name:
            QMessageBox.warning(self, "Invalid Input", "SACCO name cannot be empty.")
            return

        if new_name == old_name:
            return

        sql1 = "UPDATE sacco_details SET name=%s WHERE name=%s"
        payload1 = (sql1, (new_name, old_name))

        sql2 = "UPDATE saccos SET sacco_name=%s WHERE sacco_name=%s"
        payload2 = (sql2, (new_name, old_name))

        # 🔥 store thread on self
        self.worker1 = SaccoWorker("update", payload1)

        def after_first(_, success):
            if not success:
                return

            # 🔥 also store second thread on self
            self.worker2 = SaccoWorker("update", payload2)
            self.worker2.result.connect(lambda a, success: self.on_update_done("SACCO Name", success))
            self.worker2.finished.connect(self.worker2.deleteLater)
            self.worker2.start()

        self.worker1.result.connect(after_first)
        self.worker1.finished.connect(self.worker1.deleteLater)
        self.worker1.start()

    def update_entry_fee(self):
        try:
            new_fee = float(self.entry_fee_edit.text())
        except ValueError:
            QMessageBox.warning(self, "Invalid Input", "Please enter a valid number.")
            return

        sql1 = "UPDATE sacco_details SET entry_fee=%s WHERE name=%s"
        sql2 = "UPDATE saccos SET entry_fee=%s WHERE sacco_name=%s"

        payload = [
            (sql1, (new_fee, self.current_sacco['name'])),
            (sql2, (new_fee, self.current_sacco['name']))
        ]

        self.worker = SaccoWorker("multi_update", payload)
        self.worker.result.connect(lambda a, success: self.on_update_done("Entry Fee", success))
        self.worker.start()

    def update_min_share(self):
        try:
            new_min = float(self.min_share_edit.text())
        except ValueError:
            QMessageBox.warning(self, "Invalid Input", "Please enter a valid number.")
            return

        sql1 = "UPDATE sacco_details SET min_share=%s WHERE name=%s"
        sql2 = "UPDATE saccos SET min_share=%s WHERE sacco_name=%s"

        payload = [
            (sql1, (new_min, self.current_sacco['name'])),
            (sql2, (new_min, self.current_sacco['name']))
        ]

        self.worker = SaccoWorker("multi_update", payload)
        self.worker.result.connect(lambda a, success: self.on_update_done("Minimum Share", success))
        self.worker.start()

    def update_multiplier(self):
        try:
            new_mult = float(self.multiplier_edit.text())
        except ValueError:
            QMessageBox.warning(self, "Invalid Input", "Please enter a valid number.")
            return

        sql1 = "UPDATE sacco_details SET Contr_Multiplier=%s WHERE name=%s"
        sql2 = "UPDATE saccos SET Contr_Multiplier=%s WHERE sacco_name=%s"

        payload = [
            (sql1, (new_mult, self.current_sacco['name'])),
            (sql2, (new_mult, self.current_sacco['name']))
        ]

        self.worker = SaccoWorker("multi_update", payload)
        self.worker.result.connect(lambda a, success: self.on_update_done("Loan Multiplier", success))
        self.worker.start()

    def select_sacco(self, sacco_name):
        self.worker = SaccoWorker("load", sacco_name)
        self.worker.result.connect(self.on_sacco_loaded)
        self.worker.start()

    

    def on_update_done(self, field, success, new_value=None, key=None):
        if success:
            self.status_lbl.setText(f"{field} updated successfully.")

            # Update memory model (IMPORTANT)
            if self.current_sacco and key and new_value is not None:
                self.current_sacco[key] = new_value
        else:
            QMessageBox.critical(self, "Error", f"Failed to update {field}.")


    def update_phone(self):
        new_phone = self.phone_edit.text().strip()
        if not new_phone:
            QMessageBox.warning(self, "Invalid Input", "Phone cannot be empty.")
            return

        sql = "UPDATE sacco_details SET phone=%s WHERE name=%s"
        payload = (sql, (new_phone, self.current_sacco['name']))

        self.worker = SaccoWorker("update", payload)
        self.worker.result.connect(
            lambda a, success: self.on_update_done(
                "Phone",
                success
            )
        )
        self.worker.start()

    def update_address(self):
        new_address = self.address_edit.text().strip()
        if not new_address:
            QMessageBox.warning(self, "Invalid Input", "Address cannot be empty.")
            return

        sql = "UPDATE sacco_details SET address=%s WHERE name=%s"
        payload = (sql, (new_address, self.current_sacco['name']))

        self.worker = SaccoWorker("update", payload)
        self.worker.result.connect(lambda a, success: self.on_update_done("Address", success))
        self.worker.start()

    def update_email(self):
        new_email = self.email_edit.text().strip()

        sql = "UPDATE sacco_details SET email=%s WHERE name=%s"
        payload = (sql, (new_email, self.current_sacco['name']))

        self.worker = SaccoWorker("update", payload)
        self.worker.result.connect(
            lambda a, success: self.on_update_done(
                "Email",
                success
            )
        )
        self.worker.start()


