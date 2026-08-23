class BankQueries:
    # Fetch all banks ordered by ID
    GET_ALL_BANKS = """
        SELECT Bank_id, Bank_Code, Bank_Name 
        FROM banks 
        ORDER BY Bank_id ASC
    """

    # Search banks by name or code
    SEARCH_BANKS = """
        SELECT Bank_id, Bank_Code, Bank_Name 
        FROM banks 
        WHERE Bank_Name LIKE %s OR Bank_Code LIKE %s
        ORDER BY Bank_id ASC
    """

    # Insert new bank record
    INSERT_BANK = """
        INSERT INTO banks (Bank_Code, Bank_Name) 
        VALUES (%s, %s)
    """

    # Update existing bank record
    UPDATE_BANK = """
        UPDATE banks 
        SET Bank_Code = %s, Bank_Name = %s 
        WHERE Bank_id = %s
    """
