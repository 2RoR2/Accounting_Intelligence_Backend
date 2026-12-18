"""The synthetic world of plan 5.14 (DATA-02): ten fictional Malaysian companies with their books.

    from ai.synthetic.world import build_world, address_for
    world = build_world('uat', seed=7)          # demo: 3 companies, 1 month; uat: 6, 3; full: 10, 6
    books = world.company('co3')                 # chart of accounts, contacts, logins, entries, story
    address_for('co3-sup-012')                   # 'co3-sup-012@world.test' (no roster: reserved domain)

    python -m ai.synthetic.world.books --size full    # a summary per company, and --json FILE for all of it

Every name is invented, banks included. Contacts and sign-ins are slots; no address is stored.
"""
from ai.synthetic.world.people import address_for, fixture_address, is_reserved
from ai.synthetic.world.profiles import (
    DEFAULT_SEED,
    PROFILE_BY_CODE,
    PROFILES,
    SIZES,
    WORLD_CODES,
)

_BOOKS = frozenset({'World', 'build_world', 'company_books'})


def __getattr__(name):
    # Imported on first use, so ``python -m ai.synthetic.world.books`` does not load the module twice.
    if name in _BOOKS:
        from ai.synthetic.world import books
        return getattr(books, name)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


__all__ = ['DEFAULT_SEED', 'PROFILES', 'PROFILE_BY_CODE', 'SIZES', 'WORLD_CODES', 'World', 'address_for',
           'build_world', 'company_books', 'fixture_address', 'is_reserved']
