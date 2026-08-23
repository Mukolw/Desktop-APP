# loans_b2k.py
import sys, traceback
from PyQt5.QtGui import QIcon, QDoubleValidator
from PyQt5.QtWidgets import (
    QWidget,
    QHBoxLayout,
    QMdiSubWindow,
    QGridLayout,
    QPushButton,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QMessageBox,
    QDialog,
    QFormLayout,
    QSpinBox,
    QLabel,
    QComboBox,
    QDateEdit,
    QCheckBox,
)
from PyQt5.QtCore import Qt, QDate, pyqtSignal, QSize, QThread, QTimer

from ui.loans.add_guarantor import AddGuarantorDialog
from services.loan_service import (
    generate_new_loan_no,
    close_parent_subwindow,
    save_new_loan,
    get_loan_types,
)
from services.bank_service import BankService
from services.posting_service import calculate_monthly_payment, get_member_contributions
from ui.resources import resource_path


from datetime import date
from decimal import Decimal, ROUND_HALF_UP


from services.member_service import MemberService

# from ui.loans.reverse_loan import ReverseLoanDialog


def get_expected_end_date(effective_date, instalments):
    return effective_date.addMonths(instalments)


class LoanDialogWorker(QThread):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def run(self):
        try:
            self.finished.emit(
                {
                    "members": MemberService.get_members(),
                    "banks": BankService.get_banks(),
                    "loan_types": get_loan_types(),
                    "loan_no": generate_new_loan_no(),
                }
            )
        except Exception as exc:
            self.error.emit(str(exc))


class AddMemberLoanDialog(QDialog):
    def __init__(self, conn=None, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.setWindowTitle("New Loan")
        self.setFixedSize(760, 570)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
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
        # self.loan_amt_input.textChanged.connect(self.on_loan_amt_changed)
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
        self.use_guarantors_checkbox.setChecked(True)  # default ON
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
        self.guarantor_table.setHorizontalHeaderLabels(
            ["SNo", "Name", "Amount", "Percentage", "Remove"]
        )

        self.guarantor_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )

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
        self.worker.error.connect(lambda msg: QMessageBox.warning(self, "Error", msg))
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
        self.bank_combo.addItem("Select Bank", None)

        for bank in data.get("banks", []):
            # Assuming dictionary keys are "id" and "name" (or "bank_name")
            bank_id = bank.get("id") or bank.get("bank_id")
            bank_name = bank.get("name") or bank.get("Bank_Name")

            self.bank_combo.addItem(bank_name, bank_id)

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
        # self.calculate_monthly_pay()
        QTimer.singleShot(100, self.calculate_monthly_pay)

    def refresh_loan_types(self):
        self.loan_type_combo.clear()
        self.loan_type_combo.addItem("Select Loan Type", None)
        try:
            for row in get_loan_types():
                self.loan_type_combo.addItem(row["loan_type"], row["interest_rate"])
        except Exception as exc:
            QMessageBox.warning(self, "Error", f"Failed to load loan types: {exc}")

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
        # new_no = generate_new_loan_no(conn)
        # self.loan_no_input.setText(new_no)
        self.update_interest_rate()
        self.calculate_monthly_pay()

    def open_guarantor_dialog(self):
        borrower_sno = self.sno_combo.currentData()
        if not borrower_sno:
            QMessageBox.warning(
                self,
                "Validation Error",
                "Please select a member before adding guarantors.",
            )
            return

        # ✅ Check if dialog already exists
        if hasattr(self, "guarantor_dialog") and self.guarantor_dialog:
            self.guarantor_dialog.raise_()  # bring to front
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
        self.guarantor_table.setItem(
            row, 2, QTableWidgetItem(f"{guarantor['amount']:.2f}")
        )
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
        if not loan_no:
            missing.append("Loan Number")
        if not sno:
            missing.append("Member")
        if not loan_type:
            missing.append("Loan Type")
        if not self.loan_amt_input.text().strip():
            missing.append("Loan Amount")
        if not self.int_rate_display.text().strip():
            missing.append("Interest Rate")
        if self.instalments_input.value() <= 0:
            missing.append("Instalments")
        if not folio_no:
            missing.append("Folio Number")
        if not mode:
            missing.append("Mode of Payment")
        if mode.lower() == "bank" and (not bank or bank == "Select Bank"):
            missing.append("Bank")

        if missing:
            QMessageBox.warning(
                self,
                "Validation Error",
                "Please fill in:\n  • " + "\n  • ".join(missing),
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
            "Guarantors": self.guarantors,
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
        data = self.get_data()
        if not data:
            return
        data["use_guarantors"] = self.use_guarantors_checkbox.isChecked()
        try:
            save_new_loan(data, self.current_user)
            QMessageBox.information(self, "Success", "Loan Posted successfully!")
            self.reset_fields()
        except Exception as exc:
            traceback.print_exc()
            QMessageBox.critical(self, "Error", f"Could not post Loan: {exc}")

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
