"""Policy file support.

A team's boot requirements are not BootLens's defaults: a vehicle image may pin
priorities to the microsecond, a lab image may not care.  The policy file holds
those choices, plus the latency assumptions used by the modelled timeline.

Accepted formats: TOML (Python 3.11+, ``tomllib``) and JSON.
"""

from __future__ import annotations

import fnmatch
import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from .model import SEVERITY_RANK, SEVERITIES

try:  # pragma: no cover - exercised implicitly by the Python version
    import tomllib  # type: ignore
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore


class PolicyError(Exception):
    pass


@dataclass
class Policy:
    fail_on: str = "warning"
    max_cpus: int = 4
    require_explicit_priority: bool = True
    strict_waitfor: bool = False
    budget_seconds: Optional[float] = None
    assume_unverifiable_ready: bool = True
    spawn_cost: float = 0.01
    exec_cost: float = 0.05
    display_cost: float = 0.005
    default_latency: float = 0.05
    latency: Dict[str, float] = field(default_factory=dict)
    ignore_rules: Set[str] = field(default_factory=set)
    ignore_paths: List[str] = field(default_factory=list)
    severity: Dict[str, str] = field(default_factory=dict)
    resources: Dict[str, List[str]] = field(default_factory=dict)

    # -- helpers --------------------------------------------------------------
    def latency_for(self, name: str) -> float:
        base = name.rsplit("/", 1)[-1]
        for pattern, value in self.latency.items():
            if fnmatch.fnmatchcase(base, pattern):
                return value
        return self.default_latency

    def severity_for(self, rule: str, default: str) -> str:
        value = self.severity.get(rule)
        if value in SEVERITIES:
            return value
        return default

    def ignores(self, rule: str, source: str, message: str = "") -> bool:
        if rule in self.ignore_rules:
            return True
        target = source.replace(os.sep, "/")
        return any(fnmatch.fnmatchcase(target, pattern) for pattern in self.ignore_paths)

    def fails(self, findings: List[Any]) -> bool:
        if self.fail_on == "none":
            return False
        threshold = SEVERITY_RANK.get(self.fail_on, 2)
        return any(SEVERITY_RANK.get(item.severity, 0) >= threshold for item in findings)

    # -- loading --------------------------------------------------------------
    @classmethod
    def load(cls, path: Optional[str]) -> "Policy":
        if not path:
            return cls()
        if not os.path.isfile(path):
            raise PolicyError("policy file not found: %s" % path)
        with open(path, "rb") as handle:
            data = handle.read()
        if path.endswith(".json"):
            payload = json.loads(data.decode("utf-8"))
        else:
            if tomllib is None:
                raise PolicyError(
                    "TOML policy files need Python 3.11+; use JSON or upgrade Python")
            payload = tomllib.loads(data.decode("utf-8"))
        return cls.from_dict(payload)

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "Policy":
        policy = cls()
        general = payload.get("general", {}) or {}
        for key in ("fail_on",):
            if key in general:
                value = str(general[key])
                if value not in SEVERITIES:
                    raise PolicyError("fail_on must be one of %s" % (", ".join(SEVERITIES)))
                setattr(policy, key, value)
        for key in ("max_cpus", "require_explicit_priority", "strict_waitfor"):
            if key in general:
                setattr(policy, key, general[key])

        timeline = payload.get("timeline", {}) or {}
        if "budget_seconds" in timeline:
            policy.budget_seconds = float(timeline["budget_seconds"])
        if "assume_unverifiable_ready" in timeline:
            policy.assume_unverifiable_ready = bool(timeline["assume_unverifiable_ready"])
        for key in ("spawn_cost", "exec_cost", "display_cost", "default_latency"):
            if key in timeline:
                setattr(policy, key, float(timeline[key]))

        policy.latency = {str(k): float(v) for k, v in (payload.get("latency") or {}).items()}
        policy.severity = {str(k): str(v) for k, v in (payload.get("severity") or {}).items()}

        ignore = payload.get("ignore", {}) or {}
        policy.ignore_rules = {str(item) for item in (ignore.get("rules") or [])}
        policy.ignore_paths = [str(item) for item in (ignore.get("paths") or [])]

        for item in payload.get("resources") or []:
            command = str(item.get("command", "")).strip()
            paths = [str(path) for path in (item.get("publishes") or [])]
            if command and paths:
                policy.resources[command] = paths

        return policy
