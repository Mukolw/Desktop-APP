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

from services.company_service import CompanyService
from ui.resources import resource_path


class CompaniesWindow(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Manage Companies")
        self.setFixedSize(680, 400)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.current_edit_id = None
        self.setup_ui()
        self.load_companies()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        search_layout = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search company name or code...")
        self.search_input.setClearButtonEnabled(True)

        self.search_btn = QPushButton(" 🔍 ")
        self.search_btn.clicked.connect(self.load_companies)
        self.search_input.textChanged.connect(self.load_companies)

        search_layout.addWidget(self.search_input)
        search_layout.addWidget(self.search_btn)

        self.company_table = QTableWidget(0, 3)
        self.company_table.setHorizontalHeaderLabels(
            ["No", "Company Name", "Company Code"]
        )
        self.company_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.company_table.verticalHeader().setVisible(False)

        main_layout.addLayout(search_layout)
        main_layout.addWidget(self.company_table)

    def clear_form(self):
        if hasattr(self, "company_name_input"):
            self.company_name_input.clear()
        if hasattr(self, "company_code_input"):
            self.company_code_input.clear()
        self.current_edit_id = None
        if hasattr(self, "save_btn"):
            self.save_btn.setText("Save")

    def load_companies(self):
        """Fetch records using CompanyService and populate table."""
        search_text = self.search_input.text().strip()
        rows = CompanyService.get_companies(search_text)

        self.company_table.setRowCount(0)
        for row in rows:
            row_idx = self.company_table.rowCount()
            self.company_table.insertRow(row_idx)

            self.company_table.setItem(
                row_idx, 0, QTableWidgetItem(str(row.get("no", "")))
            )
            self.company_table.setItem(
                row_idx, 1, QTableWidgetItem(row.get("comp_name", ""))
            )
            self.company_table.setItem(
                row_idx, 2, QTableWidgetItem(row.get("comp_code", ""))
            )

    def load_for_edit(self, row: dict):
        """Populate form inputs when editing an existing company."""
        self.current_edit_id = row.get("no")
        if hasattr(self, "company_name_input"):
            self.company_name_input.setText(row.get("comp_name", ""))
        if hasattr(self, "company_code_input"):
            self.company_code_input.setText(row.get("comp_code", ""))
        if hasattr(self, "save_btn"):
            self.save_btn.setText("Update")

    def save_company(self):
        """Delegate company save and ledger sync to CompanyService."""
        name = (
            self.company_name_input.text().strip()
            if hasattr(self, "company_name_input")
            else ""
        )
        code = (
            self.company_code_input.text().strip()
            if hasattr(self, "company_code_input")
            else ""
        )

        success, message = CompanyService.save_company(
            name=name,
            code=code,
            company_id=self.current_edit_id,
        )

        if success:
            QMessageBox.information(self, "Success", message)
            self.load_companies()
            self.clear_form()
        else:
            QMessageBox.warning(self, "Validation / Error", message)
