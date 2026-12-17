from __future__ import annotations

import queue
import re
import socket
import threading
import time
import tkinter as tk
from collections import deque
from itertools import chain, islice
from tkinter import font, ttk

import paramiko
import pyte

from i18n import tr
import dialogs
from icons import icon_set
from ssh_session import ConnectionCancelled
from terminal_settings import TerminalSettings
from theme import (
    BACKGROUND as PAGE_BACKGROUND, CONNECTING, DISCONNECTED, ERROR_TEXT, MUTED, TERMINAL_EDGE, TERMINAL_FONT,
    SUCCESS, TERMINAL_BACKGROUND, native_window, px,
)
from ui_actions import Tooltip, ask_ssh_prompt, context_menu, popup_menu


# Nord ANSI palette (the terminal only; the rest of the app keeps its own theme).
PALETTE = {
    "black": "#3b4252", "red": "#bf616a", "green": "#a3be8c", "brown": "#ebcb8b",
    "blue": "#81a1c1", "magenta": "#b48ead", "cyan": "#88c0d0", "white": "#e5e9f0",
    "brightblack": "#4c566a", "brightred": "#bf616a", "brightgreen": "#a3be8c",
    "brightbrown": "#ebcb8b", "brightblue": "#81a1c1", "brightmagenta": "#b48ead",
    "brightcyan": "#8fbcbb", "brightwhite": "#eceff4",
}
PALETTE["bfightmagenta"] = PALETTE["brightmagenta"]  # pyte spells this colour name with a typo.
BRIGHT = {name: "bright" + name for name in ("black", "red", "green", "brown", "blue", "magenta", "cyan", "white")}
SELECTION = "#434c5e"
CURSOR_IDLE = "#4c566a"
CURSOR = "#d8dee9"
LINE_SPACING = 1
KEYS = {
    "Return": "\r", "KP_Enter": "\r", "BackSpace": "\x7f", "Escape": "\x1b",
    "Tab": "\t", "ISO_Left_Tab": "\x1b[Z", "Insert": "\x1b[2~", "Delete": "\x1b[3~",
    "Home": "\x1b[H", "End": "\x1b[F", "Prior": "\x1b[5~", "Next": "\x1b[6~",
    "F1": "\x1bOP", "F2": "\x1bOQ", "F3": "\x1bOR", "F4": "\x1bOS",
    "F5": "\x1b[15~", "F6": "\x1b[17~", "F7": "\x1b[18~", "F8": "\x1b[19~",
    "F9": "\x1b[20~", "F10": "\x1b[21~", "F11": "\x1b[23~", "F12": "\x1b[24~",
}
ARROWS = {"Up": "A", "Down": "B", "Right": "C", "Left": "D"}
BACKGROUND = TERMINAL_BACKGROUND
FOREGROUND = "#d8dee9"
# Shared by every terminal; the app replaces it when the user saves new terminal settings.
SETTINGS = TerminalSettings()
TABLE_BORDER = re.compile(r"\+(?:-+\+)+")
TABLE_JUNCTIONS = {
    (False, True): "┌┬┐", (True, True): "├┼┤", (True, False): "└┴┘",
}


def set_settings(settings):
    global SETTINGS
    SETTINGS = settings


def table_drawings(lines):
    """Return visual replacements by row and terminal column for bordered tables."""
    drawings = {}
    for row, border in enumerate(lines):
        if not TABLE_BORDER.fullmatch(border):
            continue
        columns = tuple(column for column, char in enumerate(border) if char == "+")

        def matches(index):
            if not 0 <= index < len(lines):
                return False
            text = lines[index]
            return len(text) == len(border) and all(text[column] == "|" for column in columns)

        above, below = matches(row - 1), matches(row + 1)
        if not (above or below):
            continue
        left, middle, right = TABLE_JUNCTIONS[above, below]
        rule = dict.fromkeys(range(len(border)), "─")
        rule.update(dict.fromkeys(columns[1:-1], middle))
        rule[0], rule[columns[-1]] = left, right
        drawings[row] = (rule, False)

        pipes = dict.fromkeys(columns, "│")
        header = row + 1 if not above and row + 2 < len(lines) and lines[row + 2] == border else None
        for direction in (-1, 1):
            index = row + direction
            while index not in drawings and matches(index):
                drawings[index] = (pipes, index == header)
                index += direction
    return drawings


class TerminalScreen(pyte.HistoryScreen):
    """A pyte screen whose lines have stable numbers.

    Line numbers count every line since the session started, so a selection keeps pointing at the same text when
    the view scrolls or new output pushes old lines into the scrollback. The document is the scrollback above the
    view, the screen, then the lines below a view that is scrolled back.
    """

    def __init__(self, columns, rows, send, history=1500):
        self.dropped = 0  # Lines that have left the scrollback (or were cleared), so line numbers stay stable.
        super().__init__(columns, rows, history=history)
        self.send = send

    @property
    def first_visible(self):
        """Line number of the top row in the view."""
        return self.dropped + len(self.history.top)

    def rows_between(self, first, last):
        """Yield numbered terminal rows in the selected range that are still retained."""
        first = max(first, self.dropped)
        document = chain(self.history.top, (self.buffer[row] for row in range(self.lines)), self.history.bottom)
        return enumerate(islice(document, first - self.dropped, max(first, last + 1) - self.dropped), first)

    def row_text(self, row, *, pad=False, cell_positions=False):
        # Pyte stores only the cells written to a row. Leave implicit blanks at the
        # right edge out of copies, but retain spaces between written cells.
        width = self.columns if pad else min(self.columns, max(row, default=-1) + 1)
        characters = [" "] * width
        for column, cell in row.items():
            if column < width:
                characters[column] = "\ufffc" if cell_positions and len(cell.data) != 1 else cell.data
        return "".join(characters)

    def visible_table_drawings(self):
        def text(row):
            return self.row_text(row, cell_positions=True).rstrip()

        def context(rows, edge):
            if not edge.startswith(("+", "|")):
                return []
            lines = []
            rows = iter(rows)
            for row in rows:
                line = text(row)
                lines.append(line)
                if len(line) != len(edge) or not (line.startswith("|") and line.endswith("|")):
                    # The row past a border distinguishes a middle divider from an outer edge.
                    lines.extend(text(extra) for extra in islice(rows, 1))
                    break
            return lines

        visible = [text(self.buffer[row]) for row in range(self.lines)]
        before = context(reversed(self.history.top), visible[0])
        after = context(self.history.bottom, visible[-1])
        drawings = table_drawings([*reversed(before), *visible, *after])
        start = len(before)
        return {row - start: drawing for row, drawing in drawings.items() if start <= row < start + self.lines}

    def index(self):
        margins = self.margins or pyte.screens.Margins(0, self.lines - 1)
        top = self.history.top
        if self.cursor.y == margins.bottom and top.maxlen is not None and len(top) >= top.maxlen:
            self.dropped += 1  # The oldest scrollback line falls out when the next one is appended.
        super().index()

    def reset(self):
        history = getattr(self, "history", None)
        if history is not None:
            self.dropped += len(history.top) + self.lines
        super().reset()

    def after_event(self, event):
        if event in ("prev_page", "next_page"):
            for line in self.buffer.values():
                for column in tuple(line):
                    if column >= self.columns:
                        del line[column]
        super().after_event(event)

    def resize(self, lines=None, columns=None):
        if lines and lines < self.lines:
            self.before_event("resize")
            # Keep the cursor visible and put any lines displaced above it in scrollback.
            shift = max(0, self.cursor.y - lines + 1)
            top = self.history.top
            if top.maxlen is not None:
                self.dropped += max(0, len(top) + shift - top.maxlen)
            self.history.top.extend(self.buffer[row] for row in range(shift))
            visible = {row - shift: line for row, line in self.buffer.items() if shift <= row < shift + lines}
            self.buffer.clear()
            self.buffer.update(visible)
            self.cursor.y -= shift
            self.lines = lines
            self.dirty.update(range(lines))
            self.set_margins()
        super().resize(lines=lines, columns=columns)

    def write_process_input(self, data):
        self.send(data)


class TerminalPane(tk.Frame):
    def __init__(self, parent, ssh, on_closed, number, host_id, prompt_lock, *,
                 on_disconnect, on_settings=None, on_reconnect=None):
        super().__init__(parent, background=PAGE_BACKGROUND)
        self.on_settings = on_settings
        self.settings = SETTINGS
        self.palette = SETTINGS.colors().palette()
        self.has_focus = False
        self.ssh = ssh
        self.on_closed = on_closed
        self.prompt_lock = prompt_lock
        self.number = number
        self.host_id = host_id
        name = host_id.rsplit("/", 1)[-1] or host_id
        short_name = name if len(name) <= 23 else name[:22] + "…"
        self.tab_title = f"Terminal {number} · {short_name}"
        self.window_title = f"Terminal {number} · {host_id}"
        self.detached = False
        self.detached_geometry = ""
        # Closing the detached window puts the terminal back in the app; the session stays open.
        self.close_protocol = self.register(self.reattach)
        native_window(self, enabled=lambda: self.detached)
        self.commands = queue.Queue()
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.thread = None
        self.route_ids = ()
        self.size = (80, 24)
        self.colors = {}
        self.screen_lock = threading.Lock()
        self.rendered_size = None
        self.rendered_cursor = None
        self.rendered_first = 0
        self.format_tables = tk.BooleanVar(self, value=False)
        self.rendered_format_tables = False
        self.rendered_tables = {}
        # The mouse selection as (anchor, head) in (line number, column); it can reach outside the view.
        self.selection = None
        self.drag_pointer = None
        self.autoscroll_job = None
        self.resize_job = None
        self.pending_size = None
        self.font = font.Font(self, font=TERMINAL_FONT)
        self.fonts = {
            (False, False): "",
            (True, False): font.Font(self, font=TERMINAL_FONT, weight="bold"),
            (False, True): font.Font(self, font=TERMINAL_FONT, slant="italic"),
            (True, True): font.Font(self, font=TERMINAL_FONT, weight="bold", slant="italic"),
        }
        icons = icon_set(self)
        small = px(12)
        self.state_icons = {
            "idle": icons.get("status_ring", DISCONNECTED, size=small),
            "connecting": icons.get("status_dot", CONNECTING, size=small),
            "connected": icons.get("status_dot", SUCCESS, size=small),
        }

        self.content = ttk.Frame(self, padding=(0, px(10), 0, 0), style="Page.TFrame")
        self.content.pack(fill="both", expand=True)
        # One terminal surface: a slim header with session state and actions above the screen.
        screen = ttk.Frame(self.content, style="TerminalScreen.TFrame", padding=1)
        screen.pack(fill="both", expand=True)
        bar = ttk.Frame(screen, style="TerminalBar.TFrame", padding=(px(12), px(5), px(6), px(5)))
        bar.pack(fill="x")
        bar.columnconfigure((1, 2), weight=1)
        self.state_icon = ttk.Label(bar, image=self.state_icons["idle"], style="TerminalIcon.TLabel")
        self.state_icon.grid(row=0, column=0, padx=(0, px(8)))
        self.status = tk.StringVar(value=tr("Välj en server och klicka på Terminal."))
        status_label = ttk.Label(bar, textvariable=self.status, style="TerminalStatus.TLabel", width=1)
        status_label.grid(row=0, column=1, sticky="ew")
        Tooltip(status_label, self.status.get)
        self.target = ttk.Label(bar, anchor="e", style="TerminalTarget.TLabel")
        self.target.grid(row=0, column=2, sticky="ew", padx=(px(12), px(8)))
        Tooltip(self.target, lambda: self.target.cget("text"))
        self.table_toggle = ttk.Checkbutton(
            bar, text=tr("Formatera tabeller"), variable=self.format_tables, command=self.render,
            style="Terminal.TCheckbutton",
        )
        self.table_toggle.grid(row=0, column=3, padx=(0, px(8)))
        Tooltip(self.table_toggle, tr("Visa MySQL-liknande tabeller med sammanhängande linjer."))
        self.detach_button = ttk.Button(
            bar, text=tr("Lossa"), command=self.toggle_detached, style="Terminal.TButton", compound="left",
            image=icons.get("external", MUTED, size=px(14)),
        )
        self.detach_button.grid(row=0, column=4, padx=(0, px(2)))
        Tooltip(
            self.detach_button,
            tr("Flytta terminalen till ett eget fönster. Stäng fönstret för att fästa den i appen igen; "
            "sessionen fortsätter."),
        )
        self.reconnect = ttk.Button(
            bar, text=tr("Anslut igen"), command=on_reconnect and (lambda: on_reconnect(self)), style="Terminal.TButton",
        )
        self.reconnect.grid(row=0, column=5, padx=(0, px(4)))
        self.reconnect.grid_remove()
        self.disconnect = ttk.Button(
            bar, text=tr("Koppla från"), command=lambda: self.close() if self.thread is None else on_disconnect(self),
            state="disabled", style="TerminalDanger.TButton",
            compound="left", image=(icons.get("stop", ERROR_TEXT, size=px(12)), "disabled",
                                    icons.get("stop", DISCONNECTED, size=px(12))),
        )
        self.disconnect.grid(row=0, column=6)
        tk.Frame(screen, height=1, background=TERMINAL_EDGE).pack(fill="x")
        self.display = tk.Text(
            screen, state="disabled", wrap="none", font=self.font, background=BACKGROUND,
            foreground=FOREGROUND, exportselection=False,
            takefocus=True, borderwidth=0, highlightthickness=0, padx=px(14), pady=px(10), width=1, height=1,
            spacing1=LINE_SPACING, spacing3=LINE_SPACING, insertwidth=0, cursor="xterm",
        )
        self.display.pack(fill="both", expand=True)
        # Tk's Text bindings can start their own selection and scroll timer on B1-Leave.
        self.display.bindtags(tuple(tag for tag in self.display.bindtags() if tag != "Text"))
        self.display.tag_configure("table_border", foreground=self.palette["blue"])
        self.display.tag_configure("table_header", font=self.fonts[(True, False)])
        self.display.tag_configure("table_line", spacing1=0, spacing3=0)
        self.display.tag_configure("cursor", foreground=BACKGROUND, background=CURSOR_IDLE)
        self.display.tag_configure("terminal_selection", background=SELECTION)
        self.display.bind("<FocusIn>", lambda _event: self.show_focus(True))
        self.display.bind("<FocusOut>", lambda _event: self.show_focus(False))
        # Apply a frame in one Tk call so output cannot interrupt every row update.
        self.tk.eval(r"""
            namespace eval ::sshcs {}
            proc ::sshcs::draw_terminal {widget lines colors rows} {
                $widget configure -state normal
                if {$lines > 0} {
                    $widget delete 1.0 end
                    $widget insert 1.0 [string repeat "\n" [expr {$lines - 1}]]
                }
                foreach {tag foreground background face underline} $colors {
                    $widget tag configure $tag -foreground $foreground -background $background \
                        -font $face -underline $underline
                }
                if {[llength $colors]} {
                    $widget tag raise terminal_selection
                }
                foreach {row segments} $rows {
                    $widget replace $row.0 $row.end {*}$segments
                }
                $widget configure -state disabled
            }
        """)
        self.display.bind("<KeyPress>", self.key)
        # Override the Windows <<Copy>> shortcut, including its Caps Lock variant.
        self.display.bind("<Control-KeyPress-c>", self.key)
        self.display.bind("<Control-KeyPress-C>", self.key)
        self.display.bind("<Control-Lock-KeyPress-C>", self.key)
        self.display.bind("<Configure>", self.resize)
        self.display.bind("<MouseWheel>", self.scroll)
        # The pane draws only the rows in view, so it keeps its own selection over the whole scrollback.
        self.display.bind("<Button-1>", self.select_start)
        self.display.bind("<Shift-Button-1>", self.select_extend)
        self.display.bind("<B1-Motion>", self.select_drag)
        self.display.bind("<Double-Button-1>", lambda event: self.select_unit(event, "word"))
        self.display.bind("<Triple-Button-1>", lambda event: self.select_unit(event, "line"))
        # Like PuTTY: selecting copies when the mouse button is released, right-click pastes.
        self.display.bind("<ButtonRelease-1>", self.copy_on_release)
        self.display.bind("<Button-3>", self.right_click)
        self.display.bind("<Shift-Button-3>", self.menu)
        self.display.bind("<<Paste>>", self.paste)
        self.display.bind("<<Copy>>", self.copy)
        self.popup = context_menu(self.display)
        self.popup.add_command(label=tr("Kopiera"), command=self.copy, icon="copy", shortcut="Ctrl+Shift+C")
        self.popup.add_command(label=tr("Klistra in"), command=self.paste, icon="paste", shortcut="Ctrl+Shift+V")
        if on_settings is not None:
            self.popup.add_separator()
            self.popup.add_command(label=tr("Terminalinställningar…"), command=on_settings, icon="cog")
        for sequence in ("<Shift-F10>", "<Menu>"):
            self.display.bind(sequence, self.menu)
        self.screen = None
        self.apply_settings(SETTINGS)
        self.reset_screen()
        self.poll_job = self.after(40, self.poll)

    def apply_settings(self, settings):
        """Use new terminal settings now: font, colours, cursor and scrollback; the session keeps running."""
        self.settings = settings
        scheme = settings.colors()
        self.scheme = scheme
        self.palette = scheme.palette()
        family = settings.family
        if family.casefold() not in {name.casefold() for name in font.families(self)}:
            family = font.nametofont(TERMINAL_FONT).actual("family")  # Not installed here: the app's own choice.
        for face in (self.font, *(face for face in self.fonts.values() if face)):
            face.configure(family=family, size=settings.size)
        self.display.configure(
            background=scheme.background, foreground=scheme.foreground,
            spacing1=settings.spacing, spacing3=settings.spacing,
        )
        self.display.tag_configure("terminal_selection", background=scheme.selection)
        self.display.tag_configure("table_border", foreground=self.palette["blue"])
        self.show_focus(self.has_focus)
        if self.screen is not None:
            with self.screen_lock:
                history = self.screen.history
                if history.size != settings.scrollback:
                    size = settings.scrollback
                    self.screen.dropped += max(0, len(history.top) - size)
                    self.screen.history = history._replace(
                        top=deque(history.top, maxlen=size), bottom=deque(history.bottom, maxlen=size), size=size,
                        position=max(0, size - (history.size - history.position)),
                    )
            # Draw every row again with the new colours.
            self.colors.clear()
            self.rendered_size = None
            width, height = self.display.winfo_width(), self.display.winfo_height()
            if width > 1 and height > 1:
                self.pending_size = (width, height)
                self.apply_size()
            self.render()

    def show_focus(self, focused):
        self.has_focus = focused
        scheme = self.scheme
        if self.settings.cursor == "underline":
            self.display.tag_configure(
                "cursor", background="", underline=True,
                foreground=scheme.cursor if focused else scheme.cursor_idle)
        else:
            self.display.tag_configure(
                "cursor", underline=False, foreground=scheme.background,
                background=scheme.cursor if focused else scheme.cursor_idle)

    def right_click(self, event):
        if self.settings.right_click_paste:
            return self.paste(event)
        return self.menu(event)

    def reattach(self):
        if self.detached:
            self.toggle_detached()

    def toggle_detached(self):
        if self.detached:
            self.detached_geometry = self.tk.call("wm", "geometry", self)
            self.tk.call("wm", "forget", self)
            self.detached = False
            self.content.configure(padding=(0, px(10), 0, 0))
            self.detach_button.configure(text=tr("Lossa"))
            self.master.add(self, text=self.tab_title)
            self.master.select(self)
        else:
            self.master.forget(self)
            self.detached = True
            self.content.configure(padding=px(10))
            self.detach_button.configure(text=tr("Fäst i appen"))
            # Move the existing view to a managed window so its SSH channel and history stay live.
            self.tk.call("wm", "manage", self)
            self.tk.call("wm", "title", self, self.window_title)
            self.tk.call("wm", "protocol", self, "WM_DELETE_WINDOW", self.close_protocol)
            self.tk.call("wm", "minsize", self, 520, 300)
            if not self.detached_geometry:
                width = min(900, max(520, self.winfo_screenwidth() - 64))
                height = min(550, max(300, self.winfo_screenheight() - 64))
                self.detached_geometry = f"{width}x{height}"
            self.tk.call("wm", "geometry", self, self.detached_geometry)
        self.display.focus_set()

    def destroy(self):
        if self.poll_job is not None:
            self.after_cancel(self.poll_job)
        if self.resize_job is not None:
            self.after_cancel(self.resize_job)
        self.stop_autoscroll()
        super().destroy()

    def reset_screen(self):
        self.clear_selection()
        self.screen = TerminalScreen(*self.size, self.send, history=self.settings.scrollback)
        self.stream = pyte.ByteStream(self.screen)
        self.rendered_size = None
        self.render()

    def start(self, chain):
        if self.thread is not None:
            raise ValueError(tr("Koppla från den aktiva terminalsessionen först."))
        self.stop.clear()
        self.reset_screen()
        self.commands = queue.Queue()
        self.reconnect.grid_remove()
        self.status.set(tr("Ansluter till {0} …", chain[-1].id))
        self.set_state("connecting")
        host = chain[-1]
        target = f"{host.user}@{host.address}" if host.user else host.address
        if host.port != 22:
            target += f":{host.port}"
        if len(chain) > 1:
            target += f"  via {chain[-2].id.rsplit('/', 1)[-1]}"
        self.target.configure(text=target)
        self.disconnect.configure(state="normal", text=tr("Koppla från"))
        self.route_ids = tuple(host.id for host in chain)
        self.thread = threading.Thread(target=self.worker, args=(chain, self.size), daemon=True)
        self.thread.start()
        self.display.focus_set()

    def close(self, *, keep_view=False):
        if self.thread is not None:
            self.stop.set()
            self.disconnect.configure(state="disabled")
            self.detach_button.configure(state="disabled")
            self.status.set(tr("Kopplar från …"))
            self.set_state("idle")
        elif not keep_view:
            self.on_closed(self, self.status.get())

    def set_state(self, state):
        self.state_icon.configure(image=self.state_icons[state])

    def send(self, data):
        if self.thread and not self.stop.is_set():
            self.commands.put(("send", data.encode("utf-8")))

    def prompt(self, kind, host, *details):
        done = threading.Event()
        answer = []
        self.events.put(("prompt", (kind, host, details, done, answer)))
        while not done.wait(0.1):
            if self.stop.is_set():
                raise ConnectionCancelled()
        return answer[0]

    def worker(self, chain, size):
        host_id = chain[-1].id
        status = tr("Anslutningen till {0} bröts.", host_id)
        finished = False
        try:
            with self.ssh.connect(chain, self.prompt) as client:
                if self.stop.is_set():
                    return
                with client.get_transport().open_session(timeout=12) as channel:
                    timer = threading.Timer(15, channel.close)
                    timer.daemon = True
                    timer.start()
                    try:
                        channel.get_pty(term="xterm-256color", width=size[0], height=size[1])
                        channel.invoke_shell()
                    finally:
                        timer.cancel()
                    self.events.put(("status", tr("Ansluten till {0}", chain[-1].id)))
                    self.transfer(channel)
                    if channel.exit_status_ready() and channel.recv_exit_status() != -1:
                        finished = True
                        status = tr("Terminalen för {0} är frånkopplad.", host_id)
        except ConnectionCancelled:
            finished = True
            status = tr("Anslutningen till {0} avbröts.", host_id)
        except (OSError, EOFError, ValueError, paramiko.SSHException) as error:
            if not self.stop.is_set():
                status = tr("SSH-fel för {0}. {1}", host_id, error)
        finally:
            if self.stop.is_set():
                status = tr("Terminalen för {0} är frånkopplad.", host_id)
            self.events.put(("done", (status, finished)))

    def transfer(self, channel):
        channel.settimeout(0.0)
        outgoing = b""
        while not self.stop.is_set():
            active = False
            if not outgoing:
                try:
                    operation, payload = self.commands.get_nowait()
                    if operation == "resize":
                        with self.screen_lock:
                            self.screen.resize(columns=payload[0], lines=payload[1])
                        channel.resize_pty(width=payload[0], height=payload[1])
                    elif operation == "scroll":
                        with self.screen_lock:
                            self.scroll_screen(payload)
                    else:
                        outgoing = payload
                    active = True
                except queue.Empty:
                    pass
            if outgoing and channel.send_ready():
                try:
                    sent = channel.send(outgoing[:32768])
                    if not sent:
                        break
                    outgoing = outgoing[sent:]
                    active = True
                except socket.timeout:
                    pass
            if channel.recv_ready():
                data = channel.recv(4096)
                if data:
                    with self.screen_lock:
                        self.stream.feed(data)
                    # Give Tk time to draw when the server keeps its receive buffer full.
                    time.sleep(0.001)
                    active = True
            elif channel.closed or channel.eof_received:
                break
            if not active:
                self.stop.wait(0.01)

    def poll(self):
        self.poll_job = None
        for _ in range(24):
            try:
                event, payload = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "done":
                status, finished = payload
                self.thread = None
                self.route_ids = ()
                if finished or self.stop.is_set():
                    self.on_closed(self, status)
                    return
                self.status.set(status)
                self.set_state("idle")
                self.reconnect.grid()
                self.disconnect.configure(text=tr("Stäng terminal"))
            elif event == "status":
                self.status.set(payload)
                self.set_state("connected")
            elif event == "prompt":
                if not self.prompt_lock.acquire(blocking=False):
                    self.events.put((event, payload))
                    break
                try:
                    self.show_prompt(*payload)
                finally:
                    self.prompt_lock.release()
        if self.detached or self.master.select() == str(self):
            self.render()
        self.poll_job = self.after(30 if self.thread is not None else 100, self.poll)

    def show_prompt(self, kind, host, details, done, answer):
        value = None
        try:
            if self.stop.is_set():
                return
            value = ask_ssh_prompt(self, f"Terminal {self.number}", kind, host, *details)
        finally:
            answer.append(value)
            done.set()

    def key(self, event):
        key = event.keysym
        control = event.state & 0x4
        shift = event.state & 0x1
        if control and key.lower() == "c":
            if shift:
                return self.copy()
            data = "\x03"
        elif control and shift and key.lower() == "v":
            return self.paste()
        elif key in ARROWS:
            prefix = "\x1bO" if 1 << 5 in self.screen.mode else "\x1b["
            data = prefix + ARROWS[key]
        elif key in KEYS:
            data = KEYS[key]
        elif event.char:
            data = ("\x1b" if event.state & 0x20000 and not control else "") + event.char
        else:
            return "break"
        self.clear_selection()
        self.send(data)
        return "break"

    def copy(self, _event=None):
        selection = self.selected_text()
        if not selection:
            return "break"
        self.clipboard_clear()
        self.clipboard_append(selection)
        return "break"

    def paste(self, _event=None):
        try:
            data = self.clipboard_get()
        except tk.TclError:
            return "break"
        data = data.replace("\r\n", "\n").replace("\r", "\n")
        if not data:
            return "break"
        confirmed = self.confirm_paste(data)
        self.display.focus_set()
        if not confirmed:
            return "break"
        self.clear_selection()
        if 2004 << 5 in self.screen.mode:
            self.send("\x1b[200~" + data.replace("\x1b", "") + "\x1b[201~")
        else:
            self.send(data.replace("\n", "\r"))
        return "break"

    def copy_on_release(self, _event=None):
        self.drag_pointer = None
        self.stop_autoscroll()
        if self.settings.copy_on_select:
            self.copy()
        return "break"

    def clear_selection(self):
        self.selection = None
        self.drag_pointer = None
        self.stop_autoscroll()
        self.show_selection()

    def has_selection(self):
        return self.selection is not None and self.selection[0] != self.selection[1]

    def selected_text(self):
        """The whole selection, also the lines scrolled out of view; None without a selection."""
        if not self.has_selection():
            return None
        (first, start), (last, end) = sorted(self.selection)
        parts = []
        with self.screen_lock:
            for number, row in self.screen.rows_between(first, last):
                text = self.screen.row_text(row)
                if number == last and text[end:].strip():
                    piece = text[:end]
                else:
                    piece = (text[:end] if number == last else text).rstrip()
                parts.append(piece[start:] if number == first else piece)
        return "\n".join(parts)

    def cell_at(self, x, y):
        """(line number, column) of the gap between characters nearest the pointer, held to the view."""
        height = self.display.winfo_height()
        index = self.display.index(f"@{x},{min(max(y, 0), max(height - 1, 0))}")
        row, column = (int(part) for part in index.split("."))
        box = self.display.bbox(index)
        if box and x >= box[0] + box[2] / 2:
            column += 1
        columns, lines = self.rendered_size or self.size
        return self.rendered_first + min(max(row - 1, 0), lines - 1), min(column, columns)

    def select_start(self, event):
        self.display.focus_set()
        cell = self.cell_at(event.x, event.y)
        self.selection = (cell, cell)
        self.drag_pointer = (event.x, event.y)
        self.show_selection()
        return "break"

    def select_extend(self, event):
        self.display.focus_set()
        if self.selection is None:
            return self.select_start(event)
        self.selection = (self.selection[0], self.cell_at(event.x, event.y))
        self.drag_pointer = (event.x, event.y)
        self.show_selection()
        return "break"

    def select_drag(self, event):
        if self.drag_pointer is None or self.selection is None:
            return "break"
        self.drag_pointer = (event.x, event.y)
        self.selection = (self.selection[0], self.cell_at(event.x, event.y))
        self.show_selection()
        # Above or below the view: scroll so the selection can continue into the scrollback.
        if not 0 <= event.y < self.display.winfo_height():
            if self.autoscroll_job is None:
                self.autoscroll()
        else:
            self.stop_autoscroll()
        return "break"

    def autoscroll(self):
        self.autoscroll_job = None
        if self.drag_pointer is None:
            return
        y = self.drag_pointer[1]
        if 0 <= y < self.display.winfo_height():
            return
        self.scroll_view(y < 0)
        self.autoscroll_job = self.after(120, self.autoscroll)

    def stop_autoscroll(self):
        if self.autoscroll_job is not None:
            self.after_cancel(self.autoscroll_job)
            self.autoscroll_job = None

    def select_unit(self, event, unit):
        """Double-click selects a word, triple-click the whole line."""
        number, column = self.cell_at(event.x, event.y)
        with self.screen_lock:
            rows = self.screen.rows_between(number, number)
            entry = next(rows, None)
            text = self.screen.row_text(entry[1], pad=True) if entry else ""
        if unit == "line":
            start, end = 0, len(text.rstrip())
        else:
            # The character under the pointer, not the nearest gap.
            column = min(int(self.display.index(f"@{event.x},{event.y}").split(".")[1]), len(text) - 1)
            word = lambda char: not char.isspace() and char not in "\"'`()[]{}<>,;|"
            start = end = column
            if 0 <= column < len(text) and word(text[column]):
                while start > 0 and word(text[start - 1]):
                    start -= 1
                while end < len(text) and word(text[end]):
                    end += 1
        self.selection = ((number, start), (number, end))
        self.drag_pointer = (event.x, event.y)
        self.show_selection()
        return "break"

    def show_selection(self):
        """Mark the part of the selection that is in view."""
        tag = "terminal_selection"
        ranges = tuple(map(str, self.display.tag_ranges(tag)))
        visible = ()
        if self.has_selection() and self.rendered_size is not None:
            (first, start), (last, end) = sorted(self.selection)
            top, lines = self.rendered_first, self.rendered_size[1]
            if last >= top and first < top + lines:
                begin = self.display.index(f"{first - top + 1}.{start}") if first >= top else "1.0"
                finish = self.display.index(f"{last - top + 1}.{end}" if last < top + lines else "end")
                if begin != finish:
                    visible = (begin, finish)
        if ranges == visible:
            return
        self.display.tag_remove(tag, "1.0", "end")
        if visible:
            self.display.tag_add(tag, *visible)

    def confirm_paste(self, data):
        """Ask before pasting several lines; each line break can run a command on the server."""
        lines = data.rstrip("\n").split("\n")
        if len(lines) < 2 or not self.settings.confirm_paste:
            return True
        preview = "\n".join(line if len(line) <= 70 else line[:69] + "…" for line in lines[:6])
        more = tr("\n… och {0} rader till", len(lines) - 6) if len(lines) > 6 else ""
        return dialogs.askyesno(
            tr("Klistra in flera rader"),
            tr("Klistra in {0} rader i {1}?\n\nVarje radbrytning kan köra ett kommando på servern.\n\n{2}{3}", len(lines), self.window_title, preview, more),
            parent=self.display,
        )

    def menu(self, event):
        if event.num == 3:
            return popup_menu(self.popup, event.x_root, event.y_root)
        return popup_menu(self.popup, self.display.winfo_rootx() + 16, self.display.winfo_rooty() + 16)

    def scroll(self, event):
        self.scroll_view(event.delta > 0)
        return "break"

    def scroll_view(self, backwards):
        if self.thread is not None:
            self.commands.put(("scroll", backwards))
        else:
            self.scroll_screen(backwards)
            self.render()

    def scroll_screen(self, backwards):
        if backwards:
            self.screen.prev_page()
        else:
            self.screen.next_page()

    def resize(self, event):
        self.pending_size = (event.width, event.height)
        if self.resize_job is None:
            self.resize_job = self.after(35, self.apply_size)

    def apply_size(self):
        self.resize_job = None
        width, height = self.pending_size
        size = (
            max(20, (width - 2 * px(14) - 2) // self.font.measure("M")),
            max(5, (height - 2 * px(10) - 2) // (self.font.metrics("linespace") + 2 * self.settings.spacing)),
        )
        if size == self.size:
            return
        self.size = size
        if self.thread is not None:
            if not self.stop.is_set():
                self.commands.put(("resize", size))
        else:
            self.screen.resize(lines=size[1], columns=size[0])
            self.render()

    def color(self, value, default):
        if value in self.palette:
            return self.palette[value]
        if len(value) == 6 and all(char in "0123456789abcdefABCDEF" for char in value):
            return "#" + value
        return default

    def render(self):
        format_tables = self.format_tables.get()
        if not self.screen_lock.acquire(blocking=False):
            return
        try:
            screen = self.screen
            size = (screen.columns, screen.lines)
            cursor = None if screen.cursor.hidden else (screen.cursor.y, screen.cursor.x)
            first_visible = screen.first_visible
            reset = self.rendered_size is None or self.rendered_size[1] != size[1]
            dirty = set(range(size[1])) if reset else screen.dirty.copy()
            if cursor != self.rendered_cursor:
                dirty.update(position[0] for position in (cursor, self.rendered_cursor) if position)
            if not dirty and format_tables == self.rendered_format_tables:
                return
            tables = screen.visible_table_drawings() if format_tables else {}
            dirty.update(row for row in tables.keys() | self.rendered_tables.keys()
                         if tables.get(row) != self.rendered_tables.get(row))
            rows = {}
            for row in dirty:
                if 0 <= row < size[1]:
                    line = screen.buffer[row]
                    rows[row] = tuple(line[column] for column in range(size[0]))
            screen.dirty.clear()
        finally:
            self.screen_lock.release()

        updates = []
        new_colors = []
        for row, chars in rows.items():
            segments = []
            text = []
            style = None
            replacements, header = tables.get(row, ({}, False))
            line_tags = ("table_line",) if replacements else ()
            table_end = max(replacements, default=-1)
            for column, char in enumerate(chars):
                tag = "cursor" if (row, column) == cursor else self.style_for(char, new_colors)
                if not tag and column <= table_end:
                    if column in replacements:
                        tag = "table_border"
                    elif header:
                        tag = "table_header"
                if tag != style:
                    if text:
                        segments.extend(("".join(text), (*line_tags, style) if style else line_tags))
                    text = []
                    style = tag
                text.append(replacements.get(column, char.data))
            if text:
                segments.extend(("".join(text), (*line_tags, style) if style else line_tags))
            updates.extend((row + 1, tuple(segments)))
        if updates:
            self.tk.call(
                "::sshcs::draw_terminal", str(self.display), size[1] if reset else 0, tuple(new_colors), tuple(updates),
            )
        self.rendered_tables = tables
        self.rendered_format_tables = format_tables
        view_changed = first_visible != self.rendered_first or size != self.rendered_size
        self.rendered_size = size
        self.rendered_cursor = cursor
        self.rendered_first = first_visible
        if view_changed and self.drag_pointer is not None and self.selection is not None:
            # Scrolling while the button is held: the selection follows the pointer into the new view.
            self.selection = (self.selection[0], self.cell_at(*self.drag_pointer))
        self.show_selection()

    def style_for(self, char, new_colors):
        if char.fg == char.bg == "default" and not (char.reverse or char.bold or char.italics or char.underscore):
            return ""
        key = (char.fg, char.bg, char.reverse, char.bold, char.italics, char.underscore)
        tag = self.colors.get(key)
        if tag is not None:
            return tag
        if len(self.colors) >= 512:
            return ""
        # Like most terminals, bold text in a basic colour uses the bright variant.
        foreground = BRIGHT.get(char.fg, char.fg) if char.bold else char.fg
        fg = self.color(foreground, self.palette["brightwhite"] if char.bold else self.scheme.foreground)
        bg = self.color(char.bg, self.scheme.background)
        if char.reverse:
            fg, bg = bg, fg
        tag = f"ansi-{len(self.colors)}"
        face = self.fonts[(bool(char.bold), bool(char.italics))]
        new_colors.extend((tag, fg, bg, str(face), 1 if char.underscore else 0))
        self.colors[key] = tag
        return tag
