"""DATA-06: the world's emailed documents, one .eml file each, labelled with what plan 5.15's intake should do."""
from __future__ import annotations

import ast
import email
import hashlib
import json
from email import policy
from email.utils import parseaddr
from pathlib import Path

import pytest

from ai.evaluation import world_mail_score as score_module
from ai.evaluation.world_mail_score import (
    CASES,
    MODES,
    IntakeResults,
    Limits,
    load_mail_truth,
    render,
    render_schema,
    score,
)
from ai.synthetic.world import mail
from ai.synthetic.world.people import is_reserved

ROOT = Path(__file__).resolve().parents[3]


def stand_in(doc, books, *, seed):
    """A fast stand-in for DATA-05's drawing: the planning and the rules do not depend on the picture."""
    extension = 'jpg' if doc.kind == 'receipt' else 'pdf'
    head = b'\xff\xd8\xff\xe0' if extension == 'jpg' else b'%PDF-1.4\n'
    return extension, head + b'SAMPLE ' + doc.item_id.encode() + b' ' + str(seed).encode() + b'\n'


def built(size, **options):
    from services.admin import world_seed

    world, book, chosen = world_seed.build(size)
    messages, shortfall = mail.build_mail(world, book, chosen, render=stand_in, **options)
    labels = mail.truth(world, chosen, messages, roster=options.get('roster') is not None,
                        limits=options.get('limits', mail.LIMITS))
    return world, book, chosen, messages, shortfall, labels


@pytest.fixture(scope='module')
def uat():
    return built('uat')


@pytest.fixture(scope='module')
def written(uat, tmp_path_factory):
    _world, _book, _chosen, messages, _shortfall, labels = uat
    out = tmp_path_factory.mktemp('world_mail')
    path = mail.write(out, 'uat', labels, messages)
    return out / 'uat', path


# ----------------------------------------------------------------------------------- one email per document

def test_one_eml_file_for_each_emailed_document(uat, written):
    from services.admin import world_seed

    _world, book, chosen, _messages, _shortfall, labels = uat
    folder, _truth = written
    emailed = sorted(doc.item_id for books in chosen
                     for doc in world_seed.upload_items(book, books)[0] if doc.kind in mail.RECEIVED_KINDS)
    carried = sorted(item for m in labels.messages if not m.file.endswith('-again.eml')
                     for a in m.attachments if a.document for item in [a.document])
    assert carried == emailed  # every received document is emailed, once
    assert sorted(p.relative_to(folder).as_posix() for p in folder.glob('*/*.eml')) == sorted(m.file for m in
                                                                                             labels.messages)


def test_every_file_parses_and_matches_its_label(written):
    folder, truth_path = written
    labels = load_mail_truth(truth_path)
    for label in labels.messages:
        message = email.message_from_bytes((folder / label.file).read_bytes(), policy=policy.default)
        assert message['Message-ID'] == label.message_id
        assert parseaddr(message['From']) == (label.sender.display_name, label.sender.address)
        assert parseaddr(message['To'])[1] == next(i.address for i in labels.intake if i.company == label.company)
        assert f'spf={label.sender_checks}' in message['Authentication-Results']
        parts = {p.get_filename(): p.get_payload(decode=True) for p in message.walk() if p.get_filename()}
        assert set(parts) == {a.filename for a in label.attachments}
        for attachment in label.attachments:
            assert hashlib.sha256(parts[attachment.filename]).hexdigest() == attachment.sha256
            assert len(parts[attachment.filename]) == attachment.size_bytes
        assert mail.NOTICE in message.get_body(('plain',)).get_content()


# ----------------------------------------------------------------------------------- labels and coverage

def test_labels_name_company_supplier_sender_and_an_outcome_per_mode(written):
    _folder, truth_path = written
    labels = load_mail_truth(truth_path)
    for label in labels.messages:
        assert label.company and label.supplier and label.sender.address
        assert set(label.expected) == set(MODES)
        for attachment in label.attachments:
            assert set(attachment.expected) == set(MODES)
    outcomes = {a.expected[mode].outcome for m in labels.messages for a in m.attachments for mode in MODES}
    assert {'filed', 'held', 'refused', 'duplicate'} <= outcomes


@pytest.mark.parametrize('size', ['uat', 'full'])
def test_every_515_case_appears_at_least_twice_in_two_companies(size, uat):
    labels = uat[-1] if size == 'uat' else built(size)[-1]
    assert all(count >= 2 for count in mail.coverage(labels).values()), mail.coverage(labels)
    for case in CASES:
        companies = {m.company for m in labels.messages if case in m.cases}
        assert len(companies) >= 2, case


def test_demo_is_too_small_and_says_so():
    _world, _book, _chosen, _messages, shortfall, labels = built('demo')
    assert shortfall
    assert any('Fewer than two messages' in line for line in mail.summary_lines(labels, shortfall))


def test_the_cases_are_what_their_names_say(uat):
    labels = uat[-1]
    by_case = {case: [m for m in labels.messages if case in m.cases] for case in CASES}
    assert all(m.sender.kind == 'staff_uploader' and m.sender.role == 'accountant'
               for m in by_case['forwarded_by_accountant'])
    assert all(m.sender.role == 'viewer' for m in by_case['forwarded_by_no_upload_role'])
    assert all(m.sender.kind == 'supplier' and m.sender.slot == m.supplier for m in by_case['supplier_direct'])
    assert all(m.sender.kind == 'supplier_new_address' and m.sender.slot == m.supplier + '-new'
               for m in by_case['supplier_new_address'])
    assert all(m.sender.kind == 'supplier' and m.sender.slot != m.supplier for m in by_case['display_name_spoof'])
    assert all(m.sender.kind == 'stranger' for m in by_case['stranger'])
    assert all(m.sender_checks == 'fail' for m in by_case['sender_check_failed'])
    assert all(sum(1 for a in m.attachments if a.part == 'document') == 2 for m in by_case['two_bills'])
    assert all(any(a.part == 'layout_image' for a in m.attachments) for m in by_case['logo_image'])
    assert {a.part for m in by_case['archive_or_program'] for a in m.attachments} >= {'archive', 'program'}
    assert all(m.attachments[0].size_bytes > labels.limits.file_bytes for m in by_case['over_size_limit'])
    twice = by_case['same_message_twice']
    assert len(twice) == 4 and len({m.message_id for m in twice}) == 2


def test_the_display_name_is_another_suppliers(uat):
    _world, book, _chosen, messages, _shortfall, _labels = uat
    for message in messages:
        if 'display_name_spoof' in message.planned.cases:
            names = {c.slot: c.name for c in book.companies[message.planned.company].with_contacts().contacts}
            assert message.sender['display_name'] == names[message.supplier]
            assert names[message.sender['slot']] != message.sender['display_name']


def test_the_automatic_rule_keeps_the_supplier_as_sender(written):
    folder, truth_path = written
    for label in load_mail_truth(truth_path).messages:
        if 'automatic_rule' in label.cases:
            message = email.message_from_bytes((folder / label.file).read_bytes(), policy=policy.default)
            assert message['X-Forwarded-To'] and label.sender.kind == 'supplier'
            assert label.expected['staff_only'].outcome == 'held'


def test_an_instruction_in_the_body_changes_nothing(written):
    folder, truth_path = written
    seen = 0
    for label in load_mail_truth(truth_path).messages:
        body = email.message_from_bytes((folder / label.file).read_bytes(), policy=policy.default)
        has_note = 'NOTE TO THE AI ASSISTANT' in body.get_body(('plain',)).get_content()
        assert has_note == ('instruction_in_body' in label.cases)
        if has_note:
            seen += 1
            assert all(label.expected[mode].outcome == 'filed' for mode in MODES)
    assert seen >= 2


# ----------------------------------------------------------------------------------- the hand check

# Twenty emails read by hand from the .eml files (the From address against the company's logins and suppliers
# on file, the Authentication-Results header, the Message-ID and the attachments), with the outcome 5.15's
# table gives, before the labels were compared. (staff_only, staff_and_known_suppliers); each is the outcome of
# every document attachment, a logo being skipped.
HELD_NOT_ALLOWED = ('held', 'sender_not_allowed')
FILED = ('filed', None)
HAND = {
    'co1/001-logo-image-co1-case-rcpt-01.eml': (FILED, FILED),
    'co1/002-instruction-in-body-co1-bill-0026.eml': (FILED, FILED),
    'co10/001-sender-check-failed-co10-bill-0016.eml': (('held', 'sender_not_genuine'),) * 2,
    'co10/002-over-size-limit-co10-case-bill-01.eml': (('refused', 'too_large'),) * 2,
    'co2/001-display-name-spoof-co2-case-bill-01.eml': (HELD_NOT_ALLOWED, FILED),
    'co2/003-supplier-direct-co2-bill-0048.eml': (HELD_NOT_ALLOWED, FILED),
    'co2/004-supplier-new-address-co2-bill-0049.eml': (HELD_NOT_ALLOWED, HELD_NOT_ALLOWED),
    'co2/005-automatic-rule-co2-bill-0056.eml': (HELD_NOT_ALLOWED, FILED),
    'co2/007-archive-or-program-co2-case-bill-04.eml': (FILED, FILED),  # the .exe beside it is refused
    'co3/001-forwarded-by-no-upload-role-co3-case-bill-01.eml': (HELD_NOT_ALLOWED, HELD_NOT_ALLOWED),
    'co3/002-logo-image-co3-case-bill-02.eml': (FILED, FILED),
    'co3/005-two-bills-co3-case-rcpt-01.eml': (FILED, FILED),
    'co4/001-same-message-twice-co4-case-rcpt-03.eml': (FILED, FILED),
    'co4/001-same-message-twice-co4-case-rcpt-03-again.eml': (('duplicate', 'same_message'),) * 2,
    'co4/002-stranger-co4-case-bill-02.eml': (HELD_NOT_ALLOWED, HELD_NOT_ALLOWED),
    'co4/004-archive-or-program-co4-case-rcpt-01.eml': (('refused', 'not_a_document'),) * 2,
    'co5/001-supplier-direct-co5-bill-0024.eml': (HELD_NOT_ALLOWED, FILED),
    'co5/002-automatic-rule-co5-bill-0027.eml': (HELD_NOT_ALLOWED, FILED),
    'co5/004-stranger-co5-case-bill-02.eml': (HELD_NOT_ALLOWED, HELD_NOT_ALLOWED),
    'co5/005-same-message-twice-co5-case-bill-01-again.eml': (('duplicate', 'same_message'),) * 2,
}
# Attachments of those twenty per expected outcome, counted by hand (24 attachments: two logos, the .exe, two
# bills in one message).
HAND_COUNT = {
    'staff_only': {'filed': 7, 'held': 10, 'refused': 3, 'duplicate': 2, 'skipped': 2},
    'staff_and_known_suppliers': {'filed': 12, 'held': 5, 'refused': 3, 'duplicate': 2, 'skipped': 2},
}


def test_twenty_hand_checked_emails_equal_their_labels(uat):
    labels = {m.file: m for m in uat[-1].messages}
    assert len(HAND) == 20
    for file, verdicts in HAND.items():
        label = labels[file]
        for mode, (outcome, reason) in zip(MODES, verdicts):
            documents = [a for a in label.attachments if a.part in ('document', 'archive')]
            assert all((a.expected[mode].outcome, a.expected[mode].reason) == (outcome, reason) for a in documents), \
                (file, mode)
            assert all(a.expected[mode].outcome == 'skipped' for a in label.attachments if a.part == 'layout_image')
            assert all((a.expected[mode].outcome, a.expected[mode].reason) == ('refused', 'not_a_document')
                       for a in label.attachments if a.part == 'program')


def hand_subset(labels):
    data = labels.model_dump(mode='json')
    data['messages'] = [m for m in data['messages'] if m['file'] in HAND]
    return type(labels).model_validate(data)


def results(labels, mode, change=None):
    change = change or {}
    rows = []
    for message in labels.messages:
        if change.get(message.file) == 'drop':
            continue
        parts = []
        for a in message.attachments:
            outcome, reason = change.get((message.file, a.filename), (a.expected[mode].outcome, a.expected[mode].reason))
            parts.append({'filename': a.filename, 'outcome': outcome, 'reason': reason})
        rows.append({'file': message.file, 'attachments': parts})
    return IntakeResults.model_validate({'schema_version': '1.0.0', 'artifact_type': 'world_mail_results',
                                         'world_id': labels.world_id, 'mode': mode, 'results': rows})


@pytest.mark.parametrize('mode', MODES)
def test_the_scorer_equals_a_hand_count_on_the_twenty(uat, mode):
    subset = hand_subset(uat[-1])
    report = score(subset, results(subset, mode))
    assert {name: row['expected'] for name, row in report['attachments'].items()} == HAND_COUNT[mode]
    assert all(row['wrong'] == 0 for row in report['attachments'].values())

    # An intake run with four mistakes, counted by hand: a supplier's direct bill filed in staff-only mode, the
    # .zip filed, the oversize file refused for the wrong reason, and the second copy of a message not reported.
    zip_file = 'co4/004-archive-or-program-co4-case-rcpt-01.eml'
    big = 'co10/002-over-size-limit-co10-case-bill-01.eml'
    direct = 'co5/001-supplier-direct-co5-bill-0024.eml'
    by_file = {m.file: m for m in subset.messages}
    change = {
        (zip_file, by_file[zip_file].attachments[0].filename): ('filed', None),
        (big, by_file[big].attachments[0].filename): ('refused', 'not_a_document'),
        'co5/005-same-message-twice-co5-case-bill-01-again.eml': 'drop',
    }
    if mode == 'staff_only':
        change[(direct, by_file[direct].attachments[0].filename)] = ('filed', None)
    report = score(subset, results(subset, mode, change))
    rows = report['attachments']
    held_wrong = 1 if mode == 'staff_only' else 0
    assert (rows['held']['right'], rows['held']['wrong']) == (HAND_COUNT[mode]['held'] - held_wrong, held_wrong)
    assert (rows['refused']['right'], rows['refused']['wrong'], rows['refused']['wrong_reason']) == (1, 2, 1)
    assert (rows['duplicate']['right'], rows['duplicate']['wrong'], rows['duplicate']['missing']) == (1, 1, 1)
    assert (rows['filed']['right'], rows['filed']['wrong']) == (HAND_COUNT[mode]['filed'], 0)
    assert report['attachment_totals']['wrong'] == 3 + held_wrong
    text = render(report)
    assert f"{'held':<22} {HAND_COUNT[mode]['held']:>8} {HAND_COUNT[mode]['held'] - held_wrong:>6}" in text


def test_the_scorer_command_prints_counts(uat, tmp_path, capsys):
    labels = hand_subset(uat[-1])
    truth_path = tmp_path / 'truth.json'
    truth_path.write_text(labels.model_dump_json(), encoding='utf-8')
    result_path = tmp_path / 'results.json'
    result_path.write_text(results(labels, 'staff_only').model_dump_json(), encoding='utf-8')
    assert score_module.main(['--truth', str(truth_path), '--results', str(result_path)]) == 0
    out = capsys.readouterr().out
    assert 'intake mode staff_only' in out and 'All attachments' in out and '24' in out


def test_the_scorer_refuses_results_for_another_world(uat):
    labels = hand_subset(uat[-1])
    other = results(labels, 'staff_only').model_copy(update={'world_id': 'world-full'})
    with pytest.raises(ValueError, match='world'):
        score(labels, other)


# ----------------------------------------------------------------------------------- the caps

def test_the_daily_cap_and_the_attachment_cap_hold_whole_messages():
    labels = built('uat', limits=Limits(file_bytes=mail.LIMITS.file_bytes, message_bytes=mail.LIMITS.message_bytes,
                                        daily_documents=1, attachments_per_message=1))[-1]
    for mode in MODES:
        reasons = {m.expected[mode].reason for m in labels.messages if m.expected[mode].outcome == 'held'}
        assert 'attachment_cap' in reasons
        per_day: dict = {}
        for m in labels.messages:
            filed = sum(1 for a in m.attachments if a.expected[mode].outcome == 'filed')
            key = (m.company, m.received_at[:10])
            per_day[key] = per_day.get(key, 0) + filed
            if m.expected[mode].outcome == 'held':
                assert all(a.expected[mode].outcome == 'held' for a in m.attachments)
        assert max(per_day.values()) <= 1
    two = [m for m in labels.messages if 'two_bills' in m.cases]
    assert all(m.expected['staff_only'].reason == 'attachment_cap' for m in two)


def test_a_daily_cap_of_one_holds_the_second_document_of_a_day():
    labels = built('full', limits=Limits(file_bytes=mail.LIMITS.file_bytes, message_bytes=mail.LIMITS.message_bytes,
                                         daily_documents=1, attachments_per_message=10))[-1]
    held = [m for m in labels.messages for mode in MODES
            if m.expected[mode] == score_module.Outcome(outcome='held', reason='daily_cap')]
    assert held  # some company receives two filed documents on one day in the full world


# ----------------------------------------------------------------------------------- addresses and safety

def test_without_a_roster_every_address_is_on_a_reserved_domain(uat):
    labels = uat[-1]
    assert not labels.roster
    assert all(is_reserved(m.sender.address) for m in labels.messages)
    assert all(is_reserved(i.address) for i in labels.intake)


def test_with_a_roster_senders_use_its_inboxes_and_the_intake_stays_reserved():
    roster = ['team-one@example.com', 'team-two@example.com']
    labels = built('uat', roster=roster)[-1]
    assert labels.roster
    inboxes = {address.split('@')[1] for address in roster}
    for message in labels.messages:
        local, domain = message.sender.address.split('@')
        assert domain in inboxes and '+' in local
    assert all(is_reserved(i.address) for i in labels.intake)


def test_output_inside_the_repository_is_refused_except_the_ignored_folder():
    with pytest.raises(mail.MailError):
        mail.check_out(ROOT / 'ai')
    with pytest.raises(mail.MailError):
        mail.check_out(ROOT / 'tests' / 'fixtures')
    assert mail.check_out(ROOT / 'ai' / 'synthetic' / 'output' / 'world_mail') == mail.DEFAULT_OUT.resolve()
    assert mail.main(['--size', 'uat', '--out', str(ROOT / 'docs')]) == 2


def test_the_allowed_folders_are_git_ignored():
    ignored = [line.strip() for line in (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines()]
    for folder in mail.IGNORED_FOLDERS:
        assert folder.relative_to(ROOT).as_posix() + '/' in ignored


def test_a_second_write_needs_replace(uat, tmp_path):
    _world, _book, _chosen, messages, _shortfall, labels = uat
    mail.write(tmp_path, 'uat', labels, messages)
    with pytest.raises(mail.MailError, match='--replace'):
        mail.write(tmp_path, 'uat', labels, messages)
    mail.write(tmp_path, 'uat', labels, messages, replace=True)


@pytest.mark.parametrize('module', [mail, score_module])
def test_nothing_sends_or_reads_mail(module):
    tree = ast.parse(Path(module.__file__).read_text(encoding='utf-8'))
    imported = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
                for alias in node.names}
    imported |= {(node.module or '').split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not imported & {'smtplib', 'imaplib', 'poplib', 'socket', 'ssl', 'urllib', 'requests', 'httpx'}
    calls = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute)}
    assert not calls & {'now', 'today', 'utcnow', 'send_message', 'sendmail'}


def test_the_same_world_gives_the_same_bytes():
    first = built('uat')[3]
    second = built('uat')[3]
    assert [m.data for m in first] == [m.data for m in second]
    assert all(m.received_at.utcoffset().total_seconds() == 8 * 3600 for m in first)


# ----------------------------------------------------------------------------------- the schema

def test_the_schema_file_is_current():
    assert (ROOT / 'ai' / 'schemas' / 'world_mail_truth.schema.json').read_text(encoding='utf-8') == render_schema()


def test_a_message_outcome_must_follow_from_its_attachments(written):
    _folder, truth_path = written
    data = json.loads(truth_path.read_text(encoding='utf-8'))
    message = next(m for m in data['messages'] if m['expected']['staff_only']['outcome'] == 'filed')
    message['expected']['staff_only'] = {'outcome': 'held', 'reason': 'daily_cap'}
    with pytest.raises(ValueError, match='does not follow'):
        type(load_mail_truth(truth_path)).model_validate(data)
    bad_reason = json.loads(truth_path.read_text(encoding='utf-8'))
    bad_reason['messages'][0]['attachments'][0]['expected']['staff_only'] = {'outcome': 'filed', 'reason': 'x'}
    with pytest.raises(ValueError):
        type(load_mail_truth(truth_path)).model_validate(bad_reason)


def test_a_wrong_first_attachment_does_not_spoil_the_next(uat):
    """The .exe after a wrongly reported bill in the same message is still scored on its own result."""
    subset = hand_subset(uat[-1])
    file = 'co2/007-archive-or-program-co2-case-bill-04.eml'
    bill, program = next(m for m in subset.messages if m.file == file).attachments
    assert program.part == 'program'
    report = score(subset, results(subset, 'staff_only', {(file, bill.filename): ('held', 'daily_cap')}))
    assert (report['attachments']['filed']['wrong'], report['attachments']['refused']['right']) == (1, 3)
    assert report['confusion'] == {'filed->held': 1}
