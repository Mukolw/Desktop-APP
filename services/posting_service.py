from decimal import Decimal, ROUND_HALF_UP
from datetime import date, datetime, timedelta
from PyQt5.QtWidgets import QMessageBox, QCheckBox, QTableWidgetItem
import re, traceback
from db_connection_b2k import get_current_database, get_connection  # type: ignore
from pymysql.cursors import DictCursor


def mark_entry_fee_paid(sno, conn):
    """
    Check if a member's Entry Fee is fully paid (>=500) and activate them if they are
    currently 'New Member'. Uses the provided connection if given.
    """

    try:
        with conn.cursor() as c:

            # DEBUG — show all contributions for this member
            c.execute(
                """
                SELECT sno, amount, description
                FROM contributions
                WHERE sno = %s
            """,
                (sno,),
            )
            debug_rows = c.fetchall()
            # print("DEBUG contributions rows for", sno, "=>", debug_rows)

            # Sum all Entry Fee amounts (case-insensitive, contains 'entry fee')
            c.execute(
                """
                SELECT COALESCE(SUM(amount), 0) AS total_paid
                FROM contributions
                WHERE sno = %s
                  AND LOWER(description) LIKE '%%entry fee%%'
            """,
                (sno,),
            )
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
                c.execute(
                    """
                    UPDATE memberinfo
                    SET status = 'Active'
                    WHERE sno = %s AND status = 'New Member'
                """,
                    (sno,),
                )

            else:
                print("Entry Fee Debug => NOT activated")

    except Exception as e:
        print("Error in mark_entry_fee_paid:", e)


def get_member_contributions(sno, conn):
    """Sum only amounts whose Description is 'Contribution' (case-insensitive)."""

    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT SUM(Amount) AS total
            FROM contributions
            WHERE SNo = %s
                AND TRIM(LOWER(category)) LIKE 'contribution%%'
        """,
            (sno,),
        )
        row = cursor.fetchone()
        return float(row["total"] or 0)


def get_contribution_multiplier(conn):

    with conn.cursor(DictCursor) as cursor:
        cursor.execute("SELECT Contr_Multiplier FROM sacco_details LIMIT 1")
        row = cursor.fetchone()
        return float(row["Contr_Multiplier"]) if row else 3.0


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
        c.execute(
            """
            SELECT sno, COUNT(*) cnt
            FROM contributions
            WHERE description LIKE 'Contribution%%'
              AND trans_date >= %s AND trans_date < %s
            GROUP BY sno
        """,
            (start_date, end_date),
        )
        contrib_map = {r["sno"]: r["cnt"] for r in c.fetchall()}

        # LOAN REPAYMENTS THIS MONTH
        c.execute(
            """
            SELECT sno, loan_no, COUNT(*) cnt
            FROM loan_repayment
            WHERE repayment_date >= %s AND repayment_date < %s
            GROUP BY sno, loan_no
        """,
            (start_date, end_date),
        )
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
    member,
    entry_fee_map,
    contrib_map,
    loan_posted_map,
    loans_map,
    entry_fee_due,
    posting_date,
    selected_category="All",
    ignore_monthly_posted=True,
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
        postings.append({"desc": "Contribution", "amount": monthly_contrib})

    # ENTRY FEE
    if selected_category in ("All", "Entry Fee"):
        # if status == "new member" and remaining_entry_fee > 0:
        if status == "new member":
            postings.append({"desc": "Entry Fee", "amount": remaining_entry_fee})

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
                postings.append(
                    {"desc": "Loan Repay", "loan_no": loan_no, "amount": pay_amount}
                )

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
        entry_fee_due = (
            Decimal(str(row["entry_fee"]))
            if row and row["entry_fee"] is not None
            else Decimal("500")
        )

        posting_date = self.date_edit.date().toPyDate()

        start_date = posting_date.replace(day=1)
        end_date = (
            start_date.replace(month=start_date.month + 1)
            if start_date.month < 12
            else start_date.replace(year=start_date.year + 1, month=1)
        )

        # 🚀 LOAD EVERYTHING ONCE
        members, entry_fee_map, contrib_map, loan_posted_map, loans_map = (
            load_monthly_data(conn, start_date, end_date)
        )

    finally:
        conn.close()

    # entry_fee_due = Decimal("500")  # or from sacco settings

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
            ignore_monthly_posted=True,
        )

        for p in postings:
            key = (m["sno"], p["desc"], p.get("loan_no", ""))

            if key in added:
                continue

            rows.append(
                (m["sno"], m["name"], p["amount"], p["desc"], p.get("loan_no", ""))
            )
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
    conn,
    trans_no,
    date_str,
    sno,
    account_ui,
    folio_no,
    amount,
    description,
    bank_name=None,
    mode=None,
    debit_ledger_id=None,
    ledger_name=None,
    category=None,
    posted_by=None,
    ledger_map=None,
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
            cursor.execute(
                """
                INSERT INTO contributions
                    (trans_no, trans_date, sno, amount, category,
                     description, created_at, account, Bank, folio_no, posted_by)
                VALUES (%s, %s, %s, %s, %s,  %s, NOW(), %s, %s, %s, %s)
            """,
                (
                    trans_no,
                    date_str,
                    sno,
                    float(amount),
                    category,
                    description,
                    account_ui,
                    bank_name,
                    folio_no,
                    posted_by,
                ),
            )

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
                    debit_ledger = (
                        ledger_map.get(bank_name.strip().upper())
                        if bank_name
                        else ledger_map.get("Bank Account")
                    )
                else:
                    # Try using the account_ui as a ledger name (e.g., company ledger)
                    debit_ledger = ledger_map.get(
                        account_ui.strip().upper()
                    ) or ledger_map.get("Bank Account")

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
                conn=conn,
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
                member_no=sno,
            )

        return True

    except Exception as e:

        raise Exception(f"Contribution save failed: {e}")


def save_selected_postings(parent, table, date_edit):
    """
    Optimized bulk save for postings.
    Minimizes DB calls and heavy logic inside loop.


    """

    # Ensure a SACCO database is selected before attempting DB operations

    from services.loan_service import save_loan_repayment

    try:
        current_db = get_current_database()
    except Exception:
        current_db = None

    if not current_db:
        QMessageBox.warning(
            parent,
            "No Database Selected",
            "Please select a SACCO database before saving postings.",
        )
        return

    posted_by = getattr(parent, "current_user", None)
    posted_by = posted_by.get("username") if posted_by else None

    selected_ledger = getattr(parent, "debit_account_combo", None)
    selected_ledger = selected_ledger.currentText().strip() if selected_ledger else ""

    use_company_mode = selected_ledger in (
        "",
        "Use Company (Auto)",
        "Use Company",
        "Select Ledger",
    )

    tx_date = date_edit.date().toPyDate()
    month_name = tx_date.strftime("%B %Y")
    month, year = tx_date.month, tx_date.year

    conn = get_connection()
    # Diagnostic: ensure connection is valid
    print("CONN:", conn, "type:", type(conn))
    if conn is None:
        raise Exception(
            "Database connection is None. Ensure a SACCO database is selected before posting."
        )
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
            c.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM contributions
                WHERE folio_no = 'MONTHLY'
                  AND MONTH(trans_date) = %s
                  AND YEAR(trans_date) = %s
            """,
                (month, year),
            )

            if c.fetchone()["cnt"] > 0:
                QMessageBox.warning(
                    parent,
                    "Duplicate Posting",
                    f"Monthly posting for {month_name} already exists.",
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
            QMessageBox.No,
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
            next_tr = (
                int(re.sub(r"\D", "", row["max_no"])) + 1
                if row and row["max_no"]
                else 1
            )

            c.execute("SELECT MAX(repayment_id) AS max_no FROM loan_repayment")
            row = c.fetchone()
            next_rep = (
                int(re.sub(r"\D", "", row["max_no"])) + 1
                if row and row["max_no"]
                else 1
            )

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
                    QMessageBox.warning(
                        parent, "Invalid Amount", f"Row {r+1} invalid amount"
                    )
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
                        posted_by=posted_by,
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
                            posted_by=posted_by,
                        )
                    except Exception as e:
                        # Include context and traceback for debugging
                        tb = traceback.format_exc()
                        raise Exception(
                            f"Loan save failed for loan {loan_no} at row {r+1}: {e}\nCONN={conn}\nTRACEBACK:\n{tb}"
                        )

                    inserted += 1
        conn.commit()

        QMessageBox.information(
            parent, "Success", f"{inserted} postings saved successfully."
        )

        parent.table.setRowCount(0)

    except Exception as e:
        conn.rollback()
        QMessageBox.critical(parent, "Error", f"Save failed: {e}")

    finally:
        conn.close()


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


def generate_tr_no(conn):
    """
    Generate the next contribution transaction number.

    Format:
        TRB0000001
        TRB0000002
        TRB0000003
        ...

    Only TRB transactions are considered.
    LRP transactions are intentionally ignored.
    """

    with conn.cursor() as cursor:
        cursor.execute("""
            SELECT COALESCE(
                MAX(
                    CAST(SUBSTRING(trans_no, 4) AS UNSIGNED)
                ),
                0
            ) AS mx
            FROM contributions
            WHERE trans_no REGEXP '^TRB[0-9]+$'
            FOR UPDATE
        """)

        row = cursor.fetchone()

        next_num = int(row["mx"] or 0) + 1

        if next_num > 9999999:
            raise ValueError("TRB transaction number sequence has reached its maximum.")

        trans_no = f"TRB{next_num:07d}"

        return trans_no


def post_double_entry(
    conn,
    date,
    amount,
    debit_ledger,
    credit_ledger,
    source_table,
    source_id,
    description,
    folio_no=None,
    mode=None,
    bank_name=None,
    member_no=None,
    remarks=None,
):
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

    # conn = db_connection_b2k.get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO cashbook (
                     tx_date, source_table, source_id, member_no, description,
                    folio_no, debit_amount, credit_amount,
                    debit_ledger_id, credit_ledger_id,
                    mode_of_pmt, bank, created_at, remarks
                )
                VALUES (%s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s,
                    %s, %s, NOW(), %s)
            """,
                (
                    date,
                    source_table,
                    source_id,
                    member_no,
                    description,
                    folio_no,
                    amount,
                    amount,
                    debit_ledger,
                    credit_ledger,
                    mode,
                    bank_name,
                    remarks,
                ),
            )
        # conn.commit()
    except Exception as e:
        raise Exception(f"Error posting double entry: {e}")
