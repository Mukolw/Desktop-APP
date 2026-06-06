import pymysql, os
from PyQt5.QtGui import QIcon

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget, 
    QTableWidgetItem, QComboBox, QMessageBox, QDialog, QFormLayout, QLineEdit, QDialogButtonBox, QSpinBox
)

from PyQt5.QtCore import Qt
from db_connection_b2k import get_connection, initialize_database


class NextOfKinDialog(QDialog):
    def __init__(self, member_sno, kin_id=None):
        super().__init__()
        self.member_sno = member_sno
        self.kin_id = kin_id
        self.setWindowTitle("Next of Kin")
        self.setModal(True)

        layout = QFormLayout()

        self.name_input = QLineEdit()
        self.rel_input = QLineEdit()
        self.phone_input = QLineEdit()
        self.id_input = QLineEdit()
        self.perc_input = QSpinBox()
        self.perc_input.setRange(0, 100)
        self.address_input = QLineEdit()


        layout.addRow("Name:", self.name_input)
        layout.addRow("National ID/Birth Cert:", self.id_input)
        layout.addRow("Relationship:", self.rel_input)
        layout.addRow("Phone:", self.phone_input)
        layout.addRow("Percentage:", self.perc_input)
        layout.addRow("Address:", self.address_input)

        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.save)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

        self.setLayout(layout)

        if kin_id:
            self.load_kin_data()

    def load_kin_data(self):
        # Fetch kin data from DB
        kin = [k for k in get_next_of_kin(self.member_sno) if k['Kin_ID'] == self.kin_id][0]
        self.name_input.setText(kin['Name'])
        self.id_input.setText(kin.get('ID_Number', ''))
        self.rel_input.setText(kin['Relationship'])
        self.phone_input.setText(kin['Phone'])
        self.perc_input.setValue(kin['Percentage'])
        self.address_input.setText(kin.get('Address', ''))


    def save(self):
        existing_kin = get_next_of_kin(self.member_sno)

        # Enforce max 5
        if not self.kin_id and len(existing_kin) >= 5:
            QMessageBox.warning(self, "Limit Reached", "You can only add up to 5 next of kin.")
            return

        # Validate percentage total
        total_percentage = sum(k['Percentage'] for k in existing_kin if k['Kin_ID'] != self.kin_id)
        new_percentage = self.perc_input.value()
        if total_percentage + new_percentage > 100:
            QMessageBox.warning(
                self, "Validation Error", 
                f"Total percentage cannot exceed 100%. Current total: {total_percentage}"
            )
            return

        name = self.name_input.text().strip()
        relationship = self.rel_input.text().strip()
        phone = self.phone_input.text().strip()
        id_number = self.id_input.text().strip()
        address = self.address_input.text().strip()

        if not name or not relationship:
            QMessageBox.warning(self, "Validation Error", "Name and Relationship are required.")
            return

        if self.kin_id:
            update_next_of_kin(self.kin_id, name, relationship, phone, id_number, new_percentage, address)
        else:
            save_next_of_kin(self.member_sno, name, relationship, phone, id_number, new_percentage, address)

        self.accept()


def get_all_members():
    conn = get_connection()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute("SELECT SNo, Name FROM member_contact_info")
            return cursor.fetchall()
    finally:
        conn.close()

def get_next_of_kin(member_sno):
    conn = get_connection()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            sql = """
                SELECT Kin_ID, SNo, Name, ID_Number, Relationship, Phone, Percentage, Address
                FROM next_of_kin
                WHERE SNo = %s
            """
            cursor.execute(sql, (member_sno,))
            results = cursor.fetchall()
            # print("DB returned:", results)  # debug
            return results
    finally:
        conn.close()




def save_next_of_kin(member_sno, name, relationship, phone, id_number, percentage, address=""):
    

    conn = get_connection()
    initialize_database(conn)
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO next_of_kin (SNo, Name, Relationship, Phone, ID_Number, Percentage, Address)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (member_sno, name, relationship, phone, id_number, percentage, address))
        conn.commit()
        return True
    except Exception as e:
        print("Error saving next of kin:", e)
        return False
    finally:
        conn.close()

def update_next_of_kin(kin_id, name, relationship, phone, id_number, percentage, address=""):
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                UPDATE next_of_kin 
                SET Name=%s, Relationship=%s, Phone=%s, ID_Number=%s, Percentage=%s, Address=%s
                WHERE Kin_ID=%s
            """, (name, relationship, phone, id_number, percentage, address, kin_id))
        conn.commit()
        return True
    except Exception as e:
        print("Error updating next of kin:", e)
        return False
    finally:
        conn.close()

def delete_next_of_kin(kin_id):
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM next_of_kin WHERE Kin_ID = %s", (kin_id,))
        conn.commit()
        return True
    except Exception as e:
        print("Error deleting next of kin:", e)
        return False
    finally:
        conn.close()
