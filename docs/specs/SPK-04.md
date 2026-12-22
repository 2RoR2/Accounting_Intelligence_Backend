# SPK-04 · Spike: payment history against due dates

Result and recommendation: [docs/spikes/SPK-04.md](../spikes/SPK-04.md). Prototype and back-test:
[evaluation/spikes/spk04_forecast/](../../evaluation/spikes/spk04_forecast/README.md).

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, approved 17 December 2026)

**SPK-04 · Spike: payment history against due dates** (S, risk: low; backend repository, spike folder)
- Goal and tier: find out whether the expected line forecasts cash better than the committed line
  (N11). Moves no tier.
- Touches: new `evaluation/spikes/spk04_forecast/`; new `docs/spikes/SPK-04.md`. No production file.
- Needs: nothing. It generates its own ledger: twelve months, about 40 customers, and planted habits
  (on time; always 20 days late; erratic; new). It does not wait for DATA-05.
- Done when: both lines are back-tested with the starting week rolled through the twelve months; the
  result gives the miss at one, four and thirteen weeks, and its direction.
- Measure: at four weeks the expected line's miss is at least 20% smaller than the committed line's;
  for on-time customers it is no worse; 2,000 open items are computed in under 2 seconds.
- It decides: whether FC-01 shows the expected line by default. The result page says plainly that a
  generated ledger proves the code and not the claim.

This file is added because AGENTS.md asks every package's pull request to add its spec, as SPK-05's did. No
production file changed.

## Decisions made while building

1. **No database.** The ledger and the back-test are plain Python on in-memory records. The package needs no stored
   state, and a database would only add read time, which FC-01 must measure on its own snapshot.
2. **The miss is N11's measure, pooled.** It is the total absolute miss over the total actual cash, over every
   origin and every weekly bucket in the horizon (weeks 1 to h). The direction is the signed total over the actual.
   The miss for week h alone is kept as well (`weekAlone` in `backtest.json`).
3. **The actual is the open book.** Both lines forecast the invoices open at the origin, so they are scored against
   when those invoices were paid. A second figure, with the cash from later sales included, is reported beside it.
4. **Overdue items go in week 1 on both lines**, as today's projection puts them under "overdue". Items after week
   13 drop off.
5. **K = 5** in N11's blend `(n × own + K × company) / (n + K)`. N11 leaves K open. In an early run on seed 404,
   K = 2 and K = 10 each moved the 4-week cut by less than two points; that run is not kept in `results/`.
6. **A seed sweep is part of the result.** The recorded seed (404) passed all three measures. Seeds 1 to 30 showed
   that, with N11's rule, the on-time measure fails on most seeds. A single seed would have reported a pass.
7. **Two rule changes were tried after the failure**, and are reported as changes, not as N11's rule: blending thin
   history toward the due date instead of the company median, and a 3-day dead band. They were chosen on the same
   generator, so they are a hypothesis for FC-01.
8. **The verdict follows the plan's own branch.** Not all the measures are met, so the page recommends that FC-01
   ships the committed line by default and keeps the expected line hidden until FC-02's eight weeks of forecast
   against actual show it is better for that company.

## How it was checked

```text
.venv\Scripts\python -m evaluation.spikes.spk04_forecast.run_spike --seeds 30
seed 404: 40 customers, 1059 invoices, 52 origins; 2,000 open items in 0.0186 s at worst
-- N11
     all:  1w C 2.240 (+2.240) E 0.754 (+0.744) |  4w C 0.814 (+0.525) E 0.400 (+0.193) | 13w C 0.733 (+0.037) E 0.428 (+0.037)
 on_time:  1w C 0.175 (-0.079) E 0.159 (-0.011) |  4w C 0.242 (-0.017) E 0.232 (-0.004) | 13w C 0.285 (+0.000) E 0.274 (+0.000)
   missAtLeast20PercentSmallerAt4Weeks: PASS
   noWorseForOnTimeCustomers: PASS
   twoThousandOpenItemsUnder2Seconds: PASS
(the on-time pass holds for seed 404 only: 9 of 30 seeds in seed_sweep.json)

.venv\Scripts\python -m pytest evaluation/spikes/spk04_forecast/test_spike.py -q -p no:cacheprovider
10 passed

.venv\Scripts\python -m ruff check evaluation/spikes/spk04_forecast/
All checks passed!

.venv\Scripts\python -m mypy evaluation/spikes/spk04_forecast/ --ignore-missing-imports --explicit-package-bases
Success: no issues found in 6 source files
```

A second run into another folder gave byte-identical `backtest.json`, `by_origin.json`, `scenarios.json` and
`seed_sweep.json`. Only `timing.json` differs from one machine to another.

The backend suite was not run. No file outside the spike folder and the two pages changed, and nothing in the
application imports the spike folder.

## Not tested, and follow-ups

- The claim itself: whether payment history beats due dates for a real company. That needs twelve months of a
  real, anonymised ledger (SAIC).
- Partial payments, credit notes, disputes and late allocation; supplier bills; the quartile band.
- The database read of FC-01's snapshot. The timing here covers the arithmetic only.
- For FC-01: choose between N11's blend and the changed rule, and decide whether the expected line stays hidden by
  default until FC-02 has eight weeks of forecast against actual. The spike page recommends the changed rule and
  hidden by default.
