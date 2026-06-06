import sys, os, re, io, html,tempfile, datetime, pandas as pd,traceback,  pymysql.cursors, webbrowser, shutil
import datetime
from PyQt5.QtWidgets import (
    QDialog, QScrollArea, QProgressDialog, QVBoxLayout,QFormLayout, QAbstractItemView, QGridLayout, QHBoxLayout, QPushButton, QFileDialog, QCompleter, QTableWidget,QTableWidgetItem,
    QTextEdit,QCheckBox,  QMessageBox, QWidget, QDateEdit, QLabel, QComboBox, QSizePolicy, QHeaderView,QLineEdit,QSplitter
)
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine

QtWebEngine.initialize()
from PyQt5.QtCore import QDate, Qt, QSize, QRectF, QSizeF, QPointF, QUrl, QTimer
from PyQt5.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PyQt5.QtGui import QTextDocument, QPixmap, QFont, QBrush, QDoubleValidator, QPainter,QIcon
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, BaseDocTemplate, PageTemplate, Frame
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch, mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from reportlab.lib.enums import TA_CENTER, TA_LEFT
from decimal import Decimal, InvalidOperation
from PyQt5.QtGui import QIcon,QFont,QColor
from PyQt5.QtWebEngineWidgets import QWebEngineView
from pdf2image import convert_from_path
from reportlab.pdfgen import canvas as pdfcanvas
 
from docx import Document
from reportlab.lib.pagesizes import A4, landscape
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment
from datetime import date, datetime, timedelta


from .member import get_members
from .loans_b2k import (load_ledgers)
from db_connection_b2k import get_connection

DATEEDIT_CALENDAR_STYLE = """
QDateEdit {
    background-color: white; border: 1px solid #ccc; padding: 4px;
}

QCalendarWidget QWidget { alternate-background-color: #e6f2ff;}

QCalendarWidget QToolButton { background-color: #0078d7; color: white; border: none;  margin: 2px;  padding: 5px; }

QCalendarWidget QMenu { background-color: #0078d7; color: white; }

QCalendarWidget QSpinBox { background-color: #0078d7;  color: white;  border: none; }

QCalendarWidget QAbstractItemView { selection-background-color: #3399ff; selection-color: white; }
"""


def resource_path(relative_path):
    """Get absolute path to resource (works in dev and PyInstaller exe)"""
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")
        
    return os.path.join(base_path, relative_path)

def get_resource_path(relative_path):

    if getattr(sys, 'frozen', False):
        # Path if running as .exe (PyInstaller)
        base_path = os.path.dirname(sys.executable)
    else:
        # Path if running as .py
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)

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

def format_date_for_table(value):
    """Return date formatted as dd-mm-yyyy for table display.
    Accepts date/datetime or string. Falls back to original string when parsing fails.
    """
    if value is None:
        return ""
    try:
        # datetime or date
        if hasattr(value, 'strftime'):
            return value.strftime("%d-%m-%Y")
        # string: try common formats
        s = str(value).strip()
        for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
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
        logo_path=row["logo_path"]
    )
    # finally:
    #     conn.close()

class SummaryStatementWidget(QWidget):
    """Statement viewer with filters and full column set."""

    def __init__(self, sno=None, parent=None, current_user=None):
        super().__init__(parent)
        self.sno = sno
        self.current_user = current_user
        self.setWindowTitle("Member Statement Summary")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))

        

        self.member_details = {}
        self.transactions = []  # each item has all numeric columns

        main = QVBoxLayout(self)

        # ---------- Filter Bar ----------
        bar = QHBoxLayout()

        # Member dropdown (non-editable, with built-in quick search)
        self.member_combo = QComboBox()
        self.member_combo.setEditable(False)              # ✅ user cannot type directly
        self.member_combo.addItem("Select Member", None)  # default placeholder
        self.member_combo.setFixedSize(200, 40)

        # Populate combo
        for m in get_members(as_tuples=False):
            self.member_combo.addItem(f"{m['name']}", m['sno'])
        bar.addWidget(QLabel("Member:"))
        bar.addWidget(self.member_combo)

        self.print_all_btn = QPushButton("Print ALL")
        bar.addWidget(self.print_all_btn)

        self.load_btn = QPushButton("⌛ Load Statement")
        bar.addWidget(self.load_btn)

        bar.addStretch()
        self.print_btn = QPushButton("👁️ Preview PDF")
        bar.addWidget(self.print_btn)

        main.addLayout(bar)

        # ---------- Preview ----------
        self.table = QTableWidget()
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.table.setColumnCount(9)  # number of columns in statement
        self.table.setHorizontalHeaderLabels([
            "Date", "Ref", "Description",
            "Share Capital", "Fees & Fines", "Contribution",
            "Loan", "Loan Repay", "Loan Interest"
        ])

        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
        """)

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        main.addWidget(self.table, 1)

        # ---------- Signals ----------
        self.load_btn.clicked.connect(self._load_statement)
        self.print_btn.clicked.connect(lambda: print_statement(self))
        
        self.print_all_btn.clicked.connect(lambda: print_all_statements(self))

        # Auto-load if sno given
        if self.sno:
            self._load_individual(self.sno)

    # --------------------------------------------------------------
    def _toggle_filters(self):
        """Reset filters and UI fields (widget always in individual mode)."""
        # member/date controls operate in individual mode only
        self.member_combo.setEnabled(True)
        self.from_date.setEnabled(True)
        self.to_date.setEnabled(True)

        # Reset input fields
        self.member_combo.setCurrentIndex(0)  # reset member selection
        self.from_date.setDate(QDate.currentDate().addMonths(-1))
        self.to_date.setDate(QDate.currentDate())

        # Reset preview table
        if hasattr(self, "table"):
            self.table.clearContents()
            self.table.setRowCount(0)

        # Reset internal state
        self.transactions = []
        self.member_details = {}

    def _configure_table(self, all_members=False):
        """
        Setup the table widget columns depending on mode.
        all_members: True → include 'Member' column, False → individual mode
        """
        if not hasattr(self, "table"):
            # from PyQt5.QtWidgets import QTableWidget
            self.table = QTableWidget()
            self.layout().addWidget(self.table, 1)

        if all_members:
            headers = [
                "Date", "Ref",  "Member", "Description",
                "Share Capital", "Fees & Fines", "Contribution",
                "Loan", "Loan Repay", "Loan Interest"
            ]
        else:
            headers = [
                "Date", "Ref",   "Description",
                "Share Capital", "Fees & Fines", "Contribution",
                "Loan", "Loan Repay", "Loan Interest"
            ]

        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        # self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.clearContents()
        self.table.setRowCount(0)


    # --------------------------------------------------------------
    def _load_statement(self):
        """Always operate in individual mode (only Member combo present).

        This slot is connected to a QPushButton.clicked signal which may pass
        a boolean checked state; do not accept any parameters. Acquire a DB
        connection here and pass it to the loader, ensuring it is closed.
        """
        self._configure_table(all_members=False)
        sno = self.member_combo.currentData()
        if not sno:
            QMessageBox.warning(self, "Missing", "Please select a member.")
            return

        conn = get_connection()
        try:
            # ensure get_current_sacco can use this connection if needed
            _ = get_current_sacco(conn)
            self._load_individual(conn, sno)
        finally:
            try:
                conn.close()
            except Exception:
                pass

   

    def _load_individual(self, conn, sno):
        """
        Load statement summary for a single member:
        - Opening balance row = totals before Jan 1 current year
        - Current-year detailed rows (contribs, loans, repayments)
        - Totals row at bottom.
        """
        from datetime import date
        year_start = date.today().replace(month=1, day=1)
        #last_year = year_start.year - 1
        current_year = year_start.year

        self.sno = sno
        self.transactions = []
        self.member_details = {}

        
        with conn.cursor() as c:
            # 1️⃣ Basic member info for header
            c.execute("SELECT sno, name, payroll, company_name FROM memberinfo WHERE sno=%s", (sno,))
            self.member_details = c.fetchone() or {}

            # 2️⃣ Opening totals before Jan 1
            prior = self._get_prior_totals(conn, sno)
            if any(prior.values()):
                self.transactions.append(dict(
                    tx_date=date(year_start.year , 1, 1),
                    ref="OPENING BAL",
                    description=f"Opening Bal as at 1 Jan {current_year}",
                    **prior
                ))

            # 3️⃣ Current-year Contributions
            c.execute("""
                SELECT trans_date AS tx_date, trans_no AS ref, category, description, amount
                FROM contributions
                WHERE sno=%s AND trans_date >= %s
            """, (sno, year_start))
            for r in c.fetchall():
                desc = r['description'] or ''
                category = r.get('category')
                amt = float(r['amount'] or 0)

                # Skip rows with no amount at all
                if amt == 0:
                    continue

                self.transactions.append(dict(
                        
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description=r['description'],  # keep actual description
                    share_capital=self._amount_if(r['amount'], r.get('category'), 'Share Capital'),
                    fees_fines=self._amount_if(r['amount'], r.get('category'), 'Fees/Fines'),
                    contribution=self._amount_if(r['amount'], r.get('category'), 'Contribution'),
                    loan=0, loan_repay=0, loan_interest=0
                ))

            # 4️⃣ Current-year Loans
            c.execute("""
                SELECT Loan_Date AS tx_date, Loan_no AS ref, Description, Loan_Amt
                FROM member_loans
                WHERE SNo=%s AND Loan_Date >= %s
                    AND (Status IS NULL OR Status <> 'Reversed')
            """, (sno, year_start))
            for r in c.fetchall():
                self.transactions.append(dict(
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description='Loan',
                    share_capital=0, fees_fines=0, contribution=0,
                    loan=float(r['Loan_Amt'] or 0),
                    loan_repay=0, loan_interest=0
                ))

            # 5️⃣ Current-year Loan Repays
            c.execute("""
                SELECT repayment_date AS tx_date, repayment_id AS ref,
                    Description, principal, loan_interest
                FROM loan_repayment
                WHERE Loan_no IN (
                    SELECT Loan_no FROM member_loans WHERE SNo=%s AND (Status IS NULL OR Status <> 'Reversed')
                )
                AND repayment_date >= %s
                AND (status IS NULL OR status <> 'Reversed')
            """, (sno, year_start))
            for r in c.fetchall():
                self.transactions.append(dict(
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description=r.get('Description') or 'Loan Repay',
                    share_capital=0, fees_fines=0, contribution=0,
                    loan=0,
                    loan_repay=float(r['principal'] or 0),
                    loan_interest=float(r['loan_interest'] or 0)
                ))
        

        # Sort and render
        self.transactions.sort(key=lambda x: x['tx_date'])
        self._render_statement()
    # --------------------------------------------------------------
    
    def _get_prior_totals(self,conn, sno):
        """
        Totals for everything before 1 Jan of the current year.
        Returns a dict; if all values are 0, member had no prior transactions.
        """
        
        year_start = date.today().replace(month=1, day=1)
        totals = dict(share_capital=0, fees_fines=0,
                    contribution=0, loan=0,
                    loan_repay=0, loan_interest=0)

        
        with conn.cursor() as c:
            # contributions / shares / fees (classify by description text)
            c.execute("""
                SELECT description, amount
                FROM contributions
                WHERE sno=%s AND trans_date < %s
            """, (sno, year_start))
            for r in c.fetchall():
                d = (r['description'] or '').lower()
                a = float(r['amount'] or 0)
                if 'share' in d:
                    totals['share_capital'] += a
                elif 'fee' in d or 'fine' in d:
                    totals['fees_fines'] += a
                elif 'contrib' in d:
                    totals['contribution'] += a

            # Loans issued before current year (principal issued)
            c.execute("""
                SELECT COALESCE(SUM(Loan_Amt),0) AS total_loan
                FROM member_loans
                WHERE SNo=%s AND Loan_Date < %s
            """, (sno, year_start))
            row = c.fetchone()
            totals['loan'] = float(row['total_loan'] or 0)

            # Repayments before current year: sum PRINCIPAL only and interest separately
            c.execute("""
                SELECT COALESCE(SUM(principal),0) AS total_principal_repay,
                    COALESCE(SUM(loan_interest),0) AS total_interest
                FROM loan_repayment
                WHERE Loan_no IN (SELECT Loan_no FROM member_loans WHERE SNo=%s)
                AND repayment_date < %s
            """, (sno, year_start))
            row = c.fetchone()
            totals['loan_repay']   = float(row['total_principal_repay'] or 0)
            totals['loan_interest'] = float(row['total_interest'] or 0)

        
        return totals
   

    def _classify(self, category):
        """Map category to one of the statement columns."""
        if not category:
            return None
        cat = category.lower()
        if "share" in cat:
            return "Share Capital"
        if "fee" in cat or "fine" in cat:
            return "Fees/Fines"
        if "contrib" in cat:
            return "Contribution"
        return None

    def _amount_if(self, amount, category, target_column):
        """Return amount if category maps to target column."""
        col = self._classify(category)
        if col == target_column:
            return float(amount or 0)
        return 0.0




    def _fmt(self, value):
        """Format numeric value with comma thousand separators and 2 decimals."""
        try:
            return f"{float(value):,.2f}"
        except Exception:
            return "0.00"

    # --------------------------------------------------------------
    def _render_statement(self):
        """Render member statement in a resizable QTableWidget with visible horizontal lines.
        Opening balance row (if present) is shown in bold and lightly highlighted.
        """
        if not hasattr(self, "table"):  # ensure table exists
            self.table = QTableWidget()
            self.table.setColumnCount(9)
            self.table.setHorizontalHeaderLabels([
                "Date", "Ref", "Description",
                "Share Capital", "Fees & Fines", "Contribution",
                "Loan", "Loan Repay", "Loan Interest"
            ])

            header = self.table.horizontalHeader()
            header.setStyleSheet("""
                QHeaderView::section {
                    border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                    background-color: #f7f7f7;         /* Optional: subtle background */
                    padding: 4px;
                }
            """)

            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

            self.table.setEditTriggers(QTableWidget.NoEditTriggers)
            # ensure gridlines are shown and color matches printed output
            self.table.setShowGrid(True)
            self.table.setStyleSheet("QTableView { gridline-color: #dcdcdc; }")
            self.layout().addWidget(self.table, 1)  # add to main layout if not yet added

        transactions = self.transactions
        self.table.setRowCount(len(transactions) + 1)  # extra row for totals

        totals = {k: 0.0 for k in ["share_capital", "fees_fines", "contribution",
                                "loan", "loan_repay", "loan_interest"]}
       
        # Populate rows
        for row, t in enumerate(transactions):
            totals['share_capital'] += float(t['share_capital'])
            totals['fees_fines'] += float(t['fees_fines'])
            totals['contribution'] += float(t['contribution'])
            totals['loan'] += float(t['loan'])
            totals['loan_repay'] += float(t['loan_repay'])
            totals['loan_interest'] += float(t['loan_interest'])

            # Date / Ref / Description
            date_item = QTableWidgetItem(format_date_for_table(t['tx_date']))
            ref_item = QTableWidgetItem(str(t['ref']))
            desc_item = QTableWidgetItem(str(t['description']))

            # If this is the opening balance row mark it bold and highlight
            is_opening = str(t.get('ref', '')).strip().upper().startswith("OPENING")
            if is_opening:
                for itm in (date_item, ref_item, desc_item):
                    f = itm.font()
                    f.setBold(True)
                    itm.setFont(f)
                    itm.setBackground(QBrush(Qt.lightGray))

            self.table.setItem(row, 0, date_item)
            self.table.setItem(row, 1, ref_item)
            self.table.setItem(row, 2, desc_item)

            # Format numeric columns with comma separators and align right
            col_values = [
                ('share_capital', 3),
                ('fees_fines', 4),
                ('contribution', 5),
                ('loan', 6),
                ('loan_repay', 7),
                ('loan_interest', 8)
            ]
            for key, col_idx in col_values:
                text = self._fmt(t.get(key, 0))
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if is_opening:
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                    item.setBackground(QBrush(Qt.lightGray))
                self.table.setItem(row, col_idx, item)

        # Add totals row at the bottom
        last_row = len(transactions)
        totals_label = QTableWidgetItem("Totals")
        f = totals_label.font()
        f.setBold(True)
        totals_label.setFont(f)
        totals_label.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        # Set background color for totals label
        totals_label.setBackground(QBrush(QColor('#e0e0e0')))
        self.table.setItem(last_row, 0, totals_label)
        self.table.setSpan(last_row, 0, 1, 3)  # span first three columns

        # Totals cells formatted and bold and ensure a top border visual by applying background/font
        totals_map = [
            ('share_capital', 3),
            ('fees_fines', 4),
            ('contribution', 5),
            ('loan', 6),
            ('loan_repay', 7),
            ('loan_interest', 8)
        ]
        for key, col_idx in totals_map:
            item = QTableWidgetItem(self._fmt(totals[key]))
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            item.setBackground(QBrush(QColor('#e0e0e0')))
            self.table.setItem(last_row, col_idx, item)

        # Optional: resize columns to contents
        self.table.resizeColumnsToContents()

    def _fetch_loan_repay_analysis(self, conn, sno=None):
        """
        Return list of dicts:
            loan_no, description, payable, paid, balance, pending_int

        'paid' is now the SUM of principal payments only (r.principal).
        'balance' is calculated as Loan_Amt - principal_paid.
        Only loans with positive principal balance are returned.
        """
        rows = []
        
        with conn.cursor() as c:
            base = """
                SELECT
                    l.Loan_no,
                    l.folio_no AS description,
                    l.Loan_Amt AS payable,
                    COALESCE(SUM(r.principal),0) AS paid,
                    (l.Loan_Amt - COALESCE(SUM(r.principal),0)) AS balance,
                    COALESCE(SUM(r.loan_interest),0) AS int_paid
                FROM member_loans l
                LEFT JOIN loan_repayment r ON r.Loan_no = l.Loan_no
                WHERE l.Status IN ('Pending','Active')
            """
            params = []
            if sno:
                base += " AND l.SNo=%s"
                params.append(sno)

            base += """
                GROUP BY l.Loan_no, l.folio_no, l.Loan_Amt
                HAVING (l.Loan_Amt - COALESCE(SUM(r.principal),0)) > 0
            """

            c.execute(base, params)

            for r in c.fetchall():
                rows.append(dict(
                    loan_no=r["Loan_no"],
                    description=r["description"] or "",
                    payable=float(r["payable"] or 0),
                    paid=float(r["paid"] or 0),               # principal paid
                    balance=float(r["balance"] or 0),         # Loan_Amt - principal_paid
                    pending_int=float(r["int_paid"] or 0)
                ))
       
        return rows



    # --------------------------------------------------------------
    def _fetch_loan_guarantees(self, conn, sno=None):
        """
        Build a list of dicts:
            Guaranteed Member, Loan No, Dated, Amount (Guaranteed_Amount - Relieved)
        If sno is None → all members’ guarantees; else → only loans this member guaranteed.
        """
        rows = []
        
        with conn.cursor() as c:
            q = """
                SELECT m.name AS guaranteed_name,
                    g.Loan_no,
                    g.Dated,
                    g.Guaranteed_Amount,
                    COALESCE(g.Relieved,0) AS relieved
                FROM loan_guarantor g
                JOIN memberinfo m ON m.sno = g.guarantor_SNo
            """
            params = []
            if sno:
                q += " WHERE g.guarantor_SNo = %s"
                params.append(sno)
            c.execute(q, params)

            for r in c.fetchall():
                amt = float(r["Guaranteed_Amount"] or 0) - float(r["relieved"] or 0)
                rows.append(dict(
                    member=r["guaranteed_name"],
                    loan_no=r["Loan_no"],
                    dated=r["Dated"],
                    amount=amt
                ))
        
        return rows



    def _get_loan_analysis_data(self, conn, sno=None):
        """Return list of lists suitable for ReportLab Table (first row = headers)"""
        rows = self._fetch_loan_repay_analysis(conn, sno)
        # if not rows:
        #     return []

        # Header row
        data = [["Loan No", "Description", "Payable", "Paid", "Loan Balance"]]

        totals = dict(payable=0, paid=0, balance=0)

        for r in rows:
            data.append([
                r["loan_no"],
                r["description"],
                f"{r['payable']:,.2f}",
                f"{r['paid']:,.2f}",
                f"{r['balance']:,.2f}"
            ])
            totals["payable"] += r["payable"]
            totals["paid"] += r["paid"]
            totals["balance"] += r["balance"]

        # Totals row
        data.append([
            "TOTAL",
            "",
            f"{totals['payable']:,.2f}",
            f"{totals['paid']:,.2f}",
            f"{totals['balance']:,.2f}"
        ])
        return data

    def _get_loan_guarantee_data(self, conn, sno=None):
        """Return list of lists suitable for ReportLab Table (first row = headers)"""
        rows =self._fetch_loan_guarantees(conn, sno)
        data = [["Guaranteed Member", "Loan No", "Dated", "Amount"]]

        total = 0.0
        if not rows:
            data.append(["No guarantees found", "", "", "0.00"])
        else:
            for r in rows:
                amt = float(r.get("amount", 0) or 0)
                total += amt
                data.append([
                    r["member"],
                    r["loan_no"],
                    str(r["dated"]),
                    f"{amt:,.2f}"
                ])
        # Totals row
        data.append(["TOTAL", "", "", f"{total:,.2f}"])
        return data
  
    def _fetch_member_data_silently(self, conn, sno):
        """Fetches data from DB and returns (details_dict, transactions_list)."""
       
        year_start = date.today().replace(month=1, day=1)
        
        # Reuse your logic from _load_individual but return data instead of rendering
        # This is a condensed version of your SQL logic:
        transactions = []
        # conn = get_connection()
        # try:
        with conn.cursor() as c:
            c.execute("SELECT sno, name, payroll, company_name FROM memberinfo WHERE sno=%s", (sno,))
            details = c.fetchone() or {}

            # 1. Opening Balances
            prior = self._get_prior_totals(conn, sno)
            if any(prior.values()):
                transactions.append(dict(
                    tx_date=date(year_start.year, 1, 1),
                    ref="OPENING BAL",
                    description=f"Opening Bal as at 1 Jan {year_start.year}",
                    **prior
                ))

            # 2. Contributions
            c.execute("SELECT trans_date AS tx_date, trans_no AS ref, category, description, amount FROM contributions WHERE sno=%s AND trans_date >= %s", (sno, year_start))
            for r in c.fetchall():
                amt = float(r['amount'] or 0)
                if amt == 0: continue
                transactions.append(dict(
                    tx_date=r['tx_date'], ref=r['ref'], description=r['description'],
                    share_capital=self._amount_if(r['amount'], r.get('category'), 'Share Capital'),
                    fees_fines=self._amount_if(r['amount'], r.get('category'), 'Fees/Fines'),
                    contribution=self._amount_if(r['amount'], r.get('category'), 'Contribution'),
                    loan=0, loan_repay=0, loan_interest=0
                ))

            # 4️⃣ Current-year Loans
            c.execute("""
                SELECT Loan_Date AS tx_date, Loan_no AS ref, Description, Loan_Amt
                FROM member_loans
                WHERE SNo=%s AND Loan_Date >= %s
                    AND (Status IS NULL OR Status <> 'Reversed')
            """, (sno, year_start))
            for r in c.fetchall():
                transactions.append(dict(
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description='Loan',
                    share_capital=0, fees_fines=0, contribution=0,
                    loan=float(r['Loan_Amt'] or 0),
                    loan_repay=0, loan_interest=0
                ))

            # 5️⃣ Current-year Loan Repays
            c.execute("""
                SELECT repayment_date AS tx_date, repayment_id AS ref,
                    Description, principal, loan_interest
                FROM loan_repayment
                WHERE Loan_no IN (
                    SELECT Loan_no FROM member_loans WHERE SNo=%s AND (Status IS NULL OR Status <> 'Reversed')
                )
                AND repayment_date >= %s
                AND (status IS NULL OR status <> 'Reversed')
            """, (sno, year_start))
            for r in c.fetchall():
                transactions.append(dict(
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description=r.get('Description') or 'Loan Repay',
                    share_capital=0, fees_fines=0, contribution=0,
                    loan=0,
                    loan_repay=float(r['principal'] or 0),
                    loan_interest=float(r['loan_interest'] or 0)
                ))
            transactions.sort(key=lambda x: x['tx_date'])
            return details, transactions

       

    def _generate_pdf_file(self, conn, filename, member_details, transactions):
        """Builds the ReportLab document using the styling from your print_statement."""
        my_sacco = get_current_sacco(conn)
        styles = getSampleStyleSheet()
        elements = []

        # --- Advanced Typography & Branding Styles ---
        PRIMARY_COLOR = colors.HexColor("#1E293B")  # Deep Slate
        SECONDARY_COLOR = colors.HexColor("#475569") # Muted Slate
        BORDER_COLOR = colors.HexColor("#E2E8F0")    # Soft Grey
        ROW_ALT_COLOR = colors.HexColor("#F8FAFC")   # Zebra striping

        sacco_title_style = ParagraphStyle(
            name="SaccoTitle", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=14, leading=16, textColor=PRIMARY_COLOR
        )
        sacco_sub_style = ParagraphStyle(
            name="SaccoSub", parent=styles["Normal"],
            fontName="Helvetica", fontSize=9, leading=11, textColor=SECONDARY_COLOR
        )
        doc_title_style = ParagraphStyle(
            name="DocTitle", parent=styles["Normal"], alignment=2, # Right aligned
            fontName="Helvetica-Bold", fontSize=16, leading=18, textColor=PRIMARY_COLOR
        )
        section_heading = ParagraphStyle(
            name="SectionHeading", parent=styles["Heading3"],
            fontName="Helvetica-Bold", fontSize=11, leading=14,
            textColor=PRIMARY_COLOR, spaceBefore=12, spaceAfter=4
        )
        cell_style_left = ParagraphStyle(
            name="CellLeft", parent=styles["Normal"],
            fontName="Helvetica", fontSize=8, leading=10, textColor=PRIMARY_COLOR
        )
        cell_style_right = ParagraphStyle(
            name="CellRight", parent=styles["Normal"], alignment=2,
            fontName="Helvetica", fontSize=8, leading=10, textColor=PRIMARY_COLOR
        )
        cell_style_header_left = ParagraphStyle(
            name="CellHeaderLeft", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
        )
        cell_style_header_right = ParagraphStyle(
            name="CellHeaderRight", parent=styles["Normal"], alignment=2,
            fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
        )

        # --- Page dimensions ---
        page_width, _ = landscape(A4)
        usable_width = page_width - 40 # Accounting for left/right margins (20 each)

        # --- 1. Header Layout (Split 2-Column Design) ---
        header_left = [
            Paragraph(my_sacco.name.upper(), sacco_title_style),
            Spacer(1, 3),
            Paragraph(f"Reg No: {my_sacco.reg_no}", sacco_sub_style),
            Paragraph(f"Address: {my_sacco.address}", sacco_sub_style),
        ]
    
        current_date = datetime.now().strftime('%d %b %Y')
        header_right = [
            Paragraph("MEMBER STATEMENT", doc_title_style),
            Spacer(1, 4),
            Paragraph(f"<b>Date:</b> {current_date}", ParagraphStyle('RSub', parent=sacco_sub_style, alignment=2))
        ]
    
        header_table = Table([[header_left, header_right]], colWidths=[usable_width * 0.6, usable_width * 0.4])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('LEFTPADDING', (0,0), (-1,-1), 0),
            ('RIGHTPADDING', (0,0), (-1,-1), 0),
            ('BOTTOMPADDING', (0,0), (-1,-1), 10),
            ('LINEBELOW', (0,0), (-1,-1), 1, PRIMARY_COLOR) 
        ]))
        elements.append(header_table)
        elements.append(Spacer(1, 12))

        # --- 2. Member Meta Cards ---
        name = member_details.get('name', 'Unknown')
        sno = member_details.get('sno', '')
        company = member_details.get('company_name', '')
    
        meta_text_1 = f"<b>Member Name:</b> {name}<br/><b>Member No:</b> {sno}"
        meta_text_2 = f"<b>Company:</b> {company}<br/><b>Status:</b> Active"
        meta_table = Table(
            [[Paragraph(meta_text_1, cell_style_left), Paragraph(meta_text_2, cell_style_left)]], 
            colWidths=[usable_width * 0.5, usable_width * 0.5]
        )
        meta_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), ROW_ALT_COLOR),
            ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
            ('PADDING', (0, 0), (-1, -1), 8),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        elements.append(meta_table)
        elements.append(Spacer(1, 15))

        # --- 3. Main Transaction Table Data Processing ---
        elements.append(Paragraph("Transaction History", section_heading))
        raw_headers = ["Date", "Ref", "Description", "Share Capital", "Fees & Fines", "Contribution", "Loan", "Loan Repay", "Loan Interest"]
    
        # Wrap headers cleanly in Paragraph objects
        headers = []
        for idx, txt in enumerate(raw_headers):
            style = cell_style_header_left if idx < 3 else cell_style_header_right
            headers.append(Paragraph(txt, style))
        data = [headers]
        
        totals = {k: 0.0 for k in ["share_capital", "fees_fines", "contribution", "loan", "loan_repay", "loan_interest"]}

        # Process and wrap transaction items
        for t in transactions:
            row = [
                Paragraph(format_date_for_table(t['tx_date']), cell_style_left),
                Paragraph(str(t.get('ref', '')), cell_style_left),
                Paragraph(str(t.get('description', '')), cell_style_left),
                Paragraph(self._fmt(t.get('share_capital', 0)), cell_style_right),
                Paragraph(self._fmt(t.get('fees_fines', 0)), cell_style_right),
                Paragraph(self._fmt(t.get('contribution', 0)), cell_style_right),
                Paragraph(self._fmt(t.get('loan', 0)), cell_style_right),
                Paragraph(self._fmt(t.get('loan_repay', 0)), cell_style_right),
                Paragraph(self._fmt(t.get('loan_interest', 0)), cell_style_right)
            ]
            data.append(row)
            for k in totals: 
                totals[k] += float(t.get(k, 0))

        # Add Totals Row wrapped in Paragraph objects
        totals_row = [
            Paragraph("<b>TOTALS</b>", cell_style_left),
            Paragraph("", cell_style_left),
            Paragraph("", cell_style_left)
        ]
        for k in ["share_capital", "fees_fines", "contribution", "loan", "loan_repay", "loan_interest"]:
            totals_row.append(Paragraph(f"<b>{self._fmt(totals[k])}</b>", cell_style_right))
        data.append(totals_row)

        # Calculate precise column allocations
        col_widths = [usable_width * 0.10, usable_width * 0.10, usable_width * 0.22]
        remaining = usable_width - sum(col_widths)
        col_widths.extend([remaining / 6] * 6)

        table = Table(data, colWidths=col_widths, repeatRows=1, splitByRow=1)
        last_row_idx = len(data) - 1
    
        t_style = TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), PRIMARY_COLOR),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
            ('INNERGRID', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
            # Totals highlighted bar styling
            ('BACKGROUND', (0, last_row_idx), (-1, last_row_idx), ROW_ALT_COLOR),
            ('LINEABOVE', (0, last_row_idx), (-1, last_row_idx), 1, PRIMARY_COLOR),
        ])
    
        # Alternating row background for transaction records
        for r in range(1, last_row_idx):
            if r % 2 == 0:
                t_style.add('BACKGROUND', (0, r), (-1, r), ROW_ALT_COLOR)
            
        table.setStyle(t_style)
        elements.append(table)

        # --- 4. Sub-Tables: Loan Analysis & Guarantees ---
        sno = member_details.get('sno')
        for title, func in [("Loan Analysis", self._get_loan_analysis_data), ("Loan Guarantees", self._get_loan_guarantee_data)]:
            raw_sub_data = func(conn, sno)
            if raw_sub_data:
                elements.append(Paragraph(title, section_heading))
            
                # Format and structurally wrap all inner text metrics safely
                formatted_sub_data = []
                for r_idx, row in enumerate(raw_sub_data):
                    sub_row = []
                    for c_idx, val in enumerate(row):
                        if r_idx == 0:
                            style = cell_style_header_left if c_idx < 2 else cell_style_header_right
                        else:
                            style = cell_style_left if c_idx < 2 else cell_style_right
                        sub_row.append(Paragraph(str(val), style))
                    formatted_sub_data.append(sub_row)

                sub_num_cols = len(formatted_sub_data[0])
                t_obj = Table(formatted_sub_data, colWidths=[usable_width / sub_num_cols] * sub_num_cols, repeatRows=1)
                l_row = len(formatted_sub_data) - 1
            
                t_obj.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), SECONDARY_COLOR),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('TOPPADDING', (0, 0), (-1, -1), 5),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                    ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ('INNERGRID', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                    # Totals line break accents
                    ('BACKGROUND', (0, l_row), (-1, l_row), ROW_ALT_COLOR),
                    ('LINEABOVE', (0, l_row), (-1, l_row), 1, SECONDARY_COLOR),
                ]))
                elements.append(t_obj)

        # --- Build Document Frame ---
        doc = SimpleDocTemplate(
            filename, 
            pagesize=landscape(A4), 
            leftMargin=20, rightMargin=20, # Breathing room expansion
            topMargin=20, bottomMargin=35
        )
        doc.build(elements, canvasmaker=NumberedCanvas)   

    

def print_all_statements(parent_widget):
    """
    Orchestrator to print all member statements.
    parent_widget: An instance of SummaryStatementWidget
    """

    conn = get_connection()
    my_sacco = get_current_sacco(conn)
    try:
        members = get_members(as_tuples=False)
        if not members:
            QMessageBox.warning(parent_widget, "No Members", "No members found in the database.")
            return

        # 1. Ask user where to save the files
        folder = QFileDialog.getExistingDirectory(parent_widget, "Select Folder to Save Statements")
        if not folder:
            return

        # 2. Setup Progress Dialog
        progress = QProgressDialog("Processing Bulk Statements...", "Cancel", 0, len(members), parent_widget)
        progress.setWindowModality(Qt.WindowModal)
        progress.show()

        success_count = 0
        for i, m in enumerate(members):
            if progress.wasCanceled():
                break
            
            sno = m['sno']
            name = m['name']
        
            try:
                # 3. Fetch data using the class method
                member_details, transactions = parent_widget._fetch_member_data_silently(conn, sno)
            
                # 4. Define filename: MemberName_Statement.pdf
                clean_name = "".join(x for x in name if x.isalnum() or x in "._- ")
                filename = os.path.join(folder, f"{clean_name}_Statement.pdf")
            
                # 5. Generate PDF using the class method
                parent_widget._generate_pdf_file(conn, filename, member_details, transactions)
                success_count += 1
            
            except Exception as e:
                print(f"Failed to generate for {name}")
                traceback.print_exc()

            progress.setValue(i + 1)
                
        QMessageBox.information(parent_widget, "Finished", f"Successfully saved {success_count} statements to:\n{folder}")
    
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
            SECONDARY_COLOR = colors.HexColor("#475569") # Muted Slate
            BORDER_COLOR = colors.HexColor("#E2E8F0")    # Soft Grey
            ROW_ALT_COLOR = colors.HexColor("#F8FAFC")   # Zebra striping

            # Typographic variations
            sacco_title_style = ParagraphStyle(
                name="SaccoTitle", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=14, leading=16, textColor=PRIMARY_COLOR
            )
            sacco_sub_style = ParagraphStyle(
                name="SaccoSub", parent=styles["Normal"],
                fontName="Helvetica", fontSize=9, leading=11, textColor=SECONDARY_COLOR
            )
            doc_title_style = ParagraphStyle(
                name="DocTitle", parent=styles["Normal"], alignment=2, # Right aligned
                fontName="Helvetica-Bold", fontSize=16, leading=18, textColor=PRIMARY_COLOR
            )
            section_heading = ParagraphStyle(
                name="SectionHeading", parent=styles["Heading3"],
                fontName="Helvetica-Bold", fontSize=11, leading=14,
                textColor=PRIMARY_COLOR, spaceBefore=10, spaceAfter=4
            )
            cell_style_left = ParagraphStyle(
                name="CellLeft", parent=styles["Normal"],
                fontName="Helvetica", fontSize=8, leading=10, textColor=PRIMARY_COLOR
            )
            cell_style_right = ParagraphStyle(
                name="CellRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica", fontSize=8, leading=10, textColor=PRIMARY_COLOR
            )
            cell_style_header_left = ParagraphStyle(
                name="CellHeaderLeft", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
            )
            cell_style_header_right = ParagraphStyle(
                name="CellHeaderRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
            )

            # --- Page setup setup ---
            page_width, _ = landscape(A4)
            usable_width = page_width - 40 # accounting for left/right margins (20 each)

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
                Paragraph(f"<b>Date:</b> {date.today().strftime('%d %b %Y')}", ParagraphStyle('RSub', parent=sacco_sub_style, alignment=2))
            ]
            
            header_table = Table([[header_left, header_right]], colWidths=[usable_width * 0.6, usable_width * 0.4])
            header_table.setStyle(TableStyle([
                ('VALIGN', (0,0), (-1,-1), 'TOP'),
                ('LEFTPADDING', (0,0), (-1,-1), 0),
                ('RIGHTPADDING', (0,0), (-1,-1), 0),
                ('BOTTOMPADDING', (0,0), (-1,-1), 10),
                ('LINEBELOW', (0,0), (-1,-1), 1, PRIMARY_COLOR) # Professional separation bar
            ]))
            elements.append(header_table)
            elements.append(Spacer(1, 12))

            # --- 2. Member Meta Cards ---
            meta_text_1 = f"<b>Member Name:</b> {name}<br/><b>Member No:</b> {sno}"
            meta_text_2 = f"<b>Company:</b> {company}<br/><b>Status:</b> Active"
            meta_table = Table(
                [[Paragraph(meta_text_1, cell_style_left), Paragraph(meta_text_2, cell_style_left)]], 
                colWidths=[usable_width*0.5, usable_width*0.5]
            )
            meta_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), ROW_ALT_COLOR),
                ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                ('PADDING', (0, 0), (-1, -1), 8),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ]))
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

            t_style = TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), PRIMARY_COLOR),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                ('INNERGRID', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                # Totals Row highlight
                ('BACKGROUND', (0, last_row_idx), (-1, last_row_idx), ROW_ALT_COLOR),
                ('LINEABOVE', (0, last_row_idx), (-1, last_row_idx), 1, PRIMARY_COLOR),
            ])
            
            # Alternating row background for body rows (Zebra striping)
            for r in range(1, last_row_idx):
                if r % 2 == 0:
                    t_style.add('BACKGROUND', (0, r), (-1, r), ROW_ALT_COLOR)

            table.setStyle(t_style)
            elements.append(table)
            elements.append(Spacer(1, 15))

            # --- 4. Loan Analysis Table ---
            loan_analysis_data = self._get_loan_analysis_data(conn, sno)
            if loan_analysis_data:
                elements.append(Paragraph("Loan Analysis", section_heading))
                la_col_widths = [usable_width * 0.15, usable_width * 0.4, usable_width * 0.15, usable_width * 0.15, usable_width * 0.15]
                
                la_data = []
                for r_idx, row in enumerate(loan_analysis_data):
                    la_row = []
                    for c_idx, val in enumerate(row):
                        if r_idx == 0:
                            style = cell_style_header_left if c_idx < 2 else cell_style_header_right
                        else:
                            style = cell_style_left if c_idx < 2 else cell_style_right
                        la_row.append(Paragraph(str(val), style))
                    la_data.append(la_row)

                la_table = Table(la_data, colWidths=la_col_widths, repeatRows=1)
                la_last_row = len(la_data) - 1  # Fixed typo bug here
                
                la_style = TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), SECONDARY_COLOR),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('TOPPADDING', (0, 0), (-1, -1), 5),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                    ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ('INNERGRID', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                    ('BACKGROUND', (0, la_last_row), (-1, la_last_row), ROW_ALT_COLOR),
                    ('LINEABOVE', (0, la_last_row), (-1, la_last_row), 1, SECONDARY_COLOR),
                ])
                la_table.setStyle(la_style)
                elements.append(la_table)
                elements.append(Spacer(1, 15))

            # --- 5. Loan Guarantees Table ---
            loan_guarantee_data = self._get_loan_guarantee_data(conn, sno)
            if loan_guarantee_data:
                elements.append(Paragraph("Loan Guarantees", section_heading))
                lg_col_widths = [usable_width * 0.4, usable_width * 0.2, usable_width * 0.2, usable_width * 0.2]
                
                lg_data = []
                for r_idx, row in enumerate(loan_guarantee_data):
                    lg_row = []
                    for c_idx, val in enumerate(row):
                        if r_idx == 0:
                            style = cell_style_header_left if c_idx < 3 else cell_style_header_right
                        else:
                            style = cell_style_left if c_idx < 3 else cell_style_right
                        lg_row.append(Paragraph(str(val), style))
                    lg_data.append(lg_row)

                lg_table = Table(lg_data, colWidths=lg_col_widths, repeatRows=1)
                lg_last_row = len(lg_data) - 1  # Fixed typo bug here
                
                lg_style = TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), SECONDARY_COLOR),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('TOPPADDING', (0, 0), (-1, -1), 5),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                    ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ('INNERGRID', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                    ('BACKGROUND', (0, lg_last_row), (-1, lg_last_row), ROW_ALT_COLOR),
                    ('LINEABOVE', (0, lg_last_row), (-1, lg_last_row), 1, SECONDARY_COLOR),
                ])
                lg_table.setStyle(lg_style)
                elements.append(lg_table)

            # --- Build PDF ---
            doc = SimpleDocTemplate(
                filename,
                pagesize=landscape(A4),
                leftMargin=20, rightMargin=20, # Added breathing room margins
                topMargin=20, bottomMargin=35
            )
            doc.build(elements, canvasmaker=NumberedCanvas)

            # --- Preview UI Logic (Remains unchanged) ---
            preview_dialog = QDialog(self)
            preview_dialog.setWindowTitle("Member Statement Preview")
            preview_dialog.resize(800, 600)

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
                path, _ = QFileDialog.getSaveFileName(preview_dialog, "Save PDF", default_path, "PDF Files (*.pdf)")
                if path:
                    shutil.copyfile(filename, path)
                    QMessageBox.information(preview_dialog, "Saved", f"Saved to:\n{path}")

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



class StatementWidget(QWidget):
    """Statement viewer with filters and full column set."""

    def __init__(self, sno=None, parent=None, current_user=None):
        super().__init__(parent)
        self.sno = sno
        self.current_user = current_user
        self.setWindowTitle("Member Statement")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        

        self.member_details = {}
        self.transactions = []  # each item has all numeric columns

        main = QVBoxLayout(self)

        # ---------- Filter Bar ----------
        bar = QHBoxLayout()

        # Member dropdown (non-editable, with built-in quick search)
        self.member_combo = QComboBox()
        self.member_combo.setEditable(False)              # ✅ user cannot type directly
        self.member_combo.addItem("Select Member", None)  # default placeholder
        self.member_combo.setFixedSize(200, 40)

        # Populate combo
        for m in get_members(as_tuples=False):
            self.member_combo.addItem(f"{m['name']}", m['sno'])
        bar.addWidget(QLabel("Member:"))
        bar.addWidget(self.member_combo)

        self.print_all_btn = QPushButton("Print ALL")
        bar.addWidget(self.print_all_btn)

        self.load_btn = QPushButton("⌛ Load Statement")
        bar.addWidget(self.load_btn)

        bar.addStretch()
        self.print_btn = QPushButton("👁️ Preview PDF")
        bar.addWidget(self.print_btn)

        main.addLayout(bar)

        # ---------- Preview ----------
        self.table = QTableWidget()
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.table.setColumnCount(9)  # number of columns in statement
        self.table.setHorizontalHeaderLabels([
            "Date", "Ref", "Description",
            "Share Capital", "Fees & Fines", "Contribution",
            "Loan", "Loan Repay", "Loan Interest"
        ])

        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
        """)

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        main.addWidget(self.table, 1)

        # ---------- Signals ----------
        self.load_btn.clicked.connect(self._load_statement)
        self.print_btn.clicked.connect(lambda: print_statement(self))
        self.print_all_btn.clicked.connect(lambda: print_all_statements(self))

        # Auto-load if sno given
        if self.sno:
            self._load_individual(self.sno)

    # --------------------------------------------------------------
    def _toggle_filters(self):
        """Reset filters and UI fields (widget always in individual mode)."""
        # member/date controls operate in individual mode only
        self.member_combo.setEnabled(True)
        self.from_date.setEnabled(True)
        self.to_date.setEnabled(True)

        # Reset input fields
        self.member_combo.setCurrentIndex(0)  # reset member selection
        self.from_date.setDate(QDate.currentDate().addMonths(-1))
        self.to_date.setDate(QDate.currentDate())

        # Reset preview table
        if hasattr(self, "table"):
            self.table.clearContents()
            self.table.setRowCount(0)

        # Reset internal state
        self.transactions = []
        self.member_details = {}

    def _configure_table(self, all_members=False):
        """
        Setup the table widget columns depending on mode.
        all_members: True → include 'Member' column, False → individual mode
        """
        if not hasattr(self, "table"):
            # from PyQt5.QtWidgets import QTableWidget
            self.table = QTableWidget()
            self.layout().addWidget(self.table, 1)

        if all_members:
            headers = [
                "Date", "Ref",  "Member", "Description",
                "Share Capital", "Fees & Fines", "Contribution",
                "Loan", "Loan Repay", "Loan Interest"
            ]
        else:
            headers = [
                "Date", "Ref",   "Description",
                "Share Capital", "Fees & Fines", "Contribution",
                "Loan", "Loan Repay", "Loan Interest"
            ]

        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        # self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.clearContents()
        self.table.setRowCount(0)


    # --------------------------------------------------------------
    def _load_statement(self):
        """Always operate in individual mode (only Member combo present).

        This slot is connected to a QPushButton.clicked signal which may pass
        a boolean checked state; do not accept any parameters. Acquire a DB
        connection here and pass it to the loader, ensuring it is closed.
        """
        self._configure_table(all_members=False)
        sno = self.member_combo.currentData()
        if not sno:
            QMessageBox.warning(self, "Missing", "Please select a member.")
            return

        conn = get_connection()
        try:
            # ensure get_current_sacco can use this connection if needed
            _ = get_current_sacco(conn)
            self._load_individual(conn, sno)
        finally:
            try:
                conn.close()
            except Exception:
                pass

    

    def _load_individual(self,conn, sno):
        """
        Load statement for a single member by collecting all transactions
        from the very beginning (no opening-balance row, no year filter).

        This version:
        - does NOT call _get_prior_totals or insert an "OPENING BAL" row
        - collects all contributions, loans and repayments for the member
          (no date >= filter)
        - sorts and renders the full activity
        """
        self.sno = sno
        self.transactions = []
        self.member_details = {}

        # conn = get_connection()
        # try:
        with conn.cursor() as c:
            # Basic member info for header
            c.execute("SELECT sno, name, payroll, company_name FROM memberinfo WHERE sno=%s", (sno,))
            self.member_details = c.fetchone() or {}

            # All contributions for this member (no date filter)
            c.execute("""
                SELECT trans_date AS tx_date, trans_no AS ref, category, description, amount
                FROM contributions
                WHERE sno=%s
            """, (sno,))
            for r in c.fetchall():
                amt = float(r['amount'] or 0)
                if amt == 0:
                    continue
                self.transactions.append(dict(
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description=r['description'] or '',
                    share_capital=self._amount_if(r['amount'], r.get('category'), 'Share Capital'),
                    fees_fines=self._amount_if(r['amount'], r.get('category'), 'Fees/Fines'),
                    contribution=self._amount_if(r['amount'], r.get('category'), 'Contribution'),
                    loan=0, loan_repay=0, loan_interest=0
                ))

            # All loans for this member (no date filter)
            c.execute("""
                SELECT Loan_Date AS tx_date, Loan_no AS ref, Description, Loan_Amt
                FROM member_loans
                WHERE SNo=%s
                    AND (Status IS NULL OR Status <> 'Reversed')
            """, (sno,))
            for r in c.fetchall():
                self.transactions.append(dict(
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description='Loan',
                    share_capital=0, fees_fines=0, contribution=0,
                    loan=float(r['Loan_Amt'] or 0),
                    loan_repay=0, loan_interest=0
                ))

            # All repayments for this member's loans (no date filter)
            c.execute("""
                SELECT repayment_date AS tx_date, repayment_id AS ref,
                    Description, principal, loan_interest
                FROM loan_repayment
                WHERE Loan_no IN (
                    SELECT Loan_no FROM member_loans
                    WHERE SNo=%s AND (Status IS NULL OR Status <> 'Reversed')
                )
                AND (status IS NULL OR status <> 'Reversed')
            """, (sno,))
            for r in c.fetchall():
                self.transactions.append(dict(
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description=r.get('Description') or 'Loan Repay',
                    share_capital=0, fees_fines=0, contribution=0,
                    loan=0,
                    loan_repay=float(r['principal'] or 0),
                    loan_interest=float(r['loan_interest'] or 0)
                ))
        # finally:
        #     conn.close()

        # Sort by transaction date and render
        self.transactions.sort(key=lambda x: x['tx_date'] if x.get('tx_date') is not None else datetime.date.min)
        self._render_statement()

    # --------------------------------------------------------------
    
    def _get_prior_totals(self,conn, sno):
        """
        Totals for everything before 1 Jan of the current year.
        Returns a dict; if all values are 0, member had no prior transactions.
        """
       
        year_start = date.today().replace(month=1, day=1)
        totals = dict(share_capital=0, fees_fines=0,
                    contribution=0, loan=0,
                    loan_repay=0, loan_interest=0)

        # conn = get_connection()
        # try:
        with conn.cursor() as c:
            # contributions / shares / fees
            c.execute("""
                SELECT description, amount
                FROM contributions
                WHERE sno=%s AND trans_date < %s
            """, (sno, year_start))
            for r in c.fetchall():
                d = (r['description'] or '').lower()
                a = float(r['amount'] or 0)
                if 'share' in d:        totals['share_capital'] += a
                elif 'fee' in d or 'fine' in d: totals['fees_fines'] += a
                elif 'contrib' in d:    totals['contribution'] += a

            # Loans issued before current year
            c.execute("""
                SELECT COALESCE(SUM(Loan_Amt),0) AS total_loan
                FROM member_loans
                WHERE SNo=%s AND Loan_Date < %s
            """, (sno, year_start))
            row = c.fetchone()
            totals['loan'] = float(row['total_loan'])

            # Repayments before current year
            c.execute("""
                SELECT COALESCE(SUM(payment_amount),0) AS total_repay,
                    COALESCE(SUM(loan_interest),0) AS total_interest
                FROM loan_repayment
                WHERE Loan_no IN (SELECT Loan_no FROM member_loans WHERE SNo=%s)
                AND repayment_date < %s
            """, (sno, year_start))
            row = c.fetchone()
            totals['loan_repay']   = float(row['total_repay'])
            totals['loan_interest'] = float(row['total_interest'])

        # finally:
        #     conn.close()
        return totals

   

    def _classify(self, category):
        """Map category to one of the statement columns."""
        if not category:
            return None
        cat = category.lower()
        if "share" in cat:
            return "Share Capital"
        if "fee" in cat or "fine" in cat:
            return "Fees/Fines"
        if "contrib" in cat:
            return "Contribution"
        return None

    def _amount_if(self, amount, category, target_column):
        """Return amount if category maps to target column."""
        col = self._classify(category)
        if col == target_column:
            return float(amount or 0)
        return 0.0




    def _fmt(self, value):
        """Format numeric value with comma thousand separators and 2 decimals."""
        try:
            return f"{float(value):,.2f}"
        except Exception:
            return "0.00"

    # --------------------------------------------------------------
    def _render_statement(self):
        """Render member statement in a resizable QTableWidget with visible horizontal lines."""
        if not hasattr(self, "table"):  # ensure table exists
            from PyQt5.QtWidgets import QTableWidget
            self.table = QTableWidget()
            self.table.setColumnCount(9)
            self.table.setHorizontalHeaderLabels([
                "Date", "Ref", "Description",
                "Share Capital", "Fees & Fines", "Contribution",
                "Loan", "Loan Repay", "Loan Interest"
            ])

            header = self.table.horizontalHeader()
            header.setStyleSheet("""
                QHeaderView::section {
                    border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                    background-color: #f7f7f7;         /* Optional: subtle background */
                    padding: 4px;
                }
            """)

            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

            self.table.setEditTriggers(QTableWidget.NoEditTriggers)
            # ensure gridlines are shown and color matches printed output
            self.table.setShowGrid(True)
            self.table.setStyleSheet("QTableView { gridline-color: #dcdcdc; }")
            self.layout().addWidget(self.table, 1)  # add to main layout if not yet added

        transactions = self.transactions
        self.table.setRowCount(len(transactions) + 1)  # extra row for totals

        totals = {k: 0.0 for k in ["share_capital", "fees_fines", "contribution",
                                "loan", "loan_repay", "loan_interest"]}

        # Populate rows
        for row, t in enumerate(transactions):
            totals['share_capital'] += float(t['share_capital'])
            totals['fees_fines'] += float(t['fees_fines'])
            totals['contribution'] += float(t['contribution'])
            totals['loan'] += float(t['loan'])
            totals['loan_repay'] += float(t['loan_repay'])
            totals['loan_interest'] += float(t['loan_interest'])

            # Date / Ref / Description
            self.table.setItem(row, 0, QTableWidgetItem(format_date_for_table(t['tx_date'])))
            self.table.setItem(row, 1, QTableWidgetItem(str(t['ref'])))
            self.table.setItem(row, 2, QTableWidgetItem(str(t['description'])))

            # Format numeric columns with comma separators and align right
            col_values = [
                ('share_capital', 3),
                ('fees_fines', 4),
                ('contribution', 5),
                ('loan', 6),
                ('loan_repay', 7),
                ('loan_interest', 8)
            ]
            for key, col_idx in col_values:
                text = self._fmt(t.get(key, 0))
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row, col_idx, item)

        # Add totals row at the bottom
        last_row = len(transactions)
        self.table.setItem(last_row, 0, QTableWidgetItem("Totals"))
        self.table.setSpan(last_row, 0, 1, 3)  # span first three columns
        self.table.item(last_row, 0).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

        # Totals cells formatted and bold and ensure a top border visual by applying background/font
        totals_map = [
            ('share_capital', 3),
            ('fees_fines', 4),
            ('contribution', 5),
            ('loan', 6),
            ('loan_repay', 7),
            ('loan_interest', 8)
        ]
        for key, col_idx in totals_map:
            item = QTableWidgetItem(self._fmt(totals[key]))
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            # visually separate totals row - keep gridlines visible
            self.table.setItem(last_row, col_idx, item)

        # Optional: resize columns to contents
        self.table.resizeColumnsToContents()

    def _fetch_loan_repay_analysis(self,conn, sno=None):
        """
        Return list of dicts:
            loan_no, description, payable, paid, balance, pending_int

        'paid' is now the SUM of principal payments only (r.principal).
        'balance' is calculated as Loan_Amt - principal_paid.
        Only loans with positive principal balance are returned.
        """
        #conn = get_connection()
        rows = []
        #try:
        with conn.cursor() as c:
            base = """
                SELECT
                    l.Loan_no,
                    l.folio_no AS description,
                    l.Loan_Amt AS payable,
                    COALESCE(SUM(r.principal),0) AS paid,
                    (l.Loan_Amt - COALESCE(SUM(r.principal),0)) AS balance,
                    COALESCE(SUM(r.loan_interest),0) AS int_paid
                FROM member_loans l
                LEFT JOIN loan_repayment r ON r.Loan_no = l.Loan_no
                WHERE l.Status IN ('Pending','Active')
            """
            params = []
            if sno:
                base += " AND l.SNo=%s"
                params.append(sno)

            base += """
                GROUP BY l.Loan_no, l.folio_no, l.Loan_Amt
                HAVING (l.Loan_Amt - COALESCE(SUM(r.principal),0)) > 0
            """

            c.execute(base, params)

            for r in c.fetchall():
                rows.append(dict(
                    loan_no=r["Loan_no"],
                    description=r["description"] or "",
                    payable=float(r["payable"] or 0),
                    paid=float(r["paid"] or 0),               # principal paid
                    balance=float(r["balance"] or 0),         # Loan_Amt - principal_paid
                    pending_int=float(r["int_paid"] or 0)
                ))
        # finally:
        #     conn.close()
        return rows



    # --------------------------------------------------------------
    def _fetch_loan_guarantees(self,conn, sno=None):
        """
        Build a list of dicts:
            Guaranteed Member, Loan No, Dated, Amount (Guaranteed_Amount - Relieved)
        If sno is None → all members’ guarantees; else → only loans this member guaranteed.
        """
        # conn = get_connection()
        rows = []
        # try:
        with conn.cursor() as c:
            q = """
                SELECT m.name AS guaranteed_name,
                    g.Loan_no,
                    g.Dated,
                    g.Guaranteed_Amount,
                    COALESCE(g.Relieved,0) AS relieved
                FROM loan_guarantor g
                JOIN memberinfo m ON m.sno = g.guarantor_SNo
            """
            params = []
            if sno:
                q += " WHERE g.guarantor_SNo = %s"
                params.append(sno)
            c.execute(q, params)

            for r in c.fetchall():
                amt = float(r["Guaranteed_Amount"] or 0) - float(r["relieved"] or 0)
                rows.append(dict(
                    member=r["guaranteed_name"],
                    loan_no=r["Loan_no"],
                    dated=r["Dated"],
                    amount=amt
                ))
        # finally:
        #    conn.close()
        return rows



    def _get_loan_analysis_data(self, conn, sno=None):
        """Return list of lists suitable for ReportLab Table (first row = headers)"""
        rows = self._fetch_loan_repay_analysis(conn, sno)
        # if not rows:
        #     return []

        # Header row
        data = [["Loan No", "Description", "Payable", "Paid", "Loan Balance"]]

        totals = dict(payable=0, paid=0, balance=0)

        for r in rows:
            data.append([
                r["loan_no"],
                r["description"],
                f"{r['payable']:,.2f}",
                f"{r['paid']:,.2f}",
                f"{r['balance']:,.2f}"
            ])
            totals["payable"] += r["payable"]
            totals["paid"] += r["paid"]
            totals["balance"] += r["balance"]

        # Totals row
        data.append([
            "TOTAL",
            "",
            f"{totals['payable']:,.2f}",
            f"{totals['paid']:,.2f}",
            f"{totals['balance']:,.2f}"
        ])
        return data

    def _get_loan_guarantee_data(self, conn, sno=None):
        """Return list of lists suitable for ReportLab Table (first row = headers)"""
        rows =self._fetch_loan_guarantees(conn, sno)
        data = [["Guaranteed Member", "Loan No", "Dated", "Amount"]]

        total = 0.0
        if not rows:
            data.append(["No guarantees found", "", "", "0.00"])
        else:
            for r in rows:
                amt = float(r.get("amount", 0) or 0)
                total += amt
                data.append([
                    r["member"],
                    r["loan_no"],
                    str(r["dated"]),
                    f"{amt:,.2f}"
                ])
        # Totals row
        data.append(["TOTAL", "", "", f"{total:,.2f}"])
        return data

    def _fetch_member_data_silently(self,conn, sno):
        """Fetches data from DB and returns (details_dict, transactions_list)."""
        
        
        # Reuse your logic from _load_individual but return data instead of rendering
        # This is a condensed version of your SQL logic:
        transactions = []
        # conn = get_connection()
        # try:
        with conn.cursor() as c:
            # Basic member info for header
            c.execute("SELECT sno, name, payroll, company_name FROM memberinfo WHERE sno=%s", (sno,))
            details = c.fetchone() or {}

            # All contributions for this member (no date filter)
            c.execute("""
                SELECT trans_date AS tx_date, trans_no AS ref, category, description, amount
                FROM contributions
                WHERE sno=%s
            """, (sno,))
            for r in c.fetchall():
                amt = float(r['amount'] or 0)
                if amt == 0:
                    continue
                transactions.append(dict(
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description=r['description'] or '',
                    share_capital=self._amount_if(r['amount'], r.get('category'), 'Share Capital'),
                    fees_fines=self._amount_if(r['amount'], r.get('category'), 'Fees/Fines'),
                    contribution=self._amount_if(r['amount'], r.get('category'), 'Contribution'),
                    loan=0, loan_repay=0, loan_interest=0
                ))

            # All loans for this member (no date filter)
            c.execute("""
                SELECT Loan_Date AS tx_date, Loan_no AS ref, Description, Loan_Amt
                FROM member_loans
                WHERE SNo=%s
                    AND (Status IS NULL OR Status <> 'Reversed')
            """, (sno,))
            for r in c.fetchall():
                transactions.append(dict(
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description='Loan',
                    share_capital=0, fees_fines=0, contribution=0,
                    loan=float(r['Loan_Amt'] or 0),
                    loan_repay=0, loan_interest=0
                ))

            # All repayments for this member's loans (no date filter)
            c.execute("""
                SELECT repayment_date AS tx_date, repayment_id AS ref,
                    Description, principal, loan_interest
                FROM loan_repayment
                WHERE Loan_no IN (
                    SELECT Loan_no FROM member_loans
                    WHERE SNo=%s AND (Status IS NULL OR Status <> 'Reversed')
                )
                AND (status IS NULL OR status <> 'Reversed')
            """, (sno,))
            for r in c.fetchall():
                transactions.append(dict(
                    tx_date=r['tx_date'],
                    ref=r['ref'],
                    description=r.get('Description') or 'Loan Repay',
                    share_capital=0, fees_fines=0, contribution=0,
                    loan=0,
                    loan_repay=float(r['principal'] or 0),
                    loan_interest=float(r['loan_interest'] or 0)
                ))
            transactions.sort(key=lambda x: x['tx_date'])
            return details, transactions

        # finally:
        #     conn.close()

    def _generate_pdf_file(self, conn, filename, member_details, transactions):
        """Builds the ReportLab document using the styling from your print_statement."""
        my_sacco = get_current_sacco(conn)
        styles = getSampleStyleSheet()
        elements = []

        # --- Advanced Typography & Branding Styles ---
        PRIMARY_COLOR = colors.HexColor("#1E293B")  # Deep Slate
        SECONDARY_COLOR = colors.HexColor("#475569") # Muted Slate
        BORDER_COLOR = colors.HexColor("#E2E8F0")    # Soft Grey
        ROW_ALT_COLOR = colors.HexColor("#F8FAFC")   # Zebra striping

        sacco_title_style = ParagraphStyle(
            name="SaccoTitle", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=14, leading=16, textColor=PRIMARY_COLOR
        )
        sacco_sub_style = ParagraphStyle(
            name="SaccoSub", parent=styles["Normal"],
            fontName="Helvetica", fontSize=9, leading=11, textColor=SECONDARY_COLOR
        )
        doc_title_style = ParagraphStyle(
            name="DocTitle", parent=styles["Normal"], alignment=2, # Right aligned
            fontName="Helvetica-Bold", fontSize=16, leading=18, textColor=PRIMARY_COLOR
        )
        section_heading = ParagraphStyle(
            name="SectionHeading", parent=styles["Heading3"],
            fontName="Helvetica-Bold", fontSize=11, leading=14,
            textColor=PRIMARY_COLOR, spaceBefore=12, spaceAfter=4
        )
        cell_style_left = ParagraphStyle(
            name="CellLeft", parent=styles["Normal"],
            fontName="Helvetica", fontSize=8, leading=10, textColor=PRIMARY_COLOR
        )
        cell_style_right = ParagraphStyle(
            name="CellRight", parent=styles["Normal"], alignment=2,
            fontName="Helvetica", fontSize=8, leading=10, textColor=PRIMARY_COLOR
        )
        cell_style_header_left = ParagraphStyle(
            name="CellHeaderLeft", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
        )
        cell_style_header_right = ParagraphStyle(
            name="CellHeaderRight", parent=styles["Normal"], alignment=2,
            fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
        )

        # --- Page dimensions ---
        page_width, _ = landscape(A4)
        usable_width = page_width - 40 # Accounting for left/right margins (20 each)

        # --- 1. Header Layout (Split 2-Column Design) ---
        header_left = [
            Paragraph(my_sacco.name.upper(), sacco_title_style),
            Spacer(1, 3),
            Paragraph(f"Reg No: {my_sacco.reg_no}", sacco_sub_style),
            Paragraph(f"Address: {my_sacco.address}", sacco_sub_style),
        ]
    
        current_date = datetime.now().strftime('%d %b %Y')
        header_right = [
            Paragraph("MEMBER STATEMENT", doc_title_style),
            Spacer(1, 4),
            Paragraph(f"<b>Date:</b> {current_date}", ParagraphStyle('RSub', parent=sacco_sub_style, alignment=2))
        ]
    
        header_table = Table([[header_left, header_right]], colWidths=[usable_width * 0.6, usable_width * 0.4])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('LEFTPADDING', (0,0), (-1,-1), 0),
            ('RIGHTPADDING', (0,0), (-1,-1), 0),
            ('BOTTOMPADDING', (0,0), (-1,-1), 10),
            ('LINEBELOW', (0,0), (-1,-1), 1, PRIMARY_COLOR) 
        ]))
        elements.append(header_table)
        elements.append(Spacer(1, 12))

        # --- 2. Member Meta Cards ---
        name = member_details.get('name', 'Unknown')
        sno = member_details.get('sno', '')
        company = member_details.get('company_name', '')
    
        meta_text_1 = f"<b>Member Name:</b> {name}<br/><b>Member No:</b> {sno}"
        meta_text_2 = f"<b>Company:</b> {company}<br/><b>Status:</b> Active"
        meta_table = Table(
            [[Paragraph(meta_text_1, cell_style_left), Paragraph(meta_text_2, cell_style_left)]], 
            colWidths=[usable_width * 0.5, usable_width * 0.5]
        )
        meta_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), ROW_ALT_COLOR),
            ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
            ('PADDING', (0, 0), (-1, -1), 8),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        elements.append(meta_table)
        elements.append(Spacer(1, 15))

        # --- 3. Main Transaction Table Data Processing ---
        elements.append(Paragraph("Transaction History", section_heading))
        raw_headers = ["Date", "Ref", "Description", "Share Capital", "Fees & Fines", "Contribution", "Loan", "Loan Repay", "Loan Interest"]
    
        # Wrap headers cleanly in Paragraph objects
        headers = []
        for idx, txt in enumerate(raw_headers):
            style = cell_style_header_left if idx < 3 else cell_style_header_right
            headers.append(Paragraph(txt, style))
        data = [headers]
        
        totals = {k: 0.0 for k in ["share_capital", "fees_fines", "contribution", "loan", "loan_repay", "loan_interest"]}

        # Process and wrap transaction items
        for t in transactions:
            row = [
                Paragraph(format_date_for_table(t['tx_date']), cell_style_left),
                Paragraph(str(t.get('ref', '')), cell_style_left),
                Paragraph(str(t.get('description', '')), cell_style_left),
                Paragraph(self._fmt(t.get('share_capital', 0)), cell_style_right),
                Paragraph(self._fmt(t.get('fees_fines', 0)), cell_style_right),
                Paragraph(self._fmt(t.get('contribution', 0)), cell_style_right),
                Paragraph(self._fmt(t.get('loan', 0)), cell_style_right),
                Paragraph(self._fmt(t.get('loan_repay', 0)), cell_style_right),
                Paragraph(self._fmt(t.get('loan_interest', 0)), cell_style_right)
            ]
            data.append(row)
            for k in totals: 
                totals[k] += float(t.get(k, 0))

        # Add Totals Row wrapped in Paragraph objects
        totals_row = [
            Paragraph("<b>TOTALS</b>", cell_style_left),
            Paragraph("", cell_style_left),
            Paragraph("", cell_style_left)
        ]
        for k in ["share_capital", "fees_fines", "contribution", "loan", "loan_repay", "loan_interest"]:
            totals_row.append(Paragraph(f"<b>{self._fmt(totals[k])}</b>", cell_style_right))
        data.append(totals_row)

        # Calculate precise column allocations
        col_widths = [usable_width * 0.10, usable_width * 0.10, usable_width * 0.22]
        remaining = usable_width - sum(col_widths)
        col_widths.extend([remaining / 6] * 6)

        table = Table(data, colWidths=col_widths, repeatRows=1, splitByRow=1)
        last_row_idx = len(data) - 1
    
        t_style = TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), PRIMARY_COLOR),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
            ('INNERGRID', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
            # Totals highlighted bar styling
            ('BACKGROUND', (0, last_row_idx), (-1, last_row_idx), ROW_ALT_COLOR),
            ('LINEABOVE', (0, last_row_idx), (-1, last_row_idx), 1, PRIMARY_COLOR),
        ])
    
        # Alternating row background for transaction records
        for r in range(1, last_row_idx):
            if r % 2 == 0:
                t_style.add('BACKGROUND', (0, r), (-1, r), ROW_ALT_COLOR)
            
        table.setStyle(t_style)
        elements.append(table)

        # --- 4. Sub-Tables: Loan Analysis & Guarantees ---
        sno = member_details.get('sno')
        for title, func in [("Loan Analysis", self._get_loan_analysis_data), ("Loan Guarantees", self._get_loan_guarantee_data)]:
            raw_sub_data = func(conn, sno)
            if raw_sub_data:
                elements.append(Paragraph(title, section_heading))
            
                # Format and structurally wrap all inner text metrics safely
                formatted_sub_data = []
                for r_idx, row in enumerate(raw_sub_data):
                    sub_row = []
                    for c_idx, val in enumerate(row):
                        if r_idx == 0:
                            style = cell_style_header_left if c_idx < 2 else cell_style_header_right
                        else:
                            style = cell_style_left if c_idx < 2 else cell_style_right
                        sub_row.append(Paragraph(str(val), style))
                    formatted_sub_data.append(sub_row)

                sub_num_cols = len(formatted_sub_data[0])
                t_obj = Table(formatted_sub_data, colWidths=[usable_width / sub_num_cols] * sub_num_cols, repeatRows=1)
                l_row = len(formatted_sub_data) - 1
            
                t_obj.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), SECONDARY_COLOR),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('TOPPADDING', (0, 0), (-1, -1), 5),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                    ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ('INNERGRID', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                    # Totals line break accents
                    ('BACKGROUND', (0, l_row), (-1, l_row), ROW_ALT_COLOR),
                    ('LINEABOVE', (0, l_row), (-1, l_row), 1, SECONDARY_COLOR),
                ]))
                elements.append(t_obj)

        # --- Build Document Frame ---
        doc = SimpleDocTemplate(
            filename, 
            pagesize=landscape(A4), 
            leftMargin=20, rightMargin=20, # Breathing room expansion
            topMargin=20, bottomMargin=35
        )
        doc.build(elements, canvasmaker=NumberedCanvas)
    

   
    


class CashbookReport(QWidget):
    """
    Cash/Bank Cashbook viewer with filters.
    """

    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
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
        #main_layout.addLayout(filter_bar)

        # ------------------------------------------------------------------#
        # TABLE
        # ------------------------------------------------------------------#
        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setHorizontalHeaderLabels([
            "Date", "Description", "Folio No", "Debit (Ksh)", "Credit (Ksh)", "Remarks"
        ])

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
        #self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)

        #self.table.verticalHeader().setVisible(False)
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
            #self.bank_combo.setEnabled(False)
            return

        try:
            conn = get_connection()
            with conn.cursor() as c:
                c.execute("""
                    SELECT category FROM ledgers WHERE ledger_id = %s
                """, (ledger_id,))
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

        #self.bank_combo.setEnabled(is_bank)

    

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
        #bank_ledger_id = self.bank_combo.currentData()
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
            QMessageBox.critical(self, "Database Error", f"Could not load cashbook:\n{e}")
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
            self.table.setItem(row_idx, 0, QTableWidgetItem(format_date_for_table(r["tx_date"])))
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

        headers = [self.table.horizontalHeaderItem(i).text() for i in range(self.table.columnCount())]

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
            ""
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
        for r_idx, row in enumerate(data, start=start_row+1):
            for c_idx, val in enumerate(row, start=1):
                cell = ws.cell(row=r_idx, column=c_idx, value=val)
                # Right align Debit & Credit
                if c_idx >= 3:
                    cell.alignment = Alignment(horizontal="right")

        # --- Totals row ---
        total_row_idx = start_row + len(data) + 1
        ws.cell(row=total_row_idx, column=2, value="Totals").font = Font(bold=True)
        ws.cell(row=total_row_idx, column=3, value=f"{total_debit:,.2f}").alignment = Alignment(horizontal="right")
        ws.cell(row=total_row_idx, column=3).font = Font(bold=True)
        ws.cell(row=total_row_idx, column=4, value=f"{total_credit:,.2f}").alignment = Alignment(horizontal="right")
        ws.cell(row=total_row_idx, column=4).font = Font(bold=True)

        # --- Ask user where to save ---
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Cashbook to Excel",
            f"{title.replace(' ', '_')}-{today_str}.xlsx",
            "Excel Files (*.xlsx)"
        )
        if not file_path:
            return

        # --- Save workbook ---
        try:
            wb.save(file_path)
            QMessageBox.information(self, "Export Successful", f"Cashbook exported to:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "Export Failed", f"Failed to save Excel file:\n{e}")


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
        SECONDARY_COLOR = colors.HexColor("#475569") # Muted Slate
        BORDER_COLOR = colors.HexColor("#E2E8F0")    # Soft Grey
        ROW_ALT_COLOR = colors.HexColor("#F8FAFC")   # Zebra striping

        sacco_title_style = ParagraphStyle(
            name="SaccoTitle", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=14, leading=16, textColor=PRIMARY_COLOR
        )
        sacco_sub_style = ParagraphStyle(
            name="SaccoSub", parent=styles["Normal"],
            fontName="Helvetica", fontSize=9, leading=11, textColor=SECONDARY_COLOR
        )
        doc_title_style = ParagraphStyle(
            name="DocTitle", parent=styles["Normal"], alignment=2, # Right aligned
            fontName="Helvetica-Bold", fontSize=16, leading=18, textColor=PRIMARY_COLOR
        )
        cell_style_left = ParagraphStyle(
            name="CellLeft", parent=styles["Normal"],
            fontName="Helvetica", fontSize=8, leading=11, textColor=PRIMARY_COLOR
        )
        cell_style_right = ParagraphStyle(
            name="CellRight", parent=styles["Normal"], alignment=2,
            fontName="Helvetica", fontSize=8, leading=11, textColor=PRIMARY_COLOR
        )
        cell_style_header_left = ParagraphStyle(
            name="CellHeaderLeft", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
        )
        cell_style_header_right = ParagraphStyle(
            name="CellHeaderRight", parent=styles["Normal"], alignment=2,
            fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
        )

        # --- Document Titles and Dates ---
        filter_type = self.mode_combo.currentText()
        title = (
            "CASH CASHBOOK" if filter_type == "Cash"
            else f"BANK CASHBOOK – {self.bank_combo.currentText().upper()}" if filter_type == "Bank"
            else "GENERAL CASHBOOK"
        )

        start_date = self.start_date.date().toString("dd-MMM-yyyy")
        end_date = self.end_date.date().toString("dd-MMM-yyyy")

        # --- Page dimensions ---
        page_width, _ = landscape(A4)
        usable_width = page_width - 40 # Accounting for left/right margins (20 each)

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
            Paragraph(f"<b>Period:</b> {start_date} to {end_date}", ParagraphStyle('RSub', parent=sacco_sub_style, alignment=2))
        ]
    
        header_table = Table([[header_left, header_right]], colWidths=[usable_width * 0.55, usable_width * 0.45])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('LEFTPADDING', (0,0), (-1,-1), 0),
            ('RIGHTPADDING', (0,0), (-1,-1), 0),
            ('BOTTOMPADDING', (0,0), (-1,-1), 10),
            ('LINEBELOW', (0,0), (-1,-1), 1, PRIMARY_COLOR) 
        ]))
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
    
        t_style = TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), PRIMARY_COLOR),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
            ('INNERGRID', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
            # Totals bottom accent rows highlight if "TOTAL" string exists in the last row
            ('BACKGROUND', (0, last_row_idx), (-1, last_row_idx), ROW_ALT_COLOR),
            ('LINEABOVE', (0, last_row_idx), (-1, last_row_idx), 1, PRIMARY_COLOR),
        ])
    
        # Apply alternating clean zebra rows
        for r in range(1, last_row_idx):
            if r % 2 == 0:
                t_style.add('BACKGROUND', (0, r), (-1, r), ROW_ALT_COLOR)

        table.setStyle(t_style)
        elements.append(table)

        # --- Build PDF Document ---
        doc = SimpleDocTemplate(
            filename,
            pagesize=landscape(A4),
            leftMargin=20, rightMargin=20, # Extra clean visual margins
            topMargin=20, bottomMargin=35
        )
        doc.build(elements, canvasmaker=NumberedCanvas)

        # --- PREVIEW UI DIALOG ---
        preview_dialog = QDialog(self)
        preview_dialog.setWindowTitle("Cashbook Preview")
        preview_dialog.resize(800, 600)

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
            default_name = f"Cashbook_{datetime.datetime.now().strftime('%d_%b_%Y')}.pdf"

            path, _ = QFileDialog.getSaveFileName(
                preview_dialog,
                "Save Cashbook",
                os.path.join(downloads, default_name),
                "PDF Files (*.pdf)"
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
    

    '''def print_cashbook(self):
        my_sacco = get_current_sacco()

        if self.table.rowCount() == 0:
            QMessageBox.warning(self, "No Data", "Nothing to print or export.")
            return

        

        # --- Temp PDF ---
        tmp_pdf = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
        tmp_pdf.close()
        filename = tmp_pdf.name

        # --- Styles ---
        styles = getSampleStyleSheet()
        elements = []

        filter_type = self.mode_combo.currentText()
        title = (
            "Cash Cashbook" if filter_type == "Cash"
            else f"Bank Cashbook – {self.bank_combo.currentText()}" if filter_type == "Bank"
            else "General Cashbook"
        )

        start_date = self.start_date.date().toString("dd-MMM-yyyy")
        end_date = self.end_date.date().toString("dd-MMM-yyyy")

        # --- Header ---
        header_style = ParagraphStyle(
            name="Header",
            parent=styles["Title"],
            alignment=TA_CENTER,
            fontSize=11
        )

        info_style = ParagraphStyle(
            name="Info",
            parent=styles["Normal"],
            alignment=TA_CENTER,
            fontSize=10
        )

        elements.append(Paragraph(my_sacco.name, header_style))
        elements.append(Paragraph(my_sacco.reg_no, info_style))
        elements.append(Paragraph(my_sacco.address, info_style))
        elements.append(Paragraph(title, header_style))
        elements.append(Spacer(1, 8))
        elements.append(Paragraph(f"Period: {start_date} to {end_date}", info_style))
        elements.append(Spacer(1, 10))

        # --- Table ---
        num_cols = self.table.columnCount()
        page_width, _ = landscape(A4)
        usable_width = page_width - 40

        col_widths = [usable_width * 0.15, usable_width * 0.45]
        remaining_width = usable_width - sum(col_widths)
        col_widths.extend([remaining_width / (num_cols - 2)] * (num_cols - 2))

        headers = [self.table.horizontalHeaderItem(i).text() for i in range(num_cols)]
        data = [headers]

        for row in range(self.table.rowCount()):
            row_data = []
            for col in range(num_cols):
                item = self.table.item(row, col)
                text = item.text() if item else ""

                if col == 1:
                    max_chars = int(col_widths[col] / 6)
                    text = text[:max_chars]

                row_data.append(Paragraph(text, styles["Normal"]))
            data.append(row_data)

        table = Table(data, colWidths=col_widths, repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
            ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
            ('ALIGN', (0,1), (-1,-1), 'LEFT'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 8),
            ('LEADING', (0,0), (-1,-1), 10),
        ]))

        elements.append(table)

        # --- Build PDF ---
        doc = SimpleDocTemplate(
            filename,
            pagesize=landscape(A4),
            leftMargin=10,
            rightMargin=10,
            topMargin=7,
            bottomMargin=30
        )
        doc.build(elements, canvasmaker=NumberedCanvas)

        # --- PREVIEW (QWebEngine FIXED) ---
        preview_dialog = QDialog(self)
        preview_dialog.setWindowTitle("Cashbook Preview")
        preview_dialog.resize(600, 400)

        layout = QVBoxLayout(preview_dialog)

        viewer = QWebEngineView()
        layout.addWidget(viewer)

        def load_pdf():
            viewer.setUrl(QUrl.fromLocalFile(os.path.abspath(filename)))

        QTimer.singleShot(100, load_pdf)

        # --- Buttons ---
        btn_layout = QHBoxLayout()

        save_btn = QPushButton("Save As")
        print_btn = QPushButton("Print")

        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(print_btn)

        layout.addLayout(btn_layout)

        # --- Save ---
        def save_pdf():
            downloads = os.path.join(os.path.expanduser("~"), "Downloads")
            default_name = f"Cashbook_{datetime.now().strftime('%d_%b_%Y')}.pdf"

            path, _ = QFileDialog.getSaveFileName(
                preview_dialog,
                "Save Cashbook",
                os.path.join(downloads, default_name),
                "PDF Files (*.pdf)"
            )

            if path:
                shutil.copyfile(filename, path)
                QMessageBox.information(preview_dialog, "Saved", f"Saved to:\n{path}")

        # --- Print ---
        def print_pdf():
            webbrowser.open(filename)

        save_btn.clicked.connect(save_pdf)
        print_btn.clicked.connect(print_pdf)

        preview_dialog.exec_()

        # --- Cleanup ---
        try:
            os.remove(filename)
        except:
            pass
'''



    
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
        light_blue = colors.Color(0.9, 0.95, 1) # Very pale blue
        # Alternatively, use: light_blue = colors.hexColor("#E6F2FF")
    
        self.setFillColor(light_blue)
        # Draw a rectangle covering the whole page (no stroke/border here)
        self.rect(0, 0, width, height, stroke=0, fill=1)
    
        # --- 2. Draw Background Image (If exists) ---
        if self.bg_image_path:
            try:
                from reportlab.lib.utils import ImageReader
                img = ImageReader(self.bg_image_path)
                self.setFillAlpha(0.1) # Keep transparency low to see the blue through it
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
                self.drawImage(logo_path, width - logo_w - 30, height - logo_h - 30, 
                               width=logo_w, height=logo_h, mask='auto')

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


class Ledgers(QWidget):
    """General Ledger Viewer"""

    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.setWindowTitle("General Ledger")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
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
        self.load_btn.setStyleSheet("background-color:#007bff; color:white; border-radius: 8px;")
        self.load_btn.clicked.connect(self.load_ledger)
        btn_group.addWidget(self.load_btn)

        self.export_btn = QPushButton("📤 Export")
        self.export_btn.setStyleSheet("background-color:#28a745; color:white; border-radius: 8px;")
        self.export_btn.clicked.connect(self.export_ledger)
        self.preview_btn = QPushButton("📤 Preview")
        self.preview_btn.setStyleSheet("background-color:#28a745; color:white; border-radius: 8px;")
        self.preview_btn.clicked.connect(self._preview_pdf)



        btn_group.addWidget(self.export_btn)
        btn_group.addWidget(self.preview_btn)

        bar.addLayout(btn_group)

        
        layout.setAlignment(Qt.AlignTop)

        # --- Ledger Table ---
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([
           "Ref",  "Date", "Name",   "Description",
            "Debit", "Credit"
        ])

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
        #layout.addStretch()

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

        #bank_code = self.bank_combo.currentData()

        # Convert selected months into full date ranges
        from_dt = self.from_date.date()
        to_dt = self.to_date.date()

        
        
        from_date = from_dt.toString("yyyy-MM-dd")
        to_date = to_dt.toString("yyyy-MM-dd")

        if from_dt > to_dt:
            QMessageBox.warning(self, "Invalid Dates", "From-Date cannot be after To-Date.")
            return



        conn = get_connection()
        try:
            with conn.cursor() as c:
                
                ledger_id = self.account_combo.currentData()  # this is already ledger_id
                if not ledger_id:
                    QMessageBox.warning(self, "Missing", "Please select a ledger account.")
                    return
                ledger_name = self.account_combo.currentText()

                # --- Calculate Balance Brought Down (before from_date)
                c.execute("""
                    SELECT 
                        COALESCE(SUM(CASE WHEN debit_ledger_id = %s THEN debit_amount ELSE 0 END), 0) AS total_debit,
                        COALESCE(SUM(CASE WHEN credit_ledger_id = %s THEN credit_amount ELSE 0 END), 0) AS total_credit
                    FROM cashbook
                    WHERE tx_date < %s
                """, (ledger_id, ledger_id, from_date))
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

                params = [ledger_id, ledger_id, ledger_id, ledger_id, from_date, to_date]

                

                query += " ORDER BY cb.tx_date, cb.trans_id"

                

                c.execute(query, tuple(params))
                rows = c.fetchall()

            # --- Populate the table in the UI
            self._populate_ledger_table(ledger_name, rows, total_debit_before, total_credit_before)

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not load ledger data:\n{e}")
            return
        finally:
            conn.close()

    # -----------------------------
    # POPULATE TABLE
    # -----------------------------
    def _populate_ledger_table(self, ledger_name, rows, total_debit_before=0.0, total_credit_before=0.0):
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
            self.table.setItem(row, 4, QTableWidgetItem(f"{debit:,.2f}" if debit else ""))
            self.table.setItem(row, 5, QTableWidgetItem(f"{credit:,.2f}" if credit else ""))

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
            self, 
            "Save Excel File", 
            default_name, 
            "Excel Files (*.xlsx)"
        )

        # 4. Call the worker with ALL FIVE required arguments
        if path:
            self._export_excel(
                path, 
                ledger_name, 
                period_str, 
                total_debit_before, 
                total_credit_before
            )    
            
         
    # --- Excel Export ---
    def _export_excel(self, path, ledger_name, period_str, total_debit_before=0.0, total_credit_before=0.0):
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
            ""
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
            deb = float(r.get('debit') or 0.0)
            cre = float(r.get('credit') or 0.0)
            running_debit += deb
            running_credit += cre

            ws.cell(row=current_row, column=1, value=r["ref"])
            ws.cell(row=current_row, column=2, value=r["member_name"] or r["description"])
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

        ledger_name = full_ledger_text.split(" - ", 1)[1] if " - " in full_ledger_text else full_ledger_text

        from_date = self.from_date.date().toString("dd-MMM-yyyy")
        to_date = self.to_date.date().toString("dd-MMM-yyyy")
        period_str = f"{from_date} to {to_date}"

        

        # --- Temp PDF ---
        # Create a persistent temp file path
        try:
            tmp_fd, filename = tempfile.mkstemp(suffix=".pdf")
            os.close(tmp_fd) # Close the file descriptor immediately so ReportLab can use it
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not create temporary file: {e}")
            return
        try:
            # --- PDF BUILD ---
            doc = SimpleDocTemplate(
                filename,
                pagesize=landscape(A4),
                leftMargin=4*mm,
                rightMargin=4*mm,
                topMargin=7*mm,
                bottomMargin=30*mm
            )

            styles = getSampleStyleSheet()
            elements = []

            header_style = ParagraphStyle('header', parent=styles['Title'], alignment=TA_CENTER, fontSize=12)
            info_style = ParagraphStyle('info', parent=styles['Normal'], alignment=TA_CENTER, fontSize=10)

            elements.append(Paragraph(my_sacco.name, header_style))
            elements.append(Paragraph(my_sacco.address, info_style))
            elements.append(Paragraph(f"Reg No: {my_sacco.reg_no}", info_style))
            elements.append(Spacer(1, 5))
            elements.append(Paragraph(f"{ledger_name}", header_style))
            elements.append(Paragraph(f"Period: {period_str}", info_style))
            elements.append(Spacer(1, 5))

            page_width = landscape(A4)[0]
            usable_width = page_width - 20*mm

            proportions = [0.10, 0.25, 0.12, 0.28, 0.125, 0.125]
            col_widths = [p * usable_width for p in proportions]

            data = [["Ref", "Name", "Date", "Description", "Debit", "Credit"]]

            brought_down = abs(total_debit_before - total_credit_before)
            bd_side = "debit" if total_debit_before > total_credit_before else "credit"

            data.append([
                "", "", "", "Balance B/D",
                f"{brought_down:,.2f}" if bd_side == "debit" else "",
                f"{brought_down:,.2f}" if bd_side == "credit" else ""
            ])

            running_debit = brought_down if bd_side == "debit" else 0.0
            running_credit = brought_down if bd_side == "credit" else 0.0

            for r in self.current_rows:
                deb = float(r.get('debit') or 0.0)
                cre = float(r.get('credit') or 0.0)

                running_debit += deb
                running_credit += cre

                data.append([
                    str(r.get("ref", "")),
                    str(r.get("member_name") or r.get("description") or ""),
                    str(r.get("tx_date", "")),
                    str(r.get("description", "")),
                    f"{deb:,.2f}" if deb else "",
                    f"{cre:,.2f}" if cre else "",
                ])

            data.append(["", "", "", "TOTALS", f"{running_debit:,.2f}", f"{running_credit:,.2f}"])

            carried_forward = abs(running_debit - running_credit)
            cf_side = "debit" if running_debit > running_credit else "credit"

            data.append([
                "", "", "", "Balance C/F",
                f"{carried_forward:,.2f}" if cf_side == "debit" else "",
                f"{carried_forward:,.2f}" if cf_side == "credit" else ""
            ])

            table = Table(data, colWidths=col_widths, repeatRows=1)
            last_row = len(data) - 1
            totals_row = len(data) - 2

            table.setStyle(TableStyle([
                ("GRID", (0,0), (-1,-1), 0.5, colors.grey),
                ("BACKGROUND", (0,0), (-1,0), colors.lightgrey),
                ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
                ("FONTNAME", (0,-2), (-1,-1), "Helvetica-Bold"),
                # Formatting Balance C/F (Last Row) with Double Lines
                ("FONTNAME", (0, last_row), (-1, last_row), "Helvetica-Bold"),
                ("LINEABOVE", (4, last_row), (5, last_row), 0.5, colors.black, 1, None, 2),
                ("LINEBELOW", (4, last_row), (5, last_row), 0.5, colors.black, 1, None, 2),
                ("FONTSIZE", (0,0), (-1,-1), 9),
                ("ALIGN", (4,1), (5,-1), "RIGHT"),
                ("VALIGN", (0,0), (-1,-1), "TOP"),
            ]))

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
                ledger = getattr(self, "current_ledger_name", "Ledger").replace(" ", "_")
                default_name = f"{ledger}_{datetime.now().strftime('%d_%b_%Y')}.pdf"
                initial_path = os.path.join(downloads, default_name)

                path, _ = QFileDialog.getSaveFileName(
                    preview_dialog,
                    "Save PDF",
                    initial_path,
                    "PDF Files (*.pdf)"
                )

                if path:
                    shutil.copyfile(filename, path)
                    QMessageBox.information(preview_dialog, "Saved", f"Saved to:\n{path}")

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

    


class TrialBalanceWindow(QWidget):
    """Trial Balance Report Viewer"""
    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.setWindowTitle("Trial Balance")
        self.setMinimumSize(900, 600)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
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
        self.load_btn.setStyleSheet("background-color:#007bff; color:white; border-radius: 8px;")
        self.load_btn.clicked.connect(self.load_trial_balance)
        self.load_btn.clicked.connect(self.notify_balance_sheet)
        filter_bar.addWidget(self.load_btn)

        self.export_btn = QPushButton("📊 Export to Excel")
        self.export_btn.setStyleSheet("background-color:#28a745; color:white; border-radius: 8px;")
        self.export_btn.clicked.connect(self.export_to_excel)
        self.preview_btn = QPushButton("👁️ Preview PDF")
        self.preview_btn.setStyleSheet("background-color:#95B9C7; color:white; border-radius: 8px;")
        self.preview_btn.clicked.connect(self.preview_trial_balance_pdf)
        filter_bar.addWidget(self.export_btn)
        filter_bar.addWidget(self.preview_btn)

        filter_bar.addStretch()
        layout.addLayout(filter_bar)

        # === Table (No Ledger ID) ===
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([
            "Ledger Name", "Type", "Debit", "Credit"
        ])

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
                c.execute("""
                    SELECT 
                        COALESCE(SUM(CASE WHEN l.ledger_type IN ('Income', 'Equity') THEN cb.credit_amount ELSE 0 END),0) AS total_income_equity,
                        COALESCE(SUM(CASE WHEN l.ledger_type = 'Expense' THEN cb.debit_amount ELSE 0 END),0) AS total_expense
                    FROM ledgers l
                    LEFT JOIN cashbook cb
                        ON cb.debit_ledger_id = l.ledger_id OR cb.credit_ledger_id = l.ledger_id
                    WHERE cb.tx_date < %s


                """, (from_date,))
                row = c.fetchone()
                re_balance = Decimal(str(row["total_income_equity"] or 0)) - Decimal(str(row["total_expense"] or 0))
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
                c.execute("""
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
                """, (from_date, to_date))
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
                        self.table.setItem(row_idx, 2, QTableWidgetItem(f"{net_balance:,.2f}"))
                        self.table.setItem(row_idx, 3, QTableWidgetItem("0.00"))
                        total_debit += net_balance
                    else:
                        self.table.setItem(row_idx, 2, QTableWidgetItem("0.00"))
                        self.table.setItem(row_idx, 3, QTableWidgetItem(f"{abs(net_balance):,.2f}"))
                        total_credit += abs(net_balance)

                # --- 2️⃣ Update Totals (exclude retained earnings) ---
                self.total_debit_lbl.setText(f"Total Debit: {total_debit:,.2f}")
                self.total_credit_lbl.setText(f"Total Credit: {total_credit:,.2f}")

                if total_debit != total_credit:
                    self.total_debit_lbl.setStyleSheet("color: red; font-weight: bold;")
                    self.total_credit_lbl.setStyleSheet("color: red; font-weight: bold;")
                else:
                    self.total_debit_lbl.setStyleSheet("color: green; font-weight: bold;")
                    self.total_credit_lbl.setStyleSheet("color: green; font-weight: bold;")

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
            rows.append({
                "Ledger Name": self.table.item(i, 0).text(),
                "Type": self.table.item(i, 1).text(),
                "Debit": self.table.item(i, 2).text(),
                "Credit": self.table.item(i, 3).text(),
            })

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
            []  # empty row before table
        ]

        # --- Default filename and path ---
        default_filename = f"Trial Balance - {today_str}.xlsx"
        default_path = get_default_download_path(default_filename)

        # --- Ask user to confirm or change location ---
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Trial Balance",
            default_path,
            "Excel Files (*.xlsx)"
        )
        if not file_path:
            return

        # --- Export header + table ---
        try:
            with pd.ExcelWriter(file_path, engine='openpyxl') as writer:
                # Header first
                pd.DataFrame(header_rows).to_excel(writer, index=False, header=False, startrow=0, sheet_name="Trial Balance")
                # Table below header
                df.to_excel(writer, index=False, startrow=len(header_rows), sheet_name="Trial Balance")
            QMessageBox.information(self, "Export Successful",
                                    f"Trial Balance exported to:\n{file_path}")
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
                data.append({
                    "ledger_name": ledger_name,
                    "ledger_type": ledger_type,
                    "debit": debit,
                    "credit": credit,
                    "balance": balance
                })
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

    
    '''def preview_trial_balance_pdf(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)

        if self.table.rowCount() == 0:
            QMessageBox.warning(self, "Preview PDF", "No data to preview.")
            return

        # --- Period ---
        from_date = self.from_date.date().toString("dd-MMM-yyyy")
        to_date = self.to_date.date().toString("dd-MMM-yyyy")
        period_str = f"{from_date} to {to_date}"

        today_str = datetime.now().strftime("%d-%b-%Y")

        
        # Create a persistent temp file path
        try:
            tmp_fd, filename = tempfile.mkstemp(suffix=".pdf")
            os.close(tmp_fd) # Close the file descriptor immediately so ReportLab can use it
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not create temporary file: {e}")
            return
        try:
            styles = getSampleStyleSheet()
            elements = []

            # --- Header ---
            header_style = ParagraphStyle(
                name="Header",
                parent=styles["Title"],
                alignment=TA_CENTER,
                fontSize=11,
                leading=12
            )

            info_style = ParagraphStyle(
                name="Info",
                parent=styles["Normal"],
                alignment=TA_CENTER,
                fontSize=10
            )

            elements.append(Paragraph(my_sacco.name, header_style))
            elements.append(Paragraph(my_sacco.reg_no, info_style))
            elements.append(Paragraph(my_sacco.address, info_style))
            elements.append(Paragraph("TRIAL BALANCE", header_style))
            elements.append(Spacer(1, 5))

            elements.append(Paragraph(f"Period: {period_str}", info_style))
            elements.append(Spacer(1, 8))

            # --- Table Data ---
            data = [["Ledger Name", "Type", "Debit", "Credit"]]

            total_debit = Decimal("0.00")
            total_credit = Decimal("0.00")

            for r in range(self.table.rowCount()):
                ledger_name = self.table.item(r, 0).text() if self.table.item(r, 0) else ""
                ledger_type = self.table.item(r, 1).text() if self.table.item(r, 1) else ""
                debit = self.table.item(r, 2).text() if self.table.item(r, 2) else "0.00"
                credit = self.table.item(r, 3).text() if self.table.item(r, 3) else "0.00"

                try:
                    total_debit += Decimal(debit.replace(",", ""))
                except:
                    pass

                try:
                    total_credit += Decimal(credit.replace(",", ""))
                except:
                    pass

                data.append([ledger_name, ledger_type, debit, credit])

            # --- Totals row ---
            data.append([
                "TOTAL", "",
                f"{total_debit:,.2f}",
                f"{total_credit:,.2f}"
            ])

            # --- PDF document ---
            doc = SimpleDocTemplate(
                filename,
                pagesize=A4,
                leftMargin=10 * mm,
                rightMargin=10 * mm,
                topMargin=7 * mm,
                bottomMargin=30 * mm,
            )

            table = Table(
                data,
                colWidths=[
                    doc.width * 0.4,
                    doc.width * 0.2,
                    doc.width * 0.2,
                    doc.width * 0.2
                ],
                repeatRows=1
            )

            table.setStyle(TableStyle([
                ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
                ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
                ('ALIGN', (2,1), (-1,-1), 'RIGHT'),
                ('FONTNAME', (0,-1), (-1,-1), 'Helvetica-Bold'),
                ('BACKGROUND', (0,-1), (-1,-1), colors.whitesmoke),
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ]))

            elements.append(table)

            # --- Build PDF (NO POPPLER) ---
            # bg_image = os.path.join(
            #     os.path.dirname(__file__),
            #     "icons",
            #     "banda.png"
            # )

            doc.build(
                elements,
                canvasmaker=lambda *args, **kwargs: NumberedCanvas(
                    *args,
                    bg_image_path=bg_image,
                    **kwargs
                )
            )

            # --- PREVIEW USING QWebEngineView ---
            preview_dialog = QDialog(self)
            preview_dialog.setWindowTitle("Trial Balance Preview")
            preview_dialog.resize(600, 400)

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

            # --- Save PDF ---
            def save_pdf():
                downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
                datestamp = datetime.now().strftime("%d_%b_%Y")
                default_filename = f"T-Balance_Report_{datestamp}.pdf"
                initial_path = os.path.join(downloads_path, default_filename)

                path, _ = QFileDialog.getSaveFileName(
                    preview_dialog,
                    "Save T-Balance PDF",
                    initial_path,
                    "PDF Files (*.pdf)"
                )

                if path:
                    shutil.copyfile(filename, path)
                    QMessageBox.information(preview_dialog, "Saved", f"PDF saved to:\n{path}")

            # --- Print PDF ---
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

'''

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
            SECONDARY_COLOR = colors.HexColor("#475569") # Muted Slate
            BORDER_COLOR = colors.HexColor("#E2E8F0")    # Soft Grey
            ROW_ALT_COLOR = colors.HexColor("#F8FAFC")   # Zebra striping

            sacco_title_style = ParagraphStyle(
                name="SaccoTitle", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=14, leading=16, textColor=PRIMARY_COLOR
            )
            sacco_sub_style = ParagraphStyle(
                name="SaccoSub", parent=styles["Normal"],
                fontName="Helvetica", fontSize=9, leading=11, textColor=SECONDARY_COLOR
            )
            doc_title_style = ParagraphStyle(
                name="DocTitle", parent=styles["Normal"], alignment=2, # Right aligned
                fontName="Helvetica-Bold", fontSize=16, leading=18, textColor=PRIMARY_COLOR
            )
            cell_style_left = ParagraphStyle(
                name="CellLeft", parent=styles["Normal"],
                fontName="Helvetica", fontSize=8.5, leading=12, textColor=PRIMARY_COLOR
            )
            cell_style_right = ParagraphStyle(
                name="CellRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica", fontSize=8.5, leading=12, textColor=PRIMARY_COLOR
            )
            cell_style_bold_left = ParagraphStyle(
                name="CellBoldLeft", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=9, leading=13, textColor=PRIMARY_COLOR
            )
            cell_style_bold_right = ParagraphStyle(
                name="CellBoldRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica-Bold", fontSize=9, leading=13, textColor=PRIMARY_COLOR
            )
            cell_style_header_left = ParagraphStyle(
                name="CellHeaderLeft", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=colors.white
            )
            cell_style_header_right = ParagraphStyle(
                name="CellHeaderRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=colors.white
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
                Paragraph(f"<b>Period:</b> {period_str}", ParagraphStyle('RSub', parent=sacco_sub_style, alignment=2))
            ]
        
            header_table = Table([[header_left, header_right]], colWidths=[doc.width * 0.55, doc.width * 0.45])
            header_table.setStyle(TableStyle([
                ('VALIGN', (0,0), (-1,-1), 'TOP'),
                ('LEFTPADDING', (0,0), (-1,-1), 0),
                ('RIGHTPADDING', (0,0), (-1,-1), 0),
                ('BOTTOMPADDING', (0,0), (-1,-1), 10),
                ('LINEBELOW', (0,0), (-1,-1), 1.5, PRIMARY_COLOR)
            ]))
            elements.append(header_table)
            elements.append(Spacer(1, 15))

            # --- 2. Table Data Assembly ---
            data = [[
                Paragraph("Ledger Name", cell_style_header_left),
                Paragraph("Type", cell_style_header_left),
                Paragraph("Debit", cell_style_header_right),
                Paragraph("Credit", cell_style_header_right)
            ]]

            total_debit = Decimal("0.00")
            total_credit = Decimal("0.00")

            for r in range(self.table.rowCount()):
                ledger_name = self.table.item(r, 0).text() if self.table.item(r, 0) else ""
                ledger_type = self.table.item(r, 1).text() if self.table.item(r, 1) else ""
                debit = self.table.item(r, 2).text() if self.table.item(r, 2) else "0.00"
                credit = self.table.item(r, 3).text() if self.table.item(r, 3) else "0.00"

                try:
                    total_debit += Decimal(debit.replace(",", ""))
                except:
                    pass

                try:
                    total_credit += Decimal(credit.replace(",", ""))
                except:
                    pass

                data.append([
                    Paragraph(ledger_name, cell_style_left),
                    Paragraph(ledger_type, cell_style_left),
                    Paragraph(debit, cell_style_right),
                    Paragraph(credit, cell_style_right)
                ])

            # --- Balanced Totals Row Allocation ---
            data.append([
                Paragraph("TOTAL", cell_style_bold_left),
                Paragraph("", cell_style_bold_left),
                Paragraph(f"{total_debit:,.2f}", cell_style_bold_right),
                Paragraph(f"{total_credit:,.2f}", cell_style_bold_right)
            ])

            col_widths = [doc.width * 0.45, doc.width * 0.15, doc.width * 0.20, doc.width * 0.20]
            table = Table(data, colWidths=col_widths, repeatRows=1, splitByRow=1)

            last_row_idx = len(data) - 1

            t_style = TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), PRIMARY_COLOR),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                ('INNERGRID', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                # Accounting double line styling rules for the balance framework block
                ('BACKGROUND', (0, last_row_idx), (-1, last_row_idx), ROW_ALT_COLOR),
                ('LINEABOVE', (0, last_row_idx), (-1, last_row_idx), 1, PRIMARY_COLOR),
                ('LINEBELOW', (0, last_row_idx), (-1, last_row_idx), 1.5, PRIMARY_COLOR),
            ])

            # Alternating background context fills
            for r in range(1, last_row_idx):
                if r % 2 == 0:
                    t_style.add('BACKGROUND', (0, r), (-1, r), ROW_ALT_COLOR)

            table.setStyle(t_style)
            elements.append(table)

            # --- Build PDF Document ---
            doc.build(elements, canvasmaker=NumberedCanvas)

            # =========================
            # MODERN PREVIEW DIALOG UI
            # =========================
            preview_dialog = QDialog(self)
            preview_dialog.setWindowTitle("Trial Balance Preview")
            preview_dialog.resize(800, 600)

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
                    "PDF Files (*.pdf)"
                )

                if path:
                    shutil.copyfile(filename, path)
                    QMessageBox.information(preview_dialog, "Saved", f"PDF saved to:\n{path}")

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

class ProfitLossWindow(QWidget):
    def __init__(self, parent=None, current_user=None):
        super().__init__()
        self.current_user = current_user
        self.setWindowTitle("Profit and Loss Statement")
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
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
        self.pl_table.setColumnWidth(0, 400)   # Account column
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
            c.execute("""
                SELECT l.ledger_name, COALESCE(SUM(cb.credit_amount),0) AS amount
                FROM ledgers l
                LEFT JOIN cashbook cb ON cb.credit_ledger_id = l.ledger_id
                WHERE l.ledger_type = 'Income'
                AND (cb.tx_date BETWEEN %s AND %s OR cb.tx_date IS NULL)
                GROUP BY l.ledger_id
            """, (from_date, to_date))
            income_rows = c.fetchall()

            # Fetch Expense Ledgers
            c.execute("""
                SELECT l.ledger_name, COALESCE(SUM(cb.debit_amount),0) AS amount
                FROM ledgers l
                LEFT JOIN cashbook cb ON cb.debit_ledger_id = l.ledger_id
                WHERE l.ledger_type = 'Expense'
                AND (cb.tx_date BETWEEN %s AND %s OR cb.tx_date IS NULL)
                GROUP BY l.ledger_id
            """, (from_date, to_date))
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
            self.pl_table.setItem(net_row, 1, QTableWidgetItem(f"{abs(net_profit):,.2f}"))
            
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
        path, _ = QFileDialog.getSaveFileName(self, "Save as Excel", "", "Excel Files (*.xlsx)")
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
            []  # empty row before data
        ]

        # --- Collect data ---
        income_data = [
            [
                self.pl_table.item(r, 0).text() if self.pl_table.item(r, 0) else "",
                self.pl_table.item(r, 1).text() if self.pl_table.item(r, 1) else ""
            ]
            for r in range(self.pl_table.rowCount())
        ]
        '''expense_data = [
            [
                self.pl_table.item(r, 0).text() if self.pl_table.item(r, 0) else "",
                self.pl_table.item(r, 1).text() if self.pl_table.item(r, 1) else "0.00"
            ]
            for r in range(self.pl_table.rowCount())
        ]'''
        

        writer = pd.ExcelWriter(path, engine='openpyxl')

        # Write header first
        pd.DataFrame(header_rows).to_excel(writer, sheet_name="Income Statement", index=False, header=False, startrow=0)
        pd.DataFrame(income_data, columns=["Income Account", "Amount"]).to_excel(writer, sheet_name="Income", index=False, startrow=len(header_rows))

        '''pd.DataFrame(header_rows).to_excel(writer, sheet_name="Expenses", index=False, header=False, startrow=0)
        pd.DataFrame(expense_data, columns=["Expense Account", "Amount"]).to_excel(writer, sheet_name="Expenses", index=False, startrow=len(header_rows))
'''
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
            SECONDARY_COLOR = colors.HexColor("#475569") # Muted Slate
            BORDER_COLOR = colors.HexColor("#E2E8F0")    # Soft Grey
            ROW_ALT_COLOR = colors.HexColor("#F8FAFC")   # Zebra striping

            sacco_title_style = ParagraphStyle(
                name="SaccoTitle", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=14, leading=16, textColor=PRIMARY_COLOR
            )
            sacco_sub_style = ParagraphStyle(
                name="SaccoSub", parent=styles["Normal"],
                fontName="Helvetica", fontSize=9, leading=11, textColor=SECONDARY_COLOR
            )
            doc_title_style = ParagraphStyle(
                name="DocTitle", parent=styles["Normal"], alignment=2, # Right aligned
                fontName="Helvetica-Bold", fontSize=16, leading=18, textColor=PRIMARY_COLOR
            )
            cell_style_left = ParagraphStyle(
                name="CellLeft", parent=styles["Normal"],
                fontName="Helvetica", fontSize=8.5, leading=12, textColor=PRIMARY_COLOR
            )
            cell_style_right = ParagraphStyle(
                name="CellRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica", fontSize=8.5, leading=12, textColor=PRIMARY_COLOR
            )
            cell_style_bold_left = ParagraphStyle(
                name="CellBoldLeft", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=9, leading=13, textColor=PRIMARY_COLOR
            )
            cell_style_bold_right = ParagraphStyle(
                name="CellBoldRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica-Bold", fontSize=9, leading=13, textColor=PRIMARY_COLOR
            )
            cell_style_header_left = ParagraphStyle(
                name="CellHeaderLeft", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=colors.white
            )
            cell_style_header_right = ParagraphStyle(
                name="CellHeaderRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=colors.white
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
                Paragraph(f"<b>Period:</b> {period_str}", ParagraphStyle('RSub', parent=sacco_sub_style, alignment=2))
            ]
        
            header_table = Table([[header_left, header_right]], colWidths=[doc.width * 0.55, doc.width * 0.45])
            header_table.setStyle(TableStyle([
                ('VALIGN', (0,0), (-1,-1), 'TOP'),
                ('LEFTPADDING', (0,0), (-1,-1), 0),
                ('RIGHTPADDING', (0,0), (-1,-1), 0),
                ('BOTTOMPADDING', (0,0), (-1,-1), 10),
                ('LINEBELOW', (0,0), (-1,-1), 1.5, PRIMARY_COLOR)
            ]))
            elements.append(header_table)
            elements.append(Spacer(1, 15))

            # --- 2. Table Data Assembly ---
            data = [[
                Paragraph("Account Description", cell_style_header_left), 
                Paragraph("Amount", cell_style_header_right)
            ]]

            for r in range(self.pl_table.rowCount()):
                acc = self.pl_table.item(r, 0).text() if self.pl_table.item(r, 0) else ""
                amt = self.pl_table.item(r, 1).text() if self.pl_table.item(r, 1) else ""
            
                # Smart Check: If amount is empty, this row functions as a section banner (e.g., "TOTAL EXPENSES")
                is_summary_line = (amt.strip() == "" or "TOTAL" in acc.upper())
            
                style_l = cell_style_bold_left if is_summary_line else cell_style_left
                style_r = cell_style_bold_right if is_summary_line else cell_style_right
            
                data.append([
                    Paragraph(acc, style_l), 
                    Paragraph(amt, style_r)
                ])

            table = Table(data, colWidths=[doc.width * 0.70, doc.width * 0.30], repeatRows=1, splitByRow=1)

            t_style = TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), PRIMARY_COLOR),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                ('LINEBELOW', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
            ])

            # Dynamic subheader formatting injections
            for r_idx in range(1, len(data)):
                orig_row_idx = r_idx - 1
                acc_text = self.pl_table.item(orig_row_idx, 0).text().upper() if self.pl_table.item(orig_row_idx, 0) else ""
                amt_text = self.pl_table.item(orig_row_idx, 1).text().strip() if self.pl_table.item(orig_row_idx, 1) else ""
            
                if "TOTAL" in acc_text:
                    t_style.add('BACKGROUND', (0, r_idx), (-1, r_idx), ROW_ALT_COLOR)
                    t_style.add('LINEABOVE', (0, r_idx), (-1, r_idx), 1, PRIMARY_COLOR)
                    t_style.add('LINEBELOW', (0, r_idx), (-1, r_idx), 1.5, PRIMARY_COLOR)
                elif amt_text == "":
                    # Accent group category lines (Income/Expense headers)
                    t_style.add('BACKGROUND', (0, r_idx), (-1, r_idx), colors.HexColor("#F1F5F9"))

            table.setStyle(t_style)
            elements.append(table)
            elements.append(Spacer(1, 15))

            # --- 3. Net Summary Callout Card Box ---
            clean_text = re.sub('<.*?>', '', self.result_label.text()).strip()
        
            # Decide banner context tone styling base colors
            if "LOSS" in clean_text.upper() or "-" in clean_text:
                banner_bg = colors.HexColor("#FEF2F2")    # Soft Red tint
                banner_border = colors.HexColor("#FCA5A5")
            else:
                banner_bg = colors.HexColor("#F0FDF4")    # Soft Green tint
                banner_border = colors.HexColor("#86EFAC")

            net_style = ParagraphStyle(
                name="NetSummaryText",
                parent=styles["Normal"],
                alignment=1, # Centered
                fontName="Helvetica-Bold",
                fontSize=11,
                leading=14,
                textColor=PRIMARY_COLOR
            )
        
            net_table = Table([[Paragraph(clean_text, net_style)]], colWidths=[doc.width])
            net_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), banner_bg),
                ('BOX', (0, 0), (-1, -1), 1, banner_border),
                ('PADDING', (0, 0), (-1, -1), 10),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')
            ]))
            elements.append(net_table)

            # --- Build Document Frame ---
            doc.build(elements, canvasmaker=NumberedCanvas)

            # --- PREVIEW DIALOG UI WINDOW ---
            preview_dialog = QDialog(self)
            preview_dialog.setWindowTitle("Profit & Loss Preview")
            preview_dialog.resize(800, 600)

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
                    "PDF Files (*.pdf)"
                )

                if path:
                    shutil.copyfile(filename, path)
                    QMessageBox.information(preview_dialog, "Saved", f"PDF saved to:\n{path}")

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

class saccoName:
    """Represents a SACCO with all key details."""

    def __init__(self, name: str, address: str, reg_no: str, phone: str = "", email: str = "", logo_path: str = None):
        
        self.name = name
        self.address = address
        self.reg_no = reg_no
        self.phone = phone
        self.email = email
        self.logo_path = logo_path  # optional logo for reports

    def report_header_html(self, report_title: str = "", account_name: str = "", date_range: str = "") -> str:
        """Return HTML header for reports with SACCO info, report title, account, and date range."""
        html = "<div style='text-align:center;'>"
        if self.logo_path:
            html += f"<img src='{self.logo_path}' width='100'><br>"
        html += f"<h4>{self.name}</h4>"
        html += f"<h5p>{self.address}<br>Reg No: {self.reg_no}</h5>"
        if report_title:
            html += f"<h4>{report_title}</h4>"
        if account_name:
            html += f"<h6><b>Account:</b> {account_name}</h6>"
        if date_range:
            html += f"<h6><b>Period:</b> {date_range}</h6>"
        html += "</div>"
        return html

    def report_header_text(self, report_title: str = "", account_name: str = "", date_range: str = "") -> str:
        """Return plain text header for console or PDF reports."""
        lines = [self.name, self.address, f"Reg No: {self.reg_no}"]
        if report_title:
            lines.append(report_title)
        if account_name:
            lines.append(f"Account: {account_name}")
        if date_range:
            lines.append(f"Period: {date_range}")
        return "\n".join(lines)




class BalanceSheetWindow(QWidget):
    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        
        self.net_profit = Decimal("0.00")
        self.setWindowTitle("Balance Sheet")
        #self.setMinimumSize(1000, 600)
        self.resize(950, 700)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self._setup_ui()
        self.load_balance_sheet()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        conn = get_connection()
        my_sacco = get_current_sacco(conn)

        # --- SACCO title at top ---
        sacco_title = QLabel(f"{my_sacco.name}\n{my_sacco.address}\nReg No: {my_sacco.reg_no}")
        sacco_title.setStyleSheet("font-size: 18px; font-weight: bold; text-align: center; margin-bottom: 10px;")
        sacco_title.setAlignment(Qt.AlignCenter)
        layout.addWidget(sacco_title)

        # --- Report title under SACCO name ---
        report_title = QLabel("Balance Sheet Report")
        report_title.setStyleSheet("font-size: 16px; font-weight: bold; margin-bottom: 10px;")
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
        self.table.setColumnWidth(0, 60)    # No column
        self.table.setColumnWidth(1, 400)   # Account column
        self.table.setColumnWidth(2, 300)   # Amount column
        self.table.setHorizontalHeaderLabels(["No.", "Account", "Amount"])
        self.table.verticalHeader().setVisible(False)
        #self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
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
        keywords = ["cash", "bank", "current", "receivable", "receivables", "debtor", "inventory", "stock", "prepaid"]
        if ledger_type in ("bank", "company", "debtor"):
            return True
        return any(k in name for k in keywords)

    def _is_current_liability(self, ledger_name: str, ledger_type: str) -> bool:
        name = (ledger_name or "").lower()
        ledger_type = (ledger_type or "").lower()
        keywords = ["current", "payable", "accrued", "overdraft", "creditor", "tax", "vat", "due"]
        if ledger_type == "liability" and any(k in name for k in keywords):
            return True
        # common bank overdraft treated as current
        if "overdraft" in name or ledger_type == "bank":
            return True
        return any(k in name for k in keywords)

    def _append_totals_row(self, table: QTableWidget, total: Decimal, label: str = "TOTAL"):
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
                max_length = max(len(str(cell.value)) if cell.value else 0 for cell in col)
                ws.column_dimensions[col[0].column_letter].width = max_length + 2

            wb.save(file_path)
            QMessageBox.information(self, "Exported", f"Balance Sheet exported successfully to:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export:\n{e}")

 
    
   
    def load_balance_sheet(self):
        conn = get_connection()
        my_sacco = get_current_sacco(conn)

        #from_date = self.from_date.date().toString("yyyy-MM-dd")
        to_date = self.to_date.date().toString("yyyy-MM-dd")
        account_counter = 1

        #data = self.get_trial_balance_data_from_db(from_date=from_date, to_date=to_date)
        data = self.get_trial_balance_data_from_db( to_date=to_date)

        self.table.setRowCount(0)

        totals = {
            "current_asset": Decimal("0.00"),
            "noncurrent_asset": Decimal("0.00"),
            "current_liab": Decimal("0.00"),
            "noncurrent_liab": Decimal("0.00")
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
            if entry["ledger_type"] == "Asset" and self._is_current_asset(entry["ledger_name"], entry["ledger_type"]):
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
            if entry["ledger_type"] == "Asset" and not self._is_current_asset(entry["ledger_name"], entry["ledger_type"]):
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
            if entry["ledger_type"] in ("Liability", "Equity") and self._is_current_liability(entry["ledger_name"], entry["ledger_type"]):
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
            if entry["ledger_type"] in ("Liability", "Equity") and not self._is_current_liability(entry["ledger_name"], entry["ledger_type"]):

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
        #net_profit = Decimal(self.compute_net_profit(from_date=from_date, to_date=to_date))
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

        if total_assets.quantize(Decimal("0.01")) != total_liabilities.quantize(Decimal("0.01")):
            self.total_assets_lbl.setStyleSheet("color:red; font-weight:bold;")
            self.total_liab_lbl.setStyleSheet("color:red; font-weight:bold;")
        else:
            self.total_assets_lbl.setStyleSheet("color:green; font-weight:bold;")
            self.total_liab_lbl.setStyleSheet("color:green; font-weight:bold;")
    
            
    

    def get_trial_balance_data_from_db(self, from_date: str = None, to_date: str = None):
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
                    loan_params = [ to_date]
                cursor.execute(loan_int_sql, tuple(loan_params))
                loan_interest_total = Decimal(str(cursor.fetchone()["loan_interest_total"] or 0))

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

                data.append({
                    "ledger_name": ledger_name,
                    "ledger_type": ledger_type,
                    "debit": debit,
                    "credit": credit,
                    "balance": balance
                })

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
        data = self.get_trial_balance_data_from_db( to_date=to_date)

        total_income = sum(abs(entry["balance"]) for entry in data if entry["ledger_type"] == "Income")
        total_expense = sum(abs(entry["balance"]) for entry in data if entry["ledger_type"] == "Expense")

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
                leftMargin=20 * mm,   # Balanced enterprise margins
                rightMargin=20 * mm,
                topMargin=20 * mm,
                bottomMargin=35 * mm,
            )

            styles = getSampleStyleSheet()
            elements = []

            # --- Premium Corporate Palettes ---
            PRIMARY_COLOR = colors.HexColor("#1E293B")  # Deep Slate
            SECONDARY_COLOR = colors.HexColor("#475569") # Muted Slate
            BORDER_COLOR = colors.HexColor("#E2E8F0")    # Soft Grey
            ROW_ALT_COLOR = colors.HexColor("#F8FAFC")   # Zebra striping

            sacco_title_style = ParagraphStyle(
                name="SaccoTitle", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=14, leading=16, textColor=PRIMARY_COLOR
            )
            sacco_sub_style = ParagraphStyle(
                name="SaccoSub", parent=styles["Normal"],
                fontName="Helvetica", fontSize=9, leading=11, textColor=SECONDARY_COLOR
            )
            doc_title_style = ParagraphStyle(
                name="DocTitle", parent=styles["Normal"], alignment=2, # Right aligned
                fontName="Helvetica-Bold", fontSize=16, leading=18, textColor=PRIMARY_COLOR
            )
            cell_style_left = ParagraphStyle(
                name="CellLeft", parent=styles["Normal"],
                fontName="Helvetica", fontSize=8.5, leading=12, textColor=PRIMARY_COLOR
            )
            cell_style_right = ParagraphStyle(
                name="CellRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica", fontSize=8.5, leading=12, textColor=PRIMARY_COLOR
            )
            cell_style_bold_left = ParagraphStyle(
                name="CellBoldLeft", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=9, leading=13, textColor=PRIMARY_COLOR
            )
            cell_style_bold_right = ParagraphStyle(
                name="CellBoldRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica-Bold", fontSize=9, leading=13, textColor=PRIMARY_COLOR
            )
            cell_style_header_left = ParagraphStyle(
                name="CellHeaderLeft", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=colors.white
            )
            cell_style_header_right = ParagraphStyle(
                name="CellHeaderRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=colors.white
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
                Paragraph(f"<b>{date_range}</b>", ParagraphStyle('RSub', parent=sacco_sub_style, alignment=2))
            ]
        
            header_table = Table([[header_left, header_right]], colWidths=[doc.width * 0.55, doc.width * 0.45])
            header_table.setStyle(TableStyle([
                ('VALIGN', (0,0), (-1,-1), 'TOP'),
                ('LEFTPADDING', (0,0), (-1,-1), 0),
                ('RIGHTPADDING', (0,0), (-1,-1), 0),
                ('BOTTOMPADDING', (0,0), (-1,-1), 10),
                ('LINEBELOW', (0,0), (-1,-1), 1.5, PRIMARY_COLOR)
            ]))
            elements.append(header_table)
            elements.append(Spacer(1, 15))

            # --- 2. Table Data Assembly ---
            data = []

            headers = [
                self.table.horizontalHeaderItem(c).text() if self.table.horizontalHeaderItem(c) else ""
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
                code_text = self.table.item(r, 0).text().strip() if self.table.item(r, 0) else ""
                val_text = self.table.item(r, 2).text().strip() if self.table.item(r, 2) else ""
                is_group_title = (code_text == "" and val_text == "")
            
                # Smart Check: Detect if it is a calculations total row line
                desc_text = self.table.item(r, 1).text().upper() if self.table.item(r, 1) else ""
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

            t_style = TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), PRIMARY_COLOR),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                ('LINEBELOW', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
            ])

            # Apply specific inline structural shading adjustments
            for r_idx in range(1, len(data)):
                orig_row_idx = r_idx - 1
                desc_text = self.table.item(orig_row_idx, 1).text().upper() if self.table.item(orig_row_idx, 1) else ""
                code_text = self.table.item(orig_row_idx, 0).text().strip() if self.table.item(orig_row_idx, 0) else ""
                val_text = self.table.item(orig_row_idx, 2).text().strip() if self.table.item(orig_row_idx, 2) else ""
            
                if "TOTAL" in desc_text:
                    # Add highlighting backgrounds under operational balance metrics
                    t_style.add('BACKGROUND', (0, r_idx), (-1, r_idx), ROW_ALT_COLOR)
                    t_style.add('LINEABOVE', (0, r_idx), (-1, r_idx), 1, PRIMARY_COLOR)
                    t_style.add('LINEBELOW', (0, r_idx), (-1, r_idx), 1.5, PRIMARY_COLOR)
                elif code_text == "" and val_text == "":
                    # Group headers context highlight fill background color
                    t_style.add('BACKGROUND', (0, r_idx), (-1, r_idx), colors.HexColor("#F1F5F9"))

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
                    "PDF Files (*.pdf)"
                )

                if path:
                    shutil.copyfile(filename, path)
                    QMessageBox.information(preview_dialog, "Saved", f"Saved to:\n{path}")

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


class MemberListings(QWidget):
    def __init__(self, parent=None, current_user=None):
        super().__init__()
        self.current_user = current_user
        self.setWindowTitle("Member Listings Report")
        self.resize(950, 600)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))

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
        self.table.setHorizontalHeaderLabels([
            "M_no", "M_name", "Entry_fee", "Share_capital", "Deposits/Contributions", "Loans"
        ])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.layout.addWidget(self.table)

        #self.load_list()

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
                self.table.setItem(row_idx, 2, QTableWidgetItem(f"{Decimal(row['entry_fee'] or 0):,.2f}"))
                self.table.setItem(row_idx, 3, QTableWidgetItem(f"{Decimal(row['share_capital'] or 0):,.2f}"))
                self.table.setItem(row_idx, 4, QTableWidgetItem(f"{Decimal(row['deposits'] or 0):,.2f}"))
                self.table.setItem(row_idx, 5, QTableWidgetItem(f"{Decimal(row['loans'] or 0):,.2f}"))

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
            for col, value in enumerate([total_entry_fee, total_share_capital, total_deposits, total_loans], start=2):
                item = QTableWidgetItem(f"{value:,.2f}")
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                item.setBackground(Qt.lightGray)
                self.table.setItem(total_row, col, item)

        finally:
            conn.close()

    # ----------------------
    def export_to_excel(self):
        conn = get_connection()
        path, _ = QFileDialog.getSaveFileName(self, "Save as Excel", "", "Excel Files (*.xlsx)")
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
            []
        ]

        writer = pd.ExcelWriter(path, engine='openpyxl')
        pd.DataFrame(header_rows).to_excel(writer, index=False, header=False, startrow=0)
        pd.DataFrame(data, columns=[self.table.horizontalHeaderItem(c).text() for c in range(self.table.columnCount())])\
            .to_excel(writer, index=False, startrow=len(header_rows))
        writer.close()
        QMessageBox.information(self, "Export Successful", "Member report exported to Excel successfully.")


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
            SECONDARY_COLOR = colors.HexColor("#475569") # Muted Slate Info
            BORDER_COLOR = colors.HexColor("#E2E8F0")    # Soft Grey Divider
            ROW_ALT_COLOR = colors.HexColor("#F8FAFC")   # Soft Zebra Tint

            sacco_title_style = ParagraphStyle(
                name="SaccoTitle", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=14, leading=16, textColor=PRIMARY_COLOR
            )
            sacco_sub_style = ParagraphStyle(
                name="SaccoSub", parent=styles["Normal"],
                fontName="Helvetica", fontSize=9, leading=11, textColor=SECONDARY_COLOR
            )
            doc_title_style = ParagraphStyle(
                name="DocTitle", parent=styles["Normal"], alignment=2, # Right aligned
                fontName="Helvetica-Bold", fontSize=16, leading=18, textColor=PRIMARY_COLOR
            )
            cell_style_left = ParagraphStyle(
                name="CellLeft", parent=styles["Normal"],
                fontName="Helvetica", fontSize=8, leading=11, textColor=PRIMARY_COLOR
            )
            cell_style_center = ParagraphStyle(
                name="CellCenter", parent=styles["Normal"], alignment=1,
                fontName="Helvetica", fontSize=8, leading=11, textColor=PRIMARY_COLOR
            )
            cell_style_right = ParagraphStyle(
                name="CellRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica", fontSize=8, leading=11, textColor=PRIMARY_COLOR
            )
            cell_style_bold_left = ParagraphStyle(
                name="CellBoldLeft", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=8.5, leading=12, textColor=PRIMARY_COLOR
            )
            cell_style_bold_right = ParagraphStyle(
                name="CellBoldRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica-Bold", fontSize=8.5, leading=12, textColor=PRIMARY_COLOR
            )
            cell_style_header_left = ParagraphStyle(
                name="CellHeaderLeft", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
            )
            cell_style_header_center = ParagraphStyle(
                name="CellHeaderCenter", parent=styles["Normal"], alignment=1,
                fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
            )
            cell_style_header_right = ParagraphStyle(
                name="CellHeaderRight", parent=styles["Normal"], alignment=2,
                fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white
            )

            # --- Document Container Geometry ---
            doc = SimpleDocTemplate(
                filename,
                pagesize=A4,
                leftMargin=20 * mm,
                rightMargin=20 * mm,
                topMargin=20 * mm,
                bottomMargin=35 * mm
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
                Paragraph(f"<b>Generated:</b> {generation_date}", ParagraphStyle('RSub', parent=sacco_sub_style, alignment=2))
            ]
        
            header_table = Table([[header_left, header_right]], colWidths=[doc.width * 0.55, doc.width * 0.45])
            header_table.setStyle(TableStyle([
                ('VALIGN', (0,0), (-1,-1), 'TOP'),
                ('LEFTPADDING', (0,0), (-1,-1), 0),
                ('RIGHTPADDING', (0,0), (-1,-1), 0),
                ('BOTTOMPADDING', (0,0), (-1,-1), 10),
                ('LINEBELOW', (0,0), (-1,-1), 1.5, PRIMARY_COLOR)
            ]))
            elements.append(header_table)
            elements.append(Spacer(1, 15))

            # --- 2. Tabular Information Assembly ---
            data = [[
                Paragraph("Mbr No", cell_style_header_center),
                Paragraph("Member Full Name", cell_style_header_left),
                Paragraph("Entry Fee", cell_style_header_right),
                Paragraph("Share Capital", cell_style_header_right),
                Paragraph("Deposits", cell_style_header_right),
                Paragraph("Loans Balance", cell_style_header_right)
            ]]

            # Summary Accumulators
            tot_fee = Decimal("0.00")
            tot_share = Decimal("0.00")
            tot_dep = Decimal("0.00")
            tot_loan = Decimal("0.00")

            source_headers = ["M_no", "M_name", "Entry_fee", "Share_capital", "Deposits", "Loans"]

            for r in range(self.table.rowCount()):
                row_elements = []
                for c, col_name in enumerate(source_headers):
                    item = self.table.item(r, c)
                    val = item.text().strip() if item else ""

                    if c >= 2:  # Financial Columns Processing
                        try:
                            clean_val = Decimal(val.replace(',', ''))
                        except:
                            clean_val = Decimal("0.00")
                    
                        # Accumulate value to accurate overall summary totals
                        if c == 2: tot_fee += clean_val
                        elif c == 3: tot_share += clean_val
                        elif c == 4: tot_dep += clean_val
                        elif c == 5: tot_loan += clean_val
                    
                        fmt_text = f"{clean_val:,.2f}"
                        row_elements.append(Paragraph(fmt_text, cell_style_right))
                    elif c == 0:
                        row_elements.append(Paragraph(val, cell_style_center))
                    else:
                        row_elements.append(Paragraph(val, cell_style_left))
                data.append(row_elements)

            # Append Accounting Verified Totals Summary Row
            data.append([
                Paragraph("TOTALS", cell_style_bold_left),
                Paragraph("", cell_style_bold_left),
                Paragraph(f"{tot_fee:,.2f}", cell_style_bold_right),
                Paragraph(f"{tot_share:,.2f}", cell_style_bold_right),
                Paragraph(f"{tot_dep:,.2f}", cell_style_bold_right),
                Paragraph(f"{tot_loan:,.2f}", cell_style_bold_right)
            ])

            col_widths = [
                doc.width * 0.12,  # Member No
                doc.width * 0.28,  # Member Name
                doc.width * 0.13,  # Entry Fee
                doc.width * 0.16,  # Share Capital
                doc.width * 0.16,  # Deposits
                doc.width * 0.15   # Loans
            ]

            table = Table(data, colWidths=col_widths, repeatRows=1, splitByRow=1)
            last_row_idx = len(data) - 1

            t_style = TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), PRIMARY_COLOR),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ('BOX', (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                ('INNERGRID', (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                # Classic Accounting Double Underlining Layout Rules
                ('BACKGROUND', (0, last_row_idx), (-1, last_row_idx), ROW_ALT_COLOR),
                ('LINEABOVE', (0, last_row_idx), (-1, last_row_idx), 1, PRIMARY_COLOR),
                ('LINEBELOW', (0, last_row_idx), (-1, last_row_idx), 1.5, PRIMARY_COLOR),
            ])

            # Alternating Row Striping Setup
            for r in range(1, last_row_idx):
                if r % 2 == 0:
                    t_style.add('BACKGROUND', (0, r), (-1, r), ROW_ALT_COLOR)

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
                    "PDF Files (*.pdf)"
                )

                if path:
                    shutil.copyfile(filename, path)
                    QMessageBox.information(preview_dialog, "Saved", f"Saved to:\n{path}")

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




    