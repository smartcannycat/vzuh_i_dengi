"""Runtime service settings loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

_DEFAULT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ServiceSettings:
    """Immutable configuration for fresh-autoorder-service."""

    config_dir: Path
    data_dir: Path
    artifacts_dir: Path
    fva_dir: Path
    branch_config_name: str
    postgres_host: str
    postgres_port: int
    postgres_db: str
    postgres_user: str
    postgres_password: str
    api_token: str | None = None
    allow_unauthenticated: bool = False
    backend_contract: str = "v1_legacy"
    use_postgres: bool = False

    @classmethod
    def from_env(cls) -> ServiceSettings:
        """Build settings from environment variables with local defaults."""
        contract = os.environ.get("ML_BACKEND_CONTRACT", "v1_legacy").strip()
        if contract not in {"v1_legacy", "v2_target"}:
            contract = "v1_legacy"
        raw_pg = os.environ.get("ML_USE_POSTGRES", "false").strip().lower()
        use_pg = raw_pg in {"1", "true", "yes"}
        raw_unauth = os.environ.get("ML_ALLOW_UNAUTHENTICATED", "false").strip().lower()
        allow_unauth = raw_unauth in {"1", "true", "yes"}
        raw_tok = os.environ.get("ML_API_TOKEN", "").strip()
        return cls(
            config_dir=Path(
                os.environ.get("ML_CONFIG_DIR", str(_DEFAULT_ROOT / "configs"))
            ),
            data_dir=Path(
                os.environ.get("ML_DATA_DIR", str(_DEFAULT_ROOT.parent / "data"))
            ),
            artifacts_dir=Path(
                os.environ.get(
                    "ML_ARTIFACTS_DIR",
                    str(_DEFAULT_ROOT / "artifacts" / "models"),
                )
            ),
            fva_dir=Path(
                os.environ.get("ML_FVA_DIR", str(_DEFAULT_ROOT / "artifacts"))
            ),
            branch_config_name=os.environ.get(
                "ML_BRANCH_CONFIG", "branch_tukhachevskogo.yaml"
            ),
            postgres_host=os.environ.get("ML_POSTGRES_HOST", "ml-db"),
            postgres_port=int(os.environ.get("ML_POSTGRES_PORT", "5432")),
            postgres_db=os.environ.get("ML_POSTGRES_DB", "fresh_autoorder"),
            postgres_user=os.environ.get("ML_POSTGRES_USER", "fresh_autoorder"),
            postgres_password=os.environ.get("ML_POSTGRES_PASSWORD", ""),
            api_token=raw_tok or None,
            allow_unauthenticated=allow_unauth,
            backend_contract=contract,
            use_postgres=use_pg,
        )

    @property
    def branch_config_path(self) -> Path:
        """Return resolved path to active branch YAML profile."""
        return self.config_dir / self.branch_config_name

    @property
    def database_url(self) -> str:
        """Return async SQLAlchemy PostgreSQL connection URI."""
        user = quote_plus(self.postgres_user)
        pwd = quote_plus(self.postgres_password)
        return (
            f"postgresql+asyncpg://{user}:{pwd}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )
