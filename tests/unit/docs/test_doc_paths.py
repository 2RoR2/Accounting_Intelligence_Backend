"""DOC-01: the instruction file and the architecture page name only paths that exist.

An agent believes what it reads, so a renamed or deleted file must not stay in AGENTS.md or docs/ARCHITECTURE.md.
The check reads three places: inline code (`services/queue/inline.py`), Markdown link targets, and the file
arguments of commands in fenced blocks (`.venv\\Scripts\\python services\\admin\\manage.py migrate`).

A value counts as a repository path when it starts with a top-level name of the repository and has a folder
separator, or when it is a bare file name with a known extension. Skipped on purpose: URLs, API routes
(`/api/...`), placeholders (`<...>`, `*`, `{...}`), environment variables, git refs (`origin/features`) and paths
under `.venv`. A path may carry `:line` or `::test_name`; that part is removed.
"""
import posixpath
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CHECKED = ('AGENTS.md', 'CLAUDE.md', 'docs/ARCHITECTURE.md',
           'docs/SECURITY_ARCHITECTURE.md', 'docs/AI_ARCHITECTURE.md')  # DOC-03's Measure
EXTENSIONS = ('.py', '.md', '.sql', '.txt', '.yml', '.yaml', '.json', '.ini', '.toml', '.ps1')
NOT_PATHS = ('origin/', 'refs/', 'http://', 'https://', '/', '$', '.venv', '%')


def _clean(value):
    value = value.strip().strip('"\'').replace('\\', '/')
    value = value.split('::', 1)[0]
    value = re.sub(r':\d+(-\d+)?(,\d+(-\d+)?)*$', '', value)
    value = value.split('#', 1)[0]
    return value.rstrip('.,;)')


def _looks_like_path(value):
    if not value or any(mark in value for mark in '<>*{}|=') or value.startswith(NOT_PATHS):
        return False
    if '/' in value:
        return value.split('/', 1)[0] in {p.name for p in ROOT.iterdir()}
    return value.endswith(EXTENSIONS) and ' ' not in value


def paths_in(text, folder=''):
    """Every path the text names, as a path from the repository root, in order of first appearance.

    Inline code and commands are read from the repository root; a Markdown link is read from the folder of
    the document that holds it, as a Markdown viewer would.
    """
    candidates = []
    prose = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
    candidates += re.findall(r'`([^`\n]+)`', prose)
    for block in re.findall(r'```[^\n]*\n(.*?)```', text, flags=re.DOTALL):
        for line in block.splitlines():
            line = line.split(' #', 1)[0]
            candidates += re.findall(r'"([^"]+)"', line)
            candidates += re.sub(r'"[^"]*"', ' ', line).split()
    found = [value.rstrip('/') for value in map(_clean, candidates) if _looks_like_path(value)]
    for target in re.findall(r'\]\(([^)\s]+)\)', prose):
        if target.startswith(('http://', 'https://', 'mailto:', '#')):
            continue
        found.append(posixpath.normpath(posixpath.join(folder, _clean(target).rstrip('/'))))
    return list(dict.fromkeys(found))


def missing_paths(text, folder=''):
    return [path for path in paths_in(text, folder) if not (ROOT / path).exists()]


@pytest.mark.parametrize('document', CHECKED)
def test_every_named_path_exists(document):
    text = (ROOT / document).read_text(encoding='utf-8')
    assert missing_paths(text, posixpath.dirname(document)) == []


def test_the_instruction_file_and_the_architecture_page_name_paths_at_all():
    """Guards the checker itself: if the extraction broke, the test above would pass on nothing."""
    assert len(paths_in((ROOT / 'AGENTS.md').read_text(encoding='utf-8'))) >= 10
    assert len(paths_in((ROOT / 'docs/ARCHITECTURE.md').read_text(encoding='utf-8'), 'docs')) >= 10


def test_the_instruction_files_keep_their_shape():
    """CLAUDE.md is the import line for AGENTS.md, and AGENTS.md stays under 200 lines (Claude Code's guidance)."""
    assert (ROOT / 'CLAUDE.md').read_text(encoding='utf-8').splitlines()[0] == '@AGENTS.md'
    assert len((ROOT / 'AGENTS.md').read_text(encoding='utf-8').splitlines()) < 200


def test_a_missing_path_is_reported():
    text = (
        'See `services/queue/inline.py:79` and [the guide](docs/LOCALHOST.md).\n'
        'Gone: `services/queue/redis_only.py` and [old page](docs/OLD_ARCHITECTURE.md).\n'
        '```powershell\n'
        '.venv\\Scripts\\python services\\admin\\manage.py migrate\n'
        '.venv\\Scripts\\python -m pytest tests/unit/docs/test_missing.py::test_x -q\n'
        '```\n'
        'Not paths: `origin/features`, `/api/health`, `docs/specs/<package id>.md`, `QUEUE_BACKEND=inline`.'
    )
    assert sorted(missing_paths(text)) == ['docs/OLD_ARCHITECTURE.md', 'services/queue/redis_only.py',
                                           'tests/unit/docs/test_missing.py']


def test_a_link_is_read_from_its_own_folder():
    text = 'See [the pipeline](CI_CD.md), [a record](adr/0001-inline-postgres-queue.md) and [gone](adr/9999-x.md).'
    assert missing_paths(text, 'docs') == ['docs/adr/9999-x.md']
    assert missing_paths('See [the pipeline](CI_CD.md).') == ['CI_CD.md']


def test_a_quoted_path_with_spaces_is_checked():
    text = '```powershell\npsql -f "database/PostgreSQL Database schema.sql"\npsql -f "database/No Such File.sql"\n```'
    assert missing_paths(text) == ['database/No Such File.sql']
