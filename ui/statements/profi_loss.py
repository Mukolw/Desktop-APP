import sys, os, re, io, html, tempfile, datetime, pandas as pd, traceback, pymysql.cursors, webbrowser, shutil
import datetime
from PyQt5.QtWidgets import (
    QDialog,
    QScrollArea,
    QProgressDialog,
    QVBoxLayout,
    QFormLayout,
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
)
from decimal import Decimal
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine

QtWebEngine.initialize()
from PyQt5.QtCore import QDate, Qt, QUrl
from PyQt5.QtGui import QIcon
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine

QtWebEngine.initialize()
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from datetime import datetime

from db_connection_b2k import get_connection
from services.statement_service import (
    get_current_sacco,
    NumberedCanvas,
)
from ui.styles import DATEEDIT_CALENDAR_STYLE
from ui.resources import resource_path


class ProfitLossWindow(QWidget):
    def __init__(self, parent=None, current_user=None):
        super().__init__()
        self.current_user = current_user
        self.setWindowTitle("Profit and Loss Statement")
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.resize(950, 700)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(5, 5, 5, 5)

        # SACCO header
        self.sacco_label = QLabel()
        self.sacco_label.setAlignment(Qt.AlignCenter)
        self.sacco_label.setStyleSheet("""
            QLabel {
                font-size: 18px;
                font-weight: bold;
                color: #2c3e50;
            }
        """)
        main_layout.addWidget(self.sacco_label)

        filter_layout = QHBoxLayout()

        # ===== From Group =====
        from_group = QHBoxLayout()
        from_group.setSpacing(5)

        from_label = QLabel("From 📅")
        from_label.setMinimumWidth(60)

        self.from_date = QDateEdit()
        self.from_date.setDate(QDate.currentDate().addMonths(-1))
        self.from_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        self.from_date.setCalendarPopup(True)
        self.from_date.setFixedHeight(28)

        from_group.addWidget(from_label)
        from_group.addWidget(self.from_date)

        filter_layout.addLayout(from_group)

        # ===== To Group =====
        to_group = QHBoxLayout()
        to_group.setSpacing(5)

        to_label = QLabel("To 📅")
        to_label.setMinimumWidth(40)

        self.to_date = QDateEdit()
        self.to_date.setDate(QDate.currentDate())
        self.to_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        self.to_date.setCalendarPopup(True)
        self.to_date.setFixedHeight(28)

        to_group.addWidget(to_label)
        to_group.addWidget(self.to_date)

        filter_layout.addSpacing(15)
        filter_layout.addLayout(to_group)

        # ===== Push buttons right =====
        filter_layout.addStretch()

        # ===== Buttons Group =====
        btn_group = QHBoxLayout()
        btn_group.setSpacing(10)

        self.refresh_btn = QPushButton("🔄 Refresh")
        self.refresh_btn.clicked.connect(self.load_data)

        self.export_excel_btn = QPushButton("📊 Export")
        self.export_excel_btn.clicked.connect(self.export_to_excel)

        self.preview_pdf_btn = QPushButton("👁️ Preview")
        self.preview_pdf_btn.clicked.connect(self.preview_pl_pdf)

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

        self.export_excel_btn.setStyleSheet("""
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

        self.preview_pdf_btn.setStyleSheet("""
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
        btn_group.addWidget(self.export_excel_btn)
        btn_group.addWidget(self.preview_pdf_btn)

        filter_layout.addLayout(btn_group)

        main_layout.addLayout(filter_layout)

        # Single table filling the window
        self.pl_table = QTableWidget(0, 2)
        self.pl_table.setColumnWidth(0, 400)  # Account column
        self.pl_table.setColumnWidth(1, 300)
        self.pl_table.setHorizontalHeaderLabels(["Account", "Amount"])
        self.pl_table.horizontalHeader().setStretchLastSection(True)
        self.pl_table.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        self.pl_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.pl_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.pl_table.setAlternatingRowColors(True)
        self.pl_table.setStyleSheet("""
            QTableWidget {
                font-size: 15pt;
            }
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;
                background-color: #f7f7f7;
                padding: 4px;
            }
        """)
        main_layout.addWidget(self.pl_table)

        # Result Label
        self.result_label = QLabel("")
        self.result_label.setAlignment(Qt.AlignCenter)
        self.result_label.setStyleSheet("font-size: 15pt; font-weight: bold;")
        main_layout.addWidget(self.result_label)

        self.load_data()

    def load_data(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)
        self.sacco_label.setText(f"{my_sacco.name} - Profit & Loss Statement")

        from_date = self.from_date.date().toString("yyyy-MM-dd")
        to_date = self.to_date.date().toString("yyyy-MM-dd")

        try:
            c = conn.cursor(pymysql.cursors.DictCursor)

            # Fetch Income Ledgers
            c.execute(
                """
                SELECT l.ledger_name, COALESCE(SUM(cb.credit_amount),0) AS amount
                FROM ledgers l
                LEFT JOIN cashbook cb ON cb.credit_ledger_id = l.ledger_id
                WHERE l.ledger_type = 'Income'
                AND (cb.tx_date BETWEEN %s AND %s OR cb.tx_date IS NULL)
                GROUP BY l.ledger_id
            """,
                (from_date, to_date),
            )
            income_rows = c.fetchall()

            # Fetch Expense Ledgers
            c.execute(
                """
                SELECT l.ledger_name, COALESCE(SUM(cb.debit_amount),0) AS amount
                FROM ledgers l
                LEFT JOIN cashbook cb ON cb.debit_ledger_id = l.ledger_id
                WHERE l.ledger_type = 'Expense'
                AND (cb.tx_date BETWEEN %s AND %s OR cb.tx_date IS NULL)
                GROUP BY l.ledger_id
            """,
                (from_date, to_date),
            )
            expense_rows = c.fetchall()

            # Populate table
            self.pl_table.setRowCount(0)
            total_income = Decimal("0.00")
            total_expense = Decimal("0.00")

            # Income label row
            income_label_row = self.pl_table.rowCount()
            self.pl_table.insertRow(income_label_row)
            label_item = QTableWidgetItem("INCOME")
            label_item.setFlags(Qt.ItemIsEnabled)
            label_item.setTextAlignment(Qt.AlignCenter)
            label_item.setFont(self.bold_font())
            self.pl_table.setSpan(income_label_row, 0, 1, 2)
            self.pl_table.setItem(income_label_row, 0, label_item)

            for row_data in income_rows:
                name = row_data["ledger_name"]
                amount = Decimal(str(row_data["amount"] or 0))
                row_idx = self.pl_table.rowCount()
                self.pl_table.insertRow(row_idx)
                self.pl_table.setItem(row_idx, 0, QTableWidgetItem(name))
                self.pl_table.setItem(row_idx, 1, QTableWidgetItem(f"{amount:,.2f}"))
                total_income += amount

            # Expense label row
            expense_label_row = self.pl_table.rowCount()
            self.pl_table.insertRow(expense_label_row)
            label_item = QTableWidgetItem("EXPENSES")
            label_item.setFlags(Qt.ItemIsEnabled)
            label_item.setTextAlignment(Qt.AlignCenter)
            label_item.setFont(self.bold_font())
            self.pl_table.setSpan(expense_label_row, 0, 1, 2)
            self.pl_table.setItem(expense_label_row, 0, label_item)

            for row_data in expense_rows:
                name = row_data["ledger_name"]
                amount = Decimal(str(row_data["amount"] or 0))
                row_idx = self.pl_table.rowCount()
                self.pl_table.insertRow(row_idx)
                self.pl_table.setItem(row_idx, 0, QTableWidgetItem(name))
                self.pl_table.setItem(row_idx, 1, QTableWidgetItem(f"{amount:,.2f}"))
                total_expense += amount

            # Net Profit/Loss row
            net_profit = total_income - total_expense
            net_row = self.pl_table.rowCount()
            self.pl_table.insertRow(net_row)
            item = QTableWidgetItem(f"Net {'Profit' if net_profit >= 0 else 'Loss'}")
            item.setFlags(Qt.ItemIsEnabled)
            item.setFont(self.bold_font())
            self.pl_table.setItem(net_row, 0, item)
            self.pl_table.setItem(
                net_row, 1, QTableWidgetItem(f"{abs(net_profit):,.2f}")
            )

            color = "green" if net_profit >= 0 else "red"
            self.result_label.setText(
                f"<span style='color:{color}'>Net {'Profit' if net_profit >= 0 else 'Loss'}: {abs(net_profit):,.2f}</span>"
            )

        finally:
            conn.close()

    def bold_font(self):
        font = self.pl_table.font()
        font.setBold(True)
        return font

    # =====================================================

    def export_to_excel(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)
        """Export P&L data to Excel file with SACCO title and printed date"""
        path, _ = QFileDialog.getSaveFileName(
            self, "Save as Excel", "", "Excel Files (*.xlsx)"
        )
        if not path:
            return

        today_str = datetime.now().strftime("%Y-%m-%d")

        # --- Prepare SACCO header ---
        header_rows = [
            [my_sacco.name],
            [my_sacco.address],
            [f"Reg No: {my_sacco.reg_no}"],
            ["Profit and Loss Statement"],
            [f"Printed on: {today_str}"],
            [],  # empty row before data
        ]

        # --- Collect data ---
        income_data = [
            [
                self.pl_table.item(r, 0).text() if self.pl_table.item(r, 0) else "",
                self.pl_table.item(r, 1).text() if self.pl_table.item(r, 1) else "",
            ]
            for r in range(self.pl_table.rowCount())
        ]
        """expense_data = [
            [
                self.pl_table.item(r, 0).text() if self.pl_table.item(r, 0) else "",
                self.pl_table.item(r, 1).text() if self.pl_table.item(r, 1) else "0.00"
            ]
            for r in range(self.pl_table.rowCount())
        ]"""

        writer = pd.ExcelWriter(path, engine="openpyxl")

        # Write header first
        pd.DataFrame(header_rows).to_excel(
            writer, sheet_name="Income Statement", index=False, header=False, startrow=0
        )
        pd.DataFrame(income_data, columns=["Income Account", "Amount"]).to_excel(
            writer, sheet_name="Income", index=False, startrow=len(header_rows)
        )

        """pd.DataFrame(header_rows).to_excel(writer, sheet_name="Expenses", index=False, header=False, startrow=0)
        pd.DataFrame(expense_data, columns=["Expense Account", "Amount"]).to_excel(writer, sheet_name="Expenses", index=False, startrow=len(header_rows))
"""
        writer.close()

    def get_net_profit(self):
        """Return net profit/loss as Decimal."""
        total_income = Decimal("0.00")
        total_expense = Decimal("0.00")

        for r in range(self.pl_table.rowCount()):
            amt = Decimal(self.pl_table.item(r, 1).text().replace(",", "") or "0")
            total_income += amt

        for r in range(self.pl_table.rowCount()):
            amt = Decimal(self.pl_table.item(r, 1).text().replace(",", "") or "0")
            total_expense += amt

        return total_income - total_expense

    def preview_pl_pdf(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)

        if self.pl_table.rowCount() == 0:
            QMessageBox.warning(self, "Preview PDF", "No data to preview.")
            return

        # --- Period ---
        from_date = self.from_date.date().toString("dd-MMM-yyyy")
        to_date = self.to_date.date().toString("dd-MMM-yyyy")
        period_str = f"{from_date} to {to_date}"

        # --- Temp PDF ---
        try:
            tmp_fd, filename = tempfile.mkstemp(suffix=".pdf")
            os.close(tmp_fd)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not create temporary file: {e}")
            return

        try:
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

            # --- Page Framework Setup (Portrait A4) ---
            doc = SimpleDocTemplate(
                filename,
                pagesize=A4,
                leftMargin=20 * mm,
                rightMargin=20 * mm,
                topMargin=20 * mm,
                bottomMargin=35 * mm,
            )

            # --- 1. Split-Column Header Setup ---
            header_left = [
                Paragraph(my_sacco.name.upper(), sacco_title_style),
                Spacer(1, 3),
                Paragraph(f"Reg No: {my_sacco.reg_no}", sacco_sub_style),
                Paragraph(f"Address: {my_sacco.address}", sacco_sub_style),
            ]
            header_right = [
                Paragraph("PROFIT & LOSS STATEMENT", doc_title_style),
                Spacer(1, 4),
                Paragraph(
                    f"<b>Period:</b> {period_str}",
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
            data = [
                [
                    Paragraph("Account Description", cell_style_header_left),
                    Paragraph("Amount", cell_style_header_right),
                ]
            ]

            for r in range(self.pl_table.rowCount()):
                acc = (
                    self.pl_table.item(r, 0).text() if self.pl_table.item(r, 0) else ""
                )
                amt = (
                    self.pl_table.item(r, 1).text() if self.pl_table.item(r, 1) else ""
                )

                # Smart Check: If amount is empty, this row functions as a section banner (e.g., "TOTAL EXPENSES")
                is_summary_line = amt.strip() == "" or "TOTAL" in acc.upper()

                style_l = cell_style_bold_left if is_summary_line else cell_style_left
                style_r = cell_style_bold_right if is_summary_line else cell_style_right

                data.append([Paragraph(acc, style_l), Paragraph(amt, style_r)])

            table = Table(
                data,
                colWidths=[doc.width * 0.70, doc.width * 0.30],
                repeatRows=1,
                splitByRow=1,
            )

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

            # Dynamic subheader formatting injections
            for r_idx in range(1, len(data)):
                orig_row_idx = r_idx - 1
                acc_text = (
                    self.pl_table.item(orig_row_idx, 0).text().upper()
                    if self.pl_table.item(orig_row_idx, 0)
                    else ""
                )
                amt_text = (
                    self.pl_table.item(orig_row_idx, 1).text().strip()
                    if self.pl_table.item(orig_row_idx, 1)
                    else ""
                )

                if "TOTAL" in acc_text:
                    t_style.add("BACKGROUND", (0, r_idx), (-1, r_idx), ROW_ALT_COLOR)
                    t_style.add("LINEABOVE", (0, r_idx), (-1, r_idx), 1, PRIMARY_COLOR)
                    t_style.add(
                        "LINEBELOW", (0, r_idx), (-1, r_idx), 1.5, PRIMARY_COLOR
                    )
                elif amt_text == "":
                    # Accent group category lines (Income/Expense headers)
                    t_style.add(
                        "BACKGROUND",
                        (0, r_idx),
                        (-1, r_idx),
                        colors.HexColor("#F1F5F9"),
                    )

            table.setStyle(t_style)
            elements.append(table)
            elements.append(Spacer(1, 15))

            # --- 3. Net Summary Callout Card Box ---
            clean_text = re.sub("<.*?>", "", self.result_label.text()).strip()

            # Decide banner context tone styling base colors
            if "LOSS" in clean_text.upper() or "-" in clean_text:
                banner_bg = colors.HexColor("#FEF2F2")  # Soft Red tint
                banner_border = colors.HexColor("#FCA5A5")
            else:
                banner_bg = colors.HexColor("#F0FDF4")  # Soft Green tint
                banner_border = colors.HexColor("#86EFAC")

            net_style = ParagraphStyle(
                name="NetSummaryText",
                parent=styles["Normal"],
                alignment=1,  # Centered
                fontName="Helvetica-Bold",
                fontSize=11,
                leading=14,
                textColor=PRIMARY_COLOR,
            )

            net_table = Table(
                [[Paragraph(clean_text, net_style)]], colWidths=[doc.width]
            )
            net_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), banner_bg),
                        ("BOX", (0, 0), (-1, -1), 1, banner_border),
                        ("PADDING", (0, 0), (-1, -1), 10),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ]
                )
            )
            elements.append(net_table)

            # --- Build Document Frame ---
            doc.build(elements, canvasmaker=NumberedCanvas)

            # --- PREVIEW DIALOG UI WINDOW ---
            preview_dialog = QDialog(self)
            preview_dialog.setWindowTitle("Profit & Loss Preview")
            preview_dialog.resize(400, 300)

            layout = QVBoxLayout(preview_dialog)
            viewer = QWebEngineView()
            viewer.load(QUrl.fromLocalFile(os.path.abspath(filename)))
            layout.addWidget(viewer)

            # --- Processing Controls ---
            btn_layout = QHBoxLayout()
            save_btn = QPushButton("Save As")
            print_btn = QPushButton("Print")
            btn_layout.addWidget(save_btn)
            btn_layout.addWidget(print_btn)
            layout.addLayout(btn_layout)

            def save_pdf():
                downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
                datestamp = datetime.datetime.now().strftime("%d_%b_%Y")
                default_filename = f"Profit_Loss_{datestamp}.pdf"
                initial_path = os.path.join(downloads_path, default_filename)

                path, _ = QFileDialog.getSaveFileName(
                    preview_dialog,
                    "Save Profit/Loss PDF",
                    initial_path,
                    "PDF Files (*.pdf)",
                )

                if path:
                    shutil.copyfile(filename, path)
                    QMessageBox.information(
                        preview_dialog, "Saved", f"PDF saved to:\n{path}"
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
            conn.close()
