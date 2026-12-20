from pathlib import Path

import pytest
import yaml

from portctl.config import ConfigError, detect_config, load_config, write_detected_manifest


def test_detect_config_reads_only_dotenv_keys_and_compose_services(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text(
        "DATABASE_URL=postgres://example-secret\nexport SECRET_KEY=template-value\n",
        encoding="utf-8",
    )
    (tmp_path / "compose.yaml").write_text(
        "services:\n  api:\n    image: local-api\n  db:\n    image: postgres\n",
        encoding="utf-8",
    )

    config = detect_config(tmp_path)

    assert config.project == tmp_path.name
    assert config.env.required_keys == ["DATABASE_URL", "SECRET_KEY"]
    assert config.compose is not None
    assert config.compose.file == "compose.yaml"
    assert config.compose.services == ["api", "db"]
    assert "example-secret" not in repr(config)
    assert "template-value" not in repr(config)


def test_manifest_load_validates_and_preserves_supported_fields(tmp_path: Path) -> None:
    (tmp_path / "portctl.yaml").write_text(
        "project: sample\nenv:\n  required_keys: [TOKEN]\n"
        "compose:\n  file: compose.yaml\n  services: [api]\n"
        "ports:\n  - name: API\n    port: 8080\n    auto_expose: false\n"
        "tunnel:\n  provider: cloudflared\n  default_port: 8080\n",
        encoding="utf-8",
    )

    config = load_config(tmp_path)

    assert config.project == "sample"
    assert config.env.required_keys == ["TOKEN"]
    assert config.compose is not None and config.compose.services == ["api"]
    assert config.ports[0].port == 8080
    assert config.tunnel is not None and config.tunnel.provider == "cloudflared"


@pytest.mark.parametrize(
    ("section", "field_value"),
    [
        ("env", "file: ../outside.env"),
        ("env", "template: /etc/passwd"),
        ("compose", "file: ../outside-compose.yaml"),
    ],
)
def test_manifest_rejects_paths_outside_project(
    tmp_path: Path, section: str, field_value: str
) -> None:
    if section == "env":
        manifest_text = f"project: sample\nenv:\n  {field_value}\n"
    else:
        manifest_text = f"project: sample\ncompose:\n  {field_value}\n"
    (tmp_path / "portctl.yaml").write_text(manifest_text, encoding="utf-8")

    with pytest.raises(ConfigError, match="dossier du projet"):
        load_config(tmp_path)


def test_detection_rejects_symlink_outside_project(tmp_path: Path) -> None:
    outside_template = tmp_path.parent / f"{tmp_path.name}-outside.env.example"
    outside_template.write_text("TOKEN=must-not-read\n", encoding="utf-8")
    (tmp_path / ".env.example").symlink_to(outside_template)

    try:
        with pytest.raises(ConfigError, match="dossier du projet"):
            detect_config(tmp_path)
    finally:
        outside_template.unlink(missing_ok=True)


@pytest.mark.parametrize(
    ("section", "field", "filename", "outside_suffix"),
    [
        ("env", "file", "external.env", "outside.env"),
        ("compose", "file", "external-compose.yaml", "outside-compose.yaml"),
    ],
)
def test_manifest_rejects_symlink_paths_outside_project(
    tmp_path: Path, section: str, field: str, filename: str, outside_suffix: str
) -> None:
    outside_file = tmp_path.parent / f"{tmp_path.name}-{outside_suffix}"
    outside_file.write_text("TOKEN=must-not-read\n", encoding="utf-8")
    (tmp_path / filename).symlink_to(outside_file)
    (tmp_path / "portctl.yaml").write_text(
        f"project: sample\n{section}:\n  {field}: {filename}\n",
        encoding="utf-8",
    )

    try:
        with pytest.raises(ConfigError, match="dossier du projet"):
            load_config(tmp_path)
    finally:
        outside_file.unlink(missing_ok=True)


def test_invalid_manifest_port_has_actionable_safe_error(tmp_path: Path) -> None:
    (tmp_path / "portctl.yaml").write_text(
        "project: sample\nports:\n  - name: API\n    port: 70000\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="port compris entre 1 et 65535"):
        load_config(tmp_path)


def test_detection_prefers_docker_compose_yml(tmp_path: Path) -> None:
    (tmp_path / "docker-compose.yml").write_text("services: {legacy: {image: test}}\n", encoding="utf-8")
    (tmp_path / "compose.yaml").write_text("services: {modern: {image: test}}\n", encoding="utf-8")

    config = detect_config(tmp_path)

    assert config.compose is not None
    assert config.compose.file == "docker-compose.yml"
    assert config.compose.services == ["legacy"]


def test_detected_manifest_does_not_overwrite_without_force(tmp_path: Path) -> None:
    manifest = tmp_path / "portctl.yaml"
    manifest.write_text("project: keep-me\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="--force"):
        write_detected_manifest(tmp_path)

    assert yaml.safe_load(manifest.read_text(encoding="utf-8")) == {"project": "keep-me"}
