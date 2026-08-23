from typing import Any
import traceback
from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QSizePolicy,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QLabel,
    QFileDialog,
    QComboBox,
)
from PyQt5.QtCore import Qt

from db_connection_b2k import get_connection  # type: ignore
from services.loan_service import import_loans
from services.ledger_service import LedgerService
import os, calendar, pandas as pd
from typing import List, Optional
from datetime import date, datetime

DEFAULT_COLUMN_ALIASES = {
    # Primary keys expected in the new import format
    # Member no (SNo) variations
    "sno": [
        "sno",
        "s.no",
        "s no",
        "sn no",
        "member no",
        "member_no",
        "memberno",
        "memberno",
        "member",
    ],
    "loan_no": [
        "loan_no",
        "loan no",
        "loan number",
        "loan_number",
        "loanno",
        "loanno",
    ],
    "loan_date": ["loan_date", "loan date", "date", "disbursement_date"],
    "p_roll_no": [
        "p_roll_no",
        "p_roll",
        "payroll",
        "pay_roll_no",
        "p_rollno",
        "payroll_no",
    ],
    "member_name": ["member_name", "name", "member", "member name"],
    "amount": [
        "amount",
        "loan_amt",
        "loan amount",
        "loan_amount",
        "loanamt",
        "amount_ksh",
    ],
    "instalments": [
        "instalments",
        "installments",
        "period",
        "periods",
        "no of months",
        "no_of_months",
        "term",
        "nper",
    ],
    "int_rate": [
        "int_rate",
        "interest",
        "interest_rate",
        "rate",
        "interest %",
        "interest_percent",
    ],
    "loan_type": ["loan_type", "loan type", "type"],
    "folio_no": ["folio_no", "folio", "folio number", "folio_no.", "folio no"],
    "instalment_avg": [
        "instalment_avg",
        "instalments_average",
        "avg_instalment",
        "principal_avg",
    ],
}


def last_day_of_month(d: date) -> date:
    """Return the last day of the month for a datetime.date."""
    if d is None:
        return None
    # monthrange returns (weekday_of_first_day, number_of_days)
    last_day = calendar.monthrange(d.year, d.month)[1]
    return date(d.year, d.month, last_day)


def add_months(d: date, months: int) -> date:
    """Add `months` to date `d` and clamp day to last valid day of target month."""
    if d is None:
        return None
    total_month = d.month - 1 + months
    year = d.year + total_month // 12
    month = total_month % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _best_match_column(columns: List[str], aliases: List[str]) -> Optional[str]:
    """Return first column name from columns that matches any alias (case-insensitive)."""
    lowcols = {c.lower(): c for c in columns}
    for a in aliases:
        if a.lower() in lowcols:
            return lowcols[a.lower()]
    # fallback: try substring match
    for c in columns:
        cl = c.lower()
        for a in aliases:
            if a.lower().replace(" ", "") in cl.replace(" ", ""):
                return c
    return None


def _reserve_loan_numbers(cursor, count: int) -> int:
    """
    Reserve `count` sequential numbers using the single-row loan_sequence table.
    Returns first number in reserved range (inclusive). Must be called inside a transaction.
    Assumes the `loan_sequence` table exists (create it in Workbench using the provided SQL).
    """
    conn = get_connection()

    if count <= 0:
        return 0

    # Lock and read the single row
    cursor.execute("SELECT `last_val` FROM `loan_sequence` WHERE id = 1 FOR UPDATE")
    row = cursor.fetchone()
    if not row:
        # initialize with the reserved count
        cursor.execute(
            "INSERT INTO `loan_sequence` (id, `last_val`) VALUES (1, %s) "
            "ON DUPLICATE KEY UPDATE `last_val` = `last_val`",
            (count,),
        )
        return 1

    # row may be a dict or tuple depending on cursorclass — handle both
    try:
        current = int(row.get("last_val") or 0)
    except Exception:
        current = int(row[0] or 0)

    new = current + count
    cursor.execute("UPDATE `loan_sequence` SET `last_val` = %s WHERE id = 1", (new,))
    return current + 1


class LoanImportWidget(QWidget):
    """
    Simple import UI:
    - Select file (Excel/CSV/JSON)
    - Preview first N rows
    - Attempt to auto-map columns and validate required fields
    - Import rows into `member_loans` table (transactional)
    """

    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.setWindowTitle("Import Loans")
        self.setMinimumSize(890, 450)
        self.filepath = None
        self.df = None

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        top.setSpacing(10)

        self.file_label = QLabel("No file selected")
        self.file_label.setStyleSheet("font-weight: bold; color: #2c3e50;")
        top.addWidget(self.file_label)

        self.row_count_label = QLabel("")
        self.row_count_label.setStyleSheet("color: green; font-weight: bold;")
        top.addWidget(self.row_count_label)

        self.btn_select = QPushButton("Select File...")
        self.btn_select.clicked.connect(self.select_file)
        self.btn_select.setStyleSheet("background-color: #27ae60;")
        top.addWidget(self.btn_select)

        # Ledger
        self.ledger_combo = QComboBox()
        self.load_payment_ledgers()
        top.addStretch(1)
        top.addWidget(QLabel("Payment Ledger:"))
        top.addWidget(self.ledger_combo)

        # Format
        self.format_combo = QComboBox()
        self.format_combo.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.format_combo.addItems(["Auto-detect", "Excel", "CSV", "JSON"])
        top.addWidget(QLabel("Format:"))
        top.addWidget(self.format_combo)

        self.btn_import = QPushButton("Import to DB")
        self.btn_import.clicked.connect(self.import_to_db)
        self.btn_import.setEnabled(False)
        self.btn_import.setStyleSheet("""
            background-color: #e67e22;
            font-size: 13px;
            padding: 8px 14px;
        """)

        # top.addWidget(self.btn_preview)
        top.addWidget(self.btn_import)

        layout.addLayout(top)

        # Preview table
        self.preview_table = QTableWidget()
        self.preview_table.setColumnCount(0)
        self.preview_table.setRowCount(0)
        self.preview_table.setAlternatingRowColors(True)
        self.preview_table.setStyleSheet("""
            alternate-background-color: #f2f2f2;
            background-color: white;
        """)
        layout.addWidget(self.preview_table)

        self.setStyleSheet("""
        QWidget {
            background-color: #f5f6fa;
            font-size: 12px;
        }

        QLabel {
            color: #2c3e50;
        }

        QComboBox {
            padding: 4px;
            border: 1px solid #ccc;
            border-radius: 4px;
            background: white;
            min-width: 120px;
        }

        QPushButton {
            background-color: #3498db;
            color: white;
            padding: 6px 12px;
            border-radius: 5px;
            font-weight: bold;
        }

        QPushButton:hover {
            background-color: #2980b9;
        }

        QPushButton:disabled {
            background-color: #bdc3c7;
        }

        QTableWidget {
            background-color: white;
            border: 1px solid #ccc;
            gridline-color: #ecf0f1;
        }

        QHeaderView::section {
            background-color: #34495e;
            color: white;
            padding: 4px;
            border: none;
        }
        """)

    def load_payment_ledgers(self):
        """Load PETTY CASH, SUSPENSE and actual Bank ledgers."""

        self.ledger_combo.clear()

        try:
            conn = get_connection()

            try:
                ledgers = LedgerService.load_Payment_ledgers(conn)

                for row in ledgers:

                    if isinstance(row, dict):
                        ledger_id = row["ledger_id"]
                        ledger_name = row["ledger_name"]
                        category = row.get("category")
                    else:
                        ledger_id = row[0]
                        ledger_name = row[1]
                        category = row[2] if len(row) > 2 else None

                    ledger_name = str(ledger_name).strip()

                    # Only payment ledgers
                    is_payment_ledger = (
                        ledger_name.upper() in ("PETTY CASH", "SUSPENSE")
                        or str(category).strip().lower() == "bank"
                    )

                    if is_payment_ledger:
                        self.ledger_combo.addItem(
                            ledger_name,
                            ledger_id,
                        )

            finally:
                conn.close()

        except Exception as e:
            traceback.print_exc()

            QMessageBox.critical(
                self,
                "Ledger Error",
                f"Failed to load payment ledgers:\n\n" f"{type(e).__name__}: {e}",
            )

    def select_file(self):
        filt = "Excel Files (*.xlsx *.xls);;CSV Files (*.csv);;JSON Files (*.json);;All Files (*)"
        path, _ = QFileDialog.getOpenFileName(
            self, "Select loans file", os.path.expanduser("~"), filt
        )

        if not path:
            return

        self.filepath = path
        self.file_label.setText(os.path.basename(path))

        # Reset UI
        self.btn_import.setEnabled(False)
        self.preview_table.setRowCount(0)
        self.preview_table.setColumnCount(0)

        # 🔥 Automatically load + preview
        df = self._read_file_to_df()
        if df is None:
            return

        df.columns = [str(c) for c in df.columns]
        self.df = df

        self.row_count_label.setText(f"{len(df)} rows loaded")
        self.row_count_label.setStyleSheet("color: green; font-weight: bold;")

        # 🔥 Show preview immediately
        self._show_preview(df.head(200))

        # 🔥 Validate and enable import if OK
        if self._validate_auto_map(raise_on_fail=False):
            self.btn_import.setEnabled(True)
        else:
            self.btn_import.setEnabled(False)

    # def _read_file_to_df(self) -> Optional["pd.DataFrame"]:
    def _read_file_to_df(self) -> Optional[Any]:
        if not self.filepath:
            QMessageBox.warning(self, "No file", "Please select a file first.")
            return None
        if pd is None:
            QMessageBox.critical(
                self,
                "Missing dependency",
                "pandas is required for import. Install: pip install pandas openpyxl",
            )
            return None

        fmt = self.format_combo.currentText()
        ext = os.path.splitext(self.filepath)[1].lower()

        try:
            if fmt == "Auto-detect" or fmt == "Excel":
                if ext in (".xls", ".xlsx") or fmt == "Excel":
                    # read first sheet
                    df = pd.read_excel(self.filepath, engine="openpyxl")
                    return df
            if fmt == "Auto-detect" or fmt == "CSV":
                if ext == ".csv" or fmt == "CSV":
                    df = pd.read_csv(self.filepath)
                    return df
            if fmt == "Auto-detect" or fmt == "JSON":
                if ext == ".json" or fmt == "JSON":
                    df = pd.read_json(self.filepath)
                    return df
            # fallback attempts
            if ext in (".xls", ".xlsx"):
                df = pd.read_excel(self.filepath, engine="openpyxl")
                return df
            if ext == ".csv":
                df = pd.read_csv(self.filepath)
                return df
            if ext == ".json":
                df = pd.read_json(self.filepath)
                return df
        except Exception as e:
            QMessageBox.critical(self, "Read error", f"Could not read file:\n{e}")
            return None

        QMessageBox.warning(
            self,
            "Unsupported",
            "Could not detect file format. Choose correct format and try again.",
        )
        return None

    def _show_preview(self, df):
        """
        Robust preview renderer that handles pandas/numpy types, datetimes and missing values.
        """
        cols = list(df.columns)
        self.preview_table.setColumnCount(len(cols))
        self.preview_table.setRowCount(len(df))
        self.preview_table.setHorizontalHeaderLabels(cols)

        # Local imports to avoid adding globals at top of file
        from numbers import Number
        from datetime import date, datetime

        try:
            import numpy as _np
        except Exception:
            _np = None
        try:
            import pandas as _pd
        except Exception:
            _pd = None

        for r, (_, row) in enumerate(df.iterrows()):
            for c, col in enumerate(cols):
                v = row[col]
                # Normalize common special cases
                try:
                    if _pd is not None and _pd.isna(v):
                        text = ""
                        is_numeric = False
                    elif _pd is not None and isinstance(v, _pd.Timestamp):
                        # show timestamp in readable form
                        try:
                            text = v.strftime("%Y-%m-%d %H:%M:%S")
                        except Exception:
                            text = str(v)
                        is_numeric = False
                    elif isinstance(v, (date, datetime)):
                        try:
                            text = v.strftime("%Y-%m-%d")
                        except Exception:
                            text = str(v)
                        is_numeric = False
                    elif isinstance(v, str):
                        text = v
                        is_numeric = False
                    else:
                        # handle numpy numeric types and Python numbers
                        if _np is not None and (
                            _np is not None
                            and isinstance(v, (_np.integer, _np.floating))
                        ):
                            text = str(v)
                            is_numeric = True
                        elif isinstance(v, Number):
                            text = str(v)
                            is_numeric = True
                        else:
                            # fallback for any other value
                            text = "" if v is None else str(v)
                            is_numeric = False
                except Exception:
                    # Safe fallback for unexpected types
                    text = "" if v is None else str(v)
                    is_numeric = False

                item = QTableWidgetItem(text)
                if is_numeric:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.preview_table.setItem(r, c, item)

        self.preview_table.resizeColumnsToContents()

    def _validate_auto_map(self, raise_on_fail: bool = True) -> bool:
        """
        Try to auto-map required columns. Required: 'sno', 'loan_date', 'p_roll_no',
        'member_name' 'amount','instalments' and 'int_rate'
        Returns True if mapping found, else False.
        """
        if self.df is None:
            if raise_on_fail:
                QMessageBox.warning(self, "No data", "No file loaded to validate.")
            return False

        cols = list(self.df.columns)
        sno_col = _best_match_column(cols, DEFAULT_COLUMN_ALIASES["sno"])
        loan_date_col = _best_match_column(cols, DEFAULT_COLUMN_ALIASES["loan_date"])
        p_roll_col = _best_match_column(cols, DEFAULT_COLUMN_ALIASES["p_roll_no"])
        name_col = _best_match_column(cols, DEFAULT_COLUMN_ALIASES["member_name"])
        amount_col = _best_match_column(cols, DEFAULT_COLUMN_ALIASES["amount"])
        inst_col = _best_match_column(cols, DEFAULT_COLUMN_ALIASES["instalments"])
        int_col = _best_match_column(cols, DEFAULT_COLUMN_ALIASES["int_rate"])
        folio_no = _best_match_column(cols, DEFAULT_COLUMN_ALIASES["folio_no"])

        if (
            sno_col
            and loan_date_col
            and name_col
            and amount_col
            and inst_col
            and int_col
        ):
            return True

        if raise_on_fail:
            QMessageBox.warning(
                self,
                "Missing columns",
                "Could not auto-detect required columns. Expected headers include:\n"
                "Member no (SNo), Loan Date,  Member_Name, Amount",
            )
        return False

    '''def import_to_db(self):
        """Insert previewed loans into member_loans. Transactional; shows summary."""

        posted_by = self.current_user.get("username")
        if self.ledger_combo.currentIndex() == -1:
            QMessageBox.warning(
                self, "Ledger Required", "Please select a payment ledger."
            )
            return

        if self.df is None:
            QMessageBox.warning(self, "No data", "Preview the file before importing.")
            return

        if not self._validate_auto_map(raise_on_fail=True):
            return

        # ✅ CONFIRMATION DIALOG (ADD HERE)
        row_count = len(self.df)

        reply = QMessageBox.question(
            self,
            "Confirm Import",
            f"Are you sure you want to import {row_count} loan(s)?\n\nThis action cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )

        if reply != QMessageBox.Yes:
            return

        credit_ledger_id = self.ledger_combo.currentData()
        credit_ledger_name = self.ledger_combo.currentText()

        cols = list(self.df.columns)
        # determine mapping using the updated aliases
        mapping = {}
        for key, aliases in DEFAULT_COLUMN_ALIASES.items():
            col = _best_match_column(cols, aliases)
            if col:
                mapping[key] = col

        # required keys for the new import format
        required = [
            "sno",
            "loan_date",
            "member_name",
            "amount",
            "instalments",
            "int_rate",
        ]
        for r in required:
            if r not in mapping:
                QMessageBox.warning(
                    self, "Missing Mapping", f"Required column missing: {r}"
                )
                return
        # For imports we force Cash payment
        account_val = "Cash"
        bank_val = None

        if credit_ledger_name.lower() not in ["PETTY CASH", "suspense"]:
            account_val = "Bank"
            bank_val = credit_ledger_name

        conn = get_connection()
        inserted = 0
        errors = []
        try:
            with conn.cursor() as cur:
                conn.begin()

                # Count how many rows require an auto-generated Loan_no
                to_generate = 0
                loan_no_col = mapping.get("loan_no")
                for _, row in self.df.iterrows():
                    provided = ""
                    if loan_no_col:
                        provided = str(row.get(loan_no_col) or "").strip()
                    if not provided:
                        to_generate += 1

                # Reserve a contiguous block of sequence numbers inside the same transaction
                start_seq = 0
                if to_generate > 0:
                    start_seq = _reserve_loan_numbers(cur, to_generate)
                next_seq = start_seq

                for _, row in self.df.iterrows():
                    try:
                        sno = str(row.get(mapping["sno"]) or "").strip()
                        if not sno or sno.lower() in ("nan", "none", ""):
                            raise ValueError("Empty SNo/member identifier")

                        # loan_no from file or generated from reserved block
                        loan_no = ""
                        if loan_no_col:
                            loan_no = str(row.get(loan_no_col) or "").strip()

                        if not loan_no:
                            if next_seq <= 0:
                                # as a safe fallback, use generate_new_loan_no() (slower but safe)
                                loan_no = generate_new_loan_no(conn)
                            else:
                                loan_no = f"LON{next_seq:06d}"
                                next_seq += 1

                        # amount -> Loan_Amt
                        amt_val = row.get(mapping["amount"])
                        if pd is not None and pd.isna(amt_val):
                            raise ValueError("Amount is missing")
                        loan_amt = float(amt_val)

                        # instalments (period / number of payments)
                        inst_val = row.get(mapping["instalments"])
                        if pd is not None and pd.isna(inst_val):
                            raise ValueError("Instalments (period) is missing")
                        try:
                            instalments = int(inst_val)
                        except Exception:
                            # try converting floats like 12.0 -> 12
                            instalments = int(float(inst_val))

                        if instalments <= 0:
                            raise ValueError("Instalments must be a positive integer")

                        # interest / int_rate
                        int_val = row.get(mapping["int_rate"])
                        if pd is not None and pd.isna(int_val):
                            int_rate = 0.0
                        else:
                            try:
                                int_rate = float(int_val)
                            except Exception:
                                # try cleaning percentage string like "12%" -> 12
                                int_rate = float(str(int_val).replace("%", "").strip())

                        # --- instalment average (principal per month) ---
                        instalment_avg = 0.0

                        # if provided in file
                        if "instalment_avg" in mapping:
                            avg_val = row.get(mapping["instalment_avg"])
                            if pd is not None and not pd.isna(avg_val):
                                try:
                                    instalment_avg = float(avg_val)
                                except Exception:
                                    instalment_avg = 0.0

                        # fallback: calculate
                        if instalment_avg == 0.0:
                            try:
                                instalment_avg = round(loan_amt / instalments, 2)
                            except Exception:
                                instalment_avg = 0.0

                        # loan date parsing
                        loan_date_val = row.get(mapping["loan_date"])
                        loan_date = None
                        if loan_date_val is not None and str(loan_date_val).strip():
                            try:
                                if hasattr(loan_date_val, "date"):
                                    loan_date = loan_date_val.date()
                                else:
                                    loan_date = datetime.strptime(
                                        str(loan_date_val), "%Y-%m-%d"
                                    ).date()
                            except Exception:
                                try:
                                    loan_date = pd.to_datetime(loan_date_val).date()
                                except Exception:
                                    loan_date = None

                        # Determine Effective_date default = last day of loan_date's month
                        if loan_date:
                            effective_date_date = last_day_of_month(loan_date)
                        else:
                            # fallback: end of current month
                            effective_date_date = last_day_of_month(date.today())

                        # Expected end date = effective_date + instalments months
                        try:
                            expected_end_date_date = add_months(
                                effective_date_date, instalments
                            )
                        except Exception:
                            expected_end_date_date = None

                        # payroll and member name (used for optional checks/updates)
                        # p_roll_no = str(row.get(mapping["p_roll_no"]) or "").strip()
                        p_roll_no = ""
                        if "p_roll_no" in mapping:
                            p_roll_no = str(row.get(mapping["p_roll_no"]) or "").strip()
                        member_name_in_file = str(
                            row.get(mapping["member_name"]) or ""
                        ).strip()

                        # loan type from file (save it)
                        loan_type_val = str(
                            row.get(mapping.get("loan_type")) or ""
                        ).strip()

                        folio_val = "CASH"

                        if "folio_no" in mapping:
                            folio_val = (
                                str(row.get(mapping["folio_no"]) or "").strip()
                                or "CASH"
                            )

                        # Upsert: avoid duplicates on loan_no -> skip if exists
                        cur.execute(
                            "SELECT 1 FROM member_loans WHERE Loan_no = %s", (loan_no,)
                        )
                        if cur.fetchone():
                            # skip duplicate loan_no
                            continue

                        # --- Ensure monthly_pay, total_payable and description are defined ---
                        try:
                            if instalments > 0:
                                monthly_pay = calculate_monthly_payment(
                                    int_rate, instalments, loan_amt
                                )
                                monthly_pay = float(round(monthly_pay, 2))
                                total_payable = float(
                                    round(monthly_pay * instalments, 2)
                                )
                            else:
                                monthly_pay = 0.0
                                total_payable = 0.0
                        except Exception:
                            monthly_pay = 0.0
                            total_payable = 0.0

                        # optional description column support (if present)
                        description = ""
                        if "description" in mapping:
                            description = str(row.get(mapping["description"]) or "")[
                                :255
                            ]

                        # # Force account and folio for imported loans
                        # account_val = "Cash"

                        # bank_val = None

                        # Insert loan
                        cur.execute(
                            """
                            INSERT INTO member_loans
                            (Loan_no, SNo, Loan_Date, Effective_date, Loan_type,
                             Loan_Amt, Int_rate, Instalments, Monthly_pay,
                             Total_Payable, Expected_end_Date, Status, account, Bank, folio_no, p_roll_no, instalment_avg, posted_by)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                            (
                                loan_no,
                                sno,
                                loan_date.strftime("%Y-%m-%d") if loan_date else None,
                                (
                                    effective_date_date.strftime("%Y-%m-%d")
                                    if effective_date_date
                                    else None
                                ),
                                loan_type_val,
                                float(loan_amt),
                                float(int_rate),
                                instalments,
                                float(monthly_pay),
                                float(total_payable),
                                (
                                    expected_end_date_date.strftime("%Y-%m-%d")
                                    if expected_end_date_date
                                    else None
                                ),
                                "Pending",
                                account_val,
                                bank_val,
                                folio_val,
                                p_roll_no,
                                float(instalment_avg),
                                posted_by,
                            ),
                        )
                        inserted += 1

                        # Make the corresponding double-entry in cashbook (same transaction)
                        try:
                            # Resolve ledger ids inside same transaction
                            cur.execute(
                                "SELECT ledger_id FROM ledgers WHERE ledger_name=%s",
                                ("Loans Receivable",),
                            )
                            dl = cur.fetchone()
                            debit_ledger_id = (
                                dl["ledger_id"]
                                if dl and "ledger_id" in dl
                                else (dl[0] if dl else None)
                            )

                            # cur.execute("SELECT ledger_id FROM ledgers WHERE ledger_name=%s", (credit_ledger_name,))
                            # cr = cur.fetchone()
                            # credit_ledger_id = cr["ledger_id"] if cr and "ledger_id" in cr else (cr[0] if cr else None)

                            tx_date = (
                                loan_date.strftime("%Y-%m-%d")
                                if loan_date
                                else date.today().strftime("%Y-%m-%d")
                            )
                            desc = f"Loan disbursement {sno} ({loan_no})"

                            cur.execute(
                                """
                                INSERT INTO cashbook
                                (tx_date, source_table, source_id, member_no, description, folio_no,
                                 debit_amount, credit_amount, debit_ledger_id, credit_ledger_id,
                                 mode_of_pmt, bank, created_at)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                            """,
                                (
                                    tx_date,
                                    "member_loans",
                                    loan_no,
                                    sno,
                                    desc,
                                    folio_val,
                                    float(loan_amt),
                                    float(loan_amt),
                                    debit_ledger_id,
                                    credit_ledger_id,
                                    account_val,
                                    bank_val,
                                ),
                            )
                        except Exception as cb_e:
                            # record but don't abort the whole batch
                            errors.append(
                                f"Cashbook posting failed for {loan_no}: {cb_e}"
                            )

                        # Optionally update memberinfo payroll if provided and empty
                        if p_roll_no:
                            cur.execute(
                                "SELECT payroll, name FROM memberinfo WHERE sno=%s",
                                (sno,),
                            )
                            mrow = cur.fetchone()
                            if mrow:
                                existing_payroll = mrow.get("payroll")
                                existing_name = (mrow.get("name") or "").strip()
                                # Update payroll when missing or different
                                if (not existing_payroll) or (
                                    existing_payroll != p_roll_no
                                ):
                                    cur.execute(
                                        "UPDATE memberinfo SET payroll=%s WHERE sno=%s",
                                        (p_roll_no, sno),
                                    )
                                # If member_name differs significantly, record a warning but do not fail
                                if (
                                    member_name_in_file
                                    and existing_name
                                    and member_name_in_file.lower()
                                    not in existing_name.lower()
                                ):
                                    errors.append(
                                        f"SNo {sno}: file name '{member_name_in_file}' does not match DB name '{existing_name}'"
                                    )
                            else:
                                # member not found in memberinfo; log warning
                                errors.append(
                                    f"SNo {sno}: member record not found in memberinfo"
                                )

                    except Exception as row_e:
                        errors.append(str(row_e))
                # commit after processing
                conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            QMessageBox.critical(self, "Import Error", f"Failed to import loans:\n{e}")
            return
        finally:
            try:
                conn.close()
            except Exception:
                pass

        msg = f"Imported {inserted} loan(s)."

        if errors:
            msg += f"\n\n⚠ {len(errors)} errors found."
            msg += f"\nFirst error: {errors[0]}"

        QMessageBox.information(self, "Import Complete", msg)
        # refresh preview / disable import
        self.btn_import.setEnabled(False)

        # Clear preview table after successful import
        self.preview_table.setRowCount(0)
        self.preview_table.setColumnCount(0)
        self.df = None
        self.file_label.setText("No file selected")
'''

    def import_to_db(self):
        """Validate preview and send prepared loans to LoanService."""

        if self.ledger_combo.currentIndex() == -1:
            QMessageBox.warning(
                self,
                "Ledger Required",
                "Please select a payment ledger.",
            )
            return

        if self.df is None:
            QMessageBox.warning(
                self,
                "No data",
                "Preview the file before importing.",
            )
            return

        if not self._validate_auto_map(raise_on_fail=True):
            return

        row_count = len(self.df)

        reply = QMessageBox.question(
            self,
            "Confirm Import",
            f"Are you sure you want to import "
            f"{row_count} loan(s)?\n\n"
            f"This action cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )

        if reply != QMessageBox.Yes:
            return

        credit_ledger_id = self.ledger_combo.currentData()
        credit_ledger_name = self.ledger_combo.currentText().strip()

        # --------------------------------------------------
        # Determine account
        # --------------------------------------------------

        account_val = "Cash"
        bank_val = None

        if credit_ledger_name.lower() not in (
            "petty cash",
            "suspense",
        ):
            account_val = "Bank"
            bank_val = credit_ledger_name

        # --------------------------------------------------
        # Column mapping
        # --------------------------------------------------

        cols = list(self.df.columns)

        mapping = {}

        for key, aliases in DEFAULT_COLUMN_ALIASES.items():
            col = _best_match_column(
                cols,
                aliases,
            )

            if col:
                mapping[key] = col

        required = [
            "sno",
            "loan_date",
            "member_name",
            "amount",
            "instalments",
            "int_rate",
        ]

        for required_key in required:

            if required_key not in mapping:
                QMessageBox.warning(
                    self,
                    "Missing Mapping",
                    f"Required column missing: " f"{required_key}",
                )
                return

        # --------------------------------------------------
        # Prepare loans
        # --------------------------------------------------

        loans = []

        loan_no_col = mapping.get("loan_no")

        for _, row in self.df.iterrows():

            try:
                sno = str(row.get(mapping["sno"]) or "").strip()

                if not sno or sno.lower() in (
                    "nan",
                    "none",
                ):
                    raise ValueError("Empty SNo/member identifier")

                # Loan number
                loan_no = ""

                if loan_no_col:
                    loan_no = str(row.get(loan_no_col) or "").strip()

                # Amount
                amt_val = row.get(mapping["amount"])

                if pd is not None and pd.isna(amt_val):
                    raise ValueError("Amount is missing")

                loan_amt = float(amt_val)

                # Instalments
                inst_val = row.get(mapping["instalments"])

                if pd is not None and pd.isna(inst_val):
                    raise ValueError("Instalments are missing")

                instalments = int(float(inst_val))

                if instalments <= 0:
                    raise ValueError("Instalments must be positive")

                # Interest
                int_val = row.get(mapping["int_rate"])

                if pd is not None and pd.isna(int_val):
                    int_rate = 0.0
                else:
                    int_rate = float(str(int_val).replace("%", "").strip())

                # Loan date
                loan_date_val = row.get(mapping["loan_date"])

                loan_date = None

                if loan_date_val is not None:

                    try:

                        if hasattr(
                            loan_date_val,
                            "date",
                        ):
                            loan_date = loan_date_val.date()

                        else:
                            loan_date = datetime.strptime(
                                str(loan_date_val),
                                "%Y-%m-%d",
                            ).date()

                    except Exception:

                        loan_date = pd.to_datetime(loan_date_val).date()

                if not loan_date:
                    loan_date = date.today()

                effective_date = last_day_of_month(loan_date)

                expected_end_date = add_months(
                    effective_date,
                    instalments,
                )

                # Payroll
                p_roll_no = ""

                if "p_roll_no" in mapping:
                    p_roll_no = str(row.get(mapping["p_roll_no"]) or "").strip()

                # Member name
                member_name = str(row.get(mapping["member_name"]) or "").strip()

                # Loan type
                loan_type = ""

                if mapping.get("loan_type"):
                    loan_type = str(row.get(mapping["loan_type"]) or "").strip()

                # Folio
                folio_no = "CASH"

                if mapping.get("folio_no"):
                    folio_no = str(row.get(mapping["folio_no"]) or "").strip() or "CASH"

                # Instalment average
                instalment_avg = None

                if mapping.get("instalment_avg"):

                    avg_val = row.get(mapping["instalment_avg"])

                    if pd is None or not pd.isna(avg_val):
                        try:
                            instalment_avg = float(avg_val)
                        except Exception:
                            pass

                if instalment_avg is None:
                    instalment_avg = round(
                        loan_amt / instalments,
                        2,
                    )

                loans.append(
                    {
                        "loan_no": loan_no,
                        "sno": sno,
                        "member_name": member_name,
                        "loan_date": loan_date,
                        "effective_date": effective_date,
                        "expected_end_date": expected_end_date,
                        "loan_type": loan_type,
                        "loan_amt": loan_amt,
                        "int_rate": int_rate,
                        "instalments": instalments,
                        "instalment_avg": instalment_avg,
                        "p_roll_no": p_roll_no,
                        "folio_no": folio_no.upper(),
                        "account": account_val,
                        "bank": bank_val,
                    }
                )

            except Exception as row_error:

                trace = traceback.format_exc()

                errors = getattr(
                    self,
                    "_import_prepare_errors",
                    [],
                )

                errors.append(
                    f"Row {_ + 1}: " f"{type(row_error).__name__}: {row_error}"
                )

                self._import_prepare_errors = errors

                print("\n" + "=" * 80)
                print(f"LOAN IMPORT PREPARATION ERROR - ROW {_ + 1}")
                print("=" * 80)
                print(f"SNo: {row.get(mapping.get('sno', ''), '')}")
                print(f"Row data: {row.to_dict()}")
                print(trace)
                print("=" * 80 + "\n")

        # --------------------------------------------------
        # Make sure we actually have something to import
        # --------------------------------------------------

        if not loans:
            QMessageBox.warning(
                self,
                "Import Failed",
                "No valid loans were found.",
            )
            return

        # --------------------------------------------------
        # SERVICE CALL
        # --------------------------------------------------

        try:

            result = import_loans(
                loans=loans,
                current_user=self.current_user,
                credit_ledger_id=credit_ledger_id,
                credit_ledger_name=credit_ledger_name,
            )

        except Exception as exc:

            trace = traceback.format_exc()

            print("\n" + "=" * 80)
            print("LOAN IMPORT SERVICE ERROR")
            print("=" * 80)
            print(trace)
            print("=" * 80 + "\n")

            QMessageBox.critical(
                self,
                "Import Error",
                f"Failed to import loans:\n\n"
                f"{type(exc).__name__}: {exc}\n\n"
                f"Full traceback has been printed to the console.",
            )

            return

        # --------------------------------------------------
        # Result
        # --------------------------------------------------

        inserted = result["inserted"]
        skipped = result["skipped"]
        errors = result["errors"]

        msg = f"Imported {inserted} loan(s)."

        if skipped:
            msg += f"\nSkipped {skipped} " f"duplicate loan(s)."

        if errors:
            msg += f"\n\n⚠ {len(errors)} " f"warning(s)/error(s)."
            msg += f"\nFirst: {errors[0]}"

        QMessageBox.information(
            self,
            "Import Complete",
            msg,
        )

        self.btn_import.setEnabled(False)

        self.preview_table.setRowCount(0)
        self.preview_table.setColumnCount(0)

        self.df = None

        self.file_label.setText("No file selected")
