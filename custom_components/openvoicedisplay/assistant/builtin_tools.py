"""JSON-schema helpers for the parameters of a module's built-in tool (`modules.BuiltinTool`)."""

from typing import Any

TEXT = {"type": "string"}


def object_schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        **({"required": required} if required else {}),
    }


def enum(*values: str) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}
