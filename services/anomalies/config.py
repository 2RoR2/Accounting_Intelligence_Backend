"""Senior review thresholds. Every number a check uses is here, so a reviewer can see and tune them in one place."""
from __future__ import annotations

import os
from datetime import date
from decimal import Decimal

# 1. Amount far above a supplier's usual: this bill is more than AMOUNT_RATIO x the median of the supplier's last
#    AMOUNT_HISTORY posted bills before it. Needs AMOUNT_MIN_HISTORY earlier bills, and ignores small bills.
AMOUNT_HISTORY = 10
AMOUNT_MIN_HISTORY = 3
AMOUNT_RATIO = Decimal('3')
AMOUNT_HIGH_RATIO = Decimal('5')       # at or above this multiple the finding is high, otherwise medium
AMOUNT_MIN_VALUE = Decimal('500.00')   # below this a large multiple is still a small sum

# 2. Account used differently from the supplier's history: of the last ACCOUNT_HISTORY posted bills before this one,
#    at least ACCOUNT_MIN_HISTORY exist, one account took ACCOUNT_DOMINANT_SHARE of them, and this bill's account was
#    used on at most ACCOUNT_RARE_SHARE of them.
ACCOUNT_HISTORY = 10
ACCOUNT_MIN_HISTORY = 4
ACCOUNT_DOMINANT_SHARE = 0.75
ACCOUNT_RARE_SHARE = 0.10

# 3. Round-number expense postings: an expense debit of at least ROUND_MIN that is an exact multiple of ROUND_STEP.
ROUND_MIN = Decimal('5000.00')
ROUND_STEP = Decimal('1000')

# 4. Dates. Weekend and public-holiday dates are checked on entries a person keys in (payments, money out, transfers
#    and journals), not on sales and bills, which suppliers and shops date on any day. A bill or invoice whose ledger
#    date is more than DATE_GAP_DAYS from its document date (either way) is also flagged.
WEEKEND_DAYS = {5, 6}                  # Saturday and Sunday (date.weekday())
DATE_GAP_DAYS = 45
DATED_MIN = Decimal('100.00')       # weekend/holiday entries below this (bank charges, small cash) are not raised
DATED_TYPES = {'purchase-payment', 'payment', 'refund', 'purchase-refund', 'money-out', 'money-in', 'bank-transfer',
               'journal-entry', 'manual'}
# Fixed-date national holidays, and Sarawak's confirmed 2026 dates (KNT is in Kuching). Lunar holidays move every
# year and the published calendars disagree on some of them, so they are left out; add any date the company observes
# with SENIOR_REVIEW_HOLIDAYS=YYYY-MM-DD:Name,YYYY-MM-DD:Name (check the state gazette first).
FIXED_HOLIDAYS = {(1, 1): 'New Year', (5, 1): 'Labour Day', (8, 31): 'National Day', (9, 16): 'Malaysia Day',
                  (12, 25): 'Christmas Day'}
DATED_HOLIDAYS = {date(2026, 4, 3): 'Good Friday (Sarawak)', date(2026, 6, 1): 'Hari Gawai (Sarawak)',
                  date(2026, 6, 2): 'Hari Gawai (Sarawak)', date(2026, 7, 22): 'Sarawak Day'}

# 5. Contact balances on the wrong side: a customer we owe money to, or a supplier who owes us, by at least this much.
BALANCE_MIN = Decimal('1.00')

# 6. Same amount paid to the same supplier twice within DUPLICATE_DAYS days (posted payments).
DUPLICATE_DAYS = 14
DUPLICATE_MIN = Decimal('100.00')

# 7. Manual journals on bank, cash or suspense accounts. Bank and cash: accounts behind a bank-account entry, the
#    bank posting account, and asset accounts whose name says bank, cash or petty cash. Suspense: any account whose
#    name says suspense, clearing or unallocated.
BANK_WORDS = ('bank', 'cash', 'petty')
SUSPENSE_WORDS = ('suspense', 'clearing', 'unallocated')

MAX_FINDINGS = 60          # per period, most severe first
INBOX_MAX = 12             # how many go to the AI Inbox


def holidays(environ=None) -> dict[date, str]:
    """Extra holiday dates from SENIOR_REVIEW_HOLIDAYS; a malformed entry is skipped."""
    env = os.environ if environ is None else environ
    found = dict(DATED_HOLIDAYS)
    for part in env.get('SENIOR_REVIEW_HOLIDAYS', '').split(','):
        day, _, name = part.strip().partition(':')
        try:
            found[date.fromisoformat(day)] = name.strip() or 'Public holiday'
        except ValueError:
            continue
    return found


def holiday_name(day: date, extra: dict[date, str]) -> str | None:
    return extra.get(day) or FIXED_HOLIDAYS.get((day.month, day.day))
