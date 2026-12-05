"""Unit tests for runtime settings and framework-agnostic health probes."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from app.api.health import live_status, ready_status
from app.core.errors import InvalidConfigurationError
from app.core.settings import ServiceSettings
from app.infrastructure.storage import LocalArtifactStore, validate_model_version
from app.ml.features import _infer_novelty_phase

SERVICE_ROOT = Path(__file__).resolve().parents[2]


class SettingsAndHealthTests(unittest.TestCase):
    def test_settings_from_env_and_ready_probe(self) -> None:
        cfg_dir = str(SERVICE_ROOT / "configs")
        with patch.dict(
            os.environ,
            {
                "ML_CONFIG_DIR": cfg_dir,
                "ML_POSTGRES_DB": "test_db",
            },
            clear=False,
        ):
            settings = ServiceSettings.from_env()
            self.assertEqual(settings.postgres_db, "test_db")
            self.assertEqual(live_status(), {"status": "alive"})
            ready = ready_status(settings)
            self.assertEqual(ready["status"], "ready")
            self.assertEqual(ready["branch_id"], "tukhachevskogo-31")
            self.assertEqual(ready["mode"], "EFFECTIVE_MARKDOWN_PENALTY")

    def test_database_url_escapes_special_characters(self) -> None:
        with patch.dict(
            os.environ,
            {
                "ML_POSTGRES_USER": "user@1",
                "ML_POSTGRES_PASSWORD": "p@ss:w#rd/1",
            },
            clear=False,
        ):
            url = ServiceSettings.from_env().database_url
            self.assertIn("user%401:p%40ss%3Aw%23rd%2F1@", url)

    def test_model_version_blocks_path_traversal(self) -> None:
        store = LocalArtifactStore(SERVICE_ROOT / "artifacts" / "models")
        self.assertEqual(
            validate_model_version("qgrid-lgbm-v2.1_0"), "qgrid-lgbm-v2.1_0"
        )
        for bad in ("../evil", "a/b", "..", ".hidden", "foo..bar", ""):
            with self.assertRaises(InvalidConfigurationError):
                store.artifact_path(bad)

    def test_infer_novelty_phase_matches_data_contract(self) -> None:
        self.assertEqual(_infer_novelty_phase(5), "launch_1_7d")
        self.assertEqual(_infer_novelty_phase(14), "decay_check_8_21d")
        self.assertEqual(_infer_novelty_phase(30), "mature_22d+")
