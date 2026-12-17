"""Server assignments, copy/paste of servers, output rules and categories for workbooks."""
from __future__ import annotations

from i18n import tr

import categories
from assign_dialog import AssignDialog
from assignments import describe as describe_targets, resolve as resolve_targets
from command_cards import cell_title
from expect_dialog import ExpectDialog
from ssh_core import load_checks


class WorkbookTargetsMixin:
    """Server assignments, copy/paste of servers, output rules and categories for workbooks. Mixed into App; uses its state through self."""

    def target_summary(self, targets):
        hosts = resolve_targets(targets, self.hosts, self.host_rows)
        label = describe_targets(targets, self.host_rows, limit=2)
        tip = "\n".join(hosts[:15]) + ("\n…" if len(hosts) > 15 else "") if hosts else tr("Inga servrar hittades.")
        return label, tip, len(hosts)

    def assignment_info(self):
        """Per cell: (source, label, tooltip, changed) where source is 'cell', 'book' or None."""
        if not self.preview_book:
            return {}
        book_targets = self.assignments.book_targets(self.preview_book)
        cells = self.assignments.cell_targets(self.preview_book, self.checks)
        info = {}
        for check in self.checks:
            if check.number in cells:
                targets, changed = cells[check.number]
                info[check.number] = ("cell", *self.target_summary(targets), changed)
            elif book_targets:
                info[check.number] = ("book", *self.target_summary(book_targets), False)
            else:
                info[check.number] = (None, "", "", 0, False)
        return info

    def assign_book(self):
        book = self.selected_book() or self.preview_book
        if book is None:
            raise ValueError(tr("Välj en arbetsbok."))

        def save(targets):
            self.update_settings(self.hosts, self.books, assignments=self.assignments.with_book(book, targets))
            self.refresh_commands()
            self.update_breadcrumb()
            self.status.set(
                tr("Servrar tilldelades {0}.", book.stem) if targets else tr("Tilldelningen för {0} togs bort.", book.stem)
            )

        AssignDialog(
            self, tr("Servrar för arbetsboken"),
            tr("{0}\nCeller utan egna servrar körs mot de här. Värdregler (#@) i cellerna filtrerar fortfarande.", book.stem),
            self.assignments.book_targets(book), save,
        )

    def cell_targets_for(self, number):
        """The servers a cell runs against: its own, otherwise its workbook's (empty means the sidebar selection)."""
        if not self.preview_book:
            return ()
        own = self.assignments.cell_targets(self.preview_book, self.checks).get(number)
        return own[0] if own else self.assignments.book_targets(self.preview_book)

    def copy_targets(self, targets):
        self.copied_targets = tuple(targets)
        count = len(resolve_targets(targets, self.hosts, self.host_rows))
        self.status.set(
            tr("Kopierade {0} servrar ({1}). Högerklicka på en cell eller arbetsbok och välj Klistra in servrar.", count, describe_targets(targets, self.host_rows, limit=3))
        )

    def paste_label(self):
        if not self.copied_targets:
            return tr("Klistra in servrar")
        return tr("Klistra in servrar ({0})", describe_targets(self.copied_targets, self.host_rows, limit=2))

    def paste_targets_to_cell(self, number):
        book = self.preview_book
        if book is None or not self.copied_targets:
            return
        checks = load_checks(book)
        check = next((item for item in checks if item.number == number), None)
        shown = next((item for item in self.checks if item.number == number), None)
        if check is None or check != shown:
            self.show_book(reload=True)
            raise ValueError(tr("Arbetsboken har ändrats. Välj cellen igen."))
        self.checks = checks
        self.update_settings(
            self.hosts, self.books, assignments=self.assignments.with_cell(book, check, checks, self.copied_targets),
        )
        self.refresh_commands()
        self.status.set(tr("Klistrade in servrar på cell {0}.", number))

    def paste_targets_to_book(self, book):
        if not self.copied_targets:
            return
        self.update_settings(self.hosts, self.books, assignments=self.assignments.with_book(book, self.copied_targets))
        self.refresh_commands()
        self.update_breadcrumb()
        self.status.set(tr("Klistrade in servrar på {0}.", book.stem))

    def edit_rules(self, number):
        book = self.preview_book
        if book is None:
            raise ValueError(tr("Välj en arbetsbok."))
        checks = load_checks(book)
        check = next((item for item in checks if item.number == number), None)
        shown = next((item for item in self.checks if item.number == number), None)
        if check is None or check != shown:
            self.show_book(reload=True)
            raise ValueError(tr("Arbetsboken har ändrats. Välj cellen igen."))
        fail, require, _changed = self.expectations.for_cells(book, checks).get(number, ((), (), False))
        latest = next((run.output for run in reversed(self.recent_runs.get((book, check), ())) if run.output), "")

        def save(new_fail, new_require):
            self.checks = checks
            self.update_settings(
                self.hosts, self.books,
                expectations=self.expectations.with_cell(book, check, checks, new_fail, new_require),
            )
            self.refresh_commands()
            self.status.set(
                tr("Förväntat resultat sparades för cell {0}.", number) if new_fail or new_require
                else tr("Cell {0} bedöms bara på slutkoden.", number)
            )

        ExpectDialog(
            self.root, tr("Förväntat resultat för cell {0}", number), f"{book.stem} · {cell_title(check)[0]}",
            fail, require, save, sample=latest,
        )

    def assign_cell(self, number):
        book = self.preview_book
        if book is None:
            raise ValueError(tr("Välj en arbetsbok."))
        checks = load_checks(book)
        check = next((item for item in checks if item.number == number), None)
        shown = next((item for item in self.checks if item.number == number), None)
        if check is None or check != shown:
            self.show_book(reload=True)
            raise ValueError(tr("Arbetsboken har ändrats. Välj cellen igen."))
        current = self.assignments.cell_targets(book, checks).get(number, ((), False))[0]
        book_targets = self.assignments.book_targets(book)

        def save(targets):
            self.checks = checks
            self.update_settings(
                self.hosts, self.books, assignments=self.assignments.with_cell(book, check, checks, targets),
            )
            self.refresh_commands()
            self.status.set(tr("Servrar tilldelades cell {0}.", number) if targets else tr("Cell {0} följer arbetsboken.", number))

        note = ""
        if check.selectors:
            note = tr("Cellen har även en värdregel (#@) som filtrerar servrarna: ") + " @ ".join(check.selectors)
        AssignDialog(
            self, tr("Servrar för cell {0}", number), f"{book.stem} · {cell_title(check)[0]}",
            current, save, note=note,
            fallback=tr("arbetsbokens servrar används") if book_targets else tr("valda servrar i sidopanelen används"),
        )

    def all_categories(self):
        return {name for name in self.book_categories.values() if name} | {
            action.category for action in self.quick_actions if action.category
        }

    def update_category_choices(self):
        names = sorted(self.all_categories(), key=str.casefold)
        self.category_choices = [categories.ALL, *names, categories.NONE]
        labels = list(names)
        for key, index in ((categories.ALL, 0), (categories.NONE, len(labels) + 1)):
            label = tr(key)
            while label in labels:
                label += " ·"
            labels.insert(index, label)
        self.category_picker.configure(values=labels)
        current = self.category_filter.get()
        self.category_picker.current(self.category_choices.index(current) if current in self.category_choices else 0)

    def select_category(self, _event):
        index = self.category_picker.current()
        if index >= 0:
            self.category_filter.set(self.category_choices[index])
            self.category_changed()

    def category_changed(self):
        if self.category_filter.get() not in (categories.ALL, categories.NONE, *self.all_categories()):
            self.category_filter.set(categories.ALL)
        self.update_category_choices()
        selected = self.selected_book()
        self.refresh_books(selected)
        self.refresh_quick_actions(self.selected_quick_index())
        self.update_sidebar_tab_titles()

    def set_book_category(self, book):
        name = categories.ask_category(
            self.root, tr("Arbetsbok: {0}", book.stem), self.book_categories.get(str(book), ""), self.all_categories(),
        )
        if name is None:
            return
        self.update_settings(self.hosts, self.books, book_categories={**self.book_categories, str(book): name})
        self.category_changed()
        self.status.set(tr("{0} har kategorin {1}.", book.stem, name) if name else tr("{0} har ingen kategori.", book.stem))
