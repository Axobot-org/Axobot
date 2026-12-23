import re
from collections.abc import Mapping
from typing import Any

_PLACEHOLDER_REGEX = re.compile(r"\{\{|\}\}|\{(\w+)\}")


def safe_format(template: str, data: Mapping[str, Any]) -> str:
    """Replace the {name} placeholders of a user-provided template

    Unlike `str.format`, this never evaluates attributes (`{user.name}`), indexes (`{user[0]}`), conversions (`{user!r}`)
    nor format specs (`{user:>999999999}`), as they could leak secrets or exhaust the memory. Those, as well as
    unknown names, are kept as is. Doubled braces are still unescaped to single ones. This never raises on invalid templates."""
    def replace(match: re.Match[str]) -> str:
        if (name := match.group(1)) is None:
            return match.group()[0]
        return str(data[name]) if name in data else match.group()

    return _PLACEHOLDER_REGEX.sub(replace, template)
