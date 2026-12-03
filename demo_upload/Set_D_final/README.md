# Set D: final-demo upload pack (Wed 2 Dec 2026)

Four fictional documents received by **Ketapang Nibong Trading Sdn. Bhd. (KNT)** for live upload during the final
demo. They are drawn with the same layouts as the seeded AI and close demo cases, so everything on screen looks like
the same company's real mail. Every page has a tiny "Specimen document · AccordAI demo" line in the footer.

Rebuild with `python demo_upload/build_set_d.py` (from the backend root); `--check` only verifies the arithmetic.
Numbers are new: none repeats a seeded KNT number, an AI / close / senior review case, or Sets A to C.

| File | What it shows | Expected read values | What the demo shows |
| --- | --- | --- | --- |
| `D1_invoice_Sejingkat_SPK-1126.pdf` | Clean e-mailed PDF invoice (text layer). Sejingkat Packaging Supplies Sdn Bhd, not SST-registered. | SPK-1126 · 26 Nov 2026 · due 26 Dec 2026 · subtotal 1,102.00 · tax 0.00 · **total 1,102.00** · 3 lines | **Suggested account:** 5050 Packaging Materials, high confidence, "used on 7 of the last 8" posted Sejingkat bills (SPK-1119 went to 6150), with **Apply**. |
| `D2_scanned_bill_Kenyalang_KCS-1124.jpg` | Photocopier scan of a service invoice with KNT's "RECEIVED 26 NOV 2026" stamp. Kenyalang Cleaning Services. | KCS-1124 · 24 Nov 2026 · due 24 Dec 2026 · subtotal 445.00 · tax 0.00 · **total 445.00** · 2 lines | November's regular cleaning bill, which the **close assistant** lists as "regular bill not received". Upload it **after** showing the close page. |
| `D3_receipt_photo_Rengas_RS-089214.jpg` | Phone photo of an 80 mm thermal till receipt on a desk. Rengas Stationers (SST-registered). | RS-089214 · 28 Nov 2026 14:07 · subtotal 48.50 · SST 10% 4.85 · **total 53.35** · cash 60.00, change 6.65 · 3 lines | A receipt read from a photo (document type: receipt). Rengas's default account is 6140 Printing and Stationery. |
| `D4_spare_invoice_Pauh_PI-2611-07.pdf` | Spare. Clean PDF tax invoice. Pauh Builders Supply Sdn. Bhd. (SST-registered). | PI-2611-07 · 27 Nov 2026 · due 27 Dec 2026 · subtotal 1,345.00 · SST 10% 134.50 · **total 1,479.50** · 3 lines | Account 5000 Purchases, high confidence, "used on 3 of the last 3" posted Pauh bills; already the supplier's default, so it shows as applied. |

All values (supplier, buyer, number, dates, subtotal, tax as printed, total and every line) are in
`expected_values_D.json`. Tax is typed exactly as the supplier prints it; AccordAI never calculates tax.

## Checked on 30 Nov 2026

- **Extraction**, run locally with the current lite pipeline and the configured text model (`AI_EXTRACTION=text`,
  provider settings from the local `.env`; keys not printed): all four files read supplier, number, date, due date
  (D1, D2, D4), subtotal, tax and total exactly as above, with every line. About 4 to 6 s each.
- **Suggested account**, on a local KNT database after `seed-knt` plus the AI, close and senior review demo cases:
  Sejingkat gives 5050 *suggested* (7 of 8); Pauh gives 5000 *applied* (3 of 3); Rengas gives its default 6140;
  Kenyalang has no posted bills, so D2 shows no suggestion.
- **Close assistant (by reading the code, not run end to end):** `services/close/missing.py` counts any supplier bill
  that has arrived, reviewed or not, once its supplier and a November date are read. So D2 should clear Kenyalang's
  "regular bill not received" item as soon as it is read.
- **Not checked:** uploading these files through the hosted UAT app (upload, queue, review page). Rehearse on UAT
  before Wednesday.

## Order on the day

1. Close assistant (Kenyalang's November bill is missing) → upload **D2** → back to the close page.
2. Upload **D1** → review page → suggested account 5050 → Apply.
3. Upload **D3** (photo) to show a phone receipt being read.
4. **D4** only if one of the above fails.
