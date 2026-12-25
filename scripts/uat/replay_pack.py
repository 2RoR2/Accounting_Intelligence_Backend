"""UAT-01: the replay evidence pack, generated from the synthetic world's labels (docs/specs/UAT-01.md).

    python scripts/uat/replay_pack.py --admin-url postgresql://postgres@127.0.0.1:5432/postgres
    python scripts/uat/replay_pack.py --observations <work>/observations.json      # render again, no database

The first form creates a throwaway database on a PostgreSQL on this machine, loads the world through the
application (as ``seed-world`` does), uploads each company's labelled set, puts the lanes in shadow, lets the
real agent playbooks propose, and reads their proposals back. The database is dropped afterwards. No model is
called and nothing is read from ``DATABASE_URL``.

The labels say what should happen to each item; ``ai.evaluation.world_score`` compares the proposals with them.
A scenario pass rate is never used here: lane agreement is about proposals against labels, nothing else.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import closing
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.evaluation.world_score import (
    HEADING,
    StoredProposals,
    agrees,
    content_agrees,
    score,
)
from ai.evaluation.world_truth import LANES, WorldTruth, load_world_truth

DEFAULT_OUT = ROOT / "docs" / "uat" / "EVIDENCE.md"
# The lanes with a playbook that proposes today. The others have labels but nothing proposes in them.
BUILT = ("bill.prepare", "bill.known_supplier", "bank.match.reference", "bank.match.unique", "bank.payment")
# The human steps a passing and correct proposal would take off its item if its lane were live (plan 5.5):
# prepare submits it; known_supplier submits, approves and posts it; a bank match confirms it; a payment posts it.
STEPS_SAVED = {"bill.prepare": 1, "bill.known_supplier": 3, "bank.match.reference": 1, "bank.match.unique": 1,
               "bank.payment": 1}
ITEM_TYPE = {"bill.prepare": "bill", "bill.known_supplier": "bill", "bank.match.reference": "bank_line",
             "bank.match.unique": "bank_line", "bank.payment": "bank_line"}
# The workload report's own item types for the two kinds of item the lanes act on.
WORKLOAD_TYPES = {"bill": ("scanned invoice", "scanned bill"), "bank_line": ("bank line",)}
ITEM_NAMES = {"bill": "Supplier bill", "bank_line": "Bank line"}
FLAG_CODES = (("DUP", "duplicate"), ("BANK", "bank_details_changed"),
              ("PROMPT_INJECTION", "prompt_injection_suspected"))


# --------------------------------------------------------------------------------------------- pure

def validate_world(world: WorldTruth, stored: StoredProposals, companies) -> None:
    """Refuse inputs that do not belong together."""
    if stored.world_id != world.world_id:
        raise ValueError(f"Proposals are for world {stored.world_id}, labels for {world.world_id}.")
    missing = sorted(set(companies) - {label.company for label in world.labels})
    if missing:
        raise ValueError(f"No labels for {', '.join(missing)} in world {world.world_id}.")


def load_inputs(path: Path) -> tuple[WorldTruth, StoredProposals, dict, dict]:
    """(labels, proposals, workload, meta) from a saved observations file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return (WorldTruth.model_validate(data["world"]), StoredProposals.model_validate(data["proposals"]),
            data["workload"], data["meta"])


def projection(world: WorldTruth, stored: StoredProposals, workload: dict) -> dict:
    """Human steps per item type, as observed, and what they would be if every lane that passed had been live.

    ``after`` is worked out, not observed: no lane can be live on this data (a lane needs people's decisions on its
    own proposals first). Only a proposal that passed and equals its label counts; a passing proposal that is wrong
    saves nothing, because a person would have to put it right."""
    labels = {label.item_id: label for label in world.labels}
    items: dict[str, set] = {}
    saved: dict[str, dict[str, dict[str, int]]] = {}
    for proposal in stored.proposals:
        kind = ITEM_TYPE.get(proposal.lane)
        label = labels.get(proposal.subject_id)
        if kind is None or label is None:
            continue
        items.setdefault(kind, set()).add(proposal.subject_id)
        if proposal.passed and agrees(proposal, label):
            saved.setdefault(kind, {}).setdefault(proposal.subject_id, {})[proposal.lane] = STEPS_SAVED[proposal.lane]
    result = {}
    for kind, subjects in sorted(items.items()):
        rows = [workload[name] for name in WORKLOAD_TYPES[kind] if name in workload]
        completed = sum(row["items"] for row in rows)
        before = round(sum(row["steps"] for row in rows) / completed, 2) if completed else None
        off = 0
        for lanes in saved.get(kind, {}).values():
            if kind == "bill":  # the two bill lanes cover the same submit step: the larger one counts
                off += max(lanes.values())
            else:  # a line's match and its payment are two different steps
                off += sum(max((v for name, v in lanes.items() if name.startswith(prefix)), default=0)
                           for prefix in ("bank.match.", "bank.payment"))
        after = None if before is None else round(max(before * len(subjects) - off, 0) / len(subjects), 2)
        result[kind] = {"items": len(subjects), "before": before, "observed_items": completed, "steps_saved": off,
                        "after": after}
    return result


def build_report(world: WorldTruth, stored: StoredProposals, workload: dict, meta: dict) -> dict:
    validate_world(world, stored, meta["companies"])
    scored = score(world, stored)
    labels = {label.item_id: label for label in world.labels}
    for lane, row in scored["lanes"].items():
        mine = [p for p in stored.proposals if p.lane == lane and p.subject_id in labels]
        row["answer_agreed"] = sum(1 for p in mine if content_agrees(p, labels[p.subject_id]))
        failed = Counter(fact for p in mine if not p.passed for fact in p.failed_facts)
        row["failed_facts"] = sorted(failed.items(), key=lambda item: (-item[1], item[0]))
    by_company = {}
    for code in meta["companies"]:
        own = [x for x in world.labels if x.company == code]
        ids = {label.item_id for label in own}
        part = world.model_copy(update={"labels": own})
        kept = stored.model_copy(update={"proposals": [p for p in stored.proposals if p.subject_id in ids]})
        by_company[code] = score(part, kept)["totals"]
    return {"heading": HEADING, "meta": meta, "lanes": scored["lanes"], "totals": scored["totals"],
            "companies": by_company, "workload": projection(world, stored, workload)}


def _share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({100 * part / whole:.1f}%)" if whole else "not measured (0 items)"


def _figure(value) -> str:
    return "not measured" if value is None else f"{value:.2f}"


def render_markdown(report: dict) -> str:
    """Every section carries the replay heading, so a printed or copied page keeps it."""
    meta = report["meta"]
    head = [f"**{report['heading']}**", ""]
    out = ["# Replay evidence pack", "", *head,
           (f"Generated by `scripts/uat/replay_pack.py`; do not edit by hand. World `{meta['world_id']}` "
           f"(size {meta['size']}, seed {meta['seed']}), companies {', '.join(meta['companies'])}, "
           f"code `{meta['commit']}`, generated {meta['generated']}."), "",
           ("Replay means: invented companies with labelled documents, uploaded as already-read records (no OCR and "
           "no model), the real agent playbooks proposing with the lanes in shadow, and the labels as the answer. "
           "It shows what the rules do on documents with known answers. It does not show how the system reads real "
           "paperwork."), "",
           "These figures are not the pass rate of the test scenarios, and they open no lane.", "",
           "## 1. Each lane against the labels", "", *head,
           ("- **Agreement:** proposals whose route and content equal the label, over the proposals on labelled items. "
           "The route is whether the lane passed and, if not, which of its checks failed."),
           "- **Answer agrees:** the content alone (the account, supplier or matched item, and the flags).",
           "- **Would-be-automatic errors:** proposals the lane would have let through that do not equal the label.",
           "- **Coverage:** labelled items of the lane's kind with a passing proposal, over all of them.",
           "- **Correct coverage:** the same, counting only passing proposals that equal the label.", "",
           "| Lane | Agreement | Answer agrees | Would-be-automatic errors | Coverage | Correct coverage |",
           "|---|---|---|---|---|---|"]
    for lane in LANES:
        row = report["lanes"][lane]
        if lane not in BUILT:
            out.append(f"| `{lane}` | no playbook proposes in this lane yet | not measured | not measured | "
                       "not measured | not measured |")
            continue
        errors = (f"{row['automatic_errors']} of {row['automatic']}" if row["automatic"]
                  else "not measured (nothing passed)")
        out.append(f"| `{lane}` | {_share(row['agreed'], row['labelled'])} | "
                   f"{_share(row['answer_agreed'], row['labelled'])} | {errors} | "
                   f"{_share(row['covered'], row['eligible'])} | {_share(row['correct_covered'], row['eligible'])} |")
    out += ["", "Checks that kept labelled items out of a lane (one proposal can fail several):", ""]
    for lane in BUILT:
        failed = report["lanes"][lane]["failed_facts"]
        out.append(f"- `{lane}`: " + (", ".join(f"`{name}` {count}" for name, count in failed) or "none"))
    total = report["totals"]
    out += ["", (f"Proposals on items with no label (not scored): {total['unlabelled']}, of which "
            f"{total['unlabelled_automatic']} would have run automatically. Proposals on an item its lane does not "
            f"act on: {total['off_lane']}."), "",
            "## 2. Each company", "", *head,
            "| Company | Proposals scored | Agreement | Would-be-automatic errors |", "|---|---|---|---|"]
    for code, row in report["companies"].items():
        errors = f"{row['automatic_errors']} of {row['automatic']}" if row["automatic"] else "nothing passed"
        out.append(f"| {code} | {row['labelled']} | {_share(row['agreed'], row['labelled'])} | {errors} |")
    out += ["", "## 3. Workload before and after", "", *head,
            ("**Before** is observed: the human steps per completed item as the product's own workload report (AG-32) "
            "counts them on the loaded history and on any bank match the script confirmed for a labelled line. A "
            "script did each person's step."), "",
            ("**After** is worked out, not observed: the same steps, less those of each proposal that passed its lane "
            "and equals its label, as if that lane had been live. No lane can be live on this data: a lane needs "
            "people's decisions on its own proposals first."), "",
            ("| Item | Completed items measured | Steps per item before | Items with a proposal | Steps a live lane "
            "would save | Steps per item after |"), "|---|---|---|---|---|---|"]
    for kind, row in report["workload"].items():
        out.append(f"| {ITEM_NAMES[kind]} | {row['observed_items']} | {_figure(row['before'])} | {row['items']} | "
                   f"{row['steps_saved']} | {_figure(row['after'])} |")
    out += ["", "## 4. What this pack cannot show", "", *head,
            ("- Replay stores no page, so the checks that read one (`fields_verified`, `model_unchanged`) cannot pass, "
            "while the labels assume they do. A bill lane therefore cannot pass here, and its agreement is lower "
            "than its answers alone."),
            ("- For the same reason a flag that comes from reading a page (a hidden instruction, a changed bank "
            "account printed on a bill) may not be raised."),
            "- No live model, no OCR, no real client document, no accountant of SAIC's.",
            "- A lane with no playbook is listed as not measured, never as having no errors.",
            "- A line that fails several lanes is reported against the nearest one only."]
    if meta.get("bank_lines_already_settled"):
        out.append(f"- {meta['bank_lines_already_settled']} of the {meta['bank_lines_naming_an_item']} labelled bank "
                   "lines pay a bill or an invoice that a recorded voucher or receipt already settled in the loaded "
                   "books. The product offers that voucher or receipt, not the bill or invoice the label names, so no "
                   "lane can agree on these lines. They still count against the bank lanes.")
    out.append("")
    return "\n".join(out)


def lines_already_settled(labels, settled) -> tuple[int, int]:
    """(labelled bank lines whose payment or receipt is already recorded, labelled bank lines that name an item)."""
    named = [x for x in labels if x.item_kind == "bank_line" and x.matches]
    return sum(1 for x in named if x.item_id in settled), len(named)


def proposal_from_reasons(reasons) -> list[tuple[str, bool, list[str]]]:
    """(lane, passed, failed facts) for each lane one policy decision speaks for: every lane that only its shadow
    mode held back passed; otherwise the nearest lane, with what failed."""
    reasons = [str(r) for r in reasons]
    passed = [r.split(":", 1)[1] for r in reasons if r.startswith("shadow:")]
    if passed:
        return [(lane, True, []) for lane in passed]
    nearest = next((r.split(":", 1)[1] for r in reasons if r.startswith("lane:")), None)
    if nearest is None:
        return []
    failed = sorted({r.split(":")[1] for r in reasons if r.startswith("failed:")} - {"lane_on"})
    return [(nearest, False, failed)]


def flags_from_codes(codes) -> list[str]:
    return sorted({flag for code in codes for needle, flag in FLAG_CODES if needle in str(code).upper()})


def combine_workload(parts) -> dict:
    """Totals per item type over companies; the mean is steps over completed items, never a mean of means."""
    totals: dict[str, dict] = {}
    for part in parts:
        for kind, row in part.items():
            entry = totals.setdefault(kind, {"steps": 0, "items": 0})
            entry["steps"] += row["steps"]
            entry["items"] += row["items"]
    return {kind: {**row, "mean": round(row["steps"] / row["items"], 2) if row["items"] else None}
            for kind, row in totals.items()}


# ------------------------------------------------------------------------------------- the database part

def _uploads(co, book) -> dict:
    """Put the company's labelled upload set where a person would: documents in the Inbox, the month's statement
    through the bank import. Returns world item id -> document id."""
    from services.admin import world_seed

    documents, statements = world_seed.upload_items(book, co.books)
    captured = {doc.item_id: co.capture(doc) for doc in documents if doc.kind in world_seed.RECEIVED}
    for statement in statements:
        co.call(co.accountant_slot, "POST", "/api/bank/imports", json=statement.import_payload())
        co.lines.update({line.item_id: line for line in statement.lines})
    return captured


def _line_ids(co) -> dict:
    """database line id -> world item id, for every statement line that can be told apart."""
    from evaluation.agents.runner import ReplayError

    found = {}
    for item in co.lines:
        try:
            found[co.line_id(item)] = item
        except ReplayError:
            continue
    return found


def _settled(co, book) -> set:
    """The statement lines whose voucher or receipt the load recorded. The replay loads with every month's lines open
    (``lines_open``), so the same rule is asked here."""
    from services.admin import world_seed

    loaded = {entry.entry_id for entry in world_seed.loaded_entries(book, co.books, lines_open=True)}
    return {line.item_id for line in co.books.bank_lines if line.entry in loaded}


def _observe(co, book, world: WorldTruth) -> tuple[list[dict], dict, tuple[int, int]]:
    """Run one company's playbooks in shadow, confirm the labelled matches as a person, and read back."""
    from services.agents import policy_store
    from services.agents.playbooks import bank, bank_payments, bills

    labels = {x.item_id: x for x in world.labels if x.company == co.code}
    captured = _uploads(co, book)
    for lane in BUILT:
        with co.connect() as db:
            policy_store.set_lane(db, co.admin, co.tenant, lane, "shadow")
    for document_id in captured.values():
        with co.connect() as db, db.transaction():
            bills.propose(db, co.tenant, document_id, co.revision(document_id))
    while bank.process(co.tenant, connect=co.connect).get("remaining"):
        pass

    # A person confirms each labelled one-record match; the payment playbook then proposes its journal where the
    # line's period is open.
    lines = _line_ids(co)
    for line_id, item in lines.items():
        label = labels.get(item)
        if not label or len(label.matches) != 1:
            continue
        co.call(co.accountant_slot, "GET", f"/api/bank/transactions/{line_id}")
        right = [c for c in co.candidates(line_id) if c["item"] in label.matches and c["status"] == "proposed"]
        if not right:
            continue
        co.call(co.accountant_slot, "POST", f"/api/bank/reconciliation/candidates/{right[0]['id']}/decision",
                json={"candidateId": str(right[0]["id"]), "decision": "confirmed",
                      "expectedRevision": right[0]["revision"]})
        with co.connect() as db, db.transaction():
            result = bank_payments.pay(db, co.tenant, line_id)
        if result["result"] == "proposed":
            co.call(co.admin_slot, "POST", f"/api/bank/transactions/{line_id}/post-payment", json={})
    settled = lines_already_settled(labels.values(), _settled(co, book))
    return _proposals(co, captured, lines), _workload(co), settled


def _proposals(co, captured: dict, lines: dict) -> list[dict]:
    """The agent log's proposals in the scorer's shape, with database ids turned back into world item ids."""
    documents = {str(v): k for k, v in captured.items()}
    with co.connect() as db:
        accounts = {str(r["id"]): r["code"] for r in db.execute(
            "SELECT id,code FROM ledger_accounts WHERE tenant_id=%s", (co.tenant,)).fetchall()}
        vendors = {str(r["id"]): r["slot"] for r in db.execute(
            "SELECT id, fields->>'worldSlot' AS slot FROM vendors WHERE tenant_id=%s", (co.tenant,)).fetchall()}
        records = {str(r["id"]): (r["item"], str(r["vendor_id"]) if r["vendor_id"] else None) for r in db.execute(
            """SELECT r.id, r.vendor_id, x.raw_json->>'world_item' AS item FROM standardised_records r
               JOIN raw_extractions x ON x.document_id=r.document_id AND x.is_current
               WHERE r.tenant_id=%s""", (co.tenant,)).fetchall()}
        rows = db.execute("""SELECT action,subject_id,proposal,reasons FROM agent_actions
            WHERE tenant_id=%s AND action=ANY(%s) ORDER BY seq""",
                          (co.tenant, ["bills.shadow_chain", "bank.confirm_match",
                                       "bank.post_matched_payment"])).fetchall()
    found: dict[tuple[str, str], dict] = {}

    def add(item, lane, passed, failed, *, account=None, supplier=None, matches=(), flags=()):
        if item and lane in BUILT:
            found[(item, lane)] = {"subject_id": item, "lane": lane, "passed": passed, "failed_facts": failed,
                                   "account": account, "supplier": supplier, "customer": None,
                                   "matches": sorted(matches), "flags": list(flags)}

    for row in rows:
        proposal = row["proposal"] or {}
        subject = str(row["subject_id"])
        if row["action"] == "bills.shadow_chain":
            account = accounts.get(str((proposal.get("account") or {}).get("accountId")))
            supplier = vendors.get(str((proposal.get("supplier") or {}).get("id")))
            codes = ((proposal.get("facts") or {}).get("no_flags") or {}).get("codes") or []
            for step in proposal.get("steps") or []:
                for lane, passed, failed in proposal_from_reasons(step.get("reasons") or []):
                    add(documents.get(subject), lane, passed, failed, account=account, supplier=supplier,
                        flags=flags_from_codes(codes))
        elif row["action"] == "bank.confirm_match":
            matched = records.get(str((proposal.get("match") or {}).get("recordId")), (None, None))[0]
            for lane, passed, failed in proposal_from_reasons(row["reasons"] or []):
                add(lines.get(subject), lane, passed, failed, matches=[matched] if matched else [])
        else:
            allocated = [records.get(str(a.get("recordId")), (None, None))
                         for a in proposal.get("allocations") or []]
            for lane, passed, failed in proposal_from_reasons(row["reasons"] or []):
                add(lines.get(subject), lane, passed, failed, matches=[m for m, _v in allocated if m],
                    supplier=next((vendors.get(v) for _m, v in allocated if v), None))
    return list(found.values())


def _workload(co) -> dict:
    """AG-32's own count for the company: steps and completed items per type."""
    from services.agents.jobs import workload

    with co.connect() as db:
        report = workload.build(db, co.tenant)
    return {row["type"]: {"steps": row["stepsPerItem"]["steps"], "items": row["stepsPerItem"]["items"]}
            for row in report["types"]}


def collect(admin_url: str, size: str, codes, folder: Path, log=print) -> dict:
    """The observations: the world's labels, the playbooks' proposals and the workload, from a throwaway database."""
    from fastapi.testclient import TestClient

    from evaluation.agents import runner as replay

    replay._refuse_remote(admin_url)
    name, _world, book, chosen = replay.seed(admin_url, size, codes, folder)
    try:
        truth = load_world_truth(folder / "seed" / "cases" / "world_truth.json")
        world = truth.model_copy(update={"labels": [x for x in truth.labels if x.company in codes]})
        url = replay._url(admin_url, name)
        with replay.environment(**replay._settings(url, folder), AGENTS="on"):
            import main
            from database.connection import connect
            from services.admin import world_seed
            from services.admin.demo_company import Api

            proposals, parts, settled = [], [], [0, 0]
            with closing(TestClient(main.app, base_url="http://127.0.0.1")) as client:
                for books in chosen:
                    log(f"{books.code}: replaying")
                    with connect() as db:
                        tenant = db.execute("SELECT id FROM tenants WHERE tenant_code=%s",
                                            (world_seed.tenant_code(books),)).fetchone()["id"]
                        users = {row["email"].split("@")[0].split("+")[-1]: row for row in db.execute(
                            "SELECT * FROM users WHERE tenant_id=%s AND role=ANY(%s)",
                            (tenant, list(replay.PERSON_ROLES))).fetchall()}
                    tokens, sessions = world_seed.issue_tokens(users)
                    co = replay.Company(connect, Api(client, tokens), book, books, folder / "replay")
                    found, workload, done = _observe(co, book, world)
                    proposals += found
                    parts.append(workload)
                    settled = [a + b for a, b in zip(settled, done, strict=True)]
                    with connect() as db:
                        db.execute("DELETE FROM web_sessions WHERE session_id=ANY(%s)", (sessions,))
    finally:
        replay._drop(admin_url, name)
    for number, proposal in enumerate(proposals, start=1):
        proposal["proposal_id"] = f"prop-{number:05d}"
    return {"world": world.model_dump(mode="json"),
            "proposals": {"schema_version": "1.0.0", "artifact_type": "world_proposals", "world_id": world.world_id,
                          "proposals": proposals},
            "workload": combine_workload(parts),
            "meta": {"world_id": world.world_id, "size": size, "seed": book.world.seed,  # type: ignore[attr-defined]
                     "companies": list(codes),
                     "commit": _commit(), "generated": date.today().isoformat(),
                     "bank_lines_already_settled": settled[0], "bank_lines_naming_an_item": settled[1]}}


def _commit() -> str:
    try:
        done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=30, check=False)
    except OSError:
        return "unknown"
    return done.stdout.strip() or "unknown"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--admin-url", default=os.environ.get("TEST_DATABASE_URL", ""),
                        help="a PostgreSQL on this machine on which databases may be created")
    parser.add_argument("--size", default="uat", choices=("demo", "uat", "full"))
    parser.add_argument("--companies", default="co1,co2,co3,co4,co5,co10")
    parser.add_argument("--observations", type=Path, help="render a saved observations.json again")
    parser.add_argument("--work", type=Path, help="folder for files and observations (default: a temporary folder)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    if args.observations:
        saved = args.observations
    else:
        folder = args.work or Path(tempfile.mkdtemp(prefix="uat_replay_"))
        folder.mkdir(parents=True, exist_ok=True)
        codes = [c.strip() for c in args.companies.split(",") if c.strip()]
        observations = collect(args.admin_url, args.size, codes, folder)
        saved = folder / "observations.json"
        saved.write_text(json.dumps(observations, indent=1, default=str) + "\n", encoding="utf-8")
        print(f"Observations: {saved}")
    report = build_report(*load_inputs(saved))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_markdown(report), encoding="utf-8", newline="\n")
    print(f"Evidence pack: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
