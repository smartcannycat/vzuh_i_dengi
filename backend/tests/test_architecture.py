"""Architectural boundary tests that run without Django or a database."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

ORDERS_DIR = Path(__file__).resolve().parents[1] / "orders"
CATALOG_DIR = Path(__file__).resolve().parents[1] / "catalog"
FORBIDDEN_TOP_LEVEL_IMPORTS = {"django", "celery", "psycopg", "redis"}


class ArchitectureBoundaryTests(unittest.TestCase):
    def test_orders_package_does_not_import_framework_or_storage_modules(self) -> None:
        violations: list[str] = []
        for path in sorted(ORDERS_DIR.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".", 1)[0]
                        if root in FORBIDDEN_TOP_LEVEL_IMPORTS or alias.name.startswith(
                            ("backend.planning", "backend.catalog")
                        ):
                            violations.append(f"{path.name}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    root = node.module.split(".", 1)[0]
                    if root in FORBIDDEN_TOP_LEVEL_IMPORTS or node.module.startswith(
                        ("backend.planning", "backend.catalog")
                    ):
                        violations.append(f"{path.name}: from {node.module}")

        self.assertEqual(violations, [])

    def test_catalog_package_does_not_import_planning(self) -> None:
        violations: list[str] = []
        for path in sorted(CATALOG_DIR.rglob("*.py")):
            if "migrations" in path.parts or "tests" in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith("backend.planning"):
                            violations.append(f"{path.name}: import {alias.name}")
                elif (
                    isinstance(node, ast.ImportFrom)
                    and node.module
                    and node.module.startswith("backend.planning")
                ):
                    violations.append(f"{path.name}: from {node.module}")

        self.assertEqual(violations, [])
