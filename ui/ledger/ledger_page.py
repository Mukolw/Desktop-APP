from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QVBoxLayout,
    QComboBox,
    QPushButton,
    QMdiSubWindow,
    QMessageBox,
    QTableWidget,
    QWidget,
    QLineEdit,
    QHeaderView,
    QTextEdit,
    QTableWidgetItem,
    QFormLayout,
)
from PyQt5.QtCore import Qt, pyqtSignal

from openpyxl import Workbook

wb = Workbook()

from datetime import date
from db_connection_b2k import get_current_database, get_connection  # type: ignore
from ui.resources import resource_path


class AddLedgerWidget(QWidget):
    CODE_RANGES = {
        "Bank": (1, 30),
        "Income": (31, 60),
        "Other Asset": (61, 90),
        "Accounts Receivable": (91, 120),
        "Accounts Payable": (121, 150),
        "Expense": (151, 180),
        "Other": (181, 9999),
    }

    SUBCATEGORY_TO_MAIN = {
        "Bank": "Bank",
        "Cash": "Other Asset",
        "Member Loan": "Other Asset",
        "Accounts Receivable": "Accounts Receivable",
        "Investment": "Other Asset",
        "Inventory": "Other Asset",
        "Fixed Asset": "Other Asset",
        "Suspense": "Other",
        "Member Deposits": "Accounts Payable",
        "Accounts Payable": "Accounts Payable",
        "Member Equity": "Other",
        "Retained Earnings": "Other",
        "Interest Income": "Income",
        "Investment Income": "Income",
        "Fees": "Income",
        "Operating Expense": "Expense",
    }

    ledger_saved = pyqtSignal()  # Emits when add/edit succeeds

    def __init__(self, parent=None, ledger_id=None):
        super().__init__(parent)
        self.ledger_id = ledger_id  # None = Add; ID = Edit

        self.setWindowTitle("Edit Ledger" if ledger_id else "Add Ledger")
        self.setFixedSize(480, 380)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        main_layout = QVBoxLayout(self)
        form_layout = QFormLayout()
        main_layout.addLayout(form_layout)

        # --- Ledger Code ---
        self.code_edit = QLineEdit()
        self.code_edit.setPlaceholderText("Enter ledger code e.g. 1001")
        self.code_edit.setReadOnly(True)
        # self.type_combo.currentTextChanged.connect(self.generate_ledger_code)
        # self.category_combo.currentTextChanged.connect(self.generate_ledger_code)
        form_layout.addRow("Ledger Code:", self.code_edit)

        # --- Ledger Name ---
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Enter ledger name")
        form_layout.addRow("Ledger Name:", self.name_edit)

        # --- Type ---
        self.type_combo = QComboBox()
        self.type_combo.addItems(
            [
                "Asset",
                "Liability",
                "Income",
                "Expense",
                "Bank",
                "Equity",
                "Company",
                "Suspense",
            ]
        )
        form_layout.addRow("Ledger Type:", self.type_combo)

        # --- Category ---
        self.category_combo = QComboBox()
        form_layout.addRow("Category:", self.category_combo)

        # --- Now connect signals ---
        self.type_combo.currentTextChanged.connect(self.update_categories)
        self.type_combo.currentTextChanged.connect(self.generate_ledger_code)
        self.category_combo.currentTextChanged.connect(self.generate_ledger_code)

        # --- Load initial categories ---
        self.update_categories()

        # --- Description ---
        self.desc_edit = QTextEdit()
        self.desc_edit.setPlaceholderText("Optional description...")
        self.desc_edit.setFixedHeight(60)
        form_layout.addRow("Description:", self.desc_edit)

        # Buttons
        btns = QHBoxLayout()
        self.save_btn = QPushButton("💾 Save")
        self.save_btn.clicked.connect(self.save_ledger)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(lambda: close_parent_subwindow(self))
        btns.addWidget(self.save_btn)
        btns.addWidget(self.cancel_btn)
        main_layout.addLayout(btns)

        # If editing, load existing data
        if self.ledger_id:
            self.load_ledger_data()

    def load_ledger_data(self):
        conn = get_connection()
        try:
            with conn.cursor() as c:
                c.execute(
                    """
                    SELECT ledger_code, ledger_name, ledger_type, category, description
                    FROM ledgers WHERE ledger_id=%s
                """,
                    (self.ledger_id,),
                )
                row = c.fetchone()

                if row:
                    self.code_edit.setText(row["ledger_code"] or "")
                    self.name_edit.setText(row["ledger_name"])
                    self.type_combo.setCurrentText(row["ledger_type"])
                    self.update_categories()  # ensure categories loaded
                    self.category_combo.setCurrentText(row["category"] or "")
                    self.desc_edit.setText(row["description"] or "")

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to load ledger:\n{e}")
        finally:
            conn.close()

    def update_categories(self):
        """Populate category options based on selected ledger type."""
        ledger_type = self.type_combo.currentText()

        self.category_combo.clear()

        categories = {
            "Asset": [
                "Cash",
                "Bank",
                "Member Loan",
                "Accounts Receivable",
                "Investment",
                "Inventory",
                "Fixed Asset",
                "Suspense",
            ],
            "Liability": ["Member Deposits", "Accounts Payable"],
            "Equity": ["Member Equity", "Retained Earnings"],
            "Income": ["Interest Income", "Investment Income", "Fees"],
            "Expense": ["Operating Expense"],
            "Bank": ["Bank"],
            "Company": ["Accounts Receivable"],
            "Suspense Account": ["Suspense"],
        }

        self.category_combo.addItems(categories.get(ledger_type, []))

    def generate_ledger_code(self):
        sub_category = self.category_combo.currentText()
        category = self.SUBCATEGORY_TO_MAIN.get(sub_category)

        if not category or category not in self.CODE_RANGES:
            return

        start, end = self.CODE_RANGES[category]

        conn = get_connection()
        try:
            with conn.cursor() as c:
                c.execute(
                    """
                    SELECT MAX(CAST(ledger_code AS UNSIGNED)) as max_code
                    FROM ledgers
                    WHERE CAST(ledger_code AS UNSIGNED) BETWEEN %s AND %s
                """,
                    (start, end),
                )

                row = c.fetchone()
                max_code = row["max_code"] if row else None

                if max_code:
                    new_code = int(max_code) + 1
                else:
                    new_code = start

                if new_code > end:
                    QMessageBox.warning(
                        self,
                        "Range Full",
                        f"No more ledger codes available for {sub_category}.",
                    )
                    return

                self.code_edit.setText(str(new_code))

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed generating code:\n{e}")
        finally:
            conn.close()

    def save_ledger(self):
        code = self.code_edit.text().strip()
        name = self.name_edit.text().strip()
        ledger_type = self.type_combo.currentText()
        category = self.category_combo.currentText()
        description = self.desc_edit.toPlainText().strip()

        if not code or not name:
            QMessageBox.warning(self, "Missing", "Ledger code and name are required.")
            return

        conn = get_connection()
        try:
            with conn.cursor() as c:
                if self.ledger_id:
                    # --- UPDATE ---
                    c.execute(
                        """
                        UPDATE ledgers
                        SET ledger_code=%s, ledger_name=%s, ledger_type=%s, category=%s, description=%s
                        WHERE ledger_id=%s
                    """,
                        (
                            code,
                            name,
                            ledger_type,
                            category,
                            description,
                            self.ledger_id,
                        ),
                    )
                    msg = f"Ledger '{name}' updated."
                else:
                    # --- INSERT ---
                    c.execute(
                        """
                        INSERT INTO ledgers (ledger_code, ledger_name, ledger_type, category, description)
                        VALUES (%s, %s, %s, %s, %s)
                    """,
                        (code, name, ledger_type, category, description),
                    )
                    msg = f"Ledger '{name}' added."

                # --- Special handling for Banks ---
                if category == "Bank":
                    c.execute(
                        """
                        INSERT INTO banks (bank_code, bank_name)
                        VALUES (%s, %s)
                        ON DUPLICATE KEY UPDATE bank_name=%s
                    """,
                        (code, name, name),
                    )

                # --- Sync with companies table if ledger type is Company ---
                if ledger_type == "Company":
                    c.execute(
                        """
                        INSERT INTO companies (comp_code, comp_name)
                        VALUES (%s, %s)
                        ON DUPLICATE KEY UPDATE comp_name=%s
                    """,
                        (code, name, name),
                    )

            conn.commit()
            QMessageBox.information(self, "Success", msg)
            self.ledger_saved.emit()
            close_parent_subwindow(self)

        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", f"Failed to save ledger:\n{e}")
        finally:
            conn.close()


def close_parent_subwindow(self):
    parent = self.parent()
    if parent and parent.metaObject().className() == "QMdiSubWindow":
        parent.close()
    else:
        self.close()


class LedgerManagerWidget(QWidget):
    """Main Ledger management window with table + add/edit support."""

    def __init__(self, parent=None, ledger_id=None):
        super().__init__(parent)

        self.ledger_id = ledger_id

        self.setWindowTitle("Ledger Management")
        self.setFixedSize(900, 500)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.layout = QVBoxLayout(self)

        # --- Buttons ---
        btn_layout = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search ledger name...")
        self.search_input.textChanged.connect(self.load_ledgers)  # live search
        self.search_input.setClearButtonEnabled(True)
        self.search_btn = QPushButton("  🔍  ")

        self.add_btn = QPushButton("➕ Add Ledger")
        self.add_btn.setStyleSheet("background-color: #7b68ee; color: white;")
        self.add_btn.clicked.connect(self.open_add_ledger)

        self.delete_btn = QPushButton("🗑 Delete")
        self.delete_btn.clicked.connect(self.delete_ledger)
        self.delete_btn.setEnabled(bool(self.ledger_id))  # only enabled when editing

        self.refresh_btn = QPushButton("🔄 Refresh")
        self.refresh_btn.clicked.connect(self.load_ledgers)

        btn_layout.addWidget(self.search_input)
        btn_layout.addWidget(self.search_btn)
        btn_layout.addWidget(self.add_btn)
        btn_layout.addWidget(self.delete_btn)
        btn_layout.addWidget(self.refresh_btn)

        # --- Table ---
        self.table = QTableWidget()
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.selected_ledger_id = None  # currently selected ledger
        self.table.itemSelectionChanged.connect(self.on_row_selected)
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            ["ID", "Code", "Ledger Name", "Type", "Category", "Description"]
        )
        self.table.setColumnHidden(0, True)  # hide ID

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;
                background-color: #f7f7f7;
                padding: 4px;
            }
        """)

        self.table.cellChanged.connect(self.on_cell_changed)

        self.layout.addLayout(btn_layout)
        self.layout.addWidget(self.table)

        # self.load_ledgers()
        self._suppress_cell_signal = False  # avoid recursive triggers

    # -------------------------------------------------------------------------
    def load_ledgers(self):
        """Fetch ledgers (optionally filtered by name)."""
        conn = get_connection()
        try:
            search_text = self.search_input.text().strip()

            with conn.cursor() as c:
                if search_text:
                    search_value = f"%{search_text}%"

                    c.execute(
                        """
                        SELECT ledger_id, ledger_code, ledger_name, ledger_type, category, description
                        FROM ledgers
                        WHERE ledger_name LIKE %s OR ledger_code LIKE %s
                        ORDER BY ledger_code + 0
                    """,
                        (search_value, search_value),
                    )
                else:
                    c.execute("""
                        SELECT ledger_id, ledger_code, ledger_name, ledger_type, category, description
                        FROM ledgers
                        ORDER BY ledger_code + 0
                    """)

                rows = c.fetchall()

            self._suppress_cell_signal = True
            self.table.setRowCount(len(rows))

            for r, row in enumerate(rows):
                self.table.setItem(r, 0, QTableWidgetItem(str(row["ledger_id"])))
                self.table.setItem(r, 1, QTableWidgetItem(str(row["ledger_code"])))
                self.table.setItem(r, 2, QTableWidgetItem(row["ledger_name"]))
                self.table.setItem(r, 3, QTableWidgetItem(row["ledger_type"]))
                self.table.setItem(r, 4, QTableWidgetItem(row["category"] or ""))
                self.table.setItem(r, 5, QTableWidgetItem(row["description"] or ""))

            self._suppress_cell_signal = False

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to load ledgers:\n{e}")
        finally:
            conn.close()

    def on_row_selected(self):
        selected_rows = self.table.selectionModel().selectedRows()
        if selected_rows:
            row_idx = selected_rows[0].row()  # get the first selected row
            # Ledger ID is in hidden column 0
            self.selected_ledger_id = int(
                self.table.item(row_idx, 0).text()
            )  # convert to int
            self.delete_btn.setEnabled(True)
        else:
            self.selected_ledger_id = None
            self.delete_btn.setEnabled(False)

    # -------------------------------------------------------------------------
    def on_cell_changed(self, row, col):
        """Update ledger in DB when a cell is edited (except ledger_code, which is auto)."""
        if self._suppress_cell_signal or col == 1:
            return  # do not allow editing ledger code manually

        ledger_id = self.table.item(row, 0).text()
        code = self.table.item(row, 1).text().strip()
        name = self.table.item(row, 2).text().strip()
        ledger_type = self.table.item(row, 3).text().strip()
        category = self.table.item(row, 4).text().strip()
        desc = self.table.item(row, 5).text().strip()

        if not name:
            QMessageBox.warning(
                self, "Validation Error", "Ledger name cannot be empty."
            )
            return

        conn = get_connection()
        try:
            with conn.cursor() as c:
                c.execute(
                    """
                    UPDATE ledgers
                    SET ledger_name=%s, ledger_type=%s, category=%s, description=%s
                    WHERE ledger_id=%s
                """,
                    (name, ledger_type, category, desc, ledger_id),
                )
                conn.commit()
            QMessageBox.information(self, "Success", f"Ledger '{name}' updated.")
        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", f"Failed to update ledger:\n{e}")
        finally:
            conn.close()

    # -------------------------------------------------------------------------
    def open_add_ledger(self):
        """Open Add Ledger form with auto-generated ledger code based on type/category."""
        main_window = self.window()
        mdi_area = getattr(main_window, "mdi_area", None)

        ledger_form = AddLedgerWidget(parent=main_window)
        ledger_form.auto_generate_code = True  # signal for auto code logic

        sub = QMdiSubWindow()
        sub.setWidget(ledger_form)
        sub.setWindowTitle("➕ Add Ledger")
        sub.setFixedSize(500, 430)

        if mdi_area:
            mdi_area.addSubWindow(sub)
        else:
            sub.setParent(None)
            sub.setWindowFlags(Qt.Window)

        sub.show()

    def delete_ledger(self):
        """Delete selected ledger and corresponding row in Bank or Company table."""
        if not self.selected_ledger_id:
            QMessageBox.warning(self, "Delete", "No ledger selected to delete.")
            return

        confirm = QMessageBox.question(
            self,
            "Confirm Delete",
            "Are you sure you want to delete this ledger? This will also remove related Bank/Company entries.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        conn = get_connection()
        try:
            with conn.cursor() as c:
                # Fetch category/type to know which table to delete from
                c.execute(
                    "SELECT ledger_type, category, ledger_code FROM ledgers WHERE ledger_id=%s",
                    (self.selected_ledger_id,),
                )
                row = c.fetchone()
                if not row:
                    QMessageBox.warning(self, "Delete", "Ledger not found.")
                    return

                ledger_type = row["ledger_type"]
                category = row["category"]
                code = row["ledger_code"]

                # Delete from ledgers
                c.execute(
                    "DELETE FROM ledgers WHERE ledger_id=%s", (self.selected_ledger_id,)
                )

                # Delete from corresponding table
                if category == "Bank":
                    c.execute("DELETE FROM banks WHERE bank_code=%s", (code,))
                elif ledger_type == "Company":
                    c.execute("DELETE FROM companies WHERE comp_code=%s", (code,))

            conn.commit()
            QMessageBox.information(
                self, "Deleted", f"Ledger '{code}' deleted successfully."
            )
            self.load_ledgers()  # refresh table
            self.selected_ledger_id = None
            self.delete_btn.setEnabled(False)

        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", f"Failed to delete ledger:\n{e}")
        finally:
            conn.close()
