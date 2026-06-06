import pymysql, re, os, sys, pandas as pd, traceback
from PyQt5.QtCore import QDate, Qt, QRegExp, QTimer, pyqtSignal, QThread
from PyQt5.QtWidgets import (QLineEdit,QFileDialog,QApplication,QMdiSubWindow, 
                             QComboBox, QDialog, QWidget, QHeaderView, QTableWidget,
                            QTableWidgetItem, QGridLayout, QVBoxLayout, QGroupBox,
                           QHBoxLayout, QFormLayout,QDateEdit,QLabel,QMessageBox,
                           QPushButton,QDialog,QHeaderView)
from PyQt5.QtGui import QRegExpValidator, QDoubleValidator,QIcon
from db_connection_b2k import get_connection ,get_current_database,get_master_connection
from datetime import date

from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

from .users import CompaniesWindow  # adjust import path as needed
from typing import List, Dict, Tuple, Union, Optional

COMPANY_CACHE = None

def resource_path(relative_path):
    """Get absolute path to resource (works in dev and PyInstaller exe)"""
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")
        
    return os.path.join(base_path, relative_path) 
class CompanyWorker(QThread):
    finished = pyqtSignal(list)

    def run(self):
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT comp_name, comp_code FROM companies")
                rows = cursor.fetchall()
                self.finished.emit(rows)
        finally:
            conn.close()
class MembersTableWorker(QThread):
    finished = pyqtSignal(list)

    def run(self):
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT sno, name, national_id, phone, email,
                           company_name, status
                    FROM memberinfo
                """)
                rows = cursor.fetchall()
                self.finished.emit(rows)
        finally:
            conn.close()


class MemberSearchWorker(QThread):
    finished = pyqtSignal(list)

    def __init__(self, keyword):
        super().__init__()
        self.keyword = keyword

    def run(self):
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT sno, name, national_id, phone, email,
                           company_name, status
                    FROM memberinfo
                    WHERE sno LIKE %s OR name LIKE %s OR national_id LIKE %s
                """, (f"%{self.keyword}%", f"%{self.keyword}%", f"%{self.keyword}%"))

                rows = cursor.fetchall()
                self.finished.emit(list(rows))
        finally:
            conn.close()


class RegisterNewMemberDialog(QDialog):
    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.edit_mode = False 
        self.setWindowTitle("Register a New Member")
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        # self.resize(700, 350)
        self.setup_ui()
        QTimer.singleShot(0, self.load_companies)

    def setup_ui(self):
        main_layout = QVBoxLayout(self)

        # Grid for the 4 sections
        grid = QGridLayout()

        # --- Member details ---
        member_box = QGroupBox("Member Details")
        member_form = QFormLayout()

        
        self.name_input = QLineEdit()
        self.name_input.setValidator(QRegExpValidator(QRegExp("^[A-Za-z ]+$")))  # Only letters & spaces

        self.national_id_input = QLineEdit()
        self.national_id_input.setValidator(QRegExpValidator(QRegExp("^[0-9]{8}$")))  # Up to 12 digits

        self.phone_input = QLineEdit()
        self.phone_input.setValidator(QRegExpValidator(QRegExp("^[0-9]{10}$")))  # Exactly 10 digits

        self.email_input = QLineEdit()
        self.email_input.setValidator(QRegExpValidator(
            QRegExp(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")))  # Basic email regex
        member_form.addRow("Name:", self.name_input)
        member_form.addRow("National ID:", self.national_id_input)
        member_form.addRow("Phone:", self.phone_input)
        member_form.addRow("Email:", self.email_input)
        member_box.setLayout(member_form)

        # --- Account details ---
        account_box = QGroupBox("Account Details")
        account_form = QFormLayout()

        # Membership dropdown
        self.membership_combo = QComboBox()
        self.membership_combo.addItems(["Member", "Non_Member", "Closed"])
        self.membership_combo.currentTextChanged.connect(self.on_membership_change)
        


        # Payroll
        self.payroll_input = QLineEdit()
        self.payroll_input.setValidator(QRegExpValidator(QRegExp("^[0-9]{1,5}$"))) #Upto 5 digits

        # Date (default today)
        self.account_date = QDateEdit()
        self.account_date.setDate(QDate.currentDate())
        self.account_date.setCalendarPopup(True)
        self.account_date.dateChanged.connect(self.update_maturity_date)

        # Monthly Contribution
        self.monthly_contrib_input = QLineEdit()
        self.monthly_contrib_input.setValidator(QDoubleValidator(0.0, 1000000.0, 2))  # Amount up to 1,000,000.00
        self.monthly_contrib_input.setPlaceholderText("Enter Amount")

        # Account Maturity Date (auto-calculated: 6 months from Date)
        self.maturity_date = QDateEdit()
        self.maturity_date.setReadOnly(True)
        self.maturity_date.setDate(QDate.currentDate().addMonths(6))
        self.maturity_date.setCalendarPopup(True)

        # Status dropdown
        self.status_combo = QComboBox()
        self.status_combo.addItems(["New Member","Active", "Dormant", "Closed"])
        self.status_combo.currentTextChanged.connect(self.on_status_change)


        # Account Type (if you still want it)
        self.account_type_combo = QComboBox()
        

        # Add to form
        account_form.addRow("Payroll No:", self.payroll_input)
        account_form.addRow("Date:", self.account_date)
        account_form.addRow("Monthly Contribution:", self.monthly_contrib_input)
        account_form.addRow("Account Maturity Date:", self.maturity_date)
        account_form.addRow("Status:", self.status_combo)
        account_form.addRow("Membership:", self.membership_combo)
        

        account_box.setLayout(account_form)


        # --- Company details ---
        company_box = QGroupBox("Company Details")
        company_form = QFormLayout()
        self.company_name_combo = QComboBox()
        self.company_name_combo.addItem("Loading companies...")
        self.company_name_combo.setEnabled(False)
        

        

        # Company code input (read-only)
        self.company_code_input = QLineEdit()
        self.company_code_input.setReadOnly(True)

        

        # Automatically fill code when selection changes
        self.company_name_combo.currentIndexChanged.connect(self.fill_company_code_from_combo)

        # --- Add button to create a new company ---
        self.add_company_btn = QPushButton("Add Company")
        self.add_company_btn.setStyleSheet("background-color: #4682b4; color: black;")
        self.add_company_btn.clicked.connect(self.open_add_company_dialog)

        company_form.addRow("Company:", self.company_name_combo)
        company_form.addRow("Company Code:", self.company_code_input)
        company_form.addRow("", self.add_company_btn)
        company_box.setLayout(company_form)

        

        # --- Next of Kin Table ---
        self.kin_box = QGroupBox("Next of kin Details")
        kin_layout = QVBoxLayout()
        self.kin_table = QTableWidget(1, 8)  # start with 1 row, 6 columns
        self.kin_table.setHorizontalHeaderLabels(
            ["No", "Name", "RelationShip", "ID/B.Cert",'PhoneNo','Age' , "Address", "Estate(%ge)"]
        )
        self.kin_table.horizontalHeader().setStretchLastSection(True)
        self.kin_table.verticalHeader().setVisible(False)
        self.kin_table.itemChanged.connect(self.on_kin_item_changed)


        # Fill first row
        self.add_next_of_kin_row(0)

        # --- Add Row Button ---
        self.add_row_btn = QPushButton("Add Next of Kin")
        self.add_row_btn.setStyleSheet("background-color: #4682b4; color: black;")
        self.add_row_btn.clicked.connect(self.add_row)

        kin_layout.addWidget(self.kin_table)
        kin_layout.addWidget(self.add_row_btn)
        self.kin_box.setLayout(kin_layout)

        # Place the boxes in 2×2 grid
        grid.addWidget(member_box, 0, 0)
        grid.addWidget(account_box, 0, 1)
        grid.addWidget(company_box, 1, 0)
        grid.addWidget(self.kin_box, 1, 1)

        # --- Buttons ---
        btn_layout = QHBoxLayout()
        clear_btn = QPushButton("Clear")
        save_btn = QPushButton("Save")
        clear_btn.setStyleSheet("background-color: #f4a460; color: black;")
        save_btn.setStyleSheet("background-color: #00ffff; color: black;")
        clear_btn.clicked.connect(self.clear_fields)
        save_btn.clicked.connect(self.save_member)
        btn_layout.addStretch()
        btn_layout.addWidget(clear_btn)
        btn_layout.addWidget(save_btn)

        # Add everything to main layout
        main_layout.addLayout(grid)
        main_layout.addLayout(btn_layout)

    
    


    def load_companies(self, selected_company=None, force_reload=False):
        global COMPANY_CACHE

        # ✅ Use cache if available
        if COMPANY_CACHE and not force_reload:
            self.populate_companies(COMPANY_CACHE, selected_company)
            return

        # ✅ Otherwise load async
        self.company_name_combo.setEnabled(False)
        self.company_name_combo.clear()
        self.company_name_combo.addItem("Loading companies...")

        self.company_worker = CompanyWorker()
        self.company_worker.finished.connect(
            lambda rows: self.on_companies_loaded(rows, selected_company)
        )
        self.company_worker.start()

    def on_companies_loaded(self, rows, selected_company=None):
        global COMPANY_CACHE

        COMPANY_CACHE = rows  # cache companies

        self.populate_companies(rows, selected_company)

    def populate_companies(self, rows, selected_company=None):
        self.company_name_combo.setEnabled(True)
        self.company_name_combo.clear()
        # ✅ Default first item
        self.company_name_combo.addItem("Select Company", "")
        for row in rows:
            self.company_name_combo.addItem(row["comp_name"], row["comp_code"])

        if selected_company:
            index = self.company_name_combo.findText(selected_company)

            if index >= 0:
                self.company_name_combo.setCurrentIndex(index)
        else:
            # show default item
            self.company_name_combo.setCurrentIndex(0)

    


    def fill_company_code_from_combo(self, index):
        code = self.company_name_combo.itemData(index)
        self.company_code_input.setText(code if code else "")

    def clear_fields(self):
        self.name_input.clear()
        self.national_id_input.clear()
        self.phone_input.clear()
        self.email_input.clear()
        self.payroll_input.clear()
        self.account_type_combo.setCurrentIndex(0)
        self.company_name_combo.setCurrentIndex(0)
        self.company_code_input.clear()
        self.monthly_contrib_input.clear()
        self.kin_table.setRowCount(0)  # clear kin rows
        self.add_next_of_kin_row(0)    # start with one blank row

    def add_next_of_kin_row(self, row):
        """Fill row with editable cells and auto No."""
        self.kin_table.setItem(row, 0, QTableWidgetItem(str(row + 1)))  # auto No.

        # Name
        self.kin_table.setItem(row, 1, QTableWidgetItem())

        
        rel_item = QTableWidgetItem()
        rel_item.setFlags(rel_item.flags() | Qt.ItemIsEditable)
        self.kin_table.setItem(row, 2, rel_item)

        # ID/B.Cert
        id_item = QTableWidgetItem()
        id_item.setFlags(id_item.flags() | Qt.ItemIsEditable)
        self.kin_table.setItem(row, 3, id_item)

        # Phone No (10 digits validation)
        phone_item = QTableWidgetItem()
        self.kin_table.setItem(row, 4, phone_item)

        # Age
        age_item = QTableWidgetItem()
        self.kin_table.setItem(row, 5, age_item)

        # Address
        address_item = QTableWidgetItem()
        self.kin_table.setItem(row, 6, address_item)

        # %ge
        perc_item = QTableWidgetItem()
        self.kin_table.setItem(row, 7, perc_item)


    def add_row(self):
        """Add a new row at the end."""
        row = self.kin_table.rowCount()
        self.kin_table.insertRow(row)
        self.add_next_of_kin_row(row)

    

    
    
    def save_member(self):

        posted_by = self.current_user["username"]
        # Check if company code input is empty
        company_name = self.company_name_combo.currentText()
        company_code = self.company_code_input.text().strip()

        # If user skipped company input, the combo might be on "Select Company"
        if company_name == "Select Company" or not company_name:
            reply = QMessageBox.question(
                self,
                "Skip Company Input?",
                "Company input is empty. Do you want to skip and proceed with saving?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            if reply == QMessageBox.No:
                return  # Cancel save

            # If skipping, set company_name to NULL or empty
            company_name = None

        # Before saving, verify if the company exists in the database
        if company_name:
            try:
                conn = get_connection()
                with conn.cursor() as cursor:
                    cursor.execute("SELECT 1 FROM companies WHERE comp_name = %s", (company_name,))
                    if cursor.fetchone() is None:
                        QMessageBox.warning(self, "Invalid Company",
                                            "Selected company does not exist. Please choose a valid company.")
                        return
            finally:
                conn.close()


        # Validate inputs
        if not self.name_input.hasAcceptableInput():
            QMessageBox.warning(self, "Invalid Input", "Name must contain only letters and spaces.")
            return

        if not self.phone_input.hasAcceptableInput():
            QMessageBox.warning(self, "Invalid Input", "Phone number must be exactly 10 digits.")
            return

        if not self.national_id_input.hasAcceptableInput():
            QMessageBox.warning(self, "Invalid Input", "National ID must be up to 8 digits.")
            return

        if not self.email_input.hasAcceptableInput():
            QMessageBox.warning(self, "Invalid Input", "Invalid email address.")
            return

        # Only validate estate if member is not Dormant/Closed
        if self.status_combo.currentText().strip().lower() not in ("dormant", "closed") and self.kin_table.rowCount() > 0:
            if not self.validate_estate_total():
                return

        company_name_value = self.company_name_combo.currentText().strip()

        

        status = self.status_combo.currentText().strip().lower()
        monthly_contribution = self.monthly_contrib_input.text().strip()

        # 🚨 Warn before closing account
        if status == "closed":
            reply = QMessageBox.question(
                self,
                "Confirm Account Closure",
                "Do you want to close the member account?\n\n"
                "You might want to:\n"
                "- Change status to Dormant\n"
                "- Or set Monthly Contribution to 0\n\n"
                "Are you sure you want to continue?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )

            if reply == QMessageBox.No:
                return  # ❌ Stop saving

            # Optional enforcement
            if monthly_contribution != "0":
                QMessageBox.warning(
                    self,
                    "Warning",
                    "Closed accounts should have Monthly Contribution set to 0."
                )
                return

        # If the user selected "Select Company" or the input is empty, set company_name to None
        if not company_name_value or company_name_value == "Select Company":
            company_name_value = None
                # Gather member data

        member_data = {
            "name": self.name_input.text().strip().upper(),
            "national_id": self.national_id_input.text().strip(),
            "phone": self.phone_input.text().strip(),
            "email": self.email_input.text().strip().upper(),
            "payroll": self.payroll_input.text().strip(),
            "date": self.account_date.date().toString("yyyy-MM-dd"),
            "monthly_contribution": self.monthly_contrib_input.text().strip(),
            "maturity_date": self.maturity_date.date().toString("yyyy-MM-dd"),
            "status": self.status_combo.currentText(),
            "membership": self.membership_combo.currentText(),
            #"company_name": self.company_name_combo.currentText().strip(),
            "company_name": company_name_value,
            "company_code": self.company_code_input.text().strip(),
        }

        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                # --- Handle Member Save/Update ---
                if self.edit_mode:
                    sql = """
                        UPDATE memberinfo
                        SET name=%(name)s,
                            phone=%(phone)s,
                            email=%(email)s,
                            payroll=%(payroll)s,
                            account_date=%(date)s,
                            monthly_contribution=%(monthly_contribution)s,
                            maturity_date=%(maturity_date)s,
                            status=%(status)s,
                            membership=%(membership)s,
                            company_name=%(company_name)s,
                            company_code=%(company_code)s,
                            updated_by=%(updated_by)s
                        WHERE sno=%(sno)s
                    """
                    member_data["sno"] = self.current_sno
                    member_data["updated_by"] = posted_by
                    
                    cursor.execute(sql, member_data)
                    sno = self.current_sno

                    # --- Delete existing kin before re-inserting ---
                    cursor.execute("DELETE FROM next_of_kin WHERE sno = %s", (sno,))
                else:
                    # Generate and insert new member
                    new_sno = generate_new_member_sno()
                    member_data["sno"] = new_sno
                    member_data["created_by"] = posted_by
                    sql = """
                        INSERT INTO memberinfo
                        (sno, name, national_id, phone, email, payroll, account_date,
                        monthly_contribution, maturity_date, status, membership,
                        company_name, company_code, created_by)
                        VALUES (%(sno)s, %(name)s, %(national_id)s, %(phone)s, %(email)s,
                                %(payroll)s, %(date)s, %(monthly_contribution)s, %(maturity_date)s,
                                %(status)s, %(membership)s, %(company_name)s, %(company_code)s, %(created_by)s)
                    """
                    cursor.execute(sql, member_data)
                    sno = new_sno

                # --- Handle Next of Kin Save ---
                row_count = self.kin_table.rowCount()
                for row in range(row_count):
                    kin_name = self.kin_table.item(row, 1).text().strip() if self.kin_table.item(row, 1) else ""
                    if not kin_name:
                        continue  # skip empty rows

                    kin_data = {
                        "sno": sno,
                        "kin_name": kin_name,
                        "relationship": self.kin_table.item(row, 2).text().strip() if self.kin_table.item(row, 2) else "",
                        "id_cert": self.kin_table.item(row, 3).text().strip() if self.kin_table.item(row, 3) else "",
                        "phone": self.kin_table.item(row, 4).text().strip() if self.kin_table.item(row, 4) else "",
                        "age": self.kin_table.item(row, 5).text().strip() if self.kin_table.item(row, 5) else "",
                        "address": self.kin_table.item(row, 6).text().strip() if self.kin_table.item(row, 6) else "",
                        "percentage": self.kin_table.item(row, 7).text().strip() if self.kin_table.item(row, 7) else "",
                    }

                    cursor.execute("""
                        INSERT INTO next_of_kin
                        (sno, kin_name, relationship, id_cert, phone, age, address, percentage)
                        VALUES (%(sno)s, %(kin_name)s, %(relationship)s, %(id_cert)s,
                                %(phone)s, %(age)s, %(address)s, %(percentage)s)
                    """, kin_data)

            conn.commit()
            QMessageBox.information(self, "Success", "Member Details saved successfully!")
            self.clear_fields()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not save member: {e}")
        finally:
            conn.close()

    
    def update_maturity_date(self):
        base_date = self.account_date.date()
        maturity = base_date.addMonths(6)
        self.maturity_date.setDate(maturity)

    def on_membership_change(self, text):
        text = text.lower()
        if text == "non_member":
            self.monthly_contrib_input.setText("0")
            self.status_combo.setCurrentText("Dormant")
            self.maturity_date.setDate(QDate())  # clear maturity date
            self.maturity_date.setEnabled(False)

            # 🔒 hide/disable Next-of-Kin section
            self.kin_box.setDisabled(True)
            self.kin_box.hide()
        else:
            self.maturity_date.setEnabled(True)
            self.kin_box.setDisabled(False)
            self.kin_box.show()

    
    def open_add_company_dialog(self):
        """
        Open CompaniesWindow inside the application's MDI area when available.
        Fallback: open as a non-modal top-level window parented to the application main window
        (not the current modal Register dialog) so it isn't blocked.

        Keeps a reference on the main window to avoid GC and to prevent duplicate windows.
        """
        # 1) Try to locate the main application window and its mdi_area
        main_window = None
        mdi_area = None

        # Prefer the widget exposing `mdi_area`
        for w in QApplication.topLevelWidgets():
            if hasattr(w, "mdi_area"):
                main_window = w
                mdi_area = getattr(w, "mdi_area")
                break

        # If not found, try to pick a reasonable top-level window (not self)
        if not main_window:
            for w in QApplication.topLevelWidgets():
                if w is self:
                    continue
                if w.isVisible():
                    main_window = w
                    break

        # 2) If we have an MDI area, embed CompaniesWindow as a QMdiSubWindow
        if mdi_area:
            existing = getattr(main_window, "company_subwindow", None)
            if existing and isinstance(existing, QMdiSubWindow):
                try:
                    existing.show()
                    mdi_area.setActiveSubWindow(existing)
                    widget = existing.widget()
                    if widget:
                        widget.raise_()
                        widget.activateWindow()
                except Exception:
                    pass
                return

            win = CompaniesWindow(main_window)
            sub = QMdiSubWindow()
            sub.setWidget(win)
            sub.setWindowTitle("Manage Companies")
            sub.setFixedSize(680, 400)
            # Ensure deletion when closed
            sub.setAttribute(Qt.WA_DeleteOnClose, True)

            # keep reference on main window so it isn't GC'd and to avoid duplicates
            main_window.company_subwindow = sub

            def _clear_ref(*_):
                try:
                    main_window.company_subwindow = None
                except Exception:
                    pass
            sub.destroyed.connect(_clear_ref)

            try:
                #win.save_btn.clicked.connect(lambda: self.refresh_company_combo())
                win.save_btn.clicked.connect(self.load_companies)
            except Exception:
                pass

            mdi_area.addSubWindow(sub)
            sub.show()
            try:
                mdi_area.setActiveSubWindow(sub)
                win.raise_()
                win.activateWindow()
            except Exception:
                pass
            return

        # 3) Fallback: no MDI area — open as a non-modal top-level window
        # Prefer parent = main_window (if that isn't the current dialog)
        parent_for_win = main_window if (main_window is not None and main_window is not self) else None

        # Reuse existing top-level company window if one exists on main_window
        if parent_for_win:
            existing_win = getattr(parent_for_win, "company_window", None)
            if existing_win and isinstance(existing_win, CompaniesWindow):
                try:
                    existing_win.show()
                    existing_win.raise_()
                    existing_win.activateWindow()
                except Exception:
                    pass
                return

        win = CompaniesWindow(parent_for_win)
        # Make it a real top-level managed window
        try:
            win.setWindowFlags(win.windowFlags() | Qt.Window)
        except Exception:
            pass
        win.setWindowModality(Qt.NonModal)
        win.setAttribute(Qt.WA_DeleteOnClose, True)

        try:
            win.save_btn.clicked.connect(lambda: self.refresh_company_combo())
        except Exception:
            pass

        # keep reference on main window if available so Python won't GC the widget
        if parent_for_win:
            parent_for_win.company_window = win
            def _clear_top_ref(*_):
                try:
                    parent_for_win.company_window = None
                except Exception:
                    pass
            win.destroyed.connect(_clear_top_ref)

        win.show()
        try:
            win.raise_()
            win.activateWindow()
        except Exception:
            pass

    
    def refresh_company_combo(self):
        """Reload company names from the database into the combo box."""
        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                cursor.execute("SELECT comp_name FROM companies ORDER BY comp_name ASC")
                companies = [row['comp_name'] for row in cursor.fetchall()]
        finally:
            conn.close()

        self.company_name_combo.clear()
        self.company_name_combo.addItem("Select Company")
        self.company_name_combo.addItems(companies)
   
              
    def on_status_change(self, text):
        """Automatically synchronize membership, maturity date, and kin visibility based on status."""
        text = text.strip().lower()

        if text == "dormant":
            # Dormant → make Non_Member and disable maturity date
            self.membership_combo.setCurrentText("Non_Member")
            self.maturity_date.setDate(QDate())  # clear maturity
            self.maturity_date.setEnabled(False)
            self.kin_box.setDisabled(True)
            self.kin_box.hide()

            # ✅ Ensure the status_combo still reflects Dormant
            self.status_combo.blockSignals(True)
            self.status_combo.setCurrentText("Dormant")
            self.status_combo.blockSignals(False)

        elif text == "closed":
            # Closed → make Non_Member and disable maturity date
            self.membership_combo.setCurrentText("Closed")
            self.maturity_date.setDate(QDate())  # clear maturity
            self.maturity_date.setEnabled(False)
            self.kin_box.setDisabled(True)
            self.kin_box.hide()

            # ✅ Ensure the status_combo still reflects Closed
            self.status_combo.blockSignals(True)
            self.status_combo.setCurrentText("Closed")
            self.status_combo.blockSignals(False)

        elif text == "active":
            # Active → restore Member and set maturity date to today
            if self.membership_combo.currentText() == "Non_Member":
                self.membership_combo.setCurrentText("Member")
            self.maturity_date.setEnabled(True)
            self.maturity_date.setDate(QDate.currentDate())
            self.kin_box.setDisabled(False)
            self.kin_box.show()

        elif text == "new member":
            # ✅ New Member → restore Member and call update_maturity_date()
            if self.membership_combo.currentText() == "Non_Member":
                self.membership_combo.setCurrentText("Member")
            self.maturity_date.setEnabled(True)
            self.update_maturity_date()  # 6 months from account_date
            self.kin_box.setDisabled(False)
            self.kin_box.show()



    def validate_estate_total(self):
        """Check that the total percentage in 'Estate(%ge)' column equals 100."""
        total = 0.0
        has_next_of_kin = False
        for row in range(self.kin_table.rowCount()):
            name_item = self.kin_table.item(row, 1)  # column 1 = 'Name'
            estate_item = self.kin_table.item(row, 7)  # column 7 = 'Estate(%ge)'

            if name_item and name_item.text().strip():
                has_next_of_kin = True
                if estate_item and estate_item.text().strip():
                    try:
                        total += float(estate_item.text().strip())
                    except ValueError:
                        QMessageBox.warning(self, "Invalid Input",
                                            f"Estate % at row {row + 1} is not a number.")
                        return False
        if has_next_of_kin:
            if abs(total - 100.0) > 0.001:  # allow tiny floating error margin
                QMessageBox.warning(self, "Invalid Total",
                                    f"The total Estate(%ge) must equal 100 (currently {total:.2f}).")
                return False
        return True

    def on_kin_item_changed(self, item):
        if item.column() == 7:  # 'Estate(%ge)' column
            total = 0.0
            for row in range(self.kin_table.rowCount()):
                cell = self.kin_table.item(row, 7)
                if cell and cell.text().strip():
                    try:
                        total += float(cell.text())
                    except ValueError:
                        pass
            # Show the running total in window title or disable Save if not 100
            # self.setWindowTitle(f"Register a New Member — Estate Total: {total:.2f}%")


class ViewMembersDialog(QWidget):
    def __init__(self, parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.setWindowTitle("View Registered Members")
        self.resize(900, 600)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.setup_ui()
        QTimer.singleShot(0, self.load_members_async)

    def setup_ui(self):
        layout = QVBoxLayout(self)

        # --- Search bar ---
        search_layout = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by name, SNo, or National ID")
        search_btn = QPushButton("Search")
        search_btn.clicked.connect(self.search_members)
        refresh_btn = QPushButton("🔄 Refresh")

        refresh_btn.setStyleSheet("background-color: #f59ea0; color: black;")
        refresh_btn.clicked.connect(self.load_members)
        search_layout.addWidget(self.search_input)
        search_layout.addWidget(search_btn)
        search_layout.addWidget(refresh_btn)

        # --- Members table ---
        self.table = QTableWidget()
        self.table.setColumnCount(8)
        self.table.setHorizontalHeaderLabels([
            "SNo", "Name", "National ID", "Phone", "Email",
            "Company", "Status" , "Action"
        ])

        header = self.table.horizontalHeader()
        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
            """)
        # self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)

        layout.addLayout(search_layout)
        layout.addWidget(self.table)

    def load_members_async(self):
        self.table.setRowCount(0)
        self.table.setEnabled(False)

        self.worker = MembersTableWorker()
        self.worker.finished.connect(self.populate_table)
        self.worker.start()

    def populate_table(self, rows):
        self.table.setRowCount(len(rows))

        for i, row in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(row["sno"]))
            self.table.setItem(i, 1, QTableWidgetItem(row["name"]))
            self.table.setItem(i, 2, QTableWidgetItem(row["national_id"]))
            self.table.setItem(i, 3, QTableWidgetItem(row["phone"]))
            self.table.setItem(i, 4, QTableWidgetItem(row["email"]))
            self.table.setItem(i, 5, QTableWidgetItem(row["company_name"]))
            self.table.setItem(i, 6, QTableWidgetItem(row["status"]))

            edit_btn = QPushButton("📝")
            edit_btn.clicked.connect(lambda _, sno=row["sno"]: self.edit_member(sno))
            self.table.setCellWidget(i, 7, edit_btn)

        self.table.setEnabled(True)

    def load_members(self):
        """Load all members from DB into the table"""
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT sno, name, national_id, phone, email, company_name, status FROM memberinfo")
                rows = cursor.fetchall()

            self.table.setRowCount(len(rows))
            for i, row in enumerate(rows):
                self.table.setItem(i, 0, QTableWidgetItem(row["sno"]))
                self.table.setItem(i, 1, QTableWidgetItem(row["name"]))
                self.table.setItem(i, 2, QTableWidgetItem(row["national_id"]))
                self.table.setItem(i, 3, QTableWidgetItem(row["phone"]))
                self.table.setItem(i, 4, QTableWidgetItem(row["email"]))
                self.table.setItem(i, 5, QTableWidgetItem(row["company_name"]))
                self.table.setItem(i, 6, QTableWidgetItem(row["status"]))
        
                # --- Action column: Edit button ---
                edit_btn = QPushButton("📝")
                # Use lambda with default argument to capture current sno
                edit_btn.clicked.connect(lambda _, sno=row["sno"]: self.edit_member(sno))
                self.table.setCellWidget(i, 7, edit_btn)
        
        finally:
            conn.close()

    def search_members(self):
        keyword = self.search_input.text().strip()

        self.worker = MemberSearchWorker(keyword)
        self.worker.finished.connect(self.populate_table)
        self.worker.start()

    

    def edit_member(self, sno):
        """Open the dialog for editing an existing member"""
        member = get_member_by_sno(sno)
        if not member:
            QMessageBox.warning(self, "Error", "Member not found!")
            return

        dialog = RegisterNewMemberDialog(self, current_user=self.current_user)
        dialog.edit_mode = True
        dialog.current_sno = sno  # Store sno for update

        # --- Load member details ---
        dialog.name_input.setText(member["name"])
        dialog.national_id_input.setText(str(member["national_id"]))
        #dialog.national_id_input.setReadOnly(True)   # 🔒 prevent editing
        dialog.national_id_input.setStyleSheet("background-color: #eee;")  # optional grey background
        dialog.phone_input.setText(str(member["phone"]))
        dialog.email_input.setText(member["email"])
        dialog.payroll_input.setText(str(member["payroll"]))
        dialog.account_type_combo.setCurrentText(member["account_type"])

        # ✅ Always fetch membership and status from DB
        dialog.membership_combo.setCurrentText(member.get("membership", "Member"))
        dialog.status_combo.setCurrentText(member.get("status", "New Member"))

        # Handle kin box visibility based on membership/status
        if dialog.status_combo.currentText().strip().lower() == ("dormant","closed"):
            dialog.kin_box.hide()
            dialog.kin_box.setDisabled(True)
        else:
            dialog.kin_box.show()
            dialog.kin_box.setDisabled(False)

        dialog.load_companies(member["company_name"], force_reload=True)
        dialog.company_code_input.setText(member["company_code"])
        dialog.monthly_contrib_input.setText(str(member["monthly_contribution"]))

        # --- Handle account_date and maturity_date ---
        if isinstance(member["account_date"], date):
            dialog.account_date.setDate(QDate(member["account_date"].year,
                                            member["account_date"].month,
                                            member["account_date"].day))
        else:
            dialog.account_date.setDate(QDate.fromString(str(member["account_date"]), "yyyy-MM-dd"))

        if isinstance(member["maturity_date"], date):
            dialog.maturity_date.setDate(QDate(member["maturity_date"].year,
                                            member["maturity_date"].month,
                                            member["maturity_date"].day))
        else:
            dialog.maturity_date.setDate(QDate.fromString(str(member["maturity_date"]), "yyyy-MM-dd"))

        

        # --- Load Next of Kin ---
        kin_list = get_next_of_kin_by_member(sno)
        dialog.kin_table.setRowCount(0)  # clear old rows
        for idx, kin in enumerate(kin_list):
            dialog.kin_table.insertRow(idx)
            dialog.kin_table.setItem(idx, 0, QTableWidgetItem(str(idx + 1)))
            dialog.kin_table.setItem(idx, 1, QTableWidgetItem(kin["kin_name"]))
           
            dialog.kin_table.setItem(idx, 2, QTableWidgetItem(kin["relationship"] or ""))
            

            dialog.kin_table.setItem(idx, 3, QTableWidgetItem(str(kin["id_cert"])))
            dialog.kin_table.setItem(idx, 4, QTableWidgetItem(str(kin["phone"])))
            dialog.kin_table.setItem(idx, 5, QTableWidgetItem(str(kin["age"])))
            dialog.kin_table.setItem(idx, 6, QTableWidgetItem(kin["address"]))
            dialog.kin_table.setItem(idx, 7, QTableWidgetItem(str(kin["percentage"])))

        # --- Open dialog ---
        if dialog.exec_() == QDialog.Accepted:
            dialog.save_member()
            self.load_members()


  
def _fetchall_dict(cursor) -> List[Dict]:
    rows = cursor.fetchall()
    if not rows:
        return []
    # rows are typically dict-like already with your cursor setup
    if isinstance(rows[0], dict):
        return rows
    # convert tuple rows -> dicts using column names if available
    cols = [c[0] for c in cursor.description] if getattr(cursor, "description", None) else None
    if cols:
        return [dict(zip(cols, r)) for r in rows]
    # fallback: list of tuples
    return [{"cols": r} for r in rows]


def get_members(as_tuples: bool = False) -> Union[List[Dict], List[Tuple]]:
    """Return all members. Default: list of dicts [{'sno':..., 'name':...}, ...].
    If as_tuples=True returns list of (sno, name) tuples.
    """
    conn = get_connection()
    try:
        with conn.cursor() as c:
            c.execute("""SELECT sno, name 
            FROM memberinfo 
            WHERE LOWER(status) NOT IN ('closed', 'dormant')
            ORDER BY name""")
            rows = c.fetchall()
            if not rows:
                return [] if not as_tuples else []
            # dict-cursor
            if isinstance(rows[0], dict):
                if as_tuples:
                    return [(r["sno"], r["name"]) for r in rows]
                return [{"sno": r["sno"], "name": r["name"]} for r in rows]
            # tuple-cursor
            if as_tuples:
                return [(r[0], r[1]) for r in rows]
            return [{"sno": r[0], "name": r[1]} for r in rows]
    finally:
        try:
            conn.close()
        except Exception:
            pass


def get_all_member_list() -> List[Dict]:
    """Compatibility wrapper used by UI code that expects c.fetchall() style."""
    return get_members(as_tuples=False)


def get_member_by_sno(sno: str) -> Optional[Dict]:
    """Return single member record as dict or None if not found."""
    conn = get_connection()
    try:
        with conn.cursor() as c:
            c.execute("""
                SELECT sno, name, national_id, phone, email, payroll, account_type,
                       account_date, monthly_contribution, maturity_date, status,
                       company_name, company_code
                FROM memberinfo
                WHERE sno = %s AND LOWER(status) != 'closed'
            """, (sno,))
            row = c.fetchone()
            if not row:
                return None
            if isinstance(row, dict):
                return row
            # tuple -> map using description
            cols = [col[0] for col in c.description] if c.description else None
            if cols:
                return dict(zip(cols, row))
            # fallback
            return {"sno": row[0], "name": row[1]}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def get_next_of_kin_by_member(sno: str) -> List[Dict]:
    """Return list of next-of-kin dicts for a member."""
    conn = get_connection()
    try:
        with conn.cursor() as c:
            c.execute("""
                SELECT kin_id, kin_name, relationship, id_cert, phone, age, address, percentage
                FROM next_of_kin
                WHERE sno = %s
                ORDER BY kin_id
            """, (sno,))
            rows = c.fetchall()
            if not rows:
                return []
            if isinstance(rows[0], dict):
                return rows
            cols = [col[0] for col in c.description] if c.description else None
            if cols:
                return [dict(zip(cols, r)) for r in rows]
            return []
    finally:
        try:
            conn.close()
        except Exception:
            pass


def get_member_status_and_shares(sno: str) -> Dict:
    """
    Return {"status": status, "shares": float}.
    Shares computed by summing contributions where description='Share Capital'.
    """
    conn = get_connection()
    try:
        with conn.cursor() as c:
            c.execute("SELECT status FROM memberinfo WHERE sno=%s", (sno,))
            row = c.fetchone()
            status = row["status"] if row and isinstance(row, dict) else (row[0] if row else None)

            c.execute("""
                SELECT COALESCE(SUM(amount), 0) AS shares
                FROM contributions
                WHERE sno=%s AND description='Share Capital'
            """, (sno,))
            srow = c.fetchone()
            shares = srow["shares"] if srow and isinstance(srow, dict) else (srow[0] if srow else 0.0)

            return {"status": status, "shares": float(shares)}
    finally:
        try:
            conn.close()
        except Exception:
            pass




def generate_new_member_sno() -> str:
    current_db = get_current_database()

    # 1️⃣ Get prefix
    master_conn = get_master_connection()
    try:
        with master_conn.cursor() as cursor:
            cursor.execute(
                "SELECT prefix FROM saccos WHERE database_name = %s",
                (current_db,)
            )
            row = cursor.fetchone()
            if not row:
                raise Exception(f"Prefix not found for SACCO '{current_db}'")
            prefix = row["prefix"].strip().upper()
    finally:
        master_conn.close()

    # 2️⃣ Get highest numeric part (FIXED)
    conn = get_connection()
    try:
        with conn.cursor() as c:
            c.execute("""
                SELECT MAX(CAST(SUBSTRING(sno, %s) AS UNSIGNED)) AS max_no
                FROM memberinfo
                WHERE sno LIKE %s
            """, (len(prefix) + 1, f"{prefix}%"))

            row = c.fetchone()
            last_number = row["max_no"] if row["max_no"] else 0
    finally:
        conn.close()

    # 3️⃣ Generate next
    new_number = last_number + 1

    return f"{prefix}{new_number:03d}"

def to_decimal(value):
    if pd.isna(value) or str(value).strip() == "":
        raise ValueError("Monthly contribution cannot be empty")

    try:
        # remove commas from Excel numbers like 1,000
        cleaned = str(value).replace(",", "").strip()
        return Decimal(cleaned).quantize(Decimal("0.01"), ROUND_HALF_UP)

    except InvalidOperation:
        raise ValueError(f"Invalid monthly contribution value: {value}")
    
class ImportMembersDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import Members (Preview + Validation)")
        self.resize(1000, 550)

        self.file_path = None
        self.df = None

        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)

        top_layout = QHBoxLayout()

        self.choose_btn = QPushButton("Choose Excel File")
        self.choose_btn.clicked.connect(self.choose_file)

        self.export_btn = QPushButton("Export Template")
        self.export_btn.clicked.connect(self.export_template)

        self.import_btn = QPushButton("Save To Database")
        self.import_btn.setStyleSheet("background-color: green; color: white;")
        self.import_btn.clicked.connect(self.import_members)
        self.import_btn.setEnabled(False)

        top_layout.addWidget(self.choose_btn)
        top_layout.addWidget(self.export_btn)
        top_layout.addWidget(self.import_btn)

        self.info_label = QLabel("No file selected")

        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        layout.addLayout(top_layout)
        layout.addWidget(self.info_label)
        layout.addWidget(self.table)

    # ----------------------------------
    # EXPORT TEMPLATE
    # ----------------------------------
    def export_template(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Template",
            "member_import_template.xlsx",
            "Excel Files (*.xlsx)"
        )

        if not path:
            return

        template_data = {
            "sno": [],
            "name": [],
            "national_id": [],
            "phone": [],
            "email": [],
            "payroll": [],
            "company_name": [],
            "company_code": [],
            "account_date": [],
            "monthly_contribution": [],
            "status": [],
            "membership": []
        }

        df = pd.DataFrame(template_data)
        df.to_excel(path, index=False)

        QMessageBox.information(self, "Template Saved", "Template exported successfully!")

    # ----------------------------------
    # FILE SELECTION
    # ----------------------------------
    def choose_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Excel File",
            "",
            "Excel Files (*.xlsx *.xls)"
        )

        if file_path:
            self.file_path = file_path
            self.load_preview()

    # ----------------------------------
    # PREVIEW
    # ----------------------------------
    def load_preview(self):
        try:
            self.df = pd.read_excel(self.file_path)

            if self.df.empty:
                QMessageBox.warning(self, "Empty File", "The selected file has no data.")
                return

            self.table.setRowCount(len(self.df))
            self.table.setColumnCount(len(self.df.columns))
            self.table.setHorizontalHeaderLabels(self.df.columns)

            for row in range(len(self.df)):
                for col in range(len(self.df.columns)):
                    value = str(self.df.iat[row, col])
                    self.table.setItem(row, col, QTableWidgetItem(value))

            self.info_label.setText(
                f"Previewing: {self.file_path} | Rows: {len(self.df)}"
            )

            self.import_btn.setEnabled(True)

        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

    # ----------------------------------
    # IMPORT WITH VALIDATION
    # ----------------------------------
    def import_members(self):
        """
        Import members from self.df (Excel previewed),
        auto-generate unique SNo, detect duplicates,
        and calculate maturity date.
        """
        

        # ---------------------------
        # 0️⃣ REQUIRED COLUMNS CHECK
        # ---------------------------
        required_columns = [
            "name", "national_id", "phone", "email",
            "payroll", "account_date",
            "monthly_contribution", "status", "membership"
        ]

        for col in required_columns:
            if col not in self.df.columns:
                QMessageBox.warning(self, "Missing Column", f"Column '{col}' is required.")
                return
        self.df = self.df.where(pd.notna(self.df), None)
        # ---------------------------
        # 1️⃣ DUPLICATES IN FILE
        # ---------------------------
        duplicates_in_file = self.df[self.df.duplicated("national_id", keep=False)]
        if not duplicates_in_file.empty:
            QMessageBox.warning(
                self,
                "Duplicate in File",
                f"Duplicate National ID(s) found in Excel file:\n{duplicates_in_file['national_id'].tolist()}"
            )
            return

        # ---------------------------
        # 2️⃣ DUPLICATES IN DATABASE
        # ---------------------------
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                national_ids = tuple(self.df["national_id"].astype(str).tolist())
                if national_ids:
                    format_strings = ",".join(["%s"] * len(national_ids))
                    query = f"SELECT national_id FROM memberinfo WHERE national_id IN ({format_strings})"
                    cursor.execute(query, national_ids)
                    existing = cursor.fetchall()

                    if existing:
                        existing_ids = [row["national_id"] for row in existing]
                        QMessageBox.warning(
                            self,
                            "Duplicate in Database",
                            f"The following National IDs already exist:\n{existing_ids}"
                        )
                        return
        finally:
            conn.close()

        # ---------------------------
        # 3️⃣ CONFIRM IMPORT
        # ---------------------------
        reply = QMessageBox.question(
            self,
            "Confirm Import",
            f"Import {len(self.df)} members?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if reply == QMessageBox.No:
            return

        # ---------------------------
        # 4️⃣ GET PREFIX FROM MASTER
        # ---------------------------
        current_db = get_current_database()
        master_conn = get_master_connection()
        try:
            with master_conn.cursor() as cursor:
                cursor.execute("SELECT prefix FROM saccos WHERE database_name = %s", (current_db,))
                row = cursor.fetchone()
                if not row:
                    raise Exception(f"No prefix found for SACCO '{current_db}'")
                prefix = row["prefix"].strip().upper()
        finally:
            master_conn.close()

        # ---------------------------
        # 5️⃣ INSERT MEMBERS WITH UNIQUE SNo
        # ---------------------------
        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                # Get last SNo from the current SACCO
                cursor.execute(
                    "SELECT SNo FROM memberinfo WHERE SNo LIKE %s ORDER BY SNo DESC LIMIT 1",
                    (f"{prefix}%",)
                )
                last = cursor.fetchone()
                last_number = int(last["SNo"].rsplit("-", 1)[1]) if last else 0

                for i, row in self.df.iterrows():
                    # last_number += 1
                    # sno = f"{prefix}{last_number:03d}"
                    # Use existing SNo if provided
                    if "sno" in self.df.columns and pd.notna(row["sno"]) and str(row["sno"]).strip():
                        sno = str(row["sno"]).strip().upper()
                    else:
                        last_number += 1
                        sno = f"{prefix}{last_number:03d}"

                    account_date = pd.to_datetime(row["account_date"])
                    maturity_date = account_date + pd.DateOffset(months=6)  # Auto maturity
                    
                    try:
                        monthly_contribution = to_decimal(row["monthly_contribution"])
                    except ValueError as e:
                        raise Exception(f"Row {i+2}: {e}")

                    cursor.execute(
                        "SELECT sno FROM memberinfo WHERE sno = %s",
                        (sno,)
                    )
                    if cursor.fetchone():
                        raise Exception(f"SNo {sno} already exists in database.")
                    

                    name = str(row["name"]).strip().upper() if row["name"] else None
                    national_id = str(row["national_id"]).strip() if row["national_id"] else None
                    phone = str(row["phone"]).strip() if row["phone"] else None
                    email = str(row["email"]).strip().upper() if row["email"] else None
                    payroll = str(row["payroll"]).strip() if row["payroll"] else None
                    company_name = str(row["company_name"]).strip().upper() if row.get("company_name") else None
                    company_code = str(row["company_code"]).strip().upper() if row.get("company_code") else None
                    status = row["status"] if row["status"] else None
                    membership = row["membership"] if row["membership"] else None
                    

                    cursor.execute("""
                        INSERT INTO memberinfo
                        (sno, name, national_id, phone, email,
                         payroll, company_name, company_code, account_date, monthly_contribution,
                         maturity_date, status, membership)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        sno,     name, national_id, phone, email,
                        payroll, company_name, company_code, account_date.date(),
                        float(monthly_contribution), maturity_date.date(), status,membership
                    ))

            conn.commit()
            QMessageBox.information(self, "Success", f"{len(self.df)} members imported successfully!")
            self.accept()

        except Exception as e:
            QMessageBox.critical(self, "Import Failed", str(e))
        finally:
            conn.close()


