def format_with_commas(value):
    try:
        # Remove any existing commas first
        num = float(str(value).replace(",", ""))
        return "{:,.2f}".format(num)
    except ValueError:
        return value  # if not numeric, just return as-is


def get_all_members():
    conn = get_connection()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute("SELECT SNo, Name FROM member_contact_info")
            return cursor.fetchall()
    finally:
        conn.close()


def on_cancel(self):
    parent = self.parent()
    # If it’s inside an MDI subwindow, close the subwindow instead
    if parent and isinstance(parent, QMdiSubWindow):
        parent.close()
    else:
        self.close()


def generate_schedule(rate, nper, pv):
    balance = pv
    r = rate / 100
    payment = float(calculate_monthly_payment(rate, nper, pv))

    schedule = []

    for month in range(1, nper + 1):
        interest = balance * r
        principal = payment - interest
        balance -= principal

        schedule.append(
            {
                "month": month,
                "payment": payment,
                "interest": interest,
                "principal": principal,
                "balance": balance,
            }
        )

    return schedule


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


def get_active_loan_count(self, sno, conn):

    with conn.cursor() as cursor:
        cursor.execute(
            """
                SELECT COUNT(*) AS cnt
                FROM member_loans ml
                WHERE ml.SNo = %s
                AND (
                        ml.Total_Payable
                        - IFNULL(
                            (SELECT SUM(payment_amount)
                            FROM loan_repayment r
                            WHERE r.Loan_no = ml.Loan_no),
                            0
                        )
                    ) > 0
            """,
            (sno,),
        )
        return cursor.fetchone()["cnt"]


def has_overdue_unpaid_loans(self, sno, conn):
    try:

        with conn.cursor() as cursor:
            cursor.execute(
                """
                    SELECT COUNT(*) FROM member_loans
                    WHERE SNo = %s
                    AND (status != 'Repaid' OR status IS NULL)
                    AND (Expected_end_Date < NOW() )
                """,
                (sno,),
            )
            row = cursor.fetchone()
            return int(row[0]) > 0
    except Exception as e:
        print("Overdue-loan check failed:", e)  # or just remove this line
