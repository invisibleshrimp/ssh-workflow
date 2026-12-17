# SSH Workflow application reference

[Quick start](README.md#get-started) · [English guide](guide/en.md) · [Swedish guide](guide/sv.md)

## Find your way around

The sidebar has three tabs. Each remembers its own search and displays a match count when filtered.

| Tab | What you can do | What search covers |
| --- | --- | --- |
| **Servers** | Manage profiles, open terminals, and transfer files | Server names and addresses |
| **Workbooks** | Group commands and notes into reusable checks | Workbook names and cells in the open workbook |
| **Quick actions** | Run scripts with form inputs | Action names and script contents |

Press **Ctrl+Shift+P** to open the command palette. Search by name, address, or type. Use the arrow keys and press Enter to select a result. Workbooks and quick actions open for review. Terminal and SFTP entries start a connection immediately. Press Esc to close the palette.

### Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| F1 | Open the user guide from the main window |
| Ctrl+K | Focus the sidebar search from **Checks** or **Results** |
| Esc | Clear the active search |
| Ctrl+T | Open a terminal for the selected server |
| Ctrl+E | Edit the selected item or focused cell |
| Ctrl+R | Review and run the open workbook, focused cell, or quick action |
| Ctrl+Shift+R | Review and run the entire test suite |
| Delete | Ask to remove the selection in the focused list |

Inside a terminal, most keys go to the remote program. For example, Ctrl+R can search shell history, and F1 is available to the remote program.

## Server profiles and sign-in

Right-click a server to edit it, duplicate it, or open a session. Choose **Password…** in the context menu or profile editor to save, replace, or remove the SSH password in Windows Credential Manager. Changing this entry only updates the local copy. Removing a server profile also removes its saved password.

Profile imports skip password fields and retain key file paths. SSH Workflow supports saved passwords, SSH keys, and SSH agents. It can prompt for a password, key passphrase, or one-time code when needed. One-time codes are never saved. Verified host keys go into the app’s own `known_hosts` file.

### Folders and jump servers

- Choose **New folder** to create a folder or subfolder. Drag an item onto a folder to move it inside, or drop it above or below a row to reorder it. A green line shows the drop location. The app saves the order.
- The server tree nests destinations under their jump servers. Dragging stays within the same jump server. Edit **Jump server** to change the SSH route or **Folder** to change where a profile appears.
- Edit a folder to rename it or configure a **Username** and **SSH key file**. Enable **Use for servers in this folder** to apply those defaults. The nearest enabled folder with a value supplies each field, including across jumps.
- A server’s own values take precedence unless you enable **Also use when the server has its own credentials**. The profile editor shows inherited values, overrides, and validation errors. The same rules apply to terminals and workbooks.
- **Duplicate…** opens a prefilled editor. Folder copies inherit the original folder’s sign-in settings. You can remove a folder once it is empty.

### Connection reuse

Terminals and SFTP windows for the same profile can share an SSH sign-in. Runs reuse open connections and reconnect when needed. Idle connections opened for runs close after 30 minutes. Jump server sessions can stay open between tasks, reducing repeated sign-in prompts.

Right-click a server and choose **Disconnect** to close its held connection. To close all held connections, go to **Settings → Connections → Disconnect all held connections** or exit the app.

## Terminal

Double-click a server or choose **Open terminal** to start a new session in its own tab. The default terminal uses the Nord color scheme and the bundled JetBrains Mono font. The font is available to the app while it runs and requires no system installation.

- Select text and release the mouse button to copy. Right-click to paste. The app asks before pasting multiple lines because line breaks can execute commands.
- Use **Ctrl+Shift+C** and **Ctrl+Shift+V** to copy and paste, **Shift+right-click** to open the terminal menu, and the mouse wheel to scroll through history.
- Choose **Detach** to move a terminal into a separate window. Choose **Dock in app** or close the detached window to return it to the app. The session continues until you disconnect.
- If the connection drops, the tab retains its output. Choose **Reconnect** to start a new session in that tab or **Close terminal** to dismiss it.

Open **Settings → Terminal** or right-click a terminal tab and choose **Terminal settings…**. Preview the font, size, cursor, line spacing, scrollback limit, and color scheme. Available schemes include Nord, Classic dark, Solarized dark, Dracula, and Light. You can also change automatic copying, right-click pasting, and the multi-line paste prompt. Saved preferences apply to existing and future terminals.

## File transfers over SFTP

Right-click a server and choose **Open file transfer**. The file window uses an SFTP channel on the active SSH connection or connects using the profile’s jump servers and saved credentials.

### Browse and manage files

Click a folder in the path to navigate, or use **Bookmarks** to save folders for each profile. Click column headings to sort by name, type, size, or modification time. **Show hidden** includes dotfiles.

Right-click to copy a full path or preview the first 256 KiB of a text file or log. **Delete file…** works on one regular file at a time. Check the server and full path before confirming permanent deletion.

### Download or upload multiple files

1. Check the boxes beside the files, or use Ctrl and Shift to select rows. **Ctrl+A** selects all visible files in the current folder. Esc clears the selection.
2. Choose **Download…** to save separate files. For multiple files, select a destination folder without conflicting filenames. Choose **Download as ZIP…** to create one archive locally during transfer. The server needs no additional archiving software.
3. To upload, drag files from File Explorer into the open remote folder and confirm the destination, or choose **Upload…**. If a remote file already has the same name, the upload leaves it intact.

Transfers run in sequence. The progress panel shows transferred bytes, total size when known, speed, and estimated time remaining. Hover over the size for exact byte counts. **Pause** suspends the current file, **Resume** continues, and **Cancel** also stops pending transfers. Completed files remain in place. Cancelling a ZIP download removes the incomplete archive and keeps the SFTP session open.

Minimize the window to continue working. The **Files** tab beside the connection status and the folder icon on the server row show transfer progress and speed. Click either to restore the file window.

### Optional WinSCP integration

Right-click a server and choose **Open in WinSCP**. Select `WinSCP.exe` the first time or update its location under **Settings → Connections → Choose WinSCP program…**. SSH Workflow saves the path locally and opens a tunnel through the configured jump servers when needed. WinSCP receives the destination username and key file path, if configured, and handles its own sign-in prompts. Keep SSH Workflow open while using the tunnel.

## Create your first workbook

A workbook is a `.sshbook` file containing command cells and text notes. For a first check on a Unix server, try the following steps.

1. Choose **Workbooks → +** and name the workbook **Disk space**.
2. Enter `df -h` in the first command cell. Use **+ Command** to add more commands or **+ Text** for notes. You can change cell types and reorder cells before saving.
3. Set **Classification** to **Read** and click **Save**. New workbooks appear in the sidebar and are stored in `%LOCALAPPDATA%\SSHConnectStandalone\workbooks` by default.
4. Select a test server and the command cell. Read the preview, choose **Run selected cell**, and confirm the target. Open **Results** to see disk usage.

Use **Open workbook** to add an existing file. **Edit…** and **Save** update the selected file. **Save as…** lets you choose a different location or save a copy. **Duplicate…** opens a new workbook with the same cells. Removing a workbook from the app also removes it from the test suite but leaves the file on disk.

### Assign servers and review a run

Use **Assign servers…** on a workbook, cell, or quick action to save target servers or folders. A folder includes all servers beneath it. Use **Copy servers** and **Paste servers** to reuse assignments across cells and workbooks.

A cell uses its own assignment first, then its workbook’s assignment, then the sidebar selection. A `#@` host rule filters the targets. A quick action with a host rule and no saved assignment can match servers across all profiles. The confirmation and output identify skipped servers with invalid jump routes.

Expand **Run on** to review targets. Click a server to exclude it, or choose **All** or **None**. These temporary choices leave saved assignments and sidebar selections unchanged. When the sidebar supplies the targets, **Select servers…** opens the server list. Collapsing the target list keeps the count visible.

Choose **Read**, **Change**, or **Destructive** in the editor. Older items may be **Unclassified**. These labels are assigned manually and do not restrict what a command can do. Review imported scripts before running them. Workbook classifications are stored in the local profile. Quick action exports include the action’s classification.

The confirmation dialog lists the items, servers, and form values, with password fields masked. Click a server to exclude it. Destructive runs require an additional confirmation. Runs proceed sequentially. **Stop after current cell** or **Stop after current server** stops the queue after the current operation finishes. Previous changes remain in effect.

### Expected results and test suites

Right-click a cell and choose **Expected result…**, or use **Edit check…** on an open cell. Enter required or forbidden text, one pattern per line. Use `/pattern/` for a regular expression. A command that exits successfully but violates a rule produces a **Mismatch**. Its output identifies the matching rule. Assignments and expectations are stored in `settings.json` separately from the workbook.

Right-click a reviewed workbook and choose **Add to test suite**. A green dot marks suite membership. **Run all tests** includes the entire suite regardless of category filters. Review every command before adding a workbook because maintenance tasks can change server state.

## Quick actions

Quick actions turn frequently used scripts into reusable forms. Choose **Quick actions → +** to create one. Right-click an existing action to edit it, assign servers, choose a category, or export a JSON template.

Choose **Add** in the editor. Set the field label, variable name, type, and whether a value is required. Use the arrows to reorder fields, **Insert variable** to place a variable in the script, and **Preview** to check the form. The script appears below the form when you open the action.

**Manual** mode accepts one field per line.

```text
role:dropdown(admin,guest) = Role
groups:multi(a,b) = Groups
notes:textarea? = Notes
```

A question mark makes a field optional. Multiple selections are passed as comma-separated values. Checkboxes return `1` or `0`. Other types include `text`, `password`, `date`, `datetime`, `email`, and `number`. Date fields include a calendar.

The key icon generates a password for the adjacent field. The eye icon shows or hides it. Common names such as `password` are detected automatically. Use `new_password:password = New password` to mark a field explicitly or `:text` to override automatic detection. Configure length, character groups, and exclusions under **Settings → Password**.

Use **Import quick actions** to load a JSON template, such as the [example lookup action](mallar/snabbatgard-sla-upp-anvandare.json). Individual template exports omit server assignments. Use [installation export](#move-to-another-computer) to transfer assignments along with the actions.

## Results and history

**Results** opens when a run starts. The overview counts distinct servers separately from individual checks. Progress shows the percentage of planned checks completed. The status bar identifies the active server and operation.

- Click a status to filter the table and output. Click again to restore all rows. **Only mismatches and errors** hides passed checks.
- Select a row to jump to its output, click an output heading to collapse that section, or drag the divider to resize the panes. Double-click a result row to open the server’s terminal.
- Warning icons and red crosses in the server tree identify mismatches and errors from the latest run. A collapsed folder shows its servers’ indicators. Click an indicator to inspect the result.
- **Copy all** copies the entire output. For an excerpt, highlight text and choose **Copy selected text** from the context menu.
- Choose a previous run above the table. The app keeps the latest 30 runs and up to five million output characters per run. It flags missing or truncated output in the history view and exports.
- **Export…** saves the displayed run as CSV or plain text. Exports include rows hidden by filters. Review the contents before sharing.

## Settings and local data

Click the gear in the sidebar. **General** controls language and the startup tab. Save and restart to apply these choices. **Terminal**, **Password**, and **Connections** control terminal appearance and behavior, password generation, WinSCP, and held SSH connections.

### Categories and icons

Right-click a workbook or quick action and choose **Category…**. Use the category picker to show all items, one category, or uncategorized items. The app remembers the filter.

Use **Icon → Change…** in an editor to select a built-in icon and color or choose **Custom image…**. Supported formats include PNG, JPEG, BMP, GIF, WebP, TIFF, and ICO. The app trims empty margins, scales images, and can make a solid background transparent. Right-click a custom image to remove its background or remove it from the app. Affected items revert to their default icons. The original image stays on disk. Server icons retain a connection status dot.

### Profile files

Open **Settings → Data and history → Open data folder** to find `%LOCALAPPDATA%\SSHConnectStandalone`. The folder retains its original name for compatibility with existing settings and credentials.

| File or folder | Contents |
| --- | --- |
| `settings.json` | Server profiles, workbook paths, assignments, and expectations |
| `quick_actions.json` | Quick actions and their form definitions |
| `window.json` | Window position, sidebar width, selections, expanded folders, filters, and preferences |
| `terminal.json` | Terminal preferences |
| `known_hosts` | Verified SSH host keys |
| `bookmarks.json` | SFTP folder bookmarks by server profile |
| `workbooks` | New and imported workbook files |
| `icons` | Local copies of custom images |
| `history` | Saved run results and output |

The app reads existing workbooks from the paths you select. To reset window and view preferences, close the app and move `window.json` aside. Use **Settings → Data and history → Clear run history…** to remove saved runs. Previously exported files remain on disk.

### Move to another computer

1. Open **Settings → Data and history → Export installation…**. Choose the groups to include and save the `.sshexport` file.
2. On the other computer, choose **Import installation…** and open the file. Select the groups to import. For naming conflicts, choose whether to keep existing items or replace them.
3. Check server assignments, classifications, and key file paths. Re-enter SSH passwords through **Password…**.

The export can include server folders, inherited sign-in settings, order, icons, workbook contents, categories, test suite membership, assignments, expectations, and quick actions. Custom images are included. Imported workbooks go into the local `workbooks` folder. Assignments referencing missing servers or folders are dropped.

Saved SSH passwords and private key files are excluded. The export retains key file paths. Keep the export private because it contains profiles and scripts.

## Compatibility and limitations

- Each command cell runs with a TTY. Login scripts that switch users are skipped. If `sudo` requests a password, the cell stops with an error.
- Workbooks with local JavaScript cells or dependencies on earlier cell results have limited support. The app marks unsupported cells, skips them during workbook or suite runs, and reports them in the output. Unsupported cells cannot run individually.
- Port forwarding settings from imported profiles are currently unsupported.
