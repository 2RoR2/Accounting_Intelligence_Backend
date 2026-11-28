"""AI Inbox items for broken promises to pay (registered once in services/insights/inbox.build_inbox).

A promise is broken when its date has passed and the promised amount has not been received since it was made.
The item only links to the Collections page: a person decides how to follow up, and AccordAI sends nothing.
"""
from __future__ import annotations

from datetime import date

from services.collections.reminders import rm

KIND = 'COLLECTIONS_PROMISE'


def broken_promises(db, tenant, today: date) -> list[dict]:
    from services.collections import positions  # lazy: positions imports the reports, which import main

    notes = positions.load_notes(db, tenant)
    due = []
    for customer_id, rows in notes.items():
        promise = positions._latest_open(rows, 'promise')
        if promise and date.fromisoformat(promise['promisedDate']) < today:
            due.append(customer_id)
    if not due:
        return []
    found = []
    for pos in positions.positions(db, tenant, today, customer_ids=due):
        positions.enrich(pos, notes.get(pos['customerId'], []), today)
        if pos['promise'] and pos['promise']['status'] == 'broken':
            found.append(pos)
    return found


def inbox_items(db, user, today: date) -> list[dict]:
    from services.insights.inbox import item, link  # lazy: that module imports this one
    from services.insights.fraud import ev

    items = []
    for pos in broken_promises(db, user['tenant_id'], today):
        promise = pos['promise']
        href = f"collections?customer={pos['customerId']}"
        late = promise['daysLate']
        entry = item(
            KIND, f"{pos['customerId']}|{promise['noteId']}", 'high' if late > 7 else 'medium',
            f"Broken promise · {pos['name']} promised {rm(promise['amount'])} by {promise['promisedDate']}",
            (f"{pos['name']} promised on {promise['madeOn']} to pay {rm(promise['amount'])} by "
             f"{promise['promisedDate']}. {rm(promise['received'])} has been received since, and "
             f"{rm(pos['netOverdue'])} is still overdue. Follow up yourself; AccordAI sends nothing."),
            [ev('Promise', f"{rm(promise['amount'])} by {promise['promisedDate']} (recorded by {promise['by']})", href),
             ev('Received since', rm(promise['received'])),
             ev('Overdue now', f"{rm(pos['netOverdue'])} · oldest {pos['daysOverdue']} days", href)],
            [link('Open in Collections', href)])
        entry['promise'] = {
            'customerId': pos['customerId'], 'customerName': pos['name'], 'amount': f"{promise['amount']:.2f}",
            'promisedDate': promise['promisedDate'].isoformat(), 'madeOn': promise['madeOn'].isoformat(),
            'received': f"{promise['received']:.2f}", 'netOverdue': f"{pos['netOverdue']:.2f}", 'daysLate': late,
            'stage': pos['stage']}
        items.append(entry)
    return items
