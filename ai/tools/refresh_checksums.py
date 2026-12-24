"""Rewrites ai/SHA256SUMS.json, the list `verify_bundle` checks before a demo import.

Run after staging a change under ai/:  python ai/tools/refresh_checksums.py
It hashes what git holds, not the working tree, so a Windows checkout with CRLF line ends writes the same list as
a Linux one.
"""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST = 'SHA256SUMS.json'


def checksums(root=ROOT):
    def git(*args, stdin=None):
        return subprocess.run(['git', *args], cwd=root, input=stdin, capture_output=True, check=True).stdout

    staged = [entry.split('\t', 1) for entry in git('ls-files', '-s', '-z', '--', '.').decode().split('\0') if entry]
    files = sorted((path, meta.split()[1]) for meta, path in staged if path != LIST)
    blobs = git('cat-file', '--batch', stdin=''.join(sha + '\n' for _path, sha in files).encode())
    sums, at = {}, 0
    for path, _sha in files:
        end = blobs.index(b'\n', at)
        size = int(blobs[at:end].split()[2])
        sums[path] = hashlib.sha256(blobs[end + 1:end + 1 + size]).hexdigest()
        at = end + 1 + size + 1
    return sums


if __name__ == '__main__':
    (ROOT / LIST).write_text(json.dumps(checksums(), indent=2) + '\n', encoding='utf-8', newline='\n')
