"""A public address gets production's browser rules and refuses weak settings; a laptop keeps working (OPS-05)."""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import main
from security import public_site

ROOT = Path(__file__).resolve().parents[3]
PUBLIC = {
    "PUBLIC_SITE": "staging.example.org", "PUBLIC_BIND": "0.0.0.0", "APP_ENV": "test", "COOKIE_SECURE": "true",
    "FRONTEND_ORIGINS": "https://app.example.org", "FRONTEND_ORIGIN": "",
    "UPLOAD_RATE_LIMIT": "60",   # conftest.py switches it off for the other tests
    "AUTH_SECRET": "a" * 40, "TOTP_ENCRYPTION_KEY": "b" * 40, "PGPASSWORD": "c" * 20,
}
LAPTOP = {"PUBLIC_SITE": "localhost", "PUBLIC_BIND": "127.0.0.1", "FRONTEND_ORIGINS": "https://localhost:8443"}


@pytest.mark.parametrize("settings, public", [
    ({}, False),   # Render, and a run without the stack
    (LAPTOP, False),
    ({"PUBLIC_SITE": "app.localhost", "PUBLIC_BIND": "::1"}, False),
    ({"PUBLIC_SITE": "staging.example.org"}, True),
    ({"PUBLIC_SITE": "localhost", "PUBLIC_BIND": "0.0.0.0"}, True),   # open to the network without a name
    ({"PUBLIC_SITE": "localhost", "PUBLIC_BIND": "192.168.1.5"}, True),
    ({"PUBLIC_SITE": "http://localhost"}, True),   # not understood, so treated as public and then refused
])
def test_what_counts_as_public(settings, public):
    assert public_site.is_public(settings) is public


def test_good_public_settings_and_a_laptop_have_no_problem():
    assert public_site.setting_problems(PUBLIC) == []
    assert public_site.setting_problems(LAPTOP) == []
    assert public_site.setting_problems({}) == []


@pytest.mark.parametrize("change, named", [
    ({"PUBLIC_SITE": "localhost"}, "ACCORDAI_SITE_ADDRESS"),
    ({"PUBLIC_SITE": "http://staging.example.org"}, "ACCORDAI_SITE_ADDRESS"),   # Caddy would serve without HTTPS
    ({"PUBLIC_SITE": "staging.example.org:80"}, "ACCORDAI_SITE_ADDRESS"),
    ({"PUBLIC_SITE": ":80"}, "ACCORDAI_SITE_ADDRESS"),
    ({"PUBLIC_SITE": "*.example.org"}, "ACCORDAI_SITE_ADDRESS"),
    ({"PUBLIC_SITE": "203.0.113.7"}, "ACCORDAI_SITE_ADDRESS"),
    ({"PUBLIC_SITE": "staging.example.org, http://other.example.org"}, "ACCORDAI_SITE_ADDRESS"),
    ({"APP_ENV": "development"}, "APP_ENV"),
    ({"COOKIE_SECURE": "false"}, "COOKIE_SECURE"),
    ({"FRONTEND_ORIGINS": ""}, "FRONTEND_ORIGINS"),
    ({"FRONTEND_ORIGINS": "http://app.example.org"}, "FRONTEND_ORIGINS"),
    ({"FRONTEND_ORIGINS": "https://app.example.org,https://localhost:3000"}, "FRONTEND_ORIGINS"),
    ({"FRONTEND_ORIGINS": "https://192.168.1.5"}, "FRONTEND_ORIGINS"),
    ({"FRONTEND_ORIGINS": "https://[::1]:3000"}, "FRONTEND_ORIGINS"),
    ({"FRONTEND_ORIGINS": "https://*.example.org"}, "FRONTEND_ORIGINS"),
    ({"FRONTEND_ORIGINS": "https://app.example.org/login"}, "FRONTEND_ORIGINS"),
    ({"FRONTEND_ORIGINS": "https://app.example.org:port"}, "FRONTEND_ORIGINS"),
    ({"FRONTEND_ORIGIN": "http://localhost:3000"}, "FRONTEND_ORIGIN "),
    ({"AUTH_SECRET": "short"}, "AUTH_SECRET"),
    ({"TOTP_ENCRYPTION_KEY": ""}, "TOTP_ENCRYPTION_KEY"),
    ({"PGPASSWORD": "postgres"}, "PGPASSWORD"),
    ({"TOTP_ENCRYPTION_KEY": "a" * 40}, "must all be different"),
])
def test_each_weak_setting_is_named_without_its_value(change, named):
    problems = public_site.setting_problems({**PUBLIC, **change})
    assert len(problems) == 1 and named in problems[0]
    assert not any(value and len(value) > 8 and value in problems[0] for value in change.values()
                   if value not in ("development",))


def _start(monkeypatch, settings):
    for name, value in settings.items():
        monkeypatch.setenv(name, value)

    async def start():
        async with main.lifespan(main.app):
            pass
    asyncio.run(start())


@pytest.mark.parametrize("change, named", [
    ({"FRONTEND_ORIGINS": "http://localhost:3000"}, "FRONTEND_ORIGINS"),
    ({"AI_INJECTION_GUARD": "off"}, "AI_INJECTION_GUARD"),
    ({"UPLOAD_RATE_LIMIT": "0"}, "UPLOAD_RATE_LIMIT"),
])
def test_a_weak_public_start_is_refused(monkeypatch, change, named):
    monkeypatch.delenv("RENDER", raising=False)
    with pytest.raises(RuntimeError, match=f"^Refusing to start on a public address: .*{named}"):
        _start(monkeypatch, {**PUBLIC, **change})


def test_good_public_settings_reach_the_database_check(monkeypatch):
    """The stack's own database connection is not encrypted, and that is not a reason to refuse."""
    monkeypatch.delenv("RENDER", raising=False)

    class Reached(Exception):
        pass

    def reached():
        raise Reached
    monkeypatch.setattr(main, "check_schema_compatibility", reached)
    with pytest.raises(Reached):
        _start(monkeypatch, {**PUBLIC, "DATABASE_URL": "postgresql://accordai@db:5432/accordai"})


SCRIPT = """
import json
import sys
from fastapi.testclient import TestClient
import main
from services.agents import dispatcher
from services.queue import inline

# A real start, without a database and without background work.
main.check_schema_compatibility = main.log_statement_timeout = main.warm_ocr_on_start = lambda: None
dispatcher.start = inline.start_supervisor = lambda *args, **kwargs: None

def look(client):
    found = {}
    for origin in ('http://localhost:3000', 'http://192.168.1.10:3000', 'https://app.example.org'):
        read = client.get('/api/health', headers={'Origin': origin})
        write = client.post('/api/nothing-here', headers={'Origin': origin, 'X-Requested-With': 'AccountingIntelligence'})
        found[origin] = [read.headers.get('access-control-allow-origin'), write.status_code]
    found['hsts'] = client.get('/api/health').headers.get('strict-transport-security')
    found['pages'] = [client.get(path).status_code for path in ('/docs', '/redoc', '/openapi.json')]
    return found

if sys.argv[1] == 'start':
    with TestClient(main.app, base_url='https://testserver') as client:
        found = look(client)
else:
    found = look(TestClient(main.app, base_url='https://testserver'))
print(json.dumps(found))
"""
HSTS = "max-age=31536000; includeSubDomains"
OPEN = {"http://localhost:3000": ["http://localhost:3000", 404],
        "http://192.168.1.10:3000": ["http://192.168.1.10:3000", 403],
        "https://app.example.org": ["https://app.example.org", 404], "hsts": None, "pages": [404, 404, 404]}
STRICT = {"http://localhost:3000": [None, 403], "http://192.168.1.10:3000": [None, 403],
          "https://app.example.org": ["https://app.example.org", 404], "hsts": HSTS, "pages": [404, 404, 404]}


def _process(settings, how="start"):
    """In a new process, because the CORS rules and the API pages are fixed when main is imported."""
    env = {name: value for name, value in os.environ.items() if name not in ("RENDER", "PUBLIC_SITE", "PUBLIC_BIND")}
    env.update({"PYTHON_DOTENV_DISABLED": "1", "DATABASE_URL": "", **settings})
    return subprocess.run([sys.executable, "-c", SCRIPT, how], cwd=ROOT, env=env, capture_output=True, text=True,
                          check=False, timeout=120)


def _browser_rules(settings, how="start"):
    done = _process(settings, how)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_a_public_address_refuses_localhost_and_sends_hsts():
    assert _browser_rules(PUBLIC) == STRICT


def test_a_laptop_run_is_unchanged():
    assert _browser_rules({**PUBLIC, **LAPTOP, "FRONTEND_ORIGINS": PUBLIC["FRONTEND_ORIGINS"]}) == OPEN


NEITHER = {name: value for name, value in PUBLIC.items() if not name.startswith("PUBLIC_")}


@pytest.mark.parametrize("change, expected", [
    ({"APP_ENV": "test"}, OPEN),
    ({"APP_ENV": "development"}, {**OPEN, "pages": [200, 200, 200]}),
    ({"APP_ENV": "production"}, STRICT),
    ({"APP_ENV": "production", "RENDER": "true"}, STRICT),
])
def test_without_the_two_variables_every_environment_is_as_before(change, expected):
    """Render sets neither. Asked without a start, because production also wants a bucket."""
    assert _browser_rules({**NEITHER, **change}, how="import") == expected


def test_a_public_setting_never_loosens_production():
    for laptop_or_public in (LAPTOP, PUBLIC):
        settings = {**laptop_or_public, "APP_ENV": "production", "FRONTEND_ORIGINS": PUBLIC["FRONTEND_ORIGINS"]}
        assert _browser_rules(settings, how="import") == STRICT
        refused = _process({**settings, "S3_BUCKET": ""})
        assert refused.returncode and "Production uploads require object storage" in refused.stderr


def test_a_public_address_never_serves_the_api_pages():
    assert _browser_rules({**PUBLIC, "APP_ENV": "development"}, how="import")["pages"] == [404, 404, 404]


def test_a_refused_start_answers_nothing_and_shows_no_value():
    weak = "weak-secret-value"
    refused = _process({**PUBLIC, "AUTH_SECRET": weak})
    assert refused.returncode and "Refusing to start on a public address: AUTH_SECRET must have" in refused.stderr
    assert weak not in refused.stderr + refused.stdout
