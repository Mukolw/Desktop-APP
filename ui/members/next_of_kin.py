import os
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QMessageBox,
    QSpinBox,
)

# Import MemberService from your services module
from services.member_service import MemberService


class NextOfKinDialog(QDialog):
    def __init__(self, member_sno, kin_id=None, parent=None):
        super().__init__(parent)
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

        if self.kin_id:
            self.load_kin_data()

    def load_kin_data(self):
        """Fetch kin records via MemberService and populate fields."""
        kin_records = MemberService.get_next_of_kin(self.member_sno)
        kin = next((k for k in kin_records if k.get("Kin_ID") == self.kin_id), None)

        if not kin:
            QMessageBox.critical(self, "Error", "Next of Kin record not found.")
            self.reject()
            return

        self.name_input.setText(kin.get("Name", ""))
        self.id_input.setText(kin.get("ID_Number", ""))
        self.rel_input.setText(kin.get("Relationship", ""))
        self.phone_input.setText(kin.get("Phone", ""))
        self.perc_input.setValue(int(kin.get("Percentage") or 0))
        self.address_input.setText(kin.get("Address", ""))

    def save(self):
        """Validate inputs and persist data using MemberService."""
        existing_kin = MemberService.get_next_of_kin(self.member_sno)

        # Enforce max 5 records
        if not self.kin_id and len(existing_kin) >= 5:
            QMessageBox.warning(
                self, "Limit Reached", "You can only add up to 5 next of kin."
            )
            return

        # Validate total percentage threshold
        total_percentage = sum(
            int(k.get("Percentage") or 0)
            for k in existing_kin
            if k.get("Kin_ID") != self.kin_id
        )
        new_percentage = self.perc_input.value()

        if total_percentage + new_percentage > 100:
            QMessageBox.warning(
                self,
                "Validation Error",
                f"Total percentage cannot exceed 100%. Current existing total: {total_percentage}%",
            )
            return

        name = self.name_input.text().strip()
        relationship = self.rel_input.text().strip()
        phone = self.phone_input.text().strip()
        id_number = self.id_input.text().strip()
        address = self.address_input.text().strip()

        if not name or not relationship:
            QMessageBox.warning(
                self, "Validation Error", "Name and Relationship are required fields."
            )
            return

        # Perform save or update via Service Layer
        if self.kin_id:
            success = MemberService.update_next_of_kin(
                kin_id=self.kin_id,
                name=name,
                relationship=relationship,
                phone=phone,
                id_number=id_number,
                percentage=new_percentage,
                address=address,
            )
        else:
            success = MemberService.save_next_of_kin(
                member_sno=self.member_sno,
                name=name,
                relationship=relationship,
                phone=phone,
                id_number=id_number,
                percentage=new_percentage,
                address=address,
            )

        if success:
            self.accept()
        else:
            QMessageBox.critical(
                self, "Database Error", "Failed to save Next of Kin record. Check logs."
            )
