# AG-02 result: workload baseline and lane ceilings

Run on 20 December 2026 with `scripts/agents/opportunity_report.py` (report version `ag02/1`), on `features` at
`aa6b2e1` plus this package. **Synthetic data only.** The database part ran against a throwaway PostgreSQL 18 on
this laptop (`127.0.0.1`), loaded by `manage.py migrate`, `seed-knt` and `seed-demo-company` for the services and
F&B packs. **The run against the shared database is left for Jonathan to approve**; the script refuses a database
that is not on this machine unless `--allow-remote` is given.

Every figure is `count / denominator (share)`. The full Markdown output of this run is in the pull request; the
tables below are the parts that answer the package's questions. The definitions are in `docs/specs/AG-02.md`.

## The answer in five lines

1. **The wider bank rule is where the volume is.** On the three packs the reference rule confirms 22 of 131
   lines with 0 wrong (the known baseline); the wider rule adds 66, also 0 wrong, so both together confirm
   88 of 131 (67%). On the DATA-04 world: uat 232 of 279 (83%) with 0 wrong; full 869 of 1,031 (84%) with 1
   wrong, and that one is the reference rule's known duplicate-amount case, not the wider rule's.
2. **The RM 1,000 amount limit covers under half of the bills.** 38.1% of the world's bills (232 of 609) are at
   or under RM 1,000 and 78.2% at or under the RM 5,000 ceiling. Packs: 27.6% to 52.0%.
3. **The RM 100 small-items limit covers about a third of the receipts.** World 39.4% (143 of 363); at RM 300,
   72.7%. Packs: 25% to 50%.
4. **Charges and interest are few:** 4.8% of world bank lines (60 of 1,259), 11% to 18% in the packs. All of them
   are in the right direction and at or under RM 100.
5. **The daily caps are never reached.** The busiest company day has at most 3 small receipts, 3 small charges
   or 3 bills under the limit, against a cap of 20 items. No company day in the database passes the RM 5,000
   value cap.

## Bank rules against known answers

| Data set | Lines with documents | Reference rule (wrong) | Wider rule, added (wrong) | Both (wrong) |
|---|---|---|---|---|
| Pack trading | 39 | 12 (0) | 16 (0) | 28 / 39 (0) |
| Pack services | 46 | 10 (0) | 20 (0) | 30 / 46 (0) |
| Pack F&B | 46 | 0 (0) | 30 (0) | 30 / 46 (0) |
| **Three packs** | **131** | **22 (0)** | **66 (0)** | **88 / 131 (0)** |
| KNT fixture | 11 | 2 (0) | 6 (0) | 8 / 11 (0) |
| World uat (6 companies, 3 months) | 279 | 67 (0) | 165 (0) | 232 / 279 (0) |
| World full (10 companies, 12 months) | 1,031 | 297 (1) | 573 (0) | 870 confirmed, 869 correct / 1,031 (1) |

The reference rule on the three packs equals `services/admin/demo_company.matcher_baseline` (22 of 131, 0 wrong),
and on world uat it equals DATA-04's `matcher_report` (67, 0 wrong). Per-company rows are in the full output.

## Limits on printed totals (known-answer data)

The OCR-read pack companies in the database have no amounts yet (see the caveats), so the 4.7 limit shares come
from the printed totals of the same synthetic data.

| Figure | Pack trading | Pack services | Pack F&B | KNT fixture | World uat | World full |
|---|---|---|---|---|---|---|
| Bills at or under RM 1,000 | 8 / 29 (27.6%) | 13 / 25 (52.0%) | 16 / 37 (43.2%) | 6 / 9 (66.7%) | 92 / 193 (47.7%) | 232 / 609 (38.1%) |
| Bills at or under RM 5,000 | 29 / 29 (100%) | 19 / 25 (76.0%) | 33 / 37 (89.2%) | 9 / 9 (100%) | 158 / 193 (81.9%) | 476 / 609 (78.2%) |
| Regular monthly bills inside the 10% band | 0 / 29 | 0 / 25 | 0 / 37 | 0 / 9 | 0 / 193 | 164 / 609 (26.9%) |
| ... and at or under RM 1,000 | 0 / 29 | 0 / 25 | 0 / 37 | 0 / 9 | 0 / 193 | 81 / 609 (13.3%) |
| Receipts at or under RM 100 | 3 / 12 (25.0%) | 3 / 12 (25.0%) | 6 / 12 (50.0%) | 3 / 3 (100%) | 35 / 101 (34.6%) | 143 / 363 (39.4%) |
| Receipts at or under RM 300 | 7 / 12 (58.3%) | 8 / 12 (66.7%) | 9 / 12 (75.0%) | 3 / 3 (100%) | 78 / 101 (77.2%) | 264 / 363 (72.7%) |
| Bank lines that look like a charge or interest | 9 / 58 (15.5%) | 9 / 65 (13.9%) | 9 / 82 (11.0%) | 3 / 17 (17.6%) | 18 / 351 (5.1%) | 60 / 1,259 (4.8%) |
| Payments (money out) at or under RM 1,000 | 22 / 44 (50.0%) | 29 / 46 (63.0%) | 29 / 51 (56.9%) | 9 / 10 (90.0%) | 104 / 200 (52.0%) | 288 / 692 (41.6%) |
| Payments at or under RM 5,000 | 41 / 44 (93.2%) | 36 / 46 (78.3%) | 44 / 51 (86.3%) | 10 / 10 (100%) | 159 / 200 (79.5%) | 511 / 692 (73.8%) |
| Busiest company day: small receipts / small charges / bills under the limit | 1 / 3 / 1 | 1 / 3 / 2 | 1 / 3 / 2 | 1 / 1 / 1 | 3 / 1 / 3 | 3 / 1 / 2 |
| Days over 20 items (same three) | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |

"Regular monthly" needs a bill from the same supplier in each of the 3 months before, so only world full (12
months) can show it. In the world columns, suppliers and days are kept apart per company.

## Per company in the database

### Ketapang Nibong Trading (KNT), as of 2026-11-23

Human steps per item (from `audit_logs`, people only):

| Item type | Items | Items with a step | Steps | Mean | Steps by action |
|---|---|---|---|---|---|
| Scanned bill | 3 | 3 / 3 | 12 | 4.0 | submit, approve, standardise, post (3 each) |
| Scanned invoice | 6 | 3 / 6 | 12 | 2.0 | submit, approve, standardise, post (3 each) |
| Scanned receipt | 3 | 3 / 3 | 9 | 3.0 | submit, approve, standardise (3 each) |
| Scanned credit / debit note | 2 | 2 / 2 | 6 | 3.0 | submit, approve, standardise |
| Typed documents that post (bill, invoice, payment, purchase payment, notes, money out) | 108 | 108 / 108 | 108 | 1.0 | `erp.document_posted` |
| Typed quotations, sales orders, delivery orders | 31 | 0 / 31 | 0 | 0.0 | none |
| Bank line | 17 | 8 / 17 | 13 | 0.76 | match 5, supplier payment 5, expense 3 |
| Bank statement import | 3 | 3 / 3 | 3 | 1.0 | `bank.import_confirmed` |

Lane figures:

| Figure | Value |
|---|---|
| Bills from a supplier with 3 or more earlier approvals | 3 / 9 (33.3%) |
| Regular monthly bills inside the band | 0 / 9 (0.0%) |
| Bills at or under RM 1,000 / RM 5,000 | 6 / 9 (66.7%) / 9 / 9 (100%) |
| Receipts at or under RM 100 / RM 300 | 3 / 3 (100%) / 3 / 3 (100%) |
| Bank lines that look like a charge or interest (all right way, all at or under RM 100) | 3 / 17 (17.6%) |
| Payments at or under RM 1,000 / RM 5,000 | 9 / 10 (90.0%) / 10 / 10 (100%) |
| Documents with every required field verified, nobody edited | 0 / 14 (0.0%) |
| Overdue invoices in the first reminder stage (1 to 14 days) | 4 / 9 (44.4%) |
| ... at least 3 days overdue | 3 / 9 (33.3%) |
| Busiest day across the posting lanes | RM 462.00; 0 days over RM 5,000 |

### Services pack (TENANT_001) and F&B pack (TENANT_002), as of 2026-10-31

Both were loaded by uploading the pack's documents through the real pipeline with the AI reader off. Every
document (58 and 62) stopped at an exception with no fields read, so no person has touched them yet and they
have no amount.

| Figure | Services | F&B |
|---|---|---|
| Scanned documents with a human step | 0 / 58 | 0 / 62 |
| Bank lines with a human step | 0 / 65 | 0 / 82 |
| Statement imports confirmed by a person | 3 / 3 | 0 / 3 |
| Bills with no amount yet | 25 of 25 | 37 of 37 |
| Receipts with no amount yet | 12 of 12 | 12 of 12 |
| Bank lines that look like a charge or interest | 9 / 65 (13.9%) | 9 / 82 (11.0%) |
| Payments at or under RM 1,000 / RM 5,000 | 29 / 46 (63.0%) / 36 / 46 (78.3%) | 29 / 51 (56.9%) / 44 / 51 (86.3%) |
| Documents fully verified | 0 / 58 | 0 / 62 |
| Overdue invoices in the first reminder stage | 0 / 3 | 0 / 3 |

## What the numbers suggest for the defaults (input for section 7, not a decision)

- **Amount limit RM 1,000:** covers 38% to 52% of bills and 42% to 63% of payments. The RM 5,000 ceiling would
  cover about 78%; that stays a choice for the person who switches a lane on, per company.
- **Small-items limit RM 100:** covers 25% to 50% of receipts; RM 300 covers 58% to 77%.
- **Daily item cap 20:** never reached by any lane in any company. It works as a safety stop, not a limit on volume.
- **Bank matching:** the wider rule removes the most human steps (two thirds of the pack lines that have a
  document, 0 wrong on every data set). It is the lane to build first.

## Caveats

- **Fully verified is 0 everywhere, for two different reasons.** KNT's seed writes labelled field values without
  page evidence, so the readiness check marks every required field "needs check". The OCR companies have no
  fields at all. The figure will mean something only on documents read by the real pipeline with the AI reader on.
- **Steps are a floor, not a full count.** KNT customer payments matched through `mark_bank_line_matched` and
  receipts posted through `/api/ledger/journals` write no audit row, so those steps are missing.
- **The wider rule is scored on a perfect-records snapshot:** every record is open at once and the payee is the
  record's own party. It does not use the person-match memory. Real books with missing or late records will
  confirm fewer lines; the 0 wrong is what matters for safety.
- **Recurring bills need three earlier months**, so only world full can show them.
- **The world was scored in memory** (DATA-04 `build_cases`), because DATA-05 has not loaded it into a database.
  When it has, the database part runs on it unchanged.
- **These are tuning-set figures on synthetic data**, not hold-out accuracy claims.

## Reproduce

```powershell
.venv\Scripts\python scripts\agents\opportunity_report.py --out report.md --json report.json
.venv\Scripts\python scripts\agents\opportunity_report.py --no-database      # bank rules and printed totals only
```
