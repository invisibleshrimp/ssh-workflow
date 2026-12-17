from __future__ import annotations

import json
from dataclasses import dataclass
from tkinter import ttk

from icons import icon_set
from ssh_core import EffectiveHost, route
from theme import CONNECTING, DIM, DISCONNECTED, ERROR, MUTED, SUCCESS


@dataclass(frozen=True)
class TreeRow:
    parent: str
    name: str
    folder: tuple[str, str] | None = None
    invalid_route: bool = False


def host_folder(host):
    if host.folder is not None:
        return host.folder
    if host.jump:
        prefix = host.jump + "/"
        relative = host.id[len(prefix):] if host.id.startswith(prefix) else ""
    else:
        relative = host.id
    return "/".join(part for part in relative.rpartition("/")[0].split("/") if part)


def folder_iid(anchor, path):
    return "\x1f" + json.dumps((anchor, path), ensure_ascii=False, separators=(",", ":"))


def server_rows(hosts, folders):
    rows = {}

    def add_folders(anchor, path):
        parent = anchor
        prefix = []
        for name in path.split("/") if path else ():
            prefix.append(name)
            folder = "/".join(prefix)
            iid = folder_iid(anchor, folder)
            rows.setdefault(iid, TreeRow(parent, name, (anchor, folder)))
            parent = iid
        return parent

    for anchor, path in folders:
        if not anchor or anchor in hosts:
            add_folders(anchor, path)

    for host in hosts.values():
        try:
            route(hosts, host.id)
            anchor = host.jump
            invalid = False
        except ValueError:
            anchor = ""
            invalid = True
        parent = add_folders(anchor, host_folder(host))
        rows[host.id] = TreeRow(parent, host.id.rsplit("/", 1)[-1] or host.id, invalid_route=invalid)
    return rows


def effective_host(host, rows, folder_auth):
    user = identity = None
    parent = rows[host.id].parent
    while parent and (user is None or identity is None):
        row = rows[parent]
        auth = folder_auth.get(row.folder)
        if auth and auth.enabled:
            if user is None and auth.user:
                user = auth.user if auth.override or not host.user else host.user
            if identity is None and auth.identity:
                identity = auth.identity if auth.override or not host.identity else host.identity
        parent = row.parent

    user = host.user if user is None else user
    identity = host.identity if identity is None else identity
    if (user, identity) == (host.user, host.identity):
        return host
    return EffectiveHost(
        host.id, host.address, user, host.port, identity, host.jump, host.folder,
        configured_user=host.user,
    )


# SSH session state shown on each server icon. This is the app's own SSH session
# state, not server health: "offline" only means no session is open from this app.
CONNECTION_STATES = {
    "offline": ("ring", DISCONNECTED, "Ingen aktiv SSH-session"),
    "connecting": ("dot", CONNECTING, "Ansluter"),
    "connected": ("dot", SUCCESS, "Ansluten"),
    "invalid": ("dot", ERROR, "Ogiltig väg via hoppserver"),
}


def server_icons(root):
    icons = icon_set(root)
    gap = (0, max(6, round(6 * icons.scale)))
    result = {
        "folder": icons.get("folder", MUTED, pad=gap),
        "folder_open": icons.get("folder_open", MUTED, pad=gap),
    }
    for state, (badge, color, _label) in CONNECTION_STATES.items():
        result[state] = icons.get("server", MUTED, badge=badge, badge_color=color, pad=gap)

    style = ttk.Style(root)
    closed = icons.get("chevron_right", DIM)
    opened = icons.get("chevron_down", DIM)
    leaf = icons.blank()
    # Tk uses user1 for open branches. Matching the off bit avoids sign extension on Windows.
    style.element_create("SSH.Treeitem.indicator", "image", opened, ("user2", leaf), ("!user1", closed))
    item_layout = style.layout("Treeview.Item")
    items = item_layout[0][1]["children"]
    items[0] = ("SSH.Treeitem.indicator", items[0][1])
    style.layout("Server.Treeview.Item", item_layout)
    style.layout("Assign.Treeview.Item", item_layout)
    result.update(arrow_closed=closed, arrow_open=opened, arrow_leaf=leaf)
    return result
