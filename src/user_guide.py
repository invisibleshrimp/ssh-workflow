"""Offline viewer for the same Markdown chapters and illustrations that GitHub displays."""
from __future__ import annotations

import re
import sys
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageTk

from i18n import tr
from theme import (
    ACCENT_TEXT, BACKGROUND, FONT, HEADING_FONT, INFO, MUTED, SECONDARY, SELECTED, SELECT_TEXT,
    SEMIBOLD, SMALL_MONO, TEXT, WELL, center_window, native_window, px,
)
from ui_actions import Tooltip

GUIDE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "guide"


@dataclass(frozen=True)
class Chapter:
    title: str
    image: Path
    caption: str
    body: str


def chapters(language):
    document = (GUIDE / f"{language}.md").read_text(encoding="utf-8")
    result = []
    for section in document.split("\n## ")[1:]:
        title, _, content = section.partition("\n")
        picture, _, body = content.strip().partition("\n")
        match = re.fullmatch(r"!\[(.+)\]\((images/[\w-]+\.png)\)", picture)
        if not match:
            raise ValueError(title)
        result.append(Chapter(title, GUIDE / match[2], match[1], body.strip()))
    return result


def matches(parts, query):
    words = query.casefold().split()
    hits = []
    for index, part in enumerate(parts):
        title = part.title.casefold()
        content = f"{title} {part.caption} {part.body}".casefold()
        if all(word in content for word in words):
            hits.append(index)
    return sorted(hits, key=lambda i: -sum(w in parts[i].title.casefold() for w in words))


class UserGuide(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root, background=BACKGROUND)
        self.withdraw()
        self.title(tr("Användarguide") + " · SSH Workflow")
        native_window(self)
        self.parts = chapters(app.ui_language)
        self.active = None
        self.original = None
        self.resize_job = None
        self.minsize(px(730), px(455))
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        nav = ttk.Frame(self, style="Sidebar.TFrame", padding=(px(14), px(20)))
        nav.grid(row=0, column=0, sticky="ns")
        nav.rowconfigure(3, weight=1)
        ttk.Label(nav, text="  " + tr("Användarguide"), style="SettingsNav.TLabel",
                  image=app.side_icons["help"], compound="left").grid(row=0, column=0, sticky="w")
        self.query = tk.StringVar(self)
        self.search = ttk.Entry(nav, textvariable=self.query)
        self.search.grid(row=1, column=0, sticky="ew", pady=(px(15), px(6)))
        Tooltip(self.search, tr("Sök i guiden") + "  ·  Ctrl+F")
        self.hint = ttk.Label(nav, style="SidebarHint.TLabel")
        self.hint.grid(row=2, column=0, sticky="w", pady=(0, px(10)))
        self.listing = ttk.Treeview(nav, show="tree", selectmode="browse", style="Guide.Treeview")
        self.listing.column("#0", width=px(254), stretch=False)
        self.listing.grid(row=3, column=0, sticky="ns")
        scroll = ttk.Scrollbar(nav, command=self.listing.yview, style="Sidebar.Vertical.TScrollbar")
        scroll.grid(row=3, column=1, sticky="ns")
        self.listing.configure(yscrollcommand=scroll.set)
        self.listing.bind("<<TreeviewSelect>>", self.show_chapter)
        self.search.bind("<Down>", lambda _: self.move(1))
        self.search.bind("<Up>", lambda _: self.move(-1))
        self.search.bind("<Return>", lambda _: self.body.focus_set())
        self.bind("<Control-f>", self.focus_search)
        self.bind("<Escape>", self.escape)
        self.bind("<Alt-Left>", lambda _: self.move(-1))
        self.bind("<Alt-Right>", lambda _: self.move(1))

        right = ttk.Frame(self, style="Page.TFrame", padding=(px(24), px(20), px(16), px(14)))
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)
        self.counter = ttk.Label(right, style="Eyebrow.TLabel", foreground=ACCENT_TEXT)
        self.counter.grid(row=0, column=0, sticky="w")
        self.heading = ttk.Label(right, style="Title.TLabel")
        self.heading.grid(row=1, column=0, sticky="w", pady=(px(5), px(12)))
        self.body = tk.Text(right, wrap="word", width=1, height=1, font=FONT, background=BACKGROUND,
                            foreground=SECONDARY, selectbackground=SELECTED, selectforeground=SELECT_TEXT,
                            borderwidth=0, highlightthickness=0, cursor="arrow", spacing2=px(3), spacing3=px(8))
        self.body.grid(row=2, column=0, sticky="nsew", padx=(0, px(12)))
        bar = ttk.Scrollbar(right, command=self.body.yview, style="Page.Vertical.TScrollbar")
        bar.grid(row=2, column=1, sticky="ns")
        self.body.configure(yscrollcommand=bar.set)
        self.body.tag_configure("section", foreground=TEXT, font=HEADING_FONT, spacing1=px(9))
        self.body.tag_configure("bold", foreground=TEXT, font=SEMIBOLD)
        self.body.tag_configure("code", background=WELL, foreground=INFO, font=SMALL_MONO)
        self.body.tag_configure("step", foreground=ACCENT_TEXT, font=SEMIBOLD)
        self.body.tag_configure("numbered", lmargin2=px(22))
        self.body.tag_configure("note", foreground=TEXT, background=SELECTED, lmargin1=px(10),
                                lmargin2=px(10), rmargin=px(10), spacing1=px(8))
        self.body.tag_configure("match", background="#584819", foreground="#fff1bc")
        self.body.tag_raise("sel")
        self.body.bind("<Configure>", self.schedule_resize)

        footer = ttk.Frame(right, style="Page.TFrame")
        footer.grid(row=3, column=0, sticky="ew", pady=(px(12), 0))
        self.prev = ttk.Button(footer, text="‹   " + tr("Föregående"), style="Compact.TButton",
                               command=lambda: self.move(-1))
        self.prev.pack(side="left")
        self.next = ttk.Button(footer, text=tr("Nästa") + "   ›", style="Compact.Primary.TButton",
                               command=lambda: self.move(1))
        self.next.pack(side="right")
        self.query.trace_add("write", self.filter)
        self.filter()
        center_window(self, app.root, (min(px(1020), self.winfo_screenwidth()-px(50)),
                                       min(px(748), self.winfo_screenheight()-px(90))))
        self.deiconify()
        self.search.focus_set()

    def focus_search(self, _event):
        self.search.focus_set()
        self.search.selection_range(0, "end")
        return "break"

    def escape(self, _event):
        if self.query.get():
            self.query.set("")
            self.search.focus_set()
        else:
            self.destroy()
        return "break"

    def filter(self, *_):
        self.rows = matches(self.parts, self.query.get())
        self.listing.delete(*self.listing.get_children())
        for i in self.rows:
            self.listing.insert("", "end", iid=str(i), text=f"{i+1:02}    {self.parts[i].title}")
        self.hint.configure(text=tr("Sök i guiden") + "  ·  Ctrl+F" if not self.query.get() else
                            tr("{0} träffar", len(self.rows)) if len(self.rows) != 1 else tr("1 träff"))
        if self.rows:
            target = self.active if not self.query.get() and self.active in self.rows else self.rows[0]
            self.select(target)
        self.show_chapter()

    def select(self, index):
        self.listing.selection_set(str(index))
        self.listing.focus(str(index))
        self.listing.see(str(index))

    def move(self, delta):
        if self.active in self.rows:
            position = self.rows.index(self.active) + delta
            if 0 <= position < len(self.rows):
                self.select(self.rows[position])
        return "break"

    def show_chapter(self, event=None):
        selection = self.listing.selection()
        index = int(selection[0]) if selection else None
        if event and index == self.active:
            return
        position = self.rows.index(index) if index is not None else -1
        self.prev.configure(state="normal" if position > 0 else "disabled")
        self.next.configure(state="normal" if 0 <= position < len(self.rows)-1 else "disabled")
        body = self.body
        body.configure(state="normal")
        body.delete("1.0", "end")
        if index is None:
            self.heading.configure(text=tr("Inga träffar. Prova ett annat sökord."))
            self.counter.configure(text="")
            self.original = self.active = None
        else:
            part = self.parts[index]
            self.heading.configure(text=part.title)
            self.counter.configure(text=tr("AVSNITT {0} AV {1}", index+1, len(self.parts)))
            if self.active != index:
                with Image.open(part.image) as image:
                    self.original = image.convert("RGB")
            self.active = index
            self.photo = self.picture()
            body.image_create("end", image=self.photo, name="diagram")
            body.insert("end", "\n")
            for line in part.body.splitlines():
                if line:
                    self.paragraph(line)
            for word in set(self.query.get().split()):
                start = "2.0"
                while found := body.search(word, start, stopindex="end", nocase=True, exact=True):
                    start = f"{found}+{len(word)}c"
                    body.tag_add("match", found, start)
        body.configure(state="disabled")
        body.yview_moveto(0)

    def paragraph(self, line):
        if line.startswith("### "):
            self.body.insert("end", line[4:] + "\n", "section")
            return
        tags = ()
        if line.startswith("> "):
            tags, line = ("note",), line[2:]
        elif step := re.match(r"\d+\. ", line):
            tags = ("numbered",)
            self.body.insert("end", step[0] + " ", ("step", *tags))
            line = line[step.end():]
        for piece in re.split(r"(\*\*.+?\*\*|\x60[^\x60]+\x60)", line):
            if piece.startswith("**"):
                self.body.insert("end", piece[2:-2], ("bold", *tags))
            elif piece.startswith(chr(96)):
                self.body.insert("end", piece[1:-1], ("code", *tags))
            else:
                self.body.insert("end", piece, tags)
        self.body.insert("end", "\n", tags)

    def picture(self):
        width = min(self.original.width, max(1, self.body.winfo_width()-6))
        height = max(1, round(width * self.original.height / self.original.width))
        return ImageTk.PhotoImage(self.original.resize((width, height), Image.Resampling.LANCZOS), master=self)

    def schedule_resize(self, _event):
        if self.resize_job:
            self.after_cancel(self.resize_job)
        self.resize_job = self.after(60, self.resize_picture)

    def resize_picture(self):
        self.resize_job = None
        if self.original is not None:
            self.photo = self.picture()
            self.body.image_configure("diagram", image=self.photo)

    def destroy(self):
        if self.resize_job:
            self.after_cancel(self.resize_job)
        super().destroy()
