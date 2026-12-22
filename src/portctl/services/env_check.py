from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from dotenv.parser import parse_stream

from portctl.config import ConfigError, resolve_project_path
from portctl.models import EnvConfig


@dataclass(frozen=True)
class EnvKeyStatus:
    key: str
    status: str


@dataclass(frozen=True)
class EnvCheckResult:
    keys: tuple[EnvKeyStatus, ...]
    duplicate_keys: tuple[str, ...]
    errors: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.errors and not self.duplicate_keys and all(item.status == "OK" for item in self.keys)


def _read_bindings(path: Path) -> tuple[list[tuple[str, bool]], tuple[int, ...]]:
    """Return key/status pairs and malformed line numbers, never dotenv values."""
    bindings: list[tuple[str, bool]] = []
    malformed_lines: list[int] = []
    with path.open(encoding="utf-8") as stream:
        for binding in parse_stream(stream):
            if binding.error:
                malformed_lines.append(binding.original.line)
                continue
            if binding.key is not None:
                bindings.append((binding.key, bool(binding.value and binding.value.strip())))
    return bindings, tuple(malformed_lines)


def redact_environment_values(text: str, env_path: Path) -> str:
    """Redact values from a local dotenv file before displaying external logs."""
    try:
        with env_path.open(encoding="utf-8") as stream:
            secret_values = [
                binding.value
                for binding in parse_stream(stream)
                if binding.value is not None and binding.value.strip()
            ]
    except (OSError, UnicodeError):
        return "[logs masqués : impossible de vérifier les valeurs sensibles]"

    variants = {variant for value in secret_values for variant in (value, json.dumps(value, ensure_ascii=False)[1:-1])}
    for value in sorted(variants, key=len, reverse=True):
        text = text.replace(value, "[REDACTED]")
    return text


def check_environment(root: Path, config: EnvConfig) -> EnvCheckResult:
    root = root.resolve()
    try:
        template_path = resolve_project_path(root, config.template, "env.template")
        env_path = resolve_project_path(root, config.file, "env.file")
    except ConfigError as exc:
        return EnvCheckResult((), (), (str(exc),))

    errors: list[str] = []

    template_keys: list[str] = []
    template_counts: dict[str, int] = {}
    if template_path.is_file():
        try:
            template_bindings, malformed_lines = _read_bindings(template_path)
            template_keys = [key for key, _ in template_bindings]
            for key, _ in template_bindings:
                template_counts[key] = template_counts.get(key, 0) + 1
            errors.extend(
                f"Modèle d'environnement {template_path.name} mal formé (ligne {line})."
                for line in malformed_lines
            )
        except (OSError, UnicodeError):
            errors.append(f"Impossible de lire le modèle {template_path.name}.")
    else:
        errors.append(f"Modèle d'environnement absent : {template_path.name}.")

    env_bindings: list[tuple[str, bool]] = []
    if env_path.is_file():
        try:
            env_bindings, malformed_lines = _read_bindings(env_path)
            errors.extend(
                f"Fichier d'environnement {env_path.name} mal formé (ligne {line})."
                for line in malformed_lines
            )
        except (OSError, UnicodeError):
            errors.append(f"Impossible de lire {env_path.name}.")
    else:
        errors.append(f"Fichier d'environnement absent : {env_path.name}.")

    counts: dict[str, int] = {}
    values: dict[str, bool] = {}
    for key, is_non_empty in env_bindings:
        counts[key] = counts.get(key, 0) + 1
        values[key] = is_non_empty

    duplicates = tuple(
        sorted(
            {key for key, count in template_counts.items() if count > 1}
            | {key for key, count in counts.items() if count > 1}
        )
    )
    required_keys = list(dict.fromkeys([*template_keys, *config.required_keys]))
    statuses: list[EnvKeyStatus] = []
    for key in required_keys:
        if key not in counts:
            status = "MISSING"
        elif not values[key]:
            status = "EMPTY"
        else:
            status = "OK"
        statuses.append(EnvKeyStatus(key=key, status=status))

    return EnvCheckResult(tuple(statuses), duplicates, tuple(errors))
