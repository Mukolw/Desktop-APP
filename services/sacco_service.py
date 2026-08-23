from db_connection_b2k import get_connection, get_current_database
from pymysql.cursors import DictCursor
from ui.sacco import saccoName


def get_current_sacco_for_database():

    db_name = get_current_database()
    conn = get_connection()
    try:
        with conn.cursor(DictCursor) as cursor:
            cursor.execute("SELECT * FROM sacco_details LIMIT 1")
            sacco = cursor.fetchone()
            return sacco
    finally:
        conn.close()


def get_current_sacco():
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM sacco_details LIMIT 1")
            row = cursor.fetchone()

        if not row:
            raise Exception("SACCO details not configured in this database.")

        return saccoName(
            name=row["name"],
            address=row["address"],
            reg_no=row["reg_no"],
            phone=row["phone"],
            email=row["email"],
            logo_path=row["logo_path"],
        )
    finally:
        conn.close()
