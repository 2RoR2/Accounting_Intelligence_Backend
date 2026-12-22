# -*- coding: utf-8 -*-
# Compares the plan's package table (section 9.10) with the spec files merged on origin/features.
# It reads only. Run "git fetch origin" in both repositories first.
# Usage: py -3 -I progress.py <plan.md> <backend repo> <frontend repo> [last round, default 18]
import io, re, subprocess, sys

plan, be, fe = sys.argv[1], sys.argv[2], sys.argv[3]
last = int(sys.argv[4]) if len(sys.argv) > 4 else 18
s = io.open(plan, encoding="utf-8").read()
sec = s.split("\n### 9.10 ")[1].split("\n## 10. ")[0]
rows = []
for ln in sec.split("\n"):
    c = [x.strip() for x in ln.strip().strip("|").split("|")]
    if len(c) == 9 and re.fullmatch(r"[A-Z]+-\d+", c[1]):
        rows.append((c[1], c[3], c[5], c[6]))  # id, size, round, builder


def specs(repo):
    out = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "--name-only", "origin/features", "--", "docs/specs"],
                         capture_output=True, text=True).stdout.split()
    return set(x.split("/")[-1][:-3] for x in out)


done = specs(be) | specs(fe)
ids = set(r[0] for r in rows)
days = {"S": 1, "M": 3, "L": 5}
total = merged = dtotal = dmerged = 0
left = {}
for pid, size, rnd, builder in rows:
    m = re.match(r"\d+", rnd)
    if not m or int(m.group(0)) > last:
        continue
    total += 1
    dtotal += days.get(size, 0)
    if pid in done:
        merged += 1
        dmerged += days.get(size, 0)
    else:
        left.setdefault(int(m.group(0)), []).append("%s (%s, builder %s)" % (pid, size, builder))
print("rows in the table: %d; spec files merged: %d; specs with no row: %s" % (len(rows), len(done), sorted(done - ids)))
print("rounds 1 to %d: %d rows, %d with a merged spec; rough days %d, merged %d" % (last, total, merged, dtotal, dmerged))
for r in sorted(left):
    print("  round %d: %s" % (r, ", ".join(left[r])))
