# queries/user_query.py


class UserQueries:
    """
    SQL queries used by the loan module.

    This file contains SQL only.
    Database connections and business logic belong in LoanService.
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
