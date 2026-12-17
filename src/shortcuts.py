"""Keyboard shortcuts for the main window: the keys the right-click menus show work everywhere.

The terminal keeps its own keys (it stops them before they reach the window), and dialogs are
separate windows, so these shortcuts never fire there.
"""
from __future__ import annotations

import tkinter as tk

# Delete edits text in these widgets instead of removing a server or workbook.
from i18n import tr
TEXT_CLASSES = {"Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox"}


class ShortcutsMixin:
    """Mixed into App; uses its state through self."""

    def bind_shortcuts(self):
        for sequence, handler in (
            ("<Control-r>", self.shortcut_run), ("<Control-R>", self.shortcut_run),
            ("<Control-t>", self.shortcut_terminal), ("<Control-T>", self.shortcut_terminal),
            ("<Control-e>", self.shortcut_edit), ("<Control-E>", self.shortcut_edit),
            ("<Delete>", self.shortcut_delete),
        ):
            self.root.bind(sequence, handler)

    def focused(self):
        try:
            return self.root.focus_get()
        except (KeyError, tk.TclError):
            return None

    def focus_in(self, widget):
        focus = self.focused()
        if focus is None:
            return False
        path, own = str(focus), str(widget)
        return path == own or path.startswith(own + ".")

    def cell_in_focus(self):
        return not self.quick_workspace_visible and self.commands.selected is not None and self.focus_in(self.commands)

    def shortcut_run(self, event):
        """Ctrl+R runs what is open; Ctrl+Shift+R runs the test suite."""
        if self.busy:
            return "break"
        if event.state & 0x1:
            self.run("suite")
        elif self.quick_workspace_visible:
            self.run_quick_action()
        elif self.cell_in_focus():
            self.run("cell")
        else:
            self.run("book")
        return "break"

    def shortcut_terminal(self, _event):
        self.terminal()
        return "break"

    def shortcut_edit(self, _event):
        if self.cell_in_focus():
            self.edit_book(cell=self.commands.selected.number)
        elif self.quick_workspace_visible or self.sidebar_tab == "quick_actions":
            index = self.selected_quick_index()
            if index is None:
                raise ValueError(tr("Välj en snabbåtgärd att redigera."))
            self.edit_quick_action(index)
        elif self.sidebar_tab == "books":
            self.edit_book()
        else:
            self.edit_selected()
        return "break"

    def shortcut_delete(self, _event):
        focus = self.focused()
        if focus is None or focus.winfo_class() in TEXT_CLASSES:
            return None
        # Only the list (or cell) with the keyboard focus is affected, and every removal asks first.
        if self.cell_in_focus():
            self.edit_book(cell=self.commands.selected.number, cell_action="remove")
        elif self.focus_in(self.host_list):
            self.remove_selected()
        elif self.focus_in(self.book_list):
            self.remove_books()
        elif self.focus_in(self.quick_list) and self.selected_quick_index() is not None:
            self.remove_quick_action(self.selected_quick_index())
        else:
            return None
        return "break"
