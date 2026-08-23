import uuid
from decimal import Decimal

from db_connection_b2k import get_connection
from queries.journal_queries import JournalQueries
from services.posting_service import post_double_entry
from services.ledger_service import LedgerService


class JournalService:

    @staticmethod
    def get_journals_by_date(conn, from_date, to_date):
        with conn.cursor() as cursor:
            cursor.execute(JournalQueries.GET_JOURNALS_BY_DATE, (from_date, to_date))
            return cursor.fetchall() or []

    @staticmethod
    def get_entries_by_journal(conn, journal_id):
        with conn.cursor() as cursor:
            cursor.execute(JournalQueries.GET_ENTRIES_BY_JOURNAL, (journal_id,))
            return cursor.fetchall() or []

    @staticmethod
    def get_entries_by_date(conn, from_date, to_date):
        with conn.cursor() as cursor:
            cursor.execute(JournalQueries.GET_ENTRIES_BY_DATE, (from_date, to_date))
            return cursor.fetchall() or []

    '''@staticmethod
    def save_journal(
        journal_date,
        description,
        posted_by,
        entries,
    ):
        """
        Save a complete journal and post the resulting
        double-entry transactions.

        `entries` is a list of dictionaries containing:
            ledger_name
            member_no
            description
            debit
            credit
            folio_no
            narration
        """

        conn = get_connection()

        try:
            with conn.cursor() as cursor:

                # -------------------------------------------------
                # 1. Generate journal ID
                # -------------------------------------------------
                cursor.execute(JournalQueries.GET_JOURNAL_ID)
                row = cursor.fetchone()

                if isinstance(row, dict):
                    journal_id = row["next_id"]
                else:
                    journal_id = row[0]

                # -------------------------------------------------
                # 2. Generate journal code
                # -------------------------------------------------
                journal_code = f"JRN-{uuid.uuid4().hex[:8].upper()}"

                # -------------------------------------------------
                # 3. Insert journal header
                # -------------------------------------------------
                cursor.execute(
                    JournalQueries.INSERT_JOURNAL,
                    (
                        journal_id,
                        journal_code,
                        journal_date,
                        description,
                        posted_by,
                    ),
                )

                total_debit = Decimal("0.00")
                total_credit = Decimal("0.00")

                saved_entries = []

                # -------------------------------------------------
                # 4. Insert journal entries
                # -------------------------------------------------
                for index, entry in enumerate(entries, start=1):

                    ledger_name = (entry.get("ledger_name") or "").strip()

                    if not ledger_name:
                        continue

                    debit = Decimal(str(entry.get("debit") or "0"))

                    credit = Decimal(str(entry.get("credit") or "0"))

                    member_no = entry.get("member_no")
                    entry_description = (entry.get("description") or "").strip()

                    folio_no = (entry.get("folio_no") or "").strip()

                    narration = (entry.get("narration") or description).strip()

                    # ---------------------------------------------
                    # Validate amount
                    # ---------------------------------------------
                    if debit == 0 and credit == 0:
                        continue

                    if debit > 0 and credit > 0:
                        raise ValueError(
                            f"Row {index}: " "Cannot have both debit and credit."
                        )

                    # ---------------------------------------------
                    # Get ledger
                    # ---------------------------------------------
                    ledger_id = LedgerService.get_ledger_id(
                        conn,
                        ledger_name,
                    )

                    if not ledger_id:
                        raise ValueError(
                            f"Row {index}: " f"Ledger '{ledger_name}' not found."
                        )

                    # ---------------------------------------------
                    # Get ledger type
                    # ---------------------------------------------
                    ledger_type = LedgerService.get_ledger_type(
                        conn,
                        ledger_name,
                    )

                    ledger_type = str(ledger_type or "").strip().lower()

                    # ---------------------------------------------
                    # Bank / cash folio validation
                    # ---------------------------------------------
                    if ledger_type == "bank" and not folio_no:
                        raise ValueError(
                            f"Row {index}: "
                            "Folio Number is required for "
                            "BANK ledger accounts."
                        )

                    if ledger_name.upper() == "PETTY CASH" and not folio_no:
                        raise ValueError(
                            f"Row {index}: "
                            "Folio Number is required for "
                            "'PETTY CASH'."
                        )

                    # ---------------------------------------------
                    # Insert journal line
                    # ---------------------------------------------
                    cursor.execute(
                        JournalQueries.INSERT_JOURNAL_ENTRY,
                        (
                            journal_id,
                            ledger_id,
                            member_no,
                            entry_description,
                            debit,
                            credit,
                            folio_no,
                            narration,
                        ),
                    )

                    total_debit += debit
                    total_credit += credit

                    saved_entries.append(
                        {
                            "ledger_id": ledger_id,
                            "ledger_name": ledger_name,
                            "member_no": member_no,
                            "description": entry_description,
                            "debit": debit,
                            "credit": credit,
                            "folio_no": folio_no,
                            "narration": narration,
                        }
                    )

                # -------------------------------------------------
                # 5. Validate journal balance
                # -------------------------------------------------
                if total_debit != total_credit:
                    raise ValueError(
                        "Unbalanced journal: "
                        f"Debit {total_debit} != "
                        f"Credit {total_credit}"
                    )

                if not saved_entries:
                    raise ValueError("No valid journal entries were provided.")

                # -------------------------------------------------
                # 6. Post double entry
                # -------------------------------------------------
                post_double_entry(
                    conn=conn,
                    tx_date=journal_date,
                    source_table="Journal",
                    source_id=journal_id,
                    entries=saved_entries,
                    narration=description,
                )

                # -------------------------------------------------
                # 7. Commit everything together
                # -------------------------------------------------
                conn.commit()

                return {
                    "journal_id": journal_id,
                    "journal_code": journal_code,
                    "total_debit": total_debit,
                    "total_credit": total_credit,
                    "entries": len(saved_entries),
                }

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()
'''

    @staticmethod
    def save_journal(
        journal_date,
        journal_description,
        posted_by,
        entries,
    ):
        conn = get_connection()

        try:
            with conn.cursor() as cursor:

                # -------------------------
                # Journal ID
                # -------------------------
                cursor.execute(JournalQueries.GET_NEXT_JOURNAL_ID)

                result = cursor.fetchone()

                journal_id = (
                    result["next_id"] if isinstance(result, dict) else result[0]
                )

                # -------------------------
                # Journal code
                # -------------------------
                journal_code = f"JRN-{uuid.uuid4().hex[:8].upper()}"

                # -------------------------
                # Journal header
                # -------------------------
                cursor.execute(
                    JournalQueries.INSERT_JOURNAL,
                    (
                        journal_id,
                        journal_code,
                        journal_date,
                        journal_description,
                        posted_by,
                    ),
                )

                total_debit = Decimal("0")
                total_credit = Decimal("0")

                saved_entries = []

                # -------------------------
                # Journal lines
                # -------------------------
                for entry in entries:

                    ledger_name = entry["ledger_name"].strip()

                    debit = Decimal(str(entry.get("debit") or "0"))

                    credit = Decimal(str(entry.get("credit") or "0"))

                    ledger_id = LedgerService.get_ledger_id(conn, ledger_name)

                    if not ledger_id:
                        raise ValueError(f"Ledger '{ledger_name}' " "does not exist.")

                    cursor.execute(
                        JournalQueries.INSERT_JOURNAL_ENTRY,
                        (
                            journal_id,
                            ledger_id,
                            entry.get("member_no"),
                            entry.get("description"),
                            debit,
                            credit,
                            entry.get("folio_no"),
                            entry.get("narration"),
                        ),
                    )

                    total_debit += debit
                    total_credit += credit

                    saved_entries.append(
                        {
                            **entry,
                            "ledger_id": ledger_id,
                            "debit": debit,
                            "credit": credit,
                        }
                    )

                # -------------------------
                # Balance check
                # -------------------------
                if total_debit != total_credit:
                    raise ValueError(
                        f"Unbalanced journal. "
                        f"Debit: {total_debit:,.2f}, "
                        f"Credit: {total_credit:,.2f}"
                    )

                # -------------------------
                # Post cashbook
                # -------------------------
                JournalService._post_cashbook(
                    conn,
                    journal_date,
                    journal_id,
                    journal_description,
                    saved_entries,
                )

                conn.commit()

                return {
                    "journal_id": journal_id,
                    "journal_code": journal_code,
                    "entries": len(saved_entries),
                    "total_debit": total_debit,
                    "total_credit": total_credit,
                }

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    @staticmethod
    def _post_cashbook(
        conn,
        journal_date,
        journal_id,
        description,
        entries,
    ):
        """
        Post a balanced journal containing multiple debit and/or credit lines
        into the cashbook as double-entry transactions.

        Example:

            Office Expense       Dr   500
            Transport Expense    Dr   300
            Stationery Expense   Dr   200
            Cash                 Cr 1,000

        This becomes:

            Office Expense       Dr 500 / Cash Cr 500
            Transport Expense    Dr 300 / Cash Cr 300
            Stationery Expense   Dr 200 / Cash Cr 200
        """

        # ---------------------------------------------------------
        # Separate debit and credit lines
        # ---------------------------------------------------------

        debits = [
            {
                **entry,
                "remaining": Decimal(str(entry.get("debit") or "0")),
            }
            for entry in entries
            if Decimal(str(entry.get("debit") or "0")) > 0
        ]

        credits = [
            {
                **entry,
                "remaining": Decimal(str(entry.get("credit") or "0")),
            }
            for entry in entries
            if Decimal(str(entry.get("credit") or "0")) > 0
        ]

        # ---------------------------------------------------------
        # Validate that we have both sides
        # ---------------------------------------------------------

        if not debits:
            raise ValueError("Journal has no debit entries.")

        if not credits:
            raise ValueError("Journal has no credit entries.")

        # ---------------------------------------------------------
        # Calculate totals
        # ---------------------------------------------------------

        total_debit = sum(
            (entry["remaining"] for entry in debits),
            Decimal("0"),
        )

        total_credit = sum(
            (entry["remaining"] for entry in credits),
            Decimal("0"),
        )

        # ---------------------------------------------------------
        # Journal must balance
        # ---------------------------------------------------------

        if total_debit != total_credit:
            raise ValueError(
                f"Cannot post unbalanced journal.\n"
                f"Total Debit: {total_debit:,.2f}\n"
                f"Total Credit: {total_credit:,.2f}"
            )

        # ---------------------------------------------------------
        # Match debit lines against credit lines
        # ---------------------------------------------------------

        debit_index = 0
        credit_index = 0

        while debit_index < len(debits) and credit_index < len(credits):

            debit = debits[debit_index]
            credit = credits[credit_index]

            debit_remaining = debit["remaining"]
            credit_remaining = credit["remaining"]

            # Amount to post for this double-entry transaction
            amount = min(debit_remaining, credit_remaining)

            if amount <= 0:
                break

            # -----------------------------------------------------
            # Post the double-entry transaction
            # -----------------------------------------------------

            post_double_entry(
                conn=conn,
                date=journal_date,
                amount=amount,
                debit_ledger=debit["ledger_id"],
                credit_ledger=credit["ledger_id"],
                source_table="Journal",
                source_id=journal_id,
                description=description,
                folio_no=(debit.get("folio_no") or credit.get("folio_no")),
                member_no=(debit.get("member_no") or credit.get("member_no")),
                remarks="Posted from Journal",
            )

            # -----------------------------------------------------
            # Reduce remaining amounts
            # -----------------------------------------------------

            debit["remaining"] -= amount
            credit["remaining"] -= amount

            # -----------------------------------------------------
            # Move to next debit line when exhausted
            # -----------------------------------------------------

            if debit["remaining"] == 0:
                debit_index += 1

            # -----------------------------------------------------
            # Move to next credit line when exhausted
            # -----------------------------------------------------

            if credit["remaining"] == 0:
                credit_index += 1

        # ---------------------------------------------------------
        # Final validation
        # ---------------------------------------------------------

        if debit_index != len(debits):
            raise ValueError("Failed to completely allocate debit entries.")

        if credit_index != len(credits):
            raise ValueError("Failed to completely allocate credit entries.")
