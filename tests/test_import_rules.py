"""Package layout rules: the core never imports an assistant module, assistant
modules import only the core, the shared assistant helpers and their own package. Only the glue
(assistant/setup.py, assistant/bundled.py) wires the modules together. A module package lives in
assistant/ or, like costs, at the top (a package with a module.py)."""

import ast
from pathlib import Path

PKG = Path(__file__).parent.parent / "custom_components" / "openvoicedisplay"
ASSISTANT = PKG / "assistant"
MODULES = {p.name for p in ASSISTANT.iterdir() if (p / "__init__.py").exists()}
TOP_MODULES = {p.name for p in PKG.iterdir() if (p / "module.py").exists()}
LEAF_LAYERS = ("ai", "external")  # build on const only, never on the assistant
GLUE = {"setup", "options_flow", "bundled"}


def _imports(path: Path) -> list[tuple[str, ...]]:
    """Every imported module as a path relative to the package (function-level imports too)."""
    rel = path.relative_to(PKG).with_suffix("").parts
    here = rel[:-1]  # package of the file
    out: list[tuple[str, ...]] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = here[: len(here) - (node.level - 1)]
                parts = (*base, *(node.module.split(".") if node.module else ()))
                if node.module is None:  # from . import x → x may be a module
                    out += [(*parts, a.name) for a in node.names]
                    continue
                out.append(parts)
            elif node.module and node.module.startswith("custom_components.openvoicedisplay"):
                out.append(tuple(node.module.split(".")[2:]))
        elif isinstance(node, ast.Import):
            out += [
                tuple(a.name.split(".")[2:])
                for a in node.names
                if a.name.startswith("custom_components.openvoicedisplay")
            ]
    return out


def _module_of(parts: tuple[str, ...]) -> str | None:
    """Module package a package path belongs to (None = core or shared assistant file)."""
    if len(parts) >= 2 and parts[0] == "assistant" and parts[1] in MODULES:
        return parts[1]
    if len(parts) >= 2 and parts[0] in TOP_MODULES:
        return parts[0]
    return None


def test_module_list_is_complete() -> None:
    assert {
        "calendar",
        "display_agent",
        "memory",
        "music",
        "web_search",
    } <= MODULES
    assert {"costs"} == TOP_MODULES


def test_import_rules() -> None:
    errors = []
    for path in PKG.rglob("*.py"):
        rel = path.relative_to(PKG).with_suffix("").parts
        own = _module_of(rel)
        for target in _imports(path):
            other = _module_of(target)
            if own is None:
                glue = rel[0] == "assistant" and len(rel) == 2 and rel[1] in GLUE
                if other is not None and not glue:
                    errors.append(f"{'/'.join(rel)} imports module {other}")
                continue
            if target[:1] == ("assistant",) and len(target) == 2 and target[1] in GLUE:
                errors.append(f"{'/'.join(rel)} imports the glue {target[1]}")
            if other is not None and other != own:
                errors.append(f"{'/'.join(rel)} imports module {other}")
    assert errors == []


def test_rule_detects_violations(tmp_path: Path) -> None:
    """The parser resolves relative imports (guards the test against passing vacuously)."""
    path = ASSISTANT / "display_agent" / "setup.py"
    found = _imports(path)
    assert ("const",) in found  # from ...const import
    assert ("assistant", "util") in found  # from ..util import
    assert ("assistant", "display_agent", "photos") in found  # from .photos import
    assert _module_of(("assistant", "calendar", "x")) == "calendar"
    assert _module_of(("assistant", "util")) is None
    assert _module_of(("costs", "setup")) == "costs"
    assert _module_of(("costs",)) is None  # the package itself (`from . import costs`) is no file
    assert all(_module_of(t) in (None, "display_agent") for t in found)


def test_domain_only_in_const() -> None:
    """No string in the code (docstrings aside) spells the domain; everything uses DOMAIN."""
    errors = []
    for path in PKG.rglob("*.py"):
        if path == PKG / "const.py":
            continue
        tree = ast.parse(path.read_text())
        docs = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and node.body
            and isinstance(node.body[0], ast.Expr)
        }
        errors += [
            f"{path.relative_to(PKG)}:{node.lineno} {node.value!r}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docs
            and "openvoicedisplay" in node.value.lower()
        ]
    assert errors == []


def test_events_defined_only_in_const() -> None:
    """Event names live in const.py; nobody fires or listens to a literal event name."""
    errors = []
    for path in PKG.rglob("*.py"):
        if path == PKG / "const.py":
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id.startswith("EVENT_") for t in node.targets
            ):
                errors.append(f"{path.name}:{node.lineno} defines an event")
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("async_fire", "async_listen", "async_listen_once")
                and node.args
                and isinstance(node.args[0], ast.Constant | ast.JoinedStr)
            ):
                errors.append(f"{path.name}:{node.lineno} uses a literal event name")
    assert errors == []


def test_options_flow_imports_no_module() -> None:
    """Modules add their fields through their option sections, never by being imported."""
    found = _imports(ASSISTANT / "options_flow.py")
    assert [t for t in found if _module_of(t)] == []


def test_leaf_layers_import_no_assistant() -> None:
    """The provider layer (ai/) and the external services (external/) sit below the assistant."""
    errors = [
        f"{path.relative_to(PKG)} imports {'.'.join(target)}"
        for layer in LEAF_LAYERS
        for path in (PKG / layer).rglob("*.py")
        for target in _imports(path)
        if target[:1] == ("assistant",) or _module_of(target)
    ]
    assert errors == []
