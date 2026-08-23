import pymysql
from PyQt5 import sip
from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QMessageBox,
    QLineEdit,
    QLabel,
    QGroupBox,
    QTabWidget,
    QPushButton,
    QFormLayout,
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QObject
from PyQt5.QtGui import QIcon


from login_window import LoginWindow
from ui.resources import resource_path

from db_connection_b2k import get_connection, get_master_connection  # type: ignore


class saccoName:
    """Represents a SACCO with all key details."""

    def __init__(
        self,
        name: str,
        address: str,
        reg_no: str,
        phone: str = "",
        email: str = "",
        logo_path: str = None,
    ):

        self.name = name
        self.address = address
        self.reg_no = reg_no
        self.phone = phone
        self.email = email
        self.logo_path = logo_path  # optional logo for reports

    def report_header_html(
        self, report_title: str = "", account_name: str = "", date_range: str = ""
    ) -> str:
        """Return HTML header for reports with SACCO info, report title, account, and date range."""
        html = "<div style='text-align:center;'>"
        if self.logo_path:
            html += f"<img src='{self.logo_path}' width='100'><br>"
        html += f"<h4>{self.name}</h4>"
        html += f"<h5p>{self.address}<br>Reg No: {self.reg_no}</h5>"
        if report_title:
            html += f"<h4>{report_title}</h4>"
        if account_name:
            html += f"<h6><b>Account:</b> {account_name}</h6>"
        if date_range:
            html += f"<h6><b>Period:</b> {date_range}</h6>"
        html += "</div>"
        return html

    def report_header_text(
        self, report_title: str = "", account_name: str = "", date_range: str = ""
    ) -> str:
        """Return plain text header for console or PDF reports."""
        lines = [self.name, self.address, f"Reg No: {self.reg_no}"]
        if report_title:
            lines.append(report_title)
        if account_name:
            lines.append(f"Account: {account_name}")
        if date_range:
            lines.append(f"Period: {date_range}")
        return "\n".join(lines)


class SaccoWorker(QThread):
    result = pyqtSignal(str, object)

    def __init__(self, action, payload):
        super().__init__()
        self.action = action
        self.payload = payload

    def run(self):
        try:
            # -------------------------
            # SINGLE UPDATE
            # -------------------------
            if self.action == "update":
                sql, params = self.payload

                conn = self._pick_connection(sql)
                with conn.cursor() as cursor:
                    cursor.execute(sql, params)
                    conn.commit()

                conn.close()
                self.result.emit(self.action, True)

            # -------------------------
            # MULTI UPDATE
            # -------------------------
            elif self.action == "multi_update":
                for sql, params in self.payload:
                    conn = self._pick_connection(sql)
                    with conn.cursor() as cursor:
                        cursor.execute(sql, params)
                        conn.commit()
                    conn.close()

                self.result.emit(self.action, True)

            # -------------------------
            # LOAD (SACCO ONLY)
            # -------------------------
            elif self.action == "load":
                conn = get_connection()
                with conn.cursor(pymysql.cursors.DictCursor) as cursor:
                    cursor.execute(
                        "SELECT * FROM sacco_details WHERE name=%s", (self.payload,)
                    )
                    data = cursor.fetchone()

                conn.close()
                self.result.emit(self.action, data)

        except Exception as e:
            print("Worker error:", e)
            self.result.emit(self.action, False)

    # -------------------------
    # CONNECTION ROUTER
    # -------------------------
    def _pick_connection(self, sql):
        sql_lower = sql.lower()

        # ONLY saccos table uses master DB
        if "saccos" in sql_lower:
            return get_master_connection()

        # everything else
        return get_connection()


class SaccoManager(QWidget):
    """Manage SACCO Details with a polished UI."""

    def __init__(self, parent=None, current_user=None, **kwargs):
        super().__init__(parent)
        self.current_user = current_user
        self.current_sacco = None
        self.setWindowTitle("SACCO Management")
        self.setWindowIcon(QIcon(resource_path("icons/sacc.ico")))
        self.setFixedSize(600, 460)  # Slightly bigger for spacing

        # Main layout
        self.main_layout = QVBoxLayout()
        self.main_layout.setContentsMargins(15, 15, 15, 15)
        self.main_layout.setSpacing(10)
        self.setLayout(self.main_layout)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane { border: 1px solid #dcdcdc; background: #ffffff; }
            QTabBar::tab { height: 35px; width: 230px; font-weight: bold; }
            QTabBar::tab:selected { background: #F0F0F0; }
        """)
        self.main_layout.addWidget(self.tabs)

        # Info tab (view/edit SACCO details)
        self.info_tab = QWidget()
        self.info_layout = QVBoxLayout()
        self.info_layout.setContentsMargins(20, 20, 20, 20)
        self.info_layout.setSpacing(15)
        self.info_tab.setLayout(self.info_layout)
        self.tabs.addTab(self.info_tab, "Manage SACCO Info")

        # Form group box
        self.form_group = QGroupBox("SACCO Details")
        self.form_group.setStyleSheet("QGroupBox { font-weight: bold; }")
        self.form_layout = QFormLayout()
        self.form_layout.setLabelAlignment(Qt.AlignRight)
        self.form_layout.setFormAlignment(Qt.AlignTop)
        self.form_layout.setHorizontalSpacing(20)
        self.form_layout.setVerticalSpacing(10)
        self.form_group.setLayout(self.form_layout)
        self.info_layout.addWidget(self.form_group)

        # Input fields + buttons
        self.sacco_name_edit = QLineEdit()
        self._add_row("SACCO Name:", self.sacco_name_edit, self.update_sacco_name)

        # Phone
        self.phone_edit = QLineEdit()
        self._add_row("Phone:", self.phone_edit, self.update_phone)

        # Address
        self.address_edit = QLineEdit()
        self._add_row("Address:", self.address_edit, self.update_address)

        # Optional: Email (if needed)
        self.email_edit = QLineEdit()
        self._add_row("Email:", self.email_edit, self.update_email)

        self.entry_fee_edit = QLineEdit()
        self._add_row("Entry Fee:", self.entry_fee_edit, self.update_entry_fee)

        self.min_share_edit = QLineEdit()
        self._add_row("Minimum Share:", self.min_share_edit, self.update_min_share)

        self.multiplier_edit = QLineEdit()
        self._add_row("Loan Multiplier:", self.multiplier_edit, self.update_multiplier)

        # Status label
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: green; font-weight: bold;")
        self.info_layout.addWidget(self.status_lbl, alignment=Qt.AlignCenter)

    def _add_row(self, label_text, line_edit, update_callback):
        """Helper to add a field with a small update button."""
        line_edit.setFixedWidth(200)
        update_btn = QPushButton("Update")
        update_btn.setFixedWidth(100)
        update_btn.setStyleSheet("""
            QPushButton { background-color: #007bff; color: white; border-radius: 5px; padding: 3px; }
            QPushButton:hover { background-color: #0056b3; }
        """)
        update_btn.clicked.connect(update_callback)

        h_layout = QHBoxLayout()
        h_layout.addWidget(line_edit)
        h_layout.addWidget(update_btn)
        self.form_layout.addRow(label_text, h_layout)

    def load_sacco(self, sacco_name):
        self.worker = SaccoWorker("load", sacco_name)
        self.worker.result.connect(self.on_sacco_loaded)
        self.worker.start()

    def on_sacco_loaded(self, action, data):
        if not data:
            QMessageBox.warning(self, "No SACCO", "No SACCO found.")
            return

        self.current_sacco = data
        self.refresh_ui()

        self.sacco_name_edit.setText(data["name"])
        self.phone_edit.setText(data.get("phone", ""))
        self.address_edit.setText(data.get("address", ""))
        self.email_edit.setText(data.get("email", ""))
        self.entry_fee_edit.setText(str(data["entry_fee"]))
        self.min_share_edit.setText(str(data["min_share"]))
        self.multiplier_edit.setText(str(data["Contr_Multiplier"]))

        self.status_lbl.setText(f"Loaded SACCO: {data['name']}")

    def refresh_ui(self):
        if not self.current_sacco:
            return

        data = self.current_sacco

        self.sacco_name_edit.setText(data["name"])
        self.phone_edit.setText(data.get("phone", ""))
        self.address_edit.setText(data.get("address", ""))
        self.email_edit.setText(data.get("email", ""))
        self.entry_fee_edit.setText(str(data["entry_fee"]))
        self.min_share_edit.setText(str(data["min_share"]))
        self.multiplier_edit.setText(str(data["Contr_Multiplier"]))

    # ----------------- Database Actions -----------------
    def update_sacco_name(self):
        new_name = self.sacco_name_edit.text().strip()
        old_name = self.current_sacco["name"]

        if not new_name:
            QMessageBox.warning(self, "Invalid Input", "SACCO name cannot be empty.")
            return

        if new_name == old_name:
            return

        sql1 = "UPDATE sacco_details SET name=%s WHERE name=%s"
        payload1 = (sql1, (new_name, old_name))

        sql2 = "UPDATE saccos SET sacco_name=%s WHERE sacco_name=%s"
        payload2 = (sql2, (new_name, old_name))

        # 🔥 store thread on self
        self.worker1 = SaccoWorker("update", payload1)

        def after_first(_, success):
            if not success:
                return

            # 🔥 also store second thread on self
            self.worker2 = SaccoWorker("update", payload2)
            self.worker2.result.connect(
                lambda a, success: self.on_update_done("SACCO Name", success)
            )
            self.worker2.finished.connect(self.worker2.deleteLater)
            self.worker2.start()

        self.worker1.result.connect(after_first)
        self.worker1.finished.connect(self.worker1.deleteLater)
        self.worker1.start()

    def update_entry_fee(self):
        try:
            new_fee = float(self.entry_fee_edit.text())
        except ValueError:
            QMessageBox.warning(self, "Invalid Input", "Please enter a valid number.")
            return

        sql1 = "UPDATE sacco_details SET entry_fee=%s WHERE name=%s"
        sql2 = "UPDATE saccos SET entry_fee=%s WHERE sacco_name=%s"

        payload = [
            (sql1, (new_fee, self.current_sacco["name"])),
            (sql2, (new_fee, self.current_sacco["name"])),
        ]

        self.worker = SaccoWorker("multi_update", payload)
        self.worker.result.connect(
            lambda a, success: self.on_update_done("Entry Fee", success)
        )
        self.worker.start()

    def update_min_share(self):
        try:
            new_min = float(self.min_share_edit.text())
        except ValueError:
            QMessageBox.warning(self, "Invalid Input", "Please enter a valid number.")
            return

        sql1 = "UPDATE sacco_details SET min_share=%s WHERE name=%s"
        sql2 = "UPDATE saccos SET min_share=%s WHERE sacco_name=%s"

        payload = [
            (sql1, (new_min, self.current_sacco["name"])),
            (sql2, (new_min, self.current_sacco["name"])),
        ]

        self.worker = SaccoWorker("multi_update", payload)
        self.worker.result.connect(
            lambda a, success: self.on_update_done("Minimum Share", success)
        )
        self.worker.start()

    def update_multiplier(self):
        try:
            new_mult = float(self.multiplier_edit.text())
        except ValueError:
            QMessageBox.warning(self, "Invalid Input", "Please enter a valid number.")
            return

        sql1 = "UPDATE sacco_details SET Contr_Multiplier=%s WHERE name=%s"
        sql2 = "UPDATE saccos SET Contr_Multiplier=%s WHERE sacco_name=%s"

        payload = [
            (sql1, (new_mult, self.current_sacco["name"])),
            (sql2, (new_mult, self.current_sacco["name"])),
        ]

        self.worker = SaccoWorker("multi_update", payload)
        self.worker.result.connect(
            lambda a, success: self.on_update_done("Loan Multiplier", success)
        )
        self.worker.start()

    def select_sacco(self, sacco_name):
        self.worker = SaccoWorker("load", sacco_name)
        self.worker.result.connect(self.on_sacco_loaded)
        self.worker.start()

    def on_update_done(self, field, success, new_value=None, key=None):
        if success:
            self.status_lbl.setText(f"{field} updated successfully.")

            # Update memory model (IMPORTANT)
            if self.current_sacco and key and new_value is not None:
                self.current_sacco[key] = new_value
        else:
            QMessageBox.critical(self, "Error", f"Failed to update {field}.")

    def update_phone(self):
        new_phone = self.phone_edit.text().strip()
        if not new_phone:
            QMessageBox.warning(self, "Invalid Input", "Phone cannot be empty.")
            return

        sql = "UPDATE sacco_details SET phone=%s WHERE name=%s"
        payload = (sql, (new_phone, self.current_sacco["name"]))

        self.worker = SaccoWorker("update", payload)
        self.worker.result.connect(
            lambda a, success: self.on_update_done("Phone", success)
        )
        self.worker.start()

    def update_address(self):
        new_address = self.address_edit.text().strip()
        if not new_address:
            QMessageBox.warning(self, "Invalid Input", "Address cannot be empty.")
            return

        sql = "UPDATE sacco_details SET address=%s WHERE name=%s"
        payload = (sql, (new_address, self.current_sacco["name"]))

        self.worker = SaccoWorker("update", payload)
        self.worker.result.connect(
            lambda a, success: self.on_update_done("Address", success)
        )
        self.worker.start()

    def update_email(self):
        new_email = self.email_edit.text().strip()

        sql = "UPDATE sacco_details SET email=%s WHERE name=%s"
        payload = (sql, (new_email, self.current_sacco["name"]))

        self.worker = SaccoWorker("update", payload)
        self.worker.result.connect(
            lambda a, success: self.on_update_done("Email", success)
        )
        self.worker.start()
