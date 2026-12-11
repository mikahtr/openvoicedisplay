"""The core imports nothing from extensions: other integrations use only `api.py`."""

import ast
from pathlib import Path

ROOT = Path(__file__).parents[1] / "custom_components" / "openvoicedisplay"
OWN = "custom_components.openvoicedisplay"


def _foreign(name: str) -> bool:
    return name.startswith("custom_components.") and not (name == OWN or name.startswith(OWN + "."))


def test_core_imports_no_other_custom_component() -> None:
    hits = []
    for path in ROOT.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [node.module or ""]
                if isinstance(node, ast.ImportFrom) and not node.level
                else [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else []
            )
            hits += [f"{path.relative_to(ROOT)}:{node.lineno}: {n}" for n in names if _foreign(n)]
    assert hits == []
