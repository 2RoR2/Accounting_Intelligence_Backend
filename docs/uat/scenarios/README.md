# Test scenarios

Thirty-six scenarios on invented companies. Set up first ([UAT_GUIDE.md](../UAT_GUIDE.md), section 5), and use
the sign-ins in [ACCOUNTS.md](../ACCOUNTS.md). These scenarios are not the replay evidence, and their pass rate
is never reported as lane agreement.

| File | Scenarios |
|---|---|
| [daily.md](daily.md) | D1 to D7: sign-in, upload, review, approve, post, receipt, sales invoice |
| [bank.md](bank.md) | B1 to B6: statement, matching, payments, bank charge, money in |
| [month-end.md](month-end.md) | M1 to M6: close board, sign-off, Books balance, figures, periods, month pack |
| [forecast.md](forecast.md) | F1, F2: 13-week forecast, collections |
| [refusals.md](refusals.md) | R1 to R6: what the system must refuse |
| [email.md](email.md) | E1 to E5: email intake from saved messages |
| [people.md](people.md) | P1 to P4: adding and removing people |

Every scenario gives **Before you start**, **Steps**, and what to see on the **Screen**, in the **Ledger** and in
the **Log** (Admin, Audit trail). Its last line, **Kit check**, says what was run while this kit was prepared:

- **Run** means the steps were run through the server's API on a freshly loaded local database, not clicked in a
  browser. Screen wording comes from the application's source.
- **Not run** means nobody has run it. Treat its expected result as unconfirmed.

No scenario has been run by a teammate who did not build the kit. That dry run is still to be arranged.

## Marked to check again

| Mark | Why | Scenarios |
|---|---|---|
| check again after FIXES E | A changed supplier bank account is not held today | R2 |
| check again after FIXES F1 | The loaded history records paid bills as open and holds no sales invoice records | B6, M2, M3, F1, F2, R6 |

For a marked step the expected result is the one after the fix. Until the fix is merged, record it as
**blocked by a known fault**, not as passed or failed.
