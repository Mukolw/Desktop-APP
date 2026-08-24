import os, tempfile, datetime, webbrowser, shutil

from PyQt5.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QAbstractItemView,
    QHBoxLayout,
    QPushButton,
    QFileDialog,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QWidget,
    QDateEdit,
    QLabel,
    QComboBox,
    QLineEdit,
)
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine

QtWebEngine.initialize()
from PyQt5.QtCore import QDate, Qt, QUrl, QTimer
from PyQt5.QtGui import (
    QIcon,
)
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine

QtWebEngine.initialize()
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

from docx import Document
from reportlab.lib.pagesizes import A4, landscape
from datetime import datetime, timedelta
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from services.statement_service import (
    get_current_sacco,
    format_date_for_table,
    NumberedCanvas,
)
from ui.styles import DATEEDIT_CALENDAR_STYLE
from db_connection_b2k import get_connection
from ui.resources import resource_path


def _load_ledgers(self):
    """Load all ledgers into the combo box."""
    try:
        conn = get_connection()
        with conn.cursor() as c:
            c.execute("""
                SELECT ledger_id, ledger_name, category
                FROM ledgers
                ORDER BY ledger_name
            """)
            rows = c.fetchall()
    except Exception:
        rows = []
    finally:
        try:
            conn.close()
        except Exception:
            pass

    self.mode_combo.clear()

    # Default option
    self.mode_combo.addItem("All", None)

    # Optional grouping labels
    self.mode_combo.addItem("---- CASH ----", "header")
    for r in rows:
        if r["category"] == "Cash":
            self.mode_combo.addItem(r["ledger_name"], r["ledger_id"])

    self.mode_combo.addItem("---- BANK ----", "header")
    for r in rows:
        if r["category"] == "Bank":
            self.mode_combo.addItem(r["ledger_name"], r["ledger_id"])

    self.mode_combo.addItem("---- OTHER ----", "header")
    for r in rows:
        if r["category"] not in ("Cash", "Bank"):
            self.mode_combo.addItem(r["ledger_name"], r["ledger_id"])


class CashbookReport(QWidget):
    """
    Cash/Bank Cashbook viewer with filters.
    """

    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.transactions = []
        self.current_user = current_user

        main_layout = QVBoxLayout(self)

        # ------------------------------------------------------------------#
        # FILTER BAR
        # ------------------------------------------------------------------#
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(12)
        filter_bar.setContentsMargins(10, 10, 10, 10)

        # Date range
        date_box = QHBoxLayout()

        date_box.addWidget(QLabel("From:"))
        self.start_date = QDateEdit(QDate.currentDate().addMonths(-1))
        self.start_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        self.start_date.setCalendarPopup(True)
        self.start_date.setFixedWidth(120)
        date_box.addWidget(self.start_date)

        date_box.addWidget(QLabel("To:"))
        self.end_date = QDateEdit(QDate.currentDate())
        self.end_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        self.end_date.setCalendarPopup(True)
        self.end_date.setFixedWidth(120)
        date_box.addWidget(self.end_date)

        filter_bar.addLayout(date_box)

        # Mode of Payment
        ledger_box = QHBoxLayout()

        ledger_box.addWidget(QLabel("Ledger:"))
        self.mode_combo = QComboBox()
        self.mode_combo.setMinimumWidth(220)
        _load_ledgers(self)
        ledger_box.addWidget(self.mode_combo)

        filter_bar.addLayout(ledger_box)

        # Search bar
        search_box = QHBoxLayout()

        search_box.addWidget(QLabel("🔍"))
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search description, folio, remarks...")
        self.search_edit.setMinimumWidth(220)
        search_box.addWidget(self.search_edit)

        filter_bar.addLayout(search_box)

        self.apply_btn = QPushButton("📥 Load")
        self.excel_btn = QPushButton("📊 Excel file")
        self.print_btn = QPushButton("👁️ Preview PDF")
        btn_box = QHBoxLayout()
        btn_box.setSpacing(8)
        btn_box.setContentsMargins(10, 0, 0, 0)
        for btn in [self.apply_btn, self.excel_btn, self.print_btn]:
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(32)
            btn_box.addWidget(btn)

        filter_bar.addLayout(btn_box)

        filter_container = QWidget()
        filter_container.setLayout(filter_bar)

        filter_container.setStyleSheet("""
            QWidget {
                background-color: #f8f9fb;
                border: 1px solid #e0e0e0;
                border-radius: 8px;
            }
        """)

        main_layout.addWidget(filter_container)
        # main_layout.addLayout(filter_bar)

        # ------------------------------------------------------------------#
        # TABLE
        # ------------------------------------------------------------------#
        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setHorizontalHeaderLabels(
            [
                "Date",
                "Description",
                "Folio No",
                "Debit (Ksh)",
                "Credit (Ksh)",
                "Remarks",
            ]
        )

        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
        """)
        self.table.setStyleSheet("""
            QTableWidget {
                background-color: white;
                gridline-color: #e6e6e6;
                font-size: 12px;
            }

            QTableWidget::item:selected {
                background-color: #d6eaff;
                color: black;
            }

            QHeaderView::section {
                background-color: #f1f3f5;
                padding: 6px;
                border: none;
                font-weight: bold;
            }
        """)
        # self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)

        # self.table.verticalHeader().setVisible(False)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(10)
        main_layout.addWidget(self.table, 1)

        # ------------------------------------------------------------------#
        # SIGNALS
        # ------------------------------------------------------------------#
        self.mode_combo.currentTextChanged.connect(self._toggle_bank_combo)
        self.apply_btn.clicked.connect(self.apply_filters)
        self.excel_btn.clicked.connect(self.export_cashbook_to_excel)
        self.print_btn.clicked.connect(self.print_cashbook)
        button_style = """
        QPushButton {
            background-color: #2d89ef;
            color: white;
            border-radius: 6px;
            padding: 6px 12px;
            border: none;
        }

        QPushButton:hover {
            background-color: #1b6fd1;
        }

        QPushButton:pressed {
            background-color: #155aa6;
        }
        """

        self.apply_btn.setStyleSheet(button_style)
        self.excel_btn.setStyleSheet(button_style)
        self.print_btn.setStyleSheet(button_style)

    # ------------------------------------------------------------------#
    def _toggle_bank_combo(self):
        """Enable bank combo only if a bank ledger is selected."""
        ledger_id = self.mode_combo.currentData()

        # 🚫 Handle "All" or headers immediately
        if not ledger_id or ledger_id == "header":
            # self.bank_combo.setEnabled(False)
            return

        try:
            conn = get_connection()
            with conn.cursor() as c:
                c.execute(
                    """
                    SELECT category FROM ledgers WHERE ledger_id = %s
                """,
                    (ledger_id,),
                )
                row = c.fetchone()
        except:
            row = None
        finally:
            try:
                conn.close()
            except:
                pass

        # ✅ Always boolean
        is_bank = bool(row and row["category"] == "Bank")

        # self.bank_combo.setEnabled(is_bank)

    def _add_today_button(self, date_edit):
        """Add a 'Today' button to the calendar popup of a QDateEdit."""
        calendar = date_edit.calendarWidget()
        today_button = QPushButton("Today")
        today_button.setStyleSheet("padding: 4px; font-size: 10px;")
        calendar.layout().addWidget(today_button)
        today_button.clicked.connect(lambda: date_edit.setDate(QDate.currentDate()))

    # ------------------------------------------------------------------#
    def _on_filter_type_changed(self, text):
        """Enable/disable member combo when 'Individual' is chosen."""
        self.member_combo.setEnabled(text == "Individual")

    # ------------------------------------------------------------------#

    # ------------------------------------------------------------------#
    def apply_filters(self):
        s_date = self.start_date.date().toPyDate()
        e_date = self.end_date.date().toPyDate()
        next_day = e_date + timedelta(days=1)

        ledger_id = self.mode_combo.currentData()
        # bank_ledger_id = self.bank_combo.currentData()
        search = self.search_edit.text().strip()

        # ✅ DEFINE FIRST
        sql = """
            SELECT 
                trans_id, tx_date, description, folio_no,
                debit_ledger_id, credit_ledger_id,
                debit_amount, credit_amount, remarks
            FROM cashbook
            WHERE tx_date >= %s AND tx_date < %s
        """
        params = [s_date, next_day]

        # ✅ THEN MODIFY
        if ledger_id and ledger_id != "header":
            sql += """
                AND (
                    debit_ledger_id = %s
                    OR credit_ledger_id = %s
                )
            """
            params.extend([ledger_id, ledger_id])

        # SEARCH
        if search:
            sql += """
                AND (
                    description LIKE %s OR
                    folio_no LIKE %s OR
                    remarks LIKE %s
                )
            """
            params.extend([f"%{search}%", f"%{search}%", f"%{search}%"])

        sql += " ORDER BY tx_date, trans_id"

        # EXECUTE
        try:
            conn = get_connection()
            with conn.cursor() as c:
                c.execute(sql, params)
                rows = c.fetchall()
        except Exception as e:
            QMessageBox.critical(
                self, "Database Error", f"Could not load cashbook:\n{e}"
            )
            rows = []
        finally:
            try:
                conn.close()
            except Exception:
                pass

        self.populate_table(rows)

    # ------------------------------------------------------------------#
    def populate_table(self, rows):
        """Populate the QTableWidget and classify debit/credit entries."""
        self.table.setRowCount(0)
        total_debit = 0.0
        total_credit = 0.0

        for r in rows:
            desc = (r["description"] or "").lower()

            # Classification logic
            debit_amt = credit_amt = 0.0
            if any(k in desc for k in ["contrib", "share", "entry", "repay"]):
                debit_amt = float(r["debit_amount"] or 0)
            elif any(k in desc for k in ["expense", "loan"]):
                credit_amt = float(r["credit_amount"] or 0)
            else:
                # default fallbacks
                debit_amt = float(r["debit_amount"] or 0)
                credit_amt = float(r["credit_amount"] or 0)

            total_debit += debit_amt
            total_credit += credit_amt

            row_idx = self.table.rowCount()
            self.table.insertRow(row_idx)
            self.table.setItem(
                row_idx, 0, QTableWidgetItem(format_date_for_table(r["tx_date"]))
            )
            self.table.setItem(row_idx, 1, QTableWidgetItem(r["description"]))
            self.table.setItem(row_idx, 2, QTableWidgetItem(r["folio_no"] or ""))
            self.table.setItem(row_idx, 3, QTableWidgetItem(f"{debit_amt:,.2f}"))
            self.table.setItem(row_idx, 4, QTableWidgetItem(f"{credit_amt:,.2f}"))
            self.table.setItem(row_idx, 5, QTableWidgetItem(r["remarks"] or ""))

        # Add Totals Row
        if rows:
            r = self.table.rowCount()
            self.table.insertRow(r)
            label = QTableWidgetItem("TOTALS")
            font = label.font()
            font.setBold(True)
            label.setFont(font)
            label.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(r, 0, label)
            self.table.setSpan(r, 0, 1, 3)

            debit_item = QTableWidgetItem(f"{total_debit:,.2f}")
            credit_item = QTableWidgetItem(f"{total_credit:,.2f}")

            for item in (debit_item, credit_item):
                f = item.font()
                f.setBold(True)
                item.setFont(f)
                item.setTextAlignment(Qt.AlignCenter)
                item.setBackground(Qt.lightGray)

            self.table.setItem(r, 3, debit_item)
            self.table.setItem(r, 4, credit_item)
            self.table.resizeColumnsToContents()

    # ------------------------------------------------------------------#

    def export_cashbook_to_excel(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)
        """Export Cashbook to Excel with SACCO header and totals."""
        if self.table.rowCount() == 0:
            QMessageBox.warning(self, "No Data", "Nothing to export.")
            return

        today_str = datetime.now().strftime("%Y-%m-%d")
        start_date = self.start_date.date().toString("yyyy-MM-dd")
        end_date = self.end_date.date().toString("yyyy-MM-dd")
        period_str = f"{start_date} to {end_date}"

        filter_type = self.mode_combo.currentText()
        if filter_type == "Cash":
            title = "Cash Cashbook"
        elif filter_type == "Bank":
            bank_name = getattr(self, "bank_combo", None)
            if bank_name:
                bank_name = bank_name.currentText()
                title = f"Bank Cashbook – {bank_name}"
            else:
                title = "Bank Cashbook"
        else:
            title = "General Cashbook"

        # --- Collect table data ---
        data = []
        total_debit = 0
        total_credit = 0
        for r in range(self.table.rowCount()):
            row = []
            for c in range(self.table.columnCount()):
                val = self.table.item(r, c).text() if self.table.item(r, c) else ""
                row.append(val)
            data.append(row)
            # Sum totals for Debit (col 2) and Credit (col 3)
            try:
                total_debit += float(row[3].replace(",", "")) if row[3] else 0
                total_credit += float(row[4].replace(",", "")) if row[4] else 0
            except:
                pass

        headers = [
            self.table.horizontalHeaderItem(i).text()
            for i in range(self.table.columnCount())
        ]

        # --- Create workbook ---
        wb = Workbook()
        ws = wb.active
        ws.title = title

        # --- SACCO header ---
        sacco_lines = [
            my_sacco.name,
            my_sacco.address,
            f"Reg No: {my_sacco.reg_no}",
            "",
            title,
            f"Period: {period_str}",
            f"Printed on: {today_str}",
            "",
        ]
        for i, line in enumerate(sacco_lines, start=1):
            cell = ws.cell(row=i, column=1, value=line)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal="center")

        start_row = len(sacco_lines) + 1

        # --- Table headers ---
        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=start_row, column=col_idx, value=header)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal="center")

        # --- Table data ---
        for r_idx, row in enumerate(data, start=start_row + 1):
            for c_idx, val in enumerate(row, start=1):
                cell = ws.cell(row=r_idx, column=c_idx, value=val)
                # Right align Debit & Credit
                if c_idx >= 3:
                    cell.alignment = Alignment(horizontal="right")

        # --- Totals row ---
        total_row_idx = start_row + len(data) + 1
        ws.cell(row=total_row_idx, column=2, value="Totals").font = Font(bold=True)
        ws.cell(row=total_row_idx, column=3, value=f"{total_debit:,.2f}").alignment = (
            Alignment(horizontal="right")
        )
        ws.cell(row=total_row_idx, column=3).font = Font(bold=True)
        ws.cell(row=total_row_idx, column=4, value=f"{total_credit:,.2f}").alignment = (
            Alignment(horizontal="right")
        )
        ws.cell(row=total_row_idx, column=4).font = Font(bold=True)

        # --- Ask user where to save ---
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Cashbook to Excel",
            f"{title.replace(' ', '_')}-{today_str}.xlsx",
            "Excel Files (*.xlsx)",
        )
        if not file_path:
            return

        # --- Save workbook ---
        try:
            wb.save(file_path)
            QMessageBox.information(
                self, "Export Successful", f"Cashbook exported to:\n{file_path}"
            )
        except Exception as e:
            QMessageBox.critical(
                self, "Export Failed", f"Failed to save Excel file:\n{e}"
            )

    def print_cashbook(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)

        if self.table.rowCount() == 0:
            QMessageBox.warning(self, "No Data", "Nothing to print or export.")
            return

        # --- Temp PDF ---
        tmp_pdf = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
        tmp_pdf.close()
        filename = tmp_pdf.name

        # --- Advanced Typography & Branding Styles ---
        styles = getSampleStyleSheet()
        elements = []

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
            fontSize=8,
            leading=11,
            textColor=PRIMARY_COLOR,
        )
        cell_style_right = ParagraphStyle(
            name="CellRight",
            parent=styles["Normal"],
            alignment=2,
            fontName="Helvetica",
            fontSize=8,
            leading=11,
            textColor=PRIMARY_COLOR,
        )
        cell_style_header_left = ParagraphStyle(
            name="CellHeaderLeft",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            textColor=colors.white,
        )
        cell_style_header_right = ParagraphStyle(
            name="CellHeaderRight",
            parent=styles["Normal"],
            alignment=2,
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            textColor=colors.white,
        )

        # --- Document Titles and Dates ---
        filter_type = self.mode_combo.currentText()
        title = (
            "CASH CASHBOOK"
            if filter_type == "Cash"
            else (
                f"BANK CASHBOOK – {self.bank_combo.currentText().upper()}"
                if filter_type == "Bank"
                else "GENERAL CASHBOOK"
            )
        )

        start_date = self.start_date.date().toString("dd-MMM-yyyy")
        end_date = self.end_date.date().toString("dd-MMM-yyyy")

        # --- Page dimensions ---
        page_width, _ = landscape(A4)
        usable_width = page_width - 40  # Accounting for left/right margins (20 each)

        # --- 1. Header Layout (Split 2-Column Design) ---
        header_left = [
            Paragraph(my_sacco.name.upper(), sacco_title_style),
            Spacer(1, 3),
            Paragraph(f"Reg No: {my_sacco.reg_no}", sacco_sub_style),
            Paragraph(f"Address: {my_sacco.address}", sacco_sub_style),
        ]
        header_right = [
            Paragraph(title, doc_title_style),
            Spacer(1, 4),
            Paragraph(
                f"<b>Period:</b> {start_date} to {end_date}",
                ParagraphStyle("RSub", parent=sacco_sub_style, alignment=2),
            ),
        ]

        header_table = Table(
            [[header_left, header_right]],
            colWidths=[usable_width * 0.55, usable_width * 0.45],
        )
        header_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                    ("LINEBELOW", (0, 0), (-1, -1), 1, PRIMARY_COLOR),
                ]
            )
        )
        elements.append(header_table)
        elements.append(Spacer(1, 15))

        # --- 2. Main Cashbook Table Layout ---
        num_cols = self.table.columnCount()

        # Base layouts: Date, Description columns receive deliberate allocations
        col_widths = [usable_width * 0.12, usable_width * 0.38]
        remaining_width = usable_width - sum(col_widths)
        col_widths.extend([remaining_width / (num_cols - 2)] * (num_cols - 2))

        # Build Header Rows (Assume col 0, 1, 2 are Text; remaining columns are Amounts)
        headers = []
        for i in range(num_cols):
            txt = self.table.horizontalHeaderItem(i).text()
            style = cell_style_header_left if i < 3 else cell_style_header_right
            headers.append(Paragraph(txt, style))
        data = [headers]

        # Process and build dynamic records
        for row in range(self.table.rowCount()):
            row_data = []
            for col in range(num_cols):
                item = self.table.item(row, col)
                text = item.text() if item else ""

                # Align strings to left, financial amounts to right
                style = cell_style_left if col < 3 else cell_style_right
                row_data.append(Paragraph(text, style))
            data.append(row_data)

        table = Table(data, colWidths=col_widths, repeatRows=1, splitByRow=1)
        last_row_idx = len(data) - 1

        t_style = TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_COLOR),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                ("INNERGRID", (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                # Totals bottom accent rows highlight if "TOTAL" string exists in the last row
                ("BACKGROUND", (0, last_row_idx), (-1, last_row_idx), ROW_ALT_COLOR),
                ("LINEABOVE", (0, last_row_idx), (-1, last_row_idx), 1, PRIMARY_COLOR),
            ]
        )

        # Apply alternating clean zebra rows
        for r in range(1, last_row_idx):
            if r % 2 == 0:
                t_style.add("BACKGROUND", (0, r), (-1, r), ROW_ALT_COLOR)

        table.setStyle(t_style)
        elements.append(table)

        # --- Build PDF Document ---
        doc = SimpleDocTemplate(
            filename,
            pagesize=landscape(A4),
            leftMargin=20,
            rightMargin=20,  # Extra clean visual margins
            topMargin=20,
            bottomMargin=35,
        )
        doc.build(elements, canvasmaker=NumberedCanvas)

        # --- PREVIEW UI DIALOG ---
        preview_dialog = QDialog(self)
        preview_dialog.setWindowTitle("Cashbook Preview")
        preview_dialog.resize(400, 300)

        layout = QVBoxLayout(preview_dialog)
        viewer = QWebEngineView()
        layout.addWidget(viewer)

        def load_pdf():
            viewer.setUrl(QUrl.fromLocalFile(os.path.abspath(filename)))

        QTimer.singleShot(100, load_pdf)

        # --- Buttons Layout ---
        btn_layout = QHBoxLayout()
        save_btn = QPushButton("Save As")
        print_btn = QPushButton("Print")
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(print_btn)
        layout.addLayout(btn_layout)

        # --- Save Dialog Workflow ---
        def save_pdf():
            downloads = os.path.join(os.path.expanduser("~"), "Downloads")
            default_name = (
                f"Cashbook_{datetime.datetime.now().strftime('%d_%b_%Y')}.pdf"
            )

            path, _ = QFileDialog.getSaveFileName(
                preview_dialog,
                "Save Cashbook",
                os.path.join(downloads, default_name),
                "PDF Files (*.pdf)",
            )

            if path:
                shutil.copyfile(filename, path)
                QMessageBox.information(preview_dialog, "Saved", f"Saved to:\n{path}")

        # --- Local Environment Print Interface ---
        def print_pdf():
            webbrowser.open(filename)

        save_btn.clicked.connect(save_pdf)
        print_btn.clicked.connect(print_pdf)

        preview_dialog.exec_()

        # --- Safe Background Cleanup ---
        try:
            os.remove(filename)
        except OSError:
            pass
