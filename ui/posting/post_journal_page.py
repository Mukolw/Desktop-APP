from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QVBoxLayout,
    QLineEdit,
    QItemDelegate,
    QLabel,
    QComboBox,
    QPushButton,
    QDateEdit,
    QMessageBox,
    QTableWidget,
    QWidget,
    QHeaderView,
    QTableWidgetItem,
    QScrollArea,
)
import traceback
from PyQt5.QtCore import QDate, QTimer, Qt, pyqtSignal, QThread
import os
from decimal import Decimal

from openpyxl import Workbook

wb = Workbook()

from datetime import date
from db_connection_b2k import get_connection  # type: ignore
from ui.resources import resource_path
from services.member_service import MemberService
from services.ledger_service import LedgerService
from services.journal_service import JournalService
from services.bank_service import BankService


def close_parent_subwindow(self):
    parent = self.parent()
    if parent and parent.metaObject().className() == "QMdiSubWindow":
        parent.close()
    else:
        self.close()


class JournalDataWorker(QThread):
    finished = pyqtSignal(dict)

    def run(self):
        conn = get_connection()
        try:
            ledgers = LedgerService.load_ledgers(conn)
            banks = BankService.get_banks()
            members = MemberService.get_members(as_tuples=False)

            data = {"ledgers": ledgers, "banks": banks, "members": members}

            self.finished.emit(data)

        except Exception as e:
            print("ERROR LOADING JOURNAL DATA:")
            traceback.print_exc()

            self.finished.emit({"ledgers": [], "banks": [], "members": []})

        finally:
            conn.close()


class PostJournalWindow(QWidget):
    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.setWindowTitle("Post Journal Entries")
        self.resize(900, 800)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        # placeholders (IMPORTANT)
        self.current_user = current_user
        self.ledgers = []
        self.banks = []
        self.members = []

        self.setup_ui()
        QTimer.singleShot(0, self.load_data_async)

    def load_data_async(self):
        self.worker = JournalDataWorker()
        self.worker.finished.connect(self.on_data_loaded)
        self.worker.start()

    def on_data_loaded(self, data):
        self.ledgers = self.normalize_ledgers(data.get("ledgers", []))
        self.banks = data.get("banks", [])
        self.members = data.get("members", [])

        print("LEDGERS LOADED:", self.ledgers)

        self.refresh_ledgers_dropdowns()

        for r in range(self.table.rowCount()):
            self.add_row_widgets(r)

    def load_members(self):
        """Return list of dicts {'name','sno'} using shared helper."""
        try:
            return MemberService.get_members(as_tuples=False)
        except Exception:
            return []

    # ---------------------------
    # Setup UI
    # ---------------------------
    def setup_ui(self):
        layout = QVBoxLayout(self)

        # ---- Header ----
        title_layout = QHBoxLayout()
        title_layout.addStretch()  # Push content to center
        title_lbl = QLabel("<h2>Post Journal</h2>")
        title_lbl.setAlignment(Qt.AlignCenter)
        title_layout.addWidget(title_lbl)
        title_layout.addStretch()  # Push content to center
        layout.addLayout(title_layout)

        # Date layout
        date_layout = QHBoxLayout()
        date_layout.addWidget(QLabel("<b>Date:</b>"))  # Make label more visible
        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setFixedSize(150, 32)
        date_layout.addWidget(self.date_edit)
        date_layout.addStretch()  # Optional: push date to the left or right as needed
        self.date_edit.setStyleSheet("""
            QDateEdit {
                border: 2px solid #007bff;
                border-radius: 6px;
                padding: 4px 8px;
                background-color: #ffffff;
                font-weight: bold;
            }

            QDateEdit:focus {
                border: 2px solid #28a745;
                background-color: #f0fff4;
            }

            QDateEdit::drop-down {
                width: 20px;
            }
            """)

        layout.addLayout(date_layout)

        # ---- Table ----
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner_widget = QWidget()
        inner_layout = QVBoxLayout(inner_widget)

        self.table = QTableWidget(10, 6)
        self.table.setHorizontalHeaderLabels(
            [
                "Account",
                "Description",
                "Debit",
                "Credit",
                "Folio No",
                "Other Description",
            ]
        )
        # self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
        """)

        # Attach custom delegate for numeric formatting
        self.numeric_delegate = NumericFormatDelegate()
        self.table.setItemDelegateForColumn(2, self.numeric_delegate)  # Debit
        self.table.setItemDelegateForColumn(3, self.numeric_delegate)  # Credit

        self.table.verticalHeader().setVisible(False)
        widths = [270, 220, 140, 140, 170, 370]
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)

        for r in range(self.table.rowCount()):
            self.add_row_widgets(r)

        self.table.itemChanged.connect(self.on_amount_changed)
        self.table.itemChanged.connect(self.recalculate_totals)
        self.table.cellChanged.connect(self.auto_add_row_if_needed)
        QTimer.singleShot(0, self.date_edit.setFocus)
        self.table.setFocus()
        self.table.scrollToBottom()

        inner_layout.addWidget(self.table)
        scroll.setWidget(inner_widget)
        layout.addWidget(scroll)

        # ---- Totals ----
        totals_layout = QHBoxLayout()
        totals_layout.addStretch()
        self.total_debit_label = QLabel("Total Debit: 0.00")
        self.total_credit_label = QLabel("Total Credit: 0.00")
        for lbl in (self.total_debit_label, self.total_credit_label):
            lbl.setStyleSheet("font-weight:bold;")
        totals_layout.addWidget(self.total_debit_label)
        totals_layout.addWidget(self.total_credit_label)
        layout.addLayout(totals_layout)

        # ---- Buttons ----
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        refresh_ledgers_btn = QPushButton("🔄 Refresh")
        refresh_ledgers_btn.setStyleSheet(
            "background-color: #ffa500; color: white;"
        )  # optional styling
        # refresh_ledgers_btn.setFixedSize(120, 35)
        refresh_ledgers_btn.clicked.connect(self.refresh_ledgers_dropdowns)

        self.add_row_btn = QPushButton("➕ Add Row")
        self.add_row_btn.setStyleSheet("background-color:#17a2b8; color:white;")
        self.add_row_btn.clicked.connect(self.add_row)

        self.save_btn = QPushButton("💾 Save")
        self.save_btn.setStyleSheet("background-color:#28a745; color:white;")
        self.save_btn.clicked.connect(self.save_journal_entries)

        self.clear_btn = QPushButton("🧹 Clear")
        self.clear_btn.setStyleSheet("background-color:#ffc107; color:black;")
        self.clear_btn.clicked.connect(self.clear_table)

        self.close_btn = QPushButton("✖️ Close")
        self.close_btn.setStyleSheet("background-color:#dc3545; color:white;")
        self.close_btn.clicked.connect(lambda: close_parent_subwindow(self))

        self.export_btn = QPushButton("📤 Export")
        self.export_btn.setStyleSheet("background-color:#007bff; color:white;")
        self.export_btn.clicked.connect(self.export_to_excel)

        btn_layout.addWidget(refresh_ledgers_btn)
        btn_layout.addWidget(self.add_row_btn)
        btn_layout.addWidget(self.save_btn)
        btn_layout.addWidget(self.clear_btn)
        btn_layout.addWidget(self.close_btn)
        btn_layout.addWidget(self.export_btn)

        layout.addLayout(btn_layout)
        QTimer.singleShot(0, self.date_edit.setFocus)

    # ---------------------------
    # Add widgets for each row
    # ---------------------------
    def add_row_widgets(self, row):
        acc_combo = QComboBox()

        acc_combo.addItem("")

        for ledger_name in self.ledgers:
            acc_combo.addItem(ledger_name)

        self.table.setCellWidget(row, 0, acc_combo)

        acc_combo.currentTextChanged.connect(
            lambda text, r=row: self.on_account_changed(text, r)
        )

        for col in (2, 3):
            item = QTableWidgetItem("")
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, col, item)

    # ---------------------------
    # Handle Debit/Credit auto-zero logic
    # ---------------------------
    def on_amount_changed(self, item):
        """Ensure Debit and Credit are mutually exclusive while typing."""
        row = item.row()
        col = item.column()

        # Only apply for Debit (2) or Credit (3) columns
        if col not in (2, 3):
            return

        # Avoid recursive triggering
        if getattr(self, "_updating_amounts", False):
            return

        self._updating_amounts = True
        try:
            text = item.text().replace(",", "").strip()
            if not text:
                # self._updating_amounts = False
                return

            try:
                value = float(text)
            except ValueError:
                value = 0

            # If Debit changed, set Credit = 0.00
            if col == 2 and value > 0:
                credit_item = self.table.item(row, 3)
                if credit_item is None:
                    credit_item = QTableWidgetItem("0.00")
                    self.table.setItem(row, 3, credit_item)
                else:
                    credit_item.setText("0.00")

            # If Credit changed, set Debit = 0.00
            elif col == 3 and value > 0:
                debit_item = self.table.item(row, 2)
                if debit_item is None:
                    debit_item = QTableWidgetItem("0.00")
                    self.table.setItem(row, 2, debit_item)
                else:
                    debit_item.setText("0.00")

        finally:
            self._updating_amounts = False

    def on_account_changed(self, text, row):
        """Change Name column behavior based on selected account."""
        current_widget = self.table.cellWidget(row, 1)
        if current_widget:
            self.table.removeCellWidget(row, 1)

        # Temporarily block signals to avoid recursion
        self.table.blockSignals(True)
        try:
            member_accounts = [
                "Contribution",
                "Entry Fee",
                "Share Capital",
                "Loan Repay",
            ]

            if text in member_accounts:
                name_combo = QComboBox()
                name_combo.addItem("")  # blank option
                for m in self.members:
                    name_combo.addItem(m["name"], m["sno"])
                self.table.setCellWidget(row, 1, name_combo)
            else:
                name_item = QTableWidgetItem("")
                self.table.setItem(row, 1, name_item)
        finally:
            self.table.blockSignals(False)

    # ---------------------------
    # Auto-add new row if last row is edited
    # ---------------------------
    def auto_add_row_if_needed(self, row, col):
        """Add a new blank row when the last row is filled — without recursion."""
        # Prevent re-entry if already running
        if getattr(self, "_adding_row", False):
            return

        # Only act when editing the last row
        if row != self.table.rowCount() - 1:
            return

        self._adding_row = True
        try:
            # Temporarily block signals to prevent recursion
            self.table.blockSignals(True)
            self.add_row()
        finally:
            self.table.blockSignals(False)
            self._adding_row = False

    def add_row(self):
        current_rows = self.table.rowCount()
        self.table.insertRow(current_rows)
        self.add_row_widgets(current_rows)
        self.recalculate_totals()

    # ---------------------------
    # Totals
    # ---------------------------
    def recalculate_totals(self):
        """Recalculate total debit and credit amounts safely without recursion."""
        # Prevent re-entry or infinite recursion
        if getattr(self, "_updating_amounts", False):
            return

        self._updating_amounts = True
        try:
            # Temporarily block table signals to prevent itemChanged from firing again
            self.table.blockSignals(True)

            total_debit = 0.0
            total_credit = 0.0

            for r in range(self.table.rowCount()):
                # Safe access — get text directly, no formatting or changes
                item_debit = self.table.item(r, 2)
                item_credit = self.table.item(r, 3)

                debit_text = item_debit.text().replace(",", "") if item_debit else "0"
                credit_text = (
                    item_credit.text().replace(",", "") if item_credit else "0"
                )

                try:
                    total_debit += float(debit_text)
                except ValueError:
                    pass

                try:
                    total_credit += float(credit_text)
                except ValueError:
                    pass

            # ✅ Update totals (these are labels, not table items — safe)
            self.total_debit_label.setText(f"Total Debit: {total_debit:,.2f}")
            self.total_credit_label.setText(f"Total Credit: {total_credit:,.2f}")

        finally:
            self.table.blockSignals(False)  # re-enable signals
            self._updating_amounts = False

    # ---------------------------
    # Validate double entry
    # ---------------------------
    def validate_double_entry(self):
        """Ensure total debit equals total credit."""
        total_debit = 0.0
        total_credit = 0.0

        for r in range(self.table.rowCount()):
            debit_str = (self.get_text(r, 2) or "0").replace(",", "")
            credit_str = (self.get_text(r, 3) or "0").replace(",", "")

            try:
                total_debit += float(debit_str)
                total_credit += float(credit_str)
            except ValueError:
                pass  # ignore rows with invalid numbers

        if abs(total_debit - total_credit) > 0.001:
            QMessageBox.warning(
                self,
                "Double Entry Error",
                f"Total Debit ({total_debit:,.2f}) does not equal Total Credit ({total_credit:,.2f}).",
            )
            return False

        return True

    # ---------------------------
    # Save all journal entries
    # --------------------------

    def save_journal_entries(self):
        """Collect UI data and delegate saving to JournalService."""

        if not self.validate_double_entry():
            return

        if not self.current_user:
            QMessageBox.warning(
                self, "Authentication Error", "No logged-in user was found."
            )
            return

        posted_by = self.current_user.get("username")

        if not posted_by:
            QMessageBox.warning(
                self, "Authentication Error", "Unable to determine the current user."
            )
            return

        date_str = self.date_edit.date().toString("yyyy-MM-dd")

        journal_description = (
            self.journal_description.toPlainText().strip()
            if hasattr(self, "journal_description")
            else "General Journal Entry"
        )

        entries = []

        for r in range(self.table.rowCount()):
            account_widget = self.table.cellWidget(r, 0)
            account = account_widget.currentText().strip() if account_widget else ""

            if not account:
                continue

            # -----------------------------
            # Member
            # -----------------------------
            name_widget = self.table.cellWidget(r, 1)

            if isinstance(name_widget, QComboBox):
                member_no = name_widget.currentData()
                description = name_widget.currentText().strip()
            else:
                member_no = None
                description = self.get_text(r, 1)

            # -----------------------------
            # Amounts
            # -----------------------------
            debit = self.get_text(r, 2).replace(",", "").strip() or "0"
            credit = self.get_text(r, 3).replace(",", "").strip() or "0"
            folio_no = self.get_text(r, 4)
            narration = self.get_text(r, 5) or journal_description

            try:
                debit = Decimal(debit)
                credit = Decimal(credit)
            except Exception:
                QMessageBox.warning(
                    self,
                    "Invalid Amount",
                    f"Row {r + 1}: " "Please enter valid debit/credit amounts.",
                )
                return

            entries.append(
                {
                    "ledger_name": account,
                    "member_no": member_no,
                    "description": description,
                    "debit": debit,
                    "credit": credit,
                    "folio_no": folio_no,
                    "narration": narration,
                }
            )

        if not entries:
            QMessageBox.warning(
                self, "No Entries", "Please enter at least one journal entry."
            )
            return

        try:

            result = JournalService.save_journal(
                journal_date=date_str,
                journal_description=journal_description,
                posted_by=posted_by,
                entries=entries,
            )

            QMessageBox.information(
                self,
                "Success",
                (
                    "Journal saved successfully.\n\n"
                    f"Journal: {result['journal_code']}\n"
                    f"Entries: {result.get('entries', len(entries))}\n"
                    f"Debit: {result['total_debit']:,.2f}\n"
                    f"Credit: {result['total_credit']:,.2f}"
                ),
            )

            self.clear_table()

        except Exception as e:

            QMessageBox.critical(
                self,
                "Journal Error",
                f"Failed to save journal:\n\n{e}",
            )

    # ---------------------------
    # Helpers
    # ---------------------------
    def get_text(self, row, col):
        item = self.table.item(row, col)
        return item.text().strip() if item else ""

    def refresh_ledgers_dropdowns(self):
        """Refresh all Account dropdowns from the cached ledger list."""
        ledger_names = self.normalize_ledgers(self.ledgers)
        self.ledgers = ledger_names
        print("REFRESHING LEDGERS:", ledger_names)

        for row in range(self.table.rowCount()):
            combo = self.table.cellWidget(row, 0)
            if not isinstance(combo, QComboBox):
                continue
            current_text = combo.currentText()
            combo.blockSignals(True)

            try:
                combo.clear()
                combo.addItem("")
                for ledger_name in ledger_names:
                    combo.addItem(ledger_name)
                index = combo.findText(current_text)

                if index >= 0:
                    combo.setCurrentIndex(index)
                else:
                    combo.setCurrentIndex(0)

            finally:
                combo.blockSignals(False)

    def clear_table(self):
        for r in range(self.table.rowCount()):
            for c in range(self.table.columnCount()):
                if isinstance(self.table.cellWidget(r, c), QComboBox):
                    self.table.cellWidget(r, c).setCurrentIndex(0)
                else:
                    self.table.setItem(r, c, QTableWidgetItem(""))
        self.total_debit_label.setText("Total Debit: 0.00")
        self.total_credit_label.setText("Total Credit: 0.00")
        QMessageBox.information(
            self, "Cleared", "All journal entries cleared. You can start new entries."
        )

    def export_to_excel(self):
        """Export the current journal table to Excel in Downloads folder."""
        try:
            # ✅ 1. Create export path and filename
            today_str = date.today().strftime("%d-%b-%Y")
            filename = f"Journals-{today_str}.xlsx"

            downloads = os.path.join(os.path.expanduser("~"), "Downloads")
            os.makedirs(downloads, exist_ok=True)
            filepath = os.path.join(downloads, filename)

            # ✅ 2. Create workbook and sheet
            wb = Workbook()
            ws = wb.active
            ws.title = "Journal Entries"

            # ✅ 3. Write headers
            headers = ["Account", "Name", "Debit", "Credit", "Folio No", "Description"]
            ws.append(headers)

            # ✅ 4. Write table rows
            for r in range(self.table.rowCount()):
                row_data = []
                for c in range(self.table.columnCount()):
                    # Account / Name might be widgets
                    widget = self.table.cellWidget(r, c)
                    if isinstance(widget, QComboBox):
                        row_data.append(widget.currentText().strip())
                    else:
                        row_data.append(self.get_text(r, c))
                # Skip fully blank rows
                if any(row_data):
                    ws.append(row_data)

            # ✅ 5. Auto column width
            for col in ws.columns:
                max_len = max(len(str(cell.value or "")) for cell in col)
                ws.column_dimensions[col[0].column_letter].width = max(
                    12, min(max_len + 2, 40)
                )

            # ✅ 6. Save to file
            wb.save(filepath)

            QMessageBox.information(
                self,
                "Export Successful",
                f"Journal entries exported successfully!\n\nSaved to:\n{filepath}",
            )

        except Exception as e:
            QMessageBox.critical(
                self, "Export Error", f"Failed to export journal:\n{e}"
            )

    def normalize_ledgers(self, ledgers):
        """Convert LedgerService results into a simple list of ledger names."""

        result = []

        for row in ledgers or []:
            if isinstance(row, dict):
                name = row.get("ledger_name")

            elif isinstance(row, (tuple, list)):
                # Expected shape: (ledger_id, ledger_name, ...)
                name = row[1] if len(row) > 1 else None

            else:
                # Already a string
                name = row

            if name:
                name = str(name).strip()

                if name and name not in result:
                    result.append(name)

        return result


class NumericFormatDelegate(QItemDelegate):
    """
    Delegate that auto-formats Debit/Credit cells with comma separators while typing,
    but does NOT force .00 until editing is finished.
    """

    def createEditor(self, parent, option, index):
        editor = QLineEdit(parent)
        editor.setAlignment(Qt.AlignRight)
        editor.textChanged.connect(lambda: self.format_number_live(editor))
        return editor

    def setEditorData(self, editor, index):
        value = index.model().data(index, Qt.EditRole)
        if value:
            text = str(value).replace(",", "")
            try:
                val = float(text)
                editor.setText(f"{val:,.2f}".rstrip("0").rstrip("."))
            except ValueError:
                editor.setText(text)
        else:
            editor.setText("")

    def setModelData(self, editor, model, index):
        text = editor.text().replace(",", "")
        # when user finishes typing, force consistent .2f format
        try:
            if text:
                val = float(text)
                model.setData(index, f"{val:,.2f}", Qt.EditRole)
            else:
                model.setData(index, "", Qt.EditRole)
        except ValueError:
            model.setData(index, text, Qt.EditRole)

    def format_number_live(self, editor):
        """
        Light comma formatting that does NOT force decimal places
        during typing.
        """
        text = editor.text().replace(",", "")
        if not text or text == "-":
            return
        try:
            # handle partial decimals gracefully
            if text.endswith("."):
                int_part = text[:-1]
                formatted = f"{int(int_part):,}." if int_part.isdigit() else text
            elif "." in text:
                parts = text.split(".")
                if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                    formatted = f"{int(parts[0]):,}.{parts[1]}"
                else:
                    formatted = text
            else:
                formatted = f"{int(text):,}"
            cursor_pos = editor.cursorPosition()
            editor.blockSignals(True)
            editor.setText(formatted)
            editor.blockSignals(False)
            editor.setCursorPosition(len(formatted))
        except ValueError:
            pass
