"""Read one optional integration credential without exporting it to child processes."""
import os
from pathlib import Path


def secret(name):
    inline = os.getenv(name, "")
    path = os.getenv(name + "_FILE")
    if not path:
        return inline
    if inline:
        raise ValueError(f"Set only one of {name} and {name}_FILE")
    try:
        value = Path(path).read_text(encoding="utf-8").removesuffix("\n")
    except (OSError, UnicodeError):
        raise ValueError(f"Cannot read {name}_FILE") from None
    if not value.strip() or "\n" in value:
        raise ValueError(f"Expected a single nonempty line in {name}_FILE")
    return value
