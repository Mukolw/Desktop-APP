DATEEDIT_CALENDAR_STYLE = """
QDateEdit {
    background-color: white; border: 1px solid #ccc; padding: 4px;
}

QCalendarWidget QWidget { alternate-background-color: #e6f2ff;}

QCalendarWidget QToolButton { background-color: #0078d7; color: white; border: none;  margin: 2px;  padding: 5px; }

QCalendarWidget QMenu { background-color: #0078d7; color: white; }

QCalendarWidget QSpinBox { background-color: #0078d7;  color: white;  border: none; }

QCalendarWidget QAbstractItemView { selection-background-color: #3399ff; selection-color: white; }
"""


def apply_styles(self):
    self.setStyleSheet("""
        QMainWindow {
            background-color: #f5f7fa; font-family: Segoe UI; font-size: 12px; }

        /* ===== ICON BAR ===== */
        QWidget#icons_widget {
            background-color: #2c3e50;  border-bottom: 1px solid #1f2d3a;  }

        /* ===== BUTTONS ===== */
        QPushButton {
            background-color: #3498db; color: white; border: none;
            padding: 6px 12px; border-radius: 8px; font-weight: bold;  }

        QPushButton:hover {
            background-color: #2980b9;}

        QPushButton:pressed {
            background-color: #1f618d; }

        /* Danger buttons */
        QPushButton#danger {
            background-color: #e74c3c;  }

        QPushButton#danger:hover {
            background-color: #c0392b; }

        /* sumarry button */
        QPushButton#sumarry {
            background-color: #4169e8;  }

        QPushButton#sumarry:hover {
            background-color: #28a745; }

        /* Detailed button */
        QPushButton#datailed {
            background-color: #d8bfd8;  }

        QPushButton#datailed:hover {
            background-color: #28a745; }

        

        /* Success buttons */
        QPushButton#success {
            background-color: #27ae60;}

        QPushButton#success:hover {
            background-color: #1e8449;  }

        /* ===== TABLE ===== */
        QTableWidget {
            background-color: white;  border: 1px solid #dcdcdc;  gridline-color: #ecf0f1; alternate-background-color: #f9fbfc;
        }

        QHeaderView::section {
            background-color: #34495e;  color: white;  padding: 6px;  border: none; font-weight: bold;  }

        /* ===== GROUP BOX ===== */
        QGroupBox {
            font-weight: bold; border: 1px solid #dcdcdc; border-radius: 8px;
            margin-top: 10px; padding: 8px; }

        QGroupBox::title {
            subcontrol-origin: margin; left: 10px; padding: 0 5px;  }

        QToolButton {
                    border: none; background-color: #ffffff; border-radius: 12px;
                }

        QToolButton#btns:hover { background-color: #e3f2fd; }

        QToolButton#btns:pressed { background-color: #bbdefb; }
        """)
