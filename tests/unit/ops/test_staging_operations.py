"""Settings, logs, the nightly copy and the server scripts of the staging stack (OPS-05). Needs no Docker."""
import importlib.util
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
COMPOSE = yaml.safe_load((ROOT / 'deploy/compose.yaml').read_text(encoding='utf-8'))
SERVICES = COMPOSE['services']
API = SERVICES['api']['environment']
RENDER = {row['key']: row for row in yaml.safe_load((ROOT / 'render.yaml').read_text(encoding='utf-8'))['services'][0]['envVars']}

# Variables of render.yaml that the stack leaves out on purpose. A new variable in render.yaml fails the test below
# until it is passed in deploy/compose.yaml or listed here with a reason.
LEFT_OUT = {
    'read only by the Docling reader, the separate image reader or the Redis worker, none of which is in the image':
        r'DOCLING_|ENABLE_IMAGE_OCR$|IMAGE_OCR_|ENABLE_EXTRACTION_GRAPH$|RAPIDOCR_|OCR_LANGUAGE$|REDIS_URL$|RQ_|WORKER_WARM_MODELS$',
    'the older Qwen and Ollama paths, off on Render too': r'QWEN_|ENABLE_QWEN_|OLLAMA_|DASHSCOPE_',
    'one provider is enough: AI_MODEL, AI_BASE_URL and AI_API_KEY name it':
        r'AI_(GEMINI|QWEN|OPENROUTER|OLLAMA|CUSTOM)_|GEMINI_API_KEY$|GOOGLE_API_KEY$|OPENROUTER_API_KEY$|AI_EXTRA_BODY$',
    'files stay on the server, so there is no bucket': r'S3_(ENDPOINT|TLS|CONNECT|READ)|AWS_',
    'email goes through Brevo': r'SMTP_|EMAIL_FROM$',
    'the database is the db container, named in DATABASE_URL': r'PGHOST|PGSERVICE$',
    'narrow the queue to one company on a laptop; empty on Render': r'QUEUE_(TENANT_ID|OWNER_ID|MIN_UPLOADED_AT|REPLAY_DOCUMENT_IDS)$',
    'no scanner in the stack': r'CLAMAV_SOCKET$',
    'off on Render, and off when unset': r'ENABLE_SHARE_LINKS$|ENABLE_MYINVOIS_PREP$|ENABLE_DEMO_ACCOUNTS$|UAT_TEST_',
    'empty on Render, and the default when unset': r'APP_PUBLIC_URL$|FRONTEND_URL$|DEFAULT_CURRENCY$|DB_POOL_SIZE$',
    'not read by the application': r'JWT_SECRET$|PYTHON_VERSION$',
}
# Another value than Render's, on purpose.
DIFFERENT = {'APP_ENV', 'S3_BUCKET', 'DOCUMENT_STORAGE_PATH', 'AI_EXTRACTION', 'AI_PROVIDERS', 'AI_MODEL', 'AI_BASE_URL',
             'EMAIL_PROVIDER'}


def test_every_render_setting_is_passed_or_left_out_for_a_reason():
    unexplained = [name for name in RENDER if name not in API
                   and not any(re.match(pattern, name) for pattern in LEFT_OUT.values())]
    assert unexplained == []
    for reason, pattern in LEFT_OUT.items():
        matched = [name for name in RENDER if re.match(pattern, name)]
        assert matched, f'nothing left out because: {reason}'
        assert not set(matched) & set(API), reason


def test_fixed_settings_have_the_value_of_render():
    different = {name for name, row in RENDER.items() if name in API and 'value' in row and API[name] != row['value']}
    assert different == DIFFERENT


def test_agents_and_email_intake_are_settings_and_off_by_default():
    assert API['AGENTS'] == '${ACCORDAI_AGENTS:-off}'
    assert API['MAIL_INTAKE'] == '${ACCORDAI_MAIL_INTAKE:-off}'
    assert API['MAIL_INTAKE_ADDRESS'] == '${ACCORDAI_MAIL_INTAKE_ADDRESS:-}'
    assert API['MAIL_INTAKE_PASSWORD'] == '${ACCORDAI_MAIL_INTAKE_PASSWORD:-}'
    assert API['EMAIL_ALLOWLIST'] == '${ACCORDAI_EMAIL_ALLOWLIST:-}'


def test_the_api_is_told_where_the_proxy_listens():
    proxy = SERVICES['proxy']
    assert API['PUBLIC_SITE'] == proxy['environment']['SITE_ADDRESS']
    assert all(port.startswith(API['PUBLIC_BIND'] + ':') for port in proxy['ports'])


@pytest.mark.parametrize('name', SERVICES)
def test_no_container_can_fill_the_disk_with_logs(name):
    assert SERVICES[name]['logging'] == {'driver': 'json-file', 'options': {'max-size': '10m', 'max-file': '3'}}


# --------------------------------------------------------------------------- the nightly copy

def test_the_two_halves_of_the_copy_cannot_do_each_others_work():
    dump, store = SERVICES['backup-dump'], SERVICES['backup-store']
    assert dump['networks'] == ['internal'] and store['networks'] == ['edge']   # internal has no way out
    assert not [name for name in dump['environment'] if name.startswith(('AWS_', 'BACKUP_S3'))]
    assert not [name for name in store['environment'] if name.startswith(('PG', 'DATABASE', 'AUTH', 'TOTP'))]
    assert 'documents:/documents:ro' in dump['volumes']
    assert not [volume for volume in store['volumes'] if volume.startswith('documents')]
    assert 'BACKUP_S3_ALLOW_HTTP' not in store['environment']
    for service in (dump, store):
        assert service['profiles'] == ['backup'] and service['cap_drop'] == ['ALL']


def test_the_dump_tools_have_the_version_of_the_server():
    first = re.search(r'^FROM (\S+)$', (ROOT / 'deploy/backup/Dockerfile').read_text(encoding='utf-8'), re.MULTILINE)
    assert first and first.group(1) == SERVICES['db']['image']


SPEC = importlib.util.spec_from_file_location('staging_store', ROOT / 'deploy/backup/store.py')
store = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(store)
NOW = datetime(2026, 12, 24, tzinfo=UTC)
ENV = {'BACKUP_GPG_KEY_BASE64': 'a2V5', 'BACKUP_S3_URI': 's3://bucket/staging/', 'BACKUP_S3_ENDPOINT': 'https://s3.example.org',
       'AWS_ACCESS_KEY_ID': 'made-up-id', 'AWS_SECRET_ACCESS_KEY': 'made-up-secret'}


class Bucket:
    """Holds what was uploaded; ``cut`` loses the last bytes of every file."""
    def __init__(self, cut=0, old=0):
        self.files, self.cut, self.old = {}, cut, old

    def upload_file(self, path, bucket, key):
        self.files[bucket, key] = Path(path).read_bytes()

    def head_object(self, Bucket, Key):
        return {'ContentLength': len(self.files[Bucket, Key]) - self.cut}

    def get_paginator(self, _name):
        return self

    def paginate(self, Bucket, Prefix):
        assert (Bucket, Prefix) == ('bucket', 'staging/accordai-')
        return [{'Contents': [{'LastModified': NOW - timedelta(days=20)}] * self.old}, {}]


@pytest.fixture
def folder(tmp_path):
    for name in ('accordai-20261224T000000Z.tar.gpg', 'accordai-20261224T000000Z.files.tar.gpg'):
        (tmp_path / name).write_bytes(b'encrypted')
        (tmp_path / (name + '.sha256')).write_bytes(b'sum')
    (tmp_path / 'db.dump').write_bytes(b'not encrypted')
    return tmp_path


def test_only_encrypted_copies_are_uploaded_and_then_removed(folder, capsys):
    bucket = Bucket()
    names = store.store(ENV, bucket, folder, NOW)
    assert len(names) == 4 and {key for _bucket, key in bucket.files} == {'staging/' + name for name in names}
    assert [path.name for path in folder.iterdir()] == ['db.dump']
    assert 'WARNING' not in capsys.readouterr().out


def test_a_copy_that_arrived_incomplete_is_kept_and_reported(folder):
    with pytest.raises(store.BackupError, match='another size'):
        store.store(ENV, Bucket(cut=1), folder, NOW)
    assert len(list(folder.iterdir())) == 5


def test_nothing_to_store_is_an_error_and_old_copies_are_a_warning(tmp_path, folder, capsys):
    store.store(ENV, Bucket(old=2), folder, NOW)
    assert '2 files older than 15 days' in capsys.readouterr().out
    with pytest.raises(store.BackupError, match='nothing to store'):
        store.store(ENV, Bucket(), folder, NOW)


def test_the_copy_is_off_until_every_setting_is_there(capsys):
    assert store.main('preflight', {}) == 3
    printed = capsys.readouterr().out
    used = {name for name in SERVICES['backup-store']['environment'].values() if '_BACKUP_' in name}
    for name in store.missing({}):
        assert name in printed and any(value.startswith('${' + name + ':-') for value in used), name
    assert store.main('preflight', ENV) == 0


@pytest.mark.parametrize('change', [{'BACKUP_S3_ENDPOINT': 'http://s3.example.org'}, {'BACKUP_S3_URI': 'bucket/staging'}])
def test_a_wrong_address_is_refused(change, capsys):
    assert store.main('preflight', {**ENV, **change}) == 1
    assert 'ACCORDAI_BACKUP_S3' in capsys.readouterr().err


def test_a_failed_upload_does_not_print_the_address(monkeypatch, capsys):
    def broken(_env):
        raise ConnectionError('https://s3.example.org made-up-secret')
    monkeypatch.setattr(store, 'store', broken)
    assert store.main('store', ENV) == 1
    assert capsys.readouterr().err == 'BACKUP FAILED: ConnectionError \n'


# --------------------------------------------------------------------------- the server scripts

def test_the_scripts_never_remove_data_or_clean_docker_up():
    for name in ('release.sh', 'backup.sh', 'host-setup.sh'):
        text = (ROOT / 'deploy' / name).read_text(encoding='utf-8')
        assert not re.search(r'prune|--volumes|volume rm|down\b.*-v\b|dropdb', text), name


def test_the_stack_check_runs_without_secrets_and_only_reads():
    text = (ROOT / '.github/workflows/staging-stack.yml').read_text(encoding='utf-8')
    workflow = yaml.safe_load(text)
    assert workflow['permissions'] == {'contents': 'read'} and 'secrets.' not in text
    assert set(workflow[True]) == {'pull_request', 'workflow_dispatch'}   # YAML 1.1 reads the key "on" as true
    assert re.findall(r'uses: (?!\S+@[0-9a-f]{40} )', text) == []
