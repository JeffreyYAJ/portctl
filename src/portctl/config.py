from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from dotenv.parser import parse_stream

from portctl.models import ComposeConfig, EnvConfig, PortConfig, ProjectConfig, TunnelConfig

MANIFEST_NAME = "portctl.yaml"
COMPOSE_CANDIDATES = ("docker-compose.yml", "compose.yaml")


class ConfigError(Exception):
    """A safe, user-facing configuration error."""


def _mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"La section « {label} » doit être un objet YAML.")
    return value


def _string(value: Any, label: str, *, default: str | None = None) -> str:
    if value is None and default is not None:
        return default
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"« {label} » doit être une chaîne non vide.")
    return value


def _string_list(value: Any, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise ConfigError(f"« {label} » doit être une liste de chaînes non vides.")
    return value


def _port_number(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ConfigError(f"« {label} » doit être un port compris entre 1 et 65535.")
    return value


def _keys_from_dotenv(path: Path) -> list[str]:
    """Parse dotenv bindings but retain only key names, never values."""
    try:
        with path.open(encoding="utf-8") as stream:
            return [binding.key for binding in parse_stream(stream) if binding.key]
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f"Impossible de lire le modèle d'environnement {path.name}.") from exc


def _compose_services(path: Path) -> list[str]:
    try:
        with path.open(encoding="utf-8") as stream:
            compose_data = yaml.safe_load(stream)
    except (OSError, UnicodeError, yaml.YAMLError):
        return []

    if not isinstance(compose_data, dict) or not isinstance(compose_data.get("services"), dict):
        return []
    return [name for name in compose_data["services"] if isinstance(name, str)]


def _parse_manifest(data: Any) -> ProjectConfig:
    root = _mapping(data, "racine")
    project = _string(root.get("project"), "project")

    env_data = _mapping(root.get("env", {}), "env")
    required_keys = _string_list(env_data.get("required_keys", []), "env.required_keys")
    env = EnvConfig(
        file=_string(env_data.get("file"), "env.file", default=".env"),
        template=_string(env_data.get("template"), "env.template", default=".env.example"),
        required_keys=required_keys,
    )

    compose: ComposeConfig | None = None
    if "compose" in root and root["compose"] is not None:
        compose_data = _mapping(root["compose"], "compose")
        compose = ComposeConfig(
            file=_string(compose_data.get("file"), "compose.file"),
            services=_string_list(compose_data.get("services", []), "compose.services"),
        )

    ports_data = root.get("ports", [])
    if not isinstance(ports_data, list):
        raise ConfigError("« ports » doit être une liste.")
    ports: list[PortConfig] = []
    for index, item in enumerate(ports_data):
        port_data = _mapping(item, f"ports[{index}]")
        auto_expose = port_data.get("auto_expose", False)
        if not isinstance(auto_expose, bool):
            raise ConfigError(f"« ports[{index}].auto_expose » doit être un booléen.")
        ports.append(
            PortConfig(
                name=_string(port_data.get("name"), f"ports[{index}].name"),
                port=_port_number(port_data.get("port"), f"ports[{index}].port"),
                auto_expose=auto_expose,
            )
        )

    tunnel: TunnelConfig | None = None
    if "tunnel" in root and root["tunnel"] is not None:
        tunnel_data = _mapping(root["tunnel"], "tunnel")
        provider = _string(tunnel_data.get("provider"), "tunnel.provider")
        if provider not in {"cloudflared", "ngrok"}:
            raise ConfigError("« tunnel.provider » doit être cloudflared ou ngrok.")
        tunnel = TunnelConfig(
            provider=provider,
            default_port=_port_number(tunnel_data.get("default_port"), "tunnel.default_port"),
        )

    return ProjectConfig(project=project, env=env, compose=compose, ports=ports, tunnel=tunnel)


def detect_config(root: Path) -> ProjectConfig:
    """Build an in-memory configuration from conventional local project files."""
    root = root.resolve()
    template = root / ".env.example"
    env = EnvConfig(required_keys=_keys_from_dotenv(template) if template.is_file() else [])

    compose_path = next((root / name for name in COMPOSE_CANDIDATES if (root / name).is_file()), None)
    compose = None
    if compose_path is not None:
        compose = ComposeConfig(
            file=compose_path.name,
            services=_compose_services(compose_path),
        )

    return ProjectConfig(project=root.name or "project", env=env, compose=compose)


def load_config(root: Path) -> ProjectConfig:
    """Load portctl.yaml, or fall back to conventional-file detection."""
    root = root.resolve()
    manifest = root / MANIFEST_NAME
    if not manifest.exists():
        return detect_config(root)

    try:
        with manifest.open(encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ConfigError(f"Impossible de lire {MANIFEST_NAME}. Vérifie sa syntaxe YAML.") from exc
    return _parse_manifest(data)


def write_detected_manifest(root: Path, *, force: bool = False) -> Path:
    """Create portctl.yaml from local conventions without overwriting by default."""
    root = root.resolve()
    manifest = root / MANIFEST_NAME
    if manifest.exists() and not force:
        raise ConfigError(f"{MANIFEST_NAME} existe déjà. Utilise --force pour le remplacer.")

    config = detect_config(root)
    try:
        manifest.write_text(
            yaml.safe_dump(config.to_dict(), sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    except OSError as exc:
        raise ConfigError(f"Impossible d'écrire {MANIFEST_NAME} dans ce dossier.") from exc
    return manifest
