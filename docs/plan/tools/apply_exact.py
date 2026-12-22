# -*- coding: utf-8 -*-
# Applies exact-string replacements from a list file. Each OLD must occur exactly once.
# Usage: py -3 -I apply_exact.py <target.md> <repl.txt> [--write]
import io, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
target, repl = sys.argv[1], sys.argv[2]
write = "--write" in sys.argv
s = io.open(target, encoding="utf-8", newline="").read()
crlf = "\r\n" in s
if crlf:
    s = s.replace("\r\n", "\n")
txt = io.open(os.path.join(HERE, repl), encoding="utf-8").read().replace("\r\n", "\n")
blocks = re.findall(r"@@@OLD\n(.*?)\n@@@NEW\n(.*?)\n@@@END", txt, re.S)
bad = 0
for i, (old, new) in enumerate(blocks, 1):
    def inc(m):
        return io.open(os.path.join(HERE, m.group(1)), encoding="utf-8").read().replace("\r\n", "\n").rstrip("\n")
    new = re.sub(r"\{\{FILE:([^}]+)\}\}", inc, new)
    n = s.count(old)
    if n != 1:
        bad += 1
        print("FAIL %d: found %d times: %r" % (i, n, old[:110]))
        continue
    s = s.replace(old, new)
print("blocks:", len(blocks), "bad:", bad)
if write and not bad:
    if crlf:
        s = s.replace("\n", "\r\n")
    io.open(target, "w", encoding="utf-8", newline="").write(s)
    print("written")
