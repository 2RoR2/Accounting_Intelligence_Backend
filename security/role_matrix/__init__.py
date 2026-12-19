"""The role matrix: which role may call which route (RBAC-01, docs/specs/RBAC-01.md).

One TOML file in this folder for each route module, named after the module without ``services.routes.``:
``documents.routes.toml`` holds the rows of ``services/routes/documents/routes.py``. A pull request that adds or
changes a route edits the file of that route's module in the same pull request; one file for each module keeps two
parallel packages off the same file. ``tests/integration/test_role_matrix_postgres.py`` calls every route as each
role and as nobody, and fails when the answer and the file disagree, or when a route has no row.

A row, keyed by ``"<METHOD> <path>"`` exactly as the route is registered::

    "GET /api/documents" = { roles = ["accountant", "local_admin"], super_admin = "session" }

- ``roles``: who gets past the route's role check. ``nobody`` (no sign-in), ``accountant``, ``local_admin``.
- ``super_admin``: ``no`` (refused, with or without a support session); ``session`` (only inside a support session);
  ``platform`` (only outside a support session: platform administration); ``always`` (both).
- ``note``: optional text, such as ``stored, not enforced`` on the two routes of the stored permissions.

Agents are not a column: an agent cannot sign in (AG-03), and what it may do is decided by ``decide`` (AG-05).
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
MODULE_PREFIX = "services.routes."
ROLES = ("nobody", "accountant", "local_admin")
SUPER_ADMIN = ("no", "session", "platform", "always")
STORED_NOT_ENFORCED = "stored, not enforced"
METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
KEY = re.compile(r"^(?P<method>[A-Z]+) (?P<path>/\S*)$")
FIELDS = frozenset({"roles", "super_admin", "note"})


class MatrixError(ValueError):
    """A matrix file that does not follow the format above."""


@dataclass(frozen=True)
class Row:
    method: str
    path: str
    roles: frozenset[str]
    super_admin: str
    note: str | None
    module: str

    @property
    def route(self) -> tuple[str, str]:
        return self.method, self.path


def file_name(module: str) -> str:
    """The matrix file of a route module: its dotted name without the ``services.routes.`` prefix."""
    return f"{module.removeprefix(MODULE_PREFIX)}.toml"


def module_name(file: Path) -> str:
    stem = file.name.removesuffix(".toml")
    return stem if stem == "main" else MODULE_PREFIX + stem


def _row(file: Path, key: str, value: object) -> Row:
    where = f"{file.name}: {key!r}"
    match = KEY.match(key)
    if not match or match["method"] not in METHODS:
        raise MatrixError(f"{where}: the key must be '<METHOD> <path>'")
    if not isinstance(value, dict) or not set(value) <= FIELDS or not {"roles", "super_admin"} <= set(value):
        raise MatrixError(f"{where}: a row has roles and super_admin, and may have note")
    roles = value["roles"]
    if not isinstance(roles, list) or not set(roles) <= set(ROLES) or len(set(roles)) != len(roles):
        raise MatrixError(f"{where}: roles is a list drawn from {', '.join(ROLES)}")
    if value["super_admin"] not in SUPER_ADMIN:
        raise MatrixError(f"{where}: super_admin is one of {', '.join(SUPER_ADMIN)}")
    note = value.get("note")
    if note is not None and (not isinstance(note, str) or not note.strip()):
        raise MatrixError(f"{where}: note is a non-empty text")
    return Row(match["method"], match["path"], frozenset(roles), value["super_admin"], note, module_name(file))


def load(folder: Path = FOLDER) -> dict[tuple[str, str], Row]:
    """Every row of every file in the folder, by (method, path). Raises MatrixError for a broken file, or for a route
    that has a row in two files."""
    rows: dict[tuple[str, str], Row] = {}
    for file in sorted(folder.glob("*.toml")):
        try:
            data = tomllib.loads(file.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as error:
            raise MatrixError(f"{file.name}: {error}") from error
        for key, value in data.items():
            row = _row(file, key, value)
            if row.route in rows:
                raise MatrixError(f"{file.name}: {key!r} already has a row in {file_name(rows[row.route].module)}")
            rows[row.route] = row
    return rows


def super_admin_value(outside_session: bool, inside_session: bool) -> str:
    """The super_admin column for a Super Admin's two answers: without and with a support session."""
    return {(False, False): "no", (False, True): "session", (True, False): "platform",
            (True, True): "always"}[(outside_session, inside_session)]
