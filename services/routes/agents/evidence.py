"""Evidence packs: build one, list them, and fetch its two files (EVD-01, docs/specs/EVD-01.md).

POST /api/agents/evidence-packs                      build a pack now and store it as a new version
GET  /api/agents/evidence-packs                      the company's packs, newest first (?limit=)
GET  /api/agents/evidence-packs/{pack_id}            one pack's details and hashes
GET  /api/agents/evidence-packs/{pack_id}/workbook   the Excel working paper
GET  /api/agents/evidence-packs/{pack_id}/page       the one-page PDF
GET  /api/agents/evidence-packs/{pack_id}/figures    its figures, and the entries of one (?figure=&limit=&offset=)

A pack is built only when a signed-in local admin or accountant of the company asks. A Super Admin is refused, as on
the other agent routes. Every query filters by the caller's company; another company's id answers 404 like a missing
one. Building reads the books in a read-only transaction and writes only the pack and the agent log.
"""
from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from main import connect, require_workspace_user, tenant_scope
from security.refusals import refuse
from services.evidence import PackError, PackRefusal, pack
from services.evidence.figures import KEYS

ROLES = frozenset({"local_admin", "accountant"})
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class BuildInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: Literal["bank_reconciliation"]
    asOf: date
    bankAccountRef: str | None = Field(default=None, min_length=1, max_length=200)
    accountId: UUID | None = None
    actionId: UUID | None = None  # the agent's action this pack is evidence for


def _caller(request: Request) -> dict:
    user = require_workspace_user(request)
    tenant = tenant_scope(user)
    if tenant is None:
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED", "Evidence packs are open to the company's own users only.",
                     why="no_company_for_this_user")
    if user["role"] not in ROLES:
        raise refuse(request, 403, "EVIDENCE_ROLE", "Your role cannot do this.", why=f"route_role:{user['role']}")
    return {**user, "tenant_id": tenant}


def _refused(request: Request, exc: PackRefusal):
    return refuse(request, exc.status, exc.code, exc.message)


def _api(row) -> dict:
    return {
        "id": str(row["id"]), "template": row["template"], "version": row["version"],
        "bankAccountRef": row["bank_account_ref"], "accountId": str(row["ledger_account_id"]),
        "periodStart": row["period_start"].isoformat() if row["period_start"] else None,
        "periodEnd": row["period_end"].isoformat(),
        "inputSha256": row["input_sha256"], "workbookSha256": row["workbook_sha256"], "pdfSha256": row["pdf_sha256"],
        "review": {"status": row["review_status"], "reviewer": row["reviewer_name"],
                   "reviewedOn": row["reviewed_on"].isoformat() if row["reviewed_on"] else None},
        "agentKey": row["agent_key"], "actionId": str(row["action_id"]), "builtBy": str(row["built_by"]),
        "createdAt": row["created_at"].isoformat(),
    }


def build_evidence_pack(data: BuildInput, request: Request):
    person = _caller(request)
    try:
        return _api(pack.create(connect, person, template=data.template, as_of=data.asOf,
                                bank_account_ref=data.bankAccountRef, account_id=data.accountId, action_id=data.actionId))
    except PackRefusal as exc:
        raise _refused(request, exc) from None
    except PackError as exc:
        raise refuse(request, 422, "EVIDENCE_NOT_FAITHFUL", "The pack was not made: its figures do not agree with the "
                     "books it was built from. Tell your admin the request ID.", why=str(exc)) from None


def list_evidence_packs(request: Request, limit: int = Query(50, ge=1, le=200)):
    person = _caller(request)
    with connect() as db:
        return {"items": [_api(row) for row in pack.list_packs(db, person["tenant_id"], limit)]}


def _fetch(request: Request, pack_id: UUID, file: str | None = None) -> dict:
    person = _caller(request)
    with connect() as db:
        try:
            return pack.fetch_pack(db, person, pack_id, file)
        except PackRefusal as exc:
            raise _refused(request, exc) from None


def get_evidence_pack(pack_id: UUID, request: Request):
    return _api(_fetch(request, pack_id))


def _file(row, content, media_type: str, extension: str) -> Response:
    name = f"bank-reconciliation-evidence-{row['period_end']}-v{row['version']}.{extension}"
    return Response(bytes(content), media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff"})


def get_evidence_workbook(pack_id: UUID, request: Request):
    row = _fetch(request, pack_id, "workbook")
    return _file(row, row["workbook"], XLSX, "xlsx")


def get_evidence_page(pack_id: UUID, request: Request):
    row = _fetch(request, pack_id, "page")
    return _file(row, row["pdf"], "application/pdf", "pdf")


def get_evidence_figures(pack_id: UUID, request: Request, figure: Literal[KEYS] | None = None,  # type: ignore[valid-type]
                         limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    person = _caller(request)
    try:
        row = pack.fetch_figures(connect, person, pack_id, figure, limit, offset)
    except PackRefusal as exc:
        raise _refused(request, exc) from None
    except PackError as exc:
        raise refuse(request, 422, "EVIDENCE_NOT_FAITHFUL", "The figures of this pack cannot be read back from its "
                     "workbook. Tell your admin the request ID.", why=str(exc)) from None
    return {"packId": str(row["id"]), "version": row["version"], "periodEnd": row["period_end"].isoformat(),
            "workbookSha256": row["workbook_sha256"], "figures": row["figures"], "entries": row["entries"]}


def register(router, handlers):
    router.add_api_route("/api/agents/evidence-packs", build_evidence_pack, methods=["POST"], status_code=201)
    router.add_api_route("/api/agents/evidence-packs", list_evidence_packs, methods=["GET"])
    router.add_api_route("/api/agents/evidence-packs/{pack_id}", get_evidence_pack, methods=["GET"])
    router.add_api_route("/api/agents/evidence-packs/{pack_id}/workbook", get_evidence_workbook, methods=["GET"])
    router.add_api_route("/api/agents/evidence-packs/{pack_id}/page", get_evidence_page, methods=["GET"])
    router.add_api_route("/api/agents/evidence-packs/{pack_id}/figures", get_evidence_figures, methods=["GET"])
