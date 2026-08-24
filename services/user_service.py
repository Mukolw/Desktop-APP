from db_connection_b2k import get_master_connection, get_connection
from pymysql.cursors import DictCursor
import re, bcrypt, pymysql
from queries import user_query as uq

# services/user_service.py

from datetime import datetime
import bcrypt
import csv

from db_connection_b2k import get_master_connection
from queries.user_query import UserQueries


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


class UserService:
    """
    Business logic for User Management.

    UI should NEVER execute SQL directly.
    """

    # ============================================================
    # USERS
    # ============================================================

    @staticmethod
    def get_user_group(user_id):
        conn = get_master_connection()

        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cursor:
                cursor.execute(UserQueries.GET_USER_GROUP, (user_id,))
                return cursor.fetchone()
        finally:
            conn.close()

    @staticmethod
    def get_users_for_sacco_allocation():
        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(UserQueries.GET_USERS_FOR_SACCO_ALLOCATION)
                return cursor.fetchall()

        finally:
            conn.close()

    @staticmethod
    def search_users_for_sacco_allocation(search_text=""):
        search_text = (search_text or "").strip()

        if not search_text:
            return UserService.get_users_for_sacco_allocation()

        pattern = f"%{search_text}%"

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    UserQueries.SEARCH_USERS_FOR_SACCO_ALLOCATION,
                    (pattern, pattern, pattern),
                )

                return cursor.fetchall()

        finally:
            conn.close()

    # ============================================================
    # SACCOS
    # ============================================================

    @staticmethod
    def get_saccos():
        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(UserQueries.GET_ALL_SACCOS)
                return cursor.fetchall()

        finally:
            conn.close()

    @staticmethod
    def search_saccos(search_text=""):
        search_text = (search_text or "").strip()

        if not search_text:
            return UserService.get_saccos()

        pattern = f"%{search_text}%"

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    UserQueries.SEARCH_SACCOS,
                    (pattern, pattern, pattern),
                )

                return cursor.fetchall()

        finally:
            conn.close()

    # ============================================================
    # CURRENT USER SACCO ALLOCATIONS
    # ============================================================

    @staticmethod
    def get_user_saccos(user_id):
        if not user_id:
            return []

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    UserQueries.GET_USER_SACCOS,
                    (user_id,),
                )

                return cursor.fetchall()

        finally:
            conn.close()

    # ============================================================
    # AVAILABLE SACCOs
    # ============================================================

    @staticmethod
    def get_available_saccos(user_id):
        if not user_id:
            return []

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    UserQueries.GET_USER_AVAILABLE_SACCOS,
                    (user_id,),
                )

                return cursor.fetchall()

        finally:
            conn.close()

    # ============================================================
    # ALLOCATE SACCO
    # ============================================================

    @staticmethod
    def allocate_sacco_to_user(user_id, sacco_id):

        if not user_id:
            raise ValueError("User ID is required.")

        if not sacco_id:
            raise ValueError("SACCO is required.")

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:

                # ------------------------------------------------
                # Check duplicate
                # ------------------------------------------------
                cursor.execute(
                    UserQueries.CHECK_USER_SACCO,
                    (user_id, sacco_id),
                )

                existing = cursor.fetchone()

                if existing:
                    raise ValueError("This SACCO is already allocated to this user.")

                # ------------------------------------------------
                # Insert
                # ------------------------------------------------
                cursor.execute(
                    UserQueries.INSERT_USER_SACCO,
                    (user_id, sacco_id),
                )

                conn.commit()

                return cursor.lastrowid

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    # ============================================================
    # REMOVE SACCO
    # ============================================================

    @staticmethod
    def remove_sacco_from_user(user_id, allocation_id):

        if not user_id:
            raise ValueError("User ID is required.")

        if not allocation_id:
            raise ValueError("Allocation ID is required.")

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:

                cursor.execute(
                    UserQueries.DELETE_USER_SACCO,
                    (
                        allocation_id,
                        user_id,
                    ),
                )

                if cursor.rowcount == 0:
                    raise ValueError("SACCO allocation was not found.")

                conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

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

    # ========================================================
    # CONNECTION / HELPERS
    # ========================================================

    @staticmethod
    def _dict_cursor(conn):
        import pymysql

        return conn.cursor(pymysql.cursors.DictCursor)

    # ========================================================
    # PASSWORDS
    # ========================================================

    # @staticmethod
    # def verify_password(password, hashed):
    #     try:
    #         return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    #     except (ValueError, TypeError):
    #         return False

    @staticmethod
    def validate_password(password):
        if len(password) < 8:
            return "Password must be at least 8 characters."

        if not any(c.isdigit() for c in password):
            return "Password must include at least one number."

        return None

    # ========================================================
    # USER ID
    # ========================================================

    @classmethod
    def generate_user_id(cls):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:
                cursor.execute(UserQueries.GET_NEXT_USER_NUMBER)
                row = cursor.fetchone()

                last_id = row["last_id"] if row else None

                if not last_id:
                    return "U00001"

                return f"U{int(last_id) + 1:05d}"

        finally:
            conn.close()

    # ========================================================
    # STARTUP DATA
    # ========================================================

    @classmethod
    def load_startup_data(cls):
        """
        Load everything required by User Management
        in one service call.
        """

        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:

                cursor.execute(UserQueries.GET_USERS)
                users = cursor.fetchall()

                cursor.execute(UserQueries.GET_GROUPS)
                groups = cursor.fetchall()

                cursor.execute(UserQueries.GET_PERMISSIONS)
                permissions = cursor.fetchall()

                cursor.execute(UserQueries.GET_GROUP_PERMISSIONS)
                group_permissions = cursor.fetchall()

                return {
                    "users": users,
                    "groups": groups,
                    "perms": permissions,
                    "gp_map": group_permissions,
                }

        finally:
            conn.close()

    # ========================================================
    # USERS
    # ========================================================

    @classmethod
    def get_users(cls):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:
                cursor.execute(UserQueries.GET_USERS)
                return cursor.fetchall()

        finally:
            conn.close()

    @classmethod
    def get_user_by_id(cls, user_id):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:
                cursor.execute(UserQueries.GET_USER_BY_ID, (user_id,))
                return cursor.fetchone()

        finally:
            conn.close()

    @classmethod
    def get_user_by_username(cls, username):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:
                cursor.execute(UserQueries.GET_USER_BY_USERNAME, (username,))
                return cursor.fetchone()

        finally:
            conn.close()

    @classmethod
    def create_user(cls, data):
        """
        Create a new user.

        Default password:
            root

        The user is forced to change it on first login.
        """

        username = data.get("username", "").strip()

        if not username:
            raise ValueError("Username is required.")

        email = data.get("email", "").strip()
        group_id = data.get("group_id")
        sno = data.get("SNo")
        created_by = data.get("created_by")

        user_id = data.get("user_id") or cls.generate_user_id()

        password = data.get("password")

        if password:
            error = cls.validate_password(password)

            if error:
                raise ValueError(error)

            password_hash = cls.hash_password(password)
            must_change_pwd = 0

        else:
            password_hash = cls.hash_password("root")
            must_change_pwd = 1

        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:

                cursor.execute(
                    UserQueries.INSERT_USER,
                    (
                        user_id,
                        username,
                        password_hash,
                        email,
                        data.get("status", "Active"),
                        group_id,
                        sno,
                        created_by,
                        now,
                        now,
                        must_change_pwd,
                    ),
                )

                conn.commit()

                return {
                    "user_id": user_id,
                    "username": username,
                    "must_change_pwd": must_change_pwd,
                }

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    @classmethod
    def update_user(cls, user_id, username, group_id, status):
        if not username.strip():
            raise ValueError("Username cannot be empty.")

        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    UserQueries.UPDATE_USER,
                    (
                        username.strip(),
                        group_id,
                        status,
                        now,
                        user_id,
                    ),
                )

                conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    @classmethod
    def delete_user(cls, user_id):
        """
        Delete user.

        Admin users cannot be deleted.
        """
        conn = get_master_connection()
        try:
            with cls._dict_cursor(conn) as cursor:
                cursor.execute(UserQueries.GET_USER_GROUP, (user_id,))
                group = cursor.fetchone()
                if not group:
                    raise ValueError("User group could not be found.")
                group_name = (group["group_name"] or "").strip()
                if group_name.lower() == "admin":
                    raise ValueError(
                        "Users belonging to the Admin group " "cannot be deleted."
                    )
                cursor.execute(UserQueries.DELETE_USER_SACCOS, (user_id,))
                cursor.execute(UserQueries.DELETE_USER, (user_id,))
                conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    @classmethod
    def get_users_min(cls, group_filter=None):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:

                if group_filter:
                    sql = UserQueries.GET_USERS_MIN.format(
                        where_clause="WHERE g.group_name = %s"
                    )

                    cursor.execute(sql, (group_filter,))

                else:
                    sql = UserQueries.GET_USERS_MIN.format(where_clause="")

                    cursor.execute(sql)

                return cursor.fetchall()

        finally:
            conn.close()

    # ========================================================
    # GROUPS
    # ========================================================

    @classmethod
    def get_groups(cls):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:
                cursor.execute(UserQueries.GET_GROUPS)
                return cursor.fetchall()

        finally:
            conn.close()

    @classmethod
    def get_group_names(cls):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:
                cursor.execute(UserQueries.GET_GROUP_NAMES)

                return [row["group_name"] for row in cursor.fetchall()]

        finally:
            conn.close()

    @classmethod
    def get_group_by_name(cls, group_name):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:
                cursor.execute(UserQueries.GET_GROUP_BY_NAME, (group_name,))

                return cursor.fetchone()

        finally:
            conn.close()

    @classmethod
    def create_group(cls, group_name, description=""):
        group_name = group_name.strip()

        if not group_name:
            raise ValueError("Group name is required.")

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    UserQueries.INSERT_GROUP,
                    (
                        group_name,
                        description.strip(),
                    ),
                )

                conn.commit()

                return cursor.lastrowid

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    @classmethod
    def update_group_description(cls, group_id, description):
        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    UserQueries.UPDATE_GROUP_DESCRIPTION,
                    (
                        description,
                        group_id,
                    ),
                )

                conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    @classmethod
    def delete_group(cls, group_id):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:

                # Check whether users belong to this group
                cursor.execute(
                    """
                    SELECT COUNT(*) AS total
                    FROM users
                    WHERE group_id = %s
                    """,
                    (group_id,),
                )

                result = cursor.fetchone()

                if result and result["total"] > 0:
                    raise ValueError(
                        "This group cannot be deleted because "
                        "users are assigned to it."
                    )

                cursor.execute(
                    UserQueries.DELETE_GROUP_PERMISSIONS_BY_GROUP, (group_id,)
                )

                cursor.execute(UserQueries.DELETE_GROUP, (group_id,))

                conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    # ========================================================
    # PERMISSIONS
    # ========================================================

    @classmethod
    def get_permissions(cls):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:
                cursor.execute(UserQueries.GET_PERMISSIONS)
                return cursor.fetchall()

        finally:
            conn.close()

    @classmethod
    def create_permission(cls, name, ui_key, ui_type, category):
        name = name.strip()
        ui_key = ui_key.strip()
        category = category.strip()

        if not name:
            raise ValueError("Permission name is required.")

        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:

                cursor.execute(
                    UserQueries.INSERT_PERMISSION,
                    (
                        name,
                        ui_key,
                        ui_type,
                        category,
                    ),
                )

                perm_id = cursor.lastrowid

                # Every existing group gets NO by default
                cursor.execute("""
                    SELECT group_id
                    FROM group_s
                    """)

                groups = cursor.fetchall()

                for group in groups:
                    cursor.execute(
                        UserQueries.INSERT_GROUP_PERMISSION,
                        (
                            group["group_id"],
                            perm_id,
                            0,
                        ),
                    )

                conn.commit()

                return perm_id

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    @classmethod
    def delete_permission(cls, perm_name):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:
                cursor.execute(UserQueries.GET_PERMISSION_BY_NAME, (perm_name,))
                permission = cursor.fetchone()
                if not permission:
                    raise ValueError("Permission not found.")

                perm_id = permission["perm_id"]
                cursor.execute(
                    UserQueries.DELETE_GROUP_PERMISSIONS_BY_PERMISSION, (perm_id,)
                )
                cursor.execute(UserQueries.DELETE_PERMISSION, (perm_id,))
                conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    # ========================================================
    # GROUP PERMISSIONS
    # ========================================================

    @classmethod
    def save_group_permissions(cls, groups, permissions):
        """
        groups:
            [
                {
                    "group_id": 1,
                    "description": "..."
                }
            ]

        permissions:
            [
                {
                    "perm_id": 1,
                    "ui_element": "...",
                    "allowed": 1
                }
            ]
        """

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                for group in groups:
                    group_id = group["group_id"]
                    description = group.get("description", "")
                    cursor.execute(
                        UserQueries.UPDATE_GROUP_DESCRIPTION,
                        (
                            description,
                            group_id,
                        ),
                    )

                    for permission in permissions:

                        perm_id = permission["perm_id"]
                        allowed = 1 if permission.get("allowed") else 0

                        ui_element = permission.get("ui_element", "")

                        cursor.execute(
                            UserQueries.UPDATE_PERMISSION_UI_ELEMENT,
                            (
                                ui_element,
                                perm_id,
                            ),
                        )

                        cursor.execute(
                            UserQueries.INSERT_GROUP_PERMISSION,
                            (
                                group_id,
                                perm_id,
                                allowed,
                            ),
                        )

                conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    # ========================================================
    # MEMBERS
    # ========================================================

    @classmethod
    def get_available_members(cls, include_sno=None):
        conn = get_master_connection()

        try:
            with cls._dict_cursor(conn) as cursor:

                if include_sno:
                    cursor.execute(UserQueries.GET_AVAILABLE_MEMBERS, (include_sno,))
                else:
                    cursor.execute(UserQueries.GET_AVAILABLE_MEMBERS_NO_CURRENT)

                return cursor.fetchall()

        finally:
            conn.close()

    # ========================================================
    # EXPORT
    # ========================================================

    @classmethod
    def export_users_csv(cls, path):
        rows = cls.get_users()

        columns = [
            "user_id",
            "username",
            "password_hash",
            "email",
            "status",
            "group_name",
            "SNo",
            "created_at",
            "updated_at",
        ]

        with open(path, "w", newline="", encoding="utf-8") as file:

            writer = csv.writer(file)

            writer.writerow(columns)

            for row in rows:
                writer.writerow([row.get(column, "") for column in columns])

    @staticmethod
    def hash_password(password):
        """
        Generate a bcrypt password hash.
        """
        return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    @staticmethod
    def verify_password(password, hashed):
        """
        Verify a plain password against a bcrypt hash.
        """
        try:
            if not hashed:
                return False

            return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))

        except (ValueError, TypeError):
            return False

    # =========================================================
    # GET USER PROFILE
    # =========================================================

    @staticmethod
    def get_user_profile(user_id):
        """
        Return the profile information for one user.
        """

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute(UserQueries.GET_USER_PROFILE, (user_id,))
                return cursor.fetchone()

        finally:
            conn.close()

    # =========================================================
    # UPDATE USER PROFILE
    # =========================================================

    @staticmethod
    def update_user_profile(user_id, full_name, email):
        """
        Update the current user's profile information.
        """

        full_name = (full_name or "").strip()
        email = (email or "").strip()

        if not full_name:
            raise ValueError("Full name is required.")

        if not email:
            raise ValueError("Email is required.")

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:

                cursor.execute(
                    UserQueries.UPDATE_USER_PROFILE,
                    (
                        full_name,
                        email,
                        user_id,
                    ),
                )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    # =========================================================
    # CHANGE PASSWORD
    # =========================================================

    @staticmethod
    def change_password(user_id, current_password, new_password):
        """
        Change the password of the currently logged-in user.
        """

        current_password = (current_password or "").strip()
        new_password = (new_password or "").strip()

        if not current_password:
            raise ValueError("Current password is required.")

        if not new_password:
            raise ValueError("New password is required.")

        # -----------------------------------------------------
        # Password validation
        # -----------------------------------------------------

        if len(new_password) < 8:
            raise ValueError("Password must be at least 8 characters.")

        if not any(char.isdigit() for char in new_password):
            raise ValueError("Password must contain at least one number.")

        conn = get_master_connection()

        try:
            with conn.cursor() as cursor:

                # Get current password hash
                cursor.execute(UserQueries.GET_USER_PROFILE, (user_id,))

                user = cursor.fetchone()

                if not user:
                    raise ValueError("User not found.")

                password_hash = user["password_hash"]

                # -------------------------------------------------
                # Verify current password
                # -------------------------------------------------

                if not UserService.verify_password(current_password, password_hash):
                    raise ValueError("Current password is incorrect.")

                # -------------------------------------------------
                # Generate new hash
                # -------------------------------------------------

                new_hash = UserService.hash_password(new_password)

                # -------------------------------------------------
                # Update password
                # -------------------------------------------------

                cursor.execute(
                    UserQueries.UPDATE_USER_PASSWORD,
                    (
                        new_hash,
                        user_id,
                    ),
                )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()
