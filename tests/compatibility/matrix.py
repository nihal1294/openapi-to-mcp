"""Public versioned compatibility inventory."""

from pathlib import Path

from tests.compatibility.registry_baseline import MATRIX as BASELINE
from tests.compatibility.registry_fields import MATRIX as FIELDS
from tests.compatibility.registry_mcp_fields import MATRIX as MCP_FIELDS
from tests.compatibility.registry_profiles import load_profiles

BASE = [*BASELINE, *FIELDS, *MCP_FIELDS]
MATRIX = [*BASE, *load_profiles(Path(__file__).parent / "profiles", BASE)]
