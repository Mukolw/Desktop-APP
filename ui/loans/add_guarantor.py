from PyQt5.QtWidgets import (
    QLineEdit,
    QDialog,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QPushButton,
    QMessageBox,
)
from PyQt5.QtGui import QIcon, QDoubleValidator
from PyQt5.QtCore import pyqtSignal

from db_connection_b2k import get_connection  # type: ignore
from ui.resources import resource_path
from services.member_service import MemberService


class AddGuarantorDialog(QDialog):
    guarantor_added = pyqtSignal(dict)

    def __init__(self, borrower_sno, parent=None):
        super().__init__(parent)
        self.borrower_sno = borrower_sno
        self.setWindowTitle("Add Guarantor")
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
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
        self.amount_input.editingFinished.connect(
            self.check_guarantor_limit
        )  # ✅ check when done typing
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
                cursor.execute(
                    """
                    SELECT IFNULL(SUM(Amount), 0) AS total_contrib
                    FROM contributions
                    WHERE SNo = %s AND category LIKE 'Contribution%%'
                """,
                    (sno,),
                )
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
                f"Please enter an amount less than or equal to their total contributions.",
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
            QMessageBox.warning(
                self, "Missing Amount", "Please enter the guaranteed amount."
            )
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
            "amount": float(self.amount_input.text().strip() or 0),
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

        for m in MemberService.get_members():
            sno = m.get("sno")
            if sno == self.borrower_sno:
                continue  # skip borrower
            name = m.get("name", "") or ""
            # display = f"{name} ({sno})" if sno else name
            display = f"{name} " if sno else name
            self.guarantor_combo.addItem(display, sno)

        self.guarantor_combo.setCurrentIndex(0)
        self.guarantor_combo.blockSignals(False)
