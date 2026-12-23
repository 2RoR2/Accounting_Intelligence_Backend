"""The staging stack in deploy/ keeps its promises (OPS-01). Reads the files; needs no Docker."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
COMPOSE_TEXT = (ROOT / 'deploy/compose.yaml').read_text(encoding='utf-8')
SERVICES = yaml.safe_load(COMPOSE_TEXT)['services']
OURS = ('migrate', 'api', 'tools', 'smoke')
SECRETS = ('PGPASSWORD', 'AUTH_SECRET', 'TOTP_ENCRYPTION_KEY', 'CLIENT_IP_HEADER_SECRET', 'AI_API_KEY', 'BREVO_API_KEY')


def example_names():
    lines = (ROOT / 'deploy/staging.env.example').read_text(encoding='utf-8').splitlines()
    return dict(line.split('=', 1) for line in lines if line and not line.startswith('#'))


def render_values():
    service, = yaml.safe_load((ROOT / 'render.yaml').read_text(encoding='utf-8'))['services']
    return {row['key']: row for row in service['envVars']}


def test_every_image_is_pinned_by_digest_and_python_matches_the_pipeline():
    for name in ('db', 'proxy'):
        assert re.search(r'@sha256:[0-9a-f]{64}$', SERVICES[name]['image']), name
    base = re.search(r'^FROM python:3\.12-slim@(sha256:[0-9a-f]{64})$', (ROOT / 'Dockerfile').read_text(), re.MULTILINE)
    pipeline = (ROOT / '.github/workflows/ci-cd.yml').read_text(encoding='utf-8')
    assert base and f'PYTHON_SLIM_IMAGE: python@{base.group(1)}\n' in pipeline
    assert SERVICES['db']['image'].split('@')[1] in pipeline


def test_secrets_come_from_prefixed_variables_and_the_needed_ones_are_required():
    environment = SERVICES['api']['environment']
    for name in SECRETS:
        assert re.fullmatch(r'\$\{ACCORDAI_[A-Z_]+:[?-][^}]*\}', environment[name]), name
    for name in ('PGPASSWORD', 'AUTH_SECRET', 'TOTP_ENCRYPTION_KEY'):
        assert ':?' in environment[name], name
    assert SERVICES['db']['environment']['POSTGRES_PASSWORD'] == environment['PGPASSWORD']
    # An unprefixed name would pick up a live value from the shell.
    assert all(name.startswith('ACCORDAI_') for name in re.findall(r'\$\{(\w+)', COMPOSE_TEXT))


def test_the_example_settings_name_every_variable_and_hold_no_secret():
    example = example_names()
    used = set(re.findall(r'\$\{(ACCORDAI_\w+)', COMPOSE_TEXT)) - {'ACCORDAI_IMAGE'}
    assert set(example) == used
    assert [name for name, value in example.items()
            if value and re.search(r'PASSWORD|SECRET|KEY', name)] == []


def test_nothing_leaves_a_new_staging_host():
    environment = SERVICES['api']['environment']
    assert environment['AI_EXTRACTION'].endswith(':-off}') and environment['AI_ASSIST'].endswith(':-off}')
    assert environment['EMAIL_PROVIDER'].endswith(':-}') and environment['S3_BUCKET'] == ''
    networks = yaml.safe_load(COMPOSE_TEXT)['networks']
    assert networks['internal'] == {'internal': True}
    assert SERVICES['tools']['networks'] == SERVICES['db']['networks'] == ['internal']


def test_only_the_proxy_is_published_and_only_on_this_machine_by_default():
    assert [name for name, service in SERVICES.items() if 'ports' in service] == ['proxy']
    assert all(port.startswith('${ACCORDAI_BIND:-127.0.0.1}:') for port in SERVICES['proxy']['ports'])


def test_the_reading_and_memory_settings_are_those_of_render():
    environment, render = SERVICES['api']['environment'], render_values()
    names = [name for name in render if re.match(r'LITE_|OCR_|OMP_|OPENBLAS_|MKL_|MALLOC_|INLINE_WORKERS$|'
                                                r'WEB_CONCURRENCY$|QUEUE_BACKEND$|EXTRACTION_ENGINE$', name)
             and name != 'OCR_LANGUAGE']   # read by the Docling reader only
    assert len(names) >= 13
    assert {name: environment.get(name) for name in names} == {name: render[name]['value'] for name in names}


def test_the_memory_limit_is_a_switch_and_swap_cannot_hide_it():
    api = SERVICES['api']
    assert api['mem_limit'] == api['memswap_limit'] == '${ACCORDAI_API_MEMORY:-0}'
    assert all('mem_limit' in service for service in SERVICES.values())


@pytest.mark.parametrize('name', OURS)
def test_the_app_containers_have_no_extra_rights(name):
    assert SERVICES[name]['cap_drop'] == ['ALL']
    assert SERVICES[name]['security_opt'] == ['no-new-privileges:true']
    assert 'user' not in SERVICES[name] and 'privileged' not in SERVICES[name]


def test_a_settings_file_cannot_enter_the_image():
    ignored = (ROOT / '.dockerignore').read_text(encoding='utf-8').splitlines()
    assert {'deploy', '**/.env', '**/.env.*'} <= set(ignored)


def test_render_declares_ai_assist_without_a_value():
    assert render_values()['AI_ASSIST'] == {'key': 'AI_ASSIST', 'sync': False}


def test_the_uptime_check_is_not_switched_on():
    workflow = yaml.safe_load((ROOT / '.github/workflows/staging-uptime.yml').read_text(encoding='utf-8'))
    assert list(workflow[True]) == ['workflow_dispatch']   # YAML 1.1 reads the key "on" as true


def test_the_seed_script_never_consents_for_the_operator():
    script = (ROOT / 'deploy/seed.ps1').read_text(encoding='utf-8')
    code = script.split('#>', 1)[1]
    assert re.findall(r'.*--allow-remote.*', code) == ["if ($AllowRemote) { $seed += '--allow-remote' }"]
    assert '[string]$Database,' in code
