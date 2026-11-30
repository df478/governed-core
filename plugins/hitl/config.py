"""R9: the `hitl:` block of a pack config."""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Mapping


class HitlConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Route:
    approvers: tuple[str, ...]
    backups: tuple[str, ...]
    sla_s: float
    backup_sla_s: float


@dataclass(frozen=True)
class HitlConfig:
    approvers: tuple[str, ...] = ()
    backups: tuple[str, ...] = ()
    sla_hours: float = 4
    backup_sla_hours: float | None = None
    max_holds: int = 3
    store: str = "memory"
    routes: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: Any) -> "HitlConfig":
        if not isinstance(raw, dict):
            raise HitlConfigError("hitl must be a mapping")
        extra = set(raw) - {f.name for f in fields(cls)}
        if extra:
            raise HitlConfigError(f"unknown key(s): {sorted(extra)}")
        cfg = cls(**{**raw, "approvers": _names(raw, "approvers"), "backups": _names(raw, "backups")})
        _hours(cfg.sla_hours, "sla_hours")
        if cfg.backup_sla_hours is not None:
            _hours(cfg.backup_sla_hours, "backup_sla_hours")
        if not isinstance(cfg.max_holds, int) or cfg.max_holds < 1:
            raise HitlConfigError("'max_holds' must be an integer >= 1")
        if not isinstance(cfg.routes, dict):
            raise HitlConfigError("'routes' must be a mapping")
        if not cfg.approvers and not cfg.routes:
            raise HitlConfigError("'approvers' is empty and there are no routes")
        for name, r in cfg.routes.items():
            if not isinstance(r, dict) or set(r) - {"approvers", "backups", "sla_hours", "backup_sla_hours"}:
                raise HitlConfigError(f"routes.{name}: bad keys")
            if "sla_hours" in r:
                _hours(r["sla_hours"], f"routes.{name}.sla_hours")
            if "backup_sla_hours" in r:
                _hours(r["backup_sla_hours"], f"routes.{name}.backup_sla_hours")
            for k in ("approvers", "backups"):
                if k in r:
                    _names(r, k, f"routes.{name}.")
        return cfg

    def route_for(self, reason: str) -> Route:
        prefix = reason.split(":", 1)[0]
        r = self.routes.get(reason) or self.routes.get(prefix) or {}
        sla = float(r.get("sla_hours", self.sla_hours))
        backup_sla = r.get("backup_sla_hours", self.backup_sla_hours if self.backup_sla_hours is not None else sla)
        return Route(
            approvers=tuple(r.get("approvers", self.approvers)),
            backups=tuple(r.get("backups", self.backups)),
            sla_s=sla * 3600,
            backup_sla_s=float(backup_sla) * 3600,
        )


def _names(raw: Mapping[str, Any], key: str, where: str = "") -> tuple[str, ...]:
    v = raw.get(key, ())
    if not isinstance(v, (list, tuple)) or not all(isinstance(x, str) and x.strip() for x in v):
        raise HitlConfigError(f"'{where}{key}' must be a list of names")
    return tuple(v)


def _hours(v: Any, key: str) -> None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
        raise HitlConfigError(f"'{key}' must be a number > 0")
