# posting_dialog.py
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QMessageBox,
    QTabWidget,
    QPushButton,
    QDateEdit,
    QTableWidget,
    QWidget,
    QHeaderView,
    QTableWidgetItem,
)

from PyQt5.QtCore import QDate

from openpyxl import Workbook

wb = Workbook()

from datetime import date
from db_connection_b2k import get_connection  # type: ignore
from ui.resources import resource_path
from ui.posting.post_journal_page import PostJournalWindow
from services.journal_service import JournalService


class JournalManagerWindow(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Journal Manager")
        self.resize(1000, 600)
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.setup_ui()
        self.load_journals()

    def setup_ui(self):
        layout = QVBoxLayout(self)

        # Tabs
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # --- Tab 1: View Journals ---
        self.tab_journals = QWidget()
        tab_layout = QVBoxLayout(self.tab_journals)

        # Date filters and buttons for Tab 1
        filter_layout = QHBoxLayout()
        filter_layout.addWidget(QLabel("From:"))
        self.journal_from_date = QDateEdit(QDate.currentDate().addMonths(-1))
        self.journal_from_date.setCalendarPopup(True)
        filter_layout.addWidget(self.journal_from_date)

        filter_layout.addWidget(QLabel("To:"))
        self.journal_to_date = QDateEdit(QDate.currentDate())
        self.journal_to_date.setCalendarPopup(True)
        filter_layout.addWidget(self.journal_to_date)

        self.journal_refresh_btn = QPushButton("🔄 Refresh")
        self.journal_refresh_btn.setStyleSheet("background-color:#17a2b8; color:white;")
        self.journal_refresh_btn.clicked.connect(self.load_journals)
        filter_layout.addWidget(self.journal_refresh_btn)

        self.add_btn = QPushButton("Add New Journal")
        self.add_btn.setStyleSheet("background-color:#28a745; color:white;")
        self.add_btn.clicked.connect(self.add_new_journal)
        filter_layout.addWidget(self.add_btn)

        filter_layout.addStretch()
        tab_layout.addLayout(filter_layout)

        # Journal table
        self.table_journals = QTableWidget(0, 4)
        self.table_journals.setHorizontalHeaderLabels(
            ["Journal ID", "Journal Code", "Date", "Description"]
        )
        self.table_journals.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table_journals.selectionModel().selectionChanged.connect(
            self.load_selected_journal_entries
        )
        tab_layout.addWidget(self.table_journals)

        self.tabs.addTab(self.tab_journals, "View Journals")

        # --- Tab 2: View Journal Entries ---
        self.tab_entries = QWidget()
        entries_layout = QVBoxLayout(self.tab_entries)

        # Date filters and refresh for entries tab
        entry_filter_layout = QHBoxLayout()
        entry_filter_layout.addWidget(QLabel("From:"))
        self.entry_from_date = QDateEdit(QDate.currentDate().addMonths(-1))
        self.entry_from_date.setCalendarPopup(True)
        entry_filter_layout.addWidget(self.entry_from_date)

        entry_filter_layout.addWidget(QLabel("To:"))
        self.entry_to_date = QDateEdit(QDate.currentDate())
        self.entry_to_date.setCalendarPopup(True)
        entry_filter_layout.addWidget(self.entry_to_date)

        self.entry_refresh_btn = QPushButton("🔄 Refresh")
        self.entry_refresh_btn.setStyleSheet("background-color:#17a2b8; color:white;")
        self.entry_refresh_btn.clicked.connect(self.load_all_entries)
        entry_filter_layout.addWidget(self.entry_refresh_btn)
        entry_filter_layout.addStretch()
        entries_layout.addLayout(entry_filter_layout)

        # Entries table
        self.table_entries = QTableWidget(0, 7)
        self.table_entries.setHorizontalHeaderLabels(
            [
                "Entry ID",
                "Journal Code",
                "Ledger",
                "Member No",
                "Description",
                "Debit",
                "Credit",
                "Folio No",
            ]
        )
        self.table_entries.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        entries_layout.addWidget(self.table_entries)

        self.tabs.addTab(self.tab_entries, "View Journal Entries")

        self.journal_from_date.setFocus()

    # ---------------------------
    # Load journals for Tab 1
    # ---------------------------
    def load_journals(self):
        from_date = self.journal_from_date.date().toString("yyyy-MM-dd")
        to_date = self.journal_to_date.date().toString("yyyy-MM-dd")

        conn = get_connection()

        try:
            rows = JournalService.get_journals_by_date(conn, from_date, to_date)
        except Exception as e:
            QMessageBox.critical(
                self,
                "Journal Error",
                f"Failed to load journals:\n\n{type(e).__name__}: {e}",
            )
            return
        finally:
            conn.close()

        self.table_journals.setRowCount(0)

        for row in rows:
            r = self.table_journals.rowCount()
            self.table_journals.insertRow(r)

            self.table_journals.setItem(r, 0, QTableWidgetItem(str(row["journal_id"])))

            self.table_journals.setItem(
                r, 1, QTableWidgetItem(str(row["journal_code"] or ""))
            )

            self.table_journals.setItem(
                r, 2, QTableWidgetItem(str(row["journal_date"] or ""))
            )

            self.table_journals.setItem(
                r, 3, QTableWidgetItem(str(row["description"] or ""))
            )

    # ---------------------------
    # Load entries for selected journal (Tab 2)
    # ---------------------------
    def load_selected_journal_entries(self):
        selected = self.table_journals.selectedItems()
        if not selected:
            return
        row = selected[0].row()
        journal_id = int(self.table_journals.item(row, 0).text())

        self.load_entries_for_journal(journal_id)

    def load_entries_for_journal(self, journal_id):
        conn = get_connection()

        try:
            rows = JournalService.get_entries_by_journal(conn, journal_id)
        except Exception as e:
            QMessageBox.critical(
                self,
                "Journal Entry Error",
                f"Failed to load journal entries:\n\n" f"{type(e).__name__}: {e}",
            )
            return
        finally:
            conn.close()

        self.table_entries.setRowCount(0)

        for row_data in rows:
            r = self.table_entries.rowCount()
            self.table_entries.insertRow(r)

            self.table_entries.setItem(
                r, 0, QTableWidgetItem(str(row_data["entry_id"]))
            )

            self.table_entries.setItem(
                r, 1, QTableWidgetItem(str(row_data["journal_code"] or ""))
            )

            self.table_entries.setItem(
                r, 2, QTableWidgetItem(str(row_data["ledger_name"] or ""))
            )

            self.table_entries.setItem(
                r, 3, QTableWidgetItem(str(row_data["member_no"] or ""))
            )

            self.table_entries.setItem(
                r, 4, QTableWidgetItem(str(row_data["description"] or ""))
            )

            self.table_entries.setItem(
                r, 5, QTableWidgetItem(f"{float(row_data['debit'] or 0):,.2f}")
            )

            self.table_entries.setItem(
                r, 6, QTableWidgetItem(f"{float(row_data['credit'] or 0):,.2f}")
            )

            self.table_entries.setItem(
                r, 7, QTableWidgetItem(str(row_data["folio_no"] or ""))
            )

    # ---------------------------
    # Load all entries in date range (Tab 2)
    # ---------------------------
    def load_all_entries(self):
        from_date = self.entry_from_date.date().toString("yyyy-MM-dd")
        to_date = self.entry_to_date.date().toString("yyyy-MM-dd")

        conn = get_connection()

        try:
            rows = JournalService.get_entries_by_date(conn, from_date, to_date)
        except Exception as e:
            QMessageBox.critical(
                self,
                "Journal Entry Error",
                f"Failed to load journal entries:\n\n" f"{type(e).__name__}: {e}",
            )
            return
        finally:
            conn.close()

        self.table_entries.setRowCount(0)

        for row_data in rows:
            r = self.table_entries.rowCount()
            self.table_entries.insertRow(r)

            self.table_entries.setItem(
                r, 0, QTableWidgetItem(str(row_data["entry_id"]))
            )

            self.table_entries.setItem(
                r, 1, QTableWidgetItem(str(row_data["journal_code"] or ""))
            )

            self.table_entries.setItem(
                r, 2, QTableWidgetItem(str(row_data["ledger_name"] or ""))
            )

            self.table_entries.setItem(
                r, 3, QTableWidgetItem(str(row_data["member_no"] or ""))
            )

            self.table_entries.setItem(
                r, 4, QTableWidgetItem(str(row_data["description"] or ""))
            )

            self.table_entries.setItem(
                r, 5, QTableWidgetItem(f"{float(row_data['debit'] or 0):,.2f}")
            )

            self.table_entries.setItem(
                r, 6, QTableWidgetItem(f"{float(row_data['credit'] or 0):,.2f}")
            )

            self.table_entries.setItem(
                r, 7, QTableWidgetItem(str(row_data["folio_no"] or ""))
            )

    # ---------------------------
    # Add New Journal
    # ---------------------------
    def add_new_journal(self):
        self.new_window = PostJournalWindow()
        self.new_window.clear_table()
        self.new_window.show()
