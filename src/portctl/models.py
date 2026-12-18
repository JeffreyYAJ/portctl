from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class EnvConfig:
    file: str = ".env"
    template: str = ".env.example"
    required_keys: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ComposeConfig:
    file: str
    services: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PortConfig:
    name: str
    port: int
    auto_expose: bool = False


@dataclass(frozen=True)
class TunnelConfig:
    provider: str
    default_port: int


@dataclass(frozen=True)
class ProjectConfig:
    project: str
    env: EnvConfig = field(default_factory=EnvConfig)
    compose: ComposeConfig | None = None
    ports: list[PortConfig] = field(default_factory=list)
    tunnel: TunnelConfig | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return the manifest-shaped representation, omitting absent sections."""
        data = asdict(self)
        if self.compose is None:
            data.pop("compose")
        if self.tunnel is None:
            data.pop("tunnel")
        return data
