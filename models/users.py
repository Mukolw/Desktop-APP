import sys, os, hashlib, pymysql, bcrypt, datetime, traceback
from datetime import datetime
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QMessageBox, QFileDialog, QAbstractItemView,
    QVBoxLayout, QHBoxLayout, QGridLayout,QDialog,QInputDialog, QStackedWidget, 
    QLabel, QLineEdit, QComboBox, QPushButton, QTabWidget,QAbstractScrollArea,
    QTableWidget, QTableWidgetItem, QHeaderView, QFormLayout
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer

from db_connection_b2k import get_master_connection, get_connection
from PyQt5.QtGui import QColor,QIcon

from models.settings_b2k import AppearanceSettingsDialog, load_settings, apply_appearance_settings

PERMISSION_FIELDS = [
    'create_grp', 'insert_grp', 'update_grp', 'delete_grp', 'print_grp',
    'admin', 'general', 'back_up', 'shutdown', 'capture_data', 'edit_db',
    'save_member', 'save_loan', 'view_reports','open_loan', 'open_member', 'open_user', 'open_reports', 'open_manager', 'open_postings'
]


ALL_COLUMNS = [
    'user_id', 'username', 'password_hash', 'email',  'status', 'group_name', 'SNo',
    *PERMISSION_FIELDS, 'created_at', 'updated_at'
]


def resource_path(relative_path):
    """Get absolute path to resource (works in dev and PyInstaller exe)"""
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")
        
    return os.path.join(base_path, relative_path)

class UserManagementStartupWorker(QThread):
    finished = pyqtSignal(dict)

    def __init__(self, user_id):
        super().__init__()
        self.user_id = user_id

    def run(self):
        conn = get_master_connection()
        try:
            result = {}

            # 1. users
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute("""
                    SELECT u.user_id, u.username, u.status, g.group_name
                    FROM users u
                    LEFT JOIN group_s g ON u.group_id = g.group_id
                    ORDER BY g.group_name, u.username
                """)
                result["users"] = cur.fetchall()

            # 2. groups
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute("SELECT group_id, group_name, description FROM group_s ORDER BY group_name")
                result["groups"] = cur.fetchall()

            # 3. permissions
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute("SELECT perm_id, perm_name FROM permissions ORDER BY perm_id")
                result["perms"] = cur.fetchall()

            # 4. group permissions map
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute("SELECT group_id, perm_id, allowed FROM group_permissions")
                result["gp_map"] = cur.fetchall()

            self.finished.emit(result)

        finally:
            conn.close()


class UserDatabase:
    def __init__(self):
        self.conn = get_master_connection()
        self.init_schema()

    def init_schema(self):
        cur = self.conn.cursor()
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS users (
               user_id VARCHAR(50) NOT NULL,
               username VARCHAR(100),
               password_hash VARCHAR(255),
               email VARCHAR(255),
               status VARCHAR(20),
               SNo INT,
               created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
               updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
               group_id INT,
               PRIMARY KEY (user_id),
               FOREIGN KEY (group_id) REFERENCES group_s(group_id),
               UNIQUE KEY username (username)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        self.conn.commit()

    def hash_password(self, password):
        """Generate a bcrypt hash (decoded for storage)."""
        return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    

    def verify_password(self, password, hashed):
        """Check if password matches hash."""
        try:
            return bcrypt.checkpw(password.encode(), hashed.encode())
        except ValueError:
            # happens if hashed is invalid
            return False
        

    def generate_user_id(self):
        """Generate next user ID like u00001, u00002 ... based on max existing ID."""
        cur = self.conn.cursor()
        cur = self.conn.cursor(pymysql.cursors.DictCursor)  # instead of default cursor
        cur.execute("SELECT MAX(CAST(SUBSTRING(user_id,2) AS UNSIGNED)) AS last_id FROM users")
        row = cur.fetchone()
        last_id = row["last_id"]

        if not last_id:
            return "U00001"

        new_num = last_id + 1
        return f"U{new_num:05d}"


    def insert_user(self, data: dict):
        now = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    
        # Set default password and must_change_pwd
        if "password_hash" not in data:
            data["password_hash"] = self.hash_password("root")  # default password
            data["must_change_pwd"] = 1  # force change on first login
    
        data = {**data, 'created_at': now, 'updated_at': now}
        cols = [k for k in data.keys()]
        vals = [data[k] for k in cols]
        placeholders = ','.join(['%s'] * len(cols))
        sql = f"INSERT INTO users ({', '.join(cols)}) VALUES ({placeholders})"
        cur = self.conn.cursor()
        cur.execute(sql, vals)
        self.conn.commit()
        return cur.lastrowid




    def update_user(self, user_id: str, data: dict):
        data['updated_at'] = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
        set_clause = ', '.join([f"{k}=%s" for k in data.keys()])
        sql = f"UPDATE users SET {set_clause} WHERE user_id=%s"
        cur = self.conn.cursor()
        cur.execute(sql, [*data.values(), user_id])
        self.conn.commit()

    

    def fetch_all(self):
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM users ORDER BY created_at DESC")
        return cur.fetchall()

    

    def export_csv(self, path: str):
        rows = self.fetch_all()
        import csv
        with open(path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(ALL_COLUMNS)
            for r in rows:
                writer.writerow([r.get(c, '') for c in ALL_COLUMNS])

    def fetch_available_members(self, include_sno=None):
        cur = self.conn.cursor()
        if include_sno:
            sql = """
            SELECT SNo, CONCAT(SNo, ' - ', Name) AS label
            FROM memberinfo
            WHERE (SNo NOT IN (SELECT SNo FROM users WHERE SNo IS NOT NULL)
                   OR SNo = %s)
            ORDER BY Name
            """
            cur.execute(sql, (include_sno,))
        else:
            sql = """
            SELECT SNo, CONCAT(SNo, ' - ', Name) AS label
            FROM memberinfo
            WHERE SNo NOT IN (SELECT SNo FROM users WHERE SNo IS NOT NULL)
            ORDER BY Name
            """
            cur.execute(sql)
        return cur.fetchall()
    
    def fetch_groups(self):
        """Return all group names from group_s table."""
        cur = self.conn.cursor()
        cur.execute("SELECT group_name FROM group_s ORDER BY group_id")
        rows = cur.fetchall()
        return [r['group_name'] for r in rows]

    def fetch_users_min(self,  group_filter=None):
        cur = self.conn.cursor()
        if group_filter:
            cur.execute(
                "SELECT username,  status, group_name FROM users WHERE  group_name=%s ORDER BY username",
                (group_filter)
            )
        
        
        else:
            cur.execute("SELECT username,  status, group_name FROM users ORDER BY  username")
        return cur.fetchall()

    def validate_password(self, pwd):
        if len(pwd) < 8:
            return "Password must be at least 8 characters"
        if not any(c.isdigit() for c in pwd):
            return "Password must include a number"
        return None

    def add_permission(self, perm_name: str):
        conn = get_master_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO permissions (perm_name) VALUES (%s)",
                    (perm_name.strip(),)
                )
                conn.commit()
        except Exception as e:
            raise e
        finally:
            conn.close()


class UserManagementWindow(QWidget):
    def __init__(self, user, parent=None):
        super().__init__(parent)
        try:
            self.db = UserDatabase()
            self.user = user
            self.user_id = user["user_id"] 
            self.setWindowTitle("User Management")
            self.setMinimumSize(900, 600)
            self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
            self.ui_registry = {}
            self.setup_ui()
            self.setEnabled(False)
            QTimer.singleShot(0, self.load_user_worker)
            
            

        except Exception as e:
            QMessageBox.critical(None, "Startup Error", f"Failed to load User Management:\n{e}")
            raise

    def setup_ui(self):
        main_layout = QVBoxLayout(self)

        # ---------------- FORM SECTION ----------------
        form_widget = QWidget()
        grid = QGridLayout()
        grid.setSpacing(10)
        form_widget.setLayout(grid)

        input_width, input_height = 200, 28

        # Username
        grid.addWidget(QLabel("Username:"), 0, 0)
        self.username_input = QLineEdit()
        self.username_input.setFixedSize(input_width, input_height)
        grid.addWidget(self.username_input, 0, 1)

        

        # Full Name
        grid.addWidget(QLabel("Full Name:"), 1, 0)
        self.fullname_input = QLineEdit()
        self.fullname_input.setFixedSize(input_width, input_height)
        grid.addWidget(self.fullname_input, 1, 1)

        # Email
        grid.addWidget(QLabel("Email:"), 1, 2)
        self.email_input = QLineEdit()
        self.email_input.setFixedSize(input_width, input_height)
        grid.addWidget(self.email_input, 1, 3)

        

        # Group
        grid.addWidget(QLabel("Group:"), 2, 0)
        self.group_combo = QComboBox()
        self.group_combo.setFixedSize(input_width, input_height)
        grid.addWidget(self.group_combo, 2, 1)

      

        # Status
        grid.addWidget(QLabel("Status:"), 2, 2)
        self.status_combo = QComboBox()
        self.status_combo.addItems(["Active", "Inactive"])
        self.status_combo.setFixedSize(input_width, input_height)
        grid.addWidget(self.status_combo, 2, 3)


        main_layout.addWidget(form_widget)

        # Buttons
        btn_layout = QHBoxLayout()
        self.clear_btn = QPushButton("Clear Form")
        self.save_btn = QPushButton("Save User")
        # Save Permission (green)
        self.save_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;color: white;border-radius: 6px; padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)

        # Clear Permission (red)
        self.clear_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c; color: white; border-radius: 6px; padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #c0392b;
            }
        """)

        self.clear_btn.clicked.connect(self.clear_form)
        self.save_btn.clicked.connect(self.save_user)
        btn_layout.addStretch()
        btn_layout.addWidget(self.clear_btn)
        btn_layout.addWidget(self.save_btn)
        main_layout.addLayout(btn_layout)

        self.tabs = QTabWidget()

        # === TAB 1: USERS IN GROUP ===
        users_tab_layout = QVBoxLayout()

        # --- Search bar above table ---
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search user...")
        self.search_input.textChanged.connect(self.filter_users)
        users_tab_layout.addWidget(self.search_input)

        # --- Table ---
        self.users_in_group_table = QTableWidget(0, 3)
        self.users_in_group_table.setHorizontalHeaderLabels(["Username", "Group Name", "Status"])
        self.users_in_group_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.users_in_group_table.verticalHeader().setVisible(False)
        self.users_in_group_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.users_in_group_table.setSizeAdjustPolicy(QAbstractScrollArea.AdjustIgnored)
        self.users_in_group_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.users_in_group_table.setEditTriggers(QAbstractItemView.DoubleClicked)
        self.users_in_group_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.users_in_group_table.itemChanged.connect(self.mark_edited_cell)
        users_tab_layout.addWidget(self.users_in_group_table)

        # --- Buttons below table ---
        user_group_btn_layout = QHBoxLayout()
        self.save_user_changes_btn = QPushButton("Save Changes")
        self.delete_user_btn = QPushButton("Delete User")
        self.save_user_changes_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50; color: white; border-radius: 6px; padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)

        # Clear Permission (red)
        self.delete_user_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c; color: white;border-radius: 6px; padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #c0392b;
            }
        """)
        user_group_btn_layout.addStretch()
        user_group_btn_layout.addWidget(self.save_user_changes_btn)
        user_group_btn_layout.addWidget(self.delete_user_btn)
        users_tab_layout.addLayout(user_group_btn_layout)

        

        # --- Create and add tab ---
        users_tab = QWidget()
        users_tab.setLayout(users_tab_layout)
        self.tabs.addTab(users_tab, "Users in Group")

        self.save_user_changes_btn.clicked.connect(self.save_user_changes)
        self.delete_user_btn.clicked.connect(self.delete_user)


       
        # === TAB 2: GROUPS AVAILABLE ===
        self.groups_available_table = QTableWidget()
        self.groups_available_table.setColumnCount(0)
        self.groups_available_table.verticalHeader().setVisible(False)

        self.groups_available_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.groups_available_table.setSizeAdjustPolicy(QAbstractScrollArea.AdjustIgnored)

        header = self.groups_available_table.horizontalHeader()

        

        # Fill permission columns with YES/NO dropdowns
        self.groups_available_table.cellChanged.connect(self.handle_perm_edit)

        groups_tab_layout = QVBoxLayout()
        groups_tab_layout.addWidget(self.groups_available_table)

        group_btn_layout = QHBoxLayout()

        

        self.add_perm_btn = QPushButton("➕ Add Perm")
        self.delete_perm_btn = QPushButton("❌ Delete Perm")
        self.add_group_btn = QPushButton("🅖 Add Group")
        self.save_group_btn = QPushButton("💾 Save")
        self.del_group_btn = QPushButton("🗑 Delete Group")

        self.add_group_btn.clicked.connect(self.add_group)

        self.delete_perm_btn.clicked.connect(self.delete_permission)
        self.save_group_btn.clicked.connect(self.save_group_changes)
        self.del_group_btn.clicked.connect(self.delete_group)
        # self.add_perm_btn.clicked.connect(self.add_permission)
        
        # Add Permission (green)
        self.add_perm_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50; color: white;border-radius: 6px;padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)

        # Delete Permission (red)
        self.delete_perm_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c; color: white;border-radius: 6px;padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #c0392b;
            }
        """)

        # Add Group (blue)
        self.add_group_btn.setStyleSheet("""
            QPushButton {
                background-color: #3498db; color: white; border-radius: 6px; padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
        """)

        # Save Changes (amber)
        self.save_group_btn.setStyleSheet("""
            QPushButton {
                background-color: #f39c12; color: black; border-radius: 6px; padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #d68910;
            }
        """)

        # Delete Group (dark red)
        self.del_group_btn.setStyleSheet("""
            QPushButton {
                background-color: #922b21; color: white; border-radius: 6px; padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #7b241c;
            }
        """)

        for btn in [
            self.add_perm_btn,
            self.delete_perm_btn,
            self.add_group_btn,
            self.save_group_btn,
            self.del_group_btn
        ]:
            btn.setMinimumHeight(32)
            btn.setCursor(Qt.PointingHandCursor)  # nice UX

        group_btn_layout.setSpacing(10)
        group_btn_layout.addStretch()  # pushes buttons to the right
        group_btn_layout.addWidget(self.add_perm_btn)
        group_btn_layout.addWidget(self.delete_perm_btn)
        group_btn_layout.addWidget(self.add_group_btn)
        group_btn_layout.addWidget(self.save_group_btn)
        group_btn_layout.addWidget(self.del_group_btn)

        groups_tab_layout.addLayout(group_btn_layout)

        groups_tab = QWidget()
        groups_tab.setLayout(groups_tab_layout)

        # Add Tabs
        self.tabs.addTab(users_tab, "Users in Group")
        self.tabs.addTab(groups_tab, "Groups Available")

        main_layout.addWidget(self.tabs)

    def load_user_worker(self):
        self.worker = UserManagementStartupWorker(self.user_id)
        self.worker.finished.connect(self.on_startup_loaded)
        self.worker.start()

    def on_startup_loaded(self, data):
        self.cached_users = data["users"]
        #self._populate_users(self.cached_users)
        self.reload_users()


        # GROUP COMBO
        self.group_combo.clear()
        self.group_combo.addItems([g["group_name"] for g in data["groups"]])

        # GROUPS TABLE
        self._populate_groups(data["groups"], data["perms"], data["gp_map"])

        self.setEnabled(True)


    def add_permission(self):
        dialog = PermissionDialog(self)

        if dialog.exec() != QDialog.Accepted:
            return

        data = dialog.get_data()

        if not data["name"]:
            QMessageBox.warning(self, "Error", "Permission name is required.")
            return

        conn = get_master_connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:

                cur.execute("""
                    INSERT INTO permissions 
                    (perm_name, ui_element, action_type, category)
                    VALUES (%s, %s, %s, %s)
                """, (
                    data["name"],
                    data["ui_key"],      # MUST match ui_registry
                    data["ui_type"],
                    data["category"]
                ))

                perm_id = cur.lastrowid

                # assign default NO to all groups
                cur.execute("SELECT group_id FROM group_s")
                for g in cur.fetchall():
                    cur.execute("""
                        INSERT INTO group_permissions (group_id, perm_id, allowed)
                        VALUES (%s, %s, 0)
                    """, (g["group_id"], perm_id))

            conn.commit()

            QMessageBox.information(self, "Success", "Permission created.")
            self._populate_groups()

        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", str(e))

        finally:
            conn.close()


    def delete_permission(self):
        col = self.groups_available_table.currentColumn()

        # First 3 columns are not permissions
        if col < 3:
            QMessageBox.warning(self, "Invalid Selection", "Please select a permission column to delete.")
            return

        # Get permission name from header
        perm_name = self.groups_available_table.horizontalHeaderItem(col).text()

        confirm = QMessageBox.question(
            self,
            "Confirm Delete",
            f"Delete permission '{perm_name}'?\nThis will remove it from all groups.",
            QMessageBox.Yes | QMessageBox.No
        )

        if confirm == QMessageBox.No:
            return

        conn = get_master_connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                # Get perm_id
                cur.execute("SELECT perm_id FROM permissions WHERE perm_name=%s", (perm_name,))
                row = cur.fetchone()

                if not row:
                    QMessageBox.warning(self, "Error", "Permission not found.")
                    return

                perm_id = row["perm_id"]

                # Delete from group_permissions FIRST (if no cascade)
                cur.execute("DELETE FROM group_permissions WHERE perm_id=%s", (perm_id,))

                # Delete from permissions
                cur.execute("DELETE FROM permissions WHERE perm_id=%s", (perm_id,))

            conn.commit()

            QMessageBox.information(self, "Deleted", f"Permission '{perm_name}' removed.")

            # Reload UI
            self._populate_groups()

        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Error", f"Failed to delete permission:\n{e}")
        finally:
            conn.close()

    def clear_form(self):
        self.username_input.clear()
        #self.password_input.clear()
        self.fullname_input.clear()
        self.email_input.clear()
        self.group_combo.setCurrentIndex(-1)
        self.status_combo.setCurrentIndex(-1)

        

    def add_group(self):
        """Prompt for new group name and insert it."""
        

        name, ok = QInputDialog.getText(self, "New Group", "Enter Group Name:")
        if not ok or not name.strip():
            return

        desc, ok2 = QInputDialog.getText(self, "Group Description", "Enter Description:")
        if not ok2:
            desc = ""

        conn = get_master_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO group_s (group_name, description) VALUES (%s, %s)",
                    (name.strip(), desc.strip()),
                )
                conn.commit()
            QMessageBox.information(self, "Success", f"Group '{name}' added.")
            self.load_group_combo()
            self.group_combo.addItem(name.strip())  # also update group selector
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to add group:\n{e}")
        finally:
            conn.close()


    
    def save_user(self):
        """Add and save a new user to the database."""
        uname = self.username_input.text().strip()
        #pwd = self.password_input.text().strip()
        fname = self.fullname_input.text().strip()
        email = self.email_input.text().strip()
        gname = self.group_combo.currentText().strip()
        

        
        
        if not uname:
            QMessageBox.warning(self, "Missing Info", "Username is required.")
            return

        try:
            uid = self.db.generate_user_id()
            # Resolve group_id from group name
            conn = get_master_connection()
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute("SELECT group_id FROM group_s WHERE group_name=%s", (gname,))
                row = cur.fetchone()
                group_id = row["group_id"] if row else None

            data = {
                "user_id": uid,
                "username": uname,
                "email": email,
                "status": "Active",
                "group_id": group_id,
                "SNo": None,
                "created_by": self.user["username"],
            }

            self.db.insert_user(data)

            QMessageBox.information(
                self,
                "User Created",
                f"User '{uname}' created.\nDefault password is: root\nUser must change password on first login."
            )
            self.clear_form()
            self.reload_users()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not save user:\n{e}")

    
    
    def _populate_groups(self, groups, perms, gp_map):
        
        self.groups_available_table.setRowCount(0)
        self.groups_available_table.setColumnCount(3 + len(perms))  # ID, Name, Desc + perms
        headers = ["Grp ID", "Group Name", "Description"] + [p["perm_name"] for p in perms]
        self.groups_available_table.setHorizontalHeaderLabels(headers)
        
         # ✅ IMPORTANT: enable horizontal scrolling behavior
        header = self.groups_available_table.horizontalHeader()
        # First columns (fixed size)
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)

        header.setStyleSheet("""
            QHeaderView::section {
                border-bottom: 1px solid #dcdcdc;  /* Light gray line */
                background-color: #f7f7f7;         /* Optional: subtle background */
                padding: 4px;
            }
        """)

        # Permission columns (scrollable)
        for i in range(3, self.groups_available_table.columnCount()):
            header.setSectionResizeMode(i, QHeaderView.Interactive)
        # 🔥 build fast lookup table
        gp_lookup = {
            (g["group_id"], g["perm_id"]): g["allowed"]
            for g in gp_map
        }
        self.groups_available_table.setUpdatesEnabled(False)
        self.groups_available_table.blockSignals(True)
        self.groups_available_table.setRowCount(0)

        for g in groups:

            row = self.groups_available_table.rowCount()
            self.groups_available_table.insertRow(row)

            # ID
            item = QTableWidgetItem(str(g["group_id"]))
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            self.groups_available_table.setItem(row, 0, item)

            # Name
            self.groups_available_table.setItem(row, 1, QTableWidgetItem(g["group_name"]))

            # Description
            self.groups_available_table.setItem(row, 2, QTableWidgetItem(g["description"] or ""))

            # Permissions
            for i, p in enumerate(perms):
                combo = QComboBox()
                combo.addItems(["NO", "YES"])

                allowed = gp_lookup.get((g["group_id"], p["perm_id"]), 0)

                combo.setCurrentText("YES" if allowed else "NO")
                self.groups_available_table.setCellWidget(row, 3 + i, combo)

        self.groups_available_table.blockSignals(False)
        self.groups_available_table.setUpdatesEnabled(True)
        self.groups_available_table.resizeColumnsToContents()
        self.groups_available_table.viewport().update()
        self.groups_available_table.update()

    def delete_user(self):
        """Delete the selected user from the database."""
        row = self.users_in_group_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "No Selection", "Please select a user to delete.")
            return

        uname = self.users_in_group_table.item(row, 0).text()
        uid = self.users_in_group_table.item(row, 0).data(Qt.UserRole)
        print("UID:", uid)
        conn = get_master_connection()
        try:
            with conn.cursor() as cur:
                # 🔍 Get user's group
                cur.execute("""
                    SELECT g.group_name
                    FROM users u
                    JOIN group_s g ON u.group_id = g.group_id
                    WHERE u.user_id = %s
                """, (str(uid),))
            
                result = cur.fetchone()

                if not result:
                    QMessageBox.warning(self, "Error", "User group not found.")
                    return

                # ⚠️ Handle tuple vs dict cursor
                group_name = result["group_name"]  # change to result["group_name"] if using DictCursor
                

                # 🚫 Block Admin deletion
                if group_name.strip().lower() == "admin":
                    QMessageBox.warning(
                        self,
                        "Not Allowed",
                        f"User '{uname}' belongs to Admin group and cannot be deleted."
                    )
                    return

                # ✅ Confirm AFTER validation
                confirm = QMessageBox.question(
                    self,
                    "Confirm Delete",
                    f"Are you sure you want to delete user '{uname}'?",
                    QMessageBox.Yes | QMessageBox.No,
                )
                if confirm == QMessageBox.No:
                    return
                
                # 🗑 Delete
                cur.execute("DELETE FROM user_saccos WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE TRIM(user_id) = %s", (uid,))
                conn.commit()

            QMessageBox.information(self, "Deleted", f"User '{uname}' deleted successfully.")

        except Exception as e:
            print("FULL ERROR:")
            traceback.print_exc() 
            QMessageBox.critical(self, "Error", f"Failed to delete user:\n{e}")
        finally:
            conn.close()

        self.reload_users()

    def reload_users(self):
        conn = get_master_connection()

        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute("""
                    SELECT 
                        u.user_id,
                        u.username,
                        u.status,
                        g.group_name
                    FROM users u
                    LEFT JOIN group_s g ON u.group_id = g.group_id
                    ORDER BY u.username
                """)

                self.cached_users = cur.fetchall()

            self._populate_users(self.cached_users)

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to reload users:\n{e}")

        finally:
            conn.close()

   
    def _populate_users(self, users):
        self.users_in_group_table.setRowCount(0)

        for r in users:
            row = self.users_in_group_table.rowCount()
            self.users_in_group_table.insertRow(row)

            item_user = QTableWidgetItem(r["username"])
            item_user.setData(Qt.UserRole, r["user_id"])
            item_user.setFlags(item_user.flags() & ~Qt.ItemIsEditable)
            self.users_in_group_table.setItem(row, 0, item_user)

            combo_group = QComboBox()
            combo_group.addItems(list(set(u["group_name"] for u in users if u["group_name"])))
            combo_group.setCurrentText(r["group_name"] or "")
            self.users_in_group_table.setCellWidget(row, 1, combo_group)

            combo_status = QComboBox()
            combo_status.addItems(["Active", "Dormant"])
            combo_status.setCurrentText(r["status"])
            self.users_in_group_table.setCellWidget(row, 2, combo_status)



    def mark_edited_cell(self, item):
        """Highlight edited text cells."""
        item.setBackground(QColor("#fff3b0"))  # light yellow


    def save_user_changes(self):
        """Save the edited username, group, and status for the selected user."""
        row = self.users_in_group_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "No Selection", "Please select a user to update.")
            return

        username_item = self.users_in_group_table.item(row, 0)
        uid = username_item.data(Qt.UserRole)
        new_username = username_item.text().strip()

        # Get the dropdown widgets
        group_combo = self.users_in_group_table.cellWidget(row, 1)
        status_combo = self.users_in_group_table.cellWidget(row, 2)
        new_group_name = group_combo.currentText().strip()
        new_status = status_combo.currentText().strip()

        if not new_username:
            QMessageBox.warning(self, "Missing Username", "Username cannot be empty.")
            return

        # Get the group_id for the selected group_name
        conn = get_master_connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute("SELECT group_id FROM group_s WHERE group_name=%s", (new_group_name,))
                row_group = cur.fetchone()
                if not row_group:
                    QMessageBox.warning(self, "Error", f"Group '{new_group_name}' not found.")
                    return
                new_group_id = row_group["group_id"]

                # Update the user
                cur.execute(
                    "UPDATE users SET username=%s, group_id=%s, status=%s WHERE user_id=%s",
                    (new_username, new_group_id, new_status, uid),
                )
                conn.commit()

            if QMessageBox.question(self, "Confirm", "Save changes?") == QMessageBox.No:
                return

            QMessageBox.information(self, "Success", f"User '{new_username}' updated successfully.")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to update user:\n{e}")
        finally:
            conn.close()

        # Reload the table to reflect changes
        self.reload_users()



    def load_group_combo(self):
        self.group_combo.clear()

        conn = get_master_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT group_name FROM group_s ORDER BY group_name")
            rows = cur.fetchall()

        conn.close()

        for r in rows:
            self.group_combo.addItem(r["group_name"])


    def handle_perm_edit(self, row, col):
        # Optional: handle inline updates if needed later
        pass
    
    def save_group_changes(self):
        """Save edited group permissions."""
        conn = get_master_connection()
        try:
            with conn.cursor() as cur:
                # Fetch all permissions
                cur.execute("SELECT perm_id, perm_name FROM permissions ORDER BY perm_id")
                perms = cur.fetchall()

                for row in range(self.groups_available_table.rowCount()):
                    gid = int(self.groups_available_table.item(row, 0).text())
                    description = self.groups_available_table.item(row, 2).text()

                    # Update description
                    cur.execute("UPDATE group_s SET description=%s WHERE group_id=%s", (description, gid))

                    # Update permissions
                    for i, p in enumerate(perms):
                        base = 3 + (i * 2)

                        combo = self.groups_available_table.cellWidget(row, base)

                        if combo is None:
                            allowed = 0
                        else:
                            allowed = 1 if combo.currentText() == "YES" else 0

                        ui_item = self.groups_available_table.item(row, base + 1)
                        ui_element = ui_item.text() if ui_item else ""

                        # update permissions table (NEW)
                        cur.execute("""
                            UPDATE permissions
                            SET ui_element=%s
                            WHERE perm_id=%s
                        """, (ui_element, p["perm_id"]))

                        # update group permissions
                        cur.execute("""
                            INSERT INTO group_permissions (group_id, perm_id, allowed)
                            VALUES (%s, %s, %s)
                            ON DUPLICATE KEY UPDATE allowed=%s
                        """, (gid, p["perm_id"], allowed, allowed))

                conn.commit()
            QMessageBox.information(self, "Saved", "Group permissions updated successfully.")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not save changes:\n{e}")
        finally:
            conn.close()

    def filter_users(self, text):
        """Filter the Users in Group table by username or group."""
        text = text.lower()
        for row in range(self.users_in_group_table.rowCount()):
            username_item = self.users_in_group_table.item(row, 0)
            group_combo = self.users_in_group_table.cellWidget(row, 1)
            username = username_item.text().lower()
            group = group_combo.currentText().lower()
            # Show row if username or group matches search text
            match = text in username or text in group
            self.users_in_group_table.setRowHidden(row, not match)
   
    def delete_group(self):
        """Delete selected group."""
        row = self.groups_available_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "No Selection", "Please select a group to delete.")
            return

        gid = self.groups_available_table.item(row, 0).text()
        gname = self.groups_available_table.item(row, 1).text()

        if QMessageBox.question(
            self, "Confirm Delete",
            f"Are you sure you want to delete group '{gname}'?",
            QMessageBox.Yes | QMessageBox.No
        ) == QMessageBox.No:
            return

        conn = get_master_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM group_s WHERE group_id=%s", (gid,))
                conn.commit()
            QMessageBox.information(self, "Deleted", f"Group '{gname}' removed.")
            self.load_group_combo()
            self._populate_groups()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not delete group:\n{e}")
        finally:
            conn.close()

class PermissionDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Add Permission")

        layout = QVBoxLayout(self)

        # Permission name
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Permission name (e.g Create Group)")

        # UI type
        self.ui_type_combo = QComboBox()
        self.ui_type_combo.addItems(["Button", "Tab", "Window", "Widget"])

        # UI key (IMPORTANT: must match ui_registry keys)
        self.ui_key_input = QLineEdit()
        self.ui_key_input.setPlaceholderText("UI key (e.g create_grp)")

        # Category (optional grouping)
        self.category_input = QLineEdit()
        self.category_input.setPlaceholderText("Category (e.g admin, users, loans)")

        layout.addWidget(QLabel("Permission Name"))
        layout.addWidget(self.name_input)

        layout.addWidget(QLabel("UI Type"))
        layout.addWidget(self.ui_type_combo)

        layout.addWidget(QLabel("UI Key"))
        layout.addWidget(self.ui_key_input)

        layout.addWidget(QLabel("Category"))
        layout.addWidget(self.category_input)

        btns = QHBoxLayout()
        ok = QPushButton("Save")
        cancel = QPushButton("Cancel")

        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)

        btns.addWidget(cancel)
        btns.addWidget(ok)

        layout.addLayout(btns)

    def get_data(self):
        return {
            "name": self.name_input.text().strip(),
            "ui_type": self.ui_type_combo.currentText(),
            "ui_key": self.ui_key_input.text().strip(),
            "category": self.category_input.text().strip()
        }


class LoadUserWorker(QThread):
    data_loaded = pyqtSignal(dict)

    def __init__(self, user_id):
        super().__init__()
        self.user_id = user_id

    def run(self):
        conn = get_master_connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute(
                    "SELECT full_name, email FROM users WHERE user_id=%s",
                    (self.user_id,)
                )
                result = cur.fetchone() or {}
                self.data_loaded.emit(result)
        finally:
            conn.close()


class UserProfileWindow(QMainWindow):
    """Window for current user to edit info and change password."""
    
    def __init__(self,  parent=None, current_user=None):
        super().__init__(parent)
        self.current_user = current_user
        self.user_id = self.current_user.get("user_id")     
        #self.db = UserDatabase()             # ✅ fix
        self.db = None  

        self.setWindowTitle("User Profile")
        self.setFixedSize(450, 350)
        self.setup_ui()
        QTimer.singleShot(0, self.start_loading_user_info)

    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)

        # --- Top toolbar with icon buttons ---
        toolbar_layout = QHBoxLayout()
        self.edit_info_btn = QPushButton("📝 Edit Info")
        self.change_pwd_btn = QPushButton("🔑 Change Password")
        toolbar_layout.addWidget(self.edit_info_btn)
        toolbar_layout.addWidget(self.change_pwd_btn)
        toolbar_layout.addStretch()
        main_layout.addLayout(toolbar_layout)

        # --- Stacked widget ---
        self.stack = QStackedWidget()
        main_layout.addWidget(self.stack)

        # --- Page 0: Edit Member Info ---
        self.page_edit = QWidget()
        form_layout = QFormLayout()
        self.username_label = QLabel(f"Username: {self.current_user['username']}")
        self.name_input = QLineEdit(self.current_user.get("name", ""))
        self.email_input = QLineEdit(self.current_user.get("email", ""))
        form_layout.addRow("Username:", self.username_label)
        form_layout.addRow("Full Name:", self.name_input)
        form_layout.addRow("Email:", self.email_input)
        self.save_info_btn = QPushButton("💾 Save Info")
        form_layout.addRow(self.save_info_btn)
        self.page_edit.setLayout(form_layout)
        self.stack.addWidget(self.page_edit)

        # --- Page 1: Change Password ---
        self.page_pwd = QWidget()
        pwd_layout = QFormLayout()
        self.current_pwd_input = QLineEdit()
        self.current_pwd_input.setEchoMode(QLineEdit.Password)
        self.new_pwd_input = QLineEdit()
        self.new_pwd_input.setEchoMode(QLineEdit.Password)
        self.confirm_pwd_input = QLineEdit()
        self.confirm_pwd_input.setEchoMode(QLineEdit.Password)
        pwd_layout.addRow("Current Password:", self.current_pwd_input)
        pwd_layout.addRow("New Password:", self.new_pwd_input)
        pwd_layout.addRow("Confirm Password:", self.confirm_pwd_input)
        self.save_pwd_btn = QPushButton("🔑 Update Password")
        pwd_layout.addRow(self.save_pwd_btn)
        self.page_pwd.setLayout(pwd_layout)
        self.stack.addWidget(self.page_pwd)

        # --- Connections ---
        self.edit_info_btn.clicked.connect(lambda: self.stack.setCurrentWidget(self.page_edit))
        self.change_pwd_btn.clicked.connect(lambda: self.stack.setCurrentWidget(self.page_pwd))
        self.save_info_btn.clicked.connect(self.save_member_info)
        self.save_pwd_btn.clicked.connect(self.change_password)

    def get_db(self):
        if self.db is None:
            self.db = UserDatabase()
        return self.db


    def start_loading_user_info(self):
        self.worker = LoadUserWorker(self.user_id)
        self.worker.data_loaded.connect(self.on_user_data_loaded)
        self.worker.start()


    def on_user_data_loaded(self, member):
        self.name_input.setText(member.get("full_name", ""))
        self.email_input.setText(member.get("email", ""))


    

    def save_member_info(self):
        """Save edited member info."""
        name = self.name_input.text().strip()
        email = self.email_input.text().strip()
        if not name or not email:
            QMessageBox.warning(self, "Input Error", "Name and email cannot be empty.")
            return
        conn = get_master_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE users
                    SET full_name=%s, email=%s
                    WHERE user_id=%s
                """, (name, email, self.user_id))
                conn.commit()
            QMessageBox.information(self, "Success", "Information updated successfully.")
        finally:
            conn.close()

    def change_password(self):
        """Allow current user to change their own password."""
        current = self.current_pwd_input.text().strip()
        new_pwd = self.new_pwd_input.text().strip()
        confirm = self.confirm_pwd_input.text().strip()

        if not current or not new_pwd or not confirm:
            QMessageBox.warning(self, "Input Error", "All fields are required.")
            return
        if new_pwd != confirm:
            QMessageBox.warning(self, "Mismatch", "New passwords do not match.")
            return
        if len(new_pwd) < 8 or not any(c.isdigit() for c in new_pwd):
            QMessageBox.warning(self, "Invalid Password", "Password must be 8+ characters and include a number.")
            return

        conn = get_master_connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute("SELECT password_hash FROM users WHERE user_id=%s", (self.user_id,))
                user = cur.fetchone()
                if not user:
                    QMessageBox.warning(self, "Error", "User not found.")
                    return
                if not self.db.verify_password(current, user["password_hash"]):
                    QMessageBox.warning(self, "Error", "Current password is incorrect.")
                    return

                # Update password
                hashed = self.db.hash_password(new_pwd)
                cur.execute("""
                    UPDATE users
                    SET password_hash=%s, must_change_pwd=0
                    WHERE user_id=%s
                """, (hashed, self.user_id))
                conn.commit()
                QMessageBox.information(self, "Success", "Password updated successfully.")
                self.current_pwd_input.clear()
                self.new_pwd_input.clear()
                self.confirm_pwd_input.clear()
        finally:
            conn.close()

   

class CompaniesWindow(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Manage Companies")
        self.setFixedSize(680, 400)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.current_edit_id = None  # track which row is being edited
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

        # optional live search
        self.search_input.textChanged.connect(self.load_companies)

        search_layout.addWidget(self.search_input)
        search_layout.addWidget(self.search_btn)

        

        # --- Lower part: table ---
        self.company_table = QTableWidget(0, 3)
        self.company_table.setHorizontalHeaderLabels(["No", "Company Name", "Company Code"])
        self.company_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.company_table.verticalHeader().setVisible(False)

        # --- Combine upper and lower parts ---
        main_layout.addLayout(search_layout)
        main_layout.addWidget(self.company_table)

        

    def clear_form(self):
        self.company_name_input.clear()
        self.company_code_input.clear()
        self.current_edit_id = None
        self.save_btn.setText("Save")  # reset button text

    def load_companies(self):
        """Load companies (with optional search)."""
        try:
            conn = get_connection()
            search_text = self.search_input.text().strip()

            with conn.cursor() as cursor:
                if search_text:
                    search_value = f"%{search_text}%"
                    cursor.execute("""
                        SELECT no, comp_name, comp_code
                        FROM companies
                        WHERE comp_name LIKE %s OR comp_code LIKE %s
                    """, (search_value, search_value))
                else:
                    cursor.execute("SELECT no, comp_name, comp_code FROM companies")

                rows = cursor.fetchall()

        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load companies: {e}")
            return
        finally:
            conn.close()

        self.company_table.setRowCount(0)

        for row in rows:
            row_idx = self.company_table.rowCount()
            self.company_table.insertRow(row_idx)

            self.company_table.setItem(row_idx, 0, QTableWidgetItem(str(row['no'])))
            self.company_table.setItem(row_idx, 1, QTableWidgetItem(row['comp_name']))
            self.company_table.setItem(row_idx, 2, QTableWidgetItem(row['comp_code']))

            



    def load_for_edit(self, row):
        """Load selected row into form for editing."""
        self.current_edit_id = row['no']
        self.company_name_input.setText(row['comp_name'])
        self.company_code_input.setText(row['comp_code'])
        self.save_btn.setText("Update")  # change button text

    def save_company(self):
        """Insert or update company in database, also sync to ledger."""
        

        name = self.company_name_input.text().strip()
        code = self.company_code_input.text().strip()

        if not name or not code:
            QMessageBox.warning(self, "Validation Error", "Company name and code are required.")
            return

        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                if self.current_edit_id:  # Update company
                    cursor.execute("UPDATE companies SET comp_name=%s, comp_code=%s WHERE no=%s",
                                   (name, code, self.current_edit_id))
                    msg = f"Company '{name}' updated successfully!"
                else:  # Insert new company
                    cursor.execute("INSERT INTO companies (comp_name, comp_code) VALUES (%s, %s)", (name, code))
                    msg = f"Company '{name}' saved successfully!"

                # --- Sync with ledgers table ---
                cursor.execute("""
                    INSERT INTO ledgers (ledger_code, ledger_name, ledger_type, category)
                    VALUES (%s, %s, 'Company', 'Accounts Receivable')
                    ON DUPLICATE KEY UPDATE ledger_name=%s, ledger_type='Company', category='Accounts Receivable'
                """, (code, name, name))

            conn.commit()
            QMessageBox.information(self, "Success", msg)

        except Exception as e:
            conn.rollback()
            QMessageBox.warning(self, "Error", f"Could not save company: {e}")
        finally:
            conn.close()

        # Refresh table and clear form
        self.load_companies()
        self.clear_form()



class BankManagement(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bank Management")
        self.setFixedSize(680, 400)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))
        self.current_edit_id = None  # track which row is being edited
        self.setup_ui()
        self.load_banks()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)

        search_layout = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search bank name or code...")
        self.search_input.setClearButtonEnabled(True)

        self.search_btn = QPushButton(" 🔍 ")
        self.search_btn.clicked.connect(self.load_banks)

        # live typing search
        self.search_input.textChanged.connect(self.load_banks)

        search_layout.addWidget(self.search_input)
        search_layout.addWidget(self.search_btn)

        

        # --- Lower part: table ---
        self.bank_table = QTableWidget(0, 3)
        self.bank_table.setHorizontalHeaderLabels(["Bank ID", "Bank Code", "Bank Name"])
        self.bank_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.bank_table.verticalHeader().setVisible(False)

        # --- Combine ---
        main_layout.addLayout(search_layout)
        main_layout.addWidget(self.bank_table)

        

    def clear_form(self):
        self.bank_code_input.clear()
        self.bank_name_input.clear()
        self.current_edit_id = None
        self.save_btn.setText("Save")  # reset mode

    def load_banks(self):
        """Load banks (with optional search)."""
        try:
            conn = get_connection()
            search_text = self.search_input.text().strip()

            with conn.cursor() as cursor:
                if search_text:
                    search_value = f"%{search_text}%"
                    cursor.execute("""
                        SELECT Bank_id, Bank_Code, Bank_Name
                        FROM banks
                        WHERE Bank_Name LIKE %s OR Bank_Code LIKE %s
                    """, (search_value, search_value))
                else:
                    cursor.execute("SELECT Bank_id, Bank_Code, Bank_Name FROM banks")

                rows = cursor.fetchall()

        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load banks: {e}")
            return
        finally:
            conn.close()

        self.bank_table.setRowCount(0)

        for row in rows:
            row_idx = self.bank_table.rowCount()
            self.bank_table.insertRow(row_idx)

            self.bank_table.setItem(row_idx, 0, QTableWidgetItem(str(row['Bank_id'])))
            self.bank_table.setItem(row_idx, 1, QTableWidgetItem(row['Bank_Code']))
            self.bank_table.setItem(row_idx, 2, QTableWidgetItem(row['Bank_Name']))

            

    def load_for_edit(self, row):
        """Load row data into form for editing."""
        self.current_edit_id = row['Bank_id']
        self.bank_code_input.setText(row['Bank_Code'])
        self.bank_name_input.setText(row['Bank_Name'])
        self.save_btn.setText("Update")

    

    def save_bank(self):
        """Insert or update bank in database and sync with ledgers."""
        

        code = self.bank_code_input.text().strip()
        name = self.bank_name_input.text().strip()

        if not name:
            QMessageBox.warning(self, "Validation Error", "Bank name is required.")
            return

        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                if self.current_edit_id:  # UPDATE mode
                    # Update bank
                    sql = "UPDATE banks SET Bank_Code=%s, Bank_Name=%s WHERE Bank_id=%s"
                    cursor.execute(sql, (code, name, self.current_edit_id))

                    # Also update corresponding ledger if exists
                    cursor.execute("""
                        UPDATE ledgers
                        SET ledger_name=%s
                        WHERE ledger_type='Bank' AND ledger_code=%s
                    """, (name, code))

                    QMessageBox.information(self, "Success", f"Bank '{name}' updated successfully!")

                else:  # INSERT mode
                    # --- Generate next ledger code for Bank category ---
                    cursor.execute("""
                        SELECT MAX(CAST(ledger_code AS UNSIGNED)) AS max_code
                        FROM ledgers
                        WHERE category='Bank'
                    """)
                    row = cursor.fetchone()
                    start, end = 1, 30  # Bank ledger codes range
                    max_code = row['max_code'] if row and row['max_code'] else None
                    next_code = int(max_code) + 1 if max_code else start

                    if next_code > end:
                        QMessageBox.warning(self, "Error", "No more ledger codes available for Bank category.")
                        return

                    # Insert bank
                    sql = "INSERT INTO banks (Bank_Code, Bank_Name) VALUES (%s, %s)"
                    cursor.execute(sql, (str(next_code), name))

                    # Insert corresponding ledger
                    cursor.execute("""
                        INSERT INTO ledgers (ledger_code, ledger_name, ledger_type, category)
                        VALUES (%s, %s, 'Bank', 'Bank')
                    """, (str(next_code), name))

                    QMessageBox.information(self, "Success", f"Bank '{name}' saved successfully with ledger code {next_code}!")

            conn.commit()

        except Exception as e:
            conn.rollback()
            QMessageBox.warning(self, "Error", f"Could not save bank: {e}")

        finally:
            conn.close()

        self.load_banks()
        self.clear_form()


class InterestWindow(QWidget):
    def __init__(self, main_window=None):
        super().__init__()
        self.main_window = main_window

        self.setWindowTitle("Manage Loan Types & Interest Rates")
        self.setFixedSize(580, 400)
        self.setWindowIcon(QIcon(resource_path('icons/sacc.ico')))

        self.current_edit_id = None

        self.setup_ui()
        self.refresh_interest_table()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)

        # --- Upper part: form + buttons ---
        form_layout = QFormLayout()
        self.loan_type_input = QLineEdit()
        self.loan_type_input.setFixedSize(250, 30)
        self.interest_rate_input = QLineEdit()
        self.interest_rate_input.setFixedSize(250, 30)
        form_layout.addRow("Loan Type:", self.loan_type_input)
        form_layout.addRow("Interest Rate (%):", self.interest_rate_input)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.save_btn = QPushButton("Add / Update")
        btn_layout.addWidget(self.save_btn)

        main_layout.addLayout(form_layout)
        main_layout.addLayout(btn_layout)

        # --- Lower part: table ---
        self.interest_table = QTableWidget(0, 4)
        self.interest_table.setHorizontalHeaderLabels(
            ["No", "Loan Type", "Interest Rate (%)", "Edit"]
        )
        self.interest_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        main_layout.addWidget(self.interest_table)
        self.interest_table.verticalHeader().setVisible(False)


        self.save_btn.clicked.connect(self.add_or_update_interest)

    # ======== Database Operations ========
    def refresh_interest_table(self):
        """Fetch all loan types & rates from DB and populate the table."""
        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                cursor.execute("SELECT id, loan_type, interest_rate FROM Loan_Types ORDER BY id")
                rows = cursor.fetchall()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load data: {e}")
            return
        finally:
            if 'conn' in locals():
                conn.close()

        self.interest_table.setRowCount(0)
        for i, row in enumerate(rows, start=1):
            r = self.interest_table.rowCount()
            self.interest_table.insertRow(r)
            self.interest_table.setItem(r, 0, QTableWidgetItem(str(i)))
            self.interest_table.setItem(r, 1, QTableWidgetItem(row['loan_type']))
            self.interest_table.setItem(r, 2, QTableWidgetItem(str(row['interest_rate'])))

            # --- Edit button ---
            edit_btn = QPushButton("Edit")
            edit_btn.clicked.connect(lambda _, rid=row['id']: self.start_edit(rid))
            self.interest_table.setCellWidget(r, 3, edit_btn)

    def add_or_update_interest(self):
        

        loan_type = self.loan_type_input.text().strip()
        rate = self.interest_rate_input.text().strip()
        if not loan_type or not rate:
            QMessageBox.warning(self, "Validation", "Fill in both fields.")
            return

        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                if self.current_edit_id:
                    cursor.execute(
                        "UPDATE Loan_Types SET loan_type=%s, interest_rate=%s WHERE id=%s",
                        (loan_type, rate, self.current_edit_id)
                    )
                    self.current_edit_id = None
                    self.save_btn.setText("Add / Update")
                else:
                    cursor.execute(
                        "INSERT INTO Loan_Types (loan_type, interest_rate) VALUES (%s, %s)",
                        (loan_type, rate)
                    )
            conn.commit()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Save failed: {e}")
        finally:
            if 'conn' in locals():
                conn.close()

        self.loan_type_input.clear()
        self.interest_rate_input.clear()
        self.refresh_interest_table()

    def start_edit(self, record_id):
        """Load selected row into the form for editing."""
        try:
            conn = get_connection()
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT loan_type, interest_rate FROM Loan_Types WHERE id=%s",
                    (record_id,)
                )
                row = cursor.fetchone()
        finally:
            if 'conn' in locals():
                conn.close()

        if row:
            self.loan_type_input.setText(row['loan_type'])
            self.interest_rate_input.setText(str(row['interest_rate']))
            self.current_edit_id = record_id
            self.save_btn.setText("Update")






