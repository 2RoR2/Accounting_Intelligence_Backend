"""Sign-in slots for the world, and the one function that turns a slot into an email address (DATA-02).

Nothing in the world carries an address. Suppliers, customers and sign-ins are named by slots such as
``co3-sup-012`` or ``co3-acct-2``. ``address_for`` turns a slot into an address at the moment it is needed
(5.14, the address plan):

- with a roster, a list of team inboxes kept outside the repository, the slot becomes a plus-address on
  one of them: ``name+co3-sup-012@...``. The inbox is chosen by rendezvous hashing on the owner, so the same roster
  always gives the same address whatever order it is listed in, and every login of one person (the
  accounting firm's staff hold a login in several client companies) lands in that person's one inbox;
- with no roster, as in tests and dry runs, the slot becomes an address on a reserved test domain
  (RFC 2606 and RFC 6761), which no mail provider delivers and the mail sender refuses (MAIL-01).

Reading the roster from a file or an environment variable is DATA-05's job; this module only takes the
list it is given and never prints it.
"""
from __future__ import annotations

import hashlib
import random
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ai.synthetic.world.profiles import (
    FAMILY_NAMES,
    FIRM_CODE,
    GIVEN_NAMES,
    PROFILE_BY_CODE,
    derive_seed,
)

# The domain used when no roster is given. ``.test`` is reserved for testing (RFC 6761).
RESERVED_DOMAIN = 'world.test'
RESERVED_DOMAINS = frozenset({'example.com', 'example.net', 'example.org'})
RESERVED_TLDS = ('.test', '.example', '.invalid', '.localhost')

# Both are used with ``fullmatch``: with ``match``, ``$`` also matches before a final newline.
SLOT = re.compile(r'[a-z0-9]+(?:[-_.][a-z0-9]+)*')  # the same pattern as world_truth.SLOT_PATTERN
# A plain inbox: dot-separated words before the @ (no leading, trailing or doubled dot), and two or more
# domain labels that neither start nor end with "-".
_LABEL = r'[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?'
INBOX = re.compile(rf'([A-Za-z0-9_+-]+(?:\.[A-Za-z0-9_+-]+)*)@({_LABEL}(?:\.{_LABEL})+)')
LOCAL_PART_LIMIT = 64  # RFC 5321

ROLES = ('local_admin', 'accountant')


@dataclass(frozen=True)
class Login:
    """One sign-in: one person in one role at one company.

    ``person`` is the slot of the human behind it. For a company's own admins and accountants it equals
    ``slot``; for the accounting firm's staff in a client company (``co3-firm-1``) it is their firm slot
    (``co10-acct-1``), so ``address_for(login.slot, roster, owner=login.person)`` puts every one of their
    logins in the same inbox.
    """
    slot: str
    company: str
    role: str
    person: str
    name: str


def is_reserved(address: str) -> bool:
    """True when the address is on a domain reserved for testing, so no real mailbox can receive it."""
    domain = address.rsplit('@', 1)[-1].lower().rstrip('.')
    return (any(domain == name or domain.endswith('.' + name) for name in RESERVED_DOMAINS)
            or domain.endswith(RESERVED_TLDS))


def _check_slot(slot: str) -> None:
    if not isinstance(slot, str) or not SLOT.fullmatch(slot) or len(slot) > 80:
        raise ValueError('A slot is lower-case words joined by "-", "_" or ".", such as co3-sup-012')


def _inboxes(roster: Iterable[str]) -> list[str]:
    """The roster as sorted, unique, checked inboxes. Errors never echo an address."""
    if isinstance(roster, str):
        raise TypeError('The roster is a list of inboxes, not one string')
    inboxes = set()
    for position, entry in enumerate(roster, 1):
        match = INBOX.fullmatch(entry.strip()) if isinstance(entry, str) else None
        if not match:
            raise ValueError(f'Roster entry {position} is not an email address')
        local, domain = match.groups()
        if '+' in local:
            raise ValueError(f'Roster entry {position} already has a plus tag; list the plain inbox')
        inboxes.add(f'{local.lower()}@{domain.lower()}')
    if not inboxes:
        raise ValueError('The roster is empty; pass None to use the reserved test domain')
    return sorted(inboxes)


def _pick(owner: str, inboxes: Sequence[str]) -> str:
    """Rendezvous hashing: the inbox with the highest hash of ``owner:inbox``. Adding or removing one inbox
    moves only the owners that it wins or held (about 1/N of them), not almost everyone as ``hash % N`` would."""
    def weight(inbox: str) -> bytes:
        return hashlib.sha256(f'{owner}:{inbox}'.encode()).digest()
    return max(inboxes, key=weight)


def address_for(slot: str, roster: Sequence[str] | None = None, *, owner: str | None = None) -> str:
    """The email address for a slot.

    ``roster`` is the list of team inboxes (never committed). With it, the slot becomes a plus-address on
    the inbox chosen for ``owner`` (the slot itself when no owner is given). Without it, the slot becomes
    ``<slot>@world.test``. The same slot, owner and roster always give the same address.
    """
    _check_slot(slot)
    owner = slot if owner is None else owner
    _check_slot(owner)
    if roster is None:
        return f'{slot}@{RESERVED_DOMAIN}'
    inboxes = _inboxes(roster)
    local, domain = _pick(owner, inboxes).split('@')
    if len(local) + 1 + len(slot) > LOCAL_PART_LIMIT:
        raise ValueError(f'The plus-address for {slot} would pass the 64-character limit; use a shorter inbox')
    return f'{local}+{slot}@{domain}'


def fixture_address(slot: str) -> str:
    """An address for a fixture user that never signs in: always on the reserved test domain."""
    return address_for(slot)


def _person_name(rng: random.Random, taken: set[str]) -> str:
    for _ in range(200):
        name = f'{rng.choice(GIVEN_NAMES)} {rng.choice(FAMILY_NAMES)}'
        if name not in taken:
            taken.add(name)
            return name
    raise RuntimeError('Ran out of invented names')


def logins_for(codes: Sequence[str], seed: int) -> tuple[Login, ...]:
    """The sign-ins for these companies: two local admins and two or three accountants each, plus one login
    per client company for a member of the accounting firm's staff when the firm is in ``codes``.

    Firm staff are spread over the clients in turn (staff 1 takes co1, co4, co7; staff 2 takes co2, co5,
    co8; staff 3 takes co3, co6, co9), so each holds an accountant login in several companies.
    """
    logins: list[Login] = []
    for code in codes:
        # One stream per company, so a company's people are the same in every size that has it.
        rng = random.Random(derive_seed(seed, 'people', code))
        taken: set[str] = set()
        profile = PROFILE_BY_CODE[code]
        slots = [(f'{code}-admin-{n}', 'local_admin') for n in (1, 2)]
        slots += [(f'{code}-acct-{n}', 'accountant') for n in range(1, profile.accountants + 1)]
        logins += [Login(slot, code, role, slot, _person_name(rng, taken)) for slot, role in slots]
    if FIRM_CODE in codes:
        staff = [login for login in logins if login.company == FIRM_CODE and login.role == 'accountant']
        for code in codes:
            if code == FIRM_CODE:
                continue
            member = staff[(PROFILE_BY_CODE[code].number - 1) % len(staff)]
            number = (PROFILE_BY_CODE[code].number - 1) % len(staff) + 1
            logins.append(Login(f'{code}-firm-{number}', code, 'accountant', member.slot, member.name))
    return tuple(logins)
