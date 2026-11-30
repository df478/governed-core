"""R6: versioned prompt files with a checked header.

File name: ``<name>.v<N>.md``. The prompt id is the stem, e.g. ``answer.v2``.

    ---
    version: 2
    owner: team-x
    models: [model-a, model-b]
    variables: [question]
    ---
    Body text with {question}.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import yaml

_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_REQUIRED_HEADER = ("version", "owner", "models", "variables")


class PromptError(Exception):
    pass


@dataclass(frozen=True)
class Prompt:
    id: str
    version: str
    owner: str
    models: tuple[str, ...]
    variables: tuple[str, ...]
    body: str

    def render(self, values: Mapping[str, object]) -> str:
        given, allowed = set(values), set(self.variables)
        unknown = given - allowed
        if unknown:
            raise PromptError(f"{self.id}: variable not in header: {sorted(unknown)}")
        missing = allowed - given
        if missing:
            raise PromptError(f"{self.id}: missing variable: {sorted(missing)}")
        # One pass, so a value that contains "{x}" is never expanded again.
        return _PLACEHOLDER.sub(
            lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0),
            self.body,
        )


def parse_prompt(prompt_id: str, text: str) -> Prompt:
    if not text.startswith("---"):
        raise PromptError(f"{prompt_id}: missing header")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise PromptError(f"{prompt_id}: header not closed")
    try:
        header = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError as e:
        raise PromptError(f"{prompt_id}: bad header: {e}") from e
    if not isinstance(header, dict):
        raise PromptError(f"{prompt_id}: header must be a mapping")
    for key in _REQUIRED_HEADER:
        if key not in header:
            raise PromptError(f"{prompt_id}: header needs '{key}'")
    body = parts[2].lstrip("\n")
    variables = tuple(str(v) for v in header["variables"])
    used = set(_PLACEHOLDER.findall(body))
    stray = used - set(variables)
    if stray:
        raise PromptError(f"{prompt_id}: body uses undeclared variable: {sorted(stray)}")
    return Prompt(
        id=prompt_id,
        version=str(header["version"]),
        owner=str(header["owner"]),
        models=tuple(str(m) for m in header["models"]),
        variables=variables,
        body=body,
    )


class PromptCatalog:
    def __init__(self, prompts: Mapping[str, Prompt] | None = None):
        self._prompts: dict[str, Prompt] = dict(prompts or {})

    @classmethod
    def load(cls, directory: Path) -> "PromptCatalog":
        found: dict[str, Prompt] = {}
        if directory.is_dir():
            for f in sorted(directory.glob("*.md")):
                found[f.stem] = parse_prompt(f.stem, f.read_text(encoding="utf-8"))
        return cls(found)

    def __contains__(self, prompt_id: str) -> bool:
        return prompt_id in self._prompts

    def get(self, prompt_id: str) -> Prompt:
        try:
            return self._prompts[prompt_id]
        except KeyError:
            raise PromptError(f"unknown prompt: {prompt_id}") from None

    def render(self, prompt_id: str, values: Mapping[str, object]) -> tuple[str, Prompt]:
        p = self.get(prompt_id)
        return p.render(values), p
