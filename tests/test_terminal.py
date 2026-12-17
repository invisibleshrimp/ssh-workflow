"""Terminal mouse clipboard: selecting copies on release, right-click pastes, many lines ask first."""
import threading
from tkinter import ttk
from types import SimpleNamespace

from fixture import Results, make_sandbox, pump, start_app

import dialogs
from command_cards import highlight
from terminal_pane import TerminalPane
from pyte.screens import StaticDefaultDict

results = Results("terminal")
root, app = start_app(make_sandbox("terminal"), visible=True, geometry="1000x640+40+40")
notebook = ttk.Notebook(app.root)
notebook.place(x=0, y=0, width=700, height=400)
pane = TerminalPane(notebook, app.ssh, lambda *_: None, 1, "demo-database", threading.Lock(), on_disconnect=None)
notebook.add(pane, text="Terminal")
pump(root, 0.3)
sent = []
pane.send = sent.append  # Nothing reaches a server; record what would be typed.
questions = []
answers = [True]


def ask(title, message, **_options):
    questions.append((title, message))
    return answers[0]


dialogs.askyesno = ask

# Write some text on the screen and select it with the mouse.
pane.stream.feed(b"uptime\r\n 10:01 up 3 days\r\n")
pane.render()
pump(root)


def point(index):
    x, y, _width, height = pane.display.bbox(index)
    return {"x": x + 1, "y": y + height // 2}


root.clipboard_clear()
root.clipboard_append("old")
pane.display.event_generate("<Button-1>", time=1000, **point("1.0"))
pane.display.event_generate("<B1-Motion>", time=1100, **point("1.6"))
pane.display.event_generate("<ButtonRelease-1>", time=1200, **point("1.6"))
pump(root)
results.check("releasing after a selection copies it", root.clipboard_get() == "uptime", root.clipboard_get())

# Exercise the physical bindings where Tk maps Ctrl+C to <<Copy>> on Windows.
pane.display.focus_force()
pump(root)
root.clipboard_clear()
root.clipboard_append("old")
pane.display.event_generate("<Control-Shift-KeyPress-C>")
results.check("Ctrl+Shift+C copies the selection", root.clipboard_get() == "uptime" and not sent, sent)
root.clipboard_clear()
root.clipboard_append("kept")
pane.display.event_generate("<Control-KeyPress-c>")
# Generate the Windows C key with only Control and Caps Lock set.
pane.display.event_generate("<KeyPress>", keycode=0x43, state=0x4 | 0x2)
results.check("Ctrl+C forwards an interrupt with or without Caps Lock",
              sent == ["\x03", "\x03"] and root.clipboard_get() == "kept", sent)
sent.clear()

# Drag back from beyond the right edge, then release and select again.
pane.display.event_generate("<Button-1>", time=2000, **point("2.7"))
outside = {"x": pane.display.winfo_width() + 5, "y": point("2.7")["y"]}
pane.display.event_generate("<Leave>", time=2100, state=0x100, **outside)
pane.display.event_generate("<B1-Motion>", time=2200, **point("2.9"))
pane.display.event_generate("<ButtonRelease-1>", time=2300, **point("2.9"))
view = pane.display.xview()
pump(root, 0.18)
results.check("dragging outside does not leave Tk selecting or scrolling after release",
              not pane.display.tag_ranges("sel") and pane.display.xview() == view == (0.0, 1.0))
results.check("a second drag copies only its own text", root.clipboard_get() == "up", root.clipboard_get())
pane.key(SimpleNamespace(state=0, keysym="Return", char="\r"))
pane.stream.feed(b"\r\n")
pane.render()
results.check("typing clears the highlight and later output leaves it cleared",
              not pane.display.tag_ranges("terminal_selection") and sent == ["\r"])
sent.clear()

root.clipboard_clear()
root.clipboard_append("kept")
pane.display.event_generate("<Button-1>", time=3000, **point("1.0"))
pane.display.event_generate("<ButtonRelease-1>", time=3100, **point("1.0"))
pump(root)
results.check("a click without selection keeps the clipboard", root.clipboard_get() == "kept")

# Right-click pastes one line without asking.
root.clipboard_clear()
root.clipboard_append("df -h")
pane.display.event_generate("<Button-3>", x=20, y=20)
pump(root)
results.check("right-click pastes", sent == ["df -h"], sent)
results.check("one line pastes without a question", not questions, questions)
root.clipboard_clear()
root.clipboard_append("whoami\n")
sent.clear()
pane.paste()
results.check("a single line with Enter pastes without a question", sent == ["whoami\r"] and not questions, sent)

# Several lines ask first, in the app's own dialog.
root.clipboard_clear()
root.clipboard_append("cd /tmp\r\nls -la\nrm -f old.log\n")
sent.clear()
answers[0] = False
pane.display.event_generate("<Button-3>", x=20, y=20)
pump(root)
results.check("several lines ask first", len(questions) == 1 and "3 rader" in questions[0][1], questions)
results.check("the question shows the lines", questions and "rm -f old.log" in questions[0][1])
results.check("No pastes nothing", sent == [], sent)
answers[0] = True
pane.paste()
results.check("Yes pastes all lines", sent == ["cd /tmp\rls -la\rrm -f old.log\r"], sent)

# Long pastes are summarised.
root.clipboard_clear()
root.clipboard_append("\n".join(f"echo {number}" for number in range(20)))
questions.clear()
pane.paste()
results.check("long paste preview is shortened", "14 rader till" in questions[0][1], questions[0][1][-80:])

# A new ANSI style must render without Tcl interpreting shell syntax in the text.
commands = (
    ("wildcard", "ls -l /usr/local/demo/bin/SampleTask*", "SampleTaskA", 32),
    ("regex", r"grep -E '^(SampleTask[0-9]+|setup\?)$' ./events*.log", "SampleTask42", 33),
    ("special characters", r"""printf '%s\n' '[$HOME] {a,b}; \ "café" * ?'""", r"""[$HOME] {a,b}; \ "café" * ?""", 35),
)
for label, command, output, color in commands:
    pane.reset_screen()
    sent.clear()
    for char in command:
        pane.key(SimpleNamespace(state=0, keysym=char, char=char))
    pane.key(SimpleNamespace(state=0, keysym="Return", char="\r"))
    results.check(f"typing preserves {label}", "".join(sent) == command + "\r", sent)

    sent.clear()
    root.clipboard_clear()
    root.clipboard_append(command)
    pane.paste()
    results.check(f"pasting preserves {label}", sent == [command], sent)

    pane.stream.feed(f"{command}\r\n\x1b[{color}m{output}\x1b[0m\r\n".encode())
    pane.render()
    pane.selection = ((pane.screen.first_visible + 1, 0), (pane.screen.first_visible + 1, len(output)))
    pane.show_selection()
    tags = pane.display.tag_names("2.0")
    results.check(f"ANSI output renders with selection above the color for {label}",
                  pane.display.get("1.0", "1.end").rstrip() == command
                  and pane.display.get("2.0", "2.end").rstrip() == output
                  and any(tag.startswith("ansi-") for tag in tags)
                  and tags[-1] == "terminal_selection"
                  and pane.display.cget("state") == "disabled", tags)

    preview = app.quick_source
    preview.configure(state="normal")
    preview.delete("1.0", "end")
    preview.insert("1.0", command)
    highlight(preview, command, "shell")
    preview.configure(state="disabled")
    results.check(f"syntax marking preserves {label}",
                  preview.get("1.0", "end-1c") == command
                  and "command" in preview.tag_names("1.0")
                  and (label == "wildcard" or bool(preview.tag_ranges("string"))))

# A selection reaches past the view: start it in the scrollback, scroll down and extend it to the last line.
pane.reset_screen()
pane.stream.feed("".join(f"line {number:03}\r\n" for number in range(120)).encode())
pane.render()
pump(root)
pane.scroll_view(True)
pane.scroll_view(True)
pump(root)
top_line = pane.display.get("1.0", "1.end").strip()
x, y, _width, height = pane.display.bbox("1.0")
pane.display.event_generate("<Button-1>", x=x + 1, y=y + height // 2)
pane.display.event_generate("<ButtonRelease-1>", x=x + 1, y=y + height // 2)
for _ in range(10):
    pane.scroll_view(False)
pump(root)
results.check("the view is back at the bottom", pane.display.get("1.0", "end").find("line 119") >= 0)
last_row = int(pane.display.index("end-1c").split(".")[0])
while last_row > 1 and not pane.display.get(f"{last_row}.0", f"{last_row}.end").strip():
    last_row -= 1
x, y, width, height = pane.display.bbox(f"{last_row}.7")
root.clipboard_clear()
pane.display.event_generate("<Shift-Button-1>", x=x + width + 1, y=y + height // 2)
pane.display.event_generate("<ButtonRelease-1>", x=x + width + 1, y=y + height // 2)
pump(root)
copied = root.clipboard_get().split("\n")
first = int(top_line.split()[1])
results.check(
    "the copy holds the lines that were scrolled out of view",
    copied == [f"line {number:03}" for number in range(first, 120)], (top_line, copied[:2], copied[-2:], len(copied)),
)
results.check("the start of the selection was out of view", first < 120 - pane.screen.lines, first)

# Double-click selects a word, triple-click the line.
x, y, _width, height = pane.display.bbox(f"{last_row}.1")
for clicks in (2, 3):
    for _ in range(clicks):
        pane.display.event_generate("<Button-1>", x=x, y=y + height // 2)
        pane.display.event_generate("<ButtonRelease-1>", x=x, y=y + height // 2)
    pump(root)
    if clicks == 2:
        results.check("double-click selects a word", root.clipboard_get() == "line", root.clipboard_get())
results.check("triple-click selects the line", root.clipboard_get() == "line 119", root.clipboard_get())

# A MySQL table can be formatted after it has already been printed.
pane.reset_screen()
table = "+------+---+\n| Name | N |\n+------+---+\n| t|st | 7 |\n+------+---+"
pane.stream.feed((table + "\n\n+------+---+\n| a note").replace("\n", "\r\n").encode())
pane.render()
raw_output = pane.display.get("1.0", "end")
results.check("table formatting starts off", not pane.table_toggle.instate(["selected"])
              and not pane.display.tag_ranges("table_header"))
pane.table_toggle.invoke()
expected_table = "┌──────┬───┐\n│ Name │ N │\n├──────┼───┤\n│ t|st │ 7 │\n└──────┴───┘"
actual_table = "\n".join(pane.display.get(f"{row}.0", f"{row}.12") for row in range(1, 6))
results.check("formatting joins table edges and leaves a pipe inside a cell intact",
              actual_table == expected_table, actual_table)
results.check("formatting highlights the header and leaves unrelated output alone",
              "table_header" in pane.display.tag_names("2.2") and "table_header" not in pane.display.tag_names("4.2")
              and pane.display.get("7.0", "7.12") == "+------+---+")
pane.selection = ((pane.screen.first_visible, 0), (pane.screen.first_visible + 4, 12))
pane.copy()
results.check("formatted text copies as the original table", root.clipboard_get() == table)
pane.table_toggle.invoke()
results.check("turning formatting off restores the original display",
              not pane.display.tag_ranges("table_header") and not pane.display.tag_ranges("table_border")
              and pane.display.get("1.0", "end") == raw_output)
pane.reset_screen()
pane.table_toggle.invoke()
pane.stream.feed(b"+------+---+\r\n| Name | N |\r\n")
pane.render()
results.check("header waits for the divider", not pane.display.tag_ranges("table_header"))
pane.stream.feed(b"+------+---+\r\n")
pane.render()
results.check("streamed divider formats the preceding header",
              "table_header" in pane.display.tag_names("2.2"))
pane.stream.feed(b"| data | 1 |\r\n")
pane.render()
results.check("a previously drawn separator is redrawn when the next row arrives",
              pane.display.get("3.0", "3.12") == "├──────┼───┤")

# A page wholly inside a long table still has column borders in scrollback.
pane.reset_screen()
pane.stream.feed(b"+------+---+\r\n| Name | N |\r\n+------+---+\r\n"
                 + b"| data | 1 |\r\n" * (3 * pane.screen.lines)
                 + b"+------+---+\r\n")
pane.render()
pane.scroll_view(True)
visible_table = pane.display.get("1.0", "end-1c").splitlines()
results.check("table borders stay joined when the viewport shows only body rows",
              all(row.rstrip() == "│ data │ 1 │" for row in visible_table), visible_table[:2])
pane.table_toggle.invoke()

# Large selections should visit the stored cells without reading each blank column.
class SparseLine(StaticDefaultDict):
    def __missing__(self, _column):
        raise AssertionError("copy walked a blank terminal cell")


history_size = 50_000
pane.size = (420, pane.screen.lines)
pane.reset_screen()
screen = pane.screen
short_line = SparseLine(screen.default_char)
for column, character in enumerate("Status"):
    short_line[column] = screen.default_char._replace(data=character)
for column, character in enumerate("OK", start=14):
    short_line[column] = screen.default_char._replace(data=character)
screen.history = screen.history._replace(size=history_size, position=history_size)
screen.history = screen.history._replace(top=type(screen.history.top)([short_line] * history_size, maxlen=history_size))
screen.buffer[0][0] = screen.default_char._replace(data="Å")
screen.buffer[0][1] = screen.default_char._replace(data="B")
screen.buffer[0][5] = screen.default_char._replace(data="C")
pane.selection = ((screen.dropped, 2), (screen.first_visible, 4))
pane.copy_on_release()
expected = "\n".join(["atus        OK"] + ["Status        OK"] * (history_size - 1) + ["ÅB  "])
results.check("large copy includes all the scrollback and preserves partial-line spacing",
              root.clipboard_get() == expected, len(root.clipboard_get()))

results.check("no errors", not app.errors, app.errors)
pane.destroy()
root.destroy()
results.finish()
