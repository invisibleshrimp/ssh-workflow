"""Server tree: drag and drop with real mouse events, the user's own order, and jump host rules."""
import json
import time

from fixture import PRIMARY, Results, make_sandbox, pump, start_app

from host_tree import folder_iid, host_folder
from ssh_core import FolderAuth, load_order

results = Results("tree")
settings = make_sandbox("tree")
root, app = start_app(settings, visible=True, geometry="1200x900+20+20")
tree = app.host_list
app.show_sidebar_tab("hosts")


def drag(source, target, fraction=0.5):
    """Press, drag and release on the tree. ``fraction`` is where in the target row the mouse is released."""
    pump(root, 0.7)  # Longer than the double-click interval.
    if target:
        tree.see(target)
    tree.see(source)
    pump(root, 0.1)
    sx, sy, sw, sh = tree.bbox(source)
    x0, y0 = sx + sw // 2, sy + sh // 2
    if target:
        tx, ty, tw, th = tree.bbox(target)
        x1, y1 = tx + tw // 2, ty + int(th * fraction)
    else:
        x1, y1 = x0, tree.winfo_height() - 3
    stamp = int(time.time() * 1000) % 2**31  # Real timestamps, or Tk sees a double-click.
    tree.event_generate("<ButtonPress-1>", x=x0, y=y0, time=stamp)
    for step in range(1, 6):
        tree.event_generate("<B1-Motion>", x=x0 + (x1 - x0) * step // 5, y=y0 + (y1 - y0) * step // 5,
                            state=0x100, time=stamp + step)
    tree.event_generate("<ButtonRelease-1>", x=x1, y=y1, time=stamp + 10)
    pump(root)


labb, exempel = folder_iid("", "Labb"), folder_iid("", "Exempel")
drag("demo-database", labb)
results.check("server dragged into a folder", host_folder(app.hosts["demo-database"]) == "Labb")
drag(PRIMARY, exempel)
results.check("refused: other jump host branch", host_folder(app.hosts[PRIMARY]) == "Demo/Backend"
              and app.hosts[PRIMARY].jump == "demo-gateway")
drag(PRIMARY, "demo-gateway")
results.check("dropped on its jump host: directly under it", host_folder(app.hosts[PRIMARY]) == "")
drag(folder_iid("", "Exempel/Produktion/Webb"), labb)
results.check("folder moved with its server", host_folder(app.hosts["demo-web"]) == "Labb/Webb")
drag(exempel, folder_iid("", "Exempel/Produktion"))
results.check("refused: folder into itself", tree.exists(exempel))

drag("demo-database", "demo-standalone", 0.1)
top = list(tree.get_children(""))
results.check("dropped above a row: placed before it", top.index("demo-database") == top.index("demo-standalone") - 1, top)
drag(labb, "demo-standalone", 0.9)
top = list(tree.get_children(""))
results.check("folder placed after a server", top.index(labb) == top.index("demo-standalone") + 1, top)
results.check("order saved and reloads", load_order(settings) == app.order)
before = list(tree.get_children(""))
app.save_folder(("", "Labb"), ("", "Lab2"), FolderAuth())
app.refresh_hosts()
results.check("renamed folder keeps its place", list(tree.get_children("")).index(folder_iid("", "Lab2")) == before.index(labb))
saved = json.loads(settings.read_text(encoding="utf-8"))
results.check("moves saved", {h["id"]: h for h in saved["hosts"]}["demo-web"]["folder"] == "Lab2/Webb")

pump(root, 0.7)
y = tree.bbox("demo-standalone")[1] + 5
tree.event_generate("<ButtonPress-1>", x=40, y=y, time=int(time.time() * 1000) % 2**31)
tree.event_generate("<ButtonRelease-1>", x=40, y=y)
pump(root)
results.check("plain click still selects", tree.selection() == ("demo-standalone",), tree.selection())
results.check("no errors, no terminal", not app.errors, app.errors)
root.destroy()
results.finish()
