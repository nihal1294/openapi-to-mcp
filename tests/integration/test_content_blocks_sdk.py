"""Validate generated application content constructors with the public SDK."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from tests.integration import test_output_schema_transports as wire

if TYPE_CHECKING:
    import pytest


def test_content_blocks_public_sdk(tmp_path_factory: pytest.TempPathFactory) -> None:
    spec = {
        "openapi": "3.2.1",
        "info": {"title": "Content blocks", "version": "1"},
        "paths": {
            "/item": {
                "get": {
                    "operationId": "item",
                    "responses": {"204": {"description": "ok"}},
                }
            }
        },
    }
    project, _ = wire.build_transport("stdio", tmp_path_factory, spec)
    fixture = Path(__file__).parents[1] / "resources" / "content_blocks_sdk.mjs"
    shutil.copyfile(fixture, project / "content_blocks_sdk.mjs")
    result = subprocess.run(
        ["node", "content_blocks_sdk.mjs"],  # noqa: S607
        cwd=project,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
