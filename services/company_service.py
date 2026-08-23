"""company_service.py

Service layer handling database operations and transaction management for companies.
"""

from typing import Dict, List, Optional, Tuple
from db_connection_b2k import get_connection
from queries.company_query import CompanyQueries


class CompanyService:
    @staticmethod
    def _fetch_all(query: str, params: Optional[Tuple] = None) -> List[Dict]:
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(query, params or ())
                rows = cursor.fetchall() or []
                if rows and not isinstance(rows[0], dict):
                    cols = [col[0] for col in cursor.description]
                    return [dict(zip(cols, r)) for r in rows]
                return list(rows)
        finally:
            conn.close()

    @classmethod
    def get_companies(cls, search_text: str = "") -> List[Dict]:
        print("Companies Called")
        search_text = search_text.strip()
        if search_text:
            pattern = f"%{search_text}%"
            return cls._fetch_all(CompanyQueries.SEARCH_COMPANIES, (pattern, pattern))
        return cls._fetch_all(CompanyQueries.GET_ALL_COMPANIES)

    @classmethod
    def save_company(
        cls, name: str, code: str, company_id: Optional[int] = None
    ) -> Tuple[bool, str]:
        name = name.strip()
        code = code.strip()

        if not name or not code:
            return False, "Company name and code are required."

        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                if company_id:
                    cursor.execute(
                        CompanyQueries.UPDATE_COMPANY, (name, code, company_id)
                    )
                    msg = f"Company '{name}' updated successfully!"
                else:
                    cursor.execute(CompanyQueries.INSERT_COMPANY, (name, code))
                    msg = f"Company '{name}' saved successfully!"

                # Execute ledger sync within the same database transaction
                cursor.execute(CompanyQueries.SYNC_COMPANY_LEDGER, (code, name, name))

            conn.commit()
            return True, msg
        except Exception as e:
            conn.rollback()
            return False, f"Could not save company: {str(e)}"
        finally:
            conn.close()
