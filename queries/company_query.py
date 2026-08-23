class CompanyQueries:
    # Fetch all companies ordered by ID
    GET_ALL_COMPANIES = """
        SELECT no, comp_name, comp_code 
        FROM companies 
        ORDER BY no ASC
    """

    # Search companies by name or code
    SEARCH_COMPANIES = """
        SELECT no, comp_name, comp_code 
        FROM companies 
        WHERE comp_name LIKE %s OR comp_code LIKE %s
        ORDER BY no ASC
    """

    # Insert a new company
    INSERT_COMPANY = """
        INSERT INTO companies (comp_name, comp_code) 
        VALUES (%s, %s)
    """

    # Update an existing company
    UPDATE_COMPANY = """
        UPDATE companies 
        SET comp_name = %s, comp_code = %s 
        WHERE no = %s
    """

    # Synchronize ledger account entry on save/update
    SYNC_COMPANY_LEDGER = """
        INSERT INTO ledgers (ledger_code, ledger_name, ledger_type, category)
        VALUES (%s, %s, 'Company', 'Accounts Receivable')
        ON DUPLICATE KEY UPDATE 
            ledger_name = %s, 
            ledger_type = 'Company', 
            category = 'Accounts Receivable'
    """
