"""FIXES-18C item 7: two test runs in one checkout do not delete each other's temporary files (``tests/conftest.py``)."""
import os

from tests.conftest import KEEP_SECONDS, own_temp_folder


def test_each_run_gets_its_own_folder_and_old_ones_go(tmp_path):
    shared = tmp_path / '.pytest-tmp'
    first = own_temp_folder(str(shared), 11, 1_000_000)
    second = own_temp_folder(str(shared), 22, 1_000_000)
    assert first != second and {os.path.dirname(first), os.path.dirname(second)} == {str(shared)}
    now = 10_000_000
    for name, age in (('running', 60), ('left', KEEP_SECONDS + 60)):
        (shared / name).mkdir()
        os.utime(shared / name, (now - age, now - age))
    own_temp_folder(str(shared), 33, now)
    assert [path.name for path in shared.iterdir()] == ['running']


def test_a_folder_given_on_the_command_line_is_used_as_it_is(tmp_path):
    assert own_temp_folder(str(tmp_path / 'mine'), 11, 0) == str(tmp_path / 'mine')
    assert own_temp_folder(None, 11, 0) is None
