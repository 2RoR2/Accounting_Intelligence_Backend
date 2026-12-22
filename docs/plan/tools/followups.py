import subprocess, re, sys
repo = sys.argv[1]; out = sys.argv[2]
names = subprocess.run(["git","-C",repo,"ls-tree","-r","--name-only","origin/features","--","docs/specs"],capture_output=True,text=True,encoding="utf-8").stdout.split()
res = []; total = 0
for n in names:
    txt = subprocess.run(["git","-C",repo,"show","origin/features:"+n],capture_output=True,text=True,encoding="utf-8").stdout
    lines = txt.split("\n"); keep = []; on = False; lvl = 0
    for ln in lines:
        m = re.match(r"^(#+) (.*)", ln)
        if m:
            if re.search(r"follow-up|follow up", m.group(2), re.I):
                on = True; lvl = len(m.group(1)); continue
            elif on and len(m.group(1)) <= lvl:
                on = False
        if on and ln.strip():
            keep.append(ln.rstrip())
    if keep:
        pid = n.split("/")[-1][:-3]
        res.append("## " + pid + "\n" + "\n".join(keep))
        total += sum(1 for k in keep if re.match(r"^\s*(-|\d+\.|\|)", k))
open(out,"w",encoding="utf-8",newline="\n").write("\n\n".join(res)+"\n")
print("specs with follow-ups:", len(res), "of", len(names), "| list items:", total, "| lines:", sum(r.count("\n")+1 for r in res))
