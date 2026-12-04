from __future__ import annotations

import os


def on_its_own_installs() -> dict[str, str]:
    return {name: value for name, value in os.environ.items() if name.upper() != "PYTHONPATH"}
