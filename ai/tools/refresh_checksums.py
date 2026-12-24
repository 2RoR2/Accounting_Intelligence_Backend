"""Rewrites ai/SHA256SUMS.json, the list `verify_bundle` checks before a demo import.

Run after staging a change to the demo data:  python ai/tools/refresh_checksums.py
It hashes what git holds, not the working tree, so a Windows checkout with CRLF line ends writes the same list as
a Linux one.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))

from ai.evaluation.demo_catalog import BUNDLE_DIRS, BUNDLE_FILES


def committed(root=ROOT):
    """The demo data as git holds it: {path under ai/: bytes}."""
    def git(*args, stdin=None):
        return subprocess.run(['git', *args], cwd=root, input=stdin, capture_output=True, check=True).stdout

    listed = git('ls-files', '-s', '-z', '--', *BUNDLE_FILES, *BUNDLE_DIRS).decode()
    files = sorted((path, meta.split()[1]) for meta, path in (e.split('\t', 1) for e in listed.split('\0') if e))
    blobs = git('cat-file', '--batch', stdin=''.join(sha + '\n' for _path, sha in files).encode())
    contents, at = {}, 0
    for path, _sha in files:
        end = blobs.index(b'\n', at)
        size = int(blobs[at:end].split()[2])
        contents[path] = blobs[end + 1:end + 1 + size]
        at = end + 1 + size + 1
    return contents


def checksums(root=ROOT):
    return {path: hashlib.sha256(data).hexdigest() for path, data in committed(root).items()}


if __name__ == '__main__':
    (ROOT / 'SHA256SUMS.json').write_text(json.dumps(checksums(), indent=2) + '\n', encoding='utf-8', newline='\n')
