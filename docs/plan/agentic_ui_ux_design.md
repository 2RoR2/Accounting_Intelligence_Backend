# UI and UX: the audit, the direction, the tooling and the packages

**Status: Decided (relayed), 17 December 2026.** Jonathan accepted every pick of this page through the
coordinator session, in his words "Accept all, start". Section 10 gives the outcome of each of its eleven
decisions. The planner did not hear him directly. The plan (`agentic_ai_brainstorm.md`) now counts this
page's seventeen packages: 115 decided packages, 19 approved in principle and 7 held (its 4.11 and 9.10).
This session wrote no code, installed nothing and committed nothing.

**Changed on 22 December 2026: UI-10 and UI-11 are built before UAT.** Jonathan decided it himself, in the
planner session. Asked "Build the list and bank screen redesigns (UI-10, UI-11) before UAT, about 6 more
days?", he answered "Yes, before UAT". So twelve packages are built before UAT, and five follow it.
Sections 7 and 8 show the change, and the plan's 9.10 has the rounds. Nothing else on this page changed.
The figures of 17 December for the days before UAT (section 8) were not worked out again.

**Also decided on 22 December: two rules for the screen packages, and a fix for the top bar.** Jonathan
answered "Yes, all three". Every screen package gets a look sign-off before its merge, and each of UI-08 to
UI-16 gets a screen brief before it is built (section 7). FIX-03 mends the breadcrumb and the user's name
in the top bar; its text is in the plan's 9.11.

**How it got here.** The page was written on 17 December 2026 by the planning session, as proposals. It
was revised that evening, when Jonathan asked for two changes, relayed by the coordinator ("Yes, send
both"): purposeful motion and interactive charts. They changed 5.1, 5.2, 5.4 and 5.5, added 5.8 and 6.7,
and touched 6.2, 6.3 and sections 7 to 12. The decision came later the same day.

- **What it answers.** Jonathan asked how to solve and improve the UI and UX problems and what to start
  first. He said the app "looks very sloppy with the cards and stuff".
- **How it was made.** From the frontend code on `origin/features`, seven of the team's own screenshots,
  the plan's agreed rules, and published sources (section 12).
- **Labels.** **Verified** was read in code, seen in a screenshot or read in a source. **Proposal** is the
  planner's idea. `[n]` is a source in section 12.
- **What "Proposal" means now.** The proposals of sections 5 to 8 are the picks that were accepted, and the
  packages are **Decided (relayed)** (section 10). A detail the decision did not name stands as part of
  the accepted direction, and a builder's readiness check may still adjust it.

## 1. In short

- **The cause of the sloppy look is measurable.** The app has no scale that every screen must use. Its CSS
  holds 87 different corner radii, 342 different shadows, 131 font sizes and 1,773 colours. Each feature
  drew its own boxes.
- **The app is not starting from nothing.** It already has 20 shared components, five status colours with
  a contrast table, tabular figures, dark mode and loading and error states. The work is to enforce one
  scale and to replace the insides of the shared components. It is not a rewrite.
- **The direction is a quiet ledger with purposeful motion.** Tables for lists, one level of surface,
  colour only for status, aligned figures, one money format and one date format. No glass or gradient
  behind figures. Motion is short, has a job and can be switched off (5.8).
- **shadcn/ui: yes, with conditions.** It goes behind the existing shared components, from the official
  registry only, one reviewed component at a time. It supports the app's Tailwind 4 and React 19. The whole
  track adds eight direct dependencies before UAT (6.2).
- **Charts become interactive.** They move onto shadcn/ui's chart, which is built on Recharts: a read-out
  on hover, a legend, and keyboard and screen-reader access. A chart screen loads an estimated 110 to
  120 KB more JavaScript, gzipped. Other screens load none of it (5.5).
- **Animation needs no new library before UAT.** CSS, the chart library's own animation and the app's
  existing counter cover every agreed use. The Motion library was checked and is held in reserve (6.7).
- **Impeccable: do not install it.** It is not a set of instructions only. It adds three hooks that run
  by themselves and a downloaded program, and three serious faults were reported against it in the last
  three weeks (6.4).
- **Seventeen packages are decided (relayed).** The first three are UI-01 (baseline and guard rails),
  UI-02 (tokens, type and theme) and UI-03 (the old CSS moved onto the scale by a script). UI-17 builds
  the chart parts before FE-07. Twelve are built before UAT: UI-01 to UI-11 and UI-17. It was ten until
  22 December, when UI-10 and UI-11 joined them.
- **The days before UAT did not move: still about 51.** A fourth builder owns every frontend package and
  builds one pull request at a time. The ten packages are about 26 builder days, and that builder takes
  them (section 8). That was on 17 December. UI-10 and UI-11 add about 6 builder days, and the figure was
  not worked out again.
- **Money and negatives are settled.** "RM" on screen, and "MYR" only where currencies mix. Negatives use
  brackets in statements, reports and exports, and a minus sign on screens. This is to be confirmed with
  SAIC's accountants at UAT (section 10, point 6).

## 2. What was looked at

- **Verified: the frontend has not changed since 4 December.** It was fetched on 17 December and
  `origin/features` is still `d2c4c47`, with no commits after it. The branch was copied to a scratch
  folder to be read. No checkout was touched.
- **Counted by script.** One script counted every style value in the 26 CSS files and common patterns in
  the 329 TypeScript files. A second measured how far the values sit from a small scale.
- **Seen on screen.** Seven of the 343 screenshots in `docs/screenshots/`, which the team took on 30
  November and 1 December against the demo company:
  - the accountant's dashboard, on desktop and on a phone;
  - document review, bank reconciliation and one form's buttons, on desktop;
  - the AI Inbox in dark mode;
  - the landing page.
- **Read in sources.** Three research passes: on the design skills and Impeccable, on the reference
  products, and on the tools (shadcn/ui, Tailwind, Playwright and the rest). Versions come from the npm
  registry as read on 17 December 2026.
- **Not seen on screen.** The Super Admin console, the settings pages, the long forms and sign-in. They
  were read in code only, and the page says so where it matters.
- **Not done.** The app was not run, no screen reader was used and no user was watched. This is a review
  against rules, not a usability test.

## 3. The audit: what is wrong today

### 3.1 The numbers

**Verified** on the frontend at `d2c4c47`. Counts are of declarations in the CSS unless stated.

| Measure | Today | Note |
|---|---|---|
| CSS files and lines | 26 files, 16,342 lines | 14,597 for the app, 1,746 for the public site |
| Different corner radii | 87 | In 828 places. 10px, 50%, 999px, 12px, 8px, 14px and 16px lead |
| Different shadows | 342 | In 438 places |
| Different font sizes | 131 | In 1,133 places. 222 in the app are under 12 px, down to 8 px |
| Font weights | 11 | Including 550, 650, 750 and 850 |
| Colours written out | 1,773 different, 5,070 uses | Against 2,209 uses of a variable |
| Variables defined | 260 | Several palettes side by side |
| `!important` | 1,768 | 868 in `common.css`, 315 in `theme.css`, 212 in `dark-surfaces.css` |
| Dark-mode selectors | 1,432 in the app's CSS | Dark mode is a second set of overrides |
| Screen-width breakpoints | 204 media queries | On at least 12 different widths |
| Glass (`backdrop-filter`) | 90 | |
| Gradients | 289 | |
| Animations | 119, with 87 keyframe sets | |
| Class names | 2,163 | 73 contain "card", 31 "panel", 56 "badge", "pill", "chip" or "tag" |
| Tailwind utilities in the pages | About 5% of class names | 218 of 4,161. Tailwind 4 is installed and barely used |
| Rules on bare elements | 88 in `common.css` | Such as `button` and `input`. No cascade layers are used |
| Pages | 80 | 37 local admin, 17 accountant, 12 Super Admin, 12 public, 2 other |
| Shared components | One file, 524 lines, 20 exports | `src/components/common/ui/index.tsx` |
| CSS loaded on each page | All 15 global files | 843 KB of source, about 152 KB gzipped (see the note) |

Note on the last row: the root layout imports every stylesheet, the landing page's included. The gzip
figure is my own compression of the source files. It is not the size of the built bundle, which was not
measured.

### 3.2 What is already good, and should be kept

**Verified.** The plan should build on these.

- **Shared components are widely used.** `Panel` is used in 60 files, `LoadingState` in 54, `ErrorState`
  in 49, `Field` in 44, `PageHeader` in 40, `DataTable` in 37 and `Modal` in 24.
- **Status colours have meaning and a contrast table.** `finance.css` defines success, clay, AI indigo,
  warning and danger. The team's notes record every pair against WCAG's 4.5:1, the lowest at 5.20:1.
- **Figures are tabular.** Every digit in the app uses tabular lining figures, and `DataTable` right-aligns
  number columns.
- **Dark mode exists** on every screen seen, and by default it follows the device's setting.
- **Accessibility basics are in place:** 103 `:focus-visible` rules, a native `<dialog>` for modals, a
  skip link, `scope` on 115 table headers, 30 reduced-motion rules, and up and down buttons beside the
  dashboard's drag handle.
- **Charts have text alternatives.** The SVG charts carry `role="img"` and a spoken label.
- **The team already tests and photographs.** There are 79 unit-test files, 10 browser tests and 343
  before-and-after screenshots.
- **The wording is plain and led by the task,** for example "7 things need you today".

### 3.3 By page type

One shell and one set of components serve all three consoles. So the faults repeat across the consoles.
They do not differ by console, except in the length of the menu.

| Page type | Where | What is wrong | Evidence |
|---|---|---|---|
| Dashboards | Accountant, local admin, Super Admin; also Today and Insights | A greeting banner with a photo, a moon and a clock comes first, the filters second and the work third. On a 390 px phone the first task starts about 925 px down, below the first screen | Screenshots (accountant only) |
| | | Three levels of box: a panel, then bordered rows or tiles inside it, then an icon chip inside those | Screenshot |
| | | The handles for rearranging panels float over each panel's corner | Screenshot |
| | | Four solid blue tiles in a style used nowhere else, then three lines of small print to explain them | Screenshot |
| | | Bar charts with no axis, no values and no month names | Screenshot |
| Lists and tables | Documents, records, exceptions, contacts, catalogue, approvals, users, companies | The shared table shows 8 rows a page, fixed. It cannot sort, filter by column, select rows or hide columns | Code: `DataTable` |
| | | 37 files use the shared table and 17 others build a `<table>` by hand | Code |
| | Bank reconciliation | Each bank line is its own card, 22 on the screen seen. The amounts do not share a right edge, because the status pill beside them changes width | Screenshot |
| | | An empty detail panel takes about a third of the width until a line is chosen | Screenshot |
| Document review | Accountant and local admin | One blocker is stated five times: a banner, a large card, the checks line, "1 check blocks approval" and "1 issue blocks submission" | Screenshot |
| | | When the original file is missing, the viewer shows raw JSON and the browser's "Pretty-print" box | Screenshot |
| | | Five buttons in the action area, two of them styled as the main action | Screenshot |
| | | The page title is the file name, with a long ID under it | Screenshot |
| Forms | Sales and purchase documents, settings, registration, bank-line actions | An error is not tied to its field. `aria-invalid` appears once in the code, and `Field` has a hint but no error slot | Code only |
| | | 286 form controls, while 44 files use `Field`. The rest are labelled by hand or by `aria-label` | Code only |
| | | Six destructive or leave-page actions use the browser's own confirm box | Code |
| Settings and admin | Settings, users, validation rules, the Super Admin's companies | Built from the same components, so they share the table and form limits above | Code only. Not seen on screen |

### 3.4 Hierarchy, density and consistency

- **Verified: decoration repeats on every page.** The pages use an "eyebrow" label 56 times, a middle dot
  as a separator 170 times and a right-arrow icon 69 times. The CSS has 66 upper-case rules and 203
  letter-spacing rules. A pill that says "BANKING" sits above the title "Bank reconciliation", under a
  breadcrumb that already says "Reconciliation".
- **Verified: these are known marks of a generated page.** Anthropic's own design skill lists them:
  eyebrow labels above every heading, middle-dot strings, arrows on links, and "content chopped into
  identical rounded cards" `[1]`.
- **Verified: small text in large boxes.** The base size is 13 px, and 222 declarations go below 12 px.
  The boxes around the text are roomy. So the screens are both hard to read and low in density.
- **Verified: no web font is shipped.** The CSS names system fonts, so the typeface changes with the
  device. Weights of 700 and 800 carry most headings and figures.
- **Verified: the local admin's menu is long.** That console has 37 pages against the accountant's 17.

### 3.5 Empty, loading and error states

- **Verified: most screens have them.** The gap is narrower than expected. `EmptyState` is used in only 18
  files, against 54 for loading and 49 for error.
- **Verified: three gaps.** The raw JSON in the document viewer; one `loading.tsx` and one `error.tsx` for
  80 pages, with no `global-error.tsx`; and no stated order between the states.
- **Proposal: adopt Stripe's order.** Loading first, then error, then empty, then content. An empty
  result after filtering offers "Clear filters" and not "create your first item" `[9]`.

### 3.6 Accessibility, against WCAG 2.2 level AA

**Verified** in code unless marked. Nothing was tested with a screen reader. The six criteria that are new
in WCAG 2.2 at levels A and AA are marked "new" `[23]`.

| Criterion | Standing | Evidence |
|---|---|---|
| 1.4.3 Contrast of text (4.5:1) | Passes for the status colours. Unmeasured elsewhere | The team's table. Glass and gradient surfaces were not measured |
| 1.4.11 Contrast of controls (3:1) | Unmeasured | |
| 1.4.1 Colour is not the only signal | Passes on the screens seen | Badges carry words |
| 2.4.7 Focus is visible | Likely passes | 103 rules. 22 rules remove an outline and need checking |
| 2.4.11 Focus not hidden (new) | To test | A fixed glass top bar and fixed table headers can cover the focused item |
| 2.5.7 Dragging has another way (new) | Passes on the dashboard | Up and down buttons beside the handle |
| 2.5.8 Targets of 24 by 24 px (new) | Icon buttons pass at 40 px. Small links and chips to measure | Code |
| 3.2.6 Help in the same place (new) | Passes on the screens seen | Help in the sidebar and the footer |
| 3.3.7 No repeated entry (new) | Not checked | |
| 3.3.8 Sign-in without a memory test (new) | Not checked | Sign-in was not seen. Pasting and password managers must work |
| 3.3.1 Errors are identified | Weak | 3.3 above: errors are not tied to fields |
| 4.1.2 Name, role and value | Mixed | 374 `aria-label`s, but six browser confirm boxes and hand-built tables |
| Automated checks | None | No accessibility test runs, locally or in the pipeline |

### 3.7 Mobile and dark mode

- **Verified: phones were considered.** Seven screens have phone screenshots, tables scroll sideways and
  the menu collapses.
- **Verified: the breakpoints are not a system.** The 204 media queries use at least 12 widths, among them
  520, 560, 640, 700, 720, 760, 761, 800, 850, 900, 1000 and 1100 px.
- **Verified: dark mode costs double.** It is written as overrides: 1,432 dark selectors, and 527
  `!important` rules in the two dark files alone. Every new style has to be written twice.
- **Not tested:** a real phone, and a browser's 200% zoom.

### 3.8 Money and dates

- **Verified: two names for one currency.** The dashboard shows "RM 109,233.90". Bank reconciliation and
  the AI Inbox show "MYR 10,426.00". Both were taken in the same session.
- **Verified: three date forms.** "29 Nov 2026" on documents, "2026-11-24" on bank lines and "2026-11" in
  the dashboard's ledger.
- **Verified: negatives vary.** "-RM 2,152.90" in one place and "-MYR 1,850.00" in another. Reconciliation
  adds a plus sign to money in, and the dashboard does not.
- **Verified: the cause.** There is a shared helper for each, `money()` and `formatDate()`, both set to
  the `en-MY` locale. But at least six other places format money themselves:
  - two write the code "MYR" on purpose: the inbox's own `formatMoney`, and the public shared document,
    which asks for the currency code;
  - the close page turns "MYR" into "RM" by hand;
  - the forms and one chart join the currency code to a number themselves.
- **Verified: the same habit elsewhere.** `toFixed` is used 35 times in 17 files, and `Intl` is called
  directly 33 times.
- **Verified: the locale already has the answer.** For `en-MY` and for Malay, the Unicode data gives "RM"
  as the symbol for ringgit `[49]`. Screens show "MYR" only where the code bypasses it.

### 3.9 The twelve problems, in order

1. **No enforced scale.** Radii, shadows, type sizes and colours are free values (3.1).
2. **Boxes inside boxes,** with pills, chips and eyebrow labels on every heading (3.3, 3.4).
3. **Lists are not working tables.** Eight rows a page, no sorting, no selection (3.3).
4. **Money and dates differ by screen** (3.8).
5. **The first screen is decoration,** most of all on a phone (3.3).
6. **Document review repeats itself** and shows a raw error (3.3).
7. **Dark mode is a second stylesheet** held together by `!important` (3.7).
8. **Type is too small and changes with the device** (3.4).
9. **Form errors, confirm boxes and missing accessibility tests** (3.6).
10. **Every page loads all the CSS** (3.1).
11. **Dashboard charts have no axis or values** (3.3).
12. **Nothing guards the look.** The pipeline runs lint, types, unit tests and a build. It runs no browser
    test, no screenshot check and no dependency audit.

## 4. Four corrections to what was passed on

- **"No design tokens."** Verified otherwise: 260 variables exist, with five status colours and a contrast
  table. What is missing is one scale that everything must use, and a check that fails when it is not.
- **"No component library."** There is no third-party one. There is an in-house set of 20 components that
  most pages use. This changes the plan: the insides of those components are replaced first, so most
  pages improve without being touched.
- **"Fetch the frontend again."** Done. It is unchanged at `d2c4c47`.
- **"646 radius and shadow rules in `common.css`."** My count of the two words in that file is 716. The
  method differs. The size of the problem is the same.

## 5. The direction (accepted on 17 December; section 10)

### 5.1 Eleven principles for a finance app

1. **Figures first.** Tabular figures, right-aligned, one money format, one date format `[22]` `[25]`.
2. **Tables for lists, cards for one object.** A list of bank lines is a table, not 22 cards.
3. **One level of surface.** No box inside a box. Group with space or a hairline `[13]`.
4. **Colour means status.** Greys, one brand blue and the five status colours the app already has.
   "When everything is visually prominent, nothing stands out" `[26]`.
5. **Quiet surfaces.** A hairline border, no shadow on cards, one shadow for menus and dialogs, two radii.
6. **No glass or gradient behind text or figures** (5.3).
7. **Work before greeting.** The first screen shows what needs the person.
8. **Every state is designed,** in one order: loading, error, empty, content `[9]`.
9. **AI looks different and explains itself.** Keep the indigo colour for anything the AI suggested, with
   the reason and the source one click away. This is already a convention in `finance.css`.
10. **Accessibility is a gate.** WCAG 2.2 level AA, checked by a tool and by hand.
11. **Motion has a job.** It gives feedback, shows where something came from, or shows that work is
    running. It is short, it can be switched off, and it never moves a figure someone is reading (5.8).

### 5.2 What to take from each product

Patterns, not branding. "Not found" means the product publishes nothing on the point.

| Product | Take | Evidence |
|---|---|---|
| Stripe | Row selection with bulk actions, pinned columns, a typed money cell. Filter chips with "Clear filters" shown only when a filter is on. The fixed order of states. Colour from a restricted set chosen for contrast | Stripe's own UI documents and its colour article `[9]` `[10]` `[11]` |
| Linear | Saved views in the sidebar. A dimmer sidebar so the work leads. Few separators: "Structure should be felt not seen". A theme built from three inputs, which also gives a high-contrast theme | Linear's own articles `[12]` `[13]` |
| Xero | Tabular numbers and aligned decimals, and tokens that flow from design into code | Xero's own post of 13 November 2026 `[14]`. Its design system is behind a sign-in |
| Ramp | Tick boxes with a bulk toolbar at the bottom, and a filtered table saved as a view | Help pages only `[15]` `[16]` |
| Mercury | A transactions table that "works like a spreadsheet", with a chart above it that follows the filters | One blog post `[17]` |
| All five | Not found: rules on shadows, and how negative amounts are shown | |

- **Row heights.** IBM's Carbon system gives five, from 24 to 64 px, with 40 px as the default `[24]`.
  Proposal: 40 px by default and 32 px as a compact choice.
- **Apple's principles.** Apple restated eight in June 2026. The ones that matter here are "Establish
  hierarchy", "Keep visuals and interactions consistent" and "Don't mistake delight for decoration"
  `[18]`.
- **What "Apple-like" means on this page.** Four qualities, each with a place in the plan:
  - **Spacing.** One 4 px scale and even, generous gaps (5.4).
  - **One strong typeface.** One family, six sizes, three weights and tabular figures (5.4).
  - **Restraint.** Greys, one blue, colour only for status, and no decoration (5.1).
  - **Smooth, purposeful motion.** Apple's own page says "Add motion purposefully, supporting the
    experience without overshadowing it" `[59]`. It also asks that motion be optional, that feedback be
    brief, that frequent actions stay still and that people can cancel it. Section 5.8 turns these into
    rules.
- **The Apple tools.** Apple's guidelines are used here as a source. The reviewer tool Jonathan was shown
  is for native apps and stays avoided (6.3).

### 5.3 Glass: the sources are against it behind figures

- **Verified: Apple limits its own glass.** "Don't use Liquid Glass in the content layer" `[19]`.
- **Verified: Nielsen Norman Group agrees.** Contrast over a translucent surface changes across the
  element `[20]`, and its review of Apple's design found text over busy backgrounds hard to read `[21]`.
- **Proposal.** Figures and tables sit on opaque surfaces. The app's glass top bar and gradient sidebar
  become flat. This agrees with the coordinator's view.

### 5.4 The scale

| Token | Proposal | Today |
|---|---|---|
| Colour | A grey scale, the brand blue, and the five status colours kept as they are. Five chart colours (5.5). Light and dark defined once, as one set of variables | 1,773 colours; dark mode as overrides |
| Type | One shipped typeface with tabular figures, held in the repository. Sizes 12, 13, 14, 16, 20 and 28 px. Nothing under 12 px. Three weights | 131 sizes, 11 weights, no shipped font |
| Space | Tailwind's 4 px scale, with its 2 px half steps | 77 gap values; most already fit |
| Radius | 6 px for controls, 10 px for containers, and full for pills and avatars | 87 values |
| Shadow | None on cards. One for menus and dialogs. One focus ring | 342 values |
| Rows | 40 px, with 32 px compact | Not set |
| Breakpoints | Tailwind's defaults | 12 or more widths |
| Motion | Four durations and three easing curves (5.8). Every animation has a reduced-motion form. No loop except a loading sign | 119 animations, 23 durations, 7 curves, 66 loops |

- **Verified: Tailwind 4 can hold this scale.** Its `@theme` block turns each variable into utility
  classes and a CSS variable. A whole default scale is replaced by setting it to `initial` first, for
  example `--radius-*: initial;` `[41]`.
- **Verified: dark mode can keep the app's own switch.** Tailwind documents a dark variant that follows a
  `data-theme` attribute, which the app already sets `[42]`.
- **Verified: the theme cannot close the spacing scale.** Tailwind 4 accepts any number in a spacing class
  `[52]`. So odd spacing is caught by UI-01's count, not by the theme.
- **Proposal: the typeface file is kept in the repository** and served with the app, so no page depends
  on a font service. Which typeface is a choice for UI-02; it must have tabular figures.

### 5.5 Charts: interactive, on shadcn/ui's chart and Recharts

- **Changed on 17 December.** The earlier version proposed keeping the hand-drawn charts. Jonathan asked
  for interactive ones, and this section replaces it.
- **Proposal: one chart library.** shadcn/ui's chart, which is built on Recharts, for every chart with an
  axis: the dashboards, the insights page and FE-07's forecast.
- **What it gives.** A read-out on hover or focus, a legend, colours from tokens in both themes, and
  series that switch on and off. FE-07's what-if toggles are ordinary state that the chart redraws.
- **Verified: shadcn/ui does not hide the library.** Its page says "We do not wrap Recharts" `[39]`, and
  its registry file names Recharts 3.8.0 `[36]`.
- **Verified: Recharts 3.8.0,** from the npm registry and its own type files:
  - MIT licence, published on 6 March 2026. It accepts React 16.8 to 19.
  - Keyboard and screen-reader support is on by default `[57]`. The arrow keys move along the points and
    each point is announced `[58]`.
  - Its animation follows the reader's reduced-motion setting by default `[57]`.
  - It has 11 direct dependencies, a state library among them, and brings 38 packages in all `[66]`.
  - No known flaw is listed against 3.8.0 itself `[67]`.
- **Verified: the size, per chart screen.** A public bundling service built each list of imports below,
  with React left out `[56]`:

| What a screen imports | Minified | Gzipped |
|---|---|---|
| A line chart with axes, grid, read-out and legend | 367 KB | 110 KB |
| A bar chart with the same | 373 KB | 112 KB |
| Line, area, bar, a mixed chart and a reference line | 405 KB | 120 KB |
| The whole package, for comparison `[40]` | 515 KB | 137 KB |
| The first line again, on the newest version, 3.11.3 | 450 KB | 132 KB |

- **What the numbers mean.** Leaving out unused code saves only about a fifth. The first chart costs
  about 110 KB gzipped and each further kind costs little. So the estimate is 110 to 120 KB of
  JavaScript, in one file that every chart screen shares and the browser downloads once.
- **It is an estimate,** not a build of this app. UI-17 measures the real figure with `next build`, which
  prints each route's first-load size `[51]`.
- **Who pays.** Only screens with a chart. Seven feature files draw one today.
- **Two rules keep it off the other screens.** The chart parts live in their own folder and are never
  exported from the shared component file, which most pages import. And they load on demand with Next's
  `next/dynamic`, behind a skeleton `[68]`. UI-17's test checks that a page with no chart grows by 1 KB
  or less.
- **Verified: the frontend is on Vercel,** so the backend's 512 MB limit does not apply. The cost is
  download and start-up time in the reader's browser, and more packages to audit.
- **The pin.** Stay on 3.8.0, the version shadcn/ui's file names, written exactly and with no range. The
  newest release is 22 KB larger for the same chart. Moving is a reviewed change with the size measured
  again.
- **Access is more than the keyboard layer.** Proposal: every chart has a title, one sentence saying what
  it shows, and a "Show as table" switch. Series differ by line style or marker as well as colour.
  VoiceOver users must turn Quick Nav off before the arrow keys work `[58]`, so the table is the
  dependable route.
- **Figures in a chart** use the one money format of UI-07 in the read-out. Axis labels may be shortened.
- **Verified: the hand-drawn charts are more than the earlier version counted.** It gave 357 lines in two
  files. A wider search finds six files: two chart modules of 333 and 197 lines, two single charts of 139
  and 26 lines, and two screens with a chart drawn inline. All carry spoken labels. Only the insights
  charts show a read-out on hover.
- **Proposal: remove them as each screen moves.** UI-17 rebuilds the insights module, which holds the
  forecast chart FE-07 builds on. The others move with their screens, in UI-09, UI-11 and UI-14. No
  hand-drawn sparkline is kept, because no screen has one today. If one is wanted later it is drawn by
  hand, so that a table page does not load the chart library.
- **visx and the FE-07 spike.** Recharts is the default and the visx spike is dropped. visx is a set of
  low-level parts, so the read-out, the legend and the keyboard access would be built by hand, which is
  the work this change is meant to save. What remains is the size check inside UI-17. If a chart route
  grows by more than 130 KB gzipped, the on-demand loading is fixed first. Another library is considered
  only after that.

### 5.6 The mascot

- **Verified:** it is imported by the assistant panel, the AI Inbox, the Fraud Shield, the close page, the
  report pack and the landing page. How large it appears on those screens was not checked.
- **Proposal: the mascot lives at the edges.** It stays on the landing page, sign-in and first run, on
  empty screens with no data yet, and on the assistant's button and panel.
- **It leaves the work.** No mascot in tables, on approval or posting screens, on fraud warnings or on
  errors about money. It is never the only sign of a status, and it does not move in the work area.

### 5.7 The landing page and the app

- **Verified: the landing page is in better shape than the app.** On the one screenshot seen it has clear
  sections and consistent type.
- **Proposal: two registers, one set of tokens.** The landing page stays expressive. The app is quiet.
  They share the colours and the typeface.
- **Proposal: split the CSS.** The public pages load their 1,746 lines and the app loads its own. Today
  each loads both.

### 5.8 Motion: short, purposeful and optional

- **Changed on 17 December.** The earlier version allowed almost no motion. Jonathan asked for animation
  that makes the app feel finished. This section says where it helps and where it must not appear.
- **Verified: what is there today,** counted in the CSS and read in the code:
  - 119 animations and 145 transitions, with 23 different durations and 7 easing curves.
  - 66 animations loop for ever: 42 in the app's own stylesheets, 24 on the public site and the mascot.
  - Of the 42, 13 are plain loading signs such as skeletons and spinners. 20 carry the product's name and
    draw drifting backgrounds, orbits and a breathing wordmark. 6 belong to the access-denied page, 2 to
    the assistant's button, and one could not be named by the script.
  - `transition: all` appears 19 times.
  - The dashboard's counter rolls each digit for 1.4 s and starts each digit 90 ms after the last. A
    seven-figure sum takes about 2.1 s, and it rolls again whenever the value changes. It already
    honours reduced motion and carries a spoken label.
- **Verified: what the sources ask.**
  - Apple: add motion with a purpose, make it optional, keep feedback brief, leave frequent actions
    still, and let people cancel it `[59]`.
  - Nielsen Norman Group: "the duration of most animations should be in the range of 100–500 ms". About
    100 ms for simple feedback, 200 to 300 ms for a dialog, a little longer to enter than to leave, and
    an ease-out curve most often `[60]`.
  - WCAG 2.2: anything that moves for more than five seconds beside other content needs a way to pause,
    stop or hide it, unless it is essential. That is level A `[61]`. Being able to switch off motion that
    an action triggers is level AAA `[62]`; rule 3 below goes that far.

**The rules (Proposal):**

1. **Every animation has a job:** feedback, orientation or status. Decoration is not one inside the app.
2. **Tokens only.** Four durations and three curves, in the table below. No component writes its own.
3. **Every animation honours reduced motion.** Movement and scaling stop. A short fade may stay. A
   count-up or a chart shows its final state at once.
4. **A money figure is still while it is read.** A total may count up once, when a dashboard first
   loads. It never animates in a table, a form, a review, an approval or a report. When a figure changes
   later it changes at once. The true value is in the page's text from the first frame.
5. **Nothing is long and nothing loops.** No animation runs longer than 400 ms. The one exception is a
   loading or "working" sign, which stops when the work stops and has a still form.
6. **Motion is never the only signal.** A tick comes with the word "Approved". A working sign comes with
   the step's name.
7. **Motion never makes anyone wait.** It can be interrupted, and the next click works at once.
8. **Frequent actions stay still:** typing, tabbing, sorting, paging and keyboard shortcuts.
9. **Only opacity and position animate.** No `transition: all`.

| Token | Value | For |
|---|---|---|
| `--duration-fast` | 120 ms | Hover, focus, press |
| `--duration-base` | 200 ms | Menus, read-outs, a row entering, the tick, anything leaving |
| `--duration-slow` | 300 ms | A dialog or sheet entering |
| `--duration-data` | 400 ms | A chart drawing in and a total counting up, on first load only |
| `--ease-out` | `cubic-bezier(0.2, 0, 0, 1)` | Entering and responding |
| `--ease-in-out` | `cubic-bezier(0.4, 0, 0.2, 1)` | Moving from one place to another |
| `linear` | | Fades and progress only |

The values are the planner's starting point inside the published range `[60]`. UI-02 tunes them on screen.

**Where motion is used (Proposal):**

| Use | What the person sees | Built with | Package |
|---|---|---|---|
| A dialog, sheet or menu opens and closes | A fade and a rise of 8 px: 300 ms in, 200 ms out | CSS transitions on the state attributes Base UI provides `[63]` | UI-04 |
| Skeleton placeholders | A slow shimmer while loading only, and still blocks with reduced motion | The existing `SkeletonReveal` and CSS | UI-03, UI-04 |
| An approval | The tick draws once, beside "Approved" | CSS on an SVG stroke, in a new small shared part | UI-04 |
| An agent task is running | Three moving dots beside "Working" and the step's name. It stops with the work | CSS, in a new small shared part | UI-04 |
| Rows appear after a filter | A fade and a rise of 4 px, on the first ten rows only | CSS `@starting-style` `[64]` | UI-05 |
| A total on a dashboard | It counts up once on first load, in 400 ms | The existing counter, shortened | UI-07 |
| A chart | It draws in once on first load | Recharts' own animation `[57]` | UI-17 |
| Rows leaving, rows changing order, a row opening into its page | Not animated before UAT | A library or view transitions (6.7) | Later |

- **How it is checked.** UI-01's screenshots are already taken with animations off `[44]`. UI-01 adds one
  run with reduced motion set `[69]` and records how many animations still run, as one more ceiling.
  UI-16 turns that ceiling, and "no loop outside a loading sign", into hard gates.
- **The old animations.** UI-03's script moves durations and curves onto the tokens and lists every loop.
  In the app's stylesheets, a loop that is not a loading sign is set to play once. The landing page keeps
  its own motion (5.7), inside WCAG's five-second rule `[61]`.
- **The mascot** does not loop inside the app (5.6).

## 6. Tooling

### 6.1 Three ways to do it

| Way | What it is | For | Against |
|---|---|---|---|
| A | Tokens only, and restyle the in-house components | No new dependency | Keeps the weak table, the hand-built dialogs and the form gaps |
| **B (recommended)** | shadcn/ui parts placed behind the in-house components, plus tokens | Pages keep calling `Panel`, `Modal`, `Field` and `DataTable`, so 60 files improve without edits. FIX-01, FIX-02 and LEGAL-01 need not wait | Two layers until the migration ends |
| C | Replace everything page by page with shadcn/ui components | Cleanest result | Every page changes. Nothing improves until its turn. Highest risk before UAT |

### 6.2 shadcn/ui: yes, with six conditions

- **Why yes.** It is built on Tailwind, which the app already has. Its components are copied into the
  repository, so they are reviewed and owned like any other code. It brings an accessible dialog, select,
  tabs and menu, and a guide for building a table on TanStack Table `[37]`.
- **Verified on 17 December,** from its own documents, its registry files and the npm registry:
  - It supports Tailwind 4 and React 19 `[32]`. The command-line tool is `shadcn` 4.24.1, MIT licence.
  - Since July 2026 new projects use Base UI for the behaviour underneath. Radix remains a choice and "is
    not being deprecated" `[33]`.
  - Setting it up writes `components.json` and `lib/utils.ts`, and adds two imports and a few base rules
    to the global CSS `[34]` `[36]`.
  - It adds three runtime packages (`class-variance-authority`, `cn` and `@base-ui/react`) and two for
    development (`tw-animate-css` and `shadcn` itself). The app already has its icon package `[36]`.
  - A dialog, a select, a table and the new `Field` add no further package `[36]`.
  - It has no update command. A copied component is compared with the newer one by `add --diff` `[34]`.
  - Its rule for registries: "No script execution: The CLI doesn't execute any code from registry
    resources". Its advice: "Only add registries you trust" `[35]`.
- **What is left out, and why.** Each of these brings packages the app does not need `[36]`:
  - the toast, which adds `sonner` and `next-themes`. The app has its own toast and theme switch;
  - the older `Form`, which adds `react-hook-form` and `zod`. The new `Field` is enough to wire errors;
  - the calendar, whose registry entry asks for an unpinned `react-day-picker@latest`;
  - the drawer and the command menu.
- **What is now taken: the chart.** Its registry entry names `recharts@3.8.0` and the `card` part `[36]`.
  UI-17 adds it (5.5).
- **Proposal: Base UI, the current default.** New documents and fixes will be written for it first. The
  planner has no measurement that favours either. UI-04's first test, the dialog, is the check.
- **The conditions:**
  1. The official registry only. No third-party registry is added to `components.json`.
  2. One component per review, previewed with `--dry-run` first, with the lock-file change read.
  3. A person runs the tool, at a pinned version. Never `npx shadcn@latest`, which runs whatever is newest.
  4. The parts go behind `src/components/common/ui`. Pages do not import them directly at first.
  5. New packages wait the same days as SEC-02 asks of the backend.
  6. The tool itself is reviewed as a development dependency. It has 33 direct dependencies of its own.
     Its `eject` command removes it from the project after set-up; UI-04 decides whether to use that.
- **A limit of the registry rule (the planner's reading).** The tool does not run registry code. But the
  npm packages a component names are installed in the usual way, and an npm package can run a script on
  install. So the lock-file review of condition 2 still matters.
- **In total before UAT: eight new direct dependencies.** The five above, `@tanstack/react-table` for
  UI-05, `@axe-core/playwright` for UI-01 and `recharts` for UI-17. Recharts brings 38 packages in all,
  `@base-ui/react` 8 and `@tanstack/react-table` 4 `[66]`. The other five were not counted. No animation
  library is among the eight (6.7).
- **A gap this shows.** SEC-02 covers the backend's pipeline only. The frontend's pipeline has no
  dependency audit. **Decided (relayed), 17 December:** the frontend gets the same rules, and UI-01 adds
  the audit step (section 10, point 9).
- **A point for UI-04 to check.** The app's icon package is at version 0.468 and the current one is 1.94.
  The copied components import icons by name, so those names must exist in the app's version.
- **The main technical risk** is that the old CSS overrides the new parts. It is set out in 6.5.

### 6.3 Claude Code skills

| Skill | What it is | Verdict |
|---|---|---|
| `frontend-design` (Anthropic) | One markdown file, no code. Verified on this machine and in its repository `[1]` | **Use,** for the landing page and for critique. For the app, `docs/DESIGN_SYSTEM.md` is the brief and the skill must follow it |
| ECC `design-system`, `accessibility`, `frontend-a11y`, `e2e-testing` | Markdown, already installed here | **Use** as checklists for audits and tests |
| ECC `make-interfaces-feel-better` | Markdown, already installed | **Use late,** for the last pass on a migrated page |
| Taste Skill | Node scripts, and a hook that runs one when a session stops `[29]` | **Avoid** |
| Emil Kowalski's skills | Markdown only. Five files were read on 17 December: `animate`, `review-animations`, `improve-animations`, `emil-design-eng` and `apple-design`. None tells the agent to run or install anything, and their rules agree with 5.8 `[30]` | **Use two as checklists, read from the repository and not installed:** `animate` when building and `review-animations` when reviewing. Installing the plugin brings all 21 skills, and one of the others tells the agent to install packages |
| Kowalski's `apple-design` | One markdown file: a third party's reading of Apple's approach, for the web. Mostly gestures, springs, dragging and translucent surfaces `[30]` | **Read once,** for how a sheet or dialog should feel. Not a rulebook here: the app has no drag gestures, and 5.3 rules out translucent surfaces behind figures |
| Apple HIG reviewer | Markdown, for native Apple apps; the repository copies Apple's text `[31]` | **Avoid,** as before |
| ECC `motion-foundations` | One markdown file, already installed, no commands. Its rules match 5.8: tokens only, reduced motion first, never animate layout | **Use as a checklist.** Its code samples assume the Motion library; they wait for 6.7 |
| ECC `motion-patterns` | One markdown file. Patterns for buttons, dialogs, toasts and lists, written for the Motion library's full component and never its smaller lazy form | **Only if Motion is adopted,** and then rewritten to the lazy form of 6.7 |
| ECC `motion-advanced` | One markdown file. Dragging, gestures, text effects and looping loaders | **Avoid.** These are what 5.8 leaves out |
| ECC `liquid-glass-design`, `taste` | For iOS glass and for video | **Avoid** |

- **Changed on 17 December.** The last seven rows replace three. With motion now part of the direction,
  the motion skills were read again, file by file. Nothing was installed.
- **On Jonathan's question, whether the Apple design skills can be used.** There are three different
  things. Apple's own guidelines are used, as a source (5.2, 5.8). An Apple-style skill that is safe to
  read exists (`apple-design`, above). The reviewer tool stays out, because it is for native apps and
  republishes Apple's text. None of the three is needed for the look, which comes from the scale, the
  typeface and the motion rules.
- **One rule.** One design skill per task, and the design page wins over any skill.
- **Follow-up.** The ECC plugin on this machine is itself third-party and already runs hooks. GOV-01's
  rule applies to it as well.

### 6.4 Impeccable: the vetting result

**Verified twice:** by a research pass and by my own reading of the repository's files and issues.

- **What it is.** `pbakaus/impeccable`, by Paul Bakaus, now run as a company with paid plans. Apache-2.0,
  about 127,000 stars. The commands are now `/impeccable audit` and `/impeccable polish` `[2]`.
- **It is not instructions only.** The plugin registers three hooks: at session start, after every edit
  or write, and at stop `[3]`. Each runs a launcher script, which downloads a native program into
  `~/.impeccable/bin/` and checks its hash against a list shipped beside the script `[4]`.
- **Hooks run outside the permission system.** Anthropic's own page says a plugin "can execute arbitrary
  code on your machine with your user privileges" `[8]`.
- **Three faults in three weeks,** all from its own issue tracker:
  - its live mode could start an agent with approvals and the sandbox off. Fixed in 4.13.2 `[5]`;
  - its output told the agent to discount its system prompt. Removed on 13 December `[6]`;
  - it recorded consent to telemetry without asking, and ran its hooks in every repository. The telemetry
    part was fixed on 15 December. The fix for the hooks is not confirmed `[7]`.
- **It changes several times a day,** so a version that was reviewed does not stay reviewed.
- **In fairness.** The maintainer answered each report openly and fixed it within two weeks. There is no
  sign of bad intent.
- **Verdict: do not install it.** GOV-01 asks that tools the assistants use are "reviewed like code". A
  downloaded program cannot be. This is the supply-chain risk ASI04 names `[27]`. A scan of 3,984 public
  skills found 76 with malicious payloads `[28]`.
- **What is lost, and the replacement.** The audit and polish checklists. The metrics script, the
  accessibility tool and the design page give the same checks with nothing installed. Its markdown files
  can be read for ideas without installing anything.
- **If Jonathan still wants it later:** only in a throwaway clone with no secrets and no client data,
  hooks declined, the offline switch on, telemetry off and one pinned version.

### 6.5 The old CSS and the new parts on one page

- **Verified: the old CSS wins today.** Tailwind 4 puts its utility classes inside a CSS layer `[41]`. MDN:
  "Styles that are not defined in a layer always override styles declared in named and anonymous layers"
  `[43]`. The app's old CSS is in no layer, and 88 rules in `common.css` style bare elements such as
  `button` and `input`. So an old `button` rule would beat the classes on a new button, whatever their
  specificity.
- **Proposal: put the old CSS in one layer of its own, below Tailwind's utilities.** All 26 files go in
  together, as the first commit of UI-03. Inside one layer the old rules compete with each other exactly
  as before.
- **The check.** The 16 reference screens are compared before and after. Any changed pixel should trace to
  one of the 218 places where a page already uses a Tailwind class, and is accepted or fixed there.
- **Verified: `!important` is the exception.** MDN: "the priority is reversed when the `!important` flag
  is used" `[43]`. An old rule marked `!important` still beats every new class. This is the practical
  reason the count of 1,768 has to fall, and why DOC-02 records it as a ceiling.
- **Dark mode needs no new package.** shadcn/ui's guide uses the `next-themes` package and a `dark`
  class. Tailwind documents the same for a `data-theme` attribute `[42]`, which the app already sets. So
  the new parts read the app's existing switch.
- **Verified: one team's published way.** GitLab moved its utility classes to Tailwind step by step. A
  script compared old and new utilities, the ones that differed were kept in a list, and the list shrank
  as usages moved. Its design document is dated December 2023, and its guide says Tailwind was in use by
  August 2024 `[53]`. A published account of a move like this one, with a component library, was not found.

### 6.6 The screenshot and accessibility checks

- **Verified: Playwright compares screenshots itself.** The first run saves reference images beside the
  test, and they are committed `[44]`. The app already has Playwright, so this needs no new package.
- **Verified: the references belong to one machine type.** Their file names carry the browser and the
  operating system. Playwright's advice: "For consistent screenshots, run tests in the same environment
  where the baseline screenshots were generated" `[44]`.
- **What that means here.** The builders all run on one Windows laptop, so references made there are
  consistent for them. They will not match on a teammate's machine or in the Linux pipeline. Proposal:
  the screenshot check is a builder's check at first. Moving it into the pipeline, in Playwright's
  container image and with stubbed data, is part of UI-16.
- **Verified: moving parts can be covered.** A screenshot can mask named areas, and animations are off by
  default `[44]`. The dashboard's clock and greeting are masked, or the clock is fixed.
- **Verified: the accessibility tool finds part of the problems.** `@axe-core/playwright` runs the axe
  checks inside a Playwright test `[45]`. Its maker says such checks find "on average 57% of WCAG issues
  automatically" `[46]`. The UK government's accessibility team found less in 2017 and 2018, against a
  page of planted barriers: the best tool caught 41%, and axe 29% `[47]` `[48]`. Playwright's own page
  says "many accessibility problems can only be discovered through manual testing" `[45]`.
- **So** the tool is the floor, and UI-16 keeps a keyboard and screen-reader pass by hand.
- **Verified: size has a free measure.** On Next 15, `next build` prints the JavaScript each route loads
  first, gzipped `[51]`. UI-01 records it for five routes.
- **Verified: money has a locale answer.** For both `en-MY` and Malay, the Unicode data gives "RM" as the
  symbol for ringgit, and an accounting style that puts negatives in brackets `[49]` `[50]`. Run locally,
  the two styles give "-RM 1,234,567.89" and "(RM 1,234,567.89)". The space after "RM" is a no-break
  space, so a test must not compare against a typed string.

### 6.7 Motion tooling: CSS first, one library held in reserve

- **Proposal: three steps, in this order.** CSS first. The Motion library only where CSS cannot do the
  job. View transitions later, as an extra.
- **Verified: CSS covers every use agreed for now** (the table in 5.8):
  - Base UI's parts carry state attributes for a starting and an ending style, so a dialog or menu opens
    and closes on CSS transitions. Its guide says "Transitions are recommended over CSS animations",
    because a transition can be cancelled midway `[63]`.
  - `@starting-style`, which lets a new element fade in with no script, is in Chrome 117, Safari 17.5 and
    Firefox 129 and later `[64]`.
  - `tw-animate-css` already comes with shadcn/ui (6.2).
- **What CSS cannot do.** Animate an element React has already removed, such as a row leaving a list.
  Animate rows changing order. Carry one element from a list into its own page.
- **Verified: the Motion library** (the package `motion`, imported as `motion/react`, formerly Framer
  Motion):
  - Version 15.0.3 of 11 December 2026, MIT licence `[55]`.
  - **React 19 is supported, on its own record.** Its peer range is React 18 or 19. Its changelog shows
    React 19 fixes from May 2025, and "Add React 19 test suite to CI" in version 12.29.0 of 22 January
    2026 `[55]`.
  - Four packages in all, from one maker: `motion`, `framer-motion`, `motion-dom` and `motion-utils`.
    None runs a script on install. No known flaw is listed against 15.0.3 `[67]`.
  - **Size, as its maker gives it:** about 5 KB at first with the lazy form (`LazyMotion` with the `m`
    component), 24 KB more for the animation features, and about 33 KB for the full `motion` component
    `[54]`.
  - **Size, as measured:** a public bundling service gives 48 KB gzipped for the lazy form with its
    animation features and exit animations, and 60 KB for the full component with exit animations
    `[56]`. The two sources do not agree. The plan budgets with the larger.
- **Checked against SEC-02's rules** (the planner's reading; SEC-02 is written for the backend):
  - **One lock file with hashes.** npm's lock file gives that. Met.
  - **An audit in the pipeline.** The frontend's pipeline has none today. UI-01 adds it (section 10,
    point 9). Not met until then.
  - **A new release waits some days.** Version 15.0.0 came out on 18 November and three fixes followed in
    December. Two entries of 11 December fix the lazy form this plan would use `[55]`. Not ready today.
- **Proposal: no animation library before UAT.** The table in 5.8 needs none. Motion is the one library
  allowed later, when a screen needs a row to leave or change order smoothly. The likely first use is
  UI-10. Since 22 December UI-10 is built before UAT, so it is built without the library, and a first use
  comes later. Four conditions:
  1. The lazy form only: `m` and `LazyMotion` with `domAnimation`, loaded after first paint, with
     `strict` on so that the full component cannot slip in `[54]`.
  2. A version at least two weeks old, pinned exactly.
  3. The first-load size is measured before and after: 50 KB gzipped or less, and none of it before
     first paint.
  4. Its settings read the tokens of 5.8 and follow the reduced-motion setting.
- **Verified: view transitions.** The browser feature is in Chrome 111, Safari 18 and Firefox 144 and
  later. Firefox was last, in October 2025 `[64]`. React added its `<ViewTransition>` component in
  19.3.0, on 9 September 2026 `[65]`. The app is on React 19.1.
- **Proposal: not before UAT.** It needs a React upgrade first, which is a change of its own. After that
  it is the cheapest way to carry a row into its page: the browser does the work, and an older browser
  shows the page with no animation.

## 7. The packages (all decided, relayed, 17 December)

All are in the frontend repository. Sizes are S (1 day), M (3) and L (5), as rough as the plan's own. Each
is one pull request. UI-03 is two commits, with a check after each.

### 7.1 What each is, its test and its risk

| Package | What it is | Size | Confidence | Cheapest test and pass bar | Main risk |
|---|---|---|---|---|---|
| **UI-01** Baseline and guard rails | A script that records the counts of 3.1 as ceilings; screenshots of 16 reference screens at two widths and both themes; a first accessibility scan; the first-load size of five routes; how many animations still run with reduced motion set | S | High | Run it twice on one machine: the counts match and at least 15 of 16 screens are identical | The screens need a running backend and a demo session, and the references belong to one machine type (6.6). So this is a builder's check, not a pipeline gate, until UI-16 |
| **UI-02** Tokens, type and theme | The scale of 5.4 as Tailwind theme variables, with the motion tokens of 5.8 and five chart colours; the old variables point at it; one shipped typeface; dark mode as the same variables under the app's `data-theme` switch | M | High that it works, medium that nothing shifts | Compute contrast for every text pair in both themes: all at 4.5:1 or more, and chart colours at 3:1 or more against the surface | A third palette beside the two old ones, unless the old names are re-pointed |
| **UI-03** The old CSS into a layer and onto the scale | First commit: all 26 files into one CSS layer (6.5). Second: a script snaps radii, shadows, weights, odd spacing, durations and easing curves to tokens, and sets decorative loops in the app to play once | M | Medium | Each commit on a copy, then compare the 16 screens. First: every changed pixel traces to a Tailwind class. Second: no overflow, radii at 4 values or fewer, written-out shadows at zero, durations at 4 values, no `transition: all` | 222 texts under 12 px grow and may break tight chips. Teammates' open branches conflict; the script is re-run on them, not merged by hand |
| **UI-04** Primitives behind the shared components | shadcn/ui set up on Base UI; `Modal`, `Field`, `Badge`, `Panel` and the confirm boxes rebuilt on it; dialogs and menus open and close on the motion tokens; two small new parts, the approval tick and the working sign (5.8) | M | Medium | Rebuild `Modal` only, in a copy: all 79 unit tests and 10 browser tests pass with no calling file changed | An old rule marked `!important` still beats the new parts (6.5). It is now the fullest package; the two new parts move to UI-06 if it runs over |
| **UI-05** Data table | `DataTable` on TanStack Table 9: sorting, page size, sticky header, selection with a bulk bar, density, keyboard; rows fade in after a filter (5.8) | M | Medium to high | The 37 calling files compile unchanged; 500 rows sort in under 100 ms | Version 9 came out in August 2026. Lists load whole today; paging on the server is a backend change, outside this package `[38]` |
| **UI-06** Shell and page template | Flat sidebar and top bar, one page header with no eyebrow, CSS split between the public site and the app | M | Medium to high | On a 390 by 812 phone the dashboard's first task starts within 600 px | It shares the navigation with every FE package |
| **UI-07** Money and date formats | One format module on the locale's own data, a lint rule against formatting by hand, and the dashboard's counter cut to one 400 ms count on first load (5.8) | S | High | A scan of the 16 screens finds no "MYR" before a figure and no ISO date outside an input | Exports and API values must keep their codes. Tests compare parts, not typed strings (6.6) |
| **UI-17** Chart parts | Recharts 3.8.0, pinned, with shadcn/ui's chart file; one chart frame (title, summary, loading, empty and error states, "Show as table"); line, area, bar and donut parts; the four charts of the insights module rebuilt on them, the forecast among them | M | Medium | In a copy, run `next build` before and after: a chart route grows by 130 KB gzipped or less, and a route with no chart by 1 KB or less. One chart is read by keyboard and by a screen reader, and stands still with reduced motion set | The size is an estimate until this test (5.5). 38 packages come with it |
| **UI-08** Document review | The blocker stated once, one main action, a real error state for a missing file | M | Medium | Two people approve a clean bill and fix a failed check at 1440 by 900 without scrolling | The most complex screen: 1,112 lines in one file |
| **UI-09** Dashboards | No banner, one level of surface; the dashboard, sales and performance charts moved onto UI-17's parts; three consoles | M | Medium | First task visible on the first screen at both widths; no hand-drawn chart left on a dashboard | Three consoles differ in content |
| **UI-10** Lists and records | Documents, records, exceptions, contacts, catalogue, approvals, audit | M | High | Each list sorts and pages on the new table | Hand-built tables in 17 files. If rows should leave smoothly, this is where the Motion library is first asked for (6.7) |
| **UI-11** Bank and money | Reconciliation as a table with a side panel; bank entries, money in and out, collections; the anomaly chart on UI-17's parts | M | Medium | Amounts share one right edge; 22 lines fit in under 1,000 px | Matching actions are dense |
| UI-12 Forms | Sales and purchase documents, upload, assisted entry; errors tied to fields | M | Medium | A screen reader reads each error with its field | One form file is 1,355 lines |
| UI-13 Settings and admin | Settings, users, profile, validation rules, the Super Admin console | M | Medium | Baseline screenshots exist first; then the same checks | Not yet seen on screen |
| UI-14 Reports, ledger and close | Report pack, ledger, close, MyInvois; the business summary's chart on UI-17's parts | M | Medium | Statements print on one page width | Print and export styles |
| UI-15 Public site and sign-in | Landing with its own CSS; sign-in, activate, reset, registration | M | High | The app no longer loads the landing CSS, and the reverse | The landing page is good already; change little |
| UI-16 Accessibility gate and clean-up | Dead CSS removed; ceilings become hard gates, with no loop outside a loading sign and no hand-drawn chart among them; screenshots in the pipeline; a screen-reader pass by hand | M | Medium | No serious finding on the 16 screens; keyboard-only walk of five tasks | Automated tools find only part of the problems (6.6) |

Bold marks the twelve that are built before UAT: ten decided (relayed) on 17 December (section 10), and
UI-10 and UI-11, which Jonathan moved on 22 December. The other five follow UAT. UI-10 is built with CSS
motion only, because no animation library is added before UAT (6.7).

**Decided, 22 December: two rules for the packages from UI-08 on.** The plan's 9.11 has Jonathan's words.

1. **A screen brief first.** The planner writes one for the package when it is next, from the template in
   the planner playbook, with a reference picture. It adds detail to the row above and does not change
   what the package is for. The briefs are kept in `screen_briefs/` beside this page, one file for each
   package, with a wireframe picture. UI-08 and UI-09 have theirs.
2. **A look sign-off before the merge.** The pull request carries before-and-after pictures of the
   package's reference screens. The reviewer checks them against the ten checks of the planner playbook,
   and Jonathan approves the look. The tests in the table above stay as they are.

**UI-07's formats, decided (relayed), 17 December.** Money shows "RM" on screen, and the code "MYR" only
where currencies mix. A negative amount is in brackets in statements, reports and exports, and has a minus
sign on screens. Colour is a cue only, never the only sign. One shared formatter does all of it. It is to
be confirmed with SAIC's accountants at UAT. The planner's reading, for the readiness check: brackets are
for figures a person reads. A CSV file or an API value keeps a plain signed number, as UI-07's risk column
says.

### 7.2 The packages before UAT: files and order

| Package | Touches | Needs |
|---|---|---|
| UI-01 | A new test under `tests/browser/` with its reference images; a new metrics script under `scripts/`; `package.json` and the lock file (one new package); `playwright.config.ts`; the frontend's `ci-cd.yml` (the metrics step and the dependency audit step); `docs/DESIGN_SYSTEM.md` (the ceilings) | DOC-02 |
| UI-02 | A new `src/styles/tokens.css`; the variable blocks of `common.css`, `theme.css` and `finance.css`; `src/app/layout.tsx` (the font); `docs/DESIGN_SYSTEM.md` | UI-01 |
| UI-03 | All 26 CSS files, by script; the script under `scripts/`; the CSS imports of `src/app/layout.tsx` | UI-02 |
| UI-04 | New `components.json`, `src/components/ui/` and `src/lib/utils.ts`; the inside of `src/components/common/ui/index.tsx`; the six files that call the browser's confirm box; a new file beside it for the two motion parts; `package.json` and the lock file | UI-03 |
| UI-05 | The `DataTable` part of `src/components/common/ui/`, with new table files beside it; `package.json` and the lock file | UI-04 |
| UI-06 | `src/components/common/layout/app-shell.tsx`; `src/styles/navigation.css`; new layouts for the route groups under `src/app/`; `PageHeader` | UI-04. Before FE-01 |
| UI-07 | A new `src/lib/format.ts`; the files that format by hand; the counter in `src/components/common/ui/index.tsx`; `eslint.config.mjs` | Nothing. Its formats are decided (7.1 and section 10, point 6) |
| UI-17 | A new `src/components/ui/chart.tsx` (shadcn/ui's file) and new files under `src/components/common/charts/`; the inside of `src/features/common/insights/charts.tsx`; `package.json` and the lock file | UI-04, for the `card` part and the tokens. Before FE-07 |
| UI-08 | `src/features/common/documents/document-review.tsx` and its styles | UI-04. After UI-17, in round 14 |
| UI-09 | The three dashboards and their styles, and the hand-drawn charts they use. This table was written when UI-09 came after UAT, so the readiness check settles the file list | UI-05, UI-06 and UI-17. After UI-08, in round 14 |

- **No two of these run at once,** and none runs beside an FE or FIX package. So no file is shared
  between packages that run in parallel. The backend builders are not affected.
- **UI-03 is large in lines and small in thought.** Its review is the script, the two screenshot
  comparisons and the counts. If a reviewer prefers, the second commit splits into three by property:
  corners and shadows, type, spacing.
- **UI-03 stays in.** The six-package choice of section 8, which left it out, was not taken.
- **FE-07 needs UI-17** (decided, relayed). It builds its forecast screen on the chart parts and adds the
  what-if toggles. The plan's FE-07 now says so. FE-07's own text does not change otherwise.
- **FE-01 follows UI-05 and UI-06,** whose table and navigation it uses. The plan's FE-01 now says so.
- **The frontend's pipeline gets SEC-02's dependency rules** (decided, relayed). UI-01 adds the audit
  step, which fails on a finding. The planner's reading of the rest: the pipeline installs from the lock
  file only, and a new release waits the same days as SEC-02 asks of the backend (6.2, condition 5).
- **The chart parts stay out of the shared component file,** so that pages with no chart do not load the
  chart library (5.5).
- **Two small additions to DOC-02** (decided, relayed). Its design page records the direction of
  section 5 and the rule for new screens below. It also commits the frontend's `.claude/settings.json`
  with deny rules (the plan's 4.11).
- **The rule for every new screen,** from FIX-01 onwards: use only the shared components and the tokens,
  and add no new class with a written-out value. Then each agent screen improves when UI-04 lands.

## 8. Where they go in the rounds

**Decided (relayed), 17 December** (section 10). A fourth builder owns the frontend. It takes every frontend
package from UI-01 on and builds one pull request at a time. Ten UI packages are built before UAT. DOC-02
stays in round 1 with builder 3, as its own session in the frontend repository (the plan's 4.11 and 9.9).

**Decided, 22 December:** UI-10 and UI-11 are also built before UAT, which makes twelve. Jonathan answered
"Yes, before UAT" in the planner session. UI-10 follows FE-02 in round 15, and UI-11 follows FE-06 and
FE-13 in round 16. The coordinator may change the order inside builder 4's column, because no backend
package waits for a frontend one. Neither package has a file list in 7.2, which was written when both
came after UAT, so the readiness check settles the files.

| Round | Frontend package | Note |
|---|---|---|
| 1 | DOC-02 | With builder 3. Builder 4 starts when it is merged |
| 2 | **UI-01** | Before anything changes |
| 3 | FIX-01 | Built on the shared `Modal`; needs no UI package |
| 4 | **UI-02** | |
| 5, 6 | FIX-02, LEGAL-01 | |
| 7 | **UI-03** | The first change every page shows |
| 8 | **UI-04** | |
| 9 | **UI-05** | |
| 10 | **UI-06** | Before FE-01, which shares the navigation |
| 11 | FE-01 | Waits for UI-05 and UI-06, and for AG-12 on the backend |
| 12 | **UI-07** | It waits for nothing, so it can be pulled forward |
| 13 | FE-11 | |
| 14 | **UI-17**, then **UI-08**, then **UI-09** | One builder's work, in this order, before FE-02 |
| 15, 16, 17 | FE-02, then **UI-10**; FE-06, then **UI-11**; FE-07 | FE-07 builds on UI-17. UI-10 and UI-11 moved here on 22 December. The plan's 9.10 has the whole column, with the frontend packages added that day |
| 18 | UAT-01 | |
| After UAT | UI-12 to UI-16 | In rounds 22, 23, 25, 26 and 27, which have no other frontend package |

**What it costs,** from the same rough simulation as the plan's 9.10. Without any UI package the figure is
51 working days before UAT.

| Choice | Days before UAT | Change |
|---|---|---|
| No UI packages, three builders | 51 | |
| Six only (UI-01, 02, 04, 05, 06 and 17), three builders | 57 | +6 |
| Eight (UI-01 to UI-07 and UI-17), three builders | 59 | +8 |
| Nine (those and UI-08), three builders | 61 | +10 |
| Eight, a fourth builder for the UI track only | 53 | +2 |
| Nine, a fourth builder who owns every frontend package | 49 | -2 |
| **Decided: ten (those and UI-09, the dashboards), the same fourth builder** | **51** | **0** |

- **The last row is the decided one.** The ten packages are about 26 builder days. The fourth builder takes
  them with the fixes and the FE screens, so the days before UAT stay at about 51. The other rows are kept
  for the record.
- **It can be about 49.** By the order above, builder 4 waits three or four days for AG-12 before FE-01. If
  it builds UI-07 and UI-17 in that wait, the same simulation gives 49. The plan's rule allows it: a
  builder that is free takes the next package whose needs are merged. Neither figure is a measurement.
- **The terms of the fourth builder** (decided, relayed): one pull request at a time; Opus for the
  foundation and Sonnet for the mechanical migration; it is the first to pause if usage limits are hit.
  The planner's reading of which package is which is in the plan's 9.10.
- **If builder 4 pauses,** the order does not change. The frontend is on the longest chain of waits, so
  UAT-01 moves by about as long as the pause. The three backend builders go on.
- **UI-10 and UI-11 before UAT (22 December)** add about 6 builder days to builder 4's column. By the
  plan's rough sizes that column had about 26 days of open work on that day, and has about 32 with them.
  The simulation was not run again, so no new figure replaces the 51.
- **At UAT,** document review, the dashboards, the lists and the bank screens have their new layouts, and
  the dashboards show the new charts. The lists and the bank screens joined on 22 December.
- **After UAT,** UI-12 to UI-16 take five rounds that have no other frontend package. That assumes the
  frontend builder stays, which the relay did not say. Those rounds were not simulated.

## 9. What to start first, in plain English

1. **Measure before changing anything (UI-01).** Take the photographs and write down the numbers, so every
   later change can be checked against them. One day.
2. **Agree one scale (UI-02).** Colours, sizes, spacing, corners, one typeface, and now the motion and
   chart tokens, written once.
3. **Fence the old CSS off and move it onto the scale by script (UI-03).** This is the first change a
   person sees on every page: the same corners, the same borders, readable text, and no decoration that
   moves for ever. It also lets the new
   parts of UI-04 sit beside the old CSS without being overridden (6.5).

The motion and chart revision did not change this order. UI-02 and UI-03 each gained a few lines of
scope, and the chart parts (UI-17) come later, before FE-07.

Before those, two things cost nothing: do not install Impeccable, and tell every builder the rule for new
screens in section 7.

## 10. The decisions: all accepted (relayed), 17 December

Jonathan accepted every pick of this page. His words, as the coordinator session reported them: "Accept
all, start". The planner did not hear him directly. The plan records the same list in its 4.11.

| # | What was asked | Decided (relayed) |
|---|---|---|
| 1 | The direction of section 5: the quiet ledger, no glass or gradient behind figures, and the motion rules of 5.8 | Accepted |
| 2 | Way B of 6.1, with shadcn/ui behind the shared components under the six conditions of 6.2 | Accepted |
| 3 | Impeccable is not installed | Accepted |
| 4 | The seventeen packages, and the ones before UAT in the rounds of section 8 | Accepted. Ten are built before UAT: UI-01 to UI-09 and UI-17. Since 22 December, UI-10 and UI-11 as well |
| 5 | A fourth builder for the frontend, or three builders | A fourth, frontend-only builder. One pull request at a time. Opus for the foundation and Sonnet for the mechanical migration. It is the first to pause if usage limits are hit |
| 6 | Money and negatives | Money shows "RM" on screen, and "MYR" only where currencies mix. Negatives use brackets in statements, reports and exports, and a minus sign on screens; colour is a cue only. One shared formatter (UI-07). To be confirmed with SAIC's accountants at UAT |
| 7 | The mascot's place, as in 5.6 | Accepted |
| 8 | Interactive charts on shadcn/ui's chart and Recharts 3.8.0, as in 5.5; FE-07 built on UI-17 with no visx spike | Accepted. The plan's FE-07 now needs UI-17 |
| 9 | Whether the frontend's pipeline gets the same dependency rules as SEC-02 gives the backend | Yes. UI-01 adds the audit step (7.2) |
| 10 | Animation with CSS only before UAT, and the Motion library held under the four conditions of 6.7 | Accepted |
| 11 | Whether the dashboards (UI-09) also come before UAT | Yes. It is third in round 14, after UI-17 and UI-08 |

- **Also decided with these** (the plan's 4.11): DOC-02 commits the frontend's `.claude/settings.json` with
  deny rules, and each pull request adds `docs/specs/<package id>.md`.
- **Still to confirm, at UAT:** the brackets, with SAIC's accountants (point 6).
- **Left to a readiness check:** UI-09's file list (7.2), and how a negative is written in a CSV file
  (7.1).

## 11. Limits of this page

- **The decisions were relayed.** The coordinator session reported Jonathan's words. The planner did not
  hear him directly.
- **Most sources were read by a research pass, not by the planner.** Its quotes came through a text
  extractor and may differ by a word. Each quote and title used here was checked against the saved notes.
  Read a second time by the planner: the Impeccable files and issues, and MDN's page on layers.
- **Sizes are estimates.** The chart and Motion figures come from a public bundling service, for a named
  list of imports with React left out `[56]`. They are not from a build of this app. UI-17 measures the
  chart figure, and UI-01 the app's own routes.
- **Motion's two size figures disagree:** its maker's and the measured one (6.7).
- **Versions are as of 17 December 2026** and will move. UI-04 and UI-17 pin what they install.
- **Not measured:** how many packages five of the eight new dependencies bring in. Recharts' 38 were not
  checked one by one for install scripts or known flaws; only Recharts itself was.
- **The motion and chart facts of the revision were read by the planner,** on 17 December, from the
  makers' pages, changelogs and type files and from the npm registry. Recharts' accessibility page was
  read by the earlier research pass.
- **A count in the earlier version was wrong.** It gave two files of hand-drawn charts; there are six
  (5.5). The counts in section 3 were made by script and were not run again.
- **Not checked:** where the 20 looping animations that carry the product's name appear; Next's own
  setting for view transitions; how Recharts' keyboard layer behaves with a real screen reader.
- **The motion values are a starting point.** No one has seen them on this app's screens yet.
- **Not found:** a published account of a move like this one, from hand-written CSS to tokens and a
  component library. GitLab's account covers utility classes only.
- **Three consoles, one seen.** Only the accountant's screens were seen. The local admin's and the Super
  Admin's were read in code. UI-01's screenshots close this.
- **No user was watched.** The ranking in 3.9 is the planner's judgement.
- **The days are rough.** They use the plan's S, M and L, which are not measured.
- **Not merged.** The plan's 9.8, 9.9 and 9.10 are unchanged until Jonathan decides.

## 12. Sources

| # | Title | Publisher | URL |
|---|---|---|---|
| 1 | `frontend-design` skill (SKILL.md) | Anthropic | https://raw.githubusercontent.com/anthropics/skills/main/skills/frontend-design/SKILL.md |
| 2 | Impeccable (repository) | Paul Bakaus | https://github.com/pbakaus/impeccable |
| 3 | Impeccable plugin, `hooks.json` | Paul Bakaus | https://raw.githubusercontent.com/pbakaus/impeccable/main/plugin/hooks/hooks.json |
| 4 | Impeccable launcher script | Paul Bakaus | https://raw.githubusercontent.com/pbakaus/impeccable/main/plugin/skills/impeccable/scripts/impeccable |
| 5 | Issue 1703: live mode Apply runs agents with approvals and sandbox off | Impeccable issue tracker | https://github.com/pbakaus/impeccable/issues/1703 |
| 6 | Issue 1836: context tells the agent to discount its system prompt | Impeccable issue tracker | https://github.com/pbakaus/impeccable/issues/1836 |
| 7 | Issue 2003: telemetry consent recorded without asking | Impeccable issue tracker | https://github.com/pbakaus/impeccable/issues/2003 |
| 8 | Plugin security and trust | Anthropic, Claude Code documentation | https://code.claude.com/docs/en/plugins/security.md |
| 9 | Empty state pattern | Stripe documentation | https://docs.stripe.com/stripe-apps/patterns/empty-state |
| 10 | DataTable component | Stripe documentation | https://docs.stripe.com/stripe-apps/components/datatable.md?app-sdk-version=9 |
| 11 | Designing accessible color systems (15 October 2019) | Stripe | https://stripe.com/blog/accessible-color-systems |
| 12 | How we redesigned the Linear UI (28 March 2024) | Linear | https://linear.app/now/how-we-redesigned-the-linear-ui |
| 13 | A calmer interface for a product in motion (12 March 2026) | Linear | https://linear.app/now/behind-the-latest-design-refresh |
| 14 | Xero design language (13 November 2026) | Xero Blog | https://blog.xero.com/product-updates/xero-design-language/ |
| 15 | Bulk editing in accounting tools | Ramp help centre | https://support.ramp.com/bulk-editing-accounting-tools |
| 16 | Accounting filters and custom views | Ramp help centre | https://support.ramp.com/accounting-filters-and-custom-views |
| 17 | The updated transactions page (29 July 2025) | Mercury | https://mercury.com/blog/updated-transactions-page |
| 18 | Human Interface Guidelines: design principles | Apple | https://developer.apple.com/design/human-interface-guidelines/design-principles.md |
| 19 | Human Interface Guidelines: materials | Apple | https://developer.apple.com/tutorials/data/design/human-interface-guidelines/materials.json |
| 20 | Glassmorphism (7 June 2024) | Nielsen Norman Group | https://www.nngroup.com/articles/glassmorphism/ |
| 21 | Liquid Glass Is Cracked, and Usability Suffers in iOS 26 (10 October 2025) | Nielsen Norman Group | https://www.nngroup.com/articles/liquid-glass/ |
| 22 | Table component | GOV.UK Design System | https://design-system.service.gov.uk/components/table/ |
| 23 | What's New in WCAG 2.2 | W3C | https://www.w3.org/WAI/standards-guidelines/wcag/new-in-22/ |
| 24 | Data table: usage | IBM Carbon Design System | https://carbondesignsystem.com/components/data-table/usage/ |
| 25 | Web Typography: Designing Tables to be Read, Not Looked At (31 October 2017) | A List Apart | https://alistapart.com/article/web-typography-tables/ |
| 26 | Common Pitfalls in Dashboard Design (February 2006) | Stephen Few, Perceptual Edge | https://www.perceptualedge.com/articles/Whitepapers/Common_Pitfalls.pdf |
| 27 | ASI04: Agentic Supply Chain Vulnerabilities | OWASP GenAI Security Project | https://genai.owasp.org/agentic-applications-2026/asi04-agentic-supply-chain-vulnerabilities/ |
| 28 | ToxicSkills (5 February 2026) | Snyk | https://snyk.io/blog/toxicskills-malicious-ai-agent-skills-clawhub/ |
| 29 | Taste Skill, SKILL.md | Leonxlnx | https://raw.githubusercontent.com/Leonxlnx/taste-skill/main/skills/taste-skill/SKILL.md |
| 30 | Skills for Designers and Engineers | Emil Kowalski | https://github.com/emilkowalski/skills |
| 31 | apple-design-skill | dickwu | https://github.com/dickwu/apple-design-skill |
| 32 | Tailwind v4 (shadcn/ui documentation) | shadcn/ui | https://ui.shadcn.com/docs/tailwind-v4 |
| 33 | Changelog, July 2026: Base UI as the Default | shadcn/ui | https://ui.shadcn.com/docs/changelog/2026-07-base-ui-default |
| 34 | The shadcn command-line tool | shadcn/ui | https://ui.shadcn.com/docs/cli |
| 35 | Registry namespaces: security considerations | shadcn/ui | https://ui.shadcn.com/docs/registry/namespace |
| 36 | Registry files for the base-nova style (index, dialog, select, table, field, form, chart, sonner, calendar) | shadcn/ui | https://ui.shadcn.com/r/styles/base-nova/index.json |
| 37 | Data Table guide | shadcn/ui | https://ui.shadcn.com/docs/components/data-table |
| 38 | Virtualization guide (React) | TanStack Table | https://tanstack.com/table/latest/docs/framework/react/guide/virtualization |
| 39 | Chart component | shadcn/ui | https://ui.shadcn.com/docs/components/chart |
| 40 | Package size figures for recharts 3.8.0 and 3.11.3, and for visx | Bundlephobia | https://bundlephobia.com/api/size?package=recharts@3.8.0 |
| 41 | Theme variables | Tailwind CSS documentation | https://tailwindcss.com/docs/theme |
| 42 | Dark mode | Tailwind CSS documentation | https://tailwindcss.com/docs/dark-mode |
| 43 | The @layer CSS at-rule (last modified 20 April 2026) | MDN Web Docs | https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@layer |
| 44 | Visual comparisons | Playwright documentation | https://playwright.dev/docs/test-snapshots |
| 45 | Accessibility testing | Playwright documentation | https://playwright.dev/docs/accessibility-testing |
| 46 | axe-core (README) | Deque Systems | https://github.com/dequelabs/axe-core |
| 47 | What we found when we tested tools on the world's least-accessible webpage (24 February 2017) | UK Government Digital Service, Accessibility blog | https://accessibility.blog.gov.uk/2017/02/24/what-we-found-when-we-tested-tools-on-the-worlds-least-accessible-webpage/ |
| 48 | Accessibility tool audit: results (updated 13 April 2018) | UK Government Digital Service | https://alphagov.github.io/accessibility-tool-audit/ |
| 49 | CLDR data as JSON: currencies and number patterns for en-MY and ms | Unicode Consortium | https://github.com/unicode-org/cldr-json |
| 50 | Intl.NumberFormat() constructor | MDN Web Docs | https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Intl/NumberFormat/NumberFormat |
| 51 | The next command-line tool (version 15) | Next.js documentation | https://nextjs.org/docs/15/app/api-reference/cli/next |
| 52 | Tailwind CSS v4.0 (22 January 2025) | Tailwind CSS blog | https://tailwindcss.com/blog/tailwindcss-v4 |
| 53 | Delegating CSS utility classes generation to Tailwind CSS (created 21 December 2023) | GitLab Handbook | https://handbook.gitlab.com/handbook/engineering/architecture/design-documents/tailwindcss/ |
| 54 | Reduce bundle size | Motion documentation | https://motion.dev/docs/react-reduce-bundle-size |
| 55 | Changelog, versions 12.9.5 to 15.0.3 | Motion, source repository | https://github.com/motiondivision/motion/blob/main/CHANGELOG.md |
| 56 | Bundle sizes for named imports of recharts 3.8.0, recharts 3.11.3 and motion 15.0.3 | bundlejs | https://bundlejs.com/ |
| 57 | Type declarations of recharts 3.8.0 (`cartesian/Bar.d.ts`, `util/types.d.ts`) | Recharts, as published to npm | https://unpkg.com/recharts@3.8.0/types/cartesian/Bar.d.ts |
| 58 | Recharts and accessibility | Recharts wiki | https://github.com/recharts/recharts/wiki/Recharts-and-accessibility |
| 59 | Human Interface Guidelines: motion | Apple | https://developer.apple.com/design/human-interface-guidelines/motion |
| 60 | Executing UX Animations: Duration and Motion Characteristics (9 February 2020) | Nielsen Norman Group | https://www.nngroup.com/articles/animation-duration/ |
| 61 | Understanding SC 2.2.2: Pause, Stop, Hide | W3C | https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html |
| 62 | Understanding SC 2.3.3: Animation from Interactions | W3C | https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions.html |
| 63 | Animation (handbook) | Base UI documentation | https://base-ui.com/react/handbook/animation |
| 64 | Browser compatibility data for `Document.startViewTransition` and `@starting-style` (data version 8.1.14) | MDN Web Docs | https://developer.mozilla.org/en-US/docs/Web/API/Document/startViewTransition |
| 65 | Changelog, 19.3.0 (9 September 2026) | React, source repository | https://github.com/facebook/react/blob/main/CHANGELOG.md |
| 66 | Dependency graphs for recharts 3.8.0, @base-ui/react 1.9.0 and @tanstack/react-table 9.3.1 | Open Source Insights (deps.dev) | https://deps.dev/npm/recharts/3.8.0/dependencies |
| 67 | Queries for recharts 3.8.0, motion 15.0.3, framer-motion 15.0.3 and motion-dom 15.0.3: no entries on 17 December 2026 | OSV vulnerability database | https://osv.dev/list?ecosystem=npm&q=recharts |
| 68 | Lazy loading | Next.js documentation | https://nextjs.org/docs/app/guides/lazy-loading |
| 69 | Emulation | Playwright documentation | https://playwright.dev/docs/emulation |

- **Code.** Frontend `origin/features` at `d2c4c47`, fetched 17 December 2026.
- **Plan.** `reports/agentic_ai_brainstorm.md`, sections 9.8 to 9.10, 12 (ASI04, GOV-01), 13.4 and 13.7.
- **Package versions, licences and dependencies.** The npm registry, read on 17 December 2026.
- **Research notes** with more than is used here, in the shared notes folder:
  `agentic-research-24-design-skills-and-impeccable.md`,
  `agentic-research-25-finance-ui-reference-products.md`, `agentic-research-26-ui-stack-facts.md` and,
  for the revision, `agentic-research-27-motion-and-chart-facts.md`, which lists the exact imports
  behind the sizes of `[56]`.
- **Scripts** that made the counts and the day figures, in the session's scratch folder: `fe_measure.py`,
  `ui_snap.py`, `ui_place.py`, for the revision `ui_place2.py`, and for the decided set-up
  `ui_place3.py`. They can be copied into UI-01 as a start for its metrics script.
