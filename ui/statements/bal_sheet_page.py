import sys, os, tempfile, datetime, traceback, pymysql.cursors, webbrowser, shutil
import datetime
from PyQt5.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QFileDialog,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QWidget,
    QDateEdit,
    QLabel,
    QHeaderView,
)
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine
from decimal import Decimal
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.pagesizes import A4
from openpyxl import Workbook

QtWebEngine.initialize()
from PyQt5.QtCore import QDate, Qt, QUrl
from PyQt5.QtGui import QFont, QBrush, QIcon, QColor
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from PyQt5.QtWebEngineWidgets import QWebEngineView

from datetime import date, datetime


from db_connection_b2k import get_connection
from services.statement_service import (
    get_current_sacco,
    get_default_download_path,
    NumberedCanvas,
)
from ui.styles import DATEEDIT_CALENDAR_STYLE
from ui.resources import resource_path


class BalanceSheetWindow(QWidget):
    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user

        self.net_profit = Decimal("0.00")
        self.setWindowTitle("Balance Sheet")
        # self.setMinimumSize(1000, 600)
        self.resize(950, 700)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self._setup_ui()
        self.load_balance_sheet()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        conn = get_connection()
        my_sacco = get_current_sacco(conn)

        # --- SACCO title at top ---
        sacco_title = QLabel(
            f"{my_sacco.name}\n{my_sacco.address}\nReg No: {my_sacco.reg_no}"
        )
        sacco_title.setStyleSheet(
            "font-size: 18px; font-weight: bold; text-align: center; margin-bottom: 10px;"
        )
        sacco_title.setAlignment(Qt.AlignCenter)
        layout.addWidget(sacco_title)

        # --- Report title under SACCO name ---
        report_title = QLabel("Balance Sheet Report")
        report_title.setStyleSheet(
            "font-size: 16px; font-weight: bold; margin-bottom: 10px;"
        )
        report_title.setAlignment(Qt.AlignCenter)
        layout.addWidget(report_title)

        # --- Date filter row ---
        filter_row = QHBoxLayout()

        # Label + Date
        filter_row.addWidget(QLabel("Financial Position as at:"))

        self.to_date = QDateEdit(QDate.currentDate())
        self.to_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        self.to_date.setCalendarPopup(True)
        self.to_date.setFixedHeight(28)
        filter_row.addWidget(self.to_date)

        filter_row.addStretch()  # push buttons right

        # ===== Buttons =====
        btn_group = QHBoxLayout()
        btn_group.setSpacing(10)

        self.refresh_btn = QPushButton("🔄 Refresh")
        self.refresh_btn.clicked.connect(self.load_balance_sheet)

        self.export_exl_btn = QPushButton("📊 Export")
        self.export_exl_btn.clicked.connect(self.export_to_excel)

        self.export_pdf_btn = QPushButton("👁️ Preview")
        self.export_pdf_btn.clicked.connect(self.preview_bal_sheet_pdf)

        # Styles
        self.refresh_btn.setStyleSheet("""
            QPushButton {
                background-color: #3498db;
                color: white;
                padding: 6px 12px;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
        """)

        self.export_exl_btn.setStyleSheet("""
            QPushButton {
                background-color: #27ae60;
                color: white;
                padding: 6px 12px;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #1e8449;
            }
        """)

        self.export_pdf_btn.setStyleSheet("""
            QPushButton {
                background-color: #8e44ad;
                color: white;
                padding: 6px 12px;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #6c3483;
            }
        """)

        btn_group.addWidget(self.refresh_btn)
        btn_group.addWidget(self.export_exl_btn)
        btn_group.addWidget(self.export_pdf_btn)

        filter_row.addLayout(btn_group)

        # ✅ ADD to main layout
        layout.addLayout(filter_row)

        self.table = QTableWidget(0, 3)
        self.table.setColumnWidth(0, 60)  # No column
        self.table.setColumnWidth(1, 400)  # Account column
        self.table.setColumnWidth(2, 300)  # Amount column
        self.table.setHorizontalHeaderLabels(["No.", "Account", "Amount"])
        self.table.verticalHeader().setVisible(False)
        # self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setShowGrid(True)
        self.table.verticalHeader().setDefaultSectionSize(40)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)  # User can drag
        layout.addWidget(self.table)

        # Totals: simplified — only two labels (Assets on left, Liabilities on right)
        total_layout = QHBoxLayout()
        # Left side: Total Assets label
        self.total_assets_lbl = QLabel("Total Assets: 0.00")
        self.total_assets_lbl.setStyleSheet("font-weight:bold;")
        total_layout.addWidget(self.total_assets_lbl, alignment=Qt.AlignLeft)

        total_layout.addStretch()

        # Right side: Total Liabilities label
        self.total_liab_lbl = QLabel("Total Liabilities: 0.00")
        self.total_liab_lbl.setStyleSheet("font-weight:bold;")
        total_layout.addWidget(self.total_liab_lbl, alignment=Qt.AlignRight)

        layout.addLayout(total_layout)

    # Heuristics to classify current vs non-current by name/type
    def _is_current_asset(self, ledger_name: str, ledger_type: str) -> bool:
        name = (ledger_name or "").lower()
        ledger_type = (ledger_type or "").lower()
        keywords = [
            "cash",
            "bank",
            "current",
            "receivable",
            "receivables",
            "debtor",
            "inventory",
            "stock",
            "prepaid",
        ]
        if ledger_type in ("bank", "company", "debtor"):
            return True
        return any(k in name for k in keywords)

    def _is_current_liability(self, ledger_name: str, ledger_type: str) -> bool:
        name = (ledger_name or "").lower()
        ledger_type = (ledger_type or "").lower()
        keywords = [
            "current",
            "payable",
            "accrued",
            "overdraft",
            "creditor",
            "tax",
            "vat",
            "due",
        ]
        if ledger_type == "liability" and any(k in name for k in keywords):
            return True
        # common bank overdraft treated as current
        if "overdraft" in name or ledger_type == "bank":
            return True
        return any(k in name for k in keywords)

    def _append_totals_row(
        self, table: QTableWidget, total: Decimal, label: str = "TOTAL"
    ):
        """
        Append a bold, gray totals row to `table`. This row is intended as a visual footer
        and will be skipped by exports (table_to_rows checks for a 'TOTAL' prefix).
        """
        row_idx = table.rowCount()
        table.insertRow(row_idx)
        total_label = QTableWidgetItem(label)
        font = total_label.font()
        font.setBold(True)
        total_label.setFont(font)
        total_label.setTextAlignment(Qt.AlignCenter | Qt.AlignVCenter)
        total_label.setBackground(QBrush(Qt.lightGray))
        table.setItem(row_idx, 0, total_label)

        total_item = QTableWidgetItem(f"{total:,.2f}")
        total_item.setFont(font)
        total_item.setTextAlignment(Qt.AlignCenter | Qt.AlignVCenter)
        total_item.setBackground(QBrush(Qt.lightGray))
        table.setItem(row_idx, 1, total_item)

    def export_to_excel(self):
        my_sacco = get_current_sacco()
        if not hasattr(self, "table") or self.table.rowCount() == 0:
            QMessageBox.warning(self, "Export", "No data to export.")
            return

        today_str = datetime.now().strftime("%Y-%m-%d")
        report_title = "Balance Sheet"
        date_range = f"As at {self.to_date.date().toString('yyyy-MM-dd')}"

        default_path = get_default_download_path(f"Balance Sheet - {today_str}.xlsx")
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Export Balance Sheet", default_path, "Excel Files (*.xlsx)"
        )
        if not file_path:
            return
        if not file_path.lower().endswith(".xlsx"):
            file_path += ".xlsx"

        try:
            wb = Workbook()
            ws = wb.active
            ws.title = "Balance Sheet"

            # --- SACCO Name & Report Info ---
            ws.append([my_sacco.name])
            ws.append([f"{report_title}"])
            ws.append([f"Period: {date_range}"])
            ws.append([f"Printed on: {today_str}"])
            ws.append([])  # empty row
            ws.append(["No.", "Account", "Amount"])  # table headers

            # --- Table data ---
            for r in range(self.table.rowCount()):
                row_data = []
                for c in range(self.table.columnCount()):
                    item = self.table.item(r, c)
                    val = item.text() if item else ""
                    # strip commas from amounts
                    if c == 2 and val != "":
                        val = val.replace(",", "")
                    row_data.append(val)
                ws.append(row_data)

            # Adjust column widths
            for col in ws.columns:
                max_length = max(
                    len(str(cell.value)) if cell.value else 0 for cell in col
                )
                ws.column_dimensions[col[0].column_letter].width = max_length + 2

            wb.save(file_path)
            QMessageBox.information(
                self,
                "Exported",
                f"Balance Sheet exported successfully to:\n{file_path}",
            )
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export:\n{e}")

    def load_balance_sheet(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)

        # from_date = self.from_date.date().toString("yyyy-MM-dd")
        to_date = self.to_date.date().toString("yyyy-MM-dd")
        account_counter = 1

        # data = self.get_trial_balance_data_from_db(from_date=from_date, to_date=to_date)
        data = self.get_trial_balance_data_from_db(to_date=to_date)

        self.table.setRowCount(0)

        totals = {
            "current_asset": Decimal("0.00"),
            "noncurrent_asset": Decimal("0.00"),
            "current_liab": Decimal("0.00"),
            "noncurrent_liab": Decimal("0.00"),
        }

        def add_total(label, amount):
            row = self.table.rowCount()
            self.table.insertRow(row)

            font = QFont()
            font.setBold(True)

            lbl = QTableWidgetItem(label)
            lbl.setFont(font)

            amt = QTableWidgetItem(f"{amount:,.2f}")
            amt.setFont(font)
            amt.setTextAlignment(Qt.AlignCenter | Qt.AlignVCenter)

            lbl.setBackground(QColor("#F5F5F5"))
            amt.setBackground(QColor("#F5F5F5"))

            self.table.setItem(row, 1, lbl)
            self.table.setItem(row, 2, amt)

        def add_row(name, amount):
            nonlocal account_counter

            row = self.table.rowCount()
            self.table.insertRow(row)

            num = QTableWidgetItem(str(account_counter))
            num.setTextAlignment(Qt.AlignCenter)

            acc = QTableWidgetItem("    " + name)

            amt = QTableWidgetItem(f"{amount:,.2f}")
            amt.setTextAlignment(Qt.AlignCenter | Qt.AlignVCenter)

            self.table.setItem(row, 0, num)
            self.table.setItem(row, 1, acc)
            self.table.setItem(row, 2, amt)

            account_counter += 1

        def add_section(title):
            row = self.table.rowCount()
            self.table.insertRow(row)

            item = QTableWidgetItem(title)
            font = QFont()
            font.setBold(True)
            item.setFont(font)

            item.setBackground(QColor("#E8E8E8"))
            item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)

            self.table.setItem(row, 1, item)

        # ===================== CURRENT ASSETS =====================
        section_start = self.table.rowCount()
        add_section("CURRENT ASSETS")
        section_has_rows = False

        for entry in data:
            if entry["ledger_type"] == "Asset" and self._is_current_asset(
                entry["ledger_name"], entry["ledger_type"]
            ):
                bal = abs(Decimal(entry["balance"]))

                if bal.quantize(Decimal("0.01")) == Decimal("0.00"):
                    continue

                section_has_rows = True
                totals["current_asset"] += bal
                add_row(entry["ledger_name"], bal)

        if section_has_rows:
            add_total("Total Current Assets", totals["current_asset"])
        else:
            self.table.removeRow(section_start)

        # ===================== NON-CURRENT ASSETS =====================
        section_start = self.table.rowCount()
        add_section("NON-CURRENT ASSETS")
        section_has_rows = False

        for entry in data:
            if entry["ledger_type"] == "Asset" and not self._is_current_asset(
                entry["ledger_name"], entry["ledger_type"]
            ):
                bal = abs(Decimal(entry["balance"]))

                if bal.quantize(Decimal("0.01")) == Decimal("0.00"):
                    continue

                section_has_rows = True
                totals["noncurrent_asset"] += bal
                add_row(entry["ledger_name"], bal)

        if section_has_rows:
            add_total("Total Non-Current Assets", totals["noncurrent_asset"])
        else:
            self.table.removeRow(section_start)

        total_assets = totals["current_asset"] + totals["noncurrent_asset"]
        add_total("TOTAL ASSETS", total_assets)

        # ===================== LIABILITIES =====================
        liability_section_start = self.table.rowCount()
        liability_has_rows = False

        # -------- CURRENT LIABILITIES --------
        section_start = self.table.rowCount()
        add_section("CURRENT LIABILITIES")
        section_has_rows = False

        for entry in data:
            if entry["ledger_type"] in (
                "Liability",
                "Equity",
            ) and self._is_current_liability(
                entry["ledger_name"], entry["ledger_type"]
            ):
                bal = abs(Decimal(entry["balance"]))

                if bal.quantize(Decimal("0.01")) == Decimal("0.00"):
                    continue

                section_has_rows = True
                liability_has_rows = True
                totals["current_liab"] += bal
                add_row(entry["ledger_name"], bal)

        if section_has_rows:
            add_total("Total Current Liabilities", totals["current_liab"])
        else:
            self.table.removeRow(section_start)

        # -------- NON-CURRENT LIABILITIES --------
        section_start = self.table.rowCount()
        add_section("NON-CURRENT LIABILITIES")
        section_has_rows = False

        retained_earnings_ledger_balance = Decimal("0.00")

        for entry in data:
            if entry["ledger_type"] in (
                "Liability",
                "Equity",
            ) and not self._is_current_liability(
                entry["ledger_name"], entry["ledger_type"]
            ):

                balance = Decimal(entry["balance"])

                # Capture retained earnings ledger only
                if entry["ledger_name"].strip().lower() == "retained earnings":
                    retained_earnings_ledger_balance = balance
                    continue

                bal = abs(balance)

                if bal.quantize(Decimal("0.01")) == Decimal("0.00"):
                    continue

                section_has_rows = True
                liability_has_rows = True
                totals["noncurrent_liab"] += bal
                add_row(entry["ledger_name"], bal)

        # Combine retained earnings ledger + net profit
        # net_profit = Decimal(self.compute_net_profit(from_date=from_date, to_date=to_date))
        net_profit = Decimal(self.compute_net_profit(to_date=to_date))
        final_retained_earnings = retained_earnings_ledger_balance + net_profit

        if final_retained_earnings.quantize(Decimal("0.01")) != Decimal("0.00"):
            section_has_rows = True
            liability_has_rows = True
            totals["noncurrent_liab"] += abs(final_retained_earnings)
            add_row("Retained Earnings", abs(final_retained_earnings))

        if section_has_rows:
            add_total("Total Non-Current Liabilities", totals["noncurrent_liab"])
        else:
            self.table.removeRow(section_start)

        # -------- TOTAL LIABILITIES --------
        if liability_has_rows:
            total_liabilities = totals["current_liab"] + totals["noncurrent_liab"]
            add_total("TOTAL LIABILITIES", total_liabilities)
        else:
            self.table.setRowCount(liability_section_start)
            total_liabilities = Decimal("0.00")

        # ===================== FINAL CHECK =====================
        self.total_assets_lbl.setText(f"TOTAL ASSETS: {total_assets:,.2f}")
        self.total_liab_lbl.setText(f"TOTAL LIABILITIES: {total_liabilities:,.2f}")

        if total_assets.quantize(Decimal("0.01")) != total_liabilities.quantize(
            Decimal("0.01")
        ):
            self.total_assets_lbl.setStyleSheet("color:red; font-weight:bold;")
            self.total_liab_lbl.setStyleSheet("color:red; font-weight:bold;")
        else:
            self.total_assets_lbl.setStyleSheet("color:green; font-weight:bold;")
            self.total_liab_lbl.setStyleSheet("color:green; font-weight:bold;")

    def get_trial_balance_data_from_db(
        self, from_date: str = None, to_date: str = None
    ):
        """Fetch trial balance data directly from database, optionally filtered by date range."""
        conn = get_connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cursor:
                # Build conditional JOIN filter for cashbook date range
                date_filter = ""
                params = []
                if to_date:
                    date_filter = "AND cb.tx_date <= %s"
                    params.extend([to_date])

                sql = f"""
                    SELECT 
                        l.ledger_id,
                        l.ledger_name,
                        l.ledger_type,
                        COALESCE(SUM(CASE WHEN cb.debit_ledger_id = l.ledger_id THEN cb.debit_amount ELSE 0 END), 0) AS total_debit,
                        COALESCE(SUM(CASE WHEN cb.credit_ledger_id = l.ledger_id THEN cb.credit_amount ELSE 0 END), 0) AS total_credit
                    FROM ledgers l
                    LEFT JOIN cashbook cb 
                        ON (cb.debit_ledger_id = l.ledger_id OR cb.credit_ledger_id = l.ledger_id)
                        {date_filter}
                    GROUP BY l.ledger_id, l.ledger_name, l.ledger_type
                    ORDER BY l.ledger_type, l.ledger_name;
                """
                cursor.execute(sql, params)
                rows = cursor.fetchall()

                # --- Fetch total loan interest for Income ledgers (kept as before, optionally filtered) ---
                loan_int_sql = "SELECT COALESCE(SUM(loan_interest),0) AS loan_interest_total FROM loan_repayment"
                loan_params = []
                if to_date:
                    loan_int_sql += " WHERE repayment_date <= %s"
                    loan_params = [to_date]
                cursor.execute(loan_int_sql, tuple(loan_params))
                loan_interest_total = Decimal(
                    str(cursor.fetchone()["loan_interest_total"] or 0)
                )

            data = []
            for r in rows:
                ledger_name = r["ledger_name"]
                ledger_type = r["ledger_type"]
                debit = Decimal(str(r["total_debit"]))
                credit = Decimal(str(r["total_credit"]))

                if ledger_type == "Income":
                    balance = credit - debit
                elif ledger_type in ("Liability", "Equity"):
                    balance = credit - debit
                else:
                    balance = debit - credit

                data.append(
                    {
                        "ledger_name": ledger_name,
                        "ledger_type": ledger_type,
                        "debit": debit,
                        "credit": credit,
                        "balance": balance,
                    }
                )

            return data

        finally:
            conn.close()

    def compute_net_profit(self, from_date: str = None, to_date: str = None):
        """
        Compute net profit/loss from the database optionally for a date range.
        Income = credits, Expense = debits. If dates are provided the cashbook
        sums are restricted to the range so retained earnings and net profit
        follow the same filter as the balance sheet.
        """
        # Delegate to DB trial-balance generator so ledger-type logic is consistent
        data = self.get_trial_balance_data_from_db(to_date=to_date)

        total_income = sum(
            abs(entry["balance"]) for entry in data if entry["ledger_type"] == "Income"
        )
        total_expense = sum(
            abs(entry["balance"]) for entry in data if entry["ledger_type"] == "Expense"
        )

        return total_income - total_expense

    def preview_bal_sheet_pdf(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)

        if not hasattr(self, "table") or self.table.rowCount() == 0:
            QMessageBox.warning(self, "Print", "No data to print.")
            return

        # --- Dates ---
        report_title = "BALANCE SHEET"
        date_range = f"As at {self.to_date.date().toString('dd-MMM-yyyy')}"

        # --- Temp PDF ---
        try:
            tmp_fd, filename = tempfile.mkstemp(suffix=".pdf")
            os.close(tmp_fd)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not create temporary file: {e}")
            return

        try:
            # --- Document Configuration ---
            doc = SimpleDocTemplate(
                filename,
                pagesize=A4,
                leftMargin=20 * mm,  # Balanced enterprise margins
                rightMargin=20 * mm,
                topMargin=20 * mm,
                bottomMargin=35 * mm,
            )

            styles = getSampleStyleSheet()
            elements = []

            # --- Premium Corporate Palettes ---
            PRIMARY_COLOR = colors.HexColor("#1E293B")  # Deep Slate
            SECONDARY_COLOR = colors.HexColor("#475569")  # Muted Slate
            BORDER_COLOR = colors.HexColor("#E2E8F0")  # Soft Grey
            ROW_ALT_COLOR = colors.HexColor("#F8FAFC")  # Zebra striping

            sacco_title_style = ParagraphStyle(
                name="SaccoTitle",
                parent=styles["Normal"],
                fontName="Helvetica-Bold",
                fontSize=14,
                leading=16,
                textColor=PRIMARY_COLOR,
            )
            sacco_sub_style = ParagraphStyle(
                name="SaccoSub",
                parent=styles["Normal"],
                fontName="Helvetica",
                fontSize=9,
                leading=11,
                textColor=SECONDARY_COLOR,
            )
            doc_title_style = ParagraphStyle(
                name="DocTitle",
                parent=styles["Normal"],
                alignment=2,  # Right aligned
                fontName="Helvetica-Bold",
                fontSize=16,
                leading=18,
                textColor=PRIMARY_COLOR,
            )
            cell_style_left = ParagraphStyle(
                name="CellLeft",
                parent=styles["Normal"],
                fontName="Helvetica",
                fontSize=8.5,
                leading=12,
                textColor=PRIMARY_COLOR,
            )
            cell_style_right = ParagraphStyle(
                name="CellRight",
                parent=styles["Normal"],
                alignment=2,
                fontName="Helvetica",
                fontSize=8.5,
                leading=12,
                textColor=PRIMARY_COLOR,
            )
            cell_style_bold_left = ParagraphStyle(
                name="CellBoldLeft",
                parent=styles["Normal"],
                fontName="Helvetica-Bold",
                fontSize=9,
                leading=13,
                textColor=PRIMARY_COLOR,
            )
            cell_style_bold_right = ParagraphStyle(
                name="CellBoldRight",
                parent=styles["Normal"],
                alignment=2,
                fontName="Helvetica-Bold",
                fontSize=9,
                leading=13,
                textColor=PRIMARY_COLOR,
            )
            cell_style_header_left = ParagraphStyle(
                name="CellHeaderLeft",
                parent=styles["Normal"],
                fontName="Helvetica-Bold",
                fontSize=9,
                leading=12,
                textColor=colors.white,
            )
            cell_style_header_right = ParagraphStyle(
                name="CellHeaderRight",
                parent=styles["Normal"],
                alignment=2,
                fontName="Helvetica-Bold",
                fontSize=9,
                leading=12,
                textColor=colors.white,
            )

            # --- 1. Split-Column Header Setup ---
            header_left = [
                Paragraph(my_sacco.name.upper(), sacco_title_style),
                Spacer(1, 3),
                Paragraph(f"Reg No: {my_sacco.reg_no}", sacco_sub_style),
                Paragraph(f"Address: {my_sacco.address}", sacco_sub_style),
            ]
            header_right = [
                Paragraph(report_title, doc_title_style),
                Spacer(1, 4),
                Paragraph(
                    f"<b>{date_range}</b>",
                    ParagraphStyle("RSub", parent=sacco_sub_style, alignment=2),
                ),
            ]

            header_table = Table(
                [[header_left, header_right]],
                colWidths=[doc.width * 0.55, doc.width * 0.45],
            )
            header_table.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                        ("LINEBELOW", (0, 0), (-1, -1), 1.5, PRIMARY_COLOR),
                    ]
                )
            )
            elements.append(header_table)
            elements.append(Spacer(1, 15))

            # --- 2. Table Data Assembly ---
            data = []

            headers = [
                (
                    self.table.horizontalHeaderItem(c).text()
                    if self.table.horizontalHeaderItem(c)
                    else ""
                )
                for c in range(self.table.columnCount())
            ]

            # Wrap table column header text objects
            hdr_row = []
            for c_idx, text in enumerate(headers):
                style = cell_style_header_left if c_idx < 2 else cell_style_header_right
                hdr_row.append(Paragraph(text, style))
            data.append(hdr_row)

            # Process ledger lines dynamically
            for r in range(self.table.rowCount()):
                row_data = []

                # Smart Check: If both code and value are missing, it's a primary group header line (e.g., "ASSETS")
                code_text = (
                    self.table.item(r, 0).text().strip()
                    if self.table.item(r, 0)
                    else ""
                )
                val_text = (
                    self.table.item(r, 2).text().strip()
                    if self.table.item(r, 2)
                    else ""
                )
                is_group_title = code_text == "" and val_text == ""

                # Smart Check: Detect if it is a calculations total row line
                desc_text = (
                    self.table.item(r, 1).text().upper()
                    if self.table.item(r, 1)
                    else ""
                )
                is_total_row = "TOTAL" in desc_text or "SURPLUS" in desc_text

                for c in range(self.table.columnCount()):
                    item = self.table.item(r, c)
                    text = item.text() if item else ""

                    # Apply high-contrast fonts based on data category
                    if is_group_title or is_total_row:
                        style = cell_style_bold_left if c < 2 else cell_style_bold_right
                    else:
                        style = cell_style_left if c < 2 else cell_style_right

                    row_data.append(Paragraph(text, style))
                data.append(row_data)

            # Explicitly balance narrow numbers and code columns vs description strings
            col_widths = [doc.width * 0.12, doc.width * 0.63, doc.width * 0.25]
            table = Table(data, colWidths=col_widths, repeatRows=1, splitByRow=1)

            t_style = TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_COLOR),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("LINEBELOW", (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                ]
            )

            # Apply specific inline structural shading adjustments
            for r_idx in range(1, len(data)):
                orig_row_idx = r_idx - 1
                desc_text = (
                    self.table.item(orig_row_idx, 1).text().upper()
                    if self.table.item(orig_row_idx, 1)
                    else ""
                )
                code_text = (
                    self.table.item(orig_row_idx, 0).text().strip()
                    if self.table.item(orig_row_idx, 0)
                    else ""
                )
                val_text = (
                    self.table.item(orig_row_idx, 2).text().strip()
                    if self.table.item(orig_row_idx, 2)
                    else ""
                )

                if "TOTAL" in desc_text:
                    # Add highlighting backgrounds under operational balance metrics
                    t_style.add("BACKGROUND", (0, r_idx), (-1, r_idx), ROW_ALT_COLOR)
                    t_style.add("LINEABOVE", (0, r_idx), (-1, r_idx), 1, PRIMARY_COLOR)
                    t_style.add(
                        "LINEBELOW", (0, r_idx), (-1, r_idx), 1.5, PRIMARY_COLOR
                    )
                elif code_text == "" and val_text == "":
                    # Group headers context highlight fill background color
                    t_style.add(
                        "BACKGROUND",
                        (0, r_idx),
                        (-1, r_idx),
                        colors.HexColor("#F1F5F9"),
                    )

            table.setStyle(t_style)
            elements.append(table)

            doc.build(elements, canvasmaker=NumberedCanvas)

            # =========================
            # MODERN PREVIEW DIALOG
            # =========================
            preview_dialog = QDialog(self)
            preview_dialog.setWindowTitle(f"{report_title} Preview")
            preview_dialog.resize(800, 600)

            layout = QVBoxLayout(preview_dialog)

            viewer = QWebEngineView()
            viewer.load(QUrl.fromLocalFile(os.path.abspath(filename)))
            layout.addWidget(viewer)

            # --- Buttons ---
            btn_layout = QHBoxLayout()
            save_btn = QPushButton("Save As")
            print_btn = QPushButton("Print")
            btn_layout.addWidget(save_btn)
            btn_layout.addWidget(print_btn)
            layout.addLayout(btn_layout)

            def save_pdf():
                downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
                datestamp = datetime.datetime.now().strftime("%d_%b_%Y")
                default_filename = f"Balance_Sheet_{datestamp}.pdf"
                initial_path = os.path.join(downloads_path, default_filename)

                path, _ = QFileDialog.getSaveFileName(
                    preview_dialog,
                    "Save Balance Sheet PDF",
                    initial_path,
                    "PDF Files (*.pdf)",
                )

                if path:
                    shutil.copyfile(filename, path)
                    QMessageBox.information(
                        preview_dialog, "Saved", f"Saved to:\n{path}"
                    )

            def print_pdf():
                webbrowser.open(filename)

            save_btn.clicked.connect(save_pdf)
            print_btn.clicked.connect(print_pdf)

            preview_dialog.exec_()

        except Exception as e:
            traceback.print_exc()
            QMessageBox.critical(self, "Printing Error", f"An error occurred: {str(e)}")

        finally:
            try:
                if os.path.exists(filename):
                    os.remove(filename)
            except OSError:
                pass
