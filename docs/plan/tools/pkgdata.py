# Parse every package defined in the plan: size, needs, touched paths. Usage: py -3 -I pkgdata.py <plan.md> [dump]
import io, re, sys, json

ID = r"(?:AG|OPS|FE|LED|ASK|INT|DATA|MAIL|UAT|RAG|BOX|SEC|GOV|DOC|EVAL|OBS|SAAS|LEGAL|FIX|EVD|EINV|FC|REC|LRN|FIRM|CAP|DIG|SPK|RBAC)-\d+"
PATH = r"`([A-Za-z0-9_./ -]+\.(?:py|md|sql|ts|tsx|sh|yml|yaml|txt|lock|json)|Dockerfile|[A-Za-z0-9_./-]+/)`"


def load(path):
    s = io.open(path, encoding="utf-8").read()
    out = {}
    for m in re.finditer(r"^\*\*(" + ID + r") · (.*?)\*\* \(([^,;)]+)", s, re.M):
        pid, title, size = m.group(1), m.group(2), m.group(3).strip()
        end = re.search(r"\n\*\*" + ID + r" ·|\n#{2,4} ", s[m.end():])
        block = s[m.start(): m.end() + (end.start() if end else 4000)]
        nm = re.search(r"Needs:?\s(.*?)(?:\n- |\n\n|Parallel with|Done when|Measure:)", block, re.S)
        needs = sorted(set(re.findall(ID, nm.group(1))) - {pid}) if nm else []
        tm = re.search(r"Touches:?(.*?)(?:\n- Needs|Needs:? |\n- Done|Done when|Measure:)", block, re.S)
        paths = sorted(set(re.findall(PATH, tm.group(1)))) if tm else []
        sect = s.rfind("\n## ", 0, m.start())
        section = re.match(r"\n## (\d+)\.", s[sect:sect + 8]).group(1)
        head = " ".join(block.split("\n")[:2])
        proposed = bool(re.search(r"[Pp]roposed", head))
        head3 = " ".join(block.split("\n")[:3])
        if re.search(r"\*\*in principle,", head3):
            status = "principle"
        elif re.search(r"\*\*held,", head3):
            status = "held"
        elif re.search(r"\*\*proposed\*\*", head3) or (proposed and section == "12"):
            status = "proposed"
        else:
            status = "decided"
        out[pid] = {"title": title, "size": size, "needs": needs, "paths": paths, "section": section, "proposed": proposed,
                    "status": status, "frontend": "frontend repository" in head3}
    return out


if __name__ == "__main__":
    d = load(sys.argv[1])
    if len(sys.argv) > 2:
        for pid, v in d.items():
            if v["section"] in ("9", "15"):
                print("%-8s %-4s needs=%s paths=%d  %s" % (pid, v["size"], ",".join(v["needs"]) or "-", len(v["paths"]), v["title"][:44]))
    print("packages:", len(d), " in section 9:", sum(1 for v in d.values() if v["section"] == "9"))
