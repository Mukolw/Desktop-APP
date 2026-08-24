import sys, os, traceback, itertools, re, calendar, datetime, decimal, pymysql, pandas as pd, subprocess, configparser
from PyQt5 import sip
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QGroupBox,
    QAction,
    QMdiSubWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QSizePolicy,
    QLabel,
    QMenu,
    QToolButton,
    QPushButton,
    QSizePolicy,
    QFormLayout,
    QComboBox,
    QGridLayout,
    QSizePolicy,
    QStyle,
)
from PyQt5.QtCore import QDate, QSize, Qt, QTimer, QThread, pyqtSignal, QObject
from PyQt5.QtGui import QIcon, QFont, QColor
from decimal import Decimal
from datetime import datetime
from openpyxl import Workbook
from dateutil.relativedelta import relativedelta
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors

from ui.resources import resource_path, make_qicon
from ui.workers import StartupWorker, MemberProfileWorker
from ui.members.member_page import (
    RegisterNewMemberDialog,
    ViewMembersDialog,
    ImportMembersDialog,
)
from ui.posting.post_page import PostTransactionDialog
from services.member_service import MemberService
from db_connection_b2k import get_connection


def refresh_members(self):
    global MEMBER_CACHE
    MEMBER_CACHE = None  # clear cache

    self.member_select.clear()
    self.member_select.addItem("Refreshing...")
    self.member_select.setEnabled(False)

    self.load_members()


def exit_window(self):
    # Close the parent QMdiSubWindow
    mdi_subwindow = self.parentWidget()  # This is the QMdiSubWindow
    if mdi_subwindow:
        mdi_subwindow.close()


class MemberWindow(QMainWindow):
    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.setWindowTitle("Member Window")
        self.resize(900, 370)

        self.members = {}  # local copy
        self.setup_ui()
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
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
            resource_path("icons/mem.ico"), "Register / View Members", "Register"
        )
        style = QApplication.style()
        refresh_icon = style.standardIcon(QStyle.SP_BrowserReload)
        refresh_widget = create_icon_with_label(
            icon_path=refresh_icon,
            tooltip="Refresh Window",
            callback=lambda: refresh_members(self),
            label_text="Refresh",
        )
        exit_widget = create_icon_with_label(
            resource_path("icons/noc2.ico"), "Exit", lambda: exit_window(self), "Exit"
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
        self.member_select.activated[str].connect(
            self.display_member_profile_from_input
        )

        self.status_label = QLabel("-")
        self.status_label.setFixedSize(150, 30)
        self.status_label.setStyleSheet("""
        QLabel {
            background-color: #ecf0f1; border-radius: 6px; padding: 4px;
        }
        """)

        profile_form.addRow("Select Member:", self.member_select)
        profile_form.addRow("Status:", self.status_label)
        # profile_form.addRow("Total Shares:", self.shares_label)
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

        # dialog = PostTransactionDialog(main_window, user=self.current_user)
        dialog = PostTransactionDialog(
            parent=main_window,
            conn=self.conn if hasattr(self, "conn") else get_connection(),
            user=main_window.current_user,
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

        dialog = RegisterNewMemberDialog(
            main_window, current_user=main_window.current_user
        )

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
        dialog = ViewMembersDialog(
            parent=main_window, current_user=main_window.current_user
        )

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
        match = re.search(r"\(([^)]+)\)", raw_input)
        if match:
            sno = match.group(1).strip()  # e.g. "B2K-00001"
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
        self.startup_worker = StartupWorker()
        self.startup_worker.finished.connect(self.on_startup_loaded)
        self.startup_worker.start()

    def on_startup_loaded(self, data):
        self.member_map = data.get("members", {})

        # Populate member dropdown instead of debit account combo
        self.member_select.clear()
        for name, sno in self.member_map.items():
            self.member_select.addItem(name, userData=sno)

        self.member_select.setEnabled(True)
        self.setEnabled(True)
