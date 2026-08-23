from PyQt5 import sip
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QGroupBox,
    QHeaderView,
    QAction,
    QMdiSubWindow,
    QWidget,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QHBoxLayout,
    QLabel,
    QMenu,
    QToolButton,
    QPushButton,
    QFormLayout,
    QComboBox,
    QGridLayout,
    QStyle,
)
from PyQt5.QtCore import QSize, Qt, QTimer
from PyQt5.QtGui import QIcon

from ui.resources import resource_path, make_qicon
from ui.workers import MemberLoanDetailWorker, MemberLoanWorker

from ui.loans.loans_page import AddMemberLoanDialog

from ui.loans.loan_import import LoanImportWidget
from ui.loans.mass_loan import massLoanDialog
from ui.posting.post_page import PostTransactionDialog
from ui.loans.view_loans import ViewMemberLoansWindow
from services.loan_service import get_member_totals

MEMBER_CACHE = None


def exit_window(self):
    # Close the parent QMdiSubWindow
    mdi_subwindow = self.parentWidget()  # This is the QMdiSubWindow
    if mdi_subwindow:
        mdi_subwindow.close()


def refresh_members(self):
    # Clear member cache if it exists
    global MEMBER_CACHE
    MEMBER_CACHE = None

    # Temporarily disable the combo while refreshing
    self.memberloan_combo.blockSignals(True)
    self.memberloan_combo.clear()
    self.memberloan_combo.addItem("Refreshing...", None)
    self.memberloan_combo.setEnabled(False)
    self.memberloan_combo.blockSignals(False)

    # Also clear the profile member combo
    self.member_combo.blockSignals(True)
    self.member_combo.clear()
    self.member_combo.addItem("Refreshing...", None)
    self.member_combo.setEnabled(False)
    self.member_combo.blockSignals(False)

    # Reload members using the existing worker
    self.load_data_async()


class LoanWindow(QMainWindow):
    def __init__(self, parent=None, current_user=None):
        super().__init__()

        self.current_user = current_user

        self.setWindowTitle("Loan Management Window")
        self.setWindowIcon(QIcon(resource_path("icons/lo1.ico")))

        # self.setup_ui()
        self.setup_ui()
        QTimer.singleShot(0, self.load_data_async)
        self.resize(900, 520)
        self.raise_()
        # self.activateWindow()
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
        def create_icon(
            icon_path,
            tooltip,
            label_text,
            callback=None,
            menu_actions: list | None = None,
            size: int = 30,
        ):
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
                ("View Loans", self.view_all_loans_dialog),
            ],
            size=52,
        )

        style = QApplication.style()
        refresh_icon = style.standardIcon(QStyle.SP_BrowserReload)
        refresh_widget = create_icon(
            icon_path=refresh_icon,
            tooltip="Refresh Window",
            label_text="Refresh",
            callback=lambda: refresh_members(self),
        )

        exit_widget = create_icon(
            resource_path("icons/logout.ico"),
            "Exit",
            "Exit",
            callback=lambda: exit_window(self),
            size=30,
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
        self.Apply.setStyleSheet(
            "background-color: #20b2aa; color: white; font-weight: bold; border-radius: 16px"
        )
        self.Apply.setFixedSize(btn_size)

        self.viewloans = QPushButton("View Loans")
        self.viewloans.setStyleSheet(
            "background-color: #9370db; color: white; font-weight: bold; border-radius: 16px"
        )
        self.viewloans.setFixedSize(btn_size)

        self.importloans = QPushButton("Import Loans")
        self.importloans.setStyleSheet(
            "background-color: #008080; color: white; font-weight: bold; border-radius: 16px"
        )
        self.importloans.setFixedSize(btn_size)

        self.massloans = QPushButton("Mass Loans")
        self.massloans.setStyleSheet(
            "background-color: #808000; color: white; font-weight: bold; border-radius: 16px"
        )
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
        self.memberloan_combo.setEditable(False)  # ✅ user can’t type directly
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
        self.member_combo.setEditable(False)  # ✅ user cannot type directly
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

        # for sno, m in members.items():
        #     name, company_name, payroll = m

        #     self.memberloan_combo.addItem(name, sno)  # ✅ store ID
        #     self.member_combo.addItem(name, sno)
        for item in data.get("members", []):
            sno = item[0]
            name = item[1]
            self.memberloan_combo.addItem(name, sno)  # ✅ store ID
            self.member_combo.addItem(name, sno)

    def on_member_selected(self):
        sno = self.memberloan_combo.currentData()

        if not sno:
            self.loan_table.setRowCount(0)
            return
        print("SELECTED INDEX:", self.memberloan_combo.currentIndex())
        print("SELECTED TEXT:", self.memberloan_combo.currentText())
        print("SELECTED DATA:", repr(self.memberloan_combo.currentData()))
        # stop previous worker if running
        if hasattr(self, "detail_worker") and self.detail_worker.isRunning():
            self.detail_worker.terminate()

        self.detail_worker = MemberLoanDetailWorker(sno)
        self.detail_worker.finished.connect(self.apply_member_loan_data)
        self.detail_worker.start()

    def apply_member_loan_data(self, data):
        loans = data["loans"]
        # totals = data["totals"]

        print("LOANS RECEIVED:", len(loans))

        # -------------------------
        # 1. Populate loan table
        # -------------------------
        self.loan_table.setRowCount(len(loans))

        for row, loan in enumerate(loans):
            self.loan_table.setItem(row, 0, QTableWidgetItem(str(loan["Loan_no"])))
            self.loan_table.setItem(row, 1, QTableWidgetItem(f"{loan['Loan_Amt']:.2f}"))
            self.loan_table.setItem(
                row, 2, QTableWidgetItem(f"{loan['Remaining']:.2f}")
            )

        # -------------------------
        # 2. Update summary labels
        # -------------------------
        # contrib = totals.get("contributions", 0)
        # loans_amt = totals.get("loan_balance", 0)
        # guaranteed = totals.get("guaranteed", 0)

        # free_amt = max(0, contrib - loans_amt - guaranteed)

        # self.total_contributions_label.setText(f"{contrib:,.2f}")
        # self.total_loans_label.setText(f"{loans_amt:,.2f}")
        # self.total_guaranteed_label.setText(f"{guaranteed:,.2f}")
        # self.free_amount_label.setText(f"{free_amt:,.2f}")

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
        # dialog = LoanImportWidget(parent=main_window)
        dialog = LoanImportWidget(
            parent=main_window, current_user=main_window.current_user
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

    def open_add_member_loan_dialog(self):
        # --- Check if dialog already exists ---
        main_window = self.window()
        existing_sub = getattr(main_window, "_loan_dialog_sub", None)

        if existing_sub and not existing_sub.isHidden():
            # Already open — bring it to the front
            existing_sub.showNormal()  # restore if minimized
            existing_sub.raise_()  # bring on top
            existing_sub.activateWindow()  # focus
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
            existing_sub.showNormal()  # restore if minimized
            existing_sub.raise_()  # bring on top
            existing_sub.activateWindow()  # focus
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
            parent=self, conn=self.conn, user=self.current_user  # or get_connection()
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

    def view_all_loans_dialog(self):
        # print("DEBUG current_user in caller:", self.current_user)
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
