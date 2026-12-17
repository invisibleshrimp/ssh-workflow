"""Explicit classifications, editable run scope and per-check result totals."""
import tkinter as tk
from collections import Counter
from datetime import datetime
from time import monotonic
from tkinter import ttk

from form_fields import modal
from i18n import tr
from ui_actions import MenuCombobox
from theme import ACCENT_TEXT, ERROR_TEXT, MUTED, WARNING, WELL, TEXT, px

RISKS = ("read", "", "change", "destroy")


def risk_name(key):
    return {"read": tr("Läsning"), "change": tr("Ändring"), "destroy": tr("Destruktiv")}.get(key, tr("Oklassificerad"))


def risk_picker(parent, current):
    ttk.Label(parent, text=tr("Klassificering"), style="Field.TLabel").pack(side="left", padx=(px(14), px(6)))
    box = MenuCombobox(parent, values=[risk_name(k) for k in RISKS], state="readonly", width=16)
    box.current(RISKS.index(current) if current in RISKS else 1)
    box.pack(side="left")
    return lambda: RISKS[box.current()]


def review(parent, title, message, plan, risks):
    window = modal(parent, title, (680, 600))
    window.minsize(px(490), px(440))
    page = ttk.Frame(window, padding=px(20))
    page.pack(fill="both", expand=True)
    heading = ttk.Frame(page)
    heading.pack(fill="x")
    level = max(risks.values(), key=RISKS.index)
    ttk.Label(heading, text=risk_name(level).upper(), style="Field.TLabel",
              foreground=(ACCENT_TEXT, MUTED, WARNING, ERROR_TEXT)[RISKS.index(level)]).pack(side="right")
    ttk.Label(heading, text=title, style="DialogTitle.TLabel").pack(side="left")
    footer = ttk.Frame(page)
    footer.pack(side="bottom", fill="x", pady=(px(16), 0))
    confirmed = tk.BooleanVar()
    if level == "destroy":
        ttk.Checkbutton(page, text=tr("Jag förstår att åtgärden kan ta bort data permanent."),
                        variable=confirmed, command=lambda: update()).pack(side="bottom", anchor="w", pady=px(8))
    details = ttk.Frame(page)
    details.pack(fill="x", pady=px(12))
    body = tk.Text(details, height=6, width=1, wrap="word", background=WELL, foreground=TEXT, borderwidth=0,
                   padx=px(10), pady=px(8))
    scroll = ttk.Scrollbar(details, command=body.yview)
    scroll.pack(side="right", fill="y")
    body.configure(yscrollcommand=scroll.set)
    body.pack(fill="x")
    for item, risk in risks.items():
        body.insert("end", f"{item}  ·  {risk_name(risk)}\n", risk)
    for key, color in zip(RISKS, (ACCENT_TEXT, MUTED, WARNING, ERROR_TEXT)):
        if key:
            body.tag_configure(key, foreground=color)
    body.insert("end", message.strip())
    body.configure(state="disabled")
    tree = ttk.Treeview(page, columns=("count",), selectmode="browse", height=5)
    tree.heading("#0", text=tr("Kör mot"), anchor="w")
    tree.heading("count", text=tr("Körningar"))
    tree.column("count", width=px(116), anchor="center", stretch=False)
    side = ttk.Scrollbar(page, command=tree.yview)
    side.pack(side="right", fill="y")
    tree.configure(yscrollcommand=side.set)
    tree.pack(fill="both", expand=True)
    counts = Counter(row[2] for row in plan)
    selected = set(counts)
    hosts = {}
    for host in sorted(counts):
        hosts[tree.insert("", "end", text="☑   " + host, values=(counts[host],))] = host
    accepted = False

    def update():
        run.configure(text=tr("Kör på {0} servrar", len(selected)) if len(selected) != 1 else tr("Kör på 1 server"),
                      state="normal" if selected and (level != "destroy" or confirmed.get()) else "disabled")
        total.configure(text=tr("{0} körningar", sum(counts[h] for h in selected)))

    def toggle(row):
        if row in hosts:
            host = hosts[row]
            selected.symmetric_difference_update([host])
            tree.item(row, text=("☑   " if host in selected else "☐   ") + host)
            confirmed.set(False)
            update()

    def accept():
        nonlocal accepted
        if selected and (level != "destroy" or confirmed.get()):
            plan[:] = [row for row in plan if row[2] in selected]
            accepted = True
            window.destroy()
    tree.bind("<Button-1>", lambda e: toggle(tree.identify_row(e.y)))
    tree.bind("<space>", lambda _: toggle(tree.focus()))
    run = ttk.Button(footer, command=accept, style="Compact.Danger.TButton" if level == "destroy" else "Primary.TButton")
    run.pack(side="right")
    cancel = ttk.Button(footer, text=tr("Avbryt"), command=window.destroy)
    cancel.pack(side="right", padx=px(6))
    total = ttk.Label(footer)
    total.pack(side="left")
    update()
    cancel.focus_set()
    window.wait_window()
    return accepted


class Overview(ttk.Frame):
    def __init__(self, app):
        super().__init__(app.results_tab, style="Page.TFrame")
        self.app = app
        self.filter = ""
        self.buttons = {}
        self.names = {"": tr("Servrar"), "ok": tr("Godkända"), "deviation": tr("Avvikelser"), "failed": tr("Fel")}
        for key, color in zip(self.names, (TEXT, ACCENT_TEXT, WARNING, ERROR_TEXT)):
            label = ttk.Label(self, style="PageField.TLabel", foreground=color, cursor="hand2")
            label.pack(side="left", padx=(0, px(16)))
            label.bind("<Button-1>", lambda _, k=key: self.select(k))
            self.buttons[key] = label
        self.time = ttk.Label(self, style="Path.TLabel")
        self.time.pack(side="right")
        self.bar = ttk.Progressbar(self, style="FileTransfer.Horizontal.TProgressbar", length=px(110))
        self.bar.pack(side="right", padx=px(10))
        self.reset(0, None)

    def select(self, key):
        self.filter = "" if self.filter == key else key
        self.app.only_problems.set(False)
        self.app.apply_output_filter()
        self.render()

    def reset(self, total, start):
        self.filter = ""
        self.hosts = set()
        self.counts = dict.fromkeys(self.names, 0)
        self.start = start
        self.elapsed = 0
        self.total = total
        self.bar.configure(maximum=max(1, total))
        if total:
            self.grid(row=1, column=0, sticky="ew", pady=(0, px(9)))
            self.render()
        else:
            self.grid_remove()

    def add(self, host, kind):
        self.hosts.add(host)
        self.counts[""] = len(self.hosts)
        if kind in ("ok", "deviation", "failed"):
            self.counts[kind] += 1

    def tick_due(self):
        return monotonic() >= self.update_at

    def render(self):
        self.update_at = monotonic() + 1
        for k, label in self.buttons.items():
            label.configure(text=f"{self.counts[k]}  {self.names[k]}", underline=0 if k and self.filter == k else -1)
        if self.start:
            self.elapsed = int((datetime.now() - self.start).total_seconds())
        minutes, seconds = divmod(max(self.elapsed, 0), 60)
        done = sum(self.counts.values()) - len(self.hosts)
        self.bar.configure(value=done)
        self.time.configure(text=f"{100 * done // max(1, self.total)} %    {minutes // 60:02}:{minutes % 60:02}:{seconds:02}")

    def history(self, record):
        total = record.get("planned")
        self.reset(max(len(record["rows"]), total if isinstance(total, int) else 0), None)
        for row in record["rows"]:
            self.add(row.get("host_id"), row.get("kind", "ok" if row.get("ok") else "failed"))
        try:
            self.elapsed = int((datetime.fromisoformat(record["finished"]) -
                                datetime.fromisoformat(record["started"])).total_seconds())
        except (ValueError, KeyError, TypeError):
            pass
        self.render()
