"""member_queries.py

SQL queries for member operations.
"""


class MemberQueries:
    # Fetch active/non-dormant members list
    GET_ACTIVE_MEMBERS = """
        SELECT sno, name 
        FROM memberinfo 
        WHERE LOWER(status) NOT IN ('closed', 'dormant')
        ORDER BY name
    """

    # Fetch a single member record by SNO
    GET_MEMBER_BY_SNO = """
        SELECT 
            sno, name, national_id, phone, email, payroll, account_type,
            account_date, monthly_contribution, maturity_date, status,
            company_name, company_code
        FROM memberinfo
        WHERE sno = %s AND LOWER(status) != 'closed'
        LIMIT 1
    """

    # Fetch next of kin list for a given member
    GET_NEXT_OF_KIN_BY_SNO = """
        SELECT kin_id, kin_name, relationship, id_cert, phone, age, address, percentage
        FROM next_of_kin
        WHERE sno = %s
        ORDER BY kin_id
    """

    UPDATE_MEMBER_PAYROLL = """
        UPDATE memberinfo
        SET payroll = %s
        WHERE sno = %s
    """

    # Fetch member status
    GET_MEMBER_STATUS = """
        SELECT status 
        FROM memberinfo 
        WHERE sno = %s
        LIMIT 1
    """

    # Sum share capital contributions
    GET_MEMBER_SHARE_CAPITAL = """
        SELECT COALESCE(SUM(amount), 0) AS shares
        FROM contributions
        WHERE sno = %s AND description = 'Share Capital'
    """

    # Search members by keyword
    SEARCH_MEMBERS = """
        SELECT
            sno,
            name,
            national_id,
            phone,
            email,
            status
        FROM memberinfo
        WHERE
            sno LIKE %s
            OR name LIKE %s
            OR national_id LIKE %s
        ORDER BY name
        LIMIT 100
    """

    # Prefix lookup for database master table
    GET_SACCO_PREFIX = """
        SELECT prefix 
        FROM saccos 
        WHERE database_name = %s
        LIMIT 1
    """

    # Max numeric sequence lookup for member SNO generation
    GET_MAX_MEMBER_SNO_SEQ = """
        SELECT MAX(CAST(SUBSTRING(sno, %s) AS UNSIGNED)) AS max_no
        FROM memberinfo
        WHERE sno LIKE %s
    """

    # Fetch company and payroll details by member name
    GET_COMPANY_PAYROLL_BY_NAME = """
        SELECT company_name, payroll 
        FROM memberinfo 
        WHERE name = %s 
        LIMIT 1
    """

    # Fetch next of kin list for member SNO
    GET_NEXT_OF_KIN_BY_SNO = """
        SELECT kin_id, sno, kin_name, id_cert, Relationship, Phone, percentage, Address
        FROM next_of_kin
        WHERE SNo = %s
        ORDER BY kin_id
    """

    # Insert new next of kin
    INSERT_NEXT_OF_KIN = """
        INSERT INTO next_of_kin (sno, kin_name, Relationship, Phone, id_cert, percentage, Address)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """

    # Update existing next of kin
    UPDATE_NEXT_OF_KIN = """
        UPDATE next_of_kin 
        SET kin_name = %s, Relationship = %s, Phone = %s, id_cert = %s, percentage = %s, Address = %s
        WHERE kin_id = %s
    """

    # Delete next of kin by Kin_ID
    DELETE_NEXT_OF_KIN = """
        DELETE FROM next_of_kin 
        WHERE kin_id = %s
    """
