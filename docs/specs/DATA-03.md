# DATA-03 · Document styles

Package text from the agreed plan (section 9), then the decisions made while building it and how it was
checked.

## Package

**DATA-03 · Document styles** (M, risk: low; new in revision 3)

- Goal and tier: documents that look like the paperwork a Malaysian SME receives. Moves no tier.
- Touches: new `ai/synthetic/world/styles/` (`thermal.py`, `handwritten.py`, `einvoice.py`,
  `multilingual.py`, `credit_note.py`); `ai/synthetic/paper.py` (new fade, skew and photo effects); fonts
  under `ai/synthetic/fonts/`, each with its licence file.
- Needs: nothing. Parallel with DATA-01 and DATA-02.
- Done when: each style renders a document from a label; every page says SAMPLE; the e-Invoice style carries
  an identifier, a validation time and a QR code to a reserved test address, with no LHDN logo; Malay and
  Chinese render correctly; the SST details in 5.14 are printed; every font has an open licence; the backend
  image gains no new dependency, because generation is a developer tool.
- Measure: reading accuracy per style on 20 documents each. It is reported, not gated: it shows which styles
  are hard.

Section 5.14 adds: SST invoices print the details the Service Tax Regulations prescribe `[134]`; rates follow
the published ones (service tax 8% or 6%, sales tax 5% or 10%) `[156]`; the e-Invoice carries a unique
identifier, a validation date and time and a QR code `[132][133]`, pointing at a reserved test address, with
SAMPLE on the page and no LHDN logo or real validation link; receipts come thermal, handwritten, as a phone
photo, skewed and faded; credit notes carry the original invoice number and the reason `[134]`; Chinese needs
a font with an open licence `[154]`.

## What was built

```python
from ai.synthetic.world import company_books
from ai.synthetic.world.styles import label_for_document, render

books = company_books('co9')
bill = next(d for d in books.documents if d.language == 'zh')
page = render('multilingual', label_for_document(bill, books), seed=1)   # Rendered: data, file_format, texts
```

| File | What it does |
|---|---|
| `ai/synthetic/world/styles/thermal.py` | An 80 mm till receipt in a thermal font: inverted SAMPLE header, merchant, SST ID when taxed, receipt number, date and time, cashier, items, tax per rate, total, cash and change. Finishes: photo, faded, skewed, clean. |
| `ai/synthetic/world/styles/handwritten.py` | An A5 cash-bill book page: the book is printed in one colour per trader with a red serial number; the items, total and signature are in blue ballpoint (Kalam or Patrick Hand, with jitter). Finishes: photo, scan, skewed, clean. |
| `ai/synthetic/world/styles/einvoice.py` | The printed copy of a validated e-Invoice: type and version, the unique identifier, the date and time of validation, a QR code to `https://e-invoice.example/sample/<identifier>`, classification and tax type per line. No tax authority name or logo. Finishes: clean (text PDF), scan, photo. |
| `ai/synthetic/world/styles/multilingual.py` | A tax invoice in Malay and English, or Chinese, English and Malay when the supplier's name is Chinese. Finishes: clean, scan, photo. |
| `ai/synthetic/world/styles/credit_note.py` | A supplier's credit note: CREDIT NOTE / NOTA KREDIT, its number and date, the original invoice's number and date, the reason, the items and totals, a signature line. Finishes: clean, scan, photo. |
| `ai/synthetic/world/styles/common.py` | The page model (`Sheet`: text, lines, boxes, QR; a colour text PDF or a picture), the bundled fonts, the words in three languages, `LabelView` (reads a DATA-01 `WorldLabel`), `label_for_document` (a DATA-02 world document to its label), `credit_note_for`, `einvoice_identity`, the SAMPLE stamp and `finished` (clean, scan, photo, faded, skewed). |
| `ai/synthetic/world/styles/layout.py` | The shared invoice layout: letterhead (an abstract mark, never a real logo), parties, item table, totals as the regulations want them, payment box, footer. |
| `ai/synthetic/world/styles/qr.py` | A QR encoder (byte mode, level M, versions 1 to 6), so no QR package is needed. |
| `ai/synthetic/world/styles/measure.py` | The measure: 20 documents per style, written with ground-truth manifests and read by the lite reader. |
| `ai/synthetic/world/styles/__init__.py` | `STYLES`, `style(name)`, `render(name, label, seed=, finish=)`. |
| `ai/synthetic/paper.py` | New `fade`, `skew` and `photo` effects (existing functions unchanged). |
| `ai/synthetic/fonts/` | Noto Sans SC (cut down), Kalam, Patrick Hand and Share Tech Mono, each with its `OFL.txt`; `README.md` gives the sources, checksums and reserved names; `build_subset.py` rebuilds the cut-down Noto. |
| `tests/unit/ai/test_world_styles.py` | 43 tests, listed under Checks. |

### Decisions

1. **A style draws from a label and nothing else.** Every style takes a DATA-01 `WorldLabel` (validated on the
   way in), so whatever is printed is a labelled value and the label is the ground truth. `label_for_document`
   makes that label from a DATA-02 world document; any other source can do the same.
2. **The e-Invoice facts are label fields.** The identifier, validation time and QR payload are the field
   dictionary's `myinvois_uuid`, `myinvois_validation_datetime` and `myinvois_qr_payload`, so a reader can
   be scored on them. The QR leads to `https://e-invoice.example/sample/...`; `.example` is reserved for
   documentation by RFC 2606 and never resolves to a real site. The page names no tax authority and has no
   logo; the identifier is 26 characters of base32 from a hash of the item, not a real format.
3. **No new package, for the backend or for generation.** The QR encoder is written here (about 200 lines,
   checked against OpenCV's reader for versions 1 to 6). The PDF writer is the zero-dependency kind already in
   `paper.py`, extended to colour. Pictures use Pillow and numpy, which the backend already has.
4. **The fonts are bundled, and only bundled fonts are used.** A missing font raises instead of falling back
   to the machine's fonts, so a label draws the same page everywhere. Noto Sans SC is cut down to the 632
   characters the styles print (about 82 KB per weight instead of 17 MB); Share Tech Mono is kept unchanged
   because its licence reserves the name "Share". The four fonts add 0.86 MB to the repository, and so to the
   backend image (the Dockerfile copies the whole repository), but no dependency.
5. **Chinese pages are pictures.** The text PDF uses the standard Helvetica, which has no Chinese. A clean
   page with Chinese is a PNG; a clean page in Malay and English is a PDF with a text layer.
6. **Credit notes are made against world bills.** The world's own credit notes (co7, 16 of them) name no
   original invoice and carry no tax, while a credit note must print the original invoice's number and date.
   `credit_note_for(bill, books)` makes one against any world bill: part of one or two lines comes back at the
   bill's rate, and the original's date is printed. The co7 gap is a DATA-02 follow-up.
7. **The finish is drawn from the seed every time**, so `render(..., finish='photo')` and a seed that happens
   to pick photo give the same page. Each style weights its finishes towards how the paper usually arrives
   (receipts are mostly photos; e-Invoices are mostly clean PDFs).
8. **Routes are defaults.** A label needs a route; these labels take the lane a clean item of that kind would
   take (`bill.prepare`, `receipt.small`, `reminder.friendly`). DATA-04 writes the edge cases and their routes.
9. **A label's printed text is what the page prints.** An address keeps its printed line breaks; the QR
   payload has no printed text (it is only inside the code); an untaxed credit note has no tax label because
   it prints no tax row; the e-Invoice prints its payment terms and its identifier on one line. These were
   found by the measure's first run, which showed values on clean pages that the reader could not find
   because the label claimed a text the page did not print.

### The SST particulars printed (section 5.14, Service Tax Regulations 2018, regulation 10 `[134]`)

| Particular | Where it is printed |
|---|---|
| (a) serial number, (b) date | invoice number and date in the header block |
| (c) name, address and registration number of the registered person | letterhead: name, address, company and SST registration numbers, TIN |
| (d) description of the service or goods | item table |
| (e) discount | a Discount row in the totals (0.00 when none) |
| (f) total excluding tax, the rate and the tax shown separately | "Total excl. SST", then one row per rate with its amount; the rate per line in the table |
| (g) total including tax | "Total Payable incl. SST (RM)" |
| (h) foreign currency shown in ringgit | not exercised: every world document is in ringgit |
| Credit note (i)–(xi) | the words CREDIT NOTE, its number and date, supplier and buyer, the reason, items, quantity and amount, total excluding tax, rate and tax, the original invoice number and date |

In the multilingual style a document without tax prints "INVOICE" and no SST lines, and a taxed one prints
"TAX INVOICE"; the invoice and credit-note styles print the supplier's SST registration number when the label
has one. A receipt label has no SST field, so a taxed thermal receipt prints a made-up SST ID (not labelled)
next to the merchant, as tills do. Rates come from the world's tax codes: service tax 8% or 6%, sales tax 10% or 5%.

## Measure: reading accuracy per style

`python -m ai.synthetic.world.styles.measure` renders 20 documents of each style from the full DATA-02 world
(seed 20261218), writes them with manifests in the frozen ground-truth format and reads them with
`scripts/lite_benchmark.py`. Reported, not gated.

Run on 18 December 2026 (Windows laptop, Python 3.13, the lite reader with RapidOCR, `--ai off`):

| Style | Documents | Finishes | Printed values seen | Field accuracy (model off) | Correct / eligible | Weakest fields |
|---|---|---|---|---|---|---|
| thermal | 20 | clean 2, faded 7, photo 7, skewed 4 | 0.9831 (232 / 236) | 0.1349 | 17 / 126 | currency 0.0; merchant_address 0.0; merchant_name 0.0 |
| handwritten | 20 | clean 2, photo 9, scan 2, skewed 7 | 0.9839 (244 / 248) | 0.0 | 0 / 124 | currency 0.0; merchant_address 0.0; merchant_name 0.0 |
| einvoice | 20 | clean 11, photo 2, scan 7 | 0.9877 (564 / 571) | 0.0 | 0 / 411 | currency 0.0; customer_address 0.0; customer_name 0.0 |
| multilingual | 20 | clean 12, photo 3, scan 5 | 0.9829 (518 / 527) | 0.0 | 0 / 345 | currency 0.0; customer_address 0.0; customer_name 0.0 |
| credit_note | 20 | clean 10, photo 5, scan 5 | 0.9746 (384 / 394) | 0.0 | 0 / 280 | credit_note_number 0.0; currency 0.0; customer_address 0.0 |

How to read it:

- **Printed values seen** is the share of labelled values whose printed text is in what the reader read from
  the page (the text layer of a clean PDF, OCR for every picture), ignoring case and spaces, line by line. It
  needs no model and shows what each style and finish costs the reader. Every style is at 97 to 99%. What is
  left is OCR on the photo and skew finishes (a digit or a Chinese character misread) and handwritten digits.
- **Field accuracy (model off)** is what `scripts/lite_benchmark.py --ai off` scores. It is near zero by
  design, not because of the styles: with the model off, the lite pipeline maps fields only for a one-page
  receipt read by OCR (`_rule_mapping`); a text-layer PDF and every invoice, bill and credit note get
  `NO_AUTOMATIC_MAPPING`. The thermal receipts are the only style that reaches the rule mapper, and it reads
  receipt numbers (10 of 20) and dates (7 of 20) there, 17 of 126 fields.
- The team's logged accuracy (`docs/ACCURACY_LOG.md`) uses `--ai text` with a model provider. That run sends
  the pages to an outside provider through `.env`; it was not run here and is left to Jonathan:
  `python -m ai.synthetic.world.styles.measure --ai text` (the documents are synthetic, so ADR 0005 allows it).

## Checks

Run on 18 December 2026 on a Windows laptop (Python 3.13), PostgreSQL 16 in a throwaway Docker container on
`127.0.0.1`:

| Check | Command | Result |
|---|---|---|
| New tests | `pytest tests/unit/ai/test_world_styles.py` | 44 passed |
| The touched areas | `pytest tests/unit/ai tests/synthetic tests/unit/test_demo_documents.py` | 206 passed (with the new tests) |
| Lint | `ruff check ai/synthetic/world/styles ai/synthetic/fonts tests/unit/ai/test_world_styles.py` | clean |
| Lint, `paper.py` | `ruff check ai/synthetic/paper.py` | one finding, RUF100 on a line this package does not change; the same finding is on `origin/features` |
| The whole suite | CI's "Run the whole test suite" step (every test except `tests/acceptance` and `tests/live`, the known failures deselected) | see the pull request's checks |
| The measure | `python -m ai.synthetic.world.styles.measure` | the table above |

What the tests check: every style renders every finish it has, the same label and seed give the same
bytes, every page carries SAMPLE and its note (and the PDF text layer says SAMPLE), the e-Invoice prints
its identifier and validation time and its QR code decodes to the `.example` address on the clean, scan
and photo finishes (OpenCV's reader, skipped where OpenCV is missing), no page names LHDN, HASiL or
MyInvois, Malay and Chinese words are drawn with glyphs (not boxes) in every style that prints them, the
SST particulars and the credit-note particulars are printed, each font folder has its OFL licence, the
styles import nothing outside the standard library, Pillow, numpy, pydantic and this repository, and the
measure picks 20 distinct documents per style and writes manifests that pass the dataset contract.

Not tested: the measure with a model (`--ai text`); foreign currency (particular (h)), since every world
document is in ringgit; printing on real paper; the OCR memory peak on the small hosting profile (the
styles run at generation time, not in the backend, so the reader's memory is unchanged).

## Jonathan's observation of 18 December: the team packs look plain

Jonathan noted on 18 December that the documents generated for the team demo companies (TKK, EHB and CDA)
look far less professional than the older KNT ones. Recorded here as asked; changing those generators is
outside this package's Touches list, so nothing here changes them.

Why they look plain: the team pack documents are drawn by `ai/synthetic/company_pack.py` (`CompanyPack.render`),
which reuses the tuning-set renderer in `ai/synthetic/generate.py` (`render_invoice_like`, `render_receipt`,
`render_bill`): grey Helvetica text and rules, one layout for every supplier. The team handout documents in
`services/admin/team_setup.py` (`render`) are a few lines of text on a blank page. The KNT demo documents come
from `services/insights/demo_documents.py`, which gives each supplier its own letterhead and layout and mixes
crisp PDFs, photocopies and phone photos.

**Can the packs use these styles later? Yes, with a small adapter.** A style needs only a label, and a pack
already holds every value it prints (supplier, buyer, number, dates, lines, rate, subtotal, tax, total, and for
notes the original number and reason). The adapter turns the spec dict `CompanyPack.render` builds into the
same label dict `label_for_document` makes, using `common.gold()` for each field, then calls
`render(style, label)` and stores the pack's labels from that label, so the ground truth stays exact. What it
needs:

- registration numbers, a TIN, an SST number (when taxed) and a bank account for each pack supplier, which the
  team packs do not all carry yet (the styles print only the fields the label has, so missing ones are left
  out rather than invented);
- a choice per document kind: bills as `multilingual` or `einvoice`, receipts as `thermal` or `handwritten`,
  credit notes as `credit_note`;
- the pack tests and the team upload flow (which read the files back) to run against the new pages.

Suggested follow-up package (not built here): "Team pack documents use the DATA-03 styles", touching
`ai/synthetic/company_pack.py` (its `render`, not the shared tuning-set renderer, so the tuning and hold-out
sets do not change), optionally `services/admin/team_setup.py`, and the pack tests in `tests/synthetic/`.
