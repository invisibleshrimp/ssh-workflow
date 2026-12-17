"""Quick actions: the example template, import/export, categories, broken routes and confirmation text."""
import json

from fixture import ROOT, FakeNetwork, Results, make_sandbox, start_app, wait_idle

import app as app_module
import dialogs
from quick_actions import load_actions

results = Results("quick_actions")
template = ROOT / "mallar" / "snabbatgard-sla-upp-anvandare.json"
results.check("example template loads and is valid", [a.check() and a.title for a in load_actions(template)] == ["Slå upp användare"])

actions = [{"title": "Disk", "source": "#@/./\ndf -h \"$path\"", "parameters": "path = Sökväg", "targets": [],
            "empty_is_no_match": False}]
settings = make_sandbox("quick", quick_actions=actions)
# A server whose jump host does not exist: its route is broken.
data = json.loads(settings.read_text(encoding="utf-8"))
data["hosts"].append({"id": "orphan", "address": "198.51.100.99", "user": "", "port": 22, "identity": "", "jump": "ghost",
                      "folder": ""})
settings.write_text(json.dumps(data), encoding="utf-8")
root, app = start_app(settings)
network = FakeNetwork(app.ssh)
results.check("no built-in actions besides the user's", [a.title for a in app.quick_actions] == ["Disk"])

# Broken route is skipped, all values are shown in the confirmation.
asked = []
dialogs.askyesno = lambda title, message, **k: asked.append(message) or True
app.show_sidebar_tab("quick_actions")
app.quick_list.selection_set("0")
app.open_quick_row()
app.quick_fields["path"].set("/var/log")
app.run_quick_action()
wait_idle(root, app)
message = asked[-1] if asked else ""
results.check("confirmation shows the typed value", "Sökväg: /var/log" in message, message[:200])
results.check("broken route is skipped, not fatal", "orphan" in message.split("Hoppas över")[-1] and "orphan" not in network.logins,
              message[-200:])
results.check("action ran on the other servers", len(network.logins) >= 5, network.logins)

# Pills above the fields: the action's servers can be switched off for one run.
pills = app.quick_pills
results.check("pills shown for an action with a host rule", pills is not None and len(pills.pills) >= 5,
              pills and list(pills.pills))
results.check("unreachable server shown as a disabled pill", pills.pills["orphan"].instate(["disabled"]))
results.check("all reachable servers start ticked", sorted(pills.chosen()) == sorted(pills.reachable()))
off = sorted(pills.reachable())[:2]
for host_id in off:
    pills.pills[host_id].invoke()
results.check("clicking a pill switches it off", set(off) == app.quick_excluded and
              pills.pills[off[0]].cget("style") == "Pill.TButton", app.quick_excluded)
results.check("count shows the choice", pills.count.cget("text") == f"{len(pills.reachable()) - 2} av "
              f"{len(pills.reachable())} servrar", pills.count.cget("text"))
planned = []
original_start = app.start_run
app.start_run = lambda plan, *args, **kwargs: (planned.append([host for _b, _c, host, _r in plan]),
                                               original_start(plan, *args, **kwargs))
app.run_quick_action()
wait_idle(root, app)
results.check("run skips the switched-off servers", planned and not set(off) & set(planned[-1])
              and len(planned[-1]) == len(pills.reachable()) - 2, planned)
results.check("confirmation lists the switched-off servers", all(host in asked[-1].split("Avmarkerade")[-1]
                                                                 for host in off), asked[-1][-200:])
results.check("choice kept after the run", app.quick_pills is not None and set(off) == app.quick_excluded)
app.quick_pills.set_all(False)
results.check("Inga leaves nothing to run", app.run_quick_button.instate(["disabled"]))
app.quick_pills.set_all(True)
results.check("Alla ticks every server again", not app.quick_excluded and app.run_quick_button.instate(["!disabled"]))
app.quick_pills.pills[off[0]].invoke()
app.quick_list.selection_set("0")
app.show_quick_action()
results.check("choosing the action again starts with all servers", not app.quick_excluded, app.quick_excluded)
app.start_run = original_start

# Import (as a copy with no server assignments) and export.
app_module.filedialog.askopenfilename = lambda **k: str(template)
app.import_quick_actions()
results.check("template imported", [a.title for a in app.quick_actions] == ["Disk", "Slå upp användare"])
exported = settings.parent / "export.json"
app_module.filedialog.asksaveasfilename = lambda **k: str(exported)
app.export_quick_action(0)
results.check("export writes a loadable file without servers",
              [(a.title, a.targets) for a in load_actions(exported)] == [("Disk", ())])
results.check("no errors", not app.errors, app.errors)
root.destroy()
results.finish()
