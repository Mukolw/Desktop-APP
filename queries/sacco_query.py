class SaccoQueries:

    # Prefix lookup for database master table
    GET_SACCO_PREFIX = """
        SELECT prefix 
        FROM saccos 
        WHERE database_name = %s
        LIMIT 1
    """
