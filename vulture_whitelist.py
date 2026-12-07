"""Vulture whitelist — false positives that are not dead code.

Each entry tells vulture the name is used, suppressing the report.
Only add names here that are *provably* called by a framework or
accessed dynamically at runtime.
"""
from __future__ import annotations

# -- Qt virtual-method overrides (called by the event loop) --
# mousePressEvent, mouseReleaseEvent and paintEvent are not here: each one's
# base implementation is called by name somewhere in the tree, so vulture
# already sees them used and an entry would suppress nothing.
_.drawFocus
# Qt asks the table's delegate for the box a double-clicked Details cell opens in
# (gui/main_window.py).
_.createEditor
# The drag-and-drop half of the same: Qt calls these on the widget the pointer
# is over, and startDrag when a row is picked up (gui/queue_window.py).
_.dropEvent
_.startDrag
# Qt calls closeEvent on a window the user closes (gui/main_window.py).
_.closeEvent

# -- Python HTMLParser overrides --
_.handle_starttag
_.handle_endtag
_.handle_startendtag
_.handle_data

# -- Dataclass fields consumed via dataclasses.asdict() --
_.stopped_at_budget

