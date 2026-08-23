import sys, os, tempfile, datetime, pandas as pd, traceback, pymysql.cursors, webbrowser, shutil
import datetime
from PyQt5.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QVBoxLayout,
    QPushButton,
    QFileDialog,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QWidget,
    QDateEdit,
    QLabel,
    QComboBox,
    QSizePolicy,
    QHeaderView,
)
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine
from openpyxl import Workbook
from openpyxl.styles import Font

QtWebEngine.initialize()
from PyQt5.QtCore import QDate, Qt, QUrl
from PyQt5.QtGui import (
    QFont,
    QIcon,
)
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine

from reportlab.lib.enums import TA_CENTER, TA_LEFT

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet


from reportlab.lib.pagesizes import A4, landscape
from datetime import datetime

from db_connection_b2k import get_connection
from services.statement_service import (
    get_current_sacco,
    NumberedCanvas,
)
from ui.styles import DATEEDIT_CALENDAR_STYLE
from ui.resources import resource_path


class Ledgers(QWidget):
    """General Ledger Viewer"""

    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.setWindowTitle("General Ledger")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self._setup_ui()

    # -----------------------------
    # UI SETUP
    # -----------------------------
    def _setup_ui(self):
        layout = QVBoxLayout(self)

        # --- Filter bar ---
        bar = QHBoxLayout()

        container = QWidget()
        container.setLayout(bar)
        container.setStyleSheet("""
            QWidget {
                border-bottom: 1px solid #ddd;
                padding: 6px;
            }
        """)
        layout.addWidget(container)

        # ===== Account Group =====
        account_group = QHBoxLayout()
        account_group.setSpacing(5)

        account_group.addWidget(QLabel("Account:"))
        self.account_combo = QComboBox()
        self.account_combo.setEditable(False)
        self.account_combo.setInsertPolicy(QComboBox.NoInsert)
        self.account_combo.setMaxVisibleItems(20)
        self.account_combo.setFixedHeight(28)
        self._load_accounts()

        account_group.addWidget(self.account_combo)

        bar.addLayout(account_group)

        # ===== Date Range Group =====
        date_group = QHBoxLayout()
        date_group.setSpacing(5)

        date_group.addWidget(QLabel("From 📅"))
        self.from_date = QDateEdit()
        self.from_date.setFixedHeight(28)
        self.from_date.setDate(QDate.currentDate().addDays(-30))
        self.from_date.setDisplayFormat("yyyy-MM-dd")
        self.from_date.setCalendarPopup(True)
        self.from_date.setMinimumDate(QDate(2000, 1, 1))
        self.from_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        date_group.addWidget(self.from_date)

        date_group.addWidget(QLabel("To 📅"))
        self.to_date = QDateEdit()
        self.to_date.setFixedHeight(28)
        self.to_date.setDate(QDate.currentDate())
        self.to_date.setDisplayFormat("yyyy-MM-dd")
        self.to_date.setCalendarPopup(True)
        self.to_date.setMinimumDate(QDate(2000, 1, 1))
        self.to_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        date_group.addWidget(self.to_date)

        bar.addSpacing(20)  # space between groups
        bar.addLayout(date_group)

        # ===== Push buttons to the right =====
        bar.addStretch()

        # ===== Buttons Group =====
        btn_group = QHBoxLayout()
        btn_group.setSpacing(10)

        self.load_btn = QPushButton("⌛ Load Ledger")
        self.load_btn.setStyleSheet(
            "background-color:#007bff; color:white; border-radius: 8px;"
        )
        self.load_btn.clicked.connect(self.load_ledger)
        btn_group.addWidget(self.load_btn)

        self.export_btn = QPushButton("📤 Export")
        self.export_btn.setStyleSheet(
            "background-color:#28a745; color:white; border-radius: 8px;"
        )
        self.export_btn.clicked.connect(self.export_ledger)
        self.preview_btn = QPushButton("📤 Preview")
        self.preview_btn.setStyleSheet(
            "background-color:#28a745; color:white; border-radius: 8px;"
        )
        self.preview_btn.clicked.connect(self._preview_pdf)

        btn_group.addWidget(self.export_btn)
        btn_group.addWidget(self.preview_btn)

        bar.addLayout(btn_group)

        layout.setAlignment(Qt.AlignTop)

        # --- Ledger Table ---
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Ref", "Date", "Name", "Description", "Debit", "Credit"]
        )

        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
        """)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)  # Allow user drag resize
        header.setStretchLastSection(True)  # Last column expands automatically
        # header.horizontalOffset().setSectionResizeMode(QHeaderView.Stretch)

        self.table.verticalHeader().setVisible(False)

        # Column sizing
        widths = [100, 200, 100, 300, 100, 100]
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)

        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table)
        layout.setStretchFactor(self.table, 1)
        # layout.addStretch()

    # -----------------------------
    # LOAD ACCOUNTS
    # -----------------------------
    def _load_accounts(self):
        self.account_combo.clear()

        try:
            conn = get_connection()
            with conn.cursor() as c:
                c.execute("""
                    SELECT ledger_id, ledger_name, ledger_code 
                    FROM ledgers 
                    ORDER BY ledger_code
                """)
                rows = c.fetchall()
        finally:
            try:
                conn.close()
            except:
                pass

        # Optional default
        self.account_combo.addItem("All Accounts", None)

        for r in rows:
            display = f"{r['ledger_name']}"
            self.account_combo.addItem(display, r["ledger_id"])

    # -----------------------------
    # LOAD LEDGER DATA
    # -----------------------------
    def load_ledger(self):
        ledger_name = self.account_combo.currentData()
        if not ledger_name:
            QMessageBox.warning(self, "Missing", "Please select a ledger account.")
            return

        # bank_code = self.bank_combo.currentData()

        # Convert selected months into full date ranges
        from_dt = self.from_date.date()
        to_dt = self.to_date.date()

        from_date = from_dt.toString("yyyy-MM-dd")
        to_date = to_dt.toString("yyyy-MM-dd")

        if from_dt > to_dt:
            QMessageBox.warning(
                self, "Invalid Dates", "From-Date cannot be after To-Date."
            )
            return

        conn = get_connection()
        try:
            with conn.cursor() as c:

                ledger_id = (
                    self.account_combo.currentData()
                )  # this is already ledger_id
                if not ledger_id:
                    QMessageBox.warning(
                        self, "Missing", "Please select a ledger account."
                    )
                    return
                ledger_name = self.account_combo.currentText()

                # --- Calculate Balance Brought Down (before from_date)
                c.execute(
                    """
                    SELECT 
                        COALESCE(SUM(CASE WHEN debit_ledger_id = %s THEN debit_amount ELSE 0 END), 0) AS total_debit,
                        COALESCE(SUM(CASE WHEN credit_ledger_id = %s THEN credit_amount ELSE 0 END), 0) AS total_credit
                    FROM cashbook
                    WHERE tx_date < %s
                """,
                    (ledger_id, ledger_id, from_date),
                )
                pre_balance = c.fetchone()
                total_debit_before = float(pre_balance["total_debit"] or 0.0)
                total_credit_before = float(pre_balance["total_credit"] or 0.0)

                # ✅ SAVE THESE TO THE CLASS SO EXPORT CAN SEE THEM
                self.total_debit_before = total_debit_before
                self.total_credit_before = total_credit_before

                # --- Fetch ledger transactions within date range
                query = """
                    SELECT 
                        cb.trans_id,
                        cb.tx_date,
                        cb.source_id AS ref,
                        cb.description,
                        cb.member_no,
                        m.name AS member_name,
                        CASE WHEN cb.debit_ledger_id = %s THEN cb.debit_amount ELSE 0 END AS debit,
                        CASE WHEN cb.credit_ledger_id = %s THEN cb.credit_amount ELSE 0 END AS credit
                    FROM cashbook cb
                    LEFT JOIN memberinfo m ON cb.member_no = m.sno
                    WHERE (cb.debit_ledger_id = %s OR cb.credit_ledger_id = %s)
                    AND cb.tx_date BETWEEN %s AND %s
                """

                params = [
                    ledger_id,
                    ledger_id,
                    ledger_id,
                    ledger_id,
                    from_date,
                    to_date,
                ]

                query += " ORDER BY cb.tx_date, cb.trans_id"

                c.execute(query, tuple(params))
                rows = c.fetchall()

            # --- Populate the table in the UI
            self._populate_ledger_table(
                ledger_name, rows, total_debit_before, total_credit_before
            )

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not load ledger data:\n{e}")
            return
        finally:
            conn.close()

    # -----------------------------
    # POPULATE TABLE
    # -----------------------------
    def _populate_ledger_table(
        self, ledger_name, rows, total_debit_before=0.0, total_credit_before=0.0
    ):
        self.table.setRowCount(0)
        total_debit = 0.0
        total_credit = 0.0

        # --- Compute Balance Brought Down (B/D)
        brought_down = abs(total_debit_before - total_credit_before)
        bd_side = "debit" if total_debit_before > total_credit_before else "credit"

        # === Row 1: Balance B/D ===
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 3, QTableWidgetItem("Balance B/D"))
        if bd_side == "debit":
            self.table.setItem(row, 4, QTableWidgetItem(f"{brought_down:,.2f}"))
        else:
            self.table.setItem(row, 5, QTableWidgetItem(f"{brought_down:,.2f}"))

        # Add B/D to totals for correct running balance
        if bd_side == "debit":
            total_debit += brought_down
        else:
            total_credit += brought_down

        # === Current Transactions ===
        for r in rows:
            debit = float(r.get("debit") or 0.0)
            credit = float(r.get("credit") or 0.0)
            total_debit += debit
            total_credit += credit

            name = r["member_name"] if r.get("member_name") else r["description"]

            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(str(r["ref"] or "")))
            self.table.setItem(row, 1, QTableWidgetItem(str(r["tx_date"] or "")))
            self.table.setItem(row, 2, QTableWidgetItem(str(name or "")))

            self.table.setItem(row, 3, QTableWidgetItem(str(r["description"] or "")))
            self.table.setItem(
                row, 4, QTableWidgetItem(f"{debit:,.2f}" if debit else "")
            )
            self.table.setItem(
                row, 5, QTableWidgetItem(f"{credit:,.2f}" if credit else "")
            )

        # --- Totals Row ---
        total_row = self.table.rowCount()
        self.table.insertRow(total_row)
        bold_font = QFont()
        bold_font.setBold(True)

        total_label = QTableWidgetItem("Totals")
        total_label.setFont(bold_font)
        total_label.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setItem(total_row, 3, total_label)

        debit_total_item = QTableWidgetItem(f"{total_debit:,.2f}")
        debit_total_item.setFont(bold_font)
        credit_total_item = QTableWidgetItem(f"{total_credit:,.2f}")
        credit_total_item.setFont(bold_font)

        self.table.setItem(total_row, 4, debit_total_item)
        self.table.setItem(total_row, 5, credit_total_item)

        # --- Balance Carried Forward (C/F) ---
        carried_forward = abs(total_debit - total_credit)
        cf_side = "debit" if total_debit > total_credit else "credit"

        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 3, QTableWidgetItem("Balance C/F"))
        if cf_side == "debit":
            self.table.setItem(row, 4, QTableWidgetItem(f"{carried_forward:,.2f}"))
        else:
            self.table.setItem(row, 5, QTableWidgetItem(f"{carried_forward:,.2f}"))

        # Final adjustments
        self.table.resizeColumnsToContents()
        self.current_ledger_name = ledger_name
        self.current_rows = rows

    # -----------------------------
    # EXPORT FUNCTION
    # -----------------------------

    def export_ledger(self):
        # 1. Check for data
        if not hasattr(self, "current_rows") or not self.current_rows:
            QMessageBox.warning(self, "Export", "No ledger data to export.")
            return

        # 2. Prepare variables
        ledger_name = self.current_ledger_name
        period_str = f"{self.from_date.date().toString('yyyy-MM-dd')} to {self.to_date.date().toString('yyyy-MM-dd')}"

        # --- NEW: Retrieve the balances saved during load_ledger ---
        # We use getattr with a default of 0.0 to prevent crashes if they weren't set
        total_debit_before = getattr(self, "total_debit_before", 0.0)
        total_credit_before = getattr(self, "total_credit_before", 0.0)

        # 3. Open the File Dialog
        default_name = f"{ledger_name}_{datetime.now().strftime('%Y%m%d')}.xlsx"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Excel File", default_name, "Excel Files (*.xlsx)"
        )

        # 4. Call the worker with ALL FIVE required arguments
        if path:
            self._export_excel(
                path, ledger_name, period_str, total_debit_before, total_credit_before
            )

    # --- Excel Export ---
    def _export_excel(
        self,
        path,
        ledger_name,
        period_str,
        total_debit_before=0.0,
        total_credit_before=0.0,
    ):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)
        wb = Workbook()
        ws = wb.active
        ws.title = ledger_name

        # SACCO Header
        sacco_header = [
            my_sacco.name,
            my_sacco.address,
            f"Reg No: {my_sacco.reg_no}",
            "",
            f"Ledger: {ledger_name}",
            f"Period: {period_str}",
            f"Printed on: {datetime.now().strftime('%Y-%m-%d')}",
            "",
        ]
        for i, line in enumerate(sacco_header, start=1):
            ws.cell(row=i, column=1, value=line)

        start_row = len(sacco_header) + 1

        # Table header
        headers = ["Ref", "Name", "Date", "Description", "Debit", "Credit"]
        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=start_row, column=col_idx, value=header)
            cell.font = Font(bold=True)

        # --- Balance B/D Row ---
        current_row = start_row + 1
        bd_val = abs(total_debit_before - total_credit_before)
        bd_debit = bd_val if total_debit_before > total_credit_before else 0
        bd_credit = bd_val if total_credit_before > total_debit_before else 0

        ws.cell(row=current_row, column=4, value="Balance B/D").font = Font(bold=True)
        ws.cell(row=current_row, column=5, value=bd_debit)
        ws.cell(row=current_row, column=6, value=bd_credit)
        current_row += 1

        running_debit = total_debit_before
        running_credit = total_credit_before

        # Table rows
        for r in self.current_rows:
            deb = float(r.get("debit") or 0.0)
            cre = float(r.get("credit") or 0.0)
            running_debit += deb
            running_credit += cre

            ws.cell(row=current_row, column=1, value=r["ref"])
            ws.cell(
                row=current_row, column=2, value=r["member_name"] or r["description"]
            )
            ws.cell(row=current_row, column=3, value=str(r["tx_date"]))
            ws.cell(row=current_row, column=4, value=r["description"])
            ws.cell(row=current_row, column=5, value=deb)
            ws.cell(row=current_row, column=6, value=cre)
            current_row += 1

        # --- Totals Row ---
        ws.cell(row=current_row, column=4, value="TOTALS").font = Font(bold=True)
        ws.cell(row=current_row, column=5, value=running_debit).font = Font(bold=True)
        ws.cell(row=current_row, column=6, value=running_credit).font = Font(bold=True)
        current_row += 1

        # --- Balance C/F Row ---
        cf_val = abs(running_debit - running_credit)
        cf_debit = cf_val if running_credit > running_debit else 0
        cf_credit = cf_val if running_debit > running_credit else 0

        ws.cell(row=current_row, column=4, value="Balance C/F").font = Font(bold=True)
        ws.cell(row=current_row, column=5, value=cf_debit).font = Font(bold=True)
        ws.cell(row=current_row, column=6, value=cf_credit).font = Font(bold=True)

        # Auto-adjust column width
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 15

        wb.save(path)
        QMessageBox.information(self, "Export", f"Ledger exported to {path}")

    def _preview_pdf(self, total_debit_before=None, total_credit_before=None):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)

        if total_debit_before is None:
            total_debit_before = getattr(self, "total_debit_before", 0.0)
        if total_credit_before is None:
            total_credit_before = getattr(self, "total_credit_before", 0.0)

        if not self.current_rows:
            QMessageBox.warning(self, "Preview PDF", "No data to preview.")
            return

        full_ledger_text = self.account_combo.currentText()
        if not full_ledger_text:
            QMessageBox.warning(self, "No Account", "Please select an account.")
            return

        ledger_name = (
            full_ledger_text.split(" - ", 1)[1]
            if " - " in full_ledger_text
            else full_ledger_text
        )

        from_date = self.from_date.date().toString("dd-MMM-yyyy")
        to_date = self.to_date.date().toString("dd-MMM-yyyy")
        period_str = f"{from_date} to {to_date}"

        # --- Temp PDF ---
        # Create a persistent temp file path
        try:
            tmp_fd, filename = tempfile.mkstemp(suffix=".pdf")
            os.close(
                tmp_fd
            )  # Close the file descriptor immediately so ReportLab can use it
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not create temporary file: {e}")
            return
        try:
            # --- PDF BUILD ---
            doc = SimpleDocTemplate(
                filename,
                pagesize=landscape(A4),
                leftMargin=4 * mm,
                rightMargin=4 * mm,
                topMargin=7 * mm,
                bottomMargin=30 * mm,
            )

            styles = getSampleStyleSheet()
            elements = []

            header_style = ParagraphStyle(
                "header", parent=styles["Title"], alignment=TA_CENTER, fontSize=12
            )
            info_style = ParagraphStyle(
                "info", parent=styles["Normal"], alignment=TA_CENTER, fontSize=10
            )

            elements.append(Paragraph(my_sacco.name, header_style))
            elements.append(Paragraph(my_sacco.address, info_style))
            elements.append(Paragraph(f"Reg No: {my_sacco.reg_no}", info_style))
            elements.append(Spacer(1, 5))
            elements.append(Paragraph(f"{ledger_name}", header_style))
            elements.append(Paragraph(f"Period: {period_str}", info_style))
            elements.append(Spacer(1, 5))

            page_width = landscape(A4)[0]
            usable_width = page_width - 20 * mm

            proportions = [0.10, 0.25, 0.12, 0.28, 0.125, 0.125]
            col_widths = [p * usable_width for p in proportions]

            data = [["Ref", "Name", "Date", "Description", "Debit", "Credit"]]

            brought_down = abs(total_debit_before - total_credit_before)
            bd_side = "debit" if total_debit_before > total_credit_before else "credit"

            data.append(
                [
                    "",
                    "",
                    "",
                    "Balance B/D",
                    f"{brought_down:,.2f}" if bd_side == "debit" else "",
                    f"{brought_down:,.2f}" if bd_side == "credit" else "",
                ]
            )

            running_debit = brought_down if bd_side == "debit" else 0.0
            running_credit = brought_down if bd_side == "credit" else 0.0

            for r in self.current_rows:
                deb = float(r.get("debit") or 0.0)
                cre = float(r.get("credit") or 0.0)

                running_debit += deb
                running_credit += cre

                data.append(
                    [
                        str(r.get("ref", "")),
                        str(r.get("member_name") or r.get("description") or ""),
                        str(r.get("tx_date", "")),
                        str(r.get("description", "")),
                        f"{deb:,.2f}" if deb else "",
                        f"{cre:,.2f}" if cre else "",
                    ]
                )

            data.append(
                [
                    "",
                    "",
                    "",
                    "TOTALS",
                    f"{running_debit:,.2f}",
                    f"{running_credit:,.2f}",
                ]
            )

            carried_forward = abs(running_debit - running_credit)
            cf_side = "debit" if running_debit > running_credit else "credit"

            data.append(
                [
                    "",
                    "",
                    "",
                    "Balance C/F",
                    f"{carried_forward:,.2f}" if cf_side == "debit" else "",
                    f"{carried_forward:,.2f}" if cf_side == "credit" else "",
                ]
            )

            table = Table(data, colWidths=col_widths, repeatRows=1)
            last_row = len(data) - 1
            totals_row = len(data) - 2

            table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTNAME", (0, -2), (-1, -1), "Helvetica-Bold"),
                        # Formatting Balance C/F (Last Row) with Double Lines
                        ("FONTNAME", (0, last_row), (-1, last_row), "Helvetica-Bold"),
                        (
                            "LINEABOVE",
                            (4, last_row),
                            (5, last_row),
                            0.5,
                            colors.black,
                            1,
                            None,
                            2,
                        ),
                        (
                            "LINEBELOW",
                            (4, last_row),
                            (5, last_row),
                            0.5,
                            colors.black,
                            1,
                            None,
                            2,
                        ),
                        ("FONTSIZE", (0, 0), (-1, -1), 9),
                        ("ALIGN", (4, 1), (5, -1), "RIGHT"),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )

            elements.append(table)

            doc.build(elements, canvasmaker=NumberedCanvas)

            # ==============================
            # ✅ DIRECT PDF PREVIEW (NO POPPLER)
            # ==============================

            preview_dialog = QDialog(self)
            preview_dialog.setWindowTitle(f"{ledger_name} Preview")
            preview_dialog.resize(600, 400)

            layout = QVBoxLayout(preview_dialog)

            viewer = QWebEngineView(preview_dialog)
            viewer.load(QUrl.fromLocalFile(os.path.abspath(filename)))
            layout.addWidget(viewer)

            # ---------------- Buttons ----------------
            btn_layout = QHBoxLayout()

            save_btn = QPushButton("Save As")
            print_btn = QPushButton("Print")

            btn_layout.addWidget(save_btn)
            btn_layout.addWidget(print_btn)

            layout.addLayout(btn_layout)

            def save_pdf():
                downloads = os.path.join(os.path.expanduser("~"), "Downloads")
                ledger = getattr(self, "current_ledger_name", "Ledger").replace(
                    " ", "_"
                )
                default_name = f"{ledger}_{datetime.now().strftime('%d_%b_%Y')}.pdf"
                initial_path = os.path.join(downloads, default_name)

                path, _ = QFileDialog.getSaveFileName(
                    preview_dialog, "Save PDF", initial_path, "PDF Files (*.pdf)"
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
            QMessageBox.critical(self, "Printing Error", f"An error occurred: {str(e)}")

        finally:
            # --- Safe Cleanup ---
            try:
                if os.path.exists(filename):
                    os.remove(filename)
            except OSError:
                # If we can't delete it (file is open), we don't crash the app.
                # We just let the OS temp cleaner handle it later.
                pass
