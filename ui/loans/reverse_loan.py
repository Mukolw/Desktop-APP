from decimal import Decimal, ROUND_HALF_UP
from datetime import date, datetime, timedelta
import pandas as pd, traceback
from services.posting_service import post_double_entry
from services.user_service import user_has_permission


class LoanReversalManager:
    def __init__(self, conn, user):
        self.conn = conn
        self.user = user

    def reverse_loan(self, loan_no, reason):
        uid = self.user.get("user_id")
        username = self.user.get("username")

        if not uid:
            raise Exception("Invalid session: user_id missing")

        if not user_has_permission(uid, "reverse_loan"):
            raise Exception("Unauthorized: You do not have permission to reverse loans")

        cursor = self.conn.cursor()

        try:
            # 1. Get loan details
            cursor.execute("SELECT * FROM member_loans WHERE Loan_no = %s", (loan_no,))
            loan = cursor.fetchone()

            if not loan:
                raise Exception("Loan not found")

            if loan["Status"] == "Reversed":
                raise Exception("Loan already reversed")

            # 2. Reverse repayments
            self.reverse_repayments(loan_no)

            # 3. Reverse disbursement
            self.reverse_disbursement(loan)

            # 4. Update loan status with reason and timestamp
            cursor.execute(
                """
                UPDATE member_loans
                SET Status = 'Reversed',
                    posted_by = %s,
                    reversal_reason = %s,
                    reversed_on = NOW()
                WHERE Loan_no = %s
            """,
                (username, reason, loan_no),
            )

            # 5. Optional: log to loan_reversal_log
            cursor.execute(
                """
                INSERT INTO loan_reversal_log (Loan_no, posted_by, reason, reversed_on)
                VALUES (%s, %s, %s, NOW())
            """,
                (loan_no, username, reason),
            )

            self.conn.commit()

        except Exception as e:
            self.conn.rollback()
            raise e

    def reverse_repayments(self, loan_no, conn):
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT * FROM loan_repayment
            WHERE Loan_no = %s AND (status IS NULL OR status != 'Reversed')
        """,
            (loan_no,),
        )
        repayments = cursor.fetchall()

        for r in repayments:
            mode = r.get("account")
            bank_name = r.get("bank_name")

            if mode == "Bank" and bank_name:
                credit_ledger = self.ledger_map.get(bank_name)
            elif mode == "Cash":
                credit_ledger = self.ledger_map.get("PETTY CASH")
            else:
                credit_ledger = self.ledger_map.get("Suspense")

            principal = r.get("principal_amount", 0)
            interest = r.get("interest_amount", 0)

            # reverse principal
            if principal > 0:
                post_double_entry(
                    date=r["payment_date"],
                    amount=r["principal_amount"],
                    debit_ledger=self.ledger_map.get("Loans Receivable"),
                    credit_ledger=credit_ledger,
                    source_table="loan_repayment",
                    source_id=r["repayment_id"],
                    description=f"[REVERSAL] Principal {loan_no}",
                    conn=conn,
                )

            # reverse interest
            if interest > 0:
                post_double_entry(
                    date=r["payment_date"],
                    amount=r["interest_amount"],
                    debit_ledger=self.ledger_map.get("Interest Income"),
                    credit_ledger=credit_ledger,
                    source_table="loan_repayment",
                    source_id=r["repayment_id"],
                    description=f"[REVERSAL] Interest {loan_no}",
                    conn=conn,
                )

        # mark repayments reversed
        cursor.execute(
            """
            UPDATE loan_repayment
            SET status = 'Reversed'
            WHERE Loan_no = %s
        """,
            (loan_no,),
        )

    def reverse_disbursement(self, loan, conn):
        mode = loan["account"]
        bank_name = loan.get("Bank")

        if mode == "Cash":
            debit_ledger = self.ledger_map.get("Cash in Hand")
        elif mode == "Bank" and bank_name:
            debit_ledger = self.ledger_map.get(bank_name)
        else:
            debit_ledger = self.ledger_map.get("Suspense")

        credit_ledger = self.ledger_map.get("Loans Receivable")

        post_double_entry(
            date=loan["Loan_Date"],
            amount=loan["Loan_Amt"],
            debit_ledger=debit_ledger,
            credit_ledger=credit_ledger,
            source_table="member_loans",
            source_id=loan["Loan_no"],
            description=f"[REVERSAL] Loan {loan['Loan_no']}",
            conn=conn,
        )
