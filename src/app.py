from __future__ import annotations

import os
import queue
import re
import threading
import tkinter as tk
from collections import defaultdict
from dataclasses import asdict, replace
from pathlib import Path
from time import perf_counter
from tkinter import filedialog, font, ttk

from i18n import tr
from palette import palette
from favorites import FavoritesMixin
from user_guide import UserGuide
from run_review import Overview, RISKS, risk_name
import dialogs
import categories
import i18n
import item_icons
import window_state
from book_pills import BookPillsMixin
from assignments import describe as describe_targets, load_assignments, resolve as resolve_targets
from command_cards import CommandCards, cell_title
from credentials import CredentialStore, target_name
from expectations import load_rules
from host_dialogs import HostDialogsMixin
from host_tree import CONNECTION_STATES, effective_host, server_icons, server_rows
from icons import icon_set, set_user_icon_dir
from password_generator import PasswordOptions
from quick_actions import load_actions, save_actions
from quick_actions_view import QuickActionsMixin
from result_tables import ResultTables
from run_flow import CheckRun, RunMixin  # noqa: F401 - CheckRun stays importable from app
from run_history import HISTORY_OUTPUT_MISSING, HistoryMixin
from sftp_view import SFTPView
from settings_dialog import SettingsDialog
from shortcuts import ShortcutsMixin
from ssh_core import dump_order, load_checks, load_description, load_order, load_settings, parse_checks, route, save_settings
from ssh_session import SSH
import terminal_pane
import terminal_settings
from terminal_pane import TerminalPane
from theme import (
    ACCENT_TEXT, ALTERNATE, CONNECTING, DIM, DISCONNECTED, ERROR, ERROR_TEXT, FAINT, FONT, MONO, MUTED, ON_ACCENT,
    SECONDARY, SELECTED, SELECT_TEXT, SEMIBOLD_MONO, SEPARATOR, SIDEBAR_HOVER, SMALL_FONT, SMALL_SEMIBOLD, SUCCESS, TEXT,
    TITLE_FONT,
    WARNING, WELL, apply_theme, enable_windows_dpi, make_book_icons, make_copy_icon, make_mark, px, sidebar_icons,
)
from tree_drag import TreeDrag
from tree_marks import TreeMarks
from transfer_dialogs import TransferMixin
from tree_moves import TreeMovesMixin
from ui_actions import (
    MenuCombobox, Tooltip, TreeFit, TreeHover, TreeTooltip, ask_ssh_prompt, bind_row_menu, context_menu, copy_name,
    fit_label, fit_text, popup_menu,
)
from winscp import WinSCPSession
from workbook_editor import WorkbookEditor
from workbook_targets import WorkbookTargetsMixin
from workspace_tabs import WorkspaceNotebook


SEARCH_HINTS = {
    "hosts": "Sök servrar och adresser…",
    "books": "Sök arbetsböcker och celler…",
    "quick_actions": "Sök snabbåtgärder…",
}

def book_name(book):
    """A workbook's name as the app shows it: without .sshbook."""
    return book.stem if book.suffix.casefold() == ".sshbook" else book.name


class App(
    HostDialogsMixin, QuickActionsMixin, RunMixin, WorkbookTargetsMixin, TreeMovesMixin, BookPillsMixin,
    HistoryMixin, ShortcutsMixin, TransferMixin, FavoritesMixin,
):
    def __init__(self, root, settings):
        self.root = root
        self.settings = settings
        self.window_file = settings.with_name("window.json")
        self.saved_window = window_state.load(self.window_file)
        self.hidden_hosts = ()
        self.load_shortcuts()
        self.retry_items = []
        self.password_options = PasswordOptions.from_data(self.saved_window.get("password_generator"))
        self.preferred_language = "en" if self.saved_window.get("language") == "en" else "sv"
        self.ui_language = self.preferred_language
        i18n.set_language(self.ui_language)
        startup_tab = self.saved_window.get("startup_sidebar_tab")
        self.startup_sidebar_tab = startup_tab if isinstance(startup_tab, str) and startup_tab in SEARCH_HINTS else ""
        self.hosts, self.books, self.folders, self.folder_auth = load_settings(settings, with_folder_auth=True)
        self.assignments = load_assignments(settings)
        self.quick_actions_path = settings.with_name("quick_actions.json")
        self.quick_actions = load_actions(self.quick_actions_path)
        self.order = load_order(settings)
        self.book_categories = categories.load_book_categories(settings)
        from ssh_core import read_json
        levels = read_json(settings).get("book_risks", {}) if settings.is_file() else {}
        self.book_risks = {k: v for k, v in levels.items() if v in RISKS} if isinstance(levels, dict) else {}
        self.item_icons = item_icons.load_item_icons(settings)
        self.expectations = load_rules(settings)
        self.run_rules = {}
        # Servers copied from a cell or workbook, ready to paste onto another one.
        self.copied_targets = ()
        self.host_rows = {}
        self.effective_hosts = {}
        self.connection_states = {}
        self.events = queue.Queue()
        self.credentials = CredentialStore()
        self.ssh = SSH(settings.with_name("known_hosts"), self.credentials, self.connection_changed)
        self.file_views = set()
        self.file_view_tabs = {}
        self.file_view_rows = {}
        self.winscp_sessions = set()
        self.checks = []
        self.preview_book = None
        self.open_branches = {}
        self.filtering_hosts = False
        self.recent_runs = defaultdict(list)
        self.result_sections = {}  # Row in "Resultat per server" -> (output start, end, ok, host id)
        self.section_start = None
        self.only_problems = tk.BooleanVar(value=False)
        self.stop = threading.Event()
        self.busy = False
        root.title("SSH Workflow")
        root.geometry("1120x790")
        root.minsize(890, 600)
        # Window size, position and sidebar width from the last session (window.json).
        saved_winscp = self.saved_window.get("winscp_executable")
        self.winscp_executable = Path(saved_winscp) if isinstance(saved_winscp, str) and saved_winscp else None
        window_state.restore(root, self.saved_window, (890, 600))
        self.normal_geometry = None
        # Whether the Kör mot server pills are folded away, everywhere they are shown.
        self.pills_collapsed = self.saved_window.get("pills_collapsed") is True
        root.bind("<Configure>", self.remember_geometry, add="+")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self.report_error
        apply_theme(root)
        set_user_icon_dir(settings.parent / "icons")
        item_icons.picture_users = self.picture_users
        item_icons.forget_picture = self.forget_picture
        item_icons.picture_changed = self.picture_changed
        self.icons = icon_set(root)
        self.server_icons = server_icons(root)
        self.book_icons = make_book_icons(root)
        self.mark = make_mark(root)
        self.side_icons = sidebar_icons(root)
        icon = Path(__file__).with_name("ssh-connect.ico")
        if os.name == "nt" and icon.is_file():
            root.iconbitmap(default=str(icon))
        else:
            root.iconphoto(True, self.mark)

        self.query = tk.StringVar()
        # Each sidebar tab has its own search; the field shows and filters the open tab only.
        self.tab_queries = {"hosts": "", "books": "", "quick_actions": ""}
        saved_category = self.saved_window.get("category")
        self.category_filter = tk.StringVar(value=saved_category if isinstance(saved_category, str) else categories.ALL)
        self.breadcrumb = tk.StringVar(value=tr("Ingen arbetsbok vald"))
        self.book_title = tk.StringVar(value=tr("Ingen arbetsbok vald"))
        self.status = tk.StringVar(value=tr("Välj en eller flera servrar och öppna en arbetsbok."))
        self.run_summary = tk.StringVar()
        self.terminals = []
        self.terminal_number = 0
        # Font, colours and mouse behaviour shared by every terminal (terminal.json).
        self.terminal_settings_file = settings.with_name("terminal.json")
        self.terminal_settings = terminal_settings.load(self.terminal_settings_file)
        terminal_pane.set_settings(self.terminal_settings)
        self.terminal_prompt_lock = threading.Lock()

        self.build_status_bar(root)
        columns = self.columns = ttk.Panedwindow(root, orient="horizontal")
        columns.pack(fill="both", expand=True)
        sidebar = ttk.Frame(columns, width=px(256), style="Sidebar.TFrame", padding=(px(8), px(10), px(9), px(6)))
        workspace = ttk.Frame(columns, style="Page.TFrame", padding=(px(20), px(12), px(20), 0))
        columns.add(sidebar, weight=0)
        columns.add(workspace, weight=1)
        # A hairline marks the sidebar edge; the sash next to it stays draggable.
        # Placed against the outer edge: inside the frame's padding it would sit under the sidebar's
        # content and only show in the gaps, like stray pieces of border.
        tk.Frame(sidebar, background=SEPARATOR, width=1).place(
            relx=1, x=-1, y=0, relheight=1, bordermode="outside")
        sidebar_tools = self.build_sidebar(sidebar)
        self.build_workspace(workspace)
        self.refresh_quick_actions(0)
        # Keep the initial sidebar compact while leaving the sash adjustable.
        # Set it once the panes have their real size; an earlier call is undone by the first layout.
        def place_sash(_event=None):
            if columns.winfo_width() > 1 and not getattr(columns, "sash_placed", False):
                columns.sash_placed = True
                # Wide enough for three equal tabs that show their whole names.
                measure = font.nametofont(SMALL_SEMIBOLD).measure
                tabs = len(self.sidebar_tab_titles) * (
                    max(measure(title) for title in self.sidebar_tab_titles.values()) + px(14)) + px(17)
                width = max(px(256), tabs, sidebar_tools.winfo_reqwidth() + px(24))
                saved = self.saved_window.get("sidebar")
                if type(saved) is int:
                    # Keep the remembered width (at least room for the tab names) and room for the workspace.
                    width = max(px(188), min(max(saved, tabs), columns.winfo_width() - px(420)))
                columns.sashpos(0, width)

        columns.bind("<Configure>", place_sash, add="+")
        root.after_idle(place_sash)
        # Which folders were open last time (window.json); new folders start open.
        branches = self.saved_window.get("open_branches")
        if isinstance(branches, dict):
            self.open_branches = {str(iid): bool(opened) for iid, opened in branches.items()}
        self.refresh_hosts()
        self.refresh_books()
        self.refresh_commands()
        saved_book = self.saved_window.get("book")
        order = sorted(self.books, key=lambda book: str(book) != saved_book)  # The last open workbook first.
        for book in order:
            if not self.book_list.exists(str(book)):
                continue  # Hidden by the remembered category filter.
            try:
                self.book_list.selection_set(str(book))
                self.show_book()
            except (OSError, ValueError):
                self.book_list.selection_remove(str(book))
                continue
            break
        self.restore_view_state()
        self.track_usage = True
        self.query.trace_add("write", self.search_changed)
        root.bind("<Control-k>", self.focus_search)
        self.bind_shortcuts()
        self.poll_job = root.after(100, self.poll)

    def build_sidebar(self, sidebar):
        sidebar.columnconfigure(0, weight=1, minsize=px(188))
        sidebar.rowconfigure(3, weight=1, minsize=px(105))
        search = self.search_box = ttk.Frame(
            sidebar, style="Search.TFrame", padding=(px(9), px(2), px(4), px(2)),
        )
        search.grid(row=1, column=0, sticky="ew", padx=(px(2), px(1)), pady=(0, px(12)))
        ttk.Label(search, image=self.side_icons["search"], style="Search.TLabel").pack(side="left", padx=(0, px(7)))
        self.search = ttk.Entry(search, textvariable=self.query, width=3, style="Search.TEntry")
        self.search.pack(side="left", fill="x", expand=True)
        self.placeholder = ttk.Label(search, text=tr(SEARCH_HINTS["hosts"]), style="Search.TLabel", anchor="w")
        self.search.bind("<Configure>", self.fit_placeholder, add="+")
        self.placeholder.bind("<Button-1>", lambda _event: self.search.focus_set())
        self.search.bind("<Escape>", lambda _event: self.query.set(""))
        for sequence in ("<FocusIn>", "<FocusOut>"):
            self.search.bind(sequence, self.update_search_hint, add="+")
        for widget in (search, self.search, self.placeholder):
            widget.bind("<Enter>", lambda _event: self.update_search_frame(hover=True), add="+")
            widget.bind("<Leave>", lambda _event: self.update_search_frame(hover=False), add="+")
        self.search_shortcut = ttk.Button(
            search, text="Ctrl+K", compound="left", style="Kbd.TButton",
            command=self.search_action, takefocus=False,
        )
        self.search_shortcut.pack(side="right", padx=(px(4), px(2)))
        Tooltip(self.search_shortcut, lambda: tr("Rensa sökningen (Esc)") if self.query.get() else tr("Gå till sökfältet (Ctrl+K)"))
        self.update_search_hint()
        self.build_sidebar_tabs(sidebar, {
            "hosts": (tr("Servrar"), (
                ("file", tr("Importera serverprofiler"), self.import_profiles),
                ("folder", tr("Ny mapp"), self.edit_folder),
                ("add", tr("Ny server"), lambda: self.edit_host(None)),
            )),
            "books": (tr("Arbetsböcker"), (
                ("book", tr("Öppna arbetsbok"), self.add_books),
                ("add", tr("Ny arbetsbok"), lambda: self.edit_book(new=True)),
            )),
            "quick_actions": (tr("Snabbåtgärder"), (
                ("file", tr("Importera snabbåtgärder"), self.import_quick_actions),
                ("add", tr("Ny snabbåtgärd"), self.new_quick_action),
            )),
        })
        self.build_shortcuts(sidebar)
        self.host_list = self.tree(
            sidebar, ("address", "state"), (tr("Profil"), tr("Adress"), "Status"), height=7, multiple=True,
            row=3, sidebar_style="Server.Treeview",
        )
        # Address and SSH state stay in the row values; the name gets the full row width.
        self.host_list.configure(displaycolumns=())
        self.host_list.tag_configure("connected", foreground=ACCENT_TEXT)
        self.host_list.tag_configure("invalid", foreground=ERROR_TEXT)
        self.host_list.tag_configure("folder", foreground=SECONDARY)
        self.host_list.tag_configure("hover", background=SIDEBAR_HOVER)
        self.host_list.column("#0", width=px(120), minwidth=px(92))
        bind_row_menu(self.host_list, self.host_menu)
        self.host_list.bind("<Double-1>", self.open_host_row)
        self.host_list.bind("<<TreeviewSelect>>", self.update_breadcrumb)
        self.host_list.bind("<<TreeviewOpen>>", lambda _event: self.folder_toggled(True))
        self.host_list.bind("<<TreeviewClose>>", lambda _event: self.folder_toggled(False))
        TreeHover(self.host_list)
        TreeTooltip(self.host_list, self.describe_host_row)
        TreeDrag(self.host_list, self.drag_items, self.drop_zone, self.move_check, self.move_items)
        self.host_marks = TreeMarks(self.host_list, self.show_host_result, on_badge_click=self.restore_server_file_view)
        # Long names are shortened in the middle: many share their start, the end tells them apart.
        self.host_fit = TreeFit(
            self.host_list, lambda iid: self.host_rows[iid].name if iid in self.host_rows else None,
            font_name=FONT, middle=True, reserve=self.host_marks.reserve,
        )
        self.host_marks.after_layout = self.host_fit.schedule

        self.book_list = self.tree(
            sidebar, ("suite",), (tr("Fil"), tr("I testsviten")), height=5, multiple=True, row=3, sidebar_style="Books.Treeview",
        )
        # Suite membership is shown by the badge on each book icon and in its tooltip.
        self.book_list.configure(displaycolumns=())
        self.book_list.column("#0", width=px(120), minwidth=px(92))
        self.book_list.tag_configure("hover", background=SIDEBAR_HOVER)
        self.book_list.bind("<<TreeviewSelect>>", self.show_book)
        bind_row_menu(self.book_list, self.book_menu)
        TreeHover(self.book_list)
        TreeTooltip(self.book_list, self.describe_book_row)
        self.book_fit = TreeFit(self.book_list, lambda iid: book_name(Path(iid)), font_name=FONT)
        quick_actions = self.build_quick_list(sidebar)
        self.sidebar_pages = {
            "hosts": self.host_list.master, "books": self.book_list.master, "quick_actions": quick_actions,
        }
        self.show_sidebar_tab("hosts")
        footer = ttk.Frame(sidebar, style="Sidebar.TFrame")
        footer.grid(row=7, column=0, sticky="ew", pady=(px(6), 0))
        tk.Frame(footer, height=1, background=SEPARATOR).pack(fill="x", pady=(0, px(6)))
        self.sidebar_count = ttk.Label(footer, style="SidebarHint.TLabel")
        self.settings_button = self.icon_button(footer, "cog", tr("Inställningar"), self.show_settings)
        self.settings_button.pack(side="right")
        self.guide = None
        self.help_button = self.icon_button(footer, "help", tr("Användarguide") + " (F1)", self.show_guide)
        self.help_button.pack(side="right", padx=(0, px(3)))
        self.root.bind("<F1>", self.show_guide)
        button = ttk.Button(footer, text="Ctrl+Shift+P", style="Kbd.TButton", command=lambda: palette(self))
        button.pack(side="right", padx=px(4))
        Tooltip(button, tr("Kommandopalett"))
        self.root.bind("<Control-Shift-P>", lambda _: palette(self))
        self.sidebar_count.pack(side="left", padx=(px(6), 0))
        self.update_sidebar_count()
        return footer

    def show_sidebar_footer(self, _key=None):
        self.update_sidebar_count()

    def update_sidebar_count(self):
        """A short summary of the open tab under its list, e.g. 7 servrar · 2 markerade."""
        if not hasattr(self, "sidebar_count"):
            return
        tab = self.sidebar_tab or "hosts"
        self.update_hidden_selection(tab)
        if tab == "hosts":
            total = len(self.hosts)
            text = tr("1 server") if total == 1 else tr("{0} servrar", total)
            selected = len(self.selected_hosts())
            if selected:
                text += tr(" · {0} markerade", selected)
        elif tab == "books":
            total = len(self.books)
            text = tr("1 arbetsbok") if total == 1 else tr("{0} arbetsböcker", total)
            suite = sum(self.books.values())
            if suite:
                text += tr(" · {0} i testsviten", suite)
        else:
            total = len(self.quick_actions)
            text = tr("1 snabbåtgärd") if total == 1 else tr("{0} snabbåtgärder", total)
        if self.sidebar_count.cget("text") != text:
            self.sidebar_count.configure(text=text)

    # --- Drag and drop in the server tree ------------------------------------
    # A server's jump host decides its SSH route and therefore which branch it lives in,
    # so items move between folders under the same jump host (or the top level) only.

    def terminals_for_host(self, iid):
        return [pane for pane in self.terminals if iid in pane.route_ids and not pane.stop.is_set()]

    def file_views_for_host(self, iid):
        return [view for view in self.file_views if iid in view.route_ids and not view.stop.is_set()]

    def disconnect_host(self, iid, *, terminal=None):
        terminals = self.terminals_for_host(iid)
        held = iid in self.ssh.pool.held()
        file_views = self.file_views_for_host(iid)
        if terminal is not None:
            if any(view.connected or view.busy for view in file_views):
                # Closing the terminal leaves the independently opened SFTP channel in use.
                terminal.close()
                return
            file_views = []
        transfers = [
            session for session in self.winscp_for_host(iid)
            if terminal is None or (held and session.route_ids[-1] != iid)
        ]
        through = [pane for pane in terminals if pane.route_ids[-1] != iid]
        through_transfers = [session for session in transfers if session.route_ids[-1] != iid]
        through_files = [view for view in file_views if view.route_ids[-1] != iid]
        if (through or through_transfers or through_files) and (held or terminal is None) and not dialogs.askyesno(
            tr("Koppla från hoppserver"),
            tr("{0} terminaler, {1} filvyer och {2} WinSCP-tunnlar går via {3} och stängs också. Koppla från?", len(through), len(through_files), len(through_transfers), iid), parent=self.root,
        ):
            return
        if any(view.transferring for view in file_views) and not dialogs.askyesno(
            tr("Avbryt filöverföring"), tr("En filöverföring pågår. Vill du avbryta och koppla från?"), parent=self.root,
        ):
            return
        if held and not self.ssh.pool.close_host(iid, wait=False):
            raise ValueError(tr("En inloggning pågår just nu. Försök igen när den är klar."))
        for pane in (terminals if terminal is None else (terminal,)):
            pane.close()
        for session in transfers:
            session.stop.set()
        for view in file_views:
            view.destroy()
        self.status.set(tr("Kopplade från {0}.", iid))

    def disconnect_all_held(self):
        held = self.ssh.pool.held()
        if not held:
            self.status.set(tr("Inga hållna anslutningar."))
            return
        if not self.ssh.pool.close_all(wait=False):
            raise ValueError(tr("En inloggning pågår just nu. Försök igen när den är klar."))
        self.status.set(tr("Kopplade från {0} hållna anslutningar.", len(held)))

    def update_search_frame(self, *, hover=None):
        if hover is not None:
            self.search_hover = hover
        focused = self.root.focus_get() is self.search
        style = "SearchFocus.TFrame" if focused else (
            "SearchHover.TFrame" if getattr(self, "search_hover", False) else "Search.TFrame"
        )
        if self.search_box.cget("style") != style:
            self.search_box.configure(style=style)

    def fit_placeholder(self, event=None):
        width = event.width if event is not None else getattr(self, "placeholder_width", 0)
        hint = tr(SEARCH_HINTS.get(self.sidebar_tab, SEARCH_HINTS["hosts"]))
        if event is not None and getattr(self, "placeholder_width", None) == width:
            return
        self.placeholder_width = width
        if width <= 1:
            return
        text = fit_text(FONT, hint, width - px(4))
        if self.placeholder.cget("text") != text:
            self.placeholder.configure(text=text)

    def search_terms(self, tab):
        return self.tab_queries.get(tab, "").casefold().split()

    def update_search_hint(self, _event=None):
        if self.query.get() or self.root.focus_get() is self.search:
            self.placeholder.place_forget()
        else:
            self.placeholder.place(in_=self.search, relx=0, rely=.5, anchor="w", relwidth=1)
        if self.query.get():
            self.search_shortcut.configure(text="", image=self.side_icons["close"], style="Clear.TButton")
        else:
            self.search_shortcut.configure(text="Ctrl+K", image="", style="Kbd.TButton")
        self.update_search_frame()

    def search_action(self):
        if self.query.get():
            self.query.set("")
        self.search.focus_set()

    def build_sidebar_tabs(self, sidebar, tabs):
        bar = ttk.Frame(sidebar, style="Sidebar.TFrame")
        bar.grid(row=2, column=0, sticky="ew", pady=(0, px(6)))
        row = self.sidebar_tab_row = ttk.Frame(bar, style="Sidebar.TFrame")
        row.pack(fill="x")
        row.bind("<Configure>", self.layout_sidebar_tabs)
        tk.Frame(bar, height=1, background=SEPARATOR).pack(fill="x")
        tools_row = ttk.Frame(bar, style="Sidebar.TFrame")
        tools_row.pack(fill="x")
        self.category_picker = MenuCombobox(
            tools_row, state="readonly", width=18, style="Category.TCombobox",
        )
        self.category_picker.configure(postcommand=self.update_category_choices)
        self.update_category_choices()
        self.category_picker.bind("<<ComboboxSelected>>", self.select_category)
        Tooltip(self.category_picker, tr("Visa alla arbetsböcker och snabbåtgärder, eller bara en kategori."))
        self.sidebar_tab_buttons = {}
        self.sidebar_tab_titles = {}
        self.sidebar_actions = {}
        self.sidebar_tab_text = {}
        for column, (key, (title, actions)) in enumerate(tabs.items()):
            button = ttk.Button(
                row, text=title, style="SidebarTab.TButton", command=lambda key=key: self.show_sidebar_tab(key),
            )
            # Equal-width tabs on one row; a name that does not fit is shortened with its full name as a tip.
            row.columnconfigure(column, weight=1)
            button.grid(row=0, column=column, sticky="ew")
            Tooltip(button, lambda key=key: self.sidebar_tab_text[key]
                    if self.sidebar_tab_buttons[key].cget("text") != self.sidebar_tab_text[key] else None)
            self.sidebar_tab_buttons[key] = button
            self.sidebar_tab_titles[key] = title
            self.sidebar_tab_text[key] = title
            if actions:
                frame = ttk.Frame(tools_row, style="Sidebar.TFrame")
                for icon, label, command in reversed(actions):
                    self.icon_button(frame, icon, label, command).pack(side="right", padx=(px(2), 0))
                self.sidebar_actions[key] = frame
        self.sidebar_tab = None
        # The row takes its width from the sidebar, never from the tab texts: otherwise shortening
        # a name could change the sidebar's width and start a resize loop.
        row.grid_propagate(False)
        row.configure(height=max(button.winfo_reqheight() for button in self.sidebar_tab_buttons.values()))
        self.tab_layout = None
        self.layout_sidebar_tabs()

    def layout_sidebar_tabs(self, _event=None):
        width = self.sidebar_tab_row.winfo_width()
        if width <= 1 or self.tab_layout == (width, tuple(self.sidebar_tab_text.values())):
            return
        self.tab_layout = (width, tuple(self.sidebar_tab_text.values()))
        # Every tab gets the same width, whatever its name; a name longer than its tab is shortened.
        room = width // max(1, len(self.sidebar_tab_buttons)) - px(8)
        for column, (key, button) in enumerate(self.sidebar_tab_buttons.items()):
            self.sidebar_tab_row.columnconfigure(column, weight=1, uniform="sidebar_tabs")
            text = fit_text(SMALL_SEMIBOLD, self.sidebar_tab_text[key], room)
            if button.cget("text") != text:
                button.configure(text=text)

    def show_sidebar_tab(self, key):
        if key == self.sidebar_tab:
            return
        self.sidebar_tab = key
        # Show this tab's own search text; the other tabs keep theirs.
        if self.query.get() != self.tab_queries[key]:
            self.query.set(self.tab_queries[key])
        self.fit_placeholder()
        for name, page in self.sidebar_pages.items():
            if name == key:
                page.grid()
            else:
                page.grid_remove()
        for name, button in self.sidebar_tab_buttons.items():
            button.state(["selected" if name == key else "!selected"])
        for name, frame in self.sidebar_actions.items():
            if name == key:
                frame.pack(side="right", pady=(0, px(2)))
            else:
                frame.pack_forget()
        if key in ("books", "quick_actions"):
            self.category_picker.pack(side="left", pady=(px(4), px(4)), padx=(px(2), 0))
        else:
            self.category_picker.pack_forget()
        if key == "quick_actions":
            self.open_quick_row()
        elif key == "books":
            self.show_quick_workspace(False)
        self.update_book_pills()
        self.show_sidebar_footer(key)
        if hasattr(self, "status_job"):
            self.show_context_hint()

    def update_sidebar_tab_titles(self):
        counts = {
            "hosts": sum(1 for iid in self.host_rows if iid in self.hosts and self.host_list.exists(iid)),
            "books": len(self.book_list.get_children()),
            "quick_actions": len(self.quick_list.get_children()),
        }
        for key in self.sidebar_tab_buttons:
            title = self.sidebar_tab_titles[key]
            # A count shows that the tab is filtered by its own search.
            self.sidebar_tab_text[key] = f"{title} ({counts[key]})" if self.search_terms(key) else title
        self.sidebar_tab_row.after_idle(self.layout_sidebar_tabs)

    def sidebar_header(self, parent, row, title, actions):
        frame = ttk.Frame(parent, style="Sidebar.TFrame")
        frame.grid(row=row, column=0, sticky="ew", pady=((px(10) if row > 2 else 0), px(4)))
        if row > 2:
            tk.Frame(frame, height=1, background=SEPARATOR).pack(fill="x", pady=(0, px(10)))
        ttk.Label(frame, text=title, style="Nav.TLabel").pack(side="left", padx=(px(6), 0))
        for icon, label, command in reversed(actions):
            self.icon_button(frame, icon, label, command).pack(side="right", padx=(px(2), 0))

    def icon_button(self, parent, icon, label, command=None):
        # The text is the accessible name; the style shows only the icon.
        button = ttk.Button(
            parent, image=self.side_icons[icon], text=label, command=command, style="Icon.TButton", compound="image",
        )
        Tooltip(button, label)
        return button

    def show_guide(self, _event=None):
        if self.guide is None or not self.guide.winfo_exists():
            self.guide = UserGuide(self)
        else:
            self.guide.deiconify()
            self.guide.lift()
            self.guide.focus_search(None)
        return "break"

    def show_settings(self):
        SettingsDialog(self)

    def button_icon(self, name, color, disabled=FAINT):
        return (self.icons.get(name, color), "disabled", self.icons.get(name, disabled))

    def build_workspace(self, workspace):
        header = self.book_header = ttk.Frame(workspace, style="Page.TFrame")
        header.pack(fill="x", pady=(0, px(10)))
        header.columnconfigure(0, weight=1)
        # What kind of item is open and where it belongs (category, test suite).
        self.eyebrow = ttk.Label(header, text=tr("ARBETSBOK"), style="Eyebrow.TLabel")
        self.eyebrow.grid(row=0, column=0, sticky="w")
        title = ttk.Frame(header, style="Page.TFrame")
        title.grid(row=1, column=0, sticky="ew", pady=(px(2), px(3)))
        self.title_icon = ttk.Label(title, image=self.icons.get("book", MUTED), style="PageIcon.TLabel")
        self.title_icon.pack(side="left", padx=(0, px(8)))
        self.title_label = ttk.Label(title, style="Title.TLabel", width=1)
        self.title_label.pack(side="left", fill="x", expand=True)
        refresh_title = fit_label(self.title_label, TITLE_FONT, self.book_title.get)
        self.book_title.trace_add("write", lambda *_: refresh_title())
        refresh_title()
        Tooltip(self.title_label, lambda: str(self.preview_book) if self.preview_book else None)
        # The workbook's own description: its first text (markdown) cell.
        self.book_description = ""
        self.description_label = ttk.Label(header, style="Description.TLabel", width=1)
        self.description_label.grid(row=2, column=0, sticky="ew", pady=(0, px(4)))
        self.refresh_description = fit_label(self.description_label, SMALL_FONT, lambda: self.book_description)
        Tooltip(self.description_label, lambda: self.book_description_full or None)
        self.book_description_full = ""
        self.description_label.grid_remove()

        target = self.target_row = ttk.Frame(header, style="Page.TFrame")
        target.grid(row=3, column=0, sticky="ew")
        self.target_icon = ttk.Label(target, style="PageIcon.TLabel")
        self.target_icon.pack(side="left")
        self.target_name = ttk.Label(target, style="ContextStrong.TLabel")
        self.target_name.pack(side="left")
        self.target_path = ttk.Label(target, style="Context.TLabel")
        self.target_path.pack(side="left", padx=(px(6), 0))
        self.target_tip = ""
        Tooltip(target, lambda: self.target_tip)
        Tooltip(self.target_path, lambda: self.target_tip)
        self.assign_button = ttk.Button(
            target, text=tr("Tilldela servrar…"), command=self.assign_book, style="Ghost.TButton", compound="left",
            image=self.button_icon("server", MUTED), state="disabled",
        )
        self.assign_button.pack(side="left", padx=(px(8), 0))
        Tooltip(self.assign_button, tr("Välj vilka servrar och mappar den här arbetsboken körs mot."))
        self.build_book_pills(header, target)
        self.busy_chip = ttk.Frame(target, style="Page.TFrame")
        ttk.Label(self.busy_chip, image=self.icons.get("play", CONNECTING, size=px(12)), style="PageIcon.TLabel").pack(
            side="left", padx=(0, px(4)),
        )
        ttk.Label(self.busy_chip, textvariable=self.run_summary, style="BusyChip.TLabel").pack(side="left")

        actions = self.header_actions = ttk.Frame(header, style="Page.TFrame")
        actions.grid(row=0, column=1, rowspan=4, sticky="ne", padx=(px(12), 0), pady=(px(6), 0))
        # Shown in place of Kör arbetsbok while a run is going on.
        self.stop_run = ttk.Button(
            actions, text=tr("Stoppa efter pågående cell"), command=self.request_stop,
            state="disabled", style="Compact.Danger.TButton",
            image=self.button_icon("stop", ERROR_TEXT), compound="left",
        )
        Tooltip(self.stop_run, tr("Stoppa kön efter pågående cell. Återstående cellkörningar startas inte."))
        self.run_suite = ttk.Button(
            actions, text=tr("Kör alla tester"), command=lambda: self.run("suite"), style="Compact.TButton",
            image=self.button_icon("suite", SECONDARY), compound="left",
        )
        self.run_suite.pack(side="left", padx=(0, px(6)))
        Tooltip(self.run_suite, tr("Kör alla arbetsböcker i testsviten mot valda servrar."))
        self.run_book = ttk.Button(
            actions, text=tr("Kör arbetsbok"), command=lambda: self.run("book"), style="Compact.Primary.TButton",
            image=self.button_icon("play", ON_ACCENT), compound="left",
        )
        self.run_book.pack(side="left")
        Tooltip(self.run_book, tr("Kör alla celler i den öppna arbetsboken mot valda servrar."))
        header.bind("<Configure>", lambda _event: self.fit_target_row(), add="+")

        self.tabs = WorkspaceNotebook(workspace)
        self.tabs.bar.pack(fill="x")
        tk.Frame(workspace, height=1, background=SEPARATOR).pack(fill="x")
        self.tabs.pack(fill="both", expand=True)
        self.controls_tab = ttk.Frame(self.tabs, style="Page.TFrame", padding=(0, px(12), 0, px(8)))
        self.results_tab = ttk.Frame(self.tabs, style="Page.TFrame", padding=(0, px(12), 0, px(8)))
        self.tabs.add(self.controls_tab, text=tr("Kontroller"), pinned=True)
        self.tabs.add(self.results_tab, text=tr("Resultat"), pinned=True)
        self.tabs.enable_traversal()
        self.tabs.on_tab_menu = self.terminal_tab_menu

        self.commands = CommandCards(
            self.controls_tab, lambda: self.run("cell"), self.cell_menu,
            lambda: self.tabs.select(self.results_tab), self.preview,
        )
        self.commands.pack(fill="both", expand=True)
        self.run_cell = self.commands.run_button
        self.source = self.commands.source
        self.build_quick_workspace(workspace)

        self.results_tab.columnconfigure(0, weight=1)
        self.results_tab.rowconfigure(3, weight=1)
        self.overview = Overview(self)
        self.retry_bar = ttk.Frame(self.results_tab, style="Page.TFrame")
        self.retry_buttons = {}
        for kind in ("failed", "deviation"):
            self.retry_buttons[kind] = ttk.Button(self.retry_bar, style="Compact.TButton",
                                                  command=lambda k=kind: self.retry_failed(k))
        results_header = ttk.Frame(self.results_tab, style="Page.TFrame")
        results_header.grid(row=0, column=0, sticky="ew", pady=(0, px(8)))
        ttk.Label(results_header, text=tr("Resultat per server"), style="Heading.TLabel").pack(side="left")
        # Filters both the table and the output below it.
        self.problem_filter = ttk.Checkbutton(
            results_header, text=tr("Bara avvikelser och fel"), variable=self.only_problems,
            command=self.problem_selection, style="Page.TCheckbutton",
        )
        self.problem_filter.pack(side="left", padx=(px(16), 0))
        Tooltip(self.problem_filter, tr("Dölj servrar som gick igenom utan anmärkning, i tabellen och i utskriften."))
        self.result_copy_icon = make_copy_icon(self.root)
        self.copy_output = ttk.Button(
            results_header, image=self.button_icon("copy", SECONDARY), text=tr("Kopiera allt"), compound="left",
            command=self.copy_results, state="disabled", style="Compact.TButton",
        )
        self.copy_output.pack(side="right")
        Tooltip(self.copy_output, tr("Kopiera hela kommandoutskriften till urklipp."))
        summary = ttk.Label(results_header, textvariable=self.run_summary, style="Path.TLabel")
        summary.pack(side="right", padx=(0, px(12)))
        self.build_history_controls(results_header, summary)
        # The table and the output share the height; drag the line between them to change it.
        self.result_split = ttk.Panedwindow(self.results_tab, orient="vertical", style="Results.TPanedwindow")
        self.result_split.grid(row=3, column=0, sticky="nsew")
        table_pane = ttk.Frame(self.result_split, style="Page.TFrame")
        output_pane = self.output_pane = ttk.Frame(self.result_split, style="Page.TFrame")
        table_pane.columnconfigure(0, weight=1)
        table_pane.rowconfigure(0, weight=1)
        output_pane.columnconfigure(0, weight=1)
        output_pane.rowconfigure(1, weight=1)
        self.result_split.add(table_pane, weight=1)
        self.result_split.add(output_pane, weight=3)
        self.result_split_moved = False
        self.result_split.bind("<ButtonRelease-1>", lambda _event: setattr(self, "result_split_moved", True), add="+")
        self.result_split.bind("<Configure>", lambda _event: self.fit_result_split(), add="+")
        self.run_list = self.tree(
            table_pane, ("result", "time", "cell", "history_output"),
            ("Server", tr("Resultat"), tr("Tid"), "Cell", tr("Historikutskrift")), height=3, row=0,
        )
        self.run_list.configure(displaycolumns=("result", "time", "cell"))
        self.run_list.column("history_output", width=px(215), minwidth=px(135))
        self.run_list.column("#0", width=px(240), minwidth=px(120))
        self.run_list.column("cell", width=px(244), minwidth=px(120), stretch=True)
        self.run_list.column("result", width=px(110), minwidth=px(80))
        self.run_list.column("time", width=px(90), minwidth=px(60))
        self.run_list.tag_configure("ok", foreground=TEXT)
        self.run_list.tag_configure("failed", foreground=ERROR_TEXT)
        self.result_icons = {True: self.icons.get("check", SUCCESS), False: self.icons.get("cross", ERROR)}
        self.deviation_icon = self.icons.get("warning", WARNING)
        self.run_list.tag_configure("deviation", foreground=WARNING)
        self.results_empty = ttk.Label(
            self.run_list.master, text=tr("Inga körningar ännu. Starta en körning från fliken Kontroller."),
            style="CardCode.TLabel",
        )
        self.results_empty.place(relx=.5, rely=.55, anchor="center")
        output_header = ttk.Frame(output_pane, style="Page.TFrame")
        output_header.grid(row=0, column=0, sticky="ew", pady=(px(10), px(4)))
        self.output_label = ttk.Label(output_header, text=tr("KOMMANDOUTSKRIFT"), style="Eyebrow.TLabel")
        self.output_label.pack(side="left", pady=(px(4), px(2)))
        self.output_tabs = ttk.Frame(output_header, style="Page.TFrame")
        self.output_view_buttons = {}
        for key, label in (("table", tr("Tabell")), ("raw", tr("Råutskrift"))):
            button = ttk.Button(
                self.output_tabs, text=label, style="PinnedTab.TButton",
                command=lambda view=key: self.show_output_view(view),
            )
            button.pack(side="left")
            self.output_view_buttons[key] = button
        hint = ttk.Label(output_header, text=tr("Klicka på en rubrik för att fälla ihop den"), style="Path.TLabel")
        hint.pack(side="right", padx=(0, px(4)))
        self.output = self.text_area(output_pane, height=4, row=1)
        self.result_books = {}  # Result row -> the workbook it came from, for the row's tooltip.
        self.output.tag_configure("hidden_section", elide=True)
        self.output.tag_configure("focus_section", background=SELECTED)
        self.output.tag_raise("sel")
        self.run_list.bind("<<TreeviewSelect>>", self.show_result_output, add="+")
        self.run_list.bind("<Double-1>", self.open_result_terminal)
        TreeTooltip(self.run_list, self.describe_result_row)
        self.result_tables = ResultTables(output_pane)
        self.result_tables.grid(row=1, column=0, sticky="nsew")
        self.result_tables.grid_remove()
        self.output.tag_configure("run_header", foreground=ACCENT_TEXT, spacing1=px(4))
        # Headers take the colour of their result once the server is done.
        self.output.tag_configure("header_ok", foreground=TEXT, font=SEMIBOLD_MONO)
        self.output.tag_configure("header_failed", foreground=ERROR_TEXT, font=SEMIBOLD_MONO)
        self.output.tag_configure("header_deviation", foreground=WARNING, font=SEMIBOLD_MONO)
        for tag in ("run_header", "header_ok", "header_failed", "header_deviation"):
            self.output.tag_bind(tag, "<Button-1>", self.toggle_output_section)
            self.output.tag_bind(tag, "<Enter>", lambda _event: self.output.configure(cursor="hand2"))
            self.output.tag_bind(tag, "<Leave>", lambda _event: self.output.configure(cursor="xterm"))
        self.chevron_icons = {
            True: self.icons.get("chevron_down", MUTED, size=px(14)),
            False: self.icons.get("chevron_right", MUTED, size=px(14)),
        }
        self.small_result_icons = {
            "ok": self.icons.get("check", SUCCESS, size=px(14)), "failed": self.icons.get("cross", ERROR, size=px(14)),
            "deviation": self.icons.get("warning", WARNING, size=px(14)),
        }
        self.output.tag_configure("exit_ok", foreground=DIM)
        self.output.tag_configure("exit_failed", foreground=ERROR_TEXT)
        self.output.tag_configure("skipped", foreground=WARNING)
        self.output_menu = context_menu(self.output)
        self.output_menu.add_command(icon="copy", label=tr("Kopiera markerad text"), command=self.copy_selection)
        self.output_menu.add_command(icon="copy", label=tr("Kopiera allt"), command=self.copy_results)
        self.output.bind("<Button-3>", self.show_output_menu)

    def show_output_view(self, view):
        table = view == "table"
        for key, button in self.output_view_buttons.items():
            button.state(["selected" if key == view else "!selected"])
        if table:
            self.output.master.grid_remove()
            self.result_tables.grid()
        else:
            self.result_tables.grid_remove()
            self.output.master.grid()

    def add_result_tables(self, run):
        first = not self.result_tables.groups
        server = run.host_id.rsplit("/", 1)[-1]
        self.result_tables.add(server, run.tables)
        if first:
            self.output_label.pack_forget()
            self.output_tabs.pack(side="left")
            self.show_output_view("table")

    def build_status_bar(self, root):
        bar = ttk.Frame(root, style="Status.TFrame", padding=(px(10), px(3), px(12), px(4)))
        bar.pack(side="bottom", fill="x")
        tk.Frame(root, height=1, background=SEPARATOR).pack(side="bottom", fill="x")
        small = px(14)
        self.status_icons = {
            "info": self.icons.get("info", DIM, size=small),
            "busy": self.icons.get("play", ACCENT_TEXT, size=small),
            "success": self.icons.get("check", SUCCESS, size=small),
            "warning": self.icons.get("warning", WARNING, size=small),
        }
        self.status_icon = ttk.Label(bar, image=self.status_icons["info"], style="StatusIcon.TLabel")
        self.status_icon.pack(side="left", padx=(0, px(6)))
        status_label = ttk.Label(bar, textvariable=self.status, style="Status.TLabel", width=1)
        status_label.pack(side="left", fill="x", expand=True)
        Tooltip(status_label, self.status.get, below=False)
        self.session_icons = {
            "none": self.icons.get("server", DIM, badge="ring", badge_color=DISCONNECTED, size=small),
            "connecting": self.icons.get("server", MUTED, badge="dot", badge_color=CONNECTING, size=small),
            "connected": self.icons.get("server", MUTED, badge="dot", badge_color=SUCCESS, size=small),
        }
        self.session_label = ttk.Label(bar, style="Status.TLabel", compound="left")
        self.session_label.pack(side="right", padx=(px(12), 0))
        Tooltip(self.session_label, tr("SSH-sessioner som appen har öppna för terminaler, körningar och filöverföring."),
                below=False)
        self.file_tab_strip = ttk.Frame(bar, style="Status.TFrame")
        self.file_tab_strip.pack(side="right")
        self.more_file_tabs = ttk.Button(self.file_tab_strip, style="StatusTab.TButton", command=self.show_more_file_tabs)
        Tooltip(self.more_file_tabs, tr("Fler minimerade filöverföringar"), below=False)
        self.status.trace_add("write", self.update_status_icon)
        self.status_job = None
        self.status.trace_add("write", self.status_written)
        self.update_session_summary()

    def context_hint(self):
        """What the status bar says when nothing else is going on: a tip for the open sidebar tab."""
        if self.sidebar_tab == "quick_actions" or getattr(self, "quick_workspace_visible", False):
            if self.selected_quick_index() is None:
                return tr("Välj en snabbåtgärd i listan, eller skapa en ny med +.")
            return tr("Fyll i fälten och välj Kör åtgärd. Du får bekräfta servrarna innan något körs.")
        if self.sidebar_tab == "books":
            if self.preview_book is None:
                return tr("Öppna eller skapa en arbetsbok med knapparna ovanför listan.")
            return tr("Välj en cell och kör den, eller kör hela arbetsboken med Ctrl+R.")
        return tr("Markera servrar att köra mot. Dubbelklicka på en server för att öppna en terminal.")

    def show_context_hint(self):
        """Replace an earlier message with the tip for the open tab.

        A run in progress keeps its message, and so does the result of the last run: it stays until
        something else is said.
        """
        if self.status_job is not None:
            self.root.after_cancel(self.status_job)
            self.status_job = None
        if not self.busy and " misslyckades" not in self.status.get():
            self.status.set(self.context_hint())

    def status_written(self, *_):
        """Plain messages go back to the tab's tip after a while; run results stay until the tab changes."""
        if self.status_job is not None:
            self.root.after_cancel(self.status_job)
            self.status_job = None
        text = self.status.get()
        if self.busy or text == self.context_hint() or " misslyckades" in text:
            return
        self.status_job = self.root.after(15000, self.show_context_hint)

    def update_status_icon(self, *_):
        text = self.status.get()
        failures = re.search(r"(\d+) misslyckades", text)
        if self.busy:
            kind = "busy"
        elif failures:
            kind = "warning" if int(failures.group(1)) else "success"
        else:
            kind = "info"
        self.status_icon.configure(image=self.status_icons[kind])

    def update_session_summary(self):
        states = [set(sessions.values()) for sessions in self.connection_states.values()]
        connected = sum("connected" in state for state in states)
        connecting = sum("connecting" in state and "connected" not in state for state in states)
        if connected:
            kind = "connected"
            text = tr("1 server ansluten") if connected == 1 else tr("{0} servrar anslutna", connected)
            if connecting:
                text += tr(" · {0} ansluter", connecting)
        elif connecting:
            kind = "connecting"
            text = tr("Ansluter till {0} server", connecting) if connecting == 1 else tr("Ansluter till {0} servrar", connecting)
        else:
            kind, text = "none", tr("Inga aktiva SSH-sessioner")
        self.session_label.configure(text="  " + text, image=self.session_icons[kind])

    # --- Icons chosen by the user (item_icons.py) ------------------------------
    def icon_gap(self):
        return (0, max(6, px(6)))

    def server_image(self, iid, state):
        choice = self.item_icons.get(("server", iid))
        if not choice:
            return self.server_icons[state]
        badge, badge_color, _label = CONNECTION_STATES[state]
        return self.icons.get(choice[0], item_icons.color_value(choice[1], MUTED), badge=badge,
                              badge_color=badge_color, pad=self.icon_gap())

    def folder_image(self, row, opened):
        choice = self.item_icons.get(("folder", *row.folder))
        if not choice:
            return self.server_icons["folder_open" if opened else "folder"]
        return self.icons.get(choice[0], item_icons.color_value(choice[1], MUTED), pad=self.icon_gap())

    def book_image(self, book, in_suite):
        choice = self.item_icons.get(("book", str(book)))
        if not choice:
            return self.book_icons[in_suite]
        color = item_icons.color_value(choice[1], MUTED if in_suite else DIM)
        if in_suite:
            return self.icons.get(choice[0], color, badge="dot", badge_color=ACCENT_TEXT, pad=self.icon_gap())
        return self.icons.get(choice[0], color, pad=self.icon_gap())

    def picture_users(self, name):
        return sum(choice[0] == name for choice in self.item_icons.values()) + sum(
            action.icon == name for action in self.quick_actions)

    def forget_picture(self, name):
        """An own picture was deleted: everything that used it goes back to its standard icon."""
        self.icons.forget(name)
        choices = {key: choice for key, choice in self.item_icons.items() if choice[0] != name}
        if choices != self.item_icons:
            self.update_settings(self.hosts, self.books, item_icon_choices=choices)
        if any(action.icon == name for action in self.quick_actions):
            actions = [replace(action, icon="", color="") if action.icon == name else action
                       for action in self.quick_actions]
            save_actions(self.quick_actions_path, actions)
            self.quick_actions = actions
            self.refresh_quick_actions(self.selected_quick_index(), preserve_values=True)

    def picture_changed(self, name):
        """A saved picture was edited in place: draw it again everywhere."""
        self.icons.forget(name)
        self.update_settings(self.hosts, self.books)
        self.refresh_quick_actions(self.selected_quick_index(), preserve_values=True)

    def apply_item_icon(self, key, choice):
        """Save an icon chosen in an edit dialog: None leaves it, ("", "") goes back to the standard icon."""
        if choice is None:
            return
        choices = {**self.item_icons}
        if choice[0]:
            choices[key] = choice
        else:
            choices.pop(key, None)
        if choices != self.item_icons:
            self.update_settings(self.hosts, self.books, item_icon_choices=choices)

    def folder_toggled(self, opened):
        iid = self.host_list.focus()
        if iid and iid not in self.hosts and self.host_list.exists(iid):
            if self.host_rows[iid].folder and ("folder", *self.host_rows[iid].folder) in self.item_icons:
                return  # A chosen icon does not switch between open and closed.
            self.host_list.item(iid, image=self.server_icons["folder_open" if opened else "folder"])

    def describe_host_row(self, iid):
        row = self.host_rows.get(iid)
        if row is None:
            return None
        if iid not in self.hosts:
            anchor, path = row.folder
            return tr("Mapp · {0}", path) + (tr("\nUnder hoppservern {0}", anchor) if anchor else "")
        host = self.effective_hosts[iid]
        address = f"{host.user}@{host.address}" if host.user else host.address
        if host.port != 22:
            address += f":{host.port}"
        state = self.host_list.set(iid, "state") if self.host_list.exists(iid) else ""
        lines = [iid, address]
        if host.jump:
            lines.append(tr("Via hoppservern {0}", host.jump))
        lines.append(f"SSH: {state}")
        return "\n".join(lines)

    def describe_book_row(self, iid):
        book = Path(iid)
        if book not in self.books:
            return None
        suite = tr("Ingår i testsviten (Kör alla tester).") if self.books[book] else tr("Ingår inte i testsviten.")
        targets = self.assignments.book_targets(book)
        assigned = tr("\nServrar: {0}", describe_targets(targets, self.host_rows, limit=4)) if targets else ""
        return f"{book.name}\n{book.parent}\n{suite}{assigned}"

    def focus_search(self, _event):
        if self.tabs.select() in (str(self.controls_tab), str(self.results_tab)):
            self.search.focus_set()
            self.search.selection_range(0, "end")
            return "break"
        return None

    def search_changed(self, *_):
        tab = self.sidebar_tab or "hosts"
        self.update_search_hint()
        if self.tab_queries.get(tab) != self.query.get():
            self.tab_queries[tab] = self.query.get()
        if tab == "hosts":
            self.refresh_hosts()
        elif tab == "books":
            selected = self.book_list.selection()
            self.refresh_books(self.selected_book())
            self.book_list.selection_set([iid for iid in selected if self.book_list.exists(iid)])
            self.refresh_commands()
        else:
            self.refresh_quick_actions(self.selected_quick_index(), preserve_values=True)
        self.update_sidebar_tab_titles()

    def tree(self, parent, columns, titles, *, height, multiple=False, row=None, sidebar_style=None):
        frame = ttk.Frame(parent, style="Sidebar.TFrame" if sidebar_style else "Well.TFrame", padding=0 if sidebar_style else 1)
        if row is None:
            frame.pack(fill="both", expand=True)
        else:
            frame.grid(row=row, column=0, sticky="nsew")
        tree = ttk.Treeview(
            frame, columns=columns, height=height, selectmode="extended" if multiple else "browse",
            style=sidebar_style or "Treeview", show=("tree",) if sidebar_style else ("tree", "headings"),
        )
        scrollbar = ttk.Scrollbar(
            frame, orient="vertical", command=tree.yview,
            style="Sidebar.Vertical.TScrollbar" if sidebar_style else "Vertical.TScrollbar",
        )
        tree.pack(side="left", fill="both", expand=True, padx=(0 if sidebar_style else 1, 0), pady=(0 if sidebar_style else 1))

        def update_scrollbar(first, last):
            scrollbar.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                if scrollbar.winfo_manager():
                    scrollbar.pack_forget()
            elif not scrollbar.winfo_manager():
                # Pack before the tree so a narrow sidebar never squeezes the scrollbar away.
                scrollbar.pack(side="right", fill="y", padx=(px(2), px(1)), pady=px(2), before=tree)

        tree.configure(yscrollcommand=update_scrollbar)
        for column, title in zip(("#0", *columns), titles):
            tree.heading(column, text=title, anchor="w")
            tree.column(column, width=220 if column == "#0" else 115, minwidth=75, stretch=column == "#0")
        tree.tag_configure("alternate", background=ALTERNATE)
        return tree

    def text_area(self, parent, *, height, row):
        frame = ttk.Frame(parent, style="Well.TFrame", padding=px(2))
        frame.grid(row=row, column=0, sticky="nsew")
        area = tk.Text(
            frame, height=height, width=1, wrap="word", font=MONO, state="disabled",
            background=WELL, foreground=TEXT, selectbackground=SELECTED, selectforeground=SELECT_TEXT,
            inactiveselectbackground=SELECTED, borderwidth=0, highlightthickness=0, padx=px(12), pady=px(8),
            spacing1=1, spacing3=1, insertbackground=TEXT,
        )
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=area.yview)
        area.configure(yscrollcommand=scrollbar.set)
        area.pack(side="left", fill="both", expand=True, padx=(1, 0))
        scrollbar.pack(side="right", fill="y", padx=(0, px(2)), pady=px(3))
        return area

    def write(self, area, text, *, clear=False):
        area.configure(state="normal")
        if clear:
            area.delete("1.0", "end")
            if area is self.output:
                # Folding tags and header marks belong to the sections that were just removed.
                for tag in area.tag_names():
                    if tag.startswith("body_"):
                        area.tag_delete(tag)
                for mark in area.mark_names():
                    if mark.startswith("head_"):
                        area.mark_unset(mark)
        start = area.index("end-1c")
        area.insert("end", text)
        if area is self.output and text:
            self.tag_output(start)
        if not clear:
            area.see("end")
        area.configure(state="disabled")
        if area is self.output and (clear or text):
            state = "normal" if text else "disabled"
            if self.copy_output.cget("state") != state:
                self.copy_output.configure(state=state)
                self.export_button.configure(state=state)

    def tag_output(self, start):
        """Style run headers and exit codes in the output; the text itself is unchanged."""
        line = int(start.split(".")[0])
        last = int(self.output.index("end-1c").split(".")[0])
        for number in range(line, last + 1):
            content = self.output.get(f"{number}.0", f"{number}.end")
            tag = None
            if re.fullmatch(r".+ · cell \d+ · .+", content):
                tag = "run_header"
            elif content.startswith(("Avvikelse: ", "Mismatch: ")):
                tag = "skipped"
            elif match := re.fullmatch(r"(?:Slutkod|Exit code) (-?\d+)", content):
                tag = "exit_ok" if match.group(1) == "0" else "exit_failed"
            elif (" · hoppades över, " in content or " · skipped, " in content):
                tag = "skipped"
            if tag:
                self.output.tag_add(tag, f"{number}.0", f"{number}.end")

    def add_result_section(self, row, run):
        """Remember where a run's output is, hide it under the filter, and mark the server in the tree."""
        start = self.section_start or self.output.index("end-1c")
        self.section_start = None
        end = self.output.index("end-1c")
        self.result_sections[row] = (start, end, run.ok, run.host_id)
        kind = "deviation" if run.status == tr("Avvikelse") else ("ok" if run.ok else "failed")
        self.decorate_section(row, start, end, kind)
        self.overview.add(run.host_id, kind)
        self.overview.render()
        if (run.ok and self.only_problems.get()) or (self.overview.filter and kind != self.overview.filter):
            self.output.tag_add("hidden_section", start, end)
            self.run_list.detach(row)
        if not run.ok:
            deviation = run.status == tr("Avvikelse")
            severity = 1 if deviation else 2
            current = self.host_marks.marks.get(run.host_id)
            if current is None or severity > current[2]:
                image = self.deviation_icon if deviation else self.result_icons[False]
                text = tr("Senaste körningen: {0}. Klicka för att visa utskriften.", run.status)
                self.host_marks.set(run.host_id, image, text, severity)
        self.fit_result_split()

    def section_header(self, start):
        """The header line of a section: the line after the blank line it starts with."""
        if self.output.get(start, f"{start} lineend") == "":
            return self.output.index(f"{start} +1 line linestart")
        return self.output.index(f"{start} linestart")

    def decorate_section(self, row, start, end, kind):
        """Colour a section's header by its result, give it a fold arrow and a result icon.

        The icons are images in the text, so copying and exporting the output gives the plain text.
        """
        header = self.section_header(start)
        if self.output.compare(header, ">=", end):
            return
        self.output.configure(state="normal")
        try:
            self.output.tag_add(f"header_{kind}", header, f"{header} lineend")
            self.output.tag_add("run_header", header, f"{header} lineend")
            self.output.mark_set(f"head_{row}", header)
            self.output.mark_gravity(f"head_{row}", "left")
            self.output.image_create(header, image=self.small_result_icons[kind], padx=px(3))
            self.output.image_create(header, image=self.chevron_icons[True], name=f"chevron_{row}")
            # The arrow and icon are part of the clickable header too.
            self.output.tag_add(f"header_{kind}", header, f"{header} lineend")
            self.output.tag_add("run_header", header, f"{header} lineend")
            body = self.output.index(f"{header} +1 line linestart")
            if self.output.compare(body, "<", end):
                self.output.tag_add(f"body_{row}", body, end)
                self.output.tag_configure(f"body_{row}", elide=False)
                # The filter must win over a section that is open.
                self.output.tag_raise("hidden_section")
        finally:
            self.output.configure(state="disabled")

    def toggle_output_section(self, event):
        """Clicking a server's header folds its output away, or opens it again."""
        line = self.output.index(f"@{event.x},{event.y} linestart")
        for row in self.result_sections:
            if f"head_{row}" in self.output.mark_names() and self.output.index(f"head_{row}") == line:
                tag = f"body_{row}"
                if tag not in self.output.tag_names():
                    return "break"
                folded = not str(self.output.tag_cget(tag, "elide")) in ("1", "true")
                self.output.tag_configure(tag, elide=folded)
                try:
                    self.output.image_configure(f"chevron_{row}", image=self.chevron_icons[not folded])
                except tk.TclError:
                    pass
                return "break"
        return None

    def fit_result_split(self):
        """Give the result table the height of its rows (at most about half), until the user drags the line."""
        if self.result_split_moved:
            return
        height = self.result_split.winfo_height()
        if height <= 1:
            return
        style = ttk.Style(self.root)
        row_height = int(float(style.lookup("Treeview", "rowheight") or px(26)))
        rows = max(3, len(self.run_list.get_children()))
        wanted = row_height * (rows + 1) + px(8)
        position = max(px(90), min(wanted, int(height * 0.45)))
        try:
            if abs(self.result_split.sashpos(0) - position) > 2:
                self.result_split.sashpos(0, position)
        except tk.TclError:
            pass

    def problem_selection(self):
        self.overview.filter = ""
        self.overview.render()
        self.apply_output_filter()

    def apply_output_filter(self):
        """Bara avvikelser och fel: hide the passed servers in the table and in the output."""
        only = self.only_problems.get()
        self.output.tag_remove("hidden_section", "1.0", "end")
        for index, (row, (start, end, ok, _host)) in enumerate(self.result_sections.items()):
            selected = self.overview.filter
            if (only and ok) or (selected and selected not in self.run_list.item(row, "tags")):
                self.output.tag_add("hidden_section", start, end)
                if self.run_list.exists(row):
                    self.run_list.detach(row)
            elif self.run_list.exists(row):
                self.run_list.move(row, "", index)
        if self.result_sections:
            self.results_empty.place_forget()
        self.fit_result_split()
        self.output.see("end")

    def show_result_output(self, _event=None):
        """Scroll the command output to the selected server's part and highlight it."""
        selection = self.run_list.selection()
        section = self.result_sections.get(selection[0]) if selection else None
        if section is None:
            return
        start, end, ok, _host = section
        if ok and self.only_problems.get():
            self.only_problems.set(False)
            self.apply_output_filter()
        if not self.output.master.grid_info():  # The table view is showing.
            self.show_output_view("raw")
        self.output.tag_remove("focus_section", "1.0", "end")
        if self.history_output_notes.get(selection[0]) == HISTORY_OUTPUT_MISSING:
            self.output.yview("history_notice +2 lines linestart")
            return
        # Skip the blank line before the header so the highlight starts at the server's name.
        first = f"{start} +1 line linestart" if self.output.get(start, f"{start} lineend") == "" else start
        self.output.tag_add("focus_section", first, end)
        self.output.yview(first)

    def show_host_result(self, host_id):
        """Clicking a warning mark in the server tree opens that server's most serious result."""
        rows = [(row, section) for row, section in self.result_sections.items() if section[3] == host_id
                and not section[2]]
        if not rows:
            return
        # Errors before deviations, then in run order.
        row = min(rows, key=lambda item: self.run_list.set(item[0], "result") == tr("Avvikelse"))[0]
        self.tabs.select(self.results_tab)
        if self.overview.filter:
            self.overview.select("")
        self.run_list.selection_set(row)
        self.run_list.see(row)
        self.show_result_output()

    def open_result_terminal(self, event):
        """Double-click a server in Resultat per server to open a terminal to it."""
        section = self.result_sections.get(self.run_list.identify_row(event.y))
        if section is None:
            return None
        host_id = section[3]
        if host_id not in self.hosts:
            self.status.set(tr("{0} finns inte längre i serverlistan.", host_id))
        else:
            self.terminal(host_id)
        return "break"

    def describe_result_row(self, iid):
        section = self.result_sections.get(iid)
        if section is None:
            return None
        book = self.result_books.get(iid)
        where = tr("\nArbetsbok: {0}", book) if book else ""
        note = self.history_output_notes.get(iid)
        if note:
            where += f"\n{note}."
        return tr("{0}{1}\nKlicka för att visa utskriften. Dubbelklicka för att öppna en terminal.", section[3], where)

    def cell_label(self, book, check):
        """A cell as the results name it: its title, or Cell N counted among the workbook's runnable cells."""
        position = getattr(self, "cell_positions", {}).get((book, check.number))
        return cell_title(check, position)[0]

    def copy_results(self):
        text = self.output.get("1.0", "end-1c")
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.status.set(tr("Resultatet hittills kopierades.") if self.busy else tr("Hela resultatet kopierades."))

    def copy_selection(self):
        ranges = self.output.tag_ranges("sel")
        if ranges:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.output.get(ranges[0], ranges[-1]))
            self.status.set(tr("Den markerade texten kopierades."))

    def show_output_menu(self, event):
        state = "disabled" if self.copy_output.instate(["disabled"]) else "normal"
        self.output_menu.entryconfigure(0, state="normal" if self.output.tag_ranges("sel") else "disabled")
        self.output_menu.entryconfigure(1, state=state)
        return popup_menu(self.output_menu, event.x_root, event.y_root)

    def report_error(self, _type, value, _traceback):
        dialogs.showerror("SSH Workflow", str(value), parent=self.root)

    def for_row(self, tree, iid, action):
        def invoke():
            tree.selection_set(iid)
            tree.focus(iid)
            action()
        return invoke

    def host_menu(self, menu, iid):
        row_action = lambda action: self.for_row(self.host_list, iid, action)
        row = self.host_rows[iid]
        if iid in self.hosts:
            menu.add_command(
                label=tr("Öppna terminal"), icon="terminal", shortcut="Ctrl+T", command=lambda: self.terminal(iid),
                state="disabled" if row.invalid_route else "normal",
            )
            menu.add_command(
                label=tr("Öppna filöverföring"), icon="folder", command=lambda: self.open_file_transfer(iid),
                state="disabled" if row.invalid_route else "normal",
            )
            menu.add_command(
                label=tr("Öppna i WinSCP"), icon="external", command=lambda: self.open_winscp(iid),
                state="disabled" if row.invalid_route else "normal",
            )
            menu.add_command(
                label=tr("Kör alla tester"), icon="run", shortcut="Ctrl+Shift+R", command=lambda: self.run("suite"),
                state="disabled" if self.busy or row.invalid_route or not any(self.books.values()) else "normal",
            )
            if (self.terminals_for_host(iid) or self.file_views_for_host(iid)
                    or self.winscp_for_host(iid) or iid in self.ssh.pool.held()):
                menu.add_command(
                    label=tr("Koppla från"), command=lambda: self.disconnect_host(iid), icon="stop",
                )
            menu.add_separator()
            menu.add_command(label=tr("Redigera…"), command=row_action(self.edit_selected), icon="edit", shortcut="Ctrl+E")
            menu.add_command(label=tr("Lösenord…"), command=row_action(self.edit_password), icon="key")
            self.favorite_command(menu, "hosts", iid)
            clone = lambda: self.edit_host(self.hosts[iid], clone=True)
        else:
            menu.add_command(label=tr("Ny server"), command=row_action(lambda: self.edit_host(None)), icon="add")
            menu.add_command(label=tr("Ny undermapp"), command=row_action(self.edit_folder), icon="folder")
            menu.add_separator()
            menu.add_command(label=tr("Redigera…"), command=row_action(self.edit_selected), icon="edit", shortcut="Ctrl+E")
            clone = lambda: self.edit_folder(row.folder, clone=True)
        menu.add_command(label=tr("Duplicera…"), command=clone, icon="copy")
        menu.add_separator()
        menu.add_command(label=tr("Ta bort"), command=self.remove_selected, icon="remove", shortcut="Delete")

    def book_menu(self, menu, iid):
        self.favorite_command(menu, "books", iid)
        row_action = lambda action: self.for_row(self.book_list, iid, action)
        menu.add_command(
            label=tr("Kör arbetsbok"), command=row_action(lambda: self.run("book")), icon="run", shortcut="Ctrl+R",
            state="disabled" if self.busy else "normal",
        )
        menu.add_command(label=tr("Tilldela servrar…"), command=row_action(self.assign_book), icon="server")
        menu.add_command(label=tr("Kategori…"), command=lambda: self.set_book_category(Path(iid)), icon="category")
        book_targets = self.assignments.book_targets(Path(iid))
        menu.add_command(
            label=tr("Kopiera servrar"), icon="copy", command=lambda: self.copy_targets(book_targets),
            state="normal" if book_targets else "disabled",
        )
        menu.add_command(
            label=self.paste_label(), icon="paste", command=row_action(lambda: self.paste_targets_to_book(Path(iid))),
            state="normal" if self.copied_targets else "disabled",
        )
        menu.add_separator()
        menu.add_command(label=tr("Redigera…"), command=row_action(self.edit_book), icon="edit", shortcut="Ctrl+E")
        menu.add_command(label=tr("Duplicera…"), command=row_action(lambda: self.edit_book(clone=True)), icon="copy")
        menu.add_command(
            label=tr("Ta ur testsviten") if self.books[Path(iid)] else tr("Lägg till i testsviten"),
            command=row_action(self.toggle_suite),
        )
        menu.add_separator()
        menu.add_command(label=tr("Ta bort"), command=self.remove_books, icon="remove", shortcut="Delete")

    def cell_menu(self, menu, iid):
        menu.add_command(
            label=tr("Kör vald cell"), command=lambda: self.run("cell"), icon="run", shortcut="Ctrl+R",
            state="disabled" if self.busy else "normal",
        )
        menu.add_command(label=tr("Tilldela servrar…"), command=lambda: self.assign_cell(int(iid)), icon="server")
        targets = self.cell_targets_for(int(iid))
        menu.add_command(
            label=tr("Kopiera servrar"), icon="copy", command=lambda: self.copy_targets(targets),
            state="normal" if targets else "disabled",
        )
        menu.add_command(
            label=self.paste_label(), icon="paste", command=lambda: self.paste_targets_to_cell(int(iid)),
            state="normal" if self.copied_targets else "disabled",
        )
        menu.add_command(label=tr("Förväntat resultat…"), command=lambda: self.edit_rules(int(iid)), icon="check")
        menu.add_separator()
        menu.add_command(
            label=tr("Redigera cell…"), command=lambda: self.edit_book(cell=int(iid)), icon="edit", shortcut="Ctrl+E",
        )
        menu.add_command(
            label=tr("Duplicera cell…"), command=lambda: self.edit_book(cell=int(iid), cell_action="clone"), icon="copy",
        )
        menu.add_separator()
        menu.add_command(
            label=tr("Ta bort cell…"), command=lambda: self.edit_book(cell=int(iid), cell_action="remove"),
            icon="remove", shortcut="Delete",
        )

    def open_host_row(self, event):
        iid = self.host_list.identify_row(event.y)
        if iid in self.hosts and not self.host_list.identify_element(event.x, event.y).endswith("indicator"):
            self.host_list.selection_set(iid)
            self.host_list.focus(iid)
            self.terminal(iid)
            return "break"
        return None

    def visible_hosts(self):
        return tuple(iid for iid in self.host_list.selection() if iid in self.hosts)

    def selected_hosts(self):
        return self.visible_hosts() + self.hidden_hosts

    def refresh_hosts(self):
        selected = self.host_list.selection() + self.hidden_hosts
        if not self.filtering_hosts:
            self.open_branches.update(
                (iid, self.host_list.item(iid, "open")) for iid in self.host_rows
                if self.host_list.exists(iid) and self.host_list.get_children(iid)
            )
        self.host_list.delete(*self.host_list.get_children())
        self.host_rows = server_rows(self.hosts, self.folders)
        self.effective_hosts = {
            iid: effective_host(host, self.host_rows, self.folder_auth) if self.folder_auth else host
            for iid, host in self.hosts.items()
        }
        terms = self.search_terms("hosts")
        self.filtering_hosts = bool(terms)
        included = set(self.host_rows) if not terms else set()
        if terms:
            for iid, row in self.host_rows.items():
                value = self.hosts[iid].address if iid in self.hosts else row.folder[1]
                lineage = [iid]
                parent = row.parent
                while parent:
                    lineage.append(parent)
                    parent = self.host_rows[parent].parent
                names = " ".join(self.host_rows[item].name for item in lineage)
                if all(word in f"{names} {value}".casefold() for word in terms):
                    included.update(lineage)
        children = defaultdict(list)
        for iid, row in self.host_rows.items():
            if iid in included:
                children[row.parent].append(iid)
        for branch in children.values():
            branch.sort(key=self.sort_key)

        remaining = list(reversed(children[""]))
        while remaining:
            iid = remaining.pop()
            row = self.host_rows[iid]
            opened = True if terms else self.open_branches.get(iid, True)
            self.host_list.insert(
                row.parent, "end", iid=iid,
                text=row.name,
                image=self.folder_image(row, opened and bool(children[iid])) if iid not in self.hosts
                else self.server_icons["offline"], open=opened,
                tags=() if iid in self.hosts else ("folder",),
            )
            if iid in self.hosts:
                self.show_connection_state(iid)
            remaining.extend(reversed(children[iid]))
        self.hidden_hosts = tuple(iid for iid in selected if iid in self.hosts and iid not in included)
        self.host_list.selection_set([iid for iid in selected if iid in included])
        self.host_marks.schedule()
        self.host_fit.schedule()
        self.update_sidebar_count()
        if getattr(self, "quick_index", None) is not None:
            self.update_quick_summary()  # Server names, routes or assignments may have changed.

    def connection_changed(self, host, session, state):
        self.events.put(("connection", (host, session, state)))

    def show_connection_state(self, iid):
        if not self.host_list.exists(iid):
            return
        host = self.effective_hosts[iid]
        status = self.connection_states.get(target_name(host), {}).values()
        if "connected" in status:
            icon = "connected"
        elif "connecting" in status:
            icon = "connecting"
        elif self.host_rows[iid].invalid_route:
            icon = "invalid"
        else:
            icon = "offline"
        # The state is the app's own SSH session, never a claim about the server's health.
        label = tr(CONNECTION_STATES[icon][2])
        hover = ("hover",) if "hover" in self.host_list.item(iid, "tags") else ()
        self.host_list.item(
            iid, image=self.server_image(iid, icon), values=(host.address, label),
            tags=((icon,) if icon in ("connected", "invalid") else ()) + hover,
        )

    def refresh_books(self, selected=None):
        self.book_list.delete(*self.book_list.get_children())
        terms = self.search_terms("books")
        choice = self.category_filter.get()
        for book, in_suite in self.books.items():
            if book != selected and not all(term in book.name.casefold() for term in terms):
                continue
            if not categories.matches(self.book_categories.get(str(book), ""), choice):
                continue
            self.book_list.insert(
                "", "end", iid=str(book), text=book_name(book),
                image=self.book_image(book, in_suite), values=("●" if in_suite else "·",),
                tags=("included",) if in_suite else (),
            )
        if selected in self.books and self.book_list.exists(str(selected)):
            self.book_list.selection_set(str(selected))
        self.book_fit.schedule()
        self.show_book()
        self.update_book_context()
        self.update_sidebar_count()

    def update_settings(
        self, hosts, books, folders=None, folder_auth=None, assignments=None, order=None, expectations=None,
        book_categories=None, item_icon_choices=None, book_risks=None,
    ):
        choices = self.folders if folders is None else folders
        folders = {(anchor, path) for anchor, path in choices if not anchor or anchor in hosts}
        auth = self.folder_auth if folder_auth is None else folder_auth
        folder_auth = {folder: rule for folder, rule in auth.items() if folder in folders}
        current_targets = {target_name(host) for host in hosts.values()}
        removed = []
        try:
            for host in self.hosts.values():
                if target_name(host) not in current_targets:
                    record = self.credentials.record(host)
                    if record is not None:
                        self.credentials.remove(host)
                        removed.append((host, record))
            # Assignments to servers, folders or workbooks that no longer exist are dropped.
            known_folders = {row.folder for row in server_rows(hosts, folders).values() if row.folder}
            assignments = (self.assignments if assignments is None else assignments).pruned(hosts, known_folders, books)
            order = [
                key for key in (self.order if order is None else order)
                if (key[0] == "server" and key[1] in hosts) or (key[0] == "folder" and (key[1], key[2]) in known_folders)
            ]
            expectations = (self.expectations if expectations is None else expectations).pruned(books)
            names = {str(book) for book in books}
            # Icons for servers, folders or workbooks that no longer exist are dropped.
            choices = {
                key: value for key, value in (self.item_icons if item_icon_choices is None else item_icon_choices).items()
                if (key[0] == "server" and key[1] in hosts) or (key[0] == "book" and key[1] in names)
                or (key[0] == "folder" and (key[1], key[2]) in known_folders)
            }
            book_categories = {
                book: name for book, name in (self.book_categories if book_categories is None else book_categories).items()
                if book in names and name
            }
            levels = self.book_risks if book_risks is None else book_risks
            levels = {k: v for k, v in levels.items() if k in names and v}
            save_settings(
                self.settings, hosts, books, book_risks=levels, folders=folders, folder_auth=folder_auth,
                assignments=assignments.dump(), order=dump_order(order), expectations=expectations.dump(),
                book_categories=book_categories,
                item_icons=item_icons.dump_item_icons(choices),
            )
        except (OSError, ValueError):
            for host, (user, password) in removed:
                self.credentials.save(host, password, user=user)
            raise
        for key in self.hosts.keys() - hosts.keys():
            self.replace_shortcut("hosts", key)
        for book in self.books.keys() - books.keys():
            self.replace_shortcut("books", str(book))
        self.hosts, self.books, self.folders, self.folder_auth = hosts, books, folders, folder_auth
        self.assignments = assignments
        self.order = order
        self.expectations = expectations
        self.book_risks = levels
        self.book_categories = book_categories
        self.item_icons = choices

    def selected_book(self):
        selection = self.book_list.selection()
        return Path(selection[0]) if selection else None

    def edit_book(self, *, new=False, clone=False, cell=None, cell_action=None):
        if not new and len(self.book_list.selection()) != 1:
            raise ValueError(tr("Välj en arbetsbok att redigera."))
        original = None if new else self.selected_book()
        directory = self.settings.parent / "workbooks"
        risk = self.book_risks.get(str(original), "")
        if clone:
            names = [book.stem for book in self.books]
            if directory.is_dir():
                names.extend(book.stem for book in directory.glob("*.sshbook"))
            editor = WorkbookEditor(
                self.root, directory, None,
                lambda saved, _numbers=None: self.book_saved(saved, None, icon=editor.icon_field.value,
                                                                 risk=editor.get_risk()), risk=risk,
                template=original, suggested_name=copy_name(original.stem, names),
                icon=self.item_icons.get(("book", str(original))), icon_copied=True,
            )
        else:
            editor = WorkbookEditor(
                self.root, directory, original,
                lambda saved, numbers=None: self.book_saved(saved, original, numbers, icon=editor.icon_field.value,
                                                                         risk=editor.get_risk()), risk=risk,
                icon=self.item_icons.get(("book", str(original))) if original else None,
            )
        if cell is not None:
            shown = next((check for check in self.checks if check.number == cell), None)
            current = next((check for check in parse_checks(editor.cells) if check.number == cell), None)
            if shown is None or current != shown or not editor.focus_cell(cell):
                editor.window.destroy()
                self.show_book(reload=True)
                raise ValueError(tr("Arbetsboken har ändrats. Välj cellen igen."))
            if cell_action == "clone":
                editor.duplicate_cell()
            elif cell_action == "remove":
                editor.remove_cell()

    def book_saved(self, path, original, numbers=None, *, icon=None, risk=None):
        listed = next((book for book in self.books if book == path), None)
        if listed is None and original is not None and original in self.books and original.resolve() == path:
            listed = original
        if listed is None:
            self.update_settings(self.hosts, self.books | {path: False})
        elif numbers is not None and original is not None and original.resolve() == path:
            # Cell assignments follow cells that were moved or removed in the editor.
            checks = load_checks(path)
            assignments = self.assignments.renumbered(listed, checks, numbers)
            expectations = self.expectations.renumbered(listed, checks, numbers)
            if assignments.dump() != self.assignments.dump() or expectations.dump() != self.expectations.dump():
                self.update_settings(self.hosts, self.books, assignments=assignments, expectations=expectations)
        key = str(listed or path)
        if risk is not None and risk != self.book_risks.get(key, ""):
            self.update_settings(self.hosts, self.books, book_risks=self.book_risks | {key: risk})
        self.apply_item_icon(("book", key), icon)
        self.preview_book = None
        self.refresh_books(listed or path)
        self.show_sidebar_tab("books")
        self.status.set(tr("Arbetsboken {0} sparades.", path.name))

    def add_books(self):
        paths = filedialog.askopenfilenames(parent=self.root, filetypes=[(tr("SSH Workflow-arbetsbok"), "*.sshbook")])
        if not paths:
            return
        books = self.books.copy()
        for name in paths:
            path = Path(name).resolve()
            load_checks(path)
            books.setdefault(path, False)
        self.update_settings(self.hosts, books)
        self.refresh_books(Path(paths[0]).resolve())
        self.show_sidebar_tab("books")

    def toggle_suite(self):
        if len(self.book_list.selection()) != 1:
            raise ValueError(tr("Välj en arbetsbok."))
        book = self.selected_book()
        included = not self.books[book]
        if included and not dialogs.askyesno(
            tr("Lägg till i testsviten"),
            tr("Arbetsboken kan innehålla kommandon som ändrar servern. Lägg till den i Kör alla tester?"),
            parent=self.root,
        ):
            return
        self.update_settings(self.hosts, self.books | {book: included})
        self.refresh_books(book)

    def remove_books(self):
        selected = {Path(path) for path in self.book_list.selection()}
        if not selected:
            raise ValueError(tr("Välj minst en arbetsbok."))
        if dialogs.askyesno(
            tr("Ta bort arbetsböcker"),
            tr("Ta bort {0} arbetsböcker ur appen och testsviten? Filerna ligger kvar på disken.", len(selected)),
            parent=self.root,
        ):
            self.update_settings(self.hosts, {path: included for path, included in self.books.items() if path not in selected})
            self.refresh_books()
            self.status.set(tr("Tog bort {0} arbetsböcker ur appen.", len(selected)))

    def show_book(self, _event=None, *, reload=False):
        book = self.selected_book()
        if book == self.preview_book and not reload:
            return
        self.preview_book = None
        self.checks = []
        self.book_description_full = ""
        try:
            if book:
                self.checks = load_checks(book)
                self.preview_book = book
                self.used("books", str(book))
                self.book_description_full = "\n".join(load_description(book))
        finally:
            self.book_description = " · ".join(self.book_description_full.splitlines())
            if self.book_description:
                self.description_label.grid()
            else:
                self.description_label.grid_remove()
            self.refresh_description()
            self.refresh_commands()

    def refresh_commands(self):
        terms = self.search_terms("books")
        checks = [check for check in self.checks if all(
            word in f"{check.number} {check.source}".casefold() for word in terms
        )]
        if not self.preview_book:
            empty = tr("Öppna en arbetsbok för att visa dess kommandon.")
        elif self.checks and not checks:
            empty = tr("Inga celler matchar sökningen i den här arbetsboken.")
        else:
            empty = tr("Arbetsboken har inga körbara celler.")
        self.commands.assignment_info = self.assignment_info()
        self.commands.on_assign = self.assign_cell
        self.commands.rule_info = self.expectations.for_cells(self.preview_book, self.checks) if self.preview_book else {}
        self.commands.on_rules = self.edit_rules
        self.commands.positions = {check.number: place for place, check in enumerate(self.checks, 1)}
        self.commands.set_commands(checks, selected=self.commands.selected, empty=empty)

    def preview(self, check):
        # Host rules, interpreter and support notes are shown as metadata beside the script.
        self.commands.show_preview(check)
        # A cell the app cannot run gets no run button; its card explains why.
        self.run_cell.configure(state="normal" if check and not check.unsupported and not self.busy else "disabled")
        self.commands.show_results(self.recent_runs.get((self.preview_book, check), ()))
        self.update_breadcrumb()

    def update_breadcrumb(self, _event=None):
        try:
            self.show_run_targets()
        finally:
            self.update_book_pills()
            self.update_sidebar_count()
            if getattr(self, "quick_workspace_visible", False):
                self.update_quick_summary()  # The servers marked in the sidebar may be the action's servers.

    def update_book_context(self):
        """The line above the title: what is open, its category and whether it is in the test suite."""
        parts = [tr("ARBETSBOK")]
        book = self.preview_book
        if book is not None:
            if str(book) in self.book_risks:
                parts.append(risk_name(self.book_risks[str(book)]).upper())
            category = self.book_categories.get(str(book), "")
            if category:
                parts.append(category.upper())
            if self.books.get(book):
                parts.append(tr("I testsviten").upper())
        text = " · ".join(parts)
        if self.eyebrow.cget("text") != text:
            self.eyebrow.configure(text=text)

    def show_run_targets(self):
        self.update_book_context()
        selected = self.selected_hosts()
        book = self.preview_book.name if self.preview_book else tr("Ingen arbetsbok vald")
        choice = self.item_icons.get(("book", str(self.preview_book))) if self.preview_book else None
        self.title_icon.configure(image=self.icons.get(
            choice[0] if choice else "book", item_icons.color_value(choice[1], MUTED) if choice else MUTED))
        if self.preview_book:
            title = self.preview_book.stem if self.preview_book.suffix.casefold() == ".sshbook" else book
            self.book_title.set(title)
            self.title_label.configure(style="Title.TLabel")
        else:
            self.book_title.set(tr("Ingen arbetsbok vald"))
            self.title_label.configure(style="TitleEmpty.TLabel")
        path = ""
        book_targets = self.assignments.book_targets(self.preview_book) if self.preview_book else ()
        self.assign_button.configure(state="normal" if self.preview_book else "disabled")
        if book_targets:
            hosts = resolve_targets(book_targets, self.hosts, self.host_rows)
            context = tr("{0} tilldelade servrar", len(hosts))
            self.target_icon.configure(image=self.icons.get("server", ACCENT_TEXT, pad=(0, max(6, px(6)))))
            self.target_name.configure(
                text=tr("1 tilldelad server") if len(hosts) == 1 else tr("{0} tilldelade servrar", len(hosts)),
                style="ContextStrong.TLabel",
            )
            path = describe_targets(book_targets, self.host_rows, limit=6)
            self.target_tip = tr("Arbetsboken körs mot:\n") + "\n".join(hosts[:20]) + ("\n…" if len(hosts) > 20 else "")
            self.show_target_path(path)
            self.breadcrumb.set(f"{context}  /  {book}")
            return
        if len(selected) == 1:
            host = selected[0]
            segments = [self.host_rows[host].name]
            while parent := self.host_rows[host].parent:
                segments.append(self.host_rows[parent].name)
                host = parent
            context = " / ".join(reversed(segments))
            name = segments[0]
            path = " / ".join(reversed(segments[1:]))
            icon = self.host_list.item(selected[0], "image") if self.host_list.exists(selected[0]) else ""
            self.target_icon.configure(image=icon or self.server_icons["offline"])
            self.target_name.configure(text=name, style="ContextStrong.TLabel")
            self.target_tip = tr("Körmål: {0}\n{1}", selected[0], self.host_list.set(selected[0], 'state'))
        elif selected:
            context = tr("{0} servrar", len(selected))
            names = [self.host_rows[iid].name for iid in selected]
            self.target_icon.configure(image=self.server_icons["offline"])
            self.target_name.configure(text=tr("{0} servrar valda", len(selected)), style="ContextStrong.TLabel")
            path = ", ".join(names)
            self.target_tip = tr("Körmål:\n") + "\n".join(selected[:20]) + ("\n…" if len(selected) > 20 else "")
        else:
            context = ""
            self.target_icon.configure(image=self.icons.get("info", DIM, pad=(0, max(6, px(6)))))
            self.target_name.configure(text=tr("Ingen server vald"), style="Context.TLabel")
            path = tr("Välj servrar i sidopanelen eller tilldela servrar till arbetsboken.")
            self.target_tip = ""
        self.show_target_path(path)
        self.breadcrumb.set(f"{context}  /  {book}" if context else book)

    def show_target_path(self, text):
        self.target_path_text = text
        self.fit_target_row()

    def fit_target_row(self):
        """Fit the server line under the title to the room left of the run buttons.

        When it is narrow, Tilldela servrar and Välj servrar show only their icons (their tooltips
        still name them) and the server path is shortened with "…".
        """
        header = self.book_header
        room = header.winfo_width() - self.header_actions.winfo_reqwidth() - px(16)
        if header.winfo_width() <= 1:
            room = px(560)
        measure = font.nametofont(SMALL_SEMIBOLD).measure
        buttons = [button for button in (self.assign_button, self.pick_hosts_button) if button.winfo_manager()]
        base = self.target_icon.winfo_reqwidth() + self.target_name.winfo_reqwidth()
        if self.busy_chip.winfo_manager():
            base += self.busy_chip.winfo_reqwidth() + px(12)

        def full_width(button):
            width = button.winfo_reqwidth()
            return width if str(button.cget("compound")) == "left" else width + measure(button.cget("text")) + px(6)

        compact = base + sum(full_width(button) + px(8) for button in buttons) + px(80) > room
        for button in (self.assign_button, self.pick_hosts_button):
            wanted = "image" if compact else "left"
            if str(button.cget("compound")) != wanted:
                button.configure(compound=wanted)
        used = base + sum(
            (button.winfo_reqwidth() if not compact else px(30)) + px(8) for button in buttons)
        text = fit_text(SMALL_FONT, getattr(self, "target_path_text", ""), room - used - px(12))
        if self.target_path.cget("text") != text:
            self.target_path.configure(text=text)

    def open_file_transfer(self, iid):
        chain = route(self.effective_hosts, iid)
        self.used("hosts", iid)
        for view in self.file_views:
            if view.chain == chain:
                self.restore_file_view(view)
                return
        view = SFTPView(self.root, self.ssh, chain, self.terminal_prompt_lock, self.file_view_closed,
                        self.settings.with_name("bookmarks.json"))
        self.file_views.add(view)
        self.update_file_view_indicators()

        def visibility_changed(event):
            if event.widget is view:
                # The window manager updates the iconic state around the map/unmap event.
                self.root.after_idle(self.update_file_view_tab, view)

        view.bind("<Map>", visibility_changed, add="+")
        view.bind("<Unmap>", visibility_changed, add="+")

    def restore_file_view(self, view):
        if view not in self.file_views:
            return
        view.deiconify()
        view.lift()
        view.focus_set()
        self.update_file_view_tab(view)

    def file_view_closed(self, view):
        self.file_views.discard(view)
        self.update_file_view_tab(view)
        self.update_file_view_indicators()

    def restore_server_file_view(self, iid):
        view = self.file_view_rows.get(iid)
        if view is not None:
            self.restore_file_view(view)

    def update_file_view_indicators(self):
        if not self.host_list.winfo_exists():
            return
        rows = {}
        badges = {}
        for view in self.file_views:
            host = view.route_ids[-1]
            summary = view.transfer_summary
            active = bool(summary)
            if host not in rows or (active and not badges[host][2]):
                rows[host] = view
                title = tr("Visa filöverföring för {0}", host)
                image = self.icons.get("folder", ACCENT_TEXT if active else MUTED, size=px(14))
                badges[host] = (image, f"{title}\n{summary}" if active else title, active, summary)
            tab = self.file_view_tabs.get(view)
            if tab is not None:
                self.update_file_tab_caption(view, tab)
        self.file_view_rows = rows
        self.host_marks.set_badges(badges)

    def update_file_tab_caption(self, view, tab):
        host = view.route_ids[-1].rsplit("/", 1)[-1]
        label = fit_text(SMALL_FONT, tr("Filer · {0}", host), px(130))
        if view.transfer_summary:
            label += f"  ·  {view.transfer_summary}"
        if tab.cget("text") != label:
            tab.configure(text=label)

    def update_file_view_tab(self, view):
        if not self.file_tab_strip.winfo_exists():
            return
        minimized = view in self.file_views and view.state() == "iconic"
        tab = self.file_view_tabs.get(view)
        if minimized and tab is None:
            host = view.route_ids[-1]
            tab = ttk.Button(
                self.file_tab_strip, style="StatusTab.TButton", compound="left",
                image=self.icons.get("folder", MUTED, size=px(13)), command=lambda: self.restore_file_view(view),
            )
            Tooltip(tab, tr("Visa filöverföring för {0}", host), below=False)
            self.file_view_tabs[view] = tab
            self.update_file_tab_caption(view, tab)
        elif not minimized and tab is not None:
            del self.file_view_tabs[view]
            tab.destroy()
        else:
            return
        for column, button in enumerate(self.file_view_tabs.values()):
            if column < 2:
                button.grid(row=0, column=column, padx=(px(4), 0))
            else:
                button.grid_remove()
        overflow = len(self.file_view_tabs) - 2
        if overflow > 0:
            self.more_file_tabs.configure(text=f"+{overflow}")
            self.more_file_tabs.grid(row=0, column=2, padx=(px(4), 0))
        else:
            self.more_file_tabs.grid_remove()

    def show_more_file_tabs(self):
        button = self.more_file_tabs
        menu = context_menu(button)
        for view in tuple(self.file_view_tabs)[2:]:
            title = view.title()
            if view.transfer_summary:
                title += f" · {view.transfer_summary}"
            menu.add_command(label=title, icon="folder", command=lambda view=view: self.restore_file_view(view))
        return popup_menu(menu, button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def winscp_for_host(self, iid):
        return [session for session in self.winscp_sessions if iid in session.route_ids and not session.stop.is_set()]

    def select_winscp_executable(self, *, parent=None):
        executable = self.winscp_executable
        initial = {"initialdir": str(executable.parent), "initialfile": executable.name} if executable else {}
        selected = filedialog.askopenfilename(
            parent=parent or self.root, title=tr("Välj WinSCP.exe"), filetypes=[("WinSCP", "WinSCP.exe")], **initial,
        )
        if not selected:
            return None
        executable = Path(selected)
        if not self.valid_winscp_executable(executable):
            raise ValueError(tr("Välj den installerade filen WinSCP.exe."))
        self.winscp_executable = executable
        self.save_window_state()
        self.status.set(tr("WinSCP-program valt."))
        return executable

    @staticmethod
    def valid_winscp_executable(executable):
        try:
            return (executable is not None and executable.is_absolute()
                    and executable.name.casefold() == "winscp.exe" and executable.is_file())
        except (OSError, ValueError):
            return False

    def open_winscp(self, iid):
        chain = route(self.effective_hosts, iid)
        executable = self.winscp_executable
        if not self.valid_winscp_executable(executable):
            executable = self.select_winscp_executable()
            if executable is None:
                return
        session = WinSCPSession(executable, self.ssh, chain, self.events)
        self.winscp_sessions.add(session)
        self.status.set(tr("Öppnar WinSCP för {0} …", iid))
        session.start()

    def terminal(self, iid=None):
        if iid is None:
            selected = self.visible_hosts()
            if len(selected) != 1:
                raise ValueError(tr("Välj en server för terminalen."))
            iid = selected[0]
        chain = route(self.effective_hosts, iid)
        self.used("hosts", iid)
        self.terminal_number += 1
        pane = TerminalPane(
            self.tabs, self.ssh, self.terminal_closed, self.terminal_number, iid, self.terminal_prompt_lock,
            on_disconnect=lambda pane: self.disconnect_host(iid, terminal=pane),
            on_settings=self.edit_terminal_settings,
            on_reconnect=lambda pane: pane.start(route(self.effective_hosts, pane.host_id)),
        )
        pane.display.bind("<Control-Shift-P>", lambda _: palette(self))
        self.terminals.append(pane)
        self.tabs.add(pane, text=pane.tab_title)
        self.tabs.select(pane)
        pane.start(chain)

    def terminal_tab_menu(self, page, event):
        pane = next((pane for pane in self.terminals if str(pane) == str(page)), None)
        if pane is None:
            return None
        menu = context_menu(self.tabs.buttons[str(page)])
        menu.add_command(label=tr("Terminalinställningar…"), command=self.edit_terminal_settings, icon="cog")
        menu.add_separator()
        menu.add_command(label=tr("Lossa till eget fönster"), command=pane.toggle_detached, icon="external")
        if pane.thread is None:
            menu.add_command(label=tr("Anslut igen"), command=pane.reconnect.invoke, icon="terminal")
        menu.add_command(
            label=pane.disconnect.cget("text"), command=pane.disconnect.invoke, icon="stop",
            state="normal" if pane.disconnect.instate(["!disabled"]) else "disabled",
        )
        if event.num == 3:
            return popup_menu(menu, event.x_root, event.y_root)
        button = self.tabs.buttons[str(page)]
        return popup_menu(menu, button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def edit_terminal_settings(self):
        terminal_settings.TerminalSettingsDialog(self.root, self.terminal_settings, self.save_terminal_settings)

    def save_terminal_settings(self, settings):
        terminal_settings.save(self.terminal_settings_file, settings)
        self.terminal_settings = settings
        terminal_pane.set_settings(settings)
        for pane in self.terminals:
            pane.apply_settings(settings)
        self.status.set(tr("Terminalinställningarna sparades och gäller alla terminaler."))

    def terminal_closed(self, pane, status):
        if not pane.detached:
            self.tabs.forget(pane)
        self.terminals.remove(pane)
        pane.destroy()
        self.status.set(status)

    def set_busy(self, busy):
        self.busy = busy
        for button in (self.run_book, self.run_suite):
            button.configure(state="disabled" if busy else "normal")
        self.run_quick_button.configure(state="disabled" if busy or self.selected_quick_index() is None else "normal")
        if not busy and self.quick_pills is not None:
            self.quick_pills_changed()  # No servers ticked: nothing to run.
        self.quick_stop.configure(state="normal" if busy else "disabled")
        selected = self.commands.selected
        self.run_cell.configure(state="normal" if selected and not selected.unsupported and not busy else "disabled")
        self.stop_run.configure(state="normal" if busy else "disabled")
        # While a run is going on, Stoppa takes the place of the run button.
        for run_button, stop_button in ((self.run_book, self.stop_run), (self.run_quick_button, self.quick_stop)):
            shown, hidden = (stop_button, run_button) if busy else (run_button, stop_button)
            if not shown.winfo_manager():
                shown.pack(side="left", after=hidden) if hidden.winfo_manager() else shown.pack(side="left")
            hidden.pack_forget()
        self.set_history_busy(busy)
        if not busy:
            self.book_pills_changed()  # No servers ticked: nothing to run.
        if busy:
            self.busy_chip.pack(side="right", padx=(px(12), 0))
            self.status.set(tr("Kör kontroller …"))
        else:
            self.busy_chip.pack_forget()
            self.update_status_icon()

    @staticmethod
    def clean_output(text):
        return re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text).replace("\x00", "")

    def poll(self):
        refresh = set()
        update_inline = False
        for _ in range(40):
            try:
                event, data = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "run_start":
                header_text, self.run_activity = data
                self.show_run_activity()
                self.section_start = self.output.index("end-1c")
                self.write(self.output, header_text)
                header = self.section_header(self.section_start)
                self.output.tag_add("run_header", header, f"{header} lineend")
            elif event == "result":
                self.write(self.output, self.clean_output(data))
            elif event == "check_run":
                run, completed, total = data
                if not run.ok and run.status != tr("Avbruten"):
                    kind = "deviation" if run.status == tr("Avvikelse") else "failed"
                    # A bound quick action may contain credentials. Read its form again on retry.
                    self.retry_items.append((kind, run.book, run.check if run.book else None,
                                             run.host_id, self.retry_routes[run.host_id]))
                if run.book is not None:
                    key = (run.book, run.check)
                    self.recent_runs[key].append(run)
                    update_inline |= key == (self.preview_book, self.commands.selected)
                label = run.action if run.book is None else self.cell_label(run.book, run.check)
                row = self.run_list.insert(
                    "", "end", text=run.host_id.rsplit("/", 1)[-1],
                    image=self.deviation_icon if run.status == tr("Avvikelse") else self.result_icons[run.ok],
                    values=(run.status, f"{run.elapsed_ms} ms", label),
                    tags=("deviation",) if run.status == tr("Avvikelse") else ("ok" if run.ok else "failed",),
                )
                self.results_empty.place_forget()
                if run.book is not None:
                    self.result_books[row] = book_name(run.book)
                self.add_result_section(row, run)
                if self.run_list.exists(row) and self.run_list.parent(row) == "" and row in self.run_list.get_children():
                    self.run_list.see(row)
                if run.tables:
                    self.add_result_tables(run)
                self.run_summary.set(tr("{0} av {1} slutförda", completed, total))
            elif event == "done":
                self.set_busy(False)
                self.status.set(data)
                self.overview.render()
                self.overview.start = None
                self.remember_run(data)
                self.update_retry_buttons()
            elif event == "prompt":
                if not self.terminal_prompt_lock.acquire(blocking=False):
                    self.events.put((event, data))
                    break
                try:
                    self.show_run_prompt(*data)
                finally:
                    self.terminal_prompt_lock.release()
            elif event == "winscp_prompt":
                session, details, answer, done = data
                if session.stop.is_set():
                    continue
                if not self.terminal_prompt_lock.acquire(blocking=False):
                    self.events.put((event, data))
                    break
                value = None
                try:
                    value = ask_ssh_prompt(self.root, "WinSCP · SSH-tunnel", *details)
                finally:
                    self.terminal_prompt_lock.release()
                    answer.append(value)
                    done.set()
            elif event == "winscp_status":
                self.status.set(data)
            elif event == "winscp_error":
                self.status.set("WinSCP-anslutningen misslyckades.")
                dialogs.showerror("WinSCP", data, parent=self.root)
            elif event == "winscp_done":
                self.winscp_sessions.discard(data)
            elif event == "connection":
                host, session, state = data
                key = target_name(host)
                if state is None:
                    sessions = self.connection_states.get(key, {})
                    sessions.pop(session, None)
                    if not sessions:
                        self.connection_states.pop(key, None)
                else:
                    self.connection_states.setdefault(key, {})[session] = state
                refresh.add(host.id)
        if update_inline:
            self.commands.show_results(self.recent_runs[(self.preview_book, self.commands.selected)])
        for iid in refresh.intersection(self.hosts):
            self.show_connection_state(iid)
        if refresh:
            self.update_session_summary()
            if set(self.selected_hosts()) & refresh:
                self.update_breadcrumb()
        if self.overview.start and self.overview.tick_due():
            self.overview.render()
        if self.file_views:
            self.update_file_view_indicators()
        # About once a minute, close run targets that have not been used for a while.
        now = perf_counter()
        if now >= getattr(self, "next_idle_check", 0):
            self.next_idle_check = now + 60
            self.ssh.pool.expire_idle()
        self.poll_job = self.root.after(100, self.poll)

    def remember_geometry(self, event):
        # The size to restore is the normal (not maximized) one, so track it while the window is normal.
        if event.widget is self.root and self.root.state() == "normal":
            self.normal_geometry = self.root.wm_geometry()

    def restore_view_state(self):
        """Bring back the view from last time: selected servers, open cell, sidebar tab and quick action."""
        saved = self.saved_window
        hosts = saved.get("selected_hosts")
        if isinstance(hosts, list):
            self.host_list.selection_set([iid for iid in hosts if isinstance(iid, str) and self.host_list.exists(iid)])
            self.update_breadcrumb()
        cell = saved.get("cell")
        if self.preview_book is not None and str(self.preview_book) == saved.get("book") and isinstance(cell, int):
            check = next((check for check in self.checks if check.number == cell), None)
            if check is not None and check in self.commands.cards:
                self.commands.select(check)
        if saved.get("only_problems") is True:
            self.only_problems.set(True)
        title = saved.get("quick_action")
        index = next((number for number, action in enumerate(self.quick_actions) if action.title == title), None)
        if index is not None and self.quick_list.exists(str(index)):
            self.quick_list.selection_set(str(index))
            self.quick_list.focus(str(index))
            self.show_quick_action()
        tab = self.startup_sidebar_tab or saved.get("sidebar_tab")
        if isinstance(tab, str) and tab in self.sidebar_pages and tab != self.sidebar_tab:
            self.show_sidebar_tab(tab)

    def branch_state(self):
        """Open or closed for every folder and server with children; a search shows all open, so keep the last."""
        branches = dict(self.open_branches)
        if not self.filtering_hosts:
            for iid in self.host_rows:
                if self.host_list.exists(iid) and self.host_list.get_children(iid):
                    branches[iid] = str(self.host_list.item(iid, "open")).casefold() in ("1", "true")
        return {iid: opened for iid, opened in branches.items() if iid in self.host_rows}

    def save_window_state(self):
        quick = self.selected_quick_index()
        state = {
            "geometry": self.normal_geometry or self.root.wm_geometry(),
            "zoomed": self.root.state() == "zoomed",
            "sidebar": self.columns.sashpos(0),
            "category": self.category_filter.get(),
            "sidebar_tab": self.sidebar_tab,
            "startup_sidebar_tab": self.startup_sidebar_tab,
            "language": self.preferred_language,
            "password_generator": asdict(self.password_options),
            "open_branches": self.branch_state(),
            "selected_hosts": list(self.selected_hosts()),
            "favorites": self.favorites, "recent_items": self.recent_items,
            "book": str(self.preview_book) if self.preview_book else None,
            "cell": self.commands.selected.number if self.commands.selected else None,
            "quick_action": self.quick_actions[quick].title if quick is not None and quick < len(
                self.quick_actions) else None,
            "only_problems": self.only_problems.get(),
            "pills_collapsed": self.pills_collapsed,
            "winscp_executable": str(self.winscp_executable) if self.winscp_executable is not None else None,
        }
        return window_state.save(self.window_file, state)

    def save_password_options(self, options):
        options.character_groups()
        previous = self.password_options
        self.password_options = options
        if not self.save_window_state():
            self.password_options = previous
            raise OSError(tr("Kunde inte spara lösenordsinställningarna."))

    def close(self):
        if self.busy:
            dialogs.showinfo(tr("Körning pågår"), tr("Stoppa eller invänta körningen innan du stänger appen."), parent=self.root)
        else:
            if any(view.transferring for view in self.file_views) and not dialogs.askyesno(
                tr("Avbryt filöverföring"), tr("En filöverföring pågår. Vill du avbryta och stänga appen?"), parent=self.root,
            ):
                return
            self.save_window_state()
            for view in tuple(self.file_views):
                view.destroy()
            for pane in self.terminals:
                pane.close(keep_view=True)
            for session in self.winscp_sessions:
                session.stop.set()
            self.ssh.pool.close_all(wait=False)
            self.root.after_cancel(self.poll_job)
            self.root.destroy()


def main():
    # The data folder keeps its original name so existing settings and workbooks are found after the rename.
    directory = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "SSHConnectStandalone"
    enable_windows_dpi()
    root = tk.Tk()
    try:
        App(root, directory / "settings.json")
    except (OSError, ValueError, TypeError, KeyError) as error:
        root.withdraw()
        dialogs.showerror(tr("Kunde inte läsa appens inställningar"), str(error), parent=root)
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
