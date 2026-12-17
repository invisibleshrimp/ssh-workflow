"""Application preferences and maintenance actions."""
from __future__ import annotations

import os
import sys
import tkinter as tk
from tkinter import ttk

from PIL import ImageEnhance, ImageFilter, ImageGrab, ImageTk

import dialogs
from i18n import tr
from password_generator import CHARACTER_GROUPS, MAX_LENGTH, MIN_LENGTH, SIMILAR, PasswordOptions
from terminal_settings import TerminalSettingsPanel
from theme import ACCENT_TEXT, BACKGROUND, MUTED, SURFACE, center_window, native_window, px
from ui_actions import MenuCombobox, Tooltip


class SettingsDialog:
    def __init__(self, app):
        self.app = app
        root = app.root
        dialog = self.window = tk.Toplevel(root, background=BACKGROUND)
        dialog.withdraw()
        native_window(dialog)
        dialog.title(tr("Inställningar"))
        if root.winfo_viewable():
            dialog.transient(root)
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.resizable(False, False)

        nav = ttk.Frame(dialog, padding=(px(14), px(20)), style="Sidebar.TFrame")
        nav.grid(row=0, column=0, sticky="nsew")
        ttk.Label(
            nav, text=tr("Inställningar"), image=app.icons.get("cog", ACCENT_TEXT), compound="left",
            style="SettingsNav.TLabel",
        ).pack(
            fill="x", padx=px(8), pady=(0, px(18)),
        )
        content = ttk.Frame(dialog, padding=(px(24), px(20)), style="Page.TFrame")
        content.grid(row=0, column=1, sticky="nsew")
        content.columnconfigure(0, weight=1, minsize=px(465))
        content.rowconfigure(0, weight=1)
        dialog.columnconfigure(0, minsize=px(184))
        dialog.columnconfigure(1, weight=1)
        dialog.rowconfigure(0, weight=1)
        self.pages = {}
        self.buttons = {}
        self.page_icons = {}
        for title, icon, fill in (
            (tr("Allmänt"), "cog", self.general),
            ("Terminal", "terminal", self.terminal),
            (tr("Lösenord"), "key", self.passwords),
            (tr("Anslutningar"), "server", self.connections),
            (tr("Data och historik"), "folder", self.data),
        ):
            button = ttk.Button(nav, text=title, compound="left", command=lambda name=title: self.select(name))
            button.pack(fill="x", pady=(0, px(4)))
            self.buttons[title] = button
            self.page_icons[title] = icon
            page = ttk.Frame(content, style="Page.TFrame")
            page.grid(row=0, column=0, sticky="nsew")
            ttk.Label(page, text=title, style="Title.TLabel").pack(anchor="w", pady=(0, px(15)))
            fill(page)
            self.pages[title] = page
        dialog.update_idletasks()
        content.rowconfigure(0, minsize=max(page.winfo_reqheight() for page in self.pages.values()))
        ttk.Button(
            nav, text=tr("Stäng"), image=app.icons.get("close", MUTED), compound="left",
            style="SettingsNav.TButton", command=dialog.destroy,
        ).pack(side="bottom", fill="x", pady=(px(12), 0))
        self.select(tr("Allmänt"))

        backdrop = blur_background(root)
        if backdrop is not None:
            dialog.bind("<Destroy>", lambda event: backdrop.destroy() if event.widget is dialog else None)
        center_window(dialog, root)
        if backdrop is not None:
            backdrop.lift()
        dialog.grab_set()
        self.buttons[tr("Allmänt")].focus_set()

    def select(self, name):
        for title, button in self.buttons.items():
            active = title == name
            if active:
                self.pages[title].grid()
            else:
                self.pages[title].grid_remove()
            button.configure(
                style="SettingsActive.TButton" if active else "SettingsNav.TButton",
                image=self.app.icons.get(self.page_icons[title], ACCENT_TEXT if active else MUTED),
            )
        self.buttons[name].focus_set()

    @staticmethod
    def card(page):
        card = ttk.Frame(page, padding=px(14), style="Card.TFrame")
        card.pack(fill="x", pady=(0, px(10)))
        return card

    def section(self, page, title, icon, description=None):
        card = self.card(page)
        heading = ttk.Frame(card)
        heading.pack(fill="x", pady=(0, px(5)))
        ttk.Label(heading, image=self.app.icons.get(icon, MUTED)).pack(side="left", padx=(0, px(7)))
        ttk.Label(heading, text=title, style="Section.TLabel").pack(side="left")
        if description:
            ttk.Label(card, text=description, style="CardMuted.TLabel", wraplength=px(415), justify="left").pack(
                anchor="w", pady=(0, px(10)),
            )
        return card

    def general(self, page):
        app = self.app
        choices = {"": tr("Senast använda flik"), **app.sidebar_tab_titles}
        languages = {"sv": "Svenska", "en": "English"}

        def preference(title, description, values, current):
            card = self.card(page)
            card.columnconfigure(0, weight=1)
            ttk.Label(card, text=title, style="Section.TLabel").grid(row=0, column=0, sticky="w")
            ttk.Label(card, text=description, style="CardMuted.TLabel", wraplength=px(235), justify="left").grid(
                row=1, column=0, sticky="w", pady=(px(3), 0),
            )
            combo = MenuCombobox(card, values=list(values.values()), width=20, state="readonly")
            combo.set(current)
            combo.grid(row=0, column=1, rowspan=2, sticky="e", padx=(px(12), 0))
            return combo

        language = preference(tr("Språk"), tr("Språkbytet gäller efter omstart."),
                              languages, languages[app.preferred_language])
        startup = preference(tr("Flik vid start"), tr("Välj vilken flik i sidopanelen som öppnas när appen startar."),
                             choices, choices.get(app.startup_sidebar_tab, choices[""]))
        actions = ttk.Frame(page, style="Page.TFrame")
        actions.pack(side="bottom", fill="x", pady=(px(12), 0))
        status = ttk.Label(actions, style="Context.TLabel")
        status.pack(side="left")

        def save():
            app.preferred_language = next(key for key, label in languages.items() if label == language.get())
            app.startup_sidebar_tab = next(key for key, label in choices.items() if label == startup.get())
            app.save_window_state()
            status.configure(text=tr("Sparat. Ändringarna gäller nästa gång appen startar."))

        ttk.Button(actions, text=tr("Spara"), style="Compact.Primary.TButton", command=save).pack(side="right")

    def terminal(self, page):
        ttk.Label(page, text=tr("Inställningarna gäller alla terminaler, även de som redan är öppna."),
                  style="Context.TLabel", wraplength=px(450), justify="left").pack(anchor="w", pady=(0, px(10)))
        TerminalSettingsPanel(
            page, self.app.terminal_settings, self.app.save_terminal_settings,
            save_message=tr("Terminalinställningarna sparades."),
        ).pack(fill="both", expand=True)

    def passwords(self, page):
        card = self.card(page)
        length_row = ttk.Frame(card)
        length_row.pack(fill="x")
        ttk.Label(length_row, text=tr("Lösenordslängd"), style="Section.TLabel").pack(side="left")
        length = tk.StringVar(page, value=str(self.app.password_options.length))
        increase = ttk.Button(length_row, text="+", width=2, style="Step.TButton", command=lambda: step(1))
        increase.pack(side="right")
        entry = ttk.Spinbox(length_row, from_=MIN_LENGTH, to=MAX_LENGTH, textvariable=length,
                            width=5, justify="center", style="Length.TSpinbox")
        entry.pack(side="right", padx=px(5))
        decrease = ttk.Button(length_row, text="−", width=2, style="Step.TButton", command=lambda: step(-1))
        decrease.pack(side="right")
        Tooltip(decrease, tr("Minska längden"))
        Tooltip(increase, tr("Öka längden"))
        ttk.Label(length_row, text=tr("{0}–{1} tecken", MIN_LENGTH, MAX_LENGTH),
                  style="CardMuted.TLabel").pack(side="right", padx=px(14))

        def step(delta):
            try:
                current = int(length.get())
            except ValueError:
                current = self.app.password_options.length
            length.set(str(max(MIN_LENGTH, min(MAX_LENGTH, current + delta))))

        entry.bind("<Up>", lambda _: step(1) or "break")
        entry.bind("<Down>", lambda _: step(-1) or "break")
        entry.bind("<Return>", lambda _: save() or "break")
        card = self.section(page, tr("Teckentyper"), "key")
        examples = {"uppercase": "ABC", "lowercase": "abc", "digits": "0–9"}
        labels = [
            (name, f"{tr(label)} ({examples.get(name, chars)})") for name, label, chars in CHARACTER_GROUPS
        ] + [
            ("no_duplicates", tr("Uteslut dubbletter")),
            ("exclude_similar", tr("Uteslut liknande tecken ({0})", SIMILAR)),
            ("require_each", tr("Minst ett tecken från varje vald typ")),
        ]
        options = {}
        for name, label in labels:
            if name == "no_duplicates":
                card = self.section(page, tr("Regler"), "check")
            variable = options[name] = tk.BooleanVar(page, value=getattr(self.app.password_options, name))
            ttk.Checkbutton(card, text=label, variable=variable).pack(anchor="w", pady=px(2))

        actions = ttk.Frame(page, style="Page.TFrame")
        actions.pack(side="bottom", fill="x", pady=(px(12), 0))
        status = ttk.Label(page, style="Context.TLabel", wraplength=px(440), justify="left")
        status.pack(anchor="w")

        def current_length():
            try:
                return int(length.get())
            except ValueError:
                return None

        def update(*_):
            count = current_length()
            decrease.configure(state="disabled" if count is not None and count <= MIN_LENGTH else "normal")
            increase.configure(state="disabled" if count is not None and count >= MAX_LENGTH else "normal")
            try:
                preferences(count).character_groups()
            except ValueError as error:
                status.configure(text=str(error), style="ContextWarn.TLabel")
            else:
                status.configure(text="", style="Context.TLabel")

        def preferences(count):
            if count is None:
                raise ValueError(tr("Välj en lösenordslängd mellan {0} och {1}.", MIN_LENGTH, MAX_LENGTH))
            return PasswordOptions(length=count, **{k: v.get() for k, v in options.items()})

        for variable in (length, *options.values()):
            variable.trace_add("write", update)
        update()

        def reset():
            defaults = PasswordOptions()
            length.set(str(defaults.length))
            for name, variable in options.items():
                variable.set(getattr(defaults, name))
            status.configure(text="")

        def save():
            try:
                self.app.save_password_options(preferences(current_length()))
            except (OSError, ValueError) as error:
                status.configure(text=str(error), style="ContextWarn.TLabel")
            else:
                status.configure(text=tr("Lösenordsinställningarna sparades."), style="Context.TLabel")

        ttk.Button(actions, text=tr("Återställ standard"), style="Ghost.TButton", command=reset).pack(side="left")
        ttk.Button(actions, text=tr("Spara"), style="Compact.Primary.TButton", command=save).pack(side="right")

    def connections(self, page):
        winscp = self.section(page, "WinSCP", "external")
        path_well = ttk.Frame(winscp, padding=(px(9), px(7)), style="DialogWell.TFrame")
        path_well.pack(fill="x", pady=(0, px(9)))
        executable = ttk.Label(path_well, style="SettingsPath.TLabel", wraplength=px(410), justify="left")
        executable.pack(anchor="w")

        def show_path():
            path = self.app.winscp_executable
            executable.configure(text=str(path) if path else tr("Inget program valt"))

        def choose():
            try:
                self.app.select_winscp_executable(parent=self.window)
            except ValueError as error:
                dialogs.showerror(tr("Kunde inte välja WinSCP"), str(error), parent=self.window)
                self.window.grab_set()
            show_path()

        show_path()
        ttk.Button(winscp, text=tr("Välj WinSCP-program…"), command=choose).pack(anchor="w")
        held = self.section(page, tr("Hållna anslutningar"), "server",
                            tr("Stäng SSH-anslutningar som appen håller öppna för återanvändning."))
        ttk.Button(held, text=tr("Koppla från alla hållna anslutningar"),
                   command=lambda: self.run(self.app.disconnect_all_held)).pack(anchor="w")

    def data(self, page):
        installation = self.section(page, tr("Flytta installationen"), "package",
                                    tr("Flytta servrar, arbetsböcker och snabbåtgärder."))
        transfer = ttk.Frame(installation)
        transfer.pack(anchor="w")
        ttk.Button(transfer, text=tr("Exportera installation…"),
                   command=lambda: self.run(self.app.export_installation)).pack(side="left")
        ttk.Button(transfer, text=tr("Importera installation…"),
                   command=lambda: self.run(self.app.import_installation)).pack(side="left", padx=(px(6), 0))
        local = self.section(page, tr("Lokala appdata"), "folder",
                             tr("Öppna mappen med inställningar, importerade arbetsböcker och sparade körningar."))
        actions = ttk.Frame(local)
        actions.pack(anchor="w")
        ttk.Button(actions, text=tr("Öppna datamappen"), command=self.open_data_folder).pack(side="left")
        ttk.Button(actions, text=tr("Rensa körhistoriken…"), style="Danger.TButton",
                   command=lambda: self.run(self.app.clear_history)).pack(side="left", padx=(px(6), 0))

    def open_data_folder(self):
        directory = self.app.settings.parent
        try:
            directory.mkdir(parents=True, exist_ok=True)
            os.startfile(directory)
        except OSError as error:
            dialogs.showerror(tr("Kunde inte öppna datamappen"), str(error), parent=self.window)
            self.window.grab_set()

    def run(self, action):
        self.window.destroy()
        action()


def blur_background(root):
    """Cover the app client area with a lightly blurred, in-memory copy of that window."""
    if sys.platform != "win32" or not root.winfo_viewable():
        return None
    try:
        image = ImageGrab.grab(window=root.winfo_id())
    except (OSError, TypeError):
        return None
    if image.size != (root.winfo_width(), root.winfo_height()):
        return None
    image = image.filter(ImageFilter.GaussianBlur(px(3)))
    photo = ImageTk.PhotoImage(ImageEnhance.Brightness(image).enhance(0.78), master=root)
    backdrop = tk.Label(root, image=photo, background=SURFACE, borderwidth=0, highlightthickness=0, takefocus=False)
    backdrop.image = photo
    backdrop.place(x=0, y=0, relwidth=1, relheight=1)
    return backdrop
