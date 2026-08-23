from PyQt5.QtGui import QIcon, QDoubleValidator
from PyQt5.QtWidgets import (
    QWidget,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QMessageBox,
    QFormLayout,
)

from ui.resources import resource_path
from db_connection_b2k import get_connection


class InterestWindow(QWidget):
    def __init__(self, main_window=None):
        super().__init__()
        self.main_window = main_window

        self.setWindowTitle("Manage Loan Types & Interest Rates")
        self.setFixedSize(580, 400)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))

        self.current_edit_id = None

        self.setup_ui()
        self.refresh_interest_table()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)

        # --- Upper part: form + buttons ---
        form_layout = QFormLayout()
        self.loan_type_input = QLineEdit()
        self.loan_type_input.setFixedSize(250, 30)
        self.interest_rate_input = QLineEdit()
        self.interest_rate_input.setFixedSize(250, 30)
        form_layout.addRow("Loan Type:", self.loan_type_input)
        form_layout.addRow("Interest Rate (%):", self.interest_rate_input)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.save_btn = QPushButton("Add / Update")
        btn_layout.addWidget(self.save_btn)

        main_layout.addLayout(form_layout)
        main_layout.addLayout(btn_layout)

        # --- Lower part: table ---
        self.interest_table = QTableWidget(0, 4)
        self.interest_table.setHorizontalHeaderLabels(
            ["No", "Loan Type", "Interest Rate (%)", "Edit"]
        )
        self.interest_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        main_layout.addWidget(self.interest_table)
        self.interest_table.verticalHeader().setVisible(False)

        self.save_btn.clicked.connect(self.add_or_update_interest)

    # ======== Database Operations ========
    def refresh_interest_table(self):
        """Fetch all loan types & rates from DB and populate the table."""
        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id, loan_type, interest_rate FROM Loan_Types ORDER BY id"
                )
                rows = cursor.fetchall()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load data: {e}")
            return
        finally:
            if "conn" in locals():
                conn.close()

        self.interest_table.setRowCount(0)
        for i, row in enumerate(rows, start=1):
            r = self.interest_table.rowCount()
            self.interest_table.insertRow(r)
            self.interest_table.setItem(r, 0, QTableWidgetItem(str(i)))
            self.interest_table.setItem(r, 1, QTableWidgetItem(row["loan_type"]))
            self.interest_table.setItem(
                r, 2, QTableWidgetItem(str(row["interest_rate"]))
            )

            # --- Edit button ---
            edit_btn = QPushButton("Edit")
            edit_btn.clicked.connect(lambda _, rid=row["id"]: self.start_edit(rid))
            self.interest_table.setCellWidget(r, 3, edit_btn)

    def add_or_update_interest(self):

        loan_type = self.loan_type_input.text().strip()
        rate = self.interest_rate_input.text().strip()
        if not loan_type or not rate:
            QMessageBox.warning(self, "Validation", "Fill in both fields.")
            return

        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                if self.current_edit_id:
                    cursor.execute(
                        "UPDATE Loan_Types SET loan_type=%s, interest_rate=%s WHERE id=%s",
                        (loan_type, rate, self.current_edit_id),
                    )
                    self.current_edit_id = None
                    self.save_btn.setText("Add / Update")
                else:
                    cursor.execute(
                        "INSERT INTO Loan_Types (loan_type, interest_rate) VALUES (%s, %s)",
                        (loan_type, rate),
                    )
            conn.commit()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Save failed: {e}")
        finally:
            if "conn" in locals():
                conn.close()

        self.loan_type_input.clear()
        self.interest_rate_input.clear()
        self.refresh_interest_table()

    def start_edit(self, record_id):
        """Load selected row into the form for editing."""
        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT loan_type, interest_rate FROM Loan_Types WHERE id=%s",
                    (record_id,),
                )
                row = cursor.fetchone()
        finally:
            if "conn" in locals():
                conn.close()

        if row:
            self.loan_type_input.setText(row["loan_type"])
            self.interest_rate_input.setText(str(row["interest_rate"]))
            self.current_edit_id = record_id
            self.save_btn.setText("Update")
