"""SQL statements for the B2K loan module. Keep database SQL in this file only."""

GET_LOAN_TYPES = (
    """SELECT loan_type, interest_rate FROM loan_types ORDER BY loan_type"""
)
GET_MEMBER_CONTRIBUTIONS = """SELECT IFNULL(SUM(amount),0) AS total_contrib FROM contributions WHERE SNo=%s AND LOWER(TRIM(category)) LIKE 'contribution%%'"""
GET_MEMBER_LOAN_BALANCE = """SELECT IFNULL(SUM(l.Loan_Amt-IFNULL(r.total_repaid,0)),0) AS loan_balance FROM member_loans l LEFT JOIN (SELECT Loan_no,SUM(principal) AS total_repaid FROM loan_repayment WHERE status IS NULL OR status!='Reversed' GROUP BY Loan_no) r ON l.Loan_no=r.Loan_no WHERE l.SNo=%s AND (l.Status IS NULL OR l.Status NOT IN ('Repaid','Closed','Reversed'))"""
GET_MEMBER_GUARANTEED = """SELECT IFNULL(SUM(Guaranteed_Amount-IFNULL(Relieved,0)),0) AS total_guaranteed FROM loan_guarantor WHERE Guarantor_SNo=%s"""
GET_LEDGER_MAP = """SELECT ledger_name, ledger_id FROM ledgers"""
GET_LOAN_MASTER = """SELECT Loan_Amt, Int_rate, Total_Payable, instalment_avg FROM member_loans WHERE Loan_no=%s"""
GET_REPAYMENT_STATS = """SELECT COUNT(*) AS total_payments, IFNULL(SUM(principal),0) AS actual_repaid FROM loan_repayment WHERE Loan_no=%s"""
GET_TOTAL_PRINCIPAL_REPAID = """SELECT IFNULL(SUM(principal),0) AS total_principal_repaid FROM loan_repayment WHERE Loan_no=%s"""
GET_TOTAL_PAID = """SELECT IFNULL(SUM(payment_amount),0) AS total_paid FROM loan_repayment WHERE Loan_no=%s"""
GET_GUARANTORS = """SELECT g_id, Guarantor_SNo, Guaranteed_Amount, Relieved FROM loan_guarantor WHERE Loan_no=%s"""
GET_REPAYMENT_COUNT = """SELECT COUNT(*) AS cnt FROM loan_repayment WHERE Loan_no=%s"""
GET_OFFSET_LOAN = """SELECT Loan_Amt, Int_rate FROM member_loans WHERE Loan_no=%s"""
GET_OFFSET_PRINCIPAL = """SELECT IFNULL(SUM(principal),0) AS total_principal FROM loan_repayment WHERE Loan_no=%s"""
GET_LAST_REPAYMENT = """SELECT IFNULL(MAX(CAST(SUBSTRING(repayment_id,5) AS UNSIGNED)),0) AS mx FROM loan_repayment WHERE repayment_id LIKE 'LRP-%%'"""
GET_LAST_LOAN = """SELECT MAX(Loan_no) AS max_no FROM member_loans"""
INSERT_LOAN = """INSERT INTO member_loans (Loan_no,SNo,Loan_Date,Effective_date,Loan_type,Loan_Amt,Int_rate,Instalments,Monthly_pay,Total_Payable,Expected_end_Date,Status,account,Bank,folio_no,instalment_avg,posted_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"""
INSERT_GUARANTORS = """INSERT INTO loan_guarantor (Loan_no,Guarantor_SNo,Guaranteed_Amount,Relieved,Percentage) VALUES (%s,%s,%s,%s,%s)"""
INSERT_REPAYMENT = """INSERT INTO loan_repayment (repayment_id,category,Description,Loan_no,repayment_date,SNo,payment_amount,principal,loan_interest,remaining_balance,account,Bank,folio_no,posted_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"""
UPDATE_GUARANTOR_RELIEVED = """UPDATE loan_guarantor SET Relieved=%s WHERE g_id=%s"""
UPDATE_LOAN_CLOSED = """UPDATE member_loans SET Status='Closed' WHERE Loan_no=%s"""
UPDATE_LOAN_ACTIVE = """UPDATE member_loans SET Status='Active' WHERE Loan_no=%s"""
UPDATE_LOAN_REPAID = """UPDATE member_loans SET Status='Repaid' WHERE Loan_no=%s"""
CLOSE_LOAN = """UPDATE member_loans SET Status='Closed' WHERE Loan_no=%s"""
GET_MEMBER_SUMMARY = """SELECT m.status,m.maturity_date,COALESCE((SELECT SUM(c.Amount) FROM contributions c WHERE c.SNo=m.SNo AND TRIM(LOWER(c.category)) LIKE 'contribution%%'),0) AS contributions,(SELECT COUNT(*) FROM member_loans ml WHERE ml.SNo=m.SNo AND (ml.Total_Payable-IFNULL((SELECT SUM(r.payment_amount) FROM loan_repayment r WHERE r.Loan_no=ml.Loan_no),0))>0) AS active_loans FROM memberinfo m WHERE m.SNo=%s"""
GET_PENDING_LOANS = """SELECT ml.Loan_no,ml.Loan_Amt,ml.Int_rate,ml.Monthly_pay,ml.Effective_date,(ml.Loan_Amt-IFNULL((SELECT SUM(r.principal) FROM loan_repayment r WHERE r.Loan_no=ml.Loan_no),0)) AS Remaining FROM member_loans ml WHERE ml.SNo=%s AND (ml.Status IS NULL OR ml.Status NOT IN ('Repaid','Reversed')) AND (ml.Effective_date IS NULL OR ml.Effective_date<=%s)"""
CHECK_LOAN_EXISTS = """
    SELECT 1
    FROM member_loans
    WHERE Loan_no = %s
    LIMIT 1
"""
GET_LOANS_MAX_NUMBER = """
    SELECT COALESCE(
        MAX(CAST(SUBSTRING(Loan_no, 4) AS UNSIGNED)),
        0
    ) AS max_no
    FROM member_loans
    WHERE Loan_no LIKE 'LON%'
"""
# queries/loan_queries.py


# queries/loan_queries.py


class LoanQueries:
    """
    SQL queries used by the loan module.

    This file contains SQL only.
    Database connections and business logic belong in LoanService.
    """

    # ============================================================
    # LOAN LISTING
    # ============================================================

    GET_LOANS_BY_DATE = """
        SELECT
            l.Loan_no,
            l.SNo,
            m.name AS member_name,
            l.Loan_Amt,
            l.Total_Payable,
            l.Loan_Date,
            l.Effective_date,
            l.Loan_type,
            l.Int_rate,
            l.Instalments,
            l.Monthly_pay,
            l.Expected_end_Date,
            l.Status,
            l.account,
            l.Bank,
            l.folio_no,
            l.p_roll_no,
            l.posted_by
        FROM member_loans l
        LEFT JOIN memberinfo m
            ON l.SNo = m.sno
        WHERE
            (l.Status IS NULL OR l.Status <> 'Closed')
            AND l.Loan_Date BETWEEN %s AND %s
        ORDER BY l.Loan_Date DESC, l.Loan_no DESC
    """

    GET_ALL_LOANS = """
        SELECT
            l.Loan_no,
            l.SNo,
            m.name AS member_name,
            l.Loan_Amt,
            l.Total_Payable,
            l.Loan_Date,
            l.Effective_date,
            l.Loan_type,
            l.Int_rate,
            l.Instalments,
            l.Monthly_pay,
            l.Expected_end_Date,
            l.Status,
            l.account,
            l.Bank,
            l.folio_no,
            l.p_roll_no,
            l.posted_by
        FROM member_loans l
        LEFT JOIN memberinfo m
            ON l.SNo = m.sno
        ORDER BY l.Loan_Date DESC, l.Loan_no DESC
    """

    # ============================================================
    # SEARCH
    # ============================================================

    SEARCH_LOANS = """
        SELECT
            l.Loan_no,
            l.SNo,
            m.name AS member_name,
            l.Loan_Amt,
            l.Total_Payable,
            l.Loan_Date,
            l.Effective_date,
            l.Loan_type,
            l.Int_rate,
            l.Instalments,
            l.Monthly_pay,
            l.Expected_end_Date,
            l.Status,
            l.account,
            l.Bank,
            l.folio_no,
            l.p_roll_no,
            l.posted_by
        FROM member_loans l
        LEFT JOIN memberinfo m
            ON l.SNo = m.sno
        WHERE
            l.Loan_no LIKE %s
            OR l.SNo LIKE %s
            OR m.name LIKE %s
        ORDER BY l.Loan_Date DESC, l.Loan_no DESC
    """

    SEARCH_LOANS_BY_DATE = """
        SELECT
            l.Loan_no,
            l.SNo,
            m.name AS member_name,
            l.Loan_Amt,
            l.Total_Payable,
            l.Loan_Date,
            l.Effective_date,
            l.Loan_type,
            l.Int_rate,
            l.Instalments,
            l.Monthly_pay,
            l.Expected_end_Date,
            l.Status,
            l.account,
            l.Bank,
            l.folio_no,
            l.p_roll_no,
            l.posted_by
        FROM member_loans l
        LEFT JOIN memberinfo m
            ON l.SNo = m.sno
        WHERE
            (
                l.Loan_no LIKE %s
                OR l.SNo LIKE %s
                OR m.name LIKE %s
            )
            AND l.Loan_Date BETWEEN %s AND %s
        ORDER BY l.Loan_Date DESC, l.Loan_no DESC
    """

    # ============================================================
    # SINGLE LOAN
    # ============================================================

    GET_LOAN_BY_NO = """
        SELECT
            l.*,
            m.name AS member_name,
            m.phone AS member_phone,
            m.email AS member_email
        FROM member_loans l
        LEFT JOIN memberinfo m
            ON l.SNo = m.sno
        WHERE l.Loan_no = %s
        LIMIT 1
    """

    # ============================================================
    # LOAN REPAYMENTS
    # ============================================================

    GET_LOAN_REPAYMENTS = """
        SELECT
            repayment_id,
            category,
            Description,
            Loan_no,
            repayment_date,
            SNo,
            payment_amount,
            principal,
            loan_interest,
            remaining_balance,
            account,
            Bank,
            folio_no,
            status,
            posted_by
        FROM loan_repayment
        WHERE Loan_no = %s
        ORDER BY repayment_date ASC, repayment_id ASC
    """

    GET_LOAN_TOTAL_REPAID = """
        SELECT
            COALESCE(SUM(payment_amount), 0) AS total_repaid,
            COALESCE(SUM(principal), 0) AS principal_repaid,
            COALESCE(SUM(loan_interest), 0) AS interest_repaid
        FROM loan_repayment
        WHERE Loan_no = %s
    """

    # ============================================================
    # GUARANTORS
    # ============================================================

    GET_LOAN_GUARANTORS = """
        SELECT
            g.g_id,
            g.Dated,
            g.Loan_no,
            g.Guarantor_SNo,
            m.name AS guarantor_name,
            m.phone AS guarantor_phone,
            g.Guaranteed_Amount,
            g.Relieved,
            g.Percentage
        FROM loan_guarantor g
        LEFT JOIN memberinfo m
            ON g.Guarantor_SNo = m.sno
        WHERE g.Loan_no = %s
        ORDER BY g.g_id
    """

    # ============================================================
    # LOAN TYPES
    # ============================================================

    GET_LOAN_TYPES = """
        SELECT
            id,
            loan_type,
            interest_rate
        FROM loan_types
        ORDER BY loan_type
    """

    GET_LOAN_TYPE_BY_ID = """
        SELECT
            id,
            loan_type,
            interest_rate
        FROM loan_types
        WHERE id = %s
        LIMIT 1
    """

    # ============================================================
    # LOAN STATUS
    # ============================================================

    UPDATE_LOAN_STATUS = """
        UPDATE member_loans
        SET Status = %s
        WHERE Loan_no = %s
    """

    # ============================================================
    # REVERSAL
    # ============================================================

    GET_LOAN_FOR_REVERSAL = """
        SELECT
            Loan_no,
            SNo,
            Loan_Amt,
            Total_Payable,
            Status
        FROM member_loans
        WHERE Loan_no = %s
        FOR UPDATE
    """

    INSERT_REVERSAL_LOG = """
        INSERT INTO loan_reversal_log
        (
            Loan_no,
            reversed_by,
            reason
        )
        VALUES
        (
            %s,
            %s,
            %s
        )
    """

    INSERT_REVERSED_LOAN = """
        INSERT INTO reversed_loans
        (
            loan_no,
            reason,
            reversed_by,
            reversed_at
        )
        VALUES
        (
            %s,
            %s,
            %s,
            NOW()
        )
    """

    MARK_LOAN_REVERSED = """
        UPDATE member_loans
        SET
            Status = 'Reversed',
            reversal_reason = %s,
            reversed_on = NOW()
        WHERE Loan_no = %s
    """
