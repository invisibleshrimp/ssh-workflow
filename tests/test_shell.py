"""App shell: remembered window state, sidebar tabs that fit, and the login order for saved passwords."""
import json
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

from fixture import Results, make_sandbox, pump, start_app

import paramiko
import ssh_session

results = Results("shell")
settings = make_sandbox("shell")
window_file = settings.with_name("window.json")

# Window size, position, sidebar width and category filter are remembered.
root, app = start_app(settings, visible=True, geometry="1000x700+140+90")
pump(root, 0.5)
app.columns.sashpos(0, 340)
app.category_filter.set("Alla kategorier")
pump(root, 0.2)
sash = app.columns.sashpos(0)
for key, button in app.sidebar_tab_buttons.items():
    results.check(f"sidebar tab '{app.sidebar_tab_titles[key]}' shows its whole name",
                  button.cget("text") == app.sidebar_tab_titles[key], button.cget("text"))
app.close()
saved = json.loads(window_file.read_text(encoding="utf-8"))
results.check("window.json written on close", saved["geometry"].startswith("1000x700+140+90") and saved["sidebar"] == sash, saved)

import tkinter as tk  # noqa: E402

from app import App  # noqa: E402

# Start again without the test's fixed geometry, so the remembered one is used.
root = tk.Tk()
app = App(root, settings)
pump(root, 0.8)
results.check("size and position restored", root.wm_geometry() == "1000x700+140+90", root.wm_geometry())
results.check("sidebar width restored", app.columns.sashpos(0) == sash, (app.columns.sashpos(0), sash))
# Narrow sidebar: tabs shorten instead of wrapping, and the layout settles (no resize loop).
app.columns.sashpos(0, 200)
pump(root, 0.5)
texts = [button.cget("text") for button in app.sidebar_tab_buttons.values()]
rows = {button.grid_info()["row"] for button in app.sidebar_tab_buttons.values()}
results.check("narrow sidebar: tabs stay on one row", rows == {0}, rows)
results.check("narrow sidebar: long names shortened", any(text.endswith("…") for text in texts), texts)
app.save_window_state()
root.destroy()

window_file.write_text("not json", encoding="utf-8")
root = tk.Tk()
App(root, settings)
pump(root, 0.5)
results.check("broken window.json falls back to the default size", root.wm_geometry().startswith("1120x790"),
              root.wm_geometry())
root.destroy()

# Saved password and no key file: the password is tried before any key, keys still as a fallback.
attempts = []


class FakeClient:
    def load_host_keys(self, path):
        pass

    def set_missing_host_key_policy(self, policy):
        pass

    def close(self):
        pass

    def get_transport(self):
        return SimpleNamespace(set_keepalive=lambda seconds: None)

    def connect(self, address, **options):
        offered = options["look_for_keys"] or options["allow_agent"]
        attempts.append("keys" if offered else "password")
        if offered:
            raise paramiko.SSHException("Authentication failed: transport shut down or saw EOF")
        if options["password"] != "right":
            raise paramiko.AuthenticationException("Authentication failed.")


original_client = ssh_session.paramiko.SSHClient
ssh_session.paramiko.SSHClient = FakeClient
ssh = ssh_session.SSH(Path("no_known_hosts"), None)
host = SimpleNamespace(id="server.example", address="example", port=22, user="u", identity="")
with ExitStack() as stack:
    ssh._connect_host(stack, None, host, None, "right", None)
results.check("saved password tried before keys", attempts == ["password"], attempts)
attempts.clear()
try:
    with ExitStack() as stack:
        ssh._connect_host(stack, None, host, None, "wrong", None)
except paramiko.SSHException as error:
    results.check("refused password falls back to keys with a clear message",
                  attempts == ["password", "keys"] and "server.example stängde anslutningen" in str(error), (attempts, error))
ssh_session.paramiko.SSHClient = original_client
results.finish()
