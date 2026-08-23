"""bank_service.py

Service layer handling database operations and transaction management for bank management.
"""

from typing import Dict, List, Optional, Tuple
from db_connection_b2k import get_connection
from queries.banks_query import BankQueries
from queries.ledger_query import LedgerQueries


class BankService:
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
    def get_banks(cls, search_text: str = "") -> List[Dict]:
        print("Banks Called")
        search_text = search_text.strip()
        if search_text:
            pattern = f"%{search_text}%"
            return cls._fetch_all(BankQueries.SEARCH_BANKS, (pattern, pattern))
        return cls._fetch_all(BankQueries.GET_ALL_BANKS)

    @classmethod
    def save_bank(
        cls, code: str, name: str, bank_id: Optional[int] = None
    ) -> Tuple[bool, str]:
        name = name.strip()
        code = code.strip()

        if not name:
            return False, "Bank name is required."

        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                if bank_id:  # UPDATE Mode
                    cursor.execute(BankQueries.UPDATE_BANK, (code, name, bank_id))
                    cursor.execute(LedgerQueries.UPDATE_BANK_LEDGER, (name, code))
                    msg = f"Bank '{name}' updated successfully!"
                else:  # INSERT Mode
                    cursor.execute(LedgerQueries.GET_MAX_BANK_LEDGER_CODE)
                    row = cursor.fetchone()

                    max_code = None
                    if row:
                        max_code = (
                            row.get("max_code") if isinstance(row, dict) else row[0]
                        )

                    start_code, end_code = 1, 30
                    next_code = int(max_code) + 1 if max_code else start_code

                    if next_code > end_code:
                        return (
                            False,
                            "No more ledger codes available for Bank category.",
                        )

                    next_code_str = str(next_code)
                    cursor.execute(BankQueries.INSERT_BANK, (next_code_str, name))
                    cursor.execute(
                        LedgerQueries.INSERT_BANK_LEDGER, (next_code_str, name)
                    )
                    msg = f"Bank '{name}' saved successfully with ledger code {next_code}!"

            conn.commit()
            return True, msg
        except Exception as e:
            conn.rollback()
            return False, f"Could not save bank: {str(e)}"
        finally:
            conn.close()
