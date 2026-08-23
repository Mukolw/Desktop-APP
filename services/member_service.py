"""member_service.py

Service layer for member-related database operations.
"""
import traceback
from typing import Dict, List, Optional, Tuple, Union
from db_connection_b2k import (
    get_connection,
    get_current_database,
    get_master_connection,
)
from queries.member_query import MemberQueries


class MemberService:
    # ============================================================
    # INTERNAL DB CONNECTION HELPERS
    # ============================================================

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

    @staticmethod
    def _fetch_one(query: str, params: Optional[Tuple] = None) -> Optional[Dict]:
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(query, params or ())
                row = cursor.fetchone()
                if not row:
                    return None
                if not isinstance(row, dict):
                    cols = [col[0] for col in cursor.description]
                    return dict(zip(cols, row))
                return row
        finally:
            conn.close()

    @staticmethod
    def _execute(query: str, params: Optional[Tuple] = None) -> int:
        """Executes INSERT, UPDATE, or DELETE statements with automatic rollback."""
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(query, params or ())
                affected_rows = cursor.rowcount
            conn.commit()
            return affected_rows
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ============================================================
    # MEMBER & COMPANY DETAILS
    # ============================================================

    @classmethod
    def get_company_payroll_for_member(cls, name: str) -> Tuple[str, str]:
        """Returns tuple of (company_name, payroll_no) for a given member name."""
        if not name:
            return "Unknown", ""

        row = cls._fetch_one(MemberQueries.GET_COMPANY_PAYROLL_BY_NAME, (name,))
        if not row:
            return "Unknown", ""

        company = row.get("company_name") or "Unknown"
        payroll = row.get("payroll") or ""
        return company, payroll

    # ============================================================
    # NEXT OF KIN CRUD OPERATIONS
    # ============================================================

    @classmethod
    def get_next_of_kin(cls, member_sno: str) -> List[Dict]:
        """Fetches list of next-of-kin records for a given member SNO."""
        if not member_sno:
            return []
        return cls._fetch_all(MemberQueries.GET_NEXT_OF_KIN_BY_SNO, (member_sno,))

    @classmethod
    def save_next_of_kin(
        cls,
        member_sno: str,
        name: str,
        relationship: str,
        phone: str,
        id_number: str,
        percentage: float,
        address: str = "",
    ) -> bool:
        """Inserts a new next of kin record into the database."""
        if not member_sno or not name:
            return False

        affected = cls._execute(
            MemberQueries.INSERT_NEXT_OF_KIN,
            (member_sno, name, relationship, phone, id_number, percentage, address),
        )
        return affected > 0

    @classmethod
    def update_next_of_kin(
        cls,
        kin_id: int,
        name: str,
        relationship: str,
        phone: str,
        id_number: str,
        percentage: float,
        address: str = "",
    ) -> bool:
        """Updates an existing next-of-kin record by Kin_ID."""
        if not kin_id:
            return False

        affected = cls._execute(
            MemberQueries.UPDATE_NEXT_OF_KIN,
            (name, relationship, phone, id_number, percentage, address, kin_id),
        )
        return affected > 0

    @classmethod
    def delete_next_of_kin(cls, kin_id: int) -> bool:
        """Deletes a next-of-kin record by Kin_ID."""
        if not kin_id:
            return False

        affected = cls._execute(MemberQueries.DELETE_NEXT_OF_KIN, (kin_id,))
        return affected > 0

    # ============================================================
    # INTERNAL DB CONNECTION HELPERS
    # ============================================================

    # ============================================================
    # MEMBER READ OPERATIONS
    # ============================================================

    @classmethod
    def get_members(cls, as_tuples: bool = False) -> Union[List[Dict], List[Tuple]]:
        """Return all active members."""
        print("--- GET_MEMBERS CALLED FROM ---")
        traceback.print_stack(limit=3)
        rows = cls._fetch_all(MemberQueries.GET_ACTIVE_MEMBERS)
        if as_tuples:
            return [(r["sno"], r["name"]) for r in rows]
        return rows

    @classmethod
    def get_member_by_sno(cls, sno: str) -> Optional[Dict]:
        print("--- GET_MEMBER_by sno CALLED FROM ---")
        traceback.print_stack(limit=3)
        """Return full single member details by SNO."""
        if not sno:
            return None
        return cls._fetch_one(MemberQueries.GET_MEMBER_BY_SNO, (sno,))

    @classmethod
    def get_next_of_kin_by_member(cls, sno: str) -> List[Dict]:
        """Return next-of-kin list for a given member SNO."""
        if not sno:
            return []
        return cls._fetch_all(MemberQueries.GET_NEXT_OF_KIN_BY_SNO, (sno,))

    @classmethod
    def get_member_status_and_shares(cls, sno: str) -> Dict[str, Union[str, float]]:
        """Return member status and calculated Share Capital balance."""
        if not sno:
            return {"status": None, "shares": 0.0}

        status_row = cls._fetch_one(MemberQueries.GET_MEMBER_STATUS, (sno,))
        shares_row = cls._fetch_one(MemberQueries.GET_MEMBER_SHARE_CAPITAL, (sno,))

        status = status_row.get("status") if status_row else None
        shares = shares_row.get("shares", 0.0) if shares_row else 0.0

        return {"status": status, "shares": float(shares)}

    @classmethod
    def search_members(cls, keyword: str) -> List[Dict]:
        """Search active/inactive members by keyword against SNO, Name, or National ID."""
        keyword = (keyword or "").strip()
        if not keyword:
            return []

        search_pattern = f"%{keyword}%"
        return cls._fetch_all(
            MemberQueries.SEARCH_MEMBERS,
            (search_pattern, search_pattern, search_pattern),
        )

    # ============================================================
    # IDENTIFIER GENERATION LOGIC
    # ============================================================

    @classmethod
    def generate_new_member_sno(cls) -> str:
        """Dynamically generate the next SNO for a new member record."""
        current_db = get_current_database()

        # 1. Fetch prefix from Master Database
        master_conn = get_master_connection()
        try:
            with master_conn.cursor() as cursor:
                cursor.execute(MemberQueries.GET_SACCO_PREFIX, (current_db,))
                row = cursor.fetchone()
                if not row:
                    raise ValueError(f"Prefix not found for SACCO '{current_db}'")

                prefix = (
                    row["prefix"].strip().upper()
                    if isinstance(row, dict)
                    else row[0].strip().upper()
                )
        finally:
            master_conn.close()

        # 2. Extract max numeric sequence from Current SACCO DB
        row = cls._fetch_one(
            MemberQueries.GET_MAX_MEMBER_SNO_SEQ,
            (len(prefix) + 1, f"{prefix}%"),
        )

        last_number = 0
        if row and row.get("max_no") is not None:
            last_number = int(row["max_no"])

        new_number = last_number + 1
        return f"{prefix}{new_number:03d}"
