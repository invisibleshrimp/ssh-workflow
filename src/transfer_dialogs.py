"""Export and import dialogs: move servers, workbooks and quick actions to another installation."""
from __future__ import annotations

import json
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, ttk

from i18n import tr
import dialogs
import transfer
from quick_actions import save_actions
from ssh_core import parse_checks
from theme import SURFACE, center_window, native_window, px

FILE_TYPES = [("SSH Workflow-export", f"*{transfer.EXTENSION}"), ("JSON", "*.json"), ("Alla filer", "*.*")]


def file_types():
    return [(tr(label), pattern) for label, pattern in FILE_TYPES]


class TransferMixin:
    def installation(self):
        return transfer.Installation(
            self.hosts, self.books, self.folders, self.folder_auth, self.assignments, self.order,
            self.expectations, self.book_categories, self.item_icons, self.quick_actions,
        )

    def transfer_dialog(self, title, heading):
        dialog = tk.Toplevel(self.root, background=SURFACE)
        native_window(dialog)
        dialog.withdraw()
        dialog.title(title)
        dialog.transient(self.root)
        dialog.resizable(False, False)
        form = ttk.Frame(dialog, padding=px(20))
        form.pack(fill="both", expand=True)
        ttk.Label(form, text=heading, style="DialogName.TLabel").pack(anchor="w")
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        return dialog, form

    def transfer_footer(self, dialog, form, label, command):
        footer = ttk.Frame(form)
        footer.pack(fill="x", pady=(px(16), 0))
        button = ttk.Button(footer, text=label, command=command, style="Primary.TButton")
        button.pack(side="right")
        ttk.Button(footer, text=tr("Avbryt"), command=dialog.destroy).pack(side="right", padx=(0, px(6)))
        dialog.bind("<Return>", lambda _event: button.invoke())
        return button

    def show_transfer_dialog(self, dialog):
        center_window(dialog, self.root)
        dialog.deiconify()
        dialog.grab_set()
        dialog.focus_set()

    def export_installation(self):
        counts = {"servers": len(self.hosts), "books": len(self.books), "quick_actions": len(self.quick_actions)}
        dialog, form = self.transfer_dialog(tr("Exportera"), tr("Exportera till en annan installation"))
        ttk.Label(
            form, style="Muted.TLabel", wraplength=px(380), justify="left",
            text=tr("Spara det du väljer i en fil som du sedan importerar i SSH Workflow på en annan dator."),
        ).pack(anchor="w", pady=(px(4), px(12)))
        ttk.Label(form, text=tr("TA MED"), style="DialogSection.TLabel").pack(anchor="w", pady=(0, px(4)))
        chosen = {}
        details = {
            "servers": tr("med mappar, mappinloggning, ordning och ikoner"),
            "books": tr("med innehåll, kategorier, testsvit, tilldelningar och förväntningar"),
            "quick_actions": tr("med kategorier, ikoner och tilldelade servrar"),
        }
        for part in transfer.PARTS:
            chosen[part] = tk.BooleanVar(dialog, value=bool(counts[part]))
            box = ttk.Checkbutton(
                form, text=f"{tr(transfer.PART_NAMES[part])} ({counts[part]})", variable=chosen[part],
            )
            box.pack(anchor="w", pady=(px(2), 0))
            if not counts[part]:
                box.state(["disabled"])
            ttk.Label(form, text=details[part], style="Hint.TLabel").pack(anchor="w", padx=(px(24), 0))
        ttk.Label(
            form, style="Hint.TLabel", wraplength=px(380), justify="left",
            text=tr("Lösenord följer aldrig med. SSH-nycklar anges bara med sökväg; själva nyckelfilerna kopieras inte."),
        ).pack(anchor="w", pady=(px(12), 0))

        def export():
            parts = [part for part in transfer.PARTS if chosen[part].get()]
            path = filedialog.asksaveasfilename(
                parent=dialog, title=tr("Exportera"), defaultextension=transfer.EXTENSION, filetypes=file_types(),
                initialfile=f"SSH Workflow {date.today().isoformat()}{transfer.EXTENSION}",
            )
            if not path:
                return
            cells, unreadable = {}, []
            if "books" in parts:
                for book in self.books:
                    try:
                        data = json.loads(book.read_text(encoding="utf-8-sig"))
                        parse_checks(data)
                        cells[book] = data
                    except (OSError, ValueError) as error:
                        unreadable.append(f"{book.name}: {error}")
            try:
                bundle = transfer.export_bundle(self.installation(), parts, books=set(cells), read_cells=cells.get)
                transfer.write_bundle(Path(path), bundle)
            except (OSError, ValueError) as error:
                dialogs.showerror(tr("Kunde inte exportera"), str(error), parent=dialog)
                return
            dialog.destroy()
            summary = ", ".join(
                f"{len(bundle[part])} {tr(transfer.PART_NAMES[part]).lower()}" for part in ("books", "quick_actions")
                if part in bundle
            )
            if "servers" in bundle:
                summary = ", ".join(filter(None, (tr("{0} servrar", len(bundle['servers']['hosts'])), summary)))
            self.status.set(tr("Exporterade {0} till {1}.", summary, Path(path).name))
            if unreadable:
                dialogs.showwarning(
                    tr("Några arbetsböcker kom inte med"),
                    tr("De här arbetsböckerna kunde inte läsas och togs inte med:\n\n") + "\n".join(unreadable),
                    parent=self.root,
                )

        button = self.transfer_footer(dialog, form, tr("Exportera…"), export)

        def update(*_):
            button.state(["!disabled"] if any(var.get() for var in chosen.values()) else ["disabled"])

        for variable in chosen.values():
            variable.trace_add("write", update)
        update()
        self.show_transfer_dialog(dialog)
        return dialog

    def import_installation(self, path=None):
        if path is None:
            path = filedialog.askopenfilename(parent=self.root, title=tr("Importera"), filetypes=file_types())
            if not path:
                return None
        bundle = transfer.read_bundle(Path(path))
        available = bundle.parts()
        if not available:
            raise ValueError(tr("Filen innehåller inga servrar, arbetsböcker eller snabbåtgärder."))
        counts, present = bundle.counts(), transfer.existing(self.installation(), bundle)
        dialog, form = self.transfer_dialog(tr("Importera"), tr("Importera från en annan installation"))
        created = bundle.created.replace("T", " ")
        ttk.Label(
            form, style="Muted.TLabel", wraplength=px(380), justify="left",
            text=f"{Path(path).name}" + (tr(" · exporterad {0}", created) if created else ""),
        ).pack(anchor="w", pady=(px(4), px(12)))
        ttk.Label(form, text=tr("IMPORTERA"), style="DialogSection.TLabel").pack(anchor="w", pady=(0, px(4)))
        chosen = {}
        for part in transfer.PARTS:
            if part not in available:
                continue
            chosen[part] = tk.BooleanVar(dialog, value=True)
            ttk.Checkbutton(
                form, text=f"{tr(transfer.PART_NAMES[part])} ({counts[part]})", variable=chosen[part],
            ).pack(anchor="w", pady=(px(2), 0))
            if present[part]:
                ttk.Label(
                    form, style="Hint.TLabel",
                    text=tr("{0} finns redan här med samma namn", present[part]),
                ).pack(anchor="w", padx=(px(24), 0))
        replace_existing = tk.BooleanVar(dialog, value=False)
        if any(present.values()):
            ttk.Label(form, text=tr("OM DET REDAN FINNS"), style="DialogSection.TLabel").pack(anchor="w", pady=(px(12), px(4)))
            ttk.Radiobutton(form, text=tr("Behåll det som finns här"), variable=replace_existing, value=False).pack(
                anchor="w", pady=(px(2), 0))
            ttk.Radiobutton(form, text=tr("Ersätt med det från filen"), variable=replace_existing, value=True).pack(
                anchor="w", pady=(px(2), 0))
        if "servers" in available:
            ttk.Label(
                form, style="Hint.TLabel", wraplength=px(380), justify="left",
                text=tr("Lösenord följer inte med. Ange dem under Lösenord… när du ansluter första gången."),
            ).pack(anchor="w", pady=(px(12), 0))

        def run_import():
            parts = [part for part, variable in chosen.items() if variable.get()]
            try:
                self.apply_import(bundle, parts, replace_existing=replace_existing.get())
            except (OSError, ValueError) as error:
                dialogs.showerror(tr("Kunde inte importera"), str(error), parent=dialog)
                return
            dialog.destroy()

        button = self.transfer_footer(dialog, form, tr("Importera"), run_import)

        def update(*_):
            button.state(["!disabled"] if any(var.get() for var in chosen.values()) else ["disabled"])

        for variable in chosen.values():
            variable.trace_add("write", update)
        update()
        self.show_transfer_dialog(dialog)
        return dialog

    def apply_import(self, bundle, parts, *, replace_existing=False):
        book_dir = (self.settings.parent / "workbooks").resolve()
        result, outcome = transfer.merge(
            self.installation(), bundle, parts, replace_existing=replace_existing, book_dir=book_dir,
        )
        transfer.write_files(outcome)
        if result.quick_actions != self.quick_actions:
            save_actions(self.quick_actions_path, result.quick_actions)
            self.quick_actions = result.quick_actions
        self.update_settings(
            result.hosts, result.books, result.folders, result.folder_auth, assignments=result.assignments,
            order=result.order, expectations=result.expectations, book_categories=result.book_categories,
            item_icon_choices=result.item_icons,
        )
        for name in outcome.pictures:
            self.icons.forget(name)
        self.refresh_hosts()
        self.preview_book = None
        self.refresh_books(next(iter(outcome.book_files), None))
        self.refresh_quick_actions(self.selected_quick_index(), preserve_values=True)
        self.update_category_choices()
        lines = outcome.summary()
        self.status.set(tr("Importen klar. ") + "; ".join(lines) + "." if lines else tr("Inget att importera."))
        return outcome
