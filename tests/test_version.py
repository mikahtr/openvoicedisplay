import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_pyproject_and_manifest_versions_match():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    manifest = json.loads((ROOT / "custom_components/openvoicedisplay/manifest.json").read_text())
    assert pyproject["project"]["version"] == manifest["version"]
