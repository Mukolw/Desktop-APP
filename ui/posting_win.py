import calendar
from PyQt5 import sip
from PyQt5.QtWidgets import (
    QMainWindow,
    QGroupBox,
    QHeaderView,
    QAction,
    QDialog,
    QMdiSubWindow,
    QWidget,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QHBoxLayout,
    QMessageBox,
    QStackedWidget,
    QSizePolicy,
    QLabel,
    QCheckBox,
    QFileDialog,
    QMenu,
    QToolButton,
    QPushButton,
    QSizePolicy,
    QFormLayout,
    QComboBox,
    QDateEdit,
    QSizePolicy,
)
from PyQt5.QtCore import QDate, QSize, Qt, QTimer
from PyQt5.QtGui import QIcon, QFont, QColor
from decimal import Decimal
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
from ui.workers import PreviewWorker, StartupWorker, MemberService
from ui.posting.post_page import (
    PostTransactionDialog,
    collect_detailed_data,
    collect_summary_data,
    ViewMonthlyPostingWidget,
)
from ui.posting.journal_page import (
    JournalManagerWindow,
)
from ui.posting.post_journal_page import PostJournalWindow
from db_connection_b2k import get_connection
from ui.resources import resource_path, make_qicon
from ui.styles import DATEEDIT_CALENDAR_STYLE, apply_styles
from services.posting_service import save_selected_postings, load_monthly_postings


def exit_window(self):
    # Close the parent QMdiSubWindow
    mdi_subwindow = self.parentWidget()  # This is the QMdiSubWindow
    if mdi_subwindow:
        mdi_subwindow.close()


class ExportPreviewDialog(QDialog):
    def __init__(self, parent, title, grouped_data, columns):
        super().__init__(parent)
        self.setWindowTitle(f"Preview – {title}")
        self.resize(900, 600)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.grouped_data = grouped_data  # list of {company, rows}
        self.columns = columns  # visible table columns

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
            # self.table.setItem(current_row, 0, QTableWidgetItem(block["company"]))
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
                    self.table.setItem(
                        current_row, col_idx, QTableWidgetItem(str(value))
                    )
                    # Add numeric values to total
                    if h in ["Total Amount", "Amount"]:
                        try:
                            company_total += float(value)
                        except:
                            pass
                current_row += 1

            # Company total row
            # self.table.setItem(current_row, 0, QTableWidgetItem("TOTAL"))
            item = QTableWidgetItem("TOTAL")
            item.setBackground(QColor("#dff9fb"))
            item.setFont(QFont("Arial", 10, QFont.Bold))
            self.table.setItem(current_row, 0, item)
            amount_col = (
                self.columns.index("Total Amount")
                if "Total Amount" in self.columns
                else self.columns.index("Amount")
            )
            self.table.setItem(
                current_row, amount_col, QTableWidgetItem(str(company_total))
            )
            grand_total += company_total
            current_row += 1

            # Blank line
            current_row += 1

        # Grand total row
        # self.table.setItem(current_row, 0, QTableWidgetItem("GRAND TOTAL"))
        item = QTableWidgetItem("GRAND TOTAL")
        item.setBackground(QColor("#2c3e50"))
        item.setForeground(QColor("white"))
        item.setFont(QFont("Arial", 11, QFont.Bold))
        self.table.setItem(current_row, 0, item)
        amount_col = (
            self.columns.index("Total Amount")
            if "Total Amount" in self.columns
            else self.columns.index("Amount")
        )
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

            amount_col = (
                self.columns.index("Total Amount") + 1
                if "Total Amount" in self.columns
                else self.columns.index("Amount") + 1
            )

            ws.cell(row=current_row, column=amount_col, value=company_total)

            grand_total += company_total
            current_row += 2  # blank line

        # Grand total row
        ws.cell(row=current_row, column=1, value="GRAND TOTAL")

        amount_col = (
            self.columns.index("Total Amount") + 1
            if "Total Amount" in self.columns
            else self.columns.index("Amount") + 1
        )

        ws.cell(row=current_row, column=amount_col, value=grand_total)

        wb.save(path)

        QMessageBox.information(
            self, "Saved", f"Excel exported successfully to:\n{path}"
        )

    # --- Save as PDF ---

    def save_pdf(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save PDF File", "", "PDF Files (*.pdf)"
        )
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
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 1), (-1, 1), colors.lightgrey),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                    ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
                    (
                        "SPAN",
                        (0, 0),
                        (len(self.columns) - 1, 0),
                    ),  # span title across columns
                    ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ]
            )
        )

        elements.append(t)
        pdf.build(elements)
        QMessageBox.information(self, "Saved", f"PDF exported successfully to:\n{path}")


class PostingWindow(QMainWindow):
    def __init__(self, parent=None, current_user=None):
        super().__init__()
        self.current_user = None

        self.setWindowTitle("Monthly Deposits")
        self.resize(900, 600)
        self.member_map = {}
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))

        # self.conn = get_connection()
        self._startup_done = {"members": False, "ledgers": False}
        self.setup_ui()

        self.checked_rows = set()
        QTimer.singleShot(0, self.load_background_data)
        # QTimer.singleShot(50, apply_styles(self))

        self.cache = {"members": {}, "ledgers": {}, "banks": [], "companies": []}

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
        def create_icon(
            icon_path, tooltip, label_text, callback=None, menu_actions=None
        ):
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
        icons_layout.addWidget(
            create_icon(
                resource_path("icons/contr.ico"),
                "Deposits",
                "Deposits",
                menu_actions=[
                    ("View Monthly Deposits", self.open_view_page),
                    ("View Journals", self.open_view_journals),
                    # , lambda: self.stacked.setCurrentWidget(self.view_page)),
                    # ("View Journals", lambda: self.stacked.setCurrentWidget(self.journal_viewer_page))
                ],
            )
        )

        # Expenses/Income menu (uses menu_actions)
        icons_layout.addWidget(
            create_icon(
                resource_path("icons/led2.ico"),
                "Post Jounal window",
                "Post Journal",
                menu_actions=[("Post Journal", self.open_post_journal_window)],
            )
        )

        # Exit icon (simple button)
        icons_layout.addWidget(
            create_icon(
                resource_path("icons/logout.ico"),
                "Exit",
                "Exit",
                callback=lambda: exit_window(self),
            )
        )

        # ----- Monthly Posting Page -----
        posting_widget = QWidget()
        posting_layout = QVBoxLayout(posting_widget)
        posting_layout.setSpacing(12)
        posting_layout.setContentsMargins(12, 12, 12, 12)

        # --- Top part: Table and top buttons ---
        top_widget = QWidget()
        top_layout = QVBoxLayout(top_widget)
        top_layout.setContentsMargins(0, 0, 0, 0)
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
        middle_layout.setContentsMargins(0, 0, 0, 0)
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
        bottom_layout.setContentsMargins(0, 0, 0, 0)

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
        self.cat_combo.addItems(
            ["All", "Loan Repay", "Contribution", "Share Capital", "Entry Fee"]
        )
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
        # summary_layout.addRow("Total Share Capital:", self.total_sharecap_label)

        # Add summary to your bottom layout (e.g., bottom_right panel)
        bottom_layout.addWidget(summary_group)

        bottom_layout.setStretch(0, 1)
        bottom_layout.setStretch(1, 1)
        posting_layout.addWidget(bottom_widget, stretch=2)

        # ----- Signals -----

        self.load_btn.clicked.connect(self.load_data)
        self.select_all_cb.stateChanged.connect(self.toggle_all_rows)
        self.save_btn.clicked.connect(
            lambda: save_selected_postings(self, self.table, self.date_edit)
        )
        self.clear_btn.clicked.connect(lambda: self.table.setRowCount(0))

        self.reset_after_save()
        # Add posting page to stacked
        self.stacked.addWidget(posting_widget)  # index 0

        # ----- Other pages remain the same -----
        self.view_page = None
        self.journal_viewer_page = None
        # self.stacked.addWidget(self.get_view_page())
        # self.stacked.addWidget(self.get_journal_view_page())

        # ----- Final layout -----
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(icons_widget)
        main_layout.addWidget(self.stacked)

        container = QWidget()
        container.setLayout(main_layout)
        container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCentralWidget(container)

    def open_view_page(self):
        if self.view_page is None:
            self.view_page = ViewMonthlyPostingWidget()
            self.stacked.addWidget(self.view_page)

        self.stacked.setCurrentWidget(self.view_page)

    def open_view_journals(self):
        if self.journal_viewer_page is None:
            self.journal_viewer_page = JournalManagerWindow()
            self.stacked.addWidget(self.journal_viewer_page)

        self.stacked.setCurrentWidget(self.journal_viewer_page)

    def load_background_data(self):
        self.member_worker = StartupWorker()
        self.member_worker.finished.connect(self.on_startup_loaded)
        self.member_worker.start()

    def on_startup_loaded(self, data):
        self.member_map = data["members"]

        for ledger in data["ledgers"]:
            self.debit_account_combo.addItem(ledger)

        self.setEnabled(True)

    def update_summary(self, transactions):
        total_contrib = sum(
            t["amount"] for t in transactions if t["desc"] == "Contribution"
        )
        total_entry_fee = sum(
            t["amount"] for t in transactions if t["desc"] == "Entry Fee"
        )
        total_loan = sum(t["amount"] for t in transactions if t["desc"] == "Loan Repay")
        total_sharecap = sum(
            t["amount"] for t in transactions if t["desc"] == "Share Capital"
        )

        self.total_contrib_label.setText(f"{total_contrib:,.2f}")
        self.total_entry_fee_label.setText(f"{total_entry_fee:,.2f}")
        self.total_loan_label.setText(f"{total_loan:,.2f}")
        self.total_sharecap_label.setText(f"{total_sharecap:,.2f}")

    def open_posting_dialog(self):
        conn = get_connection()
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

        # dialog = PostTransactionDialog(main_window)
        dialog = PostTransactionDialog(
            parent=main_window,
            # conn=get_connection(),  # or self.conn if you already have it
            conn=conn,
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
        post_journal_widget = PostJournalWindow(
            parent=main_window, current_user=main_window.current_user
        )
        subwindow = mdi_area.addSubWindow(post_journal_widget)
        subwindow.setWindowTitle("Post Journal Entries")
        subwindow.resize(900, 800)

        # Prevent PyQt from auto-deleting the widget when closed
        subwindow.setAttribute(Qt.WA_DeleteOnClose, False)

        # When user closes, hide instead of delete
        post_journal_widget.destroyed.connect(
            lambda: setattr(main_window, "post_journal_subwindow", None)
        )
        subwindow.show()

        # Keep a valid reference
        main_window.post_journal_subwindow = subwindow

    def load_members_cache(self):
        conn = self.conn
        try:
            self.member_map = MemberService.get_members(conn)
        finally:
            conn.close()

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
            columns=columns,
        )
        dlg.exec_()

    def preview_detailed(self):
        # grouped_data, err = collect_detailed_data(self.table, get_member_info)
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
            title=grouped_data["title"],  # use the title from the data
            grouped_data=grouped_data["groups"],  # only the list of company groups
            columns=columns,
        )
        dlg.exec_()

    def load_data(self):
        load_monthly_postings(self, self.cat_combo.currentText())
        self.attach_checkbox_signals()  # 👈 ADD THIS

    def attach_checkbox_signals(self):
        # self.select_all_cb.clear()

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
        # chk.stateChanged.connect(self.on_row_checkbox_changed)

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
