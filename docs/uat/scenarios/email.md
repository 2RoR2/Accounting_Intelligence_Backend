# Email intake

**Email intake is switched off in the hosted system and has never read a real mailbox.** These scenarios feed
saved, made-up messages to the same code from a folder, on a machine you control. Nothing is sent or received.

## Before you start

1. In the server's settings: agents on, `MAIL_INTAKE` on and an intake address
   (`MAIL_INTAKE_ADDRESS`; on a local copy any made-up address at a domain ending in `.test`).
2. Set `co5` to **Staff and known suppliers** ([UAT_GUIDE.md](../UAT_GUIDE.md), section 5). Leave the others
   staff only.
3. Each company admin of `co1`, `co2`, `co4` and `co5` copies the company's intake address from the Agents page.
   Keep the addresses out of the repository.
4. Build the messages, then address them to your companies, writing outside the repository:

```powershell
python -m ai.synthetic.world.mail --size uat
```

```powershell
python scripts/uat/prepare_mail.py --out C:\uat-mail --address co1=<address> --address co2=<address> --address co4=<address> --address co5=<address>
```

Each scenario reads one folder, on the machine that holds the database:

```powershell
python scripts/mail/ingest_folder.py C:\uat-mail\E1 --apply
```

## E1. A bill forwarded by the accountant

- **Steps:** read folder `E1`; open the Inbox of `co1`.
- **Screen:** `PS-06063.pdf` is filed, from a member of staff.
- **Ledger:** no change.
- **Log:** the message with outcome filed.
- **Kit check:** Run.

## E2. A supplier's own email

- **Steps:** read folder `E2`; look at `co5` and `co2`.
- **Screen:** `co5` (known suppliers allowed) files its bill; `co2` (staff only) holds its bill: sender not allowed.
- **Ledger:** no change.
- **Log:** one filed, one held.
- **Kit check:** Run.

## E3. A stranger is held, then released by a person

- **Steps:** read folder `E3`; as `co4`'s accountant open the Agents page, open the held message's proposal and
  approve it.
- **Screen:** held first; after approval its attachment appears in the Inbox as an upload.
- **Ledger:** no change.
- **Log:** the held message, then the release with the person who approved it.
- **Kit check:** Run.

## E4. An archive is refused

- **Steps:** read folder `E4`.
- **Screen:** the `.zip` is refused: not a document. Nothing is filed.
- **Ledger:** no change.
- **Log:** the message with outcome refused.
- **Kit check:** Run.

## E5. The same message twice

- **Steps:** read folder `E5`, which holds one message and its repeat.
- **Screen:** filed once; the repeat is a duplicate.
- **Ledger:** no change.
- **Log:** one filed, one duplicate.
- **Kit check:** Run.
