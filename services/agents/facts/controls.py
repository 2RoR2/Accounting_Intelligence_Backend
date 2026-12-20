"""The controls facts (plan 5.5; AG-09, docs/specs/AG-09.md): ``fields_verified``, ``no_flags``, ``not_sampled`` and
``model_unchanged``, read from the checks the screens already run.

Each fact has the same form as AG-05's (``fact(ctx) -> bool``, ``ctx`` a ``FactContext``). The document is
``ctx.inputs["documentId"]``. ``explain(db, tenant_id, document_id)`` gives every fact with the codes behind it, for
a proposal's "why this needs you" and for the tests that compare the facts with the screens.

Where the facts come from, read without changing anything:

- ``fields_verified``: the review lanes' readiness (``services/review/readiness.py``): no person edited the document
  (status ``extracted``, no field correction), and none of the readiness reasons about reading, checks, exceptions or
  fields is open.
- ``no_flags``: the duplicate check (readiness ``duplicate_candidate``), Fraud Shield (``services/insights/fraud.py``)
  and senior review (``services/anomalies/``) on the document's posting.
- ``not_sampled``: the review lanes' 1-in-20 spot check (``services/review/risk.py``) on the document's revision.
- ``model_unchanged``: what read each current field (its model name, else the rule reader's version) is in the
  policy's ``confirmedModels``.

Deny by default: a document that cannot be found or read, a check that cannot run, or a policy that names no models
fails the fact. An acknowledged Fraud Shield flag or a senior-review finding marked "Looks fine" still fails
``no_flags``: the acknowledgement is shown in the details, and a person decides.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import date
from typing import Any

from services.agents.facts.policy import FactContext
from services.review import readiness
from services.review.risk import spot_check

log = logging.getLogger(__name__)

FIELDS_VERIFIED, NO_FLAGS, NOT_SAMPLED, MODEL_UNCHANGED = (
    "fields_verified", "no_flags", "not_sampled", "model_unchanged")
NAMES = (FIELDS_VERIFIED, NO_FLAGS, NOT_SAMPLED, MODEL_UNCHANGED)

# Readiness reasons that mean a field or a check still needs a person (``fields_verified``). ``supplier_not_known`` is
# AG-10's ``supplier_known``; ``duplicate_candidate`` belongs to ``no_flags``; ``own_submission`` is an approval rule.
FIELD_REASONS = ("extraction_not_succeeded", "validation_not_run", "validation_failed", "open_exception",
                 "field_missing", "field_needs_check")
DUPLICATE_REASON = "duplicate_candidate"
UNEDITED_STATUS = "extracted"

# Codes of this module (the others are the screens' own: readiness reasons, FS-*, SR-*).
DOCUMENT_NOT_FOUND = "document_not_found"
DOCUMENT_EDITED = "document_edited"
STATUS_NOT_EXTRACTED = "status_not_extracted"
SPOT_CHECK = "spot_check"
CHECK_UNAVAILABLE = "check_unavailable"          # a check could not run, so the fact fails
FRAUD_NOT_CHECKED = "fraud_shield_not_checked"   # Fraud Shield did not include the document (beyond its cap)
NO_FIELDS = "no_fields"
MODEL_NOT_RECORDED = "model_not_recorded"
MODEL_NOT_CONFIRMED = "model_not_confirmed"
MODELS_NOT_CONFIRMED = "policy_names_no_models"

# Fraud Shield and senior review read as a local admin would: every document of the company, none set aside.
READER_ROLE = "local_admin"


def _result(codes, **details) -> dict:
    codes = list(dict.fromkeys(codes))
    return {"passed": not codes, "codes": codes, "details": details}


def _document(db, tenant_id, document_id) -> Mapping | None:
    try:
        with db.transaction():
            return db.execute("""SELECT d.* FROM documents d
                WHERE d.id=%s::uuid AND d.tenant_id=%s AND d.excluded_at IS NULL""",
                              (str(document_id), tenant_id)).fetchone()
    except Exception:  # noqa: BLE001 - an id that is not a UUID is a document that cannot be found
        log.info("controls facts: document id %r could not be read", document_id)
        return None


def _guarded(db, label: str, function):
    """Run one read in a savepoint. Returns (value, None), or (None, error) when it failed."""
    try:
        with db.transaction():
            return function(), None
    except Exception as error:  # a check that cannot run fails the fact, never passes it
        log.warning("controls facts: %s could not run", label, exc_info=True)
        return None, error


def _readiness(db, tenant_id, document) -> list[dict]:
    reasons, _fields, _policy = readiness.assess_documents(db, tenant_id, [document])
    return reasons[str(document["id"])]


def _edited(db, tenant_id, document_id) -> bool:
    row = db.execute("""SELECT EXISTS (
            SELECT 1 FROM field_predictions p
            JOIN raw_extractions e ON e.id=p.extraction_id AND e.document_id=p.document_id AND e.is_current
            JOIN documents d ON d.id=p.document_id AND d.tenant_id=%s
            WHERE p.document_id=%s::uuid AND (p.corrected_by IS NOT NULL OR p.corrected_at IS NOT NULL
                OR EXISTS (SELECT 1 FROM field_corrections c WHERE c.field_prediction_id=p.id))) AS edited""",
                     (tenant_id, str(document_id))).fetchone()
    return bool(row["edited"])


def fields_verified_result(db, tenant_id, document, reasons=None) -> dict:
    """No person edited the document; it was read; the checks ran and passed on this revision; no exception is open;
    every required field has a value verified against the page."""
    codes = []
    if document["status"] == "corrected":
        codes.append(DOCUMENT_EDITED)
    elif document["status"] != UNEDITED_STATUS:
        codes.append(STATUS_NOT_EXTRACTED)
    edited, error = _guarded(db, "the edit check", lambda: _edited(db, tenant_id, document["id"]))
    if error is not None:
        codes.append(CHECK_UNAVAILABLE)
    elif edited:
        codes.append(DOCUMENT_EDITED)
    if reasons is None:
        reasons, error = _guarded(db, "readiness", lambda: _readiness(db, tenant_id, document))
        if error is not None:
            return _result([*codes, CHECK_UNAVAILABLE], status=document["status"])
    found = [item for item in reasons if item.get("code") in FIELD_REASONS]
    codes.extend(item["code"] for item in found)
    return _result(codes, status=document["status"],
                   reasons=[{"code": item["code"], "message": item.get("message"),
                             **({"details": item["details"]} if item.get("details") else {})} for item in found])


def _fraud(db, tenant_id, document_id) -> dict | None:
    from services.insights import fraud

    reader = {"tenant_id": tenant_id, "role": READER_ROLE, "id": None}
    return fraud.document_flags(db, reader, str(document_id))


def _posting_date(db, tenant_id, document_id) -> date | None:
    row = db.execute("""SELECT max(journal_date) AS on_date FROM journal_headers
        WHERE tenant_id=%s AND source_type='document' AND source_id=%s::uuid AND status='posted'""",
                     (tenant_id, str(document_id))).fetchone()
    return row["on_date"] if row else None


def _senior_review(db, tenant_id, document_id) -> list[dict]:
    """Senior-review findings whose record is this document's posting, in the period of its posting. A document
    that is not posted has none: senior review reads posted books only."""
    from services.anomalies import review

    on = _posting_date(db, tenant_id, document_id)
    if on is None:
        return []
    reader = {"tenant_id": tenant_id, "role": READER_ROLE, "id": None}
    report = review.findings(db, reader, f"{on:%Y-%m}", today=on)
    href = f"documents/{document_id}"
    return [item for item in report["findings"] if (item.get("record") or {}).get("href") == href]


def no_flags_result(db, tenant_id, document, reasons=None) -> dict:
    """No duplicate candidate, no Fraud Shield flag, no senior-review finding on the document."""
    codes: list[str] = []
    details: dict[str, Any] = {}
    if reasons is None:
        reasons, error = _guarded(db, "readiness", lambda: _readiness(db, tenant_id, document))
        if error is not None:
            codes.append(CHECK_UNAVAILABLE)
            reasons = []
    if any(item.get("code") == DUPLICATE_REASON for item in reasons):
        codes.append(DUPLICATE_REASON)
    shield, error = _guarded(db, "Fraud Shield", lambda: _fraud(db, tenant_id, document["id"]))
    if error is not None:
        codes.append(CHECK_UNAVAILABLE)
    elif shield is None:
        codes.append(FRAUD_NOT_CHECKED)
    else:
        flags = shield["flags"]
        codes.extend(item["code"] for item in flags)
        details["fraudShield"] = [{"code": item["code"], "severity": item["severity"], "title": item["title"]}
                                  for item in flags]
        if shield["acknowledgedCodes"]:
            details["acknowledged"] = shield["acknowledgedCodes"]
    findings, error = _guarded(db, "senior review", lambda: _senior_review(db, tenant_id, document["id"]))
    if error is not None:
        codes.append(CHECK_UNAVAILABLE)
    else:
        codes.extend(item["check"] for item in findings)
        if findings:
            details["seniorReview"] = [{"check": item["check"], "severity": item["severity"],
                                        "title": item["title"],
                                        "decision": (item.get("decision") or {}).get("decision")}
                                       for item in findings]
    return _result(codes, **details)


def not_sampled_result(document) -> dict:
    """The 1-in-20 spot check did not pick this revision. It is the same hash as the review lanes'; a picked revision
    fails here whatever else is unmet (the lanes show the pick only on ready documents)."""
    picked = spot_check(document["id"], document["content_revision"])
    return _result([SPOT_CHECK] if picked else [], revision=document["content_revision"])


def _models(db, tenant_id, document_id) -> list[str | None]:
    """What read each current field: its ``model_name`` when a model read it, else its ``model_version`` (the lite
    reader records no model name for a field it found by rules, only its own version, e.g. ``lite-structure/0.1``).
    None for a field that records neither."""
    rows = db.execute("""SELECT DISTINCT COALESCE(NULLIF(BTRIM(p.model_name), ''), NULLIF(BTRIM(p.model_version), ''))
            AS reader
        FROM field_predictions p
        JOIN raw_extractions e ON e.id=p.extraction_id AND e.document_id=p.document_id AND e.is_current
        JOIN documents d ON d.id=p.document_id AND d.tenant_id=%s
        WHERE p.document_id=%s::uuid AND p.extraction_method <> 'MANUAL_CORRECTION'""",
                      (tenant_id, str(document_id))).fetchall()
    return [row["reader"] for row in rows]


def confirmed_models(snapshot: Mapping | None) -> list[str] | None:
    """The model names the policy was confirmed with (``settings.confirmedModels``), or None when it names none."""
    settings = snapshot.get("settings") if isinstance(snapshot, Mapping) else None
    found = settings.get("confirmedModels") if isinstance(settings, Mapping) else None
    if not isinstance(found, (list, tuple)) or not found or not all(isinstance(name, str) and name for name in found):
        return None
    return list(found)


def model_unchanged_result(db, tenant_id, document, confirmed: list[str] | None) -> dict:
    """Every model (or, for a field found by rules, reader version) recorded on the document's current fields is one
    the policy was confirmed with."""
    names, error = _guarded(db, "the model names", lambda: _models(db, tenant_id, document["id"]))
    if error is not None:
        return _result([CHECK_UNAVAILABLE])
    recorded = sorted({name for name in names if name})
    codes = []
    if not names:
        codes.append(NO_FIELDS)
    if any(not name for name in names):
        codes.append(MODEL_NOT_RECORDED)
    if confirmed is None:
        codes.append(MODELS_NOT_CONFIRMED)
    elif any(name not in confirmed for name in recorded):
        codes.append(MODEL_NOT_CONFIRMED)
    return _result(codes, models=recorded, confirmed=confirmed or [])


def explain(db, tenant_id, document_id, *, snapshot: Mapping | None = None) -> dict[str, dict]:
    """Every controls fact for one document of one company: ``{fact: {"passed", "codes", "details"}}``."""
    document = _document(db, tenant_id, document_id)
    if document is None:
        return {name: _result([DOCUMENT_NOT_FOUND]) for name in NAMES}
    reasons, _error = _guarded(db, "readiness", lambda: _readiness(db, tenant_id, document))
    # With reasons None (readiness failed), each fact below tries again and records check_unavailable itself.
    return {
        FIELDS_VERIFIED: fields_verified_result(db, tenant_id, document, reasons),
        NO_FLAGS: no_flags_result(db, tenant_id, document, reasons),
        NOT_SAMPLED: not_sampled_result(document),
        MODEL_UNCHANGED: model_unchanged_result(db, tenant_id, document, confirmed_models(snapshot)),
    }


# ---------------------------------------------------------------------------------------------------------------
# The facts, in AG-05's form


def _document_id(ctx: FactContext):
    inputs = ctx.inputs or {}
    return inputs.get("documentId") or inputs.get("document_id")


def _one(ctx: FactContext, run) -> bool:
    document_id = _document_id(ctx)
    if not document_id:
        return False
    document = _document(ctx.db, ctx.tenant_id, document_id)
    return document is not None and run(document)["passed"] is True


def fields_verified(ctx: FactContext) -> bool:
    return _one(ctx, lambda document: fields_verified_result(ctx.db, ctx.tenant_id, document))


def no_flags(ctx: FactContext) -> bool:
    return _one(ctx, lambda document: no_flags_result(ctx.db, ctx.tenant_id, document))


def not_sampled(ctx: FactContext) -> bool:
    return _one(ctx, not_sampled_result)


def model_unchanged(ctx: FactContext) -> bool:
    return _one(ctx, lambda document: model_unchanged_result(ctx.db, ctx.tenant_id, document,
                                                             confirmed_models(ctx.snapshot)))


FACTS = {FIELDS_VERIFIED: fields_verified, NO_FLAGS: no_flags, NOT_SAMPLED: not_sampled,
         MODEL_UNCHANGED: model_unchanged}
