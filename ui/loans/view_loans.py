# ui/loans/view_loans.py

from PyQt5.QtWidgets import (
    QWidget,
    QDateEdit,
    QLineEdit,
    QHeaderView,
    QInputDialog,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QLabel,
)

from PyQt5.QtGui import QIcon
from PyQt5.QtCore import QDate, pyqtSignal, QThread, QTimer, Qt

from services.loan_service import LoanService
from services.user_service import user_has_permission
from ui.resources import resource_path

# ================================================================
# WORKER
# ================================================================


class ViewLoansWorker(QThread):
    """
    Background worker used to load loans without blocking
    the PyQt5 UI thread.
    """

    finished = pyqtSignal(list)
    error = pyqtSignal(str)

    def __init__(self, from_dt, to_dt, keyword=""):
        super().__init__()

        self.from_dt = from_dt
        self.to_dt = to_dt
        self.keyword = keyword

    def run(self):
        try:
            rows = LoanService.search_loans(
                self.keyword,
                self.from_dt,
                self.to_dt,
            )

            self.finished.emit(list(rows or []))

        except Exception as exc:
            self.error.emit(str(exc))


# ================================================================
# MAIN WINDOW
# ================================================================


class ViewMemberLoansWindow(QWidget):

    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)

        self.current_user = current_user or {}

        self.worker = None
        self._loaded = False

        self.setWindowTitle("All Loans")
        self.resize(1200, 650)

        try:
            self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        except Exception:
            pass

        self.setup_ui()

        QTimer.singleShot(0, self.view_loans_async)

    # ============================================================
    # UI SETUP
    # ============================================================

    def setup_ui(self):
        layout = QVBoxLayout(self)

        # --------------------------------------------------------
        # TITLE
        # --------------------------------------------------------
        title_layout = QHBoxLayout()
        title = QLabel("Member Loans")
        title.setStyleSheet("""
            QLabel {
                font-size: 20px;
                font-weight: bold;
                padding: 5px;
            }
        """)

        title_layout.addWidget(title)
        title_layout.addStretch()

        layout.addLayout(title_layout)

        # --------------------------------------------------------
        # SEARCH BAR
        # --------------------------------------------------------

        top_bar = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by SNo, Loan No, or Member Name")
        self.search_input.returnPressed.connect(self.search_loans)

        # --------------------------------------------------------
        # FROM DATE
        # --------------------------------------------------------
        self.from_date = QDateEdit()
        self.from_date.setCalendarPopup(True)
        self.from_date.setDate(QDate.currentDate().addMonths(-1))
        self.from_date.dateChanged.connect(self._date_filter_changed)

        # --------------------------------------------------------
        # TO DATE
        # --------------------------------------------------------

        self.to_date = QDateEdit()
        self.to_date.setCalendarPopup(True)
        self.to_date.setDate(QDate.currentDate())
        self.to_date.dateChanged.connect(self._date_filter_changed)

        # --------------------------------------------------------
        # BUTTONS
        # --------------------------------------------------------

        search_btn = QPushButton("Search")
        search_btn.clicked.connect(self.search_loans)
        refresh_btn = QPushButton("🔄 Refresh")
        refresh_btn.setStyleSheet("""
            QPushButton {
                background-color: #4169e1;
                color: white;
                padding: 6px 12px;
                border-radius: 4px;
            }

            QPushButton:hover {
                background-color: #3158d4;
            }
        """)

        refresh_btn.clicked.connect(self.view_loans_async)
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self.clear_search)

        # --------------------------------------------------------
        # ADD WIDGETS
        # --------------------------------------------------------

        top_bar.addWidget(self.search_input, 2)
        top_bar.addWidget(QLabel("From:"))
        top_bar.addWidget(self.from_date)
        top_bar.addWidget(QLabel("To:"))
        top_bar.addWidget(self.to_date)
        top_bar.addWidget(search_btn)
        top_bar.addWidget(clear_btn)
        top_bar.addWidget(refresh_btn)
        layout.addLayout(top_bar)

        # --------------------------------------------------------
        # STATUS LABEL
        # --------------------------------------------------------

        self.status_label = QLabel("Loading loans...")

        self.status_label.setStyleSheet("""
            QLabel {
                color: #666666;
                padding: 3px;
            }
        """)

        layout.addWidget(self.status_label)

        # --------------------------------------------------------
        # TABLE
        # --------------------------------------------------------

        self.table = QTableWidget()

        # 9 columns now
        self.table.setColumnCount(9)

        self.table.setHorizontalHeaderLabels(
            [
                "Loan No",
                "Member SNo",
                "Member Name",
                "Loan Amount",
                "Total Payable",
                "Period",
                "Loan Date",
                "Status",
                "Action",
            ]
        )

        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;
                background-color: #f7f7f7;
                padding: 6px;
                font-weight: bold;
            }
        """)

        header.setSectionResizeMode(QHeaderView.Stretch)

        # Action column
        header.setSectionResizeMode(8, QHeaderView.ResizeToContents)

        # Number of months column
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)

        layout.addWidget(self.table)

    # ============================================================
    # SHOW EVENT
    # ============================================================

    def showEvent(self, event):
        super().showEvent(event)
        if not self._loaded:
            self._loaded = True
            self.view_loans_async()

    # ============================================================
    # DATE FILTER
    # ============================================================
    def _date_filter_changed(self):
        if not self._loaded:
            return

        # Do not automatically query every time
        # the date changes.
        #
        # Search / Refresh performs the query.

    # ============================================================
    # VALIDATE DATES
    # ============================================================

    def _get_date_range(self):

        from_dt = self.from_date.date().toPyDate()
        to_dt = self.to_date.date().toPyDate()
        if from_dt > to_dt:
            QMessageBox.warning(
                self,
                "Invalid Date Range",
                "The From date cannot be later than the To date.",
            )

            return None, None

        return from_dt, to_dt

    # ============================================================
    # LOAD LOANS
    # ============================================================

    def view_loans_async(self):
        from_dt, to_dt = self._get_date_range()
        if from_dt is None:
            return

        keyword = self.search_input.text().strip()
        self._set_loading(True)
        self.worker = ViewLoansWorker(
            from_dt,
            to_dt,
            keyword,
        )

        self.worker.finished.connect(self.apply_loans)
        self.worker.error.connect(self.handle_worker_error)
        self.worker.finished.connect(self._worker_finished)
        self.worker.error.connect(self._worker_finished)
        self.worker.start()

    # ============================================================
    # WORKER FINISHED
    # ============================================================

    def _worker_finished(self, *_):
        self._set_loading(False)

    # ============================================================
    # LOADING STATE
    # ============================================================

    def _set_loading(self, loading):

        if loading:
            self.status_label.setText("Loading loans...")
            self.search_input.setEnabled(False)
        else:
            self.search_input.setEnabled(True)

    # ============================================================
    # APPLY LOANS
    # ============================================================

    def apply_loans(self, rows):
        self.table.setSortingEnabled(False)
        self.table.setUpdatesEnabled(False)
        try:
            self.table.clearContents()
            self.table.setRowCount(len(rows))
            for row_index, row in enumerate(rows):
                self._populate_row(row_index, row)
            self.status_label.setText(f"{len(rows)} loan(s) found.")

        finally:

            self.table.setUpdatesEnabled(True)

            self.table.setSortingEnabled(True)

    # ============================================================
    # POPULATE ROW
    # ============================================================

    def _populate_row(self, row_index, row):

        loan_no = row.get("Loan_no", "")
        sno = row.get("SNo", "")
        member_name = row.get("member_name", "")
        loan_amount = row.get("Loan_Amt", 0)
        total_payable = row.get("Total_Payable", 0)

        # --------------------------------------------------------
        # NUMBER OF MONTHS
        # --------------------------------------------------------

        number_of_months = row.get("Instalments", row.get("Instalments", 0))
        loan_date = row.get("Loan_Date", "")
        status = row.get("Status", "")

        # --------------------------------------------------------
        # TEXT CELLS
        # --------------------------------------------------------

        self.table.setItem(row_index, 0, QTableWidgetItem(str(loan_no)))
        self.table.setItem(row_index, 1, QTableWidgetItem(str(sno)))
        self.table.setItem(row_index, 2, QTableWidgetItem(str(member_name or "")))
        self.table.setItem(
            row_index, 3, QTableWidgetItem(self._format_amount(loan_amount))
        )
        self.table.setItem(
            row_index, 4, QTableWidgetItem(self._format_amount(total_payable))
        )

        # --------------------------------------------------------
        # NUMBER OF MONTHS
        # --------------------------------------------------------

        months_item = QTableWidgetItem(str(number_of_months or 0))
        months_item.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(row_index, 5, months_item)

        # --------------------------------------------------------
        # LOAN DATE
        # --------------------------------------------------------

        self.table.setItem(row_index, 6, QTableWidgetItem(str(loan_date)))

        # --------------------------------------------------------
        # STATUS
        # --------------------------------------------------------

        self.table.setItem(row_index, 7, QTableWidgetItem(str(status or "")))

        # --------------------------------------------------------
        # ACTION
        # --------------------------------------------------------

        button = QPushButton("Reverse")

        button.setStyleSheet("""
            QPushButton {
                background-color: #dc3545;
                color: white;
                padding: 5px 12px;
                border-radius: 4px;
            }

            QPushButton:hover {
                background-color: #c82333;
            }

            QPushButton:disabled {
                background-color: #999999;
                color: #eeeeee;
            }
        """)

        button.clicked.connect(
            lambda checked=False, ln=loan_no: self.reverse_selected_loan(ln)
        )
        # --------------------------------------------------------
        # DISABLE ALREADY REVERSED
        # --------------------------------------------------------
        if str(status).lower() == "reversed":
            button.setEnabled(False)
            button.setText("Reversed")
        # --------------------------------------------------------
        # DISABLE CLOSED
        # --------------------------------------------------------
        elif str(status).lower() == "closed":
            button.setEnabled(False)
            button.setText("Closed")
        # --------------------------------------------------------
        # PERMISSION
        # --------------------------------------------------------
        elif not self.has_reverse_permission():
            button.setEnabled(False)
            button.setToolTip("You do not have permission to reverse loans.")
        self.table.setCellWidget(row_index, 8, button)

    # ============================================================
    # FORMAT MONEY
    # ============================================================
    @staticmethod
    def _format_amount(value):
        try:
            return f"{float(value or 0):,.2f}"
        except (
            ValueError,
            TypeError,
        ):
            return "0.00"

    # ============================================================
    # SEARCH
    # ============================================================
    def search_loans(self):
        keyword = self.search_input.text().strip()
        if not keyword:
            self.view_loans_async()
            return

        self.view_loans_async()

    # ============================================================
    # CLEAR SEARCH
    # ============================================================
    def clear_search(self):
        self.search_input.clear()
        self.view_loans_async()

    # ============================================================
    # PERMISSION
    # ============================================================
    def has_reverse_permission(self):
        user_id = self.current_user.get("user_id")
        if not user_id:
            return False
        try:
            return bool(user_has_permission(user_id, "reverse_loan"))
        except Exception:
            return False

    # ============================================================
    # REVERSE LOAN
    # ============================================================
    def reverse_selected_loan(self, loan_no):
        if not loan_no:
            QMessageBox.warning(self, "Invalid Loan", "No loan was selected.")
            return
        # --------------------------------------------------------
        # PERMISSION
        # -------------------------------------------------------
        if not self.has_reverse_permission():
            QMessageBox.warning(
                self, "Access Denied", "You do not have permission to reverse loans."
            )
            return

        # --------------------------------------------------------
        # CURRENT USER
        # --------------------------------------------------------
        username = self.current_user.get("username")
        user_id = self.current_user.get("user_id")
        # --------------------------------------------------------
        # REQUEST USERNAME IF MISSING
        # --------------------------------------------------------
        if not username and not user_id:
            username, ok = QInputDialog.getText(
                self, "Admin Username", "Enter admin username:"
            )

            if not ok or not username.strip():
                return
            username = username.strip()
        # --------------------------------------------------------
        # ADMIN PASSWORD
        # --------------------------------------------------------

        password, ok = QInputDialog.getText(
            self, "Admin Confirmation", "Enter admin password:", QLineEdit.Password
        )
        if not ok:
            return
        if not password:
            QMessageBox.warning(
                self, "Password Required", "Please enter the admin password."
            )

            return

        identifier = user_id if user_id else username

        # --------------------------------------------------------
        # VERIFY PASSWORD
        # --------------------------------------------------------

        try:

            valid = LoanService.verify_admin_password(identifier, password)
        except Exception as exc:
            QMessageBox.critical(self, "Authentication Error", str(exc))
            return
        if not valid:
            QMessageBox.critical(self, "Authentication Failed", "Invalid password.")
            return

        # --------------------------------------------------------
        # RESOLVE USER ID IF NEEDED
        # --------------------------------------------------------

        uid = user_id
        if not uid and username:
            try:
                uid = LoanService.resolve_user_id(username)
            except Exception as exc:
                QMessageBox.critical(self, "Error", str(exc))
                return

        # --------------------------------------------------------
        # CHECK PERMISSION AGAIN
        # --------------------------------------------------------
        if not uid:
            QMessageBox.warning(
                self, "Access Denied", "Unable to identify the current user."
            )

            return

        try:

            permitted = user_has_permission(uid, "reverse_loan")

        except Exception:

            permitted = False

        if not permitted:

            QMessageBox.warning(
                self, "Access Denied", "You do not have permission to reverse loans."
            )

            return

        # --------------------------------------------------------
        # LOAD LOAN
        # --------------------------------------------------------
        try:
            loan = LoanService.get_loan(loan_no)
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"Unable to load loan:\n{exc}")
            return
        if not loan:
            QMessageBox.warning(
                self, "Loan Not Found", f"Loan {loan_no} could not be found."
            )
            return

        status = loan.get("Status", "")

        # --------------------------------------------------------
        # ALREADY REVERSED
        # --------------------------------------------------------
        if str(status).lower() == "reversed":
            QMessageBox.information(
                self, "Already Reversed", f"Loan {loan_no} has already been reversed."
            )
            self.view_loans_async()
            return

        # --------------------------------------------------------
        # CLOSED LOAN
        # --------------------------------------------------------

        if str(status).lower() == "closed":

            QMessageBox.warning(
                self,
                "Cannot Reverse",
                f"Loan {loan_no} is closed and cannot be reversed.",
            )

            return

        # --------------------------------------------------------
        # REASON
        # --------------------------------------------------------

        reason, ok = QInputDialog.getText(
            self, "Reverse Loan", f"Enter reason for reversing loan {loan_no}:"
        )

        if not ok:

            return

        reason = reason.strip()
        if not reason:
            QMessageBox.warning(
                self, "Reason Required", "A reason is required before reversing a loan."
            )
            return

        # --------------------------------------------------------
        # CONFIRM
        # --------------------------------------------------------

        reply = QMessageBox.question(
            self,
            "Confirm Reversal",
            (
                f"Are you sure you want to reverse loan "
                f"{loan_no}?\n\n"
                f"Reason: {reason}"
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )

        if reply != QMessageBox.Yes:

            return

        # --------------------------------------------------------
        # PERFORM REVERSAL
        # --------------------------------------------------------

        try:
            reversed_by = username if username else str(uid)
            LoanService.reverse_loan(loan_no, reason, reversed_by)
            QMessageBox.information(
                self, "Success", f"Loan {loan_no} was reversed successfully."
            )
            # Refresh table
            self.view_loans_async()

        except Exception as exc:
            QMessageBox.critical(self, "Reversal Failed", str(exc))

    # ============================================================
    # WORKER ERROR
    # ============================================================

    def handle_worker_error(self, message):
        self.table.clearContents()
        self.table.setRowCount(0)
        self.status_label.setText("Failed to load loans.")
        QMessageBox.critical(
            self, "Database Error", f"Unable to load loans:\n\n{message}"
        )

    # ============================================================
    # CLOSE EVENT
    # ============================================================

    def closeEvent(self, event):
        if self.worker is not None:
            if self.worker.isRunning():
                self.worker.quit()
                self.worker.wait(2000)
        event.accept()
