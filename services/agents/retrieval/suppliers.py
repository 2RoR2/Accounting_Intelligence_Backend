"""Near-match supplier lookup (plan 5.13 use 1; RAG-01, docs/specs/RAG-01.md).

Finds the existing suppliers a document probably belongs to when its supplier name does not match one exactly:

1. the tax number printed on the document, matched against the tax and registration numbers the company keeps
   for its suppliers (``vendors.registration_number``, the tax keys of ``vendors.fields`` and of the notes a
   contacts import writes to ``supplier_contacts``);
2. then ``pg_trgm`` similarity on the name with company endings removed ("Sdn Bhd", "S/B", "Enterprise",
   "Trading", "PLT" ...).

Each candidate carries a score and its basis (``tax_number`` or ``name_similarity``). The company is the actor's;
there is no tenant argument. Only active suppliers are candidates. Nothing here writes.

**Retrieval informs; it never authorises.** A candidate is something to show a person. ``supplier_known``
(``services/agents/facts/suppliers.py``) does not read this module, and a near match never makes it pass: a
look-alike name is exactly what an invoice fraud uses.

The score threshold is a setting, ``SUPPLIER_NEAR_MATCH_THRESHOLD`` (default ``DEFAULT_THRESHOLD``, tuned on the
synthetic world's labelled suppliers; never below ``MIN_THRESHOLD``).
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from validation.matching.vendor_matching import normalize_vendor_name

log = logging.getLogger(__name__)

TAX_NUMBER = "tax_number"
NAME_SIMILARITY = "name_similarity"

THRESHOLD_SETTING = "SUPPLIER_NEAR_MATCH_THRESHOLD"
DEFAULT_THRESHOLD = 0.7  # tuned on the world's labelled suppliers, companies co1-co5 (docs/specs/RAG-01.md)
MIN_THRESHOLD = 0.6  # a setting below this is raised to it: lower scores are mostly names sharing a trade word
LIMIT = 5

# Company endings, as words after normalize_vendor_name (which turns "Sdn. Bhd." into "sdn bhd" and "S/B" into
# "s b"). They are removed from the end of a name only, longest first, until none is left.
ENDINGS = tuple(sorted({
    ("sdn", "bhd"), ("s", "b"), ("sdnbhd",), ("sb",), ("bhd",), ("berhad",), ("sdn",),
    ("enterprise",), ("enterprises",), ("ent",), ("trading",), ("trdg",), ("plt",), ("p", "l", "t"), ("llp",),
    ("company",), ("co",), ("ltd",), ("limited",), ("inc",),
}, key=lambda words: (-len(words), words)))

# The tax and registration numbers a document may print, by stored field key.
DOCUMENT_TAX_KEYS = ("supplier_tax_id", "supplier_tin", "supplier_sst_id", "supplier_registration_id",
                     "supplier_registration_number", "seller_tin", "seller_tax_id", "seller_sst_id",
                     "seller_registration_id")
# The keys a supplier's own record may keep them under (``vendors.fields``, contacts-import notes).
SUPPLIER_TAX_KEYS = ("tin", "taxId", "tax_id", "taxNumber", "sst", "sstNumber", "sst_number", "ssm",
                     "registrationNumber", "registration_number", "brn")
MIN_TAX_LENGTH = 6  # shorter values are too easy to share by chance


@dataclass(frozen=True)
class Candidate:
    vendor_id: str
    vendor_name: str
    score: float
    basis: str

    def as_dict(self) -> dict:
        """Id, score and basis: what the agent log stores. The name stays in the supplier list."""
        return {"vendorId": self.vendor_id, "score": round(self.score, 4), "basis": self.basis}


class LookupRefused(ValueError):
    """The actor has no company, so there is nothing to look up in."""


def tenant_of(actor: Mapping) -> str:
    """The company to look in: the actor's, never an argument."""
    tenant = (actor or {}).get("tenant_id")
    if tenant is None:
        raise LookupRefused("The actor has no company.")
    return str(tenant)


def threshold() -> float:
    """The setting, or the default when it is missing or not a number; never below ``MIN_THRESHOLD``."""
    raw = os.getenv(THRESHOLD_SETTING, "").strip()
    if not raw:
        return DEFAULT_THRESHOLD
    try:
        value = float(raw)
    except ValueError:
        log.warning("%s is not a number; using %s", THRESHOLD_SETTING, DEFAULT_THRESHOLD)
        return DEFAULT_THRESHOLD
    if math.isnan(value) or value > 1:  # not a number, or a score no name can reach
        log.warning("%s is out of range; using %s", THRESHOLD_SETTING, DEFAULT_THRESHOLD)
        return DEFAULT_THRESHOLD
    return max(value, MIN_THRESHOLD)


def strip_endings(name: str | None) -> str:
    """The normalised name with company endings removed from its end ("Kedai Ali Sdn. Bhd." -> "kedai ali")."""
    words = normalize_vendor_name(name or "").split()
    changed = True
    while changed and words:
        changed = False
        for ending in ENDINGS:
            if len(words) > len(ending) and tuple(words[-len(ending):]) == ending:
                words = words[:-len(ending)]
                changed = True
                break
    return " ".join(words)


def tax_key(value) -> str | None:
    """A tax or registration number as compared: letters and digits only, upper case; None when too short."""
    if value is None or isinstance(value, (bool, dict, list)):
        return None
    key = re.sub(r"[^0-9A-Za-z]", "", str(value)).upper()
    return key if len(key) >= MIN_TAX_LENGTH else None


def _field_value(row: Mapping):
    """A field as read, under the same rule as ``effective_value``: a person's value, or a resolved one."""
    corrected = row.get("corrected_at") is not None and row.get("corrected_by") is not None
    if not corrected and (row.get("extraction_state") != "resolved" or row.get("resolution") == "candidate_for_review"):
        return None
    value = row.get("current_value")
    return row.get("normalized_value") if value is None and not corrected else value


def document_tax_numbers(fields: Iterable[Mapping]) -> list[str]:
    """The tax and registration numbers the document prints for its supplier, as compared."""
    found = []
    for row in fields:
        if row.get("field_key") in DOCUMENT_TAX_KEYS:
            key = tax_key(_field_value(row))
            if key and key not in found:
                found.append(key)
    return found


def _mapping(value) -> Mapping:
    if isinstance(value, Mapping):
        return value
    if isinstance(value, str) and value.strip().startswith("{"):
        try:
            loaded = json.loads(value)
        except ValueError:
            return {}
        return loaded if isinstance(loaded, Mapping) else {}
    return {}


def _supplier_numbers(vendor: Mapping, notes: Sequence) -> set[str]:
    values = [vendor.get("registration_number")]
    values += [_mapping(vendor.get("fields")).get(key) for key in SUPPLIER_TAX_KEYS]
    for note in notes:
        values += [_mapping(note).get(key) for key in SUPPLIER_TAX_KEYS]
    return {key for key in (tax_key(value) for value in values) if key}


def _suppliers(db, tenant_id: str) -> list[dict]:
    vendors = [dict(row) for row in db.execute("""SELECT id::text AS id, vendor_name, registration_number, fields
        FROM vendors WHERE tenant_id=%s AND is_active ORDER BY vendor_name, id""", (tenant_id,)).fetchall()]
    notes: dict[str, list] = {}
    for row in db.execute("""SELECT vendor_id::text AS vendor_id, notes FROM supplier_contacts
            WHERE tenant_id=%s""", (tenant_id,)).fetchall():
        notes.setdefault(row["vendor_id"], []).append(row["notes"])
    for vendor in vendors:
        vendor["numbers"] = _supplier_numbers(vendor, notes.get(vendor["id"], ()))
    return vendors


def candidates(db, actor: Mapping, *, name: str | None, tax_numbers: Iterable[str] = (), limit: int = LIMIT,
               minimum: float | None = None) -> list[Candidate]:
    """The company's active suppliers the document probably belongs to, best first.

    Suppliers whose tax or registration number matches one the document prints come first (score 1, basis
    ``tax_number``); then suppliers whose name, endings removed, scores at least ``minimum`` (the setting when
    None) on ``pg_trgm`` similarity (basis ``name_similarity``). A supplier is listed once, under its best basis.
    """
    tenant_id = tenant_of(actor)
    floor = threshold() if minimum is None else minimum
    vendors = _suppliers(db, tenant_id)
    if not vendors:
        return []
    wanted = {key for key in (tax_key(value) for value in tax_numbers) if key}
    by_tax = [Candidate(v["id"], v["vendor_name"], 1.0, TAX_NUMBER) for v in vendors if wanted & v["numbers"]]
    seen = {c.vendor_id for c in by_tax}
    by_name: list[Candidate] = []
    query = strip_endings(name)
    if query:
        names = {v["id"]: v for v in vendors if v["id"] not in seen}
        ids = list(names)
        stripped = [strip_endings(names[i]["vendor_name"]) for i in ids]
        rows = db.execute("""SELECT t.id, similarity(%s, t.name)::float AS score
            FROM unnest(%s::text[], %s::text[]) AS t(id, name) WHERE t.name <> ''""",
                          (query, ids, stripped)).fetchall() if ids else []
        by_name = sorted((Candidate(r["id"], names[r["id"]]["vendor_name"], float(r["score"]), NAME_SIMILARITY)
                          for r in rows if float(r["score"]) >= floor),
                         key=lambda c: (-c.score, c.vendor_name, c.vendor_id))
    return (by_tax + by_name)[:max(limit, len(by_tax))]


def best(found: Sequence[Candidate]) -> Candidate | None:
    """The one candidate to propose, or None when there is none or the top is shared (a person must choose).

    One tax-number match wins; two or more are a tie. Without one, the top name score must beat the next.
    """
    by_tax = [c for c in found if c.basis == TAX_NUMBER]
    if by_tax:
        return by_tax[0] if len(by_tax) == 1 else None
    by_name = sorted((c for c in found if c.basis == NAME_SIMILARITY), key=lambda c: -c.score)
    if not by_name:
        return None
    if len(by_name) > 1 and by_name[1].score >= by_name[0].score:
        return None
    return by_name[0]
