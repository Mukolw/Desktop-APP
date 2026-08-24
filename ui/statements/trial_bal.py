import os, tempfile, datetime, pandas as pd, traceback, pymysql.cursors, webbrowser, shutil
from decimal import Decimal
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
from reportlab.lib.units import mm
from reportlab.lib.pagesizes import A4
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine

QtWebEngine.initialize()
from PyQt5.QtCore import QDate, Qt, QUrl
from PyQt5.QtGui import QIcon
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

from datetime import datetime

from db_connection_b2k import get_connection
from services.statement_service import (
    get_current_sacco,
    get_default_download_path,
    NumberedCanvas,
)
from ui.resources import resource_path
from ui.styles import DATEEDIT_CALENDAR_STYLE


class TrialBalanceWindow(QWidget):
    """Trial Balance Report Viewer"""

    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.setWindowTitle("Trial Balance")
        self.setMinimumSize(900, 600)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self._setup_ui()

    # -------------------------------------------------
    def _setup_ui(self):
        layout = QVBoxLayout(self)

        # === Title ===
        title = QLabel("Trial Balance Report")
        title.setStyleSheet("font-size: 20px; font-weight: bold; margin-bottom: 10px;")
        layout.addWidget(title, alignment=Qt.AlignCenter)

        # === Filter Bar ===
        filter_bar = QHBoxLayout()
        filter_bar.addWidget(QLabel("From 📅"))

        self.from_date = QDateEdit(QDate.currentDate().addMonths(-1))
        self.from_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        self.from_date.setCalendarPopup(True)
        filter_bar.addWidget(self.from_date)

        filter_bar.addWidget(QLabel("To 📅"))
        self.to_date = QDateEdit(QDate.currentDate())
        self.to_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        self.to_date.setCalendarPopup(True)
        filter_bar.addWidget(self.to_date)

        self.load_btn = QPushButton("⌛ Load")
        self.load_btn.setStyleSheet(
            "background-color:#007bff; color:white; border-radius: 8px;"
        )
        self.load_btn.clicked.connect(self.load_trial_balance)
        self.load_btn.clicked.connect(self.notify_balance_sheet)
        filter_bar.addWidget(self.load_btn)

        self.export_btn = QPushButton("📊 Export to Excel")
        self.export_btn.setStyleSheet(
            "background-color:#28a745; color:white; border-radius: 8px;"
        )
        self.export_btn.clicked.connect(self.export_to_excel)
        self.preview_btn = QPushButton("👁️ Preview PDF")
        self.preview_btn.setStyleSheet(
            "background-color:#95B9C7; color:white; border-radius: 8px;"
        )
        self.preview_btn.clicked.connect(self.preview_trial_balance_pdf)
        filter_bar.addWidget(self.export_btn)
        filter_bar.addWidget(self.preview_btn)

        filter_bar.addStretch()
        layout.addLayout(filter_bar)

        # === Table (No Ledger ID) ===
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Ledger Name", "Type", "Debit", "Credit"])

        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
        """)
        # header.setSectionResizeMode(QHeaderView.Interactive)
        # self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)

        # Column sizing
        widths = [200, 200, 200, 200]
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)

        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table)

        # === Totals ===
        total_layout = QHBoxLayout()
        self.total_debit_lbl = QLabel("Total Debit: 0.00")
        self.total_credit_lbl = QLabel("Total Credit: 0.00")
        total_layout.addWidget(self.total_debit_lbl)
        total_layout.addWidget(self.total_credit_lbl)
        total_layout.addStretch()
        layout.addLayout(total_layout)

    # -------------------------------------------------

    def load_trial_balance(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)
        """Fetch ledger balances for trial balance. Retained earnings shown as first row but not included in totals."""
        from_date = self.from_date.date().toString("yyyy-MM-dd")
        to_date = self.to_date.date().toString("yyyy-MM-dd")

        try:
            with conn.cursor(pymysql.cursors.DictCursor) as c:

                # --- 0️⃣ Compute Retained Earnings up to from_date ---
                c.execute(
                    """
                    SELECT 
                        COALESCE(SUM(CASE WHEN l.ledger_type IN ('Income', 'Equity') THEN cb.credit_amount ELSE 0 END),0) AS total_income_equity,
                        COALESCE(SUM(CASE WHEN l.ledger_type = 'Expense' THEN cb.debit_amount ELSE 0 END),0) AS total_expense
                    FROM ledgers l
                    LEFT JOIN cashbook cb
                        ON cb.debit_ledger_id = l.ledger_id OR cb.credit_ledger_id = l.ledger_id
                    WHERE cb.tx_date < %s


                """,
                    (from_date,),
                )
                row = c.fetchone()
                re_balance = Decimal(str(row["total_income_equity"] or 0)) - Decimal(
                    str(row["total_expense"] or 0)
                )
                # re_balance = total_income_equity - total_expense

                # Determine Retained Earnings label
                if re_balance > 0:
                    re_name = f"Retained Earnings / Profit (up to {from_date})"
                    re_debit, re_credit = "0.00", f"{re_balance:.2f}"
                elif re_balance < 0:
                    re_name = f"Retained Earnings / Loss (up to {from_date})"
                    re_debit, re_credit = f"{abs(re_balance):.2f}", "0.00"
                else:
                    re_name = f"Retained Earnings (up to {from_date})"
                    re_debit, re_credit = "0.00", "0.00"

                # --- 1️⃣ Fetch all ledger balances in period ---
                c.execute(
                    """
                    SELECT 
                        l.ledger_name,
                        l.ledger_type,
                        COALESCE(SUM(CASE WHEN cb.debit_ledger_id = l.ledger_id THEN cb.debit_amount ELSE 0 END),0) AS total_debit,
                        COALESCE(SUM(CASE WHEN cb.credit_ledger_id = l.ledger_id THEN cb.credit_amount ELSE 0 END),0) AS total_credit
                    FROM ledgers l
                    LEFT JOIN cashbook cb
                        ON (cb.debit_ledger_id = l.ledger_id OR cb.credit_ledger_id = l.ledger_id)
                        AND cb.tx_date BETWEEN %s AND %s
                    GROUP BY l.ledger_name, l.ledger_type
                    ORDER BY l.ledger_type, l.ledger_name
                """,
                    (from_date, to_date),
                )
                rows = c.fetchall()

                # === Populate Trial Balance Table ===
                self.table.setRowCount(0)
                total_debit = Decimal("0.00")
                total_credit = Decimal("0.00")

                # --- Add Retained Earnings as first row (not counted in totals) ---
                self.table.insertRow(0)
                self.table.setItem(0, 0, QTableWidgetItem(re_name))
                self.table.setItem(0, 1, QTableWidgetItem("Equity"))
                self.table.setItem(0, 2, QTableWidgetItem(re_debit))
                self.table.setItem(0, 3, QTableWidgetItem(re_credit))

                # --- Add ledger rows ---
                for r in rows:
                    ledger_name = r["ledger_name"]
                    ledger_type = r["ledger_type"]
                    debit_total = Decimal(str(r["total_debit"]))
                    credit_total = Decimal(str(r["total_credit"]))

                    net_balance = debit_total - credit_total

                    # Skip ledgers with zero balance
                    if net_balance == 0:
                        continue

                    row_idx = self.table.rowCount()
                    self.table.insertRow(row_idx)
                    self.table.setItem(row_idx, 0, QTableWidgetItem(ledger_name))
                    self.table.setItem(row_idx, 1, QTableWidgetItem(ledger_type))

                    if net_balance > 0:
                        self.table.setItem(
                            row_idx, 2, QTableWidgetItem(f"{net_balance:,.2f}")
                        )
                        self.table.setItem(row_idx, 3, QTableWidgetItem("0.00"))
                        total_debit += net_balance
                    else:
                        self.table.setItem(row_idx, 2, QTableWidgetItem("0.00"))
                        self.table.setItem(
                            row_idx, 3, QTableWidgetItem(f"{abs(net_balance):,.2f}")
                        )
                        total_credit += abs(net_balance)

                # --- 2️⃣ Update Totals (exclude retained earnings) ---
                self.total_debit_lbl.setText(f"Total Debit: {total_debit:,.2f}")
                self.total_credit_lbl.setText(f"Total Credit: {total_credit:,.2f}")

                if total_debit != total_credit:
                    self.total_debit_lbl.setStyleSheet("color: red; font-weight: bold;")
                    self.total_credit_lbl.setStyleSheet(
                        "color: red; font-weight: bold;"
                    )
                else:
                    self.total_debit_lbl.setStyleSheet(
                        "color: green; font-weight: bold;"
                    )
                    self.total_credit_lbl.setStyleSheet(
                        "color: green; font-weight: bold;"
                    )

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to load trial balance:\n{e}")
        finally:
            conn.close()

    # -------------------------------------------------

    def export_to_excel(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)
        """Export the trial balance table to Excel with SACCO header, period, and printed date."""

        rows = []
        for i in range(self.table.rowCount()):
            rows.append(
                {
                    "Ledger Name": self.table.item(i, 0).text(),
                    "Type": self.table.item(i, 1).text(),
                    "Debit": self.table.item(i, 2).text(),
                    "Credit": self.table.item(i, 3).text(),
                }
            )

        if not rows:
            QMessageBox.warning(self, "Export", "No data to export.")
            return

        df = pd.DataFrame(rows)

        # --- Get period and printed date ---
        from_date = self.from_date.date().toString("yyyy-MM-dd")
        to_date = self.to_date.date().toString("yyyy-MM-dd")
        period_str = f"Period: {from_date} to {to_date}"
        today_str = datetime.now().strftime("%Y-%m-%d")

        # --- Prepare SACCO header rows ---
        header_rows = [
            [my_sacco.name],
            [my_sacco.address],
            [f"Reg No: {my_sacco.reg_no}"],
            ["Trial Balance"],
            [period_str],
            [f"Printed on: {today_str}"],
            [],  # empty row before table
        ]

        # --- Default filename and path ---
        default_filename = f"Trial Balance - {today_str}.xlsx"
        default_path = get_default_download_path(default_filename)

        # --- Ask user to confirm or change location ---
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Export Trial Balance", default_path, "Excel Files (*.xlsx)"
        )
        if not file_path:
            return

        # --- Export header + table ---
        try:
            with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
                # Header first
                pd.DataFrame(header_rows).to_excel(
                    writer,
                    index=False,
                    header=False,
                    startrow=0,
                    sheet_name="Trial Balance",
                )
                # Table below header
                df.to_excel(
                    writer,
                    index=False,
                    startrow=len(header_rows),
                    sheet_name="Trial Balance",
                )
            QMessageBox.information(
                self, "Export Successful", f"Trial Balance exported to:\n{file_path}"
            )
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export:\n{e}")

    def get_trial_balance_data(self):
        """Return trial balance as a list of dicts with computed net balances."""
        data = []
        for i in range(self.table.rowCount()):
            try:
                ledger_name = self.table.item(i, 0).text()
                ledger_type = self.table.item(i, 1).text()
                debit = Decimal(self.table.item(i, 2).text().replace(",", "") or "0")
                credit = Decimal(self.table.item(i, 3).text().replace(",", "") or "0")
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
            except Exception:
                continue
        return data

    def notify_balance_sheet(self):
        """If balance sheet window exists, refresh it."""
        try:
            if hasattr(self.parent(), "balance_sheet_window"):
                self.parent().balance_sheet_window.load_balance_sheet()
        except Exception:
            pass

    def preview_trial_balance_pdf(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)

        if self.table.rowCount() == 0:
            QMessageBox.warning(self, "Preview PDF", "No data to preview.")
            return

        # --- Period ---
        from_date = self.from_date.date().toString("dd-MMM-yyyy")
        to_date = self.to_date.date().toString("dd-MMM-yyyy")
        period_str = f"{from_date} to {to_date}"

        # --- Temp PDF Generation ---
        try:
            tmp_fd, filename = tempfile.mkstemp(suffix=".pdf")
            os.close(tmp_fd)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not create temporary file: {e}")
            return

        try:
            styles = getSampleStyleSheet()
            elements = []

            # --- Premium Slate Corporate Palettes ---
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
                Paragraph("TRIAL BALANCE", doc_title_style),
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
                    Paragraph("Ledger Name", cell_style_header_left),
                    Paragraph("Type", cell_style_header_left),
                    Paragraph("Debit", cell_style_header_right),
                    Paragraph("Credit", cell_style_header_right),
                ]
            ]

            total_debit = Decimal("0.00")
            total_credit = Decimal("0.00")

            for r in range(self.table.rowCount()):
                ledger_name = (
                    self.table.item(r, 0).text() if self.table.item(r, 0) else ""
                )
                ledger_type = (
                    self.table.item(r, 1).text() if self.table.item(r, 1) else ""
                )
                debit = (
                    self.table.item(r, 2).text() if self.table.item(r, 2) else "0.00"
                )
                credit = (
                    self.table.item(r, 3).text() if self.table.item(r, 3) else "0.00"
                )

                try:
                    total_debit += Decimal(debit.replace(",", ""))
                except:
                    pass

                try:
                    total_credit += Decimal(credit.replace(",", ""))
                except:
                    pass

                data.append(
                    [
                        Paragraph(ledger_name, cell_style_left),
                        Paragraph(ledger_type, cell_style_left),
                        Paragraph(debit, cell_style_right),
                        Paragraph(credit, cell_style_right),
                    ]
                )

            # --- Balanced Totals Row Allocation ---
            data.append(
                [
                    Paragraph("TOTAL", cell_style_bold_left),
                    Paragraph("", cell_style_bold_left),
                    Paragraph(f"{total_debit:,.2f}", cell_style_bold_right),
                    Paragraph(f"{total_credit:,.2f}", cell_style_bold_right),
                ]
            )

            col_widths = [
                doc.width * 0.45,
                doc.width * 0.15,
                doc.width * 0.20,
                doc.width * 0.20,
            ]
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
                    # Accounting double line styling rules for the balance framework block
                    (
                        "BACKGROUND",
                        (0, last_row_idx),
                        (-1, last_row_idx),
                        ROW_ALT_COLOR,
                    ),
                    (
                        "LINEABOVE",
                        (0, last_row_idx),
                        (-1, last_row_idx),
                        1,
                        PRIMARY_COLOR,
                    ),
                    (
                        "LINEBELOW",
                        (0, last_row_idx),
                        (-1, last_row_idx),
                        1.5,
                        PRIMARY_COLOR,
                    ),
                ]
            )

            # Alternating background context fills
            for r in range(1, last_row_idx):
                if r % 2 == 0:
                    t_style.add("BACKGROUND", (0, r), (-1, r), ROW_ALT_COLOR)

            table.setStyle(t_style)
            elements.append(table)

            # --- Build PDF Document ---
            doc.build(elements, canvasmaker=NumberedCanvas)

            # =========================
            # MODERN PREVIEW DIALOG UI
            # =========================
            preview_dialog = QDialog(self)
            preview_dialog.setWindowTitle("Trial Balance Preview")
            preview_dialog.resize(400, 300)

            layout = QVBoxLayout(preview_dialog)

            viewer = QWebEngineView()
            viewer.load(QUrl.fromLocalFile(os.path.abspath(filename)))
            layout.addWidget(viewer)

            # --- Functional Control Elements ---
            btn_layout = QHBoxLayout()
            save_btn = QPushButton("Save As")
            print_btn = QPushButton("Print")
            btn_layout.addWidget(save_btn)
            btn_layout.addWidget(print_btn)
            layout.addLayout(btn_layout)

            def save_pdf():
                downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
                datestamp = datetime.datetime.now().strftime("%d_%b_%Y")
                default_filename = f"Trial_Balance_{datestamp}.pdf"
                initial_path = os.path.join(downloads_path, default_filename)

                path, _ = QFileDialog.getSaveFileName(
                    preview_dialog,
                    "Save T-Balance PDF",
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
