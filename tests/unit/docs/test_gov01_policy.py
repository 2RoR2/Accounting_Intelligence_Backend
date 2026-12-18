"""GOV-01: the AI use and security policy keeps the shape its Measure asks for.

Measure (plan 9.1): every rule has a source and an owner, and the open questions are listed. The policy and the
threat model also name files in the repository and cite numbered sources; both must resolve. See
docs/specs/GOV-01.md, decision 9.
"""
import re
from pathlib import Path

import pytest

from tests.unit.docs.test_doc_paths import ROOT, paths_in

POLICY = 'docs/AI_USE_AND_SECURITY_POLICY.md'
THREAT_MODEL = 'docs/THREAT_MODEL.md'
PARTS = (
    '1. Purpose, scope and owner', '2. The rules that bind us', '3. Roles', '4. Data', '5. AI in the product',
    "6. The team's own AI tools", '7. Assessed work', '8. The model provider', '9. Security controls',
    '10. Incidents',
)
STATUSES = ('In place', 'Practice', 'Gap', 'Open')
# The points plan 12.7 lists as not established, each found by words its open question must carry.
NOT_ESTABLISHED = {
    "the unit's own AI rules and the Sarawak guides": ('Canvas', 'unit convenor'),
    "Swinburne's list of approved tools": ('approved AI tools',),
    'whether client documents count as Swinburne data': ('"Swinburne data"',),
    'whether the team is a data processor': ('"data processor"',),
    'when the 72 hours start': ('72 hours', 'discovery'),
    'whether the Groq account may switch on zero data retention': ('zero data retention', 'eligible'),
}


def _text(name):
    return (ROOT / name).read_text(encoding='utf-8')


def _cells(line):
    return [cell.strip() for cell in line.strip().strip('|').split('|')]


def rule_rows(text):
    """Each rule row as (id, rule, source, owner, status)."""
    rows = []
    for line in text.splitlines():
        if re.match(r'\|\s*R\d+\.\d+\s*\|', line):
            cells = _cells(line)
            assert len(cells) == 5, f'a rule row needs five cells: {line[:80]}'
            rows.append(tuple(cells))
    return rows


def section(text, heading):
    match = re.search(rf'^## {re.escape(heading)}\n(.*?)(?=^## |\Z)', text, flags=re.MULTILINE | re.DOTALL)
    assert match, f'missing section: {heading}'
    return match.group(1)


def test_the_policy_has_the_ten_parts_in_order():
    headings = re.findall(r'^## (.+)$', _text(POLICY), flags=re.MULTILINE)
    assert [h for h in headings if h in PARTS] == list(PARTS)


def test_every_rule_has_a_source_an_owner_and_a_known_status():
    rows = rule_rows(_text(POLICY))
    assert len(rows) >= 40
    ids = [row[0] for row in rows]
    assert len(ids) == len(set(ids)), 'rule IDs are unique'
    for rule_id, rule, source, owner, status in rows:
        assert rule and source and owner, f'{rule_id} needs a rule, a source and an owner'
        assert status.startswith(STATUSES), f'{rule_id}: status must start with one of {STATUSES}'


def test_every_part_with_rules_numbers_them_after_the_part():
    text = _text(POLICY)
    for number, heading in enumerate(PARTS, start=1):
        if number == 2:
            continue  # part 2 is the table of outside rules, not rules of ours
        ids = [row[0] for row in rule_rows(section(text, heading))]
        assert ids, f'part {number} has no rules'
        assert all(rule_id.startswith(f'R{number}.') for rule_id in ids), f'part {number}: {ids}'


def test_a_gap_names_what_closes_it_and_an_open_rule_names_its_question():
    questions = set(re.findall(r'\*\*(Q\d+)\.', section(_text(POLICY), 'Open questions')))
    for rule_id, _, _, _, status in rule_rows(_text(POLICY)):
        if 'Gap' in status:
            assert re.search(r'\b(?:[A-Z]{2,5}-\d{2}|follow-up)\b', status), f'{rule_id}: name what closes the gap'
        if status.startswith('Open'):
            named = set(re.findall(r'\bQ\d+\b', status))
            assert named and named <= questions, f'{rule_id}: name an existing open question'


@pytest.mark.parametrize('point', sorted(NOT_ESTABLISHED))
def test_each_point_plan_12_7_left_open_is_an_open_question(point):
    questions = section(_text(POLICY), 'Open questions')
    for words in NOT_ESTABLISHED[point]:
        assert words in questions, f'{point}: "{words}" not in the open questions'


def test_every_open_question_names_who_to_ask():
    questions = re.split(r'\n\d+\. ', section(_text(POLICY), 'Open questions'))[1:]
    assert len(questions) >= len(NOT_ESTABLISHED)
    for question in questions:
        assert 'Ask:' in question, question[:60]


def test_every_cited_source_is_listed_with_an_address():
    text = _text(POLICY) + _text(THREAT_MODEL)
    listed = dict(re.findall(r'^- `\[(\d+)\]` (.+)$', section(_text(POLICY), 'Sources'), flags=re.MULTILINE))
    for entry in listed.values():
        assert 'https://' in entry
    cited = {n for group in re.findall(r'`((?:\[\d+\])+)`', text) for n in re.findall(r'\d+', group)}
    assert cited <= set(listed), f'cited but not listed: {sorted(cited - set(listed), key=int)}'
    assert set(listed) <= cited, f'listed but never cited: {sorted(set(listed) - cited, key=int)}'


@pytest.mark.parametrize('name', [POLICY, THREAT_MODEL, 'docs/specs/GOV-01.md'])
def test_every_repository_path_named_exists(name):
    folder = str(Path(name).parent).replace('\\', '/')
    missing = [path for path in paths_in(_text(name), folder) if not (ROOT / path).exists()]
    assert not missing, f'{name} names paths that do not exist: {missing}'


def test_the_threat_model_fits_on_one_page_and_cites_real_rules():
    text = _text(THREAT_MODEL)
    assert len(text.splitlines()) <= 60
    policy_ids = {row[0] for row in rule_rows(_text(POLICY))}
    cited = set(re.findall(r'\bR\d+\.\d+\b', text))
    assert cited and cited <= policy_ids, f'unknown rule IDs: {sorted(cited - policy_ids)}'
