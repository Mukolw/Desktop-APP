"""Loan service layer: business rules, calculations and transactions."""

import traceback
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from db_connection_b2k import get_connection
from queries import loan_queries as q
from services.posting_service import (
    save_contribution_and_cashbook,
    post_double_entry,
    generate_tr_no,
)
import re, bcrypt
from services.ledger_service import LedgerService
from queries.member_query import MemberQueries

# services/loan_service.py

from queries.loan_queries import LoanQueries


def _one(conn, sql, params=()):
    with conn.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchone()


def _all(conn, sql, params=()):
    with conn.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def get_loan_types():
    print("Loan Types Called")
    conn = get_connection()
    try:
        return _all(conn, q.GET_LOAN_TYPES)
    finally:
        conn.close()


def get_member_totals(sno):
    print("Member Totals Called")
    print("--- Member Totals sno CALLED FROM ---")
    traceback.print_stack(limit=3)
    conn = get_connection()
    try:
        c = _one(conn, q.GET_MEMBER_CONTRIBUTIONS, (sno,))
        b = _one(conn, q.GET_MEMBER_LOAN_BALANCE, (sno,))
        g = _one(conn, q.GET_MEMBER_GUARANTEED, (sno,))
        return {
            "contributions": float((c or {}).get("total_contrib") or 0),
            "loan_balance": float((b or {}).get("loan_balance") or 0),
            "guaranteed": float((g or {}).get("total_guaranteed") or 0),
        }
    finally:
        conn.close()


def get_member_contributions(sno):
    print("Member Contribution Callled")
    conn = get_connection()
    try:
        r = _one(conn, q.GET_MEMBER_CONTRIBUTIONS, (sno,))
        return float((r or {}).get("total_contrib") or 0)
    finally:
        conn.close()


def get_member_loan_summary(conn, sno):
    return _one(conn, q.GET_MEMBER_SUMMARY, (sno,))


def generate_new_loan_no(conn=None):
    print("New loan no Generated")
    own = conn is None
    conn = conn or get_connection()
    try:
        row = _one(conn, q.GET_LAST_LOAN)
        n = 0
        if row and row.get("max_no"):
            try:
                n = int(str(row["max_no"])[3:])
            except (ValueError, TypeError):
                pass
        return f"LON{n+1:06d}"
    finally:
        if own:
            conn.close()


def generate_repayment_id():
    print("Loan no Generated")
    conn = get_connection()
    try:
        r = _one(conn, q.GET_LAST_REPAYMENT)
        return f"LRP-{int((r or {}).get('mx') or 0)+1:07d}"
    finally:
        conn.close()


def calculate_monthly_payment(rate, nper, pv):
    print("Monthly Payment Calculated")
    rate = Decimal(str(rate))
    nper = int(nper)
    pv = Decimal(str(pv))
    if nper <= 0 or pv <= 0:
        return Decimal("0.00")
    monthly = rate / Decimal("100")
    if monthly == 0:
        return (pv / Decimal(nper)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return (
        pv * monthly / (Decimal(1) - (Decimal(1) + monthly) ** Decimal(-nper))
    ).quantize(Decimal("0.01"), ROUND_HALF_UP)


def save_new_loan(data, current_user=None, conn=None):
    own = conn is None
    conn = conn or get_connection()
    try:
        summary = get_member_loan_summary(conn, data["SNo"])
        if not summary:
            raise ValueError("Member not found.")
        contrib = float(summary.get("contributions") or 0)
        active = int(summary.get("active_loans") or 0)
        status = (summary.get("status") or "").strip().lower()
        maturity = summary.get("maturity_date")
        if (
            data["Loan_type"].strip().lower() != "okoa"
            and status != "active"
            and (not maturity or maturity > date.today())
        ):
            raise ValueError(
                f"Membership has not matured. Matures on {maturity or 'N/A'}."
            )
        if active >= 10:
            raise ValueError("Maximum active loans reached.")
        multiplier = 1.0
        try:
            from services.posting_service import get_contribution_multiplier

            multiplier = float(get_contribution_multiplier(conn))
        except Exception:
            multiplier = 0.0
        requested = float(data["Loan_Amt"])
        guaranteed = sum(float(g["amount"]) for g in data.get("Guarantors", []))
        if requested > multiplier * contrib:
            raise ValueError(f"Maximum allowed: {multiplier*contrib:,.2f}")
        if data.get("use_guarantors") and requested > (contrib + guaranteed):
            raise ValueError("Insufficient guarantor coverage.")
        monthly = calculate_monthly_payment(
            data["Int_rate"], data["Instalments"], data["Loan_Amt"]
        )
        total = monthly * int(data["Instalments"])
        avg = (
            Decimal(str(data["Loan_Amt"])) / Decimal(str(data["Instalments"]))
        ).quantize(Decimal("0.01"), ROUND_HALF_UP)
        data.update(
            Monthly_pay=float(monthly),
            Total_Payable=float(total),
            instalment_avg=float(avg),
        )
        ledgers = LedgerService.load_ledgers(conn)
        mode = data["Mode"]
        bank = data["Bank"]
        # Determine credit ledger name based on Mode
        if mode == "Cash":
            credit_ledger_name = "PETTY CASH"
        elif mode == "Bank":
            credit_ledger_name = bank
        else:
            credit_ledger_name = "Suspense"

        # Resolve ledger IDs directly
        credit = LedgerService.get_ledger_id(conn, credit_ledger_name)
        debit = LedgerService.get_ledger_id(conn, "Loans Receivable")

        if not debit or not credit:
            raise ValueError("Missing ledger mapping.")
        posted_by = (current_user or {}).get("username")
        with conn.cursor() as cursor:
            cursor.execute(
                q.INSERT_LOAN,
                (
                    data["Loan_no"],
                    data["SNo"],
                    data["Loan_Date"],
                    data["Effective_date"],
                    data["Loan_type"],
                    data["Loan_Amt"],
                    data["Int_rate"],
                    data["Instalments"],
                    data["Monthly_pay"],
                    data["Total_Payable"],
                    data["Expected_end_Date"],
                    "Pending",
                    mode,
                    bank,
                    data["Folio_no"],
                    data["instalment_avg"],
                    posted_by,
                ),
            )
            if data.get("Guarantors"):
                cursor.executemany(
                    q.INSERT_GUARANTORS,
                    [
                        (
                            data["Loan_no"],
                            g["sno"],
                            g["amount"],
                            g.get("relieved", 0),
                            g.get("percentage", 0),
                        )
                        for g in data["Guarantors"]
                    ],
                )
        post_double_entry(
            conn=conn,
            date=data["Loan_Date"],
            amount=data["Loan_Amt"],
            debit_ledger=debit,
            credit_ledger=credit,
            source_table="member_loans",
            source_id=data["Loan_no"],
            description=f"Loan {data['SNo']} ({data['Loan_no']})",
            folio_no=data["Folio_no"],
            mode=mode,
            bank_name=bank,
            member_no=data["SNo"],
        )
        if own:
            conn.commit()
        return data
    except Exception:
        if own:
            conn.rollback()
        raise
    finally:
        if own:
            conn.close()


def import_loans(
    loans,
    current_user=None,
    credit_ledger_id=None,
    credit_ledger_name=None,
    conn=None,
):
    """
    Import multiple loans in one transaction.

    The UI supplies prepared loan dictionaries.
    This service handles:
        - duplicate checking
        - loan number generation
        - loan calculations
        - member validation
        - loan insertion
        - double-entry posting
        - payroll update
        - transaction management
    """

    own = conn is None
    conn = conn or get_connection()

    inserted = 0
    skipped = 0
    errors = []

    try:
        posted_by = (current_user or {}).get("username")

        if not credit_ledger_id:
            raise ValueError("Credit ledger has not been selected.")

        # --------------------------------------------------
        # Get starting loan number
        # --------------------------------------------------

        with conn.cursor() as cursor:
            cursor.execute(q.GET_LOANS_MAX_NUMBER)
            row = cursor.fetchone()

        max_no = int(row["max_no"] or 0)
        next_seq = max_no + 1

        # --------------------------------------------------
        # Transaction
        # --------------------------------------------------

        conn.begin()

        for loan in loans:

            try:
                sno = str(loan["sno"]).strip()

                if not sno:
                    raise ValueError("Empty member number.")

                # --------------------------------------------------
                # Loan number
                # --------------------------------------------------

                loan_no = str(loan.get("loan_no") or "").strip()

                if not loan_no:
                    loan_no = f"LON{next_seq:06d}"
                    next_seq += 1

                # --------------------------------------------------
                # Duplicate check
                # --------------------------------------------------

                with conn.cursor() as cursor:
                    cursor.execute(
                        q.CHECK_LOAN_EXISTS,
                        (loan_no,),
                    )

                    if cursor.fetchone():
                        skipped += 1
                        continue

                # --------------------------------------------------
                # Values
                # --------------------------------------------------

                loan_amt = float(loan["loan_amt"])
                int_rate = float(loan["int_rate"])
                instalments = int(loan["instalments"])

                if loan_amt <= 0:
                    raise ValueError("Loan amount must be greater than zero.")

                if instalments <= 0:
                    raise ValueError("Instalments must be greater than zero.")

                loan_date = loan["loan_date"]
                effective_date = loan["effective_date"]
                expected_end_date = loan["expected_end_date"]

                loan_type = loan.get("loan_type") or ""
                folio_no = (loan.get("folio_no") or "CASH").strip().upper()
                account = loan.get("account") or "Cash"
                bank = loan.get("bank")

                # --------------------------------------------------
                # Calculate repayment values
                # --------------------------------------------------

                monthly_pay = calculate_monthly_payment(
                    int_rate,
                    instalments,
                    loan_amt,
                )

                monthly_pay = float(round(monthly_pay, 2))

                total_payable = float(
                    round(
                        monthly_pay * instalments,
                        2,
                    )
                )

                instalment_avg = loan.get("instalment_avg")

                if instalment_avg is None:
                    instalment_avg = round(
                        loan_amt / instalments,
                        2,
                    )

                # --------------------------------------------------
                # Insert loan
                # --------------------------------------------------

                with conn.cursor() as cursor:
                    cursor.execute(
                        q.INSERT_LOAN,
                        (
                            loan_no,
                            sno,
                            loan_date,
                            effective_date,
                            loan_type,
                            loan_amt,
                            int_rate,
                            instalments,
                            monthly_pay,
                            total_payable,
                            expected_end_date,
                            "Pending",
                            account,
                            bank,
                            folio_no,
                            # loan.get("p_roll_no") or "",
                            float(instalment_avg),
                            posted_by,
                        ),
                    )

                inserted += 1

                # --------------------------------------------------
                # Double entry
                # --------------------------------------------------

                debit_ledger = LedgerService.get_ledger_id(
                    conn,
                    "Loans Receivable",
                )

                if not debit_ledger:
                    raise ValueError("Loans Receivable ledger is missing.")

                if not credit_ledger_id:
                    raise ValueError("Credit ledger is missing.")

                post_double_entry(
                    conn=conn,
                    date=loan_date,
                    amount=loan_amt,
                    debit_ledger=debit_ledger,
                    credit_ledger=credit_ledger_id,
                    source_table="member_loans",
                    source_id=loan_no,
                    description=f"Loan disbursement {sno} ({loan_no})",
                    folio_no=folio_no,
                    mode=account,
                    bank_name=bank,
                    member_no=sno,
                )

                # --------------------------------------------------
                # Payroll update
                # --------------------------------------------------

                payroll = str(loan.get("p_roll_no") or "").strip()

                if payroll:

                    with conn.cursor() as cursor:
                        cursor.execute(
                            MemberQueries.GET_MEMBER_BY_SNO,
                            (sno,),
                        )

                        member = cursor.fetchone()

                        if member:
                            existing_payroll = member.get("payroll") or ""

                            if not existing_payroll or existing_payroll != payroll:
                                cursor.execute(
                                    MemberQueries.UPDATE_MEMBER_PAYROLL,
                                    (
                                        payroll,
                                        sno,
                                    ),
                                )

                            member_name = (loan.get("member_name") or "").strip()

                            existing_name = (member.get("name") or "").strip()

                            if (
                                member_name
                                and existing_name
                                and member_name.lower() not in existing_name.lower()
                            ):
                                errors.append(
                                    f"SNo {sno}: file name "
                                    f"'{member_name}' does not match "
                                    f"DB name '{existing_name}'"
                                )

                        else:
                            errors.append(
                                f"SNo {sno}: member record " f"not found in memberinfo"
                            )

            except Exception as row_error:
                trace = traceback.format_exc()

                error_message = (
                    f"{loan.get('loan_no') or loan.get('sno')}: "
                    f"{type(row_error).__name__}: {row_error}"
                )

                errors.append(error_message)

                print("\n" + "=" * 100, flush=True)
                print("LOAN IMPORT ROW ERROR", flush=True)
                print("=" * 100, flush=True)
                print(f"Loan: {loan!r}", flush=True)
                print(f"Error: {type(row_error).__name__}: {row_error}", flush=True)
                print("TRACEBACK:", flush=True)
                print(trace, flush=True)
                print("=" * 100, flush=True)

                # TEMPORARILY use this while debugging
                raise

        # --------------------------------------------------
        # Commit
        # --------------------------------------------------

        if own:
            conn.commit()
        else:
            conn.commit()

        return {
            "inserted": inserted,
            "skipped": skipped,
            "errors": errors,
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        if own:
            conn.close()


def get_all_pending_loans(conn, sno, as_of_date=None):
    print("Pending Loans Called")
    as_of_date = as_of_date or date.today()
    as_of_date = as_of_date.date() if isinstance(as_of_date, datetime) else as_of_date
    rows = _all(conn, q.GET_PENDING_LOANS, (sno, as_of_date))
    out = []
    for r in rows:
        rem = Decimal(str(r.get("Remaining") or 0))
        if rem > 0:
            out.append(
                {
                    "Loan_no": r["Loan_no"],
                    "Loan_Amt": Decimal(str(r["Loan_Amt"] or 0)),
                    "Remaining": rem,
                    "Monthly_pay": Decimal(str(r.get("Monthly_pay") or 0)),
                    "Int_rate": float(r.get("Int_rate") or 0),
                    "Effective_date": r.get("Effective_date"),
                }
            )
    return out


def update_guarantors_and_loan_status(
    cursor, loan_no, principal_portion, total_payable
):
    cursor.execute(q.GET_GUARANTORS, (loan_no,))
    guarantors = cursor.fetchall()
    if guarantors:
        total = sum(Decimal(str(g["Guaranteed_Amount"] or 0)) for g in guarantors)
        if total > 0:
            for g in guarantors:
                amt = Decimal(str(g.get("Guaranteed_Amount") or 0))
                relieved = Decimal(str(g.get("Relieved") or 0))
                release = min(
                    (principal_portion * (amt / total)).quantize(
                        Decimal("0.01"), ROUND_HALF_UP
                    ),
                    max(Decimal("0"), amt - relieved),
                )
                if release > 0:
                    cursor.execute(
                        q.UPDATE_GUARANTOR_RELIEVED,
                        (str(relieved + release), g["g_id"]),
                    )
    cursor.execute(q.GET_TOTAL_PAID, (loan_no,))
    paid = Decimal(str(cursor.fetchone().get("total_paid") or 0))
    if paid >= Decimal(str(total_payable)):
        cursor.execute(q.UPDATE_LOAN_REPAID, (loan_no,))


def save_loan_repayment(
    conn,
    trans_no,
    repayment_id,
    date_str,
    sno,
    account,
    folio_no,
    loan_no,
    amount,
    cursor=None,
    bank_name=None,
    loan_interest=None,
    debit_ledger_id=None,
    description=None,
    category=None,
    posted_by=None,
    ledger_map=None,
):
    if conn is None:
        raise ValueError("Database connection (conn) was not provided")
    try:
        with conn.cursor() as cursor:
            if ledger_map is None:
                ledger_map = {
                    r["ledger_name"].strip().upper(): r["ledger_id"]
                    for r in _all(conn, q.GET_LEDGER_MAP)
                }
            loan = _one(conn, q.GET_LOAN_MASTER, (loan_no,))
            if not loan:
                raise ValueError("Loan not found.")
            loan_amt = Decimal(str(loan["Loan_Amt"]))
            rate = Decimal(str(loan["Int_rate"]))
            total_payable = Decimal(str(loan["Total_Payable"] or 0))
            avg = Decimal(str(loan["instalment_avg"] or 0))
            stats = _one(conn, q.GET_REPAYMENT_STATS, (loan_no,))
            idx = int(stats.get("total_payments") or 0)
            principal_paid = Decimal(str(stats.get("actual_repaid") or 0))
            remaining = (loan_amt - principal_paid).quantize(Decimal(".01"))
            interest_base = max(Decimal("0"), loan_amt - (avg * Decimal(idx)))
            interest = (interest_base * (rate / Decimal("100"))).quantize(
                Decimal(".01"), ROUND_HALF_UP
            )
            principal_repaid = Decimal(
                str(
                    (_one(conn, q.GET_TOTAL_PRINCIPAL_REPAID, (loan_no,)) or {}).get(
                        "total_principal_repaid"
                    )
                    or 0
                )
            )
            remaining = (loan_amt - principal_repaid).quantize(
                Decimal(".01"), ROUND_HALF_UP
            )
            payment = Decimal(str(amount)).quantize(Decimal(".01"), ROUND_HALF_UP)
            if payment <= 0:
                raise ValueError("Payment must be greater than zero.")
            if remaining <= 0:
                raise ValueError("Loan already fully repaid.")
            if payment < interest:
                raise ValueError(
                    f"Payment ({payment}) is less than interest due ({interest})."
                )
            principal = min(
                (payment - interest).quantize(Decimal(".01"), ROUND_HALF_UP), remaining
            )
            after = (remaining - principal).quantize(Decimal(".01"), ROUND_HALF_UP)
            excess = max(Decimal("0"), payment - interest - principal)
            cursor.execute(
                q.INSERT_REPAYMENT,
                (
                    repayment_id,
                    category or "Loan Repay",
                    description or f"Loan-Repay({loan_no})",
                    loan_no,
                    date_str,
                    sno,
                    float(principal + interest),
                    float(principal),
                    float(interest),
                    float(after),
                    account,
                    bank_name,
                    folio_no,
                    posted_by,
                ),
            )
            if debit_ledger_id:
                debit = debit_ledger_id
                mode = account
                bank_post = bank_name
            elif account == "Cash":
                debit = ledger_map.get("PETTY CASH")
                mode = account
                bank_post = None
            elif account == "Bank":
                if not bank_name:
                    raise ValueError("bank_name is required for Bank account")
                debit = ledger_map.get(bank_name.strip().upper())
                mode = account
                bank_post = bank_name
                if not debit:
                    raise ValueError(f"Bank ledger '{bank_name}' not found")
            elif account == "Suspense":
                debit = ledger_map.get("Suspense")
                mode = account
                bank_post = None
            else:
                raise ValueError("Invalid account type.")
            loans = ledger_map.get("LOANS RECEIVABLE")
            interest_ledger = ledger_map.get("INTEREST INCOME")
            if principal > 0:
                if not loans:
                    raise ValueError("LOANS RECEIVABLE ledger not found")
                post_double_entry(
                    conn=conn,
                    date=date_str,
                    amount=float(principal),
                    debit_ledger=debit,
                    credit_ledger=loans,
                    source_table="loan_repayment",
                    source_id=repayment_id,
                    description=f"Loan-Repay({loan_no})",
                    folio_no=folio_no,
                    mode=mode,
                    bank_name=bank_post,
                    member_no=sno,
                    remarks="principal",
                )
            if interest > 0:
                if not interest_ledger:
                    raise ValueError("INTEREST INCOME ledger not found")
                post_double_entry(
                    conn=conn,
                    date=date_str,
                    amount=float(interest),
                    debit_ledger=debit,
                    credit_ledger=interest_ledger,
                    source_table="loan_repayment",
                    source_id=repayment_id,
                    description=f"Interest({loan_no})",
                    folio_no=folio_no,
                    mode=mode,
                    bank_name=bank_post,
                    member_no=sno,
                    remarks="interest",
                )
            if excess > 0:
                save_contribution_and_cashbook(
                    conn=conn,
                    trans_no=generate_tr_no(conn),
                    date_str=date_str,
                    sno=sno,
                    account_ui=account,
                    folio_no=folio_no,
                    amount=float(excess),
                    description=f"Contribution (excess from loan {loan_no})",
                    bank_name=bank_post,
                    mode=mode,
                    ledger_name="Contribution",
                    category="Contribution",
                    posted_by=posted_by,
                )
            update_guarantors_and_loan_status(cursor, loan_no, principal, total_payable)
            cursor.execute(q.GET_TOTAL_PAID, (loan_no,))
            paid = Decimal(str(cursor.fetchone().get("total_paid") or 0))
            cursor.execute(
                q.UPDATE_LOAN_CLOSED if paid >= total_payable else q.UPDATE_LOAN_ACTIVE,
                (loan_no,),
            )
        return True
    except Exception as e:
        raise Exception(f"Loan Repay save failed: {e}") from e


def save_loan_offset(
    repayment_id,
    date_str,
    sno,
    account,
    folio_no,
    loan_no,
    amount,
    bank_name=None,
    description=None,
    category=None,
    conn=None,
    posted_by=None,
):
    own = conn is None
    conn = conn or get_connection()
    try:
        if own:
            conn.begin()
        with conn.cursor() as cursor:
            row = _one(conn, q.GET_OFFSET_LOAN, (loan_no,))
            if not row:
                raise ValueError(f"Loan {loan_no} not found.")
            loan_amt = Decimal(str(row["Loan_Amt"]))
            rate = Decimal(str(row.get("Int_rate") or 0)) / Decimal("100")
            paid = Decimal(
                str(
                    (_one(conn, q.GET_OFFSET_PRINCIPAL, (loan_no,)) or {}).get(
                        "total_principal"
                    )
                    or 0
                )
            )
            remaining = (loan_amt - paid).quantize(Decimal(".01"))
            if remaining <= 0:
                raise ValueError("Loan already cleared.")
            payment = Decimal(str(amount)).quantize(Decimal(".01"))
            count = int(
                (_one(conn, q.GET_REPAYMENT_COUNT, (loan_no,)) or {}).get("cnt") or 0
            )
            interest = (
                (remaining * rate).quantize(Decimal(".01"))
                if count == 0
                else Decimal("0")
            )
            due = remaining + interest
            excess = max(Decimal("0"), payment - due)
            deficit = max(Decimal("0"), due - payment)
            cash_used = min(payment, due)
            cursor.execute(
                q.INSERT_REPAYMENT,
                (
                    repayment_id,
                    category or "Loan Offset",
                    description or "Loan Offset",
                    loan_no,
                    date_str,
                    sno,
                    float(due),
                    float(remaining),
                    float(interest),
                    0.0,
                    account,
                    bank_name,
                    folio_no,
                    posted_by,
                ),
            )

            def ledger(name):
                x = LedgerService.get_ledger_id(conn, name)
                if not x:
                    raise ValueError(f"Missing ledger: {name}")
                return x

            loans = ledger("Loans Receivable")
            interest_l = ledger("Interest Income")
            contrib_l = ledger("Contribution")
            if account == "Cash":
                cash_l = ledger("PETTY CASH")
                bank_post = None
            elif account == "Bank":
                cash_l = ledger(bank_name)
                bank_post = bank_name
            else:
                cash_l = None
                bank_post = None
            if cash_used > 0 and cash_l:
                post_double_entry(
                    date=date_str,
                    amount=float(min(cash_used, remaining)),
                    debit_ledger=cash_l,
                    credit_ledger=loans,
                    source_table="loan_repayment",
                    source_id=repayment_id,
                    description=f"Loan Offset {loan_no}",
                    folio_no=folio_no,
                    mode=account,
                    bank_name=bank_post,
                    member_no=sno,
                    conn=conn,
                )
                if interest > 0:
                    post_double_entry(
                        date=date_str,
                        amount=float(interest),
                        debit_ledger=cash_l,
                        credit_ledger=interest_l,
                        source_table="loan_repayment",
                        source_id=repayment_id,
                        description=f"Loan Interest {loan_no}",
                        folio_no=folio_no,
                        mode=account,
                        bank_name=bank_post,
                        member_no=sno,
                        conn=conn,
                    )
            if deficit > 0:
                principal_def = min(deficit, remaining)
                post_double_entry(
                    date=date_str,
                    amount=float(principal_def),
                    debit_ledger=contrib_l,
                    credit_ledger=loans,
                    source_table="loan_repayment",
                    source_id=repayment_id,
                    description=f"Loan deficit offset {loan_no}",
                    folio_no=folio_no,
                    mode="Journal",
                    bank_name=None,
                    member_no=sno,
                    conn=conn,
                )
                interest_def = deficit - principal_def
                if interest_def > 0:
                    post_double_entry(
                        date=date_str,
                        amount=float(interest_def),
                        debit_ledger=contrib_l,
                        credit_ledger=interest_l,
                        source_table="loan_repayment",
                        source_id=repayment_id,
                        description=f"Interest deficit offset {loan_no}",
                        folio_no=folio_no,
                        mode="Journal",
                        bank_name=None,
                        member_no=sno,
                        conn=conn,
                    )
            if excess > 0:
                post_double_entry(
                    date=date_str,
                    amount=float(excess),
                    debit_ledger=cash_l,
                    credit_ledger=contrib_l,
                    source_table="loan_repayment",
                    source_id=repayment_id,
                    description=f"Excess to contribution {loan_no}",
                    folio_no=folio_no,
                    mode=account,
                    bank_name=bank_post,
                    member_no=sno,
                    conn=conn,
                )
            cursor.execute(q.CLOSE_LOAN, (loan_no,))
        if own:
            conn.commit()
        return True
    except Exception as e:
        if own:
            conn.rollback()
        raise Exception(f"Loan offset failed: {e}") from e
    finally:
        if own:
            conn.close()


def close_parent_subwindow(widget):
    parent = widget.parent()
    while parent:
        try:
            from PyQt5.QtWidgets import QMdiSubWindow

            if isinstance(parent, QMdiSubWindow):
                parent.close()
                return
        except ImportError:
            break
        parent = parent.parent()
    widget.close()


# services/loan_service.py


class LoanService:
    """
    Business/service layer for loans.

    The UI should never execute SQL directly.
    """

    # ============================================================
    # INTERNAL HELPERS
    # ============================================================

    @staticmethod
    def _fetch_all(query, params=None):
        conn = get_connection()
        try:
            return _all(conn, query, params)
        finally:
            conn.close()

    @staticmethod
    def _fetch_one(query, params=None):
        conn = get_connection()
        try:
            return _one(conn, query, params)
        finally:
            conn.close()

    @staticmethod
    def _execute(query, params=None, commit=True):
        conn = get_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(query, params or ())
                result = cursor.rowcount

            if commit:
                conn.commit()

            return result

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    # ============================================================
    # LOAN LISTING
    # ============================================================

    @classmethod
    def get_loans_by_date(cls, from_date, to_date):
        """
        Get non-closed loans between two dates.
        """
        return cls._fetch_all(
            LoanQueries.GET_LOANS_BY_DATE,
            (from_date, to_date),
        )

    @classmethod
    def get_all_loans(cls):
        """
        Get all loans.
        """
        return cls._fetch_all(LoanQueries.GET_ALL_LOANS)

    # ============================================================
    # SEARCH
    # ============================================================

    @classmethod
    def search_loans(cls, keyword, from_date=None, to_date=None):
        """
        Search loans by loan number, member number or member name.

        If dates are supplied, the search is restricted to that
        date range.
        """

        keyword = (keyword or "").strip()

        if not keyword:
            if from_date is not None and to_date is not None:
                return cls.get_loans_by_date(from_date, to_date)

            return cls.get_all_loans()

        search_value = f"%{keyword}%"

        if from_date is not None and to_date is not None:
            return cls._fetch_all(
                LoanQueries.SEARCH_LOANS_BY_DATE,
                (
                    search_value,
                    search_value,
                    search_value,
                    from_date,
                    to_date,
                ),
            )

        return cls._fetch_all(
            LoanQueries.SEARCH_LOANS,
            (
                search_value,
                search_value,
                search_value,
            ),
        )

    # ============================================================
    # SINGLE LOAN
    # ============================================================
    @classmethod
    def get_loan(cls, loan_no):
        if not loan_no:
            return None

        return cls._fetch_one(
            LoanQueries.GET_LOAN_BY_NO,
            (loan_no,),
        )

    # ============================================================
    # REPAYMENTS
    # ============================================================

    @classmethod
    def get_loan_repayments(cls, loan_no):
        if not loan_no:
            return []

        return cls._fetch_all(
            LoanQueries.GET_LOAN_REPAYMENTS,
            (loan_no,),
        )

    @classmethod
    def get_loan_repayment_summary(cls, loan_no):
        if not loan_no:
            return {
                "total_repaid": 0,
                "principal_repaid": 0,
                "interest_repaid": 0,
            }

        row = cls._fetch_one(
            LoanQueries.GET_LOAN_TOTAL_REPAID,
            (loan_no,),
        )

        if not row:
            return {
                "total_repaid": 0,
                "principal_repaid": 0,
                "interest_repaid": 0,
            }

        return row

    # ============================================================
    # GUARANTORS
    # ============================================================
    @classmethod
    def get_loan_guarantors(cls, loan_no):
        if not loan_no:
            return []

        return cls._fetch_all(
            LoanQueries.GET_LOAN_GUARANTORS,
            (loan_no,),
        )

    # ============================================================
    # LOAN TYPES
    # ============================================================

    @classmethod
    def get_loan_types(cls):
        return cls._fetch_all(LoanQueries.GET_LOAN_TYPES)

    @classmethod
    def get_loan_type(cls, loan_type_id):
        if not loan_type_id:
            return None

        return cls._fetch_one(
            LoanQueries.GET_LOAN_TYPE_BY_ID,
            (loan_type_id,),
        )

    # ============================================================
    # STATUS
    # ============================================================

    @classmethod
    def update_status(cls, loan_no, status):
        if not loan_no:
            raise ValueError("Loan number is required.")

        if not status:
            raise ValueError("Loan status is required.")

        return cls._execute(
            LoanQueries.UPDATE_LOAN_STATUS,
            (status, loan_no),
        )

    # ============================================================
    # ADMIN PASSWORD
    # ============================================================

    @classmethod
    def verify_admin_password(cls, identifier, password):
        """
        Verify a user's bcrypt password.

        identifier may be username or user_id.
        """

        if identifier is None or not password:
            return False

        identifier = str(identifier).strip()

        if not identifier:
            return False

        row = cls._fetch_one(
            LoanQueries.GET_USER_PASSWORD,
            (
                identifier,
                identifier,
            ),
        )

        if not row:
            return False

        if isinstance(row, dict):
            hashed_value = row.get("password_hash")
        else:
            try:
                hashed_value = row[0]
            except (IndexError, TypeError):
                hashed_value = None

        if not hashed_value:
            return False

        try:
            if isinstance(hashed_value, bytes):
                hashed = hashed_value
            else:
                value = str(hashed_value).strip()

                # Extract bcrypt hash if extra text accidentally exists.
                match = re.search(
                    r"\$2[aby]\$[0-9A-Za-z./]{53}",
                    value,
                )

                if match:
                    hashed = match.group(0).encode("utf-8")
                else:
                    hashed = value.encode("utf-8")

            plain = str(password).encode("utf-8")

            return bcrypt.checkpw(
                plain,
                hashed,
            )

        except Exception:
            return False

    # ============================================================
    # FIND USER
    # ============================================================

    @classmethod
    def get_user_by_username(cls, username):
        if not username:
            return None

        return cls._fetch_one(
            LoanQueries.GET_USER_BY_USERNAME,
            (username,),
        )

    @classmethod
    def get_user_by_id(cls, user_id):
        if not user_id:
            return None

        return cls._fetch_one(
            LoanQueries.GET_USER_BY_ID,
            (user_id,),
        )

    @classmethod
    def resolve_user_id(cls, username):
        """
        Resolve username to numeric user_id.
        """

        if not username:
            return None

        row = cls.get_user_by_username(username)

        if not row:
            return None

        if isinstance(row, dict):
            return row.get("user_id")

        try:
            return row[0]
        except (IndexError, TypeError):
            return None

    # ============================================================
    # REVERSAL
    # ============================================================

    @classmethod
    def get_loan_for_reversal(cls, loan_no):
        if not loan_no:
            return None

        return cls._fetch_one(
            LoanQueries.GET_LOAN_BY_NO,
            (loan_no,),
        )

    @classmethod
    def reverse_loan(cls, loan_no, reason, reversed_by):
        """
        Reverse a loan.

        This operation is transactional:
            1. Lock loan
            2. Validate current status
            3. Mark loan as Reversed
            4. Insert reversal log
            5. Insert reversed_loans record
            6. Commit
        """

        if not loan_no:
            raise ValueError("Loan number is required.")

        if not reason or not reason.strip():
            raise ValueError("A reversal reason is required.")

        if not reversed_by:
            raise ValueError("The user reversing the loan is required.")

        conn = get_connection()

        try:
            with conn.cursor() as cursor:

                # ------------------------------------------------
                # Lock loan
                # ------------------------------------------------

                cursor.execute(
                    LoanQueries.GET_LOAN_FOR_REVERSAL,
                    (loan_no,),
                )

                loan = cursor.fetchone()

                if not loan:
                    raise ValueError(f"Loan {loan_no} was not found.")

                if isinstance(loan, dict):
                    status = loan.get("Status")
                else:
                    status = None

                if status == "Reversed":
                    raise ValueError(f"Loan {loan_no} has already been reversed.")

                if status == "Closed":
                    raise ValueError(
                        f"Loan {loan_no} is closed and cannot be reversed."
                    )

                # ------------------------------------------------
                # Mark member_loans record
                # ------------------------------------------------

                cursor.execute(
                    LoanQueries.MARK_LOAN_REVERSED,
                    (
                        reason.strip(),
                        loan_no,
                    ),
                )

                # ------------------------------------------------
                # Reversal audit log
                # ------------------------------------------------

                cursor.execute(
                    LoanQueries.INSERT_REVERSAL_LOG,
                    (
                        loan_no,
                        str(reversed_by),
                        reason.strip(),
                    ),
                )

                # ------------------------------------------------
                # Reversed loans history
                # ------------------------------------------------

                cursor.execute(
                    LoanQueries.INSERT_REVERSED_LOAN,
                    (
                        loan_no,
                        reason.strip(),
                        str(reversed_by),
                    ),
                )

            conn.commit()

            return True

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()
