import os, tempfile, datetime, pandas as pd, traceback, pymysql.cursors, webbrowser, shutil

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
    QLabel,
)
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine

QtWebEngine.initialize()
from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QIcon
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine

QtWebEngine.initialize()

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from PyQt5.QtGui import QIcon
from decimal import Decimal

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from datetime import datetime

from db_connection_b2k import get_connection
from services.statement_service import get_current_sacco, NumberedCanvas
from ui.resources import resource_path


class MemberListings(QWidget):
    def __init__(self, parent=None, current_user=None):
        super().__init__()
        self.current_user = current_user
        self.setWindowTitle("Member Listings Report")
        self.resize(950, 600)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(10, 10, 10, 10)
        self.layout.setSpacing(10)

        # --- Title ---
        self.title_label = QLabel("Member Listings")
        self.title_label.setAlignment(Qt.AlignCenter)
        self.title_label.setStyleSheet("""
            QLabel {
                font-size: 18px;
                font-weight: bold;
                color: #2c3e50;
            }
        """)
        self.layout.addWidget(self.title_label)

        # --- Buttons ---
        btn_layout = QHBoxLayout()
        self.refresh_btn = QPushButton("🔄 Refresh")
        self.refresh_btn.clicked.connect(self.load_list)
        self.export_excel_btn = QPushButton("📊 Export to Excel")
        self.export_excel_btn.clicked.connect(self.export_to_excel)
        self.preview_pdf_btn = QPushButton("👁️ Preview PDF")
        self.preview_pdf_btn.clicked.connect(self.preview_member_list_pdf)

        for btn in [self.refresh_btn, self.export_excel_btn, self.preview_pdf_btn]:
            btn.setMinimumHeight(35)
            btn_layout.addWidget(btn)

        self.layout.addLayout(btn_layout)

        # --- Table ---
        self.table = QTableWidget(0, 6)
        # Prevent long text from wrapping or overflowing into the next cell.
        # Disable word wrap and use elide mode so text is truncated at cell boundary.
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setHorizontalHeaderLabels(
            [
                "M_no",
                "M_name",
                "Entry_fee",
                "Share_capital",
                "Deposits/Contributions",
                "Loans",
            ]
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.layout.addWidget(self.table)

        # self.load_list()

    # ----------------------
    def load_list(self):
        """Load member data with contributions and loans from contributions table."""
        self.table.setRowCount(0)
        total_entry_fee = Decimal("0.00")
        total_share_capital = Decimal("0.00")
        total_deposits = Decimal("0.00")
        total_loans = Decimal("0.00")

        conn = get_connection()  # Current SACCO database
        try:
            c = conn.cursor(pymysql.cursors.DictCursor)

            # Fetch members with summed contributions by category
            c.execute("""
                SELECT 
                    m.sno AS member_no,
                    m.name AS full_name,

                    COALESCE(c.entry_fee,0) AS entry_fee,
                    COALESCE(c.share_capital,0) AS share_capital,
                    COALESCE(c.deposits,0) AS deposits,

                    COALESCE(l.loan_total,0) - COALESCE(r.principal_paid,0) AS loans

                FROM memberinfo m

                LEFT JOIN (
                    SELECT 
                        SNo,
                        SUM(CASE WHEN category='Entry Fee' THEN amount ELSE 0 END) AS entry_fee,
                        SUM(CASE WHEN category='Share Capital' THEN amount ELSE 0 END) AS share_capital,
                        SUM(CASE WHEN category='Contribution' THEN amount ELSE 0 END) AS deposits
                    FROM contributions
                    GROUP BY SNo
                ) c ON m.sno = c.SNo

                LEFT JOIN (
                    SELECT 
                        SNo,
                        SUM(Loan_Amt) AS loan_total
                    FROM member_loans
                    GROUP BY SNo
                ) l ON m.sno = l.SNo

                LEFT JOIN (
                    SELECT 
                        SNo,
                        SUM(principal) AS principal_paid
                    FROM loan_repayment
                    GROUP BY SNo
                ) r ON m.sno = r.SNo

                WHERE LOWER(m.status) NOT IN ('dormant', 'closed')

                ORDER BY m.sno
            """)
            rows = c.fetchall()

            for row in rows:
                row_idx = self.table.rowCount()
                self.table.insertRow(row_idx)
                self.table.setItem(row_idx, 0, QTableWidgetItem(str(row["member_no"])))
                self.table.setItem(row_idx, 1, QTableWidgetItem(row["full_name"]))
                self.table.setItem(
                    row_idx,
                    2,
                    QTableWidgetItem(f"{Decimal(row['entry_fee'] or 0):,.2f}"),
                )
                self.table.setItem(
                    row_idx,
                    3,
                    QTableWidgetItem(f"{Decimal(row['share_capital'] or 0):,.2f}"),
                )
                self.table.setItem(
                    row_idx,
                    4,
                    QTableWidgetItem(f"{Decimal(row['deposits'] or 0):,.2f}"),
                )
                self.table.setItem(
                    row_idx, 5, QTableWidgetItem(f"{Decimal(row['loans'] or 0):,.2f}")
                )

                # Update totals
                total_entry_fee += Decimal(row["entry_fee"] or 0)
                total_share_capital += Decimal(row["share_capital"] or 0)
                total_deposits += Decimal(row["deposits"] or 0)
                total_loans += Decimal(row["loans"] or 0)

            # --- Totals row ---
            total_row = self.table.rowCount()
            self.table.insertRow(total_row)
            total_item = QTableWidgetItem("TOTALS")
            total_item.setTextAlignment(Qt.AlignCenter)
            total_item.setBackground(Qt.lightGray)
            self.table.setItem(total_row, 0, total_item)
            for col, value in enumerate(
                [total_entry_fee, total_share_capital, total_deposits, total_loans],
                start=2,
            ):
                item = QTableWidgetItem(f"{value:,.2f}")
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                item.setBackground(Qt.lightGray)
                self.table.setItem(total_row, col, item)

        finally:
            conn.close()

    # ----------------------
    def export_to_excel(self):
        conn = get_connection()
        path, _ = QFileDialog.getSaveFileName(
            self, "Save as Excel", "", "Excel Files (*.xlsx)"
        )
        if not path:
            return

        data = [
            [
                self.table.item(r, c).text() if self.table.item(r, c) else ""
                for c in range(self.table.columnCount())
            ]
            for r in range(self.table.rowCount())
        ]

        today_str = datetime.now().strftime("%Y-%m-%d")
        my_sacco = get_current_sacco(conn)
        header_rows = [
            [my_sacco.name],
            ["Member Listings Report"],
            [f"Printed on: {today_str}"],
            [],
        ]

        writer = pd.ExcelWriter(path, engine="openpyxl")
        pd.DataFrame(header_rows).to_excel(
            writer, index=False, header=False, startrow=0
        )
        pd.DataFrame(
            data,
            columns=[
                self.table.horizontalHeaderItem(c).text()
                for c in range(self.table.columnCount())
            ],
        ).to_excel(writer, index=False, startrow=len(header_rows))
        writer.close()
        QMessageBox.information(
            self, "Export Successful", "Member report exported to Excel successfully."
        )

    def preview_member_list_pdf(self):
        conn = get_connection()
        if self.table.rowCount() == 0:
            QMessageBox.warning(self, "Preview PDF", "No data to preview.")
            return

        my_sacco = get_current_sacco(conn)
        report_title = "MEMBER REGISTER LISTING"
        generation_date = datetime.now().strftime("%d-%b-%Y")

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

            # --- Corporate Slate Palette ---
            PRIMARY_COLOR = colors.HexColor("#1E293B")  # Deep Slate Header
            SECONDARY_COLOR = colors.HexColor("#475569")  # Muted Slate Info
            BORDER_COLOR = colors.HexColor("#E2E8F0")  # Soft Grey Divider
            ROW_ALT_COLOR = colors.HexColor("#F8FAFC")  # Soft Zebra Tint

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
            cell_style_center = ParagraphStyle(
                name="CellCenter",
                parent=styles["Normal"],
                alignment=1,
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
            cell_style_bold_left = ParagraphStyle(
                name="CellBoldLeft",
                parent=styles["Normal"],
                fontName="Helvetica-Bold",
                fontSize=8.5,
                leading=12,
                textColor=PRIMARY_COLOR,
            )
            cell_style_bold_right = ParagraphStyle(
                name="CellBoldRight",
                parent=styles["Normal"],
                alignment=2,
                fontName="Helvetica-Bold",
                fontSize=8.5,
                leading=12,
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
            cell_style_header_center = ParagraphStyle(
                name="CellHeaderCenter",
                parent=styles["Normal"],
                alignment=1,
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

            # --- Document Container Geometry ---
            doc = SimpleDocTemplate(
                filename,
                pagesize=A4,
                leftMargin=20 * mm,
                rightMargin=20 * mm,
                topMargin=20 * mm,
                bottomMargin=35 * mm,
            )

            # --- 1. Top Section Enterprise Branding ---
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
                    f"<b>Generated:</b> {generation_date}",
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

            # --- 2. Tabular Information Assembly ---
            data = [
                [
                    Paragraph("Mbr No", cell_style_header_center),
                    Paragraph("Member Full Name", cell_style_header_left),
                    Paragraph("Entry Fee", cell_style_header_right),
                    Paragraph("Share Capital", cell_style_header_right),
                    Paragraph("Deposits", cell_style_header_right),
                    Paragraph("Loans Balance", cell_style_header_right),
                ]
            ]

            # Summary Accumulators
            tot_fee = Decimal("0.00")
            tot_share = Decimal("0.00")
            tot_dep = Decimal("0.00")
            tot_loan = Decimal("0.00")

            source_headers = [
                "M_no",
                "M_name",
                "Entry_fee",
                "Share_capital",
                "Deposits",
                "Loans",
            ]

            for r in range(self.table.rowCount()):
                row_elements = []
                for c, col_name in enumerate(source_headers):
                    item = self.table.item(r, c)
                    val = item.text().strip() if item else ""

                    if c >= 2:  # Financial Columns Processing
                        try:
                            clean_val = Decimal(val.replace(",", ""))
                        except:
                            clean_val = Decimal("0.00")

                        # Accumulate value to accurate overall summary totals
                        if c == 2:
                            tot_fee += clean_val
                        elif c == 3:
                            tot_share += clean_val
                        elif c == 4:
                            tot_dep += clean_val
                        elif c == 5:
                            tot_loan += clean_val

                        fmt_text = f"{clean_val:,.2f}"
                        row_elements.append(Paragraph(fmt_text, cell_style_right))
                    elif c == 0:
                        row_elements.append(Paragraph(val, cell_style_center))
                    else:
                        row_elements.append(Paragraph(val, cell_style_left))
                data.append(row_elements)

            # Append Accounting Verified Totals Summary Row
            data.append(
                [
                    Paragraph("TOTALS", cell_style_bold_left),
                    Paragraph("", cell_style_bold_left),
                    Paragraph(f"{tot_fee:,.2f}", cell_style_bold_right),
                    Paragraph(f"{tot_share:,.2f}", cell_style_bold_right),
                    Paragraph(f"{tot_dep:,.2f}", cell_style_bold_right),
                    Paragraph(f"{tot_loan:,.2f}", cell_style_bold_right),
                ]
            )

            col_widths = [
                doc.width * 0.12,  # Member No
                doc.width * 0.28,  # Member Name
                doc.width * 0.13,  # Entry Fee
                doc.width * 0.16,  # Share Capital
                doc.width * 0.16,  # Deposits
                doc.width * 0.15,  # Loans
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
                    # Classic Accounting Double Underlining Layout Rules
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

            # Alternating Row Striping Setup
            for r in range(1, last_row_idx):
                if r % 2 == 0:
                    t_style.add("BACKGROUND", (0, r), (-1, r), ROW_ALT_COLOR)

            table.setStyle(t_style)
            elements.append(table)

            doc.build(elements, canvasmaker=NumberedCanvas)

            # ==================================
            # MODERN NATIVE PREVIEW DIALOG UI
            # ==================================
            preview_dialog = QDialog(self)
            preview_dialog.setWindowTitle(f"{report_title} Preview")
            preview_dialog.resize(800, 600)

            layout = QVBoxLayout(preview_dialog)
            viewer = QWebEngineView()
            viewer.load(QUrl.fromLocalFile(os.path.abspath(filename)))
            layout.addWidget(viewer)

            # --- Interactive Controller Toolbar ---
            btn_layout = QHBoxLayout()
            save_btn = QPushButton("Save As")
            print_btn = QPushButton("Print")
            btn_layout.addWidget(save_btn)
            btn_layout.addWidget(print_btn)
            layout.addLayout(btn_layout)

            def save_pdf():
                downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
                datestamp = datetime.datetime.now().strftime("%d_%b_%Y")
                default_filename = f"Member_Listing_{datestamp}.pdf"
                initial_path = os.path.join(downloads_path, default_filename)

                path, _ = QFileDialog.getSaveFileName(
                    preview_dialog,
                    "Save Member Listing PDF",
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
            conn.close()
