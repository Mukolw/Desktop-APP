"""db/ledger_queries.py

SQL query definitions for ledger management and cashbook lookups.
"""


class LedgerQueries:
    # Update existing bank ledger name
    UPDATE_BANK_LEDGER = """
        UPDATE ledgers 
        SET ledger_name = %s 
        WHERE ledger_type = 'Bank' AND ledger_code = %s
    """

    # Fetch max ledger code for Bank category to generate next code
    GET_MAX_BANK_LEDGER_CODE = """
        SELECT MAX(CAST(ledger_code AS UNSIGNED)) AS max_code 
        FROM ledgers 
        WHERE category = 'Bank'
    """

    # Insert corresponding new ledger for bank
    INSERT_BANK_LEDGER = """
        INSERT INTO ledgers (ledger_code, ledger_name, ledger_type, category) 
        VALUES (%s, %s, 'Bank', 'Bank')
    """

    # Get ledger ID by name
    GET_LEDGER_ID_BY_NAME = """
        SELECT ledger_id 
        FROM ledgers 
        WHERE ledger_name = %s 
        LIMIT 1
    """

    # Fetch all ledgers mapping name to id
    GET_ALL_LEDGERS_MAP = """
        SELECT ledger_name, ledger_id 
        FROM ledgers
    """

    # Fetch ledger type by ID
    GET_LEDGER_TYPE_BY_ID = """
        SELECT ledger_type 
        FROM ledgers 
        WHERE ledger_id = %s
    """

    # Fetch ledger type by Name
    GET_LEDGER_TYPE_BY_NAME = """
        SELECT ledger_type 
        FROM ledgers 
        WHERE ledger_name = %s
    """

    # Fetch ordered list of all ledger names
    GET_ALL_LEDGER_NAMES = """
        SELECT ledger_id, ledger_name, category
        FROM ledgers 
        ORDER BY ledger_name ASC
    """

    # Fetch Accounts Receivable company ledgers
    GET_COMPANY_LEDGERS = """
        SELECT ledger_name 
        FROM ledgers 
        WHERE category = 'Accounts Receivable'
        ORDER BY ledger_name ASC
    """

    # Compute debit and credit totals from cashbook
    GET_CASHBOOK_TOTALS = """
        SELECT 
            COALESCE(SUM(
                CASE WHEN debit_ledger_id = %s THEN debit_amount ELSE 0 END
            ), 0) AS total_debit,
            COALESCE(SUM(
                CASE WHEN credit_ledger_id = %s THEN credit_amount ELSE 0 END
            ), 0) AS total_credit
        FROM cashbook
    """
