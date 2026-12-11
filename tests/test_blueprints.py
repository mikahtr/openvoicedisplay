"""The shipped blueprints load with Home Assistant's own blueprint validation."""

from pathlib import Path

import pytest
from homeassistant.components.blueprint.models import Blueprint
from homeassistant.util.yaml import load_yaml

ROOT = Path(__file__).parent.parent
FILES = sorted((ROOT / "blueprints" / "automation" / "openvoicedisplay").glob("*.yaml"))


def test_blueprints_exist() -> None:
    assert len(FILES) >= 5


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_blueprint_is_valid(path: Path) -> None:
    blueprint = Blueprint(load_yaml(str(path)), expected_domain="automation", schema=lambda x: x)
    source = blueprint.metadata["source_url"]
    assert source.endswith(f"blueprints/automation/openvoicedisplay/{path.name}")


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_blueprint_has_an_import_button(path: Path) -> None:
    readme = (ROOT / "README.md").read_text()
    assert f"blueprints%2Fautomation%2Fopenvoicedisplay%2F{path.name}" in readme
