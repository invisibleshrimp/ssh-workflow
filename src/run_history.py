"""Earlier runs: saved after each run, shown again in the Resultat tab, and exported to CSV or text.

Each run is one JSON file in the folder ``history`` next to settings.json. ``index.json`` lists them,
newest first, so the picker does not have to read every output. Only the newest runs are kept.
"""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

from i18n import english, tr
import dialogs
from theme import SECONDARY, px
from ui_actions import MenuCombobox, Tooltip

KEEP = 30
MAX_OUTPUT = 5_000_000
HISTORY_OUTPUT_MISSING = "Utskrift saknas i historiken"
HISTORY_OUTPUT_PARTIAL = "Utskriften är avkortad i historiken"
FILE_NAME = re.compile(r"\d{8}-\d{6}-\d{6}\.json")
MONTHS = ("jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec")


class RunHistory:
    def __init__(self, folder: Path):
        self.folder = folder
        self.index_file = folder / "index.json"

    def entries(self):
        try:
            data = json.loads(self.index_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [entry for entry in data if isinstance(entry, dict) and FILE_NAME.fullmatch(str(entry.get("file", "")))
                and (self.folder / entry["file"]).is_file()]

    def save(self, record):
        self.folder.mkdir(parents=True, exist_ok=True)
        started = datetime.fromisoformat(record["started"])
        name = started.strftime("%Y%m%d-%H%M%S-%f") + ".json"
        (self.folder / name).write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        entry = {key: record[key] for key in ("started", "title", "failed", "total")}
        entry["file"] = name
        entries = [entry] + [item for item in self.entries() if item["file"] != name]
        for old in entries[KEEP:]:
            (self.folder / old["file"]).unlink(missing_ok=True)
        self.write_index(entries[:KEEP])
        return entry

    def write_index(self, entries):
        self.index_file.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")

    def load(self, entry):
        record = json.loads((self.folder / entry["file"]).read_text(encoding="utf-8"))
        if not isinstance(record, dict) or not isinstance(record.get("rows"), list):
            raise ValueError(tr("Körningen i historiken kunde inte läsas."))
        return record

    def clear(self):
        """Delete the saved runs (only the app's own files in the history folder)."""
        removed = 0
        for entry in self.entries():
            (self.folder / entry["file"]).unlink(missing_ok=True)
            removed += 1
        for path in self.folder.glob("*.json") if self.folder.is_dir() else ():
            if FILE_NAME.fullmatch(path.name):
                path.unlink(missing_ok=True)
        if self.index_file.exists():
            self.write_index([])
        return removed


def entry_result(entry):
    failed, total = entry.get("failed", 0), entry.get("total", 0)
    return tr("{0} av {1} fel", failed, total) if failed else tr("{0} godkända", total)


def entry_label(entry):
    """The run as the drop-down list names it: when, what and how it went."""
    started = datetime.fromisoformat(entry["started"])
    when = f"{started.day} {tr(MONTHS[started.month - 1])} {started:%H:%M:%S}"
    return f"{when} · {entry['title']} · {entry_result(entry)}"


def short_label(entry):
    """The run as the closed picker shows it: when and how it went; the list has the whole name."""
    started = datetime.fromisoformat(entry["started"])
    return f"{started.day} {tr(MONTHS[started.month - 1])} {started:%H:%M:%S} · {entry_result(entry)}"


def history_status(value):
    value = str(value)
    for label in ("Godkänd", "Avvikelse", "Hittades", "Hittades inte", "Avbruten", "SSH-fel"):
        if value in (label, english(label)):
            return tr(label)
    for prefix in ("Slutkod ", "Exit code "):
        if value.startswith(prefix):
            return tr("Slutkod {0}", value[len(prefix):])
    return value


class HistoryMixin:
    """The run picker and export in the Resultat tab. Mixed into App; uses its state through self."""

    def build_history_controls(self, header, before):
        self.history = RunHistory(self.settings.with_name("history"))
        self.history_output_notes = {}
        self.export_button = ttk.Button(
            header, image=self.button_icon("arrow_down", SECONDARY), text=tr("Exportera…"), compound="left",
            command=self.export_results, state="disabled", style="Compact.TButton",
        )
        self.export_button.pack(side="right", padx=(0, px(6)), before=before)
        Tooltip(self.export_button, tr("Spara körningen som visas som CSV (för Excel) eller som text."))
        self.history_choice = MenuCombobox(header, state="readonly", width=22, style="Category.TCombobox")
        self.history_choice.configure(postcommand=self.update_history_choices)
        self.history_choice.bind("<<ComboboxSelected>>", lambda _event: self.show_history_choice())
        self.history_choice.pack(side="right", padx=(0, px(10)), before=before)
        Tooltip(self.history_choice, lambda: self.history_tip())
        self.history_labels = {}
        self.run_title = ""
        self.run_started = None
        self.update_history_choices()
        self.history_choice.set(tr("Tidigare körningar") if self.history_labels else tr("Ingen tidigare körning"))

    def update_history_choices(self):
        entries = self.history.entries()
        self.history_labels = {entry_label(entry): entry for entry in entries}
        self.history_choice.configure(values=list(self.history_labels))
        # The closed picker shows the short name; both names find the run.
        self.history_short = {short_label(entry): entry for entry in reversed(entries)}

    def shown_history_entry(self):
        value = self.history_choice.get()
        return self.history_labels.get(value) or self.history_short.get(value)

    def history_tip(self):
        entry = self.shown_history_entry()
        about = f"{entry_label(entry)}\n\n" if entry else ""
        return tr("{0}Visa en tidigare körning. De {1} senaste körningarna sparas.", about, KEEP)

    def show_history_entry(self, entry):
        self.history_choice.set(short_label(entry))

    def set_history_busy(self, busy):
        if busy:
            self.history_choice.set(tr("Pågående körning"))
            self.history_choice.state(["disabled"])
        else:
            self.history_choice.state(["!disabled"])

    def remember_run(self, summary):
        """Save the run that just finished, so it can be shown again later."""
        rows = self.result_rows()
        if not rows or self.run_started is None:
            return
        output = self.output.get("1.0", "end-1c")
        record = {
            "started": self.run_started.isoformat(), "finished": datetime.now().isoformat(),
            "title": self.run_title or tr("Körning"), "summary": summary, "column": self.run_list.heading("cell", "text"),
            "planned": self.overview.total, "failed": sum(not row["ok"] for row in rows), "total": len(rows),
            "output": output[:MAX_OUTPUT], "output_truncated": len(output) > MAX_OUTPUT, "rows": rows,
        }
        try:
            entry = self.history.save(record)
        except OSError as error:
            self.status.set(tr("{0} Körningen kunde inte sparas i historiken: {1}", summary, error))
            return
        self.update_history_choices()
        self.show_history_entry(entry)

    def result_rows(self):
        rows = []
        # In run order, also the rows the filter Bara avvikelser och fel hides from the table.
        for row in self.result_sections:
            section = self.result_sections[row]
            if not self.run_list.exists(row):
                continue
            start, end, ok, host_id = section
            tags = self.run_list.item(row, "tags")
            rows.append({
                "server": self.run_list.item(row, "text"), "host_id": host_id,
                "status": self.run_list.set(row, "result"), "time": self.run_list.set(row, "time"),
                "label": self.run_list.set(row, "cell"), "ok": ok,
                "kind": tags[0] if tags else ("ok" if ok else "failed"), "start": str(start), "end": str(end),
                "output_note": self.history_output_notes.get(row, ""),
            })
        return rows

    def show_history_choice(self):
        entry = self.shown_history_entry()
        if entry is None or self.busy:
            return
        self.show_history_entry(entry)
        try:
            record = self.history.load(entry)
        except (OSError, ValueError) as error:
            raise ValueError(tr("Körningen kunde inte läsas: {0}", error)) from error
        self.show_history_record(record)
        self.status.set(tr("Visar körningen {0}.", entry_label(entry)))

    def show_history_record(self, record):
        self.retry_items.clear()
        self.update_retry_buttons()
        self.run_list.delete(*self.run_list.get_children())
        for row in list(self.result_sections):
            if self.run_list.exists(row):
                self.run_list.delete(row)  # Rows hidden by the filter are not among the children.
        self.result_sections.clear()
        self.history_output_notes.clear()
        self.result_books.clear()
        self.result_tables.reset()
        self.output_tabs.pack_forget()
        self.output_label.pack(side="left", pady=(px(4), px(2)))
        self.show_output_view("raw")
        column = record.get("column")
        self.run_list.heading("cell", text=tr("Åtgärd") if column in ("Åtgärd", english("Åtgärd")) else str(column or "Cell"))
        output = str(record.get("output", ""))
        self.write(self.output, output, clear=True)
        cutoff = self.output.index("end-1c")
        # Older history files used the same limit without recording whether they reached it.
        possibly_truncated = record.get("output_truncated", len(output) >= MAX_OUTPUT)
        cutoff_position = tuple(map(int, cutoff.split(".")))
        self.output.mark_set("history_notice", cutoff)
        self.output.mark_gravity("history_notice", "left")
        notes = []
        for item in record["rows"]:
            try:
                start = self.output.index(item["start"])
                end = self.output.index(item["end"])
                note = ""
                if possibly_truncated and tuple(map(int, item["end"].split("."))) > cutoff_position:
                    if tuple(map(int, item["start"].split("."))) >= cutoff_position:
                        note = HISTORY_OUTPUT_MISSING
                        start = end = self.output.index("history_notice")
                    else:
                        note = HISTORY_OUTPUT_PARTIAL
                        end = self.output.index("history_notice")
                kind = item.get("kind", "ok")
                image = self.deviation_icon if kind == "deviation" else self.result_icons[bool(item["ok"])]
                row = self.run_list.insert(
                    "", "end", text=str(item["server"]), image=image,
                    values=(history_status(item["status"]), item["time"], item["label"], tr(note)), tags=(kind,),
                )
                if note:
                    self.history_output_notes[row] = note
                    notes.append(f"{item['host_id']} · {item['label']} · {tr(note)}")
                if note != HISTORY_OUTPUT_MISSING and kind in ("ok", "failed", "deviation"):
                    self.decorate_section(row, start, end, kind)
                if note == HISTORY_OUTPUT_PARTIAL:
                    end = self.output.index("history_notice")
                self.result_sections[row] = (start, end, bool(item["ok"]), str(item["host_id"]))
            except (KeyError, AttributeError, TypeError, ValueError):
                continue
        columns = ("result", "time", "cell")
        if notes:
            columns += ("history_output",)
            self.write(self.output, tr("\n\n[Historiken innehåller bara början av kommandoutskriften.]\n") + "\n".join(notes))
        elif record.get("output_truncated"):
            self.write(self.output, tr("\n\n[Kommandoutskriften har avkortats i historiken.]\n"))
        self.run_list.configure(displaycolumns=columns)
        if self.run_list.get_children():
            self.results_empty.place_forget()
        else:
            self.results_empty.place(relx=.5, rely=.55, anchor="center")
        self.overview.history(record)
        total = len(record["rows"])
        self.run_summary.set(tr("{0} av {1} slutförda", total, total))
        self.apply_output_filter()
        self.output.yview_moveto(0)

    def export_results(self):
        rows = self.result_rows()
        if not rows:
            raise ValueError(tr("Det finns inget resultat att exportera."))
        shown = self.shown_history_entry()
        title = shown["title"] if shown else (self.run_title or tr("Körning"))
        started = datetime.fromisoformat(shown["started"]) if shown else (self.run_started or datetime.now())
        name = re.sub(r'[<>:"/\\|?*]+', "_", f"{title} {started:%Y-%m-%d %H%M}")
        path = filedialog.asksaveasfilename(
            parent=self.root, title=tr("Exportera resultat"), initialfile=f"{name}.csv", defaultextension=".csv",
            filetypes=[(tr("CSV-fil för Excel"), "*.csv"), (tr("Textfil"), "*.txt")],
        )
        if not path:
            return
        path = Path(path)
        if path.suffix.casefold() == ".txt":
            path.write_text(self.output.get("1.0", "end-1c"), encoding="utf-8")
        else:
            with path.open("w", encoding="utf-8-sig", newline="") as handle:
                # Semicolons, as Excel expects with Swedish regional settings.
                writer = csv.writer(handle, delimiter=";")
                writer.writerow(("Server", tr("Resultat"), tr("Tid"), self.run_list.heading("cell", "text"), tr("Utskrift")))
                for row in rows:
                    text = self.output.get(row["start"], row["end"]).strip()
                    if row["output_note"]:
                        text = "\n".join(part for part in (text, f"[{row['output_note']}.]") if part)
                    writer.writerow((row["host_id"], row["status"], row["time"], row["label"], text))
        self.status.set(tr("Resultatet exporterades till {0}.", path.name))

    def clear_history(self):
        if not self.history.entries():
            self.status.set(tr("Körhistoriken är redan tom."))
            return
        if dialogs.askyesno(
            tr("Rensa körhistoriken"),
            tr("Ta bort alla sparade körningar? Resultatet som visas nu ligger kvar tills du stänger appen."),
            parent=self.root,
        ):
            removed = self.history.clear()
            self.update_history_choices()
            if not self.busy:
                self.history_choice.set(tr("Ingen tidigare körning"))
            self.status.set(tr("Tog bort {0} sparade körningar.", removed))
