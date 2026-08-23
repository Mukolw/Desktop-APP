# posting_dialog.py
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QLineEdit,
    QGridLayout,
    QComboBox,
    QPushButton,
    QDateEdit,
    QMessageBox,
    QDoubleSpinBox,
    QTableWidget,
    QWidget,
    QFileDialog,
    QHeaderView,
    QTableWidgetItem,
    QItemDelegate,
)
from PyQt5.QtCore import QDate, QTimer, Qt, pyqtSignal, QSize, QThread
import pymysql, pandas as pd, traceback
from decimal import Decimal

from openpyxl import Workbook

wb = Workbook()

from datetime import date, datetime, timedelta


from ui.styles import DATEEDIT_CALENDAR_STYLE
from services.posting_service import (
    generate_tr_no,
    mark_entry_fee_paid,
    save_contribution_and_cashbook,
)
from services.loan_service import save_loan_repayment, generate_repayment_id
from ui.resources import resource_path


from services.member_service import MemberService
from services.ledger_service import LedgerService
from services.bank_service import BankService
from services.sacco_service import get_current_sacco
from db_connection_b2k import get_connection

# Replace with your actual project imports


class PostDialogWorker(QThread):
    finished = pyqtSignal(dict)

    def run(self):
        conn = get_connection()
        try:
            banks = BankService.get_banks(conn)

            # ⚡ IMPORTANT: reduce payload if possible
            members = load_all_members(conn)  # consider LIMIT or minimal fields

            tr_no = generate_tr_no(conn)

            # Changed: Ledgerservice.load_company_ledgers is a static method (do not pass self)
            companies = LedgerService.load_company_ledgers(conn)

            self.finished.emit(
                {
                    "banks": banks,
                    "members": members,
                    "tr_no": tr_no,
                    "companies": companies,
                }
            )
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
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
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
        self.category_combo.addItems(
            ["Contribution", "Loan Repay", "Entry Fee", "Share Capital"]
        )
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
        self.amount_input.setMinimum(-(10**9))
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

        # Buttons row (aligned to right)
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
            self.worker.wait(2000)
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
    # Member selection logic
    # --------------------------
    def on_member_selected(self, idx):
        sno = self.sno_combo.currentData()
        self.loan_combo.clear()
        self.loan_combo.addItem("N/A", None)
        if sno and self.category_combo.currentText() == "📥 Loan Repay":
            self.load_member_loans(sno)

    def on_category_selected(self, idx):
        category = self.category_combo.currentText().strip()

        if not category or category == "Select Category":
            return

        self.descriptions.setText(category)

        is_loan = category.lower() == "loan repay"
        self.loan_combo.setEnabled(is_loan)
        self.loan_combo.clear()

        if is_loan:
            sno = self.sno_combo.currentData()
            if sno:
                self.load_member_loans(sno)

            try:
                self.loan_combo.currentIndexChanged.disconnect(
                    self._set_default_loan_amount
                )
            except TypeError:
                pass
            self.loan_combo.currentIndexChanged.connect(self._set_default_loan_amount)
            self._set_default_loan_amount(self.loan_combo.currentIndex())
        else:
            self.loan_combo.addItem("N/A", None)
            self.amount_input.setValue(0.00)

    def _set_default_loan_amount(self, index=None):
        loan_no = self.loan_combo.currentData()
        if not loan_no or loan_no in (None, "N/A"):
            return

        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT Monthly_pay FROM member_loans WHERE Loan_no = %s", (loan_no,)
            )
            row = cursor.fetchone()
            if row and row["Monthly_pay"]:
                self.amount_input.setValue(float(row["Monthly_pay"]))
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not fetch monthly pay:\n{e}")

    # --------------------------
    # Load loans (exclude interest)
    # --------------------------
    def load_member_loans(self, sno):
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        Loan_no,
                        Loan_Amt,
                        Instalments,
                        Monthly_pay,
                        Total_Payable,
                        (Loan_Amt - IFNULL((
                            SELECT SUM(principal)
                            FROM loan_repayment r
                            WHERE r.Loan_no = ml.Loan_no
                        ), 0)) AS Remaining_Principal
                    FROM member_loans ml
                    WHERE ml.SNo = %s
                    AND (ml.Status IS NULL OR ml.Status <> 'Repaid')
                """,
                    (sno,),
                )
                loans = cursor.fetchall()

            self.loan_combo.clear()
            self.loan_combo.addItem("Select Loan", None)

            for l in loans:
                remaining = float(l["Remaining_Principal"] or 0)
                if remaining <= 0:
                    continue

                label = f"{l['Loan_no']} — Balance: {remaining:,.2f}"
                self.loan_combo.addItem(label, l["Loan_no"])

        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load loans:\n{e}")

    # --------------------------
    # Clear form
    # --------------------------
    def clear_form(self, conn=None):
        conn_to_use = conn if conn else self.conn
        self.trans_no = generate_tr_no(conn_to_use)
        self.trans_no_input.setText(self.trans_no)

        self.date_edit.setDate(QDate.currentDate())
        self.sno_combo.setCurrentIndex(0)
        self.category_combo.setCurrentIndex(0)
        self.descriptions.clear()
        self.amount_input.setValue(0.00)
        self.loan_combo.clear()
        self.loan_combo.addItem("N/A", None)
        self.loan_combo.setEnabled(False)
        self.type_combo.setCurrentIndex(0)
        self.on_type_changed(self.type_combo.currentText())
        self.bank_combo.setCurrentIndex(0)
        self.bank_combo.setEnabled(False)
        self.folio_input.clear()

    # --------------------------
    # Handle post button click
    # --------------------------
    def handle_post(self):
        trans_no = self.trans_no_input.text().strip()
        date_str = self.date_edit.date().toString("yyyy-MM-dd")
        sno = self.sno_combo.currentData()
        amount = float(self.amount_input.value())
        user_desc = self.descriptions.text().strip()

        account_type = self.type_combo.currentText().strip()
        posted_by = self.user["username"]

        if account_type == "Company":
            account = self.ledger_combo.currentText().strip()
        else:
            account = account_type

        folio_no = self.folio_input.text().strip().upper()
        bank_name = (
            self.bank_combo.currentText().strip()
            if self.bank_combo.isEnabled()
            else None
        )

        # ---------------------
        # Validation
        # ---------------------
        if not sno:
            QMessageBox.warning(self, "Validation", "Please select a member.")
            return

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
                self, "Error", f"No ledger mapping defined for category '{category}'"
            )
            return

        # ---------------------
        # Determine debit ledger
        # ---------------------
        if account == "Cash":
            debit_ledger = LedgerService.get_ledger_id(self.conn, "PETTY CASH")
        elif account == "Bank":
            debit_ledger = LedgerService.get_ledger_id(self.conn, bank_name)
        elif account == "Suspense":
            debit_ledger = LedgerService.get_ledger_id(self.conn, "Suspense")
        elif account_type == "Company":
            debit_ledger = LedgerService.get_ledger_id(self.conn, account)
        else:
            debit_ledger = LedgerService.get_ledger_id(
                self.conn, account
            ) or LedgerService.get_ledger_id(self.conn, "EFT Account")

        if not debit_ledger:
            QMessageBox.critical(
                self,
                "Error",
                f"Debit ledger not found for account '{account}' / bank '{bank_name}'",
            )
            return

        credit_ledger = LedgerService.get_ledger_id(self.conn, ledger_name)
        if not credit_ledger:
            QMessageBox.critical(
                self,
                "Error",
                f"Credit ledger '{ledger_name}' not found in the database.",
            )
            return

        # ---------------------
        # Save transaction
        # ---------------------
        conn = self.conn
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
                    description=user_desc,
                    bank_name=bank_name,
                    ledger_name=ledger_name,
                    debit_ledger_id=debit_ledger,
                    category=category,
                    posted_by=posted_by,
                )
                posted_desc = user_desc

                if category == "Entry Fee":
                    mark_entry_fee_paid(sno, conn=conn)

            elif category == "Loan Repay":
                loan_no = self.loan_combo.currentData()
                if not loan_no:
                    QMessageBox.warning(self, "Validation", "Select a loan to repay.")
                    return
                final_desc = f"{user_desc} ({loan_no})"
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
                    posted_by=posted_by,
                )
                posted_desc = final_desc

            conn.commit()
            QMessageBox.information(
                self, "Success", f"{posted_desc} posted successfully."
            )
            self.clear_form(conn)

        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", f"Transaction failed:\n{e}")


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

    headers = [
        table.horizontalHeaderItem(c).text().strip() for c in range(table.columnCount())
    ]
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
    summary = df.groupby(["SNo", "Payroll No", "Name", "Company"], as_index=False)[
        "Amount"
    ].sum()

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
    path, _ = QFileDialog.getSaveFileName(
        parent, "Save File", default_name, "Excel Files (*.xlsx)"
    )
    if not path:
        return

    # Collect table data excluding "Select" column
    data = []
    for r in range(table.rowCount()):
        row_data = [
            table.item(r, c).text() if table.item(r, c) else ""
            for c in range(table.columnCount())
        ]  # skip checkbox
        data.append(row_data)

    headers = [
        table.horizontalHeaderItem(c).text().strip() for c in range(table.columnCount())
    ]
    df = pd.DataFrame(data, columns=headers)
    # Rename to match export code
    df.rename(columns={"Sno": "SNo"}, inplace=True)

    # Add Company and Payroll columns
    company_list = []
    payroll_list = []
    for name in df["Name"]:
        company, payroll = get_member_info.get(name, ("", ""))
        company_list.append(company)
        payroll_list.append(payroll)
    df["Company"] = company_list
    df["Payroll No"] = payroll_list

    # Group by Company
    grouped = df.groupby("Company")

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
        col_headers = ["SNo", "Payroll No", "Name", "Amount", "Description", "Loan No"]
        for col_idx, h in enumerate(col_headers, start=1):
            ws.cell(row=current_row, column=col_idx, value=h)
        current_row += 1

        # Write each row of data
        for idx, row_data in group.iterrows():

            col = 1
            ws.cell(row=current_row, column=1, value=row_data["SNo"])
            ws.cell(row=current_row, column=2, value=row_data["Payroll No"])
            ws.cell(row=current_row, column=3, value=row_data["Name"])

            ws.cell(row=current_row, column=4, value=row_data["Amount"])
            ws.cell(row=current_row, column=5, value=row_data["Description"])
            ws.cell(row=current_row, column=6, value=row_data["Loan No"])
            current_row += 1

            # current_row += 1

        current_row += 1  # blank row between companies

    wb.save(path)
    QMessageBox.information(
        parent, "Exported", f"Deduction List exported successfully to:\n{path}"
    )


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

        data.append(
            {
                "SNo": table.item(r, 1).text().strip(),
                "Name": table.item(r, 2).text().strip(),
                "Amount": table.item(r, 3).text(),
            }
        )

    if not data:
        return None, "No selected rows."

    df = pd.DataFrame(data)

    # clean amount
    df["Amount"] = (
        df["Amount"].astype(str).str.replace(",", "", regex=False).str.strip()
    )
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").fillna(0)

    df["SNo"] = df["SNo"].astype(str).str.strip()

    # ----------------------------
    # SAFE mapping
    # ----------------------------
    df["Company"] = (
        df["SNo"]
        .map(lambda x: member_map.get(x, (None, None, None))[1])
        .fillna("UNKNOWN")
    )

    df["Payroll No"] = (
        df["SNo"].map(lambda x: member_map.get(x, (None, None, None))[2]).fillna("")
    )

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
        rows = group_df[["SNo", "Payroll No", "Name", "Total Amount"]].to_dict(
            "records"
        )
        company_total = group_df["Total Amount"].sum()
        grand_total += company_total

        grouped_output.append(
            {"company": company, "rows": rows, "company_total": company_total}
        )

    return {"title": title, "groups": grouped_output, "grand_total": grand_total}, None


def load_all_members(conn):
    member_map = {}
    with conn.cursor() as cursor:
        cursor.execute("""
            SELECT sno, name, company_name, payroll
            FROM memberinfo
        """)

        return {
            row["sno"]: (row["name"], row["company_name"], row["payroll"])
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

        data.append(
            {
                "SNo": table.item(r, 1).text().strip(),
                "Name": table.item(r, 2).text().strip(),
                "Amount": table.item(r, 3).text(),
                "Description": table.item(r, 4).text(),
                "Loan No": table.item(r, 5).text(),
            }
        )

    if not data:
        return None, "No selected rows."

    df = pd.DataFrame(data)

    # ----------------------------
    # Clean amount
    # ----------------------------
    df["Amount"] = (
        df["Amount"].astype(str).str.replace(",", "", regex=False).str.strip()
    )
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").fillna(0)

    df["SNo"] = df["SNo"].astype(str).str.strip()

    # ----------------------------
    # SAFE mapping using SNo
    # member_map = {SNo: (name, company, payroll)}
    # ----------------------------
    df["Company"] = (
        df["SNo"]
        .map(lambda x: member_map.get(x, (None, None, None))[1])
        .fillna("UNKNOWN")
    )

    df["Payroll No"] = (
        df["SNo"].map(lambda x: member_map.get(x, (None, None, None))[2]).fillna("")
    )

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

        grouped_output.append(
            {"company": company, "rows": rows, "company_total": company_total}
        )

    return {"title": title, "groups": grouped_output, "grand_total": grand_total}, None


def get_member_info(member_name):
    """
    Returns (company_name, payroll) using shared member helpers.
    Looks up member by name via get_members() then fetches full record via get_member_by_sno().
    Always returns a tuple.
    """
    try:
        members = MemberService.get_members(as_tuples=False)  # [{'sno','name'}, ...]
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
            member = MemberService.get_member_by_sno(sno)
            if member:
                return (
                    member.get("company_name", "") or "",
                    member.get("payroll", "") or "",
                )

    except Exception:
        pass

    # ---- Default if no member found ----
    return "Unknown Company", ""


class ViewMonthlyPostingWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("View Monthly Postings")
        self.resize(900, 800)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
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
        self.view_btn.setMinimumWidth(200)  # or 150
        self.view_btn.clicked.connect(self.load_postings)
        controls_layout.addWidget(self.view_btn)

        main_layout.addLayout(controls_layout)

        # Table to show postings
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["SNo", "Name", "Amount", "Description", "Loan No", "Payroll No"]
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

        self.export_summary_btn.clicked.connect(
            lambda: export_summary(
                self.table, MemberService.get_company_payroll_for_member, self
            )
        )
        self.export_detailed_btn = QPushButton("Export Detailed")
        self.export_detailed_btn.clicked.connect(
            lambda: export_detailed(
                self.table, MemberService.get_company_payroll_for_member, self
            )
        )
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

        conn = get_connection()
        try:
            with conn.cursor() as c:
                # Contributions
                c.execute(
                    """
                    SELECT c.sno, m.name, c.amount, c.description, '' AS loan_no, m.payroll
                    FROM contributions c
                    LEFT JOIN memberinfo m ON m.sno = c.sno
                    WHERE c.trans_date BETWEEN %s AND %s
                """,
                    (from_dt, to_dt),
                )
                for r in c.fetchall():
                    row_idx = self.table.rowCount()
                    self.table.insertRow(row_idx)
                    self.table.setItem(row_idx, 0, QTableWidgetItem(str(r["sno"])))
                    self.table.setItem(row_idx, 1, QTableWidgetItem(r["name"]))
                    self.table.setItem(
                        row_idx, 2, QTableWidgetItem(f"{r['amount']:.2f}")
                    )
                    self.table.setItem(row_idx, 3, QTableWidgetItem(r["description"]))
                    self.table.setItem(row_idx, 4, QTableWidgetItem(r["loan_no"]))
                    self.table.setItem(
                        row_idx, 5, QTableWidgetItem(str(r.get("payroll", "")))
                    )

                # Loan Repays
                c.execute(
                    """
                    SELECT l.SNo AS sno, COALESCE(m.name,'Non-Member') AS name,
                        l.payment_amount AS amount, 'Loan-Repay' AS description,
                        l.Loan_no, m.payroll
                    FROM loan_repayment l
                    LEFT JOIN memberinfo m ON m.sno = l.SNo
                    WHERE l.repayment_date BETWEEN %s AND %s
                """,
                    (from_dt, to_dt),
                )
                for r in c.fetchall():
                    row_idx = self.table.rowCount()
                    self.table.insertRow(row_idx)
                    self.table.setItem(row_idx, 0, QTableWidgetItem(str(r["sno"])))
                    self.table.setItem(row_idx, 1, QTableWidgetItem(r["name"]))
                    self.table.setItem(
                        row_idx, 2, QTableWidgetItem(f"{r['amount']:.2f}")
                    )
                    self.table.setItem(row_idx, 3, QTableWidgetItem(r["description"]))
                    self.table.setItem(row_idx, 4, QTableWidgetItem(str(r["Loan_no"])))
                    self.table.setItem(
                        row_idx, 5, QTableWidgetItem(str(r.get("payroll", "")))
                    )
        finally:
            conn.close()


def can_credit_ledger(ledger_id: int, amount: Decimal) -> bool:
    """
    Returns True if the ledger can be credited with the given amount
    without violating its balance rules.

    - Asset/Cash/Bank/Debtor cannot be credited beyond their available balance.
    - 'suspense' is treated as a liability-like account (credits allowed).
    """
    ledger_type = (LedgerService.get_ledger_type(ledger_id) or "").strip().lower()
    current_balance = LedgerService.get_ledger_balance(ledger_id)

    # Asset-like accounts: credits reduce available funds — ensure sufficient balance
    if ledger_type in ("asset", "debtor", "cash", "bank"):
        return current_balance >= amount

    # Treat 'suspense' as liability-like (credits allowed)
    if ledger_type == "suspense":
        return True

    # Liability/Equity/Income and unknown types: allow credits
    return True
