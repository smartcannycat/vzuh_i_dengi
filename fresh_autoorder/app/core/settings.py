"""Runtime service settings loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_DEFAULT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ServiceSettings:
    """Immutable configuration for fresh-autoorder-service."""

    config_dir: Path
    data_dir: Path
    artifacts_dir: Path
    branch_config_name: str
    postgres_host: str
    postgres_port: int
    postgres_db: str
    postgres_user: str
    postgres_password: str

    @classmethod
    def from_env(cls) -> ServiceSettings:
        """Build settings from environment variables with local defaults."""
        return cls(
            config_dir=Path(
                os.environ.get("ML_CONFIG_DIR", str(_DEFAULT_ROOT / "configs"))
            ),
            data_dir=Path(
                os.environ.get("ML_DATA_DIR", str(_DEFAULT_ROOT.parent / "data"))
            ),
            artifacts_dir=Path(
                os.environ.get("ML_ARTIFACTS_DIR", str(_DEFAULT_ROOT / "artifacts"))
            ),
            branch_config_name=os.environ.get(
                "ML_BRANCH_CONFIG", "branch_tukhachevskogo.yaml"
            ),
            postgres_host=os.environ.get("ML_POSTGRES_HOST", "ml-db"),
            postgres_port=int(os.environ.get("ML_POSTGRES_PORT", "5432")),
            postgres_db=os.environ.get("ML_POSTGRES_DB", "fresh_autoorder"),
            postgres_user=os.environ.get("ML_POSTGRES_USER", "fresh_autoorder"),
            postgres_password=os.environ.get("ML_POSTGRES_PASSWORD", ""),
        )

    @property
    def branch_config_path(self) -> Path:
        """Return resolved path to active branch YAML profile."""
        return self.config_dir / self.branch_config_name
