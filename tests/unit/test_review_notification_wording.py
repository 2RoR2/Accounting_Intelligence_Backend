"""Audit 29 Nov #20: an approval notification names the document by kind and its own number ("Bill HS1001 approved"),
not "Document Approved INVOICE_100012 was approved." (a supplier's bill is coded INVOICE_… internally)."""
import main  # noqa: F401 - initialise the route registry first.
from services.routes.documents.routes import notification_label, review_notification


class Db:
    def __init__(self, row):
        self.row = row

    def execute(self, _sql, _params):
        return self

    def fetchone(self):
        return self.row


def test_label_uses_kind_and_the_documents_own_number():
    assert notification_label('invoice', 'accounts_payable', 'HS1001', 'INVOICE_100012') == 'Bill HS1001'
    assert notification_label('bill', 'accounts_payable', ' BL-0098 ', 'INVOICE_100010') == 'Bill BL-0098'
    assert notification_label('invoice', 'accounts_receivable', 'SI-2609-02', 'INVOICE_1') == 'Invoice SI-2609-02'
    assert notification_label('receipt', None, None, 'RECEIPT_100003') == 'Receipt RECEIPT_100003'
    assert notification_label(None, None, None, None) == 'Document'


def test_approved_and_returned_messages():
    db = Db({'kind': 'invoice', 'category': 'accounts_payable', 'number': 'HS1001'})
    assert review_notification(db, 't', 'd', 'INVOICE_100012', 'approved') == (
        'Bill HS1001 approved', 'Bill HS1001 (INVOICE_100012) was approved.')
    title, message = review_notification(db, 't', 'd', 'INVOICE_100012', 'returned')
    assert title == 'Bill HS1001 sent back to fix' and 'Open it to see the review note' in message
    # No record yet: the internal code is the name, and it is not repeated.
    assert review_notification(Db(None), 't', 'd', 'INVOICE_7', 'approved') == ('Document INVOICE_7 approved',
                                                                                  'Document INVOICE_7 was approved.')
