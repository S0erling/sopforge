"""Read containers passed through the runner's string-valued Jinja templates."""

import json
from typing import Any

from pydantic import TypeAdapter, ValidationError

from sopforge.domain.errors import StepExecutionError

_BOOL = TypeAdapter(bool)


def flag(config: dict, key: str, default: bool = True) -> bool:
    """Jinja turns boolean expressions into strings, including the truthy string 'False'."""
    try:
        return _BOOL.validate_python(config.get(key, default))
    except ValidationError as exc:
        raise StepExecutionError(f"{key} must be boolean") from exc


def structured(value: Any) -> Any:
    """Decode a |tojson object or array once, preserving ordinary text and scalars."""
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            pass
    return value
