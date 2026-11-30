"""R3: who may read which chunk. Deny by default."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from plugins.rag.types import Chunk


@dataclass(frozen=True)
class AccessPolicy:
    levels: Mapping[str, int]  # role -> highest access number it may read
    access_levels: Mapping[str, int]  # level name -> number

    def readable(self, chunk: Chunk, role: str) -> bool:
        if role not in self.levels or chunk.access_level not in self.access_levels:
            return False
        return role in chunk.allowed_roles and self.access_levels[chunk.access_level] <= self.levels[role]


@dataclass(frozen=True)
class AccessFilter:
    """Handed to the store. The store must apply it before it scores anything."""

    role: str
    policy: AccessPolicy

    def allows(self, chunk: Chunk) -> bool:
        return self.policy.readable(chunk, self.role)
