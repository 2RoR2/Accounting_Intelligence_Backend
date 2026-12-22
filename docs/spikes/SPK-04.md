# SPK-04 · Payment history against due dates

- Package: [docs/specs/SPK-04.md](../specs/SPK-04.md). Plan: N11 and SPK-04 in `docs/plan/agentic_ai_brainstorm.md`.
- Code: [evaluation/spikes/spk04_forecast/](../../evaluation/spikes/spk04_forecast/README.md). Raw results:
  `results/backtest.json`, `by_origin.json`, `scenarios.json`, `seed_sweep.json`, `timing.json`.
- Run: 22 December 2026, on `features` at `83958d6`, Python 3.13.7 on a Windows laptop. No database, no network,
  no model.

> **A generated ledger proves the code, not the claim.** We planted the payment habits ourselves, and the expected
> line learns what we planted. The figures below show that the code works and how the rule behaves. They do not show
> that payment history forecasts a real company's cash better than due dates do. Only twelve months of a real,
> anonymised ledger can show that, and only SAIC can provide one.

## Answer

1. **SPK-04 does not pass as written.** Two of the three measures pass. The third, "no worse for on-time customers",
   passes on the recorded seed but fails on 21 of 30 seeds, by up to 23 points of miss.

   | Measure | Result | |
   |---|---|---|
   | At 4 weeks, the expected line's miss is at least 20% smaller | 50.8% smaller (seed 404); 37% to 63% on all 30 seeds | **Pass** |
   | For on-time customers, no worse | 0.232 against 0.243 on seed 404, but worse on 21 of 30 seeds (up to +0.234) | **Fail** |
   | 2,000 open items in under 2 seconds | 0.019 s at worst (7 runs) | **Pass** |

2. **The cause is N11's blend.** Early in the year, an on-time customer with fewer than five settled invoices is
   pulled toward the company-wide median. That median is 7 to 10 days late because of the late payers, so their
   invoices are forecast a week too late. A second, smaller cause: an own median of -1 or -2 days moves invoices
   across a week boundary for no gain.
3. **Two changes nearly fix it, at a cost.** Blending thin history toward the *due date* instead of the company
   median, and treating a usual lateness under 3 days as on time:
   - make on-time customers no worse on 24 of 30 seeds, and at most 1.2 points worse on the other 6;
   - keep the 4-week cut at 38% to 59% (median 50%) on all 30 seeds;
   - halve the gain for new customers who pay late (from 47% to 22% on seed 404).

   We chose these changes after seeing the failure, on the same generator, so they are a hypothesis for FC-01, not a
   result.
4. **The gain depends on how late the book is.** It comes from customers who pay late; the committed line assumes
   they pay on the due date.

   | Ledger | 4-week cut |
   |---|---|
   | Every customer on time | -11.5% with N11's rule (worse), 0% with the changed rule |
   | Thin history (invoiced every 30 to 60 days) | 30% with N11's rule, 21% with the changed rule |

   A real company's figure could be anywhere in this range.

**Recommendation for FC-01:**
- Ship the committed line as the default.
- Compute the expected line with the changed rule, and return it hidden by default.
- Let FC-02's forecast-against-actual turn the expected line on for a company once it has beaten the committed
  line for eight weeks. N11 already states that rule, the other way round: "if the expected line has not beaten the
  committed line after eight weeks, it is hidden by default".

This is the plan's "otherwise" branch for SPK-04: "the expected line stays hidden until real history exists". The
decision is Jonathan's.

## The ledger

`ledger.generate(404)`:
- **Customers:** 40. The 32 established customers join in the first three weeks of January 2026; the 8 new ones join July to November.
- **Invoices:** 1,059, issued 1 January to 31 December 2026, every 7 to 30 days per customer, on terms of 14 to 60
  days. Amounts are from RM 50 up, about RM 3,000 typical.
- **Payment:** the payment date is the allocation date. 8 invoices, all from erratic customers, are never paid.

| Habit | Customers | Planted days late |
|---|---|---|
| On time | 12 | 3 early to 2 late |
| Always about 20 days late | 10 | 18 to 22 |
| Erratic | 10 | 5 early to 60 late; 3% never paid |
| New | 8 | join July to November; each is 0, 7, 15 or 30 days late (±2) |

The same seed gives the same ledger (`test_spike.py`), and every result file except `timing.json` comes out byte
for byte the same on a second run.

## Method

- **Origins.** Every Monday from 5 January to 28 December 2026: 52 origins. At each one the books are cut:
  - invoices paid before the origin are history;
  - invoices issued before it and not yet paid are open.
- **Committed.** Each open invoice goes in the week of its due date.
- **Expected.** Each open invoice is moved by its customer's usual days late, learnt from that origin's history
  only. The usual days late are the allocation date less the due date, and N11's rule picks the figure:
  - five or more settled invoices: the customer's own median;
  - one to four: `(n × own + K × company median) / (n + K)` with K = 5 (our choice; N11 leaves K open);
  - none: the company median.
- **Both lines.** Anything already past is put in week 1, and anything after week 13 is dropped.
- **Miss.** N11's measure: total absolute miss over total actual cash, pooled over every origin and every weekly
  bucket in the horizon, so weeks with no cash do no harm. The actual is when the same open invoices were paid.
- **Direction.** Total (forecast − actual) over total actual. Above zero, the line put cash into those weeks before
  it arrived (too early); below zero, too late.

## Results, seed 404

Miss, with the direction in brackets, for N11's rule as written and for the changed rule:

| Customers | Horizon | Committed | Expected (N11) | Expected (changed) |
|---|---|---|---|---|
| All | 1 week | 2.240 (+2.240) | 0.754 (+0.744) | 0.781 (+0.769) |
| All | 4 weeks | 0.814 (+0.525) | **0.400** (+0.193) | **0.415** (+0.206) |
| All | 13 weeks | 0.733 (+0.037) | 0.428 (+0.037) | 0.434 (+0.037) |
| On time | 4 weeks | 0.243 (−0.017) | 0.232 (−0.004) | 0.243 (−0.017) |
| 20 days late | 4 weeks | 1.157 (+0.629) | 0.500 (+0.165) | 0.518 (+0.176) |
| Erratic | 4 weeks | 1.451 (+0.901) | 0.846 (+0.382) | 0.854 (+0.386) |
| New | 4 weeks | 1.230 (+0.419) | 0.654 (−0.028) | 0.956 (+0.363) |

Reading the table:
- **The committed line is always too early.** At 1 week it puts more than three times the cash that arrives, because
  every overdue invoice lands in week 1. That is how today's projection treats overdue items.
- **The expected line is still too early, but less so.**
- **At 13 weeks both lines have nearly the same total** (+3.7%). The difference is only in which week the cash
  falls.
- **New customers.** N11's rule helps the late new customers through the company median. The changed rule
  forecasts them at the due date until they have history.

The 4-week cut grows through the year as history builds up:

| Origins in | Q1 | Q2 | Q3 | Q4 |
|---|---|---|---|---|
| N11's rule | 13.6% | 52.6% | 58.8% | 62.6% |
| Changed rule | 13.1% | 51.5% | 59.0% | 57.6% |

With the cash from invoices issued after the origin added to the actual, the 4-week figures are:
- committed 0.805 (+0.384);
- expected with N11's rule 0.432 (+0.112);
- expected with the changed rule 0.434 (+0.120).

This covers origins January to September only, so that the window holds a full year of sales. Neither line
forecasts new sales; FC-01's recurring items cover only bills.

## Across 30 seeds

`seed_sweep.json`, seeds 1 to 30, the same generator:

| Rule | 4-week cut (min / median / max) | Cut ≥ 20% | On time no worse | Worst on-time gap |
|---|---|---|---|---|
| N11 as written | 37.0% / 51.3% / 63.2% | 30 of 30 | 9 of 30 | +0.234 |
| N11 + 3-day dead band | 37.9% / 52.4% / 64.7% | 30 of 30 | 11 of 30 | +0.217 |
| Blended toward the due date | 38.6% / 49.9% / 58.1% | 30 of 30 | 16 of 30 | +0.043 |
| **Both changes** | 38.1% / 49.9% / 59.3% | 30 of 30 | **24 of 30** | **+0.012** |

Seed 404, the recorded run, happens to be one of the 9 seeds on which N11's rule passes all three measures. That is
why the sweep is part of the result.

## Harder ledgers

`scenarios.json`, seed 404:

| Ledger | 4-week cut, N11 | 4-week cut, changed | On time at 4 weeks: committed / N11 / changed |
|---|---|---|---|
| Planted (above) | 50.8% | 49.0% | 0.243 / 0.232 / 0.243 |
| Thin history: each customer invoiced every 30 to 60 days | 30.0% | 20.5% | 0.275 / **0.495** / 0.286 |
| Every customer erratic (late on average) | 48.3% | 44.4% | — |
| Every customer on time | **−11.5%** | 0.0% | 0.141 / 0.158 / 0.141 |

## Speed

`timing.json`: 2,000 open items, 7,919 settled invoices, 400 customers. Cutting the book, learning the habits,
both lines and the basis counts take 0.014 s (median) and 0.019 s at worst over 7 runs. This is arithmetic only.
FC-01 adds the database read of one snapshot, which this spike does not measure.

## What this does not show

- That real customers have stable habits. We planted them.
- Partial payments, credit notes, disputed invoices and payments allocated late. The ledger has none.
- Supplier bills. The expected line for money out works the same way, but nothing here tests it.
- The quartile band. It is computed but not scored.
