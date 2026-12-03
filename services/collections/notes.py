"""The follow-up log: what a person recorded about a customer's overdue balance.

A note is one ``audit_logs`` row (action COLLECTIONS_NOTE, resource ``customer:<id>``), written with the shared ERP
``audit`` helper, so the log and its audit trail are the same record and no table or migration is needed. Types:

- promise: "promised to pay RM X by <date>" (later kept, open or broken, see positions.promise_status);
- dispute: "disputed: <reason>"; reminder: "reminder sent (by me) via email/WhatsApp/...";
- note: free text; resolved: closes the open promise or dispute.

Recording a reminder never sends anything: the person sent it from their own mail or phone.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from services.collections import config
from services.routes.erp.common import audit, money

CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁦-⁩]')


class NoteError(ValueError):
    pass


def clean_text(value: str | None) -> str:
    text = CONTROL.sub(' ', str(value or '')).strip()
    return re.sub(r'[ \t]{2,}', ' ', text)[:config.NOTE_TEXT_LIMIT]


def validate(data: dict, today: date) -> dict:
    """The stored details of a note, or NoteError with a message for the person."""
    kind = data.get('type')
    if kind not in config.NOTE_TYPES:
        raise NoteError('Choose promise, dispute, reminder, note or resolved.')
    text = clean_text(data.get('text'))
    details: dict = {'type': kind, 'text': text}
    if kind == 'promise':
        try:
            amount = Decimal(str(data.get('amount') or ''))
        except InvalidOperation:
            raise NoteError('Enter the promised amount, for example 1500.00.') from None
        if not amount.is_finite() or amount <= 0 or amount > Decimal('999999999.99') or amount != round(amount, 2):
            raise NoteError('The promised amount must be more than zero, with at most two decimals.')
        try:
            promised = date.fromisoformat(str(data.get('promisedDate') or ''))
        except ValueError:
            raise NoteError('Enter the promised payment date in YYYY-MM-DD format.') from None
        if promised < today:
            raise NoteError('The promised date cannot be in the past.')
        if (promised - today).days > 366:
            raise NoteError('The promised date must be within a year.')
        details.update(amount=money(amount), promisedDate=promised.isoformat())
    elif kind == 'dispute':
        if len(text) < 3:
            raise NoteError('Say what the customer disputes.')
    elif kind == 'reminder':
        channel = data.get('channel')
        if channel not in config.NOTE_CHANNELS:
            raise NoteError('Say how the reminder was sent: email, whatsapp, phone, letter or other.')
        details['channel'] = channel
        if data.get('stage') in {stage.key for stage in config.STAGES}:
            details['stage'] = data['stage']
    elif kind == 'note' and not text:
        raise NoteError('Write the note.')
    return details


def record(db, user: dict, customer_id: str, details: dict) -> dict:
    audit(db, {**user, 'name': user.get('name') or 'Workspace user'}, config.NOTE_ACTION, f'customer:{customer_id}',
          details)
    row = db.execute("""SELECT id,created_at FROM audit_logs WHERE tenant_id=%s AND user_id=%s AND action=%s
        AND resource=%s ORDER BY created_at DESC, id DESC LIMIT 1""",
                     (user['tenant_id'], user['id'], config.NOTE_ACTION, f'customer:{customer_id}')).fetchone()
    return {'id': str(row['id']), **details, 'by': user.get('name') or 'Workspace user', 'role': user['role'],
            'at': row['created_at']}
