"""services/ledger_service.py

Service layer handling ledger logic, caching, and database interaction.
"""

from decimal import Decimal
from typing import Dict, List, Optional, Union
import pymysql.cursors

from queries.ledger_query import LedgerQueries
from db_connection_b2k import get_connection


class LedgerService:
    _company_ledger_cache: Optional[List[str]] = None

    @staticmethod
    def get_ledger_id(conn, ledger_name: str) -> Optional[int]:
        """Retrieve ledger ID by name."""
        if not ledger_name:
            return None

        ledger_name = ledger_name.strip()
        with conn.cursor() as c:
            c.execute(LedgerQueries.GET_LEDGER_ID_BY_NAME, (ledger_name,))
            row = c.fetchone()
            if not row:
                return None
            return row["ledger_id"] if isinstance(row, dict) else row[0]

    @staticmethod
    def load_ledgers_map(conn) -> Dict[str, int]:
        """Fetch dictionary mapping ledger_name to ledger_id."""
        with conn.cursor() as cur:
            cur.execute(LedgerQueries.GET_ALL_LEDGERS_MAP)
            rows = cur.fetchall() or []
            return {
                (r["ledger_name"] if isinstance(r, dict) else r[0]): (
                    r["ledger_id"] if isinstance(r, dict) else r[1]
                )
                for r in rows
            }

    @staticmethod
    def load_ledgers(conn) -> List[str]:
        """Load ordered list of all ledger names."""
        print("Ledgers Called")
        with conn.cursor() as c:
            c.execute(LedgerQueries.GET_ALL_LEDGER_NAMES)
            rows = c.fetchall() or []
            return [r["ledger_name"] if isinstance(r, dict) else r[0] for r in rows]

    @staticmethod
    def load_Payment_ledgers(conn):
        """Load all ledgers with ID, name and category."""

        print("Ledgers Called")

        with conn.cursor() as c:
            c.execute(LedgerQueries.GET_ALL_LEDGER_NAMES)
            rows = c.fetchall() or []
            return rows

    @staticmethod
    def get_ledger_type(identifier: Union[int, str]) -> Optional[str]:
        """Retrieve the normalized ledger_type for a ledger ID or ledger name."""
        conn = get_connection()
        try:
            with conn.cursor() as c:
                try:
                    if isinstance(identifier, int) or (
                        isinstance(identifier, str) and identifier.isdigit()
                    ):
                        c.execute(
                            LedgerQueries.GET_LEDGER_TYPE_BY_ID, (int(identifier),)
                        )
                    else:
                        c.execute(LedgerQueries.GET_LEDGER_TYPE_BY_NAME, (identifier,))
                except Exception:
                    c.execute(LedgerQueries.GET_LEDGER_TYPE_BY_NAME, (identifier,))

                row = c.fetchone()
                if not row:
                    return None

                ledger_type = row["ledger_type"] if isinstance(row, dict) else row[0]
                return str(ledger_type).strip().lower() if ledger_type else None
        finally:
            conn.close()

    @staticmethod
    def get_ledger_balance(ledger_id: int) -> Decimal:
        """Compute current balance for a ledger from cashbook.

        Normalizes return value to always return a positive available balance.
        """
        conn = get_connection()
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as c:
                c.execute(LedgerQueries.GET_CASHBOOK_TOTALS, (ledger_id, ledger_id))
                row = c.fetchone() or {}
                total_debit = Decimal(str(row.get("total_debit") or 0))
                total_credit = Decimal(str(row.get("total_credit") or 0))

            ledger_type = LedgerService.get_ledger_type(ledger_id)

            if ledger_type in ("asset", "expense", "cash", "bank", "debtor"):
                balance = total_debit - total_credit
            elif ledger_type in (
                "liability",
                "equity",
                "income",
                "creditor",
                "suspense",
            ):
                balance = total_credit - total_debit
            else:
                balance = total_debit - total_credit

            return max(balance, Decimal("0.00"))
        finally:
            conn.close()

    @staticmethod
    def load_company_ledgers(conn, force_refresh: bool = False) -> List[str]:
        print("--- Company ledgers CALLED ---")
        """Fetch Accounts Receivable company ledgers with class-level caching."""
        if LedgerService._company_ledger_cache is None or force_refresh:
            with conn.cursor(pymysql.cursors.DictCursor) as cursor:
                cursor.execute(LedgerQueries.GET_COMPANY_LEDGERS)
                rows = cursor.fetchall() or []
                LedgerService._company_ledger_cache = [r["ledger_name"] for r in rows]

        return LedgerService._company_ledger_cache

    @staticmethod
    def clear_company_ledger_cache() -> None:
        """Clear the cached company ledgers."""
        LedgerService._company_ledger_cache = None
