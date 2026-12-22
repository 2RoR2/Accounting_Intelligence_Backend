"""The action registry (plan 5.4): every action and fact an agent may use, found by folder.

An action is a Python function ``run(db, actor, args) -> result`` with strict arguments and no company argument (the
company is the actor's), registered with its effect class and the person roles that may approve it. Actions live in
modules under ``services/agents/actions/`` that define ``ACTIONS``; facts (plan 5.5) live in modules under
``services/agents/facts/`` that define ``FACTS``. A new action or fact is a new file.

The arguments an action is proposed with are stored in the agent log and rebuilt from it when the action runs, so
they must survive the log's masking unchanged: an argument named like personal data (``ledger.mask_arguments``) or
like a company id is refused when the action is registered. Actions take ids and amounts, and read the rest from the
database.
"""
from __future__ import annotations

import importlib
import pkgutil
import re
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType, ModuleType
from typing import Any

from pydantic import BaseModel

from services.agents.ledger import EFFECT_CLASSES, SENSITIVE_KEY_PARTS

ACTION_NAME = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")  # the agent_actions.action CHECK
FACT_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
PERSON_ROLES = frozenset({"local_admin", "accountant"})  # the roles that decide in a company (never super_admin)
COMPANY_FIELDS = frozenset({"tenantid", "tenant", "companyid", "company"})

ACTIONS_PACKAGE = "services.agents.actions"
FACTS_PACKAGE = "services.agents.facts"


class RegistryError(ValueError):
    """An action or fact that cannot be registered: a programming error, caught at start-up and in tests."""


def _flat(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


@dataclass(frozen=True)
class Action:
    """One registered action. ``roles`` is the role rule of the route that does the same thing by hand."""
    name: str
    effect_class: str
    run: Callable[..., Any]  # (db, actor, args), and the stored plan hash with run_checks_plan
    args: type[BaseModel]
    roles: frozenset[str]
    description: str
    subject_type: str | None = None
    subject: Callable[[BaseModel], Any] | None = None
    plan: Callable[[Any, Mapping, BaseModel], tuple[Any, str]] | None = None
    undo: str = ""
    run_checks_plan: bool = False  # run takes the stored plan hash as a fourth argument and compares it as it writes

    def __post_init__(self):
        if not ACTION_NAME.fullmatch(self.name):
            raise RegistryError(f"{self.name!r}: an action name is area.verb in lower case.")
        if self.effect_class not in EFFECT_CLASSES:
            raise RegistryError(f"{self.name}: unknown effect class {self.effect_class!r}.")
        if not callable(self.run):
            raise RegistryError(f"{self.name}: run is not callable.")
        if self.run_checks_plan and self.plan is None:
            raise RegistryError(f"{self.name}: an action with no plan has no plan hash to check.")
        object.__setattr__(self, "roles", frozenset(self.roles))
        if not self.roles or not self.roles <= PERSON_ROLES:
            raise RegistryError(f"{self.name}: roles must be a non-empty subset of {sorted(PERSON_ROLES)}.")
        if not (isinstance(self.args, type) and issubclass(self.args, BaseModel)):
            raise RegistryError(f"{self.name}: args is a pydantic model.")
        if self.args.model_config.get("extra") != "forbid":
            raise RegistryError(f"{self.name}: args must refuse unknown fields (extra='forbid').")
        for field_name, info in self.args.model_fields.items():
            for name in {field_name, info.alias or field_name}:
                flat = _flat(name)
                if flat in COMPANY_FIELDS:
                    raise RegistryError(f"{self.name}: {name!r} names a company; the company is the actor's.")
                if any(part in flat for part in SENSITIVE_KEY_PARTS):
                    raise RegistryError(f"{self.name}: {name!r} would be masked in the log; pass an id instead.")
        if (self.subject_type is None) != (self.subject is None):
            raise RegistryError(f"{self.name}: subject_type and subject go together.")
        if self.plan is not None and not callable(self.plan):
            raise RegistryError(f"{self.name}: plan is not callable.")
        if not self.description.strip():
            raise RegistryError(f"{self.name}: a description is required for the approval screen.")


@dataclass
class Registry:
    actions: dict[str, Action] = field(default_factory=dict)
    facts: dict[str, Callable] = field(default_factory=dict)

    def add_action(self, action: Action) -> Action:
        if not isinstance(action, Action):
            raise RegistryError(f"Not an Action: {action!r}")
        if action.name in self.actions:
            raise RegistryError(f"Action registered twice: {action.name}")
        self.actions[action.name] = action
        return action

    def add_fact(self, name: str, function: Callable) -> Callable:
        if not FACT_NAME.fullmatch(name):
            raise RegistryError(f"{name!r}: a fact name is lower case with underscores.")
        if not callable(function):
            raise RegistryError(f"Fact {name}: not callable.")
        if name in self.facts:
            raise RegistryError(f"Fact registered twice: {name}")
        self.facts[name] = function
        return function

    def action(self, name: str) -> Action | None:
        return self.actions.get(name)

    def add_module(self, module: ModuleType) -> None:
        for action in getattr(module, "ACTIONS", ()) or ():
            self.add_action(action)
        for name, function in (getattr(module, "FACTS", None) or {}).items():
            self.add_fact(name, function)


def _modules(package_name: str) -> Sequence[ModuleType]:
    package = importlib.import_module(package_name)
    names = sorted(info.name for info in pkgutil.iter_modules(package.__path__) if not info.name.startswith("_"))
    return [importlib.import_module(f"{package_name}.{name}") for name in names]  # an import error is raised


def discover(packages: Sequence[str] = (ACTIONS_PACKAGE, FACTS_PACKAGE)) -> Registry:
    """Build a registry from the modules in the given packages. A module that fails to import fails discovery."""
    registry = Registry()
    for package_name in packages:
        for module in _modules(package_name):
            registry.add_module(module)
    return registry


_default: Registry | None = None
_default_lock = threading.Lock()


def default_registry() -> Registry:
    """The registry of the two folders, discovered once per process."""
    global _default
    with _default_lock:
        if _default is None:
            _default = discover()
        return _default


def describe(registry: Registry) -> Mapping[str, Mapping]:
    """What is registered, for a screen or a test: name -> class, roles and description."""
    return MappingProxyType({name: {"effectClass": a.effect_class, "roles": sorted(a.roles),
                                    "description": a.description, "undo": a.undo}
                             for name, a in sorted(registry.actions.items())})
