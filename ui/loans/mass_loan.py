from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QMainWindow,
    QMdiSubWindow,
    QGridLayout,
    QPushButton,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QMdiArea,
    QMessageBox,
    QFormLayout,
    QLabel,
    QComboBox,
    QDateEdit,
)
from typing import List, Optional
from PyQt5.QtGui import QIcon, QDoubleValidator
from PyQt5.QtCore import Qt, QDate, pyqtSignal, QSize, QThread, QTimer

from decimal import Decimal, ROUND_HALF_UP
from db_connection_b2k import get_current_database, get_master_connection, get_connection  # type: ignore
from services.member_service import MemberService
from services.bank_service import BankService
from services.posting_service import save_contribution_and_cashbook, generate_tr_no
from services.loan_service import (
    get_all_pending_loans,
    save_loan_offset,
    close_parent_subwindow,
)
from ui.resources import resource_path


class MassLoanWorker(QThread):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def run(self):
        try:
            self.finished.emit(
                {
                    "members": MemberService.get_members(),
                    "banks": BankService.get_banks(),
                }
            )
        except Exception as exc:
            self.error.emit(str(exc))


class massLoanDialog(QMainWindow):
    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user

        self.setWindowTitle("Loan Repay")
        self.setFixedSize(760, 400)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.guarantor_subwindow = None  # Track the MDI subwindow

        self._parent = parent
        # internal storage for repayment items the user adds to the table
        self.repayment_items = (
            []
        )  # list of dicts: {loan_no, loan_amt, remaining_before, payment, remaining_after, extra_contribution}
        self.allow_overpay = True

        # Central widget holds the form layout
        central = QWidget()
        self.setCentralWidget(central)
        self.layout = QFormLayout(central)

        self.setup_ui()
        QTimer.singleShot(0, self.load_data_async)

    def setup_ui(self):
        # keep the main form layout
        # self.layout = QFormLayout(self)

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
        self.massloan_btn.setToolTip(
            "Please select a member and enter an amount to enable"
        )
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
        self.folio_input.textChanged.connect(self.uppercase_folio)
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
        self.massloan_table.setHorizontalHeaderLabels(
            [
                "Loan_no",
                "Loan_Amount",
                "Remaining Before",
                "Interest",
                "Payment",
                "Remove",
            ]
        )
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

        for b in data.get("banks", []):
            # Extract name and id using dictionary keys (adjust key names if your DB uses capital letters)
            bank_name = b.get("name") or b.get("bank_name") or b.get("Bank_Name")
            bank_id = b.get("id") or b.get("bank_id")

            self.bank_combo.addItem(bank_name, bank_id)

    def uppercase_folio(self, text):
        upper_text = text.upper()

        if text != upper_text:
            cursor_position = self.folio_input.cursorPosition()

            self.folio_input.blockSignals(True)
            self.folio_input.setText(upper_text)
            self.folio_input.setCursorPosition(cursor_position)
            self.folio_input.blockSignals(False)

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
                self.massloan_btn.setToolTip(
                    "Please select a member and enter a valid amount before adding loans."
                )
        except Exception:
            pass

    # -------------------------
    # UI helpers
    # -------------------------
    def update_summary(self):
        try:
            entered = float(self.loan_amt_input.text().replace(",", "") or 0)
        except Exception:
            entered = 0.0

        # Ensure principal & interest are numeric
        total_principal = sum(
            float(item.get("principal") or 0) for item in self.repayment_items
        )
        total_interest = sum(
            float(item.get("interest") or 0) for item in self.repayment_items
        )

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
        self.remaining_amount = leftover_display  # can be negative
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

            remaining_before = Decimal(
                str(item.get("Remaining_before", 0) or 0)
            ).quantize(Decimal("0.01"), ROUND_HALF_UP)

            if remaining_before <= 0:
                item.update(
                    {
                        "payment": 0.0,
                        "principal": 0.0,
                        "interest": 0.0,
                        "Remaining_after": float(remaining_before),
                    }
                )
                continue

            # 🔹 Get interest
            """loan_amount = Decimal(item.get("Loan_amt") or 0)  # already numeric
            rate = Decimal(item.get("Interest_rate") or 0) / Decimal("100")  # 1.3 → 0.013
            interest = (loan_amount * rate).quantize(Decimal("0.01"), ROUND_HALF_UP)"""

            # 🔹 Get interest
            if item.get("HasRepayment", False):
                interest = Decimal("0.00")
            else:
                loan_amount = Decimal(item.get("Loan_amt") or 0)  # already numeric
                rate = Decimal(item.get("Interest_rate") or 0) / Decimal(
                    "100"
                )  # 1.3 → 0.013
                interest = (loan_amount * rate).quantize(Decimal("0.01"), ROUND_HALF_UP)

            total_due = (remaining_before + interest).quantize(
                Decimal("0.01"), ROUND_HALF_UP
            )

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
                    self.massloan_table.setItem(
                        idx, 3, QTableWidgetItem(f"{interest:,.2f}")
                    )
                    self.massloan_table.setItem(
                        idx, 4, QTableWidgetItem(f"{payment_used:,.2f}")
                    )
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
            QMessageBox.warning(
                self,
                "Nothing to Recover",
                "Add at least one loan/payment before Recover.",
            )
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
            QMessageBox.No,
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
            QMessageBox.warning(
                self, "Input Required", "Please select a bank for Bank account."
            )
            self.bank_combo.setFocus()
            return False

        if mode == "Suspense" and not folio:
            QMessageBox.warning(
                self,
                "Input Required",
                "Please enter a folio number for Suspense account.",
            )
            self.folio_input.setFocus()
            return False

        # You can also enforce folio for Bank if needed
        if mode == "Bank" and not folio:
            QMessageBox.warning(
                self,
                "Input Required",
                "Please Select a Bank & folio no for Bank account.",
            )
            self.folio_input.setFocus()
            return False

        account = self.mode_combo.currentText()
        folio_no = self.folio_input.text().strip().upper()
        bank_name = (
            self.bank_combo.currentText().strip()
            if self.bank_combo.isEnabled()
            else None
        )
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
                # repayment_id = generate_repayment_id()  # Your unique ID generator
                loan_no = it["Loan_no"]
                payment_amount = float(it["payment"])

                try:
                    # Build unique repayment id using the per-transaction counter
                    repayment_id = f"LRP-{next_rep:07d}"
                    next_rep += 1

                    save_loan_offset(
                        # trans_no=None,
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
                        posted_by=posted_by,
                    )
                except Exception as e:
                    errors.append(f"{it['Loan_no']}: {e}")
                    break

            if errors:
                conn.rollback()
                QMessageBox.critical(self, "Errors Occurred", "\n".join(errors))
                return

            # Handle leftover contribution (excess cash)
            # leftover = getattr(self, "remaining_amount", 0)
            # Handle leftover contribution (excess cash)
            leftover = float(getattr(self, "leftover_contribution", 0.0) or 0.0)

            if leftover > 0:
                trans_no = generate_tr_no(conn)

                print(f"DEBUG contribution trans_no = {trans_no!r}")
                print(f"DEBUG contribution trans_no length = {len(trans_no)}")

                save_contribution_and_cashbook(
                    trans_no=trans_no,
                    date_str=date_str,
                    sno=sno,
                    account_ui=account,
                    folio_no=folio_no,
                    amount=leftover,
                    description="Contribution (loan offset excess)",
                    bank_name=bank_name,
                    mode=account,
                    ledger_name="Contribution",
                    category="Contribution",
                    conn=conn,
                    posted_by=posted_by,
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

    def add_selected_loan(
        self,
        loan_no: str,
        loan_amt: float,
        remaining_before: float,
        interest_rate: float,
    ):
        """
        Add a loan to the repayment table.
        Allocation of payment and interest is handled centrally in _reallocate_payments().
        """

        loan_no_norm = str(loan_no).strip()

        # Prevent duplicates
        for existing in self.repayment_items:
            if str(existing.get("Loan_no", "")).strip() == loan_no_norm:
                QMessageBox.information(
                    self, "Already Added", f"Loan {loan_no_norm} is already added."
                )
                return

            # Added
        # -------------------------
        # Check if loan has any repayment
        # -------------------------
        has_repayment = False
        try:
            cursor = get_connection().cursor()
            cursor.execute(
                "SELECT COUNT(*) AS cnt FROM loan_repayment WHERE Loan_no=%s",
                (loan_no_norm,),
            )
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
        self.massloan_table.setItem(
            row, 1, QTableWidgetItem(f"{item['Loan_amt']:,.2f}")
        )
        self.massloan_table.setItem(
            row, 2, QTableWidgetItem(f"{item['Remaining_before']:,.2f}")
        )
        self.massloan_table.setItem(
            row, 3, QTableWidgetItem("0.00")
        )  # interest (updated later)
        self.massloan_table.setItem(
            row, 4, QTableWidgetItem("0.00")
        )  # payment (updated later)
        # self.massloan_table.setItem(row, 5, QTableWidgetItem(f"{item['Remaining_after']:,.2f}"))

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
        main_window = self.window()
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
        table.setColumnCount(4)
        table.setHorizontalHeaderLabels(
            ["Loan No", "Remaining Balance", "Loan Amount", "Interest %"]
        )
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)
        layout.addWidget(table)

        # 4️⃣ Fetch pending loans using connection context manager
        sno = self.sno_combo.currentData()
        as_of = self.loan_date_edit.date().toPyDate()

        with get_connection() as conn:
            pending = get_all_pending_loans(conn, sno, as_of_date=as_of)

        for r, loan in enumerate(pending):
            table.insertRow(r)
            table.setItem(r, 0, QTableWidgetItem(str(loan["Loan_no"])))
            table.setItem(
                r, 1, QTableWidgetItem("{:,.2f}".format(float(loan["Remaining"])))
            )
            table.setItem(
                r, 2, QTableWidgetItem("{:,.2f}".format(float(loan["Loan_Amt"])))
            )
            table.setItem(
                r, 3, QTableWidgetItem("{:.2f}".format(float(loan.get("Int_rate", 0))))
            )

        # Buttons
        btn_h = QHBoxLayout()
        ok = QPushButton("Add Selected")
        cancel = QPushButton("Cancel")
        btn_h.addWidget(ok)
        btn_h.addWidget(cancel)
        layout.addLayout(btn_h)

        # 5️⃣ Wrap in MDI subwindow
        sub = QMdiSubWindow()
        sub.setWidget(widget)
        sub.setWindowTitle("Add Loan")
        sub.setAttribute(Qt.WA_DeleteOnClose, True)
        sub.setFixedSize(650, 350)
        mdi_area.addSubWindow(sub)
        sub.show()

        # 6️⃣ Save reference to prevent duplicates
        main_window.massloan_subwindow = sub

        # 7️⃣ Handle Add Selected button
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

            self.add_selected_loan(
                loan_no=loan_no,
                loan_amt=loan_amt,
                remaining_before=remaining_before,
                interest_rate=interest_rate,
            )

        ok.clicked.connect(on_ok)
        cancel.clicked.connect(sub.close)

        # 8️⃣ Clear reference on close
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
