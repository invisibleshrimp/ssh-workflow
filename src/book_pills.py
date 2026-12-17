"""Server pills in the workbook header: see and switch off the servers of the next run without leaving the tab.

The pills show every server the open workbook would run on: its own or its cells' servers, and the
servers marked in the sidebar for cells without servers of their own. Switching one off lasts for the
open workbook only and never changes an assignment or the sidebar selection.
"""
from __future__ import annotations

from tkinter import ttk

from i18n import tr
from assignments import resolve as resolve_targets
from server_pills import ServerPills
from theme import MUTED, px
from ui_actions import Tooltip


class BookPillsMixin:
    """Mixed into App; uses its state through self."""

    def build_book_pills(self, header, target_row):
        self.book_targets_frame = ttk.Frame(header, style="Page.TFrame")
        self.book_targets_frame.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(px(10), 0))
        self.book_targets_frame.grid_remove()
        self.book_pills = None
        self.book_pills_key = None
        self.book_excluded = set()
        self.book_excluded_for = None
        self.pick_hosts_button = ttk.Button(
            target_row, text=tr("Välj servrar…"), command=self.pick_sidebar_hosts, style="Ghost.TButton", compound="left",
            image=self.button_icon("server", MUTED),
        )
        Tooltip(self.pick_hosts_button, tr("Visa serverlistan och markera servrarna för celler utan egna servrar."))

    def set_pills_collapsed(self, collapsed):
        """Folding the server pills applies to every place that shows them, and is kept in window.json."""
        self.pills_collapsed = collapsed
        for pills in (self.book_pills, getattr(self, "quick_pills", None)):
            if pills is not None and pills.winfo_exists():
                pills.set_collapsed(collapsed)

    def pick_sidebar_hosts(self):
        self.show_sidebar_tab("hosts")
        self.host_list.focus_set()

    def book_candidates(self):
        """(servers the open workbook would run on, whether any cell uses the sidebar selection)."""
        book = self.preview_book
        if book is None:
            return [], False
        book_targets = self.assignments.book_targets(book)
        cell_targets = self.assignments.cell_targets(book, self.checks)
        selected = self.selected_hosts()
        found, sidebar = {}, False
        for check in self.checks:
            if check.unsupported:
                continue
            targets = cell_targets.get(check.number, (book_targets, False))[0] or book_targets
            if targets:
                candidates = resolve_targets(targets, self.hosts, self.host_rows)
            else:
                candidates, sidebar = selected, True
            for host_id in candidates:
                if host_id in found or host_id not in self.host_rows:
                    continue
                try:
                    if check.matches(host_id):
                        found[host_id] = True
                except ValueError:
                    continue
        return list(found), sidebar

    def update_book_pills(self):
        if not hasattr(self, "book_targets_frame"):
            return
        book = self.preview_book
        if book != self.book_excluded_for:
            self.book_excluded.clear()  # Switched-off servers only last for the workbook on screen.
            self.book_excluded_for = book
        try:
            servers, sidebar = self.book_candidates()
        except (ValueError, KeyError):
            servers, sidebar = [], False
        if book is not None and sidebar and self.sidebar_tab != "hosts":
            if not self.pick_hosts_button.winfo_manager():
                self.pick_hosts_button.pack(side="left", padx=(px(4), 0), after=self.assign_button)
                self.fit_target_row()
        elif self.pick_hosts_button.winfo_manager():
            self.pick_hosts_button.pack_forget()
            self.fit_target_row()
        rows = sorted(servers, key=lambda host_id: self.host_rows[host_id].name.casefold())
        servers = tuple((host_id, self.host_rows[host_id].name, not self.host_rows[host_id].invalid_route)
                        for host_id in rows)
        if servers or self.pick_hosts_button.winfo_manager():
            # The pills already name the servers, and the buttons say how to choose them.
            self.show_target_path("")
        key = (book, servers)
        if key == self.book_pills_key:
            return
        self.book_pills_key = key
        if self.book_pills is not None:
            self.book_pills.destroy()
            self.book_pills = None
        self.book_excluded.intersection_update(rows)
        if not servers:
            self.book_targets_frame.grid_remove()
            self.book_pills_changed()
            return
        self.book_targets_frame.grid()
        self.book_pills = ServerPills(
            self.book_targets_frame, list(servers), self.book_excluded, self.book_pills_changed,
            collapsed=self.pills_collapsed, on_toggle=self.set_pills_collapsed,
        )
        self.book_pills.pack(fill="x")
        self.book_pills_changed()

    def book_pills_changed(self):
        if self.busy:
            return
        chosen = self.book_pills.chosen() if self.book_pills else True
        state = "normal" if chosen else "disabled"
        for button in (self.run_book,):
            if str(button.cget("state")) != state:
                button.configure(state=state)
        selected = self.commands.selected
        self.run_cell.configure(state="normal" if chosen and selected and not selected.unsupported else "disabled")

    def book_left_out(self, plan, book):
        """Leave the switched-off servers out of a workbook or cell run; returns (plan, left out)."""
        if book != self.book_excluded_for or not self.book_excluded:
            return plan, []
        left_out = sorted({host_id for _book, _check, host_id in plan if host_id in self.book_excluded})
        plan = [item for item in plan if item[2] not in self.book_excluded]
        if not plan and left_out:
            raise ValueError(tr("Alla servrar är avmarkerade. Markera minst en server under Kör mot."))
        return plan, left_out
