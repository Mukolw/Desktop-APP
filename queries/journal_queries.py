class JournalQueries:

    GET_JOURNALS_BY_DATE = """
        SELECT
            journal_id,
            journal_code,
            journal_date,
            description
        FROM journals
        WHERE journal_date BETWEEN %s AND %s
        ORDER BY journal_date DESC
    """

    GET_ENTRIES_BY_JOURNAL = """
        SELECT
            je.entry_id,
            j.journal_code,
            l.ledger_name,
            je.member_no,
            je.description,
            je.debit,
            je.credit,
            je.folio_no
        FROM journal_entries je
        LEFT JOIN ledgers l
            ON je.ledger_id = l.ledger_id
        LEFT JOIN journals j
            ON je.journal_id = j.journal_id
        WHERE je.journal_id = %s
        ORDER BY je.entry_id
    """

    GET_ENTRIES_BY_DATE = """
        SELECT
            je.entry_id,
            j.journal_code,
            l.ledger_name,
            je.member_no,
            je.description,
            je.debit,
            je.credit,
            je.folio_no
        FROM journal_entries je
        LEFT JOIN ledgers l
            ON je.ledger_id = l.ledger_id
        LEFT JOIN journals j
            ON je.journal_id = j.journal_id
        WHERE j.journal_date BETWEEN %s AND %s
        ORDER BY j.journal_date DESC, je.entry_id
    """

    GET_NEXT_JOURNAL_ID = """
        SELECT COALESCE(MAX(journal_id), 0) + 1 AS next_id
        FROM journals
    """

    INSERT_JOURNAL = """
        INSERT INTO journals (
            journal_id,
            journal_code,
            journal_date,
            description,
            posted_by
        )
        VALUES (%s, %s, %s, %s, %s)
    """

    INSERT_JOURNAL_ENTRY = """
        INSERT INTO journal_entries (
            journal_id,
            ledger_id,
            member_no,
            description,
            debit,
            credit,
            folio_no,
            narration
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    """
