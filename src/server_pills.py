"""Toggle pills for the servers of one run, e.g. a quick action set up for all masters run on only two."""
from __future__ import annotations

from tkinter import ttk

from i18n import tr
from icons import icon_set
from theme import ACCENT_TEXT, DIM, FAINT, px
from ui_actions import Tooltip


class ServerPills(ttk.Frame):
    """A heading with Alla/Inga and one pill per server; the pills wrap to the available width.

    ``servers`` is a list of (host id, label, reachable). ``excluded`` is the set of host ids that are
    switched off; the picker changes it in place and calls ``on_change`` afterwards.

    The heading folds the pills away (``collapsed``); the count still says how many servers run.
    ``on_toggle(collapsed)`` is called when the user folds or opens them.
    """

    def __init__(self, parent, servers, excluded, on_change, *, title=None, collapsed=False, on_toggle=None):
        super().__init__(parent, style="Page.TFrame")
        self.servers = servers
        self.excluded = excluded
        self.on_change = on_change
        icons = icon_set(self._root())
        self.images = {
            True: icons.get("check", ACCENT_TEXT, size=px(14)),
            False: icons.get("status_ring", DIM, size=px(14)),
            None: icons.get("warning", FAINT, size=px(14)),
        }
        self.chevrons = {
            False: icons.get("chevron_down", DIM, size=px(14)),
            True: icons.get("chevron_right", DIM, size=px(14)),
        }
        self.collapsed = collapsed
        self.on_toggle = on_toggle
        head = ttk.Frame(self, style="Page.TFrame")
        head.pack(fill="x")
        self.toggle_button = ttk.Button(
            head, text=tr("Kör mot") if title is None else title, image=self.chevrons[collapsed], compound="left", style="PillHead.TButton",
            command=self.toggle_collapsed,
        )
        self.toggle_button.pack(side="left")
        Tooltip(self.toggle_button, lambda: tr("Visa servrarna") if self.collapsed else tr("Dölj servrarna"))
        self.count = ttk.Label(head, style="Path.TLabel")
        self.count.pack(side="left", padx=(px(8), 0))
        self.none_button = ttk.Button(head, text=tr("Inga"), style="Ghost.TButton", command=lambda: self.set_all(False))
        self.none_button.pack(side="right")
        self.all_button = ttk.Button(head, text=tr("Alla"), style="Ghost.TButton", command=lambda: self.set_all(True))
        self.all_button.pack(side="right")
        self.area = ttk.Frame(self, style="Page.TFrame", height=px(30))
        if not collapsed:
            self.area.pack(fill="x", pady=(px(6), 0))
        self.pills = {}
        for host_id, label, reachable in servers:
            pill = ttk.Button(self.area, text=label, compound="left",
                              command=lambda host_id=host_id: self.toggle(host_id))
            if not reachable:
                pill.state(["disabled"])
                Tooltip(pill, tr("{0}\nHoppas över: ogiltig väg via hoppserver.", host_id))
            else:
                Tooltip(pill, lambda host_id=host_id: f"{host_id}\n" + (
                    tr("Ingår inte i den här körningen. Klicka för att ta med den.") if host_id in self.excluded
                    else tr("Ingår i körningen. Klicka för att hoppa över den den här gången.")))
            self.pills[host_id] = pill
        self.width = 0
        self.area.bind("<Configure>", self.flow)
        self.paint()

    def toggle_collapsed(self):
        self.set_collapsed(not self.collapsed)
        if self.on_toggle is not None:
            self.on_toggle(self.collapsed)

    def set_collapsed(self, collapsed):
        """Fold the pills away or show them; the heading with the count and Alla/Inga stays."""
        if collapsed == self.collapsed:
            return
        self.collapsed = collapsed
        self.toggle_button.configure(image=self.chevrons[collapsed])
        if collapsed:
            self.area.pack_forget()
        else:
            self.area.pack(fill="x", pady=(px(6), 0))
            self.flow()

    def reachable(self):
        return [host_id for host_id, _label, reachable in self.servers if reachable]

    def chosen(self):
        return [host_id for host_id in self.reachable() if host_id not in self.excluded]

    def toggle(self, host_id):
        self.excluded.symmetric_difference_update({host_id})
        self.paint()
        self.on_change()

    def set_all(self, included):
        if included:
            self.excluded.difference_update(self.pills)
        else:
            self.excluded.update(self.reachable())
        self.paint()
        self.on_change()

    def paint(self):
        for host_id, label, reachable in self.servers:
            on = reachable and host_id not in self.excluded
            self.pills[host_id].configure(
                style="PillOn.TButton" if on else "Pill.TButton", image=self.images[on if reachable else None],
            )
        chosen, total = len(self.chosen()), len(self.reachable())
        self.count.configure(text=tr("{0} av {1} servrar", chosen, total) if chosen != total else tr("alla {0} servrar", total))
        self.all_button.state(["disabled"] if chosen == total else ["!disabled"])
        self.none_button.state(["disabled"] if not chosen else ["!disabled"])
        self.flow()

    def flow(self, _event=None):
        """Place the pills left to right and wrap them like words."""
        width = self.area.winfo_width()
        if width <= 1:
            return
        gap = px(6)
        x = y = row_height = 0
        for pill in self.pills.values():
            w, h = pill.winfo_reqwidth(), pill.winfo_reqheight()
            if x and x + w > width:
                x, y = 0, y + row_height + gap
                row_height = 0
            pill.place(x=x, y=y)
            x += w + gap
            row_height = max(row_height, h)
        height = y + row_height
        if int(self.area.cget("height")) != height:
            self.area.configure(height=height)
