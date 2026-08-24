import os, tempfile, traceback, webbrowser, shutil
import datetime
from PyQt5.QtWidgets import (
    QDialog,
    QProgressDialog,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QFileDialog,
    QMessageBox,
)
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine
from reportlab.pdfgen import canvas

QtWebEngine.initialize()
from PyQt5.QtCore import Qt, QUrl, QTimer

from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet


from PyQt5.QtWebEngineWidgets import QWebEngineView


from reportlab.lib.pagesizes import A4, landscape
from datetime import date, datetime


from services.member_service import MemberService
from ui.resources import resource_path
from db_connection_b2k import get_connection

from ui.sacco import saccoName


def format_date_for_table(value):
    """Return date formatted as dd-mm-yyyy for table display.
    Accepts date/datetime or string. Falls back to original string when parsing fails.
    """
    if value is None:
        return ""
    try:
        # datetime or date
        if hasattr(value, "strftime"):
            return value.strftime("%d-%m-%Y")
        # string: try common formats
        s = str(value).strip()
        for fmt in (
            "%Y-%m-%d",
            "%Y-%m-%d %H:%M:%S",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%Y/%m/%d",
        ):
            try:
                dt = datetime.strptime(s, fmt)
                return dt.strftime("%d-%m-%Y")
            except Exception:
                pass
        # last-resort: try isoformat parse
        try:
            dt = datetime.fromisoformat(s)
            return dt.strftime("%d-%m-%Y")
        except Exception:
            return s
    except Exception:
        return str(value)


def get_default_download_path(filename: str) -> str:
    """Return a default full path inside the user's Downloads folder."""
    downloads_dir = os.path.join(os.path.expanduser("~"), "Downloads")
    if not os.path.exists(downloads_dir):
        downloads_dir = os.getcwd()  # fallback to current directory
    return os.path.join(downloads_dir, filename)


def get_current_sacco(conn):
    # conn = get_connection()
    # try:
    with conn.cursor() as cursor:
        cursor.execute("SELECT * FROM sacco_details LIMIT 1")
        row = cursor.fetchone()

    if not row:
        raise Exception("SACCO details not configured in this database.")

    return saccoName(
        name=row["name"],
        address=row["address"],
        reg_no=row["reg_no"],
        phone=row["phone"],
        email=row["email"],
        logo_path=row["logo_path"],
    )
    # finally:
    #     conn.close()


def print_all_statements(parent_widget):
    """
    Orchestrator to print all member statements.
    parent_widget: An instance of SummaryStatementWidget
    """

    conn = get_connection()
    my_sacco = get_current_sacco(conn)
    try:
        members = MemberService.get_members(as_tuples=False)
        if not members:
            QMessageBox.warning(
                parent_widget, "No Members", "No members found in the database."
            )
            return

        # 1. Ask user where to save the files
        folder = QFileDialog.getExistingDirectory(
            parent_widget, "Select Folder to Save Statements"
        )
        if not folder:
            return

        # 2. Setup Progress Dialog
        progress = QProgressDialog(
            "Processing Bulk Statements...", "Cancel", 0, len(members), parent_widget
        )
        progress.setWindowModality(Qt.WindowModal)
        progress.show()

        success_count = 0
        for i, m in enumerate(members):
            if progress.wasCanceled():
                break

            sno = m["sno"]
            name = m["name"]

            try:
                # 3. Fetch data using the class method
                member_details, transactions = (
                    parent_widget._fetch_member_data_silently(conn, sno)
                )

                # 4. Define filename: MemberName_Statement.pdf
                clean_name = "".join(x for x in name if x.isalnum() or x in "._- ")
                filename = os.path.join(folder, f"{clean_name}_Statement.pdf")

                # 5. Generate PDF using the class method
                parent_widget._generate_pdf_file(
                    conn, filename, member_details, transactions
                )
                success_count += 1

            except Exception as e:
                print(f"Failed to generate for {name}")
                traceback.print_exc()

            progress.setValue(i + 1)

        QMessageBox.information(
            parent_widget,
            "Finished",
            f"Successfully saved {success_count} statements to:\n{folder}",
        )

    finally:
        conn.close()


def print_statement(self):
    """Generate member statement PDF with tables for loans using ReportLab."""
    conn = get_connection()
    my_sacco = get_current_sacco(conn)

    try:
        if not hasattr(self, "table") or self.table.rowCount() == 0:
            QMessageBox.warning(self, "No Data", "Nothing to print.")
            return

        # --- Member Details ---
        name = self.member_details.get("name", "Unknown")
        sno = self.member_details.get("sno", "")
        company = self.member_details.get("company_name", "")

        # --- Temp PDF ---
        try:
            tmp_fd, filename = tempfile.mkstemp(suffix=".pdf")
            os.close(tmp_fd)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not create temporary file: {e}")
            return

        try:
            # --- Advanced Typography Styles ---
            styles = getSampleStyleSheet()
            elements = []

            # Custom corporate palettes
            PRIMARY_COLOR = colors.HexColor("#1E293B")  # Deep Slate
            SECONDARY_COLOR = colors.HexColor("#475569")  # Muted Slate
            BORDER_COLOR = colors.HexColor("#E2E8F0")  # Soft Grey
            ROW_ALT_COLOR = colors.HexColor("#F8FAFC")  # Zebra striping

            # Typographic variations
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
            section_heading = ParagraphStyle(
                name="SectionHeading",
                parent=styles["Heading3"],
                fontName="Helvetica-Bold",
                fontSize=11,
                leading=14,
                textColor=PRIMARY_COLOR,
                spaceBefore=10,
                spaceAfter=4,
            )
            cell_style_left = ParagraphStyle(
                name="CellLeft",
                parent=styles["Normal"],
                fontName="Helvetica",
                fontSize=8,
                leading=10,
                textColor=PRIMARY_COLOR,
            )
            cell_style_right = ParagraphStyle(
                name="CellRight",
                parent=styles["Normal"],
                alignment=2,
                fontName="Helvetica",
                fontSize=8,
                leading=10,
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

            # --- Page setup setup ---
            page_width, _ = landscape(A4)
            usable_width = (
                page_width - 40
            )  # accounting for left/right margins (20 each)

            # --- 1. Header Layout (Split 2-Column Design) ---
            header_left = [
                Paragraph(my_sacco.name.upper(), sacco_title_style),
                Spacer(1, 3),
                Paragraph(f"Reg No: {my_sacco.reg_no}", sacco_sub_style),
                Paragraph(f"Address: {my_sacco.address}", sacco_sub_style),
            ]
            header_right = [
                Paragraph("MEMBER STATEMENT", doc_title_style),
                Spacer(1, 4),
                Paragraph(
                    f"<b>Date:</b> {date.today().strftime('%d %b %Y')}",
                    ParagraphStyle("RSub", parent=sacco_sub_style, alignment=2),
                ),
            ]

            header_table = Table(
                [[header_left, header_right]],
                colWidths=[usable_width * 0.6, usable_width * 0.4],
            )
            header_table.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                        (
                            "LINEBELOW",
                            (0, 0),
                            (-1, -1),
                            1,
                            PRIMARY_COLOR,
                        ),  # Professional separation bar
                    ]
                )
            )
            elements.append(header_table)
            elements.append(Spacer(1, 12))

            # --- 2. Member Meta Cards ---
            meta_text_1 = f"<b>Member Name:</b> {name}<br/><b>Member No:</b> {sno}"
            meta_text_2 = f"<b>Company:</b> {company}<br/><b>Status:</b> Active"
            meta_table = Table(
                [
                    [
                        Paragraph(meta_text_1, cell_style_left),
                        Paragraph(meta_text_2, cell_style_left),
                    ]
                ],
                colWidths=[usable_width * 0.5, usable_width * 0.5],
            )
            meta_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), ROW_ALT_COLOR),
                        ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                        ("PADDING", (0, 0), (-1, -1), 8),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ]
                )
            )
            elements.append(meta_table)
            elements.append(Spacer(1, 15))

            # --- 3. Main Statement Table ---
            elements.append(Paragraph("Transaction History", section_heading))
            num_cols = self.table.columnCount()

            col_widths = [usable_width * 0.10, usable_width * 0.10, usable_width * 0.25]
            remaining_width = usable_width - sum(col_widths)
            col_widths.extend([remaining_width / (num_cols - 3)] * (num_cols - 3))

            # Build Header Row wrapped in Paragraphs
            headers = []
            for i in range(num_cols):
                txt = self.table.horizontalHeaderItem(i).text()
                style = cell_style_header_left if i < 3 else cell_style_header_right
                headers.append(Paragraph(txt, style))

            data = [headers]

            # Build Body Rows
            for row in range(self.table.rowCount()):
                row_data = []
                for col in range(num_cols):
                    item = self.table.item(row, col)
                    txt = item.text() if item else ""
                    style = cell_style_left if col < 3 else cell_style_right
                    row_data.append(Paragraph(txt, style))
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
                    # Totals Row highlight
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
                ]
            )

            # Alternating row background for body rows (Zebra striping)
            for r in range(1, last_row_idx):
                if r % 2 == 0:
                    t_style.add("BACKGROUND", (0, r), (-1, r), ROW_ALT_COLOR)

            table.setStyle(t_style)
            elements.append(table)
            elements.append(Spacer(1, 15))

            # --- 4. Loan Analysis Table ---
            loan_analysis_data = self._get_loan_analysis_data(conn, sno)
            if loan_analysis_data:
                elements.append(Paragraph("Loan Analysis", section_heading))
                la_col_widths = [
                    usable_width * 0.15,
                    usable_width * 0.4,
                    usable_width * 0.15,
                    usable_width * 0.15,
                    usable_width * 0.15,
                ]

                la_data = []
                for r_idx, row in enumerate(loan_analysis_data):
                    la_row = []
                    for c_idx, val in enumerate(row):
                        if r_idx == 0:
                            style = (
                                cell_style_header_left
                                if c_idx < 2
                                else cell_style_header_right
                            )
                        else:
                            style = cell_style_left if c_idx < 2 else cell_style_right
                        la_row.append(Paragraph(str(val), style))
                    la_data.append(la_row)

                la_table = Table(la_data, colWidths=la_col_widths, repeatRows=1)
                la_last_row = len(la_data) - 1  # Fixed typo bug here

                la_style = TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), SECONDARY_COLOR),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                        ("INNERGRID", (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                        (
                            "BACKGROUND",
                            (0, la_last_row),
                            (-1, la_last_row),
                            ROW_ALT_COLOR,
                        ),
                        (
                            "LINEABOVE",
                            (0, la_last_row),
                            (-1, la_last_row),
                            1,
                            SECONDARY_COLOR,
                        ),
                    ]
                )
                la_table.setStyle(la_style)
                elements.append(la_table)
                elements.append(Spacer(1, 15))

            # --- 5. Loan Guarantees Table ---
            loan_guarantee_data = self._get_loan_guarantee_data(conn, sno)
            if loan_guarantee_data:
                elements.append(Paragraph("Loan Guarantees", section_heading))
                lg_col_widths = [
                    usable_width * 0.4,
                    usable_width * 0.2,
                    usable_width * 0.2,
                    usable_width * 0.2,
                ]

                lg_data = []
                for r_idx, row in enumerate(loan_guarantee_data):
                    lg_row = []
                    for c_idx, val in enumerate(row):
                        if r_idx == 0:
                            style = (
                                cell_style_header_left
                                if c_idx < 3
                                else cell_style_header_right
                            )
                        else:
                            style = cell_style_left if c_idx < 3 else cell_style_right
                        lg_row.append(Paragraph(str(val), style))
                    lg_data.append(lg_row)

                lg_table = Table(lg_data, colWidths=lg_col_widths, repeatRows=1)
                lg_last_row = len(lg_data) - 1  # Fixed typo bug here

                lg_style = TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), SECONDARY_COLOR),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                        ("INNERGRID", (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                        (
                            "BACKGROUND",
                            (0, lg_last_row),
                            (-1, lg_last_row),
                            ROW_ALT_COLOR,
                        ),
                        (
                            "LINEABOVE",
                            (0, lg_last_row),
                            (-1, lg_last_row),
                            1,
                            SECONDARY_COLOR,
                        ),
                    ]
                )
                lg_table.setStyle(lg_style)
                elements.append(lg_table)

            # --- Build PDF ---
            doc = SimpleDocTemplate(
                filename,
                pagesize=landscape(A4),
                leftMargin=20,
                rightMargin=20,  # Added breathing room margins
                topMargin=20,
                bottomMargin=35,
            )
            doc.build(elements, canvasmaker=NumberedCanvas)

            # --- Preview UI Logic (Remains unchanged) ---
            preview_dialog = QDialog(self)
            preview_dialog.setWindowTitle("Member Statement Preview")
            preview_dialog.resize(400, 300)

            layout = QVBoxLayout(preview_dialog)
            viewer = QWebEngineView()
            layout.addWidget(viewer)

            def load_pdf():
                viewer.setUrl(QUrl.fromLocalFile(os.path.abspath(filename)))

            QTimer.singleShot(100, load_pdf)

            btn_layout = QHBoxLayout()
            save_btn = QPushButton("Save As")
            print_btn = QPushButton("Print")
            btn_layout.addWidget(save_btn)
            btn_layout.addWidget(print_btn)
            layout.addLayout(btn_layout)

            def save_pdf():
                downloads = os.path.join(os.path.expanduser("~"), "Downloads")
                clean_name = name.replace(" ", "_")
                default_path = os.path.join(downloads, f"{clean_name}_Statement.pdf")
                path, _ = QFileDialog.getSaveFileName(
                    preview_dialog, "Save PDF", default_path, "PDF Files (*.pdf)"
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
            QMessageBox.critical(self, "Printing Error", f"An error occurred:\n{e}")
        finally:
            try:
                if os.path.exists(filename):
                    os.remove(filename)
            except OSError:
                pass
    finally:
        conn.close()


class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, bg_image_path=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []
        self.bg_image_path = bg_image_path
        self.draw_background()

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()
        self.draw_background()

    def draw_background(self):
        width, height = self._pagesize
        self.saveState()

        # --- 1. Draw Light Blue Color Fill ---
        # You can use a standard color or a custom RGB hex
        light_blue = colors.Color(0.9, 0.95, 1)  # Very pale blue
        # Alternatively, use: light_blue = colors.hexColor("#E6F2FF")

        self.setFillColor(light_blue)
        # Draw a rectangle covering the whole page (no stroke/border here)
        self.rect(0, 0, width, height, stroke=0, fill=1)

        # --- 2. Draw Background Image (If exists) ---
        if self.bg_image_path:
            try:
                from reportlab.lib.utils import ImageReader

                img = ImageReader(self.bg_image_path)
                self.setFillAlpha(
                    0.1
                )  # Keep transparency low to see the blue through it
                self.drawImage(img, 0, 0, width=width, height=height)
            except Exception as e:
                print("Error loading background image:", e)

        self.restoreState()

    def draw_decorations(self, current_page, total_pages):
        """Draws the border and footer on all pages, but logo only on Page 1."""
        self.saveState()
        width, height = self._pagesize
        margin = 15

        # --- 1. Page Border (All Pages) ---
        self.setStrokeColor(colors.black)
        self.setLineWidth(1)
        self.rect(margin, margin, width - (margin * 2), height - (margin * 2))

        # --- 2. Top-Right Logo (ONLY ON FIRST PAGE) ---
        if current_page == 1:
            logo_path = resource_path("icons/banda_1__.ico")
            if os.path.exists(logo_path):
                logo_w, logo_h = 60, 60
                # Positioning at top right
                self.drawImage(
                    logo_path,
                    width - logo_w - 30,
                    height - logo_h - 30,
                    width=logo_w,
                    height=logo_h,
                    mask="auto",
                )

        # --- 3. Footer Info (All Pages) ---
        self.setFont("Helvetica", 8)

        # Date Printed (Bottom-Left)
        printed_date = datetime.now().strftime("%d-%b-%Y %H:%M")
        self.drawString(margin + 10, margin + 10, f"Date Printed: {printed_date}")

        # Page X of Y (Bottom-Right)
        page_text = f"Page {current_page} of {total_pages}"
        self.drawRightString(width - margin - 10, margin + 10, page_text)

        self.restoreState()

    def save(self):
        """Finalize the PDF by iterating through saved states."""
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)

            # 2. Draw Decorations (Border, Logo if Page 1, Page Numbers)
            self.draw_decorations(self.getPageNumber(), num_pages)

            # 3. Finalize current page
            canvas.Canvas.showPage(self)

        canvas.Canvas.save(self)
