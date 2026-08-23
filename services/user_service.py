from db_connection_b2k import get_master_connection, get_connection
from pymysql.cursors import DictCursor
import re, bcrypt
from queries import user_query as uq


def user_has_permission(user_id, perm_name):
    conn = get_master_connection()
    cursor = conn.cursor(DictCursor)

    try:
        cursor.execute(
            """
            SELECT g.group_name
            FROM users u
            JOIN group_s g ON u.group_id = g.group_id
            WHERE u.user_id = %s
        """,
            (user_id,),
        )
        user = cursor.fetchone()

        if user and user.get("group_name", "").lower() == "admin":
            return True

        cursor.execute(
            """
            SELECT 1
            FROM users u
            JOIN group_permissions gp ON u.group_id = gp.group_id
            JOIN permissions p ON gp.perm_id = p.perm_id
            WHERE u.user_id = %s
              AND p.perm_name = %s
            LIMIT 1
        """,
            (user_id, perm_name),
        )

        return cursor.fetchone() is not None

    finally:
        conn.close()


class LoanService:
    """
    Business/service layer for loans.

    The UI should never execute SQL directly.
    """

    # ============================================================
    # INTERNAL HELPERS
    # ============================================================

    @staticmethod
    def _fetch_all(query, params=None):
        conn = get_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(query, params or ())
                return list(cursor.fetchall())

        finally:
            conn.close()

    @staticmethod
    def _fetch_one(query, params=None):
        conn = get_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(query, params or ())
                return cursor.fetchone()

        finally:
            conn.close()

    @staticmethod
    def _execute(query, params=None, commit=True):
        conn = get_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(query, params or ())
                result = cursor.rowcount

            if commit:
                conn.commit()

            return result

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    # ============================================================
    # ADMIN PASSWORD
    # ============================================================

    @classmethod
    def verify_admin_password(cls, identifier, password):
        """
        Verify a user's bcrypt password.

        identifier may be username or user_id.
        """

        if identifier is None or not password:
            return False

        identifier = str(identifier).strip()

        if not identifier:
            return False

        row = cls._fetch_one(
            uq.GET_USER_PASSWORD,
            (
                identifier,
                identifier,
            ),
        )

        if not row:
            return False

        if isinstance(row, dict):
            hashed_value = row.get("password_hash")
        else:
            try:
                hashed_value = row[0]
            except (IndexError, TypeError):
                hashed_value = None

        if not hashed_value:
            return False

        try:
            if isinstance(hashed_value, bytes):
                hashed = hashed_value
            else:
                value = str(hashed_value).strip()

                # Extract bcrypt hash if extra text accidentally exists.
                match = re.search(
                    r"\$2[aby]\$[0-9A-Za-z./]{53}",
                    value,
                )

                if match:
                    hashed = match.group(0).encode("utf-8")
                else:
                    hashed = value.encode("utf-8")

            plain = str(password).encode("utf-8")

            return bcrypt.checkpw(
                plain,
                hashed,
            )

        except Exception:
            return False

    # ============================================================
    # FIND USER
    # ============================================================

    @classmethod
    def get_user_by_username(cls, username):
        if not username:
            return None

        return cls._fetch_one(
            uq.GET_USER_BY_USERNAME,
            (username,),
        )

    @classmethod
    def get_user_by_id(cls, user_id):
        if not user_id:
            return None

        return cls._fetch_one(
            uq.GET_USER_BY_ID,
            (user_id,),
        )

    @classmethod
    def resolve_user_id(cls, username):
        """
        Resolve username to numeric user_id.
        """

        if not username:
            return None

        row = cls.get_user_by_username(username)

        if not row:
            return None

        if isinstance(row, dict):
            return row.get("user_id")

        try:
            return row[0]
        except (IndexError, TypeError):
            return None
