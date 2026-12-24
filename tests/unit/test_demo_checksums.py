"""ai/SHA256SUMS.json lists the demo data the importer reads, and `verify_bundle` refuses any change inside it."""
import json

import pytest

from ai.evaluation.demo_catalog import verify_bundle
from ai.tools.refresh_checksums import ROOT, checksums, committed


def test_the_list_matches_the_tracked_demo_data():
    listed = json.loads((ROOT / 'SHA256SUMS.json').read_text(encoding='utf-8'))
    assert listed == checksums(), 'run: python ai/tools/refresh_checksums.py'


def test_a_changed_missing_or_extra_demo_file_is_refused(tmp_path):
    # Written from git's copy, so line ends are the same on every machine.
    for path, data in {**committed(), 'SHA256SUMS.json': (ROOT / 'SHA256SUMS.json').read_bytes()}.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes(data)
    (tmp_path / 'evaluation').mkdir()
    (tmp_path / 'evaluation' / 'code.py').write_text('outside the demo data')
    assert len(verify_bundle(tmp_path).samples) == 35

    annotation = next((tmp_path / 'annotations').iterdir())
    original = annotation.read_bytes()
    annotation.write_bytes(original + b' ')
    with pytest.raises(ValueError, match='checksum mismatch'):
        verify_bundle(tmp_path)
    annotation.write_bytes(original)

    (tmp_path / 'assets' / 'extra.txt').write_text('x')
    with pytest.raises(ValueError, match='Unexpected or missing'):
        verify_bundle(tmp_path)
    (tmp_path / 'assets' / 'extra.txt').unlink()

    annotation.unlink()
    with pytest.raises((ValueError, FileNotFoundError)):
        verify_bundle(tmp_path)
