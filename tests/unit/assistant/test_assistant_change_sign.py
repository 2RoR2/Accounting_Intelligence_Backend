"""A negative change after a "down" word prints without its minus sign: "Income fell by RM 2,200.70", not "-RM"."""
from dataclasses import replace

import pytest
from assistant_fakes import TODAY, USER, FakeConnect, FakeProvider, answer, reply, tool_call

from services.assistant import tools as tool_module
from services.assistant.agent import ask
from services.assistant.wording import render_answer, says_down

FACTS = {'f1': {'value': '-2200.70', 'unit': 'MYR'}, 'f2': {'value': '3160.00', 'unit': 'MYR'},
         'f3': {'value': '3', 'unit': 'count'}}


@pytest.mark.parametrize('template,expected', [
    ('Income fell by {{f1}}.', 'Income fell by RM 2,200.70.'),
    ('Income was down {{f1}} on October.', 'Income was down RM 2,200.70 on October.'),
    ('Income dropped {{f1}} while expenses rose by {{f2}}.', 'Income dropped RM 2,200.70 while expenses rose by RM 3,160.00.'),
    ('There was a decrease of {{f1}}.', 'There was a decrease of RM 2,200.70.'),
])
def test_a_negative_change_after_a_down_word_is_printed_unsigned(template, expected):
    assert render_answer(template, FACTS) == expected


@pytest.mark.parametrize('template,expected', [
    ('The change in income was {{f1}}.', 'The change in income was -RM 2,200.70.'),
    # A contradiction is shown as the server has it, never hidden by dropping the sign.
    ('Income rose by {{f1}}.', 'Income rose by -RM 2,200.70.'),
    # "fell" belongs to the expenses clause, not to f1.
    ('Expenses fell, and income changed by {{f1}}.', 'Expenses fell, and income changed by -RM 2,200.70.'),
    ('Expenses fell by {{f2}} across {{f3}} bills.', 'Expenses fell by RM 3,160.00 across 3 bills.'),
])
def test_everywhere_else_the_value_prints_exactly_as_before(template, expected):
    assert render_answer(template, FACTS) == expected


def test_the_nearest_direction_word_decides():
    assert says_down('Income fell by ')
    assert not says_down('Income fell, then rose by ')
    assert not says_down('Income was ')


def test_the_agent_answer_has_no_double_negative(fake_tools, monkeypatch):
    def compare(db, ctx, args):
        db.execute('SELECT 1 /* compare_periods */')
        href = ctx.facts.link('reports', {'report': 'profit-and-loss'})
        ctx.facts.add('Change in income, 2026-10 to 2026-11', '-2200.70', 'MYR', source='Profit and loss', href=href)

    monkeypatch.setitem(tool_module.TOOLS, 'compare_periods', replace(tool_module.TOOLS['compare_periods'], run=compare))
    provider = FakeProvider(
        reply(calls=[tool_call('compare_periods', {'period_a': '2026-10', 'period_b': '2026-11'})]),
        answer('Income fell by {{f1}} from October to November.', ['f1']))
    result = ask(USER, 'Explain this report', {'page': 'insights', 'period': '2026-11'},
                 environ={'AI_ASSIST': 'on', 'AI_ASSIST_ROUTE_FIRST': 'off'},
                 providers=[provider], connect_fn=FakeConnect(), today=TODAY)
    assert result['fallback'] is False and result['refused'] is False
    assert result['answer'] == 'Income fell by RM 2,200.70 from October to November.'
    # The fact itself is unchanged: the signed value still goes to the panel and the audit.
    assert result['facts'][0]['value'] == '-2200.70'

    # Routed (the default): the server runs compare_periods itself and the model only words the answer.
    provider = FakeProvider(answer('Income fell by {{f1}} from October to November.', ['f1']))
    result = ask(USER, 'Explain this report', {'page': 'insights', 'period': '2026-11'}, environ={'AI_ASSIST': 'on'},
                 providers=[provider], connect_fn=FakeConnect(), today=TODAY)
    assert result['answer'] == 'Income fell by RM 2,200.70 from October to November.'
    assert len(provider.requests) == 1 and provider.requests[0]['tools'] is None
