from __future__ import annotations

import tkinter as tk
from tkinter import font, ttk

from icons import icon_set
from theme import BACKGROUND, DIM, SEMIBOLD, SEPARATOR, px


TAB_GAP = 2


class WorkspaceNotebook(ttk.Notebook):
    """Keep the notebook's pages and keyboard traversal, with a scrollable tab bar."""

    def __init__(self, parent):
        super().__init__(parent, style="Workspace.TNotebook")
        self.bar = ttk.Frame(parent, style="Page.TFrame")
        self.pinned = ttk.Frame(self.bar, style="Page.TFrame")
        self.pinned.pack(side="left")
        # Separates the fixed views from the session tabs that open and close.
        tk.Frame(self.bar, background=SEPARATOR, width=1).pack(side="left", fill="y", padx=(px(8), px(8)), pady=px(9))

        self.terminal_area = ttk.Frame(self.bar, style="Page.TFrame")
        self.terminal_area.pack(side="left", fill="both", expand=True)
        self.terminal_area.columnconfigure(1, weight=1)
        self.terminal_area.rowconfigure(0, weight=1)
        self.viewport = tk.Canvas(
            self.terminal_area, background=BACKGROUND, width=1, height=1,
            highlightthickness=0, borderwidth=0, xscrollcommand=self.update_arrows,
        )
        self.viewport.grid(row=0, column=1, sticky="nsew")
        self.strip = ttk.Frame(self.viewport, style="Page.TFrame")
        self.viewport.create_window(0, 0, window=self.strip, anchor="nw")
        self.previous = ttk.Button(
            self.terminal_area, text="‹", style="TabArrow.TButton", command=lambda: self.scroll_tabs(-1),
        )
        self.following = ttk.Button(
            self.terminal_area, text="›", style="TabArrow.TButton", command=lambda: self.scroll_tabs(1),
        )
        self.buttons = {}
        # Set by the app: called with (page, event) when a terminal tab is right-clicked.
        self.on_tab_menu = None
        self.strip_width = 0
        self.tab_font = font.Font(self, font=SEMIBOLD)
        self.terminal_icon = icon_set(self).get("terminal", DIM, size=px(14))
        self.previous.state(["disabled"])
        self.following.state(["disabled"])
        self.terminal_area.bind("<Configure>", self.resize_tabs)
        self.strip.bind("<Configure>", self.refresh_strip)
        self.viewport.bind("<Configure>", self.viewport_resized)
        self.bind("<<NotebookTabChanged>>", self.selection_changed)

    def add(self, child, *, text, pinned=False):
        super().add(child, text=text)
        parent = self.pinned if pinned else self.strip
        style = "PinnedTab.TButton" if pinned else "TerminalTab.TButton"
        button = ttk.Button(
            parent, text=text, style=style,
            command=lambda: self.tk.call("ttk::notebook::ActivateTab", self, child),
        )
        if not pinned:
            button.configure(image=self.terminal_icon, compound="left")
            for sequence in ("<Button-3>", "<Shift-F10>", "<Menu>"):
                button.bind(sequence, lambda event, child=child: self.tab_menu(child, event))
        button.pack(side="left", padx=(0, TAB_GAP))
        button.bind("<FocusIn>", lambda _event: self.reveal(button))
        self.buttons[str(child)] = button
        if not pinned:
            button.configure(text=self.fit_title(text))
        self.selection_changed()
        self.refresh_strip()

    def tab_menu(self, child, event):
        if self.on_tab_menu is None:
            return None
        return self.on_tab_menu(child, event)

    def forget(self, child):
        key = str(child)
        if self.select() == key:
            pages = self.tabs()
            index = pages.index(key)
            neighbors = (*pages[index + 1:], *reversed(pages[:index]))
            terminal = next((page for page in neighbors if self.buttons[page].master is self.strip), None)
            if neighbors:
                self.select(terminal or (pages[0] if index else pages[1]))
        super().forget(child)
        self.buttons.pop(key).destroy()
        self.selection_changed()
        self.refresh_strip()

    def refresh_strip(self, _event=None):
        width = self.strip.winfo_reqwidth() if self.strip.winfo_children() else 0
        if width != self.strip_width:
            self.strip_width = width
            self.viewport.configure(
                height=self.strip.winfo_reqheight() if width else 1, scrollregion=(0, 0, width, 1),
            )
            self.after_idle(self.reveal_selected)
        if width > self.terminal_area.winfo_width():
            self.previous.grid(row=0, column=0, sticky="ns", padx=(0, px(4)))
            self.following.grid(row=0, column=2, sticky="ns", padx=(px(4), 0))
        else:
            self.previous.grid_remove()
            self.following.grid_remove()
            self.viewport.xview_moveto(0)

    def resize_tabs(self, _event):
        for page, button in self.buttons.items():
            if button.master is self.strip:
                button.configure(text=self.fit_title(self.tab(page, "text")))
        self.refresh_strip()

    def fit_title(self, title):
        # Reserve the arrow buttons and tab padding even before the arrows appear.
        arrows = self.previous.winfo_reqwidth() + self.following.winfo_reqwidth() + 10
        available = self.terminal_area.winfo_width() - arrows - px(46) - TAB_GAP
        if available <= 0 or self.tab_font.measure(title) <= available:
            return title
        prefix = title[:-1]
        while prefix and self.tab_font.measure(prefix + "…") > available:
            prefix = prefix[:-1]
        return prefix.rstrip() + "…"

    def viewport_resized(self, _event):
        self.reveal_selected()

    def selection_changed(self, _event=None):
        selected = self.select()
        for page, button in self.buttons.items():
            button.state(["selected" if page == selected else "!selected"])
        self.after_idle(self.reveal_selected)

    def reveal_selected(self):
        self.reveal(self.buttons.get(self.select()))

    def update_arrows(self, start, end):
        self.previous.state(["!disabled" if float(start) > 0 else "disabled"])
        self.following.state(["!disabled" if float(end) < 1 else "disabled"])

    def scroll_tabs(self, direction):
        left = self.viewport.canvasx(0)
        right = left + self.viewport.winfo_width()
        buttons = self.strip.winfo_children()
        if direction < 0:
            for button in reversed(buttons):
                if button.winfo_x() < left:
                    self.move_to(button.winfo_x())
                    return
        else:
            for button in buttons:
                edge = button.winfo_x() + button.winfo_width()
                if edge > right:
                    self.move_to(edge - self.viewport.winfo_width() + TAB_GAP)
                    return
            self.viewport.xview_moveto(1)

    def reveal(self, button):
        if button is None or button.master is not self.strip or not button.winfo_exists():
            return
        start = button.winfo_x()
        end = start + button.winfo_width()
        left = self.viewport.canvasx(0)
        width = self.viewport.winfo_width()
        if start < left or end - start > width:
            self.move_to(start)
        elif end > left + width:
            self.move_to(end - width + TAB_GAP)

    def move_to(self, x):
        if self.strip_width:
            self.viewport.xview_moveto(x / self.strip_width)
