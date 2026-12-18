"""Slots to addresses (DATA-02, plan 5.14's address plan): ``people.address_for`` and the sign-in slots.

Every roster here is on reserved test domains; no real inbox is named anywhere in these tests."""
from __future__ import annotations

import re
from collections import Counter

import pytest

from ai.synthetic.world.books import build_world
from ai.synthetic.world.people import (
    RESERVED_DOMAIN,
    address_for,
    fixture_address,
    is_reserved,
    logins_for,
)
from ai.synthetic.world.profiles import WORLD_CODES

ROSTER = ['alpha@example.com', 'bravo@example.org', 'charlie.d@inbox.test', 'delta_e@example.net',
          'echo@team.example']


def test_without_a_roster_a_slot_becomes_a_reserved_test_address():
    assert address_for('co3-sup-012') == f'co3-sup-012@{RESERVED_DOMAIN}'
    assert is_reserved(address_for('co3-sup-012'))
    assert fixture_address('co3-upl-1') == 'co3-upl-1@world.test'


def test_with_a_roster_a_slot_becomes_a_plus_address_on_one_inbox():
    address = address_for('co3-sup-012', ROSTER)
    local, domain = address.split('@')
    base, tag = local.split('+')
    assert tag == 'co3-sup-012'
    assert f'{base}@{domain}' in ROSTER


def test_the_same_slot_and_roster_give_the_same_address_in_any_order():
    first = [address_for(f'co1-sup-{n:03d}', ROSTER) for n in range(1, 40)]
    assert first == [address_for(f'co1-sup-{n:03d}', ROSTER) for n in range(1, 40)]
    shuffled = ROSTER[::-1] + [ROSTER[0].upper(), f'  {ROSTER[1]} ']  # order, case and spaces do not matter
    assert first == [address_for(f'co1-sup-{n:03d}', shuffled) for n in range(1, 40)]


def test_slots_spread_over_every_inbox():
    world = build_world('full')
    slots = [c.slot for b in world.companies for c in b.contacts]
    inboxes = Counter(address_for(slot, ROSTER).split('+')[0] for slot in slots)
    assert len(inboxes) == len(ROSTER)
    assert min(inboxes.values()) >= len(slots) // len(ROSTER) // 2  # no inbox is starved
    addresses = [address_for(slot, ROSTER) for slot in slots]
    assert len(set(addresses)) == len(slots)  # one address per contact


def test_adding_an_inbox_moves_only_about_one_in_n_addresses():
    slots = [f'co{c}-sup-{n:03d}' for c in range(1, 11) for n in range(1, 41)]
    before = [address_for(slot, ROSTER) for slot in slots]
    after = [address_for(slot, [*ROSTER, 'foxtrot@example.com']) for slot in slots]
    moved = [old for old, new in zip(before, after, strict=True) if old != new]
    assert all(new.startswith('foxtrot+') for old, new in zip(before, after, strict=True) if old != new)
    share = len(moved) / len(slots)
    assert 0.5 / 6 < share < 2 / 6, share  # about 1 in 6; ``hash % N`` would move about 5 in 6
    # and removing it again puts every address back where it was
    assert [address_for(slot, ROSTER) for slot in slots] == before


def test_a_persons_logins_share_their_inbox():
    world = build_world('full')
    for login in world.logins:
        mine = address_for(login.slot, ROSTER, owner=login.person)
        own = address_for(login.person, ROSTER)
        assert mine.split('+')[0] == own.split('+')[0], login.slot
        assert mine.split('@')[1] == own.split('@')[1]
        assert mine.split('+')[1].split('@')[0] == login.slot
    firm = [login for login in world.logins if login.person != login.slot]
    assert len({address_for(login.slot, ROSTER, owner=login.person) for login in firm}) == len(firm)


@pytest.mark.parametrize('slot', ['', 'Co3-sup-012', 'co3 sup', 'co3--sup', 'name@example.com', '-co3', 'co3_',
                                  'co3\n', 'co3-sup-012\n'])
def test_a_bad_slot_is_refused(slot):
    with pytest.raises(ValueError):
        address_for(slot)
    with pytest.raises(ValueError):
        address_for('co1-sup-001', owner=slot)


@pytest.mark.parametrize('roster, message', [
    ([], 'empty'),
    (['not-an-address'], 'entry 1 is not an email address'),
    (['alpha@example.com', 'bravo+tag@example.com'], 'entry 2 already has a plus tag'),
    (['alpha@localhost'], 'entry 1 is not an email address'),
    (['.alpha@example.com'], 'entry 1 is not an email address'),
    (['alpha.@example.com'], 'entry 1 is not an email address'),
    (['al..pha@example.com'], 'entry 1 is not an email address'),
    (['alpha@-mail.example.com'], 'entry 1 is not an email address'),
    (['alpha@mail-.example.com'], 'entry 1 is not an email address'),
    (['alpha@example..com'], 'entry 1 is not an email address'),
    (['alpha@example.com\nbravo@example.com'], 'entry 1 is not an email address'),
    ([None], 'entry 1 is not an email address'),
    ('alpha@example.com', 'a list of inboxes'),
])
def test_a_bad_roster_is_refused_without_echoing_it(roster, message):
    with pytest.raises((ValueError, TypeError)) as error:
        address_for('co1-sup-001', roster)
    assert message in str(error.value)
    assert '@' not in str(error.value)


def test_a_plus_address_too_long_for_the_local_part_is_refused():
    long_inbox = 'a' * 60 + '@example.com'
    with pytest.raises(ValueError, match='64-character limit'):
        address_for('co1-sup-001', [long_inbox])


def test_is_reserved_knows_the_reserved_domains():
    for address in ('x@example.com', 'x@EXAMPLE.org', 'x@a.example.net', 'x@inbox.test', 'x@site.example',
                    'x@nowhere.invalid', 'x@host.localhost'):
        assert is_reserved(address), address
    # Domains only, joined at run time, so that no address outside the reserved domains is written here.
    for domain in ('gmail.com', 'students.example.edu.my', 'example.com.my', 'test.com'):
        assert not is_reserved('x' + chr(64) + domain), domain


def test_logins_for_gives_admins_accountants_and_firm_logins():
    logins = logins_for(WORLD_CODES, 5)
    assert logins == logins_for(WORLD_CODES, 5)
    roles = Counter((login.company, login.role) for login in logins if login.person == login.slot)
    assert all(roles[(code, 'local_admin')] == 2 for code in WORLD_CODES)
    assert all(roles[(code, 'accountant')] in (2, 3) for code in WORLD_CODES)
    firm = [login for login in logins if login.person != login.slot]
    assert [login.company for login in firm] == [code for code in WORLD_CODES if code != 'co10']
    assert all(re.fullmatch(r'co[1-9]-firm-[1-3]', login.slot) for login in firm)
    # a company's people are the same whatever else is in the size
    alone = logins_for(('co3',), 5)
    assert alone == tuple(login for login in logins if login.company == 'co3' and login.person == login.slot)
