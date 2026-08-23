import sys, os, traceback, itertools, re, calendar, datetime, decimal, pymysql, pandas as pd, subprocess, configparser
from PyQt5 import sip
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QToolBar,
    QGroupBox,
    QHeaderView,
    QAction,
    QMdiArea,
    QMdiSubWindow,
    QWidget,
    QFileDialog,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QHBoxLayout,
    QMessageBox,
    QStackedWidget,
    QSizePolicy,
    QLineEdit,
    QLabel,
    QMenu,
    QToolButton,
    QPushButton,
    QSizePolicy,
    QSizePolicy,
)
from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QIcon

from ui.statements.summary_statement import SummaryStatementWidget
from ui.statements.cashbook import CashbookReport
from ui.statements.trial_bal import TrialBalanceWindow
from ui.statements.ledger_statement import Ledgers
from ui.statements.bal_sheet_page import BalanceSheetWindow
from ui.statements.member_listing import MemberListings
from ui.statements.profi_loss import ProfitLossWindow
from ui.statements.full_statement import StatementWidget

from ui.resources import resource_path

from db_connection_b2k import get_connection, get_current_database, get_master_connection  # type: ignore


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


class ReportsWindow(QMainWindow):

    def __init__(self, parent=None, main_window=None, current_user=None):
        super().__init__(parent)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        # self.resize(900, 600)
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
        top_icons.setFixedHeight(80)  # slightly taller so icon + label fit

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
                    if isinstance(cb, list):  # <-- detect submenu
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
        top_layout.addWidget(
            menu_icon(
                resource_path("icons/led2.ico"),
                "Ledger Reports",
                "Ledger",
                [("Ledger", self.open_ledgers)],
            )
        )

        top_layout.addWidget(
            menu_icon(
                resource_path("icons/cashb1.ico"),
                "Cashbook",
                "Cashbook",
                [
                    ("Cashbook", lambda: self.open_cashbook()),
                ],
            )
        )

        top_layout.addWidget(
            menu_icon(
                resource_path("icons/bal2.ico"),
                "Trial Balance",
                "Trial Bal.",
                [("Trial Balance", self.open_trial_balance)],
            )
        )

        top_layout.addWidget(
            menu_icon(
                resource_path("icons/balsh.ico"),
                "Balance Sheet",
                "Bal. Sheet",
                [("Balance Sheet", self.open_balance_sheet)],
            )
        )

        top_layout.addWidget(
            menu_icon(
                resource_path("icons/p&l.ico"),
                "Profit & Loss",
                "Pft & Los",
                [("Profit & Loss", self.open_profit_loss)],
            )
        )

        top_layout.addWidget(
            menu_icon(
                resource_path("icons/pdf.ico"),
                "Member Statements",
                "Statements",
                [
                    ("Summary", self.show_summary_statement),
                    ("Full Statement", self.show_full_statement),
                ],
            )
        )
        top_layout.addWidget(
            menu_icon(
                resource_path("icons/mem.ico"),
                "Member Listings",
                "Member Listings",
                [("M Listings", self.open_member_listings)],
            )
        )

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
            "member_listing_win", MemberListings, "Member Listing"
        )

    def open_balance_sheet(self):
        self.main_window._open_subwindow(
            "balance_sheet_win", BalanceSheetWindow, "Balance Sheet"
        )

    def open_profit_loss(self):
        self.main_window._open_subwindow(
            "profit_loss_win", ProfitLossWindow, "Profit & Loss"
        )

    def show_summary_statement(self):
        self.main_window._open_subwindow(
            "summary_win", SummaryStatementWidget, "Summary Statement"
        )

    def show_full_statement(self):
        self.main_window._open_subwindow(
            "full_statement", StatementWidget, "Full Statement"
        )
