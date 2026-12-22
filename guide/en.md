# SSH Workflow · User guide

[Svenska](sv.md) · Open **?** or press **F1** in the main window for offline help.

1. [Get started](#get-started)
2. [Connect a server](#connect-a-server)
3. [Sign-in and jump servers](#sign-in-and-jump-servers)
4. [Organize and search](#organize-and-search)
5. [Use the terminal](#use-the-terminal)
6. [Browse remote files](#browse-remote-files)
7. [Download files and ZIPs](#download-files-and-zips)
8. [Upload files and use WinSCP](#upload-files-and-use-winscp)
9. [Create a workbook](#create-a-workbook)
10. [Choose target servers](#choose-target-servers)
11. [Expectations and tests](#expectations-and-tests)
12. [Build a quick action](#build-a-quick-action)
13. [Field types and options](#field-types-and-options)
14. [Generate passwords](#generate-passwords)
15. [Review and confirm](#review-and-confirm)
16. [Results and history](#results-and-history)
17. [Settings and migration](#settings-and-migration)
18. [Troubleshooting](#troubleshooting)
19. [Keyboard shortcuts](#keyboard-shortcuts)

## Get started

![Servers · Workbooks · Quick actions · Checks · Results · Open terminal](images/start-en.png)

### Find your way around
1. Open **SSHWorkflow.exe**. The left sidebar has three tabs. **Servers** lists destinations, **Workbooks** holds sequences of commands and **Quick actions** holds reusable scripts with forms.
2. Start with **Servers → +**. Save a profile, select it and press **Ctrl+T** to open a terminal. The next chapter walks through the connection.
3. For a recurring check, choose a workbook. Read the commands under **Checks**. After a run, inspect **Results**. Terminals open in separate tabs.

### Using this guide

Open **?** beside the gear or press **F1** in the main window. Search for a word such as **ZIP** and choose a chapter. **Ctrl+F** focuses search. **Esc** clears the search or closes the guide. Inside a terminal F1 goes to the server.

> Illustrations use sample data. Use your own connection details. Keep this guide open alongside the app while you follow the steps.

## Connect a server

![New server · Profile name · Host address · Port · Test connection · Save](images/server-en.png)

### Create or import a profile
1. Open **Servers** and click **+**. Give the profile a recognizable name. Enter the address, port and your username. Use the port supplied by the administrator, often **22**.
2. Choose your SSH key file for key authentication. For password sign-in you can enter your password in the dialog. If another computer provides access, select it under **Jump server**.
3. Click **Test connection**. On first connection compare the host key fingerprint with the one supplied by the administrator. Cancel if they differ. Choose **Save** after a successful test.
4. Double-click the profile. The shell prompt means your terminal is ready. On a Unix server, type `pwd` and press Enter to display the working directory.

### Already have profiles?

Choose the **Import server profiles** file icon and open a JSON or JSONC file. Check addresses and key paths after import. Right-click a profile and choose **Edit…** to change its details.

### Create a similar profile

Right-click the profile and choose **Duplicate…**. Enter a new profile name, review the host address and sign-in details, then test the connection before saving.

## Sign-in and jump servers

![Your PC · Jump server · Destination · Test connection · Connected · Disconnect](images/access-en.png)

### Save or change an SSH password
1. Right-click the server and choose **Password…**. Save, replace or remove the local entry in Windows Credential Manager. This leaves the password on the server unchanged.
2. If prompted for a one-time code or key passphrase, enter it during sign-in. Never save a one-time code as the profile password.

### Reach a server through an intermediate host
1. Create, test and save the jump server profile first. Then edit the destination and choose the first profile as its **Jump server**.
2. Choose **Test connection** on the destination. The app tests each step in order. Fix the profile for any failing step before proceeding.
3. Terminals and file views can share a sign-in. Choose **Disconnect** on a server to end it. Use **Settings → Connections** to disconnect all held connections.

## Organize and search

![Servers · New folder · Category · All categories · Command palette · Open](images/organize-en.png)

### Find a server or action
1. Press **Ctrl+K** from Checks or Results. Type a name or address. Each tab remembers its own search. Workbook search includes cells in the open book. **Esc** clears the search field.
2. Press **Ctrl+Shift+P** for the command palette. Type **SFTP** and part of a profile name. Choose with the arrows and press Enter. Terminal and file entries connect immediately. Workbooks and actions open for review.

### Favorites and recent items

Right-click a server, workbook or quick action and choose **Add to favorites**. **Favorites** and **Recent** apply to the active tab. A server opens a terminal immediately. Workbooks and actions open for review.

Searching keeps selected servers. Show hidden items to clear the search. **Deselect all** also clears hidden selections. Review any hidden servers included in the confirmation.

### Group and recognize items
1. Choose **New folder** under Servers and name it. Drag profiles into the folder. Check inherited sign-in details after moving them.
2. Right-click a workbook or quick action and choose **Category…**. Choose or type a name. Filter using the list below the tabs. Choose **All categories** to restore the full list.
3. Open **Edit… → Icon** to change the symbol and color or choose a custom picture. Save to see the change in the sidebar.

## Use the terminal

![Terminal · Copy · Paste · Detach · Reconnect · Disconnect](images/terminal-en.png)

### Copy, paste and scroll
1. Double-click a server for a new tab. Check its name before typing. Terminal commands go to the active server without the app’s run confirmation dialog.
2. Select text and release the mouse to copy. Right-click to paste. You can also use **Ctrl+Shift+C** and **Ctrl+Shift+V**. Review multi-line text before approving a paste.
3. Scroll with the mouse wheel. **Shift+right-click** opens the terminal menu. **Terminal settings…** lets you change mouse behavior, font, color scheme, cursor and scrollback.

### Move or end a session

Choose **Detach** for a separate window. Choose **Dock in app** or close the detached window to return. The session continues. Use **Disconnect** to end it. After a connection failure, choose **Reconnect** in the same tab.

## Browse remote files

![Remote folder · Bookmarks · Show hidden · Preview · Copy full path · Delete file…](images/files-en.png)

### Open file transfer over SFTP
1. Right-click a profile and choose **Open file transfer**. The window lists files on the server. Double-click a folder, click a segment of the path or type a path in **Remote folder** and press Enter.
2. Click **Name**, **Size** or **Modified** to sort. Click again to reverse the order. **Show hidden** includes names starting with a dot.
3. Open **Bookmarks → Bookmark folder**. Next time, find the path under Bookmarks on the same server.

### Read, copy or delete

Right-click a regular file. **Preview** reads the beginning of a text file or log, up to 256 KiB. **Copy full path** copies its location.

> **Delete file…** or Delete applies to one regular file at a time. Check the server and full path. Confirming permanently deletes the file from the server.

## Download files and ZIPs

![Select all files · Deselect · 2 files selected · Download… · Download as ZIP… · Upload…](images/zip-en.png)

### Download several files at once
1. Open **File transfer** and browse to the folder. Click the boxes beside the files. You can also hold Ctrl for individual rows or Shift for a range.
2. **Ctrl+A** selects all visible files in the folder. **Esc** clears the selection. Check the count and size at the bottom. Deselect folders if the buttons are disabled.
3. For separate files, choose **Download…** and a local destination folder. If a filename already exists, choose another folder. For a single file, choose the filename directly.
4. For an archive, choose **Download as ZIP…** and save a file such as `reports.zip`. Wait for the transfer to finish. Open the archive in File Explorer to check its contents.

> The app creates the ZIP locally during transfer. Cancelling removes the incomplete archive. Separate files already downloaded remain in place.

## Upload files and use WinSCP

![File Explorer · Upload… · File transfer · Pause · Cancel · Resume](images/upload-en.png)

### From your computer to the server
1. Open the destination in the file view. Drag files from File Explorer into the window and confirm the server and folder. Alternatively, click **Upload…** and select multiple files.
2. Files transfer in a queue. Watch the speed and estimated time. **Pause** suspends transfer. **Resume** continues it. **Cancel** also stops pending files.
3. Minimize the window to continue working. Click the file tab at the bottom of the app to return. If a name already exists on the server, rename the local file or choose another destination.

### Use an external client

Right-click the server and choose **Open in WinSCP**. Choose `WinSCP.exe` the first time or change its path under **Settings → Connections**. WinSCP may ask you to sign in separately. Keep SSH Workflow open when using a tunnel.

## Create a workbook

![Workbooks · New workbook · Command · Text · Run selected cell · Save](images/book-en.png)

### Example for a Unix server
1. Choose **Workbooks → +**. Name the book **Disk space**. Type `df -h` in the first command cell. This displays disk usage without modifying files.
2. Choose **+ Text** for a note about what to check. Add more commands with **+ Command**. Change cell types and order in the editor.
3. Set the classification to **Read** and click **Save**. Use **Open workbook** to load an existing `.sshbook`. Choose **Save as…** for a separate copy.
4. Select a test server, select the cell and click **Run selected cell**. Review the destination before confirming. **Results** should now show filesystems, sizes and available space.

> **Run workbook** runs all executable cells matching the targets. Read the entire workbook first. Do not rely on shell variables carrying over between cells.

### Choose a date in a cell

Place the cursor in a command cell and click **Insert date**. Enter a field name and choose **Ask at run time** to pick a day before each run. For example, `echo "{{ssh:date:Start}}"` prints the selected date. The same field in multiple cells of one workbook is filled in once. **Date and time** includes the time. Quote the value in your script.

For a fixed date, click **Pick date**, select a day and choose **Insert fixed date**. Retrying errors or deviations reuses the original date.

## Choose target servers

![Server list · Workbook · Cell · Run on · Assign servers… · Run on 1 server](images/targets-en.png)

### Temporary or saved selection
1. For a one-off run, select servers in the sidebar. Under **Run on**, click a server to exclude it. Always check the final list in the confirmation.
2. For recurring runs, choose **Assign servers…** on the workbook or quick action. Select servers or folders and save. A folder may contain more servers next time.
3. Right-click a cell to assign its own targets. Its own assignment takes priority, followed by the workbook assignment and then the sidebar selection. Use **Copy servers** and **Paste servers** to reuse assignments.

### Why is a server missing?

A host rule beginning with `#@` filters the selection. A quick action with a host rule and no assignment can match across all profiles. Check that every jump server exists. An invalid route can cause a server to be skipped.

## Expectations and tests

![Expected result · Required · Forbidden · Test against latest output · Mismatch · Save](images/checks-en.png)

### Catch problems even with exit code zero
1. Run a cell and read its output. Right-click the cell and choose **Expected result…**. Enter one phrase per line that must appear or must be absent.
2. If a check should return `READY`, enter it as required text. For pattern matching use a regular expression between slashes. Try **Test against latest output** and save.
3. Run again. If the script succeeds but the text is missing, the result is **Mismatch**. Read the output to identify the rule that triggered it.

### Build a test suite

Right-click a reviewed workbook and choose **Add to test suite**. A green dot marks membership. **Run all tests** or **Ctrl+Shift+R** includes the full suite regardless of category filters. Choose **Remove from test suite** to exclude a workbook.

## Build a quick action

![Quick actions · Add · Tag · Variable · Preview · Save](images/action-en.png)

### Create a form that prints a greeting
1. Choose **Quick actions → +**. Name the action **Greeting**. Click **Add** in the field editor.
2. Enter **Name** under **Tag**, `name` for the variable and **Text** for the type. Leave **Required** checked and save the field. The label appears in the form. The script uses the variable.
3. Type `printf 'Hello %s\n' "$name"` in the script box. **Insert variable** places the selected variable at the cursor. Choose **Preview** to see the form without connecting.
4. Choose **Read**, save and open the action. Enter `Demo`, select one test server and click **Run action**. Confirm. Under Results you should see **Hello Demo**.

### Reuse a template

Right-click an action and choose **Export…**. Use the **Import quick actions** file icon to load a JSON template. This export omits server assignments. Read the script and check any host rules.

## Field types and options

![Input field · Tag · Variable · Type · Options · Save](images/fields-en.png)

### Choose a control
1. Open **Edit… → Add**. Variable names accept A–Z, a–z, digits and underscores. Start with a letter or underscore. Use a unique name for every field.
2. Choose **Text** for one line, **Multiline text** for several lines, **Email** for address validation or **Number** for a number. Use a decimal point. **Password** masks its content.
3. Choose **Date** or **Date and time**. Click **Pick date**, double-click the field or press **Alt+↓**. Set a time such as `14:30:00` if needed and pick a day. A date alone in a date and time field defaults to midnight.
4. **Dropdown** allows one choice. **Multiple choice** allows several. Separate options with commas, for example `blue,green`. Multiple selections reach the script as a comma-separated list. A **Checkbox** returns `1` or `0`.

**Automatic** fields also show a calendar when the name or label indicates a date, such as **Deactivation date** or **End date**. Choose **Text** to hide the calendar.

### Manual mode

Choose **Manual** to edit one field per line. Examples include `color:dropdown(blue,green) = Color` and `notes:textarea? = Comment`. A question mark makes a field optional. Choose **Visual** to return. Select a row and use the arrows to reorder.

## Generate passwords

![Password length · Character types · Rules · Password · Generate password · Save](images/password-en.png)

### Fill a password field
1. Set the type to **Password** in the quick action editor or enter `code:password = Password` in manual mode. **Automatic** also recognizes common names such as `newPassword`.
2. Save and open the action. Click the **key** to the right of the field for a new value. Only that field changes. The eye shows or hides it. Click the key again to replace it.

### Customize the generator

Open **Settings → Password**. Enter a length between 8 and 128 or use plus and minus. Choose character types and rules and click **Save**. The next generated value uses these settings.

> Excluding duplicates requires enough distinct characters. Enable more character types or shorten the length. The generator fills the form. Only a script that performs a change can update the account.

## Review and confirm

![Classification · Read · Change · Destructive · Cancel · Run on 1 server](images/review-en.png)

### Describe what the script does

Set **Classification** in the workbook or quick action editor. **Read** retrieves information, **Change** modifies state and **Destructive** can permanently remove data. Older items may be **Unclassified**. The label is manual and does not restrict commands.

### Check before running
1. Read the script, choose targets and press the run button. Review the classification and values in the confirmation. Password fields are masked. Check for skipped servers too.
2. Click a server to exclude it. Check the server count on the button. Multiple cells can produce several runs on one server.
3. Destructive runs require an extra check. If anything is wrong, choose **Cancel**. Otherwise confirm and follow progress in **Results**.

> Stop ends the queue after the current cell or server. Completed changes remain in effect. Check results before trying again.

## Results and history

![Servers · Passed · Mismatches · Errors · Only mismatches and errors · Export…](images/results-en.png)

### Find the cause of a failure
1. Select **Results**. The top shows distinct servers and the counts for passed checks, mismatches and errors. Two checks on one server count as two results but one server.
2. Click a status to filter. Click again to restore all rows. **Only mismatches and errors** hides passed checks in the table and output.
3. Click a row to jump to its output. Read the exit code and message. Click an output heading to collapse that section. Double-click a result row to open the server terminal.

### Retry errors or deviations

Choose **Retry errors** or **Retry deviations** after a run. Only the affected checks on each server are included. Review the targets and confirm again. Changes may be applied again. Quick actions use current form values. Retry is available for the latest run until you open a history entry or close the app.

### Revisit or share

Choose an earlier run from the list above the table. The latest 30 are kept. Large outputs may be truncated. **Export…** saves CSV or text, including filtered rows. Review the contents before sharing.

### Read tables and copy text

When the app recognizes a table in the output, switch between **Table** and **Raw output**. Drag the divider between the results and output for more room. Select text in the raw output and right-click to copy just the selection.

## Settings and migration

![General · Terminal · Password · Connections · Data and history · Save](images/settings-en.png)

### Customize the app
1. Click the gear at the bottom left. In **General**, choose your language and **Startup tab**. Click **Save** and restart the app. The guide changes language too.
2. Under **Terminal**, preview settings before saving. Changes also affect open terminals. **Password** controls the generator. **Connections** manages WinSCP and held connections.

### Move to another computer
1. Open **Data and history → Export installation…**. Check the groups to move, such as workbooks. All items in each selected group are exported. Keep the file private because it contains profiles and scripts.
2. On the other computer choose **Import installation…**. For name conflicts choose **Keep existing items** or **Replace with items from the file**. Review classifications and assignments after import. Re-enter stored SSH passwords and check paths to key files.
3. **Open data folder** shows local app files. **Clear run history…** removes stored runs after confirmation. Files already exported remain.

## Troubleshooting

![Connection test · Jump server · Destination · Sign-in · Edit… · Test connection](images/trouble-en.png)

### I cannot connect
1. Open **Edit… → Test connection**. For a timeout check your network, VPN if required, address and port. For a failed hop, start with the profile named by the test.
2. For a rejected sign-in check the username, key file and saved password. If the host key has changed, cancel and verify the fingerprint with the administrator before proceeding.

### An item is missing or will not run

Clear the tab search with **Esc** and choose **All categories**. Check **Run on**, saved assignments, host rules and required fields. If a workbook moved, verify its location.

### A file transfer failed

Choose **Refresh** or **Reconnect**. Check permissions, free space and filename conflicts. If two names differ only by case, download them individually under different local names.

## Keyboard shortcuts

![Search this tab · Command palette · Open terminal · Edit · Run · Help](images/keys-en.png)

### In the main window

**F1** opens help. **Ctrl+K** searches the current tab. **Ctrl+Shift+P** searches the command palette. **Ctrl+T** opens the selected server’s terminal.

**Ctrl+E** edits the selected item. **Ctrl+R** runs the open workbook, focused cell or quick action. **Ctrl+Shift+R** runs the test suite. Always review the confirmation.

### In the terminal

**Ctrl+Shift+C** copies and **Ctrl+Shift+V** pastes. **Shift+right-click** opens the menu. Most other keys are sent to the server.

### In the file list

**Ctrl+A** selects all visible files. **Esc** clears selection. **Enter** opens a folder. **Delete** asks whether to delete one file.
