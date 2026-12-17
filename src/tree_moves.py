"""Drag and drop and the user's own order in the server tree."""
from __future__ import annotations

from dataclasses import replace

from i18n import tr
from host_tree import folder_iid, host_folder
from ssh_core import FolderAuth


class TreeMovesMixin:
    """Drag and drop and the user's own order in the server tree. Mixed into App; uses its state through self."""

    def drag_items(self, row):
        if self.filtering_hosts or row not in self.host_rows:
            return []
        selection = self.host_list.selection()
        items = [iid for iid in (selection if row in selection else (row,)) if iid in self.host_rows]
        folders = {iid for iid in items if iid not in self.hosts}

        def inside_moved_folder(iid):
            parent = self.host_rows[iid].parent
            while parent:
                if parent in folders:
                    return True
                parent = self.host_rows[parent].parent
            return False

        return [iid for iid in items if not inside_moved_folder(iid)]

    def item_anchor(self, iid):
        if iid in self.hosts:
            return "" if self.host_rows[iid].invalid_route else self.hosts[iid].jump
        return self.host_rows[iid].folder[0]

    def order_key(self, iid):
        return ("server", iid) if iid in self.hosts else ("folder", *self.host_rows[iid].folder)

    def sort_key(self, iid):
        """Your own order first (where set), then folders before servers, alphabetically."""
        index = {key: position for position, key in enumerate(self.order)}.get(self.order_key(iid))
        if index is not None:
            return (0, index, False, "")
        return (1, 0, iid in self.hosts, self.host_rows[iid].name.casefold() + "\0" + iid)

    def container_of(self, iid):
        if iid in self.hosts:
            return (self.item_anchor(iid), host_folder(self.hosts[iid]))
        anchor, path = self.host_rows[iid].folder
        return (anchor, path.rpartition("/")[0])

    def container_node(self, anchor, path):
        return folder_iid(anchor, path) if path else anchor

    def drop_zone(self, items, target, fraction):
        accepts = target not in self.hosts or {self.item_anchor(iid) for iid in items} == {target}
        if accepts:
            return "before" if fraction < 0.25 else "after" if fraction > 0.75 else "into"
        return "before" if fraction < 0.5 else "after"

    def drop_destination(self, items, target, zone="into"):
        if not target:
            return ("", "")
        if zone == "into":
            return (target, "") if target in self.hosts else self.host_rows[target].folder
        return self.container_of(target)

    def move_check(self, items, target, zone="into"):
        if not items or target in items:
            return False, ""
        anchor, path = self.drop_destination(items, target, zone)
        changed = zone != "into"
        for iid in items:
            if self.item_anchor(iid) != anchor:
                return False, (
                    tr("Hoppservern bestämmer var en server ligger i trädet. Byt hoppserver under Redigera "
                    "för att flytta den till en annan hoppserver.")
                )
            if iid in self.hosts:
                changed |= host_folder(self.hosts[iid]) != path
            else:
                folder_path = self.host_rows[iid].folder[1]
                if path == folder_path or path.startswith(folder_path + "/"):
                    return False, tr("En mapp kan inte flyttas in i sig själv.")
                changed |= folder_path.rpartition("/")[0] != path
        if not changed:
            return False, ""
        what = self.host_rows[items[0]].name if len(items) == 1 else f"{len(items)} objekt"
        if zone != "into":
            return True, tr("Flytta {0} {1} {2}", what, tr('före') if zone == 'before' else 'efter', self.host_rows[target].name)
        place = path.replace("/", " / ") if path else (tr("direkt under {0}", anchor) if anchor else tr("översta nivån"))
        return True, tr("Flytta {0} till {1}", what, place)

    def move_items(self, items, target, zone="into"):
        allowed, _ = self.move_check(items, target, zone)
        if not allowed:
            return
        anchor, path = self.drop_destination(items, target, zone)
        servers = [iid for iid in items if iid in self.hosts]
        folders = [self.host_rows[iid].folder for iid in items if iid not in self.hosts]
        for location in folders:
            name = location[1].rsplit("/", 1)[-1]
            new = (anchor, f"{path}/{name}" if path else name)
            if new != location and folder_iid(*new) in self.host_rows:
                raise ValueError(tr("Det finns redan en mapp som heter {0} där.", name))
        moved = []
        movers = [iid for iid in servers if host_folder(self.hosts[iid]) != path]
        if movers:
            hosts = self.hosts.copy()
            for iid in movers:
                hosts[iid] = replace(hosts[iid], folder=path)
            self.update_settings(hosts, self.books, self.folders | ({(anchor, path)} if path else set()))
        moved.extend(servers)
        for location in folders:
            name = location[1].rsplit("/", 1)[-1]
            new = (anchor, f"{path}/{name}" if path else name)
            if new != location:
                self.save_folder(location, new, self.folder_auth.get(location, FolderAuth()))
            moved.append(folder_iid(*new))
        if path:
            self.open_branches[folder_iid(anchor, path)] = True
        self.refresh_hosts()
        if zone != "into" and self.host_list.exists(target):
            # Store the new order of everything in this folder, with the moved items at the drop line.
            siblings = [iid for iid in self.host_list.get_children(self.container_node(anchor, path)) if iid not in moved]
            position = siblings.index(target) + (1 if zone == "after" else 0)
            siblings[position:position] = [iid for iid in moved if self.host_list.exists(iid)]
            keys = [self.order_key(iid) for iid in siblings]
            order = [key for key in self.order if key not in set(keys)] + keys
            self.update_settings(self.hosts, self.books, order=order)
            self.refresh_hosts()
        visible = [iid for iid in moved if self.host_list.exists(iid)]
        self.host_list.selection_set(visible)
        if visible:
            self.host_list.see(visible[0])
        place = path or (anchor or tr("översta nivån"))
        self.status.set(tr("Flyttade {0} objekt till {1}.", len(moved), place))
