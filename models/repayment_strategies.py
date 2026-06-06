"""Repayment strategy implementations for loans.

Provides a common interface and several concrete strategies:
- ReducingBalance (amortizing)
- FlatRate (simple flat interest)
- InterestOnly (interest payments, principal at maturity)

NOTE: interest rates in this project are provided as monthly rates (percent per month).
Each strategy exposes generate_schedule(principal, monthly_rate, term_months, start_date=None)
which returns a list of dicts: {period, date, payment, principal, interest, balance}.
"""
from __future__ import annotations

from datetime import date
import calendar
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Dict


def add_months(d: date, months: int) -> date:
    total_month = d.month - 1 + months
    year = d.year + total_month // 12
    month = total_month % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


class RepaymentStrategy:
    """Base interface for repayment strategies."""

    def generate_schedule(self, principal: Decimal, annual_rate: Decimal, term_months: int,
                          start_date: Optional[date] = None) -> List[Dict]:
        raise NotImplementedError


class ReducingBalance(RepaymentStrategy):
    """Standard amortizing (reducing balance) loan.

    Uses annuity formula to compute a fixed monthly payment (unless rate==0).
    """

    def generate_schedule(self, principal: Decimal, monthly_rate: Decimal, term_months: int,
                          start_date: Optional[date] = None) -> List[Dict]:
        P = Decimal(principal)
        n = int(term_months)
        # monthly_rate is percent per month (e.g., 1.5 for 1.5% per month)
        r_month = (Decimal(monthly_rate) / Decimal('100'))
        if start_date is None:
            start_date = date.today()

        # compute monthly payment
        if r_month == 0:
            payment = (P / n).quantize(Decimal('0.01'), ROUND_HALF_UP)
        else:
            # pmt = P * r / (1 - (1+r)**-n)
            denom = (1 + r_month) ** (-n)
            pmt = P * r_month / (1 - denom)
            payment = pmt.quantize(Decimal('0.01'), ROUND_HALF_UP)

        balance = P
        schedule = []
        for i in range(1, n + 1):
            interest = (balance * r_month).quantize(Decimal('0.01'), ROUND_HALF_UP)
            principal_portion = (payment - interest).quantize(Decimal('0.01'), ROUND_HALF_UP)

            # protect against negative principal portion on last period due to rounding
            if principal_portion > balance:
                principal_portion = balance
                payment = (principal_portion + interest).quantize(Decimal('0.01'), ROUND_HALF_UP)

            balance = (balance - principal_portion).quantize(Decimal('0.01'), ROUND_HALF_UP)

            sched_date = add_months(start_date, i - 1)
            schedule.append({
                'period': i,
                'date': sched_date,
                'payment': float(payment),
                'principal': float(principal_portion),
                'interest': float(interest),
                'balance': float(max(balance, Decimal('0.00')))
            })

        # adjust final balance (eliminate rounding drift) by modifying last principal
        if schedule:
            final_balance = Decimal(str(schedule[-1]['balance']))
            if final_balance != Decimal('0.00'):
                # add remaining small amount to last principal
                diff = final_balance
                last = schedule[-1]
                last['principal'] = float(Decimal(str(last['principal'])) + diff)
                last['payment'] = float(Decimal(str(last['payment'])) + diff)
                last['balance'] = 0.0

        return schedule


class FlatRate(RepaymentStrategy):
    """Flat rate loan: interest computed on original principal for full term and spread evenly."""

    def generate_schedule(self, principal: Decimal, monthly_rate: Decimal, term_months: int,
                          start_date: Optional[date] = None) -> List[Dict]:
        P = Decimal(principal)
        n = int(term_months)
        # monthly_rate is percent per month; total interest = principal * monthly_rate * n
        years = Decimal(n) / Decimal('12')
        if start_date is None:
            start_date = date.today()

        total_interest = (P * (Decimal(monthly_rate) / Decimal('100')) * Decimal(n)).quantize(Decimal('0.01'), ROUND_HALF_UP)
        total_payable = (P + total_interest).quantize(Decimal('0.01'), ROUND_HALF_UP)

        monthly = (total_payable / n).quantize(Decimal('0.01'), ROUND_HALF_UP)
        monthly_interest = (total_interest / n).quantize(Decimal('0.01'), ROUND_HALF_UP)
        monthly_principal = (monthly - monthly_interest).quantize(Decimal('0.01'), ROUND_HALF_UP)

        balance = P
        schedule = []
        for i in range(1, n + 1):
            # last payment adjust for rounding
            if i == n:
                principal_portion = float(balance)
                interest = float(monthly_interest)
                payment = float(Decimal(principal_portion) + Decimal(str(interest)))
                balance = Decimal('0.00')
            else:
                principal_portion = float(monthly_principal)
                interest = float(monthly_interest)
                payment = float(monthly)
                balance = (balance - Decimal(str(principal_portion))).quantize(Decimal('0.01'), ROUND_HALF_UP)

            sched_date = add_months(start_date, i - 1)
            schedule.append({
                'period': i,
                'date': sched_date,
                'payment': float(payment),
                'principal': float(principal_portion),
                'interest': float(interest),
                'balance': float(max(balance, Decimal('0.00')))
            })

        return schedule


class InterestOnly(RepaymentStrategy):
    """Interest-only loan: monthly payment is interest; principal repaid at maturity."""

    def generate_schedule(self, principal: Decimal, monthly_rate: Decimal, term_months: int,
                          start_date: Optional[date] = None) -> List[Dict]:
        P = Decimal(principal)
        n = int(term_months)
        # monthly_rate is percent per month
        r_month = (Decimal(monthly_rate) / Decimal('100'))
        if start_date is None:
            start_date = date.today()

        schedule = []
        for i in range(1, n + 1):
            interest = (P * r_month).quantize(Decimal('0.01'), ROUND_HALF_UP)
            if i == n:
                principal_portion = float(P)
                payment = float((P + interest).quantize(Decimal('0.01'), ROUND_HALF_UP))
                balance = Decimal('0.00')
            else:
                principal_portion = 0.0
                payment = float(interest)
                balance = float(P)

            sched_date = add_months(start_date, i - 1)
            schedule.append({
                'period': i,
                'date': sched_date,
                'payment': float(payment),
                'principal': float(principal_portion),
                'interest': float(interest),
                'balance': float(balance if isinstance(balance, Decimal) else Decimal(str(balance)))
            })

        return schedule


def get_strategy(name: str) -> RepaymentStrategy:
    """Factory to map a string identifier to a strategy instance."""
    key = (name or '').strip().lower()
    if key in ('reducing', 'reducing_balance', 'amortizing', 'amortised'):
        return ReducingBalance()
    if key in ('flat', 'flat_rate'):
        return FlatRate()
    if key in ('interest_only', 'interest-only'):
        return InterestOnly()
    # default
    return ReducingBalance()


__all__ = [
    'RepaymentStrategy', 'ReducingBalance', 'FlatRate', 'InterestOnly', 'get_strategy'
]
