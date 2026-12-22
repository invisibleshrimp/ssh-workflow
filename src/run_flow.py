"""Planning runs, the worker thread that executes cells, and login prompts during runs."""
from __future__ import annotations

import re
import shlex
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from time import perf_counter

import paramiko

from i18n import tr
import dialogs
import workbook_dates
from assignments import resolve as resolve_targets
from credentials import target_name
from expectations import evaluate as evaluate_rules
from result_tables import OutputTable, parse_mysql_tables
from ssh_core import Check, load_checks, route
from ssh_session import ConnectionCancelled
from theme import px
from ui_actions import ask_secret


def book_label(book):
    """The workbook in front of a cell's name in the output, for runs over several workbooks."""
    return f"{book.stem}: "


@dataclass(frozen=True)
class CheckRun:
    book: Path | None
    check: Check
    host_id: str
    ok: bool
    elapsed_ms: int
    preview: str
    status: str
    address: str = ""
    output: str = ""
    action: str = ""
    tables: tuple[OutputTable, ...] = ()


class RunMixin:
    """Planning runs, the worker thread that executes cells, and login prompts during runs. Mixed into App; uses its state through self."""

    def run(self, mode):
        if self.busy:
            return
        selected = self.selected_hosts()
        if not selected and not self.assignments.items:
            raise ValueError(tr("Välj minst en server."))
        if mode == "suite":
            sources = [(book, load_checks(book)) for book, included in self.books.items() if included]
            if not sources:
                raise ValueError(tr("Lägg till minst en arbetsbok i testsviten."))
        else:
            book = self.selected_book()
            if book is None:
                raise ValueError(tr("Välj en arbetsbok."))
            checks = load_checks(book)
            if mode == "cell":
                previewed = self.commands.selected
                if previewed is None:
                    raise ValueError(tr("Välj en cell."))
                checks = [check for check in checks if check == previewed]
                if not checks:
                    self.show_book(reload=True)
                    raise ValueError(tr("Arbetsboken har ändrats. Välj cellen igen."))
            sources = [(book, checks)]

        plan = []
        unmatched = []
        unsupported = []
        # Untitled cells are named by their place among the runnable cells, as on the cards.
        self.cell_positions = {}
        rules = {}
        needs_selection = False
        for book, checks in sources:
            # A cell's own servers win, then the workbook's, then the sidebar selection.
            book_targets = self.assignments.book_targets(book)
            all_checks = load_checks(book) if mode == "cell" else checks
            self.cell_positions.update(((book, check.number), place) for place, check in enumerate(all_checks, 1))
            cell_targets = self.assignments.cell_targets(book, all_checks)
            for number, (fail, require, _changed) in self.expectations.for_cells(book, all_checks).items():
                rules[(book, number)] = (fail, require)
            for check in checks:
                if check.unsupported:
                    # A cell the app cannot run is skipped (and shown as skipped) instead of stopping the rest.
                    if mode == "cell":
                        raise ValueError(f"{self.cell_label(book, check)}: {check.unsupported}")
                    unsupported.append((book, check))
                    continue
                targets = cell_targets.get(check.number, (book_targets, False))[0] or book_targets
                if targets:
                    candidates = resolve_targets(targets, self.hosts, self.host_rows)
                else:
                    candidates = list(selected)
                    needs_selection |= not selected
                matches = [host_id for host_id in candidates if check.matches(host_id)]
                if matches:
                    plan.extend((book, check, host_id) for host_id in matches)
                else:
                    unmatched.append(f"{book_label(book)}{self.cell_label(book, check)}")
        if not plan:
            if unsupported and not unmatched and not needs_selection:
                raise ValueError(tr("Arbetsboken har inga celler som appen kan köra. ") + unsupported[0][1].unsupported)
            if needs_selection:
                raise ValueError(tr("Välj minst en server, eller tilldela servrar till arbetsboken."))
            raise ValueError(tr("Ingen vald eller tilldelad server matchar arbetsbokens värdregler."))
        left_out = []
        if mode == "suite":
            title = tr("Kör alla tester")
        else:
            # Servers switched off under Kör mot are left out of this run only.
            plan, left_out = self.book_left_out(plan, book)
            title = book.stem if mode == "book" else f"{book.stem} · {self.cell_label(book, checks[0])}"

        chains, invalid = {}, {}
        for _, _, host_id in plan:
            if host_id not in chains and host_id not in invalid:
                try:
                    chains[host_id] = route(self.effective_hosts, host_id)
                except ValueError as error:
                    invalid[host_id] = str(error)
        plan = [(book, check, host_id, chains[host_id]) for book, check, host_id in plan if host_id in chains]
        invalid_lines = [f"{host_id} · {error}" for host_id, error in sorted(invalid.items())]
        if not plan:
            raise ValueError(tr("Ingen matchande server har en giltig väg via hoppserver.\n\n") + "\n".join(invalid_lines))

        detail = ""
        if left_out:
            detail += tr("\n\nAvmarkerade för den här körningen:\n") + "\n".join(left_out[:10]) + (
                "\n…" if len(left_out) > 10 else "")
        notice = tr("\n\n{0} celler saknar match bland valda eller tilldelade servrar och hoppas över.", len(unmatched)) if unmatched else ""
        if unsupported:
            notice += tr("\n\n{0} celler stöds inte och hoppas över: ", len(unsupported)) + ", ".join(
                self.cell_label(book, check) for book, check in unsupported[:4]) + (" …" if len(unsupported) > 4 else "")
        if invalid_lines:
            notice += tr("\n\nHoppas över (ogiltig väg via hoppserver):\n") + "\n".join(invalid_lines[:10])
            if len(invalid_lines) > 10:
                notice += tr("\n… och {0} till", len(invalid_lines) - 10)
        dates = workbook_dates.ask_dates(self.root, plan)
        if dates is None:
            return
        detail = workbook_dates.summary(dates) + detail
        if not dialogs.askyesno(
            tr("Bekräfta SSH-körning"),
            self.hidden_notice(plan) + detail + notice, parent=self.root, plan=plan,
            risks={str(book): self.book_risks.get(str(book), "") for book, _, _, _ in plan},
        ):
            return
        skipped = [tr("{0}{1} · hoppades över, cellen stöds inte: {2}", book_label(book), self.cell_label(book, check), check.unsupported)
                   for book, check in unsupported]
        skipped.extend(tr("{0} Hoppades över på grund av ogiltig väg via hoppserver.", line) for line in invalid_lines)
        self.start_run(plan, rules, unmatched=unmatched, title=title, skipped=skipped, dates=dates)

    def hidden_notice(self, plan):
        hidden = set(self.hidden_hosts).intersection(row[2] for row in plan)
        if not hidden:
            return ""
        return tr("Dolda av serversökningen men ingår i körningen ({0})", len(hidden)) + "\n" + "\n".join(sorted(hidden)) + "\n\n"

    def update_retry_buttons(self):
        if self.retry_items:
            self.retry_bar.grid(row=2, column=0, sticky="ew", pady=(0, px(6)))
        else:
            self.retry_bar.grid_remove()
        for kind, button in self.retry_buttons.items():
            count = sum(item[0] == kind for item in self.retry_items)
            if count:
                button.configure(text=tr("Kör om fel ({0})", count) if kind == "failed"
                                 else tr("Kör om avvikelser ({0})", count))
                button.pack(side="left", padx=px(4))
            else:
                button.pack_forget()

    def retry_failed(self, kind):
        if self.busy:
            return
        items = [item for item in self.retry_items if item[0] == kind]
        if not items:
            return
        changed = tr("Kontrollen eller serverprofilen har ändrats. Starta en ny körning.")
        plan, risks, labels, loaded = [], {}, [], {}
        if self.retry_action is None and self.retry_settings != self.workbook_run_settings():
            raise ValueError(changed)
        action = self.retry_action
        options = {}
        if action is not None:
            index = self.selected_quick_index()
            if index is None or index != self.quick_index or self.quick_actions[index] != action:
                raise ValueError(tr("Öppna samma snabbåtgärd och fyll i fälten före omkörning."))
            bound, fields, secrets = self.quick_inputs(action)
            risks[action.title] = action.risk
            labels.append(fields)
            options = dict(action=action.title, empty_is_no_match=action.empty_is_no_match,
                           sensitive_values=secrets, quick_action=action)
        for _, book, check, host, chain in items:
            if host not in self.effective_hosts or route(self.effective_hosts, host) != chain:
                raise ValueError(changed)
            if book is None:
                check = bound
                if not check.matches(host):
                    raise ValueError(changed)
                label = action.title
            else:
                if book not in loaded:
                    loaded[book] = load_checks(book)
                if book not in self.books or check not in loaded[book]:
                    raise ValueError(changed)
                risks[str(book)] = self.book_risks.get(str(book), "")
                label = book_label(book) + self.cell_label(book, check)
            labels.append(f"{host} · {label}")
            plan.append((book, check, host, chain))
        if self.run_dates:
            dates = {(book, m[0]): self.run_dates[book, m[0]] for book, check, _, _ in plan
                     for m in workbook_dates.TOKEN.finditer(check.source)}
            labels.insert(0, workbook_dates.summary(dates))
            options["dates"] = dates
        warning = tr("Redan utförda ändringar kan upprepas. Kontrollera målen före omkörning.")
        if dialogs.askyesno(tr("Bekräfta omkörning"), warning + "\n\n" + self.hidden_notice(plan) + "\n".join(labels),
                            parent=self.root, plan=plan, risks=risks):
            self.start_run(plan, self.run_rules, title=self.run_title, **options)

    def workbook_run_settings(self):
        return self.assignments.dump(), self.expectations.dump(), dict(self.book_risks)

    def start_run(self, plan, rules, *, unmatched=(), action="", empty_is_no_match=False, title="", skipped=(),
                  sensitive_values=(), quick_action=None, dates=None):
        self.run_dates = dates or {}
        self.retry_items = []
        self.retry_action = quick_action
        self.retry_settings = None if quick_action else self.workbook_run_settings()
        self.retry_routes = {host: chain for _, _, host, chain in plan}
        self.update_retry_buttons()
        if quick_action:
            self.used("quick_actions", quick_action.title)
        for book in dict.fromkeys(row[0] for row in plan if row[0]):
            self.used("books", str(book))
        for host in self.retry_routes:
            self.used("hosts", host)
        self.run_rules = rules
        self.run_title = title or action
        self.run_started = datetime.now()
        self.run_activity = ""
        self.stop.clear()
        self.set_busy(True)
        if action:
            self.status.set(tr("Kör {0} …", action))
        self.tabs.select(self.results_tab)
        self.run_list.heading("cell", text=tr("Åtgärd") if action else "Cell")
        self.run_list.configure(displaycolumns=("result", "time", "cell"))
        self.run_list.delete(*self.run_list.get_children())
        self.result_sections.clear()
        self.overview.reset(len(plan), self.run_started)
        self.history_output_notes.clear()
        self.result_books.clear()
        self.section_start = None
        self.host_marks.clear()
        self.results_empty.place_forget()
        self.recent_runs.clear()
        self.run_summary.set(tr("0 av {0} slutförda", len(plan)))
        self.commands.show_results(())
        self.result_tables.reset()
        self.output_tabs.pack_forget()
        self.output_label.pack(side="left", pady=(px(4), px(2)))
        self.show_output_view("raw")
        self.write(self.output, "", clear=True)
        if unmatched or skipped:
            self.write(self.output, "".join(
                tr("{0} · hoppades över, ingen vald eller tilldelad server matchade.\n", cell) for cell in unmatched
            ) + "".join(f"{line}\n" for line in skipped))
        threading.Thread(
            target=self.worker, args=(plan,), kwargs={"action": action, "empty_is_no_match": empty_is_no_match,
                                                     "sensitive_values": sensitive_values},
            daemon=True,
        ).start()

    def run_prompt(self):
        """Credential prompt for workbook runs, called on the worker thread.

        Ask on the GUI thread and remember cancelled prompts for this run.
        """
        cancelled = set()

        def prompt(kind, host, *_details):
            if kind == "trust":
                raise paramiko.SSHException(
                    tr("Värdnyckeln för {0} är okänd. Öppna terminalen och verifiera den först.", host.id)
                )
            key = (kind, target_name(host))
            if key in cancelled:
                return None
            done = threading.Event()
            answer = []
            self.events.put(("prompt", (kind, host, done, answer)))
            while not done.wait(0.1):
                if self.stop.is_set():
                    raise ConnectionCancelled()
            value = answer[0] if answer else None
            if value is None:
                cancelled.add(key)
            return value

        return prompt

    def show_run_prompt(self, kind, host, done, answer):
        value = None
        try:
            if kind == "password":
                value = ask_secret(
                    self.root, tr("SSH-lösenord"), tr("Logga in på {0}", host.id),
                    tr("Ange lösenordet eller engångskoden. Inloggningen hålls öppen och sparas inte."),
                    label=tr("Lösenord eller engångskod"),
                )
            else:
                value = ask_secret(
                    self.root, tr("Nyckelns lösenfras"), tr("Lås upp nyckeln för {0}", host.id),
                    tr("Lösenfrasen används bara för den här inloggningen och sparas inte."), label=tr("Lösenfras"),
                )
        finally:
            answer.append(value)
            done.set()

    def worker(self, plan, *, action="", empty_is_no_match=False, sensitive_values=()):
        failures = 0
        completed = 0
        prompt = self.run_prompt()
        secrets = {form for value in sensitive_values if value for form in (value, shlex.quote(value))}
        pattern = re.compile("|".join(map(re.escape, sorted(secrets, key=len, reverse=True)))) if secrets else None
        several_books = len({book for book, _check, _host, _chain in plan}) > 1
        try:
            for book, check, host_id, chain in plan:
                if self.stop.is_set():
                    break
                # Header: the server first, then what ran on it (and the workbook when several run).
                server = host_id.rsplit("/", 1)[-1]
                if book is None:
                    label = f"{server} · {action}"
                else:
                    label = f"{server} · {self.cell_label(book, check)}"
                    if several_books:
                        label += f" · {book.stem}"
                activity = action if book is None else f"{book.stem} · {self.cell_label(book, check)}"
                self.events.put(("run_start", (f"\n{label}\n", f"{host_id} · {activity}")))
                started = perf_counter()
                try:
                    result = self.ssh.run(chain, workbook_dates.bind_dates(book, check, self.run_dates), prompt)
                    ok = result.returncode == 0
                    status = tr("Godkänd") if ok else tr("Slutkod {0}", result.returncode)
                    output = f"{result.stdout}{result.stderr}"
                    if pattern:
                        output = pattern.sub("••••••", output)
                    if ok and empty_is_no_match:
                        if output.strip():
                            status = tr("Hittades")
                        else:
                            status = tr("Hittades inte")
                            output = tr("Åtgärden gav ingen utskrift.\n")
                    problems = []
                    if ok and (book, check.number) in self.run_rules:
                        # The script succeeded, but its output must also pass the cell's rules.
                        problems = evaluate_rules(self.clean_output(output), *self.run_rules[(book, check.number)])
                        if problems:
                            ok, status = False, tr("Avvikelse")
                    notes = "".join(tr("Avvikelse: {0}\n", problem) for problem in problems)
                    self.events.put(("result", tr("{0}\nSlutkod {1}\n{2}", output, result.returncode, notes)))
                    if problems:
                        output = tr("Avvikelse: ") + "; ".join(problems) + "\n" + output
                except ConnectionCancelled:
                    ok, status, output = False, tr("Avbruten"), tr("Inloggningen avbröts.")
                    self.events.put(("result", f"{output}\n"))
                except (OSError, EOFError, ValueError, paramiko.SSHException) as error:
                    ok, status, output = False, tr("SSH-fel"), str(error)
                    if pattern:
                        output = pattern.sub("••••••", output)
                    self.events.put(("result", f"{output}\n"))
                elapsed_ms = round((perf_counter() - started) * 1000)
                failures += not ok
                completed += 1
                preview = next((line.strip() for line in output.splitlines() if line.strip()), status)
                clean_output = self.clean_output(output)
                run = CheckRun(
                    book, check, host_id, ok, elapsed_ms, self.clean_output(preview)[:250], status, chain[-1].address,
                    clean_output[:200_000], action, parse_mysql_tables(clean_output) if action else (),
                )
                self.events.put(("check_run", (run, completed, len(plan))))
        finally:
            kind = tr("serverkörningar") if action else tr("cellkörningar")
            self.events.put(("done", tr("Slutförde {0} av {1} {2}. {3} misslyckades.", completed, len(plan), kind, failures)))

    def request_stop(self):
        self.stop.set()
        for button in (self.stop_run, self.quick_stop):
            button.configure(state="disabled")
        self.show_run_activity()

    def show_run_activity(self):
        prefix = tr("Stoppar efter") if self.stop.is_set() else tr("Kör")
        self.status.set(f"{prefix} {self.run_activity}" if self.run_activity else f"{prefix} …")
