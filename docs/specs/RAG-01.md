# RAG-01 · Near-match supplier lookup

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, section 9.2; use 1 of 5.13)

**RAG-01 · Near-match supplier lookup** (S, risk: low; **new in revision 3**)
- Goal and tier: find the supplier a document probably belongs to when the exact name does not match (5.13,
  use 1). Tier 3 only: it proposes a link for a person.
- Touches: new `services/agents/retrieval/__init__.py`, new `services/agents/retrieval/suppliers.py`, new
  `services/agents/playbooks/supplier_link.py`.
- Needs: AG-10. Runs after it in the same wave.
- Done when: the lookup tries the tax number printed on the document first, then trigram similarity on a
  name with company endings such as "Sdn Bhd", "Enterprise" and "Trading" removed; it returns candidates with
  a score and the basis; for a document that failed `supplier_known` it stores a tier 3 proposal to link the
  best candidate; a near match never makes `supplier_known` pass; the company comes from the actor; the
  threshold is a setting, tuned on the world's labelled suppliers.
- Measure: on the world's name variants (spelling, spacing, "S/B", a missing ending), how many are found and
  how many proposals are wrong; zero cases where a look-alike supplier passes `supplier_known`.

The rule it serves (5.13): **retrieval informs; it never authorises.** A near-match supplier is a proposal for
a person, because a look-alike name is exactly what an invoice fraud uses.

## What was built

### The lookup (`services/agents/retrieval/suppliers.py`)

`candidates(db, actor, *, name, tax_numbers=(), limit=5, minimum=None)` returns the company's active suppliers
the document probably belongs to, best first. Each `Candidate` has `vendor_id`, `vendor_name`, `score` and
`basis`:

1. **Tax number first** (basis `tax_number`, score 1). The numbers the document prints for its supplier
   (`supplier_tax_id`, `supplier_tin`, `supplier_sst_id`, `supplier_registration_id` and the `seller_*` forms,
   read only when resolved or corrected by a person, as `effective_value` reads fields) are compared with the
   numbers the company keeps for each supplier: `vendors.registration_number`, the tax keys of
   `vendors.fields` (`tin`, `taxId`, `sst`, `sstNumber`, `ssm`, ...) and the notes a contacts import writes
   to `supplier_contacts` (`{"tin": ..., "sst": ...}`). Both sides keep letters and digits only, upper case;
   a value shorter than 6 characters is ignored.
2. **Then the name** (basis `name_similarity`). The name read from the document and each supplier's name are
   normalised (`normalize_vendor_name`) and their company endings are removed from the end only, longest
   first, until none is left: `sdn bhd`, `s b` (S/B), `sdnbhd`, `bhd`, `berhad`, `enterprise(s)`, `ent`,
   `trading`, `trdg`, `plt`, `p l t`, `llp`, `company`, `co`, `ltd`, `limited`, `inc`. A name is never
   stripped to nothing. The score is `pg_trgm` `similarity()` between the two stripped names, worked out in
   one query per document over the company's suppliers. A supplier scoring below the threshold is not listed.

A supplier is listed once, under its best basis. `best(found)` picks the one candidate to propose: one
tax-number match wins; two or more are a tie; without one, the top name score must beat the next. A tie
proposes nothing.

**The company comes from the actor.** There is no tenant argument: `tenant_of(actor)` reads
`actor["tenant_id"]` and refuses (`LookupRefused`) an actor with no company, such as a super admin. Every query
filters by it. Only active suppliers (`vendors.is_active`) are candidates.

**The threshold is a setting**: `SUPPLIER_NEAR_MATCH_THRESHOLD`, default `0.7` (`DEFAULT_THRESHOLD`), tuned
below. A value that is not a number, or above 1, falls back to the default; a value below `0.6`
(`MIN_THRESHOLD`) is raised to it.

### The proposal (`services/agents/playbooks/supplier_link.py`)

For each ready supplier bill (the Bills agent's set: accounts payable, kind `bill` or `invoice`, status
`extracted` or `exception`, a current extraction) whose current revision has no link proposal yet, newest first,
up to 200 per run:

- `supplier_known`'s own reading (`facts/suppliers.linked_supplier`) decides whether a proposal is wanted. Only a
  bill that fails with exactly `supplier_not_known` gets one. A known supplier, a bill that names no supplier, an
  inactive supplier (`supplier_inactive`: a person reactivates it) or an unreadable list
  (`check_unavailable`) gets none.
- The lookup runs with the company's Bills agent as the actor. With a single best candidate, the playbook stores
  one `agent_actions` row: agent `bills`, action `supplier.link_near_match`, **tier 3**, **mode `shadow`**,
  effect class `draft`, subject the document, arguments `{documentId, contentRevision, vendorId}`, reasons
  `near_match_needs_person` and `basis:<basis>`, evidence `{basis, score, modelCalls: 0}`. The proposal holds
  `supplierKnown` (`passed: false` and its codes), `link` and up to 5 `candidates` (each `vendorId`, `score`,
  `basis`) and the `threshold` used. It holds no names: they stay in the document and the supplier list.
- One `agent_runs` row per run that proposes something (mode shadow, no model, no provider).

`supplier.link_near_match` is not a registered action, so the runner can never run it, and AG-11's shadow
guard refuses a person's approval or rejection (`AGENT_ACTION_SHADOW`). Nothing else is written: no record, no
supplier, no supplier memory, no document change. `supplier_known` keeps failing until a person links the
supplier.

The dispatcher finds the playbook by folder (AG-08). `queue(db, tenant_id)` adds one job per company (dedupe
key `supplier_link.shadow@company`); with `AGENTS` off, the company stop switch set or the Bills agent paused,
it adds nothing, and a run returns `stopped`. `run()` with `AGENTS` off reads nothing.

### `supplier_known` is unchanged

`services/agents/facts/suppliers.py` is not in this diff and does not import the retrieval module. Its rule
stays: approved supplier memory, then an exact match on the normalised name. The tests check, through the real
fact, that look-alikes never pass it, before and after a proposal is stored.

## Decisions made while building

- **`pg_trgm` needs no migration.** `database/PostgreSQL Database schema.sql` line 86 already has
  `CREATE EXTENSION IF NOT EXISTS pg_trgm`, and plan 5.13 records it as installed. This package has no schema
  change, so it does not touch the schema file RBAC-03 changes this round.
- **Endings are removed in Python, the score comes from `pg_trgm`.** The same stripping applies to both names,
  and the query is one `unnest` over the company's suppliers. A trigram index on a stripped-name column would
  need a migration; at tens to hundreds of suppliers per company it is not needed. See the follow-ups.
- **The threshold is an environment setting, not a company policy setting.** Company settings are a closed
  list in `policy_store.py` (AG-05), outside Touches and changed by RBAC-03 this round. The conservative choice
  is one platform setting with a floor; a per-company value is a follow-up.
- **No proposal when the top is shared.** Two suppliers that differ only by their company form ("Kedai Ali
  Trading" and "Kedai Ali Enterprise") both strip to "kedai ali". The agent does not choose between them; a
  person does in review, as today. The same holds for one tax number on two suppliers.
- **No proposal without a candidate.** A "no supplier found" row would add nothing a person does not already see
  in review. Bills with no candidate are looked at again on the next run; runs take the newest 200 first, so
  new bills are never starved by old ones.
- **Tier 3 always, without asking the policy.** The plan fixes the tier ("Tier 3 only: it proposes a link for a
  person"), and there is no lane for linking.
- **Ids and scores only in the agent log**, as AG-11 does: the supplier names and the name read from the bill
  stay in their own tables.
- **The tuning and the hold-out are separate.** The threshold was chosen on companies co1-co5 of
  `build_world("full")` and is reported on co6-co10 (AGENTS.md: accuracy claims use the hold-out).
- **"P.L.T" is an ending.** In tuning, the short form of "PLT" written with dots kept 2 of 56 variants below the
  threshold; it is a real way the form is written, so it was added.
- **The test file is outside Touches.** `tests/integration/test_supplier_link_postgres.py` is new; AGENTS.md's
  definition of done asks for Postgres tests in `tests/integration/test_*_postgres.py`.

## Tuning (companies co1-co5)

Every supplier of the five companies was loaded as the company keeps it after a contacts import (SSM in
`registration_number`, TIN and SST in `supplier_contacts` notes). For each supplier: four variants (one letter
dropped from its longest word; the first two words joined; the ending in its short form, "S/B", "Trdg", "Ent",
"P.L.T"; the ending missing), two look-alikes (another company form; one letter swapped for a look-alike
character), and one bill printing its TIN under an unrelated name. Every other company's suppliers were
"strangers": names this company does not have, so any proposal for them is wrong.

| Threshold | Variants found (of 280, incl. 56 by TIN) | Wrong | Stranger names proposed (of 233) | Look-alikes passing `supplier_known` |
|---|---|---|---|---|
| 0.60 | 280 | 0 | 4 | 0 |
| 0.65 | 280 | 0 | 1 | 0 |
| **0.70** | **280** | **0** | **0** | **0** |
| 0.75 | 279 | 0 | 0 | 0 |

0.70 is the lowest threshold with no stranger proposed; it became `DEFAULT_THRESHOLD`.

## Measure (hold-out, companies co6-co10, threshold 0.70)

From `test_measure_on_the_worlds_hold_out_suppliers` (name variants; the tax-number case is in the tuning table
and its own test):

| | Count |
|---|---|
| Name variants that are not an exact normalised match | 182 |
| Found (the proposal links the right supplier) | **180** (98.9%) |
| Wrong proposals | **0** |
| Missed (no proposal; a person picks, as today) | 2 |
| Variants that are an exact normalised match (`supplier_known` passes; nothing proposed) | 5 |
| Other companies' supplier names | 472, **0 proposed** |
| Look-alikes (another company form, one look-alike letter) | 96: 94 proposed for a person, 2 not |
| **Look-alikes or other companies' names passing `supplier_known`** | **0** |

The two misses are a spelling and a spacing variant of one co9 supplier, scoring 0.65 and 0.67.

**A limit to know:** trigram scores are low for short names. On a two-word name such as "Kedai Ali", one changed
letter scores 0.54 to 0.67, below the threshold, so no proposal is made; a person still links it in review. The
world's supplier names are four to five words long.

## How it was checked

```
$env:TEST_DATABASE_URL = "postgresql://postgres:<DB_PASSWORD>@127.0.0.1:<port>/accounting_test"
.venv\Scripts\python -m pytest tests/integration/test_supplier_link_postgres.py -q -p no:cacheprovider
8 passed
```

- `test_company_endings_are_removed_from_the_end_only`, `test_the_threshold_is_a_setting_with_a_floor`.
- `test_the_tax_number_comes_first_then_the_name`: a printed TIN (written with spaces) beats a closer name; the
  SSM number counts; a 5-character number never matches; an unrelated name finds nothing.
- `test_only_the_actors_company_and_its_active_suppliers_are_candidates`: another company's identical supplier
  and an inactive one are never candidates; an actor with no company is refused.
- `test_a_look_alike_supplier_never_passes_supplier_known`: four look-alikes of "Kedai Runcit Ali Bin Abu
  Enterprise" (another company form, two one-letter changes, a missing space) fail the real `supplier_known`
  before and after the playbook stores its four tier 3 shadow proposals; the exact name passes and gets none;
  a person's approval is refused (`AGENT_ACTION_SHADOW`); no record is written.
- `test_no_proposal_without_a_single_best_candidate`: a tie on the name, a tie on the TIN, nothing close, no
  name, an inactive supplier: no proposal and no run row.
- `test_through_the_dispatcher_once_per_revision_and_never_when_off_or_stopped`: found by folder, one job per
  company, one proposal per revision, a new revision gets its own; the stop switch and `AGENTS` off stop it.
- `test_measure_on_the_worlds_hold_out_suppliers`: the table above.

Lint and types:

```
.venv\Scripts\python -m ruff check services/agents/retrieval services/agents/playbooks/supplier_link.py tests/integration/test_supplier_link_postgres.py
All checks passed!
.venv\Scripts\python -m mypy services/agents/retrieval/suppliers.py services/agents/playbooks/supplier_link.py --ignore-missing-imports --explicit-package-bases --follow-imports=silent
Success: no issues found in 2 source files
```

Full suite without a database, this branch against `origin/features` 32e144b, run the same way: see the pull
request.

## What was not tested

- Real supplier names and real documents (synthetic data only, ADR 0005). Real names may be shorter than the
  world's, where trigram scores are weaker (see the limit above).
- A company with thousands of suppliers: the lookup reads the company's active suppliers once per bill.
- The hosted database. `pg_trgm` is in the schema file; it was not checked on Neon.
- No screen shows the proposals yet.

## Follow-ups (not in this diff)

1. **Nothing queues the job yet.** The hourly Bills scan (`services/agents/jobs/bills_scan.py`, outside Touches)
   should call `supplier_link.queue(db, tenant_id)` next to `bills.queue_ready`. Until then the playbook runs
   only when something queues it.
2. A per-company threshold through the autonomy settings (`policy_store.py`), if companies need different ones.
3. A trigram index on a stripped-name column (a migration) if a company's supplier list grows large.
4. A screen for a person to accept the link: link the record's supplier and, with approval, teach supplier
   memory (`security/supplier_memory.learn_from_approval`), so the next bill passes `supplier_known` the
   ordinary way.
5. Meaning-based matching (plan 5.13 "later") for names that share no letters, such as translations.
