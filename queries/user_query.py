# queries/user_query.py

# queries/user_queries.py

"""
All SQL queries related to:
    - Users
    - Groups
    - Permissions
    - Group permissions
    - User/member relationships

This file MUST NOT contain business logic.
"""


class UserQueries:
    """
    SQL queries used by the loan module.

    This file contains SQL only.
    Database connections and business logic belong in LoanService.
    """

    GET_USER_GROUP = """
        SELECT 
            u.user_id,
            u.username,
            g.group_id,
            g.group_name
        FROM users u
        LEFT JOIN group_s g 
            ON u.group_id = g.group_id
        WHERE u.user_id = %s
    """
    # ============================================================
    # USERS FOR SACCO ALLOCATION
    # ============================================================

    GET_USERS_FOR_SACCO_ALLOCATION = """
        SELECT
            u.user_id,
            u.username,
            u.full_name,
            u.email,
            u.status,
            u.role
        FROM users u
        ORDER BY u.username
    """

    SEARCH_USERS_FOR_SACCO_ALLOCATION = """
        SELECT
            u.user_id,
            u.username,
            u.full_name,
            u.email,
            u.status,
            u.role
        FROM users u
        WHERE
            u.username LIKE %s
            OR u.full_name LIKE %s
            OR u.user_id LIKE %s
        ORDER BY u.username
    """

    # ============================================================
    # SACCO LIST
    # ============================================================

    GET_ALL_SACCOS = """
        SELECT
            sacco_id,
            sacco_name,
            database_name,
            prefix,
            entry_fee,
            min_share,
            created_at
        FROM saccos
        ORDER BY sacco_name
    """

    SEARCH_SACCOS = """
        SELECT
            sacco_id,
            sacco_name,
            database_name,
            prefix,
            entry_fee,
            min_share,
            created_at
        FROM saccos
        WHERE
            sacco_name LIKE %s
            OR database_name LIKE %s
            OR prefix LIKE %s
        ORDER BY sacco_name
    """

    # ============================================================
    # USER SACCO ALLOCATIONS
    # ============================================================

    GET_USER_SACCOS = """
        SELECT
            us.id,
            us.user_id,
            us.sacco_id,
            s.sacco_name,
            s.database_name,
            s.prefix,
            s.entry_fee,
            s.min_share
        FROM user_saccos us
        INNER JOIN saccos s
            ON s.sacco_id = us.sacco_id
        WHERE us.user_id = %s
        ORDER BY s.sacco_name
    """

    GET_USER_AVAILABLE_SACCOS = """
        SELECT
            s.sacco_id,
            s.sacco_name,
            s.database_name,
            s.prefix,
            s.entry_fee,
            s.min_share
        FROM saccos s
        WHERE NOT EXISTS (
            SELECT 1
            FROM user_saccos us
            WHERE us.user_id = %s
              AND us.sacco_id = s.sacco_id
        )
        ORDER BY s.sacco_name
    """

    # ============================================================
    # CHECK ALLOCATION
    # ============================================================

    CHECK_USER_SACCO = """
        SELECT id
        FROM user_saccos
        WHERE user_id = %s
          AND sacco_id = %s
        LIMIT 1
    """

    # ============================================================
    # ADD ALLOCATION
    # ============================================================

    INSERT_USER_SACCO = """
        INSERT INTO user_saccos
            (user_id, sacco_id)
        VALUES
            (%s, %s)
    """

    # ============================================================
    # REMOVE ALLOCATION
    # ============================================================

    DELETE_USER_SACCO = """
        DELETE FROM user_saccos
        WHERE id = %s
          AND user_id = %s
    """

    # ============================================================
    # REMOVE BY USER + SACCO
    # ============================================================

    DELETE_USER_SACCO_BY_IDS = """
        DELETE FROM user_saccos
        WHERE user_id = %s
          AND sacco_id = %s
    """
    # ============================================================
    # USER AUTHENTICATION
    # ============================================================

    GET_USER_PASSWORD = """
        SELECT
            password_hash
        FROM users
        WHERE
            username = %s
            OR user_id = %s
        LIMIT 1
    """

    GET_USER_BY_USERNAME = """
        SELECT
            user_id,
            username,
            password_hash
        FROM users
        WHERE username = %s
        LIMIT 1
    """

    GET_USER_BY_ID = """
        SELECT
            user_id,
            username,
            password_hash
        FROM users
        WHERE user_id = %s
        LIMIT 1
    """

    # ============================================================
    # USERS
    # ============================================================

    GET_USERS = """
        SELECT
            u.user_id,
            u.username,
            u.status,
            u.group_id,
            g.group_name
        FROM users u
        LEFT JOIN group_s g
            ON u.group_id = g.group_id
        ORDER BY g.group_name, u.username
    """

    GET_ALL_USERS = """
        SELECT *
        FROM users
        ORDER BY created_at DESC
    """

    GET_USERS_MIN = """
        SELECT
            u.user_id,
            u.username,
            u.status,
            g.group_name
        FROM users u
        LEFT JOIN group_s g
            ON u.group_id = g.group_id
        {where_clause}
        ORDER BY u.username
    """

    GET_NEXT_USER_NUMBER = """
        SELECT
            MAX(
                CAST(
                    SUBSTRING(user_id, 2)
                    AS UNSIGNED
                )
            ) AS last_id
        FROM users
    """

    GET_USER_BY_ID = """
        SELECT
            u.*,
            g.group_name
        FROM users u
        LEFT JOIN group_s g
            ON u.group_id = g.group_id
        WHERE u.user_id = %s
    """

    GET_USER_BY_USERNAME = """
        SELECT
            u.*,
            g.group_name
        FROM users u
        LEFT JOIN group_s g
            ON u.group_id = g.group_id
        WHERE u.username = %s
    """

    INSERT_USER = """
        INSERT INTO users (
            user_id,
            username,
            password_hash,
            email,
            status,
            group_id,
            SNo,
            created_by,
            created_at,
            updated_at,
            must_change_pwd
        )
        VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
    """

    UPDATE_USER = """
        UPDATE users
        SET
            username = %s,
            group_id = %s,
            status = %s,
            updated_at = %s
        WHERE user_id = %s
    """

    DELETE_USER_SACCOS = """
        DELETE FROM user_saccos
        WHERE user_id = %s
    """

    DELETE_USER = """
        DELETE FROM users
        WHERE TRIM(user_id) = %s
    """

    # ============================================================
    # GROUPS
    # ============================================================

    GET_GROUPS = """
        SELECT
            group_id,
            group_name,
            description
        FROM group_s
        ORDER BY group_name
    """

    GET_GROUP_NAMES = """
        SELECT
            group_name
        FROM group_s
        ORDER BY group_name
    """

    GET_GROUP_BY_NAME = """
        SELECT
            group_id,
            group_name,
            description
        FROM group_s
        WHERE group_name = %s
    """

    GET_GROUP_BY_ID = """
        SELECT
            group_id,
            group_name,
            description
        FROM group_s
        WHERE group_id = %s
    """

    INSERT_GROUP = """
        INSERT INTO group_s (
            group_name,
            description
        )
        VALUES (%s, %s)
    """

    UPDATE_GROUP_DESCRIPTION = """
        UPDATE group_s
        SET description = %s
        WHERE group_id = %s
    """

    DELETE_GROUP = """
        DELETE FROM group_s
        WHERE group_id = %s
    """

    # ============================================================
    # PERMISSIONS
    # ============================================================

    GET_PERMISSIONS = """
        SELECT
            perm_id,
            perm_name,
            ui_element,
            action_type,
            category
        FROM permissions
        ORDER BY perm_id
    """

    GET_PERMISSION_BY_NAME = """
        SELECT
            perm_id,
            perm_name,
            ui_element,
            action_type,
            category
        FROM permissions
        WHERE perm_name = %s
    """

    INSERT_PERMISSION = """
        INSERT INTO permissions (
            perm_name,
            ui_element,
            action_type,
            category
        )
        VALUES (%s, %s, %s, %s)
    """

    UPDATE_PERMISSION_UI_ELEMENT = """
        UPDATE permissions
        SET ui_element = %s
        WHERE perm_id = %s
    """

    DELETE_PERMISSION = """
        DELETE FROM permissions
        WHERE perm_id = %s
    """

    # ============================================================
    # GROUP PERMISSIONS
    # ============================================================

    GET_GROUP_PERMISSIONS = """
        SELECT
            group_id,
            perm_id,
            allowed
        FROM group_permissions
    """

    INSERT_GROUP_PERMISSION = """
        INSERT INTO group_permissions (
            group_id,
            perm_id,
            allowed
        )
        VALUES (%s, %s, %s)
        ON DUPLICATE KEY UPDATE
            allowed = VALUES(allowed)
    """

    DELETE_GROUP_PERMISSIONS_BY_PERMISSION = """
        DELETE FROM group_permissions
        WHERE perm_id = %s
    """

    DELETE_GROUP_PERMISSIONS_BY_GROUP = """
        DELETE FROM group_permissions
        WHERE group_id = %s
    """

    # ============================================================
    # MEMBERS
    # ============================================================

    GET_AVAILABLE_MEMBERS = """
        SELECT
            SNo,
            CONCAT(SNo, ' - ', Name) AS label
        FROM memberinfo
        WHERE (
            SNo NOT IN (
                SELECT SNo
                FROM users
                WHERE SNo IS NOT NULL
            )
            OR SNo = %s
        )
        ORDER BY Name
    """

    GET_AVAILABLE_MEMBERS_NO_CURRENT = """
        SELECT
            SNo,
            CONCAT(SNo, ' - ', Name) AS label
        FROM memberinfo
        WHERE SNo NOT IN (
            SELECT SNo
            FROM users
            WHERE SNo IS NOT NULL
        )
        ORDER BY Name
    """

    # ============================================================
    # USER GROUP
    # ============================================================

    GET_USER_GROUP = """
        SELECT
            g.group_id,
            g.group_name
        FROM users u
        INNER JOIN group_s g
            ON u.group_id = g.group_id
        WHERE u.user_id = %s
    """
    # queries/user_queries.py

    GET_USER_PROFILE = """
        SELECT
            user_id,
            username,
            full_name,
            email,
            password_hash,
            must_change_pwd
        FROM users
        WHERE user_id = %s
    """

    UPDATE_USER_PROFILE = """
        UPDATE users
        SET
            full_name = %s,
            email = %s,
            updated_at = NOW()
        WHERE user_id = %s
    """

    UPDATE_USER_PASSWORD = """
        UPDATE users
        SET
            password_hash = %s,
            must_change_pwd = 0,
            updated_at = NOW()
        WHERE user_id = %s
    """
