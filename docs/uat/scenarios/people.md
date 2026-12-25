# People

Company: any one; the examples use `co3`. Use invented addresses such as `tester.one@example.com`.

## P1. Request a person, then the Super Admin adds them

- **Before you start:** a company admin of the company and the platform admin.
- **Steps:**
  1. As the company admin: Admin, Users & roles, **Request a person**; give the email, the role and a reason.
  2. **The company admin tells the Super Admin** (by phone or chat). The Super Admin gets no notice and has no list
     of requests.
  3. Within 24 hours, the Super Admin adds that email with that role to the company.
  4. Try to add a second, unrequested person the same way.
- **Screen:** the request shows until when the person can be added; the person appears as invited; step 4 is
  refused because an active admin of the company must ask first, and a request is good once, for 24 hours.
- **Ledger:** no change.
- **Log:** `user.add_requested`, `user.request_used`, `user.invited`.
- **Kit check:** Run.

## P2. Invite an accountant

- **Steps:** as the company admin, Users & roles, **Invite accountant**.
- **Screen:** the person appears as invited.
- **Ledger:** no change.
- **Log:** `user.invited` by the company admin.
- **Kit check:** Run.

## P3. Ask for more accounts

- **Steps:** as the company admin, **Request more accounts**: a higher limit and a reason.
- **Screen:** the request is pending.
- **Ledger:** no change.
- **Log:** the request.
- **Kit check:** Run.

## P4. Remove access

- **Steps:** as the company admin, disable the accountant invited in P2; try to sign in as them.
- **Screen:** they cannot sign in; their earlier work stays under their name.
- **Ledger:** no change.
- **Log:** the change of status with the person who made it.
- **Kit check:** Not run.
