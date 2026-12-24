# UAT accounts

This page lists **slots**, not people. Who holds a slot, the sign-in email, the password, the authenticator set-up
and each company's intake address are handed over outside the repository. Do not write any of them here.

Every company, person and supplier in these books is made up.

## The six companies

| Code | Company | Used for | Intake mode to set before handover |
|---|---|---|---|
| `co1` | Teduhan Senja Kopitiam Sdn. Bhd. | Daily work, receipts | Staff only (default) |
| `co2` | Kedai Runcit Bebaru Perupok Sdn. Bhd. | Refusals, mail that is held | Staff only (default): the company that stays closed to suppliers |
| `co3` | Binaan Kedondong Gelam Sdn. Bhd. | Month-end, bank work | Staff only (default) |
| `co4` | Perunding Sepetir Merpauh PLT | Collections, forecast, mail | Staff only (default) |
| `co5` | Klinik Keluarga Tembusu Kasai Sdn. Bhd. | Supplier mail that is filed | **Staff and known suppliers** |
| `co10` | Akauntan Rumbia Kandis PLT | The accounting firm whose staff work in the client companies | Staff only (default) |

## Role slots

A slot is the part of the address before `@`. With a private roster (`--roster`, see the guide) each slot becomes a
plus-address of a team inbox; without one it is `<slot>@world.test`, which receives no mail.

| Company | Company admin, team | Company admin, tester | Accountant, team | Accountant, tester | Accounting firm's accountant |
|---|---|---|---|---|---|
| `co1` | `co1-admin-1` | `co1-admin-2` | `co1-acct-1` | `co1-acct-2` | `co1-firm-1` |
| `co2` | `co2-admin-1` | `co2-admin-2` | `co2-acct-1` | `co2-acct-2` | `co2-firm-2` |
| `co3` | `co3-admin-1` | `co3-admin-2` | `co3-acct-1` | `co3-acct-2`, `co3-acct-3` | `co3-firm-3` |
| `co4` | `co4-admin-1` | `co4-admin-2` | `co4-acct-1` | `co4-acct-2` | `co4-firm-1` |
| `co5` | `co5-admin-1` | `co5-admin-2` | `co5-acct-1` | `co5-acct-2` | `co5-firm-2` |
| `co10` | `co10-admin-1` | `co10-admin-2` | `co10-acct-1` | `co10-acct-2`, `co10-acct-3` | |

Company admins sign in with a password and an authenticator app. Accountants get a one-time code by email, so their
slot needs an address that can receive mail.

## The platform (Super Admin)

| Slot | Held by |
|---|---|
| `platform-admin-1` | The team only. No tester holds it |

The Super Admin is not part of the world data: the team creates it on the test environment.

## Testers beyond the team

The slots above are what the world data creates. More testers are added to a company during the set-up or during the
session, in one of the two ways the product allows, and are written down with the hand-over notes.

| Extra slot | Company | Role | How it is added | Held by (kept outside the repository) |
|---|---|---|---|---|
| `tester-1` | | Accountant | Company admin: **Admin → Users & roles → Invite accountant** | |
| `tester-2` | | Accountant | Company admin: **Invite accountant** | |
| `tester-3` | | Company admin | Company admin: **Request a person**, then the Super Admin adds them within 24 hours | |
| `tester-4` | | Accountant or Company admin | As above | |

A company has a limit on its number of accounts. If an invitation is refused for that reason, the company admin
uses **Request more accounts** first.
