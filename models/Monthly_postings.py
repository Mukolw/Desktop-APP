
# posting_dialog.py
from PyQt5.QtGui import QBrush, QColor, QIcon
from PyQt5.QtWidgets import (
    QDialog, QFormLayout, QHBoxLayout, QVBoxLayout, QLabel, QLineEdit, QMainWindow,QSizePolicy,QGridLayout,
    QComboBox, QPushButton, QDateEdit,QCompleter, QMessageBox, QTextEdit, QDoubleSpinBox,QTableWidget,
     QWidget ,QFileDialog , QCheckBox , QHeaderView, QTabWidget,  QTableWidgetItem,QScrollArea , QMdiSubWindow, QItemDelegate
)
from PyQt5.QtCore import QDate, QTimer,Qt, pyqtSignal,QSize, QThread
import pymysql, os, openpyxl, uuid, sys, re, pandas as pd, traceback
from pymysql.cursors import DictCursor
import db_connection_b2k   # type: ignore # adapt path if needed
from db_connection_b2k import get_current_database, get_master_connection,get_connection # type: ignore
from pymysql.cursors import DictCursor
from decimal import Decimal, ROUND_HALF_UP

from openpyxl import Workbook
wb = Workbook()

from datetime import date, datetime, timedelta
from .member import get_members, get_member_by_sno  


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

def get_current_sacco():
    conn = get_connection()
    try:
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
    finally:
        conn.close()


# DESCRIPTION_OPTIONS = ["Entry Fee", "Contribution", "Share Capital", "Loan Repay"]
def load_ledgers():
    """Load ledger names from the ledgers table"""
    conn = db_connection_b2k.get_connection()
    try:
        with conn.cursor() as c:
            c.execute("SELECT ledger_name FROM ledgers ORDER BY ledger_name")
            ledgers = [row["ledger_name"] for row in c.fetchall()]
        return ledgers
    finally:
        conn.close()

def load_company_ledgers(self):
    if not hasattr(self, "_ledger_cache") or self._ledger_cache is None:
        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cursor:
                cursor.execute("""
                    SELECT ledger_name 
                    FROM ledgers 
                    WHERE category = 'Accounts Receivable'
                    ORDER BY ledger_name
                """)
                self._ledger_cache = [r["ledger_name"] for r in cursor.fetchall()]
        finally:
            conn.close()

    return self._ledger_cache





def generate_tr_no(conn):
    """
    Generates TRB0000001 using SAME transaction connection.
    """
    # conn = get_connection()
    with conn.cursor() as cursor:
        cursor.execute("""
            SELECT IFNULL(MAX(CAST(SUBSTRING(trans_no, 4) AS UNSIGNED)), 0) AS mx
            FROM contributions
            FOR UPDATE
        """)
        row = cursor.fetchone()
        next_num = int(row["mx"]) + 1
        return f"TRB{next_num:07d}"



def generate_next_journal_id(conn):
    """
    Generate next sequential Journal ID in the format JRN-000001.
    Handles both string and integer IDs safely.
    """
    with conn.cursor() as c:
        c.execute("SELECT journal_id FROM journals ORDER BY journal_id DESC LIMIT 1")
        last = c.fetchone()

        if last and last.get("journal_id"):
            last_id = last["journal_id"]

            # ✅ Handle string format: JRN-000123
            if isinstance(last_id, str) and "-" in last_id:
                try:
                    last_num = int(last_id.split("-")[1])
                except Exception:
                    last_num = 0

            # ✅ Handle integer format: 123
            elif isinstance(last_id, int):
                last_num = last_id

            else:
                last_num = 0

            next_num = last_num + 1
        else:
            next_num = 1

        return f"JRN-{next_num:05d}"

def generate_repayment_id():
    """
    Generates next repayment id. Default format: LRP-0000001
    Change format if you require a different prefix (e.g. lon0000001).
    """
    conn = db_connection_b2k.get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT IFNULL(MAX(CAST(SUBSTRING(repayment_id, 5) AS UNSIGNED)), 0) AS mx
                FROM loan_repayment
                WHERE repayment_id LIKE 'LRP-%'
            """)
            row = cursor.fetchone()
            maxv = row["mx"] if row and ("mx" in row) else 0
            next_num = int(maxv) + 1
            return f"LRP-{next_num:07d}"
    finally:
        conn.close()

def mark_entry_fee_paid(sno, conn):
    """
    Check if a member's Entry Fee is fully paid (>=500) and activate them if they are
    currently 'New Member'. Uses the provided connection if given.
    """
    

    try:
        with conn.cursor() as c:

            # DEBUG — show all contributions for this member
            c.execute("""
                SELECT sno, amount, description
                FROM contributions
                WHERE sno = %s
            """, (sno,))
            debug_rows = c.fetchall()
            # print("DEBUG contributions rows for", sno, "=>", debug_rows)

            # Sum all Entry Fee amounts (case-insensitive, contains 'entry fee')
            c.execute("""
                SELECT COALESCE(SUM(amount), 0) AS total_paid
                FROM contributions
                WHERE sno = %s
                  AND LOWER(description) LIKE '%%entry fee%%'
            """, (sno,))
            total_paid = c.fetchone()["total_paid"]

            # Get current status
            c.execute("SELECT status FROM memberinfo WHERE sno = %s", (sno,))
            row = c.fetchone()
            status = row["status"] if row else None

            # print("Entry Fee Debug => sno:", sno,
            #       "total_paid:", total_paid,
            #       "status_before:", status)

            # Activate only if fully paid and currently New Member
            if total_paid >= 1000 and status == "New Member":
                c.execute("""
                    UPDATE memberinfo
                    SET status = 'Active'
                    WHERE sno = %s AND status = 'New Member'
                """, (sno,))
                
            else:
                print("Entry Fee Debug => NOT activated")

    except Exception as e:
        print("Error in mark_entry_fee_paid:", e)
    




def calculate_monthly_payment(rate, nper, pv):
    # if rate == 0:
    #     return pv / nper
    # r = rate / 100
    # pmt = pv * (r * (1 + r) ** nper) / ((1 + r) ** nper - 1)
    # return pmt
    """
    New formula: ((0.5 * P * (r/100) * (n + 1)) + P) / n
    rate is already the monthly percentage rate
    """
    if nper <= 0:
        return 0
    return ((0.5 * pv * (rate / 100) * (nper + 1)) + pv) / nper


def load_banks():
    conn = db_connection_b2k.get_connection()
    try:
        with conn.cursor() as c:
            c.execute("SELECT Bank_name FROM banks ORDER BY Bank_name")
            return [row["Bank_name"] for row in c.fetchall()]
    finally:
        conn.close()




def get_ledger_id(ledger_name, conn=None):
    ledger_name = ledger_name.strip()  # remove accidental spaces
    conn = db_connection_b2k.get_connection()
    try:
        with conn.cursor() as c:
            c.execute("SELECT ledger_id FROM ledgers WHERE ledger_name=%s", (ledger_name,))
            row = c.fetchone()
            
            return row["ledger_id"] if row else None
    finally:
        conn.close()

def get_current_sacco_for_database():
    
    db_name = get_current_database()
    conn = get_connection()
    try:
        with conn.cursor(DictCursor) as cursor:
            cursor.execute("SELECT * FROM sacco_details LIMIT 1")
            sacco = cursor.fetchone()
            return sacco
    finally:
        conn.close()

def post_double_entry(conn, date, amount, debit_ledger, credit_ledger,
                      source_table, source_id, description, 
                      folio_no= None, mode = None, bank_name=None, 
                      member_no=None,remarks= None):
    """
    Insert a double-entry transaction into cashbook.
    """
    
    # --- sanitize mode_of_pmt ---
    valid_modes = ["Cash", "Bank", "Suspense", ""]
    if mode not in valid_modes and mode is not None:
        mode = None  # ✅ fallback to NULL

    # --- sanitize bank ---
    bank_name = bank_name.strip() if isinstance(bank_name, str) else bank_name
    if not bank_name:
        bank_name = None

    #conn = db_connection_b2k.get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO cashbook (
                     tx_date, source_table, source_id, member_no, description,
                    folio_no, debit_amount, credit_amount,
                    debit_ledger_id, credit_ledger_id,
                    mode_of_pmt, bank, created_at, remarks
                )
                VALUES (%s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s,
                    %s, %s, NOW(), %s)
            """, (
                date, source_table, source_id, member_no, description,
                folio_no, amount, amount,
                debit_ledger, credit_ledger,
                mode, bank_name, remarks
            ))
        # conn.commit()
    except Exception as e:
        raise Exception(f"Error posting double entry: {e}")



def update_guarantors_and_loan_status(cursor, loan_no, principal_portion, total_payable):
    """
    Updates guarantor 'Relieved' amounts proportionally to principal repaid,
    and marks the loan as 'Repaid' when fully paid.

    Args:
        cursor: Active database cursor (within an open transaction)
        loan_no: Loan number being repaid
        principal_portion: Decimal amount of the repayment that is principal
        total_payable: Total amount due for this loan
    """

    # --- 1️⃣ Release guarantors proportionally ---
    cursor.execute("""
        SELECT g_id, Guarantor_SNo, Guaranteed_Amount, Relieved
        FROM loan_guarantor
        WHERE Loan_no = %s
    """, (loan_no,))
    guarantors = cursor.fetchall()

    if guarantors:
        total_guaranteed = sum(Decimal(str(g["Guaranteed_Amount"] or 0)) for g in guarantors)
        if total_guaranteed > 0:
            for g in guarantors:
                g_id = g["g_id"]
                guaranteed_amt = Decimal(str(g.get("Guaranteed_Amount") or "0"))
                already_relieved = Decimal(str(g.get("Relieved") or "0"))

                # Proportional release based on share
                if total_guaranteed <= 0:
                    return
                share_ratio = guaranteed_amt / total_guaranteed
                to_release = (principal_portion * share_ratio).quantize(Decimal("0.01"), ROUND_HALF_UP)

                max_releasable = max(Decimal("0.00"), guaranteed_amt - already_relieved)
                release_amount = min(to_release, max_releasable)

                if release_amount > 0:
                    new_relieved = already_relieved + release_amount
                    cursor.execute("""
                        UPDATE loan_guarantor
                        SET Relieved = %s
                        WHERE g_id = %s
                    """, (str(new_relieved), g_id))

    # --- 2️⃣ Check if the loan is fully repaid ---
    cursor.execute("""
        SELECT IFNULL(SUM(payment_amount),0) AS paid
        FROM loan_repayment
        WHERE Loan_no = %s
    """, (loan_no,))
    paid_total = Decimal(str(cursor.fetchone()["paid"] or 0))

    if paid_total >= Decimal(str(total_payable)):
        cursor.execute("""
            UPDATE member_loans
            SET Status = 'Repaid'
            WHERE Loan_no = %s
        """, (loan_no,))

def get_all_pending_loans(sno, as_of_date=None):
    if as_of_date is None:
        as_of_date = date.today()

    if isinstance(as_of_date, datetime):
        as_of_date = as_of_date.date()

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT 
                    ml.Loan_no,
                    ml.Loan_Amt,
                    ml.Int_rate,
                    ml.Monthly_pay,
                    ml.Effective_date,
                    (
                        ml.Loan_Amt - IFNULL(
                            (
                                SELECT SUM(r.principal)
                                FROM loan_repayment r
                                WHERE r.Loan_no = ml.Loan_no
                            ), 0
                        )
                    ) AS Remaining
                FROM member_loans ml
                WHERE ml.SNo = %s
                  AND (ml.Status IS NULL OR ml.Status NOT IN ('Repaid','Reversed'))
                  AND (ml.Effective_date IS NULL OR ml.Effective_date <= %s)
            """, (sno, as_of_date))

            rows = cursor.fetchall()

            pending = []
            for r in rows:
                rem = Decimal(str(r.get("Remaining") or 0))

                if rem > 0:
                    pending.append({
                        "Loan_no": r["Loan_no"],
                        "Loan_Amt": Decimal(str(r["Loan_Amt"] or 0)),
                        "Remaining": rem,
                        "Monthly_pay": Decimal(str(r.get("Monthly_pay") or 0)),
                        "Int_rate": float(r.get("Int_rate") or 0),
                        "Effective_date": r.get("Effective_date")
                    })

            return pending

    finally:
        conn.close()

def load_monthly_data(conn, start_date, end_date):
    with conn.cursor() as c:

        # MEMBERS
        c.execute("""
            SELECT sno, name, monthly_contribution, status
            FROM memberinfo
        """)
        members = c.fetchall()

        # ENTRY FEES
        c.execute("""
            SELECT sno, COALESCE(SUM(amount),0) AS paid
            FROM contributions
            WHERE description LIKE 'Entry Fee%%'
            GROUP BY sno
        """)
        entry_fee_map = {r["sno"]: Decimal(str(r["paid"])) for r in c.fetchall()}

        # CONTRIBUTIONS THIS MONTH
        c.execute("""
            SELECT sno, COUNT(*) cnt
            FROM contributions
            WHERE description LIKE 'Contribution%%'
              AND trans_date >= %s AND trans_date < %s
            GROUP BY sno
        """, (start_date, end_date))
        contrib_map = {r["sno"]: r["cnt"] for r in c.fetchall()}

        # LOAN REPAYMENTS THIS MONTH
        c.execute("""
            SELECT sno, loan_no, COUNT(*) cnt
            FROM loan_repayment
            WHERE repayment_date >= %s AND repayment_date < %s
            GROUP BY sno, loan_no
        """, (start_date, end_date))
        loan_posted_map = {(r["sno"], r["loan_no"]): r["cnt"] for r in c.fetchall()}

        # ALL LOANS (WITH REMAINING)
        c.execute("""
            SELECT 
                ml.SNo,
                ml.Loan_no,
                ml.Loan_Amt,
                ml.Int_rate,
                ml.Monthly_pay,
                ml.Effective_date,
                (ml.Loan_Amt - IFNULL(SUM(r.principal),0)) AS Remaining
            FROM member_loans ml
            LEFT JOIN loan_repayment r 
                ON r.Loan_no = ml.Loan_no
            GROUP BY ml.Loan_no
        """)

        loans_map = {}
        for r in c.fetchall():
            if Decimal(str(r["Remaining"] or 0)) <= 0:
                continue

            loans_map.setdefault(r["SNo"], []).append(r)

        return members, entry_fee_map, contrib_map, loan_posted_map, loans_map

def determine_postings_fast(
    member,    entry_fee_map,    contrib_map,    loan_posted_map,
    loans_map,    entry_fee_due,    posting_date,    selected_category="All",
    ignore_monthly_posted=True
):
    postings = []

    sno = member["sno"]
    status = (member.get("status") or "").lower()
    monthly_contrib = Decimal(str(member.get("monthly_contribution") or 0))

    paid_entry = entry_fee_map.get(sno, Decimal("0"))
    remaining_entry_fee = max(entry_fee_due - paid_entry, 0)

    if not ignore_monthly_posted:
        if contrib_map.get(sno, 0) > 0:
            monthly_contrib = Decimal("0")

    # CONTRIBUTION
    if selected_category in ("All", "Contribution") and monthly_contrib > 0:
        postings.append({
            "desc": "Contribution",
            "amount": monthly_contrib
        })

    # ENTRY FEE
    if selected_category in ("All", "Entry Fee"):
        #if status == "new member" and remaining_entry_fee > 0:
        if status == "new member":
            postings.append({
                "desc": "Entry Fee",
                "amount": remaining_entry_fee
            })

    # LOANS
    if selected_category in ("All", "Loan Repay"):

        for loan in loans_map.get(sno, []):

            loan_no = loan["Loan_no"]

            if not ignore_monthly_posted:
                if (sno, loan_no) in loan_posted_map:
                    continue

            remaining = Decimal(str(loan["Remaining"]))
            rate = Decimal(str(loan["Int_rate"])) / Decimal("100")

            interest = remaining * rate
            monthly_pay = Decimal(str(loan["Monthly_pay"]))

            principal = min(monthly_pay - interest, remaining)
            pay_amount = principal + interest

            if pay_amount > 0:
                postings.append({
                    "desc": "Loan Repay",
                    "loan_no": loan_no,
                    "amount": pay_amount
                })

    return postings

def load_monthly_postings(self, selected_category="All"):
    self.checked_rows = set()
    self.table.setRowCount(0)
    self.table.setUpdatesEnabled(False)
    self.table.blockSignals(True)

    rows = []

    conn = get_connection()

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT entry_fee FROM sacco_details LIMIT 1")
        row = cursor.fetchone()
        # Fallback to 500 if the table is empty or column is null
        entry_fee_due = Decimal(str(row['entry_fee'])) if row and row['entry_fee'] is not None else Decimal("500")

        posting_date = self.date_edit.date().toPyDate()

        start_date = posting_date.replace(day=1)
        end_date = (start_date.replace(month=start_date.month+1)
                    if start_date.month < 12
                    else start_date.replace(year=start_date.year+1, month=1))

        # 🚀 LOAD EVERYTHING ONCE
        members, entry_fee_map, contrib_map, loan_posted_map, loans_map = load_monthly_data(
            conn, start_date, end_date
        )

    finally:
        conn.close()

    #entry_fee_due = Decimal("500")  # or from sacco settings

    total_contrib = Decimal("0")
    total_entry = Decimal("0")
    total_loan = Decimal("0")

    added = set()

    for m in members:

        postings = determine_postings_fast(
            m,
            entry_fee_map,
            contrib_map,
            loan_posted_map,
            loans_map,
            entry_fee_due,
            posting_date,
            selected_category,
            ignore_monthly_posted=True
        )

        for p in postings:
            key = (m["sno"], p["desc"], p.get("loan_no", ""))

            if key in added:
                continue

            rows.append((m["sno"], m["name"], p["amount"], p["desc"], p.get("loan_no", "")))
            added.add(key)

            if p["desc"] == "Contribution":
                total_contrib += p["amount"]
            elif p["desc"] == "Entry Fee":
                total_entry += p["amount"]
            elif p["desc"] == "Loan Repay":
                total_loan += p["amount"]

    # --- render once ---
    self.table.setRowCount(len(rows))

    for i, (sno, name, amt, desc, loan_no) in enumerate(rows):
        chk = QCheckBox()
        chk.blockSignals(True)  # prevent noise during load
        chk.setChecked(False)
        chk.blockSignals(False)
        chk.stateChanged.connect(self.on_row_checkbox_changed)

        self.table.setCellWidget(i, 0, chk)

        self.table.setItem(i, 1, QTableWidgetItem(str(sno)))
        self.table.setItem(i, 2, QTableWidgetItem(name))
        self.table.setItem(i, 3, QTableWidgetItem(f"{amt:,.2f}"))
        self.table.setItem(i, 4, QTableWidgetItem(desc))
        self.table.setItem(i, 5, QTableWidgetItem(str(loan_no)))

    self.total_contrib_label.setText(f"{total_contrib:,.2f}")
    self.total_entry_fee_label.setText(f"{total_entry:,.2f}")
    self.total_loan_label.setText(f"{total_loan:,.2f}")

    self.table.blockSignals(False)
    self.table.setUpdatesEnabled(True)
    self.table.viewport().update()






def save_contribution_and_cashbook(
    conn, trans_no, date_str, sno, account_ui, folio_no,
    amount, description, bank_name=None, mode=None,
    debit_ledger_id=None,  ledger_name=None, 
    category=None, posted_by=None, ledger_map = None
):
    """
    Insert a contribution and matching double-entry cashbook row.
    Handles negative amounts by reversing ledgers.
    """

    if conn is None:
        raise ValueError("Database connection is missing")

    try:
        with conn.cursor() as cursor:
            if ledger_map is None:
                cursor.execute("SELECT ledger_name, ledger_id FROM ledgers")
                ledger_map = {
                    r["ledger_name"].strip().upper(): r["ledger_id"]
                    for r in cursor.fetchall()
                }

            # 1️⃣ Insert contribution record
            cursor.execute("""
                INSERT INTO contributions
                    (trans_no, trans_date, sno, amount, category,
                     description, created_at, account, Bank, folio_no, posted_by)
                VALUES (%s, %s, %s, %s, %s,  %s, NOW(), %s, %s, %s, %s)
            """, (
                trans_no, date_str, sno, float(amount), category,
                description, account_ui, bank_name, folio_no, posted_by
            ))

            # 2️⃣ Determine if amount is negative
            amount = Decimal(str(amount))
            amount_positive = abs(amount)
            is_negative = amount < 0

            # 3️⃣ Determine default ledgers if not provided
            if debit_ledger_id:
                debit_ledger = debit_ledger_id
                
            else:
                # Prefer explicit mappings
                if not account_ui:
                    raise Exception("No account provided for debit ledger")
                if account_ui == "Cash":
                    debit_ledger = ledger_map.get("PETTY CASH")
                elif account_ui == "Suspense":
                    debit_ledger = ledger_map.get("Suspense")
                elif account_ui == "Bank":
                    # if bank_name given, use that ledger; else fallback
                    debit_ledger = ledger_map.get(bank_name.strip().upper()) if bank_name else ledger_map.get("Bank Account")
                else:
                    # Try using the account_ui as a ledger name (e.g., company ledger)
                    debit_ledger = ledger_map.get(account_ui.strip().upper()) or ledger_map.get("Bank Account")

            
            if not ledger_name:
                raise Exception("ledger_name is required for credit ledger")

            credit_ledger = ledger_map.get(ledger_name.strip().upper())

            if not (debit_ledger and credit_ledger):
                raise Exception(f"Ledger '{ledger_name}' not found in ledger map")

            # 4️⃣ Handle negative amount by swapping ledgers
            if is_negative:
                # Swap ledgers
                debit_ledger, credit_ledger = credit_ledger, debit_ledger
                # Keep amount positive for posting
                amount_to_post = amount_positive
            else:
                amount_to_post = amount_positive

            # 5️⃣ Post to cashbook / ledger
            post_double_entry(
                conn = conn,
                date=date_str,
                amount=amount_to_post,
                debit_ledger=debit_ledger,
                credit_ledger=credit_ledger,
                source_table="contributions",
                source_id=trans_no,
                description=description,
                folio_no=folio_no,
                mode=mode or account_ui,
                bank_name=bank_name,
                member_no=sno
            )

        
        return True

    except Exception as e:
        
        raise Exception(f"Contribution save failed: {e}")

    


def save_loan_repayment(
    conn, trans_no, repayment_id, date_str, sno, account, folio_no,
    loan_no, amount, cursor=None, bank_name=None, loan_interest=None,
    debit_ledger_id=None, description=None, category=None, 
    posted_by=None, ledger_map=None
):
    """
    Reducing balance repayment logic:
    - Interest = Remaining Principal × Monthly Rate
    - Interest must be cleared first
    - Remaining payment reduces principal
    - Excess goes to contribution
    """

    if conn is None and cursor is None:
        raise ValueError("Database connection (conn) was not provided")

    try:
       
        with conn.cursor() as cursor:
            if ledger_map is None:
                cursor.execute("SELECT ledger_name, ledger_id FROM ledgers")
                ledger_map = {
                    r["ledger_name"].strip().upper(): r["ledger_id"]
                    for r in cursor.fetchall()
                }
            # ===============================
            # 1️⃣ FETCH LOAN MASTER
            # ===============================
            cursor.execute("""
                SELECT Loan_Amt, Int_rate, Total_Payable, instalment_avg
                FROM member_loans
                WHERE Loan_no = %s
            """, (loan_no,))
            loan_row = cursor.fetchone()

            if not loan_row:
                raise ValueError("Loan not found.")

            loan_amt = Decimal(str(loan_row["Loan_Amt"]))
            int_rate = Decimal(str(loan_row["Int_rate"]))
            total_payable = Decimal(str(loan_row["Total_Payable"] or 0))
            instalment_avg = Decimal(str(loan_row["instalment_avg"] or 0))

            #-------------------------------------------------------------------------------
            # ===============================
            # 2️⃣ GET PREVIOUS REPAYMENT COUNT
            # ===============================
            cursor.execute("""
                SELECT COUNT(*) AS total_payments, IFNULL(SUM(principal), 0) AS actual_repaid
                FROM loan_repayment 
                WHERE Loan_no = %s
            """, (loan_no,))
            stats = cursor.fetchone()

            # If 0 payments made, index is 0. If 1 payment made, index is 1.
            payment_index = int(stats["total_payments"])
            actual_principal_repaid = Decimal(str(stats["actual_repaid"]))

            # The ACTUAL debt remaining for the ledger
            remaining_before = (loan_amt - actual_principal_repaid).quantize(Decimal("0.01"))

            # ===============================
            # 3️⃣ SCHEDULED INTEREST CALCULATION
            # ===============================
            interest_base = loan_amt - (instalment_avg * Decimal(payment_index))

            # Floor the base at 0 so you don't get negative interest
            if interest_base < 0:
                interest_base = Decimal("0.00")

            monthly_rate = (int_rate / Decimal("100")).quantize(Decimal("0.0000001"))
            interest_due = (interest_base * monthly_rate).quantize(Decimal("0.01"), ROUND_HALF_UP)

            #--------------------------------------------------------------------------------

            # ===============================
            # 4 GET PRINCIPAL ALREADY PAID
            # ===============================
            cursor.execute("""
                SELECT IFNULL(SUM(principal), 0) AS total_principal_repaid
                FROM loan_repayment
                WHERE Loan_no = %s
            """, (loan_no,))
            principal_repaid = Decimal(str(cursor.fetchone()["total_principal_repaid"]))

            remaining_before = (loan_amt - principal_repaid).quantize(Decimal("0.01"), ROUND_HALF_UP)

            payment = Decimal(str(amount)).quantize( Decimal("0.01"), ROUND_HALF_UP)

            if payment <= Decimal("0.00"):
                raise ValueError("Payment must be greater than zero.")

            if remaining_before <= Decimal("0.00"):
                raise ValueError("Loan already fully repaid.")
            #------------------------------------------------------------------------------
            # Ensure payment clears the scheduled interest
            if payment < interest_due:
                 raise ValueError(f"Payment ({payment}) is less than interest due ({interest_due}).")

            interest_applied = interest_due

            

            # ===============================
            # 6 PRINCIPAL REDUCTION
            # ===============================
            principal_applied = (payment - interest_applied).quantize(
                Decimal("0.01"), ROUND_HALF_UP
            )

            # Cap to remaining principal
            principal_applied = min(principal_applied, remaining_before)

            remaining_after = (remaining_before - principal_applied).quantize(
                Decimal("0.01"), ROUND_HALF_UP
            )

            # ===============================
            # 7 EXCESS → CONTRIBUTION
            # ===============================
            contribution_amount = (
                payment - interest_applied - principal_applied
            ).quantize(Decimal("0.01"), ROUND_HALF_UP)

            if contribution_amount < Decimal("0.00"):
                contribution_amount = Decimal("0.00")

            # ===============================
            # 8 SAVE REPAYMENT RECORD
            # ===============================
            category_to_save = category or "Loan Repay"
            final_descr = description or f"Loan-Repay({loan_no})"

            cursor.execute("""
                INSERT INTO loan_repayment
                    (repayment_id, category, Description, Loan_no,
                     repayment_date, SNo, payment_amount,
                     principal, loan_interest,
                     remaining_balance, account, Bank, folio_no,posted_by)
                VALUES (%s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                repayment_id, category_to_save, final_descr,
                loan_no, date_str, sno,
                float(principal_applied + interest_applied),
                float(principal_applied),
                float(interest_applied),
                float(remaining_after),
                account, bank_name, folio_no, posted_by
            ))

            # ===============================
            # 9 DETERMINE DEBIT LEDGER
            # ===============================
            if debit_ledger_id:
                debit_ledger = debit_ledger_id
                mode = account
                bank_for_post = bank_name
            else:
                if account == "Cash":
                    debit_ledger = ledger_map.get("PETTY CASH")
                    bank_for_post = None
                elif account == "Bank":
                    if not bank_name:
                        raise ValueError("bank_name is required for Bank account")
                    debit_ledger = ledger_map.get(bank_name.strip().upper())
                    bank_for_post = bank_name

                    if not debit_ledger:
                        raise ValueError(f"Bank ledger '{bank_name}' not found")

                elif account == "Suspense":
                    debit_ledger = ledger_map.get("Suspense")
                    bank_for_post = None
                else:
                    raise ValueError("Invalid account type.")
                mode = account
            

            # ===============================
            # 10 POST PRINCIPAL
            # ===============================
            if principal_applied > Decimal("0.00"):
                credit_ledger = ledger_map.get("LOANS RECEIVABLE")
                if not credit_ledger:
                    raise ValueError("LOANS RECEIVABLE ledger not found")

                post_double_entry(
                    conn = conn,
                    date=date_str,
                    amount=float(principal_applied),
                    debit_ledger=debit_ledger,
                    credit_ledger=credit_ledger,
                    source_table="loan_repayment",
                    source_id=repayment_id,
                    description=f"Loan-Repay({loan_no})",
                    folio_no=folio_no,
                    mode=mode,
                    bank_name=bank_for_post,
                    member_no=sno,
                    remarks="principal"
                )

            # ===============================
            # 11 POST INTEREST
            # ===============================
            if interest_applied > Decimal("0.00"):
                credit_ledger = ledger_map.get("INTEREST INCOME")
                if not credit_ledger:
                    raise ValueError("INTEREST INCOME ledger not found")

                post_double_entry(
                    conn = conn,
                    date=date_str,
                    amount=float(interest_applied),
                    debit_ledger=debit_ledger,
                    credit_ledger=credit_ledger,
                    source_table="loan_repayment",
                    source_id=repayment_id,
                    description=f"Interest({loan_no})",
                    folio_no=folio_no,
                    mode=mode,
                    bank_name=bank_for_post,
                    member_no=sno,
                    remarks="interest"
                )

            # ===============================
            # 12 EXCESS → CONTRIBUTION
            # ===============================
            if contribution_amount > Decimal("0.00"):
                save_contribution_and_cashbook(
                    conn=conn,
                    trans_no=generate_tr_no(conn),
                    date_str=date_str,
                    sno=sno,
                    account_ui=account,
                    folio_no=folio_no,
                    amount=float(contribution_amount),
                    description=f"Contribution (excess from loan {loan_no})",
                    bank_name=bank_for_post,
                    mode=mode,
                    ledger_name="Contribution",
                    category="Contribution",
                    posted_by=posted_by
                )
            
            
           

            # ===============================
            # UPDATE STATUS
            # ===============================
            update_guarantors_and_loan_status(
               cursor, loan_no, principal_applied, total_payable
            )
            #DDDD ===============================
            # CHECK TOTAL PAID (Hybrid control)
            # ===============================
            cursor.execute("""
                SELECT IFNULL(SUM(payment_amount), 0) AS total_paid
                FROM loan_repayment
                WHERE Loan_no = %s
            """, (loan_no,))
            total_paid = Decimal(str(cursor.fetchone()["total_paid"])).quantize(
                Decimal("0.01"), ROUND_HALF_UP
            )

            # ===============================
            # HYBRID LOAN CLOSING LOGIC
            # ===============================
            if total_paid >= total_payable:
                # Close loan only when contracted amount is fully paid
                cursor.execute("""
                    UPDATE member_loans
                    SET Status = 'Closed'
                    WHERE Loan_no = %s
                """, (loan_no,))
            else:
                cursor.execute("""
                    UPDATE member_loans
                    SET Status = 'Active'
                    WHERE Loan_no = %s
                """, (loan_no,))

        return True

    except Exception as e:
        
        raise Exception(f"Loan Repay save failed: {e}")



'''def save_loan_repayment(
    conn,trans_no, repayment_id, date_str, sno, account, folio_no,
    loan_no, amount,  cursor=None, bank_name=None, loan_interest=None,
    debit_ledger_id=None, description=None, category=None, 
    posted_by=None, ledger_map=None
):
    """
    Reducing balance repayment logic.
    Accepts an existing cursor instance to prevent connection lifecycle exhaustion.
    """
    # Basic validation to catch incorrect positional calls early
    if conn is None and cursor is None:
        raise ValueError("Database connection or cursor was not provided")

    # If a cursor is supplied, ensure it looks like a DB cursor
    if cursor is not None and not hasattr(cursor, 'execute'):
        raise TypeError(f"Invalid cursor provided: expected DB cursor, got {type(cursor)}")

    try:
        # 🔹 Reuse the parent cursor if provided, otherwise spin up a temporary context
        if cursor is not None:
            return _execute_repayment_logic(
                cursor, conn, trans_no, repayment_id, date_str, sno, account, folio_no,
                loan_no, amount, bank_name, debit_ledger_id, description, category, posted_by, ledger_map
            )
        else:
            with conn.cursor() as fresh_cursor:
                return _execute_repayment_logic(
                    fresh_cursor, conn, trans_no, repayment_id, date_str, sno, account, folio_no,
                    loan_no, amount, bank_name, debit_ledger_id, description, category, posted_by, ledger_map
                )
    except Exception as e:
        raise Exception(f"Loan Repay save failed: {e}")

def _execute_repayment_logic(
    cursor, conn, trans_no, repayment_id, date_str, sno, account, folio_no,
    loan_no, amount, bank_name, debit_ledger_id, description, category, posted_by, ledger_map
):
    if ledger_map is None:
        cursor.execute("SELECT ledger_name, ledger_id FROM ledgers")
        ledger_map = {r["ledger_name"].strip().upper(): r["ledger_id"] for r in cursor.fetchall()}

    # ===============================
    # 1️⃣ FETCH LOAN MASTER
    # ===============================
    cursor.execute("""
        SELECT Loan_Amt, Int_rate, Total_Payable, instalment_avg
        FROM member_loans
        WHERE Loan_no = %s
    """, (loan_no,))
    loan_row = cursor.fetchone()

    if not loan_row:
        raise ValueError("Loan not found.")

    loan_amt = Decimal(str(loan_row["Loan_Amt"]))
    int_rate = Decimal(str(loan_row["Int_rate"]))
    total_payable = Decimal(str(loan_row["Total_Payable"] or 0))
    instalment_avg = Decimal(str(loan_row["instalment_avg"] or 0))

    # ===============================
    # 2️⃣ GET PREVIOUS REPAYMENT COUNT
    # ===============================
    cursor.execute("""
        SELECT COUNT(*) AS total_payments, IFNULL(SUM(principal), 0) AS actual_repaid
        FROM loan_repayment 
        WHERE Loan_no = %s
    """, (loan_no,))
    stats = cursor.fetchone()

    payment_index = int(stats["total_payments"])
    actual_principal_repaid = Decimal(str(stats["actual_repaid"]))
    remaining_before = (loan_amt - actual_principal_repaid).quantize(Decimal("0.01"))

    # ===============================
    # 3️⃣ SCHEDULED INTEREST CALCULATION
    # ===============================
    interest_base = loan_amt - (instalment_avg * Decimal(payment_index))
    if interest_base < 0:
        interest_base = Decimal("0.00")

    monthly_rate = (int_rate / Decimal("100")).quantize(Decimal("0.0000001"))
    interest_due = (interest_base * monthly_rate).quantize(Decimal("0.01"), ROUND_HALF_UP)

    # ===============================
    # 4️⃣ GET PRINCIPAL ALREADY PAID
    # ===============================
    cursor.execute("""
        SELECT IFNULL(SUM(principal), 0) AS total_principal_repaid
        FROM loan_repayment
        WHERE Loan_no = %s
    """, (loan_no,))
    principal_repaid = Decimal(str(cursor.fetchone()["total_principal_repaid"]))
    remaining_before = (loan_amt - principal_repaid).quantize(Decimal("0.01"), ROUND_HALF_UP)

    payment = Decimal(str(amount)).quantize(Decimal("0.01"), ROUND_HALF_UP)

    if payment <= Decimal("0.00"):
        raise ValueError("Payment must be greater than zero.")
    if remaining_before <= Decimal("0.00"):
        raise ValueError("Loan already fully repaid.")
    if payment < interest_due:
         raise ValueError(f"Payment ({payment}) is less than interest due ({interest_due}).")

    interest_applied = interest_due
    principal_applied = (payment - interest_applied).quantize(Decimal("0.01"), ROUND_HALF_UP)
    principal_applied = min(principal_applied, remaining_before)
    remaining_after = (remaining_before - principal_applied).quantize(Decimal("0.01"), ROUND_HALF_UP)

    contribution_amount = (payment - interest_applied - principal_applied).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if contribution_amount < Decimal("0.00"):
        contribution_amount = Decimal("0.00")

    # ===============================
    # 8️⃣ SAVE REPAYMENT RECORD
    # ===============================
    category_to_save = category or "Loan Repay"
    final_descr = description or f"Loan-Repay({loan_no})"

    cursor.execute("""
        INSERT INTO loan_repayment
            (repayment_id, category, Description, Loan_no,
             repayment_date, SNo, payment_amount,
             principal, loan_interest,
             remaining_balance, account, Bank, folio_no, posted_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """, (
        repayment_id, category_to_save, final_descr,
        loan_no, date_str, sno,
        float(principal_applied + interest_applied),
        float(principal_applied),
        float(interest_applied),
        float(remaining_after),
        account, bank_name, folio_no, posted_by
    ))

    # ===============================
    # 9️⃣ DETERMINE DEBIT LEDGER
    # ===============================
    if debit_ledger_id:
        debit_ledger = debit_ledger_id
        mode = account
        bank_for_post = bank_name
    else:
        if account == "Cash":
            debit_ledger = ledger_map.get("PETTY CASH")
            bank_for_post = None
        elif account == "Bank":
            if not bank_name:
                raise ValueError("bank_name is required for Bank account")
            debit_ledger = ledger_map.get(bank_name.strip().upper())
            bank_for_post = bank_name
            if not debit_ledger:
                raise ValueError(f"Bank ledger '{bank_name}' not found")
        elif account == "Suspense":
            debit_ledger = ledger_map.get("Suspense")
            bank_for_post = None
        else:
            raise ValueError("Invalid account type.")
        mode = account

    # ===============================
    # 🔟 POST PRINCIPAL & INTEREST
    # ===============================
    if principal_applied > Decimal("0.00"):
        credit_ledger = ledger_map.get("LOANS RECEIVABLE")
        if not credit_ledger:
            raise ValueError("LOANS RECEIVABLE ledger not found")

        post_double_entry(
            conn=conn, date=date_str, amount=float(principal_applied),
            debit_ledger=debit_ledger, credit_ledger=credit_ledger,
            source_table="loan_repayment", source_id=repayment_id,
            description=f"Loan-Repay({loan_no})", folio_no=folio_no,
            mode=mode, bank_name=bank_for_post, member_no=sno, remarks="principal"
        )

    if interest_applied > Decimal("0.00"):
        credit_ledger = ledger_map.get("INTEREST INCOME")
        if not credit_ledger:
            raise ValueError("INTEREST INCOME ledger not found")

        post_double_entry(
            conn=conn, date=date_str, amount=float(interest_applied),
            debit_ledger=debit_ledger, credit_ledger=credit_ledger,
            source_table="loan_repayment", source_id=repayment_id,
            description=f"Interest({loan_no})", folio_no=folio_no,
            mode=mode, bank_name=bank_for_post, member_no=sno, remarks="interest"
        )

    if contribution_amount > Decimal("0.00"):
        save_contribution_and_cashbook(
            conn=conn,
            trans_no=generate_tr_no(conn), date_str=date_str, sno=sno,
            account_ui=account, folio_no=folio_no, amount=float(contribution_amount),
            description=f"Contribution (excess from loan {loan_no})",
            bank_name=bank_for_post, mode=mode, ledger_name="Contribution",
            category="Contribution",  posted_by=posted_by
        )
    
    update_guarantors_and_loan_status(cursor, loan_no, principal_applied, total_payable)

    cursor.execute("""
        SELECT IFNULL(SUM(payment_amount), 0) AS total_paid
        FROM loan_repayment WHERE Loan_no = %s
    """, (loan_no,))
    total_paid = Decimal(str(cursor.fetchone()["total_paid"])).quantize(Decimal("0.01"), ROUND_HALF_UP)

    status = 'Closed' if total_paid >= total_payable else 'Active'
    cursor.execute("UPDATE member_loans SET Status = %s WHERE Loan_no = %s", (status, loan_no))

    return True
'''

def save_selected_postings(parent, table, date_edit):
    """
    Optimized bulk save for postings.
    Minimizes DB calls and heavy logic inside loop.
    """

    # Ensure a SACCO database is selected before attempting DB operations
    try:
        current_db = get_current_database()
    except Exception:
        current_db = None

    if not current_db:
        QMessageBox.warning(parent, "No Database Selected", "Please select a SACCO database before saving postings.")
        return

    posted_by = getattr(parent, "current_user", None)
    posted_by = posted_by.get("username") if posted_by else None

    selected_ledger = getattr(parent, "debit_account_combo", None)
    selected_ledger = selected_ledger.currentText().strip() if selected_ledger else ""

    use_company_mode = selected_ledger in ("", "Use Company (Auto)", "Use Company", "Select Ledger")

    tx_date = date_edit.date().toPyDate()
    month_name = tx_date.strftime('%B %Y')
    month, year = tx_date.month, tx_date.year

    conn = get_connection()
    # Diagnostic: ensure connection is valid
    print("CONN:", conn, "type:", type(conn))
    if conn is None:
        raise Exception("Database connection is None. Ensure a SACCO database is selected before posting.")
    try:
        with conn.cursor() as c:

            # ----------------------------------
            # 🔹 PRELOAD EVERYTHING ONCE
            # ----------------------------------
            c.execute("SELECT sno, company_name FROM memberinfo")
            companies = {r["sno"]: r["company_name"] for r in c.fetchall()}

            c.execute("SELECT ledger_name, ledger_id, category FROM ledgers")
            ledger_map = {}
            ledger_category_map = {}

            for r in c.fetchall():
                key = r["ledger_name"].strip().upper()
                ledger_map[key] = r["ledger_id"]
                ledger_category_map[r["ledger_id"]] = r["category"]

            selected_ledger_key = selected_ledger.strip().upper()
            selected_ledger_id = ledger_map.get(selected_ledger_key)
            ledger_category = ledger_category_map.get(selected_ledger_id)

            # ----------------------------------
            # 🔹 DUPLICATE CHECK
            # ----------------------------------
            c.execute("""
                SELECT COUNT(*) AS cnt
                FROM contributions
                WHERE folio_no = 'MONTHLY'
                  AND MONTH(trans_date) = %s
                  AND YEAR(trans_date) = %s
            """, (month, year))

            if c.fetchone()["cnt"] > 0:
                QMessageBox.warning(
                    parent,
                    "Duplicate Posting",
                    f"Monthly posting for {month_name} already exists."
                )
                return

        # ----------------------------------
        # 🔹 CONFIRMATION
        # ----------------------------------
        reply = QMessageBox.question(
            parent,
            "Confirm Save",
            f"Save postings for {month_name}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.No:
            return

        conn.begin()

        with conn.cursor() as c:

            # ----------------------------------
            # 🔹 TRANSACTION COUNTERS
            # ----------------------------------
            c.execute("SELECT MAX(trans_no) AS max_no FROM contributions")
            row = c.fetchone()
            next_tr = int(re.sub(r'\D', '', row["max_no"])) + 1 if row and row["max_no"] else 1

            c.execute("SELECT MAX(repayment_id) AS max_no FROM loan_repayment")
            row = c.fetchone()
            next_rep = int(re.sub(r'\D', '', row["max_no"])) + 1 if row and row["max_no"] else 1

            inserted = 0

            CONTRIB_TYPES = {"CONTRIBUTION", "ENTRY FEE", "SHARE CAPITAL"}

            # ----------------------------------
            # 🔹 MAIN LOOP (LEAN)
            # ----------------------------------
            for r in range(table.rowCount()):

                chk = table.cellWidget(r, 0)
                if not chk or not chk.isChecked():
                    continue

                sno_item = table.item(r, 1)
                amount_item = table.item(r, 3)
                desc_item = table.item(r, 4)
                loan_item = table.item(r, 5)

                if not sno_item or not amount_item or not desc_item:
                    continue

                sno = sno_item.text().strip()
                desc = desc_item.text().strip().upper()

                try:
                    amount = Decimal(amount_item.text().replace(",", "").strip())
                except:
                    QMessageBox.warning(parent, "Invalid Amount", f"Row {r+1} invalid amount")
                    continue

                loan_no = loan_item.text().strip() if loan_item else None

                # ----------------------------------
                # 🔹 LEDGER RESOLUTION (FAST)
                # ----------------------------------
                if use_company_mode:
                    company_name = companies.get(sno)

                    if not company_name:
                        raise Exception(f"Member {sno} has no company assigned.")

                    account_ui = company_name
                    debit_ledger_id = ledger_map.get(company_name.strip().upper())
                    mode, bank_name, folio_no = None, None, "MONTHLY"

                else:
                    account_ui = selected_ledger
                    debit_ledger_id = selected_ledger_id

                    if ledger_category == "Bank":
                        mode = "Bank"
                        bank_name = selected_ledger
                        folio_no = "BANK DEPOSIT"

                    elif selected_ledger_key == "PETTY CASH":
                        mode = "Cash"
                        bank_name = None
                        folio_no = "CASH"

                    elif selected_ledger_key == "SUSPENSE":
                        mode = "Suspense"
                        bank_name = None
                        folio_no = "SUSPENSE"

                    else:
                        mode, bank_name, folio_no = None, None, "MONTHLY"

                # ----------------------------------
                # 🔹 CONTRIBUTIONS
                # ----------------------------------
                if desc in CONTRIB_TYPES:

                    trans_no = f"TRB{next_tr:07d}"
                    next_tr += 1

                    save_contribution_and_cashbook(
                        conn=conn,
                        trans_no=trans_no,
                        date_str=tx_date.strftime("%Y-%m-%d"),
                        sno=sno,
                        account_ui=account_ui,
                        folio_no=folio_no,
                        amount=amount,
                        description=desc,
                        bank_name=bank_name,
                        mode=mode,
                        debit_ledger_id=debit_ledger_id,
                        category=desc,
                        ledger_name=desc,
                        posted_by=posted_by
                    )

                    inserted += 1

                    if desc == "ENTRY FEE":
                        mark_entry_fee_paid(sno, conn=conn)

                # ----------------------------------
                # 🔹 LOAN REPAYMENTS
                # ----------------------------------
                elif desc == "LOAN REPAY" and loan_no:

                    repayment_id = f"LRP-{next_rep:07d}"
                    next_rep += 1

                    try:
                        save_loan_repayment(
                            conn=conn,
                            trans_no=None,
                            repayment_id=repayment_id,
                            date_str=tx_date.strftime("%Y-%m-%d"),
                            sno=sno,
                            account=account_ui,
                            folio_no=folio_no,
                            loan_no=loan_no,
                            amount=float(amount),
                            bank_name=bank_name,
                            debit_ledger_id=debit_ledger_id,
                            category=desc,
                            cursor=c,  # pass existing cursor to reuse
                            ledger_map=ledger_map,  # pass preloaded ledger map
                            posted_by=posted_by
                        )
                    except Exception as e:
                        # Include context and traceback for debugging
                        tb = traceback.format_exc()
                        raise Exception(f"Loan save failed for loan {loan_no} at row {r+1}: {e}\nCONN={conn}\nTRACEBACK:\n{tb}")

                    inserted += 1
        conn.commit()

        QMessageBox.information(
            parent,
            "Success",
            f"{inserted} postings saved successfully."
        )

        parent.table.setRowCount(0)

    except Exception as e:
        conn.rollback()
        QMessageBox.critical(parent, "Error", f"Save failed: {e}")

    finally:
        conn.close()


def resource_path(relative_path):
    """Get absolute path to resource (works in dev and PyInstaller exe)"""
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")
        
    return os.path.join(base_path, relative_path)

class PostDialogWorker(QThread):
    finished = pyqtSignal(dict)

    def run(self):
        conn = get_connection()
        try:
            banks = load_banks()

            # ⚡ IMPORTANT: reduce payload if possible
            members = load_all_members(conn)  # consider LIMIT or minimal fields

            tr_no = generate_tr_no(conn)

            companies = load_company_ledgers(conn)

            self.finished.emit({
                "banks": banks,
                "members": members,
                "tr_no": tr_no,
                "companies": companies
            })
        finally:
            conn.close()
# ---------------------
# Posting Dialog UI
# ---------------------
class PostTransactionDialog(QDialog):
    def __init__(self, parent=None, conn=None, user=None):
        super().__init__(parent)

        if not conn:
            raise ValueError("Database connection is required")
        if not user:
            raise ValueError("Logged-in user is required")

        self.user = user
        self.conn = conn
        self.company_list = []
        self.bank_list = []
        self.setWindowTitle("🔄 Post Deposit")
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.setWindowModality(Qt.NonModal)

         
        # UI ONLY (NO DB CALLS HERE)
        self.setup_ui()

        # start async loading AFTER window shows
        QTimer.singleShot(100, self.load_data_async)

    
    # --------------------------
    # Setup UI layout
    # --------------------------
    def setup_ui(self):
        self.bank_list = [] 
        # Use a top-level vertical layout, embed a two-column grid for inputs
        main_layout = QVBoxLayout(self)

        # Container for the two-column input area
        form_container = QWidget()
        grid = QGridLayout(form_container)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)

        # --- Left column widgets (col 0) ---
        # Trans No
        self.trans_no_input = QLineEdit()
        self.trans_no_input.setReadOnly(True)
        grid.addWidget(QLabel("Trans No:"), 0, 0, Qt.AlignRight)
        grid.addWidget(self.trans_no_input, 0, 1)

        # Date
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        grid.addWidget(QLabel("Date:"), 1, 0, Qt.AlignRight)
        grid.addWidget(self.date_edit, 1, 1)

        # Member
        self.sno_combo = QComboBox()
        self.sno_combo.addItem("Loading Members...", None)
        self.sno_combo.setEnabled(False)
        self.sno_combo.currentIndexChanged.connect(self.on_member_selected)
        grid.addWidget(QLabel("Member:"), 2, 0, Qt.AlignRight)
        grid.addWidget(self.sno_combo, 2, 1)

        # Category
        self.category_combo = QComboBox()
        self.category_combo.addItem("Select Category", None)
        self.category_combo.addItems(["Contribution", "Loan Repay", "Entry Fee", "Share Capital"])
        self.category_combo.currentIndexChanged.connect(self.on_category_selected)
        grid.addWidget(QLabel("Category:"), 3, 0, Qt.AlignRight)
        grid.addWidget(self.category_combo, 3, 1)

        # Description
        self.descriptions = QLineEdit()
        self.descriptions.setPlaceholderText("Enter description")
        grid.addWidget(QLabel("Description:"), 4, 0, Qt.AlignRight)
        grid.addWidget(self.descriptions, 4, 1)

        # --- Right column widgets (col 2 / 3) ---
        # Loan No (only when Loan Repay)
        self.loan_combo = QComboBox()
        self.loan_combo.addItem("N/A", None)
        self.loan_combo.setEnabled(False)
        grid.addWidget(QLabel("Loan No:"), 0, 2, Qt.AlignRight)
        grid.addWidget(self.loan_combo, 0, 3)

        # Amount
        self.amount_input = QDoubleSpinBox()
        self.amount_input.setMaximum(10**9)
        self.amount_input.setMinimum(-10**9)
        self.amount_input.setDecimals(2)
        self.amount_input.setFixedSize(200, 35)
        self.amount_input.setGroupSeparatorShown(True)
        grid.addWidget(QLabel("Amount:"), 1, 2, Qt.AlignRight)
        grid.addWidget(self.amount_input, 1, 3)

        # Account type (Cash / Bank / EFT)
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Cash", "Bank", "Suspense", "Company"])
        self.type_combo.currentTextChanged.connect(self.on_type_changed)
        grid.addWidget(QLabel("Account:"), 2, 2, Qt.AlignRight)
        grid.addWidget(self.type_combo, 2, 3)

        # Bank name
        self.bank_combo = QComboBox()
        self.bank_combo.addItem("Loading banks...")
        self.bank_combo.setEnabled(False)
        grid.addWidget(QLabel("Bank Name:"), 3, 2, Qt.AlignRight)
        grid.addWidget(self.bank_combo, 3, 3)

        self.ledger_combo = QComboBox()
        self.ledger_combo.setEnabled(False)
        grid.addWidget(QLabel("Company:"), 4, 2, Qt.AlignRight)
        grid.addWidget(self.ledger_combo, 4, 3)

        # Folio
        self.folio_input = QLineEdit()
        self.folio_input.setPlaceholderText("Enter folio number")
        grid.addWidget(QLabel("Folio No:"), 5, 2, Qt.AlignRight)
        grid.addWidget(self.folio_input, 5, 3)

        # Stretch columns so left column gets more room
        grid.setColumnStretch(1, 3)
        grid.setColumnStretch(3, 2)

        # Add the composed grid to the main layout
        main_layout.addWidget(form_container)

        # Buttons row (aligned to right) — keep existing behavior
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setStyleSheet("background-color: #ff4500; color: white;")
        self.clear_btn.setFixedSize(130, 30)
        self.clear_btn.clicked.connect(self.clear_form)
        self.post_btn = QPushButton("💾 Save")
        self.post_btn.setFixedSize(130, 30)
        self.post_btn.setStyleSheet("background-color: #28a745; color: white;")
        self.post_btn.clicked.connect(self.handle_post)
        btn_layout.addWidget(self.clear_btn)
        btn_layout.addWidget(self.post_btn)
        main_layout.addLayout(btn_layout)

        # Keep button sizing consistent downstream
        btn_size = QSize(200, 30)
        self.trans_no_input.setFixedSize(btn_size)
        self.date_edit.setFixedSize(btn_size)
        self.sno_combo.setFixedSize(btn_size)
        self.category_combo.setFixedSize(btn_size)
        self.descriptions.setFixedSize(btn_size)
        self.loan_combo.setFixedSize(btn_size)
        self.type_combo.setFixedSize(btn_size)
        self.bank_combo.setFixedSize(btn_size)
        self.folio_input.setFixedSize(btn_size)

        # Save main_layout into the dialog (so rest of code that depends on layout stays valid)
        self.setLayout(main_layout)

    
    def load_data_async(self):
        if hasattr(self, "worker") and self.worker.isRunning():
            return
        self.worker = PostDialogWorker()
        self.worker.finished.connect(self.apply_loaded_data)
        self.worker.start()

    def apply_loaded_data(self, data):
        if not self.isVisible():
            return  

        # ---------------- COMPANIES ----------------
        self.company_list = data.get("companies") or []

        self.ledger_combo.clear()
        self.ledger_combo.addItem("Select Company")
        self.ledger_combo.addItems(self.company_list)

        # ---------------- BANKS ----------------
        self.bank_list = data.get("banks") or []

        self.bank_combo.clear()
        self.bank_combo.addItem("Select Bank")
        self.bank_combo.addItems(self.bank_list)

        # ---------------- MEMBERS ----------------
        self.sno_combo.blockSignals(True)
        self.sno_combo.clear()
        self.sno_combo.addItem("Select Member", None)
        

        for sno, m in data["members"].items():
            name, company, payroll = m
            self.sno_combo.addItem(name, sno)

        self.sno_combo.blockSignals(False)
        self.sno_combo.setEnabled(True)
        self.trans_no_input.setText(data["tr_no"])

    def closeEvent(self, event):
        if hasattr(self, "worker") and self.worker.isRunning():
            self.worker.quit()
            self.worker.wait(2000)  # give it time to finish safely
        super().closeEvent(event)

    

    # --------------------------
    # On account type changed
    # --------------------------
    def on_type_changed(self, text):
        text = text.strip()

        # ---------------- BANK ----------------
        self.bank_combo.setEnabled(text == "Bank")

        # ---------------- COMPANY ----------------
        is_company = text == "Company"
        self.ledger_combo.setEnabled(is_company)

        if is_company:
            self.ledger_combo.clear()
            self.ledger_combo.addItem("Select Company")
            self.ledger_combo.addItems(self.company_list)

        # ---------------- CASH ----------------
        if text == "Cash":
            self.folio_input.setText("CASH")
            self.folio_input.setReadOnly(False)
        else:
            self.folio_input.clear()
            self.folio_input.setReadOnly(False)
    # --------------------------
    # Load members
    # --------------------------
    
    '''def load_members(self):
        """Populate member combo using shared get_members()."""
        try:
            rows = get_members(as_tuples=False)
        except Exception:
            rows = []

        self.sno_combo.blockSignals(True)
        self.sno_combo.clear()
        self.sno_combo.addItem("Select Member", None)
        for r in rows:

            display = f"{r['name']}"
            self.sno_combo.addItem(display, r.get("sno"))
        self.sno_combo.blockSignals(False)
        '''
    # --------------------------
    # Member selection logic
    # --------------------------
    def on_member_selected(self, idx):
        sno = self.sno_combo.currentData()
        self.loan_combo.clear()
        self.loan_combo.addItem("N/A", None)
        if sno and self.category_combo.currentText() == "📥 Loan Repay":
            self.load_member_loans(sno)


    
    
    def on_category_selected(self, idx):
        """Handle category selection and auto-fill related fields."""
        category = self.category_combo.currentText().strip()
        
        # Skip placeholder
        if not category or category == "Select Category":
            return

        # Set description
        self.descriptions.setText(category)

        # Enable loan combo only for Loan Repay
        is_loan = category.lower() == "loan repay"
        self.loan_combo.setEnabled(is_loan)
        self.loan_combo.clear()

        if is_loan:
            # Load member loans if a member is selected
            sno = self.sno_combo.currentData()
            if sno:
                self.load_member_loans(sno)  # populate loan_combo

            # Set default amount when loan is selected
            # First disconnect previous connections to avoid duplicates
            try:
                self.loan_combo.currentIndexChanged.disconnect(self._set_default_loan_amount)
            except TypeError:
                pass
            self.loan_combo.currentIndexChanged.connect(self._set_default_loan_amount)

            # Optionally set amount for first loan if available
            self._set_default_loan_amount(self.loan_combo.currentIndex())
        else:
            # Non-loan categories
            self.loan_combo.addItem("N/A", None)
            self.amount_input.setValue(0.00)

    

    def _set_default_loan_amount(self, index=None):
        """When a loan is selected, fetch and set the default amount to Monthly_pay."""
        loan_no = self.loan_combo.currentData()
        if not loan_no or loan_no in (None, "N/A"):
            return

        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT Monthly_pay FROM member_loans WHERE Loan_no = %s", (loan_no,))
                row = cursor.fetchone()
                if row and row["Monthly_pay"]:
                    self.amount_input.setValue(float(row["Monthly_pay"]))
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not fetch monthly pay:\n{e}")
        finally:
            conn.close()

    # --------------------------
    # Load loans (exclude interest)
    # --------------------------
    def load_member_loans(self, sno):
        """
        Load only active loans for a member, showing remaining principal balance
        (excluding interest).
        """
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT
                        Loan_no,
                        Loan_Amt,
                        Instalments,
                        Monthly_pay,
                        Total_Payable,
                        -- Remaining principal = Loan_Amt - sum(principal repaid so far)
                        (Loan_Amt - IFNULL((
                            SELECT SUM(principal)
                            FROM loan_repayment r
                            WHERE r.Loan_no = ml.Loan_no
                        ), 0)) AS Remaining_Principal
                    FROM member_loans ml
                    WHERE ml.SNo = %s
                    AND (ml.Status IS NULL OR ml.Status <> 'Repaid')
                """, (sno,))
                loans = cursor.fetchall()

            self.loan_combo.clear()
            self.loan_combo.addItem("Select Loan", None)

            for l in loans:
                remaining = float(l["Remaining_Principal"] or 0)
                if remaining <= 0:
                    continue  # skip fully paid loans

                label = f"{l['Loan_no']} — Balance: {remaining:,.2f}"
                self.loan_combo.addItem(label, l["Loan_no"])

        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load loans:\n{e}")
        finally:
            conn.close()


    # --------------------------
    # Clear form
    # --------------------------
    def clear_form(self, conn):
        # Generate new transaction number
        self.trans_no = generate_tr_no(conn)
        self.trans_no_input.setText(self.trans_no)

        self.date_edit.setDate(QDate.currentDate())
        self.sno_combo.setCurrentIndex(0)
        self.category_combo.setCurrentIndex(0)
        self.descriptions.clear()
        self.amount_input.setValue(0.00)
        self.loan_combo.clear()
        self.loan_combo.addItem("N/A", None)
        self.loan_combo.setEnabled(False)
        self.type_combo.setCurrentIndex(0)  # default to first item, e.g., "Cash"
        self.on_type_changed(self.type_combo.currentText())  # reapply enable/disable logic
        self.bank_combo.setCurrentIndex(0)
        self.bank_combo.setEnabled(False)  # will be re-enabled if type is "Bank"
        self.folio_input.clear()

    # --------------------------
    # Handle post button click
    # --------------------------
    

    def handle_post(self):
        trans_no = self.trans_no_input.text().strip()
        date_str = self.date_edit.date().toString("yyyy-MM-dd")
        sno = self.sno_combo.currentData()
        amount = float(self.amount_input.value())
        user_desc  = self.descriptions.text().strip()
        #account = self.type_combo.currentText().strip()

        account_type = self.type_combo.currentText().strip()
        posted_by = self.user["username"]

        if account_type == "Company":
            account = self.ledger_combo.currentText().strip()
        else:
            account = account_type

        folio_no = self.folio_input.text().strip().upper()
        bank_name = self.bank_combo.currentText().strip() if self.bank_combo.isEnabled() else None

        # ---------------------
        # Validation
        # ---------------------
        if not sno:
            QMessageBox.warning(self, "Validation", "Please select a member.")
            return
        # if amount <= 0:
        #     QMessageBox.warning(self, "Validation", "Amount must be positive.")
        #     return
        if account == "Bank" and (not bank_name or bank_name == "Select Bank"):
            QMessageBox.warning(self, "Validation", "Please select a valid bank.")
            return
        if account == "Cash" and not folio_no:
            QMessageBox.warning(self, "Validation", "Folio No must be 'CASH'.")
            return

        category = self.category_combo.currentText().strip()
        if not category or category == "Select Category":
            QMessageBox.warning(self, "Validation", "Please select a valid category.")
            return

        # ---------------------
        # Map category -> ledger
        # ---------------------
        CATEGORY_LEDGER_MAP = {
            "Contribution": "Contribution",
            "Entry Fee": "Entry Fee",
            "Share Capital": "Share Capital",
            "Loan Repay": "Loans Receivable",
        }

        ledger_name = CATEGORY_LEDGER_MAP.get(category)
        if not ledger_name:
            QMessageBox.critical(
                self,
                "Error",
                f"No ledger mapping defined for category '{category}'"
            )
            return

        # ---------------------
        # Determine debit ledger
        # ---------------------
        if account == "Cash":
            debit_ledger = get_ledger_id("PETTY CASH")
        elif account == "Bank":
            debit_ledger = get_ledger_id(bank_name)
        elif account == "Suspense":
            debit_ledger = get_ledger_id("Suspense")
        elif account_type == "Company":
            debit_ledger = get_ledger_id(account)
        else:  # EFT or other account types
            # Try to resolve account name directly as a ledger (useful if account UI holds a ledger name)
            debit_ledger = get_ledger_id(account) or get_ledger_id("EFT Account")

        # Check debit ledger exists
        if not debit_ledger:
            QMessageBox.critical(
                self,
                "Error",
                f"Debit ledger not found for account '{account}' / bank '{bank_name}'"
            )
            return

        # Check credit ledger exists
        credit_ledger = get_ledger_id(ledger_name)
        if not credit_ledger:
            QMessageBox.critical(
                self,
                "Error",
                f"Credit ledger '{ledger_name}' not found in the database."
            )
            return

        # ---------------------
        # Save transaction
        # ---------------------
        conn = db_connection_b2k.get_connection()
        try:
            if category in ("Contribution", "Entry Fee", "Share Capital"):
                save_contribution_and_cashbook(
                    conn=conn,
                    trans_no=trans_no,
                    date_str=date_str,
                    sno=sno,
                    account_ui=account,
                    folio_no=folio_no,
                    amount=amount,
                    description=user_desc,  # free-text for reference
                    bank_name=bank_name,
                    ledger_name=ledger_name,
                    debit_ledger_id=debit_ledger,
                    category=category,  
                    posted_by=posted_by
                )
                posted_desc = user_desc

                # If Entry Fee is fully paid, activate member
                if category == "Entry Fee":
                    mark_entry_fee_paid(sno, conn=conn)


                



            elif category == "Loan Repay":
                loan_no = self.loan_combo.currentData()
                if not loan_no:
                    QMessageBox.warning(self, "Validation", "Select a loan to repay.")
                    return
                final_desc = f"{user_desc} ({loan_no})"
                # Use keyword arguments to avoid positional mismatches (cursor is optional)
                save_loan_repayment(
                    conn=conn,
                    trans_no=trans_no,
                    repayment_id=generate_repayment_id(),
                    date_str=date_str,
                    sno=sno,
                    account=account,
                    folio_no=folio_no,
                    loan_no=loan_no,
                    amount=amount,
                    bank_name=bank_name,
                    description=final_desc,
                    category=category,
                    posted_by=posted_by
                )
                posted_desc = final_desc

            conn.commit()
            QMessageBox.information(self, "Success", f"{posted_desc} posted successfully.")
            self.clear_form(conn)

        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", f"Transaction failed:\n{e}")
        finally:
            conn.close()





def resolve_member_info(names, member_map, fallback_fn=None):
    companies = []
    payrolls = []

    for name in names:
        if name in member_map:
            company_name, payroll = member_map[name]
        else:
            company_name, payroll = fallback_fn(name) if fallback_fn else ("", "")

        companies.append(company_name)
        payrolls.append(payroll)

    return companies, payrolls




def get_company_payroll_for_member(name):
    """
    Returns (company_name, payroll_no) for the given member name.
    """
    conn = db_connection_b2k.get_connection()
    try:
        with conn.cursor() as c:
            c.execute("SELECT company_name, payroll FROM memberinfo WHERE name=%s", (name,))
            row = c.fetchone()
            if row:
                return row['company_name'], row['payroll']
            else:
                return "Unknown", ""
    finally:
        conn.close()

def export_summary(table, get_member_info, parent=None):
    """
    Export a company-wise deduction summary:
    - Still grouped by Company
    - Each member appears once
    - Amount = Contribution + all loan deductions
    """
    if table.rowCount() == 0:
        QMessageBox.warning(parent, "No Data", "There is no data to export.")
        return

    now = datetime.now()
    default_name = now.strftime("%b-%Y Deduction Summary.xlsx")
    path, _ = QFileDialog.getSaveFileName(
        parent, "Save File", default_name, "Excel Files (*.xlsx)"
    )
    if not path:
        return

    # ---- Collect table data ----
    data = []
    for r in range(table.rowCount()):
        row = []
        for c in range(table.columnCount()):
            item = table.item(r, c)
            row.append(item.text() if item else "")
        data.append(row)

    headers = [table.horizontalHeaderItem(c).text().strip()
               for c in range(table.columnCount())]
    df = pd.DataFrame(data, columns=headers)

    # Normalise column names
    df.rename(columns={"Sno": "SNo"}, inplace=True)

    # Convert Amount to numeric (ignore blanks/errors)
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").fillna(0)

    # ---- Add company & payroll info ----
    companies, payrolls = [], []
    for name in df["Name"]:
        company, payroll = get_member_info.get(name, ("", ""))
        companies.append(company)
        payrolls.append(payroll)
    df["Company"] = companies
    df["Payroll No"] = payrolls

    # ---- Aggregate: total deductions per member ----
    summary = (
        df.groupby(["SNo", "Payroll No", "Name","Company"], as_index=False)["Amount"]
        .sum()
    )

    # ---- Write to Excel ----
    wb = Workbook()
    ws = wb.active
    ws.title = "Deduction Summary"

    ws.cell(row=1, column=1, value="Deduction Summary")
    ws.cell(row=2, column=1, value=f"Date: {now.strftime('%d/%m/%Y')}")

    current_row = 4
    for company, group in summary.groupby("Company"):
        # Company header
        ws.cell(row=current_row, column=1, value=company)
        current_row += 1

        # Column headers
        col_headers = ["SNo", "Payroll No", "Name", "Total Amount"]
        for col_idx, h in enumerate(col_headers, start=1):
            ws.cell(row=current_row, column=col_idx, value=h)
        current_row += 1

        # Member totals
        for _, member in group.iterrows():
            ws.cell(row=current_row, column=1, value=member["SNo"])
            ws.cell(row=current_row, column=2, value=member["Payroll No"])
            ws.cell(row=current_row, column=3, value=member["Name"])
            
            ws.cell(row=current_row, column=4, value=float(member["Amount"]))
            current_row += 1

        current_row += 1  # blank line after each company block

    wb.save(path)
    QMessageBox.information(
        parent, "Exported", f"Summary exported successfully to:\n{path}"
    )


def export_detailed(table, get_member_info, parent=None):
    """Export summary grouped by company with payroll_no and headers for each company"""
    if table.rowCount() == 0:
        QMessageBox.warning(parent, "No Data", "There is no data to export.")
        return

    now = datetime.now()
    default_name = now.strftime("%b-%Y Deduction List.xlsx")
    path, _ = QFileDialog.getSaveFileName(parent, "Save File", default_name, "Excel Files (*.xlsx)")
    if not path:
        return

    # Collect table data excluding "Select" column
    data = []
    for r in range(table.rowCount()):
        row_data = [table.item(r, c).text() if table.item(r, c) else "" 
                    for c in range( table.columnCount())]  # skip checkbox
        data.append(row_data)

    headers = [table.horizontalHeaderItem(c).text().strip() for c in range( table.columnCount())]
    df = pd.DataFrame(data, columns=headers)
    # Rename to match export code
    df.rename(columns={'Sno': 'SNo'}, inplace=True)

    # Add Company and Payroll columns
    company_list = []
    payroll_list = []
    for name in df['Name']:
        company, payroll = get_member_info.get(name, ("", ""))
        company_list.append(company)
        payroll_list.append(payroll)
    df['Company'] = company_list
    df['Payroll No'] = payroll_list

    # Group by Company
    grouped = df.groupby('Company')

    # Create workbook and sheet
    wb = Workbook()
    ws = wb.active
    ws.title = "Deduction List "

    # Title and date
    ws.cell(row=1, column=1, value="Deduction List")
    ws.cell(row=2, column=1, value=f"Date: {now.strftime('%d/%m/%Y')}")

    current_row = 4
    for company, group in grouped:
        # Company header
        ws.cell(row=current_row, column=1, value=company)
        current_row += 1

        # Column headers
        col_headers = ['SNo', 'Payroll No', 'Name', 'Amount', 'Description', 'Loan No']
        for col_idx, h in enumerate(col_headers, start=1):
            ws.cell(row=current_row, column=col_idx, value=h)
        current_row += 1

        # Write each row of data
        for idx, row_data in group.iterrows():
            
            
            col = 1
            ws.cell(row=current_row, column=1, value=row_data['SNo'])
            ws.cell(row=current_row, column=2, value=row_data['Payroll No'])
            ws.cell(row=current_row, column=3, value=row_data['Name'])
            
            ws.cell(row=current_row, column=4, value=row_data['Amount'])
            ws.cell(row=current_row, column=5, value=row_data['Description'])
            ws.cell(row=current_row, column=6, value=row_data['Loan No'])
            current_row += 1

            # current_row += 1

        current_row += 1  # blank row between companies

        
    wb.save(path)
    QMessageBox.information(parent, "Exported", f"Deduction List exported successfully to:\n{path}")


def collect_summary_data(table, member_map=None, title=None):
    sacco = get_current_sacco()
    if not title:
        title = sacco.name

    # ----------------------------
    # LOAD MEMBER MAP IF NOT PROVIDED
    # ----------------------------
    if not member_map:
        conn = get_connection()
        member_map = load_all_members(conn)
        conn.close()

    data = []

    for r in range(table.rowCount()):
        chk = table.cellWidget(r, 0)
        if not chk or not chk.isChecked():
            continue

        data.append({
            "SNo": table.item(r, 1).text().strip(),
            "Name": table.item(r, 2).text().strip(),
            "Amount": table.item(r, 3).text()
        })

    if not data:
        return None, "No selected rows."

    df = pd.DataFrame(data)

    # clean amount
    df["Amount"] = (
        df["Amount"].astype(str)
        .str.replace(",", "", regex=False)
        .str.strip()
    )
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").fillna(0)

    df["SNo"] = df["SNo"].astype(str).str.strip()

    # ----------------------------
    # SAFE mapping
    # ----------------------------
    df["Company"] = df["SNo"].map(
        lambda x: member_map.get(x, (None, None, None))[1]
    ).fillna("UNKNOWN")

    df["Payroll No"] = df["SNo"].map(
        lambda x: member_map.get(x, (None, None, None))[2]
    ).fillna("")

    # ----------------------------
    # GROUPING
    # ----------------------------
    summary = (
        df.groupby(["Company", "SNo", "Payroll No", "Name"], as_index=False)["Amount"]
        .sum()
        .rename(columns={"Amount": "Total Amount"})
    )

    summary = summary.sort_values(["Company", "Name"])

    grouped_output = []
    grand_total = 0

    for company, group_df in summary.groupby("Company", sort=False):
        rows = group_df[["SNo", "Payroll No", "Name", "Total Amount"]].to_dict("records")
        company_total = group_df["Total Amount"].sum()
        grand_total += company_total

        grouped_output.append({
            "company": company,
            "rows": rows,
            "company_total": company_total
        })

    return {
        "title": title,
        "groups": grouped_output,
        "grand_total": grand_total
    }, None

def load_all_members(conn):
    member_map = {}
    with conn.cursor() as cursor:
        cursor.execute("""
            SELECT sno, name, company_name, payroll
            FROM memberinfo
        """)

        return {
            row["sno"]: (
                row["name"],
                row["company_name"],
                row["payroll"]
            )
            for row in cursor.fetchall()
        }

def collect_detailed_data(table, member_map=None, title=None):
    sacco = get_current_sacco()
    if not title:
        title = sacco.name

    # ----------------------------
    # AUTO LOAD MEMBER MAP (safe)
    # ----------------------------
    if not member_map:
        conn = get_connection()
        member_map = load_all_members(conn)
        conn.close()

    data = []

    # ----------------------------
    # Collect selected rows
    # ----------------------------
    for r in range(table.rowCount()):
        chk = table.cellWidget(r, 0)
        if not chk or not chk.isChecked():
            continue

        data.append({
            "SNo": table.item(r, 1).text().strip(),
            "Name": table.item(r, 2).text().strip(),
            "Amount": table.item(r, 3).text(),
            "Description": table.item(r, 4).text(),
            "Loan No": table.item(r, 5).text()
        })

    if not data:
        return None, "No selected rows."

    df = pd.DataFrame(data)

    # ----------------------------
    # Clean amount
    # ----------------------------
    df["Amount"] = (
        df["Amount"].astype(str)
        .str.replace(",", "", regex=False)
        .str.strip()
    )
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").fillna(0)

    df["SNo"] = df["SNo"].astype(str).str.strip()

    # ----------------------------
    # SAFE mapping using SNo
    # member_map = {SNo: (name, company, payroll)}
    # ----------------------------
    df["Company"] = df["SNo"].map(
        lambda x: member_map.get(x, (None, None, None))[1]
    ).fillna("UNKNOWN")

    df["Payroll No"] = df["SNo"].map(
        lambda x: member_map.get(x, (None, None, None))[2]
    ).fillna("")

    # ----------------------------
    # GROUP BY COMPANY
    # ----------------------------
    grouped_output = []
    grand_total = 0

    for company, group_df in df.groupby("Company", sort=False):
        rows = group_df[
            ["SNo", "Payroll No", "Name", "Amount", "Description", "Loan No"]
        ].to_dict("records")

        company_total = group_df["Amount"].sum()
        grand_total += company_total

        grouped_output.append({
            "company": company,
            "rows": rows,
            "company_total": company_total
        })

    return {
        "title": title,
        "groups": grouped_output,
        "grand_total": grand_total
    }, None


def get_member_info(member_name):
    """
    Returns (company_name, payroll) using shared member helpers.
    Looks up member by name via get_members() then fetches full record via get_member_by_sno().
    Always returns a tuple.
    """
    try:
        members = get_members(as_tuples=False)  # [{'sno','name'}, ...]
        sno = None
        # exact match first
        for m in members:
            if m.get("name") == member_name:
                sno = m.get("sno")
                break
        # fallback partial match
        if sno is None:
            for m in members:
                if m.get("name") and member_name.lower() in m.get("name").lower():
                    sno = m.get("sno")
                    break

        if sno:
            member = get_member_by_sno(sno)
            if member:
                return member.get("company_name", "") or "", member.get("payroll", "") or ""

    except Exception:
        pass

    # ---- Default if no member found ----
    return "Unknown Company", ""









class ViewMonthlyPostingWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("View Monthly Postings")
        self.resize(900, 800)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.setup_ui()

    def setup_ui(self):
        main_layout = QVBoxLayout()
        controls_layout = QHBoxLayout()

        # From Date
        controls_layout.addWidget(QLabel("From:"))
        self.from_date = QDateEdit()
        self.from_date.setDate(QDate.currentDate())
        self.from_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        self.from_date.setCalendarPopup(True)
        controls_layout.addWidget(self.from_date)

        # To Date
        controls_layout.addWidget(QLabel("To:"))
        self.to_date = QDateEdit()
        self.to_date.setDate(QDate.currentDate())
        self.to_date.setStyleSheet(DATEEDIT_CALENDAR_STYLE)
        self.to_date.setCalendarPopup(True)
        controls_layout.addWidget(self.to_date)

        # View Postings button
        controls_layout.addStretch()  
        self.view_btn = QPushButton("View Deposits")
        self.view_btn.setStyleSheet("background-color: #cd853f; color: white;")
        self.view_btn.setMinimumWidth(200)   # or 150
        self.view_btn.clicked.connect(self.load_postings)
        controls_layout.addWidget(self.view_btn)

        main_layout.addLayout(controls_layout)

        # Table to show postings
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["SNo", "Name", "Amount", "Description", "Loan No","Payroll No"]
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

        

        main_layout.addWidget(self.table)


        

        # Export buttons
        export_layout = QHBoxLayout()
        self.export_summary_btn = QPushButton("Export Summary")
        
        self.export_summary_btn.clicked.connect(lambda: export_summary(self.table, get_company_payroll_for_member, self))
        self.export_detailed_btn = QPushButton("Export Detailed")
        self.export_detailed_btn.clicked.connect(lambda: export_detailed(self.table, get_company_payroll_for_member, self))
        export_layout.addWidget(self.export_summary_btn)
        export_layout.addWidget(self.export_detailed_btn)
        main_layout.addLayout(export_layout)

        # container = QWidget()
        # container.setLayout(main_layout)
        self.setLayout(main_layout)
        # self.setCentralWidget(container)

   
    def load_postings(self):
        """Load contributions and Loan Repays between from/to dates into the table"""
        self.table.setRowCount(0)
        from_dt = self.from_date.date().toPyDate()
        to_dt = self.to_date.date().toPyDate()

        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                # Contributions
                c.execute("""
                    SELECT c.sno, m.name, c.amount, c.description, '' AS loan_no, m.payroll
                    FROM contributions c
                    LEFT JOIN memberinfo m ON m.sno = c.sno
                    WHERE c.trans_date BETWEEN %s AND %s
                """, (from_dt, to_dt))
                for r in c.fetchall():
                    row_idx = self.table.rowCount()
                    self.table.insertRow(row_idx)
                    self.table.setItem(row_idx, 0, QTableWidgetItem(str(r['sno'])))
                    self.table.setItem(row_idx, 1, QTableWidgetItem(r['name']))
                    self.table.setItem(row_idx, 2, QTableWidgetItem(f"{r['amount']:.2f}"))
                    self.table.setItem(row_idx, 3, QTableWidgetItem(r['description']))
                    self.table.setItem(row_idx, 4, QTableWidgetItem(r['loan_no']))
                    self.table.setItem(row_idx, 5, QTableWidgetItem(str(r.get('payroll',''))))

                # Loan Repays
                c.execute("""
                    SELECT l.SNo AS sno, COALESCE(m.name,'Non-Member') AS name,
                        l.payment_amount AS amount, 'Loan-Repay' AS description,
                        l.Loan_no, m.payroll
                    FROM loan_repayment l
                    LEFT JOIN memberinfo m ON m.sno = l.SNo
                    WHERE l.repayment_date BETWEEN %s AND %s
                """, (from_dt, to_dt))
                for r in c.fetchall():
                    row_idx = self.table.rowCount()
                    self.table.insertRow(row_idx)
                    self.table.setItem(row_idx, 0, QTableWidgetItem(str(r['sno'])))
                    self.table.setItem(row_idx, 1, QTableWidgetItem(r['name']))
                    self.table.setItem(row_idx, 2, QTableWidgetItem(f"{r['amount']:.2f}"))
                    self.table.setItem(row_idx, 3, QTableWidgetItem(r['description']))
                    self.table.setItem(row_idx, 4, QTableWidgetItem(str(r['Loan_no'])))
                    self.table.setItem(row_idx, 5, QTableWidgetItem(str(r.get('payroll',''))))
        finally:
            conn.close()






class AddLedgerWidget(QWidget):
    CODE_RANGES = {
        "Bank": (1, 30),
        "Income": (31, 60),
        "Other Asset": (61, 90),
        "Accounts Receivable": (91, 120),
        "Accounts Payable": (121, 150),
        "Expense": (151, 180),
        "Other": (181, 9999)
    }

    SUBCATEGORY_TO_MAIN = {
        "Bank": "Bank",
        "Cash": "Other Asset",
        "Member Loan": "Other Asset",
        "Accounts Receivable": "Accounts Receivable",
        "Investment": "Other Asset",
        "Inventory": "Other Asset",
        "Fixed Asset": "Other Asset",
        "Suspense": "Other",
        "Member Deposits": "Accounts Payable",
        "Accounts Payable": "Accounts Payable",
        "Member Equity": "Other",
        "Retained Earnings": "Other",
        "Interest Income": "Income",
        "Investment Income": "Income",
        "Fees": "Income",
        "Operating Expense": "Expense"
    }

    ledger_saved = pyqtSignal()  # Emits when add/edit succeeds

    

    def __init__(self, parent=None, ledger_id=None):
        super().__init__(parent)
        self.ledger_id = ledger_id  # None = Add; ID = Edit

        self.setWindowTitle("Edit Ledger" if ledger_id else "Add Ledger")
        self.setFixedSize(480, 380)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        main_layout = QVBoxLayout(self)
        form_layout = QFormLayout()
        main_layout.addLayout(form_layout)

        # --- Ledger Code ---
        self.code_edit = QLineEdit()
        self.code_edit.setPlaceholderText("Enter ledger code e.g. 1001")
        self.code_edit.setReadOnly(True)
        #self.type_combo.currentTextChanged.connect(self.generate_ledger_code)
        #self.category_combo.currentTextChanged.connect(self.generate_ledger_code)
        form_layout.addRow("Ledger Code:", self.code_edit)

        # --- Ledger Name ---
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Enter ledger name")
        form_layout.addRow("Ledger Name:", self.name_edit)

        # --- Type ---
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Asset", "Liability", "Income", "Expense", "Bank", "Equity", "Company", "Suspense"])
        form_layout.addRow("Ledger Type:", self.type_combo)

        # --- Category ---
        self.category_combo = QComboBox()
        form_layout.addRow("Category:", self.category_combo)

        # --- Now connect signals ---
        self.type_combo.currentTextChanged.connect(self.update_categories)
        self.type_combo.currentTextChanged.connect(self.generate_ledger_code)
        self.category_combo.currentTextChanged.connect(self.generate_ledger_code)

        # --- Load initial categories ---
        self.update_categories()

        # --- Description ---
        self.desc_edit = QTextEdit()
        self.desc_edit.setPlaceholderText("Optional description...")
        self.desc_edit.setFixedHeight(60)
        form_layout.addRow("Description:", self.desc_edit)

        # Buttons
        btns = QHBoxLayout()
        self.save_btn = QPushButton("💾 Save")
        self.save_btn.clicked.connect(self.save_ledger)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(lambda: close_parent_subwindow(self))
        btns.addWidget(self.save_btn)
        btns.addWidget(self.cancel_btn)
        main_layout.addLayout(btns)

        # If editing, load existing data
        if self.ledger_id:
            self.load_ledger_data()

    def load_ledger_data(self):
        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                c.execute("""
                    SELECT ledger_code, ledger_name, ledger_type, category, description
                    FROM ledgers WHERE ledger_id=%s
                """, (self.ledger_id,))
                row = c.fetchone()

                if row:
                    self.code_edit.setText(row["ledger_code"] or "")
                    self.name_edit.setText(row["ledger_name"])
                    self.type_combo.setCurrentText(row["ledger_type"])
                    self.update_categories()  # ensure categories loaded
                    self.category_combo.setCurrentText(row["category"] or "")
                    self.desc_edit.setText(row["description"] or "")

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to load ledger:\n{e}")
        finally:
            conn.close()
    
    def update_categories(self):
        """Populate category options based on selected ledger type."""
        ledger_type = self.type_combo.currentText()

        self.category_combo.clear()

        categories = {
            "Asset": [
                "Cash",  "Bank", "Member Loan", "Accounts Receivable",
                "Investment", "Inventory", "Fixed Asset","Suspense"
            ],
            "Liability": [
                "Member Deposits", "Accounts Payable"
            ],
            "Equity": [
                "Member Equity", "Retained Earnings"
            ],
            "Income": [
                "Interest Income",  "Investment Income",       "Fees"
            ],
            "Expense": [
                "Operating Expense"
            ],
            "Bank": [
                "Bank"
            ],
            "Company": [
                "Accounts Receivable"
            ],
            "Suspense Account": [
                "Suspense"
            ]
        }

        self.category_combo.addItems(categories.get(ledger_type, []))

    def generate_ledger_code(self):
        sub_category = self.category_combo.currentText()
        category = self.SUBCATEGORY_TO_MAIN.get(sub_category)

        if not category or category not in self.CODE_RANGES:
            return

        start, end = self.CODE_RANGES[category]

        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                c.execute("""
                    SELECT MAX(CAST(ledger_code AS UNSIGNED)) as max_code
                    FROM ledgers
                    WHERE CAST(ledger_code AS UNSIGNED) BETWEEN %s AND %s
                """, (start, end))

                row = c.fetchone()
                max_code = row["max_code"] if row else None

                if max_code:
                    new_code = int(max_code) + 1
                else:
                    new_code = start

                if new_code > end:
                    QMessageBox.warning(
                        self,
                        "Range Full",
                        f"No more ledger codes available for {sub_category}."
                    )
                    return

                self.code_edit.setText(str(new_code))

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed generating code:\n{e}")
        finally:
            conn.close()

    def save_ledger(self):
        code = self.code_edit.text().strip()
        name = self.name_edit.text().strip()
        ledger_type = self.type_combo.currentText()
        category = self.category_combo.currentText()
        description = self.desc_edit.toPlainText().strip()

        if not code or not name:
            QMessageBox.warning(self, "Missing", "Ledger code and name are required.")
            return

        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                if self.ledger_id:
                    # --- UPDATE ---
                    c.execute("""
                        UPDATE ledgers
                        SET ledger_code=%s, ledger_name=%s, ledger_type=%s, category=%s, description=%s
                        WHERE ledger_id=%s
                    """, (code, name, ledger_type, category, description, self.ledger_id))
                    msg = f"Ledger '{name}' updated."
                else:
                    # --- INSERT ---
                    c.execute("""
                        INSERT INTO ledgers (ledger_code, ledger_name, ledger_type, category, description)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (code, name, ledger_type, category, description))
                    msg = f"Ledger '{name}' added."

                # --- Special handling for Banks ---
                if category == "Bank":
                    c.execute("""
                        INSERT INTO banks (bank_code, bank_name)
                        VALUES (%s, %s)
                        ON DUPLICATE KEY UPDATE bank_name=%s
                    """, (code, name, name))

                # --- Sync with companies table if ledger type is Company ---
                if ledger_type == "Company":
                    c.execute("""
                        INSERT INTO companies (comp_code, comp_name)
                        VALUES (%s, %s)
                        ON DUPLICATE KEY UPDATE comp_name=%s
                    """, (code, name, name))

            conn.commit()
            QMessageBox.information(self, "Success", msg)
            self.ledger_saved.emit()
            close_parent_subwindow(self)

        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", f"Failed to save ledger:\n{e}")
        finally:
            conn.close()

   

def close_parent_subwindow(self):
    parent = self.parent()
    if parent and parent.metaObject().className() == "QMdiSubWindow":
        parent.close()
    else:
        self.close()



class LedgerManagerWidget(QWidget):
    """Main Ledger management window with table + add/edit support."""

    def __init__(self, parent=None, ledger_id = None):
        super().__init__(parent)

        self.ledger_id = ledger_id

        self.setWindowTitle("Ledger Management")
        self.setFixedSize(900, 500)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.layout = QVBoxLayout(self)


        # --- Buttons ---
        btn_layout = QHBoxLayout()

        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search ledger name...")
        self.search_input.textChanged.connect(self.load_ledgers)  # live search
        self.search_input.setClearButtonEnabled(True)
        self.search_btn = QPushButton("  🔍  ")   

        self.add_btn = QPushButton("➕ Add Ledger")
        self.add_btn.setStyleSheet("background-color: #7b68ee; color: white;")
        self.add_btn.clicked.connect(self.open_add_ledger)

        self.delete_btn = QPushButton("🗑 Delete")
        self.delete_btn.clicked.connect(self.delete_ledger)
        self.delete_btn.setEnabled(bool(self.ledger_id))  # only enabled when editing

        


        self.refresh_btn = QPushButton("🔄 Refresh")
        self.refresh_btn.clicked.connect(self.load_ledgers)

        btn_layout.addWidget(self.search_input)
        btn_layout.addWidget(self.search_btn)
        btn_layout.addWidget(self.add_btn)
        btn_layout.addWidget(self.delete_btn)
        btn_layout.addWidget(self.refresh_btn)

        # --- Table ---
        self.table = QTableWidget()
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.selected_ledger_id = None  # currently selected ledger
        self.table.itemSelectionChanged.connect(self.on_row_selected)
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(["ID", "Code", "Ledger Name", "Type", "Category", "Description"])
        self.table.setColumnHidden(0, True)  # hide ID

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;
                background-color: #f7f7f7;
                padding: 4px;
            }
        """)

        self.table.cellChanged.connect(self.on_cell_changed)
        

        

        
        self.layout.addLayout(btn_layout)
        self.layout.addWidget(self.table)

        self.load_ledgers()
        self._suppress_cell_signal = False  # avoid recursive triggers

    # -------------------------------------------------------------------------
    def load_ledgers(self):
        """Fetch ledgers (optionally filtered by name)."""
        conn = db_connection_b2k.get_connection()
        try:
            search_text = self.search_input.text().strip()

            with conn.cursor() as c:
                if search_text:
                    search_value = f"%{search_text}%"

                    c.execute("""
                        SELECT ledger_id, ledger_code, ledger_name, ledger_type, category, description
                        FROM ledgers
                        WHERE ledger_name LIKE %s OR ledger_code LIKE %s
                        ORDER BY ledger_code + 0
                    """, (search_value, search_value))
                else:
                    c.execute("""
                        SELECT ledger_id, ledger_code, ledger_name, ledger_type, category, description
                        FROM ledgers
                        ORDER BY ledger_code + 0
                    """)

                rows = c.fetchall()

            self._suppress_cell_signal = True
            self.table.setRowCount(len(rows))

            for r, row in enumerate(rows):
                self.table.setItem(r, 0, QTableWidgetItem(str(row["ledger_id"])))
                self.table.setItem(r, 1, QTableWidgetItem(str(row["ledger_code"])))
                self.table.setItem(r, 2, QTableWidgetItem(row["ledger_name"]))
                self.table.setItem(r, 3, QTableWidgetItem(row["ledger_type"]))
                self.table.setItem(r, 4, QTableWidgetItem(row["category"] or ""))
                self.table.setItem(r, 5, QTableWidgetItem(row["description"] or ""))

            self._suppress_cell_signal = False

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to load ledgers:\n{e}")
        finally:
            conn.close()
    
    def on_row_selected(self):
        selected_rows = self.table.selectionModel().selectedRows()
        if selected_rows:
            row_idx = selected_rows[0].row()  # get the first selected row
            # Ledger ID is in hidden column 0
            self.selected_ledger_id = int(self.table.item(row_idx, 0).text())  # convert to int
            self.delete_btn.setEnabled(True)
        else:
            self.selected_ledger_id = None
            self.delete_btn.setEnabled(False)

    # -------------------------------------------------------------------------
    def on_cell_changed(self, row, col):
        """Update ledger in DB when a cell is edited (except ledger_code, which is auto)."""
        if self._suppress_cell_signal or col == 1:
            return  # do not allow editing ledger code manually

        ledger_id = self.table.item(row, 0).text()
        code = self.table.item(row, 1).text().strip()
        name = self.table.item(row, 2).text().strip()
        ledger_type = self.table.item(row, 3).text().strip()
        category = self.table.item(row, 4).text().strip()
        desc = self.table.item(row, 5).text().strip()

        if not name:
            QMessageBox.warning(self, "Validation Error", "Ledger name cannot be empty.")
            return

        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                c.execute("""
                    UPDATE ledgers
                    SET ledger_name=%s, ledger_type=%s, category=%s, description=%s
                    WHERE ledger_id=%s
                """, (name, ledger_type, category, desc, ledger_id))
                conn.commit()
            QMessageBox.information(self, "Success", f"Ledger '{name}' updated.")
        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", f"Failed to update ledger:\n{e}")
        finally:
            conn.close()

    # -------------------------------------------------------------------------
    def open_add_ledger(self):
        """Open Add Ledger form with auto-generated ledger code based on type/category."""
        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        ledger_form = AddLedgerWidget(parent=main_window)
        ledger_form.auto_generate_code = True  # signal for auto code logic

        sub = QMdiSubWindow()
        sub.setWidget(ledger_form)
        sub.setWindowTitle("➕ Add Ledger")
        sub.setFixedSize(500, 430)

        if mdi_area:
            mdi_area.addSubWindow(sub)
        else:
            sub.setParent(None)
            sub.setWindowFlags(Qt.Window)

        sub.show()

    def delete_ledger(self):
        """Delete selected ledger and corresponding row in Bank or Company table."""
        if not self.selected_ledger_id:
            QMessageBox.warning(self, "Delete", "No ledger selected to delete.")
            return

        confirm = QMessageBox.question(
            self, "Confirm Delete",
            "Are you sure you want to delete this ledger? This will also remove related Bank/Company entries.",
            QMessageBox.Yes | QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return

        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                # Fetch category/type to know which table to delete from
                c.execute(
                    "SELECT ledger_type, category, ledger_code FROM ledgers WHERE ledger_id=%s",
                    (self.selected_ledger_id,)
                )
                row = c.fetchone()
                if not row:
                    QMessageBox.warning(self, "Delete", "Ledger not found.")
                    return

                ledger_type = row["ledger_type"]
                category = row["category"]
                code = row["ledger_code"]

                # Delete from ledgers
                c.execute("DELETE FROM ledgers WHERE ledger_id=%s", (self.selected_ledger_id,))

                # Delete from corresponding table
                if category == "Bank":
                    c.execute("DELETE FROM banks WHERE bank_code=%s", (code,))
                elif ledger_type == "Company":
                    c.execute("DELETE FROM companies WHERE comp_code=%s", (code,))

            conn.commit()
            QMessageBox.information(self, "Deleted", f"Ledger '{code}' deleted successfully.")
            self.load_ledgers()  # refresh table
            self.selected_ledger_id = None
            self.delete_btn.setEnabled(False)

        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", f"Failed to delete ledger:\n{e}")
        finally:
            conn.close()

class JournalDataWorker(QThread):
    finished = pyqtSignal(dict)

    def run(self):
        try:
            ledgers = load_ledgers()
            banks = load_banks()
            members = get_members(as_tuples=False)

            data = {
                "ledgers": ledgers,
                "banks": banks,
                "members": members
            }

            self.finished.emit(data)

        except Exception as e:
            self.finished.emit({
                "ledgers": [],
                "banks": [],
                "members": []
            })




class PostJournalWindow(QWidget):
    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.setWindowTitle("Post Journal Entries")
        self.resize(900, 800)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        # placeholders (IMPORTANT)
        self.current_user = current_user
        self.ledgers = []
        self.banks = []
        self.members = []

        self.setup_ui()
        QTimer.singleShot(0, self.load_data_async)
    


    def load_data_async(self):
        self.worker = JournalDataWorker()
        self.worker.finished.connect(self.on_data_loaded)
        self.worker.start()

    def on_data_loaded(self, data):
        self.ledgers = data["ledgers"]
        self.banks = data["banks"]
        self.members = data["members"]

        # NOW populate dropdowns safely
        self.refresh_ledgers_dropdowns()

        # refill existing rows
        for r in range(self.table.rowCount()):
            self.add_row_widgets(r)


    def load_members(self):
        """Return list of dicts {'name','sno'} using shared helper."""
        try:
            return get_members(as_tuples=False)
        except Exception:
            return []

    # ---------------------------
    # Setup UI
    # ---------------------------
    def setup_ui(self):
        layout = QVBoxLayout(self)

       # ---- Header ----
        title_layout = QHBoxLayout()
        title_layout.addStretch()  # Push content to center
        title_lbl = QLabel("<h2>Post Journal</h2>")
        title_lbl.setAlignment(Qt.AlignCenter)
        title_layout.addWidget(title_lbl)
        title_layout.addStretch()  # Push content to center
        layout.addLayout(title_layout)

        # Date layout
        date_layout = QHBoxLayout()
        date_layout.addWidget(QLabel("<b>Date:</b>"))  # Make label more visible
        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setFixedSize(150,32)
        date_layout.addWidget(self.date_edit)
        date_layout.addStretch()  # Optional: push date to the left or right as needed
        self.date_edit.setStyleSheet("""
            QDateEdit {
                border: 2px solid #007bff;
                border-radius: 6px;
                padding: 4px 8px;
                background-color: #ffffff;
                font-weight: bold;
            }

            QDateEdit:focus {
                border: 2px solid #28a745;
                background-color: #f0fff4;
            }

            QDateEdit::drop-down {
                width: 20px;
            }
            """)

        layout.addLayout(date_layout)

        # ---- Table ----
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner_widget = QWidget()
        inner_layout = QVBoxLayout(inner_widget)

        self.table = QTableWidget(10, 6)
        self.table.setHorizontalHeaderLabels([
            "Account", "Description", "Debit", "Credit", "Folio No", "Other Description"
        ])
        # self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
        """)



        # Attach custom delegate for numeric formatting
        self.numeric_delegate = NumericFormatDelegate()
        self.table.setItemDelegateForColumn(2, self.numeric_delegate)  # Debit
        self.table.setItemDelegateForColumn(3, self.numeric_delegate)  # Credit


        self.table.verticalHeader().setVisible(False)
        widths = [270, 220, 140, 140, 170, 370]
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)

        for r in range(self.table.rowCount()):
            self.add_row_widgets(r)

        self.table.itemChanged.connect(self.on_amount_changed)
        self.table.itemChanged.connect(self.recalculate_totals)
        self.table.cellChanged.connect(self.auto_add_row_if_needed)
        QTimer.singleShot(0, self.date_edit.setFocus)
        self.table.setFocus()
        self.table.scrollToBottom()

        inner_layout.addWidget(self.table)
        scroll.setWidget(inner_widget)
        layout.addWidget(scroll)

        # ---- Totals ----
        totals_layout = QHBoxLayout()
        totals_layout.addStretch()
        self.total_debit_label = QLabel("Total Debit: 0.00")
        self.total_credit_label = QLabel("Total Credit: 0.00")
        for lbl in (self.total_debit_label, self.total_credit_label):
            lbl.setStyleSheet("font-weight:bold;")
        totals_layout.addWidget(self.total_debit_label)
        totals_layout.addWidget(self.total_credit_label)
        layout.addLayout(totals_layout)

        # ---- Buttons ----
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        refresh_ledgers_btn = QPushButton("🔄 Refresh")
        refresh_ledgers_btn.setStyleSheet("background-color: #ffa500; color: white;")  # optional styling
        # refresh_ledgers_btn.setFixedSize(120, 35)
        refresh_ledgers_btn.clicked.connect(self.refresh_ledgers_dropdowns)

        self.add_row_btn = QPushButton("➕ Add Row")
        self.add_row_btn.setStyleSheet("background-color:#17a2b8; color:white;")
        self.add_row_btn.clicked.connect(self.add_row)

        self.save_btn = QPushButton("💾 Save")
        self.save_btn.setStyleSheet("background-color:#28a745; color:white;")
        self.save_btn.clicked.connect(self.save_journal_entries)

        self.clear_btn = QPushButton("🧹 Clear")
        self.clear_btn.setStyleSheet("background-color:#ffc107; color:black;")
        self.clear_btn.clicked.connect(self.clear_table)

        self.close_btn = QPushButton("✖️ Close")
        self.close_btn.setStyleSheet("background-color:#dc3545; color:white;")
        self.close_btn.clicked.connect(lambda: close_parent_subwindow(self))

        self.export_btn = QPushButton("📤 Export")
        self.export_btn.setStyleSheet("background-color:#007bff; color:white;")
        self.export_btn.clicked.connect(self.export_to_excel)

        
        btn_layout.addWidget(refresh_ledgers_btn)
        btn_layout.addWidget(self.add_row_btn)
        btn_layout.addWidget(self.save_btn)
        btn_layout.addWidget(self.clear_btn)
        btn_layout.addWidget(self.close_btn)
        btn_layout.addWidget(self.export_btn)

        layout.addLayout(btn_layout)
        QTimer.singleShot(0, self.date_edit.setFocus)
    # ---------------------------
    # Add widgets for each row
    # ---------------------------
    def add_row_widgets(self, row):
        acc_combo = QComboBox()
        #acc_combo.addItems([""] + self.ledgers)
        self.ledger_items = [""] + self.ledgers
        acc_combo.addItems(self.ledger_items)
        self.table.setCellWidget(row, 0, acc_combo)
        acc_combo.currentTextChanged.connect(lambda text, r=row: self.on_account_changed(text, r))


    
        
        # Make Debit & Credit cells always exist and editable
        for col in (2, 3):  # Debit and Credit columns
            item = QTableWidgetItem("")
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, col, item)

    # ---------------------------
    # Handle Debit/Credit auto-zero logic
    # ---------------------------
    def on_amount_changed(self, item):
        """Ensure Debit and Credit are mutually exclusive while typing."""
        row = item.row()
        col = item.column()

        # Only apply for Debit (2) or Credit (3) columns
        if col not in (2, 3):
            return

        # Avoid recursive triggering
        if getattr(self, "_updating_amounts", False):
            return

        self._updating_amounts = True
        try:
            text = item.text().replace(",", "").strip()
            if not text:
                # self._updating_amounts = False
                return

            try:
                value = float(text)
            except ValueError:
                value = 0

            # If Debit changed, set Credit = 0.00
            if col == 2 and value > 0:
                credit_item = self.table.item(row, 3)
                if credit_item is None:
                    credit_item = QTableWidgetItem("0.00")
                    self.table.setItem(row, 3, credit_item)
                else:
                    credit_item.setText("0.00")

            # If Credit changed, set Debit = 0.00
            elif col == 3 and value > 0:
                debit_item = self.table.item(row, 2)
                if debit_item is None:
                    debit_item = QTableWidgetItem("0.00")
                    self.table.setItem(row, 2, debit_item)
                else:
                    debit_item.setText("0.00")

        finally:
            self._updating_amounts = False

    
        
        
    def on_account_changed(self, text, row):
        """Change Name column behavior based on selected account."""
        current_widget = self.table.cellWidget(row, 1)
        if current_widget:
            self.table.removeCellWidget(row, 1)

        # Temporarily block signals to avoid recursion
        self.table.blockSignals(True)
        try:
            member_accounts = ["Contribution", "Entry Fee", "Share Capital", "Loan Repay"]

            if text in member_accounts:
                name_combo = QComboBox()
                name_combo.addItem("")  # blank option
                for m in self.members:
                    name_combo.addItem(m["name"], m["sno"])
                self.table.setCellWidget(row, 1, name_combo)
            else:
                name_item = QTableWidgetItem("")
                self.table.setItem(row, 1, name_item)
        finally:
            self.table.blockSignals(False)

    # ---------------------------
    # Auto-add new row if last row is edited
    # ---------------------------
    def auto_add_row_if_needed(self, row, col):
        """Add a new blank row when the last row is filled — without recursion."""
        # Prevent re-entry if already running
        if getattr(self, "_adding_row", False):
            return

        # Only act when editing the last row
        if row != self.table.rowCount() - 1:
            return

        self._adding_row = True
        try:
            # Temporarily block signals to prevent recursion
            self.table.blockSignals(True)
            self.add_row()
        finally:
            self.table.blockSignals(False)
            self._adding_row = False


    def add_row(self):
        current_rows = self.table.rowCount()
        self.table.insertRow(current_rows)
        self.add_row_widgets(current_rows)
        self.recalculate_totals()


    # ---------------------------
    # Totals
    # ---------------------------
    def recalculate_totals(self):
        """Recalculate total debit and credit amounts safely without recursion."""
        # Prevent re-entry or infinite recursion
        if getattr(self, "_updating_amounts", False):
            return

        self._updating_amounts = True
        try:
            # Temporarily block table signals to prevent itemChanged from firing again
            self.table.blockSignals(True)

            total_debit = 0.0
            total_credit = 0.0

            for r in range(self.table.rowCount()):
                # Safe access — get text directly, no formatting or changes
                item_debit = self.table.item(r, 2)
                item_credit = self.table.item(r, 3)

                debit_text = item_debit.text().replace(",", "") if item_debit else "0"
                credit_text = item_credit.text().replace(",", "") if item_credit else "0"

                try:
                    total_debit += float(debit_text)
                except ValueError:
                    pass

                try:
                    total_credit += float(credit_text)
                except ValueError:
                    pass

            # ✅ Update totals (these are labels, not table items — safe)
            self.total_debit_label.setText(f"Total Debit: {total_debit:,.2f}")
            self.total_credit_label.setText(f"Total Credit: {total_credit:,.2f}")

        finally:
            self.table.blockSignals(False)  # re-enable signals
            self._updating_amounts = False




    # ---------------------------
    # Validate double entry
    # ---------------------------
    def validate_double_entry(self):
        """Ensure total debit equals total credit."""
        total_debit = 0.0
        total_credit = 0.0

        for r in range(self.table.rowCount()):
            debit_str = (self.get_text(r, 2) or "0").replace(",", "")
            credit_str = (self.get_text(r, 3) or "0").replace(",", "")

            try:
                total_debit += float(debit_str)
                total_credit += float(credit_str)
            except ValueError:
                pass  # ignore rows with invalid numbers

        if abs(total_debit - total_credit) > 0.001:
            QMessageBox.warning(
                self,
                "Double Entry Error",
                f"Total Debit ({total_debit:,.2f}) does not equal Total Credit ({total_credit:,.2f})."
            )
            return False

        return True

    def get_ledger_type_by_name(self, ledger_name):
        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                c.execute("SELECT ledger_type FROM ledgers WHERE ledger_name=%s", (ledger_name,))
                row = c.fetchone()
                if not row or not row.get("ledger_type"):
                    return None
                return str(row["ledger_type"]).strip().lower()
        finally:
            conn.close()




    # ---------------------------
    # Save all journal entries
    # --------------------------

    def save_journal_entries(self):
        """Save a complete journal (header + entries) atomically and post all to cashbook."""
        
        if not self.validate_double_entry():
            return
        posted_by = self.current_user["username"]

        date_str = self.date_edit.date().toString("yyyy-MM-dd")
        journal_narration = (
            self.journal_description.toPlainText().strip()
            if hasattr(self, "journal_description")
            else "General Journal Entry"
        )
        inserted = 0
        r = -1  # Initialize for safety

        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                journal_id = generate_next_journal_id(conn)
                # === 1️⃣ Create Journal Header ===
                journal_code = f"JRN-{uuid.uuid4().hex[:8].upper()}"
                c.execute(
                    """
                    INSERT INTO journals (journal_id,journal_code, journal_date, description, posted_by)
                    VALUES (%s, %s, %s,  %s, %s)
                    """,
                    (journal_id,journal_code, date_str, journal_narration, posted_by),
                )
                #journal_id = c.lastrowid

                total_debit = Decimal("0.00")
                total_credit = Decimal("0.00")

                # === 2️⃣ Loop Through Table Rows ===
                for r in range(self.table.rowCount()):
                    account_widget = self.table.cellWidget(r, 0)
                    account = account_widget.currentText().strip() if account_widget else ""
                    if not account:
                        continue

                    # --- Member Info ---
                    name_widget = self.table.cellWidget(r, 1)
                    if isinstance(name_widget, QComboBox):
                        member_no = name_widget.currentData()
                    else:
                        member_no = None

                    debit = Decimal(self.get_text(r, 2).replace(",", "") or "0")
                    credit = Decimal(self.get_text(r, 3).replace(",", "") or "0")
                    folio = self.get_text(r, 4)
                    description = self.get_text(r, 1)  # Table column → description
                    narration = self.get_text(r, 5) or journal_narration  # Other description → narration

                    # --- Ledger Type ---
                    ledger_type = self.get_ledger_type_by_name(account)

                    # --- RULE 1: Bank accounts must have folio ---
                    if ledger_type == "Bank" and not folio:
                        raise ValueError(f"Row {r+1}: Folio Number is required for BANK ledger accounts.")

                    # --- RULE 2: Cash at Hand must have folio ---
                    if account == "PETTY CASH" and not folio:
                        raise ValueError(f"Row {r+1}: Folio Number is required for 'PETTY CASH'.")

                    if debit == 0 and credit == 0:
                        continue
                    if debit > 0 and credit > 0:
                        raise ValueError(f"Row {r+1}: Cannot have both debit and credit values.")

                    # --- Ledger Validation ---
                    ledger_id = get_ledger_id(account)
                    if not ledger_id:
                        raise ValueError(f"Row {r+1}: Ledger '{account}' not found.")

                    

                    

                    # --- Insert Journal Line ---
                    c.execute(
                        """
                        INSERT INTO journal_entries
                        (journal_id, ledger_id, member_no, description, debit, credit, folio_no, narration)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (journal_id, ledger_id, member_no, description, debit, credit, folio, narration),
                    )
                    inserted += 1
                    total_debit += debit
                    total_credit += credit

                    # --- Post to Cashbook ---
                    c.execute(
                        """
                        INSERT INTO cashbook (
                            tx_date, source_table, source_id, member_no, description, folio_no,
                            debit_amount, credit_amount,
                            debit_ledger_id, credit_ledger_id,
                            mode_of_pmt, bank, remarks
                        )
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        """,
                        (
                            date_str,
                            "Journal",
                            journal_id,
                            member_no,
                            description,
                            folio,
                            debit if debit > 0 else Decimal("0.00"),
                            credit if credit > 0 else Decimal("0.00"),
                            ledger_id if debit > 0 else None,
                            ledger_id if credit > 0 else None,
                            "Bank" if "bank" in account.lower() else "Cash",
                            None,
                            "Posted from Journal",
                        ),
                    )

                # === 3️⃣ Validate Double Entry ===
                if total_debit != total_credit:
                    raise ValueError(
                        f"Unbalanced journal — debit ({total_debit}) ≠ credit ({total_credit})"
                    )

                conn.commit()
                QMessageBox.information(
                    self,
                    "Success",
                    f"Journal saved successfully.",
                )
                self.clear_table()

        except Exception as e:
            conn.rollback()
            row_info = f" (Row {r+1})" if r >= 0 else ""
            QMessageBox.critical(self, "Error", f"Failed to save journal entries{row_info}:\n{e}")
        finally:
            conn.close()

    # ---------------------------
    # Helpers
    # ---------------------------
    def get_text(self, row, col):
        item = self.table.item(row, col)
        return item.text().strip() if item else ""

    def refresh_ledgers_dropdowns(self):
        """Update ledger dropdowns with new ledgers while preserving selections."""

        # 1️⃣ Fetch all ledger names
        conn = db_connection_b2k.get_connection()
        try:
            c = conn.cursor()
            c.execute("SELECT ledger_name FROM ledgers ORDER BY ledger_name")
            ledger_names = [row["ledger_name"] for row in c.fetchall()]
        finally:
            conn.close()

        ledger_set = set(ledger_names)  # faster lookup

        # 2️⃣ Update each combo box
        for r in range(self.table.rowCount()):
            combo = self.table.cellWidget(r, 0)

            if isinstance(combo, QComboBox):
                current_text = combo.currentText()

                combo.blockSignals(True)  # prevent unwanted triggers

                # existing items
                existing = {combo.itemText(i) for i in range(combo.count())}

                # add only missing ones
                missing = ledger_set - existing
                for ledger in sorted(missing):
                    combo.addItem(ledger)

                # restore selection
                index = combo.findText(current_text)
                if index >= 0:
                    combo.setCurrentIndex(index)

                combo.blockSignals(False)



    def clear_table(self):
        for r in range(self.table.rowCount()):
            for c in range(self.table.columnCount()):
                if isinstance(self.table.cellWidget(r, c), QComboBox):
                    self.table.cellWidget(r, c).setCurrentIndex(0)
                else:
                    self.table.setItem(r, c, QTableWidgetItem(""))
        self.total_debit_label.setText("Total Debit: 0.00")
        self.total_credit_label.setText("Total Credit: 0.00")
        QMessageBox.information(self, "Cleared", "All journal entries cleared. You can start new entries.")

    
    def export_to_excel(self):
        """Export the current journal table to Excel in Downloads folder."""
        try:
            # ✅ 1. Create export path and filename
            today_str = date.today().strftime("%d-%b-%Y")
            filename = f"Journals-{today_str}.xlsx"

            downloads = os.path.join(os.path.expanduser("~"), "Downloads")
            os.makedirs(downloads, exist_ok=True)
            filepath = os.path.join(downloads, filename)

            # ✅ 2. Create workbook and sheet
            wb = Workbook()
            ws = wb.active
            ws.title = "Journal Entries"

            # ✅ 3. Write headers
            headers = ["Account", "Name", "Debit", "Credit", "Folio No", "Description"]
            ws.append(headers)

            # ✅ 4. Write table rows
            for r in range(self.table.rowCount()):
                row_data = []
                for c in range(self.table.columnCount()):
                    # Account / Name might be widgets
                    widget = self.table.cellWidget(r, c)
                    if isinstance(widget, QComboBox):
                        row_data.append(widget.currentText().strip())
                    else:
                        row_data.append(self.get_text(r, c))
                # Skip fully blank rows
                if any(row_data):
                    ws.append(row_data)

            # ✅ 5. Auto column width
            for col in ws.columns:
                max_len = max(len(str(cell.value or "")) for cell in col)
                ws.column_dimensions[col[0].column_letter].width = max(12, min(max_len + 2, 40))

            # ✅ 6. Save to file
            wb.save(filepath)

            QMessageBox.information(
                self,
                "Export Successful",
                f"Journal entries exported successfully!\n\nSaved to:\n{filepath}"
            )

        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export journal:\n{e}")


def get_ledger_balance(ledger_id):
    """
    Compute the current balance for a given ledger from the cashbook.
    Returns balance normalized according to ledger type:
      - Asset, Cash, Bank, Debtor → positive = funds available
      - Liability, Equity, Income → positive = owed/earned
    """
    conn = db_connection_b2k.get_connection()
    try:
        with conn.cursor(DictCursor) as c:
            # Get totals
            c.execute("""
                SELECT 
                    COALESCE(SUM(
                        CASE WHEN debit_ledger_id = %s THEN debit_amount ELSE 0 END
                    ), 0) AS total_debit,
                    COALESCE(SUM(
                        CASE WHEN credit_ledger_id = %s THEN credit_amount ELSE 0 END
                    ), 0) AS total_credit
                FROM cashbook
            """, (ledger_id, ledger_id))
            row = c.fetchone()
            total_debit = Decimal(row["total_debit"] or 0)
            total_credit = Decimal(row["total_credit"] or 0)

            # Determine ledger type
            ledger_type = get_ledger_type(ledger_id)

            # Normal balance direction based on normalized type
            if ledger_type in ("asset", "expense", "cash", "bank", "debtor"):
                balance = total_debit - total_credit  # debit normal
            elif ledger_type in ("liability", "equity", "income", "creditor", "suspense"):
                balance = total_credit - total_debit  # credit normal
            else:
                balance = total_debit - total_credit  # default safe fallback

            # ✅ Always return a positive "available balance"
            return max(balance, Decimal("0.00"))
    finally:
        conn.close()



def get_ledger_type(identifier):
    """Return the ledger_type for a ledger id or ledger name.

    Accepts either:
      - ledger_id (int or numeric string)
      - ledger_name (str)

    This avoids callers accidentally passing an id when the function previously
    assumed a name.
    """
    conn = db_connection_b2k.get_connection()
    try:
        with conn.cursor() as c:
            # If identifier looks like an integer, query by ledger_id
            try:
                if isinstance(identifier, int) or (isinstance(identifier, str) and identifier.isdigit()):
                    c.execute("SELECT ledger_type FROM ledgers WHERE ledger_id = %s", (int(identifier),))
                else:
                    c.execute("SELECT ledger_type FROM ledgers WHERE ledger_name = %s", (identifier,))
            except Exception:
                # fallback to name query if anything odd
                c.execute("SELECT ledger_type FROM ledgers WHERE ledger_name = %s", (identifier,))
            row = c.fetchone()
            if not row or not row.get("ledger_type"):
                return None
            return str(row["ledger_type"]).strip().lower()
    finally:
        conn.close()

def can_credit_ledger(ledger_id: int, amount: Decimal) -> bool:
    """
    Returns True if the ledger can be credited with the given amount
    without violating its balance rules.

    - Asset/Cash/Bank/Debtor cannot be credited beyond their available balance.
    - 'suspense' is treated as a liability-like account (credits allowed).
    """
    ledger_type = (get_ledger_type(ledger_id) or "").strip().lower()
    current_balance = get_ledger_balance(ledger_id)

    # Asset-like accounts: credits reduce available funds — ensure sufficient balance
    if ledger_type in ("asset", "debtor", "cash", "bank"):
        return current_balance >= amount

    # Treat 'suspense' as liability-like (credits allowed)
    if ledger_type == "suspense":
        return True

    # Liability/Equity/Income and unknown types: allow credits
    return True







class JournalManagerWindow(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Journal Manager")
        self.resize(1000, 600)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.setup_ui()
        self.load_journals()

    def setup_ui(self):
        layout = QVBoxLayout(self)

        # Tabs
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # --- Tab 1: View Journals ---
        self.tab_journals = QWidget()
        tab_layout = QVBoxLayout(self.tab_journals)

        # Date filters and buttons for Tab 1
        filter_layout = QHBoxLayout()
        filter_layout.addWidget(QLabel("From:"))
        self.journal_from_date = QDateEdit(QDate.currentDate().addMonths(-1))
        self.journal_from_date.setCalendarPopup(True)
        filter_layout.addWidget(self.journal_from_date)

        filter_layout.addWidget(QLabel("To:"))
        self.journal_to_date = QDateEdit(QDate.currentDate())
        self.journal_to_date.setCalendarPopup(True)
        filter_layout.addWidget(self.journal_to_date)

        self.journal_refresh_btn = QPushButton("🔄 Refresh")
        self.journal_refresh_btn.setStyleSheet("background-color:#17a2b8; color:white;")
        self.journal_refresh_btn.clicked.connect(self.load_journals)
        filter_layout.addWidget(self.journal_refresh_btn)

        self.add_btn = QPushButton("Add New Journal")
        self.add_btn.setStyleSheet("background-color:#28a745; color:white;")
        self.add_btn.clicked.connect(self.add_new_journal)
        filter_layout.addWidget(self.add_btn)

        filter_layout.addStretch()
        tab_layout.addLayout(filter_layout)

        # Journal table
        self.table_journals = QTableWidget(0, 4)
        self.table_journals.setHorizontalHeaderLabels(["Journal ID", "Journal Code", "Date", "Description"])
        self.table_journals.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table_journals.selectionModel().selectionChanged.connect(self.load_selected_journal_entries)
        tab_layout.addWidget(self.table_journals)

        self.tabs.addTab(self.tab_journals, "View Journals")

        # --- Tab 2: View Journal Entries ---
        self.tab_entries = QWidget()
        entries_layout = QVBoxLayout(self.tab_entries)

        # Date filters and refresh for entries tab
        entry_filter_layout = QHBoxLayout()
        entry_filter_layout.addWidget(QLabel("From:"))
        self.entry_from_date = QDateEdit(QDate.currentDate().addMonths(-1))
        self.entry_from_date.setCalendarPopup(True)
        entry_filter_layout.addWidget(self.entry_from_date)

        entry_filter_layout.addWidget(QLabel("To:"))
        self.entry_to_date = QDateEdit(QDate.currentDate())
        self.entry_to_date.setCalendarPopup(True)
        entry_filter_layout.addWidget(self.entry_to_date)

        self.entry_refresh_btn = QPushButton("🔄 Refresh")
        self.entry_refresh_btn.setStyleSheet("background-color:#17a2b8; color:white;")
        self.entry_refresh_btn.clicked.connect(self.load_all_entries)
        entry_filter_layout.addWidget(self.entry_refresh_btn)
        entry_filter_layout.addStretch()
        entries_layout.addLayout(entry_filter_layout)

        # Entries table
        self.table_entries = QTableWidget(0, 7)
        self.table_entries.setHorizontalHeaderLabels([
            "Entry ID", "Journal Code", "Ledger", "Member No", "Description", "Debit", "Credit", "Folio No"
        ])
        self.table_entries.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        entries_layout.addWidget(self.table_entries)

        self.tabs.addTab(self.tab_entries, "View Journal Entries")

        self.journal_from_date.setFocus()

    # ---------------------------
    # Load journals for Tab 1
    # ---------------------------
    def load_journals(self):
        from_date = self.journal_from_date.date().toString("yyyy-MM-dd")
        to_date = self.journal_to_date.date().toString("yyyy-MM-dd")

        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                c.execute("""
                    SELECT journal_id, journal_code, journal_date, description
                    FROM journals
                    WHERE journal_date BETWEEN %s AND %s
                    ORDER BY journal_date DESC
                """, (from_date, to_date))
                rows = c.fetchall()
        finally:
            conn.close()

        self.table_journals.setRowCount(0)
        for row in rows:
            r = self.table_journals.rowCount()
            self.table_journals.insertRow(r)
            self.table_journals.setItem(r, 0, QTableWidgetItem(str(row["journal_id"])))
            self.table_journals.setItem(r, 1, QTableWidgetItem(row["journal_code"]))
            self.table_journals.setItem(r, 2, QTableWidgetItem(str(row["journal_date"])))
            self.table_journals.setItem(r, 3, QTableWidgetItem(row["description"]))

    # ---------------------------
    # Load entries for selected journal (Tab 2)
    # ---------------------------
    def load_selected_journal_entries(self):
        selected = self.table_journals.selectedItems()
        if not selected:
            return
        row = selected[0].row()
        journal_id = int(self.table_journals.item(row, 0).text())

        self.load_entries_for_journal(journal_id)

    def load_entries_for_journal(self, journal_id):
        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                c.execute("""
                    SELECT je.entry_id, j.journal_code, l.ledger_name, je.member_no, je.description, je.debit, je.credit, je.folio_no
                    FROM journal_entries je
                    LEFT JOIN ledgers l ON je.ledger_id = l.ledger_id
                    LEFT JOIN journals j ON je.journal_id = j.journal_id
                    WHERE je.journal_id = %s
                    ORDER BY je.entry_id
                """, (journal_id,))
                rows = c.fetchall()
        finally:
            conn.close()

        self.table_entries.setRowCount(0)
        for row_data in rows:
            r = self.table_entries.rowCount()
            self.table_entries.insertRow(r)
            self.table_entries.setItem(r, 0, QTableWidgetItem(str(row_data["entry_id"])))
            self.table_entries.setItem(r, 1, QTableWidgetItem(row_data["journal_code"]))
            self.table_entries.setItem(r, 2, QTableWidgetItem(row_data["ledger_name"]))
            self.table_entries.setItem(r, 3, QTableWidgetItem(str(row_data["member_no"] or "")))
            self.table_entries.setItem(r, 4, QTableWidgetItem(row_data["description"]))
            self.table_entries.setItem(r, 5, QTableWidgetItem(f"{row_data['debit']:,.2f}"))
            self.table_entries.setItem(r, 6, QTableWidgetItem(f"{row_data['credit']:,.2f}"))
            self.table_entries.setItem(r, 7, QTableWidgetItem(row_data["folio_no"] or ""))

    # ---------------------------
    # Load all entries in date range (Tab 2)
    # ---------------------------
    def load_all_entries(self):
        from_date = self.entry_from_date.date().toString("yyyy-MM-dd")
        to_date = self.entry_to_date.date().toString("yyyy-MM-dd")

        conn = db_connection_b2k.get_connection()
        try:
            with conn.cursor() as c:
                c.execute("""
                    SELECT je.entry_id, j.journal_code, l.ledger_name, je.member_no, je.description, je.debit, je.credit, je.folio_no
                    FROM journal_entries je
                    LEFT JOIN ledgers l ON je.ledger_id = l.ledger_id
                    LEFT JOIN journals j ON je.journal_id = j.journal_id
                    WHERE j.journal_date BETWEEN %s AND %s
                    ORDER BY j.journal_date DESC, je.entry_id
                """, (from_date, to_date))
                rows = c.fetchall()
        finally:
            conn.close()

        self.table_entries.setRowCount(0)
        for row_data in rows:
            r = self.table_entries.rowCount()
            self.table_entries.insertRow(r)
            self.table_entries.setItem(r, 0, QTableWidgetItem(str(row_data["entry_id"])))
            self.table_entries.setItem(r, 1, QTableWidgetItem(row_data["journal_code"]))
            self.table_entries.setItem(r, 2, QTableWidgetItem(row_data["ledger_name"]))
            self.table_entries.setItem(r, 3, QTableWidgetItem(str(row_data["member_no"] or "")))
            self.table_entries.setItem(r, 4, QTableWidgetItem(row_data["description"]))
            self.table_entries.setItem(r, 5, QTableWidgetItem(f"{row_data['debit']:,.2f}"))
            self.table_entries.setItem(r, 6, QTableWidgetItem(f"{row_data['credit']:,.2f}"))
            self.table_entries.setItem(r, 7, QTableWidgetItem(row_data["folio_no"] or ""))

    # ---------------------------
    # Add New Journal
    # ---------------------------
    def add_new_journal(self):
        self.new_window = PostJournalWindow()
        self.new_window.clear_table()
        self.new_window.show()


class NumericFormatDelegate(QItemDelegate):
    """
    Delegate that auto-formats Debit/Credit cells with comma separators while typing,
    but does NOT force .00 until editing is finished.
    """
    def createEditor(self, parent, option, index):
        editor = QLineEdit(parent)
        editor.setAlignment(Qt.AlignRight)
        editor.textChanged.connect(lambda: self.format_number_live(editor))
        return editor

    def setEditorData(self, editor, index):
        value = index.model().data(index, Qt.EditRole)
        if value:
            text = str(value).replace(",", "")
            try:
                val = float(text)
                editor.setText(f"{val:,.2f}".rstrip("0").rstrip("."))
            except ValueError:
                editor.setText(text)
        else:
            editor.setText("")

    def setModelData(self, editor, model, index):
        text = editor.text().replace(",", "")
        # when user finishes typing, force consistent .2f format
        try:
            if text:
                val = float(text)
                model.setData(index, f"{val:,.2f}", Qt.EditRole)
            else:
                model.setData(index, "", Qt.EditRole)
        except ValueError:
            model.setData(index, text, Qt.EditRole)

    def format_number_live(self, editor):
        """
        Light comma formatting that does NOT force decimal places
        during typing.
        """
        text = editor.text().replace(",", "")
        if not text or text == "-":
            return
        try:
            # handle partial decimals gracefully
            if text.endswith("."):
                int_part = text[:-1]
                formatted = f"{int(int_part):,}." if int_part.isdigit() else text
            elif "." in text:
                parts = text.split(".")
                if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                    formatted = f"{int(parts[0]):,}.{parts[1]}"
                else:
                    formatted = text
            else:
                formatted = f"{int(text):,}"
            cursor_pos = editor.cursorPosition()
            editor.blockSignals(True)
            editor.setText(formatted)
            editor.blockSignals(False)
            editor.setCursorPosition(len(formatted))
        except ValueError:
            pass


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

