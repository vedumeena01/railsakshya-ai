"""Settings from environment variables (or a local .env file). Every default is safe and offline."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("viewer", "reviewer", "admin")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class ConfigError(ValueError):
    pass


def load_env_file(path: Path) -> None:
    """Read KEY=value lines. Variables already set in the environment win."""
    if not path.exists():
        return
    for line in path.read_text("utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = (x.strip() for x in line.split("=", 1))
            if v := v.strip("\"'"):  # an empty value means "use the default"
                os.environ.setdefault(k, v)


def _tokens(raw: str) -> tuple[dict[str, str], dict[str, str]]:
    """ "reviewer:A. Rao:abc,viewer:xyz" -> {token: role} and {token: name}. The name is optional."""
    roles, people = {}, {}
    for part in filter(None, (p.strip() for p in raw.split(","))):
        role, *name, token = part.split(":") if ":" in part else ("", part)
        if role not in ROLES or len(token) < 16 or len(name) > 1 or (name and not 2 <= len(name[0].strip()) <= 80):
            raise ConfigError("RAILSAKSHYA_TOKENS needs role:name:token, separated by commas; roles are viewer, reviewer, admin; tokens have at least 16 characters")
        roles[token] = role
        if name:
            people[token] = name[0].strip()
    return roles, people


@dataclass(frozen=True)
class Settings:
    # Outside the project on purpose: a synchronised folder (OneDrive, Dropbox) would copy recordings to a cloud.
    data_dir: Path = field(default_factory=lambda: Path.home() / ".railsakshya" / "data")
    rulepack_dir: Path = ROOT / "config" / "rulepacks"
    stations_file: Path = ROOT / "config" / "stations.yaml"
    webapp_dir: Path = ROOT / "webapp"
    host: str = "127.0.0.1"
    port: int = 8010
    asr: str = "local"  # local | bhashini
    max_upload_mb: int = 50
    asr_threads: int = 4
    origins: tuple[str, ...] = ("http://localhost:5173", "http://localhost:4173", "http://127.0.0.1:5173", "http://127.0.0.1:4173")
    tokens: dict[str, str] = field(default_factory=dict)  # token -> role
    people: dict[str, str] = field(default_factory=dict)  # token -> name of the person who holds it
    max_attempts: int = 3

    def __post_init__(self) -> None:
        if self.asr not in ("local", "bhashini"):
            raise ConfigError("RAILSAKSHYA_ASR must be local or bhashini")
        if self.host not in LOOPBACK and not self.tokens:
            raise ConfigError("refusing to listen beyond this computer without RAILSAKSHYA_TOKENS")
        if self.host not in LOOPBACK and any(r != "viewer" and t not in self.people for t, r in self.tokens.items()):
            raise ConfigError("on a shared address every reviewer and admin token needs a name (role:name:token), so that reviews carry the right name")

    @property
    def recordings_dir(self) -> Path:
        return self.data_dir / "recordings"

    @property
    def database(self) -> Path:
        return self.data_dir / "railsakshya.db"

    @classmethod
    def from_env(cls) -> Settings:
        load_env_file(ROOT / ".env")
        e = os.environ.get
        base = cls()
        tokens, people = _tokens(e("RAILSAKSHYA_TOKENS") or "")
        return cls(
            data_dir=Path(e("RAILSAKSHYA_DATA_DIR") or base.data_dir), rulepack_dir=Path(e("RAILSAKSHYA_RULEPACK_DIR") or base.rulepack_dir),
            stations_file=Path(e("RAILSAKSHYA_STATIONS_FILE") or base.stations_file), host=e("RAILSAKSHYA_HOST") or base.host,
            port=int(e("RAILSAKSHYA_PORT") or base.port), asr=(e("RAILSAKSHYA_ASR") or base.asr).lower(), max_upload_mb=int(e("RAILSAKSHYA_MAX_UPLOAD_MB") or base.max_upload_mb),
            asr_threads=int(e("RAILSAKSHYA_ASR_THREADS") or base.asr_threads),
            origins=tuple(filter(None, (e("RAILSAKSHYA_ORIGINS") or "").split(","))) or base.origins, tokens=tokens, people=people,
        )  # fmt: skip
