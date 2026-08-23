import pymysql, subprocess

from PyQt5.QtCore import QThread, pyqtSignal, QObject
from db_connection_b2k import get_connection, get_master_connection
from services.member_service import MemberService
from services.loan_service import get_all_pending_loans, get_member_totals
from ui.posting.post_page import collect_detailed_data, collect_summary_data


class StartupWorker(QThread):
    finished = pyqtSignal(dict)

    def run(self):
        conn = get_connection()
        try:
            with conn.cursor() as c:
                c.execute("""
                    SELECT sno, name, company_name, payroll
                    FROM memberinfo
                """)
                members_raw = c.fetchall()

            members = {
                r["sno"]: (r["name"], r["company_name"], r["payroll"])
                for r in members_raw
            }

            with conn.cursor() as c:
                c.execute("""
                    SELECT ledger_name, category
                    FROM ledgers
                """)
                ledgers = [r["ledger_name"] for r in c.fetchall()]
                # ledgers_raw = c.fetchall()

            """ledgers = {"Bank": [], "Cash": [], "Other": []}

            for r in ledgers_raw:
                if r["category"] == "Bank":
                    ledgers["Bank"].append(r["ledger_name"])
                else:
                    ledgers["Other"].append(r["ledger_name"])"""

            self.finished.emit({"members": members, "ledgers": ledgers})

        finally:
            conn.close()


class MemberProfileWorker(QThread):
    finished = pyqtSignal(dict)

    def __init__(self, sno):
        super().__init__()
        self.sno = sno

    def run(self):
        conn = get_connection()
        try:
            data = MemberService.get_member_status_and_shares(self.sno)
            self.finished.emit(data or {})
        except Exception:
            self.finished.emit({})
        finally:
            conn.close()



class MemberLoanWorker(QThread):
    finished = pyqtSignal(dict)

    def run(self):
        conn = get_connection()
        try:
            data = {"members": MemberService.get_members(conn)}
            self.finished.emit(data)
        finally:
            conn.close()


class MemberLoanDetailWorker(QThread):
    finished = pyqtSignal(dict)

    def __init__(self, sno):
        super().__init__()
        self.sno = sno

    def run(self):
        conn = get_connection()  # ✅ MUST be here

        try:
            loans = get_all_pending_loans(conn, self.sno)
            print("Member SNO:", self.sno)
            print("LOANS:", loans)
            totals = get_member_totals(self.sno)

            self.finished.emit({"loans": loans, "totals": totals})

        finally:
            conn.close()


class Worker(QThread):
    result = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self):
        super().__init__()


class ConnectionWorker(QThread):
    result = pyqtSignal(bool)

    def run(self):
        try:
            conn = get_master_connection()
            conn.ping(reconnect=True)
            conn.close()
            self.result.emit(True)
        except Exception:
            self.result.emit(False)


class PermissionsWorker(Worker):
    def __init__(self, group_id):
        super().__init__()
        self.group_id = group_id

    def run(self):
        try:
            conn = get_master_connection()
            with conn.cursor(pymysql.cursors.DictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT p.permission_name, p.ui_element, p.action_type,
                           p.category, gp.is_allowed
                    FROM permissions p
                    JOIN group_permissions gp ON p.id = gp.permission_id
                    WHERE gp.group_id = %s
                """,
                    (self.group_id,),
                )

                rows = cursor.fetchall()

            conn.close()

            permissions = {}
            for row in rows:
                permissions[row["permission_name"]] = {
                    "allowed": row["is_allowed"],
                    "ui": row["ui_element"],
                    "type": row["action_type"],
                    "category": row["category"],
                }

            self.result.emit(permissions)

        except Exception as e:
            self.error.emit(str(e))


class RestoreWorker(QObject):
    finished = pyqtSignal()
    error = pyqtSignal(str)
    success = pyqtSignal()

    def __init__(self, db_config, file_path):
        super().__init__()
        self.db_config = db_config
        self.file_path = file_path

    def run(self):
        try:
            db = self.db_config

            command = [
                "mysql",
                "-h",
                db["host"],
                "-P",
                str(db["port"]),
                "-u",
                db["user"],
                f"-p{db['password']}",
                db["database"],
            ]

            with open(self.file_path, "r", encoding="utf-8") as f:
                subprocess.run(
                    command, stdin=f, stderr=subprocess.PIPE, text=True, check=True
                )

            self.success.emit()

        except subprocess.CalledProcessError as e:
            self.error.emit(e.stderr)

        except Exception as e:
            self.error.emit(str(e))

        finally:
            self.finished.emit()


class PreviewWorker(QThread):
    finished = pyqtSignal(object, object)

    def __init__(self, table, member_map):
        super().__init__()
        self.table = table
        self.member_map = member_map

    def run(self):
        data, err = collect_summary_data(self.table, self.member_map)
        self.finished.emit(data, err)
