"""Audit 29 Nov #20: an approval notification names the document by kind and its own number ("Bill SCC-2611-0412
approved"), not "Document Approved INVOICE_100012 was approved." (a supplier's bill is coded INVOICE_… internally).

The decision is made before the record is saved, so the side comes from the document and the number from the reviewed
fields (found in a local walk-through on 30 Nov: the first version read only the record and fell back to the code).
"""
import main  # noqa: F401 - initialise the route registry first.
from services.routes.documents.routes import notification_label, review_notification


class Db:
    """Answers the document query with `row` and the reviewed-fields query with `fields`."""

    def __init__(self, row, fields=(), fail_fields=False):
        self.row, self.fields, self.fail_fields, self.sql = row, list(fields), fail_fields, []

    def execute(self, sql, _params=()):
        self.sql.append(sql.strip().split()[0])
        if self.fail_fields and 'field_predictions' in sql:
            raise RuntimeError('synthetic failure')
        return self

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.fields


def field(key, value, corrected=None):
    """A field_predictions row as record_values reads it; `corrected` is the accountant's value."""
    return {'field_key': key, 'normalized_value': value, 'current_value': corrected if corrected is not None else value,
            'extraction_state': 'resolved', 'resolution': None,
            'corrected_at': '2026-11-30T08:00:00+08:00' if corrected is not None else None,
            'corrected_by': 'u1' if corrected is not None else None}


def test_label_uses_kind_and_the_documents_own_number():
    assert notification_label('invoice', 'accounts_payable', 'HS1001', 'INVOICE_100012') == 'Bill HS1001'
    assert notification_label('bill', 'accounts_payable', ' BL-0098 ', 'INVOICE_100010') == 'Bill BL-0098'
    assert notification_label('invoice', 'accounts_receivable', 'SI-2609-02', 'INVOICE_1') == 'Invoice SI-2609-02'
    assert notification_label('receipt', None, None, 'RECEIPT_100003') == 'Receipt RECEIPT_100003'
    assert notification_label(None, None, None, None) == 'Document'


def test_approved_and_returned_wording():
    db = Db({'kind': 'invoice', 'category': 'accounts_payable'}, [field('invoice_number', 'HS1001')])
    assert review_notification(db, 't', 'd', 'INVOICE_100012', 'approved') == (
        'Bill HS1001 approved', 'Bill HS1001 (INVOICE_100012) was approved.')
    title, message = review_notification(db, 't', 'd', 'INVOICE_100012', 'returned')
    assert title == 'Bill HS1001 sent back to fix' and 'Open it to see the review note' in message


def test_any_failure_still_lets_the_decision_through():
    """Found in test_receipt_review_workflow: a failing lookup inside the decision's transaction failed the approval."""
    class Broken(Db):
        def execute(self, sql, _params=()):
            self.sql.append(sql.strip().split()[0])
            if sql.startswith('SELECT'):
                raise RuntimeError('synthetic failure')
            return self
    db = Broken(None)
    assert review_notification(db, 't', 'd', 'INVOICE_9', 'approved') == ('Document INVOICE_9 approved',
                                                                          'Document INVOICE_9 was approved.')
    assert db.sql == ['SAVEPOINT', 'SELECT', 'ROLLBACK']


def test_before_the_record_exists_the_reviewed_fields_give_the_number():
    db = Db({'kind': 'invoice', 'category': 'accounts_payable', 'number': None},
            [field('invoice_number', 'SCC-2611-0412'), field('total_amount', '6274.80')])
    assert review_notification(db, 't', 'd', 'INVOICE_100018', 'approved') == (
        'Bill SCC-2611-0412 approved', 'Bill SCC-2611-0412 (INVOICE_100018) was approved.')
    assert db.sql.count('SAVEPOINT') == 1 and 'RELEASE' in db.sql
    # The accountant's corrected number wins over what was read.
    corrected = Db({'kind': 'invoice', 'category': 'accounts_payable', 'number': None},
                   [field('invoice_number', 'SCC-2611-O412', corrected='SCC-2611-0412')])
    assert review_notification(corrected, 't', 'd', 'INVOICE_100018', 'approved')[0] == 'Bill SCC-2611-0412 approved'
    # A scanned utility bill carries a bill number (and an account number, which is not the bill's number).
    scanned = Db({'kind': 'bill', 'category': 'accounts_payable', 'number': None},
                 [field('account_number', 'KT-4471-0092'), field('bill_number', 'KT-BL-2611-3358')])
    assert review_notification(scanned, 't', 'd', 'BILL_100004', 'approved')[0] == 'Bill KT-BL-2611-3358 approved'


def test_a_failing_lookup_falls_back_to_the_code_and_keeps_the_transaction_usable():
    db = Db({'kind': 'invoice', 'category': 'accounts_payable', 'number': None}, fail_fields=True)
    assert review_notification(db, 't', 'd', 'INVOICE_7', 'approved') == ('Bill INVOICE_7 approved',
                                                                          'Bill INVOICE_7 was approved.')
    assert 'ROLLBACK' in db.sql
    assert review_notification(Db(None), 't', 'd', 'INVOICE_7', 'approved')[0] == 'Document INVOICE_7 approved'
