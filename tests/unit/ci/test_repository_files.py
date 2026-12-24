"""FIXES-18C item 8: files whose bytes are hashed keep Unix line endings on every computer, and every Dockerfile's base
image is watched by Dependabot."""
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def git(*arguments):
    return subprocess.run(['git', *arguments], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def test_manifests_and_annotations_are_checked_out_with_unix_line_endings():
    files = git('ls-files', 'ai/manifests', 'ai/annotations').split()
    assert files
    lines = git('check-attr', 'eol', '--', *files).splitlines()
    assert [line for line in lines if not line.endswith('eol: lf')] == []


def test_dependabot_watches_the_base_image_of_every_dockerfile():
    updates = yaml.safe_load((ROOT / '.github/dependabot.yml').read_text(encoding='utf-8'))['updates']
    docker = [entry for entry in updates if entry['package-ecosystem'] == 'docker']
    watched = {folder.strip('/') for entry in docker for folder in entry['directories']}
    files = [Path(name) for name in git('ls-files', '*Dockerfile*').split()]
    assert {path.parent.as_posix().removeprefix('.') for path in files if path.name.startswith('Dockerfile')} == watched
    assert {entry['target-branch'] for entry in updates} == {'features'}
