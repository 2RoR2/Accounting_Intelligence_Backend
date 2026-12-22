# -*- coding: utf-8 -*-
# Reads the written plan and checks the fold of 17 December. It prints findings and writes nothing.
# Usage: py -3 -I check_plan.py <plan.md> <the plan before the edit.md>
import io, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pkgdata

PLAN, BACKUP = sys.argv[1], sys.argv[2]
s = io.open(PLAN, encoding="utf-8").read()
old = io.open(BACKUP, encoding="utf-8").read()
pk = pkgdata.load(PLAN)
ID = r"(?:UI|AG|OPS|FE|LED|ASK|INT|DATA|MAIL|UAT|RAG|BOX|SEC|GOV|DOC|EVAL|OBS|LEGAL|FIX|EVD|EINV|FC|REC|LRN|FIRM|CAP|DIG|SPK|RBAC)-\d+"
bad = []


def note(label, value, ok):
    print(("ok   " if ok else "FAIL ") + label + ": " + str(value))
    if not ok:
        bad.append(label)


# 1. sources
body, src = re.split(r"\n## \d+\. Sources\n", s)
cited = set(int(n) for grp in re.findall(r"`((?:\[\d+\])+)`", body) for n in re.findall(r"\d+", grp))
rows = set(int(n) for n in re.findall(r"^\| (\d+) \|", src, re.M))
note("cited with no source row", sorted(cited - rows), not (cited - rows))
note("source rows never cited", sorted(rows - cited), not (rows - cited))

# 2. statuses, read from the package headings
st = {}
for p, v in pk.items():
    st.setdefault(v["status"], []).append(p)
dec = set(st.get("decided", []))
pri = set(st.get("principle", []))
held = set(st.get("held", []))
note("decided packages", len(dec), len(dec) == 114)  # 98 on 17 December, 16 more on 22 December (9.11)
note("approved in principle", len(pri), len(pri) == 19)
note("held", sorted(held), held == {"CAP-02", "DIG-02", "EINV-04", "SEC-08"})
print("     still proposed, as the headings read:", sorted(st.get("proposed", [])))

# 3. rounds: the grid of 9.9, the grid of 9.10 and the table of 9.10
sec99 = s.split("### 9.9")[1].split("### 9.10")[0]
sec910 = s.split("### 9.10")[1].split("\n## 10.")[0]
grid2 = sec910.split("as a grid.**")[1].split("**How to read it**")[0]
G = {}
for text in (sec99, grid2):
    for line in text.split("\n"):
        m = re.match(r"\| (\d+) \|", line)
        if not m:
            continue
        cells = [c.strip() for c in line.strip()[1:-1].split("|")]
        for slot, cell in enumerate(cells[1:5], 1):
            for pos, p in enumerate(re.findall(ID, cell)):
                G.setdefault(p, (int(m.group(1)), slot, pos))
T, GROUP, WAITS, BUILDER = {}, {}, {}, {}
for line in sec910.split("\n"):
    cells = [c.strip() for c in line.strip()[1:-1].split("|")] if line.startswith("| ") else []
    if len(cells) == 9 and re.fullmatch(ID, cells[1]):
        p = cells[1]
        m = re.match(r"\d+", cells[5])
        T[p] = int(m.group(0)) if m else None
        GROUP[p], BUILDER[p], WAITS[p] = cells[4], cells[6], cells[7]
note("rows in the 9.10 table", len(T), len(T) == 150)  # 134 on 17 December, rows 135 to 150 on 22 December
note("decided or in principle, with no row", sorted((dec | pri) - set(T)), not ((dec | pri) - set(T)))
UIS = {"UI-%02d" % i for i in range(1, 18)}
note("rows for something else are the 17 UI packages", sorted(set(T) - dec - pri), (set(T) - dec - pri) == UIS)
norow = sorted(p for p in T if T[p] is None)
note("rows with no round", norow, norow == ["INT-02", "SPK-02", "SPK-03"])
diff = sorted(p for p in T if T[p] is not None and BUILDER[p] != "Beside" and (p not in G or G[p][0] != T[p]))
note("table round differs from the grids", diff, not diff)
slotdiff = sorted(p for p in T if p in G and BUILDER[p].isdigit() and int(BUILDER[p]) != G[p][1])
note("table builder differs from the grids", slotdiff, not slotdiff)
note("in a grid and not in the table", sorted(set(G) - set(T)), not (set(G) - set(T)))
last_pre = max(T[p] for p in T if GROUP[p] in ("Core", "With the core", "Spike") and T[p])
note("UAT-01 is last before the next group", (T.get("UAT-01"), last_pre), T.get("UAT-01") == last_pre == 18)
grp = {}
for p in T:
    grp.setdefault(GROUP[p], []).append(p)
print("     groups:", {k: len(v) for k, v in sorted(grp.items())})
note("core slice", len(grp.get("Core", [])), len(grp.get("Core", [])) == 56)

# 4. every package starts after what it waits for
late, noround = [], []
for p in T:
    if T[p] is None:
        continue
    for n in re.findall(ID, WAITS[p].split("Second in its slot")[0]):
        if n == p:
            continue
        if T.get(n) is None:
            noround.append((p, n))
        elif T[n] > T[p] or (T[n] == T[p] and not (n in G and p in G and G[n][1] == G[p][1] and G[n][2] < G[p][2])):
            late.append((p, T[p], n, T[n]))
note("starts before something it waits for", late, not late)
note("waits for something with no round", sorted(noround), sorted(noround) == [("BOX-04", "SPK-03"), ("EINV-01", "SPK-02")])
# the "Needs" lines of sections 9 and 15, as the old parser reads them, for the packages agreed before today
agreed_late = []
for p, v in pk.items():
    if v["section"] in ("9", "15") and T.get(p):
        for n in v["needs"]:
            if T.get(n) and T[n] >= T[p] and not (n in G and p in G and T[n] == T[p] and G[n][1] == G[p][1] and G[n][2] < G[p][2]):
                agreed_late.append((p, T[p], n, T[n]))
print("     parsed 'Needs' lines of sections 9 and 15 that the rounds do not meet (parser noise is possible):", agreed_late)

# 5. one schema package and one frontend package in a round
sec98 = s.split("### 9.8")[1].split("### 9.9")[0]
row = [l for l in sec98.split("\n") if l.startswith("| `database/PostgreSQL Database schema.sql`")][0]
schema = re.findall(ID, row.split("|")[2])
sr = [T[p] for p in schema]
note("schema-file order in 9.8 follows the rounds", list(zip(schema, sr)), sr == sorted(sr) and len(set(sr)) == len(sr))
FRONT = {p for p, v in pk.items() if v["frontend"]} | {p for p in T if p.startswith("FE-") or p.startswith("UI-")} | {"DOC-02", "FIX-01", "FIX-02", "LEGAL-01", "CAP-01"}
fr = sorted((T[p], p) for p in FRONT if T.get(p))
note("frontend packages are builder 4, except DOC-02", sorted(p for _, p in fr if BUILDER[p] != "4"), sorted(p for _, p in fr if BUILDER[p] != "4") == ["DOC-02"])
multi = sorted(r for r in {r for r, _ in fr} if sum(1 for q, _ in fr if q == r) > 1)
note("rounds with more than one frontend package", multi, multi == [13, 14, 15, 16, 17, 28])  # [14] before 9.11; 15 since UI-10 moved
note("UI packages before UAT are in rounds 2 to 17", sorted(T[p] for p in T if GROUP[p] == "UI track, before UAT"), all(2 <= T[p] <= 17 for p in T if GROUP[p] == "UI track, before UAT"))
navrow = [l for l in sec98.split("\n") if l.startswith("| Frontend `routes.ts` and navigation |")][0]
nav = re.findall(ID, navrow.split("|")[2])
nr = [T[p] for p in nav]
note("navigation order in 9.8 follows the rounds", nav, nr == sorted(nr))

# 6. no shared file inside a round, among packages of one repository
ROOT_OK = {"main.py", "Dockerfile", "requirements.txt", "requirements.lock", "requirements-dev.txt", "README.md", "AGENTS.md",
           "CLAUDE.md", "render.yaml"}


def files(p):
    out = {f for f in pk.get(p, {"paths": []})["paths"] if "/" in f or f in ROOT_OK}
    if p == "EINV-01":
        out.discard("services/routes/documents/routes.py")
    return out


byround = {}
for p in T:
    if T[p]:
        byround.setdefault(T[p], []).append(p)
clashes = []
for r, ps in sorted(byround.items()):
    for i, a in enumerate(ps):
        for b in ps[i + 1:]:
            if (a in FRONT) == (b in FRONT) and files(a) & files(b):
                clashes.append((r, a, b, sorted(files(a) & files(b))))
note("same file in two packages of one round", clashes, not clashes)
note("more than four builders' slots in a round", [], all(len({G[p][1] for p in ps if p in G}) <= 4 for ps in byround.values()))

# 7. waves in 9.7
waves = s.split("### 9.7")[1].split("### 9.8")[0]
inw = re.findall(ID, "\n".join(l for l in waves.split("\n") if re.match(r"\| \d+ \|", l)))
note("decided or in principle, missing from the waves", sorted((dec | pri) - set(inw)), sorted((dec | pri) - set(inw)) == ["SPK-02", "SPK-03"])
note("named twice in the waves", sorted({d for d in inw if inw.count(d) > 1}), not {d for d in inw if inw.count(d) > 1})
note("in the waves and not decided or in principle", sorted(set(inw) - dec - pri), not (set(inw) - dec - pri))

# 8. the Round columns elsewhere agree with 9.10
wrong = []
lines = s.split("\n")
for i, l in enumerate(lines):
    if l.startswith("|") and l.rstrip().endswith("| Round |") and "Builder" not in l:
        j = i + 2
        while j < len(lines) and lines[j].startswith("|"):
            cells = [c.strip() for c in lines[j].strip()[1:-1].split("|")]
            m = re.match(ID, cells[0])
            if m and cells[-1].isdigit() and T.get(m.group(0)) != int(cells[-1]):
                wrong.append((j + 1, m.group(0), cells[-1], T.get(m.group(0))))
            j += 1
for p, r in re.findall(r"\| (RBAC-\d+|FE-\d+) \| (?:Backend|Frontend) \| [SML] \| [^|]*?round (\d+) \|", s):
    if T.get(p) != int(r):
        wrong.append(("15.9", p, r, T.get(p)))
note("a Round cell that differs from 9.10", wrong, not wrong)
mentions = [(p, int(r)) for p, r in re.findall(r"\b(" + ID + r") (?:is )?in round (\d+)", s)]
note("'X in round N' in the text that differs", sorted({m for m in mentions if T.get(m[0]) != m[1]}), not [m for m in mentions if T.get(m[0]) != m[1]])

# 9. tables keep their shape
def ragged(text):
    out, ls, i = set(), text.split("\n"), 0
    while i < len(ls):
        if ls[i].startswith("|") and i + 1 < len(ls) and re.match(r"\|[-| :]+\|\s*$", ls[i + 1]):
            n = len(re.split(r"(?<!\\)\|", ls[i].strip())) - 2
            j = i + 2
            while j < len(ls) and ls[j].startswith("|"):
                if len(re.split(r"(?<!\\)\|", ls[j].strip())) - 2 != n:
                    out.add(ls[j][:90])
                j += 1
            i = j
        else:
            i += 1
    return out


new_ragged = sorted(ragged(s) - ragged(old))
note("table rows with a wrong number of cells, new since the backup", new_ragged, not new_ragged)

# 10. long lines and stale wording
oldset = set(old.split("\n"))
long = [(i + 1, len(l)) for i, l in enumerate(lines) if len(l) > 118 and not l.startswith("|") and l not in oldset]
note("new long lines outside tables", long, not long)
for w in ["79 packages", "slice of 51", "core slice 51", "51 packages", "asked, not answered", "rows 6 to 8", "(proposed)",
          "proposed in 13.7", "still proposed in", "is proposed (1", "TODO", "TBD", "<<<", "@NAME@"]:
    hits = [i + 1 for i, l in enumerate(lines) if w in l]
    print("     %r on lines %s" % (w, hits[:12]))
for a, b in [("Yes, accept all", 3), ("we will hold teh super admin fro now", 2)]:
    print("     %r appears %d times" % (a, s.count(a)))
print("\nFAILED CHECKS:", bad if bad else "none")
