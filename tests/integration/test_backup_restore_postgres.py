"""OPS-03: the backup and the restore drill, run end to end on a local PostgreSQL (docs/specs/OPS-03.md).

A disposable source database next to TEST_DATABASE_URL (loopback only) gets the schema, every migration and a few
synthetic companies. A throwaway gpg key pair is made for the run. Checks:

- the three /api/backups routes are gone (no screen called them; they recorded runs that never happened);
- preflight with no settings is a green notice naming what is missing, and writes configured=false;
- a dump taken now is encrypted, and the drill restores it, matches every table's row count and passes;
- the drill fails on a damaged file (even with a matching checksum), on a changed row count, on a dump newer than
  the server, and refuses a server that is not on this machine;

The two tests that restore are skipped when this pg_restore is newer than the server (the drill refuses that).
- the backup refuses a private key in place of the public one.

Skipped without TEST_DATABASE_URL, bash, gpg or the PostgreSQL client tools.
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import tarfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.routing import APIRoute
from psycopg import sql
from psycopg.rows import dict_row

import main
from database.schema_compatibility import apply_migrations

ROOT = Path(__file__).resolve().parents[2]
BACKUP = ROOT / "scripts/ops/backup_db.sh"
DRILL = ROOT / "scripts/ops/restore_drill.sh"


# ------------------------------------------------------------------------------------------------ tools

def _bash():
    if os.name == "nt":  # Git for Windows, not the WSL launcher in System32
        for candidate in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe"):
            if Path(candidate).exists():
                return candidate
        return None
    return shutil.which("bash")


def _pg_bin():
    if os.getenv("PG_BIN"):
        return os.environ["PG_BIN"]
    found = shutil.which("pg_dump")
    if found:
        return str(Path(found).parent)
    if os.name == "nt":
        folders = sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin"), key=lambda p: int(Path(p).parent.name))
        return folders[-1] if folders else None
    return None


BASH, PG_BIN = _bash(), _pg_bin()


def _run(*args, env=None, check=False):
    result = subprocess.run([BASH, *map(str, args)], check=False, capture_output=True, text=True,
                            env={**os.environ, **(env or {})}, timeout=600)
    if check:
        assert result.returncode == 0, result.stdout + result.stderr
    return result


def _posix(path):
    """A path as Git Bash reads it (C:\\x -> /c/x); unchanged elsewhere."""
    if os.name != "nt":
        return str(path)
    return _run("-c", 'cygpath -u "$1"', "_", str(path), check=True).stdout.strip()


def _require_tools():
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    if not BASH or not PG_BIN:
        pytest.skip("Requires bash and the PostgreSQL client tools")
    if _run("-c", "command -v gpg && command -v tar && command -v sha256sum").returncode:
        pytest.skip("Requires gpg, tar and sha256sum in bash")


# ------------------------------------------------------------------------------------------------ fixtures

@contextmanager
def _database(admin_url, prefix):
    name = prefix + uuid.uuid4().hex[:10]
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        yield urlsplit(admin_url)._replace(path="/" + name).geturl()
    finally:
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def _drill_databases(admin_url):
    with psycopg.connect(admin_url) as db:
        return {r[0] for r in db.execute("SELECT datname FROM pg_database WHERE datname LIKE 'restore_drill_%'")}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    _require_tools()
    admin_url = os.environ["TEST_DATABASE_URL"]
    assert urlsplit(admin_url).hostname in {"127.0.0.1", "localhost", "::1"}
    home = tmp_path_factory.mktemp("gnupg")
    keys = tmp_path_factory.mktemp("keys")
    gpg_env = {"GNUPGHOME": _posix(home)}
    _run("-c", 'gpg --batch --quiet --passphrase "" --pinentry-mode loopback '
               '--quick-generate-key "AccordAI drill test" default default never '
               '&& gpg --armor --export "AccordAI drill test" > "$1" '
               '&& gpg --armor --batch --pinentry-mode loopback --passphrase "" '
               '--export-secret-keys "AccordAI drill test" > "$2"',
         "_", _posix(keys / "public.asc"), _posix(keys / "private.asc"), env=gpg_env, check=True)
    with _database(admin_url, "ops03_src_") as source:
        with psycopg.connect(source, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with psycopg.connect(source, row_factory=dict_row) as db:
            for i in range(2):
                tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
                    VALUES (%s,%s,%s,10) RETURNING id""",
                    (f"OPS03 Synthetic {i}", f"OPS03-{i}", f"ops03.{i}@example.test")).fetchone()["id"]
                for j in range(3):
                    db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                        VALUES (%s,%s,%s,'accountant','active',false)""",
                        (tenant, f"OPS03 user {i}{j}", f"ops03.user{i}{j}@example.test"))
        try:
            yield {"admin": admin_url, "source": source, "gpg": gpg_env, "keys": keys,
                   "public": (keys / "public.asc").read_text(), "private": (keys / "private.asc").read_text()}
        finally:
            _run("-c", "gpgconf --kill gpg-agent", env=gpg_env)


def _backup(world, out, **extra):
    env = {"BACKUP_DATABASE_URL": world["source"], "BACKUP_GPG_PUBLIC_KEY": world["public"], "PG_BIN": PG_BIN,
           **extra}
    return _run(_posix(BACKUP), "dump", _posix(out), env=env)


def _drill(world, file, **extra):
    env = {"RESTORE_ADMIN_URL": world["admin"], "PG_BIN": PG_BIN, "PYTHON": _posix(sys.executable), **world["gpg"],
           **extra}
    return _run(_posix(DRILL), _posix(file), env=env)


@pytest.fixture(scope="module")
def taken_today(world, tmp_path_factory):
    out = tmp_path_factory.mktemp("backups")
    result = _backup(world, out)
    assert result.returncode == 0, result.stdout + result.stderr
    files = sorted(out.glob("accordai-*.tar.gpg"))
    assert len(files) == 1 and (out / (files[0].name + ".sha256")).exists()
    return files[0]


def _result_line(result):
    return next(line for line in result.stdout.splitlines() if line.startswith("drill "))


def _require_restorable(world):
    """Skip a test that restores when this pg_restore (and the pg_dump beside it) is newer than the server: the drill
    refuses that combination at "version", so the restore itself cannot be checked on this machine."""
    client = _run("-c", '"$1/pg_restore" --version', "_", _posix(PG_BIN), check=True).stdout
    client_major = int(re.search(r"\d+", client).group())
    with psycopg.connect(world["admin"]) as db:
        server_major = int(db.execute("SHOW server_version_num").fetchone()[0]) // 10000
    if client_major > server_major:
        pytest.skip(f"pg_restore {client_major} is newer than the PostgreSQL {server_major} server; the drill refuses "
                    "that (result=FAIL at version), so a restore cannot be checked here")


def _rewrite_manifest(world, backup, tmp_path, change):
    """A copy of ``backup`` whose manifest is ``change(text)``, encrypted again to the same public key."""
    plain = tmp_path / "plain.tar"
    _run("-c", 'gpg --batch --quiet -o "$1" --decrypt "$2"', "_", _posix(plain), _posix(backup),
         env=world["gpg"], check=True)
    with tarfile.open(plain) as archive:
        archive.extractall(tmp_path / "x", filter="data")
    manifest = tmp_path / "x/manifest.txt"
    manifest.write_text(change(manifest.read_text()))
    altered = tmp_path / "altered.tar.gpg"
    _run("-c", 'tar -C "$1" -cf - manifest.txt db.dump | gpg --batch --yes --quiet --trust-model always '
               '--recipient-file "$2" -o "$3" --encrypt',
         "_", _posix(tmp_path / "x"), _posix(world["keys"] / "public.asc"), _posix(altered), env=world["gpg"],
         check=True)
    return altered


# ------------------------------------------------------------------------------------------------ the tests

def test_the_backup_routes_are_gone():
    paths = {route.path for route in main.app.routes if isinstance(route, APIRoute)}
    assert not {p for p in paths if p.startswith("/api/backups")}


def test_preflight_without_settings_is_a_green_notice(tmp_path):
    if not BASH:
        pytest.skip("Requires bash")
    output, summary = tmp_path / "output", tmp_path / "summary"
    env = {name: "" for name in ("BACKUP_DATABASE_URL", "BACKUP_GPG_PUBLIC_KEY", "BACKUP_S3_URI")}
    env |= {"GITHUB_ACTIONS": "true", "GITHUB_OUTPUT": _posix(output), "GITHUB_STEP_SUMMARY": _posix(summary),
            "BACKUP_PREFLIGHT_ALSO": "BACKUP_S3_URI"}
    result = _run(_posix(BACKUP), "preflight", env=env)
    assert result.returncode == 0, result.stderr
    assert "::notice title=Backups not configured::" in result.stdout
    assert "Missing: BACKUP_DATABASE_URL BACKUP_GPG_PUBLIC_KEY BACKUP_S3_URI" in result.stdout
    assert output.read_text().strip() == "configured=false" and "Backup skipped" in summary.read_text()

    configured = _run(_posix(BACKUP), "preflight", env={**env, "BACKUP_DATABASE_URL": "postgresql://x@127.0.0.1/x",
                                                        "BACKUP_GPG_PUBLIC_KEY": "key", "BACKUP_S3_URI": "s3://b/p"})
    assert configured.returncode == 0 and output.read_text().strip().splitlines()[-1] == "configured=true"


def test_the_drill_passes_on_a_dump_taken_today(world, taken_today):
    _require_restorable(world)
    data = taken_today.read_bytes()
    assert data[0] & 0x80 and b"ustar" not in data[:1024]  # an OpenPGP packet, not a plain tar
    assert b"OPS03 Synthetic" not in data
    before = _drill_databases(world["admin"])
    result = _drill(world, taken_today)
    assert result.returncode == 0, result.stdout + result.stderr
    line = _result_line(result)
    assert line.endswith("result=PASS") and "migrations_applied=0" in line
    assert "tenants: 2 rows in the backup, 2 restored" in result.stdout
    assert "users: 6 rows in the backup, 6 restored" in result.stdout
    assert _drill_databases(world["admin"]) == before  # the drill database was dropped


def test_the_drill_fails_on_a_damaged_backup_even_with_a_matching_checksum(world, taken_today, tmp_path):
    damaged = tmp_path / "damaged.tar.gpg"
    data = bytearray(taken_today.read_bytes())
    for i in range(len(data) // 2, len(data) // 2 + 16):
        data[i] ^= 0xFF
    damaged.write_bytes(bytes(data))
    _run("-c", 'cd "$1" && sha256sum damaged.tar.gpg > damaged.tar.gpg.sha256', "_", _posix(tmp_path), check=True)
    result = _drill(world, damaged)
    assert result.returncode == 1
    assert _result_line(result).endswith("result=FAIL at decrypt"), result.stdout + result.stderr


def test_the_drill_fails_when_a_row_count_differs(world, taken_today, tmp_path):
    _require_restorable(world)

    def change(text):
        assert "table tenants 2" in text
        return text.replace("table tenants 2", "table tenants 3")

    result = _drill(world, _rewrite_manifest(world, taken_today, tmp_path, change))
    assert result.returncode == 1
    assert _result_line(result).endswith("result=FAIL at counts")
    assert "< table tenants 3" in result.stderr and "> table tenants 2" in result.stderr


def test_the_drill_fails_at_version_when_the_dump_is_newer_than_the_server(world, taken_today, tmp_path):
    """A dump from a newer pg_dump than the server is refused before any database is made; nothing is guessed."""
    def change(text):
        assert "\npg_dump_version " in text
        return re.sub(r"(?m)^pg_dump_version .*$", "pg_dump_version pg_dump (PostgreSQL) 99.0", text)

    before = _drill_databases(world["admin"])
    result = _drill(world, _rewrite_manifest(world, taken_today, tmp_path, change))
    assert result.returncode == 1
    assert _result_line(result).endswith("result=FAIL at version"), result.stdout + result.stderr
    assert "pg_dump is 99" in result.stderr and "at least as new as both" in result.stderr
    assert _drill_databases(world["admin"]) == before


@pytest.mark.parametrize("url", ["postgresql://postgres@db.example.test:5432/postgres",
                                 "postgresql://postgres@127.0.0.1:5432/postgres?host=db.example.test",
                                 "host=127.0.0.1 dbname=postgres"])
def test_the_drill_refuses_a_server_that_is_not_on_this_machine(world, taken_today, url):
    before = _drill_databases(world["admin"])
    result = _drill(world, taken_today, RESTORE_ADMIN_URL=url)
    assert result.returncode == 1
    assert _result_line(result).endswith("result=FAIL at target")
    assert _drill_databases(world["admin"]) == before


def test_the_backup_refuses_a_private_key(world, tmp_path):
    result = _backup(world, tmp_path, BACKUP_GPG_PUBLIC_KEY=world["private"])
    assert result.returncode == 2
    assert "holds a private key" in result.stderr
    assert not list(tmp_path.glob("accordai-*"))
