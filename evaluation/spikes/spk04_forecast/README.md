# SPK-04 · Payment history against due dates (spike)

A throwaway prototype. The application never imports anything in this folder. The result and the recommendation
for FC-01 are in [docs/spikes/SPK-04.md](../../../docs/spikes/SPK-04.md).

| File | What it does |
|---|---|
| `ledger.py` | Generates the ledger from one seed: twelve months of invoices for 40 customers with planted habits (on time, always 20 days late, erratic, new). Also builds the large book for the timing check. |
| `forecast.py` | The two receipt lines of N11 in weekly buckets: *committed* (by due date) and *expected* (moved by each customer's usual days late). `Rule` holds N11's rule and the changes tried after it failed. |
| `backtest.py` | Rolls the starting week through the twelve months, cuts the books at each Monday and scores both lines against when the open invoices were really paid. |
| `run_spike.py` | Runs everything and writes `results/`. |
| `test_spike.py` | Checks of the code above (seeding, the habit rules, the week buckets, the miss measure). |
| `results/` | `backtest.json` (seed 404, every rule), `by_origin.json`, `scenarios.json`, `seed_sweep.json` (seeds 1 to 30) and `timing.json`. |

## Running it

No database, no network, no model. From the repository root:

```powershell
.venv\Scripts\python -m evaluation.spikes.spk04_forecast.run_spike --seeds 30
.venv\Scripts\python -m pytest evaluation/spikes/spk04_forecast/test_spike.py -q -p no:cacheprovider
```

The run takes about 20 seconds. With the same seed, every file in `results/` except `timing.json` comes out byte
for byte the same.
