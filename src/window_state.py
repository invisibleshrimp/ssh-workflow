"""Remember the main window and the view between runs: size, position, sidebar width, which folders
are open, the selected servers, the open workbook, cell and quick action, the sidebar tab and filters.

Stored in window.json next to settings.json, so the settings format is unchanged.
"""
from __future__ import annotations

import json
import re
import sys


def load(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(path, state):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
        temporary.replace(path)
    except OSError:
        return False  # Remembering the window is a convenience; never block closing the app.
    return True


def virtual_screen(root):
    """Bounds of all monitors together: (left, top, right, bottom)."""
    if sys.platform == "win32":
        import ctypes

        metrics = ctypes.windll.user32.GetSystemMetrics
        left, top = metrics(76), metrics(77)
        return left, top, left + metrics(78), top + metrics(79)
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def restore(root, state, minimum):
    """Apply a saved geometry if it is sane; keep the position only when the window stays visible."""
    match = re.fullmatch(r"(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)", str(state.get("geometry", "")))
    if match:
        width, height = max(minimum[0], int(match[1])), max(minimum[1], int(match[2]))
        x, y = int(match[3]), int(match[4])
        left, top, right, bottom = virtual_screen(root)
        width, height = min(width, right - left), min(height, bottom - top)
        # At least the title bar's left part must land on a monitor, or the window could not be moved.
        if left <= x + 120 <= right and top <= y + 10 <= bottom - 40:
            root.geometry(f"{width}x{height}+{x}+{y}")
        else:
            root.geometry(f"{width}x{height}")
    if state.get("zoomed"):
        root.after_idle(lambda: root.state("zoomed"))
