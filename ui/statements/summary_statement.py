import datetime
import datetime
from PyQt5.QtWidgets import (
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QWidget,
    QLabel,
    QComboBox,
    QSizePolicy,
    QHeaderView,
)
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebEngine import QtWebEngine

QtWebEngine.initialize()
from PyQt5.QtCore import QDate, Qt, QTimer
from PyQt5.QtGui import (
    QBrush,
    QIcon,
)
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from PyQt5.QtGui import QIcon, QColor

from docx import Document
from reportlab.lib.pagesizes import A4, landscape
from datetime import date, datetime

from services.member_service import MemberService
from db_connection_b2k import get_connection
from services.statement_service import print_all_statements, print_statement
from services.statement_service import get_current_sacco, NumberedCanvas
from ui.resources import resource_path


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


class SummaryStatementWidget(QWidget):
    """Statement viewer with filters and full column set."""

    def __init__(self, sno=None, parent=None, current_user=None):
        super().__init__(parent)
        self.sno = sno
        self.current_user = current_user
        self.setWindowTitle("Member Statement Summary")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))

        self.member_details = {}
        self.transactions = []  # each item has all numeric columns

        main = QVBoxLayout(self)

        # ---------- Filter Bar ----------
        bar = QHBoxLayout()

        # Member dropdown (non-editable, with built-in quick search)
        self.member_combo = QComboBox()
        self.member_combo.setEditable(False)  # ✅ user cannot type directly
        self.member_combo.addItem("Select Member", None)  # default placeholder
        self.member_combo.setFixedSize(200, 40)

        # Populate combo
        for m in MemberService.get_members(as_tuples=False):
            self.member_combo.addItem(f"{m['name']}", m["sno"])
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
        self.table.setHorizontalHeaderLabels(
            [
                "Date",
                "Ref",
                "Description",
                "Share Capital",
                "Fees & Fines",
                "Contribution",
                "Loan",
                "Loan Repay",
                "Loan Interest",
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
                "Date",
                "Ref",
                "Member",
                "Description",
                "Share Capital",
                "Fees & Fines",
                "Contribution",
                "Loan",
                "Loan Repay",
                "Loan Interest",
            ]
        else:
            headers = [
                "Date",
                "Ref",
                "Description",
                "Share Capital",
                "Fees & Fines",
                "Contribution",
                "Loan",
                "Loan Repay",
                "Loan Interest",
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
        # last_year = year_start.year - 1
        current_year = year_start.year

        self.sno = sno
        self.transactions = []
        self.member_details = {}

        with conn.cursor() as c:
            # 1️⃣ Basic member info for header
            c.execute(
                "SELECT sno, name, payroll, company_name FROM memberinfo WHERE sno=%s",
                (sno,),
            )
            self.member_details = c.fetchone() or {}

            # 2️⃣ Opening totals before Jan 1
            prior = self._get_prior_totals(conn, sno)
            if any(prior.values()):
                self.transactions.append(
                    dict(
                        tx_date=date(year_start.year, 1, 1),
                        ref="OPENING BAL",
                        description=f"Opening Bal as at 1 Jan {current_year}",
                        **prior,
                    )
                )

            # 3️⃣ Current-year Contributions
            c.execute(
                """
                SELECT trans_date AS tx_date, trans_no AS ref, category, description, amount
                FROM contributions
                WHERE sno=%s AND trans_date >= %s
            """,
                (sno, year_start),
            )
            for r in c.fetchall():
                desc = r["description"] or ""
                category = r.get("category")
                amt = float(r["amount"] or 0)

                # Skip rows with no amount at all
                if amt == 0:
                    continue

                self.transactions.append(
                    dict(
                        tx_date=r["tx_date"],
                        ref=r["ref"],
                        description=r["description"],  # keep actual description
                        share_capital=self._amount_if(
                            r["amount"], r.get("category"), "Share Capital"
                        ),
                        fees_fines=self._amount_if(
                            r["amount"], r.get("category"), "Fees/Fines"
                        ),
                        contribution=self._amount_if(
                            r["amount"], r.get("category"), "Contribution"
                        ),
                        loan=0,
                        loan_repay=0,
                        loan_interest=0,
                    )
                )

            # 4️⃣ Current-year Loans
            c.execute(
                """
                SELECT Loan_Date AS tx_date, Loan_no AS ref, Description, Loan_Amt
                FROM member_loans
                WHERE SNo=%s AND Loan_Date >= %s
                    AND (Status IS NULL OR Status <> 'Reversed')
            """,
                (sno, year_start),
            )
            for r in c.fetchall():
                self.transactions.append(
                    dict(
                        tx_date=r["tx_date"],
                        ref=r["ref"],
                        description="Loan",
                        share_capital=0,
                        fees_fines=0,
                        contribution=0,
                        loan=float(r["Loan_Amt"] or 0),
                        loan_repay=0,
                        loan_interest=0,
                    )
                )

            # 5️⃣ Current-year Loan Repays
            c.execute(
                """
                SELECT repayment_date AS tx_date, repayment_id AS ref,
                    Description, principal, loan_interest
                FROM loan_repayment
                WHERE Loan_no IN (
                    SELECT Loan_no FROM member_loans WHERE SNo=%s AND (Status IS NULL OR Status <> 'Reversed')
                )
                AND repayment_date >= %s
                AND (status IS NULL OR status <> 'Reversed')
            """,
                (sno, year_start),
            )
            for r in c.fetchall():
                self.transactions.append(
                    dict(
                        tx_date=r["tx_date"],
                        ref=r["ref"],
                        description=r.get("Description") or "Loan Repay",
                        share_capital=0,
                        fees_fines=0,
                        contribution=0,
                        loan=0,
                        loan_repay=float(r["principal"] or 0),
                        loan_interest=float(r["loan_interest"] or 0),
                    )
                )

        # Sort and render
        self.transactions.sort(key=lambda x: x["tx_date"])
        self._render_statement()

    # --------------------------------------------------------------

    def _get_prior_totals(self, conn, sno):
        """
        Totals for everything before 1 Jan of the current year.
        Returns a dict; if all values are 0, member had no prior transactions.
        """

        year_start = date.today().replace(month=1, day=1)
        totals = dict(
            share_capital=0,
            fees_fines=0,
            contribution=0,
            loan=0,
            loan_repay=0,
            loan_interest=0,
        )

        with conn.cursor() as c:
            # contributions / shares / fees (classify by description text)
            c.execute(
                """
                SELECT description, amount
                FROM contributions
                WHERE sno=%s AND trans_date < %s
            """,
                (sno, year_start),
            )
            for r in c.fetchall():
                d = (r["description"] or "").lower()
                a = float(r["amount"] or 0)
                if "share" in d:
                    totals["share_capital"] += a
                elif "fee" in d or "fine" in d:
                    totals["fees_fines"] += a
                elif "contrib" in d:
                    totals["contribution"] += a

            # Loans issued before current year (principal issued)
            c.execute(
                """
                SELECT COALESCE(SUM(Loan_Amt),0) AS total_loan
                FROM member_loans
                WHERE SNo=%s AND Loan_Date < %s
            """,
                (sno, year_start),
            )
            row = c.fetchone()
            totals["loan"] = float(row["total_loan"] or 0)

            # Repayments before current year: sum PRINCIPAL only and interest separately
            c.execute(
                """
                SELECT COALESCE(SUM(principal),0) AS total_principal_repay,
                    COALESCE(SUM(loan_interest),0) AS total_interest
                FROM loan_repayment
                WHERE Loan_no IN (SELECT Loan_no FROM member_loans WHERE SNo=%s)
                AND repayment_date < %s
            """,
                (sno, year_start),
            )
            row = c.fetchone()
            totals["loan_repay"] = float(row["total_principal_repay"] or 0)
            totals["loan_interest"] = float(row["total_interest"] or 0)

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
            self.table.setHorizontalHeaderLabels(
                [
                    "Date",
                    "Ref",
                    "Description",
                    "Share Capital",
                    "Fees & Fines",
                    "Contribution",
                    "Loan",
                    "Loan Repay",
                    "Loan Interest",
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

            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

            self.table.setEditTriggers(QTableWidget.NoEditTriggers)
            # ensure gridlines are shown and color matches printed output
            self.table.setShowGrid(True)
            self.table.setStyleSheet("QTableView { gridline-color: #dcdcdc; }")
            self.layout().addWidget(
                self.table, 1
            )  # add to main layout if not yet added

        transactions = self.transactions
        self.table.setRowCount(len(transactions) + 1)  # extra row for totals

        totals = {
            k: 0.0
            for k in [
                "share_capital",
                "fees_fines",
                "contribution",
                "loan",
                "loan_repay",
                "loan_interest",
            ]
        }

        # Populate rows
        for row, t in enumerate(transactions):
            totals["share_capital"] += float(t["share_capital"])
            totals["fees_fines"] += float(t["fees_fines"])
            totals["contribution"] += float(t["contribution"])
            totals["loan"] += float(t["loan"])
            totals["loan_repay"] += float(t["loan_repay"])
            totals["loan_interest"] += float(t["loan_interest"])

            # Date / Ref / Description
            date_item = QTableWidgetItem(format_date_for_table(t["tx_date"]))
            ref_item = QTableWidgetItem(str(t["ref"]))
            desc_item = QTableWidgetItem(str(t["description"]))

            # If this is the opening balance row mark it bold and highlight
            is_opening = str(t.get("ref", "")).strip().upper().startswith("OPENING")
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
                ("share_capital", 3),
                ("fees_fines", 4),
                ("contribution", 5),
                ("loan", 6),
                ("loan_repay", 7),
                ("loan_interest", 8),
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
        totals_label.setBackground(QBrush(QColor("#e0e0e0")))
        self.table.setItem(last_row, 0, totals_label)
        self.table.setSpan(last_row, 0, 1, 3)  # span first three columns

        # Totals cells formatted and bold and ensure a top border visual by applying background/font
        totals_map = [
            ("share_capital", 3),
            ("fees_fines", 4),
            ("contribution", 5),
            ("loan", 6),
            ("loan_repay", 7),
            ("loan_interest", 8),
        ]
        for key, col_idx in totals_map:
            item = QTableWidgetItem(self._fmt(totals[key]))
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            item.setBackground(QBrush(QColor("#e0e0e0")))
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
                rows.append(
                    dict(
                        loan_no=r["Loan_no"],
                        description=r["description"] or "",
                        payable=float(r["payable"] or 0),
                        paid=float(r["paid"] or 0),  # principal paid
                        balance=float(r["balance"] or 0),  # Loan_Amt - principal_paid
                        pending_int=float(r["int_paid"] or 0),
                    )
                )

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
                rows.append(
                    dict(
                        member=r["guaranteed_name"],
                        loan_no=r["Loan_no"],
                        dated=r["Dated"],
                        amount=amt,
                    )
                )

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
            data.append(
                [
                    r["loan_no"],
                    r["description"],
                    f"{r['payable']:,.2f}",
                    f"{r['paid']:,.2f}",
                    f"{r['balance']:,.2f}",
                ]
            )
            totals["payable"] += r["payable"]
            totals["paid"] += r["paid"]
            totals["balance"] += r["balance"]

        # Totals row
        data.append(
            [
                "TOTAL",
                "",
                f"{totals['payable']:,.2f}",
                f"{totals['paid']:,.2f}",
                f"{totals['balance']:,.2f}",
            ]
        )
        return data

    def _get_loan_guarantee_data(self, conn, sno=None):
        """Return list of lists suitable for ReportLab Table (first row = headers)"""
        rows = self._fetch_loan_guarantees(conn, sno)
        data = [["Guaranteed Member", "Loan No", "Dated", "Amount"]]

        total = 0.0
        if not rows:
            data.append(["No guarantees found", "", "", "0.00"])
        else:
            for r in rows:
                amt = float(r.get("amount", 0) or 0)
                total += amt
                data.append([r["member"], r["loan_no"], str(r["dated"]), f"{amt:,.2f}"])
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
            c.execute(
                "SELECT sno, name, payroll, company_name FROM memberinfo WHERE sno=%s",
                (sno,),
            )
            details = c.fetchone() or {}

            # 1. Opening Balances
            prior = self._get_prior_totals(conn, sno)
            if any(prior.values()):
                transactions.append(
                    dict(
                        tx_date=date(year_start.year, 1, 1),
                        ref="OPENING BAL",
                        description=f"Opening Bal as at 1 Jan {year_start.year}",
                        **prior,
                    )
                )

            # 2. Contributions
            c.execute(
                "SELECT trans_date AS tx_date, trans_no AS ref, category, description, amount FROM contributions WHERE sno=%s AND trans_date >= %s",
                (sno, year_start),
            )
            for r in c.fetchall():
                amt = float(r["amount"] or 0)
                if amt == 0:
                    continue
                transactions.append(
                    dict(
                        tx_date=r["tx_date"],
                        ref=r["ref"],
                        description=r["description"],
                        share_capital=self._amount_if(
                            r["amount"], r.get("category"), "Share Capital"
                        ),
                        fees_fines=self._amount_if(
                            r["amount"], r.get("category"), "Fees/Fines"
                        ),
                        contribution=self._amount_if(
                            r["amount"], r.get("category"), "Contribution"
                        ),
                        loan=0,
                        loan_repay=0,
                        loan_interest=0,
                    )
                )

            # 4️⃣ Current-year Loans
            c.execute(
                """
                SELECT Loan_Date AS tx_date, Loan_no AS ref, Description, Loan_Amt
                FROM member_loans
                WHERE SNo=%s AND Loan_Date >= %s
                    AND (Status IS NULL OR Status <> 'Reversed')
            """,
                (sno, year_start),
            )
            for r in c.fetchall():
                transactions.append(
                    dict(
                        tx_date=r["tx_date"],
                        ref=r["ref"],
                        description="Loan",
                        share_capital=0,
                        fees_fines=0,
                        contribution=0,
                        loan=float(r["Loan_Amt"] or 0),
                        loan_repay=0,
                        loan_interest=0,
                    )
                )

            # 5️⃣ Current-year Loan Repays
            c.execute(
                """
                SELECT repayment_date AS tx_date, repayment_id AS ref,
                    Description, principal, loan_interest
                FROM loan_repayment
                WHERE Loan_no IN (
                    SELECT Loan_no FROM member_loans WHERE SNo=%s AND (Status IS NULL OR Status <> 'Reversed')
                )
                AND repayment_date >= %s
                AND (status IS NULL OR status <> 'Reversed')
            """,
                (sno, year_start),
            )
            for r in c.fetchall():
                transactions.append(
                    dict(
                        tx_date=r["tx_date"],
                        ref=r["ref"],
                        description=r.get("Description") or "Loan Repay",
                        share_capital=0,
                        fees_fines=0,
                        contribution=0,
                        loan=0,
                        loan_repay=float(r["principal"] or 0),
                        loan_interest=float(r["loan_interest"] or 0),
                    )
                )
            transactions.sort(key=lambda x: x["tx_date"])
            return details, transactions

    def _generate_pdf_file(self, conn, filename, member_details, transactions):
        """Builds the ReportLab document using the styling from your print_statement."""
        my_sacco = get_current_sacco(conn)
        styles = getSampleStyleSheet()
        elements = []

        # --- Advanced Typography & Branding Styles ---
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
        section_heading = ParagraphStyle(
            name="SectionHeading",
            parent=styles["Heading3"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=PRIMARY_COLOR,
            spaceBefore=12,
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

        current_date = datetime.now().strftime("%d %b %Y")
        header_right = [
            Paragraph("MEMBER STATEMENT", doc_title_style),
            Spacer(1, 4),
            Paragraph(
                f"<b>Date:</b> {current_date}",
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
                    ("LINEBELOW", (0, 0), (-1, -1), 1, PRIMARY_COLOR),
                ]
            )
        )
        elements.append(header_table)
        elements.append(Spacer(1, 12))

        # --- 2. Member Meta Cards ---
        name = member_details.get("name", "Unknown")
        sno = member_details.get("sno", "")
        company = member_details.get("company_name", "")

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

        # --- 3. Main Transaction Table Data Processing ---
        elements.append(Paragraph("Transaction History", section_heading))
        raw_headers = [
            "Date",
            "Ref",
            "Description",
            "Share Capital",
            "Fees & Fines",
            "Contribution",
            "Loan",
            "Loan Repay",
            "Loan Interest",
        ]

        # Wrap headers cleanly in Paragraph objects
        headers = []
        for idx, txt in enumerate(raw_headers):
            style = cell_style_header_left if idx < 3 else cell_style_header_right
            headers.append(Paragraph(txt, style))
        data = [headers]

        totals = {
            k: 0.0
            for k in [
                "share_capital",
                "fees_fines",
                "contribution",
                "loan",
                "loan_repay",
                "loan_interest",
            ]
        }

        # Process and wrap transaction items
        for t in transactions:
            row = [
                Paragraph(format_date_for_table(t["tx_date"]), cell_style_left),
                Paragraph(str(t.get("ref", "")), cell_style_left),
                Paragraph(str(t.get("description", "")), cell_style_left),
                Paragraph(self._fmt(t.get("share_capital", 0)), cell_style_right),
                Paragraph(self._fmt(t.get("fees_fines", 0)), cell_style_right),
                Paragraph(self._fmt(t.get("contribution", 0)), cell_style_right),
                Paragraph(self._fmt(t.get("loan", 0)), cell_style_right),
                Paragraph(self._fmt(t.get("loan_repay", 0)), cell_style_right),
                Paragraph(self._fmt(t.get("loan_interest", 0)), cell_style_right),
            ]
            data.append(row)
            for k in totals:
                totals[k] += float(t.get(k, 0))

        # Add Totals Row wrapped in Paragraph objects
        totals_row = [
            Paragraph("<b>TOTALS</b>", cell_style_left),
            Paragraph("", cell_style_left),
            Paragraph("", cell_style_left),
        ]
        for k in [
            "share_capital",
            "fees_fines",
            "contribution",
            "loan",
            "loan_repay",
            "loan_interest",
        ]:
            totals_row.append(
                Paragraph(f"<b>{self._fmt(totals[k])}</b>", cell_style_right)
            )
        data.append(totals_row)

        # Calculate precise column allocations
        col_widths = [usable_width * 0.10, usable_width * 0.10, usable_width * 0.22]
        remaining = usable_width - sum(col_widths)
        col_widths.extend([remaining / 6] * 6)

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
                # Totals highlighted bar styling
                ("BACKGROUND", (0, last_row_idx), (-1, last_row_idx), ROW_ALT_COLOR),
                ("LINEABOVE", (0, last_row_idx), (-1, last_row_idx), 1, PRIMARY_COLOR),
            ]
        )

        # Alternating row background for transaction records
        for r in range(1, last_row_idx):
            if r % 2 == 0:
                t_style.add("BACKGROUND", (0, r), (-1, r), ROW_ALT_COLOR)

        table.setStyle(t_style)
        elements.append(table)

        # --- 4. Sub-Tables: Loan Analysis & Guarantees ---
        sno = member_details.get("sno")
        for title, func in [
            ("Loan Analysis", self._get_loan_analysis_data),
            ("Loan Guarantees", self._get_loan_guarantee_data),
        ]:
            raw_sub_data = func(conn, sno)
            if raw_sub_data:
                elements.append(Paragraph(title, section_heading))

                # Format and structurally wrap all inner text metrics safely
                formatted_sub_data = []
                for r_idx, row in enumerate(raw_sub_data):
                    sub_row = []
                    for c_idx, val in enumerate(row):
                        if r_idx == 0:
                            style = (
                                cell_style_header_left
                                if c_idx < 2
                                else cell_style_header_right
                            )
                        else:
                            style = cell_style_left if c_idx < 2 else cell_style_right
                        sub_row.append(Paragraph(str(val), style))
                    formatted_sub_data.append(sub_row)

                sub_num_cols = len(formatted_sub_data[0])
                t_obj = Table(
                    formatted_sub_data,
                    colWidths=[usable_width / sub_num_cols] * sub_num_cols,
                    repeatRows=1,
                )
                l_row = len(formatted_sub_data) - 1

                t_obj.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), SECONDARY_COLOR),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("TOPPADDING", (0, 0), (-1, -1), 5),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                            ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                            ("INNERGRID", (0, 0), (-1, -2), 0.5, BORDER_COLOR),
                            # Totals line break accents
                            ("BACKGROUND", (0, l_row), (-1, l_row), ROW_ALT_COLOR),
                            ("LINEABOVE", (0, l_row), (-1, l_row), 1, SECONDARY_COLOR),
                        ]
                    )
                )
                elements.append(t_obj)

        # --- Build Document Frame ---
        doc = SimpleDocTemplate(
            filename,
            pagesize=landscape(A4),
            leftMargin=20,
            rightMargin=20,  # Breathing room expansion
            topMargin=20,
            bottomMargin=35,
        )
        doc.build(elements, canvasmaker=NumberedCanvas)
