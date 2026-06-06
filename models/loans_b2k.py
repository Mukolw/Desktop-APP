# loans_b2k.py
import sys, itertools, os, re, pymysql,calendar, pandas as pd, bcrypt
from PyQt5.QtGui import QIcon
from typing import Any
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QMainWindow, QMdiSubWindow,QGridLayout,
    QPushButton, QLineEdit, QTableWidget, QTableWidgetItem,QHeaderView,QMdiArea,
    QTabWidget, QMessageBox, QDialog, QFormLayout, QSpinBox, QDoubleSpinBox,QInputDialog,
    QLabel, QComboBox, QDateEdit,QCheckBox,QCompleter,QFileDialog,QSizePolicy
)
from PyQt5.QtCore import Qt, QDate, pyqtSignal,QSize, QThread, QTimer 
from PyQt5.QtGui import QDoubleValidator
from datetime import date, datetime
from pymysql.cursors import DictCursor
from db_connection_b2k import get_connection, get_master_connection
from functools import partial
from pymysql.cursors import DictCursor


from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from contextlib import contextmanager
from .users import InterestWindow
from .Monthly_postings import (
    post_double_entry, get_ledger_id, get_ledger_balance, get_all_pending_loans, calculate_monthly_payment,
     save_contribution_and_cashbook, generate_repayment_id, generate_tr_no,update_guarantors_and_loan_status
)
from .member import get_members
from typing import List,Optional

def resource_path(relative_path):
    """Get absolute path to resource (works in dev and PyInstaller exe)"""
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")
        
    return os.path.join(base_path, relative_path)
def last_day_of_month(d: date) -> date:
    """Return the last day of the month for a datetime.date."""
    if d is None:
        return None
    # monthrange returns (weekday_of_first_day, number_of_days)
    last_day = calendar.monthrange(d.year, d.month)[1]
    return date(d.year, d.month, last_day)

def user_has_permission(user_id, perm_name):
    conn = get_master_connection()
    cursor = conn.cursor(DictCursor)

    try:
        cursor.execute("""
            SELECT g.group_name
            FROM users u
            JOIN group_s g ON u.group_id = g.group_id
            WHERE u.user_id = %s
        """, (user_id,))
        user = cursor.fetchone()

        if user and user.get("group_name", "").lower() == "admin":
            return True

        cursor.execute("""
            SELECT 1
            FROM users u
            JOIN group_permissions gp ON u.group_id = gp.group_id
            JOIN permissions p ON gp.perm_id = p.perm_id
            WHERE u.user_id = %s
              AND p.perm_name = %s
            LIMIT 1
        """, (user_id, perm_name))

        return cursor.fetchone() is not None

    finally:
        conn.close()

def add_months(d: date, months: int) -> date:
    """Add `months` to date `d` and clamp day to last valid day of target month."""
    if d is None:
        return None
    total_month = d.month - 1 + months
    year = d.year + total_month // 12
    month = total_month % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)
def make_name_searchable(combo: QComboBox):
    """
    Attach a completer that uses the combo's own model so the full text,
    e.g. 'B2K-00007 - Mic Mulwa', is shown in the popup,
    but we still filter by member name.
    """
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.NoInsert)

    # Use the combo's model so displayed text (with prefix) is kept
    completer = QCompleter(combo.model(), combo)
    completer.setCaseSensitivity(Qt.CaseInsensitive)
    completer.setFilterMode(Qt.MatchContains)
    completer.setCompletionMode(QCompleter.PopupCompletion)
    combo.setCompleter(completer)


def load_ledgers(self):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT ledger_name, ledger_id FROM ledgers")
            return {r["ledger_name"]: r["ledger_id"] for r in cur.fetchall()}
    finally:
        conn.close()



def get_expected_end_date(effective_date, instalments):
    return effective_date.addMonths(instalments)







def get_member_contributions(sno,conn):
    """Sum only amounts whose Description is 'Contribution' (case-insensitive)."""
    
    
    with conn.cursor() as cursor:
        cursor.execute("""
            SELECT SUM(Amount) AS total
            FROM contributions
            WHERE SNo = %s
                AND TRIM(LOWER(category)) LIKE 'contribution%%'
        """, (sno,))
        row = cursor.fetchone()
        return float(row["total"] or 0)
    
def get_member_loan_summary(conn, sno):
    with conn.cursor() as cursor:
        cursor.execute("""
            SELECT 
                m.status,
                m.maturity_date,

                -- contributions
                COALESCE((
                    SELECT SUM(c.Amount)
                    FROM contributions c
                    WHERE c.SNo = m.SNo
                    AND TRIM(LOWER(c.category)) LIKE 'contribution%%'
                ), 0) AS contributions,

                -- active loans (not fully repaid)
                (
                    SELECT COUNT(*)
                    FROM member_loans ml
                    WHERE ml.SNo = m.SNo
                    AND (
                        ml.Total_Payable -
                        IFNULL((
                            SELECT SUM(r.payment_amount)
                            FROM loan_repayment r
                            WHERE r.Loan_no = ml.Loan_no
                        ), 0)
                    ) > 0
                ) AS active_loans

                

            FROM memberinfo m
            WHERE m.SNo = %s
        """, (sno,))

        return cursor.fetchone()


def generate_new_loan_no():
    """Generate the next Loan_no like LON000001, LON000002, etc."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT MAX(Loan_no) AS max_no FROM member_loans")
            row = cursor.fetchone()
            if row and row["max_no"]:
                try:
                    # strip "LON" and parse the number
                    current_num = int(row["max_no"][3:])
                except Exception:
                    current_num = 0
            else:
                current_num = 0
            next_num = current_num + 1
            return f"LON{next_num:06d}"
    finally:
        conn.close()

def format_with_commas(value):
    try:
        # Remove any existing commas first
        num = float(str(value).replace(",", ""))
        return "{:,.2f}".format(num)
    except ValueError:
        return value  # if not numeric, just return as-is

def on_cancel(self):
    parent = self.parent()
    # If it’s inside an MDI subwindow, close the subwindow instead
    if parent and isinstance(parent, QMdiSubWindow):
        parent.close()
    else:
        self.close()

def close_parent_subwindow(widget):
    """
    Close the widget or its QMdiSubWindow parent if present.
    """
    parent = widget.parent()
    while parent:
        if isinstance(parent, QMdiSubWindow):
            parent.close()
            return
        parent = parent.parent()
    widget.close()

def get_contribution_multiplier(conn):
    
    
    with conn.cursor(DictCursor) as cursor:
        cursor.execute("SELECT Contr_Multiplier FROM sacco_details LIMIT 1")
        row = cursor.fetchone()
        return float(row["Contr_Multiplier"]) if row else 3.0




class LoanDialogWorker(QThread):
    finished = pyqtSignal(dict)

    def run(self):
        conn = get_connection()
        try:
            data = {
                "members": get_members(),
                "banks": self.load_banks(conn),
                "loan_types": self.load_loan_types(conn),
                "loan_no": generate_new_loan_no()
            }
            self.finished.emit(data)
        finally:
            conn.close()

    def load_banks(self, conn):
        with conn.cursor() as c:
            c.execute("SELECT Bank_name FROM banks ORDER BY Bank_name")
            return [r["Bank_name"] for r in c.fetchall()]

    def load_loan_types(self, conn):
        with conn.cursor() as c:
            c.execute("SELECT loan_type, interest_rate FROM loan_types")
            return c.fetchall()
        



class AddMemberLoanDialog(QDialog):
    def __init__(self,  parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.setWindowTitle("New Loan")
        self.setFixedSize(760, 570)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.guarantor_subwindow = None  # Track the MDI subwindow

        self._parent = parent
        self.setup_ui()
        QTimer.singleShot(0, self.load_data_async)
        

        
# and so on for other widgets

    def setup_ui(self):
        # keep the main form layout
        self.layout = QFormLayout(self)

        # We'll group the top inputs into a 2-column grid:
        top_container = QWidget()
        top_grid = QGridLayout(top_container)
        top_grid.setContentsMargins(0, 0, 0, 0)
        top_grid.setSpacing(8)

        # Left column -- vertical form for Loan Date .. Interest Rate
        left_widget = QWidget()
        left_form = QFormLayout(left_widget)
        left_form.setContentsMargins(0, 0, 0, 0)
        left_form.setSpacing(6)

        # --- Loan Date ---
        self.loan_date_edit = QDateEdit()
        self.loan_date_edit.setCalendarPopup(True)
        self.loan_date_edit.setSpecialValueText("Select Date")  # placeholder
        self.loan_date_edit.setDate(QDate.currentDate())  # Set default to today
        left_form.addRow("Loan Date:", self.loan_date_edit)

        # --- Member ---
        self.sno_combo = QComboBox()
        # Prevent manual typing
        self.sno_combo.setEditable(False)
        self.sno_combo.setInsertPolicy(QComboBox.NoInsert)
        self.sno_combo.setFocusPolicy(Qt.StrongFocus)
        self.sno_combo.setMaxVisibleItems(8)
        self.sno_combo.setModelColumn(0)
        self.sno_combo.setStyleSheet("QComboBox { combobox-popup: 0; }")
        # Optional placeholder (disabled)
        self.sno_combo.addItem("Select Member", None)
        placeholder = self.sno_combo.model().item(0)
        placeholder.setFlags(placeholder.flags() & ~Qt.ItemIsEnabled)
        # Connect change event
        self.sno_combo.currentIndexChanged.connect(self.update_member_name)
        left_form.addRow("Member:", self.sno_combo)

        # --- Loan No (auto-generated, read-only) ---
        self.loan_no_input = QLineEdit()
        self.loan_no_input.setText("Loan No will be auto-generated")
        self.loan_no_input.setReadOnly(True)
        self.loan_no_input.setStyleSheet("background-color: lightgray;")
        left_form.addRow("Loan No:", self.loan_no_input)

        # --- Effective Date ---
        self.effective_date_edit = QDateEdit()
        self.effective_date_edit.setFixedSize(200, 25)
        self.effective_date_edit.setDate(QDate.currentDate())
        self.effective_date_edit.setCalendarPopup(True)
        left_form.addRow("Effective Date:", self.effective_date_edit)

        # --- Loan Type ---
        self.loan_type_combo = QComboBox()
        self.loan_type_combo.addItem("Loading loan types...")
        self.loan_type_combo.currentIndexChanged.connect(self.update_interest_rate)
        self.loan_type_combo.currentTextChanged.connect(self.on_loan_type_changed)
        left_form.addRow("Loan Type:", self.loan_type_combo)

        # --- Loan Amount ---
        self.loan_amt_input = QLineEdit()
        self.loan_amt_input.setFixedSize(200, 40)
        self.loan_amt_input.setPlaceholderText("Write Amount")
        #self.loan_amt_input.textChanged.connect(self.on_loan_amt_changed)
        self._calc_timer = QTimer()
        self._calc_timer.setSingleShot(True)
        self._calc_timer.timeout.connect(self.calculate_monthly_pay)
        validator = QDoubleValidator(0.0, 1e9, 2)  # no parent here
        self.loan_amt_input.setValidator(validator)
        left_form.addRow("Loan Amount:", self.loan_amt_input)

        

        

        # Right column -- vertical form for Instalments .. Folio
        right_widget = QWidget()
        right_form = QFormLayout(right_widget)
        right_form.setContentsMargins(0, 0, 0, 0)
        right_form.setSpacing(6)

        # --- Instalments ---
        self.instalments_input = QSpinBox()
        self.instalments_input.setMaximum(120)
        self.instalments_input.valueChanged.connect(self.calculate_monthly_pay)
        right_form.addRow("Period/No of Months:", self.instalments_input)

        # --- Payment Mode ---
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Bank", "Cash", "Suspense"])
        right_form.addRow("Mode:", self.mode_combo)

        # --- Bank Name ---
        self.bank_combo = QComboBox()
        right_form.addRow("Bank:", self.bank_combo)

        # --- Folio ---
        self.folio_input = QLineEdit()
        self.folio_input.setPlaceholderText("Enter folio number")
        self.folio_input.setFixedSize(200, 25)
        right_form.addRow("Folio No:", self.folio_input)

        # --- Interest Rate ---
        self.int_rate_display = QLabel("0.00")  # default 0
        right_form.addRow("Interest Rate (%):", self.int_rate_display)

        # toggle Bank combo depending on mode
        def on_mode_changed(text):
            self.bank_combo.setEnabled(text == "Bank")
            if text == "Cash":
                self.folio_input.setText("CASH")
                self.folio_input.setReadOnly(False)
            else:
                self.folio_input.clear()
                self.folio_input.setReadOnly(False)

        self.mode_combo.currentTextChanged.connect(on_mode_changed)

        # place left and right widgets into the top grid
        top_grid.addWidget(left_widget, 0, 0)
        top_grid.addWidget(right_widget, 0, 1)
        top_grid.setColumnStretch(0, 3)
        top_grid.setColumnStretch(1, 1)

        # add the composed top container to the main form layout
        self.layout.addRow(top_container)

        # --- Remaining sizing adjustments (applies to widgets created above) ---
        btn_size = QSize(200, 30)
        self.loan_date_edit.setFixedSize(btn_size)
        self.sno_combo.setFixedSize(btn_size)
        self.loan_no_input.setFixedSize(btn_size)
        self.loan_type_combo.setFixedSize(btn_size)
        self.int_rate_display.setFixedSize(btn_size)
        self.instalments_input.setFixedSize(btn_size)
        self.effective_date_edit.setFixedSize(btn_size)
        self.mode_combo.setFixedSize(btn_size)
        self.bank_combo.setFixedSize(btn_size)
        self.folio_input.setFixedSize(btn_size)

        # Continue with guarantor section and rest of form unchanged
        # --- Guarantor Toggle ---
        self.use_guarantors_checkbox = QCheckBox("Use Guarantors")
        self.use_guarantors_checkbox.setChecked(True)   # default ON
        self.layout.addRow(self.use_guarantors_checkbox)

        def toggle_guarantor_section(state):
            enabled = state == Qt.Checked
            self.guarantor_table.setEnabled(enabled)

        self.use_guarantors_checkbox.stateChanged.connect(toggle_guarantor_section)

        # --- Guarantor Section ---
        guarantor_label = QLabel("Guarantors:")
        guarantor_label.setStyleSheet("font-weight: bold;")
        self.layout.addRow(guarantor_label)

        self.guarantor_table = QTableWidget()
        self.guarantor_table.setColumnCount(5)
        self.guarantor_table.setHorizontalHeaderLabels(["SNo", "Name", "Amount", "Percentage", "Remove"])
        
        self.guarantor_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        
        self.layout.addRow(self.guarantor_table)

        # Horizontal layout to show Total Guaranteed and Remaining Amount
        hbox = QHBoxLayout()

        self.guaranteed_total_label = QLabel("0.00")
        self.guaranteed_total_label.setStyleSheet("font-weight: bold;")
        self.remaining_amt_label = QLabel("0.00")  # New label
        self.remaining_amt_label.setStyleSheet("font-weight: bold;")

        # Add spacing and labels
        hbox.addWidget(QLabel("Total Guaranteed:"))
        hbox.addWidget(self.guaranteed_total_label)
        hbox.addSpacing(20)
        hbox.addWidget(QLabel("Remaining Amount:"))
        hbox.addWidget(self.remaining_amt_label)

        self.layout.addRow(hbox)


        # Track guarantors internally
        self.guarantors = []

        # Add Guarantor button
        guarantor_btn = QPushButton("Add Guarantor")
        guarantor_btn.setStyleSheet("background-color: #eee8aa; color: black;")
        guarantor_btn.setFixedSize(200, 40)
        guarantor_btn.clicked.connect(self.open_guarantor_dialog)
        self.layout.addRow(guarantor_btn)
        
        


        # --- Loan calculations: single-row layout with bold labels and values ---
        calc_container = QWidget()
        calc_layout = QHBoxLayout(calc_container)
        calc_layout.setContentsMargins(0, 0, 0, 0)
        calc_layout.setSpacing(16)

        lbl_month = QLabel("Monthly Pay:")
        calc_layout.addWidget(lbl_month)
        self.monthly_pay_display = QLabel()
        self.monthly_pay_display.setStyleSheet("font-weight: bold;color: blue;")
        calc_layout.addWidget(self.monthly_pay_display)

        calc_layout.addSpacing(12)

        lbl_total = QLabel("Total Payable:")
        calc_layout.addWidget(lbl_total)
        self.total_payable_display = QLabel()
        self.total_payable_display.setStyleSheet("font-weight: bold; color: blue;")
        calc_layout.addWidget(self.total_payable_display)

        calc_layout.addSpacing(12)

        lbl_end = QLabel("Expected End Date:")
        calc_layout.addWidget(lbl_end)
        self.expected_end_date_display = QLabel()
        self.expected_end_date_display.setStyleSheet("font-weight: bold; color: blue;")
        calc_layout.addWidget(self.expected_end_date_display)

        # add the composed single-row widget to the form layout
        self.layout.addRow(calc_container)



        # --- Save / Cancel ---
        btn_layout = QHBoxLayout()
        save_btn = QPushButton("Save")
        save_btn.setStyleSheet("background-color: #7b68ee; color: white;")
        save_btn.setFixedSize(100, 35)
        save_btn.clicked.connect(self.handle_loan_save)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setStyleSheet("background-color: #dc143c; color: white;")
        cancel_btn.setFixedSize(100, 35)
        cancel_btn.clicked.connect(lambda: close_parent_subwindow(self))
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(cancel_btn)
        self.layout.addRow(btn_layout)
    
    def load_data_async(self):
        self.worker = LoanDialogWorker()
        self.worker.finished.connect(self.apply_loaded_data)
        self.worker.start()

    def apply_loaded_data(self, data):
        # MEMBERS (fast batch insert)
        self.sno_combo.setUpdatesEnabled(False)
        self.sno_combo.blockSignals(True)
        self.sno_combo.clear()
        self.sno_combo.addItem("Select Member", None)

        for m in data["members"]:
            self.sno_combo.addItem(m["name"], m["sno"])

        self.sno_combo.blockSignals(False)
        self.sno_combo.setUpdatesEnabled(True)

        # BANKS
        self.bank_combo.clear()
        self.bank_combo.addItem("Select Bank")
        self.bank_combo.addItems(data["banks"])

        # LOAN TYPES
        self.loan_type_combo.clear()
        self.loan_type_combo.addItem("Select Loan Type", None)
        for row in data["loan_types"]:
            self.loan_type_combo.addItem(row["loan_type"], row["interest_rate"])

        # LOAN NO (instant)
        self.loan_no_input.setText(data["loan_no"])

        # safe defaults AFTER data exists
        self.set_defaults()


    def on_loan_type_changed(self, loan_type):
        """Automatically set instalments = 1 if loan type is OKOA."""
        if loan_type.strip().lower() == "okoa":
            self.instalments_input.setValue(1)
        # Optionally recalculate payment
        #self.calculate_monthly_pay()
        QTimer.singleShot(100, self.calculate_monthly_pay)


    def refresh_loan_types(self):
        """Load all loan types and their rates into the combo box."""
        self.loan_type_combo.clear()
        self.loan_type_combo.addItem("Select Loan Type", None)

        try:
            conn = get_connection()
            with conn.cursor() as cur:
                cur.execute("SELECT loan_type, interest_rate FROM loan_types ORDER BY loan_type")
                rows = cur.fetchall()
                for row in rows:
                    # Store the interest_rate as userData for easy access
                    self.loan_type_combo.addItem(row['loan_type'], row['interest_rate'])
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load loan types: {e}")
        finally:
            if 'conn' in locals():
                conn.close()

    def update_interest_rate(self, index: int = None):
        """
        Update the interest rate label whenever a loan type is selected.
        Can be called manually (no index) or by the combo signal.
        """
        if index is None:
            index = self.loan_type_combo.currentIndex()

        if index < 0:
            self.int_rate_display.setText("0.00")
            return

        rate = self.loan_type_combo.itemData(index)
        if not rate:
            self.int_rate_display.setText("0.00")
            return

        try:
            self.int_rate_display.setText(f"{float(rate):.2f}")
        except (ValueError, TypeError):
            self.int_rate_display.setText("0.00")



 
    
    def load_banks(self):
        """Fill the Bank combo with names from the banks table."""
        try:
            conn = get_connection()
            with conn.cursor() as c:
                c.execute("SELECT Bank_name FROM banks ORDER BY Bank_name")
                rows = c.fetchall()
                self.bank_combo.clear()
                self.bank_combo.addItem("Select Bank", None)
                # make placeholder non-selectable
                item = self.bank_combo.model().item(0)
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
                for r in rows:
                    self.bank_combo.addItem(r["Bank_name"], r["Bank_name"])
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load banks: {e}")
        finally:
            if 'conn' in locals():
                conn.close()


    def load_members(self):
        self.sno_combo.blockSignals(True)
        self.sno_combo.clear()
        self.sno_combo.addItem("Select Member", None)  # placeholder

        # disable placeholder so it can’t be selected
        placeholder = self.sno_combo.model().item(0)
        placeholder.setFlags(placeholder.flags() & ~Qt.ItemIsEnabled)

        # populate combo
        for member in get_members():
            sno = member['sno']
            name = member['name']
            # show the name, store the SNo as data
            self.sno_combo.addItem(f"{name}", sno)

        self.sno_combo.setCurrentIndex(0)
        self.sno_combo.blockSignals(False)

        # ✅ make it non-editable but searchable (built-in Qt behavior)
        self.sno_combo.setEditable(False)
        self.sno_combo.setInsertPolicy(QComboBox.NoInsert)
        self.sno_combo.setFocusPolicy(Qt.StrongFocus)
        self.sno_combo.setModelColumn(0)
        self.sno_combo.setMaxVisibleItems(8)
        self.sno_combo.setStyleSheet("QComboBox { combobox-popup: 0; }")

        

        # update the label
        self.update_member_name()


    def update_member_name(self):
        """Triggered when member changes — no label, just internal handling."""
        data = self.sno_combo.currentData()
        if data:
            # Do whatever you need with the selected member SNo
            # print("Selected member SNo:", data)
            pass
        else:
            # print("No member selected.")
            pass 
            
    def set_defaults(self):
        new_no = generate_new_loan_no()
        self.loan_no_input.setText(new_no)
        self.update_interest_rate()
        self.calculate_monthly_pay()
    
    
    
    def open_guarantor_dialog(self):
        borrower_sno = self.sno_combo.currentData()
        if not borrower_sno:
            QMessageBox.warning(
                self,
                "Validation Error",
                "Please select a member before adding guarantors."
            )
            return

        # ✅ Check if dialog already exists
        if hasattr(self, "guarantor_dialog") and self.guarantor_dialog:
            self.guarantor_dialog.raise_()      # bring to front
            self.guarantor_dialog.activateWindow()
            return

        # Create a new modeless dialog
        self.guarantor_dialog = AddGuarantorDialog(borrower_sno, self)
        
        # Connect signal to add guarantor back to the table
        self.guarantor_dialog.guarantor_added.connect(self.add_guarantor_to_table)

        # Ensure dialog is not destroyed on close, just hide
        self.guarantor_dialog.setAttribute(Qt.WA_DeleteOnClose, False)

        # When dialog is closed manually, clear the reference
        self.guarantor_dialog.finished.connect(
            lambda _: setattr(self, "guarantor_dialog", None)
        )

        # Show the dialog modelessly
        self.guarantor_dialog.show()


    def add_guarantor_to_table(self, guarantor):
        self.guarantors.append(guarantor)

        row = self.guarantor_table.rowCount()
        self.guarantor_table.insertRow(row)
        self.guarantor_table.setItem(row, 0, QTableWidgetItem(str(guarantor["sno"])))
        self.guarantor_table.setItem(row, 1, QTableWidgetItem(guarantor["name"]))
        self.guarantor_table.setItem(row, 2, QTableWidgetItem(f"{guarantor['amount']:.2f}"))
        # self.guarantor_table.setItem(row, 3, QTableWidgetItem(f"{guarantor['percentage']:.2f}"))

        remove_btn = QPushButton("Remove")
        remove_btn.clicked.connect(lambda _, r=row: self.remove_guarantor(r))
        self.guarantor_table.setCellWidget(row, 3, remove_btn)

        self.update_guaranteed_total()

    def remove_guarantor(self, row):
        if row < 0 or row >= len(self.guarantors):
            return
        self.guarantors.pop(row)
        self.guarantor_table.removeRow(row)
        self.update_guaranteed_total()


   


    def calculate_monthly_pay(self):
        try:
            rate_text = self.int_rate_display.text().strip()
            if not rate_text:
                self.monthly_pay_display.setText("0.00")
                self.total_payable_display.setText("0.00")
                self.expected_end_date_display.setText("")
                return

            rate = float(rate_text)
            nper = self.instalments_input.value()

            try:
                pv = float(self.loan_amt_input.text().replace(",", "").strip() or 0)
            except ValueError:
                pv = 0

            if nper > 0:
                # ✅ Amortized calculation
                monthly_pay = calculate_monthly_payment(rate, nper, pv)

                # convert Decimal → float for UI
                monthly_pay_float = float(monthly_pay)

                self.monthly_pay_display.setText("{:,.2f}".format(monthly_pay_float))

                total_payable = monthly_pay_float * nper
                self.total_payable_display.setText("{:,.2f}".format(total_payable))

                effective_date = self.effective_date_edit.date()
                end_date = get_expected_end_date(effective_date, nper)
                self.expected_end_date_display.setText(end_date.toString("yyyy-MM-dd"))

            else:
                self.monthly_pay_display.setText("0.00")
                self.total_payable_display.setText("0.00")
                self.expected_end_date_display.setText("")

        except Exception as e:
            print("Error in calculation:", e)

    #--------------------- FOR LATER USE---------------------
    def generate_schedule(rate, nper, pv):
        balance = pv
        r = rate / 100
        payment = float(calculate_monthly_payment(rate, nper, pv))

        schedule = []

        for month in range(1, nper + 1):
            interest = balance * r
            principal = payment - interest
            balance -= principal

            schedule.append({
                "month": month,
                "payment": payment,
                "interest": interest,
                "principal": principal,
                "balance": balance
            })

        return schedule

    def get_data(self):
        loan_no = self.loan_no_input.text().strip()
        sno = self.sno_combo.currentData()
        loan_date = self.loan_date_edit.date().toString("yyyy-MM-dd")
        effective_date = self.effective_date_edit.date().toString("yyyy-MM-dd")
        loan_type = self.loan_type_combo.currentText().strip()
        mode = self.mode_combo.currentText().strip()
        bank = self.bank_combo.currentText().strip() if mode.lower() == "bank" else None
        folio_no = self.folio_input.text().strip().upper()

        missing = []
        if not loan_no: missing.append("Loan Number")
        if not sno: missing.append("Member")
        if not loan_type: missing.append("Loan Type")
        if not self.loan_amt_input.text().strip(): missing.append("Loan Amount")
        if not self.int_rate_display.text().strip(): missing.append("Interest Rate")
        if self.instalments_input.value() <= 0: missing.append("Instalments")
        if not folio_no: missing.append("Folio Number")
        if not mode: missing.append("Mode of Payment")
        if mode.lower() == "bank" and (not bank or bank == "Select Bank"):
            missing.append("Bank")

        if missing:
            QMessageBox.warning(
                self, "Validation Error",
                "Please fill in:\n  • " + "\n  • ".join(missing)
            )
            return None

        try:
            loan_amt = float(self.loan_amt_input.text().replace(",", ""))
            int_rate = float(self.int_rate_display.text())
        except ValueError:
            QMessageBox.warning(self, "Validation Error", "Invalid numeric values.")
            return None

        instalments = self.instalments_input.value()

        return {
            "Loan_no": loan_no,
            "SNo": sno,
            "Loan_Date": loan_date,
            "Effective_date": effective_date,
            "Loan_type": loan_type,
            "Loan_Amt": loan_amt,
            "Int_rate": int_rate,
            "Instalments": instalments,
            "Mode": mode,
            "Bank": bank,
            "Folio_no": folio_no,
            "Expected_end_Date": get_expected_end_date(
                self.effective_date_edit.date(), instalments
            ).toString("yyyy-MM-dd"),
            "Guarantors": self.guarantors
        }


    
    

  

    def update_guaranteed_total(self):
        total_guaranteed = sum(g["amount"] for g in self.guarantors)
        self.guaranteed_total_label.setText("{:,.2f}".format(total_guaranteed))

        # Update percentages for each guarantor
        if total_guaranteed <= 0:
            for g in self.guarantors:
                g["percentage"] = 0.0
            for row in range(self.guarantor_table.rowCount()):
                self.guarantor_table.setItem(row, 3, QTableWidgetItem("0.00"))
        else:
            for idx, g in enumerate(self.guarantors):
                pct = (g["amount"] / total_guaranteed) * 100
                g["percentage"] = pct
                self.guarantor_table.setItem(idx, 3, QTableWidgetItem(f"{pct:.2f}"))

        # --- Compute remaining amount ---
        try:
            loan_amt = float(self.loan_amt_input.text().replace(",", "").strip() or 0)
            contrib = float(get_member_contributions(self.sno_combo.currentData()) or 0)
            remaining = loan_amt - contrib - total_guaranteed
            if remaining < 0:
                remaining = 0.0
            self.remaining_amt_label.setText("{:,.2f}".format(remaining))
        except Exception:
            self.remaining_amt_label.setText("0.00")




    def reset_fields(self):
        self.loan_no_input.setText(generate_new_loan_no())
        self.sno_combo.setCurrentIndex(0)  # back to "Select Member"
        self.loan_date_edit.setDate(QDate())  # clears to placeholder "Select Date"
        self.loan_amt_input.clear()
        self.guarantors.clear()
        self.guarantor_table.setRowCount(0)
        self.guaranteed_total_label.setText("0.00")
        self.monthly_pay_display.setText("")
        self.total_payable_display.setText("")
        self.expected_end_date_display.setText("")
        self.mode_combo.setCurrentIndex(0)
        self.bank_combo.setCurrentIndex(0)
        self.folio_input.clear()






    def handle_loan_save(self):
        conn = get_connection()

        try:
            # cache ledgers once
            self.ledger_map = load_ledgers(conn)

            data = self.get_data()
            if not data:
                return

            # 🔥 ONE DB CALL for everything
            summary = get_member_loan_summary(conn, data["SNo"])
            if not summary:
                QMessageBox.warning(self, "Error", "Member not found.")
                return

            contrib = float(summary["contributions"])
            active_loans = int(summary["active_loans"])
            #overdue_loans = int(summary["overdue_loans"])
            member_status = (summary["status"] or "").strip().lower()
            maturity_date = summary["maturity_date"]

            # --- maturity check ---
            loan_type = data["Loan_type"].lower()
            if loan_type != "okoa" and member_status != "active":
                today = date.today()
                if not maturity_date or maturity_date > today:
                    QMessageBox.warning(
                        self, "Membership Not Matured",
                        f"Matures on {maturity_date or 'N/A'}"
                    )
                    return

            

            # --- active loan limit ---
            if active_loans >= 10:
                QMessageBox.warning(self, "Limit Reached",
                                    "Maximum active loans reached.")
                return

            # --- eligibility ---
            multiplier = get_contribution_multiplier(conn)
            requested = data["Loan_Amt"]
            guaranteed_total = sum(g["amount"] for g in data["Guarantors"])
            absolute_cap = multiplier * contrib

            if requested > absolute_cap:
                QMessageBox.warning(self, "Limit Exceeded",
                                    f"Max allowed: {absolute_cap:,.2f}")
                return

            if self.use_guarantors_checkbox.isChecked():
                if requested > (contrib + guaranteed_total):
                    QMessageBox.warning(self, "Limit Exceeded",
                                        "Insufficient guarantor coverage.")
                    return

            # --- calculations ---
            rate = data["Int_rate"]
            nper = data["Instalments"]
            pv = data["Loan_Amt"]

            monthly_pay = calculate_monthly_payment(rate, nper, pv)
            total_payable = monthly_pay * nper

            data["Monthly_pay"] = round(monthly_pay, 2)
            data["Total_Payable"] = round(total_payable, 2)

            instalment_avg = (Decimal(str(pv)) / Decimal(str(nper))).quantize(
                Decimal("0.01"), ROUND_HALF_UP
            )
            data["instalment_avg"] = float(instalment_avg)

            # --- ledger ---
            mode = data["Mode"]
            bank_name = data["Bank"]

            if mode == "Cash":
                credit_ledger = self.ledger_map.get("PETTY CASH")
            elif mode == "Bank":
                credit_ledger = self.ledger_map.get(bank_name)
            else:
                credit_ledger = self.ledger_map.get("Suspense")

            debit_ledger = self.ledger_map.get("Loans Receivable")

            if not (debit_ledger and credit_ledger):
                raise Exception("Missing ledger mapping.")

            posted_by = self.current_user.get("username")

            with conn.cursor() as cursor:
                # insert loan
                cursor.execute("""
                    INSERT INTO member_loans (
                        Loan_no, SNo, Loan_Date, Effective_date, Loan_type,
                        Loan_Amt, Int_rate, Instalments, Monthly_pay,
                        Total_Payable, Expected_end_Date, Status,
                        account, Bank, folio_no, instalment_avg, posted_by
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    data["Loan_no"], data["SNo"], data["Loan_Date"],
                    data["Effective_date"], data["Loan_type"],
                    data["Loan_Amt"], data["Int_rate"], data["Instalments"],
                    data["Monthly_pay"], data["Total_Payable"],
                    data["Expected_end_Date"], "Pending",
                    mode, bank_name, data["Folio_no"],
                    data["instalment_avg"], posted_by
                ))

                # 🔥 batch insert guarantors
                if data["Guarantors"]:
                    cursor.executemany("""
                        INSERT INTO loan_guarantor
                        (Loan_no, Guarantor_SNo, Guaranteed_Amount, Relieved, Percentage)
                        VALUES (%s, %s, %s, %s, %s)
                    """, [
                        (data["Loan_no"], g["sno"], g["amount"],
                         g.get("relieved", 0.0), g["percentage"])
                        for g in data["Guarantors"]
                    ])

            # --- double entry ---
            post_double_entry(
                conn = conn,
                date=data["Loan_Date"],
                amount=data["Loan_Amt"],
                debit_ledger=debit_ledger,
                credit_ledger=credit_ledger,
                source_table="member_loans",
                source_id=data["Loan_no"],
                description=f"Loan {data['SNo']} ({data['Loan_no']})",
                folio_no=data["Folio_no"],
                mode=mode,
                bank_name=bank_name,
                member_no=data["SNo"]
            )

            conn.commit()
            QMessageBox.information(self, "Success", "Loan Posted successfully!")
            self.reset_fields()

        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", f"Could not post Loan:\n{e}")

        finally:
            conn.close()



    def get_active_loan_count(self, sno, conn):
        
        
        with conn.cursor() as cursor:
            cursor.execute("""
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
            """, (sno,))
            return cursor.fetchone()["cnt"]
        


    def has_overdue_unpaid_loans(self, sno, conn):
        try:
            
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT COUNT(*) FROM member_loans
                    WHERE SNo = %s
                    AND (status != 'Repaid' OR status IS NULL)
                    AND (Expected_end_Date < NOW() )
                """, (sno,))
                row = cursor.fetchone()
                return int(row[0]) > 0
        except Exception as e:
            print("Overdue-loan check failed:", e)   # or just remove this line
        


    '''def on_loan_amt_changed(self, text):
        cursor_pos = self.loan_amt_input.cursorPosition()

        # Remove commas for parsing
        clean_text = text.replace(",", "")

        # Only format if it's a valid number
        try:
            # Check if user typed a number (can be incomplete like "12.")
            float(clean_text)
            # Format with commas but DO NOT add decimals yet
            parts = clean_text.split(".")
            if len(parts) == 2:
                # If user is typing decimals, leave them as-is
                integer_part, decimal_part = parts
                formatted = "{:,}".format(int(integer_part)) + "." + decimal_part
            else:
                formatted = "{:,}".format(int(clean_text))
        except ValueError:
            formatted = text  # invalid number, leave as-is

        # Update text only if it changed
        if formatted != text:
            self.loan_amt_input.blockSignals(True)
            self.loan_amt_input.setText(formatted)
            self.loan_amt_input.blockSignals(False)
            # Adjust cursor position
            self.loan_amt_input.setCursorPosition(cursor_pos + (len(formatted) - len(text)))

        # Recalculate monthly pay
        self.calculate_monthly_pay()'''
    def on_loan_amt_changed(self, text):
        # Prevent recursion
        self.loan_amt_input.blockSignals(True)

        cursor_pos = self.loan_amt_input.cursorPosition()

        # Remove commas
        clean = text.replace(",", "")

        # If empty → reset
        if not clean:
            self.loan_amt_input.setText("")
            self.loan_amt_input.blockSignals(False)
            self.calculate_monthly_pay()
            return

        # Only allow valid numeric patterns
        if clean.count(".") > 1:
            self.loan_amt_input.blockSignals(False)
            return

        try:
            if "." in clean:
                integer_part, decimal_part = clean.split(".", 1)
                integer_part = int(integer_part) if integer_part else 0
                formatted = f"{integer_part:,}.{decimal_part}"
            else:
                formatted = f"{int(clean):,}"
        except ValueError:
            self.loan_amt_input.blockSignals(False)
            return

        # Only update if changed
        if formatted != text:
            self.loan_amt_input.setText(formatted)

            # cursor adjustment (safe version)
            new_cursor = cursor_pos + (len(formatted) - len(text))
            self.loan_amt_input.setCursorPosition(max(0, new_cursor))

        self.loan_amt_input.blockSignals(False)

        # ⚡ IMPORTANT: defer recalculation slightly (prevents lag)
        QTimer.singleShot(100, self.calculate_monthly_pay)


class AddGuarantorDialog(QDialog):
    guarantor_added = pyqtSignal(dict)

    def __init__(self, borrower_sno, parent=None):
        super().__init__(parent)
        self.borrower_sno = borrower_sno
        self.setWindowTitle("Add Guarantor")
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        layout = QFormLayout(self)

        
        # --- Guarantor selection ---
        self.guarantor_combo = QComboBox()
        self.guarantor_combo.addItem("Select Guarantor", None)
        try:
            self.guarantor_combo.model().item(0).setEnabled(False)
        except Exception:
            pass

        # Populate items (display "Name (SNo)") and add widget to layout
        self.load_members()
        layout.addRow("Guarantor:", self.guarantor_combo)

        # --- Amount input ---
        self.amount_input = QLineEdit()
        self.amount_input.setPlaceholderText("Amount Guaranteed")
        self.amount_input.setValidator(QDoubleValidator(0.0, 1e9, 2))
        self.amount_input.editingFinished.connect(self.check_guarantor_limit)  # ✅ check when done typing
        layout.addRow("Amount:", self.amount_input)

        # --- Buttons ---
        btn_layout = QHBoxLayout()
        save_btn = QPushButton("OK")
        save_btn.clicked.connect(self.validate_and_accept)
        cancel_btn = QPushButton("Cancel")
         # cancel_btn.clicked.connect(lambda: close_parent_subwindow(self))
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addRow(btn_layout)

    # -------------------------------------------------------
    # ✅ NEW: Check guarantor contribution limit (from contributions table)
    # -------------------------------------------------------
    def check_guarantor_limit(self):
        sno = self.guarantor_combo.currentData()
        if sno is None:
            return  # no guarantor selected yet

        try:
            entered = float(self.amount_input.text().strip() or 0)
        except ValueError:
            return

        # --- Fetch total contributions from contributions table
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT IFNULL(SUM(Amount), 0) AS total_contrib
                    FROM contributions
                    WHERE SNo = %s AND category LIKE 'Contribution%%'
                """, (sno,))
                total_contrib = float(cursor.fetchone()["total_contrib"] or 0)
        finally:
            conn.close()

        # --- Validation
        if entered > total_contrib:
            QMessageBox.warning(
                self,
                "Insufficient Contribution Balance",
                f"The guarantor does not have enough contribution balance.\n\n"
                f"Total Contributions: {total_contrib:,.2f}\n"
                f"Amount Entered: {entered:,.2f}\n\n"
                f"Please enter an amount less than or equal to their total contributions."
            )
            self.amount_input.clear()
            self.amount_input.setFocus()
            return False

        return True

    # -------------------------------------------------------
    # Keep rest of your class same
    # -------------------------------------------------------
    def validate_and_accept(self):
        sno = self.guarantor_combo.currentData()
        if sno is None:
            QMessageBox.warning(self, "Missing Guarantor", "Please select a guarantor.")
            return
        if not self.amount_input.text().strip():
            QMessageBox.warning(self, "Missing Amount", "Please enter the guaranteed amount.")
            return

        # ✅ re-check contribution balance
        if not self.check_guarantor_limit():
            return

        data = self.g_get_data()
        self.guarantor_added.emit(data)
        

        # Optional: clear inputs for the next guarantor
        self.guarantor_combo.setCurrentIndex(0)
        self.amount_input.clear()
        self.guarantor_combo.setFocus()


    def g_get_data(self):
        return {
            "sno": self.guarantor_combo.currentData(),
            "name": self.guarantor_combo.currentText(),
            "amount": float(self.amount_input.text().strip() or 0)
        }

    

    def load_members(self):
        """Populate guarantor combo with 'Name (SNo)' entries (skip borrower)."""
        self.guarantor_combo.blockSignals(True)
        self.guarantor_combo.clear()
        self.guarantor_combo.addItem("Select Guarantor", None)
        try:
            self.guarantor_combo.model().item(0).setEnabled(False)
        except Exception:
            pass

        for m in get_members():
            sno = m.get("sno")
            if sno == self.borrower_sno:
                continue  # skip borrower
            name = m.get("name", "") or ""
            # display = f"{name} ({sno})" if sno else name
            display = f"{name} " if sno else name
            self.guarantor_combo.addItem(display, sno)

        self.guarantor_combo.setCurrentIndex(0)
        self.guarantor_combo.blockSignals(False)


class ViewLoansWorker(QThread):
    finished = pyqtSignal(list)

    def __init__(self, from_dt, to_dt):
        super().__init__()
        self.from_dt = from_dt
        self.to_dt = to_dt

    def run(self):
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT l.Loan_no,
                        l.SNo,
                        m.name AS member_name,
                        l.Loan_Amt,
                        l.Total_Payable,
                        l.Loan_Date,
                        l.Status
                    FROM member_loans l
                    LEFT JOIN memberinfo m ON l.SNo = m.sno
                    WHERE (l.Status IS NULL OR l.Status <> 'Closed')
                      AND l.Loan_Date BETWEEN %s AND %s
                    ORDER BY l.Loan_Date DESC
                """, (self.from_dt, self.to_dt))

                rows = cursor.fetchall()
        finally:
            conn.close()

        self.finished.emit(list(rows))

class ViewMemberLoansWindow(QWidget):
    
    def __init__(self, parent=None, current_user = None):
        super().__init__(parent)
        self.current_user = current_user or {}
        self.setWindowTitle("All Loans")
        self.resize(900, 600)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.setup_ui()
        QTimer.singleShot(0, self.view_loans_async)

        

    def setup_ui(self):
        layout = QVBoxLayout(self)

        # --- Search bar (optional) ---
        top_bar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by SNo, Loan No, or Member Name")
        # Pressing Enter should trigger search
        self.search_input.returnPressed.connect(self.search_loans)
        # From / To date filters
        self.from_date = QDateEdit()
        self.from_date.setCalendarPopup(True)
        self.from_date.setDate(QDate.currentDate().addMonths(-1))
        self.to_date = QDateEdit()
        self.to_date.setCalendarPopup(True)
        self.to_date.setDate(QDate.currentDate())
        search_btn = QPushButton("Search")
        search_btn.clicked.connect(self.search_loans)
        refresh_btn = QPushButton("🔄 Refresh")
        refresh_btn.setStyleSheet("background-color: #4169e1; color: white;")
        refresh_btn.clicked.connect(self.view_loans_async)
        top_bar.addWidget(self.search_input)
        top_bar.addWidget(QLabel("From:"))
        top_bar.addWidget(self.from_date)
        top_bar.addWidget(QLabel("To:"))
        top_bar.addWidget(self.to_date)
        top_bar.addWidget(search_btn)
        top_bar.addWidget(refresh_btn)

        layout.addLayout(top_bar)

        # --- Table ---
        self.table = QTableWidget()
        self.table.setColumnCount(8)
        self.table.setRowCount(1)
        self.table.setItem(0, 0, QTableWidgetItem("Loading loans..."))
        self.table.setHorizontalHeaderLabels([
            "Loan No", "Member SNo", "Member Name",
            "Loan Amount", "Total Payable",
            "Loan Date", "Status","Action"
        ])

        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
            """)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        
        layout.addWidget(self.table)


    def showEvent(self, event):
        super().showEvent(event)

        if not hasattr(self, "_loaded"):
            self._loaded = True
            self.view_loans_async()

    def view_loans_async(self):
        from_dt = self.from_date.date().toPyDate()
        to_dt = self.to_date.date().toPyDate()

        

        self.worker = ViewLoansWorker(from_dt, to_dt)
        self.worker.finished.connect(self.apply_loans)
        self.worker.start()

    def apply_loans(self, rows):
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(rows))

        for i, r in enumerate(rows):
            loan_no = r["Loan_no"]

            self.table.setItem(i, 0, QTableWidgetItem(str(loan_no)))
            self.table.setItem(i, 1, QTableWidgetItem(str(r["SNo"])))
            self.table.setItem(i, 2, QTableWidgetItem(r.get("member_name", "")))
            self.table.setItem(i, 3, QTableWidgetItem(f"{r['Loan_Amt']:.2f}"))
            self.table.setItem(i, 4, QTableWidgetItem(f"{r['Total_Payable']:.2f}"))
            self.table.setItem(i, 5, QTableWidgetItem(str(r["Loan_Date"])))
            self.table.setItem(i, 6, QTableWidgetItem(r.get("Status", "")))

            btn = QPushButton("Reverse")
            btn.setStyleSheet("background-color: red; color: white;")

            btn.clicked.connect(lambda _, ln=loan_no: self.reverse_selected_loan(ln))

            if r.get("Status") == "Reversed":
                btn.setEnabled(False)

            user_id = self.current_user.get("user_id")
            if not user_id or not user_has_permission(user_id, "reverse_loan"):
                btn.setEnabled(False)

            self.table.setCellWidget(i, 7, btn)

        self.table.setUpdatesEnabled(True)

   
    


    def search_loans(self):
        keyword = self.search_input.text().strip()
        if not keyword:
            self.view_loans_async()
            return
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT l.Loan_no, l.SNo, m.name AS member_name,
                           l.Loan_Amt, l.Total_Payable,
                           l.Loan_Date, l.Status
                    FROM member_loans l
                    LEFT JOIN memberinfo m ON l.SNo = m.sno
                    WHERE l.Loan_no LIKE %s
                       OR l.SNo LIKE %s
                       OR m.name LIKE %s
                    ORDER BY l.Loan_Date DESC
                """, (f"%{keyword}%", f"%{keyword}%", f"%{keyword}%"))
                rows = cursor.fetchall()
            self.table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                self.table.setItem(i, 0, QTableWidgetItem(str(r["Loan_no"])))
                self.table.setItem(i, 1, QTableWidgetItem(str(r["SNo"])))
                self.table.setItem(i, 2, QTableWidgetItem(r.get("member_name","")))
                self.table.setItem(i, 3, QTableWidgetItem(f"{r['Loan_Amt']:.2f}"))
                self.table.setItem(i, 4, QTableWidgetItem(f"{r['Total_Payable']:.2f}"))
                self.table.setItem(i, 5, QTableWidgetItem(str(r["Loan_Date"])))
                self.table.setItem(i, 6, QTableWidgetItem(r.get("Status","")))
        finally:
            conn.close()

    def reverse_selected_loan(self, loan_no):
        username = self.current_user.get("username")
        user_id = self.current_user.get("user_id")
        row = self.table.currentRow()

        

        # --- Admin password ---
        password, ok = QInputDialog.getText(
            self, "Admin Confirmation", "Enter admin password:", QLineEdit.Password
        )
        if not ok:
            return

        # If current_user lacks username/user_id, ask for admin username
        if not username and not user_id:
            username, oku = QInputDialog.getText(self, "Admin Username", "Enter admin username:")
            if not oku or not username:
                return

        # prefer verifying by user_id when available (more reliable than username)
        user_identifier = user_id or username
        if not self.verify_admin_password(user_identifier, password):
            QMessageBox.critical(self, "Error", "Invalid password.")
            return

        # determine numeric user_id if missing in current_user
        uid = user_id
        if not uid and username:
            try:
                conn = get_connection()
                with conn.cursor() as cur:
                    cur.execute("SELECT user_id FROM users WHERE username = %s", (username,))
                    row = cur.fetchone()
                    if row:
                        uid = row.get("user_id") if isinstance(row, dict) else row[0]
            finally:
                try:
                    conn.close()
                except Exception:
                    pass

        if not uid or not user_has_permission(uid, "reverse_loan"):
            QMessageBox.warning(self, "Access Denied", "You do not have permission to reverse loans.")
            return

        # --- Reason ---
        reason, ok = QInputDialog.getText(
            self, "Reverse Loan", f"Enter reason for reversing loan {loan_no}:"
        )
        if not ok or not reason.strip():
            return

        # --- Confirm ---
        reply = QMessageBox.question(
            self, "Confirm Reversal", f"Are you sure you want to reverse loan {loan_no}?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return

        try:
            reason, ok = QInputDialog.getText(
                self, "Reverse Loan", f"Enter reason for reversing loan {loan_no}:"
            )
            if not ok or not reason.strip():
                return

            # --- Reverse loan ---
            conn = get_connection()
            manager = LoanReversalManager(conn, self.current_user)
            manager.reverse_loan(loan_no, reason)
            conn.close()

            QMessageBox.information(self, "Success", "Loan reversed successfully.")
            self.load_loans()

        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))


    def verify_admin_password(self, username, password):
        # Robust password verification: handle None/whitespace and different DB row shapes
        if not username or not password:
            return False

        conn = get_connection()
        cursor = conn.cursor()
        try:
            # Allow verifying by username OR user_id (identifier may be one of these)
            cursor.execute(
                "SELECT password_hash FROM users WHERE username = %s OR user_id = %s",
                (username.strip(), username.strip())
            )
            row = cursor.fetchone()

            if not row:
                return False

            # row may be dict-like or tuple-like depending on cursor; handle both
            if isinstance(row, dict):
                hashed_val = row.get("password_hash")
            else:
                hashed_val = row[0] if len(row) > 0 else None

            if not hashed_val:
                return False

            # Ensure bytes for bcrypt. Stored value may include extra chars if written incorrectly;
            # try to extract a bcrypt hash ($2b$... / $2a$... / $2y$...) from the value.
            if isinstance(hashed_val, bytes):
                hashed = hashed_val
            else:
                s = str(hashed_val).strip()
                # look for bcrypt hash pattern
                m = re.search(r"\$2[aby]\$[0-9A-Za-z./]{53}", s)
                if m:
                    hashed = m.group(0).encode("utf-8")
                else:
                    # fallback: encode whole string
                    hashed = s.encode("utf-8")

            plain = str(password).encode("utf-8")

            try:
                return bcrypt.checkpw(plain, hashed)
            except Exception:
                return False

        finally:
            conn.close()



def get_member_totals(sno):
    """
    Returns:
    {
      "contributions": total contributions (includes 'Contribution' + variants),
      "loan_balance": total remaining principal,
      "guaranteed": total guaranteed by this member
    }
    """
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            # 🔹 Total contributions (include all variants like 'Contribution - BNU')
            cursor.execute("""
                SELECT IFNULL(SUM(amount), 0) AS total_contrib
                FROM contributions
                WHERE SNo = %s
                  AND LOWER(TRIM(category)) LIKE 'contribution%%'
            """, (sno,))
            contrib = float(cursor.fetchone()["total_contrib"])

            # 🔹 Remaining principal per loan (Loan_Amt - total principal repaid)
            # Consider repayments except those reversed so offsets reduce the balance.
            
            
            cursor.execute("""
                SELECT 
                    IFNULL(SUM(l.Loan_Amt - IFNULL(r.total_repaid, 0)), 0) AS loan_balance
                FROM member_loans l
                LEFT JOIN (
                    SELECT 
                        Loan_no, 
                        SUM(principal) AS total_repaid
                    FROM loan_repayment
                    WHERE status IS NULL OR status != 'Reversed'
                    GROUP BY Loan_no
                ) r ON l.Loan_no = r.Loan_no
                WHERE l.SNo = %s
                  AND (l.Status IS NULL OR l.Status NOT IN ('Repaid','Closed','Reversed'))
            """, (sno,))


            # row = cursor.fetchone()

            # total_loan = float(row["total_loan"] or 0)
            # total_repaid = float(row["total_repaid"] or 0)

            #loan_balance = total_loan - total_repaid
            loan_balance = float(cursor.fetchone()["loan_balance"] or 0)

            # 🔹 Total guaranteed for others
            cursor.execute("""
                SELECT IFNULL(SUM(Guaranteed_Amount - IFNULL(Relieved, 0)), 0) AS total_guaranteed
                FROM loan_guarantor
                WHERE Guarantor_SNo = %s
            """, (sno,))
            guaranteed = float(cursor.fetchone()["total_guaranteed"])

        return {
            "contributions": contrib,
            "loan_balance": loan_balance,
            "guaranteed": guaranteed
        }

    finally:
        conn.close()

try:
    import pandas as pd
except Exception:
    pd = None  # we'll show clear error if missing



DEFAULT_COLUMN_ALIASES = {
    # Primary keys expected in the new import format
    # Member no (SNo) variations
    "sno": ["sno", "s.no", "s no", "sn no", "member no", "member_no", "memberno", "memberno", "member"],
    "loan_date": ["loan_date", "loan date", "date", "disbursement_date"],
    "p_roll_no": ["p_roll_no", "p_roll", "payroll", "pay_roll_no", "p_rollno", "payroll_no"],
    "member_name": ["member_name", "name", "member", "member name"],
    "amount": ["amount", "loan_amt", "loan amount", "loan_amount", "loanamt", "amount_ksh"],
    "instalments": ["instalments", "installments", "period", "periods", "no of months", "no_of_months", "term", "nper"],
    "int_rate": ["int_rate", "interest", "interest_rate", "rate", "interest %", "interest_percent"],
    "loan_type": ["loan_type", "loan type", "type"],
    "folio_no": ["folio_no", "folio", "folio number", "folio_no.", "folio no"],
    "instalment_avg": ["instalment_avg", "instalments_average", "avg_instalment", "principal_avg"]

}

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
            (count,)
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

        #top.addWidget(self.btn_preview)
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
        """Load allowed ledgers: PETTY CASH, Suspense, and Bank ledgers"""
    
        self.ledger_combo.clear()

        conn = get_connection()
        try:
            with conn.cursor() as cur:

                cur.execute("""
                    SELECT ledger_id, ledger_name
                    FROM ledgers
                    WHERE ledger_name IN ('PETTY CASH','Suspense')
                    OR category = 'Bank'
                    ORDER BY ledger_name
                """)

                rows = cur.fetchall()

                for row in rows:
                    ledger_id = row["ledger_id"] if isinstance(row, dict) else row[0]
                    ledger_name = row["ledger_name"] if isinstance(row, dict) else row[1]

                    self.ledger_combo.addItem(ledger_name, ledger_id)

        finally:
            conn.close()


    def select_file(self):
        filt = "Excel Files (*.xlsx *.xls);;CSV Files (*.csv);;JSON Files (*.json);;All Files (*)"
        path, _ = QFileDialog.getOpenFileName(self, "Select loans file", os.path.expanduser("~"), filt)
    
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

    #def _read_file_to_df(self) -> Optional["pd.DataFrame"]:
    def _read_file_to_df(self) -> Optional[Any]:
        if not self.filepath:
            QMessageBox.warning(self, "No file", "Please select a file first.")
            return None
        if pd is None:
            QMessageBox.critical(self, "Missing dependency", "pandas is required for import. Install: pip install pandas openpyxl")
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

        QMessageBox.warning(self, "Unsupported", "Could not detect file format. Choose correct format and try again.")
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
                        if _np is not None and (_np is not None and isinstance(v, (_np.integer, _np.floating))):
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

        if sno_col and loan_date_col and name_col and amount_col and inst_col and int_col:
            return True

        if raise_on_fail:
            QMessageBox.warning(
                self,
                "Missing columns",
                "Could not auto-detect required columns. Expected headers include:\n"
                "Member no (SNo), Loan Date,  Member_Name, Amount"
            )
        return False

    
    

    def import_to_db(self):
        """Insert previewed loans into member_loans. Transactional; shows summary."""
        
        
        posted_by = self.current_user.get("username")
        if self.ledger_combo.currentIndex() == -1:
            QMessageBox.warning(self, "Ledger Required", "Please select a payment ledger.")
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
            QMessageBox.No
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
        required = ["sno", "loan_date", "member_name", "amount", "instalments", "int_rate"]
        for r in required:
            if r not in mapping:
                QMessageBox.warning(self, "Missing Mapping", f"Required column missing: {r}")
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
                                loan_no = generate_new_loan_no()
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
                                    loan_date = datetime.strptime(str(loan_date_val), "%Y-%m-%d").date()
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
                            expected_end_date_date = add_months(effective_date_date, instalments)
                        except Exception:
                            expected_end_date_date = None

                        # payroll and member name (used for optional checks/updates)
                        #p_roll_no = str(row.get(mapping["p_roll_no"]) or "").strip()
                        p_roll_no = ""
                        if "p_roll_no" in mapping:
                            p_roll_no = str(row.get(mapping["p_roll_no"]) or "").strip()
                        member_name_in_file = str(row.get(mapping["member_name"]) or "").strip()

                        # loan type from file (save it)
                        loan_type_val = str(row.get(mapping.get("loan_type")) or "").strip()

                        folio_val = "CASH"

                        if "folio_no" in mapping:
                            folio_val = str(row.get(mapping["folio_no"]) or "").strip() or "CASH"

                        # Upsert: avoid duplicates on loan_no -> skip if exists
                        cur.execute("SELECT 1 FROM member_loans WHERE Loan_no = %s", (loan_no,))
                        if cur.fetchone():
                            # skip duplicate loan_no
                            continue

                        # --- Ensure monthly_pay, total_payable and description are defined ---
                        try:
                            if instalments > 0:
                                monthly_pay = calculate_monthly_payment(int_rate, instalments, loan_amt)
                                monthly_pay = float(round(monthly_pay, 2))
                                total_payable = float(round(monthly_pay * instalments, 2))
                            else:
                                monthly_pay = 0.0
                                total_payable = 0.0
                        except Exception:
                            monthly_pay = 0.0
                            total_payable = 0.0

                        # optional description column support (if present)
                        description = ""
                        if "description" in mapping:
                            description = str(row.get(mapping["description"]) or "")[:255]

                        # # Force account and folio for imported loans
                        # account_val = "Cash"
                        
                        # bank_val = None

                        # Insert loan
                        cur.execute("""
                            INSERT INTO member_loans
                            (Loan_no, SNo, Loan_Date, Effective_date, Loan_type,
                             Loan_Amt, Int_rate, Instalments, Monthly_pay,
                             Total_Payable, Expected_end_Date, Status, account, Bank, folio_no, p_roll_no, instalment_avg, posted_by)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """, (
                            loan_no,
                            sno, loan_date.strftime("%Y-%m-%d") if loan_date else None,
                            effective_date_date.strftime("%Y-%m-%d") if effective_date_date else None,
                            loan_type_val, float(loan_amt), float(int_rate),  instalments,
                            float(monthly_pay), float(total_payable),
                            expected_end_date_date.strftime("%Y-%m-%d") if expected_end_date_date else None,
                            "Pending", account_val, bank_val, folio_val, p_roll_no, float(instalment_avg), posted_by
                        ))
                        inserted += 1

                        # Make the corresponding double-entry in cashbook (same transaction)
                        try:
                            # Resolve ledger ids inside same transaction
                            cur.execute("SELECT ledger_id FROM ledgers WHERE ledger_name=%s", ("Loans Receivable",))
                            dl = cur.fetchone()
                            debit_ledger_id = dl["ledger_id"] if dl and "ledger_id" in dl else (dl[0] if dl else None)

                            

                            # cur.execute("SELECT ledger_id FROM ledgers WHERE ledger_name=%s", (credit_ledger_name,))
                            # cr = cur.fetchone()
                            # credit_ledger_id = cr["ledger_id"] if cr and "ledger_id" in cr else (cr[0] if cr else None)

                            tx_date = loan_date.strftime("%Y-%m-%d") if loan_date else date.today().strftime("%Y-%m-%d")
                            desc = f"Loan disbursement {sno} ({loan_no})"

                            cur.execute("""
                                INSERT INTO cashbook
                                (tx_date, source_table, source_id, member_no, description, folio_no,
                                 debit_amount, credit_amount, debit_ledger_id, credit_ledger_id,
                                 mode_of_pmt, bank, created_at)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                            """, (
                                tx_date, "member_loans", loan_no, sno, desc, folio_val,
                                float(loan_amt), float(loan_amt), debit_ledger_id, credit_ledger_id,
                                account_val, bank_val
                            ))
                        except Exception as cb_e:
                            # record but don't abort the whole batch
                            errors.append(f"Cashbook posting failed for {loan_no}: {cb_e}")

                        # Optionally update memberinfo payroll if provided and empty
                        if p_roll_no:
                            cur.execute("SELECT payroll, name FROM memberinfo WHERE sno=%s", (sno,))
                            mrow = cur.fetchone()
                            if mrow:
                                existing_payroll = mrow.get("payroll")
                                existing_name = (mrow.get("name") or "").strip()
                                # Update payroll when missing or different
                                if (not existing_payroll) or (existing_payroll != p_roll_no):
                                    cur.execute("UPDATE memberinfo SET payroll=%s WHERE sno=%s", (p_roll_no, sno))
                                # If member_name differs significantly, record a warning but do not fail
                                if member_name_in_file and existing_name and member_name_in_file.lower() not in existing_name.lower():
                                    errors.append(f"SNo {sno}: file name '{member_name_in_file}' does not match DB name '{existing_name}'")
                            else:
                                # member not found in memberinfo; log warning
                                errors.append(f"SNo {sno}: member record not found in memberinfo")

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







def save_loan_offset(
    repayment_id, date_str,    sno, account,    folio_no,
    loan_no, amount, bank_name=None, description=None, category=None, conn=None, posted_by=None
):
    """
    Save a full-offset Loan Repay, handle principal, interest,
    deficit (shortfall), and excess (contribution) in one atomic transaction.
    """
    
    def require_ledger(name):
        lid = get_ledger_id(name)
        if not lid:
            raise ValueError(f"Missing ledger: {name}")
        return lid

    external_conn = conn is not None
    if not external_conn:
        conn = get_connection()

    try:
        if not external_conn:
            conn.begin()

        with conn.cursor() as cursor:

            # ===============================
            # FETCH LOAN DETAILS
            # ===============================
            '''cursor.execute(
                "SELECT Loan_Amt, Int_rate FROM member_loans WHERE Loan_no=%s",
                (loan_no,)
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"Loan {loan_no} not found.")

            loan_amt = Decimal(str(row["Loan_Amt"]))
            rate = Decimal(str(row.get("Int_rate") or 0)) / Decimal("100")'''
            # Fetch loan details
            cursor.execute(
                "SELECT Loan_Amt, Int_rate FROM member_loans WHERE Loan_no=%s",
                (loan_no,)
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"Loan {loan_no} not found.")

            loan_amt = Decimal(str(row["Loan_Amt"]))
            rate = Decimal(str(row.get("Int_rate") or 0)) / Decimal("100")

            # ===============================
            # TOTAL PRINCIPAL PAID
            # ===============================
            cursor.execute(
                "SELECT IFNULL(SUM(principal),0) AS total_principal FROM loan_repayment WHERE Loan_no=%s",
                (loan_no,)
            )
            principal_paid = Decimal(str(cursor.fetchone()["total_principal"]))
            remaining_before = (loan_amt - principal_paid).quantize(Decimal("0.01"))

            if remaining_before <= 0:
                raise ValueError("Loan already cleared.")

            payment = Decimal(str(amount)).quantize(Decimal("0.01"))
            if payment <= 0:
                raise ValueError("Payment must be greater than zero.")

            # ===============================
            # FIRST REPAYMENT → INTEREST
            # ===============================
            '''cursor.execute("SELECT COUNT(*) AS cnt FROM loan_repayment WHERE Loan_no=%s", (loan_no,))
            repayment_count = cursor.fetchone()["cnt"]

            interest_applied = Decimal("0.00")
            if repayment_count == 0:
                interest_applied = (remaining_before * rate).quantize(Decimal("0.01"))

            total_due = (remaining_before + interest_applied).quantize(Decimal("0.01"))'''

            # Check if any repayment exists
            cursor.execute(
                "SELECT COUNT(*) AS cnt FROM loan_repayment WHERE Loan_no=%s",
                (loan_no,)
            )
            repayment_count = cursor.fetchone()["cnt"]

            # Interest only applies if this is the first repayment
            interest_applied = (remaining_before * rate).quantize(Decimal("0.01")) if repayment_count == 0 else Decimal("0.00")

            # Total due for this repayment
            total_due = (remaining_before + interest_applied).quantize(Decimal("0.01"))

            # ===============================
            # DETERMINE DEFICIT / EXCESS
            # ===============================
            if payment >= total_due:
                excess_amount = (payment - total_due).quantize(Decimal("0.01"))
                deficit_amount = Decimal("0.00")
                cash_used = total_due
            else:
                excess_amount = Decimal("0.00")
                deficit_amount = (total_due - payment).quantize(Decimal("0.01"))
                cash_used = payment

            principal_applied = remaining_before
            interest_paid = interest_applied
            remaining_after = Decimal("0.00")

            # ===============================
            # SAVE REPAYMENT RECORD
            # ===============================
            cursor.execute("""
                INSERT INTO loan_repayment
                (repayment_id, category, Description, Loan_no,
                 repayment_date, SNo, payment_amount,
                 principal, loan_interest,
                 remaining_balance, account, Bank, folio_no, posted_by)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                repayment_id,
                category or "Loan Offset",
                description or "Loan Offset",
                loan_no, date_str, sno,
                float(total_due),
                float(principal_applied),
                float(interest_paid),
                float(remaining_after),
                account,  bank_name,
                folio_no, posted_by
            ))

            # ===============================
            # SETUP LEDGERS
            # ===============================
            loans_ledger = require_ledger("Loans Receivable")
            interest_ledger = require_ledger("Interest Income")
            contribution_ledger = require_ledger("Contribution")

            if account == "Cash":
                cash_ledger = require_ledger("PETTY CASH")
                bank_for_post = None
            elif account == "Bank":
                cash_ledger = require_ledger(bank_name)
                bank_for_post = bank_name
            else:
                cash_ledger = None
                bank_for_post = None

            # ===============================
            # 1. POST CASH / BANK ENTRIES
            # ===============================
            if cash_used > 0 and cash_ledger:
                # Principal
                post_double_entry(
                    date=date_str,
                    amount=float(min(cash_used, remaining_before)),
                    debit_ledger=cash_ledger,
                    credit_ledger=loans_ledger,
                    source_table="loan_repayment",
                    source_id=repayment_id,
                    description=f"Loan Offset {loan_no}",
                    folio_no=folio_no,
                    mode=account,
                    bank_name=bank_for_post,
                    member_no=sno,
                    conn=conn
                )

                # Interest
                if interest_paid > 0:
                    post_double_entry(
                        date=date_str,
                        amount=float(interest_paid),
                        debit_ledger=cash_ledger,
                        credit_ledger=interest_ledger,
                        source_table="loan_repayment",
                        source_id=repayment_id,
                        description=f"Loan Interest {loan_no}",
                        folio_no=folio_no,
                        mode=account,
                        bank_name=bank_for_post,
                        member_no=sno,
                        conn=conn
                    )

            # ===============================
            # 2. DEFICIT → CONTRIBUTION
            # ===============================
            if deficit_amount > 0:
                principal_deficit = min(deficit_amount, remaining_before)
                post_double_entry(
                    date=date_str,
                    amount=float(principal_deficit),
                    debit_ledger=contribution_ledger,
                    credit_ledger=loans_ledger,
                    source_table="loan_repayment",
                    source_id=repayment_id,
                    description=f"Loan deficit offset {loan_no}",
                    folio_no=folio_no,
                    mode="Journal",
                    bank_name=None,
                    member_no=sno,
                    conn=conn
                )
                interest_deficit = deficit_amount - principal_deficit
                if interest_deficit > 0:
                    post_double_entry(
                        date=date_str,
                        amount=float(interest_deficit),
                        debit_ledger=contribution_ledger,
                        credit_ledger=interest_ledger,
                        source_table="loan_repayment",
                        source_id=repayment_id,
                        description=f"Interest deficit offset {loan_no}",
                        folio_no=folio_no,
                        mode="Journal",
                        bank_name=None,
                        member_no=sno,
                        conn=conn
                    )

            # ===============================
            # 3. EXCESS → CONTRIBUTION
            # ===============================
            if excess_amount > 0:
                post_double_entry(
                    date=date_str,
                    amount=float(excess_amount),
                    debit_ledger=cash_ledger,
                    credit_ledger=contribution_ledger,
                    source_table="loan_repayment",
                    source_id=repayment_id,
                    description=f"Excess to contribution {loan_no}",
                    folio_no=folio_no,
                    mode=account,
                    bank_name=bank_for_post,
                    member_no=sno,
                    conn=conn
                )

            # ===============================
            # 4. CLOSE LOAN
            # ===============================
            cursor.execute("UPDATE member_loans SET Status='Closed' WHERE Loan_no=%s", (loan_no,))

        if not external_conn:
            conn.commit()

        return True

    except Exception as e:
        if not external_conn:
            conn.rollback()
        raise Exception(f"Loan offset failed: {e}")

    finally:
        if not external_conn:
            conn.close()


class MassLoanWorker(QThread):
    finished = pyqtSignal(dict)

    def run(self):
        data = {}
        conn = get_connection()
        try:
            with conn.cursor() as c:
                # Members
                c.execute("SELECT sno, name FROM memberinfo")
                data["members"] = c.fetchall()

                # Banks
                c.execute("SELECT Bank_name FROM banks ORDER BY Bank_name")
                data["banks"] = [r["Bank_name"] for r in c.fetchall()]

        finally:
            conn.close()

        self.finished.emit(data)

# --- REPLACEMENT: Updated massLoanDialog class with loan-repayment behaviour ---
class massLoanDialog(QMainWindow):
    def __init__(self,  parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user

        self.setWindowTitle("Loan Repay")
        self.setFixedSize(760, 400)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.guarantor_subwindow = None  # Track the MDI subwindow

        self._parent = parent
        # internal storage for repayment items the user adds to the table
        self.repayment_items = []  # list of dicts: {loan_no, loan_amt, remaining_before, payment, remaining_after, extra_contribution}
        self.allow_overpay = True
        

        # Central widget holds the form layout
        central = QWidget()
        self.setCentralWidget(central)
        self.layout = QFormLayout(central)


        self.setup_ui()
        QTimer.singleShot(0, self.load_data_async)



    def setup_ui(self):
        # keep the main form layout
        #self.layout = QFormLayout(self)

        # We'll group the top inputs into a 2-column grid:
        top_container = QWidget()
        top_grid = QGridLayout(top_container)
        top_grid.setContentsMargins(0, 0, 0, 0)
        top_grid.setSpacing(8)

        # Left column -- vertical form for Loan Date .. Amount
        left_widget = QWidget()
        left_form = QFormLayout(left_widget)
        left_form.setContentsMargins(0, 0, 0, 0)
        left_form.setSpacing(6)

        # --- Loan Date --- (used for repayments)
        self.loan_date_edit = QDateEdit()
        self.loan_date_edit.setCalendarPopup(True)
        self.loan_date_edit.setSpecialValueText("Select Date")
        self.loan_date_edit.setDate(QDate.currentDate())
        left_form.addRow("Date:", self.loan_date_edit)

        # --- Member ---
        self.sno_combo = QComboBox()
        self.sno_combo.setEditable(False)
        self.sno_combo.setInsertPolicy(QComboBox.NoInsert)
        self.sno_combo.setFocusPolicy(Qt.StrongFocus)
        self.sno_combo.setMaxVisibleItems(8)
        self.sno_combo.setModelColumn(0)
        self.sno_combo.addItem("Select Member", None)
        try:
            placeholder = self.sno_combo.model().item(0)
            placeholder.setFlags(placeholder.flags() & ~Qt.ItemIsEnabled)
        except Exception:
            pass
        left_form.addRow("Member:", self.sno_combo)

        # Connect member change to both internal handling and to enable/disable Add Loan
        self.sno_combo.currentIndexChanged.connect(self.update_member_name)
        self.sno_combo.currentIndexChanged.connect(self._update_addloan_button_state)

        # --- Amount input (amount available to apply to loans / contributions) ---
        self.loan_amt_input = QLineEdit()
        self.loan_amt_input.setFixedSize(200, 35)
        self.loan_amt_input.setPlaceholderText("Amount to Pay")
        self.loan_amt_input.textChanged.connect(self.on_loan_amt_changed)
        validator = QDoubleValidator(0.0, 1e12, 2)
        self.loan_amt_input.setValidator(validator)
        left_form.addRow("Amount:", self.loan_amt_input)

        # Add Loan (select pending loan) button
        self.massloan_btn = QPushButton("➕ Add Loan")
        self.massloan_btn.setStyleSheet("background-color: #00FFFF; color: blue;")
        self.massloan_btn.setFixedSize(200, 40)
        # start disabled until member + positive amount provided
        self.massloan_btn.setEnabled(False)
        self.massloan_btn.setToolTip("Please select a member and enter an amount to enable")
        self.massloan_btn.clicked.connect(self.open_pending_loans_dialog)
        left_form.addRow(self.massloan_btn)

        # Right column -- payment account
        right_widget = QWidget()
        right_form = QFormLayout(right_widget)
        right_form.setContentsMargins(0, 0, 0, 0)
        right_form.setSpacing(6)

        # --- Payment Mode / Account ---
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Bank", "Cash", "Suspense"])
        right_form.addRow("Account:", self.mode_combo)

        # --- Bank Name ---
        self.bank_combo = QComboBox()
        right_form.addRow("Bank:", self.bank_combo)

        # --- Folio ---
        self.folio_input = QLineEdit()
        self.folio_input.setPlaceholderText("Enter folio number")
        self.folio_input.setFixedSize(200, 25)
        right_form.addRow("Folio No:", self.folio_input)

        # toggle Bank combo depending on mode
        def on_mode_changed(text):
            self.bank_combo.setEnabled(text == "Bank")
            if text == "Cash":
                self.folio_input.setText("CASH")
                self.folio_input.setReadOnly(False)
            else:
                self.folio_input.clear()
                self.folio_input.setReadOnly(False)
        self.mode_combo.currentTextChanged.connect(on_mode_changed)

        top_grid.addWidget(left_widget, 0, 0)
        top_grid.addWidget(right_widget, 0, 1)
        top_grid.setColumnStretch(0, 3)
        top_grid.setColumnStretch(1, 1)
        self.layout.addRow(top_container)

        # sizing
        btn_size = QSize(200, 30)
        self.loan_date_edit.setFixedSize(btn_size)
        self.sno_combo.setFixedSize(btn_size)
        self.mode_combo.setFixedSize(btn_size)
        self.bank_combo.setFixedSize(btn_size)
        self.folio_input.setFixedSize(btn_size)

        # --- Loans Table (repayments selected) ---
        loan_label = QLabel("Selected Repayments:")
        loan_label.setStyleSheet("font-weight: bold;")
        self.layout.addRow(loan_label)

        self.massloan_table = QTableWidget()
        self.massloan_table.setColumnCount(6)
        self.massloan_table.setHorizontalHeaderLabels(["Loan_no", "Loan_Amount", "Remaining Before", "Interest", "Payment",  "Remove"])
        self.massloan_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.layout.addRow(self.massloan_table)

        # Summary / Remaining amount (amount left after adding payments)
        summary_h = QHBoxLayout()
        self.total_payment_label = QLabel("0.00")
        self.leftover_label = QLabel("0.00")
        summary_h.addWidget(QLabel("Total Applied:"))
        summary_h.addWidget(self.total_payment_label)
        summary_h.addSpacing(60)
        summary_h.addWidget(QLabel("Leftover:"))
        summary_h.addWidget(self.leftover_label)
        self.layout.addRow(summary_h)

        # Buttons: Recover (apply current added items), Recover All (apply across all pending loans)
        
        btn_layout = QHBoxLayout()

        # 🔥 add a stretch FIRST (pushes everything to the right)
        btn_layout.addStretch(1)

        self.recover_btn = QPushButton("💾 OffSet Loan")
        self.recover_btn.setStyleSheet("background-color: #00FFFF; color: blue;")
        self.recover_btn.setFixedSize(150, 35)
        self.recover_btn.clicked.connect(self.apply_selected_repayments)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setStyleSheet("background-color: #dc143c; color: white;")
        cancel_btn.setFixedSize(150, 35)
        cancel_btn.clicked.connect(lambda: close_parent_subwindow(self))

        # add buttons AFTER stretch
        btn_layout.addWidget(self.recover_btn)
        btn_layout.addWidget(cancel_btn)

        self.layout.addRow(btn_layout)

        # internal initial state
        self.repayment_items = []
        # ensure the Add Loan button state is correct on startup
        self._update_addloan_button_state()

    def load_data_async(self):
        self.worker = MassLoanWorker()
        self.worker.finished.connect(self.apply_massloan_data)
        self.worker.start()


    def apply_massloan_data(self, data):
        # MEMBERS
        self.sno_combo.blockSignals(True)
        self.sno_combo.clear()
        self.sno_combo.addItem("Select Member", None)

        for m in data["members"]:
            self.sno_combo.addItem(m["name"], m["sno"])

        self.sno_combo.blockSignals(False)

        # BANKS
        self.bank_combo.clear()
        self.bank_combo.addItem("Select Bank", None)

        for b in data["banks"]:
            self.bank_combo.addItem(b, b)

    
    def _update_addloan_button_state(self, *args):
        """
        Enable the 'Add Loan' button only when:
          - a member is selected (self.sno_combo.currentData() is truthy)
          - loan_amt_input contains a positive numeric value
        This prevents opening the pending-loans dialog before the required inputs exist.
        Accepts optional positional args so it can be used as a slot.
        """
        enabled = False
        try:
            sno = self.sno_combo.currentData()
            amt_text = (self.loan_amt_input.text() or "").replace(",", "").strip()
            amt = float(amt_text) if amt_text else 0.0
            enabled = bool(sno) and (amt > 0)
        except Exception:
            enabled = False

        try:
            self.massloan_btn.setEnabled(enabled)
            if enabled:
                self.massloan_btn.setToolTip("")
            else:
                self.massloan_btn.setToolTip("Please select a member and enter a valid amount before adding loans.")
        except Exception:
            pass



    def load_banks(self):
        """Fill the Bank combo with names from the banks table."""
        try:
            conn = get_connection()
            with conn.cursor() as c:
                c.execute("SELECT Bank_name FROM banks ORDER BY Bank_name")
                rows = c.fetchall()
                self.bank_combo.clear()
                self.bank_combo.addItem("Select Bank", None)
                # make placeholder non-selectable
                item = self.bank_combo.model().item(0)
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
                for r in rows:
                    self.bank_combo.addItem(r["Bank_name"], r["Bank_name"])
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load banks: {e}")
        finally:
            if 'conn' in locals():
                conn.close()


    def load_members(self):
        """
        Populate the member combo using shared `get_members()`.

        Handles both:
          - a list of dicts: [{'sno':..., 'name':...}, ...]
          - a list of tuples: [(name, sno), ...] (older variants)
        """
        self.sno_combo.blockSignals(True)
        self.sno_combo.clear()
        self.sno_combo.addItem("Select Member", None)

        # disable placeholder so it can’t be selected
        try:
            placeholder = self.sno_combo.model().item(0)
            placeholder.setFlags(placeholder.flags() & ~Qt.ItemIsEnabled)
        except Exception:
            pass

        try:
            members = get_members()  # shared helper imported at top of file

            if not members:
                # nothing to add
                self.sno_combo.setCurrentIndex(0)
                return

            # Detect common shapes and populate
            first = members[0]
            if isinstance(first, tuple) or isinstance(first, list):
                # assume (name, sno) or (sno, name) — attempt best guess
                for entry in members:
                    if len(entry) >= 2:
                        # prefer (name, sno)
                        name, sno = entry[0], entry[1]
                    else:
                        continue
                    self.sno_combo.addItem(f"{name}", sno)
            elif isinstance(first, dict):
                for m in members:
                    sno = m.get("sno") or m.get("SNo") or m.get("SNo".lower())
                    name = m.get("name") or m.get("Name") or ""
                    self.sno_combo.addItem(f"{name}", sno)
            else:
                # fallback: string list
                for v in members:
                    self.sno_combo.addItem(str(v), v)

        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load members: {e}")
        finally:
            self.sno_combo.setCurrentIndex(0)
            self.sno_combo.blockSignals(False)
    # -------------------------
    # UI helpers
    # -------------------------
    def update_summary(self):
        try:
            entered = float(self.loan_amt_input.text().replace(",", "") or 0)
        except Exception:
            entered = 0.0

        # Ensure principal & interest are numeric
        total_principal = sum(float(item.get("principal") or 0) for item in self.repayment_items)
        total_interest = sum(float(item.get("interest") or 0) for item in self.repayment_items)

        # Total required to clear all loans
        total_required = sum(
            float(item.get("Remaining_before") or 0) + float(item.get("interest") or 0)
            for item in self.repayment_items
        )

        # Actual applied by user
        total_applied = total_principal + total_interest

        # 🔥 DEFICIT / SURPLUS LOGIC
        difference = entered - total_required

        # If difference positive → leftover, if negative → amount to deduct
        leftover_display = difference
        if difference >= 0:
            label_text = f"{leftover_display:,.2f} (excess)"
        else:
            label_text = f"{leftover_display:,.2f} (deduct from contribution)"

        # UI updates
        self.total_payment_label.setText("{:,.2f}".format(total_applied))
        self.leftover_label.setText(label_text)

        # Store values for later use
        self.remaining_amount = leftover_display       # can be negative
        self.deficit_amount = abs(difference) if difference < 0 else 0.0



    def on_loan_amt_changed(self, text):
        """
        Format the amount as the user types while preserving in-progress decimal input,
        then reallocate the entered amount across any already-added repayment items.

        Behaviour:
        - Keeps any digits after a typed decimal point intact (so user can type "12." then "12.3").
        - Adds thousand separators to the integer part only.
        - Preserves cursor position as much as possible.
        - After formatting, updates `self.repayment_items` payments and "Remaining after"
          using a simple FIFO allocation: fill the first added loan up to its remaining_before,
          then the next, etc.
        """
        try:
            cursor_pos = self.loan_amt_input.cursorPosition()
        except Exception:
            cursor_pos = None

        # remove existing commas for processing
        clean = text.replace(",", "")

        # nothing to do for empty input, but still reallocate to zero
        if clean == "":
            # Reset formatting to empty and reallocate (will set payments to 0)
            # Avoid blocking signals here; we don't change the field text if empty
            try:
                self._reallocate_payments(0.0)
            except Exception:
                pass
            # Ensure Add Loan button state is updated when user clears the field
            try:
                self._update_addloan_button_state()
            except Exception:
                pass
            return

        formatted = text  # fallback = original

        try:
            # If user has typed a decimal point, preserve the fractional part as-is
            if "." in clean:
                int_part, frac_part = clean.split(".", 1)
                # allow leading dot (".5" -> "0.5")
                if int_part == "":
                    int_part = "0"

                # Format integer part with commas (safe conversion)
                int_formatted = "{:,}".format(int(int_part))
                formatted = int_formatted + "." + frac_part
            else:
                # No decimal typed — format whole number (no decimals shown while typing)
                # Allow incomplete leading zeros by converting to int
                formatted = "{:,}".format(int(clean))

        except Exception:
            # If conversion fails (user typed invalid chars), don't change the text
            formatted = text

        # Apply only when changed to avoid infinite recursion
        if formatted != text:
            self.loan_amt_input.blockSignals(True)
            self.loan_amt_input.setText(formatted)
            self.loan_amt_input.blockSignals(False)

            # Attempt to restore cursor position sensibly
            if cursor_pos is not None:
                # compute delta and move cursor accordingly
                delta = len(formatted) - len(text)
                new_pos = max(0, cursor_pos + delta)
                try:
                    self.loan_amt_input.setCursorPosition(new_pos)
                except Exception:
                    pass

        # Parse numeric value and reallocate across repayment_items
        try:
            pool = float(clean)
        except Exception:
            pool = 0.0

        try:
            self._reallocate_payments(pool)
        except Exception:
            # Fallback: update summary only if reallocation fails
            try:
                self.update_summary()
            except Exception:
                pass

        # Ensure the Add Loan button enablement is always refreshed after typing
        try:
            self._update_addloan_button_state()
        except Exception:
            pass


    



    def _reallocate_payments(self, total_pool: float):
        """
        Correct allocation logic:
        - FIFO allocation
        - Loans are ALWAYS cleared fully (offset mode)
        - Deficit comes from contribution (NOT cash)
        - Excess becomes contribution
        """

        self.deficit_amount = 0.0
        self.leftover_contribution = 0.0

        pool = Decimal(str(total_pool or 0)).quantize(Decimal("0.01"), ROUND_HALF_UP)

        if not getattr(self, "repayment_items", None):
            try:
                self.update_summary()
            except Exception:
                pass
            return

        for idx, item in enumerate(self.repayment_items):

            remaining_before = Decimal(str(item.get("Remaining_before", 0) or 0)).quantize(
                Decimal("0.01"), ROUND_HALF_UP
            )

            if remaining_before <= 0:
                item.update({
                    "payment": 0.0,
                    "principal": 0.0,
                    "interest": 0.0,
                    "Remaining_after": float(remaining_before)
                })
                continue

            # 🔹 Get interest
            '''loan_amount = Decimal(item.get("Loan_amt") or 0)  # already numeric
            rate = Decimal(item.get("Interest_rate") or 0) / Decimal("100")  # 1.3 → 0.013
            interest = (loan_amount * rate).quantize(Decimal("0.01"), ROUND_HALF_UP)'''

            # 🔹 Get interest
            if item.get("HasRepayment", False):
                interest = Decimal("0.00")
            else:
                loan_amount = Decimal(item.get("Loan_amt") or 0)  # already numeric
                rate = Decimal(item.get("Interest_rate") or 0) / Decimal("100")  # 1.3 → 0.013
                interest = (loan_amount * rate).quantize(Decimal("0.01"), ROUND_HALF_UP)


            total_due = (remaining_before + interest).quantize(Decimal("0.01"), ROUND_HALF_UP)

            # =========================================
            # CASE 1: CASH IS ENOUGH → NORMAL PAYMENT
            # =========================================
            if pool >= total_due:
                principal = remaining_before
                payment_used = total_due
                deficit = Decimal("0.00")

                pool -= payment_used

            # =========================================
            # CASE 2: CASH NOT ENOUGH → DEFICIT
            # =========================================
            else:
                principal = remaining_before
                payment_used = pool  # only available cash
                deficit = (total_due - pool).quantize(Decimal("0.01"), ROUND_HALF_UP)

                self.deficit_amount += float(deficit)

                pool = Decimal("0.00")

            # =========================================
            # NO EXCESS PER LOAN (handled globally)
            # =========================================
            contribution = Decimal("0.00")

            # Save results
            item["principal"] = float(principal)
            item["interest"] = float(interest)
            item["payment"] = float(payment_used)
            item["Remaining_after"] = 0.0  # always cleared

            # UI update
            if hasattr(self, "massloan_table") and idx < self.massloan_table.rowCount():
                try:
                    self.massloan_table.setItem(idx, 3, QTableWidgetItem(f"{interest:,.2f}"))
                    self.massloan_table.setItem(idx, 4, QTableWidgetItem(f"{payment_used:,.2f}"))
                    self.massloan_table.setItem(idx, 5, QTableWidgetItem("0.00"))
                except Exception:
                    pass

        # =========================================
        # GLOBAL EXCESS → CONTRIBUTION
        # =========================================
        if pool > 0:
            self.leftover_contribution = float(pool)

        # Clear unused UI rows
        if hasattr(self, "massloan_table"):
            for r in range(len(self.repayment_items), self.massloan_table.rowCount()):
                try:
                    self.massloan_table.setItem(r, 3, QTableWidgetItem("0.00"))
                    self.massloan_table.setItem(r, 4, QTableWidgetItem("0.00"))
                    self.massloan_table.setItem(r, 5, QTableWidgetItem("0.00"))
                except Exception:
                    pass

        try:
            self.update_summary()
        except Exception:
            pass


    

    # -------------------------
    def apply_selected_repayments(self):
        """
        Collects repayment data from UI and calls save_loan_offset
        for each item in self.repayment_items. Handles transaction and
        leftover contribution automatically.
        """
        if not self.repayment_items:
            QMessageBox.warning(self, "Nothing to Recover", "Add at least one loan/payment before Recover.")
            return

        # 🔥 Build loan summary for confirmation
        loan_summary = "\n".join(
            [f"{it['Loan_no']} → {it['payment']}" for it in self.repayment_items[:10]]
        )

        if len(self.repayment_items) > 10:
            loan_summary += f"\n... and {len(self.repayment_items) - 10} more"

        reply = QMessageBox.question(
            self,
            "Confirm Loan Offset",
            f"Are you sure you want to offset the following loan(s)?\n\n"
            f"{loan_summary}\n\n"
            f"Total Items: {len(self.repayment_items)}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply != QMessageBox.Yes:
            return

        
        sno = self.sno_combo.currentData()
        if not sno:
            QMessageBox.warning(self, "Validation", "Member not selected.")
            return
        mode = self.mode_combo.currentText()
        bank = self.bank_combo.currentText().strip()
        folio = self.folio_input.text().strip()
        if mode == "Bank" and not bank:
            QMessageBox.warning(self, "Input Required", "Please select a bank for Bank account.")
            self.bank_combo.setFocus()
            return False

        if mode == "Suspense" and not folio:
            QMessageBox.warning(self, "Input Required", "Please enter a folio number for Suspense account.")
            self.folio_input.setFocus()
            return False

        # You can also enforce folio for Bank if needed
        if mode == "Bank" and not folio:
            QMessageBox.warning(self, "Input Required", "Please Select a Bank & folio no for Bank account.")
            self.folio_input.setFocus()
            return False


        account = self.mode_combo.currentText()
        folio_no = self.folio_input.text().strip().upper()
        bank_name = self.bank_combo.currentText().strip() if self.bank_combo.isEnabled() else None
        date_str = self.loan_date_edit.date().toString("yyyy-MM-dd")

        conn = get_connection()
        errors = []

        
        posted_by = self.current_user["username"]

        try:
            conn.begin()
            # Reserve a block of repayment ids using the same connection/transaction.
            # This avoids generate_repayment_id() reading stale max values from another connection.
            with conn.cursor() as c:
                c.execute("""
                    SELECT IFNULL(MAX(CAST(SUBSTRING(repayment_id, 5) AS UNSIGNED)), 0) AS mx
                    FROM loan_repayment
                    WHERE repayment_id LIKE 'LRP-%'
                    FOR UPDATE
                """)
                row = c.fetchone()
                next_rep = int(row["mx"] or 0) + 1

            # Loop through repayment items
            for it in self.repayment_items:
                #repayment_id = generate_repayment_id()  # Your unique ID generator
                loan_no = it["Loan_no"]
                payment_amount = float(it["payment"])

                try:
                    # Build unique repayment id using the per-transaction counter
                    repayment_id = f"LRP-{next_rep:07d}"
                    next_rep += 1

                    save_loan_offset(
                        #trans_no=None,
                        repayment_id=repayment_id,
                        date_str=date_str,
                        sno=sno,
                        account=account,
                        folio_no=folio_no,
                        loan_no=it["Loan_no"],
                        amount=it.get("payment"),
                        bank_name=bank_name,
                        description="Loan Offset",
                        category="Loan Offset",
                        conn=conn,
                        posted_by=posted_by
                    )
                except Exception as e:
                    errors.append(f"{it['Loan_no']}: {e}")
                    break

            

            if errors:
                conn.rollback()
                QMessageBox.critical(self, "Errors Occurred", "\n".join(errors))
            
            # Handle leftover contribution (excess cash)
            leftover = getattr(self, "remaining_amount", 0)
            if leftover > 0:
                save_contribution_and_cashbook(
                    trans_no=generate_tr_no(conn),
                    date_str=date_str,
                    sno=sno,
                    account_ui=account,
                    folio_no=folio_no,
                    amount=float(leftover),
                    description="Contribution (loan offset excess)",
                    bank_name=bank_name,
                    mode=account,
                    ledger_name="Contribution",
                    category="Contribution",
                    conn=conn,
                    posted_by=posted_by
                )

            conn.commit()
            QMessageBox.information(self, "Success", "Loan Offset posted successfully.")
            self.repayment_items.clear()
            self.massloan_table.setRowCount(0)
            self.update_summary()

        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            QMessageBox.critical(self, "Error", f"Operation failed: {e}")
        finally:
            conn.close()


    def add_selected_loan(self, loan_no: str, loan_amt: float, remaining_before: float, interest_rate: float):
        """
        Add a loan to the repayment table.
        Allocation of payment and interest is handled centrally in _reallocate_payments().
        """

        loan_no_norm = str(loan_no).strip()

        # Prevent duplicates
        for existing in self.repayment_items:
            if str(existing.get("Loan_no", "")).strip() == loan_no_norm:
                QMessageBox.information(self, "Already Added", f"Loan {loan_no_norm} is already added.")
                return
        
            #Added
        # -------------------------
        # Check if loan has any repayment
        # -------------------------
        has_repayment = False
        try:
            cursor = get_connection().cursor()
            cursor.execute("SELECT COUNT(*) AS cnt FROM loan_repayment WHERE Loan_no=%s", (loan_no_norm,))
            has_repayment = cursor.fetchone()["cnt"] > 0
            cursor.close()
        except Exception:
            has_repayment = False

        # -------------------------
        # Raw data
        # -------------------------
        item = {
            "Loan_no": loan_no_norm,
            "Loan_amt": float(loan_amt),
            "Remaining_before": float(remaining_before),
            "Interest_rate": float(interest_rate),  # store rate per month
            "principal": 0.0,
            "interest": 0.0,
            "payment": 0.0,
            "Remaining_after": float(remaining_before),
            "HasRepayment": has_repayment,
        }

        self.repayment_items.append(item)

        # -------------------------
        # UI Row
        # -------------------------
        row = self.massloan_table.rowCount()
        self.massloan_table.insertRow(row)

        self.massloan_table.setItem(row, 0, QTableWidgetItem(item["Loan_no"]))
        self.massloan_table.setItem(row, 1, QTableWidgetItem(f"{item['Loan_amt']:,.2f}"))
        self.massloan_table.setItem(row, 2, QTableWidgetItem(f"{item['Remaining_before']:,.2f}"))
        self.massloan_table.setItem(row, 3, QTableWidgetItem("0.00"))  # interest (updated later)
        self.massloan_table.setItem(row, 4, QTableWidgetItem("0.00"))  # payment (updated later)
        #self.massloan_table.setItem(row, 5, QTableWidgetItem(f"{item['Remaining_after']:,.2f}"))

        # Remove button
        btn = QPushButton("Remove")
        btn.setStyleSheet("background-color: red; color: white;")

        

        btn.clicked.connect(self.remove_loan)
        self.massloan_table.setCellWidget(row, 5, btn)

        # -------------------------
        # Recalculate allocations
        # -------------------------
        try:
            total_pool = float(self.loan_amt_input.text().replace(",", "") or 0)
        except Exception:
            total_pool = 0.0

        self._reallocate_payments(total_pool)

        # Select newly added row
        try:
            self.massloan_table.selectRow(row)
        except Exception:
            pass

        self._update_addloan_button_state()





    # -------------------------
    # Add / list pending loans
    # -------------------------
    def open_pending_loans_dialog(self):
        """Open Add Loan dialog as an MDI subwindow inside the main window."""

        # 1️⃣ Get parent main window and its MDI area
        main_window = self.window()  # assumes this dialog is inside a main window
        mdi_area = getattr(main_window, "mdi_area", None)
        if mdi_area is None:
            mdi_area = QMdiArea()
            main_window.setCentralWidget(mdi_area)
            main_window.mdi_area = mdi_area

        # 2️⃣ Check if already open
        existing = getattr(main_window, "massloan_subwindow", None)
        try:
            if existing and existing.isVisible():
                mdi_area.setActiveSubWindow(existing)
                existing.widget().raise_()
                existing.widget().activateWindow()
                return
        except Exception:
            main_window.massloan_subwindow = None

        # 3️⃣ Create the Add Loan widget
        widget = QWidget()
        widget.setWindowTitle("Select Loan to Apply Payment")
        layout = QVBoxLayout(widget)

        table = QTableWidget()
        table.setColumnCount(4)  # include interest rate column
        table.setHorizontalHeaderLabels(["Loan No", "Remaining Balance", "Loan Amount", "Interest %"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)
        layout.addWidget(table)

        # Fill pending loans
        sno = self.sno_combo.currentData()
        pending = get_all_pending_loans(sno, as_of_date=self.loan_date_edit.date().toPyDate())
        for r, loan in enumerate(pending):
            table.insertRow(r)
            table.setItem(r, 0, QTableWidgetItem(str(loan["Loan_no"])))
            table.setItem(r, 1, QTableWidgetItem("{:,.2f}".format(float(loan["Remaining"]))))
            table.setItem(r, 2, QTableWidgetItem("{:,.2f}".format(float(loan["Loan_Amt"]))))
            table.setItem(r, 3, QTableWidgetItem("{:.2f}".format(float(loan.get("Int_rate", 0)))))  # interest rate

        # Buttons
        btn_h = QHBoxLayout()
        ok = QPushButton("Add Selected")
        cancel = QPushButton("Cancel")
        btn_h.addWidget(ok)
        btn_h.addWidget(cancel)
        layout.addLayout(btn_h)

        # 4️⃣ Wrap in MDI subwindow
        sub = QMdiSubWindow()
        sub.setWidget(widget)
        sub.setWindowTitle("Add Loan")
        sub.setAttribute(Qt.WA_DeleteOnClose, True)
        sub.setFixedSize(650, 350)
        mdi_area.addSubWindow(sub)
        sub.show()

        # 5️⃣ Save reference to prevent duplicates
        main_window.massloan_subwindow = sub

        # 6️⃣ Handle Add Selected button
        def on_ok():
            sel = table.selectedItems()
            if not sel:
                QMessageBox.warning(widget, "Select", "Please select a loan to add.")
                return
            row = sel[0].row()
            loan_no = table.item(row, 0).text()
            remaining_before = float(table.item(row, 1).text().replace(",", ""))
            loan_amt = float(table.item(row, 2).text().replace(",", ""))
            interest_item = table.item(row, 3)
            interest_rate = float(interest_item.text()) if interest_item else 0.0

            sub.close()

            # Add the selected loan with proper interest rate
            self.add_selected_loan(
                loan_no=loan_no,
                loan_amt=loan_amt,
                remaining_before=remaining_before,
                interest_rate=interest_rate
            )

        ok.clicked.connect(on_ok)
        cancel.clicked.connect(sub.close)

        # 7️⃣ Clear reference on close
        def on_close(event):
            main_window.massloan_subwindow = None
            event.accept()

        sub.closeEvent = on_close
    


  
    def update_member_name(self):
        """
        Slot called when the member combo changes.
        Ensures UI state tied to a selected member is reset when necessary
        and keeps button enablement in sync.
        """
        try:
            data = self.sno_combo.currentData()
        except Exception:
            data = None

        try:
            if not data:
                # No member selected — clear any member-specific items
                self.repayment_items = []
                if hasattr(self, "massloan_table"):
                    self.massloan_table.setRowCount(0)
                if hasattr(self, "total_payment_label"):
                    self.total_payment_label.setText("0.00")
                if hasattr(self, "leftover_label"):
                    self.leftover_label.setText("0.00")
            # else: a member is selected — keep existing items (if desired)
        except Exception:
            # Non-fatal: protect UI from unexpected errors
            pass

        # Keep Add Loan button state and any dependent UI in sync
        try:
            self._update_addloan_button_state()
        except Exception:
            pass

    def remove_loan(self, row):
        try:
            if row < 0 or row >= len(self.repayment_items):
                return

            # Remove from internal list
            self.repayment_items.pop(row)

            # Remove from table
            self.massloan_table.removeRow(row)

            # 🔥 Recalculate EVERYTHING
            try:
                total_pool = float(self.loan_amt_input.text().replace(",", "") or 0)
            except Exception:
                total_pool = 0.0

            self._reallocate_payments(total_pool)

        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to remove loan: {e}")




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
            cursor.execute("""
                UPDATE member_loans
                SET Status = 'Reversed',
                    posted_by = %s,
                    reversal_reason = %s,
                    reversed_on = NOW()
                WHERE Loan_no = %s
            """, (username, reason, loan_no))

            # 5. Optional: log to loan_reversal_log
            cursor.execute("""
                INSERT INTO loan_reversal_log (Loan_no, posted_by, reason, reversed_on)
                VALUES (%s, %s, %s, NOW())
            """, (loan_no, username, reason))

            self.conn.commit()

        except Exception as e:
            self.conn.rollback()
            raise e



    def reverse_repayments(self, loan_no):
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT * FROM loan_repayment
            WHERE Loan_no = %s AND (status IS NULL OR status != 'Reversed')
        """, (loan_no,))
        repayments = cursor.fetchall()

        for r in repayments:
            mode = r.get("account")
            bank_name = r.get("bank_name")

            if mode == "Bank" and bank_name:
                #credit_ledger = get_ledger_id(bank_name)
                credit_ledger = self.ledger_map.get(bank_name)
            elif mode == "Cash":
                #credit_ledger = get_ledger_id("Cash in Hand")
                credit_ledger = self.ledger_map.get('PETTY CASH')
            else:
                #credit_ledger = get_ledger_id("Suspense")
                credit_ledger = self.ledger_map.get('Suspense')

            principal = r.get("principal_amount", 0)
            interest = r.get("interest_amount", 0)

            # reverse principal
            if principal > 0:
                post_double_entry(
                    date=r["payment_date"],
                    amount=r["principal_amount"],
                    #debit_ledger=get_ledger_id("Loans Receivable"),
                    debit_ledger = self.ledger_map.get("Loans Receivable"),
                    credit_ledger=credit_ledger,
                    source_table="loan_repayment",
                    source_id=r["repayment_id"],
                    description=f"[REVERSAL] Principal {loan_no}",
                    conn=conn
                )

            # reverse interest
            if interest > 0:
                post_double_entry(
                    date=r["payment_date"],
                    amount=r["interest_amount"],
                    #debit_ledger=get_ledger_id("Interest Income"),
                    debit_ledger = self.ledger_map.get("Interest Income"),
                    credit_ledger=credit_ledger,
                    source_table="loan_repayment",
                    source_id=r["repayment_id"],
                    description=f"[REVERSAL] Interest {loan_no}",
                    conn=conn
                )

        # mark repayments reversed
        cursor.execute("""
            UPDATE loan_repayment
            SET status = 'Reversed'
            WHERE Loan_no = %s
        """, (loan_no,))

    def reverse_disbursement(self, loan):
        mode = loan["account"]
        bank_name = loan.get("Bank")

        if mode == "Cash":
            #debit_ledger = get_ledger_id("Cash in Hand")
            debit_ledger = self.ledger_map.get("Cash in Hand")
        elif mode == "Bank" and bank_name:
            #debit_ledger = get_ledger_id(bank_name)
            debit_ledger = self.ledger_map.get(bank_name)
        else:
            #debit_ledger = get_ledger_id("Suspense")
            debit_ledger = self.ledger_map.get("Suspense")

        #credit_ledger = get_ledger_id("Loans Receivable")
        credit_ledger = self.ledger_map.get("Loans Receivable")

        post_double_entry(
            date=loan["Loan_Date"],
            amount=loan["Loan_Amt"],
            debit_ledger=debit_ledger,
            credit_ledger=credit_ledger,
            source_table="member_loans",
            source_id=loan["Loan_no"],
            description=f"[REVERSAL] Loan {loan['Loan_no']}",
            conn=conn
        )








