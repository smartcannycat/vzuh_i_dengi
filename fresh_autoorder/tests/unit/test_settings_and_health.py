"""Unit tests for runtime settings and framework-agnostic health probes."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from app.api.health import live_status, ready_status
from app.core.settings import ServiceSettings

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
