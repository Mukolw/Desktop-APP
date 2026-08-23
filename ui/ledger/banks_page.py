from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from services.bank_service import BankService
from ui.resources import resource_path


class BankManagement(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bank Management")
        self.setFixedSize(680, 400)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.current_edit_id = None
        self.setup_ui()
        self.load_banks()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)

        search_layout = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search bank name or code...")
        self.search_input.setClearButtonEnabled(True)

        self.search_btn = QPushButton(" 🔍 ")
        self.search_btn.clicked.connect(self.load_banks)
        self.search_input.textChanged.connect(self.load_banks)

        search_layout.addWidget(self.search_input)
        search_layout.addWidget(self.search_btn)

        self.bank_table = QTableWidget(0, 3)
        self.bank_table.setHorizontalHeaderLabels(["Bank ID", "Bank Code", "Bank Name"])
        self.bank_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.bank_table.verticalHeader().setVisible(False)

        main_layout.addLayout(search_layout)
        main_layout.addWidget(self.bank_table)

    def clear_form(self):
        if hasattr(self, "bank_code_input"):
            self.bank_code_input.clear()
        if hasattr(self, "bank_name_input"):
            self.bank_name_input.clear()
        self.current_edit_id = None
        if hasattr(self, "save_btn"):
            self.save_btn.setText("Save")

    def load_banks(self):
        """Fetch banks using BankService and update table."""
        search_text = self.search_input.text().strip()
        rows = BankService.get_banks(search_text)

        self.bank_table.setRowCount(0)
        for row in rows:
            row_idx = self.bank_table.rowCount()
            self.bank_table.insertRow(row_idx)

            self.bank_table.setItem(
                row_idx, 0, QTableWidgetItem(str(row.get("Bank_id", "")))
            )
            self.bank_table.setItem(
                row_idx, 1, QTableWidgetItem(row.get("Bank_Code", ""))
            )
            self.bank_table.setItem(
                row_idx, 2, QTableWidgetItem(row.get("Bank_Name", ""))
            )

    def load_for_edit(self, row: dict):
        """Load selected bank into inputs for editing."""
        self.current_edit_id = row.get("Bank_id")
        if hasattr(self, "bank_code_input"):
            self.bank_code_input.setText(row.get("Bank_Code", ""))
        if hasattr(self, "bank_name_input"):
            self.bank_name_input.setText(row.get("Bank_Name", ""))
        if hasattr(self, "save_btn"):
            self.save_btn.setText("Update")

    def save_bank(self):
        """Delegate save logic and ledger generation to BankService."""
        code = (
            self.bank_code_input.text().strip()
            if hasattr(self, "bank_code_input")
            else ""
        )
        name = (
            self.bank_name_input.text().strip()
            if hasattr(self, "bank_name_input")
            else ""
        )

        success, message = BankService.save_bank(
            code=code,
            name=name,
            bank_id=self.current_edit_id,
        )

        if success:
            QMessageBox.information(self, "Success", message)
            self.load_banks()
            self.clear_form()
        else:
            QMessageBox.warning(self, "Validation / Error", message)
