"""A stand-in for the text model, for the DATA-08 tests: it answers from what the page is known to print.

It is not a reading. ``save_reads`` marks what it produces ``scripted_test``, and ``load-demo-reads`` refuses that."""
from decimal import Decimal

from services.admin import demo_reads, world_seed

BILL, SECOND_BILL, RECEIPT = "co1-demo-01", "co1-demo-02", "co1-demo-06"


def amount(value) -> str:
    return format(Decimal(value).quantize(Decimal("0.01")), "f")


def said(value, raw=None) -> dict:
    return {"value": value, "raw": raw or value}


class ScriptedModel:
    name, model = "scripted", "scripted-test-model"

    def __init__(self, change=None):
        self.requests, self.change = 0, change
        _world, _book, chosen = world_seed.build(demo_reads.SIZE, codes=[demo_reads.COMPANY])
        names = {contact.slot: contact.name for contact in chosen[0].contacts}
        self.known = [(doc, names[doc.contact]) for doc in demo_reads.demo_documents(chosen[0])]

    def complete_json(self, system, user, *, max_tokens=4000):
        self.requests += 1
        doc, supplier = next((doc, name) for doc, name in self.known if doc.number in user)
        year, month, day = doc.issued.split("-")
        fields = {"seller_name": said(supplier), "document_number": said(doc.number),
                  "document_date": said(doc.issued, f"{day}/{month}/{year}"), "currency": said("MYR", "RM"),
                  "total_amount": said(amount(doc.total))}
        if doc.kind == "supplier_bill":
            year, month, day = doc.due.split("-")
            fields.update(due_date=said(doc.due, f"{day}/{month}/{year}"), subtotal=said(amount(doc.subtotal)))
            if doc.tax:
                fields["tax_amount"] = said(amount(doc.tax))
        answer = {"document_type": "invoice" if doc.kind == "supplier_bill" else "receipt", "fields": fields,
                  "line_items": [{"description": line.description, "quantity": format(line.quantity.normalize(), "f"),
                                  "unit_price": amount(line.unit_price), "line_total": amount(line.net)}
                                 for line in doc.lines]}
        if self.change:
            self.change(answer)
        return answer, {"provider": self.name, "model": self.model, "local": True, "status": 200, "attempts": 1,
                        "seconds": 0.0, "prompt_tokens": None, "completion_tokens": None}


def install(monkeypatch, change=None) -> ScriptedModel:
    """Make the reader ask the script instead of a provider. Everything else in the reader is the real one."""
    from services.extraction.ai import text_llm

    model = ScriptedModel(change)
    for key, value in {"AI_EXTRACTION": "text", "AI_PREFILL": "verified", "EXTRACTION_ENGINE": "lite",
                       "DEFAULT_CURRENCY": ""}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(text_llm, "configured_providers", lambda *args, **kwargs: [model])
    return model
